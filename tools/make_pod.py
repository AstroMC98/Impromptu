"""Make a pod with nobody at the screen, and save it to the LOCAL library.

A live pod only moves while someone is listening. This runs the same show loop headless
(the way a scheduled briefing is made): the real planner, writers, voices and theme, as
fast as the models allow, saved as a finished pod its owner can replay in the app. It is
for hearing what a prompt, template or playbook change does without sitting through a
live show.

    python tools/make_pod.py talk-show --topic "Why do we procrastinate?"
    python tools/make_pod.py idea-breakdown --url https://example.com/article --minutes 5
    python tools/make_pod.py solo-pod --file notes.txt --owner you@example.com

The first argument is a starter template id (app/catalog.py TEMPLATES). The pod is private,
tagged "headless", costs its owner no credits (it does use the Gemini API), and is written
live-style: the same prompts a pod made on the Create screen gets, with no call-ins.

Local data only: it refuses to run against the cloud store.
"""
from __future__ import annotations

import argparse
import asyncio
import pathlib
import secrets
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

DEFAULT_OWNER = "demo@impromptu.test"


def _args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("template", help="a starter template id, such as talk-show")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--topic", help="a topic or pasted text to build the pod from")
    src.add_argument("--file", help="a text file to build the pod from")
    src.add_argument("--url", help="a page to build the pod from")
    p.add_argument("--minutes", type=int, default=5, help="target length, 2 to 15 (default 5)")
    p.add_argument("--owner", default=DEFAULT_OWNER, help=f"email of the local account that owns it (default {DEFAULT_OWNER})")
    p.add_argument("--language", default="English")
    p.add_argument("--script", help="also write the script to this Markdown file")
    p.add_argument("--style", help="a style of your own in place of the template's (its hosts are kept); "
                                   "@path reads it from a file. A changed style gets no format playbook.")
    p.add_argument("--style-label", default="Custom style", help="what to call that style in the library")
    p.add_argument("--names", help="other names for the template's hosts, in order, separated by commas "
                                   "(their voices and personas are kept)")
    p.add_argument("--voices", help="other voices for the template's hosts, in order, separated by commas: a stock "
                                    "voice or a custom voice_... the owner may use (app/voices.py); blank keeps the template's")
    p.add_argument("--stance", choices=["expert", "regular"], default="expert",
                   help="how the hosts talk about the subject: as experts (default) or as regular people")
    p.add_argument("--no-cite", action="store_true", help="the hosts don't name where facts come from")
    p.add_argument("--live", action="store_true",
                   help="play it in real time to a pretend listener (the producer), the way a live pod runs, "
                        "instead of as fast as the models allow; reports any time the show ran dry")
    p.add_argument("--interrupt", action="append", default=[], metavar="SECONDS:KIND[:TEXT]",
                   help="with --live: a note from the producer that many seconds into the show (the hosts turn "
                        "toward it at the next segment). KIND is ask, deeper, "
                        "steer or move_on; ask and steer need TEXT. Repeatable.")
    return p.parse_args()


class _NoSocket:
    """Where the pretend listener's audio and events go: nowhere."""

    async def send_bytes(self, _data: bytes) -> None: ...
    async def send_text(self, _text: str) -> None: ...
    async def close(self, _code: int = 1000) -> None: ...


async def _listen(room, owner: dict, interrupts: list[str]) -> dict:
    """Sit in the room as the producer, playing, until the show ends. Send the producer's
    notes when told to.
    Returns how long the show ran dry (the listener caught up with the voiced audio)."""
    from app.room import Conn

    todo = []
    for spec in interrupts:
        at, kind, *text = spec.split(":", 2)
        todo.append((float(at), kind, text[0] if text else ""))
    todo.sort()
    conn = Conn(_NoSocket(), "producer", owner.get("name", "Producer"), "127.0.0.1", uid=owner["uid"])
    room.join(conn, None, None)
    room.handle(conn, {"type": "player", "playing": True})
    dry = worst = run = 0.0
    step, last = 0.25, time.monotonic()
    done: list[str] = []
    while not room.finalized.is_set():
        await asyncio.sleep(step)
        now = time.monotonic()
        live = room.clock.tick() / room.rate
        # dry: there is a show on, somebody is listening, and nothing is left to play
        if room.state in {"live", "holding"} and room.clock.audio_end and room.clock.ahead_s() <= 0.05:
            dry += now - last
            run += now - last
            worst = max(worst, run)
        else:
            run = 0.0
        last = now
        while todo and live >= todo[0][0]:
            at, kind, text = todo.pop(0)
            room.handle(conn, {"type": "interrupt", "kind": kind, "text": text, "at": int(room.clock.live)})
            done.append(f"{kind} at {live:.0f}s")
            print(f"  -> the producer's note ({kind}) at {live:.0f}s: {text}", flush=True)
    room.leave(conn)
    return {"dry": dry, "worst": worst, "interrupts": done, "missed": [f"{k} at {a:.0f}s" for a, k, _ in todo]}


async def _source(args: argparse.Namespace) -> tuple[str, list[str]]:
    """The source text and the names it goes by."""
    if args.topic:
        return args.topic, []
    if args.file:
        path = pathlib.Path(args.file)
        return path.read_text(encoding="utf-8"), [path.name]
    from app.sources import url_to_text
    title, text = await url_to_text(args.url)
    return text, [title or args.url]


def _script(doc: dict, segments: dict[int, dict]) -> str:
    out = [f"# {doc.get('title', '')}", f"*{doc.get('tagline', '')}*", "", doc.get("about", ""), ""]
    for seq in sorted(segments):
        for line in segments[seq].get("lines", []):
            out += [f"**{line.get('speaker', '')}:** {line.get('text', '')}", ""]
    return "\n".join(out)


async def main() -> int:
    args = _args()
    # Imported here so --help works without the app's settings or a key.
    from app import main as app_main
    from app.catalog import TEMPLATES_BY_ID, accent_for, music_mood_for, style_label, template_request
    from app.models import ShowRequest
    from app.room import ShowRoom

    settings, store = app_main.settings, app_main.store
    if settings.storage_backend != "local":
        print("This tool only writes to the local store. STORAGE_BACKEND is "
              f"{settings.storage_backend!r}; it won't touch that.", file=sys.stderr)
        return 2
    fields = template_request(args.template)
    if fields is None:
        print(f"No template called {args.template!r}. There are: {', '.join(TEMPLATES_BY_ID)}", file=sys.stderr)
        return 2
    owner = await store.find_user_by_email(args.owner)
    if owner is None:
        known = ", ".join(u.get("email", "?") for u in await store.list_users(limit=20)) or "none yet"
        print(f"No local account for {args.owner}. Sign in to the local app once with it, or pass --owner. "
              f"Local accounts: {known}", file=sys.stderr)
        return 2

    if args.style:
        style = (pathlib.Path(args.style[1:]).read_text(encoding="utf-8") if args.style.startswith("@") else args.style)
        fields = {**fields, "style": " ".join(style.split()), "style_label": args.style_label[:40]}
    if args.names:
        called = [n.strip() for n in args.names.split(",") if n.strip()]
        fields = {**fields, "hosts": [{**h, "name": n} for h, n in zip(fields["hosts"], called)] + fields["hosts"][len(called):]}
    source, names = await _source(args)
    source = source[: settings.max_source_chars]
    if args.voices:
        given = [v.strip() for v in args.voices.split(",")]
        fields = {**fields, "hosts": [{**h, **({"voice": v, "gender": ""} if v else {})}
                                      for h, v in zip(fields["hosts"], given)] + fields["hosts"][len(given):]}
    req = ShowRequest(source=source, minutes=args.minutes, language=args.language, source_names=names,
                      stance=args.stance, cite=not args.no_cite, **fields)
    from app import voices as voices_mod
    try:
        await voices_mod.check_hosts(store, owner["uid"], req.hosts)     # theirs, and fills each custom voice's stand-in
    except voices_mod.VoiceError as exc:
        print(f"{exc}", file=sys.stderr)
        return 2
    show_id = secrets.token_urlsafe(9)
    now = time.time()
    title = app_main._working_title(req, source)
    # The same document the Create screen's pod gets (main.create_show), made headless.
    doc = {
        "id": show_id,
        "owner_uid": owner["uid"],
        "owner_name": owner.get("name", ""),
        "credits_per_minute": 0,
        "visibility": "private",
        "shared_with": [],
        "template": args.template,
        "album_ids": [],
        "tags": ["headless"],
        "status": "live",
        "ended_reason": None,
        "created_at": now,
        "started_at": now,
        "ended_at": None,
        "request": req.model_dump(exclude={"source"}),
        "source": {"chars": len(source), "names": names or [title]},
        "title": title,
        "tagline": "",
        "about": "",
        "accent": req.accent or accent_for(req.vibe, req.style),
        "vibe": req.vibe,
        "style": req.style,
        "style_label": req.style_label or style_label(req.vibe),
        "style_history": [],
        "hosts": [{"name": h.name, "persona": h.persona, "voice": h.voice, "gender": h.gender} for h in req.hosts],
        "beats": [],
        "minutes": req.minutes,
        "language": req.language,
        "credits_charged": 0,
        "samples": 0,
        "duration_s": 0,
        "audio": None,
        "counts": {},
        "intro": dict(app_main.AUTO_INTRO),
    }
    theme, tail, doc["music"] = await app_main._live_music(owner["uid"], doc["intro"], music_mood_for(req.vibe, args.template), show_id)
    await store.create_show(doc)
    await store.put_text(show_id, "source.txt", source)

    print(f"making {show_id}: {TEMPLATES_BY_ID[args.template]['label']}, about {req.minutes} min, "
          f"for {args.owner} ...", flush=True)
    started = time.monotonic()
    room = ShowRoom(doc=doc, request=req, source=source, gemini=app_main.gemini(), settings=settings, store=store,
                    on_closed=lambda _id: None, headless=not args.live, intro=theme, outro=tail)
    heard: dict = {}
    try:
        if args.live:
            heard = await _listen(room, owner, args.interrupt)
        while not room.finalized.is_set():
            try:
                await asyncio.wait_for(room.finalized.wait(), timeout=20)
            except asyncio.TimeoutError:
                print(f"  {room.state}: {room.clock.audio_end / room.rate:5.0f}s voiced, "
                      f"{len(room.segments)} segments", flush=True)
    finally:
        segments = dict(room.segments)
        room.close()
        await app_main.gemini().finish_cache_deletes()     # this process is about to exit

    done = room.doc
    print(f"{done.get('status')} ({done.get('ended_reason')}): \"{done.get('title')}\", "
          f"{done.get('duration_s', 0):.0f}s of audio, made in {time.monotonic() - started:.0f}s")
    if heard:
        print(f"  live: ran dry for {heard['dry']:.1f}s in all (longest stretch {heard['worst']:.1f}s) | "
              f"producer's notes: {', '.join(heard['interrupts']) or 'none'}"
              + (f" | never reached: {', '.join(heard['missed'])}" if heard["missed"] else ""))
    print(f"  listen: /show/{show_id} in the local app, signed in as {args.owner}")
    if args.script:
        pathlib.Path(args.script).write_text(_script(done, segments), encoding="utf-8")
        print(f"  script: {args.script}")
    return 0 if done.get("status") == "finished" and done.get("audio") else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

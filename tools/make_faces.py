"""Draw the house cast's faces (app/house.py, upgrade 1 of docs/plans/demo-upgrades.md).

Each host in catalog.CAST is drawn once with gemini-3.1-flash-image in one house style (soft flat
vector, the Dusk palette, head and shoulders, an original fictional person), then that picture is
edited into three more frames with everything but the face kept identical: lips parted (half),
mouth open (open) and eyes closed (blink). The four frames are saved as 512x512 JPEGs at
static/faces/house/<id>/{closed,half,open,blink}.jpg and the host is recorded in
app/house_faces.json. Both are committed, like static/voices/house: this runs once.

    python -m tools.make_faces                       # draw the hosts that have no face yet
    python -m tools.make_faces --only comedian,dre
    python -m tools.make_faces --limit 3             # the first three still missing
    python -m tools.make_faces --redo historian      # draw one again
    python -m tools.make_faces --env path/to/.env    # where GEMINI_API_KEY is (default: the project's .env)

Safe to re-run: a host whose four frames exist is skipped. A 429 (the spending cap) stops the run
cleanly after the frames already saved; what was done is reported.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google import genai  # noqa: E402
from google.genai import errors, types  # noqa: E402

from app import faces, house  # noqa: E402
from app.catalog import CAST, PERSONA_PRESETS_BY_ID  # noqa: E402

MODEL = "gemini-3.1-flash-image"
STYLE_ID = house.FACE_STYLE
# The house style, the edits and the picture work are app/faces.py's, shared with the faces people draw
# for their own personas: ONE style for everyone.
STYLE, EDITS, EDIT_PROMPT = faces.STYLE, faces.EDITS, faces.EDIT_PROMPT

# Who they are to look at: age, hair, face, clothes. Permanent traits only; the mood is the style's.
LOOKS = {
    "neuroscientist": "an East Asian woman in her early forties, sleek dark bob with a side part, thin round glasses, slate blouse, composed",
    "coach": "a Black man in his late thirties, close-cropped hair, trimmed beard, athletic shoulders, amber quarter-zip, confident jaw",
    "hype-bestie": "a young woman in her mid twenties, big voluminous curly hair, gold hoop earrings, rose jacket, bright eyes",
    "voice-of-reason": "a Black woman in her early thirties, braids gathered in a high bun, small stud earrings, plum turtleneck, level gaze",
    "historian": "a white man in his early sixties, silver hair swept back, neat grey beard, tweed jacket with elbow patches and a bow tie, an amused brow",
    "tech-explainer": "a Latino man in his early thirties, tousled dark hair, light stubble, hoodie over a tee, open friendly face",
    "speaker": "a Black woman in her late forties, short natural hair, statement earrings, amber blazer, poised",
    "money": "a Latina woman in her forties, dark hair in a low ponytail, warm smile lines, slate cardigan over a white shirt",
    "pastor": "a Black man in his fifties, greying temples, a broad kind face, dark jacket over an open-collar shirt",
    "detective": "a white woman in her late fifties, grey-blonde hair cut short, sharp cheekbones, dark trench coat with the collar up, watchful",
    "chef": "a Latino man in his forties, dark hair tied back, full beard, chef's whites with a rolled neckerchief, warm",
    "comedian": "a Korean American woman in her early thirties, blunt black bob with micro-bangs, leather jacket, one eyebrow slightly raised, a half-smirk",
    "storyteller": "a white man in his late seventies, bald on top with white hair at the sides, bushy white moustache, flannel shirt and suspenders, kind eyes",
    "mia": "a South Asian woman in her early thirties, long wavy dark hair over one shoulder, hoop earrings, rose knit sweater, playful",
    "jordan": "a white man in his mid thirties, short brown hair, light beard, denim shirt, relaxed half-smile",
    "dre": "a Black man in his late twenties, short twists, a thin chain, slate bomber jacket, laid-back",
    "ivy": "a white woman in her late twenties, auburn hair in a loose bun, freckles, plum crewneck, head tilted a touch, curious",
    "ravi": "a South Asian man in his mid forties, neat black hair greying at the temples, rectangular glasses, slate collar under a sweater, patient",
}

# Debate night and the talk show first: the pods the demo opens on.
FIRST = ["comedian", "historian", "hype-bestie"]


class SpendingCap(RuntimeError):
    """Google said 429: out of quota or over the cap. Nothing more will come back this run."""


def _api_key(env_path: Path) -> str:
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key and env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("GEMINI_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    return key


def _load() -> list[dict]:
    return json.loads(house.FACES.read_text(encoding="utf-8")) if house.FACES.exists() else []


def _save(entries: list[dict]) -> None:
    order = {c["id"]: i for i, c in enumerate(CAST)}
    house.FACES.write_text(json.dumps(sorted(entries, key=lambda e: order.get(e["id"], 99)), indent=2) + "\n",
                           encoding="utf-8")


def _image(response) -> bytes:
    """The one image in a response, or a RuntimeError saying what came back instead."""
    for cand in response.candidates or []:
        for part in (cand.content.parts if cand.content else []) or []:
            if part.inline_data and part.inline_data.data:
                return part.inline_data.data
    text = " ".join(p.text for c in response.candidates or [] for p in (c.content.parts if c.content else []) or [] if p.text)
    reason = getattr(response.candidates[0], "finish_reason", "") if response.candidates else "no candidates"
    raise RuntimeError(f"no image came back ({reason}; {text[:160]!r})")


def _call(client: genai.Client, contents: list, base: bytes | None = None) -> bytes:
    """One image from the model, retried on a passing failure, never on a 429."""
    cfg = types.GenerateContentConfig(response_modalities=["IMAGE"], image_config=types.ImageConfig(aspect_ratio="1:1"))
    for attempt in (1, 2, 3):
        try:
            return faces.square_jpeg(_image(client.models.generate_content(model=MODEL, contents=contents, config=cfg)), base)
        except errors.APIError as exc:
            if exc.code == 429:
                raise SpendingCap(str(exc)[:200]) from exc
            if attempt == 3:
                raise
        except RuntimeError:
            if attempt == 3:
                raise
        time.sleep(4 * attempt)
    raise AssertionError("unreachable")


def make_one(client: genai.Client, cast_id: str, folder: Path, redo: bool) -> int:
    """Draw this host's missing frames. Returns how many images were made."""
    preset = PERSONA_PRESETS_BY_ID[cast_id]
    folder.mkdir(parents=True, exist_ok=True)
    closed = folder / "closed.jpg"
    made = 0
    if redo or not closed.exists():
        prompt = f"{STYLE} Portrait of {preset['name']}: {LOOKS[cast_id]}. Who they are: {preset['persona']} {faces.ORIGINAL} Mouth closed."
        closed.write_bytes(_call(client, [prompt]))
        made += 1
        for frame in EDITS:
            (folder / f"{frame}.jpg").unlink(missing_ok=True)     # the other frames must come from this picture
        print(f"  {cast_id}: closed", flush=True)
    original = closed.read_bytes()
    base = types.Part.from_bytes(data=original, mime_type="image/jpeg")
    for frame, change in EDITS.items():
        path = folder / f"{frame}.jpg"
        if path.exists():
            continue
        path.write_bytes(_call(client, [base, EDIT_PROMPT.format(change=change)], original))
        made += 1
        print(f"  {cast_id}: {frame}", flush=True)
    return made


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", default="", help="cast ids, comma-separated")
    ap.add_argument("--redo", default="", help="cast ids to draw again, comma-separated")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many hosts")
    ap.add_argument("--env", default=str(Path(__file__).resolve().parent.parent / ".env"), help="the .env with GEMINI_API_KEY")
    args = ap.parse_args()
    only = {x for x in args.only.split(",") if x}
    redo = {x for x in args.redo.split(",") if x}
    unknown = (only | redo) - set(LOOKS)
    if unknown:
        print(f"No house host called {', '.join(sorted(unknown))}. There are: {', '.join(LOOKS)}", file=sys.stderr)
        return 2
    key = _api_key(Path(args.env))
    if not key:
        print(f"GEMINI_API_KEY is not set, and not in {args.env}", file=sys.stderr)
        return 2

    client = genai.Client(api_key=key)
    entries = _load()
    order = FIRST + [c["id"] for c in CAST if c["id"] not in FIRST]
    todo = [cid for cid in order if (not only or cid in only) and (cid in redo or not house.has_face(cid))]
    if args.limit:
        todo = todo[: args.limit]
    skipped = [c["id"] for c in CAST if (not only or c["id"] in only) and c["id"] not in todo]
    done, images, failed, capped = [], 0, [], False
    for cid in todo:
        folder = house.FACES_DIR / cid
        try:
            images += make_one(client, cid, folder, cid in redo)
        except SpendingCap as exc:
            print(f"Stopped at {cid}: Google said 429 ({exc}). Frames made so far are kept.", file=sys.stderr)
            capped = True
            break
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{cid} ({str(exc)[:140]})")
            continue
        entries = [e for e in entries if e["id"] != cid] + [{
            "id": cid, "name": PERSONA_PRESETS_BY_ID[cid]["name"], "style": STYLE_ID, "made": date.today().isoformat()}]
        _save(entries)                          # each host as it lands, so a stop loses nothing
        done.append(cid)
        print(f"{PERSONA_PRESETS_BY_ID[cid]['name']}: 4 frames in {folder.relative_to(house.FACES_DIR.parent.parent.parent)}", flush=True)
    print(f"{len(done)} hosts drawn ({images} images), {len(skipped)} already there, {len(failed)} failed"
          + (": " + "; ".join(failed) if failed else "") + ("; stopped by a 429" if capped else ""))
    return 1 if failed or capped else 0


if __name__ == "__main__":
    raise SystemExit(main())

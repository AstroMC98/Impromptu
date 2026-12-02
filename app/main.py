"""HTTP + WebSocket surface.

Pages (all serve the single-page UI)
GET  /  /explore  /discover  /following  /new  /login  /personas  /styles  /rulebooks  /connections  /admin  /briefings
GET  /albums  /stats  /show/{id}  /show/{id}/stats  /album/{id}  /creator/{uid}  /invite/{uid}
GET  /memo  /intro                         make a pod from a voice memo; your show intro
GET  /cohost  /cohost/{id}               co-host live: set up a call, then the call itself

API ("you" = the signed-in user; pods are visible per accounts.can_view)
GET    /health  /healthz                 (on Cloud Run only /health reaches the app)
GET    /api/options                      voices, presets, templates, sign-in config, you
POST   /api/auth/firebase {id_token}     sign in with a Firebase ID token
POST   /api/auth/dev {email, name}       AUTH_MODE=dev only
POST   /api/auth/seat {email, password}  a demo seat, by hand (passes.py; the QR route is GET|POST /pass/{token})
DELETE /api/auth/session                 sign out
GET    /api/me    /api/me/ledger         your account, pending requests, credit history
POST   /api/me/credits/reset             demo: top your credits back up to DEMO_RESET_CREDITS
GET|POST /api/personas  PUT|DELETE /api/personas/{id}   your speaker personas (with private notes)
POST|DELETE /api/personas/{id}/face      draw a persona's face from its description, or take it off (faces.py)
GET    /api/faces/{uid}/{id}/{v}/{frame}.jpg   one frame of a drawn face: public, cacheable
GET|POST /api/styles    PUT|DELETE /api/styles/{id}     your styles
GET|POST /api/rulebooks PUT|DELETE /api/rulebooks/{id}  your rulebooks: named sets of hard rules
GET    /api/voices                       your custom voices and the house ones (voices.py)
POST   /api/voices {label, description, gender, accent}   design a voice (waits for keep)
POST   /api/voices/{id}/keep  POST /api/voices/{id}/adjust {instruction}
POST   /api/voices/own  (multipart: sample, consent, locale, gender, agreed)   your own voice (VOICE_CLONING)
GET    /api/voices/consent                the consent sentence in each language Google takes
GET    /api/voices/{id}/sample           a custom voice's preview (yours or a house voice)
DELETE /api/voices/{id}                  delete one of your voices
GET|POST /api/setups    PUT|DELETE /api/setups/{id}     your setups: a whole New pod screen kept under a name
GET|POST /api/callsetups PUT|DELETE /api/callsetups/{id} the same for the Co-host screen
GET|POST /api/memosetups PUT|DELETE /api/memosetups/{id} and for the Voice memo screen
GET    /api/connections                  connected, incoming, outgoing
POST   /api/connections {email|uid}      send (or accept) a request
POST   /api/connections/{uid}/accept     DELETE /api/connections/{uid}
GET    /api/users/{uid}                  name and photo, for invite links
POST   /api/extract                      files / photos / a link -> text for the source box
POST   /api/shows {request, live, visibility, shared_with, template}
                                         create a pod (needs credits); live charges them now
GET    /api/shows?scope=mine|shared|public
GET    /api/shows/{id}                   the pod (plus transcript etc. once it's over)
PATCH  /api/shows/{id} {visibility, shared_with}   owner
PATCH  /api/shows/{id}/organize {album_ids?, tags?}  owner
GET    /api/shows/{id}/stats             owner: listeners, drop-off, replays, who listened
POST   /api/shows/{id}/listen {sid, pos, played, ended?, lid?}   replay progress (sendBeacon-safe)
POST   /api/shows/{id}/transcribe        producer, live: a spoken question (audio clip) -> text
GET|POST /api/albums   GET|PUT|DELETE /api/albums/{id}   albums (playlists of your pods)
GET    /api/creators/{uid}               a creator's pods and albums you can see, subscriber count
GET|POST /api/subscriptions  DELETE /api/subscriptions/{kind}/{id}   creators and albums you follow
GET    /api/feed   POST /api/feed/seen   pods from your subscriptions; "new" since you last looked
GET    /api/me/stats                     your pods' listening at a glance, subscriber counts
POST   /api/shows/{id}/start             owner: take a draft live (charges credits)
POST   /api/shows/{id}/continue {topic?}  owner: the next episode, from where this one left off
                                         (same setup; the hosts' offer or your topic; charges credits)
DELETE /api/shows/{id}                   owner or admin
POST   /api/shows/{id}/context           signed-in listeners: text|file|link|photo (+ optional call-in)
GET    /api/shows/{id}/audio             the MP3 (so far, while live); ?raw=1 owner: a co-hosted
                                         call before it was edited
POST   /api/cohost {request, visibility, shared_with}   start a call with an AI co-host (credits)
POST   /api/memos  (multipart: audio, options=MemoOptions JSON)   a pod from a voice memo
                                         (needs credits; charged now, or at produce if reviewed)
POST   /api/memos/{id}/produce {title?, beats?, excluded_findings?, minutes?, music?}
                                         owner: make a reviewed memo pod, or try a failed one again
GET    /api/memos/{id}/audio             owner: the memo as it was recorded
GET    /api/me/music                     music made for you (to reuse as "mine:<id>")
GET|PUT|DELETE /api/me/intro {show_name, intro_line, music, enabled}   your saved show intro
GET    /api/admin/users?q=               admin
POST   /api/admin/users/{uid}/credits {amount, note}   admin
GET    /api/admin/invites  POST {email, note}  DELETE /api/admin/invites/{email}   admin: who may create an account
GET    /api/admin/links    POST {note, days, max_uses}  DELETE /api/admin/links/{id}  admin: open-door /join links
GET    /api/admin/seats    POST /api/admin/seats/prepare   admin: the demo seats, their passes and sign-in details
GET    /api/briefings                    your briefings (private, kept 48 h), schedule, templates
POST   /api/briefings {template_id, minutes?, tz}   make one now: it goes live (1 credit / 5 min)
PUT    /api/briefings/schedule {enabled, time, days, tz, template_id, minutes}   have one ready daily
GET|POST /api/briefing-templates  PUT|DELETE /api/briefing-templates/{id}   your briefing templates
GET|POST /api/watches  PATCH|DELETE /api/watches/{id}  POST /api/watches/{id}/check
                                         sites to monitor and links to watch, for briefings
WS     /ws/show/{id}                     one connection per listener of a live pod
WS     /ws/cohost/{id}                   the owner's phone on a co-host call (protocol: cohost.py)

WebSocket protocol
  close codes: 4401 sign in, 4403 no access, 4404 no such show,
               4409 not live (load it over HTTP), 4429 full or flooding,
               1013 fell too far behind (reconnect), 1012 server restarting
  roles: producer (the owner), listener (signed in), visitor (public pod, signed out:
         can listen and react, not call in)
  browser -> server (JSON, first message must be join)
    {"type": "join", "have_from"?, "have_to"?, "lid"?}   have_*: samples already held;
                                                  lid: the browser's listener id (stats)
    {"type": "player", "playing": bool}
    {"type": "comment", "text", "client_id", "check"?}   check: "Check that": verify a claim
                                                  (text may be empty: the hosts' last line)
    {"type": "react", "n": 1-10}
    {"type": "restyle", "vibe"? | "style"?}       producer
    {"type": "end", "mode": "wrap" | "now"}       producer: wrap = the full sign-off soon;
                                                  now = the segment on air finishes, then a two-line goodbye
    {"type": "interrupt", "at", "kind", "text"?}  producer: a note to the hosts, off air. Nothing
                                                  is cut: the segment on air finishes and the next
                                                  one turns toward it. kind ask | deeper | steer |
                                                  move_on; `at` is the producer's playhead
    {"type": "remove_comment", "id"}              producer
  server -> browser
    JSON: snapshot | status | plan | segment | line | segment_end | chapter | comment |
          context | restyle | react | tick | ended | saved | error
          line {seq, idx, at}: line idx of segment seq starts `at` samples into it
          (each line is voiced on its own, so captions follow the audio exactly)
    binary: <seq:u32 LE><start_sample:u32 LE> + raw 24 kHz mono s16le PCM
            (seq 0: the intro theme, before the first segment)

Every pod opens with an intro: the theme (music.theme_for: the creator's saved show
intro's, else a library pack that suits the pod) and the hosts' spoken welcome.
"""
from __future__ import annotations

import asyncio
import io
import html
import json
import logging
import math
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from starlette.requests import HTTPConnection
from fastapi.staticfiles import StaticFiles

from . import feedback, sources
from . import ingest as ingest_mod
from . import memo as memo_mod
from . import memory
from . import notebook
from . import notes as notes_mod
from . import passes as passes_mod
from .accounts import Accounts, SignupsClosed, User, join_link_open as _join_link_open, published
from .auth import COOKIE, SESSION_MAX_AGE, Auth, AuthError, client_ip, same_origin
from . import stats as stats_mod
from . import briefing
from . import faces as faces_mod
from . import house as house_mod
from . import voices as voices_mod
from . import wake as wake_mod
from . import watch as watch_mod
from .catalog import is_custom_voice
from .catalog import (
    COHOST_MODES, COHOST_MODES_BY_ID, GENDERS, HOST_COLORS, INTRO_OPENINGS, INTRO_OPENINGS_BY_ID, LANGUAGES_COMMON,
    LANGUAGES_MORE, MUSIC_MOODS, PERSONA_PRESETS, STYLE_PRESETS, TEMPLATES,
    TEMPLATES_BY_ID, VOICE_GENDER, VOICE_INFO, VOICES, accent_for, music_mood_for, style_label,
)
from .cohost import FRAME_BYTES, CohostSession, Cohosts, cast_cohost, mic_bucket
from .config import settings
from .limits import (
    COMMENT_CHARS, FACE_DRAWS_PER_PERSONA, FACE_DRAWS_PER_USER, GUEST_CONTEXT, MEMO_UPLOADS, NAME_CHARS, NOTES_BRIEFS,
    PRODUCER_CONTEXT, VOICE_MAKES, WS_MESSAGE_BYTES, Limiter,
)
from .llm import Gemini
from .mixer import intro_sting, outro_tail
from .prompts import follow_on_brief
from .models import (
    NOTES_CHARS, AlbumIn, CallSetupIn, CohostNotes, ContextItem, HostRequest, MemoOptions, MemoSetupIn, VoiceAdjustIn, VoiceDesignIn, NewCohost, ContinueShow, NewShow, Organize,
    PersonaIn, ProduceMemo,
    RulebookIn, SetupIn, ShareSettings, ShowIntroIn, ShowRequest, StyleIn,
)
from .music import MINE, Library, theme_for
from .room import Conn, Rooms, ShowRoom, style_revisions
from .sources import AUDIO_EXTENSIONS, IMAGE_EXTENSIONS, SUPPORTED, SourceError, sniff_audio
from .store import InsufficientCredits, make_store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("podcasts")

STATIC = Path(__file__).resolve().parent.parent / "static"
INDEX = STATIC / "index.html"
MAX_SAVED_ITEMS = 50          # personas or styles per user
MAX_ALBUMS = 50               # per user
MAX_TAGS, TAG_CHARS = 12, 30
SIGN_IN_LIMIT = Limiter(rate=10 / 60, burst=10)
LISTEN_LIMIT = Limiter(rate=1 / 4, burst=4)   # replay progress reports, per playback
TRANSCRIBE_LIMIT = Limiter(rate=1 / 3, burst=3)
MAX_QUESTION_BYTES = 2 * 1024 * 1024           # about a minute of compressed speech
# Browser recordings, as Gemini's audio input names them.
AUDIO_TYPES = {"audio/webm": "audio/webm", "audio/ogg": "audio/ogg", "audio/mp4": "audio/m4a",
               "audio/m4a": "audio/m4a", "audio/x-m4a": "audio/m4a", "audio/aac": "audio/aac",
               "audio/wav": "audio/wav", "audio/x-wav": "audio/wav", "audio/wave": "audio/wav",
               "audio/mpeg": "audio/mp3"}
_TOKEN = re.compile(r"^[A-Za-z0-9]{6,40}$")

store = make_store(settings)
auth = Auth(settings)
accounts = Accounts(store, settings.admins, settings.signup_credits, settings.open_signups)
rooms = Rooms()
renders = memo_mod.Renders(settings.max_renders)
library = Library.load(settings.music_dir)
cohosts = Cohosts()
briefs = notes_mod.Briefs()
_gemini: Gemini | None = None


def gemini() -> Gemini:
    global _gemini
    if _gemini is None:
        _gemini = Gemini(settings)
    return _gemini


def gemini_or_none() -> Gemini | None:
    try:
        return gemini()
    except RuntimeError:
        return None


@asynccontextmanager
async def lifespan(_: FastAPI):
    await asyncio.to_thread(sources.tls)      # the fetchers' TLS context, built once and off the event loop
    stale = await store.mark_interrupted(set())
    if stale:
        log.info("marked %d shows that were live before a restart as interrupted", stale)
    swept = await memo_mod.sweep(store, accounts)
    if swept:
        log.info("marked %d memo pods that were being made before a restart as failed", swept)
    briefings = asyncio.create_task(_briefing_loop())
    tidy = asyncio.create_task(_voice_tidy_loop()) if settings.voice_tidy and settings.gemini_api_key else None
    yield
    briefings.cancel()
    if tidy:
        tidy.cancel()
    await asyncio.gather(rooms.shutdown(timeout=6.0), cohosts.shutdown(timeout=6.0), renders.shutdown(timeout=6.0))


app = FastAPI(title="Impromptu", lifespan=lifespan)


@app.exception_handler(voices_mod.VoiceError)
async def _voice_error(_: Request, exc: voices_mod.VoiceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)})


@app.exception_handler(faces_mod.FaceError)
async def _face_error(_: Request, exc: faces_mod.FaceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": str(exc)})
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def no_stale_ui(request: Request, call_next):
    """No build step means no hashed file names; make browsers revalidate after a deploy."""
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# ---- helpers -------------------------------------------------------------------

async def current_user(conn: HTTPConnection) -> User | None:
    uid = auth.session_uid(conn.cookies.get(COOKIE))
    if not passes_mod.session_ok(settings, uid):     # a seat pass's session ends with the passes
        return None
    return await accounts.get(uid)


async def require_user(request: Request) -> User:
    user = await current_user(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in first.")
    return user


def _require_origin(request: Request) -> None:
    if not same_origin(request.headers):
        raise HTTPException(status_code=403, detail="Cross-site request blocked.")


async def _check_hosts(uid: str, hosts: list[HostRequest], *, lenient: bool = False) -> None:
    """Every host on the way in: its custom voice must be the user's (voices.check_hosts, which
    fills in the stand-in) and its face one of their personas' (faces.check_hosts), in place."""
    await voices_mod.check_hosts(store, uid, hosts, lenient=lenient)
    await faces_mod.check_hosts(store, uid, hosts)


def _ip(request: Request) -> str:
    return client_ip(request.headers, request.client.host if request.client else None)


def _rate(research: bool = False) -> float:
    """Credits per minute: Research on (the hosts look things up live) costs more."""
    return settings.credits_per_minute + (settings.research_credits_per_minute if research else 0.0)


def _cost(minutes: int, research: bool = False) -> int:
    return max(1, math.ceil(minutes * _rate(research)))


async def _show_doc(show_id: str) -> tuple[dict, ShowRoom | None]:
    room = rooms.get(show_id)
    live = renders.get(show_id) or cohosts.get(show_id)
    doc = room.doc if room else live.doc if live else await store.get_show(show_id)
    if not doc:
        raise HTTPException(status_code=404, detail="No such pod.")
    return doc, room


async def _viewable(request: Request, show_id: str) -> tuple[dict, ShowRoom | None, User | None]:
    doc, room = await _show_doc(show_id)
    user = await current_user(request)
    if not await accounts.can_view(user, doc):
        if user is None:
            raise HTTPException(status_code=401, detail="Sign in to listen to this pod.")
        raise HTTPException(status_code=404, detail="No such pod, or it isn't shared with you.")
    return doc, room, user


def _owner(doc: dict, user: User) -> None:
    if doc.get("owner_uid") != user.uid:
        raise HTTPException(status_code=403, detail="Only the pod's creator can do that.")


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (title or "episode").lower()).strip("-")[:60] or "episode"


def _working_title(req: ShowRequest, source: str) -> str:
    if req.source_names:
        first = req.source_names[0]
    else:
        first = source.strip().splitlines()[0] if source.strip() else "New pod"
    return first if len(first) <= 60 else first[:59].rstrip() + "…"


def _clean_tags(tags: list[str]) -> list[str]:
    """Free-form labels: trimmed, one space between words, no repeats (ignoring case)."""
    out: dict[str, str] = {}
    for t in tags:
        t = re.sub(r"\s+", " ", str(t)).strip().lstrip("#")[:TAG_CHARS]
        if t and t.casefold() not in out:
            out[t.casefold()] = t
    return list(out.values())[:MAX_TAGS]


def _public_request(req: dict) -> dict:
    """What a pod was asked for, minus anything private: a persona's own notes stay
    with its owner and the writers, and so does a memo pod's direction (it quotes
    the memo)."""
    def public(h: dict) -> dict:
        return {**{k: v for k, v in h.items() if k != "context"}, "has_notes": bool(h.get("context"))}
    out = {**{k: v for k, v in req.items() if k not in ("direction", "hard_rules", "creator")},
           "hosts": [public(h) for h in req.get("hosts", [])], "has_rules": bool(req.get("hard_rules"))}
    if isinstance(req.get("host"), dict):   # a co-hosted call's co-host
        out["host"] = public(req["host"])
    return out


def _token(value) -> str | None:
    value = str(value or "")
    return value if _TOKEN.match(value) else None


def _fresh(doc: dict) -> dict:
    """A live pod's room (or a memo pod's render, or a call's session) has the up-to-date document."""
    live = rooms.get(doc["id"]) or renders.get(doc["id"]) or cohosts.get(doc["id"])
    return live.doc if live else doc


def _recording(doc: dict) -> bool:
    """A co-hosted call that isn't an episode yet: only its owner sees it."""
    return doc.get("kind") == "cohost" and doc.get("status") in {"live", "editing"}


async def _visible(user: User | None, docs: list[dict], *, drafts: bool = False) -> list[dict]:
    """The pods `user` may see. drafts=True keeps the owner's unpublished pods too."""
    out = []
    for d in docs:
        d = _fresh(d)
        mine = user is not None and d.get("owner_uid") == user.uid
        if _recording(d) and not mine:
            continue
        if (drafts or published(d)) and await accounts.can_view(user, d):
            out.append(d)
    return out


async def _owned_album_ids(user: User, ids: list[str]) -> list[str]:
    mine = {a["id"] for a in await store.list_albums(owner_uid=user.uid)}
    return [i for i in dict.fromkeys(ids) if i in mine]


def _album_out(a: dict, pods: int | None = None) -> dict:
    keys = ("id", "title", "description", "visibility", "accent", "owner_uid", "owner_name", "created_at")
    return {**{k: a.get(k) for k in keys}, "pods": pods}


def _sub_id(uid: str, kind: str, target_id: str) -> str:
    return f"{uid}__{kind}__{target_id}"


async def _subscribed_to(user: User | None) -> set[tuple[str, str]]:
    if user is None:
        return set()
    return {(s["kind"], s["target_id"]) for s in await store.list_subscriptions(user.uid)}


async def _show_extras(doc: dict, user: User | None) -> dict:
    """The creator (to subscribe to) and the albums this pod is in that you can see."""
    owner_uid = doc.get("owner_uid", "")
    subs = await _subscribed_to(user)
    albums = []
    for album_id in doc.get("album_ids", []):
        album = await store.get_album(album_id)
        if album and await accounts.can_view(user, album):
            albums.append({"id": album["id"], "title": album["title"], "accent": album.get("accent")})
    owner = await accounts.get(owner_uid)
    takes_notes = False
    if settings.memory_on and user and user.uid != owner_uid and doc.get("kind", "pod") != "briefing":
        takes_notes = (await store.get_user(owner_uid) or {}).get("listener_notes") is not False
    return {
        "creator": {
            "takes_notes": takes_notes,
            **(owner.public() if owner else {"uid": owner_uid, "name": doc.get("owner_name", ""), "photo": ""}),
            "subscribers": await store.count_subscribers(f"creator:{owner_uid}"),
            "subscribed": ("creator", owner_uid) in subs,
            "you": bool(user and user.uid == owner_uid),
        },
        "albums": albums,
    }


def _public_doc(doc: dict) -> dict:
    return {
        "styles": style_revisions(doc),
        "id": doc["id"],
        "status": doc.get("status"),
        "ended_reason": doc.get("ended_reason"),
        "title": doc.get("title", ""),
        "tagline": doc.get("tagline", ""),
        "about": doc.get("about", ""),
        "accent": doc.get("accent"),
        "vibe": doc.get("vibe"),
        "style_label": doc.get("style_label", ""),
        "style": doc.get("style", ""),
        "minutes": doc.get("minutes"),
        "language": doc.get("language"),
        "hosts": doc.get("hosts", []),
        "beats": doc.get("beats", []),
        "next_up": doc.get("next_up", []),
        "continued_from": doc.get("continued_from"),
        "sources": doc.get("source", {}).get("names", []),
        "created_at": doc.get("created_at"),
        "duration_s": doc.get("duration_s", 0),
        "samples": doc.get("samples", 0),
        "has_audio": bool(doc.get("audio")),
        "counts": doc.get("counts", {}),
        "request": _public_request(doc.get("request", {})),
        "album_ids": doc.get("album_ids", []),
        "tags": doc.get("tags", []),
        "owner_uid": doc.get("owner_uid"),
        "owner_name": doc.get("owner_name", ""),
        "visibility": doc.get("visibility", "private"),
        "shared_with": doc.get("shared_with", []),
        "template": doc.get("template"),
        "kind": doc.get("kind", "pod"),
        "render": _public_render(doc),
        "show_notes": doc.get("show_notes"),
        "music": {k: v for k, v in (doc.get("music") or {}).items() if k in {"source", "label", "regions"}},
        "show_name": (doc.get("intro") or {}).get("show_name", ""),
        # someone's own voice speaks in it (voices.label): "an AI copy of <name>'s voice"
        "own_voice": doc.get("own_voice"),
        "expires_at": doc.get("expires_at"),
        "briefing": doc.get("briefing"),
        # co-hosted calls: how the editing went, and whether the unedited call is kept
        "edit": doc.get("edit"),
        "call_s": doc.get("call_s"),
        "has_raw_audio": bool(doc.get("raw_audio")),
    }


def _memo_for_owner(doc: dict) -> dict:
    """What only a memo pod's owner sees: what was heard in the memo, the research
    (with Google's Search Suggestions, which the grounding terms keep to the person
    who asked), the outline to review, and what they asked for."""
    memo = doc.get("memo") or {}
    return {
        "credit": memo.get("credit"), "duration_s": memo.get("duration_s"), "audio_url": f"/api/memos/{doc['id']}/audio",
        "brief": memo.get("brief"), "research": doc.get("research"), "excluded_findings": doc.get("research_excluded", []),
        "plan": doc.get("plan_draft"), "options": doc.get("memo_options"),
        "credits": {"pod": _cost(int(doc.get("minutes") or 15)), "music": settings.music_credits},
        "timings": (doc.get("render") or {}).get("timings", {}),     # seconds per stage
    }


def _public_render(doc: dict) -> dict | None:
    """How making a memo pod is going: stage, progress, what's happening, why it failed."""
    render = doc.get("render")
    return {k: render.get(k) for k in ("stage", "progress", "detail", "error", "review")} if render else None


def _list_item(d: dict) -> dict:
    room = rooms.get(d["id"])
    live = bool(room and room.ended_reason is None)
    return {
        "id": d["id"],
        "kind": d.get("kind", "pod"),
        "title": d.get("title", ""),
        "status": "live" if live else d.get("status"),
        "vibe": d.get("vibe"),
        "style_label": d.get("style_label", ""),
        "tagline": d.get("tagline", ""),
        "accent": d.get("accent"),
        "created_at": d.get("created_at"),
        "duration_s": d.get("duration_s", 0),
        "minutes": d.get("minutes"),
        "hosts": [h.get("name", "") for h in d.get("hosts", [])],
        "own_voice": d.get("own_voice"),
        "owner_uid": d.get("owner_uid"),
        "owner_name": d.get("owner_name", ""),
        "visibility": d.get("visibility", "private"),
        "tags": d.get("tags", []),
        "album_ids": d.get("album_ids", []),
        "render": {k: d["render"].get(k) for k in ("stage", "progress", "error")} if d.get("render") else None,
    }


def _start_room(doc: dict, req: ShowRequest, source: str, model: Gemini, intro: bytes = b"", outro: bytes = b"") -> ShowRoom:
    room = ShowRoom(doc=doc, request=req, source=source, gemini=model,
                    settings=settings, store=store, on_closed=rooms.remove, intro=intro, outro=outro)
    rooms.add(room)
    return room


# ---- intros and music ------------------------------------------------------------------

AUTO_INTRO = {"custom": False, "show_name": "", "intro_line": "", "music": "auto", "opening": "", "own_welcome": False}


async def _intro_for(user: User, use_saved: bool) -> dict:
    """The intro a new pod opens with: the creator's saved show intro, or automatic
    (a theme that suits the pod, and the hosts' own welcome)."""
    saved = (await store.get_user(user.uid) or {}).get("show_intro") if use_saved else None
    if saved and saved.get("enabled", True):
        return {"custom": True, "show_name": saved.get("show_name", ""), "intro_line": saved.get("intro_line", ""),
                "music": saved.get("music") or "auto", "opening": saved.get("opening") or "",
                "own_welcome": bool(saved.get("own_welcome"))}
    return dict(AUTO_INTRO)


async def _check_music(uid: str, choice: str, *, generate: bool = False) -> str:
    """A music choice the user may make (see models.MUSIC_CHARS), or 422."""
    choice = choice.strip() or "auto"
    if choice in {"auto", "none"} or library.get(choice):
        return choice
    if choice == "generate" and generate:
        if not settings.music_model:
            raise HTTPException(status_code=422, detail="Original music isn't available right now.")
        return choice
    if choice.startswith(MINE) and any(i.get("id") == choice[len(MINE):] for i in await store.list_items(uid, "music")):
        return choice
    raise HTTPException(status_code=422, detail="That music isn't available.")


async def _live_theme(uid: str, intro: dict, mood: str, seed: str) -> tuple[bytes, dict]:
    """The theme a live pod opens on, and a note on it. None to be had: no theme."""
    opening, _, info = await _live_music(uid, intro, mood, seed)
    return opening, info


async def _live_music(uid: str, intro: dict, mood: str, seed: str) -> tuple[bytes, bytes, dict]:
    """A live pod's music: the theme it opens on, the theme's ending it closes on, and a
    note on it. None to be had: no music."""
    try:
        cues, info = await theme_for(intro.get("music") or "auto", library=library, store=store, uid=uid,
                                     mood=mood, seed=seed, rate=settings.sample_rate)
        if cues is None or cues.intro is None:
            return b"", b"", {"source": "none"}
        opening = await asyncio.to_thread(intro_sting, cues.intro, settings.sample_rate)
        closing = await asyncio.to_thread(outro_tail, cues.outro, settings.sample_rate) if cues.outro is not None else b""
        return opening, closing, info
    except Exception:
        log.exception("no theme for pod %s", seed)
        return b"", b"", {"source": "none"}


def _check_capacity() -> Gemini:
    """Live pods and co-host calls share MAX_LIVE_SHOWS: each holds model sessions open."""
    if rooms.live_count() + cohosts.live_count() >= settings.max_live_shows:
        raise HTTPException(status_code=429, detail="Too many pods are live right now. Try again soon.")
    try:
        return gemini()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _check_render_capacity(user: User) -> Gemini:
    if renders.active_for(user.uid):
        raise HTTPException(status_code=409, detail="You already have a pod being made. Wait for it to finish.")
    if len(renders) >= settings.max_renders + settings.max_queued_renders:
        raise HTTPException(status_code=429, detail="The studio is busy right now. Try again in a few minutes.")
    try:
        return gemini()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


async def _charge_memo(user: User, doc: dict, pod: int, music: int) -> None:
    """A memo pod's minutes and, for original music, its music credits (a separate
    ledger entry, so it can come back on its own if the music doesn't work out)."""
    await _charge(user, pod, doc["id"])
    if music:
        try:
            await accounts.adjust_credits(user.uid, -music, reason="music", show_id=doc["id"], note="Original music")
        except InsufficientCredits as exc:
            await accounts.adjust_credits(user.uid, pod, reason="refund", show_id=doc["id"], note="Couldn't start")
            raise _broke((
                f"This pod needs {pod + music} credits with original music, and you have {exc.balance + pod}."
            )) from exc
    fields = {"credits_charged": pod, "music_credits_charged": music}
    doc.update(fields)
    await store.update_show(doc["id"], fields)


def _start_memo(doc: dict, model: Gemini, phase: str, edits: ProduceMemo | None = None) -> None:
    memo_mod.MemoJob(doc, store=store, accounts=accounts, gemini=model, settings=settings, library=library,
                     renders=renders).start(phase, edits)


def _bytes_response(request: Request, data: bytes, mime: str) -> Response:
    """In-memory audio with Range support (Safari won't play media without it)."""
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-store"}
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", request.headers.get("range", "").strip())
    if not match or not (match[1] or match[2]):
        return Response(data, media_type=mime, headers=headers)
    size = len(data)
    if match[1]:
        start, end = int(match[1]), min(size - 1, int(match[2]) if match[2] else size - 1)
    else:
        start, end = max(0, size - int(match[2])), size - 1
    if start >= size or start > end:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{size}"})
    return Response(data[start:end + 1], status_code=206, media_type=mime,
                    headers={**headers, "Content-Range": f"bytes {start}-{end}/{size}"})


def _broke(detail: str) -> HTTPException:
    """Not enough credits (402). On the demo, say where to top up."""
    if settings.demo_reset_credits > 0:
        detail += f" This is a demo: top up to {settings.demo_reset_credits} credits any time on the You page."
    return HTTPException(status_code=402, detail=detail)


async def _charge(user: User, cost: int, show_id: str) -> None:
    try:
        await accounts.adjust_credits(user.uid, -cost, reason="pod", show_id=show_id)
    except InsufficientCredits as exc:
        raise _broke((
            f"This pod needs {exc.needed} credits and you have {exc.balance}. "
            "Creating pods uses credits; listening and calling in are free."
        )) from exc


async def _clean_share_list(user: User, uids: list[str]) -> list[str]:
    """Pods can only be shared by name with your connections."""
    if not uids:
        return []
    mine = set(await accounts.connection_ids(user.uid))
    return [u for u in dict.fromkeys(uids) if u in mine]


def _set_session(res: Response, uid: str) -> None:
    res.set_cookie(COOKIE, auth.issue_session(uid), max_age=SESSION_MAX_AGE,
                   httponly=True, samesite="lax", secure=auth.secure, path="/")


# ---- pages ---------------------------------------------------------------------

def _index(request: Request) -> HTMLResponse:
    """The app's one page. Link previews need an absolute image URL, so it names its own address."""
    origin = (settings.public_url or str(request.base_url)).rstrip("/")
    page = INDEX.read_text(encoding="utf-8").replace("{{origin}}", html.escape(origin))
    return HTMLResponse(page, headers={"Referrer-Policy": "same-origin", "Cache-Control": "no-cache"})


@app.get("/favicon.ico", include_in_schema=False)
async def favicon() -> FileResponse:
    return FileResponse(STATIC / "brand" / "favicon.ico", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/")
@app.get("/explore")
@app.get("/discover")
@app.get("/following")
@app.get("/library")
@app.get("/you")
@app.get("/albums")
@app.get("/stats")
@app.get("/new")
@app.get("/memo")
@app.get("/intro")
@app.get("/cohost")
@app.get("/login")
@app.get("/personas")
@app.get("/you/voice")
@app.get("/memory")
@app.get("/notebook")
@app.get("/styles")
@app.get("/rulebooks")
@app.get("/connections")
@app.get("/admin")
async def page(request: Request) -> HTMLResponse:
    return _index(request)


@app.get("/show/{show_id}")
@app.get("/show/{show_id}/stats")
@app.get("/cohost/{show_id}")
@app.get("/album/{album_id}")
@app.get("/creator/{uid}")
@app.get("/invite/{uid}")
async def page_with_id(request: Request, show_id: str = "", uid: str = "", album_id: str = "") -> HTMLResponse:
    return _index(request)


# /health is the one to use on Cloud Run: its front end answers some paths ending in "z",
# /healthz among them, without ever reaching the container. /healthz stays for local tools.
@app.get("/health")
@app.get("/healthz")
async def healthz() -> dict:
    return {"ok": True, "live_shows": rooms.live_count(), "calls": cohosts.live_count()}


# ---- accounts --------------------------------------------------------------------

@app.get("/api/options")
async def options(request: Request) -> dict:
    user = await current_user(request)
    return {
        "voices": [{"name": k, "character": c, "gender": g} for k, (c, g) in VOICE_INFO.items()],
        "custom_voices": settings.custom_voices,      # Yours in the voice picker, and designing voices (voices.py)
        "house_voices": settings.house_voices,        # the House shelf: the house personas' designed voices
        "voice_cloning": settings.voice_cloning,      # your own voice (/you/voice)
        "custom_faces": settings.custom_faces,        # "Draw a face" on your personas (faces.py)
        "genders": list(GENDERS),
        "presets": STYLE_PRESETS,
        "templates": [{**t, "hosts": house_mod.cast(t["hosts"])} for t in TEMPLATES],   # designed voices (house.py)
        "persona_presets": house_mod.cast(PERSONA_PRESETS),
        "cohost_modes": [{k: m[k] for k in ("id", "label", "blurb", "accent")} for m in COHOST_MODES],
        "memory": settings.memory_on,
        "intro_openings": [{k: o[k] for k in ("id", "label", "blurb", "accent", "sample")} for o in INTRO_OPENINGS],
        "cohost_source_chars": settings.cohost_source_chars,
        "cohost_notes_max_chars": settings.cohost_notes_max_chars,
        "host_colors": HOST_COLORS,
        "languages": {"common": LANGUAGES_COMMON, "more": LANGUAGES_MORE},
        "file_types": SUPPORTED,
        "image_types": IMAGE_EXTENSIONS,
        "max_source_chars": settings.max_source_chars,
        "api_key_set": bool(settings.gemini_api_key),
        "models": {"script": settings.script_model, "tts": settings.tts_model},
        "credits_per_minute": settings.credits_per_minute,
        "demo_reset_credits": settings.demo_reset_credits,   # 0: no reset button
        "music": {
            "library": [p.public() for p in library.packs],
            "moods": MUSIC_MOODS,
            "generate": bool(settings.music_model),       # original music for memo pods...
            "credits": settings.music_credits,            # ...costs this much more
        },
        "memo": {
            "max_mb": settings.memo_max_mb,
            "max_seconds": settings.memo_max_seconds,
            "audio_types": sorted(set(AUDIO_EXTENSIONS.values())),
        },
        "research_credits_per_minute": settings.research_credits_per_minute,
        "research_max_per_show": settings.research_max_per_show,
        "auth": {
            "mode": auth.mode,
            "open_signups": settings.open_signups,     # false: new accounts need an admin's invitation...
            # ...or a join link, which this browser carries
            "join": bool(not settings.open_signups and await _join_link(request)),
            # demo seats sign in with email + password on the login page too (passes.py)
            "seat_domain": passes_mod.SEAT_DOMAIN if passes_mod.enabled(settings) else "",
            "firebase": {
                "apiKey": settings.firebase_api_key,
                "authDomain": settings.firebase_auth_domain or f"{settings.firebase_project_id}.firebaseapp.com",
                "projectId": settings.firebase_project_id,
            } if auth.mode == "firebase" else None,
        },
        "me": user.me() if user else None,
        "limits": {
            "comment_chars": COMMENT_CHARS,
            "name_chars": NAME_CHARS,
            "guest_text_chars": ingest_mod.GUEST.text_chars,
            "producer_text_chars": ingest_mod.PRODUCER.text_chars,
            "guest_file_mb": ingest_mod.GUEST.file_bytes // ingest_mod.MB,
            "producer_file_mb": ingest_mod.PRODUCER.file_bytes // ingest_mod.MB,
            "photo_mb": ingest_mod.PRODUCER.photo_bytes // ingest_mod.MB,
        },
    }


class FirebaseSignIn(BaseModel):
    id_token: str = Field(min_length=20, max_length=8000)


class DevSignIn(BaseModel):
    email: str = Field(min_length=3, max_length=120)
    name: str = Field(default="", max_length=60)


JOIN_COOKIE = "join"
JOIN_COOKIE_SECONDS = 24 * 3600
_JOIN_ID = re.compile(r"^[A-Za-z0-9_-]{8,128}$")


async def _join_link(request: Request) -> dict | None:
    """The open join link named by the browser's join cookie (set by /join/<id>), if any."""
    link_id = request.cookies.get(JOIN_COOKIE, "")
    if not _JOIN_ID.match(link_id):
        return None
    link = await store.get_join_link(link_id)
    return link if _join_link_open(link) else None


async def _admit(profile: dict, request: Request) -> tuple[User, dict | None]:
    """Sign a verified profile in. With signups closed, a join link the browser carries
    admits a newcomer (and is counted); otherwise accounts.sign_in applies the rules."""
    link = await _join_link(request) if not settings.open_signups else None
    newcomer = link is not None and await store.get_user(profile["uid"]) is None
    if newcomer:
        # Reserve the use before the account exists: the count is atomic (Firestore Increment,
        # a lock locally), so a burst of newcomers can't all squeeze through a link's last use.
        # A sign-in that fails after this keeps its use; the count errs on the closed side.
        try:
            used = await store.count_join_use(link["id"])
        except Exception as exc:                # the link was removed mid-way
            raise HTTPException(status_code=403, detail="That link has expired or been used up. Ask for a new one.") from exc
        if int(link.get("max_uses") or 0) and used > int(link["max_uses"]):
            raise HTTPException(status_code=403, detail="That link has been used up. Ask for a new one.")
    try:
        user = await accounts.sign_in(profile, admitted=link is not None, via=f"link:{link['id']}" if link else "")
    except SignupsClosed as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return user, link


@app.get("/join/{link_id}", include_in_schema=False)
async def join(link_id: str, request: Request) -> RedirectResponse:
    """An open-door link from the Admin page: remember it in a cookie and send the visitor
    to sign-in, where creating an account is allowed for them."""
    link = await store.get_join_link(link_id) if _JOIN_ID.match(link_id) else None
    if not _join_link_open(link):
        return RedirectResponse("/login?join=expired", status_code=303)
    res = RedirectResponse("/login?create=1", status_code=303)
    res.set_cookie(JOIN_COOKIE, link_id, max_age=JOIN_COOKIE_SECONDS, httponly=True, samesite="lax",
                   secure=auth.secure, path="/")
    return res


@app.post("/api/auth/firebase")
async def sign_in_firebase(body: FirebaseSignIn, request: Request) -> JSONResponse:
    _require_origin(request)
    if not SIGN_IN_LIMIT.take(_ip(request)):
        raise HTTPException(status_code=429, detail="Too many sign-in attempts. Wait a minute.")
    try:
        profile = await auth.verify_firebase(body.id_token)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    user, link = await _admit(profile, request)
    res = JSONResponse({"me": user.me()})
    _set_session(res, user.uid)
    if link:
        res.delete_cookie(JOIN_COOKIE, path="/")
    return res


@app.post("/api/auth/dev")
async def sign_in_dev(body: DevSignIn, request: Request) -> JSONResponse:
    if auth.mode != "dev":
        raise HTTPException(status_code=404, detail="Not found.")
    _require_origin(request)
    email = body.email.strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(status_code=422, detail="That doesn't look like an email address.")
    user, link = await _admit({
        "uid": Auth.dev_uid(email), "email": email, "name": body.name.strip() or email.split("@")[0],
    }, request)
    res = JSONResponse({"me": user.me()})
    _set_session(res, user.uid)
    if link:
        res.delete_cookie(JOIN_COOKIE, path="/")
    return res


PASS_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Take seat {seat}?</title><meta name="robots" content="noindex">
<style>body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#FBFBFD;color:#14161D;font:500 16px/1.5 Manrope,"Segoe UI",system-ui,sans-serif}}
main{{max-width:380px;padding:32px 24px;display:flex;flex-direction:column;gap:18px}}h1{{margin:0;font:500 32px/1.05 inherit;letter-spacing:-.04em}}
p{{margin:0;color:#535968}}button,a.q{{display:flex;justify-content:center;align-items:center;height:48px;border-radius:999px;border:0;font:700 15px/1 inherit;cursor:pointer;text-decoration:none}}
button{{background:#14161D;color:#fff}}a.q{{background:#EFF0F5;color:#14161D}}</style></head>
<body><main><h1>Take seat {seat}?</h1><p>You're signed in as <b>{name}</b>. This card signs you in as Seat {seat} instead; your own account stays as it is and you can sign back into it any time.</p>
<form method="post" action="/pass/{token}"><button type="submit">Take seat {seat}</button></form><a class="q" href="/">Keep my account</a></main></body></html>"""


def _seat_cookie(res: Response, uid: str) -> None:
    res.set_cookie(COOKIE, auth.issue_session(uid), max_age=passes_mod.cookie_max_age(settings, SESSION_MAX_AGE),
                   httponly=True, samesite="lax", secure=auth.secure, path="/")


async def _take_seat(token: str, request: Request) -> RedirectResponse:
    seat = passes_mod.seat_for(settings, token)
    if seat is None:
        raise HTTPException(status_code=404, detail="Not found.")
    if not SIGN_IN_LIMIT.take(_ip(request)):
        raise HTTPException(status_code=429, detail="Too many sign-in attempts. Wait a minute.")
    user = await passes_mod.admit(store, accounts, settings, seat)
    res = RedirectResponse(await passes_mod.landing(store, rooms, settings), status_code=303)
    res.headers["Cache-Control"] = "no-store"
    _seat_cookie(res, user.uid)
    return res


class SeatSignIn(BaseModel):
    email: str = Field(min_length=3, max_length=120)
    password: str = Field(min_length=1, max_length=80)


@app.post("/api/auth/seat")
async def sign_in_seat(body: SeatSignIn, request: Request) -> JSONResponse:
    """A demo seat by hand, for a phone that can't scan its card: the seat's email and the
    password the Admin page shows (passes.py). Works in every AUTH_MODE, since seats never
    go through Firebase; same limits and expiry as the QR route."""
    _require_origin(request)
    if not SIGN_IN_LIMIT.take(_ip(request)):
        raise HTTPException(status_code=429, detail="Too many sign-in attempts. Wait a minute.")
    seat = passes_mod.seat_for_login(settings, body.email, body.password)
    if seat is None:
        raise HTTPException(status_code=401, detail="That seat and password don't match, or the seats have closed.")
    user = await passes_mod.admit(store, accounts, settings, seat)
    res = JSONResponse({"me": user.me(), "landing": await passes_mod.landing(store, rooms, settings)})
    _seat_cookie(res, user.uid)
    return res


@app.get("/pass/{token}", include_in_schema=False)
async def seat_pass(token: str, request: Request) -> Response:
    """A printed seat pass (passes.py): sign the scanner into that seat and send them to the
    presenter's pod on air. 404 for anything that isn't a current pass, so the URL space gives
    nothing away. A phone that is already signed in isn't swapped by a GET (that would be a
    login-CSRF): it gets a page that asks, and the POST below does the swap."""
    if passes_mod.seat_for(settings, token) is None:
        raise HTTPException(status_code=404, detail="Not found.")
    current = await current_user(request)
    if current is not None and not passes_mod.is_seat(current.uid):
        page = PASS_PAGE.format(seat=passes_mod.seat_for(settings, token), name=html.escape(current.name), token=html.escape(token))
        return HTMLResponse(page, headers={"Cache-Control": "no-store"})
    return await _take_seat(token, request)


@app.post("/pass/{token}", include_in_schema=False)
async def seat_pass_confirm(token: str, request: Request) -> RedirectResponse:
    _require_origin(request)
    return await _take_seat(token, request)


@app.delete("/api/auth/session")
async def sign_out(request: Request) -> JSONResponse:
    _require_origin(request)
    res = JSONResponse({"ok": True})
    res.delete_cookie(COOKIE, path="/")
    return res


@app.get("/api/me")
async def me(request: Request) -> dict:
    user = await require_user(request)
    edges = await store.get_edges(user.uid)
    return {
        "me": user.me(),
        "incoming": sum(e.get("status") == "pending_in" for e in edges),
        "connections": sum(e.get("status") == "connected" for e in edges),
    }


@app.get("/api/me/ledger")
async def my_ledger(request: Request) -> dict:
    user = await require_user(request)
    return {"credits": user.credits, "entries": await store.ledger(user.uid, limit=100)}


@app.post("/api/me/credits/reset")
async def reset_my_credits(request: Request) -> dict:
    """Demo version: bring your balance back up to DEMO_RESET_CREDITS. Never takes credits away."""
    _require_origin(request)
    user = await require_user(request)
    if settings.demo_reset_credits <= 0:
        raise HTTPException(status_code=404, detail="Credits can't be reset here.")
    balance, added = await accounts.top_up_credits(user.uid, settings.demo_reset_credits, reason="reset",
                                                   note="Demo top-up")
    return {"credits": balance, "added": added}


# ---- personas and styles ------------------------------------------------------------

def _saved_item_routes(kind: str, model: type[BaseModel], noun: str) -> None:
    """GET/POST /api/{kind}, PUT/DELETE /api/{kind}/{id}. Bodies are validated
    against `model` by hand: a closure variable can't be a FastAPI annotation."""
    def clean(payload: dict) -> dict:
        try:
            data = model.model_validate(payload).model_dump()
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="; ".join(e["msg"] for e in exc.errors())) from exc
        if kind == "personas":
            if data.get("voice") not in VOICES and not is_custom_voice(data.get("voice")):
                data["voice"] = "auto"
            voice_gender = VOICE_GENDER.get(data["voice"])
            if voice_gender and data.get("gender") and data["gender"] != voice_gender:
                raise HTTPException(status_code=422, detail=(
                    f"{data['voice']} is a {voice_gender} voice. Pick a {data['gender']} voice, or Auto."))
            if voice_gender and not data.get("gender"):
                data["gender"] = voice_gender
        return {k: v.strip() if isinstance(v, str) else v for k, v in data.items()}

    async def check_voices(uid: str, data: dict) -> dict:
        """A custom voice anywhere in the item must be the user's own or a house voice."""
        if kind == "personas":
            rec = await voices_mod.check_voice(store, uid, data.get("voice", ""))
            if rec:
                if data.get("gender") and data["gender"] != rec.get("gender"):
                    raise HTTPException(status_code=422, detail=(
                        f"{rec.get('label') or 'That voice'} is a {rec.get('gender')} voice. Pick a {data['gender']} voice, or Auto."))
                data["gender"] = rec.get("gender") or data.get("gender", "")
        elif kind == "setups":
            await _check_hosts(uid, [HostRequest(**h) for h in data.get("hosts", [])])
        elif kind == "callsetups":
            await _check_hosts(uid, [HostRequest(**data["host"])])
        return data

    @app.get(f"/api/{kind}", name=f"list_{kind}")
    async def list_items(request: Request) -> dict:
        user = await require_user(request)
        return {"items": await store.list_items(user.uid, kind)}

    @app.post(f"/api/{kind}", name=f"create_{kind}")
    async def create_item(request: Request, payload: dict = Body(...)) -> dict:
        _require_origin(request)
        user = await require_user(request)
        data = await check_voices(user.uid, clean(payload))
        if len(await store.list_items(user.uid, kind)) >= MAX_SAVED_ITEMS:
            raise HTTPException(status_code=422, detail=f"You can keep up to {MAX_SAVED_ITEMS} {noun}s.")
        item = {"id": secrets.token_urlsafe(8), "created_at": time.time(), **data}
        await store.put_item(user.uid, kind, item)
        return item

    @app.put(f"/api/{kind}/{{item_id}}", name=f"update_{kind}")
    async def update_item(item_id: str, request: Request, payload: dict = Body(...)) -> dict:
        _require_origin(request)
        user = await require_user(request)
        data = await check_voices(user.uid, clean(payload))
        existing = next((i for i in await store.list_items(user.uid, kind) if i["id"] == item_id), None)
        if not existing:
            raise HTTPException(status_code=404, detail=f"No such {noun}.")
        item = {**existing, **data, "updated_at": time.time()}
        await store.put_item(user.uid, kind, item)
        return item

    @app.delete(f"/api/{kind}/{{item_id}}", name=f"delete_{kind}")
    async def delete_item(item_id: str, request: Request) -> dict:
        _require_origin(request)
        user = await require_user(request)
        try:
            await store.delete_item(user.uid, kind, item_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=f"No such {noun}.") from exc
        if kind == "personas":
            await faces_mod.forget(store, user.uid, item_id)      # its drawn face goes with it
        return {"ok": True}


_saved_item_routes("personas", PersonaIn, "persona")


# ---- faces for your personas (faces.py) --------------------------------------------------

def _require_custom_faces() -> None:
    if not settings.custom_faces:
        raise HTTPException(status_code=404, detail="Drawing faces isn't switched on.")


async def _persona(uid: str, item_id: str) -> dict:
    persona = next((p for p in await store.list_items(uid, "personas") if p.get("id") == item_id), None)
    if persona is None:
        raise HTTPException(status_code=404, detail="No such persona.")
    return persona


@app.post("/api/personas/{item_id}/face")
async def draw_persona_face(item_id: str, request: Request) -> dict:
    """Draw a face for one of your personas, from its description (never from a photo): four
    frames in the house style, kept at /api/faces/<uid>/<id>/<v>/<frame>.jpg, and `face` set
    on the persona. About 40 seconds. Returns the persona.

    Cost: four images at roughly 4 cents each, about 16 cents a draw (never more than
    faces.MAX_CALLS images, retries included), so it's capped: three draws of one persona a
    day and ten a person a day (limits.FACE_DRAWS_*). A draw that failed before its first
    image call isn't counted; one that failed after is, since those calls were paid for."""
    _require_custom_faces()
    _require_origin(request)
    user = await require_user(request)
    persona = await _persona(user.uid, item_id)
    if not FACE_DRAWS_PER_PERSONA.left(f"{user.uid}/{item_id}"):
        raise HTTPException(status_code=429, detail="You've drawn this persona three times today. Try again tomorrow.")
    if not FACE_DRAWS_PER_USER.take(user.uid):
        raise HTTPException(status_code=429, detail="You've drawn ten faces today. Try again tomorrow.")
    FACE_DRAWS_PER_PERSONA.take(f"{user.uid}/{item_id}")
    try:
        item = await faces_mod.make(store, gemini(), user.uid, persona)
    except Exception as exc:
        if not faces_mod.counted(exc):
            FACE_DRAWS_PER_USER.give_back(user.uid)
            FACE_DRAWS_PER_PERSONA.give_back(f"{user.uid}/{item_id}")
        raise
    await store.put_item(user.uid, "personas", item)
    return item


@app.delete("/api/personas/{item_id}/face")
async def remove_persona_face(item_id: str, request: Request) -> dict:
    """Take a persona's drawn face off and delete its frames. Pods already made keep theirs."""
    _require_origin(request)
    user = await require_user(request)
    item = await faces_mod.remove(store, user.uid, await _persona(user.uid, item_id))
    await store.put_item(user.uid, "personas", item)
    return item


@app.get("/api/faces/{uid}/{pid}/{version}/{frame}.jpg")
async def persona_face_frame(uid: str, pid: str, version: str, frame: str) -> Response:
    """One frame of a persona's drawn face: public, like the house faces under /static, and
    cacheable for a day (a redraw changes <version>, so the old frames are never shown)."""
    data = await faces_mod.frame(store, uid, pid, frame)
    if not data:
        raise HTTPException(status_code=404, detail="No such face.")
    return Response(data, media_type=faces_mod.sniff_mime(data),
                    headers={"Cache-Control": "public, max-age=86400, immutable"})


# ---- notebooks: pages a host can draw on (notebook.py) ----------------------------------

class PageIn(BaseModel):
    host: str = Field(min_length=1, max_length=40)
    title: str = Field(default="", max_length=notebook.TITLE_CHARS * 2)
    text: str = Field(min_length=1, max_length=notebook.MAX_CHARS)


class PageEdit(BaseModel):
    title: str = Field(default="", max_length=notebook.TITLE_CHARS * 2)
    text: str = Field(min_length=1, max_length=notebook.PAGE_CHARS)


async def _with_notebooks(uid: str, hosts: list[HostRequest], about: str) -> list[HostRequest]:
    """Each named host with a notebook gets its most relevant pages in their private notes."""
    out = []
    for h in hosts:
        book = await notebook.pages(store, uid, h.name) if h.name.strip() else []
        room = NOTES_CHARS - len(h.context) - 40
        if book and room > 500:
            found = notebook.relevant(book, about, room)
            if found:
                h = h.model_copy(update={"context": (f"{h.context.strip()}\n\nFrom their notebook:\n{found}".strip())[:NOTES_CHARS]})
        out.append(h)
    return out


async def _with_audience(uid: str, hosts: list[HostRequest]) -> list[HostRequest]:
    """What several listeners have said about a host's shows, once you've approved it, goes in
    that host's private notes: it shapes the pod without being announced."""
    kept = [m for m in await memory.all_items(store, uid) if m.get("status") == "kept" and m.get("scope") == "audience"]
    if not kept:
        return hosts
    out = []
    for h in hosts:
        said = memory.audience(kept, h.name) if h.name.strip() else []
        if said:
            block = ("What listeners have told you after past shows (several of them each). Let it shape this "
                     "one quietly; don't announce it or thank anyone for it:\n" + "\n".join(f"- {t}" for t in said))
            if len(h.context) + len(block) + 2 <= NOTES_CHARS:
                h = h.model_copy(update={"context": f"{h.context.strip()}\n\n{block}".strip()})
        out.append(h)
    return out


@app.get("/api/notebooks")
async def list_notebooks(request: Request) -> dict:
    user = await require_user(request)
    return {"notebooks": await notebook.shelves(store, user.uid) if settings.memory_on else []}


@app.get("/api/notebook")
async def get_notebook(request: Request, host: str = "") -> dict:
    user = await require_user(request)
    _require_memory()
    book = await notebook.pages(store, user.uid, host)
    return {"host": " ".join(host.split())[:40], "pages": book, **notebook.size(book)}


@app.post("/api/notebook")
async def add_pages(body: PageIn, request: Request) -> dict:
    """Write a page, or import a document: text longer than a page becomes several."""
    _require_memory()
    _require_origin(request)
    user = await require_user(request)
    try:
        made = await notebook.add(store, user.uid, body.host, body.title, body.text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    book = await notebook.pages(store, user.uid, body.host)
    return {"added": made, "pages": book, **notebook.size(book)}


async def _page(uid: str, page_id: str) -> dict:
    found = next((p for p in await store.list_items(uid, notebook.KIND) if p["id"] == page_id), None)
    if not found:
        raise HTTPException(status_code=404, detail="No such page.")
    return found


@app.put("/api/notebook/{page_id}")
async def edit_page(page_id: str, body: PageEdit, request: Request) -> dict:
    _require_memory()
    _require_origin(request)
    user = await require_user(request)
    page = await _page(user.uid, page_id)
    text = notebook.clean_text(body.text)
    if not text:
        raise HTTPException(status_code=422, detail="A page can't be empty. Remove it instead.")
    book = await notebook.pages(store, user.uid, page.get("host", ""))
    others = sum(len(p.get("text", "")) for p in book if p["id"] != page_id)
    if others + len(text) > notebook.MAX_CHARS:
        raise HTTPException(status_code=422, detail="That would go past what a notebook holds.")
    page = {**page, "title": notebook.clean_title(body.title) or page.get("title", ""), "text": text,
            "updated_at": time.time()}
    await store.put_item(user.uid, notebook.KIND, page)
    return page


@app.delete("/api/notebook/{page_id}")
async def delete_page(page_id: str, request: Request) -> dict:
    _require_memory()
    _require_origin(request)
    user = await require_user(request)
    await _page(user.uid, page_id)
    await store.delete_item(user.uid, notebook.KIND, page_id)
    return {"ok": True}


# ---- memory: what your co-hosts remember about you (memory.py) -------------------------

class MemoryIn(BaseModel):
    text: str = Field(min_length=1, max_length=memory.MEMORY_CHARS * 2)
    scope: Literal["host", "shared"] = "shared"
    host: str = Field(default="", max_length=40)


class MemoryEdit(BaseModel):
    text: str | None = Field(default=None, max_length=memory.MEMORY_CHARS * 2)
    scope: Literal["host", "shared"] | None = None
    status: Literal["kept"] | None = None      # approving a proposal


def _require_memory() -> None:
    if not settings.memory_on:
        raise HTTPException(status_code=404, detail="Memory isn't switched on here yet.")


async def _memory(uid: str, memory_id: str) -> dict:
    found = next((m for m in await memory.all_items(store, uid) if m["id"] == memory_id), None)
    if not found:
        raise HTTPException(status_code=404, detail="No such memory.")
    return found


async def _room_for_memory(uid: str) -> None:
    kept = memory.split(await memory.all_items(store, uid))["kept"]
    if len(kept) >= memory.MAX_KEPT:
        raise HTTPException(status_code=422, detail=f"You can keep up to {memory.MAX_KEPT} memories. Remove one first.")


@app.get("/api/memories")
async def list_memories(request: Request) -> dict:
    user = await require_user(request)
    if not settings.memory_on:
        return {"pending": [], "kept": [], "remember_callers": False, "remember_me": False, "listener_notes": False}
    doc = await store.get_user(user.uid) or {}
    if doc.get("listener_notes") is not False:
        _consider_notes(user.uid)      # anything listeners agree on since last time shows up on the next visit
    return {**memory.split(await memory.all_items(store, user.uid)),
            "remember_callers": bool(doc.get("remember_callers")),
            "remember_me": doc.get("remember_me") is not False,
            "listener_notes": doc.get("listener_notes") is not False}


class MemorySettings(BaseModel):
    remember_callers: bool | None = None
    remember_me: bool | None = None
    listener_notes: bool | None = None


@app.put("/api/memories/settings")
async def memory_settings(body: MemorySettings, request: Request) -> dict:
    """Two switches. Remember callers (yours as a creator): off unless you turn it on; only
    signed-in callers, only for the hosts of the show they called, and only once you approve
    each one. Let hosts remember me (yours as a caller): on unless you turn it off, and off
    means no creator's hosts remember you or are told you've called before."""
    _require_memory()
    _require_origin(request)
    user = await require_user(request)
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if fields:
        await store.update_user(user.uid, fields)
    if body.remember_me is not None:
        rooms.caller_consent(user.uid, body.remember_me)    # live rooms hold a copy: keep it true
    doc = await store.get_user(user.uid) or {}
    return {"remember_callers": bool(doc.get("remember_callers")), "remember_me": doc.get("remember_me") is not False,
            "listener_notes": doc.get("listener_notes") is not False}


# ---- notes from listeners (feedback.py) ---------------------------------------------

NOTE_LIMIT = Limiter(rate=1 / 20, burst=3)     # per listener
_note_tasks: set[asyncio.Task] = set()


def _consider_notes(owner_uid: str) -> None:
    """In the background: do enough different listeners agree on something yet?"""
    llm = gemini_or_none()
    if llm is None:
        return

    async def look() -> None:
        try:
            await feedback.consider(store, owner_uid, llm.find_sentiments)
        except Exception as exc:
            log.warning("account %s: couldn't read listener notes (%s)", owner_uid, exc)

    task = asyncio.create_task(look())
    _note_tasks.add(task)
    task.add_done_callback(_note_tasks.discard)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=2_000)


@app.post("/api/shows/{show_id}/notes")
async def leave_note(show_id: str, body: NoteIn, request: Request) -> dict:
    """A listener's note for the hosts. Never read on air, and one note changes nothing:
    it counts once enough different listeners say the same thing and the creator agrees."""
    _require_memory()
    _require_origin(request)
    user = await require_user(request)
    doc, _, _ = await _viewable(request, show_id)
    owner_uid = doc.get("owner_uid") or ""
    if user.uid == owner_uid:
        raise HTTPException(status_code=422, detail="This is your own pod. Notes are for your listeners to leave.")
    if doc.get("kind", "pod") == "briefing" or (await store.get_user(owner_uid) or {}).get("listener_notes") is False:
        raise HTTPException(status_code=403, detail="This creator isn't taking notes from listeners.")
    if not NOTE_LIMIT.take(user.uid):
        raise HTTPException(status_code=429, detail="Easy there. You can leave another note in a moment.")
    hosts = [h.get("name", "") for h in doc.get("hosts", []) if isinstance(h, dict)]
    try:
        await feedback.add(store, owner_uid, from_uid=user.uid, from_name=user.name, text=body.text,
                           show_id=show_id, show_title=doc.get("title") or "", hosts=hosts)
    except feedback.TooManyNotes as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _consider_notes(owner_uid)
    return {"ok": True}


@app.get("/api/notes")
async def list_notes(request: Request) -> dict:
    """The notes listeners have left you, newest first."""
    user = await require_user(request)
    if not settings.memory_on:
        return {"notes": [], "threshold": feedback.THRESHOLD}
    notes = await feedback.all_notes(store, user.uid)
    return {"notes": [{k: n.get(k) for k in ("id", "text", "from_name", "show_id", "show_title", "hosts", "used", "created_at")}
                      for n in notes[:60]],
            "total": len(notes), "threshold": feedback.THRESHOLD}


@app.delete("/api/notes/{note_id}")
async def remove_note(note_id: str, request: Request) -> dict:
    _require_memory()
    _require_origin(request)
    user = await require_user(request)
    if not any(n["id"] == note_id for n in await feedback.all_notes(store, user.uid)):
        raise HTTPException(status_code=404, detail="No such note.")
    await store.delete_item(user.uid, feedback.KIND, note_id)
    return {"ok": True}


@app.post("/api/memories")
async def add_memory(body: MemoryIn, request: Request) -> dict:
    """A memory you wrote yourself: kept at once."""
    _require_memory()
    _require_origin(request)
    user = await require_user(request)
    text = memory.clean_text(body.text)
    if not text:
        raise HTTPException(status_code=422, detail="Write what to remember.")
    await _room_for_memory(user.uid)
    scope = "host" if body.scope == "host" and body.host.strip() else "shared"
    item = memory.new_item(text, status="kept", scope=scope, host=body.host if scope == "host" else "")
    await store.put_item(user.uid, memory.KIND, item)
    return item


@app.put("/api/memories/{memory_id}")
async def edit_memory(memory_id: str, body: MemoryEdit, request: Request) -> dict:
    """Approve a proposal (status: kept), reword a memory, or move it between one
    co-host and all of them."""
    _require_memory()
    _require_origin(request)
    user = await require_user(request)
    item = await _memory(user.uid, memory_id)
    if body.status == "kept" and item.get("status") != "kept":
        await _room_for_memory(user.uid)
        item["status"] = "kept"
    if body.text is not None:
        text = memory.clean_text(body.text)
        if not text:
            raise HTTPException(status_code=422, detail="A memory can't be empty. Remove it instead.")
        item["text"] = text
    if body.scope is not None and item.get("scope") not in ("caller", "audience", "self"):
        item["scope"] = body.scope if body.scope == "shared" or item.get("host_key") else "shared"
    item["updated_at"] = time.time()
    await store.put_item(user.uid, memory.KIND, item)
    return item


@app.delete("/api/memories/{memory_id}")
async def forget_memory(memory_id: str, request: Request) -> dict:
    """Turn a proposal down, or forget something kept."""
    _require_memory()
    _require_origin(request)
    user = await require_user(request)
    await _memory(user.uid, memory_id)
    await store.delete_item(user.uid, memory.KIND, memory_id)
    return {"ok": True}
_saved_item_routes("styles", StyleIn, "style")
_saved_item_routes("rulebooks", RulebookIn, "rulebook")
_saved_item_routes("setups", SetupIn, "setup")
_saved_item_routes("callsetups", CallSetupIn, "setup")
_saved_item_routes("memosetups", MemoSetupIn, "setup")


# ---- custom voices (voices.py) --------------------------------------------------------

def _voice_out(rec: dict) -> dict:
    keep = ("id", "kind", "label", "persona", "gender", "language_code", "fallback", "description", "base_voice",
            "created_at", "missing", "kept", "replaces")
    return {k: rec.get(k) for k in keep}


@app.get("/api/voices")
async def list_voices(request: Request) -> dict:
    """Your custom voices and the house ones, with how many more you can design."""
    user = await require_user(request)
    mine = await voices_mod.mine(store, user.uid)
    designed = sum(1 for v in mine if v.get("kind") == "designed")
    return {
        "mine": [_voice_out(v) for v in mine],
        "house": [_voice_out(v) for v in await voices_mod.house(store)],
        "allowance": {"designed": designed, "limit": settings.voices_per_user},
        "cloning": settings.voice_cloning,
    }


def _require_custom_voices() -> None:
    if not settings.custom_voices:
        raise HTTPException(status_code=404, detail="Designing voices isn't switched on.")


def _voice_make_allowed(uid: str) -> None:
    """Each make or adjust is a paid Gemini call (limits.VOICE_MAKES)."""
    if not VOICE_MAKES.take(uid):
        raise HTTPException(status_code=429, detail="You've made a lot of voices just now. Try again in a few minutes.")


@app.post("/api/voices")
async def design_voice(body: VoiceDesignIn, request: Request) -> dict:
    """Make a voice from a description. It waits for /keep; Try again deletes it."""
    _require_custom_voices()
    _require_origin(request)
    user = await require_user(request)
    _voice_make_allowed(user.uid)
    description, code = voices_mod.with_accent(body.description, body.accent)
    rec, _ = await voices_mod.design(store, gemini(), settings, uid=user.uid, label=body.label or "My voice",
                                     description=description, gender=body.gender, language_code=code, kept=False)
    return _voice_out(rec)


@app.post("/api/voices/{voice_id}/adjust")
async def adjust_voice(voice_id: str, body: VoiceAdjustIn, request: Request) -> dict:
    """A new voice from one of yours ("older, calmer"). It waits for /keep; Undo deletes it."""
    _require_custom_voices()
    _require_origin(request)
    user = await require_user(request)
    _voice_make_allowed(user.uid)
    rec, _ = await voices_mod.adjust(store, gemini(), settings, uid=user.uid, voice_id=voice_id, instruction=body.instruction)
    return _voice_out(rec)


@app.post("/api/voices/{voice_id}/keep")
async def keep_voice(voice_id: str, request: Request) -> dict:
    """Keep a voice. An adjustment takes over from the one it came from, which is deleted."""
    _require_custom_voices()
    _require_origin(request)
    user = await require_user(request)
    return _voice_out(await voices_mod.keep(store, gemini(), user.uid, voice_id))


@app.get("/api/voices/consent")
async def consent_sentences(request: Request) -> dict:
    await require_user(request)
    return {"sentences": voices_mod.CONSENT}


@app.post("/api/voices/own")
async def make_own_voice(request: Request, sample: UploadFile = File(...), consent: UploadFile = File(...),
                         locale: str = Form(...), gender: str = Form(...), agreed: str = Form("")) -> dict:
    """Your own voice: a read passage and the consent sentence, sent to Google once, kept by neither."""
    if not settings.voice_cloning:
        raise HTTPException(status_code=404, detail="Your own voice isn't switched on.")
    _require_origin(request)
    user = await require_user(request)
    if agreed != "true":
        raise HTTPException(status_code=422, detail="Tick the box to say this is your own voice and you're 18 or over.")
    if locale not in voices_mod.CONSENT_BY_LOCALE:
        raise HTTPException(status_code=422, detail="Pick the language you read the consent sentence in.")
    _voice_make_allowed(user.uid)
    cap = voices_mod.RECORDING_BYTES + 1
    rec = await voices_mod.make_own(
        store, gemini(), settings, uid=user.uid, name=user.name.split()[0] if user.name else "You", gender=gender,
        sample=await sample.read(cap), sample_mime=(sample.content_type or "audio/webm").split(";")[0],
        consent=await consent.read(cap), consent_mime=(consent.content_type or "audio/webm").split(";")[0])
    return _voice_out(rec)


@app.get("/api/voices/{voice_id}/sample")
async def voice_sample(voice_id: str, request: Request) -> Response:
    user = await require_user(request)
    data = await voices_mod.preview(store, user.uid, voice_id)
    if not data:
        raise HTTPException(status_code=404, detail="No preview for that voice.")
    kind = "audio/wav" if data[:4] == b"RIFF" else "audio/mpeg"          # house previews are MP3s
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=86400"})


@app.delete("/api/voices/{voice_id}")
async def delete_voice(voice_id: str, request: Request) -> dict:
    """Delete one of your voices. Personas, setups, briefing templates and drafts that used it go
    back to its studio stand-in; your intro and memo setups stop opening in your voice."""
    _require_origin(request)
    user = await require_user(request)
    rec = next((v for v in await store.list_items(user.uid, voices_mod.KIND) if v.get("id") == voice_id), None)
    await voices_mod.delete(store, gemini(), user.uid, voice_id)
    changed = await voices_mod.forget(store, user.uid, rec) if rec else {}
    return {"ok": True, "reset": changed}


# ---- connections ---------------------------------------------------------------------

class ConnectRequest(BaseModel):
    email: str = ""
    uid: str = ""


@app.get("/api/connections")
async def list_connections(request: Request) -> dict:
    user = await require_user(request)
    edges = sorted(await store.get_edges(user.uid), key=lambda e: e.get("name", "").lower())
    by = lambda s: [e for e in edges if e.get("status") == s]  # noqa: E731
    return {"connected": by("connected"), "incoming": by("pending_in"), "outgoing": by("pending_out"),
            "invite_path": f"/invite/{user.uid}"}


@app.post("/api/connections")
async def connect(body: ConnectRequest, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    other_doc = None
    if body.uid.strip():
        other_doc = await store.get_user(body.uid.strip())
    elif body.email.strip():
        other_doc = await store.find_user_by_email(body.email)
    if not other_doc:
        raise HTTPException(status_code=404, detail="No account with that email yet. Send them your invite link.")
    other = await accounts.get(other_doc["uid"])
    try:
        status = await accounts.request(user, other)  # type: ignore[arg-type]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": status, "user": other.public()}  # type: ignore[union-attr]


@app.post("/api/connections/{uid}/accept")
async def accept_connection(uid: str, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    other = await accounts.get(uid)
    if other is None:
        raise HTTPException(status_code=404, detail="That account no longer exists.")
    try:
        return {"status": await accounts.accept(user, other)}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.delete("/api/connections/{uid}")
async def remove_connection(uid: str, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    try:
        await accounts.remove(user, uid)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="No such connection.") from exc
    return {"ok": True}


@app.get("/api/users/{uid}")
async def user_card(uid: str, request: Request) -> dict:
    other = await accounts.get(uid)
    if other is None:
        raise HTTPException(status_code=404, detail="No such account.")
    me_ = await current_user(request)
    status = None
    if me_:
        edge = await store.get_edge(me_.uid, uid)
        status = "you" if me_.uid == uid else (edge or {}).get("status")
    return {"user": other.public(), "status": status}


# ---- admin --------------------------------------------------------------------------------

class CreditGrant(BaseModel):
    amount: int = Field(ge=-100_000, le=100_000)
    note: str = Field(default="", max_length=200)


async def require_admin(request: Request) -> User:
    user = await require_user(request)
    if not user.admin:
        raise HTTPException(status_code=403, detail="Admins only.")
    return user


@app.get("/api/admin/users")
async def admin_users(request: Request, q: str = "") -> dict:
    await require_admin(request)
    users = await store.list_users(limit=1000)
    q = q.strip().lower()
    if q:
        users = [u for u in users if q in u.get("email", "").lower() or q in u.get("name", "").lower()]
    return {"users": [
        {k: u.get(k) for k in ("uid", "email", "name", "photo", "credits", "created_at", "last_seen")}
        for u in users[:200]
    ]}


@app.get("/api/admin/figure-checks")
async def admin_figure_checks(request: Request) -> dict:
    """The figure check across recent pods (app/factcheck.py): how often research's
    figures were on the pages it cited, and the near misses, newest first."""
    await require_admin(request)
    shows = await store.list_shows(limit=300)
    tally = {"found": 0, "near": 0, "unread": 0}
    misses = []
    for doc in shows:
        checks = list(doc.get("figure_checks") or [])
        for f in (doc.get("research") or {}).get("findings") or []:
            if f.get("check"):
                checks.append({**f["check"], "claim": f.get("claim", ""), "outlet": f.get("outlet", "")})
        when = doc.get("ended_at") or doc.get("created_at") or 0
        for c in checks:
            status = c.get("status")
            if status in tally:
                tally[status] += 1
            if status == "near":
                misses.append({"show_id": doc.get("id"), "title": doc.get("title", ""), "when": when,
                               **{k: c.get(k) for k in ("claim", "outlet", "missing", "quote", "domain", "url")}})
    misses.sort(key=lambda m: m["when"] or 0, reverse=True)
    return {"pods": len(shows), "tally": tally, "misses": misses[:60]}


@app.post("/api/admin/users/{uid}/credits")
async def admin_grant(uid: str, body: CreditGrant, request: Request) -> dict:
    _require_origin(request)
    admin = await require_admin(request)
    if body.amount == 0:
        raise HTTPException(status_code=422, detail="Enter an amount.")
    try:
        balance = await accounts.adjust_credits(uid, body.amount, reason="grant" if body.amount > 0 else "adjust",
                                                by=admin.email, note=body.note)
    except InsufficientCredits as exc:
        raise HTTPException(status_code=422, detail=f"They only have {exc.balance} credits.") from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No such account.") from exc
    return {"credits": balance}


class InviteIn(BaseModel):
    email: str = Field(min_length=3, max_length=120)
    note: str = Field(default="", max_length=200)


def _invite_email(raw: str) -> str:
    email = raw.strip().lower()
    if not re.match(r"^[^@\s/]+@[^@\s/]+\.[^@\s/]+$", email):
        raise HTTPException(status_code=422, detail="That doesn't look like an email address.")
    return email


@app.get("/api/admin/invites")
async def admin_invites(request: Request) -> dict:
    await require_admin(request)
    return {"open_signups": settings.open_signups, "invites": await store.list_invites(limit=500)}


@app.post("/api/admin/invites")
async def admin_invite(body: InviteIn, request: Request) -> dict:
    """Clear an email to create an account while OPEN_SIGNUPS is off. The invitation is
    used up by that person's first sign-in (accounts.sign_in)."""
    _require_origin(request)
    admin = await require_admin(request)
    email = _invite_email(body.email)
    if await store.find_user_by_email(email):
        raise HTTPException(status_code=409, detail="They already have an account.")
    invite = {"email": email, "by": admin.email, "note": body.note.strip(), "created_at": time.time()}
    await store.put_invite(invite)
    return {"invite": invite}


@app.delete("/api/admin/invites/{email}")
async def admin_uninvite(email: str, request: Request) -> dict:
    _require_origin(request)
    await require_admin(request)
    await store.delete_invite(_invite_email(email))
    return {"ok": True}


class JoinLinkIn(BaseModel):
    note: str = Field(default="", max_length=200)
    days: float = Field(default=7, gt=0, le=90)          # how long the link admits people
    max_uses: int = Field(default=0, ge=0, le=10_000)    # 0: no limit


def _link_out(link: dict) -> dict:
    return {**link, "path": f"/join/{link['id']}", "open": _join_link_open(link)}


@app.get("/api/admin/links")
async def admin_links(request: Request) -> dict:
    await require_admin(request)
    return {"open_signups": settings.open_signups, "links": [_link_out(l) for l in await store.list_join_links()]}


@app.post("/api/admin/links")
async def admin_make_link(body: JoinLinkIn, request: Request) -> dict:
    """An open-door link: whoever opens /join/<id> before it expires (and while it has uses
    left) may create an account, with signups otherwise closed."""
    _require_origin(request)
    admin = await require_admin(request)
    now = time.time()
    link = {"id": secrets.token_urlsafe(16), "by": admin.email, "note": body.note.strip(), "created_at": now,
            "expires_at": now + body.days * 86400, "max_uses": body.max_uses, "uses": 0}
    await store.put_join_link(link)
    return {"link": _link_out(link)}


@app.delete("/api/admin/links/{link_id}")
async def admin_drop_link(link_id: str, request: Request) -> dict:
    _require_origin(request)
    await require_admin(request)
    if not _JOIN_ID.match(link_id):
        raise HTTPException(status_code=404, detail="No such link.")
    await store.delete_join_link(link_id)
    return {"ok": True}


@app.get("/api/admin/seats")
async def admin_seats(request: Request) -> dict:
    """The demo seats (passes.py): each one's pass link, sign-in email and password, and
    whether its account is made, topped up and connected to the presenter yet."""
    await require_admin(request)
    return await passes_mod.overview(store, accounts, settings)


@app.post("/api/admin/seats/prepare")
async def admin_prepare_seats(request: Request) -> dict:
    """Make every seat's account now (credits, connection), so they're all there before the
    first card is scanned. Safe to repeat: it only tops up."""
    _require_origin(request)
    await require_admin(request)
    if not passes_mod.enabled(settings):
        raise HTTPException(status_code=409, detail="Seat passes are off: DEMO_PASS_SECRET isn't set on this server.")
    await passes_mod.prepare(store, accounts, settings)
    return await passes_mod.overview(store, accounts, settings)


# ---- personal briefings (see briefing.py and watch.py) ---------------------------------------
# A private pod made for one listener from the sites and links they watch, in a template
# they pick or make. On demand by default; with a schedule it's made headless shortly
# before the listener's time. Always private, never in pod lists, deleted after
# BRIEFING_KEEP_HOURS. 1 credit per BRIEFING_MINUTES_PER_CREDIT minutes.

async def _search_news(query: str, days: int) -> tuple[list[dict], str]:
    """Search watches: Gemini with Grounding with Google Search."""
    model = gemini_or_none()
    if model is None:
        raise SourceError("News search needs the Gemini API key.")
    return await model.search_news(query, days)


fetcher = watch_mod.Fetcher(contact=settings.public_url, searcher=_search_news)
waker = wake_mod.Waker(settings.wake_queue, settings.public_url)   # Cloud Run: book a wake-up per scheduled start
WATCH_ADD_LIMIT = Limiter(rate=1 / 5, burst=5)      # adding a watch fetches the page (or searches)
WATCH_CHECK_LIMIT = Limiter(rate=1 / 20, burst=3)   # "Check now"
_dispatching = asyncio.Lock()
WATCH_FIELDS = ("id", "url", "label", "kind", "feed_url", "query", "title", "created_at", "last_checked",
                "last_changed", "status", "note", "paused", "failures", "suggestions")


def _no_briefings(docs: list[dict]) -> list[dict]:
    return [d for d in docs if d.get("kind") != "briefing"]


def _not_a_briefing(doc: dict) -> None:
    if doc.get("kind") == "briefing":
        raise HTTPException(status_code=422, detail="Briefings are just for you: they can't be shared or put in albums.")


def _learn_contact(request: Request) -> None:
    """The watch fetcher names this app in its User-Agent."""
    if not settings.public_url:
        fetcher.contact = str(request.base_url)


def _validation_detail(exc: ValidationError) -> str:
    return "; ".join(str(e["msg"]).removeprefix("Value error, ") for e in exc.errors())


def _watch_out(w: dict) -> dict:
    pending = w.get("pending") or []
    return {**{k: w.get(k) for k in WATCH_FIELDS}, "waiting": len(pending),
            "pending": [{k: u.get(k) for k in ("kind", "title", "url", "site", "found_at")} for u in pending]}


def _briefing_out(d: dict) -> dict:
    d = _fresh(d)
    room = rooms.get(d["id"])
    return {**_list_item(d), "expires_at": d.get("expires_at"), "has_audio": bool(d.get("audio")),
            "rendering": bool(room and room.headless and room.ended_reason is None),
            "briefing": d.get("briefing") or {}}


async def _refresh_watches(uid: str, *, force: bool = False) -> list[dict]:
    """Check the watches that are due, saving each as soon as it's checked (the briefings
    page polls /api/watches to light each one's lamp), and return all of them."""
    watches = await store.list_items(uid, "watches")
    pages = {p["id"]: p for p in await store.list_items(uid, "watch_pages")}
    by_id = {w["id"]: w for w in watches}

    async def save(w: dict, page: dict | None, _updates: list[dict]) -> None:
        by_id[w["id"]] = w
        await store.put_item(uid, "watches", w)
        if page is not None and page is not pages.get(w["id"]):
            await store.put_item(uid, "watch_pages", page)

    await watch_mod.check_all(fetcher, watches, pages, force=force, on_checked=save)
    return list(by_id.values())


async def _make_briefing(user: User, template: dict, minutes: int, tz: str, *,
                         headless: bool, ready_by: float | None = None) -> dict:
    """Charge, gather the watchlist, compose, and start the room (live, or headless)."""
    cost = briefing.cost(minutes, settings.briefing_minutes_per_credit)
    if user.credits < cost:
        raise _broke((
            f"A {minutes}-minute briefing needs {cost} credit{'s' if cost != 1 else ''} and you have {user.credits}."))
    model = _check_capacity()
    watches = await _refresh_watches(user.uid)
    updates = briefing.pick_updates(watches)
    when = datetime.now(ZoneInfo(tz))
    source = briefing.compose_source(user.name, template, updates, when)
    req = briefing.request_for(template, minutes, source, len(updates))
    await _check_hosts(user.uid, req.hosts, lenient=True)
    show_id = secrets.token_urlsafe(9)
    now = time.time()
    doc = {
        "id": show_id,
        "kind": "briefing",
        "owner_uid": user.uid,
        "owner_name": user.name,
        "visibility": "private",
        "shared_with": [],
        "template": None,
        "album_ids": [],
        "tags": [],
        "status": "live",
        "ended_reason": None,
        "created_at": now,
        "started_at": now,
        "ended_at": None,
        "expires_at": (ready_by or now) + settings.briefing_keep_hours * 3600,
        "request": req.model_dump(exclude={"source"}),
        "source": {"chars": len(source), "names": req.source_names},
        "title": f"{when.strftime('%A')} briefing",
        "tagline": "",
        "about": "",
        "accent": req.accent or accent_for(req.vibe, req.style),
        "vibe": req.vibe,
        "style": req.style,
        "style_label": req.style_label or style_label(req.vibe),
        "style_history": [],
        "hosts": [{"name": h.name, "persona": h.persona, "voice": h.voice, "gender": h.gender, "face": h.face} for h in req.hosts],
        "own_voice": voices_mod.label(req.hosts, None, user.name),
        "beats": [],
        "minutes": minutes,
        "language": req.language,
        "credits_charged": 0,
        "credits_per_minute": 1 / settings.briefing_minutes_per_credit,   # refunds use this rate
        "samples": 0,
        "duration_s": 0,
        "audio": None,
        "counts": {},
        "briefing": {
            "template_id": template["id"], "template": template["name"], "scheduled": headless, "ready_by": ready_by,
            "updates": [{k: u.get(k) for k in ("kind", "via", "label", "site", "title", "url")} for u in updates],
            "search_suggestions": briefing.search_suggestions(watches, updates),
        },
        # A briefing is the listener's own, not their show: it opens on a theme of its
        # own and the hosts' welcome, never the creator's saved show intro.
        "intro": dict(AUTO_INTRO),
    }
    theme, tail, doc["music"] = await _live_music(user.uid, AUTO_INTRO, briefing.music_mood(template), show_id)
    try:
        await accounts.adjust_credits(user.uid, -cost, reason="briefing", show_id=show_id)
    except InsufficientCredits as exc:
        raise _broke(f"This briefing needs {exc.needed} credits and you have {exc.balance}.") from exc
    doc["credits_charged"] = cost
    try:
        await store.create_show(doc)
        await store.put_text(show_id, "source.txt", source)
    except Exception:
        await accounts.adjust_credits(user.uid, cost, reason="refund", show_id=show_id, note="Couldn't start")
        raise
    rooms.add(ShowRoom(doc=doc, request=req, source=source, gemini=model, settings=settings, store=store,
                       on_closed=rooms.remove, headless=headless, intro=theme, outro=tail))
    # What this briefing covers isn't waiting any more.
    used = {(u.get("watch_id"), u.get("found_at"), u.get("url")) for u in updates}
    for w in watches:
        keep = [u for u in w.get("pending") or [] if (w["id"], u.get("found_at"), u.get("url")) not in used]
        if len(keep) != len(w.get("pending") or []):
            await store.put_item(user.uid, "watches", {**w, "pending": keep})
    log.info("briefing %s for %s: %d min, %d updates, %s", show_id, user.uid, minutes, len(updates),
             "headless" if headless else "live")
    return doc


async def _dispatch_briefings() -> None:
    """Make every scheduled briefing whose start time has come."""
    async with _dispatching:
        now = time.time()
        for u in await store.users_due_for_briefing(now):
            if rooms.live_count() >= settings.max_live_shows:
                return   # full: these wait for the next round
            schedule = u.get("briefing_schedule") or {}
            ready_by = float(u.get("briefing_ready_by") or now)
            last: dict = {"at": now, "ready_by": ready_by}
            user = await accounts.get(u["uid"])
            if user is None:
                continue
            template = briefing.find_template(schedule.get("template_id", ""),
                                              await store.list_items(user.uid, "briefing_templates"))
            if now > ready_by + briefing.LATE_SECONDS:
                last["error"] = "Missed: the studio was offline at the time."
            elif template is None:
                last["error"] = "Its template was deleted. Pick another one."
            else:
                try:
                    doc = await _make_briefing(user, template, int(schedule.get("minutes") or template["minutes"]),
                                               schedule.get("tz") or "UTC", headless=True, ready_by=ready_by)
                    last["show_id"] = doc["id"]
                except HTTPException as exc:
                    last["error"] = str(exc.detail)
                except Exception:
                    log.exception("scheduled briefing for %s failed", user.uid)
                    last["error"] = "Something went wrong making it."
            # Next one: after this one, and never one that's already hopelessly late.
            after = max(ready_by, now - briefing.LATE_SECONDS)
            nxt = briefing.schedule_fields(schedule, after, settings.briefing_lead_minutes)
            await store.update_user(user.uid, {**nxt, "briefing_last": last})
            await waker.at(nxt["briefing_due_at"])
            accounts.forget(user.uid)


async def _voice_tidy_loop() -> None:
    """Once a minute after starting, then daily: this environment's custom voices on Google
    against the record (voices.tidy)."""
    await asyncio.sleep(60)
    while True:
        try:
            await voices_mod.tidy(store, gemini(), settings)
        except Exception:
            log.exception("voice tidy-up failed")
        await asyncio.sleep(86_400)


async def _briefing_loop() -> None:
    while True:
        try:
            await _dispatch_briefings()
            removed = await briefing.delete_expired(store, rooms.ids(), time.time())
            if removed:
                log.info("deleted %d expired briefings", removed)
        except Exception:
            log.exception("briefing round failed")
        await asyncio.sleep(settings.briefing_poll_seconds)


@app.get("/briefings")
@app.get("/briefings/template")      # a reload or a shared link lands here too, not only in-app navigation
async def briefings_page(request: Request) -> HTMLResponse:
    return _index(request)


@app.get("/api/briefings")
async def list_briefings(request: Request) -> dict:
    user = await require_user(request)
    now = time.time()
    docs = [d for d in await store.list_shows(owner_uid=user.uid, limit=500)
            if d.get("kind") == "briefing" and (d.get("expires_at") or 0) > now]
    me_doc = await store.get_user(user.uid) or {}
    watches = await store.list_items(user.uid, "watches")
    return {
        "briefings": [_briefing_out(d) for d in docs],
        "schedule": {**briefing.ScheduleIn().model_dump(), **(me_doc.get("briefing_schedule") or {})},
        "next_ready_by": me_doc.get("briefing_ready_by"),
        "last": me_doc.get("briefing_last"),
        "premade": briefing.TEMPLATES,
        "templates": await store.list_items(user.uid, "briefing_templates"),
        "lengths": list(briefing.LENGTHS),
        "minutes_per_credit": settings.briefing_minutes_per_credit,
        "keep_hours": settings.briefing_keep_hours,
        "lead_minutes": settings.briefing_lead_minutes,
        "watches": len(watches),
        "waiting": len(briefing.pick_updates(watches)),
    }


@app.post("/api/briefings")
async def make_briefing(body: briefing.MakeBriefing, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    _learn_contact(request)
    template = briefing.find_template(body.template_id, await store.list_items(user.uid, "briefing_templates"))
    if template is None:
        raise HTTPException(status_code=404, detail="No such briefing template.")
    doc = await _make_briefing(user, template, body.minutes or int(template.get("minutes") or 5), body.tz,
                               headless=False)
    return {"id": doc["id"], "credits": (await accounts.get(user.uid)).credits}  # type: ignore[union-attr]


@app.put("/api/briefings/schedule")
async def set_briefing_schedule(body: briefing.ScheduleIn, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    if body.enabled:
        if not body.days:
            raise HTTPException(status_code=422, detail="Pick at least one day.")
        if briefing.find_template(body.template_id, await store.list_items(user.uid, "briefing_templates")) is None:
            raise HTTPException(status_code=422, detail="Pick a template for it.")
    fields = briefing.schedule_fields(body.model_dump(), time.time(), settings.briefing_lead_minutes)
    await store.update_user(user.uid, fields)
    await waker.at(fields["briefing_due_at"])
    return {"schedule": fields["briefing_schedule"], "next_ready_by": fields["briefing_ready_by"]}


def _clean_template(payload: dict) -> dict:
    try:
        data = briefing.TemplateIn.model_validate(payload).model_dump()
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=_validation_detail(exc)) from exc
    return {k: v.strip() if isinstance(v, str) else v for k, v in data.items()}


@app.get("/api/briefing-templates")
async def list_briefing_templates(request: Request) -> dict:
    user = await require_user(request)
    return {"items": await store.list_items(user.uid, "briefing_templates"), "premade": briefing.TEMPLATES}


@app.post("/api/briefing-templates")
async def create_briefing_template(request: Request, payload: dict = Body(...)) -> dict:
    _require_origin(request)
    user = await require_user(request)
    data = _clean_template(payload)
    await _check_hosts(user.uid, [HostRequest(**h) for h in data.get("hosts") or []])
    if len(await store.list_items(user.uid, "briefing_templates")) >= briefing.MAX_TEMPLATES:
        raise HTTPException(status_code=422, detail=f"You can keep up to {briefing.MAX_TEMPLATES} briefing templates.")
    item = {"id": secrets.token_urlsafe(8), "created_at": time.time(), **data}
    await store.put_item(user.uid, "briefing_templates", item)
    return item


@app.put("/api/briefing-templates/{template_id}")
async def update_briefing_template(template_id: str, request: Request, payload: dict = Body(...)) -> dict:
    _require_origin(request)
    user = await require_user(request)
    data = _clean_template(payload)
    await _check_hosts(user.uid, [HostRequest(**h) for h in data.get("hosts") or []])
    existing = next((t for t in await store.list_items(user.uid, "briefing_templates") if t["id"] == template_id), None)
    if existing is None:
        raise HTTPException(status_code=404, detail="No such briefing template.")
    item = {**existing, **data, "updated_at": time.time()}
    await store.put_item(user.uid, "briefing_templates", item)
    return item


@app.delete("/api/briefing-templates/{template_id}")
async def delete_briefing_template(template_id: str, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    try:
        await store.delete_item(user.uid, "briefing_templates", template_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="No such briefing template.") from exc
    return {"ok": True}


async def _watch_or_404(uid: str, watch_id: str) -> dict:
    w = next((w for w in await store.list_items(uid, "watches") if w["id"] == watch_id), None)
    if w is None:
        raise HTTPException(status_code=404, detail="No such watch.")
    return w


@app.get("/api/watches")
async def list_watches(request: Request) -> dict:
    user = await require_user(request)
    return {"watches": [_watch_out(w) for w in await store.list_items(user.uid, "watches")],
            "max": watch_mod.MAX_WATCHES, "max_searches": watch_mod.MAX_SEARCHES,
            "recheck_seconds": watch_mod.RECHECK_SECONDS}


@app.post("/api/watches")
async def add_watch(body: briefing.WatchIn, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    _learn_contact(request)
    if not WATCH_ADD_LIMIT.take(user.uid):
        raise HTTPException(status_code=429, detail="That's a lot of links at once. Wait a moment.")
    watches = await store.list_items(user.uid, "watches")
    if len(watches) >= watch_mod.MAX_WATCHES:
        raise HTTPException(status_code=422, detail=f"You can watch up to {watch_mod.MAX_WATCHES} sites, links and searches.")
    try:
        if body.is_search:
            if sum(w.get("kind") == "search" for w in watches) >= watch_mod.MAX_SEARCHES:
                raise SourceError(f"You can keep up to {watch_mod.MAX_SEARCHES} searches.")
            found = watch_mod.search_watch(body.url)
        else:
            url = body.url.strip()
            if not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.IGNORECASE):
                url = "https://" + url
            found = await fetcher.detect(url, body.mode)
    except SourceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if any(w["url"] == found["url"] or (found["feed_url"] and w.get("feed_url") == found["feed_url"]) for w in watches):
        raise HTTPException(status_code=422, detail="You're already watching that.")
    w = {
        "id": secrets.token_urlsafe(8), "url": found["url"], "label": body.label.strip() or found["title"],
        "kind": found["kind"], "feed_url": found["feed_url"], "query": found.get("query"), "title": found["title"],
        "created_at": time.time(), "status": "ok", "note": "", "failures": 0, "paused": False, "seen": [], "pending": [],
    }
    # First look: a site's (or a search's) latest stories count as news once; a page gets
    # the text later checks compare with.
    w, page, _ = await fetcher.check(w, None)
    await store.put_item(user.uid, "watches", w)
    if page is not None:
        await store.put_item(user.uid, "watch_pages", page)
    return {"watch": _watch_out(w), "found": found["found"]}


@app.patch("/api/watches/{watch_id}")
async def update_watch(watch_id: str, body: briefing.WatchPatch, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    w = await _watch_or_404(user.uid, watch_id)
    if body.label is not None:
        w["label"] = body.label.strip() or w.get("title") or w["url"]
    if body.paused is not None:
        w["paused"] = body.paused
        if not body.paused:   # resuming starts the failure count over
            w.update(failures=0, status="ok", note="")
    await store.put_item(user.uid, "watches", w)
    return {"watch": _watch_out(w)}


@app.delete("/api/watches/{watch_id}")
async def delete_watch(watch_id: str, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    try:
        await store.delete_item(user.uid, "watches", watch_id)
        await store.delete_item(user.uid, "watch_pages", watch_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="No such watch.") from exc
    return {"ok": True}


@app.post("/api/watches/{watch_id}/check")
async def check_watch(watch_id: str, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    _learn_contact(request)
    if not WATCH_CHECK_LIMIT.take(user.uid):
        raise HTTPException(status_code=429, detail="You just checked. Give it a minute.")
    was = await _watch_or_404(user.uid, watch_id)
    pages = {p["id"]: p for p in await store.list_items(user.uid, "watch_pages")}
    w, page, new = await fetcher.check({**was, "paused": False}, pages.get(watch_id))
    # A pause you chose stays; one from failing checks lifts once a check works again.
    auto_paused = str(was.get("note") or "").startswith("Paused after")
    w["paused"] = bool(w.get("paused")) or (bool(was.get("paused")) and not (auto_paused and w["status"] == "ok"))
    await store.put_item(user.uid, "watches", w)
    if page is not None:
        await store.put_item(user.uid, "watch_pages", page)
    return {"watch": _watch_out(w), "new": len(new)}


# ---- creating pods --------------------------------------------------------------------------

@app.post("/api/extract")
async def extract(
    request: Request,
    files: list[UploadFile] = File(default=[]),
    url: str = Form(default=""),
) -> dict:
    _require_origin(request)
    await require_user(request)
    caps = ingest_mod.setup_caps(settings.max_source_chars)
    pieces = []
    try:
        for f in files:
            data = await f.read(caps.file_bytes + 1)
            got = await ingest_mod.ingest(
                "file", caps=caps, gemini=gemini_or_none(), filename=f.filename or "file", data=data,
            )
            pieces.append(got)
        if url.strip():
            pieces.append(await ingest_mod.ingest(
                "link", caps=caps, gemini=None, url=url, contact=str(request.base_url),
            ))
    except SourceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"sources": [{"name": p.name, "kind": p.kind, "chars": len(p.text), "text": p.text} for p in pieces]}


@app.post("/api/shows")
async def create_show(body: NewShow, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    await _check_hosts(user.uid, body.request.hosts)
    intro = await _intro_for(user, body.use_show_intro)
    # Recorded pods, and the direction they're written to, only come from a voice
    # memo; the show's name and intro line only from the creator's saved intro.
    creator = await voices_mod.creator_for(store, user.uid, memo_mod.credit_name("", user.name),
                                           ["welcome"] if intro.get("own_welcome") else [])
    req = body.request.model_copy(update={"mode": "live", "direction": "", "show_name": intro["show_name"],
                                          "intro_line": intro["intro_line"], "intro_style": intro["opening"],
                                          "creator": creator})
    return await _new_show(user, body, req, intro)


async def _new_show(user: User, body: NewShow, req: ShowRequest, intro: dict, *, enrich: bool = True,
                    extra: dict | None = None) -> dict:
    """Make the pod `body` asks for, with the request as the server settled it: check and
    charge the credits, store the document and the source, and start the room (a live pod).
    `extra` adds fields to the document (a continued pod's `continued_from`)."""
    cost = _cost(req.minutes, req.research)
    if user.credits < cost:
        raise _broke((
            f"Creating pods uses credits: this one needs {cost} and you have {user.credits}. "
            "Listening, calling in and connecting are free."
        ))
    source = req.source[: settings.max_source_chars]
    if settings.memory_on and enrich:    # a continued pod's hosts already carry their notebooks
        req = req.model_copy(update={"hosts": await _with_notebooks(user.uid, req.hosts, f"{source[:4000]}\n{req.style}")})
        req = req.model_copy(update={"hosts": await _with_audience(user.uid, req.hosts)})
    model = _check_capacity() if body.live else None
    show_id = secrets.token_urlsafe(9)
    now = time.time()
    doc = {
        "id": show_id,
        "owner_uid": user.uid,
        "owner_name": user.name,
        "credits_per_minute": _rate(req.research),   # what unused minutes are refunded at
        "visibility": body.visibility,
        "shared_with": await _clean_share_list(user, body.shared_with),
        "template": body.template if body.template in TEMPLATES_BY_ID else None,
        "album_ids": await _owned_album_ids(user, body.album_ids),
        "tags": _clean_tags(body.tags),
        "status": "live" if body.live else "draft",
        "ended_reason": None,
        "created_at": now,
        "started_at": now if body.live else None,
        "ended_at": None,
        "request": req.model_dump(exclude={"source"}),
        # A typed topic is the main source too; name it by its first line.
        "source": {"chars": len(source), "names": req.source_names or [_working_title(req, source)]},
        "title": _working_title(req, source),
        "tagline": "",
        "about": "",
        "accent": req.accent or accent_for(req.vibe, req.style),
        "vibe": req.vibe,
        "style": req.style,
        "style_label": req.style_label or style_label(req.vibe),
        "style_history": [],
        "hosts": [{"name": h.name, "persona": h.persona, "voice": h.voice, "gender": h.gender, "face": h.face} for h in req.hosts],
        "own_voice": voices_mod.label(req.hosts, req.creator, user.name),
        "beats": [],
        "minutes": req.minutes,
        "language": req.language,
        "credits_charged": 0,
        "samples": 0,
        "duration_s": 0,
        "audio": None,
        "counts": {},
        "intro": intro,
        **(extra or {}),
    }
    theme = tail = b""
    if model is not None:
        theme, tail, doc["music"] = await _live_music(user.uid, intro, music_mood_for(req.vibe, doc["template"]), show_id)
        await _charge(user, cost, show_id)
        doc["credits_charged"] = cost
    try:
        await store.create_show(doc)
        await store.put_text(show_id, "source.txt", source)
    except Exception:
        if doc["credits_charged"]:
            await accounts.adjust_credits(user.uid, cost, reason="refund", show_id=show_id, note="Couldn't start")
        raise
    if model is not None:
        _start_room(doc, req, source, model, intro=theme, outro=tail)
    return {"id": show_id, "trimmed": len(req.source) > settings.max_source_chars,
            "credits": (await accounts.get(user.uid)).credits}  # type: ignore[union-attr]


@app.post("/api/cohost/notes")
async def cohost_notes(body: CohostNotes, request: Request) -> dict:
    """Long notes for a co-host call, sent from the setup screen as soon as they're in:
    the co-host's brief of them is written now, so starting the call doesn't wait for
    it. Answers once the brief is ready ({"brief": true}) or couldn't be written."""
    _require_origin(request)
    user = await require_user(request)
    notes = body.notes[: settings.cohost_notes_max_chars]
    if len(notes) <= settings.cohost_source_chars:
        return {"brief": False}                     # short enough to give the co-host whole
    if user.credits < _cost(5):
        raise _broke(f"Co-hosting uses credits: the shortest call needs {_cost(5)} and you have {user.credits}.")
    model = gemini_or_none()
    if model is None:
        return {"brief": False}
    if not briefs.has(user.uid, notes) and not NOTES_BRIEFS.take(user.uid):
        raise HTTPException(status_code=429, detail="One set of notes at a time.")
    brief = await briefs.get(user.uid, notes, lambda: model.brief_notes(notes), settings.cohost_brief_timeout_seconds)
    return {"brief": brief is not None}


@app.post("/api/cohost")
async def create_cohost(body: NewCohost, request: Request) -> dict:
    """Start a call with an AI co-host. The length asked for is charged now; what
    isn't used comes back when the episode is saved. The phone joins /ws/cohost/{id}."""
    _require_origin(request)
    user = await require_user(request)
    req = body.request
    await _check_hosts(user.uid, [req.host])
    if not settings.memory_on:
        req = req.model_copy(update={"use_memory": False})
    cost = _cost(req.minutes)
    if user.credits < cost:
        raise _broke((
            f"Co-hosting uses credits: this call needs {cost} and you have {user.credits}. "
            "Listening, calling in and connecting are free."
        ))
    if cohosts.active_for(user.uid):
        raise HTTPException(status_code=409, detail="You're already on a call. Hang that one up first.")
    model = _check_capacity()
    intro = await _intro_for(user, body.use_show_intro)
    host = cast_cohost(req.host)
    you = (req.your_name.strip() or user.name or "You")[:40]
    if host.name.casefold() == you.casefold():
        host.name = f"{host.name} 2"[:40]
    # Long notes: the co-host gets their brief (usually written while you set up, see
    # cohost_notes) and searches all of them; without a brief, their first part.
    notes = req.notes[: settings.cohost_notes_max_chars]
    if settings.memory_on:
        book = notebook.as_text(await notebook.pages(store, user.uid, host.name))
        if book:
            notes = (f"FROM {host.name.upper()}'S NOTEBOOK:\n{book}"
                     + (f"\n\nNOTES FOR THIS CALL:\n{notes}" if notes.strip() else ""))[: settings.cohost_notes_max_chars]
    given, index, brief = notes, None, None
    if len(notes) > settings.cohost_source_chars:
        brief = await briefs.get(user.uid, notes, lambda: model.brief_notes(notes),
                                 settings.cohost_brief_timeout_seconds)
        given = brief or notes[: settings.cohost_source_chars]
        index = await asyncio.to_thread(notes_mod.NotesIndex, notes)
    mode = COHOST_MODES_BY_ID[req.mode]
    label = f"Co-host · {mode['label']}"
    topic = req.topic.strip()
    title = topic.splitlines()[0] if topic else "Co-hosted episode"
    title = title if len(title) <= 60 else title[:59].rstrip() + "…"
    show_id = secrets.token_urlsafe(9)
    now = time.time()
    doc = {
        "id": show_id,
        "kind": "cohost",
        "owner_uid": user.uid,
        "owner_name": user.name,
        "visibility": body.visibility,
        "shared_with": await _clean_share_list(user, body.shared_with),
        "template": None,
        "album_ids": [],
        "tags": [],
        "status": "live",
        "ended_reason": None,
        "created_at": now,
        "started_at": now,
        "ended_at": None,
        # vibe / style_label / accent: what style_revisions() reads for revision 0
        "request": {**req.model_dump(exclude={"notes"}), "vibe": None, "style_label": label,
                    "accent": mode["accent"]},
        "source": {"chars": len(notes), "names": req.notes_names or [title], "brief": brief is not None},
        "title": title,
        "tagline": "",
        "about": "",
        "accent": mode["accent"],
        "vibe": None,
        "style": mode["prompt"],
        "style_label": label,
        "style_history": [],
        "hosts": [
            {"name": you, "persona": "", "voice": "", "gender": "", "you": True},
            {"name": host.name, "persona": host.persona, "voice": host.voice, "gender": host.gender, "face": host.face},
        ],
        "beats": [],
        "minutes": req.minutes,
        "language": req.language,
        "credits_charged": 0,
        "samples": 0,
        "duration_s": 0,
        "audio": None,
        "counts": {},
        # The co-host welcomes listeners to the show by name; the theme is mixed into
        # the edited episode when it's saved (cohost.py).
        "intro": intro,
    }
    await _charge(user, cost, show_id)
    doc["credits_charged"] = cost
    try:
        await store.create_show(doc)
        await store.put_text(show_id, "source.txt", f"{topic}\n\n{notes}".strip())
    except Exception:
        await accounts.adjust_credits(user.uid, cost, reason="refund", show_id=show_id, note="Couldn't start")
        raise
    remembered = await memory.recall(store, user.uid, host.name) if req.use_memory else []
    call = CohostSession(doc=doc, request=req, host=host, you=you, notes=given, gemini=model,
                         settings=settings, store=store, on_closed=cohosts.remove, music=library, index=index,
                         memories=remembered)
    cohosts.add(call)
    return {"id": show_id, "trimmed": len(req.notes) > settings.cohost_notes_max_chars,
            "notes": "whole" if index is None else "brief" if brief else "first_part",
            "credits": (await accounts.get(user.uid)).credits}  # type: ignore[union-attr]


@app.get("/api/shows")
async def list_shows(request: Request, scope: str = "mine") -> dict:
    user = await current_user(request)
    if scope == "public":
        docs = await store.list_shows(visibility="public", limit=200)
    elif user is None:
        raise HTTPException(status_code=401, detail="Sign in first.")
    elif scope == "shared":
        named = await store.list_shows(shared_with=user.uid, limit=200)
        conns = await accounts.connection_ids(user.uid)
        by_conns = await store.list_shows(owner_in=conns, visibility="connections", limit=200) if conns else []
        docs = list({d["id"]: d for d in named + by_conns if d.get("owner_uid") != user.uid}.values())
    else:
        docs = _no_briefings(await store.list_shows(owner_uid=user.uid, limit=500))  # those are on /briefings
    by_id = {d["id"]: _fresh(d) for d in docs}   # live docs are fresher than the stored copies
    visible = [d for d in by_id.values() if scope == "mine" or (published(d) and not _recording(d))]
    visible.sort(key=lambda d: d.get("created_at", 0), reverse=True)
    return {"shows": [_list_item(d) for d in visible]}


@app.get("/api/shows/{show_id}")
async def get_show(show_id: str, request: Request) -> dict:
    doc, room, user = await _viewable(request, show_id)
    role = accounts.role(user, doc)
    share = f"/show/{show_id}"
    if _recording(doc):
        call = cohosts.get(show_id)
        if role != "producer" or call is None:
            raise HTTPException(status_code=409, detail=(
                "This episode is still being recorded. Check back in a few minutes."))
        return {"show": call.public_show(), "live": True, "role": role, "share_url": share,
                "call": f"/cohost/{show_id}"}
    extras = await _show_extras(doc, user)
    if room and not room.finalized.is_set():
        return {"show": room.public_show(), "live": True, "role": role, "share_url": share, **extras}
    if doc.get("kind") == "memo" and role == "producer":
        extras["memo"] = _memo_for_owner(doc)
    children = await store.load_children(show_id)
    return {
        "show": _public_doc(doc),
        "live": False,
        "role": role,
        "share_url": share,
        **extras,
        "segments": children["segments"],
        "comments": [c for c in children["comments"] if c.get("status") != "removed"],
        "context": [{k: v for k, v in x.items() if k != "text_path"} for x in children["context"]],
    }


@app.get("/api/shows/{show_id}/qr.svg")
async def show_qr(show_id: str, request: Request) -> Response:
    """A QR code for this pod's page, for the stage (Shift Q in the studio): whoever scans it
    lands on the pod, signed in or not. The URL is the public one when it's configured."""
    doc, _ = await _show_doc(show_id)
    user = await require_user(request)
    _owner(doc, user)
    try:
        import segno
    except ImportError as exc:
        raise HTTPException(status_code=503, detail="QR codes need the segno package.") from exc
    base = (settings.public_url or str(request.base_url)).rstrip("/")
    buf = io.BytesIO()          # a whole SVG document (with its namespace), so an <img> can show it
    segno.make(f"{base}/show/{show_id}", error="m").save(buf, kind="svg", scale=10, border=1, dark="#14161D", light=None)
    return Response(content=buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@app.patch("/api/shows/{show_id}")
async def share_show(show_id: str, body: ShareSettings, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    doc, room = await _show_doc(show_id)
    _owner(doc, user)
    _not_a_briefing(doc)
    fields = {"visibility": body.visibility, "shared_with": await _clean_share_list(user, body.shared_with)}
    if body.visibility == "public" and doc.get("visibility") != "public":
        fields["published_at"] = time.time()
    doc.update(fields)
    await store.update_show(show_id, fields)
    return {"visibility": doc["visibility"], "shared_with": doc["shared_with"]}


@app.patch("/api/shows/{show_id}/organize")
async def organize_show(show_id: str, body: Organize, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    doc, _ = await _show_doc(show_id)
    _owner(doc, user)
    _not_a_briefing(doc)
    fields: dict = {}
    if body.album_ids is not None:
        fields["album_ids"] = await _owned_album_ids(user, body.album_ids)
    if body.tags is not None:
        fields["tags"] = _clean_tags(body.tags)
    if fields:
        doc.update(fields)
        await store.update_show(show_id, fields)
    return {"album_ids": doc.get("album_ids", []), "tags": doc.get("tags", [])}


# ---- albums ---------------------------------------------------------------------------------------

async def _album_or_404(album_id: str, user: User | None) -> dict:
    album = await store.get_album(album_id)
    if not album or not await accounts.can_view(user, album):
        raise HTTPException(status_code=404, detail="No such album, or it isn't shared with you.")
    return album


@app.get("/api/albums")
async def list_my_albums(request: Request) -> dict:
    user = await require_user(request)
    albums = await store.list_albums(owner_uid=user.uid)
    shows = await store.list_shows(owner_uid=user.uid, limit=1000)
    counts: dict[str, int] = {}
    for d in shows:
        for a in d.get("album_ids", []):
            counts[a] = counts.get(a, 0) + 1
    return {"albums": [_album_out(a, counts.get(a["id"], 0)) for a in albums]}


@app.post("/api/albums")
async def create_album(body: AlbumIn, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    if len(await store.list_albums(owner_uid=user.uid)) >= MAX_ALBUMS:
        raise HTTPException(status_code=422, detail=f"You can keep up to {MAX_ALBUMS} albums.")
    album = {
        **body.model_dump(), "title": body.title.strip(), "description": body.description.strip(),
        "id": secrets.token_urlsafe(8), "owner_uid": user.uid, "owner_name": user.name,
        "shared_with": [], "created_at": time.time(),
    }
    await store.put_album(album)
    return _album_out(album, 0)


@app.get("/api/albums/{album_id}")
async def get_album(album_id: str, request: Request) -> dict:
    user = await current_user(request)
    album = await _album_or_404(album_id, user)
    mine = bool(user and user.uid == album["owner_uid"])
    shows = await _visible(user, await store.list_shows(album_id=album_id, limit=500), drafts=mine)
    subs = await _subscribed_to(user)
    owner = await accounts.get(album["owner_uid"])
    return {
        "album": _album_out(album, len(shows)),
        "mine": mine,
        "owner": owner.public() if owner else {"uid": album["owner_uid"], "name": album.get("owner_name", ""), "photo": ""},
        "shows": [_list_item(d) for d in shows],
        "subscribers": await store.count_subscribers(f"album:{album_id}"),
        "subscribed": ("album", album_id) in subs,
    }


@app.put("/api/albums/{album_id}")
async def update_album(album_id: str, body: AlbumIn, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    album = await _album_or_404(album_id, user)
    if album["owner_uid"] != user.uid:
        raise HTTPException(status_code=403, detail="Only the album's creator can change it.")
    album.update(body.model_dump(), title=body.title.strip(), description=body.description.strip(),
                 updated_at=time.time())
    await store.put_album(album)
    return _album_out(album)


@app.delete("/api/albums/{album_id}")
async def delete_album(album_id: str, request: Request) -> dict:
    """The album goes; its pods stay, just no longer grouped."""
    _require_origin(request)
    user = await require_user(request)
    album = await _album_or_404(album_id, user)
    if album["owner_uid"] != user.uid and not user.admin:
        raise HTTPException(status_code=403, detail="Only the album's creator can delete it.")
    for d in await store.list_shows(album_id=album_id, limit=2000):
        d = _fresh(d)
        d["album_ids"] = [a for a in d.get("album_ids", []) if a != album_id]
        await store.update_show(d["id"], {"album_ids": d["album_ids"]})
    await store.delete_album(album_id)
    return {"ok": True}


# ---- creators and subscriptions ---------------------------------------------------------------------

@app.get("/api/creators/{uid}")
async def creator_page(uid: str, request: Request) -> dict:
    other = await accounts.get(uid)
    if other is None:
        raise HTTPException(status_code=404, detail="No such creator.")
    viewer = await current_user(request)
    shows = await _visible(viewer, _no_briefings(await store.list_shows(owner_uid=uid, limit=300)))
    albums = [a for a in await store.list_albums(owner_uid=uid) if await accounts.can_view(viewer, a)]
    counts: dict[str, int] = {}
    for d in shows:
        for a in d.get("album_ids", []):
            counts[a] = counts.get(a, 0) + 1
    subs = await _subscribed_to(viewer)
    return {
        "user": other.public(),
        "you": bool(viewer and viewer.uid == uid),
        "subscribers": await store.count_subscribers(f"creator:{uid}"),
        "subscribed": ("creator", uid) in subs,
        "albums": [_album_out(a, counts.get(a["id"], 0)) for a in albums],
        "shows": [_list_item(d) for d in shows],
    }


class SubscribeIn(BaseModel):
    kind: Literal["creator", "album"]
    id: str = Field(min_length=1, max_length=128)


@app.get("/api/subscriptions")
async def list_subscriptions(request: Request) -> dict:
    user = await require_user(request)
    out = []
    for s_ in await store.list_subscriptions(user.uid):
        if s_["kind"] == "creator":
            other = await accounts.get(s_["target_id"])
            if other:
                out.append({"kind": "creator", "id": other.uid, "title": other.name, "photo": other.photo, "at": s_["at"]})
        else:
            album = await store.get_album(s_["target_id"])
            if album and await accounts.can_view(user, album):
                out.append({"kind": "album", "id": album["id"], "title": album["title"], "accent": album.get("accent"),
                            "by": album.get("owner_name", ""), "at": s_["at"]})
    return {"subscriptions": out}


@app.post("/api/subscriptions")
async def subscribe(body: SubscribeIn, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    if body.kind == "creator":
        if body.id == user.uid:
            raise HTTPException(status_code=422, detail="That's you.")
        if await accounts.get(body.id) is None:
            raise HTTPException(status_code=404, detail="No such creator.")
    else:
        album = await _album_or_404(body.id, user)
        if album["owner_uid"] == user.uid:
            raise HTTPException(status_code=422, detail="That's your own album.")
    target = f"{body.kind}:{body.id}"
    await store.put_subscription({
        "id": _sub_id(user.uid, body.kind, body.id), "subscriber_uid": user.uid, "kind": body.kind,
        "target_id": body.id, "target": target, "at": time.time(),
    })
    return {"subscribed": True, "subscribers": await store.count_subscribers(target)}


@app.delete("/api/subscriptions/{kind}/{target_id}")
async def unsubscribe(kind: str, target_id: str, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    if kind not in {"creator", "album"}:
        raise HTTPException(status_code=404, detail="Unknown subscription.")
    try:
        await store.delete_subscription(_sub_id(user.uid, kind, target_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Unknown subscription.") from exc
    return {"subscribed": False, "subscribers": await store.count_subscribers(f"{kind}:{target_id}")}


@app.get("/api/feed")
async def feed(request: Request) -> dict:
    """Pods from the creators and albums you subscribe to that you're allowed to hear,
    newest first; "new" means since you last opened the feed."""
    user = await require_user(request)
    subs = await store.list_subscriptions(user.uid)
    seen = float((await store.get_user(user.uid) or {}).get("feed_seen_at") or 0)
    found: dict[str, tuple[dict, str]] = {}
    for s_ in subs:
        if s_["kind"] == "creator":
            other = await accounts.get(s_["target_id"])
            docs, via = await store.list_shows(owner_uid=s_["target_id"], limit=100), other.name if other else ""
        else:
            album = await store.get_album(s_["target_id"])
            if not album or not await accounts.can_view(user, album):
                continue
            docs, via = await store.list_shows(album_id=album["id"], limit=100), album["title"]
        for d in await _visible(user, [d for d in docs if d["id"] not in found and d.get("owner_uid") != user.uid]):
            found[d["id"]] = (d, via)
    items = sorted(found.values(), key=lambda x: x[0].get("created_at", 0), reverse=True)[:200]
    shows = [{**_list_item(d), "via": via, "new": float(d.get("created_at") or 0) > seen} for d, via in items]
    return {"shows": shows, "unseen": sum(s_["new"] for s_ in shows), "subscriptions": len(subs)}


@app.post("/api/feed/seen")
async def feed_seen(request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    await store.update_user(user.uid, {"feed_seen_at": time.time()})
    return {"ok": True}


# ---- stats ------------------------------------------------------------------------------------------

@app.get("/api/shows/{show_id}/stats")
async def show_stats(show_id: str, request: Request) -> dict:
    user = await require_user(request)
    doc, room = await _show_doc(show_id)
    if doc.get("owner_uid") != user.uid and not user.admin:
        raise HTTPException(status_code=403, detail="Only the pod's creator can see its stats.")
    sessions = await store.list_sessions(show_id)
    live = bool(room and not room.finalized.is_set())
    if live:
        sessions += room.open_sessions()  # type: ignore[union-attr]
    comments = len(room.comments) if live else int((doc.get("counts") or {}).get("comments", 0))  # type: ignore[union-attr]
    summary = stats_mod.summarize(
        doc, sessions, comments=comments,
        live_now=room.listening_now() if live else None,  # type: ignore[union-attr]
        timeline=room.listener_timeline if live else None,  # type: ignore[union-attr]
        subscribers=await store.count_subscribers(f"creator:{user.uid}"),
    )
    if live:
        summary["engagement"]["hearts"] = room.hearts  # type: ignore[union-attr]
    return {"show": {"id": doc["id"], "title": doc.get("title", ""), "accent": doc.get("accent"),
                     "status": "live" if live else doc.get("status"), "created_at": doc.get("created_at")},
            "live": live, "stats": summary}


@app.get("/api/me/stats")
async def my_stats(request: Request) -> dict:
    user = await require_user(request)
    docs = [_fresh(d) for d in _no_briefings(await store.list_shows(owner_uid=user.uid, limit=60)) if published(d)]
    all_sessions = await asyncio.gather(*(store.list_sessions(d["id"]) for d in docs))
    rows = [stats_mod.overview_row(d, stats_mod.summarize(d, ss)) for d, ss in zip(docs, all_sessions)]
    albums = await store.list_albums(owner_uid=user.uid)
    album_subs = await asyncio.gather(*(store.count_subscribers(f"album:{a['id']}") for a in albums))
    return {
        "pods": rows,
        "totals": {
            "pods": len(rows),
            "listeners": sum(r["listeners"] for r in rows),
            "replays": sum(r["replays"] for r in rows),
            "listened_s": round(sum(r["listened_s"] for r in rows), 1),
        },
        "subscribers": {
            "creator": await store.count_subscribers(f"creator:{user.uid}"),
            "albums": [{"id": a["id"], "title": a["title"], "subscribers": n} for a, n in zip(albums, album_subs)],
        },
    }


@app.post("/api/shows/{show_id}/listen")
async def replay_progress(show_id: str, request: Request) -> dict:
    """The replay player reports how far it got (also from sendBeacon on page exit).
    Live listening is counted by the socket instead."""
    _require_origin(request)
    try:
        body = json.loads(await request.body() or b"{}")
        sid = _token(body.get("sid"))
        pos = max(0.0, float(body.get("pos") or 0))
        played = max(0.0, float(body.get("played") or 0))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="Bad progress report.") from exc
    if not sid:
        raise HTTPException(status_code=422, detail="Bad progress report.")
    if not LISTEN_LIMIT.take(sid):
        return {"ok": False}
    doc, room, user = await _viewable(request, show_id)
    if (room and not room.finalized.is_set()) or (user and user.uid == doc.get("owner_uid")):
        return {"ok": True}
    now = time.time()
    session_id = f"r-{sid}"
    before = await store.get_session(show_id, session_id) or {}
    started = float(before.get("joined_at") or now)
    duration = float(doc.get("duration_s") or 0)
    pos = min(pos, duration) if duration else pos
    furthest = max(pos, float(before.get("leave_pos") or 0))
    await store.put_session(show_id, {
        "id": session_id, "kind": "replay", "uid": user.uid if user else None,
        "name": user.name if user else None, "lid": _token(body.get("lid")), "role": accounts.role(user, doc),
        "joined_at": started, "left_at": now, "join_pos": before.get("join_pos", round(pos, 1)),
        "leave_pos": round(furthest, 1),
        # Never more listening than time has passed since they pressed play.
        "listened_s": round(max(float(before.get("listened_s") or 0), min(played, now - started + 10)), 1),
        "completed": bool(before.get("completed")) or bool(body.get("ended")) or (duration > 0 and furthest >= duration - 5),
    })
    return {"ok": True}


@app.post("/api/shows/{show_id}/start")
async def start_draft(show_id: str, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    doc, room = await _show_doc(show_id)
    _owner(doc, user)
    if room or doc.get("status") != "draft":
        raise HTTPException(status_code=409, detail="Only drafts can be started.")
    source = await store.get_text(show_id, "source.txt") or ""
    try:
        req = ShowRequest(source=source, **doc["request"])
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="This draft can't be started: its source is missing.") from exc
    await _check_hosts(user.uid, req.hosts, lenient=True)
    if req.creator and (await voices_mod.own_voice(store, user.uid) or {}).get("id") != req.creator.voice:
        req = req.model_copy(update={"creator": None})
    model = _check_capacity()
    intro = doc.get("intro") or AUTO_INTRO
    theme, tail, music = await _live_music(user.uid, intro, music_mood_for(req.vibe, doc.get("template")), show_id)
    cost = _cost(req.minutes, req.research)
    await _charge(user, cost, show_id)
    now = time.time()
    fields = {"status": "live", "started_at": now, "created_at": now, "credits_charged": cost,
              "credits_per_minute": _rate(req.research), "music": music,
              "request": req.model_dump(exclude={"source"}),
              "own_voice": voices_mod.label(req.hosts, req.creator, doc.get("owner_name") or user.name)}
    doc.update(fields)
    await store.update_show(show_id, fields)
    _start_room(doc, req, source, model, intro=theme, outro=tail)
    return {"id": show_id}


@app.post("/api/shows/{show_id}/continue")
async def continue_show(show_id: str, body: ContinueShow, request: Request) -> dict:
    """Owner: the next episode, from where this one left off. The same source, hosts, style,
    length and settings (the stored request, private parts included), with the planner told
    what the last episode covered, how it signed off, what the hosts offered to cover next
    and what the listener chose. A new pod: it charges credits like any other."""
    _require_origin(request)
    user = await require_user(request)
    doc, room = await _show_doc(show_id)
    _owner(doc, user)
    if doc.get("kind") or not doc.get("request"):
        raise HTTPException(status_code=422, detail="Only a regular pod can be continued.")
    if (room is not None and not room.finalized.is_set()) or doc.get("status") not in {"finished", "failed", "interrupted"}:
        raise HTTPException(status_code=409, detail="Wait for this pod to end, then continue it.")
    source = await store.get_text(show_id, "source.txt") or ""
    try:
        prev = ShowRequest(source=source, **doc["request"])
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="This pod can't be continued: its source is missing.") from exc
    await _check_hosts(user.uid, prev.hosts, lenient=True)
    intro = await _intro_for(user, True)
    creator = await voices_mod.creator_for(store, user.uid, memo_mod.credit_name("", user.name),
                                           ["welcome"] if intro.get("own_welcome") else [])
    children = await store.load_children(show_id)
    closing = (children["segments"] or [{}])[-1].get("lines", [])
    req = prev.model_copy(update={
        "mode": "live", "direction": follow_on_brief(doc, closing, body.topic), "show_name": intro["show_name"],
        "intro_line": intro["intro_line"], "intro_style": intro["opening"], "creator": creator,
    })
    new = NewShow(request=req, live=True, visibility=doc.get("visibility") or "private",
                  shared_with=list(doc.get("shared_with") or []), template=doc.get("template"),
                  album_ids=list(doc.get("album_ids") or []), tags=list(doc.get("tags") or []))
    return await _new_show(user, new, req, intro, enrich=False,
                           extra={"continued_from": {"id": show_id, "title": doc.get("title", "")}})


@app.delete("/api/shows/{show_id}")
async def delete_show(show_id: str, request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    doc, room = await _show_doc(show_id)
    if doc.get("owner_uid") != user.uid and not user.admin:
        raise HTTPException(status_code=403, detail="Only the pod's creator can delete it.")
    call = cohosts.get(show_id)
    if call and not call.finalized.is_set():
        call.end_now("deleted")
        try:
            await asyncio.wait_for(call.finalized.wait(), timeout=10)
        except asyncio.TimeoutError:
            pass
    if room:
        room.end_now("stopped")
        try:
            await asyncio.wait_for(room.finalized.wait(), timeout=10)
        except asyncio.TimeoutError:
            pass
        room.close()
    job = renders.get(show_id)
    if job:
        await job.cancel()
    if doc.get("kind") == "memo" and doc.get("status") in {"rendering", "review"}:
        await memo_mod.settle(store, accounts, doc["owner_uid"], show_id, keep=0, note="Pod deleted")
    await store.delete_show(show_id)
    return {"ok": True}


# ---- voice memos and your show intro --------------------------------------------------------

@app.post("/api/memos")
async def create_memo(request: Request, audio: UploadFile = File(...), options: str = Form(default="{}")) -> dict:
    _require_origin(request)
    user = await require_user(request)
    try:
        opts = MemoOptions.model_validate_json(options)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Those memo options aren't valid.") from exc
    await _check_hosts(user.uid, opts.hosts)
    cap = settings.memo_max_mb * 1024 * 1024
    data = await audio.read(cap + 1)
    if len(data) > cap:
        raise HTTPException(status_code=413, detail=f"Voice memos can be up to {settings.memo_max_mb} MB.")
    mime = sniff_audio(data)
    if not mime:
        raise HTTPException(status_code=422, detail=(
            "That doesn't look like a recording we can use. Try M4A, MP3, WAV, WebM or Ogg."))
    if opts.client_duration_s and opts.client_duration_s > settings.memo_max_seconds:
        raise HTTPException(status_code=422, detail=(
            f"Voice memos can be up to {settings.memo_max_seconds // 60} minutes long."))
    music = await _check_music(user.uid, opts.music, generate=True)
    model = _check_render_capacity(user)
    pod_cost = _cost(opts.minutes)
    music_cost = settings.music_credits if music == "generate" else 0
    if user.credits < pod_cost + music_cost:
        raise _broke((
            f"This pod needs {pod_cost + music_cost} credits and you have {user.credits}. "
            "Listening, calling in and connecting are free."))
    if not MEMO_UPLOADS.take(user.uid):
        raise HTTPException(status_code=429, detail="That's a lot of memos at once. Try again in a few minutes.")

    show_id = secrets.token_urlsafe(9)
    credit = memo_mod.credit_name(opts.credit_as, user.name)
    memo = {"file": f"memo.{AUDIO_EXTENSIONS[mime]}", "mime": mime, "bytes": len(data),
            "duration_s": opts.client_duration_s, "credit": credit}
    intro = await _intro_for(user, opts.use_show_intro)
    creator = await voices_mod.creator_for(
        store, user.uid, credit, (["memo"] if opts.open_in_my_voice else []) + (["welcome"] if intro.get("own_welcome") else []))
    doc = memo_mod.new_doc(
        show_id, uid=user.uid, owner_name=user.name, opts=opts.model_copy(update={"music": music}), memo=memo,
        intro=intro, shared_with=await _clean_share_list(user, opts.shared_with),
        album_ids=await _owned_album_ids(user, opts.album_ids), tags=_clean_tags(opts.tags),
    )
    doc["creator"] = creator.model_dump() if creator else None       # private: never in _public_doc
    doc["own_voice"] = voices_mod.label(opts.hosts, creator, user.name)
    await store.create_show(doc)
    try:
        await store.put_show_file(show_id, memo["file"], data, mime)
        if not opts.review:     # one-shot: charged now; a reviewed memo is charged at Produce
            await _charge_memo(user, doc, pod_cost, music_cost)
    except Exception:
        await memo_mod.settle(store, accounts, user.uid, show_id, keep=0, note="Couldn't start")
        await store.delete_show(show_id)
        raise
    _start_memo(doc, model, "prepare")
    return {"id": show_id, "credits": (await accounts.get(user.uid)).credits}  # type: ignore[union-attr]


@app.post("/api/memos/{show_id}/produce")
async def produce_memo(show_id: str, body: ProduceMemo, request: Request) -> dict:
    """Make a memo pod the owner has reviewed (with their edits), or try a failed one again."""
    _require_origin(request)
    user = await require_user(request)
    doc, _ = await _show_doc(show_id)
    _owner(doc, user)
    status = doc.get("status")
    if doc.get("kind") != "memo" or renders.get(show_id) or status not in {"review", "failed"}:
        raise HTTPException(status_code=409, detail="This pod is already being made, or already made.")
    phase = "produce" if doc.get("plan_draft") else "prepare"
    if phase == "prepare" and not MEMO_UPLOADS.take(user.uid):
        raise HTTPException(status_code=429, detail="That's a lot of memos at once. Try again in a few minutes.")
    opts = MemoOptions.model_validate(doc["memo_options"])
    minutes = body.minutes or opts.minutes
    music = await _check_music(user.uid, body.music if body.music is not None else opts.music, generate=True)
    model = _check_render_capacity(user)
    pod_cost = _cost(minutes)
    music_cost = settings.music_credits if music == "generate" else 0
    if user.credits < pod_cost + music_cost:
        raise _broke(f"This pod needs {pod_cost + music_cost} credits and you have {user.credits}.")
    await _charge_memo(user, doc, pod_cost, music_cost)
    # How long the memo, research and outline took stays on record.
    render = {**memo_mod.fresh_render(opts.review), "timings": (doc.get("render") or {}).get("timings", {})}
    fields = {"status": "rendering", "ended_reason": None, "minutes": minutes, "render": render,
              "memo_options": {**opts.model_dump(), "minutes": minutes, "music": music}}
    doc.update(fields)
    await store.update_show(show_id, fields)
    _start_memo(doc, model, phase, body if phase == "produce" else None)
    return {"id": show_id, "credits": (await accounts.get(user.uid)).credits}  # type: ignore[union-attr]


@app.get("/api/memos/{show_id}/audio")
async def memo_audio(show_id: str, request: Request) -> Response:
    """The memo as it was recorded. Only ever its owner's to hear."""
    user = await require_user(request)
    doc, _ = await _show_doc(show_id)
    _owner(doc, user)
    memo = doc.get("memo") or {}
    data = await store.get_show_file(show_id, memo["file"]) if memo.get("file") else None
    if not data:
        raise HTTPException(status_code=404, detail="That memo's recording isn't here any more.")
    # Browsers know M4A as audio/mp4.
    return _bytes_response(request, data, "audio/mp4" if memo.get("mime") == "audio/m4a" else memo.get("mime", ""))


@app.get("/api/music/{pack_id}/preview")
async def music_preview(pack_id: str, request: Request) -> FileResponse:
    """A studio-library theme, to hear before you choose it (the show intro page)."""
    await require_user(request)
    pack = next((p for p in library.packs if p.id == pack_id), None)
    path = (library.root / pack.file) if pack else None
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="No such theme.")
    return FileResponse(path, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/me/music")
async def my_music(request: Request) -> dict:
    """Original music made for you, to reuse on another pod or as your show's theme."""
    user = await require_user(request)
    items = sorted(await store.list_items(user.uid, "music"), key=lambda i: i.get("created_at", 0), reverse=True)
    return {"music": [{"id": f"{MINE}{i['id']}", "label": i.get("label", ""), "mood": i.get("mood", ""),
                       "created_at": i.get("created_at")} for i in items]}


@app.get("/api/me/intro")
async def get_show_intro(request: Request) -> dict:
    user = await require_user(request)
    return {"intro": (await store.get_user(user.uid) or {}).get("show_intro")}


@app.put("/api/me/intro")
async def save_show_intro(body: ShowIntroIn, request: Request) -> dict:
    """Your show intro: every pod you make opens with it, unless you switch it off for one."""
    _require_origin(request)
    user = await require_user(request)
    intro = {"show_name": body.show_name.strip(), "intro_line": body.intro_line.strip(),
             "opening": body.opening if body.opening in INTRO_OPENINGS_BY_ID else "warm",
             "music": await _check_music(user.uid, body.music), "enabled": body.enabled, "updated_at": time.time(),
             # the welcome in your own voice: only with one to say it in
             "own_welcome": bool(body.own_welcome and await voices_mod.own_voice(store, user.uid))}
    await store.update_user(user.uid, {"show_intro": intro})
    return {"intro": intro}


@app.delete("/api/me/intro")
async def delete_show_intro(request: Request) -> dict:
    _require_origin(request)
    user = await require_user(request)
    await store.update_user(user.uid, {"show_intro": None})
    return {"intro": None}


# ---- during a pod -------------------------------------------------------------------------

def _show_topic(doc: dict, room) -> tuple[str, str]:
    """What the show is about and the chapter on air right now, for judging how a photo
    handed in relates to the show (ingest.ingest topic/chapter)."""
    runner = room.runner
    plan = runner.plan
    title = (plan.title if plan else "") or doc.get("title") or runner.req.title
    about = plan.about if plan else ""
    chapter = ""
    if plan and plan.beats:
        chapter = plan.beats[min(runner.beat, len(plan.beats) - 1)].title
    return (f"{title}: {about}" if about else title), chapter


def _context_when(when: str, *, producer: bool, relevance: str) -> str:
    """Where a new item lands. The producer's choice stands. A listener's item that has
    nothing to do with the show waits for the next chapter, where the brief asks for one
    warm line (prompts.TANGENT_NOTE) instead of a break-in."""
    if not producer and relevance == "unrelated" and when == "now":
        return "next"
    return when


@app.post("/api/shows/{show_id}/context")
async def add_context(
    show_id: str,
    request: Request,
    kind: str = Form(...),
    when: str = Form(default="now"),
    cite: bool = Form(default=True),
    name: str = Form(default=""),
    text: str = Form(default=""),
    url: str = Form(default=""),
    file: UploadFile | None = File(default=None),
    comment: str = Form(default=""),
    client_id: str = Form(default=""),
) -> dict:
    _require_origin(request)
    doc, room, user = await _viewable(request, show_id)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to add to the pod.")
    if not room or room.ended_reason:
        raise HTTPException(status_code=409, detail="This pod isn't live any more.")
    role = accounts.role(user, doc)
    producer = role == "producer"
    limiter = PRODUCER_CONTEXT if producer else GUEST_CONTEXT
    if not limiter.take(f"{show_id}:{user.uid}"):
        raise HTTPException(status_code=429, detail="One thing at a time. Give the hosts a minute with that.")
    if when not in {"now", "next", "background"} or kind not in {"text", "file", "link", "photo"}:
        raise HTTPException(status_code=422, detail="Unknown kind of context.")
    caps = ingest_mod.PRODUCER if producer else ingest_mod.GUEST
    data = await file.read(max(caps.file_bytes, caps.photo_bytes) + 1) if file else b""
    topic, chapter = _show_topic(doc, room)
    try:
        got = await ingest_mod.ingest(
            kind, caps=caps, gemini=gemini_or_none(), text=text, url=url, name=name,
            filename=(file.filename if file else "") or "", data=data, contact=str(request.base_url),
            topic=topic, chapter=chapter,
        )
        item = ContextItem(
            kind=got.kind, name=got.name, text=got.text, cite=cite,  # type: ignore[arg-type]
            when=_context_when(when, producer=producer, relevance=got.relevance),  # type: ignore[arg-type]
            relevance=got.relevance, added_by=user.name, from_creator=producer,
        )
        item, posted = room.add_context(item, role, comment=comment, caller=user.name, client_id=client_id)
    except SourceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    await store.put_text(show_id, f"context/{item.id}.txt", item.text)
    return {"context": item.public(), "comment": posted}


@app.post("/api/shows/{show_id}/transcribe")
async def transcribe_question(show_id: str, request: Request, audio: UploadFile = File(...)) -> dict:
    """The producer held the talk button: their question as text, ready to interrupt with."""
    _require_origin(request)
    user = await require_user(request)
    doc, room = await _show_doc(show_id)
    _owner(doc, user)
    if not room or room.ended_reason:
        raise HTTPException(status_code=409, detail="This pod isn't live any more.")
    if not TRANSCRIBE_LIMIT.take(f"{show_id}:{user.uid}"):
        raise HTTPException(status_code=429, detail="One at a time.")
    mime = AUDIO_TYPES.get((audio.content_type or "").split(";")[0].strip().lower())
    if mime is None:
        raise HTTPException(status_code=422, detail="That recording format isn't supported.")
    data = await audio.read(MAX_QUESTION_BYTES + 1)
    if not data or len(data) > MAX_QUESTION_BYTES:
        raise HTTPException(status_code=422, detail="Keep it under a minute.")
    try:
        text = await gemini().transcribe(data, mime)
    except Exception as exc:
        log.warning("couldn't transcribe a question: %s", exc)
        raise HTTPException(status_code=502, detail="Couldn't make that out. Try again, or type it.") from exc
    if not text:
        raise HTTPException(status_code=422, detail="Couldn't make that out. Try again, or type it.")
    return {"text": text}


@app.get("/api/shows/{show_id}/audio")
async def show_audio(show_id: str, request: Request, download: bool = False, raw: bool = False) -> Response:
    doc, room, user = await _viewable(request, show_id)
    filename = f"{_slug(doc.get('title', ''))}.mp3"
    if raw:   # a co-hosted call before it was edited, for its owner
        if user is None:
            raise HTTPException(status_code=401, detail="Sign in first.")
        _owner(doc, user)
        return await store.audio_response(show_id, doc, download, filename.replace(".mp3", "-unedited.mp3"),
                                          name="raw.mp3")
    if room and not room.finalized.is_set():
        disposition = "attachment" if download else "inline"
        return Response(
            room.mp3.snapshot(),
            media_type="audio/mpeg",
            headers={"Content-Disposition": f'{disposition}; filename="{filename}"', "Cache-Control": "no-store"},
        )
    return await store.audio_response(show_id, doc, download, filename)


# ---- the live socket -------------------------------------------------------------------------

@app.websocket("/ws/show/{show_id}")
async def show_socket(ws: WebSocket, show_id: str) -> None:
    await ws.accept()
    if not same_origin(ws.headers):
        return await ws.close(4403)
    room = rooms.get(show_id)
    if room is None or room.finalized.is_set():
        exists = await store.get_show(show_id)
        return await ws.close(4409 if exists else 4404)

    user = await current_user(ws)
    if not await accounts.can_view(user, room.doc):
        return await ws.close(4401 if user is None else 4403)
    role = accounts.role(user, room.doc)

    ip = client_ip(ws.headers, ws.client.host if ws.client else None)
    if len(room.conns) >= settings.max_listeners or room.conns_from(ip) >= settings.max_conns_per_ip:
        return await ws.close(4429)

    try:
        first = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=10))
    except (asyncio.TimeoutError, WebSocketDisconnect, ValueError, KeyError, RuntimeError):
        return
    if not isinstance(first, dict) or first.get("type") != "join":
        return await ws.close(4400)

    def sample(v) -> int | None:
        return int(v) if isinstance(v, (int, float)) and v >= 0 else None

    conn = Conn(ws, role, user.name if user else "Visitor", ip, uid=user.uid if user else None,
                lid=_token(first.get("lid")))
    if user and settings.memory_on:
        conn.remember_me = (await store.get_user(user.uid) or {}).get("remember_me") is not False
    room.join(conn, sample(first.get("have_from")), sample(first.get("have_to")))
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            raw = message.get("text")
            if raw is None:
                continue
            if len(raw) > WS_MESSAGE_BYTES:
                conn.error("too_large", "That message is too long.")
                continue
            if not conn.messages.take():
                conn.close(4429)
                break
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict):
                room.handle(conn, msg)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        room.leave(conn)


@app.websocket("/ws/cohost/{show_id}")
async def cohost_socket(ws: WebSocket, show_id: str) -> None:
    """The owner's phone on a co-host call. Close codes as /ws/show, plus 4410: the
    call was picked up on another connection (a newer tab or a reconnect)."""
    await ws.accept()
    if not same_origin(ws.headers):
        return await ws.close(4403)
    call = cohosts.get(show_id)
    if call is None or call.finalized.is_set():
        exists = await store.get_show(show_id)
        return await ws.close(4409 if exists else 4404)
    user = await current_user(ws)
    if user is None:
        return await ws.close(4401)
    if user.uid != call.doc.get("owner_uid"):
        return await ws.close(4403)
    try:
        first = json.loads(await asyncio.wait_for(ws.receive_text(), timeout=10))
    except (asyncio.TimeoutError, WebSocketDisconnect, ValueError, KeyError, RuntimeError):
        return
    if not isinstance(first, dict) or first.get("type") != "join":
        return await ws.close(4400)

    ip = client_ip(ws.headers, ws.client.host if ws.client else None)
    conn = Conn(ws, "producer", user.name, ip, uid=user.uid)
    mic = mic_bucket()
    call.attach(conn)
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            data = message.get("bytes")
            if data is not None:
                if len(data) > FRAME_BYTES or not mic.take(len(data)):
                    conn.close(4429)
                    break
                await call.on_audio(conn, data)
                continue
            raw = message.get("text")
            if raw is None or len(raw) > WS_MESSAGE_BYTES:
                continue
            if not conn.messages.take():
                conn.close(4429)
                break
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict):
                call.handle(conn, msg)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        call.detach(conn)

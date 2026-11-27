"""Faces for the personas people make (W5 of docs/plans/demo-upgrades.md).

The house cast has illustrated faces (house.py, drawn once by tools/make_faces.py). "Draw a face"
gives a persona of your own the same thing, from its description and never from a photo: the
closed-mouth portrait is drawn first, then edited into three more frames with everything but the
face kept the same (lips parted, mouth open, eyes closed). The style sentence and the edit
instructions live here, so the house and your personas are drawn in ONE style; make_faces.py
imports them.

Storage mirrors a designed voice's preview: the frames go through the store (local disk or the
GCS bucket) as faces/<uid>/<persona id>/<frame>.jpg, and are served by
GET /api/faces/<uid>/<persona id>/<v>/<frame>.jpg, public and cacheable. The persona keeps
`face`, that URL prefix, in the shape house faces have (/static/faces/house/<id>), so the client
(hosts.js faceOf) needs no change. <v> is when the face was drawn: it only busts caches, so
"Draw again" shows at once.

Cost: four images at roughly 4 cents each, so a draw is about 16 cents. limits.FACE_DRAWS_*
cap it per persona and per person per day.
"""
from __future__ import annotations

import io
import logging
import re
import time
from typing import Iterable

try:                                    # Pillow is in the venv for tools/make_faces.py, not in requirements.txt:
    import numpy as np                  # with it the frames are 512 px JPEGs like the house's; without, the
    from PIL import Image               # model's picture (a 1K PNG) is stored and served as it came
except ImportError:                     # pragma: no cover
    Image = None

log = logging.getLogger("podcasts.faces")

FRAMES = ("closed", "half", "open", "blink")
URL = "/api/faces"
SIZE = 512
QUALITY = 86
_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")

# One house style for everyone. The look of each host is separate; the style never changes.
STYLE = ("Illustration in soft flat vector shapes, warm dusk palette (plum, amber, rose, slate), gentle rim "
         "light, no outlines, head and shoulders, looking slightly off camera, calm expression, plain solid "
         "muted background, square, no text, an original fictional person.")

# The edits, each from the closed-mouth original; the words after "Change only the face:".
EDITS = {
    "half": "mouth slightly open, lips parted as if mid-word, teeth just visible",
    "open": "mouth clearly open as if saying 'ah', relaxed jaw, eyebrows a touch raised",
    "blink": "eyes fully closed in a soft blink, mouth as in the original",
}
EDIT_PROMPT = ("Edit this illustration. Keep EVERYTHING identical: the same character, pose, framing, hair, clothes, "
               "colours, background and style. Change only the face: {change}. Output the same square image.")

# A persona of your own is described in words, which may name someone real. The picture never is.
ORIGINAL = ("Never depict a real person; if the description names one, draw an original character "
            "with those traits.")
RETRIES = 3


class FaceError(Exception):
    """Why a face can't be drawn, in words a person can act on. `status` is the HTTP code."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


# ---- the prompt -------------------------------------------------------------------------------

def character(persona: dict) -> str:
    """The prompt for a persona's closed-mouth portrait: the house style, who they are (name,
    gender, their persona text, what they like and know), the original-person guard."""
    name = " ".join(str(persona.get("name") or "").split())[:40] or "the host"
    gender = {"female": "a woman", "male": "a man"}.get(persona.get("gender") or "", "a person")
    who = " ".join(str(persona.get("persona") or "").split())[:600]
    traits = []
    if persona.get("specialties"):
        traits.append(f"they know {' '.join(str(persona['specialties']).split())[:200]}")
    if persona.get("likes"):
        traits.append(f"they like {' '.join(str(persona['likes']).split())[:200]}")
    about = f" Who they are: {who}" if who else ""
    extra = f" {'; '.join(traits).capitalize()}." if traits else ""
    return f"{STYLE} Portrait of {name}, {gender}.{about}{extra} {ORIGINAL} Mouth closed."


# ---- the pictures -----------------------------------------------------------------------------

def sniff_mime(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


def _square(data: bytes):
    im = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = im.size
    if w != h:                       # the model is asked for a square; if it strays, keep the centre
        side = min(w, h)
        im = im.crop(((w - side) // 2, (h - side) // 2, (w - side) // 2 + side, (h - side) // 2 + side))
    return im.resize((SIZE, SIZE), Image.LANCZOS)


def _corners(im, pad: int = 28):
    a = np.asarray(im, dtype=np.float32)
    return np.concatenate([a[:pad, :pad], a[:pad, -pad:], a[-pad:, :pad], a[-pad:, -pad:]]).reshape(-1, 3).mean(0)


def _match_tint(im, base):
    """An edited frame with its colours shifted back onto the original's: the model drifts the
    whole picture a touch warmer or lighter now and then, which would flash at a blink. The plain
    background in the corners is the same in both, so the shift between them is the drift."""
    delta = _corners(base) - _corners(im)
    if np.abs(delta).max() < 2:
        return im
    return Image.fromarray(np.clip(np.asarray(im, dtype=np.float32) + delta, 0, 255).astype(np.uint8))


def square_jpeg(data: bytes, base: bytes | None = None) -> bytes:
    """Any image bytes as a square SIZE x SIZE JPEG, tinted like `base` when it's an edit of it.
    Without Pillow the bytes come back as they are."""
    if Image is None:
        return data
    im = _square(data)
    if base is not None:
        im = _match_tint(im, _square(base))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=QUALITY, optimize=True, progressive=True)
    return out.getvalue()


def _refusal(exc: Exception) -> FaceError:
    code = getattr(exc, "code", None)
    text = str(exc).lower()
    if code == 429 or "resource_exhausted" in text or "quota" in text:
        return FaceError("Impromptu can't draw right now (the drawing budget is used up). Try again later.", status=503)
    if "safety" in text or "blocked" in text or "prohibited" in text:
        return FaceError("Google wouldn't draw that description. Word who they are differently and try again.", status=422)
    return FaceError("Couldn't draw the face just now. Try again in a minute.", status=502)


async def _picture(gemini, prompt: str, image: bytes | None = None) -> bytes:
    """One image from the model, retried on a passing failure, never on the spending cap."""
    for attempt in range(1, RETRIES + 1):
        try:
            return await gemini.generate_image(prompt, image=image, mime=sniff_mime(image) if image else "image/jpeg")
        except Exception as exc:  # noqa: BLE001
            refusal = _refusal(exc)
            if refusal.status != 502 or attempt == RETRIES:
                log.warning("drawing failed (%s): %s", attempt, str(exc)[:200])
                raise refusal from exc
    raise AssertionError("unreachable")


async def draw(gemini, persona: dict) -> dict[str, bytes]:
    """The four frames of a persona's face: the portrait drawn from `character(persona)`, then
    each of EDITS made from it. Four image calls, about 40 seconds."""
    closed = square_jpeg(await _picture(gemini, character(persona)))
    frames = {"closed": closed}
    for frame, change in EDITS.items():
        frames[frame] = square_jpeg(await _picture(gemini, EDIT_PROMPT.format(change=change), closed), closed)
    return frames


# ---- keeping them -----------------------------------------------------------------------------

def _safe(part: str) -> str:
    if not _ID.match(part or ""):
        raise FaceError("No such face.", status=404)
    return part


def face_url(uid: str, pid: str, version: int) -> str:
    return f"{URL}/{_safe(uid)}/{_safe(pid)}/{int(version)}"


async def make(store, gemini, uid: str, persona: dict) -> dict:
    """Draw `persona`'s face and keep its frames. Returns the persona with `face` set (the caller
    saves it). Frames that were there are replaced; the new URL has a new version."""
    pid = _safe(persona.get("id", ""))
    _safe(uid)
    frames = await draw(gemini, persona)
    for frame, data in frames.items():
        await store.put_face(uid, pid, frame, data, sniff_mime(data))
    made = int(time.time())
    log.info("drew a face for %s's persona %s", uid, pid)
    return {**persona, "face": face_url(uid, pid, made), "face_made": made, "updated_at": time.time()}


async def remove(store, uid: str, persona: dict) -> dict:
    """Delete the frames and take the face off the persona (the caller saves it)."""
    await forget(store, uid, persona.get("id", ""))
    return {k: v for k, v in {**persona, "updated_at": time.time()}.items() if k not in ("face", "face_made")}


async def forget(store, uid: str, pid: str) -> None:
    """Delete a persona's frames, if any (with the persona itself, or on Remove the face)."""
    if _ID.match(uid or "") and _ID.match(pid or ""):
        await store.delete_faces(uid, pid)


async def frame(store, uid: str, pid: str, name: str) -> bytes | None:
    if name not in FRAMES or not _ID.match(uid or "") or not _ID.match(pid or ""):
        return None
    return await store.get_face(uid, pid, name)


async def check_hosts(store, uid: str | None, hosts: Iterable) -> None:
    """A host's face is only ever one of the user's own personas' (in place): anything else
    the browser sent is dropped, so no pod shows a picture its owner didn't draw here."""
    hosts = [h for h in hosts if getattr(h, "face", "")]
    if not hosts:
        return
    mine = {p.get("face") for p in (await store.list_items(uid, "personas") if uid else []) if p.get("face")}
    for h in hosts:
        if h.face not in mine:
            h.face = ""

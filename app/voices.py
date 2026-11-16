"""Custom voices: the record of every voice made on our Google project, whose it is, and its
stock stand-in. Plan: docs/plans/custom-voices.md.

A voice ID works for anyone who knows it, so Impromptu keeps its own record and checks every
host on the way in (check_hosts). The record is a per-user collection:

    users/{owner}/voices/{voice_...}   kind "designed" | "own"
    users/_house/voices/{voice_...}    kind "house": the house personas', open to everyone

    id, kind, owner_uid, label, persona, gender, language_code, fallback (a stock voice of the
    same gender), description (what it was made from), base_voice (what it was adjusted from),
    env (which server made it), created_at, missing (Google said it's gone),
    kept (False while you're still deciding: a new voice or an adjustment waiting for Keep),
    replaces (an adjustment: the voice it takes over from once kept)

A Google project keeps settings.voice_slots voices across every user AND every environment
on the same key. Each voice's display name on Google starts "<env>:<made at>:", so the daily
tidy-up only ever deletes voices its own environment made and never recorded.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Iterable

from . import house as house_voices
from .catalog import VOICE_GENDER, VOICES, is_custom_voice, pick_voice
from .config import Settings
from .models import HostRequest

if TYPE_CHECKING:
    from .llm import Gemini

log = logging.getLogger("podcasts.voices")

KIND = "voices"                 # the per-user collection
HOUSE = "_house"                # the owner the house personas' voices are filed under
ORPHAN_GRACE_SECONDS = 86_400   # a voice nobody recorded is left alone this long (a preview in progress)


class VoiceError(Exception):
    """Why a voice can't be used or made, in words a person can act on. `status` is the HTTP code."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


# ---- the record ---------------------------------------------------------------------------

async def find(store, uid: str | None, voice_id: str) -> dict | None:
    """The record of a voice `uid` may use: their own, or a house voice."""
    if not is_custom_voice(voice_id):
        return None
    designed = house_voices.by_id(voice_id)           # the house personas' (house.py), when switched on
    if designed:
        return house_voices.record(designed)
    for owner in ([uid] if uid else []) + [HOUSE]:
        for item in await store.list_items(owner, KIND):
            if item.get("id") == voice_id:
                return item
    return None


async def mine(store, uid: str) -> list[dict]:
    return [v for v in await store.list_items(uid, KIND) if v.get("kind") in ("designed", "own")]


async def house(store) -> list[dict]:
    return house_voices.records() + await store.list_items(HOUSE, KIND)


async def check_hosts(store, uid: str | None, hosts: Iterable[HostRequest]) -> None:
    """Every custom voice in `hosts` must be the user's own or a house voice. Fills in each one's
    gender and stock stand-in from the record (in place), so nothing downstream guesses."""
    for h in hosts:
        if not is_custom_voice(h.voice):
            if h.voice.startswith("voice_"):
                raise VoiceError("That voice ID isn't one we know.")
            continue
        rec = await find(store, uid, h.voice)
        if rec is None:
            raise VoiceError(f"{h.name or 'A host'} has a voice that isn't yours. Pick one of your voices or a studio voice.",
                             status=403)
        h.gender = rec.get("gender") or h.gender
        h.fallback = rec.get("fallback") if rec.get("fallback") in VOICES else pick_voice(h.gender or "female")
        if rec.get("missing"):          # Google no longer has it: speak with the stand-in from the start
            h.voice = h.fallback


async def check_voice(store, uid: str, voice: str) -> dict | None:
    """For a persona's voice: None for a stock voice or "auto", the record for one of theirs.
    Raises VoiceError for someone else's."""
    if not is_custom_voice(voice):
        return None
    rec = await find(store, uid, voice)
    if rec is None:
        raise VoiceError("That voice isn't yours. Pick one of your voices or a studio voice.", status=403)
    return rec


# ---- making and deleting ------------------------------------------------------------------

def _display_name(settings: Settings, label: str) -> str:
    return f"{settings.voice_env}:{int(time.time())}:{label.strip()[:40] or 'voice'}"


def _env_and_age(display_name: str) -> tuple[str, float | None]:
    env, _, rest = (display_name or "").partition(":")
    made, _, _ = rest.partition(":")
    return env, (float(made) if made.isdigit() else None)


async def room_for(store, gemini: Gemini, settings: Settings, uid: str, kind: str, *, adjusting: bool = False) -> None:
    """Raise VoiceError if `uid` can't keep another voice of `kind`: their allowance, then the
    project's slots (counted on Google, so every environment's voices count). Voices waiting
    for Keep count, so nobody piles them up. An adjustment may go one over for a moment: once
    kept it replaces the voice it came from."""
    if kind == "designed":
        have = sum(1 for v in await mine(store, uid) if v.get("kind") == "designed")
        if have >= settings.voices_per_user + (1 if adjusting else 0):
            raise VoiceError(f"You can keep {settings.voices_per_user} voices you designed. "
                             "Delete or adjust one of them instead.")
    if kind == "own" and any(v.get("kind") == "own" for v in await mine(store, uid)):
        raise VoiceError("You already have your own voice. Delete it first to record it again.")
    try:
        used = len(await gemini.saved_voices())
    except Exception as exc:  # noqa: BLE001
        log.warning("couldn't count the project's voices: %s", exc)
        raise VoiceError("Couldn't reach Google just now. Try again in a minute.", status=502) from exc
    limit = settings.voice_slots - (0 if kind == "house" else settings.voice_reserve)
    if used >= limit:
        raise VoiceError("Impromptu can't keep any more voices right now. Use a studio voice for now.", status=503)


async def design(store, gemini: Gemini, settings: Settings, *, uid: str, label: str, description: str,
                 gender: str, language_code: str = "en-US", persona: str = "", kind: str = "designed",
                 base_voice: str = "", fallback: str = "", kept: bool = True, replaces: str = "") -> tuple[dict, bytes]:
    """Make a voice from a description (or adjust `base_voice` by it), record it, and save its
    preview. Returns the record and the preview (WAV). House voices pass uid=HOUSE. kept=False:
    it waits for keep() (or deletion) and the tidy-up removes it after a day."""
    if gender not in ("female", "male"):
        raise VoiceError("Pick whether it's a female or a male voice.")
    description = " ".join(description.split())[:600]
    if len(description) < (3 if base_voice else 8):       # an adjustment can be one word: "Older"
        raise VoiceError("Describe the voice in a sentence: age, how it sounds, the accent.")
    # The allowance check, Google's ~15 s and the record are one step per person: without the
    # lock, requests sent at once all pass the check before any is recorded. One lock per
    # process is enough because the app runs as one instance (deploy.sh: --max-instances 1).
    async with _user_lock(uid):
        return await _make(store, gemini, settings, uid=uid, label=label, description=description, gender=gender,
                           language_code=language_code, persona=persona, kind=kind, base_voice=base_voice,
                           fallback=fallback, kept=kept, replaces=replaces)


_locks: dict[str, asyncio.Lock] = {}


def _user_lock(uid: str) -> asyncio.Lock:
    if len(_locks) > 5_000:                       # forget idle ones
        for k in [k for k, v in _locks.items() if not v.locked()]:
            _locks.pop(k, None)
    return _locks.setdefault(uid, asyncio.Lock())


async def _make(store, gemini: Gemini, settings: Settings, *, uid: str, label: str, description: str, gender: str,
                language_code: str, persona: str, kind: str, base_voice: str, fallback: str, kept: bool,
                replaces: str) -> tuple[dict, bytes]:
    await room_for(store, gemini, settings, uid, kind, adjusting=bool(replaces))
    prompted: dict = {"input": description}
    if base_voice:
        prompted["base_voice"] = base_voice
    spec: dict = {"type": "prompted", "display_name": _display_name(settings, label), "prompted": prompted}
    if not base_voice:
        spec.update(gender=gender, language_code=language_code)
    try:
        voice_id, preview = await gemini.create_voice(spec)
    except Exception as exc:  # noqa: BLE001
        log.warning("making a voice failed: %s", exc)
        if "safety" in str(exc).lower():
            # Google's check isn't steady: the same words can pass on the next try (seen 2026-11-16)
            raise VoiceError("Google didn't accept that description this time. Try again, or word it differently.") from exc
        raise VoiceError("Couldn't make that voice just now. Try again in a minute.", status=502) from exc
    stand_in = fallback if VOICE_GENDER.get(fallback) == gender else (
        base_voice if VOICE_GENDER.get(base_voice) == gender else pick_voice(gender))
    rec = {
        "id": voice_id, "kind": kind, "owner_uid": None if uid == HOUSE else uid, "label": label.strip()[:40],
        "persona": persona, "gender": gender, "language_code": language_code, "fallback": stand_in,
        "description": description, "base_voice": base_voice, "env": settings.voice_env,
        "created_at": time.time(), "missing": False, "kept": kept, "replaces": replaces,
    }
    await store.put_item(uid, KIND, rec)
    if preview:
        await store.put_user_file(uid, f"{voice_id}.wav", preview, "audio/wav")
    log.info("made voice %s (%s) for %s", voice_id, kind, uid)
    return rec, preview


# Accents a person can pick when describing a voice: the language code Google gets, and the words
# added to the description when it doesn't already name an accent.
ACCENTS = {
    "american": ("en-US", "a General American accent"),
    "british": ("en-GB", "a British accent"),
    "filipino": ("en-PH", "a Filipino English accent"),
    "australian": ("en-AU", "an Australian accent"),
    "indian": ("en-IN", "an Indian English accent"),
}


def with_accent(description: str, accent: str) -> tuple[str, str]:
    """The description to send and its language code, for one of ACCENTS."""
    code, words = ACCENTS.get(accent, ACCENTS["american"])
    text = " ".join(description.split()).rstrip(".")
    return (text + "." if "accent" in text.lower() else f"{text}, with {words}."), code


async def _own(store, uid: str, voice_id: str) -> dict:
    rec = next((v for v in await store.list_items(uid, KIND) if v.get("id") == voice_id), None)
    if rec is None:
        raise VoiceError("No such voice.", status=404)
    return rec


async def adjust(store, gemini: Gemini, settings: Settings, *, uid: str, voice_id: str, instruction: str) -> tuple[dict, bytes]:
    """A new voice made from one of `uid`'s designed voices by an instruction ("older, calmer").
    It waits for keep(); keeping it replaces the old one."""
    base = await _own(store, uid, voice_id)
    if base.get("kind") != "designed":
        raise VoiceError("Only a voice you designed can be adjusted.")
    if len(" ".join(instruction.split())) < 3:
        raise VoiceError("Say how to change it: older, calmer, a different accent.")
    for v in await store.list_items(uid, KIND):        # one adjustment waiting at a time
        if v.get("replaces") == voice_id and v.get("kept") is False:
            await delete(store, gemini, uid, v["id"])
    return await design(store, gemini, settings, uid=uid, label=base.get("label", ""), description=instruction,
                        gender=base.get("gender", "female"), language_code=base.get("language_code", "en-US"),
                        persona=base.get("persona", ""), base_voice=voice_id, fallback=base.get("fallback", ""),
                        kept=False, replaces=voice_id)


async def keep(store, gemini: Gemini, uid: str, voice_id: str) -> dict:
    """Keep a voice that was waiting. An adjustment takes over from the voice it came from:
    personas using the old one move to it, and the old one is deleted."""
    rec = await _own(store, uid, voice_id)
    rec = {**rec, "kept": True}
    old = rec.get("replaces") or ""
    rec["replaces"] = ""
    await store.put_item(uid, KIND, rec)
    if old:
        for p in await store.list_items(uid, "personas"):
            if p.get("voice") == old:
                await store.put_item(uid, "personas", {**p, "voice": voice_id, "updated_at": time.time()})
        try:
            await delete(store, gemini, uid, old)
        except VoiceError:
            pass                     # already gone
    return rec


async def delete(store, gemini: Gemini, uid: str, voice_id: str) -> None:
    """Delete a voice of `uid`'s from Google and from the record. Pods already made keep their audio."""
    rec = next((v for v in await store.list_items(uid, KIND) if v.get("id") == voice_id), None)
    if rec is None:
        raise VoiceError("No such voice.", status=404)
    try:
        await gemini.delete_voice(voice_id)
    except Exception as exc:  # noqa: BLE001
        if "not found" not in str(exc).lower() and getattr(exc, "code", None) != 404:
            raise VoiceError("Couldn't delete that voice just now. Try again in a minute.", status=502) from exc
    await store.delete_item(uid, KIND, voice_id)
    log.info("deleted voice %s of %s", voice_id, uid)


async def preview(store, uid: str | None, voice_id: str) -> bytes | None:
    """A voice's preview clip (WAV), if `uid` may use the voice."""
    rec = await find(store, uid, voice_id)
    if rec is None:
        return None
    if rec.get("env") == "house":
        return house_voices.sample(voice_id)
    return await store.get_user_file(rec.get("owner_uid") or HOUSE, f"{voice_id}.wav")


# ---- tidy-up ------------------------------------------------------------------------------

async def tidy(store, gemini: Gemini, settings: Settings, now: float | None = None) -> dict:
    """Compare Google's list with the record, for this environment only:
    - a voice Google keeps that nobody recorded, made over a day ago: deleted (a preview never kept);
    - a recorded voice Google no longer has (expired after a year unused): marked missing, so its
      hosts speak with their stock stand-in.
    Returns what it did."""
    now = now or time.time()
    on_google = await gemini.saved_voices()
    owners = [HOUSE] + [u["uid"] for u in await store.list_users(limit=100_000) if u.get("uid")]
    recorded: dict[str, tuple[str, dict]] = {}
    for owner in owners:
        for rec in await store.list_items(owner, KIND):
            if rec.get("id"):
                recorded[rec["id"]] = (owner, rec)
    deleted, marked = [], []
    for v in on_google:
        env, made = _env_and_age(v["display_name"])
        if env != settings.voice_env or v["id"] in recorded:
            continue
        if made is not None and now - made > ORPHAN_GRACE_SECONDS:
            try:
                await gemini.delete_voice(v["id"])
                deleted.append(v["id"])
            except Exception as exc:  # noqa: BLE001
                log.warning("couldn't delete stray voice %s: %s", v["id"], exc)
    # voices nobody kept (a preview or an adjustment left waiting): gone after a day
    for voice_id, (owner, rec) in list(recorded.items()):
        if rec.get("kept") is False and rec.get("env") == settings.voice_env and now - (rec.get("created_at") or now) > ORPHAN_GRACE_SECONDS:
            try:
                await delete(store, gemini, owner, voice_id)
                deleted.append(voice_id)
                recorded.pop(voice_id)
            except VoiceError as exc:
                log.warning("couldn't delete unkept voice %s: %s", voice_id, exc)
    there = {v["id"] for v in on_google}
    for voice_id, (owner, rec) in recorded.items():
        if rec.get("env") == settings.voice_env and voice_id not in there and not rec.get("missing"):
            await store.put_item(owner, KIND, {**rec, "missing": True})
            marked.append(voice_id)
    if deleted or marked:
        log.info("voice tidy-up: deleted %d strays, marked %d missing", len(deleted), len(marked))
    return {"deleted": deleted, "missing": marked, "on_google": len(on_google)}

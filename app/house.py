"""Designed voices for the house personas (milestone 3 of docs/plans/custom-voices.md).

Each house persona (catalog.CAST) has a one-sentence description in DESIGNS. tools/design_voices.py
makes those voices once on the Google project, which local and production share, and records them
in app/house_voices.json (committed), with a preview in static/voices/house/<id>.mp3. Their display
names on Google start "house:", so neither environment's tidy-up ever deletes them (voices.tidy).

With HOUSE_VOICES on, wherever a house persona is cast (the templates and the cast the app shows, a
memo pod's template hosts, briefings, tools/make_pod.py) it speaks with its designed voice; its stock
voice stays as the stand-in for calls and for a voice Google no longer has. Off, nothing changes.

The house cast also has faces (upgrade 1 of docs/plans/demo-upgrades.md): tools/make_faces.py draws
each host once in one style and saves four frames (closed, half, open, blink) at
static/faces/house/<cast id>/, recorded in app/house_faces.json. A host whose frames exist gets
`face`, the URL prefix of those frames, wherever house hosts are listed (cast()) and on every Host
the show makes (models.Host fills it in by name). A persona without one keeps the voice shape.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import config

REGISTRY = Path(__file__).with_name("house_voices.json")
SAMPLES = Path(__file__).resolve().parent.parent / "static" / "voices" / "house"
FACES = Path(__file__).with_name("house_faces.json")
FACES_DIR = Path(__file__).resolve().parent.parent / "static" / "faces" / "house"
FACES_URL = "/static/faces/house"
FACE_FRAMES = ("closed", "half", "open", "blink")
FACE_STYLE = "dusk-flat-v1"

# Permanent traits only: age, timbre, energy, accent. Mood comes from each line's note on air.
# Every one says General American: the accent a show is written in (craft.ENGLISH), and a
# description that names it holds better against wording that pulls a voice British.
DESIGNS = {
    "neuroscientist": "A woman in her early forties, a neuroscientist: calm, clear and precise, a warm mid-range voice, unhurried, with a General American accent.",
    "coach": "A man in his late thirties, a former college athlete turned coach: a firm, resonant baritone with energy and grit, with a General American accent.",
    "hype-bestie": "A woman in her mid twenties: bright, bubbly and expressive, a lively higher voice that's quick to laugh, with a General American accent.",
    "voice-of-reason": "A woman in her early thirties: grounded and sharp, a smooth, confident mid-range voice with dry warmth, with a General American accent.",
    "historian": "A man in his early sixties, a history professor: a warm, unhurried baritone with a dry wit, with a General American accent.",
    "tech-explainer": "A man in his early thirties, a tech explainer: upbeat, quick and friendly, a bright tenor that sounds like he's smiling, with a General American accent.",
    "speaker": "A woman in her late forties, a motivational speaker: warm, rich and grounded, a full voice that can build with conviction, with a General American accent.",
    "money": "A woman in her forties, a money coach: friendly, clear and reassuring, an even mid-range voice, with a General American accent.",
    "pastor": "A man in his fifties, a pastor and teacher: gentle, warm and resonant, an easy baritone made for stories, with a General American accent.",
    "detective": "A woman in her late fifties, a retired investigator: low, measured and observant, a slightly husky voice, with a General American accent.",
    "chef": "A man in his forties, a chef: warm, generous and animated, a friendly mid-range voice full of appetite, with a General American accent.",
    "comedian": "A woman in her early thirties, a stand-up comic from Los Angeles: quick, bright and sardonic, with a General American accent.",
    "storyteller": "A man in his late seventies, a storyteller: deep, gravelly and slow, a kind voice that takes its time, with a General American accent.",
    "mia": "A woman in her early thirties: playful, breezy and quick, a light voice that loves a dramatic retelling, with a General American accent.",
    "jordan": "A man in his mid thirties: dry, easygoing and smooth, a relaxed baritone, with a General American accent.",
    "dre": "A man in his late twenties: laid-back, funny and warm, a relaxed mid-range voice with an easy laugh, with a General American accent.",
    "ivy": "A woman in her late twenties: curious, quick and warm, a bright, clear voice, with a General American accent.",
    "ravi": "A man in his mid forties, a scientist: patient, precise and kind, a calm mid-range voice, with a General American accent.",
}

_cache: tuple[float, list[dict]] = (-1.0, [])


def entries() -> list[dict]:
    """The house voices made so far: [{id, persona, name, gender, fallback, description}]."""
    global _cache
    try:
        mtime = REGISTRY.stat().st_mtime
    except FileNotFoundError:
        return []
    if mtime != _cache[0]:
        _cache = (mtime, json.loads(REGISTRY.read_text(encoding="utf-8")))
    return _cache[1]


def enabled() -> bool:
    return bool(config.settings.house_voices)


def by_id(voice_id: str) -> dict | None:
    return next((e for e in entries() if e["id"] == voice_id), None) if enabled() else None


def record(e: dict) -> dict:
    """A house voice in the shape voices.py keeps every voice in."""
    return {"id": e["id"], "kind": "house", "owner_uid": None, "label": e["name"], "persona": e["persona"],
            "gender": e["gender"], "fallback": e["fallback"], "description": e["description"], "env": "house",
            "kept": True, "missing": False}


def records() -> list[dict]:
    return [record(e) for e in entries()] if enabled() else []


def has_face(cast_id: str) -> bool:
    """Whether this house host's four frames are on disk (the only thing that gives a host a face)."""
    folder = FACES_DIR / cast_id
    return bool(cast_id) and all((folder / f"{f}.jpg").exists() for f in FACE_FRAMES)


_faces: tuple[float, dict[str, str]] = (-1.0, {})


def faces() -> dict[str, str]:
    """Host name -> face URL prefix, for every house host whose frames exist. The frames are
    checked again whenever the registry changes (tools/make_faces.py writes it as it goes)."""
    global _faces
    try:
        mtime = FACES.stat().st_mtime
    except FileNotFoundError:
        return {}
    if mtime != _faces[0]:
        made = json.loads(FACES.read_text(encoding="utf-8"))
        _faces = (mtime, {e["name"]: f"{FACES_URL}/{e['id']}" for e in made if has_face(e["id"])})
    return _faces[1]


def face_for(name: str) -> str:
    """The face of the house host called `name`, or "" (a persona of their own keeps the voice shape).
    Hosts are matched by name, as cast() matches their voices: templates use the cast's own names,
    and so does a persona copied from the cast."""
    return faces().get(name or "", "")


def cast(hosts: list[dict]) -> list[dict]:
    """Hosts with each house persona's face and (HOUSE_VOICES on) designed voice, its stock voice
    kept as the stand-in. A host is a house persona when its name is one (templates use the
    personas' own names)."""
    by_name = {e["name"]: e for e in entries()} if enabled() else {}
    out = []
    for h in hosts:
        e = by_name.get(h.get("name", ""))
        face = face_for(h.get("name", ""))
        h = {**h, "face": face} if face else h
        out.append({**h, "voice": e["id"], "fallback": h.get("voice") or e["fallback"], "gender": e["gender"]} if e else h)
    return out


def sample(voice_id: str) -> bytes | None:
    path = SAMPLES / f"{voice_id}.mp3"
    return path.read_bytes() if by_id(voice_id) and path.exists() else None

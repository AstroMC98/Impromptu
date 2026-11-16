"""Make the house personas' designed voices (app/house.py, milestone 3 of docs/plans/custom-voices.md).

Each persona in house.DESIGNS gets a voice made on the Google project from its description, a
preview saying the same line as the studio voices' samples (static/voices/house/<id>.mp3), and an
entry in app/house_voices.json. Both are committed: the voices live on the Google project, which
local and production share, so this runs once, from either. Display names start "house:", so
neither environment's tidy-up deletes them.

    python -m tools.design_voices                  # make the ones that are missing
    python -m tools.design_voices --only comedian,dre
    python -m tools.design_voices --redo historian # replace one (deletes the old voice on Google)

Safe to re-run: a voice that exists on Google with its preview is skipped.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import house  # noqa: E402
from app.audio import Mp3Writer  # noqa: E402
from app.catalog import PERSONA_PRESETS_BY_ID, VOICE_GENDER  # noqa: E402
from app.config import settings  # noqa: E402
from app.llm import Gemini  # noqa: E402
from app.models import Host, Line  # noqa: E402

LINE = "Hi there. This is how I sound when I'm hosting a show. Shall we get started?"   # as tools/build_voice_samples.py
KBPS = 64


def _save(entries: list[dict]) -> None:
    house.REGISTRY.write_text(json.dumps(sorted(entries, key=lambda e: e["persona"]), indent=2) + "\n", encoding="utf-8")


async def _sample(gemini: Gemini, voice_id: str, preset: dict) -> bytes:
    host = Host(name="Host", persona="", voice=voice_id, fallback=preset["voice"], gender=preset["gender"])
    mp3 = Mp3Writer(settings.sample_rate, KBPS)
    async for chunk in gemini.stream_speech([Line(speaker="Host", text=LINE)], [host]):
        mp3.feed(chunk)
    if voice_id in gemini.dead_voices:          # it spoke with the stock stand-in: not a sample of this voice
        raise RuntimeError("the designed voice didn't speak")
    data = mp3.finish()
    if len(data) < 4_000:
        raise RuntimeError(f"only {len(data)} bytes came back")
    return data


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", default="", help="persona ids, comma-separated")
    ap.add_argument("--redo", default="", help="persona ids to make again, comma-separated")
    args = ap.parse_args()
    only = {x for x in args.only.split(",") if x}
    redo = {x for x in args.redo.split(",") if x}
    unknown = (only | redo) - set(house.DESIGNS)
    if unknown:
        print(f"No house persona called {', '.join(sorted(unknown))}. There are: {', '.join(house.DESIGNS)}", file=sys.stderr)
        return 2

    gemini = Gemini(settings)
    entries = [dict(e) for e in house.entries()]
    on_google = {v["id"] for v in await gemini.saved_voices()}
    house.SAMPLES.mkdir(parents=True, exist_ok=True)
    gate = asyncio.Semaphore(3)
    made, skipped, failed = [], [], []

    async def one(pid: str) -> None:
        preset = PERSONA_PRESETS_BY_ID[pid]
        cur = next((e for e in entries if e["persona"] == pid), None)
        if cur and pid not in redo and cur["id"] in on_google and (house.SAMPLES / f"{cur['id']}.mp3").exists():
            skipped.append(pid)
            return
        async with gate:
            if cur and cur["id"] in on_google:
                await gemini.delete_voice(cur["id"])
                on_google.discard(cur["id"])
            if cur:
                (house.SAMPLES / f"{cur['id']}.mp3").unlink(missing_ok=True)
                entries.remove(cur)
            if len(on_google) >= settings.voice_slots:
                failed.append(f"{pid} (the project's {settings.voice_slots} voices are taken)")
                return
            spec = {"type": "prompted", "display_name": f"house:{int(time.time())}:{preset['name']}"[:60],
                    "gender": preset["gender"], "language_code": "en-US", "prompted": {"input": house.DESIGNS[pid]}}
            for attempt in (1, 2, 3):            # Google's safety check is unsteady: the same words can pass next time
                try:
                    voice_id, _ = await gemini.create_voice(spec)
                    break
                except Exception as exc:  # noqa: BLE001
                    if attempt == 3:
                        failed.append(f"{pid} ({str(exc)[:120]})")
                        return
                    await asyncio.sleep(3 * attempt)
            on_google.add(voice_id)
            try:
                data = await _sample(gemini, voice_id, preset)
            except Exception as exc:  # noqa: BLE001
                await gemini.delete_voice(voice_id)       # no half-made house voices
                failed.append(f"{pid} (its sample: {exc})")
                return
            (house.SAMPLES / f"{voice_id}.mp3").write_bytes(data)
            entries.append({"id": voice_id, "persona": pid, "name": preset["name"], "gender": preset["gender"],
                            "fallback": preset["voice"], "description": house.DESIGNS[pid]})
            _save(entries)                                # each one as it lands, so a stop loses nothing
            made.append(pid)
            print(f"{preset['name']}: {voice_id} ({len(data) // 1024} KB sample, stand-in {preset['voice']})", flush=True)

    todo = [p for p in house.DESIGNS if not only or p in only]
    assert all(VOICE_GENDER[PERSONA_PRESETS_BY_ID[p]["voice"]] == PERSONA_PRESETS_BY_ID[p]["gender"] for p in todo)
    await asyncio.gather(*(one(p) for p in todo))
    _save(entries)
    print(f"{len(made)} made, {len(skipped)} already there, {len(failed)} failed" + (": " + "; ".join(failed) if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

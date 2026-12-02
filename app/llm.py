"""Every call to Gemini goes through this module.

The rest of the app only sees plain Python objects (ShowPlan, SegmentDraft,
PCM bytes), so swapping a model or provider is a change here and nowhere else.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import AsyncIterator
from urllib.parse import urlsplit

from google import genai
from google.genai import types
from pydantic import ValidationError

from . import prompts
from .catalog import GENDERS, MUSIC_MOODS, TEMPLATES_BY_ID, VOICE_GENDER, VOICES, is_custom_voice, pick_voice
from .config import Settings
from .craft import steady_note
from .models import (
    INTERRUPT_KINDS, REACTION_KINDS, Beat, ContextItem, EditPlan, Finding, Host, Line, MemoBrief, Reaction, ResearchDossier,
    SegmentContext, SegmentDraft, ShowPlan, ShowRequest, WebSource,
)

log = logging.getLogger("podcasts.llm")

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")
# Gemini's implicit cache only serves prompts at least this long (Gemini 3.x Flash).
CACHE_MIN_TOKENS = 4_096
# An explicit cache has to hold at least 1,024 tokens. Under this many characters a prompt
# can't reach that, so making one isn't tried.
SCRIPT_CACHE_MIN_CHARS = 3_000
SCRIPT_CACHES_KEPT = 64          # across all shows; the oldest is deleted past this


def _log_cache(label: str, interaction) -> None:
    """How much of a long prompt came from the implicit cache (prompts.source_block)."""
    usage = getattr(interaction, "usage", None)
    total = getattr(usage, "total_input_tokens", None) or 0
    cached = getattr(usage, "total_cached_tokens", None) or 0
    if total >= CACHE_MIN_TOKENS:
        log.info("%s: %d of %d input tokens from the cache", label, cached, total)


RELEVANCE = ("on_topic", "tangent", "unrelated")   # how a photo handed in relates to the show


@dataclass
class ImageNote:
    """What the hosts are told about a photo: the description they talk from, how it
    relates to the show, and one line on how it could come up."""
    description: str
    relevance: str = "on_topic"
    fit: str = ""

    def __str__(self) -> str:    # callers that only want the prose
        return self.description


@dataclass
class _ScriptCache:
    """An explicit cache of one writer system prompt (see Gemini._script_cache)."""
    source: str                                  # hash of the show's source, to release by
    name: str = ""                               # the cache's id, once it's made
    expires: float = 0.0                         # monotonic
    task: asyncio.Task | None = None             # still being made
    failed: bool = False                         # couldn't be made: don't try again


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class ModelOutputError(RuntimeError):
    """The model answered, but not with something usable."""


def _parse_json(text: str | None) -> dict:
    if not text:
        raise ModelOutputError("empty response")
    try:
        return json.loads(_FENCE.sub("", text.strip()))
    except json.JSONDecodeError as exc:
        raise ModelOutputError(f"invalid JSON: {exc}") from exc


class Gemini:
    # Searching and answering in JSON in one call is a preview feature. If the model
    # refuses it, research_memo() searches, then writes the JSON in a second call.
    _search_with_json = True

    def __init__(self, settings: Settings):
        self.last_cache: tuple[int, int] = (0, 0)   # the last segment call: (cached, total) input tokens
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not set. Add it to .env and restart the server.")
        http_options = {"base_url": settings.gemini_base_url} if settings.gemini_base_url else None
        self.client = genai.Client(api_key=settings.gemini_api_key, http_options=http_options)
        self.settings = settings
        self._script_caches: dict[str, _ScriptCache] = {}     # hash of a writer system prompt -> its cache
        self._cache_deletes: set[asyncio.Task] = set()
        self._voices_client: genai.Client | None = None       # the voices API is v1beta only
        self.dead_voices: set[str] = set()                     # custom voices Google says are gone
        if settings.gemini_base_url and settings.gemini_base_url.startswith("http://"):
            # The SDK opens Live sessions over wss:// only; the local stub speaks ws://.
            api = self.client._api_client
            ws_url = "ws://" + settings.gemini_base_url.removeprefix("http://").rstrip("/")
            api._websocket_base_url = lambda: ws_url
            api._websocket_ssl_ctx = {}

    # ---- text ---------------------------------------------------------------

    async def _create(self, *, system: str, user: str | list, schema: dict | None = None,
                      tools: list | None = None, model: str | None = None, thinking: str | None = None):
        """One call to a text model. Returns the whole interaction, for callers that
        read its steps (what a grounded answer searched for and cites)."""
        extra: dict = {}
        if schema is not None:
            extra["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
        if tools:
            extra["tools"] = tools
        return await self.client.aio.interactions.create(
            model=model or self.settings.script_model,
            system_instruction=system,
            input=user,
            generation_config={"thinking_level": thinking or self.settings.script_thinking_level},
            **extra,
        )

    async def _json_call(self, *, system: str, user: str | list, schema: dict, tools: list | None = None,
                         model: str | None = None, thinking: str | None = None, label: str = "") -> dict:
        interaction = await self._create(system=system, user=user, schema=schema, tools=tools, model=model,
                                         thinking=thinking)
        if label:
            _log_cache(label, interaction)
        return _parse_json(interaction.output_text)

    # ---- the writers' prompt cache -------------------------------------------------
    # Every segment call sends the same long system prompt: the source, the rules, the
    # hosts, the plan. Gemini's implicit cache was meant to serve that prefix, but measured
    # (gemini-3.8-flash, November 2026) it serves none of it to independent calls. So the
    # prompt is put in an explicit cache, which the Interactions API can't use: a segment
    # written from the cache goes through generateContent instead. The prompt and the
    # schema are the same either way, and anything that goes wrong with the cache falls
    # back to the uncached call, so a show never waits on it or fails over it.

    def _script_cache(self, system: str, source: str) -> str | None:
        """The name of the cache holding this system prompt, or None while there isn't
        one. Making it takes a couple of seconds, so that happens in the background and
        the calls in the meantime go uncached."""
        s = self.settings
        if not s.script_cache or s.gemini_base_url or len(system) < SCRIPT_CACHE_MIN_CHARS:
            return None                       # off, a stub server (no cache service), or too short
        key = _digest(system)
        entry = self._script_caches.get(key)
        now = time.monotonic()
        if entry is not None and entry.name and entry.expires - now < 60:
            del self._script_caches[key]      # about to lapse: make a fresh one
            entry = None
        if entry is None:
            entry = self._script_caches[key] = _ScriptCache(source=_digest(source))
            entry.task = asyncio.create_task(self._make_script_cache(key, entry, system))
            self._trim_script_caches()
        return entry.name or None

    async def _make_script_cache(self, key: str, entry: _ScriptCache, system: str) -> None:
        ttl = self.settings.script_cache_ttl_seconds
        try:
            made = await self.client.aio.caches.create(
                model=self.settings.script_model,
                config=types.CreateCachedContentConfig(system_instruction=system, ttl=f"{ttl}s"))
        except Exception as exc:  # too small, unsupported by the model, a network error...
            entry.failed = True
            log.info("no prompt cache for this show (%s); writing uncached", str(exc)[:200])
            return
        finally:
            entry.task = None
        entry.name, entry.expires = made.name or "", time.monotonic() + ttl
        if self._script_caches.get(key) is not entry:      # released or trimmed while it was being made
            await self._delete_script_cache(entry)

    async def _delete_script_cache(self, entry: _ScriptCache) -> None:
        name, entry.name = entry.name, ""
        if not name:
            return
        try:
            await self.client.aio.caches.delete(name=name)
        except Exception as exc:  # it lapses on its own at the end of its TTL
            log.info("couldn't delete prompt cache %s: %s", name, str(exc)[:200])

    def _trim_script_caches(self) -> None:
        while len(self._script_caches) > SCRIPT_CACHES_KEPT:
            oldest = next(iter(self._script_caches))
            self._release(self._script_caches.pop(oldest))

    def _release(self, entry: _ScriptCache) -> None:
        if entry.name:
            task = asyncio.create_task(self._delete_script_cache(entry))
            self._cache_deletes.add(task)                 # held, so it isn't collected before it runs
            task.add_done_callback(self._cache_deletes.discard)
        # still being made: _make_script_cache deletes it once it sees it has been dropped

    def release_script_caches(self, source: str) -> None:
        """A show is over: drop the caches made for its source (every version of its
        system prompt: added context and restyles each made one)."""
        mark = _digest(source)
        keys = [k for k, e in self._script_caches.items() if e.source == mark]
        for key in keys:
            self._release(self._script_caches.pop(key))
        if keys:
            log.info("released %d prompt cache%s", len(keys), "" if len(keys) == 1 else "s")

    async def finish_cache_deletes(self) -> None:
        """Wait for released caches to be deleted. For a script about to exit; the server's
        loop keeps running, so there the deletes finish on their own."""
        if self._cache_deletes:
            await asyncio.gather(*list(self._cache_deletes), return_exceptions=True)

    async def _segment_call(self, *, system: str, user: str, schema: dict, thinking: str | None, source: str) -> dict:
        name = self._script_cache(system, source)
        if name:
            try:
                response = await self.client.aio.models.generate_content(
                    model=self.settings.script_model,
                    contents=user,
                    config=types.GenerateContentConfig(
                        cached_content=name,
                        response_mime_type="application/json",
                        response_json_schema=schema,
                        thinking_config=types.ThinkingConfig(
                            thinking_level=thinking or self.settings.script_thinking_level),
                    ),
                )
            except Exception as exc:
                # Write this segment uncached. A cache that has lapsed or been deleted is made
                # again on the next call; any other refusal stops caching this prompt, so a
                # model that won't take it doesn't cost a new cache every segment.
                log.warning("prompt cache %s unusable (%s); writing uncached", name, str(exc)[:200])
                entry = self._script_caches.get(_digest(system))
                if entry is not None and entry.name == name:
                    if "not found" in str(exc).lower():
                        del self._script_caches[_digest(system)]
                    else:
                        entry.name, entry.failed = "", True
            else:
                usage = response.usage_metadata
                cached = getattr(usage, "cached_content_token_count", None) or 0
                total = getattr(usage, "prompt_token_count", None) or 0
                self.last_cache = (cached, total)
                log.info("segment: %d of %d input tokens from the cache", cached, total)
                return _parse_json(response.text)
        return await self._json_call(system=system, user=user, schema=schema, thinking=thinking, label="segment")

    async def plan_show(self, req: ShowRequest, source: str) -> ShowPlan:
        opener = bool(prompts.opener_rule(req))      # the creator's own first line (ShowRequest.creator)
        data = await self._json_call(
            system=prompts.planner_system(req, source, self.settings.research_max_beats),
            user=prompts.planner_input(req),
            schema=prompts.plan_schema(len(req.hosts), research=req.research, opener=opener),
            label="plan",
        )
        said = str(data.pop("opener", "") or "").strip() if isinstance(data, dict) else ""
        try:
            plan = ShowPlan.model_validate(data)
        except ValidationError as exc:
            raise ModelOutputError(f"plan did not match the schema: {exc}") from exc
        planned_names = [h.name for h in plan.hosts]
        plan.hosts = _reconcile_hosts(req, plan.hosts)
        plan.cold_open = _cast_cold_open(plan.cold_open, planned_names, plan.hosts)
        plan.reactions = _cast_reactions(plan.reactions, planned_names, plan.hosts)
        if opener and said and req.creator:
            plan.opener = Line(speaker=creator_speaker(req.creator.name, plan.hosts), text=" ".join(said.split())[:400])
        normalize_minutes(plan, req.minutes)
        return plan

    async def write_segment(
        self,
        ctx: SegmentContext,
        req: ShowRequest,
        plan: ShowPlan,
        source: str,
        style: str,
        context: list[ContextItem],
        thinking: str | None = None,
    ) -> SegmentDraft:
        names = [h.name for h in plan.hosts]
        system = prompts.writer_system(req, plan, source, style, context)
        user = prompts.writer_input(ctx, plan, req.stance, req.cite)
        # two hosts trade turns of a few words, and each is a line: room for those
        schema = prompts.segment_schema(names, max_lines=ctx.lines_wanted + (8 if len(names) > 1 else 3),
                                        research=ctx.research_on, final=ctx.must_end and not ctx.fast_close)

        last_error: Exception | None = None
        for attempt in range(2):
            try:
                draft = SegmentDraft.model_validate(
                    await self._segment_call(system=system, user=user, schema=schema, thinking=thinking, source=source)
                )
            except (ModelOutputError, ValidationError) as exc:
                last_error = exc
                log.warning("segment attempt %d unusable: %s", attempt + 1, exc)
                continue
            draft.lines = [
                # steady_note: a note that would bend the host's voice out of character is dropped
                Line(speaker=ln.speaker, text=ln.text.strip(), style=steady_note(ln.style.strip()[:60]))
                for ln in draft.lines
                if ln.speaker in names and ln.text.strip()
            ]
            if draft.lines:
                return draft
            last_error = ModelOutputError("segment had no usable lines")
        raise ModelOutputError(f"could not write a segment: {last_error}")

    # ---- interruptions -------------------------------------------------------

    async def replan(self, req: ShowRequest, plan: ShowPlan, source: str, style: str, transcript: list[Line],
                     minutes_left: float, steer: str, beat_index: int) -> list[Beat]:
        """New beats for the rest of the episode, going where the producer steered it."""
        data = await self._json_call(
            system=prompts.replan_system(req, plan, source, style, steer, minutes_left, beat_index),
            user=prompts.replan_input(transcript),
            schema=prompts.replan_schema(),
            label="re-plan",
        )
        try:
            beats = [Beat.model_validate(b) for b in data.get("beats", [])]
        except ValidationError as exc:
            raise ModelOutputError(f"re-plan did not match the schema: {exc}") from exc
        beats = [b for b in beats if b.title.strip()]
        if not beats:
            raise ModelOutputError("the re-plan had no beats")
        return beats

    async def brief_notes(self, notes: str) -> str:
        """What a live co-host keeps in mind from notes too long to give it whole (notes.py)."""
        interaction = await self._create(system=prompts.NOTES_BRIEF_SYSTEM.format(words=self.settings.cohost_brief_words),
                                         user=prompts.notes_brief_input(notes), thinking="low")
        brief = (interaction.output_text or "").strip()
        if not brief:
            raise ModelOutputError("the brief came back empty")
        return brief[: self.settings.cohost_source_chars]

    async def transcribe(self, data: bytes, mime: str) -> str:
        """The producer's spoken question as text."""
        interaction = await self.client.aio.interactions.create(
            model=self.settings.script_model,
            system_instruction=prompts.TRANSCRIBE_SYSTEM,
            input=[
                {"type": "text", "text": "Transcribe this."},
                {"type": "audio", "data": base64.b64encode(data).decode("ascii"), "mime_type": mime},
            ],
            generation_config={"thinking_level": "low"},
        )
        return (interaction.output_text or "").strip()[:1000]

    async def search_news(self, query: str, days: int, language: str = "English") -> tuple[list[dict], str]:
        """Recent stories for a briefing's search string, with Grounding with Google Search.
        Returns (items, the Search Suggestions HTML Google asks apps to show next to
        grounded results). Items: title, source, url, published, summary."""
        interaction = await self.client.aio.interactions.create(
            model=self.settings.script_model,
            system_instruction=prompts.NEWS_SEARCH_SYSTEM,
            input=prompts.news_search_input(query, days, language),
            tools=[{"type": "google_search"}],
            response_format={"type": "text", "mime_type": "application/json", "schema": prompts.news_schema()},
            generation_config={"thinking_level": "low"},
        )
        suggestions = ""
        for step in getattr(interaction, "steps", None) or []:
            if getattr(step, "type", "") == "google_search_result":
                for result in getattr(step, "result", None) or []:
                    suggestions = suggestions or (getattr(result, "search_suggestions", "") or "")
        items = []
        for item in _parse_json(interaction.output_text).get("items", [])[:5]:
            title, source = str(item.get("title", "")).strip(), str(item.get("source", "")).strip()
            if title and source:
                items.append({"title": title[:200], "source": source[:80], "url": str(item.get("url") or "")[:2000],
                              "published": str(item.get("published") or "")[:40],
                              "summary": str(item.get("summary") or "")[:700]})
        return items, suggestions
    # ---- research -----------------------------------------------------------

    async def research(self, question: str, *, show: str, asked_by: str = "", language: str = "English"
                       ) -> "Lookup":
        """A web lookup grounded with Google Search: a short brief for the hosts, the
        pages it rests on, and Google's Search Suggestions (shown with the result)."""
        interaction = await self.client.aio.interactions.create(
            model=self.settings.script_model,
            system_instruction=prompts.RESEARCH_SYSTEM.format(language=language),
            input=prompts.research_input(question, show=show, asked_by=asked_by),
            tools=GOOGLE_SEARCH,
            generation_config={"thinking_level": self.settings.script_thinking_level},
        )
        text = (interaction.output_text or "").strip()
        if not text:
            raise ModelOutputError("the lookup came back empty")
        dump = interaction.model_dump(mode="json")
        queries, sources, suggestions = grounding(dump)
        cited = [c for c in citations(dump, text) if c["start"] < 2000]
        return Lookup(text=text[:2000], sources=sources[:8], queries=queries[:6], suggestions=suggestions,
                      citations=cited)

    # ---- images -------------------------------------------------------------

    async def describe_image(self, data: bytes, mime: str, name: str, *, topic: str = "",
                             chapter: str = "") -> ImageNote:
        """Turn a photo into prose the hosts can talk about, and say how it relates to the
        show (on_topic / tangent / unrelated). Only the text is kept."""
        result = await self._json_call(
            system=prompts.IMAGE_SYSTEM,
            user=[
                {"type": "text", "text": prompts.image_input(name, topic=topic, chapter=chapter)},
                {"type": "image", "data": base64.b64encode(data).decode("ascii"), "mime_type": mime},
            ],
            schema=prompts.IMAGE_SCHEMA,
        )
        text = str(result.get("description") or "").strip()
        if not text:
            raise ModelOutputError("the photo description came back empty")
        relevance = str(result.get("relevance") or "").strip().lower()
        if relevance not in RELEVANCE:
            relevance = "on_topic"
        return ImageNote(description=text[:4000], relevance=relevance, fit=str(result.get("fit") or "").strip()[:300])

    async def generate_image(self, prompt: str, image: bytes | None = None, mime: str = "image/jpeg") -> bytes:
        """One square picture from the image model: drawn from `prompt`, or `image` edited by it
        (faces.py). The bytes come back as the model made them, usually a 1K PNG."""
        contents: list = [types.Part.from_bytes(data=image, mime_type=mime), prompt] if image else [prompt]
        config = types.GenerateContentConfig(response_modalities=["IMAGE"],
                                             image_config=types.ImageConfig(aspect_ratio="1:1"))
        response = await self.client.aio.models.generate_content(model=self.settings.face_model, contents=contents,
                                                                 config=config)
        for cand in response.candidates or []:
            for part in (cand.content.parts if cand.content else []) or []:
                if part.inline_data and part.inline_data.data:
                    return part.inline_data.data
        reason = getattr(response.candidates[0], "finish_reason", "") if response.candidates else "no candidates"
        raise ModelOutputError(f"no image came back ({reason})")

    # ---- voice memos ----------------------------------------------------------

    async def analyze_memo(self, audio: bytes, mime: str, *, creator: str, seconds: float | None = None) -> MemoBrief:
        """Listen to a voice memo (sent as recorded: Gemini takes WebM, Ogg, M4A and
        the rest) and write the brief for its episode."""
        data = await asyncio.to_thread(lambda: base64.b64encode(audio).decode("ascii"))  # up to ~19 MB
        max_queries = self.settings.max_research_queries
        result = await self._json_call(
            system=prompts.memo_system(max_queries),
            user=[{"type": "text", "text": prompts.memo_input(creator, seconds)},
                  {"type": "audio", "data": data, "mime_type": mime}],
            schema=prompts.memo_schema(max_queries),
            model=self.settings.memo_model or None,
        )
        try:
            brief = MemoBrief.model_validate(result)
        except ValidationError as exc:
            raise ModelOutputError(f"the memo brief did not match the schema: {exc}") from exc
        return _tidy_brief(brief, max_queries)

    async def research_memo(self, brief: MemoBrief, *, max_queries: int) -> ResearchDossier:
        """Live research on the memo, grounded with Google Search. Raises when the
        search fails; the memo's episode then goes ahead without it."""
        user = prompts.memo_research_input(brief)
        started = time.time()
        if self._search_with_json:
            try:
                interaction = await self._create(system=prompts.memo_research_system(max_queries), user=user,
                                                 schema=prompts.memo_research_schema(), tools=GOOGLE_SEARCH)
                return _dossier(_parse_json(interaction.output_text), interaction, started)
            except Exception as exc:
                if getattr(exc, "status_code", None) != 400:
                    raise
                log.warning("search with a JSON answer was refused (%s); searching, then writing JSON", exc)
                self._search_with_json = False
        interaction = await self._create(system=prompts.memo_research_system(max_queries, notes=True), user=user,
                                         tools=GOOGLE_SEARCH)
        notes = (interaction.output_text or "").strip()
        if not notes:
            raise ModelOutputError("the research came back empty")
        data = await self._json_call(system=prompts.MEMO_RESEARCH_CONDENSE, user=notes,
                                     schema=prompts.memo_research_schema())
        return _dossier(data, interaction, started)

    async def generate_music(self, prompt: str) -> tuple[bytes, str]:
        """A theme from Lyria (settings.music_model): its audio, and the audio's type."""
        interaction = await self.client.aio.interactions.create(model=self.settings.music_model, input=prompt)
        audio = interaction.output_audio
        if audio is None or not audio.data:
            raise ModelOutputError("no music came back")
        return await asyncio.to_thread(base64.b64decode, audio.data), audio.mime_type or "audio/mpeg"

    # ---- speech -------------------------------------------------------------

    async def stream_speech(self, lines: list[Line], hosts: list[Host]) -> AsyncIterator[bytes]:
        """Yield raw 24 kHz mono s16le PCM chunks as Gemini synthesizes them.

        With only stock voices, one request for all the lines, as always. With a custom voice
        (voices.py), each host's run of lines is its own request: the two-speaker setup takes
        stock voices only. A custom voice Google refuses before any audio came (expired,
        deleted) is swapped for the host's stock fallback, and remembered, so the line is
        still spoken and the rest of the pod doesn't wait on it again."""
        if not any(is_custom_voice(h.voice) for h in hosts):
            async for chunk in self._speech(lines, hosts, self.client):
                yield chunk
            return
        by_name = {h.name: h for h in hosts}
        for speaker, run in _runs(lines):
            host = by_name.get(speaker) or hosts[0]
            stand_in = host.fallback if host.fallback in VOICES else pick_voice(host.gender or "female")
            voice = stand_in if host.voice in self.dead_voices else host.voice
            started = False
            try:
                async for chunk in self._speech(run, [host.model_copy(update={"voice": voice})], self._voices):
                    started = True
                    yield chunk
            except Exception as exc:  # noqa: BLE001
                if started or not is_custom_voice(voice):
                    raise
                if _voice_gone(exc):
                    self.dead_voices.add(voice)
                log.warning("custom voice %s didn't speak (%s); %s speaks with %s", voice, str(exc)[:160], host.name, stand_in)
                async for chunk in self._speech(run, [host.model_copy(update={"voice": stand_in})], self.client):
                    yield chunk

    async def _speech(self, lines: list[Line], hosts: list[Host], client: genai.Client) -> AsyncIterator[bytes]:
        multi = len(hosts) > 1
        content = []
        for ln in lines:
            annotation: dict = {"type": "speech_metadata"}
            if multi:
                annotation["speaker"] = ln.speaker
            if ln.style:
                annotation["style"] = ln.style
            item: dict = {"type": "text", "text": ln.text}
            if len(annotation) > 1:
                item["annotations"] = [annotation]
            content.append(item)

        if multi:
            speech_config: dict | list = {
                "speakers": [{"speaker": h.name, "voice": h.voice} for h in hosts]
            }
        else:
            speech_config = [{"voice": hosts[0].voice}]

        stream = await client.aio.interactions.create(
            model=self.settings.tts_model,
            input=[{"type": "user_input", "content": content}],
            response_format={
                "type": "audio",
                "mime_type": "audio/l16",
                "sample_rate": self.settings.sample_rate,
            },
            generation_config={"speech_config": speech_config},
            stream=True,
        )
        try:
            async for event in stream:
                kind = getattr(event, "event_type", None)
                if kind == "step.delta":
                    delta = event.delta
                    if getattr(delta, "type", None) == "audio" and getattr(delta, "data", None):
                        yield base64.b64decode(delta.data)
                elif kind == "error":
                    detail = getattr(getattr(event, "error", None), "message", None) or "unknown"
                    raise ModelOutputError(f"speech stream error: {detail}")
        finally:
            await stream.close()

    # ---- custom voices (voices.py keeps the record of them) -----------------

    @property
    def _voices(self) -> genai.Client:
        if self._voices_client is None:
            opts: dict = {"api_version": "v1beta"}
            if self.settings.gemini_base_url:
                opts["base_url"] = self.settings.gemini_base_url
            self._voices_client = genai.Client(api_key=self.settings.gemini_api_key, http_options=opts)
        return self._voices_client

    async def create_voice(self, voice: dict) -> tuple[str, bytes]:
        """Make a voice and keep it on the project (store=True). `voice` is the API's voice
        object: {"type": "prompted", "display_name", "gender", "language_code",
        "prompted": {"input"[, "base_voice"]}} to design or adjust one, or {"type":
        "replicated", "replicated": {"source_audio", "consent_audio"}} for someone's own.
        Returns its voice_... id and its preview (WAV; empty for someone's own)."""
        made = await self._voices.aio.voices.create(store=True, voice={"model": self.settings.tts_model, **voice})
        sample = getattr(made, "sample_audio", None)
        return made.id, (base64.b64decode(sample.data) if sample is not None and sample.data else b"")

    async def delete_voice(self, voice_id: str) -> None:
        await self._voices.aio.voices.delete(id=voice_id)

    async def saved_voices(self) -> list[dict]:
        """Every voice kept on the project, from every environment: [{id, display_name, type}]."""
        out, token = [], None
        for _ in range(50):
            kw: dict = {"type_": ["prompted", "replicated"]}
            if token:
                kw["page_token"] = token
            page = await self._voices.aio.voices.list(**kw)
            out += [{"id": v.id, "display_name": v.display_name or "", "type": v.type} for v in page.voices or []]
            token = page.next_page_token
            if not token:
                break
        return out

    # ---- live co-hosting ----------------------------------------------------

    @asynccontextmanager
    async def cohost_link(self, *, system: str, voice: str, handle: str | None = None, lookup: bool = False,
                          languages: list[str] | None = None, vocabulary: list[str] | None = None,
                          ) -> AsyncIterator["CohostLink"]:
        """A Gemini Live session: it hears the user and answers in speech. `handle`
        resumes an earlier session (see ResumeHandle) with its whole conversation.
        lookup: the co-host gets the check_notes tool (its calls arrive as ToolCall).
        languages (BCP-47) and vocabulary (names, terms) steer how the user is heard:
        without a language the transcriber guesses one, which an accent can throw."""
        s = self.settings
        start = {"high": types.StartSensitivity.START_SENSITIVITY_HIGH,
                 "low": types.StartSensitivity.START_SENSITIVITY_LOW}.get(s.cohost_start_sensitivity.strip().lower())
        config = types.LiveConnectConfig(
            tools=[types.Tool(function_declarations=[CHECK_NOTES])] if lookup else None,
            response_modalities=[types.Modality.AUDIO],
            speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))),
            system_instruction=system,
            input_audio_transcription=types.AudioTranscriptionConfig(
                language_codes=languages or None, custom_vocabulary=vocabulary or None),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            realtime_input_config=types.RealtimeInputConfig(
                turn_coverage=types.TurnCoverage.TURN_INCLUDES_ALL_INPUT if s.cohost_hear_all_input else None,
                automatic_activity_detection=types.AutomaticActivityDetection(
                    silence_duration_ms=s.cohost_silence_ms, start_of_speech_sensitivity=start)),
            # Connections are recycled every few minutes (GoAway); a handle carries
            # the conversation over. Compression lifts the audio session's length cap.
            session_resumption=types.SessionResumptionConfig(handle=handle),
            context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        )
        async with self.client.aio.live.connect(model=self.settings.cohost_model, config=config) as session:
            yield CohostLink(session)

    async def find_memories(self, turns: list[dict], you: str, host: str, known: list[str], limit: int) -> list[dict]:
        """What a co-host should remember about you from a call: [{text, scope}] (memory.py)."""
        data = await self._json_call(
            system=prompts.MEMORY_SYSTEM.format(user=you, host=host, limit=limit),
            user=prompts.memory_input(turns, known),
            schema=prompts.memory_schema(),
        )
        found = data.get("memories")
        return [m for m in found if isinstance(m, dict) and m.get("text")] if isinstance(found, list) else []

    async def find_sentiments(self, notes: list[dict], threshold: int) -> list[dict]:
        """What several different listeners said in their notes: [{text, notes}] (feedback.py)."""
        data = await self._json_call(
            system=prompts.SENTIMENT_SYSTEM.format(threshold=threshold),
            user=prompts.sentiment_input(notes),
            schema=prompts.sentiment_schema(),
        )
        found = data.get("sentiments")
        return [s for s in found if isinstance(s, dict) and s.get("text")] if isinstance(found, list) else []

    async def edit_cohost(self, turns: list[dict], you: str, host: str, minutes: float) -> EditPlan:
        """Title, show notes, chapters and what to cut, for a recorded co-host call."""
        data = await self._json_call(
            system=prompts.editor_system(you, host, minutes),
            user=prompts.editor_input(turns),
            schema=prompts.editor_schema(),
        )
        try:
            return EditPlan.model_validate(data)
        except ValidationError as exc:
            raise ModelOutputError(f"edit notes did not match the schema: {exc}") from exc


# ---- what a Live session sends back, as plain objects --------------------------------

@dataclass
class AudioOut:
    data: bytes          # 24 kHz mono s16le


@dataclass
class InputText:
    text: str            # the user's words, transcribed as they speak


@dataclass
class OutputText:
    text: str            # the co-host's words


@dataclass
class Interrupted:
    """The user started talking over the co-host; its turn stops here."""


@dataclass
class TurnDone:
    """The co-host finished its turn (all of its audio has been sent)."""


@dataclass
class GoAway:
    seconds: float | None    # this connection closes soon; reconnect with the handle


@dataclass
class ResumeHandle:
    handle: str


@dataclass
class ToolCall:
    """The co-host called a tool; it says nothing more until it gets the answer."""
    id: str
    name: str
    args: dict


LiveEvent = AudioOut | InputText | OutputText | Interrupted | TurnDone | GoAway | ResumeHandle | ToolCall
MIC_MIME = "audio/pcm;rate=16000"

CHECK_NOTES = types.FunctionDeclaration(
    # The co-host waits for the passages before it speaks. Some Live models call tools
    # without waiting unless told; then the answer could land after it had moved on.
    behavior=types.Behavior.BLOCKING,
    name="check_notes",
    description=("Search the notes you were given for exact details: names, numbers, dates, quotes, or what "
                 "they say about something. Returns the passages that match best."),
    parameters=types.Schema(
        type=types.Type.OBJECT,
        properties={"query": types.Schema(type=types.Type.STRING, description="What to look for, in a few words.")},
        required=["query"],
    ),
)


class CohostLink:
    def __init__(self, session) -> None:
        self._session = session

    async def send_audio(self, pcm: bytes) -> None:
        await self._session.send_realtime_input(audio=types.Blob(data=pcm, mime_type=MIC_MIME))

    async def send_text(self, text: str) -> None:
        await self._session.send_realtime_input(text=text)

    async def pause(self) -> None:
        """The mic went away (the phone dropped off): don't wait for more of it."""
        await self._session.send_realtime_input(audio_stream_end=True)

    async def answer_tool(self, call: ToolCall, response: dict) -> None:
        await self._session.send_tool_response(function_responses=[
            types.FunctionResponse(id=call.id or None, name=call.name, response=response)])

    async def events(self) -> AsyncIterator[LiveEvent]:
        """Until the connection closes. The SDK's receive() stops after each turn."""
        while True:
            got = False
            async for message in self._session.receive():
                got = True
                for event in _live_events(message):
                    yield event
            if not got:
                return


def _live_events(message: types.LiveServerMessage) -> list[LiveEvent]:
    out: list[LiveEvent] = []
    content = message.server_content
    if content:
        for part in (content.model_turn.parts or []) if content.model_turn else []:
            if part.inline_data and part.inline_data.data:
                out.append(AudioOut(part.inline_data.data))
        if content.input_transcription and content.input_transcription.text:
            out.append(InputText(content.input_transcription.text))
        if content.output_transcription and content.output_transcription.text:
            out.append(OutputText(content.output_transcription.text))
        if content.interrupted:
            out.append(Interrupted())
        if content.turn_complete:
            out.append(TurnDone())
    if message.tool_call:
        for fc in message.tool_call.function_calls or []:
            out.append(ToolCall(fc.id or "", fc.name or "", dict(fc.args or {})))
    if message.go_away:
        match = re.match(r"([\d.]+)s", str(message.go_away.time_left or ""))
        out.append(GoAway(float(match.group(1)) if match else None))
    update = message.session_resumption_update
    if update and update.resumable and update.new_handle:
        out.append(ResumeHandle(update.new_handle))
    return out


# ---- research: what a grounded answer searched for and cites ---------------------------

GOOGLE_SEARCH = [{"type": "google_search"}]
# Grounded answers can cite redirect links on this host; the site is then in the title.
GROUNDING_REDIRECT_HOST = "vertexaisearch.cloud.google.com"


@dataclass
class Lookup:
    text: str
    sources: list[dict]        # {title, url, domain}
    queries: list[str]
    suggestions: list[str]     # Google's Search Suggestions (HTML), at most 5
    # Which part of `text` each page backs: {url, start, end} (character offsets). The
    # figure check looks for a sentence's numbers on the pages cited for that sentence.
    citations: list[dict] = field(default_factory=list)


def citations(interaction: dict, text: str) -> list[dict]:
    """Where in `text` (the answer, stripped) each cited page is credited, from the url_citation
    annotations. Their offsets are bytes into each text item of the answer; they come back as
    character offsets into `text`. [] when the answer's items don't add up to `text`."""
    items = [item for step in interaction.get("steps") or [] if step.get("type") == "model_output"
             for item in step.get("content") or [] if item.get("type") == "text"]
    whole = "".join(item.get("text") or "" for item in items)
    lead = len(whole) - len(whole.lstrip())
    if not items or whole.strip() != text:
        return []
    out, base = [], 0
    for item in items:
        raw = (item.get("text") or "").encode()
        for note in item.get("annotations") or []:
            start, end, url = note.get("start_index"), note.get("end_index"), note.get("url") or ""
            if note.get("type") != "url_citation" or not url or start is None or end is None or not 0 <= start < end:
                continue
            a = base + len(raw[:start].decode(errors="ignore")) - lead
            b = base + len(raw[:end].decode(errors="ignore")) - lead
            if b > 0:
                out.append({"url": url, "start": max(a, 0), "end": b})
        base += len(raw.decode(errors="ignore"))
    return out


def grounding(interaction: dict) -> tuple[list[str], list[dict], list[str]]:
    """From a grounded interaction (as JSON): what was searched, the web pages the
    answer cites, and Google's Search Suggestions (at most 5, as the terms allow)."""
    queries: list[str] = []
    sources: dict[str, dict] = {}
    suggestions: list[str] = []
    for step in interaction.get("steps") or []:
        kind = step.get("type")
        if kind == "google_search_call":
            queries += (step.get("arguments") or {}).get("queries") or []
        elif kind == "google_search_result":
            suggestions += [r["search_suggestions"] for r in step.get("result") or [] if r.get("search_suggestions")]
        elif kind == "model_output":
            for item in step.get("content") or []:
                for note in item.get("annotations") or []:
                    url = note.get("url") or ""
                    if note.get("type") == "url_citation" and url not in sources and _web_page(url):
                        sources[url] = _web_source(url, note.get("title") or "")
    return list(dict.fromkeys(q.strip() for q in queries if q.strip())), list(sources.values()), suggestions[:5]


def _web_page(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme in {"http", "https"} and bool(parts.hostname)


def _web_source(url: str, title: str) -> dict:
    title = title.strip()
    domain = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    if domain.endswith(GROUNDING_REDIRECT_HOST) and "." in title and " " not in title:
        domain = title.lower().removeprefix("www.")
    return {"title": (title or domain)[:200], "url": url, "domain": domain}


def _runs(lines: list[Line]) -> list[tuple[str, list[Line]]]:
    """Consecutive lines by the same speaker, kept together and in order."""
    out: list[tuple[str, list[Line]]] = []
    for ln in lines:
        if out and out[-1][0] == ln.speaker:
            out[-1][1].append(ln)
        else:
            out.append((ln.speaker, [ln]))
    return out


def _voice_gone(exc: Exception) -> bool:
    """Did Google refuse because the voice itself doesn't exist (any more)? Not a passing outage."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    text = str(exc).lower()
    return code in (400, 403, 404) or "not found" in text or "invalid_argument" in text


def _reconcile_hosts(req: ShowRequest, planned: list[Host]) -> list[Host]:
    """User choices win over the planner's; names and voices end up distinct, and
    every host's voice matches their gender.

    A voice the user picked is kept, and the host's gender follows it. Otherwise
    the gender comes from the user (a persona) or the planner, and a planner voice
    of the other gender is swapped for one that fits, with a similar character."""
    hosts: list[Host] = []
    for i, wanted in enumerate(req.hosts):
        base = planned[i] if i < len(planned) else Host(name=f"Host {i + 1}", persona="", voice="")
        name = (wanted.name.strip() or base.name.strip() or f"Host {i + 1}")[:40]
        taken = {h.voice for h in hosts} | {h.fallback for h in hosts if h.fallback}
        fallback = ""
        if is_custom_voice(wanted.voice):
            # Checked as theirs on the way in (voices.check_hosts), which also set its gender
            # and stock stand-in. The planner's stock pick for this host is only a gap filler.
            voice = wanted.voice
            gender = wanted.gender or (base.gender if base.gender in GENDERS else "") or "female"
            fallback = wanted.fallback if wanted.fallback in VOICES else pick_voice(gender, avoid=taken)
        elif wanted.voice in VOICES:
            voice, gender = wanted.voice, VOICE_GENDER[wanted.voice]
        else:
            gender = wanted.gender or (base.gender if base.gender in GENDERS else "") or VOICE_GENDER.get(base.voice, "")
            voice = base.voice
            if voice not in VOICES or VOICE_GENDER[voice] != gender or voice in taken:
                voice = pick_voice(gender or "female", avoid=taken, like=base.voice)
            gender = VOICE_GENDER[voice]
        # A persona the user wrote (or picked) is theirs; the planner's only fills gaps.
        persona = wanted.persona.strip() or base.persona
        hosts.append(Host(
            name=name, persona=persona, voice=voice, fallback=fallback, gender=gender,
            likes=wanted.likes.strip(), specialties=wanted.specialties.strip(), skills=wanted.skills.strip(),
            own_voice=wanted.own_voice and is_custom_voice(voice), face=wanted.face,
        ))

    # A host the show cast from the house (prompts.house_cast_block), or a persona going by a
    # house name, gets the house's designed voice and face, unless the user picked the voice.
    from . import house
    for i, h in enumerate(hosts):
        wanted = req.hosts[i]
        if wanted.voice in VOICES or is_custom_voice(wanted.voice):
            continue
        swapped = house.cast([h.model_dump()])[0]
        if swapped.get("voice") != h.voice or swapped.get("face") != h.face:
            hosts[i] = Host(**swapped)

    if len(hosts) == 2 and hosts[0].name.casefold() == hosts[1].name.casefold():
        hosts[1].name += " 2"
    return hosts


def creator_speaker(name: str, hosts: list[Host]) -> str:
    """The name the creator's opener is said under. A host who is the creator in their own
    voice says it as themselves; otherwise a name no host has, so speech never mixes them up."""
    own = next((h for h in hosts if h.own_voice), None)
    if own:
        return own.name
    taken = {h.name.casefold() for h in hosts}
    name = name.strip() or "The creator"
    return name if name.casefold() not in taken else f"{name} (creator)"


def creator_host(req: ShowRequest, plan: ShowPlan) -> Host | None:
    """The creator as a speaker the speech step knows (never a host the writers cast)."""
    c, line = req.creator, plan.opener
    if not c or not line or any(h.own_voice and h.name == line.speaker for h in plan.hosts):
        return None
    return Host(name=line.speaker, persona="", voice=c.voice, fallback=c.fallback, gender=c.gender, own_voice=True)


def _cast_cold_open(lines: list[Line], planned: list[str], hosts: list[Host]) -> list[Line]:
    """Speakers follow the hosts when the user's names replaced the planner's. If any
    line has a speaker nobody can voice, drop the cold open; the writers open instead."""
    names = {n.strip().casefold(): h.name for n, h in zip(planned, hosts)}
    names.update({h.name.casefold(): h.name for h in hosts})
    cast = []
    for ln in lines:
        speaker = names.get(ln.speaker.strip().casefold())
        if not speaker or not ln.text.strip():
            log.warning("dropping the cold open: %r isn't a host", ln.speaker)
            return []
        cast.append(Line(speaker=speaker, text=ln.text.strip(), style=ln.style))
    return cast


def _cast_reactions(reactions: list[Reaction], planned: list[str], hosts: list[Host]) -> list[Reaction]:
    """Like the cold open, but a reaction with an unknown speaker is just dropped."""
    names = {n.strip().casefold(): h.name for n, h in zip(planned, hosts)}
    names.update({h.name.casefold(): h.name for h in hosts})
    cast = []
    for r in reactions:
        speaker = names.get(r.speaker.strip().casefold())
        text = r.text.strip()
        if speaker and text and r.kind in REACTION_KINDS and len(text) <= (160 if r.kind == "close" else 80):
            cast.append(Reaction(speaker=speaker, kind=r.kind, text=text))
    return cast[:9]


def _tidy_brief(brief: MemoBrief, max_queries: int) -> MemoBrief:
    """Keep a memo brief inside the catalog and the limits, whatever came back."""
    if brief.usable and not brief.transcript.strip():
        brief.usable, brief.reason = False, brief.reason or "We couldn't make out what was said in that memo."
    if brief.music_mood not in MUSIC_MOODS:
        brief.music_mood = MemoBrief.model_fields["music_mood"].default
    if brief.format not in TEMPLATES_BY_ID:
        brief.format = MemoBrief.model_fields["format"].default
    queries = (q.strip()[:200] for q in brief.research_queries if q.strip())
    brief.research_queries = list(dict.fromkeys(queries))[:max_queries]
    brief.working_title = brief.working_title.strip()[:70]
    brief.language = brief.language.strip()[:60] or "English"
    return brief


def _dossier(data: dict, interaction, searched_at: float) -> ResearchDossier:
    """The research as the model wrote it, plus what the grounded call itself shows."""
    queries, sources, suggestions = grounding(interaction.model_dump(mode="json"))
    findings: list[Finding] = []
    for f in data.get("findings") or []:
        try:
            finding = Finding.model_validate({**f, "id": len(findings) + 1})
        except (TypeError, ValidationError):
            continue
        if finding.claim.strip() and finding.outlet.strip():
            findings.append(finding)

    def texts(key: str) -> list[str]:
        return [str(x).strip() for x in data.get(key) or [] if str(x).strip()][:6]
    return ResearchDossier(
        ok=bool(findings), summary=str(data.get("summary") or "").strip(), findings=findings[:12],
        disagreements=texts("disagreements"), unanswered=texts("unanswered"),
        queries=queries, sources=[WebSource(**s) for s in sources], search_suggestions=suggestions,
        searched_at=searched_at,
    )


def normalize_minutes(plan: ShowPlan, target: int) -> None:
    """Beat lengths drive pacing and the chapter bar, so they must add up to the target."""
    values = [b.minutes if b.minutes and b.minutes > 0 else 0.0 for b in plan.beats]
    known = [v for v in values if v]
    fill = sum(known) / len(known) if known else 1.0
    values = [v or fill for v in values]
    scale = target / sum(values)
    for beat, v in zip(plan.beats, values):
        beat.minutes = round(v * scale, 2)

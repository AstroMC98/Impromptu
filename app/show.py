"""The live show loop: what the hosts say next, and when it gets voiced.

Timeline for one segment:

    write draft  ->  wait until the live playhead nears the end of the voiced
                     audio  ->  commit  ->  voice it
                     (new input while waiting throws the draft away and it is
                      rewritten: a call-in, context due now, a restyle, an end)

While segment N is being voiced, segment N+1 is already being written, so the
hosts never stop talking unless a rewrite is needed. Only ~low_water_seconds of
audio sit ahead of the live playhead (see app/clock.py), which is what lets a
call-in land in the show within roughly one segment.

Interruptions (the producer cutting in): everything in flight is stopped, the
timeline is rewound to exactly what the listener heard, a pre-voiced reaction plays
at once, and a short answer (a "detour") is written and voiced. Then the show picks
the thread back up, goes deeper, skips ahead, or follows a new plan.

The runner only generates. It never touches a socket or the database: events
and audio go to a RoomPort (app/room.py), which caches, fans out and persists
them, so a slow listener or a slow write can never stall the show.

Call-ins the hosts promise to come back to ("we'll get to that in a second") are
kept as promised and offered to every segment after it until one answers them;
the sign-off answers whatever is left. With Research on, the writers can ask for
a Google lookup for a call-in the source can't answer, and the planner for
chapters it can't fill: lookups run in the background while the show goes on,
and come back as cited context (the call-in is answered once its lookup is in).
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import random
import re
import time
from dataclasses import asdict, dataclass, field
from typing import Protocol

from . import craft
from .clock import LiveClock
from .config import Settings
from .limits import COMMENT_CHARS, COMMENTS_PER_SHOW, NAME_CHARS, QUEUED_COMMENTS_PER_SHOW
from .llm import Gemini, creator_host
from .audio import EdgeTrim, VoiceLevel, cut_turn, lay_under, voiced_spans
from .models import (
    Beat, ContextBrief, ContextItem, InterruptNote, Line, ListenerComment, SegmentContext, SegmentDraft, ShowPlan,
    ShowRequest,
)

log = logging.getLogger("podcasts.show")

# Starting guess for speaking time per line, by number of hosts: a solo host talks in
# long turns (~15 s), a pair trades shorter ones (~10 s). Replaced by the first real
# measurement, then refined as audio arrives.
SECONDS_PER_LINE = {1: 15.0, 2: 10.0}
CHARS_PER_SECOND = 14.0         # rough speaking rate, for elapsed-time estimates
MAX_COMMENTS_PER_SEGMENT = 2
MAX_CONTEXT_PER_SEGMENT = 2
OVERTIME_FACTOR = 1.1           # force the sign-off past 110% of the target length
EXTRA_SECONDS = 10.0            # ...plus this much for each call-in, context item or restyle it has to work in
WORDS_PER_SECOND = 2.5          # starting guess for speaking pace (real pods run 2.2-2.7); measured as audio arrives
VOCAL_TAG = re.compile(r"<[^>]*>")  # <laugh>, <short pause>: sounds, not words
# A call-in the writers marked answered, but the hosts said they'd come back to: it
# stays promised. Only checked around the lines that name the caller.
PROMISE = re.compile(
    r"\b(?:get|come|circle|loop|swing)\s+(?:right\s+)?back\b"
    r"|\bget\s+(?:to|into)\s+(?:that|this|it|him|her|his|their|your)\b[^.!?]{0,40}"
    r"\b(?:in a (?:sec|second|minute|bit)|later|soon|shortly|after)\b"
    r"|\bhold (?:that|this) thought\b|\bin (?:just )?a (?:sec|second|minute|bit)\b|\bmore on (?:that|this) later\b",
    re.IGNORECASE,
)
HEARTS_TO_MENTION = 3           # tell the writers about reactions once there are this many...
HEARTS_EVERY_SEGMENTS = 4       # ...and no more often than this
WRITE_RETRY_DELAYS = (2.0, 5.0) # transient API failures get two more tries
# A Gemini call can hang without ever failing (one writer call in a live test took
# 111 s, leaving 90 s of silence). Give up well before the buffered audio runs out:
# writes take 4-8 s, so a retry after 15 s still lands inside the ~28 s queued.
WRITE_TIMEOUT_SECONDS = 15.0
PLAN_TIMEOUT_SECONDS = 45.0     # plans take ~11 s; listeners are waiting on Go live
SPEECH_STALL_SECONDS = 15.0     # speech that stops streaming this long is skipped
SPEECH_AHEAD = 3                # lines voiced at once: the one playing and a couple ahead
LINE_TRIES = 3                  # a line whose audio never starts (an error, or silence) is asked for again
LINE_GAP_SECONDS = 0.12         # a breath between lines (each line is voiced on its own)
STINGER_BEAT_SECONDS = 0.25     # the pause between a host being cut off and their reaction to it
TURN_HEADROOM_SECONDS = 4.0    # voicing by turn: audio kept in hand beyond the time speech takes to start
# A rewrite costs a writer call plus the wait for first audio. Both are measured as the
# show runs; these are the starting guesses, and the margin covers a slow call.
WRITE_SECONDS_GUESS = 8.0
SPEECH_LAG_GUESS = 3.0
REWRITE_MARGIN_SECONDS = 2.0

# Interruptions: how long each kind of answer is, in seconds of speech and in lines.
INTERJECTION_SECONDS = {"ask": 30, "deeper": 25, "steer": 20, "move_on": 8}
INTERJECTION_LINES = {"ask": 4, "deeper": 3, "steer": 3, "move_on": 2}
DEEPER_MINUTES = 1.5            # "go deeper" gives the current beat this much more time
VOICED_KEPT = 12                # recent segments kept, so an interruption can rewind them
ASIDE = re.compile(r"\|[^|]*\|")   # |no way| interjections, as the captions handle them
ASIDE_NOTE = "a quick, natural reaction"     # how the other host says one
ASIDE_CHUNK = 9600                 # bytes: a line mixed with its reactions is pushed in pieces this size


CUT_OFF = re.compile(r"(—|–|--|-|\.\.\.|…)[\"')\]]*\s*$")     # a line that breaks off or trails away


def handover_gap(before: Line, after: Line) -> float:
    """Seconds of silence between two lines, once the engine's own silence is off them
    (audio.EdgeTrim). People leave about a fifth of a second between turns, less when they
    cut in and more when they stop to think; the same pause every time is what makes an
    exchange sound read out."""
    said = ASIDE.sub(" ", VOCAL_TAG.sub(" ", before.text)).strip()
    reply = ASIDE.sub(" ", VOCAL_TAG.sub(" ", after.text)).split()
    if "pause>" in before.text[-16:] or "pause>" in after.text[:16]:
        return 0.05                                   # the writer already put a pause there
    if before.speaker == after.speaker:
        return 0.28                                   # the same host going on: a breath
    if CUT_OFF.search(said):
        return 0.03                                   # cut off, or trailing away: the other is straight in
    if len(reply) <= 3:
        return 0.06                                   # "Right.", "Oh, come on.": quick
    if said.endswith("?"):
        return 0.20                                   # a question gets a beat of thought
    return 0.12


def split_asides(text: str) -> tuple[str, list[tuple[float, str]]]:
    """A line's own words, and each |reaction| in it with how far through those words it comes
    (0 to 1). Left in the text, a reaction makes the speech engine stop the speaker and say
    it in a stock voice of its own; taken out, the other host can say it under the line
    (audio.lay_under)."""
    spoken = lambda s: len(" ".join(VOCAL_TAG.sub("", s).split()))  # noqa: E731
    total = spoken(ASIDE.sub(" ", text)) or 1
    asides, before, last = [], 0, 0
    for m in ASIDE.finditer(text):
        before += spoken(text[last:m.start()])
        last = m.end()
        words = " ".join(m.group()[1:-1].split())
        if words:
            asides.append((min(1.0, before / total), words))
    main = re.sub(r"\s+([,.;:!?])", r"\1", " ".join(ASIDE.sub(" ", text).split()))
    return main, asides


READY, STALE, STOPPED, INTERRUPTED = "ready", "stale", "stopped", "interrupted"


class RoomPort(Protocol):
    clock: LiveClock
    wake: asyncio.Event

    def publish(self, event: dict) -> None: ...
    def push_audio(self, seq: int, pcm: bytes) -> None: ...
    def truncate(self, at: int, keep_seq: int, cut: dict | None) -> None: ...


@dataclass
class Comment:
    id: int
    name: str
    text: str
    role: str                   # producer | guest
    at: int                     # live playhead (samples) when it came in
    client_id: str = ""
    # queued -> on_deck | declined | removed | too_late, or
    # queued -> promised (the hosts said they'd come back to it) -> on_deck | missed
    status: str = "queued"
    seq: int | None = None      # the segment that answers (or declines) it
    context_id: int | None = None
    eta: int | None = None      # while queued: where on the timeline (samples) it should be heard
    promised_seq: int | None = None   # the segment where the hosts promised to come back to it
    research: str | None = None       # pending | ready | failed: a lookup for it (Research on)
    research_id: int | None = None    # the research context item it came back as
    check: bool = False               # a "Check that": sent straight to the research desk when it can be

    def public(self) -> dict:
        return asdict(self)


@dataclass
class Interrupt:
    kind: str                   # ask | deeper | steer | move_on
    text: str = ""
    at: int = 0                 # the sample where the listener stopped hearing the show
    cut_line: str = ""          # the line they were hearing then


@dataclass
class Draft:
    segment: SegmentDraft
    offered_comments: frozenset[int]
    offered_context: frozenset[int]
    style_rev: int
    must_end: bool
    hearts: int
    beat: int = 0
    seq: int = 0
    start: int = 0
    final: bool = False
    lines: list[Line] = field(default_factory=list)
    addressed: list[int] = field(default_factory=list)
    declined: list[int] = field(default_factory=list)
    promised: list[int] = field(default_factory=list)
    used_context: list[int] = field(default_factory=list)
    prev_style_acked: int = 0
    held: bool = False          # input arrived too late to rewrite this one
    samples: int | None = None  # voiced length, once known
    line_starts: list[int] = field(default_factory=list)   # each line's first sample, from the segment's start
    line_spans: list[list[list[int]]] = field(default_factory=list)   # per line: where the voice is (audio.voiced_spans)
    transcript_len: int = 0     # transcript length before this segment (for rewinding)
    prev_beat_lines: int = 0
    advanced: bool = False      # it finished a beat and moved the show on
    branch: str = "main"        # main | detour (part of an answer to an interruption)
    interrupt: dict | None = None   # on detour segments: {kind, text}
    bridged: bool = False       # its writer was told to pick the thread back up


def _spoken_words(lines: list[Line]) -> int:
    return sum(len(VOCAL_TAG.sub("", ln.text).split()) for ln in lines)


def _lines_heard(lines: list[Line], fraction: float, starts: list[int] | None = None, offset: int = 0) -> int:
    """How many lines of a segment the listener had started hearing, `fraction` of the
    way (`offset` samples) through its audio. With the lines' real starts, exactly;
    without them, weighted by spoken length as the captions are (static/js/live/store.js),
    so the server and every screen cut at the same line."""
    if starts:
        return max(1, min(len(lines), sum(1 for s in starts if s <= offset)))
    weights = [max(8, len(" ".join(ASIDE.sub("", VOCAL_TAG.sub("", ln.text)).split()))) for ln in lines]
    target = fraction * sum(weights)
    heard, start = 0, 0.0
    for w in weights:
        if start >= target:
            break
        heard += 1
        start += w
    return max(1, heard)


async def _collect(stream) -> bytes:
    return b"".join([chunk async for chunk in stream])


class ShowRunner:
    def __init__(
        self,
        request: ShowRequest,
        source: str,
        gemini: Gemini,
        settings: Settings,
        room: RoomPort,
        *,
        plan: ShowPlan | None = None,
        write_timeout: float | None = None,
        speech_retries: int = 0,
    ):
        """plan: one made (and maybe edited) beforehand, so run() skips planning.
        write_timeout and speech_retries suit a pre-recorded render, which nobody
        hears live: it can wait out a slow writer and retry speech that never started."""
        self.req = request
        self.source = source
        self.gemini = gemini
        # A format whose turns run long (an expert's developed answer) writes longer segments.
        longer = craft.segment_seconds(request.style)
        if longer > settings.segment_seconds:
            settings = settings.model_copy(update={"segment_seconds": longer})
        self.settings = settings
        self.room = room
        self.rate = settings.sample_rate
        self.write_timeout = write_timeout
        self.speech_retries = speech_retries

        self.plan: ShowPlan | None = plan
        self.transcript: list[Line] = []
        self.beat = 0
        self.beat_lines = 0
        self.seq = 0
        self.finished_writing = False
        self._chapter: int | None = None

        self.style = request.style
        self.style_rev = 0
        self.style_acked = 0

        self.comments: dict[int, Comment] = {}
        self.returning: dict[int, str] = {}      # comment id -> what the hosts remember of that caller
        self._next_comment_id = 1
        self.context: dict[int, ContextItem] = {}
        self._next_context_id = 1
        self.hearts_since = 0
        self._hearts_seq = -HEARTS_EVERY_SEGMENTS
        self._lookups = 0                         # research started (Research on)
        self._research_tasks: set[asyncio.Task] = set()

        self.sec_per_line = SECONDS_PER_LINE[min(2, len(request.hosts))]
        self.words_per_sec = WORDS_PER_SECOND
        self.write_s = WRITE_SECONDS_GUESS        # how long a writer call takes
        self.speech_lag_s = SPEECH_LAG_GUESS      # how long until speech starts streaming
        self.levels = VoiceLevel()                # a gain per speaker, learned as the show goes (LIVE_LEVEL)
        self._level_logged: dict[str, int] = {}   # the last gain (in whole dB) logged per speaker
        self._voicing_end = 0                     # estimated end of the segment streaming in now
        self._rate_measured = False
        self._unsent_chars = 0          # committed text not yet voiced
        self._stopped = False
        self.end_requested = False
        self.end_urgent = False         # end without waiting for anyone to listen
        self.end_fast = False           # the producer's "end now": a two-line close, no recap
        self._close_next = False        # the last beat is done: the next segment is the sign-off
        self.signed_off = False        # the close was voiced (or the pre-voiced one played)
        self._pending: asyncio.Task[Draft] | None = None
        self._speaking: asyncio.Task[None] | None = None

        # the producer's notes to the hosts
        self._direction: Interrupt | None = None       # waiting for the next segment to turn toward it
        self._replan_task: asyncio.Task[list[Beat]] | None = None   # a steer's re-plan, in flight
        self._bridge: InterruptNote | None = None
        self.interrupts_used = 0
        self._beat_starts: dict[int, int] = {}
        self.stingers: dict[str, list[tuple[Line, bytes]]] = {}   # pre-voiced lines by kind: the `close`
        self._stinger_task: asyncio.Task[None] | None = None

    # ---- input from the room --------------------------------------------------

    def add_comment(
        self, name: str, text: str, role: str, client_id: str = "", context_id: int | None = None,
        returning: str = "", check: bool = False,
    ) -> tuple[Comment | None, str | None]:
        """Returns (comment, None) or (None, error code).

        `check` is the listener's "Check that": they doubt what was just said. With no words
        of their own, the claim is the last line the hosts said. With Research on, the claim
        goes to the research desk at once and the call-in comes back as a promised one with
        sources; otherwise the hosts answer it from what they know and say how sure they are."""
        name = (name or "").strip()[:NAME_CHARS] or ("Producer" if role == "producer" else "A listener")
        text = (text or "").strip()[:COMMENT_CHARS]
        claim = ""
        if check:
            last = next((ln for ln in reversed(self.transcript) if ln.text.strip()), None)
            claim = (text or (last.text.strip() if last else ""))[:200]
            if not text and claim:
                text = f'Check that: "{claim}"'[:COMMENT_CHARS]
        if not text:
            return None, "empty"
        if client_id:
            for c in self.comments.values():
                if c.client_id == client_id:
                    return c, None  # a retry after a reconnect
        queued = sum(c.status == "queued" for c in self.comments.values())
        if len(self.comments) >= COMMENTS_PER_SHOW or queued >= QUEUED_COMMENTS_PER_SHOW:
            return None, "line_full"
        comment = Comment(
            id=self._next_comment_id, name=name, text=text, role=role,
            at=int(self.room.clock.live), client_id=client_id[:40], context_id=context_id, check=check,
        )
        self._next_comment_id += 1
        if returning:
            self.returning[comment.id] = returning      # for the writers only, never the listeners
        if self.finished_writing:
            comment.status = "too_late"
        else:
            comment.eta = self._eta_for(queued)
        self.comments[comment.id] = comment
        if check and comment.status == "queued" and self._lookups_left():
            # Straight to the research desk, without waiting for the writers to ask: it comes
            # back as a promised call-in with the sources attached (_promised_due).
            comment.status, comment.eta = "promised", None
            self._start_research(claim or text, comment=comment)
        self._publish_comment(comment)
        self.room.wake.set()
        return comment, None

    def add_context(self, item: ContextItem) -> ContextItem:
        item.id = self._next_context_id
        self._next_context_id += 1
        item.beat_at_add = self.beat
        item.at = int(self.room.clock.live)
        item.status = "background" if item.when == "background" else "pending"
        self.context[item.id] = item
        self._publish_context(item)
        self.room.wake.set()
        return item

    def link_comment(self, item: ContextItem, comment: Comment) -> None:
        item.comment_id = comment.id
        self._publish_context(item)

    def restyle(self, style: str) -> int:
        self.style = style
        self.style_rev += 1
        self.room.wake.set()
        return self.style_rev

    def remove_comment(self, comment_id: int) -> None:
        c = self.comments.get(comment_id)
        if c and c.status == "queued":
            c.status = "removed"
            self._publish_comment(c)
            self._drop_attachment(c)
            self.room.wake.set()

    def note_hearts(self, n: int) -> None:
        self.hearts_since += n

    def request_end(self, urgent: bool = False, fast: bool = False) -> None:
        """Wrap up: the next segment written is the sign-off. urgent: don't wait for
        listeners to need audio. fast: the producer's "end now": the segment being
        voiced finishes, then a two-line close instead of the full sign-off."""
        self.end_requested = True
        self.end_urgent = self.end_urgent or urgent
        self.end_fast = self.end_fast or fast
        self.room.wake.set()

    def stop(self) -> None:
        self._stopped = True
        self.room.wake.set()

    def interrupt(self, kind: str, text: str, at: int) -> str | None:
        """The producer cut in at sample `at`. Stops whatever is being written or voiced;
        the run loop rewinds and answers. Returns an error code, or None."""
        if self.plan is None or self.seq == 0:
            return "starting"
        if self.finished_writing or self.end_requested:
            return "ending"
        if self._interrupt is not None:
            return "busy"
        if self.interrupts_used >= self.settings.max_interrupts:
            return "limit"
        self.interrupts_used += 1
        self._interrupt = Interrupt(kind=kind, text=text.strip()[:COMMENT_CHARS], at=int(at))
        for task in (self._speaking, self._pending):
            if task is not None and not task.done():
                task.cancel()
        self.room.wake.set()
        return None

    # ---- the loop -------------------------------------------------------------

    async def run(self) -> str:
        """Runs the show to its end and returns why it ended."""
        try:
            if self.plan is None:
                self.room.publish({"type": "status", "state": "planning"})
                started = time.monotonic()
                try:
                    self.plan = await asyncio.wait_for(
                        self.gemini.plan_show(self.req, self.source), PLAN_TIMEOUT_SECONDS)
                except TimeoutError:
                    log.warning("planning hung for %.0fs; trying once more", PLAN_TIMEOUT_SECONDS)
                    self.plan = await asyncio.wait_for(
                        self.gemini.plan_show(self.req, self.source), PLAN_TIMEOUT_SECONDS)
                log.info("planned in %.1fs", time.monotonic() - started)
            self._publish_plan()
            self.room.publish({"type": "status", "state": "writing"})
            self._research_thin_beats()

            self._pending = self._cold_open() or self._start_writing()
            if self.req.mode == "live":   # nobody can interrupt a recorded episode
                self._stinger_task = asyncio.create_task(self._voice_stingers())
            rewrites = 0
            while not self._stopped:
                if self._interrupt is not None:
                    await self._handle_interrupt()
                    rewrites = 0
                    continue
                if self._pending is None:
                    self._pending = self._start_writing()
                await asyncio.wait([self._pending])
                if self._interrupt is not None:
                    continue
                if self._pending.cancelled():
                    self._pending = None
                    continue
                draft = self._pending.result()
                self._pending = None
                verdict = await self._wait_for_slot(draft)
                if verdict == STOPPED:
                    break
                if verdict == INTERRUPTED:
                    continue
                if verdict == STALE and rewrites < self.settings.max_rewrites:
                    rewrites += 1
                    log.info("new input arrived; rewriting segment %d", self.seq + 1)
                    self._pending = self._start_writing()
                    continue
                rewrites = 0

                is_final = self._commit(draft)
                self.finished_writing = is_final
                self._announce(draft)
                self._refresh_etas()
                if not is_final:
                    self._pending = self._start_writing()  # write N+1 while N is voiced
                self._speaking = asyncio.create_task(self._speak(draft))
                await asyncio.wait([self._speaking])
                self._speaking = None
                if self._interrupt is not None:
                    continue
                if is_final:
                    break

            if self._stopped:
                return "stopped"
            for c in self.comments.values():
                if c.status in {"queued", "promised"}:
                    c.status = "too_late" if c.status == "queued" else "missed"
                    self._publish_comment(c)
            return "signed_off"
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # surface everything else to the listeners
            log.exception("show failed")
            if self._play_close():
                # The writers failed but the hosts still said goodbye: the pod ends whole.
                self.room.publish({"type": "error", "fatal": False, "message": str(exc)})
                return "signed_off"
            self.room.publish({"type": "error", "fatal": True, "message": str(exc)})
            return "error"
        finally:
            for task in (self._pending, self._speaking, self._stinger_task, self._replan_task):
                if task is not None and not task.done():
                    task.cancel()
            if not self.signed_off:
                self._play_close()      # stopped from outside: still a goodbye, if one is voiced
            for task in list(self._research_tasks):
                task.cancel()
            release = getattr(self.gemini, "release_script_caches", None)
            if release is not None:               # the show's prompt caches aren't needed any more
                release(self.source)

    # ---- writing ----------------------------------------------------------------

    def _queued_comments(self) -> list[Comment]:
        queued = [c for c in self.comments.values() if c.status == "queued"]
        return sorted(queued, key=lambda c: c.id)[:MAX_COMMENTS_PER_SEGMENT]

    def _promised_due(self, *, last_chance: bool = False) -> list[Comment]:
        """Promised call-ins ready to be answered: no lookup still running for them
        (at the sign-off they're all due, looked up or not)."""
        due = [c for c in self.comments.values()
               if c.status == "promised" and (last_chance or c.research != "pending")]
        return sorted(due, key=lambda c: c.id)

    def _listener_comment(self, c: Comment, offered_context: set[int]) -> ListenerComment:
        attachment = self.context.get(c.context_id) if c.context_id else None
        research = self.context.get(c.research_id) if c.research_id else None
        for x in (attachment, research):
            if x:
                offered_context.add(x.id)
        return ListenerComment(
            id=c.id, name=c.name, text=c.text, returning=self.returning.get(c.id, ""), check=c.check,
            attachment=self._brief(attachment) if attachment else None,
            research=self._brief(research) if research else None,
            research_failed=c.research == "failed" or (c.research == "pending" and c.status == "promised"),
        )

    def _due_context(self) -> tuple[list[ContextItem], list[ContextItem]]:
        """(bring in now, work in this chapter). Items attached to a call-in ride
        along with that comment instead. "Next chapter" items wait for the beat to
        move on, and become urgent if a whole chapter passes without them."""
        assert self.plan is not None
        last = len(self.plan.beats) - 1
        now: list[ContextItem] = []
        chapter: list[ContextItem] = []
        for x in sorted(self.context.values(), key=lambda x: x.id):
            if x.status != "pending" or x.comment_id is not None:
                continue
            if x.for_beat is not None:   # research looked up for a chapter waits for it
                if self.beat >= x.for_beat:
                    (now if self.beat > x.for_beat else chapter).append(x)
                continue
            if x.when == "now" or self.beat > x.beat_at_add + 1:
                now.append(x)
            elif self.beat > x.beat_at_add or self.beat == last:
                chapter.append(x)
        return now[:MAX_CONTEXT_PER_SEGMENT], chapter[:MAX_CONTEXT_PER_SEGMENT]

    def _brief(self, x: ContextItem) -> ContextBrief:
        return ContextBrief(
            id=x.id, name=x.name, kind=x.kind, added_by=x.added_by,
            from_creator=x.from_creator, cite=x.cite,
        )

    def _elapsed_minutes(self) -> float:
        voiced = self.room.clock.audio_end / self.rate
        return (voiced + self._unsent_chars / CHARS_PER_SECOND) / 60

    def _lines_target(self) -> int:
        assert self.plan is not None
        beat = self.plan.beats[min(self.beat, len(self.plan.beats) - 1)]
        return max(3, round(beat.minutes * 60 / self.sec_per_line))

    def _segment_lines(self) -> int:
        """Long-winded hosts (a solo deep dive runs ~15 s a line) get fewer lines per
        segment, so a call-in or restyle never waits behind a minute-long segment."""
        by_time = round(self.settings.segment_seconds / self.sec_per_line)
        return max(2, min(self.settings.lines_per_segment, by_time))

    def _context(self) -> tuple[SegmentContext, frozenset[int], frozenset[int], int]:
        assert self.plan is not None
        total_beats = len(self.plan.beats)
        lines_target = self._lines_target()
        elapsed = self._elapsed_minutes()
        on_last_beat = self.beat >= total_beats - 1
        segment_lines = self._segment_lines()
        # The next segment will take about this long; if it would carry the last beat
        # past the target, make it the sign-off.
        next_segment_minutes = segment_lines * self.sec_per_line / 60
        must_end = (
            self.end_requested
            or self._close_next
            or elapsed >= self.req.minutes * OVERTIME_FACTOR
            or (on_last_beat and self.beat_lines >= lines_target)
            or (on_last_beat and self.beat_lines and elapsed + next_segment_minutes >= self.req.minutes)
        )
        beats_left = self.plan.beats[min(self.beat, total_beats - 1) + 1:]
        comments = self._queued_comments()
        now, chapter = self._due_context()
        style_change = self.style if self.style_rev > self.style_acked else None
        hearts = (
            self.hearts_since
            if self.hearts_since >= HEARTS_TO_MENTION and self.seq - self._hearts_seq >= HEARTS_EVERY_SEGMENTS
            else 0
        )
        offered_context = {x.id for x in now + chapter}
        listed = [self._listener_comment(c, offered_context) for c in comments]
        promised = self._promised_due(last_chance=must_end)
        owed = [self._listener_comment(c, offered_context) for c in promised]
        # The sign-off carries a recap, a takeaway and a question as well as the goodbyes, which
        # a normal segment's budget can't hold (measured: a 6-line final segment lost them all).
        extra = ((2 if comments or promised else 0) + (1 if now else 0) + (1 if style_change else 0)
                 + (3 if must_end else 0) + (DIRECTION_EXTRA_LINES if self._direction is not None else 0))
        fast_close = must_end and self.end_fast
        ctx = SegmentContext(
            transcript=list(self.transcript),
            beat_index=min(self.beat, total_beats - 1),
            beat_lines_written=self.beat_lines,
            beat_lines_target=lines_target,
            elapsed_minutes=elapsed,
            target_minutes=self.req.minutes,
            comments=listed,
            promised=owed,
            research_on=self.req.research,
            research_left=self._lookups_left(),
            must_end=must_end,
            fast_close=fast_close,
            # give busy segments a little extra room so the plan still moves
            lines_wanted=(2 + (1 if promised else 0)) if fast_close else segment_lines + min(4, extra),
            # Length is set in words: a solo host's lines run 30 to 70 words, so a line
            # count alone let segments drift past two minutes.
            words_wanted=(round(8 * self.words_per_sec) if fast_close
                          else round((self.settings.segment_seconds + EXTRA_SECONDS * min(4, extra)) * self.words_per_sec)),
            style_change=style_change,
            context_now=[self._brief(x) for x in now],
            context_chapter=[self._brief(x) for x in chapter],
            hearts=hearts,
            beats_left=len(beats_left),
            planned_minutes_left=sum(b.minutes for b in beats_left),
            bridge=self._bridge,
        )
        return ctx, frozenset(c.id for c in comments + promised), frozenset(offered_context), hearts

    def _cold_open(self) -> asyncio.Task[Draft] | None:
        """The planner writes the first lines along with the plan, so they're voiced
        without waiting on a writer call: audio starts several seconds sooner, and
        segment 2 is written while the cold open plays."""
        assert self.plan is not None
        # the creator's own first line goes first, in their own voice (ShowPlan.opener)
        lines = ([self.plan.opener] if self.plan.opener and self.plan.opener.text.strip() else []) + list(self.plan.cold_open)
        if not lines:
            return None
        draft = Draft(
            segment=SegmentDraft(lines=lines),
            offered_comments=frozenset(), offered_context=frozenset(),
            style_rev=0,  # written in the original style; a restyle since is still due
            must_end=False, hearts=0,
        )
        return asyncio.create_task(asyncio.sleep(0, result=draft))

    def _start_writing(self) -> asyncio.Task[Draft]:
        # Snapshot everything now, before anything else changes.
        ctx, offered_comments, offered_context, hearts = self._context()
        context = [x.model_copy() for x in sorted(self.context.values(), key=lambda x: x.id)
                   if x.status != "dropped"]
        return asyncio.create_task(self._write(
            ctx, self.style, self.style_rev, context, offered_comments, offered_context, hearts,
            bridged=ctx.bridge is not None,
        ))

    async def _write(
        self,
        ctx: SegmentContext,
        style: str,
        style_rev: int,
        context: list[ContextItem],
        offered_comments: frozenset[int],
        offered_context: frozenset[int],
        hearts: int,
        thinking: str | None = None,
        bridged: bool = False,
    ) -> Draft:
        assert self.plan is not None
        timeout = self.write_timeout or WRITE_TIMEOUT_SECONDS
        for attempt, delay in enumerate((*WRITE_RETRY_DELAYS, None)):
            try:
                started = time.monotonic()
                segment = await asyncio.wait_for(
                    self.gemini.write_segment(ctx, self.req, self.plan, self.source, style, context, thinking=thinking),
                    timeout,
                )
                took = time.monotonic() - started
                self.write_s = 0.5 * self.write_s + 0.5 * took
                log.info("segment %d written in %.1fs", self.seq + 1, took)
                break
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if delay is None:
                    raise
                if isinstance(exc, TimeoutError):
                    # A hung call, not an overloaded API: go again straight away.
                    log.warning("writing hung for %.0fs (attempt %d); retrying now", timeout, attempt + 1)
                    continue
                log.warning("writing failed (attempt %d): %s; retrying in %.0fs", attempt + 1, exc, delay)
                await asyncio.sleep(delay)
        return Draft(
            segment=segment,
            offered_comments=offered_comments,
            offered_context=offered_context,
            style_rev=style_rev,
            must_end=ctx.must_end,
            hearts=hearts,
            bridged=bridged,
        )

    def _is_stale(self, draft: Draft) -> bool:
        """A draft is stale if input is waiting that it never saw."""
        if any(c.id not in draft.offered_comments for c in self._queued_comments()):
            return True
        if any(c.id not in draft.offered_comments for c in self._promised_due(last_chance=draft.must_end)):
            return True   # a lookup came back: answer it now, not a segment later
        now, _ = self._due_context()
        if any(x.id not in draft.offered_context for x in now):
            return True
        if draft.style_rev != self.style_rev:
            return True
        return self.end_requested and not draft.must_end

    async def _wait_for_slot(self, draft: Draft) -> str:
        """Block until the live playhead needs more audio, or the draft goes stale."""
        while not self._stopped:
            self.room.wake.clear()
            if self._interrupt is not None:
                return INTERRUPTED
            if self._is_stale(draft) and self._rewrite_lands_in_time(draft):
                return STALE
            if self.end_urgent:
                return READY
            low_water = self.settings.low_water_seconds
            if self.settings.speech_by_turn:
                # A turn is voiced whole before any of it plays, so speech takes longer to
                # start (speech_lag_s is measured): begin that much sooner.
                low_water = max(low_water, self.speech_lag_s + TURN_HEADROOM_SECONDS)
            if self.room.clock.ahead_s() <= low_water:
                return READY
            try:
                await asyncio.wait_for(self.room.wake.wait(), timeout=0.5)
            except asyncio.TimeoutError:
                pass
        return STOPPED

    def _rewrite_lands_in_time(self, draft: Draft) -> bool:
        """When listeners would run out of audio before a rewrite could be heard, voice
        this draft as it is: the new input stays queued for the next segment, which is
        better than dead air. With nobody playing there's no rush."""
        clock = self.room.clock
        if self.end_urgent or not clock.listening or clock.ahead_s() > self._rewrite_needs_s():
            return True
        if not draft.held:
            draft.held = True
            log.info("new input with %.1fs of audio left; it goes in the next segment", clock.ahead_s())
        return False

    def _rewrite_needs_s(self) -> float:
        """Seconds of audio a rewrite needs in front of the playhead to be heard in time."""
        return (self.write_s + self.speech_lag_s + REWRITE_MARGIN_SECONDS) * self.settings.clock_speed

    # ---- call-in ETAs -----------------------------------------------------------------

    def _eta_for(self, place: int) -> int | None:
        """Where on the show timeline (samples) the call-in at `place` in the queue
        should be heard, so each listener can count down from their own playhead. It
        lands in the next unvoiced segment if a rewrite still fits, else the one after;
        each segment takes MAX_COMMENTS_PER_SEGMENT call-ins, so later ones wait more."""
        if self.plan is None or self.finished_writing:
            return None
        clock = self.room.clock
        start = max(clock.audio_end, self._voicing_end)
        ahead = clock.ahead_s() + (start - clock.audio_end) / self.rate
        fits = not clock.listening or ahead > self._rewrite_needs_s()
        busy = place // MAX_COMMENTS_PER_SEGMENT  # segments full of earlier call-ins
        skip = 0 if fits else 1
        wait = (busy + skip) * self.settings.segment_seconds + busy * 2 * EXTRA_SECONDS
        return int(start + wait * self.rate)  # the start of its segment, when "On air now" shows

    def _refresh_etas(self) -> None:
        """Re-estimate waiting call-ins whenever the timeline moves on, and tell
        listeners about any that shifted by more than a second."""
        queued = sorted((c for c in self.comments.values() if c.status == "queued"), key=lambda c: c.id)
        for place, c in enumerate(queued):
            eta = self._eta_for(place)
            if eta != c.eta and (eta is None or c.eta is None or abs(eta - c.eta) > self.rate):
                c.eta = eta
                self._publish_comment(c)

    # ---- committing and voicing -------------------------------------------------------

    def _commit(self, draft: Draft) -> bool:
        assert self.plan is not None
        self.seq += 1
        draft.seq = self.seq
        draft.beat = min(self.beat, len(self.plan.beats) - 1)
        draft.start = self.room.clock.audio_end  # exact: voicing is strictly sequential
        draft.lines = draft.segment.lines
        draft.transcript_len = len(self.transcript)
        draft.prev_beat_lines = self.beat_lines
        self.transcript.extend(draft.lines)
        self.beat_lines += len(draft.lines)
        self._voiced = [*self._voiced, draft][-VOICED_KEPT:]
        if draft.bridged:
            self._bridge = None
        self._unsent_chars = sum(len(ln.text) for ln in draft.lines)
        # Until its audio is in, guess where this segment ends from its words.
        self._voicing_end = draft.start + int(_spoken_words(draft.lines) / self.words_per_sec * self.rate)

        if draft.beat != self._chapter:
            self._chapter = draft.beat
            self._beat_starts[draft.beat] = draft.start
            self.room.publish({"type": "chapter", "i": draft.beat, "start": draft.start})

        seg = draft.segment
        offered = draft.offered_comments
        looked_up = {r.comment_id for r in seg.research_requests}
        # Promised, not answered: what the writers deferred or sent to research, and any
        # new call-in they marked answered while the hosts said they'd come back to it.
        deferred = {cid for cid in [*seg.deferred_comment_ids, *looked_up]
                    if (c := self.comments.get(cid)) and c.status == "queued" and cid in offered}
        for cid in seg.addressed_comment_ids:
            c = self.comments.get(cid)
            if c and c.status == "queued" and cid in offered and self._sounds_deferred(draft, c):
                log.info("call-in %d was marked answered, but the hosts said they'd come back to it", cid)
                deferred.add(cid)
        for cid in seg.addressed_comment_ids:
            c = self.comments.get(cid)
            if c and c.status in {"queued", "promised"} and cid in offered and cid not in deferred:
                c.status, c.seq = "on_deck", draft.seq
                draft.addressed.append(cid)
                self._publish_comment(c)
                for xid in (c.context_id, c.research_id):
                    attached = self.context.get(xid) if xid else None
                    if attached and attached.status == "pending":
                        self._mark_used(attached, draft)
        for cid in sorted(deferred):
            c = self.comments[cid]
            c.status, c.promised_seq = "promised", draft.seq
            draft.promised.append(cid)
            self._publish_comment(c)
        for r in seg.research_requests:
            c = self.comments.get(r.comment_id)
            if c and c.status == "promised" and c.research is None and r.comment_id in offered:
                if self._lookups_left():
                    self._start_research(r.query.strip()[:200] or c.text, comment=c)
                else:
                    c.research = "failed"
                    self._publish_comment(c)
        for cid in seg.declined_comment_ids:
            c = self.comments.get(cid)
            if c and c.status == "queued" and cid in draft.offered_comments:
                c.status, c.seq = "declined", draft.seq
                draft.declined.append(cid)
                self._publish_comment(c)
                self._drop_attachment(c)
        for xid in seg.used_context_ids:
            x = self.context.get(xid)
            if x and x.status == "pending" and xid in draft.offered_context:
                self._mark_used(x, draft)

        draft.prev_style_acked = self.style_acked
        self.style_acked = max(self.style_acked, draft.style_rev)
        if draft.hearts:
            self.hearts_since = max(0, self.hearts_since - draft.hearts)
            self._hearts_seq = draft.seq

        on_last_beat = self.beat >= len(self.plan.beats) - 1
        beat_complete = seg.beat_complete and not self._wrapping_early()
        # Only the sign-off ends the show. A last-beat segment that finishes the beat was
        # told it wasn't the final one, so it has no close: the next segment is the sign-off.
        is_final = draft.must_end
        if on_last_beat and beat_complete and not is_final and not self._close_next:
            self._close_next = True
            log.info("beat %d (the last) is done after segment %d; the sign-off comes next", self.beat, draft.seq)
        if beat_complete and not on_last_beat:
            self.beat += 1
            self.beat_lines = 0
            draft.advanced = True
        draft.final = is_final
        return is_final

    def _beat_minutes_left(self) -> float:
        """How much of the current beat's planned time is still unspent (negative when
        the show is running behind the plan)."""
        assert self.plan is not None
        planned_end = sum(b.minutes for b in self.plan.beats[: self.beat + 1])
        return planned_end - self._elapsed_minutes()

    def _wrapping_early(self) -> bool:
        """The writers like to wrap a chapter after a couple of exchanges, which left
        pods 10-15% short. Hold a beat open while more than half a segment of its planned
        time is left: one more segment then lands closer to the plan than wrapping now."""
        if self.end_requested:
            return False
        early = self._beat_minutes_left() * 60 > self.settings.segment_seconds / 2
        if early:
            log.info("beat %d marked complete after %d lines; holding it open", self.beat, self.beat_lines)
        return early

    def _mark_used(self, x: ContextItem, draft: Draft) -> None:
        x.status, x.used_seq = "used", draft.seq
        draft.used_context.append(x.id)
        self._publish_context(x)

    def _drop_attachment(self, c: Comment) -> None:
        x = self.context.get(c.context_id) if c.context_id else None
        if x and x.status == "pending":
            x.status = "dropped"
            self._publish_context(x)

    def _announce(self, draft: Draft) -> None:
        self.room.publish({
            "type": "segment",
            "seq": draft.seq,
            "beat": draft.beat,
            "start": draft.start,
            "final": draft.final,
            "style_rev": draft.style_rev,
            "lines": [ln.model_dump() for ln in draft.lines],
            "addressed": draft.addressed,
            "declined": draft.declined,
            "promised": draft.promised,
            "used_context": draft.used_context,
            "branch": draft.branch,
            "interrupt": draft.interrupt,
        })

    async def _collect_speech(self, line: Line | list[Line], voice: list[Host], first_wait: float) -> bytes:
        """All the audio of one line (or of several by the same host, voiced as one), with the
        same stall limits as a streamed line."""
        stream = self.gemini.stream_speech(line if isinstance(line, list) else [line], voice)
        out, got = bytearray(), False
        try:
            while True:
                try:
                    chunk = await asyncio.wait_for(anext(stream), SPEECH_STALL_SECONDS if got else first_wait)
                except StopAsyncIteration:
                    return bytes(out)
                got = True
                out += chunk
        finally:
            with contextlib.suppress(Exception):
                await stream.aclose()

    async def _voice_under(self, line: Line, voice: list[Host], asides: list[tuple[float, str]],
                           other: Host, first_wait: float) -> bytes:
        """A line with the other host's reactions under it: the line and each reaction are
        voiced separately, each in its own host's voice, then mixed. The speaker never
        stops for a reaction. One that can't be voiced is left out; the line still plays."""
        said = [asyncio.create_task(self._collect_speech(line, voice, first_wait))]
        said += [asyncio.create_task(self._collect_speech(
            Line(speaker=other.name, text=words, style=ASIDE_NOTE), [other], first_wait)) for _, words in asides]
        try:
            main = await said[0]
            under = await asyncio.gather(*said[1:], return_exceptions=True)
        finally:
            for t in said:
                t.cancel()
        reactions = [(where, pcm) for (where, _), pcm in zip(asides, under) if isinstance(pcm, bytes) and pcm]
        if len(reactions) < len(asides):
            log.warning("a reaction under a line couldn't be voiced; the line plays without it")
        return await asyncio.to_thread(lay_under, main, reactions, self.rate) if reactions else main

    def _turns(self, lines: list[Line], waiting: bool = False) -> list[list[int]]:
        """The segment's lines grouped into runs by the same host, each run short enough to
        voice in one call without the listener waiting on it (settings.speech_turn_words).

        waiting: the listener has nothing left to hear (the answer to an interruption, the
        first words of the show). A turn is voiced whole before any of it plays, which
        measured about 6 s more silence there, so the first line goes on its own and starts
        at once; the turn carries on from the second line."""
        turns: list[list[int]] = []
        words = 0
        for i, line in enumerate(lines):
            n = len(ASIDE.sub(" ", VOCAL_TAG.sub(" ", line.text)).split())
            alone = waiting and i == 1
            if (turns and not alone and lines[turns[-1][0]].speaker == line.speaker
                    and words + n <= self.settings.speech_turn_words):
                turns[-1].append(i)
                words += n
            else:
                turns.append([i])
                words = n
        return turns

    async def _speak(self, draft: Draft) -> None:
        """Voice the segment a line at a time, each line in its own speaker's voice, a few
        lines ahead in parallel, pushed in order. Every line's first sample is announced
        ("line"), so the captions and the speaker label follow the audio exactly. (One
        multi-speaker call for the whole segment says nothing about where each line
        starts, so the captions had to guess from character counts, and drifted.)"""
        assert self.plan is not None
        hosts = self.plan.hosts
        by_name = {h.name: h for h in hosts}
        # The creator, when they open the episode in their own voice: a speaker only speech knows.
        creator = creator_host(self.req, self.plan)
        if creator is not None:
            by_name.setdefault(creator.name, creator)
        samples = 0
        cancelled = False
        started = time.monotonic()
        gap = b"\x00\x00" * int(LINE_GAP_SECONDS * self.rate)

        async def stream_once() -> bool:
            """Voice the segment; False if the show stopped partway."""
            nonlocal samples
            draft.line_starts = []
            draft.line_spans = []
            queues: list[asyncio.Queue] = [asyncio.Queue() for _ in draft.lines]
            gate = asyncio.Semaphore(SPEECH_AHEAD)

            async def fetch(i: int) -> None:
                """Voice line i into its queue. A call that errors, or sends nothing for a
                while, before any of its audio is asked for again: the API sometimes goes
                quiet on a request, and a fresh one usually answers at once. Once audio has
                started, a stall can't be redone and is reported."""
                line = draft.lines[i]
                voice = [by_name.get(line.speaker, hosts[0])]
                first_wait = SPEECH_STALL_SECONDS * 2 / 3
                # A |reaction| is the other host's, said under the line; with one host there
                # is nobody to say it, so it is dropped.
                own, asides = split_asides(line.text)
                other = None if voice[0] is creator else next((h for h in hosts if h.name != voice[0].name), None)
                if not own:                       # nothing but a reaction: it is the line
                    own, asides = " ".join(words for _, words in asides), []
                if own != line.text:
                    line = line.model_copy(update={"text": own})
                if other is None:
                    asides = []
                async with gate:   # first come, first served: earlier lines go first
                    for attempt in range(LINE_TRIES):
                        got = False
                        stream = None
                        try:
                            if asides:
                                pcm = await self._voice_under(line, voice, asides, other, first_wait)
                                for at in range(0, len(pcm), ASIDE_CHUNK):
                                    queues[i].put_nowait(pcm[at:at + ASIDE_CHUNK])
                                queues[i].put_nowait(None)
                                return
                            stream = self.gemini.stream_speech([line], voice)
                            while True:
                                try:
                                    chunk = await asyncio.wait_for(
                                        anext(stream), SPEECH_STALL_SECONDS if got else first_wait)
                                except StopAsyncIteration:
                                    break
                                got = True
                                queues[i].put_nowait(chunk)
                            queues[i].put_nowait(None)
                            return
                        except asyncio.CancelledError:
                            raise
                        except Exception as exc:  # the line that plays when it's due raises it
                            if got or attempt == LINE_TRIES - 1:
                                queues[i].put_nowait(exc)
                                return
                            why = "no audio yet" if isinstance(exc, TimeoutError) else str(exc)
                            log.warning("speech for segment %d line %d: %s; asking again", draft.seq, i, why)
                        finally:
                            if stream is not None:
                                with contextlib.suppress(Exception):
                                    await stream.aclose()

            joined: set[int] = set()     # lines that carry on a turn voiced whole: no gap before them

            async def fetch_turn(idx: list[int]) -> None:
                """Voice a host's run of lines in one call and cut it back into lines
                (audio.cut_turn), so it sounds like one person carrying a thought and not a
                fresh start at every line. Anything that goes wrong, and the lines are voiced
                one by one as before."""
                voice = [by_name.get(draft.lines[idx[0]].speaker, hosts[0])]
                other = None if voice[0] is creator else next((h for h in hosts if h.name != voice[0].name), None)
                split = [split_asides(draft.lines[i].text) for i in idx]
                clips: list[bytes] | None = None
                if all(own for own, _ in split):
                    said = [draft.lines[i].model_copy(update={"text": own}) for i, (own, _) in zip(idx, split)]
                    weights = [len("".join(VOCAL_TAG.sub("", own).split())) for own, _ in split]
                    async with gate:
                        for attempt in range(LINE_TRIES):
                            try:
                                pcm = await self._collect_speech(said, voice, SPEECH_STALL_SECONDS * 2 / 3)
                                clips = await asyncio.to_thread(cut_turn, pcm, weights, self.rate)
                                if clips is None:
                                    log.info("segment %d: a turn of %d lines couldn't be cut cleanly; voicing them one by one",
                                             draft.seq, len(idx))
                                break
                            except asyncio.CancelledError:
                                raise
                            except Exception as exc:
                                why = "no audio yet" if isinstance(exc, TimeoutError) else str(exc)
                                log.warning("speech for segment %d lines %d-%d: %s", draft.seq, idx[0], idx[-1], why)
                        if clips is not None and other is not None:
                            for n, (_, asides) in enumerate(split):      # the other host's reactions, under each line
                                if not asides:
                                    continue
                                under = await asyncio.gather(*(self._collect_speech(
                                    Line(speaker=other.name, text=words, style=ASIDE_NOTE), [other],
                                    SPEECH_STALL_SECONDS * 2 / 3) for _, words in asides), return_exceptions=True)
                                got = [(where, p) for (where, _), p in zip(asides, under) if isinstance(p, bytes) and p]
                                if got:
                                    clips[n] = await asyncio.to_thread(lay_under, clips[n], got, self.rate)
                if clips is None:
                    await asyncio.gather(*(fetch(i) for i in idx))
                    return
                joined.update(idx[1:])
                for i, clip in zip(idx, clips):
                    for at in range(0, len(clip), ASIDE_CHUNK):
                        queues[i].put_nowait(clip[at:at + ASIDE_CHUNK])
                    queues[i].put_nowait(None)

            async def fetch_run(idx: list[int]) -> None:
                try:
                    await fetch_turn(idx)
                except asyncio.CancelledError:
                    raise
                except Exception:        # nothing of the turn has been pushed yet: start over, line by line
                    log.exception("segment %d: voicing lines %d-%d as a turn failed; voicing them one by one",
                                  draft.seq, idx[0], idx[-1])
                    joined.difference_update(idx)
                    await asyncio.gather(*(fetch(i) for i in idx))

            if self.settings.speech_by_turn:
                waiting = draft.interrupt is not None or self.room.clock.ahead_s() < 1.0
                turns = self._turns(draft.lines, waiting)
            else:
                turns = [[i] for i in range(len(draft.lines))]
            tasks = [asyncio.create_task(fetch_run(t) if len(t) > 1 else fetch(t[0])) for t in turns]
            try:
                tight = self.settings.tight_handovers
                for i in range(len(draft.lines)):
                    if i and i not in joined:        # inside a turn the pause is already in the audio
                        pause = handover_gap(draft.lines[i - 1], draft.lines[i]) if tight else LINE_GAP_SECONDS
                        gap = b"\x00\x00" * int(pause * self.rate)
                        self.room.push_audio(draft.seq, gap)
                        samples += len(gap) // 2
                    draft.line_starts.append(samples)
                    self.room.publish({"type": "line", "seq": draft.seq, "idx": i, "at": samples})
                    line_at = samples
                    voiced = bytearray()      # this line's audio, to find where the voice is in it
                    carry = b""
                    trim: EdgeTrim | None = None
                    # Levelling: the gain this speaker earned from their earlier lines, fixed for
                    # the whole line; what this line sounded like as it came is kept to learn from.
                    speaker = draft.lines[i].speaker
                    gain = self.levels.gain(speaker) if self.settings.live_level else 1.0
                    as_came = bytearray()

                    def play(data: bytes) -> None:
                        nonlocal samples
                        if data:
                            as_came.extend(data)
                            data = VoiceLevel.apply(data, gain)
                            self.room.push_audio(draft.seq, data)
                            voiced.extend(data)
                            samples += len(data) // 2
                    while True:
                        # fetch() has its own stall checks and retries; this only guards against
                        # waiting forever (longer than all of a line's tries could take)
                        chunk = await asyncio.wait_for(queues[i].get(), SPEECH_STALL_SECONDS * (LINE_TRIES + 1))
                        if chunk is None:
                            if trim is not None:
                                play(trim.finish())
                            break
                        if isinstance(chunk, Exception):
                            raise chunk
                        if self._stopped:
                            return False
                        if not samples and not carry and trim is None:
                            lag = time.monotonic() - started
                            self.speech_lag_s = 0.5 * self.speech_lag_s + 0.5 * lag
                            log.info("segment %d speech started after %.1fs", draft.seq, lag)
                        if trim is None and tight:
                            # the silence at each end of the line comes off, except where the line
                            # carries on a turn voiced whole: there the pause is the speaker's own
                            trim = EdgeTrim(self.rate, lead=i not in joined, tail=(i + 1) not in joined)
                        data = carry + chunk
                        cut = len(data) - (len(data) % 2)  # keep 16-bit samples whole
                        carry = data[cut:]
                        if cut:
                            play(trim.feed(data[:cut]) if trim is not None else data[:cut])
                    if self.settings.live_level and as_came:
                        self.levels.learn(speaker, bytes(as_came), self.rate)
                        db = round(20 * math.log10(self.levels.gain(speaker)))
                        if db != self._level_logged.get(speaker, 0):
                            self._level_logged[speaker] = db
                            log.info("segment %d: %s's next lines levelled %+d dB", draft.seq, speaker, db)
                    # The line is all here (usually well before it has played): say where the
                    # voice is in it, so the captions can pace their words by it.
                    try:
                        spans = [[a + line_at, b + line_at] for a, b in voiced_spans(bytes(voiced), self.rate)]
                    except Exception:
                        log.exception("segment %d line %d: couldn't find the voice", draft.seq, i)
                        spans = []
                    draft.line_spans.append(spans)
                    if spans:
                        self.room.publish({"type": "line_marks", "seq": draft.seq, "idx": i, "spans": spans})
                return True
            finally:
                for t in tasks:
                    t.cancel()

        try:
            for attempt in range(self.speech_retries + 1):
                try:
                    if not await stream_once():
                        return
                    break
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    # Only a segment nobody has heard any of can start over.
                    if samples or attempt == self.speech_retries:
                        raise
                    log.warning("speech for segment %d failed before any audio (%s); trying again", draft.seq, exc)
        except asyncio.CancelledError:
            cancelled = True  # an interruption: what was voiced stays; the room rewinds it
            raise
        except Exception as exc:
            reason = f"no audio for {SPEECH_STALL_SECONDS:.0f}s" if isinstance(exc, TimeoutError) else str(exc)
            log.exception("speech failed for segment %d: %s", draft.seq, reason)
            self.room.publish({
                "type": "error", "fatal": False,
                "message": f"Segment {draft.seq} couldn't be voiced ({reason}). Skipping ahead.",
            })
            self._revert(draft)
            if draft.final:
                self._play_close()
        finally:
            draft.samples = samples
            if draft.final and samples and not cancelled:
                self.signed_off = True
            self._unsent_chars = 0
            self._voicing_end = 0  # the segment's real end is in the clock now
            self.room.publish({"type": "segment_end", "seq": draft.seq, "samples": samples})
            if samples and draft.lines and not cancelled:
                seconds = samples / self.rate
                words = _spoken_words(draft.lines)
                keep = 0.7 if self._rate_measured else 0.0  # the first measurement beats any guess
                self.sec_per_line = min(25.0, max(2.0, keep * self.sec_per_line + (1 - keep) * seconds / len(draft.lines)))
                self.words_per_sec = min(4.0, max(1.5, keep * self.words_per_sec + (1 - keep) * words / seconds))
                self._rate_measured = True
            self._refresh_etas()

    # ---- interruptions ---------------------------------------------------------------

    async def _handle_interrupt(self) -> None:
        """Stop, rewind to what the listener heard, react, answer, and carry on."""
        it = self._interrupt
        assert it is not None and self.plan is not None
        await self._settle()
        if self._stopped:
            return
        self._truncate(it)
        self._play_stinger(it)
        replan = asyncio.create_task(self._replan(it)) if it.kind == "steer" else None
        draft: Draft | None = None
        try:
            draft = await self._start_interjection(it)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("couldn't answer the interruption; carrying on")
        new_beats: list[Beat] | None = None
        if replan is not None:
            try:
                new_beats = await replan
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("couldn't re-plan after a steer; moving on instead")
        if self._stopped:
            return
        if draft is not None:
            draft.branch = "detour"
            draft.interrupt = {"kind": it.kind, "text": it.text}
            draft.segment.beat_complete = False
            self._commit(draft)
            self._announce(draft)
        self._apply_interrupt(it, new_beats)
        self._interrupt = None
        self._refresh_etas()
        self._pending = self._start_writing()   # the show carries on while the answer plays
        if draft is not None:
            self._speaking = asyncio.create_task(self._speak(draft))
            await asyncio.wait([self._speaking])
            self._speaking = None

    async def _settle(self) -> None:
        """Wait for the cancelled writer and voice to actually stop."""
        tasks = [t for t in (self._speaking, self._pending) if t is not None]
        for t in tasks:
            if not t.done():
                t.cancel()
        if tasks:
            await asyncio.wait(tasks)
        for t in tasks:
            if not t.cancelled():
                t.exception()  # a draft nobody will use; don't warn about it
        self._speaking = self._pending = None

    def _truncate(self, it: Interrupt) -> None:
        """Rewind to the moment the listener cut in: segments after it were voiced but
        never heard, so their lines, call-ins, context and style changes go back to
        waiting, and the segment they were in stops where they stopped hearing it."""
        clock = self.room.clock
        clock.tick()
        at = max(0, min(int(it.at), clock.audio_end))
        it.at = at
        gone = [d for d in self._voiced if d.start >= at]
        kept = [d for d in self._voiced if d.start < at]
        if gone:
            first = min(gone, key=lambda d: d.seq)
            for d in sorted(gone, key=lambda d: d.seq, reverse=True):
                self._revert(d)
            self.beat, self.beat_lines = first.beat, first.prev_beat_lines
            del self.transcript[first.transcript_len:]
            self.seq = first.seq - 1
            self._beat_starts = {b: s for b, s in self._beat_starts.items() if s < at}
        cut: dict | None = None
        last = kept[-1] if kept else None
        if last is not None:
            length = last.samples if last.samples else max(1, at - last.start)
            if at < last.start + length:  # they were in the middle of it
                heard = _lines_heard(last.lines, (at - last.start) / length, last.line_starts, at - last.start)
                if heard < len(last.lines):
                    del self.transcript[last.transcript_len + heard:]
                    last.lines = last.lines[:heard]
                    last.line_starts = last.line_starts[:heard]
                spoken = " ".join(ln.text for ln in last.lines)
                for c in self.comments.values():  # a call-in its unheard lines would have read out
                    if c.seq == last.seq and c.status in {"on_deck", "declined"} and c.name not in spoken:
                        c.status, c.seq = "queued", None
                        self._publish_comment(c)
                self.beat, self.beat_lines = last.beat, last.prev_beat_lines + len(last.lines)
                last.advanced = False
                last.samples = at - last.start
                cut = {"seq": last.seq, "lines": [ln.model_dump() for ln in last.lines], "samples": last.samples,
                       "line_starts": list(last.line_starts)}
            it.cut_line = last.lines[-1].text if last.lines else ""
        self._voiced = kept
        self._chapter = last.beat if last is not None else None
        self._unsent_chars = 0
        self._voicing_end = 0
        self.room.truncate(at, keep_seq=self.seq, cut=cut)
        log.info("interrupted (%s) at %.1fs; %d unheard segments dropped", it.kind, at / self.rate, len(gone))

    def _play_stinger(self, it: Interrupt) -> None:
        """A pre-voiced reaction ("Ooh, good question.") at once, while the answer is written."""
        options = self.stingers.get(it.kind)
        if not options or self.plan is None:
            return
        line, pcm = random.choice(options)
        d = Draft(
            segment=SegmentDraft(lines=[line]), offered_comments=frozenset(), offered_context=frozenset(),
            style_rev=self.style_acked, must_end=False, hearts=0, branch="detour",
            interrupt={"kind": it.kind, "text": it.text},
        )
        self.seq += 1
        d.seq, d.beat, d.start, d.lines = self.seq, min(self.beat, len(self.plan.beats) - 1), self.room.clock.audio_end, [line]
        d.transcript_len, d.prev_beat_lines = len(self.transcript), self.beat_lines
        self.transcript.append(line)
        self._voiced = [*self._voiced, d][-VOICED_KEPT:]
        self._announce(d)
        d.line_starts = [0]
        self.room.publish({"type": "line", "seq": d.seq, "idx": 0, "at": 0})
        # a beat first: the host was cut off, then reacts. Run together it sounds like a splice.
        pcm = b"\x00\x00" * int(STINGER_BEAT_SECONDS * self.rate) + pcm
        self.room.push_audio(d.seq, pcm)
        d.samples = len(pcm) // 2
        self.room.publish({"type": "segment_end", "seq": d.seq, "samples": d.samples})

    def _start_interjection(self, it: Interrupt) -> asyncio.Task[Draft]:
        """A short answer, written with the urgency (and the smaller budget) of a reply."""
        ctx, _, _, _ = self._context()
        ctx = ctx.model_copy(update={
            "comments": [], "context_now": [], "context_chapter": [], "style_change": None, "hearts": 0,
            "must_end": False, "bridge": None,
            "interjection": InterruptNote(kind=it.kind, text=it.text, cut_line=it.cut_line),
            "lines_wanted": INTERJECTION_LINES[it.kind],
            "words_wanted": round(INTERJECTION_SECONDS[it.kind] * self.words_per_sec),
        })
        context = [x.model_copy() for x in sorted(self.context.values(), key=lambda x: x.id) if x.status != "dropped"]
        return asyncio.create_task(self._write(
            ctx, self.style, self.style_rev, context, frozenset(), frozenset(), 0,
            thinking=self.settings.interjection_thinking_level,
        ))

    async def _replan(self, it: Interrupt) -> list[Beat]:
        assert self.plan is not None
        minutes_left = max(1.0, self.req.minutes - self._elapsed_minutes())
        return await asyncio.wait_for(self.gemini.replan(
            self.req, self.plan, self.source, self.style, list(self.transcript), minutes_left, it.text,
            min(self.beat, len(self.plan.beats) - 1),
        ), PLAN_TIMEOUT_SECONDS)

    def _apply_interrupt(self, it: Interrupt, new_beats: list[Beat] | None) -> None:
        """What the interruption does to the plan: more time here, skip ahead, or new beats.
        The episode's total length stays the same: time moves between beats."""
        changed = False
        if it.kind == "deeper":
            self._extend_current_beat(DEEPER_MINUTES)
            changed = True
        elif it.kind == "move_on":
            changed = self._end_current_beat()
        elif it.kind == "steer":
            if new_beats:
                self._steer_to(new_beats)
                changed = True
            else:
                changed = self._end_current_beat()
        self._bridge = InterruptNote(kind=it.kind, text=it.text)
        if changed:
            self._publish_plan()

    def _extend_current_beat(self, minutes: float) -> None:
        assert self.plan is not None
        beats = self.plan.beats
        i = min(self.beat, len(beats) - 1)
        later = beats[i + 1:]
        total = sum(b.minutes for b in later)
        beats[i].minutes += minutes
        if later and total > 0:
            take = min(minutes, max(0.0, total - 0.3 * len(later)))
            for b in later:
                b.minutes = max(0.3, b.minutes - take * b.minutes / total)

    def _end_current_beat(self) -> bool:
        """Move on now: the current beat's unused time goes to the beats after it."""
        assert self.plan is not None
        beats = self.plan.beats
        i = min(self.beat, len(beats) - 1)
        if i >= len(beats) - 1:
            return False  # nothing to move on to: the writers wrap up as usual
        spare = max(0.0, self._beat_minutes_left())
        beats[i].minutes = max(0.1, beats[i].minutes - spare)
        later = beats[i + 1:]
        total = sum(b.minutes for b in later) or float(len(later))
        for b in later:
            b.minutes += spare * (b.minutes or 1.0) / total
        self.beat, self.beat_lines = i + 1, 0
        return True

    def _steer_to(self, new_beats: list[Beat]) -> None:
        """The rest of the episode follows the new direction, in the time that's left."""
        assert self.plan is not None
        beats = self.plan.beats
        i = min(self.beat, len(beats) - 1)
        beats[i].minutes = max(0.1, beats[i].minutes - max(0.0, self._beat_minutes_left()))
        left = max(1.0, self.req.minutes - self._elapsed_minutes())
        total = sum(max(0.1, b.minutes) for b in new_beats)
        for b in new_beats:
            b.minutes = max(0.1, b.minutes) * left / total
        self.plan.beats = beats[: i + 1] + new_beats
        self.beat, self.beat_lines = i + 1, 0

    def _publish_plan(self) -> None:
        assert self.plan is not None
        self.room.publish({"type": "plan", **self.plan.model_dump(exclude={"cold_open", "reactions", "opener"})})

    async def _voice_stingers(self) -> None:
        """Voice the plan's reactions once the cold open is on its way, so one can play
        the instant the producer interrupts. A few seconds of TTS per show."""
        await asyncio.sleep(self.settings.stinger_delay_seconds)
        assert self.plan is not None
        for r in self.plan.reactions:
            if self._stopped:
                return
            line = Line(speaker=r.speaker, text=r.text)
            try:
                pcm = await asyncio.wait_for(_collect(self.gemini.stream_speech([line], self.plan.hosts)),
                                             SPEECH_STALL_SECONDS * 2)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("couldn't voice a reaction: %s", exc)
                continue
            pcm = pcm[: len(pcm) - len(pcm) % 2]
            if pcm:
                self.stingers.setdefault(r.kind, []).append((line, pcm))

    def _revert(self, draft: Draft) -> None:
        """Nobody heard this segment: give its call-ins, context and restyle another chance."""
        for c in self.comments.values():
            if c.seq == draft.seq and c.status in {"on_deck", "declined"}:
                # one promised earlier is still owed; any other was never heard at all
                c.status, c.seq = ("promised" if c.promised_seq and c.promised_seq != draft.seq else "queued"), None
                self._publish_comment(c)
            elif c.promised_seq == draft.seq and c.status == "promised":
                c.status, c.promised_seq = "queued", None   # nobody heard the promise either
                self._publish_comment(c)
        for x in self.context.values():
            if x.used_seq == draft.seq:
                x.status, x.used_seq = "pending", None
                self._publish_context(x)
        self.style_acked = draft.prev_style_acked
        self.hearts_since += draft.hearts

    # ---- promises and research ------------------------------------------------------

    def _sounds_deferred(self, draft: Draft, c: Comment) -> bool:
        """The hosts said they'd come back to this call-in ("we'll get to that in a
        second"): the lines from where they name the caller, or the whole segment if
        they never do."""
        lines = [VOCAL_TAG.sub("", ln.text) for ln in draft.segment.lines]
        first = (c.name.split() or [""])[0].casefold()
        at = next((i for i, text in enumerate(lines) if first and first in text.casefold()), None)
        window = lines if at is None else lines[at:at + 3]
        return any(PROMISE.search(text) for text in window)

    def _lookups_left(self) -> int:
        if not self.req.research:
            return 0
        return max(0, self.settings.research_max_per_show - self._lookups)

    def _research_thin_beats(self) -> None:
        """Look up, in the background, what the planner said the source lacks for
        later chapters, so it's in by the time they come round."""
        assert self.plan is not None
        if not self.req.research:
            return
        started = 0
        for i, beat in enumerate(self.plan.beats):
            if i == 0 or not beat.research.strip():
                continue
            if started >= self.settings.research_max_beats or not self._lookups_left():
                break
            self._start_research(beat.research.strip()[:200], beat=i)
            started += 1

    def _start_research(self, query: str, *, comment: Comment | None = None, beat: int | None = None) -> None:
        self._lookups += 1
        if comment is not None:
            comment.research = "pending"
            self._publish_comment(comment)
        task = asyncio.create_task(self._research(query, comment, beat))
        self._research_tasks.add(task)
        task.add_done_callback(self._research_tasks.discard)

    async def _research(self, query: str, comment: Comment | None, beat: int | None) -> None:
        assert self.plan is not None
        started = time.monotonic()
        try:
            found = await asyncio.wait_for(
                self.gemini.research(query, show=f"{self.plan.title}. {self.plan.tagline}",
                                     asked_by=comment.name if comment else "", language=self.req.language),
                self.settings.research_timeout_seconds,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("research for %r failed after %.0fs: %s", query, time.monotonic() - started, exc)
            if comment is not None and comment.research == "pending":
                comment.research = "failed"
                self._publish_comment(comment)
                self.room.wake.set()
            return
        log.info("research for %r came back in %.1fs, %d sources", query, time.monotonic() - started,
                 len(found.sources))
        item = ContextItem(
            kind="research", name=query[:120], text=found.text, when="now", cite=self.req.cite,
            added_by="the research desk", for_beat=beat, comment_id=comment.id if comment else None,
            sources=found.sources, queries=found.queries, search_suggestions=found.suggestions,
        )
        self.add_context(item)            # numbers it, publishes it and wakes the loop
        if comment is not None:
            comment.research, comment.research_id = "ready", item.id
            self._publish_comment(comment)

    # ---- events -------------------------------------------------------------------

    def _publish_comment(self, c: Comment) -> None:
        self.room.publish({"type": "comment", **c.public()})

    def _publish_context(self, x: ContextItem) -> None:
        self.room.publish({"type": "context", **x.public()})

"""Audio kept by a live room: the MP3 being built, and a short window of raw PCM.

The MP3 is encoded as audio arrives, so a show is downloadable mid-show and
there is no long encode at the end. Raw PCM is only kept from shortly behind the
live edge onwards, for late joiners and reconnects; a 30-minute show would
otherwise hold 86 MB of samples in memory.
"""
from __future__ import annotations

from collections import deque

import lameenc


class Mp3Writer:
    def __init__(self, rate: int, kbps: int):
        self._enc = lameenc.Encoder()
        self._enc.set_bit_rate(kbps)
        self._enc.set_in_sample_rate(rate)
        self._enc.set_channels(1)
        self._enc.set_quality(5)
        self._parts: list[bytes] = []
        self._finished: bytes | None = None

    def feed(self, pcm: bytes) -> None:
        if self._finished is None and pcm:
            out = self._enc.encode(pcm)
            if out:
                self._parts.append(bytes(out))

    def snapshot(self) -> bytes:
        """Everything encoded so far. A valid MP3, minus the last few milliseconds."""
        return self._finished if self._finished is not None else b"".join(self._parts)

    def finish(self) -> bytes:
        if self._finished is None:
            tail = self._enc.flush()
            if tail:
                self._parts.append(bytes(tail))
            self._finished = b"".join(self._parts)
            self._parts = []
        return self._finished


class PcmWindow:
    """(start_sample, seq, pcm) chunks in timeline order, trimmed from the front."""

    def __init__(self) -> None:
        self._chunks: deque[tuple[int, int, bytes]] = deque()

    def add(self, start: int, seq: int, pcm: bytes) -> None:
        self._chunks.append((start, seq, pcm))

    @property
    def start(self) -> int | None:
        return self._chunks[0][0] if self._chunks else None

    def since(self, sample: int) -> list[tuple[int, int, bytes]]:
        """Chunks covering [sample, end), the first one cut to start exactly at sample."""
        out = []
        for start, seq, pcm in self._chunks:
            end = start + len(pcm) // 2
            if end <= sample:
                continue
            if start < sample:
                pcm = pcm[(sample - start) * 2:]
                start = sample
            out.append((start, seq, pcm))
        return out

    def truncate(self, at: int) -> None:
        """Forget everything from `at` on: audio that was voiced but never heard,
        because the listener interrupted the show there."""
        while self._chunks:
            start, seq, pcm = self._chunks[-1]
            if start >= at:
                self._chunks.pop()
                continue
            end = start + len(pcm) // 2
            if end > at:
                self._chunks[-1] = (start, seq, pcm[: (at - start) * 2])
            break

    def read(self, start: int, end: int) -> bytes:
        """The audio from `start` up to `end`, as far as it is still held."""
        out = bytearray()
        for at, _, pcm in self.since(start):
            if at >= end:
                break
            out += pcm[: (min(at + len(pcm) // 2, end) - at) * 2]
        return bytes(out)

    def fade_out(self, start: int, end: int) -> None:
        """Bring the audio from `start` down to silence at `end`: a voice cut off there lets
        go instead of stopping dead."""
        import numpy as np

        span = end - start
        if span <= 0:
            return
        for i, (at, seq, pcm) in enumerate(self._chunks):
            a, b = max(at, start), min(at + len(pcm) // 2, end)
            if a >= b:
                continue
            x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
            x[a - at: b - at] *= 1.0 - (np.arange(a, b, dtype=np.float32) - start) / span
            self._chunks[i] = (at, seq, x.astype("<i2").tobytes())

    def trim(self, before: int) -> None:
        while self._chunks:
            start, _, pcm = self._chunks[0]
            if start + len(pcm) // 2 > before:
                break
            self._chunks.popleft()


# ---- where the voice is ------------------------------------------------------------------

SPAN_FRAME_S = 0.02        # loudness is measured 20 ms at a time
SPAN_MIN_GAP_S = 0.16      # a quieter stretch shorter than this is part of the speech around it
SPAN_MIN_S = 0.06          # a blip shorter than this isn't speech


def voiced_spans(pcm: bytes, rate: int) -> list[list[int]]:
    """Where there is voice in a clip of 16-bit mono PCM: [[first sample, last sample], ...].

    A line voiced on its own starts and ends with a little silence and pauses at its commas
    and full stops. The captions light words by how much of the *voice* has gone by, not how
    much time, so they wait through a pause instead of running ahead (static/js/live/pace.js).
    """
    import numpy as np

    x = np.frombuffer(pcm[: len(pcm) - (len(pcm) % 2)], dtype="<i2").astype(np.float32)
    frame = max(1, int(SPAN_FRAME_S * rate))
    n = len(x) // frame
    if n == 0:
        return []
    rms = np.sqrt((x[: n * frame].reshape(n, frame) ** 2).mean(axis=1))
    peak = float(rms.max())
    if peak < 60:              # silence all the way through
        return []
    loud = rms > max(peak * 0.06, 90.0)
    spans: list[list[int]] = []
    start = None
    for i, on in enumerate(loud):
        if on and start is None:
            start = i
        elif not on and start is not None:
            spans.append([start, i])
            start = None
    if start is not None:
        spans.append([start, n])
    merged: list[list[int]] = []
    gap = SPAN_MIN_GAP_S / SPAN_FRAME_S
    for a, b in spans:
        if merged and a - merged[-1][1] < gap:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    keep = [[a * frame, b * frame] for a, b in merged if (b - a) * SPAN_FRAME_S >= SPAN_MIN_S]
    return keep


# ---- the silence around a line ------------------------------------------------------------

EDGE_LEVEL = 300           # a sample louder than this is voice (16-bit)
EDGE_LEAD_S = 0.04         # of the silence before a line, this much is kept
EDGE_TAIL_S = 0.06         # and this much after it


class EdgeTrim:
    """Takes the silence off the front and back of a line as its audio streams in.

    The speech engine puts a quarter to half a second of silence at each end of every line.
    Laid end to end that is 0.5 to 1 s of dead air at every change of speaker, which is what
    makes two hosts sound like they are taking turns reading. With the edges off, the gap
    between lines is whatever the show decides (show.handover_gap). Pauses inside the line
    are untouched: quiet audio is only held back until the voice returns."""

    def __init__(self, rate: int, lead: bool = True, tail: bool = True):
        self.rate, self.tail = rate, tail
        self._started = not lead
        self._held = b""

    def feed(self, pcm: bytes) -> bytes:
        """Audio to play now. Whole 16-bit samples in, whole samples out."""
        import numpy as np

        buf = self._held + pcm
        x = np.frombuffer(buf, dtype="<i2")
        loud = np.flatnonzero(np.abs(x.astype(np.int32)) > EDGE_LEVEL)
        if not len(loud):
            self._held = buf          # before the voice, or a pause inside the line: wait and see
            return b""
        first = 0 if self._started else max(0, int(loud[0]) - int(EDGE_LEAD_S * self.rate))
        self._started = True
        last = int(loud[-1]) + 1
        self._held = buf[last * 2:]
        return buf[first * 2: last * 2]

    def finish(self) -> bytes:
        """What is left when the line ends: a breath of its tail, or all of it if the tail is kept."""
        held, self._held = self._held, b""
        if not self._started:
            return held               # no voice was ever found: don't swallow the line, play it as it came
        return held[: int(EDGE_TAIL_S * self.rate) * 2] if self.tail else held


# ---- one level for every voice ------------------------------------------------------------
# Each line is its own speech call, and two Gemini voices can sit several dB apart. A rendered
# pod is levelled whole in the mixer; a live pod plays each line as it streams, so there is
# nothing whole to measure. Instead the live show learns a gain per speaker from the lines
# they have already said and applies it to their next ones: no added latency, and the first
# line of a voice plays as it came.

LEVEL_TARGET_DBFS = -18.0   # what mixer.SPEECH_RMS_DBFS levels rendered speech to
LEVEL_MAX_DB = 6.0          # never push a voice further than this either way
LEVEL_GATE_DBFS = -50.0     # quieter blocks are pauses, left out of the measurement
LEVEL_MIN_S = 0.6           # a shorter stretch of voice says too little about a speaker


def active_level(pcm: bytes, rate: int) -> tuple[float, float]:
    """(RMS of the blocks that aren't near-silent, full scale = 1; seconds of such audio)."""
    import numpy as np

    x = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / np.float32(32768.0)
    block = max(1, int(0.1 * rate))
    whole = len(x) // block * block
    if not whole:
        return 0.0, 0.0
    energy = (x[:whole].reshape(-1, block) ** 2).mean(axis=1)
    kept = energy[energy > 10 ** (LEVEL_GATE_DBFS / 10)]
    if not len(kept):
        return 0.0, 0.0
    return float(np.sqrt(kept.mean())), len(kept) * block / rate


class VoiceLevel:
    """A gain per speaker, learned from what they have said so far."""

    def __init__(self, target_dbfs: float = LEVEL_TARGET_DBFS, max_db: float = LEVEL_MAX_DB):
        self.target = 10 ** (target_dbfs / 20)
        self.limit = 10 ** (max_db / 20)
        self._rms: dict[str, float] = {}

    def gain(self, speaker: str) -> float:
        rms = self._rms.get(speaker)
        if not rms:
            return 1.0
        return min(self.limit, max(1 / self.limit, self.target / rms))

    def learn(self, speaker: str, pcm: bytes, rate: int) -> None:
        """Fold a finished line, as it came from the speech engine (before any gain), into
        what is known about the speaker. Silence and very short lines teach nothing."""
        rms, seconds = active_level(pcm, rate)
        if rms <= 0 or seconds < LEVEL_MIN_S:
            return
        old = self._rms.get(speaker)
        self._rms[speaker] = rms if old is None else 0.6 * old + 0.4 * rms

    @staticmethod
    def apply(pcm: bytes, gain: float) -> bytes:
        """The audio scaled by `gain`, clipped to 16 bits. Whole samples in, whole samples out."""
        if not pcm or abs(gain - 1.0) < 0.01:
            return pcm
        import numpy as np

        x = np.frombuffer(pcm, dtype="<i2").astype(np.float32) * np.float32(gain)
        return np.clip(x, -32768, 32767).astype("<i2").tobytes()


# ---- where to cut a host off -------------------------------------------------------------

CUT_TAIL_S = 0.05          # a breath of the pause kept after the last finished phrase


def phrase_end(pcm: bytes, rate: int) -> int | None:
    """In the last moments before an interruption (`pcm` ends where the producer cut in): how
    many samples to keep so the host stops at the end of the last phrase they finished,
    and not in the middle of a word. None if the cut is already in a pause, or no phrase
    ended in this stretch (then the caller fades the cut instead)."""
    spans = voiced_spans(pcm, rate)
    total = len(pcm) // 2
    if len(spans) < 2 or total - spans[-1][1] > int(0.1 * rate):
        return None
    return min(spans[-2][1] + int(CUT_TAIL_S * rate), spans[-1][0])


# ---- a host's turn, voiced whole, cut back into its lines --------------------------------

TURN_FIT_S = 1.0           # how far a line's end may sit from where its share of the words puts it, as one "unit" of misfit
TURN_PAUSE_BONUS = 2.0     # how much a second of pause is worth against that: lines end on the longer pauses
TURN_PACE_LIMITS = (0.45, 2.2)   # a cut line that is this much faster or slower than the turn's own pace is a bad cut


def cut_turn(pcm: bytes, weights: list[int], rate: int) -> list[bytes] | None:
    """Several lines by one host, voiced in one go, cut back into one clip per line.

    Voiced together the lines sound like one person carrying a thought; voiced apart, every
    line starts over (pitch resets, a gap at each join). But the speech stream doesn't say
    where a line ends, and the longest pauses are often inside a line. So the cuts are
    fitted: of all the pauses (voiced_spans), the ones that best match where each line should
    end by its share of the words (`weights`, the lines' spoken lengths) and that are long.
    Each cut falls in the middle of its pause, so the clips laid end to end are the original.

    None when it can't be done sensibly (too few pauses, or a line would come out absurdly
    fast or slow): the caller voices the lines one by one instead."""
    import numpy as np

    n = len(weights)
    spans = voiced_spans(pcm, rate)
    m = len(spans) - 1
    if n < 2 or m < n - 1 or min(weights) <= 0:
        return None
    voiced = np.cumsum([b - a for a, b in spans])            # voiced samples up to the end of span i
    total = float(voiced[-1])
    share = np.cumsum(weights) / float(sum(weights))
    pause = [(spans[i + 1][0] - spans[i][1]) / rate for i in range(m)]

    def cost(j: int, k: int) -> float:                        # line j ends at pause k
        off = (voiced[k] - share[j] * total) / rate
        return (off / TURN_FIT_S) ** 2 - TURN_PAUSE_BONUS * min(pause[k], 1.5)

    inf = float("inf")
    best: list[list[tuple[float, int | None]]] = [[(inf, None)] * m for _ in range(n - 1)]
    for k in range(m):
        best[0][k] = (cost(0, k), None)
    for j in range(1, n - 1):
        low: tuple[float, int | None] = (inf, None)          # the best way to end line j-1 before pause k
        for k in range(j, m):
            if best[j - 1][k - 1][0] < low[0]:
                low = (best[j - 1][k - 1][0], k - 1)
            best[j][k] = (low[0] + cost(j, k), low[1])
    k = min(range(n - 2, m), key=lambda q: best[n - 2][q][0])
    ends: list[int] = []
    for j in range(n - 2, -1, -1):
        ends.append(k)
        k = best[j][k][1]  # type: ignore[assignment]
    ends.reverse()
    # every line at a believable pace for this turn
    edges = [0, *(e + 1 for e in ends), len(spans)]
    pace = sum(weights) / total
    for j in range(n):
        said = float(sum(b - a for a, b in spans[edges[j]:edges[j + 1]]))
        if said <= 0 or not TURN_PACE_LIMITS[0] <= (weights[j] / said) / pace <= TURN_PACE_LIMITS[1]:
            return None
    cuts = [0, *((spans[e][1] + spans[e + 1][0]) // 2 for e in ends), len(pcm) // 2]
    return [pcm[a * 2: b * 2] for a, b in zip(cuts, cuts[1:])]


# ---- a reaction under someone's line -----------------------------------------------------

UNDER_LEVEL = 0.75         # a reaction's loudness next to the line it sits under (0.6 was heard as a whisper)
UNDER_REACH_S = 0.9        # how far from where it was written a reaction may move to find a break
UNDER_FADE_S = 0.012


def lay_under(main: bytes, reactions: list[tuple[float, bytes]], rate: int) -> bytes:
    """Mix short reactions ("mm-hm", "no way") under a spoken line, the way a listener in the
    room makes them: quieter than the speaker, over the top of them, at a natural break.

    Each reaction is (how far through the line's words it was written, its own PCM). It
    starts where the speaker next finishes a phrase (the end of a stretch of voice, see
    voiced_spans) within UNDER_REACH_S of that point, or failing that at the quietest moment
    nearby. The line itself is untouched: same length, same timing, unless the last reaction
    runs past its end."""
    import numpy as np

    x = np.frombuffer(main[: len(main) - (len(main) % 2)], dtype="<i2").astype(np.float32)
    spans = voiced_spans(main, rate)
    if not len(x) or not spans:
        return main
    first, last = spans[0][0], spans[-1][1]
    voice = np.concatenate([x[a:b] for a, b in spans])
    level = float(np.sqrt((voice ** 2).mean())) or 1.0
    frame = max(1, int(SPAN_FRAME_S * rate))
    reach = int(UNDER_REACH_S * rate)
    taken: list[tuple[int, int]] = []
    for where, pcm in sorted(reactions, key=lambda r: r[0]):
        own = voiced_spans(pcm, rate)
        if not own:
            continue
        r = np.frombuffer(pcm[: len(pcm) - (len(pcm) % 2)], dtype="<i2").astype(np.float32)
        r = r[max(0, own[0][0] - frame): own[-1][1] + 2 * frame].copy()
        mine = float(np.sqrt((r ** 2).mean())) or 1.0
        r *= min(2.0, UNDER_LEVEL * level / mine)
        fade = min(len(r) // 2, int(UNDER_FADE_S * rate))
        if fade:
            ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            r[:fade] *= ramp
            r[-fade:] *= ramp[::-1]
        target = first + int(min(1.0, max(0.0, where)) * (last - first))
        # where the speaker finishes a phrase, nearest to where the reaction was written
        breaks = [b for _, b in spans if abs(b - target) <= reach]
        if breaks:
            start = min(breaks, key=lambda b: abs(b - target))
        else:
            lo, hi = max(first, target - reach), min(last, target + reach)
            n = max(1, (hi - lo) // frame)
            rms = np.sqrt((x[lo: lo + n * frame].reshape(n, frame) ** 2).mean(axis=1)) if hi - lo >= frame else None
            start = lo + int(rms.argmin()) * frame if rms is not None else target
        for a, b in taken:                           # two reactions never talk over each other
            if start < b and start + len(r) > a:
                start = b + frame
        taken.append((start, start + len(r)))
        if start + len(r) > len(x):
            x = np.concatenate([x, np.zeros(start + len(r) - len(x), dtype=np.float32)])
        x[start: start + len(r)] += r
    return np.clip(x, -32768, 32767).astype("<i2").tobytes()

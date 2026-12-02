"""Is the figure the hosts are about to say really on the page they credit?

Grounded search cites real pages, but the number in the answer is the model's: a page that
says "nearly a third" can come back as "31 percent, says Reuters". Nothing here asks the
model to vouch for itself. The app opens the cited pages and looks for a sentence that
holds every figure in the claim; that sentence, copied from the page, is the evidence.

    found    every figure is in one sentence (or two neighbouring ones) of a cited page
    near     the pages were read, and no sentence holds them all: a near miss
    unread   no cited page could be opened (paywall, blocked, too slow)
    none     the claim has no figure to check

A figure matches when the page's number, rounded the way the claim rounds it, is the
claim's number: "1.2 million" is on a page that says 1,230,000; "31%" on one that says
30.8%. Years are left out (dates are said many ways), and so are figures written as words.
"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .sources import SourceError, fetch, fetched_to_text

log = logging.getLogger("podcasts.factcheck")

Status = str   # found | near | unread | none

SCALES = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "mn": 1e6,
          "billion": 1e9, "bn": 1e9, "b": 1e9, "trillion": 1e12, "tn": 1e12}

# A number, with what may follow it: a percent sign or word, and a scale ("million", "4.5bn").
# Not a figure: part of a word or code (COVID-19, 24/7, 3D, 19th), or a version (1.2.3).
_FIGURE = re.compile(
    r"(?<![\w.,/\-])"
    r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?![\d.,]\d)"
    r"(?:\s?(%|percent\b|per\s?cent\b))?"
    r"(?:\s(thousand|million|billion|trillion)\b|(k|m|mn|bn|b|tn)\b)?"
    r"(?![a-z\d/])",
    re.I,
)
# A day of the month ("November 3", "Nov. 3"): a date, not a figure.
_MONTH_BEFORE = re.compile(r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s*$", re.I)
# A sentence ends at . ! or ? and a space, or at a line break.
_SENTENCE = re.compile(r"(?<=[.!?])[\"”’)]*\s+|\n+")
_WORD = re.compile(r"[a-z]{4,}")
_OUTLET_SKIP = {"the", "and", "news", "daily", "online", "media", "group", "inc", "ltd", "com", "org"}

MAX_PAGE_BYTES = 2 * 1024 * 1024   # read of one page (the rest is cut, not refused)
MAX_PAGE_CHARS = 300_000       # what is searched of one page
MAX_SENTENCE_CHARS = 600       # a longer "sentence" is a table or a run of navigation
QUOTE_CHARS = 320


@dataclass(frozen=True)
class Figure:
    text: str            # as written: "1.2 million", "31%"
    number: float        # 1.2
    decimals: int        # 1
    scale: float         # 1e6

    @property
    def value(self) -> float:
        return self.number * self.scale

    def matches(self, value: float) -> bool:
        """The page's value, rounded the way this figure is written, is this figure."""
        return abs(round(value / self.scale, self.decimals) - round(self.number, self.decimals)) < 1e-9


def figures(text: str, *, years: bool = False) -> list[Figure]:
    """The figures in a piece of text, in order. Plain years (1800 to 2100) are skipped
    unless `years`; a page's numbers are all kept, so a claim's year never misses."""
    out: list[Figure] = []
    for m in _FIGURE.finditer(text):
        digits, pct, word, abbr = m.group(1), m.group(2), m.group(3), m.group(4)
        clean = digits.replace(",", "")
        try:
            number = float(clean)
        except ValueError:
            continue
        scale = SCALES[(word or abbr).lower()] if (word or abbr) else 1.0
        decimals = len(clean.split(".")[1]) if "." in clean else 0
        if not years and not pct and scale == 1.0 and decimals == 0 and "," not in digits and (
                1800 <= number <= 2100 or (number <= 31 and _MONTH_BEFORE.search(text, 0, m.start()))):
            continue
        out.append(Figure(m.group(0).strip(), number, decimals, scale))
    return out


# Pages often spell small numbers out ("three in 10 adults"); claims rarely do.
_NUMBER_WORDS = {w: float(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty".split())}
_NUMBER_WORDS.update({"thirty": 30.0, "forty": 40.0, "fifty": 50.0, "sixty": 60.0, "seventy": 70.0,
                      "eighty": 80.0, "ninety": 90.0, "hundred": 100.0, "dozen": 12.0})
_NUMBER_WORD = re.compile(r"\b(" + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True)) + r")\b", re.I)


def _values(text: str) -> set[float]:
    vals = {f.value for f in figures(text, years=True)}
    return vals | {_NUMBER_WORDS[w.lower()] for w in _NUMBER_WORD.findall(text)}


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def outlet_matches(outlet: str, domain: str, title: str = "") -> bool:
    """Does a credited outlet look like this page's site? "The New York Times" on
    nytimes.com, "World Health Organization" on who.int, "Pew Research" on pewresearch.org."""
    words = [w for w in re.findall(r"[a-z0-9]+", outlet.lower()) if w not in _OUTLET_SKIP]
    if not words:
        return False
    site = domain.lower().removeprefix("www.")
    initials = "".join(w[0] for w in words)
    if len(initials) >= 2 and initials in site.split("."):
        return True
    where = f"{site} {title.lower()}"
    return any(len(w) >= 3 and w in where for w in words)


@dataclass
class Page:
    asked: str                       # the cited link (often a Google redirect)
    url: str = ""                    # where it ended up
    title: str = ""
    domain: str = ""
    sentences: list[str] = field(default_factory=list)
    values: list[set[float]] = field(default_factory=list)
    error: str = ""

    @property
    def read(self) -> bool:
        return bool(self.sentences)


def page_from_text(asked: str, url: str, title: str, text: str) -> Page:
    """Split a page into sentences and the numbers in each."""
    domain = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    sentences = [" ".join(s.split()) for s in _SENTENCE.split(text[:MAX_PAGE_CHARS])]
    sentences = [s for s in sentences if 0 < len(s) <= MAX_SENTENCE_CHARS]
    return Page(asked=asked, url=url, title=" ".join(title.split())[:200], domain=domain,
                sentences=sentences, values=[_values(s) for s in sentences])


async def read_page(url: str, *, contact: str = "", timeout: float = 8.0, transport=None) -> Page:
    """Open one cited page and read it, all within `timeout` seconds. Never raises: a page
    that can't be read says why."""
    async def read() -> Page:
        got = await fetch(url, contact=contact, transport=transport, timeout=timeout, max_bytes=MAX_PAGE_BYTES)
        title, text = await asyncio.to_thread(fetched_to_text, got)
        page = await asyncio.to_thread(page_from_text, url, got.url, title, text)
        if not page.read:
            page.error = "no text on the page"
        return page
    try:
        return await asyncio.wait_for(read(), timeout)
    except asyncio.CancelledError:
        raise
    except asyncio.TimeoutError:
        return Page(asked=url, error="too slow")
    except (SourceError, Exception) as exc:     # a bad page never stops the show
        return Page(asked=url, error=str(exc)[:160] or type(exc).__name__)


@dataclass
class Check:
    status: Status
    claim: str = ""
    figures: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)   # figures no sentence held (the best one's misses)
    quote: str = ""                                      # the page's own sentence
    url: str = ""
    domain: str = ""
    title: str = ""
    outlet_match: bool = False                           # the page is the credited outlet's

    def public(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v not in ("", [], None)} | {"status": self.status}


def check_claim(claim: str, pages: list[Page], outlet: str = "") -> Check:
    """Look for the claim's figures in the cited pages (see the module's docstring)."""
    figs = figures(claim)
    texts = list(dict.fromkeys(f.text for f in figs))
    if not figs:
        return Check("none", claim=claim)
    readable = [p for p in pages if p.read]
    if not readable:
        return Check("unread", claim=claim, figures=texts, missing=texts)
    words = _words(claim)
    best: tuple | None = None
    for page in readable:
        credited = bool(outlet) and outlet_matches(outlet, page.domain, page.title)
        for i, vals in enumerate(page.values):
            if not vals:
                continue
            for j in (i, i + 1):         # the sentence alone, then with the next one
                if j >= len(page.values):
                    break
                window = vals if j == i else vals | page.values[j]
                hit = [f for f in figs if any(f.matches(v) for v in window)]
                if not hit:
                    continue
                quote = " ".join(page.sentences[i:j + 1])
                score = (len(hit), credited, len(words & _words(quote)), -len(quote))
                if best is None or score > best[0]:
                    best = (score, hit, quote, page, credited)
    if best is None:
        return Check("near", claim=claim, figures=texts, missing=texts)
    _, hit, quote, page, credited = best
    missing = list(dict.fromkeys(f.text for f in figs if f not in hit))
    return Check("near" if missing else "found", claim=claim, figures=texts, missing=missing,
                 quote=_trim(quote), url=page.url or page.asked, domain=page.domain, title=page.title,
                 outlet_match=credited)


def _trim(quote: str) -> str:
    return quote if len(quote) <= QUOTE_CHARS else quote[:QUOTE_CHARS - 1].rsplit(" ", 1)[0] + "…"


def claim_sentences(text: str) -> list[str]:
    """A research brief's sentences that carry a figure to check."""
    return [c for c, _, _ in claim_spans(text)]


def claim_spans(text: str) -> list[tuple[str, int, int]]:
    """Each sentence of a brief that carries a figure, with where it sits in the text."""
    out, start = [], 0
    for m in re.finditer(r"(?<=[.!?])\s+|$", text):
        part = text[start:m.start()]
        sentence = " ".join(part.split())
        if sentence and figures(sentence):
            lead = len(part) - len(part.lstrip())
            out.append((sentence, start + lead, m.start()))
        start = m.end()
        if m.end() >= len(text):
            break
    return out


@dataclass
class Claim:
    text: str
    outlet: str = ""
    urls: frozenset[str] | None = None     # the pages cited for it; None = any page looked up


async def check_claims(claims: list[Claim], urls: list[str], *, contact: str = "", timeout: float = 8.0,
                       stop_early: bool = True, transport=None) -> tuple[list[Check], list[Page]]:
    """Open the pages at once and check each claim against its own cited pages as they come
    in. With `stop_early`, finish as soon as every figure is found instead of waiting for the
    slowest page; either way nothing waits past `timeout` (a hard deadline: cancelling a
    download midway isn't instant). Returns the checks and every page, read or not."""
    urls = list(dict.fromkeys(u for u in urls if u))
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout + 0.25
    tasks = {asyncio.ensure_future(read_page(u, contact=contact, timeout=timeout, transport=transport)): u
             for u in urls}
    pages: dict[str, Page] = {}

    def check(c: Claim) -> Check:
        mine = [p for u, p in pages.items() if c.urls is None or u in c.urls]
        return check_claim(c.text, mine, c.outlet)
    def settled(c: Claim, result: Check) -> bool:
        """Nothing still loading could change it: found, nothing to check, or all its pages are in."""
        return result.status in ("found", "none") or all(u in pages for u in (c.urls or urls))

    checks = [check(c) for c in claims]
    pending = set(tasks)
    while pending:
        if stop_early and all(settled(c, r) for c, r in zip(claims, checks)):
            break
        left = deadline - loop.time()
        if left <= 0:
            break
        done, pending = await asyncio.wait(pending, timeout=left, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            pages[tasks[t]] = t.result()
        # only what a new page could change: a claim already found stays found
        checks = [old if old.status in ("found", "none") else check(c) for c, old in zip(claims, checks)]
    for t in pending:
        t.cancel()
    left_behind = [Page(asked=tasks[t], error="too slow" if not stop_early else "not needed") for t in pending]
    return checks, list(pages.values()) + left_behind


def _real_addresses(pages: list[Page]) -> dict[str, Page]:
    """The pages that were read, by the link that was cited (often a Google redirect)."""
    return {p.asked: p for p in pages if p.read and p.url}


# ---- what the writers are told ---------------------------------------------------------------

def writer_tag(check: Check | None) -> str:
    """A finding's note for the writers, after its outlet in the episode's SOURCE."""
    if check is None or check.status == "none":
        return ""
    if check.status == "found":
        return f" [figure checked: it's on {check.domain}]"
    if check.status == "near":
        return (f" [FIGURE NOT ON THE CITED PAGE: {', '.join(check.missing)} — make the point without "
                f"that exact number, or leave it out]")
    return " [figure unconfirmed: the page couldn't be opened; say it was reported, not that it's settled]"


def brief_note(checks: list[Check]) -> str:
    """What the figure check adds under a research brief, for the writers. "" when nothing was checked."""
    rows = []
    for c in checks:
        said = ", ".join(c.figures)
        if c.status == "found":
            rows.append(f"- {said}: found on {c.domain}.")
        elif c.status == "near":
            rows.append(f"- {', '.join(c.missing)}: NOT on any cited page. Don't state it as an exact figure; "
                        "make the point without it.")
        elif c.status == "unread":
            rows.append(f"- {said}: the pages couldn't be opened. Say it was reported, not that it's settled.")
    return ("\n\nFIGURE CHECK (the app opened the cited pages):\n" + "\n".join(rows)) if rows else ""


def tally(checks: list[Check]) -> dict[str, int]:
    out = {"found": 0, "near": 0, "unread": 0}
    for c in checks:
        if c.status in out:
            out[c.status] += 1
    return out


def log_misses(where: str, checks: list[Check]) -> None:
    """Near misses go to the log, with the claim and the closest sentence, to spot patterns."""
    for c in checks:
        if c.status == "near":
            log.info("figure check %s: near miss %s | claim: %s | closest: %s (%s)", where, c.missing,
                     c.claim[:200], c.quote[:200] or "-", c.domain or "-")


# ---- the two places research comes in ----------------------------------------------------------

async def check_dossier(dossier, *, contact: str = "", timeout: float = 8.0, transport=None) -> dict[str, int]:
    """A voice memo's research (models.ResearchDossier), in place: each finding gets its
    check, and each source the page's real address and title once it was opened (the
    cited links are Google redirects that stop working after a while). A memo isn't
    waiting on air, so every page is read: the show notes then link to all of them."""
    if not any(figures(f.claim) for f in dossier.findings):
        return tally([])
    claims = [Claim(f.claim, f.outlet) for f in dossier.findings]
    checks, pages = await check_claims(claims, [s.url for s in dossier.sources], contact=contact, timeout=timeout,
                                       stop_early=False, transport=transport)
    real = _real_addresses(pages)
    for src in dossier.sources:
        page = real.get(src.url)
        if page is not None:
            src.url, src.domain, src.title = page.url, page.domain or src.domain, page.title or src.title
    for f, c in zip(dossier.findings, checks):
        f.check = c.public()
    log_misses("memo", checks)
    return tally(checks)


async def check_brief(text: str, sources: list[dict], *, citations: list[dict] | None = None, contact: str = "",
                      timeout: float = 6.0, transport=None) -> list[Check]:
    """A live lookup's brief: each sentence with a figure, looked for on the pages cited for
    that sentence (any of the lookup's pages when the answer didn't say). Done as soon as
    every figure is found: the hosts are waiting."""
    spans = claim_spans(text)
    if not spans:
        return []
    claims = []
    for sentence, start, end in spans:
        cited = frozenset(c["url"] for c in citations or [] if c["start"] < end and c["end"] > start)
        claims.append(Claim(sentence, urls=cited or None))
    if not sources:
        return [Check("unread", claim=c.text, figures=[f.text for f in figures(c.text)]) for c in claims]
    checks, pages = await check_claims(claims, [s.get("url", "") for s in sources], contact=contact,
                                       timeout=timeout, transport=transport)
    real = _real_addresses(pages)
    for src in sources:
        page = real.get(src.get("url", ""))
        if page is not None:
            src.update(url=page.url, domain=page.domain or src.get("domain", ""), title=page.title or src.get("title", ""))
    checks = [c for c in checks if c.status != "none"]
    log_misses("live", checks)
    return checks

"""Demo-day printables for Impromptu: one A5 seat-pass card per seat (the join QR), and a
two-sided A4 system-architecture sheet to laminate. Dusk style, the house fonts, PDF via
Chromium's print engine (so the QR is vector and crisp).

    python make_print.py            reads passes.txt (from tools.demo_passes) next to this file
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

import segno
from playwright.async_api import async_playwright

HERE = Path(__file__).parent
ROOT = Path(r"D:\Castro Consulting\Podcasts")
OUT = ROOT / "Impromptu - Demo day printables"
FONTS = (ROOT / "static/fonts").as_uri()
BRAND = (ROOT / "static/brand").as_uri()
SITE = "podcasts-661859853758.asia-southeast1.run.app"

GELS = ["#D9437A", "#8F7BFF", "#E0872B", "#3C9D6B", "#2F8FB5", "#C64B9A", "#E8A33C", "#6E5BD6"]


def passes() -> list[dict]:
    """Seat, url, email, password and the validity line from tools.demo_passes' output."""
    text = (HERE / "passes.txt").read_text(encoding="utf-8")
    until = re.search(r"valid until (\S+):", text).group(1)
    seats = []
    for m in re.finditer(r"Seat (\d+): (\S+)\n\s+by hand: (\S+)\s+(\S+)", text):
        seats.append({"seat": int(m.group(1)), "url": m.group(2), "email": m.group(3), "password": m.group(4), "until": until})
    return seats


def qr_svg(url: str) -> str:
    """The QR as inline SVG that scales to its CSS size (segno gives width/height but no viewBox,
    and without one the browser clips the drawing instead of scaling it). A two-module border
    plus the paper's padding makes the quiet zone scanners want."""
    svg = segno.make(url, error="m").svg_inline(scale=10, border=2, dark="#14161D", light=None)
    return re.sub(r'<svg width="(\d+)" height="(\d+)"', r'<svg viewBox="0 0 \1 \2" width="\1" height="\2"', svg, count=1)


# ---- the style -------------------------------------------------------------------------------------

CSS = f"""
@font-face {{ font-family: "Manrope"; src: url("{FONTS}/manrope-latin.woff2") format("woff2"); font-weight: 200 800; }}
@font-face {{ font-family: "Atkinson Hyperlegible Next"; src: url("{FONTS}/atkinson-next-latin.woff2") format("woff2"); font-weight: 200 800; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; }}
body {{ font-family: "Atkinson Hyperlegible Next", "Segoe UI", system-ui, sans-serif; color: #14161D; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.page {{ position: relative; overflow: hidden; page-break-after: always; break-after: page; }}
.page:last-child {{ page-break-after: auto; break-after: auto; }}
h1, h2, h3, .two {{ font-family: "Manrope", "Segoe UI", system-ui, sans-serif; margin: 0; font-weight: 500; letter-spacing: -.04em; line-height: 1.02; text-wrap: balance; }}
.two span {{ display: block; }} .two .ask {{ color: #8B91A1; }}
.eyebrow {{ font-family: "Manrope"; font-size: 3mm; font-weight: 800; letter-spacing: .12em; text-transform: uppercase; color: #737989; }}
.k {{ font-family: "Manrope"; font-size: 2.4mm; font-weight: 800; letter-spacing: .1em; text-transform: uppercase; color: #737989; }}
.dot {{ display: inline-block; width: 2.6mm; height: 2.6mm; border-radius: 50%; background: #FF3B30; vertical-align: middle; }}

/* ---- the seat card: a stage, flooded with its gel --------------------------------------------- */
.card {{ width: 148mm; height: 210mm; padding: 11mm 12mm 9mm; display: flex; flex-direction: column; gap: 4mm; color: #fff;
  background: radial-gradient(70% 60% at 80% 10%, color-mix(in oklch, var(--gel) 58%, #0A0B11), transparent 70%),
              radial-gradient(60% 50% at 15% 100%, color-mix(in oklch, var(--gel) 32%, #0A0B11), transparent 70%), #0B0C11; }}
.card::before {{ content: ""; position: absolute; inset: 0; pointer-events: none; opacity: .26;
  background: radial-gradient(circle, rgba(255,255,255,.6) .22mm, transparent .36mm) 0 0 / 3mm 3mm;
  -webkit-mask-image: radial-gradient(75% 60% at 75% 20%, #000, transparent); mask-image: radial-gradient(75% 60% at 75% 20%, #000, transparent); }}
.card > * {{ position: relative; }}
.card .top {{ display: flex; align-items: center; justify-content: space-between; }}
.card .top img {{ height: 11mm; width: auto; }}
.card .seat {{ font-family: "Manrope"; font-size: 3.2mm; font-weight: 800; letter-spacing: .12em; text-transform: uppercase; color: rgba(255,255,255,.7);
  border: .4mm solid rgba(255,255,255,.35); border-radius: 99mm; padding: 1.8mm 4mm; }}
.card .two {{ font-size: 11mm; color: #fff; margin-top: 1mm; }}
.card .two .ask {{ color: rgba(255,255,255,.55); }}
.card .paper {{ margin: 2mm auto 0; width: 78mm; padding: 5mm; border-radius: 7mm; background: #fff; display: flex; flex-direction: column; align-items: center; gap: 3.5mm;
  box-shadow: 0 10mm 16mm -10mm rgba(0,0,0,.8); }}
.card .paper svg {{ width: 68mm; height: 68mm; display: block; }}
.card .paper .url {{ font-family: "Manrope"; font-size: 2.4mm; font-weight: 700; color: #535968; letter-spacing: .02em; }}
.card .steps {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 3mm; margin-top: 2mm; }}
.card .step {{ display: flex; flex-direction: column; gap: 1.2mm; }}
.card .step .n {{ font-family: "Manrope"; font-size: 6mm; font-weight: 500; letter-spacing: -.04em; color: rgba(255,255,255,.55); line-height: 1; }}
.card .step b {{ font-family: "Manrope"; font-size: 3.3mm; font-weight: 700; letter-spacing: -.01em; }}
.card .step span {{ font-size: 2.6mm; line-height: 1.35; color: rgba(255,255,255,.72); }}
.card .foot {{ margin-top: auto; display: flex; flex-direction: column; gap: 1mm; font-size: 2.5mm; color: rgba(255,255,255,.6); line-height: 1.4; }}
.card .foot b {{ color: rgba(255,255,255,.85); font-weight: 700; }}
.card .foot code {{ font-family: "Manrope"; font-weight: 700; letter-spacing: .06em; color: #fff; }}

/* ---- the back of the seat card: the light house, the seat's gel as the accent ------------------- */
.card.back {{ color: #14161D; background: radial-gradient(70% 55% at 85% 0%, color-mix(in oklch, var(--gel) 22%, #FBFBFD), transparent 70%), #FBFBFD; }}
.card.back::before {{ content: none; }}
.card.back .seat {{ color: #535968; border-color: rgba(20,22,29,.25); }}
.card.back .two {{ font-size: 9.6mm; color: #14161D; }} .card.back .two .ask {{ color: var(--gel); }}
.card.back .lede {{ margin: 0; font-size: 3mm; line-height: 1.4; color: #535968; }}
.vs {{ display: flex; flex-direction: column; margin-top: 1mm; }}
.vhead, .vrow {{ display: grid; grid-template-columns: 17mm 1fr 1.25fr; column-gap: 3mm; align-items: start; }}
.vhead {{ font-family: "Manrope"; font-size: 2.5mm; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; color: #737989; padding-bottom: 1.4mm; border-bottom: .35mm solid #14161D; }}
.vhead .us {{ color: var(--gel); }}
.vrow {{ padding: 1.7mm 0; border-bottom: .25mm solid #E3E5EC; }}
.vrow .k {{ padding-top: .3mm; }}
.vrow p {{ margin: 0; font-size: 2.65mm; line-height: 1.35; color: #535968; }}
.vrow p.us {{ color: #14161D; }}
.try {{ margin-top: 1mm; display: flex; flex-direction: column; gap: 1.6mm; }}
.chips {{ display: flex; gap: 2mm; }}
.chips span {{ flex: 1; font-family: "Manrope"; font-size: 2.6mm; font-weight: 700; line-height: 1.3; padding: 2.2mm 2.6mm; border-radius: 3mm; background: color-mix(in oklch, var(--gel) 14%, #fff); color: #14161D; }}
.card.back .foot {{ color: #737989; }} .card.back .foot span:first-child {{ color: #535968; }}

/* ---- the architecture sheet: the light house, A4 landscape --------------------------------------- */
.sheet {{ width: 297mm; height: 210mm; padding: 11mm 13mm 9mm; display: flex; flex-direction: column; gap: 4.5mm;
  background: radial-gradient(58% 78% at 18% -14%, rgba(255,178,87,.22), transparent 70%), radial-gradient(52% 70% at 88% -10%, rgba(143,123,255,.17), transparent 70%), #FBFBFD; }}
.sheet .head {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 8mm; }}
.sheet .head img {{ height: 9mm; width: auto; }}
.sheet .two {{ font-size: 10.5mm; }}
.sheet h2 {{ font-size: 4.2mm; font-weight: 800; letter-spacing: .1em; text-transform: uppercase; color: #737989; display: flex; align-items: center; gap: 2.5mm; }}
.sheet h2 i {{ display: inline-grid; place-items: center; width: 6mm; height: 6mm; border-radius: 50%; background: #14161D; color: #fff; font-style: normal; font-size: 3.2mm; letter-spacing: 0; }}
.flow {{ display: flex; align-items: stretch; }}
.box {{ flex: 1; min-width: 0; border-radius: 4mm; background: #fff; box-shadow: 0 0 0 .3mm #E3E5EC; padding: 3.2mm 3.6mm; display: flex; flex-direction: column; gap: 1mm; }}
.box b {{ font-family: "Manrope"; font-size: 3.7mm; font-weight: 700; letter-spacing: -.01em; }}
.box span {{ font-size: 2.75mm; line-height: 1.35; color: #535968; }}
.box.dark {{ background: #14161D; color: #fff; box-shadow: none; }} .box.dark span {{ color: rgba(255,255,255,.74); }} .box.dark .k {{ color: rgba(255,255,255,.55); }}
.box.gel {{ background: #8F7BFF; color: #fff; box-shadow: none; }} .box.gel span {{ color: rgba(255,255,255,.88); }} .box.gel .k {{ color: rgba(255,255,255,.72); }}
.arr {{ flex: 0 0 7mm; display: grid; place-items: center; color: #8B91A1; font-size: 5mm; }}
.lane {{ display: flex; flex-direction: column; gap: 1.6mm; }}
.seg {{ display: flex; gap: 1.5mm; align-items: center; }}
.seg i {{ height: 7.5mm; border-radius: 2mm; display: grid; place-items: center; font-style: normal; font-family: "Manrope"; font-size: 2.7mm; font-weight: 700; color: #fff; padding: 0 2mm; white-space: nowrap; }}
.grid {{ display: grid; gap: 3mm; }}
.tile {{ border-radius: 4mm; background: #F3F4F8; padding: 3mm 3.6mm; display: flex; flex-direction: column; gap: .8mm; }}
.tile b {{ font-family: "Manrope"; font-size: 3.6mm; font-weight: 700; letter-spacing: -.01em; }} .tile span {{ font-size: 2.7mm; line-height: 1.35; color: #535968; }}
.sheet .foot {{ margin-top: auto; display: flex; align-items: center; justify-content: space-between; gap: 5mm; font-family: "Manrope"; font-size: 3mm; font-weight: 700; color: #737989; }}
.sheet .foot .l {{ display: flex; align-items: center; gap: 2.5mm; }}
.cols {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6mm; }}
.num {{ display: flex; gap: 3mm; }} .num .tile {{ flex: 1; background: #fff; box-shadow: 0 0 0 .3mm #E3E5EC; }}
.num b {{ font-size: 8mm; font-weight: 500; letter-spacing: -.04em; font-variant-numeric: tabular-nums; }}

/* ---- side B: the diagram and the dollar table ----------------------------------------------------- */
.sheet.b {{ gap: 2.2mm; padding-top: 8.5mm; }}
.sheet.b .two {{ font-size: 9.4mm; }}
.sheet.b > * {{ flex: none; }}
.diagram {{ width: 271mm; height: 85mm; display: block; }}
.diagram .dk {{ font-family: "Manrope"; font-size: 19px; font-weight: 800; letter-spacing: .1em; text-transform: uppercase; }}
.diagram .dt {{ font-family: "Manrope"; font-size: 31px; font-weight: 700; letter-spacing: -.01em; }}
.diagram .ds {{ font-size: 23px; }}
.diagram .dl {{ font-family: "Manrope"; font-size: 20px; font-weight: 700; fill: #535968; }}
.costs {{ display: grid; grid-template-columns: 1fr 1fr 1fr; column-gap: 6mm; row-gap: 0; }}
.costs .row {{ display: grid; grid-template-columns: 1fr auto; column-gap: 3mm; padding: 1.5mm 0; border-top: .25mm solid #E3E5EC; align-content: start; }}
.costs .row:nth-child(-n+3) {{ border-top: 0; padding-top: 0; }}
.costs .row > div {{ display: flex; flex-direction: column; gap: .2mm; }}
.costs b {{ font-family: "Manrope"; font-size: 3.1mm; font-weight: 700; letter-spacing: -.01em; }}
.costs .row > div > span {{ font-size: 2.4mm; color: #737989; line-height: 1.3; }}
.costs .usd {{ font-family: "Manrope"; font-size: 3.8mm; font-weight: 600; letter-spacing: -.03em; font-variant-numeric: tabular-nums; white-space: nowrap; text-align: right; justify-content: center; }}
.costs p {{ grid-column: 1 / -1; margin: .5mm 0 0; font-size: 2.35mm; line-height: 1.32; color: #535968; }}
/* ---- end side B ---- */





"""

# ---- the seat card ------------------------------------------------------------------------------------

def card(s: dict, gel: str) -> str:
    host = SITE
    return f"""<section class="page card" style="--gel:{gel}">
  <div class="top"><img src="{BRAND}/impromptu-horizontal-on-dark-glow.svg" alt="Impromptu"><span class="seat">Seat {s['seat']}</span></div>
  <h1 class="two"><span>Scan. You're in.</span><span class="ask">Call in while they're on air.</span></h1>
  <div class="paper">{qr_svg(s['url'])}<span class="url">{host}</span></div>
  <div class="steps">
    <div class="step"><span class="n">1</span><b>Scan the code</b><span>Your phone is signed in as this seat. No account, no app.</span></div>
    <div class="step"><span class="n">2</span><b>Listen in</b><span>It opens on the pod on air. Tap play if it waits for you.</span></div>
    <div class="step"><span class="n">3</span><b>Call in</b><span>Type anything. The hosts say your seat's name, answer, and pick the thread back up.</span></div>
  </div>
  <div class="foot">
    <span><b>Can't scan?</b> Open <code>{host}/login</code> and sign in with <code>{s['email']}</code> and the password <code>{s['password']}</code>.</span>
    <span>This seat works until the end of {s['until']}. Several people can share it. Marc Castro &amp; Cid Ual · AI Builder Cup, Top 50</span>
  </div>
</section>"""


# The back: what a seat holder most often asks, "how is this different from NotebookLM?". The
# NotebookLM column states what Google has published about Audio Overviews (interactive mode,
# customisation, sharing) as of 2026-12; the Impromptu column states what this build does.
VERSUS = [
    ("Made", "Whole, then played. To change it, make another.",
     "Twenty seconds at a time, while you listen. It changes mid-show."),
    ("Who hears it", "You. People with the link hear the same file.",
     "A room. Everyone on the link is on one live clock, late joiners too."),
    ("Talking back", "Interactive mode: you join and ask, the hosts pause and reply. Your own overview, in English.",
     "Anyone in the room calls in from their phone. The hosts say your name, answer, and carry on; the recording is never cut."),
    ("Steering", "A focus, tone, format and length, chosen before it is made.",
     "A word in their ear, go deeper, move on, a restyle, a dropped photo or link, all while it plays."),
    ("The hosts", "The house pair, with the tone and format you pick.",
     "Hosts you cast: faces, designed voices, delivery notes, memory. Or your own voice."),
    ("Ways in", "The sources in your notebook.",
     "A prompt, a document, a link, a two-minute voice memo, a live call with a co-host, a watchlist briefing."),
    ("After", "A file in the notebook.",
     "A replay with chapters, clips and who listened; one tap starts the next episode from here."),
]


def card_back(s: dict, gel: str) -> str:
    rows = "".join(
        f'<div class="vrow"><span class="k">{k}</span><p>{a}</p><p class="us">{b}</p></div>' for k, a, b in VERSUS)
    return f"""<section class="page card back" style="--gel:{gel}">
  <div class="top"><img src="{BRAND}/impromptu-horizontal-on-light.svg" alt="Impromptu"><span class="seat">Seat {s['seat']}</span></div>
  <h1 class="two"><span>An Audio Overview is a recording.</span><span class="ask">A pod is a room that's on air.</span></h1>
  <p class="lede">NotebookLM's Audio Overviews are good. Impromptu starts where they stop: the moment you want to say something.</p>
  <div class="vs">
    <div class="vhead"><span></span><span>NotebookLM Audio Overview</span><span class="us">Impromptu pod</span></div>
    {rows}
  </div>
  <div class="try">
    <span class="k">Try it from this seat, right now</span>
    <div class="chips"><span>Ask something only you would ask</span><span>Hand the hosts a link or a photo</span><span>Press the heart, then see the stats after</span></div>
  </div>
  <div class="foot">
    <span>How a call-in lands without cutting the recording is on side A of the sheet on the table.</span>
    <span>Not affiliated with Google's NotebookLM; its features as Google describes them, December 2026. This seat works until the end of {s['until']}.</span>
  </div>
</section>"""


# ---- the architecture sheet ----------------------------------------------------------------------------

def sheet_a() -> str:
    return f"""<section class="page sheet">
  <div class="head">
    <div><span class="eyebrow">Impromptu · system architecture · side A</span>
      <h1 class="two"><span>Twenty-second segments, written one ahead.</span><span class="ask">Eight seconds of buffer is the whole trick.</span></h1></div>
    <img src="{BRAND}/impromptu-horizontal-on-light.svg" alt="Impromptu">
  </div>
  <h2><i>1</i>The segment loop: how a live show is made</h2>
  <div class="flow">
    <div class="box dark"><span class="k">Once, at go live</span><b>Planner</b><span>Gemini 3.8 Flash: title, chapters with minutes, a cold open, a pre-voiced close. The source goes into an explicit prompt cache once per show.</span></div><div class="arr">→</div>
    <div class="box gel"><span class="k">Per segment · ~20 s</span><b>Writer</b><span>Structured lines for the hosts, with the queue of call-ins, producer notes and context in front of it. Written while the previous segment plays.</span></div><div class="arr">→</div>
    <div class="box"><span class="k">Per line</span><b>Gemini TTS</b><span>Each line in its host's voice, three ahead; the engine's silence trimmed; live levelling so every voice lands at the same loudness.</span></div><div class="arr">→</div>
    <div class="box"><span class="k">The timeline</span><b>PCM frames</b><span>Each frame stamped with its segment and sample, fanned out over WebSockets. A late joiner gets exactly what they missed.</span></div><div class="arr">→</div>
    <div class="box"><span class="k">Behind the playhead</span><b>MP3 + Firestore</b><span>The recording is encoded from what was heard; segments, call-ins and context are saved as they happen.</span></div>
  </div>
  <div class="lane">
    <span class="k">What the listener's clock sees at any moment</span>
    <div class="seg"><i style="flex:36;background:#14161D">segment 3 · playing</i><i style="flex:14;background:#8B91A1">buffer ~8 s</i><i style="flex:40;background:#8F7BFF">segment 4 · being voiced</i><i style="flex:50;background:#EFF0F5;color:#14161D">segment 5 · being written, with the queue</i></div>
  </div>
  <h2><i>2</i>Call-ins and the producer: everything lands at a segment boundary</h2>
  <div class="flow">
    <div class="box"><span class="k">1 · Queue</span><b>Call-in arrives</b><span>Checked, queued, given an on-air estimate from the write time and speech latency the server measures as it runs.</span></div><div class="arr">→</div>
    <div class="box"><span class="k">2 · Draft</span><b>Next segment sees it</b><span>Up to three call-ins, context due now, a restyle. Already written? That draft is stale.</span></div><div class="arr">→</div>
    <div class="box gel"><span class="k">3 · Rewrite, if it lands</span><b>The decision</b><span>Rewrite only when it can be voiced before the listener runs out of audio; otherwise it rides the segment after. Never dead air.</span></div><div class="arr">→</div>
    <div class="box"><span class="k">4 · Promise</span><b>"We'll get to that"</b><span>A deferred call-in is kept as a promise and handed to every segment until answered; the sign-off answers what's left.</span></div>
  </div>
  <div class="flow">
    <div class="box dark"><span class="k">Creator · note</span><b>A word in their ear</b><span>Hold to talk or type. Same boundary as a call-in: the segment on air finishes, the next turns toward it. Go deeper gives the chapter time; move on skips.</span></div><div class="arr">→</div>
    <div class="box dark"><span class="k">Creator · steer</span><b>Re-plan in parallel</b><span>The planner rewrites the remaining chapters while the hosts keep talking; the new beats are taken the moment they land.</span></div><div class="arr">→</div>
    <div class="box dark"><span class="k">Creator · restyle</span><b>Style switch</b><span>The next draft is rewritten in the new style, in character; the page re-tints from the style's accent.</span></div><div class="arr">→</div>
    <div class="box dark"><span class="k">Research</span><b>Google Search grounding</b><span>A lookup runs in the background; its findings come back as cited context, and the promised call-in is answered with them.</span></div>
  </div>
  <div class="foot"><span class="l"><span class="dot"></span>Side B: the system diagram, and what it costs in dollars</span><span>{SITE}</span></div>
</section>"""


# ---- side B: the system diagram, and what it costs in dollars ---------------------------------------
#
# Prices are Google's paid-tier list prices, read from the Gemini API and Cloud Run pricing
# pages on 2026-12-01 (Flash and TTS rates are promotional through 2026-12-31 and double on
# 2027-01-01). Usage is a real 5-minute pod made on this build (7yvHz-pvFp-l: 340 s, 12
# segments, 61 lines, 857 words), with prompt sizes measured from app/prompts.py:
#   planner system 9.3k chars, writer system (cached) 15.6k chars, writer input 3.2k -> 6.5k chars
#   over the show, a segment's JSON out ~670 chars; TTS audio is 25 tokens a second.

INK, MUTE, LINE, PAPER, GEL, DARK = "#14161D", "#737989", "#C9CCD6", "#FFFFFF", "#8F7BFF", "#14161D"


def _box(x, y, w, h, title, sub="", kind="paper", k="") -> str:
    """A node: a rounded box with a kicker, a title and sub lines ("|" separates lines).
    Diagram units are 0.1 mm at the printed size."""
    fill = {"paper": PAPER, "dark": DARK, "gel": GEL, "soft": "#EEF0F6"}[kind]
    fg = "#fff" if kind in ("dark", "gel") else INK
    sub_fg = "rgba(255,255,255,.8)" if kind in ("dark", "gel") else "#535968"
    k_fg = "rgba(255,255,255,.62)" if kind in ("dark", "gel") else MUTE
    stroke = "" if kind in ("dark", "gel") else f' stroke="{LINE}" stroke-width="1.5"'
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="{fill}"{stroke}/>']
    ty = y + 30
    if k:
        out.append(f'<text x="{x + 20}" y="{ty}" class="dk" fill="{k_fg}">{k}</text>')
        ty += 28
    out.append(f'<text x="{x + 20}" y="{ty}" class="dt" fill="{fg}" data-max="{w - 36}">{title}</text>')
    for i, line in enumerate(sub.split("|") if sub else []):
        out.append(f'<text x="{x + 20}" y="{ty + 28 + i * 26}" class="ds" fill="{sub_fg}" data-max="{w - 36}">{line}</text>')
    return "".join(out)


def _arrow(x1, y1, x2, y2, label="", lx=None, ly=None, both=False, dash=False, anchor="middle") -> str:
    """A straight or elbowed connector with a label beside its middle."""
    if x1 == x2 or y1 == y2:
        d = f"M{x1},{y1} L{x2},{y2}"
    else:
        d = f"M{x1},{y1} L{(x1 + x2) / 2},{y1} L{(x1 + x2) / 2},{y2} L{x2},{y2}"
    marks = ' marker-end="url(#ah)"' + (' marker-start="url(#ah0)"' if both else "")
    dasha = ' stroke-dasharray="8 7"' if dash else ""
    out = [f'<path d="{d}" fill="none" stroke="{MUTE}" stroke-width="2.2"{dasha}{marks}/>']
    if label:
        lx = (x1 + x2) / 2 if lx is None else lx
        ly = (y1 + y2) / 2 - 8 if ly is None else ly
        for i, line in enumerate(label.split("|")):
            out.append(f'<text x="{lx}" y="{ly + i * 23}" class="dl" text-anchor="{anchor}">{line}</text>')
    return "".join(out)


def diagram() -> str:
    """The system as deployed: browsers, one Cloud Run instance, the Gemini models and the Google
    Cloud services around it. 10 units = 1 mm at the printed size (2710 x 850 = 271 x 85 mm)."""
    p = []
    a = p.append
    # ---- people (left column, 0-440) ----
    a(_box(0, 30, 440, 170, "Browsers", "Phone or laptop: no app, no install|Web Audio, WebSocket, ES modules|Creator, listeners, the room's seats", "dark", "People"))
    a(_box(0, 240, 440, 130, "Seat pass QR", "/pass/&lt;token&gt;, an HMAC of the seat:|signs the phone in, opens the pod on air", "paper", "Demo day"))
    a(_box(0, 410, 440, 130, "Co-host call", "The phone's mic, 16 kHz PCM, both ways|over one WebSocket; you can barge in", "paper", "Live"))
    a(_box(0, 580, 440, 270, "What never passes through it", "Replays: a signed URL straight to Cloud|Storage, so audio bytes skip the instance|Sign-in: Firebase's pages and tokens|Models: Google's, behind one API key|The instance holds only what is live: the|rooms, their clocks, audio behind the playhead", "soft", "Design"))
    # ---- Cloud Run (centre container, 640-1680) ----
    a(f'<rect x="640" y="0" width="1040" height="660" rx="24" fill="#F3F4F8" stroke="{LINE}" stroke-width="1.5"/>')
    a(f'<text x="665" y="36" class="dk" fill="{MUTE}">Cloud Run · service "podcasts" · asia-southeast1 (Singapore)</text>')
    a(f'<text x="665" y="72" class="dt" fill="{INK}">One instance, on purpose</text>')
    a(f'<text x="665" y="100" class="ds" fill="#535968" data-max="990">2 vCPU · 4 GiB · CPU always on · max 1, min 0 (scales to zero) · WebSockets up to 60 min</text>')
    a(_box(665, 120, 495, 140, "FastAPI + uvicorn", "One worker: the live rooms are in its memory|Auth, the credits ledger, sharing, admin, passes", "paper", "app/main.py"))
    a(_box(1185, 120, 470, 140, "ShowRoom · ShowRunner", "Planner → writer → voice, a segment ahead|The server-side live clock; the call-in queue", "gel", "app/room.py · show.py"))
    a(_box(665, 275, 495, 140, "Mixer · levelling · MP3", "Theme, stings, reactions under the speaker|PCM frames stamped &lt;seq, sample&gt; → 48 kbps", "paper", "app/audio.py · mixer.py"))
    a(_box(1185, 275, 470, 140, "Co-host bridge", "A Gemini Live session per call; the recording|is edited into an episode afterwards", "paper", "app/cohost.py"))
    a(_box(665, 430, 495, 140, "Memo · briefings · watch", "A memo heard and researched, then rendered;|watchlists checked, a pod made at your time", "paper", "app/memo.py · briefing.py"))
    a(_box(1185, 430, 470, 140, "Voices · faces · memory", "Designed voices (200 a project), persona|faces, what the hosts remember you approved", "paper", "app/voices.py · faces.py"))
    a(f'<text x="665" y="606" class="ds" fill="#535968" data-max="990">GEMINI_API_KEY and SESSION_SECRET come from Secret Manager at deploy; the image from Artifact Registry.</text>')
    a(f'<text x="665" y="634" class="ds" fill="#535968" data-max="990">Runtime service account: Firestore user, Storage object admin, Cloud Tasks enqueuer, signBlob on itself.</text>')
    # ---- Gemini (right column, 1880-2710) ----
    a(f'<rect x="1880" y="0" width="830" height="660" rx="24" fill="{DARK}"/>')
    a(f'<text x="1905" y="36" class="dk" fill="rgba(255,255,255,.62)">Gemini API · one key · paid tier</text>')
    a(f'<text x="1905" y="72" class="dt" fill="#fff">The models</text>')
    a(_box(1905, 92, 780, 96, "gemini-3.8-flash", "Planner, writer, research, memo: JSON out, a prompt cache per show", "paper", "Words"))
    a(_box(1905, 198, 780, 96, "gemini-3.8-flash-tts", "Each line in its host's voice as 24 kHz PCM; two speakers a request", "paper", "Voices"))
    a(_box(1905, 304, 780, 96, "gemini-3.8-live", "The co-host: speech in, speech out, barge-in, Search as a tool", "paper", "Co-host"))
    a(_box(1905, 410, 380, 118, "gemini-3.1-flash-image", "Persona faces: four|512-px frames a draw", "paper", "Faces"))
    a(_box(2305, 410, 380, 118, "lyria-3-clip-preview", "30-s themes, made once|and shipped as the library", "paper", "Music"))
    a(_box(1905, 540, 780, 96, "Grounding with Google Search", "Research on air, memo fact-checks, search watches: cited, named", "soft", "Tool"))
    # ---- Google Cloud services (bottom row, the full width from the instance on) ----
    for i, (t, s, k) in enumerate([
        ("Firestore", "shows, segments, call-ins, sessions,|users, the credits ledger, albums", "Documents"),
        ("Cloud Storage", "episode.mp3, sources, memo recordings,|music made for you; V4 signed URLs", "Files"),
        ("Firebase Auth", "Google or email sign-in in the browser;|the ID token becomes a session cookie", "Sign-in"),
        ("Cloud Tasks", "a scheduled briefing books one wake-up|call to /health, so nothing stays warm", "Wake"),
    ]):
        a(_box(640 + i * 523, 720, 500, 130, t, s, "paper", k))
    # ---- arrows (the gaps are 200 units wide; labels stay inside them) ----
    a(_arrow(440, 90, 640, 90, "HTTPS · JSON|WebSocket", 540, 48))
    a(_arrow(640, 160, 440, 160, "PCM frames|&lt;seq, sample&gt;", 540, 198))
    a(_arrow(440, 305, 640, 305, "303 → pod on air", 540, 345))
    a(_arrow(440, 475, 640, 475, "mic in · voice out", 540, 515, both=True))
    a(_arrow(1680, 140, 1880, 140, "generate_content|cached prompt", 1780, 98))
    a(_arrow(1880, 246, 1680, 246, "audio stream|24 kHz PCM", 1780, 284))
    a(_arrow(1680, 352, 1880, 352, "Live WebSocket", 1780, 392, both=True))
    a(_arrow(1680, 469, 1880, 469, "faces · voice design", 1780, 509))
    a(_arrow(890, 660, 890, 720, "writes as it goes", 905, 698, anchor="start"))
    a(_arrow(1413, 660, 1413, 720, "episode.mp3", 1398, 698, anchor="end"))
    a(f'<path d="M1936,720 L1936,684 L1500,684 L1500,660" fill="none" stroke="{MUTE}" stroke-width="2.2" marker-end="url(#ah)"/>')
    a('<text x="1515" y="676" class="dl" text-anchor="start">verifies ID tokens</text>')
    a(f'<path d="M2459,720 L2459,706 L1640,706 L1640,660" fill="none" stroke="{MUTE}" stroke-width="2.2" marker-end="url(#ah)"/>')
    a('<text x="2474" y="700" class="dl" text-anchor="start">/health at the hour</text>')
    a(_arrow(220, 200, 220, 240, "", dash=True))
    defs = (f'<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
            f'<path d="M0,0 L10,5 L0,10 z" fill="{MUTE}"/></marker>'
            f'<marker id="ah0" viewBox="0 0 10 10" refX="1" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
            f'<path d="M10,0 L0,5 L10,10 z" fill="{MUTE}"/></marker></defs>')
    return f'<svg class="diagram" viewBox="0 0 2710 850" xmlns="http://www.w3.org/2000/svg">{defs}{"".join(p)}</svg>'


# The dollar figures (see the note at the top of this block). Data, so the sheet and the README
# say the same thing.
COSTS = [
    ("A 5-minute live pod", "measured: 340 s of show, 12 segments, 61 lines", "$0.15",
     "voices $0.08 (8,100 audio tokens at $9 per M) · writing $0.04 (12 segments, a 3.9k-token cache hit each) · plan $0.01 · server $0.02"),
    ("One credit = one pod-minute", "what the app charges; unused minutes come back", "3¢",
     "so the 30-credit demo balance is about $0.90 of Gemini, and \"Reset to 30\" hands out 90 cents a press"),
    ("Research on", "up to 6 grounded lookups a show", "+1.4¢ a query",
     "Google Search grounding: 5,000 queries a month free, then $14 per 1,000 (the app charges +½ credit a minute)"),
    ("Co-host call, 10 minutes", "Gemini 3.8 Live, the mic open throughout", "$0.15",
     "$0.005 a minute of mic in + $0.018 a minute of the co-host talking, then a few cents to edit it (1 credit a minute)"),
    ("Voice memo → 10-minute episode", "heard, fact-checked, rendered", "$0.30",
     "the memo heard &lt; 1¢ · up to 5 searches ≤ 7¢ · the render ≈ $0.25 (10 credits)"),
    ("A 5-minute briefing", "watchlist checked, a pod made", "$0.13 + checks",
     "for 1 credit: the most under-priced thing in the app"),
    ("Original music · a face", "Lyria 3 clip · Gemini 3.1 Flash Image", "4¢ · 18¢",
     "one 30-s theme (2 credits) · four 512-px frames at $0.045 each (free to the user)"),
    ("The server, while anyone's on", "2 vCPU + 4 GiB, instance-based, Singapore", "$0.19 an hour",
     "$0.0000216 per vCPU-s + $0.0000024 per GiB-s · $0 idle · the first ≈ $5 a month free · a demo day (8 h) ≈ $1.50 · always on ≈ $140 a month"),
    ("Storage", "Firestore + Cloud Storage", "cents a month",
     "a pod is ≈ 60 document writes ($0.09 per 100,000) and ≈ 2 MB of MP3 ($0.02 per GB-month)"),
]


def sheet_b() -> str:
    rows = "".join(
        f'<div class="row"><div><b>{what}</b><span>{how}</span></div><div class="usd">{usd}</div><p>{note}</p></div>'
        for what, how, usd, note in COSTS)
    return f"""<section class="page sheet b">
  <div class="head">
    <div><span class="eyebrow">Impromptu · system architecture · side B</span>
      <h1 class="two"><span>One instance, one key, six Google services.</span><span class="ask">A five-minute pod costs about fifteen cents.</span></h1></div>
    <img src="{BRAND}/impromptu-horizontal-on-light.svg" alt="Impromptu">
  </div>
  <h2><i>3</i>The system, as deployed</h2>
  {diagram()}
  <h2><i>4</i>What it costs, in dollars (and what a credit is worth)</h2>
  <div class="costs">{rows}</div>
  <div class="foot"><span class="l"><span class="dot"></span>Prices: Google's Gemini API and Cloud Run pricing pages, paid tier, read 1 Dec 2026; Flash and TTS list prices double from 1 Jan 2027 · usage: a real 5-minute pod on this build</span><span>Marc Castro &amp; Cid Ual · AI Builder Cup, Top 50</span></div>
</section>"""


# Any SVG label wider than the box it sits in is squeezed to fit (measured with the real fonts),
# so a glyph-width difference between the preview and the print engine can't push text out.
FIT_JS = """
window.fitText = function () {
  let n = 0;
  for (const t of document.querySelectorAll('text[data-max]')) {
    const max = parseFloat(t.dataset.max);
    t.removeAttribute('textLength');
    const w = t.getComputedTextLength();
    if (w > max) { t.setAttribute('textLength', max); t.setAttribute('lengthAdjust', 'spacingAndGlyphs'); n++; }
  }
  return n;
};
document.fonts.ready.then(() => window.fitText());
"""


def doc(body: str, size: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Impromptu printables</title>
<style>@page {{ size: {size}; margin: 0; }} {CSS}</style></head><body>{body}
<script>{FIT_JS}</script></body></html>"""


async def main() -> None:
    OUT.mkdir(exist_ok=True)
    seats = passes()
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page()

        async def render(html: str, pdf: Path, png: Path | None, size: str, landscape: bool, px: tuple[int, int]) -> None:
            f = HERE / (pdf.stem + ".html")
            f.write_text(html, encoding="utf-8")
            await page.goto(f.as_uri())
            await page.evaluate("document.fonts.ready")
            await page.wait_for_timeout(300)
            squeezed = await page.evaluate("window.fitText()")
            if squeezed:
                print(f"  {pdf.name}: {squeezed} labels squeezed to fit their boxes")
            await page.pdf(path=str(pdf), format=size, landscape=landscape, print_background=True, prefer_css_page_size=True,
                           margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
            if png:
                await page.set_viewport_size({"width": px[0], "height": px[1]})
                await page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": px[0], "height": px[1]})

        # A5 portrait = 148 x 210 mm = 559 x 794 px at 96 dpi
        for s in seats:
            gel = GELS[(s["seat"] - 1) % len(GELS)]
            await render(doc(card(s, gel) + card_back(s, gel), "A5 portrait"), OUT / f"Seat {s['seat']} - join QR (A5, two sides).pdf",
                         OUT / f"Seat {s['seat']} - preview.png", "A5", False, (559, 794))
            await render(doc(card_back(s, gel), "A5 portrait"), HERE / f"seat-{s['seat']}-back.pdf",
                         OUT / f"Seat {s['seat']} - back preview.png", "A5", False, (559, 794))
            await render(doc(card(s, gel), "A5 portrait"), HERE / f"Seat {s['seat']} - join QR (A5).pdf", None, "A5", False, (559, 794))
        await render(doc("".join(card(s, g) + card_back(s, g) for s in seats for g in [GELS[(s["seat"] - 1) % len(GELS)]]), "A5 portrait"),
                     OUT / "All seats - join QRs (A5, front and back, one seat per sheet).pdf", None, "A5", False, (559, 794))
        # A4 landscape = 297 x 210 mm = 1123 x 794 px
        await render(doc(sheet_a() + sheet_b(), "A4 landscape"), OUT / "System architecture (A4 landscape, two sides).pdf",
                     None, "A4", True, (1123, 794))
        await render(doc(sheet_a(), "A4 landscape"), HERE / "side-a.pdf", OUT / "System architecture - side A preview.png", "A4", True, (1123, 794))
        await render(doc(sheet_b(), "A4 landscape"), HERE / "side-b.pdf", OUT / "System architecture - side B preview.png", "A4", True, (1123, 794))
        await browser.close()
    print("written to", OUT)


if __name__ == "__main__":
    asyncio.run(main())

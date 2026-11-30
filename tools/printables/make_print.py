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
  <div class="foot"><span class="l"><span class="dot"></span>Side B: the ending, the next episode, the cloud</span><span>{SITE}</span></div>
</section>"""


def sheet_b() -> str:
    return f"""<section class="page sheet">
  <div class="head">
    <div><span class="eyebrow">Impromptu · system architecture · side B</span>
      <h1 class="two"><span>A pod never ends mid-sentence.</span><span class="ask">And the next one starts from where it left off.</span></h1></div>
    <img src="{BRAND}/impromptu-horizontal-on-light.svg" alt="Impromptu">
  </div>
  <h2><i>3</i>The ending and the next episode</h2>
  <div class="flow">
    <div class="box"><span class="k">Sign-off</span><b>Only the close can end a show</b><span>A look back, one thing to remember, a question for the room, and what to cover next time, returned as data with the final segment.</span></div><div class="arr">→</div>
    <div class="box"><span class="k">Safety net</span><b>Pre-voiced close</b><span>If the writers or the voice fail on the final segment, a goodbye recorded at the start plays, then the theme. Every pod ends whole.</span></div><div class="arr">→</div>
    <div class="box gel"><span class="k">Continue from here</span><b>Server-side follow-on</b><span>The stored request, private notes included, plus a brief: what was covered, how it signed off, what you chose. A new hook, one line of callback, same hosts and style.</span></div><div class="arr">→</div>
    <div class="box dark"><span class="k">After the show</span><b>Replay, clips, stats</b><span>The MP3 behind the playhead becomes the replay with chapters and transcript; who listened and for how long is kept per pod.</span></div>
  </div>
  <div class="cols">
    <div>
      <h2><i>4</i>The other ways in</h2>
      <div class="grid" style="grid-template-columns:1fr 1fr">
        <div class="tile"><span class="k">Voice memo</span><b>Ramble, get an episode</b><span>Gemini hears the memo, checks the claims with Search, drafts chapters for review, then produces the pod.</span></div>
        <div class="tile"><span class="k">Co-host live</span><b>Gemini Live on the phone</b><span>A persona with a face, voice and memory talks it through with you in real time; the call is edited into an episode.</span></div>
        <div class="tile"><span class="k">Briefings</span><b>From a watchlist</b><span>Sites, links and searches checked on a schedule; a private pod made from what changed, ready at your time.</span></div>
        <div class="tile"><span class="k">Your voice</span><b>Custom voices and personas</b><span>Hosts you cast, with faces, delivery notes and memory; your own voice as a host or the opener.</span></div>
      </div>
    </div>
    <div>
      <h2><i>5</i>On Google Cloud</h2>
      <div class="grid" style="grid-template-columns:1fr 1fr 1fr">
        <div class="tile"><span class="k">Models</span><b>Gemini 3.8 Flash · TTS · Live</b><span>Writers, voices, co-host calls</span></div>
        <div class="tile"><span class="k">Grounding</span><b>Google Search</b><span>Research with named outlets</span></div>
        <div class="tile"><span class="k">Music</span><b>Lyria</b><span>A theme per show, or the library</span></div>
        <div class="tile"><span class="k">Runtime</span><b>Cloud Run</b><span>Singapore; one room per live show, scales per pod</span></div>
        <div class="tile"><span class="k">Data</span><b>Firestore · Cloud Storage</b><span>Pods, transcripts, audio</span></div>
        <div class="tile"><span class="k">Sign-in</span><b>Firebase Auth</b><span>Email and Google; seat passes for a demo</span></div>
      </div>
      <h2 style="margin-top:4.5mm"><i>6</i>Measured on the live site</h2>
      <div class="num">
        <div class="tile"><b>19 s</b><span>Go live to the hosts heard</span></div>
        <div class="tile"><b>25 s</b><span>Call-in sent to on air</span></div>
        <div class="tile"><b>&lt; 1 s</b><span>Co-host reply on the phone</span></div>
        <div class="tile"><b>1 / min</b><span>Credit per minute, unused refunded</span></div>
      </div>
    </div>
  </div>
  <div class="foot"><span class="l"><span class="dot"></span>Explicit prompt cache per show · cost metered per minute · the recording is never cut</span><span>Marc Castro &amp; Cid Ual · AI Builder Cup, Top 50</span></div>
</section>"""


def doc(body: str, size: str) -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Impromptu printables</title>
<style>@page {{ size: {size}; margin: 0; }} {CSS}</style></head><body>{body}</body></html>"""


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
            await page.pdf(path=str(pdf), format=size, landscape=landscape, print_background=True, prefer_css_page_size=True,
                           margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
            if png:
                await page.set_viewport_size({"width": px[0], "height": px[1]})
                await page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": px[0], "height": px[1]})

        # A5 portrait = 148 x 210 mm = 559 x 794 px at 96 dpi
        for s in seats:
            gel = GELS[(s["seat"] - 1) % len(GELS)]
            await render(doc(card(s, gel), "A5 portrait"), OUT / f"Seat {s['seat']} - join QR (A5).pdf",
                         OUT / f"Seat {s['seat']} - preview.png", "A5", False, (559, 794))
        await render(doc("".join(card(s, GELS[(s["seat"] - 1) % len(GELS)]) for s in seats), "A5 portrait"),
                     OUT / "All seats - join QRs (A5, one per page).pdf", None, "A5", False, (559, 794))
        # A4 landscape = 297 x 210 mm = 1123 x 794 px
        await render(doc(sheet_a() + sheet_b(), "A4 landscape"), OUT / "System architecture (A4 landscape, two sides).pdf",
                     None, "A4", True, (1123, 794))
        await render(doc(sheet_a(), "A4 landscape"), HERE / "side-a.pdf", OUT / "System architecture - side A preview.png", "A4", True, (1123, 794))
        await render(doc(sheet_b(), "A4 landscape"), HERE / "side-b.pdf", OUT / "System architecture - side B preview.png", "A4", True, (1123, 794))
        await browser.close()
    print("written to", OUT)


if __name__ == "__main__":
    asyncio.run(main())

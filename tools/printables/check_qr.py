"""Decode every seat card's QR from an image of the whole card (as a phone camera sees it) and
compare with the pass link it should carry."""
import asyncio
import re
from pathlib import Path

import cv2
import numpy as np
from playwright.async_api import async_playwright
from pyzbar import pyzbar

HERE = Path(__file__).parent
exp = {}
for l in (HERE / "passes.txt").read_text(encoding="utf-8").splitlines():
    m = re.match(r"\s+Seat (\d+): (\S+)", l)
    if m:
        exp[int(m.group(1))] = m.group(2)


async def main() -> int:
    bad = 0
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for n in sorted(exp):
            for dsf in (1, 3):
                page = await b.new_page(viewport={"width": 559, "height": 794}, device_scale_factor=dsf)
                await page.goto((HERE / f"Seat {n} - join QR (A5).html").as_uri())
                await page.wait_for_timeout(300)
                png = await page.screenshot()
                img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
                r = pyzbar.decode(img)
                got = r[0].data.decode() if r else ""
                ok = got == exp[n]
                bad += not ok
                print(f"seat {n} @{dsf}x: {'decodes to the right pass' if ok else 'NO MATCH ' + (got[:40] or '(nothing)')}")
                await page.close()
        await b.close()
    return bad


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

"""The seat passes for the printed cards (app/passes.py).

    python -m tools.demo_passes                       links for every seat, from .env
    python -m tools.demo_passes --base https://...    against another address
    python -m tools.demo_passes --qr out/             also a QR PNG per seat (needs segno)
    python -m tools.demo_passes --new-secret          print a fresh DEMO_PASS_SECRET and stop

Reads DEMO_PASS_SECRET, DEMO_PASS_SEATS, DEMO_PASS_UNTIL and PUBLIC_URL the way the app does.
The links are secrets of a kind: anyone with one is signed into that seat until the date.
"""
from __future__ import annotations

import argparse
import secrets
import sys
from pathlib import Path

from app import passes
from app.config import settings


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default=settings.public_url or "http://127.0.0.1:8000", help="the app's address")
    ap.add_argument("--qr", metavar="DIR", help="write seat-N.png QR codes here")
    ap.add_argument("--dark", default="#14161D", help="QR ink colour")
    ap.add_argument("--new-secret", action="store_true", help="print a new DEMO_PASS_SECRET and exit")
    args = ap.parse_args()

    if args.new_secret:
        print(secrets.token_urlsafe(32))
        return 0
    if not passes.enabled(settings):
        print("DEMO_PASS_SECRET isn't set (or DEMO_PASS_SEATS is 0), so there are no passes. "
              "Make one with --new-secret and put it in .env and the deploy.", file=sys.stderr)
        return 1

    base = args.base.rstrip("/")
    until = settings.demo_pass_until or "never"
    print(f"{settings.demo_pass_seats} seat passes, host {passes.host_email(settings) or '(no admin email)'}, "
          f"valid until {until}:")
    links = []
    for seat in range(1, settings.demo_pass_seats + 1):
        url = f"{base}/pass/{passes.token(settings, seat)}"
        links.append((seat, url))
        print(f"  Seat {seat}: {url}")
        print(f"          by hand: {passes.seat_email(seat)}  {passes.password(settings, seat)}")

    if args.qr:
        try:
            import segno  # type: ignore
        except ImportError:
            print("segno isn't installed (pip install segno), so no QR codes were written.", file=sys.stderr)
            return 1
        out = Path(args.qr)
        out.mkdir(parents=True, exist_ok=True)
        for seat, url in links:
            segno.make(url, error="m").save(str(out / f"seat-{seat}.png"), scale=14, border=1, dark=args.dark, light=None)
        print(f"QR codes in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

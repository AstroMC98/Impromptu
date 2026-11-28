"""Seat passes: a QR code on a judge's card that signs them straight into a prepared account.

For a live demo the room shouldn't have to sign up. Each printed card carries /pass/<token>
for one of N seats. Opening it signs the phone into that seat's account ("Seat 3"), which is
already connected to the presenter, topped up with credits, and sends it to whatever the
presenter has on air right now (else Home). Several people scanning the same card share a
seat; that is what the N versions are for.

The tokens are derived, not stored: HMAC(DEMO_PASS_SECRET, seat number), so the same secret
prints the same cards and nothing lives in the database until a card is scanned. Seats are
plain accounts: no admin, their emails end in .test, and they can do what any listener can.
Everything stops working after DEMO_PASS_UNTIL, and never works at all without the secret.

    python -m tools.demo_passes            the links (and QR PNGs) for the printed cards
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
import time
from datetime import datetime, timedelta, timezone

from .accounts import Accounts, User
from .config import Settings

log = logging.getLogger("podcasts.passes")

SEAT_DOMAIN = "seat.impromptu.test"
TOKEN = re.compile(r"^s(\d{1,3})-([0-9a-f]{24})$")


def enabled(settings: Settings) -> bool:
    return bool(settings.demo_pass_secret) and settings.demo_pass_seats > 0


def _sig(settings: Settings, seat: int) -> str:
    msg = f"pass|seat|{seat}".encode()
    return hmac.new(settings.demo_pass_secret.encode(), msg, hashlib.sha256).hexdigest()[:24]


def token(settings: Settings, seat: int) -> str:
    """The pass for one seat, as it goes after /pass/ in the URL."""
    if not enabled(settings) or not 1 <= seat <= settings.demo_pass_seats:
        raise ValueError("passes are off, or that seat doesn't exist")
    return f"s{seat}-{_sig(settings, seat)}"


def expires_at(settings: Settings) -> float | None:
    """When the passes stop working: the end of DEMO_PASS_UNTIL (UTC), or never."""
    if not settings.demo_pass_until:
        return None
    day = datetime.strptime(settings.demo_pass_until, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return (day + timedelta(days=1)).timestamp()


def seat_for(settings: Settings, tok: str, now: float | None = None) -> int | None:
    """Which seat a token opens, or None for anything that isn't a current, valid pass."""
    if not enabled(settings):
        return None
    until = expires_at(settings)
    if until is not None and (now if now is not None else time.time()) >= until:
        return None
    m = TOKEN.match(tok or "")
    if not m:
        return None
    seat = int(m.group(1))
    if not 1 <= seat <= settings.demo_pass_seats:
        return None
    if not hmac.compare_digest(m.group(2), _sig(settings, seat)):
        return None
    return seat


def seat_uid(seat: int) -> str:
    return f"seat-{seat}"


def is_seat(uid: str | None) -> bool:
    return bool(uid) and uid.startswith("seat-")


def session_ok(settings: Settings, uid: str | None, now: float | None = None) -> bool:
    """A seat's session is only as good as the passes: once they're off or past their date,
    the cookie on a judge's phone stops working too (main.current_user)."""
    if not is_seat(uid):
        return True
    if not enabled(settings):
        return False
    until = expires_at(settings)
    return until is None or (now if now is not None else time.time()) < until


def cookie_max_age(settings: Settings, default: int, now: float | None = None) -> int:
    """A seat's cookie never outlives the passes."""
    until = expires_at(settings)
    if until is None:
        return default
    return max(1, min(default, int(until - (now if now is not None else time.time()))))


def host_email(settings: Settings) -> str:
    if settings.demo_pass_host_email:
        return settings.demo_pass_host_email.strip().lower()
    return next(iter(sorted(settings.admins)), "")


async def admit(store, accounts: Accounts, settings: Settings, seat: int) -> User:
    """Make sure the seat's account exists, is topped up and is connected to the presenter."""
    uid = seat_uid(seat)
    await accounts.sign_in({"uid": uid, "email": f"seat{seat}@{SEAT_DOMAIN}", "name": f"Seat {seat}"})
    target = settings.demo_reset_credits or settings.signup_credits
    if target > 0:
        await accounts.top_up_credits(uid, target, reason="pass", note="Seat pass")
    user = await accounts.get(uid)
    assert user is not None
    email = host_email(settings)
    host_doc = await store.find_user_by_email(email) if email else None
    if host_doc:
        host = await accounts.get(host_doc["uid"])
        if host and host.uid != uid:
            await accounts.pair(user, host)
    else:
        log.warning("seat pass: no presenter account for %r yet, so the seat isn't connected", email)
    return user


async def landing(store, rooms, settings: Settings) -> str:
    """Where a scanned pass lands: the presenter's pod that is on air now, else Home."""
    email = host_email(settings)
    host_doc = await store.find_user_by_email(email) if email else None
    if host_doc:
        live = [r for r in (rooms.get(i) for i in rooms.ids())
                if r is not None and r.ended_reason is None and r.doc.get("owner_uid") == host_doc["uid"]]
        if live:
            newest = max(live, key=lambda r: r.doc.get("created_at", 0))
            return f"/show/{newest.id}"
    return "/"

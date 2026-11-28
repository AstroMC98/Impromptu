"""Seat passes: a QR code on a judge's card that signs them straight into a prepared account.

For a live demo the room shouldn't have to sign up. Each printed card carries /pass/<token>
for one of N seats. Opening it signs the phone into that seat's account ("Seat 3"), which is
already connected to the presenter, topped up with credits, and sends it to whatever the
presenter has on air right now (else Home). Several people scanning the same card share a
seat; that is what the N versions are for.

The tokens are derived, not stored: HMAC(DEMO_PASS_SECRET, seat number), so the same secret
prints the same cards and nothing lives in the database until a card is scanned, or an admin
prepares the seats from the Admin page (prepare). Each seat also has a password, derived the
same way, so a seat can be signed into by hand on the login page with its email
(seat3@seat.impromptu.test) when a phone can't scan; the Admin page lists both. Seats are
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
SEAT_EMAIL = re.compile(r"^seat(\d{1,3})@" + re.escape(SEAT_DOMAIN) + "$")
# Password letters: no 0/o, 1/l/i, so one read aloud or copied from a card types right.
PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
PASSWORD_LENGTH = 8


def enabled(settings: Settings) -> bool:
    return bool(settings.demo_pass_secret) and settings.demo_pass_seats > 0


def _mac(settings: Settings, what: str, seat: int) -> bytes:
    msg = f"pass|{what}|{seat}".encode()
    return hmac.new(settings.demo_pass_secret.encode(), msg, hashlib.sha256).digest()


def _sig(settings: Settings, seat: int) -> str:
    return _mac(settings, "seat", seat).hex()[:24]


def _check_seat(settings: Settings, seat: int) -> None:
    if not enabled(settings) or not 1 <= seat <= settings.demo_pass_seats:
        raise ValueError("passes are off, or that seat doesn't exist")


def token(settings: Settings, seat: int) -> str:
    """The pass for one seat, as it goes after /pass/ in the URL."""
    _check_seat(settings, seat)
    return f"s{seat}-{_sig(settings, seat)}"


def seat_email(seat: int) -> str:
    return f"seat{seat}@{SEAT_DOMAIN}"


def password(settings: Settings, seat: int) -> str:
    """The seat's password for signing in by hand: derived from the secret like the token, so
    it needs no storing and the Admin page can always show it."""
    _check_seat(settings, seat)
    digest = _mac(settings, "password", seat)
    return "".join(PASSWORD_ALPHABET[b % len(PASSWORD_ALPHABET)] for b in digest[:PASSWORD_LENGTH])


def seat_for_login(settings: Settings, email: str, given: str, now: float | None = None) -> int | None:
    """Which seat an email + password pair signs into, or None. Same rules as a scanned pass:
    only while the passes are on and before their date."""
    if not enabled(settings):
        return None
    until = expires_at(settings)
    if until is not None and (now if now is not None else time.time()) >= until:
        return None
    m = SEAT_EMAIL.match((email or "").strip().lower())
    if not m:
        return None
    seat = int(m.group(1))
    if not 1 <= seat <= settings.demo_pass_seats:
        return None
    if not hmac.compare_digest((given or "").strip().lower(), password(settings, seat)):
        return None
    return seat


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
    # The pass itself is the admission, so a seat gets its account even with signups closed.
    await accounts.sign_in({"uid": uid, "email": seat_email(seat), "name": f"Seat {seat}"}, admitted=True, via="pass")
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


async def prepare(store, accounts: Accounts, settings: Settings) -> list[User]:
    """Make every seat ready before anyone scans: accounts, credits, connections. From the
    Admin page; running it again only tops up."""
    if not enabled(settings):
        return []
    return [await admit(store, accounts, settings, seat) for seat in range(1, settings.demo_pass_seats + 1)]


async def overview(store, accounts: Accounts, settings: Settings) -> dict:
    """Every seat as the Admin page shows it: the pass link, the sign-in details, whether the
    account exists yet, its balance, and whether it is connected to the presenter."""
    email = host_email(settings)
    host_doc = await store.find_user_by_email(email) if email else None
    host_uid = host_doc["uid"] if host_doc else None
    seats = []
    if enabled(settings):
        for seat in range(1, settings.demo_pass_seats + 1):
            user = await accounts.get(seat_uid(seat))
            seats.append({
                "seat": seat, "uid": seat_uid(seat), "name": f"Seat {seat}", "email": seat_email(seat),
                "password": password(settings, seat), "path": f"/pass/{token(settings, seat)}",
                "ready": user is not None, "credits": user.credits if user else 0,
                "connected": bool(host_uid and user and await accounts.connected(user.uid, host_uid)),
            })
    return {"enabled": enabled(settings), "until": settings.demo_pass_until, "expires_at": expires_at(settings),
            "host": email, "host_ready": host_doc is not None, "seats": seats}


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

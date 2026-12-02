"""Fast checks of the pieces that are hard to reach end to end.

    python -m tests.unit_test
"""
import asyncio
import json
import math
import os
import re
import struct
import sys
import tempfile
import time
import traceback
from pathlib import Path

import httpx
import numpy as np

os.environ.setdefault("DATA_DIR", tempfile.mkdtemp(prefix="podcasts-unit-"))
# The fake research cites real-looking pages: never open them. The figure-check tests turn
# it on with a fake network (see "figure check").
os.environ.setdefault("FIGURE_CHECK", "false")

from app import editing as ed  # noqa: E402
from app import prompts, sources  # noqa: E402
from app.catalog import VOICE_GENDER, VOICES  # noqa: E402
from app.cohost import cast_cohost  # noqa: E402
from app.accounts import Accounts, SignupsClosed, published  # noqa: E402
from app.audio import Mp3Writer, PcmWindow  # noqa: E402
from app.auth import Auth, AuthError  # noqa: E402
from app.store import InsufficientCredits  # noqa: E402
from app.clock import LiveClock  # noqa: E402
from app.config import Settings  # noqa: E402
from app.limits import TokenBucket  # noqa: E402
from app.llm import Lookup  # noqa: E402
from app.models import (  # noqa: E402
    Beat, CohostRequest, ContextItem, Host, HostRequest, Line, ResearchRequest, SegmentDraft, ShowPlan, ShowRequest,
)
from app.room import refund_unused  # noqa: E402
from app.show import Draft, ShowRunner  # noqa: E402
from app.sources import SourceError, sniff_audio, sniff_image  # noqa: E402
from app.store.local import LocalStore  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name):
    def wrap(fn):
        try:
            out = fn()
            if asyncio.iscoroutine(out):
                asyncio.run(out)
            RESULTS.append((name, True, ""))
        except Exception:
            RESULTS.append((name, False, traceback.format_exc(limit=3)))
        return fn
    return wrap


class FakeTime:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


# ---- clock -------------------------------------------------------------------

@check("clock holds while nobody plays")
def _():
    t = FakeTime()
    c = LiveClock(1000, now=t)
    c.add_audio(5000)
    t.t += 2
    assert c.tick() == 0


@check("clock advances while playing and clamps to the voiced audio")
def _():
    t = FakeTime()
    c = LiveClock(1000, now=t)
    c.add_audio(3000)
    c.set_listening(1)
    t.t += 2
    assert c.tick() == 2000
    t.t += 5
    assert c.tick() == 3000 and not c.playing
    c.add_audio(1000)        # new audio resumes from the clamp, not from wall time
    t.t += 0.5
    assert c.tick() == 3500
    assert math.isclose(c.ahead_s(), 0.5)


@check("clock speed multiplies time")
def _():
    t = FakeTime()
    c = LiveClock(1000, speed=20, now=t)
    c.add_audio(100_000)
    c.set_listening(2)
    t.t += 1
    assert c.tick() == 20_000


# ---- limits ----------------------------------------------------------------------

@check("token bucket bursts then refills")
def _():
    t = FakeTime()
    b = TokenBucket(rate=1, burst=2, now=t)
    assert b.take() and b.take() and not b.take()
    t.t += 1
    assert b.take() and not b.take()


# ---- auth ------------------------------------------------------------------------

@check("sessions carry the user id; tampering fails")
def _():
    a = Auth(Settings(session_secret="s1"))
    cookie = a.issue_session("user-123")
    assert a.session_uid(cookie) == "user-123"
    assert a.session_uid(cookie[:-2] + "xx") is None
    assert a.session_uid(cookie.replace("v2.", "v1.")) is None
    assert Auth(Settings(session_secret="s2")).session_uid(cookie) is None
    forged = cookie.split(".")
    forged[1] = "YWRtaW4"  # "admin", with the original signature
    assert a.session_uid(".".join(forged)) is None


@check("firebase tokens: verified accounts in, unverified emails out from any provider")
async def _():
    a = Auth(Settings(session_secret="s1", auth_mode="firebase", firebase_project_id="p1"))
    a._verify = lambda token: {"sub": "u1", "email": "Ann@Example.com", "email_verified": True,
                               "name": "Ann", "firebase": {"sign_in_provider": "google.com"}}
    profile = await a.verify_firebase("x" * 30)
    assert profile == {"uid": "u1", "email": "ann@example.com", "name": "Ann", "photo": ""}
    # An unverified address must never be trusted (it decides admin rights), whatever
    # the provider, including a missing email_verified claim.
    for provider, claim in (("password", False), ("github.com", False), ("oidc.custom", None)):
        token = {"sub": "u2", "email": "boss@example.com", "firebase": {"sign_in_provider": provider}}
        if claim is not None:
            token["email_verified"] = claim
        a._verify = lambda _t, token=token: token
        try:
            await a.verify_firebase("x" * 30)
            raise AssertionError(f"an unverified {provider} email could have claimed an admin address")
        except AuthError:
            pass

    def bad(token):
        raise ValueError("expired")
    a._verify = bad
    try:
        await a.verify_firebase("x" * 30)
        raise AssertionError("accepted a bad token")
    except AuthError:
        pass


@check("dev sign-in can't be enabled on Google Cloud")
def _():
    try:
        Settings(storage_backend="gcp", gcs_bucket="b", session_secret="s", auth_mode="dev")
        raise AssertionError("dev auth allowed with the gcp backend")
    except ValueError:
        pass


# ---- accounts ------------------------------------------------------------------------

async def _accounts() -> tuple[Accounts, LocalStore]:
    s = LocalStore(tempfile.mkdtemp(prefix="acct-"))
    acc = Accounts(s, admins={"boss@example.com"}, signup_credits=5)
    for uid, email in [("ann", "ann@example.com"), ("bob", "bob@example.com"),
                       ("cat", "cat@example.com"), ("boss", "boss@example.com")]:
        await acc.sign_in({"uid": uid, "email": email, "name": uid.title()})
    return acc, s


@check("signup credits, spending, refusing to overspend, ledger")
async def _():
    acc, s = await _accounts()
    ann = await acc.get("ann")
    assert ann.credits == 5 and not ann.admin and (await acc.get("boss")).admin
    await acc.sign_in({"uid": "ann", "email": "ann@example.com", "name": "Ann B"})  # second sign-in: no bonus
    assert (await acc.get("ann")).credits == 5 and (await acc.get("ann")).name == "Ann B"
    assert await acc.adjust_credits("ann", -3, reason="pod", show_id="x") == 2
    try:
        await acc.adjust_credits("ann", -3, reason="pod")
        raise AssertionError("overspent")
    except InsufficientCredits as exc:
        assert exc.balance == 2 and exc.needed == 3
    assert (await acc.get("ann")).credits == 2
    reasons = [e["reason"] for e in await s.ledger("ann")]
    assert sorted(reasons) == ["pod", "signup"]


@check("closed signups: existing accounts and admins get in, an invitation gets in once, strangers are refused")
async def _():
    s = LocalStore(tempfile.mkdtemp(prefix="acct-"))
    opened = Accounts(s, admins={"boss@example.com"}, signup_credits=5)
    await opened.sign_in({"uid": "ann", "email": "ann@example.com", "name": "Ann"})
    acc = Accounts(s, admins={"boss@example.com"}, signup_credits=5, open_signups=False)
    assert (await acc.sign_in({"uid": "ann", "email": "ann@example.com", "name": "Ann"})).uid == "ann"   # already in
    assert (await acc.sign_in({"uid": "boss", "email": "Boss@Example.com", "name": "Boss"})).admin      # admins always
    try:
        await acc.sign_in({"uid": "zed", "email": "zed@example.com", "name": "Zed"})
        raise AssertionError("a stranger got an account")
    except SignupsClosed:
        pass
    assert await s.get_user("zed") is None
    await s.put_invite({"email": "zed@example.com", "by": "boss@example.com", "note": "judge", "created_at": 1.0})
    assert [i["email"] for i in await s.list_invites()] == ["zed@example.com"]
    zed = await acc.sign_in({"uid": "zed", "email": "Zed@Example.com", "name": "Zed"})
    doc = await s.get_user("zed")
    assert zed.credits == 5 and doc["invited_by"] == "boss@example.com" and doc["email"] == "zed@example.com"
    assert await s.get_invite("zed@example.com") is None                                             # used up
    assert (await acc.sign_in({"uid": "zed", "email": "zed@example.com", "name": "Zed"})).uid == "zed"  # still in
    # a seat pass has already decided, so it gets its account whatever the setting
    seat = await acc.sign_in({"uid": "seat-1", "email": "seat1@seats.test", "name": "Seat 1"}, admitted=True)
    assert seat.uid == "seat-1"
    # an odd email never reaches the file system as a path
    assert await s.get_invite("../x") is None and await s.get_invite("") is None
    await s.delete_invite("")
    # a join link admits whoever carries it, is counted per new account, and closes when spent or expired
    from app.accounts import join_link_open as _join_link_open
    link = {"id": "abcdefgh1234", "by": "boss@example.com", "note": "", "created_at": 1.0,
            "expires_at": 10_000.0, "max_uses": 2, "uses": 0}
    await s.put_join_link(link)
    assert _join_link_open(link, now=5_000.0) and not _join_link_open(link, now=10_000.0)
    assert await s.count_join_use("abcdefgh1234") == 1 and await s.count_join_use("abcdefgh1234") == 2
    assert not _join_link_open(await s.get_join_link("abcdefgh1234"), now=5_000.0)     # spent
    assert _join_link_open({**link, "max_uses": 0, "uses": 99}, now=5_000.0)             # no limit
    via = await acc.sign_in({"uid": "kim", "email": "kim@example.com", "name": "Kim"}, admitted=True, via="link:abcdefgh1234")
    assert via.credits == 5 and (await s.get_user("kim"))["invited_by"] == "link:abcdefgh1234"
    assert await s.get_join_link("../x") is None
    await s.delete_join_link("abcdefgh1234")
    assert await s.get_join_link("abcdefgh1234") is None


@check("demo reset tops a balance up to the target, never down, and the account cache sees it")
async def _():
    acc, s = await _accounts()
    assert (await acc.get("ann")).credits == 5            # cached now
    assert await acc.top_up_credits("ann", 30, reason="reset", note="Demo top-up") == (30, 25)
    assert (await acc.get("ann")).credits == 30           # the cache was dropped
    await acc.adjust_credits("ann", -10, reason="pod")
    assert await acc.top_up_credits("ann", 30, reason="reset") == (30, 10)
    await acc.adjust_credits("ann", 15, reason="grant")
    assert await acc.top_up_credits("ann", 30, reason="reset") == (45, 0)   # more than 30 stays
    assert [e["reason"] for e in await s.ledger("ann")].count("reset") == 2


@check("connections: request, accept, remove; asking back accepts")
async def _():
    acc, s = await _accounts()
    ann, bob, cat = await acc.get("ann"), await acc.get("bob"), await acc.get("cat")
    assert await acc.request(ann, bob) == "pending_out"
    assert (await s.get_edge("bob", "ann"))["status"] == "pending_in"
    assert not await acc.connected("ann", "bob")
    assert await acc.accept(bob, ann) == "connected"
    assert await acc.connected("ann", "bob") and await acc.connected("bob", "ann")
    await acc.request(cat, ann)
    assert await acc.request(ann, cat) == "connected"  # asking back accepts
    try:
        await acc.accept(bob, cat)
        raise AssertionError("accepted a request that was never sent")
    except ValueError:
        pass
    await acc.remove(ann, "bob")
    assert await s.get_edge("bob", "ann") is None and not await acc.connected("ann", "bob")


@check("who can see a pod")
async def _():
    acc, _ = await _accounts()
    ann, bob, cat, boss = [await acc.get(u) for u in ("ann", "bob", "cat", "boss")]
    await acc.request(ann, bob)
    await acc.accept(bob, ann)
    pod = {"owner_uid": "ann", "status": "finished", "visibility": "private", "shared_with": []}
    assert [await acc.can_view(u, pod) for u in (ann, bob, cat, boss, None)] == [True, False, False, True, False]
    pod["shared_with"] = ["cat"]
    assert await acc.can_view(cat, pod) and not await acc.can_view(bob, pod)
    pod.update(visibility="connections", shared_with=[])
    assert await acc.can_view(bob, pod) and not await acc.can_view(cat, pod) and not await acc.can_view(None, pod)
    pod["visibility"] = "public"
    assert all([await acc.can_view(u, pod) for u in (bob, cat, None)])
    pod["status"] = "draft"
    assert not await acc.can_view(bob, pod) and await acc.can_view(ann, pod)
    assert acc.role(ann, pod) == "producer" and acc.role(bob, pod) == "listener" and acc.role(None, pod) == "visitor"


@check("memo pods stay with their owner until they're out")
async def _():
    acc, _ = await _accounts()
    ann, bob = await acc.get("ann"), await acc.get("bob")
    pod = {"owner_uid": "ann", "kind": "memo", "visibility": "public", "shared_with": ["bob"], "audio": None}
    for status in ("rendering", "review"):
        pod["status"] = status
        assert not published(pod) and await acc.can_view(ann, pod)
        assert not await acc.can_view(bob, pod) and not await acc.can_view(None, pod)
    pod["status"] = "failed"                     # nothing was ever saved: it never came out
    assert not published(pod) and not await acc.can_view(None, pod)
    pod["audio"] = {"path": "episode.mp3"}
    assert published(pod)
    assert published({"status": "failed", "audio": None})          # a live pod that failed was heard
    pod.update(status="finished")
    assert await acc.can_view(None, pod) and await acc.can_view(bob, pod)


# ---- links and images -------------------------------------------------------------

@check("private addresses are refused")
async def _():
    for url in ["http://127.0.0.1/", "http://10.1.2.3/x", "http://169.254.169.254/latest",
                "http://[::1]/", "http://[::ffff:127.0.0.1]/", "ftp://example.com/"]:
        try:
            await sources._check_public(url)
        except SourceError:
            continue
        raise AssertionError(f"{url} was allowed")


@check("a redirect to a private address is refused")
async def _():
    real = sources._resolve

    async def fake_resolve(host, port):
        return {"public.example": ["93.184.216.34"], "sneaky.example": ["192.168.1.10"]}[host]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "public.example":
            return httpx.Response(302, headers={"location": "http://sneaky.example/admin"})
        return httpx.Response(200, text="secret")

    sources._resolve = fake_resolve
    try:
        await sources.url_to_text("http://public.example/", transport=httpx.MockTransport(handler))
    except SourceError as exc:
        assert "private" in str(exc)
    else:
        raise AssertionError("followed a redirect into a private network")
    finally:
        sources._resolve = real


@check("public pages are fetched, with a size cap")
async def _():
    real = sources._resolve

    async def fake_resolve(host, port):
        return ["93.184.216.34"]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/big":
            return httpx.Response(200, content=b"x" * (sources.MAX_FETCH_BYTES + 10))
        return httpx.Response(200, html="<html><title>Hi</title><p>Hello there</p></html>")

    sources._resolve = fake_resolve
    try:
        title, text = await sources.url_to_text("http://ok.example/", transport=httpx.MockTransport(handler))
        assert title == "Hi" and "Hello there" in text
        try:
            await sources.url_to_text("http://ok.example/big", transport=httpx.MockTransport(handler))
            raise AssertionError("no size cap")
        except SourceError:
            pass
    finally:
        sources._resolve = real


@check("images are recognised by their bytes")
def _():
    assert sniff_image(b"\x89PNG\r\n\x1a\n....") == "image/png"
    assert sniff_image(b"\xff\xd8\xff\xe0....") == "image/jpeg"
    assert sniff_image(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert sniff_image(b"\x00\x00\x00\x18ftypheic....") == "image/heic"
    assert sniff_image(b"GIF89a....") is None
    assert sniff_image(b"%PDF-1.7") is None


@check("recordings are recognised by their bytes, whatever the browser or phone")
def _():
    assert sniff_audio(b"RIFF\x24\x00\x00\x00WAVEfmt ") == "audio/wav"
    assert sniff_audio(b"OggS\x00\x02" + b"\x00" * 20) == "audio/ogg"                 # Firefox
    assert sniff_audio(b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\x82\x84webm") == "audio/webm"   # Chrome
    assert sniff_audio(b"\x1a\x45\xdf\xa3\x9f\x42\x82\x88matroska") is None
    assert sniff_audio(b"\x00\x00\x00\x1cftypM4A \x00\x00\x00\x00") == "audio/m4a"     # iOS Voice Memos
    assert sniff_audio(b"\x00\x00\x00\x1cftypiso5\x00\x00\x02\x00") == "audio/m4a"     # Safari
    assert sniff_audio(b"\x00\x00\x00\x18ftypheic....") is None                        # a photo
    assert sniff_audio(b"fLaC\x00\x00\x00\x22") == "audio/flac"
    assert sniff_audio(b"FORM\x00\x00\x10\x00AIFFCOMM") == "audio/aiff"
    assert sniff_audio(b"ID3\x04\x00\x00\x00\x00\x00\x00") == "audio/mpeg"
    assert sniff_audio(b"\xff\xfb\x90\x64") == "audio/mpeg"                            # a bare MP3 frame
    assert sniff_audio(b"\xff\xf1\x50\x80") == "audio/aac"                             # ADTS
    assert sniff_audio(b"\xff\xd8\xff\xe0") is None                                    # JPEG
    assert sniff_audio(b"%PDF-1.7") is None and sniff_audio(b"") is None
    assert all(m in sources.AUDIO_EXTENSIONS for m in ("audio/webm", "audio/m4a", "audio/ogg"))


# ---- audio ---------------------------------------------------------------------------

@check("mp3 writer produces mp3 frames, mid-show and at the end")
def _():
    w = Mp3Writer(24_000, 48)
    pcm = b"".join(struct.pack("<h", int(3000 * math.sin(i / 8))) for i in range(48_000))
    w.feed(pcm)
    mid = w.snapshot()
    final = w.finish()
    assert final[0] == 0xFF and final[1] & 0xE0 == 0xE0
    assert len(final) >= len(mid) > 0 and w.finish() is final


@check("pcm window drops what comes after an interruption")
def _():
    p = PcmWindow()
    p.add(0, 1, b"\x01\x00" * 100)
    p.add(100, 2, b"\x02\x00" * 100)
    p.truncate(150)
    assert [(c[0], len(c[2]) // 2) for c in p.since(0)] == [(0, 100), (100, 50)]
    p.truncate(100)
    assert [(c[0], len(c[2]) // 2) for c in p.since(0)] == [(0, 100)]


@check("pcm window serves from any sample and trims behind")
def _():
    p = PcmWindow()
    p.add(0, 1, b"\x01\x00" * 100)
    p.add(100, 2, b"\x02\x00" * 100)
    chunks = p.since(150)
    assert chunks[0][0] == 150 and chunks[0][1] == 2 and len(chunks[0][2]) == 100
    assert [c[0] for c in p.since(0)] == [0, 100]
    p.trim(120)
    assert p.start == 100


# ---- store ---------------------------------------------------------------------------

@check("local store round trip")
async def _():
    s = LocalStore(tempfile.mkdtemp(prefix="store-"))
    await s.create_show({"id": "a1", "status": "live", "created_at": 1.0})
    await s.create_show({"id": "b2", "status": "finished", "created_at": 2.0})
    await s.update_show("a1", {"title": "Hello"})
    assert (await s.get_show("a1"))["title"] == "Hello"
    assert [d["id"] for d in await s.list_shows()] == ["b2", "a1"]
    await s.put_segment("a1", {"seq": 2, "lines": []})
    await s.put_segment("a1", {"seq": 1, "lines": []})
    await s.put_comment("a1", {"id": 1, "text": "hi"})
    await s.put_context("a1", {"id": 1, "name": "x"})
    kids = await s.load_children("a1")
    assert [x["seq"] for x in kids["segments"]] == [1, 2] and kids["comments"][0]["text"] == "hi"
    await s.put_text("a1", "context/1.txt", "body")
    assert await s.get_text("a1", "context/1.txt") == "body"
    assert (await s.put_audio("a1", b"\xff\xfb"))["bytes"] == 2
    assert await s.mark_interrupted(set()) == 1 and (await s.get_show("a1"))["status"] == "interrupted"
    await s.delete_show("a1")
    assert await s.get_show("a1") is None and await s.get_show("../etc") is None


@check("local store keeps show and user files; a name can't be a path")
async def _():
    s = LocalStore(tempfile.mkdtemp(prefix="store-"))
    await s.create_show({"id": "m1", "status": "rendering", "created_at": 1.0})
    await s.create_show({"id": "m2", "status": "finished", "created_at": 2.0})
    assert (await s.put_show_file("m1", "memo.webm", b"abc", "audio/webm"))["bytes"] == 3
    assert await s.get_show_file("m1", "memo.webm") == b"abc" and await s.get_show_file("m1", "x.mp3") is None
    for bad in ("../show.json", "show", "a/b.mp3", "", "episode.mp3/.."):
        try:
            await s.put_show_file("m1", bad, b"x", "audio/mpeg")
            raise AssertionError(f"accepted {bad!r}")
        except ValueError:
            pass
    await s.put_user_file("u1", "music-1.mp3", b"\xff\xfb", "audio/mpeg")
    assert await s.get_user_file("u1", "music-1.mp3") == b"\xff\xfb"
    assert [d["id"] for d in await s.shows_with_status("rendering")] == ["m1"]
    await s.delete_show("m1")
    assert await s.get_show_file("m1", "memo.webm") is None


# ---- the show loop ------------------------------------------------------------------

class StubRoom:
    def __init__(self):
        self.clock = LiveClock(24_000)
        self.wake = asyncio.Event()
        self.events = []

    def publish(self, event):
        self.events.append(event)

    def push_audio(self, seq, pcm):
        self.clock.add_audio(len(pcm) // 2)


def _runner(research: bool = False) -> ShowRunner:
    req = ShowRequest(source="x", style="calm", hosts=[{"name": "A"}], minutes=4, research=research)
    runner = ShowRunner(req, "x", gemini=None, settings=Settings(), room=StubRoom())
    runner.plan = ShowPlan(
        title="T", tagline="t", hosts=[Host(name="A", persona="", voice="Kore")],
        beats=[Beat(title=f"b{i}", notes="", minutes=1) for i in range(4)],
    )
    return runner


def _plan_for(runner: ShowRunner, req: ShowRequest) -> ShowPlan:
    """The fixture's plan, cast with the request's hosts (a template's two, say)."""
    hosts = [Host(name=h.name or f"H{i}", persona=h.persona, voice=h.voice or "Kore") for i, h in enumerate(req.hosts)]
    return runner.plan.model_copy(update={"hosts": hosts})


def _draft(runner: ShowRunner, **kw) -> Draft:
    ctx, comments, context, hearts = runner._context()
    base = dict(segment=SegmentDraft(lines=[Line(speaker="A", text="hi")]), offered_comments=comments,
                offered_context=context, style_rev=runner.style_rev, must_end=ctx.must_end, hearts=hearts)
    return Draft(**{**base, **kw})


@check("drafts go stale on new comments, due context, restyle and end")
async def _():
    r = _runner()
    d = _draft(r)
    assert not r._is_stale(d)
    r.add_comment("Jo", "hello", "guest")
    assert r._is_stale(d)
    d = _draft(r)
    assert not r._is_stale(d)
    r.add_context(ContextItem(kind="text", name="n", text="t", when="next"))
    assert not r._is_stale(d)              # next-chapter items wait for the beat to move
    r.add_context(ContextItem(kind="text", name="n", text="t", when="now"))
    assert r._is_stale(d)
    d = _draft(r)
    r.restyle("loud")
    assert r._is_stale(d)
    d = _draft(r)
    assert d.segment and r._context()[0].style_change == "loud"
    r.request_end()
    assert r._is_stale(d)
    assert _draft(r).must_end


# ---- call-ins the hosts promise to come back to, and research -------------------------

def _seg(text: str, **kw) -> SegmentDraft:
    return SegmentDraft(lines=[Line(speaker="A", text=text)], **kw)


class ResearchDesk:
    """Stands in for Gemini.research: answers, fails, or hangs."""

    def __init__(self, mode: str = "ok"):
        self.mode, self.asked = mode, []

    async def research(self, question, *, show, asked_by="", language="English"):
        self.asked.append(question)
        if self.mode == "fail":
            raise RuntimeError("search is down")
        if self.mode == "hang":
            await asyncio.sleep(3600)
        return Lookup(text="Zion Williamson averaged 24 points.", queries=[question],
                      sources=[{"title": "ESPN", "url": "https://espn.com/z", "domain": "espn.com"}],
                      suggestions=['<div class="chips">zion</div>'])


@check("call-ins: one the hosts promise to come back to stays owed until they answer it")
def _():
    r = _runner()
    c, _ = r.add_comment("Marc Castro", "How about Zion Williams?", "producer")
    d = _draft(r, segment=_seg("Ooh, Marc asks about Zion. Hold that thought!", deferred_comment_ids=[c.id]))
    r._commit(d)
    assert c.status == "promised" and c.promised_seq == d.seq and d.promised == [c.id]
    ctx, offered, _, _ = r._context()
    assert [p.id for p in ctx.promised] == [c.id] and c.id in offered and not ctx.comments
    assert "CALL-INS YOU PROMISED TO COME BACK TO" in prompts.writer_input(ctx, r.plan)
    d2 = _draft(r, segment=_seg("Back to Marc: Zion is a top-30 pick.", addressed_comment_ids=[c.id]))
    r._commit(d2)
    assert c.status == "on_deck" and c.seq == d2.seq and c.promised_seq == d.seq
    assert not r._context()[0].promised


@check("call-ins: marked answered while the hosts say they'll get to it later, it stays owed")
def _():
    r = _runner()
    c, _ = r.add_comment("Marc Castro", "How about Zion Williams?", "producer")
    said = _draft(r, segment=SegmentDraft(lines=[
        Line(speaker="A", text="Oh wait, Marc Castro commented: How about Zion Williams?"),
        Line(speaker="A", text="Marc, darling, we'll get to his frontcourt mess in a second!"),
    ], addressed_comment_ids=[c.id]))
    r._commit(said)                                   # the Fantasy Hoops pod, segment 6
    assert c.status == "promised" and said.addressed == []
    c2, _ = r.add_comment("Jo", "Is Maxey overrated?", "guest")
    r._commit(_draft(r, segment=_seg("Jo, Maxey is overrated at his ADP, period.", addressed_comment_ids=[c2.id])))
    assert c2.status == "on_deck"                     # a real answer is just answered


@check("call-ins: whatever's still owed is offered to the sign-off, then marked missed if skipped")
async def _():
    r = _runner(research=True)
    r.gemini = ResearchDesk("hang")
    c, _ = r.add_comment("Jo", "Stats on Zion?", "guest")
    r._commit(_draft(r, segment=_seg("Looking it up!", research_requests=[ResearchRequest(comment_id=c.id, query="zion")])))
    assert c.research == "pending" and not r._context()[0].promised      # waits for its lookup
    r.request_end()
    ctx = r._context()[0]
    assert ctx.must_end and [p.id for p in ctx.promised] == [c.id] and ctx.promised[0].research_failed
    assert "Answer the promised call-ins below before signing off" in prompts.writer_input(ctx, r.plan)
    for t in r._research_tasks:
        t.cancel()


@check("research: a call-in's lookup runs in the background and comes back as cited context")
async def _():
    r = _runner(research=True)
    r.gemini = desk = ResearchDesk()
    c, _ = r.add_comment("Marc Castro", "How about Zion Williams?", "producer")
    assert r._context()[0].research_left == Settings().research_max_per_show
    d = _draft(r, segment=_seg("Marc! Let me pull up Zion's numbers.",
                               research_requests=[ResearchRequest(comment_id=c.id, query="Zion Williamson 2026-27 fantasy")]))
    r._commit(d)
    assert c.status == "promised" and c.research == "pending"
    meanwhile = _draft(r)                              # written while the lookup runs
    await asyncio.gather(*list(r._research_tasks))
    x = r.context[c.research_id]
    assert c.research == "ready" and x.kind == "research" and x.comment_id == c.id and x.cite
    assert x.sources[0]["domain"] == "espn.com" and x.search_suggestions and desk.asked == ["Zion Williamson 2026-27 fantasy"]
    assert r._is_stale(meanwhile)                      # the answer goes in now, not a segment later
    ctx = r._context()[0]
    assert ctx.promised[0].research.id == x.id and ctx.research_left == Settings().research_max_per_show - 1
    assert "research came back" in prompts.writer_input(ctx, r.plan)
    assert "research the show looked up; sources: espn.com" in prompts.format_context([x])
    answer = _draft(r, segment=_seg("Marc, ESPN has Zion at 24 a night.", addressed_comment_ids=[c.id]))
    r._commit(answer)
    assert c.status == "on_deck" and x.status == "used" and x.used_seq == answer.seq


@check("research: a lookup that fails lets the hosts answer from what they know")
async def _():
    r = _runner(research=True)
    r.gemini = ResearchDesk("fail")
    c, _ = r.add_comment("Jo", "Latest injury news?", "guest")
    r._commit(_draft(r, segment=_seg("Checking!", research_requests=[ResearchRequest(comment_id=c.id, query="injury")])))
    await asyncio.gather(*list(r._research_tasks))
    assert c.research == "failed" and r._context()[0].promised[0].research_failed
    assert "came back empty" in prompts.writer_input(r._context()[0], r.plan)


@check("research: off, nothing is looked up, and the schemas don't offer it")
def _():
    r = _runner(research=False)
    c, _ = r.add_comment("Jo", "Stats?", "guest")
    r._commit(_draft(r, segment=_seg("Let me check!", research_requests=[ResearchRequest(comment_id=c.id, query="stats")])))
    assert c.status == "promised" and c.research == "failed" and not r._research_tasks
    assert r._context()[0].research_left == 0 and not r._context()[0].research_on
    assert "research_requests" not in prompts.segment_schema(["A"], 5)["properties"]
    assert "research_requests" in prompts.segment_schema(["A"], 5, research=True)["properties"]
    assert "deferred_comment_ids" in prompts.segment_schema(["A"], 5)["properties"]
    assert "research" not in prompts.plan_schema(1)["properties"]["beats"]["items"]["properties"]
    assert "research" in prompts.plan_schema(1, research=True)["properties"]["beats"]["items"]["properties"]
    on = ShowRequest(source="x", style="s", hosts=[{"name": "A"}], research=True)
    assert "RESEARCH IS ON" in prompts.planner_system(on, "x", 3) and "RESEARCH IS ON" not in prompts.planner_system(r.req, "x", 3)


@check("research: thin chapters are looked up ahead (not the first), capped, and wait for their chapter")
async def _():
    r = _runner(research=True)
    r.gemini = ResearchDesk()
    for i, b in enumerate(r.plan.beats):
        b.research = f"query {i}"
    r._research_thin_beats()
    await asyncio.gather(*list(r._research_tasks))
    found = sorted(r.context.values(), key=lambda x: x.for_beat)
    assert [x.for_beat for x in found] == [1, 2, 3][:Settings().research_max_beats]
    one = found[0]
    assert r._due_context() == ([], [])              # beat 0: nothing for chapter 2 yet
    r.beat = 1
    assert one in r._due_context()[1]               # its chapter: work it in
    r.beat = 2
    assert one in r._due_context()[0]               # past it: bring it in now
    r2 = _runner(research=True)
    r2.gemini = ResearchDesk("hang")
    r2._lookups = Settings().research_max_per_show
    c, _ = r2.add_comment("Jo", "Q", "guest")
    r2._commit(_draft(r2, segment=_seg("Hmm!", research_requests=[ResearchRequest(comment_id=c.id, query="q")])))
    assert c.research == "failed" and not r2._research_tasks    # over the cap: no lookup


@check("credits: a pod with Research on is refunded at the rate it paid")
async def _():
    calls = []

    class Store:
        async def adjust_credits(self, uid, amount, **kw):
            calls.append(amount)

    doc = {"id": "p", "owner_uid": "u", "credits_charged": 8, "credits_per_minute": 1.5}
    assert await refund_unused(Store(), Settings(), doc, 120.0) == 8 - 3   # 2 minutes at 1.5
    assert await refund_unused(Store(), Settings(), {**doc, "credits_per_minute": None}, 120.0) == 8 - 2
    assert calls == [5, 6]


@check("cold open follows renamed hosts; an unknown speaker drops it")
def _():
    from app.llm import _cast_cold_open
    hosts = [Host(name="Ana", persona="", voice="Kore"), Host(name="Ben", persona="", voice="Puck")]
    lines = [Line(speaker="kayla", text="Hi!"), Line(speaker="Ben", text="Hey.")]
    assert [ln.speaker for ln in _cast_cold_open(lines, ["Kayla", "Brit"], hosts)] == ["Ana", "Ben"]
    assert _cast_cold_open([Line(speaker="Narrator", text="Once...")], ["Kayla", "Brit"], hosts) == []


@check("a hung writer call is abandoned and retried")
async def _():
    import app.show as show_mod
    r = _runner()
    calls = []

    class HangsOnce:
        async def write_segment(self, *args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                await asyncio.sleep(3600)
            return SegmentDraft(lines=[Line(speaker="A", text="back")])

    r.gemini = HangsOnce()
    old, show_mod.WRITE_TIMEOUT_SECONDS = show_mod.WRITE_TIMEOUT_SECONDS, 0.2
    try:
        draft = await asyncio.wait_for(r._start_writing(), 5)
    finally:
        show_mod.WRITE_TIMEOUT_SECONDS = old
    assert len(calls) == 2 and draft.segment.lines[0].text == "back"


@check("speech that stops streaming is skipped, not waited on forever")
async def _():
    import app.show as show_mod
    r = _runner()

    class Stalls:
        async def stream_speech(self, lines, hosts):
            yield b"\x00\x00" * 100
            await asyncio.sleep(3600)
            yield b""

    r.gemini = Stalls()
    old, show_mod.SPEECH_STALL_SECONDS = show_mod.SPEECH_STALL_SECONDS, 0.2
    try:
        d = _draft(r)
        r._commit(d)
        await asyncio.wait_for(r._speak(d), 5)
    finally:
        show_mod.SPEECH_STALL_SECONDS = old
    assert any(e["type"] == "error" and "no audio" in e["message"] for e in r.room.events)


@check("a line whose speech goes quiet before any audio is asked for again, not skipped")
async def _():
    import app.show as show_mod
    r = _runner()
    r.settings = r.settings.model_copy(update={"tight_handovers": False})   # the plain joins: this is about retries
    calls = []

    class QuietOnce:
        async def stream_speech(self, lines, hosts):
            calls.append(lines[0].text)
            if len(calls) == 1:          # the API goes quiet on this request
                await asyncio.sleep(3600)
            yield b"\x00\x00" * 2400

    r.gemini = QuietOnce()
    old, show_mod.SPEECH_STALL_SECONDS = show_mod.SPEECH_STALL_SECONDS, 0.3
    try:
        d = _draft(r, segment=SegmentDraft(lines=[Line(speaker="A", text="only line")]))
        r._commit(d)
        await asyncio.wait_for(r._speak(d), 5)
    finally:
        show_mod.SPEECH_STALL_SECONDS = old
    assert calls == ["only line", "only line"]
    assert not any(e["type"] == "error" for e in r.room.events)
    assert [e["samples"] for e in r.room.events if e["type"] == "segment_end"] == [2400]


@check("a plan made beforehand skips planning; speech that never started gets another try")
async def _():
    speech = []

    class Stub:
        async def plan_show(self, *args):
            raise AssertionError("planned again")

        async def write_segment(self, *args, **kwargs):
            return SegmentDraft(lines=[Line(speaker="A", text="hi")] * 3, beat_complete=True)

        async def stream_speech(self, lines, hosts):
            speech.append(1)
            if len(speech) == 1:
                raise RuntimeError("503 overloaded")
            yield b"\x00\x00" * 2400

    req = ShowRequest(source="x", style="calm", hosts=[{"name": "A"}], minutes=2, mode="recorded")
    plan = ShowPlan(title="T", tagline="t", hosts=[Host(name="A", persona="", voice="Kore")],
                    beats=[Beat(title="b1", notes="", minutes=0.01), Beat(title="b2", notes="", minutes=0.01)])
    room = StubRoom()
    runner = ShowRunner(req, "x", Stub(), Settings(tight_handovers=False), room, plan=plan, speech_retries=1)
    assert await asyncio.wait_for(runner.run(), 10) == "signed_off"
    assert [e["title"] for e in room.events if e["type"] == "plan"] == ["T"]
    assert not any(e.get("state") == "planning" for e in room.events)
    # Each line is voiced on its own: segment 1's first line fails, is tried again, then its
    # other two lines; segment 2's three lines finish the last beat; segment 3 is the sign-off
    # (only the sign-off ends a show), three more.
    assert not any(e["type"] == "error" for e in room.events) and len(speech) == 10
    gap = int(0.12 * 24_000)
    assert [e["samples"] for e in room.events if e["type"] == "segment_end"] == [3 * 2400 + 2 * gap] * 3
    assert [e["final"] for e in room.events if e["type"] == "segment"] == [False, False, True]


@check("each line is voiced in its own speaker's voice, and announced where it really starts")
async def _():
    calls = []

    class Stub:
        async def plan_show(self, *args):
            raise AssertionError("planned again")

        async def write_segment(self, *args, **kwargs):
            return SegmentDraft(lines=[Line(speaker="Mia", text="Is that coffee mine?"),
                                       Line(speaker="Jordan", text="Absolutely not, I named it."),
                                       Line(speaker="Mia", text="You named your coffee?")], beat_complete=True)

        async def stream_speech(self, lines, hosts):
            assert len(lines) == 1 and len(hosts) == 1
            calls.append((lines[0].speaker, hosts[0].voice))
            n = {"Mia": 3000, "Jordan": 7000}[lines[0].speaker]   # the voices speak at their own pace
            yield b"\x00\x00" * (n // 2)
            await asyncio.sleep(0)
            yield b"\x00\x00" * (n - n // 2)

    req = ShowRequest(source="x", style="calm", hosts=[{"name": "Mia"}, {"name": "Jordan"}], minutes=2, mode="recorded")
    plan = ShowPlan(title="T", tagline="t", hosts=[Host(name="Mia", persona="", voice="Aoede"),
                                                   Host(name="Jordan", persona="", voice="Algieba")],
                    beats=[Beat(title="b1", notes="", minutes=0.01)])
    room = StubRoom()
    runner = ShowRunner(req, "x", Stub(), Settings(tight_handovers=False), room, plan=plan)
    assert await asyncio.wait_for(runner.run(), 10) == "signed_off"
    seg = next(e["seq"] for e in room.events if e["type"] == "segment")
    assert sorted(calls[:3]) == sorted([("Mia", "Aoede"), ("Jordan", "Algieba"), ("Mia", "Aoede")])
    gap = int(0.12 * 24_000)
    starts = [e["at"] for e in room.events if e["type"] == "line" and e["seq"] == seg]
    assert starts == [0, 3000 + gap, 3000 + gap + 7000 + gap], starts   # not a share of the characters


@check("beats get their start and end from the chapters")
def _():
    from app.room import beats_with_times
    beats = [{"title": "a"}, {"title": "b"}, {"title": "c"}]
    live = beats_with_times(beats, {0: 0, 1: 100}, end=None)
    assert (live[0]["start"], live[0]["end"], live[1]["start"], live[1]["end"]) == (0, 100, 100, None)
    assert "start" not in live[2] and "start" not in beats[0]           # the plan's own beats are untouched
    assert beats_with_times(beats, {0: 0, 1: 100}, end=250)[1]["end"] == 250
def _voiced(r: ShowRunner, texts: list[str], seconds: float, **segment) -> Draft:
    """Commit a segment and pretend it was voiced: `seconds` of audio, evenly spread."""
    d = _draft(r, segment=SegmentDraft(lines=[Line(speaker="A", text=t) for t in texts], **segment))
    r._commit(d)
    n = int(seconds * 24_000)
    r.room.clock.add_audio(n)
    d.samples = n
    return d


@check("a producer's note never cuts the hosts off: the next segment turns toward it, the one after carries on")
async def _():
    r = _runner()
    _voiced(r, ["one", "two", "three", "four"], 4)            # segment 1 is on air
    d2 = _draft(r)                                            # segment 2, written before the note
    assert r.interrupt("ask", "why?", 2 * 24_000) is None
    assert r.interrupt("deeper", "", 2 * 24_000) == "busy"    # one note at a time
    assert r.room.clock.audio_end == 4 * 24_000 and [ln.text for ln in r.transcript] == ["one", "two", "three", "four"]
    assert not [e for e in r.room.events if e["type"] == "truncate"]          # nothing rewound, nothing cut
    assert r._is_stale(d2)                                    # it never saw the note: rewritten, like a call-in
    r._take_direction()
    ctx = r._context()[0]
    assert ctx.direction.kind == "ask" and ctx.lines_wanted == r._segment_lines() + 2
    text = prompts.writer_input(ctx, r.plan)
    assert "A NOTE FROM THE PRODUCER" in text and 'They asked: "why?"' in text and "finish the thought" in text
    d2 = _draft(r, direction=r._direction)
    assert not r._is_stale(d2)
    r._commit(d2)
    assert d2.branch == "detour" and d2.interrupt == {"kind": "ask", "text": "why?"}
    assert r._direction is None and r._bridge.kind == "ask"   # taken; the next segment carries on that way
    nxt = r._context()[0]
    assert nxt.direction is None and "WAS ANSWERED" in prompts.writer_input(nxt, r.plan)
    r._commit(_draft(r, bridged=True))
    assert r._bridge is None
    assert r.interrupt("ask", "again?", 0) is None            # and the hosts can take another

    # move on and go deeper change the plan before the turning segment is written, and only once
    r = _runner()
    _voiced(r, ["a"], 1)
    assert r.interrupt("move_on", "", 0) is None and r.beat == 0
    r._take_direction()
    assert r.beat == 1 and r.beat_lines == 0 and r.room.events[-1]["type"] == "plan"
    minutes = [b.minutes for b in r.plan.beats]
    r._take_direction()
    assert [b.minutes for b in r.plan.beats] == minutes and r.beat == 1
    r = _runner()
    _voiced(r, ["a"], 1)
    r.interrupt("deeper", "", 0)
    r._take_direction()
    assert r.plan.beats[0].minutes == 2.5 and r._context()[0].direction.kind == "deeper"

    # a steer's re-plan is taken when it lands: for the turning segment if it's quick, else the one after
    r = _runner()
    _voiced(r, ["a"], 1)
    gate = asyncio.Event()

    async def replan(it):
        await gate.wait()
        return [Beat(title="new", notes="", minutes=2), Beat(title="wrap", notes="", minutes=1)]
    r._replan = replan
    assert r.interrupt("steer", "the other side", 0) is None
    r._take_direction()                                       # not landed yet: the turning segment is written anyway
    assert [b.title for b in r.plan.beats] == ["b0", "b1", "b2", "b3"] and r._context()[0].direction.kind == "steer"
    gate.set()
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    r._take_direction()
    assert [b.title for b in r.plan.beats] == ["b0", "new", "wrap"] and r.beat == 1 and r._replan_task is None
    assert r.room.events[-1]["type"] == "plan"

    async def failing(it):
        raise RuntimeError("no")
    r = _runner()
    _voiced(r, ["a"], 1)
    r._replan = failing
    assert r.interrupt("steer", "x", 0) is None
    await asyncio.sleep(0)
    r._take_direction()                                       # a failed re-plan: the show moves on instead
    assert r.beat == 1 and [b.title for b in r.plan.beats] == ["b0", "b1", "b2", "b3"]


@check("go deeper, move on and steer keep the episode's length")
def _():
    r = _runner()                               # 4 one-minute beats, 4 minutes
    r.room.clock.add_audio(int(0.5 * 60 * 24_000))
    total = lambda: round(sum(b.minutes for b in r.plan.beats), 6)  # noqa: E731
    r._extend_current_beat(1.5)
    assert r.plan.beats[0].minutes == 2.5 and total() == 4.0
    assert r._end_current_beat() and r.beat == 1 and total() == 4.0
    # moved on to beat 1 but nothing said in it yet: a steer replaces it, so no empty chapter is left
    r._steer_to([Beat(title="new", notes="", minutes=5), Beat(title="wrap", notes="", minutes=5)])
    assert [b.title for b in r.plan.beats] == ["b0", "new", "wrap"] and r.beat == 1
    elapsed = r._elapsed_minutes()
    assert abs(sum(b.minutes for b in r.plan.beats[1:]) - (4 - elapsed)) < 0.05
    # a beat that is on air stays, trimmed to what it used
    r.beat_lines = 3
    r._steer_to([Beat(title="newer", notes="", minutes=1)])
    assert [b.title for b in r.plan.beats] == ["b0", "new", "newer"] and r.beat == 2 and r.beat_lines == 0


@check("the writer turns toward the producer's note without stopping, then carries on that way")
def _():
    from app.models import InterruptNote
    r = _runner()
    ctx = r._context()[0].model_copy(update={"direction": InterruptNote(kind="ask", text="why?")})
    text = prompts.writer_input(ctx, r.plan)
    assert "A NOTE FROM THE PRODUCER" in text and 'They asked: "why?"' in text and "finish the thought" in text
    assert "never stop dead" in text and "Write the next" in text      # a whole segment, not a stop
    for kind, marker in (("deeper", "more depth"), ("steer", "a different way"), ("move_on", "move on")):
        assert marker in prompts.direction_text(InterruptNote(kind=kind, text="x"))
    r._bridge = InterruptNote(kind="ask", text="why?")
    assert "WAS ANSWERED" in prompts.writer_input(r._context()[0], r.plan)


@check("call-ins get an ETA on the show timeline")
async def _():
    rate = 24_000
    r = _runner()
    r.room.clock.set_listening(1)
    r.room.clock.add_audio(30 * rate)        # 30 s queued: the next segment can still take it
    first, _ = r.add_comment("Jo", "one", "guest")
    second, _ = r.add_comment("Ana", "two", "guest")
    third, _ = r.add_comment("Bo", "three", "guest")
    assert first.eta == second.eta == 30 * rate         # the very next segment
    assert third.eta == (30 + 20 + 2 * 10) * rate       # behind a segment full of call-ins
    late = _runner()
    late.room.clock.set_listening(1)
    late.room.clock.add_audio(5 * rate)      # 5 s left: too late for the next segment
    c, _ = late.add_comment("Jo", "hi", "guest")
    assert c.eta == (5 + 20) * rate


@check("late input waits for the next segment instead of causing dead air")
async def _():
    r = _runner()
    d = _draft(r)
    r.add_comment("Jo", "hello", "guest")
    assert await r._wait_for_slot(d) == "stale"          # nobody playing: no rush, rewrite
    r.room.clock.set_listening(1)
    r.room.clock.add_audio(5 * 24_000)
    assert await r._wait_for_slot(d) == "ready"          # 5 s left can't fit a rewrite: voice it
    assert r._queued_comments()                          # ...and the call-in waits for the next one
    r.room.clock.add_audio(60 * 24_000)
    assert await r._wait_for_slot(d) == "stale"          # a minute of audio left: rewrite


@check("next-chapter context comes due when the beat moves on")
async def _():
    r = _runner()
    item = r.add_context(ContextItem(kind="text", name="n", text="t", when="next"))
    assert r._due_context() == ([], [])
    r.beat = 1
    assert r._due_context() == ([], [item])
    r.beat = 2
    assert r._due_context() == ([item], [])


@check("beats can't wrap early unless the show runs long")
async def _():
    r = _runner()  # 4 one-minute beats at 8.5 s a line: about 7 lines each

    def lines(n):
        return SegmentDraft(lines=[Line(speaker="A", text="hi")] * n, beat_complete=True)

    r._commit(_draft(r, segment=lines(2)))
    assert r.beat == 0                       # a minute planned, seconds used: held open
    r.room.clock.add_audio(55 * 24_000)
    r._commit(_draft(r, segment=lines(2)))
    assert r.beat == 1                       # 5 s of its minute left: under half a segment, move on
    r.room.clock.add_audio(95 * 24_000)
    r._commit(_draft(r, segment=lines(1)))
    assert r.beat == 2                       # 2:30 in, past the plan's 2:00 for beat 2: let it go


@check("segments aim at the configured length (20 s)")
def _():
    r = _runner()
    r.sec_per_line = 15.0                    # a solo deep dive
    assert r._segment_lines() == 2
    r.sec_per_line = 4.0                     # quick banter
    assert r._segment_lines() == Settings().lines_per_segment
    ctx = r._context()[0]
    assert ctx.words_wanted == 50 and "about 50 words" in prompts.writer_input(ctx, r.plan)
    r.add_comment("Jo", "hello", "guest")    # room to read and answer a call-in
    assert r._context()[0].words_wanted == 100


@check("comments are capped, deduped and attachments ride along")
async def _():
    r = _runner()
    c1, _ = r.add_comment("Jo", "hi", "guest", client_id="abc")
    again, _ = r.add_comment("Jo", "hi", "guest", client_id="abc")
    assert again is c1
    item = r.add_context(ContextItem(kind="photo", name="tree.png", text="a tree", when="now"))
    c2, _ = r.add_comment("Ana", "use this", "guest", context_id=item.id)
    r.link_comment(item, c2)
    ctx, offered_comments, offered_context, _ = r._context()
    assert ctx.context_now == [] and item.id in offered_context
    assert ctx.comments[1].attachment and ctx.comments[1].attachment.name == "tree.png"


# ---- rendering, mixing and music ---------------------------------------------------------

def _tone(seconds: float, rate: int, amp: float, freq: float = 30.0) -> np.ndarray:
    t = np.arange(int(seconds * rate)) / rate
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def _pcm(x: np.ndarray) -> bytes:
    return np.rint(np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()


def _mp3(seconds: float, rate: int = 24_000) -> bytes:
    from app.mixer import encode_mp3
    return encode_mp3(_pcm(_tone(seconds, rate, 0.3, 220)), rate, 64)


@check("a render's playhead keeps up with its audio")
def _():
    from app.render import RenderRoom
    voiced = []
    room = RenderRoom(1000, on_voiced=voiced.append)
    room.publish({"type": "chapter", "i": 0, "start": 0})
    room.publish({"type": "segment", "seq": 1, "start": 0, "lines": []})
    room.push_audio(1, b"\x01\x00" * 500)
    assert room.clock.ahead_s() == 0 and room.clock.live == 500     # never waits for a listener
    room.publish({"type": "segment_end", "seq": 1, "samples": 500})
    room.publish({"type": "error", "fatal": False, "message": "skipped"})
    assert room.segment_list()[0]["samples"] == 500 and room.chapters == {0: 0}
    assert len(room.voice) == 1000 and voiced == [0.5] and room.errors == ["skipped"] and room.fatal is None


@check("a show renders start to finish with nobody listening")
async def _():
    from app.render import RenderRoom

    class Stub:
        async def write_segment(self, *args, **kwargs):
            return SegmentDraft(lines=[Line(speaker="A", text="hello there")] * 3, beat_complete=True)

        async def stream_speech(self, lines, hosts):
            for _ in range(4):
                yield b"\x00\x01" * 6000            # a second of audio per segment, in pieces

    req = ShowRequest(source="x", style="calm", hosts=[{"name": "A"}], minutes=2, mode="recorded")
    plan = ShowPlan(title="T", tagline="t", hosts=[Host(name="A", persona="", voice="Kore")],
                    beats=[Beat(title=f"b{i}", notes="", minutes=0.01) for i in range(3)],
                    cold_open=[Line(speaker="A", text="Cold open.")])
    room = RenderRoom(24_000)
    runner = ShowRunner(req, "x", Stub(), Settings(), room, plan=plan)
    assert await asyncio.wait_for(runner.run(), 10) == "signed_off"
    segs = room.segment_list()
    assert segs[0]["lines"][0]["text"] == "Cold open." and segs[-1]["final"] and len(segs) >= 3
    assert all(b["start"] == a["start"] + a["samples"] for a, b in zip(segs, segs[1:]))    # contiguous
    assert sorted(room.chapters) == [0, 1, 2] and set(room.chapters.values()) <= {s["start"] for s in segs}
    assert len(room.voice) // 2 == sum(s["samples"] for s in segs) == room.clock.audio_end


@check("the mixer opens on the theme, stings a chapter, plays out, and says where everything moved")
def _():
    from app.mixer import INTRO_LEAD_S, OUTRO_PLAYOUT_S, STING_S, Cues, mix
    rate = 1000
    cues = Cues(intro=_tone(14, rate, 0.1), sting=_tone(3, rate, 0.1), outro=_tone(20, rate, 0.1))
    chapters = {0: 0, 1: 60 * rate, 2: 90 * rate}       # chapter 2 comes too soon after 1 for a sting
    m = mix(_pcm(_tone(120, rate, 0.3, 50)), chapters, cues, rate)
    intro, sting, playout = int(INTRO_LEAD_S * rate), int(STING_S * rate), int(OUTRO_PLAYOUT_S * rate)
    assert [(i.kind, i.at) for i in m.inserts] == [("intro", 0), ("sting", 60 * rate), ("outro", 120 * rate)]
    assert m.samples == 120 * rate + intro + sting + playout
    assert m.shift(0) == intro and m.shift(60 * rate - 1) == 60 * rate - 1 + intro
    assert m.shift(60 * rate) == 60 * rate + intro + sting
    assert m.chapter_start(0, 0) == 0 and m.chapter_start(1, 60 * rate) == 60 * rate + intro   # the sting opens it
    assert m.chapter_start(2, 90 * rate) == m.shift(90 * rate)
    assert [r["kind"] for r in m.regions] == ["intro", "sting", "outro"]
    assert (m.regions[1]["start"], m.regions[1]["end"]) == (60 * rate + intro, 60 * rate + intro + sting)
    assert m.regions[2]["end"] == m.samples


@check("music ducks under speech, and the limiter keeps peaks down")
def _():
    from app.mixer import DUCK_DB, INTRO_LEAD_S, PEAK, Cues, from_db, mix
    rate = 1000
    lead = int(INTRO_LEAD_S * rate)
    out = np.frombuffer(mix(bytes(2 * 60 * rate), {0: 0}, Cues(intro=_tone(14, rate, 0.1)), rate).pcm, "<i2") / 32768
    alone, under = np.abs(out[1000:lead - 500]).max(), np.abs(out[lead + 1000:lead + 4000]).max()
    assert math.isclose(under / alone, from_db(DUCK_DB), rel_tol=0.05)
    loud = _pcm(np.sign(_tone(30, rate, 1.0)))                       # a full-scale square wave
    pcm = mix(loud, {0: 0}, Cues(intro=_tone(14, rate, 0.9)), rate).pcm
    assert np.abs(np.frombuffer(pcm, "<i2")).max() / 32767 <= PEAK + 1e-4


@check("with no music the voice is only levelled")
def _():
    from app.mixer import SPEECH_RMS_DBFS, active_rms, from_db, mix
    rate = 1000
    m = mix(_pcm(_tone(10, rate, 0.05, 50)), {0: 0}, None, rate)
    assert m.inserts == [] and m.regions == [] and m.samples == 10 * rate and m.shift(500) == 500
    out = np.frombuffer(m.pcm, "<i2").astype(np.float32) / 32768
    assert math.isclose(active_rms(out, rate), from_db(SPEECH_RMS_DBFS), rel_tol=0.05)


@check("a theme becomes an intro, its punchiest bit and an outro, levelled")
def _():
    from app.mixer import MUSIC_RMS_DBFS, STING_S, active_rms, from_db
    from app.music import cues_from_theme
    rate = 1000
    c = cues_from_theme(_tone(30, rate, 0.5), rate)
    assert (len(c.intro), len(c.outro), len(c.sting)) == (14 * rate, 20 * rate, int(STING_S * rate))
    assert math.isclose(active_rms(c.intro, rate), from_db(MUSIC_RMS_DBFS), rel_tol=0.05)
    theme = _tone(30, rate, 0.05)
    theme[15 * rate:18 * rate] *= 4                                                   # the punchy bit
    punchy = cues_from_theme(theme, rate)
    assert np.abs(punchy.sting).max() > 3 * np.abs(punchy.intro).max()
    assert len(cues_from_theme(theme, rate, {"sting": [1, 2]}).sting) == rate          # a hand-picked window


@check("the music library picks by mood, falls back, skips what it can't play, and works empty")
def _():
    from app.music import Library
    d = Path(tempfile.mkdtemp(prefix="music-"))
    assert not Library.load(d).available and Library.load(d).pick("warm") is None
    for name in ("a.mp3", "b.mp3", "c.mp3"):
        (d / name).write_bytes(_mp3(1))
    packs = [{"id": "pop", "mood": "upbeat", "file": "a.mp3"},
             {"id": "folk", "mood": "warm", "also": ["calm"], "file": "b.mp3"},
             {"id": "folk2", "mood": "warm", "file": "c.mp3"},
             {"id": "ghost", "mood": "tech", "file": "missing.mp3"},
             {"id": "broken"}]
    (d / "manifest.json").write_text(json.dumps({"version": 1, "packs": packs}), encoding="utf-8")
    lib = Library.load(d)
    assert [p.id for p in lib.packs] == ["pop", "folk", "folk2"] and lib.available
    assert lib.pick("upbeat").id == "pop" and lib.pick("calm").id == "folk" and lib.pick("tech") is not None
    assert lib.pick("warm", seed="pod1").id == lib.pick("warm", seed="pod1").id
    assert {lib.pick("warm", seed=s).id for s in "abcdefgh"} == {"folk", "folk2"}        # ties are spread
    cues = lib.cues(lib.get("pop"), 24_000)
    assert abs(len(cues.intro) - 24_000) < 3_000 and lib.cues(lib.get("pop"), 24_000) is cues   # decoded once


@check("every music mood has a sound, and prompts never take user text")
def _():
    from app.catalog import MUSIC_MOODS
    from app.music import MOOD_MUSIC, music_prompt
    assert set(MOOD_MUSIC) == set(MUSIC_MOODS)
    assert all(music_prompt(m).startswith("Instrumental only, no vocals.") for m in MUSIC_MOODS)
    assert music_prompt("Taylor Swift") == music_prompt("warm")


# ---- voice memos: the brief, live research, and the episode's source -------------------

def _brief(**kw) -> "MemoBrief":
    from app.models import MemoBrief
    base = dict(usable=True, transcript="I keep wondering why the city sounds louder at night.",
                working_title="Louder at night", thesis="Night sounds louder.", key_ideas=["It feels louder"],
                questions=["Is it louder?", "Does it hurt sleep?"], research_queries=["night sound"])
    return MemoBrief(**{**base, **kw})


@check("a memo brief stays inside the catalog and the limits")
def _():
    from app.llm import _tidy_brief
    b = _tidy_brief(_brief(music_mood="Taylor Swift", format="huberman-lab",
                           research_queries=[" a ", "a", "", "b", "c", "d", "e", "f"]), max_queries=4)
    assert (b.music_mood, b.format, b.research_queries) == ("warm", "idea-breakdown", ["a", "b", "c", "d"])
    empty = _tidy_brief(_brief(transcript="  "), max_queries=4)
    assert not empty.usable and empty.reason


@check("a grounded answer's searches, cited pages and suggestions come from its steps")
def _():
    from app.llm import grounding
    note = lambda url, title="": {"type": "url_citation", "url": url, "title": title}  # noqa: E731
    interaction = {"steps": [
        {"type": "user_input", "content": [{"type": "text", "text": "q"}]},
        {"type": "google_search_call", "id": "1", "arguments": {"queries": ["night noise", "night noise ", "sleep"]}},
        {"type": "google_search_result", "call_id": "1", "result": [{"search_suggestions": f"<b>{i}</b>"} for i in range(7)]},
        {"type": "model_output", "content": [{"type": "text", "text": "...", "annotations": [
            note("https://www.who.int/x", "WHO guidelines"), note("https://www.who.int/x", "again"),
            note("https://vertexaisearch.cloud.google.com/grounding-api-redirect/Ab1", "nature.com"),
            note("javascript:alert(1)", "evil"), note("https:///nohost"), {"type": "place_citation"}]}]},
    ]}
    queries, sources, suggestions = grounding(interaction)
    assert queries == ["night noise", "sleep"] and len(suggestions) == 5
    assert [(s["domain"], s["title"]) for s in sources] == [("who.int", "WHO guidelines"), ("nature.com", "nature.com")]


@check("research findings are numbered, and malformed ones dropped")
def _():
    from types import SimpleNamespace
    from app.llm import _dossier
    interaction = SimpleNamespace(model_dump=lambda mode=None: {"steps": []})
    data = {"summary": " S ", "findings": [
        {"claim": "A.", "outlet": "Reuters", "confidence": "solid"}, "not a finding",
        {"claim": "B.", "outlet": " ", "confidence": "solid"}, {"claim": "C.", "outlet": "AP", "confidence": "odd"},
        {"claim": "D.", "outlet": "BBC", "confidence": "thin", "answers": [2]}], "disagreements": ["x", " "]}
    d = _dossier(data, interaction, searched_at=5.0)
    assert d.ok and [(f.id, f.outlet) for f in d.findings] == [(1, "Reuters"), (2, "BBC")]
    assert d.summary == "S" and d.disagreements == ["x"] and d.searched_at == 5.0
    assert not _dossier({"findings": []}, interaction, 0).ok


@check("the episode's source carries the memo, then each finding with its outlet")
def _():
    from app.models import Finding, ResearchDossier
    dossier = ResearchDossier(ok=True, summary="Mostly true.", searched_at=1_760_000_000, findings=[
        Finding(id=1, claim="Inversions carry sound.", outlet="Acoustical Society", date="2023", answers=[1]),
        Finding(id=2, claim="It's debated.", outlet="Nature", confidence="mixed"),
        Finding(id=3, claim="Left out.", outlet="Blog")], unanswered=["Why exactly?"])
    s = prompts.memo_source(_brief(), dossier, "Ana", excluded={3})
    assert s.startswith("VOICE MEMO from Ana") and "ANA'S QUESTIONS:\n1. Is it louder?" in s
    assert "[R1] Inversions carry sound. — Acoustical Society (2023) (question 1)" in s
    assert "[R2] It's debated. — Nature [sources disagree]" in s and "Left out" not in s
    assert "STILL UNCLEAR:\n- Why exactly?" in s and "October" in s
    fallback = prompts.memo_source(_brief(), ResearchDossier(ok=False), "Ana")
    assert "LIVE RESEARCH: none came back" in fallback and "[R" not in fallback


@check("memo prompts and schemas offer exactly the catalog's formats and moods")
def _():
    from app.catalog import MUSIC_MOODS, TEMPLATES
    schema = prompts.memo_schema(5)["properties"]
    assert schema["format"]["enum"] == [t["id"] for t in TEMPLATES] and schema["music_mood"]["enum"] == MUSIC_MOODS
    assert schema["research_queries"]["maxItems"] == 5 and "2 to 5 web searches" in prompts.memo_system(5)
    assert all(t["id"] in prompts.memo_system(5) for t in TEMPLATES)
    assert prompts.memo_research_schema()["properties"]["findings"]["items"]["required"] == ["claim", "outlet", "confidence"]
    assert ("plain notes" in prompts.memo_research_system(5, notes=True)
            and "plain notes" not in prompts.memo_research_system(5))
    direction = prompts.memo_direction("Ana")
    assert "Ana's memo" in direction and "pre-recorded" in direction and len(direction) < 4_000


# ---- making memo pods, and every pod's intro ------------------------------------------------

def _music_library(moods=("warm", "calm")) -> "Library":
    from app.music import Library
    d = Path(tempfile.mkdtemp(prefix="music-"))
    packs = []
    for mood in moods:
        (d / f"{mood}.mp3").write_bytes(_mp3(30))
        packs.append({"id": f"{mood}-pack", "label": mood.title(), "mood": mood, "file": f"{mood}.mp3"})
    (d / "manifest.json").write_text(json.dumps({"version": 1, "packs": packs}), encoding="utf-8")
    return Library.load(d)


@check("memo pods: talk time leaves room for the music; credit goes to a first name")
def _():
    from app.memo import credit_name, voice_minutes
    assert voice_minutes(15, True) == 14 and voice_minutes(15, False) == 15 and voice_minutes(2, True) == 2
    assert credit_name("", "Ana Lopez") == "Ana" and credit_name(" DJ Ana ", "x") == "DJ Ana"
    assert credit_name("", " ") == "the creator"


@check("a memo pod's format: your template, else your vibe or style, else the memo's pick")
def _():
    from app.catalog import PRESETS_BY_ID, TEMPLATES_BY_ID
    from app.memo import build_request
    from app.models import MemoOptions
    brief = _brief(format="debate-night", language="Spanish")
    intro = {"show_name": "Walk & Talk", "intro_line": "ideas from the sidewalk"}
    r = build_request(brief, MemoOptions(), "SRC", credit="Ana", intro=intro)
    assert r.style == TEMPLATES_BY_ID["debate-night"]["style"] and [h.name for h in r.hosts] == ["Professor Arthur Hale", "Zoe Park"]
    assert (r.mode, r.language, r.show_name, r.intro_line) == ("recorded", "Spanish", "Walk & Talk", "ideas from the sidewalk")
    assert "Ana's memo" in r.direction and r.source_names == ["Voice memo by Ana"] and r.minutes == 15
    r = build_request(brief, MemoOptions(template="couple-chat", vibe="gossip"), "SRC", credit="Ana", intro=None)
    assert r.style_label == "Married couple chat" and r.hosts[0].name == "Mia" and r.show_name == ""
    r = build_request(brief, MemoOptions(vibe="gossip"), "SRC", credit="Ana", intro=None)
    assert r.vibe == "gossip" and r.style == PRESETS_BY_ID["gossip"]["prompt"] and r.hosts[0].name == "Professor Arthur Hale"
    r = build_request(brief, MemoOptions(style="Very calm.", hosts=[{"name": "Solo"}], minutes=5), "SRC",
                      credit="Ana", intro=None)
    assert r.style == "Very calm." and [h.name for h in r.hosts] == ["Solo"] and r.minutes == 5


@check("outline edits keep beat lengths, and a changed outline loses its cold open")
def _():
    from app.memo import apply_edits
    from app.models import ProduceMemo
    plan = ShowPlan(title="T", tagline="t", hosts=[Host(name="A", persona="", voice="Kore")],
                    beats=[Beat(title="Hook", notes="n1", minutes=2), Beat(title="Middle", notes="n2", minutes=6),
                           Beat(title="End", notes="n3", minutes=2)], cold_open=[Line(speaker="A", text="Hi")])
    same = [{"title": b.title, "notes": b.notes} for b in plan.beats]
    kept = apply_edits(plan, ProduceMemo(title="New title", beats=same))
    assert kept.title == "New title" and kept.cold_open and plan.title == "T"
    edited = apply_edits(plan, ProduceMemo(beats=[same[0], {"title": "Brand new", "notes": "x"}, same[2]]))
    assert [b.minutes for b in edited.beats] == [2, 10 / 3, 2] and edited.cold_open == []


async def _memo_world(credits: int = 30):
    from app.memo import Renders
    s = LocalStore(tempfile.mkdtemp(prefix="memo-"))
    acc = Accounts(s, admins=set(), signup_credits=credits)
    await acc.sign_in({"uid": "ann", "email": "ann@example.com", "name": "Ann Lee"})
    return s, acc, Renders(1)


@check("settling a pod's credits is worked out from its ledger, so it never refunds twice")
async def _():
    from app.memo import settle
    s, acc, _ = await _memo_world()
    await acc.adjust_credits("ann", -15, reason="pod", show_id="p1")
    await acc.adjust_credits("ann", -2, reason="music", show_id="p1")
    assert await settle(s, acc, "ann", "p1", keep=11, note="x") == 6
    assert await settle(s, acc, "ann", "p1", keep=11, note="x") == 0 and (await acc.get("ann")).credits == 19
    assert await settle(s, acc, "ann", "p1", keep=0, note="x") == 11 and (await acc.get("ann")).credits == 30


@check("after a restart, memo pods being made fail with their credits back; reviews wait")
async def _():
    from app.memo import sweep
    s, acc, _ = await _memo_world()
    for sid, status, kind in (("m1", "rendering", "memo"), ("m2", "review", "memo"), ("l1", "live", "pod")):
        await s.create_show({"id": sid, "owner_uid": "ann", "status": status, "kind": kind, "render": {"stage": "voicing"}})
    await acc.adjust_credits("ann", -10, reason="pod", show_id="m1")
    assert await sweep(s, acc) == 1 and await sweep(s, acc) == 0
    m1 = await s.get_show("m1")
    assert m1["status"] == "failed" and "restarted" in m1["render"]["error"] and (await acc.get("ann")).credits == 30
    assert (await s.get_show("m2"))["status"] == "review" and (await s.get_show("l1"))["status"] == "live"


@check("renders take turns, first come first served, and say where you are in line")
async def _():
    from app.memo import Renders

    class Job:
        def __init__(self, n):
            self.id, self.uid, self.told = f"j{n}", f"u{n}", []

        def waiting(self, ahead):
            self.told.append(ahead)

    renders, order = Renders(1), []

    async def go(job, hold):
        async with renders.slot(job):
            order.append(job.id)
            await asyncio.sleep(hold)

    jobs = [Job(n) for n in range(3)]
    await asyncio.gather(go(jobs[0], 0.05), go(jobs[1], 0), go(jobs[2], 0))
    assert order == ["j0", "j1", "j2"] and set(jobs[1].told) == {0} and jobs[2].told == [1, 0]   # 1 ahead, then next


@check("a pod's theme: your saved music, a pack, or the library's pick; none when asked")
async def _():
    from app.music import theme_for
    lib = _music_library()
    s = LocalStore(tempfile.mkdtemp(prefix="theme-"))
    await s.put_user_file("ann", "music-abc.mp3", _mp3(30), "audio/mpeg")
    await s.put_item("ann", "music", {"id": "abc", "label": "Ann's theme", "file": "music-abc.mp3"})
    kw = dict(library=lib, store=s, uid="ann", seed="pod1", rate=24_000)
    cues, info = await theme_for("auto", mood="calm", **kw)
    assert info == {"source": "library", "pack_id": "calm-pack", "label": "Calm", "license": ""} and len(cues.intro)
    assert (await theme_for("warm-pack", mood="calm", **kw))[1]["pack_id"] == "warm-pack"
    cues, info = await theme_for("mine:abc", mood="calm", **kw)
    assert info["source"] == "mine" and info["label"] == "Ann's theme" and len(cues.outro)
    assert (await theme_for("mine:gone", mood="calm", **kw))[1]["source"] == "library"
    assert await theme_for("none", mood="calm", **kw) == (None, {"source": "none"})
    from app.music import Library
    assert (await theme_for("auto", **{**kw, "library": Library(Path("."), [])}, mood="calm"))[0] is None


@check("every pod's intro: the hosts welcome listeners, to your show by name if you have one")
def _():
    from app.catalog import MUSIC_MOOD_FOR, MUSIC_MOODS, PRESETS_BY_ID, TEMPLATES_BY_ID, music_mood_for
    r = _runner()
    p = prompts.planner_system(r.req, "SRC")
    assert "the episode's intro" in p and "welcome the listeners," in p and "introduce themselves" in p
    named = r.req.model_copy(update={"show_name": "Walk & Talk", "intro_line": "ideas from the sidewalk"})
    p = prompts.planner_system(named, "SRC")
    assert 'welcome the listeners to "Walk & Talk"' in p and 'keeping its words: "ideas from the sidewalk"' in p
    assert 'T (an episode of "Walk & Talk")' in prompts.writer_system(named, r.plan, "S", "STYLE", [])
    assert "SHOW: T. t" in prompts.writer_system(r.req, r.plan, "S", "STYLE", [])
    assert "welcome the listeners" in prompts.writer_input(r._context()[0], r.plan)    # no cold open: writers open
    assert set(MUSIC_MOOD_FOR) == set(PRESETS_BY_ID) | set(TEMPLATES_BY_ID) and set(MUSIC_MOOD_FOR.values()) <= set(MUSIC_MOODS)
    assert music_mood_for("gossip", "debate-night") == "newsy" and music_mood_for(None) == "warm"


@check("a live pod opens on its theme, streamed before the first segment")
async def _():
    from app.mixer import LIVE_INTRO_S, intro_sting
    from app.room import ShowRoom
    rate = 24_000
    sting = intro_sting(_tone(14, rate, 0.1), rate)
    out = np.frombuffer(sting, "<i2")
    assert len(out) == int(LIVE_INTRO_S * rate) and out[0] == 0 and abs(int(out[-1])) < 50   # fades in and out

    class Planning:
        async def plan_show(self, *args):
            await asyncio.sleep(3600)

    s = LocalStore(tempfile.mkdtemp(prefix="room-"))
    doc = {"id": "live1", "owner_uid": "ann", "vibe": None, "style_label": "", "accent": "#2F6BD0"}
    await s.create_show(doc)
    req = ShowRequest(source="x", style="calm", hosts=[{"name": "A"}], minutes=2)
    room = ShowRoom(doc=doc, request=req, source="x", gemini=Planning(), settings=Settings(), store=s,
                    on_closed=lambda _id: None, intro=sting)
    await asyncio.sleep(0.05)
    assert room.clock.audio_end == len(out) and room.pcm.since(0)[0][:2] == (0, 0) and room.segments == {}
    room.end_now("stopped")
    await asyncio.wait_for(room.finalized.wait(), 5)
    room.close()
    assert (await s.get_show("live1"))["samples"] == len(out)


class _StubGemini:
    """Every model call a memo pod makes, canned. Speech is 10 s of tone a segment."""

    def __init__(self, usable=True, music_fails=False):
        self.usable, self.music_fails, self.calls = usable, music_fails, []

    async def analyze_memo(self, audio, mime, *, creator, seconds=None):
        self.calls.append(("analyze", mime, creator))
        return _brief(usable=self.usable, reason="" if self.usable else "No speech in it.", music_mood="calm")

    async def research_memo(self, brief, *, max_queries):
        from app.models import Finding, ResearchDossier, WebSource
        self.calls.append(("research",))
        return ResearchDossier(ok=True, findings=[Finding(id=1, claim="It is louder.", outlet="Reuters")],
                               sources=[WebSource(title="r", url="https://reuters.com/x", domain="reuters.com")])

    async def plan_show(self, req, source):
        self.calls.append(("plan", req.mode, "[R1]" in source))
        return ShowPlan(title="Louder at Night", tagline="t", about="About it.",
                        hosts=[Host(name="Ivy", persona="", voice="Autonoe")],
                        beats=[Beat(title=f"b{i}", notes="", minutes=1) for i in range(3)],
                        cold_open=[Line(speaker="Ivy", text="Welcome!")])

    async def write_segment(self, ctx, req, plan, source, style, context, thinking=None):
        self.calls.append(("write", req.mode, req.minutes))
        return SegmentDraft(lines=[Line(speaker="Ivy", text="More.")] * 3, beat_complete=True)

    async def stream_speech(self, lines, hosts):
        yield _pcm(_tone(10, 24_000, 0.2, 200))

    async def generate_music(self, prompt):
        self.calls.append(("music",))
        if self.music_fails:
            raise RuntimeError("blocked")
        return _mp3(30), "audio/mpeg"


async def _make_memo_pod(gemini, *, music="auto", review=False, credits=30):
    from app.memo import MemoJob, new_doc
    from app.models import MemoOptions
    s, acc, renders = await _memo_world(credits)
    opts = MemoOptions(minutes=3, music=music, review=review)
    doc = new_doc("memo1", uid="ann", owner_name="Ann Lee", opts=opts, intro={"show_name": "", "music": "auto"},
                  memo={"file": "memo.webm", "mime": "audio/webm", "bytes": 4, "credit": "Ann"},
                  shared_with=[], album_ids=[], tags=[])
    await s.create_show(doc)
    await s.put_show_file("memo1", "memo.webm", b"\x1a\x45\xdf\xa3", "audio/webm")
    await acc.adjust_credits("ann", -3, reason="pod", show_id="memo1")
    if music == "generate":
        await acc.adjust_credits("ann", -2, reason="music", show_id="memo1")
    job = MemoJob(doc, store=s, accounts=acc, gemini=gemini, settings=Settings(), library=_music_library(),
                  renders=renders)
    job.start("prepare")
    await asyncio.wait_for(job.task, 60)
    return s, acc, doc


@check("a memo becomes a finished pod: researched, voiced, scored, every start shifted")
async def _():
    from app.mixer import INTRO_LEAD_S
    gemini = _StubGemini()
    s, acc, doc = await _make_memo_pod(gemini)
    saved = await s.get_show("memo1")
    assert saved["status"] == "finished" and saved["render"]["stage"] == "done" and saved["audio"]["bytes"] > 0
    assert ("plan", "recorded", True) in gemini.calls                    # the research reached the source
    assert {c[2] for c in gemini.calls if c[0] == "write"} == {2}         # 3 minutes asked, 2 of talk + music
    segs = (await s.load_children("memo1"))["segments"]
    assert segs[0]["start"] == int(INTRO_LEAD_S * 24_000) and segs[0]["lines"][0]["text"] == "Welcome!"
    assert saved["beats"][0]["start"] == 0 and saved["music"]["source"] == "library"
    assert saved["music"]["regions"][0]["kind"] == "intro" and saved["samples"] > sum(x["samples"] for x in segs)
    assert saved["show_notes"]["credit"] == "Made from a voice memo by Ann." and saved["show_notes"]["sources"]
    used = math.ceil(saved["duration_s"] / 60)
    assert (await acc.get("ann")).credits == 30 - used and saved["credits_refunded"] == 3 - used


@check("original music is kept for its owner; when it fails, the library steps in and credits come back")
async def _():
    s, acc, doc = await _make_memo_pod(_StubGemini(), music="generate")
    saved = await s.get_show("memo1")
    tracks = await s.list_items("ann", "music")
    assert saved["music"]["source"] == "generated" and tracks and tracks[0]["show_id"] == "memo1"
    assert await s.get_user_file("ann", tracks[0]["file"])
    assert (await acc.get("ann")).credits == 30 - math.ceil(saved["duration_s"] / 60) - 2
    s, acc, doc = await _make_memo_pod(_StubGemini(music_fails=True), music="generate")
    saved = await s.get_show("memo1")
    assert saved["music"]["source"] == "library" and (await acc.get("ann")).credits == 30 - math.ceil(saved["duration_s"] / 60)


@check("a memo held for review stops at the outline; an unusable memo fails with its credits back")
async def _():
    gemini = _StubGemini()
    s, acc, doc = await _make_memo_pod(gemini, review=True)
    saved = await s.get_show("memo1")
    assert saved["status"] == "review" and saved["plan_draft"]["title"] == "Louder at Night"
    assert not any(c[0] == "write" for c in gemini.calls) and await s.get_text("memo1", "source.txt")
    s, acc, doc = await _make_memo_pod(_StubGemini(usable=False))
    saved = await s.get_show("memo1")
    assert saved["status"] == "failed" and saved["render"]["error"] == "No speech in it."
    assert (await acc.get("ann")).credits == 30


# ---- prompts ---------------------------------------------------------------------------

@check("a chosen persona reaches the planner and survives it")
def _():
    from app.llm import _reconcile_hosts
    req = ShowRequest(source="x", style="calm", minutes=4,
                      hosts=[{"name": "Dr. Vance", "voice": "Kore", "persona": "A precise neuroscientist."}, {}])
    assert 'persona (keep it' in prompts.planner_system(req, "x") and "A precise neuroscientist." in prompts.planner_system(req, "x")
    planned = [Host(name="Z", persona="Planner idea", voice="Puck"), Host(name="Y", persona="Other", voice="Puck")]
    hosts = _reconcile_hosts(req, planned)
    assert hosts[0].persona == "A precise neuroscientist." and hosts[1].persona == "Other"
    assert hosts[0].name == "Dr. Vance" and hosts[1].voice != hosts[0].voice


@check("templates use real voices and stay within two hosts")
def _():
    from app.catalog import TEMPLATES, VOICES
    assert len(TEMPLATES) >= 6
    for t in TEMPLATES:
        assert 1 <= len(t["hosts"]) <= 2 and all(h["voice"] in VOICES for h in t["hosts"]), t["id"]
        assert t["style"] and t["minutes"] in (5, 10, 15)


@check("a template sets up a request the way the Create screen does")
def _():
    from app.catalog import TEMPLATES, VOICE_GENDER, template_request
    for t in TEMPLATES:
        fields = template_request(t["id"])
        req = ShowRequest(source="x", **fields)
        assert (req.style, req.style_label, req.accent, req.vibe) == (t["style"], t["label"], t["accent"], None)
        assert [h.name for h in req.hosts] == [h["name"] for h in t["hosts"]]
        # a studio voice of the host's gender, or (house voices on) its designed voice with that studio voice standing in
        assert all(VOICE_GENDER[h.voice] == h.gender if h.voice in VOICE_GENDER else
                   (h.voice.startswith("voice_") and VOICE_GENDER[h.fallback] == h.gender) for h in req.hosts)
    fields["hosts"][0]["name"] = "changed"
    assert TEMPLATES[-1]["hosts"][0]["name"] != "changed" and template_request("nope") is None


@check("recorded episodes drop the live-only rules and follow their direction")
def _():
    r = _runner()
    live_w = prompts.writer_system(r.req, r.plan, "SRC", "STYLE", [])
    live_p = prompts.planner_system(r.req, "SRC")
    head = prompts.source_block("SRC")
    assert live_w.startswith(head + prompts.WRITER_INTRO["live"]) and "Listener comments:" in live_w
    assert "EPISODE DIRECTION" not in live_w + live_p and "live audio show" in live_p
    rec = r.req.model_copy(update={"mode": "recorded", "direction": "Credit Ana's memo."})
    w = prompts.writer_system(rec, r.plan, "SRC", "STYLE", [])
    p = prompts.planner_system(rec, "SRC")
    assert w.startswith(head + prompts.WRITER_INTRO["recorded"]) and "Listener comments" not in w
    assert not re.search(r"\blive\b", w, re.IGNORECASE)
    assert w.index("SOURCE:") < w.index("HOSTS:") < w.index("EPISODE DIRECTION:\nCredit Ana's memo.")
    assert "pre-recorded" in p and p.index("EPISODE DIRECTION:\nCredit Ana's memo.\n") < p.index("\nSTYLE:\n")


@check("every template host and premade persona has a voice of their gender")
def _():
    from app.catalog import PERSONA_PRESETS, TEMPLATES, VOICE_GENDER
    hosts = [h for t in TEMPLATES for h in t["hosts"]] + PERSONA_PRESETS
    assert all(VOICE_GENDER[h["voice"]] == h["gender"] for h in hosts), [
        h["name"] for h in hosts if VOICE_GENDER[h["voice"]] != h["gender"]]
    assert sum(g == "female" for g in VOICE_GENDER.values()) == 14 and len(VOICE_GENDER) == 30


@check("the cast: 18 house hosts, a voice each, and every template is cast from them")
def _():
    from app.catalog import CAST, CAST_BY_ID, PERSONA_PRESETS, TEMPLATES, TEMPLATES_BY_ID
    assert len(CAST) == 18 and PERSONA_PRESETS is CAST
    assert len({c["voice"] for c in CAST}) == 18 and len({c["name"] for c in CAST}) == 18 and len(CAST_BY_ID) == 18
    assert all(c[k] for c in CAST for k in ("persona", "likes", "specialties", "skills"))
    for t in TEMPLATES:
        assert "cast" not in t and t["hosts"]
        for h in t["hosts"]:
            member = CAST_BY_ID[h["cast"]]
            assert (h["name"], h["voice"], h["gender"]) == (member["name"], member["voice"], member["gender"])
            HostRequest(**{k: v for k, v in h.items() if k != "cast"})        # fits what a pod is asked for
    debate = TEMPLATES_BY_ID["debate-night"]["hosts"]
    assert [h["name"] for h in debate] == ["Professor Arthur Hale", "Zoe Park"]
    assert debate[0]["persona"].startswith(CAST_BY_ID["historian"]["persona"]) and "Argues for the motion" in debate[0]["persona"]


@check("casting: voices follow gender; a voice you pick wins")
def _():
    from app.catalog import VOICE_GENDER
    from app.llm import _reconcile_hosts
    planned = [Host(name="Elena", persona="", voice="Sadaltager", gender="female"),   # planner slipped up
               Host(name="Ben", persona="", voice="Erinome", gender="male")]
    hosts = _reconcile_hosts(ShowRequest(source="x", style="y", hosts=[{}, {}]), planned)
    assert [VOICE_GENDER[h.voice] for h in hosts] == ["female", "male"] and hosts[0].voice != hosts[1].voice
    # a persona's gender beats the planner's; a chosen voice beats both
    req = ShowRequest(source="x", style="y", hosts=[{"gender": "male", "likes": "jazz"}, {"voice": "Kore"}])
    hosts = _reconcile_hosts(req, planned)
    assert hosts[0].gender == "male" and VOICE_GENDER[hosts[0].voice] == "male" and hosts[0].likes == "jazz"
    assert hosts[1].voice == "Kore" and hosts[1].gender == "female"
    # two hosts never share a voice, even when the planner gives both the same one
    same = [Host(name="A", persona="", voice="Kore", gender="female"), Host(name="B", persona="", voice="Kore", gender="female")]
    a, b = _reconcile_hosts(ShowRequest(source="x", style="y", hosts=[{}, {}]), same)
    assert a.voice == "Kore" and b.voice != "Kore" and VOICE_GENDER[b.voice] == "female"


@check("stats: unique listeners, drop-off, replays; the owner never counts")
def _():
    from app.stats import summarize
    doc = {"owner_uid": "me", "duration_s": 600, "counts": {"hearts": 7}}
    sessions = [
        {"id": "1", "kind": "live", "uid": "bo", "name": "Bo", "joined_at": 10, "left_at": 100,
         "join_pos": 0, "leave_pos": 130, "listened_s": 120},
        {"id": "2", "kind": "live", "uid": "bo", "name": "Bo", "joined_at": 200, "left_at": 700,
         "join_pos": 190, "leave_pos": 600, "listened_s": 400, "to_end": True},            # came back, stayed
        {"id": "3", "kind": "live", "uid": None, "lid": "anon1", "joined_at": 20, "left_at": 90,
         "join_pos": 10, "leave_pos": 75, "listened_s": 65},                               # left in minute 1
        {"id": "4", "kind": "live", "uid": "me", "name": "Me", "listened_s": 600},        # the owner
        {"id": "5", "kind": "replay", "uid": "cy", "name": "Cy", "joined_at": 900, "left_at": 1200,
         "join_pos": 0, "leave_pos": 300, "listened_s": 290},
    ]
    st = summarize(doc, sessions, timeline=[[0, 1], [10, 2], [20, 1]], comments=3)
    assert st["live"]["unique"] == 2 and st["live"]["signed_in"] == 1 and st["live"]["anonymous"] == 1
    assert st["live"]["peak"] == 2 and st["live"]["stayed_to_end"] == 1
    assert st["live"]["dropoff"] == [{"minute": 1, "left": 1}]                            # Bo came back, so only anon left
    assert st["live"]["listened_s"] == 585 and st["replays"]["plays"] == 1 and st["replays"]["avg_completion"] == 0.5
    names = [p["name"] for p in st["people"]]
    assert names == ["Bo", "Cy"] and "Me" not in names and st["engagement"]["hearts"] == 7


@check("writer system puts the source before the style, and context before the style")
def _():
    r = _runner()
    items = [ContextItem(id=1, kind="photo", name="tree.png", text="TREE", when="background", added_by="Ana")]
    s = prompts.writer_system(r.req, r.plan, "SOURCE TEXT", "THE STYLE", items)
    assert s.index("SOURCE TEXT") < s.index("TREE") < s.rindex("THE STYLE")
    assert "background: use silently" in s and s.rstrip().endswith("THE STYLE")


@check("the planner, the writers and the re-planner all open with the same source, for the cache")
def _():
    r = _runner()
    src = "A LONG SOURCE {with braces} " * 50
    head = prompts.source_block(src)
    calls = [prompts.planner_system(r.req, src), prompts.writer_system(r.req, r.plan, src, "STYLE", []),
             prompts.replan_system(r.req, r.plan, src, "STYLE", "go left", 4.0, 1)]
    assert all(c.startswith(head) and c.count("SOURCE:\n<<<") == 1 for c in calls)
    # a restyle or new context changes only what comes after the source
    later = prompts.writer_system(r.req, r.plan, src, "NEW STYLE",
                                  [ContextItem(id=1, kind="text", name="n", text="NEW", when="now", added_by="Ana")])
    assert later.startswith(head) and later[: len(head)] == calls[1][: len(head)]


# ---- how a live co-host hears you: the call's language, and its names in the vocabulary --

@check("co-host hearing: language names map to BCP-47; key terms keep names, drop sentence openers")
def _():
    from app.catalog import language_code
    from app.notes import key_terms
    assert [language_code(x) for x in ("English", " tagalog ", "en-PH", "Klingon", "")] == [
        "en", "fil", "en-PH", None, None]
    terms = key_terms("Is sourdough worth it? The judges at Major League Hacking saw GPT-5 and Q3 numbers.",
                      "Daniel Reyes judged it. Then Daniel Reyes won in 2026.")
    assert terms[0] == "Daniel Reyes"                         # the most frequent first
    assert {"Major League Hacking", "GPT-5", "Q3"} <= set(terms)
    assert not {"Is", "The", "Then", "2026"} & set(terms)
    assert key_terms("x " * 10, limit=5) == [] and len(key_terms(" ".join(f"Name{i}" for i in range(99)), limit=7)) == 7


@check("co-host hearing: the call's language and names reach the session; unknown language guesses")
def _():
    from app.cohost import CohostSession

    class FakeGemini: ...

    async def run():
        req = CohostRequest(host=HostRequest(name="Zoe Park"), topic="Pricing at Acme Corp", language="English")
        s = CohostSession(doc={"id": "c1", "intro": {"show_name": "Walk & Talk"}}, request=req,
                          host=cast_cohost(req.host), you="Marc", notes="Acme Corp raised prices in Q3.",
                          gemini=FakeGemini(), settings=Settings(), store=None, on_closed=lambda _id: None)
        try:
            assert s.languages == ["en"]
            assert s.vocabulary[:3] == ["Marc", "Zoe Park", "Walk & Talk"] and "Acme Corp" in s.vocabulary
        finally:
            for t in (s._main, s._ticker):
                t.cancel()
        req2 = req.model_copy(update={"language": "Klingon"})
        s2 = CohostSession(doc={"id": "c2"}, request=req2, host=cast_cohost(req2.host), you="Marc", notes="",
                           gemini=FakeGemini(), settings=Settings(), store=None, on_closed=lambda _id: None)
        for t in (s2._main, s2._ticker):
            t.cancel()
        assert s2.languages == []
    return run()


# ---- long notes for a live co-host: a brief, and a lookup over all of them ---------------

@check("notes: passages break between paragraphs, then sentences, and stay under the size")
def _():
    from app.notes import passages
    text = "Short one.\n\nAnother short one.\n\n" + " ".join(f"Sentence {i} is here." for i in range(60)) + "\n\n" + "x" * 250
    parts = passages(text, size=100)
    assert all(len(p) <= 100 for p in parts)
    assert parts[0].startswith("Short one.\n\nAnother short one.\n\nSentence 0")   # small pieces share a passage
    assert any(p.startswith("Sentence ") and p.endswith("here.") for p in parts)   # cut between sentences
    assert "".join(p for p in parts if set(p) == {"x"}) == "x" * 250  # an unbreakable run is cut, nothing lost


@check("notes: a lookup finds the matching passages, in the notes' order")
def _():
    from app.notes import NotesIndex
    filler = "\n\n".join(f"Paragraph {i}: sourdough is flour, water, salt and patience." for i in range(300))
    notes = (filler + "\n\nGrandma Rosa kept the house loaf at 78 percent hydration.\n\n" + filler
             + "\n\nHer starters were fed twice a day with rye.")
    idx = NotesIndex(notes)
    found = idx.search("house loaf hydration")
    assert found and "78 percent" in found[0]
    assert any("rye" in p for p in idx.search("how often was the starter fed"))   # starters ~ starter
    both = idx.search("rye starters hydration")
    assert "78 percent" in both[0] and "rye" in both[-1]                          # in the notes' order
    assert idx.search("quantum chromodynamics") == [] and NotesIndex("").search("anything") == []


@check("notes: one brief per person, reused for the same notes; new notes replace it; failures aren't kept")
async def _():
    from app.notes import Briefs
    briefs, calls = Briefs(), []

    async def make(text, delay=0.05, fail=False):
        calls.append(text)
        await asyncio.sleep(delay)
        if fail:
            raise RuntimeError("model down")
        return f"BRIEF of {text}"

    first = briefs.job("u1", "notes A", lambda: make("notes A", delay=0.2))
    assert await briefs.get("u1", "notes A", lambda: make("notes A"), timeout=2) == "BRIEF of notes A"
    assert calls == ["notes A"] and briefs.has("u1", "notes A") and first.done()
    slow = briefs.job("u1", "notes B", lambda: make("notes B", delay=5))
    await briefs.get("u1", "notes C", lambda: make("notes C"), timeout=2)       # newer notes replace B
    await asyncio.sleep(0)
    assert slow.cancelled() and not briefs.has("u1", "notes B") and briefs.has("u1", "notes C")
    assert await briefs.get("u2", "notes D", lambda: make("notes D", fail=True), timeout=2) is None
    assert await briefs.get("u2", "notes D", lambda: make("notes D"), timeout=2) == "BRIEF of notes D"   # retried
    assert await briefs.get("u3", "notes E", lambda: make("notes E", delay=5), timeout=0.05) is None    # too slow


@check("co-host: long notes come as a brief, with the check_notes tool to look up the rest")
def _():
    from google.genai import types
    from app.llm import CHECK_NOTES, ToolCall, _live_events
    req = CohostRequest(host=HostRequest(name="Nova"), topic="Bread")
    host = cast_cohost(req.host)
    briefed = prompts.cohost_system(req, host, "Marc", "THE BRIEF", lookup=True)
    whole = prompts.cohost_system(req, host, "Marc", "ALL THE NOTES")
    assert "THE BRIEF" in briefed and "check_notes" in briefed and "check_notes" not in whole
    assert CHECK_NOTES.name == "check_notes" and "query" in CHECK_NOTES.parameters.required
    msg = types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
        types.FunctionCall(id="fc1", name="check_notes", args={"query": "hydration"})]))
    assert _live_events(msg) == [ToolCall("fc1", "check_notes", {"query": "hydration"})]


# ---- co-hosting: recording a call and editing it into an episode ----------------------

R, M = ed.RATE, ed.MIC_RATE


def _tone(seconds: float, rate: int, amp: float = 0.3, f: float = 220.0) -> bytes:
    t = np.arange(int(seconds * rate)) / rate
    return ed.float_to_pcm((amp * np.sin(2 * np.pi * f * t)).astype(np.float32))


def _quiet(seconds: float, rate: int) -> bytes:
    return b"\x00\x00" * int(seconds * rate)


def _conversation() -> ed.Take:
    """You talk (1 s), the co-host answers (2 s) while you listen, you talk again (1 s)."""
    take = ed.Take()
    take.add_mic(_tone(1, M) + _quiet(1, M))
    take.add_ai_audio(_tone(2, R, f=330))
    take.add_ai_text("Great point. Tell me more!")
    take.finish_turn()
    take.add_mic(_quiet(2, M) + _tone(1, M) + _quiet(1, M))
    return take


@check("co-host: the mic is upsampled to 24 kHz without changing its length in time")
def _():
    x = ed.upsample_mic(np.zeros(M, np.float32))
    assert len(x) == R
    assert len(ed.upsample_mic(np.zeros(0, np.float32))) == 0


@check("co-host: speech spans find talk between silences")
def _():
    x = ed.pcm_to_float(_quiet(1, R) + _tone(2, R) + _quiet(1, R))
    spans = ed.speech_spans(x, -50.0)
    assert len(spans) == 1
    s, e = spans[0]
    assert abs(s - R) <= ed.FRAME and abs(e - 3 * R) <= ed.FRAME


@check("co-host: a take places each answer where it started playing, back to back")
def _():
    take = ed.Take()
    take.add_mic(_quiet(2, M))
    turn, pcm = take.add_ai_audio(_tone(1, R) + b"\x01")        # odd byte carried over
    assert turn.start == 2 * R and len(pcm) == 2 * R
    take.add_mic(_quiet(0.5, M))
    turn2, _ = take.add_ai_audio(b"\x02" + _tone(1, R))
    assert turn2 is turn and turn.end == 4 * R + 1                # one turn, no gap (+ the joined byte pair)
    take.finish_turn()
    nxt, _ = take.add_ai_audio(_tone(1, R))                       # the last one is still playing
    assert nxt.id == 2 and nxt.start == turn.end


@check("co-host: cutting in ends the answer where you did, even after it was all sent")
def _():
    take = ed.Take()
    take.add_mic(_quiet(1, M))
    take.add_ai_audio(_tone(3, R))
    take.finish_turn()                                            # the model already finished sending
    take.add_mic(_quiet(1, M))
    cut = take.interrupt()
    assert cut is not None and cut.cut_at == 2 * R and cut.samples == R and cut.end == 2 * R
    take.add_mic(_quiet(5, M))
    assert take.interrupt() is None                               # nothing playing any more


@check("co-host: late words of a finished answer stay with it")
def _():
    take = ed.Take()
    take.add_ai_audio(_tone(2, R))
    take.add_ai_text("Hello ")
    take.finish_turn()
    take.add_ai_text("there.")
    assert len(take.turns) == 1 and take.turns[0].text == "Hello there."


@check("co-host: an answer cut off in its first 1.5 s is dropped")
def _():
    take = ed.Take()
    take.add_mic(_quiet(1, M))
    take.add_ai_audio(_tone(3, R))
    take.add_mic(_tone(1, M))                                     # you cut in after 1 s
    take.interrupt()
    take.add_mic(_tone(1, M) + _quiet(0.5, M))
    edit = ed.build_edit(take)
    assert edit.dropped_cut_offs == 1
    assert [t.you for t in edit.turns] == [True]


@check("co-host: segments alternate speakers, sit back to back, and the chimes bracket them")
def _():
    edit = ed.build_edit(_conversation())
    assert [t.you for t in edit.turns] == [True, False, True]
    ep = ed.assemble(edit, ed.fallback_plan("Test"), "Marc", "Nova")
    segs = ep.segments
    assert [s["lines"][0]["speaker"] if s["lines"] else None for s in segs] == [None, "Nova", None]
    assert segs[0]["start"] == len(ed.sting()) + len(ed.silence(0.35))
    for a, b in zip(segs, segs[1:]):
        assert b["start"] == a["start"] + a["samples"] + len(ed.silence(ed.TURN_GAP_S))
    assert ep.samples == segs[-1]["start"] + segs[-1]["samples"] + len(ed.silence(0.5)) + len(ed.sting())
    assert segs[-1]["final"] and not segs[0]["final"]
    assert ep.beats[0]["start"] == 0 and ep.beats[-1]["end"] == ep.samples
    assert ep.stats["call_s"] == 6.0 and ep.stats["tightened_s"] > 0


@check("co-host: with a theme, the music opens and closes the episode and every start moves with it")
def _():
    from app.mixer import INTRO_LEAD_S, OUTRO_PLAYOUT_S, Cues
    edit = ed.build_edit(_conversation())
    plan = ed.EditPlan(title="T", chapters=[ed.EditChapter(title="A", start_turn=0),
                                            ed.EditChapter(title="B", start_turn=edit.turns[2].id)])
    plain = ed.assemble(edit, plan, "Marc", "Nova", chimes=False)
    segs = plain.segments
    assert segs[0]["start"] == 0 and plain.samples == segs[-1]["start"] + segs[-1]["samples"]   # no chimes
    assert plain.stats["tightened_s"] == round(6.0 - plain.samples / R, 1)
    theme = (0.2 * np.sin(2 * np.pi * 440 * np.arange(30 * R) / R)).astype(np.float32)
    ep, regions = ed.scored(plain, Cues(intro=theme, sting=theme[: 3 * R], outro=theme))
    lead = int(INTRO_LEAD_S * R)
    assert [s["start"] for s in ep.segments] == [s["start"] + lead for s in segs]
    assert [s["samples"] for s in ep.segments] == [s["samples"] for s in segs]
    assert ep.samples == plain.samples + lead + int(OUTRO_PLAYOUT_S * R)
    # chapter 1 opens on the intro; chapter 2 starts with its first turn (too soon after the intro for a sting)
    assert [b["start"] for b in ep.beats] == [0, ep.segments[2]["start"]] and ep.beats[-1]["end"] == ep.samples
    assert [r["kind"] for r in regions] == ["intro", "outro"] and regions[-1]["end"] == ep.samples
    assert all(isinstance(r, dict) for r in regions)                 # Firestore rejects arrays of arrays
    assert ep.stats["episode_s"] == round(ep.samples / R, 1)


@check("co-host: the opening welcomes listeners to your show by name, and only then")
def _():
    assert prompts.cohost_opening("Marc", 10) == (
        "(Producer: you're live and recording, about 10 minutes. Open the show: welcome the listeners, "
        "introduce yourself and Marc in a sentence, set up the topic with a hook, then hand it to Marc with "
        "a question. Keep it under 20 seconds.)")
    named = prompts.cohost_opening("Marc", 10, "Bread Talk", "Crumbs and all.")
    assert 'welcome the listeners to "Bread Talk",' in named and 'keeping its words: "Crumbs and all."' in named


@check("co-host: each mode has a theme mood, and so does each premade briefing")
def _():
    from app import briefing
    from app.catalog import COHOST_MODES, MUSIC_MOODS
    assert all(m["music_mood"] in MUSIC_MOODS for m in COHOST_MODES)
    assert all(briefing.music_mood(t) in MUSIC_MOODS for t in briefing.TEMPLATES)
    assert briefing.music_mood(briefing.TEMPLATES_BY_ID["morning"]) == "upbeat"
    assert briefing.music_mood({"vibe": "late-night"}) == "calm" and briefing.music_mood({}) == "newsy"


@check("co-host: dead air is trimmed and long pauses inside a turn tightened")
def _():
    take = ed.Take()
    take.add_mic(_quiet(2, M) + _tone(1.5, M) + _quiet(3, M) + _tone(1, M) + _quiet(2, M))
    edit = ed.build_edit(take)
    assert len(edit.turns) == 1 and len(edit.turns[0].phrases) == 2
    seg = ed.assemble(edit, ed.fallback_plan("T"), "Marc", "Nova").segments[0]
    pads = ed.PAD_BEFORE_S + ed.PAD_AFTER_S
    assert seg["samples"] <= (1.5 + 1 + ed.TIGHT_PAUSE_S + 2 * pads + 0.05) * R
    assert seg["samples"] >= (1.5 + 1 + ed.TIGHT_PAUSE_S) * R


@check("co-host: the editor's cuts and dropped answers are applied")
def _():
    take = ed.Take()
    take.add_mic(_tone(0.8, M) + _quiet(0.6, M))                 # "can you hear me?"
    take.add_heard("Can you hear me?")
    take.add_mic(_tone(1.5, M) + _quiet(1, M))
    take.add_heard("So, sourdough.")
    take.add_ai_audio(_tone(1, R, f=330))
    take.add_ai_text("Loud and clear!")
    take.finish_turn()
    take.add_mic(_quiet(1, M) + _tone(1, M) + _quiet(1, M))
    edit = ed.build_edit(take)
    you = edit.turns[0]
    assert len(you.phrases) == 2 and you.phrases[0].text == "Can you hear me?"
    host_turn = edit.turns[1]
    plan = ed.EditPlan(title="Bread", cut_phrases=[you.phrases[0].id], drop_turns=[host_turn.id],
                       chapters=[ed.EditChapter(title="Intro", start_turn=0),
                                 ed.EditChapter(title="More", start_turn=2)])
    ep = ed.assemble(edit, plan, "Marc", "Nova")
    assert ep.stats["flubs_cut"] == 1 and ep.stats["turns_dropped"] == 1
    assert len(ep.segments) == 2 and ep.segments[0]["lines"][0]["text"] == "So, sourdough."
    assert [b["title"] for b in ep.beats] == ["Intro", "More"]
    assert ep.beats[1]["start"] == ep.segments[1]["start"] and ep.segments[1]["beat"] == 1


@check("co-host: an answer you cut into stays in the episode, even if the editor drops it")
def _():
    take = ed.Take()
    take.add_mic(_quiet(1, M))
    take.add_ai_audio(_tone(3, R, f=330))
    take.add_ai_text("Well, the thing about starters is")
    take.add_mic(_quiet(1.6, M) + _tone(0.4, M))
    take.interrupt()                                  # you cut in 2 s into its answer
    take.add_mic(_tone(1, M) + _quiet(1, M))
    edit = ed.build_edit(take)
    ai = next(t for t in edit.turns if not t.you)
    assert ai.cut_off
    ep = ed.assemble(edit, ed.EditPlan(title="T", drop_turns=[ai.id]), "Marc", "Nova")
    assert any(ln["speaker"] == "Nova" for s in ep.segments for ln in s["lines"]) and ep.stats["turns_dropped"] == 0


@check("co-host: a cut only lands where the phrase's words fit its audio")
def _():
    assert not ed._fits(ed.Phrase(0, 0, int(0.4 * R), "All right, that's fair. Last"))  # a blip: misplaced text
    assert ed._fits(ed.Phrase(0, 0, int(2.3 * R), "So, sourdough is great."))
    assert ed._fits(ed.Phrase(0, 0, int(1.3 * R), "Um"))                                 # a drawn-out filler
    assert not ed._fits(ed.Phrase(0, 0, int(8 * R), "Um"))                               # 8 s of speech isn't "um"


@check("co-host: each turn is levelled to the same loudness")
def _():
    take = ed.Take()
    take.add_mic(_tone(2, M, amp=0.05) + _quiet(1, M))
    take.add_ai_audio(_tone(2, R, amp=0.5))
    take.finish_turn()
    take.add_mic(_quiet(3, M))
    ep = ed.assemble(ed.build_edit(take), ed.fallback_plan("T"), "Marc", "Nova")
    x = ed.pcm_to_float(ep.pcm)
    for seg in ep.segments:
        mid = x[seg["start"] + int(0.3 * R): seg["start"] + seg["samples"] - int(0.3 * R)]
        db = 20 * math.log10(float(np.sqrt(np.mean(mid.astype(np.float64) ** 2))))
        assert abs(db - ed.TARGET_DBFS) < 1.0, db


@check("co-host: the live transcript is shared out across the phrases it covers")
def _():
    turns = [ed.Turn(id=0, you=True, phrases=[ed.Phrase(0, 0, R), ed.Phrase(1, int(1.5 * R), int(2.5 * R))])]
    ed._attach_transcript(turns, [(int(0.6 * R), "Hi"), (int(0.9 * R), "there."),
                                  (3 * R, "one two three four")])
    p0, p1 = turns[0].phrases
    assert p0.text == "Hi there." and p1.text == "one two three four"
    turns = [ed.Turn(id=0, you=True, phrases=[ed.Phrase(0, 0, R), ed.Phrase(1, int(1.5 * R), int(2.5 * R))])]
    ed._attach_transcript(turns, [(3 * R, "one two three four")])  # all at once, after both
    p0, p1 = turns[0].phrases
    assert p0.text == "one two" and p1.text == "three four"


@check("co-host: mode switches tint the segments said after them")
def _():
    edit = ed.build_edit(_conversation())
    ep = ed.assemble(edit, ed.fallback_plan("T"), "Marc", "Nova", revs=[(int(3.5 * R), 1)])
    assert [s["style_rev"] for s in ep.segments] == [0, 0, 1]


@check("co-host: the unedited mix has both sides where they happened")
def _():
    take = _conversation()
    x = ed.pcm_to_float(ed.raw_mix(take))
    assert len(x) == take.length == 6 * R
    assert np.abs(x[int(2.5 * R):int(3.5 * R)]).max() > 0.2           # the co-host
    assert np.abs(x[int(5.2 * R):]).max() == 0


@check("co-host: nothing said means no episode")
def _():
    take = ed.Take()
    take.add_mic(_quiet(3, M))
    edit = ed.build_edit(take)
    assert edit.turns == []
    assert ed.assemble(edit, ed.fallback_plan("T"), "Marc", "Nova").segments == []


@check("co-host: cast with a voice of its own gender; a picked voice wins")
def _():
    h = cast_cohost(HostRequest(name="Dr. Maya", gender="female"))
    assert VOICE_GENDER[h.voice] == "female" and h.gender == "female" and h.persona
    h = cast_cohost(HostRequest(name="Sam", voice="Puck", gender="female"))
    assert h.voice == "Puck" and h.gender == "male"
    assert cast_cohost(HostRequest()).name == "Alex"


@check("co-host: the prompt carries the persona, its private notes, the mode and the topic")
def _():
    req = CohostRequest(host=HostRequest(name="Nova", persona="A skeptic.", context="SECRET NOTES"),
                        mode="debate", topic="Is cereal soup?", minutes=5)
    host = cast_cohost(req.host)
    s = prompts.cohost_system(req, host, "Marc", "SOME NOTES")
    assert "SECRET NOTES" in s and "SOME NOTES" in s and "Is cereal soup?" in s
    assert "Take the opposite side" in s and "co-hosting a podcast episode live with Marc" in s
    assert "Producer:" in prompts.cohost_mode_switch("interview")


@check("co-host: the editor reads your phrases with words, and the co-host's turns")
def _():
    text = prompts.editor_input([
        {"id": 0, "speaker": "Marc", "you": True, "phrases": [{"id": 0, "text": "Um"}, {"id": 1, "text": ""}]},
        {"id": 1, "speaker": "Nova", "you": False, "cut_off": True, "text": "Well I"},
    ])
    assert "[p0] Um" in text and "[p1]" not in text and "T1 Nova (cut off): Well I" in text


@check("hard rules: cleaned, last in every prompt, and kept from everyone but the creator")
def _():
    from app.main import _public_request
    given = ["  Never   swear. ", "", "never swear.", "Don't name my employer."] + [f"rule {i}" for i in range(20)]
    req = ShowRequest(source="x", style="calm", hosts=[{"name": "A"}], hard_rules=given)
    assert req.hard_rules[:2] == ["Never swear.", "Don't name my employer."] and len(req.hard_rules) == 8
    planner = prompts.planner_system(req, "SOURCE")
    assert planner.rstrip().endswith("8. rule 5") and "HARD RULES" in planner and "1. Never swear." in planner
    assert "HARD RULES" not in prompts.planner_system(ShowRequest(source="x", style="calm", hosts=[{"name": "A"}]), "SOURCE")
    co = CohostRequest(host=HostRequest(name="Nova"), topic="Bread", hard_rules=["Never give medical advice."])
    system = prompts.cohost_system(co, cast_cohost(co.host), "Marc", "NOTES")
    assert system.rstrip().endswith("1. Never give medical advice.") and system.index("HARD RULES") > system.index("NOTES")
    public = _public_request(req.model_dump())
    assert "hard_rules" not in public and public["has_rules"] is True
    assert _public_request(co.model_dump())["has_rules"] is True and _public_request({"hosts": []})["has_rules"] is False


@check("co-host: roleplay is a mode, with a scene-setting opening of its own")
def _():
    req = CohostRequest(host=HostRequest(name="Nova"), mode="roleplay", topic="A job interview. You're the hiring manager.")
    system = prompts.cohost_system(req, cast_cohost(req.host), "Marc", "")
    assert "MODE: Roleplay." in system and "pause the scene" in system
    opening = prompts.cohost_opening("Marc", 10, mode="roleplay")
    assert "who plays whom" in opening and "hand it to Marc with a question" not in opening
    assert "hand it to Marc with a question" in prompts.cohost_opening("Marc", 10)
    assert "Roleplay." in prompts.cohost_mode_switch("roleplay")


@check("co-host: educate is a mode that teaches and checks")
def _():
    req = CohostRequest(host=HostRequest(name="Nova"), mode="educate", topic="How mortgages work")
    system = prompts.cohost_system(req, cast_cohost(req.host), "Marc", "")
    assert "MODE: Educate." in system and "one idea at a time" in system and "How mortgages work" in system
    assert "Educate." in prompts.cohost_mode_switch("educate")


@check("co-host: talk show is a mode, with a monologue opening of its own")
def _():
    req = CohostRequest(host=HostRequest(name="Nova"), mode="talkshow", topic="My first marathon")
    system = prompts.cohost_system(req, cast_cohost(req.host), "Marc", "")
    assert "MODE: Talk show." in system and "tonight's guest" in system
    opening = prompts.cohost_opening("Marc", 10, mode="talkshow")
    assert "monologue" in opening and "bring out Marc" in opening
    assert "Talk show." in prompts.cohost_mode_switch("talkshow")


@check("format playbooks: a template's style brings its playbook; a custom style or a restyle brings none")
def _():
    from app import craft
    from app.catalog import TEMPLATES, TEMPLATES_BY_ID, template_request
    r = _runner()
    for tid, book in craft.FORMAT_OF.items():
        req = ShowRequest(source="x", **template_request(tid))
        p, w = prompts.planner_system(req, "SRC"), prompts.writer_system(req, _plan_for(r, req), "SRC", req.style, [])
        assert craft.PLAYBOOKS[book]["plan"] in p and craft.PLAYBOOKS[book]["write"] in w, tid
        # after the plan and any added context, before the style: the cached prefix is untouched
        assert w.index("EPISODE PLAN:") < w.index("FORMAT PLAYBOOK") < w.index("\nSTYLE:\n"), tid
        assert p.index("FORMAT PLAYBOOK") < p.index("\nSTYLE:\n"), tid
        assert "FORMAT PLAYBOOK. How" not in prompts.writer_system(req, _plan_for(r, req), "SRC", "Smooth late-night FM radio.", [])
    assert set(craft.FORMAT_OF) <= set(TEMPLATES_BY_ID) and set(craft.FORMAT_OF.values()) <= set(craft.PLAYBOOKS)
    plain = ShowRequest(source="x", style="Two friends chatting.", hosts=[HostRequest()])
    assert "FORMAT PLAYBOOK. How" not in prompts.planner_system(plain, "SRC") + prompts.writer_system(r.req, r.plan, "SRC", "STYLE", [])
    assert craft.playbook(TEMPLATES_BY_ID["stage-talk"]["style"] + " And swear a lot.") is None
    # Playbooks teach the craft; they never name the shows and people they were learned from.
    text = " ".join(v for b in craft.PLAYBOOKS.values() for v in b.values()).lower()
    assert not re.search(r"\b(ted|tedx|fallon|tonight show|daily show|conan|manliness)\b", text)
    assert all(t["id"] in craft.FORMAT_OF or craft.playbook(t["style"]) is None for t in TEMPLATES)


@check("a one-host pod is written for one voice, whatever its style says")
def _():
    from app import craft
    from app.catalog import template_request
    from app.models import Host
    r = _runner()
    for tid in ("idea-breakdown", "talk-show", "debate-night"):
        t = template_request(tid)
        solo_req = ShowRequest(source="x", **{**t, "hosts": t["hosts"][:1]})
        solo_plan = r.plan.model_copy(update={"hosts": [Host(**{k: t["hosts"][0][k] for k in ("name", "persona", "voice")})]})
        name = solo_plan.hosts[0].name
        p = prompts.planner_system(solo_req, "SRC")
        w = prompts.writer_system(solo_req, solo_plan, "SRC", solo_req.style, [])
        for text in (p, w):
            assert "ONE HOST." in text and f"exactly one host, {name}" in text, tid
            assert "CONVERSATION. Two people" not in text and "FORMAT PLAYBOOK. How" not in text, tid
            assert text.index("ONE HOST.") < text.index("\nSTYLE:\n"), tid
        assert "|no way|" not in w and "Alternate hosts" not in w and "the other host" not in w, tid
        assert "let each host introduce" not in p and "play off the other host" not in p, tid
        assert f"{name} is the only host" in prompts.writer_input(r._context()[0], solo_plan)
        # the same template with both hosts is unchanged
        duo = ShowRequest(source="x", **t)
        assert "ONE HOST." not in prompts.planner_system(duo, "SRC") + prompts.writer_system(duo, _plan_for(r, duo), "SRC", duo.style, [])
    # a one-host format keeps its playbook
    solo_pod = ShowRequest(source="x", **template_request("solo-pod"))
    assert craft.PLAYBOOKS["solo"]["plan"] in prompts.planner_system(solo_pod, "SRC")


@check("a two-host pod is a conversation, even in a format for one speaker")
def _():
    from app import craft
    from app.catalog import TEMPLATES_BY_ID, template_request
    r = _runner()
    second = {k: TEMPLATES_BY_ID["couple-chat"]["hosts"][1][k] for k in ("name", "voice", "gender", "persona")}
    for tid in ("solo-pod", "stage-talk", "inspirational", "science-deep-dive"):
        t = template_request(tid)
        duo = ShowRequest(source="x", **{**t, "hosts": t["hosts"] + [second]})
        plan = _plan_for(r, duo)
        a, b = (h.name for h in plan.hosts)
        p, w = prompts.planner_system(duo, "SRC"), prompts.writer_system(duo, plan, "SRC", duo.style, [])
        for text in (p, w):
            assert f"two hosts, {a} and {b}" in text and "CONVERSATION. Two people" in text, tid
            assert "FORMAT PLAYBOOK. How" not in text and "ONE HOST." not in text, tid
            assert text.index("TWO HOSTS.") < text.index("\nSTYLE:\n"), tid
        # the format as designed, with its one host, keeps its playbook
        solo = ShowRequest(source="x", **t)
        book = craft.PLAYBOOKS[craft.FORMAT_OF[tid]]["plan"]
        assert book in prompts.planner_system(solo, "SRC") and "TWO HOSTS." not in prompts.planner_system(solo, "SRC")


@check("an interview-format pod writes longer segments")
def _():
    from app.catalog import template_request
    base = Settings().segment_seconds

    def runner(tid):
        return ShowRunner(ShowRequest(source="x", **template_request(tid)), "x", gemini=None,
                          settings=Settings(), room=StubRoom())
    idea = runner("idea-breakdown")
    assert idea.settings.segment_seconds == max(base, 40.0) and idea._segment_lines() == 4
    assert runner("talk-show").settings.segment_seconds == base == _runner().settings.segment_seconds


@check("the last beat doesn't sign off before the final segment")
def _():
    r = _runner()
    r.beat = 3                                           # the last of four beats, nothing written for it yet
    ctx = r._context()[0]
    assert not ctx.must_end and "NOT THE FINAL SEGMENT" in prompts.writer_input(ctx, r.plan)
    r.end_requested = True
    final = prompts.writer_input(r._context()[0], r.plan)
    assert "THIS IS THE FINAL SEGMENT" in final and "NOT THE FINAL SEGMENT" not in final
    r.end_requested, r.beat = False, 1
    assert "NOT THE FINAL SEGMENT" not in prompts.writer_input(r._context()[0], r.plan)


@check("prompt cache: made in the background, used once it's there, never in a show's way, released at the end")
async def _():
    from types import SimpleNamespace as NS

    from app import llm
    calls = {"create": 0, "delete": [], "cached": 0, "plain": 0}
    fail = {"create": None, "cached": None}

    class Caches:
        async def create(self, *, model, config):
            calls["create"] += 1
            if fail["create"]:
                raise RuntimeError(fail["create"])
            assert config.system_instruction.startswith("SOURCE:") and config.ttl == "1800s"
            return NS(name=f"cachedContents/c{calls['create']}")

        async def delete(self, *, name):
            calls["delete"].append(name)

    class Models:
        async def generate_content(self, *, model, contents, config):
            if fail["cached"]:
                raise RuntimeError(fail["cached"])
            calls["cached"] += 1
            assert config.cached_content.startswith("cachedContents/") and config.system_instruction is None
            assert config.response_json_schema == {"s": 1} and config.thinking_config.thinking_level.value == "LOW"
            return NS(text='{"from": "cache"}', usage_metadata=NS(cached_content_token_count=9, prompt_token_count=10))

    def gemini(**settings):
        g = llm.Gemini.__new__(llm.Gemini)
        g.settings = Settings(**settings)
        g.client = NS(aio=NS(caches=Caches(), models=Models()))
        g._script_caches, g._cache_deletes = {}, set()

        async def plain(**kw):
            calls["plain"] += 1
            return {"from": "plain"}
        g._json_call = plain
        return g

    async def settle(g):
        for e in list(g._script_caches.values()):
            if e.task:
                await e.task
        await asyncio.sleep(0)

    system = prompts.source_block("x" * 4000) + "rules"
    ask = dict(user="go", schema={"s": 1}, thinking=None, source="x" * 4000)
    g = gemini()
    assert await g._segment_call(system=system, **ask) == {"from": "plain"}       # the cache is still being made
    await settle(g)
    assert await g._segment_call(system=system, **ask) == {"from": "cache"} and calls["create"] == 1
    assert await g._segment_call(system=system + " and a restyle", **ask) == {"from": "plain"}   # its own cache
    await settle(g)
    assert calls["create"] == 2 and len(g._script_caches) == 2
    # a cache that has gone is made again; any other refusal stops caching that prompt
    fail["cached"] = "403 CachedContent not found"
    assert await g._segment_call(system=system, **ask) == {"from": "plain"} and len(g._script_caches) == 1
    fail["cached"] = None
    await g._segment_call(system=system, **ask)
    await settle(g)
    assert calls["create"] == 3
    fail["cached"] = "400 this model doesn't take caches"
    assert await g._segment_call(system=system, **ask) == {"from": "plain"}
    fail["cached"] = None
    assert await g._segment_call(system=system, **ask) == {"from": "plain"} and calls["create"] == 3
    # the show ends: its caches are deleted
    g.release_script_caches("x" * 4000)
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert not g._script_caches and "cachedContents/c2" in calls["delete"]
    # one that can't be made is not tried again; short prompts, the switch and a stub server never try
    fail["create"], before = "400 Cached content is too small", calls["create"]
    g = gemini()
    await g._segment_call(system=system, **ask)
    await settle(g)
    assert await g._segment_call(system=system, **ask) == {"from": "plain"} and calls["create"] == before + 1
    fail["create"] = None
    for g, text in ((gemini(), "short"), (gemini(script_cache=False), system),
                    (gemini(gemini_base_url="http://127.0.0.1:1"), system)):
        assert await g._segment_call(system=text, **ask) == {"from": "plain"} and not g._script_caches
    assert calls["create"] == before + 1


@check("a |reaction| is taken out of the line, placed by how far through it comes, and mixed under at a break")
def _():
    import numpy as np

    from app.audio import lay_under, voiced_spans
    from app.show import split_asides
    main, asides = split_asides("So he just left, |no way| without telling <laugh> anyone. | Wow. |")
    assert main == "So he just left, without telling <laugh> anyone." and [w for _, w in asides] == ["no way", "Wow."]
    assert 0.3 < asides[0][0] < 0.5 and asides[1][0] > 0.95
    assert split_asides("Plain line.") == ("Plain line.", []) and split_asides("|mm-hm|") == ("", [(0.0, "mm-hm")])
    assert split_asides("Empty || pipes.")[1] == []

    rate = 24000

    def tone(seconds, hz, amp):
        t = np.arange(int(seconds * rate)) / rate
        return (np.sin(2 * np.pi * hz * t) * amp).astype("<i2").tobytes()
    quiet = b"\x00\x00" * int(0.3 * rate)
    # two phrases with a pause between them: the first ends 1.2 s in
    line = quiet[: rate // 5] + tone(1.0, 220, 8000) + quiet + tone(1.0, 220, 8000) + quiet[: rate // 5]
    reaction = quiet[: rate // 10] + tone(0.25, 660, 9000) + quiet[: rate // 10]
    mixed = lay_under(line, [(0.45, reaction)], rate)
    assert len(mixed) == len(line)                                   # the speaker's timing is untouched
    a, b = np.frombuffer(line, "<i2").astype(int), np.frombuffer(mixed, "<i2").astype(int)
    changed = np.nonzero(a != b)[0]
    first_phrase_ends = voiced_spans(line, rate)[0][1]
    assert abs(changed[0] - first_phrase_ends) < 0.06 * rate          # it starts where the first phrase ends
    assert 0.2 * rate < changed[-1] - changed[0] < 0.3 * rate         # only its voiced part, trimmed of silence
    under = np.sqrt(((b - a)[changed[0]:changed[-1]] ** 2).mean()) / np.sqrt((a[a != 0] ** 2).mean())
    assert 0.65 < under < 0.85                                       # quieter than the line it sits under
    # one written at the very end runs past the line rather than being cut; silence and no reactions change nothing
    assert len(lay_under(line, [(1.0, reaction)], rate)) > len(line)
    assert lay_under(line, [], rate) == line and lay_under(line, [(0.5, quiet)], rate) == line
    assert lay_under(quiet, [(0.5, reaction)], rate) == quiet
    # two written at the same place don't talk over each other
    two = np.frombuffer(lay_under(line, [(0.45, reaction), (0.46, reaction)], rate), "<i2").astype(int)
    assert np.abs(two).max() < 8000 + 0.9 * 8000


@check("a turn voiced whole is cut back into its lines at the pauses that fit them, not just the longest ones")
def _():
    import numpy as np

    from app.audio import cut_turn
    rate = 24000

    def tone(seconds):
        t = np.arange(int(seconds * rate)) / rate
        return (np.sin(2 * np.pi * 200 * t) * 8000).astype("<i2").tobytes()

    def hush(seconds):
        return b"\x00\x00" * int(seconds * rate)
    # line 1: two phrases with a LONG pause inside it; line 2: one phrase; line 3: two phrases
    turn = (hush(0.1) + tone(2.0) + hush(0.9) + tone(2.0) + hush(0.4) + tone(3.0) + hush(0.35)
            + tone(1.5) + hush(0.3) + tone(1.5) + hush(0.1))
    clips = cut_turn(turn, [40, 30, 30], rate)          # the lines' spoken lengths
    assert clips is not None and len(clips) == 3 and b"".join(clips) == turn      # laid end to end: the original
    secs = [len(c) / 2 / rate for c in clips]
    assert abs(secs[0] - 5.2) < 0.1 and abs(secs[1] - 3.375) < 0.1, secs   # cut in the middle of each right pause
    # ...where the longest pause (0.9 s, inside line 1) would have been the wrong cut
    assert cut_turn(turn, [40, 60], rate) is not None and len(cut_turn(turn, [40, 60], rate)) == 2
    # not enough pauses, one line, or a cut that would leave a line absurdly fast: no cut
    assert cut_turn(tone(3.0), [10, 10], rate) is None and cut_turn(turn, [100], rate) is None
    assert cut_turn(hush(0.1) + tone(4.0) + hush(0.4) + tone(0.2), [10, 400], rate) is None
    assert cut_turn(hush(1.0), [10, 10], rate) is None

    r = _runner()
    r.settings = r.settings.model_copy(update={"speech_turn_words": 12})
    lines = [Line(speaker="A", text="one two three four five"), Line(speaker="A", text="six seven |wow| eight <laugh>"),
             Line(speaker="B", text="nine"), Line(speaker="A", text="ten eleven"),
             Line(speaker="A", text="one two three four five six seven eight nine ten eleven"),
             Line(speaker="A", text="twelve")]
    assert r._turns(lines) == [[0, 1], [2], [3], [4, 5]]      # by host, and no run longer than the word limit
    # the listener is waiting: the first line goes on its own, so it starts at once
    assert r._turns(lines, waiting=True) == [[0], [1], [2], [3], [4, 5]]
    assert r._turns(lines[:1], waiting=True) == [[0]] and r._turns([]) == []


@check("an interruption cuts the hosts off at the end of a phrase when one is near, and fades the cut otherwise")
def _():
    import numpy as np

    from app.audio import PcmWindow, phrase_end
    rate = 24000

    def tone(seconds):
        t = np.arange(int(seconds * rate)) / rate
        return (np.sin(2 * np.pi * 200 * t) * 8000).astype("<i2").tobytes()

    def hush(seconds):
        return b"\x00\x00" * int(seconds * rate)
    # "...finished phrase. [pause] And then a rath-": keep up to just after the finished phrase
    keep = phrase_end(tone(0.6) + hush(0.3) + tone(0.4), rate)
    assert keep is not None and 0.6 * rate <= keep <= 0.9 * rate and abs(keep - 0.65 * rate) < 0.03 * rate
    assert phrase_end(tone(1.2), rate) is None                        # no phrase ended in reach: the cut stays
    assert phrase_end(tone(0.6) + hush(0.3) + tone(0.4) + hush(0.2), rate) is None   # already in a pause
    assert phrase_end(hush(1.0), rate) is None and phrase_end(b"", rate) is None

    w = PcmWindow()
    w.add(0, 1, tone(0.5))
    w.add(int(0.5 * rate), 1, tone(0.5))
    assert w.read(int(0.4 * rate), int(0.6 * rate)) == (tone(0.5) + tone(0.5))[int(0.4 * rate) * 2: int(0.6 * rate) * 2]
    before = w.read(0, rate)
    w.fade_out(int(0.9 * rate), rate)
    after = np.frombuffer(w.read(0, rate), "<i2").astype(int)
    assert w.read(0, int(0.9 * rate)) == before[: int(0.9 * rate) * 2]         # nothing before the fade is touched
    tail = np.abs(after[int(0.9 * rate):])
    assert tail[: rate // 100].max() > 6000 and tail[-rate // 100:].max() < 900   # full voice down to near silence
    w.fade_out(rate, rate)                                             # nothing to fade: no change, no error
    assert np.array_equal(np.frombuffer(w.read(0, rate), "<i2").astype(int), after)


@check("hand-overs: the engine's silence comes off each line, and the pause between lines fits what was said")
def _():
    import numpy as np

    from app.audio import EdgeTrim
    from app.show import handover_gap
    rate = 24000

    def tone(seconds):
        t = np.arange(int(seconds * rate)) / rate
        return (np.sin(2 * np.pi * 200 * t) * 8000).astype("<i2").tobytes()

    def hush(seconds):
        return b"\x00\x00" * int(seconds * rate)
    line = hush(0.4) + tone(0.5) + hush(0.6) + tone(0.5) + hush(0.45)       # a pause inside it, silence at both ends
    trim = EdgeTrim(rate)
    out = b"".join(trim.feed(line[i:i + 4800]) for i in range(0, len(line), 4800)) + trim.finish()
    secs = len(out) / 2 / rate
    assert abs(secs - (0.5 + 0.6 + 0.5 + 0.04 + 0.06)) < 0.02, secs         # the ends are gone, the pause inside is whole
    x = np.frombuffer(out, "<i2")
    assert np.abs(x[: int(0.03 * rate)]).max() == 0 and np.abs(x[int(0.05 * rate): int(0.06 * rate)]).max() > 6000
    keep = EdgeTrim(rate, lead=False, tail=False)                           # a line inside a turn voiced whole: untouched
    assert b"".join(keep.feed(line[i:i + 4800]) for i in range(0, len(line), 4800)) + keep.finish() == line
    quiet = EdgeTrim(rate)                                                  # no voice found at all: played as it came
    assert quiet.feed(hush(0.5)) + quiet.finish() == hush(0.5)

    def gap(a, b, who=("A", "B")):
        return handover_gap(Line(speaker=who[0], text=a), Line(speaker=who[1], text=b))
    plain = gap("So that is how it works.", "Tell me more about the second part of it.")
    assert gap("early on they looked—", "They looked fine.") < 0.05 < gap("It really does.", "Ah.") < plain
    assert gap("And then it... ", "Collapsed?") < 0.06                       # trailing away counts as cut off
    assert plain < gap("Why would anyone do that?", "Because it feels safer in the moment.")
    assert gap("One point.", "And another point.", who=("A", "A")) > plain   # the same host going on: a breath
    assert gap("Let that sink in. <long pause>", "Okay.") <= 0.05            # the writer's own pause is enough
    two = ShowRequest(source="x", style="calm", hosts=[{"name": "A"}, {"name": "B"}], minutes=4)
    r = _runner()
    pair = r.plan.model_copy(update={"hosts": [Host(name="A", persona="", voice="Kore"), Host(name="B", persona="", voice="Puck")]})
    assert "CONVERSATION." in prompts.writer_system(two, pair, "SRC", "calm", []) and "CONVERSATION." in prompts.planner_system(two, "SRC")
    assert "CONVERSATION." not in prompts.writer_system(r.req, r.plan, "SRC", "calm", []) + prompts.planner_system(r.req, "SRC")
    # each segment of a two-host show asks for one conversational move, a different one as the show goes on
    from app import craft
    asked = {craft.conversation_move(n) for n in range(len(craft.CONVERSATION_MOVES))}
    assert len(asked) == len(craft.CONVERSATION_MOVES) and all("three words or fewer" in a for a in asked)
    ctx = r._context()[0]
    assert "not a read-through" in prompts.writer_input(ctx, pair) and "not a read-through" not in prompts.writer_input(ctx, r.plan)


@check("a delivery note that would bend the host's voice out of character is dropped; a mood is kept")
def _():
    from app.craft import steady_note
    for note in ("quiet, slower", "Quiet, deliberate.", "flat, deadpan", "brisk, clarifying", "fast, building",
                 "incredulous", "serious", "dry", "with a smile", "warm but slower", "mock-solemn",
                 "Mock solemn"):
        assert steady_note(note) == "", note
    for note in ("sincere", "wry", "warm", "matter-of-fact", "thoughtful", "leaning in",
                 "letting it land", "gentle", "whispering", ""):
        assert steady_note(note) == note, note


@check("a show in English is written in one variety of it, so a host's accent doesn't change with the wording")
def _():
    r = _runner()
    w, p = prompts.writer_system(r.req, r.plan, "SRC", "calm", []), prompts.planner_system(r.req, "SRC")
    assert "speaks American English from the first line to the last" in w and "American English" in p
    assert w.index("LANGUAGE: English") < w.index("American English") < w.index("How to write lines")
    es = r.req.model_copy(update={"language": "Spanish"})
    assert "American English" not in prompts.writer_system(es, r.plan, "SRC", "calm", []) + prompts.planner_system(es, "SRC")


@check("a pod can have regular people for hosts and can leave sources unnamed; by default neither changes a prompt")
def _():
    from app import craft
    from app.catalog import template_request
    r = _runner()
    plain = prompts.writer_system(r.req, r.plan, "SRC", "calm", []) + prompts.planner_system(r.req, "SRC")
    assert "NOT EXPERTS" not in plain and "DON'T NAME SOURCES" not in plain and craft.stance_block("expert", True) == ""
    req = ShowRequest(source="x", stance="regular", cite=False, **template_request("idea-breakdown"))
    w, p = prompts.writer_system(req, _plan_for(r, req), "SRC", req.style, []), prompts.planner_system(req, "SRC")
    for text in (w, p):
        # after the playbook, which it outranks, and before the style
        assert (text.index("FORMAT PLAYBOOK") < text.index("THE HOSTS ARE NOT EXPERTS")
                < text.index("DON'T NAME SOURCES") < text.index("\nSTYLE:\n"))
    # and said again beside each segment's instructions, where it holds against an expert persona
    ctx = r._context()[0]
    usual = prompts.writer_input(ctx, r.plan)
    again = prompts.writer_input(ctx, r.plan, "regular", False)
    assert "NOT EXPERTS" not in usual and "DON'T NAME" not in usual
    assert again.startswith(usual) and "NOT EXPERTS" in again and "DON'T NAME SOURCES" in again
    only = ShowRequest(source="x", style="calm", hosts=[{"name": "A"}], cite=False)
    quiet = prompts.writer_system(only, r.plan, "SRC", "calm", [])
    assert "DON'T NAME SOURCES" in quiet and "NOT EXPERTS" not in quiet
    # what the research desk finds is credited on air only when the pod names its sources
    found = ContextItem(kind="research", name="q", text="t", when="now", cite=False, sources=[{"domain": "example.org"}])
    assert "credit on air" not in prompts.format_context([found]) and "no need to credit" in prompts.format_context([found])
    assert "credit on air by naming the outlet" in prompts.format_context([found.model_copy(update={"cite": True})])


@check("a rulebook holds what a show can carry: cleaned like a pod's own rules, and never empty")
def _():
    from pydantic import ValidationError
    from app.models import MAX_RULES, RulebookIn
    book = RulebookIn(name="Family", rules=["  Never   swear. ", "never swear.", "", "No gore."])
    assert book.rules == ["Never swear.", "No gore."]
    assert len(RulebookIn(name="Big", rules=[f"rule {i}" for i in range(30)]).rules) == MAX_RULES
    for bad in ({"name": "x", "rules": []}, {"name": "x", "rules": ["  ", ""]}, {"name": "", "rules": ["a"]}):
        try:
            RulebookIn(**bad)
        except ValidationError:
            continue
        raise AssertionError(f"accepted {bad}")
    # it brings rules into a pod as that pod's own: the same cleaning on both sides
    assert ShowRequest(source="x", style="calm", hosts=[{"name": "A"}], hard_rules=book.rules).hard_rules == book.rules


@check("a setup keeps a whole New pod screen but the topic, cleaned, and without a host's private notes")
def _():
    from pydantic import ValidationError
    from app.models import SetupIn
    s = SetupIn(name="Sassy", pick_kind="own", own="Two besties", language="Filipino", stance="regular", cite=False, research=True,
                hosts=[{"name": "Bea", "context": "secret"}, {"name": "Trina"}], hard_rules=[" Never swear. ", "never swear."],
                minutes=5, visibility="connections")
    assert s.hard_rules == ["Never swear."] and [h.context for h in s.hosts] == ["", ""] and s.hosts[0].name == "Bea"
    assert SetupIn(name="Plain", hosts=[{}]).model_dump()["pick_kind"] == "preset"
    for bad in ({"name": "x", "hosts": []}, {"name": "x", "hosts": [{}, {}, {}]}, {"name": "", "hosts": [{}]},
                {"name": "x", "hosts": [{}], "minutes": 60}, {"name": "x", "hosts": [{}], "stance": "guru"}):
        try:
            SetupIn(**bad)
        except ValidationError:
            continue
        raise AssertionError(f"accepted {bad}")


@check("a call setup keeps the Co-host screen but the topic, with the co-host's private notes left out")
def _():
    from pydantic import ValidationError
    from app.models import CallSetupIn
    s = CallSetupIn(name="Debate night", host={"name": "Arthur", "context": "secret"}, mode="debate", use_memory=True,
                    hard_rules=["No politics.", "no politics."], visibility="connections")
    assert s.host.context == "" and s.host.name == "Arthur" and s.hard_rules == ["No politics."] and s.minutes == 10
    for bad in ({"name": "x"}, {"name": "x", "host": {}, "mode": "karaoke"}, {"name": "", "host": {}}):
        try:
            CallSetupIn(**bad)
        except ValidationError:
            continue
        raise AssertionError(f"accepted {bad}")


@check("a memo setup keeps what to make of a memo: sensible when empty, and bounded")
def _():
    from pydantic import ValidationError
    from app.models import MemoSetupIn
    plain = MemoSetupIn(name="Walks").model_dump()
    assert (plain["minutes"], plain["music"], plain["template"], plain["language"], plain["review"]) == (15, "auto", "", "", False)
    for bad in ({"name": ""}, {"name": "x", "minutes": 40}, {"name": "x", "visibility": "world"}):
        try:
            MemoSetupIn(**bad)
        except ValidationError:
            continue
        raise AssertionError(f"accepted {bad}")


class _VoiceGoogle:
    """Google's side of custom voices, in memory: what create/delete/list would do."""

    def __init__(self, env="dev", extra=0):
        self.kept = [{"id": f"voice_other{i:04d}", "display_name": f"prod:{int(time.time())}:x", "type": "prompted"}
                     for i in range(extra)]
        self.n = 0
        self.env = env

    async def create_voice(self, spec):
        self.n += 1
        vid = f"voice_made{self.n:04d}"
        self.kept.append({"id": vid, "display_name": spec["display_name"], "type": spec["type"]})
        return vid, b"RIFFpreview"

    async def delete_voice(self, voice_id):
        self.kept = [v for v in self.kept if v["id"] != voice_id]

    async def saved_voices(self):
        return list(self.kept)


@check("custom voices: yours and house voices work, someone else's is refused, and a gone voice speaks with its stand-in")
async def _():
    from app import voices
    from app.config import Settings
    s = LocalStore(tempfile.mkdtemp(prefix="voices-"))
    g, cfg = _VoiceGoogle(), Settings(voice_env="dev")
    mine, preview = await voices.design(s, g, cfg, uid="ann", label="Bea", description="A woman in her late twenties from Manila, bright.",
                                        gender="female", language_code="en-PH")
    assert mine["kind"] == "designed" and mine["fallback"] in VOICES and VOICE_GENDER[mine["fallback"]] == "female"
    assert g.kept[-1]["display_name"].startswith("dev:") and await voices.preview(s, "ann", mine["id"]) == preview
    assert await voices.preview(s, "bob", mine["id"]) is None              # not bob's to hear
    house, _ = await voices.design(s, g, cfg, uid=voices.HOUSE, kind="house", label="Zoe", persona="comedian",
                                   description="A woman in her thirties, a stand-up comic.", gender="female", fallback="Zephyr")
    assert house["fallback"] == "Zephyr" and house["owner_uid"] is None
    # on the way in: Ann may use hers and the house voice; Bob only the house voice
    hosts = [HostRequest(name="Bea", voice=mine["id"]), HostRequest(name="Zoe", voice=house["id"])]
    await voices.check_hosts(s, "ann", hosts)
    assert [(h.gender, h.fallback) for h in hosts] == [("female", mine["fallback"]), ("female", "Zephyr")]
    await voices.check_hosts(s, "bob", [HostRequest(voice=house["id"])])
    try:
        await voices.check_hosts(s, "bob", [HostRequest(name="Bea", voice=mine["id"])])
        raise AssertionError("bob used ann's voice")
    except voices.VoiceError as e:
        assert e.status == 403
    try:
        await voices.check_hosts(s, "ann", [HostRequest(voice="voice_")])
        raise AssertionError("a malformed id got through")
    except voices.VoiceError:
        pass
    # a voice Google no longer has speaks with its stand-in from the start
    await s.put_item("ann", voices.KIND, {**mine, "missing": True})
    gone = [HostRequest(voice=mine["id"])]
    await voices.check_hosts(s, "ann", gone)
    assert gone[0].voice == mine["fallback"]
    # deleting: Google and the record; someone else can't
    try:
        await voices.delete(s, g, "bob", mine["id"])
        raise AssertionError("bob deleted ann's voice")
    except voices.VoiceError as e:
        assert e.status == 404
    await voices.delete(s, g, "ann", mine["id"])
    assert await voices.mine(s, "ann") == [] and all(v["id"] != mine["id"] for v in g.kept)


@check("custom voices: three designed voices each, and the project's last slots are kept for house voices")
async def _():
    from app import voices
    from app.config import Settings
    s = LocalStore(tempfile.mkdtemp(prefix="voices-"))
    g, cfg = _VoiceGoogle(), Settings(voice_slots=10, voice_reserve=3, voices_per_user=3)
    make = lambda uid, kind="designed": voices.design(s, g, cfg, uid=uid, kind=kind, label="v", gender="male",
                                                      description="A man in his forties with a warm voice.")
    for _ in range(3):
        await make("ann")
    try:
        await make("ann")
        raise AssertionError("a fourth designed voice")
    except voices.VoiceError as e:
        assert "3" in str(e)
    for _ in range(4):
        await make(f"u{_}")          # 7 kept: the last 3 of 10 are the reserve
    try:
        await make("zed")
        raise AssertionError("a user took a reserved slot")
    except voices.VoiceError as e:
        assert e.status == 503
    await make(voices.HOUSE, kind="house")                   # house voices may use the reserve
    for bad in ({"gender": "robot"}, {"description": "hi"}):
        try:
            await voices.design(s, g, cfg, uid="amy", label="v", **{"gender": "male", "description": "A man, warm.", **bad})
            raise AssertionError(f"accepted {bad}")
        except voices.VoiceError:
            pass


@check("custom voices: the daily tidy-up only deletes its own environment's strays, and marks expired voices missing")
async def _():
    from app import voices
    from app.config import Settings
    s = LocalStore(tempfile.mkdtemp(prefix="voices-"))
    await s.create_user({"uid": "ann", "email": "ann@x.test", "name": "Ann", "credits": 0, "created_at": 1})
    g, cfg = _VoiceGoogle(), Settings(voice_env="dev")
    kept, _ = await voices.design(s, g, cfg, uid="ann", label="Bea", description="A bright young woman.", gender="female")
    expired, _ = await voices.design(s, g, cfg, uid="ann", label="Old", description="An older man, gravelly.", gender="male")
    g.kept = [v for v in g.kept if v["id"] != expired["id"]]                    # Google let it expire
    now = time.time()
    old, new = int(now - 2 * 86_400), int(now - 60)
    g.kept += [{"id": "voice_strayold1", "display_name": f"dev:{old}:x", "type": "prompted"},     # ours, abandoned: goes
               {"id": "voice_straynew1", "display_name": f"dev:{new}:x", "type": "prompted"},     # ours, a preview in progress: stays
               {"id": "voice_prodold01", "display_name": f"prod:{old}:x", "type": "prompted"},    # production's: never touched
               {"id": "voice_noprefix1", "display_name": "made in AI Studio", "type": "prompted"}]  # not ours at all
    did = await voices.tidy(s, g, cfg, now=now)
    assert did["deleted"] == ["voice_strayold1"] and did["missing"] == [expired["id"]]
    left = {v["id"] for v in g.kept}
    assert {kept["id"], "voice_straynew1", "voice_prodold01", "voice_noprefix1"} <= left and "voice_strayold1" not in left
    assert next(v for v in await s.list_items("ann", voices.KIND) if v["id"] == expired["id"])["missing"] is True


@check("custom voices: speech goes one host at a time, and a voice Google refuses falls back to a stock voice")
async def _():
    from app.config import Settings
    from app.llm import Gemini
    g = Gemini(Settings(gemini_api_key="test", gemini_base_url=""))
    calls = []

    async def fake_speech(lines, hosts, client):
        calls.append(([ln.speaker for ln in lines], [h.voice for h in hosts]))
        if hosts[0].voice == "voice_gone0001":
            raise RuntimeError("404 NOT_FOUND voice not found")
        yield b"\x01\x00"
    g._speech = fake_speech
    stock = [Host(name="A", persona="", voice="Kore"), Host(name="B", persona="", voice="Puck")]
    lines = [Line(speaker="A", text="Hi."), Line(speaker="B", text="Yo."), Line(speaker="B", text="So.")]
    _ = [c async for c in g.stream_speech(lines, stock)]
    assert calls == [(["A", "B", "B"], ["Kore", "Puck"])]                 # stock only: one request, as before
    calls.clear()
    custom = [Host(name="A", persona="", voice="voice_good0001", fallback="Kore", gender="female"),
              Host(name="B", persona="", voice="voice_gone0001", fallback="Puck", gender="male")]
    got = [c async for c in g.stream_speech(lines, custom)]
    assert calls == [(["A"], ["voice_good0001"]), (["B", "B"], ["voice_gone0001"]), (["B", "B"], ["Puck"])]
    assert len(got) == 2 and "voice_gone0001" in g.dead_voices
    calls.clear()
    _ = [c async for c in g.stream_speech([Line(speaker="B", text="Again.")], custom)]
    assert calls == [(["B"], ["Puck"])]                                    # known gone: straight to the stand-in


@check("custom voices: a new voice waits for Keep, an adjustment takes over from its voice, and nobody piles them up")
async def _():
    from app import voices
    from app.config import Settings
    s = LocalStore(tempfile.mkdtemp(prefix="voices-"))
    g, cfg = _VoiceGoogle(), Settings(voices_per_user=1, voice_slots=50, voice_reserve=0)
    desc, code = voices.with_accent("A woman in her seventies, slow and kind", "filipino")
    assert code == "en-PH" and desc.endswith("with a Filipino English accent.")
    assert voices.with_accent("A man with a soft Scottish accent.", "british")[0] == "A man with a soft Scottish accent."
    new, _ = await voices.design(s, g, cfg, uid="ann", label="Lola", description=desc, gender="female", language_code=code, kept=False)
    assert new["kept"] is False
    try:                                                   # waiting voices count against the allowance
        await voices.design(s, g, cfg, uid="ann", label="x", description="A man, warm and slow.", gender="male", kept=False)
        raise AssertionError("a second voice past the allowance of 1")
    except voices.VoiceError:
        pass
    kept = await voices.keep(s, g, "ann", new["id"])
    assert kept["kept"] is True
    await s.put_item("ann", "personas", {"id": "p1", "name": "Lola", "persona": "x", "voice": new["id"]})
    # adjusting at the limit is fine: it replaces once kept; asking twice leaves one waiting
    first, _ = await voices.adjust(s, g, cfg, uid="ann", voice_id=new["id"], instruction="Older")
    second, _ = await voices.adjust(s, g, cfg, uid="ann", voice_id=new["id"], instruction="Older and calmer")
    ids = {v["id"] for v in await s.list_items("ann", voices.KIND)}
    assert first["id"] not in ids and {new["id"], second["id"]} == ids and second["replaces"] == new["id"]
    assert all(v["id"] != first["id"] for v in g.kept)
    await voices.keep(s, g, "ann", second["id"])           # takes over: persona moves, the old voice goes
    assert [v["id"] for v in await s.list_items("ann", voices.KIND)] == [second["id"]]
    assert (await s.list_items("ann", "personas"))[0]["voice"] == second["id"] and all(v["id"] != new["id"] for v in g.kept)
    for bad in ({"voice_id": "voice_nope0001"}, {"voice_id": second["id"], "instruction": "x"}):
        try:
            await voices.adjust(s, g, cfg, uid="ann", **{"instruction": "Older", **bad})
            raise AssertionError(f"adjusted {bad}")
        except voices.VoiceError:
            pass
    try:
        await voices.keep(s, g, "bob", second["id"])
        raise AssertionError("bob kept ann's voice")
    except voices.VoiceError as e:
        assert e.status == 404
    # a voice left waiting is cleared by the tidy-up after a day; a kept one stays
    await s.create_user({"uid": "ann", "email": "ann@x.test", "name": "Ann", "credits": 0, "created_at": 1})
    cfg2 = Settings(voices_per_user=3, voice_slots=50, voice_reserve=0)
    waiting, _ = await voices.design(s, g, cfg2, uid="ann", label="w", description="A man, warm and slow.", gender="male", kept=False)
    await s.put_item("ann", voices.KIND, {**waiting, "created_at": time.time() - 2 * 86_400})
    did = await voices.tidy(s, g, cfg2)
    assert waiting["id"] in did["deleted"] and second["id"] not in did["deleted"]
    assert [v["id"] for v in await s.list_items("ann", voices.KIND)] == [second["id"]]


@check("custom voices: requests sent at once can't pass the allowance, and making voices is rate limited")
async def _():
    from app import voices
    from app.config import Settings
    from app.limits import VOICE_MAKES

    class SlowGoogle(_VoiceGoogle):
        async def create_voice(self, spec):          # Google takes its time, as it does (~15 s)
            await asyncio.sleep(0.05)
            return await super().create_voice(spec)
    s = LocalStore(tempfile.mkdtemp(prefix="voices-"))
    g, cfg = SlowGoogle(), Settings(voices_per_user=1, voice_slots=50, voice_reserve=0)
    make = lambda: voices.design(s, g, cfg, uid="ann", label="v", description="A man, warm and slow.", gender="male", kept=False)
    got = await asyncio.gather(make(), make(), make(), return_exceptions=True)
    assert sum(1 for r in got if not isinstance(r, Exception)) == 1, got
    assert len(await s.list_items("ann", voices.KIND)) == 1 and len(g.kept) == 1
    assert all(isinstance(r, voices.VoiceError) for r in got if isinstance(r, Exception))
    # the rate limit: a few in a row, then a wait (per person)
    assert all(VOICE_MAKES.take("rl-ann") for _ in range(6)) and not VOICE_MAKES.take("rl-ann") and VOICE_MAKES.take("rl-bob")


@check("house voices: off changes nothing; on, every house persona is cast with its designed voice, and anyone may use it")
async def _():
    from app import config, house, voices
    from app.briefing import TEMPLATES as BRIEFINGS, request_for
    from app.catalog import PERSONA_PRESETS, template_request
    made = house.entries()
    assert len(made) == len(house.DESIGNS) == len(PERSONA_PRESETS)          # every house persona has one
    assert all((house.SAMPLES / f"{e['id']}.mp3").exists() for e in made)
    assert all(VOICE_GENDER[e["fallback"]] == e["gender"] and "General American" in e["description"] for e in made)
    was = config.settings.house_voices
    try:
        config.settings.house_voices = False
        assert template_request("talk-show")["hosts"][0]["voice"] == "Zephyr" and house.records() == []
        assert await voices.find(LocalStore(tempfile.mkdtemp()), "ann", made[0]["id"]) is None
        config.settings.house_voices = True
        zoe = next(e for e in made if e["name"] == "Zoe Park")
        hosts = template_request("talk-show")["hosts"]
        assert (hosts[0]["voice"], hosts[0]["fallback"]) == (zoe["id"], "Zephyr")
        assert all(h["voice"].startswith("voice_") for h in house.cast(PERSONA_PRESETS))
        assert house.cast([{"name": "Someone Else", "voice": "Kore"}]) == [{"name": "Someone Else", "voice": "Kore"}]
        brief = request_for(BRIEFINGS[0], 5, "src", 1)
        assert all(h.voice.startswith("voice_") and h.fallback in VOICES for h in brief.hosts)
        s = LocalStore(tempfile.mkdtemp(prefix="house-"))
        req = [HostRequest(name="Zoe Park", voice=zoe["id"])]
        await voices.check_hosts(s, "anyone", req)                         # open to everyone
        assert (req[0].gender, req[0].fallback) == ("female", "Zephyr")
        clip = await voices.preview(s, "anyone", zoe["id"])
        assert clip and clip[:4] != b"RIFF" and len(clip) > 4_000            # the MP3 sample
        assert {v["id"] for v in await voices.house(s)} == {e["id"] for e in made}
    finally:
        config.settings.house_voices = was


@check("house faces: a cast host with its four frames has a face wherever a host is made; anyone else keeps the voice shape")
def _():
    from app import house
    from app.catalog import PERSONA_PRESETS, PERSONA_PRESETS_BY_ID, template_request
    made = json.loads(house.FACES.read_text(encoding="utf-8"))
    assert made and all(e["style"] == house.FACE_STYLE and e["id"] in PERSONA_PRESETS_BY_ID for e in made)
    for e in made:                                   # every frame on disk: a small JPEG
        for frame in house.FACE_FRAMES:
            data = (house.FACES_DIR / e["id"] / f"{frame}.jpg").read_bytes()
            assert data[:3] == bytes([0xFF, 0xD8, 0xFF]) and 4_000 < len(data) < 160_000
        assert house.has_face(e["id"]) and house.face_for(e["name"]) == f"/static/faces/house/{e['id']}"
    assert not house.has_face("nobody") and house.face_for("Someone Else") == "" and house.face_for("") == ""
    zoe = "/static/faces/house/comedian"
    assert house.face_for("Zoe Park") == zoe
    # on the way out: the cast the client picks from, a template's hosts, a persona copied from the cast
    cast = house.cast(PERSONA_PRESETS)
    assert next(p for p in cast if p["name"] == "Zoe Park")["face"] == zoe
    assert all(("face" in p) == house.has_face(p["id"]) for p in cast)
    assert "face" not in house.cast([{"name": "Someone Else", "voice": "Kore"}])[0]
    assert template_request("talk-show")["hosts"][0]["face"] == zoe
    # and on every Host the show makes, however it is made: the planner, a call, a plan read back
    assert Host(name="Zoe Park", persona="", voice="Zephyr").face == zoe
    assert Host(name="Someone Else", persona="", voice="Kore").face == ""
    assert Host(name="Zoe Park", persona="", voice="Zephyr", face="/x").face == "/x"
    assert cast_cohost(HostRequest(name="Zoe Park", voice="Zephyr")).face == zoe
    plan = ShowPlan.model_validate({"title": "t", "tagline": "", "hosts": [{"name": "Zoe Park", "persona": "", "voice": "Zephyr"},
                                                                          {"name": "Pat", "persona": "", "voice": "Kore"}], "beats": []})
    assert [h.face for h in plan.hosts] == [zoe, ""] and plan.model_dump()["hosts"][0]["face"] == zoe


@check("your own voice: both recordings go to Google once, one per person, and its refusals read as plain sentences")
async def _():
    from app import voices
    from app.config import Settings

    class OwnGoogle(_VoiceGoogle):
        def __init__(self, refuse=""):
            super().__init__()
            self.refuse, self.specs, self.dead_voices = refuse, [], set()

        async def create_voice(self, spec):
            self.specs.append(spec)
            if self.refuse:
                raise RuntimeError(self.refuse)
            return await super().create_voice(spec)

        async def stream_speech(self, lines, hosts):
            yield b"\x10\x00" * 2400
    s = LocalStore(tempfile.mkdtemp(prefix="own-"))
    cfg = Settings(voice_slots=50, voice_reserve=0)
    clip = b"\x1a\x45\xdf\xa3" + b"\0" * 5000
    g = OwnGoogle()
    rec = await voices.make_own(s, g, cfg, uid="ann", name="Ann", gender="female", sample=clip, sample_mime="audio/webm",
                                consent=clip, consent_mime="audio/webm")
    spec = g.specs[0]
    assert spec["type"] == "replicated" and spec["display_name"].startswith("dev:")
    assert spec["replicated"]["source_audio"]["mime_type"] == "audio/webm" and spec["replicated"]["consent_audio"]["data"]
    assert (rec["kind"], rec["owner_uid"], rec["kept"], VOICE_GENDER[rec["fallback"]]) == ("own", "ann", True, "female")
    preview = await voices.preview(s, "ann", rec["id"])
    assert preview[:4] == b"RIFF" and await voices.preview(s, "bob", rec["id"]) is None
    try:
        await voices.make_own(s, g, cfg, uid="ann", name="Ann", gender="female", sample=clip, sample_mime="audio/webm",
                              consent=clip, consent_mime="audio/webm")
        raise AssertionError("a second own voice")
    except voices.VoiceError as e:
        assert "already" in str(e) and len(g.specs) == 1            # refused before Google was asked
    refusals = {
        "Error code: 500 - {'error': {'code': 500, 'message': 'Error translating server response to JSON', 'status': 'INTERNAL', "
        "'details': [{'detail': 'Original error: INVALID_ARGUMENT: Consent flow failed. Please follow instructions'}]}}": "sentence didn't match",
        "INVALID_ARGUMENT: audio contains a SynthID watermark": "live recording",
        "INVALID_ARGUMENT: speaker verification did not pass": "same voice in both",
        "Connection reset": "Try again in a minute",
    }
    for i, (raw, says) in enumerate(refusals.items()):
        try:
            await voices.make_own(s, OwnGoogle(raw), cfg, uid=f"u{i}", name="U", gender="male", sample=clip,
                                  sample_mime="audio/webm", consent=clip, consent_mime="audio/webm")
            raise AssertionError(f"accepted {raw[:40]}")
        except voices.VoiceError as e:
            assert says in str(e), (raw[:40], str(e))
            assert await s.list_items(f"u{i}", voices.KIND) == []     # nothing recorded on a refusal
    for bad in ({"gender": ""}, {"sample": b""}, {"consent": b"x" * (voices.RECORDING_BYTES + 1)}):
        try:
            await voices.make_own(s, OwnGoogle(), cfg, **{"uid": "zed", "name": "Z", "gender": "male", "sample": clip,
                                                        "sample_mime": "audio/webm", "consent": clip, "consent_mime": "audio/webm", **bad})
            raise AssertionError(f"accepted {list(bad)}")
        except voices.VoiceError:
            pass
    assert len(voices.CONSENT) == 30 and voices.CONSENT_BY_LOCALE["en-US"]["text"].startswith("I am the owner of this voice")


@check("custom voices: the planner keeps a host's custom voice, and a co-host call uses its stock stand-in")
def _():
    from app.cohost import cast_cohost
    from app.llm import _reconcile_hosts
    req = ShowRequest(source="x", style="calm", hosts=[{"name": "Bea", "voice": "voice_bea00001", "gender": "female", "fallback": "Leda"},
                                                       {"name": "Ravi"}])
    planned = [Host(name="P1", persona="", voice="Kore", gender="female"), Host(name="P2", persona="", voice="Leda", gender="female")]
    out = _reconcile_hosts(req, planned)
    assert (out[0].voice, out[0].fallback, out[0].gender) == ("voice_bea00001", "Leda", "female")
    assert out[1].voice not in {"voice_bea00001", "Leda"}                  # the second host doesn't take her stand-in
    co = cast_cohost(HostRequest(name="Bea", voice="voice_bea00001", gender="female", fallback="Leda"))
    assert (co.voice, co.gender) == ("Leda", "female")
    co = cast_cohost(HostRequest(name="Max", voice="voice_max00001", gender="male", fallback="Leda"))   # stand-in of the wrong gender
    assert VOICE_GENDER[co.voice] == "male"


@check("starter templates: a stage talk and a solo pod for one host, a talk show for two")
def _():
    from app.catalog import MUSIC_MOOD_FOR, MUSIC_MOODS, TEMPLATES_BY_ID
    cast = {i: [h["name"] for h in TEMPLATES_BY_ID[i]["hosts"]] for i in ("stage-talk", "talk-show", "solo-pod")}
    assert cast == {"stage-talk": ["Sam Rivera"], "talk-show": ["Zoe Park", "Dre"], "solo-pod": ["Nia Okoro"]}
    assert "The host:" in TEMPLATES_BY_ID["talk-show"]["hosts"][0]["persona"]
    assert all(MUSIC_MOOD_FOR[i] in MUSIC_MOODS for i in cast)


@check("memory: proposals wait for a yes, repeats are skipped, and a co-host recalls their own and the shared")
def _():
    from app import memory

    async def run():
        store = LocalStore(tempfile.mkdtemp(prefix="podcasts-memory-"))
        found = [{"text": "Marc is training for a half marathon in March.", "scope": "host"},
                 {"text": "Marc's daughter is called Ines.", "scope": "shared"},
                 {"text": "marc is training for a half marathon in March", "scope": "host"},   # the same again
                 {"text": "ok", "scope": "host"}]                                               # too short to mean anything
        assert await memory.propose(store, "u1", found, host="Nova", show_id="s1", show_title="Running") == 2
        assert await memory.propose(store, "u1", found, host="Nova", show_id="s2", show_title="Again") == 0
        assert await memory.recall(store, "u1", "Nova") == []           # nothing is kept until it's approved
        items = await memory.all_items(store, "u1")
        assert all(m["status"] == "pending" and m["host_key"] == "nova" for m in items)
        for m in items:
            await store.put_item("u1", memory.KIND, {**m, "status": "kept"})
        await store.put_item("u1", memory.KIND, memory.new_item("Marc hates coriander.", status="kept", scope="host", host="Theo"))
        nova = await memory.recall(store, "u1", "  NOVA ")
        assert nova == ["Marc is training for a half marathon in March.", "Marc's daughter is called Ines."]
        assert await memory.recall(store, "u1", "Theo") == ["Marc hates coriander.", "Marc's daughter is called Ines."]
        assert await memory.recall(store, "u2", "Nova") == []
    asyncio.run(run())

    req = CohostRequest(host=HostRequest(name="Nova"), topic="Bread", use_memory=True, hard_rules=["Never swear."])
    system = prompts.cohost_system(req, cast_cohost(req.host), "Marc", "SOME NOTES", memories=["Marc bakes on Sundays."])
    assert "WHAT YOU REMEMBER about Marc" in system and "- Marc bakes on Sundays." in system and "SOME NOTES" in system
    assert system.index("WHAT YOU REMEMBER") < system.index("HARD RULES")
    assert "WHAT YOU REMEMBER" not in prompts.cohost_system(req, cast_cohost(req.host), "Marc", "SOME NOTES")
    said = prompts.memory_input([{"speaker": "Marc", "you": True, "phrases": [{"id": 0, "text": "I bake"}, {"id": 1, "text": "on Sundays"}]},
                                 {"speaker": "Nova", "you": False, "text": "Every Sunday?"}], ["Marc lives in Manila."])
    assert "Marc: I bake on Sundays" in said and "Nova: Every Sunday?" in said and "- Marc lives in Manila." in said


@check("notebooks: pages by host, long text split, limits held, and the pages that match come back")
def _():
    from app import notebook

    async def run():
        store = LocalStore(tempfile.mkdtemp(prefix="podcasts-notebook-"))
        made = await notebook.add(store, "u1", "Zoe  Park", "Pricing", "Pro is 12 dollars a month.\nTeams is 30.")
        assert len(made) == 1 and made[0]["title"] == "Pricing" and made[0]["host_key"] == "zoe park"
        long = "\n\n".join(f"Paragraph {i}. " + "Sourdough starters need feeding. " * 30 for i in range(12))
        parts = await notebook.add(store, "u1", "zoe park", "Bread report", long)
        assert len(parts) > 1 and parts[1]["title"] == "Bread report (2)" and all(len(p["text"]) <= notebook.PAGE_CHARS for p in parts)
        book = await notebook.pages(store, "u1", "ZOE PARK")
        assert [p["title"] for p in book][:2] == ["Pricing", "Bread report (1)"] and await notebook.pages(store, "u1", "Theo") == []
        assert (await notebook.shelves(store, "u1"))[0]["pages"] == len(book)
        text = notebook.as_text(book)
        assert text.startswith("## Pricing\nPro is 12 dollars") and notebook.relevant(book, "anything", 10 ** 6) == text
        small = notebook.relevant(book, "how much is the Teams plan in dollars", 1500)
        assert "Teams is 30" in small and len(small) <= 1500
        try:
            await notebook.add(store, "u1", "Zoe Park", "Too much", "x" * (notebook.MAX_CHARS + 1))
            raise AssertionError("a notebook took more than it holds")
        except notebook.NotebookFull:
            pass
        assert len(await notebook.pages(store, "u1", "Zoe Park")) == len(book)      # nothing half-added
        for i in range(notebook.MAX_NOTEBOOKS - 1):
            await notebook.add(store, "u1", f"Host {i}", "", "A page.")
        try:
            await notebook.add(store, "u1", "One host too many", "", "A page.")
            raise AssertionError("an account started more notebooks than it may keep")
        except notebook.NotebookFull:
            pass
        await notebook.add(store, "u1", "Host 0", "", "A second page for a host that has a notebook.")
    asyncio.run(run())


@check("caller memory: proposed per caller for the show's hosts, used only once approved, and only by those hosts")
def _():
    from app import memory
    from app.models import ListenerComment

    async def run():
        store = LocalStore(tempfile.mkdtemp(prefix="podcasts-callers-"))
        callers = {"jo-uid": {"name": "Jo", "said": ["Where's the line between a prototype and production?"]},
                   "": {"name": "Nobody", "said": ["signed out"]}}
        assert await memory.propose_callers(store, "u1", callers, hosts=["Theo", "Ruby"], show_id="s1", show_title="Vibe coding") == 1
        assert await memory.propose_callers(store, "u1", callers, hosts=["Theo", "Ruby"], show_id="s1", show_title="Vibe coding") == 0
        item = (await memory.all_items(store, "u1"))[0]
        assert (item["scope"], item["caller_uid"], item["host_keys"], item["status"]) == ("caller", "jo-uid", ["theo", "ruby"], "pending")
        assert await memory.kept_callers(store, "u1") == [] and await memory.recall(store, "u1", "Theo") == []
        await store.put_item("u1", memory.KIND, {**item, "status": "kept"})
        kept = await memory.kept_callers(store, "u1")
        assert "Jo called in" in memory.returning(kept, "jo-uid", ["Ruby", "Someone new"], "private")
        assert memory.returning(kept, "jo-uid", ["Ruby"], "public") == ""        # asked on a private pod: stays there
        await store.put_item("u1", memory.KIND, {**item, "status": "kept", "visibility": "public"})
        kept = await memory.kept_callers(store, "u1")
        assert "Jo called in" in memory.returning(kept, "jo-uid", ["Ruby"], "public")
        assert memory.returning(kept, "jo-uid", ["Zoe Park"]) == "" and memory.returning(kept, "other", ["Ruby"]) == ""
        assert await memory.recall(store, "u1", "Theo") == []        # a caller memory is not about you
        many = {f"uid-{i}": {"name": f"Caller {i}", "said": [f"Question number {i}?"]} for i in range(8)}
        total = sum([await memory.propose_callers(store, "u1", many, hosts=["Theo"], show_id=f"s{n}", show_title=f"Show {n}")
                     for n in range(5)])
        assert total == memory.MAX_PENDING_CALLERS       # the queue of caller proposals is capped
    asyncio.run(run())
    line = prompts._comment_line(ListenerComment(id=3, name="Jo", text="Me again!", returning="Jo called in before."))
    assert "has called before" in line and "Jo called in before." in line
    assert "called before" not in prompts._comment_line(ListenerComment(id=4, name="Al", text="Hi"))


@check("caller consent: hosts remember a caller only if the creator asked and the caller hasn't said no")
def _():
    from types import SimpleNamespace as NS

    from app.main import MemorySettings
    from app.room import ShowRoom

    def may(room_on, uid="jo", role="listener", me=True):
        return ShowRoom._may_remember(NS(remember_callers=room_on), NS(uid=uid, role=role, remember_me=me))

    assert may(True)
    assert not may(False)                       # the creator never asked
    assert not may(True, me=False)              # the caller said no
    assert not may(True, uid=None, role="visitor") and not may(True, role="producer")
    assert MemorySettings(remember_me=False).model_dump() == {"remember_callers": None, "remember_me": False, "listener_notes": None}
    # Saying no in the middle of a show: it holds at once, and what the room noted is dropped.
    from app.room import Rooms
    conn, other = NS(uid="jo", remember_me=True), NS(uid="al", remember_me=True)
    room = NS(conns={1: conn, 2: other}, callers={"jo": {"name": "Jo", "said": ["Hi"]}, "al": {"name": "Al", "said": ["Yo"]}})
    live = Rooms()
    live._rooms["s1"] = room
    live.caller_consent("jo", False)
    assert conn.remember_me is False and other.remember_me is True and list(room.callers) == ["al"]
    live.caller_consent("jo", True)
    assert conn.remember_me is True and "jo" not in room.callers


@check("listener notes: one voice sways nothing; a sentiment needs three different listeners, then your yes")
def _():
    from app import feedback, memory

    async def run():
        store = LocalStore(tempfile.mkdtemp(prefix="podcasts-notes-"))

        async def note(uid, text, show="s1"):
            return await feedback.add(store, "owner", from_uid=uid, from_name=uid.title(), text=text, show_id=show,
                                      show_title="Daily Grind", hosts=["Mia Torres", "Jordan Blake"])

        asked = []

        async def find(notes, threshold):
            asked.append(len(notes))
            return [{"text": "Listeners want shorter intros.", "notes": [1, 2, 3]},      # jo, jo, al: two people
                    {"text": "Listeners want more caller questions.", "notes": [2, 3, 4, 99]}]   # jo, al, bea

        await note("jo", "Shorter intros please")
        await note("jo", "More questions from callers")
        await note("al", "Intro is long, and take more calls")
        assert not feedback.enough(await feedback.all_notes(store, "owner"))
        assert await feedback.consider(store, "owner", find) == 0 and asked == []       # two people: the model isn't even asked
        await note("bea", "I'd love more call-ins")
        assert await feedback.consider(store, "owner", find) == 1 and asked == [4]
        assert await feedback.consider(store, "owner", find) == 0 and asked == [4]       # cooldown
        items = await memory.all_items(store, "owner")
        assert len(items) == 1
        m = items[0]
        assert (m["scope"], m["status"], m["listeners"], m["host_keys"]) == ("audience", "pending", 3, ["mia torres", "jordan blake"])
        assert "caller questions" in m["text"]
        assert memory.audience(items, "Mia Torres") == [] and await memory.recall(store, "owner", "Mia Torres") == []   # not until approved
        m["status"] = "kept"
        await store.put_item("owner", memory.KIND, m)
        items = await memory.all_items(store, "owner")
        assert memory.audience(items, "mia  torres") == [m["text"]] and memory.audience(items, "Zoe Park") == []
        assert (await memory.recall(store, "owner", "Jordan Blake"))[0].startswith("Listeners have said:")
        used = {n["from_uid"]: n["used"] for n in await feedback.all_notes(store, "owner") if n["text"] != "Shorter intros please"}
        assert all(used.values())
        await note("jo", "Third note")
        try:
            await note("jo", "Fourth note")
            raise AssertionError("a fourth note on one pod got through")
        except feedback.TooManyNotes:
            pass
    asyncio.run(run())
    text = prompts.sentiment_input([{"from_uid": "u1", "text": "Hi", "hosts": ["Mia"], "show_title": "T"},
                                    {"from_uid": "u2", "text": "Yo", "hosts": [], "show_title": "T"},
                                    {"from_uid": "u1", "text": "Again", "hosts": ["Mia"], "show_title": "T"}])
    assert "1. L1," in text and "2. L2," in text and "3. L1," in text and "u1" not in text


@check("show intro: the opening you pick reaches the planner and a co-host, and a plain welcome adds nothing")
def _():
    from app.catalog import INTRO_OPENINGS, INTRO_OPENINGS_BY_ID
    from app.models import ShowIntroIn

    assert [o["id"] for o in INTRO_OPENINGS][0] == "warm" and len(INTRO_OPENINGS_BY_ID) == len(INTRO_OPENINGS) >= 5
    for o in INTRO_OPENINGS:
        assert "{show}" in o["sample"] and o["label"] and o["blurb"] and o["accent"].startswith("#")
    assert prompts.intro_opening("warm") == "" and prompts.intro_opening("nope") == "" and prompts.intro_opening("") == ""
    assert "cold open" in prompts.intro_opening("cold")
    assert ShowIntroIn(show_name="Walk").opening == "warm"
    host = [{"name": "Mia"}]
    plain = prompts.planner_system(ShowRequest(source="x", style="y", hosts=host, show_name="Walk"), "x", 0)
    late = prompts.planner_system(ShowRequest(source="x", style="y", hosts=host, show_name="Walk", intro_style="late"), "x", 0)
    assert "late-night radio" in late and "late-night radio" not in plain
    assert "news desk" in prompts.cohost_opening("Marc", 10, "Walk", "", opening="news")
    assert "news desk" not in prompts.cohost_opening("Marc", 10, "Walk", "")


@check("memory: what a host said about themselves is proposed, and handed back only to that host once kept")
def _():
    from app import memory

    async def run():
        store = LocalStore(tempfile.mkdtemp(prefix="podcasts-self-"))
        found = [{"text": "Marc is training for a half marathon.", "scope": "host"},
                 {"text": "Zoe Park said she grew up above a bakery in Busan.", "scope": "self"}]
        assert await memory.propose(store, "u1", found, host="Zoe Park", show_id="c1", show_title="Call") == 2
        items = await memory.all_items(store, "u1")
        mine = next(m for m in items if m["scope"] == "self")
        assert (mine["host_key"], mine["status"]) == ("zoe park", "pending")
        assert await memory.recall(store, "u1", "Zoe Park") == []
        for m in items:
            m["status"] = "kept"
            await store.put_item("u1", memory.KIND, m)
        got = await memory.recall(store, "u1", "Zoe Park")
        assert "Marc is training for a half marathon." in got
        assert "You said: Zoe Park said she grew up above a bakery in Busan." in got
        assert await memory.recall(store, "u1", "Nia Okoro") == []
    asyncio.run(run())
    assert "self" in prompts.memory_schema()["properties"]["memories"]["items"]["properties"]["scope"]["enum"]
    system = prompts.MEMORY_SYSTEM.format(user="Marc", host="Zoe", limit=6)
    assert "about THEMSELVES" in system and 'scope "self"' in system


@check("captions: the voice inside a line is found, with its lead-in, its pause and its tail left out")
def _():
    from app.audio import voiced_spans

    rate = 24000

    def tone(seconds, amp=6000):
        t = np.arange(int(seconds * rate)) / rate
        return (np.sin(2 * math.pi * 220 * t) * amp).astype("<i2").tobytes()

    def hush(seconds):
        return (np.random.default_rng(1).normal(0, 12, int(seconds * rate))).astype("<i2").tobytes()

    clip = hush(0.2) + tone(1.0) + hush(0.1) + tone(0.5) + hush(0.4) + tone(0.8) + hush(0.3)
    spans = voiced_spans(clip, rate)
    assert len(spans) == 2, spans                       # the 0.1 s dip is part of the first stretch
    (a, b), (c, d) = spans
    near = lambda got, want: abs(got / rate - want) < 0.05
    assert near(a, 0.2) and near(b, 1.8) and near(c, 2.2) and near(d, 3.0), [x / rate for x in (a, b, c, d)]
    assert voiced_spans(hush(1.0), rate) == [] and voiced_spans(b"", rate) == []


# ---- milestone 6: using your own voice ---------------------------------------------------

async def _own_store(uid="ann", cloning=True):
    """A store where `uid` has an own voice (voice_ownann01) and a designed one, cloning on or off."""
    from app import config, voices
    config.settings.voice_cloning = cloning
    s = LocalStore(tempfile.mkdtemp(prefix="m6-"))
    await s.put_item(uid, voices.KIND, {"id": "voice_ownann01", "kind": "own", "owner_uid": uid, "label": "Ann",
                                        "gender": "female", "fallback": "Leda", "kept": True, "missing": False})
    await s.put_item(uid, voices.KIND, {"id": "voice_desann01", "kind": "designed", "owner_uid": uid, "label": "Gravel",
                                        "gender": "male", "fallback": "Puck", "kept": True, "missing": False})
    return s


@check("your voice as a host: only the record says it's yours, nobody else may use it, and switched off it's refused")
async def _():
    from app import config, voices
    was = config.settings.voice_cloning
    try:
        s = await _own_store()
        hosts = [HostRequest(name="Ann", voice="voice_ownann01", own_voice=False),
                 HostRequest(name="Max", voice="voice_desann01", own_voice=True)]      # the browser's claim is ignored
        await voices.check_hosts(s, "ann", hosts)
        assert (hosts[0].own_voice, hosts[0].fallback, hosts[1].own_voice) == (True, "Leda", False)
        for uid in ("bob", None):                                                   # someone else, or nobody
            try:
                await voices.check_hosts(s, uid, [HostRequest(name="Ann", voice="voice_ownann01")])
                raise AssertionError("someone else's own voice was accepted")
            except voices.VoiceError as e:
                assert e.status == 403
        config.settings.voice_cloning = False
        try:
            await voices.check_hosts(s, "ann", [HostRequest(name="Ann", voice="voice_ownann01")])
            raise AssertionError("own voice accepted with cloning off")
        except voices.VoiceError:
            pass
        assert await voices.own_voice(s, "ann") is None
        late = [HostRequest(name="Ann", voice="voice_ownann01", fallback="Leda", own_voice=True)]
        await voices.check_hosts(s, "ann", late, lenient=True)                       # a draft started later
        assert (late[0].voice, late[0].own_voice) == ("Leda", False)
        # the label: whenever an own voice speaks, a host or the creator's opener
        assert voices.label(hosts, None, "Ann Lee") == {"name": "Ann Lee"}
        assert voices.label([HostRequest(name="Max", voice="Puck")], None, "Ann") is None
        assert voices.label([{"name": "x", "own_voice": False}], {"voice": "voice_ownann01"}, "Ann") == {"name": "Ann"}
    finally:
        config.settings.voice_cloning = was


@check("your voice opens the episode: only with your own voice, and the planner writes the line for you, not a host")
async def _():
    from app import config, voices
    from app import prompts
    from app.models import CreatorVoice
    was = config.settings.voice_cloning
    try:
        s = await _own_store()
        assert await voices.creator_for(s, "ann", "Ann", []) is None                 # nothing asked for
        assert await voices.creator_for(s, "bob", "Bob", ["memo"]) is None           # no own voice
        c = await voices.creator_for(s, "ann", "Ann", ["memo", "welcome", "memo", "bogus"])
        assert (c.voice, c.fallback, c.gender, c.opens) == ("voice_ownann01", "Leda", "female", ["memo", "welcome"])
        hosts = [{"name": "Zoe"}, {"name": "Dre"}]
        # a voice memo opened in your voice
        req = ShowRequest(source="x", style="calm", hosts=hosts, mode="recorded", creator=CreatorVoice(name="Ann", voice="voice_ownann01", opens=["memo"]))
        plan_sys = prompts.planner_system(req, "x")
        assert "`opener` is one line said before the cold open by Ann" in plan_sys and "voice memo" in plan_sys
        assert "welcome the listeners" in plan_sys                                   # the hosts still welcome
        assert prompts.plan_schema(2, opener=True)["required"][-1] == "opener"
        assert "opener" not in prompts.plan_schema(2)["properties"]
        # your intro's welcome in your voice: the hosts pick up from it
        req = req.model_copy(update={"show_name": "Ann Asks", "intro_line": "Questions worth asking.",
                                     "creator": CreatorVoice(name="Ann", voice="voice_ownann01", opens=["welcome"])})
        plan_sys = prompts.planner_system(req, "x")
        assert 'welcome the listeners to "Ann Asks"' in plan_sys and "pick up from Ann's welcome" in plan_sys
        assert plan_sys.count("Questions worth asking.") == 1                         # said once, by Ann
        plan = ShowPlan(title="T", tagline="t", hosts=[Host(name="Zoe", persona="p", voice="Kore"), Host(name="Dre", persona="p", voice="Puck")],
                        beats=[Beat(title="b", notes="n")])
        writer = prompts.writer_system(req, plan, "x", "calm", [])
        assert "opens with one line from Ann" in writer and "never write lines for them" in writer
        # a welcome with no show to welcome people to: no opener at all
        assert prompts.opener_rule(req.model_copy(update={"show_name": ""})) == ""
        assert prompts.opener_rule(ShowRequest(source="x", style="calm", hosts=hosts)) == ""
    finally:
        config.settings.voice_cloning = was


@check("your voice as a host: the writers keep to opinions and reactions, never private facts the source didn't give")
def _():
    from app import prompts
    from app.llm import _reconcile_hosts
    req = ShowRequest(source="x", style="calm", hosts=[{"name": "Ann", "voice": "voice_ownann01", "gender": "female",
                                                        "fallback": "Leda", "own_voice": True}, {"name": "Dre"}])
    planner = prompts.planner_system(req, "x")
    assert "Ann\", the show's creator speaking for themselves: keep the name" in planner
    assert "Ann is the show's creator, speaking for themselves" in planner and "anecdote" in planner   # the cold open too
    hosts = _reconcile_hosts(req, [Host(name="P", persona="", voice="Kore", gender="female"), Host(name="Q", persona="", voice="Puck", gender="male")])
    assert hosts[0].own_voice and not hosts[1].own_voice
    plan = ShowPlan(title="T", tagline="t", hosts=hosts, beats=[Beat(title="b", notes="n")])
    writer = prompts.writer_system(req, plan, "x", "calm", [])
    assert "Ann is the show's creator, speaking for themselves" in writer and "private life" in writer
    assert writer.count("is the show's creator, speaking for themselves") == 1         # Dre is just a host
    # a stock voice can't claim to be the creator's own
    stock = ShowRequest(source="x", style="calm", hosts=[{"name": "Ann", "voice": "Kore", "own_voice": True}])
    assert not _reconcile_hosts(stock, [Host(name="P", persona="", voice="Kore")])[0].own_voice


@check("your voice opens the episode: the plan's opener is said first, in your voice, and the hosts take over")
async def _():
    from app import llm, prompts
    from app.models import CreatorVoice
    g = llm.Gemini.__new__(llm.Gemini)
    g.settings = Settings()
    seen = {}

    async def plan_call(**kw):
        seen["schema"] = kw["schema"]
        return {"title": "T", "tagline": "t", "about": "a", "beats": [{"title": "b1", "notes": "n", "minutes": 2}] * 3,
                "hosts": [{"name": "Zoe", "gender": "female", "persona": "p", "voice": "Kore"},
                          {"name": "Ann", "gender": "male", "persona": "p", "voice": "Puck"}],
                "reactions": [], "opener": "  Hi, it's Ann.   I keep wondering about run clubs. ",
                "cold_open": [{"speaker": "Zoe", "text": "Run clubs!"}, {"speaker": "Ann", "text": "Everywhere."}]}
    g._json_call = plan_call
    creator = CreatorVoice(name="Ann", voice="voice_ownann01", fallback="Leda", gender="female", opens=["memo"])
    req = ShowRequest(source="x", style="calm", hosts=[{"name": "Zoe"}, {"name": "Ann"}], minutes=4, mode="recorded", creator=creator)
    plan = await g.plan_show(req, "x")
    assert "opener" in seen["schema"]["required"]
    # a host is called Ann too, so the creator speaks under a name no host has
    assert (plan.opener.speaker, plan.opener.text) == ("Ann (creator)", "Hi, it's Ann. I keep wondering about run clubs.")
    assert [ln.speaker for ln in plan.cold_open] == ["Zoe", "Ann"]

    runner = ShowRunner(req, "x", gemini=None, settings=Settings(speech_by_turn=False), room=StubRoom(), plan=plan)
    first = await runner._cold_open()
    assert [ln.speaker for ln in first.segment.lines] == ["Ann (creator)", "Zoe", "Ann"]
    voiced = []

    class Speaks:
        async def stream_speech(self, lines, hosts):
            voiced.append((lines[0].speaker, hosts[0].voice, hosts[0].fallback))
            yield b"\x10\x00" * 2400
    runner.gemini = Speaks()
    runner._commit(first)
    await asyncio.wait_for(runner._speak(first), 10)
    assert voiced[0] == ("Ann (creator)", "voice_ownann01", "Leda") and voiced[2][0] == "Ann"
    assert voiced[2][1] != "voice_ownann01"                         # the host called Ann speaks with her own voice
    assert not any(e.get("type") == "plan" and "opener" in e for e in runner.room.events)
    # an edited outline drops the cold open but keeps your line
    from app.memo import apply_edits
    from app.models import BeatEdit, ProduceMemo
    edited = apply_edits(plan, ProduceMemo(beats=[BeatEdit(title=t, notes="") for t in ("new", "two", "three")]))
    assert edited.cold_open == [] and edited.opener == plan.opener
    # with a host in the creator's own voice, the opener is theirs: one speaker, one voice
    own = plan.model_copy(update={"hosts": [plan.hosts[0], plan.hosts[1].model_copy(update={"own_voice": True, "voice": "voice_ownann01"})]})
    assert llm.creator_speaker("Ann", own.hosts) == "Ann"
    assert llm.creator_host(req, own.model_copy(update={"opener": Line(speaker="Ann", text="Hi")})) is None
    # no opener without a creator, whatever the model sends
    plain = await g.plan_show(req.model_copy(update={"creator": None}), "x")
    assert plain.opener is None and "opener" not in seen["schema"]["properties"]


@check("deleting your voice: setups, personas, templates, intros and drafts that used it go back to a studio voice")
async def _():
    from app import config, voices
    was = config.settings.voice_cloning
    try:
        s = await _own_store()
        own = {"id": "voice_ownann01", "kind": "own", "fallback": "Leda"}
        await s.put_item("ann", "personas", {"id": "p1", "name": "Ann", "voice": "voice_ownann01"})
        await s.put_item("ann", "personas", {"id": "p2", "name": "Zed", "voice": "Kore"})
        await s.put_item("ann", "setups", {"id": "s1", "hosts": [{"name": "Ann", "voice": "voice_ownann01", "own_voice": True}, {"name": "Dre", "voice": "Puck"}]})
        await s.put_item("ann", "callsetups", {"id": "c1", "host": {"name": "Ann", "voice": "voice_ownann01"}})
        await s.put_item("ann", "briefing_templates", {"id": "t1", "hosts": [{"name": "Ann", "voice": "voice_ownann01"}]})
        await s.put_item("ann", "memosetups", {"id": "m1", "open_in_my_voice": True})
        await s.create_user({"uid": "ann", "name": "Ann", "show_intro": {"show_name": "Ann Asks", "own_welcome": True}})
        await s.create_show({"id": "d1", "owner_uid": "ann", "owner_name": "Ann", "status": "draft", "own_voice": {"name": "Ann"},
                             "request": {"hosts": [{"name": "Ann", "voice": "voice_ownann01", "own_voice": True}],
                                         "creator": {"name": "Ann", "voice": "voice_ownann01"}}, "hosts": []})
        await s.create_show({"id": "f1", "owner_uid": "ann", "status": "ended", "own_voice": {"name": "Ann"},
                             "request": {"hosts": [{"name": "Ann", "voice": "voice_ownann01"}]}, "hosts": []})
        changed = await voices.forget(s, "ann", own)
        assert changed == {"personas": 1, "setups": 1, "callsetups": 1, "briefing_templates": 1, "memosetups": 1,
                           "intro": 1, "drafts": 1}, changed
        personas = {i["id"]: i for i in await s.list_items("ann", "personas")}
        assert (personas["p1"]["voice"], personas["p2"]["voice"]) == ("Leda", "Kore")
        setup = (await s.list_items("ann", "setups"))[0]
        assert [(h["voice"], h["own_voice"] if "own_voice" in h else False) for h in setup["hosts"]] == [("Leda", False), ("Puck", False)]
        assert (await s.list_items("ann", "callsetups"))[0]["host"]["voice"] == "Leda"
        assert (await s.list_items("ann", "briefing_templates"))[0]["hosts"][0]["voice"] == "Leda"
        assert (await s.list_items("ann", "memosetups"))[0]["open_in_my_voice"] is False
        assert (await s.get_user("ann"))["show_intro"]["own_welcome"] is False
        draft = await s.get_show("d1")
        assert draft["request"]["creator"] is None and draft["request"]["hosts"][0]["voice"] == "Leda" and draft["own_voice"] is None
        assert (await s.get_show("f1"))["own_voice"] == {"name": "Ann"}         # a finished pod keeps its audio and label
    finally:
        config.settings.voice_cloning = was


@check("the label: a pod in someone's own voice says so on its page and its card; the voice ID stays private")
def _():
    from app.main import _list_item, _public_doc, _public_request
    doc = {"id": "x", "own_voice": {"name": "Ann Lee"}, "hosts": [],
           "request": {"hosts": [], "creator": {"name": "Ann", "voice": "voice_ownann01"}}}
    assert _public_doc(doc)["own_voice"] == {"name": "Ann Lee"} and _list_item(doc)["own_voice"] == {"name": "Ann Lee"}
    assert "creator" not in _public_request(doc["request"])
    assert _public_doc({"id": "y", "hosts": []})["own_voice"] is None


# ---- W4: drop anything on the stage + relevance (docs/plans/demo-upgrades.md) -------------------
# Kind detection is client-side (static/js/live/drop.js); these cover the server: the photo
# judge's JSON, what ingest() carries, and where a listener's stray photo lands.

class _JudgingGemini:
    """describe_image as the W4 stub answers it: relevance follows the file name."""

    def __init__(self):
        self.calls = []

    async def describe_image(self, data, mime, name, *, topic="", chapter=""):
        from app.llm import ImageNote
        self.calls.append((name, topic, chapter))
        rel = "unrelated" if "unrelated" in name else "tangent" if "tangent" in name else "on_topic"
        return ImageNote(description=f"A photo called {name}.", relevance=rel, fit="One line, then on.")


_PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489")


@check("W4 describe_image: the photo judge answers JSON with description, relevance and fit")
def _():
    from app import llm
    data = json.loads(json.dumps({"description": " A tree. ", "relevance": "Tangent", "fit": "Sideways."}))
    assert set(prompts.IMAGE_SCHEMA["required"]) == {"description", "relevance", "fit"}
    assert prompts.IMAGE_SCHEMA["properties"]["relevance"]["enum"] == list(llm.RELEVANCE)
    note = llm.ImageNote(description=data["description"].strip(), relevance=data["relevance"].lower(), fit=data["fit"])
    assert (note.description, note.relevance, str(note)) == ("A tree.", "tangent", "A tree.")
    asked = prompts.image_input("cat.png", topic="Genesis: the first family", chapter="Cain and Abel")
    assert 'sent in as "cat.png"' in asked and "Genesis: the first family" in asked and "Cain and Abel" in asked
    assert "on_topic" in prompts.image_input("cat.png")       # nothing known yet: lean on-topic


@check("W4 fake Gemini: a photo's relevance follows its name, JSON only when the schema asks")
async def _():
    from tests import fake_gemini
    transport = httpx.ASGITransport(app=fake_gemini.app)
    schema = {"type": "object", "properties": {"description": {}, "relevance": {}, "fit": {}}}

    async def ask(name, with_schema=True):
        body = {"model": "gemini-x", "system_instruction": prompts.IMAGE_SYSTEM,
                "input": [{"type": "text", "text": prompts.image_input(name, topic="Genesis")},
                          {"type": "image", "data": "AAAA", "mime_type": "image/png"}]}
        if with_schema:
            body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
        async with httpx.AsyncClient(transport=transport, base_url="http://stub") as c:
            r = await c.post("/v1beta/interactions", json=body)
        assert r.status_code == 200, r.text
        return r.json()["steps"][0]["content"][0]["text"]

    assert json.loads(await ask("tree.png"))["relevance"] == "on_topic"
    assert json.loads(await ask("unrelated-cat.jpg"))["relevance"] == "unrelated"
    assert json.loads(await ask("a tangent.webp"))["relevance"] == "tangent"
    plain = await ask("tree.png", with_schema=False)
    assert plain.startswith("A hand-drawn family tree")      # an old-style caller still gets prose


@check("W4 ingest: a photo carries relevance and fit, and the show's topic and chapter reach the judge")
async def _():
    from app import ingest
    g = _JudgingGemini()
    got = await ingest.ingest("photo", caps=ingest.GUEST, gemini=g, filename="unrelated-cat.png", data=_PNG,
                              topic="Genesis: the first family", chapter="Cain and Abel")
    assert (got.kind, got.name, got.relevance, got.fit) == ("photo", "unrelated-cat.png", "unrelated", "One line, then on.")
    assert got.text.startswith("A photo called unrelated-cat.png.") and "How it could come up" in got.text
    assert g.calls == [("unrelated-cat.png", "Genesis: the first family", "Cain and Abel")]
    plain = await ingest.ingest("text", caps=ingest.GUEST, gemini=None, text="a note")
    assert plain.relevance == "" and plain.fit == ""      # only photos are judged


@check("W4 gate: a listener's unrelated photo waits for the next chapter; the producer's stays now")
def _():
    from app.main import _context_when
    assert _context_when("now", producer=False, relevance="unrelated") == "next"
    assert _context_when("now", producer=True, relevance="unrelated") == "now"
    assert _context_when("now", producer=False, relevance="tangent") == "now"
    assert _context_when("now", producer=False, relevance="on_topic") == "now"
    assert _context_when("background", producer=False, relevance="unrelated") == "background"
    assert _context_when("next", producer=False, relevance="") == "next"


@check("W4 brief: an unrelated item carries the one-warm-line note; public() shows its relevance")
def _():
    stray = ContextItem(id=3, kind="photo", name="cat.jpg", text="A cat.", when="next", added_by="Bob", relevance="unrelated")
    fine = ContextItem(id=4, kind="photo", name="tree.png", text="A tree.", when="now", added_by="Bob", relevance="on_topic")
    quiet = ContextItem(id=5, kind="photo", name="x.png", text="X.", when="background", relevance="unrelated")
    block = prompts.format_context([stray, fine, quiet])
    stray_line = next(l for l in block.splitlines() if l.startswith("[C3]"))
    fine_line = next(l for l in block.splitlines() if l.startswith("[C4]"))
    quiet_line = next(l for l in block.splitlines() if l.startswith("[C5]"))
    assert prompts.TANGENT_NOTE in stray_line and "Bob" in stray_line
    assert prompts.TANGENT_NOTE not in fine_line and prompts.TANGENT_NOTE not in quiet_line
    assert "one warm line" in prompts.WRITER_LIVE_RULES
    assert stray.public()["relevance"] == "unrelated" and "text" not in stray.public()
    assert ContextItem(kind="text", name="n", text="t").public()["relevance"] == ""


@check("W4 topic: the judge hears the plan's title and about, and the chapter on air")
def _():
    from types import SimpleNamespace
    from app.main import _show_topic
    plan = ShowPlan(title="Genesis", tagline="t", about="The first family.", hosts=[Host(name="Ivy", persona="", voice="Autonoe")],
                    beats=[Beat(title="Eden", notes="", minutes=1), Beat(title="Cain and Abel", notes="", minutes=1)])
    runner = SimpleNamespace(plan=plan, beat=1, req=SimpleNamespace(title="Draft title"))
    assert _show_topic({"title": "Doc title"}, SimpleNamespace(runner=runner)) == ("Genesis: The first family.", "Cain and Abel")
    runner.beat = 9
    assert _show_topic({}, SimpleNamespace(runner=runner))[1] == "Cain and Abel"     # past the last beat: the last one
    runner.plan = None
    assert _show_topic({"title": "Doc title"}, SimpleNamespace(runner=runner)) == ("Doc title", "")
    assert _show_topic({}, SimpleNamespace(runner=runner)) == ("Draft title", "")
# ---- W2 · the live stage (docs/plans/demo-upgrades.md): who's listening ----------------------------
# The tick names newly joined listeners for the producer only, and only signed-in ones.

@check("tick: the producer's tick names signed-in listeners who joined; everyone else gets the count only")
async def _():
    from app.room import Conn, ShowRoom

    class Planning:
        async def plan_show(self, *args):
            await asyncio.sleep(3600)

    class FakeWs:
        def __init__(self):
            self.sent = []

        async def send_text(self, text):
            self.sent.append(json.loads(text))

        async def send_bytes(self, data):
            pass

        async def close(self, code=1000):
            pass

    s = LocalStore(tempfile.mkdtemp(prefix="room-tick-"))
    doc = {"id": "tick1", "owner_uid": "ann", "vibe": None, "style_label": "", "accent": "#2F6BD0"}
    await s.create_show(doc)
    req = ShowRequest(source="x", style="calm", hosts=[{"name": "A"}], minutes=2)
    room = ShowRoom(doc=doc, request=req, source="x", gemini=Planning(), settings=Settings(), store=s,
                    on_closed=lambda _id: None, intro=_tone(2, 24_000, 0.1))   # some audio, so the room can finalize
    try:
        ann = Conn(FakeWs(), "producer", "Ann", "1.2.3.4", uid="ann", lid="l1")
        cid = Conn(FakeWs(), "listener", "Cid", "1.2.3.5", uid="cid", lid="l2")
        anon = Conn(FakeWs(), "visitor", "Visitor", "1.2.3.6", uid=None, lid="l3")
        for c in (ann, cid, anon):
            room.join(c, None, None)
        room._broadcast_clock()
        await asyncio.sleep(0.05)
        ticks = {c: [m for m in c.ws.sent if m.get("type") == "tick"] for c in (ann, cid, anon)}
        assert ticks[ann][-1]["listeners"] == 3 and ticks[ann][-1]["joined"] == ["Cid"], ticks[ann]   # never "Visitor"
        assert "joined" not in ticks[cid][-1] and "joined" not in ticks[anon][-1], (ticks[cid], ticks[anon])
        assert ticks[cid][-1]["listeners"] == 3
        room._broadcast_clock()
        await asyncio.sleep(0.05)
        assert [m for m in ann.ws.sent if m.get("type") == "tick"][-1]["joined"] == []   # each name is told once
        assert room.tick_event(cid).keys() == room.clock_event().keys()                  # a listener's tick is the plain clock
    finally:
        for c in (ann, cid, anon):
            room.leave(c)
        room.end_now("stopped")
        await asyncio.wait_for(room.finalized.wait(), 5)
        room.close()


# ---- W5: faces for your personas (app/faces.py) -----------------------------------------------

class _Painter:
    """The image model, in memory: every call draws the stub's tiny JPEG and remembers the prompt."""

    def __init__(self, fail_first=0):
        from tests.fake_gemini import TINY_JPEG
        self.jpeg = TINY_JPEG
        self.prompts: list[tuple[str, bool]] = []
        self.fail_first = fail_first

    async def generate_image(self, prompt, image=None, mime="image/jpeg"):
        self.prompts.append((prompt, image is not None))
        if self.fail_first:
            self.fail_first -= 1
            raise RuntimeError("503 passing trouble")
        return self.jpeg


_PERSONA = {"id": "p1", "name": "Dr. Maya Reyes", "gender": "female", "voice": "Kore", "likes": "jazz",
            "specialties": "octopuses", "persona": "A marine biologist who gets giddy about octopuses.", "context": "SECRET"}


@check("W5 faces: drawing stores four frames in the house style and sets the persona's face")
async def _():
    from app import faces
    s = LocalStore(tempfile.mkdtemp(prefix="faces-"))
    painter = _Painter(fail_first=1)                     # one passing failure is retried, not shown
    item = await faces.make(s, painter, "ann", _PERSONA)
    assert item["face"].startswith("/api/faces/ann/p1/") and item["face_made"] and item["context"] == "SECRET"
    assert len(painter.prompts) == 5 and painter.prompts[1][1] is False and all(edit for _, edit in painter.prompts[2:])
    portrait = painter.prompts[0][0]
    assert portrait.startswith(faces.STYLE) and "Dr. Maya Reyes, a woman" in portrait and "octopuses" in portrait
    assert "Never depict a real person" in portrait and portrait.endswith("Mouth closed.")
    assert [p for p, _ in painter.prompts[2:]] == [faces.EDIT_PROMPT.format(change=c) for c in faces.EDITS.values()]
    for frame in faces.FRAMES:
        data = await faces.frame(s, "ann", "p1", frame)
        assert data and faces.sniff_mime(data) == "image/jpeg", frame
    assert await faces.frame(s, "ann", "p1", "wink") is None and await faces.frame(s, "ann", "../p1", "closed") is None
    assert await faces.frame(s, "bob", "p1", "closed") is None
    # drawn again: a new version in the URL, so a cached old frame is never shown
    again = await faces.make(s, painter, "ann", {**item, "face_made": item["face_made"] - 5})
    assert again["face"].rsplit("/", 1)[0] == item["face"].rsplit("/", 1)[0]
    # removing: the frames go, the face comes off
    bare = await faces.remove(s, "ann", again)
    assert "face" not in bare and "face_made" not in bare and bare["name"] == "Dr. Maya Reyes"
    for f in faces.FRAMES:
        assert await faces.frame(s, "ann", "p1", f) is None, f
    await faces.forget(s, "ann", "never-drawn")          # nothing to delete is fine
    # Google refusing: the spending cap and a safety block each say so, not "try again"
    class Capped(_Painter):
        async def generate_image(self, *a, **k):
            exc = RuntimeError("RESOURCE_EXHAUSTED: quota")
            exc.code = 429
            raise exc
    try:
        await faces.make(s, Capped(), "ann", _PERSONA)
        raise AssertionError("drew past the cap")
    except faces.FaceError as e:
        assert e.status == 503 and e.calls == 1


@check("W5 faces: a draw that fails after a paid call still counts; its calls never exceed the budget")
async def _():
    from app import faces
    s = LocalStore(tempfile.mkdtemp(prefix="faces-"))

    class BrokenAfterOne(_Painter):
        async def generate_image(self, prompt, image=None, mime="image/jpeg"):
            self.prompts.append((prompt, image is not None))
            if image is None:
                return self.jpeg                      # the portrait comes; every edit fails
            raise RuntimeError("503 overloaded")
    painter = BrokenAfterOne()
    try:
        await faces.make(s, painter, "ann", _PERSONA)
        raise AssertionError("made a face without its frames")
    except faces.FaceError as e:
        assert e.status == 502 and e.calls == faces.MAX_CALLS == len(painter.prompts)   # retries stop at the budget
        assert faces.counted(e)                                                         # paid calls: no take back
    assert await faces.frame(s, "ann", "p1", "closed") is None                          # nothing half-kept
    # a failure after the first call counts even when it was the second frame's first try
    class Flaky(_Painter):
        async def generate_image(self, prompt, image=None, mime="image/jpeg"):
            self.prompts.append((prompt, image is not None))
            if len(self.prompts) == 2:
                exc = RuntimeError("blocked by safety")
                raise exc
            return self.jpeg
    try:
        await faces.make(s, Flaky(), "ann", _PERSONA)
        raise AssertionError("drew past a refusal")
    except faces.FaceError as e:
        assert e.status == 422 and e.calls == 2 and faces.counted(e)
    # refused before any call (a bad id): the take comes back
    try:
        await faces.make(s, _Painter(), "ann", {**_PERSONA, "id": "../p1"})
        raise AssertionError("drew for a bad id")
    except faces.FaceError as e:
        unpaid = e
    assert unpaid.calls == 0 and not faces.counted(unpaid)
    assert faces.counted(RuntimeError("anything else"))                                 # unknown trouble: counted
    # the same arithmetic the endpoint does, against the caps
    from app.limits import DailyCap
    cap = DailyCap(3)
    cap.take("ann/p1")
    if not faces.counted(unpaid):
        cap.give_back("ann/p1")
    assert cap.left("ann/p1") == 3
    cap.take("ann/p1")
    if not faces.counted(RuntimeError("after a paid call")):
        cap.give_back("ann/p1")
    assert cap.left("ann/p1") == 2


@check("W5 faces: the daily cap allows three a day per persona, ten a person, and gives a failed draw back")
def _():
    from app.limits import DailyCap
    t = FakeTime()
    cap = DailyCap(3, now=t)
    assert [cap.take("ann/p1") for _ in range(4)] == [True, True, True, False] and cap.left("ann/p1") == 0
    assert cap.take("ann/p2") and cap.left("bob/p1") == 3          # other personas and people are separate
    cap.give_back("ann/p1")                                         # a draw that failed isn't counted
    assert cap.take("ann/p1") and not cap.take("ann/p1")
    t.t += 86_400 - 10
    assert not cap.take("ann/p1")
    t.t += 20                                                       # the day's three drop out of the window together
    assert cap.left("ann/p1") == 3 and cap.take("ann/p1") and cap.left("ann/p1") == 2
    user = DailyCap(10, now=t)
    assert sum(user.take("ann") for _ in range(12)) == 10


@check("W5 faces: a cast persona's Host carries its face; a face that isn't yours is dropped")
async def _():
    from app import faces
    from app.llm import _reconcile_hosts
    s = LocalStore(tempfile.mkdtemp(prefix="faces-"))
    item = await faces.make(s, _Painter(), "ann", _PERSONA)
    await s.put_item("ann", "personas", item)
    mine = HostRequest(name="Dr. Maya Reyes", voice="Kore", persona="x", face=item["face"])
    forged = HostRequest(name="Brit", voice="auto", face="https://evil.example/x")
    stale = HostRequest(name="Old", voice="auto", face="/api/faces/ann/p1/1")       # an older version: gone
    await faces.check_hosts(s, "ann", [mine, forged, stale])
    assert (mine.face, forged.face, stale.face) == (item["face"], "", "")
    bobs = HostRequest(name="Dr. Maya Reyes", face=item["face"])
    await faces.check_hosts(s, "bob", [bobs])
    assert bobs.face == ""                                                        # not bob's persona
    req = ShowRequest(source="x", style="calm", hosts=[mine, forged], minutes=2)
    planned = [Host(name="A", persona="p", voice="Kore"), Host(name="B", persona="q", voice="Puck")]
    hosts = _reconcile_hosts(req, planned)
    assert hosts[0].face == item["face"] and hosts[1].face == ""
    assert cast_cohost(mine).face == item["face"]
    assert hosts[0].model_dump()["face"] == item["face"]                          # reaches the plan the client gets
    # a house host still gets the house face by name; a persona's own face wins over it
    assert Host(name="Dr. Maya Reyes", persona="", voice="Kore").face == ""


@check("W5 fake Gemini: an image call on the image model gets a JPEG, anything else a 404")
async def _():
    from tests import fake_gemini
    transport = httpx.ASGITransport(app=fake_gemini.app)
    body = {"contents": [{"role": "user", "parts": [{"text": "Portrait of X"}]}],
            "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "1:1"}}}
    async with httpx.AsyncClient(transport=transport, base_url="http://stub") as c:
        r = await c.post("/v1beta/models/gemini-3.1-flash-image:generateContent", json=body)
        assert r.status_code == 200, r.text
        part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
        import base64 as b64
        assert part["mimeType"] == "image/jpeg" and b64.b64decode(part["data"])[:3] == b"\xff\xd8\xff"
        assert fake_gemini.image_prompts[-1] == "Portrait of X"
        assert (await c.post("/v1beta/models/gemini-x:generateContent", json={"contents": []})).status_code == 404


# ---- seat passes (app/passes.py) ----------------------------------------------------

def _pass_settings(**kw) -> Settings:
    # every pass setting pinned, so a DEMO_PASS_* line in the developer's .env can't change the checks
    base = dict(data_dir=tempfile.mkdtemp(prefix="pass-"), demo_pass_secret="card-secret", demo_pass_seats=5,
                demo_pass_until="", demo_pass_host_email="", admin_emails="boss@example.com",
                demo_reset_credits=30, signup_credits=5)
    return Settings(**{**base, **kw})


@check("seat passes: tokens are per seat, forged or out-of-range ones open nothing, and they expire")
def _():
    from app import passes
    st = _pass_settings()
    t3 = passes.token(st, 3)
    assert passes.seat_for(st, t3) == 3 and t3.startswith("s3-")
    assert passes.seat_for(st, passes.token(st, 1)) == 1 and passes.token(st, 1) != t3
    assert passes.seat_for(st, "s3-" + "0" * 24) is None                    # forged signature
    assert passes.seat_for(st, t3.replace("s3-", "s6-")) is None            # seat 6 of 5
    assert passes.seat_for(st, "") is None and passes.seat_for(st, "../x") is None
    other = _pass_settings(demo_pass_secret="another")
    assert passes.seat_for(other, t3) is None                               # another secret, another deck
    assert passes.seat_for(Settings(data_dir=st.data_dir), t3) is None      # no secret: feature off
    dated = _pass_settings(demo_pass_until="2026-12-05")
    import calendar
    end = calendar.timegm(time.strptime("2026-12-06", "%Y-%m-%d"))          # the UTC midnight that ends 5 Dec
    assert passes.expires_at(dated) == end
    assert passes.seat_for(dated, passes.token(dated, 2), now=end - 36 * 3600) == 2
    assert passes.seat_for(dated, passes.token(dated, 2), now=end + 1) is None
    try:
        passes.token(st, 9)
        raise AssertionError("seat 9 of 5 got a token")
    except ValueError:
        pass
    # a seat's session (and its cookie) ends with the passes; everyone else's is untouched
    assert passes.session_ok(dated, "seat-2", now=end - 10) and not passes.session_ok(dated, "seat-2", now=end)
    assert passes.session_ok(dated, "someone-else", now=end + 99) and passes.session_ok(dated, None)
    assert not passes.session_ok(_pass_settings(demo_pass_secret=""), "seat-2")   # passes off: seat sessions off
    assert passes.cookie_max_age(dated, 30 * 86400, now=end - 7200) == 7200
    assert passes.cookie_max_age(st, 30 * 86400) == 30 * 86400


@check("seat passes: admitting a seat makes its account, tops it up, connects it to the presenter, and is idempotent")
async def _():
    from app import passes
    st = _pass_settings()
    s = LocalStore(st.data_dir)
    acc = Accounts(s, st.admins, st.signup_credits)
    await acc.sign_in({"uid": "boss", "email": "boss@example.com", "name": "The Presenter"})
    seat = await passes.admit(s, acc, st, 3)
    assert seat.uid == "seat-3" and seat.name == "Seat 3" and not seat.admin and seat.credits == 30
    assert await acc.connected("seat-3", "boss") and await acc.connected("boss", "seat-3")
    await acc.adjust_credits("seat-3", -12, reason="pod", show_id="x")
    again = await passes.admit(s, acc, st, 3)
    assert again.credits == 30 and len(await acc.connection_ids("boss")) == 1   # topped up, not doubled
    boss = await acc.get("boss")
    assert boss.credits == 5                                                 # the presenter's balance is untouched
    # a seat scanned before the presenter has ever signed in: the account still works, just unconnected
    lone = _pass_settings(admin_emails="nobody@example.com")
    s2 = LocalStore(lone.data_dir)
    acc2 = Accounts(s2, lone.admins, lone.signup_credits)
    first = await passes.admit(s2, acc2, lone, 1)
    assert first.credits == 30 and await acc2.connection_ids("seat-1") == []


@check("seat passes: every seat has a derived password that signs it in by hand, under the same rules as the card")
def _():
    from app import passes
    st = _pass_settings()
    pw = passes.password(st, 3)
    assert len(pw) == 8 and set(pw) <= set(passes.PASSWORD_ALPHABET) and pw == passes.password(st, 3)
    assert pw != passes.password(st, 4) and pw != passes.password(_pass_settings(demo_pass_secret="another"), 3)
    assert passes.seat_for_login(st, "seat3@seat.impromptu.test", pw) == 3
    assert passes.seat_for_login(st, "  SEAT3@Seat.Impromptu.TEST ", pw.upper()) == 3     # typed from a card
    assert passes.seat_for_login(st, "seat3@seat.impromptu.test", passes.password(st, 4)) is None
    assert passes.seat_for_login(st, "seat9@seat.impromptu.test", pw) is None            # seat 9 of 5
    assert passes.seat_for_login(st, "seat3@example.com", pw) is None                    # not a seat address
    assert passes.seat_for_login(st, "", "") is None and passes.seat_for_login(st, "seat3@seat.impromptu.test", "") is None
    dated = _pass_settings(demo_pass_until="2026-12-05")
    import calendar
    end = calendar.timegm(time.strptime("2026-12-06", "%Y-%m-%d"))
    assert passes.seat_for_login(dated, "seat2@seat.impromptu.test", passes.password(dated, 2), now=end - 1) == 2
    assert passes.seat_for_login(dated, "seat2@seat.impromptu.test", passes.password(dated, 2), now=end) is None
    assert passes.seat_for_login(_pass_settings(demo_pass_secret=""), "seat2@seat.impromptu.test", "anything") is None


@check("seat passes: preparing makes every seat at once, and the overview shows each one's link, sign-in and state")
async def _():
    from app import passes
    st = _pass_settings()
    s = LocalStore(st.data_dir)
    acc = Accounts(s, st.admins, st.signup_credits)
    before = await passes.overview(s, acc, st)
    assert before["enabled"] and not before["host_ready"] and [x["ready"] for x in before["seats"]] == [False] * 5
    assert before["seats"][2]["email"] == "seat3@seat.impromptu.test" and before["seats"][2]["password"] == passes.password(st, 3)
    assert before["seats"][2]["path"] == f"/pass/{passes.token(st, 3)}" and before["seats"][2]["credits"] == 0
    await acc.sign_in({"uid": "boss", "email": "boss@example.com", "name": "The Presenter"})
    made = await passes.prepare(s, acc, st)
    assert [u.uid for u in made] == [f"seat-{n}" for n in range(1, 6)]
    after = await passes.overview(s, acc, st)
    assert after["host"] == "boss@example.com" and after["host_ready"]
    assert all(x["ready"] and x["connected"] and x["credits"] == 30 for x in after["seats"])
    assert sorted(await acc.connection_ids("boss")) == [f"seat-{n}" for n in range(1, 6)]
    off = _pass_settings(demo_pass_secret="")      # (a bare Settings() would read DEMO_PASS_SECRET from .env)
    assert (await passes.overview(s, acc, off))["enabled"] is False and (await passes.overview(s, acc, off))["seats"] == []
    assert await passes.prepare(s, acc, off) == []


@check("podcast craft: hook-first cold open, recaps after call-ins and interruptions, a spoken takeaway, "
       "context before callbacks, no puns, one interview follow-up")
def _():
    from app.catalog import COHOST_MODES
    from app.models import InterruptNote, ListenerComment
    assert "is the hook and nothing else" in prompts.PLANNER_SYSTEM and "before anyone says hello" in prompts.PLANNER_SYSTEM
    r = _runner()
    r.beat = 1
    assert "spoken signpost" in prompts.writer_input(r._context()[0], r.plan)
    r.beat, r.end_requested = 3, True
    ctx = r._context()[0]
    final = prompts.writer_input(ctx, r.plan)
    assert "one thing to remember" in final and "one question" in final
    assert 'what it covered: "b0", "b1", "b2", "b3"' in final     # the look back names the beats
    assert ctx.lines_wanted == r._segment_lines() + 3          # room for the recap, the takeaway and the question
    assert "gets a few words of setup first" in prompts.WRITER_SYSTEM and "No puns" in prompts.WRITER_SYSTEM
    assert "say where the show was" in prompts.WRITER_LIVE_RULES
    assert "where that was" in prompts.bridge_text(InterruptNote(kind="ask", text="why?"))
    back = prompts._comment_line(ListenerComment(id=1, name="Sam", text="hi", returning="Sam asked about sleep."))
    assert "one line of context first" in back
    interview = next(m for m in COHOST_MODES if m["id"] == "interview")["prompt"]
    assert "at least one follow-up" in interview


@check("live levelling: a quiet voice comes up and a loud one down within the clamp; short or silent lines teach nothing")
def _():
    import numpy as np
    from app.audio import LEVEL_MAX_DB, VoiceLevel
    rate = 24_000

    def tone(dbfs: float, seconds: float = 1.5) -> bytes:
        t = np.arange(int(rate * seconds)) / rate
        return (np.sin(2 * np.pi * 180 * t) * (10 ** (dbfs / 20)) * np.sqrt(2) * 32767).astype("<i2").tobytes()

    lv = VoiceLevel()
    assert lv.gain("Ann") == 1.0                                   # nothing known yet: as it came
    lv.learn("Ann", tone(-30), rate)
    top = 10 ** (LEVEL_MAX_DB / 20)
    assert abs(lv.gain("Ann") - top) < 0.01 * top                  # +12 dB wanted, clamped to +6
    lv.learn("Bob", tone(-12), rate)
    loud = lv.gain("Bob")
    assert 0.45 < loud < 0.55                                      # -12 to -18 dBFS: about half
    lv.learn("Cat", tone(-24, seconds=0.3), rate)                  # too short to judge a voice by
    lv.learn("Dan", b"\x00\x00" * rate, rate)                      # silence
    assert lv.gain("Cat") == 1.0 and lv.gain("Dan") == 1.0
    out = np.frombuffer(VoiceLevel.apply(tone(-12), loud), dtype="<i2") / 32768.0
    assert abs(20 * np.log10(np.sqrt(np.mean(out ** 2))) + 18) < 0.6   # lands near -18 dBFS
    assert VoiceLevel.apply(b"\x01\x00", 1.0) == b"\x01\x00"         # unity gain: untouched
    lv.learn("Bob", tone(-30), rate)                               # a quiet line pulls the estimate, not all the way
    assert loud < lv.gain("Bob") < top


@check("check that: an empty call-in takes the hosts' last line, goes straight to the research desk, and comes back promised with sources")
async def _():
    r = _runner(research=True)
    r.gemini = desk = ResearchDesk()
    assert r.add_comment("Jo", "", "guest", check=True) == (None, "empty")      # nothing said yet, nothing typed
    r.transcript.append(Line(speaker="A", text="The Moon is about 400,000 km away."))
    c, err = r.add_comment("Jo", "", "guest", check=True)
    assert err is None and c.check and c.text == 'Check that: "The Moon is about 400,000 km away."'
    assert c.status == "promised" and c.research == "pending" and c.eta is None
    assert not r._context()[0].promised                                        # not due until the lookup lands
    await asyncio.gather(*list(r._research_tasks))
    assert c.research == "ready" and desk.asked == ["The Moon is about 400,000 km away."]
    ctx = r._context()[0]
    asked = prompts.writer_input(ctx, r.plan)
    assert [p.id for p in ctx.promised] == [c.id] and "a fact-check" in asked and "name the source" in asked
    # typed words are the claim; and the comment event carries the flag for the call-in card
    c2, _ = r.add_comment("Jo", "Is the Moon really that far?", "guest", check=True)
    assert c2.status == "promised" and c2.public()["check"] is True
    await asyncio.gather(*list(r._research_tasks))                          # the lookup runs in the background
    assert desk.asked[-1] == "Is the Moon really that far?" and c2.research == "ready"
    # Research off: a plain call-in with the claim in it; the hosts say how sure they are
    plain = _runner()
    plain.transcript.append(Line(speaker="A", text="Bats are blind."))
    c3, _ = plain.add_comment("Jo", "", "guest", check=True)
    assert c3.status == "queued" and c3.research is None and c3.check
    said = prompts._comment_line(plain._listener_comment(c3, set()))
    assert "how sure you are" in said and "name the source" not in said


@check("outro guarantee: only the sign-off ends the show; a last beat that is done makes the next segment the sign-off")
def _():
    r = _runner()
    r.beat = 3                                                  # the last beat, its time nearly used...
    r.room.clock.audio_end = int(3.9 * 60 * 24_000)
    r.beat_lines = 0                                            # ...and this is its first segment
    d = _draft(r, segment=SegmentDraft(lines=[Line(speaker="A", text="done")], beat_complete=True))
    assert not d.must_end
    assert r._commit(d) is False and not d.final                 # told it wasn't the final one: no close in it
    ctx = r._context()[0]
    assert ctx.must_end and not ctx.fast_close                   # so the next segment is the sign-off
    assert r._commit(_draft(r)) is True                          # which ends the show


@check("outro guarantee: the producer's \"end now\" is a two-line close, not a stop mid-line")
def _():
    r = _runner()
    r.seq = 1
    r.request_end(urgent=True, fast=True)
    ctx = r._context()[0]
    assert ctx.must_end and ctx.fast_close and ctx.lines_wanted == 2 and r.end_urgent
    text = prompts.writer_input(ctx, r.plan)
    assert "END THE SHOW RIGHT NOW" in text and "what it covered" not in text and "the last one is the close" in text
    assert r.interrupt("ask", "why?", 0) == "ending"             # too late to interrupt


@check("outro guarantee: a pre-voiced close plays when the show has to end without its written sign-off")
def _():
    from app.llm import _cast_reactions
    from app.models import Reaction
    r = _runner()
    # the planner's close is cast like any reaction, with room for a sentence
    cast = _cast_reactions([Reaction(speaker="A", kind="close", text="That is all we have time for tonight, thank you for listening, goodnight.")],
                           ["A"], r.plan.hosts)
    assert [c.kind for c in cast] == ["close"]
    assert r._play_close() is False                              # none voiced yet: nothing to play
    line = Line(speaker="A", text=cast[0].text)
    r.stingers["close"] = [(line, b"\x01\x00" * 2400)]
    before = r.room.clock.audio_end
    assert r._play_close() is True and r.signed_off and r.finished_writing
    seg = [e for e in r.room.events if e["type"] == "segment"][-1]
    assert seg["final"] is True and seg["lines"][0]["text"] == line.text
    assert r.room.clock.audio_end - before == 2400 + int(0.6 * 24_000)   # a breath, then the goodbye
    assert r._play_close() is False                              # said once


@check("the glass box: the runner says which segment is voiced and written, what's in front of the writer, and its numbers")
def _():
    r = _runner()
    p = r.pipe()
    assert p["voicing"] is None and p["writing"] is None and p["queued"] == 0 and p["cache"] == [0, 0]
    assert p["write_s"] == 8.0 and p["speech_lag_s"] == 3.0 and p["ahead_s"] == 0.0 and p["rewrites"] == 0
    d = _voiced(r, ["one"], 1)
    r._voicing = d
    r.add_comment("Jo", "hi", "guest")
    r.interrupt("deeper", "", 0)
    r.rewrites_total = 2

    class G:
        last_cache = (3515, 4636)
    r.gemini = G()
    p = r.pipe()
    assert p["voicing"] == 1 and p["queued"] == 1 and p["note"] == "deeper" and p["cache"] == [3515, 4636] and p["rewrites"] == 2


@check("the plan's close is voiced ahead of time, in its host's voice, and nothing else is")
async def _():
    from app.models import Reaction
    voiced = []

    class Stub:
        async def stream_speech(self, lines, hosts):
            voiced.append((lines[0].text, [h.name for h in hosts]))
            yield b"\x01\x00" * 1200
            yield b"\x02\x00" * 1200

    r = _runner()
    r.gemini = Stub()
    r.settings = Settings(stinger_delay_seconds=0)
    r.plan.reactions = [Reaction(speaker="A", kind="ask", text="Ooh, good question."),
                        Reaction(speaker="A", kind="close", text="That's all for tonight, thank you, goodnight.")]
    await asyncio.wait_for(r._voice_stingers(), 5)
    assert [t for t, _ in voiced] == ["That's all for tonight, thank you, goodnight."]
    assert list(r.stingers) == ["close"] and len(r.stingers["close"][0][1]) == 4800
    assert r._play_close() is True                              # and it is what plays if the show has to stop


@check("continue from here: the sign-off offers what's next, the final segment carries it, and the next episode's brief says what was covered and chosen")
def _():
    r = _runner()
    d = _draft(r, segment=SegmentDraft(lines=[Line(speaker="A", text="hi")], next_up=["x"]))
    r._commit(d)
    r._announce(d)
    assert "next_up" not in r.room.events[-1]                     # only the sign-off carries the offer
    r.beat, r.end_requested = 3, True
    ctx = r._context()[0]
    text = prompts.writer_input(ctx, r.plan)
    assert "next_up" in text and "next time" in text
    assert "next_up" in prompts.segment_schema(["A"], 8, final=True)["properties"]
    assert "next_up" not in prompts.segment_schema(["A"], 8)["properties"]
    d = _draft(r, segment=SegmentDraft(lines=[Line(speaker="A", text="bye")], beat_complete=True, next_up=[" the flood ", "", "a", "b", "c"]))
    assert r._commit(d) is True
    r._announce(d)
    assert r.room.events[-1]["final"] and r.room.events[-1]["next_up"] == ["the flood", "a", "b"]
    prev = {"title": "T1", "tagline": "tag", "beats": [{"title": "b0"}, {"title": "b1"}], "next_up": ["the flood", "the tower"]}
    closing = [{"speaker": "A", "text": f"line {i}"} for i in range(9)]
    brief = prompts.follow_on_brief(prev, closing, "the tower,  please")
    assert "PICKS UP WHERE THE LAST ONE LEFT OFF" in brief and '"b0", "b1"' in brief and "the flood; the tower" in brief
    assert 'The listener chose: "the tower, please"' in brief and "line 3" in brief and "line 2" not in brief   # the last six lines
    assert "take the first thing the hosts offered" in prompts.follow_on_brief(prev, [], "  ")
    assert len(prompts.follow_on_brief({"title": "x" * 5000}, closing, "y")) <= prompts.FOLLOW_ON_CHARS
    req = ShowRequest(source="s", style="calm", hosts=[{"name": "A"}], direction=brief)
    assert "EPISODE DIRECTION" in prompts._direction(req) and brief in prompts._direction(req)


@check("continue from here: the room keeps the hosts' offer from the final segment, and shows it with the pod")
async def _():
    from app.room import ShowRoom

    class Quiet:
        async def plan_show(self, *args):
            await asyncio.sleep(3600)

    s = LocalStore(tempfile.mkdtemp(prefix="room-"))
    doc = {"id": "cont1", "owner_uid": "ann", "vibe": None, "style_label": "", "accent": "#2F6BD0"}
    await s.create_show(doc)
    req = ShowRequest(source="x", style="calm", hosts=[{"name": "A"}], minutes=2)
    room = ShowRoom(doc=doc, request=req, source="x", gemini=Quiet(), settings=Settings(), store=s,
                    on_closed=lambda _id: None)
    room.publish({"type": "segment", "seq": 1, "beat": 0, "start": 0, "final": False, "lines": []})
    assert "next_up" not in room.doc and room.public_show()["next_up"] == []
    room.publish({"type": "segment", "seq": 2, "beat": 0, "start": 0, "final": True, "lines": [], "next_up": ["the flood"]})
    assert room.doc["next_up"] == ["the flood"] and room.public_show()["next_up"] == ["the flood"]
    room.close()


@check("a live pod closes on its theme: a breath, the ending, a fade; and \"ended\" says where the audio ends")
async def _():
    from app.mixer import LIVE_OUTRO_GAP_S, LIVE_OUTRO_S, outro_tail
    from app.room import ShowRoom
    rate = 24_000
    def theme(seconds):      # (_tone further up returns bytes by now) a quiet sine, float32
        return (0.1 * np.sin(2 * np.pi * 30 * np.arange(int(seconds * rate)) / rate)).astype(np.float32)
    tail = outro_tail(theme(14), rate)
    out = np.frombuffer(tail, "<i2")
    gap = int(LIVE_OUTRO_GAP_S * rate)
    assert len(out) == gap + int(LIVE_OUTRO_S * rate) and not out[:gap].any() and abs(int(out[-1])) < 50
    assert outro_tail(theme(0.5), rate) == b""                  # too short a theme: no outro

    class Quiet:
        async def plan_show(self, *args):
            await asyncio.sleep(3600)

    s = LocalStore(tempfile.mkdtemp(prefix="room-"))
    doc = {"id": "live2", "owner_uid": "ann", "vibe": None, "style_label": "", "accent": "#2F6BD0"}
    await s.create_show(doc)
    req = ShowRequest(source="x", style="calm", hosts=[{"name": "A"}], minutes=2)
    room = ShowRoom(doc=doc, request=req, source="x", gemini=Quiet(), settings=Settings(), store=s,
                    on_closed=lambda _id: None, intro=b"\x00\x00" * 2400, outro=tail)

    async def signed_off():
        return "signed_off"
    room.runner.run = signed_off                                 # the hosts said goodbye at once
    sent = []
    room._broadcast = lambda text: sent.append(json.loads(text))
    await asyncio.wait_for(room.finalized.wait(), 5)
    room.close()
    ended = [e for e in sent if e["type"] == "ended"][0]
    assert room.clock.audio_end == 2400 + len(out) and ended["end"] == room.clock.audio_end
    assert (await s.get_show("live2"))["samples"] == room.clock.audio_end


# ---- figure check (app/factcheck.py) ---------------------------------------------------------------

@check("figure check: figures are read the way they're written, and years and codes are not figures")
async def _():
    from app import factcheck as fc

    def got(t):
        return [(f.text, f.value) for f in fc.figures(t)]
    assert got("31% of adults") == [("31%", 31.0)]
    assert got("1.2 million people and $4.5bn") == [("1.2 million", 1.2e6), ("4.5bn", 4.5e9)]
    assert got("1,230,000 jobs, 30.8 per cent, 12k fans") == [("1,230,000", 1230000.0), ("30.8 per cent", 30.8),
                                                              ("12k", 12000.0)]
    assert got("COVID-19 in 2023, the 19th century, 24/7, 3D, version 1.2.3") == []
    assert [f.value for f in fc.figures("in 2023", years=True)] == [2023.0]
    assert got("on November 3, Nov. 3: 56,012 runners; marketing 5 apps") == [("56,012", 56012.0), ("5", 5.0)]


@check("figure check: a figure is found when the page rounds to it; otherwise it's a near miss, named")
async def _():
    from app import factcheck as fc
    page = fc.page_from_text("https://g.co/r1", "https://www.reuters.com/a", "Reuters",
                             "The survey found 30.8 percent of adults put tasks off.\n"
                             "Some 1,230,000 people took part in 2025.\nThree in 10 adults said so. Often ten.")
    found = fc.check_claim("About 31% of adults procrastinate", [page], "Reuters")
    assert found.status == "found" and found.quote == "The survey found 30.8 percent of adults put tasks off."
    assert found.url == "https://www.reuters.com/a" and found.domain == "reuters.com" and found.outlet_match
    assert fc.check_claim("1.2 million people took part", [page]).status == "found"   # 1,230,000 said as 1.2 million
    assert fc.check_claim("3 in 10 adults", [page]).status == "found"                 # "Three in 10"
    near = fc.check_claim("45% of adults and 1.2 million people", [page])
    assert near.status == "near" and near.missing == ["45%"] and "1,230,000" in near.quote   # the closest sentence
    assert fc.check_claim("1.25 million people", [page]).status == "near"             # 1.23 isn't 1.25
    assert fc.check_claim("Night sounds louder", [page]).status == "none"
    assert fc.check_claim("31% of adults", [fc.Page(asked="x", error="403")]).status == "unread"
    assert fc.outlet_matches("The New York Times", "nytimes.com")
    assert fc.outlet_matches("World Health Organization", "who.int")
    assert fc.outlet_matches("Pew Research Center", "pewresearch.org") and not fc.outlet_matches("Reuters", "bbc.co.uk")
    assert "NOT ON THE CITED PAGE: 45%" in fc.writer_tag(near) and fc.writer_tag(fc.Check("none")) == ""


def _figure_web():
    """A fake web: a Google grounding redirect to a Reuters page, and a page that refuses."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "vertexaisearch.cloud.google.com":
            return httpx.Response(302, headers={"location": "https://www.reuters.com/world/noise"})
        if request.url.host == "www.reuters.com":
            return httpx.Response(200, html="<html><title>Cities are louder at night | Reuters</title><body>"
                                            "<p>Night noise rose 31.2 percent in a decade, the study found.</p>"
                                            "<p>It surveyed 4,000 residents.</p></body></html>")
        return httpx.Response(403, text="no bots")
    return httpx.MockTransport(handler)


@check("figure check: a memo's findings are checked on the real pages, and the writers are told what's missing")
async def _():
    from app import factcheck as fc
    from app.models import Finding, ResearchDossier, WebSource
    real = sources._resolve

    async def fake_resolve(host, port):
        return ["93.184.216.34"]
    sources._resolve = fake_resolve
    try:
        redirect = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AbC"
        dossier = ResearchDossier(ok=True, findings=[
            Finding(id=1, claim="Night noise rose about 31% in ten years.", outlet="Reuters"),
            Finding(id=2, claim="Some 5 million city residents sleep badly.", outlet="Reuters"),
            Finding(id=3, claim="Night feels louder.", outlet="Reuters"),
        ], sources=[WebSource(title="reuters.com", url=redirect, domain="vertexaisearch.cloud.google.com"),
                    WebSource(title="paywall.example", url="https://paywall.example/x", domain="paywall.example")])
        tally = await fc.check_dossier(dossier, transport=_figure_web())
    finally:
        sources._resolve = real
    assert tally == {"found": 1, "near": 1, "unread": 0}, tally
    one, two, three = (f.check for f in dossier.findings)
    assert one["status"] == "found" and one["quote"] == "Night noise rose 31.2 percent in a decade, the study found."
    assert one["url"] == "https://www.reuters.com/world/noise" and one["outlet_match"]
    assert two["status"] == "near" and two["missing"] == ["5 million"] and three["status"] == "none"
    # the expiring Google redirect becomes the page's own address and title; the refused page stays as cited
    first, second = dossier.sources
    assert first.url == "https://www.reuters.com/world/noise" and first.domain == "reuters.com"
    assert first.title.startswith("Cities are louder") and second.url == "https://paywall.example/x"
    source = prompts.memo_source(_brief(), dossier, "Marc")
    assert "[R1] Night noise rose about 31% in ten years. — Reuters [figure checked: it's on reuters.com]" in source
    assert "[R2] Some 5 million city residents sleep badly. — Reuters [FIGURE NOT ON THE CITED PAGE: 5 million" in source
    assert "[R3] Night feels louder. — Reuters\n" in source + "\n"


@check("figure check: a live lookup's brief says which figures are on its pages before the hosts get it")
async def _():
    from app import factcheck as fc
    r = _runner(research=True)
    r.gemini = ResearchDesk()                       # "Zion Williamson averaged 24 points." citing espn.com
    r.settings = Settings(figure_check=True)
    real = fc.read_page
    zion = ("https://espn.com/z", "https://www.espn.com/nba/zion", "Zion stats")
    pages = {"ok": [fc.page_from_text(*zion, "Williamson is averaging 24.3 points per game this season.")],
             "near": [fc.page_from_text(*zion, "Williamson is averaging 21.7 points per game.")],
             "unread": [fc.Page(asked="https://espn.com/z", error="too slow")]}
    try:
        for case, want in (("ok", "found"), ("near", "near"), ("unread", "unread")):
            async def fake_read(url, case=case, **kw):
                assert url == "https://espn.com/z", url
                return pages[case][0]
            fc.read_page = fake_read
            c, _ = r.add_comment("Jo", f"Zion's numbers? ({case})", "listener")
            r._start_research("Zion Williamson points", comment=c)
            await asyncio.gather(*list(r._research_tasks))
            x = r.context[c.research_id]
            assert [k["status"] for k in x.checks] == [want], (case, x.checks)
            assert "FIGURE CHECK" in x.text and x.text.startswith("Zion Williamson averaged 24 points.")
            if want == "found":
                assert x.sources[0]["url"] == "https://www.espn.com/nba/zion" and "found on espn.com" in x.text
                assert x.checks[0]["quote"].startswith("Williamson is averaging 24.3")
            if want == "near":
                assert "NOT on any cited page" in x.text
            if want == "unread":
                assert "couldn't be opened" in x.text
            assert "text" not in x.public() and x.public()["checks"]     # listeners see the check, not the brief
    finally:
        fc.read_page = real
    r.settings = Settings(figure_check=False)
    c, _ = r.add_comment("Jo", "And now?", "listener")
    r._start_research("Zion again", comment=c)
    await asyncio.gather(*list(r._research_tasks))
    assert r.context[c.research_id].checks == [] and "FIGURE CHECK" not in r.context[c.research_id].text


@check("figure check: a sentence is checked on the pages cited for it, and the check stops once every figure is found")
async def _():
    from app import factcheck as fc
    from app.llm import citations
    # Gemini's citations are byte offsets into each text item of the answer; they come back
    # as character offsets into the stripped brief ("€" is three bytes)
    raw = " Sales hit €17.1 million. China rose 40%."
    text = raw.strip()
    b = raw.encode()
    first, second = b.index(b"Sales"), b.index(b"China")
    dump = {"steps": [{"type": "model_output", "content": [{"type": "text", "text": raw, "annotations": [
        {"type": "url_citation", "url": "https://g/a", "start_index": first, "end_index": b.index(b" China")},
        {"type": "url_citation", "url": "https://g/b", "start_index": second, "end_index": len(b)}]}]}]}
    got = citations(dump, text)
    assert [(c["url"], text[c["start"]:c["end"]]) for c in got] == [
        ("https://g/a", "Sales hit €17.1 million."), ("https://g/b", "China rose 40%.")], got
    assert citations(dump, "something else") == []
    assert [s for s, _, _ in fc.claim_spans(text)] == ["Sales hit €17.1 million.", "China rose 40%."]

    pages = {"https://g/a": fc.page_from_text("https://g/a", "https://a.example/x", "A", "Sales reached 17.1 million."),
             "https://g/b": fc.page_from_text("https://g/b", "https://b.example/y", "B", "Chinese sales rose 40 percent."),
             "https://g/slow": fc.page_from_text("https://g/slow", "https://slow.example/", "S", "Nothing.")}
    real = fc.read_page

    async def fake_read(url, **kw):
        await asyncio.sleep(2 if "slow" in url else 0.01)
        return pages[url]
    fc.read_page = fake_read
    try:
        sources = [{"url": u, "domain": "g"} for u in pages]
        t = time.monotonic()
        checks = await fc.check_brief(text, sources, citations=got, timeout=6.0)
        assert time.monotonic() - t < 1.0                        # didn't wait for the slow page
        assert [(c.status, c.domain) for c in checks] == [("found", "a.example"), ("found", "b.example")]
        assert sources[0]["url"] == "https://a.example/x" and sources[2]["url"] == "https://g/slow"
        # strict: a sentence's figure on a page it doesn't cite is a near miss
        swapped = [{**c, "url": {"https://g/a": "https://g/b", "https://g/b": "https://g/a"}[c["url"]]} for c in got]
        checks = await fc.check_brief(text, [{"url": u} for u in pages], citations=swapped, timeout=6.0)
        assert [c.status for c in checks] == ["near", "near"]
        # without citations, any page of the lookup will do
        checks = await fc.check_brief(text, [{"url": u} for u in pages], timeout=6.0)
        assert [c.status for c in checks] == ["found", "found"]
    finally:
        fc.read_page = real


def main() -> int:
    width = max(len(n) for n, _, _ in RESULTS)
    for name, ok, err in RESULTS:
        print(f"{'PASS' if ok else 'FAIL'} {name.ljust(width)}")
        if err:
            print(err)
    return 0 if all(ok for _, ok, _ in RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())

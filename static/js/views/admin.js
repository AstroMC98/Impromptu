// /admin — grant demo credits and, while OPEN_SIGNUPS is off, invite the emails that may
// create an account. Admins are the emails in ADMIN_EMAILS. People are tiles; the one you
// pick stands on a stage with their balance and the grant form (beside the list on a wide
// window, in a sheet on a phone).
import { api } from "../api.js";
import { shape } from "../cast.js";
import { material, waiting } from "../components.js";
import { html, setHtml } from "../html.js";
import { navigate } from "../router.js";
import { loginPath, session } from "../session.js";
import { applyAccent, callerColor } from "../theme.js";
import { openSheet } from "../ui.js";
import { fmtAgo, toast } from "../util.js";
import { appHeader, bindHeader } from "./library.js";

const wide = () => matchMedia("(min-width: 1024px)").matches;

export async function adminView(root) {
  if (!session.signedIn) {
    navigate(loginPath("/admin"), { replace: true });
    return null;
  }
  if (!session.admin) {
    navigate("/", { replace: true });
    return null;
  }
  applyAccent(document.documentElement, "#3A4250");
  let users = [];
  let picked = "";
  let timer = 0;
  let invites = null;   // {open_signups, invites: [{email, by, note, created_at}]}
  let links = [];       // open-door links: [{id, path, note, by, created_at, expires_at, max_uses, uses, open}]
  let seats = null;     // demo seats: {enabled, until, host, host_ready, seats: [{seat, email, password, path, ready, credits, connected}]}
  const el = document.createElement("div");
  el.className = "page-wrap";
  setHtml(el, html`
    ${appHeader({ search: false })}
    <main class="page wide personas-page admin-page">
      <div class="page-title"><div class="col">
        <h1 class="two">Admin.<span class="ask">Credits and accounts.</span></h1>
        <p class="muted">One credit is about ${1 / session.options.credits_per_minute} minute of pod.</p>
      </div></div>
      <section class="admin-invites" aria-label="Demo seats" data-seats></section>
      <section class="admin-invites" aria-label="Who may create an account" data-invites></section>
      <section class="admin-invites" aria-label="Open-door links" data-links></section>
      <section class="admin-invites" aria-label="Figure checks" data-figures></section>
      <div class="personas-body">
        <div class="personas-lists">
          <label class="sr-only" for="a-q">Search users</label>
          <input id="a-q" class="field intro-name admin-search" type="search" placeholder="Search by name or email">
          <div data-users>${waiting()}</div>
        </div>
        <aside class="personas-side" aria-label="The person you picked" data-side></aside>
      </div>
    </main>`);
  root.append(el);
  const offHead = bindHeader(el);

  /** The stage and the grant form for one person: beside the list, or in a sheet. */
  const panel = (u, done) => {
    const box = document.createElement("div");
    box.className = "admin-panel";
    setHtml(box, html`
      <div class="intro-stage stage ystage">
        ${material()}
        <span class="intro-air"><i aria-hidden="true"></i>Their balance</span>
        <div class="ystage-num">${shape(u.name, 60)}
          <span class="col"><strong class="credit-num">${u.credits ?? 0}</strong><span class="pstage-facts">credit${u.credits === 1 ? "" : "s"}</span></span></div>
        <div class="col admin-who"><strong class="pstage-name">${u.name}</strong>
          <span class="pstage-facts">${u.email} · seen ${fmtAgo(u.last_seen)}</span></div>
      </div>
      <form class="admin-grant" data-grant-form>
        <div class="chips" role="group" aria-label="Quick amounts">${[10, 30, 60, 120].map((n) => html`<button type="button" class="chip" data-amt="${n}" aria-pressed="${n === 30 ? "true" : "false"}">+${n}</button>`)}</div>
        <div class="field-pair">
          <span class="col"><label class="field-label" for="g-amt">Amount</label>
            <input id="g-amt" class="field" type="number" step="1" value="30" required></span>
          <span class="col"><label class="field-label" for="g-note">Note</label>
            <input id="g-note" class="field" maxlength="200" placeholder="Demo credits"></span>
        </div>
        <p class="faint small">A negative amount takes credits back.</p>
        <p class="error" role="alert" data-error></p>
        <button class="btn white big block" type="submit">Apply</button>
      </form>`);
    applyAccent(box.querySelector(".stage"), callerColor(u.name));
    const form = box.querySelector("form");
    form.addEventListener("click", (ev) => {
      const amt = ev.target.closest("[data-amt]");
      if (!amt) return;
      form.querySelector("#g-amt").value = amt.dataset.amt;
      for (const c of form.querySelectorAll("[data-amt]")) c.setAttribute("aria-pressed", String(c === amt));
    });
    form.querySelector("#g-amt").addEventListener("input", (ev) => {
      for (const c of form.querySelectorAll("[data-amt]")) c.setAttribute("aria-pressed", String(c.dataset.amt === ev.target.value));
    });
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      try {
        const r = await api.grant(u.uid, Number(form.querySelector("#g-amt").value), form.querySelector("#g-note").value.trim());
        u.credits = r.credits;
        toast(`${u.name} now has ${r.credits} credits.`);
        if (u.uid === session.me.uid) session.refresh();
        render();
        done?.();
      } catch (ex) {
        form.querySelector("[data-error]").textContent = ex.message;
      }
    });
    return box;
  };

  /** The demo seats (app/passes.py): one line per printed card, with the pass link, the email
   *  and password that sign into the seat by hand, and whether the account is ready. */
  const renderSeats = () => {
    const box = el.querySelector("[data-seats]");
    if (!seats) return;
    if (!seats.enabled) {
      setHtml(box, html`<div class="form-card"><h2 class="admin-door">Seat passes are off.</h2>
        <p class="muted">Set DEMO_PASS_SECRET on the server and the printed cards, these seats and their passwords come to life.</p></div>`);
      return;
    }
    const n = seats.seats.length;
    const allReady = seats.seats.every((s) => s.ready && (s.connected || !seats.host_ready));
    setHtml(box, html`
      <div class="form-card">
        <h2 class="admin-door">${n} seat${n === 1 ? "" : "s"} for the demo${seats.until ? `, until the end of ${seats.until}` : ""}.</h2>
        <p class="muted">Each printed card signs a phone straight into one of these accounts. A phone that can't scan signs in on the
          login page with the seat's email and password. Every seat is connected to <strong>${seats.host || "the first admin"}</strong>
          and topped up to ${session.options.demo_reset_credits || 0} credits.</p>
        ${seats.host_ready ? "" : html`<p class="error login-join" role="alert">${seats.host || "The presenter"} has no account here yet, so the seats
          aren't connected to anyone. Sign in with that account once, then prepare the seats again.</p>`}
        <ul class="admin-invite-list admin-seats">${seats.seats.map((s) => html`
          <li class="admin-seat">
            <span class="col admin-seat-who">${shape(s.name, 38)}
              <span class="col"><strong>${s.name}</strong>
                <span class="pstage-facts">${s.ready ? `${s.credits} credit${s.credits === 1 ? "" : "s"} · ${s.connected ? "connected" : "not connected"}` : "not made yet"}</span></span></span>
            <span class="col admin-seat-login">
              <span class="pstage-facts">Sign in with</span>
              <code class="admin-code">${s.email}</code>
              <code class="admin-code">${s.password}</code></span>
            <span class="row admin-link-actions">
              <button type="button" class="btn quiet" data-copy="${location.origin}${s.path}">Copy pass link</button>
              <button type="button" class="btn quiet" data-copy="${s.email}  ${s.password}">Copy sign-in</button></span></li>`)}</ul>
        <div class="row admin-seat-actions">
          <button type="button" class="btn ${allReady ? "quiet" : "white"}" data-prepare>${allReady ? "Top up all seats" : "Prepare all seats"}</button>
          <span class="faint small">${allReady ? "Every seat is made and connected." : "Makes every account now, so the list is complete before the first scan."}</span>
        </div>
      </div>`);
    box.querySelector("[data-prepare]").addEventListener("click", async (ev) => {
      ev.currentTarget.disabled = true;
      try {
        seats = await api.prepareSeats();
        renderSeats();
        toast(`All ${seats.seats.length} seats are ready.`);
        await load(el.querySelector("#a-q").value);
      } catch (ex) {
        toast(ex.message);
        renderSeats();
      }
    });
  };
  const loadSeats = async () => {
    seats = await api.adminSeats();
    // seats are made when a card is scanned; an admin opening this page wants them all there now
    if (seats.enabled && seats.seats.some((s) => !s.ready || (seats.host_ready && !s.connected))) {
      seats = await api.prepareSeats();
    }
    renderSeats();
  };

  /** The figure check (app/factcheck.py): how often research's numbers were on the pages
   *  it cited, and the near misses, to spot where grounding drifts. */
  const loadFigures = async () => {
    const box = el.querySelector("[data-figures]");
    const data = await api.adminFigureChecks();
    const t = data.tally;
    const total = t.found + t.near + t.unread;
    setHtml(box, html`
      <div class="form-card">
        <h2 class="admin-door">Figure checks</h2>
        <p class="muted">${total
          ? `In the last ${data.pods} pods, ${t.found} of ${total} figures from research were on the page it cited, ${t.near} were near misses and ${t.unread} couldn’t be checked (the page wouldn’t open).`
          : `No figures have been checked yet in the last ${data.pods} pods.`}</p>
        ${data.misses.length ? html`<ul class="admin-invite-list admin-figures">${data.misses.map((m) => html`
          <li><span class="col">
            <span><strong>${(m.missing || []).join(", ")}</strong> · ${m.claim}</span>
            <span class="faint small">${m.quote ? html`Closest on ${/^https?:\/\//i.test(m.url || "") ? html`<a href="${m.url}" target="_blank" rel="noopener noreferrer nofollow">${m.domain}</a>` : m.domain}: “${m.quote}”` : "No sentence on the pages had it."}</span>
            <span class="faint small">${m.title || "A pod"}${m.when ? ` · ${fmtAgo(m.when)}` : ""}</span>
          </span></li>`)}</ul>` : ""}
      </div>`);
  };

  /** The door: open to everyone, or admins plus the invited emails listed here. */
  const renderInvites = () => {
    const box = el.querySelector("[data-invites]");
    if (!invites) return;
    const open = invites.open_signups;
    setHtml(box, html`
      <div class="form-card">
        <h2 class="admin-door">${open ? "Anyone can create an account." : "New accounts are by invitation."}</h2>
        <p class="muted">${open
          ? "To close the door, set OPEN_SIGNUPS=false on the server. Then only admins, and the emails invited here, can create an account; everyone who already has one keeps signing in."
          : "Admins can always sign in. Everyone else needs their email on this list before their first sign-in; the invitation is used up by that sign-in."}</p>
        <form class="admin-invite" data-invite-form>
          <div class="field-pair">
            <span class="col"><label class="field-label" for="i-email">Email</label>
              <input id="i-email" class="field" type="email" autocomplete="off" maxlength="120" required placeholder="someone@example.com"></span>
            <span class="col"><label class="field-label" for="i-note">Note</label>
              <input id="i-note" class="field" maxlength="200" placeholder="Judge, 4 Dec"></span>
          </div>
          <p class="error" role="alert" data-invite-error></p>
          <button class="btn white" type="submit">Invite</button>
        </form>
        ${invites.invites.length ? html`<ul class="admin-invite-list">${invites.invites.map((i) => html`
          <li><span class="col"><strong>${i.email}</strong>
              <span class="pstage-facts">${i.note ? `${i.note} · ` : ""}invited by ${i.by} ${fmtAgo(i.created_at)}</span></span>
            <button type="button" class="btn quiet" data-uninvite="${i.email}">Remove</button></li>`)}</ul>`
          : html`<p class="faint small">Nobody is waiting at the door.</p>`}
      </div>`);
    box.querySelector("[data-invite-form]").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const errEl = box.querySelector("[data-invite-error]");
      errEl.textContent = "";
      try {
        const email = box.querySelector("#i-email").value.trim();
        await api.invite(email, box.querySelector("#i-note").value.trim());
        toast(`${email} can create an account now.`);
        await loadInvites();
      } catch (ex) {
        errEl.textContent = ex.message;
      }
    });
  };
  const loadInvites = async () => {
    invites = await api.adminInvites();
    renderInvites();
    renderLinks();
  };

  /** Open-door links: anyone who opens one may create an account, until it expires or runs out. */
  const fmtLeft = (at) => {
    const s = Math.max(0, at * 1000 - Date.now()) / 1000;
    if (s <= 0) return "expired";
    if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min left`;
    if (s < 86400 * 2) return `${Math.round(s / 3600)} h left`;
    return `${Math.round(s / 86400)} days left`;
  };
  const renderLinks = () => {
    const box = el.querySelector("[data-links]");
    if (!invites || invites.open_signups) { box.replaceChildren(); return; }
    setHtml(box, html`
      <div class="form-card">
        <h2 class="admin-door">Or share a link.</h2>
        <p class="muted">Anyone who opens one of these can create an account, until it expires or its uses run out. Remove a link and it stops working at once; accounts already made with it stay.</p>
        <form class="admin-invite" data-link-form>
          <div class="field-pair">
            <span class="col"><label class="field-label" for="k-note">Note</label>
              <input id="k-note" class="field" maxlength="200" placeholder="Judges' table, 4 Dec"></span>
            <span class="col"><label class="field-label" for="k-days">Good for</label>
              <select id="k-days" class="field">
                <option value="1">1 day</option><option value="3">3 days</option><option value="7" selected>7 days</option>
                <option value="30">30 days</option></select></span>
            <span class="col"><label class="field-label" for="k-max">Uses</label>
              <input id="k-max" class="field" type="number" min="0" max="10000" step="1" placeholder="no limit"></span>
          </div>
          <p class="error" role="alert" data-link-error></p>
          <button class="btn white" type="submit">Make a link</button>
        </form>
        ${links.length ? html`<ul class="admin-invite-list">${links.map((k) => html`
          <li><span class="col">
              <strong class="admin-link-url">${location.origin}${k.path}</strong>
              <span class="pstage-facts">${k.note ? `${k.note} · ` : ""}${k.uses} use${k.uses === 1 ? "" : "s"}${k.max_uses ? ` of ${k.max_uses}` : ""} · ${k.open ? fmtLeft(k.expires_at) : "closed"} · by ${k.by}</span></span>
            <span class="row admin-link-actions">
              <button type="button" class="btn quiet" data-copy="${location.origin}${k.path}">Copy</button>
              <button type="button" class="btn quiet" data-drop="${k.id}">Remove</button></span></li>`)}</ul>`
          : html`<p class="faint small">No links yet.</p>`}
      </div>`);
    box.querySelector("[data-link-form]").addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const errEl = box.querySelector("[data-link-error]");
      errEl.textContent = "";
      try {
        const max = box.querySelector("#k-max").value;
        const r = await api.makeLink(box.querySelector("#k-note").value.trim(), Number(box.querySelector("#k-days").value), max ? Number(max) : 0);
        await loadLinks();
        const url = `${location.origin}${r.link.path}`;
        try { await navigator.clipboard.writeText(url); toast("Link made and copied."); } catch { toast("Link made. Tap Copy to copy it."); }
      } catch (ex) {
        errEl.textContent = ex.message;
      }
    });
  };
  const loadLinks = async () => {
    links = (await api.adminLinks()).links;
    renderLinks();
  };

  const render = () => {
    if (!users.some((u) => u.uid === picked)) picked = users[0]?.uid || "";
    setHtml(el.querySelector("[data-users]"), users.length ? html`
      <div class="ptile-grid">${users.map((u) => html`
        <button type="button" class="ptile" data-pick="${u.uid}" aria-pressed="${u.uid === picked ? "true" : "false"}">
          ${shape(u.name, 38)}
          <span class="ptile-text"><strong>${u.name}</strong><span class="ptile-say">${u.email}</span>
            <span class="ptile-facts">seen ${fmtAgo(u.last_seen)}</span></span>
          <span class="credit-pill">${u.credits ?? 0}</span>
        </button>`)}</div>` : html`<div class="mem-none">No users match.</div>`);
    const side = el.querySelector("[data-side]");
    const u = users.find((x) => x.uid === picked);
    side.replaceChildren(...(u ? [panel(u)] : []));
  };
  const load = async (q = "") => {
    users = (await api.adminUsers(q)).users;
    render();
  };

  el.querySelector("#a-q").addEventListener("input", (e) => {
    clearTimeout(timer);
    timer = setTimeout(() => load(e.target.value).catch((ex) => toast(ex.message)), 250);
  });
  el.addEventListener("click", async (e) => {
    const cp = e.target.closest("[data-copy]");
    if (cp) {
      try { await navigator.clipboard.writeText(cp.dataset.copy); toast("Copied."); } catch { toast("Select it and copy it by hand."); }
      return;
    }
    const drop = e.target.closest("[data-drop]");
    if (drop) {
      drop.disabled = true;
      try {
        await api.dropLink(drop.dataset.drop);
        toast("That link no longer works.");
        await loadLinks();
      } catch (ex) {
        toast(ex.message);
        drop.disabled = false;
      }
      return;
    }
    const un = e.target.closest("[data-uninvite]");
    if (un) {
      un.disabled = true;
      try {
        await api.uninvite(un.dataset.uninvite);
        toast(`${un.dataset.uninvite} is no longer invited.`);
        await loadInvites();
      } catch (ex) {
        toast(ex.message);
        un.disabled = false;
      }
      return;
    }
    const b = e.target.closest("[data-pick]");
    if (!b) return;
    picked = b.dataset.pick;
    render();
    el.querySelector(`[data-pick="${CSS.escape(picked)}"]`)?.focus({ preventScroll: true });
    if (!wide()) {
      const u = users.find((x) => x.uid === picked);
      const sheet = openSheet({ title: `Credits for ${u.name}`, body: panel(u, () => sheet.close()) });
    }
  });

  render();
  await Promise.all([loadSeats().then(() => load()), loadInvites(), loadLinks(), loadFigures()]).catch((ex) => toast(ex.message));
  return { unmount() { offHead(); clearTimeout(timer); } };
}

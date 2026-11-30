// Showcase mode (Shift S, or the switch on /you): Home becomes a tour of the studio for a table
// demo. One big card at a time, ordered by how soon it pays off, each holding the real control:
// the first four act on the pod on air (or yesterday's finished episode), the rest start
// something. Nothing else is on the page. Shift R goes back to the first card.
import { api } from "../api.js";
import { html, setHtml } from "../html.js";
import { icon } from "../icons.js";
import { keys } from "../keys.js";
import { navigate } from "../router.js";
import { session } from "../session.js";
import { toast } from "../util.js";
import { appHeader, bindHeader, sleeve } from "./library.js";

// The sample pod the table runs on when nothing is on air (the talk-show template's hosts).
const SAMPLE_TOPIC = "The 1904 Olympic marathon in St. Louis: the strangest race ever run";
const SAMPLE_TEMPLATE = "talk-show";
const SAMPLE_MINUTES = 5;
const MODES = ["Banter", "Interview", "Debate", "Roleplay", "Educate me"];
const CARDS = ["Call in", "Talk to the hosts", "Restyle it", "Continue from here", "Start a pod", "Record a memo", "Co-host live", "A briefing now"];

let index = 0;       // the card in view; Shift R ("showcase-reset", presenter.js) puts it back to the first

const enc = encodeURIComponent;
const since = (s) => {
  const d = Date.now() / 1000 - (s.created_at || 0);
  return d < 3600 ? "just now" : d < 86400 ? `${Math.round(d / 3600)} h ago` : d < 172800 ? "yesterday" : `${Math.round(d / 86400)} days ago`;
};
const mins = (s) => (s.duration_s ? `${Math.floor(s.duration_s / 60)}:${String(Math.round(s.duration_s % 60)).padStart(2, "0")}` : `${s.minutes || 5} min`);

/** The library, sorted for the tour: the pod on air, the last finished pod, and the latest
 *  finished memo, co-host and briefing pods for the "made earlier" rows. */
async function studio() {
  const mine = (await api.listShows("mine").catch(() => ({ shows: [] }))).shows || [];
  const pods = mine.filter((s) => (s.kind || "pod") === "pod");
  const live = pods.find((s) => s.status === "live") || null;
  const ended = pods.find((s) => s.status === "finished") || null;
  const earlier = {};
  for (const k of ["memo", "cohost"]) earlier[k] = mine.find((s) => s.kind === k && s.status === "finished") || null;
  // Briefings live on /briefings and aren't in the library listing.
  const briefs = (await api.briefings().catch(() => ({ briefings: [] }))).briefings || [];
  earlier.briefing = briefs.find((b) => b.has_audio && b.status === "finished") || null;
  let offers = [];
  if (ended) {
    const d = await api.getShow(ended.id).catch(() => null);
    offers = (d && d.show && d.show.next_up) || [];
  }
  return { live, ended, offers, earlier };
}

const where = (s, note) => s ? html`<span class="sc-where">${sleeve(s, "sm")}<span><b>${s.title}</b>${note}</span></span>` : "";
const made = (s) => s ? html`<a class="sc-made" href="/show/${s.id}" data-link>${sleeve(s, "sm")}
  <span class="grow"><span class="sc-k">Made earlier</span><span class="sc-t">${s.title}</span></span><span class="sc-go small">${icon("play", 14)}${mins(s)}</span></a>` : "";

function cards(d) {
  const live = d.live;
  const onair = live ? where(live, html`<small>on air now · ${since(live)}</small>`) : html`<span class="sc-where"><span>Nothing on air yet. Start the sample pod and come back.</span></span>`;
  const startSample = html`<button type="button" class="sc-go white" data-sample><span class="rec-dot"></span>Start the sample pod</button><span class="sc-how">${SAMPLE_MINUTES} minutes, the talk show, on ${SAMPLE_TOPIC.split(":")[0]}</span>`;
  return html`
    <article class="sc-card" style="--gel:#D9437A" aria-label="Call in">
      <div class="sc-text"><span class="sc-eye"><span class="rec-dot"></span>On air now</span>
        <h3 class="two"><span>Call in.</span><span class="ask">The hosts read it out and react.</span></h3>
        <p>Send the hosts a message. They say your name, answer in character, and pick the thread back up. If they promise to come back to it, they do.</p>
        ${onair}</div>
      <div class="sc-panel">${live ? html`
        <form class="sc-form" data-callin><label class="sr-only" for="sc-callin">Your call-in</label>
          <input id="sc-callin" class="field sc-field" maxlength="500" placeholder="Ask the hosts anything" autocomplete="off">
          <button class="sc-go white" type="submit">Call in</button></form>
        <span class="sc-how">On air in about 25 s. Judges call in from their own phones: Shift Q puts the QR on the pod.</span>` : startSample}</div>
    </article>
    <article class="sc-card" style="--gel:#8F7BFF" aria-label="Talk to the hosts">
      <div class="sc-text"><span class="sc-eye"><span class="rec-dot"></span>On air now · you're the creator</span>
        <h3 class="two"><span>A word in their ear.</span><span class="ask">They finish the thought, then turn.</span></h3>
        <p>Hold to talk, or type. Nothing stops mid-word: the hosts take it like a note from the booth and the next segment turns toward it.</p>
        ${onair}</div>
      <div class="sc-panel">${live ? html`
        <form class="sc-form" data-note><label class="sr-only" for="sc-note">A note for the hosts</label>
          <input id="sc-note" class="field sc-field" maxlength="500" placeholder="Tell them something: why did Lorz take the car?" autocomplete="off">
          <button class="sc-go white" type="submit">Ask</button></form>
        <div class="sc-chips"><button type="button" class="sc-chip" data-open="interrupt">${icon("mic", 14, 2.2)}Hold to talk</button><button type="button" class="sc-chip" data-open="interrupt">Go deeper</button><button type="button" class="sc-chip" data-open="interrupt">Move on</button><button type="button" class="sc-chip" data-open="interrupt">Steer</button></div>
        <span class="sc-how">The hosts turn to it at the next segment, in about 20 s.</span>` : startSample}</div>
    </article>
    <article class="sc-card" style="--gel:#E0872B" aria-label="Restyle it">
      <div class="sc-text"><span class="sc-eye"><span class="rec-dot"></span>On air now · you're the creator</span>
        <h3 class="two"><span>Restyle it.</span><span class="ask">The hosts switch in two lines.</span></h3>
        <p>Pick another vibe and listen: the writing turns within a couple of lines, and the room re-tints.</p>
        ${live ? where(live, html`<small>${live.style_label || "its style"} · live</small>`) : onair}</div>
      <div class="sc-panel">${live ? html`
        <span class="sc-k">Switch to</span>
        <div class="sc-chips">${(session.options.presets || []).slice(0, 6).map((p) => html`<button type="button" class="sc-chip" data-open="restyle" data-vibe="${p.id}">${p.label}</button>`)}</div>
        <button type="button" class="sc-go white" data-open="restyle">Restyle now</button>
        <span class="sc-how">Hear the switch within two lines, about 20 s. The room re-tints with it.</span>` : startSample}</div>
    </article>
    <article class="sc-card" style="--gel:#3C9D6B" aria-label="Continue from here">
      <div class="sc-text"><span class="sc-eye">${d.ended ? since(d.ended) === "yesterday" ? "Yesterday's episode" : "The last episode" : "After the show"}</span>
        <h3 class="two"><span>Continue from here.</span><span class="ask">The next episode, one tap.</span></h3>
        <p>At the sign-off the hosts offer what they could cover next time. Pick one, or type your own: the next episode starts with the same hosts, style and source, and opens with a callback.</p>
        ${d.ended ? where(d.ended, html`<small>ended ${since(d.ended)} · ${mins(d.ended)}</small>`) : html`<span class="sc-where"><span>No finished episode yet. One is a sign-off away.</span></span>`}</div>
      <div class="sc-panel">${d.ended ? html`
        ${d.offers.length ? html`<span class="sc-k">The hosts offered</span><div class="sc-chips" data-offers>${d.offers.map((t) => html`<button type="button" class="sc-chip" data-topic="${t}">${t}</button>`)}</div>` : ""}
        <form class="sc-form" data-continue><label class="sr-only" for="sc-next">Or something else</label>
          <input id="sc-next" class="field sc-field" maxlength="300" placeholder="${d.offers.length ? "Or something else" : "What should the next episode get into?"}" autocomplete="off">
          <button class="sc-go white" type="submit">${icon("plus", 14, 2.6)}Start the next episode</button></form>
        <span class="sc-how">Theme in a few seconds, the callback in about 40 s.</span>` : ""}</div>
    </article>
    <article class="sc-card" style="--gel:#C64B9A" aria-label="Start a pod">
      <div class="sc-text"><span class="sc-eye">Make</span>
        <h3 class="two"><span>Start a pod.</span><span class="ask">From anything, live in a minute.</span></h3>
        <p>Type a topic, paste notes, or drop in a PDF, a link or a photo. The hosts are cast and the theme chosen; change anything or just go.</p></div>
      <div class="sc-panel"><form class="sc-paper" data-start>
        <label class="sr-only" for="sc-topic">A topic, your notes, or a link</label>
        <textarea id="sc-topic" class="field sc-area" rows="3" placeholder="A topic, your notes, or a link"></textarea>
        <div class="sc-row"><span class="sc-chip ink">Talk show</span><span class="sc-chip ink">2 hosts</span><span class="sc-chip ink">5 min</span><button class="sc-go ink" type="submit"><span class="rec-dot"></span>Go live</button></div>
      </form><span class="sc-how">Theme music at once, the hosts in about twenty seconds. It opens on its own page.</span></div>
    </article>
    <article class="sc-card" style="--gel:#E8A33C" aria-label="Record a memo">
      <div class="sc-text"><span class="sc-eye">Make</span>
        <h3 class="two"><span>Ramble for a minute.</span><span class="ask">Get an episode.</span></h3>
        <p>Say the idea out loud. The studio hears it, checks the claims, drafts the chapters and produces the pod. Review the outline first if you like.</p></div>
      <div class="sc-panel center"><a class="sc-ring" href="/memo" data-link aria-label="Record a memo"><span class="sc-mic rec">${icon("mic", 36, 2)}</span></a>
        <span class="sc-lab">Tap to record · up to 10:00</span>
        <div class="sc-chips"><a class="sc-chip" href="/memo" data-link>Upload a memo instead</a></div>${made(d.earlier.memo)}</div>
    </article>
    <article class="sc-card" style="--gel:#6E5BD6" aria-label="Co-host live">
      <div class="sc-text"><span class="sc-eye">Make</span>
        <h3 class="two"><span>Co-host live.</span><span class="ask">Talk it through on your phone.</span></h3>
        <p>Pick a co-host and a mode, and start a call. Cut in whenever you like. It's edited into an episode when you hang up.</p></div>
      <div class="sc-panel center"><div class="sc-chips">${MODES.map((m, i) => html`<a class="sc-chip ${i === 1 ? "on" : ""}" href="/cohost" data-link>${m}</a>`)}</div>
        <a class="sc-go white" href="/cohost" data-link>${icon("mic", 15, 2.2)}Start a call</a>${made(d.earlier.cohost)}</div>
    </article>
    <article class="sc-card" style="--gel:#2F8FB5" aria-label="A briefing now">
      <div class="sc-text"><span class="sc-eye">Just for you</span>
        <h3 class="two"><span>A briefing now.</span><span class="ask">From the things you watch.</span></h3>
        <p>Sites, links and searches on a watchlist. Make a private pod from what changed now, or have one waiting every morning.</p></div>
      <div class="sc-panel center"><a class="sc-go white" href="/briefings" data-link>Make one now</a><a class="sc-chip" href="/briefings" data-link>Every morning at 7:00</a>${made(d.earlier.briefing)}</div>
    </article>`;
}

export async function showcaseView(root) {
  const me = session.me;
  const first = me ? me.name.split(" ")[0] : "";
  const hour = new Date().getHours();
  const hello = hour < 12 ? `Morning, ${first}.` : hour < 18 ? `Hi ${first}.` : `Evening, ${first}.`;
  const el = document.createElement("div");
  el.className = "house-page home showcase";
  setHtml(el, html`
    ${appHeader({ search: false })}
    <main class="sc-main">
      <div class="sc-head">
        <h1 class="two"><span class="hello">${hello}</span> <span class="ask" data-ask>Looking at your studio…</span></h1>
        <div class="sc-nav"><span class="muted small" data-where></span>
          <button type="button" class="sc-arrow" data-action="prev" aria-label="Previous">${icon("chevronLeft", 18, 2.6)}</button>
          <button type="button" class="sc-arrow" data-action="next" aria-label="Next">${icon("chevronRight", 18, 2.6)}</button></div>
      </div>
      <div class="sc-rail"><div class="sc-track" data-track></div></div>
      <div class="sc-bar" role="tablist" aria-label="What the studio can do" data-bar>
        ${CARDS.map((c, k) => html`<button type="button" role="tab" data-k="${k}"><i></i><span>${c}</span></button>`)}
      </div>
    </main>`);
  root.append(el);
  const offHead = bindHeader(el);
  const track = el.querySelector("[data-track]");
  const bar = el.querySelector("[data-bar]");

  const show = (k) => {
    index = Math.max(0, Math.min(CARDS.length - 1, k));
    track.style.transform = `translateX(calc(-${index} * (var(--sc-w) + var(--sc-gap))))`;
    track.querySelectorAll(".sc-card").forEach((c, i) => c.classList.toggle("on", i === index));
    bar.querySelectorAll("button").forEach((b, i) => { b.classList.toggle("on", i === index); b.classList.toggle("done", i < index); b.setAttribute("aria-selected", String(i === index)); });
    el.querySelector("[data-where]").textContent = `${index + 1} of ${CARDS.length}`;
  };
  el.addEventListener("click", (e) => {
    const nav = e.target.closest("[data-action]");
    if (nav && el.contains(nav)) {
      if (nav.dataset.action === "prev") show(index - 1);
      if (nav.dataset.action === "next") show(index + 1);
      return;
    }
    const tab = e.target.closest("[data-bar] button");
    if (tab) show(Number(tab.dataset.k));
  });
  const onReset = () => show(0);
  addEventListener("showcase-reset", onReset);
  const offKeys = keys.scope("showcase", { ArrowLeft: "prev", ArrowRight: "next" }, el);

  let d;
  try {
    d = await studio();
  } catch (err) {
    toast(err.message);
    d = { live: null, ended: null, offers: [], earlier: {} };
  }
  if (!el.isConnected) return { unmount() { offHead(); offKeys(); removeEventListener("showcase-reset", onReset); } };
  el.querySelector("[data-ask]").textContent = d.live ? "The pod's on air. Try something on it." : "Pick something and try it.";
  setHtml(track, cards(d));
  show(index);

  // ---- the controls -------------------------------------------------------------------------
  const go = (path) => navigate(path);
  track.addEventListener("click", async (e) => {
    const open = e.target.closest("[data-open]");
    if (open && d.live) return go(`/show/${d.live.id}?open=${open.dataset.open}${open.dataset.vibe ? `&vibe=${enc(open.dataset.vibe)}` : ""}`);
    const topic = e.target.closest("[data-topic]");
    if (topic) {
      track.querySelectorAll("[data-topic]").forEach((b) => b.classList.toggle("on", b === topic));
      el.querySelector("#sc-next").value = topic.dataset.topic;
      return;
    }
    const sample = e.target.closest("[data-sample]");
    if (sample) {
      sample.disabled = true;
      try {
        const t = (session.options.templates || []).find((x) => x.id === SAMPLE_TEMPLATE);
        if (!t) throw new Error("The talk-show template isn't available.");
        const hosts = (t.hosts || []).map((h) => ({ name: h.name, persona: h.persona || "", voice: h.voice, gender: h.gender || "",
          likes: h.likes || "", specialties: h.specialties || "", skills: h.skills || "", face: h.face || "" }));
        const res = await api.createShow({ request: { source: SAMPLE_TOPIC, style: t.style, style_label: t.label, accent: t.accent, hosts,
          minutes: SAMPLE_MINUTES }, live: true, visibility: "connections", template: t.id });
        toast("The sample pod is starting. It keeps itself on air while Showcase mode is on.");
        go(`/show/${res.id}`);
      } catch (err) {
        toast(err.message, 8000);
        sample.disabled = false;
      }
    }
  });
  track.querySelector("[data-callin]")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = el.querySelector("#sc-callin").value.trim();
    go(`/show/${d.live.id}${text ? `?callin=${enc(text)}` : "?callin="}`);
  });
  track.querySelector("[data-note]")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = el.querySelector("#sc-note").value.trim();
    go(`/show/${d.live.id}?open=interrupt${text ? `&text=${enc(text)}` : ""}`);
  });
  track.querySelector("[data-start]")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = el.querySelector("#sc-topic").value.trim();
    go(text ? `/new?topic=${enc(text)}` : "/new");
  });
  track.querySelector("[data-continue]")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = e.target.querySelector("button[type=submit]");
    btn.disabled = true;
    try {
      const res = await api.continueShow(d.ended.id, { topic: el.querySelector("#sc-next").value.trim() });
      toast("The next episode is starting.");
      go(`/show/${res.id}`);
    } catch (err) {
      toast(err.message, 8000);
      btn.disabled = false;
    }
  });

  return { unmount() { offHead(); offKeys(); removeEventListener("showcase-reset", onReset); } };
}

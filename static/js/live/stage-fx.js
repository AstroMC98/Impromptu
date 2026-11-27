// What moves on the desktop stage besides the hosts (W2, docs/plans/demo-upgrades.md): the
// call-in that travels from the panel's side to the desk and comes back answered, the
// presence chip and the producer's "Cid joined" toast. The studio calls frame(pos) every
// animation frame, onEvent(e) for every store event, destroy() on leave.
//
// Everything on the card is a selector of the store and the playhead (the same segments
// and statuses the Call-ins tab reads), so a replay shows the journey at the moments it
// was heard, and someone 20 s behind live sees it 20 s later.
import { avatar } from "../components.js";
import { html, setHtml } from "../html.js";
import { icon } from "../icons.js";
import { reduced } from "../motion.js";
import { callerColor } from "../theme.js";

const LINGER_SECONDS = 6;     // an answered call-in stays beside the hosts this long after its segment
const LEAVE_MS = 420;         // the card's fade out (CSS: callcard-out)
const TOAST_MS = 3000;

/** Where a call-in is on its journey at pos, or null when it isn't on the desk.
 *  promised: the hosts read it out and said they'd come back (amber), looking it up or not;
 *  answered: the segment that answers it is on air (or just ended: it lingers). */
export function journey(store, c, pos) {
  if (!c || ["removed", "declined", "too_late", "missed"].includes(c.status)) return null;
  const pseg = c.promised_seq ? store.segBySeq.get(c.promised_seq) : null;
  const aseg = c.status === "on_deck" && c.seq ? store.segBySeq.get(c.seq) : null;
  const research = c.research_id ? store.context.get(c.research_id) : null;
  const source = (research?.sources || []).find((s) => s.domain || s.title);
  const outlet = source ? source.domain || source.title : "";
  if (aseg && pos >= aseg.start && aseg.samples !== 0) {
    const end = aseg.start + store.segLength(aseg);
    if (pos >= end + LINGER_SECONDS * store.rate) return null;
    return { phase: "answered", since: aseg.start, onAir: pos < end, outlet,
             says: outlet ? `Answered on air · source: ${outlet}` : "Answered on air" };
  }
  if (pseg && pos >= pseg.start && (c.status === "promised" || c.status === "on_deck")) {
    const looking = c.research === "pending";
    return { phase: "promised", since: pseg.start, looking, outlet,
             says: looking ? "Promised · looking it up" : outlet ? `Promised · found it on ${outlet}` : "Promised · coming back to it" };
  }
  return null;
}

/** The one call-in on the desk at pos: on air first, then the latest open promise, then
 *  one just answered, still lingering. */
export function callcardAt(store, pos) {
  let best = null;
  const rank = (j) => (j.phase === "answered" ? (j.onAir ? 0 : 2) : 1);
  for (const c of store.comments.values()) {
    const j = journey(store, c, pos);
    if (!j) continue;
    if (!best || rank(j) < rank(best.j) || (rank(j) === rank(best.j) && j.since > best.j.since)) best = { c, j };
  }
  return best;
}

function card(store, c, j) {
  const you = store.isMine(c);
  return html`
    <div class="pl-callcard ${j.phase}" data-id="${c.id}">
      ${avatar(c.name, callerColor(c.name), 30)}
      <div class="cc-body">
        <span class="cc-name">${you ? `${c.name} (you)` : c.name}</span>
        <span class="cc-text">${c.text}</span>
        <span class="cc-lamp" aria-live="polite">${lampLine(j)}</span>
      </div>
    </div>`;
}

function lampLine(j) {
  const lamp = j.phase === "answered" ? "green" : j.looking ? "amber chase" : "amber";
  return html`<span class="lamp ${lamp}" aria-hidden="true"></span>${j.says}`;
}

function presence(n, live) {
  if (!n && !live) return "";
  return html`<span class="pl-presence" role="status">${icon("headphones", 14, 2.2)}${n} listening</span>`;
}

function joinedLine(names) {
  const clean = names.map((n) => String(n || "").trim()).filter(Boolean);
  if (!clean.length) return "";
  if (clean.length === 1) return `${clean[0]} joined`;
  if (clean.length === 2) return `${clean[0]} and ${clean[1]} joined`;
  return `${clean[0]}, ${clean[1]} and ${clean.length - 2} other${clean.length > 3 ? "s" : ""} joined`;
}

export function mountStageFx(el, ctl, regions) {
  const s = ctl.store;
  const fx = el.querySelector("[data-fx]");
  const presenceSlot = el.querySelector("[data-fx-presence]");
  if (!fx) return { frame() {}, onEvent() {}, destroy() {} };

  // ---- the call-in card -------------------------------------------------------------
  let cardEl = null;       // the card on the desk
  let cardId = null;
  let cardKey = "";
  let leaving = null;      // the card fading out (so a new one can arrive meanwhile)
  const timers = new Set();
  const later = (fn, ms) => {
    const t = setTimeout(() => { timers.delete(t); fn(); }, ms);
    timers.add(t);
    return t;
  };

  const dismiss = () => {
    if (!cardEl) return;
    const old = cardEl;
    cardEl = null;
    cardId = null;
    cardKey = "";
    if (leaving) leaving.remove();
    leaving = old;
    old.classList.add("leave");
    later(() => { old.remove(); if (leaving === old) leaving = null; }, reduced() ? 160 : LEAVE_MS);
  };

  const frameCard = (pos) => {
    const pick = callcardAt(s, pos);
    if (!pick) return dismiss();
    const { c, j } = pick;
    const key = `${c.id}|${j.phase}|${j.says}|${c.text}`;
    if (key === cardKey) return;
    if (c.id !== cardId) {
      dismiss();
      const holder = document.createElement("div");
      setHtml(holder, card(s, c, j));
      cardEl = holder.firstElementChild;
      cardEl.classList.add("arrive");
      fx.append(cardEl);
      cardId = c.id;
    } else {
      // Same caller, new state: the lamp flips in place (amber to green) and the card nods.
      cardEl.classList.remove("promised", "answered");
      cardEl.classList.add(j.phase, "flip");
      setHtml(cardEl.querySelector(".cc-lamp"), lampLine(j));
      later(() => cardEl?.classList.remove("flip"), 600);
    }
    cardKey = key;
  };

  // ---- who's listening --------------------------------------------------------------
  let presenceKey = "";
  const renderPresence = () => {
    if (!presenceSlot) return;
    const key = `${s.listeners}|${ctl.live}`;
    if (key === presenceKey) return;
    presenceKey = key;
    setHtml(presenceSlot, presence(s.listeners, ctl.live && !s.ended));
  };

  const toasts = [];
  let toastEl = null;
  const dealToast = () => {
    if (toastEl || !toasts.length) return;
    const text = toasts.shift();
    toastEl = document.createElement("div");
    toastEl.className = "pl-toast";
    toastEl.setAttribute("role", "status");
    toastEl.textContent = text;
    fx.append(toastEl);
    later(() => {
      const t = toastEl;
      toastEl = null;
      t.classList.add("leave");
      later(() => { t.remove(); dealToast(); }, reduced() ? 160 : 260);
    }, TOAST_MS);
  };

  return {
    frame(pos) {
      frameCard(pos);
    },
    onEvent(e) {
      if (e.type === "tick" || e.type === "init" || e.type === "snapshot" || e.type === "replay") renderPresence();
      if (e.type === "tick" && s.producer && Array.isArray(e.joined) && e.joined.length) {
        const line = joinedLine(e.joined);
        if (line && !toasts.includes(line)) {
          toasts.push(line);
          if (toasts.length > 3) toasts.shift();
          dealToast();
        }
      }
      if (e.type === "ended") renderPresence();
    },
    destroy() {
      for (const t of timers) clearTimeout(t);
      timers.clear();
      cardEl?.remove();
      leaving?.remove();
      toastEl?.remove();
      cardEl = leaving = toastEl = null;
    },
  };
}

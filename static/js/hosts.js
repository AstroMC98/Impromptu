// The hosts on screen: what they are doing (speaking, working, idle) and how each is drawn.
// Moved out of components.js so the faces work (docs/plans/demo-upgrades.md, W1) owns one file.
// Rules from Dusk: idle is completely still; only speaking and working move. A face (a house
// host) is the one exception: it blinks now and then while idle, the way a person does.
import { html } from "./html.js";
import { reduced } from "./motion.js";
import { ring } from "./ring.js";
import { session } from "./session.js";

/** What the hosts are doing: who is speaking (only while it's playing), and whether they're
 *  working (planning, or writing what comes next). Anything else is idle. */
export function hostState(store, ctl, pos) {
  const at = store.lineAt(pos);
  const playing = !ctl || (ctl.play.started && !ctl.play.paused);
  const speaking = playing && at && !at.done ? at.seg.lines[at.idx]?.speaker || "" : "";
  let working = false;
  if (ctl?.live && !store.ended) {
    working = !store.segments.length
      || (playing && !speaking && !store.inIntro(pos) && store.state !== "holding" && (ctl.play.buffering || ctl.atAudioEdge(pos)));
  }
  return { speaking, working };
}

/** A host's face, if the house drew one (static/faces/house, app/house.py): the URL prefix
 *  the server put on the host, or, for a pod made before the faces or a persona copied from
 *  the cast, the house host with the same name. "" means the voice shape. */
export function faceOf(host) {
  if (!host) return "";
  if (host.face) return host.face;
  const name = host.name || "";
  return (name && session.options?.persona_presets?.find((p) => p.name === name)?.face) || "";
}

const FRAMES = ["closed", "half", "open", "blink"];

/** The four frames of a face, the closed mouth showing; faceTick swaps them. */
export const faceFrames = (face) => html`<span class="face" data-frame="closed">${
  FRAMES.map((f) => html`<img src="${face}/${f}.jpg" class="${f === "closed" ? "on" : ""}" data-f="${f}" alt="" draggable="false" decoding="async">`)}</span>`;

/** A host as a voice shape, or as a face in a circle when the host has one. It has three
 *  states and only two of them move: "talk" (the shape follows their voice, --lv; a face
 *  mouths along and nods), "work" (a ring of dots turns around a still shape), and idle (""),
 *  which is still. `host` is the host record when the caller has one. */
export function orb(i, state = "", size = 28, host = null) {
  const c = session.hostColor(i);
  const face = faceOf(host);
  return html`<span class="orb ${face ? "face" : ""} ${state}" style="--a:${c.label};--b:${c.avatar};--size:${size}px" data-i="${i}" aria-hidden="true">${
    face ? faceFrames(face) : ""}${
    state === "work" ? ring({ cls: "orb-ring", lit: (k) => k < 16, r: 46, dot: 3.2 }) : ""}</span>`;
}

const CLOSED_BELOW = 0.22;     // --lv under this: mouth closed
const OPEN_FROM = 0.55;        // from this: mouth open; between, lips parted
const BLINK_MS = 120;
const BLINK_EVERY = 4000;      // an idle face blinks about this often, each host on its own beat

const lvOf = (o) => parseFloat(o.style.getPropertyValue("--lv") || o.parentElement?.style.getPropertyValue("--lv")) || 0;

/** Once a frame, from the view's frame loop: every face under `root` mouths its level (--lv is
 *  set on each talking orb, or on its chip, by the view) and nods on the loud syllables; an idle
 *  face blinks. Only the frame class and a transform change, nothing is re-rendered. */
export function faceTick(root) {
  if (!root) return;
  const now = performance.now();
  const calm = reduced();
  for (const o of root.querySelectorAll(".orb.face")) {
    const face = o.firstElementChild;
    if (!face) continue;
    let frame = "closed";
    let move = "";
    if (o.classList.contains("talk")) {
      const lv = lvOf(o);
      frame = lv < CLOSED_BELOW ? "closed" : lv < OPEN_FROM ? "half" : "open";
      if (!calm) move = `translateY(${(-lv * 3).toFixed(2)}px) rotate(${(Math.sin(now / 160) * lv * 2).toFixed(2)}deg)`;
    } else if (!o.classList.contains("work")) {
      const i = Number(o.dataset.i) || 0;
      frame = (now + i * 1370) % BLINK_EVERY < BLINK_MS ? "blink" : "closed";
    }
    if (face.style.transform !== move) face.style.transform = move;
    if (face.dataset.frame !== frame) {
      face.dataset.frame = frame;
      for (const img of face.children) img.classList.toggle("on", img.dataset.f === frame);
    }
  }
}

const stateOf = (h, st) => (h.name && h.name === st.speaking ? "talk" : st.working ? "work" : "");
const STATE_WORDS = { talk: ", speaking", work: ", writing" };

/** The hosts as chips, each with its voice shape. */
export function hostChips(store, pos, ctl) {
  const hosts = store.plan?.hosts || store.show.hosts || [];
  const st = hostState(store, ctl, pos);
  return html`${hosts.map((h, i) => {
    const state = stateOf(h, st);
    return html`
    <button type="button" class="host-chip ${state}" data-action="hosts">
      ${orb(i, state, 30, h)}<span>${h.name || "Host"}</span><span class="sr-only">${STATE_WORDS[state] || ""}</span></button>`;
  })}`;
}

/** The hosts as shapes alone (the desktop studio, beside their names). */
export function hostOrbs(store, pos, ctl, size = 40) {
  const hosts = store.plan?.hosts || store.show.hosts || [];
  const st = hostState(store, ctl, pos);
  return html`<span class="orbs">${hosts.map((h, i) => orb(i, stateOf(h, st), size, h))}</span>`;
}

export function hostChipsKey(store, pos, ctl) {
  const st = hostState(store, ctl, pos);
  return `${store.version}|${st.speaking}|${st.working}`;
}

/** The hosts large, inside the desktop player (.pl-hosts): each on a spot with their name
 *  under it. The one speaking is lit (.on) and the others dim a little (.off); with nobody
 *  speaking, nobody is dimmed. Sizes come from faces.css (170 px wide screens, 120 below). */
export function stageHosts(store, pos, ctl) {
  const hosts = store.plan?.hosts || store.show.hosts || [];
  const st = hostState(store, ctl, pos);
  return html`${hosts.map((h, i) => {
    const state = stateOf(h, st);
    const spot = st.speaking ? (state === "talk" ? "on" : "off") : "";
    return html`<div class="spot ${spot}">${orb(i, state, 170, h)}<span class="spot-name">${h.name || "Host"}</span></div>`;
  })}`;
}

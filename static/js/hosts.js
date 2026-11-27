// The hosts on screen: what they are doing (speaking, working, idle) and how each is drawn.
// Moved out of components.js so the faces work (docs/plans/demo-upgrades.md, W1) owns one file.
// Rules from Dusk: idle is completely still; only speaking and working move.
import { html } from "./html.js";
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

/** A host as a voice shape. It has three states and only two of them move: "talk" (the
 *  shape follows their voice, --lv), "work" (a ring of dots turns around a still shape), and
 *  idle (""), which is completely still. `host` is the host record when the caller has one
 *  (W1 uses host.face to draw a face in the circle instead). */
export function orb(i, state = "", size = 28, host = null) {
  const c = session.hostColor(i);
  return html`<span class="orb ${state}" style="--a:${c.label};--b:${c.avatar};--size:${size}px" aria-hidden="true">${
    state === "work" ? ring({ cls: "orb-ring", lit: (k) => k < 16, r: 46, dot: 3.2 }) : ""}</span>`;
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

/** The hosts large, inside the desktop player (.pl-hosts). Empty until W1 lands: the
 *  studio renders whatever this returns, keyed by hostChipsKey. */
export function stageHosts(store, pos, ctl) {
  return "";
}

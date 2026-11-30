// Keyboard: a view registers the keys it answers (keys.scope), "?" shows what's in force.
//
// A scope maps keys to the names of [data-action] buttons inside the view's root: pressing the
// key clicks that button, so the view's own handlers (ui.bindActions) do the work and the two
// can never disagree. Two values are special: "help" opens the ? sheet, and "interrupt" is
// hold-to-talk: keydown opens the interrupt sheet (as the button does) and presses its
// "Hold to talk" button; keyup lets go, which sends what you said. Global keys (initKeys) jump
// between the main screens, open the palette and the ? sheet.
//
// Nothing fires while you type (input, textarea, select, contenteditable), while a modifier
// other than Shift is held (except Ctrl/Cmd+K), or while a sheet or the palette is open (except
// Esc, which the sheet handles itself, and ?, which stacks the help on top or closes it).
import { html, setHtml } from "./html.js";
import { navigate } from "./router.js";
import { openSheet } from "./ui.js";
import { paletteOpen, togglePalette } from "./palette.js";
import { resetShowcase, showcaseOn, toggleGlass, togglePresenter, toggleQr, toggleShowcase } from "./presenter.js";

// ---- what the keys are called -----------------------------------------------------------------

const KEY_NAMES = { " ": "Space", Escape: "Esc", ArrowLeft: "←", ArrowRight: "→", ArrowUp: "↑", ArrowDown: "↓", Enter: "↵" };
const ACTION_NAMES = {
  "toggle-play": "Play / pause", callin: "Call in", interrupt: "Hold to talk to the hosts", "add-context": "Add context",
  help: "These shortcuts", more: "More", share: "Share", react: "React", restyle: "Restyle", hosts: "The hosts",
  "jump-live": "Jump to live", back15: "Back 15 s", fwd15: "Forward 15 s",
};
const SCOPE_NAMES = { studio: "On the stage", explore: "In Explore", live: "On the stage", cohost: "On the call" };

const keyName = (k) => KEY_NAMES[k] || (k.length === 1 ? k.toUpperCase() : k);
const actionName = (a) => ACTION_NAMES[a] || a.replace(/-/g, " ").replace(/^\w/, (c) => c.toUpperCase());
const scopeName = (s) => SCOPE_NAMES[s] || s.replace(/^\w/, (c) => c.toUpperCase());
const isMac = /Mac|iPhone|iPad/.test(navigator.platform || "");

// ---- the global bindings ----------------------------------------------------------------------
// token: e.key, lower-case for a plain letter, upper-case for Shift+letter (see tokenOf).

const GLOBAL = [
  { keys: ["l"], label: "Library", run: () => navigate("/library") },
  { keys: ["n"], label: "New pod", run: () => navigate("/new") },
  { keys: ["e"], label: "Explore", run: () => navigate("/explore") },
  { keys: ["h"], label: "Home", run: () => navigate("/") },
  { keys: [isMac ? "⌘" : "Ctrl", "K"], label: "Jump anywhere", run: () => togglePalette(), chord: "palette" },
  { keys: ["Shift", "P"], label: "Presenter mode", token: "P", run: () => togglePresenter() },
  { keys: ["Shift", "G"], label: "Glass box: the segment loop, live (your pod)", token: "G", run: () => toggleGlass() },
  { keys: ["Shift", "Q"], label: "Join QR over the stage (your pod)", token: "Q", run: () => toggleQr() },
  { keys: ["Shift", "S"], label: "Showcase mode: Home is the tour", token: "S", run: () => { toggleShowcase(); if (location.pathname !== "/") navigate("/"); else navigate("/", { replace: true }); } },
  { keys: ["Shift", "R"], label: "Restart the tour (Showcase mode)", token: "R", run: () => { if (!showcaseOn()) return; resetShowcase(); if (location.pathname !== "/") navigate("/"); } },
  { keys: ["?"], label: "These shortcuts", token: "?", run: () => keys.help() },
  { keys: ["Esc"], label: "Close the sheet", token: null, run: null },
];

// ---- scopes -------------------------------------------------------------------------------------

const scopes = [];          // { name, map, root }, the last connected one is in force
let hold = null;            // a key held for the interrupt: { token, talk }
let helpSheet = null;

function current() {
  for (let i = scopes.length - 1; i >= 0; i--) {
    if (!scopes[i].root || scopes[i].root.isConnected) return scopes[i];
  }
  return null;
}

export const keys = {
  /** Register a view's bindings. `map` is { key: actionName }; the action is run by clicking the
   *  matching [data-action] in `root` (so the view's existing handlers do the work).
   *  Returns a function that removes the scope. */
  scope(name, map, root) {
    const s = { name, map: { ...map }, root };
    scopes.push(s);
    return () => {
      const i = scopes.indexOf(s);
      if (i >= 0) scopes.splice(i, 1);
      if (hold && hold.scope === s) hold = null;
    };
  },
  /** The ? sheet: the global keys and the current scope's, side by side. Pressing ? again closes it. */
  help() {
    if (helpSheet) return helpSheet.close();
    const s = current();
    const col = (title, rows) => html`
      <section class="key-col" aria-labelledby="${title.replace(/\W/g, "")}-h">
        <h3 id="${title.replace(/\W/g, "")}-h" class="key-col-h">${title}</h3>
        <dl class="key-list">${rows.map(([ks, label]) => html`
          <div class="key-row"><dt>${ks.map((k) => html`<kbd>${k}</kbd>`)}</dt><dd>${label}</dd></div>`)}</dl>
      </section>`;
    const globals = GLOBAL.map((g) => [g.keys.map(keyName), g.label]);
    const scoped = s ? Object.entries(s.map).map(([k, a]) => [[keyName(k)], actionName(a)]) : [];
    const div = document.createElement("div");
    div.className = "key-sheet";
    div.tabIndex = -1;
    div.setAttribute("autofocus", "");     // openSheet moves focus here: the sheet has no field of its own
    setHtml(div, html`
      ${col("Everywhere", globals)}
      ${s ? col(scopeName(s.name), scoped) : html`<section class="key-col"><h3 class="key-col-h">This screen</h3>
        <p class="muted small">No extra keys here. On the stage: Space plays, C calls in, hold M to talk to the hosts.</p></section>`}
      <p class="key-note muted small">Keys stay quiet while you type or a sheet is open.</p>`);
    helpSheet = openSheet({ title: "Keyboard", body: div, className: "keys", wide: true, onClose: () => { helpSheet = null; } });
  },
};

// ---- firing ---------------------------------------------------------------------------------------

/** Click the view's [data-action] button for `action`. A screen can answer an action without
 *  showing a button for it (the studio's "callin" focuses the call-in bar): then a throwaway
 *  button inside the root carries the click to the view's delegated handler. */
function fire(root, action) {
  const scope = root || document;
  const btn = scope.querySelector(`[data-action="${action}"]:not([disabled])`);
  if (btn) {
    btn.click();
    return true;
  }
  if (!root) return false;
  const ghost = document.createElement("button");
  ghost.type = "button";
  ghost.hidden = true;
  ghost.dataset.action = action;
  root.append(ghost);
  ghost.click();
  ghost.remove();
  return true;
}

const pointer = (type) => (typeof PointerEvent === "function"
  ? new PointerEvent(type, { bubbles: true, cancelable: true, pointerId: 1, pointerType: "mouse", isPrimary: true })
  : new Event(type, { bubbles: true, cancelable: true }));

/** Hold-to-talk: open the interrupt sheet and press its talk button; keyup (onKeyUp) lets go. */
function beginHold(scope, token) {
  if (!fire(scope.root, "interrupt")) return;
  hold = { token, talk: null, scope, since: performance.now() };
  // The sheet mounts on the next frame; its "Hold to talk" button records while it's pressed.
  requestAnimationFrame(() => {
    if (!hold || hold.token !== token) return;
    const talk = document.querySelector(".sheet-overlay:not(.closing) .interrupt [data-talk]:not([disabled])");
    if (!talk) return;             // no microphone here: the sheet stays open to type into
    hold.talk = talk;
    talk.dispatchEvent(pointer("pointerdown"));
  });
}

function endHold() {
  const h = hold;
  hold = null;
  if (!h?.talk?.isConnected) return;
  h.talk.dispatchEvent(pointer("pointerup"));
}

// ---- guards -----------------------------------------------------------------------------------------

function typing(e) {
  const t = e.target;
  if (!(t instanceof Element)) return false;
  return !!t.closest("input, textarea, select, [contenteditable]:not([contenteditable='false'])") || t.isContentEditable;
}

/** Space or Enter on a focused button is that button's own click: leave it alone. */
function pressing(e) {
  if (e.key !== " " && e.key !== "Enter") return false;
  const t = e.target;
  return t instanceof Element && !!t.closest("button, a, summary, [role='button'], [role='slider'], [tabindex]");
}

const sheetOpen = () => !!document.querySelector(".sheet-overlay:not(.closing)");

/** e.key, with a plain letter lower-cased and Shift+letter upper-cased (Caps Lock can't flip it). */
function tokenOf(e) {
  const k = e.key;
  if (k.length !== 1) return k;
  if (/[a-z]/i.test(k)) return e.shiftKey ? k.toUpperCase() : k.toLowerCase();
  return k;
}

function onKeyDown(e) {
  if (e.defaultPrevented || typing(e) || pressing(e)) return;
  const token = tokenOf(e);
  // Ctrl/Cmd+K is the one chord: the palette. Any other modifier means the key isn't ours.
  if ((e.ctrlKey || e.metaKey) && !e.altKey && token === "k") {
    if (sheetOpen()) return;
    e.preventDefault();
    togglePalette();
    return;
  }
  if (e.ctrlKey || e.metaKey || e.altKey || paletteOpen()) return;
  if (sheetOpen()) {
    if (token === "?") {
      e.preventDefault();
      keys.help();
    }
    return;                           // Esc is the sheet's own
  }
  const s = current();
  const action = s?.map[token];
  if (action) {
    e.preventDefault();
    if (action === "help") keys.help();
    else if (action === "interrupt") {
      if (e.repeat || hold) return;
      beginHold(s, token);
    } else if (!e.repeat) fire(s.root, action);
    return;
  }
  if (e.repeat) return;
  const g = GLOBAL.find((x) => x.run && !x.chord && (x.token ?? x.keys[0]) === token);
  if (g) {
    e.preventDefault();
    g.run();
  }
}

function onKeyUp(e) {
  if (!hold) return;
  if (tokenOf(e).toLowerCase() !== hold.token.toLowerCase()) return;
  endHold();
}

/** Called once at start-up (main.js). */
export function initKeys() {
  document.addEventListener("keydown", onKeyDown);
  document.addEventListener("keyup", onKeyUp);
  // Letting go off the page (alt-tab mid-hold) still sends what was said.
  addEventListener("blur", () => { if (hold) endHold(); });
}

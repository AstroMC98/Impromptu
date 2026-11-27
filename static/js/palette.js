// Ctrl/Cmd+K palette: jump anywhere, or start something from a line.
//
// One overlay, mounted once (mountPalette) and reused. Typing filters the routes and offers
// actions built from the line: "Start a pod: <text>" goes to /new?topic=, "Co-host about: <text>"
// to /cohost?topic=, and "Make it like last time" to /new?setup=last when a last setup exists
// (create.js keeps it in gp_create). Arrow keys move, Enter runs, Esc closes. The match is
// fuzzy-ish: every typed word has to appear, in order, in the item's name or its keywords.
import { html, setHtml } from "./html.js";
import { icon } from "./icons.js";
import { navigate } from "./router.js";
import { store } from "./util.js";

const ROUTES = [
  { label: "Home", hint: "/", icon: "home", keys: "start front" },
  { label: "New pod", hint: "/new", icon: "plus", keys: "create make start a pod episode" },
  { label: "Co-host", hint: "/cohost", icon: "mic", keys: "live call talk with an ai cohost" },
  { label: "Explore", hint: "/explore", icon: "compass", keys: "discover browse public pods" },
  { label: "Library", hint: "/library", icon: "grid", keys: "my pods albums shows" },
  { label: "Personas", hint: "/personas", icon: "user", keys: "hosts voices cast" },
  { label: "Styles", hint: "/styles", icon: "restyle", keys: "vibes own style" },
  { label: "Memory", hint: "/memory", icon: "heart", keys: "what the hosts remember" },
  { label: "Briefings", hint: "/briefings", icon: "sparkle", keys: "watchlist private pod for you" },
  { label: "You", hint: "/you", icon: "user", keys: "account credits settings presenter sign out" },
];

let overlay = null, input = null, list = null;
let items = [];
let active = 0;
let previous = null;

export const paletteOpen = () => !!overlay && !overlay.hidden;

export function mountPalette() {
  if (overlay) return;
  overlay = document.createElement("div");
  overlay.className = "palette-overlay";
  overlay.hidden = true;
  setHtml(overlay, html`
    <div class="palette" role="dialog" aria-modal="true" aria-label="Jump anywhere">
      <div class="palette-field">
        <span class="palette-ic" aria-hidden="true">${icon("search", 20)}</span>
        <input class="palette-input" type="text" role="combobox" aria-expanded="true" aria-autocomplete="list"
          aria-controls="palette-list" aria-haspopup="listbox" placeholder="Where to, or what about?"
          autocomplete="off" autocapitalize="off" spellcheck="false" aria-keyshortcuts="Control+K Meta+K">
      </div>
      <ul id="palette-list" class="palette-list" role="listbox" aria-label="Places and actions"></ul>
      <p class="palette-foot" aria-hidden="true"><kbd>↑</kbd><kbd>↓</kbd> move <kbd>↵</kbd> go <kbd>Esc</kbd> close</p>
    </div>`);
  input = overlay.querySelector("input");
  list = overlay.querySelector(".palette-list");
  input.addEventListener("input", () => render(0));
  input.addEventListener("keydown", onKey);
  overlay.addEventListener("keydown", (e) => { if (e.key === "Tab") e.preventDefault(); });   // one field; stay in it
  overlay.addEventListener("pointerdown", (e) => { if (e.target === overlay) closePalette(); });
  list.addEventListener("click", (e) => {
    const li = e.target.closest("[data-i]");
    if (li) run(Number(li.dataset.i));
  });
  list.addEventListener("pointermove", (e) => {
    const li = e.target.closest("[data-i]");
    if (li && Number(li.dataset.i) !== active) mark(Number(li.dataset.i));
  });
  document.body.append(overlay);
}

export function openPalette() {
  if (!overlay) mountPalette();
  if (paletteOpen()) return input.focus();
  previous = document.activeElement;
  // Over an on-air screen the palette joins the stage world: dark glass lit by the gel.
  overlay.classList.toggle("stage", document.documentElement.dataset.world === "stage");
  input.value = "";
  overlay.hidden = false;
  render(0);
  input.focus();                 // now, so the first letters typed land in it
  requestAnimationFrame(() => {
    overlay.classList.add("open");
    input.focus();
  });
}

export function closePalette() {
  if (!paletteOpen()) return;
  overlay.classList.remove("open");
  overlay.hidden = true;
  previous?.focus?.();
  previous = null;
}

export function togglePalette() {
  if (paletteOpen()) closePalette();
  else openPalette();
}

// ---- matching -------------------------------------------------------------------------------------

/** Every typed word appears, in order, in the text (its label, then its keywords). */
function matches(text, words) {
  const hay = text.toLowerCase();
  let from = 0;
  for (const w of words) {
    const i = hay.indexOf(w, from);
    if (i < 0) return false;
    from = i + w.length;
  }
  return true;
}

/** The label with the typed words lit, in order. */
function lit(label, words) {
  if (!words.length) return html`${label}`;
  const parts = [];
  let from = 0;
  const low = label.toLowerCase();
  for (const w of words) {
    const i = low.indexOf(w, from);
    if (i < 0) break;
    parts.push(html`${label.slice(from, i)}<mark>${label.slice(i, i + w.length)}</mark>`);
    from = i + w.length;
  }
  parts.push(html`${label.slice(from)}`);
  return html`${parts}`;
}

function build(q) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const out = ROUTES.filter((r) => matches(`${r.label} ${r.keys}`, words) || matches(r.hint, words))
    .map((r) => ({ ...r, go: () => navigate(r.hint) }));
  const last = store.get("gp_create", {});
  if (last && last.minutes && matches("make it like last time new pod", words)) {
    out.push({ label: "Make it like last time", hint: "A new pod, set up as your last one", icon: "ret", go: () => navigate("/new?setup=last") });
  }
  if (q.trim()) {
    const text = q.trim();
    const enc = encodeURIComponent(text);
    out.push({ label: `Start a pod: ${text}`, lit: false, hint: "Two hosts, live in a minute", icon: "play", go: () => navigate(`/new?topic=${enc}`) });
    out.push({ label: `Co-host about: ${text}`, lit: false, hint: "You and an AI co-host, live", icon: "mic", go: () => navigate(`/cohost?topic=${enc}`) });
  }
  return { items: out, words };
}

// ---- rendering ------------------------------------------------------------------------------------

function render(keep) {
  const { items: built, words } = build(input.value);
  items = built;
  active = Math.min(Math.max(0, keep), Math.max(0, items.length - 1));
  setHtml(list, items.length ? html`${items.map((it, i) => html`
    <li id="palette-opt-${i}" class="palette-item ${i === active ? "active" : ""}" role="option" aria-selected="${i === active}" data-i="${i}">
      <span class="palette-item-ic" aria-hidden="true">${icon(it.icon, 18)}</span>
      <span class="palette-item-text"><span class="palette-item-label">${it.lit === false ? it.label : lit(it.label, words)}</span>
        <span class="palette-item-hint">${it.hint}</span></span>
    </li>`)}` : html`<li class="palette-empty" role="option" aria-selected="false" aria-disabled="true">Nothing by that name.</li>`);
  input.setAttribute("aria-activedescendant", items.length ? `palette-opt-${active}` : "");
}

function mark(i) {
  if (!items.length) return;
  active = (i + items.length) % items.length;
  list.querySelectorAll(".palette-item").forEach((li, j) => {
    li.classList.toggle("active", j === active);
    li.setAttribute("aria-selected", String(j === active));
  });
  input.setAttribute("aria-activedescendant", `palette-opt-${active}`);
  list.children[active]?.scrollIntoView?.({ block: "nearest" });
}

function run(i) {
  const it = items[i];
  if (!it) return;
  closePalette();
  it.go();
}

function onKey(e) {
  if (e.key === "ArrowDown") mark(active + 1);
  else if (e.key === "ArrowUp") mark(active - 1);
  else if (e.key === "Enter") run(active);
  else if (e.key === "Escape") closePalette();
  else if (e.key === "Home" && items.length) mark(0);
  else if (e.key === "End" && items.length) mark(items.length - 1);
  else return;
  e.preventDefault();
  e.stopPropagation();
}

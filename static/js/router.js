// History-API routing. Views are async functions (root, route) -> { unmount }.
// pushState (not page loads) keeps the AudioContext unlocked by "Go live" alive
// on the way from /new to /show/{id}.
//
// Every route change is a view transition (motion.css): into an on-air screen the stage
// floods out from where you tapped ("house lights down"), back out it shrinks away, and
// other pages slide forward or back. Tabs slide by their order in the nav. The header and
// the nav hold still while the page moves, and the page's stage card carries over from one
// page to the next (or grows out of what you tapped: an album card, a persona's sheet).
// The swap waits at most 250 ms for the new view, so a slow fetch lands on that view's own
// loader instead of freezing the old page. Back and forward put you where you were.
import { setWorld } from "./theme.js";
import { reduced } from "./motion.js";

let routes = [];
let current = null;
let token = 0;
let lastUrl = null;      // path + query of the page on screen
let popping = false;

const STAGE = [/^\/show\/[\w-]+$/, /^\/cohost\/[\w-]+$/];
const isStage = (path) => STAGE.some((re) => re.test(path || ""));
// The tabs in their nav order (library.js NAV); /discover is Explore's old address.
const TABS = ["/", "/explore", "/library", "/you"];
const tabOf = (path) => TABS.indexOf(path === "/discover" ? "/explore" : path);

// ---- where you were: one key per history entry, its scroll position kept as you scroll ----
const scrolls = new Map();
let keys = 0;
const newKey = () => `${Date.now().toString(36)}.${++keys}`;
const keyOf = () => history.state?.k || "";

/** vt: force a transition kind (e.g. "to-stage" when a draft goes live on its own path).
 *  morph: an element on this page to grow into the next page's stage. */
export function navigate(path, { replace = false, vt = null, morph = null } = {}) {
  const state = { k: newKey() };
  if (replace) history.replaceState(state, "", path);
  else history.pushState(state, "", path);
  dispatch(vt, morph);
}

export function start(table) {
  routes = table;
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  if (!keyOf()) history.replaceState({ ...(history.state || {}), k: newKey() }, "");
  addEventListener("popstate", () => { popping = true; dispatch(); });
  addEventListener("scroll", () => { if (keyOf()) scrolls.set(keyOf(), scrollY); }, { passive: true });
  // Remember where people tap, so the stage can flood out from that point.
  addEventListener("pointerdown", (e) => {
    const s = document.documentElement.style;
    s.setProperty("--vt-x", `${e.clientX}px`);
    s.setProperty("--vt-y", `${e.clientY}px`);
  }, { capture: true, passive: true });
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a[data-link]");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || a.target) return;
    e.preventDefault();
    navigate(a.getAttribute("href"), { morph: morphSource(a) });
  });
  dispatch();
}

/** What a link grows out of: data-morph on the link (or around it) means the link itself;
 *  data-morph="<selector>" points at something else on the page (a sheet's stage). */
function morphSource(a) {
  const host = a.closest("[data-morph]");
  if (!host) return null;
  const sel = host.dataset.morph;
  return sel ? document.querySelector(sel) : host;
}

function kindOf(from, to, back) {
  if (isStage(to) && !isStage(from)) return "to-stage";
  if (isStage(from) && !isStage(to)) return "to-house";
  const [a, b] = [tabOf(from), tabOf(to)];
  if (a >= 0 && b >= 0) return b > a ? "forward" : "back";   // tabs: by where they sit
  return back ? "back" : "forward";
}

/** Put the page back at y, waiting a little for content that loads after the view mounts.
 *  Gives up as soon as you scroll yourself, or after two seconds. */
function restoreScroll(y, mine) {
  scrollTo(0, y);
  if (!y || Math.abs(scrollY - y) < 2) return;
  const t0 = performance.now();
  let stop = false;
  const quit = () => { stop = true; };
  const opts = { once: true, passive: true, capture: true };
  for (const ev of ["wheel", "touchstart", "keydown", "pointerdown"]) addEventListener(ev, quit, opts);
  const tick = () => {
    if (stop || mine !== token || performance.now() - t0 > 2000) return;
    scrollTo(0, y);
    if (Math.abs(scrollY - y) >= 2) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

async function dispatch(forced = null, morph = null) {
  const mine = ++token;
  const url = new URL(location.href);
  const root = document.getElementById("app");
  const back = popping;
  popping = false;
  const match = routes.find(([pattern]) => pattern.test(url.pathname));
  if (!match) return navigate("/", { replace: true });
  const [pattern, view] = match;
  const params = url.pathname.match(pattern).slice(1);
  const at = url.pathname + url.search;
  const y = back ? scrolls.get(keyOf()) || 0 : 0;

  let pending = null;
  let lent = null;       // the element lent the stage's name for the old capture (a morph)
  const swap = async () => {
    // The old page is captured by now. Take the name back: a source outside the page (a sheet
    // on <body>) is still there for the new capture, and two "stage"s would cancel the transition.
    if (lent) lent.style.viewTransitionName = "";
    try { current?.unmount?.(); } catch (err) { console.error(err); }
    current = null;
    // A sheet that just closed leaves #app easing back from its pushed-back scale; finish that
    // now, or the new page is captured mid-ease (and the fixed nav, inside a transformed #app,
    // lands at the bottom of the page instead of the screen).
    for (const a of root.getAnimations()) a.finish();
    root.replaceChildren();
    window.scrollTo(0, 0);
    setWorld(isStage(url.pathname) ? "stage" : "house");
    pending = view(root, { params, query: url.searchParams, url });
    await Promise.race([pending, new Promise((r) => setTimeout(r, 250))]);
    restoreScroll(y, mine);
  };

  const from = lastUrl;
  lastUrl = at;
  const html = document.documentElement;
  if (from !== null && (from !== at || forced) && document.startViewTransition && !reduced()) {
    const kind = forced || kindOf(from.split("?")[0], url.pathname, back);
    html.dataset.vt = kind;
    // A morph: what you tapped becomes the "stage" for this capture, and the old page's own
    // stage steps aside (two elements can't share a name). The new page's stage takes it over.
    if (morph?.isConnected && !kind.startsWith("to-")) {
      for (const s of document.querySelectorAll("main .intro-stage")) if (s !== morph) s.style.viewTransitionName = "none";
      morph.style.viewTransitionName = "stage";
      lent = morph;
      html.dataset.morph = "";
    }
    const vt = document.startViewTransition(swap);
    vt.finished.finally(() => {
      if (mine !== token) return;
      delete html.dataset.vt;
      delete html.dataset.morph;
    });
    await vt.updateCallbackDone.catch(() => {});
  } else {
    await swap();
  }
  const mounted = await pending;
  if (mine !== token) mounted?.unmount?.();  // navigated away while loading
  else current = mounted;
}

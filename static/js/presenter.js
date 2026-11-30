// Presenter mode: hide the chrome that isn't the product, bigger type. The house keeps the
// light or dark you chose on /you (it used to force light; Marc presents in the dark house too).
// The flag lives in localStorage (gp_presenter) so it survives a reload; ?presenter=1|0 in the
// URL sets it and is then stripped (?showcase=1|0 does the same for Showcase mode). chrome.css
// does the look: body.presenter hides the credits chip, the dev note and the incoming-dot badge,
// and steps --text-step up.
import { applyHouse, setWorld } from "./theme.js";
import { store, toast } from "./util.js";

const KEY = "gp_presenter";
const GLASS = "gp_glass";     // the glass box: the segment loop shown live on the stage (the producer)
const QR = "gp_qr";           // a join QR over the stage
const SHOWCASE = "gp_showcase"; // Showcase mode: Home is a tour of the studio (views/showcase.js)

export function presenterOn() {
  return store.get(KEY, false) === true;
}

export function setPresenter(on) {
  on = !!on;
  store.set(KEY, on);
  apply(on);
  dispatchEvent(new CustomEvent("presenter", { detail: { on } }));
}

/** Flip it and say so (the Shift+P key). Returns the new state. */
export function togglePresenter() {
  const on = !presenterOn();
  setPresenter(on);
  toast(on ? "Presenter mode on. Shift P turns it off." : "Presenter mode off.");
  return on;
}

export function glassOn() { return store.get(GLASS, false) === true; }
export function qrOn() { return store.get(QR, false) === true; }

/** Shift G: the segment loop, live, over the stage. Only the pod's creator gets the numbers. */
export function toggleGlass() {
  const on = !glassOn();
  store.set(GLASS, on);
  dispatchEvent(new CustomEvent("glass", { detail: { on } }));
  toast(on ? "Glass box on: the segment loop, live. Shift G hides it." : "Glass box off.");
  return on;
}

/** Shift Q: a QR of this pod's page over the stage, for the room to scan. */
export function toggleQr() {
  const on = !qrOn();
  store.set(QR, on);
  dispatchEvent(new CustomEvent("qr", { detail: { on } }));
  if (!on) toast("QR hidden.");
  return on;
}

export function showcaseOn() { return store.get(SHOWCASE, false) === true; }

/** Showcase mode: Home becomes the tour (one big card at a time, the real controls on each),
 *  for a table demo. The switch on /you and Shift S set it; the sample pod keeps itself on air
 *  while it's on (views/show.js). */
export function setShowcase(on) {
  on = !!on;
  store.set(SHOWCASE, on);
  document.body.classList.toggle("showcase-on", on);
  dispatchEvent(new CustomEvent("showcase", { detail: { on } }));
}

export function toggleShowcase() {
  const on = !showcaseOn();
  setShowcase(on);
  toast(on ? "Showcase mode on: Home is the tour. Shift S turns it off, Shift R restarts the tour." : "Showcase mode off.");
  return on;
}

/** Shift R: the tour back to its first card (the Home view listens). */
export function resetShowcase() {
  dispatchEvent(new CustomEvent("showcase-reset"));
}

function apply(on) {
  const root = document.documentElement;
  document.body.classList.toggle("presenter", on);
  applyHouse();                              // the chosen light or dark, or the device's, either way
  // The browser chrome follows the page's background; theme.js repaints it on a world change.
  setWorld(root.dataset.world || "house");
}

/** Called once at start-up (main.js), before the router reads the URL. */
export function initPresenter() {
  const url = new URL(location.href);
  const q = url.searchParams.get("presenter");
  if (q !== null) {
    store.set(KEY, q === "1" || q === "true" || q === "on");
    url.searchParams.delete("presenter");
    history.replaceState(history.state, "", url.pathname + url.search + url.hash);
  }
  const sc = url.searchParams.get("showcase");    // ?showcase=1|0: a bookmark that sets the mode
  if (sc !== null) {
    store.set(SHOWCASE, sc === "1" || sc === "true" || sc === "on");
    url.searchParams.delete("showcase");
    history.replaceState(history.state, "", url.pathname + url.search + url.hash);
  }
  apply(presenterOn());
  document.body.classList.toggle("showcase-on", showcaseOn());
}

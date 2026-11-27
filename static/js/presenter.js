// Presenter mode: hide the chrome that isn't the product, bigger type, house locked to light.
// The flag lives in localStorage (gp_presenter) so it survives a reload; ?presenter=1|0 in the
// URL sets it and is then stripped. chrome.css does the look: body.presenter hides the credits
// chip, the dev note and the incoming-dot badge, steps --text-step up, and the house is forced
// light the way the design system allows (data-house="light" on <html>, tokens.css).
import { setWorld } from "./theme.js";
import { store, toast } from "./util.js";

const KEY = "gp_presenter";
let before = null;     // data-house as it was before presenter forced it, so leaving restores it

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

function apply(on) {
  const root = document.documentElement;
  document.body.classList.toggle("presenter", on);
  if (on) {
    if (root.dataset.house !== "light") {
      before = root.dataset.house ?? "";
      root.dataset.house = "light";
    }
  } else if (before !== null || root.dataset.house === "light") {
    if (before) root.dataset.house = before;
    else delete root.dataset.house;          // back to the device's light or dark setting
    before = null;
  }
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
  apply(presenterOn());
}

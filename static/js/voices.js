// The voice picker, shared by the persona editor and the cast sheet (New pod, Co-host live,
// Voice memo): voices as tiles you tap to pick and hear, on up to three shelves.
//   House   the house personas' designed voices (app/voices.py, kind "house")
//   Yours   voices you designed, and your own voice (kind "designed" / "own")
//   Studio  the 30 stock voices, as before
// House and Yours only show with CUSTOM_VOICES on; without it the picker is the Studio
// tiles alone. Plan: docs/plans/custom-voices.md, milestone 2.
import { api } from "./api.js";
import { html, setHtml } from "./html.js";
import { session } from "./session.js";

let loaded = 0;

/** Fetch the custom voices you may use into session.customVoices (once a minute at most). */
export async function loadVoices({ force = false } = {}) {
  const o = session.options || {};
  if (!(o.custom_voices || o.house_voices || o.voice_cloning) || !session.signedIn) {
    session.customVoices = { mine: [], house: [], allowance: null };
    return session.customVoices;
  }
  if (!force && Date.now() - loaded < 60_000) return session.customVoices;
  try {
    const r = await api.voices();
    session.customVoices = { mine: r.mine || [], house: r.house || [], allowance: r.allowance || null };
    loaded = Date.now();
  } catch {
    session.customVoices = { mine: [], house: [], allowance: null };
  }
  return session.customVoices;
}

const SHELF_LABEL = { house: "House", yours: "Yours", studio: "Studio" };

/** mountVoiceShelf(el, opts): the picker, drawn into `el`.
 *    value     the voice picked now ("auto", a stock name or a voice_... id)
 *    gender    "" | "female" | "male": only voices of this gender are offered
 *    where     "pod" (default) | "cohost": on a call your own voice isn't offered, and a
 *              custom voice says which studio voice stands in for it (the live model only
 *              speaks stock voices)
 *    playing   () => the voice whose sample is playing, if any (to show it on its tile)
 *    onPick(voice)
 *  Returns { set({value, gender}), render() }. */
export function mountVoiceShelf(el, { value = "auto", gender = "", where = "pod", playing = () => "", onPick } = {}) {
  let cur = { value, gender };
  const custom = Boolean(session.options?.custom_voices);
  const fits = (v) => !cur.gender || v.gender === cur.gender;
  const lists = () => ({
    house: session.customVoices.house.filter(fits),
    yours: session.customVoices.mine.filter((v) => fits(v) && !(where === "cohost" && v.kind === "own")
      && (v.kept !== false || v.id === cur.value)),
  });
  // open on the shelf the picked voice is on; otherwise House if there is one, else Studio
  const shelfOf = (voice) => {
    const l = lists();
    if (l.yours.some((v) => v.id === voice)) return "yours";
    if (l.house.some((v) => v.id === voice)) return "house";
    return "studio";
  };
  let shelf = session.custom(value) ? shelfOf(value) : lists().house.length ? "house" : "studio";

  const stand = (v) => (where === "cohost" && v.fallback ? ` · on calls: ${v.fallback}` : "");
  const tile = (voice, title, sub) => html`
    <button type="button" role="radio" class="vtile ${playing() === voice ? "playing" : ""}" data-voice="${voice}" aria-checked="${cur.value === voice ? "true" : "false"}">
      <strong>${title}<i class="vtile-eq" aria-hidden="true"><b></b><b></b><b></b></i></strong><span>${sub}</span></button>`;
  const auto = () => tile("auto", "Auto", `${cur.gender ? `A ${cur.gender} voice picked` : "Picked"} to fit the style`);

  const render = () => {
    const l = lists();
    // House whenever there are house voices; Yours with designing switched on (CUSTOM_VOICES), or for your own voice
    const shelves = ["house", "yours", "studio"].filter((s) => (s === "house" ? l.house.length : s === "yours" ? custom || l.yours.length : true));
    if (!shelves.includes(shelf)) shelf = shelves[shelves.length - 1];
    const allowance = session.customVoices.allowance;
    let tiles;
    if (shelf === "house") {
      tiles = html`${l.house.map((v) => tile(v.id, v.label, `${v.description ? v.description.split(/[.:]/)[0] : "Designed for Impromptu"}${stand(v)}`))}`;
    } else if (shelf === "yours") {
      tiles = html`${l.yours.map((v) => tile(v.id, v.kind === "own" ? "Your voice" : v.label,
        `${v.kind === "own" ? "Your own · only you can use it" : v.description ? v.description.split(/[.:]/)[0] : "You designed it"}${stand(v)}${v.missing ? " · expired, a studio voice stands in" : ""}`))}`;
    } else {
      tiles = html`${auto()}${session.voices(cur.gender).map((v) => tile(v.name, v.name, `${v.character}${cur.gender ? "" : ` · ${v.gender}`}`))}`;
    }
    setHtml(el, html`
      ${shelves.length > 1 ? html`<div class="seg-tabs voice-shelves" role="tablist" aria-label="Where the voice comes from">
        ${shelves.map((s) => html`<button type="button" role="tab" class="seg-tab" data-shelf="${s}" aria-selected="${s === shelf ? "true" : "false"}">${SHELF_LABEL[s]}</button>`)}</div>` : ""}
      <div class="vtile-grid" role="radiogroup" aria-label="${SHELF_LABEL[shelf]} voices">${tiles}</div>
      ${shelf === "yours" ? html`<p class="faint small voice-shelf-note">${l.yours.length ? "" : "Voices you design show up here. "}${
        allowance ? `${allowance.designed} of ${allowance.limit} designed voices · ` : ""}<a href="/personas" data-link>Describe a new voice</a></p>` : ""}
      ${shelf === "house" && where === "cohost" ? html`<p class="faint small voice-shelf-note">On calls, house hosts use a studio voice.</p>` : ""}`);
  };

  el.addEventListener("click", (e) => {
    const s = e.target.closest("[data-shelf]");
    const v = e.target.closest("[data-voice]");
    if (s) {
      shelf = s.dataset.shelf;
      render();
      el.querySelector(`[data-shelf="${shelf}"]`)?.focus();
    } else if (v) {
      cur.value = v.dataset.voice;
      render();
      onPick?.(cur.value);
      el.querySelector(`[data-voice="${CSS.escape(cur.value)}"]`)?.focus({ preventScroll: true });
    }
  });
  render();
  return {
    set(next) {
      cur = { ...cur, ...next };
      if (next.value !== undefined && session.custom(next.value)) shelf = shelfOf(next.value);
      render();
    },
    render,
  };
}

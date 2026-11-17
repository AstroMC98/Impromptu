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
import { confirmSheet, openSheet } from "./ui.js";
import { toast } from "./util.js";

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

/** The voices you designed, each with Delete: frees one of your allowance. Your own voice is
 *  managed on /you/voice. onChange(deletedId) runs after each deletion. */
export function yourVoicesSheet({ onChange } = {}) {
  const body = document.createElement("div");
  body.className = "stack";
  const draw = () => {
    const mine = session.customVoices.mine.filter((v) => v.kind === "designed" && v.kept !== false);
    const own = session.customVoices.mine.find((v) => v.kind === "own");
    const a = session.customVoices.allowance;
    setHtml(body, html`
      <p class="muted small">${a ? `${a.designed} of ${a.limit} designed voices. ` : ""}Delete one to make room for a new one.
        Personas and setups that use it switch to a studio voice; pods already made keep their audio.</p>
      ${mine.length ? html`<ul class="setup-list voice-list">${mine.map((v) => html`<li>
          <span class="col"><span>${v.label || "A voice"}</span><span class="faint small">${
            v.description ? v.description.split(/[.:]/)[0] : "You designed it"}${v.missing ? " · expired" : ""}</span></span>
          <button type="button" class="btn link danger-text" data-drop-voice="${v.id}">Delete</button></li>`)}</ul>`
        : html`<p class="faint small">You haven't designed any voices yet.</p>`}
      ${own ? html`<p class="faint small">Your own voice is on the <a href="/you/voice" data-link>Your voice</a> page.</p>` : ""}`);
  };
  draw();
  const sheet = openSheet({ title: "Your voices", body });
  body.addEventListener("click", async (e) => {
    if (e.target.closest("a[data-link]")) return sheet.close();
    const drop = e.target.closest("[data-drop-voice]");
    const v = drop && session.customVoices.mine.find((x) => x.id === drop.dataset.dropVoice);
    if (!v || !(await confirmSheet({ title: `Delete ${v.label || "this voice"}?`,
      message: "It's gone for good. Personas and setups that use it switch to a studio voice; pods already made keep their audio.",
      confirm: "Delete", danger: true }))) return;
    try {
      await api.deleteVoice(v.id);
      await loadVoices({ force: true });
      toast(`${v.label || "The voice"} is deleted.`);
      draw();
      onChange?.(v.id);
    } catch (err) {
      toast(err.message);
    }
  });
  return sheet;
}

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
        allowance ? `${allowance.designed} of ${allowance.limit} designed voices · ` : ""}<a href="/personas" data-link>Describe a new voice</a>${
        l.yours.some((v) => v.kind === "designed") ? html` · <button type="button" class="btn link inline" data-manage-voices>Delete a voice</button>` : ""}</p>` : ""}
      ${shelf === "house" && where === "cohost" ? html`<p class="faint small voice-shelf-note">On calls, house hosts use a studio voice.</p>` : ""}`);
  };

  el.addEventListener("click", (e) => {
    const s = e.target.closest("[data-shelf]");
    const v = e.target.closest("[data-voice]");
    if (e.target.closest("[data-manage-voices]")) {
      yourVoicesSheet({
        onChange: (gone) => {
          if (cur.value === gone) {          // the voice picked here is gone: back to Auto
            cur.value = "auto";
            onPick?.("auto");
          }
          render();
        },
      });
    } else if (s) {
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

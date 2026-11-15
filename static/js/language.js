// The language a pod is in: the common ones as chips, one tap each, and "Other" for
// everything else (typed, with the rest of the list as suggestions). It used to be a
// text box under "More options", which nobody found.
//
//   const lang = mountLanguage(el, { value: "English" });
//   lang.value          the language chosen ("" for the auto chip)
//   lang.onChange = fn  called with the new value
import { html, setHtml } from "./html.js";
import { session } from "./session.js";

const COMMON = ["English", "Filipino", "Spanish", "Chinese", "Japanese", "Korean", "French", "Hindi"];
let seq = 0;

const same = (a, b) => a.trim().toLowerCase() === b.trim().toLowerCase();

/** auto: the label of a first chip meaning "work it out for me" (its value is ""); leave out for none. */
export function mountLanguage(el, { value = "English", auto = "" } = {}) {
  const lists = session.options.languages || {};
  const common = lists.common?.length ? lists.common : COMMON;
  const more = lists.more || [];
  const id = `lang-other-${++seq}`;
  const picker = { value: (value || "").trim(), onChange: null };
  if (!picker.value && !auto) picker.value = common[0];
  let typing = false;

  const set = (v, { quiet = false } = {}) => {
    const known = [...common, ...more].find((l) => same(l, v));     // "filipino" -> "Filipino"
    picker.value = known || v.trim();
    if (!quiet && picker.onChange) picker.onChange(picker.value);
  };

  const render = () => {
    const chosen = picker.value;
    const extra = chosen && !common.some((l) => same(l, chosen)) ? chosen : "";   // typed earlier: show it as a chip
    setHtml(el, html`
      <div class="chips lang-chips" role="group" aria-label="Language">
        ${auto ? html`<button type="button" class="chip" data-lang="" aria-pressed="${String(!typing && chosen === "")}">${auto}</button>` : ""}
        ${common.map((l) => html`<button type="button" class="chip" data-lang="${l}" aria-pressed="${String(!typing && same(l, chosen))}">${l}</button>`)}
        ${extra && !typing ? html`<button type="button" class="chip" data-lang="${extra}" aria-pressed="true">${extra}</button>` : ""}
        <button type="button" class="chip dashed" data-lang-other aria-expanded="${String(typing)}" aria-controls="${id}-wrap">Other</button>
      </div>
      <div class="lang-other" id="${id}-wrap" ${typing ? "" : "hidden"}>
        <label class="sr-only" for="${id}">Another language</label>
        <input id="${id}" class="field" maxlength="60" list="${id}-list" autocomplete="off"
          placeholder="Type any language: Cebuano, German, Thai" value="${typing ? extra : ""}">
        <datalist id="${id}-list">${more.map((l) => html`<option value="${l}"></option>`)}</datalist>
      </div>`);
  };

  el.addEventListener("click", (e) => {
    const chip = e.target.closest("[data-lang]");
    if (chip) {
      typing = false;
      set(chip.dataset.lang);
      render();
      return;
    }
    if (e.target.closest("[data-lang-other]")) {
      typing = !typing;
      render();
      if (typing) el.querySelector(`#${id}`).focus();
    }
  });
  // What is typed counts at once, so it is never lost if the form is sent straight away.
  el.addEventListener("input", (e) => {
    if (e.target.id === id && e.target.value.trim()) set(e.target.value);
  });
  const done = (e) => {
    if (e.target.id !== id || !typing) return;
    if (e.type === "keydown" && e.key !== "Enter") return;
    if (e.type === "keydown") e.preventDefault();          // Enter here isn't "send the form"
    typing = false;
    render();
    if (e.type === "keydown") el.querySelector("[data-lang][aria-pressed='true']")?.focus();
  };
  // Only Enter closes the box. Closing it when focus leaves would redraw the chips under the
  // pointer, and the tap that took the focus away would land on nothing.
  el.addEventListener("keydown", done);

  /** Set it from outside (a saved setup): no onChange, the chips redraw. */
  picker.set = (v) => {
    typing = false;
    set(v || (auto ? "" : common[0]), { quiet: true });
    render();
  };
  render();
  return picker;
}

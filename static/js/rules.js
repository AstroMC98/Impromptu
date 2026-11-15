// Hard rules: lines the hosts must never cross, whatever the style, a persona or anyone
// on air asks for. A short list you add to and remove from, shared by the New pod and
// co-host setup pages. The server puts them last in every prompt (prompts.hard_rules).
//
// Rulebooks: a signed-in user keeps named sets of rules (/rulebooks, /api/rulebooks). The
// editor can bring one in, and can keep the rules on screen as a new one.
import { api } from "./api.js";
import { html, setHtml } from "./html.js";
import { icon } from "./icons.js";
import { session } from "./session.js";
import { openSheet } from "./ui.js";
import { toast } from "./util.js";

export const MAX_RULES = 8;
const RULE_CHARS = 240;

const clean = (list) => {
  const out = [];
  for (const raw of list || []) {
    const r = String(raw || "").replace(/\s+/g, " ").trim().slice(0, RULE_CHARS);
    if (r && !out.some((o) => o.toLowerCase() === r.toLowerCase())) out.push(r);
  }
  return out.slice(0, MAX_RULES);
};

/** A pasted or typed list as rules: one a line, with any bullet or number in front dropped. */
export const parseRules = (text) => String(text || "").split(/\r?\n/)
  .map((l) => l.replace(/^\s*(?:[-*•–]|\d+[.)])\s*/, "").trim()).filter(Boolean);

/** Rulebooks that come with the app: a place to start, added to yours with a tap. */
export const STARTER_RULEBOOKS = [
  { name: "Family friendly", rules: ["Never swear or use crude language.", "No graphic violence or gore.",
    "Nothing sexual, not even as a joke.", "Keep it kind: no insults aimed at a person or a group."] },
  { name: "Safe for work", rules: ["Never swear.", "Don't name my employer, clients or colleagues.",
    "No politics or religion unless the source is about them.", "No medical, legal or financial advice: say what the source says and stop there."] },
  { name: "News and real people", rules: ["What is alleged is called alleged, never stated as fact.",
    "Nobody is called guilty or innocent before a court has decided.", "Say what each side says before giving an opinion.",
    "No jokes about anyone's looks, family or health."] },
];

/** Ask for a name and keep these rules as a rulebook. onSaved(book) once it exists. */
export function saveRulebookSheet(rules, onSaved, { name = "", id = "" } = {}) {
  const form = document.createElement("form");
  form.className = "stack";
  setHtml(form, html`
    <label class="field-label" for="rb-name">Rulebook name</label>
    <input id="rb-name" class="field" maxlength="40" required placeholder="Family friendly" value="${name}">
    <p class="faint small">${rules.length} rule${rules.length === 1 ? "" : "s"}. Bring it into any pod or co-host call from “From a rulebook”.</p>
    <p class="error" role="alert" data-error></p>
    <button class="btn white big block" type="submit">${id ? "Save" : "Keep rulebook"}</button>`);
  const sheet = openSheet({ title: id ? "Rename rulebook" : "Keep as a rulebook", body: form });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const body = { name: form.querySelector("#rb-name").value.trim(), rules };
    try {
      const book = id ? await api.update("rulebooks", id, body) : await api.create("rulebooks", body);
      sheet.close();
      onSaved?.(book);
    } catch (err) {
      form.querySelector("[data-error]").textContent = err.message;
    }
  });
}

/** Pick one of your rulebooks (or a starter). onPick(book). */
function pickRulebookSheet(onPick) {
  const body = document.createElement("div");
  body.className = "stack rb-pick";
  const row = (b, kind, i) => html`
    <button type="button" class="rb-row" data-book="${kind}:${i}">
      <span class="rb-row-ic" aria-hidden="true">${icon("shield", 18)}</span>
      <span class="rb-row-text"><strong>${b.name}</strong>
        <span>${b.rules.length} rule${b.rules.length === 1 ? "" : "s"}: ${b.rules.join(" · ")}</span></span>
      <span class="rb-row-add" aria-hidden="true">${icon("plus", 16, 2.4)}</span>
    </button>`;
  let mine = null;
  const render = () => setHtml(body, html`
    ${mine === null ? html`<p class="muted small">Looking for your rulebooks…</p>` : mine.length ? html`
      <p class="field-label">Yours</p>${mine.map((b, i) => row(b, "mine", i))}` : html`
      <p class="muted small">You haven't kept a rulebook yet. Add rules to a pod and tap “Keep as a rulebook”, or start from one of these.</p>`}
    <p class="field-label">Starters</p>
    ${STARTER_RULEBOOKS.map((b, i) => row(b, "starter", i))}
    <a class="btn link" href="/rulebooks" data-link data-close>Manage your rulebooks</a>`);
  render();
  const sheet = openSheet({ title: "From a rulebook", body });
  body.addEventListener("click", (e) => {
    const b = e.target.closest("[data-book]");
    if (!b) return;
    const [kind, i] = b.dataset.book.split(":");
    onPick((kind === "mine" ? mine : STARTER_RULEBOOKS)[Number(i)]);
    sheet.close();
  });
  api.list("rulebooks").then((r) => { mine = r.items || []; render(); }).catch(() => { mine = []; render(); });
}

/** mountRules(host, initial, { books }): the editor. Returns { get(), set(rules) } with the
 *  rules as typed, including one still sitting in the box that was never added.
 *  books: offer the user's rulebooks (bring one in, keep these as one). */
export function mountRules(host, initial = [], { books = session.signedIn, onChange } = {}) {
  let rules = clean(initial);
  const id = `rule-new-${Math.random().toString(36).slice(2, 7)}`;

  const render = (focus = false) => {
    const full = rules.length >= MAX_RULES;
    setHtml(host, html`
      <p class="muted small rules-desc">Lines the hosts never cross, whatever anyone says on air.</p>
      ${rules.length ? html`<ol class="rules-list">${rules.map((r, i) => html`
        <li class="rule">
          <span class="rule-n" aria-hidden="true">${i + 1}</span>
          <span class="rule-text">${r}</span>
          <button type="button" class="round-btn rule-del" data-rule-del="${i}" aria-label="Remove rule ${i + 1}: ${r}">${icon("close", 15, 2.4)}</button>
        </li>`)}</ol>` : ""}
      ${full ? html`<p class="faint small">That's the most a show can carry (${MAX_RULES}).</p>` : html`
        <form class="row gap rules-add" data-rule-form>
          <label class="sr-only" for="${id}">${rules.length ? "Another hard rule" : "A hard rule"}</label>
          <input id="${id}" class="field" maxlength="${RULE_CHARS}" autocomplete="off"
            placeholder="${rules.length ? "Add another, or paste a list" : "Never swear. Or: don't name my employer."}">
          <button class="btn quiet" type="submit">Add</button>
        </form>`}
      ${books ? html`<div class="rules-books">
        ${full ? "" : html`<button type="button" class="btn link" data-rule-import>${icon("shield", 15)}From a rulebook</button>`}
        ${rules.length ? html`<button type="button" class="btn link" data-rule-keep>${icon("plus", 15, 2.4)}Keep as a rulebook</button>` : ""}
      </div>` : ""}
      <p class="sr-only" role="status" data-rule-said></p>`);
    if (focus) host.querySelector(`#${id}`)?.focus();
    onChange?.(rules);
  };

  const say = (text) => {
    const el = host.querySelector("[data-rule-said]");
    if (el) el.textContent = text;
  };

  /** Add several at once; says how many went in and how many a show had no room for. */
  const addMany = (list, from = "") => {
    const before = rules.length;
    const all = [];
    for (const r of [...rules, ...list]) {
      const c = String(r || "").replace(/\s+/g, " ").trim().slice(0, RULE_CHARS);
      if (c && !all.some((o) => o.toLowerCase() === c.toLowerCase())) all.push(c);
    }
    rules = all.slice(0, MAX_RULES);
    render(true);
    const added = rules.length - before;
    const left = all.length - rules.length;
    const what = added ? `${added} rule${added === 1 ? "" : "s"} added${from ? ` from ${from}` : ""}.` : "Those rules are already here.";
    const msg = left > 0 ? `${what} ${left} didn't fit: a show carries ${MAX_RULES}.` : what;
    say(msg);
    if (from || left > 0 || list.length > 1) toast(msg);
  };

  host.addEventListener("submit", (e) => {
    if (!e.target.closest("[data-rule-form]")) return;
    e.preventDefault();
    const before = rules.length;
    rules = clean([...rules, host.querySelector(`#${id}`)?.value]);
    render(true);
    if (rules.length > before) say(`Rule ${rules.length} added.`);
  });
  // a pasted list (one rule a line) goes in as that many rules
  host.addEventListener("paste", (e) => {
    if (e.target.id !== id) return;
    const text = e.clipboardData?.getData("text") || "";
    if (!/\r?\n/.test(text.trim())) return;
    e.preventDefault();
    addMany(parseRules(text));
  });
  host.addEventListener("click", (e) => {
    const del = e.target.closest("[data-rule-del]");
    if (del) {
      rules = rules.filter((_, i) => i !== Number(del.dataset.ruleDel));
      render(true);
      say("Rule removed.");
    } else if (e.target.closest("[data-rule-import]")) {
      pickRulebookSheet((book) => addMany(book.rules, book.name));
    } else if (e.target.closest("[data-rule-keep]")) {
      saveRulebookSheet(get(), (book) => toast(`${book.name} is in your rulebooks.`));
    }
  });

  const get = () => clean([...rules, host.querySelector(`#${id}`)?.value]);
  render();
  return { get, set: (list) => { rules = clean(list); render(); } };
}

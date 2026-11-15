// /rulebooks — named sets of hard rules you keep. A rulebook is brought into a pod or a
// co-host call from the hard-rules box ("From a rulebook"); here you write, edit, import
// and delete them. Each one holds what a single show can carry (rules.js MAX_RULES).
import { api } from "../api.js";
import { waiting } from "../components.js";
import { html, setHtml } from "../html.js";
import { icon } from "../icons.js";
import { navigate } from "../router.js";
import { MAX_RULES, STARTER_RULEBOOKS, mountRules, parseRules } from "../rules.js";
import { loginPath, session } from "../session.js";
import { applyAccent } from "../theme.js";
import { confirmSheet, openSheet } from "../ui.js";
import { saveBlob, toast } from "../util.js";
import { appHeader, bindHeader } from "./library.js";

const ACCENT = "#3A4250";

/** Write or edit one: a name and its rules. onSaved(book). */
function editSheet(book, onSaved) {
  // a div, not a form: the rules box brings a form of its own, and a form can't sit inside another
  const form = document.createElement("div");
  form.className = "stack";
  setHtml(form, html`
    <label class="field-label" for="rbe-name">Name</label>
    <input id="rbe-name" class="field" maxlength="40" required placeholder="Family friendly" value="${book.name || ""}">
    <p class="field-label">Rules</p>
    <div class="rules" data-rules></div>
    <p class="error" role="alert" data-error></p>
    <button class="btn white big block" type="button" data-save>${book.id ? "Save" : "Keep rulebook"}</button>`);
  const rules = mountRules(form.querySelector("[data-rules]"), book.rules || [], { books: false });
  const sheet = openSheet({ title: book.id ? "Edit rulebook" : "New rulebook", body: form });
  const save = async () => {
    const body = { name: form.querySelector("#rbe-name").value.trim(), rules: rules.get() };
    if (!body.name) {
      form.querySelector("[data-error]").textContent = "Give it a name.";
      form.querySelector("#rbe-name").focus();
      return;
    }
    if (!body.rules.length) {
      form.querySelector("[data-error]").textContent = "Add at least one rule.";
      return;
    }
    try {
      onSaved(book.id ? await api.update("rulebooks", book.id, body) : await api.create("rulebooks", body));
      sheet.close();
    } catch (err) {
      form.querySelector("[data-error]").textContent = err.message;
    }
  };
  form.querySelector("[data-save]").addEventListener("click", save);
  form.querySelector("#rbe-name").addEventListener("keydown", (e) => { if (e.key === "Enter") save(); });
}

export async function rulebooksView(root) {
  if (!session.signedIn) {
    navigate(loginPath("/rulebooks"), { replace: true });
    return null;
  }
  applyAccent(document.documentElement, ACCENT);
  let mine = null;
  let dead = false;

  const el = document.createElement("div");
  el.className = "page-wrap";
  setHtml(el, html`
    ${appHeader({ search: false })}
    <main class="page wide rulebooks-page">
      <div class="page-title row">
        <div class="col grow"><h1 class="two">Your rulebooks.<span class="ask">Lines your hosts never cross.</span></h1></div>
        <button class="btn white" type="button" data-new>${icon("plus", 16, 2.6)}New rulebook</button>
      </div>
      <section class="intro-sec" aria-labelledby="rb-mine">
        <h2 id="rb-mine" class="create-h2 first">Yours</h2>
        <p class="muted small">Write a set once, then bring it into any pod or co-host call from “From a rulebook” in the hard-rules box.
          A show carries up to ${MAX_RULES} rules.</p>
        <div data-mine>${waiting()}</div>
        <div class="row gap rb-tools">
          <button class="btn quiet" type="button" data-import>${icon("addFile", 16)}Import a text file</button>
          <input type="file" accept=".txt,.md,.json,text/plain,application/json" hidden data-file>
        </div>
      </section>
      <section class="intro-sec" aria-labelledby="rb-start">
        <h2 id="rb-start" class="create-h2">Starters</h2>
        <p class="muted small">Ready-made sets. Add one to yours, then edit it to fit.</p>
        <div class="rb-grid" data-starters></div>
      </section>
    </main>`);
  root.append(el);
  const offHead = bindHeader(el);
  const $ = (s) => el.querySelector(s);

  const card = (b, kind, i) => html`
    <article class="rb-card">
      <header class="rb-card-head"><span class="rb-row-ic" aria-hidden="true">${icon("shield", 18)}</span>
        <h3>${b.name}</h3><span class="faint small">${b.rules.length} rule${b.rules.length === 1 ? "" : "s"}</span></header>
      <ol class="rb-card-rules">${b.rules.map((r) => html`<li>${r}</li>`)}</ol>
      <footer class="rb-card-acts">${kind === "mine" ? html`
        <button class="btn quiet" type="button" data-edit="${b.id}">${icon("edit", 15)}Edit</button>
        <button class="btn link" type="button" data-export="${b.id}">${icon("download", 15)}Export</button>
        <button class="btn link danger-text" type="button" data-delete="${b.id}">Delete</button>` : html`
        <button class="btn quiet" type="button" data-take="${i}">${icon("plus", 15, 2.4)}Add to mine</button>`}</footer>
    </article>`;

  const render = () => {
    if (dead) return;
    setHtml($("[data-mine]"), mine === null ? waiting() : mine.length ? html`<div class="rb-grid">${mine.map((b) => card(b, "mine"))}</div>`
      : html`<button type="button" class="ptile ptile-new" data-new>
          <span class="ptile-plus" aria-hidden="true">${icon("plus", 20, 2.4)}</span>
          <span class="ptile-text"><strong>Write your first rulebook</strong><span class="ptile-say">Like “Never swear” and “Don't name my employer”.</span></span></button>`);
    setHtml($("[data-starters]"), html`${STARTER_RULEBOOKS.map((b, i) => card(b, "starter", i))}`);
  };
  const saved = (book) => {
    mine = [...(mine || []).filter((b) => b.id !== book.id), book].sort((a, b) => (a.created_at || 0) - (b.created_at || 0));
    render();
    toast(`${book.name} is in your rulebooks.`);
  };
  const byId = (id) => (mine || []).find((b) => b.id === id);

  el.addEventListener("click", async (e) => {
    const t = e.target;
    if (t.closest("[data-new]")) {
      editSheet({}, saved);
    } else if (t.closest("[data-edit]")) {
      const b = byId(t.closest("[data-edit]").dataset.edit);
      if (b) editSheet(b, saved);
    } else if (t.closest("[data-take]")) {
      const b = STARTER_RULEBOOKS[Number(t.closest("[data-take]").dataset.take)];
      try {
        saved(await api.create("rulebooks", { name: b.name, rules: b.rules }));
      } catch (err) {
        toast(err.message);
      }
    } else if (t.closest("[data-export]")) {
      const b = byId(t.closest("[data-export]").dataset.export);
      if (b) saveBlob(new Blob([`${b.rules.join("\n")}\n`], { type: "text/plain" }), `${b.name}.txt`);
    } else if (t.closest("[data-delete]")) {
      const b = byId(t.closest("[data-delete]").dataset.delete);
      if (!b || !(await confirmSheet({ title: `Delete ${b.name}?`, message: "Pods that already used its rules keep them.", confirm: "Delete", danger: true }))) return;
      try {
        await api.remove("rulebooks", b.id);
        mine = mine.filter((x) => x.id !== b.id);
        render();
      } catch (err) {
        toast(err.message);
      }
    } else if (t.closest("[data-import]")) {
      $("[data-file]").click();
    }
  });
  // a text file with a rule on each line, or the JSON this page could have written
  $("[data-file]").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const text = (await file.text()).slice(0, 20_000);
    let name = file.name.replace(/\.[^.]+$/, "").slice(0, 40);
    let rules = [];
    try {
      const data = JSON.parse(text);
      rules = Array.isArray(data) ? data : data.rules || [];
      name = (data.name || name).slice(0, 40);
    } catch {
      rules = parseRules(text);
    }
    rules = rules.filter((r) => typeof r === "string");
    if (!rules.length) {
      toast("No rules found in that file. Put one rule on each line.");
      return;
    }
    if (rules.length > MAX_RULES) toast(`That file has ${rules.length} rules. A rulebook holds ${MAX_RULES}: the first ${MAX_RULES} are here to edit.`);
    editSheet({ name, rules }, saved);
  });

  render();
  api.list("rulebooks").then((r) => { mine = r.items || []; render(); }).catch(() => { mine = []; render(); });
  return { unmount() { dead = true; offHead(); } };
}

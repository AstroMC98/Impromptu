// /personas — the speakers you cast as hosts. Two modes on one page:
//   browsing: yours and the house cast as tiles; the one you pick steps onto a small stage
//             (beside the list on a wide window, in a sheet on a phone) with what you can do;
//   editing (?edit=new, ?edit=<id>, ?from=<cast id>): a page of choices (name, voice,
//             personality, what they know, private notes) with the same stage showing who
//             you're making as you go.
import { api } from "../api.js";
import { facts, onStage, shape, voicePlayer } from "../cast.js";
import { waiting } from "../components.js";
import { html, setHtml } from "../html.js";
import { icon } from "../icons.js";
import { bindPersonaForm, GENDER_LABEL, readPersona } from "../personas.js";
import { navigate } from "../router.js";
import { loginPath, session } from "../session.js";
import { applyAccent, callerColor } from "../theme.js";
import { confirmSheet, openSheet } from "../ui.js";
import { toast } from "../util.js";
import { loadVoices, mountVoiceShelf, yourVoicesSheet } from "../voices.js";
import { appHeader, bindHeader } from "./library.js";

const HOUSE_ACCENT = "#6A4FB0";
const NOTES_CHARS = 20000;
const STARTERS = ["A warm expert who…", "A lovable skeptic who…", "The hype friend who…", "A dry storyteller who…"];
const TRAITS = [
  ["likes", "Likes", "Rainy days, jazz, a good debate"],
  ["specialties", "Specialties", "Marine biology, octopuses, ocean myths"],
  ["skills", "Skills", "Analogies, storytelling, gentle myth-busting"],
];
const wide = () => matchMedia("(min-width: 1024px)").matches;

/** Drawing a saved persona's face (app/faces.py): the button, or what's shown while the four
 *  frames are drawn (about 40 s), or Draw again / Remove the face once they have one. Quiet
 *  buttons: the stage's one filled pill is Edit (or Save). Returns "" when the server has it off. */
function faceActs(p, busy = false) {
  if (!session.options.custom_faces || !p?.id) return "";
  if (busy) return waiting("Drawing their face… about 40 seconds", { inline: true });
  if (p.face) {
    return html`<button class="btn quiet block" type="button" data-face-draw="${p.id}">${icon("sparkle", 16)}Draw again</button>
      <button class="btn link" type="button" data-face-remove="${p.id}">Remove the face</button>`;
  }
  return html`<button class="btn quiet block" type="button" data-face-draw="${p.id}">${icon("sparkle", 16)}Draw a face</button>
    <p class="faint small face-note">From who they are, in the house style. Never from a photo.</p>`;
}

export async function personasView(root, { url }) {
  if (!session.signedIn) {
    navigate(loginPath("/personas"), { replace: true });
    return null;
  }
  applyAccent(document.documentElement, HOUSE_ACCENT);
  await loadVoices();       // so a custom voice reads by its name, and plays
  const editing = url.searchParams.get("edit");
  const from = url.searchParams.get("from");
  return editing || from ? editor(root, { id: editing && editing !== "new" ? editing : "", from }) : browser(root);
}

// ---- browsing ---------------------------------------------------------------------------

async function browser(root) {
  const cast = session.options.persona_presets || [];
  let mine = null;
  let picked = null;            // { kind: "mine" | "cast", id }
  let filter = "";
  let dead = false;
  let sheetStage = null;        // the phone sheet while it's open: { node (its stage), acts, pick, tag }
  const drawing = new Set();    // personas whose face is being drawn right now
  const voice = voicePlayer(() => {
    if (dead) return;
    renderStage();
    renderSheet();
  });

  const el = document.createElement("div");
  el.className = "page-wrap";
  setHtml(el, html`
    ${appHeader({ search: false })}
    <main class="page wide personas-page">
      <div class="page-title row">
        <div class="col grow"><h1 class="two">Your personas.<span class="ask">The voices you cast.</span></h1></div>
        <a class="btn white" href="/personas?edit=new" data-link>${icon("plus", 16, 2.6)}New persona</a>
      </div>
      <div class="personas-body">
        <div class="personas-lists">
          <section class="intro-sec" aria-labelledby="pm-h">
            <h2 id="pm-h" class="create-h2 first">Yours</h2>
            <div data-mine>${waiting()}</div>
          </section>
          <section class="intro-sec" aria-labelledby="pc-h">
            <h2 id="pc-h" class="create-h2">The cast</h2>
            <p class="muted small">Eighteen house hosts. Cast them as they are in any pod, or make one your own.</p>
            <div class="chips" role="group" aria-label="Show">
              ${[["", "Everyone"], ["female", "Female"], ["male", "Male"]].map(([v, l]) => html`<button class="chip" type="button" data-filter="${v}" aria-pressed="${v === "" ? "true" : "false"}">${l}</button>`)}
            </div>
            <div class="ptile-grid" data-cast></div>
          </section>
        </div>
        <aside class="personas-side" aria-label="The persona you picked"><div class="intro-stage stage pstage" data-stage></div><div class="pstage-acts" data-acts></div></aside>
      </div>
    </main>`);
  root.append(el);
  const offHead = bindHeader(el);
  const $ = (s) => el.querySelector(s);

  const find = (pick) => (pick?.kind === "mine" ? (mine || []).find((p) => p.id === pick.id) : cast.find((p) => p.id === pick?.id)) || null;
  const tile = (p, kind) => html`
    <button type="button" class="ptile" data-pick="${kind}:${p.id}" aria-pressed="${picked?.kind === kind && picked.id === p.id ? "true" : "false"}">
      ${shape(p.name, 38, p)}
      <span class="ptile-text"><strong>${p.name}</strong><span class="ptile-say">${p.persona}</span><span class="ptile-facts">${facts(p)}</span></span>
    </button>`;

  const acts = (p, kind) => html`
    ${kind === "mine" ? html`<a class="btn white big block" href="/personas?edit=${encodeURIComponent(p.id)}" data-link data-morph=".pstage-sheet .pstage">${icon("edit", 18)}Edit</a>`
      : html`<a class="btn white big block" href="/personas?from=${encodeURIComponent(p.id)}" data-link data-morph=".pstage-sheet .pstage">Make ${p.name.split(" ")[0]} your own</a>`}
    ${kind === "mine" ? faceActs(p, drawing.has(p.id)) : ""}
    ${session.options.memory ? html`<a class="btn quiet block" href="/notebook?host=${encodeURIComponent(p.name)}" data-link>${icon("note", 16)}${p.name.split(" ")[0]}'s notebook</a>` : ""}
    ${kind === "mine" ? html`<button class="btn link danger-text" type="button" data-delete="${p.id}">Delete</button>` : ""}`;

  /** The face: drawn (about 40 s, the stage shows it's working), drawn again, or taken off.
   *  The tile and the stage pick the new frames up from the persona's `face` on the next render. */
  const swap = (item) => { mine = (mine || []).map((x) => (x.id === item.id ? item : x)); };
  const drawFace = async (id) => {
    if (drawing.has(id)) return;
    drawing.add(id);
    render();
    try {
      swap(await api.drawFace(id));
    } catch (err) {
      toast(err.message);
    } finally {
      drawing.delete(id);
      render();
    }
  };
  const removeFace = async (id) => {
    try {
      swap(await api.removeFace(id));
      render();
    } catch (err) {
      toast(err.message);
    }
  };

  const remove = async (id, after) => {
    const p = (mine || []).find((x) => x.id === id);
    if (!p || !(await confirmSheet({ title: `Delete ${p.name}?`, message: "Pods that already used them aren't affected.", confirm: "Delete", danger: true }))) return;
    try {
      await api.remove("personas", id);
      mine = mine.filter((x) => x.id !== id);
      if (picked?.kind === "mine" && picked.id === id) picked = null;
      after?.();
      render();
    } catch (err) {
      toast(err.message);
    }
  };

  const renderStage = () => {
    if (!picked) picked = mine?.length ? { kind: "mine", id: mine[0].id } : cast[0] ? { kind: "cast", id: cast[0].id } : null;
    const p = find(picked);
    if (!p) return;
    applyAccent($("[data-stage]"), callerColor(p.name));
    setHtml($("[data-stage]"), onStage(p, picked.kind === "mine" ? "Yours" : "The cast", voice.playing));
    setHtml($("[data-acts]"), acts(p, picked.kind));
  };
  /** The sheet on a phone follows the persona it shows: a face drawn or removed, a voice playing. */
  const renderSheet = () => {
    if (!sheetStage) return;
    const p = find(sheetStage.pick);
    if (!p) return;
    setHtml(sheetStage.node, onStage(p, sheetStage.tag, voice.playing));
    setHtml(sheetStage.acts, acts(p, sheetStage.pick.kind));
  };
  const render = () => {
    if (dead) return;
    setHtml($("[data-mine]"), mine === null ? waiting() : mine.length ? html`<div class="ptile-grid">${mine.map((p) => tile(p, "mine"))}</div>`
      : html`<a class="ptile ptile-new" href="/personas?edit=new" data-link>
          <span class="ptile-plus" aria-hidden="true">${icon("plus", 20, 2.4)}</span>
          <span class="ptile-text"><strong>Make your first persona</strong><span class="ptile-say">Or pick one of the cast below and make it your own.</span></span></a>`);
    setHtml($("[data-cast]"), html`${cast.filter((p) => !filter || p.gender === filter).map((p) => tile(p, "cast"))}`);
    if (mine !== null) renderStage();
    renderSheet();
  };

  /** On a phone the stage comes to you: a sheet with the same card and buttons. */
  const openOnPhone = (p, kind) => {
    const body = document.createElement("div");
    body.className = "pstage-sheet";
    setHtml(body, html`<div class="intro-stage stage pstage">${onStage(p, kind === "mine" ? "Yours" : "The cast")}</div><div class="pstage-acts">${acts(p, kind)}</div>`);
    applyAccent(body.querySelector(".pstage"), callerColor(p.name));
    sheetStage = { node: body.querySelector(".pstage"), acts: body.querySelector(".pstage-acts"), pick: { kind, id: p.id }, tag: kind === "mine" ? "Yours" : "The cast" };
    const sheet = openSheet({ title: p.name, body, onClose: () => { sheetStage = null; voice.stop(); } });
    body.addEventListener("click", (e) => {
      const del = e.target.closest("[data-delete]");
      const hear = e.target.closest("[data-hear]");
      const draw = e.target.closest("[data-face-draw]");
      const unface = e.target.closest("[data-face-remove]");
      if (hear) voice.toggle(hear.dataset.hear);
      else if (draw) drawFace(draw.dataset.faceDraw);
      else if (unface) removeFace(unface.dataset.faceRemove);
      else if (del) remove(del.dataset.delete, () => sheet.close());
      else if (e.target.closest("a[data-link]")) sheet.close();
    });
  };

  el.addEventListener("click", (e) => {
    const t = e.target;
    const f = t.closest("[data-filter]");
    const pick = t.closest("[data-pick]");
    const del = t.closest("[data-delete]");
    const hear = t.closest("[data-hear]");
    const draw = t.closest("[data-face-draw]");
    const unface = t.closest("[data-face-remove]");
    if (hear) {
      voice.toggle(hear.dataset.hear);
      el.querySelector("[data-hear]")?.focus({ preventScroll: true });
    } else if (draw) {
      drawFace(draw.dataset.faceDraw);
    } else if (unface) {
      removeFace(unface.dataset.faceRemove);
    } else if (f) {
      filter = f.dataset.filter;
      for (const b of el.querySelectorAll("[data-filter]")) b.setAttribute("aria-pressed", String(b === f));
      render();
    } else if (pick) {
      const [kind, id] = [pick.dataset.pick.slice(0, pick.dataset.pick.indexOf(":")), pick.dataset.pick.slice(pick.dataset.pick.indexOf(":") + 1)];
      picked = { kind, id };
      voice.stop();
      render();
      el.querySelector(`[data-pick="${CSS.escape(pick.dataset.pick)}"]`)?.focus({ preventScroll: true });
      if (!wide()) openOnPhone(find(picked), kind);
    } else if (del) {
      remove(del.dataset.delete);
    }
  });

  render();
  api.list("personas").then((r) => { mine = r.items || []; render(); }).catch(() => { mine = []; render(); });
  return { unmount() { dead = true; voice.dispose(); offHead(); } };
}

// ---- making or editing one --------------------------------------------------------------

async function editor(root, { id, from }) {
  let start = {};
  if (id) {
    const items = (await api.list("personas").catch(() => ({ items: [] }))).items || [];
    start = items.find((p) => p.id === id) || null;
    if (!start) {
      navigate("/personas", { replace: true });
      return null;
    }
  } else if (from) {
    const { id: _, ...preset } = session.personaPreset(from) || {};
    start = preset;
  }
  const state = { gender: start.gender || session.voiceGender(start.voice) || "", voice: start.voice || "auto" };
  const title = id ? ["Edit", start.name] : from && start.name ? ["Make them yours.", `Starting from ${start.name}.`] : ["A new persona.", "Who's on the mic?"];

  const el = document.createElement("div");
  el.className = "page-wrap";
  setHtml(el, html`
    ${appHeader({ search: false })}
    <main class="page wide intro-page">
      <a class="btn link back-link" href="/personas" data-link>${icon("chevronLeft", 16)}Personas</a>
      <div class="page-title"><div class="col">
        <h1 class="two">${title[0]}<span class="ask">${title[1]}</span></h1>
      </div></div>
      <form class="intro-form persona-form" data-form>
        <input type="hidden" id="p-gender" value="${state.gender}">
        <input type="hidden" id="p-voice" value="${state.voice}">

        <section class="intro-sec form-card" aria-labelledby="pe-who">
          <h2 id="pe-who" class="form-card-h"><span class="form-card-n" aria-hidden="true">1</span>Who they are</h2>
          <label class="sr-only" for="p-name">Name</label>
          <input id="p-name" class="field intro-name" maxlength="40" required placeholder="Dr. Maya Reyes" value="${start.name || ""}">
          <p class="field-label" id="pe-gender">Gender</p>
          <div class="chips" role="radiogroup" aria-labelledby="pe-gender" data-genders></div>
          <label class="field-label" for="p-persona">Personality</label>
          <textarea id="p-persona" class="field area short" maxlength="600" required
            placeholder="A marine biologist who gets giddy about octopuses, explains with sea analogies, and gently corrects myths.">${start.persona || ""}</textarea>
          <div class="chips starters" aria-label="Ways to start">
            ${STARTERS.map((s) => html`<button class="chip" type="button" data-starter="${s}">${s}</button>`)}
          </div>
        </section>

        <section class="intro-sec form-card" aria-labelledby="pe-voice">
          <h2 id="pe-voice" class="form-card-h"><span class="form-card-n" aria-hidden="true">2</span>How they sound</h2>
          <div class="pickrow" data-pickrow></div>
          <div class="pickrow-panel" id="pe-voices" data-pickpanel hidden>
            <div class="voice-shelf" data-voices></div>
            ${session.options.custom_voices ? html`<div class="voice-studio" data-studio aria-live="polite"></div>` : ""}
          </div>
        </section>

        <section class="intro-sec form-card" aria-labelledby="pe-know">
          <h2 id="pe-know" class="form-card-h"><span class="form-card-n" aria-hidden="true">3</span>What they bring <span class="faint">optional</span></h2>
          <p class="muted small">What they love and know. The show brings it up when it fits.</p>
          <div class="trait-grid">${TRAITS.map(([key, label, hint]) => html`
            <div class="trait"><label class="field-label" for="p-${key}">${label}</label>
              <input id="p-${key}" class="field" maxlength="300" value="${start[key] || ""}" placeholder="${hint}"></div>`)}
          </div>
          <div class="form-card-sub">
            <label class="field-label notes-h" for="p-context">${icon("lock", 14)}Private notes</label>
            <p class="muted small">Only this host knows them. Listeners never see them.</p>
            <textarea id="p-context" class="field area" maxlength="${NOTES_CHARS}"
              placeholder="Background, stories, expertise, opinions: anything this host should know and bring up when it fits.">${start.context || ""}</textarea>
            <div class="notes-tools">
              <button type="button" class="btn quiet small-btn" data-notes-file>${icon("file", 14)}Add from a file</button>
              <button type="button" class="btn quiet small-btn" data-notes-link>${icon("link", 14)}Add from a link</button>
              <input type="file" data-notes-input hidden accept="${(session.options.file_types || []).join(",")}">
            </div>
            <div class="row gap notes-link" data-notes-linkrow hidden>
              <label class="sr-only" for="p-notes-url">Link to a page or PDF</label>
              <input id="p-notes-url" class="field" type="url" inputmode="url" placeholder="https://…">
              <button type="button" class="btn quiet" data-notes-fetch>Fetch</button>
            </div>
            <p class="faint small" data-notes-meta aria-live="polite"></p>
          </div>
        </section>

        <aside class="intro-side" aria-label="Who you're making">
          <div class="intro-stage stage pstage" data-stage></div>
          ${id && session.options.custom_faces ? html`<div class="pstage-acts" data-face-acts aria-live="polite"></div>` : ""}
          <div class="intro-go">
            <p class="error" role="alert" data-error></p>
            <button class="btn white big block" type="submit">${id ? "Save" : "Add persona"}</button>
            <a class="btn link" href="/personas" data-link>Cancel</a>
          </div>
        </aside>
      </form>
    </main>`);
  root.append(el);
  const offHead = bindHeader(el);
  const $ = (s) => el.querySelector(s);
  const form = $("[data-form]");
  bindPersonaForm(form);      // the notes tools; gender and voice are tiles here
  let dead = false;
  const voice = voicePlayer(() => {
    if (dead) return;
    for (const b of el.querySelectorAll("[data-voice]")) b.classList.toggle("playing", b.dataset.voice === voice.playing);
    renderStage();
    renderPick();
  });
  let panelOpen = false;      // the voice list (and describing a voice) only opens when you ask

  /** The voice on one line: what it is, a play button, and Change. */
  const voiceInfo = (v) => {
    if (!v || v === "auto") {
      const g = state.gender ? `a ${state.gender} voice` : "a voice";
      return { title: "Picked by the show", sub: `Each pod picks ${g} to fit its style` };
    }
    const c = session.custom(v);
    const first = (d) => (d ? d.split(/[.:]/)[0] : "");
    if (c?.kind === "own") return { title: "Your voice", sub: "Your own · only you can use it" };
    if (c?.kind === "house") return { title: c.label, sub: first(c.description) || "A house voice" };
    if (c) return { title: c.label, sub: first(c.description) || "A voice you designed" };
    const stock = (session.options.voices || []).find((x) => x.name === v);
    return { title: v, sub: stock ? `${stock.character} · studio voice` : "A custom voice" };
  };
  const renderPick = () => {
    const box = $("[data-pickrow]");
    if (!box) return;
    const v = state.voice;
    const info = voiceInfo(v);
    const on = voice.playing === v;
    setHtml(box, html`
      ${v && v !== "auto" ? html`<button type="button" class="round-btn pickrow-play ${on ? "on" : ""}" data-hear="${v}" aria-label="${on ? "Stop" : `Hear ${info.title}`}">${icon(on ? "pause" : "play", 18)}</button>`
        : html`<span class="pickrow-auto" aria-hidden="true">${icon("sparkle", 18)}</span>`}
      <span class="pickrow-text"><strong>${info.title}</strong><span>${info.sub}</span></span>
      <button type="button" class="btn ${panelOpen ? "white" : "quiet"} small-btn pickrow-change" data-picktoggle aria-expanded="${panelOpen ? "true" : "false"}" aria-controls="pe-voices">${panelOpen ? "Done" : "Change"}</button>`);
  };
  const openPanel = (open) => {
    panelOpen = open;
    $("[data-pickpanel]").hidden = !open;
    renderPick();
  };

  // The voice shelf (voices.js): picking a voice lets you hear it; tap it again to stop.
  const shelf = mountVoiceShelf($("[data-voices]"), {
    value: state.voice, gender: state.gender, playing: () => voice.playing,
    onPick: (v) => {
      state.voice = v;
      state.gender = session.voiceGender(v) || state.gender;
      renderVoices();
      renderStage();
      voice.toggle(v);
      if (["idle", "describe"].includes(studio.step)) { studio.step = "idle"; studio.instruction = ""; renderStudio(); }
    },
  });
  const renderVoices = () => {
    $("#p-gender").value = state.gender;
    $("#p-voice").value = state.voice;
    setHtml($("[data-genders]"), html`${["female", "male", ""].map((g) => html`
      <button class="chip" type="button" role="radio" data-gender="${g}" aria-checked="${g === state.gender ? "true" : "false"}" aria-pressed="${g === state.gender ? "true" : "false"}">${g ? GENDER_LABEL[g] : "Either"}</button>`)}`);
    shelf.set({ value: state.voice, gender: state.gender });
    renderPick();
  };
  const renderStage = () => {
    const p = readPersona(form);
    applyAccent($("[data-stage]"), callerColor(p.name || "?"));
    setHtml($("[data-stage]"), onStage({ ...p, face: start.face || "" }, "On the mic", voice.playing));   // the face is the saved one's
    $(".starters").hidden = Boolean(p.persona);      // a starter replaces the text, so only offer them on an empty one
  };
  // The face of a saved persona (app/faces.py): drawn here, drawn again, or taken off; the stage shows it.
  let drawingFace = false;
  const renderFaceActs = () => {
    const box = $("[data-face-acts]");
    if (box) setHtml(box, faceActs({ id, face: start.face }, drawingFace));
  };
  const drawFace = async () => {
    if (drawingFace) return;
    drawingFace = true;
    renderFaceActs();
    try {
      const item = await api.drawFace(id);
      start.face = item.face;
      start.face_made = item.face_made;
    } catch (err) {
      toast(err.message);
    } finally {
      drawingFace = false;
      if (!dead) { renderFaceActs(); renderStage(); }
    }
  };
  const removeFace = async () => {
    try {
      await api.removeFace(id);
      start.face = "";
      renderFaceActs();
      renderStage();
    } catch (err) {
      toast(err.message);
    }
  };

  el.addEventListener("input", renderStage);
  el.addEventListener("click", (e) => {
    const t = e.target;
    const g = t.closest("[data-gender]");
    const starter = t.closest("[data-starter]");
    const hear = t.closest("[data-hear]");
    if (t.closest("[data-face-draw]")) {
      drawFace();
    } else if (t.closest("[data-face-remove]")) {
      removeFace();
    } else if (hear) {
      const where = hear.classList.contains("pickrow-play") ? ".pickrow-play" : ".pstage-hear";
      voice.toggle(hear.dataset.hear);
      el.querySelector(where)?.focus({ preventScroll: true });
    } else if (t.closest("[data-picktoggle]")) {
      openPanel(!panelOpen);
      el.querySelector("[data-picktoggle]")?.focus({ preventScroll: true });
    } else if (g) {
      state.gender = g.dataset.gender;
      if (state.voice !== "auto" && state.gender && session.voiceGender(state.voice) !== state.gender) { state.voice = "auto"; voice.stop(); }
      renderVoices();
      renderStage();
      el.querySelector(`[data-gender="${state.gender}"]`)?.focus();
    } else if (starter) {
      const area = $("#p-persona");
      area.value = `${starter.dataset.starter.slice(0, -1)} `;
      area.focus();
      area.setSelectionRange(area.value.length, area.value.length);
      renderStage();
    }
  });

  // ---- describe, keep, adjust (milestone 4; app/voices.py) -------------------------------------
  // The voice being decided on is already the persona's voice (#p-voice), so the stage shows it
  // and its play button plays it. Keep makes it stay; Try again / Undo deletes it and puts the
  // one before back.
  const ACCENT_LABEL = { american: "American", british: "British", filipino: "Filipino English", australian: "Australian", indian: "Indian English" };
  const QUICK = ["Older", "Younger", "Calmer", "More energy", "Slower", "Deeper"];
  const studio = { step: "idle", text: "", gender: "", accent: "american", instruction: "", before: "", made: "", side: "after", error: "", t0: 0 };
  let ticker = 0;
  const mineDesigned = (v) => session.custom(v)?.kind === "designed" && session.custom(v)?.kept !== false;
  const setVoice = (v) => {
    state.voice = v;
    state.gender = session.voiceGender(v) || state.gender;
    renderVoices();
    renderStage();
  };
  const renderStudio = () => {
    const box = $("[data-studio]");
    if (!box) return;
    if (studio.step !== "idle" && !panelOpen) openPanel(true);   // never hide a voice being made
    const a = session.customVoices.allowance;
    const left = a ? Math.max(0, a.limit - a.designed) : 3;
    const err = studio.error ? html`<p class="error" role="alert">${studio.error}</p>` : "";
    let body;
    if (studio.step === "describe") {
      body = html`<div class="studio-card">
        <label class="field-label" for="vs-text">Describe ${state.gender === "male" ? "his" : state.gender === "female" ? "her" : "their"} voice</label>
        <textarea id="vs-text" class="field area short" maxlength="600" placeholder="A woman in her seventies, a retired teacher: slow, kind and a little hoarse.">${studio.text}</textarea>
        <p class="faint small">Age, how the voice sounds, the accent. Mood comes from each line on air.</p>
        <p class="field-label">Voice</p>
        <div class="chips" role="radiogroup" aria-label="Female or male">${["female", "male"].map((g) => html`
          <button class="chip" type="button" role="radio" data-vs-gender="${g}" aria-pressed="${studio.gender === g ? "true" : "false"}" aria-checked="${studio.gender === g ? "true" : "false"}">${g === "female" ? "Female" : "Male"}</button>`)}</div>
        <p class="field-label">Accent</p>
        <div class="chips" role="radiogroup" aria-label="Accent">${Object.entries(ACCENT_LABEL).map(([k, l]) => html`
          <button class="chip" type="button" role="radio" data-vs-accent="${k}" aria-pressed="${studio.accent === k ? "true" : "false"}" aria-checked="${studio.accent === k ? "true" : "false"}">${l}</button>`)}</div>
        ${err}
        <div class="studio-acts"><button class="btn white" type="button" data-vs-make>Make the voice</button>
          <button class="btn link" type="button" data-vs-cancel>Cancel</button></div>
        <p class="faint small">${left} of ${a?.limit ?? 3} designed voices left.</p></div>`;
    } else if (studio.step === "making" || studio.step === "adjusting") {
      body = html`<div class="studio-card"><strong>${studio.step === "making" ? "Making the voice…" : `Adjusting: ${studio.instruction}…`}</strong>
        <div class="studio-bar"><i style="width:${Math.min(96, (Date.now() - studio.t0) / 180)}%"></i></div>
        <p class="faint small">${Math.round((Date.now() - studio.t0) / 1000)} s · usually about 15 seconds</p></div>`;
    } else if (studio.step === "preview") {
      body = html`<div class="studio-card"><strong>Here it is.</strong>
        <p class="muted small">Press play above to hear it again. Keep it, or try a different description.</p>
        ${err}
        <div class="studio-acts"><button class="btn white" type="button" data-vs-keep>Keep</button>
          <button class="btn quiet" type="button" data-vs-again>Try again</button></div></div>`;
    } else if (studio.step === "compare") {
      body = html`<div class="studio-card"><strong>Adjusted: ${studio.instruction}</strong>
        <div class="seg-tabs studio-compare" role="tablist" aria-label="Compare">
          <button type="button" role="tab" class="seg-tab" data-vs-side="before" aria-selected="${studio.side === "before" ? "true" : "false"}">Before</button>
          <button type="button" role="tab" class="seg-tab" data-vs-side="after" aria-selected="${studio.side === "after" ? "true" : "false"}">After</button></div>
        <p class="faint small">Switch, then press play above. Keeping the new one replaces the old, so it doesn't use another of your voices.</p>
        ${err}
        <div class="studio-acts"><button class="btn white" type="button" data-vs-keepadj>Keep the new one</button>
          <button class="btn quiet" type="button" data-vs-undo>Undo</button></div></div>`;
    } else if (mineDesigned(state.voice)) {
      body = html`<div class="studio-card"><strong>Adjust this voice</strong>
        <div class="chips">${QUICK.map((q) => html`<button class="chip" type="button" data-vs-quick="${q}" aria-pressed="${studio.instruction === q ? "true" : "false"}">${q}</button>`)}</div>
        <label class="sr-only" for="vs-adj">Your own adjustment</label>
        <input id="vs-adj" class="field" maxlength="300" placeholder="Or say it: a bit more Cebuano, less hoarse" value="${QUICK.includes(studio.instruction) ? "" : studio.instruction}">
        ${err}
        <div class="studio-acts"><button class="btn white" type="button" data-vs-adjust ${studio.instruction.trim().length >= 3 ? "" : "disabled"}>Adjust</button>
          <button class="btn link danger-text" type="button" data-vs-delete>Delete this voice</button></div>
        <button class="btn link" type="button" data-vs-open>Describe a new voice instead</button></div>`;
    } else {
      const designed = session.customVoices.mine.some((v) => v.kind === "designed" && v.kept !== false);
      body = html`<div class="studio-idle"><span class="muted small">Not hearing them here?</span>
        <button class="btn quiet small-btn studio-open" type="button" data-vs-open>${icon("sparkle", 14)}Describe a voice${left ? "" : " (none left)"}</button>
        ${designed ? html`<button class="btn link" type="button" data-vs-manage>${left ? "Your voices" : "Delete one of your voices to make room"}</button>` : ""}</div>`;
    }
    setHtml(box, body);
  };
  const busy = (step) => {
    studio.step = step;
    studio.error = "";
    studio.t0 = Date.now();
    clearInterval(ticker);
    ticker = setInterval(() => { if (dead || !["making", "adjusting"].includes(studio.step)) clearInterval(ticker); else renderStudio(); }, 500);
    renderStudio();
  };
  const fail = (step, err) => {
    clearInterval(ticker);
    studio.step = step;
    studio.error = err.message || "That didn't work. Try again in a minute.";
    renderStudio();
  };
  // Keeping a voice on a persona that's already saved saves it there at once.
  const saveVoiceToPersona = async (v) => {
    if (!id) return;
    const keep = ["name", "gender", "persona", "likes", "specialties", "skills", "context"];
    await api.update("personas", id, { ...Object.fromEntries(keep.map((k) => [k, start[k] || ""])), gender: session.voiceGender(v) || start.gender || "", voice: v });
    start.voice = v;
  };
  el.addEventListener("input", (e) => {
    if (e.target.id === "vs-text") studio.text = e.target.value;
    if (e.target.id === "vs-adj") {
      studio.instruction = e.target.value;
      const b = el.querySelector("[data-vs-adjust]");
      if (b) b.disabled = studio.instruction.trim().length < 3;
    }
  });
  el.addEventListener("click", async (e) => {
    const t = e.target;
    const hit = (s) => t.closest(s);
    if (hit("[data-vs-open]")) {
      studio.step = "describe";
      studio.error = "";
      studio.gender = state.gender || "female";
      renderStudio();
      el.querySelector("#vs-text")?.focus();
    } else if (hit("[data-vs-cancel]")) {
      studio.step = "idle";
      renderStudio();
    } else if (hit("[data-vs-gender]")) {
      studio.gender = hit("[data-vs-gender]").dataset.vsGender;
      renderStudio();
    } else if (hit("[data-vs-accent]")) {
      studio.accent = hit("[data-vs-accent]").dataset.vsAccent;
      renderStudio();
    } else if (hit("[data-vs-make]")) {
      if (studio.text.trim().length < 8) return fail("describe", { message: "Describe the voice in a sentence: age, how it sounds, the accent." });
      studio.before = state.voice;
      busy("making");
      try {
        const v = await api.designVoice({ label: ($("#p-name").value.trim() || "My voice").slice(0, 40), description: studio.text, gender: studio.gender, accent: studio.accent });
        await loadVoices({ force: true });
        studio.made = v.id;
        clearInterval(ticker);
        studio.step = "preview";
        setVoice(v.id);
        renderStudio();
        voice.toggle(v.id);                // hear it straight away
      } catch (err) {
        fail("describe", err);
      }
    } else if (hit("[data-vs-keep]")) {
      try {
        await api.keepVoice(studio.made);
        await saveVoiceToPersona(studio.made);
        await loadVoices({ force: true });
        studio.step = "idle";
        setVoice(studio.made);
        renderStudio();
        toast(id ? "Kept, and saved to this persona." : "Kept. It's in your voices; save the persona to use it here.");
      } catch (err) {
        fail("preview", err);
      }
    } else if (hit("[data-vs-again]")) {
      voice.stop();
      await api.deleteVoice(studio.made).catch(() => {});
      await loadVoices({ force: true });
      setVoice(studio.before || "auto");
      studio.step = "describe";
      renderStudio();
    } else if (hit("[data-vs-quick]")) {
      studio.instruction = hit("[data-vs-quick]").dataset.vsQuick;
      renderStudio();
    } else if (hit("[data-vs-adjust]")) {
      studio.before = state.voice;
      busy("adjusting");
      try {
        const v = await api.adjustVoice(studio.before, studio.instruction.trim());
        await loadVoices({ force: true });
        studio.made = v.id;
        studio.side = "after";
        clearInterval(ticker);
        studio.step = "compare";
        setVoice(v.id);
        renderStudio();
        voice.toggle(v.id);
      } catch (err) {
        fail("idle", err);
      }
    } else if (hit("[data-vs-side]")) {
      studio.side = hit("[data-vs-side]").dataset.vsSide;
      voice.stop();
      setVoice(studio.side === "after" ? studio.made : studio.before);
      renderStudio();
      voice.toggle(state.voice);
    } else if (hit("[data-vs-keepadj]")) {
      try {
        await api.keepVoice(studio.made);       // takes over from the old one, which is deleted
        if (id) start.voice = studio.made;
        await loadVoices({ force: true });
        studio.step = "idle";
        studio.instruction = "";
        setVoice(studio.made);
        renderStudio();
        toast("Kept the new one.");
      } catch (err) {
        fail("compare", err);
      }
    } else if (hit("[data-vs-undo]")) {
      voice.stop();
      await api.deleteVoice(studio.made).catch(() => {});
      await loadVoices({ force: true });
      studio.step = "idle";
      setVoice(studio.before);
      renderStudio();
    } else if (hit("[data-vs-manage]")) {
      yourVoicesSheet({
        onChange: (gone) => {
          if (state.voice === gone) setVoice("auto");
          renderStudio();
        },
      });
    } else if (hit("[data-vs-delete]")) {
      const v = session.custom(state.voice);
      if (!v || !(await confirmSheet({ title: `Delete ${v.label}?`, message: "Personas and setups that use it switch to a studio voice. Pods already made keep their audio.", confirm: "Delete", danger: true }))) return;
      try {
        voice.stop();
        await api.deleteVoice(v.id);
        if (id) start.voice = "auto";
        await loadVoices({ force: true });
        setVoice("auto");
        renderStudio();
      } catch (err) {
        fail("idle", err);
      }
    }
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    $("[data-error]").textContent = "";
    try {
      const body = readPersona(form);
      if (id) await api.update("personas", id, body);
      else await api.create("personas", body);
      toast(id ? "Saved." : `${body.name} is in your personas.`);
      navigate("/personas");
    } catch (err) {
      $("[data-error]").textContent = err.message;
    }
  });

  renderVoices();
  renderStage();
  renderFaceActs();
  renderStudio();
  return { unmount() { dead = true; clearInterval(ticker); voice.dispose(); offHead(); } };
}

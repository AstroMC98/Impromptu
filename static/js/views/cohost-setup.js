// /cohost — set up a live call with an AI co-host. You say what you'll talk about; the
// rest is a sentence on the stage card ("A 10-minute call in English with Zoe Park, who
// will banter with you…") whose words are the settings, each opening its control in a
// sheet (the same pattern as the New pod screen, views/create.js). Setups ("Make it
// like") fill the sentence at once: last time, or ones you kept (/api/callsetups).
// "Start the call" opens the mic (inside the click) and spends the credits.
import { api } from "../api.js";
import { facts, openCastSheet, shape } from "../cast.js";
import { micSupported, startCallAudio, takeHandoff } from "../cohost/audio.js";
import { material } from "../components.js";
import { html, setHtml } from "../html.js";
import { icon, KIND_ICON } from "../icons.js";
import { introRow, lengthChip } from "../pod-options.js";
import { navigate } from "../router.js";
import { mountRules } from "../rules.js";
import { mountLanguage } from "../language.js";
import { loginPath, session } from "../session.js";
import { applyAccent } from "../theme.js";
import { confirmSheet, openSheet } from "../ui.js";
import { store as local, toast } from "../util.js";
import { loadVoices } from "../voices.js";
import { appHeader, bindHeader } from "./library.js";

const LENGTHS = [5, 10, 15];
const BLANK = { name: "", voice: "auto", persona: "", gender: "", likes: "", specialties: "", skills: "", context: "" };
const hostOf = (h) => Object.fromEntries(Object.keys(BLANK).map((k) => [k, h?.[k] ?? BLANK[k]]));
const PANEL_TITLE = {
  min: "How long?", who: "Your co-host", mode: "How should they play it?", lang: "Language", mem: "Memory",
  rules: "Hard rules", vis: "Who can hear the episode?", more: "Intro and your name",
};
// How each way of playing it reads in the sentence: "…who will banter with you".
const PLAYS = {
  banter: "banter with you", interview: "interview you", talkshow: "host you on a talk show", debate: "debate you",
  roleplay: "play a part in your scene", educate: "teach you",
};
const VISIBILITY = [
  ["private", "Private", "lock", "Only you, plus connections you pick."],
  ["connections", "Connections", "people", "All your connections can listen."],
  ["public", "Public", "globe", "Anyone can listen, free, and it's on Discover."],
];

export async function cohostSetupView(root, { query } = {}) {
  if (!session.signedIn) {
    navigate(loginPath("/cohost"), { replace: true });
    return null;
  }
  await session.refresh();
  await loadVoices();
  const modes = session.options.cohost_modes || [];
  const presets = session.options.persona_presets || [];
  const saved = local.get("gp_cohost", {});
  const state = {
    host: hostOf(saved.host || presets.find((p) => p.id === "comedian") || presets[0]),
    mode: modes.some((m) => m.id === saved.mode) ? saved.mode : "banter",
    minutes: LENGTHS.includes(saved.minutes) ? saved.minutes : 10,
    visibility: saved.visibility || "private",
    sharedWith: [],
    useIntro: true,      // open with your saved show intro, if you have one
    useMemory: Boolean(saved.useMemory),   // this call only: hand over what's remembered, propose more after
    attachments: [],     // { name, kind, text }
    busy: "",
    // Long notes are sent ahead so the co-host's brief of them is ready by the call.
    brief: { notes: "", status: "" },   // status: reading | ready | failed
    like: "",            // what the sentence was made like: "last" | "setup:<id>" | ""
    likeCfg: "",         // that setup as it was brought in, to tell when it has been edited
  };
  const inlineMax = session.options.cohost_source_chars || 20000;
  const notesMax = session.options.cohost_notes_max_chars || 400000;
  const data = { personas: [], connections: [], intro: null, setups: [] };

  const el = document.createElement("div");
  el.className = "create-page cohost-setup";
  setHtml(el, html`
    ${appHeader({ search: false, nav: false })}
    <main class="create">
      <div class="create-title">
        <h1 class="two">Co-host live.<span class="ask">Talk it through, out loud.</span></h1>
        <p class="muted">You talk, and an AI co-host banters, asks or argues back in real time. Hang up, and it's an episode.</p>
      </div>
      <div data-free></div>

      <section class="card about-box" aria-labelledby="topic-label">
        <label id="topic-label" for="topic" class="card-label">What are you two talking about?</label>
        <textarea id="topic" class="field area" maxlength="2000" placeholder="Is sourdough worth the hassle? Or: the best and worst calls of last night's game."></textarea>
        <details class="notes-box" data-notes-box>
          <summary>Notes for your co-host <span class="faint small">optional</span></summary>
          <label class="sr-only" for="notes">Notes for your co-host</label>
          <textarea id="notes" class="field area" placeholder="Facts, an article, your outline. Your co-host draws on it; it isn't read out."></textarea>
          <div class="attach-chips" data-chips></div>
          <div class="row gap tools">
            <button type="button" class="btn quiet grow" data-pick>${icon("file", 16)}File</button>
            <button type="button" class="btn quiet grow" data-link-toggle>${icon("link", 16)}Link</button>
            <input type="file" data-file multiple hidden accept="${(session.options.file_types || []).join(",")}">
          </div>
          <form class="link-form row gap" data-link-form hidden>
            <label class="sr-only" for="notes-url">Link to a page or PDF</label>
            <input id="notes-url" class="field" type="url" inputmode="url" placeholder="https://…">
            <button class="btn quiet" type="submit">Fetch</button>
          </form>
          <p class="meta" data-meta aria-live="polite"></p>
        </details>
      </section>

      <p class="field-label like-label" id="like-label" data-like-label hidden>Make it like</p>
      <div class="like-row" role="group" aria-labelledby="like-label" data-like></div>

      <!-- every setting's control, out of sight until its word is tapped (openPanel) -->
      <div data-panels hidden>
        <section class="set-panel" data-panel="who"><div class="ptile-grid host-tiles one" data-host-box></div></section>
        <section class="set-panel" data-panel="mode">
          <div class="open-grid" role="radiogroup" aria-label="How your co-host plays it" data-modes></div>
          <p class="faint small">You can switch during the call.</p>
        </section>
        ${session.options.memory ? html`<section class="set-panel" data-panel="mem"><div data-memory></div></section>` : ""}
        <section class="set-panel" data-panel="rules"><div class="rules" data-rules></div></section>
        <section class="set-panel" data-panel="min"><div class="len-chips" role="group" aria-label="Length" data-lengths></div></section>
        <section class="set-panel" data-panel="vis">
          <div class="radio-cards" role="radiogroup" aria-label="Who can hear the episode" data-visibility></div>
          <div data-share-with></div>
        </section>
        <section class="set-panel" data-panel="lang"><div data-language></div></section>
        <section class="set-panel" data-panel="more">
          <p class="field-label">Intro</p>
          <div data-intro></div>
          <label class="field-label" for="your-name">Your name on the show</label>
          <input id="your-name" class="field" maxlength="40" value="${saved.yourName || session.me.name.split(" ")[0]}">
        </section>
      </div>

      <aside class="create-side" aria-label="Your call">
        <div class="intro-stage stage cstage sent-card" data-stage aria-live="polite"></div>
        <div class="sent-links">
          <button type="button" class="btn link" data-open="more">Intro and your name</button>
          <button type="button" class="btn link" data-setups>Keep as a setup</button>
        </div>
        <p class="error" role="alert" data-error></p>
        <div class="go-bar">
          <p class="cost" data-cost></p>
          <button class="btn white big block go" type="button" data-go>${icon("mic", 20, 2.2)}Start the call</button>
          <p class="faint small go-hint">${icon("headphones", 14)} Best with headphones</p>
        </div>
      </aside>
    </main>`);
  root.append(el);
  const offHead = bindHeader(el);
  // A control may be in the page or, while its sheet is open, in the sheet: remember where each is.
  const found = new Map();
  const $ = (s) => {
    let n = found.get(s);
    if (!n?.isConnected) {
      n = el.querySelector(s) || document.querySelector(`.set-sheet ${s}`);
      if (n) found.set(s, n);
    }
    return n;
  };
  const panels = Object.fromEntries([...el.querySelectorAll("[data-panel]")].map((n) => [n.dataset.panel, n]));
  let painted = false;
  const rules = mountRules($("[data-rules]"), saved.rules, { onChange: () => painted && renderStage() });
  const lang = mountLanguage($("[data-language]"), { value: saved.language || "English" });
  lang.onChange = () => renderStage();
  // Roleplay asks for a scene and Educate for something to learn, not a topic.
  const TOPIC = {
    label: "What are you two talking about?",
    hint: "Is sourdough worth the hassle? Or: the best and worst calls of last night's game.",
    missing: "Say what you'll talk about, even just a few words.",
  };
  const SCENE = {
    label: "Set the scene",
    hint: "A job interview at a design studio. You're the hiring manager, I'm the candidate, and you're hard to impress.",
    missing: "Set the scene: where you are and who plays whom.",
  };
  const LESSON = {
    label: "What do you want to learn?",
    hint: "How mortgages work. I'm buying my first flat and I know nothing about interest rates.",
    missing: "Say what you want to learn, even just a few words.",
  };
  const GUEST = {
    label: "What are you on the show to talk about?",
    hint: "I just ran my first marathon. Or: I'm launching an app that turns blog posts into podcasts.",
    missing: "Say what you're on the show to talk about, even just a few words.",
  };
  const wording = () => ({ roleplay: SCENE, educate: LESSON, talkshow: GUEST })[state.mode] || TOPIC;
  let remembered = null;     // kept memories, once fetched
  const renderMemory = () => {
    if (!$("[data-memory]")) return;      // memory isn't switched on for this server
    const name = state.host.name || "Your co-host";
    const key = (state.host.name || "").trim().replace(/\s+/g, " ").toLowerCase();
    const n = remembered ? remembered.filter((m) => m.scope === "shared" || m.host_key === key).length : 0;
    const knows = !remembered ? "" : n ? `${name} has ${n} thing${n === 1 ? "" : "s"} to draw on.` : `${name} doesn't know anything about you yet.`;
    setHtml($("[data-memory]"), html`
      <button type="button" role="switch" class="radio-card research-card" data-toggle-memory aria-checked="${state.useMemory ? "true" : "false"}">
        <span class="radio-dot" aria-hidden="true"></span>
        <span class="radio-text"><span class="radio-title">${icon("heart", 16)} Use memory on this call</span>
          <span class="radio-desc">${name} brings what they remember about you, and suggests new things to remember afterwards.
            Nothing is kept until you approve it. ${knows}</span></span>
      </button>
      <div class="row gap wrap mem-links">
        <a class="btn link mem-link" href="/memory" data-link>See what's remembered</a>
        ${state.host.name ? html`<a class="btn link mem-link" href="/notebook?host=${encodeURIComponent(state.host.name)}" data-link>${name}'s notebook</a>` : ""}
      </div>`);
  };
  const renderTopic = () => {
    $("#topic-label").textContent = wording().label;
    $("#topic").placeholder = wording().hint;
  };
  // ---- setups: the whole sentence, kept or brought in ---------------------------------

  /** Everything on the screen but the topic and the notes, as /api/callsetups keeps it. */
  const config = () => ({
    host: { ...state.host, context: "" }, mode: state.mode, minutes: state.minutes, language: lang.value || "English",
    use_memory: state.useMemory, hard_rules: rules.get(), visibility: state.visibility,
  });
  let lastTime = "";
  const applyConfig = (c) => {
    state.host = hostOf(c.host);
    state.mode = modes.some((m) => m.id === c.mode) ? c.mode : "banter";
    state.minutes = LENGTHS.includes(c.minutes) ? c.minutes : 10;
    lang.set(c.language || "English");
    state.useMemory = Boolean(c.use_memory);
    state.visibility = c.visibility || "private";
    rules.set(c.hard_rules || []);
    renderTopic();
    renderModes();
    renderLengths();
    renderVisibility();
    renderHost();
    tint();
  };
  const madeLike = (key) => {
    state.like = key;
    state.likeCfg = JSON.stringify(config());
    renderLike();
  };
  const renderLike = () => {
    const edited = state.like && state.likeCfg !== JSON.stringify(config());
    const chip = (key, label) => html`<button type="button" class="chip" data-like-pick="${key}"
      aria-pressed="${String(state.like === key)}">${label}${state.like === key && edited ? ", edited" : ""}</button>`;
    $("[data-like-label]").hidden = !lastTime && !data.setups.length;
    setHtml($("[data-like]"), html`${lastTime ? chip("last", "Last time") : ""}${data.setups.map((s) => chip(`setup:${s.id}`, s.name))}`);
  };

  // The call before it starts, as a sentence: who with, how they'll play it, and the rest.
  // Each highlighted word is a setting, and opens it.
  const renderStage = () => {
    renderLike();
    const m = mode();
    const you = ($("#your-name")?.value || session.me.name).trim().split(/\s+/)[0] || "You";
    const topic = $("#topic").value.trim();
    const nRules = rules.get().length;
    const shared = state.sharedWith.length;
    const heard = state.visibility === "public" ? "everyone" : state.visibility === "connections" ? "your connections"
      : shared ? `you and ${shared} connection${shared === 1 ? "" : "s"}` : "only you";
    const tok = (panel, text) => html`<span role="button" tabindex="0" class="sent-tok" data-open="${panel}">${text}</span>`;
    const box = $("[data-stage]");
    applyAccent(box, m?.accent || "#B8336A");
    setHtml(box, html`
      ${material()}
      <span class="intro-air"><i aria-hidden="true"></i>Your call</span>
      <div class="cstage-top">
        <div class="cstage-pair">${shape(you, 46)}${shape(state.host.name || "Your co-host", 46, state.host)}</div>
        <span class="col grow"><strong class="pstage-name ${topic ? "" : "dim"}">${topic ? (topic.length > 90 ? `${topic.slice(0, 88).trimEnd()}…` : topic) : wording().label}</strong></span>
      </div>
      <p class="sentence">A ${tok("min", `${state.minutes}-minute`)} call in ${tok("lang", lang.value || "English")} with
        ${tok("who", state.host.name || "your co-host")}, who will ${tok("mode", PLAYS[state.mode] || (m?.label || "talk").toLowerCase())}${
        session.options.memory ? html`, ${tok("mem", state.useMemory ? "remembering what you've told them" : "starting fresh")}` : ""}.
        It follows ${tok("rules", nRules ? `${nRules} hard rule${nRules === 1 ? "" : "s"}` : "no hard rules")}
        and ${tok("vis", heard)} can hear the episode.</p>`);
  };

  // A word's control, in a sheet: the page's own panel, lifted in and put back.
  let open = null;
  const openPanel = (key) => {
    const panel = panels[key];
    if (!panel || open) return;
    const body = document.createElement("div");
    body.className = "set-sheet";
    body.append(panel);
    const done = document.createElement("button");
    done.type = "button";
    done.className = "btn white big block";
    done.dataset.close = "";
    done.textContent = "Done";
    body.append(done);
    body.addEventListener("click", onClick);
    const sheet = openSheet({
      title: PANEL_TITLE[key], body,
      onClose: () => {
        open = null;
        renderStage();
        setTimeout(() => { if (panel.parentNode === body) $("[data-panels]").append(panel); }, 320);
      },
    });
    open = { key, sheet };
  };
  const shut = () => open?.sheet.close();

  function setupsSheet() {
    const body = document.createElement("div");
    body.className = "stack";
    const draw = () => setHtml(body, html`
      <form class="stack" data-keep>
        <label class="field-label" for="setup-name">Keep what's on screen as</label>
        <input id="setup-name" class="field" maxlength="40" required placeholder="Friday debate with the Professor">
        <p class="faint small">It keeps your co-host, how they play it, the length, language, memory, hard rules and who can hear it. The topic and notes stay out.</p>
        <p class="error" role="alert" data-error></p>
        <button class="btn white big block" type="submit">Keep setup</button>
      </form>
      ${data.setups.length ? html`<p class="field-label">Your setups</p>
        <ul class="setup-list">${data.setups.map((s) => html`<li><span>${s.name}</span>
          <button type="button" class="btn link danger-text" data-drop="${s.id}">Delete</button></li>`)}</ul>` : ""}`);
    draw();
    const sheet = openSheet({ title: "Setups", body });
    body.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const kept = await api.create("callsetups", { name: body.querySelector("#setup-name").value.trim(), ...config() });
        data.setups.push(kept);
        madeLike(`setup:${kept.id}`);
        sheet.close();
        toast(`${kept.name} is in your setups.`);
      } catch (err) {
        body.querySelector("[data-error]").textContent = err.message;
      }
    });
    body.addEventListener("click", async (e) => {
      const drop = e.target.closest("[data-drop]");
      const s = drop && data.setups.find((x) => x.id === drop.dataset.drop);
      if (!s || !(await confirmSheet({ title: `Delete ${s.name}?`, message: "Episodes you made with it aren't affected.", confirm: "Delete", danger: true }))) return;
      try {
        await api.remove("callsetups", s.id);
        data.setups = data.setups.filter((x) => x.id !== s.id);
        if (state.like === `setup:${s.id}`) state.like = "";
        draw();
        renderLike();
      } catch (err) {
        toast(err.message);
      }
    });
  }
  const notes = $("#notes");

  // ---- rendering ---------------------------------------------------------------------

  const mode = () => modes.find((m) => m.id === state.mode) || modes[0];
  const tint = () => applyAccent(document.documentElement, mode()?.accent || "#B8336A");
  const renderFree = () => {
    const cost = session.cost(state.minutes);
    setHtml($("[data-free]"), session.credits >= cost ? "" : html`
      <div class="free-note">${icon("coin", 18)}<span>
        ${session.credits ? html`<strong>You have ${session.credits} credits.</strong> This call needs ${cost}. Pick a shorter length, or ask an admin for more.`
          : html`<strong>Free account.</strong> Co-hosting uses credits (${session.options.credits_per_minute} per minute of call time). Ask an admin for demo credits.`}
      </span></div>`);
  };
  const renderHost = () => {
    const h = state.host;
    setHtml($("[data-host-box]"), html`
      <button type="button" class="ptile" data-host aria-label="Change your co-host${h.name ? `: ${h.name}` : ""}">
        ${shape(h.name || "Your co-host", 44, h)}
        <span class="ptile-text"><strong>${h.name || "Your co-host"}</strong>
          <span class="ptile-say">${h.persona || "Warm, quick-witted and curious about everything."}</span>
          <span class="ptile-facts">${facts(h)}${h.context ? " · private notes" : ""}</span></span>
        <span class="ptile-edit" aria-hidden="true">${icon("edit", 16)}</span>
      </button>`);
    renderMemory();
    renderStage();
  };
  const renderModes = () => setHtml($("[data-modes]"), html`${modes.map((m) => html`
    <button type="button" role="radio" class="open-tile" data-mode="${m.id}" aria-checked="${state.mode === m.id ? "true" : "false"}" style="--k:${m.accent}">
      <span class="open-dot" aria-hidden="true"></span>
      <strong>${m.label}</strong>
      <span class="open-blurb">${m.blurb}</span>
    </button>`)}`);
  const renderLengths = () => {
    setHtml($("[data-lengths]"), html`${LENGTHS.map((m) => html`
      ${lengthChip(m, state.minutes === m)}`)}`);
    renderCost();
    renderStage();
  };
  const renderVisibility = () => {
    setHtml($("[data-visibility]"), html`${VISIBILITY.map(([id, title, ic, desc]) => html`
      <button type="button" role="radio" class="radio-card" data-vis="${id}" aria-checked="${state.visibility === id}">
        <span class="radio-dot" aria-hidden="true"></span>
        <span class="radio-text"><span class="radio-title">${icon(ic, 16)} ${title}</span><span class="radio-desc">${desc}</span></span>
      </button>`)}`);
    setHtml($("[data-share-with]"), state.visibility !== "private" || !data.connections.length ? "" : html`
      <p class="field-label share-label">Also share with</p>
      <div class="chips">${data.connections.map((c) => html`
        <button type="button" class="chip" data-share="${c.uid}" aria-pressed="${state.sharedWith.includes(c.uid)}">${c.name}</button>`)}</div>`);
    renderStage();
  };
  const renderIntro = () => setHtml($("[data-intro]"), introRow(data.intro, state.useIntro, { cohost: true }));
  const renderCost = () => {
    const cost = session.cost(state.minutes);
    const enough = session.credits >= cost;
    $("[data-cost]").textContent = `Uses up to ${cost} credit${cost === 1 ? "" : "s"}; unused minutes come back · you have ${session.credits}`;
    $("[data-cost]").classList.toggle("short", !enough);
    $("[data-go]").disabled = !enough;
    renderFree();
  };
  const renderChips = () => {
    setHtml($("[data-chips]"), html`${state.attachments.map((a, i) => html`
      <span class="attach-chip">${icon(KIND_ICON[a.kind] || "file", 14)}<span class="ellipsis">${a.name}</span>
        <button type="button" data-remove="${i}" aria-label="Remove ${a.name}">${icon("close", 14, 2.2)}</button></span>`)}`);
    updateMeta();
    briefSoon(300);
  };
  const collectNotes = () => [notes.value.trim(), ...state.attachments.map((a) => `--- ${a.name} ---\n${a.text}`)]
    .filter(Boolean).join("\n\n");
  const updateMeta = () => {
    const all = collectNotes();
    const n = all.length;
    const count = (x) => x.toLocaleString();
    let text = state.busy;
    if (!text && n && n <= inlineMax) text = `${count(n)} characters of notes`;
    else if (!text && n) {
      const status = state.brief.notes === all ? state.brief.status : "";
      text = `${count(n)} characters. ${status === "ready" ? "Your co-host has the gist and looks up the details as you talk."
        : status === "failed" ? `Your co-host reads the first ${count(inlineMax)} and looks up the rest as you talk.`
          : "Your co-host is reading them…"}`;
      if (n > notesMax) text += ` Only the first ${count(notesMax)} are used.`;
    }
    $("[data-meta]").textContent = text;
  };
  // Long notes go to the server as soon as they settle, so the brief is written while
  // you finish setting up; starting the call picks up the same brief.
  let briefTimer = 0;
  const briefSoon = (ms) => {
    clearTimeout(briefTimer);
    briefTimer = setTimeout(requestBrief, ms);
  };
  const requestBrief = async () => {
    const all = collectNotes();
    if (all.length <= inlineMax || all === state.brief.notes) return;
    state.brief = { notes: all, status: "reading" };
    updateMeta();
    let status = "failed";
    try {
      status = (await api.cohostNotes(all.slice(0, notesMax))).brief ? "ready" : "failed";
    } catch { /* the call reads the first part instead */ }
    if (state.brief.notes === all) state.brief.status = status;
    updateMeta();
  };
  const setError = (msg) => { $("[data-error]").textContent = msg || ""; };

  // ---- events ----------------------------------------------------------------------------

  function onClick(e) {
    const t = e.target;
    const like = t.closest("[data-like-pick]");
    if (t.closest("[data-open]")) openPanel(t.closest("[data-open]").dataset.open);
    else if (like) {
      const key = like.dataset.likePick;
      const cfg = key === "last" ? JSON.parse(lastTime) : data.setups.find((s) => `setup:${s.id}` === key);
      if (cfg) {
        applyConfig(cfg);
        madeLike(key);
      }
    } else if (t.closest("[data-setups]")) setupsSheet();
    else if (t.closest("[data-host]")) editHost();
    else if (t.closest("[data-mode]")) {
      state.mode = t.closest("[data-mode]").dataset.mode;
      renderTopic();
      renderModes();
      tint();
      renderStage();
      shut();
    } else if (t.closest("[data-toggle-memory]")) {
      state.useMemory = !state.useMemory;
      renderMemory();
      renderStage();
    } else if (t.closest("[data-min]")) {
      state.minutes = Number(t.closest("[data-min]").dataset.min);
      renderLengths();
      shut();
    } else if (t.closest("[data-vis]")) {
      state.visibility = t.closest("[data-vis]").dataset.vis;
      renderVisibility();
    } else if (t.closest("[data-share]")) {
      const uid = t.closest("[data-share]").dataset.share;
      state.sharedWith = state.sharedWith.includes(uid) ? state.sharedWith.filter((u) => u !== uid) : [...state.sharedWith, uid];
      renderVisibility();
    } else if (t.closest("[data-use-intro]")) {
      state.useIntro = !state.useIntro;
      renderIntro();
    } else if (t.closest("[data-pick]")) {
      $("[data-file]").click();
    } else if (t.closest("[data-link-toggle]")) {
      const f = $("[data-link-form]");
      f.hidden = !f.hidden;
      if (!f.hidden) f.querySelector("input").focus();
    } else if (t.closest("[data-remove]")) {
      state.attachments.splice(Number(t.closest("[data-remove]").dataset.remove), 1);
      renderChips();
    } else if (t.closest("[data-go]")) {
      start(t.closest("[data-go]"));
    }
  }
  el.addEventListener("click", onClick);
  // a word of the sentence is a button: Enter and Space open it
  el.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && e.target.matches?.(".sent-tok")) {
      e.preventDefault();
      openPanel(e.target.dataset.open);
    }
  });
  const addNotes = async (fd, busy) => {
    state.busy = busy;
    updateMeta();
    try {
      const res = await api.extract(fd);
      for (const s of res.sources) state.attachments.push({ name: s.name, kind: s.kind, text: s.text });
      state.busy = "";
      renderChips();
      return true;
    } catch (err) {
      state.busy = "";
      updateMeta();
      setError(err.message);
      return false;
    }
  };
  $("[data-file]").addEventListener("change", async (e) => {
    const files = [...e.target.files];
    e.target.value = "";
    if (!files.length) return;
    const fd = new FormData();
    for (const f of files) fd.append("files", f);
    setError("");
    await addNotes(fd, `Reading ${files.length === 1 ? files[0].name : `${files.length} files`}…`);
  });
  $("[data-link-form]").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = e.currentTarget.querySelector("input");
    if (!input.value.trim()) return;
    const fd = new FormData();
    fd.append("url", input.value.trim());
    setError("");
    if (await addNotes(fd, "Fetching the page…")) {
      input.value = "";
      e.currentTarget.hidden = true;
    }
  });
  notes.addEventListener("input", () => {
    updateMeta();
    briefSoon(1500);
  });
  $("#topic").addEventListener("input", renderStage);
  $("#your-name").addEventListener("input", renderStage);

  function editHost() {
    openCastSheet({
      title: "Your co-host", host: state.host, personas: data.personas, where: "cohost",
      onDone: (next) => {
        state.host = hostOf(next);
        renderHost();
      },
    });
  }

  // ---- start the call ----------------------------------------------------------------------

  async function start(btn) {
    setError("");
    const topic = $("#topic").value.trim();
    if (!topic) return setError(wording().missing);
    if (!session.options.api_key_set) return setError("GEMINI_API_KEY isn't set on the server, so calls can't start.");
    const yourName = $("#your-name").value.trim();
    const language = lang.value || "English";
    local.set("gp_cohost", {
      host: { ...state.host, context: "" },  // private notes aren't kept in the browser
      mode: state.mode, minutes: state.minutes, visibility: state.visibility, yourName, language,
      rules: rules.get(), useMemory: state.useMemory,
    });
    btn.disabled = true;
    let mic;
    try {
      mic = await startCallAudio();          // inside the click: the mic and audio unlock
    } catch (err) {
      setError(err.message);
      btn.disabled = false;
      return;
    }
    try {
      const res = await api.createCohost({
        request: {
          host: state.host, mode: state.mode, topic, notes: collectNotes().slice(0, notesMax), minutes: state.minutes,
          notes_names: state.attachments.map((a) => a.name).slice(0, 20), your_name: yourName, language,
          hard_rules: rules.get(), use_memory: Boolean(session.options.memory && state.useMemory),
        },
        visibility: state.visibility,
        shared_with: state.visibility === "private" ? state.sharedWith : [],
        use_show_intro: state.useIntro,
      });
      if (res.trimmed) toast(`Your notes were long, so your co-host uses the first ${notesMax.toLocaleString()} characters.`);
      session.refresh();
      navigate(`/cohost/${res.id}`);
    } catch (err) {
      takeHandoff();
      mic.close();
      if (err.status === 401) return navigate(loginPath("/cohost"));
      setError(err.message);
      btn.disabled = false;
      session.refresh().then(renderCost);
    }
  }

  // ---- first paint ----------------------------------------------------------------------------

  if (!micSupported()) {
    setError(window.isSecureContext ? "This browser can't stream the mic. Try a recent Chrome, Safari or Firefox."
      : "Co-hosting needs the mic, which needs a secure connection (https).");
  }
  renderHost();
  renderModes();
  renderLengths();
  renderVisibility();
  renderIntro();
  renderChips();
  tint();
  painted = true;
  if (saved.mode) {              // you've made a call before: this is that setup
    lastTime = JSON.stringify(config());
    madeLike("last");
  }
  const [personas, setups, conns, intro] = await Promise.all([
    api.list("personas").catch(() => ({ items: [] })),
    api.list("callsetups").catch(() => ({ items: [] })),
    api.connections().catch(() => ({ connected: [] })),
    api.showIntro().catch(() => ({ intro: null })),
  ]);
  data.personas = personas.items;
  data.setups = setups.items || [];
  data.connections = conns.connected;
  data.intro = intro.intro;
  renderVisibility();
  renderIntro();
  renderTopic();
  renderMemory();
  if (session.options.memory) api.memories().then((d) => { remembered = d.kept || []; renderMemory(); }).catch(() => {});
  $("#topic").focus();
  // The palette's "Co-host about: …" arrives as /cohost?topic=; it fills an empty topic only.
  const topicFromRoute = query?.get?.("topic");
  if (topicFromRoute && !$("#topic").value.trim()) {
    $("#topic").value = topicFromRoute;
    $("#topic").dispatchEvent(new Event("input", { bubbles: true }));
  }
  return { unmount() { shut(); offHead(); } };
}

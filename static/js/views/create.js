// /new — set up a pod. You say what it's about; the rest is a sentence on the stage card
// ("A 10-minute Girl gossip pod in English, with two hosts the show picks…") whose words
// are the settings. A word opens its control in a sheet: the same vibe tiles, cast sheet,
// length rings, rules box as ever, kept in hidden panels and lifted into the sheet.
// Setups ("Make it like") fill the whole sentence at once: last time, the ones you kept
// (/api/setups), or a template. Creating needs credits; going live spends them.
import { openCastSheet, shape } from "../cast.js";
import { material } from "../components.js";
import { coverStyle } from "../cover.js";
import { api } from "../api.js";
import { unlockAudio } from "../audio/context.js";
import { countIn, goStage } from "../golive.js";
import { html, setHtml } from "../html.js";
import { icon, KIND_ICON } from "../icons.js";
import { GENDER_LABEL } from "../personas.js";
import { albumChips, introRow, lengthChip, newAlbumSheet, shareWith, stanceCards, visibilityCards } from "../pod-options.js";
import { navigate } from "../router.js";
import { mountRules } from "../rules.js";
import { mountLanguage } from "../language.js";
import { loginPath, session } from "../session.js";
import { vibeTile } from "../sheets.js";
import { applyAccent, gelFor } from "../theme.js";
import { confirmSheet, openSheet } from "../ui.js";
import { store as local, toast } from "../util.js";
import { loadVoices } from "../voices.js";
import { appHeader, bindHeader, templateCard } from "./library.js";

const LENGTHS = [5, 10, 15];
const BLANK_HOST = { name: "", voice: "auto", persona: "", gender: "", likes: "", specialties: "", skills: "", context: "" };
const hostOf = (h) => ({ ...BLANK_HOST, ...Object.fromEntries(Object.keys(BLANK_HOST).map((k) => [k, h?.[k] ?? BLANK_HOST[k]])) });
// What each word of the sentence opens.
const PANEL_TITLE = {
  min: "How long?", vibe: "Pick a vibe", templates: "Start from a template", lang: "Language", hosts: "Who's hosting?",
  stance: "They talk as", web: "Research", rules: "Hard rules", vis: "Who can listen?", more: "Intro, album and tags",
};

export async function createView(root, { query }) {
  if (!session.signedIn) {
    navigate(loginPath("/new"), { replace: true });
    return null;
  }
  await session.refresh();
  await loadVoices();
  const saved = local.get("gp_create", {});
  const state = {
    text: "",
    attachments: [],          // { name, kind, text }
    pick: { kind: "preset", id: saved.vibe || "gossip" },   // preset | style | template | own
    own: "",
    saveStyle: false,
    hosts: (saved.hosts || [{}, {}]).map(hostOf),
    albums: [],               // album ids this pod goes into
    minutes: LENGTHS.includes(saved.minutes) ? saved.minutes : 10,
    research: Boolean(saved.research),
    cite: saved.cite !== false,                                  // name sources on air (a choice under web search)
    stance: saved.stance === "regular" ? "regular" : "expert",   // how the hosts talk about the subject
    language: saved.language || "English",
    visibility: saved.visibility || "private",
    sharedWith: [],
    useIntro: true,
    busy: "",
    like: "",                 // what the sentence was made like: "last" | "setup:<id>" | "template" | ""
    likeCfg: "",              // that setup as it was brought in, to tell when it has been edited
  };
  const data = { personas: [], styles: [], connections: [], albums: [], intro: null, setups: [] };

  const el = document.createElement("div");
  el.className = "create-page";
  setHtml(el, html`
    ${appHeader({ search: false, nav: false })}
    <main class="create">
      <div class="create-title">
        <h1 class="two">New pod.<span class="ask">Start with anything.</span></h1>
        <p class="muted">A topic, a file, a link or a photo. You can add more while it's live.</p>
        <a class="memo-link" href="/memo" data-link>${icon("mic", 16)}Got a rough voice memo? Turn it into a finished episode</a>
      </div>
      <div data-free></div>

      <section class="card about-box" aria-labelledby="about-label">
        <label id="about-label" for="about-text" class="card-label">What's it about?</label>
        <textarea id="about-text" class="field area" placeholder="Genesis, chapters 1 to 3. Or paste an article, meeting notes, last quarter's numbers…"></textarea>
        <div class="attach-chips" data-chips></div>
        <div class="row gap tools">
          <button type="button" class="btn quiet grow" data-pick="file">${icon("file", 16)}File</button>
          <button type="button" class="btn quiet grow" data-link-toggle>${icon("link", 16)}Link</button>
          <button type="button" class="btn quiet grow" data-pick="photo">${icon("photo", 16)}Photo</button>
          <input type="file" data-file="file" multiple hidden accept="${[...(session.options.file_types || []), ...(session.options.image_types || [])].join(",")}">
          <input type="file" data-file="photo" hidden accept="${(session.options.image_types || []).join(",") || "image/*"}">
        </div>
        <form class="link-form row gap" data-link-form hidden>
          <label class="sr-only" for="link-url">Link to a page or PDF</label>
          <input id="link-url" class="field" type="url" inputmode="url" placeholder="https://…">
          <button class="btn quiet" type="submit">Fetch</button>
        </form>
        <p class="meta" data-meta aria-live="polite"></p>
      </section>

      <p class="field-label like-label" id="like-label">Make it like</p>
      <div class="like-row" role="group" aria-labelledby="like-label" data-like></div>

      <!-- every setting's control, out of sight until its word is tapped (openPanel) -->
      <div data-panels hidden>
        <section class="set-panel" data-panel="vibe">
          <div class="vibes" data-vibes role="group" aria-label="Styles"></div>
          <label class="sr-only" for="own-style">Describe your own style</label>
          <input id="own-style" class="field pill-field" maxlength="2000" placeholder="Or describe your own: Bible stories as girl gossip">
          <label class="check-row save-style" data-save-style hidden><input type="checkbox" name="save_style"><span>Save this to my styles</span></label>
        </section>
        <section class="set-panel" data-panel="templates">
          <p class="muted small">A template sets the style, the hosts and the length together.</p>
          <div class="tpl-grid" data-templates></div>
        </section>
        <section class="set-panel" data-panel="hosts">
          <div class="ptile-grid host-tiles" data-hosts></div>
          <button type="button" class="btn link" data-host-count></button>
        </section>
        <section class="set-panel" data-panel="stance">
          <div class="radio-cards" role="radiogroup" aria-label="They talk as" data-stance-cards></div>
        </section>
        <section class="set-panel" data-panel="min">
          <div class="len-chips" role="group" aria-label="Length" data-lengths></div>
        </section>
        <section class="set-panel" data-panel="lang"><div data-language></div></section>
        <section class="set-panel" data-panel="web"><div class="research-panel" data-research></div></section>
        <section class="set-panel" data-panel="rules"><div class="rules" data-rules></div></section>
        <section class="set-panel" data-panel="vis">
          <div class="radio-cards" role="radiogroup" aria-label="Who can listen" data-visibility></div>
          <div data-share-with></div>
        </section>
        <section class="set-panel" data-panel="more">
          <p class="field-label">Intro</p>
          <div data-intro></div>
          <p class="field-label">Album</p>
          <div class="chips" data-albums role="group" aria-label="Albums"></div>
          <label class="field-label" for="tags">Tags</label>
          <input id="tags" class="field pill-field tags-field" maxlength="300" placeholder="Tags, separated by commas: faith, genesis, comedy">
        </section>
      </div>

      <aside class="create-side" aria-label="Your pod">
        <div class="intro-stage stage cstage sent-card" data-preview aria-live="polite" aria-label="Your pod so far"></div>
        <div class="sent-links">
          <button type="button" class="btn link" data-open="more">Intro, album and tags</button>
          <button type="button" class="btn link" data-setups>Keep as a setup</button>
        </div>
        <p class="error" role="alert" data-error></p>
        <div class="go-bar">
          <p class="cost" data-cost></p>
          <button class="btn white big block go" type="button" data-go><span class="rec-dot" aria-hidden="true"></span>Go live</button>
          <button class="btn link" type="button" data-draft>Save for later</button>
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
  let painted = false;       // the rules box and the language picker report changes from their first draw on
  const rules = mountRules($("[data-rules]"), saved.rules, { onChange: () => painted && renderPreview() });
  const lang = mountLanguage($("[data-language]"), { value: state.language });
  lang.onChange = (v) => { state.language = v || "English"; renderPreview(); };
  const textArea = $("#about-text");
  const own = $("#own-style");

  // ---- what the current pick means -------------------------------------------------

  const picked = () => {
    const p = state.pick;
    if (p.kind === "own") return { style: state.own, label: null, accent: null, vibe: null };
    if (p.kind === "template") {
      const t = session.template(p.id);
      return t ? { style: t.style, label: t.label, accent: t.accent, vibe: null } : null;
    }
    if (p.kind === "style") {
      const s = data.styles.find((x) => x.id === p.id);
      return s ? { style: s.prompt, label: s.name, accent: s.accent, vibe: null } : null;
    }
    const preset = session.preset(p.id);
    return preset ? { style: preset.prompt, label: null, accent: preset.accent, vibe: preset.id } : null;
  };
  const tint = () => {
    applyAccent(document.documentElement, picked()?.accent || "#2F6BD0");
    renderPreview();
  };

  // ---- setups: the whole sentence, kept or brought in -----------------------------------

  /** Everything on the screen but the topic, as /api/setups keeps it. */
  const config = () => ({
    pick_kind: state.pick.kind, pick_id: state.pick.id || "", own: state.pick.kind === "own" ? state.own : "",
    hosts: state.hosts.map((h) => ({ ...h, context: "" })),       // private notes stay with the pod
    minutes: state.minutes, language: state.language || "English", research: state.research, cite: state.cite,
    stance: state.stance, hard_rules: rules.get(), visibility: state.visibility,
  });
  const lastTime = saved.minutes ? JSON.stringify({
    pick_kind: "preset", pick_id: saved.vibe || "gossip", own: "", hosts: (saved.hosts || [{}, {}]).map(hostOf),
    minutes: state.minutes, language: state.language, research: state.research, cite: state.cite, stance: state.stance,
    hard_rules: saved.rules || [], visibility: state.visibility,
  }) : "";
  const applyConfig = (c) => {
    const kind = c.pick_kind;
    const known = (kind === "template" && session.template(c.pick_id)) || (kind === "style" && data.styles.some((s) => s.id === c.pick_id))
      || (kind === "preset" && session.preset(c.pick_id)) || (kind === "own" && c.own);
    state.pick = known ? { kind, id: c.pick_id } : { kind: "preset", id: "gossip" };   // a style since deleted falls back
    state.own = known && kind === "own" ? c.own : "";
    own.value = state.own;
    state.hosts = (c.hosts?.length ? c.hosts : [{}, {}]).slice(0, 2).map(hostOf);
    state.minutes = LENGTHS.includes(c.minutes) ? c.minutes : 10;
    state.language = c.language || "English";
    lang.set(state.language);
    state.research = Boolean(c.research);
    state.cite = c.cite !== false;
    state.stance = c.stance === "regular" ? "regular" : "expert";
    state.visibility = c.visibility || "private";
    rules.set(c.hard_rules || []);
    renderTemplates();
    renderVibes();
    renderHosts();
    renderResearch();
    renderStance();
    renderLengths();
    renderVisibility();
    tint();
  };
  const madeLike = (key) => {
    state.like = key;
    state.likeCfg = JSON.stringify(config());
    renderPreview();
  };
  const renderLike = () => {
    const edited = state.like && state.likeCfg !== JSON.stringify(config());
    const chip = (key, label) => html`<button type="button" class="chip" data-like-pick="${key}"
      aria-pressed="${String(state.like === key)}">${label}${state.like === key && edited ? ", edited" : ""}</button>`;
    const tpl = state.pick.kind === "template" ? session.template(state.pick.id) : null;
    setHtml($("[data-like]"), html`
      ${lastTime ? chip("last", "Last time") : ""}
      ${data.setups.map((s) => chip(`setup:${s.id}`, s.name))}
      <button type="button" class="chip" data-open="templates" aria-pressed="${String(Boolean(tpl))}">${tpl ? `Template: ${tpl.label}` : "Templates"}</button>`);
  };

  // ---- the sentence -----------------------------------------------------------------------

  // The pod before it exists, on a small stage lit by the vibe: its title as you type, and
  // the rest of it as a sentence. Each highlighted word is a setting, and opens it.
  let previewKey = "";
  const renderPreview = () => {
    renderLike();
    const p = picked();
    const accent = p?.accent || "#2F6BD0";
    const first = textArea.value.trim().split("\n")[0] || state.attachments[0]?.name || "";
    const title = first.length > 64 ? `${first.slice(0, 62).trimEnd()}…` : first;
    const label = p?.label || (state.pick.kind === "preset" ? session.preset(state.pick.id)?.label : "")
      || (state.pick.kind === "own" ? "custom-style" : "");
    const solo = state.hosts.length === 1;
    const names = state.hosts.map((h) => (session.custom(h.voice)?.kind === "own" ? "you" : h.name)).filter(Boolean);
    const who = names.length === state.hosts.length ? names.join(" and ")
      : names.length ? `${names[0]} and a host the show picks` : solo ? "one host the show picks" : "two hosts the show picks";
    const as = state.stance === "regular" ? (solo ? "a regular person" : "regular people") : (solo ? "an expert" : "experts");
    const web = !state.research ? "sticking to what you give it"
      : state.cite ? "looking things up on the web" : "looking things up without naming sources";
    const nRules = rules.get().length;
    const ruled = nRules ? `${nRules} hard rule${nRules === 1 ? "" : "s"}` : "no hard rules";
    const shared = state.sharedWith.length;
    const heard = state.visibility === "public" ? "everyone" : state.visibility === "connections" ? "your connections"
      : shared ? `you and ${shared} connection${shared === 1 ? "" : "s"}` : "only you";
    const n = collect().length;
    const src = n ? `${n.toLocaleString()} characters to go on` : "Waiting for something to talk about";
    const key = [title, accent, label, who, as, web, ruled, heard, state.minutes, state.language, src].join("|");
    if (key === previewKey) return;
    previewKey = key;
    const tok = (panel, text) => html`<span role="button" tabindex="0" class="sent-tok" data-open="${panel}">${text}</span>`;
    const box = $("[data-preview]");
    applyAccent(box, accent);
    setHtml(box, html`
      ${material()}
      <span class="intro-air"><i aria-hidden="true"></i>Your pod</span>
      <div class="cstage-top">
        <span class="cstage-cover" style="${coverStyle(title || "Your pod", accent)}" aria-hidden="true"></span>
        <span class="col grow"><strong class="pstage-name">${title || "Your pod"}</strong></span>
      </div>
      <p class="sentence">A ${tok("min", `${state.minutes}-minute`)} ${tok("vibe", label)} pod in ${tok("lang", state.language || "English")}, with
        ${tok("hosts", who)} talking as ${tok("stance", as)}, ${tok("web", web)}. It follows ${tok("rules", ruled)}
        and ${tok("vis", heard)} can listen.</p>
      <p class="intro-music">${src}</p>`);
  };

  // A word's control, in a sheet. The panel is the page's own node, so what it shows and what
  // it changes are the page's; it goes back out of sight when the sheet has closed.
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
        renderPreview();
        setTimeout(() => { if (panel.parentNode === body) $("[data-panels]").append(panel); }, 320);   // once it has slid away
      },
    });
    open = { key, sheet };
  };
  const shut = () => open?.sheet.close();

  // ---- rendering ----------------------------------------------------------------------

  const renderFree = () => {
    const cost = session.cost(state.minutes, state.research);
    setHtml($("[data-free]"), session.credits >= cost ? "" : html`
      <div class="free-note">${icon("coin", 18)}<span>
        ${session.credits ? html`<strong>You have ${session.credits} credits.</strong> This pod needs ${cost}. Pick a shorter length, or ask an admin for more.`
          : html`<strong>Free account.</strong> Creating pods uses credits (${session.options.credits_per_minute} per minute). You can still set one up, save personas and styles, and listen to and call in to other pods. Ask an admin for demo credits.`}
      </span></div>`);
  };
  const renderTemplates = () => {
    setHtml($("[data-templates]"), html`${(session.options.templates || []).map((t) =>
      templateCard(t, { selected: state.pick.kind === "template" && state.pick.id === t.id }))}`);
    renderLike();
  };
  const renderVibes = () => {
    const presets = session.options.presets.map((p) => vibeTile(p, state.pick.kind === "preset" && state.pick.id === p.id));
    const mine = data.styles.map((s) => html`
      <button type="button" class="vibe" data-style="${s.id}" aria-pressed="${state.pick.kind === "style" && state.pick.id === s.id}" style="--tile:${s.accent}">
        <span class="vibe-label">${s.name}</span><span class="vibe-mine">Yours</span>
        <span class="vibe-shape" aria-hidden="true"></span>
        ${state.pick.kind === "style" && state.pick.id === s.id ? html`<span class="vibe-check" aria-hidden="true">${icon("check", 14, 3)}</span>` : ""}
      </button>`);
    setHtml($("[data-vibes]"), html`${presets}${mine}`);
    $("[data-save-style]").hidden = state.pick.kind !== "own";
  };
  const renderHosts = () => {
    setHtml($("[data-hosts]"), html`${state.hosts.map((h, i) => html`
      <button type="button" class="ptile" data-host="${i}" aria-label="Cast host ${i + 1}${h.name ? `: ${h.name}` : ""}">
        ${h.name ? shape(h.name, 38, h) : html`<span class="ptile-plus" aria-hidden="true">${icon("sparkle", 18)}</span>`}
        <span class="ptile-text"><strong>${h.name || "The show decides"}</strong>
          <span class="ptile-say">${h.persona || "A host written to fit the topic and the vibe."}</span>
          <span class="ptile-facts">${[h.gender ? GENDER_LABEL[h.gender] : "", h.voice === "auto" ? "Voice picked to fit" : `${h.voice} voice`].filter(Boolean).join(" · ")}${h.context ? " · private notes" : ""}</span></span>
        <span class="ptile-edit" aria-hidden="true">${icon("edit", 16)}</span>
      </button>`)}`);
    $("[data-host-count]").textContent = state.hosts.length === 2 ? "Switch to one host" : "Switch to two hosts";
    renderPreview();
  };
  const renderLengths = () => {
    setHtml($("[data-lengths]"), html`${LENGTHS.map((m) => html`
      ${lengthChip(m, state.minutes === m)}`)}`);
    renderCost();
    renderPreview();
  };
  const renderVisibility = () => {
    setHtml($("[data-visibility]"), visibilityCards(state.visibility));
    setHtml($("[data-share-with]"), shareWith(state.visibility, data.connections, state.sharedWith));
    renderPreview();
  };
  const renderAlbums = () => setHtml($("[data-albums]"), albumChips(data.albums, state.albums));
  const renderIntro = () => setHtml($("[data-intro]"), introRow(data.intro, state.useIntro));
  const renderResearch = () => {
    const extra = session.options.research_credits_per_minute || 0;
    setHtml($("[data-research]"), html`
      <button type="button" role="switch" class="switch-row first" data-toggle-research aria-checked="${state.research ? "true" : "false"}">
        <span class="switch-text"><span class="switch-title">${icon("search", 16)} Search the web</span>
          <span class="switch-desc">${state.research
            ? "On: the hosts look up what this doesn't cover (latest numbers, recent news)."
            : "Off: the hosts stick to what you give them and what's well known."}
            ${extra ? `${state.research ? "Adds" : "Turning it on adds"} ${extra} credit${extra === 1 ? "" : "s"} a minute.` : ""}</span></span>
        <span class="switch" aria-hidden="true"></span>
      </button>
      ${state.research ? html`
      <button type="button" role="switch" class="switch-row sub" data-toggle-cite aria-checked="${state.cite ? "true" : "false"}">
        <span class="switch-text"><span class="switch-title">Name sources on air</span>
          <span class="switch-desc">${state.cite
            ? "On: the hosts say where each fact is from (\"according to...\")."
            : "Off: the hosts use what they find without saying where it's from. The sources are still listed with the pod."}</span></span>
        <span class="switch" aria-hidden="true"></span>
      </button>` : ""}`);
  };
  const renderStance = () => setHtml($("[data-stance-cards]"), stanceCards(state.stance));
  const renderCost = () => {
    const cost = session.cost(state.minutes, state.research);
    const enough = session.credits >= cost;
    $("[data-cost]").textContent = `Uses ${cost} credit${cost === 1 ? "" : "s"} when it goes live · you have ${session.credits}`;
    $("[data-cost]").classList.toggle("short", !enough);
    $("[data-go]").disabled = !enough;
    $("[data-draft]").disabled = !enough;
    renderFree();
  };
  const renderChips = () => {
    setHtml($("[data-chips]"), html`${state.attachments.map((a, i) => html`
      <span class="attach-chip">${icon(KIND_ICON[a.kind] || "file", 14)}<span class="ellipsis">${a.name}</span>
        <button type="button" data-remove="${i}" aria-label="Remove ${a.name}">${icon("close", 14, 2.2)}</button></span>`)}`);
    updateMeta();
  };
  const collect = () => {
    const parts = [];
    const typed = textArea.value.trim();
    if (typed) parts.push(typed);
    for (const a of state.attachments) parts.push(`--- ${a.name} ---\n${a.text}`);
    return parts.join("\n\n");
  };
  const updateMeta = () => {
    const n = collect().length;
    const max = session.options.max_source_chars;
    $("[data-meta]").textContent = state.busy || (!n ? ""
      : n > max ? `${n.toLocaleString()} characters. Only the first ${max.toLocaleString()} will be used.`
        : `${n.toLocaleString()} characters of source material`);
    renderPreview();
  };
  const setError = (msg) => { $("[data-error]").textContent = msg || ""; };

  function setupsSheet() {
    const body = document.createElement("div");
    body.className = "stack";
    const draw = () => setHtml(body, html`
      <form class="stack" data-keep>
        <label class="field-label" for="setup-name">Keep what's on screen as</label>
        <input id="setup-name" class="field" maxlength="40" required placeholder="Sunday news with Bea and Trina">
        <p class="faint small">It keeps the style, hosts, length, language, research, hard rules and who can listen. The topic stays out.</p>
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
        const kept = await api.create("setups", { name: body.querySelector("#setup-name").value.trim(), ...config() });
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
      if (!s || !(await confirmSheet({ title: `Delete ${s.name}?`, message: "Pods you made with it aren't affected.", confirm: "Delete", danger: true }))) return;
      try {
        await api.remove("setups", s.id);
        data.setups = data.setups.filter((x) => x.id !== s.id);
        if (state.like === `setup:${s.id}`) state.like = "";
        draw();
        renderLike();
      } catch (err) {
        toast(err.message);
      }
    });
  }

  const applyTemplate = (id) => {
    const t = session.template(id);
    if (!t) return;
    state.pick = { kind: "template", id };
    state.own = "";
    own.value = "";
    state.hosts = t.hosts.map(hostOf);
    state.minutes = LENGTHS.includes(t.minutes) ? t.minutes : 10;
    renderTemplates();
    renderVibes();
    renderHosts();
    renderLengths();
    tint();
    madeLike("template");
  };

  // ---- sources ------------------------------------------------------------------------

  const addSources = async (fd, busy) => {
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

  // ---- events --------------------------------------------------------------------------

  async function onClick(e) {
    const t = e.target;
    const tpl = t.closest("[data-template]");
    const vibe = t.closest("[data-vibe]");
    const mine = t.closest("[data-style]");
    const like = t.closest("[data-like-pick]");
    if (t.closest("[data-open]")) {
      openPanel(t.closest("[data-open]").dataset.open);
    } else if (like) {
      const key = like.dataset.likePick;
      const cfg = key === "last" ? JSON.parse(lastTime) : data.setups.find((s) => `setup:${s.id}` === key);
      if (cfg) {
        applyConfig(cfg);
        madeLike(key);
      }
    } else if (t.closest("[data-setups]")) {
      setupsSheet();
    } else if (tpl) {
      applyTemplate(tpl.dataset.template);
      shut();
    } else if (vibe || mine) {
      state.pick = vibe ? { kind: "preset", id: vibe.dataset.vibe } : { kind: "style", id: mine.dataset.style };
      state.own = "";
      own.value = "";
      renderTemplates();
      renderVibes();
      tint();
      shut();
    } else if (t.closest("[data-min]")) {
      state.minutes = Number(t.closest("[data-min]").dataset.min);
      renderLengths();
      shut();
    } else if (t.closest("[data-toggle-research]")) {
      state.research = !state.research;
      renderResearch();
      renderCost();
      renderPreview();
    } else if (t.closest("[data-toggle-cite]")) {
      state.cite = !state.cite;
      renderResearch();
      renderPreview();
    } else if (t.closest("[data-stance]")) {
      state.stance = t.closest("[data-stance]").dataset.stance;
      renderStance();
      renderPreview();
      shut();
    } else if (t.closest("[data-host]")) {
      editHost(Number(t.closest("[data-host]").dataset.host));
    } else if (t.closest("[data-host-count]")) {
      state.hosts = state.hosts.length === 2 ? [state.hosts[0]] : [state.hosts[0], hostOf({})];
      renderHosts();
    } else if (t.closest("[data-use-intro]")) {
      state.useIntro = !state.useIntro;
      renderIntro();
    } else if (t.closest("[data-vis]")) {
      state.visibility = t.closest("[data-vis]").dataset.vis;
      renderVisibility();
    } else if (t.closest("[data-share]")) {
      const uid = t.closest("[data-share]").dataset.share;
      state.sharedWith = state.sharedWith.includes(uid) ? state.sharedWith.filter((u) => u !== uid) : [...state.sharedWith, uid];
      renderVisibility();
    } else if (t.closest("[data-album]")) {
      const id = t.closest("[data-album]").dataset.album;
      state.albums = state.albums.includes(id) ? state.albums.filter((a) => a !== id) : [...state.albums, id];
      renderAlbums();
    } else if (t.closest("[data-new-album]")) {
      newAlbum();
    } else if (t.closest("[data-pick]")) {
      el.querySelector(`[data-file="${t.closest("[data-pick]").dataset.pick}"]`).click();
    } else if (t.closest("[data-link-toggle]")) {
      const f = $("[data-link-form]");
      f.hidden = !f.hidden;
      if (!f.hidden) f.querySelector("input").focus();
    } else if (t.closest("[data-remove]")) {
      state.attachments.splice(Number(t.closest("[data-remove]").dataset.remove), 1);
      renderChips();
    } else if (t.closest("[data-go]")) {
      submit(true, t.closest("[data-go]"));
    } else if (t.closest("[data-draft]")) {
      submit(false, t.closest("[data-draft]"));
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
  for (const input of el.querySelectorAll("[data-file]")) {
    input.addEventListener("change", async () => {
      const files = [...input.files];
      input.value = "";
      if (!files.length) return;
      const fd = new FormData();
      for (const f of files) fd.append("files", f);
      setError("");
      await addSources(fd, `Reading ${files.length === 1 ? files[0].name : `${files.length} files`}…`);
    });
  }
  $("[data-link-form]").addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    const input = form.querySelector("input");
    if (!input.value.trim()) return;
    const fd = new FormData();
    fd.append("url", input.value.trim());
    setError("");
    if (await addSources(fd, "Fetching the page…")) {
      input.value = "";
      form.hidden = true;
    }
  });
  textArea.addEventListener("input", updateMeta);
  own.addEventListener("input", () => {
    state.own = own.value.trim();
    if (state.own) state.pick = { kind: "own" };
    else if (state.pick.kind === "own") state.pick = { kind: "preset", id: "gossip" };
    renderTemplates();
    renderVibes();
    tint();
  });

  // ---- hosts and personas -------------------------------------------------------------------

  function editHost(i) {
    openCastSheet({
      title: state.hosts.length === 1 ? "Your host" : `Host ${i + 1}`, host: state.hosts[i], personas: data.personas,
      allowAuto: true, allowSave: true,
      onDone: (next) => {
        state.hosts[i] = hostOf(next);
        renderHosts();
      },
    });
  }

  function newAlbum() {
    newAlbumSheet((album) => {
      data.albums.unshift(album);
      state.albums.push(album.id);
      renderAlbums();
    });
  }

  // ---- go live ------------------------------------------------------------------------------

  async function submit(live, btn) {
    setError("");
    const source = collect();
    if (!source) return setError("Give the hosts something to talk about: type a topic, paste text, or add a file.");
    const pick = picked();
    if (!pick?.style) return setError("Pick a vibe, a template, or describe one.");
    if (live && !session.options.api_key_set) return setError("GEMINI_API_KEY isn't set on the server, so pods can't start.");
    const language = lang.value || "English";
    const request = {
      source, style: pick.style, vibe: pick.vibe, style_label: pick.label, accent: pick.accent,
      hosts: state.hosts, minutes: state.minutes, language, research: state.research,
      stance: state.stance, cite: state.research ? state.cite : true,   // the cite switch only shows with web search on
      hard_rules: rules.get(),
      source_names: state.attachments.map((a) => a.name).slice(0, 20),
    };
    local.set("gp_create", {
      vibe: state.pick.kind === "preset" ? state.pick.id : "gossip",
      hosts: state.hosts.map((h) => ({ ...h, context: "" })),  // private notes aren't kept in the browser
      minutes: state.minutes, language, visibility: state.visibility, research: state.research,
      cite: state.cite, stance: state.stance,
      rules: rules.get(),
    });
    btn.disabled = true;
    if (live) await unlockAudio();  // inside the click, so the pod can start playing on its own
    const start = async () => {
      if (state.pick.kind === "own" && $("input[name=save_style]").checked) {
        await api.create("styles", { name: state.own.slice(0, 40), prompt: state.own, accent: "#2F6BD0" }).catch(() => {});
      }
      return api.createShow({
        request, live, visibility: state.visibility,
        shared_with: state.visibility === "private" ? state.sharedWith : [],
        template: state.pick.kind === "template" ? state.pick.id : null,
        album_ids: state.albums,
        tags: $("#tags").value.split(",").map((t) => t.trim()).filter(Boolean),
        use_show_intro: state.useIntro,
      });
    };
    try {
      // Going live: the button becomes the studio and counts in while the show starts.
      const res = live ? await countIn(btn, start, { gel: gelFor(pick.accent) }) : await start();
      session.refresh();
      if (live) goStage(`/show/${res.id}`);
      else navigate("/");
    } catch (err) {
      if (err.status === 401) return navigate(loginPath("/new"));
      setError(err.message);
      btn.disabled = false;
      session.refresh().then(renderCost);
    }
  }

  // ---- first paint ---------------------------------------------------------------------------

  renderTemplates();
  renderVibes();
  renderHosts();
  renderResearch();
  renderStance();
  renderLengths();
  renderVisibility();
  renderChips();
  tint();
  renderAlbums();
  renderIntro();
  painted = true;
  if (lastTime) madeLike("last");
  const [personas, styles, setups, conns, albums, intro] = await Promise.all([
    api.list("personas").catch(() => ({ items: [] })),
    api.list("styles").catch(() => ({ items: [] })),
    api.list("setups").catch(() => ({ items: [] })),
    api.connections().catch(() => ({ connected: [] })),
    api.albums().catch(() => ({ albums: [] })),
    api.showIntro().catch(() => ({ intro: null })),
  ]);
  data.personas = personas.items;
  data.styles = styles.items;
  data.setups = setups.items || [];
  data.connections = conns.connected;
  data.albums = albums.albums;
  data.intro = intro.intro;
  renderIntro();
  const intoAlbum = query.get("album");
  if (intoAlbum && data.albums.some((a) => a.id === intoAlbum)) state.albums = [intoAlbum];
  renderAlbums();
  const fromQuery = query.get("template");
  if (fromQuery && session.template(fromQuery)) applyTemplate(fromQuery);
  renderVibes();
  renderVisibility();
  renderLike();
  // Text typed into Home's composer arrives as ?topic=.
  const topic = query.get("topic");
  if (topic && !textArea.value.trim()) {
    textArea.value = topic;
    textArea.dispatchEvent(new Event("input", { bubbles: true }));
  }
  textArea.focus();
  return { unmount() { shut(); offHead(); } };
}

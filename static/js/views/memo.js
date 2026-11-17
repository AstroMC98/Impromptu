// /memo — a voice memo in, a finished episode out. Record one here, or upload one from
// your phone's voice memos app. What will be made of it is a sentence on the stage card
// ("A 15-minute episode in the memo's language, in a format picked from what you said…")
// whose words are the settings, each opening its control in a sheet (the same pattern as
// views/create.js). Setups ("Make it like"): last time, or ones you kept (/api/memosetups).
// What happens after sending shows on the pod's own page (views/memo-status.js).
import { api } from "../api.js";
import { MemoRecorder, extensionFor, recordingSupported } from "../audio/recorder.js";
import { material } from "../components.js";
import { html, setHtml } from "../html.js";
import { icon } from "../icons.js";
import { albumChips, introRow, lengthChip, musicCards, newAlbumSheet, shareWith, visibilityCards } from "../pod-options.js";
import { fillRing, ring } from "../ring.js";
import { navigate } from "../router.js";
import { mountLanguage } from "../language.js";
import { loginPath, session } from "../session.js";
import { applyAccent } from "../theme.js";
import { confirmSheet, openSheet } from "../ui.js";
import { fmtTime, store as local, toast } from "../util.js";
import { loadVoices } from "../voices.js";
import { appHeader, bindHeader, templateCard } from "./library.js";

const LENGTHS = [5, 10, 15];
const PANEL_TITLE = {
  min: "How long?", format: "Format", music: "Theme music", review: "Before it's recorded", lang: "Language",
  vis: "Who can listen?", more: "Intro, album, tags and credit", voice: "Who opens it",
};
const AUDIO_EXT = /\.(m4a|mp3|wav|webm|ogg|oga|opus|flac|aac|aiff?)$/i;

export async function memoView(root) {
  if (!session.signedIn) {
    navigate(loginPath("/memo"), { replace: true });
    return null;
  }
  await session.refresh();
  const voices = await loadVoices();
  // your own voice (/you/voice), if you have one and it's switched on: it can open the episode
  const ownVoice = session.options?.voice_cloning ? voices.mine.find((v) => v.kind === "own" && !v.missing) : null;
  const saved = local.get("gp_memo", {});
  const limits = session.options.memo || { max_mb: 14, max_seconds: 600 };
  const state = {
    memo: null,                   // { blob, seconds, name, url }
    level: 0,
    minutes: LENGTHS.includes(saved.minutes) ? saved.minutes : 15,
    music: "auto",
    template: null,               // null: the format the memo suggests
    review: Boolean(saved.review),
    visibility: saved.visibility || "private",
    sharedWith: [],
    albums: [],
    useIntro: true,
    ownOpen: Boolean(ownVoice && saved.ownOpen),   // you say the first line, in your own voice
    sending: false,
    like: "",            // what the sentence was made like: "last" | "setup:<id>" | ""
    likeCfg: "",         // that setup as it was brought in, to tell when it has been edited
  };
  const data = { connections: [], albums: [], music: [], intro: null, setups: [] };
  let recorder = null;

  applyAccent(document.documentElement, "#2E6F9E");
  const el = document.createElement("div");
  el.className = "create-page";
  setHtml(el, html`
    ${appHeader({ search: false, nav: false })}
    <main class="create memo-page">
      <div class="create-title">
        <h1 class="two">From a voice memo.<span class="ask">Rough is fine.</span></h1>
        <p class="muted">Talk it through. The hosts look things up, shape it into a story and record a finished episode, music and all.</p>
      </div>
      <div data-free></div>
      <section class="card recorder" style="--gel:#FFB257" aria-label="Your memo" data-recorder></section>
      <input type="file" accept="audio/*,.m4a,.mp3,.wav,.webm,.ogg,.flac,.aac" data-file hidden>

      <p class="field-label like-label" id="like-label" data-like-label hidden>Make it like</p>
      <div class="like-row" role="group" aria-labelledby="like-label" data-like></div>

      <!-- every setting's control, out of sight until its word is tapped (openPanel) -->
      <div data-panels hidden>
        <section class="set-panel" data-panel="min"><div class="len-chips" role="group" aria-label="Length" data-lengths></div></section>
        <section class="set-panel" data-panel="music"><div class="radio-cards" role="radiogroup" aria-label="Theme music" data-music></div></section>
        <section class="set-panel" data-panel="format">
          <p class="muted small">Leave it on Auto and the format, and its hosts, are picked from what you said.</p>
          <div class="tpl-grid" data-formats></div>
        </section>
        <section class="set-panel" data-panel="review">
          <button type="button" role="switch" class="radio-card research-card" data-review aria-checked="false">
            <span class="radio-dot" aria-hidden="true"></span>
            <span class="radio-text"><span class="radio-title">${icon("note", 16)} Review the outline first</span>
              <span class="radio-desc">See what was heard, what the research found and the plan, and change it, before it's recorded.
                Credits are used when you press Produce.</span></span>
          </button>
        </section>
        <section class="set-panel" data-panel="voice">
          <button type="button" role="switch" class="radio-card research-card" data-own-open aria-checked="false">
            <span class="radio-dot" aria-hidden="true"></span>
            <span class="radio-text"><span class="radio-title">${icon("mic", 16)} Open in my voice</span>
              <span class="radio-desc">You say the first line, in your own voice: why you made this episode, from what you said in the memo.
                Then the hosts take over. The episode says it uses an AI copy of your voice.</span></span>
          </button>
        </section>
        <section class="set-panel" data-panel="vis">
          <div class="radio-cards" role="radiogroup" aria-label="Who can listen" data-visibility></div>
          <div data-share-with></div>
        </section>
        <section class="set-panel" data-panel="lang"><div data-language></div></section>
        <section class="set-panel" data-panel="more">
          <p class="field-label">Intro</p>
          <div data-intro></div>
          <p class="field-label">Album</p>
          <div class="chips" data-albums role="group" aria-label="Albums"></div>
          <label class="field-label" for="memo-tags">Tags</label>
          <input id="memo-tags" class="field pill-field tags-field" maxlength="300" placeholder="Tags, separated by commas: ideas, cities">
          <label class="field-label" for="memo-credit">Credit the memo to</label>
          <input id="memo-credit" class="field" maxlength="40" placeholder="${session.me.name.split(" ")[0]}">
        </section>
      </div>

      <aside class="create-side" aria-label="Your episode">
        <div class="intro-stage stage cstage memo-stage sent-card" data-stage aria-live="polite"></div>
        <div class="sent-links">
          <button type="button" class="btn link" data-open="more">Intro, album, tags and credit</button>
          <button type="button" class="btn link" data-setups>Keep as a setup</button>
        </div>
        <p class="error" role="alert" data-error></p>
        <div class="go-bar">
          <p class="cost" data-cost></p>
          <button class="btn white big block go" type="button" data-go></button>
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
  const lang = mountLanguage($("[data-language]"), { value: "", auto: "Same as the memo" });
  lang.onChange = () => renderStage();
  const setError = (msg) => { $("[data-error]").textContent = msg || ""; };

  // ---- the recording -------------------------------------------------------------------

  // The recorder is a small stage, lit tungsten: the record button sits inside the studio
  // clock, which fills one dot per tenth of the time you have (10 s a dot for 10 minutes),
  // and the level bars follow your voice. Once there's a memo, it's back to the house.
  const BARS = 28;
  const levels = new Array(BARS).fill(0);
  let lastBars = 0;
  const dotsFor = (sec) => Math.min(60, Math.floor((sec / limits.max_seconds) * 60) + 1);   // the first dot lights at once
  const renderRecorder = () => {
    const box = $("[data-recorder]");
    const rec = recorder && ["recording", "paused", "stopping"].includes(recorder.state) ? recorder : null;
    box.classList.toggle("stage", !state.memo);
    if (rec) {
      const paused = rec.state === "paused";
      setHtml(box, html`
        <div class="rec-live ${paused ? "paused" : ""}">
          <div class="rec-clock">${ring({ cls: "rec-ring", r: 46, dot: 2 })}
            <span class="rec-core"><span class="rec-dot" aria-hidden="true"></span>
              <span class="rec-time" data-rec-time aria-live="off">${fmtTime(rec.seconds)}</span></span></div>
          <span class="rec-bars" aria-hidden="true">${levels.map(() => html`<i></i>`)}</span>
          <span class="faint small">${paused ? "Paused" : `Up to ${fmtTime(limits.max_seconds)}`}</span>
        </div>
        <div class="row gap">
          <button class="btn quiet grow" type="button" data-rec-pause>${paused ? "Resume" : "Pause"}</button>
          <button class="btn white grow" type="button" data-rec-stop>${icon("stop", 16, 2.4)}Done</button>
        </div>
        <button class="btn link" type="button" data-rec-cancel>Start over</button>`);
      fillRing(box.querySelector(".rec-ring"), dotsFor(rec.seconds));
      paintBars();
      return;
    }
    if (state.memo) {
      const m = state.memo;
      setHtml(box, html`
        <p class="card-label">Your memo</p>
        <audio class="memo-audio" controls preload="metadata" src="${m.url}"></audio>
        <p class="muted small">${m.name}${m.seconds ? ` · ${fmtTime(m.seconds)}` : ""} · ${(m.blob.size / 1e6).toFixed(1)} MB</p>
        <div class="row gap">
          ${recordingSupported() ? html`<button class="btn quiet grow" type="button" data-rec-start>${icon("mic", 16)}Record again</button>` : ""}
          <button class="btn quiet grow" type="button" data-upload>${icon("addFile", 16)}Choose another</button>
        </div>`);
      return;
    }
    setHtml(box, html`
      <p class="card-label">Your memo</p>
      <p class="muted small">Say what's on your mind: the idea, why it matters to you, what you wonder about. A couple of minutes is plenty.</p>
      <div class="rec-start">
        ${recordingSupported() ? html`
          <div class="rec-clock">${ring({ cls: "rec-ring", r: 46, dot: 2, lit: (i) => i % 15 === 0 })}
            <button class="rec-btn" type="button" data-rec-start aria-label="Start recording">${icon("mic", 32, 2)}</button></div>
          <span class="strong">Tap to record</span>` : html`
          <p class="faint small">Recording needs the app on a secure (https) address. You can still upload a recording.</p>`}
      </div>
      <button class="btn quiet block" type="button" data-upload>${icon("addFile", 16)}Upload a recording</button>
      <p class="faint small">On a walk with your phone locked? Record in your phone's voice memos app, then upload it here.
        Up to ${limits.max_mb} MB and ${Math.round(limits.max_seconds / 60)} minutes.</p>`);
  };

  const paintBars = () => {
    const bars = el.querySelectorAll(".rec-bars i");
    bars.forEach((b, i) => b.style.setProperty("--v", levels[i].toFixed(3)));
  };

  const keepMemo = (blob, seconds, name) => {
    if (state.memo) URL.revokeObjectURL(state.memo.url);
    state.memo = { blob, seconds, name, url: URL.createObjectURL(blob) };
    renderRecorder();
    renderCost();
  };

  const startRecording = async () => {
    setError("");
    recorder = new MemoRecorder({
      maxSeconds: limits.max_seconds,
      onTick: (sec) => {
        const t = el.querySelector("[data-rec-time]");
        if (t) t.textContent = fmtTime(sec);
        fillRing(el.querySelector(".rec-live .rec-ring"), dotsFor(sec));
      },
      onLevel: (v) => {
        // A rolling history of how loud you've been, about a dozen steps a second.
        const now = performance.now();
        if (now - lastBars < 80) return;
        lastBars = now;
        levels.push(v);
        levels.shift();
        paintBars();
      },
      onStop: ({ blob, seconds }) => {
        recorder = null;
        keepMemo(blob, seconds, `Memo, ${new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}.${extensionFor(blob.type)}`);
      },
    });
    try {
      await recorder.start();
    } catch (err) {
      recorder = null;
      setError(err?.name === "NotAllowedError"
        ? "The microphone is blocked. Allow it for this site in your browser's settings, or upload a recording instead."
        : "Couldn't start the microphone. You can upload a recording instead.");
    }
    renderRecorder();
    renderCost();
  };

  const useFile = async (file) => {
    setError("");
    if (!file.type.startsWith("audio/") && !AUDIO_EXT.test(file.name)) {
      return setError("That isn't an audio recording. Try M4A, MP3, WAV, WebM or Ogg.");
    }
    if (file.size > limits.max_mb * 1024 * 1024) return setError(`Recordings can be up to ${limits.max_mb} MB.`);
    keepMemo(file, await durationOf(file), file.name);
    if (state.memo.seconds > limits.max_seconds) {
      setError(`That's ${fmtTime(state.memo.seconds)} long; memos can be up to ${fmtTime(limits.max_seconds)}.`);
    }
  };

  // ---- the rest of the choices ------------------------------------------------------------

  const cost = () => session.cost(state.minutes) + (state.music === "generate" ? session.options.music?.credits || 0 : 0);
  // ---- setups: the whole sentence, kept or brought in ---------------------------------

  /** What to make of a memo, as /api/memosetups keeps it. */
  const config = () => ({
    minutes: state.minutes, music: state.music, template: state.template || "", review: state.review,
    language: lang.value || "", visibility: state.visibility, open_in_my_voice: state.ownOpen,
  });
  let lastTime = "";
  const applyConfig = (c) => {
    state.minutes = LENGTHS.includes(c.minutes) ? c.minutes : 15;
    state.music = ["auto", "none", "generate"].includes(c.music) || data.music.some((m) => m.id === c.music) ? c.music : "auto";
    state.template = c.template && session.template(c.template) ? c.template : null;
    state.review = Boolean(c.review);
    state.visibility = c.visibility || "private";
    state.ownOpen = Boolean(ownVoice && c.open_in_my_voice);
    lang.set(c.language || "");
    renderFormats();
    renderReview();
    renderVisibility();
    renderLengths();
    renderMusic();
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

  // The episode before it exists: whether there's a memo yet, and what will be made of it,
  // as a sentence. Each highlighted word is a setting, and opens it.
  const renderStage = () => {
    renderLike();
    const t = state.template ? session.template(state.template) : null;
    const rec = recorder && ["recording", "paused", "stopping"].includes(recorder.state);
    const music = state.music === "none" ? "no music" : state.music === "generate" ? "original music"
      : data.music.find((m) => m.id === state.music) ? "your theme" : "a studio theme";
    const shared = state.sharedWith.length;
    const heard = state.visibility === "public" ? "everyone" : state.visibility === "connections" ? "your connections"
      : shared ? `you and ${shared} connection${shared === 1 ? "" : "s"}` : "only you";
    const tok = (panel, text) => html`<span role="button" tabindex="0" class="sent-tok" data-open="${panel}">${text}</span>`;
    const box = $("[data-stage]");
    applyAccent(box, t?.accent || "#B5521C");
    setHtml(box, html`
      ${material()}
      <span class="intro-air"><i aria-hidden="true"></i>Your episode</span>
      <div class="col cstage-names"><strong class="pstage-name">${state.memo ? "Memo ready" : rec ? "Recording…" : "Waiting for your memo"}</strong>
        <span class="pstage-facts">${state.memo ? `${state.memo.seconds ? `${fmtTime(state.memo.seconds)} of you talking` : state.memo.name}` : "Record it here, or upload one"}</span></div>
      <p class="sentence">A ${tok("min", `${state.minutes}-minute`)} episode in ${tok("lang", lang.value || "the memo's language")},
        in ${tok("format", t ? `the ${t.label} format` : "a format picked from what you said")}, with ${tok("music", music)}.
        ${tok("review", state.review ? "You check the outline first" : "It's recorded straight through")} and ${tok("vis", heard)} can listen.${
          ownVoice ? html` ${tok("voice", state.ownOpen ? "You open it, in your own voice" : "The hosts open it")}.` : ""}</p>`);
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
        <input id="setup-name" class="field" maxlength="40" required placeholder="Walk-and-talk, short">
        <p class="faint small">It keeps the length, format, music, whether you review the outline, the language, who can listen${ownVoice ? " and who opens it" : ""}. The memo stays out.</p>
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
        const kept = await api.create("memosetups", { name: body.querySelector("#setup-name").value.trim(), ...config() });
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
        await api.remove("memosetups", s.id);
        data.setups = data.setups.filter((x) => x.id !== s.id);
        if (state.like === `setup:${s.id}`) state.like = "";
        draw();
        renderLike();
      } catch (err) {
        toast(err.message);
      }
    });
  }

  const renderCost = () => {
    renderStage();
    const c = cost();
    const enough = session.credits >= c;
    $("[data-cost]").textContent = `Uses ${c} credit${c === 1 ? "" : "s"}${
      state.review ? " when you press Produce" : ""} · you have ${session.credits}`;
    $("[data-cost]").classList.toggle("short", !enough);
    const recording = Boolean(recorder);
    const go = $("[data-go]");
    go.disabled = !enough || !state.memo || recording || state.sending;
    setHtml(go, state.sending ? html`<span class="lamp chase" aria-hidden="true"></span>Sending your memo…`
      : html`${icon("sparkle", 20)}${state.review ? "Make the outline" : "Make my pod"}`);
    setHtml($("[data-free]"), enough ? "" : html`
      <div class="free-note">${icon("coin", 18)}<span>
        ${session.credits ? html`<strong>You have ${session.credits} credits.</strong> This pod needs ${c}. Pick a shorter length${state.music === "generate" ? " or studio music" : ""}, or ask an admin for more.`
          : html`<strong>Free account.</strong> Making pods uses credits (${session.options.credits_per_minute} per minute). Ask an admin for demo credits.`}
      </span></div>`);
  };
  const renderLengths = () => {
    setHtml($("[data-lengths]"), html`${LENGTHS.map((m) => html`
      ${lengthChip(m, state.minutes === m)}`)}`);
    renderCost();
  };
  const renderMusic = () => {
    setHtml($("[data-music]"), musicCards(state.music, { mine: data.music, generate: true, intro: state.useIntro ? data.intro : null }));
    renderCost();
  };
  const renderFormats = () => setHtml($("[data-formats]"), html`
    <button type="button" class="tpl auto" data-template="" aria-pressed="${!state.template}" style="--tile:#30284F">
      <span class="tpl-top"><span class="tpl-label">Auto</span></span>
      <span class="tpl-blurb">Picked from your memo: the format that fits what you said, with its hosts.</span>
      ${!state.template ? html`<span class="vibe-check" aria-hidden="true">${icon("check", 14, 3)}</span>` : ""}
    </button>
    ${(session.options.templates || []).map((t) => templateCard(t, { selected: state.template === t.id }))}`);
  const renderIntro = () => setHtml($("[data-intro]"), introRow(data.intro, state.useIntro));
  const renderReview = () => {
    $("[data-review]").setAttribute("aria-checked", String(state.review));
    $("[data-own-open]")?.setAttribute("aria-checked", String(state.ownOpen));
  };
  const renderVisibility = () => {
    setHtml($("[data-visibility]"), visibilityCards(state.visibility));
    setHtml($("[data-share-with]"), shareWith(state.visibility, data.connections, state.sharedWith));
    renderStage();
  };
  const renderAlbums = () => setHtml($("[data-albums]"), albumChips(data.albums, state.albums));

  // ---- events -----------------------------------------------------------------------------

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
    else if (t.closest("[data-rec-start]")) startRecording();
    else if (t.closest("[data-rec-pause]")) {
      if (recorder.state === "paused") recorder.resume(); else recorder.pause();
      renderRecorder();
    } else if (t.closest("[data-rec-stop]")) recorder?.stop();
    else if (t.closest("[data-rec-cancel]")) {
      recorder?.cancel();
      recorder = null;
      renderRecorder();
      renderCost();
    } else if (t.closest("[data-upload]")) $("[data-file]").click();
    else if (t.closest("[data-min]")) {
      state.minutes = Number(t.closest("[data-min]").dataset.min);
      renderLengths();
      shut();
    } else if (t.closest("button[data-music]")) {
      state.music = t.closest("button[data-music]").dataset.music;
      renderMusic();
      shut();
    } else if (t.closest("[data-template]")) {
      state.template = t.closest("[data-template]").dataset.template || null;
      renderFormats();
      renderStage();
      shut();
    } else if (t.closest("[data-use-intro]")) {
      state.useIntro = !state.useIntro;
      renderIntro();
      renderMusic();
    } else if (t.closest("[data-review]")) {
      state.review = !state.review;
      renderReview();
      renderCost();
    } else if (t.closest("[data-own-open]")) {
      state.ownOpen = !state.ownOpen;
      renderReview();
      renderStage();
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
      newAlbumSheet((album) => {
        data.albums.unshift(album);
        state.albums.push(album.id);
        renderAlbums();
      });
    } else if (t.closest("[data-go]")) submit();
  }
  el.addEventListener("click", onClick);
  // a word of the sentence is a button: Enter and Space open it
  el.addEventListener("keydown", (e) => {
    if ((e.key === "Enter" || e.key === " ") && e.target.matches?.(".sent-tok")) {
      e.preventDefault();
      openPanel(e.target.dataset.open);
    }
  });
  $("[data-file]").addEventListener("change", (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (file) useFile(file);
  });

  // A memo you haven't sent yet is only in this tab: don't lose it to a stray reload.
  const guard = (e) => {
    if (recorder || (state.memo && !state.sending)) {
      e.preventDefault();
      e.returnValue = "";
    }
  };
  addEventListener("beforeunload", guard);

  async function submit() {
    setError("");
    if (!state.memo) return setError("Record or upload a memo first.");
    if (state.memo.seconds > limits.max_seconds) return setError(`Memos can be up to ${fmtTime(limits.max_seconds)} long.`);
    state.sending = true;
    renderCost();
    const fd = new FormData();
    fd.append("audio", state.memo.blob, state.memo.name);
    fd.append("options", JSON.stringify({
      minutes: state.minutes, review: state.review, music: state.music, template: state.template,
      use_show_intro: state.useIntro, visibility: state.visibility, open_in_my_voice: Boolean(ownVoice && state.ownOpen),
      shared_with: state.visibility === "private" ? state.sharedWith : [], album_ids: state.albums,
      tags: $("#memo-tags").value.split(",").map((x) => x.trim()).filter(Boolean),
      credit_as: $("#memo-credit").value.trim(), language: lang.value,
      client_duration_s: Number.isFinite(state.memo.seconds) && state.memo.seconds > 0 ? Math.round(state.memo.seconds) : null,
    }));
    local.set("gp_memo", { minutes: state.minutes, review: state.review, visibility: state.visibility, ownOpen: state.ownOpen });
    try {
      const res = await api.createMemo(fd);
      session.refresh();
      navigate(`/show/${res.id}`);
    } catch (err) {
      if (err.status === 401) return navigate(loginPath("/memo"));
      state.sending = false;
      setError(err.message);
      session.refresh().then(renderCost);
    }
  }

  // ---- first paint ----------------------------------------------------------------------------

  renderRecorder();
  renderLengths();
  renderFormats();
  renderReview();
  renderVisibility();
  renderAlbums();
  renderIntro();
  renderMusic();
  if (saved.minutes) {              // you've made one before: this is that setup
    lastTime = JSON.stringify(config());
    madeLike("last");
  }
  const [setups, conns, albums, music, intro] = await Promise.all([
    api.list("memosetups").catch(() => ({ items: [] })),
    api.connections().catch(() => ({ connected: [] })),
    api.albums().catch(() => ({ albums: [] })),
    api.myMusic().catch(() => ({ music: [] })),
    api.showIntro().catch(() => ({ intro: null })),
  ]);
  data.setups = setups.items || [];
  data.connections = conns.connected;
  data.albums = albums.albums;
  data.music = music.music;
  data.intro = intro.intro;
  renderVisibility();
  renderAlbums();
  renderIntro();
  renderMusic();
  return {
    unmount() {
      shut();
      offHead();
      removeEventListener("beforeunload", guard);
      recorder?.cancel();
      if (state.memo) URL.revokeObjectURL(state.memo.url);
    },
  };
}

/** How long an uploaded recording is, if the browser can tell (0 if not). */
function durationOf(file) {
  return new Promise((resolve) => {
    const audio = new Audio();
    const url = URL.createObjectURL(file);
    let settled = false;
    const done = (v) => {
      if (settled) return;
      settled = true;
      URL.revokeObjectURL(url);
      resolve(Number.isFinite(v) ? v : 0);
    };
    audio.preload = "metadata";
    audio.onloadedmetadata = () => done(audio.duration);
    audio.onerror = () => done(0);
    setTimeout(() => done(0), 4000);
    audio.src = url;
  });
}

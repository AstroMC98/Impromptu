// /you/voice — your own voice (milestone 5 of docs/plans/custom-voices.md; VOICE_CLONING).
// Four steps: say it's yours (and which studio voice is closest, for calls; and the language
// you'll read the consent sentence in), read a short passage, read Google's consent sentence
// word for word, then Google checks it. Both recordings are sent once and kept by nobody but
// Google, which keeps only the voice. Then: hear it, where you can use it, delete it.
import { api } from "../api.js";
import { MemoRecorder, recordingSupported } from "../audio/recorder.js";
import { voicePlayer } from "../cast.js";
import { material } from "../components.js";
import { html, setHtml } from "../html.js";
import { icon } from "../icons.js";
import { fillRing, ring } from "../ring.js";
import { navigate } from "../router.js";
import { loginPath, session } from "../session.js";
import { applyAccent } from "../theme.js";
import { confirmSheet } from "../ui.js";
import { fmtTime, toast } from "../util.js";
import { loadVoices } from "../voices.js";
import { appHeader, bindHeader } from "./library.js";

const ACCENT = "#B5521C";
const PASSAGE = "On Saturday mornings I like to walk to the market before it gets busy. The bread is still warm, "
  + "the coffee stall already has a line, and someone is always arguing about the price of mangoes. "
  + "I buy more than I need, every single time, then sit by the fountain and plan what to cook for dinner.";
const LIMITS = { sample: [10, 30], consent: [2, 20] };          // seconds: at least, at most
const STEPS = ["It's your voice", "Read a passage", "Read one sentence", "Checking it's you"];

export async function yourVoiceView(root) {
  if (!session.signedIn) {
    navigate(loginPath("/you/voice"), { replace: true });
    return null;
  }
  if (!session.options.voice_cloning) {
    navigate("/you", { replace: true });
    return null;
  }
  applyAccent(document.documentElement, ACCENT);
  await loadVoices({ force: true });
  const [{ sentences }] = await Promise.all([api.consentSentences().catch(() => ({ sentences: [] }))]);
  const browserLang = (navigator.language || "en-US").toLowerCase();
  const own = () => session.customVoices.mine.find((v) => v.kind === "own") || null;
  const state = {
    step: own() ? "done" : "start",
    agreed: false,
    gender: "",
    locale: (sentences.find((s) => s.locale.toLowerCase() === browserLang) || sentences.find((s) => s.locale.startsWith(browserLang.slice(0, 2)))
      || sentences.find((s) => s.locale === "en-US") || sentences[0] || { locale: "en-US" }).locale,
    sample: null,          // { blob, seconds }
    consent: null,
    error: "",
    t0: 0,
  };
  let recorder = null;
  let dead = false;
  let ticker = 0;

  const el = document.createElement("div");
  el.className = "page-wrap";
  setHtml(el, html`
    ${appHeader({ search: false })}
    <main class="page wide intro-page your-voice">
      <a class="btn link back-link" href="/you" data-link>${icon("chevronLeft", 16)}You</a>
      <div class="page-title"><div class="col"><h1 class="two">Your voice.<span class="ask">Host your own pods.</span></h1></div></div>
      <div class="intro-form">
        <section class="intro-sec" data-body aria-live="polite"></section>
        <aside class="intro-side" aria-label="Your voice"><div class="intro-stage stage pstage" data-stage></div><div data-side-note></div></aside>
      </div>
    </main>`);
  root.append(el);
  const offHead = bindHeader(el);
  const $ = (s) => el.querySelector(s);
  const player = voicePlayer(() => { if (!dead) renderStage(); });

  const sentence = () => sentences.find((s) => s.locale === state.locale) || sentences[0];
  const stepIndex = { start: 0, sample: 1, consent: 2, checking: 3 };

  const renderStage = () => {
    const v = own();
    applyAccent($("[data-stage]"), ACCENT);
    setHtml($("[data-stage]"), html`
      ${material()}
      <span class="intro-air"><i aria-hidden="true"></i>Your voice</span>
      <div class="pstage-who"><span class="orb" style="--a:#F3B58F;--b:${ACCENT};--size:64px" aria-hidden="true"></span>
        <span class="col grow"><strong class="pstage-name">${session.me.name.split(" ")[0]}</strong>
          <span class="pstage-facts">${v ? `Made ${new Date(v.created_at * 1000).toLocaleDateString([], { day: "numeric", month: "short" })} · only you can use it` : "Not recorded yet"}</span></span>
        ${v ? html`<button type="button" class="round-btn pstage-hear ${player.playing === v.id ? "on" : ""}" data-hear="${v.id}"
          aria-label="${player.playing === v.id ? "Stop" : "Hear your voice"}">${icon(player.playing === v.id ? "pause" : "play", 18)}</button>` : ""}</div>
      <p class="pstage-say">${v ? "“Hi, it's me. This is how I sound on Impromptu.”" : "Your voice, on your own pods."}</p>
      <div class="pstage-chips"><span>As a host</span><span>Opening a voice memo episode</span><span>Your show intro</span></div>`);
    setHtml($("[data-side-note]"), html`<p class="faint small your-voice-note">Public pods that use it say so on their page. Co-host calls use a studio voice.</p>`);
  };

  const steps = () => html`<div class="vv-steps" aria-label="Step ${stepIndex[state.step] + 1} of 4">${STEPS.map((s, i) => html`
    <span class="${i < stepIndex[state.step] ? "done" : i === stepIndex[state.step] ? "on" : ""}"><b>${i < stepIndex[state.step] ? icon("check", 12, 3) : i + 1}</b>${s}</span>`)}</div>`;

  // the memo page's recorder: the studio clock fills as you talk, the record button inside it
  const recorderBox = (which) => {
    const [min, max] = LIMITS[which];
    const have = state[which];
    if (recorder && recorder.which === which) {
      return html`<div class="card recorder stage" style="--gel:#FFB257"><div class="rec-live">
        <div class="rec-clock">${ring({ cls: "rec-ring", r: 46, dot: 2 })}
          <span class="rec-core"><span class="rec-dot" aria-hidden="true"></span><span class="rec-time" data-rec-time>${fmtTime(recorder.seconds)}</span></span></div>
        <span class="faint small" data-rec-hint>${recorder.seconds < min ? `At least ${min} seconds` : `Up to ${max} seconds`}</span></div>
        <div class="row gap"><button class="btn white grow" type="button" data-rec-stop ${recorder.seconds < min ? "disabled" : ""}>${icon("stop", 16, 2.4)}Done</button></div>
        <button class="btn link" type="button" data-rec-cancel>Start over</button></div>`;
    }
    if (have) {
      return html`<div class="card recorder"><audio class="memo-audio" controls preload="metadata" src="${URL.createObjectURL(have.blob)}"></audio>
        <p class="muted small">${fmtTime(have.seconds)} recorded</p>
        <div class="row gap"><button class="btn quiet grow" type="button" data-rec="${which}">${icon("mic", 16)}Record again</button></div></div>`;
    }
    return html`<div class="card recorder stage" style="--gel:#FFB257"><div class="rec-start">
      ${recordingSupported() ? html`<div class="rec-clock">${ring({ cls: "rec-ring", r: 46, dot: 2, lit: (i) => i % 15 === 0 })}
        <button class="rec-btn" type="button" data-rec="${which}" aria-label="Start recording">${icon("mic", 32, 2)}</button></div>
        <span class="strong">Tap to record</span>` : html`<p class="faint small">Recording needs the app on a secure (https) address.</p>`}</div></div>`;
  };

  const render = () => {
    if (dead) return;
    renderStage();
    const err = state.error ? html`<p class="error" role="alert">${state.error}</p>` : "";
    let body;
    if (state.step === "start") {
      body = html`${steps()}
        <p class="muted">About a minute: read a short passage, then one sentence. Use a quiet room and the same microphone for both.</p>
        <div class="studio-card">
          <label class="check-row vv-agree"><input type="checkbox" data-agree ${state.agreed ? "checked" : ""}><span>This is my own voice and I'm 18 or over.</span></label>
          <p class="faint small">Your recordings go to Google once to make the voice, and Impromptu doesn't keep them. Only you can use the voice, and you can delete it any time.</p>
        </div>
        <p class="field-label">Your voice is closest to</p>
        <div class="chips" role="radiogroup" aria-label="Your voice is closest to">${["female", "male"].map((g) => html`
          <button class="chip" type="button" role="radio" data-gender="${g}" aria-pressed="${state.gender === g ? "true" : "false"}" aria-checked="${state.gender === g ? "true" : "false"}">${g === "female" ? "A female voice" : "A male voice"}</button>`)}</div>
        <p class="faint small">On co-host calls a studio voice stands in for yours; this picks one that's close.</p>
        <label class="field-label" for="vv-locale">The language you'll read the consent sentence in</label>
        <select id="vv-locale" class="field">${sentences.map((s) => html`<option value="${s.locale}" ${s.locale === state.locale ? "selected" : ""}>${s.language}</option>`)}</select>
        ${err}
        <div><button class="btn white big" type="button" data-start ${state.agreed && state.gender ? "" : "disabled"}>Start</button></div>`;
    } else if (state.step === "sample") {
      body = html`${steps()}
        <h2 class="create-h2 first">Read this aloud, naturally</h2>
        <p class="vv-say">${PASSAGE}</p>
        ${recorderBox("sample")}
        ${err}
        <div class="row gap"><button class="btn quiet" type="button" data-back="start">Back</button>
          <button class="btn white" type="button" data-next ${state.sample ? "" : "disabled"}>Next</button></div>`;
    } else if (state.step === "consent") {
      const s = sentence();
      body = html`${steps()}
        <h2 class="create-h2 first">Now read this, exactly as written</h2>
        <p class="vv-say" lang="${s.locale}">${s.text}</p>
        <p class="faint small">${s.language}. <button class="btn link inline" type="button" data-back="start">Change the language</button></p>
        ${recorderBox("consent")}
        ${err}
        <div class="row gap"><button class="btn quiet" type="button" data-back="sample">Back</button>
          <button class="btn white" type="button" data-send ${state.consent ? "" : "disabled"}>Make my voice</button></div>`;
    } else if (state.step === "checking") {
      const secs = Math.round((Date.now() - state.t0) / 1000);
      body = html`${steps()}
        <div class="studio-card"><strong>Checking it's you…</strong>
          <div class="studio-bar"><i style="width:${Math.min(96, secs * 5)}%"></i></div>
          <p class="faint small">${secs} s · Google compares your two recordings and listens for the sentence. Usually under 20 seconds.</p></div>`;
    } else {
      const v = own();
      body = html`
        <p class="vv-ready">${icon("check", 18, 2.6)} Your voice is ready.</p>
        <h2 class="create-h2">Use it</h2>
        <div class="ptile-grid">
          <a class="ptile" href="/new" data-link><span class="ptile-text"><strong>As a host</strong><span class="ptile-say">Pick “Your voice” in the host picker, on the Yours shelf. The hosts give you opinions and reactions, never facts about your life the topic didn’t.</span></span></a>
          <a class="ptile" href="/memo" data-link><span class="ptile-text"><strong>To open a voice memo episode</strong><span class="ptile-say">Turn on “Open in my voice”: you say why you made it, then the hosts take over.</span></span></a>
          <a class="ptile" href="/intro" data-link><span class="ptile-text"><strong>In your show intro</strong><span class="ptile-say">Turn on “Say the welcome in my voice”: you welcome listeners to your show, then the hosts start.</span></span></a>
        </div>
        <p class="faint small">Pods with your voice in them say so: “Some of this episode is spoken with an AI copy of ${session.me?.name || "your"}’s voice.” Calls with a co-host use a studio voice instead.</p>
        ${err}
        <button class="btn link danger-text vv-delete" type="button" data-delete="${v?.id || ""}">Delete my voice</button>`;
    }
    setHtml($("[data-body]"), body);
    if (recorder) fillRing(el.querySelector(".rec-live .rec-ring"), Math.min(60, Math.floor((recorder.seconds / LIMITS[recorder.which][1]) * 60) + 1));
  };

  const startRecording = async (which) => {
    state.error = "";
    player.stop();
    const [min, max] = LIMITS[which];
    recorder = new MemoRecorder({
      maxSeconds: max,
      onTick: (sec) => {
        const t = el.querySelector("[data-rec-time]");
        if (t) t.textContent = fmtTime(sec);
        fillRing(el.querySelector(".rec-live .rec-ring"), Math.min(60, Math.floor((sec / max) * 60) + 1));
        const stop = el.querySelector("[data-rec-stop]");
        if (stop) stop.disabled = sec < min;
        const hint = el.querySelector("[data-rec-hint]");
        if (hint) hint.textContent = sec < min ? `At least ${min} seconds` : `Up to ${max} seconds`;
      },
      onStop: ({ blob, seconds }) => {
        recorder = null;
        if (seconds < min) state.error = `That was ${Math.round(seconds)} seconds; it needs at least ${min}. Record it again.`;
        else state[which] = { blob, seconds };
        render();
      },
    });
    recorder.which = which;
    try {
      await recorder.start();
    } catch (err) {
      recorder = null;
      state.error = err?.name === "NotAllowedError"
        ? "The microphone is blocked. Allow it for this site in your browser's settings."
        : "Couldn't start the microphone.";
    }
    render();
  };

  const send = async () => {
    state.step = "checking";
    state.error = "";
    state.t0 = Date.now();
    clearInterval(ticker);
    ticker = setInterval(() => { if (dead || state.step !== "checking") clearInterval(ticker); else render(); }, 1000);
    render();
    const ext = (b) => (b.type.includes("ogg") ? "ogg" : b.type.includes("mp4") ? "m4a" : "webm");
    const fd = new FormData();
    fd.append("sample", state.sample.blob, `sample.${ext(state.sample.blob)}`);
    fd.append("consent", state.consent.blob, `consent.${ext(state.consent.blob)}`);
    fd.append("locale", state.locale);
    fd.append("gender", state.gender);
    fd.append("agreed", String(state.agreed));
    try {
      await api.makeOwnVoice(fd);
      await loadVoices({ force: true });
      clearInterval(ticker);
      state.step = "done";
      state.sample = state.consent = null;
      render();
      const v = own();
      if (v) player.toggle(v.id);             // hear it straight away
    } catch (err) {
      clearInterval(ticker);
      // a wrong sentence: read it again; anything else about the voices: both again
      const sentenceOnly = /sentence/i.test(err.message);
      state.step = sentenceOnly ? "consent" : "sample";
      state.consent = null;
      if (!sentenceOnly) state.sample = null;
      state.error = err.message;
      render();
    }
  };

  el.addEventListener("change", (e) => {
    if (e.target.matches("[data-agree]")) { state.agreed = e.target.checked; render(); }
    if (e.target.id === "vv-locale") { state.locale = e.target.value; render(); }
  });
  el.addEventListener("click", async (e) => {
    const t = e.target;
    const hit = (s) => t.closest(s);
    if (hit("[data-hear]")) player.toggle(hit("[data-hear]").dataset.hear);
    else if (hit("[data-gender]")) { state.gender = hit("[data-gender]").dataset.gender; render(); }
    else if (hit("[data-start]")) { state.step = "sample"; state.error = ""; render(); }
    else if (hit("[data-rec]")) startRecording(hit("[data-rec]").dataset.rec);
    else if (hit("[data-rec-stop]")) recorder?.stop();
    else if (hit("[data-rec-cancel]")) { recorder?.cancel(); recorder = null; render(); }
    else if (hit("[data-next]")) { state.step = "consent"; state.error = ""; render(); }
    else if (hit("[data-back]")) { recorder?.cancel(); recorder = null; state.step = hit("[data-back]").dataset.back; state.error = ""; render(); }
    else if (hit("[data-send]")) send();
    else if (hit("[data-delete]")) {
      if (!(await confirmSheet({ title: "Delete your voice?", message: "It's removed from Google at once. Personas and pods set to use it go back to a studio voice; pods already made keep their audio.", confirm: "Delete", danger: true }))) return;
      try {
        player.stop();
        await api.deleteVoice(hit("[data-delete]").dataset.delete);
        await loadVoices({ force: true });
        Object.assign(state, { step: "start", agreed: false, error: "" });
        render();
        toast("Your voice is deleted.");
      } catch (err) {
        state.error = err.message;
        render();
      }
    }
  });

  // An unsent recording is only in this tab: don't lose it to a stray reload.
  const guard = (e) => {
    if (recorder || ((state.sample || state.consent) && state.step !== "done")) {
      e.preventDefault();
      e.returnValue = "";
    }
  };
  addEventListener("beforeunload", guard);
  render();
  return {
    unmount() {
      dead = true;
      clearInterval(ticker);
      recorder?.cancel();
      player.dispose();
      removeEventListener("beforeunload", guard);
      offHead();
    },
  };
}

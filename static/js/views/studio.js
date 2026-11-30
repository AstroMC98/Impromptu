// The desktop layout of a show (the board's "Desktop studio"): library on the
// left, the 16:9 live player in the middle, call-ins / context / rundown on the right.
import {
  callins, callinsKey, captions, captionsKey, captionTick, chapterBar, chapterBarKey, chapterLabel, chapters, chaptersKey,
  contextKey, contextList, detourCue, glassBox, glassKey, hostChipsKey, hostOrbs, material, lineNews, liveBadge, liveBadgeKey,
  ownVoiceNote, qrCard, showNotes, transcriptTick,
} from "../components.js";
import { glassOn, qrOn } from "../presenter.js";
import { faceTick, stageHosts } from "../hosts.js";
import { keys } from "../keys.js";
import { bindDrop } from "../live/drop.js";
import { mountStageFx } from "../live/stage-fx.js";
import { odometer, reduced } from "../motion.js";
import { html, renderSpoken, setHtml } from "../html.js";
import { icon, VISIBILITY_LABEL } from "../icons.js";
import { navigate } from "../router.js";
import { loginPath, session } from "../session.js";
import { openMoreSheet } from "../sheets.js";
import { bindSubscribe, creatorBar, creatorBarKey } from "../social.js";
import { Regions, bindActions, openSheet } from "../ui.js";
import { fmtTime, store as local } from "../util.js";
import { appHeader, bindHeader } from "./library.js";
import {
  bindCallin, bindSeekBar, callinForm, floatHearts, focusCallin, showActions, tuneInOverlay,
} from "./shared.js";

const TABS = [["callins", "Call-ins"], ["context", "Context"], ["rundown", "Rundown"], ["transcript", "Transcript"]];

export function mountStudio(root, ctl) {
  const s = ctl.store;
  const cohosted = s.show.kind === "cohost";   // a recorded call: nobody called in
  const tabs = cohosted ? TABS.filter(([id]) => id !== "callins") : TABS;
  let tab = tabs[0][0];
  let captionsOn = local.get("gp_captions", true);
  let muted = false;

  const el = document.createElement("div");
  el.className = "studio stage";
  setHtml(el, html`
    ${appHeader({ search: false })}
    <div class="studio-body">
      <main class="studio-stage">
        <section class="player" aria-label="${ctl.live ? "Live player" : "Player"}" data-player>
          ${material()}
          <div class="pl-top">
            <span class="row gap-s"><span data-r="badge"></span><span class="clock" data-r="clock">0:00</span></span>
            <span class="row gap-s pl-topright">
              <span class="pl-chapter" data-r="chapterlabel"></span>
              <span class="pl-presence-slot" data-fx-presence></span>
            </span>
          </div>
          <div class="pl-hosts" data-r="plhosts" aria-hidden="true"></div>
          <div class="pl-captions" data-r="captions" aria-label="Captions"></div>
          <div class="pl-fx" data-fx></div>
          <div class="pl-glass" data-r="glass"></div>
          <div class="pl-qr" data-r="qr"></div>
          <p class="sr-only" data-r="said" aria-live="polite"></p>
          <div class="pl-bottom">
            <div class="chapter-bar" data-r="chapters" aria-hidden="true"></div>
            <div class="pl-controls">
              <span class="row">
                <button class="icon-btn" type="button" data-action="toggle-play" data-r="play" aria-label="Play"></button>
                <button class="icon-btn" type="button" data-action="back15" aria-label="Back 15 seconds">${icon("back15", 24)}</button>
                ${ctl.live ? "" : html`<button class="icon-btn" type="button" data-action="fwd15" aria-label="Forward 15 seconds">${icon("fwd15", 24)}</button>`}
                <button class="icon-btn" type="button" data-action="mute" data-r="mute" aria-label="Mute"></button>
                <span class="pl-time" data-r="time"></span>
                <span data-r="behind"></span>
              </span>
              <span class="row">
                <button class="icon-btn" type="button" data-action="captions" data-r="cc" aria-label="Captions"></button>
                ${s.producer && ctl.live ? html`<button class="icon-btn" type="button" data-action="restyle" aria-label="Restyle the show">${icon("restyle", 22)}</button>` : ""}
                <button class="icon-btn" type="button" data-action="fullscreen" aria-label="Full screen">${icon("fullscreen", 22)}</button>
              </span>
            </div>
          </div>
          <div class="tune-in" data-r="tunein" hidden></div>
        </section>
        <h1 class="stage-title" data-r="title"></h1>
        <div class="meta-row">
          <div class="row gap">
            <span data-r="avatars"></span>
            <span class="col"><strong data-r="hostnames"></strong><span class="muted small" data-r="stylemeta"></span></span>
          </div>
          <div class="row gap wrap meta-pills">
            ${s.producer && ctl.live ? html`<button class="btn white" type="button" data-action="interrupt">${icon("mic", 18)}Hold to talk to the hosts</button>` : ""}
            ${ctl.live ? html`<button class="btn ${s.producer ? "chip-btn" : "white"}" type="button" data-action="add-context">${icon("addFile", 18)}Add context</button>` : ""}
            <button class="btn chip-btn" type="button" data-action="more" aria-haspopup="dialog">${icon("more", 18)}More</button>
          </div>
        </div>
        <div class="creator-bar" data-r="creator"></div>
        <section class="card about" aria-label="About this episode">
          <p class="about-text" data-r="about"></p>
          <p class="own-voice-note" data-r="ownvoice" hidden></p>
          <div class="col gap-s">
            <h3>Chapters</h3>
            <ol class="chapter-cards" data-r="chaptercards"></ol>
          </div>
          <div class="col gap-s">
            <h3>Context the hosts ${ctl.live ? "are using" : "used"}</h3>
            <div class="ctx-grid"><div class="ctx-grid-items" data-r="contextgrid"></div>
              ${ctl.live ? html`<button class="ctx-add" type="button" data-action="add-context">${icon("plus", 16, 2.4)}Add context</button>` : ""}</div>
          </div>
          <div class="col gap-s show-notes" data-notes hidden>
            <h3>Show notes</h3>
            <div data-r="notes"></div>
          </div>
        </section>
      </main>
      <aside class="live-panel" aria-label="Live panel">
        <div class="tabs" role="tablist" aria-label="Live panel">
          ${tabs.map(([id, label]) => html`<button role="tab" type="button" class="tab" data-tab="${id}" aria-selected="${id === tab}">${label}</button>`)}
        </div>
        <div class="lp-body" data-r="panel" role="tabpanel"></div>
        ${ctl.live ? html`
          <div class="lp-foot">
            ${callinForm(ctl, { id: "d-callin", variant: "panel" })}
            <p class="faint small">The hosts read call-ins on air. Tap + to attach a file, link or photo and they'll use it too.</p>
          </div>` : html`<div class="lp-foot"><p class="faint small">${cohosted
            ? "Recorded live with an AI co-host, then edited into this episode."
            : "This pod has ended. Call-ins are shown as they aired."}</p></div>`}
      </aside>
    </div>`);
  root.append(el);

  const r = new Regions(el);
  const lib = null;   // the rail and the Library tab replace the old library pane
  const offHead = bindHeader(el);
  const offSub = bindSubscribe(el, { onChange: (st) => Object.assign(s.creator, st) });
  const player = el.querySelector("[data-player]");
  // More: the few things that matter on the stage; everything else sits one tap further.
  let heartsEl = null;   // the hearts odometer, while the More sheet is open
  const openStageMore = () => {
    const live = ctl.live && !s.ended;
    const briefing = s.show.kind === "briefing";
    const div = document.createElement("div");
    div.className = "menu stage-more";
    setHtml(div, html`
      ${s.producer && live && !briefing ? (s.state === "ending" ? html`
        <button type="button" class="menu-item" disabled aria-disabled="true">${icon("restyle", 20)}Restyle the show <span class="faint">too late: the show is wrapping up</span></button>` : html`
        <button type="button" class="menu-item" data-action="restyle">${icon("restyle", 20)}Restyle the show <span class="faint">a new vibe, mid-show</span></button>`) : ""}
      ${live ? html`
        <button type="button" class="menu-item" data-action="react" data-heart>${icon("heart", 20)}React <span class="faint">send the hosts a heart</span><span class="hearts" data-hearts aria-label="Hearts so far"></span></button>` : ""}
      ${briefing ? "" : html`<button type="button" class="menu-item" data-action="share">${icon("share", 20)}Share</button>`}
      ${s.producer && !briefing ? html`
        <a class="menu-item" href="/show/${ctl.id}/stats" data-link>${icon("people", 20)}Stats <span class="faint">who listened, when they left</span></a>` : ""}
      <button type="button" class="menu-item" data-action="everything">${icon("more", 20)}Everything else <span class="faint">downloads, transcript${s.producer ? ", wrap up, albums" : ""}</span></button>`);
    const sheet = openSheet({ title: s.show.title || "This show", body: div, onClose: () => { heartsEl = null; } });
    heartsEl = div.querySelector("[data-hearts]");
    odometer(heartsEl, s.hearts);
    const base = showActions(ctl);
    bindActions(div, {
      react: base.react,
      restyle: () => { sheet.close(); base.restyle(); },
      share: () => { sheet.close(); base.share(); },
      everything: () => { sheet.close(); openMoreSheet(ctl); },
    });
  };
  const offActions = bindActions(el, showActions(ctl, {
    more: openStageMore,
    callin: () => (ctl.canTalk ? focusCallin(el) : navigate(loginPath())),
    captions: () => {
      captionsOn = !captionsOn;
      local.set("gp_captions", captionsOn);
      r.reset();
    },
    mute: () => {
      muted = !muted;
      ctl.player.setVolume(muted ? 0 : 1);
      r.reset();
    },
    fullscreen: () => {
      if (document.fullscreenElement) document.exitFullscreen();
      else player.requestFullscreen?.().catch(() => {});
    },
  }));
  bindCallin(el, ctl);
  const offSeek = bindSeekBar(r.el("chapters"), ctl);
  // Hook points for the demo upgrades (docs/plans/demo-upgrades.md): each is a no-op until
  // its stream lands. Keys name the [data-action] buttons above, so the view's own handlers run.
  const fx = mountStageFx(el, ctl, r);
  const offDrop = bindDrop(player, ctl);
  const offKeys = keys.scope("studio", { " ": "toggle-play", c: "callin", m: "interrupt", "?": "help" }, el);
  let followed = "";   // the transcript line last scrolled to (see followTranscript)
  el.querySelector(".tabs").addEventListener("click", (e) => {
    const t = e.target.closest("[data-tab]");
    if (!t) return;
    tab = t.dataset.tab;
    for (const b of el.querySelectorAll("[data-tab]")) b.setAttribute("aria-selected", String(b.dataset.tab === tab));
    r.keys.delete("panel");
    followed = "";   // a freshly opened Transcript jumps to the line being heard
  });

  // The Transcript tab follows the voice: the line being heard is marked .now and kept in
  // view, unless the reader has scrolled up to read earlier lines.
  const followTranscript = () => {
    const body = r.el("panel");
    const now = body?.querySelector(".t-line.now");
    if (!now || now.dataset.line === followed) return;
    const away = body.scrollHeight - body.scrollTop - body.clientHeight;
    if (followed && away > body.clientHeight * 0.6) return;
    followed = now.dataset.line;
    now.scrollIntoView({ block: "nearest", behavior: reduced() ? "auto" : "smooth" });
  };

  const panel = (pos) => {
    if (tab === "callins") return callins(s, pos, { producer: s.producer && ctl.live });
    if (tab === "context") return html`<div class="ctx-col">${contextList(s, pos)}</div>
      ${ctl.live ? html`<button class="btn outline block" type="button" data-action="add-context">Add context</button>` : ""}`;
    if (tab === "rundown") return html`<ol class="rundown">${chapters(s, pos, { rows: true })}</ol>`;
    const lines = s.heardLines(pos, 200);
    if (!lines.length) return html`<p class="empty">The transcript appears here as the hosts talk.</p>`;
    const at = s.lineAt(pos);
    const now = at && !at.done ? `${at.seg.seq}:${at.idx}` : "";
    return html`<div class="transcript">${lines.map((l) => {
      const key = `${l.seg.seq}:${l.idx}`;
      return html`
      <p class="t-line ${key === now ? "now" : ""}" data-line="${key}"><span class="t-who">${l.line.speaker}</span><span class="t-text">${renderSpoken(l.line.text, s.hostIndex(l.line.speaker) ? 0 : 1)}</span></p>`;
    })}</div>`;
  };
  const panelKey = (pos) => {
    if (tab === "callins") return `${tab}|${callinsKey(s, pos)}`;
    if (tab === "context") return `${tab}|${contextKey(s, pos)}`;
    if (tab === "rundown") return `${tab}|${chaptersKey(s, pos)}`;
    const at = s.lineAt(pos);
    return `${tab}|${s.version}|${at ? at.seg.seq + ":" + at.idx + (at.done ? ":done" : "") : "-"}`;
  };

  const tune = r.el("tunein");
  const renderTune = () => {
    const show = ctl.live && !ctl.play.started;
    tune.hidden = !show;
    if (show) r.set("tunein", `${s.version}`, () => tuneInOverlay(ctl));
  };

  const layout = {
    frame(pos) {
      r.set("clock", Math.floor(pos / s.rate), () => fmtTime(pos / s.rate));
      r.set("badge", liveBadgeKey(s, ctl, pos), () => liveBadge(s, ctl, pos));
      const label = chapterLabel(s, pos);
      r.set("chapterlabel", label, () => label);
      r.set("captions", `${captionsOn}|${captionsKey(s, ctl, pos)}`,
        () => (captionsOn ? captions(s, ctl, pos, { big: 40 }) : html`<p class="cap-status">Captions are off.</p>`));
      // the producer's overlays: the glass box (Shift G) and the join QR (Shift Q)
      const glass = s.producer && ctl.live && glassOn();
      r.set("glass", glass ? glassKey(s, pos) : "off", () => (glass ? glassBox(s, pos) : ""));
      const qr = s.producer && qrOn();
      r.set("qr", qr ? "on" : "off", () => (qr ? qrCard(s) : ""));
      if (captionsOn) captionTick(r.el("captions"), s, pos, { calm: reduced() });
      const said = lineNews(s, pos);
      r.set("said", said.key, () => said.text);
      detourCue(s, pos, el);
      const lv = reduced() ? 0 : Math.min(1, (ctl.player.level?.() || 0) * 6);
      el.style.setProperty("--level", lv.toFixed(3));
      r.set("avatars", hostChipsKey(s, pos, ctl), () => hostOrbs(s, pos, ctl, 40));
      r.set("plhosts", hostChipsKey(s, pos, ctl), () => stageHosts(s, pos, ctl));
      for (const o of el.querySelectorAll(".orb.talk")) o.style.setProperty("--lv", lv.toFixed(3));
      faceTick(el);
      fx.frame(pos);
      r.set("chapters", chapterBarKey(s, pos), () => chapterBar(s, pos));
      const paused = !ctl.play.started || ctl.play.paused;
      r.set("play", paused, () => (paused ? icon("play", 22, 2.6) : icon("pause", 22, 3)));
      r.el("play").setAttribute("aria-label", paused ? "Play" : "Pause");
      r.set("mute", muted, () => icon(muted ? "mute" : "volume", 22));
      r.set("cc", captionsOn, () => icon("captions", 22));
      r.el("cc").setAttribute("aria-pressed", String(captionsOn));
      const beats = s.beats();
      const t = `${fmtTime(pos / s.rate)}${beats.length ? ` in ${beats[s.chapterAt(pos)]?.title || ""}` : ""}`;
      r.set("time", t, () => html`${fmtTime(pos / s.rate)}${beats.length ? html` <span class="muted">in ${beats[s.chapterAt(pos)]?.title || ""}</span>` : ""}`);
      const behind = ctl.behindLive(pos);
      r.set("behind", behind, () => behind
        ? html`<button class="behind-pill" type="button" data-action="jump-live">${icon("jumpLive", 16)}Back to live</button>` : "");
      r.set("panel", panelKey(pos), () => panel(pos));
      if (tab === "transcript") {
        followTranscript();
        transcriptTick(r.el("panel"), s, pos, { calm: reduced() });
      }
      r.set("chaptercards", chaptersKey(s, pos), () => chapters(s, pos));
      r.set("contextgrid", contextKey(s, pos), () => contextList(s, pos, { variant: "tile" }));
    },
    onEvent(e) {
      r.set("title", s.show.title, () => s.show.title || "Getting the studio ready");
      r.set("about", `${s.show.about}|${s.show.tagline}`, () => s.show.about || s.show.tagline || "");
      const own = ownVoiceNote(s.show);
      r.el("ownvoice").hidden = !own;
      r.set("ownvoice", own, () => html`${icon("mic", 14, 2.2)}<span>${own}</span>`);
      const notes = showNotes(s);
      el.querySelector("[data-notes]").hidden = !notes;
      r.set("notes", String(notes), () => notes);
      r.set("hostnames", s.hostNames(), () => s.hostNames() || "Hosts coming up");
      const by = !s.producer ? "" : s.show.kind === "briefing" ? "Your briefing" : VISIBILITY_LABEL[s.show.visibility] || "";
      r.set("creator", creatorBarKey(s), () => creatorBar(s, ctl.id));
      const meta = [by, s.style?.label || s.show.style_label, s.show.minutes ? `about ${s.show.minutes} minutes` : ""]
        .filter(Boolean).join(" · ");
      r.set("stylemeta", meta, () => meta);
      if (heartsEl?.isConnected) odometer(heartsEl, s.hearts);
      // Others' hearts leave the React row while More is open, else the More pill itself.
      if (e.type === "react" && e.burst) floatHearts(heartsEl?.closest("[data-heart]") || el.querySelector(".meta-pills [data-action=more]"), e.burst);
      if (e.type === "plan" || e.type === "ended") lib?.refresh();
      fx.onEvent(e);
      renderTune();
    },
    onPlay() {
      renderTune();
    },
    destroy() {
      offKeys();
      offDrop();
      fx.destroy();
      offActions();
      offHead();
      offSub();
      offSeek();
      lib?.destroy();
      el.remove();
    },
  };
  layout.onEvent({ type: "init" });
  return layout;
}

// Boot: learn who we are from the server, then route. The boot ident in index.html shows
// only if this takes longer than 250 ms, and fades as the first screen arrives.
import { html, setHtml } from "./html.js";
import { ring } from "./ring.js";
import { start } from "./router.js";
import { session } from "./session.js";
import { adminView } from "./views/admin.js";
import { albumsView, albumView } from "./views/albums.js";
import { briefingTemplateView } from "./views/briefing-template.js";
import { briefingsView } from "./views/briefings.js";
import { cohostCallView } from "./views/cohost-call.js";
import { cohostSetupView } from "./views/cohost-setup.js";
import { connectionsView, inviteView } from "./views/connections.js";
import { createView } from "./views/create.js";
import { exploreView } from "./views/explore.js";
import { memoryView } from "./views/memory.js";
import { notebookView } from "./views/notebook.js";
import { creatorView } from "./views/creator.js";
import { introView } from "./views/intro.js";
import { libraryPageView, libraryView, youView } from "./views/library.js";
import { loginView } from "./views/login.js";
import { memoView } from "./views/memo.js";
import { personasView } from "./views/personas.js";
import { rulebooksView } from "./views/rulebooks.js";
import { yourVoiceView } from "./views/your-voice.js";
import { stylesView } from "./views/styles.js";
import { showView } from "./views/show.js";
import { showStatsView, statsView } from "./views/stats.js";
import { initKeys } from "./keys.js";
import { mountPalette } from "./palette.js";
import { initPresenter } from "./presenter.js";
import { initHouse } from "./theme.js";

function dismissBoot() {
  const boot = document.getElementById("boot");
  if (!boot) return;
  boot.classList.add("gone");
  setTimeout(() => boot.remove(), 320);
}

async function boot() {
  try {
    await session.load();
  } catch {
    document.documentElement.dataset.world = "stage";
    setHtml(document.getElementById("app"), html`
      <div class="splash stage">${ring({ lit: (i) => i % 15 === 0 })}<p class="splash-title">Off air</p>
      <p class="muted">The studio isn't responding. Is the server running?</p></div>`);
    dismissBoot();
    return;
  }
  // Demo upgrades (docs/plans/demo-upgrades.md): global keys, the Ctrl+K palette, presenter mode.
  initHouse();
  initPresenter();
  initKeys();
  mountPalette();
  start([
    [/^\/$/, libraryView],
    [/^\/explore$/, exploreView],
    [/^\/memory$/, memoryView],
    [/^\/notebook$/, notebookView],
    [/^\/discover$/, libraryView],
    [/^\/following$/, libraryView],
    [/^\/library$/, libraryPageView],
    [/^\/you$/, youView],
    [/^\/you\/voice$/, yourVoiceView],
    [/^\/albums$/, albumsView],
    [/^\/briefings$/, briefingsView],
    [/^\/briefings\/template$/, briefingTemplateView],
    [/^\/album\/([\w-]+)$/, albumView],
    [/^\/creator\/([\w-]+)$/, creatorView],
    [/^\/stats$/, statsView],
    [/^\/show\/([\w-]+)\/stats$/, showStatsView],
    [/^\/new$/, createView],
    [/^\/memo$/, memoView],
    [/^\/intro$/, introView],
    [/^\/cohost$/, cohostSetupView],
    [/^\/cohost\/([\w-]+)$/, cohostCallView],
    [/^\/login$/, loginView],
    [/^\/personas$/, personasView],
    [/^\/styles$/, stylesView],
    [/^\/rulebooks$/, rulebooksView],
    [/^\/connections$/, connectionsView],
    [/^\/invite\/([\w-]+)$/, inviteView],
    [/^\/admin$/, adminView],
    [/^\/show\/([\w-]+)$/, showView],
  ]);
  requestAnimationFrame(dismissBoot);
}

boot();

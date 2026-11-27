# Demo upgrades for 4 December (Top 50 judging, 5 minutes on a laptop)

Marc chose these on 2026-11-27 from the pitch (https://claude.ai/artifact/9w2ULbCccjmLttifNBcgnD):
avatars as **circles with an illustrated face that moves when the host talks** (Plan A), plus
upgrades 1–9. Upgrade 10 (breathing cover) is skipped. Branch: `dusk`. Nothing deploys until
Marc says.

## The nine, and what each hooks into

| # | Upgrade | Hooks into (already there) | Stream |
|---|---|---|---|
| 1 | Faces in the circles, on the stage | `orb()` states (idle / talk `--lv` / work ring), `house.cast()`, `/api/options` cast, `static/voices/house` pattern | W1 |
| 2 | The call-in you can watch | comment statuses in `store.comments` (`promised`, `promised_seq`, `addressed`), research `sources` on context items, `callins()` | W2 |
| 3 | Words as they're said | `captionTick()` word pacing (`line_spans`), Transcript tab `heardLines()` | W2 |
| 4 | Keyboard + `?` sheet | `showActions` names (`toggle-play`, `callin`, `interrupt`, `add-context`), `openSheet()`, Explore's arrow keys | W3 |
| 5 | Drop anything on the stage | `POST /api/shows/{id}/context` (kind text/file/link/photo, when now/next/background), `ingest()`, `describe_image()` | W4 |
| 6 | Who's listening | `tick` event (`listeners`), `room.conns` (signed-in names), stats policy: names only for the owner | W2 |
| 7 | Three pills, not six | `.meta-row` in `studio.js`, `openSheet()` for More | W2 |
| 8 | Presenter mode | `appHeader` credits chip + dev note, `util.store` (gp_* keys), house light/dark | W3 |
| 9 | Ctrl+K palette | router `navigate()`, setups ("make it like last time" = `/new` with the last setup) | W3 |

## Shape of the build

**Spine (done first, on `dusk`):** hook points so the streams never edit the same lines.
- `static/js/hosts.js` now owns `hostState / orb / hostChips / hostOrbs / hostChipsKey /
  stageHosts` (moved out of `components.js`, which re-exports them).
- `studio.js` gained mount points: `.pl-hosts` (W1 fills it via `stageHosts`), `[data-fx]` +
  `mountStageFx()` (W2), `bindDrop()` on the player (W4), `keys.scope("studio", …)` (W3).
- Stub modules that do nothing yet: `keys.js`, `palette.js`, `presenter.js`,
  `live/drop.js`, `live/stage-fx.js`; stylesheets `faces.css`, `stage-fx.css`, `chrome.css`,
  `drop.css` linked after `dusk.css`, each wrapping its rules in `@layer dusk`.

**Streams (parallel, each on its own branch from the spine, in its own worktree):**

### W1 · Faces (upgrade 1)
Owns: `tools/make_faces.py`, `app/house_faces.json`, `static/faces/**`, `app/house.py`,
the cast/options part of `app/main.py`, `static/js/hosts.js`, `static/js/cast.js`,
`static/css/faces.css`, `app/models.py` (a `face` field on Host).
- `tools/make_faces.py`: for each cast id in `catalog.CAST`, draw the host once with
  `gemini-3.1-flash-image` in ONE house style (flat vector, warm dusk palette, head and
  shoulders, plain muted background, original fictional person, no text), then edit that
  image into `half` (lips parted), `open` (mouth open "ah"), `blink` (eyes closed), keeping
  everything else identical. Save 512×512 JPEGs at `static/faces/house/<id>/{closed,half,open,blink}.jpg`
  and a registry `app/house_faces.json` (`id`, `style`, `made`). Re-runnable; skips done ids;
  `--only <id>`; `--check` transcribes nothing (not needed).
- Server: `house.cast()` adds `face: "/static/faces/house/<id>"` to each house host when the
  folder exists; `/api/options` cast entries carry it; `Host` model gets optional `face`.
  Personas without a face keep the orb.
- Client (`hosts.js`): `orb(i, state, size, host)` renders `.orb.face` with four `<img>`
  frames when `host.face` is set: frame by `--lv` (closed < .22 ≤ half < .55 ≤ open), the
  face nods on loud syllables (translateY/rotate from `--lv`), a blink every ~4 s when idle,
  the existing ring for work. `stageHosts(store,pos,ctl)` renders the two hosts large
  (170 px at ≥1024, 120 px below) inside `.pl-hosts`, the talker lit (`.spot.on/off`).
  `cast.js` tiles and the personas/cohost pickers show the closed frame.
- Acceptance: a pod with house hosts shows faces in the chips and on the desktop stage;
  frames swap with the voice; a custom persona still shows an orb; reduced motion = no nod.

### W2 · The live stage (upgrades 2, 3, 6, 7)
Owns: `static/js/views/studio.js`, `static/css/studio.css`, `static/js/live/stage-fx.js`,
`static/css/stage-fx.css`, `static/js/live/store.js`, `app/room.py` (tick payload only),
`static/js/components.js` (captions/callins parts only; the host helpers moved out).
- **2 Call-in journey** (`stage-fx.js`): when a comment becomes `promised` or goes on air,
  a card (`.pl-callcard`) animates from the panel's side into the player beside the hosts;
  amber lamp "Promised · looking it up" while `promised` and research pending; green
  "Answered on air · source: <outlet>" once addressed (outlet from the linked research
  context's `sources`, else just "Answered on air"); it leaves after ~6 s. One card at a
  time; reduced motion = no travel, just appear.
- **3 Words as said**: the `.pl-captions` strip sits under `.pl-hosts`; the Transcript tab
  scrolls to and marks the current line (`.t-line.now`), and the current line's words get
  the same `said/now` classes as the strip (reuse `captionTick` on the active transcript
  line).
- **6 Presence**: the `tick` event gains `joined: [names]` for the producer only (names of
  signed-in listeners who joined since the last tick; anonymous = counted, never named,
  matching stats). Chip `.pl-presence` top-right of the player: "3 listening"; the producer
  also sees a 3-s toast "Cid joined".
- **7 Three pills**: `.meta-row` becomes Hold to interrupt (producer, live) · Add context
  (live) · More. More opens a sheet with Restyle (producer), React, Share, Stats (owner).
- Acceptance: smoke test still passes; a promised call-in visibly travels and flips; the
  transcript follows; presence counts; the row has three pills.

### W3 · Keyboard, palette, presenter (upgrades 4, 8, 9)
Owns: `static/js/keys.js`, `static/js/palette.js`, `static/js/presenter.js`,
`static/css/chrome.css`, `static/js/main.js`, `static/js/views/library.js` (`appHeader`
only), `static/js/router.js` (only if a hook is needed).
- **4 Keys**: `keys.scope(name, map)` registers a view's bindings (the spine registers
  studio's: Space → toggle-play, C → callin, M → interrupt (hold: keydown opens, keyup
  sends), ? → help). Global: L → Library, N → New pod, E → Explore, G then H → Home,
  Ctrl/Cmd+K → palette. Never fire while typing in an input/textarea/contenteditable or
  with a sheet open (except Esc). `?` opens a sheet listing the bindings in force.
- **8 Presenter**: `presenter.js`: `gp_presenter` in localStorage, toggled from More on the
  stage, from `/you`, or `?presenter=1`; `body.presenter` hides the credits chip, the dev
  note and the incoming-dot badge, bumps `--text-step` one size, forces the house to light.
- **9 Palette**: `palette.js`: Ctrl/Cmd+K overlay; typed text filters a list of routes
  (Home, New pod, Co-host, Explore, Library, Personas, Memory, You) and actions ("Make it
  like last time" → `/new?setup=last`, "Start a pod: <typed>" → `/new?topic=`); Enter runs
  the selected one; arrow keys move; Esc closes.
- Acceptance: keys work on the stage and Explore with no input focused; `?` sheet; palette
  opens and navigates; presenter mode hides the chrome and survives reload.

### W4 · Drop anything on the stage (upgrade 5) + relevance
Owns: `static/js/live/drop.js`, `static/css/drop.css`, `app/ingest.py`, `app/llm.py`
(`describe_image` only), `app/prompts.py` (IMAGE_SYSTEM / context notes only), the
`add_context` endpoint in `app/main.py`.
- Client: dragover on `.player` shows `.pl-drop` ("Drop it. The hosts will use it."); drop →
  kind by payload (`text/uri-list` → link, image file → photo, other file → file, plain text
  → text) → `api.addContext(form)` with `when=now`; toast on success; the context tile
  appears through the existing `context` event. Paste (Ctrl+V) of a link/image on the stage
  does the same.
- Relevance: `describe_image()` returns JSON `{description, relevance: on_topic|tangent|unrelated,
  fit}` given the show's topic and current chapter title; `ingest()` returns it; the
  endpoint keeps `when=now` for the producer; for listeners an `unrelated` item becomes
  `when=next` with a note "it's a tangent, one line is enough" in the brief; the item's
  public() carries `relevance` so the Context tab can show "tangent". Prompts: add to the
  context notes "If an item is unrelated to the show, give it one warm line and move on; do
  not build a segment around it."
- Acceptance: drop a PDF, a link and a PNG on the stage of a live pod (stub server): each
  shows up in Context within a second and is mentioned on air; an unrelated photo gets one
  line; unit tests cover the kind detection and the relevance gate.

## Order of work
1. Spine commit on `dusk` (done by the lead).
2. W1–W4 in parallel, each: branch `demo/w1-faces` … from the spine, own files only,
   `.venv\Scripts\python -m tests.unit_test` green before every commit, `python -m
   tests.smoke_test` green before the final commit, small commits with clear messages.
3. Merge order: W3, W4, W1, W2 (W2 last: it owns `studio.js`, the hub). Lead resolves
   conflicts, runs unit + smoke, re-records visual baselines (`python -m tests.visual --update`)
   once Marc approves the look.
4. Real-Gemini pass on :8002 (faces on a real pod, drop a photo, a promised call-in).
5. Deploy to the tagged preview, then the live URL, when Marc asks.

## Rules for every stream
- Touch only the files you own; if you need a change elsewhere, write it in your report and
  the lead will make it.
- No new dependencies. No Gemini calls in tests (use `tests.fake_gemini`).
- Keep Dusk's rules: material at 30–40% alpha, hosts move only when working, one filled
  pill per screen, red only for on air, light house / dark stage.
- Never push, never deploy, never commit `.env`.

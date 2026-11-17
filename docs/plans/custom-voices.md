# Custom voices: designed house hosts, voices you design, and your own voice

Status: milestones 1 to 5 built and committed on dusk (2026-11-16); 6 to do.

## What we're building

Every Impromptu host speaks with one of 30 stock voices today. Gemini 3.8 Flash TTS can now make new
voices, and we'll use three of its features:

1. **Designed house hosts.** Zoe, Dre, Ivy, Bea, Trina and the other house personas each get a voice
   designed for them from a one-sentence description.
2. **Voices you design and adjust.** On the Personas page: "Describe their voice", and "Adjust this
   voice" ("older", "calmer", "a Cebuano accent"). Up to 3 per person.
3. **Your own voice.** Record a short sample and a consent sentence, then use your voice as a host, to
   open a voice memo episode, or in your show intro. Pods in your voice can be public, with a label.

The voice library (2,114 ready-made voices) is out of scope for now.

The screens were approved as a pitch (phone and computer views): https://claude.ai/artifact/39e9u21C7Q9cg8YPLuXEyD

## Decisions made

| Question | Decision |
|---|---|
| Which features | Designed house hosts, voices users design and adjust, your own voice |
| Your own voice: who keeps it | Google keeps the extracted voice; we keep no recordings. Each person's voice uses one slot. |
| Designed voices per person | 3 |
| Public pods in someone's own voice | Allowed, with a label on the pod's page |
| Google project | Local and production share one key, so one project and one pool of voices |

## What we measured (Phase 0, done)

All on our key, with the designed test voices deleted afterwards (script: `voices/spikes.py` in the session
notes).

| Question | Answer |
|---|---|
| Does the co-host's live model take a custom voice? | **No.** "Replicated voice is not supported for this model". Calls stay on stock voices. |
| Does a designed voice hold steadier across lines? | **Pitch, yes**: spread per line fell from 36% to 19% (Arthur) and 29% to 19% (Zoe). |
| Does it hold its accent better? | **Not reliably.** Designed Zoe was American on 12 of 12 lines (stock: 10). Designed Arthur was American on 7 of 12, with 3 British (stock: 9 and 2). |
| Is it slower? | No. About 6 s per line either way. |
| Does it cost more? | No separate charge. Creating a voice is about half a cent of tokens. (All TTS doubles in price on 1 January 2027.) |
| Two custom voices in one request? | Inconclusive, and not needed: we voice each host's lines on their own. |

So designed voices address the "voice wanders between lines" problem. They don't solve accents: the
American-English writing rules stay, and a designed voice's description should still say "General American".

## The slot budget

A Google project holds **200 saved voices**, shared by everything below. A voice expires a year after its
last use.

| Use | Slots |
|---|---|
| House hosts (the 23 house personas) | 23 |
| Kept free for testing and for retries | 12 |
| People: 3 designed + 1 own voice each | 165 left, so about 40 people using everything, or ~55 using only designed voices |

The server counts before creating, and when the project is nearly full it says so plainly instead of failing.
Because local and production share the pool, **local testing spends production's slots**. A separate
Gemini project for local work would fix that (recommended, not required).

## How it works

### One registry of voices

A new `voices` collection in our store, one record per custom voice:

```
id            voice_...            (Google's ID)
kind          house | designed | own
owner_uid     who made it (none for house)
persona       the house persona or the user's persona it belongs to
fallback      a stock voice of the same gender, used whenever this voice can't be
description   what it was made from (design text, or the remix instruction and its base)
env           prod | dev
created_at, last_used
```

- **Ownership check.** A voice ID works for anyone who knows it, so every place that accepts a voice
  (saving a persona, the cast sheet, `ShowRequest.hosts`, setups) checks the registry: house voices are
  open to all, designed and own voices only to their owner. Today those places only accept the 30 stock
  names (`main.py` persona saving, `cohost.py`, `catalog.pick_voice`, `llm._reconcile_hosts`).
- **Never fail a pod over a voice.** If Google says a voice is gone (expired or deleted), the line is
  spoken with the voice's stock fallback, the server logs it, and the registry marks it missing.
- **Calls use the fallback.** The co-host always speaks with the stock fallback (Phase 0 result), and the
  cast sheet on Co-host says so: "On calls, Zoe uses her studio voice."
- **Speaking.** `stream_speech` sends only the speaking host's voice when a custom voice is involved, not
  the two-speaker setup.
- **Tidy-up.** A daily job compares Google's list with the registry. It deletes voices nobody recorded
  (left over from a preview that was never kept), but only those made by its own environment: every
  voice's display name starts with `prod:` or `dev:`, so production never deletes a voice made locally,
  and the other way round.
- **Previews.** A designed voice comes with a preview clip; we save it as the voice's sample, the way
  stock voices have theirs. For your own voice, we make one from a fixed sentence.

### 1. Designed house hosts

- Each house persona in `catalog.py` gets a one-sentence `voice_design` (age, timbre, accent, energy;
  always naming the accent).
- `tools/design_voices.py` creates them, saves each preview, and records them in the registry as `house`.
  It can be re-run: it skips voices that exist and re-creates missing ones.
- Before switching the templates over, a listening check: the same short script with stock and designed
  voices, judged blind. Pitch steadiness is already measured.

### 2. Voices you design and adjust (Personas page)

- In the persona editor, next to the voice list: **Describe a voice** (a sentence, plus gender and accent).
  It takes about 15 seconds, then plays its preview. **Keep** saves it to the persona; **Try again**
  deletes it and makes another.
- **Adjust this voice** on a persona with a designed voice: an instruction, a new preview, and Keep or Undo.
  Keeping replaces the old voice and deletes it, so adjusting never uses an extra slot.
- Up to 3 per person, counted from the registry. Deleting a persona deletes its voice.

### 3. Your own voice (You page)

- **Record**, in this order: a short passage read aloud, about 20 seconds (decided 2026-11-16: a fixed passage, not free talk),
  then the consent sentence in the language picked, shown word for word. It reuses the voice memo recorder.
- A checkbox first: "This is my voice and I'm 18 or over."
- Google checks that both clips are the same real person and that the consent sentence was said. Its
  refusal is shown in plain words ("The consent sentence didn't match. Read it exactly as shown.").
  Neither recording is kept after the request.
- **Use it:**
  - as a host ("You" appears in the cast sheet, for you only);
  - to open a voice memo episode in your voice;
  - in your show intro.
- **Label.** A pod that uses someone's own voice is marked on its page: "Some of this episode is spoken
  with an AI copy of Marc's voice." The audio also carries Google's inaudible watermark.
- **Delete my voice** removes it from Google and the registry at once. Pods already made keep their audio.
- `VOICE_CLONING` turns the feature off for the whole app.

## Build plan

Each milestone ends working, tested and committed on its own, behind a setting that is off in production
until Marc says so. Sizes are working days.

| Milestone | What | Size | Setting |
|---|---|---|---|
| 1 | Foundation | done | (always on) |
| 2 | The voice picker, shared by every screen | done | `CUSTOM_VOICES` |
| 3 | Designed house hosts | done (on) | `HOUSE_VOICES` |
| 4 | Describe and adjust voices on the Personas page | done | `CUSTOM_VOICES` |
| 5 | Your own voice: recording and consent | done | `VOICE_CLONING` |
| 6 | Using your own voice: as a host, opening a memo, in your intro; the public label | 2 | `VOICE_CLONING` |

Total about 8.5 days. Milestones 3 and 4 can swap; 5 starts with a short check (5.0).

### Milestone 2: the voice picker

The House / Yours / Studio shelves from the pitch, replacing today's plain voice list.

- **Frontend.** A new `static/js/voices.js`: `mountVoicePicker(el, {gender, value, onChange, where})`.
  - Three tabs. Studio is the 30 stock voices, played from `/static/voices/<Name>.mp3`.
  - House and Yours come from `GET /api/voices` and play from `/api/voices/{id}/sample`.
  - One clip plays at a time; the play button turns into stop.
  - Yours ends with "2 of 3 designed voices · Describe a new one" (a link to the persona editor).
  - It replaces `voiceOptions` in `personas.js`, so the cast sheet (New pod, Co-host, Voice memo) and the
    persona editor all get it.
  - On a wide window the sheet already opens as a centred dialog, as in the pitch.
- **Gender.** A voice has one, so picking a voice sets the host's gender, as picking a stock voice does now.
- **Co-host screen.** The picker shows House and Studio, and under a house voice: "On calls, Zoe uses her
  studio voice (Zephyr)." Your own voice isn't offered: the co-host is the AI, not you.
- **The sentence.** A host speaking in your own voice reads "you" ("with you and Zoe").
- **Tests.** Unit: the picker only offers voices of the host's gender. Visual: the cast sheet's three tabs, on
  phone and desktop, light and dark.

### Milestone 3: designed house hosts

- **Catalog.** Each house persona in `catalog.PERSONA_PRESETS` gets `voice_design`: one sentence naming age,
  timbre, energy and accent (always "General American" unless the persona is from somewhere else, like Bea).
- **Tool.** `tools/design_voices.py`:
  - designs each one with `voices.design(uid=HOUSE, kind="house", persona=<preset id>, fallback=<its stock voice>)`;
  - skips voices that exist and re-creates missing ones;
  - prints the preview files to listen to.
  - It runs once per Google project. Because local and production share one, run it once, from either.
- **Wiring.** `voices.house_voice(persona_id)` (cached for a minute) swaps in the designed voice wherever a
  house persona is cast:
  - the templates and persona presets in `/api/options`;
  - a memo pod's template hosts (`memo.build_request`);
  - briefings' premade templates.
  - With `HOUSE_VOICES` off, nothing changes.
- **Listening check before switching on: done 2026-11-16.** Talk show, Debate night and Idea breakdown, each
  made with studio and with designed voices, judged blind by Marc. He preferred the designed voices in 2 of 3
  (Idea breakdown: the studio version had mixed accents; Debate night), and the studio voices for Talk show
  (Zoe and Dre). Pitch wander agreed: lower with designed voices for Arthur, Zoe (Debate), Ivy and Ravi, a little
  higher for the Talk show pair, most likely Dre's designed voice.
- **Tests.** Unit: house voices swap in only when the setting is on and the voice exists, and a missing one
  falls back to the stock voice. Real key: one pod per template with house voices.

### Milestone 4: describe and adjust (Personas page)

- **Endpoints.**
  - `POST /api/voices` `{label, description, gender, accent}` makes a voice and returns it with its preview
    URL, marked **not kept**. Allowance and slot checks happen first (`voices.room_for`).
  - `POST /api/voices/{id}/keep` keeps it.
  - `POST /api/voices/{id}/adjust` `{instruction}` makes a new, not-kept voice from it.
  - Keeping an adjustment moves every persona using the old voice to the new one, then deletes the old.
  - `DELETE /api/voices/{id}` (exists) also handles Try again and Undo.
  - Not-kept voices count against the allowance until they're kept or deleted, so nobody can pile them up.
    The daily tidy-up deletes any left over a day.
  - Accent chips map to language codes (American en-US, British en-GB, Filipino English en-PH, Australian
    en-AU, Indian English en-IN) and to a phrase added to the description.
- **Frontend.** In the persona editor (`views/personas.js`, `editor()`):
  - a "Her voice" section with the current voice and "Describe a voice" (the form from the pitch);
  - the side stage shows progress, then the preview with Keep or Try again;
  - after keeping, "Adjust this voice" with quick chips and free text, and Before / After on the stage.
  - On a phone the stage sits above the form, as on today's editor.
  - "Delete this voice" puts the persona back on Auto.
- **Saving.** Keeping a voice saves it to the persona at once, so leaving the page never strands it.
- **Tests.** Unit: allowance counts not-kept voices; keep, adjust and undo leave exactly one voice; another user
  can't keep, adjust or delete yours. Browser: make, keep, adjust, undo and delete with a fake Google. Real
  key: one design and one adjustment, then delete both.

### Milestone 5: your own voice, recording and consent

- **5.0, done 2026-11-16, with Marc's recordings** (a 20 s read passage, the consent sentence, a wrong
  sentence), as temporary voices (`store=False`, no slot):
  - **WAV (24 kHz mono, made in the page) and WebM/Opus (the browser's own recording) are both accepted**,
    in about 4 seconds. The page can send what the recorder makes; no conversion needed.
  - The voice spoke new lines in Marc's voice.
  - **A wrong consent sentence is refused after about 18 s, but as HTTP 500 INTERNAL** wrapping
    "INVALID_ARGUMENT: Consent flow failed". The app must recognise it from the words ("Consent flow failed"),
    not the status code, and say "The sentence didn't match. Read it exactly as shown."
  - Not tested: two clips from different people (needs a second person).
- **Consent sentences.** Copy all 30 locales' statements verbatim from Google's page into
  `catalog.CONSENT_STATEMENTS`, keyed by locale, with the language picker defaulting to the account's language.
- **Recording.** Reuse `audio/recorder.js` (the memo recorder: clock, levels, pause). If 5.0 shows WAV is
  needed, the page converts to 24 kHz mono 16-bit before sending.
- **Endpoint.** `POST /api/voices/own` (multipart: sample, consent, locale, the "my voice, 18 or over" box).
  - It checks one own voice per person, the slots, and that `VOICE_CLONING` is on.
  - It sends both clips to Google once and keeps neither.
  - Refusals come back as plain sentences: the sentence didn't match, the two clips don't sound like the same
    person, too short, too noisy.
- **Page.** `/you/voice` (`views/your-voice.js`): the four steps, then the voice with its preview, where it can
  be used, and "Delete my voice". A tile on the You page under "Your sound" links to it.
- **Tests.** Unit: one per person; the box must be ticked; the setting gates the endpoint; a refusal from Google
  becomes the right sentence. Browser: the four steps with a fake microphone and a fake Google.

### Milestone 6: using your own voice

- **As a host.** In the picker's Yours tab, "Your voice" casts a host named after you, with the persona "the
  creator, speaking for themselves". The writers get one more rule for that host: give them opinions and
  reactions about the topic, never facts about their private life, work or family that the source didn't give.
- **Opening a voice memo episode.** A choice on the memo screen: "Open in my voice".
  - The planner writes the cold open's first line for the creator, in first person, from what the memo said
    ("Hi, it's Marc. I've been wondering why run clubs are suddenly everywhere.").
  - That line is spoken with the creator's voice; the hosts take over from the second line.
  - In the code: `ShowRequest.creator_voice`, and a third speaker known only to the speech step.
- **In your show intro.** On the Show intro page, "Say the welcome in my voice". The intro's welcome line is
  spoken in your voice, then the hosts start.
- **The label.** A pod that used anyone's own voice records `own_voice: {name}` on its document. The pod page,
  the replay player and the Explore card say "Some of this episode is spoken with an AI copy of <name>'s voice."
- **Deleting.** Deleting your voice leaves finished pods as they are. Setups, personas and intros that used it go
  back to their stock or house voice.
- **Tests.** Unit: the label is set whenever an own voice speaks; another user's own voice is refused everywhere
  (pods, setups, intros); deleting cleans up references. Real key: a memo pod opened in Marc's voice (needs his
  recording from 5.0).

**As built (2026-11-17).**
- `HostRequest.own_voice` / `Host.own_voice` are set only by `voices.check_hosts` from the record, never taken
  from the browser. An own voice is refused while `VOICE_CLONING` is off. The rule (`prompts.own_voice_rule`)
  goes to the planner as well as the writers, because the planner writes the cold open. The first real run showed
  why: without it, the cold open gave the creator an embellished anecdote.
- The opener is `ShowRequest.creator` (a `CreatorVoice`: name, voice, fallback, gender,
  `opens: ["welcome" | "memo"]`), built by `voices.creator_for` on the server. The planner writes it as `opener`
  (an extra schema field, only when there is one), and it is kept in `ShowPlan.opener`, apart from the cold open,
  so an edited memo outline keeps it. `ShowRunner._cold_open` says it first. Speech knows the creator through
  `llm.creator_host`, which never makes them a host. If a host has the creator's name, the opener goes out as
  "<name> (creator)"; if a host *is* the creator's own voice, that host says it.
- The welcome: `ShowIntroIn.own_welcome`, saved only when you have an own voice. The hosts then "pick up from
  <name>'s welcome" and don't welcome listeners again. The memo option is `MemoOptions.open_in_my_voice`, and
  memo setups keep it.
- The label: `doc.own_voice = {name}` (`voices.label`) on new pods, drafts when they start, memo pods and
  briefings. `_public_doc` and `_list_item` carry it. `components.ownVoiceNote` shows it on the pod page, in the
  player and on Explore's card and panel. `request.creator` (the voice ID) is left out of the public request.
- Deleting (`voices.forget`): personas, setups, call setups and briefing templates go to the voice's stand-in;
  memo setups and the intro stop opening in your voice; drafts lose the voice and the opener. Finished pods keep
  their audio and label. A draft started later is checked leniently: a voice gone since speaks with its stand-in.
- Real key: a memo pod opened in Marc's own voice (welcome and memo line together) and a memo pod with him as a
  host. Both were voiced with no refusals and both carried the label. The voice was deleted after.

## Rollout

- Commit each milestone separately; the foundation goes first, as its own commit.
- Production gets each milestone with its setting **off**, then Marc turns it on (an env var on Cloud Run, no
  rebuild).
- After a deploy, traffic has to be moved to the new revision by hand (see the deploy notes), and
  `VOICE_ENV=prod` is set by `deploy.sh`.
- Before Milestone 3 runs `design_voices.py`, decide about a separate key for local work: the house voices live
  in whichever project makes them.

## Risks

- **The 200-slot pool fills.** Mitigation: the allowance, the reserve, the tidy-up, and a plain message. If it
  becomes real, a second Google project per environment doubles it.
- **Words put in your mouth.** The "you as a host" rule, the label, and Google's watermark. An admin can turn
  cloning off.
- **Google changes the preview API.** All voice calls go through `Gemini.create_voice / delete_voice /
  saved_voices`, so a change touches one place.
- **The live co-host model gains custom voices later.** Then `cast_cohost` stops swapping in the fallback;
  nothing else changes.

## Decisions made during the build (2026-11-16)

1. **"You as a host"** in public pods: allowed, with the label and the writers' rule above.
2. **Consent languages**: all 30 locales Google supports.
3. **Gemini key for local work**: the same as production's (one project, one pool of voices).
4. **The sample**: a fixed passage to read, about 20 seconds.
5. **House voices**: switched on for all 18 after the blind check (HOUSE_VOICES defaults on).

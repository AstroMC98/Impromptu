# Script references: what the format playbooks are built on

Pods used to be written from two things: seven general bullets on writing for the ear, and one
paragraph of style. Everything else was left to the model. The format playbooks in
[app/craft.py](../../app/craft.py) add a third: how people who do a format well actually do it,
measured from published transcripts.

This note records the sources, what was measured, what went into each playbook, and what the
evidence does not cover.

## How the references are used

The transcripts are studied, not shipped.

- No transcript text is in the repo, in a prompt or in a pod. A playbook holds patterns and
  numbers in our own words.
- No playbook names a show or a person (a unit check enforces it). This follows the catalog's
  rule that formats are named after the format: a pod learns the craft and imitates nobody.
- `tools/script_references.py fetch <folder>` downloads the pages into a folder outside the
  repo, and `stats <folder>` re-measures them.

## Sources

| Set | Pages studied | Used for |
|---|---|---|
| Most-watched stage talks (ted.com playlist) | 7 talks, 1,200 to 3,100 words each | `talk` |
| Widely shared speeches (neil.blog) | 7 speeches, 1,800 to 4,000 words each | `talk`, `solo`, and the monologue rules in `talkshow` |
| Long-form interviews (The TED Interview, The Art of Manliness) | 5 + 2 episodes, 6,500 to 11,600 words each | `interview`, and the solo openings in `solo` |
| Late-night clips (The Tonight Show, via sozai.app) | 7 clips: 5 interviews, 2 games | `talkshow`, and the Talk show co-host mode |
| The Daily Show (happyscribe.com) | none: the site answers 403 to scripts | not used |
| Opening monologues (three late-night shows, via scrapsfromtheloft.com) | 3 monologues, 2,300 to 3,600 words each | `talkshow` |
| Desk pieces from a news-comedy show (Last Week Tonight, via scrapsfromtheloft.com) | 4 episodes, 4,200 to 6,300 words each | `talkshow` |
| Personal solo podcasts (The Mel Robbins Podcast via podscripts.co; the WarriorBabe show) | 2 episodes, 4,500 and 9,800 words | `solo` |
| Expert solo podcast (Mindscape) | 2 episodes, 20,000 and 25,000 words | measured, not yet used |

The first five rows are the links supplied at the start. The last four were found by searching
for what those lacked: monologues and solo podcasts.

## What was measured

Minutes assume 150 words a minute. Laughs are counted from the transcripts' own "(Laughter)" marks.

### One speaker on a stage (7 stage talks)

| Measure | Range across the talks |
|---|---|
| Sentence length, median | 10 to 17.5 words |
| Sentences of 6 words or fewer | 12% to 31% (the three liveliest: 23% to 31%) |
| Sentences of 30 words or more | 4% to 19% |
| Sentences that are questions | 3% to 12% |
| Laughs per minute, talks that use humour | 1.1, 1.7, 1.9 and 4.7 (the last is a comedy set) |
| First laugh, talks that use humour | at word 24 to 87, so within the first half minute |
| Laughs in the two gravest talks | 0 and 3 |

Read from the openings and closings:

- None of the seven opens by introducing the speaker or listing what is coming. Four open
  inside a story, two on a question to the room, one on a four-word greeting and a joke.
- Each has one handle for its idea that keeps coming back (a coined name, an object, a diagram).
- Five of the seven end by returning to their opening image or saying the idea once more in a
  balanced sentence. All seven stop within a sentence of it; thanks are two or four words.

### Long-form interviews (7 episodes measured)

| Measure | Range across the episodes |
|---|---|
| Host's share of the words | 21% to 35% |
| Host turn, median | 23 to 81 words |
| Host turns of 12 words or fewer | 11% to 33% |
| Host turns that end on a question | 14% to 44% |
| Guest turn, median | 32 to 222 words (five of seven: 129 or more) |
| Guest turn, 90th percentile | 189 to 493 words |

Read from the turns:

- A host turn is rarely a bare question. The usual shape is a reaction, then the guest's point
  said back in plainer words or the host's own observation, then a question or a statement the
  guest picks up.
- Hosts open the episode alone (about 290 words): the problem as the listener meets it, the
  guest, then what the conversation covers. The first question is about origin.
- Mid-episode moves that recur: "take a step back", and a scenario walked from start to finish.
- Hosts start turns with "So", "Yeah", "Right", "Okay".

### Late night (7 clips)

The clips have timestamps but no speaker labels, so they give rhythm, not who said what.

| Measure | Range across the clips |
|---|---|
| Utterance length, median, interviews | 6 to 21 words |
| Utterances of 5 words or fewer, interviews | 0% to 47% (four of five: 23% or more) |
| Utterance length, median, the word-guessing game | 3 words; 76% are 5 words or fewer |

Read from the clips: the host welcomes with a specific compliment, asks for the story from the
beginning, and reacts in a word or two while the guest tells it with the dialogue acted out. A
game gets its name and its rules in three or four sentences, then very short rounds. An expert
gets the plainest question first, and the host says the answer back in everyday words.

### Solo podcasts (2 personal episodes, 2 expert episodes)

| Measure | Personal | Expert |
|---|---|---|
| "You" and "your" per 100 words | 6.7 and 8.3 | 1.4 and 2.3 |
| "I", "my", "me" per 100 words | 3.3 and 3.7 | 1.6 and 1.8 |
| Sentence length, median | 9 and 13 words | 15 and 17 words |
| Sentences of 6 words or fewer | 33% and 24% | 14% |
| Sentences that are questions | 8% and 11% | 4% and 14% |
| Sentences that start like the one before | 9% and 8% | 2% |

These are counted on the transcript alone; the tool also counts some of each page's own text,
so its "you" figures come out about one lower.

Read from the personal episodes: the opening names the listener's feeling inside thirty
seconds, promises what they will feel by the end, and gives a numbered roadmap. Each point has
one everyday picture and returns to it. Points are announced by number. The host says the
listener's inner voice out loud and answers it, and heads off the reaction a hard truth will
get. The close is a warm line said straight to the listener and one goodbye.

A personal solo pod and a stage talk are different registers: the solo host says "you" three
times as often and uses shorter sentences.

### Monologues and desk pieces (3 monologues, 4 desk pieces)

Clips and quoted speakers are separated from the host by their speaker tags; two of the
monologues and one desk piece are tagged too loosely for the split to be trusted, so the
ranges below are from the four that are.

| Measure | Range |
|---|---|
| Host's run between clips, median | 120 to 624 words |
| Share of the words that are clips or quotes | 11% to 22% |
| Sentence length, median | 11 to 16 words |
| Sentences of 6 words or fewer | 20% to 30% |
| Sentences that are questions | 5% to 13% |
| Sentences that turn back to the point ("But", "And look", "Now", "Because") | 5 to 7 per 1,000 words, about one a minute |

Read from the pieces: the unit is evidence, then reaction, then the serious point. Recurring
joke shapes are the absurdly specific comparison, the question answered in one word, the quote
taken literally, and a sentence or two acted out in a voice. The strongest desk pieces invent
something ridiculous early and bring it back, bigger, as the finale. The show ends in one line.

## Style, delivery and impact

The measurements above describe the skeleton of each format. They say nothing about why anyone
keeps listening. This section comes from two further passes over the same references:

- **A close read.** Every transcript was read in full, format by format, for the hook, how
  attention is held, the emotional arc, what makes the material interesting, how the audience
  is brought in, what is memorable, and what the good ones avoid. Counts are a reader's
  judgement and can be off by one or two.
- **A listen.** Gemini was given 35 stretches of video (about 100 minutes, from 16 pieces) by
  link and asked to report pace, pauses, emphasis, audience reactions and changes of tone with
  timestamps. Its timings are estimates. The words it quoted were checked against the
  transcripts and matched.

The playbooks in app/craft.py were rewritten from these findings, a fifth (`explainer`, for
Science deep-dive) was added, and every playbook now ends with a shared DELIVERY block. What
that changed is under "After the style and delivery rewrite" below.

### What was heard

| | Pace | Pauses of 1 s or more | Typical pause | Changes of tone | Audience reactions |
|---|---|---|---|---|---|
| Stage (2 pieces, 17 min) | 133 words a minute | 2.3 a minute | 1.8 s | 1.3 a minute | 1.6 a minute, 3.8 s each |
| Monologue (2 pieces, 12 min) | 136 | 1.7 | 1.4 s | 1.5 | almost none (no studio audience) |
| Desk piece (4 pieces, 32 min) | 168 | 1.2 | 1.2 s | 1.2 | 1.2 a minute, 2.5 s each |
| Late-night interview (7 clips, 32 min) | 160 | 1.4 | 1.4 s | 1.2 | 1.5 a minute, 3.0 s each |
| Personal solo podcast (1 piece, 9 min) | 165 | 1.2 | 1.1 s | 1.0 | none |

- **The register changes about once every 45 to 60 seconds in every format.** Joking to
  serious, formal to mock-formal, loud to quiet, the host's own voice to a put-on one. This was
  the most consistent number in the whole study.
- **Contrast does the work, not volume.** The recurring instructions were: go fast through the
  setup and slow or flat on the payoff; follow a loud rant with a quiet, plain sentence; say
  the absurd thing in the most serious voice.
- **What a pause is for depends on the room.** With an audience, half the pauses are the
  speaker waiting out a laugh (74% of laughs waited out on stage). With no audience, pauses sit
  after a key line or at a change of topic, and the solo host leaves silence after the hard
  truth, not before it.
- **Emphasis is mostly louder, clipped or drawn out.** Dropping to quiet is rare (2% to 7%) and
  is kept for the sincere moment.
- **In conversation, the host laughs along.** In the late-night clips the host laughs with the
  guest on 47% of audience reactions and talks over 30%; the guest tells the story while the
  host drops in one-word agreement without stopping it.
- **Voices are acted.** Every desk and monologue piece puts on a voice for a sentence or two (a
  preacher, an aristocrat, an infomercial). The solo host says the listener's self-doubt in a
  smaller, deflated voice.

### What the close read found

**Talks and speeches (14 pieces)**

| Technique | Seen in | What it is |
|---|---|---|
| The too-specific detail | 14 | One exact figure or named object per story: a price to the cent, a brand, a dish |
| Act the dialogue | 11 | Stories are told as quoted exchanges, and the laugh or the hurt is spoken by a character |
| Immediate echo | 11 | The key phrase is said again as a fragment straight after |
| Lower yourself first | 10 | In the first minute the speaker admits one specific failing, flatly, before claiming anything |
| The false floor | 10 | Build an expectation over a few sentences, then reverse it in six words or fewer |
| The flipped-frame line | 10 | The repeatable line mirrors itself with one word swapped, and comes after the story that proves it |
| Kill the obvious answers | 9 | The hook is a question plus two plausible answers knocked down, so the listener has to wait |
| The turn onto the listener | 8 | Around two thirds in, one sentence moves the listener from spectator to subject |
| Light first, heavy later, told flat | 7 | The grave moment follows the funniest stretch and is given as physical fact, with no named emotion |
| The tag after the laugh | 7 | One or two more lines of seven words or fewer on the same image |

Endings turn to "you" with a wish, a charge or a permission. Only about half return to the
opening image. Nobody recaps and nobody tells the audience what to feel.

**Long-form interviews (8 pieces, 3 hosts)**

| Technique | Seen in | What it is |
|---|---|---|
| The answer has a turn in it | 8 | State what you would assume, then overturn it, with the surprising word last |
| Ask by the strangest detail | 8 | The host never asks "tell me about X"; they name one odd, concrete detail and ask what happened |
| The expert admits doubt about themselves | 8 | A mistake, a thing they got wrong first, a result they distrust |
| The picture arrives within two or three sentences | 7 | An everyday object, almost at once. The one episode without this is the flattest |
| Stories are scenes with people speaking | 7 | A time, a place, a spoken line, what the teller wrongly believed |
| Coined handles the host says back | 7 | Each idea gets a two- or three-word name, reused later |
| The host reacts with a feeling or an objection | 6 | Resistance or a personal cost before agreement, so the expert has something to push against |
| Short, blunt follow-ups | 6 | The five-to-ten-word question a listener would shout |
| The host's one-line tag | 6 | The answer compressed to a joke or a slogan in under ten words |
| The expert says no to the host | 5 | The liveliest exchanges begin "No" or "Not quite" |

Questions that fell flat: abstract "why" questions with no detail, compliments posed as
questions, and host premises of 150 words or more. Episodes build from the person, to concrete
cases, to meaning, with the heaviest material last; the final answer is usually the longest
and most personal, not a short practical one.

**Late night: interviews, monologues, desk pieces (15 pieces)**

| Technique | Seen in | What it is |
|---|---|---|
| The tag after the punchline | 25 of 40 jokes | A topper of eight words or fewer, often the host disowning the joke |
| Close on the target's own words | all 8 desk segments | The running gag is found in the evidence, returns two to four times, and is the last line |
| Say the listener's thought for them | 7 | "Admit it, for a moment you thought..." This is what replaces a studio audience |
| Hook before roadmap | common | Topic and attitude in the first sentence, a laugh by the third, the agenda only after two laughs |
| The sincerity protocol | 6 | The shift is announced in a clause, then three to six short plain sentences; no joke is aimed at a victim |
| Step into the other person's story | 4 interviews | The host supplies the next line of dialogue or the cinematic detail instead of asking a question |
| Echo with disbelief, then top it | 5 of 6 interviews | The guest's number or phrase repeated as a question |
| Flag the truth, flag the invention | 5 | "And this is true" before the unbelievable fact; "I'm guessing" before the riff |
| Short burst after a long sentence | common | After a line of 25 words or more, the next is five or fewer |
| Games are about failure | thin | Wrong three different ways before right, with the stakes announced before the answer |

Of 40 jokes classified: 10 are an absurdly specific comparison, 9 a reversal, 7 an act-out
extending a real quote, 5 a real fact reframed. 30 have a setup of one or two sentences. 25
target a public figure or institution, 7 the host; none targets a victim.

**Solo podcasts (2 personal, 2 expert, 4 host intros)**

| Technique | Seen in | What it is |
|---|---|---|
| Say why this episode exists | all 4 | One true occasion in the first two minutes |
| Candour earns the authority | all 4 | Personal hosts confess a failing before the hardest advice; the expert separates consensus, opinion and "nobody knows" |
| A handle that returns, on purpose | all 4 | One object or phrase per point, brought back twice, with the repeat announced |
| Make the listener do something now | both kinds | A ten-second task, a real pause, then build on it |
| Pile up, then fragments | both kinds | After any sentence over 30 words, the next is under six |
| Absolution before instruction | both personal | Relief, reframe, challenge, one small permission, affection, in that order |
| Open on the listener's state with a promised feeling | both personal | The first line is the listener's own thought, before any greeting |
| Chain the points | 1 strongly | The last line of a point names what is still unsolved |
| Ladder of examples, with a drop in register | expert, 1 host | No term left more than three sentences without an everyday example |

Personal and expert solo are different registers. The expert grades certainty constantly, is
fair to rival views, and ends on an open question; the personal host is near-certain and ends
on affection and an action. The current `solo` playbook would make an expert sound like a
self-help host.

### Where the playbooks are wrong

The close reads were asked what the current playbooks get wrong. The main corrections:

- **Talk:** "one piece of evidence" should be evidence that escalates; the sceptic's objection
  as a beat is rare; "return to the opening image" holds only half the time; most laughs come
  from acted dialogue, tags and lists that swerve, none of which the playbook mentions.
- **Interview:** the ending is wrong (the last answer is the longest and most personal); "say
  what the conversation will cover" invites an agenda where the references tease with
  unexplained specifics; the order inside an answer is claim, picture, then mechanism.
- **Talk show:** the running gag is found in the evidence, not invented; the punchline rule
  misses the tag; the game rule (one line asks, one answers) is not supported; there is no rule
  for sincerity, for who a joke may target, or for speaking to the listener directly.
- **Solo:** "no recap" and "say what you're unsure of" do not describe the personal hosts; the
  emotional order, the occasion, the challenge, and making the listener do something are
  missing.

### What the speech engine can act on

Before writing delivery rules, the same sentence was voiced with different notes and measured:

| Delivery note | Pace | Loudness (relative) | Longest pause |
|---|---|---|---|
| none | 141 words a minute | 4,600 | 0.5 s |
| "flat, deadpan, slow" | 113 | 3,076 | 1.0 s |
| "excited, fast, loud" | 176 | 6,524 | 0.2 s |
| "quiet, serious, no smile" | 141 | 2,812 | 0.7 s |
| "whispering" | 141 | 1,384 | 0.6 s |

The engine follows the note. A note covers a whole line, so a payoff can only be delivered
differently from its setup if it sits on a line of its own; the DELIVERY block says so. A
`<short pause>` or `<long pause>` tag gave a gap of 0.7 to 1.0 s, with no clear difference
between the two in one sample each.

### After the style and delivery rewrite

Five pods were made headless from the same 2,900-word article, five minutes each, one per
covered format. In the scripts:

- **Talk show:** the running gag is now found in the article (a researcher's phrase about
  treating your future self as a beast of burden), returns through the show and is the last
  line with its meaning turned. There is a sincere stretch, announced and written in short
  plain lines, and a game whose stake is a confession when the guesser is wrong.
- **Solo pod:** opens on the listener's own thought before any greeting, gives each point a
  picture, asks the listener to do a ten-second task with a pause after it, and has the host
  admit something unflattering before the hardest advice.
- **Idea breakdown:** the host objects before agreeing ("that feels a bit dramatic"), the
  expert's reversals sit on lines of their own, and ideas carry short handles.
- **Payoffs sit on their own lines** with a contrasting note in all five.

In the audio, the change is small and not proven:

| | Loudness spread | Pauses of 0.6 s+ a minute | Listener model's "liveliness" |
|---|---|---|---|
| Talk show, before | 1.7 dB | 6.9 | 7 of 10 |
| Talk show, after | 1.9 dB | 6.9 | 8 of 10 |
| Solo pod, before (2.8 min) | 1.8 dB | 9.4 | 7 of 10 |
| Solo pod, after (5.3 min) | 2.0 dB | 9.8 | 8 of 10 |

The measured figures barely move, and one point on a model's ten-point scale is within noise.
The listener model named the sincere stretch and the ten-second task as the best moments of
their pods, which are both things the rewrite added. It also heard the same weakness in four
of the five new pods: named researchers and study details delivered in a recited, lecturing
cadence. The Science deep-dive pod was rated flattest (5 of 10, one 60-second stretch in a
single gear).

Delivery notes ended up on 31% to 53% of lines in the two-host pods and 62% to 76% in the
one-host pods, against a rule of about one in three.

### Notes bend the voice: a correction

The first DELIVERY block told the writers to use notes about pace and loudness for contrast.
That made hosts sound like different people. In one two-host pod a listener model counted
three speakers, and every moment it flagged was a line with a note such as "quiet, slower" or
"flat, deadpan", where the man's pitch had dropped from about 140 Hz to 105 to 115 Hz.

Measured on one sentence, two voices, two takes each, against the same line with no note:

| Note | Pitch (man, woman) | Pace (man, woman) |
|---|---|---|
| "incredulous" | +55%, +37% | -7%, -12% |
| "fast, building" | +25%, +8% | +42%, +27% |
| "brisk, clarifying" | +23%, +15% | +20%, +18% |
| "quiet, deliberate" | -18%, -11% | -21%, -33% |
| "serious" | -18%, -14% | +1%, +1% |
| "dry" | -14%, -14% | -5%, -23% |
| "sincere" | +2%, -2% | -10%, -3% |
| "matter-of-fact" | +2%, +1% | +10%, +4% |
| "warm" | -3%, -1% | 0%, -16% |

DELIVERY now asks for one mood from a short list and puts speed, hush and surprise in the
words. `craft.steady_note` drops any note with a voice-bending word before a line is voiced,
for every show, not only the ones with a playbook.

This does not make the voice steady. Each line is voiced in its own call, with no knowledge of
the line before it or of the other host, and the engine's delivery varies from call to call:

- The same line, no note, voiced twice: the woman's pitch came out at 189 Hz and 164 Hz.
- Five lines by one host, no notes, a call each: the pitch across the five lines spread by 20
  to 73 Hz for the man and 38 to 66 Hz for the woman, and the pace by 40 to 60 words a minute.
- A fixed seed, a temperature of zero, or the same neutral note on every line did not narrow
  that reliably.

Whether voicing several lines in one call is steadier is not established. One listener run
heard two people in every variant except a call per line with the old notes, but the attempt
to measure it failed: cutting a multi-line call back into its lines at the longest pauses put
the cuts in the wrong places, which is the reason the show voices a line at a time.

### Conversation: why two hosts sounded like a read-through

Two hosts sounded rehearsed for two measurable reasons, one in the audio and one in the writing.

**The audio.** The speech engine puts silence at both ends of every line. Laid end to end,
every change of speaker carried 0.5 to 1.0 s of dead air (median 0.72 to 0.80 s across three
pods), the same every time. People leave about a fifth of a second between turns. The show now
takes the silence off each line (`audio.EdgeTrim`) and sets the pause by what was said
(`show.handover_gap`): almost none after a line that breaks off, short before a reply of a few
words, longer after a question. Median silence at a change of speaker afterwards: 0.31 to 0.35 s.

**The writing.** Verbatim transcripts of real conversation (five long-form interviews, five
late-night chats) against our scripts:

| Per 1,000 words, or share of turns | Real conversation | Our scripts before | After |
|---|---|---|---|
| Fillers ("um", "I mean", "you know") | 17 to 41 | 0 to 1.5 | 4 to 5.5 |
| Turns left unfinished | 4% to 25% | 0% | 4% to 9% |
| Turns of three words or fewer | 14% to 25% (late night) | 0% to 4% | 12% to 24% |
| Turns that open on a small reacting word | 32% to 56% | 23% to 32% | 15% to 42% |

The targets are deliberately milder than the references: a synthetic voice reading every "um"
a person says sounds like a parody of one.

What moved the writing, and what did not:

- **A standing rule did almost nothing.** With a CONVERSATION block of rules in the prompt, the
  next three scripts still had no unfinished turn and no restart.
- **Asking for one specific move in each segment worked** (`craft.CONVERSATION_MOVES`, rotated:
  a turn cut off mid-sentence, a restart, a wrong guess, a half-remembered detail the other
  corrects, and so on), together with a short example exchange on an unrelated subject.

Blind comparison by a listener model, 70-second excerpts of an earlier pod against a new one of
the same format, 8 pairs each: the new pod was chosen as "two people actually talking" in 7 of
8 (Talk show) and 8 of 8 (Idea breakdown); on a ten-point scale from "script read aloud" to
"real conversation" the new pods scored 6.4 and 6.8 against 4.8 and 4.2. The pods compared are
different episodes, so content is not controlled.

**What was tried and dropped.** Voicing a whole two-host exchange in one call, both voices
together, was expected to give the most natural hand-overs. It lost the blind comparison to a
call per line (4 to 8), and it could not be cut back into lines reliably (every line right in 4
of 12 exchanges; one-word turns are too short to place). It was not built.

### Limits of this pass

- **The listening is a model's report, not a measurement.** Timings and pause lengths are
  estimates; treat the table as orders of magnitude.
- **Not every piece could be heard.** The stage talks from the playlist, the long-form
  interviews and three of the four solo episodes have no video link on their pages; one
  monologue was refused; two links turned out to be a different recording and were dropped. The
  personal-solo row is one episode.
- **Few hosts.** All seven late-night clips are one host, all four desk pieces another, and
  the eight interviews have three.
- **Popular is not the same as proven.** There are no weak examples to compare against, and no
  data on whether listeners stayed.
- **A room is not a pod.** Most of these pieces play to an audience whose laughter shapes the
  timing. Whether the techniques work in synthetic speech with no audience is untested.

## What changed in the scripts

Each template was written once before and once after, on the same one-line topic at five
minutes, script only (no audio). One run each, so read these as direction, not as proof.

| Template | Measure | Before | After | References |
|---|---|---|---|---|
| Idea breakdown | Expert's share of the words | 53% | 61% | 65% to 79% |
| Idea breakdown | Expert's longest turn | 32 words | 80 words | median 129+ |
| Idea breakdown | Host turns that end on a question | 47% | 8% | 14% to 44% |
| Idea breakdown | Strict host/expert alternation | every line | broken (12 and 11 turns in 30 lines) | |
| Talk show | Sidekick turns of 12 words or fewer | 0% | 38% | 23% to 47% of utterances are 5 words or fewer |
| Talk show | Sentence length, median | 12 words | 7 words | |
| Talk show | Running gag planted and paid off | no | yes | |

The stage talk, the inspirational talk and the solo pod moved less on the numbers; their
baseline scripts were already close on sentence rhythm.

### Longer segments for the interview format

A pair of hosts gets a 20-second segment: two lines, about 50 words a writer call. That forces
a ping-pong whatever the playbook says. Interview-format pods now write 40-second segments
(`SEGMENT_SECONDS` in app/craft.py). Same topic, playbook on in both:

| Measure | 20-second segments | 40-second segments | References |
|---|---|---|---|
| Expert's share of the words | 61% | 71% | 65% to 79% |
| Expert turn, median | 32 words | 71 words | 129+ in five of seven |
| Expert's longest turn | 85 words | 120 words | 90th percentile 189 to 493 |
| Host turns that end on a question | 25% | 20% | 14% to 44% |

The cost: on a live interview-format pod, a call-in or a restyle can wait one longer segment.

### Signing off once

On the last beat the writers used to say goodnight in its first segment and again in each one
after (two to five sign-off phrases a script). The writer is now told when the last beat is
not yet the final segment, and that the final segment is one goodbye from each host. Seven
scripts after the change, including one template with no playbook: each ends once.

### After the second round of sources

The talk show and the solo pod were written again with the playbooks refined from the
monologues, the desk pieces and the solo episodes.

| Template | Measure | Before the refinement | After | References |
|---|---|---|---|---|
| Solo pod | "You" and "your" per 100 words | not measured | 7.2 | 6.7 and 8.3 |
| Solo pod | Numbered points, each with its own picture | no | yes (three points: a dripping sponge, a fire alarm, an iron door) | |
| Talk show | An invented running gag that returns | a parking ticket | a named mascot on the desk | |

That talk-show run also opened on a statistic the one-line topic never gave it, and the solo
host claimed listener mail. The playbooks now say a joke's setup must be true, that numbers,
studies and quotes are never made up for one, and that a solo host never invents listener mail
or a survey.

### On a real article

Both were then written from a 2,900-word magazine article on the science of procrastination
instead of a one-line topic. Every number, year, study and named researcher in the two scripts
(12 lines in the talk show, 5 in the solo pod) was checked against the article: all of them are
in it. The solo host's "I see it in myself, and in almost everyone I love" replaced the
invented mail. The one embellishment found was a joke that turned the article's "for a long
time" into "six months".

With a dense source the talk show's sidekick had fewer tiny reactions (7% of turns at 12 words
or fewer, against 24% to 38% on the one-line topic): there was more to say, and the host said
it. One run each.

## Limits

- **The monologues are not typical ones.** All three are from nights of serious news, so they
  show how a host turns from a joke back to a point better than they show a light opening
  monologue. The laugh rate still rests on one comic's commencement address (2.2 a minute).
- **Solo pods rest on two episodes.** Both are self-improvement shows. The expert solo
  episodes were measured but feed no playbook yet (Science deep-dive is the template they
  would fit).
- **Laughs can't be counted in the desk pieces.** Those transcripts don't mark them.
- **Small samples.** Seven or eight pieces a format, chosen because they are popular.
- **English only.** The rhythm numbers are for English; a pod in another language still gets
  the playbook.
- **Developed answers are still shorter than the references.** Even at 40-second segments the
  expert's typical turn is 71 words against 129 and up.
- **"Say where it comes from" invites named sources.** In the test run the expert named a real
  researcher correctly, but a model asked to cite can also invent. Pods with Research on are
  the safer place for it.

## Not covered yet

Girl talk, Married couple chat, Masculine talk, Debate night, Science deep-dive and the eight
style presets have no playbook: there is no reference material behind them yet. Adding one is
a new entry in `PLAYBOOKS` and `FORMAT_OF`, after measuring sources for that format.

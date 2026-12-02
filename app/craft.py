"""Format playbooks: how a good episode of a format is built, how it sounds, and why
anyone keeps listening to it.

A style paragraph says what a show feels like; a playbook says how the people who do that
format well actually do it. Each one is distilled from published talks, speeches, long-form
interviews, late-night clips, monologues, desk pieces and solo podcasts, studied three ways:
measured (who carries the words, how long a turn runs), read closely (the hook, how
attention is held, what makes a line land) and listened to (pace, pauses, changes of tone).
The sources, the numbers and the method are in docs/research/script-references.md, and
tools/script_references.py re-measures them.

Playbooks hold patterns in our own words, never a transcript's words, and name no show or
person: a pod learns the craft, it doesn't imitate anyone.

`plan` goes to the planner (the shape of the episode and its opening); `write` goes to the
writers (the line-by-line craft), followed by DELIVERY, which is the same for every format.
A pod gets its format's playbook while it keeps that format's style; a custom style, an
edited one or a mid-show restyle gets none.
"""
from __future__ import annotations

from .catalog import TEMPLATES_BY_ID

# How a line is said. The once-a-minute change of register is what every reference format had
# in common. The first version of this block chased it with `style` notes about pace and
# loudness, because the speech engine obeys them ("excited, fast, loud" came out at 176 words
# a minute, "flat, deadpan, slow" at 113). It obeys them too well: each line is voiced on its
# own, with nothing to hold the voice steady, and the notes moved a host's pitch so far that a
# listener counted three people in a two-host pod. So the change of gear now lives in the
# writing, and a note is one mood from a short list (see steady_note below).
DELIVERY = """\
Delivery. Each line is voiced on its own, and a `style` note changes the voice a great \
deal, so the change of gear is written into the words and the note is a light touch:
- Change gear about once a minute: joking to plain, a run of quick short sentences to one \
long slow one, the speaker's own words to someone else's quoted. Never more than five or \
six lines in the same gear.
- Contrast carries it. Get through a setup in short, quick sentences and land the payoff \
in a plain one. After a busy run, one short sentence on its own.
- A payoff, a reversal or the one serious sentence gets a line to itself.
- No note is the default: it is the speaker's own natural voice, and at least four lines \
in five use it. A note on every line is noise, and a strong one makes the host sound like \
a different person.
- A note is ONE mood, never a speed, a loudness or a pitch. Use only these: "sincere", \
"warm", "wry", "matter-of-fact", "thoughtful", "leaning in", "letting it land", "gentle". \
Never "quiet", "slow", "fast", "brisk", "flat", "deadpan", "serious", "solemn", "excited", \
"incredulous" or anything like them: surprise, speed, hush and mock gravity go in the \
words and the punctuation.
- <short pause> goes before a reversal, or after a line the listener should sit with. \
<long pause> only around the one heavy moment, or after asking the listener to do \
something. No sounds inside a serious moment.
- Nobody is in the room. Never mention laughter or applause, and never wait for it."""

# How two hosts talk to each other. For every two-host show, whatever its style.
# Measured on verbatim transcripts of real conversations (five long-form interviews, five
# late-night chats) against our own scripts: fillers 17 to 41 per 1,000 words against 0 to
# 1.5; repeated words 12 to 20 against 0; turns left unfinished 4% to 25% against 0%; turns
# that open on a small reacting word 32% to 56% against 23% to 32%; turns of three words or
# fewer 14% to 25% in the late-night chats against 0% to 4%; and turn lengths far more
# uneven. The targets below are deliberately milder than the references: a synthetic voice
# reading every "um" a person says sounds like a parody of one.
CONVERSATION = """\
CONVERSATION. Two people are talking, and neither has seen a script. Written dialogue comes \
out far tidier than real talk, so make it this untidy:
- Turns are uneven. About one turn in five is three words or fewer ("Right.", "Oh, come \
on.", "Wait, what?"), and now and then one host runs on for several lines. Never the two \
of them trading lines of the same size back and forth.
- About one turn in ten is never finished: the speaker is cut off, or trails away, and the \
line ends on a dash ("early on they looked—"). The other comes straight in, sometimes \
finishing the sentence for them.
- A third to a half of turns begin by reacting to what was just said, with a small word: \
"Yeah", "Right", "Oh", "Wait", "So", "But", "Well", "No", "Hm". Not "Exactly", "Precisely" \
or "Absolutely" more than once in a segment, and never praise for the question.
- People restart and reach for words. Once or twice a segment, no more: a restart ("It, \
um. It works for people who..."), a doubled word ("the, the chronic ones"), a filler ("I \
mean", "you know", "kind of", "uh"), a detail half remembered ("I think it was \
ninety-seven?"). Never in every line, and never in the one sentence that has to land.
- Neither knows what the other is about to say. A host guesses and is wrong, asks to hear \
something again, mishears, changes their mind halfway through a sentence, admits they are \
lost, or wanders off for ten seconds and gets pulled back. A question isn't always \
answered straight away.
- They react the way people do: push back, tease, get it wrong, laugh in the middle of a \
line. Nobody sums up what the other just said in one neat sentence unless they are \
checking they understood it.
- A turn of a few words still gets a line of its own. The word budget is what counts, not \
the number of lines.
The facts stay exactly as accurate. Only the way they come out is loose.

What that sounds like, on a subject that is not yours (copy the texture, never the words):
  A: Okay, so, wait. You're telling me the fancy flour, the whole expensive-flour thing, that doesn't matter?
  B: It, um. It matters once you're already good.
  A: Oh, come on.
  B: No, I mean it! There was this bakery, I think it was in Lyon? They switched for a month, and the regulars, at first they said—
  A: They said it was better.
  B: They said nothing. Nobody noticed. For three weeks.
  A: Huh.
  B: Yeah. And then one guy complains, and it's, uh, it's about the bags."""

# One of these goes to the writers with each segment of a two-host show (prompts.writer_input),
# a different one each time. A standing rule to "be untidy" was measured to change almost
# nothing: scripts written with the block above still had no unfinished turn and no restart.
# Asking for one specific thing in the lines being written now is what the writers follow.
CONVERSATION_MOVES = (
    "one turn is cut off in the middle of a sentence (it ends on a dash) and the other host comes straight in",
    "one host restarts a sentence or reaches for a word (\"It, um. It works for...\")",
    "one host guesses what is coming and gets it wrong",
    "the two of them finish one sentence between them",
    "one host half remembers a detail (\"I think it was...?\") and the other confirms or corrects it",
    "one host pushes back, or doesn't buy it, before coming round",
    "one host asks to hear something again, or admits they are lost",
    "one host trails off (the line ends on \"...\") and the other picks it up",
)


def conversation_move(n: int) -> str:
    """What to ask for in a two-host show's next segment: short turns, and one move, in rotation."""
    return ("Keep it a conversation, not a read-through: at least two turns of three words or fewer, no turn "
            "that only agrees (\"Exactly.\", \"Precisely.\"), and in these lines "
            f"{CONVERSATION_MOVES[n % len(CONVERSATION_MOVES)]}. A move the transcript has already used twice "
            "(a host getting a name or a number slightly wrong and being corrected, say) is worn out: use another.")


# The hosts as regular people, not authorities: a choice on any pod (ShowRequest.stance).
STANCE_REGULAR = """\
THE HOSTS ARE NOT EXPERTS in this episode, whatever their personas say about their work. \
They are regular people who read, watched or heard about this like anyone else, and they \
are reacting to it:
- What surprised them, what confused them, what it reminds them of in their own lives (a \
boss, a family argument, the time something like it happened to them). At least one \
moment from a host's own life in every beat.
- Opinions are their own and are said as opinions ("honestly, to me...", "I don't know, \
that sounds off"). They disagree with each other, and nobody has to win.
- They tell what happened in plain words, as something they came across. No parade of \
names, titles and figures: one or two numbers a beat, rounded, and a person is "the \
company's lawyer" before they are a full name.
- When they didn't follow something, or don't know, they say so. They never fill a gap \
with a guess dressed up as fact, and never claim a title, training or inside knowledge.
- About real people: what is alleged is called alleged, what someone said is what they \
said, and nobody is called guilty or innocent of anything that hasn't been decided. Say \
what each side says. The jokes land on the situation and on the hosts themselves, never \
on anyone's character or family.
This outranks the format playbook and the personas where they differ. It never outranks \
accuracy: every fact still comes from the SOURCE."""

# No sources named on air: a choice on any pod (ShowRequest.cite).
NO_CITE = """\
DON'T NAME SOURCES on air. No outlets, no "according to", no researcher's or author's \
name given as the authority, no "a study from...". Say the fact plainly, or as something \
you came across ("I read that...", "apparently..."). People who are part of the story \
itself are still named. This changes how a fact is introduced, never whether it is true: \
nothing is invented, and when you are unsure you say so. It outranks every rule above \
about crediting something or saying where a fact comes from."""


def stance_block(stance: str, cite: bool) -> str:
    """How the hosts stand towards the subject and its sources, when the pod's creator changed
    either from the usual (experts who say where facts come from); otherwise nothing."""
    parts = ([STANCE_REGULAR] if stance == "regular" else []) + ([] if cite else [NO_CITE])
    return "".join(f"\n{p}\n" for p in parts)


def stance_reminder(stance: str, cite: bool) -> str:
    """The same two choices, said again beside each segment's instructions. The standing block
    alone lost to a host called "Dr." with an analyst's persona: the writer kept the expert."""
    parts = []
    if stance == "regular":
        parts.append("Remember THE HOSTS ARE NOT EXPERTS here, whatever their names, titles or personas say: nobody "
                     "explains this as an analyst or is introduced as one. In these lines, one host ties it to "
                     "something from their own life, somebody gives an opinion as an opinion, and somebody admits "
                     "what they didn't follow. At most two exact figures and two full names.")
    if not cite:
        parts.append("Remember: DON'T NAME SOURCES in these lines. No outlet, no \"according to\", no study or "
                     "researcher given as the authority.")
    return " ".join(parts)


def conversation_block(hosts: int) -> str:
    """The CONVERSATION block for a show with two hosts, or nothing."""
    return f"\n{CONVERSATION}\n" if hosts > 1 else ""


# A show with one host. The STYLE a creator keeps after taking a host off (a template's, or
# their own) often still describes two people ("a curious host and an expert", "a host and a
# sidekick"), and without this the writers followed it: the one voice played both parts.
SOLO = """ONE HOST. This show has exactly one host, {name}, alone at the mic, talking straight to the \
listener. There is no co-host, guest, sidekick or second voice, and no one else ever speaks. \
If the STYLE, the FORMAT PLAYBOOK or a persona describes two hosts, an interview, a debate \
or a back-and-forth, {name} carries it alone: asks the questions out loud and answers them, \
puts the other side's best case fairly and then their own, sets things up and lands them. \
Never write dialogue, never have {name} talk to, answer, thank, hand over to or quote a \
co-host, and never "we" meaning two hosts. This outranks the STYLE and the FORMAT PLAYBOOK \
where they differ."""


# A show with two hosts. The mirror case: a second host added to a one-person format (a solo
# podcast, a stage talk, a keynote, a solo explainer) kept a STYLE that says "one host alone
# at the mic, no co-host", which fought the CONVERSATION block.
DUO = """\
TWO HOSTS. This show has two hosts, {a} and {b}, and both speak in every beat. If the STYLE \
or a persona describes one speaker alone (a solo podcast, a talk, a keynote, a lecture, \
"no co-host"), keep its subject, tone, structure and devices, but share them between the \
two as a conversation: one can carry a story or an explanation while the other asks, \
pushes back and adds their own. Neither is ever a silent guest. This outranks the STYLE \
where they differ."""


def cast_block(hosts: list[str]) -> str:
    """The ONE HOST or TWO HOSTS block: what the STYLE is to make of the host count."""
    if len(hosts) == 1:
        return f"\n{SOLO.format(name=hosts[0] or 'the host')}\n"
    if len(hosts) == 2:
        return f"\n{DUO.format(a=hosts[0] or 'the first host', b=hosts[1] or 'the second host')}\n"
    return ""


def solo_reminder(name: str) -> str:
    """Said beside each segment's instructions in a one-host show: a standing block alone lost to
    a two-person STYLE before (see stance_reminder)."""
    return (f"Remember: {name} is the only host. Every line is {name} talking to the listener; no dialogue, "
            "no co-host, nobody else speaks.")


# Notes that move a voice so far it is heard as another person. Measured on two voices, one
# sentence, two takes each: "incredulous" raised the pitch 37% and 55%, "quiet, deliberate"
# and "serious" lowered it 11% to 18%, "fast, building" and "brisk" raised it 8% to 25%, and a
# listener counted three people in a two-host pod written with them. A mood ("sincere",
# "wry", "warm", "matter-of-fact") stayed within about 5%. "Whisper" is left alone: it is an
# effect a writer asks for on purpose.
_VOICE_BENDERS = frozenset("""
quiet quieter quietly hushed soft softer softly slow slower slowly slowing fast faster quick quicker quickly
brisk briskly rapid rapidly rushed building flat flatly deadpan dry drily dryly serious seriously solemn grave
gravely mock theatrical dramatic dramatically pompous posh grand grandly erudite scholarly refined elegant aristocratic regal british english deep deeper low lower high higher loud louder loudly shouting booming excited excitedly incredulous
shocked stunned astonished gasping smile smiling grinning grin laughing giggling bright brightly perky upbeat
energetic punchy sharp urgent urgently breathless deliberate deliberately measured
""".split())


def steady_note(note: str) -> str:
    """A delivery note, unless it would bend the voice out of character: then no note, and
    the line is said in the host's own voice. That includes "mock-solemn": it left the pitch
    alone but turned two American voices British (3 or 4 takes in 8, where every other mood
    stayed American in 8 of 8)."""
    words = [w.strip(".,;:!?'\"()").lower() for w in note.replace("-", " ").split()]
    return "" if any(w in _VOICE_BENDERS for w in words) else note


# The variety of English every host speaks. The speech engine has no accent setting that
# holds (a language code and an "American accent" note were both tried): it takes the accent
# from the words. On two American voices, British-sounding phrasing ("Quite. Though one
# suspects...", "I rather think...") came out British in about half the takes, and plainly
# American lines came out American in 8 of 8. So a host who drifts into a British register,
# as a professor or a historian is apt to be written, changes accent line by line.
ENGLISH = "American"
VARIETY = """\
Every host speaks {variety} English from the first line to the last: its idiom and its word \
choice, not only its spelling ("I guess", "really", "pretty much"; never "one suspects", \
"rather", "quite", "brilliant", "indeed", "I must say"). The voices take their accent from \
the wording, so one British-sounding line makes a host sound like a different person. This \
holds whoever the host is: a professor, a historian or a judge still talks like an \
{variety} one."""


def variety_block(language: str) -> str:
    """The one-variety-of-English rule, for a show in English; nothing for any other language."""
    if (language or "").strip().lower() not in {"english", "en", "en-us"}:
        return ""
    return "\n" + VARIETY.format(variety=ENGLISH) + "\n"


PLAYBOOKS: dict[str, dict[str, str]] = {
    # One speaker, one idea, a room. From seven of the most-watched stage talks and seven
    # widely shared speeches.
    "talk": {
        "plan": """\
- The talk has ONE idea, sayable in a single plain sentence. Give it a handle the speaker \
can keep coming back to: a coined name, an object or a character. Put both in beat 1's notes.
- `cold_open` is the first lines of the talk itself, and here it replaces the welcome \
described above. It opens a gap: a question, or a small story that raises one, and then \
the two answers a listener would reach for are knocked down, so the real one has to wait. \
No "welcome to the show", no agenda. If the speaker says their name at all, it is in \
passing, after the hook.
- In the first minute the speaker lowers themselves: one specific thing they got wrong or \
are bad at, admitted flatly, before they claim anything.
- Beats, in order: the gap; the idea, named; the evidence, which escalates (two or three \
pieces, each stronger or stranger than the last, each told as a scene); the turn onto the \
listener, about two thirds in, where it stops being about the speaker and becomes about \
"you"; the close. Mark in the notes where the turn is.
- One heavy moment at most, placed after the funniest stretch, never before it.
- Plant one trivial, concrete detail in beat 1 (an object, a price, a name) and note it, \
so the last minute can bring it back.
- The close turns to "you" with a wish, a charge or a permission. It may return to the \
opening image or puncture itself with the planted detail. It never recaps.""",
        "write": """\
- Rhythm: build with a longer sentence, then land on a short one. Most sentences run 10 to \
15 words; about one in four is six words or fewer; no more than one in ten passes 30.
- "I" tells the stories, "we" names the problem, "you" carries the ask. Before the turn, \
mostly "I"; after it, "you".
- Stories are acted, not reported: at least two lines of speech ("and she said..."), and \
the laugh or the hurt is said by someone in the story, not summed up by the narrator. \
Quote only people the speaker could have heard; never put words in the mouth of a real \
person from the SOURCE.
- Every story has exactly one detail too exact to be invented: a price to the cent, a \
brand, the dish. Never "a small fee" or "a snack".
- The false floor, twice a talk: build an expectation over three or four sentences, then \
reverse it in six words or fewer.
- Say the key phrase of an important sentence again straight after, as a fragment.
- After a joke lands, one or two more lines of seven words or fewer on the same image, \
then move on. Never explain a joke. In a list, the last item is the odd one out and the \
shortest.
- About once a minute, end a claim with a two-word check-in ("Right?"), or name something \
the listener has done ("you know that moment when...").
- Evidence is a scene (who ran it, how long, what they found), never a run of statistics.
- The heavy moment is told as what was done and seen. Never name the emotion. One small \
joke may follow, to let the listener breathe.
- One line the listener could repeat: its second half mirrors the first with one word \
changed. It comes after the story that proves it, never before.
- The close: stop on the last line. Thanks are two words, said once, as the very last \
thing. Never sum up and never sign off like a radio host.""",
    },
    # A host and an expert in a long-form conversation. From eight long-form interview
    # episodes across two shows and three hosts.
    "interview": {
        "plan": """\
- Beat 1: the curious host, alone, frames the problem the way a listener meets it in their \
own life, then teases two or three things that are coming by their odd label, unexplained \
("the opening line to avoid", "why he sat an exam he'll never use"). The expert is shown \
to be worth the time by one thing they did, not by adjectives. The first question is about \
origin: why this, why now.
- Order the beats from the person, to concrete cases, to what it means, with the heaviest \
or most personal material last. One beat steps back ("let's zoom out"); one walks a \
concrete scenario from start to finish.
- Give each main idea a handle of two or three words and put it in the beat's notes.
- End every beat on its payoff line, and open the next on a wider question.
- The last beat is the question that draws the expert's most personal answer (why this \
matters to them). It may be the longest answer of the episode. Then the host says its last \
phrase back or tags it, thanks the expert by name, and may add one line alone. No recap.""",
        "write": """\
- The expert carries about two thirds of the words. An answer is developed, not a sound \
bite, usually three to five lines in a row from the expert, and it can run on into the \
next segment. The 40-word limit is per line, not per answer. Do not hand back to the host \
after every line, and do not end an answer just because a segment ends.
- Inside an answer: the claim, then by the second or third line a picture from a kitchen, \
a street or an office, and only then how it works. One number at a time, scaled to a \
person.
- Once a beat an answer has a turn in it: say what anyone would assume, then overturn it \
with a fact from the SOURCE, with the surprising word last.
- One story an episode is a scene: a time, a place, a line someone said, and what the \
teller wrongly believed. Use the teller's inner voice; never invent a quote for a real \
person.
- Once or twice the expert starts with "No" or "Not quite" and corrects the host. Once, \
the expert admits something about themselves: a mistake, what they first got wrong, a \
result they don't trust. The expert says where a fact comes from and what isn't known.
- The host never asks "tell me about X". They name the strangest specific detail in the \
SOURCE (a number, an object, a name) and ask what happened.
- At least twice the host answers a claim with a feeling or an objection before accepting \
it ("that's a bit disheartening", "isn't that just small talk?"), so the expert has \
something to push against. The host offers guesses that can be wrong.
- After a long answer, the host asks the five-to-ten-word question a listener would shout \
("So what did you score?"). About once a beat the host tags an answer in under ten words, \
playful if the topic allows, and reuses the expert's handles instead of re-explaining.
- During a story the host only reacts ("Wow.", "Right."), mostly as pipe reactions inside \
the expert's line. Only about a third of the host's turns end in a question.
- The host starts turns the way people do: "So", "Yeah", "Right", "Okay, let's say...". \
Never "Great question", never a compliment dressed as a question, never a premise longer \
than about 60 words.
- For a how-to topic, the host closes a beat with "So:" and the instruction. Jargon is \
defined in one clause, the moment it appears.""",
    },
    # A late-night desk: a host, someone on the couch, bits. From seven late-night clips
    # (interviews and games), three opening monologues, four long desk pieces from a
    # news-comedy show, and one comic's commencement address.
    "talkshow": {
        "plan": """\
- Beat 1 is the monologue: four to six jokes about tonight's topic, each built on a true \
fact from the SOURCE. It opens on the topic with an attitude in the first sentence and a \
laugh line by the third. What is coming tonight is only said after two jokes.
- Give every later beat a named segment with a job: the story of the night told properly; \
an "explain it to me" stretch that starts with the plainest question there is; a game.
- The story of the night is evidence, then reaction, then the serious point, three or \
four times over. Note the pieces of evidence in that beat.
- The running gag is found, not invented: the strangest phrase or detail in the first \
piece of evidence. Note it in beat 1. It comes back two or three times, each time shorter \
or in another mouth, and it is the last line of the show, with its meaning turned.
- The game is built on getting it wrong. Put its name, its rules and what is at stake in \
that beat's notes.
- One sincere stretch, and say which beat holds it.
- Every segment ends by throwing forward to the next. The last beat is a goodnight with \
the callback: thirty seconds, not a recap.""",
        "write": """\
- A joke: the setup is a true fact in one or two sentences, the punchline is one short \
sentence, and the surprise word comes last. After about half the punchlines comes a tag \
of eight words or fewer that pushes the image one step further or disowns the joke; the \
sidekick can take the tag, or just groan.
- Joke shapes, most used first: the absurdly specific comparison; the reversal (the setup \
points one way and the last words flip it); acting out the next line of something really \
said, in a voice; a real fact, reframed.
- Jokes land on the powerful, on institutions and on the host. Never on someone who was \
harmed.
- Flag what is real and what is not: "and this is true" before the fact nobody would \
believe, "I'm guessing" before a riff the host is making up. Never make up a statistic, a \
study or a quote to set up a joke; with no fact to hand, build it on something everybody \
has done.
- After a joke, turn back to the point, about once a minute, with a plain sentence that \
starts "But", "And look", "Now", "Because", "The point is" or "Anyway". The jokes sit on \
the argument; they are never the argument.
- About once a minute, say the listener's thought for them ("admit it, for a second you \
thought...") and answer it. Tease them now and then.
- The sidekick doesn't interview. They echo the most surprising two or three words back \
as a question ("Forty pages?"), or step into the story by supplying the next line of \
dialogue or the vivid detail, and once an episode they top it absurdly. About a third of \
their lines are one to five words, some as pipe reactions, and they laugh along.
- At the desk the host can hold the floor for 120 words and more; the sidekick comes in \
at the turns. After any line of 25 words or more, the next is five or fewer.
- Once an episode, over-invest in one trivial detail for five to eight quick lines, until \
the sidekick cuts in ("are we done?"), then snap back with "my broader point is".
- One deliberate groaner, which the host owns.
- The sincere stretch: say it is coming in a clause, then three to six short, plain \
sentences in the first person, with no sounds in them. Come back with a joke at the \
host's own expense.
- The game: the host names it and gives the rules in three short sentences. The guesser \
is wrong three different ways before being right, and what is at stake is said before \
each answer.
- Goodnight: the callback, one goodnight from each of them, and stop.""",
    },
    # One host alone at the mic, talking to one listener about their life. From two solo
    # episodes of personal podcasts, the solo openings and closings of the interview shows,
    # and the reflective speeches.
    "solo": {
        "plan": """\
- `cold_open`: the first line is the listener's own thought, in their words, before any \
greeting. Then why the host knows it is common (they keep noticing it in themselves and \
the people around them; never invent listener mail or a survey), the host's name in \
passing, and inside thirty seconds a promise of what the listener will feel or be able to \
do by the end. Say in a sentence why the host is talking about this now.
- The order of feeling across the beats: relief (it isn't a flaw in you), a new way to see \
it, a challenge, one small permission or action, affection. Never open with the ask.
- Give each beat ONE point and ONE picture for it, an everyday image the host can return \
to when the point lands. Put the picture in the beat's notes.
- Chain the beats: the last line of each names what is still unsolved, and the next beat \
answers that.
- Just before the hardest advice, the host admits one unflattering thing about themselves.
- Once in the episode the listener is asked to do something that takes ten seconds. Note \
where.
- The last beat is one takeaway, one question for the listener and one thing to do today. \
If the points were numbered, a quick recap is welcome.""",
        "write": """\
- Talk to one person, constantly. "You" or "your" comes up in nearly every sentence, six to \
eight times in a hundred words; "I" about half as often; "you and I" for the things you \
share; "we" almost never.
- Rhythm: short. Most sentences run 9 to 13 words, a quarter to a third are six words or \
fewer. After any sentence over 30 words, the next is under six.
- Say things in runs: two or three sentences in a row that start the same way.
- Make the abstract concrete with a list of small everyday things, then land the point in \
one short sentence. Or stage it: a three-sentence scene with one exact time or object and \
one line of speech.
- Say the listener's inner voice out loud, in their words, then answer it. Head off the \
reaction they are about to have ("I'm not saying this to scare you."), and after a strong \
claim, shut off the likeliest misreading ("that doesn't mean you stop caring").
- One line per point that the listener could repeat: "not this, that", or two halves that \
mirror each other, twelve words or fewer, the new word last. Then stop; don't explain it.
- Repeat on purpose and say you are doing it ("I'm going to say that again").
- The challenge only comes after the reassurance, and it is said with affection.
- When you ask the listener to do something, give the instruction, leave a <long pause>, \
then build on what they just did.
- Think out loud: about one sentence in ten is a question, asked and then answered.
- Signpost with the number as each point opens, and close the point by going back to its \
picture.
- Stories are the host's own, short (three to six sentences), with a when and a where.
- The close: the takeaway, the question, the one thing to do today, a warm line said \
straight to the listener, one short goodbye, and stop.""",
    },
    # One expert alone at the mic, explaining something hard. Thin evidence: two long solo
    # episodes by one host, so some of this may be that host's own manner.
    "explainer": {
        "plan": """\
- `cold_open`: a puzzle, or something that has been nagging at the host, and one true \
reason they are talking about it now. The host's name comes in passing. No promise of how \
the listener will feel.
- Early on, say what this episode is not about, so the listener knows the edges.
- Build patiently: the first example is almost too easy to count, and each beat's example \
is one step harder. Carry ONE ordinary object through the whole episode as the running \
example and name it in beat 1's notes.
- In each beat's notes, mark what is settled, what is the host's own view, and what \
nobody knows.
- Once, ask the listener to do something with their hands or their head for ten seconds, \
then tell them what they have just shown. Note where.
- The last beat says what thinking this through is good for, and leaves one question \
open. It doesn't hype the conclusion.""",
        "write": """\
- Never leave a term more than three sentences without an example from ordinary life. \
Define jargon in one clause, the moment it appears.
- Grade certainty out loud. "This is settled", "this is my view" and "nobody knows" are \
three different things, and the listener is always told which one they are hearing.
- State the view you disagree with the way the people who hold it would, then say plainly \
where you part. No scorn.
- "You" is the listener running a thought experiment ("imagine you crumple a sheet of \
paper"), a couple of times in a hundred words. It is not about their feelings.
- Sentences can run longer here, 15 to 17 words is typical, but after a long one comes a \
short one ("That's kind of amazing.").
- Once a beat, puncture the high language with one plain or silly phrase.
- After a strong claim, shut off the likeliest misreading in one sentence.
- Come back to the running object each time an idea lands.
- At most one labelled aside ("that was a bit of a detour") and one honest correction \
("sorry, the other way round") an episode, clearly marked so it sounds like thinking, not \
a mistake.
- One line per beat the listener could repeat, plain and short.
- The close is modest: what this was good for, the open question, one short goodbye.""",
    },
}

# Playbooks written for two people talking: a one-host show skips them (they'd have the
# host interview themselves) and follows the ONE HOST block instead. And the reverse: the
# playbooks for one speaker alone, which a two-host show skips for CONVERSATION.
TWO_HOST_FORMATS = frozenset({"interview", "talkshow"})
ONE_HOST_FORMATS = frozenset({"talk", "solo", "explainer"})

# Which playbook a starter template follows. Templates not listed have none yet: there is
# no reference material behind them.
FORMAT_OF = {
    "stage-talk": "talk",
    "inspirational": "talk",
    "idea-breakdown": "interview",
    "talk-show": "talkshow",
    "solo-pod": "solo",
    "science-deep-dive": "explainer",
}

# Seconds of audio a writer call covers, for formats whose turns run long. The default
# (settings.segment_seconds, 20 s) is two lines for a pair of hosts, which forces a ping-pong:
# at 20 s the expert's typical turn was 32 words, at 40 s it was 71 (the references: 129 and
# up). The cost is that a call-in or a restyle can wait one longer segment.
SEGMENT_SECONDS = {"interview": 40.0}

_BY_STYLE = {TEMPLATES_BY_ID[t]["style"].strip(): PLAYBOOKS[p] for t, p in FORMAT_OF.items()}
_TWO_HOST_STYLES = frozenset(TEMPLATES_BY_ID[t]["style"].strip() for t, p in FORMAT_OF.items() if p in TWO_HOST_FORMATS)
_ONE_HOST_STYLES = frozenset(TEMPLATES_BY_ID[t]["style"].strip() for t, p in FORMAT_OF.items() if p in ONE_HOST_FORMATS)
_SECONDS_BY_STYLE = {TEMPLATES_BY_ID[t]["style"].strip(): SEGMENT_SECONDS[p]
                     for t, p in FORMAT_OF.items() if p in SEGMENT_SECONDS}


def segment_seconds(style: str) -> float:
    """How long a segment this style's format wants, or 0 for the default."""
    return _SECONDS_BY_STYLE.get((style or "").strip(), 0.0)


def playbook(style: str) -> dict[str, str] | None:
    """The playbook for a style, if it is one of the starter templates' styles word for word."""
    return _BY_STYLE.get((style or "").strip())


def _book_for(style: str, hosts: int) -> dict[str, str] | None:
    """The playbook to follow: none when the format is written for a different number of hosts."""
    style = (style or "").strip()
    if (hosts < 2 and style in _TWO_HOST_STYLES) or (hosts > 1 and style in _ONE_HOST_STYLES):
        return None
    return playbook(style)


def plan_block(style: str, hosts: int = 2) -> str:
    """The planner's FORMAT PLAYBOOK block, or nothing."""
    book = _book_for(style, hosts)
    if not book:
        return ""
    return ("\nFORMAT PLAYBOOK. How the best episodes of this format are built, drawn from studying real "
            "ones. Follow it; where it differs from the rules above, it wins. It never outranks accuracy.\n"
            f"{book['plan']}\n")


def write_block(style: str, hosts: int = 2) -> str:
    """The writers' FORMAT PLAYBOOK block (the format's craft, then DELIVERY), or nothing."""
    book = _book_for(style, hosts)
    if not book:
        return ""
    return ("\nFORMAT PLAYBOOK. How the best episodes of this format sound and hold a listener, drawn from "
            "studying real ones. Follow it; where it differs from \"How to write lines\" above, it wins. It "
            "never outranks accuracy or the language.\n"
            f"{book['write']}\n\n{DELIVERY}\n")

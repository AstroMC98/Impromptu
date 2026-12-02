"""Data shapes passed between the API, the show loop and the model layer."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


# ---- What the browser sends to start a show ---------------------------------

Gender = Literal["", "female", "male"]   # "" = let the planner decide
TRAIT_CHARS = 300                        # likes, specialties, skills
NOTES_CHARS = 20_000                     # a persona's own private context


class HostRequest(BaseModel):
    name: str = ""          # blank = let the planner name the host
    voice: str = "auto"     # "auto" = let the planner pick from the catalog; or a custom voice_... (voices.py)
    # A custom voice's stock stand-in: used on calls (the live model only speaks stock
    # voices) and whenever Google says the custom voice is gone. Filled in by voices.check_hosts.
    fallback: str = Field(default="", max_length=40)
    persona: str = Field(default="", max_length=600)  # blank = let the planner write one
    gender: Gender = ""
    likes: str = Field(default="", max_length=TRAIT_CHARS)
    specialties: str = Field(default="", max_length=TRAIT_CHARS)
    skills: str = Field(default="", max_length=TRAIT_CHARS)
    # What only this host knows: their own notes and background. It reaches the
    # writers, never listeners (see main._public_request).
    context: str = Field(default="", max_length=NOTES_CHARS)
    # The creator's own voice (voices.py, kind "own"): this host is the creator speaking for
    # themselves, and the writers keep to what the source says about them. Set by
    # voices.check_hosts from the record, never taken from the browser.
    own_voice: bool = False
    # The face of one of the creator's own personas (faces.py): the URL prefix of its frames.
    # Kept only if it is one of theirs (faces.check_hosts); anything else is dropped.
    face: str = Field(default="", max_length=240)


MAX_RULES = 8
RULE_CHARS = 240


def _clean_rules(rules: list[str]) -> list[str]:
    """Hard rules as given: trimmed, blanks and repeats dropped, each cut to RULE_CHARS."""
    out: list[str] = []
    for r in rules:
        r = " ".join(str(r).split())[:RULE_CHARS]
        if r and r.casefold() not in (o.casefold() for o in out):
            out.append(r)
    return out[:MAX_RULES]


class OutlineBeat(BaseModel):
    """A beat the planner must keep (a briefing's run of show), rather than invent."""
    title: str = Field(min_length=1, max_length=80)
    notes: str = Field(default="", max_length=600)
    minutes: float = Field(default=1.0, gt=0, le=15)


class CreatorVoice(BaseModel):
    """The creator, speaking the episode's first line in their own voice. Only the planner
    (who writes the line) and the speech step (who voices it) know about them; they aren't
    a host."""
    name: str = Field(min_length=1, max_length=60)
    voice: str = Field(max_length=80)        # their own voice_... (voices.py, kind "own")
    fallback: str = Field(default="", max_length=40)
    gender: Gender = ""
    # What the line does: "welcome" (the show intro's welcome) and/or "memo" (why they made it)
    opens: list[Literal["welcome", "memo"]] = Field(default_factory=list, max_length=2)


class ShowRequest(BaseModel):
    source: str = Field(min_length=1)
    style: str = Field(min_length=1, max_length=2_000)
    vibe: str | None = None  # a STYLE_PRESETS id, or None for a custom style
    # Set when the style came from a template or the user's saved styles.
    style_label: str | None = Field(default=None, max_length=40)
    accent: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    hosts: list[HostRequest] = Field(min_length=1, max_length=2)
    minutes: int = Field(default=10, ge=2, le=15)  # 15 minutes is the longest pod
    language: str = Field(default="English", max_length=60)
    # Display names of the files and links the source was built from.
    source_names: list[str] = Field(default_factory=list, max_length=20)
    # A fixed run of show. Empty: the planner chooses the beats.
    outline: list[OutlineBeat] = Field(default_factory=list, max_length=8)
    # Research: the hosts look things up (Google Search) when a call-in or a chapter
    # needs facts the source doesn't have. Costs extra credits.
    research: bool = False
    # How the hosts talk about the subject. expert: with authority, as their personas do.
    # regular: as people who read about it like anyone else, with their own reactions and
    # opinions (craft.STANCE_REGULAR). Works with any style or template.
    stance: Literal["expert", "regular"] = "expert"
    # Say on air where facts come from (an outlet, a study, who found it). Off: the hosts
    # use what they know and what they look up without naming where it's from
    # (craft.NO_CITE); the sources are still listed with the pod.
    cite: bool = True
    # recorded: written and voiced ahead of time (a voice memo's pod), so the
    # prompts leave out call-ins and the other live-only rules.
    mode: Literal["live", "recorded"] = "live"
    # Shape the planner and writers give the episode. Set by the server for memo
    # pods; private like a persona's notes (see main._public_request).
    direction: str = Field(default="", max_length=4_000)
    # From the creator's saved show intro, if the pod uses it (set by the server):
    # the hosts welcome listeners to the show by name and work in its intro line.
    show_name: str = Field(default="", max_length=60)
    intro_line: str = Field(default="", max_length=200)
    intro_style: str = Field(default="", max_length=40)   # a catalog.INTRO_OPENINGS id
    # The creator opens the episode in their own voice (the show intro's welcome, or a voice
    # memo's opener): one line the planner writes for them, spoken before the hosts. Set by
    # the server (voices.creator_for), never taken from the browser.
    creator: CreatorVoice | None = None
    # Hard rules: lines the creator says the hosts must never cross, whatever the style,
    # a persona or a listener asks for. Private to the creator (main._public_request).
    hard_rules: list[str] = Field(default_factory=list, max_length=40)

    @field_validator("hard_rules")
    @classmethod
    def _rules(cls, v: list[str]) -> list[str]:
        return _clean_rules(v)

    @field_validator("language")
    @classmethod
    def _default_language(cls, v: str) -> str:
        return v.strip() or "English"


Visibility = Literal["private", "connections", "public"]


class ContinueShow(BaseModel):
    """The next episode of a pod, from where it left off (POST /api/shows/{id}/continue)."""
    topic: str = Field(default="", max_length=300)   # what it should get into; empty: the hosts' first offer


class NewShow(BaseModel):
    request: ShowRequest
    live: bool = True        # False saves a draft to start later
    visibility: Visibility = "private"
    shared_with: list[str] = Field(default_factory=list, max_length=200)  # connection uids
    template: str | None = None
    album_ids: list[str] = Field(default_factory=list, max_length=20)
    tags: list[str] = Field(default_factory=list, max_length=20)
    use_show_intro: bool = True   # open with your saved show intro, if you have one


# Theme music for a pod: "auto" (your show intro's theme, else one from the library
# that suits the pod), "none", a library pack id, or "mine:<id>" (music made for
# you before). A memo pod can also ask for "generate": original music, for credits.
MUSIC_CHARS = 80


class ShowIntroIn(BaseModel):
    """A creator's own show intro: every pod they make opens with it (unless they
    switch it off for one)."""
    show_name: str = Field(min_length=1, max_length=60)
    intro_line: str = Field(default="", max_length=200)
    opening: str = Field(default="warm", max_length=40)   # a catalog.INTRO_OPENINGS id: how the hosts open
    music: str = Field(default="auto", max_length=MUSIC_CHARS)
    enabled: bool = True
    # The welcome is said in the creator's own voice (voices.py, kind "own"), then the hosts start.
    own_welcome: bool = False


class MemoOptions(BaseModel):
    """What comes with a voice memo upload (the multipart `options` field, as JSON)."""
    minutes: int = Field(default=15, ge=2, le=15)
    review: bool = False                    # stop after the outline for the owner to check
    music: str = Field(default="auto", max_length=MUSIC_CHARS)
    # Any of these overrides the format the memo suggests.
    template: str | None = None
    vibe: str | None = None
    style: str = Field(default="", max_length=2_000)
    style_label: str | None = Field(default=None, max_length=40)
    accent: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    hosts: list[HostRequest] = Field(default_factory=list, max_length=2)
    language: str = Field(default="", max_length=60)       # "" = the memo's own
    credit_as: str = Field(default="", max_length=40)      # "" = your first name
    use_show_intro: bool = True
    open_in_my_voice: bool = False          # the first line is yours, in your own voice
    visibility: Visibility = "private"
    shared_with: list[str] = Field(default_factory=list, max_length=200)
    album_ids: list[str] = Field(default_factory=list, max_length=20)
    tags: list[str] = Field(default_factory=list, max_length=20)
    client_duration_s: float | None = Field(default=None, ge=0, le=7_200)


class BeatEdit(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    notes: str = Field(default="", max_length=600)


class ProduceMemo(BaseModel):
    """The owner's changes to a memo pod's outline before it's made. Omitted = unchanged."""
    title: str | None = Field(default=None, max_length=70)
    beats: list[BeatEdit] | None = Field(default=None, min_length=3, max_length=10)
    excluded_findings: list[int] | None = Field(default=None, max_length=20)
    minutes: int | None = Field(default=None, ge=2, le=15)
    music: str | None = Field(default=None, max_length=MUSIC_CHARS)


class ShareSettings(BaseModel):
    visibility: Visibility
    shared_with: list[str] = Field(default_factory=list, max_length=200)


class Organize(BaseModel):
    """Which of your albums a pod sits in, and its tags. Omitted = unchanged."""
    album_ids: list[str] | None = Field(default=None, max_length=20)
    tags: list[str] | None = Field(default=None, max_length=20)


# ---- What a user keeps for reuse --------------------------------------------

class PersonaIn(BaseModel):
    """A saved persona, as edited. Its drawn face (`face`, `face_made`: faces.py) is kept on the
    stored item by the face endpoints, never set from here."""
    name: str = Field(min_length=1, max_length=40)
    persona: str = Field(min_length=1, max_length=600)
    voice: str = "auto"
    gender: Gender = ""
    likes: str = Field(default="", max_length=TRAIT_CHARS)
    specialties: str = Field(default="", max_length=TRAIT_CHARS)
    skills: str = Field(default="", max_length=TRAIT_CHARS)
    context: str = Field(default="", max_length=NOTES_CHARS)


class AlbumIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=1000)
    visibility: Visibility = "private"
    accent: str = Field(default="#6A4FB0", pattern=r"^#[0-9A-Fa-f]{6}$")


class StyleIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    prompt: str = Field(min_length=1, max_length=2_000)
    accent: str = Field(default="#2F6BD0", pattern=r"^#[0-9A-Fa-f]{6}$")


class RulebookIn(BaseModel):
    """A named set of hard rules its owner keeps, to bring into any pod or call."""
    name: str = Field(min_length=1, max_length=40)
    rules: list[str] = Field(min_length=1, max_length=40)

    @field_validator("rules")
    @classmethod
    def _rules(cls, v: list[str]) -> list[str]:
        cleaned = _clean_rules(v)
        if not cleaned:
            raise ValueError("A rulebook needs at least one rule.")
        return cleaned


class SetupIn(BaseModel):
    """A whole pod setup its owner keeps under a name: everything on the New pod screen but
    the topic. Bringing one in fills the screen; nothing here reaches a prompt by itself."""
    name: str = Field(min_length=1, max_length=40)
    pick_kind: Literal["preset", "style", "template", "own"] = "preset"
    pick_id: str = Field(default="", max_length=80)      # a vibe, one of your styles, or a template
    own: str = Field(default="", max_length=2_000)       # a style described on the spot
    hosts: list[HostRequest] = Field(min_length=1, max_length=2)
    minutes: int = Field(default=10, ge=2, le=15)
    language: str = Field(default="English", min_length=1, max_length=40)
    research: bool = False
    cite: bool = True
    stance: Literal["expert", "regular"] = "expert"
    hard_rules: list[str] = Field(default_factory=list, max_length=40)
    visibility: Literal["private", "connections", "public"] = "private"

    @field_validator("hard_rules")
    @classmethod
    def _rules(cls, v: list[str]) -> list[str]:
        return _clean_rules(v)

    @field_validator("hosts")
    @classmethod
    def _no_private_notes(cls, v: list[HostRequest]) -> list[HostRequest]:
        # a host's private notes belong to one pod (or to a saved persona), not to a setup
        return [h.model_copy(update={"context": ""}) for h in v]


class CallSetupIn(BaseModel):
    """A whole co-host call setup its owner keeps under a name: everything on the Co-host
    screen but the topic and the notes."""
    name: str = Field(min_length=1, max_length=40)
    host: HostRequest
    mode: Literal["banter", "interview", "talkshow", "debate", "roleplay", "educate"] = "banter"
    minutes: int = Field(default=10, ge=2, le=15)
    language: str = Field(default="English", min_length=1, max_length=40)
    use_memory: bool = False
    hard_rules: list[str] = Field(default_factory=list, max_length=40)
    visibility: Literal["private", "connections", "public"] = "private"

    @field_validator("hard_rules")
    @classmethod
    def _rules(cls, v: list[str]) -> list[str]:
        return _clean_rules(v)

    @field_validator("host")
    @classmethod
    def _no_private_notes(cls, v: HostRequest) -> HostRequest:
        return v.model_copy(update={"context": ""})


class MemoSetupIn(BaseModel):
    """A voice-memo setup its owner keeps under a name: what to make of a memo, without the memo."""
    name: str = Field(min_length=1, max_length=40)
    minutes: int = Field(default=15, ge=2, le=15)
    music: str = Field(default="auto", max_length=80)       # auto | none | generate | one of your themes
    template: str = Field(default="", max_length=80)        # "" = the format the memo suggests
    review: bool = False
    language: str = Field(default="", max_length=40)        # "" = the memo's own
    open_in_my_voice: bool = False
    visibility: Literal["private", "connections", "public"] = "private"


class VoiceDesignIn(BaseModel):
    """Describe a voice (voices.design): what it's called, how it sounds, female or male, an accent."""
    label: str = Field(default="", max_length=40)
    description: str = Field(min_length=8, max_length=600)
    gender: Literal["female", "male"]
    accent: Literal["american", "british", "filipino", "australian", "indian"] = "american"


class VoiceAdjustIn(BaseModel):
    instruction: str = Field(min_length=3, max_length=300)


# ---- What the planner returns -----------------------------------------------

class Host(BaseModel):
    name: str
    persona: str
    voice: str
    fallback: str = ""      # a custom voice's stock stand-in (see HostRequest.fallback)
    gender: str = ""
    own_voice: bool = False  # the creator, speaking for themselves (see HostRequest.own_voice)
    likes: str = ""
    specialties: str = ""
    skills: str = ""
    # A face: the URL prefix of its frames, <face>/closed.jpg and so on. A house host's (house.py)
    # is filled in by name wherever a Host is made; a persona of your own with a drawn face
    # (faces.py) brings its own on the HostRequest. Blank: the client draws the voice shape.
    face: str = ""

    @model_validator(mode="after")
    def _house_face(self) -> "Host":
        if not self.face:
            from . import house   # here, not at the top: house reads settings, the models don't
            self.face = house.face_for(self.name)
        return self


class Beat(BaseModel):
    title: str
    notes: str
    minutes: float = 0.0     # planned length; drives pacing and the chapter bar
    research: str = ""       # with Research on: a search for what the source lacks here


class ShowPlan(BaseModel):
    title: str
    tagline: str
    about: str = ""
    hosts: list[Host]
    beats: list[Beat]
    # The show's first lines, written with the plan so audio can start without
    # waiting on a writer call. Empty means the writers open the show.
    cold_open: list["Line"] = []
    # The creator's own first line, before the cold open (ShowRequest.creator): spoken in their
    # own voice. Kept apart from the cold open so an edited outline, which drops the cold
    # open, still opens with it.
    opener: "Line | None" = None
    # Pre-voiced lines (REACTION_KINDS): the `close`, one sentence a host says if the show
    # has to stop before its written sign-off, voiced ahead of time so it can play at once.
    reactions: list["Reaction"] = []


InterruptKind = Literal["ask", "deeper", "steer", "move_on"]
INTERRUPT_KINDS = ("ask", "deeper", "steer", "move_on")


REACTION_KINDS = ("close",)


class Reaction(BaseModel):
    speaker: str
    kind: str          # an InterruptKind, or "close"
    text: str


class InterruptNote(BaseModel):
    """The producer's note to the hosts (ask | deeper | steer | move_on), as the writer is
    told it: to turn toward in this segment, or, a segment later, to carry on from."""
    kind: str
    text: str = ""


# ---- What the writer returns for each chunk of dialogue ---------------------

class Line(BaseModel):
    speaker: str
    text: str
    style: str = ""


class ResearchRequest(BaseModel):
    comment_id: int
    query: str


class SegmentDraft(BaseModel):
    lines: list[Line]
    addressed_comment_ids: list[int] = []    # call-ins this segment actually answers
    deferred_comment_ids: list[int] = []     # acknowledged on air, answered later
    used_context_ids: list[int] = []
    declined_comment_ids: list[int] = []
    research_requests: list[ResearchRequest] = []
    beat_complete: bool = False
    # On the final segment: what the hosts offered to cover next time, as short topics. The
    # show keeps them, and "continue from here" offers them for the next episode.
    next_up: list[str] = []


# ---- What a voice memo becomes (see memo.py) ----------------------------------

class MemoBrief(BaseModel):
    """What the model heard in a voice memo: the makings of an episode."""
    usable: bool                     # False: no speech, or nothing a show could be built on
    reason: str = ""                 # why not, for the creator
    language: str = "English"
    transcript: str = ""             # tidied but faithful; for the owner only
    working_title: str = ""
    thesis: str = ""                 # the core idea or question
    key_ideas: list[str] = []
    questions: list[str] = []        # what the creator wondered about
    claims_to_check: list[str] = []
    research_queries: list[str] = []
    tone: str = ""
    music_mood: str = "warm"         # a catalog.MUSIC_MOODS entry
    format: str = "idea-breakdown"   # a catalog.TEMPLATES id


class Finding(BaseModel):
    id: int = 0                      # [R1] in the episode's source
    claim: str
    outlet: str                      # who says so: a publication, institution or site
    date: str = ""
    answers: list[int] = []          # the memo's questions it speaks to (1-based)
    confidence: Literal["solid", "mixed", "thin"] = "solid"
    # Whether its figure is on a cited page (app/factcheck.Check.public): status found,
    # near, unread or none, the page's own sentence, and where it is. None = not checked.
    check: dict | None = None


class WebSource(BaseModel):
    title: str
    url: str
    domain: str


class ResearchDossier(BaseModel):
    """What live research turned up. Searches, cited pages and suggestions are
    read from the grounded response itself, not from what the model says."""
    ok: bool = False
    summary: str = ""
    findings: list[Finding] = []
    disagreements: list[str] = []
    unanswered: list[str] = []
    queries: list[str] = []
    sources: list[WebSource] = []
    # Google's Search Suggestions (HTML). The grounding terms want them shown with
    # the results to the user who asked, so only the pod's owner sees them.
    search_suggestions: list[str] = []
    searched_at: float = 0.0


# ---- Material handed to the hosts mid-show ----------------------------------

ContextKind = Literal["text", "file", "link", "photo", "research"]
ContextWhen = Literal["now", "next", "background"]


class ContextItem(BaseModel):
    """Something the producer or a listener handed the hosts while the show is live."""
    id: int = 0
    kind: ContextKind
    name: str
    text: str
    when: ContextWhen = "now"
    cite: bool = True
    added_by: str = ""
    from_creator: bool = False
    beat_at_add: int = 0
    at: int = 0              # live playhead (samples) when it was added
    # dropped: it came attached to a call-in that was declined or removed
    status: Literal["pending", "background", "used", "dropped"] = "pending"
    used_seq: int | None = None
    comment_id: int | None = None
    # photos: how it relates to the show, judged when it was described
    # (on_topic | tangent | unrelated; "" for anything not judged). A listener's unrelated
    # item waits for the next chapter and gets one warm line (prompts.TANGENT_NOTE).
    relevance: str = ""
    # research: the chapter it was looked up for (it waits for that chapter), and
    # what it rests on. Search suggestions are Google's chips, shown with the result.
    for_beat: int | None = None
    sources: list[dict] = []          # {title, url, domain}
    checks: list[dict] = []           # research: its figures looked for on those pages (factcheck)
    queries: list[str] = []
    search_suggestions: list[str] = []

    def public(self) -> dict:
        data = self.model_dump(exclude={"text"})
        data["chars"] = len(self.text)
        return data


class ContextBrief(BaseModel):
    """How a context item is referred to in the writer's per-segment request."""
    id: int
    name: str
    kind: str
    added_by: str
    from_creator: bool
    cite: bool


# ---- Everything the writer needs to know for the next segment ---------------

class ListenerComment(BaseModel):
    id: int
    name: str
    text: str
    attachment: ContextBrief | None = None
    research: ContextBrief | None = None     # what the research desk found for it
    research_failed: bool = False            # it looked, and came back empty
    returning: str = ""                      # what the hosts remember about this caller (memory.py)
    check: bool = False                      # "Check that": the listener doubts a claim and wants it verified


class SegmentContext(BaseModel):
    transcript: list[Line]
    beat_index: int
    beat_lines_written: int
    beat_lines_target: int
    elapsed_minutes: float
    target_minutes: int
    comments: list[ListenerComment]
    promised: list[ListenerComment] = []     # call-ins the hosts said they'd come back to
    research_on: bool = False                # the pod has Research on
    research_left: int = 0                   # lookups still allowed
    must_end: bool
    fast_close: bool = False            # must_end for the producer's "end now": two lines, no recap
    lines_wanted: int
    words_wanted: int = 0               # the segment's length budget; 0 = lines only
    style_change: str | None = None
    context_now: list[ContextBrief] = []
    context_chapter: list[ContextBrief] = []
    hearts: int = 0
    beats_left: int = 0                 # beats after the current one
    planned_minutes_left: float = 0.0   # what the plan gives those beats
    direction: InterruptNote | None = None      # the producer's note: finish the thought, then turn toward it
    bridge: InterruptNote | None = None         # the last segment turned toward a note: carry on that way


# ---- Co-hosting: you talk live with an AI co-host (see cohost.py) ------------

CohostMode = Literal["banter", "interview", "talkshow", "debate", "roleplay", "educate"]


class CohostRequest(BaseModel):
    host: HostRequest                     # the AI co-host, usually one of your personas
    mode: CohostMode = "banter"
    topic: str = Field(min_length=1, max_length=2_000)
    # Material for the co-host to draw on: given whole up to settings.cohost_source_chars,
    # past that as a brief plus a lookup over the rest (notes.py).
    notes: str = Field(default="", max_length=400_000)
    notes_names: list[str] = Field(default_factory=list, max_length=20)
    your_name: str = Field(default="", max_length=40)   # blank = your account name
    minutes: Literal[5, 10, 15] = 10
    language: str = Field(default="English", max_length=60)
    # Memory, for this call only: the co-host is given what you've approved for them to
    # remember, and proposes new memories afterwards for you to approve (memory.py).
    use_memory: bool = False
    # Hard rules for the call: see ShowRequest.hard_rules.
    hard_rules: list[str] = Field(default_factory=list, max_length=40)

    @field_validator("hard_rules")
    @classmethod
    def _rules(cls, v: list[str]) -> list[str]:
        return _clean_rules(v)

    @field_validator("language")
    @classmethod
    def _default_language(cls, v: str) -> str:
        return v.strip() or "English"


class CohostNotes(BaseModel):
    """Long notes sent ahead from the setup screen, so their brief is ready by the call."""
    notes: str = Field(max_length=400_000)


class NewCohost(BaseModel):
    request: CohostRequest
    visibility: Visibility = "private"
    shared_with: list[str] = Field(default_factory=list, max_length=200)
    # Open with the creator's saved show intro (name, intro line, theme) if they have one.
    use_show_intro: bool = True


class EditChapter(BaseModel):
    title: str
    notes: str = ""
    start_turn: int = 0


class EditPlan(BaseModel):
    """The editor's notes on a recorded call: what to call it, and what to cut."""
    title: str
    tagline: str = ""
    about: str = ""
    chapters: list[EditChapter] = []
    cut_phrases: list[int] = []   # your phrases to cut (false starts, mic checks, ...)
    drop_turns: list[int] = []    # co-host turns that only answered something cut

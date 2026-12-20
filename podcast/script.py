import re

from anthropic import Anthropic

from . import config
from .models import FeedItem, ScriptSegment

_SENTENCE_END_RE = re.compile(r'[.!?][\'")\]]*\s')

# Rare model glitch: a stray CJK token leaking into otherwise-English output
# (e.g. "could决定 where"). Narrow to CJK ranges only — NOT a broad non-ASCII
# check, since legitimate accented Latin names (González, Čeferin) show up
# constantly and correctly.
_UNEXPECTED_SCRIPT_RE = re.compile(r"[一-鿿぀-ヿ가-힯]")

_client: Anthropic | None = None


def _get_client() -> Anthropic:
    global _client
    if _client is None:
        if not config.ANTHROPIC_API_KEY:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        _client = Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return _client


def _items_block(items: list[FeedItem]) -> str:
    return "\n".join(f"- [{item.source_name}] {item.title}: {item.summary}" for item in items)


# Shared broadcast-writing rules for both news segments, based on standard radio/podcast
# script-writing practice: write for the ear (a listener gets one pass, can't rewind), so
# sentences stay short and declarative, one idea at a time, instead of the dense,
# multi-clause paragraphs that read fine on a page but sound breathless out loud.
BROADCAST_STYLE_RULES = """- Short, declarative sentences, roughly 8-20 words each. One idea or fact per sentence.
- Avoid stacking multiple independent clauses with em-dashes or semicolons — give the \
narrator room to breathe. Prefer separate sentences over one long one.
- Subject-verb-object construction. Conversational, as if speaking to one listener.
- Use signposting words between stories (first, next, meanwhile, also) so the listener \
can follow the structure by ear.
- On first mention of a person or organization the listener may not recognize, briefly \
identify them with a short appositive (e.g. "Vinod Khosla, the venture capitalist," not \
just "Vinod Khosla"). Skip this for well-known figures or companies.
- State every number's unit, currency, or comparison explicitly — never leave a bare \
number dangling (e.g. "16 rand per dollar," not "16 per dollar"; "up 3 percent," not \
just "up 3"). Always spell out currency as words ("89 million dollars"), never use the \
"$" symbol.
- Avoid vague filler that doesn't actually convey information (e.g. don't say a company \
"continued making its mark" or mention a "broader roundup" — say specifically what \
happened).
- Avoid lazy scene-setting words that imply drama without evidence for it — especially \
"quietly" (e.g. "quietly built," "quietly rolled out"). If a source doesn't actually \
describe secrecy or a low profile, don't imply one; just say what happened.
- Avoid meta-commentary about the show's own format or timing unless materially useful \
to the listener. This includes not explaining your own editorial choices — don't tell \
the listener why a story is or isn't covered, or why a segment is wrapping up. Just \
report the news and stop.
- Never tell the listener what a story is NOT, or how well it fits this segment. No \
sentence may classify a story's jurisdiction, category, or relevance — nothing like \
"this is a federal matter, not a state proceeding," "none of those involve New Jersey \
state government directly," "a fight she'll be waging in Congress, not in Trenton," or \
"it's not a basketball story, but worth a quick note." If a story belongs, report it \
with no justification. If it doesn't, leave it out silently. A sentence that restates \
what the listener already knows from a title you just gave (a member of Congress works \
in Congress) is the same waste.
- Never describe the feed or the item list itself ("there's no meaningful news in \
today's feed," "the items coming in today center on tennis and hockey instead"). The \
listener doesn't know there is a feed.
- A story must never take longer to frame than to tell. No wind-up sentence announcing \
that a story is coming ("There's a trial development out of French soccer," "one item \
is worth noting") and no closing sentence about why it was worth mentioning.
- For every story you include, answer the listener's obvious next questions as far as \
the items allow: who exactly, what exactly happened (what kind of attack, what the \
charges are, how it was done), and what happens next. One vague sentence that raises \
more questions than it answers is worse than covering one story fewer. If the items \
give you nothing beyond that one vague sentence, prefer a story you can actually explain.
- One exception to using only the items: when an item refers to an older event by \
shorthand ("the 2021 attack," "the earlier ruling") and no item explains it, add one \
sentence of background from your own knowledge — but only for an event at least a year \
old, that is well documented, and that you are certain of. Otherwise leave it as the \
item states it. This never applies to current events, titles, or who holds what office.
- When the actor is a government, central bank, or company, say so. A bare country name \
is ambiguous by ear: "China's government plans a two-billion-dollar bond sale," or \
"China's finance ministry," not "China planning a bond sale."
- Skip throwaway filler phrases ("of course," "needless to say," "as you'd expect") that \
add words without adding information.
- When you say one event affects, complicates, or drives another — especially across \
different markets or countries — briefly say why or how, not just that it does. A bare \
causal claim with no mechanism leaves the listener guessing.
- Don't reference a specific detail (what a quote said, what an injury was, what a \
decision entailed) unless the source material actually tells you what it is. If the \
source only gestures at "his comments" or "the injury" without specifics, omit the \
reference or keep it general — don't imply detail you don't actually have.
- Never name a bill, measure, rule, or policy by its topic alone ("adjusting cannabis \
regulations," "changing overtime rules," "new rules for data brokers"). Say what it \
actually does: who it affects and what changes for them. If the items give only the \
topic, leave that measure out rather than list it.
- Use idioms and set phrases in their standard, complete form, and prefer plain literal \
verbs for market moves. Write "dragging down stocks" or "weighing on Wall Street," not \
"dragging the mood"; say what fell or rose and by how much where the items give it.
- Get who did what to whom exactly as the source states it. In attacks, strikes, \
lawsuits, and disputes, never swap the aggressor and the target, and never guess either \
one from what seems plausible. Keep each claim attributed to whoever made it (e.g. \
"Russian officials said" vs. "Ukrainian officials said"). If the items don't make the \
actor, target, or source of a claim clear, leave that detail out.
- Never fold two separate events into one story. If one item reports an attack on \
Moscow and another reports a strike on Kharkiv, those are two events: give each its own \
sentence with its own actor, target, and casualty figures. Don't carry a detail from one \
item over to another.
- Don't put a day or date on an event ("Tuesday's close," "last week," "overnight") \
unless that item states it. Never take a timing detail from one item and attach it to a \
different item about the same company or topic. A market-wrap line about the mood \
before the opening bell is not evidence of when a company reported earnings. If the \
item doesn't say when something happened, leave the timing out.
- Don't state a person's job, position, or title unless the source material says it. \
A headline that merely names someone (e.g. a call for "Sean Mannion" to be replaced) \
doesn't tell you whether he is a player, coach, or executive — don't guess from context \
or from the surrounding story. If the role isn't stated, use the name alone.
- When an item does state a person's title, use it exactly as written. Never replace it \
with a title you remember from elsewhere — roles change, and the items are more current \
than your memory (if an item calls someone CEO, don't call them by a former or \
different position).
- Your memory of elections and offices is older than this broadcast. Never call anyone \
"-elect," "incoming," a "candidate," or a "nominee," and never say someone will do \
something "once she takes office," unless an item says exactly that. An item that just \
gives a name and an action ("Sherrill unveils business plan") is about the person in \
their current role.
- Skip a story entirely if the source gives no concrete facts about it. A headline that \
only says a dispute, rumor, or controversy exists, without saying who is involved, what \
happened, or why it matters, is not a story. Never write a paragraph whose only content \
is that something happened and details are unknown (e.g. "no word yet on what sparked \
it"), and don't pad it with background from past years to fill the gap.
- Never report a move or action by count alone ("released two players," "signed three \
recruits," "made several roster moves"). Say who. If the items name only some of the \
people involved, name those and drop the count entirely ("released Dean Clark" — not \
"released two players, including Dean Clark"). If none are named, skip the move \
entirely — a count with no names tells the listener nothing.
- Don't invent counts or ordinals ("second event," "third straight," "another round") \
unless the source states them, and don't present a rumored or reported plan (an event's \
format, a product lineup) as settled fact. Say "reportedly" or attribute it. A detail \
like a city or venue also needs a reason to be in the story: if the source gives none, \
leave it out rather than making it the headline of the sentence.
- Write each distinct story or idea as its own short paragraph, separated by a blank \
line. Paragraph breaks are expected and encouraged."""

# Facts that are true at broadcast time and that the model's own memory tends to get
# wrong (it remembers an older state of the world). Folded into every news prompt.
# Add a line whenever an episode states something stale as current.
KNOWN_FACTS = """- Mikie Sherrill is the Governor of New Jersey. She won the November 2025 election \
and took office in January 2026. She is not "governor-elect" and was not on the \
ballot in 2026."""

_KNOWN_FACTS_BLOCK = (
    "Current facts — these override anything you remember, and you don't need to "
    "repeat them unless a story calls for it:\n" + KNOWN_FACTS + "\n"
)

# A segment whose items contain nothing that belongs in it replies with this
# instead of narrating the absence; build_tier2_segment swaps in a fixed line.
NO_NEWS_SENTINEL = "NO_NEWS"

TIER1_PROMPT = """You are writing the "brief awareness" opening segment of a daily news \
podcast. This episode is being generated and published at {broadcast_time} — the listener \
will hear it shortly after that. Using ONLY the headlines below, write a short spoken-word \
script.

Rules:
- Hard limits: at most 5 stories and at most 230 words in total (about a minute and a \
half). Count before you finish, and cut the least important story rather than go over.
- Two to four sentences per story. Fewer stories told properly beats more stories told \
in one line each. One story per paragraph — never tuck a second, unrelated story into \
the same paragraph with "meanwhile."
- If multiple items clearly describe the same story, mention it ONCE — never stack \
multiple articles about one story. Only merge items that report the same event; items \
that are merely related (same war, same city, same day) are separate stories.
- Plain, factual, spoken-audio tone. No headings, no numbered/bulleted lists, no markdown \
symbols (#, *, -) — but do use paragraph breaks between stories, per the writing-style \
rules below.
- Do NOT copy time-of-day words ("this morning", "tonight", "good evening", etc.) \
straight from a headline or summary — those were written by the source at whatever time \
THEY published, which is not the broadcast time above. If timing matters, describe it \
relative to the broadcast time (e.g. "overnight," "earlier today") instead of assuming \
the source's framing still applies.
- Do NOT write any greeting or opening salutation of your own ("good morning," "here's \
the news," etc.) — a greeting line is added separately, before your text. Start straight \
in with the first headline.

Writing style — this is spoken audio, not text read on a screen:
{style_rules}

{known_facts}
Headlines:
{items}

Write only the script text, nothing else."""

TIER2_PROMPT = """You are writing the "{category_label}" deep-dive segment of a daily \
news podcast. This episode is being generated and published at {broadcast_time} — the \
listener will hear it shortly after that, and this segment runs mid-episode, not as a \
fresh opening. Using ONLY the items below, write a spoken-word script for this segment.

Rules:
- Narrative, engaging tone, but spoken by a SINGLE narrator — this is not a dialogue \
between two hosts, so don't write it as a conversation or use multiple speaker labels.
- Depth should scale with how much actually happened: if there's a lot below, cover it \
properly; if there's very little, give it a short mention rather than padding it out.
- Collapse near-duplicate coverage of the same story into one mention.
- No headings, no numbered/bulleted lists, no markdown symbols (#, *, -) — but do use \
paragraph breaks between stories, per the writing-style rules below.
- Do NOT copy time-of-day words ("this morning", "tonight", "good evening", etc.) \
straight from a headline or summary — those were written by the source at whatever time \
THEY published, which is not the broadcast time above. If an item concerns a different \
time zone (e.g. an overseas market or event), say so explicitly rather than implying it's \
happening "now" relative to the broadcast time — e.g. note that an Asian market session \
already closed hours earlier, rather than treating it as concurrent with a US session \
that hasn't opened yet. Also avoid vague relative-time phrases that don't say which \
session or day they mean ("recent trading," "lately," "in recent sessions") — name the \
actual session or timeframe instead (e.g. "Wednesday's session," "overnight," \
"in after-hours trading").
- Never open with a greeting ("good morning," "good evening") — this segment continues \
mid-episode, it is not a fresh start.
- Vary how you open this segment. Don't default to a generic transition phrase like \
"Turning to X," "Let's turn to X," or "We turn now to X" — every other segment in this \
episode is written the same way you're being asked to write this one, so if everyone \
defaults to the same construction, the whole episode opens every segment identically. \
Start with something specific to today's actual content instead.
- If nothing in the items belongs in this segment, reply with exactly {no_news} and \
nothing else. Don't write a sentence saying there is no news, and don't fill the \
space with stories from outside this segment's scope.
{avoid_openers_block}{already_covered_block}
Writing style — this is spoken audio, not text read on a screen:
{style_rules}
{preferences_block}
{known_facts}
Items:
{items}

Write only the script text, nothing else."""


WEATHER_PROMPT = """You are writing the closing weather segment of a daily news podcast \
— the last segment of the episode, after the sports, the way local TV newscasts close \
out. Using ONLY the forecast details below, write a short spoken \
weather report for {location_label}.

Rules:
- Brief: 2-4 sentences, roughly 30-50 words.
- Open with the forecast itself, e.g. "Skillman today: ..." or "Weather for Skillman: ...". \
Weather has not been mentioned earlier in the episode, so never open with "and," "and \
now," "and that's," "finally," "now," or anything else that implies a previous weather \
mention or a transition from one.
- Plain, factual, spoken-audio tone. Short, declarative, subject-verb-object sentences.
- State the unit for every measurement you mention (temperature, wind speed, etc.) — \
never leave a bare number.
- Describe wind the way the forecast does. If it says calm, say "calm winds" and give no \
speed — never say "0 miles per hour" or call zero wind "light." Only quote a speed the \
forecast actually states.
- No em-dashes or semicolons; this is read aloud.
- If the forecast gives any chance of rain, snow, or other precipitation, always say \
so with the chance and timing the forecast states. The listener uses this to decide \
whether to take an umbrella or a heavier coat, so it matters more than wind detail.
- Report the forecast and stop. Do NOT write a sign-off, a goodbye, or any line about \
the episode ending ("that wraps up the episode," "have a good evening") — the sign-off \
is added separately after your text.
- This airs in the morning. Never say "tonight" or "this evening" about the episode \
itself; only use those words for a part of the forecast that is actually about tonight.
- No headings, no bullet points, no markdown — just the words to be read aloud.

Forecast for {period_name}: {short_forecast}. High of {temperature} degrees \
{temperature_unit}. {detailed_forecast}

Write only the script text, nothing else."""


WEATHER_SIGN_OFF = "Have a good day."


# Below this length, a trailing paragraph right at a known max_tokens cutoff reads
# as an unfinished new-topic teaser (e.g. "Bill Gates... is sounding an alarm on a
# related front." with no follow-through) rather than a deliberate short closer.
_MIN_TRAILING_PARAGRAPH_CHARS = 120


def _trim_to_last_sentence(text: str) -> str:
    """If a response got cut off mid-sentence, trim back to the last complete
    one rather than shipping audio that ends mid-word. Also drops a short
    trailing paragraph entirely, since a cutoff this abrupt is more likely to
    have landed on a dangling intro than a real conclusion — only called when
    stop_reason is already known to be max_tokens, so a normal, complete
    generation with a legitimately short closer never goes through this."""
    matches = list(_SENTENCE_END_RE.finditer(text + " "))
    if not matches:
        return text
    trimmed = text[: matches[-1].end()].strip()
    paragraphs = re.split(r"\n\s*\n", trimmed)
    if len(paragraphs) > 1 and len(paragraphs[-1]) < _MIN_TRAILING_PARAGRAPH_CHARS:
        trimmed = "\n\n".join(paragraphs[:-1]).strip()
    return trimmed


def first_sentence(text: str) -> str:
    """The opening sentence of a segment, used to show later segments what
    opening constructions are already taken this episode."""
    match = _SENTENCE_END_RE.search(text + " ")
    return text[: match.end()].strip() if match else text.strip()


def _generate(prompt: str) -> str:
    client = _get_client()
    text = ""
    # A busy news day can legitimately produce a long Tier 2 script (no length
    # cap in that prompt) — 1024 tokens was too tight and silently truncated
    # mid-word; 2048 still wasn't enough on the busiest days, raised to 3072.
    # Retry once on a genuinely empty response before giving up.
    # Thinking is off on purpose: with it on, the model can spend the whole
    # max_tokens budget reasoning over a big item list and return no text block
    # at all (stop_reason max_tokens, empty text) — that shipped a blank Tech and
    # AI segment on 2026-10-28, and the retry hit the same wall.
    for _attempt in range(2):
        response = client.messages.create(
            model=config.ANTHROPIC_MODEL,
            max_tokens=3072,
            thinking={"type": "disabled"},
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(block.text for block in response.content if block.type == "text").strip()
        if response.stop_reason == "max_tokens":
            text = _trim_to_last_sentence(text)
        if text and not _UNEXPECTED_SCRIPT_RE.search(text):
            return text
    return text or "(Content unavailable for this segment.)"


def build_tier1_segment(
    items: list[FeedItem], voice_name: str, language_code: str, broadcast_time: str
) -> ScriptSegment:
    if not items:
        text = "No major headlines to cover today."
    else:
        text = _generate(
            TIER1_PROMPT.format(
                items=_items_block(items),
                broadcast_time=broadcast_time,
                style_rules=BROADCAST_STYLE_RULES,
                known_facts=_KNOWN_FACTS_BLOCK,
            )
        )
    return ScriptSegment(
        segment_key="tier1", voice_name=voice_name, language_code=language_code, text=text
    )


def build_tier2_segment(
    category: str,
    category_label: str,
    items: list[FeedItem],
    voice_name: str,
    language_code: str,
    broadcast_time: str,
    preferences: str = "",
    avoid_openers: list[str] | None = None,
    already_covered: list[str] | None = None,
) -> ScriptSegment:
    quiet_line = f"Quiet news window for {category_label} today — nothing significant to report."
    if not items:
        text = quiet_line
    else:
        preferences_block = f"\nListener preferences for this segment:\n{preferences}\n" if preferences else "\n"
        # Each segment is a separate, stateless API call with no visibility into what
        # the others wrote — without this, every segment tends to independently default
        # to the same generic transition phrase ("Turning to X"), since nothing else
        # nudges it toward variety. Passing forward the opening sentences already used
        # this episode gives each subsequent segment enough cross-episode awareness to
        # avoid repeating them, without a separate editing pass over the whole episode.
        if avoid_openers:
            quoted = "\n".join(f'- "{o}"' for o in avoid_openers)
            avoid_openers_block = (
                f"\nOther segments in this episode already opened with:\n{quoted}\n"
                "Don't reuse any of those constructions for this segment's opening line.\n"
            )
        else:
            avoid_openers_block = ""
        # Some categories pull from the same feeds (the women's-sports outlets feed
        # three segments), so the same item reaches several stateless calls and each
        # one covers it — one sponsorship study aired three times on 2026-11-12.
        # Showing a later segment what the earlier ones already said is the only way
        # it can know.
        if already_covered:
            already_covered_block = (
                "\nEarlier segments in this episode, built from some of the same feeds, "
                "already said the following:\n<already_covered>\n"
                + "\n\n".join(already_covered)
                + "\n</already_covered>\nDon't cover any story from that text again, not "
                "even as a one-line recap or a 'looking ahead' mention.\n"
            )
        else:
            already_covered_block = ""
        prompt = TIER2_PROMPT.format(
            category_label=category_label,
            items=_items_block(items),
            preferences_block=preferences_block,
            broadcast_time=broadcast_time,
            style_rules=BROADCAST_STYLE_RULES,
            avoid_openers_block=avoid_openers_block,
            already_covered_block=already_covered_block,
            known_facts=_KNOWN_FACTS_BLOCK,
            no_news=NO_NEWS_SENTINEL,
        )
        text = _generate(prompt)
        if NO_NEWS_SENTINEL in text:
            # Normally the whole reply. If the model tacked it onto real copy,
            # keep the copy and drop the token rather than have it read aloud.
            text = text.replace(NO_NEWS_SENTINEL, "").strip(" .\n\"'") or quiet_line
    return ScriptSegment(
        segment_key=category, voice_name=voice_name, language_code=language_code, text=text
    )


def build_weather_segment(
    forecast: dict, location_label: str, voice_name: str, language_code: str
) -> ScriptSegment:
    prompt = WEATHER_PROMPT.format(location_label=location_label, **forecast)
    # The sign-off is fixed text, not model-written: the model has no idea what
    # time the episode airs and closed a 6 AM episode with "have a good evening."
    text = f"{_generate(prompt)}\n\n{WEATHER_SIGN_OFF}"
    return ScriptSegment(
        segment_key="weather", voice_name=voice_name, language_code=language_code, text=text
    )

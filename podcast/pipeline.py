import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dateutil import parser as dateparser

from . import alerts, config, dedupe, fetch, rss_feed, script, state as state_module, storage, tts, weather, web_player
from .models import ScriptSegment

# The actual listening context (Skillman, NJ) — used to ground scripts in real
# broadcast time so they don't parrot a source article's own time-of-day framing.
BROADCAST_TZ = ZoneInfo("America/New_York")

CATEGORY_LABELS = {
    "nj_politics": "Local News",
    "markets": "Markets",
    "tech_ai": "Tech and AI",
    "womens_news": "Women's News",
    "philly_sports": "Philly Sports and the NFL",
    "womens_sports": "Women's Sports",
}

# Human-readable transcript headers for the non-category segments too.
SEGMENT_LABELS = {"tier1": "Top Headlines", "weather": "Weather", **CATEGORY_LABELS}

# Segment order: local news (NJ, Bucks County, Philadelphia) right after Tier 1,
# then markets, then tech/AI, then women's news, then sports: Philly sports
# (football first) and then all women's sports in one segment. Weather closes
# the episode after these (added separately in run()).
CATEGORY_ORDER = [
    "nj_politics", "markets", "tech_ai", "womens_news", "philly_sports", "womens_sports",
]

# Optional per-category listener preferences, folded into the script prompt.
CATEGORY_PREFERENCES = {
    "nj_politics": (
        "This is the local news segment, covering New Jersey, Bucks County, and "
        "Philadelphia. A story qualifies if it has a real New Jersey, Bucks County, or "
        "Philadelphia connection. Lead with government and politics: the governor's "
        "office, the state legislature, Harrisburg and the Pa. General Assembly, "
        "Philadelphia City Council and the mayor's office, statewide and local "
        "elections, county and municipal government, state policy fights, the members "
        "of Congress from these areas and what they are doing, and federal actions that "
        "land on a place or person here (e.g. a federal facility planned for a New "
        "Jersey town, a federal case against a local official). All of that belongs "
        "here and needs no explanation or caveat. After that, include other notable "
        "local news: public safety, transit, schools, development, courts, and "
        "community stories. Several of the outlets run a lot of non-political items, "
        "so keep those to a few of the most notable ones and don't let them crowd out "
        "government and politics. Cover at most about 10 stories in total, however "
        "many items come in, and choose the most significant, with the Ewing, Mercer "
        "County, Trenton, and NJ-12 stories first, so the segment stays short enough "
        "to be read aloud in full. This listener lives in Ewing, Mercer County, and is "
        "represented by NJ's 12th congressional district — prioritize stories touching "
        "Ewing, Mercer County, Trenton, or NJ-12 specifically. She's light on local "
        "news generally and wants to hear more of it, not less — lean toward including "
        "local/regional detail rather than trimming it, and don't skip a story just "
        "because it's municipal- or county-level. Name the body that acted accurately: "
        "say 'Congress' or the federal agency when it's federal; 'the Legislature' or "
        "'state lawmakers' only when it's Trenton; 'Harrisburg' or 'the Pa. General "
        "Assembly' for Pennsylvania state government; and 'Philadelphia City Council' "
        "for the city. That is the whole of it — get the name right in the sentence "
        "where you report the action, and never add a sentence contrasting federal "
        "with state, or saying which level of government a story does or doesn't "
        "involve. An item from a regional outlet (New Jersey Monitor, NJ Spotlight "
        "News, The Trenton Post, InsiderNJ, WHYY, PhillyVoice, and the like) is not "
        "automatically a local story — these outlets also run national wire stories. "
        "If a story has no New Jersey, Bucks County, or Philadelphia person, place, or "
        "delegation member in it, leave it out silently. Don't invent a local "
        "connection, and don't say that one is missing."
    ),
    "womens_news": (
        "Cover news about women's rights, health and reproductive health, politics and "
        "elections, work and pay, and policy and law as they affect women. Skip sports "
        "entirely — the Women's Sports segment handles those, including multi-league "
        "business stories, so leave out any sports item even if it comes "
        "from these outlets. Only include stories that are genuinely notable. If "
        "nothing qualifies, keep the segment to a sentence or two. Don't explain why "
        "coverage is limited or narrate the absence of a story."
    ),
    "markets": (
        "Cover ONLY the 2 biggest stories, 3 at most — do not try to cover everything "
        "even if there's a lot of market news. Pick the single most significant items "
        "and skip the rest entirely, no matter how much is in the list below. This "
        "airs before the US market opens — be explicit about which session/market each "
        "item refers to (e.g. an Asian market's session ended hours ago and is not "
        "concurrent with a US session that hasn't started yet); never imply everything "
        "is happening 'today' in the same sense. Always state the currency or unit for "
        "every number explicitly (e.g. '16 rand per dollar,' not '16 per dollar') — "
        "never leave a bare number without its unit. If there's a major acquisition, "
        "merger, or leveraged buyout (LBO) announced, cover it even if it would "
        "otherwise be bumped for space — name who's involved (acquirer and target), "
        "the deal size if reported, and the anticipated close date or timeline if "
        "mentioned in the source material. At the 6am ET broadcast time: Asian markets "
        "(Tokyo, Hong Kong, Shanghai) have already closed for the day; European markets "
        "(London, Frankfurt, Paris) are open and mid-session; the US market hasn't opened "
        "yet. Never describe European markets as 'already wrapped' or 'closed' at "
        "broadcast time — only Asia has actually closed by then. Use these facts to keep "
        "specific claims accurate (e.g. 'which sent shares higher after Wednesday's "
        "close') — do NOT turn them into a standalone reminder sentence to the listener. "
        "Never write a sentence starting 'Remember,' 'Keep in mind,' or 'As a reminder' "
        "about market timing, and never state the same timing caveat more than once in "
        "this segment. If a company's news or earnings release outside trading hours "
        "(after close or before open), say the reaction is showing up in after-hours, "
        "pre-market, or futures trading — don't imply it happened in a session that had "
        "already ended before the news broke."
    ),
    "philly_sports": (
        "This is the sports segment for a Philadelphia fan. Cover whatever is in season "
        "or making major news, in this order. Football first, when it's in season or has "
        "a major story: the Philadelphia Eagles, then the rest of the NFC East (Dallas "
        "Cowboys, New York Giants, Washington Commanders), then significant stories from "
        "elsewhere in the NFC, then the most notable league-wide NFL news. Then the other "
        "Philadelphia teams: the Sixers, Flyers, Phillies, and Union, then Villanova "
        "men's and women's basketball. The listener tracks Villanova, so always report "
        "its latest game results (with the final score) and notable news for both "
        "teams, saying 'Villanova's men's team' or 'Villanova's women's team' every "
        "time. Other Philadelphia college teams only when they make real news. Give in-season teams their results and "
        "the stories that matter; for an off-season team, only include a major story "
        "(a big trade or signing, a manager or coach change, a serious injury, a labor "
        "dispute). Outside the NFC East, keep NFL coverage to a few genuinely significant "
        "items (a playoff race shift, a major injury to a star, a coaching firing), not a "
        "rundown of every team's injury report. Skip men's soccer outside the Union "
        "entirely. Skip betting lines, odds, prop bets, and sportsbook promotions "
        "entirely — not of interest. Whenever you report a game's result, give the final "
        "score if the items have it. "
        "Make clear whether each story is men's or women's sports whenever the team or "
        "league name doesn't already make it obvious — always for college sports (say "
        "'Villanova's men's basketball team,' not just 'Villanova'), soccer, and "
        "national teams. "
        "Eagles roles to get right: Sean Mannion is the offensive coordinator, not a "
        "quarterback. Tanner McKee is the backup quarterback behind Jalen Hurts."
    ),
    "womens_sports": (
        "This is the one segment for all women's sports. Lead with the NWSL, the WNBA "
        "(including Unrivaled and other pro basketball), and the U.S. women's national "
        "soccer team, then other notable women's sports: college basketball and "
        "volleyball, tennis, golf, track and field, gymnastics, MMA, Olympic sports, and "
        "women's soccer abroad (Women's Super League, Liga F, the Women's Champions "
        "League). Stories about women's sports as a whole or several leagues at once (a "
        "sponsorship or viewership study, a multi-league business story) belong here too. "
        "Skip men's sports entirely. A player turning up at a non-sports event (a "
        "celebrity appearance, a red carpet) is not sports news — skip it. Only include "
        "stories that are genuinely notable: a title or major result, a record, a "
        "significant signing, trade, coaching change, or injury, or league- or sport-"
        "level news. Leave out routine results and minor roundups. Move from one sport "
        "to the next without announcing which leagues had nothing today. Whenever you "
        "report a game's result, state the final score if it appears anywhere in the "
        "items, not just who won. If the items don't give a score, don't invent one; "
        "just report the result. Where a sport or event could be either men's or "
        "women's by name (college basketball, the Champions League, a national team), "
        "say 'women's' on first mention so the listener isn't left guessing."
    ),
}

PAUSE_MS = 900

# Episodes older than this are dropped from the feed and their audio deleted, to
# keep the GitHub Pages repo from growing without bound. Transcripts (small
# text files) are kept.
EPISODE_RETENTION_DAYS = 14


def prune_old_episodes(app_state: dict, today) -> int:
    """Remove episodes older than EPISODE_RETENTION_DAYS from state and delete
    their mp3s. Returns how many were pruned."""
    cutoff = today.date() - timedelta(days=EPISODE_RETENTION_DAYS)
    kept, pruned = [], 0
    for ep in app_state["episodes"]:
        if dateparser.isoparse(ep["pub_date"]).date() >= cutoff:
            kept.append(ep)
            continue
        filename = ep["audio_url"].rsplit("/", 1)[-1]
        (config.EPISODES_DIR / filename).unlink(missing_ok=True)
        if storage.enabled() and storage.owns_url(ep["audio_url"]):
            try:
                storage.delete(f"episodes/{filename}")
            except Exception as exc:
                # Never block publishing over cleanup; the orphan is harmless.
                _log(f"  could not delete {filename} from R2 ({exc}) - leaving it")
        pruned += 1
    app_state["episodes"] = kept
    if pruned:
        _log(f"Pruned {pruned} episode(s) older than {EPISODE_RETENTION_DAYS} days.")
    return pruned


def _feed_urls(feeds: dict, category: str) -> set[str]:
    return {source["url"] for source in feeds.get("tier2", {}).get(category, [])}


def _log(message: str) -> None:
    print(message, flush=True)


def run() -> Path:
    if not config.PODCAST_BASE_URL:
        raise RuntimeError(
            "PODCAST_BASE_URL is not set (e.g. https://<user>.github.io/personalized-news-podcast)"
        )

    feeds = config.load_feeds()
    voices = config.load_voices()

    missing_voices = [c for c in CATEGORY_ORDER if c not in voices.get("tier2", {})]
    if missing_voices:
        raise RuntimeError(
            f"config/voices.yaml is missing tier2 entries for: {', '.join(missing_voices)} "
            "— add a voice_name/language_code for each before running. Failing fast here "
            "instead of partway through the run, after API costs are already spent."
        )

    app_state = state_module.load_state()
    seen_guids = set(app_state["seen_guids"])

    episode_date = datetime.now(timezone.utc)
    now_local = episode_date.astimezone(BROADCAST_TZ)
    broadcast_time = now_local.strftime("%A, %B %-d, %Y at %-I:%M %p %Z")
    greeting_line = (
        f"Good morning, it's {now_local.strftime('%-I:%M %p')}, "
        f"{now_local.strftime('%A, %B %-d')}. Here is the news you can use."
    )

    cutoff = fetch.compute_cutoff(now_local)
    _log("Fetching feeds...")
    fetched = fetch.fetch_all(feeds, seen_guids, cutoff)
    for key, items in fetched.items():
        _log(f"  {key}: {len(items)} new item(s)")

    tier1_items = dedupe.dedupe_items(fetched.get("tier1", []))
    tier2_items = {
        category: dedupe.dedupe_items(items)
        for category, items in fetched.items()
        if category != "tier1"
    }
    _log("Deduped.")

    _log("Generating scripts (calls the Anthropic API, one per segment)...")
    tier1_voice = voices["tier1"]
    _log("  tier1...")
    try:
        segments: list[ScriptSegment] = [
            script.build_tier1_segment(
                tier1_items, tier1_voice["voice_name"], tier1_voice["language_code"], broadcast_time
            )
        ]
    except Exception as exc:
        # One segment's API hiccup shouldn't take down the whole episode — same
        # philosophy as the weather try/except below, applied everywhere else too.
        _log(f"  tier1 script generation failed ({exc}) — using a placeholder")
        segments = [
            ScriptSegment(
                segment_key="tier1",
                voice_name=tier1_voice["voice_name"],
                language_code=tier1_voice["language_code"],
                text="Headlines are unavailable for this segment today.",
            )
        ]

    # The greeting is code-generated (not LLM-written) so the time/date are always
    # accurate, and prepended after either the success or placeholder path above so
    # the show always opens properly regardless of how tier1 generation went.
    segments[0].text = f"{greeting_line}\n\n{segments[0].text}"

    # Each segment is generated by its own stateless API call with no visibility into
    # the others, so left alone they tend to independently converge on the same
    # generic opener ("Turning to X..."). Passing forward the opening sentences
    # already used this episode gives each subsequent segment enough awareness to
    # vary its own, without a separate full-episode editing pass.
    used_openers: list[str] = []
    # Scripts already written this run, by category — a later category that
    # shares a feed with an earlier one is shown that text so it doesn't air
    # the same story again (see build_tier2_segment).
    written: dict[str, str] = {}
    for category in CATEGORY_ORDER:
        items = tier2_items.get(category, [])
        already_covered = [
            text
            for earlier, text in written.items()
            if _feed_urls(feeds, earlier) & _feed_urls(feeds, category)
        ]
        _log(f"  {category}...")
        category_voice = voices["tier2"][category]
        try:
            segment = script.build_tier2_segment(
                category,
                CATEGORY_LABELS.get(category, category),
                items,
                category_voice["voice_name"],
                category_voice["language_code"],
                broadcast_time,
                preferences=CATEGORY_PREFERENCES.get(category, ""),
                avoid_openers=used_openers,
                already_covered=already_covered,
            )
            if items and not segment.text.startswith("Quiet news window"):
                used_openers.append(script.first_sentence(segment.text))
                written[category] = segment.text
        except Exception as exc:
            _log(f"  {category} script generation failed ({exc}) — using a placeholder")
            segment = ScriptSegment(
                segment_key=category,
                voice_name=category_voice["voice_name"],
                language_code=category_voice["language_code"],
                text=f"Coverage for {CATEGORY_LABELS.get(category, category)} is unavailable today.",
            )
        segments.append(segment)
    _log("Scripts done.")

    _log("Fetching weather forecast (National Weather Service, Open-Meteo fallback, no API key)...")
    try:
        forecast, nws_error = weather.fetch_forecast(
            config.WEATHER_LAT, config.WEATHER_LON, log=_log
        )
        if nws_error is not None:
            alerts.record_weather_issue(
                now_local,
                "weather used backup source",
                f"National Weather Service failed {weather.NWS_ATTEMPTS} times "
                f"({nws_error}); today's forecast came from Open-Meteo.",
                priority="low",
            )
        weather_voice = voices["weather"]
        segments.append(
            script.build_weather_segment(
                forecast,
                config.WEATHER_LOCATION_LABEL,
                weather_voice["voice_name"],
                weather_voice["language_code"],
            )
        )
    except Exception as exc:
        # Weather is a nice-to-have closer, not worth failing the whole episode over,
        # but it's the segment the listener relies on, so say so loudly.
        _log(f"  weather segment skipped ({exc})")
        alerts.record_weather_issue(
            now_local,
            "no weather in today's episode",
            f"Weather segment was skipped: {exc}. Check the forecast before leaving.",
            priority="high",
        )

    # Use the NY-local calendar day, not the UTC one, so the episode's date label
    # always matches the actual broadcast day it aired on.
    episode_id = now_local.strftime("%Y-%m-%d")
    work_dir = config.EPISODES_DIR / f".tmp-{episode_id}"
    work_dir.mkdir(parents=True, exist_ok=True)

    # Save the full script text so a listener-reported issue (mispronunciation,
    # confusing phrasing, factual mix-up) can actually be traced back to what was
    # generated, instead of being unrecoverable once the audio's already made.
    config.EPISODES_DIR.mkdir(parents=True, exist_ok=True)
    transcript_path = config.EPISODES_DIR / f"{episode_id}-script.md"
    transcript_lines = [
        f"# Daily Briefing — {episode_id}",
        "",
        f"**Broadcast time:** {broadcast_time}",
        "",
    ]
    for s in segments:
        # Escape literal "$" for display only — some Markdown viewers treat a pair of
        # "$...$" as inline math and mangle everything between them. The prompt rule
        # to spell out currency in words should prevent this in practice; this is
        # just a defensive backstop for the transcript file, not the audio text.
        display_text = s.text.replace("$", r"\$")
        transcript_lines += [f"## {SEGMENT_LABELS.get(s.segment_key, s.segment_key)}", "", display_text, ""]
    transcript_path.write_text("\n".join(transcript_lines).rstrip() + "\n")

    _log("Synthesizing audio (calls the Google TTS API, one per segment)...")
    segment_paths = []
    last_tts_error = None
    for i, segment in enumerate(segments):
        _log(f"  {segment.segment_key}...")
        segment_path = work_dir / f"{i:02d}-{segment.segment_key}.mp3"
        try:
            tts.synthesize_segment(segment, segment_path)
        except Exception as exc:
            # A TTS hiccup on one segment drops just that segment from this
            # episode instead of losing the whole run, same reasoning as above.
            _log(f"  {segment.segment_key} audio synthesis failed ({exc}) — skipping this segment")
            last_tts_error = exc
            continue
        segment_paths.append(segment_path)

        if i < len(segments) - 1:
            try:
                pause_path = work_dir / f"{i:02d}-pause.mp3"
                tts.synthesize_pause(PAUSE_MS, segment.voice_name, segment.language_code, pause_path)
                segment_paths.append(pause_path)
            except Exception as exc:
                _log(f"  pause after {segment.segment_key} failed ({exc}) — skipping pause")

    if not segment_paths:
        # Every segment failed, so there is no audio to publish. Per-segment
        # skipping is for isolated hiccups; if nothing at all synthesized, the
        # cause is systemic (typically a rejected/revoked Google API key, a 403)
        # and stitching would only produce an empty MP3 that crashes later with
        # a misleading "can't sync to MPEG frame". Stop here with the real cause
        # and remove this run's stub files so they can't be committed.
        shutil.rmtree(work_dir, ignore_errors=True)
        transcript_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"Google TTS produced no audio for any segment (last error: {last_tts_error}). "
            "A 403 means the GOOGLE_TTS_API_KEY was rejected: check the key, billing, "
            "and that the Text-to-Speech API is enabled in Google Cloud Console."
        )

    _log("Stitching segments into one episode file...")
    config.EPISODES_DIR.mkdir(parents=True, exist_ok=True)
    episode_filename = f"{episode_id}.mp3"
    episode_path = config.EPISODES_DIR / episode_filename
    # Segment files (and work_dir) are only cleaned up after a successful
    # concatenation, so a failed run leaves them behind for debugging.
    tts.concatenate_mp3s(segment_paths, episode_path)

    for p in segment_paths:
        p.unlink(missing_ok=True)
    work_dir.rmdir()

    file_size = episode_path.stat().st_size
    duration_seconds = tts.get_duration_seconds(episode_path)
    _log(f"Episode audio ready: {episode_path} ({duration_seconds}s, {file_size} bytes)")

    if storage.enabled():
        # Upload failure raises on purpose: publishing a feed that points at a
        # file that isn't there is worse than failing so publish.sh retries.
        _log("Uploading episode audio to R2...")
        audio_url = storage.upload_mp3(episode_path, f"episodes/{episode_filename}")
        # The local copy must go so it isn't committed to git.
        episode_path.unlink()
    else:
        audio_url = f"{config.PODCAST_BASE_URL}/episodes/{episode_filename}"

    episode = {
        "guid": str(uuid.uuid4()),
        "title": f"Daily Briefing — {episode_id}",
        "description": "Your personalized news and sports briefing.",
        "pub_date": episode_date.isoformat(),
        "audio_url": audio_url,
        "file_size": file_size,
        "duration_seconds": duration_seconds,
    }
    # A rerun on the same calendar day overwrites the same audio file — replace
    # that day's stale entry instead of appending a duplicate pointing at it.
    app_state["episodes"] = [
        e for e in app_state["episodes"] if e["audio_url"] != episode["audio_url"]
    ]
    app_state["episodes"].append(episode)

    all_seen_guids = {item.guid for items in fetched.values() for item in items}
    app_state["seen_guids"] = sorted(seen_guids | all_seen_guids)

    prune_old_episodes(app_state, episode_date)

    _log("Updating feed.xml, web player, and state.json...")
    rss_feed.write_feed(app_state["episodes"])
    web_player.write_index_html(app_state["episodes"])
    state_module.save_state(app_state)

    return episode_path

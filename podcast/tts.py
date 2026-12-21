import base64
import re
from pathlib import Path

import requests
from mutagen.mp3 import MP3

from . import config, pronunciation
from .models import ScriptSegment

GOOGLE_TTS_URL = "https://texttospeech.googleapis.com/v1/text:synthesize"

# The API key goes in the X-Goog-Api-Key header, not a ?key= query param.
# Both authenticate identically, but requests' HTTPError message quotes the
# full request URL — so with ?key= every failed synthesis wrote the live key
# into logs/publish.log in plaintext. In a header it can't leak that way.

# Google Cloud TTS hard-rejects any request with input text/SSML over 5000
# bytes (a 400 Bad Request). Leave real margin below that for markup
# overhead pronunciation.to_ssml() adds (<speak>, <sub>, <say-as> tags).
_MAX_SSML_BYTES = 4900

# Slightly slower than Google's default (1.0) — listener feedback was that
# full-speed narration came across as rushed.
SPEAKING_RATE = 0.93


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


def _ssml_bytes(ssml: str) -> int:
    return len(ssml.encode("utf-8"))


def _chunk_ssml(text: str, paragraph_break_ms: int = pronunciation.PARAGRAPH_BREAK_MS) -> list[str]:
    """Split text into as many SSML requests as it takes to stay under
    Google's request-size limit, so nothing is dropped. The audio for each
    chunk is concatenated afterwards.

    This replaced _fit_ssml(), which dropped trailing paragraphs to fit one
    request: the longer combined Philly sports segment lost its last story
    that way on 2026-12-21. Chunks break between paragraphs (each one a
    story), and every chunk after the first opens with the same pause a
    paragraph break gets, so the seam sounds like any other story break. A
    single paragraph too big for one request on its own is split between
    sentences instead, with no pause.
    """
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    lead_break = f'<break time="{paragraph_break_ms}ms"/>'

    def render(paras: list[str], leading_break: bool) -> str:
        ssml = pronunciation.to_ssml("\n\n".join(paras), paragraph_break_ms)
        return ssml.replace("<speak>", "<speak>" + lead_break, 1) if leading_break else ssml

    # Break any paragraph that can't fit alone into sentence-sized pieces,
    # tagged so the pieces join without a paragraph pause between them.
    units: list[tuple[str, bool]] = []  # (text, starts a new paragraph)
    for para in paragraphs:
        if _ssml_bytes(render([para], True)) <= _MAX_SSML_BYTES:
            units.append((para, True))
            continue
        piece = ""
        first = True
        for sentence in _SENTENCE_SPLIT_RE.split(para):
            candidate = f"{piece} {sentence}".strip()
            if piece and _ssml_bytes(render([candidate], True)) > _MAX_SSML_BYTES:
                units.append((piece, first))
                first = False
                piece = sentence
            else:
                piece = candidate
        if piece:
            units.append((piece, first))

    chunks: list[str] = []
    current: list[str] = []
    current_lead = False
    for unit_text, new_paragraph in units:
        if current and new_paragraph:
            trial = render(current + [unit_text], current_lead)
            if _ssml_bytes(trial) <= _MAX_SSML_BYTES:
                current.append(unit_text)
                continue
        if current:
            chunks.append(render(current, current_lead))
        current = [unit_text]
        current_lead = bool(chunks) and new_paragraph
    if current:
        chunks.append(render(current, current_lead))
    return chunks or ["<speak></speak>"]


def _synthesize_ssml(ssml: str, voice_name: str, language_code: str) -> bytes:
    response = requests.post(
        GOOGLE_TTS_URL,
        headers={"X-Goog-Api-Key": config.GOOGLE_TTS_API_KEY},
        json={
            "input": {"ssml": ssml},
            "voice": {"languageCode": language_code, "name": voice_name},
            "audioConfig": {"audioEncoding": "MP3", "speakingRate": SPEAKING_RATE},
        },
        timeout=120,
    )
    response.raise_for_status()
    return base64.b64decode(response.json()["audioContent"])


def synthesize_segment(segment: ScriptSegment, out_path: Path) -> Path:
    if not config.GOOGLE_TTS_API_KEY:
        raise RuntimeError("GOOGLE_TTS_API_KEY is not set")

    paragraph_break_ms = (
        pronunciation.TIER1_PARAGRAPH_BREAK_MS
        if segment.segment_key == "tier1"
        else pronunciation.PARAGRAPH_BREAK_MS
    )
    chunks = _chunk_ssml(segment.text, paragraph_break_ms)
    if len(chunks) > 1:
        print(f"  (long segment: synthesizing in {len(chunks)} requests)", flush=True)
    # Same plain MP3 frame streams concatenate_mp3s() relies on, so joining
    # the raw bytes plays back as one continuous clip.
    out_path.write_bytes(
        b"".join(_synthesize_ssml(c, segment.voice_name, segment.language_code) for c in chunks)
    )
    return out_path


def synthesize_pause(duration_ms: int, voice_name: str, language_code: str, out_path: Path) -> Path:
    """A silent clip, generated via SSML <break>, used as a gap between segments."""
    if not config.GOOGLE_TTS_API_KEY:
        raise RuntimeError("GOOGLE_TTS_API_KEY is not set")

    response = requests.post(
        GOOGLE_TTS_URL,
        headers={"X-Goog-Api-Key": config.GOOGLE_TTS_API_KEY},
        json={
            "input": {"ssml": f'<speak><break time="{duration_ms}ms"/></speak>'},
            "voice": {
                "languageCode": language_code,
                "name": voice_name,
            },
            "audioConfig": {"audioEncoding": "MP3"},
        },
        timeout=60,
    )
    response.raise_for_status()
    audio_content_b64 = response.json()["audioContent"]
    out_path.write_bytes(base64.b64decode(audio_content_b64))
    return out_path


def concatenate_mp3s(segment_paths: list[Path], out_path: Path) -> Path:
    """Concatenate segment MP3s into a single episode file.

    Plain binary concatenation, not ffmpeg. Google Cloud TTS returns each
    segment as a plain MP3 frame stream with no container-level metadata, so
    concatenating the raw bytes plays back correctly — and it sidesteps a
    subprocess/fork crash ffmpeg was hitting when invoked from this process
    on macOS (a known fork-safety issue with Apple's media/network
    frameworks in multi-threaded processes).
    """
    with open(out_path, "wb") as out_file:
        for segment_path in segment_paths:
            out_file.write(segment_path.read_bytes())
    return out_path


def get_duration_seconds(path: Path) -> int:
    return int(MP3(path).info.length)

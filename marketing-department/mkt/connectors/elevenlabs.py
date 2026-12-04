"""ElevenLabs: narration with word timings (the timings drive the burned-in captions)."""

from __future__ import annotations

import base64

from .. import http
from ..config import env, need

API = "https://api.elevenlabs.io/v1"


def _h() -> dict:
    return {"xi-api-key": need("ElevenLabs", "ELEVENLABS_API_KEY")}


def voices() -> list[dict]:
    r = http.request("GET", f"{API}/voices", headers=_h())
    return [{"voice_id": v["voice_id"], "name": v.get("name"), "category": v.get("category"),
             "labels": v.get("labels")} for v in r.get("voices", [])]


def tts(text: str, voice_id: str | None = None, model_id: str | None = None) -> tuple[bytes, list]:
    """Returns (mp3 bytes, [(word, start_s, end_s), ...])."""
    voice = voice_id or need("ElevenLabs", "ELEVENLABS_VOICE_ID")
    r = http.request("POST", f"{API}/text-to-speech/{voice}/with-timestamps", headers=_h(),
                     params={"output_format": "mp3_44100_128"}, timeout=300, json_body={
                         "text": text, "model_id": model_id or env("ELEVENLABS_MODEL", "eleven_multilingual_v2"),
                         "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.2,
                                            "use_speaker_boost": True}})
    audio = base64.b64decode(r["audio_base64"])
    return audio, words_from_alignment(r.get("alignment") or r.get("normalized_alignment") or {})


def words_from_alignment(alignment: dict) -> list:
    chars = alignment.get("characters") or []
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []
    words, cur, w_start, w_end = [], "", None, None
    for ch, s, e in zip(chars, starts, ends):
        if ch.isspace():
            if cur:
                words.append((cur, w_start, w_end))
            cur, w_start = "", None
            continue
        if not cur:
            w_start = s
        cur += ch
        w_end = e
    if cur:
        words.append((cur, w_start, w_end))
    return words

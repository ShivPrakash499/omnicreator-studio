"""
OMNI STUDIO — Expressive Voiceover, -24dB Ducked BGM & SFX Mixer (`render_engine/audio_mixer.py`)
==================================================================================================
1. Synthesizes expressive Indian-voiced narration per scene:
   - Priority 1: Google Cloud TTS Chirp 3 HD (when `USE_CLOUD_TTS_CHIRP3=true` & library installed)
   - Priority 2: Gemini 3.8 Flash TTS (`gemini-3.8-flash-tts`) via `client.interactions.create(...)`
     with `speech_metadata` style annotation
   - Priority 3: Local `edge-tts` (`hi-IN-MadhurNeural` / `en-IN-PrabhatNeural`)
   - Priority 4: Guaranteed offline PCM voice envelope fallback
2. Validates exact WAV clip duration to anchor B-roll pacing with zero audio/video drift.
3. Generates high-spirited niche-matched BGM via `lyria-3.5` (or procedural harmonic synth)
   and ducks BGM strictly to **-24dB** during narration + adds crisp whoosh/riser SFX on cuts!
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import math
import re
import shutil
import struct
import subprocess
import threading
import time
import urllib.request
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import imageio_ffmpeg
import numpy as np
import requests
from google.auth.transport.requests import Request as GoogleAuthRequest

from backend.config import (
    DEFAULT_BGM_PRESET,
    FAST_AGENT_MODEL,
    MUSIC_LYRIA_MODEL,
    TTS_EXPRESSIVE_MODEL,
    VERTEX_LYRIA_MODEL,
    ZERO_GCP_MODE,
    OmniStudioConfig,
    call_interaction_with_fallback,
    enforce_deity_honorifics,
    get_bgm_preset_prompt,
    get_genai_client,
    get_language_voice_profile,
    get_niche_profile,
    get_unbilled_flow_gemini_key,
    get_vertex_adc_credentials,
    is_narrator_speaker,
    naturalize_character_dialogue,
    resolve_current_model,
)
from google.genai import types as genai_types

logger = logging.getLogger("omni_studio.audio_mixer")

# Bounds concurrent Microsoft Edge-TTS WebSocket handshakes so parallel scene threads never get throttled
_EDGE_TTS_SEMAPHORE = threading.Semaphore(2)
_RUBBERBAND_FFMPEG_PATH: Optional[str] = (
    "/Users/shivprakash/.local/bin/ffmpeg"
    if Path("/Users/shivprakash/.local/bin/ffmpeg").exists()
    else None
)


def get_wav_duration_sec(wav_path: Path) -> float:
    if not wav_path.exists():
        return 0.0
    try:
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate() or 24000
            return round(frames / float(rate), 3)
    except Exception:
        return 0.0


def _convert_any_audio_to_wav24k(src_path: Path, dst_wav: Path) -> Path:
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [ffmpeg_exe, "-y", "-i", str(src_path), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(dst_wav)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return dst_wav


_ENGLISH_DISCOURSE_COLON_OPENERS = {
    "here's", "heres", "that's", "thats", "what's", "whats", "it's", "its",
    "step", "rule", "part", "phase", "leg", "stage", "act", "point", "reason", "tip",
    "fact", "myth", "truth", "secret", "catch", "twist", "problem", "solution", "answer",
    "lesson", "result", "warning", "danger", "reality", "paradox", "question", "example",
    "takeaway", "summary", "verdict", "bonus", "plot", "bottom", "bad", "good", "big",
    "first", "second", "third", "fourth", "next", "final", "last", "now", "today",
    "remember", "imagine", "think", "watch", "look", "listen", "notice", "picture",
    "translation", "short", "simple", "quick", "key", "one", "two", "three",
}


def _strip_ssml_for_plain_tts(text: str) -> str:
    # Strip genuine inline speaker prefixes (e.g. "Narrator: ..." / "Sutradhar: ..." / "हनुमान: ...")
    # WITHOUT swallowing normal English colon openers like "Here's why: ...", "The catch: ...", or "Step 1: ..."!
    clean_lines: List[str] = []
    for raw_ln in str(text or "").splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        m_sp = re.match(
            r"^\s*([A-Za-z\u0900-\u097F][A-Za-z\u0900-\u097F .'-]{0,22})\s*:\s*(.+)$",
            ln,
        )
        if m_sp:
            cand_spk = m_sp.group(1).strip()
            cand_words = [w.strip(".,'\"-").lower() for w in cand_spk.split() if w.strip(".,'\"-")]
            has_dev = bool(re.search(r"[\u0900-\u097F]", cand_spk))
            is_known_narrator = cand_spk.lower() in {"narrator", "sutradhar", "storyteller", "host", "voiceover", "vo", "speaker"}
            is_discourse_phrase = any(w in _ENGLISH_DISCOURSE_COLON_OPENERS for w in cand_words) or ("'" in cand_spk)
            is_title_case_name = all(w[:1].isupper() for w in cand_spk.split() if w and w[0].isalpha())
            if (
                1 <= len(cand_words) <= 3
                and not re.search(r"https?|\d", cand_spk, re.IGNORECASE)
                and (is_known_narrator or has_dev or (is_title_case_name and not is_discourse_phrase and len(cand_words) <= 2))
                and not is_discourse_phrase
            ):
                ln = m_sp.group(2).strip()
        if ln:
            clean_lines.append(ln)
    txt = " ".join(clean_lines)
    txt = re.sub(r"[,।]\s*<break\s+time=['\"][^'\"]+['\"]\s*/>", ", ", txt)
    txt = re.sub(r"<break\s+time=['\"][^'\"]+['\"]\s*/>", ", ", txt)
    txt = re.sub(r"<(?:short\s+|long\s+)?pause>", ", ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\[[^\]]+\]", " ", txt)
    txt = re.sub(r"\s+([,।.!?])", r"\1", txt)
    return re.sub(r"\s+", " ", txt).strip()


def _select_best_vocal_source(voiceover_text: str, ssml_voice_cues: str) -> Tuple[str, str]:
    """
    Returns `(raw_source_with_cues, plain_text)` ensuring `ssml_voice_cues` is only used when
    its spoken words faithfully align with `voiceover_text` (preventing cue-drift or double speech).
    """
    raw_vo = (voiceover_text or "").strip()
    raw_ssml = (ssml_voice_cues or "").strip()
    clean_vo = _strip_ssml_for_plain_tts(raw_vo)
    clean_ssml = _strip_ssml_for_plain_tts(raw_ssml)
    if clean_vo and (not clean_ssml or abs(len(clean_ssml.split()) - len(clean_vo.split())) > max(3, int(len(clean_vo.split()) * 0.22))):
        return raw_vo, clean_vo
    best_raw = raw_ssml or raw_vo
    best_plain = clean_ssml or clean_vo or raw_vo
    return best_raw, best_plain


def _parse_break_seconds(raw_val: str) -> float:
    s = (raw_val or "").strip().lower()
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(ms|s)?$", s)
    if not m:
        return 0.40
    val = float(m.group(1))
    unit = m.group(2) or "s"
    sec = val / 1000.0 if unit == "ms" else val
    return max(0.15, min(1.25, sec))


def _prepare_gemini_expressive_transcript(
    voiceover_text: str,
    ssml_voice_cues: str = "",
    *,
    inject_auto_pauses: bool = True,
) -> str:
    """
    Converts scene narration + SSML `<break time="..."/>` cues into an expressive Gemini 3.8 TTS
    transcript using official inline `<short pause>` / `<pause>` / `<long pause>` tags while
    strictly stripping `[stage direction]` brackets and never prepending style prefixes.
    """
    raw_src, plain_text = _select_best_vocal_source(voiceover_text, ssml_voice_cues)
    if not raw_src:
        return plain_text

    # Remove bracketed stage directions (e.g. "[Authoritative documentary tone]") so they are NEVER spoken!
    txt = re.sub(r"\[[^\]]+\]", " ", raw_src)

    def _break_to_tag(match: re.Match[str]) -> str:
        sec = _parse_break_seconds(match.group(1))
        if sec <= 0.48:
            return " <short pause> "
        if sec <= 0.80:
            return " <pause> "
        return " <long pause> "

    txt = re.sub(r"<break\s+time=['\"]([^'\"]+)['\"]\s*/?>", _break_to_tag, txt, flags=re.IGNORECASE)
    # Normalize any already-present inline pause tags and strip all other XML tags
    txt = re.sub(r"<(short\s+pause|long\s+pause|pause)>", lambda m: f" __OMNI_{m.group(1).upper().replace(' ', '_')}__ ", txt, flags=re.IGNORECASE)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = (
        txt.replace("__OMNI_SHORT_PAUSE__", "<short pause>")
        .replace("__OMNI_LONG_PAUSE__", "<long pause>")
        .replace("__OMNI_PAUSE__", "<pause>")
    )
    txt = re.sub(r"\s+([,।.!?:;])", r"\1", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    # Collapse consecutive pause tags and strip leading/trailing tags
    txt = re.sub(r"(?:<(?:short |long )?pause>\s*){2,}", "<pause> ", txt)
    txt = re.sub(r"^(?:<(?:short |long )?pause>\s*)+", "", txt)
    txt = re.sub(r"(?:\s*<(?:short |long )?pause>)+$", "", txt).strip()

    # If the author did not include explicit break cues, gently inject natural human breath pauses
    # after short chapter/topic openers (ByteByteGo style) and major sentence pivots (max 2 per scene).
    if inject_auto_pauses and "<short pause>" not in txt and "<pause>" not in txt and "<long pause>" not in txt:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", txt) if s.strip()]
        if len(sentences) >= 2:
            rebuilt: List[str] = []
            pauses_added = 0
            for idx_s, sent in enumerate(sentences):
                rebuilt.append(sent)
                if idx_s < len(sentences) - 1 and pauses_added < 2:
                    wc = len(sent.split())
                    if idx_s == 0 and wc <= 8:
                        rebuilt.append("<short pause>")
                        pauses_added += 1
                    elif idx_s == 0 and len(sentences) >= 2 and wc >= 6:
                        rebuilt.append("<short pause>")
                        pauses_added += 1
                    elif idx_s == len(sentences) - 2 and len(sentences) >= 3:
                        rebuilt.append("<short pause>")
                        pauses_added += 1
            txt = " ".join(rebuilt)
        else:
            # Single long sentence with em-dash or colon pivot
            m_pivot = re.match(r"^([^:—–]{12,90}[:—–])\s+(.{18,})$", txt)
            if m_pivot:
                txt = f"{m_pivot.group(1)} <short pause> {m_pivot.group(2)}"

    return txt or plain_text


def _parse_pause_segments(
    voiceover_text: str,
    ssml_voice_cues: str = "",
    max_segments: int = 4,
    *,
    continuous_english: bool = False,
) -> List[Tuple[str, float]]:
    """
    Splits scene narration into ordered `(spoken_text, pause_after_sec)` segments so Edge-TTS
    preserves genuine human visual-settle pauses on dramatic Hindi lines while keeping
    conversational English scenes in one continuous breath stream when `continuous_english=True`.
    """
    raw_src, plain_text = _select_best_vocal_source(voiceover_text, ssml_voice_cues)
    if not raw_src:
        return [(plain_text, 0.0)] if plain_text else []

    has_devanagari_txt = bool(re.search(r"[\u0900-\u097F]", plain_text or ""))
    if continuous_english and not has_devanagari_txt:
        return [(plain_text, 0.0)] if plain_text else []

    cleaned = re.sub(r"\[[^\]]+\]", " ", raw_src)
    token_re = re.compile(
        r"(<break\s+time=['\"]([^'\"]+)['\"]\s*/?>|<(short\s+pause|long\s+pause|pause)>)",
        flags=re.IGNORECASE,
    )
    segments: List[Tuple[str, float]] = []
    cursor = 0
    for m in token_re.finditer(cleaned):
        chunk = _strip_ssml_for_plain_tts(cleaned[cursor : m.start()])
        if m.group(2):
            p_sec = _parse_break_seconds(m.group(2))
        else:
            tag_low = (m.group(3) or "pause").lower()
            p_sec = 0.34 if "short" in tag_low else (0.78 if "long" in tag_low else 0.52)
        if chunk:
            segments.append((chunk, p_sec))
        elif segments:
            prev_txt, prev_p = segments[-1]
            segments[-1] = (prev_txt, min(1.15, max(prev_p, p_sec)))
        cursor = m.end()
    tail = _strip_ssml_for_plain_tts(cleaned[cursor:])
    if tail:
        segments.append((tail, 0.0))

    # Only split un-cued paragraphs into artificial pause chunks for Hindi dramatic storytelling;
    # for English conversational explainers, keep the entire scene paragraph as ONE continuous
    # breath stream so neural TTS preserves natural cross-sentence flow with zero dead silence cuts!
    has_devanagari_txt = bool(re.search(r"[\u0900-\u097F]", plain_text or ""))
    if len(segments) <= 1 and plain_text:
        if not has_devanagari_txt:
            segments = [(plain_text, 0.0)]
        else:
            sents = [s.strip() for s in re.split(r"(?<=[.!?।])\s+", plain_text) if s.strip()]
            if len(sents) >= 2:
                segments = []
                for idx_s, s_txt in enumerate(sents):
                    if idx_s == len(sents) - 1:
                        segments.append((s_txt, 0.0))
                    else:
                        wc = len(s_txt.split())
                        p_sec = 0.38 if (idx_s == 0 and wc <= 7) else 0.24
                        segments.append((s_txt, p_sec))
            else:
                m_piv = re.match(r"^([^:—–]{12,85}[:—–])\s+(.{18,})$", plain_text)
                if m_piv:
                    segments = [(m_piv.group(1).strip(), 0.28), (m_piv.group(2).strip(), 0.0)]
                else:
                    segments = [(plain_text, 0.0)]

    # Cap total sub-segments to keep Edge-TTS latency low while keeping the most impactful pauses
    while len(segments) > max_segments:
        # Merge the pair with the smallest pause between them
        best_i = min(range(len(segments) - 1), key=lambda i: segments[i][1])
        merged_txt = f"{segments[best_i][0]} {segments[best_i + 1][0]}".strip()
        merged_pause = segments[best_i + 1][1]
        segments[best_i : best_i + 2] = [(merged_txt, merged_pause)]

    # Never keep trailing silence inside the last spoken segment
    if segments:
        segments[-1] = (segments[-1][0], 0.0)
    return segments


def _synthesize_pause_aware_edge_tts(
    segments: List[Tuple[str, float]],
    output_wav_path: Path,
    *,
    voice_candidates: Tuple[str, ...],
    edge_rate: str,
    edge_pitch: str,
) -> Optional[Tuple[float, str]]:
    """
    Synthesizes segmented Edge-TTS phrases and splices exact clean PCM silence pauses with
    10ms micro-fades between phrases so local $0 voices have natural human cadence & breathing room.
    """
    import edge_tts

    sr = 24000
    fade_samples = int(0.010 * sr)

    async def _render_all_chunks(voice_name: str) -> Optional[bytearray]:
        combined = bytearray()
        for seg_idx, (seg_txt, pause_sec) in enumerate(segments):
            if not seg_txt.strip():
                continue
            mp3_seg = output_wav_path.with_suffix(f".edge_{seg_idx}.mp3")
            wav_seg = output_wav_path.with_suffix(f".edge_{seg_idx}.wav")
            try:
                seg_ok = False
                # CRITICAL ZERO-BUG FIX: Never pass `+NHz` SSML pitch/rate strings into `edge_tts.Communicate`
                # (Microsoft's endpoint rejects `+1Hz`/`+10Hz` with `NoAudioReceived`), and retry cold WebSocket
                # drops up to 5 times with backoff inside `_EDGE_TTS_SEMAPHORE`!
                for attempt in range(1, 6):
                    mp3_seg.unlink(missing_ok=True)
                    try:
                        with _EDGE_TTS_SEMAPHORE:
                            comm = edge_tts.Communicate(text=seg_txt, voice=voice_name)
                            await asyncio.wait_for(comm.save(str(mp3_seg)), timeout=24.0)
                        if mp3_seg.exists() and mp3_seg.stat().st_size > 256:
                            seg_ok = True
                            break
                    except Exception as seg_exc:
                        logger.debug("Edge-TTS chunk retry %d/5 (%s): %s", attempt, voice_name, seg_exc)
                    await asyncio.sleep(0.65 * attempt)
                if not seg_ok:
                    return None
                _convert_any_audio_to_wav24k(mp3_seg, wav_seg)
                # Apply any gentle local pitch/rate character shaping cleanly via FFmpeg Rubberband (formant-preserved)
                m_hz = re.match(r"^\s*([+-]?\d+)\s*Hz\s*$", str(edge_pitch or "0Hz"), flags=re.IGNORECASE)
                delta_hz = int(m_hz.group(1)) if m_hz else 0
                m_rt = re.match(r"^\s*([+-]?\d+)\s*%\s*$", str(edge_rate or "0%"))
                delta_pct = int(m_rt.group(1)) if m_rt else 0
                if (abs(delta_hz) >= 2 or abs(delta_pct) >= 3) and _RUBBERBAND_FFMPEG_PATH:
                    p_ratio = max(0.84, min(1.22, 1.0 + (delta_hz * 0.011)))
                    t_ratio = max(0.86, min(1.20, 1.0 + (delta_pct * 0.01)))
                    rb_tmp = wav_seg.with_suffix(".rb.wav")
                    try:
                        subprocess.run(
                            [
                                _RUBBERBAND_FFMPEG_PATH, "-y", "-i", str(wav_seg),
                                "-af", f"rubberband=pitch={p_ratio:.4f}:tempo={t_ratio:.4f}:formant=preserved:transients=smooth",
                                "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(rb_tmp),
                            ],
                            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        )
                        if rb_tmp.exists() and rb_tmp.stat().st_size > 512:
                            rb_tmp.replace(wav_seg)
                    except Exception:
                        rb_tmp.unlink(missing_ok=True)
                _trim_wav_edge_silence(wav_seg, lead_keep_sec=0.04, tail_keep_sec=0.06)
                with wave.open(str(wav_seg), "rb") as wf_s:
                    raw = wf_s.readframes(wf_s.getnframes())
                if len(raw) >= 4:
                    n_s = len(raw) // 2
                    arr = np.frombuffer(raw[: n_s * 2], dtype=np.int16).astype(np.float32)
                    f_len = min(fade_samples, max(1, n_s // 6))
                    if f_len > 1:
                        ramp = np.linspace(0.0, 1.0, f_len, dtype=np.float32)
                        arr[:f_len] *= ramp
                        arr[-f_len:] *= ramp[::-1]
                    combined.extend(np.clip(arr, -32767, 32767).astype(np.int16).tobytes())
                    if pause_sec > 0.05 and seg_idx < len(segments) - 1:
                        p_frames = int(round(max(0.14, min(1.15, pause_sec)) * sr))
                        combined.extend(b"\x00\x00" * p_frames)
            finally:
                mp3_seg.unlink(missing_ok=True)
                wav_seg.unlink(missing_ok=True)
        return combined if len(combined) > int(0.4 * sr) * 2 else None

    # Retry primary voice twice on transient Edge WebSocket blips before switching to fallback voice
    # so narrator identity stays 100% consistent across every scene of a video!
    expanded_candidates: List[str] = []
    for idx_v, vn in enumerate(voice_candidates):
        if not vn:
            continue
        if idx_v == 0:
            expanded_candidates.extend([vn, vn])
        elif vn not in expanded_candidates:
            expanded_candidates.append(vn)

    for v_name in expanded_candidates:
        try:
            loop = asyncio.new_event_loop()
            try:
                pcm_buf = loop.run_until_complete(_render_all_chunks(v_name))
            finally:
                loop.close()
            if pcm_buf:
                with wave.open(str(output_wav_path), "wb") as wf_out:
                    wf_out.setnchannels(1)
                    wf_out.setsampwidth(2)
                    wf_out.setframerate(sr)
                    wf_out.writeframes(pcm_buf)
                dur = _trim_wav_edge_silence(output_wav_path, lead_keep_sec=0.06, tail_keep_sec=0.18)
                if dur > 0.5:
                    return dur, f"edge_tts({v_name})"
        except Exception as exc:
            logger.debug("Pause-aware Edge-TTS voice %s failed (%s); trying fallback.", v_name, exc)
            continue
    return None


def _trim_wav_edge_silence(wav_path: Path, *, lead_keep_sec: float = 0.08, tail_keep_sec: float = 0.20) -> float:
    """Trims excessive leading/trailing dead air from a 24kHz mono PCM WAV and returns final duration."""
    if not wav_path.exists() or wav_path.stat().st_size < 1024:
        return get_wav_duration_sec(wav_path)
    try:
        with wave.open(str(wav_path), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        if ch != 1 or sw != 2 or len(raw) < sr:
            return get_wav_duration_sec(wav_path)
        n = len(raw) // 2
        samples = struct.unpack(f"<{n}h", raw[: n * 2])
        win = max(1, int(0.02 * sr))
        thresh = 260
        first_active = 0
        for i in range(0, n, win):
            if max(abs(x) for x in samples[i : i + win]) >= thresh:
                first_active = i
                break
        last_active = n
        for i in range(n - win, -1, -win):
            if max(abs(x) for x in samples[i : i + win]) >= thresh:
                last_active = min(n, i + win)
                break
        if last_active <= first_active:
            return round(n / float(sr), 3)
        s0 = max(0, first_active - int(lead_keep_sec * sr))
        s1 = min(n, last_active + int(tail_keep_sec * sr))
        if s0 > int(0.15 * sr) or (n - s1) > int(0.35 * sr):
            trimmed = raw[s0 * 2 : s1 * 2]
            if len(trimmed) >= int(0.5 * sr) * 2:
                with wave.open(str(wav_path), "wb") as wf_o:
                    wf_o.setnchannels(1)
                    wf_o.setsampwidth(2)
                    wf_o.setframerate(sr)
                    wf_o.writeframes(trimmed)
                return round((s1 - s0) / float(sr), 3)
        return round(n / float(sr), 3)
    except Exception:
        return get_wav_duration_sec(wav_path)


def _shift_edge_hz(pitch_str: str, delta_hz: int) -> str:
    m = re.match(r"^\s*([+-]?\d+)\s*Hz\s*$", str(pitch_str or "0Hz"), flags=re.IGNORECASE)
    base = int(m.group(1)) if m else 0
    val = max(-18, min(14, base + int(delta_hz)))
    return f"{val:+d}Hz"


def _shift_edge_pct(rate_str: str, delta_pct: int) -> str:
    m = re.match(r"^\s*([+-]?\d+)\s*%\s*$", str(rate_str or "0%"))
    base = int(m.group(1)) if m else 0
    val = max(-20, min(20, base + int(delta_pct)))
    return f"{val:+d}%"


def synthesize_scene_voiceover(
    voiceover_text: str,
    ssml_voice_cues: str,
    output_wav_path: Path,
    *,
    language_tone: str,
    target_duration_sec: float = 10.0,
    config: Optional[OmniStudioConfig] = None,
    prefer_fast_local_tts: bool = False,
    tts_engine_preference: str = "auto",
    flow_mcp_url: str = "",
    voice_override: Optional[str] = None,
    edge_voice_override: Optional[str] = None,
    edge_rate_override: Optional[str] = None,
    edge_pitch_override: Optional[str] = None,
    eq_filter_override: Optional[str] = None,
    delivery_mode: str = "standard",
    is_character_dialogue: bool = False,
    speaker_name: str = "",
    narrator_speed: Optional[float] = None,
) -> Tuple[Path, float, str]:
    """
    Synthesizes one scene's narration WAV and returns `(wav_path, actual_duration_sec, engine_used)`.
    Supports optional per-character voice overrides (`voice_override`, `edge_voice_override`,
    `edge_pitch_override`, `eq_filter_override`), natural in-story dialogue addressing
    (`is_character_dialogue=True`), pitch-preserving `narrator_speed` control, and `delivery_mode`:
    - `'standard'`: Deep, warm, authoritative human baritone for main narrative & explanation scenes.
    - `'hook_climax_hype'`: Elevated-pitch, energetic, persuasive commercial/marketing trailer delivery
      for Opening Hook & Climax scenes to compel viewers to stay on the video!
    """
    cfg = config or OmniStudioConfig()
    _lang_low = (language_tone or "").lower()
    _is_dev_lang = any(k in _lang_low for k in ("hindi", "devotion", "sanskrit", "myth"))
    _is_hindi_like = any(k in _lang_low for k in ("hindi", "hinglish"))
    if is_character_dialogue and not is_narrator_speaker(speaker_name):
        # Keep in-story character dialogue culturally natural (e.g. Maa Yashoda / Balarama say 'कान्हा', NOT 'कान्हा जी')!
        voiceover_text = naturalize_character_dialogue(voiceover_text, speaker=speaker_name)
        ssml_voice_cues = naturalize_character_dialogue(ssml_voice_cues, speaker=speaker_name)
    else:
        # Guarantee respectful deity honorifics in Narrator spoken voiceover
        voiceover_text = enforce_deity_honorifics(voiceover_text, include_english_ram=_is_dev_lang)
        ssml_voice_cues = enforce_deity_honorifics(ssml_voice_cues, include_english_ram=_is_dev_lang)

    if is_character_dialogue:
        eff_narrator_speed = 1.0
    elif narrator_speed is not None and float(narrator_speed) > 0.5:
        eff_narrator_speed = max(0.85, min(1.45, float(narrator_speed)))
    elif _is_hindi_like:
        eff_narrator_speed = max(0.85, min(1.45, float(getattr(cfg, "hindi_narrator_speed", 1.10) or 1.10)))
    else:
        # Crisp modern US creator conversational tempo (1.07x) — eliminates sluggish 1.00x AI drag!
        eff_narrator_speed = max(0.85, min(1.35, float(getattr(cfg, "english_narrator_speed", 1.07) or 1.07)))

    eff_delivery = "hook_climax_hype" if str(delivery_mode or "").strip().lower() in ("hook_climax_hype", "hook", "climax", "hype", "marketing") else "standard"
    vprof = dict(get_language_voice_profile(language_tone))
    if voice_override and str(voice_override).strip():
        vprof["gemini_voice"] = str(voice_override).strip()
    if edge_voice_override and str(edge_voice_override).strip():
        vprof["edge_voice"] = str(edge_voice_override).strip()
    if edge_rate_override and str(edge_rate_override).strip():
        vprof["edge_rate"] = str(edge_rate_override).strip()
    if edge_pitch_override and str(edge_pitch_override).strip():
        vprof["edge_pitch"] = str(edge_pitch_override).strip()

    if eff_delivery == "hook_climax_hype":
        # High-energy persuasive marketing-trailer vocal lift on Opening Hook & Climax!
        vprof["edge_pitch"] = _shift_edge_hz(str(vprof.get("edge_pitch") or "-5Hz"), +7)
        vprof["edge_rate"] = _shift_edge_pct(str(vprof.get("edge_rate") or "-1%"), +6)
        vprof["style_prompt"] = (
            "HIGH-ENERGY PERSUASIVE MARKETING TRAILER HOOK: Speak with elevated brighter pitch, magnetic urgency, "
            "dynamic punchy inflection, and exciting persuasive conviction that grabs viewers immediately and "
            "compels them to stay until the climax reveal! " + str(vprof.get("style_prompt") or "")
        )
    output_wav_path.parent.mkdir(parents=True, exist_ok=True)

    raw_src, plain_text = _select_best_vocal_source(voiceover_text, ssml_voice_cues)
    # Never auto-inject mechanical `<short pause>` tags into clean multi-sentence English prose:
    # Gemini 3.8 TTS phrases multi-sentence conversational paragraphs naturally without forced sentence stops!
    expressive_text = _prepare_gemini_expressive_transcript(
        voiceover_text,
        ssml_voice_cues,
        inject_auto_pauses=bool(_is_hindi_like and eff_narrator_speed <= 1.03),
    )
    pause_segments = _parse_pause_segments(
        voiceover_text,
        ssml_voice_cues,
        continuous_english=(not _is_hindi_like),
    )
    planned_pause_sec = sum(p for _, p in pause_segments)

    word_count = max(1, len(plain_text.split()))
    # Calm ~150 WPM expressive narration is ~0.36-0.46 s/word plus deliberate pauses; double-spoken glitches are >2x.
    max_sane_dur = max(7.5, word_count * 0.62 + planned_pause_sec + 2.8)

    # Content-verified cache (v4_warm_baritone upgrades all voices to warm deep human baritone EQ!)
    sig_file = output_wav_path.with_suffix(".sig")
    eff_tts_pref = (tts_engine_preference or "auto").strip().lower()
    use_local_only = bool(
        (prefer_fast_local_tts and eff_tts_pref != "gemini_tts")
        or eff_tts_pref in ("edge_tts", "kokoro_local")
    )
    pref_tag = f"|{eff_tts_pref}" if eff_tts_pref != "auto" else ""
    # Universal warm studio baritone broadcast EQ applied to ALL male narrators & male characters
    # (boosts deep masculine chest resonance 115-215Hz and cuts robotic metallic harshness @ 2.8kHz!)
    is_female_voice = any(
        fv in str(vprof.get("gemini_voice", "")).lower() or fv in str(vprof.get("edge_voice", "")).lower()
        for fv in ("aoede", "kore", "leda", "puck", "swara", "ava", "jenny", "aria", "tanishaa", "shruti", "pallavi", "aarohi")
    )
    default_warm_eq = (
        "highpass=f=85,equalizer=f=240:width_type=q:w=1.1:g=1.6,equalizer=f=3000:width_type=q:w=1.1:g=-1.2"
        if is_female_voice
        else (
            "highpass=f=60,equalizer=f=135:width_type=q:w=1.0:g=2.4,equalizer=f=2850:width_type=q:w=1.1:g=-2.6,"
            "equalizer=f=4600:width_type=q:w=1.1:g=2.6,equalizer=f=8200:width_type=q:w=1.2:g=1.8"
            if eff_delivery == "hook_climax_hype"
            else (
                "highpass=f=52,equalizer=f=118:width_type=q:w=1.0:g=4.2,equalizer=f=215:width_type=q:w=1.1:g=2.0,equalizer=f=2850:width_type=q:w=1.1:g=-2.8,equalizer=f=6800:width_type=q:w=1.3:g=-1.6"
                if _is_hindi_like
                else "highpass=f=65,equalizer=f=135:width_type=q:w=1.1:g=1.8,equalizer=f=3400:width_type=q:w=1.2:g=1.4,equalizer=f=7600:width_type=q:w=1.3:g=0.8"
            )
        )
    )
    effective_eq_af = (eq_filter_override or "").strip() or default_warm_eq
    spd_tag = f"|spd={eff_narrator_speed:.3f}" if abs(eff_narrator_speed - 1.0) > 0.005 else ""
    ovr_tag = f"|v={vprof['gemini_voice']}|ev={vprof['edge_voice']}|ep={vprof.get('edge_pitch', '')}|dm={eff_delivery}|eq={effective_eq_af}{spd_tag}"
    cache_ver = "v5_dynamic_hook_climax" if _is_hindi_like else "v7_continuous_us_multilingual_hd"
    voice_sig = hashlib.sha1(
        f"{cache_ver}|{expressive_text}|{language_tone}|{use_local_only}{pref_tag}{ovr_tag}".encode("utf-8", errors="ignore")
    ).hexdigest()[:12]
    if output_wav_path.exists() and output_wav_path.stat().st_size > 2048 and sig_file.exists():
        cached_d = get_wav_duration_sec(output_wav_path)
        if sig_file.read_text(encoding="utf-8", errors="ignore").strip() == voice_sig and 0.6 <= cached_d <= max_sane_dur:
            return output_wav_path, max(1.0, cached_d), "cached"
    # Clear stale WAV if text was edited or legacy cache version expired
    output_wav_path.unlink(missing_ok=True)

    def _finalize_cached(dur_val: float, eng_label: str) -> Tuple[Path, float, str]:
        if (effective_eq_af or abs(eff_narrator_speed - 1.0) > 0.005) and output_wav_path.exists() and output_wav_path.stat().st_size > 1024:
            try:
                ffmpeg_eq = imageio_ffmpeg.get_ffmpeg_exe()
                eq_tmp = output_wav_path.with_suffix(".chareq.wav")
                # On Vertex/Gemini/Cloud/Kokoro TTS (where Edge SSML pitch wasn't applied), add a crisp,
                # natural +4.2% (~0.7 semitone) energetic pitch lift during Hook & Climax persuasive delivery!
                if eff_delivery == "hook_climax_hype" and not str(eng_label).startswith("edge_tts"):
                    compensated_atempo = max(0.80, min(1.60, (eff_narrator_speed / 1.042) * 1.026))
                    pitch_prefix = f"asetrate=24000*1.042,aresample=24000,atempo={compensated_atempo:.4f},"
                elif abs(eff_narrator_speed - 1.0) > 0.005:
                    pitch_prefix = f"atempo={eff_narrator_speed:.4f},"
                else:
                    pitch_prefix = ""
                comp_af = (
                    "acompressor=threshold=-16dB:ratio=2.5:attack=8:release=90"
                    if eff_delivery == "hook_climax_hype"
                    else "acompressor=threshold=-18dB:ratio=2.1:attack=12:release=110"
                )
                subprocess.run(
                    [
                        ffmpeg_eq, "-y", "-i", str(output_wav_path),
                        "-af", f"{pitch_prefix}{effective_eq_af},{comp_af}",
                        "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                        str(eq_tmp),
                    ],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                if eq_tmp.exists() and eq_tmp.stat().st_size > 1024:
                    eq_tmp.replace(output_wav_path)
                    dur_val = _trim_wav_edge_silence(output_wav_path, lead_keep_sec=0.05, tail_keep_sec=0.14)
            except Exception:
                pass
        sig_file.write_text(voice_sig, encoding="utf-8")
        return output_wav_path, dur_val, eng_label

    # 1. Google Cloud TTS Chirp 3 HD (if explicitly enabled & credentials + library installed)
    if cfg.use_cloud_tts_chirp3 and not use_local_only:
        try:
            from google.cloud import texttospeech  # type: ignore

            tts_client = texttospeech.TextToSpeechClient()
            ssml_body = ssml_voice_cues if "<break" in (ssml_voice_cues or "") else plain_text
            synthesis_input = texttospeech.SynthesisInput(ssml=f"<speak>{ssml_body}</speak>")
            voice = texttospeech.VoiceSelectionParams(
                language_code=vprof["language_code"],
                name=vprof["chirp3_voice"],
            )
            audio_config = texttospeech.AudioConfig(
                audio_encoding=texttospeech.AudioEncoding.LINEAR16,
                sample_rate_hertz=24000,
                speaking_rate=1.06,
            )
            response = tts_client.synthesize_speech(input=synthesis_input, voice=voice, audio_config=audio_config)
            tmp_raw = output_wav_path.with_suffix(".chirp.wav")
            tmp_raw.write_bytes(response.audio_content)
            _convert_any_audio_to_wav24k(tmp_raw, output_wav_path)
            tmp_raw.unlink(missing_ok=True)
            dur = _trim_wav_edge_silence(output_wav_path)
            if 0.5 < dur <= max_sane_dur:
                return _finalize_cached(dur, "cloud_tts_chirp3_hd")
        except Exception as exc:
            logger.debug("Cloud TTS Chirp 3 HD skipped (%s); trying Gemini 3.8 TTS.", exc)

    # 2. Gemini 3.8 Flash TTS (Vertex AI strictly verbatim `contents=plain_text` + anti-repetition guard!)
    if cfg.has_valid_gemini_key and not use_local_only:
        tts_model = resolve_current_model(TTS_EXPRESSIVE_MODEL, "gemini-3.8-flash-tts")
        v_creds, v_proj = get_vertex_adc_credentials()
        if v_creds is not None and v_proj:
            import time as _t
            vertex_models = [tts_model, tts_model, "gemini-3.8-flash-lite-tts", "gemini-3.8-flash-lite-tts"]
            for attempt, m_try in enumerate(vertex_models, start=1):
                try:
                    client = get_genai_client(cfg.gemini_api_key)
                    # CRITICAL: Gemini 3.8 TTS treats `contents` strictly as a verbatim transcript and natively
                    # performs official inline `<short pause>`, `<pause>`, `<long pause>` tags with human prosody.
                    # Never prepend "Speak naturally..." or pass `system_instruction` on Vertex AI (returns 400)!
                    resp = client.models.generate_content(
                        model=m_try,
                        contents=expressive_text,
                        config=genai_types.GenerateContentConfig(
                            response_modalities=["AUDIO"],
                            speech_config=genai_types.SpeechConfig(
                                voice_config=genai_types.VoiceConfig(
                                    prebuilt_voice_config=genai_types.PrebuiltVoiceConfig(voice_name=vprof["gemini_voice"])
                                )
                            ),
                        ),
                    )
                    raw_pcm: Optional[bytes] = None
                    for cand in getattr(resp, "candidates", []) or []:
                        for part in getattr(getattr(cand, "content", None), "parts", []) or []:
                            if getattr(part, "inline_data", None) and part.inline_data.data:
                                raw_pcm = bytes(part.inline_data.data)
                                break
                        if raw_pcm:
                            break
                    if raw_pcm and len(raw_pcm) > 512:
                        if raw_pcm.startswith(b"RIFF"):
                            tmp_wav = output_wav_path.with_suffix(".vertex.wav")
                            tmp_wav.write_bytes(raw_pcm)
                            _convert_any_audio_to_wav24k(tmp_wav, output_wav_path)
                            tmp_wav.unlink(missing_ok=True)
                        else:
                            with wave.open(str(output_wav_path), "wb") as wf:
                                wf.setnchannels(1)
                                wf.setsampwidth(2)
                                wf.setframerate(24000)
                                wf.writeframes(raw_pcm)
                        dur = _trim_wav_edge_silence(output_wav_path)
                        if dur > max_sane_dur:
                            logger.warning(
                                "Vertex TTS (%s) returned abnormally long audio (%.2fs > %.2fs cap for %d words) — retrying to prevent speech repetition.",
                                m_try, dur, max_sane_dur, word_count,
                            )
                            output_wav_path.unlink(missing_ok=True)
                            continue
                        if dur > 0.5:
                            return _finalize_cached(dur, f"vertex_tts({m_try})")
                except Exception as exc:
                    err_low = str(exc).lower()
                    if any(tok in err_low for tok in ("429", "resource_exhausted", "quota", "503", "timeout")) and attempt < len(vertex_models):
                        _t.sleep(min(12.0, 1.8 * (2 ** (attempt - 1))))
                        continue
                    logger.info("Vertex Gemini 3.8 TTS fell back to Edge-TTS (attempt %d): %s", attempt, exc)
                    break
        else:
            try:
                client = get_genai_client(cfg.gemini_api_key)
                interaction = call_interaction_with_fallback(
                    client,
                    models=[tts_model, "gemini-3.8-flash-lite-tts"],
                    max_retries=2,
                    input=[
                        {
                            "type": "user_input",
                            "content": [
                                {
                                    "type": "text",
                                    "text": expressive_text,
                                    "annotations": [
                                        {
                                            "type": "speech_metadata",
                                            "style": vprof["style_prompt"],
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                    response_format={"type": "audio"},
                    generation_config={"speech_config": [{"voice": vprof["gemini_voice"]}]},
                )
                out_aud = getattr(interaction, "output_audio", None)
                if out_aud and getattr(out_aud, "data", None):
                    raw_bytes = (
                        base64.b64decode(out_aud.data)
                        if isinstance(out_aud.data, str)
                        else bytes(out_aud.data)
                    )
                    tmp_raw = output_wav_path.with_suffix(".gemini.wav")
                    tmp_raw.write_bytes(raw_bytes)
                    _convert_any_audio_to_wav24k(tmp_raw, output_wav_path)
                    tmp_raw.unlink(missing_ok=True)
                    dur = _trim_wav_edge_silence(output_wav_path)
                    if 0.5 < dur <= max_sane_dur:
                        return _finalize_cached(dur, f"gemini_tts({tts_model})")
                    output_wav_path.unlink(missing_ok=True)
            except Exception as exc:
                logger.info("Gemini 3.8 TTS fell back to Edge-TTS: %s", exc)

    # 2A. Zero-GCP Local Flow MCP `flow_narrate` (Unbilled Free-Tier AI Studio Gemini Voices -> 0 credits, $0 billing!)
    has_deva = bool(re.search(r"[\u0900-\u097F]", plain_text))
    flow_free_key = get_unbilled_flow_gemini_key()
    if flow_free_key and eff_tts_pref not in ("edge_tts", "kokoro_local"):
        try:
            from backend.flow_mcp_bridge import DEFAULT_FLOW_MCP_URL, FlowMCPClient

            f_client = FlowMCPClient(base_url=(flow_mcp_url or "").strip() or DEFAULT_FLOW_MCP_URL)
            if f_client.health(timeout=1.5):
                short_style = (
                    "warm affectionate storytelling"
                    if eff_delivery != "hook_climax_hype"
                    else "energetic dramatic trailer conviction"
                )
                res = f_client.narrate(
                    project="omni_zero_gcp_voice",
                    text=plain_text[:2800],
                    engine="gemini",
                    voice=vprof["gemini_voice"],
                    style=short_style,
                )
                if isinstance(res, dict) and not (has_deva and res.get("fell_back_from") == "gemini"):
                    raw_file = res.get("output") or res.get("file") or res.get("path")
                    if raw_file and Path(str(raw_file)).exists() and Path(str(raw_file)).stat().st_size > 256:
                        _convert_any_audio_to_wav24k(Path(str(raw_file)), output_wav_path)
                        dur = _trim_wav_edge_silence(output_wav_path)
                        if 0.5 < dur <= max_sane_dur:
                            return _finalize_cached(dur, f"flow_mcp_gemini({vprof['gemini_voice']})")
        except Exception as exc:
            logger.debug("Flow MCP unbilled Gemini TTS skipped (%s); falling back locally.", exc)

    # 2B. Local CPU Kokoro-82M ($0 via flow-mcp /api/narrate, English/non-Devanagari text; falls back cleanly to Edge-TTS)
    if (eff_tts_pref == "kokoro_local" or (ZERO_GCP_MODE and str(vprof.get("language_code", "")).startswith("en") and eff_tts_pref == "kokoro")) and not has_deva:
        try:
            from backend.flow_mcp_bridge import DEFAULT_FLOW_MCP_URL, FlowMCPClient

            kokoro_client = FlowMCPClient(base_url=(flow_mcp_url or "").strip() or DEFAULT_FLOW_MCP_URL)
            if kokoro_client.health(timeout=1.5):
                k_spd = 1.04 if eff_delivery == "hook_climax_hype" else 0.95
                k_voice = "af_heart" if is_female_voice else "am_michael"
                res = kokoro_client.narrate(project="omni_kokoro", text=plain_text[:2800], engine="kokoro", voice=k_voice, speed=k_spd)
                raw_file = None
                if isinstance(res, dict):
                    raw_file = res.get("output") or res.get("file") or res.get("path") or (res.get("files") or [None])[0]
                if raw_file and Path(str(raw_file)).exists() and Path(str(raw_file)).stat().st_size > 256:
                    _convert_any_audio_to_wav24k(Path(str(raw_file)), output_wav_path)
                    dur = _trim_wav_edge_silence(output_wav_path)
                    if dur > 0.5:
                        return _finalize_cached(dur, f"kokoro_local_cpu({k_voice})")
        except Exception as exc:
            logger.debug("Kokoro local CPU TTS skipped (%s); falling back to Edge-TTS.", exc)

    # 3. High-clarity Pause-Aware local Edge-TTS (zero-SSML-crash + Rubberband formant-preserved pacing & pitch)
    try:
        # When `eff_narrator_speed` applies exact FFmpeg `atempo` in `_finalize_cached`, keep Edge-TTS base rate neutral (+0%)
        # so `1.10x` and `1.15x` produce exact 1.10x and 1.15x tempos without double-compounding!
        e_rate = "+0%" if abs(eff_narrator_speed - 1.0) > 0.005 else str(vprof.get("edge_rate") or "-1%")
        e_pitch = str(vprof.get("edge_pitch") or "-5Hz")
        # Keep same-gender voice consistency on Devanagari Hindi (male narrator retries Madhur rather than switching to female Swara)!
        fb_cand = (
            vprof["edge_voice"]
            if has_deva
            else vprof["edge_fallback"]
        )
        edge_res = _synthesize_pause_aware_edge_tts(
            pause_segments or [(plain_text, 0.0)],
            output_wav_path,
            voice_candidates=(vprof["edge_voice"], fb_cand),
            edge_rate=e_rate,
            edge_pitch=e_pitch,
        )
        if edge_res is not None:
            dur, eng_lbl = edge_res
            return _finalize_cached(dur, eng_lbl)
    except Exception as exc:
        logger.debug("Edge-TTS fallback skipped: %s", exc)

    # 3B. Offline macOS Neural/System Speech (`say -v Lekha` for Hindi / `say -v Samantha` for English)
    #     Ensures intelligible spoken words even 100% offline — NEVER a silent 138 Hz synthetic buzzer hum!
    if shutil.which("say") and plain_text.strip():
        try:
            mac_voice = "Lekha" if has_deva else "Samantha"
            aiff_tmp = output_wav_path.with_suffix(".macsay.aiff")
            subprocess.run(
                ["say", "-v", mac_voice, "-o", str(aiff_tmp), plain_text[:2500]],
                check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
            )
            if aiff_tmp.exists() and aiff_tmp.stat().st_size > 1024:
                _convert_any_audio_to_wav24k(aiff_tmp, output_wav_path)
                aiff_tmp.unlink(missing_ok=True)
                dur = _trim_wav_edge_silence(output_wav_path)
                if dur > 0.5:
                    return _finalize_cached(dur, f"macos_say({mac_voice})")
            aiff_tmp.unlink(missing_ok=True)
        except Exception as exc:
            logger.debug("macOS say fallback skipped: %s", exc)

    # 4. Guaranteed offline voice-cadence WAV fallback
    sr = 24000
    dur_est = max(3.0, min(14.0, float(target_duration_sec)))
    n_samples = int(dur_est * sr)
    buf = bytearray(n_samples * 2)
    for i in range(n_samples):
        t = i / float(sr)
        cadence = 0.45 + 0.55 * abs(math.sin(2.0 * math.pi * 2.4 * t))
        sig = math.sin(2.0 * math.pi * 138.0 * t) + 0.4 * math.sin(2.0 * math.pi * 276.0 * t)
        val = int(4200 * cadence * sig)
        struct.pack_into("<h", buf, i * 2, max(-32767, min(32767, val)))

    with wave.open(str(output_wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(buf)
    return output_wav_path, dur_est, "offline_pcm_fallback"


# ==============================================================================
# MULTI-SPEAKER DIALOGUE CASTING ENGINE (Narrator + Distinct Character Voices!)
# ==============================================================================
GEMINI_CHARACTER_VOICE_ROSTER: Dict[str, Dict[str, str]] = {
    "narrator": {
        "gemini_voice": "Charon",
        "label": "Narrator (Deep Warm Baritone · Charon)",
        "edge_rate": "+6%",
        "edge_pitch": "-6Hz",
        "edge_gender": "male",
        "eq_af": "highpass=f=50,equalizer=f=118:width_type=q:w=1.0:g=4.5,equalizer=f=215:width_type=q:w=1.1:g=2.2,equalizer=f=2850:width_type=q:w=1.1:g=-2.8,equalizer=f=6800:width_type=q:w=1.3:g=-1.6",
        "color_ass": "&H0060D8FF",  # warm gold
    },
    "hero": {
        "gemini_voice": "Algenib",
        "label": "Hero / Warrior (Heavy Manly Bass · Algenib)",
        "edge_rate": "-4%",
        "edge_pitch": "-10Hz",
        "edge_gender": "male",
        "eq_af": "highpass=f=48,equalizer=f=110:width_type=q:w=1.0:g=5.2,equalizer=f=200:width_type=q:w=1.1:g=2.4,equalizer=f=2800:width_type=q:w=1.1:g=-2.6,equalizer=f=6500:width_type=q:w=1.3:g=-1.5",
        "color_ass": "&H0038A8FF",  # vibrant saffron-orange
    },
    "villain": {
        "gemini_voice": "Fenrir",
        "label": "Rival / Antagonist (Heavy Commanding Baritone · Fenrir)",
        "edge_rate": "-2%",
        "edge_pitch": "-8Hz",
        "edge_gender": "male",
        "eq_af": "highpass=f=50,equalizer=f=112:width_type=q:w=1.0:g=4.8,equalizer=f=210:width_type=q:w=1.1:g=2.0,equalizer=f=2900:width_type=q:w=1.0:g=-2.4,equalizer=f=6500:width_type=q:w=1.3:g=-1.5",
        "color_ass": "&H005858FF",  # fiery crimson
    },
    "mentor": {
        "gemini_voice": "Orus",
        "label": "Divine / Mentor / Sage (Deep Resonant Baritone · Orus)",
        "edge_rate": "-4%",
        "edge_pitch": "-7Hz",
        "edge_gender": "male",
        "eq_af": "highpass=f=52,equalizer=f=120:width_type=q:w=1.0:g=4.4,equalizer=f=220:width_type=q:w=1.1:g=2.0,equalizer=f=2800:width_type=q:w=1.1:g=-2.5,equalizer=f=6800:width_type=q:w=1.3:g=-1.5",
        "color_ass": "&H00FFE066",  # celestial cyan-gold
    },
    "female": {
        "gemini_voice": "Aoede",
        "label": "Female Lead / Ally (Expressive Clear · Aoede)",
        "edge_rate": "+0%",
        "edge_pitch": "+1Hz",
        "edge_gender": "female",
        "eq_af": "highpass=f=90,equalizer=f=250:width_type=q:w=1.0:g=1.8,equalizer=f=3200:width_type=q:w=1.1:g=-1.2",
        "color_ass": "&H00D088FF",  # luminous rose
    },
    "noble_warrior": {
        "gemini_voice": "Alnilam",
        "label": "Noble Warrior / Ally (Firm Authoritative Male · Alnilam)",
        "edge_rate": "-2%",
        "edge_pitch": "-4Hz",
        "edge_gender": "male",
        "eq_af": "highpass=f=55,equalizer=f=130:width_type=q:w=1.0:g=3.6,equalizer=f=240:width_type=q:w=1.1:g=1.8,equalizer=f=2900:width_type=q:w=1.1:g=-2.2,equalizer=f=6800:width_type=q:w=1.3:g=-1.4",
        "color_ass": "&H0090E8FF",  # crisp celestial gold
    },
    "youth": {
        "gemini_voice": "Puck",
        "label": "Child / Young Boy / Sidekick (Bright Energetic · Puck)",
        "edge_rate": "+3%",
        "edge_pitch": "+4Hz",
        "edge_gender": "male",
        "eq_af": "highpass=f=95,equalizer=f=300:width_type=q:w=1.0:g=1.8,equalizer=f=3400:width_type=q:w=1.1:g=-1.0",
        "color_ass": "&H0080FFA8",  # bright mint-aqua
    },
    "elder": {
        "gemini_voice": "Sadaltager",
        "label": "Elder / King / Veteran (Heavy Seasoned Bass · Sadaltager)",
        "edge_rate": "-6%",
        "edge_pitch": "-11Hz",
        "edge_gender": "male",
        "eq_af": "highpass=f=48,equalizer=f=108:width_type=q:w=1.0:g=5.0,equalizer=f=195:width_type=q:w=1.1:g=2.4,equalizer=f=2750:width_type=q:w=1.1:g=-2.8,equalizer=f=6400:width_type=q:w=1.3:g=-1.6",
        "color_ass": "&H0055CCFF",  # warm amber
    },
}

GEMINI_VOICE_NAMES_LIST: List[str] = [
    "Charon", "Algenib", "Fenrir", "Orus", "Aoede", "Puck", "Sadaltager", "Kore", "Leda", "Alnilam"
]

_ADULT_MALE_VOICES: Tuple[str, ...] = ("Charon", "Algenib", "Fenrir", "Orus", "Sadaltager", "Alnilam")
_FEMALE_VOICES: Tuple[str, ...] = ("Aoede", "Kore", "Leda", "Zephyr")
_YOUTH_VOICES: Tuple[str, ...] = ("Puck",)

_NARRATOR_ALIASES = {"narrator", "sutradhar", "सूत्रधार", "storyteller", "host", "voiceover", "vo"}


def _clean_speaker_key(name: str) -> str:
    """Strips stray surrounding quotes, brackets, and extra whitespace from LLM speaker keys."""
    s = str(name or "").strip()
    while s and s[0] in ('"', "'", "“", "”", "‘", "’", "[", "(", "`"):
        s = s[1:].strip()
    while s and s[-1] in ('"', "'", "“", "”", "‘", "’", "]", ")", "`"):
        s = s[:-1].strip()
    return re.sub(r"\s+", " ", s)


def _voice_is_compatible_with_archetype(voice_name: str, archetype: str) -> bool:
    """Prevents assigning child/female voices to adult male gods/warriors or vice versa."""
    if not voice_name or voice_name not in GEMINI_VOICE_NAMES_LIST:
        return False
    arch = (archetype or "hero").lower()
    if arch == "female":
        return voice_name in _FEMALE_VOICES
    if arch == "youth":
        return voice_name in _YOUTH_VOICES
    # All adult male archetypes: narrator, hero, noble_warrior, villain, mentor, elder
    return voice_name in _ADULT_MALE_VOICES


def _compatible_voice_pool(archetype: str) -> Tuple[str, ...]:
    arch = (archetype or "hero").lower()
    if arch == "female":
        return _FEMALE_VOICES
    if arch == "youth":
        return _YOUTH_VOICES
    return _ADULT_MALE_VOICES


def _infer_character_archetype(speaker_name: str, *, role_hint: str = "", character_bible: str = "") -> str:
    clean_spk = _clean_speaker_key(speaker_name)
    spk_low = clean_spk.lower()
    hint_low = str(role_hint or "").strip().lower()

    if not spk_low or spk_low in _NARRATOR_ALIASES or any(a in spk_low for a in ("narrat", "सूत्रधार", "sutradhar", "storyteller")):
        return "narrator"

    # 1. Explicit child/boy speakers FIRST (NEVER match 'youthful' in adult character descriptions!)
    if any(
        k in spk_low
        for k in ("little krishna", "bal shri krishna", "baal shri krishna", "bal krishna", "baal krishna", "bal shri hanuman", "bal hanuman", "baal hanuman", "child", "kid", "kanha", "कान्हा", "बाल श्रीकृष्ण", "बाल श्री कृष्ण", "बाल कृष्ण", "बाल श्री हनुमान", "बाल हनुमान")
    ):
        return "youth"

    # 2. Explicit female mythic/character names
    if any(
        k in spk_low
        for k in (
            "draupadi", "द्रौपदी", "sita", "सीता", "radha", "राधा", "yashoda", "यशोदा",
            "kunti", "कुंती", "gandhari", "गांधारी", "parvati", "पार्वती", "durga", "दुर्गा",
            "lakshmi", "लक्ष्मी", "saraswati", "सरस्वती", "kaikeyi", "mandodari", "devi", "देवी",
            "ananya", "meera", "rhea", "kaveri", "katara",
        )
    ) or re.search(r"\b(woman|girl|princess|queen|goddess|mother|female)\b", spk_low):
        return "female"

    # 3. Explicit elder / patriarch / guru names (checked before mentor/hero so Balarama/Bhishma/Drona get elder bass)
    if any(
        k in spk_low
        for k in (
            "balarama", "balram", "बलराम", "bhishma", "भीष्म", "dronacharya", "drona", "द्रोण",
            "dhritarashtra", "धृतराष्ट्र", "dasharatha", "दशरथ", "vidura", "विदुर",
            "kripacharya", "parashurama", "परशुराम", "grandfather", "maharaj",
        )
    ) or re.search(r"\belder\b", spk_low):
        return "elder"

    # 4. Explicit divine guide / mentor names (Shri Krishna gets resonant Orus, NEVER Puck!)
    if any(
        k in spk_low
        for k in (
            "shri krishna", "krishna", "श्रीकृष्ण", "कृष्ण", "shiva", "mahadev", "शिव", "महादेव",
            "vishnu", "विष्णु", "brahma", "ब्रह्मा", "narada", "नारद", "vyasa", "व्यास",
            "chanakya", "चाणक्य", "vasistha", "vishwamitra", "iroh", "yoda",
        )
    ) or re.search(r"\b(sage|rishi|guru|mentor|divine)\b", spk_low):
        return "mentor"

    # 5. Explicit rival / villain names
    if any(
        k in spk_low
        for k in (
            "duryodhana", "duryodhan", "दुर्योधन", "ravana", "ravan", "रावण",
            "kansa", "kans", "कंस", "shakuni", "शकुनि", "dushasana", "दुःशासन",
            "ashwatthama", "अश्वत्थामा", "hiranyakashipu", "mahishasura", "zuko", "viktor",
        )
    ) or re.search(r"\b(villain|rival|antagonist|asura|demon|warden|usurper)\b", spk_low):
        return "villain"

    # 6. Explicit noble secondary warriors / allies (distinct Alnilam voice!)
    if any(
        k in spk_low
        for k in (
            "arjuna", "arjun", "अर्जुन", "yudhishthira", "yudhishthir", "युधिष्ठिर",
            "karna", "karn", "कर्ण", "lakshmana", "lakshman", "लक्ष्मण",
            "nakula", "नकुल", "sahadeva", "सहदेव", "vibhishana", "sugriva",
        )
    ):
        return "noble_warrior"

    # 7. Explicit primary powerhouse warriors / heroes
    if any(
        k in spk_low
        for k in (
            "bheem", "bhima", "भीम", "hanuman", "हनुमान", "rama", "ram", "राम",
            "abhimanyu", "अभिमन्यु", "barbarik", "बर्बरीक", "prahlad", "prithviraj", "shivaji",
        )
    ):
        return "hero"

    # 8. Unknown character name: inspect role_hint & bible line carefully with word boundaries
    #    (avoid false positives like "youthful" matching "youth" or "divine sparks" matching "mentor"!)
    bible_snip = ""
    if character_bible:
        for line in character_bible.splitlines():
            if spk_low and re.search(rf"^\s*{re.escape(spk_low)}\s*[:\-]", line.strip().lower()):
                bible_snip = line.lower()
                break
        if not bible_snip:
            for line in character_bible.splitlines():
                if spk_low and spk_low in line.lower():
                    bible_snip = line.lower()
                    break
    blob = f"{hint_low} {bible_snip}"
    if re.search(r"\b(child|kid|toddler|young boy|little boy|8-year-old|9-year-old|10-year-old)\b", blob):
        return "youth"
    if re.search(r"\b(female|woman|girl|princess|queen|goddess|mother|lady|wife|sister|daughter)\b", blob):
        return "female"
    if re.search(r"\b(villain|rival|antagonist|demon|asura|tyrant|arrogant prince)\b", blob):
        return "villain"
    if re.search(r"\b(elder|grandfather|veteran|patriarch|sage|rishi|60-year|70-year|80-year)\b", blob):
        return "elder"
    if re.search(r"\b(mentor|divine guide|deity|god of|supreme lord|strategist)\b", blob):
        return "mentor"
    if re.search(r"\b(archer|diplomat|noble prince|righteous king|younger brother)\b", blob):
        return "noble_warrior"
    return "hero"


def parse_scene_dialogue_lines(
    voiceover_text: str,
    dialogue_lines: Optional[List[Any]] = None,
) -> List[Dict[str, str]]:
    """
    Parses multi-speaker dialogue lines from EITHER structured `scene.dialogue_lines` OR inline
    speaker-prefixed `voiceover_text` lines such as:
        Narrator: कुरुक्षेत्र की धरती काँप उठी!
        Bheem: दुर्योधन, आज मेरी प्रतिज्ञा पूरी होगी!
        [Duryodhana]: आ, देख ले कुरुराज की शक्ति!
    Returns an empty list `[]` if the scene is standard single-narrator prose (preserving legacy behavior).
    """
    parsed: List[Dict[str, str]] = []
    if dialogue_lines:
        for item in dialogue_lines:
            if isinstance(item, dict):
                spk = str(item.get("speaker") or "Narrator").strip()
                txt = str(item.get("text") or "").strip()
                emo = str(item.get("emotion") or "").strip()
                arch = str(item.get("voice_archetype") or "").strip()
            else:
                spk = str(getattr(item, "speaker", "Narrator") or "Narrator").strip()
                txt = str(getattr(item, "text", "") or "").strip()
                emo = str(getattr(item, "emotion", "") or "").strip()
                arch = str(getattr(item, "voice_archetype", "") or "").strip()
            if txt:
                parsed.append({"speaker": spk or "Narrator", "text": txt, "emotion": emo, "voice_archetype": arch})
        if parsed:
            return parsed

    raw = (voiceover_text or "").strip()
    if not raw or ":" not in raw:
        return []

    # Match lines beginning with `Speaker:` or `[Speaker]:` (supports Latin & Devanagari names!)
    line_re = re.compile(r"^\s*\[?([A-Za-z\u0900-\u097F][A-Za-z0-9\u0900-\u097F '\-]{1,28})\]?\s*:\s*(.+)$")
    candidate_lines: List[Dict[str, str]] = []
    for raw_ln in raw.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        m = line_re.match(ln)
        if m:
            spk = m.group(1).strip()
            txt = m.group(2).strip()
            # Guard against timestamps (`00:15`), URLs (`https:`), or short false positives (`Note:`)
            if spk.lower() in ("http", "https", "note", "tip", "step", "scene", "chapter", "title"):
                continue
            if txt:
                candidate_lines.append({"speaker": spk, "text": txt, "emotion": "", "voice_archetype": ""})
        elif candidate_lines:
            candidate_lines[-1]["text"] = f"{candidate_lines[-1]['text']} {ln}".strip()

    # Only activate multi-speaker mode if at least one speaker line was found AND either >1 lines or non-narrator speaker
    if len(candidate_lines) >= 2:
        return candidate_lines
    if len(candidate_lines) == 1 and candidate_lines[0]["speaker"].lower() not in _NARRATOR_ALIASES:
        return candidate_lines
    return []


def build_episode_voice_cast(
    scenes: List[Any],
    *,
    character_bible: str = "",
    language_tone: str = "",
    cast_overrides: Optional[Dict[str, str]] = None,
) -> Dict[str, Dict[str, str]]:
    """
    Deterministically casts every speaking character across an episode to a unique, role-authentic
    Gemini 3.8 TTS voice + Edge-TTS fallback + subtle character EQ + ASS subtitle color.
    Ensures Narrator, Hero, Villain, Mentor, Female Lead, and Youth NEVER accidentally share the same voice!
    """
    lang_low = (language_tone or "").lower()
    is_hindi_like = any(k in lang_low for k in ("hindi", "hinglish", "indian"))
    female_edge = "hi-IN-SwaraNeural" if is_hindi_like else "en-US-AvaMultilingualNeural"
    male_edge = "hi-IN-MadhurNeural" if is_hindi_like else "en-US-AndrewMultilingualNeural"

    speakers_order: List[Tuple[str, str]] = [("Narrator", "narrator")]
    seen_low: set = {"narrator"}

    for sc in scenes or []:
        dl_raw = getattr(sc, "dialogue_lines", None) if not isinstance(sc, dict) else sc.get("dialogue_lines")
        vo_raw = getattr(sc, "voiceover_text", "") if not isinstance(sc, dict) else sc.get("voiceover_text", "")
        for item in parse_scene_dialogue_lines(vo_raw, dl_raw):
            spk = _clean_speaker_key(item["speaker"])
            sl = spk.lower()
            if sl and sl not in seen_low:
                seen_low.add(sl)
                speakers_order.append((spk, item.get("voice_archetype", "")))

    # Also register characters listed in `character_bible` so Step 2 Cast UI shows them immediately
    if character_bible:
        from backend.config import parse_characters_from_bible

        for ch in parse_characters_from_bible(character_bible):
            c_name = _clean_speaker_key(ch["name"])
            cl = c_name.lower()
            if cl and cl not in seen_low:
                seen_low.add(cl)
                speakers_order.append((c_name, ""))

    overrides_norm = {
        _clean_speaker_key(k).lower(): _clean_speaker_key(v)
        for k, v in (cast_overrides or {}).items()
        if _clean_speaker_key(k) and _clean_speaker_key(v)
    }
    used_voices: set = set()
    cast_map: Dict[str, Dict[str, str]] = {}

    for spk_name, explicit_arch in speakers_order:
        sl = _clean_speaker_key(spk_name).lower()
        explicit_arch_l = _clean_speaker_key(explicit_arch).lower()
        # Infer from speaker name + bible FIRST so verbose LLM role descriptions never misclassify
        # an adult god/warrior as 'youth'! Only accept explicit_arch if it's an exact roster key.
        inferred_arch = _infer_character_archetype(spk_name, character_bible=character_bible)
        if sl in _NARRATOR_ALIASES:
            arch = "narrator"
        elif explicit_arch_l in GEMINI_CHARACTER_VOICE_ROSTER and not (
            explicit_arch_l == "youth" and inferred_arch != "youth"
        ):
            arch = explicit_arch_l
        else:
            arch = inferred_arch
        prof = dict(GEMINI_CHARACTER_VOICE_ROSTER.get(arch, GEMINI_CHARACTER_VOICE_ROSTER["hero"]))

        # Honor explicit override ONLY when it is valid, age/gender-compatible, and not already taken!
        cand_ovr = overrides_norm.get(sl, "")
        if (
            cand_ovr
            and _voice_is_compatible_with_archetype(cand_ovr, arch)
            and (cand_ovr not in used_voices or arch == "narrator")
        ):
            prof["gemini_voice"] = cand_ovr
        elif prof["gemini_voice"] in used_voices and arch != "narrator":
            # Avoid duplicate voices while staying STRICTLY within age/gender-compatible pool!
            pool = _compatible_voice_pool(arch)
            for cand_v in pool:
                if cand_v not in used_voices:
                    prof["gemini_voice"] = cand_v
                    break

        used_voices.add(prof["gemini_voice"])
        prof["archetype"] = arch
        prof["edge_voice"] = female_edge if prof.get("edge_gender") == "female" else male_edge
        prof["display_name"] = "सूत्रधार" if (is_hindi_like and sl in _NARRATOR_ALIASES) else _clean_speaker_key(spk_name)
        cast_map[sl] = prof
    return cast_map


def synthesize_multi_speaker_scene_voiceover(
    voiceover_text: str,
    ssml_voice_cues: str,
    output_wav_path: Path,
    *,
    dialogue_lines: Optional[List[Any]] = None,
    language_tone: str,
    target_duration_sec: float = 10.0,
    cast_profiles: Optional[Dict[str, Dict[str, str]]] = None,
    cast_overrides: Optional[Dict[str, str]] = None,
    character_bible: str = "",
    config: Optional[OmniStudioConfig] = None,
    prefer_fast_local_tts: bool = False,
    tts_engine_preference: str = "auto",
    flow_mcp_url: str = "",
    delivery_mode: str = "standard",
    narrator_speed: Optional[float] = None,
) -> Tuple[Path, float, str, List[Dict[str, Any]]]:
    """
    Synthesizes a scene containing 1+ distinct character dialogue lines (`Narrator`, `Bheem`, `Duryodhana`,
    `Little Krishna`, etc.), giving EVERY speaker their own distinct Gemini 3.8 TTS voice (or pitch-distinct
    Edge-TTS voice at $0), subtle character EQ, crisp turn-taking pauses, and returning exact
    per-line timing metadata for color-coded speaker subtitles!
    Falls back cleanly to standard single-voice `synthesize_scene_voiceover` if no speaker lines exist.
    """
    lines = parse_scene_dialogue_lines(voiceover_text, dialogue_lines)
    if not lines:
        p, d, eng = synthesize_scene_voiceover(
            voiceover_text,
            ssml_voice_cues,
            output_wav_path,
            language_tone=language_tone,
            target_duration_sec=target_duration_sec,
            config=config,
            prefer_fast_local_tts=prefer_fast_local_tts,
            tts_engine_preference=tts_engine_preference,
            flow_mcp_url=flow_mcp_url,
            delivery_mode=delivery_mode,
            narrator_speed=narrator_speed,
        )
        return p, d, eng, []

    sr = 24000
    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    profiles = dict(cast_profiles or {})
    if not profiles:
        profiles = build_episode_voice_cast(
            [{"dialogue_lines": lines, "voiceover_text": voiceover_text}],
            character_bible=character_bible,
            language_tone=language_tone,
            cast_overrides=cast_overrides,
        )

    lead_pad = 0.08
    turn_gap = 0.24
    tail_pad = 0.14
    combined_pcm = bytearray(b"\x00\x00" * int(round(lead_pad * sr)))
    cursor = lead_pad
    segments_meta: List[Dict[str, Any]] = []
    engines_used: List[str] = []

    for idx, ln in enumerate(lines):
        spk = _clean_speaker_key(ln["speaker"])
        sl = spk.lower()
        is_narr = is_narrator_speaker(spk)
        prof = profiles.get(sl)
        if prof is None:
            arch = _infer_character_archetype(spk, character_bible=character_bible)
            prof = dict(GEMINI_CHARACTER_VOICE_ROSTER.get(arch, GEMINI_CHARACTER_VOICE_ROSTER["hero"]))
            prof["display_name"] = spk
            prof["edge_voice"] = get_language_voice_profile(language_tone)["edge_voice"]

        line_wav = output_wav_path.with_suffix(f".spk_{idx:02d}.wav")
        line_dm = delivery_mode if is_narr else "standard"
        # Locked toddler Kanhaiya voice (User-approved Option 2: Achernar + coupled formant/pitch lift)
        is_toddler_krishna = (not is_narr) and any(
            tok in sl
            for tok in ("bal shri krishna", "baal shri krishna", "bal_shri_krishna", "bal krishna", "bal_krishna", "little krishna", "toddler krishna", "kanhaiya", "kanha", "बाल श्रीकृष्ण", "बाल श्री कृष्ण", "बाल कृष्ण", "कन्हैया", "कान्हा", "नन्हे कृष्ण")
        )
        v_override = "Achernar" if is_toddler_krishna else prof.get("gemini_voice")
        eq_override = (
            "highpass=f=100"
            if is_toddler_krishna
            else prof.get("eq_af")
        )
        spoken_ln_text = (
            enforce_deity_honorifics(ln["text"], include_english_ram=True)
            if is_narr
            else naturalize_character_dialogue(ln["text"], speaker=spk)
        )
        lp, ldur, leng = synthesize_scene_voiceover(
            spoken_ln_text,
            spoken_ln_text,
            line_wav,
            language_tone=language_tone,
            target_duration_sec=max(2.0, target_duration_sec / max(1, len(lines))),
            config=config,
            prefer_fast_local_tts=prefer_fast_local_tts,
            tts_engine_preference=tts_engine_preference,
            flow_mcp_url=flow_mcp_url,
            voice_override=v_override,
            edge_voice_override=prof.get("edge_voice"),
            edge_rate_override=prof.get("edge_rate"),
            edge_pitch_override="+10Hz" if is_toddler_krishna else prof.get("edge_pitch"),
            eq_filter_override=eq_override,
            delivery_mode=line_dm,
            is_character_dialogue=(not is_narr),
            speaker_name=spk,
            narrator_speed=narrator_speed if is_narr else None,
        )
        if is_toddler_krishna and Path(lp).exists() and not str(leng).startswith("edge_tts"):
            try:
                ffmpeg_tk = imageio_ffmpeg.get_ffmpeg_exe()
                tk_tmp = Path(lp).with_suffix(".toddler.wav")
                subprocess.run(
                    [
                        ffmpeg_tk, "-y", "-i", str(lp),
                        "-af", (
                            "asetrate=24000*1.12,aresample=24000,atempo=0.92,"
                            "highpass=f=130,equalizer=f=320:width_type=q:w=1.1:g=1.2,"
                            "equalizer=f=3600:width_type=q:w=1.2:g=-1.8,"
                            "loudnorm=I=-16.0:TP=-1.5:LRA=9"
                        ),
                        "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                        str(tk_tmp),
                    ],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                if tk_tmp.exists() and tk_tmp.stat().st_size > 1024:
                    tk_tmp.replace(lp)
            except Exception:
                pass
        with wave.open(str(lp), "rb") as wf_l:
            raw_l = wf_l.readframes(wf_l.getnframes())
        actual_l_dur = (len(raw_l) // 2) / float(sr)
        combined_pcm.extend(raw_l)
        segments_meta.append({
            "speaker": prof.get("display_name") or spk,
            "raw_speaker": spk,
            "text": _strip_ssml_for_plain_tts(spoken_ln_text),
            "start_sec": round(cursor, 3),
            "end_sec": round(cursor + actual_l_dur, 3),
            "color_ass": prof.get("color_ass", "&H0060D8FF"),
            "gemini_voice": prof.get("gemini_voice", "Charon"),
        })
        engines_used.append(f"{spk}:{leng}")
        cursor += actual_l_dur
        if idx < len(lines) - 1:
            combined_pcm.extend(b"\x00\x00" * int(round(turn_gap * sr)))
            cursor += turn_gap

    combined_pcm.extend(b"\x00\x00" * int(round(tail_pad * sr)))
    cursor += tail_pad

    with wave.open(str(output_wav_path), "wb") as wf_o:
        wf_o.setnchannels(1)
        wf_o.setsampwidth(2)
        wf_o.setframerate(sr)
        wf_o.writeframes(combined_pcm)

    return output_wav_path, round(cursor, 3), f"multi_speaker({', '.join(engines_used[:3])})", segments_meta


def _compose_topic_lyria_prompt(
    topic: str,
    niche: str,
    bgm_style_reference: str,
    config: OmniStudioConfig,
) -> str:
    """
    Distills ANY topic + niche into a rich, culturally authentic, strictly instrumental
    film-score prompt tailored for Google Vertex AI `lyria-002` (e.g. Indian devotional bansuri,
    tanpura, sitar & emotive strings for mythological/spiritual topics; Hans Zimmer cello & brass
    for historical epics; sleek futuristic synth for AI/tech; warm piano & pulse for finance).
    """
    prof = get_niche_profile(niche)
    base_fallback = (
        f"Cinematic documentary film score tailored to '{topic}' ({niche}). "
        f"{bgm_style_reference or prof['music_vibe']}. "
        f"Rich emotional instrumentation, warm low-end depth, clean midrange space for voiceover, "
        f"strictly instrumental, zero vocals, zero singing."
    )
    if not config.has_valid_gemini_key or not topic.strip():
        return base_fallback

    try:
        client = get_genai_client(config.gemini_api_key, location="global")
        ask = (
            f"Write ONE concise 35-to-50 word instrumental music generation prompt for Google Lyria "
            f"to score a high-retention video about:\n"
            f"Topic: {topic}\nNiche: {niche}\nExisting vibe hint: {bgm_style_reference}\n\n"
            f"RULES:\n"
            f"- For Indian devotional/mythology/war: use authentic Indian bansuri flute, tanpura, sitar, pakhawaj, heroic strings & shankh.\n"
            f"- For US Tech, Finance, Science, Geopolitics, Business, or Education: MUST be in a BRIGHT, UPLIFTING, PLEASANT MAJOR KEY "
            f"(sunny Rhodes piano, warm acoustic guitar, cheerful marimba, sparkling pizzicato strings, crisp upbeat modern pulse). "
            f"STRICTLY NO sad, moody, dark, minor-key, brooding, or depressing chords!\n"
            f"- Only use dark/minor suspense for explicit Horror or Crime genres.\n"
            f"- Specify upbeat tempo, crisp warmth, and strictly instrumental (no vocals, no lyrics, no speech).\n"
            f"- Output ONLY the raw prompt sentence in English (no quotes, no markdown)."
        )
        inter = call_interaction_with_fallback(
            client,
            models=[resolve_current_model(FAST_AGENT_MODEL, "gemini-3.8-flash")],
            max_retries=1,
            input=ask,
        )
        txt = (getattr(inter, "output_text", None) or "").strip().strip('"').strip("'")
        if len(txt) >= 24:
            if "instrumental" not in txt.lower():
                txt += ", strictly instrumental, no vocals"
            return txt[:480]
    except Exception as exc:
        logger.debug("Topic Lyria prompt distillation used baseline (%s)", exc)

    return base_fallback


def _normalize_wav_lufs(src_wav: Path, dst_wav: Path, *, target_i: float = -15.0) -> Path:
    """
    Applies safe, zero-DC-offset RMS + true-peak normalization directly on 24kHz PCM WAV.
    Avoids FFmpeg single-pass `loudnorm` bugs (which can inject DC offsets or noise bursts on
    short/quiet clips) while guaranteeing consistent, crystal-clear broadcast loudness!
    """
    if not src_wav.exists() or src_wav.stat().st_size < 128:
        return dst_wav
    try:
        with wave.open(str(src_wav), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        if sw != 2 or ch != 1 or len(raw) < 4:
            if src_wav != dst_wav:
                dst_wav.write_bytes(raw if False else src_wav.read_bytes())
            return dst_wav

        n = len(raw) // 2
        samples = struct.unpack(f"<{n}h", raw[: n * 2])
        # Compute mean (DC offset) and RMS across active samples
        mean_val = sum(samples) / float(n)
        sq_sum = 0.0
        peak = 0.0
        for s in samples:
            c = s - mean_val
            ac = abs(c)
            if ac > peak:
                peak = ac
            sq_sum += c * c
        rms = math.sqrt(sq_sum / float(n))

        # Never amplify pure silence or near-silence!
        if rms < 45.0 or peak < 120.0:
            if src_wav != dst_wav:
                dst_wav.write_bytes(src_wav.read_bytes())
            return dst_wav

        target_rms = 32767.0 * math.pow(10.0, float(target_i) / 20.0)
        gain = max(0.15, min(6.0, target_rms / rms))
        # True-peak ceiling at -1.5 dBFS (27500) so normalization never clips
        max_safe_gain = 27500.0 / peak
        gain = min(gain, max_safe_gain)

        out = bytearray(n * 2)
        for i, s in enumerate(samples):
            val = int(max(-32767, min(32767, (s - mean_val) * gain)))
            struct.pack_into("<h", out, i * 2, val)

        dst_wav.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(dst_wav), "wb") as wf_out:
            wf_out.setnchannels(1)
            wf_out.setsampwidth(2)
            wf_out.setframerate(sr)
            wf_out.writeframes(out)
        return dst_wav
    except Exception as exc:
        logger.debug("PCM RMS normalization skipped (%s); keeping raw WAV.", exc)
        if src_wav != dst_wav and src_wav.exists():
            dst_wav.write_bytes(src_wav.read_bytes())
        return dst_wav


def _apply_hollywood_eq_master(src_wav: Path, dst_wav: Path, *, mode: str = "bgm", target_i: float = -14.5) -> Path:
    """
    Applies broadcast Hollywood bass/treble EQ + glue compression via FFmpeg and
    safe zero-DC RMS normalization:
    - `bgm`: Punchy sub-bass (+5.2dB @ 78Hz), speech-pocket dip (-3.2dB @ 1.35kHz),
      crisp treble sparkle (+4.8dB @ 5.4kHz), gentle cinema compressor.
    - `voice`: Clean rumble cut (75Hz), warm broadcast chest (+2.4dB @ 165Hz),
      crisp vocal presence (+2.8dB @ 3.2kHz), smooth leveling.
    """
    if not src_wav.exists() or src_wav.stat().st_size < 256:
        return dst_wav
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    af = (
        "highpass=f=32,"
        "bass=g=5.2:f=78:w=0.6,"
        "equalizer=f=1350:width_type=q:w=0.9:g=-3.2,"
        "treble=g=4.8:f=5400:w=0.65,"
        "acompressor=threshold=-18dB:ratio=2.4:attack=15:release=140"
        if mode == "bgm"
        else (
            "highpass=f=75,"
            "equalizer=f=165:width_type=q:w=1.1:g=2.4,"
            "equalizer=f=3200:width_type=q:w=1.0:g=2.8,"
            "acompressor=threshold=-20dB:ratio=2.2:attack=12:release=110"
        )
    )
    eq_tmp = dst_wav.with_suffix(f".eq_{mode}.wav")
    try:
        subprocess.run(
            [
                ffmpeg_exe, "-y",
                "-i", str(src_wav),
                "-af", af,
                "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                str(eq_tmp),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        _normalize_wav_lufs(eq_tmp, dst_wav, target_i=target_i)
        eq_tmp.unlink(missing_ok=True)
        return dst_wav
    except Exception as exc:
        logger.debug("Hollywood EQ master (%s) fell back to plain norm: %s", mode, exc)
        eq_tmp.unlink(missing_ok=True)
        return _normalize_wav_lufs(src_wav, dst_wav, target_i=target_i)


def _synthesize_hollywood_script_synced_score(
    output_wav: Path,
    *,
    duration_sec: float,
    topic: str,
    niche: str,
    bgm_preset: str,
    bgm_style_reference: str,
    scene_timeline: Optional[List[Dict[str, Any]]] = None,
) -> Path:
    """
    Fast vectorized NumPy Hollywood cinema score generator synced to `scene_timeline`:
    combines deep sub-bass pulses, harmonic brass swells, rhythmic spiccato cello/synth
    ostinato, taiko/cinematic drums, crisp treble ticks/air, and beat-synced risers &
    sub-bass impact hits on Hook / Retention / Climax cuts.
    """
    sr = 24000
    total_dur = max(8.0, float(duration_sec) + 3.0)
    n = int(round(total_dur * sr))
    t = np.arange(n, dtype=np.float32) / float(sr)

    low_t = f"{topic} {niche} {bgm_preset} {bgm_style_reference}".lower()
    is_epic_war = any(
        k in low_t
        for k in ("war drums", "mahabharata war", "battlefield", "gada", "yuddha", "climax fight", "epic war", "battle score", "taiko", "war", "duel", "combat")
    )
    is_horror = (not is_epic_war) and any(
        k in low_t
        for k in ("horror", "haunted", "ghost", "supernatural", "terror", "eerie", "dread", "paranormal", "curse", "creepy")
    )
    is_devotional = (not is_epic_war and not is_horror) and any(
        k in low_t
        for k in (
            "religious", "devotional", "bhakti", "shyam", "krishna", "khatu", "ram", "shiv",
            "mahabharat", "hanuman", "temple", "spirit", "myth", "vedic", "gita", "bansuri", "tanpura",
        )
    )
    is_tech_lofi = (not is_devotional) and any(
        k in low_t for k in ("bytebytego", "fireship", "reducible", "system design", "lo-fi pulse", "kafka", "microservice", "kubernetes", "sql index")
    )
    is_science_wonder = (not is_devotional and not is_tech_lofi) and any(
        k in low_t for k in ("3blue1brown", "veritasium", "branch education", "piano wonder", "physics", "transistor", "quantum", "optics", "electromagnetic", "relativity")
    )
    is_finance_doc = (not is_devotional and not is_tech_lofi and not is_science_wonder) and any(
        k in low_t for k in ("plain bagel", "money & macro", "whiteboard finance", "executive finance", "roth ira", "401(k)", "mortgage", "federal reserve", "compound", "investing", "finance")
    )
    is_geo_essay = (not is_devotional and not is_tech_lofi and not is_science_wonder and not is_finance_doc) and any(
        k in low_t for k in ("wendover", "polymatter", "reallifelore", "geopolitics & business essay", "editorial pulse", "supply chain", "logistics", "high-speed rail", "chokepoint")
    )
    is_edu_tech = (not is_devotional) and any(
        k in low_t
        for k in ("education", "science", "physics", "math", "topper", "tech", "ai", "space", "finance", "gadget", "startup")
    )

    intensity = np.full(n, 0.72, dtype=np.float32)
    impact_times: List[float] = [0.08]
    riser_times: List[float] = []

    if scene_timeline:
        high_kw = ("war", "vietnam", "embassy", "helicopter", "attack", "battle", "crisis", "panic", "collapse", "communist", "shock", "secret", "betray", "explosion", "escape", "climax", "breakthrough", "danger")
        calm_kw = ("outro", "subscribe", "peace", "aftermath", "lesson", "summary", "quiet", "morning")
        for sc_idx, item in enumerate(scene_timeline):
            s0 = max(0.0, float(item.get("start_sec", 0.0)))
            sd = max(1.0, float(item.get("duration_sec", 8.0)))
            i0 = min(n, int(s0 * sr))
            i1 = min(n, int((s0 + sd) * sr))
            if i1 <= i0:
                continue
            phase = str(item.get("beat_phase", "")).lower()
            blob = f"{item.get('chapter_label', '')} {item.get('voiceover_text', '')} {item.get('sfx_cue', '')}".lower()
            lvl = 0.72
            if "hook" in phase:
                lvl = 0.94
                if s0 > 0.2:
                    impact_times.append(s0 + 0.06)
            elif "climax" in phase:
                lvl = 1.05
                if s0 > 1.2:
                    riser_times.append(s0)
                impact_times.append(s0 + 0.05)
            elif "retention" in phase:
                lvl = 0.92
                if s0 > 1.2:
                    riser_times.append(s0)
                impact_times.append(s0 + 0.05)
            elif "outro" in phase:
                lvl = 0.62
            if any(k in blob for k in high_kw):
                lvl = min(1.08, lvl + 0.14)
                if sc_idx % 2 == 0 and s0 > 1.0:
                    impact_times.append(s0 + 0.05)
            elif any(k in blob for k in calm_kw):
                lvl = max(0.50, lvl - 0.14)
            intensity[i0:i1] = lvl
        win = max(1, int(0.8 * sr))
        kernel = np.ones(win, dtype=np.float32) / float(win)
        intensity = np.convolve(intensity, kernel, mode="same").astype(np.float32)

    drum_weight = 0.30
    tick_weight = 0.17
    brass_weight = 0.25
    ost_weight = 0.22
    if is_epic_war:
        bpm = 116.0
        roots = np.array([55.00, 61.74, 65.41, 49.00], dtype=np.float32)
        melody = np.array([220.00, 233.08, 293.66, 329.63, 349.23, 440.00, 466.16], dtype=np.float32)
        is_minor = True
        drum_weight, tick_weight, brass_weight, ost_weight = 0.48, 0.22, 0.42, 0.34
    elif is_horror:
        bpm = 74.0
        roots = np.array([46.25, 49.00, 43.65, 46.25], dtype=np.float32)
        melody = np.array([185.00, 196.00, 220.00, 233.08, 277.18, 293.66], dtype=np.float32)
        is_minor = True
        drum_weight, tick_weight, brass_weight, ost_weight = 0.20, 0.14, 0.36, 0.22
    elif is_devotional:
        bpm = 96.0
        roots = np.array([73.42, 73.42, 55.00, 65.41], dtype=np.float32)
        melody = np.array([293.66, 329.63, 369.99, 440.00, 493.88, 587.33, 659.25], dtype=np.float32)
        is_minor = False
    elif is_tech_lofi:
        # CoreArc Systems: bright, crisp, pleasant major-key modern tech groove (C major / G major uplifting!)
        bpm = 116.0
        roots = np.array([130.81, 98.00, 110.00, 87.31], dtype=np.float32)
        melody = np.array([523.25, 587.33, 659.25, 783.99, 880.00, 1046.50], dtype=np.float32)
        is_minor = False
        drum_weight, tick_weight, brass_weight, ost_weight = 0.14, 0.16, 0.12, 0.36
    elif is_science_wonder:
        # VectorLab 3D: radiant, bright major-key sparkling piano & marimba discovery!
        bpm = 112.0
        roots = np.array([130.81, 146.83, 110.00, 98.00], dtype=np.float32)
        melody = np.array([392.00, 440.00, 493.88, 523.25, 587.33, 659.25, 783.99, 880.00], dtype=np.float32)
        is_minor = False
        drum_weight, tick_weight, brass_weight, ost_weight = 0.10, 0.10, 0.14, 0.36
    elif is_finance_doc:
        # MacroCurve Finance: warm, sunny, pleasant major-key acoustic guitar & Rhodes piano!
        bpm = 110.0
        roots = np.array([98.00, 110.00, 130.81, 146.83], dtype=np.float32)
        melody = np.array([392.00, 440.00, 493.88, 587.33, 659.25, 783.99], dtype=np.float32)
        is_minor = False
        drum_weight, tick_weight, brass_weight, ost_weight = 0.11, 0.12, 0.14, 0.35
    elif is_geo_essay:
        # Meridian Brief: breezy, crisp, upbeat major-key travel marimba & acoustic editorial pulse!
        bpm = 114.0
        roots = np.array([110.00, 87.31, 130.81, 98.00], dtype=np.float32)
        melody = np.array([329.63, 392.00, 440.00, 523.25, 587.33, 659.25, 783.99], dtype=np.float32)
        is_minor = False
        drum_weight, tick_weight, brass_weight, ost_weight = 0.14, 0.16, 0.14, 0.35
    elif is_edu_tech:
        bpm = 116.0
        roots = np.array([130.81, 98.00, 110.00, 87.31], dtype=np.float32)
        melody = np.array([392.00, 440.00, 523.25, 587.33, 659.25, 783.99], dtype=np.float32)
        is_minor = False
        drum_weight, tick_weight, brass_weight, ost_weight = 0.14, 0.16, 0.13, 0.34
    else:
        bpm = 112.0
        roots = np.array([130.81, 98.00, 110.00, 87.31], dtype=np.float32)
        melody = np.array([392.00, 440.00, 523.25, 587.33, 659.25, 783.99], dtype=np.float32)
        is_minor = False
        drum_weight, tick_weight, brass_weight, ost_weight = 0.14, 0.15, 0.14, 0.34

    beat_sec = 60.0 / bpm
    bar_sec = beat_sec * 4.0
    bar_idx = (np.floor(t / bar_sec).astype(np.int32)) % len(roots)
    root_f = roots[bar_idx]
    third_ratio = np.float32(1.1892 if is_minor else 1.2599)

    dt = np.float32(1.0 / sr)
    ph_root = np.cumsum(2.0 * np.pi * root_f * dt, dtype=np.float64).astype(np.float32)
    ph_fifth = np.cumsum(2.0 * np.pi * (root_f * 1.4983) * dt, dtype=np.float64).astype(np.float32)
    ph_third = np.cumsum(2.0 * np.pi * (root_f * third_ratio * 2.0) * dt, dtype=np.float64).astype(np.float32)
    ph_high = np.cumsum(2.0 * np.pi * (root_f * 4.0) * dt, dtype=np.float64).astype(np.float32)

    beat_pos = (t % beat_sec) / beat_sec
    sub_pulse = np.exp(-beat_pos * 2.8) * 0.65 + 0.35
    sub_bass = (0.62 * np.sin(ph_root) + 0.28 * np.sin(ph_root * 2.0) + 0.14 * np.tanh(1.8 * np.sin(ph_root))) * sub_pulse

    bar_pos = (t % bar_sec) / bar_sec
    brass_swell = np.sin(np.pi * bar_pos) ** 1.3
    brass_pad = (
        0.38 * np.tanh(1.5 * np.sin(ph_root * 2.0))
        + 0.26 * np.sin(ph_fifth * 2.0)
        + 0.20 * np.sin(ph_third)
        + 0.14 * np.sin(ph_high)
    ) * (0.45 + 0.55 * brass_swell)

    eighth_sec = beat_sec * 0.5
    eighth_idx = np.floor(t / eighth_sec).astype(np.int32)
    eighth_pos = (t % eighth_sec) / eighth_sec
    ost_pattern = np.array([0, 3, 2, 3, 1, 3, 5, 4], dtype=np.int32)
    note_f = melody[ost_pattern[eighth_idx % len(ost_pattern)] % len(melody)]
    ph_ost = np.cumsum(2.0 * np.pi * note_f * dt, dtype=np.float64).astype(np.float32)
    ost_env = np.minimum(1.0, eighth_pos / 0.05) * np.exp(-eighth_pos * 5.2)
    ostinato = (
        0.52 * np.sin(ph_ost)
        + 0.26 * np.sin(ph_ost * 2.0)
        + 0.14 * np.sin(ph_ost * 3.0)
        + 0.08 * np.sin(ph_ost * 4.0)
    ) * ost_env

    halfbar_idx = np.floor(t / (beat_sec * 2.0)).astype(np.int32)
    halfbar_pos = (t % (beat_sec * 2.0)) / (beat_sec * 2.0)
    lead_f = melody[(halfbar_idx * 2 + bar_idx) % len(melody)] * np.float32(2.0 if not is_devotional else 1.0)
    vib = 1.0 + 0.004 * np.sin(2.0 * np.pi * 5.4 * t)
    ph_lead = np.cumsum(2.0 * np.pi * lead_f * vib * dt, dtype=np.float64).astype(np.float32)
    lead_env = np.sin(np.pi * halfbar_pos) ** 1.4
    lead_air = (0.65 * np.sin(ph_lead) + 0.25 * np.sin(ph_lead * 2.0) + 0.10 * np.sin(ph_lead * 3.0)) * lead_env

    rng = np.random.default_rng(4242)
    white_n = rng.uniform(-1.0, 1.0, size=n).astype(np.float32)
    hi_noise = np.empty_like(white_n)
    hi_noise[0] = 0.0
    hi_noise[1:] = (white_n[1:] - white_n[:-1]) * 0.65

    bar_beat = (t % bar_sec) / beat_sec
    kick_env = np.zeros(n, dtype=np.float32)
    for b_hit, amp in ((0.0, 1.0), (2.0, 0.72), (3.5, 0.55)):
        dist = bar_beat - b_hit
        mask = (dist >= 0.0) & (dist < 0.35)
        kick_env[mask] = np.maximum(kick_env[mask], np.float32(amp) * np.exp(-dist[mask] * 14.0))
    kick_pitch = 48.0 + 52.0 * kick_env
    ph_kick = np.cumsum(2.0 * np.pi * kick_pitch * dt, dtype=np.float64).astype(np.float32)
    taiko_drums = np.sin(ph_kick) * kick_env

    sixteenth_sec = beat_sec * 0.25
    six_pos = (t % sixteenth_sec) / sixteenth_sec
    tick_accent = np.where((np.floor(t / sixteenth_sec).astype(np.int32) % 2) == 0, 1.0, 0.55).astype(np.float32)
    tick_env = np.exp(-six_pos * 18.0) * tick_accent
    cinema_ticks = hi_noise * tick_env

    # Downbeat metallic cinema cymbal / air shimmer (adds crisp Hollywood treble sparkle)
    crash_env = np.exp(-bar_pos * 6.0).astype(np.float32)
    shimmer_freq = lead_f * np.float32(4.0)
    ph_shim = np.cumsum(2.0 * np.pi * shimmer_freq * dt, dtype=np.float64).astype(np.float32)
    cymbal_air = (0.72 * hi_noise * crash_env) + (0.28 * np.sin(ph_shim) * lead_env)

    mix = (
        0.34 * sub_bass * (0.75 + 0.35 * intensity)
        + brass_weight * brass_pad * (0.70 + 0.40 * intensity)
        + ost_weight * ostinato * (0.55 + 0.55 * intensity)
        + 0.14 * lead_air * (0.50 + 0.50 * intensity)
        + drum_weight * taiko_drums * np.clip((intensity - 0.52) * 1.9, 0.20, 1.15)
        + tick_weight * cinema_ticks * np.clip((intensity - 0.42) * 1.6, 0.25, 1.05)
        + 0.12 * cymbal_air * np.clip((intensity - 0.45) * 1.4, 0.22, 1.0)
    )

    for r_t in sorted(set(round(x, 2) for x in riser_times)):
        i_end = min(n, int(r_t * sr))
        r_len = min(i_end, int(1.15 * sr))
        if r_len > 200:
            p = np.linspace(0.0, 1.0, r_len, dtype=np.float32)
            sl = slice(i_end - r_len, i_end)
            riser_sig = (p ** 2.5) * (0.45 * hi_noise[sl] + 0.22 * np.sin(2.0 * np.pi * (180.0 + 700.0 * p * p) * p))
            mix[sl] += riser_sig

    for imp_t in sorted(set(round(x, 2) for x in impact_times)):
        i0 = max(0, min(n - 1, int(imp_t * sr)))
        imp_len = min(n - i0, int(1.45 * sr))
        if imp_len > 200:
            ti = np.arange(imp_len, dtype=np.float32) / float(sr)
            env_i = np.minimum(1.0, ti / 0.01) * np.exp(-ti * 2.4)
            fi = 38.0 + 56.0 * np.exp(-ti * 8.0)
            ph_i = np.cumsum(2.0 * np.pi * fi * dt, dtype=np.float64).astype(np.float32)
            mix[i0 : i0 + imp_len] += 0.46 * env_i * (np.sin(ph_i) + 0.35 * hi_noise[i0 : i0 + imp_len] * np.exp(-ti * 9.0))

    fade_in_n = min(n // 8, int(0.6 * sr))
    fade_out_n = min(n // 6, int(1.8 * sr))
    mix[:fade_in_n] *= np.linspace(0.0, 1.0, fade_in_n, dtype=np.float32)
    mix[-fade_out_n:] *= np.linspace(1.0, 0.0, fade_out_n, dtype=np.float32)
    mix = np.tanh(mix * 1.15).astype(np.float32)
    pcm = np.clip(mix * 28000.0, -32767.0, 32767.0).astype("<i2")

    output_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return output_wav


def _sanitize_lyria_prompt(raw_prompt: str, niche: str = "", bgm_preset: str = "") -> Tuple[str, str]:
    """
    Removes proper nouns, franchise/composer names, and copyrighted references that trigger
    Vertex AI `lyria-002` recitation blocks, returning `(cleaned_prompt, safe_generic_fallback)`.
    """
    cleaned = (raw_prompt or "").strip()
    strip_replacements = [
        (r"\b(?:inspired\s+by\s+)?Hans\s+Zimmer\b", "monumental orchestral cinema"),
        (r"\b(?:inspired\s+by\s+)?Christopher\s+Nolan\b", "grand cinematic"),
        (r"\b(?:inspired\s+by\s+)?Vangelis(?:-inspired)?\b", "lush warm analog"),
        (r"\bBlade\s+Runner\s*(?:style)?\b", "dark futuristic neon"),
        (r"\bInterstellar\b", "vast cosmic orchestral"),
        (r"\bMahabharata?\b", "ancient epic battle"),
        (r"\bRamayana?\b", "ancient heroic sacred"),
        (r"\bKurukshetra\b", "ancient open battlefield"),
        (r"\b(?:ByteByteGo|Fireship|Reducible|Veritasium|3Blue1Brown|Branch\s+Education|Plain\s+Bagel|Money\s*&\s*Macro|Wendover(?:\s+Productions)?|PolyMatter|RealLifeLore|Kurzgesagt|Peaky\s+Blinders|Prison\s+Break)\b", "modern documentary"),
        (r"\b(?:Bheem|Bhima|Duryodhana?|Arjuna?|Krishna|Shiva|Mahadev|Hanuman|Shyam)\b", "heroic ancient"),
    ]
    for pat, repl in strip_replacements:
        cleaned = re.sub(pat, repl, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if "instrumental" not in cleaned.lower():
        cleaned += ", strictly instrumental, no vocals"

    low_all = f"{cleaned} {niche} {bgm_preset}".lower()
    if any(k in low_all for k in ("war", "battle", "duel", "fight", "taiko", "epic", "climax")):
        generic_fb = (
            "Intense heroic ancient battle orchestral film soundtrack at 112 BPM, booming deep taiko and "
            "frame drums, powerful low brass horn fanfare, driving dark cello and violin ostinato, "
            "dramatic swelling climax percussion, strictly instrumental, no vocals"
        )
    elif any(k in low_all for k in ("horror", "haunted", "terror", "mystery", "suspense", "dark")):
        generic_fb = (
            "Eerie dark atmospheric suspense cinema soundtrack at 72 BPM, deep brooding sub-bass drone, "
            "tense dissonant bowed strings, sparse haunting piano notes, chilling shadowy ambience, "
            "strictly instrumental, no vocals"
        )
    elif any(k in low_all for k in ("devotional", "bhakti", "flute", "bansuri", "temple", "spiritual")):
        generic_fb = (
            "Soulful traditional Indian acoustic devotional soundtrack at 78 BPM, expressive bamboo flute melody, "
            "warm meditative string drone, gentle plucked acoustic strings, soft hand percussion, uplifting "
            "and reverent mood, strictly instrumental, no vocals"
        )
    else:
        generic_fb = (
            "Modern cinematic documentary orchestral soundtrack at 102 BPM, warm rhythmic cello ostinato, "
            "subtle acoustic piano pulse, clean light percussion, engaging emotional swells, "
            "strictly instrumental, no vocals"
        )
    return cleaned[:460], generic_fb


def _sanitize_bgm_pool_key(value: str, fallback: str = "default") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", (value or "").strip()).strip("_").lower()
    return (cleaned[:48] or fallback)


def resolve_channel_bgm_pool_dir(
    pool_root: Path,
    *,
    channel_id: str,
    bgm_preset: str,
    niche: str = "",
) -> Path:
    """
    Returns the deterministic per-channel + per-BGM-preset directory inside `storage/channel_bgm/`
    so each channel builds a signature reusable Lyria soundtrack library without cross-contaminating
    different moods (e.g., Epic War Drums vs. Soft Devotional Flute on DharmaGatha).
    """
    ch_slug = _sanitize_bgm_pool_key(channel_id or niche, fallback="channel_default")
    preset_key = (bgm_preset or DEFAULT_BGM_PRESET).strip()
    if preset_key == DEFAULT_BGM_PRESET and niche:
        preset_slug = _sanitize_bgm_pool_key(f"auto_{niche}", fallback="auto_bgm")
    else:
        preset_slug = _sanitize_bgm_pool_key(preset_key, fallback="default_bgm")
    return Path(pool_root) / ch_slug / preset_slug


def list_channel_bgm_pool_tracks(bucket_dir: Path) -> List[Path]:
    """Lists valid reusable WAV soundtrack loops stored in a channel's BGM pool directory."""
    bdir = Path(bucket_dir)
    if not bdir.exists() or not bdir.is_dir():
        return []
    tracks: List[Path] = []
    for p in sorted(bdir.glob("*.wav")):
        if p.name.startswith(".") or p.name.endswith(".tmp.wav"):
            continue
        try:
            if p.stat().st_size > 16384:
                tracks.append(p)
        except OSError:
            continue
    return tracks


def _select_channel_bgm_pool_track(tracks: Sequence[Path], *, topic: str = "") -> Path:
    """Deterministically picks a track from the channel pool so episodes rotate smoothly while re-renders stay stable."""
    if len(tracks) == 1:
        return tracks[0]
    seed = (topic or "default_episode").strip().lower().encode("utf-8", errors="ignore")
    idx = int(hashlib.sha1(seed).hexdigest()[:8], 16) % len(tracks)
    return tracks[idx]


def _save_track_to_channel_bgm_pool(
    src_wav: Path,
    bucket_dir: Path,
    *,
    max_pool_tracks: int = 3,
    meta: Optional[Dict[str, Any]] = None,
) -> Optional[Path]:
    """Saves a newly generated Lyria master loop into the channel's reusable pool (up to `max_pool_tracks`)."""
    if not src_wav.exists() or src_wav.stat().st_size <= 16384:
        return None
    bdir = Path(bucket_dir)
    bdir.mkdir(parents=True, exist_ok=True)
    existing = list_channel_bgm_pool_tracks(bdir)
    if len(existing) >= max(1, int(max_pool_tracks)):
        return None
    next_idx = 1
    while (bdir / f"track_{next_idx:02d}.wav").exists() and next_idx <= max(1, int(max_pool_tracks)) + 10:
        next_idx += 1
    dest = bdir / f"track_{next_idx:02d}.wav"
    tmp_dest = bdir / f".track_{next_idx:02d}.tmp.wav"
    try:
        shutil.copy2(src_wav, tmp_dest)
        tmp_dest.replace(dest)
        if meta is not None:
            meta_out = dict(meta)
            meta_out.setdefault("created_ts", int(time.time()))
            meta_out["track_file"] = dest.name
            dest.with_suffix(".meta.json").write_text(
                json.dumps(meta_out, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        return dest
    except Exception as exc:
        logger.info("Could not save Lyria track into channel BGM pool (%s)", exc)
        tmp_dest.unlink(missing_ok=True)
        return None


def generate_niche_bgm_stem(
    output_wav_path: Path,
    *,
    topic: str = "",
    niche: str,
    bgm_style_reference: str,
    duration_sec: float,
    bgm_preset: str = DEFAULT_BGM_PRESET,
    custom_bgm_path: Optional[Path] = None,
    scene_timeline: Optional[List[Dict[str, Any]]] = None,
    config: Optional[OmniStudioConfig] = None,
    use_lyria_api: bool = True,
    channel_id: str = "",
    reuse_channel_bgm_pool: bool = True,
    channel_bgm_pool_root: Optional[Path] = None,
    max_pool_tracks: int = 3,
) -> Path:
    """
    Composes or adapts Hollywood-mastered instrumental background score tailored to the script:
    - Priority 0: User's own uploaded `.mp3`/`.wav` BGM track (Hollywood Bass/Treble EQ + normalized!)
    - Priority 0.5: Per-Channel Reusable Lyria BGM Pool (`storage/channel_bgm/<channel>/<preset>/`)
      — $0 API cost, ~0.4s render, deterministic rotation across approved channel tracks!
    - Priority 1 (Vertex AI ADC): Google Vertex AI `lyria-002` (2 crossfaded stems + cached into channel pool + Hollywood EQ!)
    - Priority 2 (AI Studio Key): `lyria-3.5` (cached into channel pool + Hollywood EQ!)
    - Priority 3 ($0 Hollywood Procedural Film Score): Multi-layer NumPy cinema score synced to
      `scene_timeline` (sub-bass, brass swells, spiccato ostinato, taiko drums, crisp treble ticks,
      and scene-cut risers/impacts) + Hollywood Bass/Treble EQ mastering!
    """
    cfg = config or OmniStudioConfig()
    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    engine_meta_path = output_wav_path.with_suffix(".engine.txt")

    preset_prompt = get_bgm_preset_prompt(bgm_preset)
    custom_path_obj = Path(custom_bgm_path) if custom_bgm_path else None
    using_custom = bool(custom_path_obj and custom_path_obj.exists())

    pool_bucket_dir: Optional[Path] = None
    if use_lyria_api and not using_custom and ((channel_id or "").strip() or channel_bgm_pool_root is not None):
        pool_root = Path(channel_bgm_pool_root) if channel_bgm_pool_root is not None else (cfg.projects_dir.parent / "channel_bgm")
        pool_bucket_dir = resolve_channel_bgm_pool_dir(
            pool_root,
            channel_id=(channel_id or "").strip(),
            bgm_preset=bgm_preset,
            niche=niche,
        )

    tl_tag = f"|tl:{len(scene_timeline or [])}"
    pool_tag = f"|pool:{pool_bucket_dir.parent.name}/{pool_bucket_dir.name}:r{int(bool(reuse_channel_bgm_pool))}" if pool_bucket_dir else ""
    sig_seed = (
        f"v7_bright_us_bgm|custom:{custom_path_obj.resolve()}:{custom_path_obj.stat().st_mtime}"
        if using_custom and custom_path_obj is not None
        else f"v7_bright_us_bgm|lyria:{use_lyria_api}|preset:{bgm_preset}|niche:{niche}|topic:{topic}|ref:{bgm_style_reference}{tl_tag}{pool_tag}"
    )
    sig_hash = hashlib.sha1(sig_seed.encode("utf-8", errors="ignore")).hexdigest()[:10]

    if output_wav_path.exists() and output_wav_path.stat().st_size > 4096 and engine_meta_path.exists():
        meta_txt = engine_meta_path.read_text(encoding="utf-8", errors="ignore")
        if f"[sig:{sig_hash}]" in meta_txt and get_wav_duration_sec(output_wav_path) >= duration_sec - 1.0:
            return output_wav_path

    # 0. Priority 0: User-Uploaded Custom BGM Track (.mp3 / .wav / .m4a)
    if using_custom and custom_path_obj is not None:
        try:
            raw_long = output_wav_path.with_suffix(".custom_long.wav")
            subprocess.run(
                [
                    ffmpeg_exe, "-y",
                    "-stream_loop", "-1", "-i", str(custom_path_obj),
                    "-t", f"{duration_sec + 6.0:.2f}",
                    "-af", "afade=t=in:st=0:d=1.2",
                    "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                    str(raw_long),
                ],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            _apply_hollywood_eq_master(raw_long, output_wav_path, mode="bgm", target_i=-14.5)
            raw_long.unlink(missing_ok=True)
            if output_wav_path.exists() and output_wav_path.stat().st_size > 4096:
                engine_meta_path.write_text(f"custom_bgm({custom_path_obj.name}) [sig:{sig_hash}]", encoding="utf-8")
                return output_wav_path
        except Exception as exc:
            logger.info("Custom uploaded BGM conversion failed (%s); falling back to AI composer.", exc)

    # 0.5. Priority 0.5: Per-Channel Reusable Lyria BGM Pool ($0 API cost, signature channel sound!)
    if reuse_channel_bgm_pool and pool_bucket_dir is not None:
        pool_tracks = list_channel_bgm_pool_tracks(pool_bucket_dir)
        if pool_tracks:
            chosen_track = _select_channel_bgm_pool_track(pool_tracks, topic=topic)
            raw_pool_long = output_wav_path.with_suffix(".pool_long.wav")
            try:
                subprocess.run(
                    [
                        ffmpeg_exe, "-y",
                        "-stream_loop", "-1", "-i", str(chosen_track),
                        "-t", f"{duration_sec + 6.0:.2f}",
                        "-af", "afade=t=in:st=0:d=0.9",
                        "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                        str(raw_pool_long),
                    ],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                _apply_hollywood_eq_master(raw_pool_long, output_wav_path, mode="bgm", target_i=-12.5)
                raw_pool_long.unlink(missing_ok=True)
                if output_wav_path.exists() and output_wav_path.stat().st_size > 4096:
                    engine_meta_path.write_text(
                        f"cached_channel_lyria_pool({chosen_track.name}) [sig:{sig_hash}] | pool={pool_bucket_dir.parent.name}/{pool_bucket_dir.name}",
                        encoding="utf-8",
                    )
                    logger.info(
                        "Reused cached channel Lyria BGM track %s/%s/%s ($0 API cost)",
                        pool_bucket_dir.parent.name,
                        pool_bucket_dir.name,
                        chosen_track.name,
                    )
                    return output_wav_path
            except Exception as exc:
                raw_pool_long.unlink(missing_ok=True)
                logger.info("Cached channel Lyria pool reuse failed (%s); regenerating via Lyria.", exc)

    # Use explicit selected preset prompt if chosen; otherwise smart AI composition matched to topic + niche
    if preset_prompt and preset_prompt != "__CUSTOM_UPLOAD__":
        music_prompt = preset_prompt
    else:
        music_prompt = _compose_topic_lyria_prompt(topic, niche, bgm_style_reference, cfg)

    negative_music = (
        "vocals, singing, lyrics, spoken voice, speech, narration, cartoon sound effects, "
        "beeps, chime ting, harsh distortion, discordant noise"
    )
    v_creds, v_proj = get_vertex_adc_credentials()

    # 1. Priority 1: Vertex AI `lyria-002` (Live studio-quality 48kHz orchestral/war/devotional/horror score!)
    # Uses `requests.post` (proper certifi CA bundle on macOS) + proper-noun recitation sanitizer + 1 clean retry!
    if use_lyria_api and v_creds is not None and v_proj:
        clean_lyria_prompt, safe_generic_prompt = _sanitize_lyria_prompt(music_prompt, niche=niche, bgm_preset=bgm_preset)
        try:
            v_creds.refresh(GoogleAuthRequest())
            url = (
                f"https://us-central1-aiplatform.googleapis.com/v1/projects/{v_proj}"
                f"/locations/us-central1/publishers/google/models/{VERTEX_LYRIA_MODEL}:predict"
            )
            preds: List[Dict[str, Any]] = []
            used_prompt = clean_lyria_prompt
            for p_try in (clean_lyria_prompt, safe_generic_prompt):
                resp = requests.post(
                    url,
                    json={
                        "instances": [{"prompt": p_try, "negative_prompt": negative_music}],
                        "parameters": {"sample_count": 2},
                    },
                    headers={
                        "Authorization": f"Bearer {v_creds.token}",
                        "Content-Type": "application/json",
                    },
                    timeout=90,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    preds = data.get("predictions", []) or []
                    used_prompt = p_try
                    if preds:
                        break
                else:
                    logger.info("Vertex Lyria-002 attempt (%d) returned %d: %s", 1 if p_try == clean_lyria_prompt else 2, resp.status_code, resp.text[:220])

            stem_files: List[Path] = []
            for idx, pred in enumerate(preds):
                b64 = pred.get("bytesBase64Encoded") or pred.get("audioContent") or ""
                if b64:
                    raw_bytes = base64.b64decode(b64)
                    if len(raw_bytes) > 8192:
                        sp = output_wav_path.with_suffix(f".lyria_{idx}.wav")
                        sp.write_bytes(raw_bytes)
                        stem_files.append(sp)

            if stem_files:
                stitched_loop = output_wav_path.with_suffix(".lyria_stitched.wav")
                if len(stem_files) >= 2:
                    # Seamlessly crossfade 2 musical variations (3s musical crossfade) for rich evolving 60s+ score!
                    subprocess.run(
                        [
                            ffmpeg_exe, "-y",
                            "-i", str(stem_files[0]),
                            "-i", str(stem_files[1]),
                            "-filter_complex", "[0:a][1:a]acrossfade=d=3.0:c1=tri:c2=tri[a]",
                            "-map", "[a]",
                            "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                            str(stitched_loop),
                        ],
                        check=True,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                    )
                else:
                    _convert_any_audio_to_wav24k(stem_files[0], stitched_loop)

                # Cache this clean 2-stem Lyria master loop into the per-channel BGM pool for $0 reuse on future episodes!
                saved_pool_p = None
                if pool_bucket_dir is not None:
                    saved_pool_p = _save_track_to_channel_bgm_pool(
                        stitched_loop,
                        pool_bucket_dir,
                        max_pool_tracks=max_pool_tracks,
                        meta={
                            "channel_id": (channel_id or "").strip(),
                            "bgm_preset": bgm_preset,
                            "niche": niche,
                            "engine": f"vertex_lyria({VERTEX_LYRIA_MODEL})",
                            "prompt": used_prompt[:240],
                            "seed_topic": topic[:140],
                        },
                    )

                # Seamlessly loop to full video duration + normalize to -13.0 dBFS so orchestral scores hit with weight!
                raw_long = output_wav_path.with_suffix(".lyria_long.wav")
                subprocess.run(
                    [
                        ffmpeg_exe, "-y",
                        "-stream_loop", "-1", "-i", str(stitched_loop),
                        "-t", f"{duration_sec + 6.0:.2f}",
                        "-af", "afade=t=in:st=0:d=0.9",
                        "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                        str(raw_long),
                    ],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                _apply_hollywood_eq_master(raw_long, output_wav_path, mode="bgm", target_i=-12.5)
                for p in stem_files + [stitched_loop, raw_long]:
                    p.unlink(missing_ok=True)
                if output_wav_path.exists() and output_wav_path.stat().st_size > 4096:
                    pool_note = f" | cached:{saved_pool_p.name}" if saved_pool_p else ""
                    engine_meta_path.write_text(
                        f"vertex_lyria({VERTEX_LYRIA_MODEL}) [sig:{sig_hash}]{pool_note} | {used_prompt[:140]}",
                        encoding="utf-8",
                    )
                    return output_wav_path
        except Exception as exc:
            logger.info("Vertex Lyria-002 BGM composition fell back (%s)", exc)

    # 2. Priority 2: AI Studio `lyria-3.5` (when using GEMINI_API_KEY without Vertex ADC)
    if use_lyria_api and cfg.has_valid_gemini_key and v_creds is None:
        try:
            client = get_genai_client(cfg.gemini_api_key)
            interaction = call_interaction_with_fallback(
                client,
                models=[resolve_current_model(MUSIC_LYRIA_MODEL, "lyria-3.5")],
                max_retries=2,
                input=music_prompt,
                response_format={"type": "audio"},
            )
            out_aud = getattr(interaction, "output_audio", None)
            if out_aud and getattr(out_aud, "data", None):
                raw_bytes = (
                    base64.b64decode(out_aud.data)
                    if isinstance(out_aud.data, str)
                    else bytes(out_aud.data)
                )
                tmp_stem = output_wav_path.with_suffix(".lyria.raw")
                tmp_stem.write_bytes(raw_bytes)
                saved_pool_35 = None
                if pool_bucket_dir is not None:
                    wav_pool_tmp = output_wav_path.with_suffix(".lyria35_pool.wav")
                    try:
                        _convert_any_audio_to_wav24k(tmp_stem, wav_pool_tmp)
                        saved_pool_35 = _save_track_to_channel_bgm_pool(
                            wav_pool_tmp,
                            pool_bucket_dir,
                            max_pool_tracks=max_pool_tracks,
                            meta={
                                "channel_id": (channel_id or "").strip(),
                                "bgm_preset": bgm_preset,
                                "niche": niche,
                                "engine": "ai_studio_lyria(lyria-3.5)",
                                "prompt": music_prompt[:240],
                                "seed_topic": topic[:140],
                            },
                        )
                    except Exception:
                        pass
                    finally:
                        wav_pool_tmp.unlink(missing_ok=True)
                raw_long = output_wav_path.with_suffix(".lyria35_long.wav")
                subprocess.run(
                    [
                        ffmpeg_exe, "-y",
                        "-stream_loop", "-1", "-i", str(tmp_stem),
                        "-t", f"{duration_sec + 6.0:.2f}",
                        "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                        str(raw_long),
                    ],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                _apply_hollywood_eq_master(raw_long, output_wav_path, mode="bgm", target_i=-14.5)
                tmp_stem.unlink(missing_ok=True)
                raw_long.unlink(missing_ok=True)
                if output_wav_path.exists() and output_wav_path.stat().st_size > 4096:
                    pool_note = f" | cached:{saved_pool_35.name}" if saved_pool_35 else ""
                    engine_meta_path.write_text(f"ai_studio_lyria(lyria-3.5) [sig:{sig_hash}]{pool_note}", encoding="utf-8")
                    return output_wav_path
        except Exception as exc:
            logger.info("Lyria 3.5 BGM stem fell back to warm harmonic orchestral bed: %s", exc)

    # 3. Priority 3: Hollywood Multi-Layer Script-Synced Cinema Score ($0, rich bass + treble EQ!)
    raw_hollywood = output_wav_path.with_suffix(".hollywood_raw.wav")
    _synthesize_hollywood_script_synced_score(
        raw_hollywood,
        duration_sec=duration_sec,
        topic=topic,
        niche=niche,
        bgm_preset=bgm_preset,
        bgm_style_reference=bgm_style_reference,
        scene_timeline=scene_timeline,
    )
    _apply_hollywood_eq_master(raw_hollywood, output_wav_path, mode="bgm", target_i=-14.5)
    raw_hollywood.unlink(missing_ok=True)
    engine_meta_path.write_text(f"hollywood_script_synced_score [sig:{sig_hash}]", encoding="utf-8")
    return output_wav_path


def mix_scene_master_audio(
    voice_wav_path: Path,
    bgm_wav_path: Path,
    output_master_wav: Path,
    *,
    bgm_offset_sec: float,
    target_duration_sec: float,
    exact_samples: Optional[int] = None,
    duck_db: float = -10.0,
    foley_wav_path: Optional[Path] = None,
    foley_db: float = -11.0,
    add_cut_sfx: bool = False,  # Kept for signature compatibility; cartoon cut-ting is permanently removed!
) -> Path:
    """
    Broadcast-grade 3-stem frame-locked cinematic mixer (ZERO cartoon cut-ting, ZERO overlap!):
    1. Voiceover Narration: Safe zero-DC-offset RMS-normalized (-14 dBFS) with crisp 18ms fades.
    2. Topic-Matched BGM Score: Continuous sample-aligned playback with buttery-smooth
       RMS sidechain envelope ducking (`duck_db` during speech, swelling +5dB in pauses).
    3. Frame-Synced Foley SFX (vocal-notched Omni/Veo Foley or realistic cinema Foley):
       Politely tucked at `foley_db` (-13.5 dB) under spoken words and blooming to -8.0 dB
       during natural action pauses so SFX NEVER overlaps or obscures narration!
    """
    del add_cut_sfx  # Permanently disabled cartoon transition sine-sweep
    sr = 24000
    n_total = int(exact_samples) if (exact_samples and exact_samples > 0) else max(1, int(round(target_duration_sec * sr)))

    # Master narrator voiceover with broadcast chest warmth & presence clarity (-13.5 dBFS)
    norm_voice = output_master_wav.with_suffix(".vnorm.wav")
    if voice_wav_path.exists():
        _apply_hollywood_eq_master(voice_wav_path, norm_voice, mode="voice", target_i=-13.5)
    voice_src = norm_voice if norm_voice.exists() and norm_voice.stat().st_size > 1024 else voice_wav_path

    def _read_slice(path: Optional[Path], start_sample: int, count: int, loop: bool = True) -> List[int]:
        if path is None or not path.exists():
            return [0] * count
        try:
            with wave.open(str(path), "rb") as wf:
                total_frames = wf.getnframes()
                if total_frames <= 0:
                    return [0] * count
                pos = (start_sample % total_frames) if loop else min(start_sample, total_frames)
                wf.setpos(pos)
                raw = wf.readframes(min(count, total_frames - pos))
                samples = list(struct.unpack(f"<{len(raw) // 2}h", raw[: (len(raw) // 2) * 2]))
                while loop and len(samples) < count:
                    wf.rewind()
                    rem = count - len(samples)
                    raw2 = wf.readframes(min(rem, total_frames))
                    if not raw2:
                        break
                    samples.extend(struct.unpack(f"<{len(raw2) // 2}h", raw2[: (len(raw2) // 2) * 2]))
                if len(samples) < count:
                    samples.extend([0] * (count - len(samples)))
                return samples[:count]
        except Exception:
            return [0] * count

    v_samples = _read_slice(voice_src, 0, n_total, loop=False)
    b_samples = _read_slice(bgm_wav_path, int(bgm_offset_sec * sr), n_total, loop=True)
    f_samples = _read_slice(foley_wav_path, 0, n_total, loop=False) if foley_wav_path else None
    norm_voice.unlink(missing_ok=True)

    # True Relative RMS-Matching (fixes quiet Lyria/custom BGM or ambient Foley stems!):
    # Measures active speech RMS and matches BGM & Foley base loudness to active voice BEFORE applying
    # `duck_db` / `foley_db`, so -7 dB (War/Action) is ALWAYS a true -7 dB below narration (never -29 dB!).
    v_arr = np.asarray(v_samples, dtype=np.float64)
    active_v = v_arr[np.abs(v_arr) > 700.0]
    active_voice_rms = float(np.sqrt(np.mean(active_v * active_v))) if active_v.size > 200 else 5200.0
    active_voice_rms = max(2500.0, min(14000.0, active_voice_rms))

    b_arr = np.asarray(b_samples, dtype=np.float64)
    bgm_rms = float(np.sqrt(np.mean(b_arr * b_arr))) if b_arr.size else 0.0
    bgm_norm_gain = min(2.2, max(0.25, active_voice_rms / bgm_rms)) if bgm_rms > 60.0 else 1.0

    # Match Foley/reaction loudness cleanly: allow gentle lift up to 1.8x when an explicit warm native
    # reaction duck target (`foley_db >= -14.0`, e.g. -10 dB character giggles/ambience) is requested,
    # while keeping synthetic low-level Foley capped at <=1.0x so quiet hiss is never amplified!
    foley_norm_gain = 1.0
    if f_samples is not None:
        f_arr = np.asarray(f_samples, dtype=np.float64)
        active_f = f_arr[np.abs(f_arr) > 120.0]
        foley_rms = float(np.sqrt(np.mean(active_f * active_f))) if active_f.size > 200 else (
            float(np.sqrt(np.mean(f_arr * f_arr))) if f_arr.size else 0.0
        )
        if foley_rms > 40.0:
            max_f_boost = 1.85 if float(foley_db) >= -14.0 else 1.0
            foley_norm_gain = min(max_f_boost, max(0.15, active_voice_rms / foley_rms))

    # Smooth broadcast sidechain ducking gains (applied AFTER relative RMS matching!)
    clamped_duck = max(-26.0, min(-8.0, float(duck_db)))
    bgm_speech_gain = math.pow(10.0, clamped_duck / 20.0) * bgm_norm_gain
    bgm_pause_gain = math.pow(10.0, min(-5.0, clamped_duck + 5.0) / 20.0) * bgm_norm_gain

    clamped_foley = max(-32.0, min(-6.0, float(foley_db)))
    foley_speech_gain = math.pow(10.0, clamped_foley / 20.0) * foley_norm_gain
    foley_pause_gain = math.pow(10.0, min(-4.0, clamped_foley + 4.0) / 20.0) * foley_norm_gain

    # Smooth RMS-like speech activity envelope follower (attack ~55ms, release ~320ms — zero pumping!)
    attack_coeff = 1.0 - math.exp(-1.0 / (0.055 * sr))
    release_coeff = 1.0 - math.exp(-1.0 / (0.320 * sr))
    env = 0.0
    speech_thresh = 850.0  # Normalized voice level threshold
    fade_edge = min(n_total // 8, int(0.015 * sr))  # 15ms micro-declick on voice/foley edges only

    out_buf = bytearray(n_total * 2)
    for i in range(n_total):
        v = float(v_samples[i])
        av = abs(v)
        target_active = 1.0 if av > speech_thresh else 0.0
        coeff = attack_coeff if target_active > env else release_coeff
        env += coeff * (target_active - env)

        edge_mult = 1.0
        if i < fade_edge:
            edge_mult = i / float(max(1, fade_edge))
        elif i > n_total - fade_edge:
            edge_mult = (n_total - i) / float(max(1, fade_edge))

        bgm_gain = bgm_pause_gain * (1.0 - env) + bgm_speech_gain * env
        b = b_samples[i] * bgm_gain

        f_val = 0.0
        if f_samples is not None:
            f_gain = foley_pause_gain * (1.0 - env) + foley_speech_gain * env
            f_val = f_samples[i] * f_gain * edge_mult

        # Gentle analog-style soft limiter (`tanh`) prevents harsh digital clipping on loud SFX impacts
        raw_sum = (v * edge_mult) + b + f_val
        if abs(raw_sum) > 28000.0:
            raw_sum = 32000.0 * math.tanh(raw_sum / 32000.0)
        mixed = int(max(-32767, min(32767, raw_sum)))
        struct.pack_into("<h", out_buf, i * 2, mixed)

    output_master_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_master_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(out_buf)
    return output_master_wav


def concat_wav_segments(wav_paths: List[Path], output_wav: Path) -> Path:
    """
    Concatenates scene master WAVs directly at the raw PCM level into ONE seamless continuous WAV
    via low-RAM streaming chunks (eliminating AAC concat discontinuities & giant RAM buffers!).
    """
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    sr = 24000
    chunk_frames = 32768
    with wave.open(str(output_wav), "wb") as out_wf:
        out_wf.setnchannels(1)
        out_wf.setsampwidth(2)
        out_wf.setframerate(sr)
        for p in wav_paths:
            if not p.exists():
                continue
            with wave.open(str(p), "rb") as wf:
                while True:
                    buf = wf.readframes(chunk_frames)
                    if not buf:
                        break
                    out_wf.writeframes(buf)
    return output_wav


_BATTLE_MOOD_KEYWORDS = (
    "asura", "demon", "battle", "fight", "combat", "war", "attack", "storm", "whirlwind",
    "fire", "kaliya", "putana", "bakasura", "aghasura", "trinavarta", "shakatasura",
    "dhenukasura", "pralambasura", "aristasura", "keshi", "vatsasura", "roar", "thunder",
    "युद्ध", "असुर", "राक्षस", "प्रलय", "क्रोध", "तूफान", "आक्रमण", "वध", "अग्नि", "कालिया", "महाबली",
)


def detect_scene_is_battle_mood(scene_text: str) -> bool:
    """Returns True when a scene cue describes an Asura fight, storm, or intense battle beat."""
    low = (scene_text or "").lower()
    return any(tok in low for tok in _BATTLE_MOOD_KEYWORDS)


def build_mood_adaptive_bgm_stem(
    output_wav_path: Path,
    *,
    devotional_wav: Path,
    battle_wav: Path,
    scene_timeline: List[Dict[str, Any]],
    total_duration_sec: float,
    crossfade_sec: float = 1.6,
) -> Path:
    """
    Smoothly crossfades between cached Vrindavan Devotional Bansuri (`devotional_wav`) and
    cached Epic War Drums/Shankh (`battle_wav`) across contiguous scene mood segments so
    playful Gokul scenes play warm flute while Asura battles shift cleanly into epic war score!
    """
    output_wav_path = Path(output_wav_path)
    output_wav_path.parent.mkdir(parents=True, exist_ok=True)
    if not Path(devotional_wav).exists() and not Path(battle_wav).exists():
        raise FileNotFoundError("Neither devotional nor battle BGM stem exists.")
    if not Path(battle_wav).exists():
        return Path(devotional_wav)
    if not Path(devotional_wav).exists():
        return Path(battle_wav)

    sr = 24000
    n_total = max(sr, int(round(float(total_duration_sec) * sr)))
    fade_n = max(1, int(round(float(crossfade_sec) * sr)))

    def _load_looped_pcm(p: Path) -> array.array:
        import array as _arr
        raw_p = p
        if p.suffix.lower() != ".wav":
            tmp_w = output_wav_path.with_suffix(".tmp_loop.wav")
            _convert_any_audio_to_wav24k(p, tmp_w)
            raw_p = tmp_w
        samples = _arr.array("h")
        with wave.open(str(raw_p), "rb") as wf:
            ch = wf.getnchannels()
            data = _arr.array("h", wf.readframes(wf.getnframes()))
            if ch > 1:
                data = _arr.array("h", (data[i] for i in range(0, len(data), ch)))
        if not data:
            return _arr.array("h", [0] * n_total)
        while len(samples) < n_total:
            need = n_total - len(samples)
            samples.extend(data[:need])
        return samples

    import array
    dev_s = _load_looped_pcm(Path(devotional_wav))
    bat_s = _load_looped_pcm(Path(battle_wav))

    # Build target battle weight envelope [0.0 = devotional, 1.0 = battle]
    target = [0.0] * n_total
    for seg in (scene_timeline or []):
        st = max(0.0, float(seg.get("start_sec") or 0.0))
        dur = max(0.0, float(seg.get("duration_sec") or seg.get("actual_audio_duration_sec") or 0.0))
        txt = f"{seg.get('voiceover_text', '')} {seg.get('sfx_cue', '')} {seg.get('visual_prompt_veo_omni', '')} {seg.get('chapter_label', '')}"
        w_val = 1.0 if detect_scene_is_battle_mood(txt) else 0.0
        i0 = max(0, min(n_total, int(round(st * sr))))
        i1 = max(i0, min(n_total, int(round((st + dur) * sr))))
        for i in range(i0, i1):
            target[i] = w_val

    # Smooth exponential crossfade across mood changes
    alpha = 1.0 - math.exp(-3.0 / float(fade_n))
    cur_w = target[0]
    out_arr = array.array("h", [0] * n_total)
    for i in range(n_total):
        cur_w += alpha * (target[i] - cur_w)
        val = dev_s[i] * (1.0 - cur_w) + bat_s[i] * cur_w
        out_arr[i] = int(max(-32767, min(32767, round(val))))

    with wave.open(str(output_wav_path), "wb") as wf_o:
        wf_o.setnchannels(1)
        wf_o.setsampwidth(2)
        wf_o.setframerate(sr)
        wf_o.writeframes(out_arr.tobytes())
    return output_wav_path

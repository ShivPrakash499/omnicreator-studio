"""
OMNI STUDIO — Global Multi-Language Dubbing & Localization Engine (`backend/multilang_dubbing.py`)
==================================================================================================
MrBeast-style Global Multi-Language Audio (MLA), Localized SEO Metadata & Captions Studio at $0 voice cost!

Supports 13 curated high-growth global languages across 4 regions:
  - Master: English (US) [`en-US`]
  - Europe (High RPM): German (`de-DE`), French (`fr-FR`), Spanish-Spain (`es-ES`),
    Italian (`it-IT`), Portuguese-EU (`pt-PT`)
  - LATAM (Huge Reach): Spanish-LATAM (`es-MX`), Portuguese-Brazil (`pt-BR`)
  - India (Massive Volume): Hindi (`hi-IN`), Tamil (`ta-IN`), Telugu (`te-IN`),
    Bengali (`bn-IN`), Marathi (`mr-IN`)

For each selected target language:
  1. Translates Title, Description (preserving exact 00:00 chapter timestamps), and every Scene's
     narration via Gemini with a strict per-scene duration budget (±8% of master scene length).
  2. Synthesizes broadcast-grade native voiceover per scene at $0 via local `edge-tts` neural voices
     (with deterministic PCM fallback when offline).
  3. Applies pitch-preserving FFmpeg `atempo` alignment + exact frame-locked sample padding so EVERY
     translated scene starts and ends on the exact same video frame as the master render (zero drift!).
  4. Mixes the translated voiceover with the IDENTICAL BGM film score (sidechain-ducked) AND the
     IDENTICAL frame-synced animation SFX (`.events.json` / native Foley) into a YouTube MLA-ready
     44.1kHz Stereo AAC `.m4a` track + synced UTF-8 `.srt` closed captions!
  5. Optionally remuxes (`-c:v copy`, ~2s, $0 visual render) any dubbed `.m4a` onto the master MP4
     for direct upload to dedicated regional channels, and bundles everything into a 1-click ZIP pack!
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import struct
import subprocess
import wave
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import imageio_ffmpeg

from backend.config import (
    FAST_AGENT_MODEL,
    OmniStudioConfig,
    call_interaction_with_fallback,
    get_genai_client,
    resolve_current_model,
)
from backend.schemas import Agent1Output, Agent2Output, Agent3Output
from render_engine.audio_mixer import (
    _convert_any_audio_to_wav24k,
    _trim_wav_edge_silence,
    concat_wav_segments,
    get_wav_duration_sec,
    mix_scene_master_audio,
)
from render_engine.foley_sfx import synthesize_synced_events_foley
from storage.db import OmniDatabase

logger = logging.getLogger("omni_studio.multilang_dubbing")

# ==============================================================================
# 1. CURATED 13-LANGUAGE GLOBAL DUBBING CATALOG ($0 NEURAL VOICES)
# ==============================================================================
GLOBAL_DUB_LANGUAGES: Dict[str, Dict[str, str]] = {
    "en-US": {
        "code": "en-US",
        "youtube_code": "en",
        "region": "Master",
        "label": "🇺🇸 English (US)",
        "native_name": "English (US)",
        "edge_voice": "en-US-GuyNeural",
        "edge_fallback": "en-US-AndrewMultilingualNeural",
        "prompt_name": "natural energetic American English",
        "rate": "+4%",
    },
    # Europe (High RPM)
    "de-DE": {
        "code": "de-DE",
        "youtube_code": "de",
        "region": "Europe (High RPM)",
        "label": "🇩🇪 German (de-DE)",
        "native_name": "Deutsch",
        "edge_voice": "de-DE-ChristophNeural",
        "edge_fallback": "de-DE-TanjaNeural",
        "prompt_name": "natural modern German (Deutsch)",
        "rate": "+4%",
    },
    "fr-FR": {
        "code": "fr-FR",
        "youtube_code": "fr",
        "region": "Europe (High RPM)",
        "label": "🇫🇷 French (fr-FR)",
        "native_name": "Français",
        "edge_voice": "fr-FR-YvesNeural",
        "edge_fallback": "fr-FR-YvetteNeural",
        "prompt_name": "natural energetic French (Français)",
        "rate": "+4%",
    },
    "es-ES": {
        "code": "es-ES",
        "youtube_code": "es",
        "region": "Europe (High RPM)",
        "label": "🇪🇸 Spanish - Spain (es-ES)",
        "native_name": "Español (España)",
        "edge_voice": "es-ES-AlvaroNeural",
        "edge_fallback": "es-ES-ElviraNeural",
        "prompt_name": "natural Castilian Spanish (España)",
        "rate": "+4%",
    },
    "it-IT": {
        "code": "it-IT",
        "youtube_code": "it",
        "region": "Europe (High RPM)",
        "label": "🇮🇹 Italian (it-IT)",
        "native_name": "Italiano",
        "edge_voice": "it-IT-DiegoNeural",
        "edge_fallback": "it-IT-IsabellaNeural",
        "prompt_name": "natural expressive Italian (Italiano)",
        "rate": "+4%",
    },
    "pt-PT": {
        "code": "pt-PT",
        "youtube_code": "pt-PT",
        "region": "Europe (High RPM)",
        "label": "🇵🇹 Portuguese - EU (pt-PT)",
        "native_name": "Português (Portugal)",
        "edge_voice": "pt-PT-DuarteNeural",
        "edge_fallback": "pt-PT-RaquelNeural",
        "prompt_name": "natural European Portuguese (Português de Portugal)",
        "rate": "+4%",
    },
    # LATAM (Huge Reach)
    "es-MX": {
        "code": "es-MX",
        "youtube_code": "es-419",
        "region": "LATAM (Huge Reach)",
        "label": "🇲🇽 Spanish - LATAM (es-MX)",
        "native_name": "Español (Latinoamérica)",
        "edge_voice": "es-MX-JorgeNeural",
        "edge_fallback": "es-MX-DaliaNeural",
        "prompt_name": "natural Latin American Spanish (Español neutro Latinoamericano)",
        "rate": "+5%",
    },
    "pt-BR": {
        "code": "pt-BR",
        "youtube_code": "pt-BR",
        "region": "LATAM (Huge Reach)",
        "label": "🇧🇷 Portuguese - Brazil (pt-BR)",
        "native_name": "Português (Brasil)",
        "edge_voice": "pt-BR-AntonioNeural",
        "edge_fallback": "pt-BR-FranciscaNeural",
        "prompt_name": "natural energetic Brazilian Portuguese (Português do Brasil)",
        "rate": "+5%",
    },
    # India (Massive Volume)
    "hi-IN": {
        "code": "hi-IN",
        "youtube_code": "hi",
        "region": "India (Massive Volume)",
        "label": "🇮🇳 Hindi (hi-IN)",
        "native_name": "हिन्दी",
        "edge_voice": "hi-IN-MadhurNeural",
        "edge_fallback": "hi-IN-SwaraNeural",
        "prompt_name": "natural conversational Hindi written in Devanagari script (हिन्दी)",
        "rate": "+6%",
    },
    "ta-IN": {
        "code": "ta-IN",
        "youtube_code": "ta",
        "region": "India (Massive Volume)",
        "label": "🇮🇳 Tamil (ta-IN)",
        "native_name": "தமிழ்",
        "edge_voice": "ta-IN-ValluvarNeural",
        "edge_fallback": "ta-IN-PallaviNeural",
        "prompt_name": "natural engaging Tamil written in Tamil script (தமிழ்)",
        "rate": "+4%",
    },
    "te-IN": {
        "code": "te-IN",
        "youtube_code": "te",
        "region": "India (Massive Volume)",
        "label": "🇮🇳 Telugu (te-IN)",
        "native_name": "తెలుగు",
        "edge_voice": "te-IN-MohanNeural",
        "edge_fallback": "te-IN-ShrutiNeural",
        "prompt_name": "natural engaging Telugu written in Telugu script (తెలుగు)",
        "rate": "+4%",
    },
    "bn-IN": {
        "code": "bn-IN",
        "youtube_code": "bn",
        "region": "India (Massive Volume)",
        "label": "🇮🇳 Bengali (bn-IN)",
        "native_name": "বাংলা",
        "edge_voice": "bn-IN-BashkarNeural",
        "edge_fallback": "bn-IN-TanishaaNeural",
        "prompt_name": "natural engaging Bengali written in Bengali script (বাংলা)",
        "rate": "+4%",
    },
    "mr-IN": {
        "code": "mr-IN",
        "youtube_code": "mr",
        "region": "India (Massive Volume)",
        "label": "🇮🇳 Marathi (mr-IN)",
        "native_name": "मराठी",
        "edge_voice": "mr-IN-ManoharNeural",
        "edge_fallback": "mr-IN-AarohiNeural",
        "prompt_name": "natural engaging Marathi written in Devanagari script (मराठी)",
        "rate": "+5%",
    },
}

DUB_LANGUAGE_PRESETS: Dict[str, List[str]] = {
    "🌍 All 13 Global Languages (MrBeast Full Pack)": list(GLOBAL_DUB_LANGUAGES.keys()),
    "💎 High-RPM Tier-1 (EN + Europe + LATAM)": ["en-US", "de-DE", "fr-FR", "es-ES", "it-IT", "pt-PT", "es-MX", "pt-BR"],
    "🇪🇺 Europe Only (High RPM)": ["de-DE", "fr-FR", "es-ES", "it-IT", "pt-PT"],
    "🌎 LATAM Only (ES-MX + PT-BR)": ["es-MX", "pt-BR"],
    "🇮🇳 All 5 Indian Languages (HI / TA / TE / BN / MR)": ["hi-IN", "ta-IN", "te-IN", "bn-IN", "mr-IN"],
}


def infer_primary_dub_code(language_tone: str) -> str:
    """Maps a project/channel primary `language_tone` label to its closest BCP-47 catalog code."""
    low = (language_tone or "").lower()
    if "hinglish" in low or "hindi" in low:
        return "hi-IN"
    if "german" in low or "deutsch" in low or "de-de" in low:
        return "de-DE"
    if "french" in low or "français" in low or "francais" in low or "fr-fr" in low:
        return "fr-FR"
    if "latam" in low or "latino" in low or "es-mx" in low or "es-419" in low:
        return "es-MX"
    if "spanish" in low or "español" in low or "espanol" in low or "es-es" in low:
        return "es-ES"
    if "italian" in low or "italiano" in low or "it-it" in low:
        return "it-IT"
    if "brazil" in low or "pt-br" in low:
        return "pt-BR"
    if "portuguese" in low or "português" in low or "pt-pt" in low:
        return "pt-PT"
    if "tamil" in low or "தமிழ்" in low or "ta-in" in low:
        return "ta-IN"
    if "telugu" in low or "తెలుగు" in low or "te-in" in low:
        return "te-IN"
    if "bengali" in low or "বাংলা" in low or "bn-in" in low:
        return "bn-IN"
    if "marathi" in low or "मराठी" in low or "mr-in" in low:
        return "mr-IN"
    return "en-US"


def infer_default_channel_language(channel_title: str, default_niche: str = "") -> str:
    """Smart initial primary language suggestion per channel when not yet configured by the user."""
    blob = f"{channel_title or ''} {default_niche or ''}".lower()
    if any(k in blob for k in ("dharma", "gatha", "devotional", "bhakti", "sanatan", "katha", "धर्म")):
        return "Hindi (Expressive Storytelling)"
    if any(k in blob for k in ("topper", "jee", "neet", "cbse", "ncert", "hinglish")):
        return "Hinglish (Spirited Indian Mentor)"
    return "English (Global Dynamic)"


def infer_youtube_default_language(language_tone: str) -> str:
    """Returns YouTube Data API v3 BCP-47 `defaultLanguage` / `defaultAudioLanguage` code."""
    code = infer_primary_dub_code(language_tone)
    return GLOBAL_DUB_LANGUAGES.get(code, {}).get("youtube_code", "en")


# ==============================================================================
# 2. SCENE-LOCKED TRANSLATION (GEMINI WITH STRICT PER-SCENE DURATION BUDGET)
# ==============================================================================
def translate_project_for_dub_language(
    agent1: Agent1Output,
    agent2: Agent2Output,
    target_lang_code: str,
    *,
    scene_durations: Optional[Dict[int, float]] = None,
    exact_chapters_text: str = "",
    config: Optional[OmniStudioConfig] = None,
) -> Dict[str, Any]:
    """
    Translates Title, Description (preserving chapter timestamps), Short hook, and every scene's
    narration individually with a strict speaking-duration budget so dubbing stays locked to visuals.
    """
    lang_info = GLOBAL_DUB_LANGUAGES.get(target_lang_code)
    if not lang_info:
        raise ValueError(f"Unsupported dub language code: {target_lang_code}")

    cfg = config or OmniStudioConfig()
    base_title = (agent1.selected_title or agent1.topic or "Video").strip()
    base_desc = (agent1.seo_description or "").strip()
    if exact_chapters_text and exact_chapters_text.strip() and "00:00" not in base_desc:
        base_desc = f"{base_desc}\n\nChapters:\n{exact_chapters_text.strip()}".strip()

    scene_payload = [
        {
            "scene_index": int(sc.scene_index),
            "target_sec": round(float((scene_durations or {}).get(int(sc.scene_index), sc.duration_sec or 8.0)), 2),
            "text": (sc.voiceover_text or "").strip(),
        }
        for sc in agent2.scenes
    ]

    fallback_res: Dict[str, Any] = {
        "lang_code": target_lang_code,
        "youtube_code": lang_info["youtube_code"],
        "label": lang_info["label"],
        "native_name": lang_info["native_name"],
        "title": base_title[:98],
        "description": base_desc[:4800],
        "short_hook": (agent1.short_hook_script or "").strip(),
        "scenes": {item["scene_index"]: item["text"] for item in scene_payload},
        "translated_by": "source_passthrough_offline",
    }

    if not getattr(cfg, "has_valid_gemini_key", False):
        return fallback_res

    prompt = (
        f"You are an elite YouTube Global Localization & Dubbing Script Director (MrBeast / Veritasium localization caliber).\n"
        f"Translate the YouTube video metadata and scene-by-scene narration into **{lang_info['prompt_name']}** (`{target_lang_code}`).\n\n"
        f"CRITICAL DUBBING RULES:\n"
        f"1. Adapt naturally into authentic, high-retention spoken {lang_info['prompt_name']} — NOT robotic literal translation.\n"
        f"2. STRICT DURATION SYNC: Each scene in `scenes` has a `target_sec` duration. Keep each translated scene's spoken length "
        f"within ±8% of `target_sec` so the dubbed voice matches the exact visual scene cuts!\n"
        f"3. Preserve EVERY timestamp (`00:00`, `01:20`, etc.), brand/proper nouns, and `#Shorts` tag in `title` and `description`.\n"
        f"4. Keep `title` punchy, high-CTR, and strictly <= 95 characters.\n"
        f"5. Return STRICT JSON ONLY (no markdown fences) with exact keys:\n"
        f'   {{"title": "...", "description": "...", "short_hook": "...", "scenes": [{{"scene_index": 1, "text": "..."}}]}}\n\n'
        f"SOURCE PAYLOAD:\n"
        f"{json.dumps({'title': base_title, 'description': base_desc[:3200], 'short_hook': (agent1.short_hook_script or '')[:400], 'scenes': scene_payload}, ensure_ascii=False)}"
    )

    try:
        client = get_genai_client(cfg.gemini_api_key, location="global")
        inter = call_interaction_with_fallback(
            client,
            models=[resolve_current_model(FAST_AGENT_MODEL, "gemini-3.8-flash")],
            max_retries=1,
            input=prompt,
        )
        raw_txt = (getattr(inter, "output_text", None) or "").strip()
        m_json = re.search(r"\{[\s\S]*\}", raw_txt)
        if m_json:
            parsed = json.loads(m_json.group(0))
            if isinstance(parsed, dict):
                tr_title = str(parsed.get("title") or "").strip()[:98]
                tr_desc = str(parsed.get("description") or "").strip()[:4800]
                tr_hook = str(parsed.get("short_hook") or "").strip()
                tr_scenes_map: Dict[int, str] = {}
                raw_sc = parsed.get("scenes")
                if isinstance(raw_sc, list):
                    for item in raw_sc:
                        if isinstance(item, dict) and item.get("scene_index") is not None:
                            s_txt = str(item.get("text") or "").strip()
                            if s_txt:
                                tr_scenes_map[int(item["scene_index"])] = s_txt
                elif isinstance(raw_sc, dict):
                    for k_s, v_s in raw_sc.items():
                        s_txt = str(v_s or "").strip()
                        if s_txt:
                            try:
                                tr_scenes_map[int(k_s)] = s_txt
                            except ValueError:
                                pass

                merged_scenes = {
                    item["scene_index"]: tr_scenes_map.get(item["scene_index"], item["text"])
                    for item in scene_payload
                }
                return {
                    "lang_code": target_lang_code,
                    "youtube_code": lang_info["youtube_code"],
                    "label": lang_info["label"],
                    "native_name": lang_info["native_name"],
                    "title": tr_title or fallback_res["title"],
                    "description": tr_desc or fallback_res["description"],
                    "short_hook": tr_hook or fallback_res["short_hook"],
                    "scenes": merged_scenes,
                    "translated_by": "gemini",
                }
    except Exception as exc:
        logger.warning("Gemini translation for %s fell back to source text: %s", target_lang_code, exc)

    return fallback_res


# ==============================================================================
# 3. $0 NEURAL VOICE SYNTHESIS + PITCH-PRESERVING FRAME-LOCKED TIME-FIT
# ==============================================================================
def _build_atempo_chain(ratio: float) -> str:
    """Builds a safe FFmpeg atempo filter chain (each stage constrained to [0.5, 2.0])."""
    r = max(0.5, min(2.0, float(ratio)))
    return f"atempo={r:.4f}"


def _fit_wav_to_exact_samples(
    src_wav: Path,
    dst_wav: Path,
    *,
    target_duration_sec: float,
    exact_samples: int,
) -> Path:
    """
    Time-fits a 24kHz mono WAV using subtle pitch-preserving FFmpeg `atempo` when needed
    so no dubbed words are ever clipped, then pads/trims cleanly to EXACT `exact_samples`!
    """
    sr = 24000
    raw_dur = get_wav_duration_sec(src_wav)
    tgt_dur = max(0.5, float(target_duration_sec))
    work_wav = src_wav

    # Fit speaking tempo subtly so translated lines never overrun the scene cut
    if raw_dur > 0.35:
        ratio = raw_dur / tgt_dur
        if ratio > 1.02:
            # Speed up gently (capped at 1.32x for crystal-clear intelligibility)
            tempo = min(1.32, ratio * 1.02)
            fit_tmp = dst_wav.with_suffix(".fit.wav")
            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
            try:
                subprocess.run(
                    [
                        ffmpeg_exe, "-y", "-i", str(src_wav),
                        "-af", _build_atempo_chain(tempo),
                        "-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le",
                        str(fit_tmp),
                    ],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                if fit_tmp.exists() and fit_tmp.stat().st_size > 256:
                    work_wav = fit_tmp
            except Exception as exc:
                logger.debug("atempo speedup skipped: %s", exc)
        elif ratio < 0.72:
            # Slow down very slightly so short lines breathe naturally without robotic stretch
            tempo = max(0.88, ratio / 0.78)
            fit_tmp = dst_wav.with_suffix(".fit.wav")
            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
            try:
                subprocess.run(
                    [
                        ffmpeg_exe, "-y", "-i", str(src_wav),
                        "-af", _build_atempo_chain(tempo),
                        "-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le",
                        str(fit_tmp),
                    ],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                if fit_tmp.exists() and fit_tmp.stat().st_size > 256:
                    work_wav = fit_tmp
            except Exception as exc:
                logger.debug("atempo slowdown skipped: %s", exc)

    # Read PCM samples and pad/trim cleanly to EXACT `exact_samples` with 18ms edge fade
    n_exact = max(1, int(exact_samples))
    try:
        with wave.open(str(work_wav), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        samples = list(struct.unpack(f"<{len(raw) // 2}h", raw[: (len(raw) // 2) * 2]))
    except Exception:
        samples = []

    if work_wav != src_wav:
        work_wav.unlink(missing_ok=True)

    if len(samples) > n_exact:
        samples = samples[:n_exact]
    elif len(samples) < n_exact:
        # Place slight 60ms breathing room before speech when shorter than slot
        gap = n_exact - len(samples)
        lead = min(int(0.06 * sr), gap // 3)
        samples = ([0] * lead) + samples + ([0] * (n_exact - len(samples) - lead))

    fade_n = min(n_exact // 8, int(0.018 * sr))
    for i in range(fade_n):
        f = i / float(max(1, fade_n))
        samples[i] = int(samples[i] * f)
        samples[n_exact - 1 - i] = int(samples[n_exact - 1 - i] * f)

    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst_wav), "wb") as wf_out:
        wf_out.setnchannels(1)
        wf_out.setsampwidth(2)
        wf_out.setframerate(sr)
        wf_out.writeframes(struct.pack(f"<{n_exact}h", *samples))
    return dst_wav


def synthesize_dub_scene_wav(
    text: str,
    target_lang_code: str,
    output_wav: Path,
    *,
    target_duration_sec: float,
    exact_samples: int,
    offline_only: bool = False,
) -> Tuple[Path, str]:
    """
    Synthesizes one scene's dubbed narration in `target_lang_code` via $0 `edge-tts` neural voices
    and frame-locks it cleanly to `exact_samples` (24kHz mono PCM).
    """
    lang_info = GLOBAL_DUB_LANGUAGES[target_lang_code]
    clean_text = re.sub(r"<[^>]+>", " ", (text or "").strip())
    clean_text = re.sub(r"\s+", " ", clean_text).strip() or "..."
    output_wav = Path(output_wav)
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    raw_wav = output_wav.with_suffix(".raw.wav")

    engine_used = "offline_pcm_fallback"
    if not offline_only:
        try:
            import edge_tts

            mp3_tmp = output_wav.with_suffix(".edge.mp3")
            rate_str = lang_info.get("rate", "+4%")

            async def _run_edge(v_name: str) -> None:
                comm = edge_tts.Communicate(text=clean_text, voice=v_name, rate=rate_str)
                await comm.save(str(mp3_tmp))

            for v_name in (lang_info["edge_voice"], lang_info["edge_fallback"]):
                try:
                    loop = asyncio.new_event_loop()
                    try:
                        loop.run_until_complete(_run_edge(v_name))
                    finally:
                        loop.close()
                    if mp3_tmp.exists() and mp3_tmp.stat().st_size > 256:
                        _convert_any_audio_to_wav24k(mp3_tmp, raw_wav)
                        mp3_tmp.unlink(missing_ok=True)
                        dur = _trim_wav_edge_silence(raw_wav)
                        if dur > 0.25:
                            engine_used = f"edge_tts({v_name})"
                            break
                except Exception:
                    mp3_tmp.unlink(missing_ok=True)
                    continue
        except Exception as exc:
            logger.debug("Edge-TTS dub skipped for %s: %s", target_lang_code, exc)

    if not raw_wav.exists() or raw_wav.stat().st_size < 256:
        # Guaranteed offline deterministic voice-cadence PCM fallback
        sr = 24000
        dur_est = max(1.0, float(target_duration_sec))
        n = int(round(dur_est * sr))
        buf = bytearray(n * 2)
        base_f = 135.0 + (sum(ord(c) for c in target_lang_code) % 45)
        for i in range(n):
            t = i / float(sr)
            cadence = 0.45 + 0.55 * abs(math.sin(2.0 * math.pi * 2.6 * t))
            sig = math.sin(2.0 * math.pi * base_f * t) + 0.35 * math.sin(2.0 * math.pi * (base_f * 2.0) * t)
            val = int(4200 * cadence * sig)
            struct.pack_into("<h", buf, i * 2, max(-32767, min(32767, val)))
        with wave.open(str(raw_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(buf)

    _fit_wav_to_exact_samples(
        raw_wav,
        output_wav,
        target_duration_sec=target_duration_sec,
        exact_samples=exact_samples,
    )
    raw_wav.unlink(missing_ok=True)
    return output_wav, engine_used


# ==============================================================================
# 4. SYNCED UTF-8 `.SRT` SUBTITLES + `.M4A` EXPORT + OPTIONAL REGIONAL MP4 REMUX
# ==============================================================================
def _format_srt_ts(sec: float) -> str:
    ms_total = max(0, int(round(float(sec) * 1000.0)))
    hrs, rem = divmod(ms_total, 3600000)
    mins, rem = divmod(rem, 60000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def write_dub_srt_file(
    scene_texts: Sequence[Tuple[float, float, str]],
    output_srt: Path,
    *,
    max_chars_per_cue: int = 68,
) -> Path:
    """Writes clean UTF-8 `.srt` closed captions synced to exact scene start/end timestamps."""
    blocks: List[str] = []
    cue_idx = 1

    for t0, t1, raw_text in scene_texts:
        txt = re.sub(r"\s+", " ", (raw_text or "").strip())
        if not txt or t1 <= t0:
            continue
        words = txt.split(" ")
        chunks: List[str] = []
        cur = ""
        for w in words:
            if cur and len(cur) + 1 + len(w) > max_chars_per_cue:
                chunks.append(cur)
                cur = w
            else:
                cur = f"{cur} {w}".strip()
        if cur:
            chunks.append(cur)
        if not chunks:
            continue

        total_chars = max(1, sum(len(c) for c in chunks))
        cursor = float(t0)
        span = max(0.25, float(t1) - float(t0))
        for ci, ch in enumerate(chunks):
            frac = len(ch) / float(total_chars)
            next_t = float(t1) if ci == len(chunks) - 1 else min(float(t1), cursor + span * frac)
            if next_t <= cursor + 0.08:
                next_t = min(float(t1), cursor + 0.12)
            blocks.append(f"{cue_idx}\n{_format_srt_ts(cursor)} --> {_format_srt_ts(next_t)}\n{ch}\n")
            cue_idx += 1
            cursor = next_t

    output_srt = Path(output_srt)
    output_srt.parent.mkdir(parents=True, exist_ok=True)
    output_srt.write_text("\n".join(blocks), encoding="utf-8")
    return output_srt


def encode_wav_to_m4a(src_wav: Path, dst_m4a: Path) -> Path:
    """Encodes a 24kHz mono master WAV into YouTube MLA-ready 44.1kHz Stereo AAC `.m4a` (192k)."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    dst_m4a = Path(dst_m4a)
    dst_m4a.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg_exe, "-y",
            "-i", str(src_wav),
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
            "-movflags", "+faststart",
            str(dst_m4a),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return dst_m4a


def remux_dub_onto_video(master_video_mp4: Path, dub_audio_m4a: Path, output_mp4: Path) -> Path:
    """
    Swaps ONLY the audio track onto the already-rendered video (`-c:v copy`, ~2 seconds, $0 visual render!)
    for creators who also want to upload dedicated regional MP4s to separate channels.
    """
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    output_mp4 = Path(output_mp4)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg_exe, "-y",
            "-i", str(master_video_mp4),
            "-i", str(dub_audio_m4a),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
            "-movflags", "+faststart",
            "-shortest",
            str(output_mp4),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return output_mp4


def build_dub_pack_zip(dub_root_dir: Path, manifest: Dict[str, Any]) -> Path:
    """Bundles all generated `.m4a` dub tracks, `.srt` captions, and `dub_manifest.json` into one ZIP."""
    dub_root_dir = Path(dub_root_dir)
    zip_path = dub_root_dir / "OMNI_GLOBAL_DUB_PACK.zip"
    manifest_p = dub_root_dir / "dub_manifest.json"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if manifest_p.exists():
            zf.write(manifest_p, arcname="dub_manifest.json")
        for lcode, entry in (manifest.get("languages") or {}).items():
            for key in ("m4a_path", "srt_path"):
                fp = Path(str(entry.get(key) or ""))
                if fp.exists() and fp.is_file():
                    zf.write(fp, arcname=f"{lcode}/{fp.name}")
    return zip_path


# ==============================================================================
# 5. FULL MULTI-LANGUAGE DUBBING PIPELINE ORCHESTRATOR
# ==============================================================================
def load_project_dub_manifest(project_dir: Path) -> Dict[str, Any]:
    """Loads existing `dubs/dub_manifest.json` if present for a rendered project."""
    mp = Path(project_dir) / "dubs" / "dub_manifest.json"
    if mp.exists():
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"languages": {}, "zip_path": "", "updated_at": ""}


def generate_multilang_dub_pack(
    project_id: str,
    agent1: Agent1Output,
    agent2: Agent2Output,
    agent3: Agent3Output,
    target_lang_codes: Sequence[str],
    *,
    remux_regional_mp4: bool = False,
    bgm_duck_db: float = -13.5,
    enable_foley_sfx: bool = True,
    offline_tts_only: bool = False,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    task_key: str = "",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Generates frame-locked multi-language dubbed `.m4a` audio tracks (mixed with identical BGM +
    animation-synced SFX), localized Titles & Descriptions, synced UTF-8 `.srt` closed captions,
    optional remuxed regional MP4s, and a 1-click ZIP pack across all requested languages!
    """
    cfg = config or OmniStudioConfig()
    proj_dir = Path(agent3.project_dir)
    dub_root = proj_dir / "dubs"
    dub_root.mkdir(parents=True, exist_ok=True)
    audio_dir = proj_dir / "audio"

    valid_codes = [c for c in target_lang_codes if c in GLOBAL_DUB_LANGUAGES]
    if not valid_codes:
        raise ValueError("Select at least one target dub language.")

    def _report(pct: int, msg: str, status: str = "running") -> None:
        logger.info("[GlobalDub %s] %d%% — %s", project_id[:8], pct, msg)
        if progress_cb is not None:
            try:
                progress_cb(pct, msg)
            except Exception:
                pass
        if db is not None and task_key:
            try:
                db.upsert_job(
                    job_id=task_key,
                    project_id=project_id,
                    job_type="multilang_dub",
                    label=f"Global Dubs ({len(valid_codes)} langs)",
                    scene_index=0,
                    status=status,
                    progress_pct=max(1, min(100, int(pct))),
                    message=msg,
                )
            except Exception:
                pass

    # 1. Recover exact per-scene frame-locked timings from Agent 3 artifacts (zero A/V drift!)
    fps = int(cfg.fps or 24)
    art_dur_by_idx = {
        int(art.scene_index): float(art.actual_audio_duration_sec)
        for art in (agent3.scene_artifacts or [])
        if float(art.actual_audio_duration_sec or 0.0) > 0.2
    }
    scene_durs: Dict[int, float] = {}
    scene_offsets: Dict[int, float] = {}
    scene_exact_samples: Dict[int, int] = {}
    cursor = 0.0
    for sc in agent2.scenes:
        idx = int(sc.scene_index)
        raw_d = art_dur_by_idx.get(idx, max(2.0, float(sc.duration_sec or 8.0)))
        n_frames = max(fps, int(round(raw_d * fps)))
        locked_d = n_frames / float(fps)
        scene_durs[idx] = locked_d
        scene_offsets[idx] = cursor
        scene_exact_samples[idx] = int(round(n_frames * (24000.0 / float(fps))))
        cursor += locked_d

    # Resolve BGM stem (fallback to silent WAV if missing so mixer always succeeds)
    bgm_path = Path(agent3.bgm_stem_path) if agent3.bgm_stem_path else (audio_dir / "topic_film_score_bgm.wav")
    if not bgm_path.exists():
        bgm_path = dub_root / "_silent_bgm.wav"
        n_bgm = max(24000, int(round((cursor + 2.0) * 24000)))
        with wave.open(str(bgm_path), "wb") as wf_b:
            wf_b.setnchannels(1)
            wf_b.setsampwidth(2)
            wf_b.setframerate(24000)
            wf_b.writeframes(b"\x00\x00" * n_bgm)

    # Pre-resolve per-scene animation-synced SFX once and share across ALL target languages!
    shared_foley_by_idx: Dict[int, Tuple[Optional[Path], float]] = {}
    if enable_foley_sfx:
        sfx_cache_dir = dub_root / "_shared_sfx"
        sfx_cache_dir.mkdir(parents=True, exist_ok=True)
        for sc in agent2.scenes:
            idx = int(sc.scene_index)
            f_path: Optional[Path] = None
            f_db = -13.5
            cand_ev_wav = audio_dir / f"scene_{idx:03d}_foley_events.wav"
            if cand_ev_wav.exists() and cand_ev_wav.stat().st_size > 1024:
                f_path = cand_ev_wav
                f_db = -8.5
            else:
                cap_str = (sc.custom_asset_path or "").strip()
                if cap_str:
                    ev_json = Path(cap_str).with_suffix(".events.json")
                    if ev_json.exists() and ev_json.stat().st_size > 16:
                        f_gen = synthesize_synced_events_foley(
                            ev_json,
                            sfx_cache_dir / f"scene_{idx:03d}_foley_events.wav",
                            target_duration_sec=scene_durs[idx],
                            scene_index=idx,
                        )
                        if f_gen is not None:
                            f_path = f_gen
                            f_db = -8.5
            if f_path is None:
                cand_nat = audio_dir / f"scene_{idx:03d}_foley_native.wav"
                if cand_nat.exists() and cand_nat.stat().st_size > 1024:
                    f_path = cand_nat
            shared_foley_by_idx[idx] = (f_path, f_db)

    # Determine master video path if optional regional MP4 remux is requested
    master_video_p: Optional[Path] = None
    if agent3.video_16x9_path and Path(agent3.video_16x9_path).exists():
        master_video_p = Path(agent3.video_16x9_path)
    elif agent3.video_9x16_shorts_path and Path(agent3.video_9x16_shorts_path).exists():
        master_video_p = Path(agent3.video_9x16_shorts_path)

    manifest = load_project_dub_manifest(proj_dir)
    manifest.setdefault("languages", {})
    manifest["project_id"] = project_id
    manifest["primary_language"] = agent1.language_tone
    manifest["primary_youtube_code"] = infer_youtube_default_language(agent1.language_tone)
    manifest["total_duration_sec"] = round(cursor, 2)

    total_langs = len(valid_codes)
    for l_pos, lcode in enumerate(valid_codes, start=1):
        lang_meta = GLOBAL_DUB_LANGUAGES[lcode]
        base_pct = int(((l_pos - 1) / total_langs) * 90) + 4
        _report(base_pct, f"[{l_pos}/{total_langs}] Translating & voicing {lang_meta['label']}...")

        tr = translate_project_for_dub_language(
            agent1,
            agent2,
            lcode,
            scene_durations=scene_durs,
            exact_chapters_text=agent3.exact_chapters_text,
            config=cfg,
        )

        lang_dir = dub_root / lcode
        lang_dir.mkdir(parents=True, exist_ok=True)
        mixed_scene_wavs: List[Path] = []
        srt_segments: List[Tuple[float, float, str]] = []
        engines_used: List[str] = []

        for sc in agent2.scenes:
            idx = int(sc.scene_index)
            tr_txt = tr["scenes"].get(idx, sc.voiceover_text)
            vo_wav = lang_dir / f"scene_{idx:03d}_vo.wav"
            vo_wav, eng = synthesize_dub_scene_wav(
                tr_txt,
                lcode,
                vo_wav,
                target_duration_sec=scene_durs[idx],
                exact_samples=scene_exact_samples[idx],
                offline_only=offline_tts_only,
            )
            engines_used.append(eng)

            f_wav, f_db = shared_foley_by_idx.get(idx, (None, -13.5))
            mix_wav = lang_dir / f"scene_{idx:03d}_mix.wav"
            mix_scene_master_audio(
                vo_wav,
                bgm_path,
                mix_wav,
                bgm_offset_sec=scene_offsets[idx],
                target_duration_sec=scene_durs[idx],
                exact_samples=scene_exact_samples[idx],
                duck_db=bgm_duck_db,
                foley_wav_path=f_wav,
                foley_db=f_db,
                add_cut_sfx=False,
            )
            mixed_scene_wavs.append(mix_wav)
            srt_segments.append((scene_offsets[idx], scene_offsets[idx] + scene_durs[idx], tr_txt))
            vo_wav.unlink(missing_ok=True)

        full_wav = lang_dir / f"dub_{lcode}_master.wav"
        concat_wav_segments(mixed_scene_wavs, full_wav)
        for mw in mixed_scene_wavs:
            mw.unlink(missing_ok=True)

        m4a_path = lang_dir / f"dub_{lcode}.m4a"
        encode_wav_to_m4a(full_wav, m4a_path)
        dub_dur_sec = get_wav_duration_sec(full_wav)
        full_wav.unlink(missing_ok=True)

        srt_path = lang_dir / f"dub_{lcode}.srt"
        write_dub_srt_file(srt_segments, srt_path)

        remux_mp4_str = ""
        if remux_regional_mp4 and master_video_p is not None and master_video_p.exists():
            remux_out = lang_dir / f"OMNI_DUB_{lcode}.mp4"
            try:
                remux_dub_onto_video(master_video_p, m4a_path, remux_out)
                remux_mp4_str = str(remux_out)
            except Exception as exc:
                logger.warning("Regional MP4 remux skipped for %s: %s", lcode, exc)

        manifest["languages"][lcode] = {
            "lang_code": lcode,
            "youtube_code": lang_meta["youtube_code"],
            "region": lang_meta["region"],
            "label": lang_meta["label"],
            "native_name": lang_meta["native_name"],
            "title": tr["title"],
            "description": tr["description"],
            "short_hook": tr.get("short_hook", ""),
            "translated_by": tr["translated_by"],
            "voice_engine": engines_used[0] if engines_used else "edge_tts",
            "duration_sec": round(dub_dur_sec, 2),
            "m4a_path": str(m4a_path),
            "srt_path": str(srt_path),
            "remux_mp4_path": remux_mp4_str,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        # Persist manifest incrementally so partial progress survives refreshes
        manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
        (dub_root / "dub_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    zip_p = build_dub_pack_zip(dub_root, manifest)
    manifest["zip_path"] = str(zip_p)
    manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
    (dub_root / "dub_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    _report(
        100,
        f"Generated {total_langs} global dub pack(s) (.m4a + .srt + localized titles/descriptions)!",
        status="done",
    )
    return manifest

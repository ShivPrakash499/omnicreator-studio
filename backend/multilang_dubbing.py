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
import os
import re
import struct
import subprocess
import tempfile
import threading
import wave
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import imageio_ffmpeg
import numpy as np

from backend.config import (
    FAST_AGENT_MODEL,
    OmniStudioConfig,
    call_interaction_with_fallback,
    enforce_deity_honorifics,
    get_fast_models_chain,
    get_genai_client,
    get_niche_profile,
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
        "label": "🇮🇳 Hindi / Hinglish (hi-IN)",
        "native_name": "Hinglish (हिन्दी + English)",
        "edge_voice": "hi-IN-MadhurNeural",
        "edge_fallback": "hi-IN-SwaraNeural",
        "prompt_name": "natural conversational Hindi written in Devanagari script (हिन्दी)",
        "english_mix_prompt_name": "conversational Hinglish (modern spoken Hindi written in Devanagari script naturally mixed with everyday English keywords in English script)",
        "english_mix_example_hl": "ELECTRICITY Wire में नहीं!",
        "english_mix_example_line": "जब आप light switch on करते हैं, तो energy copper wire के अंदर नहीं, बल्कि electromagnetic field के through bulb तक reach करती है!",
        "rate": "+6%",
    },
    "ta-IN": {
        "code": "ta-IN",
        "youtube_code": "ta",
        "region": "India (Massive Volume)",
        "label": "🇮🇳 Tamil / Tanglish (ta-IN)",
        "native_name": "Tanglish (தமிழ் + English)",
        "edge_voice": "ta-IN-ValluvarNeural",
        "edge_fallback": "ta-IN-PallaviNeural",
        "prompt_name": "natural engaging Tamil written in Tamil script (தமிழ்)",
        "english_mix_prompt_name": "conversational Tanglish (modern spoken Tamil written in Tamil script naturally mixed with everyday English keywords in English script)",
        "english_mix_example_hl": "ELECTRICITY Wire உள்ள இல்ல!",
        "english_mix_example_line": "நீங்க light switch on பண்ணும்போது, energy copper wire உள்ள இல்ல, சுத்தி இருக்குற electromagnetic field வழியா bulb-க்கு reach ஆகுது!",
        "rate": "+4%",
    },
    "te-IN": {
        "code": "te-IN",
        "youtube_code": "te",
        "region": "India (Massive Volume)",
        "label": "🇮🇳 Telugu / Tenglish (te-IN)",
        "native_name": "Tenglish (తెలుగు + English)",
        "edge_voice": "te-IN-MohanNeural",
        "edge_fallback": "te-IN-ShrutiNeural",
        "prompt_name": "natural engaging Telugu written in Telugu script (తెలుగు)",
        "english_mix_prompt_name": "conversational Tenglish (modern spoken Telugu written in Telugu script naturally mixed with everyday English keywords in English script)",
        "english_mix_example_hl": "ELECTRICITY Wire లో వెళ్ళదు!",
        "english_mix_example_line": "మీరు light switch on చేసినప్పుడు, energy copper wire లోపల కాదు, చుట్టూ ఉన్న electromagnetic field ద్వారా bulb కి reach అవుతుంది!",
        "rate": "+4%",
    },
    "bn-IN": {
        "code": "bn-IN",
        "youtube_code": "bn",
        "region": "India (Massive Volume)",
        "label": "🇮🇳 Bengali / Benglish (bn-IN)",
        "native_name": "Benglish (বাংলা + English)",
        "edge_voice": "bn-IN-BashkarNeural",
        "edge_fallback": "bn-IN-TanishaaNeural",
        "prompt_name": "natural engaging Bengali written in Bengali script (বাংলা)",
        "english_mix_prompt_name": "conversational Benglish (modern spoken Bengali written in Bengali script naturally mixed with everyday English keywords in English script)",
        "english_mix_example_hl": "ELECTRICITY Wire-এ চলে না!",
        "english_mix_example_line": "আপনি যখন light switch on করেন, তখন energy copper wire-এর ভেতর দিয়ে নয়, বরং চারপাশের electromagnetic field দিয়ে bulb-এ পৌঁছায়!",
        "rate": "+4%",
    },
    "mr-IN": {
        "code": "mr-IN",
        "youtube_code": "mr",
        "region": "India (Massive Volume)",
        "label": "🇮🇳 Marathi + English (mr-IN)",
        "native_name": "Marathi+EN (मराठी + English)",
        "edge_voice": "mr-IN-ManoharNeural",
        "edge_fallback": "mr-IN-AarohiNeural",
        "prompt_name": "natural engaging Marathi written in Devanagari script (मराठी)",
        "english_mix_prompt_name": "conversational Marathi+English (modern spoken Marathi written in Devanagari script naturally mixed with everyday English keywords in English script)",
        "english_mix_example_hl": "ELECTRICITY Wire मधून नाही!",
        "english_mix_example_line": "जेव्हा तुम्ही light switch on करता, तेव्हा energy copper wire मधून नाही, तर आजूबाजूच्या electromagnetic field द्वारे bulb पर्यंत पोहोचते!",
        "rate": "+5%",
    },
    "kn-IN": {
        "code": "kn-IN",
        "youtube_code": "kn",
        "region": "India (Massive Volume)",
        "label": "🇮🇳 Kannada / Kanglish (kn-IN)",
        "native_name": "Kanglish (ಕನ್ನಡ + English)",
        "edge_voice": "kn-IN-GaganNeural",
        "edge_fallback": "kn-IN-SapnaNeural",
        "prompt_name": "natural engaging Kannada written in Kannada script (ಕನ್ನಡ)",
        "english_mix_prompt_name": "conversational Kanglish (modern spoken Kannada written in Kannada script naturally mixed with everyday English keywords in English script)",
        "english_mix_example_hl": "ELECTRICITY Wire ಒಳಗೆ ಹೋಗಲ್ಲ!",
        "english_mix_example_line": "ನೀವು light switch on ಮಾಡಿದಾಗ, energy copper wire ಒಳಗೆ ಅಲ್ಲ, ಸುತ್ತಲಿನ electromagnetic field ಮೂಲಕ bulb ಗೆ reach ಆಗುತ್ತೆ!",
        "rate": "+4%",
    },
}

INDIAN_DUB_LANG_CODES: Tuple[str, ...] = ("hi-IN", "ta-IN", "te-IN", "bn-IN", "mr-IN", "kn-IN")

# Channel localization policy (Shiv, Dec 2026):
#   - US channels: English master + 12 global dubs = all 13 regions.
#   - India channels: primary language + every Indian regional language (incl. Kannada).
US_CHANNEL_DUB_TARGETS: Tuple[str, ...] = (
    "de-DE", "fr-FR", "es-ES", "it-IT", "pt-PT",
    "es-MX", "pt-BR",
    "hi-IN", "ta-IN", "te-IN", "bn-IN", "mr-IN",
)
INDIA_CHANNEL_REGIONAL_TARGETS: Tuple[str, ...] = INDIAN_DUB_LANG_CODES

INDIAN_DUB_STYLES: Dict[str, str] = {
    "english_mix": "🇮🇳 English-Mix Hybrid (Hinglish · Tanglish · Tenglish · Benglish · Marathi+EN · Recommended)",
    "pure_native": "📜 Pure Native Script & Vocabulary (Best for Mythology / Devotional)",
}

DUB_LANGUAGE_PRESETS: Dict[str, List[str]] = {
    "🌍 All 13 Global Languages (MrBeast Full Pack)": ["en-US", *US_CHANNEL_DUB_TARGETS],
    "💎 High-RPM Tier-1 (EN + Europe + LATAM)": ["en-US", "de-DE", "fr-FR", "es-ES", "it-IT", "pt-PT", "es-MX", "pt-BR"],
    "🇪🇺 Europe Only (High RPM)": ["de-DE", "fr-FR", "es-ES", "it-IT", "pt-PT"],
    "🌎 LATAM Only (ES-MX + PT-BR)": ["es-MX", "pt-BR"],
    "🇮🇳 All 6 Indian Languages (HI / TA / TE / BN / MR / KN)": list(INDIAN_DUB_LANG_CODES),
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
    if "kannada" in low or "ಕನ್ನಡ" in low or "kn-in" in low:
        return "kn-IN"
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
    indian_style: str = "english_mix",
    config: Optional[OmniStudioConfig] = None,
) -> Dict[str, Any]:
    """
    Translates Title, Description (preserving chapter timestamps), Short hook, and every scene's
    narration individually with a strict speaking-duration budget so dubbing stays locked to visuals.
    For Indian languages (`hi-IN`, `ta-IN`, `te-IN`, `bn-IN`, `mr-IN`, `kn-IN`), `indian_style="english_mix"`
    uses high-retention conversational Regional + English hybrid code-mixing (Hinglish, Tanglish,
    Tenglish, Benglish, Marathi+English) in both written metadata/captions and spoken narration!
    """
    lang_info = GLOBAL_DUB_LANGUAGES.get(target_lang_code)
    if not lang_info:
        raise ValueError(f"Unsupported dub language code: {target_lang_code}")

    is_indian_mix = (target_lang_code in INDIAN_DUB_LANG_CODES) and (indian_style == "english_mix")
    eff_style = indian_style if target_lang_code in INDIAN_DUB_LANG_CODES else "standard"
    target_prompt_name = (
        lang_info.get("english_mix_prompt_name", lang_info["prompt_name"])
        if is_indian_mix
        else lang_info["prompt_name"]
    )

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

    base_thumb_hl = (getattr(agent1, "thumbnail_headline", "") or base_title[:24]).strip()
    base_thumb_badge = (getattr(agent1, "thumbnail_badge", "") or get_niche_profile(agent1.niche).get("badge_prefix", "EXPLAINED")).strip()

    fallback_res: Dict[str, Any] = {
        "lang_code": target_lang_code,
        "youtube_code": lang_info["youtube_code"],
        "label": lang_info["label"],
        "native_name": lang_info["native_name"],
        "title": base_title[:98],
        "description": base_desc[:4800],
        "short_hook": (agent1.short_hook_script or "").strip(),
        "thumbnail_headline": base_thumb_hl[:28],
        "thumbnail_badge": base_thumb_badge[:20],
        "scenes": {item["scene_index"]: item["text"] for item in scene_payload},
        "translated_by": "source_passthrough_offline",
        "indian_style": eff_style,
    }

    if not getattr(cfg, "has_valid_gemini_key", False):
        return fallback_res

    indian_mix_rules = ""
    if is_indian_mix:
        ex_hl = lang_info.get("english_mix_example_hl", "")
        ex_ln = lang_info.get("english_mix_example_line", "")
        indian_mix_rules = (
            f"\nMANDATORY INDIAN ENGLISH-MIX STYLE (HOW TOP INDIAN YOUTUBE CREATORS SPEAK & WRITE):\n"
            f"- Write regional grammar & connecting words in authentic NATIVE script so Indian viewers and neural voiceovers sound 100% natural, "
            f"while keeping familiar modern English nouns, science/tech/business terms & punchy hooks in ENGLISH (Latin script) — roughly 30–45% English words!\n"
            f"- NEVER replace common English words (like Electricity, Wire, Battery, Switch, Energy, Field, Light Speed, Circuit, Science, Formula, Real Truth, Shocking) "
            f"with stiff archaic/Sanskritized textbook translations.\n"
            f"- Keep EVERY sentence balanced (at least 55% native-script regional grammar + 35–45% crisp English keywords; avoid detached single-letter suffixes after English words).\n"
            f"- For `title` & `description`: blend high-search English topic keywords with conversational native-script phrasing.\n"
            f"- For `thumbnail_headline`: mix 1–2 punchy UPPERCASE English hook words + 1–2 crisp native-script words (e.g. `{ex_hl}`).\n"
            f"- For `thumbnail_badge`: use crisp modern English (e.g. `3D SCIENCE`, `3D PHYSICS`, `3D EXPLAINED`, `REAL TRUTH`).\n"
            f"- Spoken cadence example: \"{ex_ln}\"\n"
        )

    prompt = (
        f"You are an elite YouTube Global Localization & Dubbing Script Director (MrBeast / Dhruv Rathee / Veritasium localization caliber).\n"
        f"Translate the YouTube video metadata, viral thumbnail headline/badge, and scene-by-scene narration into **{target_prompt_name}** (`{target_lang_code}`).\n"
        f"{indian_mix_rules}\n"
        f"CRITICAL DUBBING RULES:\n"
        f"1. Adapt naturally into authentic, high-retention spoken {target_prompt_name} — NOT robotic literal translation.\n"
        f"2. STRICT DURATION SYNC: Each scene in `scenes` has a `target_sec` duration. Keep each translated scene's spoken length "
        f"within ±8% of `target_sec` so the dubbed voice matches the exact visual scene cuts!\n"
        f"3. Preserve EVERY timestamp (`00:00`, `01:20`, etc.), brand/proper nouns, and `#Shorts` tag in `title` and `description`.\n"
        f"4. Keep `title` punchy, high-CTR, and strictly <= 95 characters.\n"
        f"5. Write `thumbnail_headline` as an ultra-punchy 2–4 word viral YouTube poster hook (<= 24 chars) and `thumbnail_badge` as 1–2 crisp words (<= 16 chars).\n"
        f"6. REVERENT DEITY HONORIFICS (MANDATORY FOR DEVOTIONAL / MYTHOLOGY): NEVER call any Hindu deity casually by bare first name alone in titles, descriptions, narration, subtitles, or thumbnails! Use respectful honorifics in `{target_lang_code}` (e.g., EN: Shri Krishna / Shri Ram / Shri Hanuman / Bhagwan Shiv / Maa Yashoda / Radha Rani / Indra Dev; HI/MR: श्रीकृष्ण / प्रभु श्रीराम / हनुमान जी / भगवान शिव; TA: ஸ்ரீ கிருஷ்ணர் / ஹனுமான் ஜி; TE: శ్రీ కృష్ణుడు / హనుమాన్ జీ; BN: শ্রীকৃষ্ণ / হনুমান জি; KN: ಶ್ರೀ ಕೃಷ್ಣ / ಹನುಮಾನ್ ಜೀ).\n"
        f"7. Return STRICT VALID JSON ONLY (no markdown fences, escape any quotes properly) with exact keys:\n"
        f'   {{"title": "...", "description": "...", "short_hook": "...", "thumbnail_headline": "...", "thumbnail_badge": "...", "scenes": [{{"scene_index": 1, "text": "..."}}]}}\n\n'
        f"SOURCE PAYLOAD:\n"
        f"{json.dumps({'title': base_title, 'description': base_desc[:3200], 'short_hook': (agent1.short_hook_script or '')[:400], 'thumbnail_headline': base_thumb_hl, 'thumbnail_badge': base_thumb_badge, 'scenes': scene_payload}, ensure_ascii=False)}"
    )

    def _parse_loose_json(txt: str) -> Optional[Dict[str, Any]]:
        clean = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", (txt or "").strip()).strip()
        m_json = re.search(r"\{[\s\S]*\}", clean)
        if not m_json:
            return None
        cand = m_json.group(0)
        for attempt_txt in (cand, re.sub(r",\s*([}\]])", r"\1", cand)):
            try:
                obj = json.loads(attempt_txt)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                continue
        return None

    model_candidates = get_fast_models_chain()
    for attempt_idx in range(2):
        try:
            client = get_genai_client(cfg.gemini_api_key, location="global")
            inter = call_interaction_with_fallback(
                client,
                models=model_candidates if attempt_idx == 0 else (model_candidates[1:] + model_candidates[:1]),
                max_retries=2,
                input=prompt,
            )
            raw_txt = (getattr(inter, "output_text", None) or "").strip()
            parsed = _parse_loose_json(raw_txt)
            if isinstance(parsed, dict):
                tr_title = str(parsed.get("title") or "").strip()[:98]
                tr_desc = str(parsed.get("description") or "").strip()[:4800]
                tr_hook = str(parsed.get("short_hook") or "").strip()
                tr_th_hl = str(parsed.get("thumbnail_headline") or "").strip()[:28]
                tr_th_bd = str(parsed.get("thumbnail_badge") or "").strip()[:20]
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

                if tr_scenes_map or (tr_title and tr_title.lower() != base_title.lower()):
                    merged_scenes = {
                        item["scene_index"]: tr_scenes_map.get(item["scene_index"], item["text"])
                        for item in scene_payload
                    }
                    if target_lang_code.startswith(("hi", "en")):
                        tr_title = enforce_deity_honorifics(tr_title, include_english_ram=True)
                        tr_desc = enforce_deity_honorifics(tr_desc, include_english_ram=True)
                        tr_hook = enforce_deity_honorifics(tr_hook, include_english_ram=True)
                        tr_th_hl = enforce_deity_honorifics(tr_th_hl, include_english_ram=True)
                        merged_scenes = {
                            k_sc: enforce_deity_honorifics(v_sc, include_english_ram=True)
                            for k_sc, v_sc in merged_scenes.items()
                        }
                    return {
                        "lang_code": target_lang_code,
                        "youtube_code": lang_info["youtube_code"],
                        "label": lang_info["label"],
                        "native_name": lang_info["native_name"],
                        "title": tr_title or fallback_res["title"],
                        "description": tr_desc or fallback_res["description"],
                        "short_hook": tr_hook or fallback_res["short_hook"],
                        "thumbnail_headline": tr_th_hl or fallback_res["thumbnail_headline"],
                        "thumbnail_badge": tr_th_bd or fallback_res["thumbnail_badge"],
                        "scenes": merged_scenes,
                        "translated_by": "gemini",
                        "indian_style": eff_style,
                    }
        except Exception as exc:
            logger.warning("Gemini translation attempt %d for %s failed: %s", attempt_idx + 1, target_lang_code, exc)

    return fallback_res


# ==============================================================================
# 3. $0 ASYNC PARALLEL NEURAL VOICE SYNTHESIS + VECTORIZED NUMPY FRAME-LOCKED MIX
# ==============================================================================
_DUB_SR = 24000


def _build_atempo_chain(ratio: float) -> str:
    """Builds a safe FFmpeg atempo filter chain (each stage constrained to [0.5, 2.0])."""
    r = max(0.5, min(2.0, float(ratio)))
    return f"atempo={r:.4f}"


def _read_wav_pcm_int16(wav_path: Path) -> np.ndarray:
    """Fast NumPy reader for 16-bit mono PCM WAV."""
    if not wav_path.exists() or wav_path.stat().st_size < 46:
        return np.zeros(0, dtype=np.int16)
    try:
        with wave.open(str(wav_path), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        n = len(raw) // 2
        if n <= 0:
            return np.zeros(0, dtype=np.int16)
        return np.frombuffer(raw[: n * 2], dtype="<i2").copy()
    except Exception:
        return np.zeros(0, dtype=np.int16)


def _decode_audio_to_pcm24k_numpy(src_path: Path) -> np.ndarray:
    """Decodes MP3/WAV/M4A directly to 24kHz mono int16 NumPy array via FFmpeg stdout pipe (zero temp WAV!)."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    proc = subprocess.run(
        [
            ffmpeg_exe, "-y", "-i", str(src_path),
            "-ar", str(_DUB_SR), "-ac", "1", "-f", "s16le", "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0 or len(proc.stdout) < 4:
        return np.zeros(0, dtype=np.int16)
    n = len(proc.stdout) // 2
    return np.frombuffer(proc.stdout[: n * 2], dtype="<i2").copy()


def _trim_pcm_silence_numpy(pcm: np.ndarray, *, lead_keep_sec: float = 0.06, tail_keep_sec: float = 0.16) -> np.ndarray:
    """Vectorized (<1ms) silence trimmer on 24kHz mono int16 NumPy PCM."""
    if pcm.size < _DUB_SR // 4:
        return pcm
    active = np.flatnonzero(np.abs(pcm) >= 260)
    if active.size == 0:
        return pcm
    s0 = max(0, int(active[0]) - int(lead_keep_sec * _DUB_SR))
    s1 = min(pcm.size, int(active[-1]) + int(tail_keep_sec * _DUB_SR))
    if s1 - s0 >= _DUB_SR // 4:
        return pcm[s0:s1]
    return pcm


def _offline_fallback_pcm_numpy(target_lang_code: str, target_duration_sec: float) -> np.ndarray:
    """Vectorized (<1ms) offline voice-cadence PCM fallback for offline tests/environments."""
    n = max(1, int(round(max(1.0, float(target_duration_sec)) * _DUB_SR)))
    t = np.arange(n, dtype=np.float64) / float(_DUB_SR)
    base_f = 135.0 + (sum(ord(c) for c in target_lang_code) % 45)
    cadence = 0.45 + 0.55 * np.abs(np.sin(2.0 * np.pi * 2.6 * t))
    sig = np.sin(2.0 * np.pi * base_f * t) + 0.35 * np.sin(2.0 * np.pi * (base_f * 2.0) * t)
    return np.clip(np.round(4200.0 * cadence * sig), -32767, 32767).astype("<i2")


def _fit_pcm_to_exact_samples_numpy(
    pcm: np.ndarray,
    *,
    target_duration_sec: float,
    exact_samples: int,
) -> np.ndarray:
    """
    Time-fits a 24kHz mono int16 NumPy array via piped FFmpeg `atempo` ONLY when outside [0.72x, 1.02x],
    then pads/trims + applies 18ms edge fades cleanly in NumPy to EXACT `exact_samples`!
    """
    raw_dur = pcm.size / float(_DUB_SR)
    tgt_dur = max(0.5, float(target_duration_sec))
    work = pcm

    if raw_dur > 0.35:
        ratio = raw_dur / tgt_dur
        tempo: Optional[float] = None
        if ratio > 1.02:
            tempo = min(1.32, ratio * 1.02)
        elif ratio < 0.72:
            tempo = max(0.88, ratio / 0.78)
        if tempo is not None:
            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
            try:
                proc = subprocess.run(
                    [
                        ffmpeg_exe, "-y",
                        "-f", "s16le", "-ar", str(_DUB_SR), "-ac", "1", "-i", "pipe:0",
                        "-af", _build_atempo_chain(tempo),
                        "-ar", str(_DUB_SR), "-ac", "1", "-f", "s16le", "pipe:1",
                    ],
                    input=pcm.astype("<i2").tobytes(),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                if proc.returncode == 0 and len(proc.stdout) >= 256:
                    n_out = len(proc.stdout) // 2
                    work = np.frombuffer(proc.stdout[: n_out * 2], dtype="<i2").copy()
            except Exception as exc:
                logger.debug("Piped atempo skipped: %s", exc)

    n_exact = max(1, int(exact_samples))
    out = np.zeros(n_exact, dtype=np.float64)
    if work.size >= n_exact:
        out[:] = work[:n_exact].astype(np.float64)
    elif work.size > 0:
        gap = n_exact - work.size
        lead = min(int(0.06 * _DUB_SR), gap // 3)
        out[lead : lead + work.size] = work.astype(np.float64)

    fade_n = min(n_exact // 8, int(0.018 * _DUB_SR))
    if fade_n > 1:
        ramp = np.linspace(0.0, 1.0, fade_n, dtype=np.float64)
        out[:fade_n] *= ramp
        out[-fade_n:] *= ramp[::-1]

    return np.clip(np.round(out), -32767, 32767).astype("<i2")


def _fit_wav_to_exact_samples(
    src_wav: Path,
    dst_wav: Path,
    *,
    target_duration_sec: float,
    exact_samples: int,
) -> Path:
    """Backward-compatible WAV wrapper over `_fit_pcm_to_exact_samples_numpy`."""
    pcm = _read_wav_pcm_int16(src_wav)
    fitted = _fit_pcm_to_exact_samples_numpy(pcm, target_duration_sec=target_duration_sec, exact_samples=exact_samples)
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst_wav), "wb") as wf_out:
        wf_out.setnchannels(1)
        wf_out.setsampwidth(2)
        wf_out.setframerate(_DUB_SR)
        wf_out.writeframes(fitted.tobytes())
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

    pcm = np.zeros(0, dtype=np.int16)
    engine_used = "offline_pcm_fallback"
    if not offline_only:
        try:
            import edge_tts

            mp3_tmp = output_wav.with_suffix(".edge.mp3")
            rate_str = lang_info.get("rate", "+4%")

            async def _run_edge(v_name: str) -> None:
                for attempt in range(1, 6):
                    mp3_tmp.unlink(missing_ok=True)
                    try:
                        comm = edge_tts.Communicate(text=clean_text, voice=v_name)
                        await asyncio.wait_for(comm.save(str(mp3_tmp)), timeout=24.0)
                        if mp3_tmp.exists() and mp3_tmp.stat().st_size > 256:
                            return
                    except Exception:
                        if attempt == 5:
                            raise
                        await asyncio.sleep(0.65 * attempt)

            for v_name in (lang_info["edge_voice"], lang_info["edge_fallback"]):
                try:
                    loop = asyncio.new_event_loop()
                    try:
                        loop.run_until_complete(_run_edge(v_name))
                    finally:
                        loop.close()
                    if mp3_tmp.exists() and mp3_tmp.stat().st_size > 256:
                        dec = _decode_audio_to_pcm24k_numpy(mp3_tmp)
                        mp3_tmp.unlink(missing_ok=True)
                        dec = _trim_pcm_silence_numpy(dec)
                        if dec.size > _DUB_SR // 4:
                            pcm = dec
                            engine_used = f"edge_tts({v_name})"
                            break
                except Exception:
                    mp3_tmp.unlink(missing_ok=True)
                    continue
        except Exception as exc:
            logger.debug("Edge-TTS dub skipped for %s: %s", target_lang_code, exc)

    if pcm.size < _DUB_SR // 4:
        pcm = _offline_fallback_pcm_numpy(target_lang_code, target_duration_sec)

    fitted = _fit_pcm_to_exact_samples_numpy(pcm, target_duration_sec=target_duration_sec, exact_samples=exact_samples)
    with wave.open(str(output_wav), "wb") as wf_out:
        wf_out.setnchannels(1)
        wf_out.setsampwidth(2)
        wf_out.setframerate(_DUB_SR)
        wf_out.writeframes(fitted.tobytes())
    return output_wav, engine_used


def _batch_synthesize_language_voice_pcm(
    scene_items: Sequence[Tuple[int, str, float, int]],
    target_lang_code: str,
    lang_dir: Path,
    *,
    offline_only: bool = False,
    tts_concurrency: int = 2,
) -> Tuple[np.ndarray, str]:
    """
    High-speed batch synthesizer for all scenes in one language:
      1. Runs up to `tts_concurrency` (8) concurrent `edge-tts` WebSocket requests in ONE event loop (~8x faster!).
      2. Decodes, trims silence & time-fits all scenes in parallel via ThreadPoolExecutor (~6x faster!).
      3. Concatenates into ONE exact-length 24kHz mono float64 voice array with zero per-scene WAV churn.
    """
    lang_info = GLOBAL_DUB_LANGUAGES[target_lang_code]
    mp3_by_idx: Dict[int, List[Path]] = {}
    engine_by_idx: Dict[int, str] = {}

    if not offline_only:
        try:
            import edge_tts

            rate_str = lang_info.get("rate", "+4%")
            voices = (lang_info["edge_voice"], lang_info["edge_fallback"])

            async def _fetch_all() -> None:
                sem = asyncio.Semaphore(max(1, min(3, int(tts_concurrency))))

                async def _synth_text_once(txt: str, v_name: str, dst_p: Path) -> bool:
                    for retry in range(5):
                        try:
                            comm = edge_tts.Communicate(text=txt, voice=v_name)
                            await asyncio.wait_for(comm.save(str(dst_p)), timeout=24.0)
                            if dst_p.exists() and dst_p.stat().st_size > 256:
                                return True
                        except Exception:
                            dst_p.unlink(missing_ok=True)
                            await asyncio.sleep(0.65 * (retry + 1))
                    return False

                async def _fetch_one(s_idx: int, raw_txt: str) -> None:
                    clean_txt = re.sub(r"<[^>]+>", " ", (raw_txt or "").strip())
                    clean_txt = re.sub(r"\s+", " ", clean_txt).strip() or "..."
                    mp3_p = lang_dir / f"_sc_{s_idx:03d}.edge.mp3"
                    async with sem:
                        for v_name in voices:
                            if await _synth_text_once(clean_txt, v_name, mp3_p):
                                mp3_by_idx[s_idx] = [mp3_p]
                                engine_by_idx[s_idx] = f"edge_tts({v_name})"
                                return
                            # Sentence-split fallback (keeps same voice when mixed English+Indic multi-sentence drops!)
                            parts = [
                                seg.strip()
                                for seg in re.split(r"(?<=[.!?।])\s+", clean_txt)
                                if seg.strip()
                            ]
                            if len(parts) > 1:
                                part_paths: List[Path] = []
                                all_ok = True
                                for pi, seg in enumerate(parts):
                                    seg_p = lang_dir / f"_sc_{s_idx:03d}_p{pi}.edge.mp3"
                                    if await _synth_text_once(seg, v_name, seg_p):
                                        part_paths.append(seg_p)
                                    else:
                                        all_ok = False
                                        break
                                if all_ok and part_paths:
                                    mp3_by_idx[s_idx] = part_paths
                                    engine_by_idx[s_idx] = f"edge_tts({v_name})"
                                    return
                                for pp in part_paths:
                                    pp.unlink(missing_ok=True)
                    mp3_by_idx[s_idx] = []

                await asyncio.gather(*(_fetch_one(idx, txt) for idx, txt, _d, _n in scene_items))

            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(_fetch_all())
            finally:
                loop.close()
        except Exception as exc:
            logger.debug("Batch Edge-TTS skipped for %s: %s", target_lang_code, exc)

    def _fit_one(item: Tuple[int, str, float, int]) -> Tuple[int, np.ndarray, str]:
        s_idx, _txt, tgt_dur, n_exact = item
        mp3_list = mp3_by_idx.get(s_idx) or []
        eng = engine_by_idx.get(s_idx, "offline_pcm_fallback")
        pcm = np.zeros(0, dtype=np.int16)
        if mp3_list:
            chunks: List[np.ndarray] = []
            for mp3_p in mp3_list:
                if mp3_p.exists():
                    dec = _decode_audio_to_pcm24k_numpy(mp3_p)
                    mp3_p.unlink(missing_ok=True)
                    dec = _trim_pcm_silence_numpy(dec)
                    if dec.size > 0:
                        chunks.append(dec)
            joined = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.int16)
            if joined.size > _DUB_SR // 4:
                pcm = joined
            else:
                eng = "offline_pcm_fallback"
        if pcm.size < _DUB_SR // 4:
            pcm = _offline_fallback_pcm_numpy(target_lang_code, tgt_dur)
        fitted = _fit_pcm_to_exact_samples_numpy(pcm, target_duration_sec=tgt_dur, exact_samples=n_exact)
        return s_idx, fitted, eng

    fitted_map: Dict[int, np.ndarray] = {}
    engines_seen: List[str] = []
    with ThreadPoolExecutor(max_workers=min(6, max(1, len(scene_items)))) as pool:
        for s_idx, arr, eng in pool.map(_fit_one, scene_items):
            fitted_map[s_idx] = arr
            engines_seen.append(eng)

    ordered = [fitted_map[idx] for idx, _t, _d, _n in scene_items]
    full_voice = np.concatenate(ordered).astype(np.float64) / 32768.0 if ordered else np.zeros(0, dtype=np.float64)
    primary_eng = next((e for e in engines_seen if e.startswith("edge_tts(")), engines_seen[0] if engines_seen else "edge_tts")
    return full_voice, primary_eng


def _mix_dub_master_numpy_and_encode_m4a(
    voice_full: np.ndarray,
    bgm_full: np.ndarray,
    foley_full: Optional[np.ndarray],
    dst_m4a: Path,
    *,
    duck_db: float = -13.5,
    insert_segment: Optional[Tuple[int, np.ndarray]] = None,
) -> float:
    """
    Ultra-fast vectorized broadcast master mix (<0.2s for a full 6-minute video — ~500x faster than
    per-scene Python loops!) with -14 dBFS voice RMS normalization, smooth 20ms-block RMS sidechain
    ducking (55ms attack / 320ms release), soft broadcast limiting & direct piped FFmpeg `.m4a` encode!
    """
    n_total = voice_full.size
    if n_total <= 0:
        raise ValueError("Empty dubbed voice track")

    # 1. Broadcast voice normalization (-14 dBFS active speech RMS, zero DC offset)
    v = voice_full - float(np.mean(voice_full))
    active_mask = np.abs(v) > 0.015
    if np.any(active_mask):
        active_rms = float(np.sqrt(np.mean(v[active_mask] ** 2)))
        if active_rms > 1e-5:
            target_rms = math.pow(10.0, -14.0 / 20.0)  # ~0.1995
            v = v * min(4.5, target_rms / active_rms)
    v = np.tanh(v * 1.05) / math.tanh(1.05)

    # 2. Vectorized smooth speech-activity sidechain envelope (20ms hops -> interpolated smoothly)
    hop = int(0.020 * _DUB_SR)  # 480 samples
    n_blocks = max(1, (n_total + hop - 1) // hop)
    padded_v = np.zeros(n_blocks * hop, dtype=np.float64)
    padded_v[:n_total] = v
    block_rms = np.sqrt(np.mean(padded_v.reshape(n_blocks, hop) ** 2, axis=1))
    # Smooth speech activity [0..1] across blocks (55ms attack, 320ms release)
    att = 1.0 - math.exp(-0.020 / 0.055)
    rel = 1.0 - math.exp(-0.020 / 0.320)
    thresh = 0.028
    env_blocks = np.empty(n_blocks, dtype=np.float64)
    cur_env = 0.0
    for bi in range(n_blocks):
        target = 1.0 if block_rms[bi] >= thresh else 0.0
        coeff = att if target > cur_env else rel
        cur_env += (target - cur_env) * coeff
        env_blocks[bi] = cur_env

    # Linearly upsample block envelope back to exact sample resolution
    x_blk = np.linspace(0.0, float(n_total - 1), n_blocks)
    x_smp = np.arange(n_total, dtype=np.float64)
    speech_env = np.interp(x_smp, x_blk, env_blocks)

    clamped_duck = max(-26.0, min(-7.0, float(duck_db)))
    bgm_speech_g = math.pow(10.0, clamped_duck / 20.0)
    bgm_pause_g = math.pow(10.0, min(-5.0, clamped_duck + 5.0) / 20.0)
    bgm_gain = bgm_pause_g + (bgm_speech_g - bgm_pause_g) * speech_env

    mix = v + bgm_full[:n_total] * bgm_gain
    if foley_full is not None and foley_full.size >= n_total:
        # Foley already pre-scaled to its target dB; gently bloom +2.6dB during pauses!
        foley_bloom = 1.35 - 0.35 * speech_env
        mix = mix + foley_full[:n_total] * foley_bloom

    # 3. Clean broadcast soft-limiter + 15ms safety edge fades
    peak = float(np.max(np.abs(mix)))
    if peak > 0.94:
        mix = np.tanh(mix / peak * 1.12) * 0.92
    fade_e = min(n_total // 8, int(0.015 * _DUB_SR))
    if fade_e > 1:
        ramp = np.linspace(0.0, 1.0, fade_e, dtype=np.float64)
        mix[:fade_e] *= ramp
        mix[-fade_e:] *= ramp[::-1]

    # Language-neutral segment (e.g. 3s Channel Theme Intro bumper) spliced at its exact sample position
    # so the dubbed track stays frame-locked to the final 16:9 master which also contains that bumper.
    if insert_segment is not None:
        ins_pos, ins_pcm = insert_segment
        ins_arr = np.asarray(ins_pcm, dtype=np.float64)
        if ins_arr.size > 0:
            pos_c = max(0, min(int(ins_pos), mix.size))
            mix = np.concatenate([mix[:pos_c], ins_arr, mix[pos_c:]])
            n_total = mix.size

    pcm_bytes = np.clip(np.round(mix * 32767.0), -32767, 32767).astype("<i2").tobytes()

    # 4. Single piped FFmpeg call directly to 44.1kHz Stereo 192k AAC `.m4a` (zero huge master WAV on disk!)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    dst_m4a = Path(dst_m4a)
    dst_m4a.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            ffmpeg_exe, "-y",
            "-f", "s16le", "-ar", str(_DUB_SR), "-ac", "1", "-i", "pipe:0",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
            "-movflags", "+faststart",
            str(dst_m4a),
        ],
        input=pcm_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0 or not dst_m4a.exists():
        raise RuntimeError(f"FFmpeg M4A encode failed: {(proc.stderr or b'').decode('utf-8', 'ignore')[-300:]}")
    return round(n_total / float(_DUB_SR), 2)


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


def translate_thumbnail_copy_batch(
    agent1: Agent1Output,
    target_lang_codes: Sequence[str],
    *,
    indian_style: str = "english_mix",
    config: Optional[OmniStudioConfig] = None,
) -> Dict[str, Dict[str, str]]:
    """
    Translates punchy 2-4 word YouTube thumbnail headline + short corner badge + compact subline
    for ALL requested languages in ONE single fast Gemini call (~2s).
    """
    cfg = config or OmniStudioConfig()
    valid = [c for c in target_lang_codes if c in GLOBAL_DUB_LANGUAGES]
    if not valid:
        return {}

    prof = get_niche_profile(agent1.niche)
    src_hl = (getattr(agent1, "thumbnail_headline", "") or agent1.selected_title or agent1.topic or "EXPLAINED").strip()[:34]
    src_badge = (getattr(agent1, "thumbnail_badge", "") or prof.get("badge_prefix", "EXPLAINED")).strip()[:24]
    src_sub = (agent1.selected_title or agent1.topic or "").strip()[:46]

    out: Dict[str, Dict[str, str]] = {
        c: {"headline": src_hl, "badge": src_badge, "subline": src_sub}
        for c in valid
    }
    if not getattr(cfg, "has_valid_gemini_key", False):
        return out

    lang_specs = []
    has_indian_mix = False
    for c in valid:
        meta = GLOBAL_DUB_LANGUAGES[c]
        if c in INDIAN_DUB_LANG_CODES and indian_style == "english_mix":
            has_indian_mix = True
            lang_specs.append({
                "code": c,
                "language": meta.get("english_mix_prompt_name", meta["prompt_name"]),
                "example_headline": meta.get("english_mix_example_hl", ""),
            })
        else:
            lang_specs.append({"code": c, "language": meta["prompt_name"]})

    indian_mix_note = (
        "\nINDIAN LANGUAGES RULE (hi-IN, ta-IN, te-IN, bn-IN, mr-IN, kn-IN): "
        "Use natural Hybrid English + Native Script (Hinglish, Tanglish, Tenglish, Benglish, Marathi+English)! "
        "Mix 1–2 punchy UPPERCASE English keywords (like ELECTRICITY, WIRE, SCIENCE, REAL TRUTH) with 1–2 crisp native-script words "
        "in `headline` and `subline`, and use crisp modern English for `badge` (e.g. `3D SCIENCE`, `3D PHYSICS`, `3D EXPLAINED`).\n"
        if has_indian_mix
        else ""
    )

    prompt = (
        f"You are MrBeast's Global YouTube Thumbnail Localization Director.\n"
        f"Translate this YouTube thumbnail's punchy poster text into EVERY listed language.\n"
        f"{indian_mix_note}"
        f"SOURCE:\n"
        f"- Topic: {agent1.topic}\n"
        f"- Headline (make it 2-4 HUGE punchy high-CTR words, strictly <= 24 chars): {src_hl}\n"
        f"- Corner Badge (1-2 crisp words, strictly <= 18 chars): {src_badge}\n"
        f"- Bottom Subline (concise 4-7 words, strictly <= 44 chars): {src_sub}\n\n"
        f"TARGET LANGUAGES:\n{json.dumps(lang_specs, ensure_ascii=False)}\n\n"
        f"REVERENT DEITY HONORIFICS: Always keep respectful honorifics for all deities (Shri Krishna, Shri Ram, Shri Hanuman, Bhagwan Shiv, etc., or native-language equivalents in Tamil/Telugu/Bengali/Marathi/Kannada/Hindi).\n\n"
        f"Return STRICT JSON ONLY mapping each language `code` to "
        f'`{{"headline": "...", "badge": "...", "subline": "..."}}` (no markdown fences).'
    )

    try:
        client = get_genai_client(cfg.gemini_api_key, location="global")
        inter = call_interaction_with_fallback(
            client,
            models=get_fast_models_chain(),
            max_retries=2,
            input=prompt,
        )
        raw = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", (getattr(inter, "output_text", None) or "").strip()).strip()
        m_j = re.search(r"\{[\s\S]*\}", raw)
        if m_j:
            parsed = json.loads(re.sub(r",\s*([}\]])", r"\1", m_j.group(0)))
            if isinstance(parsed, dict):
                for c in valid:
                    item = parsed.get(c)
                    if isinstance(item, dict):
                        hl = str(item.get("headline") or "").strip()[:30]
                        bd = str(item.get("badge") or "").strip()[:22]
                        sb = str(item.get("subline") or "").strip()[:48]
                        if hl:
                            out[c]["headline"] = hl
                        if bd:
                            out[c]["badge"] = bd
                        if sb:
                            out[c]["subline"] = sb
    except Exception as exc:
        logger.warning("Batch thumbnail copy translation fell back to per-language title: %s", exc)
    return out


def generate_localized_thumbnails_for_dub_pack(
    agent1: Agent1Output,
    agent3: Agent3Output,
    manifest: Dict[str, Any],
    target_lang_codes: Optional[Sequence[str]] = None,
    *,
    custom_base_image_path: Optional[Path] = None,
    force_regenerate: bool = False,
    indian_style: str = "english_mix",
    config: Optional[OmniStudioConfig] = None,
) -> Dict[str, Any]:
    """
    Renders crisp 1280x720 localized YouTube thumbnails (`dubs/{lcode}/thumb_{lcode}.jpg`, <500KB)
    across ALL Latin & Indic scripts in ONE headless Chrome batch launch (~2s total for 12 languages,
    $0 AI image credits!), updates `dub_manifest.json`, and refreshes `OMNI_GLOBAL_DUB_PACK.zip`!
    """
    from backend.threejs_video_engine import THREEJS_STUDIO_DIR, probe_threejs_runtime

    cfg = config or OmniStudioConfig()
    proj_dir = Path(agent3.project_dir)
    dub_root = proj_dir / "dubs"
    dub_root.mkdir(parents=True, exist_ok=True)
    renders_dir = proj_dir / "renders"

    langs_map = manifest.setdefault("languages", {})
    codes = [
        c for c in (target_lang_codes or list(langs_map.keys()))
        if c in GLOBAL_DUB_LANGUAGES and c in langs_map
    ]
    if not codes:
        return manifest

    # Resolve best hero base image (Priority 1: custom clean upload; 2: _clean_base.png; 3: thumbnail_16x9.png with feathered left mask; 4: _thumb_backdrop.png)
    base_img_path: Optional[Path] = None
    mask_legacy_text = False
    if custom_base_image_path is not None and Path(custom_base_image_path).is_file():
        base_img_path = Path(custom_base_image_path)
        mask_legacy_text = False
    else:
        t16_raw = str(agent3.thumbnail_16x9_path or "").strip()
        t16_p = Path(t16_raw) if t16_raw else (renders_dir / "thumbnail_16x9.png")
        clean_base_p = t16_p.with_name(f"{t16_p.stem}_clean_base.png")
        if clean_base_p.is_file() and clean_base_p.stat().st_size > 2048:
            base_img_path = clean_base_p
            mask_legacy_text = False
        elif t16_p.is_file() and t16_p.stat().st_size > 2048:
            base_img_path = t16_p
            mask_legacy_text = True
        elif (renders_dir / "_thumb_backdrop.png").is_file():
            base_img_path = renders_dir / "_thumb_backdrop.png"
            mask_legacy_text = False

    # Identify which languages need thumbnail generation & localized copy
    need_render: List[str] = []
    need_copy: List[str] = []
    for c in codes:
        entry = langs_map[c]
        ex_th_s = str(entry.get("thumbnail_path") or "").strip()
        ex_th_p = Path(ex_th_s) if ex_th_s else None
        style_changed = bool(c in INDIAN_DUB_LANG_CODES and entry.get("thumb_indian_style") != indian_style)
        if not force_regenerate and not style_changed and ex_th_p is not None and ex_th_p.is_file() and ex_th_p.stat().st_size > 4096:
            continue
        need_render.append(c)
        cur_hl = str(entry.get("thumbnail_headline") or "").strip()
        # If missing, style changed (e.g. pure_native -> english_mix), or looks untranslated English on a non-English target, batch-translate!
        if (
            not cur_hl
            or style_changed
            or (
                c != "en-US"
                and cur_hl.lower() == (getattr(agent1, "thumbnail_headline", "") or "").strip().lower()
            )
        ):
            need_copy.append(c)

    if not need_render:
        return manifest

    batch_copy: Dict[str, Dict[str, str]] = {}
    if need_copy:
        batch_copy = translate_thumbnail_copy_batch(agent1, need_copy, indian_style=indian_style, config=cfg)

    prof = get_niche_profile(agent1.niche)
    accent_hex = str(prof.get("accent_hex") or "#00E5FF")
    render_script = THREEJS_STUDIO_DIR / "render_thumbnails.mjs"
    rt = probe_threejs_runtime()

    def _clean_subline(raw_txt: str, max_len: int = 44) -> str:
        s = re.sub(r"\s+", " ", (raw_txt or "").strip())
        if len(s) <= max_len:
            return s
        # If there's a parenthetical / colon clause that fits cleanly before it, prefer the crisp main clause!
        main_clause = re.split(r"\s*[\(\[:|—–-]\s*", s, maxsplit=1)[0].strip()
        if 10 <= len(main_clause) <= max_len:
            return main_clause
        cut = s[:max_len].rsplit(" ", 1)[0].strip()
        if "(" in cut and ")" not in cut:
            cut = cut.split("(", 1)[0].strip()
        return cut.rstrip(" ,;:-(")

    batch_items: List[Dict[str, Any]] = []
    for c in need_render:
        entry = langs_map[c]
        tr_c = batch_copy.get(c) or {}
        # Prefer freshly translated batch copy -> saved entry copy -> compact localized video title
        hl = (
            tr_c.get("headline")
            or str(entry.get("thumbnail_headline") or "").strip()
            or _clean_subline(str(entry.get("title") or agent1.selected_title or agent1.topic), 26)
        )
        bd = (
            tr_c.get("badge")
            or str(entry.get("thumbnail_badge") or "").strip()
            or str(prof.get("badge_prefix") or "EXPLAINED")
        )
        sub = _clean_subline(
            tr_c.get("subline")
            or str(entry.get("thumbnail_subline") or "").strip()
            or str(entry.get("title") or "").strip(),
            44,
        )
        entry["thumbnail_headline"] = hl
        entry["thumbnail_badge"] = bd
        entry["thumbnail_subline"] = sub
        if c in INDIAN_DUB_LANG_CODES:
            entry["thumb_indian_style"] = indian_style
        out_jpg = (dub_root / c) / f"thumb_{c}.jpg"
        batch_items.append(
            {
                "lang_code": c,
                "base_image_path": str(base_img_path) if base_img_path else "",
                "mask_legacy_text": mask_legacy_text,
                "headline": hl,
                "badge": bd,
                "subline": sub,
                "accent_hex": accent_hex,
                "output_path": str(out_jpg),
            }
        )

    rendered_ok = False
    if rt.get("ready") and render_script.is_file():
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
            json.dump(batch_items, tf, ensure_ascii=False)
            batch_file = Path(tf.name)
        try:
            env = dict(os.environ)
            if rt.get("chrome_exe"):
                env["PLAYWRIGHT_CHROME_PATH"] = rt["chrome_exe"]
            res = subprocess.run(
                [rt["node_exe"], str(render_script), "--batch", str(batch_file)],
                capture_output=True,
                text=True,
                timeout=90,
                env=env,
            )
            if res.returncode == 0:
                rendered_ok = True
            else:
                logger.warning("Chrome batch thumbnail render exited %d: %s", res.returncode, (res.stderr or "")[-400:])
        except Exception as exc:
            logger.warning("Chrome batch thumbnail render failed: %s", exc)
        finally:
            batch_file.unlink(missing_ok=True)

    # PIL fallback if Chrome unavailable
    if not rendered_ok:
        try:
            from PIL import Image
            from render_engine.thumbnail_studio import _apply_high_ctr_typography_overlay, _build_local_fallback_backdrop

            for it in batch_items:
                out_jpg = Path(it["output_path"])
                out_jpg.parent.mkdir(parents=True, exist_ok=True)
                if it["base_image_path"] and Path(it["base_image_path"]).is_file():
                    bg = Image.open(it["base_image_path"]).convert("RGBA").resize((1280, 720), Image.Resampling.LANCZOS)
                else:
                    bg = _build_local_fallback_backdrop(
                        niche=agent1.niche,
                        include_creator_avatar=False,
                        creator_side="right",
                        portrait_path=None,
                        topic=agent1.topic,
                        headline=it["headline"],
                        graphic_concept=getattr(agent1, "thumbnail_graphic_concept", ""),
                    ).resize((1280, 720), Image.Resampling.LANCZOS)
                comp = _apply_high_ctr_typography_overlay(
                    bg,
                    headline=it["headline"],
                    badge_label=it["badge"],
                    topic=it["subline"],
                    niche=agent1.niche,
                    include_creator_avatar=False,
                    creator_side="right",
                )
                comp.convert("RGB").save(out_jpg, format="JPEG", quality=92, optimize=True)
        except Exception as exc:
            logger.warning("PIL fallback localized thumbnail render skipped: %s", exc)

    for it in batch_items:
        out_jpg = Path(it["output_path"])
        if out_jpg.is_file() and out_jpg.stat().st_size > 2048:
            langs_map[it["lang_code"]]["thumbnail_path"] = str(out_jpg)

    manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
    (dub_root / "dub_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    zip_p = build_dub_pack_zip(dub_root, manifest)
    manifest["zip_path"] = str(zip_p)
    (dub_root / "dub_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def build_dub_pack_zip(dub_root_dir: Path, manifest: Dict[str, Any]) -> Path:
    """Bundles all generated `.m4a` dub tracks, `.srt` captions, localized `.jpg` thumbnails & `dub_manifest.json` into one ZIP."""
    dub_root_dir = Path(dub_root_dir)
    zip_path = dub_root_dir / "OMNI_GLOBAL_DUB_PACK.zip"
    manifest_p = dub_root_dir / "dub_manifest.json"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if manifest_p.is_file():
            zf.write(manifest_p, arcname="dub_manifest.json")
        for lcode, entry in (manifest.get("languages") or {}).items():
            for key in ("m4a_path", "srt_path", "thumbnail_path"):
                raw_p = str(entry.get(key) or "").strip()
                if not raw_p:
                    continue
                fp = Path(raw_p)
                if fp.is_file():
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
    generate_thumbnails: bool = True,
    indian_style: str = "english_mix",
    skip_existing: bool = True,
    max_parallel_langs: int = 3,
    tts_concurrency: int = 8,
    bgm_duck_db: float = -13.5,
    enable_foley_sfx: bool = True,
    offline_tts_only: bool = False,
    pretranslated_by_lang: Optional[Dict[str, Dict[str, Any]]] = None,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    task_key: str = "",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """
    High-speed (~12x faster) Global Multi-Language Dubbing Pipeline:
      - Pre-loads BGM + stitched animation-synced SFX ONCE into NumPy RAM (shared across all languages!)
      - Runs up to `max_parallel_langs` (3) languages concurrently, each running up to `tts_concurrency` (8)
        parallel async `edge-tts` requests
      - Mixes each full language in <0.2s using vectorized NumPy RMS sidechain ducking + 1 piped FFmpeg `.m4a` encode
      - Skips already-generated languages when `skip_existing=True` so resuming or adding languages is instant!
    """
    cfg = config or OmniStudioConfig()
    proj_dir = Path(agent3.project_dir)
    dub_root = proj_dir / "dubs"
    dub_root.mkdir(parents=True, exist_ok=True)
    audio_dir = proj_dir / "audio"

    valid_codes = [c for c in target_lang_codes if c in GLOBAL_DUB_LANGUAGES]
    if not valid_codes:
        raise ValueError("Select at least one target dub language.")

    report_lock = threading.Lock()

    def _report(pct: int, msg: str, status: str = "running") -> None:
        with report_lock:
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
    total_exact_samples = 0
    for sc in agent2.scenes:
        idx = int(sc.scene_index)
        raw_d = art_dur_by_idx.get(idx, max(2.0, float(sc.duration_sec or 8.0)))
        n_frames = max(fps, int(round(raw_d * fps)))
        locked_d = n_frames / float(fps)
        n_smp = int(round(n_frames * (float(_DUB_SR) / float(fps))))
        scene_durs[idx] = locked_d
        scene_offsets[idx] = cursor
        scene_exact_samples[idx] = n_smp
        cursor += locked_d
        total_exact_samples += n_smp

    # 1b. Language-neutral Channel Theme Intro bumper: the final 16:9 master inserts it between Scene 1 (Hook)
    # and Scene 2, so splice the exact same audio segment into every dub to keep 100% frame-lock.
    intro_insert: Optional[Tuple[int, np.ndarray]] = None
    intro_shift_sec = 0.0
    first_scene_idx = int(agent2.scenes[0].scene_index) if agent2.scenes else -1
    intro_dur_cfg = float(getattr(agent3, "intro_bumper_duration_sec", 0.0) or 0.0)
    is_long_master = bool(str(agent3.video_16x9_path or "").strip()) and getattr(agent3, "video_format", "long_and_short") != "short_only"
    if intro_dur_cfg > 0.05 and is_long_master and len(agent2.scenes) >= 2:
        ins_pos = int(scene_exact_samples.get(first_scene_idx, 0))
        intro_frames = max(1, int(round(intro_dur_cfg * fps)))
        intro_samples = int(round(intro_frames * (float(_DUB_SR) / float(fps))))
        intro_pcm = np.zeros(intro_samples, dtype=np.float64)
        intro_src_candidates = [
            proj_dir / "renders" / "master_audio_16x9.wav",
            Path(str(agent3.video_16x9_path or "")),
        ]
        for src_p in intro_src_candidates:
            try:
                if not (src_p.is_file() and src_p.stat().st_size > 4096):
                    continue
                src_pcm = _read_wav_pcm_int16(src_p) if src_p.suffix.lower() == ".wav" else np.zeros(0, dtype=np.int16)
                if src_pcm.size == 0:
                    src_pcm = _decode_audio_to_pcm24k_numpy(src_p)
                seg = src_pcm[ins_pos : ins_pos + intro_samples]
                if seg.size > 0:
                    intro_pcm[: seg.size] = seg.astype(np.float64) / 32768.0
                    break
            except Exception as exc:
                logger.debug("Intro bumper audio extraction skipped from %s: %s", src_p, exc)
        intro_insert = (ins_pos, intro_pcm)
        intro_shift_sec = intro_samples / float(_DUB_SR)

    # 2. Pre-load shared continuous BGM stem ONCE into NumPy RAM (tiled smoothly to exact length!)
    bgm_path = Path(agent3.bgm_stem_path) if agent3.bgm_stem_path else (audio_dir / "topic_film_score_bgm.wav")
    bgm_full = np.zeros(total_exact_samples, dtype=np.float64)
    if bgm_path.exists() and bgm_path.stat().st_size > 1024:
        bgm_pcm = _read_wav_pcm_int16(bgm_path)
        if bgm_pcm.size == 0:
            bgm_pcm = _decode_audio_to_pcm24k_numpy(bgm_path)
        if bgm_pcm.size > 0:
            reps = (total_exact_samples + bgm_pcm.size - 1) // bgm_pcm.size
            bgm_full[:] = np.tile(bgm_pcm, reps)[:total_exact_samples].astype(np.float64) / 32768.0

    # 3. Pre-stitch shared animation-synced SFX ONCE into NumPy RAM across all scenes!
    foley_full: Optional[np.ndarray] = None
    if enable_foley_sfx and total_exact_samples > 0:
        sfx_buf = np.zeros(total_exact_samples, dtype=np.float64)
        has_any_sfx = False
        sfx_cache_dir = dub_root / "_shared_sfx"
        sfx_cache_dir.mkdir(parents=True, exist_ok=True)
        sample_cursor = 0
        for sc in agent2.scenes:
            idx = int(sc.scene_index)
            n_smp = scene_exact_samples[idx]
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
            if f_path is not None:
                f_pcm = _read_wav_pcm_int16(f_path)
                if f_pcm.size > 0:
                    take = min(n_smp, f_pcm.size)
                    f_gain = math.pow(10.0, f_db / 20.0)
                    sfx_buf[sample_cursor : sample_cursor + take] = (
                        f_pcm[:take].astype(np.float64) / 32768.0
                    ) * f_gain
                    has_any_sfx = True
            sample_cursor += n_smp
        if has_any_sfx:
            foley_full = sfx_buf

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
    manifest["total_duration_sec"] = round(cursor + intro_shift_sec, 2)
    manifest["intro_bumper_sec"] = round(intro_shift_sec, 3)

    total_langs = len(valid_codes)
    completed_cnt = 0
    skipped_cnt = 0
    pending_codes: List[str] = []

    # 4. Smart resume cache: skip already-generated valid dub packs (auto-retrying prior offline fallbacks or Indian style switches when Gemini is ready!)
    has_gemini = bool(getattr(cfg, "has_valid_gemini_key", False))
    for lcode in valid_codes:
        ex = (manifest.get("languages") or {}).get(lcode)
        ex_m4a_s = str((ex or {}).get("m4a_path") or "").strip()
        ex_srt_s = str((ex or {}).get("srt_path") or "").strip()
        ex_m4a = Path(ex_m4a_s) if ex_m4a_s else None
        ex_srt = Path(ex_srt_s) if ex_srt_s else None
        needs_retranslate = bool(has_gemini and ex and ex.get("translated_by") == "source_passthrough_offline")
        indian_style_changed = bool(
            has_gemini
            and lcode in INDIAN_DUB_LANG_CODES
            and ex
            and ex.get("indian_style", "pure_native") != indian_style
        )
        needs_intro_resync = bool(intro_insert is not None and ex and not ex.get("intro_synced"))
        if (
            skip_existing
            and not needs_retranslate
            and not indian_style_changed
            and not needs_intro_resync
            and ex
            and ex_m4a is not None
            and ex_m4a.is_file()
            and ex_m4a.stat().st_size > 2048
            and ex_srt is not None
            and ex_srt.is_file()
        ):
            if remux_regional_mp4 and master_video_p is not None and master_video_p.exists():
                ex_mp4_s = str(ex.get("remux_mp4_path") or "").strip()
                ex_mp4 = Path(ex_mp4_s) if ex_mp4_s else None
                if not (ex_mp4 is not None and ex_mp4.is_file() and ex_mp4.stat().st_size > 8192):
                    remux_out = (dub_root / lcode) / f"OMNI_DUB_{lcode}.mp4"
                    try:
                        remux_dub_onto_video(master_video_p, ex_m4a, remux_out)
                        ex["remux_mp4_path"] = str(remux_out)
                    except Exception as exc:
                        logger.warning("Regional MP4 remux skipped for cached %s: %s", lcode, exc)
            completed_cnt += 1
            skipped_cnt += 1
        else:
            pending_codes.append(lcode)

    if skipped_cnt > 0:
        _report(
            max(5, int((completed_cnt / total_langs) * 92)),
            f"Reused {skipped_cnt} cached language(s); generating {len(pending_codes)} remaining in parallel...",
        )

    def _process_one_language(lcode: str) -> Dict[str, Any]:
        lang_meta = GLOBAL_DUB_LANGUAGES[lcode]
        pre_tr = (pretranslated_by_lang or {}).get(lcode)
        if isinstance(pre_tr, dict) and pre_tr.get("scene_texts"):
            tr = dict(pre_tr)
            tr.setdefault("translated_by", "antigravity_frontier")
            tr.setdefault("title", agent1.selected_title or agent1.topic)
            tr.setdefault("description", agent1.seo_description or "")
            tr.setdefault("thumbnail_headline", agent1.thumbnail_hook_headline or "")
            tr.setdefault("thumbnail_badge", agent1.thumbnail_badge_label or "")
            tr.setdefault("indian_style", indian_style if lcode in INDIAN_DUB_LANG_CODES else "pure_native")
            tr.setdefault("short_hook", agent1.short_hook_script or "")
            # Frontier workflows return `scene_texts` keyed by string scene index -> normalize to int `scenes` map
            raw_scene_texts = pre_tr.get("scene_texts") or {}
            norm_scenes: Dict[int, str] = {}
            if isinstance(raw_scene_texts, dict):
                for k_s, v_s in raw_scene_texts.items():
                    try:
                        if str(v_s or "").strip():
                            norm_scenes[int(k_s)] = str(v_s).strip()
                    except (TypeError, ValueError):
                        continue
            elif isinstance(raw_scene_texts, list):
                for it_s in raw_scene_texts:
                    if isinstance(it_s, dict) and it_s.get("scene_index") is not None and str(it_s.get("text") or "").strip():
                        norm_scenes[int(it_s["scene_index"])] = str(it_s["text"]).strip()
            tr["scenes"] = {
                int(sc.scene_index): norm_scenes.get(int(sc.scene_index), sc.voiceover_text) for sc in agent2.scenes
            }
        else:
            tr = translate_project_for_dub_language(
            agent1,
            agent2,
            lcode,
            scene_durations=scene_durs,
            exact_chapters_text=agent3.exact_chapters_text,
            indian_style=indian_style,
            config=cfg,
        )
        lang_dir = dub_root / lcode
        lang_dir.mkdir(parents=True, exist_ok=True)

        scene_items: List[Tuple[int, str, float, int]] = []
        srt_segments: List[Tuple[float, float, str]] = []
        for sc in agent2.scenes:
            idx = int(sc.scene_index)
            tr_txt = tr["scenes"].get(idx, sc.voiceover_text)
            scene_items.append((idx, tr_txt, scene_durs[idx], scene_exact_samples[idx]))
            sh = intro_shift_sec if (intro_insert is not None and idx != first_scene_idx) else 0.0
            srt_segments.append((scene_offsets[idx] + sh, scene_offsets[idx] + sh + scene_durs[idx], tr_txt))

        voice_full, voice_eng = _batch_synthesize_language_voice_pcm(
            scene_items,
            lcode,
            lang_dir,
            offline_only=offline_tts_only,
            tts_concurrency=tts_concurrency,
        )

        m4a_path = lang_dir / f"dub_{lcode}.m4a"
        dub_dur_sec = _mix_dub_master_numpy_and_encode_m4a(
            voice_full,
            bgm_full,
            foley_full,
            m4a_path,
            duck_db=bgm_duck_db,
            insert_segment=intro_insert,
        )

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

        return {
            "lang_code": lcode,
            "youtube_code": lang_meta["youtube_code"],
            "region": lang_meta["region"],
            "label": lang_meta["label"],
            "native_name": lang_meta["native_name"],
            "title": tr["title"],
            "description": tr["description"],
            "short_hook": tr.get("short_hook", ""),
            "thumbnail_headline": tr.get("thumbnail_headline", ""),
            "thumbnail_badge": tr.get("thumbnail_badge", ""),
            "translated_by": tr["translated_by"],
            "indian_style": tr.get("indian_style", "standard"),
            "voice_engine": voice_eng,
            "duration_sec": round(dub_dur_sec, 2),
            "m4a_path": str(m4a_path),
            "srt_path": str(srt_path),
            "remux_mp4_path": remux_mp4_str,
            "intro_synced": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

    # 5. Execute pending languages concurrently (default 3 languages in parallel x 8 async TTS scenes each!)
    if pending_codes:
        workers = max(1, min(int(max_parallel_langs), len(pending_codes)))
        _report(
            max(4, int((completed_cnt / total_langs) * 90)),
            f"Translating & voicing {len(pending_codes)} language(s) in parallel ({workers}x fast workers)...",
        )
        with ThreadPoolExecutor(max_workers=workers) as lang_pool:
            fut_map = {lang_pool.submit(_process_one_language, lc): lc for lc in pending_codes}
            for fut in as_completed(fut_map):
                lc = fut_map[fut]
                entry = fut.result()
                with report_lock:
                    manifest["languages"][lc] = entry
                    manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
                    (dub_root / "dub_manifest.json").write_text(
                        json.dumps(manifest, ensure_ascii=False, indent=2),
                        encoding="utf-8",
                    )
                    completed_cnt += 1
                    pct_now = min(96, int((completed_cnt / total_langs) * 92) + 4)
                    done_lbl = GLOBAL_DUB_LANGUAGES[lc]["label"]
                    if db is not None and task_key:
                        try:
                            db.upsert_job(
                                job_id=task_key,
                                project_id=project_id,
                                job_type="multilang_dub",
                                label=f"Global Dubs ({total_langs} langs)",
                                scene_index=0,
                                status="running",
                                progress_pct=pct_now,
                                message=f"[{completed_cnt}/{total_langs}] Finished {done_lbl} (parallel fast engine)...",
                            )
                        except Exception:
                            pass

    if generate_thumbnails:
        _report(97, f"Rendering {len(valid_codes)} localized 1280×720 YouTube thumbnails ($0)...")
        generate_localized_thumbnails_for_dub_pack(
            agent1,
            agent3,
            manifest,
            valid_codes,
            force_regenerate=not skip_existing,
            indian_style=indian_style,
            config=cfg,
        )

    zip_p = build_dub_pack_zip(dub_root, manifest)
    manifest["zip_path"] = str(zip_p)
    manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
    (dub_root / "dub_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    _report(
        100,
        f"Generated {total_langs} global dub pack(s) (.m4a + .srt + localized thumbnails + metadata)!",
        status="done",
    )
    return manifest

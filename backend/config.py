"""
OMNI STUDIO — Central Configuration, Multi-Niche Visual Taxonomy & Gemini SDK Helpers
=====================================================================================
100% generic across ANY topic or niche (Education, Entertainment, Finance, AI, Gadgets,
Tech, Stories, Business, History, Health & Science, Geopolitics, Self-Improvement).

Uses official `google-genai` SDK (`from google import genai`) and Interactions API
(`client.interactions.create(...)`) with latest GA Paid Tier 1 / Ultra models.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials as GoogleUserCredentials

def _load_local_dotenv() -> None:
    """Loads `.env` via python-dotenv if installed, or via a zero-dependency parser fallback."""
    try:
        from dotenv import load_dotenv
        load_dotenv()
        return
    except Exception:
        pass
    env_path = Path(".env")
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v
    except Exception:
        pass


def sync_streamlit_secrets_to_env() -> None:
    """Copies top-level Streamlit Secrets into `os.environ` on the main thread so background worker threads always see them."""
    try:
        import streamlit as st
        if hasattr(st, "secrets"):
            for k, v in st.secrets.items():
                if isinstance(v, str) and v.strip() and k not in os.environ:
                    os.environ[k] = v.strip()
    except Exception:
        pass


_load_local_dotenv()

from google import genai

logger = logging.getLogger("omni_studio.config")

# ==============================================================================
# 1. STRICT FRONTIER MODEL LOCK — GEMINI 4 NEON (XHIGH) DEFAULT, ZERO SILENT FALLBACK
# ==============================================================================
FRONTIER_LLM_MODEL: str = "gemini-4-neon"
FRONTIER_THINKING_LEVEL: str = "xhigh"

# Selectable models for the Streamlit App's Vertex AI / Gemini API dropdown (always explicit — zero silent fallback!)
APP_SELECTABLE_LLM_MODELS: List[Dict[str, str]] = [
    {"id": "gemini-4-neon|xhigh", "model": "gemini-4-neon", "thinking_level": "xhigh", "label": "✨ Gemini 4 Neon (XHigh · Default Frontier)"},
    {"id": "gemini-4-neon|high", "model": "gemini-4-neon", "thinking_level": "high", "label": "Gemini 4 Neon (High)"},
    {"id": "gemini-4-carbon|high", "model": "gemini-4-carbon", "thinking_level": "high", "label": "Gemini 4 Carbon (High)"},
    {"id": "gemini-4-hydrogen|xhigh", "model": "gemini-4-hydrogen", "thinking_level": "xhigh", "label": "Gemini 4 Hydrogen (XHigh)"},
    {"id": "gemini-4-hydrogen|high", "model": "gemini-4-hydrogen", "thinking_level": "high", "label": "Gemini 4 Hydrogen (High)"},
    {"id": "gemini-4-argon|high", "model": "gemini-4-argon", "thinking_level": "high", "label": "Gemini 4 Argon (High)"},
    {"id": "gemini-3.8-flash|high", "model": "gemini-3.8-flash", "thinking_level": "high", "label": "Gemini 3.8 Flash (High)"},
]
_VALID_APP_LLM_MAP: Dict[str, Tuple[str, str]] = {
    row["id"]: (row["model"], row["thinking_level"]) for row in APP_SELECTABLE_LLM_MODELS
}
_ACTIVE_APP_LLM_LOCK = __import__("threading").RLock()
_ACTIVE_APP_LLM_MODEL: str = FRONTIER_LLM_MODEL
_ACTIVE_APP_LLM_THINKING: str = FRONTIER_THINKING_LEVEL


def set_active_app_llm_selection(selection_id: str) -> Tuple[str, str]:
    """Sets the user's explicit Vertex AI / Gemini model choice from the App dropdown (zero silent fallback)."""
    global _ACTIVE_APP_LLM_MODEL, _ACTIVE_APP_LLM_THINKING
    key = str(selection_id or "").strip()
    if key in _VALID_APP_LLM_MAP:
        m, th = _VALID_APP_LLM_MAP[key]
    elif "|" in key:
        m_raw, th_raw = key.split("|", 1)
        m = m_raw.strip() or FRONTIER_LLM_MODEL
        th = th_raw.strip().lower() or FRONTIER_THINKING_LEVEL
    else:
        m, th = FRONTIER_LLM_MODEL, FRONTIER_THINKING_LEVEL
    with _ACTIVE_APP_LLM_LOCK:
        _ACTIVE_APP_LLM_MODEL = m
        _ACTIVE_APP_LLM_THINKING = th
        return _ACTIVE_APP_LLM_MODEL, _ACTIVE_APP_LLM_THINKING


def get_active_app_llm_selection() -> Tuple[str, str]:
    """Returns `(model_id, thinking_level)` selected by the user (defaults to `('gemini-4-neon', 'xhigh')`)."""
    with _ACTIVE_APP_LLM_LOCK:
        return _ACTIVE_APP_LLM_MODEL, _ACTIVE_APP_LLM_THINKING


# All reasoning/scripting/fast/lite aliases permanently lock to Gemini 4 Neon (XHigh) — NO fallback models.
FLAGSHIP_REASONING_MODEL: str = FRONTIER_LLM_MODEL
SCRIPT_FRONTIER_MODEL: str = FRONTIER_LLM_MODEL
REASONING_FALLBACK_MODEL: str = FRONTIER_LLM_MODEL
FAST_AGENT_MODEL: str = FRONTIER_LLM_MODEL
LITE_AGENT_MODEL: str = FRONTIER_LLM_MODEL


class ModelUnavailableError(RuntimeError):
    """Raised when the selected locked LLM (`gemini-4-neon`, xhigh by default) is unavailable (no silent fallback)."""


class VoiceModelUnavailableError(RuntimeError):
    """Raised when the required voice TTS model (`gemini-3.8-flash-tts`) is unavailable (Edge-TTS permanently removed)."""


def get_frontier_models_chain(prefer: str = "neon") -> List[str]:
    """
    Returns strictly `[active_selected_model]` (default `gemini-4-neon`, `thinking_level='xhigh'`).
    Silent fallback to any lower or alternate LLM model is permanently disabled.
    """
    m, _th = get_active_app_llm_selection()
    return [m]


def get_fast_models_chain() -> List[str]:
    """
    Returns strictly `[active_selected_model]` (default `gemini-4-neon`, `thinking_level='xhigh'`).
    Silent fallback to Flash/Lite/Hydrogen/Argon/Carbon is permanently disabled.
    """
    m, _th = get_active_app_llm_selection()
    return [m]

IMAGE_NB3_MODEL: str = os.getenv("IMAGE_NB3_MODEL", "gemini-nano-banana-3")
IMAGE_PRO_MODEL: str = os.getenv("IMAGE_MODEL", "gemini-3-pro-image")
IMAGE_CONTINUITY_MODEL: str = os.getenv("IMAGE_CONTINUITY_MODEL", "gemini-nano-banana-2.1")
IMAGE_LITE_MODEL: str = os.getenv("IMAGE_LITE_MODEL", "gemini-3.1-flash-lite-image")

VIDEO_OMNI_MODEL: str = os.getenv("VIDEO_MODEL", "gemini-omni-1.2-flash")
# Permanently ban expensive flagship `veo-3.1-generate-001` ($0.40-$0.75/sec); cap any Veo usage to Lite ($0.03/sec)
_RAW_VEO_MODEL: str = os.getenv("VERTEX_VEO_MODEL", "veo-3.1-lite-generate-001")
VERTEX_VEO_MODEL: str = (
    "veo-3.1-lite-generate-001"
    if "veo-3.1-generate" in _RAW_VEO_MODEL and "lite" not in _RAW_VEO_MODEL
    else _RAW_VEO_MODEL
)

TTS_EXPRESSIVE_MODEL: str = os.getenv("TTS_MODEL", "gemini-3.8-flash-tts")
TRANSCRIBE_MODEL: str = os.getenv("TRANSCRIBE_MODEL", "gemini-3.5-transcribe")
MUSIC_LYRIA_MODEL: str = os.getenv("MUSIC_MODEL", "lyria-3.5")
VERTEX_LYRIA_MODEL: str = os.getenv("VERTEX_LYRIA_MODEL", "lyria-002")

# Permanent Zero-GCP & Subscription-Credit-Only Guardrails:
# 1. `ZERO_GCP_MODE=true` (default): 0 requests go to GCP/Vertex AI; 100% runs on local Google Flow + Antigravity Ultra.
# 2. `GCP_CREDIT_FREEZE_UNTIL_UTC`: Even if ZERO_GCP_MODE is turned off, blocks Vertex until Jan 3, 2027 (day after
#    the next $40 monthly Google AI Ultra credit drops on Jan 2) so $0 is billed while current Dec credits are ₹0.
# 3. `MONTHLY_GCP_HARD_CAP_USD=32.0`: Hard circuit-breaker per 2nd->2nd credit cycle ($8 safety buffer below the $40
#    monthly subscription credit) so usage automatically switches back to Zero-GCP Local Flow long before $40 is reached.
ZERO_GCP_MODE: bool = os.getenv("ZERO_GCP_MODE", "true").strip().lower() not in ("0", "false", "no")
GCP_CREDIT_FREEZE_UNTIL_UTC: str = os.getenv("GCP_CREDIT_FREEZE_UNTIL_UTC", "2027-01-03").strip()
MONTHLY_GCP_HARD_CAP_USD: float = max(1.0, min(35.0, float(os.getenv("MONTHLY_GCP_HARD_CAP_USD", "32.0") or "32.0")))
MONTHLY_CREDIT_GRANT_DAY: int = max(1, min(28, int(os.getenv("MONTHLY_CREDIT_GRANT_DAY", "2") or "2")))


def get_credit_cycle_start_utc(now_dt: Optional[Any] = None) -> str:
    """Returns `YYYY-MM-DD` start date of the active monthly Google AI Ultra credit cycle (2nd of each month)."""
    import datetime as _dt

    dt = now_dt or _dt.datetime.now(_dt.timezone.utc)
    if dt.day >= MONTHLY_CREDIT_GRANT_DAY:
        return f"{dt.year:04d}-{dt.month:02d}-{MONTHLY_CREDIT_GRANT_DAY:02d}"
    prev_m = 12 if dt.month == 1 else (dt.month - 1)
    prev_y = (dt.year - 1) if dt.month == 1 else dt.year
    return f"{prev_y:04d}-{prev_m:02d}-{MONTHLY_CREDIT_GRANT_DAY:02d}"


def get_credit_cycle_gcp_spend_usd(db_path: Optional[Path] = None) -> float:
    """Sums ALL logged paid GCP/Vertex calls in `api_spend_log` for the active 2nd->2nd subscription credit cycle."""
    import sqlite3

    p = db_path or (Path("storage") / "omni_studio.db")
    if not p.exists():
        return 0.0
    cycle_start = get_credit_cycle_start_utc()
    try:
        conn = sqlite3.connect(str(p), timeout=3.0)
        try:
            row = conn.execute(
                "SELECT COALESCE(SUM(estimated_usd), 0.0) FROM api_spend_log WHERE substr(date_utc, 1, 10) >= ?",
                (cycle_start,),
            ).fetchone()
            return round(float(row[0] if row and row[0] is not None else 0.0), 4)
        finally:
            conn.close()
    except Exception:
        return 0.0


def is_gcp_credit_circuit_breaker_tripped() -> Tuple[bool, str]:
    """Returns `(tripped, reason)` enforcing Zero-GCP mode, pre-grant freeze date, and the $32/cycle hard cap."""
    import datetime as _dt

    if ZERO_GCP_MODE:
        return True, "ZERO_GCP_MODE=true"
    today_utc = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d")
    if GCP_CREDIT_FREEZE_UNTIL_UTC and today_utc < GCP_CREDIT_FREEZE_UNTIL_UTC:
        return True, f"Frozen until {GCP_CREDIT_FREEZE_UNTIL_UTC} (waiting for next $40 monthly credit grant)"
    spent = get_credit_cycle_gcp_spend_usd()
    if spent >= MONTHLY_GCP_HARD_CAP_USD:
        return True, f"Credit-cycle spend ${spent:.2f} reached ${MONTHLY_GCP_HARD_CAP_USD:.2f} hard cap ($40 subscription protection)"
    return False, f"${spent:.2f} / ${MONTHLY_GCP_HARD_CAP_USD:.2f} cycle cap"


def get_unbilled_flow_gemini_key() -> str:
    """
    Returns an optional Free-Tier Google AI Studio key saved in `~/.flow-mcp/gemini-key` (or `GEMINI_API_KEY`)
    so local `flow-mcp` / AI Studio free tier can run with zero Cloud Billing dependency.
    """
    cand = os.getenv("GEMINI_API_KEY", "").strip()
    if not cand:
        flow_key_file = Path(os.getenv("FLOW_MCP_HOME") or (Path.home() / ".flow-mcp")).expanduser() / "gemini-key"
        if flow_key_file.exists():
            try:
                cand = flow_key_file.read_text(encoding="utf-8").strip()
            except Exception:
                cand = ""
    if (
        not cand
        or len(cand) < 20
        or cand == "your_gemini_api_key_here"
        or cand.upper().startswith(("YOUR", "PASTE", "<", "$"))
        or any(tok in cand.upper() for tok in ("_KEY", "KEY_HERE", "EXAMPLE"))
    ):
        return ""
    return cand

# Safety guard against legacy deprecated models in `.env`
_DEPRECATED_PREFIXES = ("gemini-1.5-", "gemini-2.0-", "gemini-2.5-", "gemini-3.1-flash-image")


def resolve_current_model(configured_name: str, default_name: str) -> str:
    name = (configured_name or "").strip()
    if not name or any(name.lower().startswith(p) for p in _DEPRECATED_PREFIXES):
        return default_name
    return name


def get_nano_banana_model_chain(tier: str = "highest") -> List[str]:
    """
    Returns deduplicated Nano Banana image models ordered by subscription quality:
    - `highest`: Nano Banana 3 (`gemini-nano-banana-3`) -> Nano Banana Pro (`gemini-3-pro-image`)
                 -> Nano Banana 2.1 (`gemini-nano-banana-2.1`) -> Nano Banana 2 Lite (`gemini-3.1-flash-lite-image`)
    - `pro`: Nano Banana Pro -> Nano Banana 3 -> Nano Banana 2.1 -> Nano Banana 2 Lite
    - `workhorse`: Nano Banana 2.1 -> Nano Banana 3 -> Nano Banana Pro -> Nano Banana 2 Lite
    """
    nb3_m = resolve_current_model(IMAGE_NB3_MODEL, "gemini-nano-banana-3")
    pro_m = resolve_current_model(IMAGE_PRO_MODEL, "gemini-3-pro-image")
    nb21_m = resolve_current_model(IMAGE_CONTINUITY_MODEL, "gemini-nano-banana-2.1")
    lite_m = resolve_current_model(IMAGE_LITE_MODEL, "gemini-3.1-flash-lite-image")
    t_norm = (tier or "").strip().lower()
    if t_norm == "workhorse":
        raw = [nb21_m, nb3_m, pro_m, lite_m]
    elif t_norm == "pro":
        raw = [pro_m, nb3_m, nb21_m, lite_m]
    else:
        raw = [nb3_m, pro_m, nb21_m, lite_m]
    seen: set = set()
    return [m for m in raw if m and not (m in seen or seen.add(m))]


def get_flow_nano_banana_models(tier: str = "highest") -> List[str]:
    """
    Returns Google Flow UI image model labels ordered by highest 0-credit quality.
    An empty string `""` tells Flow to omit the model selector and automatically pick
    its newest built-in Nano Banana model (guaranteed valid across Flow UI updates).
    Note: "Nano Banana Pro" was retired in Flow UI in favor of "Nano Banana 3" / "2.1".
    """
    t_norm = (tier or "").strip().lower()
    if t_norm == "workhorse":
        return ["Nano Banana 2.1", "Nano Banana 3", ""]
    if t_norm == "pro":
        return ["Nano Banana 3", "Nano Banana 2.1", ""]
    return ["Nano Banana 3", "Nano Banana 2.1", ""]


# ==============================================================================
# 2. GENERIC MULTI-NICHE VISUAL, AUDIO & GRAPHICS STYLE PROFILES
# ==============================================================================
SUPPORTED_NICHES: List[str] = [
    "Education",
    "Tutorials & How-To",
    "Finance & Investing",
    "AI & Future Tech",
    "Gadgets & Reviews",
    "Business & Startups",
    "History & Geopolitics",
    "Stories & Mysteries",
    "Horror & Supernatural",
    "Religious & Devotional",
    "Comic & Graphic Novel",
    "Entertainment & Pop Culture",
    "Science & Space",
    "Health & Psychology",
    "1920s Crime Saga (Peaky Blinders)",
    "Prison Escape Thriller (Prison Break)",
    "Medieval Dynasty & Empire",
    "Modern Heist & Underworld",
]

SUPPORTED_LANGUAGES: List[str] = [
    "Hinglish (Spirited Indian Mentor)",
    "Hindi (Expressive Storytelling)",
    "English (Global Dynamic)",
    "English (US · Tech & System Design — Fireship/ByteByteGo)",
    "English (US · Finance & Macro — Plain Bagel/Money & Macro)",
    "English (US · Science & Physics — 3Blue1Brown/Veritasium)",
    "English (US · Geopolitics & Essays — Wendover/PolyMatter)",
    "Spanish - LATAM (Español Latino)",
    "Spanish - Spain (Español)",
    "Portuguese - Brazil (Português BR)",
    "Portuguese - Europe (Português PT)",
    "French (Français Dynamique)",
    "German (Deutsch Klar)",
    "Italian (Italiano Espressivo)",
    "Tamil (தமிழ் Storytelling)",
    "Telugu (తెలుగు Storytelling)",
    "Bengali (বাংলা Storytelling)",
    "Marathi (मराठी Storytelling)",
]

SFX_AUDIO_PROFILES: Dict[str, str] = {
    "auto": "🤖 Auto-Match Scene & Topic (Default)",
    "tech_ui": "💻 Tech & System Design UI (Packet Clicks · Node Locks · Crisp Whooshes — Fireship/ByteByteGo)",
    "finance_editorial": "💼 Finance & Macro Editorial (Chart Ticks · Whiteboard Sweeps · Milestone Chimes — Plain Bagel)",
    "science_lab": "🔬 Physics & 3D Lab (Circuit Snaps · EM Field Blooms · Optics Shimmer — 3Blue1Brown/Veritasium)",
    "geo_documentary": "🗺️ Geopolitics & Map Essay (Radar Sweeps · Timeline Ticks · Dossier Transitions — Wendover)",
    "mythic_comic": "⚔️ Mythic Comic & Epic Foley (Howling Wind · Weapon Clashes · Shankh · Temple Gong · War Drums — DharmaGatha)",
}

NICHE_VISUAL_PROFILES: Dict[str, Dict[str, Any]] = {
    "Education": {
        "visual_style": (
            "Prestige theatrical science documentary aesthetic (BBC Earth & Veritasium caliber), "
            "tangible real-world physical experiments, atmospheric volumetric light beams, "
            "deep obsidian and electric cyan rim lighting, rich shallow depth of field, photorealistic cinema"
        ),
        "music_vibe": "Upbeat inquisitive electronic documentary pulse with warm arpeggio and crisp percussive drive, strictly instrumental",
        "accent_hex": "#00E5FF",
        "secondary_hex": "#FFD600",
        "badge_prefix": "EXPLAINED",
        "preferred_graphics": "manim_or_diagram",
    },
    "Tutorials & How-To": {
        "visual_style": (
            "Ultra-clean Three.js 3D instructional studio aesthetic, crisp interactive 3D diagrams, "
            "floating geometric workflow modules, glowing step-by-step callouts, technical light-grid backdrop, "
            "bright studio clarity with electric teal and cyan accents, ZERO human or Roblox presenter characters"
        ),
        "music_vibe": "Clean upbeat modern tech-explainer instrumental pulse with warm arpeggio and crisp percussive rhythm, strictly instrumental",
        "accent_hex": "#00D4AA",
        "secondary_hex": "#38BDF8",
        "badge_prefix": "3D TUTORIAL",
        "preferred_graphics": "threejs_3d",
    },
    "Finance & Investing": {
        "visual_style": (
            "Prestige financial drama visual aesthetic, sweeping twilight metropolitan "
            "skylines, gleaming glass-and-marble architectural interiors, macro brushed gold and currency textures, "
            "dramatic chiaroscuro emerald and warm tungsten lighting, rich celluloid film grade, shallow depth of field"
        ),
        "music_vibe": "High-stakes modern financial documentary score, sleek sub-bass pulse, rhythmic muted synth, energetic and authoritative, strictly instrumental",
        "accent_hex": "#00E676",
        "secondary_hex": "#FFB300",
        "badge_prefix": "MONEY TRUTH",
        "preferred_graphics": "data_chart",
    },
    "AI & Future Tech": {
        "visual_style": (
            "Theatrical neo-futuristic sci-fi cinema aesthetic, sleek obsidian "
            "research laboratories, hyper-real macro silicon wafers and fiber-optic light trails, wet rain-slicked "
            "modern highways and volumetric cyan-and-amber practical lighting, tactile physical materials and deep realism"
        ),
        "music_vibe": "Futuristic cyber-documentary synthwave with forward-driving arpeggio and subtle bass groove, strictly instrumental",
        "accent_hex": "#38BDF8",
        "secondary_hex": "#C084FC",
        "badge_prefix": "AI DEEP DIVE",
        "preferred_graphics": "data_chart",
    },
    "Gadgets & Reviews": {
        "visual_style": (
            "Ultra-premium commercial product cinema aesthetic, smooth sweeping macro close-ups, "
            "brushed titanium, anodized aluminum, and sapphire glass specular reflections on matte "
            "slate surfaces, dramatic edge rim lights, creamy shallow bokeh, crisp micro-surface detail"
        ),
        "music_vibe": "Crisp modern lo-fi tech-beat with punchy percussive rhythm and clean bassline, energetic review pace, strictly instrumental",
        "accent_hex": "#FF3D5A",
        "secondary_hex": "#00E5FF",
        "badge_prefix": "TECH BREAKDOWN",
        "preferred_graphics": "comparison_chart",
    },
    "Business & Startups": {
        "visual_style": (
            "Prestige executive documentary aesthetic, sweeping golden-hour skyscraper silhouettes, warm tungsten "
            "engineering labs and modern glass interiors, fluid forward-moving perspectives, subtle warm light flares, "
            "high-contrast cinematic tungsten-and-teal color grade"
        ),
        "music_vibe": "Driven corporate-thriller documentary pulse, crisp percussion, motivating string/synth ostinato, strictly instrumental",
        "accent_hex": "#F59E0B",
        "secondary_hex": "#10B981",
        "badge_prefix": "CASE STUDY",
        "preferred_graphics": "data_chart",
    },
    "History & Geopolitics": {
        "visual_style": (
            "Epic theatrical historical film aesthetic, sweeping mist-covered landscapes, "
            "golden-hour volumetric dust shafts, authentic weathered stone, brass, and period-accurate textures, dramatic "
            "natural torchlight and stormy twilight skies, subtle film grain and monumental scale, strictly era-authentic"
        ),
        "music_vibe": "Cinematic orchestral hybrid documentary score with deep cello pulse, subtle war-drum tension, and dramatic swells, strictly instrumental",
        "accent_hex": "#F97316",
        "secondary_hex": "#FACC15",
        "badge_prefix": "UNTOLD HISTORY",
        "preferred_graphics": "timeline_chart",
    },
    "Stories & Mysteries": {
        "visual_style": (
            "Atmospheric neo-noir thriller aesthetic, moody chiaroscuro shadow play, rain-streaked glass "
            "reflections, warm amber streetlights piercing misty midnight streets, slow hypnotic forward motion, "
            "palpable cinematic atmosphere and tension"
        ),
        "music_vibe": "Suspenseful investigative mystery score with ticking percussive motifs, deep ambient pads, and high-retention build-ups, strictly instrumental",
        "accent_hex": "#EF4444",
        "secondary_hex": "#FDE047",
        "badge_prefix": "TRUE MYSTERY",
        "preferred_graphics": "timeline_chart",
    },
    "Horror & Supernatural": {
        "visual_style": (
            "Chilling gothic supernatural horror aesthetic, moonlit fog-shrouded ancient corridors and desolate open "
            "grounds, stark chiaroscuro silhouettes, eerie cold cyan moonlight contrasting flickering warm lantern "
            "glow, creeping mist, unsettling shadows, atmospheric psychological dread, strictly PG-13 suspense"
        ),
        "music_vibe": "Eerie atmospheric horror score with deep sub-bass dread drones, tense bowed strings, sparse haunting piano, and sudden chilling swells, strictly instrumental",
        "accent_hex": "#DC2626",
        "secondary_hex": "#38BDF8",
        "badge_prefix": "DARK HORROR",
        "preferred_graphics": "timeline_chart",
    },
    "Comic & Graphic Novel": {
        "visual_style": (
            "Bold hand-inked modern graphic novel and illustrated comic book cinema aesthetic, expressive crisp black "
            "ink linework, rich cel-shaded painterly gouache colors, dynamic heroic low-angle panel staging, "
            "dramatic ink shadows and vivid kinetic motion lines, strictly textless without speech bubbles"
        ),
        "music_vibe": "High-impact graphic novel cinema orchestral-hybrid score with bold drums, soaring heroic brass, and dynamic tension swells, strictly instrumental",
        "accent_hex": "#F59E0B",
        "secondary_hex": "#EF4444",
        "badge_prefix": "MOTION COMIC",
        "preferred_graphics": "timeline_chart",
    },
    "Religious & Devotional": {
        "visual_style": (
            "Epic sacred Indian mythological theatrical film aesthetic, golden-hour ancient sandstone temple architecture, "
            "radiant divine sunbeams piercing swirling sandalwood incense, glowing brass diyas and sacred river reflections, "
            "rich saffron-gold and deep twilight indigo film color grade, majestic reverent ancient atmosphere, strictly era-authentic"
        ),
        "music_vibe": (
            "Soulful Indian devotional cinematic film score with expressive bansuri bamboo flute melody, warm "
            "meditative tanpura drone, resonant sitar and sarangi, subtle deep temple pakhawaj percussion, and "
            "sweeping reverent orchestral strings, strictly instrumental, zero vocals"
        ),
        "accent_hex": "#FF9900",
        "secondary_hex": "#FFD700",
        "badge_prefix": "DIVINE KATHA",
        "preferred_graphics": "timeline_chart",
    },
    "Entertainment & Pop Culture": {
        "visual_style": (
            "Vibrant theatrical cinema aesthetic, lush neon practical rim-lighting, fluid forward motion "
            "through atmospheric stages and rain-lit boulevards, rich magenta-and-cyan "
            "color grading, dreamy shallow bokeh, pure visual storytelling"
        ),
        "music_vibe": "High-energy modern pop-electronic instrumental groove with bouncy bassline and snappy percussion",
        "accent_hex": "#EC4899",
        "secondary_hex": "#22D3EE",
        "badge_prefix": "DEEP DIVE",
        "preferred_graphics": "comparison_chart",
    },
    "Science & Space": {
        "visual_style": (
            "Monumental cosmic cinema aesthetic, photorealistic orbital planetary vistas, dramatic solar "
            "eclipses, razor-sharp laboratory laser optics, high-speed macro physical phenomena, deep obsidian "
            "space shadows with radiant amber and sapphire light bloom"
        ),
        "music_vibe": "Awe-inspiring cosmic ambient synth inspired by Christopher Nolan and Veritasium, deep sub-bass and crystalline harmonics, strictly instrumental",
        "accent_hex": "#06B6D4",
        "secondary_hex": "#FBBF24",
        "badge_prefix": "SCIENCE 3D",
        "preferred_graphics": "manim_or_diagram",
    },
    "Health & Psychology": {
        "visual_style": (
            "Intimate prestige documentary aesthetic, warm golden-hour natural sunlight streaming through "
            "windows, poetic shallow-DOF human silhouettes and tranquil lived-in environments, luminous microscopic "
            "organic textures, serene teal and warm honey film color grade"
        ),
        "music_vibe": "Uplifting warm minimalist pulse with organic marimba/synth textures and steady engaging rhythm, strictly instrumental",
        "accent_hex": "#14B8A6",
        "secondary_hex": "#F59E0B",
        "badge_prefix": "MIND & BODY",
        "preferred_graphics": "data_chart",
    },
    "1920s Crime Saga (Peaky Blinders)": {
        "visual_style": (
            "Gritty 1920s British industrial crime drama cinema aesthetic, rain-slicked cobblestone alleys shrouded in "
            "coal smoke and cold winter fog, amber gaslight and flickering tavern lanterns, tailored period wool flat caps, "
            "three-piece tweed waistcoats, pocket watch chains, heavy wool overcoats, steel-blue and tungsten chiaroscuro, "
            "strictly 1920s era-authentic props and architecture"
        ),
        "music_vibe": "Gritty 1920s blues-rock stomp with brooding low cello, raw acoustic guitar bends, heavy boot percussion, strictly instrumental, no vocals",
        "accent_hex": "#D97706",
        "secondary_hex": "#94A3B8",
        "badge_prefix": "CRIME SAGA",
        "preferred_graphics": "timeline_chart",
    },
    "Prison Escape Thriller (Prison Break)": {
        "visual_style": (
            "High-stakes gritty prison escape thriller cinema aesthetic, towering brutalist concrete cellblocks, shadowed steel bars, "
            "rain-lashed perimeter floodlights, claustrophobic maintenance tunnels, hand-drawn structural blueprints, "
            "rugged faded utility shirts and heavy canvas jackets, icy teal and stark fluorescent rim lighting"
        ),
        "music_vibe": "Relentless prison-break thriller pulse with dark ticking percussion, sub-bass tension swells, muted electric guitar, strictly instrumental, no vocals",
        "accent_hex": "#EF4444",
        "secondary_hex": "#38BDF8",
        "badge_prefix": "BREAKOUT",
        "preferred_graphics": "timeline_chart",
    },
    "Medieval Dynasty & Empire": {
        "visual_style": (
            "Monumental medieval dark fantasy and dynastic war drama cinema aesthetic, rain-swept stone fortresses, "
            "torchlit war strategy tables with parchment maps, weathered chainmail, heavy fur-trimmed wool cloaks, "
            "overcast brooding skies, drifting hearth embers, strictly medieval era-authentic with zero modern objects"
        ),
        "music_vibe": "Brooding medieval dynastic orchestral score with solo low cello, iron war drums, solemn brass horns, strictly instrumental, no vocals",
        "accent_hex": "#B45309",
        "secondary_hex": "#E2E8F0",
        "badge_prefix": "DYNASTY",
        "preferred_graphics": "timeline_chart",
    },
    "Modern Heist & Underworld": {
        "visual_style": (
            "Sleek prestige neo-noir heist thriller aesthetic, rain-slicked midnight metropolitan streets, fortified underground "
            "bank vaults, tailored dark charcoal overcoats, sodium-amber and emerald glass reflections, tense shallow depth of field"
        ),
        "music_vibe": "Tense modern heist thriller groove with pulsing analog bass, taut muted strings, crisp rim-shot percussion, strictly instrumental, no vocals",
        "accent_hex": "#10B981",
        "secondary_hex": "#F59E0B",
        "badge_prefix": "HEIST FILES",
        "preferred_graphics": "timeline_chart",
    },
}

DEFAULT_NICHE_PROFILE: Dict[str, Any] = NICHE_VISUAL_PROFILES["AI & Future Tech"]

_TUTORIAL_NICHES = {
    "tutorials & how-to",
    "education",
    "science & space",
}
_STORY_NARRATIVE_NICHES = {
    "history & geopolitics",
    "stories & mysteries",
    "horror & supernatural",
    "religious & devotional",
    "comic & graphic novel",
    "1920s crime saga (peaky blinders)",
    "prison escape thriller (prison break)",
    "medieval dynasty & empire",
    "modern heist & underworld",
}
_STRICT_TUTORIAL_TOPIC_RE = re.compile(
    r"\b(?:tutorials?|how\s+to|step[\s-]+by[\s-]+step|walkthrough|for\s+beginners?|"
    r"beginner'?s?\s+guide|crash\s+course|full\s+course|setup\s+guide|"
    r"install(?:ation)?\s+guide|getting\s+started)\b",
    re.IGNORECASE,
)
_GENERAL_TUTORIAL_TOPIC_RE = re.compile(
    r"\b(?:(?:complete|full|ultimate|practical|quick|hands[\s-]+on)\s+guide|"
    r"masterclass|lesson\s*\d*|ncert|cbse|icse|jee|neet|class\s+(?:6|7|8|9|10|11|12)|"
    r"learn\s+[a-z0-9#+\-]+|how\s+[a-z0-9\s\-]{2,42}\s+works?|diy)\b",
    re.IGNORECASE,
)


def is_tutorial_video(niche: str = "", topic: str = "", channel_title: str = "") -> bool:
    """
    Returns True when a video is a tutorial / how-to / educational explainer that MUST
    always be rendered with the Three.js 3D engine and strictly WITHOUT any Roblox
    explainer/presenter character.
    """
    n_low = (niche or "").strip().lower()
    t_str = (topic or "").strip()
    ch_low = (channel_title or "").strip().lower()

    if n_low in _TUTORIAL_NICHES or "tutorial" in n_low or "how-to" in n_low or "how to" in n_low:
        return True
    if any(k in ch_low for k in ("topperlab", "topperslab", "tutorial", "academy")):
        return True
    if t_str and _STRICT_TUTORIAL_TOPIC_RE.search(t_str):
        return True
    if n_low not in _STORY_NARRATIVE_NICHES and t_str and _GENERAL_TUTORIAL_TOPIC_RE.search(t_str):
        return True
    return False

# Curated Theatrical Look Presets (ZERO physical camera brand/rig names so video models NEVER draw cameras on screen!)
CINEMA_STYLE_PRESETS: Dict[str, Dict[str, str]] = {
    "🎬 Hollywood IMAX Documentary (Default)": {
        "camera_rig": "Widescreen theatrical feature-film aesthetic with razor-sharp detail, subtle organic film grain, and natural shallow depth of field",
        "lighting_signature": "Motivated volumetric key light, crisp rim backlighting, specular wet/metallic reflections, atmospheric depth haze",
        "color_grade": "Rich theatrical teal-and-amber dynamic range, deep velvety shadows, luminous highlights",
        "motion_feel": "Silky smooth gliding perspective with natural physical motion and zero jitter",
    },
    "🚀 Sci-Fi Cyberpunk Feature (Blade Runner)": {
        "camera_rig": "Widescreen neo-noir sci-fi film aesthetic with subtle horizontal light flares, shallow depth of field, and atmospheric realism",
        "lighting_signature": "Rain-soaked neon cyan and sodium-amber reflections, dense volumetric fog beams, high-contrast silhouette lighting",
        "color_grade": "Moody neo-futuristic obsidian, electric cyan, and molten amber theatrical color grade",
        "motion_feel": "Gliding low-angle forward perspective and sweeping nocturnal aerial views through mist",
    },
    "🎞️ 35mm Prestige Drama (Christopher Nolan)": {
        "camera_rig": "Classic theatrical celluloid drama aesthetic with authentic organic film texture, natural clarity, and deep tonal range",
        "lighting_signature": "Natural golden-hour shafts, dramatic overcast skies, authentic warm practical firelight or lamps, chiaroscuro contrast",
        "color_grade": "Timeless theatrical film grade with warm natural skin tones, earthy highlights, and deep ink shadows",
        "motion_feel": "Deliberate grounded slow push-ins, sweeping wide arcs, and monumental establishing views",
    },
    "💎 Commercial Studio Luxury (Apple Keynote)": {
        "camera_rig": "Ultra-clean luxury commercial film aesthetic with surgical focus clarity, silky smooth micro-glides, and tactile surfaces",
        "lighting_signature": "Sculpted soft rim lights, flawless specular highlights across glass, metal, and brushed surfaces",
        "color_grade": "Ultra-clean obsidian matte blacks, crisp neutral whites, and surgical jewel-tone accent light",
        "motion_feel": "Precision smooth micro-glides and fluid circular product reveals with zero shake",
    },
    "🌌 Epic Cosmic & Nature (Interstellar / BBC)": {
        "camera_rig": "Large-format theatrical epic film aesthetic with breathtaking scale and crisp foreground-to-horizon depth",
        "lighting_signature": "Radiant golden god-rays, dramatic rim eclipses, shimmering particulate dust and natural light refraction",
        "color_grade": "Awe-inspiring deep indigo shadows, luminous solar gold highlights, expansive theatrical contrast",
        "motion_feel": "Majestic weightless drifting views, soaring aerial sweeps, and graceful slow-motion physics",
    },
    "🎩 Gritty 1920s Noir Crime (Peaky Blinders)": {
        "camera_rig": "Anamorphic 1920s period crime film aesthetic with coarse organic grain, weathered wet textures, and deep atmospheric smoke",
        "lighting_signature": "Flickering amber gaslight, furnace glow through coal soot, stark window shafts cutting dusty cigar smoke",
        "color_grade": "Muted steel-slate blues, warm tobacco amber skin tones, crushed soot-black shadows",
        "motion_feel": "Steely deliberate low-angle slow-motion struts and smoky atmospheric tracking sweeps",
    },
    "⛓️ High-Stakes Prison Thriller (Prison Break)": {
        "camera_rig": "Taut high-contrast thriller film aesthetic with tight claustrophobic framing and razor-sharp gritty texture",
        "lighting_signature": "Harsh overhead prison corridor fluorescents, sweeping night searchlight beams, cold metallic steel reflections",
        "color_grade": "Desaturated concrete steel-teal, stark chalky highlights, brooding thriller contrast",
        "motion_feel": "Urgent tight tracking turns, tense overhead blueprint reveals, and high-pressure close perspectives",
    },
    "🎨 Graphic Novel & Comic Art (Universal — Auto-Matched to Any Genre)": {
        "camera_rig": "Hand-inked prestige graphic novel & illustrated comic book art style automatically tailored to the story's genre (mythic epic, dark horror, noir crime, sci-fi cyberpunk, or historical), bold crisp black ink linework, rich cel-shaded painterly coloring, dynamic comic-panel staging, zero speech bubbles",
        "lighting_signature": "Dramatic graphic-novel chiaroscuro ink shadows, vivid motivated rim lighting, atmospheric mist/embers, subtle kinetic ink speed-lines",
        "color_grade": "Rich genre-authentic comic book palette with crisp deep ink shadows, bold highlights, and tactile illustrated texture",
        "motion_feel": "Punchy motion-comic panel zooms, layered parallax glides, and dramatic impact reveals",
    },
    "🎨 Indian Mythic Comic & Graphic Novel (DharmaGatha · Amar Chitra Katha)": {
        "camera_rig": "Modern collector-edition hand-inked Indian mythological graphic novel and comic art aesthetic (clean Amar Chitra Katha meets airy painterly gouache), bold crisp black ink linework, expressive cel-shading, dynamic heroic panel composition, zero speech bubbles",
        "lighting_signature": "Light airy natural daylight illumination with cool ivory-white marble bounce, crisp pale cerulean sky-blue ambient light, gentle warm rim highlights ONLY on crowns and jewelry, zero yellow/ochre haze or sepia fog",
        "color_grade": "Clean lighter mythic palette: cool ivory sandstone, pale cerulean sky blue, crisp cloud white, natural peach-wheatish skin tones, fresh teal and royal indigo fabrics, emerald accents, and restrained brushed gold (STRICTLY NO heavy yellow, mustard, or amber wash)",
        "motion_feel": "Punchy motion-comic panel glides, dramatic heroic zoom-ins, layered parallax pushes, and mythic reveal beats",
    },
    "🕯️ Dark Horror & Noir Comic (Junji Ito / Hellboy Graphic Novel)": {
        "camera_rig": "Dark gothic horror and noir graphic novel illustration (Hellboy meets Vertigo & Junji Ito dense ink crosshatching), heavy obsidian ink shadows, stark eerie high-contrast framing, unsettling supernatural silhouettes, zero speech bubbles",
        "lighting_signature": "Cold pale moonlight piercing swirling fog, flickering amber lantern glow in pitch-black ink shadow, eerie blood-crimson & sickly-teal rim highlights",
        "color_grade": "Deep abyssal ink blacks, pale ghostly moonlight slate, blood crimson accents, desaturated haunted parchment texture",
        "motion_feel": "Creeping slow zoom-ins, tense ominous panel pushes, and chilling reveal beats",
    },
    "🎌 2D Action Anime Series (Avatar / Studio Cel-Shaded)": {
        "camera_rig": "High-budget 2D hand-drawn cel-shaded action anime television series aesthetic (Avatar: The Last Airbender meets Studio Mir & Ghibli painterly gouache backgrounds), crisp clean thin dark ink outlines, vibrant flat two-tone cel shading, expressive anime character acting, dynamic elemental VFX, zero speech bubbles",
        "lighting_signature": "Crisp directional anime cel rim-lights, luminous golden-hour sunlight shafts across painterly watercolor-gouache skies, glowing kinetic elemental energy trails and dust swirls",
        "color_grade": "Rich luminous cel-shaded palette with clean teal shadows, sunlit ochre and warm vermilion highlights, crisp theatrical anime contrast",
        "motion_feel": "Fluid anime action staging, kinetic swooping arcs, expressive character close-ups, and sweeping establishing pans",
    },
    "🧸 3D Stylized Cartoon Film (Pixar / Little Krishna CGI)": {
        "camera_rig": "Feature-film stylized 3D CGI animated cartoon aesthetic (Pixar meets DreamWorks and Reliance Little Krishna 4K CGI), expressive stylized proportions, large glossy luminous eyes, soft subsurface skin shading, richly sculpted hair and tactile fabrics, lush vibrant 3D environments, zero speech bubbles",
        "lighting_signature": "Warm sunlit global illumination, soft golden volumetric forest/palace sunbeams, delicate specular highlights in eyes and jewelry, velvety cinematic 3D depth of field",
        "color_grade": "Joyful theatrical 3D animated film color palette with vibrant emerald greens, warm sunlit gold, sapphire skies, and velvety shadow depth",
        "motion_feel": "Playful expressive 3D feature-animation staging, smooth sweeping crane reveals, and lively character acting",
    },
}

DEFAULT_CINEMA_PRESET: str = "🎬 Hollywood IMAX Documentary (Default)"
UNIVERSAL_COMIC_PRESET: str = "🎨 Graphic Novel & Comic Art (Universal — Auto-Matched to Any Genre)"
DHARMAGATHA_COMIC_PRESET: str = "🎨 Indian Mythic Comic & Graphic Novel (DharmaGatha · Amar Chitra Katha)"
HORROR_COMIC_PRESET: str = "🕯️ Dark Horror & Noir Comic (Junji Ito / Hellboy Graphic Novel)"
ANIME_2D_PRESET: str = "🎌 2D Action Anime Series (Avatar / Studio Cel-Shaded)"
CARTOON_3D_PRESET: str = "🧸 3D Stylized Cartoon Film (Pixar / Little Krishna CGI)"


def is_comic_visual_preset(cinema_preset: Optional[str]) -> bool:
    low = (cinema_preset or "").strip().lower()
    return any(tok in low for tok in ("comic", "graphic novel", "amar chitra", "dharmagatha", "illustrated", "hellboy", "junji"))


def is_anime_2d_preset(cinema_preset: Optional[str]) -> bool:
    low = (cinema_preset or "").strip().lower()
    return any(tok in low for tok in ("2d action anime", "cel-shaded", "avatar / studio", "anime series"))


def is_3d_cartoon_preset(cinema_preset: Optional[str]) -> bool:
    low = (cinema_preset or "").strip().lower()
    return any(tok in low for tok in ("3d stylized cartoon", "pixar", "little krishna", "3d cgi"))


def is_stylized_animation_preset(cinema_preset: Optional[str]) -> bool:
    return is_comic_visual_preset(cinema_preset) or is_anime_2d_preset(cinema_preset) or is_3d_cartoon_preset(cinema_preset)


def is_character_cast_channel(
    channel_title: str = "",
    niche: str = "",
    cinema_preset: str = "",
) -> bool:
    """
    Single source of truth for multi-character voice casting, Character Lock portraits,
    and comic-style dialogue speech bubbles.
    Returns True for DharmaGatha AND ANY existing or future channel that uses a comic /
    stylized storytelling visual preset (`is_stylized_animation_preset`) or comic/mythic niche.
    Returns False for all US explainer channels (THE CORE ARC, MacroCurve Finance, VectorLab 3D,
    Meridian Brief, etc.) when using non-comic presets — keeping them strictly Narrator-only.
    """
    if cinema_preset and is_stylized_animation_preset(cinema_preset):
        return True
    t_low = (channel_title or "").strip().lower()
    if any(k in t_low for k in ("dharmagatha", "dharma", "comic", "graphic novel")):
        return True
    n_low = (niche or "").strip().lower()
    if any(k in n_low for k in ("mytholog", "devotional", "sanatan", "mahabharat", "ramayan", "comic", "graphic novel", "storytelling comic")):
        return True
    if any(
        k in t_low
        for k in ("corearc", "core arc", "macrocurve", "macro curve", "trading titans", "vectorlab", "vector lab", "topperslab", "topperlab", "meridian", "brief")
    ):
        return False
    return False


def get_comic_style_profile(cinema_preset: Optional[str], niche: str = "") -> Dict[str, str]:
    """
    Returns genre-authentic stylized illustration/animation art direction, color palette, portrait styling,
    and border hex color for Graphic Novel/Comic, 2D Action Anime (Avatar), and 3D Stylized Cartoon (Pixar/Little Krishna).
    """
    p_low = (cinema_preset or "").strip().lower()
    n_low = (niche or "").strip().lower()

    if is_3d_cartoon_preset(cinema_preset):
        return {
            "style_name": "Feature-Film 3D Stylized CGI Animated Cartoon (Pixar / Little Krishna 4K CGI)",
            "art_direction": (
                "High-end 3D stylized CGI animated movie frame with expressive stylized proportions, glossy luminous eyes, "
                "soft subsurface skin shading, sculpted stylized hair, detailed tactile fabrics, and sunlit lush 3D scenery (NO 2D comic outlines)"
            ),
            "palette": "vibrant sunlit emerald, warm golden rim light, sapphire sky, rich crimson and peacock accents, soft 3D global illumination",
            "border_hex": "0x38BDF8",
            "portrait_bg": "clean softly lit warm studio-gradient 3D backdrop",
        }
    if is_anime_2d_preset(cinema_preset):
        return {
            "style_name": "2D Cel-Shaded Action Anime Series (Avatar: The Last Airbender / Studio Mir)",
            "art_direction": (
                "Clean 2D hand-drawn cel-shaded TV anime animation frame with crisp thin dark ink linework, flat vibrant "
                "two-tone cel shadows, expressive anime eyes and facial acting, and lush hand-painted watercolor-gouache backgrounds"
            ),
            "palette": "crisp sunlit ochre, vibrant saffron-vermilion, cool atmospheric teal shadows, and glowing elemental highlights",
            "border_hex": "0x38BDF8",
            "portrait_bg": "clean flat soft-parchment 2D anime character-sheet backdrop",
        }

    if any(k in p_low for k in ("horror", "hellboy", "junji", "noir")) or any(
        k in n_low for k in ("horror", "supernatural", "mysteries", "mystery")
    ):
        return {
            "style_name": "Dark Gothic Horror & Suspense Graphic Novel (Hellboy / Vertigo / Junji Ito ink style)",
            "art_direction": (
                "Hand-inked dark gothic horror graphic novel illustration with heavy obsidian ink shadows, "
                "dense atmospheric crosshatching, eerie moonlit fog, unsettling silhouettes, and dramatic high-contrast coloring"
            ),
            "palette": "deep abyssal ink black, cold moonlight slate-teal, flickering lantern amber, and stark crimson highlights",
            "border_hex": "0xDC2626",
            "portrait_bg": "plain dark charcoal-slate ink backdrop",
        }
    if any(k in p_low for k in ("dharmagatha", "amar chitra", "indian mythic")) or any(
        k in n_low for k in ("religious", "devotional", "myth")
    ):
        return {
            "style_name": "Indian Mythological Graphic Novel (Light Airy Modern Amar Chitra Katha)",
            "art_direction": (
                "Hand-inked modern Indian mythological comic book & graphic novel illustration with crisp clean black ink linework, "
                "light airy cel-shaded watercolor-gouache coloring, cool ivory marble and pale sky-blue daylight ambiance, natural skin tones, "
                "and heroic mythic proportions (NO heavy yellow/ochre/sepia tint)"
            ),
            "palette": "cool ivory sandstone, pale cerulean sky blue, crisp cloud white, natural wheatish-peach skin tones, fresh teal, royal indigo, emerald foliage, and restrained brushed gold ONLY on jewelry/crowns (NO mustard or amber wash)",
            "border_hex": "0xF59E0B",
            "portrait_bg": "clean light cool-ivory neutral studio backdrop",
        }
    if any(k in n_low for k in ("crime", "peaky", "prison", "heist", "underworld")):
        return {
            "style_name": "Gritty Neo-Noir Graphic Novel (Sin City / European Crime Comic)",
            "art_direction": (
                "Gritty noir graphic novel illustration with razor-sharp high-contrast black ink shadows, "
                "rain-slicked crosshatched textures, moody cigarette-smoke atmosphere, and selective amber/crimson accents"
            ),
            "palette": "crushed soot-black ink, rainy steel blue-grey, tungsten gaslight amber, and selective crimson highlights",
            "border_hex": "0xD97706",
            "portrait_bg": "plain dark weathered slate backdrop",
        }
    if any(k in n_low for k in ("ai", "tech", "science", "space", "gadget")):
        return {
            "style_name": "Sci-Fi Graphic Novel & Cyberpunk Comic (Moebius / Akira illustrated style)",
            "art_direction": (
                "Ultra-crisp futuristic graphic novel illustration (Moebius meets Akira detailed ink linework), "
                "luminous cel-shaded reflections, intricate sci-fi machinery, and bold glowing rim lighting"
            ),
            "palette": "deep obsidian space navy, electric cyan, molten amber, and vibrant neon magenta highlights",
            "border_hex": "0x38BDF8",
            "portrait_bg": "plain sleek obsidian-navy backdrop",
        }
    if any(k in n_low for k in ("history", "geopolitics", "medieval", "dynasty")):
        return {
            "style_name": "Epic Historical Graphic Novel (Bandes Dessinées / Painterly Ink Comic)",
            "art_direction": (
                "Sweeping historical graphic novel illustration with expressive hand-drawn black ink contours, "
                "rich painterly watercolor-gouache textures, period-authentic armor and architecture, and monumental framing"
            ),
            "palette": "warm weathered bronze, burnt sienna, deep slate twilight, torchlight amber, and rich parchment gold",
            "border_hex": "0xEA580C",
            "portrait_bg": "plain warm parchment-umber backdrop",
        }
    return {
        "style_name": "Modern Prestige Motion-Comic & Graphic Novel (Bold Ink & Vibrant Cel-Shading)",
        "art_direction": (
            "Bold hand-inked modern graphic novel & prestige comic book illustration with crisp black ink outlines, "
            "expressive cel-shaded painterly lighting, dynamic cinematic panel composition, and vivid color depth"
        ),
        "palette": "vibrant cinematic saffron amber, deep cobalt shadow, crisp highlights, and bold comic ink contrast",
        "border_hex": "0xF59E0B",
        "portrait_bg": "plain clean neutral dark-slate backdrop",
    }


def is_dharmagatha_channel(channel_title: str = "", niche: str = "") -> bool:
    ch = (channel_title or "").strip().lower()
    return any(tok in ch for tok in ("dharmagatha", "dharma gatha", "धर्मगाथा", "katha", "bhakti", "sanatan"))

# Dedicated Selectable Background Music / Film Score Styles (powered by Vertex AI `lyria-002` + Custom Upload)
BGM_SCORE_PRESETS: Dict[str, str] = {
    "🤖 Auto-Match Topic & Niche (Smart AI Composer)": "",
    "🪔 Indian Devotional & Bhakti (Bansuri Flute, Tanpura, Sitar & Strings)": (
        "Soulful Indian devotional cinematic orchestral score at 74 BPM, expressive bansuri bamboo flute leading a "
        "reverent melody over a warm meditative tanpura drone, delicate sitar and sarangi harmonies, soft deep temple "
        "pakhawaj rhythm, and sweeping emotional strings, majestic bhakti atmosphere, strictly instrumental, no vocals"
    ),
    "⚔️ Epic Mythological & Mahabharata War (Shankh, Pakhawaj, Taiko & Brass)": (
        "Intense epic Indian cinematic war-drum action score at 122 BPM in D minor, thunderous dhol and taiko "
        "tribal battle drums, deep punchy sub-bass kicks, crisp wooden rim clicks, resonant metallic battle hits, "
        "haunting high-register overtone flute motif and dramatic cinematic tension, strictly instrumental, no vocals"
    ),
    "🌿 Calm Spiritual Meditation & Healing (Soft Flute, Singing Bowls & Pads)": (
        "Serene spiritual meditation soundtrack at 62 BPM, airy gentle bansuri flute phrases, warm crystalline Tibetan "
        "singing bowl resonance, lush ethereal ambient string pads, deeply peaceful and uplifting temple morning mood, "
        "strictly instrumental, no vocals"
    ),
    "🎻 Hollywood Hans Zimmer Epic (Deep Cello, Brass Swells & Percussion)": (
        "Monumental Hollywood IMAX film score inspired by Hans Zimmer at 86 BPM, urgent deep cello ostinato, warm "
        "French horn brass swells, pulsing orchestral percussion, soaring emotional string crescendos, rich theatrical "
        "dynamic range, strictly instrumental, no vocals"
    ),
    "🕵️ Suspense & Dark Mystery (Ticking Pulse, Sub-Bass & Tense Strings)": (
        "Gripping investigative thriller documentary score at 96 BPM, crisp subtle clockwork ticking percussion, "
        "deep atmospheric sub-bass pulse, tense muted cello and dark piano motifs building continuous curiosity, "
        "strictly instrumental, no vocals"
    ),
    "👻 Dark Horror & Supernatural Dread (Deep Drone, Eerie Strings & Heartbeat)": (
        "Chilling dark horror cinema soundtrack at 72 BPM, deep brooding sub-bass dread drone, unsettling bowed "
        "high violin harmonics, slow tense heartbeat percussion, sparse haunting minor piano notes, "
        "eerie supernatural suspense atmosphere, strictly instrumental, no vocals"
    ),
    "💻 Crisp Tech & System Design Lo-Fi Pulse (ByteByteGo / Fireship Style)": (
        "High-energy upbeat stomp-and-clap rhythmic groove at 120 BPM in E major, bright uplifting modern pulse, "
        "deep punchy stomping kick drum, tight acoustic snare, layered syncopated handclaps, crisp tambourine accents, "
        "clean groovy electric bass riff and confident sunny commercial presentation swagger, upbeat and driving, strictly instrumental, no vocals"
    ),
    "🔬 Curious Science & Piano Wonder (3Blue1Brown / Veritasium Style)": (
        "Playful, clever, lighthearted instrumental groove at 116 BPM in C major, bright sparkling glockenspiel "
        "and celesta ostinato, clean syncopated funk rhythm guitar chops, bouncy walking electric bassline, "
        "crisp hand claps, finger snaps, tight acoustic drums and subtle witty string accents, strictly instrumental, no vocals"
    ),
    "🗺️ Geopolitics & Business Essay (Wendover / PolyMatter Editorial Pulse)": (
        "Bright, engaging modern documentary editorial groove at 108 BPM in G major, warm marimba and acoustic piano "
        "pulse, crisp light percussion, pleasant uplifting string swells, sleek analog synth warmth and confident "
        "global curiosity momentum, strictly instrumental, no vocals"
    ),
    "🚀 Sci-Fi & Future Tech (Blade Runner Synth, Arpeggio & Deep Bass)": (
        "Bright, inspiring futuristic innovation soundtrack at 114 BPM, radiant major-key warm analog synth pads, "
        "uplifting crystalline arpeggios, crisp upbeat modern pulse, optimistic forward-looking atmosphere, strictly instrumental, no vocals"
    ),
    "💼 Executive Finance & Documentary (Sleek Piano, Strings & Modern Pulse)": (
        "Upbeat, pleasant modern financial editorial theme at 118 BPM in D major, bright warm grand piano chords, "
        "confident four-on-the-floor light groove, crisp claps, uplifting pluck synths, clean walking bassline "
        "and sunny optimistic wealth-building energy, strictly instrumental, no vocals"
    ),
    "🎩 1920s Gritty Crime & Noir Blues (Dark Guitar, Low Cello & Stomp)": (
        "Brooding 1920s industrial gang crime drama score at 82 BPM, gravelly dark baritone guitar riff, deep resonant "
        "solo cello drone, heavy rhythmic stomp percussion, smoky vintage noir atmosphere, strictly instrumental, no vocals"
    ),
    "⛓️ High-Stakes Prison Escape Tension (Sub-Bass Pulse, Ticks & Dark Strings)": (
        "Relentless prison breakout thriller score at 112 BPM, taut metallic clockwork ticks, deep sub-bass heartbeat pulse, "
        "urgent staccato low strings, dark atmospheric tension swells, strictly instrumental, no vocals"
    ),
    "🎵 Upload My Own Custom BGM Track (.mp3 / .wav)": "__CUSTOM_UPLOAD__",
}

DEFAULT_BGM_PRESET: str = "🤖 Auto-Match Topic & Niche (Smart AI Composer)"


def get_bgm_preset_prompt(preset_name: Optional[str]) -> str:
    if preset_name and preset_name in BGM_SCORE_PRESETS:
        return BGM_SCORE_PRESETS[preset_name]
    return ""


_DEVOTIONAL_GENTLE_TOPIC_TOKENS = (
    "bal krishna", "baal krishna", "bal shri krishna", "makhan", "vrindavan", "gokul",
    "yashoda", "radha", "bansuri", "leela", "bhakti", "chalisa", "aarti", "stotra",
    "meditation", "dhyan", "shanti", "govardhan", "damodar", "sudama", "sabari", "shabari",
    "बाल कृष्ण", "बाल श्रीकृष्ण", "माखन", "वृंदावन", "गोकुल", "यशोदा", "राधा", "लीला",
    "भक्ति", "चालीसा", "आरती", "ध्यान", "सुदामा", "कान्हा",
)
_WAR_BATTLE_TOPIC_TOKENS = (
    "war", "yudh", "yuddha", "kurukshetra", "battle", "vadh", "sangram", "pralay",
    "tandav", "chakravyuh", "mahabharat war", "brahmastra", "kansa vadh", "ravan vadh",
    "युद्ध", "कुरुक्षेत्र", "वध", "संग्राम", "चक्रव्यूह", "ब्रह्मास्त्र", "तांडव",
)


def resolve_topic_aware_bgm_preset(
    topic: str,
    bgm_preset: Optional[str],
    *,
    channel_title: str = "",
    niche: str = "",
) -> str:
    """
    Auto-matches BGM mood on DharmaGatha / Religious & Devotional videos so sweet devotional,
    childhood-leela, or bhakti stories use soulful Bansuri Flute & Strings instead of war drums,
    while Kurukshetra / battle stories keep Epic Mythological War percussion.
    """
    cur = (bgm_preset or "").strip() or DEFAULT_BGM_PRESET
    if cur == "__CUSTOM_UPLOAD__":
        return cur
    is_mythic = is_dharmagatha_channel(channel_title, niche) or any(
        k in (niche or "").lower() for k in ("religious", "devotional", "myth")
    )
    if not is_mythic:
        return cur
    war_key = "⚔️ Epic Mythological & Mahabharata War (Shankh, Pakhawaj, Taiko & Brass)"
    dev_key = "🪔 Indian Devotional & Bhakti (Bansuri Flute, Tanpura, Sitar & Strings)"
    if cur not in (war_key, DEFAULT_BGM_PRESET, ""):
        return cur
    t_low = (topic or "").strip().lower()
    has_devotional = any(tok in t_low for tok in _DEVOTIONAL_GENTLE_TOPIC_TOKENS)
    has_war = any(tok in t_low for tok in _WAR_BATTLE_TOPIC_TOKENS)
    if has_devotional and not has_war:
        return dev_key
    if has_war:
        return war_key
    return cur or dev_key

# Rotating 8-shot theatrical framing grammar (strictly pure viewpoint motion — ZERO physical camera hardware terms!)
CINEMATIC_SHOT_CHOREOGRAPHY: List[Dict[str, str]] = [
    {
        "shot_type": "Sweeping Wide Establishing",
        "camera_move": "Smooth high sweeping aerial view gliding gently forward into the scene, expansive wide vista with layered foreground-to-horizon depth",
        "lighting": "Dramatic golden-hour or twilight volumetric light rays cutting through fine mist with crisp rim highlights",
    },
    {
        "shot_type": "Low-Angle Hero Tracking",
        "camera_move": "Dynamic low-angle forward-moving view gliding alongside the main subject at heroic eye-level with natural background motion blur",
        "lighting": "High-contrast motivated side lighting with gleaming natural reflections and rich theatrical shadows",
    },
    {
        "shot_type": "Intimate Macro Detail",
        "camera_move": "Ultra-smooth close-up view slowly gliding closer with razor-sharp focus and creamy blurred background revealing intricate physical textures",
        "lighting": "Sculpted precision rim backlighting catching micro-particles, specular edges, and subtle light bloom",
    },
    {
        "shot_type": "Smooth Circular Orbital Arc",
        "camera_move": "Fluid graceful 180-degree circular arc orbiting smoothly around the central subject, creating rich parallax across background depth layers",
        "lighting": "Atmospheric chiaroscuro key light with luminous practical accents and creamy out-of-focus background glow",
    },
    {
        "shot_type": "High Bird's-Eye Overhead Reveal",
        "camera_move": "Majestic top-down overhead view rising slowly upward to gradually reveal grand architectural, geographic, or natural scale",
        "lighting": "Crisp directional raking light casting long dramatic shadows across the scene below",
    },
    {
        "shot_type": "Graceful Slow-Motion Close-Up",
        "camera_move": "Silky slow-motion medium close-up capturing lifelike physical detail (floating embers, water droplets, wind-blown fabric, or dust motes)",
        "lighting": "Dramatic split-tone warm amber and twilight rim illumination carving crisp depth out of soft atmospheric haze",
    },
    {
        "shot_type": "Foreground Parallax Reveal",
        "camera_move": "Gentle sideways gliding view passing softly blurred foreground pillars, foliage, or architecture to unveil the focal subject cleanly",
        "lighting": "Warm interior firelight or lamp glow contrasting cool twilight atmosphere through soft mist",
    },
    {
        "shot_type": "Monumental Pull-Back Horizon Finale",
        "camera_move": "Expansive high pull-back smoothly rising away from the subject toward a glowing scenic horizon for a serene dramatic closure",
        "lighting": "Radiant horizon backlight, atmospheric golden bloom, deep theatrical contrast, timeless filmic finish",
    },
]

# Global strict language & anti-hallucination guard applied to EVERY video & image generation call
STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE: str = (
    "STRICT VISUAL LANGUAGE RULE: NEVER render any Chinese, Mandarin, Kanji, Japanese, Korean, "
    "Cyrillic, Arabic, or garbled gibberish characters anywhere on vehicles, windshields, license plates, "
    "screens, billboards, signs, HUDs, or objects. Prefer completely textless photorealistic cinema; "
    "if any real-world label or HUD text is shown, it MUST be ONLY clean, accurately spelled standard English."
)

STRICT_PHYSICAL_REALISM_AND_NO_CAMERA_RULE: str = (
    "ZERO CAMERAS & PHYSICAL REALISM RULE: NEVER show any video camera, film camera, DSLR, tripod, lens, "
    "gimbal, microphone, lighting rig, film crew, smartphone, or modern anachronistic object anywhere in the frame. "
    "Maintain 100% realistic human and animal anatomy and natural physical laws (no surreal or misplaced liquids/limbs)."
)

NEGATIVE_PROMPT_BLACKLIST: str = (
    "NEGATIVE PROMPT BLACKLIST: Video camera, film camera, modern filming gear, camera crew, tripod, film crew, "
    "boom mic, studio lights, modern tech, lens, wires, production rigs, contemporary materials, plastic, "
    "fantastical artificial glow, surreal distortions, mutant animals, unnatural liquid from mouth, deformed anatomy, "
    "morphing faces, floating text, Chinese or foreign letters, watermarks."
)

VEO_STRICT_NEGATIVE_PROMPT: str = (
    "video camera, film camera, modern filming gear, camera crew, tripod, film crew, boom microphone, studio lights, "
    "modern tech, camera lens, wires, production rigs, DSLR, gimbal, Steadicam, drone, film crane, behind the scenes, "
    "contemporary materials, plastic, artificial glow, surreal distortions, mutant animals, unnatural liquid from mouth, "
    "deformed anatomy, extra limbs, morphing faces, "
    "Chinese text, Mandarin characters, Hanzi, Kanji, Japanese text, Korean Hangul, Cyrillic text, "
    "gibberish letters, garbled text, distorted license plates, watermarks, floating subtitles, text overlays, "
    "PowerPoint slides, flat 2D clipart, infographic bar charts, wireframe grid floor, neon grid clipart, "
    "cheesy plastic CGI, UI dashboard panels, split screen collage, abrupt jump cuts, blurry low resolution"
)


def get_cinema_preset(preset_name: Optional[str] = None) -> Dict[str, str]:
    if preset_name and preset_name in CINEMA_STYLE_PRESETS:
        return CINEMA_STYLE_PRESETS[preset_name]
    return CINEMA_STYLE_PRESETS[DEFAULT_CINEMA_PRESET]


FLOW_SANITIZER_VERSION: str = "pg13-safe-v5"


def sanitize_policy_safe_visual_text(text: str) -> str:
    """
    Translates graphic gore, open-wound, blood, self-harm, or extreme-violence phrasing
    into 100% policy-safe PG-13 theatrical/mythological visual cinematography so Google Flow
    (Nano Banana Pro / Veo 3.1), Vertex Veo, and Gemini Omni never trigger 'harmful content'
    safety rejections while preserving full dramatic & mythological authenticity.
    """
    s = (text or "").strip()
    if not s:
        return s
    safe_replacements = [
        # Forehead wound / gem extraction (common in Ashwatthama / Mahabharata stories)
        (r"\b(?:deep\s+)?raw\s+crimson\s+(?:hollowed\s+|gem-socket\s+)?wound(?:\s+on\s+(?:his\s+|her\s+)?center-forehead)?\b",
         "faint crimson vermilion tilak mark and subtle weathered indentation on center-forehead"),
        (r"\b(?:his|her|their)\s+center-forehead\s+wound\b", "his weathered center-forehead tilak mark"),
        (r"\bcenter-forehead\s+wound\b", "weathered center-forehead tilak mark"),
        (r"\b(?:open|bleeding|festering|oozing|gory|gaping|hollowed|raw)\s+wounds?\b", "subtle weathered ancient mark"),
        (r"\bwounds?\b", "weathered mark"),
        (r"\btrembling\s+blood[-\s]?stained\s+fingers\b", "trembling dust-weathered hands"),
        (r"\bblood[-\s]?stained\b", "dust-weathered"),
        (r"\bblood[-\s]?soaked\b", "ash-dusted"),
        (r"\b(?:drenched|covered|dripping)\s+(?:in|with)\s+blood\b", "dusted with battlefield ash"),
        (r"\bbloody\b", "battle-worn"),
        (r"\bbleeding\b", "weathered"),
        (r"\bblood\b", "crimson vermilion dust"),
        (r"\bjust\s+carved\s+from\s+(?:the\s+)?", "gently lifted away from "),
        (r"\bcarved\s+from\s+(?:the\s+)?", "lifted away from "),
        (r"\bextracted\s+from\s+(?:his|her|their)\s+", "lifted away from "),
        (r"\bvisceral\s+crystalline\s+gem\s+extraction\s+resonance\b", "radiant crystalline gem chime"),
        (r"\bvisceral\b", "dramatic"),
        (r"\bwet\s+flesh\s+parting(?:\s+sound)?\b", "deep solemn temple chime resonance"),
        (r"\bflesh\b", "skin"),
        (r"\bheavy\s+ragged\s+breathing\s+of\s+pain\b", "deep solemn exhale"),
        (r"\bdrops\s+of\s+liquid\s+hitting\s+dusty\s+stone\b", "gentle wind stirring temple dust"),
        # General mythological/historical violence -> PG-13 theatrical framing
        (r"\b(?:severed|decapitated)\s+head\b", "fallen ancient warrior silhouette in twilight mist"),
        (r"\b(?:behead(?:ed|ing)?|decapitat(?:e|ed|ing|ion))\b", "solemn mythic defeat"),
        (r"\b(?:slaughter(?:ed|ing)?|massacre(?:d)?|butcher(?:ed|ing)?|murder(?:ed|er|ing)?|brutal\s+killing)\b", "dramatic mythic confrontation"),
        (r"\b(?:corpses?|dead\s+bodies|mutilated|dismembered|gore|gory)\b", "abandoned ancient shields and broken wooden chariot wheels in mist"),
        (r"\b(?:stab(?:bed|bing)?|slash(?:ed|ing)?)\b", "clashing ancient bronze blades"),
        (r"\b(?:suicide|self-harm|cutting\s+(?:himself|herself|his\s+own|her\s+own))\b", "solemn vow of renunciation"),
        (r"\b(?:unborn\s+child|womb|sleeping\s+children|killing\s+children)\b", "royal palace sanctuary"),
        (r"\bmutant\s+animals\b", "unrealistic animals"),
        (r"\bdeformed\s+anatomy\b", "distorted proportions"),
        (r"\bunnatural\s+liquid\s+from\s+mouth\b", "unnatural fluid physics"),
    ]
    for pat, repl in safe_replacements:
        s = re.sub(pat, repl, s, flags=re.IGNORECASE)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def _scrub_camera_gear_and_anachronisms(text: str) -> str:
    """
    Deterministically strips physical cinema hardware brands & rig terms (`ARRI Alexa`, `Panavision`,
    `RED V-Raptor`, `Steadicam`, `gimbal`, `dolly`, `crane`, `drone`, `tripod`, `Camera tracks`, etc.)
    so video models NEVER render a physical video camera or film crew inside the scene!
    Also applies PG-13 policy-safe visual phrasing and removes stray non-ASCII foreign words.
    """
    s = sanitize_policy_safe_visual_text((text or "").strip())
    gear_replacements = [
        (
            r"\b(?:shot\s+)?on\s+ARRI\s+Alexa\s*\d*"
            r"(?:(?:,\s*|\s+)(?:with\s+)?(?:Panavision\s+)?(?:\d+mm\s+)?(?:Panavision\s+)?"
            r"(?:anamorphic|telephoto|wide|macro)(?:\s+prime)?(?:\s+(?:glass|lens(?:es)?))?"
            r"(?:\s+at\s+f/[\d.]+)?)?",
            "in widescreen theatrical film aesthetic",
        ),
        (r"\bARRI\s+Alexa\s*\d*\b", "theatrical film"),
        (r"\bPanavision\s+(?:\d+mm\s+)?anamorphic(?:\s+prime)?(?:\s+glass|\s+lens(?:es)?)?\b", "widescreen theatrical perspective"),
        (r"\bPanavision\b", "theatrical"),
        (r"\bRED\s+V-Raptor\s*8K\b", "ultra-crisp cinema"),
        (r"\bKodak\s+Vision3\s*500T\b", "classic celluloid"),
        (r"\brobotic\s+Bolt\s+motion-control(?:\s+macro)?(?:\s+lens)?\b", "ultra-smooth macro close-up"),
        (r"\b(?:ultra-smooth\s+)?motorized\s+(?:macro\s+)?(?:slider\s+)?(?:dolly\s+)?push-in\b", "ultra-smooth slow close-up glide"),
        (r"\b(?:fluid\s+)?(?:orbital\s+)?(?:180[- ]degree\s+|180°\s+)?Steadicam(?:\s+arc|\s+orbits?|\s+shot|\s+push-ins?|\s+tracking)?\b", "smooth circular gliding perspective"),
        (r"\b(?:aerial\s+|stabilized\s+|low-angle\s+)?gimbal(?:\s+tracking|\s+choreography|\s+shot)?\b", "smooth gliding perspective"),
        (r"\b(?:top-down\s+|aerial\s+|stabilized\s+|nocturnal\s+)?drone(?:\s+pull-back|\s+descent|\s+shot|\s+reveals?|\s+pulls\s+back)?\b", "high aerial overhead view"),
        (r"\b(?:overhead\s+|reverse\s+|elevated\s+|sweeping\s+|stabilized\s+top-down\s+)?crane(?:\s+reveal|\s+descent|\s+shot|\s+rise|\s+arcs?|\s+pulls\s+away|\s+rises)?\b", "sweeping elevated aerial view"),
        (r"\b(?:foreground\s+parallax\s+|micro-|slider\s+)?dolly(?:\s+shot|\s+slide|\s+glides?|\s+push-ins?)?\b", "smooth gliding perspective"),
        (r"\bwith\s+\d+mm\s+(?:anamorphic\s+|telephoto\s+|wide\s+)?(?:prime\s+)?(?:glass|lens(?:es)?)\b", "with rich cinematic depth"),
        (r"\b\d+mm\s+(?:anamorphic\s+|telephoto\s+|wide\s+|macro\s+)?(?:prime\s+)?(?:glass|lens(?:es)?)\b", "cinematic depth"),
        (r"\bCamera\s+(tracks|glides|slides|pulls|rises|pans|orbits|moves|sweeps)\b", r"The viewpoint smoothly \1"),
        (r"\bthe\s+camera\s+(tracks|glides|slides|pulls|rises|pans|orbits|moves|sweeps)\b", r"the viewpoint smoothly \1"),
        (r"\btoward\s+the\s+camera\b", "toward the viewer"),
        (r"\binto\s+the\s+camera\b", "straight ahead"),
        (r"\bto\s+the\s+camera\b", "toward the viewer"),
        (r"\b(?:video|film|cinema)\s+camera\b", "theatrical perspective"),
        (r"\bcamera\s+style\b", "visual style"),
        (r"\bfilm\s+look\b", "natural theatrical aesthetic"),
        (r"\ban\s+actor\b", "a realistic historical figure"),
        (r"\bactors\b", "historical figures"),
        (r"\b120fps\b", "graceful slow-motion"),
        (r"\bat\s+f/1\.4\b", "with shallow depth of field"),
        (r"\bshallow\s+f/1\.4\b", "shallow"),
        (r"\bf/1\.4\b", "shallow"),
        (r"\bratusan\b", "hundreds of"),
    ]
    for pat, repl in gear_replacements:
        s = re.sub(pat, repl, s, flags=re.IGNORECASE)

    # Fix anatomical cow-milk wording if a legacy prompt omits "udder beneath her belly"
    if re.search(r"\bcow\b", s, flags=re.IGNORECASE) and re.search(r"\bmilk\b", s, flags=re.IGNORECASE):
        if not re.search(r"\budder\b", s, flags=re.IGNORECASE):
            s = re.sub(
                r"(pure\s+white\s+milk\s+flows\s+naturally)",
                "pure white milk streams naturally downward from her udder beneath her belly (while her head and closed mouth remain peaceful and calm)",
                s,
                flags=re.IGNORECASE,
            )

    # Strip stray non-ASCII script words (e.g., Devanagari leaked inside English visual prompt)
    s = re.sub(r"[^\x00-\x7F]+", " ", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def build_cinematic_video_prompt(
    raw_prompt: str,
    *,
    niche: str,
    cinema_preset: Optional[str] = None,
    camera_cue: str = "",
    sfx_cue: str = "",
    aspect_ratio: str = "16:9",
    duration_sec: float = 8.0,
    scene_index: int = 1,
) -> str:
    """
    Elevates ANY scene prompt (new, user-edited, or legacy) into spotless theatrical cinematography
    optimized for Gemini Omni 1.2 Flash, Vertex Veo 3.1, and Google Flow:
    - Scrubs physical camera brand/rig words (`ARRI`, `Panavision`, `Steadicam`, `dolly`, `crane`, `drone`, `gimbal`)
      so video models NEVER draw a camera or film crew on screen!
    - Strips anti-cinema chart/UI clichés (`wireframe grid`, `summary card`, `analytical chart`, etc.)
    - Enforces era-authenticity (zero modern anachronisms in mythological/historical scenes) & anatomical realism
    - Embeds frame-synced pure-Foley sound design (NO spoken dialogue, NO singing, NO background music)
    - Enforces Omni's single-unbroken-shot rule (zero jump cuts) + zero foreign glyphs.
    """
    prof = get_niche_profile(niche)
    preset = get_cinema_preset(cinema_preset)
    choreo = CINEMATIC_SHOT_CHOREOGRAPHY[(max(1, scene_index) - 1) % len(CINEMATIC_SHOT_CHOREOGRAPHY)]

    cleaned = (raw_prompt or "").strip()
    # Idempotently strip prior appended boilerplate and trailing negative "ZERO..." clauses
    for marker in (
        "Framing & Motion:",
        "Look & Lighting:",
        "Period Authenticity:",
        "Sound design:",
        "Execution:",
        "ZERO CAMERAS",
        "STRICTLY ZERO",
        "NEGATIVE PROMPT BLACKLIST:",
        "STRICT VISUAL LANGUAGE RULE:",
    ):
        if marker in cleaned:
            cleaned = cleaned.split(marker)[0].strip()
    cleaned = re.split(
        r"(?i)\b(?:strictly\s+zero|zero\s+(?:text|people|hands|gore|blood|comic|speech|white|3d|cameras|watermarks))\b",
        cleaned,
    )[0].strip(" ,;:-.")

    # Replace chart/slide/grid clichés with photorealistic physical cinema language
    anti_cinema_replacements = [
        (r"\banalytical data chart\b", "photorealistic physical visual metaphor in real-world light"),
        (r"\bmotion graphic[s]?\b", "photorealistic live-action theatrical cinematography"),
        (r"\bkinetic summary card\b", "sweeping twilight architectural vista"),
        (r"\benergetic outro motion backdrop\b", "expansive golden-hour horizon pull-back"),
        (r"\bwireframe grid\b", "gleaming atmospheric stone and architectural reflections"),
        (r"\btypography panels?\b", "clean atmospheric practical lighting"),
        (r"\bcomparison scorecard\b", "dramatic real-world side-by-side physical contrast"),
        (r"\bannotated diagram reveal\b", "intimate macro physical cutaway in dramatic studio lighting"),
        (r"\binfographic\b", "tangible physical 3D real-world scene"),
    ]
    for pat, repl in anti_cinema_replacements:
        cleaned = re.sub(pat, repl, cleaned, flags=re.IGNORECASE)

    # Scrub physical camera/rig brands & stray foreign words
    cleaned = _scrub_camera_gear_and_anachronisms(cleaned)

    low = cleaned.lower()
    parts: List[str] = [cleaned.rstrip(".") + "."]

    # Inject clean framing perspective if missing concrete viewpoint motion
    has_view_motion = any(
        tok in low for tok in ("wide ", "low-angle", "macro", "orbital", "overhead", "bird's-eye", "slow-motion", "parallax", "pull-back", "tracking", "gliding", "sweeping")
    )
    if not has_view_motion:
        safe_cam = _scrub_camera_gear_and_anachronisms(camera_cue)
        cam_desc = safe_cam if safe_cam and len(safe_cam) > 20 else choreo["camera_move"]
        parts.append(f"Framing & Motion: {cam_desc}.")

    # Inject theatrical, graphic-novel comic, 2D anime, or 3D stylized CGI lighting & color grade
    is_comic_look = is_comic_visual_preset(cinema_preset)
    is_anime_look = is_anime_2d_preset(cinema_preset)
    is_cartoon3d_look = is_3d_cartoon_preset(cinema_preset)
    is_stylized_look = is_comic_look or is_anime_look or is_cartoon3d_look
    has_lighting_grade = any(
        tok in low for tok in ("chiaroscuro", "volumetric", "color grade", "film aesthetic", "dynamic range", "rim light", "sunbeams", "ink linework", "graphic novel", "cel-shad", "3d stylized", "pixar")
    )
    if is_cartoon3d_look:
        c_prof = get_comic_style_profile(cinema_preset, niche)
        parts.append(
            f"Art Style ({c_prof['style_name']}): {c_prof['art_direction']}. "
            f"Palette: {c_prof['palette']}. Feature-film 3D stylized CGI animation with expressive eyes and soft subsurface lighting."
        )
    elif is_anime_look:
        c_prof = get_comic_style_profile(cinema_preset, niche)
        parts.append(
            f"Art Style ({c_prof['style_name']}): {c_prof['art_direction']}. "
            f"Palette: {c_prof['palette']}. Hand-drawn 2D cel-shaded anime illustration with crisp dark ink outlines and painterly gouache backgrounds."
        )
    elif is_comic_look:
        c_prof = get_comic_style_profile(cinema_preset, niche)
        parts.append(
            f"Art Style ({c_prof['style_name']}): {c_prof['art_direction']}. "
            f"Palette: {c_prof['palette']}. Full-bleed hand-inked 2D graphic-novel illustration with bold ink outlines and luminous painterly brushwork."
        )
    elif not has_lighting_grade:
        parts.append(
            f"Look & Lighting: {preset['camera_rig']}; {preset['lighting_signature']}; "
            f"{preset['color_grade']}. Visual tone anchored to {prof['visual_style']}."
        )

    # Reinforce period authenticity positively for historical/mythological topics
    if niche in ("Religious & Devotional", "History & Geopolitics"):
        parts.append(
            "Period Authenticity: Authentic traditional architecture, attire, and handcrafted era-accurate props."
        )

    # Inject rich frame-synced physical Foley sound design
    clean_sfx = sanitize_policy_safe_visual_text((sfx_cue or "").strip())
    if clean_sfx.lower() in ("", "subtle whoosh transition", "crisp whoosh riser", "subtle kinetic click"):
        clean_sfx = "subtle realistic environmental ambience and physical foley matching the visible on-screen motion"
    parts.append(
        f"Sound design: {clean_sfx}; natural environmental ambience and physical foley."
    )

    dur_int = max(4, min(12, int(round(duration_sec))))
    aspect_phrase = (
        ("16:9 widescreen 3D CGI animated film" if aspect_ratio == "16:9" else "9:16 vertical 3D CGI animated film")
        if is_cartoon3d_look
        else (
            ("16:9 widescreen 2D anime frame" if aspect_ratio == "16:9" else "9:16 vertical 2D anime frame")
            if is_anime_look
            else (
                ("16:9 widescreen full-bleed 2D illustration" if aspect_ratio == "16:9" else "9:16 vertical full-bleed 2D illustration")
                if is_comic_look
                else ("16:9 widescreen theatrical" if aspect_ratio == "16:9" else "9:16 vertical cinematic")
            )
        )
    )
    parts.append(
        f"Execution: Single unbroken continuous {dur_int}-second {aspect_phrase} shot with smooth natural micro-motion "
        f"and clean unobstructed framing."
    )
    return " ".join(parts)


_NON_CHARACTER_HEADER_WORDS = {
    "locked look", "main character", "primary protagonist", "primary character",
    "primary deity", "secondary deity", "secondary narrator", "primary narrator",
    "secondary character", "secondary protagonist", "main protagonist",
    "supporting character", "supporting protagonist", "deuteragonist",
    "antagonist", "protagonist", "lead", "lead character", "lead protagonist",
    "villain", "hero", "narrator", "attire", "wardrobe", "costume", "clothing",
    "outfit", "props", "prop", "signature props", "signature prop", "weapon",
    "weapons", "accessories", "accessory", "jewelry", "jewellery", "hair",
    "hairstyle", "face", "facial", "skin", "eyes", "beard", "tilak", "markings",
    "forehead marking", "forehead markings", "forehead mark", "forehead marks",
    "appearance", "physical", "build", "voice", "personality", "role", "color",
    "colors", "palette", "lighting", "setting", "style", "note", "notes", "rule",
    "rules", "policy", "pg-13", "aura", "powers", "expression", "details",
    "background", "environment", "mood", "camera", "framing", "action",
    "scenery", "location", "era", "period", "age", "body",
}

_ROLE_HEADERS_SET = {
    "primary protagonist", "primary character", "primary deity", "primary narrator",
    "secondary character", "secondary protagonist", "secondary deity", "secondary narrator",
    "main protagonist", "main character", "supporting character", "supporting protagonist",
    "deuteragonist", "antagonist", "lead", "lead character", "lead protagonist",
    "protagonist", "villain", "hero",
}

_ROLE_LABEL_PREFIX_RE = re.compile(
    r"^(?:primary\s+protagonist|primary\s+character|primary\s+deity|primary\s+narrator|primary|"
    r"secondary\s+protagonist|secondary\s+character|secondary\s+deity|secondary\s+narrator|secondary|"
    r"main\s+protagonist|main\s+character|supporting\s+protagonist|supporting\s+character|supporting|"
    r"deuteragonist|antagonist|lead\s+protagonist|lead\s+character|lead|protagonist|villain|hero)"
    r"(?:\s+\d+)?\s*(?:[-–—:]\s*|\s+(?=[A-Z]))",
    flags=re.IGNORECASE,
)

_ROLE_WRAPPER_PAREN_RE = re.compile(
    r"^(?:primary\s+protagonist|primary\s+character|primary\s+deity|primary\s+narrator|primary|"
    r"secondary\s+protagonist|secondary\s+character|secondary\s+deity|secondary\s+narrator|secondary|"
    r"main\s+protagonist|main\s+character|supporting\s+protagonist|supporting\s+character|supporting|"
    r"deuteragonist|antagonist|lead\s+protagonist|lead\s+character|lead|protagonist|villain|hero)"
    r"(?:\s+\d+)?\s*\(\s*([^)]+?)\s*\)$",
    flags=re.IGNORECASE,
)

_ROLE_PAREN_RE = re.compile(
    r"\s*\(\s*(?:primary(?:\s+[A-Za-z ]{1,28})?|secondary(?:\s+[A-Za-z ]{1,28})?|"
    r"main(?:\s+(?:protagonist|character))?|supporting(?:\s+(?:protagonist|character))?|"
    r"deuteragonist|antagonist|protagonist|lead(?:\s+(?:protagonist|character))?|villain|hero|"
    r"(?:historical\s+)?visual\s+anchor)\s*\)\s*",
    flags=re.IGNORECASE,
)

_CHAR_ALIAS_PAIRS: Dict[str, Tuple[str, ...]] = {
    "bheem": ("bhima", "bhim", "bheema"),
    "bhima": ("bheem", "bhim", "bheema"),
    "duryodhana": ("duryodhan", "suyodhana", "suyodhan"),
    "duryodhan": ("duryodhana", "suyodhana"),
    "krishna": ("krishn", "vasudeva", "madhava", "govinda"),
    "arjuna": ("arjun", "partha"),
    "arjun": ("arjuna", "partha"),
    "karna": ("karn", "radheya"),
    "hanuman": ("hanumana", "bajrangbali"),
    "ravana": ("ravan", "dashanan"),
    "rama": ("ram", "shriram"),
    "shiva": ("mahadev", "mahadeva", "neelkanth", "shankar"),
    "mahadev": ("shiva", "mahadeva", "neelkanth"),
    "ganga": ("gange",),
    "brahma": ("brahm",),
    "indra": ("devraj", "devaraj"),
    "ashwatthama": ("ashwathama", "ashwatthaman"),
    "bhagiratha": ("bhagirath",),
    "kapil": ("kapila",),
}


_HONORIFIC_WORDS_FOR_SLUG = {
    "lord", "shri", "sri", "shree", "bhagwan", "bhagavan", "pujya", "sant",
    "saint", "god", "goddess", "devi", "mata", "maa", "devaraj", "devraj",
    "maharaj", "king", "prince", "sage", "rishi", "maharishi", "maharshi", "acharya",
}

_CANONICAL_NAME_ALIASES = {
    "mahadev": "shiva",
    "mahadeva": "shiva",
    "neelkanth": "shiva",
    "neelkanth mahadev": "shiva",
    "shiva": "shiva",
    "bheem": "bhima",
    "bhim": "bhima",
    "bheema": "bhima",
    "duryodhan": "duryodhana",
    "arjun": "arjuna",
    "karn": "karna",
    "ram": "rama",
    "hanumana": "hanuman",
    "bajrangbali": "hanuman",
    "bhagirath": "bhagiratha",
    "vayu": "pawan dev",
    "gange": "ganga",
}


def canonical_character_slug(name: str) -> str:
    """
    Maps surface character variants (`Shri Krishna`, `Lord Krishna`, `Krishna`,
    `Lord Shiva (Neelkanth Mahadev)`, `Mahadev`) to one stable channel-wide lock key
    while keeping visually distinct ages/forms (e.g. `Bal Hanuman` vs `Hanuman`,
    `Bal Krishna` vs `Krishna`) strictly separate!
    """
    base = _clean_parsed_character_name(name)
    base_no_paren = re.sub(r"\([^)]*\)", "", base).strip().lower()
    base_no_paren = re.sub(r"[^a-z0-9\s]+", " ", base_no_paren)
    words = [w for w in base_no_paren.split() if w]
    # Keep distinct qualifiers like `bal` (child form) and `suryaputra` / `pawan`
    core_words = [w for w in words if w not in _HONORIFIC_WORDS_FOR_SLUG]
    # Keep `maa` when paired with a goddess name only if stripping drops to empty; otherwise canonicalize
    if not core_words:
        core_words = words
    joined = " ".join(core_words)
    if joined in _CANONICAL_NAME_ALIASES:
        joined = _CANONICAL_NAME_ALIASES[joined]
    elif len(core_words) >= 2 and core_words[-1] in _CANONICAL_NAME_ALIASES and core_words[0] not in ("bal", "baby", "child", "young"):
        # Handle e.g. `vasudeva krishna` -> keep if `suryaputra karna`, else handle `shiva neelkanth`
        if core_words[0] in ("lord", "shri", "sri", "pujya"):
            joined = _CANONICAL_NAME_ALIASES[core_words[-1]]
    slug = re.sub(r"[^a-z0-9]+", "_", joined).strip("_")
    return slug or sanitize_slug(name, 36) or "character"


def normalize_canonical_channel_id(channel_id: str = "", channel_title: str = "") -> str:
    """
    Normalizes channel IDs and legacy channel aliases (`THE CORE ARC`/`CoreArc Systems`,
    `TopperLab 3D`/`VectorLab 3D`, `historic`/`Meridian Brief`, `DharmaGatha`) so the
    channel-level Character Lock Vault stays unified across all runs and renames.
    """
    cid = (channel_id or "").strip()
    if cid.startswith("UC"):
        return cid
    blob = f"{cid} {channel_title or ''}".strip().lower()
    if any(k in blob for k in ("dharmagatha", "dharma gatha", "धर्मगाथा")):
        return "UCSgIxfNl4oZa_2lwLAN9FZw"
    if any(k in blob for k in ("corearc", "core arc", "core_arc")):
        return "UCatnQJXRLzEub2ee_WeJuHw"
    if any(k in blob for k in ("macrocurve", "trading titans", "trading_titans")):
        return "UCScMS_zhwD_MHYvmxJRcFMg"
    if any(k in blob for k in ("vectorlab", "topperlab", "topperslab", "toperlab")):
        return "UCuYzy1OoXmzIdjRP8cgUmRw"
    if any(k in blob for k in ("meridian", "historic")):
        return "UCnayJjtG-gXpnFKbXw7N03w"
    return cid or (sanitize_slug(channel_title, 40) if channel_title else "")


def _clean_parsed_character_name(raw_name: str) -> str:
    """Strips numbering, role prefixes (`Primary Protagonist -`), wrappers (`PROTAGONIST 1 (Bhima)`), role tags `(Primary)`, and `in disguise`."""
    name = (raw_name or "").strip()
    name = re.sub(r"^(?:\d+[\.\)]\s*|[-•*]\s*)+", "", name).strip()
    wm = _ROLE_WRAPPER_PAREN_RE.match(name)
    if wm:
        name = wm.group(1).strip()
    for _ in range(2):
        new_n = _ROLE_LABEL_PREFIX_RE.sub("", name).strip()
        if new_n and new_n != name:
            name = new_n
        else:
            break
    name = _ROLE_PAREN_RE.sub(" ", name).strip()
    name = re.sub(r"\s+in\s+disguise\b|\s+disguised\b", "", name, flags=re.IGNORECASE).strip()
    name = re.sub(r"\s+", " ", name).strip(" -–—:,.")
    return name


def _is_non_character_header(raw_header: str) -> bool:
    norm = re.sub(r"^(?:\d+[\.\)]\s*|[-•*]\s*)+", "", (raw_header or "").strip()).strip().lower()
    norm = re.sub(r"\s+", " ", norm)
    return (not norm) or (norm in _NON_CHARACTER_HEADER_WORDS)


def _expand_character_tokens(tokens: List[str]) -> List[str]:
    """Adds common transliteration and stem variants so Vertex and Flow MCP match scenes identically."""
    out: List[str] = []
    seen: set = set()

    def _add(tok: str) -> None:
        tl = tok.lower().strip()
        if len(tl) >= 3 and tl not in seen:
            seen.add(tl)
            out.append(tl)

    for tok in tokens:
        tl = tok.lower().strip()
        _add(tl)
        for al in _CHAR_ALIAS_PAIRS.get(tl, ()):
            _add(al)
        if tl.endswith("ik") and len(tl) >= 7:
            _add(tl[:-2])
        if tl.endswith("a") and len(tl) >= 6:
            _add(tl[:-1])
    return out


def parse_characters_from_bible(
    character_bible: str,
    character_anchor_prompt: str = "",
    cinema_preset: Optional[str] = None,
    niche: str = "",
) -> List[Dict[str, Any]]:
    """
    Parses one or more recurring characters from `character_bible` (e.g.,
    "Ashwatthama: 34-year-old... Shri Krishna: 32-year-old...") into structured
    character cards with `@Tag`, description, detection tokens, and a dedicated
    studio reference portrait prompt for Google Flow's `Characters` library.

    Resilient to real LLM formatting quirks: strips numbering (`1. `), role labels
    (`Primary Protagonist: Shri Krishna —`, `Primary Protagonist - Lord Hanuman:`),
    wrappers (`PROTAGONIST 1 (Bhima):`), parenthetical role markers (`(Primary)`,
    `(Secondary)`), and ignores mid-description attribute headers (`Attire:`,
    `Forehead marking:`, `Signature Props:`, etc.).
    """
    clean_bible = (character_bible or "").strip()
    clean_anchor = (character_anchor_prompt or "").strip()
    if not clean_bible and not clean_anchor:
        return []

    stop_w = {
        "the", "and", "for", "with", "young", "indian", "warrior", "man", "woman",
        "ancient", "hero", "main", "character", "lord", "king", "prince", "baba",
        "shri", "sri", "bhagwan", "maharaj", "sage", "saint", "goddess", "devi",
        "locked", "look", "note", "portrait", "studio", "photorealistic",
        "primary", "secondary", "supporting", "protagonist", "antagonist",
        "deuteragonist", "villain", "lead", "disguise", "disguised", "role",
        "attire", "wardrobe", "costume", "outfit", "props", "visual", "anchor",
    }
    raw_entries: List[Tuple[str, str]] = []

    if clean_bible:
        # Match "Name: description..." segments (supports optional `1. ` / `2. ` numbering)
        hdr_re = re.compile(
            r"(?:^|(?<=\.\s)|(?<=\n)|(?<=;\s))(?:\d+[\.\)]\s*)?([A-Z][A-Za-z0-9'\-\(\) ]{1,54}?):\s+"
        )
        matches = list(hdr_re.finditer(clean_bible))
        resolved_spans: List[Tuple[str, int, int]] = []
        for m in matches:
            raw_hdr = m.group(1).strip()
            cleaned_hdr = _clean_parsed_character_name(raw_hdr)
            if _is_non_character_header(raw_hdr) or _is_non_character_header(cleaned_hdr):
                # Handle "Primary Protagonist: Shri Krishna — 28-year-old..." or "Primary Deity: Lord Vishnu (...),"
                hdr_low = re.sub(r"^(?:\d+[\.\)]\s*)+", "", raw_hdr).strip().lower()
                if hdr_low in _ROLE_HEADERS_SET:
                    after = clean_bible[m.end() : m.end() + 90]
                    sub_m = re.match(
                        r"([A-Z][A-Za-z'\.\-]+(?:\s+(?:[A-Z][A-Za-z'\.\-]+|of|in|disguise)){0,4})"
                        r"(?:\s*\([^)]{1,72}\))?\s*(?:—|–|-|,|:|\.)\s*",
                        after,
                    )
                    if sub_m:
                        cand_name = _clean_parsed_character_name(sub_m.group(1))
                        if cand_name and not _is_non_character_header(cand_name):
                            resolved_spans.append((cand_name, m.start(), m.end() + sub_m.end()))
                continue
            resolved_spans.append((cleaned_hdr, m.start(), m.end()))

        if resolved_spans:
            merged_by_low: Dict[str, List[str]] = {}
            order_names: List[str] = []
            for idx, (c_name, _hdr_st, desc_start) in enumerate(resolved_spans):
                desc_end = resolved_spans[idx + 1][1] if idx + 1 < len(resolved_spans) else len(clean_bible)
                c_desc = clean_bible[desc_start:desc_end].strip().rstrip(".")
                if not c_desc:
                    continue
                low_k = c_name.lower()
                if low_k not in merged_by_low:
                    merged_by_low[low_k] = [c_desc]
                    order_names.append(c_name)
                else:
                    merged_by_low[low_k].append(c_desc)
            for c_name in order_names:
                raw_entries.append((c_name, " ".join(merged_by_low[c_name.lower()])))
        else:
            lead = _clean_parsed_character_name(re.split(r"[:\-\(\n,.]", clean_bible[:80])[0])
            fallback_name = lead if (2 <= len(lead) <= 32 and re.match(r"^[A-Za-z]", lead)) else "MainCharacter"
            raw_entries.append((fallback_name, clean_bible.rstrip(".")))
    elif clean_anchor:
        raw_entries.append(("MainCharacter", clean_anchor.rstrip(".")))

    parsed: List[Dict[str, Any]] = []
    for idx, (c_name, c_desc) in enumerate(raw_entries):
        tag_slug = re.sub(r"[^A-Za-z0-9]+", "", c_name) or f"Character{idx + 1}"
        tag = f"@{tag_slug}"
        # Build matching tokens (full name + distinctive proper-noun words, supporting 3-letter names like Dev/Ram/Leo)
        tokens: List[str] = []
        short_stop = {"the", "and", "for", "man", "boy", "old", "new", "sir", "one", "two", "her", "his", "she", "him"}
        full_norm = re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", "", c_name)).strip().lower()
        if full_norm and len(full_norm) >= 3 and full_norm not in short_stop and full_norm not in _NON_CHARACTER_HEADER_WORDS:
            tokens.append(full_norm)
        for w in re.findall(r"[A-Za-z]{3,}", c_name):
            wl = w.lower()
            if wl not in stop_w and wl not in short_stop and wl not in tokens:
                tokens.append(wl)
        tokens = _expand_character_tokens(tokens)

        # Use clean_anchor for single-character projects if provided; otherwise build a crisp per-character portrait prompt
        if len(raw_entries) == 1 and clean_anchor:
            portrait_body = _scrub_camera_gear_and_anachronisms(clean_anchor).rstrip(".")
        else:
            portrait_body = _scrub_camera_gear_and_anachronisms(f"{c_name}, {c_desc}").rstrip(".")

        if is_stylized_animation_preset(cinema_preset):
            c_prof = get_comic_style_profile(cinema_preset, niche)
            portrait_prompt = (
                f"{c_prof['style_name']} character design reference portrait, "
                f"waist-up three-quarter angle looking clearly forward, {c_prof['art_direction']}, "
                f"clear unobstructed facial features, exact signature hair, markings, and wardrobe against a {c_prof['portrait_bg']} "
                f"(no scenery, no crowd, single character only): {portrait_body}. "
                "ZERO speech bubbles, ZERO text, ZERO cameras, ZERO modern gear, ZERO watermarks."
            )
        else:
            portrait_prompt = (
                "Photorealistic 8K theatrical character reference portrait, waist-up three-quarter angle "
                "looking clearly forward, crisp unobstructed facial features, natural warm skin texture, "
                "soft even neutral lighting against a plain warm dark-gray backdrop (no scenery, no crowd, "
                f"single person only): {portrait_body}. "
                "ZERO cameras, ZERO modern gear, ZERO text, ZERO watermarks."
            )
        parsed.append({
            "name": c_name,
            "tag": tag,
            "description": _scrub_camera_gear_and_anachronisms(c_desc),
            "tokens": tokens,
            "portrait_prompt": portrait_prompt,
        })
    return parsed


def detect_scene_characters(
    scene_prompt: str,
    characters: List[Dict[str, Any]],
    features_main_character: bool = False,
) -> List[Dict[str, Any]]:
    """
    Determines which exact character(s) from `parse_characters_from_bible` appear in a given scene prompt.
    Prevents multi-character bleed (e.g., Krishna-only scenes attach ONLY @ShriKrishna, not @Ashwatthama!).
    """
    if not characters:
        return []
    vp_low = (scene_prompt or "").lower()
    matched: List[Dict[str, Any]] = []
    for ch in characters:
        if any(re.search(rf"\b{re.escape(tok)}\b", vp_low) for tok in ch.get("tokens", [])):
            matched.append(ch)
    if matched:
        return matched
    if features_main_character:
        is_pure_scenery = any(
            k in vp_low for k in ("temple exterior", "empty landscape", "unoccupied", "palm-leaf manuscript resting", "stone hourglass")
        )
        if not is_pure_scenery:
            return [characters[0]]
    return []


def _default_soundscape_lock_for_niche(niche: str) -> str:
    n = (niche or "").strip().lower()
    if "religious" in n or "devotional" in n:
        return (
            "Consistent sacred acoustic environment across every clip: soft Himalayan evening breeze, "
            "warm crackling brass diyas, distant subtle temple bell resonance, natural footsteps on stone"
        )
    if "history" in n or "geopolitics" in n:
        return (
            "Consistent period-authentic documentary ambience across every clip: subtle wind, distant "
            "torch crackle, natural footsteps, architectural room tone, authentic environmental foley"
        )
    if "science" in n or "education" in n or "tech" in n or "ai" in n:
        return (
            "Consistent crisp studio-documentary acoustic texture across every clip: subtle clean room "
            "ambience, soft micro-mechanical/kinetic foley, gentle atmospheric shimmer"
        )
    return (
        "Consistent natural cinematic acoustic ambience across every clip: gentle environmental room tone, "
        "soft natural breeze, realistic subtle foley matching the on-screen action"
    )


def format_flow_agent_memory_block(
    topic: str,
    niche: str,
    character_bible: str,
    cinema_preset: Optional[str] = None,
    character_anchor_prompt: str = "",
    *,
    audio_lock_mode: str = "foley_only",
    custom_audio_lock: str = "",
    bgm_style_reference: str = "",
) -> str:
    """
    Returns a concise, paste-ready Project Memory block for Google Flow's
    `Agent settings -> Memory -> + Add new` panel so the Flow Agent enforces
    character lock, visual style, consistent soundscape/foley rules, and negative guardrails automatically.
    """
    prof = get_niche_profile(niche)
    preset = get_cinema_preset(cinema_preset)
    chars = parse_characters_from_bible(character_bible, character_anchor_prompt, cinema_preset=cinema_preset, niche=niche)
    foley_palette = (custom_audio_lock or "").strip() or _default_soundscape_lock_for_niche(niche)
    if audio_lock_mode == "foley_and_bgm":
        bgm_desc = (bgm_style_reference or "").strip() or "subtle continuous cinematic underscore matching the story mood"
        audio_rule = (
            f"AUDIO & SOUNDSCAPE LOCK (KEEP CONSISTENT ACROSS EVERY CLIP): {foley_palette}. "
            f"Background music mood: soft restrained {bgm_desc} at low volume (zero vocals/lyrics, zero narration/dialogue, "
            f"avoid abrupt loudness jumps between clips)."
        )
    else:
        audio_rule = (
            f"SOUNDSCAPE & FOLEY LOCK (KEEP CONSISTENT ACROSS EVERY CLIP): {foley_palette}. "
            "STRICTLY NO background music track, NO singing, NO speech/narration — keep subtle natural ambient foley only "
            "so OMNI STUDIO can layer one unbroken seamless BGM track + locked narrator voiceover after sewing."
        )

    is_comic_mem = is_stylized_animation_preset(cinema_preset)
    c_prof_mem = get_comic_style_profile(cinema_preset, niche) if is_comic_mem else {}
    lines: List[str] = [
        f"PROJECT: {topic} ({niche})",
        (
            f"VISUAL STYLE: 16:9 widescreen {c_prof_mem.get('style_name', 'graphic novel')} motion-comic animation, {c_prof_mem.get('art_direction', preset['camera_rig'])}. Palette: {c_prof_mem.get('palette', preset['color_grade'])}. ZERO speech bubbles, ZERO text boxes."
            if is_comic_mem
            else f"VISUAL STYLE: 16:9 widescreen theatrical cinema, {preset['camera_rig']}. {prof['visual_style']}."
        ),
        "VIDEO DEFAULTS: Use Veo 3.1 - Lite (8s, 16:9 landscape, 1 output/scene — lowest credit cost: 5 credits/clip) as the default video model; only use Omni 1.2 Flash (360p, 8s, 1 output) if needed for multi-character scenes. Single unbroken continuous shot (no scene cuts, no split screens, no UI overlays).",
        audio_rule,
        "NAMING & ORDER RULE: Submit clips in strict numerical order (S01, S02, ...). After each batch finishes, rename each clip in the project library to S01, S02, ... if your asset tools allow renaming, AND always reply with a clean numbered list mapping Scene # -> exact Flow clip title so SceneBuilder assembly is instant.",
    ]
    if chars:
        lines.append("CHARACTER LOCK (ALWAYS USE SAVED 'Characters' PORTRAITS — NEVER COPY PLAIN STUDIO BACKDROP INTO SCENES):")
        for ch in chars:
            lines.append(f"- {ch['tag']} ({ch['name']}): {ch['description']}")
        lines.append("- On scenery/supporting scenes tagged 'ATTACH CHARACTERS: NONE', do NOT attach any saved character portrait.")
    if niche in ("Religious & Devotional", "History & Geopolitics"):
        lines.append("ERA AUTHENTICITY: 100% period-authentic ancient clothing, sandstone architecture, brass diyas, and props. Strictly ZERO modern items.")
    lines.append(
        "STRICT VISUAL GUARDRAILS: Keep all scenes PG-13 mythological cinema with natural lifelike human and animal "
        "proportions, calm realistic expressions, and authentic ancient textures. NEVER show video cameras, film cameras, "
        "DSLR rigs, tripods, lenses, gimbals, boom mics, studio lights, film crews, wires, smartphones, plastic, modern "
        "tech, morphing faces, floating text, Chinese or foreign letters, or watermarks."
    )
    return "\n".join(lines)


def format_flow_phase3_short_video_prompt(
    topic: str,
    niche: str,
    character_bible: str,
    scenes: List[Any],
    cinema_preset: Optional[str] = None,
    character_anchor_prompt: str = "",
) -> str:
    """
    Ready-to-paste Phase 3 prompt for Google Flow Agent to generate 2 ultra-dramatic,
    native 9:16 vertical Hook Short clips (`short_01.mp4` + `short_02.mp4`, 8s each = 16s total,
    perfect for YouTube Shorts' 10–20s curiosity hook window!) using locked `@Characters`.
    """
    prof = get_niche_profile(niche)
    chars = parse_characters_from_bible(character_bible, character_anchor_prompt, cinema_preset=cinema_preset, niche=niche)

    def _get_field(sc: Any, key: str, default: Any = "") -> Any:
        return getattr(sc, key, default) if hasattr(sc, key) else sc.get(key, default)

    # Pick the highest-drama Hook scene (Clip 1) and Climax / Reveal scene (Clip 2)
    hook_sc = next((s for s in scenes if _get_field(s, "beat_phase") == "Visual_Hook_0_45s"), scenes[0] if scenes else None)
    climax_sc = next(
        (s for s in scenes if _get_field(s, "beat_phase") == "Climax_Aha" and s is not hook_sc),
        scenes[min(len(scenes) - 1, max(1, len(scenes) // 2))] if len(scenes) > 1 else hook_sc,
    )
    picked = [c for c in (hook_sc, climax_sc) if c is not None]
    if len(picked) == 1 and len(scenes) > 1:
        picked.append(scenes[1])

    clip_blocks: List[str] = []
    for c_i, sc in enumerate(picked[:2], start=1):
        raw_vp = _get_field(sc, "visual_prompt_veo_omni", "")
        sfx_c = _get_field(sc, "sfx_cue", "")
        feat_c = bool(_get_field(sc, "features_main_character", False))
        scene_chars = detect_scene_characters(raw_vp, chars, features_main_character=feat_c)
        if not scene_chars and chars:
            scene_chars = chars[:2]

        core = (raw_vp or "").strip()
        for mk in ("Look & Lighting:", "Period Authenticity:", "Sound design:", "Execution:", "ZERO CAMERAS"):
            if mk in core:
                core = core.split(mk)[0].strip()
        core = re.sub(r",?\s*no\s+dialogue", "", _scrub_camera_gear_and_anachronisms(core), flags=re.IGNORECASE).strip()
        ambient_cue = _clean_flow_ambient_sound_cue(sfx_c)

        if scene_chars:
            attach_str = " + ".join(c["tag"] for c in scene_chars)
            mode_str = f"Ingredients to Video (Omni 1.2 Flash, 9:16 Vertical) — ATTACH CHARACTERS: {attach_str}"
            lock_p = (
                f"CHARACTER LOCK ({attach_str}): Match the exact face, age, markings, hairstyle, and attire of "
                f"{attach_str} from Characters (do NOT copy the plain studio backdrop). "
            )
        else:
            mode_str = "Text to Video (Omni 1.2 Flash or Veo 3.1, 9:16 Vertical) — ATTACH CHARACTERS: NONE"
            lock_p = ""

        role_lbl = "OPENING SCROLL-STOPPER (0:00–0:08)" if c_i == 1 else "CLIFFHANGER TWIST REVEAL (0:08–0:16)"
        clip_blocks.extend([
            f"SHORT CLIP {c_i} OF 2 — {role_lbl}",
            f"TARGET CLIP LABEL: short_{c_i:02d}.mp4",
            f"MODE & CHARACTERS: {mode_str}",
            "SHORT PROMPT:",
            (
                f"{lock_p}Native 9:16 vertical portrait theatrical composition framed tightly around the center-upper "
                f"focal subject (keep faces cleanly centered away from the bottom 25% Shorts caption zone). "
                f"{core.rstrip('.')}. Visual style: {prof['visual_style']}. "
                f"Ambient sound: {ambient_cue}, subtle dramatic environmental ambience. "
                f"Execution: Single unbroken continuous 8-second 9:16 vertical shot with dramatic micro-motion. "
                f"STYLE GUARD: PG-13 epic theatrical cinema, natural lifelike proportions, no video or film camera, "
                f"no tripod, no film crew, no modern gear, no on-screen text, no watermarks."
            ),
            "",
        ])

    return "\n".join([
        f"PHASE 3 — GENERATE 2 NATIVE 9:16 VERTICAL HOOK SHORT CLIPS (16s TOTAL) for \"{topic}\":",
        "Generate ONLY these 2 vertical 9:16 clips (Omni 1.2 Flash, 9:16 Portrait, 8 seconds each, 1 output per clip).",
        "Subtle natural ambient sound only — do NOT add spoken voiceover, music, or text (OMNI STUDIO adds the punchy "
        "10–20s curiosity hook voiceover, continuous BGM, and vertical active captions automatically when you upload these 1–2 clips in Step 3!).",
        "",
        *clip_blocks,
        "After generating both clips, rename them short_01 and short_02 if your tools allow it, and reply with their exact Flow titles.",
    ]).strip()


def format_flow_phase3_sew_prompt(
    topic: str,
    total_scenes: int,
) -> str:
    """
    Concise SceneBuilder UI assembly checklist for sewing all generated clips
    in exact order (`01` -> `XX`) inside Flow's `SceneBuilder`.
    """
    return (
        f"How to sew your {total_scenes} clips in Flow's SceneBuilder UI: "
        f"(1) Click '+' (top-right) -> SceneBuilder, "
        f"(2) Open 'Add media' -> sort by 'Oldest', "
        f"(3) Add clips S01 -> S{total_scenes:02d} in order using the Cheat Sheet above with clean straight cuts (no transitions/BGM), "
        f"(4) Export final_flow_video_16x9.mp4 and upload it in OMNI STUDIO Step 3!"
    )


def format_flow_phase4_thumbnails_prompt(
    topic: str,
    niche: str,
    character_bible: str = "",
    character_anchor_prompt: str = "",
    *,
    thumbnail_hook_headline: str = "",
    thumbnail_badge_label: str = "",
    thumbnail_graphic_concept: str = "",
    language_tone: str = "",
    cinema_preset: Optional[str] = None,
) -> str:
    """
    Ready-to-paste Phase 4 prompt telling Google Flow Agent (using `Nano Banana Pro` + saved
    `@Characters`) to generate BOTH a 16:9 YouTube Long Video thumbnail and a 9:16 vertical
    YouTube Shorts thumbnail in PG-13 policy-safe, ultra-high-CTR theatrical quality.
    """
    prof = get_niche_profile(niche)
    chars = parse_characters_from_bible(character_bible, character_anchor_prompt, cinema_preset=cinema_preset, niche=niche)
    safe_concept = sanitize_policy_safe_visual_text(
        _scrub_camera_gear_and_anachronisms(thumbnail_graphic_concept or f"Dramatic epic cinematic key art representing {topic}")
    )
    headline = (thumbnail_hook_headline or "").strip()
    badge = (thumbnail_badge_label or prof.get("badge_prefix", "")).strip()
    char_clause = (
        f"Attach and lock our saved Characters ({' + '.join(c['tag'] for c in chars)}) so the exact same faces, "
        f"markings, crowns, hair, and costumes appear crisply with intense, dramatic theatrical expressions."
        if chars
        else "Create an iconic, high-impact focal subject in ultra-sharp photorealistic cinema lighting."
    )
    headline_16 = (
        f'Render bold, ultra-legible high-CTR headline text "{headline}" in clean bright saffron-gold and pure white '
        f"letters with thick dark outline and soft glow inside the opposite visual third (100% inside safe margins, zero cut-off letters)"
        + (f', with a compact top-corner badge reading "{badge}".' if badge else ".")
        if headline
        else "Keep the composition dramatic and clean with generous negative space on one side for bold YouTube title text."
    )
    headline_9 = (
        f'Render bold, centered high-CTR headline text "{headline}" in bright golden-white with thick dark outline '
        f"positioned cleanly in the upper-middle safe zone (keep the bottom 25% of the frame visually uncluttered so "
        f"YouTube Shorts captions and buttons never overlap text or faces)."
        if headline
        else "Keep the top and bottom 20% clean so YouTube Shorts UI never covers faces or key action."
    )

    return (
        f"PHASE 4 — GENERATE BOTH YOUTUBE THUMBNAILS (16:9 LONG + 9:16 SHORTS) for \"{topic}\":\n"
        f"Use Nano Banana Pro (1 output each). {char_clause}\n"
        f"Keep BOTH thumbnails strictly PG-13 epic mythological/theatrical cinema — natural lifelike proportions, "
        f"zero video cameras, zero modern items, zero watermarks, zero garbled extra text.\n\n"
        f"THUMBNAIL 1 — 16:9 LANDSCAPE (YouTube Full-Length Video | Download as: thumbnail_16x9.png):\n"
        f"Aspect Ratio: 16:9 Landscape. High-CTR theatrical movie-poster YouTube thumbnail. Visual scene: {safe_concept}. "
        f"Visual style: {prof['visual_style']}. Dramatic high-contrast volumetric backlighting, glowing golden embers, "
        f"razor-sharp subject separation against deep twilight shadows, intense emotional storytelling. {headline_16}\n\n"
        f"THUMBNAIL 2 — 9:16 VERTICAL PORTRAIT (YouTube Shorts Cover | Download as: thumbnail_9x16.png):\n"
        f"Aspect Ratio: 9:16 Vertical Portrait. Full-bleed high-CTR vertical YouTube Shorts cover matching the exact same "
        f"cinematic color palette, characters, and epic lighting as Thumbnail 1. Visual scene: {safe_concept}. "
        f"Place the main character(s) powerfully framed in the center with radiant volumetric rim light and glowing embers. {headline_9}"
    )


def format_flow_agent_kickoff_prompt(
    topic: str,
    total_scenes: int,
    character_bible: str = "",
    character_anchor_prompt: str = "",
    batch_size: int = 6,
    cinema_preset: Optional[str] = None,
    niche: str = "",
) -> str:
    """
    Returns a short, crystal-clear kickoff prompt to paste into Google Flow's
    Agent bar (`Describe your goal`) right after uploading the Holistic Master File.
    """
    chars = parse_characters_from_bible(character_bible, character_anchor_prompt, cinema_preset=cinema_preset, niche=niche)
    first_end = min(total_scenes, batch_size)
    if chars:
        tag_list = ", ".join(ch["tag"] for ch in chars)
        return (
            f"I uploaded our complete 4-phase production blueprint ({total_scenes} scenes + sewing + 16:9 & 9:16 thumbnails) for \"{topic}\". "
            f"Follow our Project Memory rules and execute in 4 strict phases:\n"
            f"1) PHASE 1 ONLY RIGHT NOW: Generate 1 clean 16:9 studio reference portrait (Nano Banana Pro, 1 output each) "
            f"for each locked character listed in Phase 1 ({tag_list}), save them into the project's Characters library "
            f"under those exact names, and STOP so I can approve the faces before spending video credits.\n"
            f"2) PHASE 2 (AFTER MY APPROVAL): Generate the {total_scenes} clips sequentially in batches of {batch_size} "
            f"(Batch 1: scene_01 to scene_{first_end:02d}, then wait for my \"next\" for each batch) using Omni 1.2 Flash "
            f"(16:9, 8s, 1 output) for character scenes and Veo 3.1 / Omni 1.2 Flash for scenery. Strictly obey ATTACH CHARACTERS, "
            f"foley-only audio (zero speech/music), PG-13 visuals, zero cameras/text, labeled scene_01..scene_{total_scenes:02d}.\n"
            f"3) PHASE 3 (AFTER ALL SCENES COMPLETE): Sew scene_01..scene_{total_scenes:02d} sequentially in the Scenes builder "
            f"into one complete 16:9 video (`final_flow_video_16x9.mp4`) keeping native foley only (no voiceover/BGM).\n"
            f"4) PHASE 4: Generate BOTH thumbnails (16:9 `thumbnail_16x9.png` + 9:16 `thumbnail_9x16.png`) with Nano Banana Pro using our locked Characters."
        )
    return (
        f"I uploaded our complete production blueprint ({total_scenes} scenes + sewing + 16:9 & 9:16 thumbnails) for \"{topic}\". "
        f"Follow our Project Memory rules: generate the {total_scenes} clips sequentially in batches of {batch_size} "
        f"(Batch 1: scene_01 to scene_{first_end:02d}, then wait for my \"next\" for each batch) using Veo 3.1 / Omni 1.2 Flash "
        f"(16:9, 8s, 1 output), foley-only audio (zero speech/music), zero cameras/text, labeled scene_01..scene_{total_scenes:02d}. "
        f"Then execute Phase 3 (sew all {total_scenes} clips in Scenes into one 16:9 video) and Phase 4 (generate 16:9 & 9:16 thumbnails with Nano Banana Pro)."
    )


def _clean_flow_ambient_sound_cue(sfx_cue: str) -> str:
    """
    Produces light, Flow-friendly natural ambient sound wording so Google Flow's audio head
    never throws 'Audio generation failed' on overly quiet/metallic micro-sounds or heavy audio bans.
    """
    s = sanitize_policy_safe_visual_text((sfx_cue or "").strip())
    if not s or s.lower() in ("subtle whoosh transition", "crisp whoosh riser", "subtle kinetic click"):
        return "gentle natural environmental ambience"
    # Soften fragile micro-scratch / breath phrases that frequently trigger Veo/Flow audio failures
    s = re.sub(r"\bdelicate\s+metallic\s+scratch\s+of\s+brass\s+stylus\s+on\s+palm\s+leaf\b", "gentle temple evening breeze", s, flags=re.IGNORECASE)
    s = re.sub(r"\bmetallic\s+scratch\b", "soft rustling", s, flags=re.IGNORECASE)
    s = re.sub(r"\bheavy\s+ragged\s+breathing\b", "quiet evening wind", s, flags=re.IGNORECASE)
    s = re.sub(r"\bheavy\s+gasping\s+breath\b", "soft evening breeze", s, flags=re.IGNORECASE)
    return s.rstrip(".;, ")


def _format_single_flow_scene_lines(
    sc: Any,
    *,
    fallback_idx: int,
    niche: str,
    cinema_preset: Optional[str],
    chars: List[Dict[str, Any]],
) -> List[str]:
    """Formats one deduplicated, character-routed, audio-safe scene block for Google Flow Agent Mode."""
    s_idx = sc.scene_index if hasattr(sc, "scene_index") else sc.get("scene_index", fallback_idx)
    ch_lbl = sc.chapter_label if hasattr(sc, "chapter_label") else sc.get("chapter_label", "")
    raw_vp = sc.visual_prompt_veo_omni if hasattr(sc, "visual_prompt_veo_omni") else sc.get("visual_prompt_veo_omni", "")
    cam_c = sc.camera_and_lighting_cue if hasattr(sc, "camera_and_lighting_cue") else sc.get("camera_and_lighting_cue", "")
    sfx_c = sc.sfx_cue if hasattr(sc, "sfx_cue") else sc.get("sfx_cue", "")
    dur_s = sc.duration_sec if hasattr(sc, "duration_sec") else sc.get("duration_sec", 8.0)
    feat_c = bool(sc.features_main_character if hasattr(sc, "features_main_character") else sc.get("features_main_character", False))

    scene_chars = detect_scene_characters(raw_vp, chars, features_main_character=feat_c)

    # Build clean, deduplicated visual core (strip heavy cloud audio bans so Flow audio head never rejects!)
    full_clean = build_cinematic_video_prompt(
        raw_vp,
        niche=niche,
        cinema_preset=cinema_preset,
        camera_cue=cam_c,
        sfx_cue=sfx_c,
        duration_sec=min(8.0, float(dur_s)),
        scene_index=int(s_idx),
    )
    visual_core = full_clean.split("Sound design:")[0].strip()
    # Also soften inline "no dialogue" / "zero cameras" clutter cleanly
    visual_core = re.sub(r",?\s*no\s+dialogue", "", visual_core, flags=re.IGNORECASE).strip()
    ambient_cue = _clean_flow_ambient_sound_cue(sfx_c)
    short_clean = (
        f"{visual_core} "
        f"Ambient sound: {ambient_cue}, soft natural environmental ambience. "
        "Execution: Single unbroken continuous 8-second 16:9 widescreen theatrical shot with lived-in natural micro-motion. "
        "STYLE GUARD: PG-13 epic theatrical cinema, natural lifelike proportions, no video or film camera, "
        "no tripod, no film crew, no modern gear, no on-screen text, no watermarks."
    )

    if scene_chars:
        attach_str = " + ".join(c["tag"] for c in scene_chars)
        mode_str = f"Ingredients to Video — ATTACH CHARACTERS: {attach_str}"
        lock_prefix = (
            f"CHARACTER LOCK ({attach_str}): Match the exact face, age, markings, hairstyle, and attire of "
            f"{attach_str} from Characters (do NOT copy the plain studio backdrop). "
        )
        final_prompt = lock_prefix + short_clean
    else:
        mode_str = "Text to Video — ATTACH CHARACTERS: NONE (Scenery / Supporting Only)"
        final_prompt = short_clean

    # NOTE: Intentionally omit Hindi/narrative voiceover cues & non-ASCII chapter titles from Flow prompts so dramatic
    # narration words never trip Google Flow's text safety classifier (Flow generates visuals; OMNI STUDIO adds VO).
    ascii_ch = sanitize_policy_safe_visual_text(_scrub_camera_gear_and_anachronisms(ch_lbl))
    clean_hdr = f"SCENE {int(s_idx):02d} — {ascii_ch}" if len(re.findall(r"[A-Za-z]", ascii_ch)) >= 4 else f"SCENE {int(s_idx):02d}"
    return [
        clean_hdr,
        f"TARGET CLIP LABEL: S{int(s_idx):02d} (scene_{int(s_idx):02d}.mp4)",
        f"MODE & CHARACTERS: {mode_str}",
        "SCENE PROMPT:",
        final_prompt,
        "",
        "-" * 78,
        "",
    ]


def build_flow_scene_spotter_rows(
    scenes: List[Any],
    chars: List[Dict[str, Any]],
    *,
    batch_size: int = 6,
) -> List[Dict[str, Any]]:
    """
    Builds a crisp 1-line-per-scene Visual Spotter Cheat Sheet (`01` -> `N`) so users can
    identify and order every clip inside Google Flow's SceneBuilder `Add media` window in seconds.
    """
    rows: List[Dict[str, Any]] = []
    for idx_0, sc in enumerate(scenes):
        s_idx = int(sc.scene_index if hasattr(sc, "scene_index") else sc.get("scene_index", idx_0 + 1))
        raw_vp = sc.visual_prompt_veo_omni if hasattr(sc, "visual_prompt_veo_omni") else sc.get("visual_prompt_veo_omni", "")
        feat_c = bool(sc.features_main_character if hasattr(sc, "features_main_character") else sc.get("features_main_character", False))
        scene_chars = detect_scene_characters(raw_vp, chars, features_main_character=feat_c)
        char_col = " + ".join(c["tag"] for c in scene_chars) if scene_chars else "Scenery / Supporting"

        # Strip appended boilerplate to surface the exact opening visual cue clearly
        core = (raw_vp or "").strip()
        for mk in ("Look & Lighting:", "Period Authenticity:", "Sound design:", "Execution:", "ZERO CAMERAS"):
            if mk in core:
                core = core.split(mk)[0].strip()
        core = _scrub_camera_gear_and_anachronisms(core)
        first_part = core.split(". ")[0].strip()
        spotter_cue = (first_part[:135] + "…") if len(first_part) > 138 else first_part
        rows.append({
            "Scene #": f"S{s_idx:02d}",
            "Batch": f"Batch {(idx_0 // batch_size) + 1}",
            "Characters": char_col,
            "Visual Spotter Cue (Match in Flow SceneBuilder)": spotter_cue,
        })
    return rows


def build_flow_agent_copy_blocks(
    topic: str,
    niche: str,
    character_bible: str,
    scenes: List[Any],
    cinema_preset: Optional[str] = None,
    character_anchor_prompt: str = "",
    batch_size: int = 6,
    *,
    thumbnail_hook_headline: str = "",
    thumbnail_badge_label: str = "",
    thumbnail_graphic_concept: str = "",
    language_tone: str = "",
) -> Dict[str, Any]:
    """
    Builds ready-to-copy 1-click prompt blocks for Google Flow Agent Mode side-by-side workflow:
    - `memory`: Paste once into Flow's `Agent settings -> Memory -> + Add new`
    - `phase1_prompt`: Self-contained Phase 1 prompt to generate & save locked `@Character` portraits first
    - `batches`: List of self-contained 6-scene batch prompts (`Batch 1 (01-06)` .. `Batch N`) ready to paste
      straight into Flow's `Describe your goal` / `Use side panel` even without uploading a `.txt` file!
    - `phase3_sew_prompt`: Prompt instructing Flow Agent to sew all clips sequentially in `Scenes` into 1 MP4
    - `phase4_thumbnails_prompt`: Prompt instructing Flow Agent to generate BOTH 16:9 & 9:16 thumbnails with Nano Banana Pro
    - `kickoff`: Short kickoff prompt when uploading the full Master `.txt` file via `+`
    """
    chars = parse_characters_from_bible(character_bible, character_anchor_prompt, cinema_preset=cinema_preset, niche=niche)
    memory_txt = format_flow_agent_memory_block(
        topic=topic,
        niche=niche,
        character_bible=character_bible,
        cinema_preset=cinema_preset,
        character_anchor_prompt=character_anchor_prompt,
    )
    total_scenes = len(scenes)
    num_batches = max(1, (total_scenes + batch_size - 1) // batch_size)

    phase1_prompt = ""
    if chars:
        tag_list = ", ".join(ch["tag"] for ch in chars)
        p1_lines: List[str] = [
            f"PHASE 1 ONLY (CHARACTER LOCK) for \"{topic}\":",
            f"Generate 1 clean 16:9 studio reference portrait (Nano Banana Pro, 1 output each) for the {len(chars)} locked character(s) below ({tag_list}).",
            "Save each generated portrait into this project's Characters library under its exact @Name below, then STOP and wait for my face approval before generating any videos.",
            "",
        ]
        for c_idx, ch in enumerate(chars, start=1):
            p1_lines.extend([
                f"CHARACTER {c_idx}: {ch['name']}  |  Save in Characters as: {ch['tag']}",
                "PORTRAIT PROMPT:",
                ch["portrait_prompt"],
                "",
            ])
        phase1_prompt = "\n".join(p1_lines).strip()

    batches: List[Dict[str, Any]] = []
    for b_idx in range(num_batches):
        start_0 = b_idx * batch_size
        end_0 = min(total_scenes, start_0 + batch_size)
        slice_scenes = scenes[start_0:end_0]
        if not slice_scenes:
            continue
        b_num = b_idx + 1
        first_s = slice_scenes[0].scene_index if hasattr(slice_scenes[0], "scene_index") else slice_scenes[0].get("scene_index", start_0 + 1)
        last_s = slice_scenes[-1].scene_index if hasattr(slice_scenes[-1], "scene_index") else slice_scenes[-1].get("scene_index", end_0)
        attached_in_batch = sum(
            1
            for s in slice_scenes
            if (s.asset_mode if hasattr(s, "asset_mode") else s.get("asset_mode")) == "custom_upload"
            and bool(((s.custom_asset_path if hasattr(s, "custom_asset_path") else s.get("custom_asset_path")) or "").strip())
        )

        char_rule = (
            "Use Veo 3.1 - Lite (8s, 16:9, 1 output — lowest credit cost) as default for all scenes. "
            "Strictly obey each scene's ATTACH CHARACTERS tag using our saved Characters portraits "
            "(and attach NO character portrait on scenes marked NONE)."
            if chars
            else "Use Veo 3.1 - Lite (8s, 16:9, 1 output — lowest credit cost) for pure Text-to-Video scenes (no recurring character lock)."
        )
        b_lines: List[str] = [
            f"PHASE 2 — BATCH {b_num} OF {num_batches} (SCENES {int(first_s):02d}–{int(last_s):02d}) for \"{topic}\":",
            f"Generate ONLY these {len(slice_scenes)} clips in strict numerical order S{int(first_s):02d} through S{int(last_s):02d} (8s continuous single shot each). "
            f"{char_rule} Follow our Project Memory rules: subtle natural ambient sound only (no music/narration), PG-13 visuals, zero cameras/text.",
            "",
        ]
        for offset, sc in enumerate(slice_scenes):
            b_lines.extend(
                _format_single_flow_scene_lines(
                    sc,
                    fallback_idx=start_0 + offset + 1,
                    niche=niche,
                    cinema_preset=cinema_preset,
                    chars=chars,
                )
            )
        b_lines.append(
            f"POST-BATCH NAMING & ORDER STEP: Once Scenes {int(first_s):02d}–{int(last_s):02d} finish generating, "
            f"rename each generated video clip in the project library to S{int(first_s):02d}..S{int(last_s):02d} "
            f"if your asset tools allow renaming — AND reply with a clean numbered list mapping "
            f"Scene {int(first_s):02d} through Scene {int(last_s):02d} to each clip's exact Flow display title."
        )
        batches.append({
            "batch_num": b_num,
            "total_batches": num_batches,
            "start_scene": int(first_s),
            "end_scene": int(last_s),
            "scene_count": len(slice_scenes),
            "attached_count": attached_in_batch,
            "label": f"Batch {b_num} ({int(first_s):02d}–{int(last_s):02d})",
            "prompt_text": "\n".join(b_lines).strip(),
        })

    spotter_rows = build_flow_scene_spotter_rows(scenes, chars, batch_size=batch_size)
    phase3_short_prompt = format_flow_phase3_short_video_prompt(
        topic=topic,
        niche=niche,
        character_bible=character_bible,
        scenes=scenes,
        cinema_preset=cinema_preset,
        character_anchor_prompt=character_anchor_prompt,
    )
    phase3_sew_prompt = format_flow_phase3_sew_prompt(topic=topic, total_scenes=total_scenes)
    phase4_thumbnails_prompt = format_flow_phase4_thumbnails_prompt(
        topic=topic,
        niche=niche,
        character_bible=character_bible,
        character_anchor_prompt=character_anchor_prompt,
        thumbnail_hook_headline=thumbnail_hook_headline,
        thumbnail_badge_label=thumbnail_badge_label,
        thumbnail_graphic_concept=thumbnail_graphic_concept,
        language_tone=language_tone,
        cinema_preset=cinema_preset,
    )
    kickoff_txt = format_flow_agent_kickoff_prompt(
        topic=topic,
        total_scenes=total_scenes,
        character_bible=character_bible,
        character_anchor_prompt=character_anchor_prompt,
        batch_size=batch_size,
        cinema_preset=cinema_preset,
        niche=niche,
    )
    return {
        "characters": chars,
        "memory": memory_txt,
        "phase1_prompt": phase1_prompt,
        "batches": batches,
        "spotter_rows": spotter_rows,
        "phase3_short_prompt": phase3_short_prompt,
        "phase3_sew_prompt": phase3_sew_prompt,
        "phase4_thumbnails_prompt": phase4_thumbnails_prompt,
        "kickoff": kickoff_txt,
    }


def format_flow_prompts_export_txt(
    topic: str,
    niche: str,
    character_bible: str,
    scenes: List[Any],
    cinema_preset: Optional[str] = None,
    character_anchor_prompt: str = "",
    batch_size: int = 6,
    *,
    thumbnail_hook_headline: str = "",
    thumbnail_badge_label: str = "",
    thumbnail_graphic_concept: str = "",
    language_tone: str = "",
) -> str:
    """
    Exports a Holistic 4-Phase Google Flow Agent Master Production Blueprint (.txt):
    - Phase 1: Dedicated studio reference portrait prompt for EVERY parsed character (`Characters` lock)
    - Phase 2: All scenes cleanly grouped into batches of 6 (`Omni 1.2 Flash` / `Veo 3.1`, Foley-only, PG-13 safe)
    - Phase 3: Sewing prompt to assemble all clips in Flow's `Scenes` builder into ONE 16:9 master MP4
    - Phase 4: Thumbnail prompts for BOTH 16:9 Long Video & 9:16 Shorts covers (`Nano Banana Pro`)
    """
    chars = parse_characters_from_bible(character_bible, character_anchor_prompt, cinema_preset=cinema_preset, niche=niche)
    memory_block = format_flow_agent_memory_block(
        topic=topic,
        niche=niche,
        character_bible=character_bible,
        cinema_preset=cinema_preset,
        character_anchor_prompt=character_anchor_prompt,
    )
    total_scenes = len(scenes)
    num_batches = max(1, (total_scenes + batch_size - 1) // batch_size)

    lines: List[str] = [
        "==============================================================================",
        "OMNI STUDIO -> GOOGLE FLOW AGENT HOLISTIC 4-PHASE PRODUCTION FILE",
        f"Topic: {topic} | Category: {niche} | Total Scenes: {total_scenes} ({num_batches} Batches of {batch_size})",
        "==============================================================================",
        "AGENT EXECUTION PROTOCOL (READ BEFORE GENERATING):",
        "- VIDEO MODEL: Use Omni 1.2 Flash (8s, 16:9, 1 output) for character-referenced scenes,",
        "  and Veo 3.1 or Omni 1.2 Flash (8s, 16:9, 1 output) for pure scenery scenes.",
        "- IMAGES & THUMBNAILS: Nano Banana Pro (1 output each).",
        "- SAFETY: Keep 'Confirm before generating' = Always so credits are confirmed per batch.",
        "- AUDIO: Realistic physical foley ONLY. Strictly NO spoken dialogue, NO singing, NO music",
        "  (OMNI STUDIO enriches the final stitched video with locked Hindi/English narration, continuous BGM & captions).",
        "- VISUALS: PG-13 epic cinema, single unbroken 8s shot per scene, ZERO cameras/tripods/film crew, ZERO text.",
        "- DELIVERABLES TO DOWNLOAD & UPLOAD TO OMNI STUDIO STEP 3:",
        "  1) final_flow_video_16x9.mp4 (from Phase 3 Scenes sew)",
        "  2) thumbnail_16x9.png        (from Phase 4)",
        "  3) thumbnail_9x16.png        (from Phase 4)",
        "",
        "--- PROJECT MEMORY SUMMARY (ALSO PASTE INTO 'Agent settings -> Memory') ---",
        memory_block,
        "==============================================================================",
        "",
    ]

    if chars:
        lines.extend([
            "==============================================================================",
            f"PHASE 1 — GENERATE & SAVE {len(chars)} LOCKED CHARACTER(S) FIRST (THEN STOP FOR APPROVAL)",
            "Instructions for Flow Agent: Generate 1 reference portrait per character below using",
            "Nano Banana Pro (16:9, 1 output each), save each into the project's 'Characters' library",
            "with the exact @Name below, and PAUSE for user face approval before starting Phase 2.",
            "==============================================================================",
            "",
        ])
        for c_idx, ch in enumerate(chars, start=1):
            lines.extend([
                f"CHARACTER {c_idx}: {ch['name']}  |  Save in Characters as: {ch['tag']}",
                "PORTRAIT PROMPT:",
                ch["portrait_prompt"],
                "",
            ])

    lines.extend([
        "==============================================================================",
        f"PHASE 2 — SEQUENTIAL VIDEO QUEUE ({total_scenes} SCENES IN {num_batches} BATCHES OF {batch_size})",
        "Instructions for Flow Agent: Generate ONLY ONE BATCH AT A TIME unless the user explicitly",
        "says 'generate all remaining batches'. For each scene, obey ATTACH CHARACTERS strictly:",
        "- If @Character tag(s) are listed -> use Omni 1.2 Flash + attach ONLY those saved Character(s).",
        "- If 'NONE' is listed -> pure Text-to-Video (do NOT attach any Character reference).",
        "==============================================================================",
        "",
    ])

    for idx_0, sc in enumerate(scenes):
        if idx_0 % batch_size == 0:
            b_num = (idx_0 // batch_size) + 1
            b_start = idx_0 + 1
            b_end = min(total_scenes, idx_0 + batch_size)
            lines.extend([
                f"#################### BATCH {b_num} OF {num_batches} (SCENES {b_start:02d} - {b_end:02d}) ####################",
                "",
            ])
        lines.extend(
            _format_single_flow_scene_lines(
                sc,
                fallback_idx=idx_0 + 1,
                niche=niche,
                cinema_preset=cinema_preset,
                chars=chars,
            )
        )

    lines.extend([
        "==============================================================================",
        "PHASE 3 — GENERATE 2 NATIVE 9:16 VERTICAL HOOK SHORT CLIPS (16s TOTAL)",
        "==============================================================================",
        format_flow_phase3_short_video_prompt(
            topic=topic,
            niche=niche,
            character_bible=character_bible,
            scenes=scenes,
            cinema_preset=cinema_preset,
            character_anchor_prompt=character_anchor_prompt,
        ),
        "",
        "==============================================================================",
        "SCENEBUILDER STITCHING GUIDE (MANUAL FLOW UI STEP)",
        "==============================================================================",
        format_flow_phase3_sew_prompt(topic=topic, total_scenes=total_scenes),
        "",
        "==============================================================================",
        "PHASE 4 — GENERATE BOTH 16:9 & 9:16 THUMBNAILS (NANO BANANA PRO)",
        "==============================================================================",
        format_flow_phase4_thumbnails_prompt(
            topic=topic,
            niche=niche,
            character_bible=character_bible,
            character_anchor_prompt=character_anchor_prompt,
            thumbnail_hook_headline=thumbnail_hook_headline,
            thumbnail_badge_label=thumbnail_badge_label,
            thumbnail_graphic_concept=thumbnail_graphic_concept,
            language_tone=language_tone,
        ),
        "",
        "==============================================================================",
        "FINAL STEP: Download (1) final_flow_video_16x9.mp4, (2) thumbnail_16x9.png, and",
        "(3) thumbnail_9x16.png -> Upload all 3 in OMNI STUDIO Step 3 ('Upload Sewn Flow Video')",
        "to automatically add Hindi/English Voiceover, Continuous Devotional BGM, Active Captions,",
        "and the 10-20s Hook Short (~Rs 15), then publish straight to YouTube in Step 4!",
        "==============================================================================",
    ])

    return "\n".join(lines)


def get_niche_profile(niche: str) -> Dict[str, Any]:
    return NICHE_VISUAL_PROFILES.get(niche, DEFAULT_NICHE_PROFILE)


def get_language_voice_profile(language_tone: str) -> Dict[str, str]:
    low = (language_tone or "").lower()
    if "hinglish" in low:
        return {
            "language_code": "hi-IN",
            "youtube_code": "hi",
            "gemini_voice": "Orus",
            "chirp3_voice": "hi-IN-Chirp3-HD-Orus",
            "edge_voice": "hi-IN-MadhurNeural",
            "edge_fallback": "en-IN-PrabhatNeural",
            "edge_rate": "+6%",
            "edge_pitch": "-6Hz",
            "style_prompt": (
                "Rich, resonant, affectionate mature Indian Hindi/Hinglish storyteller speaking natural conversational "
                "Hinglish with genuine human breath, warmth, and vivid YouTube storytelling energy — strictly natural "
                "human voice, NEVER sluggish or robotic."
            ),
        }
    if "hindi" in low:
        return {
            "language_code": "hi-IN",
            "youtube_code": "hi",
            "gemini_voice": "Orus",
            "chirp3_voice": "hi-IN-Chirp3-HD-Orus",
            "edge_voice": "hi-IN-MadhurNeural",
            "edge_fallback": "en-IN-PrabhatNeural",
            "edge_rate": "+6%",
            "edge_pitch": "-6Hz",
            "style_prompt": (
                "Rich, resonant, affectionate mature Indian Hindi narrator telling a sacred story with natural human "
                "breath, warmth, crisp pacing, and vivid storytelling energy — strictly authentic human narrator, "
                "NEVER slow, dragging, or robotic."
            ),
        }
    extra_map = [
        (("german", "deutsch", "de-de"), "de-DE", "de", "de-DE-ChristophNeural", "de-DE-TanjaNeural", "Crisp, authoritative German documentary narrator."),
        (("french", "français", "francais", "fr-fr"), "fr-FR", "fr", "fr-FR-YvesNeural", "fr-FR-YvetteNeural", "Engaging, dynamic French YouTube explainer narrator."),
        (("latam", "es-mx", "latino", "es-419"), "es-MX", "es-419", "es-MX-JorgeNeural", "es-MX-DaliaNeural", "Energetic, warm Latin American Spanish YouTube storyteller."),
        (("spanish", "español", "espanol", "es-es"), "es-ES", "es", "es-ES-AlvaroNeural", "es-ES-ElviraNeural", "Clear, charismatic Castilian Spanish YouTube narrator."),
        (("italian", "italiano", "it-it"), "it-IT", "it", "it-IT-DiegoNeural", "it-IT-IsabellaNeural", "Expressive, engaging Italian documentary narrator."),
        (("brazil", "pt-br", "brasileiro"), "pt-BR", "pt-BR", "pt-BR-AntonioNeural", "pt-BR-FranciscaNeural", "High-energy Brazilian Portuguese YouTube narrator."),
        (("portuguese", "português", "portugues", "pt-pt"), "pt-PT", "pt-PT", "pt-PT-DuarteNeural", "pt-PT-RaquelNeural", "Clear European Portuguese documentary narrator."),
        (("tamil", "தமிழ்", "ta-in"), "ta-IN", "ta", "ta-IN-ValluvarNeural", "ta-IN-PallaviNeural", "Expressive, engaging Tamil YouTube storyteller."),
        (("telugu", "తెలుగు", "te-in"), "te-IN", "te", "te-IN-MohanNeural", "te-IN-ShrutiNeural", "Dynamic, clear Telugu YouTube storyteller."),
        (("bengali", "বাংলা", "bn-in"), "bn-IN", "bn", "bn-IN-BashkarNeural", "bn-IN-TanishaaNeural", "Warm, expressive Bengali YouTube narrator."),
        (("marathi", "मराठी", "mr-in"), "mr-IN", "mr", "mr-IN-ManoharNeural", "mr-IN-AarohiNeural", "Clear, authoritative Marathi YouTube narrator."),
        (("kannada", "ಕನ್ನಡ", "kn-in"), "kn-IN", "kn", "kn-IN-GaganNeural", "kn-IN-SapnaNeural", "Warm, expressive Kannada YouTube storyteller."),
    ]
    for tokens, lcode, yt_code, v_pri, v_fb, st_prompt in extra_map:
        if any(tok in low for tok in tokens):
            g_voice = "Orus" if lcode.endswith("-IN") else "Charon"
            return {
                "language_code": lcode,
                "youtube_code": yt_code,
                "gemini_voice": g_voice,
                "chirp3_voice": f"{lcode}-Chirp3-HD-{g_voice}",
                "edge_voice": v_pri,
                "edge_fallback": v_fb,
                "style_prompt": st_prompt,
            }
    # Reference-channel US English creator narrator profiles — modern Multilingual HD voices at 0Hz pitch (zero phase-vocoder warble!)
    if "fireship" in low or "bytebytego" in low or "system design" in low:
        return {
            "language_code": "en-US",
            "youtube_code": "en",
            "gemini_voice": "Algenib",
            "chirp3_voice": "en-US-Chirp3-HD-Fenrir",
            "edge_voice": "en-US-AndrewMultilingualNeural",
            "edge_fallback": "en-US-BrianMultilingualNeural",
            "edge_rate": "-1%",
            "edge_pitch": "+0Hz",
            "style_prompt": (
                "Warm, crisp, conversational American senior systems architect explaining engineering cleanly. "
                "Natural studio-mic presence, smooth continuous multi-sentence phrasing, "
                "clear enunciation — authentic human warmth, NEVER robotic or stiff."
            ),
        }
    if "plain bagel" in low or "money & macro" in low or "finance & macro" in low:
        return {
            "language_code": "en-US",
            "youtube_code": "en",
            "gemini_voice": "Charon",
            "chirp3_voice": "en-US-Chirp3-HD-Charon",
            "edge_voice": "en-US-BrianMultilingualNeural",
            "edge_fallback": "en-US-AndrewMultilingualNeural",
            "edge_rate": "-1%",
            "edge_pitch": "+0Hz",
            "style_prompt": (
                "Calm, steady, trustworthy North American personal finance narrator. "
                "Warm natural voice, smooth conversational pacing, clear emphasis on dollar numbers, "
                "studio podcast intimacy — strictly natural human speech, zero robotic cadence."
            ),
        }
    if "3blue1brown" in low or "veritasium" in low or "science & physics" in low:
        return {
            "language_code": "en-US",
            "youtube_code": "en",
            "gemini_voice": "Orus",
            "chirp3_voice": "en-US-Chirp3-HD-Orus",
            "edge_voice": "en-US-BrianMultilingualNeural",
            "edge_fallback": "en-US-AndrewMultilingualNeural",
            "edge_rate": "-1%",
            "edge_pitch": "+0Hz",
            "style_prompt": (
                "Warm, curious, articulate STEM educator with genuine enthusiasm and clarity. "
                "Smooth continuous conversational phrasing, crystal-clear pronunciation — never robotic."
            ),
        }
    if "wendover" in low or "polymatter" in low or "geopolitics & essays" in low:
        return {
            "language_code": "en-US",
            "youtube_code": "en",
            "gemini_voice": "Alnilam",
            "chirp3_voice": "en-US-Chirp3-HD-Alnilam",
            "edge_voice": "en-US-AndrewMultilingualNeural",
            "edge_fallback": "en-US-BrianMultilingualNeural",
            "edge_rate": "-1%",
            "edge_pitch": "+0Hz",
            "style_prompt": (
                "Deep, authoritative, heavy masculine American documentary baritone narrator. "
                "Rich warm low-end presence, steady human breath and unhurried cinematic essay cadence — "
                "zero synthetic or robotic delivery."
            ),
        }
    return {
        "language_code": "en-US",
        "youtube_code": "en",
        "gemini_voice": "Charon",
        "chirp3_voice": "en-US-Chirp3-HD-Charon",
        "edge_voice": "en-US-ChristopherNeural",
        "edge_fallback": "en-US-BrianMultilingualNeural",
        "edge_rate": "-1%",
        "edge_pitch": "-5Hz",
        "style_prompt": (
            "Deep, heavy, warm masculine American documentary baritone with natural human breath, "
            "relaxed chest gravity, and expressive pauses — never robotic."
        ),
    }


@dataclass
class OmniStudioConfig:
    """Runtime configuration loaded from `.env` and environment variables."""
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    youtube_api_key: str = field(default_factory=lambda: os.getenv("YOUTUBE_API_KEY", "").strip())
    youtube_client_secrets: Path = field(
        default_factory=lambda: Path(os.getenv("YOUTUBE_CLIENT_SECRETS_FILE", "config/credentials/client_secret.json"))
    )
    youtube_token_file: Path = field(
        default_factory=lambda: Path(os.getenv("YOUTUBE_TOKEN_FILE", "config/credentials/youtube_oauth_token.json"))
    )
    youtube_redirect_uri: str = field(
        default_factory=lambda: os.getenv("YOUTUBE_REDIRECT_URI", "http://localhost:8501").strip()
    )
    creator_handle: str = field(default_factory=lambda: os.getenv("CREATOR_HANDLE", "@jwalashiva").strip())
    likeness_dir: Path = field(default_factory=lambda: Path(os.getenv("LIKENESS_DIR", "assets/likeness")))
    projects_dir: Path = field(default_factory=lambda: Path(os.getenv("OMNI_PROJECTS_DIR", "storage/projects")))
    resolution: str = field(default_factory=lambda: os.getenv("OMNI_VIDEO_RESOLUTION", "1080p").strip())
    fps: int = field(default_factory=lambda: int(os.getenv("OMNI_VIDEO_FPS", "24")))
    bgm_duck_db: float = field(default_factory=lambda: float(os.getenv("OMNI_BGM_DUCK_DB", "-13.5")))
    native_foley_duck_db: float = field(default_factory=lambda: float(os.getenv("OMNI_NATIVE_FOLEY_DUCK_DB", "-10.0")))
    hindi_narrator_speed: float = field(default_factory=lambda: float(os.getenv("OMNI_HINDI_NARRATOR_SPEED", "1.10")))
    max_workers: int = field(default_factory=lambda: int(os.getenv("OMNI_MAX_WORKERS", "4")))
    use_cloud_tts_chirp3: bool = field(
        default_factory=lambda: os.getenv("USE_CLOUD_TTS_CHIRP3", "false").strip().lower() in ("1", "true", "yes")
    )
    pexels_api_key: str = field(default_factory=lambda: os.getenv("PEXELS_API_KEY", "").strip())
    pixabay_api_key: str = field(default_factory=lambda: os.getenv("PIXABAY_API_KEY", "").strip())

    def __post_init__(self) -> None:
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.likeness_dir.mkdir(parents=True, exist_ok=True)

    @property
    def series_dir(self) -> Path:
        p = self.projects_dir / "series"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def channel_cast_dir(self) -> Path:
        p = self.projects_dir.parent / "channel_cast"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def has_valid_gemini_key(self) -> bool:
        """Returns True when Vertex AI ADC (if ZERO_GCP_MODE=false) or a valid AI Studio key is available."""
        creds, proj = get_vertex_adc_credentials()
        if creds is not None and proj:
            return True
        eff_key = (self.gemini_api_key if (self.gemini_api_key and self.gemini_api_key != "your_gemini_api_key_here") else "") or get_unbilled_flow_gemini_key()
        return bool(eff_key)

    @property
    def active_auth_summary(self) -> str:
        if ZERO_GCP_MODE:
            if (self.gemini_api_key and self.gemini_api_key != "your_gemini_api_key_here") or get_unbilled_flow_gemini_key():
                return "Zero-GCP Mode + Free AI Studio Key ($0 Cloud Billing)"
            return "Zero-GCP Local Flow Mode ($0 Cloud Billing)"
        creds, proj = get_vertex_adc_credentials()
        if creds is not None and proj:
            return f"Vertex AI ADC ({proj} • global)"
        if self.gemini_api_key and self.gemini_api_key != "your_gemini_api_key_here":
            return "AI Studio API Key"
        return "Local Fallback Mode"

    @property
    def likeness_reference_paths(self) -> List[Path]:
        """Returns user's on-disk likeness references (`image_34..36` prioritized, falling back to `image_12..14`)."""
        paths: List[Path] = []
        for fname in ("image_34.png", "image_35.png", "image_36.png", "image_12.png", "image_13.png", "image_14.png"):
            p = self.likeness_dir / fname
            if p.exists():
                paths.append(p)
        return paths

    @property
    def thumbnail_style_sample_path(self) -> Optional[Path]:
        for fname in ("image_37.png", "image_11.png"):
            p = self.likeness_dir / fname
            if p.exists():
                return p
        return None


_VERTEX_ADC_CACHE: Dict[str, Any] = {"checked": False, "creds": None, "project": ""}


def get_vertex_adc_credentials(force_refresh: bool = False) -> Tuple[Optional[GoogleUserCredentials], str]:
    """
    Priority-1 Google AI Ultra / Cloud Credits Auth via Vertex AI ADC.
    Protected by `is_gcp_credit_circuit_breaker_tripped()` so zero calls can ever exceed allotted subscription credits.
    """
    tripped, _reason = is_gcp_credit_circuit_breaker_tripped()
    if tripped:
        return None, ""
    if not force_refresh and _VERTEX_ADC_CACHE["checked"] and _VERTEX_ADC_CACHE["creds"] is not None:
        creds = _VERTEX_ADC_CACHE["creds"]
        try:
            if creds.expired and creds.refresh_token:
                creds.refresh(GoogleAuthRequest())
        except Exception:
            pass
        return creds, str(_VERTEX_ADC_CACHE["project"])

    raw_dict: Optional[Dict[str, Any]] = None

    # 1. Streamlit Cloud Secrets
    try:
        import streamlit as st
        if hasattr(st, "secrets"):
            if "VERTEX_ADC_JSON" in st.secrets:
                val = st.secrets["VERTEX_ADC_JSON"]
                raw_dict = json.loads(val) if isinstance(val, str) else dict(val)
            elif "vertex_adc" in st.secrets:
                raw_dict = dict(st.secrets["vertex_adc"])
    except Exception:
        pass

    # 2. Environment variable JSON
    if raw_dict is None and os.getenv("VERTEX_ADC_JSON", "").strip():
        try:
            raw_dict = json.loads(os.getenv("VERTEX_ADC_JSON", "").strip())
        except Exception:
            pass

    # 3. Local credential files
    if raw_dict is None:
        cand_paths: List[Path] = []
        env_cred = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        if env_cred:
            cand_paths.append(Path(env_cred))
        cand_paths.append(Path("config/credentials/vertex_adc.json"))
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            cand_paths.append(Path(appdata) / "gcloud" / "application_default_credentials.json")
        cand_paths.append(Path.home() / ".config" / "gcloud" / "application_default_credentials.json")

        for p in cand_paths:
            if p.exists():
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    if data.get("type") == "authorized_user" and data.get("refresh_token"):
                        raw_dict = data
                        break
                except Exception:
                    continue

    if raw_dict and raw_dict.get("type") == "authorized_user" and raw_dict.get("refresh_token"):
        try:
            project_id = (
                raw_dict.get("quota_project_id")
                or os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
                or os.getenv("VERTEX_PROJECT_ID", "").strip()
                or "gen-lang-client-0777980903"
            )
            creds = GoogleUserCredentials.from_authorized_user_info(
                raw_dict,
                scopes=["https://www.googleapis.com/auth/cloud-platform"],
            )
            if not creds.valid or creds.expired:
                creds.refresh(GoogleAuthRequest())
            _VERTEX_ADC_CACHE.update({"checked": True, "creds": creds, "project": project_id})
            return creds, project_id
        except Exception as exc:
            logger.warning("Vertex AI ADC credential load/refresh skipped: %s", exc)

    _VERTEX_ADC_CACHE.update({"checked": True, "creds": None, "project": ""})
    return None, ""


def get_genai_client(
    api_key: Optional[str] = None,
    location: str = "global",
    timeout_ms: Optional[int] = None,
) -> genai.Client:
    """
    Returns a `google.genai.Client`:
    - When `ZERO_GCP_MODE=true`, strictly never uses Vertex AI (`vertexai=True`), using only an optional
      unbilled Free-Tier AI Studio key (`GEMINI_API_KEY` or `~/.flow-mcp/gemini-key`) if present.
    - Otherwise Priority 1: Vertex AI ADC (`vertexai=True`, `location='global'`).
    - Always enforces a finite per-request HTTP read timeout (default 90,000 ms) AND `retry_options={"attempts": 1}`
      so `google-genai`'s internal Speakeasy client never honors multi-hour Free-Tier `429 Retry-After` sleeps,
      allowing OmniCreator Studio's own bounded model-fallback loops to fail over immediately.
    """
    eff_timeout_ms = int(timeout_ms or int(os.getenv("GENAI_HTTP_TIMEOUT_MS", "90000") or "90000"))
    no_sdk_retry = {"attempts": 1}
    key = ((api_key or os.getenv("GEMINI_API_KEY", "")).strip())
    if not key or key == "your_gemini_api_key_here":
        key = get_unbilled_flow_gemini_key()
    tripped, reason = is_gcp_credit_circuit_breaker_tripped()
    prefer_ai_studio = tripped or (os.getenv("PREFER_AI_STUDIO_KEY", "").strip().lower() in ("1", "true", "yes"))
    if prefer_ai_studio:
        if key:
            return genai.Client(
                api_key=key,
                http_options={"api_version": "v1beta", "timeout": eff_timeout_ms, "retry_options": no_sdk_retry},
            )
        raise RuntimeError(f"GCP Vertex blocked by subscription guardrail ({reason}) and no Free-Tier AI Studio key is configured.")

    v_creds, v_proj = get_vertex_adc_credentials()
    if v_creds is not None and v_proj:
        return genai.Client(
            vertexai=True,
            credentials=v_creds,
            project=v_proj,
            location=location,
            http_options={"timeout": eff_timeout_ms, "retry_options": no_sdk_retry},
        )

    if key and key != "your_gemini_api_key_here":
        return genai.Client(
            api_key=key,
            http_options={"api_version": "v1beta", "timeout": eff_timeout_ms, "retry_options": no_sdk_retry},
        )
    return genai.Client(
        http_options={"api_version": "v1beta", "timeout": eff_timeout_ms, "retry_options": no_sdk_retry},
    )


_MODEL_402_COOLDOWN: Dict[str, float] = {}
_MODEL_UNAVAILABLE_COOLDOWN: Dict[str, float] = {}


def _is_specialized_media_interaction(models: List[str], kwargs: Dict[str, Any]) -> bool:
    rf = kwargs.get("response_format")
    if isinstance(rf, dict) and str(rf.get("type") or "").lower() in ("audio", "image", "video"):
        return True
    for m in models or []:
        ml = str(m or "").lower()
        if any(tok in ml for tok in ("-tts", "lyria", "image", "nano-banana", "imagen", "veo", "omni", "transcribe")):
            return True
    return False


def _is_tts_interaction(models: List[str], kwargs: Dict[str, Any]) -> bool:
    for m in models or []:
        if "-tts" in str(m or "").lower():
            return True
    return False


def call_interaction_with_fallback(
    client: genai.Client,
    *,
    models: List[str],
    max_retries: int = 3,
    base_delay: float = 1.8,
    **kwargs: Any,
) -> Any:
    """
    Calls `client.interactions.create(...)` with strict model enforcement:
      - ALL text/reasoning LLM calls are permanently locked to `gemini-4-neon` with
        `generation_config.thinking_level = 'xhigh'` and ZERO fallback to any other model.
        Raises `ModelUnavailableError` with a clear user-facing message on failure.
      - ALL TTS calls are permanently locked to `TTS_EXPRESSIVE_MODEL` (`gemini-3.8-flash-tts`)
        with ZERO fallback to Flash-Lite TTS or Edge-TTS. Raises `VoiceModelUnavailableError`.
      - Image/music/transcribe calls retain their specialized media model list without thinking_level.
    """
    is_media = _is_specialized_media_interaction(models, kwargs)
    is_tts = _is_tts_interaction(models, kwargs)

    call_kwargs = dict(kwargs)
    active_llm_model, active_thinking = get_active_app_llm_selection()
    if not is_media:
        # Strict single-model lock: user's selected Vertex/Gemini model ONLY (default gemini-4-neon, xhigh) — ZERO silent fallback!
        ordered_models = [active_llm_model]
        gen_cfg = dict(call_kwargs.get("generation_config") or {})
        gen_cfg["thinking_level"] = active_thinking
        call_kwargs["generation_config"] = gen_cfg
    elif is_tts:
        # Strict TTS model lock: defined TTS_EXPRESSIVE_MODEL ONLY — zero fallback!
        ordered_models = [resolve_current_model(TTS_EXPRESSIVE_MODEL, "gemini-3.8-flash-tts")]
    else:
        ordered_models = list(dict.fromkeys([m for m in models if m]))

    last_err: Optional[Exception] = None
    for model_name in ordered_models:
        for attempt in range(1, max_retries + 1):
            try:
                return client.interactions.create(model=model_name, **call_kwargs)
            except Exception as exc:
                last_err = exc
                err_str = str(exc)
                err_low = err_str.lower()
                # Non-retryable tier / quota / permission / billing / invalid-model failures
                is_hard_unavail = any(
                    tok in err_low
                    for tok in (
                        "402",
                        "prepayment credits",
                        "billing",
                        "403",
                        "permission_denied",
                        "404",
                        "not found",
                        "invalid model",
                        "unsupported",
                        "limit: 0",
                        "perday",
                        "per_day",
                        "daily",
                        "requests_per_day",
                        "api_key_invalid",
                        "invalid api key",
                    )
                )
                if is_hard_unavail:
                    logger.error("Model '%s' unavailable/blocked: %s", model_name, err_str[:300])
                    break
                if attempt < max_retries:
                    delay = min(20.0, base_delay * (2 ** (attempt - 1)))
                    logger.warning("Retry %d/%d for %s after transient error: %s", attempt, max_retries, model_name, err_str[:220])
                    time.sleep(delay)

    detail = str(last_err or "Unknown API error")[:420]
    if not is_media:
        raise ModelUnavailableError(
            f"Selected model '{active_llm_model}' (thinking_level='{active_thinking}') "
            f"is not available on the active API key/tier. Silent fallback to other models is disabled.\n"
            f"API response: {detail}\n"
            f"Action: Route this job to Antigravity Workflow (`Gemini Neon (XHigh)`), or configure a paid/enabled "
            f"Gemini API key or Vertex AI tier that has access to `{active_llm_model}`."
        ) from last_err
    if is_tts:
        tts_name = ordered_models[0] if ordered_models else TTS_EXPRESSIVE_MODEL
        raise VoiceModelUnavailableError(
            f"Required voice model '{tts_name}' is unavailable or rate-limited. "
            f"Edge-TTS and lower voice fallbacks are permanently disabled.\n"
            f"API response: {detail}\n"
            f"Action: Check your Gemini API key (`~/.flow-mcp/gemini-key` or `GEMINI_API_KEY`) and quota for `{tts_name}`, then retry."
        ) from last_err
    if last_err:
        raise last_err
    raise RuntimeError("No media model succeeded for interaction.")


def get_free_stock_api_keys(
    db: Any = None,
    config: Optional[OmniStudioConfig] = None,
) -> Tuple[str, str]:
    """Resolves optional free-tier Pexels and Pixabay API keys from SQLite settings, config, or env."""
    cfg = config or OmniStudioConfig()
    pexels_key = ""
    pixabay_key = ""
    if db is not None:
        try:
            pexels_key = str(db.get_setting("pexels_api_key", "") or "").strip()
            pixabay_key = str(db.get_setting("pixabay_api_key", "") or "").strip()
        except Exception:
            pass
    if not pexels_key:
        pexels_key = (cfg.pexels_api_key or os.getenv("PEXELS_API_KEY", "")).strip()
    if not pixabay_key:
        pixabay_key = (cfg.pixabay_api_key or os.getenv("PIXABAY_API_KEY", "")).strip()
    return pexels_key, pixabay_key


def sanitize_slug(text: str, max_len: int = 44) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip()).strip("_").lower()
    return cleaned[:max_len] or "omni_project"


def format_timestamp(seconds: float) -> str:
    sec_int = max(0, int(round(seconds)))
    mins, secs = divmod(sec_int, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


# ==============================================================================
# REVERENT DEITY HONORIFICS POST-PROCESSOR (Scripts, Narration, Captions, Dubs)
# ==============================================================================
_DEV_B = r"(?<![\u0900-\u097F])"
_DEV_E = r"(?![\u0900-\u097F])"

_DEITY_HONORIFIC_RULES: Tuple[Tuple[re.Pattern[str], str], ...] = (
    # --- English rules (case-sensitive on exact title case so 'RAM'/'ram' are never touched) ---
    (re.compile(r"\b(Bal|Baal)\s+(?!Shri\s+|Shree\s+|Sri\s+)Krishna\b"), r"\1 Shri Krishna"),
    (re.compile(r"(?<!Shri )(?<!Shree )(?<!Sri )(?<!Bhagwan )(?<!Lord )(?<!Bal )(?<!Baal )(?<!Little )(?<!Radha )\bKrishna\b(?!paksha|Paksha)"), "Shri Krishna"),
    (re.compile(r"(?<!Shri )(?<!Shree )(?<!Sri )(?<!Lord )(?<!Bhagwan )\bBalarama\b"), "Shri Balarama"),
    (re.compile(r"(?<!Maa )(?<!Mata )(?<!Maiya )\bYashoda\b(?! Maa| Maiya| Ji)"), "Maa Yashoda"),
    (re.compile(r"(?<!Maa )(?<!Mata )(?<!Shri )(?<!Shree )(?<!Sri )\bRadha\b(?! Rani| Ji|-| Krishna| Shri)"), "Radha Rani"),
    (re.compile(r"(?<!Shri )(?<!Shree )(?<!Sri )(?<!Lord )(?<!Bhagwan )(?<!Bal )(?<!Baal )\bHanuman\b(?! Ji| Chalisa| Jayanti)"), "Shri Hanuman"),
    (re.compile(r"(?<!Bhagwan )(?<!Lord )(?<!Shri )(?<!Shree )(?<!Maha )\bShiva\b(?! Ji| ji|ling|ratri| Puran|puran)"), "Bhagwan Shiv"),
    (re.compile(r"(?<!Bhagwan )(?<!Lord )(?<!Shri )(?<!Shree )(?<!Maha )\bVishnu\b(?! Puran|puran| Ji)"), "Bhagwan Vishnu"),
    (re.compile(r"(?<!Lord )(?<!Bhagwan )(?<!Shri )(?<!Shree )\bBrahma\b(?! Ji| Vimohana|stra|nd|charya| Puran)"), "Lord Brahma"),
    (re.compile(r"(?<!Lord )(?<!Devraj )(?<!Bhagwan )\bIndra\b(?! Dev| dev|prastha|dhanush|jal|loka| Ji)"), "Indra Dev"),
    (re.compile(r"(?<!Shri )(?<!Shree )(?<!Sri )(?<!Lord )(?<!Bhagwan )\b(Ganesha|Ganesh)\b(?! Ji| Chaturthi| Utsav)"), "Shri Ganesh"),
    (re.compile(r"(?<!Maa )(?<!Mata )(?<!Devi )(?<!Goddess )\bDurga\b(?! Maa| Puja| Ji)"), "Maa Durga"),
    (re.compile(r"(?<!Maa )(?<!Mata )(?<!Devi )(?<!Goddess )\bLakshmi\b(?! Maa| Puja| Ji)"), "Maa Lakshmi"),
    (re.compile(r"(?<!Maa )(?<!Mata )(?<!Devi )(?<!Goddess )\bSaraswati\b(?! Maa| Puja| Ji)"), "Maa Saraswati"),
    (re.compile(r"(?<!Maa )(?<!Mata )(?<!Devi )\bSita\b(?! Ram| Maa| Mata| Ji)"), "Mata Sita"),
    # --- Hindi / Devanagari rules (strict Devanagari boundaries prevent mangling रामायण, शिवलिंग, ब्रह्मांड, etc.) ---
    (re.compile(rf"{_DEV_B}बाल\s+कृष्ण{_DEV_E}"), "बाल श्रीकृष्ण"),
    (re.compile(rf"(?<!श्री )(?<!बाल )(?<!भगवान )(?<!प्रभु )(?<!राधा ){_DEV_B}कृष्ण{_DEV_E}"), "श्रीकृष्ण"),
    (re.compile(rf"(?<!श्री ){_DEV_B}बलराम{_DEV_E}(?!\s+जी)"), "बलराम जी"),
    (re.compile(rf"(?<!माँ )(?<!माता )(?<!मैया ){_DEV_B}यशोदा{_DEV_E}(?!\s+(?:मैया|माँ|जी))"), "माँ यशोदा"),
    (re.compile(rf"(?<!श्री )(?<!माँ ){_DEV_B}राधा{_DEV_E}(?!\s+(?:रानी|जी|कृष्ण)|-)"), "राधा रानी"),
    (re.compile(rf"(?<!श्री )(?<!बाल )(?<!भगवान ){_DEV_B}हनुमान{_DEV_E}(?!\s+(?:जी|चालीसा|जयंती))"), "हनुमान जी"),
    (re.compile(rf"(?<!भगवान )(?<!श्री )(?<!प्रभु ){_DEV_B}शिव{_DEV_E}(?!\s+(?:जी|शंभू|पुराण))"), "भगवान शिव"),
    (re.compile(rf"(?<!भगवान )(?<!श्री )(?<!प्रभु ){_DEV_B}विष्णु{_DEV_E}(?!\s+(?:जी|पुराण))"), "भगवान विष्णु"),
    (re.compile(rf"(?<!भगवान )(?<!श्री )(?<!प्रभु ){_DEV_B}ब्रह्मा{_DEV_E}(?!\s+जी)"), "ब्रह्मा जी"),
    (re.compile(rf"(?<!देवराज )(?<!भगवान ){_DEV_B}इंद्र{_DEV_E}(?!\s+(?:देव|जी))"), "इंद्र देव"),
    (re.compile(rf"(?<!श्री )(?<!भगवान ){_DEV_B}गणेश{_DEV_E}(?!\s+(?:जी|चतुर्थी|उत्सव))"), "श्री गणेश जी"),
    (re.compile(rf"(?<!माँ )(?<!माता )(?<!देवी ){_DEV_B}दुर्गा{_DEV_E}(?!\s+(?:माँ|पूजा|जी))"), "माँ दुर्गा"),
    (re.compile(rf"(?<!श्री )(?<!प्रभु )(?<!भगवान )(?<!सीता )(?<!जय ){_DEV_B}राम{_DEV_E}(?!\s+(?:जी|राज्य))"), "प्रभु श्रीराम"),
)

_EN_RAM_RULE = re.compile(
    r"(?<!Shri )(?<!Shree )(?<!Sri )(?<!Prabhu )(?<!Lord )(?<!Bhagwan )(?<!Bal )(?<!Baal )(?<!Parshu )(?<!Sita )(?<!Jai )(?<!Jay )\bRam\b(?! Ji|ayana|navami)"
)


def enforce_deity_honorifics(text: str, *, include_english_ram: bool = False) -> str:
    """
    Deterministically enforces respectful deity honorifics in English & Hindi/Devanagari
    across scripts, TTS narration, ASS/SRT captions, and localized dubs.
    Idempotent and safe around compound/tech words (RAM, Ramayana, रामायण, शिवलिंग, ब्रह्मांड).
    """
    out = str(text or "")
    if not out:
        return out
    for pat, repl in _DEITY_HONORIFIC_RULES:
        out = pat.sub(repl, out)
    if include_english_ram:
        out = _EN_RAM_RULE.sub("Shri Ram", out)
    return out


_NARRATOR_SPEAKER_TOKENS = {"", "narrator", "sutradhar", "सूत्रधार", "storyteller", "host", "voiceover", "vo"}
_KRISHNA_ELDER_OR_PEER_TOKENS = (
    "yashoda", "यशोदा", "nand", "nanda", "नंद", "नन्द", "balarama", "balram", "बलराम", "दाऊ", "dau",
    "rohini", "रोहिणी", "vasudeva", "vasudev", "वसुदेव", "devaki", "देवकी",
    "radha", "राधा", "sudama", "सुदामा", "madhumangal", "मधुमंगल", "sridama", "gopi", "गोपी", "ग्वाल",
)


def is_narrator_speaker(speaker: str) -> bool:
    """Returns True when `speaker` refers to the off-screen Narrator / Sutradhar rather than an in-story character."""
    clean = re.sub(r"[\"'“”‘’\[\]()`:]+", "", str(speaker or "")).strip().lower()
    if clean in _NARRATOR_SPEAKER_TOKENS:
        return True
    return any(tok in clean for tok in ("narrat", "sutradhar", "सूत्रधार", "storyteller", "voiceover"))


def naturalize_character_dialogue(text: str, speaker: str = "") -> str:
    """
    Keeps in-story character dialogue culturally natural (never over-honorific):
      - Removes over-formal 'कान्हा जी' / 'Kanha Ji' / 'लल्ला जी' so parents, elders, older brother
        Balarama, and childhood friends address little Krishna naturally as 'कान्हा' / 'लल्ला'.
      - When spoken by Krishna's parents/elders/older brother/peers, also softens narrator-style
        'बाल श्रीकृष्ण' -> 'कान्हा' if an LLM leaked narrator phrasing into direct family speech.
    """
    out = str(text or "")
    if not out:
        return out
    out = re.sub(rf"{_DEV_B}कान्हा\s+जी{_DEV_E}", "कान्हा", out)
    out = re.sub(rf"{_DEV_B}कन्हैया\s+जी{_DEV_E}", "कन्हैया", out)
    out = re.sub(rf"{_DEV_B}लल्ला\s+जी{_DEV_E}", "लल्ला", out)
    out = re.sub(r"\bKanha\s+[Jj]i\b", "Kanha", out)
    out = re.sub(r"\bKanhaiya\s+[Jj]i\b", "Kanhaiya", out)
    out = re.sub(r"\bLalla\s+[Jj]i\b", "Lalla", out)
    spk_low = str(speaker or "").strip().lower()
    if not spk_low or any(tok in spk_low for tok in _KRISHNA_ELDER_OR_PEER_TOKENS):
        out = re.sub(rf"{_DEV_B}बाल\s+श्री\s*कृष्ण{_DEV_E}", "कान्हा", out)
        out = re.sub(r"\b(?:Bal|Baal)\s+Shri\s+Krishna\b", "Kanha", out)
    return out

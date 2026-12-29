"""
OMNI STUDIO — Zero-Credit Three.js & 2D/3D Code Motion Video Engine (`backend/threejs_video_engine.py`)
=======================================================================================================
Renders high-motion programmatic 2D/3D Canvas motion graphics & Three.js WebGL 3D scene clips
(1280x720 / 1920x1080 / 1080x1920) at $0 video credits using headless Chrome + FFmpeg, enhanced with:
  - 2D/3D Code Motion Graphics Studio (Veritasium / 3Blue1Brown / ByteByteGo / Kurzgesagt look)
  - Automated Pixel-Motion Verification Gate (rejects blank or frozen AI-coded renders automatically)
  - Sample-Accurate Animation-Synced SFX manifests (`.events.json`) for ±1ms audio sync
  - Pure character-free 3D Isometric Voxel & Science Lab diagrams (ZERO Roblox templates)
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from concurrent.futures import wait as futures_wait
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import imageio_ffmpeg

from backend.config import (
    FAST_AGENT_MODEL,
    FRONTIER_LLM_MODEL,
    ModelUnavailableError,
    OmniStudioConfig,
    call_interaction_with_fallback,
    get_fast_models_chain,
    get_frontier_models_chain,
    get_genai_client,
    is_tutorial_video,
    resolve_current_model,
)
from backend.schemas import Agent1Output, Agent2Output, SceneClipSpec
from storage.db import OmniDatabase

logger = logging.getLogger("omni_studio.threejs_engine")

THREEJS_STUDIO_DIR: Path = Path(__file__).resolve().parent.parent / "threejs_studio"
RENDER_SCRIPT_PATH: Path = THREEJS_STUDIO_DIR / "render_scene.mjs"

THREEJS_STYLE_PRESETS: Dict[str, Dict[str, Any]] = {
    "motion_canvas_2d": {
        "label": "✨ 2D/3D Code Motion Graphics Studio (Finance / Tech / History / Explainers · Auto-Synced SFX)",
        "short_name": "Code Motion Studio",
        "description": "Bespoke animated Canvas 2D + 3D-projected motion graphics (Veritasium / ByteByteGo / Kurzgesagt look) with automated pixel-motion verification, AI-coded scene visuals, smooth kinetic diagrams, animated finance/data curves & ±1ms animation-synced SFX ($0 Flow credits).",
        "default_palette": ["#00d4aa", "#38bdf8", "#fbbf24", "#f43f5e"],
    },
    "topperslab_edu_3d": {
        "label": "🔬 2D/3D Science & Tutorials Motion Lab (Circuits, Optics, Math & Step-by-Step · Auto-Synced SFX)",
        "short_name": "2D/3D Motion Lab",
        "description": "High-motion programmatic 2D/3D explainer studio: live circuits, fields, myth-vs-truth slams, zoom cutaways, charts, physics optics, atoms & step-by-step architectures with frame-synced SFX ($0 Flow credits).",
        "default_palette": ["#00d4aa", "#38bdf8", "#fbbf24", "#f43f5e"],
    },
    "pixel_explainer_3d": {
        "label": "🧊 Three.js 3D Isometric Voxel Studio (Modular 3D Blocks & Diagrams)",
        "short_name": "Pixel / Voxel 3D",
        "description": "Clean isometric colorful Three.js 3D voxel stacks, modular architecture blocks & smooth orbital camera motion ($0 Flow credits).",
        "default_palette": ["#00d4aa", "#38bdf8", "#f59e0b", "#a855f7"],
    },
}

TUTORIAL_NON_ROBLOX_STYLES: Tuple[str, ...] = ("topperslab_edu_3d", "motion_canvas_2d", "pixel_explainer_3d")
MOTION_CANVAS_STYLES: Tuple[str, ...] = ("topperslab_edu_3d", "motion_canvas_2d")
_MOTION_VARIANTS: Tuple[str, ...] = (
    "bytebytego_architecture",
    "finance_waterfall_math",
    "geopolitics_map_essay",
    "circuit_poynting_field",
    "myth_vs_truth",
    "particle_zoom_cutaway",
    "system_architecture_flow",
    "finance_growth_curve",
    "data_comparison_race",
    "ac_oscillation_cycle",
    "optics_mirror_lens",
    "atom_quantum",
    "dna_biology",
    "mechanics_forces",
    "vector_equation_lab",
)
_MOTION_CYCLE: Tuple[str, ...] = (
    "bytebytego_architecture",
    "data_comparison_race",
    "finance_waterfall_math",
    "geopolitics_map_essay",
    "system_architecture_flow",
    "myth_vs_truth",
    "particle_zoom_cutaway",
)


def infer_channel_visual_theme(agent1: Agent1Output) -> str:
    """Maps a project's niche, language profile & topic to one of the 4 reference-channel visual themes."""
    blob = f"{agent1.niche or ''} {agent1.language_tone or ''} {agent1.topic or ''}".lower()
    if any(k in blob for k in ("fireship", "bytebytego", "system design", "ai & future tech", "stripe", "kafka", "sql", "redis", "llm", "chatgpt", "microservice", "kubernetes", "api", "database", "coding", "software", "programming")):
        return "bytebytego_tech"
    if any(k in blob for k in ("plain bagel", "money & macro", "whiteboard finance", "finance & investing", "roth ira", "401(k)", "mortgage", "federal reserve", "compound", "tax bracket", "investing", "s&p 500", "stock", "inflation", "hsa")):
        return "plain_bagel_finance"
    if any(k in blob for k in ("wendover", "polymatter", "reallifelore", "history & geopolitics", "geopolitics", "high-speed rail", "panama canal", "chokepoint", "supply chain", "asml", "nvidia monopoly", "boeing", "undersea cable", "shipping", "business & startups")):
        return "wendover_geo"
    return "blue3brown_science"


def _validate_canvas_js_syntax(js_code: str) -> Tuple[bool, str]:
    """Fast (<60ms) local Node check confirming AI-generated JS compiles cleanly inside `new Function('spec','helpers', code)`."""
    node_exe = _find_node_executable()
    if not node_exe:
        return True, ""
    try:
        res = subprocess.run(
            [
                node_exe,
                "-e",
                "const fs=require('fs');const code=fs.readFileSync(0,'utf8');new Function('spec','helpers',code);",
            ],
            input=js_code,
            capture_output=True,
            text=True,
            timeout=6,
        )
        if res.returncode == 0:
            return True, ""
        return False, (res.stderr or res.stdout or "SyntaxError").strip()[:280]
    except Exception as exc:
        return True, str(exc)
_EDU_VARIANTS = (
    "tutorial_pipeline_3d",
    "optics_mirror_lens",
    "atom_quantum",
    "dna_biology",
    "mechanics_forces",
    "math_graph_3d",
)
_LIGHTING_MOODS = ("golden_viral", "daylight_clear", "tropical_overcast", "golden_sunset", "indoor_bright", "tense_night")
_LOOK_PRESETS = ("golden_viral", "vibrant_toy", "cinematic_doc")
_FX_MODES = ("auto", "comic_pop", "clean_cinema")
_CAMERA_SHOTS = ("slow_orbit", "dolly_in", "low_angle_push", "crane_reveal", "pan_tracking", "isometric_float")


def _find_node_executable() -> Optional[str]:
    candidates = [
        os.getenv("OMNI_NODE_EXE", "").strip(),
        shutil.which("node") or "",
        str(Path.home() / ".local" / "node" / "bin" / "node"),
        "/opt/homebrew/bin/node",
        "/usr/local/bin/node",
        "/usr/bin/node",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return str(Path(c))
    return None


def _find_chrome_executable() -> Optional[str]:
    candidates = [
        os.getenv("PLAYWRIGHT_CHROME_PATH", "").strip(),
        str(Path.home() / "Applications" / "Google Chrome.app" / "Contents" / "MacOS" / "Google Chrome"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        shutil.which("chromium-browser") or "",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return str(Path(c))
    return None


def probe_threejs_runtime() -> Dict[str, Any]:
    """Checks whether Node, Three.js, playwright-core, and headless Chrome are ready."""
    node_exe = _find_node_executable()
    chrome_exe = _find_chrome_executable()
    three_ok = (THREEJS_STUDIO_DIR / "node_modules" / "three" / "build" / "three.module.js").exists()
    pw_ok = (THREEJS_STUDIO_DIR / "node_modules" / "playwright-core").exists()
    script_ok = RENDER_SCRIPT_PATH.exists() and (THREEJS_STUDIO_DIR / "scene_stage.html").exists()

    ready = bool(node_exe and chrome_exe and three_ok and pw_ok and script_ok)
    missing: List[str] = []
    if not node_exe:
        missing.append("Node.js")
    if not chrome_exe:
        missing.append("Google Chrome / Chromium")
    if not three_ok or not pw_ok:
        missing.append("threejs_studio npm packages (three, playwright-core)")
    if not script_ok:
        missing.append("threejs_studio/render_scene.mjs")

    return {
        "ready": ready,
        "node_exe": node_exe or "",
        "chrome_exe": chrome_exe or "",
        "three_installed": three_ok,
        "playwright_installed": pw_ok,
        "missing": missing,
    }


def auto_recommend_threejs_style(niche: str, channel_title: str = "", topic: str = "") -> str:
    """Recommends the ideal 2D/3D Code Motion or Three.js style automatically (Roblox templates removed)."""
    blob = f"{niche or ''} {channel_title or ''} {topic or ''}".lower()
    if any(k in blob for k in ("voxel", "isometric", "pixel")):
        return "pixel_explainer_3d"
    if is_tutorial_video(niche=niche, topic=topic, channel_title=channel_title):
        return "topperslab_edu_3d"
    if any(k in blob for k in ("topperslab", "topper", "education", "science", "physics", "chemistry", "biology", "math", "space")):
        return "topperslab_edu_3d"
    return "motion_canvas_2d"


def sanitize_style_for_tutorial(
    style_id: str,
    niche: str = "",
    topic: str = "",
    channel_title: str = "",
) -> str:
    """
    Ensures every scene uses an active non-Roblox Three.js / Code Motion preset.
    Any removed legacy Roblox/Fern style ID is safely coerced to the recommended motion style.
    """
    if style_id in THREEJS_STYLE_PRESETS:
        return style_id
    rec = auto_recommend_threejs_style(niche=niche, channel_title=channel_title, topic=topic)
    logger.info(
        "Legacy/removed style '%s' coerced -> '%s' (Roblox templates removed).",
        style_id,
        rec,
    )
    return rec


def _infer_lighting_mood(blob: str, set_variant: str, scene_index: int) -> str:
    """Selects vivid script-matched lighting so scenes are bright/varied instead of always dark."""
    if any(k in blob for k in ("midnight", "dark of night", "middle of the night", "night raid", "night ambush", "pitch dark")):
        return "tense_night"
    if set_variant in ("embassy_briefing_room", "war_room_map") or any(k in blob for k in ("office", "briefing", "white house", "pentagon", "room", "desk", "meeting", "classified")):
        return "indoor_bright"
    if set_variant == "jungle_patrol" or any(k in blob for k in ("jungle", "monsoon", "rain", "forest", "river", "mist", "viet cong")):
        return "tropical_overcast"
    if any(k in blob for k in ("sunset", "dusk", "evening", "burning", "smoke", "evacuat", "rooftop", "fall of saigon", "final hours")):
        return "golden_sunset"
    # Default bright daylight / sunset alternation — never dark!
    return "daylight_clear" if (scene_index % 3 != 0) else "golden_sunset"


def _build_story_cast(blob: str, set_variant: str, scene_index: int) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Builds 3–4 story-identified Roblox characters with real faction patches & motion paths."""
    is_modern_vietnam = any(
        k in blob
        for k in (
            "vietnam", "saigon", "embassy", "communist", "viet cong", "nva", "hanoi", "huey",
            "helicopter", "american", "u.s.", "us ", "usa", "pentagon", "nixon", "kissinger",
            "ho chi minh", "cold war", "soviet", "marines", "evacuat", "cia", "diplomat",
        )
    )
    if is_modern_vietnam:
        flags = ["us_flag", "vietnam_communist"]
        if set_variant == "embassy_rooftop_evac":
            has_communist = any(k in blob for k in ("communist", "viet cong", "nva", "north vietnam", "hanoi", "red army", "soviet"))
            fourth_char = (
                {"role_label": "COMMUNIST FORCE", "outfit": "communist_soldier", "faction": "communist_star", "prop": "flag_pole", "expression": "determined", "action": "march", "x": 4.4, "z": 0.4, "endX": 2.8, "endZ": 1.6, "rotY": -0.65}
                if has_communist
                else {"role_label": "PRESS", "outfit": "press", "faction": "press", "prop": "clipboard", "expression": "surprised", "action": "walk", "x": 4.2, "z": 0.6, "endX": 2.9, "endZ": 1.7, "rotY": -0.55}
            )
            return [
                {"role_label": "US EMBASSY", "outfit": "us_embassy_officer", "faction": "us_flag", "prop": "briefcase", "expression": "surprised", "action": "evacuate_run", "x": -4.4, "z": 0.4, "endX": -2.4, "endZ": 1.6, "rotY": 0.65},
                {"role_label": "US MARINE", "outfit": "us_soldier", "faction": "us_flag", "prop": "radio", "expression": "determined", "action": "radio_call", "x": -0.9, "z": 1.2, "endX": -0.7, "endZ": 1.7, "rotY": 0.12},
                {"role_label": "DIPLOMAT", "outfit": "us_embassy_officer", "faction": "us_flag", "prop": "clipboard", "expression": "serious", "action": "point_command", "x": 1.2, "z": 1.1, "endX": 1.0, "endZ": 1.6, "rotY": -0.22},
                fourth_char,
            ], flags
        if set_variant == "jungle_patrol":
            return [
                {"role_label": "US SOLDIER", "outfit": "us_soldier", "faction": "us_flag", "prop": "radio", "expression": "determined", "action": "march", "x": -4.2, "z": 0.4, "endX": -2.2, "endZ": 1.5, "rotY": 0.72},
                {"role_label": "US SQUAD", "outfit": "us_soldier", "faction": "us_flag", "prop": "clipboard", "expression": "serious", "action": "march", "x": -1.6, "z": 1.4, "endX": -0.3, "endZ": 2.0, "rotY": 0.55},
                {"role_label": "COMMUNIST FORCE", "outfit": "communist_soldier", "faction": "communist_star", "prop": "flag_pole", "expression": "determined", "action": "march", "x": 4.2, "z": 0.3, "endX": 2.3, "endZ": 1.4, "rotY": -0.72},
                {"role_label": "NVA SCOUT", "outfit": "communist_officer", "faction": "communist_star", "prop": "radio", "expression": "serious", "action": "point_command", "x": 1.5, "z": -0.2, "endX": 1.1, "endZ": 0.9, "rotY": -0.35},
            ], flags
        if set_variant in ("embassy_briefing_room", "war_room_map"):
            return [
                {"role_label": "US AMBASSADOR", "outfit": "us_embassy_officer", "faction": "us_flag", "prop": "clipboard", "expression": "serious", "action": "brief_map", "x": -2.4, "z": 1.4, "endX": -2.0, "endZ": 1.7, "rotY": 0.45},
                {"role_label": "US COMMANDER", "outfit": "us_soldier", "faction": "us_flag", "prop": "radio", "expression": "determined", "action": "point_command", "x": 2.4, "z": 1.4, "endX": 2.0, "endZ": 1.7, "rotY": -0.45},
                {"role_label": "COMMUNIST ENVOY", "outfit": "communist_officer", "faction": "communist_star", "prop": "scroll", "expression": "serious", "action": "talk_gesture", "x": 0.0, "z": -1.8, "endX": 0.1, "endZ": -1.4, "rotY": 0.05},
            ], flags
        # saigon_daylight_street / battlefield_fortress
        return [
            {"role_label": "US EMBASSY", "outfit": "us_embassy_officer", "faction": "us_flag", "prop": "briefcase", "expression": "determined", "action": "walk", "x": -4.2, "z": 0.5, "endX": -2.3, "endZ": 1.6, "rotY": 0.65},
            {"role_label": "US OFFICER", "outfit": "us_soldier", "faction": "us_flag", "prop": "radio", "expression": "serious", "action": "salute" if scene_index % 2 == 0 else "radio_call", "x": -0.8, "z": 0.9, "endX": -0.5, "endZ": 1.5, "rotY": 0.15},
            {"role_label": "COMMUNIST FORCE", "outfit": "communist_soldier", "faction": "communist_star", "prop": "flag_pole", "expression": "determined", "action": "march", "x": 4.2, "z": 0.5, "endX": 2.3, "endZ": 1.6, "rotY": -0.65},
            {"role_label": "PRESS", "outfit": "press", "faction": "press", "prop": "clipboard", "expression": "surprised", "action": "talk_gesture", "x": 1.4, "z": 1.5, "endX": 1.1, "endZ": 1.9, "rotY": -0.35},
        ], flags

    # Ancient / Indian / General Historical Documentary cast
    is_indian = any(k in blob for k in ("india", "hanuman", "ram", "shiva", "ashoka", "mughal", "panipat", "maratha", "sanatan", "dharma"))
    fac_main = "india_flag" if (is_indian and "modern" in blob) else "none"
    return [
        {"role_label": "COMMANDER", "torsoColor": "#b45309", "accentColor": "#fbbf24", "faction": fac_main, "headgear": "turban" if is_indian else "crown", "prop": "scroll", "expression": "determined", "action": "point_command", "x": -2.1, "z": 1.0, "endX": -1.2, "endZ": 0.6, "rotY": 0.45},
        {"role_label": "GUARD", "torsoColor": "#991b1b", "accentColor": "#e2e8f0", "faction": fac_main, "headgear": "helmet", "prop": "spear", "expression": "serious", "action": "march", "x": 2.4, "z": 0.6, "endX": 1.2, "endZ": 0.8, "rotY": -0.65},
        {"role_label": "HISTORIAN", "torsoColor": "#1e3a8a", "accentColor": "#fbbf24", "faction": "none", "headgear": "glasses", "prop": "book", "expression": "determined", "action": "talk_gesture", "x": 0.1, "z": 1.8, "endX": 0.3, "endZ": 1.3, "rotY": -0.15},
    ], [fac_main or "us_flag", "vietnam_communist"]


def _extract_diegetic_props(scene: SceneClipSpec, blob: str) -> Dict[str, Any]:
    """Extracts crisp in-world TV screen headlines, desk document titles & protest sign text from narration."""
    raw_callout = (scene.on_screen_callout or scene.chapter_label or "").strip()
    short_hl = re.sub(r"[^A-Za-z0-9\s\-\.\']", "", raw_callout).strip().upper()[:30]

    if any(k in blob for k in ("lost the war", "u.s. lost", "us lost", "defeat", "fall of saigon", "saigon fell", "saigon falls", "withdraw", "surrender")):
        tv_headline = "U.S. LOSES VIETNAM WAR"
        tv_subline = "SAIGON FALLS · NATION IN SHOCK"
        tv_mood = "defeat"
    elif any(k in blob for k in ("tet offensive", "tet ", "embassy attack", "shocked america")):
        tv_headline = "TET OFFENSIVE SHOCKS U.S."
        tv_subline = "HEAVY FIGHTING REPORTED LIVE"
        tv_mood = "crisis"
    elif any(k in blob for k in ("pentagon papers", "secret", "leak", "lied", "deception")):
        tv_headline = "SECRET WAR FILES LEAKED"
        tv_subline = "PUBLIC TRUST SHATTERED"
        tv_mood = "crisis"
    else:
        tv_headline = short_hl or "VIETNAM WAR BREAKING NEWS"
        tv_subline = "LIVE SPECIAL REPORT · NATION WATCHES"
        tv_mood = "crisis"

    if any(k in blob for k in ("1946", "unread letter", "ho chi minh", "truman")):
        doc_title = "HANOI · 1946"
    elif any(k in blob for k in ("pentagon papers", "classified", "leak")):
        doc_title = "TOP SECRET"
    elif any(k in blob for k in ("treaty", "paris", "accord", "peace")):
        doc_title = "PARIS ACCORDS"
    else:
        doc_title = (short_hl[:18] or "CLASSIFIED MEMO")

    sign_texts = ["END THE WAR", "BRING THEM HOME", "PEACE NOW", "NO MORE WAR"]
    if any(k in blob for k in ("draft", "student", "campus", "kent")):
        sign_texts = ["STOP THE DRAFT", "END THE WAR", "BRING THEM HOME", "PEACE NOW"]

    return {
        "tv_headline": tv_headline,
        "tv_subline": tv_subline,
        "tv_mood": tv_mood,
        "document_title": doc_title,
        "sign_texts": sign_texts,
    }


def _trim_words(text: str, max_len: int) -> str:
    s = re.sub(r"\s+", " ", (text or "").strip())
    if len(s) <= max_len:
        return s
    cut = s[:max_len].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cut if len(cut) >= max(4, max_len // 3) else s[:max_len].rstrip()


def _extract_tutorial_step_labels(scene: SceneClipSpec, callout: str) -> List[str]:
    """Extracts 3 crisp uppercase workflow step badges cleanly at word boundaries."""
    ch = re.sub(r"^(?:chapter|scene)\s*\d+\s*[:.\-—|]?\s*", "", (scene.chapter_label or "").strip(), flags=re.IGNORECASE)
    ch = _trim_words(re.sub(r"[^A-Za-z0-9\s\-\.\+\/$%×]", "", ch).strip().upper(), 22)
    co = _trim_words(re.sub(r"[^A-Za-z0-9\s\-\.\+\/$%×]", "", (callout or "").strip()).strip().upper(), 22)
    idx = int(scene.scene_index or 1)
    step1 = ch or f"STAGE {idx:02d}"
    step2 = co if (co and co != step1) else "CORE MECHANISM"
    step3 = "KEY TAKEAWAY"
    return [step1, step2, step3]


def _infer_motion_variant_and_data(
    scene: SceneClipSpec,
    agent1: Agent1Output,
    *,
    set_variant: str = "",
    prev_motion_variant: str = "",
) -> Tuple[str, Dict[str, Any]]:
    """
    Selects the best high-motion Canvas 2D+3D choreography matching the scene's narration
    (never repeating `prev_motion_variant` back-to-back) and builds structured `motion_data`.
    """
    idx = int(scene.scene_index or 1)
    scene_blob = f"{scene.chapter_label} {scene.voiceover_text} {scene.visual_prompt_veo_omni} {scene.on_screen_callout}".lower()
    topic_blob = f"{agent1.topic} {agent1.niche}".lower()
    full_blob = f"{scene_blob} {topic_blob}"

    # 1. Pick high-motion choreography matching the CURRENT scene's exact narration first
    if any(k in scene_blob for k in ("60 hz", "60hz", "50 hz", "50hz", "alternating current", "ac current", "oscillat", "back and forth", "wiggle", "sine wave", "hertz")):
        mv = "ac_oscillation_cycle"
    elif any(k in scene_blob for k in ("myth", "wrong", "lie", "misconception", "actually", "textbook", "most people think", "not true", "false", "mistake", "busted")):
        mv = "myth_vs_truth"
    elif any(k in scene_blob for k in ("zoom", "inside the wire", "inside", "copper", "lattice", "drift", "microscop", "molecular", "cutaway", "slow crawl", "snail")):
        mv = "particle_zoom_cutaway"
    elif any(k in scene_blob for k in ("poynting", "electromagnetic field", "magnetic field", "electric field", "battery", "light bulb", "lightbulb", "circuit", "switch", "voltage", "current", "electricity")):
        mv = "circuit_poynting_field"
    elif any(k in scene_blob for k in ("compound", "interest", "invest", "stock", "dollar", "money", "finance", "wealth", "million", "portfolio", "return", "roi", "profit", "inflation", "tax", "salary", "dividend", "growth curve", "exponential")):
        mv = "finance_growth_curve"
    elif any(k in scene_blob for k in ("versus", " vs ", "compare", "comparison", "faster", "slower", "ranking", "benchmark", "speed of light", "billion times", "million times", "outperform", "ratio", "speed")):
        mv = "data_comparison_race"
    elif any(k in scene_blob for k in ("mirror", "lens", "optics", "refract", "reflect", "concave", "convex", "focal", "prism")):
        mv = "optics_mirror_lens"
    elif any(k in scene_blob for k in ("atom", "quantum", "nucleus", "proton", "orbital", "electron cloud")):
        mv = "atom_quantum"
    elif any(k in scene_blob for k in ("dna", "helix", "gene", "cell", "protein", "biology", "chromosome")):
        mv = "dna_biology"
    elif any(k in scene_blob for k in ("gear", "torque", "force", "newton", "gravity", "pulley", "engine", "mechanics")):
        mv = "mechanics_forces"
    elif any(k in scene_blob for k in ("equation", "formula", "cross product", "vector", "matrix", "calculus", "theorem", "e = mc", "1/f")):
        mv = "vector_equation_lab"
    elif any(k in scene_blob for k in ("server", "api", "database", "docker", "git", "python", "code", "architecture", "pipeline", "workflow", "algorithm", "deploy", "cache", "queue", "step")):
        mv = "system_architecture_flow"
    elif set_variant in ("optics_mirror_lens", "atom_quantum", "dna_biology", "mechanics_forces"):
        mv = set_variant
    elif any(k in full_blob for k in ("electric", "poynting", "circuit", "voltage")):
        elec_cycle = ("circuit_poynting_field", "myth_vs_truth", "particle_zoom_cutaway", "data_comparison_race", "ac_oscillation_cycle", "vector_equation_lab")
        mv = elec_cycle[(idx - 1) % len(elec_cycle)]
    elif any(k in full_blob for k in ("finance", "money", "invest", "stock", "wealth", "business", "economy", "trading")):
        fin_cycle = ("finance_growth_curve", "myth_vs_truth", "data_comparison_race", "system_architecture_flow")
        mv = fin_cycle[(idx - 1) % len(fin_cycle)]
    else:
        mv = _MOTION_CYCLE[(idx - 1) % len(_MOTION_CYCLE)]

    # Never repeat the exact same motion choreography on two consecutive scenes!
    if prev_motion_variant and mv == prev_motion_variant:
        if mv in _MOTION_CYCLE:
            mv = _MOTION_CYCLE[(_MOTION_CYCLE.index(mv) + 1) % len(_MOTION_CYCLE)]
        else:
            mv = _MOTION_CYCLE[idx % len(_MOTION_CYCLE)]
            if mv == prev_motion_variant:
                mv = _MOTION_CYCLE[(idx + 1) % len(_MOTION_CYCLE)]

    # 2. Extract crisp dynamic text labels for the visual canvas
    clean_ch = re.sub(r"^(?:chapter|scene)\s*\d+\s*[:.\-—|]?\s*", "", (scene.chapter_label or "").strip(), flags=re.IGNORECASE).strip()
    raw_callout = (scene.on_screen_callout or "").strip()
    headline = _trim_words((raw_callout or clean_ch or agent1.topic or f"CONCEPT {idx:02d}").strip().upper(), 34)
    subline = _trim_words((clean_ch or agent1.topic or "VISUAL BREAKDOWN").strip().upper(), 42)

    # STRICT ZERO-FORMULA POLICY: Never inject intimidating algebraic/Greek physics equations
    # onto explainer videos — keep `equation` empty so templates render plain-English takeaways!
    equation = ""

    # Extract crisp bullets directly from spoken narration so every diagram box & bullet panel shows real topic content!
    raw_vo = re.sub(r"<[^>]+>", " ", (scene.voiceover_text or "").strip())
    raw_vo = re.sub(r"\s+", " ", raw_vo).strip()
    vo_clauses = [c.strip(" ,;:-") for c in re.split(r"[.!?]+|,\s+(?=and |but |so |while |where )", raw_vo) if len(c.strip()) >= 12]
    bullets = [_trim_words(c, 68) for c in vo_clauses[:3]] or [
        _trim_words(clean_ch or "Step 1: Input enters pipeline", 62),
        _trim_words(raw_callout or "Step 2: Core engine processes", 62),
        "Step 3: Verified high-speed output",
    ]

    ch_theme = infer_channel_visual_theme(agent1)
    if ch_theme == "bytebytego_tech" and mv in ("system_architecture_flow", "particle_zoom_cutaway", "myth_vs_truth"):
        mv = "bytebytego_architecture" if prev_motion_variant != "bytebytego_architecture" else "data_comparison_race"
    elif ch_theme == "plain_bagel_finance" and mv in ("system_architecture_flow", "finance_growth_curve"):
        mv = "finance_waterfall_math" if prev_motion_variant != "finance_waterfall_math" else "data_comparison_race"
    elif ch_theme == "wendover_geo" and mv not in ("data_comparison_race", "myth_vs_truth"):
        mv = "geopolitics_map_essay" if prev_motion_variant != "geopolitics_map_essay" else "data_comparison_race"

    motion_data: Dict[str, Any] = {
        "theme": ch_theme,
        "headline": headline,
        "subline": subline,
        "equation": equation,
        "bullets": bullets,
        "myth_text": (clean_ch or "OLD ASSUMPTION").upper()[:32],
        "truth_text": (raw_callout or "REAL MECHANISM").upper()[:32],
    }
    return mv, motion_data


def _heuristic_scene_blueprint(
    scene: SceneClipSpec,
    agent1: Agent1Output,
    style_id: str,
    *,
    show_callout: bool = False,
    show_role_badges: bool = False,
    prev_variant: str = "",
    prev_motion_variant: str = "",
) -> Dict[str, Any]:
    """Zero-cost narrative choreographer choosing real story-acted sets, lighting, diegetic props & clean film framing."""
    style_id = sanitize_style_for_tutorial(style_id, niche=agent1.niche, topic=agent1.topic)
    idx = int(scene.scene_index)
    scene_blob = f"{scene.chapter_label} {scene.voiceover_text} {scene.visual_prompt_veo_omni} {scene.on_screen_callout}".lower()
    blob = f"{scene_blob} {agent1.topic}".lower()

    callout = (scene.on_screen_callout or scene.chapter_label or f"SCENE {idx:02d}").strip()
    if len(callout) > 46:
        callout = callout[:43].rstrip() + "..."

    camera_shot = _CAMERA_SHOTS[(idx - 1) % len(_CAMERA_SHOTS)]

    if style_id in MOTION_CANVAS_STYLES:
        if any(k in blob for k in ("mirror", "lens", "optics", "refract", "reflect", "concave", "convex", "focus", "focal", "ray", "light", "prism")):
            set_variant = "optics_mirror_lens"
        elif any(k in blob for k in ("atom", "electron", "proton", "quantum", "nucleus", "chem", "molecule")):
            set_variant = "atom_quantum"
        elif any(k in blob for k in ("dna", "cell", "gene", "bio", "protein", "helix", "organ")):
            set_variant = "dna_biology"
        elif any(k in blob for k in ("gear", "force", "torque", "newton", "motion", "velocity", "gravity", "planet", "orbit", "engine", "pulley")):
            set_variant = "mechanics_forces"
        elif any(k in blob for k in ("graph", "chart", "bar", "matrix", "calculus", "algebra", "equation", "formula", "statistics", "probability", "histogram", "data", "curve", "metric")):
            set_variant = "math_graph_3d"
        elif any(k in blob for k in ("tutorial", "how to", "step", "code", "python", "javascript", "docker", "git", "api", "server", "database", "workflow", "pipeline", "setup", "install", "deploy", "architecture", "system", "node", "app", "web", "sql", "excel", "algorithm", "trading", "strategy")):
            set_variant = "tutorial_pipeline_3d"
        else:
            set_variant = _EDU_VARIANTS[(idx - 1) % len(_EDU_VARIANTS)]
            if set_variant == prev_variant:
                set_variant = _EDU_VARIANTS[idx % len(_EDU_VARIANTS)]

        motion_variant, motion_data = _infer_motion_variant_and_data(
            scene,
            agent1,
            set_variant=set_variant,
            prev_motion_variant=prev_motion_variant,
        )

        return {
            "style_id": style_id,
            "scene_index": idx,
            "channel_visual_theme": infer_channel_visual_theme(agent1),
            "set_variant": set_variant,
            "motion_variant": motion_variant,
            "motion_data": motion_data,
            "lighting_mood": "indoor_bright",
            "palette": THREEJS_STYLE_PRESETS[style_id]["default_palette"],
            "callout": callout,
            "show_callout": bool(show_callout),
            "show_role_badges": bool(show_role_badges),
            "show_presenter": False,
            "no_roblox_characters": True,
            "characters": [],
            "tutorial_steps": _extract_tutorial_step_labels(scene, callout),
            "chapter_label": scene.chapter_label or "2D/3D MOTION EXPLAINER",
            "camera_shot": camera_shot if idx % 3 != 0 else "isometric_float",
        }

    if style_id == "pixel_explainer_3d":
        return {
            "style_id": "pixel_explainer_3d",
            "set_variant": "voxel_blocks",
            "lighting_mood": "daylight_clear",
            "palette": THREEJS_STYLE_PRESETS["pixel_explainer_3d"]["default_palette"],
            "callout": callout,
            "show_callout": bool(show_callout),
            "show_role_badges": False,
            "show_presenter": False,
            "no_roblox_characters": True,
            "characters": [],
            "chapter_label": scene.chapter_label or "3D VOXEL STUDIO",
            "camera_shot": "isometric_float" if idx % 2 == 1 else camera_shot,
        }

    # Default fallback (guaranteed non-Roblox motion_canvas_2d)
    motion_variant, motion_data = _infer_motion_variant_and_data(
        scene,
        agent1,
        set_variant="tutorial_pipeline_3d",
        prev_motion_variant=prev_motion_variant,
    )
    return {
        "style_id": "motion_canvas_2d",
        "scene_index": idx,
        "channel_visual_theme": infer_channel_visual_theme(agent1),
        "set_variant": "tutorial_pipeline_3d",
        "motion_variant": motion_variant,
        "motion_data": motion_data,
        "lighting_mood": "indoor_bright",
        "palette": THREEJS_STYLE_PRESETS["motion_canvas_2d"]["default_palette"],
        "callout": callout,
        "show_callout": bool(show_callout),
        "show_role_badges": False,
        "show_presenter": False,
        "no_roblox_characters": True,
        "characters": [],
        "tutorial_steps": _extract_tutorial_step_labels(scene, callout),
        "chapter_label": scene.chapter_label or "2D/3D MOTION EXPLAINER",
        "camera_shot": camera_shot,
    }


def _is_pure_map_focus_scene(scene: SceneClipSpec, ch_theme: str) -> bool:
    """
    Returns True when a Wendover/Meridian Brief scene should feature our real Natural Earth
    vector map full-screen rather than an AI photographic backdrop.
    """
    if ch_theme != "wendover_geo":
        return False
    blob = f"{scene.chapter_label} {scene.on_screen_callout} {scene.voiceover_text[:220]} {scene.visual_prompt_veo_omni[:220]}".lower()
    map_hits = sum(
        1
        for k in ("map", "corridor", "route", "border", "coast", "geography", "region", "country", "countries", "continent", "network", "chokepoint", "strait", "canal", "california", "europe", "japan", "transcontinental")
        if k in blob
    )
    return map_hits >= 2


_PROGRESSIVE_BLUEPRINT_THEMES: set[str] = set()

_MACRO_FINANCE_BACKDROP_SCENES = (
    "neoclassical white-marble Federal Reserve and central bank facade with grand columns at twilight",
    "modern Wall Street glass bank headquarters tower and grand marble banking hall interior with brass vaults",
    "dignified US Treasury and government capitol finance office interior with marble arches, wooden desk, and warm practical lamps",
    "crisp stacked bundles of physical US dollar banknotes, brushed-gold bullion bars, and metallic treasury coins on dark slate",
)


def is_progressive_blueprint_theme(ch_theme: str) -> bool:
    """
    True ONLY for CoreArc Systems (`bytebytego_tech`) and VectorLab 3D (`blue3brown_science`).
    Explicitly False for Meridian Brief (`wendover_geo`) and MacroCurve Finance (`plain_bagel_finance`).
    """
    return str(ch_theme or "").strip().lower() in _PROGRESSIVE_BLUEPRINT_THEMES


def group_scenes_for_progressive_chains(
    scenes: List[SceneClipSpec],
    max_chain_len: int = 3,
) -> List[List[SceneClipSpec]]:
    """
    Groups contiguous scenes within the same chapter (capped at `max_chain_len`, default 3)
    into progressive Nano Banana 3 edit chains (Base -> Cutaway/Problem -> Solution/Flow).
    """
    cap = max(2, min(4, int(max_chain_len)))
    ordered = sorted(scenes, key=lambda s: int(s.scene_index))
    chains: List[List[SceneClipSpec]] = []
    for sc in ordered:
        chap = (sc.chapter_label or "").strip().lower()
        if chains:
            last = chains[-1]
            last_chap = (last[-1].chapter_label or "").strip().lower()
            contiguous = int(sc.scene_index) == int(last[-1].scene_index) + 1
            if contiguous and len(last) < cap and (not chap or not last_chap or chap == last_chap):
                last.append(sc)
                continue
        chains.append([sc])
    return chains


def build_progressive_blueprint_edit_prompt(
    scene: SceneClipSpec,
    agent1: Agent1Output,
    *,
    step_index: int,
    ch_theme: str,
    aspect_ratio: str = "16:9",
) -> str:
    """
    Builds progressive pixel-locked Nano Banana 3 prompts inspired by `socZgDSzMas`:
      - step 0 (Anchor): Clean photorealistic 3D hero object on a crisp royal-cobalt CAD blueprint mat.
      - step 1 (Edit 0->1): Semi-transparent frosted cutaway exposing the internal problem/heat/bottleneck in orange-red.
      - step 2 (Edit 1->2): Upgraded cutaway revealing glowing electric-cyan (#00D8FF) smooth active flow/cooling/solution.
    """
    ar_lbl = "9:16 vertical portrait" if (aspect_ratio or "").strip() == "9:16" else "16:9 widescreen"
    subject_desc = (scene.visual_prompt_veo_omni or scene.chapter_label or agent1.topic)[:240].strip()
    domain_lbl = "modern AI/computing hardware system" if ch_theme == "bytebytego_tech" else "precision 3D engineering/physics apparatus"

    if step_index <= 0:
        return (
            f"Photorealistic {ar_lbl} 3D engineering close-up of a {domain_lbl} representing '{agent1.topic}' "
            f"({subject_desc}) in its authentic industrial environment, crisp studio rim lighting, sharp metallic detail, shallow depth of field."
        )
    if step_index == 1:
        return (
            f"Keep the exact same camera angle and hero mechanism pixel-locked, making the outer shell translucent frosted glass "
            f"to expose the internal mechanism ({subject_desc}) with warm amber-orange glow highlighting the active stress zone."
        )
    return (
        f"Keep the exact same camera angle and translucent cutaway pixel-locked, transforming the internal mechanism "
        f"into smooth luminous electric-cyan (#00D8FF) cooling and high-speed flow pathways ({subject_desc})."
    )


def generate_progressive_blueprint_chain(
    chain: List[SceneClipSpec],
    agent1: Agent1Output,
    custom_dir: Path,
    *,
    ch_theme: str,
    config: Optional[OmniStudioConfig] = None,
    flow_mcp_url: str = "",
    nano_banana_tier: str = "highest",
    aspect_ratio: str = "16:9",
) -> List[Tuple[int, Optional[Path]]]:
    """
    Runs one sequential Nano Banana 3 edit chain (`step 0 -> step 1 -> step 2`) so every frame
    stays pixel-locked to its anchor object on the royal-cobalt CAD blueprint mat.
    """
    from backend.flow_mcp_bridge import DEFAULT_FLOW_MCP_URL, probe_flow_mcp
    from render_engine.thumbnail_studio import _call_ai_image_generation

    cfg = config or OmniStudioConfig()
    mcp_u = (flow_mcp_url or "").strip() or DEFAULT_FLOW_MCP_URL
    mcp_ok = bool((probe_flow_mcp(mcp_u, fetch_status=False) or {}).get("reachable"))
    custom_dir = Path(custom_dir)
    custom_dir.mkdir(parents=True, exist_ok=True)
    results: List[Tuple[int, Optional[Path]]] = []
    prev_png: Optional[Path] = None

    for step_idx, sc in enumerate(chain):
        s_idx = int(sc.scene_index)
        out_png = custom_dir / f"scene_{s_idx:03d}_backdrop.png"
        if out_png.exists() and out_png.stat().st_size > 12000:
            prev_png = out_png
            results.append((s_idx, out_png))
            continue

        prompt = build_progressive_blueprint_edit_prompt(
            sc,
            agent1,
            step_index=step_idx,
            ch_theme=ch_theme,
            aspect_ratio=aspect_ratio,
        )
        refs = [str(prev_png.resolve())] if (step_idx > 0 and prev_png is not None and prev_png.exists()) else []
        try:
            if not mcp_ok and not cfg.has_valid_gemini_key:
                results.append((s_idx, prev_png))
                continue
            raw_bytes, _eng = _call_ai_image_generation(
                prompt=prompt,
                reference_paths=refs,
                config=cfg,
                nano_banana_tier=nano_banana_tier,
                flow_mcp_url=mcp_u if mcp_ok else "",
                prefer_flow_local=mcp_ok,
                aspect_ratio=(aspect_ratio or "16:9"),
            )
            if mcp_ok and _eng and "flow" not in str(_eng).lower():
                mcp_ok = False
            if raw_bytes and len(raw_bytes) > 8192:
                out_png.write_bytes(raw_bytes)
                prev_png = out_png
                results.append((s_idx, out_png))
            else:
                results.append((s_idx, prev_png))
        except Exception as exc:
            logger.debug("Progressive blueprint step %d (scene %d) skipped: %s", step_idx, s_idx, exc)
            results.append((s_idx, prev_png))
    return results


def _clean_positive_visual_subject(raw_text: str, fallback: str, max_words: int = 30) -> str:
    """Strips negative clauses ('zero...', 'no...', 'never...') and trims to a crisp positive photographic subject."""
    txt = re.sub(r"\s+", " ", str(raw_text or fallback or "").strip())
    # Remove trailing negative clauses like "Zero people, zero hands." or "STRICTLY ZERO ..."
    txt = re.split(r"(?i)\b(?:strictly\s+zero|zero\s+(?:text|people|hands|letters|words|boxes|blue|logos|watermarks)|never\s+show|no\s+on-screen\s+text)\b", txt)[0]
    txt = txt.strip(" ,;:-.")
    words = txt.split()
    if len(words) > max_words:
        txt = " ".join(words[:max_words]).rstrip(" ,;:-.")
    return txt or fallback


def _build_scenic_backdrop_prompt(
    scene: SceneClipSpec,
    agent1: Agent1Output,
    blueprint: Dict[str, Any],
    *,
    aspect_ratio: str = "16:9",
) -> str:
    """Builds a concise 30–45 word purely positive Nano Banana photographic/artistic backdrop prompt."""
    ar_lbl = "Vertical 9:16" if (aspect_ratio or "").strip() == "9:16" else "Widescreen 16:9"
    ch_theme = str(blueprint.get("channel_visual_theme") or infer_channel_visual_theme(agent1))
    niche_low = f"{agent1.niche or ''} {agent1.topic or ''}".lower()
    is_mythic_devotional = any(
        k in niche_low
        for k in ("religious", "devotional", "mytholog", "mahabharat", "ramayan", "ekadashi", "vaikuntha", "vishnu", "shiva", "krishna", "hanuman", "dharm")
    )
    scene_vis = _clean_positive_visual_subject(
        scene.visual_prompt_veo_omni or scene.on_screen_callout or agent1.topic,
        fallback=str(agent1.topic or "cinematic documentary subject"),
        max_words=28,
    )
    mood = blueprint.get("lighting_mood", "daylight_clear")
    mood_desc = {
        "daylight_clear": "high-contrast twilight cinema lighting, deep atmospheric shadows",
        "tropical_overcast": "moody documentary atmosphere, crisp rim lighting",
        "golden_sunset": "warm golden-hour twilight lighting, deep shadow contrast",
        "indoor_bright": "dark-cinema architectural lighting, crisp volumetric rim glow",
        "tense_night": "cinematic night lighting, warm glowing highlights",
    }.get(mood, "dark-cinema documentary lighting, crisp rim highlights")

    if is_mythic_devotional:
        return (
            f"{ar_lbl} full-bleed 2D hand-inked Amar Chitra Katha watercolor graphic-novel illustration of {scene_vis}, "
            f"crisp dark ink outlines, luminous gouache shading, divine golden temple light and rich Vedic colors."
        )
    if ch_theme == "bytebytego_tech":
        return (
            f"{ar_lbl} dark-cinema macro documentary photograph of {scene_vis} in its authentic physical setting, "
            f"{mood_desc}, shallow depth of field, clean atmospheric negative space."
        )
    if ch_theme == "wendover_geo":
        return (
            f"{ar_lbl} dark-editorial aerial and geographic documentary photograph of {scene_vis}, "
            f"{mood_desc}, rich natural textures and clean dark negative space."
        )
    if ch_theme == "blue3brown_science":
        return (
            f"{ar_lbl} photorealistic physics and engineering documentary photograph of {scene_vis} in its natural environment, "
            f"{mood_desc}, sharp 35mm optical clarity and shallow depth of field."
        )
    if ch_theme == "plain_bagel_finance":
        fin_scene = _MACRO_FINANCE_BACKDROP_SCENES[int(getattr(scene, "scene_index", 1) or 1) % len(_MACRO_FINANCE_BACKDROP_SCENES)]
        return (
            f"{ar_lbl} editorial financial documentary photograph of {scene_vis} ({fin_scene}), "
            f"deep midnight-slate shadows, warm gold and emerald rim lighting, shallow depth of field."
        )
    return (
        f"{ar_lbl} dark-cinema architectural documentary photograph of {scene_vis}, "
        f"{mood_desc}, shallow depth of field and clean atmospheric negative space."
    )


def generate_threejs_scenic_backdrop(
    scene: SceneClipSpec,
    agent1: Agent1Output,
    blueprint: Dict[str, Any],
    out_png: Path,
    *,
    config: Optional[OmniStudioConfig] = None,
    flow_mcp_url: str = "",
    nano_banana_tier: str = "highest",
    allow_flow: bool = True,
    aspect_ratio: str = "16:9",
) -> Optional[Path]:
    """
    Generates a bespoke, strictly textless Nano Banana artwork plate (`0 Flow credits` via local Flow MCP,
    or Vertex Nano Banana 3) designed specifically for Three.js WebGL & Motion Graphics animation overlays!
    `allow_flow=False` skips the (sequential) Flow queue and goes straight to parallel Vertex/Gemini image calls.
    """
    out_png = Path(out_png)
    if out_png.exists() and out_png.stat().st_size > 12000:
        return out_png

    cfg = config or OmniStudioConfig()
    prompt = _build_scenic_backdrop_prompt(scene, agent1, blueprint, aspect_ratio=aspect_ratio)
    try:
        from backend.flow_mcp_bridge import DEFAULT_FLOW_MCP_URL, probe_flow_mcp
        from render_engine.thumbnail_studio import _call_ai_image_generation

        mcp_u = (flow_mcp_url or "").strip() or DEFAULT_FLOW_MCP_URL
        mcp_ok = bool(allow_flow and (probe_flow_mcp(mcp_u, fetch_status=False) or {}).get("reachable"))
        if not allow_flow and not cfg.has_valid_gemini_key:
            return None
        raw_bytes, _eng = _call_ai_image_generation(
            prompt=prompt,
            reference_paths=[],
            config=cfg,
            nano_banana_tier=nano_banana_tier,
            flow_mcp_url=mcp_u if allow_flow else "",
            prefer_flow_local=mcp_ok,
            aspect_ratio=(aspect_ratio or "16:9"),
        )
        if raw_bytes and len(raw_bytes) > 8192:
            out_png.parent.mkdir(parents=True, exist_ok=True)
            out_png.write_bytes(raw_bytes)
            return out_png
    except Exception as exc:
        logger.debug("Nano Banana 3D scenic backdrop skipped for scene %d: %s", scene.scene_index, exc)
    return None


BACKDROP_REUSE_MODES: Dict[str, str] = {
    "pairs": "⚖️ Balanced — 1 artwork per 2 scenes (~2x faster)",
    "chapter": "⚡ Fastest — 1 artwork per chapter (~4-5x faster)",
    "unique": "🎨 Max Variety — unique artwork every scene (slowest)",
}


def group_scenes_for_backdrops(
    scenes: List[SceneClipSpec],
    mode: str = "pairs",
) -> List[List[SceneClipSpec]]:
    """
    Groups consecutive scenes that can share one Nano Banana backdrop plate.
    - `unique`: every scene gets its own artwork.
    - `pairs`: consecutive scenes inside the same chapter share one artwork (max 2 per plate).
    - `chapter`: every scene in the same chapter shares one artwork.
    Each scene still gets its own bespoke animated motion-graphics overlay, so visuals keep changing.
    """
    m = (mode or "pairs").strip().lower()
    if m not in BACKDROP_REUSE_MODES:
        m = "pairs"
    ordered = sorted(scenes, key=lambda s: int(s.scene_index))
    if m == "unique":
        return [[s] for s in ordered]
    max_per_group = 2 if m == "pairs" else 10_000
    groups: List[List[SceneClipSpec]] = []
    for sc in ordered:
        chap = (sc.chapter_label or "").strip().lower()
        if groups:
            last = groups[-1]
            last_chap = (last[-1].chapter_label or "").strip().lower()
            contiguous = int(sc.scene_index) == int(last[-1].scene_index) + 1
            if chap and chap == last_chap and contiguous and len(last) < max_per_group:
                last.append(sc)
                continue
        groups.append([sc])
    return groups


class FlowBackdropBatchPrefetcher:
    """
    Generates ALL Nano Banana backdrop plates for a render batch in ONE Google Flow `generate` call
    with `concurrency=4` (0 Flow credits), running in the background while Gemini plans motion code.

    Why: Flow processes separately-submitted jobs strictly one-at-a-time (~60s each with human-like pauses),
    so per-scene submissions serialized a 33-scene video into ~35 minutes of image generation alone.
    One batched wave + backdrop sharing across scene groups cuts that to a few minutes.
    """

    def __init__(
        self,
        groups: List[List[SceneClipSpec]],
        agent1: Agent1Output,
        custom_dir: Path,
        *,
        style_id: str,
        flow_mcp_url: str = "",
        nano_banana_tier: str = "highest",
        project_slug: str = "omni_threejs_bd",
        concurrency: int = 4,
        max_wait_s: int = 1500,
        aspect_ratio: str = "16:9",
    ) -> None:
        self.groups = groups
        self.agent1 = agent1
        self.custom_dir = Path(custom_dir)
        self.style_id = style_id
        self.flow_mcp_url = flow_mcp_url
        self.nano_banana_tier = nano_banana_tier
        self.project_slug = project_slug
        self.concurrency = max(1, min(4, int(concurrency)))
        self.max_wait_s = int(max_wait_s)
        self.aspect_ratio = (aspect_ratio or "16:9").strip() or "16:9"
        self._events: Dict[int, threading.Event] = {}
        self._group_of: Dict[int, List[SceneClipSpec]] = {}
        for grp in groups:
            for sc in grp:
                self._events[int(sc.scene_index)] = threading.Event()
                self._group_of[int(sc.scene_index)] = grp
        self._thread: Optional[threading.Thread] = None
        self.flow_used = False
        self.generated_count = 0
        self.reused_count = 0

    @staticmethod
    def backdrop_path(custom_dir: Path, scene_index: int) -> Path:
        return Path(custom_dir) / f"scene_{int(scene_index):03d}_backdrop.png"

    def covers(self, scene_index: int) -> bool:
        return int(scene_index) in self._events

    def _fan_out_group(self, grp: List[SceneClipSpec], src_png: Path) -> None:
        """Copies a finished group plate to every scene in the group and wakes their waiting planners."""
        for sc in grp:
            s_idx = int(sc.scene_index)
            dst = self.backdrop_path(self.custom_dir, s_idx)
            try:
                if src_png.exists() and (not dst.exists() or dst.stat().st_size < 12000) and dst != src_png:
                    shutil.copyfile(src_png, dst)
                    self.reused_count += 1
            except Exception as exc:
                logger.debug("Backdrop fan-out copy failed for scene %d: %s", s_idx, exc)
            ev = self._events.get(s_idx)
            if ev is not None:
                ev.set()

    def _release_all(self) -> None:
        for ev in self._events.values():
            ev.set()

    def start(self) -> "FlowBackdropBatchPrefetcher":
        self._thread = threading.Thread(target=self._run, name="flow-backdrop-batch", daemon=True)
        self._thread.start()
        return self

    def wait_for(self, scene_index: int, timeout: float) -> Optional[Path]:
        """Blocks the scene planner until its backdrop is ready (or the batch gave up). Returns path if ready."""
        s_idx = int(scene_index)
        ev = self._events.get(s_idx)
        if ev is not None:
            ev.wait(timeout=max(1.0, float(timeout)))
        p = self.backdrop_path(self.custom_dir, s_idx)
        return p if (p.exists() and p.stat().st_size > 12000) else None

    def _run(self) -> None:
        try:
            pending: List[Tuple[List[SceneClipSpec], Path, str]] = []
            for grp in self.groups:
                rep = grp[0]
                rep_png = self.backdrop_path(self.custom_dir, int(rep.scene_index))
                # Reuse any plate already generated for this group (re-renders cost 0 time)
                existing = next(
                    (
                        self.backdrop_path(self.custom_dir, int(s.scene_index))
                        for s in grp
                        if self.backdrop_path(self.custom_dir, int(s.scene_index)).exists()
                        and self.backdrop_path(self.custom_dir, int(s.scene_index)).stat().st_size > 12000
                    ),
                    None,
                )
                if existing is not None:
                    self._fan_out_group(grp, existing)
                    continue
                bp = _heuristic_scene_blueprint(rep, self.agent1, self.style_id)
                bp["channel_visual_theme"] = infer_channel_visual_theme(self.agent1)
                pending.append((grp, rep_png, _build_scenic_backdrop_prompt(rep, self.agent1, bp, aspect_ratio=self.aspect_ratio)))

            if not pending:
                return

            from backend.flow_mcp_bridge import (
                DEFAULT_FLOW_MCP_URL,
                FlowMCPClient,
                _poll_jobs_until_done,
                _save_image_as_png,
            )
            from backend.config import get_flow_nano_banana_models

            client = FlowMCPClient(base_url=(self.flow_mcp_url or "").strip() or DEFAULT_FLOW_MCP_URL)
            if not client.health(timeout=2.0):
                return  # planners fall back to parallel Vertex/Gemini image calls

            self.flow_used = True
            remaining_pending = list(pending)

            # Fast Path: Use Flow's built-in Batch Agent (`/api/agent` — instant `insertText` paste,
            # zero inter-scene pauses, and single Collection ZIP download) when >= 2 plates are needed.
            if len(remaining_pending) >= 2:
                try:
                    batch_prompts = [pr for _g, _p, pr in remaining_pending]
                    ag_res = client.agent_images(
                        project=f"{self.project_slug}_ag",
                        scenes=batch_prompts,
                        aspect_ratio=self.aspect_ratio,
                        download_quality="upscaled",
                        auto_open_project=False,
                    )
                    ag_jobs = [j for j in (ag_res.get("jobs") or []) if isinstance(j, dict) and j.get("id")]
                    if ag_jobs:
                        fin_ag = _poll_jobs_until_done(
                            client,
                            [str(ag_jobs[0]["id"])],
                            timeout_sec=float(self.max_wait_s),
                        )
                        ag_j = fin_ag[0] if fin_ag else {}
                        ag_files = [Path(str(f)) for f in (ag_j.get("files") or []) if f]
                        still_missing: List[Tuple[List[SceneClipSpec], Path, str]] = []
                        for idx_p, (grp, rep_png, pr) in enumerate(remaining_pending):
                            # `agent_images` names outputs `scene-01.<ext>`, `scene-02.<ext>`, ... in exact 1-based scene order
                            stem_tag = f"scene-{idx_p + 1:02d}"
                            matched_fp = next(
                                (fp for fp in ag_files if fp.exists() and fp.stem.lower().startswith(stem_tag)),
                                ag_files[idx_p] if (idx_p < len(ag_files) and len(ag_files) == len(remaining_pending) and ag_files[idx_p].exists()) else None,
                            )
                            if matched_fp is not None and matched_fp.exists():
                                _save_image_as_png(matched_fp, rep_png)
                                self.generated_count += 1
                                self._fan_out_group(grp, rep_png)
                            else:
                                still_missing.append((grp, rep_png, pr))
                        remaining_pending = still_missing
                except Exception as ag_exc:
                    logger.info("Flow Batch Agent prefetch falling back to direct generate: %s", ag_exc)

            if not remaining_pending:
                return

            flow_models = list(get_flow_nano_banana_models(self.nano_banana_tier) or [])
            model_lbl = flow_models[0] if flow_models else ""
            scene_payloads: List[Dict[str, Any]] = []
            for _grp, _png, prompt in remaining_pending:
                payload: Dict[str, Any] = {
                    "prompt": prompt,
                    "type": "image",
                    "aspect_ratio": self.aspect_ratio,
                    "max_credits": 0,
                    "variants": 1,
                    "retries": 1,
                    "download_quality": "upscaled",
                    "on_screen_text": False,
                }
                if model_lbl:
                    payload["model"] = model_lbl
                scene_payloads.append(payload)

            res = client.generate(project=self.project_slug, scenes=scene_payloads, concurrency=self.concurrency)
            jobs = res.get("jobs") if isinstance(res, dict) else []
            jobs = [j for j in (jobs or []) if isinstance(j, dict) and j.get("id")]
            if not jobs:
                return
            job_to_pending: Dict[str, int] = {}
            for pos, j in enumerate(jobs):
                p_idx = pos
                for k in ("scene_index", "index", "scene"):
                    v = j.get(k)
                    if isinstance(v, int) and 0 <= v < len(remaining_pending) and len(jobs) != len(remaining_pending):
                        p_idx = v
                        break
                if p_idx < len(remaining_pending):
                    job_to_pending[str(j["id"])] = p_idx

            def _on_done(job: Dict[str, Any]) -> None:
                p_idx = job_to_pending.get(str(job.get("id")))
                if p_idx is None:
                    return
                grp, rep_png, _ = remaining_pending[p_idx]
                for f_raw in job.get("files") or []:
                    fp = Path(str(f_raw))
                    if fp.exists() and fp.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                        try:
                            _save_image_as_png(fp, rep_png)
                            self.generated_count += 1
                        except Exception as exc:
                            logger.debug("Could not save batched backdrop: %s", exc)
                        break
                self._fan_out_group(grp, rep_png)

            _poll_jobs_until_done(
                client,
                list(job_to_pending.keys()),
                on_job_done=_on_done,
                timeout_sec=float(self.max_wait_s),
            )
        except Exception as exc:
            logger.warning("Batched Flow backdrop prefetch failed (planners will fall back): %s", exc)
        finally:
            self._release_all()


def plan_threejs_scene_blueprint(
    scene: SceneClipSpec,
    agent1: Agent1Output,
    *,
    style_id: str = "motion_canvas_2d",
    config: Optional[OmniStudioConfig] = None,
    use_ai_director: bool = True,
    generate_custom_js: bool = False,
    show_callout: bool = False,
    show_role_badges: bool = False,
    prev_variant: str = "",
    prev_motion_variant: str = "",
) -> Dict[str, Any]:
    """
    Plans a rich 2D/3D Code Motion Graphics or Three.js Voxel blueprint matching the exact narration.
    Strictly enforces character-free presets (`motion_canvas_2d`, `topperslab_edu_3d`, `pixel_explainer_3d`).
    """
    style_id = sanitize_style_for_tutorial(style_id, niche=agent1.niche, topic=agent1.topic)
    is_motion_canvas = style_id in MOTION_CANVAS_STYLES
    is_tutorial_no_roblox = True
    bp = _heuristic_scene_blueprint(
        scene,
        agent1,
        style_id,
        show_callout=show_callout,
        show_role_badges=show_role_badges,
        prev_variant=prev_variant,
        prev_motion_variant=prev_motion_variant,
    )
    cfg = config or OmniStudioConfig()

    # Fast-path: If Antigravity's Frontier Ultra agent ALREADY authored & attached validated custom JS
    # inside `scene.motion_graphic_payload`, use it directly with ZERO Vertex LLM calls!
    mg_payload = getattr(scene, "motion_graphic_payload", None) or {}
    if isinstance(mg_payload, dict):
        pre_mv = str(mg_payload.get("motion_variant") or "").strip()
        if pre_mv:
            bp["motion_variant"] = pre_mv
        if isinstance(mg_payload.get("motion_data"), dict) and mg_payload["motion_data"]:
            bp["motion_data"] = dict(mg_payload["motion_data"])
        pre_js = str(mg_payload.get("custom_canvas_js") or "").strip()
        if pre_js and is_motion_canvas and _validate_canvas_js_syntax(pre_js)[0]:
            bp["custom_canvas_js"] = pre_js
            if is_tutorial_no_roblox:
                bp["show_presenter"] = False
                bp["no_roblox_characters"] = True
                bp["characters"] = []
            return bp
        pre_3js = str(mg_payload.get("custom_scene_js") or "").strip()
        if pre_3js and not is_motion_canvas:
            bp["custom_scene_js"] = pre_3js
            if is_tutorial_no_roblox:
                bp["show_presenter"] = False
                bp["no_roblox_characters"] = True
                bp["characters"] = []
            return bp

    if not use_ai_director or not getattr(cfg, "has_valid_gemini_key", False):
        if is_tutorial_no_roblox:
            bp["show_presenter"] = False
            bp["no_roblox_characters"] = True
            bp["characters"] = []
        return bp

    # Fast-path optimization: when generating bespoke Custom Canvas JS for motion_canvas styles,
    # `_heuristic_scene_blueprint` already builds rich fallback motion_data (<1ms), so skip the
    # redundant 1st JSON-only LLM roundtrip and spend 100% of Gemini latency on the actual JS code!
    skip_redundant_director_json = bool(generate_custom_js and is_motion_canvas)

    if not skip_redundant_director_json:
        try:
            client = get_genai_client(cfg.gemini_api_key, location="global")
            if is_tutorial_no_roblox:
                allowed_sets = _EDU_VARIANTS if is_motion_canvas else ("voxel_blocks",)
                prompt = (
                    f"You are an Award-Winning 2D/3D Motion Graphics Director (Veritasium / Real Engineering / ByteByteGo / Kurzgesagt style).\n"
                    f"STRICT RULE: ZERO Roblox characters, ZERO human presenters, ZERO teachers, and ZERO math/algebra/Greek equations — 100% pure intuitive visual diagrams, physical analogies, glowing curves, data races & clean plain-English callouts.\n"
                    f"Style: {style_id}\nTopic: {agent1.topic} ({agent1.niche})\n"
                    f"Scene {scene.scene_index}: {scene.chapter_label}\n"
                    f"Narration to visualize with dynamic motion: {scene.voiceover_text[:340]}\n"
                    f"Visual cue: {scene.visual_prompt_veo_omni[:260]}\n"
                    f"Previous scene motion_variant (MUST vary when concept shifts): {prev_motion_variant or prev_variant or 'none'}\n\n"
                    f"PICK THE BEST HIGH-MOTION VISUAL CHOREOGRAPHY (`motion_variant`):\n"
                    f"- 'circuit_poynting_field': Battery, copper wires, snapping switch with sparks, animated E/B electromagnetic fields & glowing light bulb\n"
                    f"- 'myth_vs_truth': Split misconception card slammed by animated red MYTH BUSTED stamp -> glowing golden truth card\n"
                    f"- 'particle_zoom_cutaway': Magnified cutaway cylinder showing glowing copper lattice & drifting particles with live telemetry\n"
                    f"- 'system_architecture_flow': 3 animated server/pipeline nodes with bezier flowing data packets & live status telemetry\n"
                    f"- 'finance_growth_curve': Animated exponential compound-growth curve vs linear baseline with milestone badges & live value counter\n"
                    f"- 'data_comparison_race': Animated horizontal bar-chart speed/metric race with glowing leader highlight & impact stamp\n"
                    f"- 'ac_oscillation_cycle': Live 60Hz alternating-current oscilloscope waveform + oscillating particles & directional energy arrows\n"
                    f"- 'optics_mirror_lens' / 'atom_quantum' / 'dna_biology' / 'mechanics_forces' / 'vector_equation_lab'\n\n"
                    f"Return STRICT JSON ONLY (no markdown fences) with keys:\n"
                    f"- set_variant: one of {list(allowed_sets)}\n"
                    f"- motion_variant: one of {list(_MOTION_VARIANTS)}\n"
                    f"- lighting_mood: one of ['indoor_bright', 'daylight_clear']\n"
                    f"- tutorial_steps: array of 3 crisp 2-3 word ALL-CAPS step labels (e.g. ['1. INPUT DATA', '2. CORE LOGIC', '3. LIVE OUTPUT'])\n"
                    f"- motion_data: object with keys `headline` (<=32 chars ALL-CAPS), `subline` (<=40 chars), `equation` (ALWAYS empty string '' — NEVER show math formulas!), `myth_text` (<=28 chars), `truth_text` (<=28 chars)\n"
                )
            inter = call_interaction_with_fallback(
                client,
                models=[FRONTIER_LLM_MODEL],
                max_retries=1,
                input=prompt,
            )
            raw_txt = (getattr(inter, "output_text", None) or "").strip()
            m_json = re.search(r"\{[\s\S]*\}", raw_txt)
            if m_json:
                parsed = json.loads(m_json.group(0))
                if isinstance(parsed, dict):
                    if parsed.get("set_variant") in allowed_sets:
                        bp["set_variant"] = parsed["set_variant"]
                    if is_motion_canvas and parsed.get("motion_variant") in _MOTION_VARIANTS:
                        bp["motion_variant"] = parsed["motion_variant"]
                    if is_motion_canvas and isinstance(parsed.get("motion_data"), dict):
                        md_in = parsed["motion_data"]
                        md_cur = dict(bp.get("motion_data") or {})
                        for mk, mlen in (("headline", 36), ("subline", 44), ("equation", 38), ("myth_text", 36), ("truth_text", 36)):
                            if isinstance(md_in.get(mk), str) and md_in[mk].strip():
                                md_cur[mk] = md_in[mk].strip()[:mlen]
                        if isinstance(md_in.get("metrics"), list) and len(md_in["metrics"]) >= 2:
                            md_cur["metrics"] = md_in["metrics"][:4]
                        bp["motion_data"] = md_cur
                    if parsed.get("lighting_mood") in _LIGHTING_MOODS:
                        bp["lighting_mood"] = parsed["lighting_mood"]
                    if isinstance(parsed.get("tutorial_steps"), list) and len(parsed["tutorial_steps"]) >= 2:
                        bp["tutorial_steps"] = [str(s).strip().upper()[:18] for s in parsed["tutorial_steps"][:3] if str(s).strip()]
                    bp["characters"] = []
        except ModelUnavailableError:
            raise
        except Exception as exc:
            logger.debug("AI 3D blueprint enrichment fell back to heuristic: %s", exc)

    if is_tutorial_no_roblox:
        ch_theme = infer_channel_visual_theme(agent1)
        bp["style_id"] = style_id
        bp["scene_index"] = int(scene.scene_index)
        bp["channel_visual_theme"] = ch_theme
        bp["show_presenter"] = False
        bp["no_roblox_characters"] = True
        bp["characters"] = []

    if generate_custom_js:
        try:
            client = get_genai_client(cfg.gemini_api_key, location="global")
            if is_motion_canvas:
                ch_theme = bp.get("channel_visual_theme") or infer_channel_visual_theme(agent1)
                theme_guides = {
                    "bytebytego_tech": (
                        "CHANNEL VISUAL IDENTITY: **CoreArc System (Photorealistic 2K Flow Tech Cinema + Borderless Pointer HUD)**.\n"
                        "- ALWAYS start with `if (helpers.hasBackdrop) { helpers.drawNanoBananaBackdrop(ctx, 1920, 1080, t, u, { scrim: 0.20, vignette: 0.28 }); helpers.drawThreeParallaxLayer(ctx, 1920, 1080, t, u); } else { helpers.drawChannelBackdrop(ctx, 1920, 1080, t, 'bytebytego_tech', u); }` — letting the realistic 2K topic-aligned Flow photograph shine vividly!\n"
                        "- **HEADER-FREE DOCUMENTARY FRAME (NO TOP-LEFT `drawCinemaStat` SLIDE BANNERS):** Leave the top-left corner clean and header-free — overlay ONLY 2–3 physically anchored labels (`helpers.drawNaturalText`, `helpers.drawLabeledArrow`, targeting rings, or translucent frosted HUD pills `alpha <= 0.55`) directly on the photographed subject. Only use `drawCinemaStat` if spotlighting one dramatic numeric figure (never for text titles)!"
                    ),
                    "plain_bagel_finance": (
                        "CHANNEL VISUAL IDENTITY: **MacroCurve Finance (The Plain Bagel / Humphrey Yang / Money & Macro)**.\n"
                        "- ALWAYS start with `if (helpers.hasBackdrop) { helpers.drawNanoBananaBackdrop(ctx, 1920, 1080, t, u, { scrim: 0.22, vignette: 0.28 }); helpers.drawThreeParallaxLayer(ctx, 1920, 1080, t, u); } else { helpers.drawChannelBackdrop(ctx, 1920, 1080, t, 'plain_bagel_finance', u); }` — showcasing realistic 2K Flow money, banks, vaults, and architecture clearly behind the curves.\n"
                        "- **HEADER-FREE CHARTS & COUNTERS:** Do NOT stamp a top-left `drawCinemaStat` slide header on every frame! Draw glowing animated compound curves, clean axis lines, side-by-side dollar bars, and background-free dollar labels (`helpers.drawNaturalText` / `helpers.drawMetricPill`) directly over the realistic photograph."
                    ),
                    "blue3brown_science": (
                        "CHANNEL VISUAL IDENTITY: **VectorLab 3D (Veritasium / Real Engineering Photorealistic 2K Flow Cinema)**.\n"
                        "- ALWAYS start with `if (helpers.hasBackdrop) { helpers.drawNanoBananaBackdrop(ctx, 1920, 1080, t, u, { scrim: 0.20, vignette: 0.26 }); helpers.drawThreeParallaxLayer(ctx, 1920, 1080, t, u); } else { helpers.drawChannelBackdrop(ctx, 1920, 1080, t, 'blue3brown_science', u); }` — letting the realistic 2K physics/engineering photograph fill the screen vividly!\n"
                        "- **HEADER-FREE PHYSICAL CUTAWAYS:** Keep the top-left corner clean (no `drawCinemaStat` slide titles!) and anchor pulsing targeting reticles, pointer lines, and 2–3 short labels (`helpers.drawNaturalText` or translucent pills `alpha <= 0.55`) directly onto the real machine or phenomenon."
                    ),
                    "wendover_geo": (
                        "CHANNEL VISUAL IDENTITY: **Meridian Brief (Wendover Productions / RealLifeLore / Vox)**.\n"
                        "- ALWAYS start with `if (helpers.hasBackdrop) { helpers.drawNanoBananaBackdrop(ctx, 1920, 1080, t, u, { scrim: 0.22, vignette: 0.28 }); helpers.drawThreeParallaxLayer(ctx, 1920, 1080, t, u); } else { helpers.drawChannelBackdrop(ctx, 1920, 1080, t, 'wendover_geo', u); }`.\n"
                        "- **NO OPAQUE BOXES / NO FORMULAS / NO PER-SCENE TOP-LEFT SLIDE HEADERS!** Let the FULL-BLEED Real Natural Earth Vector Map (`helpers.drawWorldMapStage(...)`) OR the FULL-BLEED 2K Flow photograph fill 85–95% of the frame, with 2–3 physically anchored labels (`helpers.drawNaturalText`, `helpers.drawLabeledArrow`) directly on the map/scene. Reserve `helpers.drawCinemaStat` strictly for at most 1–2 genuine numeric shocks (like `'2,950 FT DEEP'`), NEVER as a text title like `'MOVING SEABED'` on every frame!"
                    ),
                }
                js_prompt = (
                    f"Write a crash-proof JavaScript function body for `function(spec, helpers)` that returns a smooth, cinematic "
                    f"HTML5 Canvas 2D + Three.js Hybrid renderer `function(ctx, W, H, t, u) {{ ... }}` (where `t` is seconds and `u` is 0..1 progress).\n\n"
                    f"{theme_guides.get(ch_theme, theme_guides['bytebytego_tech'])}\n\n"
                    f"CRITICAL CINEMA LAYOUT & GLOBAL CLARITY RULES (ZERO FORMULAS, ZERO SLIDE HEADERS!):\n"
                    f"1. ALWAYS scale cleanly from virtual 1920×1080 inside your returned function:\n"
                    f"   `ctx.save(); ctx.scale(W / 1920, H / 1080); ... your 1920x1080 drawing ...; ctx.restore();`\n"
                    f"2. **NO ARTIFICIAL SCENE NAMES OR SLIDE NUMBERS:** NEVER draw `SCENE 01`, `01`, `05`, chapter numbers, or PowerPoint top title banners across the top of the frame! Start visuals right from `y=60` to `y=985` (leaving `y=1000..1080` clear for subtitles) so every shot looks like a real documentary or animated explainer — NOT a slide deck!\n"
                    f"3. **STRICTLY ZERO MATH FORMULAS, ZERO TECHNICAL JARGON & ZERO STIFF TOPIC POPUPS:** NEVER call `drawFormulaCard` or `drawCodeCard`, NEVER render algebraic/calculus/matrix/Greek equations (`M_max = ...`, `Δm`, `e^`, `ρ`, `σ`, `∫`, `GEMM`, `FV = PMT...`, `IRC §...`), NEVER pop up programming code (`function ...`, `API`, `JSON`, `SQL`), NEVER pop up academic/industry jargon (`Deep Learning`, `Backpropagation`, `Softmax`, `Weights`, `Vectors`, `Embeddings`, `Latent Space`, `Context Window`, `HBM`, `SRAM`, `TTFT`, `TPOT`, `FICA`, `IRMAA`, `RMD`, `TEU`, `Ullage`, `Cavitation`, `Static Fact Shelf`, `Fixed Lookup Table`), and NEVER pop up stiff chapter/topic names as headers! Use ONLY crisp 2–4 word everyday human labels (`3-YEAR-OLD: 1 SECOND`, `SPOTS CLUES`, `TRIES AGAIN`, `LEAKY BUCKET`, `14 DAYS FASTER`) that any everyday viewer in the US, Europe, or Asia gets instantly!\n"
                    f"4. NEVER START BLANK & ZERO DARK TEXT BOXES: Draw the Flow/Nano Banana backdrop (`helpers.drawNanoBananaBackdrop` + `helpers.drawThreeParallaxLayer` if `helpers.hasBackdrop`, else `helpers.drawChannelBackdrop`) AND primary visual by `u = 0.04`. STRICTLY NEVER draw opaque/translucent dark background boxes (`ctx.fillRect` or dark filled `drawRoundedRect`) behind text, labels, or charts — render all text naturally over the visuals using `helpers.drawNaturalText(ctx, text, x, y, color, maxWidth)` or the built-in borderless helpers!\n"
                    f"5. BALANCED CLEAN COMPOSITION: For horizontal flow rows use at most 3 wide boxes (`w=440`, `x=80, 740, 1400`); NEVER draw arrows behind or across text panels; NEVER overlap badges on top of numbers!\n"
                    f"6. ADDITIVE CLAUSE-SYNCED MOTION: Build maps, routes, charts, counters, arrows, and callouts progressively across `u = 0.04 -> 0.85` using `helpers.prog(u, a, b)`. Keep routes/pulses/camera zoom moving smoothly with `t` and `u`.\n"
                    f"7. ZERO ROBLOX CHARACTERS, ZERO HUMANS, ZERO FACES.\n"
                    f"8. Schedule 2-3 subtle, crisp SFX cues at the top of the factory using `helpers.emitSfx(uPos, sfxName, gain, true)` with gentle gain `0.25-0.42` "
                    f"(allowed sfxName: 'whoosh', 'pop', 'switch_snap', 'stamp_slam', 'tick', 'chime', 'power_bloom' — NEVER 'hum_swell' or 'spark_burst').\n\n"
                    f"BUILT-IN CRASH-PROOF HELPERS:\n"
                    f"- `helpers.clamp(v, a, b)`, `helpers.lerp(a, b, t)`, `helpers.prog(u, a, b)`, `helpers.easeOutCubic(x)`, `helpers.easeInOutCubic(x)`, `helpers.easeOutBack(x)`\n"
                    f"- `helpers.hasBackdrop` (boolean), `helpers.drawNanoBananaBackdrop(ctx, 1920, 1080, t, u, {{ scrim: 0.22, vignette: 0.28, zoomFrom: 1.02, zoomTo: 1.09 }})`, `helpers.drawThreeParallaxLayer(ctx, 1920, 1080, t, u)`\n"
                    f"- `helpers.getTheme('{ch_theme}')`, `helpers.drawChannelBackdrop(ctx, 1920, 1080, t, '{ch_theme}', u)`\n"
                    f"- REAL NATURAL EARTH VECTOR MAP: `helpers.drawWorldMapStage(ctx, x, y, w, h, routes, pins, progress, t, '{ch_theme}', {{ region: 'usa'|'california'|'europe'|'japan'|'china'|'india'|'world', highlightCountries: ['United States of America'], highlightStates: ['California'], zoomFrom: 1.0, zoomTo: 1.16, mapCaption: 'REGION' }})`\n"
                    f"  -> `routes`: `[{{ from: 'San Francisco', to: 'Los Angeles', col: '#ef4444', label: '$128B' }}]` (supports 60+ real city names or `[lat, lon]`!)\n"
                    f"  -> `pins`: `[{{ city: 'Fresno', label: 'CENTRAL VALLEY', col: '#f59e0b' }}]`\n"
                    f"- `helpers.drawDiagramBox(ctx, x, y, w, h, title, ['line1', 'line2'], accentColor, progress, '{ch_theme}')`\n"
                    f"- `helpers.drawLabeledArrow(ctx, x1, y1, x2, y2, 'LABEL', color, progress, t, '{ch_theme}', {{ curveOffset: 0, crossedOut: false }})`\n"
                    f"- `helpers.drawCodeCard(ctx, x, y, w, h, 'TITLE', ['step 1', 'step 2'], activeIdx, progress, '{ch_theme}')`\n"
                    f"- `helpers.drawBulletPanel(ctx, x, y, w, h, 'HEADING', ['pt 1', 'pt 2', 'pt 3'], color, progress, '{ch_theme}')`\n"
                    f"- `helpers.drawMetricPill(ctx, cx, cy, '$1,000,000', 'LABEL', color, progress, '{ch_theme}')`\n"
                    f"- `helpers.drawCinemaStat(ctx, x, y, 'BIG BOLD STAT', 'short plain-English caption', accentColor, progress, 'left'|'right')` *(BIG bold background-free Vox/Wendover text with drop-shadow & accent bar — ZERO box background!)*\n"
                    f"- `helpers.drawNaturalText(ctx, 'CRISP LABEL', x, y, '#ffffff', maxWidth)` *(100% transparent background-free cinema text with dark stroke & soft shadow — use for all custom chart/diagram labels!)*\n"
                    f"- `helpers.drawRoundedRect(...)`, `helpers.drawGlowCircle(...)`, `helpers.drawFlowCurve(...)`, `helpers.drawParticleBurst(...)`, `helpers.drawStampBadge(...)`\n\n"
                    f"SCENE CONTENT TO VISUALIZE:\n"
                    f"- Topic: {agent1.topic} ({agent1.niche})\n"
                    f"- Visual Concept: {scene.on_screen_callout}\n"
                    f"- Exact Spoken Narration: {scene.voiceover_text[:420]}\n"
                    f"- Visual Direction: {scene.visual_prompt_veo_omni[:320]}\n\n"
                    f"Return ONLY valid raw JavaScript statements ending with `return function(ctx, W, H, t, u) {{ ... }};` (NO markdown fences, NO outer function wrapper)."
                )
            elif is_tutorial_no_roblox:
                js_prompt = (
                    f"Write a JavaScript function body for `function(THREE, scene, camera, spec, helpers)` that builds a vivid, crystal-clear "
                    f"Three.js 3D visual tutorial diagram scene and returns an animation callback `function(t, dt) {{ ... }}`.\n"
                    f"STRICT RULE: This is a TUTORIAL / EXPLAINER video — DO NOT generate ANY Roblox character, blocky avatar, human, teacher, "
                    f"or presenter figure! Build 100% pure 3D instructional objects: geometric models, interactive apparatus, glowing data flows, "
                    f"animated arrows/rays, 3D charts, code/step blocks, and smooth kinetic motion.\n"
                    f"Available helpers: `helpers.createCalloutBillboard(text, hex, sub)`, `helpers.createIdeaBulb()`, "
                    f"`helpers.tex.blueprintTex`, `helpers.tex.stoneTex`, `helpers.tex.concreteTex`, `helpers.backdropTex`.\n"
                    f"Style: {style_id} ({bp['set_variant']}, lighting: {bp.get('lighting_mood', 'indoor_bright')}). "
                    f"Scene narration: {scene.voiceover_text[:260]}.\n"
                    f"Include clean studio lighting + blueprint grid floor + clear animated 3D visuals so the scene is NEVER dark.\n"
                    f"Return ONLY raw JavaScript statements (no markdown fences, no outer function signature)."
                )
            else:
                js_prompt = (
                    f"Write a JavaScript function body for `function(THREE, scene, camera, spec, helpers)` that builds a vivid Three.js 3D scene "
                    f"and returns an animation callback `function(t, dt) {{ ... }}`.\n"
                    f"Available helpers: `helpers.createRobloxCharacter(opts)` (supports outfit, faction, role_label, prop), "
                    f"`helpers.animateRobloxCharacter(rig, t, action, offset, progressU)`, `helpers.createAnimatedFlagPole(faction, h)`, "
                    f"`helpers.createHueyHelicopter()`, `helpers.createMilitaryVehicle(faction)`, `helpers.createCalloutBillboard(text, hex, sub)`, "
                    f"`helpers.tex.stoneTex`, `helpers.tex.grassTex`, `helpers.tex.concreteTex`, `helpers.tex.blueprintTex`, `helpers.backdropTex`.\n"
                    f"Style: {style_id} ({bp['set_variant']}, lighting: {bp.get('lighting_mood', 'daylight_clear')}). Scene narration: {scene.voiceover_text[:260]}.\n"
                    f"Include bright daylight/matching lighting + ground plane + clear 3D action so the scene is NEVER dark.\n"
                    f"Return ONLY raw JavaScript statements (no markdown fences, no outer function signature)."
                )
            inter_js = call_interaction_with_fallback(
                client,
                models=get_frontier_models_chain(prefer="neon"),
                max_retries=1,
                input=js_prompt,
            )
            js_code = (getattr(inter_js, "output_text", None) or "").strip()
            js_code = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", js_code).strip()
            if "return" in js_code and len(js_code) > 80:
                if is_motion_canvas:
                    syn_ok, syn_err = _validate_canvas_js_syntax(js_code)
                    if not syn_ok:
                        # 1 automatic fast syntax-repair retry so custom JS rarely ever falls back!
                        fix_prompt = (
                            f"Fix this JavaScript syntax error ({syn_err}) in the Canvas 2D function body below. "
                            f"Return ONLY the corrected raw JavaScript body ending with `return function(ctx, W, H, t, u) {{ ... }};` "
                            f"(no markdown fences):\n\n{js_code}"
                        )
                        try:
                            inter_fix = call_interaction_with_fallback(
                                client,
                                models=[FRONTIER_LLM_MODEL],
                                max_retries=1,
                                input=fix_prompt,
                            )
                            fixed_code = re.sub(
                                r"^```[a-zA-Z]*\s*|\s*```$",
                                "",
                                (getattr(inter_fix, "output_text", None) or "").strip(),
                            ).strip()
                            if fixed_code and _validate_canvas_js_syntax(fixed_code)[0]:
                                js_code = fixed_code
                                syn_ok = True
                        except ModelUnavailableError:
                            raise
                        except Exception:
                            pass
                    if syn_ok:
                        bp["custom_canvas_js"] = js_code
                else:
                    bp["custom_scene_js"] = js_code
        except ModelUnavailableError:
            raise
        except Exception as exc:
            logger.debug("Optional custom scene JS generation skipped: %s", exc)

    return bp


def render_threejs_preview_sheet(
    spec: Dict[str, Any],
    out_jpg: Path,
    *,
    width: int = 960,
    height: int = 540,
    fps: int = 24,
    duration_sec: float = 8.0,
    timeout_sec: int = 60,
) -> Path:
    """Fast (<1.5s) pre-render multi-shot proof contact sheet with red cut bars & timestamps."""
    rt = probe_threejs_runtime()
    if not rt["ready"]:
        raise RuntimeError(f"Three.js 3D runtime incomplete. Missing: {', '.join(rt['missing'])}")

    out_jpg = Path(out_jpg)
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(spec)
    payload["width"] = int(width)
    payload["height"] = int(height)
    payload["fps"] = int(fps)
    payload["duration_sec"] = max(1.0, float(duration_sec))

    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
        json.dump(payload, tf, ensure_ascii=False)
        spec_file = Path(tf.name)

    try:
        cmd = [
            rt["node_exe"],
            str(RENDER_SCRIPT_PATH),
            "--spec", str(spec_file),
            "--preview-sheet", str(out_jpg),
            "--width", str(int(width)),
            "--height", str(int(height)),
            "--fps", str(int(fps)),
            "--duration", f"{payload['duration_sec']:.2f}",
        ]
        env = dict(os.environ)
        env["PLAYWRIGHT_CHROME_PATH"] = rt["chrome_exe"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec, env=env)
        if res.returncode != 0 or not out_jpg.exists() or out_jpg.stat().st_size < 2048:
            err_tail = (res.stderr or res.stdout or "Unknown preview sheet error")[-600:]
            raise RuntimeError(f"Three.js preview sheet failed (exit {res.returncode}): {err_tail}")
        return out_jpg
    finally:
        spec_file.unlink(missing_ok=True)


def render_threejs_scene_clip(
    spec: Dict[str, Any],
    out_mp4: Path,
    *,
    preview_png: Optional[Path] = None,
    width: int = 1280,
    height: int = 720,
    fps: int = 24,
    duration_sec: float = 8.0,
    timeout_sec: int = 180,
) -> Tuple[Path, Optional[Path]]:
    """Executes headless Chrome Three.js renderer to produce an H.264 MP4 scene clip."""
    rt = probe_threejs_runtime()
    if not rt["ready"]:
        raise RuntimeError(f"Three.js 3D runtime incomplete. Missing: {', '.join(rt['missing'])}")

    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    payload = dict(spec)
    payload["width"] = int(width)
    payload["height"] = int(height)
    payload["fps"] = int(fps)
    payload["duration_sec"] = max(1.0, float(duration_sec))

    with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
        json.dump(payload, tf, ensure_ascii=False)
        spec_file = Path(tf.name)

    try:
        cmd = [
            rt["node_exe"],
            str(RENDER_SCRIPT_PATH),
            "--spec", str(spec_file),
            "--out", str(out_mp4),
            "--ffmpeg", ffmpeg_exe,
            "--width", str(int(width)),
            "--height", str(int(height)),
            "--fps", str(int(fps)),
            "--duration", f"{payload['duration_sec']:.2f}",
        ]
        if preview_png is not None:
            preview_png = Path(preview_png)
            preview_png.parent.mkdir(parents=True, exist_ok=True)
            cmd.extend(["--preview", str(preview_png)])

        env = dict(os.environ)
        env["PLAYWRIGHT_CHROME_PATH"] = rt["chrome_exe"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec, env=env)
        if res.returncode != 0 or not out_mp4.exists() or out_mp4.stat().st_size < 4096:
            err_tail = (res.stderr or res.stdout or "Unknown render error")[-600:]
            raise RuntimeError(f"Three.js render failed (exit {res.returncode}): {err_tail}")
        return out_mp4, (preview_png if preview_png and preview_png.exists() else None)
    finally:
        spec_file.unlink(missing_ok=True)


def run_threejs_batch_pipeline(
    project_id: str,
    task_key: str,
    agent1: Agent1Output,
    agent2: Agent2Output,
    custom_dir: Path,
    *,
    style_id: str = "motion_canvas_2d",
    width: int = 1280,
    height: int = 720,
    fps: int = 24,
    scene_start: int = 1,
    scene_end: Optional[int] = None,
    skip_attached_scenes: bool = True,
    use_ai_director: bool = True,
    generate_custom_js: bool = False,
    use_nanobanana_backdrops: bool = True,
    show_callout: bool = False,
    show_role_badges: bool = False,
    cut_pacing: str = "viral",
    look_preset: str = "golden_viral",
    fx_mode: str = "auto",
    scene_durations: Optional[Dict[int, float]] = None,
    max_workers: int = 4,
    flow_mcp_url: str = "",
    nano_banana_tier: str = "highest",
    backdrop_reuse: str = "pairs",
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """
    Renders a range of Agent 2 scenes directly in Three.js WebGL / 2D-3D Code Motion Studio ($0 video credits)
    using a **2-stage pipelined parallel engine** (parallel Gemini scene planning feeding directly into
    parallel headless Chrome + FFmpeg clip rendering for 5x-8x faster batch turnaround!), saves MP4 clips
    into `custom_dir`, and attaches them to `agent2_data` cleanly.
    """
    custom_dir = Path(custom_dir)
    custom_dir.mkdir(parents=True, exist_ok=True)
    cfg = config or OmniStudioConfig()
    style_id = sanitize_style_for_tutorial(style_id, niche=agent1.niche, topic=agent1.topic)
    is_tutorial_no_roblox = bool(
        style_id in TUTORIAL_NON_ROBLOX_STYLES
        or is_tutorial_video(agent1.niche, agent1.topic)
    )

    state_lock = threading.Lock()

    def _report(pct: int, msg: str, status: str = "running") -> None:
        logger.info("[ThreeJS3D %s] %d%% — %s", project_id[:8], pct, msg)
        if db is not None:
            try:
                with state_lock:
                    db.upsert_job(
                        job_id=task_key,
                        project_id=project_id,
                        job_type="threejs_3d_render",
                        label=f"Three.js 3D: {agent2.topic[:24]}",
                        scene_index=0,
                        status=status,
                        progress_pct=max(1, min(100, int(pct))),
                        message=msg,
                    )
            except Exception:
                pass

    rt = probe_threejs_runtime()
    if not rt["ready"]:
        raise RuntimeError(f"Three.js 3D Studio is not ready: {', '.join(rt['missing'])}")

    upd_a2 = agent2.model_dump()
    scenes_by_idx = {int(s["scene_index"]): i for i, s in enumerate(upd_a2["scenes"])}
    end_s = int(scene_end) if scene_end is not None else len(agent2.scenes)

    targets: List[SceneClipSpec] = []
    for sc in agent2.scenes:
        idx = int(sc.scene_index)
        if idx < int(scene_start) or idx > end_s:
            continue
        has_asset = (
            sc.asset_mode == "custom_upload"
            and bool((sc.custom_asset_path or "").strip())
            and Path(str(sc.custom_asset_path)).exists()
            and Path(str(sc.custom_asset_path)).stat().st_size > 16384
        )
        if skip_attached_scenes and has_asset:
            continue
        targets.append(sc)

    summary: Dict[str, Any] = {
        "style_id": style_id,
        "scenes_rendered": [],
        "scenes_failed": [],
        "preview_paths": {},
        "video_paths": {},
        "backdrops_generated": [],
        "total_credits_used": 0,
        "parallel_workers": int(max(1, min(6, max_workers))),
    }

    if not targets:
        _report(100, "All selected scenes already have local clips attached.", status="done")
        return summary

    total = len(targets)
    req_workers = max(1, min(6, int(max_workers or 4)))
    # Gemini planning is pure network I/O -> run up to 8 planners regardless of Chrome render slots.
    plan_workers = max(1, min(total, 8 if req_workers > 1 else 1))
    render_workers = max(1, min(total, min(4, req_workers)))

    planned_done = 0
    rendered_done = 0

    # ------------------------------------------------------------------
    # Stage 0: Progressive Nano Banana 3 Edit-Chains for CoreArc Systems & VectorLab 3D
    # (`socZgDSzMas` blueprint style layered UNDER existing format), OR existing batched
    # Flow Nano Banana wave for Meridian Brief (100% untouched!) & MacroCurve Finance.
    # ------------------------------------------------------------------
    ch_theme_batch = infer_channel_visual_theme(agent1)
    nb_scenes = [
        sc for sc in targets
        if use_nanobanana_backdrops and not _is_pure_map_focus_scene(sc, ch_theme_batch)
    ]
    bd_aspect_ratio = "9:16" if int(height) > int(width) else "16:9"
    prefetcher: Optional[FlowBackdropBatchPrefetcher] = None
    progressive_ready: Dict[int, Path] = {}
    bd_groups: List[Any] = []
    if nb_scenes and is_progressive_blueprint_theme(ch_theme_batch):
        chains = group_scenes_for_progressive_chains(nb_scenes, max_chain_len=3)
        summary["backdrop_plates_planned"] = len(nb_scenes)
        summary["backdrop_reuse"] = "progressive_blueprint_chain"
        summary["progressive_chain_count"] = len(chains)
        _report(
            8,
            f"Generating {len(chains)} progressive Nano Banana 3 blueprint chain(s) ({len(nb_scenes)} pixel-locked frames)...",
        )
        chain_workers = max(1, min(2, len(chains)))
        with ThreadPoolExecutor(max_workers=chain_workers) as cpool:
            cfuts = [
                cpool.submit(
                    generate_progressive_blueprint_chain,
                    ch,
                    agent1,
                    custom_dir,
                    ch_theme=ch_theme_batch,
                    config=cfg,
                    flow_mcp_url=flow_mcp_url,
                    nano_banana_tier=nano_banana_tier,
                    aspect_ratio=bd_aspect_ratio,
                )
                for ch in chains
            ]
            for cf in as_completed(cfuts):
                for s_i, p_out in cf.result():
                    if p_out is not None and p_out.exists():
                        progressive_ready[int(s_i)] = p_out
    else:
        bd_groups = group_scenes_for_backdrops(nb_scenes, backdrop_reuse) if nb_scenes else []
        if bd_groups:
            prefetcher = FlowBackdropBatchPrefetcher(
                bd_groups,
                agent1,
                custom_dir,
                style_id=style_id,
                flow_mcp_url=flow_mcp_url,
                nano_banana_tier=nano_banana_tier,
                project_slug=f"omni_3js_bd_{project_id[:10]}",
                concurrency=4,
                aspect_ratio=bd_aspect_ratio,
            ).start()
            summary["backdrop_plates_planned"] = len(bd_groups)
            summary["backdrop_reuse"] = backdrop_reuse

    def _plan_one(sc: SceneClipSpec) -> Tuple[SceneClipSpec, Dict[str, Any]]:
        s_idx = int(sc.scene_index)
        spec = plan_threejs_scene_blueprint(
            sc,
            agent1,
            style_id=style_id,
            config=cfg,
            use_ai_director=use_ai_director,
            generate_custom_js=generate_custom_js,
            show_callout=bool(show_callout),
            show_role_badges=bool(show_role_badges),
        )
        spec["scene_index"] = s_idx
        spec["cut_pacing"] = "documentary" if str(cut_pacing).lower().startswith("doc") else "viral"
        spec["look_preset"] = look_preset if look_preset in _LOOK_PRESETS else "golden_viral"
        spec["fx_mode"] = fx_mode if fx_mode in _FX_MODES else "auto"
        if is_tutorial_no_roblox:
            spec["style_id"] = style_id
            spec["show_presenter"] = False
            spec["no_roblox_characters"] = True
            spec["characters"] = []
        ch_th_plan = str(spec.get("channel_visual_theme") or infer_channel_visual_theme(agent1))
        should_gen_nb = bool(
            use_nanobanana_backdrops
            and not _is_pure_map_focus_scene(sc, ch_th_plan)
        )
        if should_gen_nb:
            bd_png = custom_dir / f"scene_{s_idx:03d}_backdrop.png"
            gen_bd: Optional[Path] = None
            if s_idx in progressive_ready:
                gen_bd = progressive_ready[s_idx]
            elif prefetcher is not None and prefetcher.covers(s_idx):
                gen_bd = prefetcher.wait_for(s_idx, timeout=1500)
                if gen_bd is None:
                    # Flow batch failed/unavailable for this plate -> parallel Vertex/Gemini (skip serial Flow queue)
                    gen_bd = generate_threejs_scenic_backdrop(
                        sc,
                        agent1,
                        spec,
                        bd_png,
                        config=cfg,
                        flow_mcp_url=flow_mcp_url,
                        nano_banana_tier=nano_banana_tier,
                        allow_flow=not bool(prefetcher.flow_used),
                        aspect_ratio=bd_aspect_ratio,
                    )
            else:
                gen_bd = generate_threejs_scenic_backdrop(
                    sc,
                    agent1,
                    spec,
                    bd_png,
                    config=cfg,
                    flow_mcp_url=flow_mcp_url,
                    nano_banana_tier=nano_banana_tier,
                    aspect_ratio=bd_aspect_ratio,
                )
            if gen_bd is not None:
                spec["backdrop_image_path"] = str(gen_bd)
                with state_lock:
                    summary["backdrops_generated"].append(s_idx)
        # Guaranteed 2K Backdrop Inheritance: if any scene lacks its own plate (e.g. chapter reuse gap
        # or transient timeout), inherit the closest generated `scene_XXX_backdrop.png` so no frame
        # ever falls back to `drawChannelBackdrop`'s flat dark dot-grid!
        if use_nanobanana_backdrops and not spec.get("backdrop_image_path"):
            existing_bds = sorted(
                p for p in custom_dir.glob("scene_*_backdrop.png")
                if p.exists() and p.stat().st_size > 12000
            )
            if existing_bds:
                def _bd_dist(p: Path) -> int:
                    m_i = re.search(r"scene_(\d+)_backdrop", p.name)
                    return abs(int(m_i.group(1)) - s_idx) if m_i else 9999

                nearest_bd = min(existing_bds, key=_bd_dist)
                spec["backdrop_image_path"] = str(nearest_bd)
        return sc, spec

    def _render_one(sc: SceneClipSpec, spec: Dict[str, Any]) -> Tuple[int, Path, Path]:
        s_idx = int(sc.scene_index)
        out_mp4 = custom_dir / f"scene_{s_idx:03d}_threejs.mp4"
        prev_png = custom_dir / f"scene_{s_idx:03d}_threejs_preview.png"
        override_dur = (scene_durations or {}).get(s_idx)
        dur = max(2.0, float(override_dur)) if override_dur is not None else max(4.0, float(sc.duration_sec or 8.0))
        render_threejs_scene_clip(
            spec,
            out_mp4,
            preview_png=prev_png,
            width=int(width),
            height=int(height),
            fps=int(fps),
            duration_sec=dur,
        )
        return s_idx, out_mp4, prev_png

    def _record_success(s_idx: int, out_mp4: Path, prev_png: Path) -> None:
        nonlocal rendered_done
        with state_lock:
            arr_pos = scenes_by_idx[s_idx]
            upd_a2["scenes"][arr_pos]["custom_asset_path"] = str(out_mp4)
            upd_a2["scenes"][arr_pos]["asset_mode"] = "custom_upload"
            if db is not None:
                db.update_project_stage(project_id, agent2_data=upd_a2)
            summary["scenes_rendered"].append(s_idx)
            summary["video_paths"][s_idx] = str(out_mp4)
            summary["preview_paths"][s_idx] = str(prev_png)
            rendered_done += 1
            cur_r = rendered_done
            cur_p = planned_done
        pct = min(98, int(((cur_p * 0.35 + cur_r * 0.65) / float(total)) * 92) + 5)
        _report(
            pct,
            f"⚡ Parallel Studio ({plan_workers}× AI · {render_workers}× Chrome): {cur_r}/{total} scenes rendered (planned {cur_p}/{total})...",
        )

    def _record_failure(s_idx: int, exc: Exception) -> None:
        logger.warning("Three.js render failed for scene %d: %s", s_idx, exc)
        with state_lock:
            summary["scenes_failed"].append({"scene_index": s_idx, "error": str(exc)})

    _report(
        4,
        f"⚡ Launching parallel motion pipeline for {total} scene(s) ({plan_workers}× AI planners · {render_workers}× Chrome renderers"
        + (f" · {len(bd_groups)} Nano Banana plates in 1 batched Flow wave" if bd_groups else "")
        + ")...",
    )

    if total == 1 or req_workers <= 1:
        for sc in targets:
            s_idx = int(sc.scene_index)
            try:
                sc_o, spec_o = _plan_one(sc)
                planned_done += 1
                idx_r, mp4_r, png_r = _render_one(sc_o, spec_o)
                _record_success(idx_r, mp4_r, png_r)
            except Exception as exc:
                _record_failure(s_idx, exc)
    else:
        # 2-stage pipelined parallel execution: as soon as ANY scene finishes AI planning,
        # submit it immediately to the bounded Chrome/FFmpeg render pool (zero idle gap!).
        # Render completions are recorded LIVE via done-callbacks (progress + agent2 attach update instantly).
        render_futs: List[Any] = []

        def _make_render_cb(s_idx_cb: int):
            def _cb(fut: Any) -> None:
                try:
                    idx_r, mp4_r, png_r = fut.result()
                    _record_success(idx_r, mp4_r, png_r)
                except Exception as exc_cb:
                    _record_failure(s_idx_cb, exc_cb)
            return _cb

        with ThreadPoolExecutor(max_workers=plan_workers) as plan_pool, ThreadPoolExecutor(max_workers=render_workers) as render_pool:
            plan_futs = {plan_pool.submit(_plan_one, sc): int(sc.scene_index) for sc in targets}
            for pf in as_completed(plan_futs):
                s_idx = plan_futs[pf]
                try:
                    sc_o, spec_o = pf.result()
                    with state_lock:
                        planned_done += 1
                        cur_p = planned_done
                        cur_r = rendered_done
                    pct = min(95, int(((cur_p * 0.35 + cur_r * 0.65) / float(total)) * 92) + 5)
                    _report(
                        pct,
                        f"⚡ Planned {cur_p}/{total} scenes · rendered {cur_r}/{total} ({render_workers}× Chrome)...",
                    )
                    rf = render_pool.submit(_render_one, sc_o, spec_o)
                    rf.add_done_callback(_make_render_cb(s_idx))
                    render_futs.append(rf)
                except Exception as exc:
                    _record_failure(s_idx, exc)

            futures_wait(render_futs)

    summary["scenes_rendered"] = sorted(summary["scenes_rendered"])
    summary["backdrops_generated"] = sorted(summary["backdrops_generated"])
    _report(
        100,
        f"⚡ Rendered {len(summary['scenes_rendered'])}/{total} Code Motion scene clip(s) in parallel!",
        status="done",
    )
    return summary

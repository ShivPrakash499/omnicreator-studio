"""
OMNI STUDIO — Zero-Credit Three.js 3D Video Engine (`backend/threejs_video_engine.py`)
=====================================================================================
Renders genuine WebGL Three.js 3D animated scene clips (1280x720 / 1920x1080 / 1080x1920)
at $0 video credits using headless Chrome + Three.js + FFmpeg, enhanced with:
  - Dynamic script-matched Lighting & Sky Presets (`daylight_clear`, `tropical_overcast`,
    `golden_sunset`, `indoor_bright`, `tense_night` — never stuck on dark backgrounds!)
  - Optional photorealistic **Nano Banana Scenic Panorama Backdrops** mapped behind the 3D stage
  - Identified Faction Characters with visible flags/insignia on coat, sleeve & cap
    (`us_embassy_officer`, `us_soldier`, `communist_officer`, `communist_soldier`, `press`)
  - Animated 3D Huey Helicopters, Fluttering National Flags, Moving Military Vehicles,
    Swaying Jungle Palms, Rooftop Helipads, Briefing Rooms & ToppersLab 3D Science Apparatus!
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import imageio_ffmpeg

from backend.config import (
    FAST_AGENT_MODEL,
    OmniStudioConfig,
    call_interaction_with_fallback,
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
    "roblox_history_3d": {
        "label": "🧱 Roblox 3D Narrative Documentary (Multi-Shot Acting, TV/Crowd/Desk/Tunnels/War)",
        "short_name": "Roblox 3D Narrative",
        "description": "Beveled Roblox 3D narrative acting with curved expressive faces, golden-hour crisp shadows & viral ~1.1s fast cuts: living-room TV broadcasts, protest crowds, Oval Office letters, 3D underground tunnel cutaways, bombing trenches & Huey evacuations.",
        "default_palette": ["#b45309", "#991b1b", "#1e3a8a", "#fbbf24"],
    },
    "roblox_viral_story_3d": {
        "label": "🏘️ Roblox 3D Viral Town Story ('In This Town' · Plaza/Street/Classroom/Office)",
        "short_name": "Roblox 3D Viral Story",
        "description": "Vibrant viral Roblox Shorts style: beveled toy rigs, chunky 3D sneakers, spiky hair, 28 expressive faces, low-sun golden shadows, animated particle fountain plaza, suburban ice-cream-truck street, classroom, comic impact bursts & slamming stamps.",
        "default_palette": ["#1fbf6a", "#2b7bf0", "#ffdc1f", "#e8352e"],
    },
    "topperslab_edu_3d": {
        "label": "🔬 2D/3D Code Motion Tutorials & Science Lab (Auto-Synced SFX · No Roblox Characters)",
        "short_name": "2D/3D Motion Lab",
        "description": "High-motion programmatic 2D/3D explainer studio (Veritasium / 3Blue1Brown / ByteByteGo look): live circuits, fields, myth-vs-truth slams, zoom cutaways, charts, physics & architectures with frame-synced SFX and ZERO Roblox characters.",
        "default_palette": ["#00d4aa", "#38bdf8", "#fbbf24", "#f43f5e"],
    },
    "motion_canvas_2d": {
        "label": "✨ 2D/3D Code Motion Graphics Studio (Finance / Tech / Science · Auto-Synced SFX · No Roblox Characters)",
        "short_name": "Code Motion Studio",
        "description": "Bespoke animated Canvas 2D + 3D-projected motion graphics with automated pixel-motion verification, AI-coded scene visuals, smooth kinetic diagrams, animated finance/data curves & ±1ms animation-synced SFX ($0 Flow credits · No Roblox Characters).",
        "default_palette": ["#00d4aa", "#38bdf8", "#fbbf24", "#f43f5e"],
    },
    "fern_noir_3d": {
        "label": "🕵️ Fern 3D Noir Documentary (Mystery & Crime)",
        "short_name": "Fern 3D Noir",
        "description": "High-contrast documentary diorama & investigative character scenes.",
        "default_palette": ["#1f2937", "#ef4444", "#0f172a", "#e2e8f0"],
    },
    "pixel_explainer_3d": {
        "label": "🧊 Pixel / Voxel 3D Tutorial Studio (Isometric Blocks · No Roblox Characters)",
        "short_name": "Pixel / Voxel 3D",
        "description": "Clean isometric colorful 3D voxel stacks and modular blocks with ZERO Roblox or explainer characters.",
        "default_palette": ["#00d4aa", "#38bdf8", "#f59e0b", "#a855f7"],
    },
}

TUTORIAL_NON_ROBLOX_STYLES: Tuple[str, ...] = ("topperslab_edu_3d", "motion_canvas_2d", "pixel_explainer_3d")
MOTION_CANVAS_STYLES: Tuple[str, ...] = ("topperslab_edu_3d", "motion_canvas_2d")
_MOTION_VARIANTS: Tuple[str, ...] = (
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
    "system_architecture_flow",
    "myth_vs_truth",
    "particle_zoom_cutaway",
    "data_comparison_race",
    "finance_growth_curve",
    "circuit_poynting_field",
    "ac_oscillation_cycle",
)

_BESPOKE_STAGED_VARIANTS = {
    "tv_broadcast_living_room",
    "tv_news_studio",
    "street_crowd_despair_protest",
    "oval_office_desk_letter",
    "underground_tunnel_cutaway",
    "battlefield_trench_bombing",
    "suburban_town_street",
    "town_plaza_fountain",
    "school_classroom",
    "everyday_bedroom_office",
}
_VIRAL_STORY_VARIANTS = (
    "suburban_town_street",
    "town_plaza_fountain",
    "school_classroom",
    "everyday_bedroom_office",
    "tv_broadcast_living_room",
    "street_crowd_despair_protest",
)
_HISTORY_VARIANTS = (
    "tv_broadcast_living_room",
    "tv_news_studio",
    "street_crowd_despair_protest",
    "oval_office_desk_letter",
    "underground_tunnel_cutaway",
    "battlefield_trench_bombing",
    "embassy_rooftop_evac",
    "embassy_briefing_room",
    "jungle_patrol",
    "saigon_daylight_street",
    "war_room_map",
    "battlefield_fortress",
    "ancient_temple",
    "throne_palace",
    "suburban_town_street",
    "town_plaza_fountain",
    "school_classroom",
    "everyday_bedroom_office",
)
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
_SELF_CONTAINED_3D_WORLDS = {"tv_news_studio", "suburban_town_street", "town_plaza_fountain", "school_classroom"}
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
    """Recommends the ideal 3D style automatically from the project niche, topic, and active channel."""
    blob = f"{niche or ''} {channel_title or ''} {topic or ''}".lower()
    if is_tutorial_video(niche=niche, topic=topic, channel_title=channel_title):
        if any(k in blob for k in ("voxel", "isometric", "pixel")):
            return "pixel_explainer_3d"
        return "topperslab_edu_3d"
    if any(k in blob for k in ("topperslab", "topper", "education", "science", "physics", "chemistry", "biology", "math", "space")):
        return "topperslab_edu_3d"
    if any(k in blob for k in ("crime", "peaky", "prison", "heist", "mystery")):
        return "fern_noir_3d"
    if any(k in blob for k in ("tech", "gadget", "ai &", "startup", "finance", "business", "invest", "money", "stock", "economy", "crypto")):
        return "motion_canvas_2d"
    return "roblox_history_3d"


def sanitize_style_for_tutorial(
    style_id: str,
    niche: str = "",
    topic: str = "",
    channel_title: str = "",
) -> str:
    """
    Guarantees tutorial / educational videos NEVER use a Roblox character style.
    Coerces any Roblox or character-driven style to a pure character-free 3D tutorial preset.
    """
    if is_tutorial_video(niche=niche, topic=topic, channel_title=channel_title):
        if style_id in TUTORIAL_NON_ROBLOX_STYLES:
            return style_id
        rec = auto_recommend_threejs_style(niche=niche, channel_title=channel_title, topic=topic)
        logger.info(
            "Tutorial video detected (niche='%s', topic='%s'): overriding style '%s' -> '%s' (no Roblox explainer characters).",
            niche,
            topic[:48],
            style_id,
            rec,
        )
        return rec
    return style_id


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


def _extract_tutorial_step_labels(scene: SceneClipSpec, callout: str) -> List[str]:
    """Extracts 3 crisp uppercase workflow step badges for 3D tutorial pipeline scenes."""
    ch = re.sub(r"^chapter\s*\d+\s*[:\-]?\s*", "", (scene.chapter_label or "").strip(), flags=re.IGNORECASE)
    ch = re.sub(r"[^A-Za-z0-9\s\-\.\+\/]", "", ch).strip().upper()[:16]
    co = re.sub(r"[^A-Za-z0-9\s\-\.\+\/]", "", (callout or "").strip()).strip().upper()[:16]
    idx = int(scene.scene_index or 1)
    step1 = ch or f"STEP {idx:02d} INPUT"
    step2 = co if (co and co != step1) else "CORE PROCESS"
    step3 = "3D OUTPUT"
    return [step1[:16], step2[:16], step3[:16]]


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
    clean_ch = re.sub(r"^chapter\s*\d+\s*[:\-]?\s*", "", (scene.chapter_label or "").strip(), flags=re.IGNORECASE).strip()
    raw_callout = (scene.on_screen_callout or "").strip()
    headline = (raw_callout or clean_ch or agent1.topic or f"CONCEPT {idx:02d}").strip().upper()[:36]
    subline = (clean_ch or agent1.topic or "VISUAL BREAKDOWN").strip().upper()[:44]

    eq_match = re.search(r"([A-Za-z0-9/()^+\-×·\s]{2,18}=\s*[A-Za-z0-9/()^+\-×·\s]{2,22})", f"{raw_callout} {scene.voiceover_text}")
    equation = eq_match.group(1).strip()[:36] if eq_match else ""
    if not equation:
        if "poynting" in full_blob or ("electric" in full_blob and "field" in full_blob):
            equation = "S = (1/μ₀) E × B"
        elif "compound" in full_blob or "interest" in full_blob:
            equation = "A = P (1 + r)^t"
        elif "mirror" in full_blob or "lens" in full_blob:
            equation = "1/f = 1/v + 1/u"

    motion_data: Dict[str, Any] = {
        "headline": headline,
        "subline": subline,
        "equation": equation,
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

    if style_id == "fern_noir_3d":
        return {
            "style_id": "fern_noir_3d",
            "set_variant": "noir_city",
            "lighting_mood": _infer_lighting_mood(blob, "saigon_daylight_street", idx),
            "palette": THREEJS_STYLE_PRESETS["fern_noir_3d"]["default_palette"],
            "callout": callout,
            "show_callout": bool(show_callout),
            "show_role_badges": bool(show_role_badges),
            "chapter_label": scene.chapter_label or "CASE FILE",
            "camera_shot": camera_shot,
        }

    if style_id == "pixel_explainer_3d":
        return {
            "style_id": "pixel_explainer_3d",
            "set_variant": "voxel_blocks",
            "lighting_mood": "daylight_clear",
            "palette": THREEJS_STYLE_PRESETS["pixel_explainer_3d"]["default_palette"],
            "callout": callout,
            "show_callout": bool(show_callout),
            "show_role_badges": bool(show_role_badges),
            "show_presenter": False,
            "no_roblox_characters": True,
            "characters": [],
            "chapter_label": scene.chapter_label or "3D TUTORIAL",
            "camera_shot": "isometric_float" if idx % 2 == 1 else camera_shot,
        }

    if style_id == "roblox_viral_story_3d":
        if any(k in scene_blob for k in ("school", "class", "teacher", "quiz", "test", "homework", "student", "chalkboard")):
            set_variant = "school_classroom"
        elif any(k in scene_blob for k in ("mayor", "plaza", "fountain", "podium", "speech", "law", "rule", "banned", "town square")):
            set_variant = "town_plaza_fountain"
        elif any(k in scene_blob for k in ("bedroom", "room", "computer", "office", "sleep", "alarm", "morning", "desk", "laptop", "game")):
            set_variant = "everyday_bedroom_office"
        elif any(k in scene_blob for k in ("tv", "television", "living room", "sofa", "news")):
            set_variant = "tv_broadcast_living_room"
        elif any(k in scene_blob for k in ("street", "town", "ice cream", "neighborhood", "sidewalk", "walk", "house", "road")):
            set_variant = "suburban_town_street"
        else:
            set_variant = _VIRAL_STORY_VARIANTS[(idx - 1) % len(_VIRAL_STORY_VARIANTS)]
            if set_variant == prev_variant:
                set_variant = _VIRAL_STORY_VARIANTS[idx % len(_VIRAL_STORY_VARIANTS)]

        lighting_mood = "indoor_bright" if set_variant in ("school_classroom", "everyday_bedroom_office", "tv_broadcast_living_room") else (
            "tense_night" if any(k in scene_blob for k in ("midnight", "night", "dark", "stars")) else "golden_viral"
        )
        diegetic = _extract_diegetic_props(scene, scene_blob)
        return {
            "style_id": "roblox_viral_story_3d",
            "set_variant": set_variant,
            "lighting_mood": lighting_mood,
            "look_preset": "golden_viral",
            "fx_mode": "auto",
            "weather": "clear",
            "flags": [],
            "palette": THREEJS_STYLE_PRESETS["roblox_viral_story_3d"]["default_palette"],
            "callout": callout,
            "show_callout": bool(show_callout),
            "show_role_badges": bool(show_role_badges),
            "chapter_label": scene.chapter_label or "VIRAL STORY 3D",
            "camera_shot": camera_shot,
            "characters": [],
            **diegetic,
        }

    # roblox_history_3d — Narrative-First Staging matching the ACTUAL narration events!
    if any(k in scene_blob for k in ("tv", "television", "broadcast", "living room", "watching news", "families watched", "american homes", "evening news", "on screen", "watched in horror", "watched in shock", "lost the war")):
        set_variant = "tv_broadcast_living_room"
    elif any(k in scene_blob for k in ("news anchor", "cronkite", "journalist", "media", "reporter", "cbs", "nbc", "press room", "headline", "televised")):
        set_variant = "tv_news_studio"
    elif any(k in scene_blob for k in ("protest", "anti-war", "antiwar", "demonstrat", "rally", "despair", "grief", "public outrage", "backlash", "campus", "student", "crowd", "americans wept", "marched")):
        set_variant = "street_crowd_despair_protest"
    elif any(k in scene_blob for k in ("tunnel", "underground", "cu chi", "subterranean", "250-mile", "250 mile", "250 km", "beneath the", "trapdoor", "buried city")):
        set_variant = "underground_tunnel_cutaway"
    elif any(k in scene_blob for k in ("letter", "unread", "truman", "white house", "oval office", "president", "desk", "telegram", "cable", "pentagon papers", "signed", "nixon", "johnson", "kennedy", "kissinger")):
        set_variant = "oval_office_desk_letter"
    elif any(k in scene_blob for k in ("helicopter", "huey", "rooftop", "evacuat", "airlift", "chopper", "frequent wind")):
        set_variant = "embassy_rooftop_evac"
    elif any(k in scene_blob for k in ("bomb", "airstrike", "b-52", "napalm", "rolling thunder", "trench", "shelling", "artillery", "firepower", "jet", "explosion", "tet offensive")):
        set_variant = "battlefield_trench_bombing"
    elif any(k in scene_blob for k in ("jungle", "forest", "viet cong", "guerrilla", "patrol", "river", "monsoon", "village", "ambush")):
        set_variant = "jungle_patrol"
    elif any(k in scene_blob for k in ("map", "strategy", "war room", "plan", "council", "domino theory")):
        set_variant = "war_room_map"
    elif any(k in scene_blob for k in ("embassy", "diplomat", "pentagon", "briefing", "treaty", "classified")):
        set_variant = "embassy_briefing_room"
    elif any(k in scene_blob for k in ("saigon", "street", "city", "town", "refugee", "boulevard", "gate", "palace")):
        set_variant = "saigon_daylight_street"
    elif any(k in scene_blob for k in ("battle", "army", "soldier", "fort", "siege", "invasion", "tank", "offensive")):
        set_variant = "battlefield_fortress"
    elif any(k in scene_blob for k in ("temple", "ancient", "god", "shrine", "monk", "ritual", "hanuman", "ram", "shiva", "myth")):
        set_variant = "ancient_temple"
    else:
        modern_cycle = (
            "tv_broadcast_living_room",
            "underground_tunnel_cutaway",
            "street_crowd_despair_protest",
            "oval_office_desk_letter",
            "battlefield_trench_bombing",
            "embassy_rooftop_evac",
            "jungle_patrol",
            "saigon_daylight_street",
        )
        set_variant = modern_cycle[(idx - 1) % len(modern_cycle)]
        if set_variant == prev_variant:
            set_variant = modern_cycle[idx % len(modern_cycle)]

    lighting_mood = _infer_lighting_mood(blob, set_variant, idx)
    diegetic = _extract_diegetic_props(scene, scene_blob)
    weather = "rain" if any(k in scene_blob for k in ("rain", "monsoon", "storm")) else "clear"

    # Bespoke furniture/crowd-staged worlds keep their exact couch/desk/TV/tunnel-aligned cast
    if set_variant in _BESPOKE_STAGED_VARIANTS:
        chars: List[Dict[str, Any]] = []
        flags = ["us_flag", "vietnam_communist"]
    else:
        chars, flags = _build_story_cast(blob, set_variant, idx)

    return {
        "style_id": "roblox_history_3d",
        "set_variant": set_variant,
        "lighting_mood": lighting_mood,
        "look_preset": "golden_viral",
        "fx_mode": "auto",
        "weather": weather,
        "flags": flags,
        "palette": THREEJS_STYLE_PRESETS["roblox_history_3d"]["default_palette"],
        "callout": callout,
        "show_callout": bool(show_callout),
        "show_role_badges": bool(show_role_badges),
        "chapter_label": scene.chapter_label or "HISTORY 3D",
        "camera_shot": camera_shot,
        "characters": chars,
        **diegetic,
    }


def generate_threejs_scenic_backdrop(
    scene: SceneClipSpec,
    agent1: Agent1Output,
    blueprint: Dict[str, Any],
    out_png: Path,
    *,
    config: Optional[OmniStudioConfig] = None,
    flow_mcp_url: str = "",
    nano_banana_tier: str = "highest",
) -> Optional[Path]:
    """
    Generates a photorealistic, empty-stage Nano Banana scenic environment plate
    matching the scene's script & time-of-day lighting to wrap behind the 3D Roblox stage.
    """
    out_png = Path(out_png)
    if out_png.exists() and out_png.stat().st_size > 12000:
        return out_png

    cfg = config or OmniStudioConfig()
    mood = blueprint.get("lighting_mood", "daylight_clear")
    mood_desc = {
        "daylight_clear": "bright vivid sunlit clear daylight with blue sky and crisp architectural shadows",
        "tropical_overcast": "bright misty tropical daytime overcast daylight with lush humid green haze",
        "golden_sunset": "dramatic warm golden-hour sunset sky with rich amber and orange horizon glow",
        "indoor_bright": "brightly lit realistic architectural interior with warm overhead lamps and windows",
        "tense_night": "cinematic moonlit night with dramatic city/torch highlights",
    }.get(mood, "bright vivid daylight")

    set_var = blueprint.get("set_variant", "saigon_daylight_street").replace("_", " ")
    is_tutorial_plate = bool(
        blueprint.get("no_roblox_characters")
        or blueprint.get("style_id") in TUTORIAL_NON_ROBLOX_STYLES
        or is_tutorial_video(agent1.niche, agent1.topic)
    )
    if is_tutorial_plate:
        prompt = (
            f"Clean futuristic 3D instructional studio background plate for a visual tutorial about '{agent1.topic}'. "
            f"Theme: {set_var}. Subtle glowing geometric blueprint depth, soft teal and sapphire studio ambient light, "
            f"minimalist modern laboratory/tech environment with deep depth of field. "
            f"IMPORTANT: STRICTLY EMPTY background plate — ZERO people, ZERO teachers, ZERO Roblox characters, "
            f"ZERO cartoon avatars, ZERO faces, ZERO text, ZERO watermarks."
        )
    else:
        prompt = (
            f"Wide-angle cinematic scenic environment background plate for a documentary about '{agent1.topic}'. "
            f"Setting: {set_var}. Scene context: {scene.visual_prompt_veo_omni[:220]}. "
            f"Lighting: {mood_desc}. Ultra-detailed realistic architecture, sky, distant horizon, and atmospheric depth. "
            f"IMPORTANT: EMPTY stage background plate — ZERO close-up people, ZERO foreground faces, ZERO text, ZERO watermarks."
        )
    try:
        from backend.flow_mcp_bridge import DEFAULT_FLOW_MCP_URL, probe_flow_mcp
        from render_engine.thumbnail_studio import _call_ai_image_generation

        mcp_u = (flow_mcp_url or "").strip() or DEFAULT_FLOW_MCP_URL
        mcp_ok = bool((probe_flow_mcp(mcp_u, fetch_status=False) or {}).get("reachable"))
        raw_bytes, _eng = _call_ai_image_generation(
            prompt=prompt,
            reference_paths=[],
            config=cfg,
            nano_banana_tier=nano_banana_tier,
            flow_mcp_url=mcp_u,
            prefer_flow_local=mcp_ok,
            aspect_ratio="16:9",
        )
        if raw_bytes and len(raw_bytes) > 8192:
            out_png.parent.mkdir(parents=True, exist_ok=True)
            out_png.write_bytes(raw_bytes)
            return out_png
    except Exception as exc:
        logger.debug("Nano Banana 3D scenic backdrop skipped for scene %d: %s", scene.scene_index, exc)
    return None


def plan_threejs_scene_blueprint(
    scene: SceneClipSpec,
    agent1: Agent1Output,
    *,
    style_id: str = "roblox_history_3d",
    config: Optional[OmniStudioConfig] = None,
    use_ai_director: bool = True,
    generate_custom_js: bool = False,
    show_callout: bool = False,
    show_role_badges: bool = False,
    prev_variant: str = "",
    prev_motion_variant: str = "",
) -> Dict[str, Any]:
    """
    Plans a rich multi-shot 3D Three.js or 2D/3D Code Motion Graphics blueprint matching the exact narration.
    For tutorial / educational videos, strictly enforces character-free presets
    (`topperslab_edu_3d` / `motion_canvas_2d` / `pixel_explainer_3d`) with ZERO Roblox explainer characters.
    """
    style_id = sanitize_style_for_tutorial(style_id, niche=agent1.niche, topic=agent1.topic)
    is_motion_canvas = style_id in MOTION_CANVAS_STYLES
    is_tutorial_no_roblox = bool(
        style_id in TUTORIAL_NON_ROBLOX_STYLES
        or is_tutorial_video(agent1.niche, agent1.topic)
    )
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

    if not use_ai_director or not getattr(cfg, "has_valid_gemini_key", False):
        if is_tutorial_no_roblox:
            bp["show_presenter"] = False
            bp["no_roblox_characters"] = True
            bp["characters"] = []
        return bp

    try:
        client = get_genai_client(cfg.gemini_api_key, location="global")
        if is_tutorial_no_roblox:
            allowed_sets = _EDU_VARIANTS if is_motion_canvas else ("voxel_blocks",)
            prompt = (
                f"You are an Award-Winning 2D/3D Motion Graphics Director (Veritasium / 3Blue1Brown / ByteByteGo / Kurzgesagt style).\n"
                f"STRICT RULE: ZERO Roblox characters, ZERO human presenters, ZERO teachers — 100% pure animated visual diagrams, circuits, curves, data races, architectures & equations.\n"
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
                f"- motion_data: object with keys `headline` (<=32 chars ALL-CAPS), `subline` (<=40 chars), `equation` (short formula or ''), `myth_text` (<=28 chars), `truth_text` (<=28 chars)\n"
            )
        else:
            allowed_sets = (
                _VIRAL_STORY_VARIANTS if style_id == "roblox_viral_story_3d" else _HISTORY_VARIANTS
            )
            prompt = (
                f"You are an Award-Winning Roblox 3D Documentary Director (Zack D. Films / Fern style).\n"
                f"Style: {style_id}\nTopic: {agent1.topic} ({agent1.niche})\n"
                f"Scene {scene.scene_index}: {scene.chapter_label}\n"
                f"Narration to ACT OUT visually: {scene.voiceover_text[:340]}\n"
                f"Visual cue: {scene.visual_prompt_veo_omni[:260]}\n"
                f"Previous scene set_variant (avoid repeating if narration moves forward): {prev_variant or 'none'}\n\n"
                f"PICK THE EXACT NARRATIVE WORLD that visually acts out the narration:\n"
                f"- 'tv_broadcast_living_room': American families seated on a sofa watching Breaking News on a vintage CRT TV in shock & despair (e.g., news of losing the war, shock on the home front, evening TV reports)\n"
                f"- 'tv_news_studio': Retro TV evening news anchor at desk with glowing live Special Report screen\n"
                f"- 'street_crowd_despair_protest': 11-person American street crowd grieving/kneeling in front of a glowing TV shop window + protesters marching with picket signs\n"
                f"- 'oval_office_desk_letter': President/Leader seated at executive desk reading/slamming an unread letter, telegram, treaty, or classified Pentagon dossier\n"
                f"- 'underground_tunnel_cutaway': Literal 3D cross-section cutaway showing jungle & US patrol ABOVE and lit underground Cu Chi tunnel fighters BELOW\n"
                f"- 'battlefield_trench_bombing': Soldiers crouched taking cover behind sandbags while fighter jets & smoke plumes erupt overhead\n"
                f"- 'embassy_rooftop_evac': Daylight embassy rooftop helipad with hovering Huey chopper & urgent evacuees\n"
                f"- 'embassy_briefing_room' / 'war_room_map': Strategy table & tactical Vietnam map\n"
                f"- 'jungle_patrol' / 'saigon_daylight_street' / 'battlefield_fortress' / 'ancient_temple'\n\n"
                f"Return STRICT JSON ONLY (no markdown fences) with keys:\n"
                f"- set_variant: one of {list(allowed_sets)}\n"
                f"- lighting_mood: one of {list(_LIGHTING_MOODS)} (bright/sunset/indoor unless script is explicitly night)\n"
                f"- weather: 'clear' or 'rain'\n"
                f"- tv_headline: crisp 2-5 word ALL-CAPS headline shown ON the TV screen (e.g. 'U.S. LOSES VIETNAM WAR')\n"
                f"- tv_subline: crisp 3-6 word ALL-CAPS lower-third chyron on the TV screen\n"
                f"- tv_mood: 'defeat' or 'crisis'\n"
                f"- document_title: crisp 2-3 word cover title stamped on the physical desk letter/file (e.g. 'HANOI 1946')\n"
                f"- sign_texts: array of 4 short protest picket sign slogans (2-3 words each)\n"
            )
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
                if parsed.get("weather") in ("clear", "rain"):
                    bp["weather"] = parsed["weather"]
                for k_str, max_len in (("tv_headline", 34), ("tv_subline", 38), ("document_title", 22)):
                    if isinstance(parsed.get(k_str), str) and parsed[k_str].strip():
                        bp[k_str] = parsed[k_str].strip().upper()[:max_len]
                if parsed.get("tv_mood") in ("defeat", "crisis"):
                    bp["tv_mood"] = parsed["tv_mood"]
                if isinstance(parsed.get("sign_texts"), list) and len(parsed["sign_texts"]) >= 2:
                    bp["sign_texts"] = [str(s).strip().upper()[:18] for s in parsed["sign_texts"][:4] if str(s).strip()]
                if isinstance(parsed.get("tutorial_steps"), list) and len(parsed["tutorial_steps"]) >= 2:
                    bp["tutorial_steps"] = [str(s).strip().upper()[:18] for s in parsed["tutorial_steps"][:3] if str(s).strip()]

                # Keep bespoke furniture-staged worlds & pure 3D tutorial/explainer styles free of injected cast!
                if is_tutorial_no_roblox or bp["set_variant"] in _BESPOKE_STAGED_VARIANTS:
                    bp["characters"] = []
                elif not bp.get("characters"):
                    c_list, f_list = _build_story_cast(
                        f"{scene.chapter_label} {scene.voiceover_text} {agent1.topic}".lower(),
                        bp["set_variant"],
                        int(scene.scene_index),
                    )
                    bp["characters"] = c_list
                    bp["flags"] = f_list
    except Exception as exc:
        logger.debug("AI 3D blueprint enrichment fell back to heuristic: %s", exc)

    if is_tutorial_no_roblox:
        bp["style_id"] = style_id
        bp["show_presenter"] = False
        bp["no_roblox_characters"] = True
        bp["characters"] = []

    if generate_custom_js:
        try:
            client = get_genai_client(cfg.gemini_api_key, location="global")
            if is_motion_canvas:
                js_prompt = (
                    f"Write a JavaScript function body for `function(spec, helpers)` that returns a smooth, high-motion "
                    f"HTML5 Canvas 2D renderer `function(ctx, W, H, t, u) {{ ... }}` (where `t` is seconds and `u` is 0..1 progress) "
                    f"in the exact visual quality of Veritasium / 3Blue1Brown / ByteByteGo / Kurzgesagt.\n"
                    f"STRICT RULES:\n"
                    f"1. ZERO Roblox characters, ZERO teachers, ZERO humans, ZERO faces — 100% pure animated motion graphics!\n"
                    f"2. CONTINUOUS MOTION from u=0 to u=1: draw elements progressively using `helpers.prog(u, a, b)` + `helpers.easeOutCubic` / `helpers.easeOutBack`, "
                    f"animate glowing particles/curves/gauges/waves continuously with `t`, and NEVER leave the canvas static!\n"
                    f"3. Work cleanly on BOTH 16:9 Landscape (`W > H`) and 9:16 Portrait (`H > W`) by drawing onto a responsive virtual layout or scaling from 1920x1080.\n"
                    f"4. Schedule 4-6 crisp animation-synced sound effects at the top of the factory using `helpers.emitSfx(uPos, sfxName, gain, true)` "
                    f"(allowed sfxName values: 'whoosh', 'pop', 'switch_snap', 'spark_burst', 'stamp_slam', 'tick', 'chime', 'power_bloom', 'hum_swell') "
                    f"at the EXACT normalized timestamps `uPos` where visual reveals/impacts happen!\n"
                    f"Available helpers:\n"
                    f"- `helpers.clamp(v, a, b)`, `helpers.lerp(a, b, t)`, `helpers.prog(u, a, b)`\n"
                    f"- `helpers.easeOutCubic(x)`, `helpers.easeInOutCubic(x)`, `helpers.easeOutBack(x)`, `helpers.easeOutElastic(x)`\n"
                    f"- `helpers.drawStudioBackdrop(ctx, W, H, t, accentHex)`\n"
                    f"- `helpers.drawRoundedRect(ctx, x, y, w, h, r)`\n"
                    f"- `helpers.drawGlowCircle(ctx, x, y, r, colorHex, alpha, glowR)`\n"
                    f"- `helpers.drawArrowHead(ctx, x, y, angle, size, colorHex)`\n"
                    f"- `helpers.evalCubic(p0, p1, p2, p3, t)`\n"
                    f"- `helpers.drawFlowCurve(ctx, p0, p1, p2, p3, t, progress, opts)`\n"
                    f"- `helpers.drawParticleBurst(ctx, x, y, progress, color1, color2, count)`\n"
                    f"- `helpers.drawBattery(ctx, cx, cy, scale, label)`\n"
                    f"- `helpers.drawLightBulb(ctx, cx, cy, lit, scale, t)`\n"
                    f"- `helpers.drawServerNode(ctx, cx, cy, w, h, title, sub, accentHex, active, t)`\n"
                    f"- `helpers.drawStampBadge(ctx, cx, cy, text, colorHex, progress, rot)`\n"
                    f"- `helpers.emitSfx(uPos, sfxName, gain, true)`\n\n"
                    f"Topic: {agent1.topic} ({agent1.niche})\n"
                    f"Scene {scene.scene_index} ({scene.chapter_label}): {scene.voiceover_text[:320]}\n"
                    f"Visual direction: {scene.visual_prompt_veo_omni[:260]}\n"
                    f"Return ONLY raw JavaScript statements ending with `return function(ctx, W, H, t, u) {{ ... }};` (no markdown fences, no outer function signature)."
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
                models=[resolve_current_model(FAST_AGENT_MODEL, "gemini-3.8-flash")],
                max_retries=1,
                input=js_prompt,
            )
            js_code = (getattr(inter_js, "output_text", None) or "").strip()
            js_code = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", js_code).strip()
            if "return" in js_code and len(js_code) > 80:
                if is_motion_canvas:
                    bp["custom_canvas_js"] = js_code
                else:
                    bp["custom_scene_js"] = js_code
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
    style_id: str = "roblox_history_3d",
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
    flow_mcp_url: str = "",
    nano_banana_tier: str = "highest",
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """
    Renders a range of Agent 2 scenes directly in Three.js WebGL 3D ($0 video credits),
    optionally compositing Nano Banana realistic scenic backdrops behind the 3D scene,
    saves MP4 clips into `custom_dir`, and attaches them to `agent2_data` cleanly.
    For tutorial videos, strictly enforces character-free Three.js presets (zero Roblox explainers).
    """
    custom_dir = Path(custom_dir)
    custom_dir.mkdir(parents=True, exist_ok=True)
    cfg = config or OmniStudioConfig()
    style_id = sanitize_style_for_tutorial(style_id, niche=agent1.niche, topic=agent1.topic)
    is_tutorial_no_roblox = bool(
        style_id in TUTORIAL_NON_ROBLOX_STYLES
        or is_tutorial_video(agent1.niche, agent1.topic)
    )

    def _report(pct: int, msg: str, status: str = "running") -> None:
        logger.info("[ThreeJS3D %s] %d%% — %s", project_id[:8], pct, msg)
        if db is not None:
            try:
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
    }

    if not targets:
        _report(100, "All selected scenes already have local clips attached.", status="done")
        return summary

    total = len(targets)
    last_variant = ""
    last_motion_variant = ""
    for pos_i, sc in enumerate(targets, start=1):
        s_idx = int(sc.scene_index)
        pct_base = int(((pos_i - 1) / total) * 92) + 4
        _report(pct_base, f"Choreographing & rendering Scene {s_idx}/{end_s} ({style_id})...")
        try:
            spec = plan_threejs_scene_blueprint(
                sc,
                agent1,
                style_id=style_id,
                config=cfg,
                use_ai_director=use_ai_director,
                generate_custom_js=generate_custom_js,
                show_callout=bool(show_callout),
                show_role_badges=bool(show_role_badges),
                prev_variant=last_variant,
                prev_motion_variant=last_motion_variant,
            )
            last_variant = str(spec.get("set_variant") or "")
            last_motion_variant = str(spec.get("motion_variant") or "")
            spec["scene_index"] = s_idx
            spec["cut_pacing"] = "documentary" if str(cut_pacing).lower().startswith("doc") else "viral"
            spec["look_preset"] = look_preset if look_preset in _LOOK_PRESETS else "golden_viral"
            spec["fx_mode"] = fx_mode if fx_mode in _FX_MODES else "auto"
            if is_tutorial_no_roblox:
                spec["style_id"] = style_id
                spec["show_presenter"] = False
                spec["no_roblox_characters"] = True
                spec["characters"] = []
            if (
                use_nanobanana_backdrops
                and style_id not in MOTION_CANVAS_STYLES
                and last_variant not in _SELF_CONTAINED_3D_WORLDS
            ):
                bd_png = custom_dir / f"scene_{s_idx:03d}_backdrop.png"
                gen_bd = generate_threejs_scenic_backdrop(
                    sc,
                    agent1,
                    spec,
                    bd_png,
                    config=cfg,
                    flow_mcp_url=flow_mcp_url,
                    nano_banana_tier=nano_banana_tier,
                )
                if gen_bd is not None:
                    spec["backdrop_image_path"] = str(gen_bd)
                    summary["backdrops_generated"].append(s_idx)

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
            arr_pos = scenes_by_idx[s_idx]
            upd_a2["scenes"][arr_pos]["custom_asset_path"] = str(out_mp4)
            upd_a2["scenes"][arr_pos]["asset_mode"] = "custom_upload"
            if db is not None:
                db.update_project_stage(project_id, agent2_data=upd_a2)
            summary["scenes_rendered"].append(s_idx)
            summary["video_paths"][s_idx] = str(out_mp4)
            summary["preview_paths"][s_idx] = str(prev_png)
        except Exception as exc:
            logger.warning("Three.js render failed for scene %d: %s", s_idx, exc)
            summary["scenes_failed"].append({"scene_index": s_idx, "error": str(exc)})

    _report(
        100,
        f"Rendered {len(summary['scenes_rendered'])}/{total} Three.js 3D scene clip(s)!",
        status="done",
    )
    return summary

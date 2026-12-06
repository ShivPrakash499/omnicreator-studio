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
    resolve_current_model,
)
from backend.schemas import Agent1Output, Agent2Output, SceneClipSpec
from storage.db import OmniDatabase

logger = logging.getLogger("omni_studio.threejs_engine")

THREEJS_STUDIO_DIR: Path = Path(__file__).resolve().parent.parent / "threejs_studio"
RENDER_SCRIPT_PATH: Path = THREEJS_STUDIO_DIR / "render_scene.mjs"

THREEJS_STYLE_PRESETS: Dict[str, Dict[str, Any]] = {
    "roblox_history_3d": {
        "label": "🧱 Roblox 3D History & Documentary (Embassy, War, Jungle, Daylight & Flags)",
        "short_name": "Roblox 3D History",
        "description": "Identified Roblox characters (US Flag/Communist badges on coat & cap), animated choppers/vehicles, dynamic daylight/sunset lighting + Nano Banana backdrops.",
        "default_palette": ["#b45309", "#991b1b", "#1e3a8a", "#fbbf24"],
    },
    "topperslab_edu_3d": {
        "label": "🔬 ToppersLab 3D Science & Education Lab (Optics, Atoms & Math)",
        "short_name": "ToppersLab 3D Lab",
        "description": "Interactive 3D Physics/Optics ray diagrams, atoms, DNA, gears, and holographic formula cards.",
        "default_palette": ["#00d4aa", "#38bdf8", "#fbbf24", "#f43f5e"],
    },
    "fern_noir_3d": {
        "label": "🕵️ Fern 3D Noir Documentary (Mystery & Crime)",
        "short_name": "Fern 3D Noir",
        "description": "High-contrast documentary diorama & investigative character scenes.",
        "default_palette": ["#1f2937", "#ef4444", "#0f172a", "#e2e8f0"],
    },
    "pixel_explainer_3d": {
        "label": "🧊 Pixel / Voxel 3D Explainer (Isometric Studio)",
        "short_name": "Pixel / Voxel 3D",
        "description": "Clean isometric colorful voxel stacks with floating 3D callout cards.",
        "default_palette": ["#00d4aa", "#38bdf8", "#f59e0b", "#a855f7"],
    },
}

_HISTORY_VARIANTS = (
    "embassy_rooftop_evac",
    "embassy_briefing_room",
    "jungle_patrol",
    "saigon_daylight_street",
    "war_room_map",
    "battlefield_fortress",
    "ancient_temple",
    "throne_palace",
)
_EDU_VARIANTS = ("optics_mirror_lens", "atom_quantum", "dna_biology", "mechanics_forces", "math_graph_3d")
_LIGHTING_MOODS = ("daylight_clear", "tropical_overcast", "golden_sunset", "indoor_bright", "tense_night")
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


def auto_recommend_threejs_style(niche: str, channel_title: str = "") -> str:
    """Recommends the ideal 3D style automatically from the project niche and active channel."""
    blob = f"{niche or ''} {channel_title or ''}".lower()
    if any(k in blob for k in ("topperslab", "topper", "education", "science", "physics", "chemistry", "biology", "math", "space")):
        return "topperslab_edu_3d"
    if any(k in blob for k in ("crime", "peaky", "prison", "heist", "mystery")):
        return "fern_noir_3d"
    if any(k in blob for k in ("tech", "gadget", "ai &", "startup", "finance", "business")):
        return "pixel_explainer_3d"
    return "roblox_history_3d"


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


def _heuristic_scene_blueprint(scene: SceneClipSpec, agent1: Agent1Output, style_id: str) -> Dict[str, Any]:
    """Zero-cost choreographer generating script-matched sets, daylight/sunset lighting, faction cast & movement paths."""
    idx = int(scene.scene_index)
    blob = f"{scene.chapter_label} {scene.voiceover_text} {scene.visual_prompt_veo_omni} {scene.on_screen_callout} {agent1.topic}".lower()

    callout = (scene.on_screen_callout or scene.chapter_label or f"SCENE {idx:02d}").strip()
    if len(callout) > 46:
        callout = callout[:43].rstrip() + "..."

    camera_shot = _CAMERA_SHOTS[(idx - 1) % len(_CAMERA_SHOTS)]

    if style_id == "topperslab_edu_3d":
        if any(k in blob for k in ("mirror", "lens", "optics", "refract", "reflect", "concave", "convex", "focus", "focal", "ray", "light", "image")):
            set_variant = "optics_mirror_lens"
        elif any(k in blob for k in ("atom", "electron", "proton", "quantum", "nucleus", "orbit", "chem", "molecule")):
            set_variant = "atom_quantum"
        elif any(k in blob for k in ("dna", "cell", "gene", "bio", "protein", "helix", "human", "organ")):
            set_variant = "dna_biology"
        elif any(k in blob for k in ("gear", "force", "torque", "newton", "motion", "velocity", "gravity", "planet", "orbit", "engine")):
            set_variant = "mechanics_forces"
        else:
            set_variant = _EDU_VARIANTS[(idx - 1) % len(_EDU_VARIANTS)]

        return {
            "style_id": "topperslab_edu_3d",
            "set_variant": set_variant,
            "lighting_mood": "indoor_bright",
            "palette": THREEJS_STYLE_PRESETS["topperslab_edu_3d"]["default_palette"],
            "callout": callout,
            "chapter_label": scene.chapter_label or "TOPPERSLAB 3D",
            "camera_shot": camera_shot if idx % 3 != 0 else "isometric_float",
        }

    if style_id == "fern_noir_3d":
        return {
            "style_id": "fern_noir_3d",
            "set_variant": "noir_city",
            "lighting_mood": _infer_lighting_mood(blob, "saigon_daylight_street", idx),
            "palette": THREEJS_STYLE_PRESETS["fern_noir_3d"]["default_palette"],
            "callout": callout,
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
            "chapter_label": scene.chapter_label or "3D EXPLAINER",
            "camera_shot": "isometric_float" if idx % 2 == 1 else camera_shot,
        }

    # roblox_history_3d — rich modern + historical documentary sets!
    if any(k in blob for k in ("helicopter", "huey", "rooftop", "evacuat", "airlift", "chopper")):
        set_variant = "embassy_rooftop_evac"
    elif any(k in blob for k in ("embassy", "diplomat", "white house", "pentagon", "briefing", "office", "president", "kissinger", "treaty", "classified")):
        set_variant = "embassy_briefing_room"
    elif any(k in blob for k in ("jungle", "forest", "viet cong", "guerrilla", "tunnel", "patrol", "river", "monsoon", "village")):
        set_variant = "jungle_patrol"
    elif any(k in blob for k in ("saigon", "street", "city", "town", "protest", "crowd", "refugee", "march", "boulevard", "gate")):
        set_variant = "saigon_daylight_street"
    elif any(k in blob for k in ("map", "strategy", "plan", "council", "border", "spy")):
        set_variant = "war_room_map"
    elif any(k in blob for k in ("battle", "army", "soldier", "fort", "siege", "invasion", "tank", "artillery", "offensive", "tet")):
        set_variant = "battlefield_fortress"
    elif any(k in blob for k in ("temple", "ancient", "god", "shrine", "monk", "ritual", "hanuman", "ram", "shiva", "myth")):
        set_variant = "ancient_temple"
    else:
        modern_cycle = ("embassy_rooftop_evac", "saigon_daylight_street", "embassy_briefing_room", "jungle_patrol", "battlefield_fortress")
        set_variant = modern_cycle[(idx - 1) % len(modern_cycle)]

    lighting_mood = _infer_lighting_mood(blob, set_variant, idx)
    chars, flags = _build_story_cast(blob, set_variant, idx)
    weather = "rain" if any(k in blob for k in ("rain", "monsoon", "storm")) else "clear"

    return {
        "style_id": "roblox_history_3d",
        "set_variant": set_variant,
        "lighting_mood": lighting_mood,
        "weather": weather,
        "flags": flags,
        "palette": THREEJS_STYLE_PRESETS["roblox_history_3d"]["default_palette"],
        "callout": callout,
        "chapter_label": scene.chapter_label or "HISTORY 3D",
        "camera_shot": camera_shot,
        "characters": chars,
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
) -> Dict[str, Any]:
    """
    Plans a rich 3D Three.js scene blueprint using smart heuristics, optionally upgraded
    by Gemini 3.8 Flash choreographer (choosing bright/sunset/indoor lighting, faction outfits,
    flag badges, and real character movement paths!).
    """
    bp = _heuristic_scene_blueprint(scene, agent1, style_id)
    cfg = config or OmniStudioConfig()

    if not use_ai_director or not getattr(cfg, "has_valid_gemini_key", False):
        return bp

    try:
        client = get_genai_client(cfg.gemini_api_key, location="global")
        allowed_sets = _EDU_VARIANTS if style_id == "topperslab_edu_3d" else _HISTORY_VARIANTS
        prompt = (
            f"You are a 3D Documentary Cinematography Director for Three.js Roblox/3D scenes.\n"
            f"Style: {style_id}\nTopic: {agent1.topic} ({agent1.niche})\n"
            f"Scene {scene.scene_index}: {scene.chapter_label}\n"
            f"Voiceover: {scene.voiceover_text[:280]}\n"
            f"Visual cue: {scene.visual_prompt_veo_omni[:280]}\n\n"
            f"Return STRICT JSON ONLY (no markdown fences) with keys:\n"
            f"- set_variant: one of {list(allowed_sets)}\n"
            f"- lighting_mood: one of {list(_LIGHTING_MOODS)} (use daylight_clear, tropical_overcast, golden_sunset, or indoor_bright unless script is explicitly at night!)\n"
            f"- camera_shot: one of {list(_CAMERA_SHOTS)}\n"
            f"- callout: crisp <=36 char on-screen headline/year/formula in English\n"
            f"- weather: 'clear' or 'rain'\n"
            f"- characters: 3 to 4 objects matching the EXACT people in the narration, each with:\n"
            f"  role_label (e.g. 'US EMBASSY', 'COMMUNIST FORCE', 'US OFFICER', 'PRESS'),\n"
            f"  outfit (us_embassy_officer|us_soldier|communist_officer|communist_soldier|press|diplomat|standard),\n"
            f"  faction (us_flag|communist_star|vietnam_communist|south_vietnam|soviet_star|press|india_flag|un_blue|none),\n"
            f"  prop (briefcase|radio|clipboard|flag_pole|torch|scroll|spear|book|pointer|none),\n"
            f"  expression (neutral|serious|happy|surprised|determined),\n"
            f"  action (evacuate_run|march|walk|salute|radio_call|brief_map|point_command|crowd_rally|talk_gesture),\n"
            f"  x (-3.5..3.5), z (-2.0..2.2), endX (-3.5..3.5), endZ (-2.0..2.2)\n"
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
                if parsed.get("lighting_mood") in _LIGHTING_MOODS:
                    bp["lighting_mood"] = parsed["lighting_mood"]
                if parsed.get("camera_shot") in _CAMERA_SHOTS:
                    bp["camera_shot"] = parsed["camera_shot"]
                if parsed.get("weather") in ("clear", "rain"):
                    bp["weather"] = parsed["weather"]
                if isinstance(parsed.get("callout"), str) and parsed["callout"].strip():
                    bp["callout"] = parsed["callout"].strip()[:46]
                if isinstance(parsed.get("characters"), list) and len(parsed["characters"]) >= 2:
                    cleaned_chars: List[Dict[str, Any]] = []
                    for ci, ch in enumerate(parsed["characters"][:4]):
                        if not isinstance(ch, dict):
                            continue
                        sx = float(ch.get("x", -2.2 + ci * 1.5))
                        sz = float(ch.get("z", 0.8))
                        ex = float(ch.get("endX", sx + (0.9 if ci % 2 == 0 else -0.9)))
                        ez = float(ch.get("endZ", sz))
                        cleaned_chars.append({
                            "role_label": str(ch.get("role_label") or "")[:24],
                            "outfit": str(ch.get("outfit") or "standard"),
                            "faction": str(ch.get("faction") or "none"),
                            "prop": str(ch.get("prop") or "none"),
                            "expression": str(ch.get("expression") or "determined"),
                            "action": str(ch.get("action") or "talk_gesture"),
                            "x": max(-4.2, min(4.2, sx)),
                            "z": max(-2.8, min(2.6, sz)),
                            "endX": max(-4.2, min(4.2, ex)),
                            "endZ": max(-2.8, min(2.6, ez)),
                            "rotY": 0.4 if sx < 0 else -0.4,
                        })
                    if cleaned_chars:
                        bp["characters"] = cleaned_chars
    except Exception as exc:
        logger.debug("AI 3D blueprint enrichment fell back to heuristic: %s", exc)

    if generate_custom_js:
        try:
            client = get_genai_client(cfg.gemini_api_key, location="global")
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
                bp["custom_scene_js"] = js_code
        except Exception as exc:
            logger.debug("Optional custom scene JS generation skipped: %s", exc)

    return bp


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
    flow_mcp_url: str = "",
    nano_banana_tier: str = "highest",
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """
    Renders a range of Agent 2 scenes directly in Three.js WebGL 3D ($0 video credits),
    optionally compositing Nano Banana realistic scenic backdrops behind the 3D characters,
    saves MP4 clips into `custom_dir`, and attaches them to `agent2_data` cleanly.
    """
    custom_dir = Path(custom_dir)
    custom_dir.mkdir(parents=True, exist_ok=True)
    cfg = config or OmniStudioConfig()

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
            )
            if use_nanobanana_backdrops:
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
            dur = max(4.0, float(sc.duration_sec or 8.0))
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

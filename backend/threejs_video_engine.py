"""
OMNI STUDIO — Zero-Credit Three.js 3D Video Engine (`backend/threejs_video_engine.py`)
=====================================================================================
Renders genuine WebGL Three.js 3D animated scene clips (1280x720 / 1920x1080 / 1080x1920)
at $0 AI credits using headless Chrome + Three.js + FFmpeg, tailored for:
  1. `roblox_history_3d`: Viral Roblox-style articulated 3D characters + historical sets
     (Ancient Temple, War Room Map, Battlefield Fortress, Town Street, Throne Palace).
  2. `topperslab_edu_3d`: ToppersLab 3D Science, Physics, Optics, Biology & Math Lab
     (Curved Mirrors/Lenses with animated light rays & P/F/C nodes, Quantum Atoms,
     Mechanics Gears, DNA Helix, 3D Math Graphs) + 3D presenter avatar & callout billboards.
  3. `fern_noir_3d`: Moody noir spotlight diorama for crime/mystery documentaries.
  4. `pixel_explainer_3d`: Chunky isometric voxel explainer blocks.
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
        "label": "🧱 Roblox 3D History & Documentary (Temples, Battles & Town)",
        "short_name": "Roblox 3D History",
        "description": "Articulated R6/R15 Roblox characters with props & historical 3D sets.",
        "default_palette": ["#b45309", "#991b1b", "#0f172a", "#fbbf24"],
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
        "description": "High-contrast spotlight city noir & investigative character scenes.",
        "default_palette": ["#1f2937", "#ef4444", "#0f172a", "#e2e8f0"],
    },
    "pixel_explainer_3d": {
        "label": "🧊 Pixel / Voxel 3D Explainer (Isometric Studio)",
        "short_name": "Pixel / Voxel 3D",
        "description": "Clean isometric colorful voxel stacks with floating 3D callout cards.",
        "default_palette": ["#00d4aa", "#38bdf8", "#f59e0b", "#a855f7"],
    },
}

_HISTORY_VARIANTS = ("ancient_temple", "war_room_map", "battlefield_fortress", "town_street", "throne_palace")
_EDU_VARIANTS = ("optics_mirror_lens", "atom_quantum", "dna_biology", "mechanics_forces", "math_graph_3d")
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
    if any(k in blob for k in ("topperslab", "toppers", "education", "science", "physics", "chemistry", "biology", "math", "space")):
        return "topperslab_edu_3d"
    if any(k in blob for k in ("crime", "peaky", "prison", "heist", "mystery")):
        return "fern_noir_3d"
    if any(k in blob for k in ("tech", "gadget", "ai &", "startup", "finance", "business")):
        return "pixel_explainer_3d"
    return "roblox_history_3d"


def _heuristic_scene_blueprint(scene: SceneClipSpec, agent1: Agent1Output, style_id: str) -> Dict[str, Any]:
    """Zero-cost keyword choreographer generating rich varied 3D sets, Roblox cast & camera moves."""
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
            "palette": THREEJS_STYLE_PRESETS["topperslab_edu_3d"]["default_palette"],
            "callout": callout,
            "chapter_label": scene.chapter_label or "TOPPERSLAB 3D",
            "camera_shot": camera_shot if idx % 3 != 0 else "isometric_float",
        }

    if style_id == "fern_noir_3d":
        return {
            "style_id": "fern_noir_3d",
            "set_variant": "noir_city",
            "palette": THREEJS_STYLE_PRESETS["fern_noir_3d"]["default_palette"],
            "callout": callout,
            "chapter_label": scene.chapter_label or "CASE FILE",
            "camera_shot": camera_shot,
        }

    if style_id == "pixel_explainer_3d":
        return {
            "style_id": "pixel_explainer_3d",
            "set_variant": "voxel_blocks",
            "palette": THREEJS_STYLE_PRESETS["pixel_explainer_3d"]["default_palette"],
            "callout": callout,
            "chapter_label": scene.chapter_label or "3D EXPLAINER",
            "camera_shot": "isometric_float" if idx % 2 == 1 else camera_shot,
        }

    # roblox_history_3d (default)
    if any(k in blob for k in ("map", "strategy", "plan", "council", "treaty", "border", "empire", "spy")):
        set_variant = "war_room_map"
    elif any(k in blob for k in ("war", "battle", "army", "soldier", "fort", "siege", "sword", "canon", "fight", "invad")):
        set_variant = "battlefield_fortress"
    elif any(k in blob for k in ("town", "village", "city", "street", "market", "people", "citizen")):
        set_variant = "town_street"
    elif any(k in blob for k in ("temple", "ancient", "god", "shrine", "monk", "ritual", "hanuman", "ram", "shiva", "myth")):
        set_variant = "ancient_temple"
    else:
        set_variant = _HISTORY_VARIANTS[(idx - 1) % len(_HISTORY_VARIANTS)]

    is_devotional = any(k in blob for k in ("temple", "hanuman", "ram", "shiva", "sanatan", "dharma"))
    hero_head = "turban" if is_devotional else ("helmet" if set_variant == "battlefield_fortress" else "crown")
    hero_prop = "torch" if set_variant in ("ancient_temple", "town_street") else ("spear" if set_variant == "battlefield_fortress" else "scroll")
    chars = [
        {
            "role": "leader",
            "torsoColor": "#b45309" if is_devotional else "#1e3a8a",
            "accentColor": "#fbbf24",
            "headgear": hero_head,
            "prop": hero_prop,
            "expression": "determined",
            "action": "hero_stance" if set_variant == "battlefield_fortress" else "talk_gesture",
            "x": -1.3,
            "z": 2.4 if set_variant == "war_room_map" else 0.7,
            "rotY": 0.35,
        },
        {
            "role": "companion",
            "torsoColor": "#991b1b",
            "accentColor": "#e2e8f0",
            "headgear": "helmet" if set_variant == "battlefield_fortress" else "hair",
            "prop": "spear" if set_variant == "battlefield_fortress" else "book",
            "expression": "serious",
            "action": "march" if set_variant in ("town_street", "battlefield_fortress") else "point_explain",
            "x": 1.45,
            "z": -2.4 if set_variant == "war_room_map" else 0.3,
            "rotY": -0.45,
        },
    ]
    return {
        "style_id": "roblox_history_3d",
        "set_variant": set_variant,
        "palette": THREEJS_STYLE_PRESETS["roblox_history_3d"]["default_palette"],
        "callout": callout,
        "chapter_label": scene.chapter_label or "HISTORY 3D",
        "camera_shot": camera_shot,
        "characters": chars,
    }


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
    Plans a rich 3D Three.js scene blueprint using offline heuristics, optionally
    upgraded by Gemini 3.8 Flash choreographer / experimental custom `.js` scene script.
    """
    bp = _heuristic_scene_blueprint(scene, agent1, style_id)
    cfg = config or OmniStudioConfig()

    if not use_ai_director or not getattr(cfg, "has_valid_gemini_key", False):
        return bp

    try:
        client = get_genai_client(cfg.gemini_api_key, location="global")
        allowed_sets = _EDU_VARIANTS if style_id == "topperslab_edu_3d" else _HISTORY_VARIANTS
        prompt = (
            f"You are a 3D Cinematography Director for Three.js.\n"
            f"Style: {style_id}\nTopic: {agent1.topic} ({agent1.niche})\n"
            f"Scene {scene.scene_index}: {scene.chapter_label}\n"
            f"Voiceover: {scene.voiceover_text[:280]}\n"
            f"Visual cue: {scene.visual_prompt_veo_omni[:280]}\n\n"
            f"Return STRICT JSON ONLY (no markdown fences) with keys:\n"
            f"- set_variant: one of {list(allowed_sets)}\n"
            f"- camera_shot: one of {list(_CAMERA_SHOTS)}\n"
            f"- callout: crisp <=36 char on-screen headline/formula in English\n"
            f"- characters: up to 2 objects with torsoColor (hex), accentColor (hex), "
            f"headgear (crown|helmet|cap|glasses|turban|hair), prop (torch|scroll|spear|book|pointer|none), "
            f"expression (neutral|serious|happy|surprised|determined), action (walk|march|talk_gesture|point_explain|hero_stance|shock_react)\n"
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
                if parsed.get("camera_shot") in _CAMERA_SHOTS:
                    bp["camera_shot"] = parsed["camera_shot"]
                if isinstance(parsed.get("callout"), str) and parsed["callout"].strip():
                    bp["callout"] = parsed["callout"].strip()[:46]
                if isinstance(parsed.get("characters"), list) and parsed["characters"]:
                    cleaned_chars: List[Dict[str, Any]] = []
                    for ci, ch in enumerate(parsed["characters"][:3]):
                        if not isinstance(ch, dict):
                            continue
                        cleaned_chars.append({
                            "torsoColor": str(ch.get("torsoColor") or "#1e3a8a"),
                            "accentColor": str(ch.get("accentColor") or "#fbbf24"),
                            "headgear": str(ch.get("headgear") or "hair"),
                            "prop": str(ch.get("prop") or "none"),
                            "expression": str(ch.get("expression") or "determined"),
                            "action": str(ch.get("action") or "talk_gesture"),
                            "x": -1.3 if ci == 0 else 1.4,
                            "z": 0.6 if ci == 0 else -0.3,
                            "rotY": 0.35 if ci == 0 else -0.45,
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
                f"Available helpers: `helpers.createRobloxCharacter(opts)`, `helpers.animateRobloxCharacter(rig, t, action)`, "
                f"`helpers.createCalloutBillboard(text, hex, sub)`, `helpers.tex.stoneTex`, `helpers.tex.blueprintTex`, `helpers.tex.woodTex`.\n"
                f"Style: {style_id} ({bp['set_variant']}). Scene narration: {scene.voiceover_text[:260]}.\n"
                f"Include HemisphereLight + DirectionalLight + ground plane + clear central 3D subject so the scene is never dark.\n"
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
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """
    Renders a range of Agent 2 scenes directly in Three.js WebGL 3D ($0 credits),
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
        "total_credits_used": 0,
    }

    if not targets:
        _report(100, "All selected scenes already have local clips attached.", status="done")
        return summary

    total = len(targets)
    for pos_i, sc in enumerate(targets, start=1):
        s_idx = int(sc.scene_index)
        pct_base = int(((pos_i - 1) / total) * 92) + 4
        _report(pct_base, f"Choreographing & rendering Scene {s_idx}/{end_s} in {style_id}...")
        try:
            spec = plan_threejs_scene_blueprint(
                sc,
                agent1,
                style_id=style_id,
                config=cfg,
                use_ai_director=use_ai_director,
                generate_custom_js=generate_custom_js,
            )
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
        f"Rendered {len(summary['scenes_rendered'])}/{total} Three.js 3D scene clip(s) at $0 credits!",
        status="done",
    )
    return summary

"""
OMNI STUDIO — Indian Graphic-Novel Comic Speech Bubble Renderer (`render_engine/comic_dialogue_bubble.py`)
===========================================================================================================
Renders authentic warm-parchment comic speech bubbles with bold ink outlines, speaker badge pills,
and curved SVG pointer tails aimed accurately at the speaking character's face/mouth using:
1. Fast Gemini Vision (`gemini-3.8-flash`) to locate the speaking character's exact `(x, y)` mouth/head
   position and non-overlapping bubble corner (`top_left` / `top_right` / `top_center`).
2. Batched headless Google Chrome (`threejs_studio/render_comic_bubble.mjs`) for 100% native
   macOS CoreText/HarfBuzz Devanagari shaping (since Pillow `raqm` is unavailable in this venv).
3. Concat-safe FFmpeg alpha overlay (`24000 tbn`, `-bf 0`, closed GOP, `bt709`, `yuv420p`).
"""

from __future__ import annotations

import json
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import imageio_ffmpeg
from google.genai import types as genai_types

from backend.config import OmniStudioConfig, get_genai_client
from backend.threejs_video_engine import _find_chrome_executable, _find_node_executable

logger = logging.getLogger("omni_studio.comic_bubble")

_REPO_ROOT = Path(__file__).resolve().parent.parent
_RENDER_SCRIPT = _REPO_ROOT / "threejs_studio" / "render_comic_bubble.mjs"

# Signature DharmaGatha speaker badges (Hindi label + rich accent hex)
CHARACTER_BUBBLE_STYLES: Dict[str, Dict[str, str]] = {
    "shri krishna": {"label": "श्रीकृष्ण", "accent": "#1D4ED8"},
    "krishna": {"label": "श्रीकृष्ण", "accent": "#1D4ED8"},
    "bal krishna": {"label": "बाल कृष्ण", "accent": "#0284C7"},
    "balarama": {"label": "बलराम", "accent": "#0369A1"},
    "balram": {"label": "बलराम", "accent": "#0369A1"},
    "bheem": {"label": "भीम", "accent": "#D97706"},
    "bhima": {"label": "भीम", "accent": "#D97706"},
    "duryodhana": {"label": "दुर्योधन", "accent": "#B91C1C"},
    "duryodhan": {"label": "दुर्योधन", "accent": "#B91C1C"},
    "arjuna": {"label": "अर्जुन", "accent": "#047857"},
    "arjun": {"label": "अर्जुन", "accent": "#047857"},
    "yudhishthira": {"label": "युधिष्ठिर", "accent": "#7C3AED"},
    "karna": {"label": "कर्ण", "accent": "#C2410C"},
    "hanuman": {"label": "हनुमान", "accent": "#EA580C"},
    "shiva": {"label": "महादेव", "accent": "#4338CA"},
    "mahadev": {"label": "महादेव", "accent": "#4338CA"},
    "ravana": {"label": "रावण", "accent": "#991B1B"},
    "draupadi": {"label": "द्रौपदी", "accent": "#BE185D"},
    "rama": {"label": "श्रीराम", "accent": "#B45309"},
    "bhishma": {"label": "भीष्म", "accent": "#475569"},
}


_GENERIC_ACCENT_PALETTE: Tuple[str, ...] = (
    "#1D4ED8", "#B91C1C", "#D97706", "#047857", "#7C3AED", "#0369A1", "#C2410C", "#BE185D",
)


def get_character_bubble_style(speaker_name: str, language_tone: str = "") -> Dict[str, str]:
    """
    Returns `{label, accent}` for ANY comic-style channel (DharmaGatha OR any future English/regional comic channel).
    Uses Devanagari character names when the episode language is Hindi/Devanagari; otherwise uses clean uppercase
    speaker labels with a rich deterministic comic accent color.
    """
    import hashlib

    clean = str(speaker_name or "").strip().strip('"\'“”[]`')
    low = clean.lower()
    lang_low = (language_tone or "").lower()
    has_deva_name = any("\u0900" <= ch <= "\u097F" for ch in clean)
    use_deva = has_deva_name or ("hindi" in lang_low and "hinglish" not in lang_low) or "devanagari" in lang_low

    accent = ""
    deva_label = ""
    if low in CHARACTER_BUBBLE_STYLES:
        deva_label = CHARACTER_BUBBLE_STYLES[low]["label"]
        accent = CHARACTER_BUBBLE_STYLES[low]["accent"]
    else:
        for k, v in CHARACTER_BUBBLE_STYLES.items():
            if k in low:
                deva_label = v["label"]
                accent = v["accent"]
                break
    if not accent:
        h_idx = int(hashlib.sha1(low.encode("utf-8", errors="ignore")).hexdigest()[:6], 16) % len(_GENERIC_ACCENT_PALETTE)
        accent = _GENERIC_ACCENT_PALETTE[h_idx]
    label = deva_label if (use_deva and deva_label) else (clean if has_deva_name else clean.upper())
    return {"label": label, "accent": accent}


def extract_frame_for_vision(mp4_path: Path, out_png: Path, *, at_sec: float = 0.5) -> Optional[Path]:
    """Extracts one crisp RGB frame from a video clip so Gemini Vision can locate the speaking character."""
    if not Path(mp4_path).exists():
        return None
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            [
                ffmpeg_exe, "-y",
                "-ss", f"{max(0.0, float(at_sec)):.2f}",
                "-i", str(mp4_path),
                "-frames:v", "1",
                str(out_png),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        return out_png if (out_png.exists() and out_png.stat().st_size > 1024) else None
    except Exception:
        return None


def locate_speaking_character_xy(
    image_path: Path,
    speaker_name: str,
    *,
    visual_hint: str = "",
    config: Optional[OmniStudioConfig] = None,
) -> Dict[str, Any]:
    """
    Uses Gemini 4 Neon (XHigh) Vision (`gemini-4-neon`, `thinking_level='xhigh'`) to locate the
    speaking character's face/mouth normalized `(target_x, target_y)` in `[0..1]` and choose a
    non-overlapping bubble placement. Zero fallback to lower models.
    """
    from backend.config import FRONTIER_LLM_MODEL, FRONTIER_THINKING_LEVEL, ModelUnavailableError

    cfg = config or OmniStudioConfig()
    fallback = {"target_x": 0.50, "target_y": 0.28, "placement": "top_left", "source": "fallback"}
    if not cfg.has_valid_gemini_key or not Path(image_path).exists():
        return fallback

    mime = "image/jpeg" if Path(image_path).suffix.lower() in (".jpg", ".jpeg") else "image/png"
    img_bytes = Path(image_path).read_bytes()
    prompt = (
        f"You are inspecting a 16:9 Indian mythic comic illustration.\n"
        f"Locate the EXACT character named '{speaker_name}'"
        + (f" ({visual_hint})" if visual_hint else "")
        + ".\n"
        f"Return STRICT JSON ONLY with keys:\n"
        f'- "target_x": float 0.0..1.0 (horizontal center of {speaker_name}\'s mouth/jaw)\n'
        f'- "target_y": float 0.0..1.0 (vertical center of {speaker_name}\'s mouth/jaw)\n'
        f'- "placement": one of "top_left", "top_right", or "top_center" — pick the corner with the MOST open background space that does NOT cover {speaker_name}\'s face!\n'
        f"Double-check you picked {speaker_name} and NOT a different character standing next to them."
    )
    try:
        client = get_genai_client(cfg.gemini_api_key)
        resp = client.models.generate_content(
            model=FRONTIER_LLM_MODEL,
            contents=[
                genai_types.Part.from_bytes(data=img_bytes, mime_type=mime),
                prompt,
            ],
            config=genai_types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
                thinking_config=genai_types.ThinkingConfig(thinking_level=FRONTIER_THINKING_LEVEL),
            ),
        )
        raw = (getattr(resp, "text", None) or "").strip()
        if not raw:
            return fallback
        data = json.loads(raw)
        tx = max(0.05, min(0.95, float(data.get("target_x", 0.5))))
        ty = max(0.08, min(0.88, float(data.get("target_y", 0.3))))
        placement = str(data.get("placement") or "").strip()
        if placement not in ("top_left", "top_right", "top_center"):
            placement = "top_left" if tx > 0.52 else "top_right"
        # Hard face-clearance guard: if a bubble corner would overlap the speaker's head/crown zone,
        # automatically shift to the opposite/center open sky lane!
        if placement == "top_right" and tx > 0.62 and ty < 0.38:
            placement = "top_center"
        elif placement == "top_left" and tx < 0.38 and ty < 0.38:
            placement = "top_center"
        return {"target_x": round(tx, 3), "target_y": round(ty, 3), "placement": placement, "source": "gemini_4_neon_xhigh_vision"}
    except Exception as exc:
        err_low = str(exc).lower()
        if any(tok in err_low for tok in ("429", "403", "402", "404", "limit: 0", "quota", "permission_denied", "unavailable")):
            raise ModelUnavailableError(
                f"Required frontier vision model '{FRONTIER_LLM_MODEL}' (thinking_level='{FRONTIER_THINKING_LEVEL}') "
                f"is unavailable for comic speaker targeting (fallback disabled): {str(exc)[:300]}"
            ) from exc
        logger.warning("Vision character locator failed for %s (%s); using fallback.", speaker_name, exc)
        return fallback


def render_comic_dialogue_overlays(specs: List[Dict[str, Any]]) -> List[Path]:
    """Renders 1 or more transparent 1920x1080 comic speech bubble PNGs in one batched Chrome launch."""
    if not specs:
        return []
    node_exe = _find_node_executable()
    chrome_exe = _find_chrome_executable()
    if not node_exe or not chrome_exe or not _RENDER_SCRIPT.exists():
        raise RuntimeError(
            f"Comic bubble renderer requires Node ({node_exe}), Chrome ({chrome_exe}), and {_RENDER_SCRIPT}"
        )

    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(specs, tf, ensure_ascii=False)
        spec_path = Path(tf.name)

    try:
        env_patch = {"PLAYWRIGHT_CHROME_PATH": chrome_exe}
        import os

        run_env = {**os.environ, **env_patch}
        res = subprocess.run(
            [node_exe, str(_RENDER_SCRIPT), str(spec_path)],
            cwd=str(_REPO_ROOT),
            env=run_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=90,
        )
        if res.returncode != 0:
            raise RuntimeError(f"render_comic_bubble.mjs failed: {(res.stderr or res.stdout)[-500:]}")
        return [Path(s["out_png"]) for s in specs]
    finally:
        spec_path.unlink(missing_ok=True)


def composite_comic_bubbles_on_clip(
    base_mp4: Path,
    overlays: List[tuple],
    out_mp4: Path,
    *,
    fps: int = 24,
) -> Path:
    """
    Composites 1 or more timed transparent comic speech bubble PNGs `[(bubble_png, start_sec, end_sec), ...]`
    onto `base_mp4` in ONE clean concat-safe FFmpeg pass (`24000 tbn`, `-bf 0`, closed GOP, `bt709`).
    """
    valid = [(Path(p), float(s), float(e)) for p, s, e in (overlays or []) if Path(p).exists() and float(e) > float(s) + 0.1]
    if not valid:
        return base_mp4
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd: List[str] = [ffmpeg_exe, "-y", "-i", str(base_mp4)]
    fc_parts: List[str] = []
    cur_lbl = "0:v"
    for idx, (bub_p, st, en) in enumerate(valid, start=1):
        cmd.extend(["-i", str(bub_p)])
        fade_in_d = 0.16
        fade_out_d = 0.14
        fade_out_st = max(st + fade_in_d + 0.04, en - fade_out_d)
        next_lbl = f"bv{idx}"
        fc_parts.append(
            f"[{idx}:v]loop=loop=-1:size=1:start=0,fps={fps},format=rgba,"
            f"fade=t=in:st={st:.3f}:d={fade_in_d:.3f}:alpha=1,"
            f"fade=t=out:st={fade_out_st:.3f}:d={fade_out_d:.3f}:alpha=1[bub{idx}];"
            f"[{cur_lbl}][bub{idx}]overlay=0:0:shortest=1:enable='between(t,{st:.3f},{en:.3f})'[{next_lbl}]"
        )
        cur_lbl = next_lbl
    fc_parts.append(f"[{cur_lbl}]setsar=1,setpts=PTS-STARTPTS,fps={fps},format=yuv420p[vout]")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd.extend([
        "-filter_complex", ";".join(fc_parts),
        "-map", "[vout]",
        "-r", str(fps),
        "-video_track_timescale", "24000",
        "-bf", "0", "-g", str(fps),
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-an",
        "-c:v", "libx264", "-preset", "superfast", "-crf", "20",
        str(out_mp4),
    ])
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return out_mp4


def composite_comic_bubble_on_clip(
    base_mp4: Path,
    bubble_png: Path,
    out_mp4: Path,
    *,
    start_sec: float = 0.14,
    end_sec: float = 4.0,
    fps: int = 24,
) -> Path:
    """Single-bubble convenience wrapper around `composite_comic_bubbles_on_clip`."""
    return composite_comic_bubbles_on_clip(
        base_mp4,
        [(bubble_png, start_sec, end_sec)],
        out_mp4,
        fps=fps,
    )

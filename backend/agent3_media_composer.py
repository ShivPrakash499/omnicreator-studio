"""
Agent 3: Media Generator & Composer Agent (`backend/agent3_media_composer.py`)
==============================================================================
Orchestrates asynchronous multi-asset media synthesis & broadcast assembly:
1. Voiceover Synthesis (Cloud TTS Chirp 3 HD -> `gemini-3.8-flash-tts` -> local Edge-TTS)
   with exact WAV duration validation anchoring B-roll pacing per scene.
2. Visual Asset Engine per scene:
   - Custom user-uploaded footage/image override (`custom_asset_path`)
   - Procedural Motion Graphics (`render_engine/motion_graphics.py`: Manim / Matplotlib / Vector HUD)
   - Generative AI Video / Keyframe B-Roll (`gemini-omni-1.2-flash` / `gemini-nano-banana-2.1` /
     optional Vertex Veo 3.1 + high-contrast cinematic kinetic B-roll fallback)
3. Word-level active-highlight `.ass` subtitles (`render_engine/subtitle_engine.py`) burned cleanly
   into BOTH 16:9 (1080p) and 9:16 (Shorts/vertical) outputs.
4. High-spirited niche-matched background music (`lyria-3.5` / procedural synth) ducked strictly
   at **-24dB** during narration + crisp cut SFX (`render_engine/audio_mixer.py`).
5. High-CTR Thumbnail Generator (`render_engine/thumbnail_studio.py`) preserving `@jwalashiva`'s
   likeness (`assets/likeness/image_12..14.png`, Nehru jacket/vest, pointing gesture, glowing
   topic graphics, neon typography & badge matching `image_11.png`).

Persists granular real-time progress logs ("Processing (45%)", "Completed ✅") directly into SQLite!
"""

from __future__ import annotations

import base64
import gc
import json
import logging
import math
import os
import re
import subprocess
import threading
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

from backend.config import (
    DEFAULT_BGM_PRESET,
    DEFAULT_CINEMA_PRESET,
    FAST_AGENT_MODEL,
    FRONTIER_LLM_MODEL,
    IMAGE_CONTINUITY_MODEL,
    IMAGE_PRO_MODEL,
    STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE,
    VEO_STRICT_NEGATIVE_PROMPT,
    VERTEX_VEO_MODEL,
    VIDEO_OMNI_MODEL,
    ModelUnavailableError,
    OmniStudioConfig,
    VoiceModelUnavailableError,
    build_cinematic_video_prompt,
    call_interaction_with_fallback,
    canonical_character_slug,
    detect_scene_characters,
    format_timestamp,
    get_comic_style_profile,
    get_genai_client,
    get_nano_banana_model_chain,
    get_niche_profile,
    get_vertex_adc_credentials,
    is_3d_cartoon_preset,
    is_anime_2d_preset,
    is_character_cast_channel,
    is_comic_visual_preset,
    is_narrator_speaker,
    is_stylized_animation_preset,
    is_tutorial_video,
    naturalize_character_dialogue,
    normalize_canonical_channel_id,
    parse_characters_from_bible,
    resolve_current_model,
    sanitize_slug,
)
from google.genai import types as genai_types
from backend.schemas import Agent1Output, Agent2Output, Agent3Output, RenderedSceneArtifact, SceneClipSpec
from render_engine.audio_mixer import (
    build_episode_voice_cast,
    concat_wav_segments,
    generate_niche_bgm_stem,
    mix_scene_master_audio,
    synthesize_multi_speaker_scene_voiceover,
    synthesize_scene_voiceover,
    synthesize_scenes_batch_voiceover,
)
from render_engine.foley_sfx import (
    extract_native_lipsync_dialogue_wav,
    extract_native_video_foley,
    synthesize_scene_foley_fallback,
    synthesize_synced_events_foley,
)
from render_engine.motion_graphics import render_motion_graphic_clip
from render_engine.subtitle_engine import (
    TimedWord,
    extract_multi_speaker_word_timestamps,
    extract_scene_word_timestamps,
    write_active_highlight_ass_file,
)
from render_engine.thumbnail_studio import generate_high_ctr_thumbnail
from storage.db import OmniDatabase, get_db

logger = logging.getLogger("omni_studio.agent3")

# Bound concurrent libx264 encodes cleanly by host CPU/OS:
# - Local multi-core desktop (macOS / Windows / >=4-core Linux dev): allow 3 parallel FFmpeg encodes (~3x speedup!)
# - Tiny 1-2 vCPU cloud containers (Streamlit Community Cloud): serialize to 1 to avoid Linux OOM SIGKILL.
_HOST_CPUS = os.cpu_count() or 2
_DEFAULT_FFMPEG_CONCURRENCY = (
    4
    if (_HOST_CPUS >= 8 and (os.name != "posix" or hasattr(os, "uname") and os.uname().sysname == "Darwin"))
    else (3 if (_HOST_CPUS >= 4 and (os.name != "posix" or hasattr(os, "uname") and os.uname().sysname == "Darwin")) else (2 if _HOST_CPUS >= 6 else 1))
)
_FFMPEG_ENCODE_LOCK = threading.Semaphore(_DEFAULT_FFMPEG_CONCURRENCY)
_IMG_MODEL_429_LOCK = threading.Lock()
_IMG_MODEL_429_UNTIL: Dict[str, float] = {}
_LOW_RAM_X264_ARGS: List[str] = [
    "-threads", "2",
    "-x264-params", "rc-lookahead=10:sync-lookahead=0:threads=2",
]


def _hex_to_rgb(hex_color: str, fallback: Tuple[int, int, int] = (0, 229, 255)) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) == 6:
        try:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        except Exception:
            pass
    return fallback


def _load_scene_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for p in [
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _render_kinetic_cinematic_plate(
    output_png: Path,
    *,
    scene: SceneClipSpec,
    topic: str,
    niche: str,
    size: Tuple[int, int] = (1920, 1080),
) -> Path:
    """
    Renders a clean, non-cluttered cinematic dark-studio plate with niche-matched volumetric light
    and sleek minimal top-corner chapter callout (zero hallucination, crisp legibility).
    """
    w, h = size
    prof = get_niche_profile(niche)
    acc = _hex_to_rgb(prof["accent_hex"])
    sec = _hex_to_rgb(prof["secondary_hex"])

    img = Image.new("RGBA", (w, h), (7, 11, 20, 255))
    draw = ImageDraw.Draw(img, "RGBA")

    phase = scene.scene_index * 0.72
    cx = int(w * (0.50 + 0.14 * math.sin(phase)))
    cy = int(h * (0.48 + 0.08 * math.cos(phase)))
    max_r = max(w, h)
    for r in range(max_r, 80, -55):
        t = 1.0 - (r / float(max_r))
        col = (
            int(7 + acc[0] * 0.24 * t),
            int(11 + acc[1] * 0.24 * t),
            int(20 + acc[2] * 0.30 * t),
            255,
        )
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)

    # Geometric dynamic light ribbons / focal rings (clean modern broadcast look)
    for ring_idx in range(3):
        rr = int(min(w, h) * (0.14 + ring_idx * 0.11))
        col_r = acc if ring_idx % 2 == 0 else sec
        draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(*col_r, 120 - ring_idx * 25), width=4)

    for k in range(10):
        ang = phase + (k * math.pi / 5.0)
        x1, y1 = int(cx + math.cos(ang) * 90), int(cy + math.sin(ang) * 90)
        x2, y2 = int(cx + math.cos(ang) * 340), int(cy + math.sin(ang) * 340)
        draw.line([(x1, y1), (x2, y2)], fill=(*acc, 65), width=2)
        draw.ellipse([x2 - 8, y2 - 8, x2 + 8, y2 + 8], fill=(*sec, 195))

    # Centered safe-zone top callout pill (never clipped by Ken-Burns pan or 9:16 vertical center-crop)
    f_badge = _load_scene_font(20, bold=True)
    f_callout = _load_scene_font(30, bold=True)
    pill_w = min(w - 220, 620)
    px1 = (w - pill_w) // 2
    py1 = 96
    draw.rounded_rectangle(
        [px1, py1, px1 + pill_w, py1 + 98],
        radius=16,
        fill=(10, 16, 30, 215),
        outline=(*acc, 210),
        width=2,
    )
    draw.text((px1 + 24, py1 + 12), f"{niche.split('&')[0].strip().upper()}  •  SCENE {scene.scene_index:02d}", fill=(*acc, 255), font=f_badge)
    draw.text((px1 + 24, py1 + 46), (scene.on_screen_callout or topic)[:34], fill=(248, 250, 252, 255), font=f_callout)

    output_png.parent.mkdir(parents=True, exist_ok=True)
    from PIL import PngImagePlugin

    png_meta = PngImagePlugin.PngInfo()
    png_meta.add_text("omni_source", "python_studio_plate")
    img.convert("RGB").save(output_png, format="PNG", pnginfo=png_meta, optimize=True)
    return output_png


_VERTEX_IMG_PACE_LOCK = threading.Lock()
_LAST_VERTEX_IMG_CALL_TS: float = 0.0


def _pace_vertex_image_call(min_interval_sec: float = 2.2) -> None:
    """Spaces Vertex AI image requests cleanly to prevent burst 429 RESOURCE_EXHAUSTED spikes."""
    global _LAST_VERTEX_IMG_CALL_TS
    import time as _time

    with _VERTEX_IMG_PACE_LOCK:
        now = _time.monotonic()
        wait = (_LAST_VERTEX_IMG_CALL_TS + min_interval_sec) - now
        if wait > 0:
            _time.sleep(wait)
        _LAST_VERTEX_IMG_CALL_TS = _time.monotonic()


def is_python_fallback_plate(image_path: Path) -> bool:
    """
    Returns True if `image_path` is a procedural `_render_kinetic_cinematic_plate` placeholder
    (either tagged with `omni_source=python_studio_plate` OR matching its legacy flat dark
    radial-circle signature: low image entropy + uniform dark corners).
    """
    try:
        p = Path(image_path)
        if not p.exists() or p.stat().st_size < 1024:
            return True
        with Image.open(p) as im:
            if str((im.info or {}).get("omni_source", "")).strip().lower() == "python_studio_plate":
                return True
            rgb = im.convert("RGB")
            ent = float(rgb.entropy())
            if ent >= 6.4:
                return False
            # Legacy untagged plate check: uniform dark background corners + low entropy (<6.2)
            import numpy as _np

            arr = _np.asarray(rgb.resize((160, 90)), dtype=_np.float32)
            corners = _np.concatenate(
                [
                    arr[:12, :12].reshape(-1, 3),
                    arr[:12, -12:].reshape(-1, 3),
                    arr[-12:, :12].reshape(-1, 3),
                    arr[-12:, -12:].reshape(-1, 3),
                ]
            )
            c_mean = corners.mean(axis=0)
            c_std = float(corners.std())
            return bool(ent < 6.2 and c_std < 9.5 and c_mean[0] < 60 and c_mean[1] < 60 and c_mean[2] < 65)
    except Exception:
        return False


def _probe_video_duration_sec(video_path: Path) -> float:
    """Measures exact source duration (in seconds) of an MP4 clip via FFmpeg header inspection."""
    import re as _re
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    res = subprocess.run(
        [ffmpeg_exe, "-i", str(video_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    m = _re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    return 0.0


def _normalize_video_clip_exact(
    raw_src: Path,
    output_mp4: Path,
    *,
    w: int,
    h: int,
    fps: int,
    exact_frames: int,
    trim_source_sec: Optional[float] = None,
    start_offset_sec: Optional[float] = None,
) -> Path:
    """
    Normalizes ANY source video clip (Omni 1.2 Flash, Veo 3.1, Custom Upload, Sewn Flow Master, Motion Graphic)
    to EXACTLY `exact_frames` closed-GOP zero-B-frame CFR frames at `fps` with uniform bt709
    pixel format & 24000 timescale — ZERO hard loop jumps, ZERO frame drift, ZERO overlap!
    """
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    target_dur = exact_frames / float(fps)
    full_src_dur = _probe_video_duration_sec(raw_src)
    seek_val = max(0.0, float(start_offset_sec or 0.0))
    avail_after_seek = max(0.5, full_src_dur - seek_val) if full_src_dur > 0.0 else 0.0
    in_seek_args: List[str] = ["-ss", f"{seek_val:.4f}"] if seek_val > 0.01 else []
    in_trim_args: List[str] = []
    if trim_source_sec and trim_source_sec > 0.5 and (avail_after_seek <= 0.0 or trim_source_sec < avail_after_seek - 0.05):
        in_trim_args = ["-t", f"{trim_source_sec:.4f}"]
        src_dur = min(avail_after_seek, trim_source_sec) if avail_after_seek > 0.0 else trim_source_sec
    else:
        src_dur = avail_after_seek if avail_after_seek > 0.0 else full_src_dur
    scale_crop = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"

    if src_dur > 0.4 and src_dur < target_dur - 0.08:
        stretch = target_dur / src_dur
        if stretch <= 2.15:
            # Smooth theatrical slow-motion stretch + tpad safety clone (zero ping-pong reversal & exact frame count!)
            vf = f"{scale_crop},setpts={stretch:.5f}*(PTS-STARTPTS),fps={fps},tpad=stop_mode=clone:stop_duration=1.5,format=yuv420p"
            cmd = [ffmpeg_exe, "-y", *in_seek_args, *in_trim_args, "-i", str(raw_src), "-vf", vf]
        else:
            # Extreme fallback (>2.15x): forward + reverse ping-pong with gentle slow-mo
            half_stretch = max(1.0, min(2.0, target_dur / (2.0 * src_dur)))
            fc = (
                f"[0:v]{scale_crop},setpts=PTS-STARTPTS,split[a][b];"
                f"[b]reverse,setpts=PTS-STARTPTS[r];"
                f"[a][r]concat=n=2:v=1:a=0,setpts={half_stretch:.5f}*(PTS-STARTPTS),fps={fps},"
                f"tpad=stop_mode=clone:stop_duration=1.5,format=yuv420p[vout]"
            )
            cmd = [ffmpeg_exe, "-y", *in_seek_args, *in_trim_args, "-i", str(raw_src), "-filter_complex", fc, "-map", "[vout]"]
    else:
        vf = f"{scale_crop},setpts=PTS-STARTPTS,fps={fps},tpad=stop_mode=clone:stop_duration=1.5,format=yuv420p"
        cmd = [ffmpeg_exe, "-y", *in_seek_args, *in_trim_args, "-i", str(raw_src), "-vf", vf]

    # Always pad last frame via tpad safety if source was a hair short, then cut to EXACT `exact_frames`
    # Using uniform closed-GOP `-bf 0 -g fps -video_track_timescale 24000` guarantees zero concat bleed!
    cmd.extend([
        "-r", str(fps),
        "-frames:v", str(exact_frames),
        "-video_track_timescale", "24000",
        "-bf", "0",
        "-g", str(fps),
        "-colorspace", "bt709",
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
        "-an",
        "-c:v", "libx264", "-preset", "superfast", "-crf", "20",
        *_LOW_RAM_X264_ARGS,
        str(output_mp4),
    ])
    with _FFMPEG_ENCODE_LOCK:
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return output_mp4


_CHARACTER_STOPWORDS = {
    "the", "and", "for", "with", "from", "into", "about", "behind", "story", "rahasya", "mystery",
    "secret", "secrets", "truth", "hidden", "explained", "complete", "history", "katha", "video",
    "mahabharata", "ramayana", "temple", "shrine", "baba", "shree", "shri", "lord", "king", "prince",
    "queen", "warrior", "hero", "protagonist", "character", "young", "ancient", "indian", "male",
    "female", "man", "woman", "boy", "girl", "early", "late", "mid", "20s", "30s", "40s", "skin",
    "tone", "warm", "wheatish", "dark", "black", "gold", "golden", "saffron", "deep", "eyes", "hair",
    "face", "sharp", "jawline", "wearing", "drape", "armor", "tilak", "forehead", "arrows", "glowing",
    "main", "recurring", "sacred", "divine", "epic", "battlefield", "kurukshetra", "rajasthan",
    "india", "how", "why", "what", "when", "where", "which", "that", "this", "their", "your",
}

_PERSON_PRESENCE_CUES = (
    "warrior", "man", "young", "face", "eyes", "portrait", "kneeling", "standing", "riding",
    "holding", "drawing", "aiming", "bow", "smiling", "looking", "gazing", "figure", "hero",
    "protagonist", "character", "prince", "sage", "king", "queen", "woman", "boy", "girl",
    "person", "hands", "silhouette", "close-up of his", "close-up of her",
    "close up of his", "close up of her", "medium shot of", "low-angle shot of", "over-the-shoulder",
)

_NON_CHARACTER_SCENERY_CUES = (
    "temple exterior", "aerial establishing", "empty battlefield", "empty landscape",
    "architecture", "shrine exterior", "marble temple", "crowd of", "devotees", "village",
    "statue", "idol", "resting on", "close-up of arrows", "three arrows floating",
)


def _extract_character_keywords(character_bible: str, topic: str = "") -> List[str]:
    """
    Extracts primary character proper-name keywords (e.g. `barbarik`, `barbar`, `shyam`, `krishna`)
    so scenes featuring the protagonist receive visual reference anchoring while empty landscapes do not.
    """
    keywords: List[str] = []
    seen: set = set()

    def _add(tok: str) -> None:
        t = re.sub(r"[^a-zA-Z]", "", tok).lower()
        if len(t) >= 4 and t not in _CHARACTER_STOPWORDS and t not in seen:
            seen.add(t)
            keywords.append(t)

    # Priority 1: Leading proper nouns from character_bible (first 140 chars / before colon/dash)
    bible_head = (character_bible or "").strip()[:140]
    if bible_head:
        lead_segment = re.split(r"[:\-\(\n,.]", bible_head)[0]
        for w in re.findall(r"[A-Za-z][a-zA-Z]{3,}", lead_segment):
            _add(w)
        # Also include capitalized proper names from first sentence of character_bible
        first_sent = bible_head.split(".")[0]
        for w in re.findall(r"\b[A-Z][a-z]{3,}\b", first_sent):
            _add(w)

    # Priority 2: Proper-name tokens from topic if bible yielded few keywords
    if len(keywords) < 2 and topic:
        for w in re.findall(r"[A-Za-z][a-zA-Z]{3,}", topic):
            _add(w)

    # Add common stem variant (e.g., "barbarik" -> also match "barbar")
    extra: List[str] = []
    for kw in keywords:
        if kw.endswith("ik") and len(kw) >= 7:
            stem = kw[:-2]
            if stem not in seen:
                seen.add(stem)
                extra.append(stem)
    keywords.extend(extra)
    return keywords[:8]


def _scene_mentions_character(
    scene: SceneClipSpec,
    character_keywords: List[str],
    *,
    has_explicit_flags: bool = False,
) -> bool:
    """
    Determines whether a given scene actually depicts the locked main character on screen.
    Prevents pasting a character portrait onto empty temple exteriors, aerial maps, or standalone objects.
    """
    if scene.features_main_character:
        return True

    vis_low = (scene.visual_prompt_veo_omni or "").lower()
    if not vis_low:
        return False

    has_person_cue = any(cue in vis_low for cue in _PERSON_PRESENCE_CUES)
    is_scenery_only = any(cue in vis_low for cue in _NON_CHARACTER_SCENERY_CUES) and not has_person_cue

    if is_scenery_only:
        return False

    # Check explicit character name tokens inside the visual prompt
    if any(re.search(rf"\b{re.escape(kw)}", vis_low) for kw in character_keywords):
        return True

    # For legacy projects (no explicit Agent 2 flags yet), lock shots explicitly depicting the hero/protagonist
    if not has_explicit_flags and character_keywords:
        if any(tok in vis_low for tok in ("protagonist", "main character", "young warrior", "divine warrior", "the warrior")):
            return True

    return False


def _generate_character_anchor_portrait(
    output_png: Path,
    *,
    agent1: Agent1Output,
    agent2: Agent2Output,
    reuse_existing: bool = False,
    nano_banana_tier: str = "highest",
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
    config: OmniStudioConfig,
) -> Tuple[Optional[Path], str]:
    """
    Generates ONE high-detail neutral-backdrop studio reference portrait (`renders/character_anchor.png`, ~$0.04)
    for the video's recurring main character so EVERY scene (both AI cinema keyframes AND Gemini Omni 1.2 Flash
    full-motion video clips) locks the exact same face, age, tilak/markings, hair, and outfit!
    Returns `(anchor_png_path_or_None, effective_character_bible)`.
    """
    import time as _time

    bible = (agent1.character_bible or "").strip()
    anchor_prompt = (agent1.character_anchor_prompt or "").strip()

    # Auto-detect recurring protagonist on legacy projects (created before Character Lock existed!)
    if not bible and not anchor_prompt and config.has_valid_gemini_key:
        sample_scenes = [
            f"Scene {s.scene_index}: {s.visual_prompt_veo_omni[:180]}"
            for s in agent2.scenes[:8]
        ]
        try:
            from pydantic import BaseModel as _PydBase

            class _CharDetect(_PydBase):
                has_recurring_character: bool
                character_bible: str = ""
                character_anchor_prompt: str = ""

            client = get_genai_client(config.gemini_api_key, location="global")
            detect_prompt = (
                f"Analyze this video topic and sample scenes to check if there is ONE primary recurring human/mythological/historical "
                f"protagonist who appears across multiple scenes (e.g., Barbarik / Khatu Shyam, Arjuna, Krishna, Chanakya, Tesla, Einstein).\n"
                f"Topic: {agent1.topic} | Niche: {agent1.niche}\n"
                f"Sample scenes:\n" + "\n".join(sample_scenes) + "\n\n"
                f"- If YES: set `has_recurring_character=true`, write a hyper-specific 25-45 word immutable `character_bible` "
                f"(name, exact age, facial structure, skin tone, hair, facial hair, forehead tilak/markings, exact costume & signature props), "
                f"and a clean neutral-backdrop studio portrait prompt `character_anchor_prompt`.\n"
                f"- If NO (abstract tech, vehicles, science diagrams, products, nature, or varied crowd scenes with no recurring lead): "
                f"set `has_recurring_character=false` and empty strings."
            )
            inter = call_interaction_with_fallback(
                client,
                models=[FRONTIER_LLM_MODEL],
                max_retries=1,
                input=detect_prompt,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": _CharDetect.model_json_schema(),
                },
            )
            raw = (getattr(inter, "output_text", None) or "").strip()
            if raw:
                det = _CharDetect.model_validate_json(raw)
                if det.has_recurring_character and (det.character_bible.strip() or det.character_anchor_prompt.strip()):
                    bible = det.character_bible.strip()
                    anchor_prompt = det.character_anchor_prompt.strip() or bible
        except ModelUnavailableError:
            raise
        except Exception as exc:
            logger.info("Auto character detection skipped: %s", exc)

    effective_bible = bible or anchor_prompt
    if not effective_bible:
        return None, ""

    # Reuse existing anchor portrait on disk when resuming or if already generated for this project
    if reuse_existing and output_png.exists() and output_png.stat().st_size > 16384:
        return output_png, effective_bible

    if not config.has_valid_gemini_key:
        return None, effective_bible


    portrait_desc = anchor_prompt or effective_bible
    if is_stylized_animation_preset(cinema_preset):
        c_prof = get_comic_style_profile(cinema_preset, agent1.niche)
        studio_prompt = (
            f"{c_prof['style_name']} character design reference sheet portrait, "
            f"waist-up three-quarter angle looking clearly forward, {c_prof['art_direction']}, "
            f"expressive unmistakable facial features, signature hair, markings, and costume against a {c_prof['portrait_bg']} "
            f"(NO scenery, NO crowd, NO speech bubbles, NO text, NO watermarks, single character only): {portrait_desc}. "
            f"{STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE}"
        )
    else:
        studio_prompt = (
            f"Photorealistic 8K cinematic character reference portrait, head-and-shoulders three-quarter angle looking "
            f"clearly toward camera, sharp unobstructed facial features, natural warm human skin texture, crisp expressive "
            f"eyes, soft even studio key lighting against a clean plain warm dark-gray neutral studio backdrop (NO scenery, "
            f"NO crowd, NO text, NO watermarks, single person only): {portrait_desc}. "
            f"{STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE}"
        )

    output_png.parent.mkdir(parents=True, exist_ok=True)
    v_creds, v_proj = get_vertex_adc_credentials()
    nb_chain = get_nano_banana_model_chain(nano_banana_tier)
    if v_creds is not None and v_proj:
        for m_kf in nb_chain:
            for attempt in range(1, 3):
                try:
                    client = get_genai_client(config.gemini_api_key, location="global")
                    resp = client.models.generate_content(
                        model=m_kf,
                        contents=studio_prompt,
                        config=genai_types.GenerateContentConfig(
                            response_modalities=["IMAGE"],
                            image_config=genai_types.ImageConfig(aspect_ratio="1:1"),
                        ),
                    )
                    for cand in getattr(resp, "candidates", []) or []:
                        for part in getattr(getattr(cand, "content", None), "parts", []) or []:
                            if getattr(part, "inline_data", None) and part.inline_data.data:
                                output_png.write_bytes(bytes(part.inline_data.data))
                                return output_png, effective_bible
                except Exception as exc:
                    if any(t in str(exc).lower() for t in ("429", "resource_exhausted", "503", "timeout")) and attempt < 2:
                        _time.sleep(3.0)
                        continue
                    logger.info("Character anchor portrait (%s) skipped: %s", m_kf, exc)
                    break
    else:
        try:
            client = get_genai_client(config.gemini_api_key)
            inter = call_interaction_with_fallback(
                client,
                models=nb_chain,
                max_retries=2,
                input=studio_prompt,
                response_format={"type": "image", "aspect_ratio": "1:1", "image_size": "1K"},
            )
            out_img = getattr(inter, "output_image", None)
            if out_img and getattr(out_img, "data", None):
                raw_img = base64.b64decode(out_img.data) if isinstance(out_img.data, str) else bytes(out_img.data)
                output_png.write_bytes(raw_img)
                return output_png, effective_bible
        except Exception as exc:
            logger.info("Character anchor portrait skipped: %s", exc)

    return None, effective_bible


def _enrich_cast_tokens(char_entry: Dict[str, Any]) -> Dict[str, Any]:
    """Adds common transliteration/stem variants (e.g. Bhima/Bheem, Duryodhana/Duryodhan) for reliable scene matching."""
    toks = list(char_entry.get("tokens") or [])
    seen = set(toks)
    alias_pairs = {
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
        "ashwatthama": ("ashwathama", "ashwatthaman"),
    }
    extra: List[str] = []
    for tok in toks:
        tl = tok.lower().strip()
        if tl in alias_pairs:
            for al in alias_pairs[tl]:
                if al not in seen:
                    seen.add(al)
                    extra.append(al)
        if len(tl) >= 6 and tl.endswith("a") and tl[:-1] not in seen:
            seen.add(tl[:-1])
            extra.append(tl[:-1])
    char_entry["tokens"] = toks + extra
    return char_entry


def _try_flow_local_image(
    prompt: str,
    output_png: Path,
    *,
    aspect_ratio: str = "16:9",
    reference_paths: Optional[List[str]] = None,
    nano_banana_tier: str = "highest",
    flow_mcp_url: str = "",
    project_slug: str = "omni_kf_nb",
) -> Tuple[Optional[Path], str]:
    """
    Tries 0-credit local Google Flow Nano Banana (2K upscaled!) before Vertex AI.
    Safe & fast-failing when Flow MCP is offline (e.g., cloud deploys).
    """
    try:
        from backend.flow_mcp_bridge import DEFAULT_FLOW_MCP_URL, FlowMCPClient, _poll_jobs_until_done
        from backend.config import get_flow_nano_banana_models

        client = FlowMCPClient(base_url=(flow_mcp_url or "").strip() or DEFAULT_FLOW_MCP_URL)
        if not client.health(timeout=1.2):
            return None, ""
        valid_refs = [str(Path(p).resolve()) for p in (reference_paths or []) if p and Path(p).exists()][:3]
        for model_lbl in get_flow_nano_banana_models(nano_banana_tier):
            try:
                scene_obj: Dict[str, Any] = {
                    "prompt": prompt,
                    "type": "image",
                    "aspect_ratio": aspect_ratio,
                    "max_credits": 0,
                    "variants": 1,
                    "retries": 1,
                    "download_quality": "upscaled",
                    "on_screen_text": False,
                }
                if model_lbl:
                    scene_obj["model"] = model_lbl
                if valid_refs:
                    scene_obj["reference_images"] = valid_refs
                res = client.generate(project=project_slug, scenes=[scene_obj], concurrency=1)
                jobs = res.get("jobs") if isinstance(res, dict) else []
                jids = [str(j["id"]) for j in jobs if isinstance(j, dict) and j.get("id")]
                if not jids:
                    continue
                done_jobs = _poll_jobs_until_done(client, jids, max_wait_s=120)
                for dj in done_jobs:
                    if dj.get("status") != "done":
                        continue
                    for f_raw in dj.get("files") or []:
                        fp = Path(str(f_raw))
                        if fp.exists() and fp.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and fp.stat().st_size > 8192:
                            output_png.parent.mkdir(parents=True, exist_ok=True)
                            try:
                                with Image.open(fp) as im_f:
                                    im_f.convert("RGB").save(output_png, format="PNG")
                            except Exception:
                                output_png.write_bytes(fp.read_bytes())
                            lbl = model_lbl or "Nano Banana Auto"
                            ref_tag = f",ref_lock={len(valid_refs)}" if valid_refs else ""
                            return output_png, f"flow_0cr({lbl}{ref_tag})"
            except Exception as exc:
                logger.info("Flow 0-cr image (%s) skipped: %s", model_lbl or "auto", exc)
    except Exception:
        pass
    return None, ""


def _generate_single_cast_portrait_image(
    portrait_prompt: str,
    output_png: Path,
    *,
    nano_banana_tier: str = "highest",
    flow_mcp_url: str = "",
    config: OmniStudioConfig,
) -> Optional[Path]:
    """Generates ONE 1:1 studio or comic character reference sheet portrait via 0-credit Flow or Nano Banana."""
    import time as _time

    output_png.parent.mkdir(parents=True, exist_ok=True)
    full_prompt = f"{portrait_prompt.strip()} {STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE}".strip()

    # Priority 1: 0-credit local Google Flow Nano Banana 2K (zero Vertex quota!)
    flow_p, _ = _try_flow_local_image(
        full_prompt,
        output_png,
        aspect_ratio="1:1",
        nano_banana_tier=nano_banana_tier,
        flow_mcp_url=flow_mcp_url,
        project_slug="omni_cast_portrait",
    )
    if flow_p is not None and flow_p.exists() and flow_p.stat().st_size > 8192:
        return flow_p

    if not config.has_valid_gemini_key:
        return None
    v_creds, v_proj = get_vertex_adc_credentials()
    nb_chain = get_nano_banana_model_chain(nano_banana_tier)

    if v_creds is not None and v_proj:
        for m_kf in nb_chain:
            for attempt in range(1, 3):
                try:
                    _pace_vertex_image_call(2.0)
                    client = get_genai_client(config.gemini_api_key, location="global")
                    resp = client.models.generate_content(
                        model=m_kf,
                        contents=full_prompt,
                        config=genai_types.GenerateContentConfig(
                            response_modalities=["IMAGE"],
                            image_config=genai_types.ImageConfig(aspect_ratio="1:1"),
                        ),
                    )
                    for cand in getattr(resp, "candidates", []) or []:
                        for part in getattr(getattr(cand, "content", None), "parts", []) or []:
                            if getattr(part, "inline_data", None) and part.inline_data.data:
                                raw_b = bytes(part.inline_data.data)
                                if len(raw_b) > 8192:
                                    output_png.write_bytes(raw_b)
                                    return output_png
                except Exception as exc:
                    if any(t in str(exc).lower() for t in ("429", "resource_exhausted", "503", "timeout")) and attempt < 2:
                        _time.sleep(3.5)
                        continue
                    logger.info("Cast portrait (%s) skipped: %s", m_kf, exc)
                    break
    else:
        try:
            client = get_genai_client(config.gemini_api_key)
            inter = call_interaction_with_fallback(
                client,
                models=nb_chain,
                max_retries=2,
                input=full_prompt,
                response_format={"type": "image", "aspect_ratio": "1:1", "image_size": "1K"},
            )
            out_img = getattr(inter, "output_image", None)
            if out_img and getattr(out_img, "data", None):
                raw_img = base64.b64decode(out_img.data) if isinstance(out_img.data, str) else bytes(out_img.data)
                if len(raw_img) > 8192:
                    output_png.write_bytes(raw_img)
                    return output_png
        except Exception as exc:
            logger.info("Cast portrait generation skipped: %s", exc)
    return None


def resolve_and_ensure_cast_portraits(
    agent1: Agent1Output,
    agent2: Agent2Output,
    renders_dir: Path,
    *,
    series_cast_portraits: Optional[Dict[str, str]] = None,
    series_lead_portrait_path: Optional[str] = None,
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
    nano_banana_tier: str = "highest",
    flow_mcp_url: str = "",
    regenerate_existing: bool = False,
    project_id: str = "",
    cost_limit_usd: Optional[float] = None,
    database: Optional[OmniDatabase] = None,
    config: OmniStudioConfig,
) -> Tuple[List[Dict[str, Any]], str]:
    """
    Multi-Character Identity Lock across scenes AND Series episodes:
    1. Parses up to 4 recurring characters from `agent1.character_bible` (or auto-detects the recurring lead).
    2. Reuses locked portraits from `series_cast_portraits` / `storage/series/<series_id>/cast/` ($0.00!)
       or project-local `renders/cast/<slug>.png`.
    3. Generates any missing cast reference portrait ONCE via Nano Banana (auto-styled to Graphic Novel/Comic
       when a comic preset is active) and mirrors it back into the Series cast folder so EVERY future episode
       keeps 100% identical character faces, crowns, beards, and costumes!
    """
    cast_dir = renders_dir / "cast"
    cast_dir.mkdir(parents=True, exist_ok=True)
    effective_bible = (agent1.character_bible or "").strip()
    anchor_prompt = (agent1.character_anchor_prompt or "").strip()

    # Resolve canonical Channel ID automatically so ANY character created for one video
    # on a channel (e.g., Shri Krishna on DharmaGatha) stays locked across ALL future videos
    # on that channel — even standalone non-Series videos!
    canon_channel_id = ""
    channel_cast_dir: Optional[Path] = None
    if database is not None and project_id:
        try:
            proj_rec = database.get_project(project_id)
            if proj_rec:
                canon_channel_id = normalize_canonical_channel_id(
                    str(proj_rec.get("target_channel_id") or ""),
                    str(proj_rec.get("target_channel_title") or ""),
                )
        except Exception:
            canon_channel_id = ""
    if canon_channel_id:
        channel_cast_dir = config.channel_cast_dir / sanitize_slug(canon_channel_id, 48)
        channel_cast_dir.mkdir(parents=True, exist_ok=True)

    # Load Series-level locked cast map from DB automatically if agent1.series_id is set and caller omitted it
    merged_series_map: Dict[str, str] = {}
    if series_cast_portraits:
        for k, v in series_cast_portraits.items():
            if k and v:
                merged_series_map[str(k).strip().lower()] = str(v)

    series_id = (getattr(agent1, "series_id", "") or "").strip()
    series_cast_dir: Optional[Path] = None
    if series_id:
        series_cast_dir = config.series_dir / sanitize_slug(series_id, 40) / "cast"
        series_cast_dir.mkdir(parents=True, exist_ok=True)
        if database is not None:
            try:
                srec = database.get_series(series_id)
                if srec and srec.get("bible_data"):
                    for ch_d in (srec["bible_data"].get("characters") or []):
                        c_n = str(ch_d.get("name") or "").strip().lower()
                        c_p = str(ch_d.get("portrait_path") or "").strip()
                        if c_n and c_p and Path(c_p).exists() and c_n not in merged_series_map:
                            merged_series_map[c_n] = c_p
            except Exception:
                pass

    # Parse structured cast list (up to 6 characters)
    parsed_cast = parse_characters_from_bible(
        effective_bible,
        anchor_prompt,
        cinema_preset=cinema_preset,
        niche=agent1.niche,
    )

    # Legacy single-character fallback if character_bible was empty
    if not parsed_cast and config.has_valid_gemini_key:
        anchor_file = renders_dir / "character_anchor.png"
        had_anchor = anchor_file.exists() and anchor_file.stat().st_size > 16384
        if not had_anchor:
            _check_daily_budget_or_raise(0.04, cost_limit_usd=cost_limit_usd, database=database)
        anchor_p, detected_bible = _generate_character_anchor_portrait(
            anchor_file,
            agent1=agent1,
            agent2=agent2,
            reuse_existing=not regenerate_existing,
            nano_banana_tier=nano_banana_tier,
            cinema_preset=cinema_preset,
            config=config,
        )
        effective_bible = detected_bible or effective_bible
        if anchor_p and anchor_p.exists() and not had_anchor:
            _record_paid_api_spend(project_id, "character_anchor", 0.04, model="gemini-3-pro-image", database=database)
        if effective_bible:
            parsed_cast = parse_characters_from_bible(
                effective_bible,
                anchor_prompt,
                cinema_preset=cinema_preset,
                niche=agent1.niche,
            )

    if not parsed_cast:
        return [], effective_bible

    resolved_cast: List[Dict[str, Any]] = []
    lead_anchor_file = renders_dir / "character_anchor.png"

    for idx, ch in enumerate(parsed_cast[:6]):
        ch = _enrich_cast_tokens(dict(ch))
        c_name = ch["name"]
        c_slug = sanitize_slug(c_name) or f"character_{idx + 1}"
        canon_slug = canonical_character_slug(c_name)
        local_png = cast_dir / f"{c_slug}.png"
        chosen_path: Optional[Path] = None

        # Priority 1: Locked Series portrait (shared across Episodes 1..N at $0.00!)
        s_hit = merged_series_map.get(c_name.strip().lower())
        if not s_hit:
            for mk, mv in merged_series_map.items():
                if any(tok in mk or mk in tok for tok in ch.get("tokens", []) if len(tok) >= 4):
                    s_hit = mv
                    break
        if s_hit and Path(s_hit).exists() and Path(s_hit).stat().st_size > 8192:
            chosen_path = Path(s_hit)
        elif idx == 0 and series_lead_portrait_path and Path(series_lead_portrait_path).exists() and Path(series_lead_portrait_path).stat().st_size > 8192:
            chosen_path = Path(series_lead_portrait_path)
        elif series_cast_dir is not None and not regenerate_existing:
            cand_s = series_cast_dir / f"{c_slug}.png"
            if cand_s.exists() and cand_s.stat().st_size > 8192:
                chosen_path = cand_s
            else:
                # Reuse legacy prefixed Series portraits (e.g. primary_protagonist_lord_hanuman.png)
                for legacy_p in sorted(series_cast_dir.glob("*.png")):
                    if legacy_p.stat().st_size <= 8192:
                        continue
                    stem_low = legacy_p.stem.lower()
                    if c_slug in stem_low or any(
                        tok in stem_low for tok in ch.get("tokens", []) if len(tok) >= 5
                    ):
                        chosen_path = legacy_p
                        break

        # Priority 2: Channel-Wide Persistent Character Lock Vault (shared across ALL videos on this channel at $0.00!)
        if chosen_path is None and canon_channel_id and database is not None and not regenerate_existing:
            try:
                cv_row = database.find_channel_character(canon_channel_id, canon_slug, ch.get("tokens") or [])
                if cv_row and cv_row.get("portrait_path"):
                    cv_p = Path(str(cv_row["portrait_path"]))
                    if cv_p.exists() and cv_p.stat().st_size > 8192:
                        chosen_path = cv_p
                        if (cv_row.get("visual_bible") or "").strip():
                            ch["description"] = str(cv_row["visual_bible"]).strip()
                        logger.info(
                            "Channel Cast Lock reused '%s' (%s) for project %s -> %s",
                            c_name, canon_slug, project_id, cv_p.name,
                        )
            except Exception as cv_exc:
                logger.debug("Channel cast vault lookup skipped for '%s': %s", c_name, cv_exc)

        if chosen_path is None and channel_cast_dir is not None and not regenerate_existing:
            cand_ch = channel_cast_dir / f"{canon_slug}.png"
            if cand_ch.exists() and cand_ch.stat().st_size > 8192:
                chosen_path = cand_ch

        # Priority 3: Project-local cached portrait
        if chosen_path is None and not regenerate_existing:
            if local_png.exists() and local_png.stat().st_size > 8192:
                chosen_path = local_png
            elif cast_dir.exists():
                for legacy_lp in sorted(cast_dir.glob("*.png")):
                    if legacy_lp.stat().st_size <= 8192:
                        continue
                    lstem = legacy_lp.stem.lower()
                    if lstem in ("attire", "wardrobe", "primary_protagonist", "secondary_character"):
                        continue
                    if c_slug in lstem or any(
                        tok in lstem for tok in ch.get("tokens", []) if len(tok) >= 5
                    ):
                        chosen_path = legacy_lp
                        break
            if chosen_path is None and idx == 0 and lead_anchor_file.exists() and lead_anchor_file.stat().st_size > 8192:
                chosen_path = lead_anchor_file

        # Priority 4: Generate fresh locked cast portrait ONCE via 0-credit Flow or Nano Banana
        newly_generated = False
        if chosen_path is None:
            _check_daily_budget_or_raise(0.04, cost_limit_usd=cost_limit_usd, database=database)
            gen_p = _generate_single_cast_portrait_image(
                ch["portrait_prompt"],
                local_png,
                nano_banana_tier=nano_banana_tier,
                flow_mcp_url=flow_mcp_url,
                config=config,
            )
            if gen_p and gen_p.exists() and gen_p.stat().st_size > 8192:
                chosen_path = gen_p
                newly_generated = True
                _record_paid_api_spend(project_id, f"cast_portrait_{c_slug}", 0.04, model="gemini-3-pro-image", database=database)
                # Mirror into Series cast directory so Episode N+1 reuses this exact face automatically!
                if series_cast_dir is not None:
                    series_dest = series_cast_dir / f"{c_slug}.png"
                    try:
                        series_dest.write_bytes(gen_p.read_bytes())
                    except Exception:
                        pass

        if chosen_path is not None and chosen_path.exists():
            p_bytes = chosen_path.read_bytes()
            if chosen_path != local_png:
                try:
                    local_png.write_bytes(p_bytes)
                except Exception:
                    pass
            if idx == 0 and not lead_anchor_file.exists():
                try:
                    lead_anchor_file.write_bytes(p_bytes)
                except Exception:
                    pass
            # Persist EVERY verified character portrait into the Channel-Wide Cast Vault
            # (never overwrite an already-locked channel portrait unless regenerate_existing=True!)
            if canon_channel_id and channel_cast_dir is not None and database is not None:
                vault_png = channel_cast_dir / f"{canon_slug}.png"
                try:
                    existing_cv = database.get_channel_character(canon_channel_id, canon_slug)
                    should_write = (
                        regenerate_existing
                        or newly_generated
                        or not existing_cv
                        or not (existing_cv.get("portrait_path") and Path(str(existing_cv["portrait_path"])).exists())
                    )
                    if should_write:
                        if chosen_path != vault_png:
                            vault_png.write_bytes(p_bytes)
                        database.upsert_channel_character(
                            canon_channel_id,
                            canon_slug,
                            c_name,
                            aliases=list(ch.get("tokens") or []),
                            visual_bible=str(ch.get("description") or ""),
                            portrait_path=str(vault_png),
                            cinema_preset=cinema_preset,
                            source_project_id=project_id,
                        )
                except Exception as save_cv_exc:
                    logger.debug("Channel cast vault save skipped for '%s': %s", c_name, save_cv_exc)
            ch["portrait_path"] = str(chosen_path)
            ch["portrait_bytes"] = p_bytes
            ch["canonical_slug"] = canon_slug
            resolved_cast.append(ch)
        else:
            ch["portrait_path"] = ""
            ch["portrait_bytes"] = None
            ch["canonical_slug"] = canon_slug
            resolved_cast.append(ch)

    return resolved_cast, effective_bible


def match_scene_cast_references(
    scene: SceneClipSpec,
    cast_entries: List[Dict[str, Any]],
    *,
    has_explicit_flags: bool = False,
) -> List[Dict[str, Any]]:
    """
    Matches 0 to 3 locked character reference portraits for a single scene based on its visual prompt,
    voiceover text, and `features_main_character` flag (preventing empty scenery from pulling faces).
    """
    ready_cast = [c for c in (cast_entries or []) if c.get("portrait_bytes")]
    if not ready_cast:
        return []
    combined_prompt = f"{scene.visual_prompt_veo_omni or ''} {scene.on_screen_callout or ''} {scene.voiceover_text or ''}"
    matched = detect_scene_characters(
        combined_prompt,
        ready_cast,
        features_main_character=bool(scene.features_main_character),
    )
    if matched:
        return matched[:3]
    # Fallback for legacy single-lead cues when visual prompt clearly depicts a warrior/protagonist
    vis_low = (scene.visual_prompt_veo_omni or "").lower()
    is_scenery_only = any(cue in vis_low for cue in _NON_CHARACTER_SCENERY_CUES) and not any(cue in vis_low for cue in _PERSON_PRESENCE_CUES)
    if not is_scenery_only and not has_explicit_flags and any(
        tok in vis_low for tok in ("protagonist", "main character", "warrior", "duel", "battle", "face-off")
    ):
        return ready_cast[:2]
    return []


def _check_daily_budget_or_raise(
    next_cost_usd: float,
    *,
    cost_limit_usd: Optional[float] = None,
    database: Optional[OmniDatabase] = None,
) -> None:
    """Enforces the hard Daily Budget Throttle before any paid AI image or video API call."""
    from worker import BudgetLimitExceededError, get_worker_manager

    wm = get_worker_manager()
    if database is not None and database is not wm.db:
        limit = (
            round(float(cost_limit_usd), 2)
            if (cost_limit_usd is not None and cost_limit_usd > 0)
            else wm.get_daily_cost_limit_usd()
        )
        spent = database.get_daily_spend_usd()
        req = max(0.0, float(next_cost_usd))
        if (req > 0.0 and (spent + req) > limit + 1e-6) or (req == 0.0 and spent >= limit):
            raise BudgetLimitExceededError(spent_usd=spent, limit_usd=limit, requested_usd=req)
        return
    wm.check_daily_budget(next_cost_usd=next_cost_usd, cost_limit_usd=cost_limit_usd)


def _record_paid_api_spend(
    project_id: str,
    operation: str,
    estimated_usd: float,
    *,
    model: str = "",
    database: Optional[OmniDatabase] = None,
) -> None:
    try:
        (database or get_db()).record_api_spend(project_id, operation, estimated_usd, model=model)
    except Exception:
        pass


def generate_scene_keyframe_image(
    scene: SceneClipSpec,
    output_png: Path,
    *,
    topic: str,
    niche: str,
    aspect_ratio: str = "16:9",
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
    character_anchor_bytes: Optional[bytes] = None,
    character_bible: str = "",
    use_character_anchor: bool = False,
    cast_reference_items: Optional[List[Dict[str, Any]]] = None,
    project_id: str = "",
    cost_limit_usd: Optional[float] = None,
    allow_fallback_plate: bool = False,
    nano_banana_tier: str = "highest",
    flow_mcp_url: str = "",
    allow_flow_local: bool = False,
    config: OmniStudioConfig,
    database: Optional[OmniDatabase] = None,
) -> Tuple[Path, str]:
    """
    Step 1 of the Human-in-the-Loop Image-to-Video (I2V) Pipeline:
    Generates ONE crisp, verified 2D/2K scene keyframe using Multi-Character Identity Reference Lock
    (up to 3 simultaneous locked cast sheets!) + Universal Comic/Cinema styling + Zero-Camera Blacklist.

    Fallback ladder (always real AI visuals, NEVER silent Python code plates unless `allow_fallback_plate=True`):
      1. Local 0-credit Google Flow MCP Nano Banana (2K upscaled, auto-opens project!)
      2. Vertex Nano Banana Chain (`gemini-nano-banana-3` -> `gemini-3-pro-image` -> `gemini-nano-banana-2.1` -> `gemini-3.1-flash-lite-image`)
    """
    import time as _time
    from worker import BudgetLimitExceededError

    output_png.parent.mkdir(parents=True, exist_ok=True)
    safe_prompt = build_cinematic_video_prompt(
        scene.visual_prompt_veo_omni,
        niche=niche,
        cinema_preset=cinema_preset,
        camera_cue=scene.camera_and_lighting_cue,
        sfx_cue=scene.sfx_cue,
        aspect_ratio=aspect_ratio,
        duration_sec=6.0,
        scene_index=scene.scene_index,
    )
    active_refs: List[Dict[str, Any]] = []
    for item in (cast_reference_items or []):
        pb = item.get("portrait_bytes")
        if pb and len(pb) > 2048:
            active_refs.append({
                "name": str(item.get("name") or "Character").strip(),
                "description": str(item.get("description") or "").strip(),
                "portrait_path": str(item.get("portrait_path") or "").strip(),
                "portrait_bytes": bytes(pb),
            })
    active_refs = active_refs[:3]
    if not active_refs and use_character_anchor and character_anchor_bytes:
        active_refs = [{
            "name": "Lead Character",
            "description": (character_bible or "").strip()[:220],
            "portrait_bytes": character_anchor_bytes,
        }]

    has_char_ref = len(active_refs) > 0
    clean_bible = (character_bible or "").strip()
    char_note = f" Locked character appearance: {clean_bible}." if clean_bible else ""

    if len(active_refs) >= 2:
        ref_map_lines = "; ".join(
            f"Reference Image {idx + 1} = {r['name']}" + (f" ({r['description'][:120]})" if r["description"] else "")
            for idx, r in enumerate(active_refs)
        )
        lock_header = (
            f"MULTI-CHARACTER IDENTITY LOCK (CRITICAL): This scene features {len(active_refs)} recurring locked characters. "
            f"{ref_map_lines}. Strictly preserve EVERY character's EXACT face, jawline, eyes, hair/beard, crown/headgear, "
            f"forehead markings/tilak, and signature wardrobe/armor from their respective reference image — NEVER swap faces, "
            f"NEVER merge features, and NEVER copy any plain neutral studio backdrop from the reference portraits."
        )
    elif len(active_refs) == 1:
        r0 = active_refs[0]
        lock_header = (
            f"CHARACTER IDENTITY LOCK (CRITICAL): Reference Image 1 = {r0['name']}"
            + (f" ({r0['description'][:160]})" if r0["description"] else "")
            + ". Strictly preserve the EXACT SAME face, eyes, jawline, hair/facial hair, headgear/crown, forehead markings, "
            "and signature wardrobe shown in Reference Image 1 — placed naturally inside the dynamic scene below "
            "(do NOT copy the plain neutral studio backdrop)."
        )
    else:
        lock_header = ""

    ar_label = "9:16 vertical portrait" if aspect_ratio == "9:16" else "16:9 widescreen"
    if is_3d_cartoon_preset(cinema_preset):
        c_prof = get_comic_style_profile(cinema_preset, niche)
        kf_prompt = (
            f"{safe_prompt} Vivid {ar_label} {c_prof['style_name']} feature-film 3D CGI animated still frame, "
            f"{c_prof['art_direction']}, palette of {c_prof['palette']}, completely clean textless 3D animation artwork with "
            f"ZERO 2D comic outlines, ZERO speech bubbles, ZERO text boxes, zero cameras, zero modern gear."
        )
        kf_ref_prompt = (
            f"{lock_header} Render a vivid {aspect_ratio} {c_prof['style_name']} 3D CGI animated movie frame "
            f"({c_prof['art_direction']}) with ZERO speech bubbles or text.{char_note}\n\n{kf_prompt}"
        )
    elif is_anime_2d_preset(cinema_preset):
        c_prof = get_comic_style_profile(cinema_preset, niche)
        kf_prompt = (
            f"{safe_prompt} Vivid {ar_label} {c_prof['style_name']} 2D cel-shaded anime keyframe, "
            f"{c_prof['art_direction']}, palette of {c_prof['palette']}, completely clean textless anime cel frame with "
            f"ZERO speech bubbles, ZERO caption boxes, ZERO subtitles, zero cameras, zero modern gear."
        )
        kf_ref_prompt = (
            f"{lock_header} Render a vivid {aspect_ratio} {c_prof['style_name']} 2D cel-shaded anime television frame "
            f"({c_prof['art_direction']}) with ZERO speech bubbles or text.{char_note}\n\n{kf_prompt}"
        )
    elif is_comic_visual_preset(cinema_preset):
        c_prof = get_comic_style_profile(cinema_preset, niche)
        kf_prompt = (
            f"{safe_prompt} Vivid {ar_label} {c_prof['style_name']} full-bleed comic panel illustration, "
            f"{c_prof['art_direction']}, palette of {c_prof['palette']}, completely clean textless artwork with "
            f"ZERO speech bubbles, ZERO comic caption boxes, ZERO sound-effect letters, zero cameras, zero modern gear."
        )
        kf_ref_prompt = (
            f"{lock_header} Render a vivid {aspect_ratio} {c_prof['style_name']} comic book panel illustration "
            f"({c_prof['art_direction']}) with ZERO speech bubbles or text.{char_note}\n\n{kf_prompt}"
        )
    else:
        kf_prompt = (
            f"{safe_prompt} Photorealistic {ar_label} theatrical still, completely clean textless photography, "
            f"zero video cameras, zero tripods, zero film crew, zero modern equipment, natural realistic anatomy."
        )
        kf_ref_prompt = (
            f"{lock_header} Render a photorealistic {aspect_ratio} theatrical movie still.{char_note}\n\n{kf_prompt}"
        )

    # Priority 1: Local 0-credit Google Flow MCP Nano Banana ONLY when explicitly requested OR when no
    # Vertex/Gemini cloud credentials exist (prevents 3 parallel scene threads from stacking 120s behind
    # Flow's 45s per-job pacing — use batched `flow-hybrid` / `FlowBackdropBatchPrefetcher` for bulk Flow!).
    if allow_flow_local or not config.has_valid_gemini_key:
        flow_ref_paths = [
            str(r.get("portrait_path") or "")
            for r in active_refs
            if r.get("portrait_path") and Path(str(r.get("portrait_path"))).exists()
        ]
        flow_prompt = kf_ref_prompt if flow_ref_paths else (f"{char_note} {kf_prompt}".strip() if char_note else kf_prompt)
        f_png, f_tag = _try_flow_local_image(
            flow_prompt,
            output_png,
            aspect_ratio=aspect_ratio,
            reference_paths=flow_ref_paths,
            nano_banana_tier=nano_banana_tier,
            flow_mcp_url=flow_mcp_url,
            project_slug=f"omni_kf_{sanitize_slug(project_id or topic, 18)}",
        )
        if f_png is not None and f_png.exists() and f_png.stat().st_size > 8192:
            return f_png, f_tag

    if not config.has_valid_gemini_key:
        if allow_fallback_plate:
            w, h = (1920, 1080) if aspect_ratio == "16:9" else (1080, 1920)
            _render_kinetic_cinematic_plate(output_png, scene=scene, topic=topic, niche=niche, size=(w, h))
            return output_png, "python_studio_plate"
        raise RuntimeError(
            f"Scene {scene.scene_index:02d}: No valid Gemini / Vertex AI credentials configured; refusing to render a placeholder plate."
        )

    # Hard Daily Budget Check BEFORE calling image API
    _check_daily_budget_or_raise(0.05, cost_limit_usd=cost_limit_usd, database=database)

    last_err = "no image returned"
    v_creds, v_proj = get_vertex_adc_credentials()
    raw_img_models = list(get_nano_banana_model_chain(nano_banana_tier))

    if v_creds is not None and v_proj:
        # Up to 3 full waves across Nano Banana tiers so transient Vertex 429 bursts
        # NEVER abort a 45-scene video AND NEVER silently strip Character Lock!
        non_lite_models = [m for m in raw_img_models if "flash-lite" not in m.lower()]
        explicit_safety_empties = 0
        for wave in range(1, 4):
            # When Character Lock is active, keep waves 1-2 on high-consistency Nano Banana models
            # (never degrading immediately to flash-lite on the first parallel 429 spike!).
            wave_pool = (
                non_lite_models
                if (has_char_ref and wave < 3 and non_lite_models)
                else raw_img_models
            )
            with _IMG_MODEL_429_LOCK:
                _now_m = _time.monotonic()
                healthy_models = [m for m in wave_pool if _now_m >= _IMG_MODEL_429_UNTIL.get(m, 0.0)]
                cooled_models = [m for m in wave_pool if _now_m < _IMG_MODEL_429_UNTIL.get(m, 0.0)]
            if not healthy_models and wave > 1:
                with _IMG_MODEL_429_LOCK:
                    earliest = min((_IMG_MODEL_429_UNTIL.get(m, 0.0) for m in wave_pool), default=0.0)
                wait_s = max(10.0, min(28.0, (earliest - _time.monotonic()) + 2.0))
                logger.info(
                    "Scene %d: Nano Banana tier(s) cooling down (wave %d/3) — pausing %.1fs for Vertex RPM bucket refill...",
                    scene.scene_index, wave, wait_s,
                )
                _time.sleep(wait_s)
                gemini_img_models = list(wave_pool)
            else:
                gemini_img_models = healthy_models + cooled_models

            wave_hit_429 = False
            wave_hit_empty = False
            # On wave 3 after repeated safety/empty blocks (NEVER pure 429 bursts!), soften wording to safe art
            soft_safe_prompt = (
                f"Epic hand-inked graphic novel & cinema key art ({ar_label}) symbolizing '{topic}' ({niche}), "
                f"dramatic golden twilight sky, sacred volumetric sunbeams, ancient sandstone architecture, "
                f"atmospheric mist and glowing embers, calm noble heroic composition, strictly peaceful PG-13 art, "
                f"ZERO violence, ZERO weapons striking, ZERO text, ZERO speech bubbles, ZERO cameras."
                if is_comic_visual_preset(cinema_preset)
                else f"Atmospheric {ar_label} theatrical documentary still representing '{topic}' ({niche}), "
                     f"sweeping golden-hour lighting, shallow depth of field, strictly PG-13, ZERO text, ZERO cameras."
            )
            drop_ref_for_safety_wave = bool(
                has_char_ref and wave == 3 and explicit_safety_empties >= 2 and not wave_hit_429
            )

            for m_idx, m_kf in enumerate(gemini_img_models):
                # CRITICAL: Keep Character Lock ON across ALL waves/retries unless repeated empty safety blocks
                # explicitly forced the last-resort wave-3 safety rewrite!
                try_char_ref = has_char_ref and not drop_ref_for_safety_wave
                has_next_tier = m_idx < (len(gemini_img_models) - 1)
                for attempt in range(1, 3):
                    try:
                        _pace_vertex_image_call(2.0 if has_char_ref else 1.15)
                        client = get_genai_client(config.gemini_api_key, location="global")
                        if drop_ref_for_safety_wave and wave_hit_empty:
                            kf_contents: Any = soft_safe_prompt
                        elif try_char_ref and active_refs:
                            kf_contents = [
                                *[
                                    genai_types.Part.from_bytes(data=r["portrait_bytes"], mime_type="image/png")
                                    for r in active_refs
                                ],
                                kf_ref_prompt,
                            ]
                        else:
                            kf_contents = f"{char_note} {kf_prompt}".strip() if char_note else kf_prompt
                        resp = client.models.generate_content(
                            model=m_kf,
                            contents=kf_contents,
                            config=genai_types.GenerateContentConfig(
                                response_modalities=["IMAGE"],
                                image_config=genai_types.ImageConfig(aspect_ratio=aspect_ratio),
                            ),
                        )
                        for cand in getattr(resp, "candidates", []) or []:
                            for part in getattr(getattr(cand, "content", None), "parts", []) or []:
                                if getattr(part, "inline_data", None) and part.inline_data.data:
                                    raw_bytes = bytes(part.inline_data.data)
                                    if len(raw_bytes) > 8192:
                                        output_png.write_bytes(raw_bytes)
                                        _record_paid_api_spend(project_id, "scene_keyframe", 0.18, model=m_kf, database=database)
                                        if try_char_ref:
                                            ref_suffix = f",ref_lock={len(active_refs)}"
                                        elif has_char_ref:
                                            logger.warning(
                                                "Scene %d (%s): Character Lock DROPPED after %d safety/empty blocks.",
                                                scene.scene_index, m_kf, explicit_safety_empties,
                                            )
                                            ref_suffix = ",ref_lock_dropped=safety"
                                        else:
                                            ref_suffix = ""
                                        return output_png, f"vertex_keyframe({m_kf}{ref_suffix})"
                        # Empty response -> KEEP Character Lock active and try the next model before ever dropping refs!
                        last_err = f"{m_kf} returned empty image"
                        wave_hit_empty = True
                        if try_char_ref:
                            explicit_safety_empties += 1
                            logger.warning(
                                "Scene %d (%s) returned empty image with ref_lock (%d); trying next model WITH Character Lock intact.",
                                scene.scene_index, m_kf, explicit_safety_empties,
                            )
                        break
                    except BudgetLimitExceededError:
                        raise
                    except Exception as kf_exc:
                        last_err = f"{m_kf}: {kf_exc}"
                        err_low = str(kf_exc).lower()
                        if any(t in err_low for t in ("429", "resource_exhausted", "503", "timeout", "unavailable")):
                            wave_hit_429 = True
                            with _IMG_MODEL_429_LOCK:
                                _IMG_MODEL_429_UNTIL[m_kf] = _time.monotonic() + (18.0 if has_char_ref else 30.0)
                            if has_next_tier:
                                logger.info("Scene %d (%s) hit 429/503; failing over to next Nano Banana tier WITH Character Lock.", scene.scene_index, m_kf)
                                break
                            if attempt < 2:
                                _time.sleep(8.0)
                                continue
                            break
                        if any(t in err_low for t in ("safety", "blocked", "prohibited", "policy", "filter")):
                            wave_hit_empty = True
                            explicit_safety_empties += 1
                            logger.warning(
                                "Scene %d keyframe (%s) hit safety block with ref_lock (%d); trying next model WITH Character Lock.",
                                scene.scene_index, m_kf, explicit_safety_empties,
                            )
                            break
                        # Transient non-429 error (network/parse/500): NEVER silently drop Character Lock!
                        if attempt < 2:
                            logger.info("Scene %d keyframe (%s) transient error — retrying WITH Character Lock intact: %s", scene.scene_index, m_kf, kf_exc)
                            _time.sleep(2.5)
                            continue
                        logger.info("Scene %d keyframe (%s) skipped: %s", scene.scene_index, m_kf, kf_exc)
                        break

            # If wave 1/2 failed due to rate limit OR safety-filter empty output, sleep cleanly and try next wave!
            if wave < 3 and (wave_hit_429 or wave_hit_empty):
                backoff_s = (12.0 * wave) if wave_hit_429 else 2.5
                logger.info(
                    "Scene %d wave %d/3 exhausted (%s); retrying wave %d/3 after %.1fs (ref_lock=%s)...",
                    scene.scene_index,
                    wave,
                    "429 burst" if wave_hit_429 else "safety/empty",
                    wave + 1,
                    backoff_s,
                    "kept" if not (wave == 2 and explicit_safety_empties >= 2 and not wave_hit_429) else "soft-safe",
                )
                _time.sleep(backoff_s)
                continue
            break

        # Final Vertex fallback: Imagen 3 (`imagen-3.0-generate-002`) when all Gemini Nano Banana tiers hit 429/empty
        if not output_png.exists():
            try:
                _pace_vertex_image_call(1.2)
                client = get_genai_client(config.gemini_api_key, location="global")
                im_prompt = f"{char_note} {kf_prompt}".strip() if char_note else kf_prompt
                im_resp = client.models.generate_images(
                    model="imagen-3.0-generate-002",
                    prompt=im_prompt,
                    config=genai_types.GenerateImagesConfig(
                        number_of_images=1,
                        aspect_ratio=aspect_ratio,
                    ),
                )
                for gen_im in getattr(im_resp, "generated_images", []) or []:
                    im_obj = getattr(gen_im, "image", None)
                    raw_im = getattr(im_obj, "image_bytes", None)
                    if raw_im and len(bytes(raw_im)) > 8192:
                        output_png.write_bytes(bytes(raw_im))
                        _record_paid_api_spend(project_id, "scene_keyframe", 0.04, model="imagen-3.0-generate-002", database=database)
                        return output_png, "vertex_imagen(imagen-3.0-generate-002)"
            except BudgetLimitExceededError:
                raise
            except Exception as im_exc:
                last_err = f"{last_err}; imagen-3.0-generate-002: {im_exc}" if last_err else f"imagen-3.0-generate-002: {im_exc}"
                logger.info("Scene %d Imagen 3 fallback skipped: %s", scene.scene_index, im_exc)
    else:
        try:
            client = get_genai_client(config.gemini_api_key)
            if has_char_ref and active_refs:
                kf_input: Any = [
                    *[
                        {"type": "image", "data": base64.b64encode(r["portrait_bytes"]).decode("ascii"), "mime_type": "image/png"}
                        for r in active_refs
                    ],
                    {"type": "text", "text": kf_ref_prompt},
                ]
            else:
                kf_input = kf_prompt
            interaction = call_interaction_with_fallback(
                client,
                models=gemini_img_models,
                max_retries=3,
                input=kf_input,
                response_format={"type": "image", "aspect_ratio": aspect_ratio, "image_size": "1K"},
            )
            out_img = getattr(interaction, "output_image", None)
            if out_img and getattr(out_img, "data", None):
                raw_img = base64.b64decode(out_img.data) if isinstance(out_img.data, str) else bytes(out_img.data)
                output_png.write_bytes(raw_img)
                top_m = gemini_img_models[0] if gemini_img_models else "gemini-3-pro-image"
                _record_paid_api_spend(project_id, "scene_keyframe", 0.05, model=top_m, database=database)
                ref_suffix = f",ref_lock={len(active_refs)}" if has_char_ref else ""
                return output_png, f"ai_keyframe({top_m}{ref_suffix})"
        except BudgetLimitExceededError:
            raise
        except Exception as exc:
            last_err = str(exc)
            logger.info("Scene %d AI keyframe failed: %s", scene.scene_index, exc)

    if allow_fallback_plate:
        w, h = (1920, 1080) if aspect_ratio == "16:9" else (1080, 1920)
        _render_kinetic_cinematic_plate(output_png, scene=scene, topic=topic, niche=niche, size=(w, h))
        return output_png, "python_studio_plate"

    # Never leave a stale placeholder plate masquerading as a verified keyframe!
    if output_png.exists() and is_python_fallback_plate(output_png):
        output_png.unlink(missing_ok=True)
    raise RuntimeError(
        f"Scene {scene.scene_index:02d} AI frame generation failed across all models ({last_err}). "
        "No placeholder plate was written — retry missing frames to complete."
    )


def run_agent3_keyframe_preview_batch(
    project_id: str,
    agent1: Agent1Output,
    agent2: Agent2Output,
    *,
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
    regenerate_existing: bool = False,
    cost_limit_usd: Optional[float] = None,
    series_lead_portrait_path: Optional[str] = None,
    series_cast_portraits: Optional[Dict[str, str]] = None,
    nano_banana_tier: str = "highest",
    attach_to_custom_assets: bool = False,
    parallel_workers: int = 2,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Dict[int, str]:
    """
    Generates 2D storyboard preview frames (`clips_16x9/scene_XXX_keyframe.png`) for EVERY scene
    with Multi-Character Cast Identity Lock (up to 4 recurring cast portraits locked across scenes
    AND Series episodes!) so the user can visually verify faces, anatomy, and zero-camera accuracy
    BEFORE spending credits on Image-to-Video (I2V) animation!
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    slug = sanitize_slug(agent1.topic)
    proj_dir = cfg.projects_dir / f"{project_id}_{slug}"
    clips_16_dir = proj_dir / "clips_16x9"
    renders_dir = proj_dir / "renders"
    clips_16_dir.mkdir(parents=True, exist_ok=True)
    renders_dir.mkdir(parents=True, exist_ok=True)

    scenes = agent2.scenes
    total = len(scenes)
    job_id = f"{project_id}_frame_preview"
    database.upsert_job(
        job_id=job_id,
        project_id=project_id,
        job_type="frame_preview",
        scene_index=0,
        label="2D Frame Preview & Cast Lock",
        status="running",
        progress_pct=5,
        message="Locking cast character reference portraits across scenes...",
    )

    # 1. Multi-Character Cast Identity Lock (reuses locked Series cast portraits at $0.00 or generates once!)
    cast_entries, effective_bible = resolve_and_ensure_cast_portraits(
        agent1,
        agent2,
        renders_dir,
        series_cast_portraits=series_cast_portraits,
        series_lead_portrait_path=series_lead_portrait_path,
        cinema_preset=cinema_preset,
        nano_banana_tier=nano_banana_tier,
        regenerate_existing=regenerate_existing,
        project_id=project_id,
        cost_limit_usd=cost_limit_usd,
        database=database,
        config=cfg,
    )
    character_anchor_bytes: Optional[bytes] = (
        cast_entries[0].get("portrait_bytes") if (cast_entries and cast_entries[0].get("portrait_bytes")) else None
    )
    char_kws = _extract_character_keywords(effective_bible, agent1.topic) if effective_bible else []
    has_explicit_flags = any(bool(s.features_main_character) for s in scenes)

    results: Dict[int, str] = {}
    failed_indices: List[int] = []

    def _gen_one(sc: SceneClipSpec) -> Tuple[int, str]:
        if sc.asset_mode == "custom_upload" and sc.custom_asset_path and Path(sc.custom_asset_path).exists():
            return sc.scene_index, "custom_upload"
        kf_path = clips_16_dir / f"scene_{sc.scene_index:03d}_keyframe.png"
        if (
            not regenerate_existing
            and kf_path.exists()
            and kf_path.stat().st_size > 16384
            and not is_python_fallback_plate(kf_path)
        ):
            return sc.scene_index, "cached_keyframe"
        matched_cast = match_scene_cast_references(sc, cast_entries, has_explicit_flags=has_explicit_flags)
        use_char = bool(
            matched_cast
            or (character_anchor_bytes and _scene_mentions_character(sc, char_kws, has_explicit_flags=has_explicit_flags))
        )
        try:
            kf_ar = "9:16" if getattr(agent1, "video_format", "long_and_short") == "short_only" else "16:9"
            _, tag = generate_scene_keyframe_image(
                sc,
                kf_path,
                topic=agent1.topic,
                niche=agent1.niche,
                aspect_ratio=kf_ar,
                cinema_preset=cinema_preset,
                character_anchor_bytes=character_anchor_bytes,
                character_bible=effective_bible,
                use_character_anchor=use_char,
                cast_reference_items=matched_cast,
                project_id=project_id,
                cost_limit_usd=cost_limit_usd,
                allow_fallback_plate=False,
                nano_banana_tier=nano_banana_tier,
                config=cfg,
                database=database,
            )
            if attach_to_custom_assets and kf_path.exists():
                sc.asset_mode = "custom_upload"
                sc.custom_asset_path = str(kf_path)
            return sc.scene_index, tag
        except BudgetLimitExceededError:
            raise
        except Exception as sc_exc:
            logger.warning("Scene %02d preview frame failed (no plate written): %s", sc.scene_index, sc_exc)
            return sc.scene_index, f"failed:{sc_exc}"

    done_cnt = 0
    # Bound concurrent Vertex image workers cleanly (2 when character-locked) to prevent 429 storms & model drift!
    eff_parallel = max(1, min(6, int(parallel_workers or 2)))
    preview_workers = max(1, min(2 if cast_entries else 3, eff_parallel))
    with ThreadPoolExecutor(max_workers=preview_workers) as pool:
        futs = [pool.submit(_gen_one, sc) for sc in scenes]
        for fut in as_completed(futs):
            s_idx, tag = fut.result()
            results[s_idx] = tag
            if tag.startswith("failed:"):
                failed_indices.append(s_idx)
            done_cnt += 1
            pct = int((done_cnt / float(max(1, total))) * 100)
            if done_cnt < total:
                msg = f"Preview frame {done_cnt}/{total} processed ({pct}%)" + (f" · {len(failed_indices)} retrying needed" if failed_indices else "")
                st_str = "running"
            elif failed_indices:
                fail_list = ", ".join(f"S{i:02d}" for i in sorted(failed_indices))
                msg = f"⚠️ {total - len(failed_indices)}/{total} real AI frames ready — {len(failed_indices)} failed ({fail_list}). Click 'Generate Missing Preview Frames' to retry."
                st_str = "completed"
            else:
                msg = f"All {total} real AI frames ready for your review ✅"
                st_str = "completed"
            database.upsert_job(
                job_id=job_id,
                project_id=project_id,
                job_type="frame_preview",
                scene_index=0,
                label="2D Frame Preview & Face Lock",
                status=st_str,
                progress_pct=pct,
                message=msg,
            )
    if attach_to_custom_assets and database is not None:
        try:
            database.update_project_stage(project_id, agent2_data=agent2.model_dump())
        except Exception:
            pass
    return results


def regenerate_single_scene_frame(
    project_id: str,
    agent1: Agent1Output,
    agent2: Agent2Output,
    scene_index: int,
    *,
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
    series_cast_portraits: Optional[Dict[str, str]] = None,
    series_lead_portrait_path: Optional[str] = None,
    nano_banana_tier: str = "highest",
    flow_mcp_url: str = "",
    cost_limit_usd: Optional[float] = None,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Tuple[Path, str]:
    """Regenerates ONLY one single scene's 2D preview frame (~$0.05 / ₹4) without touching any other scene."""
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    slug = sanitize_slug(agent1.topic)
    proj_dir = cfg.projects_dir / f"{project_id}_{slug}"
    clips_16_dir = proj_dir / "clips_16x9"
    renders_dir = proj_dir / "renders"
    clips_16_dir.mkdir(parents=True, exist_ok=True)

    target_scene = next((s for s in agent2.scenes if s.scene_index == scene_index), None)
    if target_scene is None:
        raise ValueError(f"Scene {scene_index} not found.")

    cast_entries, effective_bible = resolve_and_ensure_cast_portraits(
        agent1,
        agent2,
        renders_dir,
        series_cast_portraits=series_cast_portraits,
        series_lead_portrait_path=series_lead_portrait_path,
        cinema_preset=cinema_preset,
        nano_banana_tier=nano_banana_tier,
        flow_mcp_url=flow_mcp_url,
        regenerate_existing=False,
        project_id=project_id,
        cost_limit_usd=cost_limit_usd,
        database=database,
        config=cfg,
    )
    anchor_path = renders_dir / "character_anchor.png"
    anchor_bytes = (
        cast_entries[0].get("portrait_bytes")
        if (cast_entries and cast_entries[0].get("portrait_bytes"))
        else (anchor_path.read_bytes() if (anchor_path.exists() and anchor_path.stat().st_size > 16384) else None)
    )
    char_kws = _extract_character_keywords(effective_bible, agent1.topic) if effective_bible else []
    has_explicit = any(bool(s.features_main_character) for s in agent2.scenes)
    matched_cast = match_scene_cast_references(target_scene, cast_entries, has_explicit_flags=has_explicit)
    use_char = bool(matched_cast or (anchor_bytes and _scene_mentions_character(target_scene, char_kws, has_explicit_flags=has_explicit)))

    kf_path = clips_16_dir / f"scene_{scene_index:03d}_keyframe.png"
    # Invalidate stale rendered MP4 for this scene so the next build uses this fresh frame!
    stale_mp4 = clips_16_dir / f"scene_{scene_index:03d}_vis.mp4"
    stale_mp4.unlink(missing_ok=True)

    single_ar = "9:16" if getattr(agent1, "video_format", "long_and_short") == "short_only" else "16:9"
    return generate_scene_keyframe_image(
        target_scene,
        kf_path,
        topic=agent1.topic,
        niche=agent1.niche,
        aspect_ratio=single_ar,
        cinema_preset=cinema_preset,
        character_anchor_bytes=anchor_bytes,
        character_bible=effective_bible,
        use_character_anchor=use_char,
        cast_reference_items=matched_cast,
        nano_banana_tier=nano_banana_tier,
        flow_mcp_url=flow_mcp_url,
        project_id=project_id,
        cost_limit_usd=cost_limit_usd,
        config=cfg,
        database=database,
    )


def _animate_still_image_cinematic(
    image_path: Path,
    output_mp4: Path,
    *,
    w: int,
    h: int,
    fps: int,
    n_frames: int,
    scene_index: int = 1,
    animation_style: str = "cinematic_ken_burns_fx",
    cinema_preset: str = "",
    niche: str = "",
) -> None:
    """
    Turns any Nano Banana or custom still image into a lively, non-static cinema shot with:
    - 6 rotating smooth camera moves (`zoom_in`, `zoom_out`, `pan_lr`, `pan_rl`, `crane_up`, `diag_drift`)
    - Color polish + cinema vignette + cross-fade in/out (plus optional subtle film grain in `dramatic_zoom_fx`)
    - Frame-exact closed GOP CFR output (`n_frames`, `bt709`, zero B-frame bleed).
    """
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    n_fr = max(int(fps) * 2, int(n_frames))
    dur_sec = max(1.0, n_fr / float(max(1, int(fps))))
    fade_d = min(0.28, dur_sec * 0.14)
    fade_out_st = max(0.05, dur_sec - fade_d)
    style = (animation_style or "cinematic_ken_burns_fx").strip().lower()

    pre_w, pre_h = int(w * 1.35), int(h * 1.35)
    pre_scale = f"scale={pre_w}:{pre_h}:force_original_aspect_ratio=increase,crop={pre_w}:{pre_h}"
    move_idx = (max(1, int(scene_index)) - 1) % 6

    if style == "gentle_pan":
        vf = (
            f"scale={int(w * 1.07)}:{int(h * 1.07)}:force_original_aspect_ratio=increase,"
            f"crop={w}:{h}:x='(iw-ow)/2+((iw-ow)/3)*sin(2*PI*t/{dur_sec:.4f})':y='(ih-oh)/2',"
            f"fade=t=in:st=0:d={fade_d:.3f},fade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f},"
            f"setsar=1,setpts=PTS-STARTPTS,fps={fps},format=yuv420p"
        )
        cmd = [
            ffmpeg_exe, "-y", "-loop", "1", "-i", str(image_path),
            "-vf", vf,
        ]
    else:
        is_motion_comic = style == "motion_comic_panel_fx"
        max_z = 1.24 if is_motion_comic else (1.20 if style == "dramatic_zoom_fx" else 1.14)
        step_z = max(0.0012, round((max_z - 1.0) / float(max(1, n_fr)), 6))
        if move_idx == 0:
            # Smooth dolly zoom-in centered
            zp = f"z='min(zoom+{step_z:.6f},{max_z:.2f})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        elif move_idx == 1:
            # Epic pull-back reveal from max_z down to 1.0
            zp = f"z='max(1.0,{max_z:.2f}-on*{step_z:.6f})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        elif move_idx == 2:
            # Horizontal pan Left -> Right at constant zoom
            zp = f"z='1.14':x='max(0,min(iw-iw/zoom,(iw-iw/zoom)*(on/{max(1, n_fr - 1):.1f})))':y='ih/2-(ih/zoom/2)'"
        elif move_idx == 3:
            # Horizontal pan Right -> Left at constant zoom
            zp = f"z='1.14':x='max(0,min(iw-iw/zoom,(iw-iw/zoom)*(1.0-on/{max(1, n_fr - 1):.1f})))':y='ih/2-(ih/zoom/2)'"
        elif move_idx == 4:
            # Upward crane rise + zoom
            zp = f"z='min(zoom+{step_z * 0.8:.6f},1.15)':x='iw/2-(iw/zoom/2)':y='max(0,min(ih-ih/zoom,(ih-ih/zoom)*(1.0-on/{max(1, n_fr - 1):.1f})))'"
        else:
            # Diagonal cinema drift + zoom
            zp = f"z='min(zoom+{step_z * 0.85:.6f},1.15)':x='max(0,min(iw-iw/zoom,(iw-iw/zoom)*(on/{max(1, n_fr - 1):.1f})))':y='max(0,min(ih-ih/zoom,(ih-ih/zoom)*(on/{max(1, n_fr - 1):.1f})))'"

        # Apply color/sharpen ONCE to the static image BEFORE zoompan (240x less filter CPU vs per-frame!)
        pre_fx = "eq=contrast=1.06:saturation=1.10"
        post_fx = "vignette=PI/5"
        if is_motion_comic:
            # Motion-Comic Panel FX: crisp ink-line unsharp & punchy color baked once pre-zoompan + sharp border!
            b_outer = max(10, int(min(w, h) * 0.015))
            b_inner_off = b_outer + 3
            comic_prof = get_comic_style_profile(cinema_preset, niche)
            accent_box_hex = comic_prof.get("border_hex", "0xF59E0B")
            pre_fx = "unsharp=5:5:0.85:5:5:0.0,eq=contrast=1.12:saturation=1.22"
            post_fx = (
                "vignette=PI/5,"
                f"drawbox=x=0:y=0:w={w}:h={h}:color=0x090D16@1.0:t={b_outer},"
                f"drawbox=x={b_inner_off}:y={b_inner_off}:w={w - b_inner_off * 2}:h={h - b_inner_off * 2}:color={accent_box_hex}@0.90:t=3"
            )
        elif style == "cartoon_2d_full_bleed":
            # Clean full-bleed 2D cartoon fallback (crisp ink sharpening + rich color, ZERO panel border!)
            pre_fx = "unsharp=5:5:0.75:5:5:0.0,eq=contrast=1.08:saturation=1.14"
            post_fx = "vignette=PI/6"
        elif style == "dramatic_zoom_fx":
            pre_fx = "eq=contrast=1.09:saturation=1.14"
            post_fx = "noise=alls=3:allf=t+u,vignette=PI/4"

        vf = (
            f"{pre_scale},{pre_fx},zoompan={zp}:d={n_fr}:s={w}x{h}:fps={fps},"
            f"{post_fx},fade=t=in:st=0:d={fade_d:.3f},fade=t=out:st={fade_out_st:.3f}:d={fade_d:.3f},"
            f"setsar=1,setpts=PTS-STARTPTS,fps={fps},format=yuv420p"
        )
        cmd = [
            ffmpeg_exe, "-y", "-i", str(image_path),
            "-vf", vf,
        ]

    cmd.extend([
        "-r", str(fps),
        "-frames:v", str(n_fr),
        "-video_track_timescale", "24000",
        "-bf", "0", "-g", str(fps),
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "21",
        *_LOW_RAM_X264_ARGS,
        str(output_mp4),
    ])
    with _FFMPEG_ENCODE_LOCK:
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def _generate_ai_scene_visual(
    scene: SceneClipSpec,
    output_mp4: Path,
    *,
    topic: str,
    niche: str,
    duration_sec: float,
    exact_frames: Optional[int] = None,
    aspect_ratio: str,
    render_quality: str,
    force_ai_cinema: bool = True,
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
    foley_out_wav: Optional[Path] = None,
    character_anchor_bytes: Optional[bytes] = None,
    character_bible: str = "",
    use_character_anchor: bool = False,
    cast_reference_items: Optional[List[Dict[str, Any]]] = None,
    approved_keyframe_path: Optional[Path] = None,
    image_animation_style: str = "cinematic_ken_burns_fx",
    nano_banana_tier: str = "highest",
    flow_mcp_url: str = "",
    project_id: str = "",
    cost_limit_usd: Optional[float] = None,
    database: Optional[OmniDatabase] = None,
    config: OmniStudioConfig,
) -> Tuple[Path, str]:
    """
    Produces a single scene's visual MP4 clip locked to EXACTLY `exact_frames` frames (0.000ms drift!)
    with True First-Frame Image-to-Video (I2V) from verified keyframes, Character Identity Reference Lock,
    hard Daily Budget Guard before every paid API call, cost-optimized 6s–7s Omni video duration,
    vocal-notched native Foley extraction, ZERO cameras & ZERO foreign glyphs.
    """
    import time as _time
    from worker import BudgetLimitExceededError

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    w, h = (1920, 1080) if aspect_ratio == "16:9" else (1080, 1920)
    fps = config.fps
    n_frames = int(exact_frames) if (exact_frames and exact_frames > 0) else max(fps * 3, int(round(max(2.5, float(duration_sec)) * fps)))
    dur = n_frames / float(fps)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)

    # Match generated clip duration (`6s`/`7s` for cost-locked Omni video) so prompt text never contradicts response_format!
    prompt_dur = (6.0 if dur <= 9.5 else 7.0) if render_quality == "full_omni_video" else dur
    safe_prompt = build_cinematic_video_prompt(
        scene.visual_prompt_veo_omni,
        niche=niche,
        cinema_preset=cinema_preset,
        camera_cue=scene.camera_and_lighting_cue,
        sfx_cue=scene.sfx_cue,
        aspect_ratio=aspect_ratio,
        duration_sec=prompt_dur,
        scene_index=scene.scene_index,
    )
    has_char_ref = bool(use_character_anchor and character_anchor_bytes)
    clean_bible = (character_bible or "").strip()
    char_note = f" Character specification: {clean_bible}." if clean_bible else ""
    approved_kf_bytes: Optional[bytes] = (
        approved_keyframe_path.read_bytes()
        if (approved_keyframe_path is not None and approved_keyframe_path.exists() and approved_keyframe_path.stat().st_size > 16384)
        else None
    )

    # 1. Custom User / Three.js 3D Asset Override (Three.js / Google Flow / User Upload -> $0 AI cost!)
    if scene.custom_asset_path and Path(scene.custom_asset_path).exists():
        custom_p = Path(scene.custom_asset_path)
        if custom_p.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm"):
            if foley_out_wav is not None:
                extract_native_video_foley(custom_p, foley_out_wav, target_duration_sec=dur)
            _normalize_video_clip_exact(custom_p, output_mp4, w=w, h=h, fps=fps, exact_frames=n_frames)
            if custom_p.name.endswith("_threejs.mp4"):
                src_tag = "threejs_3d_engine"
            elif "_flow" in custom_p.name:
                src_tag = "flow_hero_video"
            else:
                src_tag = "custom_uploaded_video"
            return output_mp4, src_tag
        else:
            _animate_still_image_cinematic(
                custom_p,
                output_mp4,
                w=w,
                h=h,
                fps=fps,
                n_frames=n_frames,
                scene_index=scene.scene_index,
                animation_style=image_animation_style,
                cinema_preset=cinema_preset,
                niche=niche,
            )
            return output_mp4, f"custom_animated_image({image_animation_style})"

    # 2. Procedural Motion Graphics (ONLY if explicitly opted in AND `force_ai_cinema=False`)
    if (
        not force_ai_cinema
        and scene.asset_mode == "motion_graphics"
        and scene.motion_graphic_type
        and scene.motion_graphic_type != "none"
    ):
        mg_raw = output_mp4.with_suffix(".mg_raw.mp4")
        render_motion_graphic_clip(
            mg_raw,
            graphic_type=scene.motion_graphic_type,
            title=scene.chapter_label or topic,
            callout=scene.on_screen_callout or scene.voiceover_text[:72],
            niche=niche,
            duration_sec=dur,
            payload=scene.motion_graphic_payload,
            aspect_ratio=aspect_ratio,
            fps=fps,
        )
        _normalize_video_clip_exact(mg_raw, output_mp4, w=w, h=h, fps=fps, exact_frames=n_frames)
        mg_raw.unlink(missing_ok=True)
        return output_mp4, f"procedural_{scene.motion_graphic_type}"

    # 3. Full-Motion AI Video Stack: True First-Frame Image-to-Video (I2V) -> Character R2V -> Veo 3.1 I2V Backup
    if render_quality == "full_omni_video" and config.has_valid_gemini_key:
        # Hard Daily Budget Check BEFORE calling video generation API (~$0.46)
        _check_daily_budget_or_raise(0.46, cost_limit_usd=cost_limit_usd, database=database)

        v_creds, v_proj = get_vertex_adc_credentials()
        omni_dur = 6 if dur <= 9.5 else 7
        omni_resp_fmt = {
            "type": "video",
            "aspect_ratio": aspect_ratio,
            "resolution": "720p",
            "duration": f"{omni_dur}s",
        }

        # 3A. Primary: Gemini Omni 1.2 Flash (Prefers Verified First-Frame I2V when approved keyframe exists!)
        omni_model = resolve_current_model(VIDEO_OMNI_MODEL, "gemini-omni-1.2-flash")
        use_i2v_this_call = approved_kf_bytes is not None
        use_r2v_this_call = (not use_i2v_this_call) and has_char_ref
        for attempt in range(1, 3):
            try:
                client = get_genai_client(config.gemini_api_key, location="global")
                if use_i2v_this_call and approved_kf_bytes:
                    kf_b64 = base64.b64encode(approved_kf_bytes).decode("ascii")
                    omni_i2v_prompt = (
                        f"Use this image as the starting frame. Smoothly animate this exact verified scene as a continuous "
                        f"{omni_dur}-second theatrical shot with natural lifelike motion (gentle breeze, drifting atmospheric "
                        f"dust or incense, flickering firelight, subtle organic character expression, and smooth gliding perspective). "
                        f"Strictly preserve every person's exact face, clothing, animal anatomy, and authentic environment shown in "
                        f"the starting frame with ZERO object mutations, ZERO morphing faces, and ZERO cameras or modern gear.\n\n"
                        f"{safe_prompt}"
                    )
                    omni_input: Any = [
                        {"type": "image", "data": kf_b64, "mime_type": "image/png"},
                        {"type": "text", "text": omni_i2v_prompt},
                    ]
                elif use_r2v_this_call and character_anchor_bytes:
                    anchor_b64 = base64.b64encode(character_anchor_bytes).decode("ascii")
                    omni_ref_prompt = (
                        "CHARACTER IDENTITY LOCK (CRITICAL): Use the provided reference image strictly as the "
                        "exact character identity reference — preserve the EXACT SAME person's face, facial "
                        "structure, eyes, age, hair, facial hair, forehead markings/tilak, and costume colors "
                        "throughout the entire shot. Do NOT use the neutral studio backdrop from the reference "
                        "image as a starting frame; place this exact person naturally inside the cinematic "
                        f"scene described below.{char_note}\n\n{safe_prompt}"
                    )
                    omni_input = [
                        {"type": "image", "data": anchor_b64, "mime_type": "image/png"},
                        {"type": "text", "text": omni_ref_prompt},
                    ]
                else:
                    omni_input = (
                        f"CHARACTER APPEARANCE LOCK:{char_note} {safe_prompt}"
                        if (use_character_anchor and char_note)
                        else safe_prompt
                    )

                interaction = client.interactions.create(
                    model=omni_model,
                    input=omni_input,
                    response_format=omni_resp_fmt,
                )
                out_vid = getattr(interaction, "output_video", None)
                raw_vid: Optional[bytes] = None
                if out_vid and getattr(out_vid, "data", None):
                    raw_vid = base64.b64decode(out_vid.data) if isinstance(out_vid.data, str) else bytes(out_vid.data)
                elif out_vid and getattr(out_vid, "uri", None):
                    raw_vid = bytes(client.files.download(file=out_vid.uri))
                if raw_vid and len(raw_vid) > 16384:
                    _record_paid_api_spend(
                        project_id,
                        "omni_i2v_video" if use_i2v_this_call else "omni_video",
                        0.46,
                        model=omni_model,
                        database=database,
                    )
                    raw_tmp = output_mp4.with_suffix(".omni_raw.mp4")
                    raw_tmp.write_bytes(raw_vid)
                    if foley_out_wav is not None:
                        extract_native_video_foley(raw_tmp, foley_out_wav, target_duration_sec=dur)
                    _normalize_video_clip_exact(raw_tmp, output_mp4, w=w, h=h, fps=fps, exact_frames=n_frames)
                    raw_tmp.unlink(missing_ok=True)
                    mode_tag = ",i2v_verified" if use_i2v_this_call else (",ref_lock" if use_r2v_this_call else "")
                    return output_mp4, f"gemini_omni({omni_model}{mode_tag})"
            except BudgetLimitExceededError:
                raise
            except Exception as exc:
                err_low = str(exc).lower()
                if any(tok in err_low for tok in ("429", "resource_exhausted", "503", "timeout")) and attempt < 2:
                    _time.sleep(4.0 * attempt)
                    continue
                if (use_i2v_this_call or use_r2v_this_call) and attempt < 2:
                    logger.info("Scene %d Omni multimodal retry as text-locked (%s).", scene.scene_index, exc)
                    use_i2v_this_call = False
                    use_r2v_this_call = False
                    continue
                logger.info("Scene %d Omni 1.2 Flash skipped (%s); trying Vertex Veo 3.1.", scene.scene_index, exc)
                break

        # 3B. Secondary Full-Motion Video: Vertex AI `veo-3.1-generate-001` (supports native I2V image input + negative_prompt!)
        if v_creds is not None and v_proj:
            veo_prompt = (
                f"CHARACTER APPEARANCE LOCK:{char_note} {safe_prompt}"
                if (use_character_anchor and char_note)
                else safe_prompt
            )
            for attempt in range(1, 3):
                try:
                    v_us = get_genai_client(config.gemini_api_key, location="us-central1")
                    veo_dur = 6
                    veo_source = (
                        genai_types.GenerateVideosSource(
                            prompt=veo_prompt,
                            image=genai_types.Image(image_bytes=approved_kf_bytes, mime_type="image/png"),
                        )
                        if approved_kf_bytes
                        else genai_types.GenerateVideosSource(prompt=veo_prompt)
                    )
                    op = v_us.models.generate_videos(
                        model=VERTEX_VEO_MODEL,
                        source=veo_source,
                        config=genai_types.GenerateVideosConfig(
                            aspect_ratio=aspect_ratio,
                            duration_seconds=veo_dur,
                            negative_prompt=VEO_STRICT_NEGATIVE_PROMPT,
                        ),
                    )
                    deadline = _time.time() + 180.0
                    while not getattr(op, "done", False) and _time.time() < deadline:
                        _time.sleep(6.0)
                        op = v_us.operations.get(op)
                    gen_vids = getattr(getattr(op, "response", None), "generated_videos", None) or []
                    if gen_vids and getattr(gen_vids[0], "video", None) and getattr(gen_vids[0].video, "video_bytes", None):
                        _record_paid_api_spend(project_id, "veo_i2v_video" if approved_kf_bytes else "veo_video", 0.46, model=VERTEX_VEO_MODEL, database=database)
                        raw_tmp = output_mp4.with_suffix(".veo_raw.mp4")
                        raw_tmp.write_bytes(gen_vids[0].video.video_bytes)
                        if foley_out_wav is not None:
                            extract_native_video_foley(raw_tmp, foley_out_wav, target_duration_sec=dur)
                        _normalize_video_clip_exact(raw_tmp, output_mp4, w=w, h=h, fps=fps, exact_frames=n_frames)
                        raw_tmp.unlink(missing_ok=True)
                        return output_mp4, f"vertex_veo({VERTEX_VEO_MODEL}{',i2v' if approved_kf_bytes else ''})"
                except BudgetLimitExceededError:
                    raise
                except Exception as exc:
                    err_low = str(exc).lower()
                    if any(tok in err_low for tok in ("429", "resource_exhausted", "quota", "503")) and attempt < 2:
                        _time.sleep(8.0 * attempt)
                        continue
                    logger.info("Scene %d Vertex Veo 3.1 skipped (%s); falling back to AI keyframe.", scene.scene_index, exc)
                    break

    # 4. Photorealistic AI Keyframe Visual (REUSES user-approved preview frame at $0.00 extra cost if genuinely AI!)
    frame_png = output_mp4.with_suffix(".png")
    source_tag = "python_studio_plate"
    is_draft_mode = (render_quality == "fast_studio_preview")
    if (
        approved_kf_bytes is not None
        and approved_keyframe_path is not None
        and (is_draft_mode or not is_python_fallback_plate(approved_keyframe_path))
    ):
        frame_png = approved_keyframe_path
        source_tag = "verified_keyframe(reused)"
    elif render_quality in ("full_omni_video", "ai_keyframes_kenburns", "hybrid_cinema"):
        frame_png, source_tag = generate_scene_keyframe_image(
            scene,
            frame_png,
            topic=topic,
            niche=niche,
            aspect_ratio=aspect_ratio,
            cinema_preset=cinema_preset,
            character_anchor_bytes=character_anchor_bytes,
            character_bible=character_bible,
            use_character_anchor=use_character_anchor,
            cast_reference_items=cast_reference_items,
            project_id=project_id,
            cost_limit_usd=cost_limit_usd,
            allow_fallback_plate=False,
            nano_banana_tier=nano_banana_tier,
            flow_mcp_url=flow_mcp_url,
            config=config,
            database=database,
        )

    if not frame_png.exists():
        if is_draft_mode:
            _render_kinetic_cinematic_plate(frame_png, scene=scene, topic=topic, niche=niche, size=(w, h))
        elif render_quality == "zero_cost_studio":
            raise RuntimeError(
                f"Scene {scene.scene_index:02d} has no attached visual yet — generate scene clips/images first "
                f"(using 0-Credit Flow Nano Banana Images, 2D/3D Code Motion Studio, or 0-Cost Stock Footage) before assembling."
            )
        else:
            raise RuntimeError(
                f"Scene {scene.scene_index:02d} has no real AI visual — refusing to silently burn a Python placeholder plate into the final video."
            )

    # Animate smooth broadcast Ken-Burns + FX locked to EXACT `n_frames` (zero drift, zero B-frame bleed!)
    _animate_still_image_cinematic(
        frame_png,
        output_mp4,
        w=w,
        h=h,
        fps=fps,
        n_frames=n_frames,
        scene_index=scene.scene_index,
        animation_style=image_animation_style,
        cinema_preset=cinema_preset,
        niche=niche,
    )
    return output_mp4, source_tag


def _ffmpeg_ass_filter_escape(ass_path: Path) -> str:
    """Safely escapes Windows drive letters and backslashes for FFmpeg's `ass=` filter."""
    posix = ass_path.resolve().as_posix()
    return posix.replace(":", "\\:").replace("'", "\\'")


def _create_circular_host_pip_png(
    portrait_path: Path,
    output_png: Path,
    *,
    diameter: int = 230,
    accent_rgb: Tuple[int, int, int] = (0, 229, 255),
) -> Optional[Path]:
    """Creates a clean glowing circular host presenter badge PNG for optional video PIP overlay."""
    if not portrait_path.exists():
        return None
    pad = 16
    size = diameter + pad * 2
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Outer glowing ring
    draw.ellipse([4, 4, size - 4, size - 4], fill=(*accent_rgb, 65), outline=(*accent_rgb, 245), width=6)

    # Circular cropped portrait
    src = Image.open(portrait_path).convert("RGBA")
    side = min(src.width, src.height)
    left = (src.width - side) // 2
    top = max(0, int((src.height - side) * 0.15))
    cropped = src.crop((left, top, left + side, top + side)).resize((diameter, diameter), Image.Resampling.LANCZOS)

    mask = Image.new("L", (diameter, diameter), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, diameter, diameter], fill=255)
    canvas.paste(cropped, (pad, pad), mask)

    output_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_png, format="PNG")
    return output_png


def _overlay_host_pip_on_clip(
    input_mp4: Path,
    pip_png: Path,
    output_mp4: Path,
    *,
    fps: int = 24,
    exact_frames: Optional[int] = None,
) -> Path:
    """Overlays the optional circular host PIP cleanly while preserving exact frame count & closed GOP."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [
        ffmpeg_exe, "-y",
        "-i", str(input_mp4),
        "-i", str(pip_png),
        "-filter_complex", f"[0:v][1:v]overlay=44:H-h-180,setpts=PTS-STARTPTS,fps={fps},format=yuv420p[outv]",
        "-map", "[outv]",
        "-r", str(fps),
        "-video_track_timescale", "24000",
        "-bf", "0", "-g", str(fps),
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-an",
        "-c:v", "libx264", "-preset", "superfast", "-crf", "20",
        *_LOW_RAM_X264_ARGS,
    ]
    if exact_frames and exact_frames > 0:
        cmd.extend(["-frames:v", str(exact_frames)])
    cmd.append(str(output_mp4))
    with _FFMPEG_ENCODE_LOCK:
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return output_mp4


def _ensure_concat_safe_clip(clip_path: Path, out_path: Path, *, fps: int = 24, width: int = 1920, height: int = 1080) -> Path:
    """
    Guarantees a clip (such as a cached/custom channel intro) matches scene clips' exact concat-demuxer
    stream params (`video_track_timescale=24000`, `-bf 0`, closed GOP `-g fps`, `setsar=1`, `bt709`, `yuv420p`)
    so FFmpeg's concat demuxer never collapses or freezes on a faded frame!
    """
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    try:
        probe = subprocess.run([ffmpeg_exe, "-i", str(clip_path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        err = probe.stderr or ""
        if "24k tbn" in err and "bt709" in err and "yuv420p" in err and "SAR 1:1" in err:
            return clip_path
    except Exception:
        pass
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with _FFMPEG_ENCODE_LOCK:
        subprocess.run(
            [
                ffmpeg_exe, "-y", "-i", str(clip_path),
                "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,setpts=PTS-STARTPTS,fps={fps},format=yuv420p",
                "-r", str(fps),
                "-video_track_timescale", "24000",
                "-bf", "0", "-g", str(fps),
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                *_LOW_RAM_X264_ARGS,
                "-an",
                str(out_path),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    return out_path if (out_path.exists() and out_path.stat().st_size > 8192) else clip_path


def _mux_continuous_audio_and_burn_ass(
    concat_txt_or_video: Path,
    continuous_master_wav: Path,
    ass_path: Optional[Path],
    output_mp4: Path,
    *,
    fps: int = 24,
    is_concat_list: bool = True,
    burn_subtitles: bool = True,
    flash_cut_times: Optional[List[float]] = None,
    width: int = 1920,
    height: int = 1080,
) -> Path:
    """
    Single-pass frame-exact broadcast stitch & mux (ZERO `-c:v copy` overlap or drift!):
    - Decodes the frame-locked concat list directly into ONE continuous CFR `fps` H.264 stream
    - Optionally composites fast C-level warm-white flash bloom transitions across `flash_cut_times`
    - Optionally burns word-level active-highlight `.ass` subtitles
    - Muxes ONE continuous 44.1kHz STEREO AAC-LC (`192k`) audio stream with `-movflags +faststart`.
    """
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    ass_filter = ""
    if burn_subtitles and ass_path is not None and Path(ass_path).exists():
        escaped_ass = _ffmpeg_ass_filter_escape(ass_path)
        fonts_dir = Path("assets/fonts")
        ass_filter = (
            f"ass='{escaped_ass}':fontsdir='{_ffmpeg_ass_filter_escape(fonts_dir)}'"
            if fonts_dir.exists()
            else f"ass='{escaped_ass}'"
        )

    valid_cuts = [float(tc) for tc in (flash_cut_times or []) if float(tc) > 0.2]
    if valid_cuts:
        fl_pre, fl_post = 0.14, 0.24
        fl_dur = fl_pre + fl_post
        fc_parts: List[str] = [f"[0:v]fps={fps},format=yuv420p[vbase]"]
        splits = "".join(f"[flr{i}]" for i in range(len(valid_cuts)))
        fc_parts.append(
            f"color=c=0xFFF9EC:s={width}x{height}:r={fps}:d={fl_dur:.4f},format=rgba,"
            f"fade=t=in:st=0:d={fl_pre:.4f}:alpha=1,"
            f"fade=t=out:st={fl_pre:.4f}:d={fl_post:.4f}:alpha=1,"
            + (f"split={len(valid_cuts)}{splits}" if len(valid_cuts) > 1 else "null[flr0]")
        )
        cur_v = "vbase"
        for i, tc in enumerate(valid_cuts):
            ts = max(0.0, tc - fl_pre)
            nxt = f"vf{i}"
            fc_parts.append(f"[flr{i}]setpts=PTS+{ts:.4f}/TB[fl{i}]")
            fc_parts.append(f"[{cur_v}][fl{i}]overlay=0:0:eof_action=pass:enable='between(t,{ts:.4f},{ts + fl_dur:.4f})'[{nxt}]")
            cur_v = nxt
        if ass_filter:
            fc_parts.append(f"[{cur_v}]{ass_filter},format=yuv420p[vout]")
        else:
            fc_parts.append(f"[{cur_v}]format=yuv420p[vout]")
        vid_filter_args = ["-filter_complex", ";".join(fc_parts), "-map", "[vout]", "-map", "1:a:0"]
        vid_filter_noass_args = ["-vf", f"fps={fps},format=yuv420p", "-map", "0:v:0", "-map", "1:a:0"]
    else:
        vf_str = f"fps={fps},{ass_filter},format=yuv420p" if ass_filter else f"fps={fps},format=yuv420p"
        vid_filter_args = ["-map", "0:v:0", "-map", "1:a:0", "-vf", vf_str]
        vid_filter_noass_args = ["-map", "0:v:0", "-map", "1:a:0", "-vf", f"fps={fps},format=yuv420p"]

    vid_in_args = (
        ["-f", "concat", "-safe", "0", "-i", str(concat_txt_or_video)]
        if is_concat_list
        else ["-i", str(concat_txt_or_video)]
    )
    try:
        with _FFMPEG_ENCODE_LOCK:
            subprocess.run(
                [
                    ffmpeg_exe, "-y",
                    *vid_in_args,
                    "-i", str(continuous_master_wav),
                    *vid_filter_args,
                    "-r", str(fps),
                    "-c:v", "libx264", "-preset", "superfast", "-crf", "21", "-pix_fmt", "yuv420p",
                    *_LOW_RAM_X264_ARGS,
                    "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                    "-max_muxing_queue_size", "512",
                    "-movflags", "+faststart",
                    "-shortest",
                    str(output_mp4),
                ],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        if output_mp4.exists() and output_mp4.stat().st_size > 4096:
            return output_mp4
    except subprocess.CalledProcessError as exc:
        err_tail = (exc.stderr or b"").decode("utf-8", errors="ignore")[-320:]
        logger.warning("FFmpeg ASS/flash burn pass failed (%s); stitching clean CFR video + stereo audio.", err_tail)
    except Exception as exc:
        logger.warning("FFmpeg ASS/flash burn pass failed (%s); stitching clean CFR video + stereo audio.", exc)

    # Guaranteed FFmpeg 4.x-9.x compatible fallback WITH clean CFR re-encode & full 44.1kHz stereo audio
    with _FFMPEG_ENCODE_LOCK:
        res = subprocess.run(
            [
                ffmpeg_exe, "-y",
                *vid_in_args,
                "-i", str(continuous_master_wav),
                *vid_filter_noass_args,
                "-r", str(fps),
                "-c:v", "libx264", "-preset", "superfast", "-crf", "21", "-pix_fmt", "yuv420p",
                *_LOW_RAM_X264_ARGS,
                "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                "-max_muxing_queue_size", "512",
                "-movflags", "+faststart",
                "-shortest",
                str(output_mp4),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    if res.returncode != 0:
        err_msg = (res.stderr or b"").decode("utf-8", errors="ignore")[-450:]
        raise RuntimeError(f"FFmpeg final stitch failed (exit {res.returncode}): {err_msg}")
    return output_mp4


def select_hybrid_hero_scene_indices(scenes: List[SceneClipSpec]) -> set:
    """
    Selects the high-impact Hero scenes (~25% of scenes) for full-motion AI video (`gemini-omni-1.2-flash`)
    in `hybrid_cinema` mode while rendering supporting scenes with ultra-crisp AI cinema visuals + 24fps motion
    (~70% cheaper than rendering every single scene with Omni video!).
    Always prioritizes: Opening Hook (first 2 scenes), Climax Reveal (first 2 scenes), Final Outro,
    plus evenly spaced body hero shots every 5th scene.
    """
    if not scenes:
        return set()
    hero: set = set()
    hooks = [s.scene_index for s in scenes if s.beat_phase == "Visual_Hook_0_45s"]
    climaxes = [s.scene_index for s in scenes if s.beat_phase == "Climax_Aha"]
    hero.update(hooks[:2] if hooks else [scenes[0].scene_index])
    hero.update(climaxes[:2])
    hero.add(scenes[-1].scene_index)
    # Sprinkle full-motion hero shots roughly every 5 scenes across the middle body
    for idx, sc in enumerate(scenes):
        if idx > 0 and idx % 5 == 0:
            hero.add(sc.scene_index)
    return hero


def estimate_render_cost_usd(
    scenes: List[SceneClipSpec],
    render_quality: str,
    *,
    cached_scene_count: int = 0,
    use_fast_tts: bool = False,
    approved_keyframe_indices: Optional[set] = None,
    animate_scene_indices: Optional[set] = None,
) -> Dict[str, Any]:
    """
    Computes a transparent pre-render Vertex AI credit estimate (USD) before the user clicks Generate:
    - Custom/Google Flow uploaded clips (`asset_mode == 'custom_upload'` with file attached): $0.00!
    - Already-verified 2D preview keyframes (`approved_keyframe_indices`): $0.00 extra when reused for motion visuals!
    - `gemini-omni-1.2-flash` I2V (720p cost-locked 6s-7s clip): ~$0.46/scene (~35% cheaper than 10s default!)
    - `gemini-3-pro-image` cinema keyframe + 24fps motion: ~$0.05/scene
    - Voiceover + Thumbnail + Character Reference Portrait ($0.04 if not yet created) + Lyria-002 music: ~$0.26 (or ~$0.10 quick voice)
    """
    total = len(scenes)
    approved_kfs = approved_keyframe_indices or set()
    custom_scenes = [
        s for s in scenes
        if s.asset_mode == "custom_upload" and bool((s.custom_asset_path or "").strip())
    ]
    custom_cnt = len(custom_scenes)
    ai_eligible_scenes = [
        s for s in scenes
        if not (s.asset_mode == "custom_upload" and bool((s.custom_asset_path or "").strip()))
    ]
    remaining = max(0, len(ai_eligible_scenes) - max(0, int(cached_scene_count)))
    omni_clip_usd = 0.46
    kf_clip_usd = 0.05
    missing_kf_count = sum(1 for s in ai_eligible_scenes if s.scene_index not in approved_kfs)
    preview_frames_usd = round((missing_kf_count * kf_clip_usd) + (0.04 if (missing_kf_count > 0 and not approved_kfs) else 0.0), 2)
    anchor_usd = (
        0.04
        if (remaining > 0 and not approved_kfs and render_quality not in ("fast_studio_preview", "zero_cost_studio"))
        else 0.0
    )
    base_overhead = (0.06 if use_fast_tts else 0.22) + anchor_usd
    full_motion_ref = round(len(ai_eligible_scenes) * omni_clip_usd + (0.06 if use_fast_tts else 0.22) + (0.04 if ai_eligible_scenes else 0.0), 2)

    if render_quality == "zero_cost_studio":
        return {
            "total_usd": 0.0,
            "video_scenes": 0,
            "keyframe_scenes": 0,
            "reused_keyframes": 0,
            "custom_scenes": custom_cnt,
            "reused_scenes": max(0, len(ai_eligible_scenes) - remaining),
            "preview_frames_usd": 0.0,
            "full_motion_usd": full_motion_ref,
        }

    if remaining == 0:
        return {
            "total_usd": round(base_overhead, 2),
            "video_scenes": 0,
            "keyframe_scenes": 0,
            "reused_keyframes": 0,
            "custom_scenes": custom_cnt,
            "reused_scenes": total - custom_cnt,
            "preview_frames_usd": preview_frames_usd,
            "full_motion_usd": full_motion_ref,
        }

    if render_quality == "fast_studio_preview":
        return {
            "total_usd": 0.0,
            "video_scenes": 0,
            "keyframe_scenes": 0,
            "reused_keyframes": 0,
            "custom_scenes": custom_cnt,
            "reused_scenes": max(0, len(ai_eligible_scenes) - remaining),
            "preview_frames_usd": 0.0,
            "full_motion_usd": full_motion_ref,
        }

    # Resolve exact set of scenes slated for I2V full-motion video vs 2D keyframe motion
    if animate_scene_indices is not None:
        anim_ids = {s.scene_index for s in ai_eligible_scenes if s.scene_index in animate_scene_indices}
    elif render_quality == "ai_keyframes_kenburns":
        anim_ids = set()
    elif render_quality == "hybrid_cinema":
        hero_ids = select_hybrid_hero_scene_indices(scenes)
        anim_ids = {s.scene_index for s in ai_eligible_scenes if s.scene_index in hero_ids}
    else:
        anim_ids = {s.scene_index for s in ai_eligible_scenes}

    non_anim_scenes = [s for s in ai_eligible_scenes if s.scene_index not in anim_ids]
    reused_kf_cnt = sum(1 for s in non_anim_scenes if s.scene_index in approved_kfs)
    new_kf_cnt = max(0, len(non_anim_scenes) - reused_kf_cnt)
    hero_cnt = min(remaining, len(anim_ids))
    # Cap new keyframes if some scenes are already cached
    new_kf_cnt = min(max(0, remaining - hero_cnt), new_kf_cnt)
    est = hero_cnt * omni_clip_usd + new_kf_cnt * kf_clip_usd + base_overhead
    return {
        "total_usd": round(est, 2),
        "video_scenes": hero_cnt,
        "keyframe_scenes": new_kf_cnt,
        "reused_keyframes": reused_kf_cnt,
        "custom_scenes": custom_cnt,
        "reused_scenes": max(0, len(ai_eligible_scenes) - remaining),
        "preview_frames_usd": preview_frames_usd,
        "full_motion_usd": full_motion_ref,
    }


def _resolve_short_hook_script(
    agent1: Agent1Output,
    agent2: Agent2Output,
    config: OmniStudioConfig,
    *,
    allow_llm: bool = True,
) -> str:
    """
    Produces a high-retention 26–38 word (11–18s) curiosity/fear/shock cliffhanger hook script
    tailored to the video's topic and language to drive Shorts viewers directly to the full video!
    """
    existing = (agent1.short_hook_script or "").strip()
    if len(existing.split()) >= 14:
        return existing

    lang_low = (agent1.language_tone or "").lower()
    is_hinglish = "hinglish" in lang_low
    is_hindi = "hindi" in lang_low and not is_hinglish

    if allow_llm and config.has_valid_gemini_key:
        try:
            client = get_genai_client(config.gemini_api_key, location="global")
            if not is_hindi and not is_hinglish:
                prompt = (
                    f"Write ONE high-retention 45-second YouTube Shorts '80%-Payoff' Bridge Script (strictly 95 to 122 words, "
                    f"~42 to 50 seconds spoken aloud) in natural conversational {agent1.language_tone} for '{agent1.topic}'.\n"
                    f"Story hook context: {agent1.hook_script_0_45s[:300]}\n"
                    f"Core breakthrough context: {agent1.climax_misconception_aha[:320]}\n\n"
                    f"RULES:\n"
                    f"- 0-7s: Open immediately with a surprising everyday paradox or question.\n"
                    f"- 7-38s: Deliver ONE complete, crystal-clear plain-English 'aha!' answer (80% payoff, Grade 6-8 clarity, zero formulas/jargon) so viewers feel genuinely rewarded and subscribe.\n"
                    f"- 38-46s: Open ONE deeper second-order twist and end with: 'Tap the full breakdown linked right above the title to see the rest.'\n"
                    f"- Use natural contractions ('here\\'s', 'doesn\\'t', 'you\\'d') and flowing human sentences.\n"
                    f"- Return ONLY the plain spoken narration text (no quotes, no labels, no markdown)."
                )
                min_wc, max_wc = 60, 145
            else:
                prompt = (
                    f"Write ONE razor-sharp, scroll-stopping YouTube Shorts narration hook (strictly 26 to 36 words, "
                    f"~12 to 17 seconds spoken aloud) in {agent1.language_tone} for the video '{agent1.topic}'.\n"
                    f"Story hook context: {agent1.hook_script_0_45s[:220]}\n"
                    f"Climax twist context: {agent1.climax_misconception_aha[:220]}\n\n"
                    f"RULES:\n"
                    f"- Open immediately with a provocative question, hidden fear, shocking warning, or intense mystery.\n"
                    f"- Do NOT reveal the final answer — create a powerful cliffhanger.\n"
                    f"- End with a crisp 1-line CTA telling viewers to tap the full video linked right above the Short title (NEVER say 'link in description' — YouTube disables clickable links in Shorts descriptions).\n"
                    f"- Return ONLY the plain spoken narration text (no quotes, no labels, no stage directions, no markdown)."
                )
                min_wc, max_wc = 14, 52
            inter = call_interaction_with_fallback(
                client,
                models=[FRONTIER_LLM_MODEL],
                max_retries=1,
                input=prompt,
            )
            raw = (getattr(inter, "output_text", None) or "").strip().strip('"').strip("'")
            if min_wc <= len(raw.split()) <= max_wc:
                return raw
        except ModelUnavailableError:
            raise
        except Exception as exc:
            logger.info("Auto Short hook generation fell back to template: %s", exc)

    if is_hinglish:
        return (
            f"Ek second ruko! Kya aapko pata hai ki {agent1.topic} ke peeche ek aisa shocking sach chhupa hai "
            f"jo 99% log miss kar dete hain? Asli raaz jaankar aap chaunk jaoge — "
            f"poora video dekhne ke liye neeche title ke theek upar diye gaye video link par abhi tap karo!"
        )
    if is_hindi:
        return (
            f"एक सेकंड रुकिए! क्या आप जानते हैं कि {agent1.topic} के पीछे एक ऐसा चौंकाने वाला रहस्य छिपा है "
            f"जिसे 99% लोग आज तक नहीं जानते? सच्चाई जानकर आपके होश उड़ जाएंगे — "
            f"पूरा वीडियो देखने के लिए नीचे टाइटल के ठीक ऊपर दिए गए पूरे वीडियो पर अभी टैप करें!"
        )
    return (
        f"Stop scrolling! Almost everyone misses the shocking hidden truth behind {agent1.topic} — "
        f"and what really happened will give you chills. Don't stay in the dark: "
        f"tap the full video linked right above the title!"
    )


def _fit_wav_to_max_duration(src_wav: Path, dst_wav: Path, *, max_sec: float = 19.2) -> Tuple[Path, float]:
    """
    If a synthesized Shorts hook voiceover slightly exceeds `max_sec` (e.g. 21s–25s), gently accelerates
    tempo (<=1.4x, pitch-preserving FFmpeg `atempo`) and caps strictly below 20s so the Short ALWAYS stays
    inside the crisp 10s–20s window!
    """
    import wave as _wave

    with _wave.open(str(src_wav), "rb") as wf:
        raw_dur = wf.getnframes() / float(wf.getframerate() or 24000)

    if raw_dur <= max_sec:
        return src_wav, raw_dur

    tempo = min(1.42, max(1.02, raw_dur / (max_sec - 0.35)))
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [
            ffmpeg_exe, "-y",
            "-i", str(src_wav),
            "-af", f"atempo={tempo:.4f},atrim=0:{max_sec:.3f}",
            "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
            str(dst_wav),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    with _wave.open(str(dst_wav), "rb") as wf:
        new_dur = wf.getnframes() / float(wf.getframerate() or 24000)
    return dst_wav, new_dur


def run_agent3_media_pipeline(
    project_id: str,
    agent1: Agent1Output,
    agent2: Agent2Output,
    *,
    render_quality: str = "full_omni_video",
    force_ai_cinema: bool = True,
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
    bgm_preset: str = DEFAULT_BGM_PRESET,
    custom_bgm_path: Optional[str] = None,
    bgm_duck_db: Optional[float] = None,
    native_foley_duck_db: Optional[float] = None,
    narrator_speed: Optional[float] = None,
    enable_foley_sfx: bool = True,
    burn_subtitles: bool = True,
    reuse_existing_clips: bool = False,
    include_avatar_in_thumbnail: bool = False,
    avatar_thumbnail_mode: str = "real_photo",
    include_avatar_in_video: bool = False,
    creator_side: str = "left",
    prefer_fast_local_tts: bool = False,
    use_ai_thumbnail: bool = True,
    animate_scene_indices: Optional[set] = None,
    cost_limit_usd: Optional[float] = None,
    sewn_master_video_path: Optional[str] = None,
    custom_short_video_paths: Optional[List[str]] = None,
    custom_thumbnail_16x9_path: Optional[str] = None,
    custom_thumbnail_9x16_path: Optional[str] = None,
    tts_engine_preference: str = "auto",
    use_lyria_bgm: Optional[bool] = None,
    reuse_channel_bgm_pool: bool = True,
    zero_cost_auto_stock_missing: bool = False,
    pexels_api_key: str = "",
    pixabay_api_key: str = "",
    flow_mcp_url: str = "",
    image_animation_style: str = "cinematic_ken_burns_fx",
    nano_banana_tier: str = "highest",
    series_lead_portrait_path: Optional[str] = None,
    series_cast_portraits: Optional[Dict[str, str]] = None,
    parallel_workers: int = 4,
    extra_shorts_count: int = 2,
    extra_short_duration_sec: float = 35.0,
    extra_shorts_framing: str = "auto",
    auto_render_threejs_missing: bool = False,
    threejs_style_id: Optional[str] = None,
    threejs_use_nanobanana_backdrops: bool = False,
    threejs_backdrop_reuse: str = "pairs",
    threejs_use_ai_director: Optional[bool] = None,
    threejs_generate_custom_js: Optional[bool] = None,
    threejs_show_callout: bool = False,
    enable_channel_intro: bool = True,
    enable_comic_dialogue_bubbles: bool = False,
    enable_subscribe_cta_overlay: bool = True,
    channel_title_override: str = "",
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Agent3Output:
    """
    Executes Agent 3 (Media Generator & Composer Agent) end-to-end with SQLite real-time job tracking.
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    is_zero_cost_mode = (render_quality == "zero_cost_studio")
    eff_tts_pref_norm = (tts_engine_preference or "auto").strip().lower()
    if eff_tts_pref_norm == "gemini_tts":
        prefer_fast_local_tts = False
    elif is_zero_cost_mode:
        prefer_fast_local_tts = True
    effective_use_lyria = (
        bool(use_lyria_bgm)
        if use_lyria_bgm is not None
        else (render_quality not in ("fast_studio_preview", "zero_cost_studio"))
    )
    slug = sanitize_slug(agent1.topic)
    proj_dir = cfg.projects_dir / f"{project_id}_{slug}"
    audio_dir = proj_dir / "audio"
    clips_16_dir = proj_dir / "clips_16x9"
    clips_9_dir = proj_dir / "clips_9x16"
    renders_dir = proj_dir / "renders"
    for d in (audio_dir, clips_16_dir, clips_9_dir, renders_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Clean stale per-scene intermediate renders/Foley on fresh renders; keep them when resuming a stitch!
    if not reuse_existing_clips:
        for stale_pat in ("scene_*_foley_*.wav", "scene_*_master.wav"):
            for fp in audio_dir.glob(stale_pat):
                fp.unlink(missing_ok=True)
        for fp in clips_16_dir.glob("scene_*_vis*.mp4"):
            fp.unlink(missing_ok=True)
    else:
        for fp in audio_dir.glob("scene_*_master.wav"):
            fp.unlink(missing_ok=True)
    for fp in clips_9_dir.glob("short_vid_*.mp4"):
        fp.unlink(missing_ok=True)

    scenes = agent2.scenes
    total_scenes = len(scenes)
    tutorial_video_mode = is_tutorial_video(agent1.niche, agent1.topic)
    is_short_only = getattr(agent1, "video_format", "long_and_short") == "short_only"
    eff_video_format = "short_only" if is_short_only else "long_and_short"
    target_ar = "9:16" if is_short_only else "16:9"
    target_w, target_h = (1080, 1920) if is_short_only else (1920, 1080)

    database.clear_project_jobs(project_id, job_type="media_stage")
    # Seed stage trackers so UI shows clean, readable progress immediately
    if is_short_only:
        stage_defs = [
            ("voiceover", "1. Voiceover Narration"),
            ("thumbnail", "2. Shorts Cover Thumbnail"),
            ("visuals_16x9", "3. Three.js 3D Vertical Scenes (9:16)" if tutorial_video_mode else "3. Vertical Cinema Scenes (9:16)"),
            ("bgm_mix", "4. Background Music & Sound Effects"),
            ("assemble_9x16", "5. Final Vertical Short (9:16) & Captions"),
        ]
    else:
        stage_defs = [
            ("voiceover", "1. Voiceover Narration"),
            ("thumbnail", "2. Video Thumbnail"),
            ("visuals_16x9", "3. Three.js 3D Tutorial Scenes" if tutorial_video_mode else "3. AI Cinema Scenes"),
            ("bgm_mix", "4. Background Music & Sound Effects"),
            ("assemble_16x9", "5. Full HD Video & Subtitles"),
            ("assemble_9x16", "6. Vertical Shorts Cutdown"),
        ]
    for idx, (skey, slabel) in enumerate(stage_defs, start=1):
        database.upsert_job(
            job_id=f"{project_id}_{skey}",
            project_id=project_id,
            job_type="media_stage",
            scene_index=idx,
            label=slabel,
            status="queued",
            progress_pct=0,
            message="Queued",
        )

    # ------------------------------------------------------------------
    # STAGE 1: Voiceover Synthesis (Parallelized) + Exact Duration Anchor
    # ------------------------------------------------------------------
    database.upsert_job(
        job_id=f"{project_id}_voiceover",
        project_id=project_id,
        job_type="media_stage",
        scene_index=1,
        label=stage_defs[0][1],
        status="running",
        progress_pct=5,
        message=f"Recording narration (0/{total_scenes} scenes)...",
    )
    proj_rec_for_role = database.get_project(project_id) if project_id else None
    ch_title_effective = (
        (channel_title_override or "").strip()
        or str((proj_rec_for_role or {}).get("target_channel_title") or "").strip()
    )
    allow_character_cast = is_character_cast_channel(ch_title_effective, agent1.niche, cinema_preset)

    voice_results: Dict[int, Tuple[Path, float, str]] = {}
    scene_speaker_segments: Dict[int, List[Dict[str, Any]]] = {}
    episode_voice_cast = (
        build_episode_voice_cast(
            scenes,
            character_bible=agent1.character_bible,
            language_tone=agent1.language_tone,
            cast_overrides=getattr(agent2, "voice_cast", None) or None,
        )
        if allow_character_cast
        else {}
    )

    # Quantize every scene to an EXACT integer frame count (`24000 Hz / 24 fps = 1000 samples/frame EXACTLY`)!
    # Eliminates cumulative floating-point A/V drift & visual/audio overlap across 30-50+ stitched scenes.
    scene_frame_counts: Dict[int, int] = {}
    native_lipsync_scenes: set = set()
    split_flow_char_scenes: Dict[int, Dict[str, Any]] = {}
    _lipsync_lock = threading.Lock()

    def _synth_one(sc: SceneClipSpec) -> Tuple[int, Path, float, int, str, List[Dict[str, Any]]]:
        wav_p = audio_dir / f"scene_{sc.scene_index:03d}_voice.wav"
        bp_low = str(getattr(sc, "beat_phase", "") or "").lower()
        ch_low = str(getattr(sc, "chapter_label", "") or "").lower()
        is_hype_scene = (
            int(sc.scene_index) == 1
            or "hook" in bp_low
            or "climax" in bp_low
            or "climax" in ch_low
        )
        # Real Flow Lip-Sync Priority:
        # Case A: Companion `scene_XXX_char_flow.mp4` exists for a mixed `[Narrator, Character]` (or Character-only) scene!
        #         Synthesizes Narrator setup at 1.10x over the static 2K panel, then seamlessly transitions into the
        #         100% living-human native Flow `Omni 1.2 Flash` lip-synced character performance at 1.000x!
        cap_raw = str(getattr(sc, "custom_asset_path", "") or "").strip()
        cap_p = Path(cap_raw) if cap_raw else None
        raw_dls = getattr(sc, "dialogue_lines", None) or []
        char_flow_p: Optional[Path] = None
        if cap_p is not None and cap_p.parent.exists():
            cand_cf = cap_p.parent / f"scene_{sc.scene_index:03d}_char_flow.mp4"
            if cand_cf.exists() and cand_cf.stat().st_size > 16384:
                char_flow_p = cand_cf
        if char_flow_p is None:
            cand_cf2 = proj_dir / "custom_assets" / f"scene_{sc.scene_index:03d}_char_flow.mp4"
            if cand_cf2.exists() and cand_cf2.stat().st_size > 16384:
                char_flow_p = cand_cf2

        if allow_character_cast and char_flow_p is not None and raw_dls:
            narr_lines: List[str] = []
            char_lines_split: List[Tuple[str, str]] = []
            for _dl in raw_dls:
                _spk = str((_dl.get("speaker") if isinstance(_dl, dict) else getattr(_dl, "speaker", "")) or "Narrator").strip()
                _txt = str((_dl.get("text") if isinstance(_dl, dict) else getattr(_dl, "text", "")) or "").strip()
                if not _txt:
                    continue
                if is_narrator_speaker(_spk):
                    narr_lines.append(_txt)
                else:
                    char_lines_split.append((_spk, naturalize_character_dialogue(_txt, speaker=_spk)))
            if char_lines_split:
                char_raw_wav = audio_dir / f"scene_{sc.scene_index:03d}_char_flow_raw.wav"
                lip_wav, lip_dur = extract_native_lipsync_dialogue_wav(char_flow_p, char_raw_wav)
                if lip_wav is not None and lip_dur >= 1.5:
                    # Normalize Flow character voice cleanly to -16 LUFS 24kHz mono PCM so character dialogue sits clearly above BGM!
                    ffmpeg_norm = imageio_ffmpeg.get_ffmpeg_exe()
                    norm_char_wav = audio_dir / f"scene_{sc.scene_index:03d}_char_flow_norm.wav"
                    try:
                        subprocess.run(
                            [
                                ffmpeg_norm, "-y", "-i", str(lip_wav),
                                "-af", "highpass=f=75,loudnorm=I=-16.0:TP=-1.5:LRA=11",
                                "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(norm_char_wav),
                            ],
                            check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                        )
                        if norm_char_wav.exists() and norm_char_wav.stat().st_size > 1024:
                            lip_wav = norm_char_wav
                    except Exception:
                        pass

                    sr = 24000
                    samples_per_frame = int(round(sr / float(cfg.fps)))
                    spk_segs_split: List[Dict[str, Any]] = []
                    combined_pcm_split = bytearray()
                    narr_frames = 0

                    if narr_lines:
                        narr_txt = " ".join(narr_lines).strip()
                        narr_wav_p = audio_dir / f"scene_{sc.scene_index:03d}_narr_intro.wav"
                        np_out, ndur, _neng = synthesize_scene_voiceover(
                            narr_txt,
                            narr_txt,
                            narr_wav_p,
                            language_tone=agent1.language_tone,
                            target_duration_sec=max(2.5, sc.duration_sec * 0.45),
                            config=cfg,
                            prefer_fast_local_tts=prefer_fast_local_tts,
                            tts_engine_preference=tts_engine_preference,
                            flow_mcp_url=flow_mcp_url,
                            delivery_mode="hook_climax_hype" if is_hype_scene else "standard",
                            narrator_speed=narrator_speed,
                        )
                        with wave.open(str(np_out), "rb") as w_n:
                            raw_n = w_n.readframes(w_n.getnframes())
                        lead_samples = int(round(0.06 * sr))
                        gap_samples = int(round(0.16 * sr))
                        narr_pcm = (b"\x00\x00" * lead_samples) + raw_n + (b"\x00\x00" * gap_samples)
                        n_narr_samples = len(narr_pcm) // 2
                        narr_frames = max(cfg.fps, int(math.ceil(n_narr_samples / float(samples_per_frame))))
                        target_narr_samples = narr_frames * samples_per_frame
                        if target_narr_samples > n_narr_samples:
                            narr_pcm += b"\x00\x00" * (target_narr_samples - n_narr_samples)
                        else:
                            narr_pcm = narr_pcm[: target_narr_samples * 2]
                        combined_pcm_split.extend(narr_pcm)
                        narr_prof = episode_voice_cast.get("narrator", {})
                        spk_segs_split.append({
                            "speaker": narr_prof.get("display_name") or "सूत्रधार",
                            "raw_speaker": "Narrator",
                            "text": narr_txt,
                            "start_sec": 0.06,
                            "end_sec": round(max(0.5, (narr_frames / float(cfg.fps)) - 0.12), 3),
                            "color_ass": narr_prof.get("color_ass", "&H0060D8FF"),
                            "gemini_voice": "Narrator",
                        })

                    with wave.open(str(lip_wav), "rb") as w_c:
                        raw_c = w_c.readframes(w_c.getnframes())
                    n_char_samples = len(raw_c) // 2
                    char_frames = max(cfg.fps * 2, int(round(n_char_samples / float(samples_per_frame))))
                    target_char_samples = char_frames * samples_per_frame
                    if target_char_samples > n_char_samples:
                        char_pcm = raw_c + (b"\x00\x00" * (target_char_samples - n_char_samples))
                    else:
                        char_pcm = raw_c[: target_char_samples * 2]
                    combined_pcm_split.extend(char_pcm)

                    with wave.open(str(wav_p), "wb") as wf_sp:
                        wf_sp.setnchannels(1)
                        wf_sp.setsampwidth(2)
                        wf_sp.setframerate(sr)
                        wf_sp.writeframes(combined_pcm_split)

                    total_frames_sp = narr_frames + char_frames
                    exact_dur_sp = total_frames_sp / float(cfg.fps)
                    narr_sec_sp = narr_frames / float(cfg.fps)
                    first_spk = char_lines_split[0][0]
                    prof_c = episode_voice_cast.get(first_spk.lower(), {})
                    joined_nat = " ".join(t for _, t in char_lines_split).strip()
                    spk_segs_split.append({
                        "speaker": prof_c.get("display_name") or first_spk,
                        "raw_speaker": first_spk,
                        "text": joined_nat,
                        "start_sec": round(narr_sec_sp + 0.12, 3),
                        "end_sec": round(max(narr_sec_sp + 0.6, exact_dur_sp - 0.16), 3),
                        "color_ass": prof_c.get("color_ass", "&H00D088FF"),
                        "gemini_voice": "FlowOmniLipSync",
                        "is_native_lipsync": True,
                    })
                    still_img_p = (
                        cap_p
                        if (cap_p is not None and cap_p.exists() and cap_p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))
                        else (proj_dir / "custom_assets" / f"scene_{sc.scene_index:03d}_flow_img.png")
                    )
                    with _lipsync_lock:
                        native_lipsync_scenes.add(sc.scene_index)
                        split_flow_char_scenes[sc.scene_index] = {
                            "char_mp4": char_flow_p,
                            "img_path": still_img_p if still_img_p.exists() else None,
                            "narr_frames": narr_frames,
                            "char_frames": char_frames,
                        }
                    return sc.scene_index, wav_p, exact_dur_sp, total_frames_sp, "split_narrator_plus_flow_omni_lipsync", spk_segs_split
        if (
            allow_character_cast
            and cap_p is not None
            and cap_p.exists()
            and cap_p.suffix.lower() in (".mp4", ".mov", ".webm")
            and not cap_p.name.lower().endswith(("_veo_lite.mp4", "_threejs.mp4"))
            and raw_dls
        ):
            char_only_lines: List[Tuple[str, str]] = []
            has_narr_line = False
            for _dl in raw_dls:
                _spk = str((_dl.get("speaker") if isinstance(_dl, dict) else getattr(_dl, "speaker", "")) or "Narrator").strip()
                _txt = str((_dl.get("text") if isinstance(_dl, dict) else getattr(_dl, "text", "")) or "").strip()
                if not _txt:
                    continue
                if is_narrator_speaker(_spk):
                    has_narr_line = True
                    break
                char_only_lines.append((_spk, naturalize_character_dialogue(_txt, speaker=_spk)))
            if char_only_lines and not has_narr_line:
                lip_wav, lip_dur = extract_native_lipsync_dialogue_wav(cap_p, wav_p)
                if lip_wav is not None and lip_dur >= 1.5:
                    with _lipsync_lock:
                        native_lipsync_scenes.add(sc.scene_index)
                    n_frames_lip = max(cfg.fps * 2, int(round(lip_dur * cfg.fps)))
                    exact_dur_lip = n_frames_lip / float(cfg.fps)
                    first_spk = char_only_lines[0][0]
                    prof_c = episode_voice_cast.get(first_spk.lower(), {})
                    joined_nat = " ".join(t for _, t in char_only_lines).strip()
                    spk_segs_lip = [
                        {
                            "speaker": prof_c.get("display_name") or first_spk,
                            "raw_speaker": first_spk,
                            "text": joined_nat,
                            "start_sec": 0.12,
                            "end_sec": max(0.6, round(exact_dur_lip - 0.18, 3)),
                            "color_ass": prof_c.get("color_ass", "&H00D088FF"),
                            "gemini_voice": "FlowOmniLipSync",
                            "is_native_lipsync": True,
                        }
                    ]
                    return sc.scene_index, lip_wav, exact_dur_lip, n_frames_lip, "flow_omni_native_lipsync", spk_segs_lip

        if allow_character_cast:
            p, dur, eng, spk_segs = synthesize_multi_speaker_scene_voiceover(
                sc.voiceover_text,
                sc.ssml_voice_cues,
                wav_p,
                dialogue_lines=getattr(sc, "dialogue_lines", None) or None,
                language_tone=agent1.language_tone,
                target_duration_sec=sc.duration_sec,
                cast_profiles=episode_voice_cast,
                character_bible=agent1.character_bible,
                config=cfg,
                prefer_fast_local_tts=prefer_fast_local_tts,
                tts_engine_preference=tts_engine_preference,
                flow_mcp_url=flow_mcp_url,
                delivery_mode="hook_climax_hype" if is_hype_scene else "standard",
                narrator_speed=narrator_speed,
            )
        else:
            # Non-DharmaGatha channels are STRICTLY Narrator-only: never parse inline `Label:` text as a character!
            p, dur, eng = synthesize_scene_voiceover(
                sc.voiceover_text,
                sc.ssml_voice_cues,
                wav_p,
                language_tone=agent1.language_tone,
                target_duration_sec=sc.duration_sec,
                config=cfg,
                prefer_fast_local_tts=prefer_fast_local_tts,
                tts_engine_preference=tts_engine_preference,
                flow_mcp_url=flow_mcp_url,
                delivery_mode="hook_climax_hype" if is_hype_scene else "standard",
                narrator_speed=narrator_speed,
            )
            spk_segs = []
        n_frames = max(cfg.fps * 3, int(math.ceil((dur + 0.18) * cfg.fps)))
        exact_dur = n_frames / float(cfg.fps)
        return sc.scene_index, p, exact_dur, n_frames, eng, spk_segs

    # Pre-batch standard narrator-only scenes through the 5-tier chunk-batched voiceover chain
    # (cuts ~30-42 Gemini 3.8 TTS calls down to ~4-5 calls, or loads local Kokoro/Pocket/Supertonic ONCE!).
    prebatched_engines: Dict[int, str] = {}
    batch_buckets: Dict[str, List[Dict[str, Any]]] = {"standard": [], "hook_climax_hype": []}
    for sc in scenes:
        bp_low = str(getattr(sc, "beat_phase", "") or "").lower()
        ch_low = str(getattr(sc, "chapter_label", "") or "").lower()
        is_hype = int(sc.scene_index) == 1 or "hook" in bp_low or "climax" in bp_low or "climax" in ch_low
        raw_dls = getattr(sc, "dialogue_lines", None) or []
        if allow_character_cast:
            # Only pre-batch strictly narrator-only scenes (character dialogue / Flow Omni lip-sync stay in _synth_one)
            if raw_dls:
                has_char = any(
                    not is_narrator_speaker(str((d.get("speaker") if isinstance(d, dict) else getattr(d, "speaker", "")) or "Narrator"))
                    for d in raw_dls
                )
                if has_char:
                    continue
            if ":" in (sc.voiceover_text or "") and len((sc.voiceover_text or "").splitlines()) >= 2:
                continue
        bucket = "hook_climax_hype" if is_hype else "standard"
        batch_buckets[bucket].append(
            {
                "scene_index": int(sc.scene_index),
                "voiceover_text": sc.voiceover_text,
                "ssml_voice_cues": sc.ssml_voice_cues,
                "output_wav_path": audio_dir / f"scene_{sc.scene_index:03d}_voice.wav",
            }
        )
    for b_mode, b_specs in batch_buckets.items():
        if len(b_specs) >= 2:
            batch_res = synthesize_scenes_batch_voiceover(
                b_specs,
                language_tone=agent1.language_tone,
                config=cfg,
                delivery_mode=b_mode,
                narrator_speed=narrator_speed,
            )
            for s_idx, (_bp, _bdur, beng) in batch_res.items():
                if beng and beng != "cached":
                    prebatched_engines[int(s_idx)] = beng

    eff_parallel = max(1, min(6, int(parallel_workers or 4)))
    voice_workers = max(2, min(6, eff_parallel + 1)) if eff_parallel >= 2 else 1
    with ThreadPoolExecutor(max_workers=voice_workers) as pool:
        futs = [pool.submit(_synth_one, sc) for sc in scenes]
        done_cnt = 0
        for fut in as_completed(futs):
            s_idx, wav_p, exact_dur, n_frames, eng, spk_segs = fut.result()
            eff_eng = prebatched_engines.get(s_idx, eng) if eng == "cached" else eng
            voice_results[s_idx] = (wav_p, exact_dur, eff_eng)
            scene_frame_counts[s_idx] = n_frames
            if spk_segs:
                scene_speaker_segments[s_idx] = spk_segs
            done_cnt += 1
            pct = int((done_cnt / float(total_scenes)) * 100)
            database.upsert_job(
                job_id=f"{project_id}_voiceover",
                project_id=project_id,
                job_type="media_stage",
                scene_index=1,
                label=stage_defs[0][1],
                status="running" if done_cnt < total_scenes else "completed",
                progress_pct=pct,
                message=f"{done_cnt}/{total_scenes} voiceovers ready ({pct}%)" if done_cnt < total_scenes else f"{total_scenes} voiceovers ready",
            )

    # Reusable 0-credit Channel Theme Intro Bumper inserted strictly AFTER Scene 1 (Opening Hook)
    # and BEFORE Scene 2 (Main Content) on Long-Form 16:9 videos (skipped on Shorts for instant pacing!).
    intro_mp4_path: Optional[Path] = None
    intro_wav_path: Optional[Path] = None
    intro_frames: int = 0
    intro_dur_sec: float = 0.0
    if (not is_short_only) and enable_channel_intro and len(scenes) >= 2:
        try:
            from render_engine.channel_intro import ensure_channel_theme_intro

            proj_rec_intro = database.get_project(project_id) if project_id else None
            ch_title_for_intro = (
                (channel_title_override or "").strip()
                or str((proj_rec_intro or {}).get("target_channel_title") or "").strip()
            )
            intros_root = cfg.projects_dir.parent / "channel_intros"
            intro_mp4_path, intro_wav_path, intro_frames, intro_dur_sec = ensure_channel_theme_intro(
                ch_title_for_intro,
                agent1.niche,
                intros_dir=intros_root,
                width=target_w,
                height=target_h,
                fps=cfg.fps,
                duration_sec=4.0,
                welcome_text="W E L C O M E   T O",
                edge_fade=False,
            )
        except Exception as intro_exc:
            logger.warning("Channel theme intro bumper skipped: %s", intro_exc)
            intro_mp4_path = None
            intro_wav_path = None
            intro_frames = 0
            intro_dur_sec = 0.0

    # Exact global offsets & YouTube Chapters derived from exact quantized frame counts (0.000ms drift!)
    scene_offsets: Dict[int, float] = {}
    cum_frames = 0
    chapter_seen: List[str] = []
    exact_chapter_lines: List[str] = []
    i_card_cue_sec: Optional[float] = None
    i_card_cue_label: str = ""
    mid_loop_fallback_sec: Optional[float] = None
    mid_loop_fallback_lbl: str = ""

    for pos_i, sc in enumerate(scenes):
        if pos_i == 1 and intro_frames > 0:
            cum_frames += intro_frames
        offset_sec = cum_frames / float(cfg.fps)
        scene_offsets[sc.scene_index] = offset_sec
        lbl = (sc.chapter_label or sc.beat_phase.replace("_", " ")).strip()
        if lbl and lbl not in chapter_seen:
            chapter_seen.append(lbl)
            exact_chapter_lines.append(f"{format_timestamp(offset_sec)} - {lbl}")
        vo_low = str(sc.voiceover_text or "").lower()
        if (not is_short_only) and pos_i >= 1:
            if i_card_cue_sec is None and any(
                k in vo_low for k in ("i-button", "i button", "i-बटन", "top right", "top-right", "related video", "संबंधित वीडियो")
            ):
                i_card_cue_sec = round(offset_sec, 1)
                i_card_cue_label = lbl or f"Scene {sc.scene_index}"
            elif mid_loop_fallback_sec is None and (
                "retention" in str(sc.beat_phase or "").lower()
                or (len(scenes) >= 4 and pos_i == len(scenes) // 2)
            ):
                mid_loop_fallback_sec = round(offset_sec, 1)
                mid_loop_fallback_lbl = lbl or f"Scene {sc.scene_index}"
        cum_frames += scene_frame_counts[sc.scene_index]
    if (not is_short_only) and i_card_cue_sec is None and mid_loop_fallback_sec is not None:
        i_card_cue_sec = mid_loop_fallback_sec
        i_card_cue_label = mid_loop_fallback_lbl
    total_actual_duration = round(cum_frames / float(cfg.fps), 2)
    exact_chapters_text = "\n".join(exact_chapter_lines)

    sewn_p = Path(sewn_master_video_path) if sewn_master_video_path else None
    using_sewn_master = bool(sewn_p and sewn_p.exists() and sewn_p.stat().st_size > 16384)
    sewn_total_dur = _probe_video_duration_sec(sewn_p) if (using_sewn_master and sewn_p is not None) else 0.0
    if using_sewn_master and sewn_total_dur < 2.0:
        using_sewn_master = False

    # Mandatory Three.js 3D Engine routing for Tutorial / How-To videos OR explicit One-Click 3D Short/Video assembly
    # (Strictly character-free 3D visuals — ZERO Roblox explainer characters!)
    tutorial_threejs_ready = False
    if (tutorial_video_mode or auto_render_threejs_missing) and not using_sewn_master and render_quality != "fast_studio_preview":
        from backend.threejs_video_engine import (
            auto_recommend_threejs_style,
            probe_threejs_runtime,
            run_threejs_batch_pipeline,
        )

        rt_3js = probe_threejs_runtime()
        tutorial_threejs_ready = bool(rt_3js.get("ready"))
        if tutorial_threejs_ready:
            # Ensure every missing scene gets a real 2D/3D Code Motion video clip
            missing_for_threejs = []
            for sc_t in scenes:
                cap = (sc_t.custom_asset_path or "").strip()
                cap_p = Path(cap) if cap else None
                has_video_clip = bool(
                    cap_p
                    and cap_p.exists()
                    and cap_p.stat().st_size > 16384
                    and cap_p.suffix.lower() in (".mp4", ".mov", ".mkv", ".webm")
                )
                if not has_video_clip:
                    if cap and tutorial_video_mode:
                        sc_t.custom_asset_path = ""
                        sc_t.asset_mode = "ai_video"
                    missing_for_threejs.append(sc_t)
            if missing_for_threejs:
                tut_style = (threejs_style_id or "").strip() or auto_recommend_threejs_style(agent1.niche, topic=agent1.topic)
                custom_assets_dir = proj_dir / "custom_assets"
                custom_assets_dir.mkdir(parents=True, exist_ok=True)
                database.upsert_job(
                    job_id=f"{project_id}_visuals_16x9",
                    project_id=project_id,
                    job_type="media_stage",
                    scene_index=3,
                    label=stage_defs[2][1],
                    status="running",
                    progress_pct=8,
                    message=f"Rendering {len(missing_for_threejs)} scene(s) via 2D/3D Code Motion Studio...",
                )
                eff_ai_dir = bool(cfg.has_valid_gemini_key) if threejs_use_ai_director is None else bool(threejs_use_ai_director)
                eff_custom_js = bool(cfg.has_valid_gemini_key) if threejs_generate_custom_js is None else bool(threejs_generate_custom_js)
                tj_res = run_threejs_batch_pipeline(
                    project_id=project_id,
                    task_key=f"{project_id}_auto_threejs_tutorial",
                    agent1=agent1,
                    agent2=agent2,
                    custom_dir=custom_assets_dir,
                    style_id=tut_style,
                    width=1080 if is_short_only else 1280,
                    height=1920 if is_short_only else 720,
                    fps=int(cfg.fps),
                    skip_attached_scenes=True,
                    use_ai_director=eff_ai_dir,
                    generate_custom_js=eff_custom_js,
                    use_nanobanana_backdrops=bool(threejs_use_nanobanana_backdrops),
                    backdrop_reuse=str(threejs_backdrop_reuse or "pairs"),
                    show_callout=bool(threejs_show_callout),
                    show_role_badges=False,
                    scene_durations={int(sc_d.scene_index): float(voice_results[sc_d.scene_index][1]) for sc_d in scenes},
                    max_workers=eff_parallel,
                    flow_mcp_url=flow_mcp_url,
                    nano_banana_tier=nano_banana_tier,
                    config=cfg,
                    db=database,
                )
                vpaths = tj_res.get("video_paths") or {}
                for sc_t in scenes:
                    if int(sc_t.scene_index) in vpaths:
                        sc_t.asset_mode = "custom_upload"
                        sc_t.custom_asset_path = str(vpaths[int(sc_t.scene_index)])
        else:
            logger.warning(
                "Tutorial video detected for '%s', but Three.js runtime is incomplete (%s); continuing with standard pipeline.",
                agent1.topic,
                ", ".join(rt_3js.get("missing") or []),
            )

    # Optional $0 Stock Fill for any still-missing scenes before Thumbnail & Visual Stages
    if is_zero_cost_mode and zero_cost_auto_stock_missing and not using_sewn_master and not tutorial_threejs_ready:
        missing_for_stock = [
            sc for sc in scenes
            if not (
                sc.custom_asset_path
                and Path(sc.custom_asset_path).exists()
                and Path(sc.custom_asset_path).stat().st_size > 16384
            )
        ]
        if missing_for_stock:
            from backend.zero_cost_studio import fetch_free_stock_for_scene, suggest_stock_subject_lock

            auto_subject_lock = suggest_stock_subject_lock(agent1, agent2)
            custom_assets_dir = proj_dir / "custom_assets"
            custom_assets_dir.mkdir(parents=True, exist_ok=True)
            upd_a2_stock = agent2.model_dump()
            used_stock_ids: set = set()
            for m_idx, sc_m in enumerate(missing_for_stock, start=1):
                database.upsert_job(
                    job_id=f"{project_id}_visuals_16x9",
                    project_id=project_id,
                    job_type="media_stage",
                    scene_index=3,
                    label=stage_defs[2][1],
                    status="running",
                    progress_pct=max(2, min(40, int((m_idx / float(len(missing_for_stock))) * 35))),
                    message=f"Fetching $0 free visual {m_idx}/{len(missing_for_stock)} (Scene {sc_m.scene_index:02d})...",
                )
                asset_p, _ = fetch_free_stock_for_scene(
                    sc_m,
                    custom_assets_dir,
                    topic=agent1.topic,
                    niche=agent1.niche,
                    aspect_ratio=target_ar,
                    prefer_video=True,
                    pexels_api_key=pexels_api_key,
                    pixabay_api_key=pixabay_api_key,
                    subject_lock=auto_subject_lock,
                    character_bible=agent1.character_bible,
                    used_asset_ids=used_stock_ids,
                )
                sc_m.asset_mode = "custom_upload"
                sc_m.custom_asset_path = str(asset_p)
                for s_d in upd_a2_stock["scenes"]:
                    if int(s_d["scene_index"]) == int(sc_m.scene_index):
                        s_d["asset_mode"] = "custom_upload"
                        s_d["custom_asset_path"] = str(asset_p)
                        break
            database.update_project_stage(project_id, agent2_data=upd_a2_stock)

    # ------------------------------------------------------------------
    # STAGE 2: High-CTR Likeness-Locked Thumbnail (@jwalashiva)
    # ------------------------------------------------------------------
    database.upsert_job(
        job_id=f"{project_id}_thumbnail",
        project_id=project_id,
        job_type="media_stage",
        scene_index=2,
        label=stage_defs[1][1],
        status="running",
        progress_pct=25,
        message="Designing video thumbnail...",
    )
    thumb_path = renders_dir / "thumbnail_16x9.png"
    thumb_9x16_path_str = ""
    custom_t16 = Path(custom_thumbnail_16x9_path) if custom_thumbnail_16x9_path else None
    custom_t9 = Path(custom_thumbnail_9x16_path) if custom_thumbnail_9x16_path else None

    # Discover the REAL video's hero visual plate/frame BEFORE generating thumbnails so
    # thumbnails across ALL channels stay 100% visually unified with the actual rendered video!
    video_visual_ref: Optional[Path] = None
    custom_assets_scan = proj_dir / "custom_assets"
    if custom_assets_scan.exists():
        # Priority 1: Clean textless Flow/Nano Banana scene backdrop generated for Scene 1 (or earliest scene)
        for cand_bd in [
            custom_assets_scan / "scene_001_backdrop.png",
            *sorted(custom_assets_scan.glob("scene_*_backdrop.png")),
            custom_assets_scan / "scene_001_flow_img.png",
            *sorted(custom_assets_scan.glob("scene_*_flow_img.png")),
        ]:
            if cand_bd.exists() and cand_bd.stat().st_size > 16384:
                video_visual_ref = cand_bd
                break

    if video_visual_ref is None:
        first_real_asset: Optional[Path] = None
        valid_assets = [
            sc_bd
            for sc_bd in scenes
            if sc_bd.custom_asset_path and Path(sc_bd.custom_asset_path).exists() and Path(sc_bd.custom_asset_path).stat().st_size > 16384
        ]
        # Prefer a hero scene featuring the main character (and prefer crisp image artwork first)
        prioritized_assets = sorted(
            valid_assets,
            key=lambda s: (
                0 if getattr(s, "features_main_character", False) else 1,
                0 if Path(str(s.custom_asset_path)).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") else 1,
                int(getattr(s, "scene_index", 99)),
            ),
        )
        if prioritized_assets:
            first_real_asset = Path(str(prioritized_assets[0].custom_asset_path))
        if first_real_asset is None and using_sewn_master and sewn_p is not None:
            first_real_asset = sewn_p
        if first_real_asset is not None:
            if first_real_asset.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                video_visual_ref = first_real_asset
            else:
                # Check if Three.js rendered a crisp preview PNG first
                preview_cand = custom_assets_scan / "scene_001_threejs_preview.png"
                if preview_cand.exists() and preview_cand.stat().st_size > 16384:
                    video_visual_ref = preview_cand
                else:
                    extracted_bd = renders_dir / "_thumb_backdrop.png"
                    try:
                        ffmpeg_bd = imageio_ffmpeg.get_ffmpeg_exe()
                        subprocess.run(
                            [ffmpeg_bd, "-y", "-ss", "1.0", "-i", str(first_real_asset), "-frames:v", "1", str(extracted_bd)],
                            check=True,
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                        )
                        if extracted_bd.exists() and extracted_bd.stat().st_size > 4096:
                            video_visual_ref = extracted_bd
                    except Exception:
                        video_visual_ref = None

    zero_cost_backdrop: Optional[Path] = video_visual_ref if (is_zero_cost_mode and not (custom_t16 and custom_t16.exists())) else None
    scene1_vis_hint = (scenes[0].visual_prompt_veo_omni or "").strip()[:180] if scenes else ""
    # Switch Stage 2 thumbnails OFF Google Flow's single-tab queue (~4.8 min!) onto fast
    # Vertex Nano Banana 3 (~15-20s for both 16:9 + 9:16!) whenever cloud credentials exist.
    thumb_prefer_flow = bool(is_zero_cost_mode and not cfg.has_valid_gemini_key)
    is_stylized_ch = is_stylized_animation_preset(cinema_preset)
    # Only anchor AI thumbnails to Scene 1's backdrop for stylized comic/mythic channels
    # (prevents abstract Scene 1 backdrops from leaking bizarre metaphors onto US explainer thumbnails!).
    thumb_ai_video_ref = video_visual_ref if (is_stylized_ch or thumb_prefer_flow) else None
    aligned_thumb_concept = (agent1.thumbnail_graphic_concept or "").strip()
    if is_stylized_ch and scene1_vis_hint and scene1_vis_hint.lower()[:40] not in aligned_thumb_concept.lower():
        aligned_thumb_concept = (
            f"{aligned_thumb_concept} (Directly aligned with opening video visual: {scene1_vis_hint})"
            if aligned_thumb_concept
            else scene1_vis_hint
        )

    t9_dest = renders_dir / "thumbnail_9x16_short.png"
    t9_engine = ""
    has_valid_cached_t9 = False
    if reuse_existing_clips and t9_dest.exists() and t9_dest.stat().st_size > 16384:
        try:
            with Image.open(t9_dest) as im_chk9:
                has_valid_cached_t9 = im_chk9.height > im_chk9.width
        except Exception:
            has_valid_cached_t9 = False

    if is_short_only:
        # SHORT-ONLY MODE: Generate NATIVE 9:16 (1080x1920) vertical Shorts cover FIRST — never crop a 16:9 thumbnail!
        if custom_t9 and custom_t9.exists() and custom_t9.stat().st_size > 2048:
            try:
                with Image.open(custom_t9) as im_t9:
                    im_t9.convert("RGB").save(t9_dest, format="PNG")
            except Exception:
                t9_dest.write_bytes(custom_t9.read_bytes())
            thumb_engine = "custom_flow_thumbnail_9x16"
            t9_engine = thumb_engine
            thumb_9x16_path_str = str(t9_dest)
        elif has_valid_cached_t9:
            thumb_engine = "cached_thumbnail_9x16"
            t9_engine = thumb_engine
            thumb_9x16_path_str = str(t9_dest)
        else:
            t9_out, thumb_engine = generate_high_ctr_thumbnail(
                t9_dest,
                topic=agent1.topic,
                niche=agent1.niche,
                headline=agent1.thumbnail_hook_headline,
                badge_label=agent1.thumbnail_badge_label,
                bottom_hook=getattr(agent1, "thumbnail_bottom_hook", ""),
                graphic_concept=aligned_thumb_concept,
                include_creator_avatar=include_avatar_in_thumbnail,
                avatar_mode=avatar_thumbnail_mode,
                creator_side=creator_side,
                config=cfg,
                use_ai_image_api=use_ai_thumbnail,
                custom_backdrop_path=zero_cost_backdrop,
                video_reference_image_path=thumb_ai_video_ref,
                nano_banana_tier=nano_banana_tier,
                flow_mcp_url=flow_mcp_url,
                prefer_flow_local=thumb_prefer_flow,
                cinema_preset=cinema_preset,
                aspect_ratio="9:16",
            )
            t9_engine = thumb_engine
            thumb_9x16_path_str = str(t9_out)
        # Keep `thumbnail_16x9.png` cleanly populated as a fallback preview pointer if missing (zero extra API cost)
        if custom_t16 and custom_t16.exists() and custom_t16.stat().st_size > 2048:
            try:
                with Image.open(custom_t16) as im_t16:
                    im_t16.convert("RGB").save(thumb_path, format="PNG")
            except Exception:
                thumb_path.write_bytes(custom_t16.read_bytes())
        elif not (thumb_path.exists() and thumb_path.stat().st_size > 2048) and t9_dest.exists():
            thumb_path.write_bytes(t9_dest.read_bytes())
    else:
        # LONG + SHORT MODE: Generate NATIVE 16:9 (1920x1080) AND NATIVE 9:16 (1080x1920) Shorts cover!
        if custom_t16 and custom_t16.exists() and custom_t16.stat().st_size > 2048:
            try:
                with Image.open(custom_t16) as im_t16:
                    im_t16.convert("RGB").save(thumb_path, format="PNG")
                thumb_engine = "custom_flow_thumbnail_16x9"
            except Exception:
                thumb_path.write_bytes(custom_t16.read_bytes())
                thumb_engine = "custom_flow_thumbnail_16x9"
        elif reuse_existing_clips and thumb_path.exists() and thumb_path.stat().st_size > 16384:
            thumb_engine = "cached_thumbnail"
        else:
            thumb_path, thumb_engine = generate_high_ctr_thumbnail(
                thumb_path,
                topic=agent1.topic,
                niche=agent1.niche,
                headline=agent1.thumbnail_hook_headline,
                badge_label=agent1.thumbnail_badge_label,
                bottom_hook=getattr(agent1, "thumbnail_bottom_hook", ""),
                graphic_concept=aligned_thumb_concept,
                include_creator_avatar=include_avatar_in_thumbnail,
                avatar_mode=avatar_thumbnail_mode,
                creator_side=creator_side,
                config=cfg,
                use_ai_image_api=use_ai_thumbnail,
                custom_backdrop_path=zero_cost_backdrop,
                video_reference_image_path=thumb_ai_video_ref,
                nano_banana_tier=nano_banana_tier,
                flow_mcp_url=flow_mcp_url,
                prefer_flow_local=thumb_prefer_flow,
                cinema_preset=cinema_preset,
                aspect_ratio="16:9",
            )

        if custom_t9 and custom_t9.exists() and custom_t9.stat().st_size > 2048:
            try:
                with Image.open(custom_t9) as im_t9:
                    im_t9.convert("RGB").save(t9_dest, format="PNG")
            except Exception:
                t9_dest.write_bytes(custom_t9.read_bytes())
            thumb_9x16_path_str = str(t9_dest)
        elif has_valid_cached_t9:
            thumb_9x16_path_str = str(t9_dest)
        else:
            # Generate a true native 1080x1920 vertical Shorts cover thumbnail (using clean textless backdrop when $0/offline!)
            t9_backdrop = zero_cost_backdrop
            clean_base_16 = thumb_path.with_name(f"{thumb_path.stem}_clean_base.png")
            if t9_backdrop is None and clean_base_16.exists() and clean_base_16.stat().st_size > 4096:
                t9_backdrop = clean_base_16
            t9_out, t9_engine = generate_high_ctr_thumbnail(
                t9_dest,
                topic=agent1.topic,
                niche=agent1.niche,
                headline=agent1.thumbnail_hook_headline,
                badge_label=agent1.thumbnail_badge_label,
                bottom_hook=getattr(agent1, "thumbnail_bottom_hook", ""),
                graphic_concept=aligned_thumb_concept,
                include_creator_avatar=include_avatar_in_thumbnail,
                avatar_mode=avatar_thumbnail_mode,
                creator_side=creator_side,
                config=cfg,
                use_ai_image_api=use_ai_thumbnail,
                custom_backdrop_path=t9_backdrop,
                video_reference_image_path=(thumb_ai_video_ref or t9_backdrop),
                nano_banana_tier=nano_banana_tier,
                flow_mcp_url=flow_mcp_url,
                prefer_flow_local=thumb_prefer_flow,
                cinema_preset=cinema_preset,
                aspect_ratio="9:16",
            )
            thumb_9x16_path_str = str(t9_out)

    database.upsert_job(
        job_id=f"{project_id}_thumbnail",
        project_id=project_id,
        job_type="media_stage",
        scene_index=2,
        label=stage_defs[1][1],
        status="completed",
        progress_pct=100,
        message="Native 9:16 Shorts cover ready" if is_short_only else ("16:9 + 9:16 thumbnails ready" if thumb_9x16_path_str else "Thumbnail ready"),
        output_path=str(t9_dest if is_short_only else thumb_path),
    )

    # ------------------------------------------------------------------
    # STAGE 3: Visual Generation & Procedural Motion Graphics (16:9)
    # ------------------------------------------------------------------
    database.upsert_job(
        job_id=f"{project_id}_visuals_16x9",
        project_id=project_id,
        job_type="media_stage",
        scene_index=3,
        label=stage_defs[2][1],
        status="running",
        progress_pct=5,
        message=f"Aligning sewn Google Flow video across {total_scenes} scenes..." if using_sewn_master else f"Creating scenes (0/{total_scenes})...",
    )
    visual_results: Dict[int, Tuple[Path, str]] = {}

    # Optional circular host PIP avatar overlay (only when user opted-in via `include_avatar_in_video=True`)
    host_pip_png: Optional[Path] = None
    if include_avatar_in_video:
        studio_portrait = cfg.likeness_dir / "image_13.png"
        if not studio_portrait.exists() and cfg.likeness_reference_paths:
            studio_portrait = cfg.likeness_reference_paths[0]
        if studio_portrait.exists():
            prof = get_niche_profile(agent1.niche)
            host_pip_png = _create_circular_host_pip_png(
                studio_portrait,
                renders_dir / "host_pip_badge.png",
                diameter=220,
                accent_rgb=_hex_to_rgb(prof["accent_hex"]),
            )

    hybrid_hero_ids = select_hybrid_hero_scene_indices(scenes) if render_quality == "hybrid_cinema" else set()

    # Multi-Character Identity Lock: Reuse Series cast portraits (across episodes at $0!) or generate
    # up to 4 recurring cast reference portraits ONCE per project so faces/costumes stay 100% locked across scenes!
    cast_entries: List[Dict[str, Any]] = []
    character_anchor_bytes: Optional[bytes] = None
    effective_character_bible: str = (agent1.character_bible or "").strip()
    character_keywords: List[str] = []
    has_explicit_char_flags = any(bool(s.features_main_character) for s in scenes)
    needs_ai_visuals = (not using_sewn_master) and any(
        not (s.custom_asset_path and Path(s.custom_asset_path).exists())
        for s in scenes
    )
    if (
        allow_character_cast
        and not tutorial_video_mode
        and render_quality not in ("fast_studio_preview", "zero_cost_studio")
        and needs_ai_visuals
        and cfg.has_valid_gemini_key
    ):
        database.upsert_job(
            job_id=f"{project_id}_visuals_16x9",
            project_id=project_id,
            job_type="media_stage",
            scene_index=3,
            label=stage_defs[2][1],
            status="running",
            progress_pct=6,
            message="Locking multi-character cast portraits across scenes...",
        )
        cast_entries, effective_character_bible = resolve_and_ensure_cast_portraits(
            agent1,
            agent2,
            renders_dir,
            series_cast_portraits=series_cast_portraits,
            series_lead_portrait_path=series_lead_portrait_path,
            cinema_preset=cinema_preset,
            nano_banana_tier=nano_banana_tier,
            flow_mcp_url=flow_mcp_url,
            regenerate_existing=False,
            project_id=project_id,
            cost_limit_usd=cost_limit_usd,
            database=database,
            config=cfg,
        )
        if cast_entries and cast_entries[0].get("portrait_bytes"):
            character_anchor_bytes = cast_entries[0]["portrait_bytes"]
        if effective_character_bible:
            character_keywords = _extract_character_keywords(effective_character_bible, agent1.topic)

    def _render_vis(sc: SceneClipSpec) -> Tuple[int, Path, str]:
        dur = voice_results[sc.scene_index][1]
        n_frames = scene_frame_counts[sc.scene_index]
        out_mp4 = clips_16_dir / f"scene_{sc.scene_index:03d}_vis.mp4"
        approved_kf = clips_16_dir / f"scene_{sc.scene_index:03d}_keyframe.png"
        foley_wav = (
            None
            if (sc.scene_index in native_lipsync_scenes)
            else ((audio_dir / f"scene_{sc.scene_index:03d}_foley_native.wav") if enable_foley_sfx else None)
        )
        if sc.scene_index in split_flow_char_scenes:
            sp_info = split_flow_char_scenes[sc.scene_index]
            c_mp4 = Path(sp_info["char_mp4"])
            s_img = sp_info.get("img_path")
            n_fr_narr = int(sp_info["narr_frames"])
            n_fr_char = int(sp_info["char_frames"])
            ffmpeg_sp = imageio_ffmpeg.get_ffmpeg_exe()
            if n_fr_narr > 0 and s_img is not None and Path(s_img).exists():
                narr_part_mp4 = clips_16_dir / f"scene_{sc.scene_index:03d}_partA_narr.mp4"
                char_part_mp4 = clips_16_dir / f"scene_{sc.scene_index:03d}_partB_char.mp4"
                # Gentle pull-back settle from 1.06x -> 1.000x on the 2K panel so its final frame matches
                # frame 0 of `c_mp4` (`first_frame` I2V) pixel-for-pixel with zero jump cut!
                step_sp = round(0.06 / float(max(1, n_fr_narr - 1)), 6)
                vf_part_a = (
                    f"scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},"
                    f"unsharp=5:5:0.75:5:5:0.0,eq=contrast=1.06:saturation=1.10,"
                    f"zoompan=z='max(1.0,1.06-on*{step_sp:.6f})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                    f"d={n_fr_narr}:s={target_w}x{target_h}:fps={cfg.fps},"
                    f"fade=t=in:st=0:d=0.18,setsar=1,setpts=PTS-STARTPTS,fps={cfg.fps},format=yuv420p"
                )
                with _FFMPEG_ENCODE_LOCK:
                    subprocess.run(
                        [
                            ffmpeg_sp, "-y", "-i", str(s_img), "-vf", vf_part_a,
                            "-r", str(cfg.fps), "-frames:v", str(n_fr_narr),
                            "-video_track_timescale", "24000", "-bf", "0", "-g", str(cfg.fps),
                            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                            "-an", "-c:v", "libx264", "-preset", "superfast", "-crf", "20",
                            *_LOW_RAM_X264_ARGS, str(narr_part_mp4),
                        ],
                        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    )
                _normalize_video_clip_exact(
                    c_mp4, char_part_mp4, w=target_w, h=target_h, fps=cfg.fps, exact_frames=n_fr_char
                )
                concat_list_p = clips_16_dir / f"scene_{sc.scene_index:03d}_split_concat.txt"
                concat_list_p.write_text(
                    f"file '{narr_part_mp4.resolve()}'\nfile '{char_part_mp4.resolve()}'\n",
                    encoding="utf-8",
                )
                with _FFMPEG_ENCODE_LOCK:
                    subprocess.run(
                        [
                            ffmpeg_sp, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list_p),
                            "-c", "copy", str(out_mp4),
                        ],
                        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    )
                narr_part_mp4.unlink(missing_ok=True)
                char_part_mp4.unlink(missing_ok=True)
                concat_list_p.unlink(missing_ok=True)
            else:
                _normalize_video_clip_exact(
                    c_mp4, out_mp4, w=target_w, h=target_h, fps=cfg.fps, exact_frames=n_frames
                )
            p, src = out_mp4, "split_panel_plus_flow_omni_lipsync"
        elif using_sewn_master and sewn_p is not None and not (sc.custom_asset_path and Path(sc.custom_asset_path).exists()):
            # Single-pass proportional slice directly from the sewn Google Flow master video (ZERO double-encode, ZERO drift!)
            seg_len = sewn_total_dur / float(max(1, total_scenes))
            seg_start = max(0.0, (sc.scene_index - 1) * seg_len)
            if foley_wav is not None:
                extract_native_video_foley(
                    sewn_p,
                    foley_wav,
                    target_duration_sec=dur,
                    start_offset_sec=seg_start,
                    source_slice_sec=seg_len,
                )
            _normalize_video_clip_exact(
                sewn_p,
                out_mp4,
                w=target_w,
                h=target_h,
                fps=cfg.fps,
                exact_frames=n_frames,
                start_offset_sec=seg_start,
                trim_source_sec=seg_len,
            )
            p, src = out_mp4, "sewn_google_flow_master"
        elif reuse_existing_clips and out_mp4.exists() and out_mp4.stat().st_size > 16384:
            cached_dur = _probe_video_duration_sec(out_mp4)
            if abs(cached_dur - dur) > 0.08:
                resync_tmp = out_mp4.with_suffix(".resync_tmp.mp4")
                # If a legacy cached clip was ping-ponged (>=15s and >1.38x the clean voiceover duration),
                # keep ONLY its pure forward first half so reversed frames NEVER sneak into the resynced clip!
                forward_cap = (cached_dur * 0.5) if (cached_dur >= 15.0 and cached_dur > dur * 1.38) else None
                _normalize_video_clip_exact(
                    out_mp4,
                    resync_tmp,
                    w=target_w,
                    h=target_h,
                    fps=cfg.fps,
                    exact_frames=n_frames,
                    trim_source_sec=forward_cap,
                )
                resync_tmp.replace(out_mp4)
                p, src = out_mp4, "cached_ai_cinema(resynced)"
            else:
                p, src = out_mp4, "cached_ai_cinema"
        else:
            if render_quality == "fast_studio_preview":
                scene_quality = "fast_studio_preview"
            elif animate_scene_indices is not None:
                scene_quality = "full_omni_video" if sc.scene_index in animate_scene_indices else "ai_keyframes_kenburns"
            elif render_quality == "hybrid_cinema":
                scene_quality = "full_omni_video" if sc.scene_index in hybrid_hero_ids else "ai_keyframes_kenburns"
            else:
                scene_quality = render_quality
            matched_cast = match_scene_cast_references(sc, cast_entries, has_explicit_flags=has_explicit_char_flags)
            use_char_lock = bool(
                matched_cast
                or (
                    character_anchor_bytes
                    and _scene_mentions_character(
                        sc,
                        character_keywords,
                        has_explicit_flags=has_explicit_char_flags,
                    )
                )
            )
            p, src = _generate_ai_scene_visual(
                sc,
                out_mp4,
                topic=agent1.topic,
                niche=agent1.niche,
                duration_sec=dur,
                exact_frames=n_frames,
                aspect_ratio=target_ar,
                render_quality=scene_quality,
                force_ai_cinema=force_ai_cinema,
                cinema_preset=cinema_preset,
                foley_out_wav=foley_wav,
                character_anchor_bytes=character_anchor_bytes,
                character_bible=effective_character_bible,
                use_character_anchor=use_char_lock,
                cast_reference_items=matched_cast,
                approved_keyframe_path=approved_kf if approved_kf.exists() else None,
                image_animation_style=image_animation_style,
                nano_banana_tier=nano_banana_tier,
                flow_mcp_url=flow_mcp_url,
                project_id=project_id,
                cost_limit_usd=cost_limit_usd,
                database=database,
                config=cfg,
            )
        # Apply optional presenter PIP badge cleanly on Opening Hook (Scene 1) & Final Outro scene
        if host_pip_png and sc.scene_index in (1, total_scenes):
            pip_mp4 = clips_16_dir / f"scene_{sc.scene_index:03d}_vis_pip.mp4"
            _overlay_host_pip_on_clip(p, host_pip_png, pip_mp4, fps=cfg.fps, exact_frames=n_frames)
            p = pip_mp4
            src = f"{src}+host_pip"
        return sc.scene_index, p, src

    # Parallel visual normalization/generation bounded safely by eff_parallel & _FFMPEG_ENCODE_LOCK semaphore
    gc.collect()
    if needs_ai_visuals and render_quality in ("ai_keyframes_kenburns", "hybrid_cinema", "full_omni_video"):
        # Cap character-locked AI image threads to 2 (3 otherwise) so Vertex RPM stays inside top-tier
        # Nano Banana models instead of 429-thrashing down to flash-lite and drifting character faces!
        vis_workers = max(1, min(2 if cast_entries else 3, eff_parallel))
    else:
        vis_workers = max(2, min(6, eff_parallel + 2)) if _DEFAULT_FFMPEG_CONCURRENCY > 1 else (1 if (reuse_existing_clips or using_sewn_master) else 2)
    engine_counts: Dict[str, int] = {}
    expected_lock_scenes: set = set()
    if cast_entries:
        for _sc in scenes:
            _mc = match_scene_cast_references(_sc, cast_entries, has_explicit_flags=has_explicit_char_flags)
            if _mc or (character_anchor_bytes and _scene_mentions_character(_sc, character_keywords, has_explicit_flags=has_explicit_char_flags)):
                expected_lock_scenes.add(_sc.scene_index)
    locked_ok_cnt = 0
    dropped_lock_scenes: List[int] = []
    with ThreadPoolExecutor(max_workers=vis_workers) as pool:
        futs = [pool.submit(_render_vis, sc) for sc in scenes]
        done_v = 0
        for fut in as_completed(futs):
            s_idx, vp, src = fut.result()
            visual_results[s_idx] = (vp, src)
            engine_counts[src] = engine_counts.get(src, 0) + 1
            if s_idx in expected_lock_scenes:
                if "ref_lock_dropped" in src:
                    dropped_lock_scenes.append(s_idx)
                elif any(t in src for t in ("ref_lock=", "verified_keyframe", "cached_", "flow_hero", "flow_0cr", "i2v")):
                    locked_ok_cnt += 1
            done_v += 1
            pct = int((done_v / float(total_scenes)) * 100)
            lock_suffix = ""
            if done_v == total_scenes and expected_lock_scenes:
                lock_suffix = f" · Character lock: {locked_ok_cnt}/{len(expected_lock_scenes)}"
                if dropped_lock_scenes:
                    logger.warning(
                        "Character lock dropped on scene(s) %s for project %s",
                        sorted(dropped_lock_scenes), project_id,
                    )
                    lock_suffix += f" ({len(dropped_lock_scenes)} dropped)"
            database.upsert_job(
                job_id=f"{project_id}_visuals_16x9",
                project_id=project_id,
                job_type="media_stage",
                scene_index=3,
                label=stage_defs[2][1],
                status="running" if done_v < total_scenes else "completed",
                progress_pct=pct,
                message=f"Scene {done_v}/{total_scenes} ready ({pct}%)" if done_v < total_scenes else f"{total_scenes} scenes ready{lock_suffix}",
            )

    # Upgrade any $0 offline fallback thumbnail with a real mid-scene hero frame from Stage 3!
    if (
        str(thumb_engine or "").startswith("local_studio_compositor")
        or str(t9_engine or "").startswith("local_studio_compositor")
    ) and visual_results:
        try:
            ordered_sc = sorted(
                scenes,
                key=lambda s: (
                    0 if getattr(s, "features_main_character", False) else 1,
                    0 if s.scene_index == 1 else (1 if "climax" in str(getattr(s, "beat_phase", "")).lower() else 2),
                    s.scene_index,
                ),
            )
            stage3_hero_bd: Optional[Path] = None
            ffmpeg_bd2 = imageio_ffmpeg.get_ffmpeg_exe()
            for cand_sc in ordered_sc[:4]:
                v_pair = visual_results.get(cand_sc.scene_index)
                if not v_pair:
                    continue
                vp_cand = Path(v_pair[0])
                if not (vp_cand.exists() and vp_cand.stat().st_size > 16384):
                    continue
                cand_dur = max(1.0, float(voice_results.get(cand_sc.scene_index, (None, 4.0, ""))[1]))
                seek_t = max(0.8, min(cand_dur * 0.48, cand_dur - 0.5))
                out_bd = renders_dir / "_stage3_hero_backdrop.png"
                subprocess.run(
                    [ffmpeg_bd2, "-y", "-ss", f"{seek_t:.2f}", "-i", str(vp_cand), "-frames:v", "1", str(out_bd)],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                if out_bd.exists() and out_bd.stat().st_size > 8192:
                    with Image.open(out_bd) as im_chk:
                        rgb_chk = im_chk.convert("RGB").resize((64, 64))
                        avg_luma = sum(sum(px) for px in rgb_chk.getdata()) / float(64 * 64 * 3)
                    if avg_luma >= 14.0:
                        stage3_hero_bd = out_bd
                        break
            if stage3_hero_bd is not None:
                if str(t9_engine or "").startswith("local_studio_compositor"):
                    t9_up, t9_engine = generate_high_ctr_thumbnail(
                        t9_dest,
                        topic=agent1.topic,
                        niche=agent1.niche,
                        headline=agent1.thumbnail_hook_headline,
                        badge_label=agent1.thumbnail_badge_label,
                        bottom_hook=getattr(agent1, "thumbnail_bottom_hook", ""),
                        graphic_concept=agent1.thumbnail_graphic_concept,
                        include_creator_avatar=include_avatar_in_thumbnail,
                        avatar_mode=avatar_thumbnail_mode,
                        creator_side=creator_side,
                        config=cfg,
                        use_ai_image_api=False,
                        custom_backdrop_path=stage3_hero_bd,
                        cinema_preset=cinema_preset,
                        aspect_ratio="9:16",
                    )
                    thumb_9x16_path_str = str(t9_up)
                    if is_short_only:
                        thumb_engine = t9_engine
                if (not is_short_only) and str(thumb_engine or "").startswith("local_studio_compositor"):
                    thumb_path, thumb_engine = generate_high_ctr_thumbnail(
                        thumb_path,
                        topic=agent1.topic,
                        niche=agent1.niche,
                        headline=agent1.thumbnail_hook_headline,
                        badge_label=agent1.thumbnail_badge_label,
                        bottom_hook=getattr(agent1, "thumbnail_bottom_hook", ""),
                        graphic_concept=agent1.thumbnail_graphic_concept,
                        include_creator_avatar=include_avatar_in_thumbnail,
                        avatar_mode=avatar_thumbnail_mode,
                        creator_side=creator_side,
                        config=cfg,
                        use_ai_image_api=False,
                        custom_backdrop_path=stage3_hero_bd,
                        cinema_preset=cinema_preset,
                        aspect_ratio="16:9",
                    )
        except Exception as _st3_th_exc:
            logger.debug("Stage 3 hero thumbnail upgrade skipped: %s", _st3_th_exc)

    # ------------------------------------------------------------------
    # STAGE 3B: Universal Comic-Style Speech Bubbles (DharmaGatha + ANY Future Comic Channel!)
    # ------------------------------------------------------------------
    if (
        (not is_short_only)
        and enable_comic_dialogue_bubbles
        and allow_character_cast
        and is_stylized_animation_preset(cinema_preset)
        and scene_speaker_segments
    ):
        try:
            from render_engine.comic_dialogue_bubble import (
                composite_comic_bubbles_on_clip,
                extract_frame_for_vision,
                get_character_bubble_style,
                locate_speaking_character_xy,
                render_comic_dialogue_overlays,
            )

            _narrator_set = {"narrator", "sutradhar", "सूत्रधार", "storyteller", "host", "voiceover", "vo"}
            bubble_tasks: List[Dict[str, Any]] = []
            bubble_dir = renders_dir / "comic_bubbles"
            for sc in scenes:
                segs = scene_speaker_segments.get(sc.scene_index) or []
                vp_sc = Path(visual_results[sc.scene_index][0])
                if not vp_sc.exists():
                    continue
                for s_i, sg in enumerate(segs):
                    if sg.get("is_native_lipsync"):
                        continue
                    raw_spk = str(sg.get("raw_speaker") or sg.get("speaker") or "").strip().strip('"\'“”[]`')
                    txt_d = str(sg.get("text") or "").strip()
                    if not raw_spk or not txt_d or raw_spk.lower() in _narrator_set:
                        continue
                    src_img_cand = None
                    for cand_p in (
                        clips_16_dir / f"scene_{sc.scene_index:03d}_vis.png",
                        clips_16_dir / f"scene_{sc.scene_index:03d}_keyframe.png",
                    ):
                        if cand_p.exists():
                            src_img_cand = cand_p
                            break
                    if src_img_cand is None and sc.custom_asset_path and Path(sc.custom_asset_path).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                        if Path(sc.custom_asset_path).exists():
                            src_img_cand = Path(sc.custom_asset_path)
                    if src_img_cand is None:
                        src_img_cand = extract_frame_for_vision(vp_sc, bubble_dir / f"s{sc.scene_index:03d}_frame.png", at_sec=max(0.2, float(sg.get("start_sec", 0.2))))
                    bubble_tasks.append({
                        "scene_index": sc.scene_index,
                        "seg_ref": sg,
                        "seg_idx": s_i,
                        "raw_speaker": raw_spk,
                        "text": txt_d,
                        "img_path": src_img_cand,
                        "start_sec": max(0.08, float(sg.get("start_sec", 0.0))),
                        "end_sec": min(scene_frame_counts[sc.scene_index] / float(cfg.fps) - 0.08, float(sg.get("end_sec", 2.0)) + 0.12),
                        "out_png": bubble_dir / f"s{sc.scene_index:03d}_b{s_i:02d}.png",
                    })

            if bubble_tasks:
                bubble_dir.mkdir(parents=True, exist_ok=True)

                def _locate_one(bt: Dict[str, Any]) -> Dict[str, Any]:
                    loc = (
                        locate_speaking_character_xy(bt["img_path"], bt["raw_speaker"], config=cfg)
                        if bt["img_path"] is not None
                        else {"target_x": 0.5, "target_y": 0.28, "placement": "top_left"}
                    )
                    st_b = get_character_bubble_style(bt["raw_speaker"], agent1.language_tone)
                    return {
                        "out_png": str(bt["out_png"].resolve()),
                        "width": target_w,
                        "height": target_h,
                        "speaker_label": st_b["label"],
                        "dialogue_text": bt["text"],
                        "accent_color": st_b["accent"],
                        "target_x": loc["target_x"],
                        "target_y": loc["target_y"],
                        "placement": loc["placement"],
                        "max_width": int(round(560 * (target_w / 1920.0))),
                    }

                with ThreadPoolExecutor(max_workers=min(4, len(bubble_tasks))) as loc_pool:
                    specs_batch = list(loc_pool.map(_locate_one, bubble_tasks))
                render_comic_dialogue_overlays(specs_batch)

                # Group rendered bubbles per scene and composite in ONE FFmpeg pass per scene!
                by_scene: Dict[int, List[Tuple[Path, float, float, Dict[str, Any]]]] = {}
                for bt in bubble_tasks:
                    if bt["out_png"].exists():
                        by_scene.setdefault(bt["scene_index"], []).append(
                            (bt["out_png"], bt["start_sec"], bt["end_sec"], bt["seg_ref"])
                        )
                for s_idx, items in by_scene.items():
                    base_v = Path(visual_results[s_idx][0])
                    out_v = clips_16_dir / f"scene_{s_idx:03d}_vis_bubbled.mp4"
                    composite_comic_bubbles_on_clip(
                        base_v,
                        [(p, st_s, en_s) for p, st_s, en_s, _ in items],
                        out_v,
                        fps=cfg.fps,
                    )
                    if out_v.exists() and out_v.stat().st_size > 4096:
                        out_v.replace(base_v)
                        for _, _, _, sg_r in items:
                            sg_r["has_comic_bubble"] = True
                logger.info("Applied %d comic speech bubbles across %d scene(s).", len(bubble_tasks), len(by_scene))
        except Exception as _cb_exc:
            logger.warning("Comic speech bubble overlay skipped: %s", _cb_exc)

    # ------------------------------------------------------------------
    # STAGE 4: Topic-Matched Lyria Film Score + Frame-Synced Foley SFX + Smooth RMS Mixing (Zero Cut-Ting!)
    # ------------------------------------------------------------------
    effective_duck_db = float(bgm_duck_db) if bgm_duck_db is not None else float(cfg.bgm_duck_db)
    effective_native_foley_db = (
        float(native_foley_duck_db)
        if native_foley_duck_db is not None
        else float(getattr(cfg, "native_foley_duck_db", -10.0))
    )
    database.upsert_job(
        job_id=f"{project_id}_bgm_mix",
        project_id=project_id,
        job_type="media_stage",
        scene_index=4,
        label=stage_defs[3][1],
        status="running",
        progress_pct=20,
        message="Composing background music & balancing sound effects...",
    )
    bgm_stem_path = audio_dir / "topic_film_score_bgm.wav"
    scene_audio_timeline = [
        {
            "scene_index": sc.scene_index,
            "start_sec": scene_offsets[sc.scene_index],
            "duration_sec": voice_results[sc.scene_index][1],
            "beat_phase": sc.beat_phase,
            "chapter_label": sc.chapter_label,
            "voiceover_text": sc.voiceover_text,
            "visual_prompt": sc.visual_prompt_veo_omni,
            "sfx_cue": sc.sfx_cue,
        }
        for sc in scenes
    ]
    proj_rec_bgm = database.get_project(project_id) if project_id else None
    bgm_channel_id = str((proj_rec_bgm or {}).get("target_channel_id") or "").strip()
    bgm_kwargs: Dict[str, Any] = {
        "topic": agent1.topic,
        "niche": agent1.niche,
        "bgm_style_reference": agent1.bgm_style_reference,
        "duration_sec": total_actual_duration,
        "bgm_preset": bgm_preset,
        "custom_bgm_path": Path(custom_bgm_path) if custom_bgm_path else None,
        "scene_timeline": scene_audio_timeline,
        "config": cfg,
        "use_lyria_api": effective_use_lyria,
    }
    if bgm_channel_id:
        bgm_kwargs["channel_id"] = bgm_channel_id
        bgm_kwargs["reuse_channel_bgm_pool"] = bool(reuse_channel_bgm_pool)
    generate_niche_bgm_stem(bgm_stem_path, **bgm_kwargs)
    bgm_engine_note = (
        bgm_stem_path.with_suffix(".engine.txt").read_text(encoding="utf-8").strip()
        if bgm_stem_path.with_suffix(".engine.txt").exists()
        else "topic_score"
    )

    all_words_16x9: List[TimedWord] = []
    master_audio_paths: Dict[int, Path] = {}
    scene_artifacts: List[RenderedSceneArtifact] = []
    synced_events_foley_cnt = 0
    native_foley_cnt = 0
    cinema_foley_cnt = 0

    from backend.channel_blueprints import infer_sfx_profile_from_context

    eff_sfx_prof = infer_sfx_profile_from_context(
        language_tone=agent1.language_tone,
        niche=agent1.niche,
        bgm_preset=bgm_preset,
    )

    def _mix_one_scene(sc: SceneClipSpec) -> Dict[str, Any]:
        wav_p, actual_dur, _ = voice_results[sc.scene_index]
        offset = scene_offsets[sc.scene_index]
        master_wav = audio_dir / f"scene_{sc.scene_index:03d}_master.wav"

        active_foley: Optional[Path] = None
        active_foley_db = -20.0
        foley_kind = "none"
        if enable_foley_sfx:
            events_sidecar: Optional[Path] = None
            cap_str = (sc.custom_asset_path or "").strip()
            if cap_str:
                cand_ev = Path(cap_str).with_suffix(".events.json")
                if cand_ev.exists() and cand_ev.stat().st_size > 16:
                    events_sidecar = cand_ev

            if events_sidecar is not None:
                events_wav = audio_dir / f"scene_{sc.scene_index:03d}_foley_events.wav"
                created_ev = synthesize_synced_events_foley(
                    events_sidecar,
                    events_wav,
                    target_duration_sec=actual_dur,
                    scene_index=sc.scene_index,
                )
                if created_ev is not None:
                    active_foley = created_ev
                    active_foley_db = -18.5
                    foley_kind = "events"

            if active_foley is None and sc.scene_index not in native_lipsync_scenes:
                native_f = audio_dir / f"scene_{sc.scene_index:03d}_foley_native.wav"
                if native_f.exists() and native_f.stat().st_size > 2048:
                    active_foley = native_f
                    active_foley_db = effective_native_foley_db
                    foley_kind = "native"
                else:
                    synth_f = audio_dir / f"scene_{sc.scene_index:03d}_foley_cinema.wav"
                    created_f = synthesize_scene_foley_fallback(
                        synth_f,
                        sfx_cue=sc.sfx_cue,
                        visual_prompt=sc.visual_prompt_veo_omni,
                        duration_sec=actual_dur,
                        scene_index=sc.scene_index,
                        beat_phase=sc.beat_phase,
                        voiceover_text=sc.voiceover_text,
                        sfx_profile=eff_sfx_prof,
                    )
                    if created_f is not None:
                        active_foley = created_f
                        foley_kind = "cinema"

        n_frames = scene_frame_counts[sc.scene_index]
        exact_audio_samples = int(round(n_frames * (24000.0 / float(cfg.fps))))
        mix_scene_master_audio(
            wav_p,
            bgm_stem_path,
            master_wav,
            bgm_offset_sec=offset,
            target_duration_sec=actual_dur,
            exact_samples=exact_audio_samples,
            duck_db=effective_duck_db,
            foley_wav_path=active_foley,
            foley_db=active_foley_db,
            add_cut_sfx=False,
        )

        spk_segs_s = scene_speaker_segments.get(sc.scene_index)
        if spk_segs_s:
            # Skip bottom burned subtitles for lines that already appear inside an on-screen comic speech bubble!
            sub_segs = [sg for sg in spk_segs_s if not sg.get("has_comic_bubble")]
            words = extract_multi_speaker_word_timestamps(
                sub_segs,
                scene_start_offset_sec=offset,
                scene_id=sc.scene_index,
            ) if sub_segs else []
        else:
            words = extract_scene_word_timestamps(
                wav_p,
                sc.voiceover_text,
                scene_start_offset_sec=offset,
                scene_duration_sec=actual_dur,
                scene_id=sc.scene_index,
                config=cfg,
                use_cloud_transcribe=False,
            )
        return {
            "scene_index": sc.scene_index,
            "master_wav": master_wav,
            "actual_dur": actual_dur,
            "words": words,
            "foley_kind": foley_kind,
        }

    mix_workers = max(1, min(4, eff_parallel, len(scenes)))
    mix_results_by_idx: Dict[int, Dict[str, Any]] = {}
    if mix_workers <= 1:
        for sc in scenes:
            r = _mix_one_scene(sc)
            mix_results_by_idx[r["scene_index"]] = r
    else:
        with ThreadPoolExecutor(max_workers=mix_workers) as mix_pool:
            futs_m = [mix_pool.submit(_mix_one_scene, sc) for sc in scenes]
            for fm in as_completed(futs_m):
                r = fm.result()
                mix_results_by_idx[r["scene_index"]] = r

    for sc in scenes:
        r = mix_results_by_idx[sc.scene_index]
        master_audio_paths[sc.scene_index] = r["master_wav"]
        if r["foley_kind"] == "events":
            synced_events_foley_cnt += 1
        elif r["foley_kind"] == "native":
            native_foley_cnt += 1
        elif r["foley_kind"] == "cinema":
            cinema_foley_cnt += 1
        all_words_16x9.extend(r["words"])
        scene_artifacts.append(
            RenderedSceneArtifact(
                scene_index=sc.scene_index,
                audio_path=str(r["master_wav"]),
                actual_audio_duration_sec=round(float(r["actual_dur"]), 2),
                visual_path=str(visual_results[sc.scene_index][0]),
                asset_source=visual_results[sc.scene_index][1],
            )
        )

    foley_msg = (
        f"Music & frame-synced animation SFX mixed ({synced_events_foley_cnt} scene(s))"
        if synced_events_foley_cnt > 0
        else "Music & sound effects mixed"
    )
    database.upsert_job(
        job_id=f"{project_id}_bgm_mix",
        project_id=project_id,
        job_type="media_stage",
        scene_index=4,
        label=stage_defs[3][1],
        status="completed",
        progress_pct=100,
        message=foley_msg,
    )

    # ------------------------------------------------------------------
    # STAGE 5 / 6: Assemble Final Video(s) + Continuous 44.1kHz Stereo Audio + Active `.ass` Subtitles
    # ------------------------------------------------------------------
    gc.collect()
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    vid_16_list: List[Path] = []
    aud_16_list: List[Path] = []
    for sc in scenes:
        vid_16_list.append(visual_results[sc.scene_index][0])
        aud_16_list.append(master_audio_paths[sc.scene_index])

    final_16x9_mp4_str = ""
    ass_16_path_str = ""
    extra_shorts_list: List[Dict[str, Any]] = []

    if is_short_only:
        # STANDALONE SHORT-ONLY PIPELINE: Stitch ALL native 1080x1920 vertical scenes directly into OMNI_SHORTS_9x16.mp4!
        database.upsert_job(
            job_id=f"{project_id}_assemble_9x16",
            project_id=project_id,
            job_type="media_stage",
            scene_index=5,
            label=stage_defs[4][1],
            status="running",
            progress_pct=35,
            message="Combining vertical 9:16 scenes, audio & captions into standalone Short...",
        )
        full_master_9_wav = renders_dir / "master_audio_9x16.wav"
        concat_wav_segments(aud_16_list, full_master_9_wav)

        concat_9_lines = []
        for sc, vp in zip(scenes, vid_16_list):
            exact_d = scene_frame_counts[sc.scene_index] / float(cfg.fps)
            concat_9_lines.append(f"file '{vp.resolve().as_posix()}'")
            concat_9_lines.append(f"duration {exact_d:.6f}")
        concat_9_txt = renders_dir / "concat_9x16.txt"
        concat_9_txt.write_text("\n".join(concat_9_lines) + "\n", encoding="utf-8")

        ass_9_path = renders_dir / "subtitles_9x16.ass"
        write_active_highlight_ass_file(all_words_16x9, ass_9_path, aspect_ratio="9:16")

        final_9x16_mp4 = renders_dir / "OMNI_SHORTS_9x16.mp4"
        _mux_continuous_audio_and_burn_ass(
            concat_9_txt,
            full_master_9_wav,
            ass_9_path,
            final_9x16_mp4,
            fps=cfg.fps,
            is_concat_list=True,
            burn_subtitles=bool(burn_subtitles),
        )
        short_cursor = total_actual_duration
        short_hook_text = (scenes[0].voiceover_text if scenes else agent1.hook_script_0_45s).strip()
        database.upsert_job(
            job_id=f"{project_id}_assemble_9x16",
            project_id=project_id,
            job_type="media_stage",
            scene_index=5,
            label=stage_defs[4][1],
            status="completed",
            progress_pct=100,
            message=f"Standalone Vertical Short ready ({format_timestamp(total_actual_duration)})",
            output_path=str(final_9x16_mp4),
        )
    else:
        database.upsert_job(
            job_id=f"{project_id}_assemble_16x9",
            project_id=project_id,
            job_type="media_stage",
            scene_index=5,
            label=stage_defs[4][1],
            status="running",
            progress_pct=30,
            message="Combining scenes, audio & captions into Full HD video...",
        )

        # Seamless single continuous PCM master track (exact sample-locked to video frames!)
        # Insert Channel Theme Intro Bumper cleanly between Scene 1 (Hook) & Scene 2 (Main Content)!
        full_master_16_wav = renders_dir / "master_audio_16x9.wav"
        stitched_aud_16: List[Path] = []
        concat_16_lines: List[str] = []
        for pos_s, (sc, vp, ap) in enumerate(zip(scenes, vid_16_list, aud_16_list)):
            if pos_s == 1 and intro_mp4_path and intro_wav_path and intro_frames > 0:
                safe_intro_mp4 = _ensure_concat_safe_clip(
                    intro_mp4_path,
                    renders_dir / "intro_concat_safe.mp4",
                    fps=cfg.fps,
                    width=target_w,
                    height=target_h,
                )
                stitched_aud_16.append(intro_wav_path)
                concat_16_lines.append(f"file '{safe_intro_mp4.resolve().as_posix()}'")
                concat_16_lines.append(f"duration {intro_frames / float(cfg.fps):.6f}")
            stitched_aud_16.append(ap)
            exact_d = scene_frame_counts[sc.scene_index] / float(cfg.fps)
            concat_16_lines.append(f"file '{vp.resolve().as_posix()}'")
            concat_16_lines.append(f"duration {exact_d:.6f}")

        concat_wav_segments(stitched_aud_16, full_master_16_wav)
        flash_cuts_16: List[float] = []
        if intro_mp4_path and intro_wav_path and intro_frames > 0 and len(scenes) >= 2:
            t_cut_in = scene_frame_counts[scenes[0].scene_index] / float(cfg.fps)
            t_cut_out = t_cut_in + (intro_frames / float(cfg.fps))
            flash_cuts_16 = [t_cut_in, t_cut_out]
            try:
                from render_engine.channel_intro import overlay_intro_flash_sfx_on_wav

                overlay_intro_flash_sfx_on_wav(full_master_16_wav, flash_cuts_16, sr=24000)
            except Exception as _sfx_exc:
                logger.warning("Intro flash whoosh SFX overlay skipped: %s", _sfx_exc)
        concat_16_txt = renders_dir / "concat_16x9.txt"
        concat_16_txt.write_text("\n".join(concat_16_lines) + "\n", encoding="utf-8")

        ass_16_path = renders_dir / "subtitles_16x9.ass"
        write_active_highlight_ass_file(all_words_16x9, ass_16_path, aspect_ratio="16:9")

        final_16x9_mp4 = renders_dir / "OMNI_FINAL_16x9_1080p.mp4"
        _mux_continuous_audio_and_burn_ass(
            concat_16_txt,
            full_master_16_wav,
            ass_16_path,
            final_16x9_mp4,
            fps=cfg.fps,
            is_concat_list=True,
            burn_subtitles=bool(burn_subtitles),
            flash_cut_times=flash_cuts_16,
            width=target_w,
            height=target_h,
        )
        # Apply Mid-Video Bottom-Right SUBSCRIBE + Ringing Bell + Thick Red Arrow CTA Overlay on all long-form videos!
        if (not is_short_only) and enable_subscribe_cta_overlay and total_actual_duration >= 90.0:
            try:
                from render_engine.subscribe_cta_overlay import composite_subscribe_cta_on_video

                cta_ch_name = (
                    (channel_title_override or "").strip()
                    or str((database.get_project(project_id) or {}).get("target_channel_title") or "").strip()
                    or ("DharmaGatha" if is_dharmagatha_channel(agent1.topic, agent1.niche) else "Our Channel")
                )
                cta_is_hi = ("hindi" in (agent1.language_tone or "").lower()) or ("hinglish" in (agent1.language_tone or "").lower())
                # Aim cleanly at the mid-video Micro_Retention_Loop scene (or ~48% mark if none tagged)
                cta_start = total_actual_duration * 0.48
                cursor_cta = 0.0
                for pos_c, sc_c in enumerate(scenes):
                    if pos_c == 1 and intro_frames > 0:
                        cursor_cta += intro_frames / float(cfg.fps)
                    sc_dur_c = scene_frame_counts[sc_c.scene_index] / float(cfg.fps)
                    if "micro_retention" in str(sc_c.beat_phase or "").lower() and cursor_cta >= total_actual_duration * 0.28:
                        cta_start = cursor_cta + 0.5
                        break
                    cursor_cta += sc_dur_c
                cta_start = max(12.0, min(total_actual_duration - 10.0, cta_start))
                composite_subscribe_cta_on_video(
                    final_16x9_mp4,
                    final_16x9_mp4,
                    start_sec=cta_start,
                    channel_name=cta_ch_name,
                    is_hindi=cta_is_hi,
                    duration_sec=6.5,
                    fps=cfg.fps,
                    width=target_w,
                    height=target_h,
                )
                logger.info("Applied mid-video Subscribe+Bell+Arrow CTA overlay at %.1fs for %s", cta_start, cta_ch_name)
            except Exception as _cta_exc:
                logger.warning("Subscribe CTA overlay skipped: %s", _cta_exc)
        final_16x9_mp4_str = str(final_16x9_mp4)
        ass_16_path_str = str(ass_16_path)
        database.upsert_job(
            job_id=f"{project_id}_assemble_16x9",
            project_id=project_id,
            job_type="media_stage",
            scene_index=5,
            label=stage_defs[4][1],
            status="completed",
            progress_pct=100,
            message=f"Full HD ready ({format_timestamp(total_actual_duration)})",
            output_path=str(final_16x9_mp4),
        )

        # ------------------------------------------------------------------
        # STAGE 6: 9:16 Companion Short (40–55s "80%-Payoff" Bridge Short on US channels; 12–20s Hook on Comic)
        # ------------------------------------------------------------------
        short_hook_text = _resolve_short_hook_script(agent1, agent2, cfg, allow_llm=not is_zero_cost_mode)
        is_bridge_short = len(short_hook_text.split()) >= 58
        database.upsert_job(
            job_id=f"{project_id}_assemble_9x16",
            project_id=project_id,
            job_type="media_stage",
            scene_index=6,
            label=stage_defs[5][1],
            status="running",
            progress_pct=30,
            message=("Crafting 45s 80%-payoff Bridge Short..." if is_bridge_short else "Crafting 10–20s viral curiosity hook Short..."),
        )
        raw_short_vo_wav = audio_dir / "shorts_hook_voice_raw.wav"
        short_vo_wav, raw_short_vo_dur, _ = synthesize_scene_voiceover(
            short_hook_text,
            short_hook_text,
            raw_short_vo_wav,
            language_tone=agent1.language_tone,
            target_duration_sec=(46.0 if is_bridge_short else 15.0),
            config=cfg,
            prefer_fast_local_tts=prefer_fast_local_tts,
            tts_engine_preference=tts_engine_preference,
            flow_mcp_url=flow_mcp_url,
            delivery_mode=("standard" if is_bridge_short else "hook_climax_hype"),
        )
        fitted_short_vo_wav = audio_dir / "shorts_hook_voice_fit.wav"
        eff_short_max_sec = 55.5 if is_bridge_short else 19.2
        eff_short_min_sec = 32.0 if is_bridge_short else 10.5
        short_vo_wav, fitted_vo_dur = _fit_wav_to_max_duration(short_vo_wav, fitted_short_vo_wav, max_sec=eff_short_max_sec)
        min_short_frames = int(round(eff_short_min_sec * cfg.fps))
        max_short_frames = int(round((eff_short_max_sec + 0.4) * cfg.fps))
        short_total_frames = max(
            min_short_frames,
            min(max_short_frames, int(math.ceil((fitted_vo_dur + 0.45) * cfg.fps))),
        )
        short_cursor = short_total_frames / float(cfg.fps)

        # If user uploaded 1–3 native 9:16 vertical Flow Short clip(s), use them directly (zero 16:9 side-cropping!);
        # otherwise auto-select 3 highest-impact rapid-cut scenes from the 16:9 project.
        valid_custom_shorts = [
            Path(sp) for sp in (custom_short_video_paths or [])
            if sp and Path(sp).exists() and Path(sp).stat().st_size > 16384
        ]
        vid_9_list: List[Path] = []
        concat_9_lines = []
        if valid_custom_shorts:
            num_cuts = len(valid_custom_shorts)
            base_cut_frames = short_total_frames // num_cuts
            cut_frame_allocs = [base_cut_frames] * num_cuts
            cut_frame_allocs[-1] += short_total_frames - sum(cut_frame_allocs)
            for cut_idx, (src_9_p, cut_frames) in enumerate(zip(valid_custom_shorts, cut_frame_allocs), start=1):
                seg_9 = clips_9_dir / f"short_vid_{cut_idx:02d}_custom9x16.mp4"
                cut_dur_sec = cut_frames / float(cfg.fps)
                _normalize_video_clip_exact(
                    src_9_p,
                    seg_9,
                    w=1080,
                    h=1920,
                    fps=cfg.fps,
                    exact_frames=cut_frames,
                    trim_source_sec=cut_dur_sec,
                )
                vid_9_list.append(seg_9)
                concat_9_lines.append(f"file '{seg_9.resolve().as_posix()}'")
                concat_9_lines.append(f"duration {cut_dur_sec:.6f}")
        else:
            short_candidates: List[SceneClipSpec] = []
            seen_sids: set = set()
            for sc_c in (
                [s for s in scenes if s.beat_phase == "Visual_Hook_0_45s"][:2]
                + [s for s in scenes if s.beat_phase == "Climax_Aha"][:2]
                + scenes[:3]
            ):
                if sc_c.scene_index not in seen_sids:
                    seen_sids.add(sc_c.scene_index)
                    short_candidates.append(sc_c)
                if len(short_candidates) >= 3:
                    break
            if not short_candidates:
                short_candidates = scenes[:1]

            # Split total frames cleanly across the 3 rapid-fire visual cuts (exact frame sum == short_total_frames!)
            num_cuts = len(short_candidates)
            base_cut_frames = short_total_frames // num_cuts
            cut_frame_allocs = [base_cut_frames] * num_cuts
            cut_frame_allocs[-1] += short_total_frames - sum(cut_frame_allocs)

            for cut_idx, (sc, cut_frames) in enumerate(zip(short_candidates, cut_frame_allocs), start=1):
                vis_16 = visual_results[sc.scene_index][0]
                seg_9 = clips_9_dir / f"short_vid_{cut_idx:02d}_s{sc.scene_index:03d}.mp4"
                cut_dur_sec = cut_frames / float(cfg.fps)
                _normalize_video_clip_exact(
                    vis_16,
                    seg_9,
                    w=1080,
                    h=1920,
                    fps=cfg.fps,
                    exact_frames=cut_frames,
                    trim_source_sec=cut_dur_sec,
                )
                vid_9_list.append(seg_9)
                concat_9_lines.append(f"file '{seg_9.resolve().as_posix()}'")
                concat_9_lines.append(f"duration {cut_dur_sec:.6f}")

        # Mix punchy hook narration + topic-matched film score to exact sample lock
        full_master_9_wav = renders_dir / "master_audio_9x16.wav"
        exact_short_samples = int(round(short_total_frames * (24000.0 / float(cfg.fps))))
        mix_scene_master_audio(
            short_vo_wav,
            bgm_stem_path,
            full_master_9_wav,
            bgm_offset_sec=0.0,
            target_duration_sec=short_cursor,
            exact_samples=exact_short_samples,
            duck_db=effective_duck_db,
            foley_wav_path=None,
            add_cut_sfx=False,
        )

        short_words = extract_scene_word_timestamps(
            short_vo_wav,
            short_hook_text,
            scene_start_offset_sec=0.0,
            scene_duration_sec=min(short_cursor, fitted_vo_dur + 0.15),
            scene_id=1,
            config=cfg,
            use_cloud_transcribe=False,
        )

        concat_9_txt = renders_dir / "concat_9x16.txt"
        concat_9_txt.write_text("\n".join(concat_9_lines) + "\n", encoding="utf-8")

        ass_9_path = renders_dir / "subtitles_9x16.ass"
        write_active_highlight_ass_file(short_words, ass_9_path, aspect_ratio="9:16")

        final_9x16_mp4 = renders_dir / "OMNI_SHORTS_9x16.mp4"
        _mux_continuous_audio_and_burn_ass(
            concat_9_txt,
            full_master_9_wav,
            ass_9_path,
            final_9x16_mp4,
            fps=cfg.fps,
            is_concat_list=True,
            burn_subtitles=bool(burn_subtitles),
        )

        # Default 3 Shorts Pack: 1 Hook Short (10–20s) + 2 Detail Shorts (35s each) extracted in parallel from the 16:9 master
        req_extra_shorts = max(0, min(10, int(2 if extra_shorts_count is None else extra_shorts_count)))
        if req_extra_shorts > 0 and final_16x9_mp4.exists() and final_16x9_mp4.stat().st_size > 16384:
            database.upsert_job(
                job_id=f"{project_id}_assemble_9x16",
                project_id=project_id,
                job_type="media_stage",
                scene_index=6,
                label=stage_defs[5][1],
                status="running",
                progress_pct=65,
                message=f"Hook Short done — extracting {req_extra_shorts} Detail Short(s) in parallel...",
            )
            try:
                from backend.zero_cost_studio import extract_viral_shorts_from_long_video

                extra_out_dir = renders_dir / "openshorts"
                extra_out_dir.mkdir(parents=True, exist_ok=True)
                # Remove stale openshort_*.mp4 clips from previous runs with a different count
                for stale_sh in extra_out_dir.glob("openshort_*.mp4"):
                    stale_sh.unlink(missing_ok=True)

                has_diagram_clips = bool(
                    tutorial_video_mode
                    or any(
                        "threejs" in str(v_src).lower() or str(v_p).endswith("_threejs.mp4")
                        for v_p, v_src in visual_results.values()
                    )
                )
                eff_sh_framing = (
                    ("blur_pillar" if has_diagram_clips else "center_crop")
                    if str(extra_shorts_framing or "auto").strip().lower() == "auto"
                    else str(extra_shorts_framing)
                )
                skip_open = min(22.0, max(intro_dur_sec + (scene_frame_counts.get(scenes[0].scene_index, 0) / float(cfg.fps)) if scenes else 0.0, total_actual_duration * 0.12)) if total_actual_duration > 48.0 else 0.0
                extra_shorts_list = extract_viral_shorts_from_long_video(
                    final_16x9_mp4,
                    extra_out_dir,
                    agent2=agent2,
                    num_shorts=req_extra_shorts,
                    clip_duration_sec=max(12.0, min(58.0, float(extra_short_duration_sec or 35.0))),
                    framing_mode=eff_sh_framing,
                    burn_captions=(not bool(burn_subtitles)),
                    fps=cfg.fps,
                    skip_opening_sec=skip_open,
                    max_workers=max(1, min(3, eff_parallel)),
                    topic_title=(agent1.selected_title or agent1.topic),
                )
            except Exception as ex_sh:
                logger.warning("Detail Shorts extraction skipped due to error: %s", ex_sh)

        sh_done_msg = (
            f"3-Short Pack ready: 1 Hook Short ({short_cursor:.1f}s) + {len(extra_shorts_list)} Detail Short(s)!"
            if len(extra_shorts_list) == 2
            else (
                f"1 Hook Short ({short_cursor:.1f}s) + {len(extra_shorts_list)} Detail Short(s) ready!"
                if extra_shorts_list
                else f"Hook Short ready ({short_cursor:.1f}s)"
            )
        )
        database.upsert_job(
            job_id=f"{project_id}_assemble_9x16",
            project_id=project_id,
            job_type="media_stage",
            scene_index=6,
            label=stage_defs[5][1],
            status="completed",
            progress_pct=100,
            message=sh_done_msg,
            output_path=str(final_9x16_mp4),
        )

    out = Agent3Output(
        project_dir=str(proj_dir),
        video_format=eff_video_format,  # type: ignore[arg-type]
        video_16x9_path=final_16x9_mp4_str,
        video_9x16_shorts_path=str(final_9x16_mp4),
        thumbnail_16x9_path=str(thumb_path),
        thumbnail_9x16_path=thumb_9x16_path_str,
        ass_subtitles_16x9_path=ass_16_path_str,
        ass_subtitles_9x16_path=str(ass_9_path),
        bgm_stem_path=str(bgm_stem_path),
        final_duration_sec=total_actual_duration,
        shorts_duration_sec=round(short_cursor, 2),
        short_hook_script=short_hook_text,
        scene_count_rendered=total_scenes,
        exact_chapters_text=exact_chapters_text,
        generation_mode="sewn_google_flow_enriched" if using_sewn_master else render_quality,
        scene_artifacts=scene_artifacts,
        extra_shorts=extra_shorts_list,
        intro_bumper_duration_sec=round(float(intro_dur_sec), 2),
        i_card_cue_sec=i_card_cue_sec,
        i_card_cue_label=i_card_cue_label,
    )
    out_dict = out.model_dump()
    database.update_project_stage(project_id, status="step3_rendered", agent3_data=out_dict)
    # Persist rendered deliverables in background to GCS + Google Drive (if connected)
    try:
        from storage.cloud_sync import upload_project_to_all_clouds

        upload_project_to_all_clouds(project_id, out_dict, db=database, blocking=False)
    except Exception:
        pass
    return out

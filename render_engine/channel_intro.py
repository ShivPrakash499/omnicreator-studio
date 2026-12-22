"""
OMNI STUDIO — Channel-Branded Theme Intro Bumper Generator (`render_engine/channel_intro.py`)
=============================================================================================
Generates a crisp, reusable 3.0-second 1920x1080 channel intro bumper (matching each channel's
exact visual theme & signature audio sting) that plays RIGHT AFTER the Scene 1 Cold-Open Hook
and BEFORE Scene 2 Main Content across all long-form videos for that channel!

- 0 credits, cached once per channel under `storage/channel_intros/<slug>_intro_v1.mp4` (+ `.wav`).
- Supports custom user-uploaded intros (`<slug>_custom_intro.mp4`): if present, automatically
  normalizes to exact frame-locked CFR H.264 + 24kHz mono PCM WAV so audio/subtitles stay 100% synced.
"""

from __future__ import annotations

import logging
import math
import subprocess
import wave
from pathlib import Path
from typing import Dict, Optional, Tuple

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from backend.config import sanitize_slug

logger = logging.getLogger("omni_studio.channel_intro")

INTRO_CACHE_VERSION = "v1"


def resolve_channel_intro_theme(channel_title: str, niche: str = "") -> Dict[str, object]:
    """Maps a channel title / niche into its cohesive visual & audio theme identity."""
    blob = f"{channel_title or ''} {niche or ''}".lower()
    if any(k in blob for k in ("corearc", "core arc", "system design", "coding", "software", "bytebytego", "fireship", "ai mechanics")):
        return {
            "theme_key": "corearc_tech",
            "display_name": (channel_title or "COREARC SYSTEMS").strip().upper()[:28],
            "tagline": "SYSTEM DESIGN  ·  AI  ·  ARCHITECTURE",
            "bg_top": (7, 16, 34),
            "bg_bot": (13, 30, 58),
            "accent": (56, 189, 248),     # Electric Cyan
            "secondary": (129, 140, 248), # Crisp Indigo
            "highlight": (253, 224, 71),  # Spark Gold
            "audio_style": "tech_chime",
        }
    if any(k in blob for k in ("macrocurve", "macro curve", "trading titans", "finance", "wealth", "invest", "macro", "tax", "stock")):
        return {
            "theme_key": "macrocurve_finance",
            "display_name": (channel_title or "MACROCURVE FINANCE").strip().upper()[:28],
            "tagline": "WEALTH  ·  ECONOMICS  ·  VISUALIZED",
            "bg_top": (6, 20, 22),
            "bg_bot": (11, 34, 38),
            "accent": (16, 185, 129),     # Emerald
            "secondary": (245, 158, 11),  # Gold
            "highlight": (254, 240, 138), # Bright Gold
            "audio_style": "finance_chord",
        }
    if any(k in blob for k in ("vectorlab", "vector lab", "topperslab", "topperlab", "physics", "engineering", "science", "stem", "3blue1brown")):
        return {
            "theme_key": "vectorlab_science",
            "display_name": (channel_title or "VECTORLAB 3D").strip().upper()[:28],
            "tagline": "PHYSICS  ·  ENGINEERING  ·  HOW IT WORKS",
            "bg_top": (7, 13, 32),
            "bg_bot": (15, 24, 54),
            "accent": (56, 189, 248),     # Sky Cyan
            "secondary": (250, 204, 21),  # Vector Gold
            "highlight": (192, 132, 252), # Quantum Violet
            "audio_style": "science_sparkle",
        }
    if any(k in blob for k in ("meridian", "historic", "geopolitic", "business case", "wendover", "polymatter", "supply chain")):
        return {
            "theme_key": "meridian_geo",
            "display_name": (channel_title or "MERIDIAN BRIEF").strip().upper()[:28],
            "tagline": "GEOPOLITICS  ·  GLOBAL SYSTEMS  ·  BRIEFINGS",
            "bg_top": (12, 19, 32),
            "bg_bot": (22, 33, 52),
            "accent": (245, 158, 11),     # Editorial Amber
            "secondary": (20, 184, 166),  # Map Teal
            "highlight": (248, 250, 252), # Crisp White
            "audio_style": "geo_pulse",
        }
    if any(k in blob for k in ("dharmagatha", "dharma", "mytholog", "devotional", "religious", "mahabharat", "ramayan", "krishna", "shiva", "hanuman")):
        return {
            "theme_key": "dharmagatha_mythic",
            "display_name": (channel_title or "DHARMAGATHA").strip().upper()[:28],
            "tagline": "TIMELESS EPICS  ·  SANATAN DHARMA",
            "bg_top": (26, 10, 8),
            "bg_bot": (54, 20, 12),
            "accent": (245, 158, 11),     # Saffron Gold
            "secondary": (239, 68, 68),   # Sacred Vermilion
            "highlight": (254, 240, 138), # Radiant Temple Gold
            "audio_style": "mythic_bell",
        }
    clean_nm = (channel_title or "OMNI CREATOR").strip().upper()[:28]
    return {
        "theme_key": "modern_studio",
        "display_name": clean_nm,
        "tagline": "VISUAL EXPLAINERS  ·  DEEP DIVES",
        "bg_top": (9, 15, 28),
        "bg_bot": (17, 27, 46),
        "accent": (56, 189, 248),
        "secondary": (245, 158, 11),
        "highlight": (255, 255, 255),
        "audio_style": "tech_chime",
    }


def _load_intro_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "assets/fonts/NotoSansDevanagari-Bold.ttf",
        ]
        if bold
        else [
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _ease_out_cubic(x: float) -> float:
    k = max(0.0, min(1.0, float(x)))
    return 1.0 - (1.0 - k) ** 3


def _ease_in_out_cubic(x: float) -> float:
    k = max(0.0, min(1.0, float(x)))
    return 4 * k * k * k if k < 0.5 else 1 - ((-2 * k + 2) ** 3) / 2


def _synthesize_intro_sting_wav(wav_path: Path, duration_sec: float, audio_style: str) -> Path:
    """Synthesizes a lush, bright, broadcast-grade 3.0s signature audio sting (24kHz mono PCM WAV)."""
    sr = 24000
    n = max(1, int(round(duration_sec * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)
    sig = np.zeros(n, dtype=np.float64)

    # Smooth opening whoosh sweep (0.0s -> 0.72s)
    rng = np.random.default_rng(42)
    noise = rng.normal(0.0, 1.0, n)
    # Simple moving-average low-pass for silky air whoosh
    kernel = np.ones(18, dtype=np.float64) / 18.0
    smooth_noise = np.convolve(noise, kernel, mode="same")
    whoosh_env = np.exp(-((t - 0.42) ** 2) / (2 * (0.20 ** 2)))
    sig += 0.14 * smooth_noise * whoosh_env

    if audio_style == "mythic_bell":
        # Sacred resonant temple bell + golden fifth chord + deep warm drum impact at t=0.55s
        t_hit = np.maximum(0.0, t - 0.52)
        active = (t >= 0.52).astype(np.float64)
        # Warm sub-pakhawaj impact
        drum_f = 62.0 + 48.0 * np.exp(-t_hit * 14.0)
        drum_ph = 2.0 * np.pi * np.cumsum(drum_f) / sr
        sig += active * 0.28 * np.sin(drum_ph) * np.exp(-t_hit * 4.2)
        # Radiant golden temple bell & shankh fifth (D4, A4, D5, F#5)
        for freq, amp, dec in [(293.66, 0.14, 1.2), (440.0, 0.16, 1.35), (587.33, 0.15, 1.5), (739.99, 0.09, 1.8), (1174.66, 0.05, 2.4)]:
            attack = 1.0 - np.exp(-t_hit * 35.0)
            sig += active * amp * attack * np.sin(2.0 * np.pi * freq * t_hit) * np.exp(-t_hit * dec)
    elif audio_style == "finance_chord":
        # Bright major-9th editorial piano + marimba flourish (C major 9: C4, E4, G4, B4, D5)
        notes = [(0.35, 261.63, 0.14), (0.48, 329.63, 0.14), (0.60, 392.00, 0.16), (0.72, 493.88, 0.13), (0.85, 587.33, 0.15)]
        for t0, f, amp in notes:
            dt = np.maximum(0.0, t - t0)
            act = (t >= t0).astype(np.float64)
            env = (1.0 - np.exp(-dt * 60.0)) * np.exp(-dt * 1.45)
            sig += act * amp * env * (np.sin(2.0 * np.pi * f * dt) + 0.28 * np.sin(4.0 * np.pi * f * dt))
    elif audio_style == "science_sparkle":
        # Bright crystalline major arpeggio + warm wonder swell (G major: G4, B4, D5, G5)
        notes = [(0.32, 392.00, 0.13), (0.46, 493.88, 0.13), (0.60, 587.33, 0.15), (0.76, 783.99, 0.16)]
        for t0, f, amp in notes:
            dt = np.maximum(0.0, t - t0)
            act = (t >= t0).astype(np.float64)
            env = (1.0 - np.exp(-dt * 55.0)) * np.exp(-dt * 1.35)
            sig += act * amp * env * (np.sin(2.0 * np.pi * f * dt) + 0.22 * np.sin(6.0 * np.pi * f * dt))
        # Warm sub foundation
        sig += 0.12 * np.sin(2.0 * np.pi * 98.0 * t) * np.exp(-((t - 1.1) ** 2) / 0.8)
    elif audio_style == "geo_pulse":
        # Crisp upbeat marimba double-hit + buoyant major editorial chord (F major: F4, A4, C5, E5)
        for t0, f, amp in [(0.30, 349.23, 0.15), (0.44, 440.0, 0.15), (0.58, 523.25, 0.17), (0.74, 659.25, 0.14)]:
            dt = np.maximum(0.0, t - t0)
            act = (t >= t0).astype(np.float64)
            env = (1.0 - np.exp(-dt * 80.0)) * np.exp(-dt * 1.75)
            sig += act * amp * env * (np.sin(2.0 * np.pi * f * dt) + 0.18 * np.sin(4.0 * np.pi * f * dt))
    else:
        # CoreArc Systems / Modern Tech: crisp major-key cyber chime + tight pulse (D major 9)
        for t0, f, amp in [(0.32, 293.66, 0.13), (0.44, 369.99, 0.14), (0.56, 440.00, 0.16), (0.68, 587.33, 0.16), (0.82, 739.99, 0.12)]:
            dt = np.maximum(0.0, t - t0)
            act = (t >= t0).astype(np.float64)
            env = (1.0 - np.exp(-dt * 75.0)) * np.exp(-dt * 1.5)
            sig += act * amp * env * (np.sin(2.0 * np.pi * f * dt) + 0.25 * np.sin(4.0 * np.pi * f * dt))
        # Tight clean sub-punch on logo lock
        dt_sub = np.maximum(0.0, t - 0.56)
        act_sub = (t >= 0.56).astype(np.float64)
        sig += act_sub * 0.22 * np.sin(2.0 * np.pi * 73.42 * dt_sub) * np.exp(-dt_sub * 5.0)

    # Smooth fade-in (30ms) & fade-out (320ms) so transition into Scene 2 is 100% click-free!
    fade_in = min(n // 4, int(0.03 * sr))
    fade_out = min(n // 3, int(0.32 * sr))
    if fade_in > 0:
        sig[:fade_in] *= np.linspace(0.0, 1.0, fade_in)
    if fade_out > 0:
        sig[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)

    # Normalize cleanly to -9 dBFS peak (crisp energetic bumper without overpowering speech!)
    peak = float(np.max(np.abs(sig))) if n else 1.0
    if peak > 1e-6:
        sig = sig * (0.38 / peak)
    pcm = np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)

    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return wav_path


def _render_intro_frame(
    u: float,
    *,
    width: int,
    height: int,
    theme: Dict[str, object],
    bg_base_rgb: np.ndarray,
    font_title: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    font_sub: ImageFont.FreeTypeFont | ImageFont.ImageFont,
) -> bytes:
    """Renders a single smooth 1920x1080 channel intro frame at normalized progress `u` in [0, 1]."""
    img = Image.fromarray(bg_base_rgb.copy(), mode="RGB").convert("RGBA")
    draw = ImageDraw.Draw(img, "RGBA")

    cx, cy = width // 2, height // 2
    acc = theme["accent"]
    sec = theme["secondary"]
    hi = theme["highlight"]
    t_key = str(theme["theme_key"])

    # Global envelope: fast energetic reveal + clean dissolve out in final 12%
    out_fade = 1.0 if u < 0.86 else max(0.0, 1.0 - (u - 0.86) / 0.14)
    in_rev = _ease_out_cubic(min(1.0, u / 0.42))
    ring_p = _ease_out_cubic(min(1.0, u / 0.65))
    text_p = _ease_out_cubic(max(0.0, min(1.0, (u - 0.16) / 0.34)))
    sub_p = _ease_out_cubic(max(0.0, min(1.0, (u - 0.34) / 0.30)))

    # Subtle ambient radial glow behind logo
    glow_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer, "RGBA")
    r_glow = int(min(width, height) * (0.28 + 0.14 * ring_p))
    gd.ellipse(
        [cx - r_glow, cy - r_glow, cx + r_glow, cy + r_glow],
        fill=(acc[0], acc[1], acc[2], int(62 * in_rev * out_fade)),
    )
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=48))
    img = Image.alpha_composite(img, glow_layer)
    draw = ImageDraw.Draw(img, "RGBA")

    # Channel-theme signature animated geometric motif
    a_line = int(175 * in_rev * out_fade)
    a_sec = int(145 * ring_p * out_fade)
    if t_key == "corearc_tech":
        # Sweeping symmetric circuit pathways & pulsing hexagonal nodes
        for side in (-1, 1):
            for lane_i, dy in enumerate((-150, -70, 70, 150)):
                span = int(width * 0.34 * _ease_out_cubic(max(0.0, min(1.0, (u - lane_i * 0.04) / 0.36))))
                x0 = cx + side * 260
                x1 = x0 + side * span
                draw.line([(x0, cy + dy), (x1, cy + dy)], fill=(acc[0], acc[1], acc[2], a_line), width=4)
                # Moving glowing packet pulse
                px = int(x0 + side * ((u * 1.4 + lane_i * 0.22) % 1.0) * max(1, span))
                draw.ellipse([px - 7, cy + dy - 7, px + 7, cy + dy + 7], fill=(hi[0], hi[1], hi[2], int(235 * out_fade)))
        # Center crisp animated tech hexagon frame
        hex_r = int(210 * ring_p)
        if hex_r > 20:
            pts = [
                (cx + math.cos(math.radians(a + u * 18)) * hex_r, cy + math.sin(math.radians(a + u * 18)) * hex_r)
                for a in range(0, 360, 60)
            ]
            draw.polygon(pts, outline=(acc[0], acc[1], acc[2], a_sec))
    elif t_key == "macrocurve_finance":
        # Sweeping luminous emerald-to-gold exponential compounding curve behind brand mark
        pts = []
        steps = 48
        max_k = max(2, int(steps * min(1.0, u / 0.58)))
        for i in range(max_k + 1):
            k = i / float(steps)
            px = int(width * 0.10 + k * width * 0.80)
            py = int(height * 0.78 - (k ** 2.15) * height * 0.56)
            pts.append((px, py))
        if len(pts) >= 2:
            draw.line(pts, fill=(acc[0], acc[1], acc[2], int(210 * out_fade)), width=8)
            tip_x, tip_y = pts[-1]
            draw.ellipse([tip_x - 14, tip_y - 14, tip_x + 14, tip_y + 14], fill=(hi[0], hi[1], hi[2], int(245 * out_fade)))
    elif t_key == "vectorlab_science":
        # Orbiting luminous physics rings + racing glowing photons
        for idx_o, (rx, ry, ang0) in enumerate([(440, 155, 0.35), (360, 210, -0.45), (275, 275, 0.0)]):
            r_scale = ring_p
            bbox = [cx - rx * r_scale, cy - ry * r_scale, cx + rx * r_scale, cy + ry * r_scale]
            col_o = acc if idx_o % 2 == 0 else sec
            draw.ellipse(bbox, outline=(col_o[0], col_o[1], col_o[2], a_line), width=4)
            orb_a = u * 5.2 + idx_o * 2.1 + ang0
            ox = cx + math.cos(orb_a) * rx * r_scale
            oy = cy + math.sin(orb_a) * ry * r_scale
            draw.ellipse([ox - 10, oy - 10, ox + 10, oy + 10], fill=(hi[0], hi[1], hi[2], int(240 * out_fade)))
    elif t_key == "meridian_geo":
        # Documentary globe/radar concentric rings + sweeping golden trajectory arc
        for rr in (180, 290, 410):
            rr_s = int(rr * ring_p)
            if rr_s > 10:
                draw.ellipse([cx - rr_s, cy - rr_s, cx + rr_s, cy + rr_s], outline=(sec[0], sec[1], sec[2], int(115 * out_fade)), width=3)
        sweep_a = -math.pi * 0.8 + u * math.pi * 1.4
        sx = cx + math.cos(sweep_a) * 410 * ring_p
        sy = cy + math.sin(sweep_a) * 410 * ring_p
        draw.line([(cx, cy), (sx, sy)], fill=(acc[0], acc[1], acc[2], int(185 * out_fade)), width=4)
        draw.ellipse([sx - 10, sy - 10, sx + 10, sy + 10], fill=(acc[0], acc[1], acc[2], int(245 * out_fade)))
    elif t_key == "dharmagatha_mythic":
        # Rotating sacred 12-petal golden mandala halo + rising golden embers
        n_petals = 12
        base_rot = u * 0.55
        r_outer = 320 * ring_p
        for pi in range(n_petals):
            a = base_rot + (pi / float(n_petals)) * 2.0 * math.pi
            px = cx + math.cos(a) * r_outer
            py = cy + math.sin(a) * r_outer
            draw.line([(cx, cy), (px, py)], fill=(acc[0], acc[1], acc[2], int(120 * out_fade)), width=3)
            draw.ellipse([px - 18, py - 18, px + 18, py + 18], outline=(hi[0], hi[1], hi[2], int(175 * out_fade)), width=3)
        draw.ellipse([cx - int(r_outer), cy - int(r_outer), cx + int(r_outer), cy + int(r_outer)], outline=(acc[0], acc[1], acc[2], int(190 * out_fade)), width=5)
        for ei in range(18):
            ex = int((cx - 520) + ((ei * 79) % 1040) + math.sin(u * 4.0 + ei) * 24)
            ey = int(height * 0.92 - ((u * 0.85 + ei * 0.09) % 1.0) * height * 0.82)
            draw.ellipse([ex - 5, ey - 5, ex + 5, ey + 5], fill=(hi[0], hi[1], hi[2], int(195 * out_fade)))
    else:
        rr = int(310 * ring_p)
        if rr > 12:
            draw.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=(acc[0], acc[1], acc[2], a_line), width=5)

    # Crisp background-free metallic kinetic channel title reveal (ZERO dark box!)
    title_str = str(theme["display_name"])
    tag_str = str(theme["tagline"])
    if text_p > 0.02:
        t_alpha = int(255 * text_p * out_fade)
        y_shift = int((1.0 - text_p) * 34)
        tb = draw.textbbox((0, 0), title_str, font=font_title)
        tw = tb[2] - tb[0]
        th_px = tb[3] - tb[1]
        tx = cx - tw // 2 - tb[0]
        ty = cy - th_px // 2 - 22 + y_shift - tb[1]
        # Crisp dark cinema outline & drop shadow for natural readability
        for ox, oy in [(4, 5), (-3, -3), (3, -3), (-3, 3), (3, 3)]:
            draw.text((tx + ox, ty + oy), title_str, font=font_title, fill=(4, 8, 16, int(t_alpha * 0.88)))
        draw.text((tx, ty), title_str, font=font_title, fill=(255, 255, 255, t_alpha))

        # Expanding vibrant accent underline bar
        bar_w = int(min(width * 0.52, max(280, tw * 0.78)) * text_p)
        bar_y = cy + th_px // 2 + 6 + y_shift
        draw.rounded_rectangle(
            [cx - bar_w // 2, bar_y, cx + bar_w // 2, bar_y + 6],
            radius=3,
            fill=(acc[0], acc[1], acc[2], t_alpha),
        )

    if sub_p > 0.02:
        s_alpha = int(245 * sub_p * out_fade)
        sb = draw.textbbox((0, 0), tag_str, font=font_sub)
        sw = sb[2] - sb[0]
        sx = cx - sw // 2 - sb[0]
        sy = cy + 68 + int((1.0 - sub_p) * 18) - sb[1]
        draw.text((sx + 2, sy + 2), tag_str, font=font_sub, fill=(4, 8, 16, int(s_alpha * 0.85)))
        draw.text((sx, sy), tag_str, font=font_sub, fill=(hi[0], hi[1], hi[2], s_alpha))

    return img.convert("RGB").tobytes()


def ensure_channel_theme_intro(
    channel_title: str,
    niche: str = "",
    *,
    intros_dir: Optional[Path] = None,
    width: int = 1920,
    height: int = 1080,
    fps: int = 24,
    duration_sec: float = 3.0,
    custom_intro_path: Optional[Path] = None,
    force_regenerate: bool = False,
) -> Tuple[Path, Path, int, float]:
    """
    Returns `(intro_mp4_path, intro_wav_path, exact_frames, exact_duration_sec)` for a channel's
    reusable theme intro bumper (cached on disk — 0 credits!).
    If a custom uploaded intro exists at `custom_intro_path` or `<intros_dir>/<slug>_custom_intro.mp4`,
    it is normalized to exact `(width, height, fps)` + 24kHz mono WAV and used automatically!
    """
    base_dir = Path(intros_dir) if intros_dir is not None else (Path("storage") / "channel_intros")
    base_dir.mkdir(parents=True, exist_ok=True)
    theme = resolve_channel_intro_theme(channel_title, niche)
    slug = sanitize_slug(channel_title or str(theme["theme_key"]), 36) or str(theme["theme_key"])
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    # Check custom user-uploaded intro override first!
    cand_custom = custom_intro_path if (custom_intro_path and Path(custom_intro_path).exists()) else (base_dir / f"{slug}_custom_intro.mp4")
    if cand_custom and Path(cand_custom).exists() and Path(cand_custom).stat().st_size > 8192:
        norm_mp4 = base_dir / f"{slug}_custom_norm_{width}x{height}_{fps}fps.mp4"
        norm_wav = base_dir / f"{slug}_custom_norm_{width}x{height}_{fps}fps.wav"
        src_mtime = Path(cand_custom).stat().st_mtime
        if force_regenerate or not (norm_mp4.exists() and norm_wav.exists() and norm_mp4.stat().st_mtime >= src_mtime):
            # Normalize custom intro cleanly (capped to max 7.0s so pacing stays snappy!)
            subprocess.run(
                [
                    ffmpeg_exe, "-y", "-i", str(cand_custom), "-t", "7.0",
                    "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps},format=yuv420p",
                    "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-an",
                    str(norm_mp4),
                ],
                check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            try:
                subprocess.run(
                    [ffmpeg_exe, "-y", "-i", str(cand_custom), "-t", "7.0", "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(norm_wav)],
                    check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                )
            except Exception:
                _synthesize_intro_sting_wav(norm_wav, 3.0, str(theme["audio_style"]))
        with wave.open(str(norm_wav), "rb") as wf_c:
            c_dur = max(1.5, wf_c.getnframes() / float(wf_c.getframerate() or 24000))
        c_frames = max(int(fps), int(round(c_dur * fps)))
        return norm_mp4, norm_wav, c_frames, round(c_frames / float(fps), 4)

    n_frames = max(int(fps * 2), int(round(float(duration_sec) * fps)))
    exact_dur = n_frames / float(fps)
    out_mp4 = base_dir / f"{slug}_{theme['theme_key']}_{width}x{height}_{fps}fps_{INTRO_CACHE_VERSION}.mp4"
    out_wav = base_dir / f"{slug}_{theme['theme_key']}_{fps}fps_{INTRO_CACHE_VERSION}.wav"

    if not force_regenerate and out_mp4.exists() and out_mp4.stat().st_size > 12000 and out_wav.exists() and out_wav.stat().st_size > 8000:
        return out_mp4, out_wav, n_frames, round(exact_dur, 4)

    # Pre-build smooth vertical background gradient ONCE via NumPy
    y_grad = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    c_top = np.array(theme["bg_top"], dtype=np.float32)[None, None, :]
    c_bot = np.array(theme["bg_bot"], dtype=np.float32)[None, None, :]
    bg_row = np.clip(c_top * (1.0 - y_grad) + c_bot * y_grad, 0, 255).astype(np.uint8)
    bg_base_rgb = np.broadcast_to(bg_row, (height, width, 3))

    title_sz = max(48, int(round(94 * (width / 1920.0))))
    sub_sz = max(20, int(round(28 * (width / 1920.0))))
    font_title = _load_intro_font(title_sz, bold=True)
    font_sub = _load_intro_font(sub_sz, bold=True)
    # Shrink title font cleanly if channel name is long
    tmp_d = ImageDraw.Draw(Image.new("RGB", (16, 16)))
    title_str = str(theme["display_name"])
    while title_sz > 42 and tmp_d.textbbox((0, 0), title_str, font=font_title)[2] > int(width * 0.80):
        title_sz -= 4
        font_title = _load_intro_font(title_sz, bold=True)

    _synthesize_intro_sting_wav(out_wav, exact_dur, str(theme["audio_style"]))

    proc = subprocess.Popen(
        [
            ffmpeg_exe, "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps),
            "-i", "-",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19",
            "-pix_fmt", "yuv420p", "-an",
            str(out_mp4),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert proc.stdin is not None
    try:
        for f_idx in range(n_frames):
            u = f_idx / float(max(1, n_frames - 1))
            frame_bytes = _render_intro_frame(
                u,
                width=width,
                height=height,
                theme=theme,
                bg_base_rgb=bg_base_rgb,
                font_title=font_title,
                font_sub=font_sub,
            )
            proc.stdin.write(frame_bytes)
        proc.stdin.close()
        proc.wait(timeout=60)
        if proc.returncode != 0:
            err_txt = (proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else "")[:400]
            raise RuntimeError(f"Channel intro FFmpeg encode failed: {err_txt}")
    finally:
        if proc.poll() is None:
            proc.kill()
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except Exception:
                    pass

    logger.info("Generated reusable %.2fs Channel Theme Intro for '%s' (%s)", exact_dur, channel_title, theme["theme_key"])
    return out_mp4, out_wav, n_frames, round(exact_dur, 4)

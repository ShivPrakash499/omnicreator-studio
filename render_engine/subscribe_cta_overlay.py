"""
OmniCreator Studio — Mid-Video Subscribe + Bell + Thick Red Arrow Overlay
(`render_engine/subscribe_cta_overlay.py`)
=========================================================================
Renders a sleek, high-contrast bottom-right animated Call-To-Action overlay:
- Frosted dark rounded badge positioned cleanly above YouTube's bottom scrub bar
  (bottom-right corner, ZERO overlap with center subjects or bottom-center captions)
- Crisp YouTube-red `SUBSCRIBE` pill button with pulsing rim glow
- Animated golden-white Notification Bell icon with ringing sound-wave arcs
- Thick bright-red arrow (white outline for visibility on ANY bright or dark video)
  pointing DIRECTLY at the `SUBSCRIBE` button with a smooth horizontal bounce!
"""

from __future__ import annotations

import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional, Tuple

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

_FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/SFNS.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in _FONT_CANDIDATES:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _draw_bell_icon(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    *,
    ring_phase: float,
    fill_color: Tuple[int, int, int, int] = (255, 224, 102, 255),
    outline_color: Tuple[int, int, int, int] = (255, 255, 255, 255),
) -> None:
    """Draws a crisp bell icon with subtle ringing wave arcs."""
    s = size
    # Slight swing oscillation around top pivot
    swing = math.sin(ring_phase * 2.0 * math.pi * 2.2) * (s * 0.06)
    # Top handle loop
    draw.ellipse([cx - s * 0.14, cy - s * 0.62, cx + s * 0.14, cy - s * 0.34], fill=fill_color, outline=outline_color, width=max(2, int(s * 0.05)))
    # Bell dome polygon (flared silhouette)
    pts = [
        (cx - s * 0.28 + swing * 0.2, cy - s * 0.34),
        (cx + s * 0.28 + swing * 0.2, cy - s * 0.34),
        (cx + s * 0.44 + swing, cy + s * 0.16),
        (cx + s * 0.56 + swing, cy + s * 0.32),
        (cx - s * 0.56 + swing, cy + s * 0.32),
        (cx - s * 0.44 + swing, cy + s * 0.16),
    ]
    draw.polygon(pts, fill=fill_color)
    draw.line(pts + [pts[0]], fill=outline_color, width=max(2, int(s * 0.05)))
    # Clapper bottom dot
    draw.ellipse([cx - s * 0.16 + swing * 1.15, cy + s * 0.28, cx + s * 0.16 + swing * 1.15, cy + s * 0.56], fill=(255, 255, 255, 255))

    # Animated ringing sound waves (left & right)
    wave_a = int(170 + 85 * abs(math.sin(ring_phase * math.pi * 4.0)))
    w_col = (255, 232, 128, wave_a)
    for k in (1, 2):
        r = s * (0.58 + k * 0.22)
        lw = max(3, int(s * 0.08))
        draw.arc([cx - r, cy - r * 0.9, cx + r, cy + r * 0.85], start=205, end=250, fill=w_col, width=lw)
        draw.arc([cx - r, cy - r * 0.9, cx + r, cy + r * 0.85], start=290, end=335, fill=w_col, width=lw)


def _draw_thick_red_down_arrow(
    draw: ImageDraw.ImageDraw,
    tip_x: float,
    tip_y: float,
    length: float,
    *,
    alpha: float = 1.0,
) -> None:
    """Draws a bold, unmistakable bright-red downward arrow with white border pointing straight down to (tip_x, tip_y)."""
    a = max(0, min(255, int(round(255 * alpha))))
    shaft_w = length * 0.30
    head_len = length * 0.44
    head_w = length * 0.72
    tail_y = tip_y - length
    neck_y = tip_y - head_len

    pts = [
        (tip_x - shaft_w / 2.0, tail_y),
        (tip_x + shaft_w / 2.0, tail_y),
        (tip_x + shaft_w / 2.0, neck_y),
        (tip_x + head_w / 2.0, neck_y),
        (tip_x, tip_y),
        (tip_x - head_w / 2.0, neck_y),
        (tip_x - shaft_w / 2.0, neck_y),
    ]
    # Dark drop shadow for maximum pop over bright watercolor or dark backgrounds
    sh_pts = [(x + 5, y + 7) for x, y in pts]
    draw.polygon(sh_pts, fill=(0, 0, 0, int(145 * alpha)))
    # Crisp white outer stroke
    draw.polygon(pts, fill=(255, 255, 255, a))
    # Slightly inset bright YouTube-red core arrow
    inset = 9.0
    core_pts = [
        (tip_x - shaft_w / 2.0 + inset, tail_y + inset),
        (tip_x + shaft_w / 2.0 - inset, tail_y + inset),
        (tip_x + shaft_w / 2.0 - inset, neck_y + inset),
        (tip_x + head_w / 2.0 - inset * 1.65, neck_y + inset),
        (tip_x, tip_y - inset * 1.55),
        (tip_x - head_w / 2.0 + inset * 1.65, neck_y + inset),
        (tip_x - shaft_w / 2.0 + inset, neck_y + inset),
    ]
    draw.polygon(core_pts, fill=(239, 35, 35, a))


def render_subscribe_cta_frames_dir(
    out_dir: Path,
    *,
    channel_name: str = "DharmaGatha",
    is_hindi: bool = False,
    width: int = 1920,
    height: int = 1080,
    duration_sec: float = 6.5,
    fps: int = 24,
) -> Path:
    """
    Renders crisp 2x-supersampled transparent PNG frames into `out_dir/frame_%04d.png`
    showing a bottom-right frosted reminder card (pulsing SUBSCRIBE pill + ringing Bell icon)
    above a thick bouncing bright-red DOWNWARD arrow pointing straight down to the real
    YouTube Subscribe button at the bottom-right edge of the viewer's screen.
    """
    out_dir = Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    n_frames = max(12, int(round(duration_sec * fps)))
    scale_x = width / 1920.0
    scale_y = height / 1080.0
    # Compact bottom-right ROI sized for card (top) + thick downward arrow (bottom)
    roi_w, roi_h = int(round(560 * scale_x)), int(round(390 * scale_y))
    ss = 2
    cw, ch = roi_w * ss, roi_h * ss

    font_sub = _load_bold_font(int(38 * ss * scale_x))
    font_ch = _load_bold_font(int(22 * ss * scale_x))
    sub_label = "SUBSCRIBE"
    ch_short = (channel_name or "Our Channel").strip()
    if len(ch_short) > 20:
        ch_short = ch_short[:18].rstrip() + "…"

    for fi in range(n_frames):
        t = fi / float(fps)
        # Smooth pop-in (0.0 -> 0.42s) and fade-out (dur-0.55 -> dur)
        if t < 0.42:
            u = t / 0.42
            ease = 1.0 - (1.0 - u) ** 3
            alpha = ease
            slide_y = (1.0 - ease) * 44.0 * ss * scale_y
        elif t > duration_sec - 0.55:
            u = max(0.0, (duration_sec - t) / 0.55)
            alpha = u
            slide_y = (1.0 - u) * 28.0 * ss * scale_y
        else:
            alpha = 1.0
            slide_y = 0.0

        img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(img, "RGBA")

        # Frosted dark reminder badge in upper half of ROI
        card_w = int(508 * ss * scale_x)
        card_h = int(148 * ss * scale_y)
        card_x0 = (cw - card_w) // 2
        card_x1 = card_x0 + card_w
        card_y0 = int(18 * ss * scale_y) + int(slide_y)
        card_y1 = card_y0 + card_h

        # Soft dark drop shadow + frosted slate card
        d.rounded_rectangle(
            [card_x0 + 8, card_y0 + 12, card_x1 + 8, card_y1 + 12],
            radius=int(32 * ss),
            fill=(0, 0, 0, int(130 * alpha)),
        )
        d.rounded_rectangle(
            [card_x0, card_y0, card_x1, card_y1],
            radius=int(32 * ss),
            fill=(15, 23, 42, int(228 * alpha)),
            outline=(255, 255, 255, int(115 * alpha)),
            width=max(2, int(3 * ss)),
        )

        # Pulsing Subscribe red pill button
        pulse = 0.5 + 0.5 * math.sin(t * math.pi * 2.8)
        btn_x0 = card_x0 + int(26 * ss * scale_x)
        btn_y0 = card_y0 + int(22 * ss * scale_y)
        btn_w = int(316 * ss * scale_x)
        btn_h = int(74 * ss * scale_y)
        btn_x1 = btn_x0 + btn_w
        btn_y1 = btn_y0 + btn_h

        # Glowing outer halo behind SUBSCRIBE button
        halo_pad = int((6 + 10 * pulse) * ss * scale_x)
        d.rounded_rectangle(
            [btn_x0 - halo_pad, btn_y0 - halo_pad, btn_x1 + halo_pad, btn_y1 + halo_pad],
            radius=int(44 * ss),
            fill=(255, 42, 42, int((58 + 55 * pulse) * alpha)),
        )
        d.rounded_rectangle(
            [btn_x0, btn_y0, btn_x1, btn_y1],
            radius=int(38 * ss),
            fill=(229, 25, 25, int(255 * alpha)),
            outline=(255, 255, 255, int(200 * alpha)),
            width=max(2, int(3 * ss)),
        )
        tb = d.textbbox((0, 0), sub_label, font=font_sub)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        d.text(
            ((btn_x0 + btn_x1 - tw) / 2, (btn_y0 + btn_y1 - th) / 2 - int(5 * ss)),
            sub_label,
            font=font_sub,
            fill=(255, 255, 255, int(255 * alpha)),
        )

        # Bell circle + animated ringing golden Bell icon right next to Subscribe button
        bell_cx = btn_x1 + int(74 * ss * scale_x)
        bell_cy = (btn_y0 + btn_y1) / 2
        bell_r = int(41 * ss * scale_x)
        d.ellipse(
            [bell_cx - bell_r, bell_cy - bell_r, bell_cx + bell_r, bell_cy + bell_r],
            fill=(30, 41, 59, int(245 * alpha)),
            outline=(255, 214, 92, int(235 * alpha)),
            width=max(2, int(3.5 * ss)),
        )
        _draw_bell_icon(
            d,
            bell_cx,
            bell_cy + int(3 * ss),
            size=41 * ss * scale_x,
            ring_phase=t,
            fill_color=(255, 214, 82, int(255 * alpha)),
            outline_color=(255, 255, 255, int(245 * alpha)),
        )

        # Clean channel sub-label strip inside card bottom
        tag_txt = f"Subscribe Below · {ch_short}"
        tb2 = d.textbbox((0, 0), tag_txt, font=font_ch)
        tw2 = tb2[2] - tb2[0]
        d.text(
            ((card_x0 + card_x1 - tw2) / 2, btn_y1 + int(12 * ss * scale_y)),
            tag_txt,
            font=font_ch,
            fill=(226, 232, 240, int(240 * alpha)),
        )

        # Subtle concentric pulsing highlight arcs near the bottom-right edge drawing eyes below the video
        arrow_x = card_x0 + int(card_w * 0.62)
        edge_y = ch - int(8 * ss * scale_y)
        for k in (1, 2):
            phase_r = ((t * 1.45) + (k - 1) * 0.5) % 1.0
            rx = (28 + phase_r * 66) * ss * scale_x
            ry = (10 + phase_r * 24) * ss * scale_y
            arc_alpha = int((1.0 - phase_r) * 195 * alpha)
            if arc_alpha > 8:
                d.arc(
                    [arrow_x - rx, edge_y - ry, arrow_x + rx, edge_y + ry],
                    start=190,
                    end=350,
                    fill=(255, 68, 68, arc_alpha),
                    width=max(2, int(5 * ss)),
                )

        # THICK BRIGHT-RED DOWNWARD ARROW pointing straight down off the bottom-right edge!
        bounce_y = abs(math.sin(t * math.pi * 2.6)) * (26.0 * ss * scale_y)
        arrow_tip_y = ch - int(16 * ss * scale_y) - int(26.0 * ss * scale_y) + bounce_y
        _draw_thick_red_down_arrow(
            d,
            arrow_x,
            arrow_tip_y,
            length=156 * ss * scale_y,
            alpha=alpha,
        )

        # Downsample 2x -> 1x with LANCZOS for ultra-crisp anti-aliased edges
        frame_out = img.resize((roi_w, roi_h), Image.Resampling.LANCZOS)
        frame_out.save(out_dir / f"frame_{fi:04d}.png", "PNG")

    return out_dir


def composite_subscribe_cta_on_video(
    input_mp4: Path,
    output_mp4: Path,
    *,
    start_sec: float,
    channel_name: str = "DharmaGatha",
    is_hindi: bool = False,
    duration_sec: float = 6.5,
    fps: int = 24,
    width: int = 1920,
    height: int = 1080,
) -> Path:
    """
    Overlays the animated bottom-right Subscribe + Bell + Thick Red Downward Arrow CTA
    onto `input_mp4` at `start_sec` (stream-copying audio untouched so sync is 100% exact).
    """
    input_mp4 = Path(input_mp4)
    output_mp4 = Path(output_mp4)
    if not input_mp4.exists():
        raise FileNotFoundError(f"Input video missing for Subscribe CTA overlay: {input_mp4}")

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    tmp_dir = Path(tempfile.mkdtemp(prefix="omni_sub_cta_"))
    try:
        render_subscribe_cta_frames_dir(
            tmp_dir,
            channel_name=channel_name,
            is_hindi=is_hindi,
            width=width,
            height=height,
            duration_sec=duration_sec,
            fps=fps,
        )
        # Position flush to bottom-right edge so arrow points straight down to the real Subscribe button
        roi_w = int(round(560 * (width / 1920.0)))
        roi_h = int(round(390 * (height / 1080.0)))
        ov_x = max(0, width - roi_w - int(round(24 * (width / 1920.0))))
        ov_y = max(0, height - roi_h - int(round(6 * (height / 1080.0))))
        st_s = max(0.0, float(start_sec))
        en_s = st_s + float(duration_sec)

        tmp_out = output_mp4.with_suffix(".cta_tmp.mp4")
        res = subprocess.run(
            [
                ff, "-y",
                "-i", str(input_mp4),
                "-framerate", str(int(fps)),
                "-i", str(tmp_dir / "frame_%04d.png"),
                "-filter_complex",
                (
                    f"[1:v]setpts=PTS-STARTPTS+{st_s:.3f}/TB,format=rgba[cta];"
                    f"[0:v][cta]overlay=x={ov_x}:y={ov_y}:eof_action=pass:"
                    f"enable='between(t,{st_s:.3f},{en_s:.3f})',format=yuv420p[vout]"
                ),
                "-map", "[vout]",
                "-map", "0:a?",
                "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                "-c:a", "copy",
                "-movflags", "+faststart",
                str(tmp_out),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"Subscribe CTA overlay failed ({res.returncode}): {res.stderr[-1000:]}")
        tmp_out.replace(output_mp4)
        return output_mp4
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

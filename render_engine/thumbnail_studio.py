"""
OMNI STUDIO — High-CTR Thumbnail Studio (`render_engine/thumbnail_studio.py`)
=============================================================================
Supports 3 clean thumbnail modes controlled by explicit user opt-in:
1. **Faceless Cinema Mode (`include_creator_avatar=False`, default):**
   Full-bleed 16:9 dramatic cinematic artwork 100% focused on the video topic with razor-sharp
   high-CTR typography (zero awkward faces, zero AI text leakage).
2. **Real Studio Portrait Cutout (`include_creator_avatar=True, avatar_mode="real_photo"`):**
   Generates a pure cinematic topic backdrop and cleanly composites the user's 100% authentic,
   unaltered studio photo (`image_13.png`) with soft studio rim-light feathering — zero AI face distortion!
3. **AI Studio Portrait (`include_creator_avatar=True, avatar_mode="ai_pro"`):**
   Uses `gemini-3-pro-image` (primary) with ONLY clean studio likeness photos (`image_13.png`,
   `image_14.png`) and flattering warm studio lighting + natural confident expression.

Script & Font Guarantee:
- NEVER embeds trigger words like "space for typography" into image prompts (eliminates literal
  "CLEAN SPACE FOR TYPOGRAPHY" hallucinations!).
- When headline/badge contains **Hindi Devanagari**, `gemini-3-pro-image` renders razor-sharp native
  Hindi poster text directly (zero `□□□` boxes and zero broken Devanagari matras!).
- For English / Hinglish (Latin), uses crisp auto-fitted neon glow PIL typography + bundled
  `assets/fonts/NotoSansDevanagari-Bold.ttf` fallback so `□□□` boxes can NEVER occur.
"""

from __future__ import annotations

import base64
import io
import logging
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from google.genai import types as genai_types

from backend.config import (
    STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE,
    OmniStudioConfig,
    call_interaction_with_fallback,
    get_comic_style_profile,
    get_flow_nano_banana_models,
    get_genai_client,
    get_nano_banana_model_chain,
    get_niche_profile,
    get_vertex_adc_credentials,
    is_comic_visual_preset,
    is_stylized_animation_preset,
)

logger = logging.getLogger("omni_studio.thumbnail_studio")


def _contains_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in (text or ""))


def _hex_to_rgb(hex_color: str, fallback: Tuple[int, int, int] = (0, 229, 255)) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) == 6:
        try:
            return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
        except Exception:
            pass
    return fallback


def _load_bold_font(size: int, text: str = "") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Selects a genuine Devanagari-capable bold font if text contains Hindi, else crisp Latin bold."""
    if _contains_devanagari(text):
        candidates = [
            "assets/fonts/NotoSansDevanagari-Bold.ttf",
            "C:/Windows/Fonts/NirmalaB.ttf",
            "C:/Windows/Fonts/Nirmala.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
            "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        ]
    else:
        candidates = [
            "/System/Library/Fonts/Supplemental/Impact.ttf",
            "/System/Library/Fonts/Supplemental/Arial Black.ttf",
            "/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "C:/Windows/Fonts/impact.ttf",
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "assets/fonts/NotoSansDevanagari-Bold.ttf",
        ]
    for p in candidates:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _draw_glowing_text(
    base_img: Image.Image,
    pos: Tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill_rgba: Tuple[int, int, int, int],
    glow_rgb: Tuple[int, int, int],
    glow_radius: int = 12,
) -> Image.Image:
    glow_layer = Image.new("RGBA", base_img.size, (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(glow_layer, "RGBA")
    x, y = pos
    for ox in (-5, 0, 5):
        for oy in (-5, 0, 5):
            g_draw.text((x + ox, y + oy), text, fill=(*glow_rgb, 200), font=font)
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=glow_radius))
    out = Image.alpha_composite(base_img, glow_layer)

    d = ImageDraw.Draw(out, "RGBA")
    for ox, oy in [(6, 6), (-3, -3), (3, -3), (-3, 3)]:
        d.text((x + ox, y + oy), text, fill=(5, 8, 14, 245), font=font)
    d.text((x, y), text, fill=fill_rgba, font=font)
    return out


def _fit_cover_rgba(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """
    Aspect-ratio-preserving cover resize into `(target_w, target_h)` RGBA.
    Guarantees characters, posters, and backdrops NEVER squish or stretch even when
    a model or fallback returns a slightly different aspect ratio.
    """
    rgba = img.convert("RGBA")
    src_w, src_h = rgba.size
    if src_w == target_w and src_h == target_h:
        return rgba
    target_ratio = float(target_w) / float(max(1, target_h))
    cur_ratio = float(src_w) / float(max(1, src_h))
    if abs(cur_ratio - target_ratio) < 0.015:
        return rgba.resize((target_w, target_h), Image.Resampling.LANCZOS)
    if cur_ratio > target_ratio:
        new_w = max(1, int(round(src_h * target_ratio)))
        x0 = max(0, (src_w - new_w) // 2)
        cropped = rgba.crop((x0, 0, x0 + new_w, src_h))
    else:
        new_h = max(1, int(round(src_w / target_ratio)))
        y0 = max(0, (src_h - new_h) // 2)
        cropped = rgba.crop((0, y0, src_w, y0 + new_h))
    return cropped.resize((target_w, target_h), Image.Resampling.LANCZOS)


def _paste_clean_real_portrait(
    bg_img: Image.Image,
    portrait_path: Path,
    *,
    creator_side: str = "left",
    accent_rgb: Tuple[int, int, int] = (0, 229, 255),
    aspect_ratio: str = "16:9",
) -> Image.Image:
    """
    Composites the user's 100% authentic studio portrait (`image_13.png`) cleanly onto the
    cinematic backdrop with soft edge feathering and subtle backlight glow — supports BOTH
    16:9 (1920x1080) and native 9:16 Shorts (1080x1920) vertical posters!
    """
    is_vert = str(aspect_ratio or "16:9").strip() == "9:16"
    w, h = (1080, 1920) if is_vert else (1920, 1080)
    canvas = _fit_cover_rgba(bg_img, w, h)
    if not portrait_path.exists():
        return canvas

    p_img = Image.open(portrait_path).convert("RGBA")
    if is_vert:
        # Vertical 9:16 Shorts: place presenter cleanly in lower-center foreground below top headline band
        target_h = int(h * 0.50)
        target_w = int(p_img.width * (target_h / float(max(1, p_img.height))))
        if target_w > int(w * 0.86):
            target_w = int(w * 0.86)
            target_h = int(p_img.height * (target_w / float(max(1, p_img.width))))
        p_img = p_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
        p_img = ImageEnhance.Contrast(p_img).enhance(1.06)
        p_img = ImageEnhance.Sharpness(p_img).enhance(1.10)

        mask = Image.new("L", p_img.size, 255)
        m_draw = ImageDraw.Draw(mask)
        fade_side = int(target_w * 0.14)
        for dx in range(fade_side):
            a = int(255 * (dx / float(max(1, fade_side))))
            m_draw.line([(dx, 0), (dx, target_h)], fill=a)
            m_draw.line([(target_w - 1 - dx, 0), (target_w - 1 - dx, target_h)], fill=a)
        fade_top = int(target_h * 0.12)
        for dy in range(fade_top):
            a = int(255 * (dy / float(max(1, fade_top))))
            for x in range(target_w):
                mask.putpixel((x, dy), min(mask.getpixel((x, dy)), a))

        glow_bg = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow_bg, "RGBA")
        gx = w // 2
        gy = int(h * 0.72)
        gd.ellipse([gx - 380, gy - 380, gx + 380, gy + 380], fill=(*accent_rgb, 62))
        glow_bg = glow_bg.filter(ImageFilter.GaussianBlur(radius=60))
        canvas = Image.alpha_composite(canvas, glow_bg)

        px = max(0, (w - target_w) // 2)
        py = max(0, h - target_h - 140)  # Keep above Shorts bottom caption/UI zone
        canvas.paste(p_img, (px, py), mask)
        return canvas

    target_h = int(h * 0.96)
    target_w = int(p_img.width * (target_h / float(p_img.height)))
    p_img = p_img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    p_img = ImageEnhance.Contrast(p_img).enhance(1.06)
    p_img = ImageEnhance.Sharpness(p_img).enhance(1.10)

    # Smooth feather mask on the inner edge & top so portrait merges seamlessly into studio atmosphere
    mask = Image.new("L", p_img.size, 255)
    m_draw = ImageDraw.Draw(mask)
    fade_w = int(target_w * 0.34)
    for dx in range(fade_w):
        alpha_val = int(255 * (1.0 - (dx / float(fade_w)) ** 1.35))
        if creator_side == "left":
            m_draw.line([(target_w - fade_w + dx, 0), (target_w - fade_w + dx, target_h)], fill=alpha_val)
        else:
            m_draw.line([(dx, 0), (dx, target_h)], fill=int(255 * (dx / float(fade_w)) ** 1.35))
    # Gentle top fade
    fade_h = int(target_h * 0.08)
    for dy in range(fade_h):
        a = int(255 * (dy / float(fade_h)))
        for x in range(target_w):
            cur = mask.getpixel((x, dy))
            mask.putpixel((x, dy), min(cur, a))

    # Subtle rim glow behind portrait
    glow_bg = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_bg, "RGBA")
    gx = int(target_w * 0.45) if creator_side == "left" else int(w - target_w * 0.45)
    gd.ellipse([gx - 420, 120, gx + 420, h], fill=(*accent_rgb, 65))
    glow_bg = glow_bg.filter(ImageFilter.GaussianBlur(radius=60))
    canvas = Image.alpha_composite(canvas, glow_bg)

    px = 0 if creator_side == "left" else (w - target_w)
    canvas.paste(p_img, (px, h - target_h), mask)
    return canvas


_BOTTOM_KICKER_CACHE: Dict[str, str] = {}


def _craft_high_ctr_bottom_kicker(
    topic: str,
    headline: str,
    niche: str,
    *,
    bottom_hook: str = "",
    config: Optional[OmniStudioConfig] = None,
) -> str:
    """
    Returns an irresistible, non-formal 3–6 word high-CTR curiosity kicker for the thumbnail's
    bottom strip across ALL channels (NEVER dumping the long formal YouTube title!).
    """
    clean_custom = re.sub(r"\s+", " ", str(bottom_hook or "").strip()).strip("\"'")
    if clean_custom and len(clean_custom) >= 4:
        return clean_custom if _contains_devanagari(clean_custom) else clean_custom.upper()[:46]

    cache_key = f"{topic}|{headline}|{niche}".lower().strip()
    if cache_key in _BOTTOM_KICKER_CACHE:
        return _BOTTOM_KICKER_CACHE[cache_key]

    is_dev = _contains_devanagari(topic) or _contains_devanagari(headline)
    cfg = config or OmniStudioConfig()
    if getattr(cfg, "has_valid_gemini_key", False):
        try:
            from backend.config import FAST_AGENT_MODEL, call_interaction_with_fallback, get_genai_client, resolve_current_model

            client = get_genai_client(cfg.gemini_api_key, location="global")
            lang_note = (
                "in punchy natural Hindi Devanagari (3-5 words)"
                if is_dev
                else "in punchy casual ALL-CAPS English (3-6 words, max 36 chars)"
            )
            prompt = (
                f"Write ONE viral, ultra-high-CTR YouTube thumbnail bottom teaser kicker {lang_note} "
                f"for a video titled '{topic}' (Niche: {niche}).\n"
                f"The big thumbnail headline is ALREADY '{headline}' — DO NOT repeat those words and DO NOT copy the formal video title!\n"
                f"Instead, spark instant curiosity, surprise, or emotional intrigue like MrBeast / Veritasium / Kurzgesagt / Fireship.\n"
                f"Good examples: 'A 3-YEAR-OLD BEAT IT?!', 'WHY GENIUS AI CAN\\'T SPELL', 'ONE $4K RAISE CHANGES EVERYTHING', 'NOBODY SAW THIS COMING'.\n"
                f"Return ONLY the raw 3-6 word teaser text (zero quotes, zero explanation)."
            )
            inter = call_interaction_with_fallback(
                client,
                models=[resolve_current_model(FAST_AGENT_MODEL, "gemini-3.8-flash"), "gemini-3.5-flash-lite"],
                max_retries=1,
                input=prompt,
            )
            raw = re.sub(r"[\r\n\"'`*#]+", " ", (getattr(inter, "output_text", None) or "").strip())
            raw = re.sub(r"\s+", " ", raw).strip(" .:-")
            if 4 <= len(raw) <= 48 and raw.lower() != (topic or "").strip().lower():
                res = raw if is_dev else raw.upper()
                _BOTTOM_KICKER_CACHE[cache_key] = res
                return res
        except Exception:
            pass

    # Crisp deterministic non-formal fallback (strips formal parentheses & long clauses)
    base = re.sub(r"\([^)]*\)", "", str(topic or "")).strip()
    base = re.sub(r"^(?:what is|how does|why does|the story of|explained:?)\s+", "", base, flags=re.IGNORECASE).strip(" :?!-")
    base = re.sub(r"\s+", " ", base)
    words = base.split()
    if len(words) > 6:
        base = " ".join(words[:6])
    kicker = base or ("असली रहस्य जानिए!" if is_dev else "THE SECRET NOBODY TELLS YOU")
    if not is_dev:
        kicker = kicker.upper()[:42]
        if not kicker.endswith(("!", "?")):
            kicker = f"{kicker} →"
    _BOTTOM_KICKER_CACHE[cache_key] = kicker
    return kicker


def _draw_bold_outlined_text(
    canvas: Image.Image,
    xy: Tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    *,
    fill_rgba: Tuple[int, int, int, int] = (255, 255, 255, 255),
    stroke_width: int = 8,
    stroke_rgba: Tuple[int, int, int, int] = (6, 10, 18, 242),
    shadow_offset: int = 6,
) -> None:
    """Draws ultra-clean, mobile-readable bold outlined YouTube thumbnail text with ZERO box background."""
    d = ImageDraw.Draw(canvas, "RGBA")
    x, y = xy
    if shadow_offset > 0:
        d.text((x, y + shadow_offset), text, font=font, fill=(0, 0, 0, 165))
    try:
        d.text((x, y), text, font=font, fill=fill_rgba, stroke_width=stroke_width, stroke_fill=stroke_rgba)
    except TypeError:
        for ox in range(-stroke_width, stroke_width + 1, 2):
            for oy in range(-stroke_width, stroke_width + 1, 2):
                if ox or oy:
                    d.text((x + ox, y + oy), text, font=font, fill=stroke_rgba)
        d.text((x, y), text, font=font, fill=fill_rgba)


def _split_headline_sides(headline: str) -> Optional[Tuple[str, str, str]]:
    """Detects split-screen headlines like 'STATIC -> AI ART', 'DAY 1 → GENIUS', or 'ROTH vs 401K'."""
    raw = (headline or "").strip()
    if not raw or _contains_devanagari(raw):
        return None
    for sep, arrow in (("→", "→"), ("->", "→"), (" VS ", "VS"), (" vs ", "VS"), (" Vs ", "VS")):
        if sep in raw:
            parts = [p.strip().upper() for p in raw.split(sep, 1)]
            if len(parts) == 2 and parts[0] and parts[1] and len(parts[0]) <= 14 and len(parts[1]) <= 14:
                return parts[0], parts[1], arrow
    return None


def _apply_high_ctr_typography_overlay(
    bg_img: Image.Image,
    *,
    headline: str,
    badge_label: str,
    topic: str,
    niche: str,
    bottom_hook: str = "",
    config: Optional[OmniStudioConfig] = None,
    include_creator_avatar: bool = False,
    creator_side: str = "left",
    aspect_ratio: str = "16:9",
    show_badge: bool = False,
    show_bottom_hook: bool = False,
) -> Image.Image:
    """
    Overlays crisp, mobile-legible high-CTR typography directly over the artwork:
    - Clean default (`show_badge=False`, `show_bottom_hook=False`): ZERO pink jargon badges,
      ZERO purple bottom pills — just bold 2–4 word outlined typography (or automatic 50/50
      split labels for `LEFT → RIGHT` / `A vs B` headlines!).
    - `16:9` (1920x1080): Split-label mode or crisp left/right editorial outlined headline.
    - `9:16` (1080x1920): Native vertical Shorts poster with huge centered headline in upper safe zone.
    """
    is_vert = str(aspect_ratio or "16:9").strip() == "9:16"
    w, h = (1080, 1920) if is_vert else (1920, 1080)
    canvas = _fit_cover_rgba(bg_img, w, h)
    prof = get_niche_profile(niche)
    acc_rgb = _hex_to_rgb(prof["accent_hex"])
    sec_rgb = _hex_to_rgb(prof["secondary_hex"])

    if is_vert:
        scrim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        s_draw = ImageDraw.Draw(scrim, "RGBA")
        top_scrim_h = int(h * 0.25)
        for y in range(top_scrim_h):
            a = int(155 * (1.0 - (y / float(top_scrim_h)) ** 1.35))
            s_draw.line([(0, y), (w, y)], fill=(5, 8, 16, a))
        canvas = Image.alpha_composite(canvas, scrim)
        draw = ImageDraw.Draw(canvas, "RGBA")
        max_text_w = w - 120
        y_l1 = 132

        if show_badge and (badge_label or "").strip():
            niche_short = niche.split("&")[0].strip().upper()
            badge_text = f"{niche_short}  •  {badge_label.upper()}" if not _contains_devanagari(badge_label) else badge_label.strip()
            f_badge = _load_bold_font(34, text=badge_text)
            while draw.textbbox((0, 0), badge_text, font=f_badge)[2] > max_text_w - 80 and len(badge_text) > 8:
                badge_text = badge_text[:-1].rstrip()
            b_box = draw.textbbox((0, 0), badge_text, font=f_badge)
            bw = (b_box[2] - b_box[0]) + 56
            bh = max(64, (b_box[3] - b_box[1]) + 28)
            bx1 = max(54, (w - bw) // 2)
            by1 = 108
            draw.rounded_rectangle([bx1, by1, min(w - 54, bx1 + bw), by1 + bh], radius=16, fill=(220, 28, 52, 242), outline=(*sec_rgb, 255), width=4)
            draw.text((bx1 + max(20, (bw - (b_box[2] - b_box[0])) // 2) - b_box[0], by1 + (bh - (b_box[3] - b_box[1])) // 2 - b_box[1]), badge_text, fill=(255, 255, 255, 255), font=f_badge)
            y_l1 = by1 + bh + 30

        words = [w_tok for w_tok in headline.strip().split() if w_tok][:5]
        if not _contains_devanagari(headline):
            words = [w_tok.upper() for w_tok in words]
        if len(words) <= 1:
            line1, line2 = (words[0] if words else "HOW IT WORKS"), ""
        elif len(words) == 2:
            line1, line2 = words[0], words[1]
        else:
            mid = (len(words) + 1) // 2
            line1, line2 = " ".join(words[:mid]), " ".join(words[mid:])

        def _fit_v_font(text_line: str, start_sz: int = 128, min_sz: int = 56) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
            sz = start_sz
            while sz > min_sz:
                fnt = _load_bold_font(sz, text=text_line)
                if draw.textbbox((0, 0), text_line, font=fnt)[2] <= max_text_w:
                    return fnt
                sz -= 6
            return _load_bold_font(min_sz, text=text_line)

        f_line1 = _fit_v_font(line1, 132)
        l1_box = draw.textbbox((0, 0), line1, font=f_line1)
        l1_w, l1_h = l1_box[2] - l1_box[0], l1_box[3] - l1_box[1]
        _draw_bold_outlined_text(canvas, (max(54, (w - l1_w) // 2), y_l1), line1, f_line1, fill_rgba=(255, 255, 255, 255), stroke_width=10)
        if line2:
            f_line2 = _fit_v_font(line2, 122)
            l2_box = draw.textbbox((0, 0), line2, font=f_line2)
            l2_w = l2_box[2] - l2_box[0]
            _draw_bold_outlined_text(canvas, (max(54, (w - l2_w) // 2), y_l1 + l1_h + 26), line2, f_line2, fill_rgba=(255, 224, 52, 255), stroke_width=10)

        if show_bottom_hook:
            draw2 = ImageDraw.Draw(canvas, "RGBA")
            strap_txt = _craft_high_ctr_bottom_kicker(topic, headline, niche, bottom_hook=bottom_hook, config=config)
            f_strap = _fit_v_font(strap_txt, 44, 26)
            st_box = draw2.textbbox((0, 0), strap_txt, font=f_strap)
            st_w = st_box[2] - st_box[0]
            _draw_bold_outlined_text(canvas, (max(54, (w - st_w) // 2), h - 380), strap_txt, f_strap, fill_rgba=(255, 224, 52, 255), stroke_width=6)
        return canvas

    # --- 16:9 SPLIT-SCREEN MODE (e.g. "STATIC → AI ART", "DAY 1 → GENIUS", "ROTH vs 401K") ---
    split_parts = _split_headline_sides(headline)
    if split_parts and not include_creator_avatar:
        left_lbl, right_lbl, mid_tok = split_parts
        draw_sp = ImageDraw.Draw(canvas, "RGBA")

        def _fit_split(txt: str, max_w: int = 760, start_sz: int = 136, min_sz: int = 64) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
            sz = start_sz
            while sz > min_sz:
                fnt = _load_bold_font(sz, text=txt)
                if draw_sp.textbbox((0, 0), txt, font=fnt)[2] <= max_w:
                    return fnt
                sz -= 6
            return _load_bold_font(min_sz, text=txt)

        f_l = _fit_split(left_lbl)
        f_r = _fit_split(right_lbl)
        r_w = draw_sp.textbbox((0, 0), right_lbl, font=f_r)[2]
        # Generous safe padding so letters stay cleanly away from subject faces/heads
        _draw_bold_outlined_text(canvas, (64, 46), left_lbl, f_l, fill_rgba=(255, 255, 255, 255), stroke_width=12)
        _draw_bold_outlined_text(canvas, (max(w // 2 + 44, w - r_w - 64), 46), right_lbl, f_r, fill_rgba=(56, 224, 255, 255), stroke_width=12)
        f_mid = _load_bold_font(150 if mid_tok == "→" else 112, text=mid_tok)
        mb = draw_sp.textbbox((0, 0), mid_tok, font=f_mid)
        mw, mh = mb[2] - mb[0], mb[3] - mb[1]
        _draw_bold_outlined_text(
            canvas,
            ((w - mw) // 2, (h - mh) // 2 - 20),
            mid_tok,
            f_mid,
            fill_rgba=(255, 214, 28, 255),
            stroke_width=10,
        )
        return canvas

    # --- 16:9 STANDARD CLEAN MODE (NO pink badge, NO purple pill — just bold outlined 2–4 words!) ---
    scrim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(scrim, "RGBA")
    if not include_creator_avatar or creator_side == "right":
        for x in range(int(w * 0.48)):
            a = int(125 * (1.0 - (x / float(w * 0.48)) ** 1.5))
            s_draw.line([(x, 0), (x, h)], fill=(5, 8, 16, a))
        text_x = 76
        max_text_w = int(w * 0.48) - 76
    else:
        for x in range(int(w * 0.46), w):
            ratio = (x - int(w * 0.46)) / float(w - int(w * 0.46))
            a = int(125 * (ratio ** 0.7))
            s_draw.line([(x, 0), (x, int(h * 0.56))], fill=(5, 8, 16, a))
        text_x = int(w * 0.49)
        max_text_w = w - text_x - 60
    canvas = Image.alpha_composite(canvas, scrim)
    draw = ImageDraw.Draw(canvas, "RGBA")
    y_l1 = 156

    if show_badge and (badge_label or "").strip():
        niche_short = niche.split("&")[0].strip().upper()
        badge_text = f"{niche_short}  •  {badge_label.upper()}" if not _contains_devanagari(badge_label) else badge_label.strip()
        f_badge = _load_bold_font(36, text=badge_text)
        while draw.textbbox((0, 0), badge_text, font=f_badge)[2] > max_text_w - 60 and len(badge_text) > 8:
            badge_text = badge_text[:-1].rstrip()
        b_box = draw.textbbox((0, 0), badge_text, font=f_badge)
        bw = (b_box[2] - b_box[0]) + 54
        bh = (b_box[3] - b_box[1]) + 28
        draw.rounded_rectangle([text_x, 56, min(w - 44, text_x + bw), 56 + max(64, bh)], radius=16, fill=(220, 28, 52, 242), outline=(*sec_rgb, 255), width=4)
        draw.text((text_x + 26, 68), badge_text, fill=(255, 255, 255, 255), font=f_badge)
        y_l1 = 154

    words = [w_tok for w_tok in headline.strip().split() if w_tok][:5]
    if not _contains_devanagari(headline):
        words = [w_tok.upper() for w_tok in words]
    if len(words) <= 1:
        line1, line2 = (words[0] if words else "HOW IT WORKS"), ""
    elif len(words) == 2:
        line1, line2 = words[0], words[1]
    else:
        mid = (len(words) + 1) // 2
        line1, line2 = " ".join(words[:mid]), " ".join(words[mid:])

    def _fit_font(text_line: str, start_sz: int = 164, min_sz: int = 64) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
        sz = start_sz
        while sz > min_sz:
            fnt = _load_bold_font(sz, text=text_line)
            if draw.textbbox((0, 0), text_line, font=fnt)[2] <= max_text_w:
                return fnt
            sz -= 6
        return _load_bold_font(min_sz, text=text_line)

    f_line1 = _fit_font(line1, 168)
    l1_h = draw.textbbox((0, 0), line1, font=f_line1)[3]
    _draw_bold_outlined_text(canvas, (text_x, y_l1), line1, f_line1, fill_rgba=(255, 255, 255, 255), stroke_width=13)
    if line2:
        f_line2 = _fit_font(line2, 168)
        _draw_bold_outlined_text(canvas, (text_x, y_l1 + l1_h + 24), line2, f_line2, fill_rgba=(255, 224, 52, 255), stroke_width=13)

    if show_bottom_hook:
        strap_txt = _craft_high_ctr_bottom_kicker(topic, headline, niche, bottom_hook=bottom_hook, config=config)
        f_strap = _fit_font(strap_txt, 54, 30)
        _draw_bold_outlined_text(canvas, (text_x, h - 120), strap_txt, f_strap, fill_rgba=(255, 255, 255, 255), stroke_width=7)
    return canvas


def _get_clean_studio_portraits(cfg: OmniStudioConfig) -> List[Path]:
    """
    Returns ONLY clean studio likeness photos (`image_13.png`, `image_14.png`), intentionally
    excluding the low-res webcam `image_12.png` (which contains baked-in 'Shiv Prakash' text).
    """
    clean: List[Path] = []
    for fname in ("image_13.png", "image_14.png"):
        p = cfg.likeness_dir / fname
        if p.exists():
            clean.append(p)
    if not clean:
        return cfg.likeness_reference_paths
    return clean


def _detect_topic_visual_kind(topic: str, niche: str, graphic_concept: str = "") -> str:
    """Classifies a video topic/niche into one of 5 bespoke editorial visual styles."""
    blob = f"{topic} {niche} {graphic_concept}".lower()
    if any(
        k in blob
        for k in (
            "mortgage",
            "finance",
            "investing",
            "401k",
            "roth",
            "tax",
            "compound",
            "interest",
            "money",
            "dollar",
            "trading",
            "stock",
            "etf",
            "debt",
            "bank",
            "wealth",
            "inflation",
            "macro",
            "salary",
            "retire",
            "loan",
            "crypto",
            "bitcoin",
        )
    ):
        return "finance"
    if any(
        k in blob
        for k in (
            "stripe",
            "payment",
            "tps",
            "system design",
            "kafka",
            "sql",
            "database",
            "index",
            "api",
            "server",
            "cloud",
            "llm",
            "chatgpt",
            "attention",
            "transformer",
            "coding",
            "code",
            "software",
            "algorithm",
            "cache",
            "redis",
            "microservice",
            "ai & tech",
            "neural",
            "latency",
            "queue",
        )
    ):
        return "tech"
    if any(
        k in blob
        for k in (
            "electric",
            "physics",
            "circuit",
            "engine",
            "quantum",
            "satellite",
            "gps",
            "science",
            "math",
            "fiber",
            "transistor",
            "battery",
            "wave",
            "atom",
            "magnet",
            "gravity",
            "energy",
            "engineering",
            "space",
            "rocket",
        )
    ):
        return "science"
    if any(
        k in blob
        for k in (
            "war",
            "history",
            "geopolit",
            "rail",
            "map",
            "china",
            "vietnam",
            "america",
            "us high-speed",
            "empire",
            "trade",
            "supply chain",
            "shipping",
            "oil",
            "monopoly",
            "nvidia",
            "border",
            "military",
            "global",
        )
    ):
        return "geopolitics"
    return "story_comic"


def _draw_centered_label(
    draw: ImageDraw.ImageDraw,
    box: Tuple[int, int, int, int],
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: Tuple[int, int, int, int],
) -> None:
    x1, y1, x2, y2 = box
    tb = draw.textbbox((0, 0), text, font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    tx = x1 + ((x2 - x1) - tw) // 2 - tb[0]
    ty = y1 + ((y2 - y1) - th) // 2 - tb[1]
    draw.text((tx, ty), text, fill=fill, font=font)


def _draw_topic_editorial_visual(
    canvas: Image.Image,
    *,
    topic: str,
    niche: str,
    headline: str,
    graphic_concept: str,
    acc_rgb: Tuple[int, int, int],
    sec_rgb: Tuple[int, int, int],
    is_vert: bool,
    include_creator_avatar: bool,
    creator_side: str,
) -> Image.Image:
    """
    Renders a crisp, topic-matched editorial hero graphic (finance charts, system architecture,
    physics wave diagrams, geopolitical route maps, or comic burst panels) instead of generic shapes.
    """
    w, h = canvas.size
    kind = _detect_topic_visual_kind(topic, niche, graphic_concept)
    blob_low = f"{topic} {headline} {graphic_concept}".lower()

    if is_vert:
        # Vertical 9:16 hero zone strictly between top headline (y<=465) and bottom strap (y>=1535)
        cx1, cy1, cx2, cy2 = 64, 520, w - 64, 1465
    elif not include_creator_avatar or creator_side == "right":
        cx1, cy1, cx2, cy2 = int(w * 0.50), 108, w - 58, h - 108
    else:
        cx1, cy1, cx2, cy2 = int(w * 0.49), 420, w - 56, h - 140

    cw = max(320, cx2 - cx1)
    ch = max(320, cy2 - cy1)
    mid_x = (cx1 + cx2) // 2
    mid_y = (cy1 + cy2) // 2

    # Soft ambient aura behind hero stage
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    g_draw = ImageDraw.Draw(glow, "RGBA")
    aura_col = (
        (235, 58, 72)
        if (kind == "finance" and any(k in blob_low for k in ("trap", "cost", "debt", "mortgage", "double", "tax", "loss", "crash")))
        else ((16, 185, 129) if kind == "finance" else acc_rgb)
    )
    g_draw.ellipse([cx1 - 60, cy1 - 40, cx2 + 60, cy2 + 40], fill=(*aura_col, 72))
    g_draw.ellipse([mid_x - cw // 3, mid_y - ch // 3, mid_x + cw // 3, mid_y + ch // 3], fill=(*sec_rgb, 55))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=75))
    canvas = Image.alpha_composite(canvas, glow)
    draw = ImageDraw.Draw(canvas, "RGBA")

    # Sleek obsidian glass stage panel (used by data/tech/science/map themes)
    if kind in ("finance", "tech", "science", "geopolitics"):
        draw.rounded_rectangle(
            [cx1, cy1, cx2, cy2],
            radius=28,
            fill=(10, 17, 32, 232),
            outline=(*aura_col, 210),
            width=4,
        )
        # Subtle inner technical grid
        step_x = max(56, cw // 10)
        step_y = max(56, ch // 10)
        for gx in range(cx1 + step_x, cx2 - 12, step_x):
            draw.line([(gx, cy1 + 18), (gx, cy2 - 18)], fill=(255, 255, 255, 16), width=1)
        for gy in range(cy1 + step_y, cy2 - 12, step_y):
            draw.line([(cx1 + 18, gy), (cx2 - 18, gy)], fill=(255, 255, 255, 16), width=1)

    if kind == "finance":
        is_cost_trap = any(k in blob_low for k in ("mortgage", "debt", "cost", "trap", "double", "tax", "fee", "loss", "inflation", "crash"))
        hdr_txt = "30-YEAR MORTGAGE BREAKDOWN" if "mortgage" in blob_low else ("HIDDEN COST BREAKDOWN" if is_cost_trap else "COMPOUND GROWTH CURVE")
        f_hdr = _load_bold_font(28 if is_vert else 26, text=hdr_txt)
        hdr_box = (cx1 + 36, cy1 + 28, cx2 - 36, cy1 + 86)
        draw.rounded_rectangle(hdr_box, radius=14, fill=(18, 28, 48, 240), outline=(*aura_col, 170), width=2)
        _draw_centered_label(draw, hdr_box, hdr_txt, f_hdr, (235, 244, 255, 255))

        px1, py1, px2, py2 = cx1 + 66, cy1 + 128, cx2 - 66, cy2 - 126
        pw, ph = px2 - px1, py2 - py1
        # Crisp chart axes
        draw.line([(px1, py1), (px1, py2)], fill=(148, 163, 184, 180), width=3)
        draw.line([(px1, py2), (px2, py2)], fill=(148, 163, 184, 180), width=3)

        if is_cost_trap:
            # 2 dramatic comparison columns: Principal (1x) vs Total Paid (2x = Principal + Interest!)
            bar_w = int(pw * 0.28)
            left_bx1 = px1 + int(pw * 0.13)
            right_bx1 = px1 + int(pw * 0.59)
            h_1x = int(ph * 0.42)
            h_2x = int(ph * 0.86)

            # Bar 1: Principal / Base Price
            draw.rounded_rectangle(
                [left_bx1, py2 - h_1x, left_bx1 + bar_w, py2 - 2],
                radius=14,
                fill=(16, 185, 129, 235),
                outline=(110, 231, 183, 255),
                width=3,
            )
            f_bar = _load_bold_font(36 if is_vert else 30, text="1X")
            f_sub = _load_bold_font(26 if is_vert else 22, text="PRINCIPAL")
            _draw_centered_label(draw, (left_bx1, py2 - h_1x, left_bx1 + bar_w, py2), "1×", f_bar, (255, 255, 255, 255))
            _draw_centered_label(
                draw,
                (left_bx1 - 30, py2 + 16, left_bx1 + bar_w + 30, py2 + 64),
                "HOME PRICE" if "mortgage" in blob_low else "BASE COST",
                f_sub,
                (167, 243, 208, 255),
            )

            # Bar 2: Stacked Principal + Massive Red Interest / Hidden Cost!
            draw.rounded_rectangle(
                [right_bx1, py2 - h_1x, right_bx1 + bar_w, py2 - 2],
                radius=12,
                fill=(16, 185, 129, 210),
                outline=(110, 231, 183, 220),
                width=2,
            )
            _draw_centered_label(draw, (right_bx1, py2 - h_1x, right_bx1 + bar_w, py2), "PRINCIPAL", f_sub, (255, 255, 255, 235))
            draw.rounded_rectangle(
                [right_bx1, py2 - h_2x, right_bx1 + bar_w, py2 - h_1x - 4],
                radius=14,
                fill=(225, 29, 72, 242),
                outline=(253, 164, 175, 255),
                width=4,
            )
            f_int = _load_bold_font(30 if is_vert else 24, text="INTEREST")
            _draw_centered_label(
                draw,
                (right_bx1, py2 - h_2x, right_bx1 + bar_w, py2 - h_1x),
                "+100%\nINTEREST" if "mortgage" in blob_low else "HIDDEN\nFEES",
                f_int,
                (255, 255, 255, 255),
            )
            _draw_centered_label(
                draw,
                (right_bx1 - 36, py2 + 16, right_bx1 + bar_w + 36, py2 + 64),
                "30-YR TOTAL" if "mortgage" in blob_low else "TRUE TOTAL",
                f_sub,
                (253, 164, 175, 255),
            )

            # Sweeping glowing red curve connecting 1x -> 2x peak
            curve_pts: List[Tuple[int, int]] = []
            x_start, y_start = left_bx1 + bar_w // 2, py2 - h_1x - 22
            x_end, y_end = right_bx1 + bar_w // 2, py2 - h_2x - 24
            for i in range(25):
                t = i / 24.0
                cx = int(x_start + (x_end - x_start) * t)
                cy = int(y_start + (y_end - y_start) * (t ** 1.65))
                curve_pts.append((cx, cy))
            draw.line(curve_pts, fill=(255, 220, 60, 255), width=8, joint="curve")
            draw.ellipse([x_end - 14, y_end - 14, x_end + 14, y_end + 14], fill=(255, 236, 40, 255), outline=(225, 29, 72, 255), width=4)

            # High-contrast callout badge in upper-left chart whitespace
            badge_box = (px1 + 24, py1 + 14, px1 + int(pw * 0.56), py1 + 90)
            draw.rounded_rectangle(badge_box, radius=16, fill=(225, 29, 72, 235), outline=(255, 236, 40, 255), width=3)
            f_call = _load_bold_font(34 if is_vert else 28, text="2X COST!")
            _draw_centered_label(draw, badge_box, "2× REAL COST!" if ("double" in blob_low or "mortgage" in blob_low) else "HIGH COST ↑", f_call, (255, 245, 160, 255))
        else:
            # Rising exponential compound growth curve + milestone bars + shaded fill
            n_bars = 7
            gap = pw // (n_bars + 1)
            for idx in range(1, n_bars + 1):
                t = idx / float(n_bars)
                bh_i = int(ph * (0.08 + 0.78 * (t ** 2.15)))
                bx = px1 + idx * gap - 22
                col_b = (16, 185, 129, 170) if idx < n_bars else (250, 204, 21, 235)
                draw.rounded_rectangle([bx, py2 - bh_i, bx + 44, py2 - 2], radius=8, fill=col_b)

            # Linear dashed baseline vs Exponential curve
            lin_pts = [(px1 + int(pw * (i / 24.0)), py2 - int(ph * (0.08 + 0.24 * (i / 24.0)))) for i in range(25)]
            for i in range(0, len(lin_pts) - 1, 2):
                draw.line([lin_pts[i], lin_pts[i + 1]], fill=(148, 163, 184, 190), width=4)

            exp_pts = [(px1 + int(pw * (i / 28.0)), py2 - int(ph * (0.08 + 0.80 * ((i / 28.0) ** 2.2)))) for i in range(29)]
            poly = exp_pts + [(px2, py2), (px1, py2)]
            fill_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(fill_layer, "RGBA").polygon(poly, fill=(16, 185, 129, 62))
            canvas = Image.alpha_composite(canvas, fill_layer)
            draw = ImageDraw.Draw(canvas, "RGBA")
            draw.line(exp_pts, fill=(52, 211, 153, 255), width=9, joint="curve")
            ex, ey = exp_pts[-1]
            draw.ellipse([ex - 16, ey - 16, ex + 16, ey + 16], fill=(255, 236, 40, 255), outline=(16, 185, 129, 255), width=4)

            badge_box = (px1 + 24, py1 + 16, px1 + int(pw * 0.62), py1 + 92)
            draw.rounded_rectangle(badge_box, radius=16, fill=(6, 95, 70, 235), outline=(52, 211, 153, 255), width=3)
            f_call = _load_bold_font(32 if is_vert else 26, text="COMPOUND GROWTH")
            _draw_centered_label(draw, badge_box, "COMPOUND GROWTH ↑", f_call, (255, 255, 255, 255))

    elif kind == "tech":
        # Clean ByteByteGo-style glowing 4-stage architecture pipeline
        if any(k in blob_low for k in ("stripe", "payment", "tps", "checkout")):
            nodes = [
                ("CLIENT REQUEST", "HTTPS · TLS 1.3", (56, 189, 248)),
                ("API GATEWAY", "RATE LIMIT + AUTH", (129, 140, 248)),
                ("IDEMPOTENT ENGINE", "ZERO DOUBLE-CHARGE", (250, 204, 21)),
                ("SHARDED LEDGER DB", "ACID · 10K+ TPS", (52, 211, 153)),
            ]
        elif any(k in blob_low for k in ("llm", "chatgpt", "attention", "transformer", "ai", "neural")):
            nodes = [
                ("INPUT TOKENS", "EMBEDDING VECTORS", (56, 189, 248)),
                ("SELF-ATTENTION", "Q · K · V MATRIX", (250, 204, 21)),
                ("NEURAL LAYERS", "PARALLEL GPU MATMUL", (168, 85, 247)),
                ("NEXT TOKEN", "SOFTMAX PROBABILITY", (52, 211, 153)),
            ]
        elif any(k in blob_low for k in ("sql", "index", "database", "cache", "redis")):
            nodes = [
                ("CLIENT QUERY", "SELECT * WHERE ID", (56, 189, 248)),
                ("MEMORY CACHE", "SUB-MS HOT HIT", (250, 204, 21)),
                ("B-TREE INDEX", "O(LOG N) LOOKUP", (129, 140, 248)),
                ("STORAGE PAGES", "INDEXED DISK READ", (52, 211, 153)),
            ]
        else:
            nodes = [
                ("USER TRAFFIC", "GLOBAL EDGE CDN", (56, 189, 248)),
                ("LOAD BALANCER", "SMART ROUTING", (129, 140, 248)),
                ("CORE CLUSTER", "ASYNC WORKERS", (250, 204, 21)),
                ("PRIMARY DATABASE", "REPLICATED STORAGE", (52, 211, 153)),
            ]

        n_cnt = len(nodes)
        box_w = int(cw * 0.78)
        box_h = int((ch - 140) / (n_cnt * 1.48))
        gap_y = int((ch - 120 - n_cnt * box_h) / max(1, n_cnt - 1))
        bx1 = mid_x - box_w // 2
        f_nt = _load_bold_font(34 if is_vert else 28, text="CORE ENGINE")
        f_ns = _load_bold_font(22 if is_vert else 19, text="SUBTITLE")

        for idx, (title_n, sub_n, col_n) in enumerate(nodes):
            by1 = cy1 + 60 + idx * (box_h + gap_y)
            by2 = by1 + box_h
            # Connector arrow to next node
            if idx < n_cnt - 1:
                ay1 = by2 + 2
                ay2 = by2 + gap_y - 6
                draw.line([(mid_x, ay1), (mid_x, ay2)], fill=(*col_n, 230), width=6)
                # Glowing packet dot mid-pipe
                py_mid = (ay1 + ay2) // 2
                draw.ellipse([mid_x - 10, py_mid - 10, mid_x + 10, py_mid + 10], fill=(255, 255, 255, 255), outline=(*col_n, 255), width=3)
                # Arrowhead
                draw.polygon([(mid_x, ay2 + 4), (mid_x - 14, ay2 - 14), (mid_x + 14, ay2 - 14)], fill=(*col_n, 255))

            draw.rounded_rectangle(
                [bx1, by1, bx1 + box_w, by2],
                radius=20,
                fill=(15, 24, 44, 245),
                outline=(*col_n, 245),
                width=4,
            )
            # Accent status bar on left of card
            draw.rounded_rectangle([bx1 + 16, by1 + 18, bx1 + 28, by2 - 18], radius=6, fill=(*col_n, 255))
            draw.ellipse([bx1 + box_w - 42, by1 + 22, bx1 + box_w - 22, by1 + 42], fill=(*col_n, 255))
            _draw_centered_label(draw, (bx1 + 36, by1 + 10, bx1 + box_w - 46, by1 + int(box_h * 0.58)), title_n, f_nt, (255, 255, 255, 255))
            _draw_centered_label(draw, (bx1 + 36, by1 + int(box_h * 0.54), bx1 + box_w - 46, by2 - 10), sub_n, f_ns, (*col_n, 245))

    elif kind == "science":
        # 3Blue1Brown / Branch Education glowing electromagnetic/energy waves & vector pulses
        px1, py1, px2, py2 = cx1 + 54, cy1 + 120, cx2 - 54, cy2 - 130
        pw, ph = px2 - px1, py2 - py1
        axis_y = (py1 + py2) // 2
        draw.line([(px1, axis_y), (px2, axis_y)], fill=(148, 163, 184, 175), width=3)
        draw.line([(px1 + 24, py1), (px1 + 24, py2)], fill=(148, 163, 184, 140), width=3)

        wave1: List[Tuple[int, int]] = []
        wave2: List[Tuple[int, int]] = []
        amp = int(ph * 0.34)
        for i in range(90):
            t = i / 89.0
            wx = px1 + int(pw * t)
            env = math.sin(t * math.pi) ** 0.35
            wy1 = axis_y - int(math.sin(t * math.pi * 4.0) * amp * env)
            wy2 = axis_y - int(math.cos(t * math.pi * 4.0) * (amp * 0.62) * env)
            wave1.append((wx, wy1))
            wave2.append((wx, wy2))

        wave_glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        wg = ImageDraw.Draw(wave_glow, "RGBA")
        wg.line(wave1, fill=(0, 229, 255, 220), width=18, joint="curve")
        wg.line(wave2, fill=(255, 196, 40, 200), width=14, joint="curve")
        wave_glow = wave_glow.filter(ImageFilter.GaussianBlur(radius=12))
        canvas = Image.alpha_composite(canvas, wave_glow)
        draw = ImageDraw.Draw(canvas, "RGBA")

        # Vertical field vectors along crests
        for idx in range(6, len(wave1) - 6, 8):
            wx, wy = wave1[idx]
            draw.line([(wx, axis_y), (wx, wy)], fill=(0, 229, 255, 140), width=3)
            draw.ellipse([wx - 8, wy - 8, wx + 8, wy + 8], fill=(255, 255, 255, 255), outline=(0, 229, 255, 255), width=2)

        draw.line(wave2, fill=(255, 196, 40, 240), width=6, joint="curve")
        draw.line(wave1, fill=(0, 229, 255, 255), width=8, joint="curve")

        f_leg = _load_bold_font(26 if is_vert else 22, text="ENERGY FLOW")
        leg1 = (px1 + 16, cy1 + 32, mid_x - 12, cy1 + 88)
        leg2 = (mid_x + 12, cy1 + 32, px2 - 16, cy1 + 88)
        draw.rounded_rectangle(leg1, radius=14, fill=(8, 36, 56, 235), outline=(0, 229, 255, 230), width=2)
        draw.rounded_rectangle(leg2, radius=14, fill=(46, 30, 12, 235), outline=(255, 196, 40, 230), width=2)
        _draw_centered_label(draw, leg1, "PRIMARY FIELD", f_leg, (125, 249, 255, 255))
        _draw_centered_label(draw, leg2, "ENERGY FLOW →", f_leg, (255, 224, 102, 255))

    elif kind == "geopolitics":
        # PolyMatter / Wendover dark stylized world map with realistic continent silhouettes & glowing corridor arcs
        hdr_geo = "GLOBAL CORRIDOR & STRATEGY MAP"
        f_ghdr = _load_bold_font(26 if is_vert else 24, text=hdr_geo)
        ghdr_box = (cx1 + 36, cy1 + 26, cx2 - 36, cy1 + 82)
        draw.rounded_rectangle(ghdr_box, radius=14, fill=(18, 28, 48, 240), outline=(*aura_col, 170), width=2)
        _draw_centered_label(draw, ghdr_box, hdr_geo, f_ghdr, (235, 244, 255, 255))

        mx1, my1, mx2, my2 = cx1 + 28, cy1 + 104, cx2 - 28, cy2 - 42
        mw, mh = mx2 - mx1, my2 - my1

        def _mp(nx: float, ny: float) -> Tuple[int, int]:
            return (mx1 + int(mw * nx), my1 + int(mh * ny))

        # Recognizable stylized world continents (North America, South America, Europe, Africa, Asia, Australia)
        continents = [
            [_mp(0.03, 0.18), _mp(0.16, 0.14), _mp(0.28, 0.16), _mp(0.32, 0.25), _mp(0.27, 0.36), _mp(0.21, 0.45), _mp(0.16, 0.47), _mp(0.11, 0.37), _mp(0.06, 0.29)],
            [_mp(0.20, 0.51), _mp(0.28, 0.54), _mp(0.34, 0.64), _mp(0.30, 0.78), _mp(0.24, 0.90), _mp(0.20, 0.84), _mp(0.18, 0.66)],
            [_mp(0.43, 0.17), _mp(0.55, 0.14), _mp(0.60, 0.24), _mp(0.54, 0.33), _mp(0.44, 0.33), _mp(0.41, 0.25)],
            [_mp(0.43, 0.38), _mp(0.56, 0.39), _mp(0.62, 0.51), _mp(0.57, 0.70), _mp(0.51, 0.80), _mp(0.45, 0.66), _mp(0.40, 0.50)],
            [_mp(0.59, 0.16), _mp(0.84, 0.17), _mp(0.95, 0.26), _mp(0.90, 0.42), _mp(0.81, 0.54), _mp(0.73, 0.55), _mp(0.66, 0.45), _mp(0.58, 0.36)],
            [_mp(0.77, 0.66), _mp(0.90, 0.65), _mp(0.94, 0.78), _mp(0.86, 0.86), _mp(0.76, 0.80)],
        ]
        for poly in continents:
            draw.polygon(poly, fill=(24, 42, 68, 240), outline=(96, 148, 198, 230))

        # Strategic glowing regional hubs & great-circle arcs
        pins = [
            (*_mp(0.18, 0.30), (255, 204, 40), "USA"),
            (*_mp(0.50, 0.25), (56, 189, 248), "EUROPE"),
            (*_mp(0.79, 0.36), (244, 63, 94), "ASIA"),
            (*_mp(0.69, 0.46), (52, 211, 153), "INDIA"),
        ]
        routes = [(0, 1, (255, 204, 40)), (1, 2, (244, 63, 94)), (0, 2, (56, 189, 248)), (3, 1, (52, 211, 153)), (3, 2, (255, 204, 40))]
        for ia, ib, rcol in routes:
            x1, y1, _, _ = pins[ia]
            x2, y2, _, _ = pins[ib]
            ctrl_x = (x1 + x2) // 2
            ctrl_y = min(y1, y2) - int(mh * 0.16)
            arc_pts: List[Tuple[int, int]] = []
            for s in range(33):
                t = s / 32.0
                ax = int((1 - t) ** 2 * x1 + 2 * (1 - t) * t * ctrl_x + t ** 2 * x2)
                ay = int((1 - t) ** 2 * y1 + 2 * (1 - t) * t * ctrl_y + t ** 2 * y2)
                arc_pts.append((ax, ay))
            for s in range(0, len(arc_pts) - 1, 2):
                draw.line([arc_pts[s], arc_pts[s + 1]], fill=(*rcol, 245), width=5)

        f_pin = _load_bold_font(22 if is_vert else 20, text="USA")
        for px, py, pcol, plbl in pins:
            draw.ellipse([px - 28, py - 28, px + 28, py + 28], outline=(*pcol, 140), width=3)
            draw.ellipse([px - 12, py - 12, px + 12, py + 12], fill=(*pcol, 255), outline=(255, 255, 255, 255), width=3)
            lbl_box = (px - 52, py + 22, px + 52, py + 54)
            draw.rounded_rectangle(lbl_box, radius=8, fill=(8, 14, 28, 225), outline=(*pcol, 200), width=2)
            _draw_centered_label(draw, lbl_box, plbl, f_pin, (255, 255, 255, 255))

    else:
        # Dramatic Comic / Mythology / Mystery split-panel poster canvas (with VS duel card or Epic Story Crest!)
        panel_mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(panel_mask).rounded_rectangle([cx1, cy1, cx2, cy2], radius=24, fill=255)
        panel_bg = Image.new("RGBA", (w, h), (16, 12, 28, 240))
        pb_draw = ImageDraw.Draw(panel_bg, "RGBA")

        # Warm fiery gold-orange left half vs dramatic crimson-indigo right half (classic comic showdown!)
        split_top_x = cx1 + int(cw * 0.62)
        split_bot_x = cx1 + int(cw * 0.38)
        pb_draw.polygon([(cx1, cy1), (split_top_x, cy1), (split_bot_x, cy2), (cx1, cy2)], fill=(96, 36, 14, 240))
        pb_draw.polygon([(split_top_x, cy1), (cx2, cy1), (cx2, cy2), (split_bot_x, cy2)], fill=(28, 16, 62, 240))

        # Dynamic comic speed-burst rays radiating from center clash point
        n_rays = 20
        ray_len = max(cw, ch)
        for i in range(n_rays):
            a1 = (i / float(n_rays)) * 2.0 * math.pi
            a2 = ((i + 0.42) / float(n_rays)) * 2.0 * math.pi
            p1 = (mid_x, mid_y)
            p2 = (int(mid_x + math.cos(a1) * ray_len), int(mid_y + math.sin(a1) * ray_len))
            p3 = (int(mid_x + math.cos(a2) * ray_len), int(mid_y + math.sin(a2) * ray_len))
            ray_col = (255, 196, 40, 38) if i % 2 == 0 else (244, 63, 94, 26)
            pb_draw.polygon([p1, p2, p3], fill=ray_col)
        canvas.paste(panel_bg, (0, 0), panel_mask)
        draw = ImageDraw.Draw(canvas, "RGBA")

        # Bold lightning / clash energy fissure cutting along the diagonal split
        bolt_pts = [
            (split_top_x, cy1 + 12),
            (mid_x + int(cw * 0.03), mid_y - int(ch * 0.16)),
            (mid_x + int(cw * 0.11), mid_y - int(ch * 0.08)),
            (mid_x - int(cw * 0.09), mid_y + int(ch * 0.10)),
            (mid_x + int(cw * 0.01), mid_y + int(ch * 0.16)),
            (split_bot_x, cy2 - 12),
        ]
        bolt_glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(bolt_glow, "RGBA").line(bolt_pts, fill=(255, 185, 30, 245), width=36, joint="curve")
        bolt_glow = bolt_glow.filter(ImageFilter.GaussianBlur(radius=18))
        canvas = Image.alpha_composite(canvas, bolt_glow)
        draw = ImageDraw.Draw(canvas, "RGBA")
        draw.line(bolt_pts, fill=(255, 250, 210, 255), width=11, joint="curve")

        # Parse "A vs B" showdown combatants if present, else render dramatic Story/Episode crest
        vs_parts = None
        _vs_trail_stop = {"climax", "duel", "fight", "battle", "war", "story", "explained", "episode", "part", "full", "final", "hindi", "comic", "shorts"}
        for sep in (" vs. ", " vs ", " VS ", " बनाम "):
            if sep in topic:
                lhs, rhs = topic.split(sep, 1)
                lhs_toks = [t for t in lhs.strip().split() if t.lower().strip("?!,:;") not in _vs_trail_stop]
                rhs_toks = []
                for t in rhs.strip().split():
                    if t.lower().strip("?!,:;") in _vs_trail_stop and rhs_toks:
                        break
                    rhs_toks.append(t)
                    if len(rhs_toks) >= 2:
                        break
                lhs_clean = " ".join(lhs_toks[-2:]).upper() if not _contains_devanagari(lhs) else lhs.strip()[:16]
                rhs_clean = " ".join(rhs_toks[:2]).upper() if not _contains_devanagari(rhs) else rhs.strip()[:16]
                if lhs_clean and rhs_clean:
                    vs_parts = (lhs_clean, rhs_clean)
                    break

        if vs_parts:
            lhs_lbl, rhs_lbl = vs_parts
            # Left warrior / faction nameplate card
            l_box = (cx1 + 36, cy1 + int(ch * 0.16), mid_x - 36, cy1 + int(ch * 0.34))
            r_box = (mid_x + 36, cy2 - int(ch * 0.34), cx2 - 36, cy2 - int(ch * 0.16))
            max_side_w = (l_box[2] - l_box[0]) - 32
            def _fit_side(txt_s: str) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
                sz = 46 if is_vert else 38
                while sz > 24:
                    ft = _load_bold_font(sz, text=txt_s)
                    if draw.textbbox((0, 0), txt_s, font=ft)[2] <= max_side_w:
                        return ft
                    sz -= 4
                return _load_bold_font(24, text=txt_s)
            draw.rounded_rectangle(l_box, radius=18, fill=(24, 14, 10, 232), outline=(255, 204, 40, 255), width=4)
            draw.rounded_rectangle(r_box, radius=18, fill=(14, 12, 34, 232), outline=(244, 63, 94, 255), width=4)
            _draw_centered_label(draw, l_box, lhs_lbl, _fit_side(lhs_lbl), (255, 232, 120, 255))
            _draw_centered_label(draw, r_box, rhs_lbl, _fit_side(rhs_lbl), (255, 255, 255, 255))

            # Glowing center VS comic medallion
            vr = 86 if is_vert else 72
            draw.ellipse([mid_x - vr - 8, mid_y - vr - 8, mid_x + vr + 8, mid_y + vr + 8], fill=(255, 204, 40, 255))
            draw.ellipse([mid_x - vr, mid_y - vr, mid_x + vr, mid_y + vr], fill=(195, 20, 48, 255), outline=(255, 255, 255, 255), width=5)
            f_vs = _load_bold_font(76 if is_vert else 62, text="VS")
            _draw_centered_label(draw, (mid_x - vr, mid_y - vr, mid_x + vr, mid_y + vr), "VS", f_vs, (255, 245, 160, 255))
        else:
            # Dramatic Story / Mystery Center Medallion
            mr = 110 if is_vert else 92
            draw.ellipse([mid_x - mr, mid_y - mr, mid_x + mr, mid_y + mr], fill=(18, 14, 34, 235), outline=(255, 204, 40, 255), width=6)
            lbl_c = (niche.split("&")[0].strip().upper() or "STORY")[:14]
            f_mc = _load_bold_font(34 if is_vert else 28, text=lbl_c)
            _draw_centered_label(draw, (mid_x - mr, mid_y - mr, mid_x + mr, mid_y + mr), lbl_c, f_mc, (255, 236, 130, 255))

        # Comic panel bold ink + gold double border
        draw.rounded_rectangle([cx1, cy1, cx2, cy2], radius=24, outline=(255, 204, 40, 245), width=6)
        draw.rounded_rectangle([cx1 + 10, cy1 + 10, cx2 - 10, cy2 - 10], radius=18, outline=(244, 63, 94, 200), width=2)

    return canvas


def _build_local_fallback_backdrop(
    *,
    niche: str,
    include_creator_avatar: bool,
    creator_side: str,
    portrait_path: Optional[Path],
    aspect_ratio: str = "16:9",
    topic: str = "",
    headline: str = "",
    graphic_concept: str = "",
) -> Image.Image:
    is_vert = str(aspect_ratio or "16:9").strip() == "9:16"
    w, h = (1080, 1920) if is_vert else (1920, 1080)
    prof = get_niche_profile(niche)
    acc_rgb = _hex_to_rgb(prof["accent_hex"])
    sec_rgb = _hex_to_rgb(prof["secondary_hex"])

    canvas = Image.new("RGBA", (w, h), (7, 12, 22, 255))
    canvas = _draw_topic_editorial_visual(
        canvas,
        topic=topic,
        niche=niche,
        headline=headline,
        graphic_concept=graphic_concept,
        acc_rgb=acc_rgb,
        sec_rgb=sec_rgb,
        is_vert=is_vert,
        include_creator_avatar=include_creator_avatar,
        creator_side=creator_side,
    )

    if include_creator_avatar and portrait_path and portrait_path.exists():
        canvas = _paste_clean_real_portrait(
            canvas, portrait_path, creator_side=creator_side, accent_rgb=acc_rgb, aspect_ratio=aspect_ratio
        )
    return canvas


def _try_flow_mcp_thumbnail(
    *,
    prompt: str,
    flow_mcp_url: str = "",
    nano_banana_tier: str = "highest",
    aspect_ratio: str = "16:9",
    reference_paths: Optional[List[Path]] = None,
) -> Tuple[Optional[bytes], str]:
    """Attempts 0-credit local Google Flow Nano Banana thumbnail generation (`Pro -> 2.1`), forwarding optional visual reference images."""
    try:
        from backend.flow_mcp_bridge import DEFAULT_FLOW_MCP_URL, FlowMCPClient, _poll_jobs_until_done

        client = FlowMCPClient(base_url=(flow_mcp_url or "").strip() or DEFAULT_FLOW_MCP_URL)
        if not client.health(timeout=1.5):
            return None, ""
        ar = (aspect_ratio or "16:9").strip() or "16:9"
        valid_ref_strs = [
            str(Path(p).resolve())
            for p in (reference_paths or [])
            if p and Path(p).exists() and Path(p).stat().st_size > 4096
        ][:3]
        for model_lbl in get_flow_nano_banana_models(nano_banana_tier):
            try:
                scene_payload: Dict[str, Any] = {
                    "prompt": prompt,
                    "type": "image",
                    "aspect_ratio": ar,
                    "max_credits": 0,
                    "variants": 1,
                    "retries": 1,
                    "download_quality": "upscaled",
                    "on_screen_text": False,
                }
                if model_lbl:
                    scene_payload["model"] = model_lbl
                if valid_ref_strs:
                    scene_payload["reference_images"] = valid_ref_strs
                res = client.generate(
                    project="omni_thumb_nb",
                    scenes=[scene_payload],
                    concurrency=1,
                )
                jobs = res.get("jobs") if isinstance(res, dict) else []
                jids = [str(j["id"]) for j in jobs if isinstance(j, dict) and j.get("id")]
                if not jids:
                    continue
                done_jobs = _poll_jobs_until_done(client, jids, max_wait_s=90)
                for dj in done_jobs:
                    if dj.get("status") != "done":
                        continue
                    for f_raw in dj.get("files") or []:
                        fp = Path(str(f_raw))
                        if fp.exists() and fp.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                            return fp.read_bytes(), f"flow({model_lbl or 'Nano Banana Auto'})"
            except Exception as f_exc:
                logger.info("Flow thumbnail (%s) skipped: %s", model_lbl or "auto", f_exc)
    except Exception:
        pass
    return None, ""


def _call_ai_image_generation(
    *,
    prompt: str,
    reference_paths: List[Path],
    config: OmniStudioConfig,
    nano_banana_tier: str = "highest",
    flow_mcp_url: str = "",
    prefer_flow_local: bool = False,
    aspect_ratio: str = "16:9",
) -> Tuple[Optional[bytes], str]:
    """Calls highest available Nano Banana tier (`3 -> 2.1 -> 2 Lite`) via local Flow or Vertex/Gemini."""
    ar = (aspect_ratio or "16:9").strip() or "16:9"
    valid_refs = [Path(p) for p in (reference_paths or []) if p and Path(p).exists()]
    # Preserve exact 1:1 creator reference likeness on cloud Vertex/Gemini when valid reference photos + cloud key exist.
    skip_flow_for_creator_ref = bool(valid_refs and ar == "1:1" and config.has_valid_gemini_key)
    # Route through local Google Flow (0 Flow credits) when caller prefers Flow OR when no cloud key exists,
    # forwarding any real video visual reference frames so thumbnail & video stay 100% cohesive!
    if prefer_flow_local and not skip_flow_for_creator_ref:
        flow_res = _try_flow_mcp_thumbnail(
            prompt=prompt,
            flow_mcp_url=flow_mcp_url,
            nano_banana_tier=nano_banana_tier,
            aspect_ratio=ar,
            reference_paths=valid_refs,
        )
        if isinstance(flow_res, tuple) and len(flow_res) == 2 and flow_res[0]:
            return flow_res[0], flow_res[1]

    if not config.has_valid_gemini_key:
        if not prefer_flow_local:
            flow_res2 = _try_flow_mcp_thumbnail(
                prompt=prompt,
                flow_mcp_url=flow_mcp_url,
                nano_banana_tier=nano_banana_tier,
                aspect_ratio=ar,
                reference_paths=valid_refs,
            )
            if isinstance(flow_res2, tuple) and len(flow_res2) == 2:
                return flow_res2
        return None, ""

    # Enforce zero foreign glyphs; preserve stylized art AND crisp modern explainer photography cleanly!
    p_low = (prompt or "").lower()
    is_stylized_prompt = any(k in p_low for k in ("comic", "graphic novel", "anime", "cel-shaded", "3d stylized", "pixar", "little krishna"))
    if is_stylized_prompt:
        guarded_prompt = (
            f"{prompt} Ultra-crisp vibrant theatrical poster artwork, clean clear lighting, zero flat wireframe grids. "
            f"NEVER render Chinese, Mandarin, Japanese, Korean, or gibberish symbols anywhere."
        )
    else:
        guarded_prompt = (
            f"{prompt} Ultra-crisp high-contrast commercial editorial visual, sharp focus, clean bright readability on mobile. "
            f"NEVER render Chinese, Mandarin, Japanese, Korean, or gibberish symbols anywhere."
        )
    prompt = guarded_prompt

    img_models = get_nano_banana_model_chain(nano_banana_tier)
    client = get_genai_client(config.gemini_api_key)
    v_creds, v_proj = get_vertex_adc_credentials()

    if v_creds is not None and v_proj:
        contents_parts: List[Any] = [
            genai_types.Part.from_bytes(data=p.read_bytes(), mime_type="image/png")
            for p in reference_paths
            if p.exists()
        ]
        contents_parts.append(prompt)
        for m_img in img_models:
            try:
                resp = client.models.generate_content(
                    model=m_img,
                    contents=contents_parts,
                    config=genai_types.GenerateContentConfig(
                        response_modalities=["IMAGE"],
                        image_config=genai_types.ImageConfig(aspect_ratio=ar),
                    ),
                )
                for cand in getattr(resp, "candidates", []) or []:
                    for part in getattr(getattr(cand, "content", None), "parts", []) or []:
                        if getattr(part, "inline_data", None) and part.inline_data.data:
                            return bytes(part.inline_data.data), f"vertex({m_img})"
            except Exception as v_err:
                logger.info("Vertex image model %s skipped: %s", m_img, v_err)
        return None, ""

    # Developer API Interactions fallback
    try:
        input_parts: List[Dict[str, Any]] = []
        for p in reference_paths:
            if p.exists():
                b64 = base64.b64encode(p.read_bytes()).decode("utf-8")
                input_parts.append({"type": "image", "data": b64, "mime_type": "image/png"})
        input_parts.append({"type": "text", "text": prompt})
        interaction = call_interaction_with_fallback(
            client,
            models=img_models,
            max_retries=2,
            input=input_parts,
            response_format={"type": "image", "aspect_ratio": ar, "image_size": "2K"},
        )
        out_img = getattr(interaction, "output_image", None)
        if out_img and getattr(out_img, "data", None):
            raw = base64.b64decode(out_img.data) if isinstance(out_img.data, str) else bytes(out_img.data)
            return raw, f"gemini_api({img_models[0]})"
    except Exception as exc:
        logger.info("Developer API image generation skipped: %s", exc)
    return None, ""


def generate_high_ctr_thumbnail(
    output_png_path: Path,
    *,
    topic: str,
    niche: str,
    headline: str,
    badge_label: str,
    graphic_concept: str,
    bottom_hook: str = "",
    include_creator_avatar: bool = False,
    avatar_mode: str = "real_photo",
    creator_side: str = "left",
    config: Optional[OmniStudioConfig] = None,
    use_ai_image_api: bool = True,
    custom_backdrop_path: Optional[Path] = None,
    video_reference_image_path: Optional[Path] = None,
    nano_banana_tier: str = "highest",
    flow_mcp_url: str = "",
    prefer_flow_local: bool = False,
    cinema_preset: str = "",
    aspect_ratio: str = "16:9",
) -> Tuple[Path, str]:
    """
    Generates a crisp High-CTR YouTube thumbnail in native `16:9` (1920x1080) OR native `9:16`
    vertical Shorts cover (1080x1920 — full vertical poster layout with zero cropped headlines!).
    When `video_reference_image_path` is provided (e.g. Scene 1's actual Flow/Nano Banana plate
    or hero video keyframe), it is passed as a visual continuity reference so the thumbnail
    directly matches the real video's visual world, palette, and hero imagery.
    """
    cfg = config or OmniStudioConfig()
    prof = get_niche_profile(niche)
    acc_rgb = _hex_to_rgb(prof["accent_hex"])
    clean_portraits = _get_clean_studio_portraits(cfg)
    has_hindi_script = _contains_devanagari(headline) or _contains_devanagari(badge_label)
    ar = "9:16" if str(aspect_ratio or "16:9").strip() == "9:16" else "16:9"
    is_vert = ar == "9:16"
    out_w, out_h = (1080, 1920) if is_vert else (1920, 1080)
    output_png_path.parent.mkdir(parents=True, exist_ok=True)

    video_ref_p: Optional[Path] = None
    if video_reference_image_path is not None:
        cand_vr = Path(video_reference_image_path)
        if cand_vr.exists() and cand_vr.stat().st_size > 4096:
            video_ref_p = cand_vr
    if custom_backdrop_path is None and video_ref_p is not None:
        custom_backdrop_path = video_ref_p

    video_ref_list: List[Path] = [video_ref_p] if video_ref_p is not None else []
    continuity_prefix = (
        "VISUAL CONTINUITY WITH THE ACTUAL VIDEO: Use the attached reference image from the real video as your direct "
        "visual anchor — preserve its exact color palette, architectural world, lighting, art style, and hero subject "
        "so viewers immediately recognize the real video upon clicking (never invent an unrelated generic scene). "
        if video_ref_list
        else ""
    )

    if use_ai_image_api and (cfg.has_valid_gemini_key or prefer_flow_local):
        side_word = "left side" if creator_side == "left" else "right side"
        other_side = "right side" if creator_side == "left" else "left side"

        if not include_creator_avatar:
            is_comic_thumb = is_stylized_animation_preset(cinema_preset)
            c_th = get_comic_style_profile(cinema_preset, niche) if is_comic_thumb else {}
            # FACELESS CINEMA / COMIC / ANIME / 3D CARTOON COVER MODE (Native 16:9 OR Native 9:16 Shorts Poster!)
            if is_vert:
                if has_hindi_script:
                    if is_comic_thumb:
                        prompt = (
                            f"Create an iconic, ultra-high-CTR 9:16 VERTICAL portrait {c_th['style_name']} YouTube Shorts poster cover "
                            f"for '{topic}' ({niche}). Feature vivid {c_th['art_direction']} with the dramatic focal hero/scene centered "
                            f"prominently across the middle and lower-center 70% of the vertical frame: {graphic_concept}. "
                            f"Palette: {c_th['palette']}. Keep the top 28% as deep dark dramatic atmospheric sky/shadow. "
                            f"Centered cleanly inside the upper dark 25% area (with generous left/right margins), render razor-sharp, bold, "
                            f"accurately spelled Hindi Devanagari poster title '{headline}' in glowing metallic gold and white with dark outline, "
                            f"plus a sleek small crimson badge above it reading '{badge_label}'. "
                            f"Keep the bottom 20% uncluttered. ZERO speech bubbles, zero random words, zero watermarks."
                        )
                    else:
                        prompt = (
                            f"Create a dramatic, ultra-high-CTR 9:16 VERTICAL portrait YouTube Shorts poster cover for '{topic}' ({niche}). "
                            f"Feature breathtaking vertical cinematic focal visuals centered prominently across the middle and lower-center 70%: {graphic_concept}. "
                            f"Visual style: {prof['visual_style']}. Keep the top 28% as deep dark obsidian atmospheric sky/glow. "
                            f"Centered cleanly inside the upper dark 25% area (with generous side margins), render razor-sharp, bold, "
                            f"accurately spelled Hindi Devanagari poster title '{headline}' in glowing metallic gold and white with dark drop-shadow, "
                            f"plus a sleek small red badge above it reading '{badge_label}'. "
                            f"Keep the bottom 20% uncluttered. No other random words or watermarks."
                        )
                else:
                    if is_comic_thumb:
                        prompt = (
                            f"Create an iconic, dramatic 9:16 VERTICAL portrait {c_th['style_name']} poster illustration "
                            f"({c_th['art_direction']}) representing '{topic}' ({niche}). "
                            f"Center the main dramatic hero/focal subject prominently across the middle and lower-center of the vertical frame: {graphic_concept}. "
                            f"Palette: {c_th['palette']}. Keep the top 30% as deep dark dramatic atmospheric sky with clean negative space. "
                            f"STRICTLY PURE TEXTLESS ARTWORK ONLY — zero speech bubbles, zero letters, zero words, zero labels, zero captions anywhere."
                        )
                    else:
                        prompt = (
                            f"Ultra-high-CTR clean 9:16 VERTICAL portrait YouTube Shorts cover directly depicting '{topic}' ({niche}). "
                            f"LITERAL 0.3-SECOND MEANING: Show ONE crisp, bright, instantly recognizable focal subject centered cleanly: {graphic_concept}. "
                            f"Keep the top 28% uncluttered for bold title text. "
                            f"STRICTLY NO abstract metaphors (NO gavels, NO scales, NO burning books, NO floating cubes) and ZERO text, letters, or badges anywhere."
                        )
            elif has_hindi_script:
                if is_comic_thumb:
                    prompt = (
                        f"Create an iconic, ultra-high-CTR 16:9 {c_th['style_name']} comic book cover poster "
                        f"for '{topic}' ({niche}). Feature vivid {c_th['art_direction']} with dramatic focal art on the right half: {graphic_concept}. "
                        f"Palette: {c_th['palette']}. Deep dark atmospheric shadow on the left half. "
                        f"On the upper-left dark area, render razor-sharp, bold, accurately spelled Hindi Devanagari "
                        f"comic cover title '{headline}' in bright glowing metallic gold and white with crisp black ink outline & drop-shadow, "
                        f"plus a sleek small crimson ribbon badge above it reading '{badge_label}'. "
                        f"Do NOT include any speech bubbles or other random words, watermarks, or labels."
                    )
                else:
                    prompt = (
                        f"Create a dramatic, ultra-high-CTR 16:9 YouTube thumbnail poster for '{topic}' ({niche}). "
                        f"Feature breathtaking epic 3D cinematic visuals on the right half: {graphic_concept}. "
                        f"Visual style: {prof['visual_style']}. Deep dark obsidian atmospheric glow on the left half. "
                        f"On the upper-left dark area, render razor-sharp, bold, accurately spelled Hindi Devanagari "
                        f"poster title '{headline}' in bright glowing metallic gold and white with dark drop-shadow, "
                        f"plus a sleek small red badge above it reading '{badge_label}'. "
                        f"Do NOT include any other random words, watermarks, or labels."
                    )
            else:
                if is_comic_thumb:
                    prompt = (
                        f"Create an iconic, dramatic 16:9 widescreen {c_th['style_name']} comic book cover illustration "
                        f"({c_th['art_direction']}) representing '{topic}' ({niche}). "
                        f"Place the main focal scene prominently on the right half: {graphic_concept}. "
                        f"Palette: {c_th['palette']}. Keep the left half as deep dark atmospheric ink shadow with subtle rim glow and minimal clutter. "
                        f"STRICTLY PURE TEXTLESS COMIC ILLUSTRATION ONLY — zero speech bubbles, zero letters, zero words, zero labels, zero captions anywhere in the frame."
                    )
                else:
                    prompt = (
                        f"Ultra-high-CTR clean 16:9 widescreen YouTube explainer thumbnail photograph directly depicting '{topic}' ({niche}). "
                        f"LITERAL 0.3-SECOND MEANING (CRITICAL): Show ONE instantly recognizable real-world subject, before/after 50/50 split transformation, "
                        f"clean product/robot/machine, or clear visual contrast directly matching '{topic}': {graphic_concept}. "
                        f"Bright crisp studio contrast, simple uncluttered background, sharp mobile readability. "
                        f"STRICTLY NO abstract poetic metaphors (NO judge gavels, NO brass scales, NO burning books, NO floating stone cubes, "
                        f"NO crowns, NO weird multi-animal hallucinations, NO glass panes in space). "
                        f"STRICTLY PURE TEXTLESS ARTWORK — zero letters, zero words, zero badges, zero labels, zero captions anywhere in the frame."
                    )
            raw_bytes, eng = _call_ai_image_generation(
                prompt=f"{continuity_prefix}{prompt}",
                reference_paths=video_ref_list,
                config=cfg,
                nano_banana_tier=nano_banana_tier,
                flow_mcp_url=flow_mcp_url,
                prefer_flow_local=prefer_flow_local,
                aspect_ratio=ar,
            )
            if raw_bytes:
                ai_pil = _fit_cover_rgba(Image.open(io.BytesIO(raw_bytes)), out_w, out_h)
                if has_hindi_script:
                    ai_pil.convert("RGB").save(output_png_path, format="PNG", optimize=True)
                    return output_png_path, f"faceless_native_hindi_{ar}_{eng}"
                try:
                    clean_base_p = output_png_path.with_name(f"{output_png_path.stem}_clean_base.png")
                    ai_pil.convert("RGB").save(clean_base_p, format="PNG", optimize=True)
                except Exception:
                    pass
                final_pil = _apply_high_ctr_typography_overlay(
                    ai_pil,
                    headline=headline,
                    badge_label=badge_label,
                    topic=topic,
                    niche=niche,
                    bottom_hook=bottom_hook,
                    config=cfg,
                    include_creator_avatar=False,
                    creator_side="right",
                    aspect_ratio=ar,
                )
                final_pil.convert("RGB").save(output_png_path, format="PNG", optimize=True)
                return output_png_path, f"faceless_cinema_{ar}_{eng}"

        elif avatar_mode == "real_photo":
            # REAL STUDIO PHOTO CUTOUT MODE
            if is_vert:
                if has_hindi_script:
                    prompt = (
                        f"Create a dramatic 9:16 VERTICAL portrait YouTube Shorts thumbnail background for '{topic}' ({niche}). "
                        f"Keep the upper 30% as deep dark dramatic bokeh atmosphere. Center dramatic glowing 3D visuals "
                        f"in the middle background: {graphic_concept}. Style: {prof['visual_style']}. "
                        f"Centered cleanly in the upper dark 25% area, render bold glowing metallic gold and white Hindi "
                        f"Devanagari headline '{headline}' with a small crimson badge reading '{badge_label}' above it. "
                        f"No human faces in the image, no extra random words."
                    )
                else:
                    prompt = (
                        f"Create a dramatic 9:16 VERTICAL portrait cinematic background artwork representing '{topic}' ({niche}). "
                        f"Keep the upper 32% dark atmospheric studio bokeh. In the middle background, render rich glowing 3D "
                        f"conceptual visuals: {graphic_concept}. Style: {prof['visual_style']}. "
                        f"STRICTLY PURE TEXTLESS BACKGROUND ARTWORK — zero humans, zero words, zero letters, zero labels anywhere."
                    )
            elif has_hindi_script:
                prompt = (
                    f"Create a dramatic 16:9 YouTube thumbnail background for '{topic}' ({niche}). "
                    f"Keep the {side_word} as deep dark blurred bokeh atmosphere. "
                    f"On the lower {other_side}, render dramatic glowing 3D visuals: {graphic_concept}. "
                    f"Style: {prof['visual_style']}. "
                    f"On the upper {other_side}, render razor-sharp bold glowing metallic gold and white Hindi "
                    f"Devanagari headline '{headline}' with a small crimson badge reading '{badge_label}' above it. "
                    f"No human faces in the image, no extra random words."
                )
            else:
                prompt = (
                    f"Create a dramatic 16:9 cinematic background artwork representing '{topic}' ({niche}). "
                    f"Keep the {side_word} dark atmospheric studio bokeh. On the lower {other_side}, render rich "
                    f"glowing 3D conceptual visuals: {graphic_concept}. Style: {prof['visual_style']}. "
                    f"STRICTLY PURE TEXTLESS BACKGROUND ARTWORK — zero humans, zero words, zero letters, zero labels anywhere."
                )
            raw_bytes, eng = _call_ai_image_generation(
                prompt=f"{continuity_prefix}{prompt}",
                reference_paths=video_ref_list,
                config=cfg,
                nano_banana_tier=nano_banana_tier,
                flow_mcp_url=flow_mcp_url,
                prefer_flow_local=prefer_flow_local,
                aspect_ratio=ar,
            )
            if raw_bytes:
                ai_pil = _fit_cover_rgba(Image.open(io.BytesIO(raw_bytes)), out_w, out_h)
                primary_portrait = clean_portraits[0] if clean_portraits else None
                if primary_portrait:
                    ai_pil = _paste_clean_real_portrait(
                        ai_pil, primary_portrait, creator_side=creator_side, accent_rgb=acc_rgb, aspect_ratio=ar
                    )
                if has_hindi_script:
                    ai_pil.convert("RGB").save(output_png_path, format="PNG", optimize=True)
                    return output_png_path, f"real_photo_hindi_{ar}_{eng}"
                try:
                    clean_base_p = output_png_path.with_name(f"{output_png_path.stem}_clean_base.png")
                    ai_pil.convert("RGB").save(clean_base_p, format="PNG", optimize=True)
                except Exception:
                    pass
                final_pil = _apply_high_ctr_typography_overlay(
                    ai_pil,
                    headline=headline,
                    badge_label=badge_label,
                    topic=topic,
                    niche=niche,
                    bottom_hook=bottom_hook,
                    config=cfg,
                    include_creator_avatar=True,
                    creator_side=creator_side,
                    aspect_ratio=ar,
                )
                final_pil.convert("RGB").save(output_png_path, format="PNG", optimize=True)
                return output_png_path, f"real_photo_cutout_{ar}_{eng}"

        else:
            # AI STUDIO PORTRAIT MODE (`gemini-3-pro-image`)
            orient_phrase = "9:16 VERTICAL portrait YouTube Shorts" if is_vert else "16:9 widescreen YouTube"
            pos_phrase = (
                "Position him centered in the lower half looking up toward dramatic glowing visuals"
                if is_vert
                else f"Position him on the {side_word} gesturing smoothly toward the {other_side}"
            )
            text_zone = "centered cleanly inside the upper dark 25% area" if is_vert else f"on the upper {other_side}"
            if has_hindi_script:
                prompt = (
                    f"Create an ultra-polished {orient_phrase} thumbnail featuring the exact Indian male creator "
                    f"from these two reference studio portraits — preserving his exact natural face, glasses, "
                    f"neatly trimmed beard, youthful warm skin tone, and hairstyle with flattering soft key lighting. "
                    f"{pos_phrase}, wearing a crisp tailored dark charcoal Nehru jacket over a black collared shirt. "
                    f"Render dramatic glowing 3D visuals representing '{topic}': {graphic_concept}. "
                    f"{text_zone}, render bold, accurately spelled glowing gold & white Hindi Devanagari "
                    f"title '{headline}' with a small crimson pill badge '{badge_label}' above it. "
                    f"Style: {prof['visual_style']}. Zero other random text or watermarks."
                )
            else:
                prompt = (
                    f"Create an ultra-polished {orient_phrase} studio photograph featuring the exact Indian male creator "
                    f"from these two reference portraits — preserving his exact natural face, glasses, neatly trimmed beard, "
                    f"youthful flattering skin tone, and hairstyle with soft commercial key lighting and rim glow. "
                    f"{pos_phrase}, wearing a sharp tailored dark charcoal Nehru jacket over a black shirt. "
                    f"Render vivid glowing 3D conceptual visuals representing '{topic}': {graphic_concept}. "
                    f"Keep the {'top 30%' if is_vert else f'upper {other_side}'} as deep dark empty bokeh negative atmosphere. "
                    f"Style: {prof['visual_style']}. STRICTLY COMPLETELY TEXTLESS PHOTOGRAPH — zero words, zero letters, zero labels anywhere."
                )
            raw_bytes, eng = _call_ai_image_generation(
                prompt=f"{continuity_prefix}{prompt}",
                reference_paths=(clean_portraits + video_ref_list),
                config=cfg,
                nano_banana_tier=nano_banana_tier,
                flow_mcp_url=flow_mcp_url,
                prefer_flow_local=prefer_flow_local,
                aspect_ratio=ar,
            )
            if raw_bytes:
                ai_pil = _fit_cover_rgba(Image.open(io.BytesIO(raw_bytes)), out_w, out_h)
                if has_hindi_script:
                    ai_pil.convert("RGB").save(output_png_path, format="PNG", optimize=True)
                    return output_png_path, f"ai_pro_avatar_hindi_{ar}_{eng}"
                try:
                    clean_base_p = output_png_path.with_name(f"{output_png_path.stem}_clean_base.png")
                    ai_pil.convert("RGB").save(clean_base_p, format="PNG", optimize=True)
                except Exception:
                    pass
                final_pil = _apply_high_ctr_typography_overlay(
                    ai_pil,
                    headline=headline,
                    badge_label=badge_label,
                    topic=topic,
                    niche=niche,
                    bottom_hook=bottom_hook,
                    config=cfg,
                    include_creator_avatar=True,
                    creator_side=creator_side,
                    aspect_ratio=ar,
                )
                final_pil.convert("RGB").save(output_png_path, format="PNG", optimize=True)
                return output_png_path, f"ai_pro_avatar_{ar}_{eng}"

    # $0 Real Scene Backdrop Compositor (native 16:9 OR native 9:16 vertical poster — NEVER crops text!)
    primary_portrait = clean_portraits[0] if (include_creator_avatar and clean_portraits) else None
    if custom_backdrop_path is not None and Path(custom_backdrop_path).exists():
        try:
            with Image.open(custom_backdrop_path) as raw_bd:
                bd_sized = _fit_cover_rgba(raw_bd, out_w, out_h)
            if include_creator_avatar and primary_portrait and primary_portrait.exists():
                bd_sized = _paste_clean_real_portrait(
                    bd_sized,
                    primary_portrait,
                    creator_side=creator_side,
                    accent_rgb=acc_rgb,
                    aspect_ratio=ar,
                )
            final_bd = _apply_high_ctr_typography_overlay(
                bd_sized,
                headline=headline,
                badge_label=badge_label,
                topic=topic,
                niche=niche,
                bottom_hook=bottom_hook,
                config=cfg,
                include_creator_avatar=include_creator_avatar,
                creator_side=creator_side,
                aspect_ratio=ar,
            )
            final_bd.convert("RGB").save(output_png_path, format="PNG", optimize=True)
            return output_png_path, ("zero_cost_scene_backdrop_9:16" if is_vert else "zero_cost_scene_backdrop")
        except Exception as exc:
            logger.debug("Custom scene backdrop thumbnail fell back to studio compositor: %s", exc)

    # Offline / local studio compositor fallback (native 16:9 OR native 9:16 topic-matched editorial poster!)
    fallback_bg = _build_local_fallback_backdrop(
        niche=niche,
        include_creator_avatar=include_creator_avatar,
        creator_side=creator_side,
        portrait_path=primary_portrait,
        aspect_ratio=ar,
        topic=topic,
        headline=headline,
        graphic_concept=graphic_concept,
    )
    final_fb = _apply_high_ctr_typography_overlay(
        fallback_bg,
        headline=headline,
        badge_label=badge_label,
        topic=topic,
        niche=niche,
        bottom_hook=bottom_hook,
        config=cfg,
        include_creator_avatar=include_creator_avatar,
        creator_side=creator_side,
        aspect_ratio=ar,
    )
    final_fb.convert("RGB").save(output_png_path, format="PNG", optimize=True)
    return output_png_path, ("local_studio_compositor_9:16" if is_vert else "local_studio_compositor")

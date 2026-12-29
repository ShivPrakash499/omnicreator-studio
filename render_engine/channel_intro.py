"""
OMNI STUDIO — Brand-Synced Vertex AI Channel Theme Intro Generator (`render_engine/channel_intro.py`)
=====================================================================================================
Generates a broadcast-grade, reusable 3.0-second 1920x1080 channel theme intro bumper for EVERY channel,
**100% visually synchronized with each channel's actual Profile Pic & YouTube Banner** under
`storage/channel_branding/<brand_folder>/`:

1. **Vertex AI Veo 3.1 Image-to-Video (`veo-3.1-generate-001`):** Animates directly FROM each channel's
   real `banner_2560x1440.png` so the channel's exact banner artwork comes alive in cinematic 3D motion
   (glowing neural pathways flowing on The Core Arc; golden waves gliding across glass pillars on MacroCurve;
   rainbow prism beams pulsing on VectorLab 3D; amber shipping arcs tracing the 3D relief world map on
   Meridian Brief; flickering brass temple diyas & Himalayan sunrise rays alive on DharmaGatha!).
2. **Real Channel Profile Pic Emblem Lockup:** Smoothly springs & locks each channel's authentic circular
   `profile_pic.png` emblem (with subtle luminous brand rim glow) directly above the crisp metallic channel
   title, glowing accent rule, and clean `•` tagline!
3. **Reference-Matched Vertex AI Lyria-002 Musical Brand Sting + Drum-Beat Logo Reveal & Exit (`v4_drum_ident`):**
   Matches each channel's exact YouTube reference soundtrack via Vertex AI `lyria-002` (beat-aligned to Beat 1),
   paired with clean studio drum-beat pickup & lock-in hits when the channel logo appears (`0.125s -> 0.500s`) and
   a tight rhythmic drum button hit when the logo exits (`2.375s -> 2.500s`) — ZERO harsh whoosh noise!
"""

from __future__ import annotations

import base64
import io
import logging
import math
import subprocess
import time
import wave
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import imageio_ffmpeg
import numpy as np
import requests
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.genai import types as genai_types
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from backend.config import (
    VEO_STRICT_NEGATIVE_PROMPT,
    VERTEX_LYRIA_MODEL,
    VERTEX_VEO_MODEL,
    OmniStudioConfig,
    get_genai_client,
    get_vertex_adc_credentials,
    sanitize_slug,
)

logger = logging.getLogger("omni_studio.channel_intro")

INTRO_CACHE_VERSION = "v6_welcome_flash"
_REPO_ROOT = Path(__file__).resolve().parent.parent


def _resolve_branding_assets(branding_dir_candidates: List[str]) -> Tuple[Optional[Path], Optional[Path]]:
    """Finds `(profile_pic_path, banner_path)` under `storage/channel_branding/<folder>/`."""
    roots = [Path("storage") / "channel_branding", _REPO_ROOT / "storage" / "channel_branding"]
    for root in roots:
        if not root.exists():
            continue
        for cand in branding_dir_candidates:
            d = root / cand
            if d.exists():
                pf = d / "profile_pic.png"
                bn = d / "banner_2560x1440.png"
                return (pf if pf.exists() else None, bn if bn.exists() else None)
    return None, None


def resolve_channel_intro_theme(channel_title: str, niche: str = "") -> Dict[str, object]:
    """Maps a channel into its brand-synced Profile Pic, Banner I2V motion, and reference-matched Lyria score."""
    title_l = (channel_title or "").lower()
    blob = f"{title_l} {(niche or '').lower()}"
    # Match explicit channel brands FIRST so niche words (e.g. 'Global Systems' containing 'stem') never misroute!
    is_corearc = any(k in title_l for k in ("corearc", "core arc")) or (
        not any(k in title_l for k in ("macrocurve", "trading titans", "vectorlab", "vector lab", "meridian", "dharmagatha", "dharma"))
        and any(k in blob for k in ("system design", "coding", "software", "bytebytego", "fireship", "ai mechanics", "ai & future tech"))
    )
    is_macro = any(k in title_l for k in ("macrocurve", "macro curve", "trading titans")) or (
        not any(k in title_l for k in ("corearc", "core arc", "vectorlab", "vector lab", "meridian", "dharmagatha", "dharma"))
        and any(k in blob for k in ("finance", "wealth", "invest", "macro", "tax", "stock"))
    )
    is_meridian = any(k in title_l for k in ("meridian", "brief")) or (
        not any(k in title_l for k in ("corearc", "core arc", "macrocurve", "vectorlab", "vector lab", "dharmagatha", "dharma"))
        and any(k in blob for k in ("geopolitic", "business case", "wendover", "polymatter", "supply chain", "global systems"))
    )
    is_vectorlab = any(k in title_l for k in ("vectorlab", "vector lab", "topperslab", "topperlab")) or (
        not any(k in title_l for k in ("corearc", "core arc", "macrocurve", "meridian", "dharmagatha", "dharma"))
        and any(k in blob for k in ("physics", "engineering", "science", "3blue1brown"))
    )
    is_dharma = any(k in title_l for k in ("dharmagatha", "dharma")) or any(
        k in blob for k in ("mytholog", "devotional", "religious", "mahabharat", "ramayan", "krishna", "shiva", "hanuman")
    )
    if is_corearc:
        return {
            "theme_key": "corearc_tech",
            "display_name": (channel_title or "THE CORE ARC").strip().upper()[:28],
            "tagline": "AI  •  TECH  •  HOW IT WORKS",
            "branding_dirs": ["studio_core_arc", "UCatnQJXRLzEub2ee_WeJuHw", "ucatnqjxrlzeub2ee_wejuhw"],
            "bg_top": (6, 13, 24),
            "bg_bot": (10, 22, 38),
            "accent": (56, 219, 248),     # Cyan-Teal matching profile pic arcs
            "secondary": (16, 185, 129),  # Emerald matching neural core
            "highlight": (186, 250, 232), # Luminous Ice-Mint
            "audio_style": "tech_chime",
            "veo_i2v_prompt": (
                "Smooth cinematic forward push-in animating this exact dark obsidian cyan-and-emerald crystal network banner. "
                "Luminous cyan and emerald light pulses flow gracefully along the glass pathways toward the glowing central "
                "crystal core, subtle shimmering data sparks drifting with refined studio depth-of-field parallax, "
                "preserving the exact dark obsidian slate color palette and geometric symmetry. "
                "STRICTLY ZERO text, ZERO letters, ZERO numbers, ZERO watermarks."
            ),
            "lyria_prompt": (
                "High-energy 120 BPM stomp-and-clap rhythmic commercial intro sting in E minor, punchy deep stomping kick drum, "
                "crisp acoustic snare, layered syncopated handclaps, sparkling tambourine accents, gritty groovy electric bass riff "
                "and confident upbeat modern swagger, studio mastered, strictly instrumental, no vocals"
            ),
        }
    if is_macro:
        return {
            "theme_key": "macrocurve_finance",
            "display_name": (channel_title or "MACROCURVE FINANCE").strip().upper()[:28],
            "tagline": "WEALTH  •  ECONOMICS  •  VISUALIZED",
            "branding_dirs": ["studio_trading_titans", "UCScMS_zhwD_MHYvmxJRcFMg", "ucscms_zhwd_mhyvmxjrcfmg"],
            "bg_top": (7, 17, 22),
            "bg_bot": (12, 28, 34),
            "accent": (212, 175, 106),    # Brushed Gold matching profile crest & banner
            "secondary": (16, 145, 108),  # Deep Emerald matching crest arc
            "highlight": (254, 240, 175), # Champagne Gold
            "audio_style": "finance_chord",
            "veo_i2v_prompt": (
                "Smooth luxury cinematic dolly glide animating this exact dark-slate, brushed-gold, and translucent glass pillar banner. "
                "The shimmering multi-strand golden light ribbons glide fluidly from left to right across the vertical glass and gold columns "
                "as warm golden light sparkles travel along the curves, subtle specular light sheen moving across brushed metal edges, "
                "preserving the exact midnight-slate and brushed-gold atmosphere. "
                "STRICTLY ZERO text, ZERO numbers, ZERO letters, ZERO watermarks."
            ),
            "lyria_prompt": (
                "Urgent, authoritative corporate financial news broadcast intro theme at 128 BPM in D minor, "
                "driving four-on-the-floor electronic pulse, crisp claps, rapid sixteenth-note arpeggiated tech lead synths, "
                "pulsing analog bassline and sharp dramatic orchestral-synth brass hits, high-end broadcast polish, strictly instrumental, no vocals"
            ),
        }
    if is_vectorlab:
        return {
            "theme_key": "vectorlab_science",
            "display_name": (channel_title or "VECTORLAB 3D").strip().upper()[:28],
            "tagline": "PHYSICS  •  ENGINEERING  •  HOW IT WORKS",
            "branding_dirs": ["ucuyzy1ooxmzidjrp8cgumrw", "UCuYzy1OoXmzIdjRP8cgUmRw"],
            "bg_top": (7, 12, 26),
            "bg_bot": (14, 22, 46),
            "accent": (56, 189, 248),     # Optical Cyan matching crystal torus & prism
            "secondary": (245, 198, 92),  # Brushed Gold matching torus & ring
            "highlight": (224, 242, 254), # Prism White-Cyan
            "audio_style": "science_sparkle",
            "veo_i2v_prompt": (
                "Smooth cinematic push-in animating this exact crystal glass prism and glowing cyan, gold, and violet orbital rings banner. "
                "The pure white light beam pulses brilliantly into the crystal prism, refracting luminous rainbow light rays across the right side "
                "while the glowing cyan, gold, and violet wave filaments shimmer and rotate gracefully in dark studio space, "
                "preserving the exact deep navy glass-prism visual identity. "
                "STRICTLY ZERO text, ZERO equations, ZERO numbers, ZERO letters, ZERO watermarks."
            ),
            "lyria_prompt": (
                "Quirky, playful, slick instrumental theme at 116 BPM in C major, bright sparkling glockenspiel and celesta ostinato, "
                "clean syncopated funk rhythm guitar chops, bouncy walking electric bassline, crisp hand claps, finger snaps, "
                "tight acoustic drums and clever lighthearted string accents, studio mastered, strictly instrumental, no vocals"
            ),
        }
    if is_meridian:
        return {
            "theme_key": "meridian_geo",
            "display_name": (channel_title or "MERIDIAN BRIEF").strip().upper()[:28],
            "tagline": "GEOPOLITICS  •  GLOBAL SYSTEMS  •  BRIEFINGS",
            "branding_dirs": ["UCnayJjtG-gXpnFKbXw7N03w", "ucnayjjtg-gxpnfkbxw7n03w"],
            "bg_top": (10, 14, 22),
            "bg_bot": (18, 24, 36),
            "accent": (218, 178, 102),    # Antique Brushed Gold matching armillary compass logo
            "secondary": (245, 142, 48),  # Glowing Amber matching shipping lines on banner
            "highlight": (254, 243, 199), # Warm Editorial Gold-White
            "audio_style": "geo_pulse",
            "veo_i2v_prompt": (
                "Smooth cinematic overhead orbital glide animating this exact dark matte-obsidian 3D relief world map banner. "
                "The glowing amber maritime shipping routes pulse and race dynamically across the dark Atlantic between the Americas, "
                "Europe, and Africa while tiny crimson port lights softly glint across sculpted topographic coastlines, "
                "preserving the exact dark obsidian and glowing amber cartographic atmosphere. "
                "STRICTLY ZERO text, ZERO country names, ZERO letters, ZERO numbers, ZERO watermarks."
            ),
            "lyria_prompt": (
                "Epic cinematic dark hybrid orchestral trailer intro in D minor at 68 BPM, thunderous deep sub-bass boom impacts, "
                "massive low brass horn swells, sleek dark analog synth pulse, rising atmospheric tension and polished theatrical "
                "documentary trailer sound design, studio mastered, strictly instrumental, no vocals"
            ),
        }
    if is_dharma:
        return {
            "theme_key": "dharmagatha_mythic",
            "display_name": (channel_title or "DHARMAGATHA").strip().upper()[:28],
            "tagline": "TIMELESS EPICS  •  SANATAN DHARMA",
            "branding_dirs": ["ucsgixfnl4oza_2lwlan9fzw", "UCSgIxfNl4oZa_2lwLAN9FZw"],
            "bg_top": (32, 10, 10),
            "bg_bot": (58, 22, 14),
            "accent": (245, 168, 38),     # Temple Antique Gold matching blazing Om Chakra
            "secondary": (239, 68, 44),   # Sacred Crimson-Flame
            "highlight": (254, 240, 162), # Radiant Golden Flame
            "audio_style": "mythic_bell",
            "veo_i2v_prompt": (
                "Majestic smooth slow cinematic push-in animating this exact carved stone Himalayan temple terrace at sunrise banner. "
                "Warm golden morning sunbeams shimmer down across the snow-capped Himalayan peaks and sacred river valley while the "
                "brass tiered temple oil lamps flicker warmly in the foreground with gentle golden incense smoke and glowing sparks rising, "
                "preserving the exact majestic carved-stone temple and golden sunrise color palette. "
                "STRICTLY ZERO text, ZERO Devanagari letters, ZERO words, ZERO watermarks."
            ),
            "lyria_prompt": (
                "Intense epic Indian cinematic war-drum action percussion intro at 122 BPM in D minor, thunderous tribal dhol and taiko "
                "battle drums, punchy deep sub-bass kicks, crisp wooden rim clicks, resonant metallic battle accents and dramatic "
                "haunting high overtone flute tension, studio mastered, strictly instrumental, no vocals"
            ),
        }
    clean_nm = (channel_title or "OMNI CREATOR").strip().upper()[:28]
    return {
        "theme_key": "modern_studio",
        "display_name": clean_nm,
        "tagline": "VISUAL EXPLAINERS  •  DEEP DIVES",
        "branding_dirs": [],
        "bg_top": (9, 15, 28),
        "bg_bot": (17, 27, 46),
        "accent": (56, 189, 248),
        "secondary": (245, 158, 11),
        "highlight": (255, 255, 255),
        "audio_style": "tech_chime",
        "veo_i2v_prompt": (
            "Sleek dark sapphire 3D motion background with glowing cyan and warm gold light waves gliding smoothly into center, "
            "subtle bokeh sparks, refined broadcast cinema depth. STRICTLY ZERO text, ZERO letters, ZERO watermarks."
        ),
        "lyria_prompt": (
            "Energetic modern broadcast intro sting at 118 BPM, crisp drums, handclaps, warm bass and bright uplifting chord bloom, "
            "studio mastered, strictly instrumental, no vocals"
        ),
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


def _ease_out_back(x: float) -> float:
    k = max(0.0, min(1.0, float(x)))
    c1 = 1.45
    c3 = c1 + 1.0
    return 1.0 + c3 * ((k - 1.0) ** 3) + c1 * ((k - 1.0) ** 2)


def _ease_in_out_cubic(x: float) -> float:
    k = max(0.0, min(1.0, float(x)))
    return 4 * k * k * k if k < 0.5 else 1 - ((-2 * k + 2) ** 3) / 2


def _fft_bandpass(x: np.ndarray, sr: int, f_lo: float, f_hi: float) -> np.ndarray:
    """Zero-phase silky FFT band-pass filter with smooth cosine roll-off (zero metallic ringing)."""
    n = len(x)
    if n < 8:
        return x.copy()
    freqs = np.fft.rfftfreq(n, d=1.0 / float(sr))
    spec = np.fft.rfft(x)
    mask = np.ones_like(freqs, dtype=np.float64)
    if f_lo > 0.0:
        w_lo = max(40.0, f_lo * 0.35)
        p_lo = np.clip((freqs - (f_lo - w_lo)) / max(1.0, 2.0 * w_lo), 0.0, 1.0)
        mask *= 0.5 - 0.5 * np.cos(np.pi * p_lo)
    if f_hi > 0.0:
        w_hi = max(120.0, f_hi * 0.28)
        p_hi = np.clip(((f_hi + w_hi) - freqs) / max(1.0, 2.0 * w_hi), 0.0, 1.0)
        mask *= 0.5 - 0.5 * np.cos(np.pi * p_hi)
    return np.fft.irfft(spec * mask, n=n)


def _place_hit(buf: np.ndarray, sr: int, t0: float, clip: np.ndarray, gain: float = 1.0) -> None:
    i0 = int(round(t0 * sr))
    if i0 >= len(buf) or i0 + len(clip) <= 0:
        return
    src_start = max(0, -i0)
    dst_start = max(0, i0)
    count = min(len(clip) - src_start, len(buf) - dst_start)
    if count > 0:
        buf[dst_start : dst_start + count] += gain * clip[src_start : src_start + count]


def _synth_studio_kick(sr: int, *, f_start: float = 152.0, f_end: float = 48.0, decay: float = 0.14, click_amt: float = 0.28) -> np.ndarray:
    """Punchy acoustic/studio stomp-kick drum with warm sub-body & natural beater click."""
    dur = max(0.28, decay * 3.4)
    n = int(round(dur * sr))
    t = np.arange(n, dtype=np.float64) / float(sr)
    f_inst = f_end + (f_start - f_end) * np.exp(-t / 0.024)
    ph = 2.0 * np.pi * np.cumsum(f_inst) / float(sr)
    env = (1.0 - np.exp(-t / 0.0022)) * np.exp(-t / decay)
    body = np.sin(ph) + 0.20 * np.sin(2.0 * ph) * np.exp(-t / 0.045)
    # Warm woody beater attack (audible punch on laptop & phone speakers too!)
    beater = click_amt * np.sin(2.0 * np.pi * 1150.0 * t) * np.exp(-t / 0.0038)
    rng = np.random.default_rng(701)
    thump_n = _fft_bandpass(rng.normal(0.0, 1.0, n), sr, 350.0, 2200.0)
    thump_n /= max(1e-6, float(np.max(np.abs(thump_n))))
    sig = body * env + beater + (click_amt * 0.55) * thump_n * np.exp(-t / 0.0055)
    return np.tanh(sig * 1.35) / math.tanh(1.35)


def _synth_studio_tom(sr: int, *, f_start: float = 190.0, f_end: float = 112.0, decay: float = 0.16) -> np.ndarray:
    """Resonant studio rack/floor tom or dhol drum strike."""
    n = int(round(max(0.32, decay * 3.5) * sr))
    t = np.arange(n, dtype=np.float64) / float(sr)
    f_inst = f_end + (f_start - f_end) * np.exp(-t / 0.032)
    ph = 2.0 * np.pi * np.cumsum(f_inst) / float(sr)
    env = (1.0 - np.exp(-t / 0.0025)) * np.exp(-t / decay)
    tone = np.sin(ph) + 0.24 * np.sin(1.59 * ph) * np.exp(-t / 0.06) + 0.12 * np.sin(2.14 * ph) * np.exp(-t / 0.035)
    stick = 0.22 * np.sin(2.0 * np.pi * 1420.0 * t) * np.exp(-t / 0.003)
    sig = tone * env + stick
    return np.tanh(sig * 1.2) / math.tanh(1.2)


def _synth_studio_clap_snare(sr: int, *, seed: int = 808, snare_body: float = 0.42, tail_decay: float = 0.062) -> np.ndarray:
    """Natural layered human handclap + tight acoustic snare crack (silky mid-band, zero harsh white hiss)."""
    n = int(round(0.28 * sr))
    t = np.arange(n, dtype=np.float64) / float(sr)
    rng = np.random.default_rng(seed)
    raw = rng.normal(0.0, 1.0, n)
    clap_band = _fft_bandpass(raw, sr, 880.0, 3550.0)
    clap_band /= max(1e-6, float(np.std(clap_band)))

    # 4 natural micro-staggered handclap layers + crisp tail
    env = np.zeros(n, dtype=np.float64)
    for d_ms, w, tau in [(0.0, 0.72, 0.008), (8.5, 0.85, 0.009), (16.5, 0.95, 0.011), (24.0, 0.88, tail_decay)]:
        dt = np.maximum(0.0, t - d_ms / 1000.0)
        act = (t >= d_ms / 1000.0).astype(np.float64)
        env += act * w * (1.0 - np.exp(-dt / 0.0012)) * np.exp(-dt / tau)
    clap = 0.52 * clap_band * env

    # Tight acoustic snare drum shell body (gives realistic punch!)
    f_sn = 165.0 + 55.0 * np.exp(-t / 0.014)
    ph_sn = 2.0 * np.pi * np.cumsum(f_sn) / float(sr)
    body = snare_body * np.sin(ph_sn) * (1.0 - np.exp(-t / 0.0018)) * np.exp(-t / 0.048)

    sig = clap + body
    pk = float(np.max(np.abs(sig)))
    if pk > 1e-6:
        sig /= pk
    return np.tanh(sig * 1.15) / math.tanh(1.15)


def _synth_rim_click(sr: int, *, f_main: float = 840.0, decay: float = 0.016) -> np.ndarray:
    """Crisp woody drumstick rim-tap / finger-snap pickup cue."""
    n = int(round(0.09 * sr))
    t = np.arange(n, dtype=np.float64) / float(sr)
    env = (1.0 - np.exp(-t / 0.0008)) * np.exp(-t / decay)
    wood = (
        0.68 * np.sin(2.0 * np.pi * f_main * t)
        + 0.42 * np.sin(2.0 * np.pi * (f_main * 1.98) * t) * np.exp(-t / 0.008)
        + 0.20 * np.sin(2.0 * np.pi * (f_main * 3.12) * t) * np.exp(-t / 0.004)
    )
    sig = wood * env
    pk = float(np.max(np.abs(sig)))
    return sig / pk if pk > 1e-6 else sig


def _synth_musical_chime(sr: int, freqs: List[float], *, decay: float = 0.42, stagger: float = 0.022) -> np.ndarray:
    """Warm, glassy musical chord accent tuned to the channel's exact key."""
    n = int(round((decay * 3.4 + stagger * len(freqs)) * sr))
    t = np.arange(n, dtype=np.float64) / float(sr)
    out = np.zeros(n, dtype=np.float64)
    for idx, f in enumerate(freqs):
        t0 = idx * stagger
        dt = np.maximum(0.0, t - t0)
        act = (t >= t0).astype(np.float64)
        env = (1.0 - np.exp(-dt / 0.006)) * np.exp(-dt / decay)
        tone = np.sin(2.0 * np.pi * f * dt) + 0.18 * np.sin(4.0 * np.pi * f * dt) * np.exp(-dt / 0.14)
        out += act * env * tone / max(1.0, math.sqrt(len(freqs)))
    pk = float(np.max(np.abs(out)))
    return out / pk if pk > 1e-6 else out


def _build_drum_logo_ident_cues(n_samples: int, sr: int, duration_sec: float, audio_style: str) -> np.ndarray:
    """
    Replaces noisy whooshes with crisp, studio-grade, genre-matched **drum-beat & musical logo reveal/exit cues**:
      - Logo Appears (`0.125s -> 0.500s`): rhythmic drum pickup locking sharply onto Beat 1 (`0.500s`) right as the
        profile pic emblem snaps into full focus!
      - Logo Disappears (`~duration_sec - 0.605s -> duration_sec - 0.48s`): crisp rhythmic exit pickup + final drum
        button hit right as the logo contracts & clears cleanly into Scene 2!
    """
    cues = np.zeros(n_samples, dtype=np.float64)
    t_exit_btn = max(1.6, float(duration_sec) - 0.48)
    t_exit_pre = t_exit_btn - 0.125

    if audio_style == "tech_chime":
        # THE CORE ARC: 120 BPM E-minor stomp-and-clap rhythmic logo reveal & button exit!
        rim = _synth_rim_click(sr, f_main=860.0, decay=0.015)
        kick_soft = _synth_studio_kick(sr, f_start=136.0, f_end=50.0, decay=0.11, click_amt=0.22)
        kick_big = _synth_studio_kick(sr, f_start=158.0, f_end=46.0, decay=0.16, click_amt=0.34)
        tom_lo = _synth_studio_tom(sr, f_start=146.0, f_end=88.0, decay=0.15)
        clap_in = _synth_studio_clap_snare(sr, seed=101, snare_body=0.45, tail_decay=0.068)
        clap_pre = _synth_studio_clap_snare(sr, seed=202, snare_body=0.32, tail_decay=0.036)
        clap_out = _synth_studio_clap_snare(sr, seed=303, snare_body=0.48, tail_decay=0.072)
        chime_in = _synth_musical_chime(sr, [329.63, 493.88, 659.25], decay=0.46, stagger=0.018)  # E4-B4-E5
        chime_out = _synth_musical_chime(sr, [493.88, 329.63], decay=0.34, stagger=0.015)         # B4->E4 resolve

        # Logo Appears (120 BPM pickup -> Beat 1 lock-in at 0.500s!)
        _place_hit(cues, sr, 0.125, rim, gain=0.24)         # "tik"
        _place_hit(cues, sr, 0.250, kick_soft, gain=0.38)   # "du-" (logo starts popping in!)
        _place_hit(cues, sr, 0.375, clap_pre, gain=0.26)    # "-ka"
        _place_hit(cues, sr, 0.500, kick_big, gain=0.56)    # "BOOM" (Beat 1: Profile Pic LOCK!)
        _place_hit(cues, sr, 0.500, clap_in, gain=0.44)     # "+CLAP!"
        _place_hit(cues, sr, 0.502, chime_in, gain=0.12)    # Subtle glassy E-minor sheen

        # Logo Disappears (tight rhythmic button at 2.375s -> 2.500s!)
        _place_hit(cues, sr, t_exit_pre, clap_pre, gain=0.30)       # "da-" (logo starts exit)
        _place_hit(cues, sr, t_exit_pre + 0.062, tom_lo, gain=0.26) # "-dum"
        _place_hit(cues, sr, t_exit_btn, kick_big, gain=0.52)       # "BOOM" (clean exit button!)
        _place_hit(cues, sr, t_exit_btn, clap_out, gain=0.40)       # "+CLAP!"
        _place_hit(cues, sr, t_exit_btn, chime_out, gain=0.10)      # Warm E4 closing resolve

    elif audio_style == "finance_chord":
        # MACROCURVE FINANCE: 128 BPM D-minor broadcast news double-timpani/kick pickup & authoritative close!
        kick = _synth_studio_kick(sr, f_start=148.0, f_end=48.0, decay=0.15, click_amt=0.30)
        timp = _synth_studio_tom(sr, f_start=122.0, f_end=73.42, decay=0.22)  # D2 broadcast timpani
        snap = _synth_studio_clap_snare(sr, seed=401, snare_body=0.36, tail_decay=0.05)
        bell_in = _synth_musical_chime(sr, [293.66, 440.00, 587.33], decay=0.48, stagger=0.02)   # D4-A4-D5
        bell_out = _synth_musical_chime(sr, [440.00, 293.66], decay=0.36, stagger=0.02)

        _place_hit(cues, sr, 0.156, timp, gain=0.32)
        _place_hit(cues, sr, 0.312, timp, gain=0.40)
        _place_hit(cues, sr, 0.468, kick, gain=0.54)
        _place_hit(cues, sr, 0.468, snap, gain=0.36)
        _place_hit(cues, sr, 0.470, bell_in, gain=0.15)

        _place_hit(cues, sr, t_exit_pre, snap, gain=0.30)
        _place_hit(cues, sr, t_exit_btn, kick, gain=0.48)
        _place_hit(cues, sr, t_exit_btn, timp, gain=0.38)
        _place_hit(cues, sr, t_exit_btn, bell_out, gain=0.13)

    elif audio_style == "science_sparkle":
        # VECTORLAB 3D: 116 BPM C-major playful rim/snap pickup + bright glockenspiel reveal & snap close!
        snap = _synth_rim_click(sr, f_main=1180.0, decay=0.014)
        wood = _synth_rim_click(sr, f_main=760.0, decay=0.018)
        kick = _synth_studio_kick(sr, f_start=142.0, f_end=54.0, decay=0.12, click_amt=0.26)
        clap = _synth_studio_clap_snare(sr, seed=501, snare_body=0.28, tail_decay=0.048)
        glock_in = _synth_musical_chime(sr, [523.25, 659.25, 783.99, 1046.5], decay=0.38, stagger=0.032)  # C5-E5-G5-C6
        glock_out = _synth_musical_chime(sr, [783.99, 523.25], decay=0.32, stagger=0.04)

        _place_hit(cues, sr, 0.130, wood, gain=0.26)
        _place_hit(cues, sr, 0.258, snap, gain=0.32)
        _place_hit(cues, sr, 0.388, kick, gain=0.34)
        _place_hit(cues, sr, 0.517, kick, gain=0.48)
        _place_hit(cues, sr, 0.517, clap, gain=0.36)
        _place_hit(cues, sr, 0.455, glock_in, gain=0.18)

        _place_hit(cues, sr, t_exit_pre, glock_out, gain=0.17)
        _place_hit(cues, sr, t_exit_btn, kick, gain=0.42)
        _place_hit(cues, sr, t_exit_btn, snap, gain=0.38)

    elif audio_style == "geo_pulse":
        # MERIDIAN BRIEF: Deep orchestral taiko/timpani double-thud reveal & resonant low-drum close!
        taiko_pre = _synth_studio_tom(sr, f_start=118.0, f_end=66.0, decay=0.22)
        taiko_big = _synth_studio_kick(sr, f_start=132.0, f_end=40.0, decay=0.28, click_amt=0.24)
        rim_orch = _synth_rim_click(sr, f_main=640.0, decay=0.022)
        chord_in = _synth_musical_chime(sr, [146.83, 220.00, 293.66], decay=0.65, stagger=0.012)  # D3-A3-D4

        _place_hit(cues, sr, 0.180, taiko_pre, gain=0.36)
        _place_hit(cues, sr, 0.340, taiko_pre, gain=0.44)
        _place_hit(cues, sr, 0.500, taiko_big, gain=0.62)
        _place_hit(cues, sr, 0.500, rim_orch, gain=0.22)
        _place_hit(cues, sr, 0.505, chord_in, gain=0.14)

        _place_hit(cues, sr, t_exit_pre, taiko_pre, gain=0.34)
        _place_hit(cues, sr, t_exit_btn, taiko_big, gain=0.56)

    else:
        # DHARMAGATHA: Crisp Indian dhol triplet pickup + resonant dhol downbeat & pure temple bell shimmer!
        dhol_hi = _synth_studio_tom(sr, f_start=235.0, f_end=150.0, decay=0.12)
        dhol_lo = _synth_studio_kick(sr, f_start=146.0, f_end=55.0, decay=0.22, click_amt=0.30)
        stick = _synth_rim_click(sr, f_main=980.0, decay=0.015)
        bell = _synth_musical_chime(sr, [587.33, 880.00, 1174.66], decay=0.68, stagger=0.008)  # Pure temple bell D5-A5-D6

        _place_hit(cues, sr, 0.140, dhol_hi, gain=0.32)
        _place_hit(cues, sr, 0.260, dhol_hi, gain=0.38)
        _place_hit(cues, sr, 0.380, stick, gain=0.28)
        _place_hit(cues, sr, 0.500, dhol_lo, gain=0.58)
        _place_hit(cues, sr, 0.500, dhol_hi, gain=0.36)
        _place_hit(cues, sr, 0.502, bell, gain=0.16)

        _place_hit(cues, sr, t_exit_pre, dhol_hi, gain=0.38)
        _place_hit(cues, sr, t_exit_btn, dhol_lo, gain=0.54)
        _place_hit(cues, sr, t_exit_btn, stick, gain=0.30)

    return cues


def _find_best_beat_offset_sec(wav_path: Path, need_sec: float = 2.40) -> float:
    """Finds the crispest rhythmic downbeat onset in a 30s Lyria WAV so the music groove lands right on Beat 1."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate() or 24000
            ch = wf.getnchannels() or 1
            raw = wf.readframes(wf.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
        if ch > 1:
            arr = arr.reshape(-1, ch).mean(axis=1)
        hop = max(1, int(0.010 * sr))  # 10ms energy frames
        n_frames = len(arr) // hop
        if n_frames < 300:
            return 0.50
        rms = np.sqrt(np.mean(arr[: n_frames * hop].reshape(n_frames, hop) ** 2, axis=1))
        # Onset flux: positive jump in energy over prior 30ms
        flux = np.maximum(0.0, rms[3:] - np.maximum(rms[:-3], rms[1:-2]))
        lo_f = int(1.8 / 0.010)
        hi_f = min(len(flux) - 1, int(max(3.0, (len(arr) / float(sr)) - need_sec - 1.5) / 0.010))
        if hi_f <= lo_f:
            return 0.50
        # Prefer strong upbeat phrases (high average RMS in the following 2.0s window) with a crisp transient onset
        best_idx = lo_f
        best_score = -1.0
        win = int(2.0 / 0.010)
        for idx in range(lo_f, hi_f, 2):
            if flux[idx] < 0.02:
                continue
            seg_rms = float(np.mean(rms[idx : min(len(rms), idx + win)]))
            score = float(flux[idx]) * (0.45 + 1.8 * seg_rms)
            if score > best_score:
                best_score = score
                best_idx = idx
        return max(0.0, (best_idx + 3) * 0.010 - 0.008)
    except Exception:
        return 0.50


def _generate_vertex_lyria_sting(
    lyria_prompt: str,
    raw_wav_out: Path,
    *,
    duration_sec: float = 3.0,
    master_cache_path: Optional[Path] = None,
) -> Optional[Path]:
    """Calls Vertex AI `lyria-002` (or reuses cached 30s master WAV) and slices cleanly on a strong downbeat."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    tmp_full = master_cache_path if master_cache_path is not None else raw_wav_out.with_suffix(".lyria_full.wav")
    have_master = tmp_full.exists() and tmp_full.stat().st_size > 120000

    if not have_master:
        v_creds, v_proj = get_vertex_adc_credentials()
        if v_creds is None or not v_proj:
            return None
        try:
            v_creds.refresh(GoogleAuthRequest())
            url = (
                f"https://us-central1-aiplatform.googleapis.com/v1/projects/{v_proj}"
                f"/locations/us-central1/publishers/google/models/{VERTEX_LYRIA_MODEL}:predict"
            )
            negative_music = (
                "vocals, singing, lyrics, spoken voice, speech, humming, harsh distortion, "
                "dissonant noise, harsh buzzer, discordant static"
            )
            resp = requests.post(
                url,
                json={
                    "instances": [{"prompt": lyria_prompt, "negative_prompt": negative_music}],
                    "parameters": {"sample_count": 1},
                },
                headers={
                    "Authorization": f"Bearer {v_creds.token}",
                    "Content-Type": "application/json",
                },
                timeout=90,
            )
            if resp.status_code != 200:
                logger.warning("Vertex Lyria-002 intro sting HTTP %d: %s", resp.status_code, resp.text[:220])
                return None
            preds = (resp.json() or {}).get("predictions") or []
            if not preds:
                return None
            b64_audio = preds[0].get("bytesBase64Encoded") or preds[0].get("audioContent") or ""
            if not b64_audio:
                return None
            tmp_full.parent.mkdir(parents=True, exist_ok=True)
            tmp_full.write_bytes(base64.b64decode(b64_audio))
            have_master = True
        except Exception as exc:
            logger.warning("Vertex AI Lyria-002 intro sting failed: %s", exc)
            return None

    if not have_master:
        return None
    try:
        # Convert master to 24kHz mono first to inspect crispest downbeat onset accurately
        mono_tmp = raw_wav_out.with_suffix(".lyria_mono24k.wav")
        raw_wav_out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                ffmpeg_exe, "-y",
                "-i", str(tmp_full),
                "-af", "highpass=f=38,lowpass=f=11500",
                "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                str(mono_tmp),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        beat_start = _find_best_beat_offset_sec(mono_tmp, need_sec=max(1.8, duration_sec - 0.45))
        subprocess.run(
            [
                ffmpeg_exe, "-y",
                "-ss", f"{beat_start:.4f}",
                "-i", str(mono_tmp),
                "-t", f"{duration_sec:.3f}",
                "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
                str(raw_wav_out),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        mono_tmp.unlink(missing_ok=True)
        if master_cache_path is None:
            tmp_full.unlink(missing_ok=True)
        if raw_wav_out.exists() and raw_wav_out.stat().st_size > 8000:
            return raw_wav_out
    except Exception as exc:
        logger.warning("Vertex AI Lyria-002 beat slice failed: %s", exc)
    return None


def _synthesize_intro_sting_wav(
    wav_path: Path,
    duration_sec: float,
    audio_style: str,
    *,
    lyria_prompt: str = "",
    use_vertex_lyria: bool = True,
    lyria_master_cache: Optional[Path] = None,
    include_drum_cues: bool = False,
) -> Tuple[Path, str]:
    """
    Broadcast-grade 4.0s signature intro WAV (`v6_welcome_flash`):
      - Clean beat-aligned Reference-Matched Vertex AI `lyria-002` channel score!
      - Cross-boundary cinematic whoosh-flash SFX (`synth_cinematic_flash_whoosh`) is overlaid
        precisely over both cut frames during master stitch (`overlay_intro_flash_sfx_on_wav`).
    """
    sr = 24000
    n = max(1, int(round(duration_sec * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)

    music_bed = np.zeros(n, dtype=np.float64)
    engine_lbl = "fallback_clean_groove"

    if use_vertex_lyria and lyria_prompt:
        lyria_tmp = wav_path.with_suffix(".lyria_bed.wav")
        got_lyria = _generate_vertex_lyria_sting(
            lyria_prompt,
            lyria_tmp,
            duration_sec=max(1.8, float(duration_sec) + 0.08),
            master_cache_path=lyria_master_cache,
        )
        if got_lyria is not None:
            try:
                with wave.open(str(got_lyria), "rb") as wf_l:
                    raw_bytes = wf_l.readframes(wf_l.getnframes())
                arr = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float64) / 32768.0
                copy_len = min(len(arr), n)
                if copy_len > 0:
                    music_bed[:copy_len] = arr[:copy_len]
                rms = float(np.sqrt(np.mean(music_bed ** 2))) if len(music_bed) else 1.0
                if rms > 1e-5:
                    music_bed = music_bed * (0.22 / rms)

                bed_env = np.ones(n, dtype=np.float64)
                fi = min(n // 6, int(0.08 * sr))
                fo = min(n // 5, int(0.24 * sr))
                if fi > 0:
                    bed_env[:fi] = np.linspace(0.0, 1.0, fi)
                if fo > 0:
                    bed_env[-fo:] = np.cos(np.linspace(0.0, np.pi * 0.5, fo)) ** 1.4
                music_bed *= bed_env
                engine_lbl = f"vertex_lyria({VERTEX_LYRIA_MODEL})_welcome_flash"
            except Exception as exc:
                logger.warning("Could not mix Lyria intro bed: %s", exc)
            finally:
                lyria_tmp.unlink(missing_ok=True)

    if engine_lbl == "fallback_clean_groove":
        for t0, f, amp in [(0.15, 329.63, 0.14), (0.55, 392.00, 0.14), (0.95, 493.88, 0.15), (1.35, 659.25, 0.15)]:
            dt = np.maximum(0.0, t - t0)
            act = (t >= t0).astype(np.float64)
            env = (1.0 - np.exp(-dt * 75.0)) * np.exp(-dt * 1.15)
            music_bed += act * amp * env * (np.sin(2.0 * np.pi * f * dt) + 0.22 * np.sin(4.0 * np.pi * f * dt))

    if include_drum_cues:
        drum_cues = _build_drum_logo_ident_cues(n, sr, duration_sec, audio_style)
        sig = music_bed + 0.42 * drum_cues
    else:
        sig = music_bed

    fade_in = min(n // 10, int(0.03 * sr))
    fade_out = min(n // 6, int(0.14 * sr))
    if fade_in > 0:
        sig[:fade_in] *= np.linspace(0.0, 1.0, fade_in)
    if fade_out > 0:
        sig[-fade_out:] *= np.linspace(1.0, 0.0, fade_out)

    peak = float(np.max(np.abs(sig))) if n else 1.0
    if peak > 1e-6:
        sig = np.tanh((sig / peak) * 1.18) * (0.48 / math.tanh(1.18))

    pcm = np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return wav_path, engine_lbl


def _generate_vertex_veo_brand_bg(
    veo_prompt: str,
    raw_bg_mp4: Path,
    *,
    banner_path: Optional[Path] = None,
    width: int = 1920,
    height: int = 1080,
    fps: int = 24,
    n_frames: int = 72,
    force_regenerate: bool = False,
) -> Tuple[Optional[Path], str]:
    """
    Generates a reusable Vertex AI Veo 3.1 (`veo-3.1-generate-001`) 16:9 cinema motion clip
    animated DIRECTLY from the channel's real `banner_2560x1440.png` (Image-to-Video!) so the
    intro is 100% visually unified with the channel banner & profile picture.
    """
    if not force_regenerate and raw_bg_mp4.exists() and raw_bg_mp4.stat().st_size > 24000:
        return raw_bg_mp4, f"vertex_veo_cached({VERTEX_VEO_MODEL})"

    # Subscription Protection: All 5 channels' intros are pre-rendered in `storage/channel_intros/`.
    # Never regenerate paid Veo intro clips unless `ALLOW_PAID_INTRO_REGEN=true` is explicitly set.
    if os.getenv("ALLOW_PAID_INTRO_REGEN", "").strip().lower() not in ("1", "true", "yes"):
        return None, "paid_intro_regen_disabled"

    v_creds, v_proj = get_vertex_adc_credentials()
    if v_creds is None or not v_proj:
        return None, "no_vertex_adc"

    banner_bytes: Optional[bytes] = None
    if banner_path is not None and banner_path.exists():
        try:
            with Image.open(banner_path) as b_im:
                b_rgb = b_im.convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                b_rgb.save(buf, format="PNG")
                banner_bytes = buf.getvalue()
        except Exception as exc:
            logger.warning("Could not load channel banner %s: %s", banner_path, exc)

    cfg = OmniStudioConfig()
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    for veo_dur in (4, 6):
        try:
            v_us = get_genai_client(cfg.gemini_api_key, location="us-central1")
            veo_src = (
                genai_types.GenerateVideosSource(
                    prompt=veo_prompt,
                    image=genai_types.Image(image_bytes=banner_bytes, mime_type="image/png"),
                )
                if banner_bytes
                else genai_types.GenerateVideosSource(prompt=veo_prompt)
            )
            op = v_us.models.generate_videos(
                model=VERTEX_VEO_MODEL,
                source=veo_src,
                config=genai_types.GenerateVideosConfig(
                    aspect_ratio="16:9",
                    duration_seconds=veo_dur,
                    negative_prompt=VEO_STRICT_NEGATIVE_PROMPT,
                ),
            )
            deadline = time.time() + 210.0
            while not getattr(op, "done", False) and time.time() < deadline:
                time.sleep(6.0)
                op = v_us.operations.get(op)
            gen_vids = getattr(getattr(op, "response", None), "generated_videos", None) or []
            if gen_vids and getattr(gen_vids[0], "video", None) and getattr(gen_vids[0].video, "video_bytes", None):
                tmp_veo = raw_bg_mp4.with_suffix(".veo_raw.mp4")
                raw_bg_mp4.parent.mkdir(parents=True, exist_ok=True)
                tmp_veo.write_bytes(gen_vids[0].video.video_bytes)
                exact_dur = n_frames / float(fps)
                subprocess.run(
                    [
                        ffmpeg_exe, "-y",
                        "-ss", "0.20",
                        "-i", str(tmp_veo),
                        "-t", f"{exact_dur:.4f}",
                        "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps},format=yuv420p",
                        "-frames:v", str(n_frames),
                        "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-an",
                        str(raw_bg_mp4),
                    ],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                tmp_veo.unlink(missing_ok=True)
                if raw_bg_mp4.exists() and raw_bg_mp4.stat().st_size > 24000:
                    mode_tag = "i2v_banner" if banner_bytes else "t2v"
                    return raw_bg_mp4, f"vertex_veo({VERTEX_VEO_MODEL},{mode_tag})"
        except Exception as exc:
            err_l = str(exc).lower()
            logger.warning("Vertex Veo 3.1 brand intro (dur=%ds) failed: %s", veo_dur, exc)
            if "duration" in err_l or "invalid" in err_l:
                continue
            break
    return None, "veo_failed"


def _read_video_frames_rgb(mp4_path: Path, width: int, height: int, n_frames: int, *, fps: int = 24) -> List[np.ndarray]:
    """Reads `n_frames` RGB frames from `mp4_path`, smoothly time-stretching if the clip is shorter (0 credits!)."""
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    probe = subprocess.run([ffmpeg_exe, "-i", str(mp4_path)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    src_dur = 0.0
    for line in (probe.stderr or "").splitlines():
        if "Duration:" in line:
            try:
                tpart = line.split("Duration:", 1)[1].split(",", 1)[0].strip()
                hh, mm, ss = tpart.split(":")
                src_dur = int(hh) * 3600.0 + int(mm) * 60.0 + float(ss)
            except Exception:
                src_dur = 0.0
            break
    target_dur = n_frames / float(max(1, fps))
    stretch = (target_dur / src_dur) if (src_dur > 0.4 and target_dur > src_dur + 0.08) else 1.0
    vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
    if stretch > 1.02:
        vf = f"setpts={min(2.2, stretch):.5f}*PTS,fps={fps},{vf}"
    res = subprocess.run(
        [
            ffmpeg_exe, "-i", str(mp4_path),
            "-vf", vf,
            "-frames:v", str(n_frames),
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-",
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    frame_bytes = width * height * 3
    raw = res.stdout
    frames: List[np.ndarray] = []
    total_got = len(raw) // frame_bytes
    for i in range(min(n_frames, total_got)):
        chunk = raw[i * frame_bytes : (i + 1) * frame_bytes]
        frames.append(np.frombuffer(chunk, dtype=np.uint8).reshape((height, width, 3)))
    while len(frames) < n_frames and frames:
        frames.append(frames[-1])
    return frames


def _prepare_circular_logo(profile_pic_path: Optional[Path], size_px: int, accent_rgb: Tuple[int, int, int]) -> Optional[Image.Image]:
    """Prepares the channel's authentic Profile Pic as a crisp circular broadcast badge with subtle glowing rim."""
    if profile_pic_path is None or not profile_pic_path.exists():
        return None
    try:
        pad = 24
        full = size_px + pad * 2
        badge = Image.new("RGBA", (full, full), (0, 0, 0, 0))

        # Soft outer luminous rim glow
        glow = Image.new("RGBA", (full, full), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow, "RGBA")
        gd.ellipse([pad - 6, pad - 6, pad + size_px + 6, pad + size_px + 6], fill=(*accent_rgb, 135))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=14))
        badge = Image.alpha_composite(badge, glow)

        # Circular-masked real profile pic
        with Image.open(profile_pic_path) as im:
            sq = im.convert("RGBA")
            side = min(sq.width, sq.height)
            x0 = (sq.width - side) // 2
            y0 = (sq.height - side) // 2
            sq = sq.crop((x0, y0, x0 + side, y0 + side)).resize((size_px, size_px), Image.Resampling.LANCZOS)

        mask = Image.new("L", (size_px, size_px), 0)
        ImageDraw.Draw(mask).ellipse([2, 2, size_px - 3, size_px - 3], fill=255)
        badge.paste(sq, (pad, pad), mask)

        # Thin metallic accent ring border around circular emblem
        bd = ImageDraw.Draw(badge, "RGBA")
        bd.ellipse([pad, pad, pad + size_px, pad + size_px], outline=(*accent_rgb, 235), width=4)
        return badge
    except Exception as exc:
        logger.warning("Could not prepare circular profile logo %s: %s", profile_pic_path, exc)
        return None


def synth_cinematic_flash_whoosh(
    sr: int = 24000,
    duration_sec: float = 0.56,
    *,
    peak_pos: float = 0.48,
    crest_hz: float = 3800.0,
    sub_start_hz: float = 64.0,
    sub_end_hz: float = 38.0,
    seed: int = 412,
) -> np.ndarray:
    """
    100% original procedural cinematic whoosh-flash transition SFX inspired by modern
    YouTube editor SFX packs (sweeping broadband air + warm sub-bass impact + crisp flash snap).
    Zero tonal whistle, zero harsh hiss, peaking cleanly at `peak_pos * duration_sec`!
    """
    n = max(64, int(round(float(duration_sec) * sr)))
    t = np.arange(n, dtype=np.float64) / float(sr)
    u = np.clip(t / max(1e-6, float(duration_sec)), 0.0, 1.0)
    rng = np.random.default_rng(seed)

    # 1. Pink-weighted organic broadband air shaped by time-varying STFT low-pass sweep
    white = rng.normal(0.0, 1.0, n)
    spec_w = np.fft.rfft(white)
    freqs_w = np.fft.rfftfreq(n, d=1.0 / float(sr))
    # Gentle -3dB/oct pink tilt so air feels warm and cinema-thick, never thin white fizz
    pink_tilt = 1.0 / np.maximum(1.0, np.sqrt(freqs_w / 180.0))
    pink = np.fft.irfft(spec_w * pink_tilt, n=n)
    pink /= max(1e-6, float(np.std(pink)))

    # Time-varying cosine-windowed STFT filter sweep: dark(160Hz) -> bright crest -> dark(220Hz)
    win_len = 256
    hop = 64
    hann = np.hanning(win_len)
    padded = np.pad(pink, (win_len // 2, win_len // 2 + hop))
    out_air = np.zeros_like(padded)
    norm_env = np.zeros_like(padded)
    f_bins = np.fft.rfftfreq(win_len, d=1.0 / float(sr))

    pos = 0
    while pos + win_len <= len(padded):
        u_c = float(np.clip((pos + win_len * 0.5 - win_len * 0.5) / max(1.0, n), 0.0, 1.0))
        if u_c <= peak_pos:
            shape_c = (u_c / max(0.05, peak_pos)) ** 1.65
        else:
            shape_c = ((1.0 - u_c) / max(0.05, 1.0 - peak_pos)) ** 1.25
        f_hi = 170.0 + (crest_hz - 170.0) * shape_c
        f_lo = 65.0 + 180.0 * shape_c
        # Smooth band-pass mask in frequency domain
        lp = 1.0 / (1.0 + (f_bins / max(80.0, f_hi)) ** 4)
        hp = (f_bins / max(20.0, f_lo)) ** 2 / (1.0 + (f_bins / max(20.0, f_lo)) ** 2)
        seg = padded[pos : pos + win_len] * hann
        filt_seg = np.fft.irfft(np.fft.rfft(seg) * (lp * hp), n=win_len) * hann
        out_air[pos : pos + win_len] += filt_seg
        norm_env[pos : pos + win_len] += hann ** 2
        pos += hop

    air = out_air[win_len // 2 : win_len // 2 + n] / np.maximum(1e-4, norm_env[win_len // 2 : win_len // 2 + n])
    air /= max(1e-6, float(np.max(np.abs(air))))

    # Asymmetric air envelope rising briskly to flash apex, breathing down cleanly
    env_air = np.where(
        u <= peak_pos,
        np.maximum(0.0, np.sin(0.5 * np.pi * np.clip(u / max(0.05, peak_pos), 0.0, 1.0))) ** 1.7,
        np.maximum(0.0, np.cos(0.5 * np.pi * np.clip((u - peak_pos) / max(0.05, 1.0 - peak_pos), 0.0, 1.0))) ** 1.35,
    )
    whoosh_air = 0.72 * air * env_air

    # 2. Warm cinema sub-bass thump dropping right at the flash apex (heavyweight theatrical hit)
    t_apex = peak_pos * float(duration_sec)
    dt = np.maximum(0.0, t - t_apex)
    act_sub = (t >= t_apex - 0.012).astype(np.float64)
    f_sub = sub_end_hz + (sub_start_hz - sub_end_hz) * np.exp(-dt / 0.045)
    ph_sub = 2.0 * np.pi * np.cumsum(f_sub) / float(sr)
    env_sub = act_sub * (1.0 - np.exp(-np.maximum(0.0, t - (t_apex - 0.012)) / 0.006)) * np.exp(-dt / 0.145)
    sub_boom = 0.68 * np.sin(ph_sub) * env_sub

    # 3. Crisp silky flash-pop air transient peaking right on the white-flash cut frame!
    flash_noise = _fft_bandpass(rng.normal(0.0, 1.0, n), sr, 1500.0, 6200.0)
    flash_noise /= max(1e-6, float(np.max(np.abs(flash_noise))))
    env_flash = act_sub * (1.0 - np.exp(-np.maximum(0.0, t - (t_apex - 0.012)) / 0.0025)) * np.exp(-dt / 0.042)
    flash_pop = 0.34 * flash_noise * env_flash

    sig = whoosh_air + sub_boom + flash_pop
    pk = float(np.max(np.abs(sig)))
    if pk > 1e-6:
        sig = np.tanh((sig / pk) * 1.28) / math.tanh(1.28)
    return sig


def overlay_intro_flash_sfx_on_wav(
    master_wav_path: Path,
    cut_times_sec: List[float],
    *,
    sr: int = 24000,
) -> Path:
    """
    Overlays reference-matched original cinematic whoosh-flash SFX directly onto a stitched
    24kHz mono PCM master WAV so the airy sweep + sub-bass boom + crisp flash snap peak
    EXACTLY on every intro flash transition frame (`cut_times_sec = [t_cut_in, t_cut_out]`).
    """
    if not cut_times_sec or not Path(master_wav_path).exists():
        return master_wav_path
    with wave.open(str(master_wav_path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        file_sr = wf.getframerate() or sr
        raw = wf.readframes(wf.getnframes())
    if ch != 1 or sw != 2 or not raw:
        return master_wav_path
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
    for idx, tc in enumerate(cut_times_sec):
        is_in = (idx % 2 == 0)
        dur = 0.62 if is_in else 0.58
        peak_pos = 0.45 if is_in else 0.46
        sfx = synth_cinematic_flash_whoosh(
            sr=file_sr,
            duration_sec=dur,
            peak_pos=peak_pos,
            crest_hz=4200.0 if is_in else 3500.0,
            sub_start_hz=68.0 if is_in else 62.0,
            sub_end_hz=36.0 if is_in else 38.0,
            seed=501 + idx,
        )
        _place_hit(arr, file_sr, float(tc) - dur * peak_pos, sfx, gain=0.66 if is_in else 0.62)
    pk = float(np.max(np.abs(arr))) if len(arr) else 1.0
    if pk > 0.94:
        arr = arr * (0.92 / pk)
    pcm = np.clip(arr * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(master_wav_path), "wb") as wf_o:
        wf_o.setnchannels(1)
        wf_o.setsampwidth(2)
        wf_o.setframerate(file_sr)
        wf_o.writeframes(pcm.tobytes())
    return master_wav_path


def apply_intro_flash_transition(
    scene1_mp4: Path,
    intro_mp4: Path,
    scene2_mp4: Path,
    master_wav: Path,
    out_mp4: Path,
    *,
    s1_dur: float,
    intro_dur: float,
    flash_pre_sec: float = 0.14,
    flash_post_sec: float = 0.24,
    fps: int = 24,
    width: int = 1920,
    height: int = 1080,
) -> Path:
    """
    Concatenates `Scene 1 -> Intro -> Scene 2` seamlessly and composites a fast C-level
    **warm-white cinematic flash bloom** directly over both cut boundaries (`s1_dur` and
    `s1_dur + intro_dur`) with zero per-pixel `geq` overhead.
    """
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    t_cut1 = float(s1_dur)
    t_cut2 = float(s1_dur) + float(intro_dur)
    fl_dur = flash_pre_sec + flash_post_sec
    t1_s = max(0.0, t_cut1 - flash_pre_sec)
    t2_s = max(0.0, t_cut2 - flash_pre_sec)
    warm_hex = "0xFFF9EC"
    fc = (
        f"[0:v]setsar=1,setpts=PTS-STARTPTS,fps={fps},format=yuv420p[v0];"
        f"[1:v]setsar=1,setpts=PTS-STARTPTS,fps={fps},format=yuv420p[v1];"
        f"[2:v]setsar=1,setpts=PTS-STARTPTS,fps={fps},format=yuv420p[v2];"
        f"[v0][v1][v2]concat=n=3:v=1:a=0,format=yuv420p[base];"
        f"color=c={warm_hex}:s={width}x{height}:r={fps}:d={fl_dur:.4f},format=rgba,"
        f"fade=t=in:st=0:d={flash_pre_sec:.4f}:alpha=1,"
        f"fade=t=out:st={flash_pre_sec:.4f}:d={flash_post_sec:.4f}:alpha=1,"
        f"split=2[fl1raw][fl2raw];"
        f"[fl1raw]setpts=PTS+{t1_s:.4f}/TB[fl1];"
        f"[fl2raw]setpts=PTS+{t2_s:.4f}/TB[fl2];"
        f"[base][fl1]overlay=0:0:eof_action=pass:enable='between(t,{t1_s:.4f},{t1_s + fl_dur:.4f})'[b1];"
        f"[b1][fl2]overlay=0:0:eof_action=pass:enable='between(t,{t2_s:.4f},{t2_s + fl_dur:.4f})',format=yuv420p[vout]"
    )
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            ffmpeg_exe, "-y",
            "-i", str(scene1_mp4),
            "-i", str(intro_mp4),
            "-i", str(scene2_mp4),
            "-i", str(master_wav),
            "-filter_complex", fc,
            "-map", "[vout]", "-map", "3:a:0",
            "-r", str(fps),
            "-video_track_timescale", "24000",
            "-bf", "0", "-g", str(fps),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
            "-movflags", "+faststart", "-shortest",
            str(out_mp4),
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return out_mp4


def _composite_brand_synced_frame(
    bg_rgb: np.ndarray,
    u: float,
    *,
    width: int,
    height: int,
    theme: Dict[str, object],
    logo_badge: Optional[Image.Image],
    font_title: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    font_sub: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    duration_sec: float = 3.0,
    welcome_text: str = "",
    edge_fade: bool = True,
) -> bytes:
    """
    Composites the channel's REAL circular Profile Pic emblem + crisp metallic channel title +
    glowing accent bar + `•` tagline cleanly onto the moving Vertex AI Veo 3.1 banner animation!
    Timing runs in absolute seconds so extending `duration_sec` (e.g. 3.0s -> 4.5s) gives viewers
    a longer crystal-clear full-visibility brand hold rather than stretching fades!
    """
    img = Image.fromarray(bg_rgb.copy(), mode="RGB").convert("RGBA")
    cx, cy = width // 2, height // 2
    acc = theme["accent"]
    hi = theme["highlight"]

    eff_dur = max(1.8, float(duration_sec))
    t_sec = u * eff_dur
    out_start_s = max(1.4, eff_dur - 0.56)
    out_dur_s = max(0.28, eff_dur - 0.08 - out_start_s)

    # Beat-synced Logo Appear (locks right on Beat 1 ~0.50s) & Logo Disappear (final ~0.56s)!
    out_p = max(0.0, min(1.0, (t_sec - out_start_s) / out_dur_s))
    out_fade = 1.0 if t_sec < out_start_s else max(0.0, 1.0 - _ease_in_out_cubic(out_p))
    logo_p = _ease_out_back(max(0.0, min(1.0, (t_sec - 0.22) / 0.38)))
    logo_a = _ease_out_cubic(max(0.0, min(1.0, (t_sec - 0.20) / 0.30))) * out_fade
    text_p = _ease_out_cubic(max(0.0, min(1.0, (t_sec - 0.46) / 0.48)))
    sub_p = _ease_out_cubic(max(0.0, min(1.0, (t_sec - 0.78) / 0.46)))

    # Soft center dark scrim halo so logo & title always pop cleanly over the moving banner
    vig = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vig, "RGBA")
    rx, ry = int(width * 0.42), int(height * 0.34)
    vd.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(4, 7, 14, int(148 * logo_a)))
    vig = vig.filter(ImageFilter.GaussianBlur(radius=68))
    img = Image.alpha_composite(img, vig)

    # Luminous accent beat-pulse ring right on Beat 1 logo lock-in (~0.46s..0.98s) and Exit Beat!
    has_welcome = bool((welcome_text or "").strip())
    logo_cy = cy - (150 if has_welcome else 118)
    if logo_badge is not None:
        ring_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        rd = ImageDraw.Draw(ring_layer, "RGBA")
        base_r = max(60, (logo_badge.width - 48) // 2)
        if 0.46 <= t_sec <= 0.99:
            rp = (t_sec - 0.46) / 0.53
            rad = int(base_r * (1.02 + 0.58 * _ease_out_cubic(rp)))
            ralpha = int(210 * ((1.0 - rp) ** 1.6))
            if ralpha > 4:
                rd.ellipse([cx - rad, logo_cy - rad, cx + rad, logo_cy + rad], outline=(*acc, ralpha), width=max(3, int(7 * (1.0 - rp))))
                img = Image.alpha_composite(img, ring_layer.filter(ImageFilter.GaussianBlur(radius=2)))
        elif out_start_s <= t_sec <= (out_start_s + 0.38):
            rp = (t_sec - out_start_s) / 0.38
            rad = int(base_r * (1.00 - 0.28 * _ease_out_cubic(rp)))
            ralpha = int(175 * ((1.0 - rp) ** 1.4))
            if ralpha > 4:
                rd.ellipse([cx - rad, logo_cy - rad, cx + rad, logo_cy + rad], outline=(*hi, ralpha), width=max(2, int(5 * (1.0 - rp))))
                img = Image.alpha_composite(img, ring_layer.filter(ImageFilter.GaussianBlur(radius=2)))

    # 1. Real circular Profile Pic emblem locked cleanly above channel title (snaps in on Beat 1, contracts cleanly on Exit Beat!)
    title_center_y = cy + ((142 if has_welcome else 108) if logo_badge is not None else 0)
    if logo_badge is not None and logo_a > 0.02:
        exit_sc = 1.0 - 0.20 * _ease_in_out_cubic(out_p)
        sc = max(0.35, min(1.12, (0.68 + 0.32 * logo_p) * exit_sc))
        lw = max(24, int(round(logo_badge.width * sc)))
        lh = max(24, int(round(logo_badge.height * sc)))
        scaled_logo = logo_badge.resize((lw, lh), Image.Resampling.LANCZOS)
        if logo_a < 0.99:
            r, g, b, a_ch = scaled_logo.split()
            a_ch = a_ch.point(lambda v: int(v * logo_a))
            scaled_logo = Image.merge("RGBA", (r, g, b, a_ch))
        lx = cx - lw // 2
        ly = logo_cy - lh // 2
        img.alpha_composite(scaled_logo, (lx, ly))

    draw = ImageDraw.Draw(img, "RGBA")
    title_str = str(theme["display_name"])
    tag_str = str(theme["tagline"])

    # 1B. Optional tracked-out "WELCOME TO" eyebrow directly above the channel title
    if has_welcome:
        wel_p = _ease_out_cubic(max(0.0, min(1.0, (t_sec - 0.30) / 0.36)))
        if wel_p > 0.02:
            w_alpha = int(248 * wel_p * out_fade)
            w_str = str(welcome_text).strip().upper()
            wb = draw.textbbox((0, 0), w_str, font=font_sub)
            ww = wb[2] - wb[0]
            wx = cx - ww // 2 - wb[0]
            wy = title_center_y - 96 + int((1.0 - wel_p) * 14) - wb[1]
            for ox, oy in [(2, 3), (-2, -2), (2, -2), (-2, 2)]:
                draw.text((wx + ox, wy + oy), w_str, font=font_sub, fill=(3, 6, 12, int(w_alpha * 0.92)))
            draw.text((wx, wy), w_str, font=font_sub, fill=(hi[0], hi[1], hi[2], w_alpha))

    # 2. Crisp metallic channel title + glowing accent rule
    if text_p > 0.02:
        t_alpha = int(255 * text_p * out_fade)
        y_shift = int((1.0 - text_p) * 24)
        tb = draw.textbbox((0, 0), title_str, font=font_title)
        tw = tb[2] - tb[0]
        th_px = tb[3] - tb[1]
        tx = cx - tw // 2 - tb[0]
        ty = title_center_y - th_px // 2 - 14 + y_shift - tb[1]
        for ox, oy in [(4, 5), (-3, -3), (3, -3), (-3, 3), (3, 3), (0, 4)]:
            draw.text((tx + ox, ty + oy), title_str, font=font_title, fill=(3, 6, 12, int(t_alpha * 0.92)))
        draw.text((tx, ty), title_str, font=font_title, fill=(255, 255, 255, t_alpha))

        bar_w = int(min(width * 0.48, max(260, tw * 0.80)) * text_p)
        bar_y = title_center_y + th_px // 2 + 12 + y_shift
        draw.rounded_rectangle(
            [cx - bar_w // 2, bar_y, cx + bar_w // 2, bar_y + 5],
            radius=3,
            fill=(acc[0], acc[1], acc[2], t_alpha),
        )

    # 3. Clean `•`-separated tagline below accent bar
    if sub_p > 0.02:
        s_alpha = int(248 * sub_p * out_fade)
        sb = draw.textbbox((0, 0), tag_str, font=font_sub)
        sw = sb[2] - sb[0]
        sx = cx - sw // 2 - sb[0]
        sy = title_center_y + 68 + int((1.0 - sub_p) * 14) - sb[1]
        for ox, oy in [(2, 3), (-2, -2), (2, -2), (-2, 2)]:
            draw.text((sx + ox, sy + oy), tag_str, font=font_sub, fill=(3, 6, 12, int(s_alpha * 0.90)))
        draw.text((sx, sy), tag_str, font=font_sub, fill=(hi[0], hi[1], hi[2], s_alpha))

    # Smooth edge fade on exact entry/exit frames for clickless visual transitions (skip when flash swap is active!)
    out_rgb = np.asarray(img.convert("RGB"), dtype=np.float32)
    if edge_fade:
        edge_mult = 1.0
        t_fade_in = 0.16
        t_fade_out = 0.30
        if t_sec < t_fade_in:
            edge_mult = max(0.12, t_sec / t_fade_in)
        elif t_sec > (eff_dur - t_fade_out):
            edge_mult = max(0.08, (eff_dur - t_sec) / t_fade_out)
        if edge_mult < 0.999:
            out_rgb = np.clip(out_rgb * edge_mult, 0, 255)
    return out_rgb.astype(np.uint8).tobytes()


def ensure_channel_theme_intro(
    channel_title: str,
    niche: str = "",
    *,
    intros_dir: Optional[Path] = None,
    width: int = 1920,
    height: int = 1080,
    fps: int = 24,
    duration_sec: float = 4.0,
    welcome_text: str = "W E L C O M E   T O",
    edge_fade: bool = False,
    custom_intro_path: Optional[Path] = None,
    force_regenerate: bool = False,
    use_vertex_ai: bool = True,
) -> Tuple[Path, Path, int, float]:
    """
    Returns `(intro_mp4_path, intro_wav_path, exact_frames, exact_duration_sec)` for a channel's
    reusable **Brand-Synced Vertex AI Veo 3.1 (Banner I2V) + Real Profile Pic + Reference-Matched
    Vertex AI Lyria-002 + Whoosh-In/Whoosh-Out** theme intro bumper.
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
            subprocess.run(
                [
                    ffmpeg_exe, "-y", "-i", str(cand_custom), "-t", "7.0",
                    "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,setpts=PTS-STARTPTS,fps={fps},format=yuv420p",
                    "-r", str(fps),
                    "-video_track_timescale", "24000",
                    "-bf", "0", "-g", str(fps),
                    "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                    "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p", "-an",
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
                _synthesize_intro_sting_wav(
                    norm_wav, 3.0, str(theme["audio_style"]),
                    lyria_prompt=str(theme.get("lyria_prompt") or ""),
                    use_vertex_lyria=use_vertex_ai,
                )
        with wave.open(str(norm_wav), "rb") as wf_c:
            c_dur = max(1.5, wf_c.getnframes() / float(wf_c.getframerate() or 24000))
        c_frames = max(int(fps), int(round(c_dur * fps)))
        return norm_mp4, norm_wav, c_frames, round(c_frames / float(fps), 4)

    n_frames = max(int(fps * 2), int(round(float(duration_sec) * fps)))
    exact_dur = n_frames / float(fps)
    dur_suffix = "" if abs(exact_dur - 4.0) < 0.05 else f"_{n_frames}f"
    out_mp4 = base_dir / f"{slug}_{theme['theme_key']}_{width}x{height}_{fps}fps{dur_suffix}_{INTRO_CACHE_VERSION}.mp4"
    out_wav = base_dir / f"{slug}_{theme['theme_key']}_{fps}fps{dur_suffix}_{INTRO_CACHE_VERSION}.wav"
    meta_txt = base_dir / f"{slug}_{theme['theme_key']}{dur_suffix}_{INTRO_CACHE_VERSION}.meta.txt"

    if not force_regenerate and out_mp4.exists() and out_mp4.stat().st_size > 24000 and out_wav.exists() and out_wav.stat().st_size > 8000:
        return out_mp4, out_wav, n_frames, round(exact_dur, 4)

    # Resolve channel's authentic Profile Pic & Banner!
    profile_pic_p, banner_p = _resolve_branding_assets(list(theme.get("branding_dirs") or []))

    # 1. Generate or load cached Vertex AI Veo 3.1 Image-to-Video animated from the channel's REAL Banner!
    bg_frames: List[np.ndarray] = []
    video_engine_lbl = "banner_kenburns_fallback"
    if use_vertex_ai:
        veo_bg_mp4 = base_dir / f"{theme['theme_key']}_veo_brand_bg_v3.mp4"
        got_veo, v_lbl = _generate_vertex_veo_brand_bg(
            str(theme.get("veo_i2v_prompt") or ""),
            veo_bg_mp4,
            banner_path=banner_p,
            width=width,
            height=height,
            fps=fps,
            n_frames=n_frames,
            force_regenerate=force_regenerate,
        )
        if got_veo is not None:
            try:
                bg_frames = _read_video_frames_rgb(got_veo, width, height, n_frames, fps=fps)
                if len(bg_frames) >= n_frames:
                    video_engine_lbl = v_lbl
            except Exception as exc:
                logger.warning("Could not decode Vertex Veo brand intro frames: %s", exc)
                bg_frames = []

    if not bg_frames:
        # Smooth Ken-Burns push-in on real banner if Vertex Veo was unavailable
        if banner_p is not None and banner_p.exists():
            with Image.open(banner_p) as bim:
                b_rgb = bim.convert("RGB")
                for f_idx in range(n_frames):
                    u = f_idx / float(max(1, n_frames - 1))
                    zm = 1.0 + 0.08 * u
                    zw, zh = int(round(width * zm)), int(round(height * zm))
                    res = b_rgb.resize((zw, zh), Image.Resampling.LANCZOS)
                    x0, y0 = (zw - width) // 2, (zh - height) // 2
                    bg_frames.append(np.asarray(res.crop((x0, y0, x0 + width, y0 + height)), dtype=np.uint8))
        else:
            y_grad = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
            c_top = np.array(theme["bg_top"], dtype=np.float32)[None, None, :]
            c_bot = np.array(theme["bg_bot"], dtype=np.float32)[None, None, :]
            bg_row = np.clip(c_top * (1.0 - y_grad) + c_bot * y_grad, 0, 255).astype(np.uint8)
            static_bg = np.broadcast_to(bg_row, (height, width, 3))
            bg_frames = [static_bg] * n_frames

    # 2. Generate beat-aligned Vertex AI Lyria-002 intro sting + drum-beat logo reveal & exit cues!
    lyria_master_cache = base_dir / f"{theme['theme_key']}_lyria_master_v4.wav"
    _, audio_engine_lbl = _synthesize_intro_sting_wav(
        out_wav,
        exact_dur,
        str(theme["audio_style"]),
        lyria_prompt=str(theme.get("lyria_prompt") or ""),
        use_vertex_lyria=use_vertex_ai,
        lyria_master_cache=lyria_master_cache,
    )

    # 3. Prepare real circular Profile Pic emblem & typography
    logo_size = max(140, int(round(256 * (width / 1920.0))))
    logo_badge = _prepare_circular_logo(profile_pic_p, logo_size, theme["accent"])

    title_sz = max(48, int(round(88 * (width / 1920.0))))
    sub_sz = max(20, int(round(28 * (width / 1920.0))))
    font_title = _load_intro_font(title_sz, bold=True)
    font_sub = _load_intro_font(sub_sz, bold=True)
    tmp_d = ImageDraw.Draw(Image.new("RGB", (16, 16)))
    title_str = str(theme["display_name"])
    while title_sz > 40 and tmp_d.textbbox((0, 0), title_str, font=font_title)[2] > int(width * 0.78):
        title_sz -= 4
        font_title = _load_intro_font(title_sz, bold=True)

    proc = subprocess.Popen(
        [
            ffmpeg_exe, "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps),
            "-i", "-",
            "-vf", "setsar=1,format=yuv420p",
            "-r", str(fps),
            "-frames:v", str(n_frames),
            "-video_track_timescale", "24000",
            "-bf", "0", "-g", str(fps),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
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
            frame_bytes = _composite_brand_synced_frame(
                bg_frames[f_idx],
                u,
                width=width,
                height=height,
                theme=theme,
                logo_badge=logo_badge,
                font_title=font_title,
                font_sub=font_sub,
                duration_sec=exact_dur,
                welcome_text=welcome_text,
                edge_fade=edge_fade,
            )
            proc.stdin.write(frame_bytes)
        proc.stdin.close()
        proc.wait(timeout=90)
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

    meta_txt.write_text(
        f"video={video_engine_lbl}\naudio={audio_engine_lbl}\nprofile={profile_pic_p}\nbanner={banner_p}\n",
        encoding="utf-8",
    )
    logger.info(
        "Generated reusable %.2fs Brand-Synced Vertex Intro for '%s' (%s | video=%s | audio=%s)",
        exact_dur, channel_title, theme["theme_key"], video_engine_lbl, audio_engine_lbl,
    )
    return out_mp4, out_wav, n_frames, round(exact_dur, 4)

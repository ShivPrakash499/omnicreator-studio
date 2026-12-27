"""
OMNI STUDIO — Frame-Synced Native Foley Extractor & Procedural Cinema Foley Engine
==================================================================================
Provides authentic Hollywood/documentary sound effects synced to on-screen action:
1. Priority 1 (Best): Extracts native frame-accurate Foley SFX directly from
   `gemini-omni-1.2-flash` and Vertex `veo-3.1-generate-001` MP4 audio streams
   (bowstring snaps, flaming arrows, spinning Sudarshan Chakra, rain, thunder, engines)
   with gentle speech-pocket EQ and clean 50ms edge fades (ZERO clicks or cartoon tings!).
2. Priority 2 (Fallback for Keyframes / Silent Clips): Synthesizes realistic,
   physically textured multi-band cinema Foley matched to `sfx_cue` & `visual_prompt`
   (arrow release & whistle, revolving metallic chakra/vortex hum, rolling thunder,
   warm low bronze temple resonance, crackling fire, rain/wind, deep sci-fi drive).
"""

from __future__ import annotations

import json
import logging
import math
import os
import random
import struct
import subprocess
import threading
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

import imageio_ffmpeg
import numpy as np

logger = logging.getLogger("omni_studio.foley_sfx")

SAMPLE_RATE = 24000

# Verified CC0 / CC-BY field-recorded real-world sound effects from Wikimedia Commons.
# Downloaded once on demand into `storage/sfx_cache/<key>.wav` (24kHz mono PCM) and reused in <2ms ($0 cost!).
REAL_CC0_SFX_CATALOG: Dict[str, str] = {
    "howling_wind": "File:Strong winds before the Rain.ogg",
    "wind_gusts": "File:The wind is very strong today.wav",
    "weapon_clash": "File:Sword Clash (Gravity Sound).mp3",
    "thunderclap": "File:Nosferatu thunderclap - Richard Humphries.wav",
    "thunderstorm": "File:Good thunderstorm Sept 8 2022.ogg",
    "forge_fire": "File:WWS Fireoftheforge.ogg",
    "war_drums": "File:Militarydrumbeat.ogg",
    "temple_gong": "File:Meditation Gong.ogg",
    "horror_creak": "File:Door handle creaking.ogg",
    "gravel_footsteps": "File:Feet shuffling in gravel (Gravity Sound).mp3",
    "bone_crack": "File:Bones breaking wood fire ice crackling.ogg",
}

_SFX_CACHE_DIR = Path(__file__).resolve().parent.parent / "storage" / "sfx_cache"
_SFX_FETCH_LOCK = threading.Lock()
_SFX_FAILED_KEYS: set = set()


def _fetch_cached_real_sfx_wav(sfx_key: str, *, cache_dir: Optional[Path] = None) -> Optional[Path]:
    """
    Returns a local 24kHz mono PCM WAV for `sfx_key` from `storage/sfx_cache/`, fetching once
    from Wikimedia Commons (CC0/CC-BY real field recordings) if not yet cached.
    Respects `OMNI_OFFLINE_SFX=1` for instant offline / hermetic tests.
    """
    if sfx_key not in REAL_CC0_SFX_CATALOG:
        return None
    cdir = Path(cache_dir) if cache_dir is not None else _SFX_CACHE_DIR
    wav_path = cdir / f"{sfx_key}.wav"
    if wav_path.exists() and wav_path.stat().st_size > 4096:
        return wav_path
    if os.getenv("OMNI_OFFLINE_SFX", "").strip().lower() in ("1", "true", "yes"):
        return None
    if sfx_key in _SFX_FAILED_KEYS:
        return None

    with _SFX_FETCH_LOCK:
        if wav_path.exists() and wav_path.stat().st_size > 4096:
            return wav_path
        if sfx_key in _SFX_FAILED_KEYS:
            return None
        try:
            import requests

            cdir.mkdir(parents=True, exist_ok=True)
            title = REAL_CC0_SFX_CATALOG[sfx_key]
            headers = {
                "User-Agent": "OmniCreatorStudio/1.0 (https://github.com/omnicreator-studio; foley-cache)"
            }
            meta_resp = requests.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "titles": title,
                    "prop": "imageinfo",
                    "iiprop": "url",
                    "format": "json",
                },
                headers=headers,
                timeout=8.0,
            )
            meta_resp.raise_for_status()
            pages = (meta_resp.json().get("query") or {}).get("pages") or {}
            file_url = ""
            for page_obj in pages.values():
                ii = page_obj.get("imageinfo") or []
                if ii and ii[0].get("url"):
                    file_url = str(ii[0]["url"])
                    break
            if not file_url:
                _SFX_FAILED_KEYS.add(sfx_key)
                return None

            raw_ext = Path(file_url.split("?")[0]).suffix.lower() or ".ogg"
            raw_tmp = cdir / f"_{sfx_key}_raw{raw_ext}"
            dl_resp = requests.get(file_url, headers=headers, timeout=18.0)
            dl_resp.raise_for_status()
            if len(dl_resp.content) < 2048:
                _SFX_FAILED_KEYS.add(sfx_key)
                return None
            raw_tmp.write_bytes(dl_resp.content)

            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
            tmp_wav = cdir / f"_{sfx_key}_conv.wav"
            subprocess.run(
                [
                    ffmpeg_exe, "-y",
                    "-i", str(raw_tmp),
                    "-vn",
                    "-t", "22.0",
                    "-af", "highpass=f=40,aresample=24000",
                    "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le",
                    str(tmp_wav),
                ],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            raw_tmp.unlink(missing_ok=True)
            if tmp_wav.exists() and tmp_wav.stat().st_size > 4096:
                tmp_wav.replace(wav_path)
                return wav_path
            tmp_wav.unlink(missing_ok=True)
        except Exception as exc:
            logger.debug("CC0 SFX fetch skipped for '%s': %s", sfx_key, exc)
            _SFX_FAILED_KEYS.add(sfx_key)
    return None


def _load_wav_normalized_float(wav_path: Path) -> Optional[np.ndarray]:
    """Loads a 24kHz mono PCM WAV into a normalized [-1, 1] float64 numpy array."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        if len(raw) < 400:
            return None
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32767.0
        peak = float(np.max(np.abs(arr)))
        if peak < 1e-4:
            return None
        return arr / peak
    except Exception:
        return None


def _mix_real_sfx_into_buf(
    buf: List[float],
    sfx_key: str,
    *,
    start_sec: float = 0.0,
    duration_sec: Optional[float] = None,
    gain: float = 0.55,
    loop_bed: bool = False,
    gust_mod_hz: float = 0.0,
    seed: int = 0,
    cache_dir: Optional[Path] = None,
) -> bool:
    """
    Mixes a real field-recorded CC0 sound effect (`sfx_key`) into `buf`.
    - When `loop_bed=True`: spans the full scene with natural random start offset, seamless crossfade loop,
      and optional organic wind-gust swell envelope (`gust_mod_hz`).
    - When `loop_bed=False`: places a crisp one-shot impact/event at `start_sec` with clean 20ms attack/180ms tail fade.
    Returns True if real recorded audio was mixed in, False if unavailable (caller can use physical synth fallback).
    """
    wav_p = _fetch_cached_real_sfx_wav(sfx_key, cache_dir=cache_dir)
    if wav_p is None:
        return False
    src = _load_wav_normalized_float(wav_p)
    if src is None or src.size < 400:
        return False

    n_total = len(buf)
    sr = SAMPLE_RATE
    if loop_bed:
        span_n = n_total if duration_sec is None else min(n_total, int(round(duration_sec * sr)))
        s0 = max(0, min(n_total - 1, int(round(start_sec * sr))))
        actual_n = min(span_n, n_total - s0)
        if actual_n <= 0:
            return False
        # Pick a deterministic varied starting offset inside long ambient beds so every scene sounds unique
        offset = (abs(int(seed)) * 17389) % max(1, src.size)
        fade_n = min(actual_n // 5, int(0.45 * sr))
        xfade_n = min(src.size // 4, int(0.35 * sr))
        for i in range(actual_n):
            pos = (offset + i) % src.size
            val = float(src[pos])
            # Crossfade seamlessly across loop wrap point
            if xfade_n > 10 and pos > src.size - xfade_n:
                w_out = (src.size - pos) / float(xfade_n)
                wrap_idx = (pos - (src.size - xfade_n)) % src.size
                val = val * w_out + float(src[wrap_idx]) * (1.0 - w_out)
            env = 1.0
            if i < fade_n:
                env = i / float(max(1, fade_n))
            elif i > actual_n - fade_n:
                env = (actual_n - i) / float(max(1, fade_n))
            if gust_mod_hz > 0.0:
                t = i / float(sr)
                env *= 0.68 + 0.32 * math.sin(2.0 * math.pi * gust_mod_hz * t + (seed % 7))
            buf[s0 + i] += gain * env * val
        return True

    # One-shot real event hit (e.g., weapon clash, thunderclap, horror creak, temple gong)
    s0 = max(0, min(n_total - 1, int(round(start_sec * sr))))
    max_len = int(round(duration_sec * sr)) if duration_sec is not None else src.size
    play_n = min(n_total - s0, src.size, max_len)
    if play_n <= 100:
        return False
    att_n = min(play_n // 8, int(0.015 * sr))
    rel_n = min(play_n // 3, int(0.22 * sr))
    for i in range(play_n):
        env = 1.0
        if i < att_n:
            env = i / float(max(1, att_n))
        elif i > play_n - rel_n:
            env = (play_n - i) / float(max(1, rel_n))
        buf[s0 + i] += gain * env * float(src[i])
    return True


def _add_open_ground_howling_wind(buf: List[float], duration_sec: float, *, rng: random.Random) -> None:
    """
    Physical fallback for open-ground / battlefield howling wind: combines sweeping wide-band desert/plains
    air rush with haunting variable-pitch wind howl formants (240Hz-580Hz) so open-ground scenes feel vast & alive.
    """
    sr = SAMPLE_RATE
    n = len(buf)
    raw_a = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    raw_b = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    low_rush = _one_pole_bandpass(raw_a, 95.0, 620.0, sr)
    high_whip = _one_pole_bandpass(raw_b, 520.0, 2100.0, sr)
    phase_howl = 0.0
    for i in range(n):
        t = i / float(sr)
        env = min(1.0, t / 0.55) * min(1.0, max(0.0, (duration_sec - t) / 0.55))
        gust = 0.52 + 0.48 * (0.5 + 0.5 * math.sin(2.0 * math.pi * 0.21 * t + 0.6 * math.sin(2.0 * math.pi * 0.08 * t)))
        howl_hz = 255.0 + 185.0 * (0.5 + 0.5 * math.sin(2.0 * math.pi * 0.17 * t + 1.1))
        phase_howl += 2.0 * math.pi * howl_hz / float(sr)
        whistle = (0.19 * math.sin(phase_howl) + 0.09 * math.sin(phase_howl * 1.498)) * (gust ** 1.35)
        buf[i] += 0.52 * env * (1.20 * gust * low_rush[i] + 0.65 * (gust ** 1.2) * high_whip[i] + whistle)


def _add_heavy_mace_or_steel_clash(buf: List[float], start_sec: float, *, rng: random.Random) -> None:
    """Heavy bronze gada / steel weapon impact: metallic clang ring + explosive chest sub-thump + spark hiss."""
    sr = SAMPLE_RATE
    s0 = int(max(0.0, start_sec) * sr)
    length = min(len(buf) - s0, int(1.65 * sr))
    if length <= 100:
        return
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(length)]
    spark = _one_pole_bandpass(raw_n, 1600.0, 6200.0, sr)
    for k in range(length):
        t = k / float(sr)
        att = min(1.0, t / 0.004)
        sub_env = att * math.exp(-t * 5.2)
        clang_env = att * math.exp(-t * 3.8)
        spark_env = att * math.exp(-t * 14.0)
        f_sub = 44.0 + 78.0 * math.exp(-t * 16.0)
        sub = 0.72 * math.sin(2.0 * math.pi * f_sub * t) * sub_env
        clang = (
            0.34 * math.sin(2.0 * math.pi * 518.0 * t)
            + 0.28 * math.sin(2.0 * math.pi * 912.0 * t)
            + 0.22 * math.sin(2.0 * math.pi * 1486.0 * t)
            + 0.16 * math.sin(2.0 * math.pi * 2310.0 * t)
        ) * clang_env
        buf[s0 + k] += 0.72 * (sub + clang + 0.95 * spark[k] * spark_env)


def _add_horror_dread_ambience(buf: List[float], duration_sec: float, *, rng: random.Random) -> None:
    """Supernatural horror tension bed: eerie sub-bass dread rumble + bowed glassy dissonance + heartbeat pulse."""
    sr = SAMPLE_RATE
    n = len(buf)
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    air = _one_pole_bandpass(raw_n, 160.0, 900.0, sr)
    for i in range(n):
        t = i / float(sr)
        env = min(1.0, t / 0.45) * min(1.0, max(0.0, (duration_sec - t) / 0.45))
        # Slow ominous heartbeat thump every 1.15s
        hb_p = (t % 1.15)
        hb1 = math.exp(-hb_p * 18.0) * math.sin(2.0 * math.pi * 52.0 * hb_p)
        hb2 = (math.exp(-(hb_p - 0.22) * 22.0) * math.sin(2.0 * math.pi * 48.0 * (hb_p - 0.22))) if hb_p >= 0.22 else 0.0
        eerie = 0.14 * math.sin(2.0 * math.pi * (415.0 + 8.0 * math.sin(2.0 * math.pi * 0.25 * t)) * t)
        buf[i] += 0.42 * env * (0.65 * (hb1 + 0.65 * hb2) + 0.55 * air[i] + eerie)


def extract_flow_ai_foley_for_scene(
    scene_sfx_prompt: str,
    output_foley_wav: Path,
    *,
    target_duration_sec: float,
    flow_mcp_url: str = "",
) -> Optional[Path]:
    """
    Optional Google Flow native AI Foley extractor (strictly opt-in — never called automatically
    without user consent so it never spends Flow credits unprompted!).
    If a local `flow-mcp` server is running AND a Flow project is currently open, generates a short
    low-cost clip (`Omni 1.2 Flash`, 360p) purely for its native environmental Foley track and
    extracts vocal-notched audio via `extract_native_video_foley`.
    """
    try:
        from backend.flow_mcp_bridge import DEFAULT_FLOW_MCP_URL, FlowMCPClient, _poll_jobs_until_done

        fc = FlowMCPClient(base_url=(flow_mcp_url or "").strip() or DEFAULT_FLOW_MCP_URL)
        if not fc.health(timeout=1.5):
            return None
        fc.ensure_project_open(title="OmniStudio Foley SFX")
        res = fc.generate(
            project="omni_foley_sfx",
            scenes=[
                {
                    "prompt": (
                        f"Atmospheric environmental cinema shot with rich hyper-realistic natural sound effects only "
                        f"(ZERO music, ZERO speech, ZERO vocals): {scene_sfx_prompt}"
                    ),
                    "type": "video",
                    "model": "Omni 1.2 Flash",
                    "resolution": "360p",
                    "duration": max(4, min(8, int(round(target_duration_sec)))),
                    "aspect_ratio": "16:9",
                    "max_credits": 10,
                    "variants": 1,
                    "retries": 1,
                    "on_screen_text": False,
                }
            ],
            concurrency=1,
            auto_open_project=False,
        )
        jobs = res.get("jobs") if isinstance(res, dict) else []
        jids = [str(j["id"]) for j in jobs if isinstance(j, dict) and j.get("id")]
        if not jids:
            return None
        done = _poll_jobs_until_done(fc, jids, max_wait_s=240)
        for dj in done:
            if dj.get("status") != "done":
                continue
            for f_raw in dj.get("files") or []:
                fp = Path(str(f_raw))
                if fp.exists() and fp.suffix.lower() in (".mp4", ".mov", ".webm") and fp.stat().st_size > 16384:
                    return extract_native_video_foley(fp, output_foley_wav, target_duration_sec=target_duration_sec)
    except Exception as exc:
        logger.info("Google Flow AI Foley extraction skipped: %s", exc)
    return None


def detect_scene_sfx_cues(
    sfx_cue: str,
    visual_prompt: str = "",
    voiceover_text: str = "",
    beat_phase: str = "",
) -> List[str]:
    """
    Inspects a scene's `sfx_cue`, `visual_prompt`, `voiceover_text`, and `beat_phase` to return
    the ordered list of realistic ambient & action SFX categories to layer (e.g. `open_ground_wind`,
    `weapon_clash`, `thunder`, `fire`, `war_drums`, `temple`, `horror`, `footsteps`).
    """
    text = f"{sfx_cue or ''} {visual_prompt or ''} {voiceover_text or ''}".lower()
    phase_low = (beat_phase or "").lower()
    cues: List[str] = []

    if any(k in text for k in (
        "open ground", "open field", "battlefield", "kurukshetra", "howling wind", "wind howl",
        "gale", "dust storm", "dust swirl", "plains", "desert", "cliff", "valley", "mountain",
        "stormy sky", "crimson sky", "sunset sky", "dark clouds", "billowing", "open air",
        "graveyard", "forest", "ruins", "war ground", "arena", "wind", "breeze", "rooftop",
    )):
        cues.append("open_ground_wind")

    if any(k in text for k in (
        "mace", "gada", "gadayuddha", "sword", "clash", "duel", "fight", "combat", "strike",
        "smash", "armor", "shield", "weapon", "blade", "spear", "sparks", "collision", "warrior",
        "battle", "war ", "yuddha", "प्रहार", "गदा", "युद्ध",
    )):
        cues.append("weapon_clash")

    if any(k in text for k in (
        "thunder", "lightning", "storm", "cloudburst", "earthquake", "shockwave", "explosion",
        "blast", "artillery", "bomb", "crater", "impact", "crash", "roar",
    )) or "climax" in phase_low:
        cues.append("thunder")

    if any(k in text for k in ("war drum", "battlefield", "kurukshetra", "army", "march", "troops", "siege", "charge", "war ", "duel", "yuddha")):
        cues.append("war_drums")

    if any(k in text for k in ("fire", "flame", "torch", "embers", "pyre", "burning", "lava", "blaze", "inferno", "agni", "smoke")):
        cues.append("fire")

    if any(k in text for k in ("horror", "haunted", "ghost", "demon", "creak", "mansion", "corridor", "shadow", "eerie", "curse", "supernatural", "scream", "nightmare", "crypt")):
        cues.append("horror")

    if any(k in text for k in ("shankh", "conch", "temple", "mandir", "aarti", "divine", "krishna", "shyam", "sacred", "bell", "gong", "dharma", "mantra")):
        cues.append("temple")

    if any(k in text for k in ("footstep", "walking", "running", "charging", "gravel", "dust", "earth", "ground", "step", "kneel")):
        cues.append("footsteps")

    return cues


def _compute_wav_rms(wav_path: Path) -> float:
    if not wav_path.exists() or wav_path.stat().st_size < 1024:
        return 0.0
    try:
        with wave.open(str(wav_path), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            n = len(raw) // 2
            if n <= 0:
                return 0.0
            samples = struct.unpack(f"<{n}h", raw[: n * 2])
            step = max(1, n // 4000)
            sq_sum = 0.0
            cnt = 0
            for i in range(0, n, step):
                s = samples[i]
                sq_sum += s * s
                cnt += 1
            return math.sqrt(sq_sum / max(1, cnt))
    except Exception:
        return 0.0


def extract_native_video_foley(
    raw_video_path: Path,
    output_foley_wav: Path,
    *,
    target_duration_sec: float,
    start_offset_sec: float = 0.0,
    source_slice_sec: Optional[float] = None,
    suppress_speech_formants: bool = False,
) -> Optional[Path]:
    """
    Extracts frame-accurate native Foley & character reaction audio (giggles, laughs, butter churning,
    anklets, birds, footsteps) ONCE from an Omni 1.2 Flash, Veo 3.1, or sewn Google Flow MP4 clip.
    By default (`suppress_speech_formants=False`), preserves full natural midrange clarity so non-verbal
    character giggles/reactions sound crisp and warm when ducked at `-10 dB` under the Narrator.
    Normalizes gently to `-14.0 dBFS` RMS (matching active voice reference) and pads trailing silence
    to exact scene duration with clean 60ms fade-in / 250ms fade-out.
    """
    if not raw_video_path.exists():
        return None
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    dur = max(1.0, float(target_duration_sec))
    exact_samples = int(round(dur * SAMPLE_RATE))
    output_foley_wav.parent.mkdir(parents=True, exist_ok=True)

    # Probe if raw video contains an audio stream & measure its actual source duration
    probe = subprocess.run(
        [ffmpeg_exe, "-i", str(raw_video_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    stderr_txt = probe.stderr or ""
    if "Audio:" not in stderr_txt:
        return None

    import re as _re
    src_dur = dur
    m_dur = _re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr_txt)
    if m_dur:
        src_dur = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
    avail_src = max(0.5, src_dur - max(0.0, float(start_offset_sec)))
    if source_slice_sec and source_slice_sec > 0.4:
        avail_src = min(avail_src, float(source_slice_sec))
    play_dur = max(0.5, min(dur, avail_src))
    fade_out_d = min(0.28, play_dur * 0.25)
    fade_out_st = max(0.05, play_dur - fade_out_d)

    notch_eq = (
        "equalizer=f=350:width_type=q:w=0.9:g=-7,"
        "equalizer=f=1200:width_type=q:w=0.8:g=-9,"
        "equalizer=f=2600:width_type=q:w=1.0:g=-7,"
        if suppress_speech_formants
        else ""
    )
    af_chain = (
        f"highpass=f=55,"
        f"{notch_eq}"
        f"afade=t=in:st=0:d=0.06,"
        f"afade=t=out:st={fade_out_st:.3f}:d={fade_out_d:.3f},"
        f"apad=whole_dur={dur:.4f}"
    )
    in_seek_args: List[str] = ["-ss", f"{float(start_offset_sec):.4f}"] if start_offset_sec > 0.01 else []
    in_read_dur = min(dur, avail_src) if source_slice_sec else dur
    try:
        subprocess.run(
            [
                ffmpeg_exe, "-y",
                *in_seek_args,
                "-i", str(raw_video_path),
                "-vn",
                "-t", f"{in_read_dur:.4f}",
                "-af", af_chain,
                "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le",
                str(output_foley_wav),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        rms = _compute_wav_rms(output_foley_wav)
        if rms > 100.0:
            # Normalize native reaction/Foley to -14.0 dBFS RMS (matching voice ref) so -10 dB ducking is a true -10 dB!
            with wave.open(str(output_foley_wav), "rb") as wf:
                raw = wf.readframes(wf.getnframes())
            n = len(raw) // 2
            samples = list(struct.unpack(f"<{n}h", raw[: n * 2]))
            if len(samples) < exact_samples:
                samples.extend([0] * (exact_samples - len(samples)))
            else:
                samples = samples[:exact_samples]
            peak = max((abs(s) for s in samples), default=1)
            target_rms = 32767.0 * math.pow(10.0, -14.0 / 20.0)
            gain = min(5.0, max(0.22, target_rms / rms), 26000.0 / float(max(1, peak)))
            out_b = bytearray(exact_samples * 2)
            for i, s in enumerate(samples):
                struct.pack_into("<h", out_b, i * 2, int(max(-32767, min(32767, s * gain))))
            with wave.open(str(output_foley_wav), "wb") as wf_o:
                wf_o.setnchannels(1)
                wf_o.setsampwidth(2)
                wf_o.setframerate(SAMPLE_RATE)
                wf_o.writeframes(out_b)
            return output_foley_wav
        output_foley_wav.unlink(missing_ok=True)
    except Exception as exc:
        logger.debug("Native video Foley extraction skipped (%s)", exc)
        output_foley_wav.unlink(missing_ok=True)
    return None


def extract_native_lipsync_dialogue_wav(
    raw_video_path: Path,
    output_voice_wav: Path,
) -> Tuple[Optional[Path], float]:
    """
    Extracts full-bandwidth, un-notched native lip-synced character dialogue + in-scene ambience
    directly from a Google Flow `Omni 1.2 Flash` MP4 clip at its EXACT native duration (1.000x speed)
    so character mouth movements remain 100% frame-accurate with zero duplicate TTS voiceover.
    Returns `(output_voice_wav, exact_clip_duration_sec)` if active audio is present, else `(None, 0.0)`.
    """
    if not raw_video_path.exists():
        return None, 0.0
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    probe = subprocess.run(
        [ffmpeg_exe, "-i", str(raw_video_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    stderr_txt = probe.stderr or ""
    if "Audio:" not in stderr_txt:
        return None, 0.0

    import re as _re
    src_dur = 0.0
    m_dur = _re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr_txt)
    if m_dur:
        src_dur = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
    if src_dur < 1.0:
        return None, 0.0

    output_voice_wav.parent.mkdir(parents=True, exist_ok=True)
    fade_out_st = max(0.05, src_dur - 0.06)
    af_chain = (
        f"highpass=f=65,"
        f"equalizer=f=3100:width_type=q:w=1.1:g=1.6,"
        f"acompressor=threshold=-19dB:ratio=2.1:attack=10:release=110,"
        f"afade=t=in:st=0:d=0.025,"
        f"afade=t=out:st={fade_out_st:.4f}:d=0.055"
    )
    try:
        subprocess.run(
            [
                ffmpeg_exe, "-y",
                "-i", str(raw_video_path),
                "-vn",
                "-af", af_chain,
                "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le",
                str(output_voice_wav),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        rms = _compute_wav_rms(output_voice_wav)
        if rms > 120.0:
            with wave.open(str(output_voice_wav), "rb") as wf:
                n_frames_w = wf.getnframes()
                raw = wf.readframes(n_frames_w)
            n = len(raw) // 2
            if n < SAMPLE_RATE:
                output_voice_wav.unlink(missing_ok=True)
                return None, 0.0
            samples = list(struct.unpack(f"<{n}h", raw[: n * 2]))
            active_s = [abs(s) for s in samples if abs(s) > 350]
            eff_rms = (
                math.sqrt(sum(s * s for s in active_s) / float(len(active_s)))
                if len(active_s) > int(0.15 * SAMPLE_RATE)
                else rms
            )
            peak = max((abs(s) for s in samples), default=1)
            target_rms = 32767.0 * math.pow(10.0, -13.5 / 20.0)
            gain = min(5.5, max(0.25, target_rms / max(1.0, eff_rms)), 27500.0 / float(max(1, peak)))
            out_b = bytearray(n * 2)
            for i, s in enumerate(samples):
                struct.pack_into("<h", out_b, i * 2, int(max(-32767, min(32767, s * gain))))
            with wave.open(str(output_voice_wav), "wb") as wf_o:
                wf_o.setnchannels(1)
                wf_o.setsampwidth(2)
                wf_o.setframerate(SAMPLE_RATE)
                wf_o.writeframes(out_b)
            exact_dur = round(n / float(SAMPLE_RATE), 4)
            return output_voice_wav, exact_dur
        output_voice_wav.unlink(missing_ok=True)
    except Exception as exc:
        logger.debug("Native lip-sync dialogue extraction skipped (%s)", exc)
        output_voice_wav.unlink(missing_ok=True)
    return None, 0.0


def _one_pole_bandpass(noise: List[float], low_hz: float, high_hz: float, sr: int = SAMPLE_RATE) -> List[float]:
    """Simple, zero-dependency, warm analog-style bandpass filter for physical air/whoosh/thunder SFX."""
    # High-pass stage
    rc_hp = 1.0 / (2.0 * math.pi * max(20.0, low_hz))
    dt = 1.0 / float(sr)
    alpha_hp = rc_hp / (rc_hp + dt)
    hp_out = [0.0] * len(noise)
    prev_x = 0.0
    prev_y = 0.0
    for i, x in enumerate(noise):
        y = alpha_hp * (prev_y + x - prev_x)
        hp_out[i] = y
        prev_x = x
        prev_y = y

    # Low-pass stage
    rc_lp = 1.0 / (2.0 * math.pi * max(low_hz + 40.0, high_hz))
    alpha_lp = dt / (rc_lp + dt)
    out = [0.0] * len(noise)
    prev = 0.0
    for i, x in enumerate(hp_out):
        prev = prev + alpha_lp * (x - prev)
        out[i] = prev
    return out


def _add_arrow_release_whoosh(buf: List[float], start_sec: float, *, flaming: bool = False, rng: random.Random) -> None:
    """Physically modeled bowstring snap + air-cutting arrow whistle (optional flame trail)."""
    sr = SAMPLE_RATE
    s0 = int(start_sec * sr)
    # 1. Taut bowstring release twang (0.28s decaying low plucked harmonic)
    twang_len = int(0.28 * sr)
    for k in range(twang_len):
        idx = s0 + k
        if idx >= len(buf):
            break
        t = k / float(sr)
        env = math.exp(-t * 14.0) * min(1.0, t / 0.004)
        # Pitch drops slightly right after release like a real bowstring
        f0 = 115.0 + 45.0 * math.exp(-t * 28.0)
        sig = 0.65 * math.sin(2.0 * math.pi * f0 * t) + 0.35 * math.sin(2.0 * math.pi * f0 * 2.02 * t)
        buf[idx] += 0.55 * env * sig

    # 2. High-velocity arrow air-whistle whoosh (0.55s filtered turbulence with Doppler pitch sweep)
    whoosh_start = s0 + int(0.05 * sr)
    whoosh_len = int(0.60 * sr)
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(whoosh_len)]
    air = _one_pole_bandpass(raw_n, 420.0, 2600.0, sr)
    for k in range(whoosh_len):
        idx = whoosh_start + k
        if idx >= len(buf):
            break
        p = k / float(max(1, whoosh_len))
        # Fast sharp attack peaking at 25%, graceful aerodynamic tail
        env = (p / 0.22) if p < 0.22 else math.exp(-(p - 0.22) * 5.2)
        whistle = 0.14 * math.sin(2.0 * math.pi * (920.0 - 460.0 * p) * (k / float(sr)))
        buf[idx] += env * (1.35 * air[k] + whistle)

    # 3. Optional flaming arrow trail (warm crackle & roar)
    if flaming:
        fire_len = int(1.10 * sr)
        raw_f = [rng.uniform(-1.0, 1.0) for _ in range(fire_len)]
        roar = _one_pole_bandpass(raw_f, 160.0, 850.0, sr)
        for k in range(fire_len):
            idx = whoosh_start + k
            if idx >= len(buf):
                break
            p = k / float(max(1, fire_len))
            env = math.sin(math.pi * min(1.0, p)) * math.exp(-p * 1.4)
            pop = (rng.uniform(-0.7, 0.7) if rng.random() < 0.008 else 0.0)
            buf[idx] += env * (0.70 * roar[k] + 0.35 * pop)


def _add_revolving_chakra_vortex(buf: List[float], duration_sec: float, *, rng: random.Random) -> None:
    """Revolving metallic cosmic disc / Sudarshan Chakra resonant Doppler hum + wind vortex."""
    sr = SAMPLE_RATE
    n = len(buf)
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    wind = _one_pole_bandpass(raw_n, 280.0, 1650.0, sr)
    for i in range(n):
        t = i / float(sr)
        p = t / max(0.5, duration_sec)
        # Smooth swell in, sustained majestic spin, gentle fade out
        macro_env = min(1.0, t / 0.6) * min(1.0, max(0.0, (duration_sec - t) / 0.7))
        # Rotational Doppler LFO accelerating subtly (4.5 Hz -> 7.5 Hz spin rate)
        spin_hz = 4.5 + 2.8 * math.sin(math.pi * p)
        doppler = 0.62 + 0.38 * math.sin(2.0 * math.pi * spin_hz * t)
        # Warm metallic bronze/gold resonant harmonics (in-harmonic cosmic sheen)
        f_base = 148.0 + 18.0 * math.sin(2.0 * math.pi * 0.35 * t)
        hum = (
            0.46 * math.sin(2.0 * math.pi * f_base * t)
            + 0.28 * math.sin(2.0 * math.pi * (f_base * 1.502) * t)
            + 0.16 * math.sin(2.0 * math.pi * (f_base * 2.74) * t)
            + 0.10 * math.sin(2.0 * math.pi * (f_base * 4.08) * t)
        )
        vortex = 0.85 * wind[i] * (0.55 + 0.45 * doppler)
        buf[i] += 0.48 * macro_env * (hum * doppler + vortex)


def _add_thunder_or_war_impact(buf: List[float], start_sec: float, *, rng: random.Random) -> None:
    """Deep rolling cinematic thunder / epic battle-drum sub-bass rumble."""
    sr = SAMPLE_RATE
    s0 = int(start_sec * sr)
    length = min(len(buf) - s0, int(3.2 * sr))
    if length <= 0:
        return
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(length)]
    rumble = _one_pole_bandpass(raw_n, 38.0, 195.0, sr)
    for k in range(length):
        idx = s0 + k
        t = k / float(sr)
        env = min(1.0, t / 0.04) * math.exp(-t * 1.15)
        sub = 0.45 * math.sin(2.0 * math.pi * (56.0 - 18.0 * min(1.0, t)) * t) * math.exp(-t * 3.8)
        buf[idx] += env * (1.85 * rumble[k] + sub)


def _add_sacred_temple_resonance(buf: List[float], duration_sec: float, *, rng: random.Random) -> None:
    """Warm deep resonant temple bronze bell + soft distant conch/shankh breath (zero cartoon ting)."""
    sr = SAMPLE_RATE
    n = len(buf)
    # Deep warm bronze bell struck softly at 0.35s (low fundamental 196Hz + warm fifth)
    s0 = int(0.35 * sr)
    bell_len = min(n - s0, int(4.5 * sr))
    for k in range(max(0, bell_len)):
        idx = s0 + k
        t = k / float(sr)
        env = min(1.0, t / 0.015) * math.exp(-t * 0.95)
        bell = (
            0.55 * math.sin(2.0 * math.pi * 196.0 * t)
            + 0.25 * math.sin(2.0 * math.pi * 293.66 * t) * math.exp(-t * 0.5)
            + 0.12 * math.sin(2.0 * math.pi * 392.0 * t) * math.exp(-t * 1.2)
        )
        buf[idx] += 0.32 * env * bell

    # Soft airy sacred breath / distant shankh swell in the middle
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    air = _one_pole_bandpass(raw_n, 260.0, 700.0, sr)
    for i in range(n):
        t = i / float(sr)
        env = math.sin(math.pi * min(1.0, t / max(0.5, duration_sec))) ** 2
        drone = 0.30 * math.sin(2.0 * math.pi * 261.63 * t) + 0.15 * math.sin(2.0 * math.pi * 523.25 * t)
        buf[i] += 0.22 * env * (drone + 0.45 * air[i])


def _add_fire_crackle_bed(buf: List[float], duration_sec: float, *, rng: random.Random) -> None:
    """Warm organic flames & crackling embers."""
    sr = SAMPLE_RATE
    n = len(buf)
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    roar = _one_pole_bandpass(raw_n, 85.0, 460.0, sr)
    for i in range(n):
        t = i / float(sr)
        env = min(1.0, t / 0.3) * min(1.0, max(0.0, (duration_sec - t) / 0.35))
        crackle = (rng.uniform(-0.85, 0.85) if rng.random() < 0.004 else 0.0)
        buf[i] += 0.45 * env * (roar[i] + 0.50 * crackle)


def _add_rain_wind_ambience(buf: List[float], duration_sec: float, *, rng: random.Random) -> None:
    """Smooth natural rainfall & atmospheric wind texture."""
    sr = SAMPLE_RATE
    n = len(buf)
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    rain = _one_pole_bandpass(raw_n, 380.0, 3400.0, sr)
    for i in range(n):
        t = i / float(sr)
        env = min(1.0, t / 0.4) * min(1.0, max(0.0, (duration_sec - t) / 0.4))
        gust = 0.72 + 0.28 * math.sin(2.0 * math.pi * 0.22 * t)
        buf[i] += 0.32 * env * gust * rain[i]


def _add_tech_drive_pulse(buf: List[float], duration_sec: float, *, rng: random.Random) -> None:
    """Sleek modern low-end electric drive / sci-fi ambient turbine hum."""
    sr = SAMPLE_RATE
    n = len(buf)
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    air = _one_pole_bandpass(raw_n, 120.0, 900.0, sr)
    for i in range(n):
        t = i / float(sr)
        env = min(1.0, t / 0.4) * min(1.0, max(0.0, (duration_sec - t) / 0.4))
        sweep = 72.0 + 18.0 * math.sin(2.0 * math.pi * 0.3 * t)
        hum = 0.50 * math.sin(2.0 * math.pi * sweep * t) + 0.22 * math.sin(2.0 * math.pi * (sweep * 2.0) * t)
        buf[i] += 0.34 * env * (hum + 0.55 * air[i])


def _add_cinema_riser_and_sub_drop(buf: List[float], hit_sec: float, *, rng: random.Random) -> None:
    """Hollywood reverse-air tension riser feeding into a deep punchy sub-bass boom drop."""
    sr = SAMPLE_RATE
    hit_i = max(int(0.08 * sr), min(len(buf) - 1, int(hit_sec * sr)))
    # 1. Reverse air tension riser leading into hit_sec (up to 1.1s)
    rise_len = min(hit_i, int(1.05 * sr))
    if rise_len > int(0.15 * sr):
        raw_r = [rng.uniform(-1.0, 1.0) for _ in range(rise_len)]
        band_r = _one_pole_bandpass(raw_r, 650.0, 5200.0, sr)
        start_r = hit_i - rise_len
        for k in range(rise_len):
            p = k / float(rise_len)
            env = (p ** 2.4) * 0.55
            shimmer = 0.16 * math.sin(2.0 * math.pi * (240.0 + 620.0 * (p ** 2)) * (k / float(sr)))
            buf[start_r + k] += env * (band_r[k] * 1.4 + shimmer)

    # 2. Deep cinematic sub-bass drop (82Hz -> 34Hz pitch dive + warm transient click)
    drop_len = min(len(buf) - hit_i, int(1.65 * sr))
    for k in range(max(0, drop_len)):
        t = k / float(sr)
        env = min(1.0, t / 0.012) * math.exp(-t * 2.2)
        f_inst = 36.0 + 48.0 * math.exp(-t * 7.5)
        sub = 0.72 * math.sin(2.0 * math.pi * f_inst * t) + 0.28 * math.sin(2.0 * math.pi * (f_inst * 2.0) * t)
        buf[hit_i + k] += 0.68 * env * sub


def _add_helicopter_rotor_thump(buf: List[float], duration_sec: float, *, rng: random.Random) -> None:
    """Authentic Huey helicopter twin-blade low-frequency thump + distant turbine air."""
    sr = SAMPLE_RATE
    n = len(buf)
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    air_wash = _one_pole_bandpass(raw_n, 110.0, 1450.0, sr)
    blade_hz = 11.5  # Classic Huey twin-blade slap cadence
    for i in range(n):
        t = i / float(sr)
        macro = min(1.0, t / 0.6) * min(1.0, max(0.0, (duration_sec - t) / 0.6))
        # Sharp aerodynamic slap envelope each blade pass
        phase = (t * blade_hz) % 1.0
        slap = math.exp(-phase * 7.5)
        thump = math.sin(2.0 * math.pi * 64.0 * t) * slap
        turbine = 0.08 * math.sin(2.0 * math.pi * 410.0 * t)
        buf[i] += 0.42 * macro * (0.75 * thump + 0.65 * air_wash[i] * (0.45 + 0.55 * slap) + turbine)


def _add_teletype_radio_intel(buf: List[float], duration_sec: float, *, rng: random.Random) -> None:
    """Documentary classified teletype / typewriter clicks & subtle warm radio static."""
    sr = SAMPLE_RATE
    n = len(buf)
    # Soft bandpassed radio carrier hiss bed
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    hiss = _one_pole_bandpass(raw_n, 900.0, 3800.0, sr)
    for i in range(n):
        t = i / float(sr)
        env = min(1.0, t / 0.25) * min(1.0, max(0.0, (duration_sec - t) / 0.35))
        buf[i] += 0.14 * env * hiss[i]
    # Crisp rhythmic teletype key bursts in the opening 2.4s
    burst_end = min(duration_sec - 0.5, 2.6)
    t_cur = 0.25
    while t_cur < burst_end:
        s0 = int(t_cur * sr)
        click_len = min(n - s0, int(0.018 * sr))
        for k in range(max(0, click_len)):
            tk = k / float(sr)
            env = math.exp(-tk * 220.0)
            click = (math.sin(2.0 * math.pi * 2450.0 * tk) + 0.6 * math.sin(2.0 * math.pi * 4200.0 * tk))
            buf[s0 + k] += 0.30 * env * click
        t_cur += rng.uniform(0.065, 0.14)


def _add_ticking_suspense_clock(buf: List[float], duration_sec: float, *, rng: random.Random) -> None:
    """Dunkirk / Hans-Zimmer style crisp high-treble suspense clock tick (every 0.5s)."""
    del rng
    sr = SAMPLE_RATE
    n = len(buf)
    step_s = 0.5
    t_cur = 0.5
    tick_idx = 0
    while t_cur < duration_sec - 0.3:
        s0 = int(t_cur * sr)
        t_len = min(n - s0, int(0.032 * sr))
        f_hi = 3600.0 if (tick_idx % 2 == 0) else 2950.0
        for k in range(max(0, t_len)):
            tk = k / float(sr)
            env = math.exp(-tk * 145.0)
            sig = 0.65 * math.sin(2.0 * math.pi * f_hi * tk) + 0.35 * math.sin(2.0 * math.pi * (f_hi * 1.62) * tk)
            buf[s0 + k] += 0.28 * env * sig
        t_cur += step_s
        tick_idx += 1


def _add_crowd_street_ambience(buf: List[float], duration_sec: float, *, rng: random.Random) -> None:
    """Textured outdoor historic city / crowd murmur & distant march cadence."""
    sr = SAMPLE_RATE
    n = len(buf)
    raw_n = [rng.uniform(-1.0, 1.0) for _ in range(n)]
    murmur = _one_pole_bandpass(raw_n, 180.0, 1250.0, sr)
    for i in range(n):
        t = i / float(sr)
        env = min(1.0, t / 0.45) * min(1.0, max(0.0, (duration_sec - t) / 0.45))
        swell = 0.70 + 0.30 * math.sin(2.0 * math.pi * 0.31 * t)
        buf[i] += 0.30 * env * swell * murmur[i]


def _add_reference_channel_sfx_layer(
    buf: List[float],
    dur: float,
    profile: str,
    *,
    rng: random.Random,
) -> bool:
    """Adds subtle signature UI / editorial motion-graphics SFX modeled on reference YouTube channels."""
    p = (profile or "").strip().lower()
    n_total = len(buf)
    if p not in ("tech_ui", "finance_editorial", "science_lab", "geo_documentary") or n_total < SAMPLE_RATE:
        return False

    if p == "tech_ui":
        # Fireship / ByteByteGo: crisp data-packet pops & UI node lock clicks
        for beat_t in (0.18, min(dur - 0.4, dur * 0.36), min(dur - 0.3, dur * 0.68)):
            idx0 = int(max(0.0, beat_t) * SAMPLE_RATE)
            span = min(int(0.09 * SAMPLE_RATE), n_total - idx0)
            f0 = rng.choice((880.0, 1046.5, 1318.5))
            for j in range(max(0, span)):
                t = j / float(SAMPLE_RATE)
                env = math.exp(-t * 48.0)
                buf[idx0 + j] += 0.28 * env * math.sin(2.0 * math.pi * (f0 + 420.0 * t) * t)
        return True

    if p == "finance_editorial":
        # Plain Bagel / Whiteboard Finance: soft chart-tick markers & clean milestone bell
        for beat_t in (0.22, min(dur - 0.45, dur * 0.52)):
            idx0 = int(max(0.0, beat_t) * SAMPLE_RATE)
            span = min(int(0.32 * SAMPLE_RATE), n_total - idx0)
            f0 = 587.33 if beat_t < 1.0 else 880.0
            for j in range(max(0, span)):
                t = j / float(SAMPLE_RATE)
                env = math.sin(min(1.0, t / 0.012) * math.pi * 0.5) * math.exp(-t * 9.5)
                buf[idx0 + j] += 0.22 * env * (0.72 * math.sin(2.0 * math.pi * f0 * t) + 0.28 * math.sin(2.0 * math.pi * f0 * 2.0 * t))
        return True

    if p == "science_lab":
        # 3Blue1Brown / Veritasium: gentle harmonic bloom + clean tactile snap
        idx0 = int(min(0.24, dur * 0.1) * SAMPLE_RATE)
        span = min(int(0.55 * SAMPLE_RATE), n_total - idx0)
        for j in range(max(0, span)):
            t = j / float(SAMPLE_RATE)
            env = math.sin(min(1.0, t / 0.04) * math.pi * 0.5) * math.exp(-t * 4.8)
            buf[idx0 + j] += 0.24 * env * (
                0.55 * math.sin(2.0 * math.pi * 329.63 * t)
                + 0.30 * math.sin(2.0 * math.pi * 493.88 * t)
                + 0.15 * math.sin(2.0 * math.pi * 659.25 * t)
            )
        return True

    if p == "geo_documentary":
        # Wendover / PolyMatter: subtle map-zoom sweep & crisp dossier timeline ping
        idx0 = int(min(0.20, dur * 0.1) * SAMPLE_RATE)
        span = min(int(0.42 * SAMPLE_RATE), n_total - idx0)
        for j in range(max(0, span)):
            t = j / float(SAMPLE_RATE)
            frac = j / float(max(1, span))
            env = math.sin(math.pi * frac) * 0.24
            freq = 190.0 + 360.0 * frac
            buf[idx0 + j] += env * (0.7 * math.sin(2.0 * math.pi * freq * t) + 0.3 * rng.uniform(-0.35, 0.35))
        return True

    return False


def synthesize_scene_foley_fallback(
    output_foley_wav: Path,
    *,
    sfx_cue: str,
    visual_prompt: str,
    duration_sec: float,
    scene_index: int = 1,
    beat_phase: str = "",
    voiceover_text: str = "",
    sfx_profile: str = "auto",
) -> Optional[Path]:
    """
    Hybrid Real-Recorded CC0 + Physical Cinema Foley Engine:
    1. Automatically matches the scene's visual environment & action (`detect_scene_sfx_cues`):
       - Open-ground / battlefield / storm / ruins / exterior -> REAL field-recorded howling wind
         (`howling_wind` + `wind_gusts` cached in `storage/sfx_cache/`) with smooth physical wind fallback!
       - Combat / mace / sword / duel / battle -> REAL recorded `weapon_clash` + `war_drums` + heavy bronze impact!
       - Thunder / lightning / shockwave / climax -> REAL recorded `thunderclap` / `thunderstorm`!
       - Fire / embers / torches -> REAL recorded `forge_fire`!
       - Horror / haunted / supernatural -> REAL recorded `horror_creak` + howling wind + dread heartbeat!
       - Temple / sacred / divine -> REAL recorded `temple_gong` + subtle sacred ambience!
       - Gravel footsteps / earth movement -> REAL recorded `gravel_footsteps`!
    2. Layers specialized documentary / editorial SFX (`tech_ui`, `finance_editorial`, `science_lab`,
       `geo_documentary`, helicopter, teletype, ticking clock, arrow whoosh, Sudarshan chakra vortex).
    """
    text = f"{sfx_cue or ''} {visual_prompt or ''} {voiceover_text or ''}".lower()
    phase_low = (beat_phase or "").lower()
    dur = max(2.0, float(duration_sec))
    n_samples = int(round(dur * SAMPLE_RATE))
    buf = [0.0] * n_samples
    rng = random.Random(1009 + scene_index * 97)
    triggered = False
    detected_cues = detect_scene_sfx_cues(sfx_cue, visual_prompt, voiceover_text, beat_phase)

    if sfx_profile and sfx_profile != "auto":
        if _add_reference_channel_sfx_layer(buf, dur, sfx_profile, rng=rng):
            triggered = True

    # 1. Open-Ground Howling Wind & Battlefield Atmosphere (subtle atmospheric bed — never overpowering static!)
    if "open_ground_wind" in detected_cues:
        got_real_wind = _mix_real_sfx_into_buf(
            buf,
            "howling_wind",
            start_sec=0.0,
            duration_sec=dur,
            gain=0.14,
            loop_bed=True,
            gust_mod_hz=0.18,
            seed=scene_index * 31 + 7,
        )
        got_gusts = _mix_real_sfx_into_buf(
            buf,
            "wind_gusts",
            start_sec=0.0,
            duration_sec=dur,
            gain=0.09,
            loop_bed=True,
            gust_mod_hz=0.29,
            seed=scene_index * 53 + 11,
        )
        if not (got_real_wind or got_gusts):
            # Skip harsh synthetic white-noise wind fallback so narration stays crystal clear
            pass
        else:
            triggered = True

    # 2. Combat / Mace / Sword Weapon Clashes (REAL CC0 clash + heavy bronze impact body!)
    if "weapon_clash" in detected_cues:
        hit_times = [min(dur * 0.22, 1.8)]
        if dur >= 6.0:
            hit_times.append(min(dur * 0.56, dur - 1.8))
        if dur >= 10.0:
            hit_times.append(min(dur * 0.80, dur - 1.4))
        for h_i, ht in enumerate(hit_times):
            _mix_real_sfx_into_buf(buf, "weapon_clash", start_sec=ht, duration_sec=2.0, gain=0.68 if h_i == 0 else 0.58)
            _add_heavy_mace_or_steel_clash(buf, ht + 0.02, rng=rng)
        triggered = True

    # 3. War Drums on Battlefield / Duel / Siege scenes
    if "war_drums" in detected_cues:
        if _mix_real_sfx_into_buf(buf, "war_drums", start_sec=0.0, duration_sec=dur, gain=0.34, loop_bed=True, seed=scene_index * 19):
            triggered = True

    # 4. Real Thunderclap / Storm Rumble
    if "thunder" in detected_cues:
        got_th = _mix_real_sfx_into_buf(buf, "thunderclap", start_sec=min(0.65, dur * 0.10), duration_sec=min(dur, 4.5), gain=0.64)
        if dur >= 7.5:
            _mix_real_sfx_into_buf(buf, "thunderstorm", start_sec=0.0, duration_sec=dur, gain=0.24, loop_bed=True, seed=scene_index * 13)
        if not got_th:
            _add_thunder_or_war_impact(buf, min(0.8, dur * 0.12), rng=rng)
        triggered = True

    # 5. Real Roaring Forge Fire & Embers (subtle background warmth only)
    if "fire" in detected_cues:
        got_fire = _mix_real_sfx_into_buf(buf, "forge_fire", start_sec=0.0, duration_sec=dur, gain=0.12, loop_bed=True, seed=scene_index * 23)
        if got_fire:
            triggered = True

    # 6. Horror & Supernatural Dread (REAL creaking door + howling wind + dread heartbeat)
    if "horror" in detected_cues:
        _mix_real_sfx_into_buf(buf, "horror_creak", start_sec=min(1.4, dur * 0.25), duration_sec=3.0, gain=0.58)
        if "open_ground_wind" not in detected_cues:
            if not _mix_real_sfx_into_buf(buf, "howling_wind", start_sec=0.0, duration_sec=dur, gain=0.36, loop_bed=True, gust_mod_hz=0.14, seed=scene_index * 41):
                _add_open_ground_howling_wind(buf, dur, rng=rng)
        _add_horror_dread_ambience(buf, dur, rng=rng)
        triggered = True

    # 7. Sacred Temple Gong & Resonance
    if "temple" in detected_cues:
        got_gong = _mix_real_sfx_into_buf(buf, "temple_gong", start_sec=0.35, duration_sec=min(dur, 6.0), gain=0.42)
        if not got_gong:
            _add_sacred_temple_resonance(buf, dur, rng=rng)
        triggered = True

    # 8. Gravel / Battlefield Earth Footsteps
    if "footsteps" in detected_cues:
        if _mix_real_sfx_into_buf(buf, "gravel_footsteps", start_sec=min(0.4, dur * 0.08), duration_sec=min(dur, 4.5), gain=0.32):
            triggered = True

    # Beat-synced Hollywood cinema impact on Hook, Climax, or Micro-Retention shifts
    if scene_index == 1 or any(tok in phase_low for tok in ("hook", "climax", "retention")):
        hit_at = 0.14 if scene_index == 1 else min(1.15, dur * 0.18)
        _add_cinema_riser_and_sub_drop(buf, hit_at, rng=rng)
        triggered = True

    if any(k in text for k in ("helicopter", "huey", "chopper", "evacuat", "airlift")):
        _add_helicopter_rotor_thump(buf, dur, rng=rng)
        triggered = True

    if any(k in text for k in ("embassy", "radio", "classified", "telegram", "cable", "document", "report", "intel", "press", "newspaper", "president", "officer", "diplomat", "briefing")):
        _add_teletype_radio_intel(buf, dur, rng=rng)
        triggered = True

    if any(k in text for k in ("secret", "countdown", "panic", "trapped", "crisis", "warning", "escape", "betray", "tension", "shock", "clock", "hours", "deadline")):
        _add_ticking_suspense_clock(buf, dur, rng=rng)
        triggered = True

    if any(k in text for k in ("crowd", "protest", "saigon", "street", "refugee", "march", "troops", "people", "city", "town")):
        _add_crowd_street_ambience(buf, dur, rng=rng)
        triggered = True

    if any(k in text for k in ("arrow", "bowstring", "bow ", "baana", "teer", "barbarik", "archery")):
        flaming = any(k in text for k in ("flam", "fire", "glow", "burn", "spark", "agni"))
        _add_arrow_release_whoosh(buf, min(1.1, dur * 0.18), flaming=flaming, rng=rng)
        if dur >= 6.5 and any(k in text for k in ("three", "3 ", "arrows", "volley", "barrage", "pierc")):
            _add_arrow_release_whoosh(buf, min(3.4, dur * 0.48), flaming=flaming, rng=rng)
            _add_arrow_release_whoosh(buf, min(5.4, dur * 0.72), flaming=flaming, rng=rng)
        triggered = True

    if any(k in text for k in ("chakra", "sudarshan", "revolving", "spinning disc", "vortex", "cosmic spin", "whirling", "portal", "halo")):
        _add_revolving_chakra_vortex(buf, dur, rng=rng)
        triggered = True

    if "rain" in text or any(k in text for k in ("wet asphalt", "monsoon", "ocean", "river", "waterfall")):
        # Avoid broadband synthetic white-noise static on water/rain cues; keep subtle atmospheric clarity
        pass

    if not triggered and any(k in text for k in ("lidar", "autonomous", "highway", "engine", "rocket", "spacecraft", "server", "quantum", "laser", "mirror", "lens", "optics", "atom", "formula", "physics")):
        _add_tech_drive_pulse(buf, dur, rng=rng)
        triggered = True

    if not triggered:
        # Subtle transition sub-hit every 3rd scene so pacing stays engaging without noise clutter
        if scene_index % 3 == 1:
            _add_cinema_riser_and_sub_drop(buf, min(0.9, dur * 0.14), rng=rng)
            triggered = True
        else:
            return None

    # Cap peaks gently at 0.35 (-9 dBFS) without amplifying quiet ambient textures into loud hiss!
    peak = max((abs(x) for x in buf), default=0.0)
    if peak < 1e-4:
        return None
    target_peak = min(peak, 0.35)
    scale = (target_peak * 32767.0) / peak
    fade_n = min(n_samples // 4, int(0.06 * SAMPLE_RATE))

    out_bytes = bytearray(n_samples * 2)
    for i, s in enumerate(buf):
        env = 1.0
        if i < fade_n:
            env = i / float(max(1, fade_n))
        elif i > n_samples - fade_n:
            env = (n_samples - i) / float(max(1, fade_n))
        val = int(max(-32767, min(32767, s * scale * env)))
        struct.pack_into("<h", out_bytes, i * 2, val)

    output_foley_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_foley_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(out_bytes)
    return output_foley_wav


def _make_velvet_pink_noise(n: int, rng: np.random.Generator) -> np.ndarray:
    """Generates warm, broadcast-clean 1/f pink noise (zero harsh white-noise hiss)."""
    white = rng.normal(0.0, 1.0, n)
    # Cascaded multi-pole moving averages approximate smooth 1/f spectral roll-off without scipy dependency
    def _ma(x: np.ndarray, k: int) -> np.ndarray:
        if k <= 1:
            return x
        ker = np.ones(k, dtype=np.float64) / float(k)
        return np.convolve(x, ker, mode="same")

    pink = 0.45 * _ma(white, 3) + 0.35 * _ma(_ma(white, 9), 9) + 0.25 * _ma(_ma(white, 29), 29)
    std = float(np.std(pink))
    return pink / std if std > 1e-6 else pink


def _synth_event_waveform(sfx_name: str, sr: int, rng: np.random.Generator) -> np.ndarray:
    """
    Generates broadcast-grade, movie-trailer & pro-editor SFX waveforms (mono float64) modeled
    after crisp air whooshes, slow sub-whooshes, tactile mechanical clicks, glassy digital chirps,
    reverse swoop transitions, and warm exponential pitch-dive cinematic sub-booms / epic impacts.
    """
    name = (sfx_name or "pop").strip().lower()

    if name in ("switch_snap", "click", "snap", "typing", "key"):
        # Dual-transient tactile mechanical key/optical snap (4.2 kHz micro-click + 480->240 Hz woody cavity body)
        dur = 0.085
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        att = 1.0 - np.exp(-t / 0.0015)
        f_body = 240.0 + 260.0 * np.exp(-t / 0.016)
        ph_body = 2.0 * np.pi * np.cumsum(f_body) / sr
        body = np.sin(ph_body) * np.exp(-t / 0.026)
        click = (0.65 * np.sin(2.0 * np.pi * 4150.0 * t) + 0.35 * np.sin(2.0 * np.pi * 2450.0 * t)) * np.exp(-t / 0.0045)
        air = _make_velvet_pink_noise(t.size, rng) * np.exp(-t / 0.006) * 0.22
        return np.tanh(1.1 * att * (0.58 * body + 0.52 * click + air))

    if name in ("digital", "chirp", "ui_data", "spark_burst", "spark", "sparkle"):
        # Clean glassy band-limited FM micro-chirp cluster (zero harsh crackle!)
        dur = 0.22
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        out = np.zeros(t.size, dtype=np.float64)
        pitches = [1960.0, 2637.0, 2349.0, 3136.0]
        g_len = max(16, int(0.036 * sr))
        step = max(16, int(0.048 * sr))
        han = np.hanning(g_len)
        gt = np.arange(g_len, dtype=np.float64) / sr
        for idx_p, f0 in enumerate(pitches):
            pos = idx_p * step
            if pos + g_len <= t.size:
                grain = (0.72 * np.sin(2.0 * np.pi * f0 * gt) + 0.28 * np.sin(2.0 * np.pi * f0 * 1.5 * gt)) * han
                out[pos : pos + g_len] += grain * (0.88 ** idx_p)
        return 0.72 * out

    if name in ("power_bloom", "bloom", "reveal", "whoosh_slow", "slow_whoosh"):
        # Slow Cinematic Air Whoosh + Warm Chest Sub Swell (65 Hz -> 38 Hz) + Soft Shimmer
        dur = 1.05
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        u = t / dur
        pink = _make_velvet_pink_noise(t.size, rng)
        env_air = (np.sin(np.pi * (u ** 0.85)) ** 1.9)
        f_sub = 38.0 + 30.0 * np.exp(-u * 2.6)
        ph_sub = 2.0 * np.pi * np.cumsum(f_sub) / sr
        sub = 0.62 * np.sin(ph_sub) * (np.sin(np.pi * u) ** 1.4)
        pad = 0.22 * (np.sin(2.0 * np.pi * 293.66 * t) + 0.7 * np.sin(2.0 * np.pi * 440.0 * t)) * (np.sin(np.pi * u) ** 1.8)
        return np.tanh(1.05 * (0.48 * pink * env_air + sub + pad))

    if name in ("whoosh", "swish", "swoosh", "wipe", "cut_whoosh", "whip_whoosh"):
        # Fast-Cut Whip-Whoosh: asymmetrical airy pink-noise sweep (200 Hz -> 3.5 kHz -> 380 Hz) + warm sub nudge
        dur = 0.38
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        u = t / dur
        raw = rng.normal(0.0, 1.0, t.size)
        def _ma(x: np.ndarray, k: int) -> np.ndarray:
            return np.convolve(x, np.ones(k, dtype=np.float64) / float(k), mode="same")
        lo = _ma(_ma(raw, 28), 28)
        mid = _ma(_ma(raw, 9), 9) - lo
        hi = _ma(raw, 3) - _ma(_ma(raw, 9), 9)
        for band in (lo, mid, hi):
            s = float(np.std(band))
            if s > 1e-6:
                band /= s
        # Bell-shaped frequency sweep rising into apex at u=0.42 then sweeping down
        apex = np.sin(np.pi * (u ** 0.82))
        air = (0.55 * (1.0 - 0.65 * apex) * lo + 0.90 * apex * mid + 0.48 * (apex ** 1.8) * hi) * (apex ** 1.7)
        # Subtle warm chest body (95->48 Hz) so the cut feels tactile & cinematic
        f_b = 48.0 + 48.0 * np.exp(-u * 5.0)
        body = 0.28 * np.sin(2.0 * np.pi * np.cumsum(f_b) / sr) * (np.sin(np.pi * u) ** 1.6)
        return np.tanh(1.1 * (0.72 * air + body))

    if name in ("whoosh_long", "riser", "riser_hit", "transition"):
        # Smooth Reverse Swoop Riser -> Soft Cinematic Thud release
        dur = 0.82
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        u = t / dur
        pink = _make_velvet_pink_noise(t.size, rng)
        rise_env = (u ** 1.75) * np.exp(-np.maximum(0.0, u - 0.80) * 22.0)
        f_rise = 180.0 + 920.0 * (u ** 2.2)
        tone = 0.28 * np.sin(2.0 * np.pi * np.cumsum(f_rise) / sr) * rise_env
        # Soft sub-thud right at u=0.80
        dt_hit = np.maximum(0.0, t - 0.65)
        act_hit = (t >= 0.65).astype(np.float64)
        f_thud = 42.0 + 58.0 * np.exp(-dt_hit / 0.045)
        thud = act_hit * 0.65 * np.sin(2.0 * np.pi * np.cumsum(f_thud) / sr) * (1.0 - np.exp(-dt_hit / 0.005)) * np.exp(-dt_hit / 0.14)
        return np.tanh(1.15 * (0.62 * pink * rise_env + tone + thud))

    if name in ("stamp_slam", "stamp", "impact", "night_hit", "epic_impact", "deep_boom"):
        # Hollywood Trailer Sub-Impact Boom: exponential pitch dive (150->32 Hz) + crisp transient + velvet air tail!
        dur = 1.45 if name in ("epic_impact", "deep_boom") else 0.78
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        f_sub = 32.0 + 122.0 * np.exp(-t / 0.065)
        ph_sub = 2.0 * np.pi * np.cumsum(f_sub) / sr
        sub = 0.82 * np.sin(ph_sub) * (1.0 - np.exp(-t / 0.005)) * np.exp(-t / (0.68 if dur > 1.0 else 0.30))
        # Crisp micro-chirp punch transient (520->65 Hz in 15ms)
        f_tr = 65.0 + 455.0 * np.exp(-t / 0.012)
        transient = 0.34 * np.sin(2.0 * np.pi * np.cumsum(f_tr) / sr) * np.exp(-t / 0.024)
        # Warm velvet air/reverb tail (strictly smoothed pink noise, zero sizzle!)
        tail = 0.24 * _make_velvet_pink_noise(t.size, rng) * (1.0 - np.exp(-t / 0.003)) * np.exp(-t / (0.48 if dur > 1.0 else 0.22))
        return np.tanh(1.25 * (sub + transient + tail))

    if name == "clap":
        dur = 0.19
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        pink = _make_velvet_pink_noise(t.size, rng)
        env = np.exp(-t * 34.0) + 0.55 * np.exp(-np.maximum(0.0, t - 0.014) * 44.0) * (t >= 0.014)
        return 0.68 * pink * env

    if name in ("tick", "counter_tick"):
        # Clean tactile optical tick (no harsh digital ringing)
        dur = 0.055
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        att = 1.0 - np.exp(-t / 0.0015)
        env = att * np.exp(-t / 0.011)
        return env * (0.60 * np.sin(2.0 * np.pi * 1320.0 * t) + 0.40 * np.sin(2.0 * np.pi * 2640.0 * t))

    if name in ("chime", "ding", "day_chime", "aha"):
        dur = 0.56
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        att = 1.0 - np.exp(-t / 0.005)
        bell = (
            0.52 * np.sin(2.0 * np.pi * 880.0 * t) * np.exp(-t * 5.4)
            + 0.32 * np.sin(2.0 * np.pi * 1318.51 * t) * np.exp(-t * 6.8)
            + 0.20 * np.sin(2.0 * np.pi * 1760.0 * t) * np.exp(-t * 9.0)
        )
        return 0.80 * att * bell

    if name in ("hum_swell", "field_hum"):
        # Warm velvet ambient pad swell (zero electrical AC buzz!)
        dur = 0.72
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
        u = t / dur
        env = np.sin(np.pi * u) ** 1.65
        pad = 0.55 * np.sin(2.0 * np.pi * 196.0 * t) + 0.35 * np.sin(2.0 * np.pi * 293.66 * t)
        return 0.24 * env * pad

    # Default: crisp warm rounded UI `pop` / `bubble` / `card_pop`
    dur = 0.11
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False)
    u = t / dur
    freq = 210.0 + 430.0 * (1.0 - np.exp(-u * 6.5))
    phase = 2.0 * np.pi * np.cumsum(freq) / sr
    env = (1.0 - np.exp(-t / 0.003)) * np.exp(-t * 34.0)
    return 0.85 * env * np.sin(phase)


def synthesize_synced_events_foley(
    events_json_path: Path,
    output_foley_wav: Path,
    *,
    target_duration_sec: float,
    scene_index: int = 1,
) -> Optional[Path]:
    """
    Synthesizes sample-accurate (±1ms) animation-synced SFX directly from a Three.js /
    Motion Canvas `.events.json` sidecar emitted during rendering.

    Mirrors `normalize_scene_video`'s exact time-warp scaling (`setpts` stretch when the
    source clip is shorter than `target_duration_sec`, 1.0x when equal/longer) so every
    switch snap, spark burst, stamp slam, card pop, whoosh, chime & power bloom lands
    locked to its exact animation frame!
    """
    events_p = Path(events_json_path)
    if not events_p.exists() or events_p.stat().st_size < 16:
        return None
    try:
        payload: Dict[str, Any] = json.loads(events_p.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.debug("Could not parse SFX events manifest %s: %s", events_p, exc)
        return None

    raw_events = payload.get("sfx_events")
    if not isinstance(raw_events, list) or not raw_events:
        return None

    dur = max(1.0, float(target_duration_sec))
    src_dur = float(payload.get("duration_sec") or dur)

    # Mirror normalize_scene_video exact timing so audio stays frame-locked even after clip stretch!
    if src_dur > 0.4 and src_dur < dur - 0.08:
        raw_stretch = dur / src_dur
        time_scale = raw_stretch if raw_stretch <= 2.15 else max(1.0, min(2.0, dur / (2.0 * src_dur)))
    else:
        time_scale = 1.0

    n_samples = int(round(dur * SAMPLE_RATE))
    buf = np.zeros(n_samples, dtype=np.float64)
    rng = np.random.default_rng(7919 + int(scene_index) * 131)

    placed = 0
    for ev in raw_events:
        if not isinstance(ev, dict):
            continue
        try:
            t_src = float(ev.get("t", -1.0))
        except (TypeError, ValueError):
            continue
        if t_src < -0.02:
            continue
        t_out = max(0.0, t_src * time_scale)
        if t_out >= dur - 0.02:
            continue
        sfx_name = str(ev.get("sfx") or "pop").strip().lower()
        try:
            gain = max(0.10, min(1.35, float(ev.get("gain", 0.80))))
        except (TypeError, ValueError):
            gain = 0.80

        wave_arr = _synth_event_waveform(sfx_name, SAMPLE_RATE, rng)
        start_idx = int(round(t_out * SAMPLE_RATE))
        end_idx = min(n_samples, start_idx + wave_arr.size)
        if end_idx <= start_idx:
            continue
        buf[start_idx:end_idx] += gain * wave_arr[: end_idx - start_idx]
        placed += 1

    if placed == 0:
        return None

    peak = float(np.max(np.abs(buf)))
    if peak < 1e-4:
        return None

    # Gently cap loud transient peaks at 0.36 (-8.9 dBFS) — NEVER boost subtle low-gain cues up to full blast!
    if peak > 0.36:
        buf = np.tanh(buf / peak * 1.10)
        norm_peak = float(np.max(np.abs(buf)))
        if norm_peak > 1e-6:
            buf *= 0.36 / norm_peak

    # Crisp 20ms safety edge fades (never trims early cues beyond 20ms)
    fade_n = min(n_samples // 6, int(0.020 * SAMPLE_RATE))
    if fade_n > 1:
        ramp = np.linspace(0.0, 1.0, fade_n)
        buf[:fade_n] *= ramp
        buf[-fade_n:] *= ramp[::-1]

    pcm = np.clip(np.round(buf * 32767.0), -32767, 32767).astype("<i2")
    output_foley_wav = Path(output_foley_wav)
    output_foley_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_foley_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())
    return output_foley_wav

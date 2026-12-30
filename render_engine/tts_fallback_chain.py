"""
OMNI STUDIO — 5-Tier Per-Language Voiceover Fallback Engine (`render_engine/tts_fallback_chain.py`)
===================================================================================================
Implements the exact studio voiceover fallback sequence across ALL channels (primary narration AND
multi-language dubbing), with strict per-language capability routing:

  Tier 1: `gemini-3.8-flash-tts` (Chunk-Batched — combines consecutive scenes per request and splits
          via acoustic silence-valley dynamic programming; auto-falls back per-scene on ambiguous
          boundaries). Supports ALL 14 studio languages.
  Tier 2: Google Cloud TTS `Chirp 3: HD` (`[locale]-Chirp3-HD-[Voice]` via REST API with ADC or
          `GOOGLE_CLOUD_TTS_API_KEY`, guarded by a local 950k chars/month free-tier safety meter
          under `ZERO_GCP_MODE=true`). Supports ALL 14 studio languages (skips any locale rejected
          by Google only for that language).
  Tier 3: `Kokoro-82M` (Local CPU via cached `~/.flow-mcp/kokoro-engine-1.2.1`, $0 offline).
          Supports ENGLISH ONLY (`en`). All other languages skip straight to Tier 4.
  Tier 4: `Kyutai Pocket TTS` (Local CPU ONNX via `onnxruntime-node` + zero-shot voice cloning,
          $0 offline). Supports 6 languages (`en`, `fr`, `es`/`es-MX`, `pt-PT`/`pt-BR`, `it`, `de`).
          Indian languages (`hi`, `ta`, `te`, `bn`, `mr`, `kn`) skip straight to Tier 5.
  Tier 5: `Supertonic 3` (Local CPU ONNX via `Supertone/supertonic-3`, $0 offline).
          Supports 31 languages including `en`, `de`, `fr`, `es`, `it`, `pt`, and `hi`.
          Unsupported Indic languages (`ta`, `te`, `bn`, `mr`, `kn`) skip cleanly.

If a model does not support a specific language (or is unavailable/rate-limited), ONLY that
specific language falls back to the next eligible model in the chain. Edge-TTS, macOS `say`,
and synthetic PCM buzz fallbacks remain PERMANENTLY DISABLED — if all eligible tiers fail,
raises `VoiceModelUnavailableError` with full per-tier diagnostics.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.request
import wave
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import imageio_ffmpeg
import numpy as np
import requests
from google.auth.transport.requests import Request as GoogleAuthRequest

from backend.config import (
    OmniStudioConfig,
    VoiceModelUnavailableError,
    ZERO_GCP_MODE,
)

logger = logging.getLogger("omni_studio.tts_fallback_chain")

_REPO_ROOT = Path(__file__).resolve().parent.parent
_WORKERS_DIR = _REPO_ROOT / "threejs_studio"
_FLOW_MCP_HOME = Path.home() / ".flow-mcp"
_KOKORO_ENGINE_DIR = _FLOW_MCP_HOME / "kokoro-engine-1.2.1"
_KOKORO_MODELS_DIR = _FLOW_MCP_HOME / "models" / "kokoro"
_POCKET_MODELS_DIR = _FLOW_MCP_HOME / "models" / "pocket-tts-onnx"
_SUPERTONIC3_MODELS_DIR = _FLOW_MCP_HOME / "models" / "supertonic-3"
_VOICE_REFS_DIR = _REPO_ROOT / "storage" / "voice_refs"
_CHIRP3_USAGE_FILE = _REPO_ROOT / "storage" / "chirp3_monthly_usage.json"
_CHIRP3_USAGE_LOCK = threading.RLock()
_DOWNLOAD_LOCK = threading.RLock()

TTS_SR: int = 24000

# Canonical tier identifiers in exact priority order
TIER_GEMINI_BATCHED = "gemini_38_chunk_batched"
TIER_CHIRP3_HD = "cloud_tts_chirp3_hd"
TIER_KOKORO_82M = "kokoro_82m"
TIER_POCKET_TTS = "kyutai_pocket_tts"
TIER_SUPERTONIC_3 = "supertonic_3"

TTS_FALLBACK_ORDER: Tuple[str, ...] = (
    TIER_GEMINI_BATCHED,
    TIER_CHIRP3_HD,
    TIER_KOKORO_82M,
    TIER_POCKET_TTS,
    TIER_SUPERTONIC_3,
)

# ------------------------------------------------------------------------------
# Per-Language Capability & Voice Mapping Catalog
# ------------------------------------------------------------------------------
@dataclass(frozen=True)
class LanguageTTSCapability:
    locale: str                 # e.g. "en-US", "hi-IN", "es-MX", "ta-IN"
    base: str                   # e.g. "en", "hi", "es", "ta"
    chirp3_locales: Tuple[str, ...]
    kokoro_supported: bool
    pocket_bundle: Optional[str]
    supertonic_lang: Optional[str]


_SUPERTONIC3_31_LANGS = {
    "en", "ko", "ja", "ar", "bg", "cs", "da", "de", "el", "es", "et", "fi", "fr", "hi",
    "hr", "hu", "id", "it", "lt", "lv", "nl", "pl", "pt", "ro", "ru", "sk", "sl", "sv",
    "tr", "uk", "vi",
}

_LANGUAGE_CAPABILITIES: Dict[str, LanguageTTSCapability] = {
    "en-US": LanguageTTSCapability("en-US", "en", ("en-US",), True, "english_2026-04", "en"),
    "de-DE": LanguageTTSCapability("de-DE", "de", ("de-DE",), False, "german", "de"),
    "fr-FR": LanguageTTSCapability("fr-FR", "fr", ("fr-FR",), False, "french_24l", "fr"),
    "es-ES": LanguageTTSCapability("es-ES", "es", ("es-ES",), False, "spanish", "es"),
    "es-MX": LanguageTTSCapability("es-MX", "es", ("es-MX", "es-US"), False, "spanish", "es"),
    "it-IT": LanguageTTSCapability("it-IT", "it", ("it-IT",), False, "italian", "it"),
    "pt-PT": LanguageTTSCapability("pt-PT", "pt", ("pt-PT",), False, "portuguese", "pt"),
    "pt-BR": LanguageTTSCapability("pt-BR", "pt", ("pt-BR",), False, "portuguese", "pt"),
    "hi-IN": LanguageTTSCapability("hi-IN", "hi", ("hi-IN",), False, None, "hi"),
    "ta-IN": LanguageTTSCapability("ta-IN", "ta", ("ta-IN",), False, None, None),
    "te-IN": LanguageTTSCapability("te-IN", "te", ("te-IN",), False, None, None),
    "bn-IN": LanguageTTSCapability("bn-IN", "bn", ("bn-IN",), False, None, None),
    "mr-IN": LanguageTTSCapability("mr-IN", "mr", ("mr-IN",), False, None, None),
    "kn-IN": LanguageTTSCapability("kn-IN", "kn", ("kn-IN",), False, None, None),
}

_KOKORO_VOICE_MAP: Dict[str, str] = {
    "algenib": "am_fenrir",
    "fenrir": "am_fenrir",
    "charon": "am_michael",
    "orus": "am_adam",
    "alnilam": "am_onyx",
    "sadaltager": "am_onyx",
    "puck": "am_puck",
    "aoede": "af_heart",
    "kore": "af_bella",
    "leda": "af_nova",
    "zephyr": "af_sky",
}

_SUPERTONIC3_VOICE_MAP: Dict[str, str] = {
    "orus": "M1",
    "charon": "M2",
    "algenib": "M3",
    "alnilam": "M4",
    "fenrir": "M5",
    "sadaltager": "M5",
    "puck": "M3",
    "aoede": "F1",
    "kore": "F2",
    "leda": "F3",
    "zephyr": "F4",
}

_CHIRP3_VALID_VOICES = {
    "Algenib", "Alnilam", "Aoede", "Autonoe", "Callirrhoe", "Charon", "Despina",
    "Enceladus", "Erinome", "Fenrir", "Gacrux", "Iapetus", "Kore", "Laomedeia",
    "Leda", "Orus", "Puck", "Pulcherrima", "Rasalgethi", "Sadachbia", "Sadaltager",
    "Schedar", "Sulafat", "Umbriel", "Vindemiatrix", "Zephyr", "Zubenelgenubi",
}


def normalize_tts_language(language_hint: str) -> LanguageTTSCapability:
    """Normalizes any channel language tone, YouTube language code, or BCP-47 locale into exact tier capabilities."""
    raw = str(language_hint or "").strip()
    if raw in _LANGUAGE_CAPABILITIES:
        return _LANGUAGE_CAPABILITIES[raw]
    low = raw.lower()

    # Exact BCP-47 / short codes first
    alias_pairs = [
        (("hi-in", "hindi", "hinglish", "devanagari", "धर्म", "हिंदी", "हिन्दी"), "hi-IN"),
        (("ta-in", "tamil", "tanglish", "தமிழ்"), "ta-IN"),
        (("te-in", "telugu", "tenglish", "తెలుగు"), "te-IN"),
        (("bn-in", "bengali", "benglish", "বাংলা"), "bn-IN"),
        (("mr-in", "marathi", "मराठी"), "mr-IN"),
        (("kn-in", "kannada", "kanglish", "ಕನ್ನಡ"), "kn-IN"),
        (("de-de", "german", "deutsch"), "de-DE"),
        (("fr-fr", "french", "français", "francais"), "fr-FR"),
        (("es-mx", "es-419", "latam", "latino", "mexico"), "es-MX"),
        (("es-es", "spanish", "español", "espanol"), "es-ES"),
        (("it-it", "italian", "italiano"), "it-IT"),
        (("pt-br", "brazil", "brasileiro"), "pt-BR"),
        (("pt-pt", "portuguese", "português", "portugues"), "pt-PT"),
        (("en-us", "en-gb", "english"), "en-US"),
    ]
    short_exact = {
        "en": "en-US", "de": "de-DE", "fr": "fr-FR", "es": "es-ES", "es-419": "es-MX",
        "it": "it-IT", "pt": "pt-PT", "pt-pt": "pt-PT", "pt-br": "pt-BR",
        "hi": "hi-IN", "ta": "ta-IN", "te": "te-IN", "bn": "bn-IN", "mr": "mr-IN", "kn": "kn-IN",
    }
    if low in short_exact:
        return _LANGUAGE_CAPABILITIES[short_exact[low]]
    for tokens, loc in alias_pairs:
        if any(tok in low for tok in tokens):
            return _LANGUAGE_CAPABILITIES[loc]

    # Generic fallback for any other Supertonic 31-language ISO code (e.g. "ja", "ko", "nl")
    base = re.split(r"[-_\s]", low)[0] if low else "en"
    if base in _SUPERTONIC3_31_LANGS:
        return LanguageTTSCapability(
            locale=raw or f"{base}",
            base=base,
            chirp3_locales=(raw,) if "-" in raw else (),
            kokoro_supported=(base == "en"),
            pocket_bundle=None,
            supertonic_lang=base,
        )
    return _LANGUAGE_CAPABILITIES["en-US"]


def get_eligible_tiers_for_language(language_hint: str) -> List[str]:
    """Returns the ordered subset of the 5 fallback tiers that natively support `language_hint`."""
    cap = normalize_tts_language(language_hint)
    tiers: List[str] = [TIER_GEMINI_BATCHED]
    if cap.chirp3_locales:
        tiers.append(TIER_CHIRP3_HD)
    if cap.kokoro_supported:
        tiers.append(TIER_KOKORO_82M)
    if cap.pocket_bundle:
        tiers.append(TIER_POCKET_TTS)
    if cap.supertonic_lang:
        tiers.append(TIER_SUPERTONIC_3)
    return tiers


def _find_node_binary() -> Optional[str]:
    for cand in (
        str(Path.home() / ".local" / "node" / "bin" / "node"),
        shutil.which("node") or "",
        "/opt/homebrew/bin/node",
        "/usr/local/bin/node",
    ):
        if cand and Path(cand).exists():
            return cand
    return None


def _convert_to_wav24k_mono(src: Path, dst: Path) -> Path:
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ffmpeg_exe, "-y", "-i", str(src), "-ar", str(TTS_SR), "-ac", "1", "-c:a", "pcm_s16le", str(dst)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return dst


def _read_wav_int16(wav_path: Path) -> Tuple[np.ndarray, int]:
    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate() or TTS_SR
        ch = wf.getnchannels()
        raw = wf.readframes(wf.getnframes())
    arr = np.frombuffer(raw, dtype="<i2")
    if ch > 1:
        arr = arr.reshape(-1, ch).mean(axis=1).astype("<i2")
    return arr, sr


def _write_wav_int16(wav_path: Path, samples: np.ndarray, sr: int = TTS_SR) -> float:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.asarray(samples, dtype="<i2")
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return round(pcm.size / float(sr), 3)


def _trim_pcm_edges(samples: np.ndarray, sr: int = TTS_SR, lead_sec: float = 0.06, tail_sec: float = 0.14) -> np.ndarray:
    if samples.size < int(0.15 * sr):
        return samples
    abs_s = np.abs(samples)
    active = np.flatnonzero(abs_s >= 220)
    if active.size == 0:
        return samples
    s0 = max(0, int(active[0]) - int(lead_sec * sr))
    s1 = min(samples.size, int(active[-1]) + int(tail_sec * sr))
    return samples[s0:s1]


def _normalize_pcm_broadcast(samples: np.ndarray, target_dbfs: float = -17.0) -> np.ndarray:
    """Normalizes quiet ONNX voices (e.g. Pocket TTS at -30 dBFS) cleanly to consistent broadcast loudness."""
    if samples.size < 400:
        return samples
    arr = samples.astype(np.float32) / 32768.0
    arr -= float(np.mean(arr))
    active = arr[np.abs(arr) > 0.008]
    if active.size < 200:
        return samples
    rms = float(np.sqrt(np.mean(active * active)))
    if rms < 1e-5:
        return samples
    target_rms = float(10.0 ** (target_dbfs / 20.0))
    gain = min(8.0, max(0.5, target_rms / rms))
    scaled = arr * gain
    peak = float(np.max(np.abs(scaled)))
    if peak > 0.92:
        scaled = np.tanh(scaled / peak * 1.15) * 0.90
    return np.clip(np.round(scaled * 32767.0), -32767, 32767).astype("<i2")


def _download_file(url: str, dst: Path, timeout: int = 180) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    with requests.get(url, stream=True, timeout=timeout) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=1024 * 512):
                if chunk:
                    fh.write(chunk)
    tmp.replace(dst)
    return dst


# ==============================================================================
# TIER 1: CHUNK-BATCHED GEMINI 3.8 FLASH TTS + SILENCE-VALLEY SPLITTER
# ==============================================================================
def split_batched_wav_into_scenes(
    batched_wav_path: Path,
    scene_texts: Sequence[str],
    output_paths: Sequence[Path],
    *,
    sr: int = TTS_SR,
) -> Optional[List[float]]:
    """
    Splits one chunk-batched Gemini 3.8 Flash TTS WAV containing `N` scenes joined by
    `<long pause>` into `N` individual scene WAVs using dynamic-programming acoustic
    silence-valley alignment.

    Returns list of per-scene durations (seconds) if ALL splits pass strict sanity checks,
    or `None` if silence boundaries are ambiguous (signaling caller to synthesize cleanly
    per-scene with zero risk of clipping or merged dialogue).
    """
    n = len(scene_texts)
    if n == 0 or len(output_paths) != n or not batched_wav_path.exists():
        return None
    pcm, file_sr = _read_wav_int16(batched_wav_path)
    if file_sr != sr:
        tmp24 = batched_wav_path.with_suffix(".sr24.wav")
        try:
            _convert_to_wav24k_mono(batched_wav_path, tmp24)
            pcm, file_sr = _read_wav_int16(tmp24)
        finally:
            tmp24.unlink(missing_ok=True)
    pcm = _trim_pcm_edges(pcm, sr=sr, lead_sec=0.05, tail_sec=0.14)
    if pcm.size < int(0.4 * sr):
        return None

    if n == 1:
        dur = _write_wav_int16(output_paths[0], pcm, sr=sr)
        return [dur] if dur > 0.35 else None

    # Compute 20ms block RMS in float [0..1]
    hop = int(0.020 * sr)  # 480 samples
    n_blk = pcm.size // hop
    if n_blk < n * 10:
        return None
    blocks = pcm[: n_blk * hop].reshape(n_blk, hop).astype(np.float32) / 32768.0
    rms = np.sqrt(np.mean(blocks * blocks, axis=1))
    # Dynamic quiet threshold: <= max(0.012, 8% of 85th-percentile speech energy)
    speech_ref = float(np.percentile(rms, 85)) if rms.size else 0.1
    quiet_thresh = max(0.010, min(0.032, speech_ref * 0.12))
    is_quiet = rms <= quiet_thresh

    # Detect contiguous silence valleys >= 200ms (10 blocks) inside the audio interior
    valleys: List[Tuple[int, int, float]] = []  # (center_block, length_blocks, min_rms)
    i = 0
    while i < n_blk:
        if not is_quiet[i]:
            i += 1
            continue
        j = i
        while j < n_blk and is_quiet[j]:
            j += 1
        run_len = j - i
        if run_len >= 9 and i > 4 and j < n_blk - 4:
            # Prefer the exact quietest midpoint inside the valley
            sub = rms[i:j]
            center = i + int(np.argmin(sub))
            valleys.append((center, run_len, float(np.min(sub))))
        i = j

    if len(valleys) < n - 1:
        return None

    # Expected proportional cumulative positions based on character + word weight
    weights = [max(8.0, float(len(re.sub(r"\s+", " ", t or "").strip()))) for t in scene_texts]
    total_w = sum(weights)
    expected_cuts: List[float] = []
    cum = 0.0
    for w in weights[:-1]:
        cum += w
        expected_cuts.append((cum / total_w) * n_blk)

    # DP: pick `k = n - 1` strictly increasing valleys minimizing positional deviation while rewarding deep/long pauses
    k = n - 1
    m = len(valleys)
    INF = 1e18
    dp = [[INF] * m for _ in range(k)]
    parent = [[-1] * m for _ in range(k)]

    for vi, (vc, vlen, vrms) in enumerate(valleys):
        # Reward longer valleys (>= 0.45s) since <long pause> <long pause> is wider than normal comma pauses
        pause_bonus = min(14.0, vlen * 0.35)
        cost0 = abs(vc - expected_cuts[0]) / max(1.0, n_blk * 0.04) - pause_bonus * 0.18 + vrms * 25.0
        dp[0][vi] = cost0

    for ci in range(1, k):
        for vi in range(ci, m):
            vc, vlen, vrms = valleys[vi]
            pause_bonus = min(14.0, vlen * 0.35)
            local_cost = abs(vc - expected_cuts[ci]) / max(1.0, n_blk * 0.04) - pause_bonus * 0.18 + vrms * 25.0
            best_prev = INF
            best_p = -1
            for pi in range(ci - 1, vi):
                # Enforce minimum separation (~0.6s = 30 blocks) between scene cuts
                if valleys[vi][0] - valleys[pi][0] < 28:
                    continue
                cand = dp[ci - 1][pi] + local_cost
                if cand < best_prev:
                    best_prev = cand
                    best_p = pi
            dp[ci][vi] = best_prev
            parent[ci][vi] = best_p

    last_vi = int(np.argmin(dp[k - 1]))
    if dp[k - 1][last_vi] >= INF * 0.5:
        return None

    chosen_idx = [0] * k
    cur_vi = last_vi
    for ci in range(k - 1, -1, -1):
        chosen_idx[ci] = cur_vi
        cur_vi = parent[ci][cur_vi]
        if ci > 0 and cur_vi < 0:
            return None

    cut_samples = [0] + [int(valleys[vi][0] * hop) for vi in chosen_idx] + [pcm.size]

    # Strict per-slice duration sanity check before writing anything
    total_dur = pcm.size / float(sr)
    slices: List[np.ndarray] = []
    for idx in range(n):
        seg = _trim_pcm_edges(pcm[cut_samples[idx] : cut_samples[idx + 1]], sr=sr)
        seg_dur = seg.size / float(sr)
        exp_dur = total_dur * (weights[idx] / total_w)
        # Reject clearly misaligned splits so caller falls back cleanly to per-scene synthesis
        if seg_dur < 0.45:
            return None
        ratio = seg_dur / max(0.6, exp_dur)
        if ratio < 0.42 or ratio > 2.35:
            return None
        # Verify slice actually contains speech energy
        if float(np.max(np.abs(seg))) < 400:
            return None
        slices.append(seg)

    durs: List[float] = []
    for out_p, seg in zip(output_paths, slices):
        durs.append(_write_wav_int16(out_p, seg, sr=sr))
    return durs


# ==============================================================================
# TIER 2: GOOGLE CLOUD TTS CHIRP 3 HD (1M CHARS/MO FREE GUARDRAIL)
# ==============================================================================
def _get_chirp3_month_key() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m")


def get_chirp3_monthly_chars_used() -> int:
    with _CHIRP3_USAGE_LOCK:
        if not _CHIRP3_USAGE_FILE.exists():
            return 0
        try:
            data = json.loads(_CHIRP3_USAGE_FILE.read_text(encoding="utf-8"))
            return int(data.get(_get_chirp3_month_key(), 0) or 0)
        except Exception:
            return 0


def _record_chirp3_chars_used(char_count: int) -> int:
    with _CHIRP3_USAGE_LOCK:
        data: Dict[str, int] = {}
        if _CHIRP3_USAGE_FILE.exists():
            try:
                loaded = json.loads(_CHIRP3_USAGE_FILE.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = {str(k): int(v) for k, v in loaded.items()}
            except Exception:
                data = {}
        mk = _get_chirp3_month_key()
        data[mk] = int(data.get(mk, 0)) + max(0, int(char_count))
        _CHIRP3_USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
        _CHIRP3_USAGE_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return data[mk]


def _get_chirp3_auth() -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Returns `(bearer_token, api_key, quota_project)` for Google Cloud TTS Chirp 3 HD.
    Supports either `GOOGLE_CLOUD_TTS_API_KEY` or Google Cloud ADC (`gcloud` / service account).
    """
    api_key = os.getenv("GOOGLE_CLOUD_TTS_API_KEY", "").strip()
    if api_key:
        return None, api_key, None
    try:
        import google.auth

        creds, proj = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        if creds is not None:
            if not getattr(creds, "valid", False):
                creds.refresh(GoogleAuthRequest())
            tok = getattr(creds, "token", None)
            if tok:
                qproj = getattr(creds, "quota_project_id", None) or proj or os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
                return str(tok), None, str(qproj or "") or None
    except Exception:
        pass
    return None, None, None


def synthesize_chirp3_hd_wav(
    text: str,
    output_wav_path: Path,
    *,
    language_hint: str,
    voice_name: str = "Charon",
    speaking_rate: float = 1.04,
) -> Tuple[float, str]:
    """
    Synthesizes speech via Google Cloud Text-to-Speech `Chirp 3: HD` REST API.
    Respects the 1,000,000 free characters/month cap (default safety cap 950,000 under ZERO_GCP_MODE).
    """
    cap = normalize_tts_language(language_hint)
    if not cap.chirp3_locales:
        raise RuntimeError(f"Chirp 3 HD does not support language '{language_hint}'.")

    clean_text = re.sub(r"<[^>]+>", " ", str(text or "")).strip()
    clean_text = re.sub(r"\s+", " ", clean_text).strip()
    if not clean_text:
        raise RuntimeError("Empty text for Chirp 3 HD.")

    allow_paid = os.getenv("CHIRP3_ALLOW_PAID", "false").strip().lower() in ("1", "true", "yes")
    free_cap = int(os.getenv("CHIRP3_FREE_MONTHLY_CHAR_CAP", "950000") or "950000")
    if ZERO_GCP_MODE and not allow_paid:
        used = get_chirp3_monthly_chars_used()
        if used + len(clean_text) > free_cap:
            raise RuntimeError(
                f"Chirp 3 HD monthly free-tier safety cap reached ({used:,}/{free_cap:,} chars under ZERO_GCP_MODE)."
            )

    bearer, api_key, quota_proj = _get_chirp3_auth()
    if not bearer and not api_key:
        raise RuntimeError(
            "Google Cloud TTS Chirp 3 HD credentials not configured (set GOOGLE_CLOUD_TTS_API_KEY or run `gcloud auth application-default login`)."
        )

    v_clean = voice_name if voice_name in _CHIRP3_VALID_VOICES else "Charon"
    url = "https://texttospeech.googleapis.com/v1/text:synthesize"
    if api_key:
        url = f"{url}?key={api_key}"
    headers = {"Content-Type": "application/json"}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    if quota_proj:
        headers["x-goog-user-project"] = quota_proj

    last_err: Optional[Exception] = None
    for loc in cap.chirp3_locales:
        chirp_voice = f"{loc}-Chirp3-HD-{v_clean}"
        payload = {
            "input": {"text": clean_text},
            "voice": {"languageCode": loc, "name": chirp_voice},
            "audioConfig": {
                "audioEncoding": "LINEAR16",
                "sampleRateHertz": TTS_SR,
                "speakingRate": max(0.7, min(1.5, float(speaking_rate))),
            },
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=45)
            if resp.status_code != 200:
                last_err = RuntimeError(f"Chirp 3 HD HTTP {resp.status_code} ({chirp_voice}): {resp.text[:240]}")
                continue
            data = resp.json()
            b64 = data.get("audioContent") or ""
            if not b64:
                last_err = RuntimeError(f"Chirp 3 HD returned empty audioContent for {chirp_voice}")
                continue
            raw = base64.b64decode(b64)
            output_wav_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_p = output_wav_path.with_suffix(".chirp3.raw.wav")
            tmp_p.write_bytes(raw)
            try:
                _convert_to_wav24k_mono(tmp_p, output_wav_path)
            finally:
                tmp_p.unlink(missing_ok=True)
            pcm, _ = _read_wav_int16(output_wav_path)
            pcm = _trim_pcm_edges(pcm, sr=TTS_SR)
            dur = _write_wav_int16(output_wav_path, pcm, sr=TTS_SR)
            if dur <= 0.30:
                output_wav_path.unlink(missing_ok=True)
                last_err = RuntimeError(f"Chirp 3 HD returned near-silent clip ({dur:.2f}s) for {chirp_voice}")
                continue
            _record_chirp3_chars_used(len(clean_text))
            return dur, f"cloud_tts_chirp3_hd({chirp_voice})"
        except Exception as exc:
            last_err = exc
    raise RuntimeError(str(last_err or f"Chirp 3 HD failed for {language_hint}"))


# ==============================================================================
# TIER 3: KOKORO-82M LOCAL CPU (ENGLISH ONLY — CACHED AT ~/.flow-mcp)
# ==============================================================================
def is_kokoro_ready() -> bool:
    return (
        (_KOKORO_ENGINE_DIR / "load.mjs").exists()
        and (_KOKORO_MODELS_DIR / "onnx-community" / "Kokoro-82M-v1.0-ONNX" / "onnx" / "model.onnx").exists()
        and (_WORKERS_DIR / "kokoro_tts_worker.mjs").exists()
        and bool(_find_node_binary())
    )


def synthesize_kokoro_batch(
    items: Sequence[Dict[str, Any]],
    *,
    voice_name: str = "Charon",
    speed: float = 1.04,
) -> Tuple[Dict[int, float], str]:
    """
    Runs Kokoro-82M locally in ONE Node process for 1..N English items.
    Each item dict requires `{"id": int, "text": str, "out": Path}`.
    """
    if not is_kokoro_ready():
        raise RuntimeError(
            f"Kokoro-82M engine/model not found under {_KOKORO_ENGINE_DIR} / {_KOKORO_MODELS_DIR}."
        )
    node_bin = _find_node_binary()
    assert node_bin is not None
    k_voice = _KOKORO_VOICE_MAP.get(str(voice_name or "").strip().lower(), "am_michael")
    payload_items = [
        {
            "id": int(it["id"]),
            "text": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(it["text"] or ""))).strip() or ".",
            "voice": str(it.get("kokoro_voice") or k_voice),
            "speed": float(it.get("speed") or speed),
            "out": str(Path(it["out"]).resolve()),
        }
        for it in items
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".kokoro.job.json", delete=False, encoding="utf-8") as tf:
        json.dump(
            {
                "engine": str(_KOKORO_ENGINE_DIR),
                "cache": str(_KOKORO_MODELS_DIR),
                "model": "onnx-community/Kokoro-82M-v1.0-ONNX",
                "voice": k_voice,
                "speed": float(speed),
                "items": payload_items,
            },
            tf,
            ensure_ascii=False,
        )
        job_file = Path(tf.name)
    try:
        proc = subprocess.run(
            [node_bin, str(_WORKERS_DIR / "kokoro_tts_worker.mjs"), str(job_file)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=max(120, len(payload_items) * 45),
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Kokoro-82M worker exited {proc.returncode}: {(proc.stderr or proc.stdout)[-400:]}")
        last_line = next((ln.strip() for ln in reversed((proc.stdout or "").splitlines()) if ln.strip().startswith("{")), "")
        res = json.loads(last_line)
        durs: Dict[int, float] = {}
        for row in res.get("results") or []:
            out_p = Path(row["out"])
            pcm, _ = _read_wav_int16(out_p)
            pcm = _normalize_pcm_broadcast(_trim_pcm_edges(pcm, sr=TTS_SR))
            durs[int(row["id"])] = _write_wav_int16(out_p, pcm, sr=TTS_SR)
        return durs, f"kokoro_82m({k_voice})"
    finally:
        job_file.unlink(missing_ok=True)


# ==============================================================================
# TIER 4: KYUTAI POCKET TTS LOCAL CPU ONNX (6 LANGS: EN, FR, ES, PT, IT, DE)
# ==============================================================================
def ensure_pocket_tts_bundle(bundle_name: str, *, auto_download: bool = True) -> Tuple[Path, Path]:
    """
    Ensures the requested Kyutai Pocket TTS INT8 ONNX language bundle + reference sample WAV
    exist locally under `~/.flow-mcp/models/pocket-tts-onnx/<bundle_name>`.
    """
    bundle_dir = _POCKET_MODELS_DIR / bundle_name
    ref_wav = _POCKET_MODELS_DIR / "reference_sample.wav"
    base_url = "https://huggingface.co/KevinAHM/pocket-tts-onnx/resolve/main"

    required_files = [
        "bundle.json",
        "tokenizer.model",
        "bos_before_voice.npy",
        "mimi_encoder.onnx",
        "text_conditioner.onnx",
        "flow_lm_main_int8.onnx",
        "flow_lm_flow_int8.onnx",
        "mimi_decoder_int8.onnx",
    ]

    with _DOWNLOAD_LOCK:
        bundle_dir.mkdir(parents=True, exist_ok=True)
        missing = [fn for fn in required_files if not (bundle_dir / fn).exists() or (bundle_dir / fn).stat().st_size < 32]
        if missing or not ref_wav.exists():
            if not auto_download:
                raise RuntimeError(f"Pocket TTS ONNX bundle '{bundle_name}' missing local files: {missing}")
            logger.info("Downloading Kyutai Pocket TTS INT8 ONNX bundle '%s' (%d files)...", bundle_name, len(missing))
            for fn in missing:
                _download_file(f"{base_url}/onnx/{bundle_name}/{fn}", bundle_dir / fn)
            if not ref_wav.exists() or ref_wav.stat().st_size < 2048:
                _download_file(f"{base_url}/reference_sample.wav", ref_wav)
    return bundle_dir, ref_wav


def _resolve_pocket_reference_wav(voice_name: str, default_ref: Path) -> Path:
    """Uses channel/voice-specific reference clip for zero-shot voice cloning if present, else default."""
    v_low = re.sub(r"[^a-z0-9_]+", "", str(voice_name or "").lower())
    for cand in (
        _VOICE_REFS_DIR / f"{v_low}.wav",
        _VOICE_REFS_DIR / "default_narrator.wav",
        default_ref,
    ):
        if cand.exists() and cand.stat().st_size > 4096:
            return cand
    return default_ref


def synthesize_pocket_tts_batch(
    items: Sequence[Dict[str, Any]],
    *,
    language_hint: str,
    voice_name: str = "Charon",
    auto_download: Optional[bool] = None,
) -> Tuple[Dict[int, float], str]:
    """
    Runs Kyutai Pocket TTS locally on CPU via `threejs_studio/pocket_tts_worker.mjs` (`onnxruntime-node`)
    for 6 supported languages (`en`, `fr`, `es`, `pt`, `it`, `de`) with zero-shot voice cloning.
    """
    cap = normalize_tts_language(language_hint)
    if not cap.pocket_bundle:
        raise RuntimeError(f"Kyutai Pocket TTS does not support language '{language_hint}' (supported: EN, FR, ES, PT, IT, DE).")
    node_bin = _find_node_binary()
    if not node_bin or not (_WORKERS_DIR / "pocket_tts_worker.mjs").exists():
        raise RuntimeError("Node.js or pocket_tts_worker.mjs unavailable for Kyutai Pocket TTS.")
    do_dl = (
        auto_download
        if auto_download is not None
        else os.getenv("OMNI_AUTO_DOWNLOAD_LOCAL_TTS", "1").strip().lower() not in ("0", "false", "no")
    )
    bundle_dir, default_ref = ensure_pocket_tts_bundle(cap.pocket_bundle, auto_download=do_dl)
    ref_wav = _resolve_pocket_reference_wav(voice_name, default_ref)

    payload_items = [
        {
            "id": int(it["id"]),
            "text": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(it["text"] or ""))).strip() or ".",
            "reference_wav": str(ref_wav.resolve()),
            "out": str(Path(it["out"]).resolve()),
        }
        for it in items
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".pocket.job.json", delete=False, encoding="utf-8") as tf:
        json.dump(
            {
                "bundle_dir": str(bundle_dir.resolve()),
                "reference_wav": str(ref_wav.resolve()),
                "temperature": 0.7,
                "lsd_steps": 1,
                "items": payload_items,
            },
            tf,
            ensure_ascii=False,
        )
        job_file = Path(tf.name)
    try:
        proc = subprocess.run(
            [node_bin, str(_WORKERS_DIR / "pocket_tts_worker.mjs"), str(job_file)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=max(180, len(payload_items) * 90),
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Kyutai Pocket TTS worker exited {proc.returncode}: {(proc.stderr or proc.stdout)[-400:]}")
        last_line = next((ln.strip() for ln in reversed((proc.stdout or "").splitlines()) if ln.strip().startswith("{")), "")
        res = json.loads(last_line)
        durs: Dict[int, float] = {}
        for row in res.get("results") or []:
            out_p = Path(row["out"])
            pcm, sr_f = _read_wav_int16(out_p)
            if sr_f != TTS_SR:
                tmp24 = out_p.with_suffix(".sr24.wav")
                _convert_to_wav24k_mono(out_p, tmp24)
                tmp24.replace(out_p)
                pcm, _ = _read_wav_int16(out_p)
            pcm = _normalize_pcm_broadcast(_trim_pcm_edges(pcm, sr=TTS_SR))
            durs[int(row["id"])] = _write_wav_int16(out_p, pcm, sr=TTS_SR)
        return durs, f"kyutai_pocket_tts({cap.pocket_bundle})"
    finally:
        job_file.unlink(missing_ok=True)


# ==============================================================================
# TIER 5: SUPERTONIC 3 LOCAL ONNX CPU (31 LANGS INCL. EN, DE, FR, ES, IT, PT, HI)
# ==============================================================================
def ensure_supertonic3_assets(*, auto_download: bool = True) -> Path:
    """Ensures `Supertone/supertonic-3` ONNX models + voice styles are cached under `~/.flow-mcp/models/supertonic-3`."""
    base_url = "https://huggingface.co/Supertone/supertonic-3/resolve/main"
    required_files = [
        "onnx/duration_predictor.onnx",
        "onnx/text_encoder.onnx",
        "onnx/vector_estimator.onnx",
        "onnx/vocoder.onnx",
        "onnx/tts.json",
        "onnx/unicode_indexer.json",
        "voice_styles/M1.json",
        "voice_styles/M2.json",
        "voice_styles/M3.json",
        "voice_styles/M4.json",
        "voice_styles/M5.json",
        "voice_styles/F1.json",
        "voice_styles/F2.json",
        "voice_styles/F3.json",
        "voice_styles/F4.json",
    ]
    with _DOWNLOAD_LOCK:
        missing = [
            rel for rel in required_files
            if not (_SUPERTONIC3_MODELS_DIR / rel).exists() or (_SUPERTONIC3_MODELS_DIR / rel).stat().st_size < 32
        ]
        if missing:
            if not auto_download:
                raise RuntimeError(f"Supertonic 3 ONNX assets missing under {_SUPERTONIC3_MODELS_DIR}: {missing[:4]}")
            logger.info("Downloading Supertone/supertonic-3 ONNX assets (%d files)...", len(missing))
            for rel in missing:
                _download_file(f"{base_url}/{rel}", _SUPERTONIC3_MODELS_DIR / rel)
    return _SUPERTONIC3_MODELS_DIR


def synthesize_supertonic3_batch(
    items: Sequence[Dict[str, Any]],
    *,
    language_hint: str,
    voice_name: str = "Orus",
    speed: float = 1.05,
    steps: int = 5,
    auto_download: Optional[bool] = None,
) -> Tuple[Dict[int, float], str]:
    """
    Runs Supertone Supertonic 3 locally on CPU via `threejs_studio/supertonic3_worker.mjs` (`onnxruntime-node`)
    for all 31 supported languages (including EN, DE, FR, ES, IT, PT, and Hindi `hi`).
    """
    cap = normalize_tts_language(language_hint)
    if not cap.supertonic_lang:
        raise RuntimeError(f"Supertonic 3 does not support language '{language_hint}'.")
    node_bin = _find_node_binary()
    if not node_bin or not (_WORKERS_DIR / "supertonic3_worker.mjs").exists():
        raise RuntimeError("Node.js or supertonic3_worker.mjs unavailable for Supertonic 3.")
    do_dl = (
        auto_download
        if auto_download is not None
        else os.getenv("OMNI_AUTO_DOWNLOAD_LOCAL_TTS", "1").strip().lower() not in ("0", "false", "no")
    )
    assets_dir = ensure_supertonic3_assets(auto_download=do_dl)
    s3_voice = _SUPERTONIC3_VOICE_MAP.get(str(voice_name or "").strip().lower(), "M1")

    payload_items = [
        {
            "id": int(it["id"]),
            "text": re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(it["text"] or ""))).strip() or ".",
            "lang": cap.supertonic_lang,
            "voice": str(it.get("supertonic_voice") or s3_voice),
            "speed": float(it.get("speed") or speed),
            "steps": int(it.get("steps") or steps),
            "out": str(Path(it["out"]).resolve()),
        }
        for it in items
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".supertonic3.job.json", delete=False, encoding="utf-8") as tf:
        json.dump(
            {
                "assets_dir": str(assets_dir.resolve()),
                "lang": cap.supertonic_lang,
                "voice": s3_voice,
                "speed": float(speed),
                "steps": int(steps),
                "items": payload_items,
            },
            tf,
            ensure_ascii=False,
        )
        job_file = Path(tf.name)
    try:
        proc = subprocess.run(
            [node_bin, str(_WORKERS_DIR / "supertonic3_worker.mjs"), str(job_file)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=max(180, len(payload_items) * 60),
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Supertonic 3 worker exited {proc.returncode}: {(proc.stderr or proc.stdout)[-400:]}")
        last_line = next((ln.strip() for ln in reversed((proc.stdout or "").splitlines()) if ln.strip().startswith("{")), "")
        res = json.loads(last_line)
        durs: Dict[int, float] = {}
        for row in res.get("results") or []:
            out_p = Path(row["out"])
            # Supertonic 3 outputs 44.1kHz; resample cleanly to studio 24kHz mono WAV
            pcm, sr_f = _read_wav_int16(out_p)
            if sr_f != TTS_SR:
                tmp24 = out_p.with_suffix(".sr24.wav")
                _convert_to_wav24k_mono(out_p, tmp24)
                tmp24.replace(out_p)
                pcm, _ = _read_wav_int16(out_p)
            pcm = _normalize_pcm_broadcast(_trim_pcm_edges(pcm, sr=TTS_SR))
            durs[int(row["id"])] = _write_wav_int16(out_p, pcm, sr=TTS_SR)
        return durs, f"supertonic_3({cap.supertonic_lang}:{s3_voice})"
    finally:
        job_file.unlink(missing_ok=True)


# ==============================================================================
# UNIFIED 5-TIER PER-LANGUAGE ORCHESTRATOR (SINGLE & CHUNK-BATCHED)
# ==============================================================================
def _group_items_into_chunks(
    items: Sequence[Dict[str, Any]],
    *,
    max_scenes: int = 6,
    max_chars: int = 1650,
) -> List[List[Dict[str, Any]]]:
    """Groups scenes into Gemini 3.8 TTS request chunks (~3-5 calls per 7-min video instead of 35-42)."""
    chunks: List[List[Dict[str, Any]]] = []
    cur: List[Dict[str, Any]] = []
    cur_chars = 0
    for it in items:
        tlen = len(str(it.get("text") or ""))
        if cur and (len(cur) >= max_scenes or cur_chars + tlen + 24 > max_chars):
            chunks.append(cur)
            cur = []
            cur_chars = 0
        cur.append(dict(it))
        cur_chars += tlen + 24
    if cur:
        chunks.append(cur)
    return chunks


def synthesize_batch_with_fallback(
    items: Sequence[Dict[str, Any]],
    *,
    language_hint: str,
    voice_name: str = "Charon",
    style_prompt: str = "warm natural studio narrator",
    gemini_synth_fn: Optional[Callable[..., Tuple[float, str]]] = None,
    config: Optional[OmniStudioConfig] = None,
    speaking_rate: float = 1.05,
    chunk_max_scenes: int = 6,
    chunk_max_chars: int = 1650,
    tier_override: Optional[str] = None,
    skip_tiers: Optional[Sequence[str]] = None,
) -> Tuple[Dict[int, float], Dict[int, str]]:
    """
    Synthesizes 1..N narration items for ONE specific language using the exact 5-tier fallback chain:
      1. `gemini-3.8-flash-tts` (Chunk-Batched; auto-retries per-scene if split alignment is ambiguous)
      2. Google Cloud TTS `Chirp 3: HD` (all 14 studio languages; 950k/mo free cap under ZERO_GCP_MODE)
      3. `Kokoro-82M` (Local CPU — English ONLY)
      4. `Kyutai Pocket TTS` (Local CPU ONNX — EN, FR, ES, PT, IT, DE)
      5. `Supertonic 3` (Local CPU ONNX — 31 languages incl. EN, DE, FR, ES, IT, PT, HI)

    If a model does not support `language_hint`, it is skipped ONLY for this language and execution
    proceeds cleanly to the next eligible model. Never falls back to Edge-TTS / macOS say / PCM buzz.

    Each entry in `items` must contain:
      - `id`: int (scene index)
      - `text`: str (clean narration text; for Tier 1 may also include `expressive_text`)
      - `out`: Path (destination 24kHz mono WAV)
      - optional `max_sane_dur`: float

    Returns `(durations_by_id, engines_by_id)`.
    """
    if not items:
        return {}, {}

    cfg = config or OmniStudioConfig()
    cap = normalize_tts_language(language_hint)
    skip_set = set(skip_tiers or ())
    if tier_override:
        tier_plan = [tier_override]
    else:
        tier_plan = [t for t in TTS_FALLBACK_ORDER if t not in skip_set]

    pending: Dict[int, Dict[str, Any]] = {int(it["id"]): dict(it) for it in items}
    durs_out: Dict[int, float] = {}
    engs_out: Dict[int, str] = {}
    tier_notes: List[str] = []

    if gemini_synth_fn is None:
        from render_engine.audio_mixer import synthesize_gemini_tts_wav

        gemini_synth_fn = synthesize_gemini_tts_wav

    for tier in tier_plan:
        if not pending:
            break

        # ---- Tier 1: Gemini 3.8 Flash TTS (Chunk-Batched) ----
        if tier == TIER_GEMINI_BATCHED:
            try:
                rem_list = list(pending.values())
                chunks = _group_items_into_chunks(rem_list, max_scenes=chunk_max_scenes, max_chars=chunk_max_chars)
                gemini_hard_failed = False

                for ch_idx, chunk in enumerate(chunks):
                    if gemini_hard_failed:
                        break
                    if len(chunk) == 1:
                        it = chunk[0]
                        sid = int(it["id"])
                        txt_in = str(it.get("expressive_text") or it["text"]).strip()
                        d, eng = gemini_synth_fn(
                            txt_in,
                            Path(it["out"]),
                            voice_name=voice_name,
                            style_prompt=style_prompt,
                            max_sane_dur=float(it.get("max_sane_dur") or 90.0),
                            language_label=f"{cap.locale} scene {sid}",
                            config=cfg,
                        )
                        durs_out[sid] = d
                        engs_out[sid] = eng
                        pending.pop(sid, None)
                        continue

                    # Chunk-batched single request joined by wide pause tags
                    batch_texts = [str(it.get("expressive_text") or it["text"]).strip() for it in chunk]
                    joined_text = " <long pause> <long pause> ".join(batch_texts)
                    batch_wav = Path(chunk[0]["out"]).with_name(f"_gem_chunk_{cap.base}_{ch_idx:02d}.wav")
                    total_max_dur = sum(float(it.get("max_sane_dur") or 35.0) for it in chunk) + 12.0
                    try:
                        _bdur, beng = gemini_synth_fn(
                            joined_text,
                            batch_wav,
                            voice_name=voice_name,
                            style_prompt=style_prompt,
                            max_sane_dur=total_max_dur,
                            language_label=f"{cap.locale} chunk {ch_idx + 1}/{len(chunks)} ({len(chunk)} scenes)",
                            config=cfg,
                        )
                        split_durs = split_batched_wav_into_scenes(
                            batch_wav,
                            [str(it["text"]) for it in chunk],
                            [Path(it["out"]) for it in chunk],
                            sr=TTS_SR,
                        )
                    finally:
                        batch_wav.unlink(missing_ok=True)

                    if split_durs is not None and len(split_durs) == len(chunk):
                        for it, sd in zip(chunk, split_durs):
                            sid = int(it["id"])
                            durs_out[sid] = sd
                            engs_out[sid] = f"{beng}[batched:{len(chunk)}]"
                            pending.pop(sid, None)
                        logger.info(
                            "[TTS Tier 1 · %s] Chunk-batched %d scenes in 1 gemini-3.8-flash-tts call!",
                            cap.locale,
                            len(chunk),
                        )
                    else:
                        # Split boundaries were ambiguous; retry ONLY this chunk per-scene on Tier 1
                        logger.info(
                            "[TTS Tier 1 · %s] Chunk %d boundary ambiguous — retrying %d scene(s) individually on gemini-3.8-flash-tts...",
                            cap.locale,
                            ch_idx + 1,
                            len(chunk),
                        )
                        for it in chunk:
                            sid = int(it["id"])
                            txt_in = str(it.get("expressive_text") or it["text"]).strip()
                            d, eng = gemini_synth_fn(
                                txt_in,
                                Path(it["out"]),
                                voice_name=voice_name,
                                style_prompt=style_prompt,
                                max_sane_dur=float(it.get("max_sane_dur") or 90.0),
                                language_label=f"{cap.locale} scene {sid}",
                                config=cfg,
                            )
                            durs_out[sid] = d
                            engs_out[sid] = eng
                            pending.pop(sid, None)
            except Exception as exc:
                msg = str(exc).replace("\n", " ")[:220]
                tier_notes.append(f"1. gemini-3.8-flash-tts: failed ({msg})")
                logger.warning("[TTS %s] Tier 1 (gemini-3.8-flash-tts) unavailable (%s) — falling back to Tier 2...", cap.locale, msg)
                continue

        # ---- Tier 2: Google Cloud TTS Chirp 3: HD ----
        elif tier == TIER_CHIRP3_HD:
            if not cap.chirp3_locales:
                tier_notes.append(f"2. Chirp 3 HD: skipped (unsupported language '{cap.locale}')")
                continue
            try:
                for sid in list(pending.keys()):
                    it = pending[sid]
                    d, eng = synthesize_chirp3_hd_wav(
                        str(it["text"]),
                        Path(it["out"]),
                        language_hint=cap.locale,
                        voice_name=voice_name,
                        speaking_rate=speaking_rate,
                    )
                    durs_out[sid] = d
                    engs_out[sid] = eng
                    pending.pop(sid, None)
            except Exception as exc:
                msg = str(exc).replace("\n", " ")[:220]
                tier_notes.append(f"2. Chirp 3 HD: failed ({msg})")
                logger.warning("[TTS %s] Tier 2 (Chirp 3 HD) unavailable (%s) — falling back to Tier 3...", cap.locale, msg)
                continue

        # ---- Tier 3: Kokoro-82M (Local CPU · English ONLY) ----
        elif tier == TIER_KOKORO_82M:
            if not cap.kokoro_supported:
                tier_notes.append(f"3. Kokoro-82M: skipped (English only; '{cap.locale}' not supported)")
                continue
            try:
                k_durs, k_eng = synthesize_kokoro_batch(
                    list(pending.values()),
                    voice_name=voice_name,
                    speed=speaking_rate,
                )
                for sid, d in k_durs.items():
                    if d > 0.30:
                        durs_out[sid] = d
                        engs_out[sid] = k_eng
                        pending.pop(sid, None)
            except Exception as exc:
                msg = str(exc).replace("\n", " ")[:220]
                tier_notes.append(f"3. Kokoro-82M: failed ({msg})")
                logger.warning("[TTS %s] Tier 3 (Kokoro-82M) unavailable (%s) — falling back to Tier 4...", cap.locale, msg)
                continue

        # ---- Tier 4: Kyutai Pocket TTS (Local CPU ONNX · EN, FR, ES, PT, IT, DE) ----
        elif tier == TIER_POCKET_TTS:
            if not cap.pocket_bundle:
                tier_notes.append(f"4. Kyutai Pocket TTS: skipped ('{cap.locale}' not in EN/FR/ES/PT/IT/DE)")
                continue
            try:
                p_durs, p_eng = synthesize_pocket_tts_batch(
                    list(pending.values()),
                    language_hint=cap.locale,
                    voice_name=voice_name,
                )
                for sid, d in p_durs.items():
                    if d > 0.30:
                        durs_out[sid] = d
                        engs_out[sid] = p_eng
                        pending.pop(sid, None)
            except Exception as exc:
                msg = str(exc).replace("\n", " ")[:220]
                tier_notes.append(f"4. Kyutai Pocket TTS: failed ({msg})")
                logger.warning("[TTS %s] Tier 4 (Kyutai Pocket TTS) unavailable (%s) — falling back to Tier 5...", cap.locale, msg)
                continue

        # ---- Tier 5: Supertonic 3 (Local CPU ONNX · 31 langs incl. EN, EU, HI) ----
        elif tier == TIER_SUPERTONIC_3:
            if not cap.supertonic_lang:
                tier_notes.append(f"5. Supertonic 3: skipped ('{cap.locale}' not in 31 supported languages)")
                continue
            try:
                s_durs, s_eng = synthesize_supertonic3_batch(
                    list(pending.values()),
                    language_hint=cap.locale,
                    voice_name=voice_name,
                    speed=speaking_rate,
                )
                for sid, d in s_durs.items():
                    if d > 0.30:
                        durs_out[sid] = d
                        engs_out[sid] = s_eng
                        pending.pop(sid, None)
            except Exception as exc:
                msg = str(exc).replace("\n", " ")[:220]
                tier_notes.append(f"5. Supertonic 3: failed ({msg})")
                logger.warning("[TTS %s] Tier 5 (Supertonic 3) unavailable (%s).", cap.locale, msg)
                continue

    if pending:
        rem_ids = sorted(pending.keys())
        summary = " | ".join(tier_notes) or "no eligible tier succeeded"
        raise VoiceModelUnavailableError(
            f"All eligible voiceover tiers failed for language '{cap.locale}' (voice='{voice_name}', "
            f"{len(rem_ids)} unsynthesized scene(s): {rem_ids[:5]}). "
            f"Edge-TTS fallback remains permanently disabled.\n"
            f"Chain trace: {summary}"
        )

    return durs_out, engs_out


def synthesize_single_with_fallback(
    text: str,
    output_wav_path: Path,
    *,
    language_hint: str,
    voice_name: str = "Charon",
    style_prompt: str = "warm natural studio narrator",
    expressive_text: str = "",
    max_sane_dur: float = 90.0,
    speaking_rate: float = 1.05,
    gemini_synth_fn: Optional[Callable[..., Tuple[float, str]]] = None,
    config: Optional[OmniStudioConfig] = None,
    tier_override: Optional[str] = None,
    skip_tiers: Optional[Sequence[str]] = None,
) -> Tuple[float, str]:
    """Single-scene wrapper over the exact 5-tier per-language voiceover fallback chain."""
    durs, engs = synthesize_batch_with_fallback(
        [
            {
                "id": 0,
                "text": text,
                "expressive_text": expressive_text or text,
                "out": Path(output_wav_path),
                "max_sane_dur": max_sane_dur,
            }
        ],
        language_hint=language_hint,
        voice_name=voice_name,
        style_prompt=style_prompt,
        gemini_synth_fn=gemini_synth_fn,
        config=config,
        speaking_rate=speaking_rate,
        tier_override=tier_override,
        skip_tiers=skip_tiers,
    )
    return float(durs[0]), str(engs[0])

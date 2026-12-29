"""
OMNI STUDIO — Channel-Aware Global Localization (`backend/global_localization.py`)
=================================================================================
Generates every regional deliverable for a rendered project according to the channel's region policy:

  - US channels (CoreArc Systems, MacroCurve Finance, VectorLab 3D, Meridian Brief):
      English master + 12 dubs (de, fr, es, it, pt-PT, es-MX, pt-BR, hi, ta, te, bn, mr) = all 13 regions.
  - India channels (DharmaGatha): primary language (Hindi) + every Indian regional language
      (ta, te, bn, mr, kn).

For BOTH the 16:9 long video and every 9:16 Short (Hook Short + Detail Shorts) it writes:
  - frame-locked dubbed `.m4a` audio tracks (YouTube Multi-Language Audio ready)
  - synced UTF-8 `.srt` subtitles (plus primary-language `.srt` captions)
  - localized thumbnails (1280x720 for long, native 1080x1920 for Shorts)

Everything is recorded in `<project>/dubs/dub_manifest.json` so `publish_all.py` and the Antigravity
YouTube Studio browser step can find each file.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import imageio_ffmpeg
import numpy as np

from backend.config import OmniStudioConfig, get_niche_profile
from backend.multilang_dubbing import (
    _DUB_SR,
    GLOBAL_DUB_LANGUAGES,
    INDIA_CHANNEL_REGIONAL_TARGETS,
    US_CHANNEL_DUB_TARGETS,
    _decode_audio_to_pcm24k_numpy,
    _mix_dub_master_numpy_and_encode_m4a,
    _read_wav_pcm_int16,
    build_dub_pack_zip,
    generate_multilang_dub_pack,
    infer_primary_dub_code,
    load_project_dub_manifest,
    synthesize_dub_scene_wav,
    write_dub_srt_file,
)
from backend.schemas import Agent1Output, Agent2Output, Agent3Output
from storage.db import OmniDatabase, get_db

logger = logging.getLogger("omni_studio.global_localization")

SHORT_ROLE_HOOK = "hook"
SHORT_ROLE_MAIN = "main_short"


# ==============================================================================
# 1. CHANNEL LOCALIZATION POLICY
# ==============================================================================
def resolve_channel_localization_plan(
    channel_id: str = "",
    channel_title: str = "",
    *,
    language_tone: str = "",
    niche: str = "",
) -> Dict[str, Any]:
    """Returns the region, primary language and dub target list for a channel (US = 13 regions, India = all regional)."""
    from backend.channel_calendar import resolve_channel_publish_region

    region = resolve_channel_publish_region(
        channel_id=channel_id,
        channel_title=channel_title,
        language_tone=language_tone,
        niche=niche,
    )
    primary = infer_primary_dub_code(language_tone)
    if region == "US":
        if primary not in GLOBAL_DUB_LANGUAGES:
            primary = "en-US"
        targets = [c for c in US_CHANNEL_DUB_TARGETS if c != primary]
    else:
        if primary == "en-US":
            primary = "hi-IN"
        targets = [c for c in INDIA_CHANNEL_REGIONAL_TARGETS if c != primary]
    return {
        "region": region,
        "primary_code": primary,
        "primary_youtube_code": GLOBAL_DUB_LANGUAGES.get(primary, {}).get("youtube_code", "en"),
        "targets": targets,
        "all_codes": [primary, *targets],
    }


# ==============================================================================
# 2. TIMELINE + SRT HELPERS
# ==============================================================================
def compute_long_scene_timeline(agent2: Agent2Output, agent3: Agent3Output, fps: int = 24) -> List[Tuple[int, float, float, str]]:
    """Returns `(scene_index, start_sec, end_sec, primary_text)` on the FINAL master timeline (incl. intro bumper)."""
    art_dur = {
        int(a.scene_index): float(a.actual_audio_duration_sec)
        for a in (agent3.scene_artifacts or [])
        if float(a.actual_audio_duration_sec or 0.0) > 0.2
    }
    intro = float(getattr(agent3, "intro_bumper_duration_sec", 0.0) or 0.0)
    has_intro = intro > 0.05 and bool(str(agent3.video_16x9_path or "").strip()) and len(agent2.scenes) >= 2
    intro_locked = (max(1, int(round(intro * fps))) / float(fps)) if has_intro else 0.0
    out: List[Tuple[int, float, float, str]] = []
    cursor = 0.0
    for pos, sc in enumerate(agent2.scenes):
        if pos == 1 and has_intro:
            cursor += intro_locked
        raw_d = art_dur.get(int(sc.scene_index), max(2.0, float(sc.duration_sec or 8.0)))
        locked = max(fps, int(round(raw_d * fps))) / float(fps)
        out.append((int(sc.scene_index), cursor, cursor + locked, (sc.voiceover_text or "").strip()))
        cursor += locked
    return out


def _parse_srt_ts(ts: str) -> float:
    m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", ts.strip())
    if not m:
        return 0.0
    h, mi, s, ms = (int(x) for x in m.groups())
    return h * 3600 + mi * 60 + s + ms / 1000.0


def parse_srt_cues(srt_path: Path) -> List[Tuple[float, float, str]]:
    """Parses a simple `.srt` file into `(start, end, text)` cues."""
    p = Path(srt_path)
    if not p.is_file():
        return []
    cues: List[Tuple[float, float, str]] = []
    for block in re.split(r"\n\s*\n", p.read_text(encoding="utf-8", errors="ignore").strip()):
        lines = [ln for ln in block.splitlines() if ln.strip()]
        ts_line = next((ln for ln in lines if "-->" in ln), "")
        if not ts_line:
            continue
        a, b = ts_line.split("-->", 1)
        txt_lines = lines[lines.index(ts_line) + 1 :]
        txt = " ".join(t.strip() for t in txt_lines).strip()
        if txt:
            cues.append((_parse_srt_ts(a), _parse_srt_ts(b), txt))
    return cues


def slice_srt_window(src_srt: Path, start_sec: float, duration_sec: float, dst_srt: Path) -> Optional[Path]:
    """Writes cues overlapping `[start, start+duration]` re-timed to start at 0 (for Detail Shorts)."""
    end_sec = float(start_sec) + float(duration_sec)
    sliced: List[Tuple[float, float, str]] = []
    for c0, c1, txt in parse_srt_cues(src_srt):
        if c1 <= start_sec or c0 >= end_sec:
            continue
        sliced.append((max(0.0, c0 - start_sec), min(float(duration_sec), c1 - start_sec), txt))
    if not sliced:
        return None
    # Emit cue-by-cue (already chunked) with a large per-cue limit so lines are not re-split
    return write_dub_srt_file(sliced, dst_srt, max_chars_per_cue=400)


def _slice_audio(src: Path, start_sec: float, duration_sec: float, dst: Path) -> Optional[Path]:
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    dst.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            ffmpeg_exe, "-y",
            "-ss", f"{max(0.0, float(start_sec)):.3f}",
            "-t", f"{max(0.5, float(duration_sec)):.3f}",
            "-i", str(src),
            "-af", "afade=t=in:st=0:d=0.04",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
            "-movflags", "+faststart",
            str(dst),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode == 0 and dst.is_file() and dst.stat().st_size > 1024:
        return dst
    logger.warning("Audio slice failed for %s: %s", dst.name, (proc.stderr or b"").decode("utf-8", "ignore")[-240:])
    return None


# ==============================================================================
# 3. PRIMARY-LANGUAGE CAPTIONS (LONG + HOOK SHORT)
# ==============================================================================
def write_primary_language_captions(
    agent1: Agent1Output,
    agent2: Agent2Output,
    agent3: Agent3Output,
    primary_code: str,
    *,
    fps: int = 24,
) -> Dict[str, str]:
    dub_root = Path(agent3.project_dir) / "dubs" / "_primary" / primary_code
    dub_root.mkdir(parents=True, exist_ok=True)
    out: Dict[str, str] = {}
    timeline = compute_long_scene_timeline(agent2, agent3, fps=fps)
    if timeline:
        long_srt = write_dub_srt_file([(t0, t1, txt) for _i, t0, t1, txt in timeline if txt], dub_root / f"captions_long_{primary_code}.srt")
        out["long"] = str(long_srt)
    hook_txt = (agent3.short_hook_script or agent1.short_hook_script or "").strip()
    sh_dur = float(agent3.shorts_duration_sec or 0.0)
    if hook_txt and sh_dur > 2.0 and getattr(agent3, "video_format", "long_and_short") != "short_only":
        hook_srt = write_dub_srt_file([(0.05, max(0.5, sh_dur - 0.3), hook_txt)], dub_root / f"captions_hook_{primary_code}.srt")
        out[SHORT_ROLE_HOOK] = str(hook_srt)
    return out


# ==============================================================================
# 4. SHORTS DUB PACK (HOOK SHORT + DETAIL SHORTS)
# ==============================================================================
def _load_bgm_pcm(agent3: Agent3Output, n_samples: int) -> np.ndarray:
    bgm = np.zeros(max(0, n_samples), dtype=np.float64)
    bgm_p = Path(str(agent3.bgm_stem_path or ""))
    if n_samples <= 0 or not (bgm_p.is_file() and bgm_p.stat().st_size > 1024):
        return bgm
    pcm = _read_wav_pcm_int16(bgm_p)
    if pcm.size == 0:
        pcm = _decode_audio_to_pcm24k_numpy(bgm_p)
    if pcm.size > 0:
        reps = (n_samples + pcm.size - 1) // pcm.size
        bgm[:] = np.tile(pcm, reps)[:n_samples].astype(np.float64) / 32768.0
    return bgm


def generate_shorts_dub_pack(
    agent1: Agent1Output,
    agent3: Agent3Output,
    manifest: Dict[str, Any],
    target_codes: Sequence[str],
    *,
    fps: int = 24,
    skip_existing: bool = True,
    bgm_duck_db: float = -13.5,
    offline_tts_only: bool = False,
    config: Optional[OmniStudioConfig] = None,
) -> Dict[str, Any]:
    """Builds dubbed audio + subtitles for every Short. Mutates and returns `manifest['shorts']`."""
    proj_dir = Path(agent3.project_dir)
    dub_root = proj_dir / "dubs"
    langs = manifest.get("languages") or {}
    shorts: Dict[str, Dict[str, Any]] = manifest.setdefault("shorts", {})
    codes = [c for c in target_codes if c in langs]

    # Short-only project: the 9:16 master IS the scene-dubbed track already produced by the main dub pack
    if getattr(agent3, "video_format", "long_and_short") == "short_only":
        role_map = shorts.setdefault(SHORT_ROLE_MAIN, {})
        for c in codes:
            ent = langs[c]
            role_map[c] = {"m4a_path": ent.get("m4a_path", ""), "srt_path": ent.get("srt_path", "")}
        return shorts

    # --- Hook Short (separate translated hook narration over the same film score) ---
    sh_dur = float(agent3.shorts_duration_sec or 0.0)
    if sh_dur > 2.0 and str(agent3.video_9x16_shorts_path or "").strip():
        n_frames = max(1, int(round(sh_dur * fps)))
        n_samples = int(round(n_frames * (float(_DUB_SR) / float(fps))))
        bgm_hook = _load_bgm_pcm(agent3, n_samples)
        hook_map = shorts.setdefault(SHORT_ROLE_HOOK, {})

        def _one_hook(code: str) -> Tuple[str, Optional[Dict[str, str]]]:
            ent = langs.get(code) or {}
            txt = str(ent.get("short_hook") or "").strip()
            if not txt:
                return code, None
            lang_dir = dub_root / code
            m4a_p = lang_dir / f"short_hook_{code}.m4a"
            srt_p = lang_dir / f"short_hook_{code}.srt"
            prev = hook_map.get(code) or {}
            if skip_existing and Path(str(prev.get("m4a_path") or "")).is_file() and Path(str(prev.get("srt_path") or "")).is_file():
                return code, prev
            wav_tmp = lang_dir / f"_short_hook_{code}.wav"
            synthesize_dub_scene_wav(
                txt,
                code,
                wav_tmp,
                target_duration_sec=max(2.5, sh_dur - 0.45),
                exact_samples=n_samples,
                offline_only=offline_tts_only,
                config=config,
            )
            voice = _read_wav_pcm_int16(wav_tmp).astype(np.float64) / 32768.0
            wav_tmp.unlink(missing_ok=True)
            if voice.size < n_samples:
                voice = np.pad(voice, (0, n_samples - voice.size))
            _mix_dub_master_numpy_and_encode_m4a(voice[:n_samples], bgm_hook, None, m4a_p, duck_db=bgm_duck_db)
            write_dub_srt_file([(0.05, max(0.5, sh_dur - 0.3), txt)], srt_p)
            return code, {"m4a_path": str(m4a_p), "srt_path": str(srt_p)}

        with ThreadPoolExecutor(max_workers=3) as pool:
            for code, entry in pool.map(_one_hook, codes):
                if entry:
                    hook_map[code] = entry

    # --- Detail Shorts (exact time windows of the dubbed long master) ---
    for k, es in enumerate(agent3.extra_shorts or [], start=1):
        role = str(es.get("short_role") or f"detail_{k}")
        start_s = float(es.get("start_sec") or 0.0)
        dur_s = float(es.get("duration_sec") or 0.0)
        if dur_s <= 1.0:
            continue
        role_map = shorts.setdefault(role, {})
        for code in codes:
            ent = langs[code]
            long_m4a = Path(str(ent.get("m4a_path") or ""))
            long_srt = Path(str(ent.get("srt_path") or ""))
            if not long_m4a.is_file():
                continue
            m4a_p = dub_root / code / f"{role}_{code}.m4a"
            srt_p = dub_root / code / f"{role}_{code}.srt"
            prev = role_map.get(code) or {}
            if skip_existing and Path(str(prev.get("m4a_path") or "")).is_file():
                continue
            a_ok = _slice_audio(long_m4a, start_s, dur_s, m4a_p)
            s_ok = slice_srt_window(long_srt, start_s, dur_s, srt_p) if long_srt.is_file() else None
            if a_ok:
                role_map[code] = {"m4a_path": str(a_ok), "srt_path": str(s_ok) if s_ok else ""}
    return shorts


# ==============================================================================
# 5. LOCALIZED NATIVE 9:16 SHORTS THUMBNAILS
# ==============================================================================
def _resolve_short_thumbnail_base(agent3: Agent3Output) -> Tuple[Optional[Path], bool]:
    renders = Path(agent3.project_dir) / "renders"
    clean_cands: List[Path] = []
    t9 = str(agent3.thumbnail_9x16_path or "").strip()
    if t9:
        t9p = Path(t9)
        clean_cands.append(t9p.with_name(f"{t9p.stem}_clean_base.png"))
    clean_cands.extend([renders / "thumbnail_9x16_short_clean_base.png", renders / "thumbnail_9x16_clean_base.png"])
    for c in clean_cands:
        if c.is_file() and c.stat().st_size > 2048:
            return c, False
    if t9:
        t9_path = Path(t9)
        if t9_path.is_file() and t9_path.stat().st_size > 2048:
            return t9_path, True
    return None, False


def generate_localized_short_thumbnails(
    agent1: Agent1Output,
    agent3: Agent3Output,
    manifest: Dict[str, Any],
    target_codes: Sequence[str],
    *,
    force: bool = False,
) -> Dict[str, str]:
    """Renders native 1080x1920 localized Shorts covers (`dubs/<lang>/thumb_short_<lang>.jpg`)."""
    from backend.threejs_video_engine import THREEJS_STUDIO_DIR, probe_threejs_runtime

    langs = manifest.get("languages") or {}
    dub_root = Path(agent3.project_dir) / "dubs"
    base, mask_legacy = _resolve_short_thumbnail_base(agent3)
    accent = str(get_niche_profile(agent1.niche).get("accent_hex") or "#00E5FF")
    items: List[Dict[str, Any]] = []
    for code in target_codes:
        ent = langs.get(code)
        if not ent:
            continue
        out_p = dub_root / code / f"thumb_short_{code}.jpg"
        if not force and out_p.is_file() and out_p.stat().st_size > 4096:
            ent["short_thumbnail_path"] = str(out_p)
            continue
        hl = str(ent.get("thumbnail_headline") or "").strip() or str(ent.get("title") or agent1.selected_title or "")[:26]
        items.append(
            {
                "lang_code": code,
                "base_image_path": str(base) if base else "",
                "mask_legacy_text": mask_legacy,
                "headline": hl,
                "accent_hex": accent,
                "width": 1080,
                "height": 1920,
                "output_path": str(out_p),
            }
        )
    if not items:
        return {c: str(langs[c].get("short_thumbnail_path") or "") for c in target_codes if c in langs}

    rt = probe_threejs_runtime()
    script = THREEJS_STUDIO_DIR / "render_thumbnails.mjs"
    rendered = False
    if rt.get("ready") and script.is_file():
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as tf:
            json.dump(items, tf, ensure_ascii=False)
            batch_p = Path(tf.name)
        try:
            env = dict(os.environ)
            if rt.get("chrome_exe"):
                env["PLAYWRIGHT_CHROME_PATH"] = rt["chrome_exe"]
            res = subprocess.run(
                [rt["node_exe"], str(script), "--batch", str(batch_p)],
                capture_output=True, text=True, timeout=120, env=env,
            )
            rendered = res.returncode == 0
            if not rendered:
                logger.warning("Portrait thumbnail batch failed: %s", (res.stderr or "")[-300:])
        finally:
            batch_p.unlink(missing_ok=True)
    if not rendered:
        try:
            from PIL import Image
            from render_engine.thumbnail_studio import _apply_high_ctr_typography_overlay

            for it in items:
                bg = Image.open(it["base_image_path"]).convert("RGBA") if it["base_image_path"] else Image.new("RGBA", (1080, 1920), (7, 13, 22, 255))
                comp = _apply_high_ctr_typography_overlay(
                    bg, headline=it["headline"], badge_label="", topic="", niche=agent1.niche, aspect_ratio="9:16",
                )
                Path(it["output_path"]).parent.mkdir(parents=True, exist_ok=True)
                comp.convert("RGB").save(it["output_path"], format="JPEG", quality=92, optimize=True)
        except Exception as exc:
            logger.warning("PIL portrait thumbnail fallback failed: %s", exc)
    for it in items:
        p = Path(it["output_path"])
        if p.is_file() and p.stat().st_size > 2048:
            langs[it["lang_code"]]["short_thumbnail_path"] = str(p)
    return {c: str(langs[c].get("short_thumbnail_path") or "") for c in target_codes if c in langs}


# ==============================================================================
# 6. FULL CHANNEL-AWARE LOCALIZATION ORCHESTRATOR
# ==============================================================================
def _load_models(rec: Dict[str, Any]) -> Tuple[Agent1Output, Agent2Output, Agent3Output]:
    a1d, a2d, a3d = rec.get("agent1_data"), rec.get("agent2_data"), rec.get("agent3_data")
    if not (a1d and a2d and a3d):
        raise ValueError(f"Project {rec.get('id')} needs Agent 1, 2 and 3 outputs before localization.")
    return Agent1Output.model_validate(a1d), Agent2Output.model_validate(a2d), Agent3Output.model_validate(a3d)


def localization_status(project_dir: Path, plan_targets: Sequence[str]) -> Dict[str, Any]:
    """Summarizes which languages already have long + short deliverables (used by Publish All)."""
    man = load_project_dub_manifest(Path(project_dir))
    langs = man.get("languages") or {}
    ready = [c for c in plan_targets if Path(str((langs.get(c) or {}).get("m4a_path") or "")).is_file()]
    return {
        "ready_languages": ready,
        "missing_languages": [c for c in plan_targets if c not in ready],
        "has_shorts": bool(man.get("shorts")),
        "complete": bool(plan_targets) and len(ready) == len(plan_targets) and bool(man.get("shorts")),
    }


def run_channel_global_localization(
    project_id: str,
    *,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    pretranslated_by_lang: Optional[Dict[str, Dict[str, Any]]] = None,
    languages_override: Optional[Sequence[str]] = None,
    force: bool = False,
    include_shorts: bool = True,
    generate_thumbnails: bool = True,
    offline_tts_only: bool = False,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Generates all channel-policy dubs, subtitles and thumbnails for the long video AND all Shorts."""
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    rec = database.get_project(project_id)
    if not rec:
        raise ValueError(f"Project not found: {project_id}")
    a1, a2, a3 = _load_models(rec)
    try:
        from storage.cloud_sync import ensure_project_renders_local

        ensure_project_renders_local(project_id, rec.get("agent3_data"))
    except Exception:
        pass

    plan = resolve_channel_localization_plan(
        str(rec.get("target_channel_id") or ""),
        str(rec.get("target_channel_title") or ""),
        language_tone=a1.language_tone,
        niche=a1.niche,
    )
    targets = [c for c in (languages_override or plan["targets"]) if c in GLOBAL_DUB_LANGUAGES and c != plan["primary_code"]]
    fps = int(cfg.fps or 24)
    task_key = f"{project_id}_global_localization"

    manifest = generate_multilang_dub_pack(
        project_id,
        a1,
        a2,
        a3,
        targets,
        generate_thumbnails=generate_thumbnails,
        indian_style="english_mix",
        skip_existing=not force,
        offline_tts_only=offline_tts_only,
        pretranslated_by_lang=pretranslated_by_lang,
        config=cfg,
        db=database,
        task_key=task_key,
        progress_cb=progress_cb,
    )

    manifest["localization_plan"] = plan
    manifest["primary_captions"] = write_primary_language_captions(a1, a2, a3, plan["primary_code"], fps=fps)
    if include_shorts:
        generate_shorts_dub_pack(a1, a3, manifest, targets, fps=fps, skip_existing=not force, offline_tts_only=offline_tts_only, config=cfg)
        if generate_thumbnails:
            generate_localized_short_thumbnails(a1, a3, manifest, targets, force=force)

    dub_root = Path(a3.project_dir) / "dubs"
    manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
    (dub_root / "dub_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    manifest["zip_path"] = str(build_dub_pack_zip(dub_root, manifest))
    (dub_root / "dub_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    langs = manifest.get("languages") or {}
    return {
        "ok": True,
        "project_id": project_id,
        "channel": rec.get("target_channel_title") or "",
        "region": plan["region"],
        "primary_code": plan["primary_code"],
        "targets": targets,
        "languages_done": sorted(c for c in targets if Path(str((langs.get(c) or {}).get("m4a_path") or "")).is_file()),
        "long_thumbnails": sum(1 for c in targets if Path(str((langs.get(c) or {}).get("thumbnail_path") or "")).is_file()),
        "short_thumbnails": sum(1 for c in targets if Path(str((langs.get(c) or {}).get("short_thumbnail_path") or "")).is_file()),
        "shorts_roles": {role: sorted(m.keys()) for role, m in (manifest.get("shorts") or {}).items()},
        "primary_captions": manifest.get("primary_captions") or {},
        "manifest_path": str(dub_root / "dub_manifest.json"),
    }


def maybe_run_auto_localization(
    project_id: str,
    agent3_out: Optional[Agent3Output] = None,
    *,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Optional[Dict[str, Any]]:
    """
    Post-render hook used by the Streamlit app + channel batch runner: generates every regional dub,
    subtitle and thumbnail (long + Shorts) unless disabled in Studio settings (`auto_global_localization=0`).
    Never raises — the rendered video is always kept.
    """
    database = db or get_db()
    cfg = config or OmniStudioConfig()
    if not project_id:
        return None
    try:
        enabled = str(database.get_setting("auto_global_localization", "1") or "1").strip() != "0"
    except Exception:
        enabled = True
    if not enabled:
        return None
    if agent3_out is not None:
        main_p = agent3_out.video_16x9_path if agent3_out.video_format != "short_only" else agent3_out.video_9x16_shorts_path
        if not (main_p and Path(str(main_p)).is_file() and Path(str(main_p)).stat().st_size > 16384):
            return None
    job_kw = dict(
        job_id=f"{project_id}_global_localization",
        project_id=project_id,
        job_type="multilang_dub",
        label="Regional dubs, subtitles & thumbnails",
        scene_index=0,
    )
    try:
        database.upsert_job(**job_kw, status="running", progress_pct=2, message="Generating channel regional pack (long + Shorts)...")
        res = run_channel_global_localization(project_id, config=cfg, db=database)
        database.upsert_job(
            **job_kw,
            status="completed",
            progress_pct=100,
            message=f"Regional pack ready: {len(res.get('languages_done') or [])} languages · Shorts {len(res.get('shorts_roles') or {})}",
        )
        return res
    except Exception as exc:
        logger.warning("Auto global localization skipped for %s: %s", project_id, exc)
        try:
            database.upsert_job(**job_kw, status="failed", progress_pct=100, message=f"Regional pack failed (video is safe): {exc}"[:400])
        except Exception:
            pass
        return None


def run_agent3_with_global_localization(*args: Any, **kwargs: Any) -> Agent3Output:
    """Drop-in replacement for `run_agent3_media_pipeline`: render, then auto-generate the regional pack."""
    from backend.agent3_media_composer import run_agent3_media_pipeline

    out = run_agent3_media_pipeline(*args, **kwargs)
    project_id = str(kwargs.get("project_id") or (args[0] if args else "") or "")
    maybe_run_auto_localization(project_id, out, config=kwargs.get("config"), db=kwargs.get("db"))
    return out

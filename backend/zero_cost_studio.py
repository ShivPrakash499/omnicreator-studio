"""
OMNI STUDIO — $0 Free Creation Studio (`backend/zero_cost_studio.py`)
======================================================================
Zero-cloud-cost, CPU-friendly pipeline utilities:
1. Pure-Python keyword query extractor (`extract_stock_search_queries`)
2. Free HD stock video & photo fetcher (`fetch_free_stock_for_scene`):
   - Pexels Video/Photo API (free key)
   - Pixabay Video/Photo API (free key)
   - Zero-Key Wikimedia Commons & Openverse Image APIs
3. Incremental SQLite-backed batch fetcher (`run_zero_cost_stock_batch`)
4. OpenShorts-style local FFmpeg viral clipper (`extract_viral_shorts_from_long_video`)
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import imageio_ffmpeg
import requests
from PIL import Image

from backend.schemas import Agent1Output, Agent2Output, SceneClipSpec
from render_engine.subtitle_engine import TimedWord, extract_scene_word_timestamps, write_active_highlight_ass_file

logger = logging.getLogger("omni_studio.zero_cost")

_HTTP_HEADERS = {
    "User-Agent": "OmniCreatorStudio/1.0 (+https://github.com/ShivPrakash499/omnicreator-studio)",
}

_STOP_AND_CINEMA_WORDS = {
    "a", "an", "the", "and", "or", "but", "of", "in", "on", "at", "to", "for", "from", "with", "by", "as",
    "is", "are", "was", "were", "be", "been", "being", "into", "over", "under", "through", "across", "near",
    "this", "that", "these", "those", "it", "its", "his", "her", "their", "our", "your", "there", "where",
    "while", "during", "after", "before", "around", "about", "amid", "among", "against",
    # Camera / film / prompt jargon to strip before stock search
    "cinematic", "cinema", "anamorphic", "35mm", "50mm", "85mm", "24mm", "lens", "shot", "tracking", "dolly",
    "pan", "tilt", "zoom", "wide", "medium", "close", "closeup", "aerial", "drone", "camera", "tripod", "crew",
    "photorealistic", "hyperreal", "hyper", "realistic", "ultra", "detailed", "8k", "4k", "hd", "uhd", "hdr",
    "volumetric", "chiaroscuro", "bokeh", "shallow", "depth", "field", "aspect", "ratio", "widescreen", "frame",
    "unbroken", "continuous", "micro", "motion", "slow", "fast", "rim", "lighting", "lit", "dramatic",
    "theatrical", "prestige", "film", "grade", "graded", "color", "palette", "scene", "visual", "style",
    "ambient", "sound", "audio", "sfx", "foley", "music", "narration", "text", "watermark", "watermarks",
    "no", "zero", "without", "only", "lived", "natural", "epic", "rich", "deep", "warm", "soft", "bright",
    "golden", "hour", "twilight", "moody", "atmospheric", "shadows", "shadow", "rays", "beams", "glowing", "glow",
}

_NICHE_STOCK_FALLBACKS: Dict[str, str] = {
    "Education": "science laboratory physics universe",
    "Finance & Investing": "stock market city skyline",
    "AI & Future Tech": "futuristic technology circuit light",
    "Gadgets & Reviews": "modern technology hardware studio",
    "Business & Startups": "modern office glass architecture",
    "History & Geopolitics": "ancient architecture world monument",
    "Stories & Mysteries": "misty forest night mystery",
    "Religious & Devotional": "indian temple oil lamps",
    "Entertainment & Pop Culture": "concert stage spotlight crowd",
    "Science & Space": "galaxy nebula stars cosmos",
    "Health & Psychology": "meditation calm nature sunrise",
}


def _clean_english_tokens(text: str) -> List[str]:
    ascii_only = re.sub(r"[^\x00-\x7F]+", " ", text or "")
    raw_tokens = re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,}", ascii_only)
    out: List[str] = []
    seen = set()
    for tok in raw_tokens:
        low = tok.lower().strip("-")
        if len(low) < 3 or low in _STOP_AND_CINEMA_WORDS or low in seen:
            continue
        seen.add(low)
        out.append(low)
    return out


def extract_stock_search_queries(
    scene: SceneClipSpec,
    *,
    topic: str = "",
    niche: str = "",
) -> List[str]:
    """
    Pure-Python keyword extractor (zero LLM calls) returning 3 ranked English queries
    suitable for Pexels, Pixabay, Wikimedia Commons, and Openverse.
    """
    prompt_tokens = _clean_english_tokens(scene.visual_prompt_veo_omni or "")
    chapter_tokens = _clean_english_tokens(scene.chapter_label or "")
    topic_tokens = _clean_english_tokens(topic or "")
    vo_tokens = _clean_english_tokens(scene.voiceover_text or "")

    q1_words = prompt_tokens[:4] or vo_tokens[:4]
    q1 = " ".join(q1_words).strip()

    combined_ctx: List[str] = []
    for w in chapter_tokens + topic_tokens + prompt_tokens:
        if w not in combined_ctx:
            combined_ctx.append(w)
        if len(combined_ctx) >= 3:
            break
    q2 = " ".join(combined_ctx).strip()

    q3 = _NICHE_STOCK_FALLBACKS.get(niche, "").strip() or (
        " ".join(topic_tokens[:3]).strip() if topic_tokens else "dramatic nature landscape"
    )

    queries: List[str] = []
    for q in (q1, q2, q3):
        cleaned = re.sub(r"\s+", " ", q).strip()
        if cleaned and cleaned not in queries:
            queries.append(cleaned)
    return queries or ["dramatic nature landscape"]


def _verify_image_file(path: Path, *, min_w: int = 800, min_h: int = 450) -> bool:
    if not path.exists() or path.stat().st_size < 16384:
        return False
    try:
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im2:
            w, h = im2.size
            if w < min_w or h < min_h:
                return False
        from backend.agent3_media_composer import is_python_fallback_plate

        if is_python_fallback_plate(path):
            return False
        return True
    except Exception:
        return False


def _download_binary(url: str, dst: Path, *, headers: Optional[Dict[str, str]] = None, max_bytes: int = 40 * 1024 * 1024) -> bool:
    req_hdrs = dict(_HTTP_HEADERS)
    if headers:
        req_hdrs.update(headers)
    tmp = dst.with_suffix(dst.suffix + ".part")
    try:
        with requests.get(url, headers=req_hdrs, stream=True, timeout=45) as resp:
            resp.raise_for_status()
            written = 0
            with open(tmp, "wb") as f:
                for chunk in resp.iter_content(chunk_size=262144):
                    if not chunk:
                        continue
                    written += len(chunk)
                    if written > max_bytes:
                        tmp.unlink(missing_ok=True)
                        return False
                    f.write(chunk)
        if written < 16384:
            tmp.unlink(missing_ok=True)
            return False
        tmp.replace(dst)
        return True
    except Exception as exc:
        logger.debug("Stock download failed (%s): %s", url, exc)
        tmp.unlink(missing_ok=True)
        return False


def _try_pexels_video(
    query: str,
    scene: SceneClipSpec,
    output_dir: Path,
    *,
    aspect_ratio: str,
    api_key: str,
    used_asset_ids: set,
) -> Optional[Tuple[Path, str]]:
    if not api_key:
        return None
    orientation = "landscape" if aspect_ratio == "16:9" else "portrait"
    try:
        resp = requests.get(
            "https://api.pexels.com/videos/search",
            headers={**_HTTP_HEADERS, "Authorization": api_key},
            params={"query": query, "orientation": orientation, "per_page": 8},
            timeout=15,
        )
        resp.raise_for_status()
        videos = resp.json().get("videos") or []
    except Exception as exc:
        logger.debug("Pexels video search skipped (%s): %s", query, exc)
        return None

    for v in videos:
        vid_id = f"pexels_vid:{v.get('id')}"
        if vid_id in used_asset_ids:
            continue
        files = [f for f in (v.get("video_files") or []) if f.get("file_type") == "video/mp4" and f.get("link")]
        # Prefer 720p–1080p MP4
        hd_files = [f for f in files if 640 <= int(f.get("width") or 0) <= 2160]
        candidates = sorted(hd_files or files, key=lambda x: abs(int(x.get("width") or 1280) - 1280))
        for vf in candidates:
            dst = output_dir / f"scene_{scene.scene_index:03d}_stock_pexels.mp4"
            if _download_binary(str(vf["link"]), dst, max_bytes=35 * 1024 * 1024):
                used_asset_ids.add(vid_id)
                return dst, f"pexels_video({query})"
    return None


def _try_pixabay_video(
    query: str,
    scene: SceneClipSpec,
    output_dir: Path,
    *,
    api_key: str,
    used_asset_ids: set,
) -> Optional[Tuple[Path, str]]:
    if not api_key:
        return None
    try:
        resp = requests.get(
            "https://pixabay.com/api/videos/",
            headers=_HTTP_HEADERS,
            params={"key": api_key, "q": query, "per_page": 8, "safesearch": "true"},
            timeout=15,
        )
        resp.raise_for_status()
        hits = resp.json().get("hits") or []
    except Exception as exc:
        logger.debug("Pixabay video search skipped (%s): %s", query, exc)
        return None

    for h in hits:
        vid_id = f"pixabay_vid:{h.get('id')}"
        if vid_id in used_asset_ids:
            continue
        vids = h.get("videos") or {}
        for tier in ("medium", "large", "small"):
            entry = vids.get(tier) or {}
            url = entry.get("url")
            size_b = int(entry.get("size") or 0)
            if not url or (size_b and size_b > 35 * 1024 * 1024):
                continue
            dst = output_dir / f"scene_{scene.scene_index:03d}_stock_pixabay.mp4"
            if _download_binary(str(url), dst, max_bytes=35 * 1024 * 1024):
                used_asset_ids.add(vid_id)
                return dst, f"pixabay_video({query})"
    return None


def _try_pexels_photo(
    query: str,
    scene: SceneClipSpec,
    output_dir: Path,
    *,
    aspect_ratio: str,
    api_key: str,
    used_asset_ids: set,
) -> Optional[Tuple[Path, str]]:
    if not api_key:
        return None
    orientation = "landscape" if aspect_ratio == "16:9" else "portrait"
    try:
        resp = requests.get(
            "https://api.pexels.com/v1/search",
            headers={**_HTTP_HEADERS, "Authorization": api_key},
            params={"query": query, "orientation": orientation, "per_page": 8},
            timeout=15,
        )
        resp.raise_for_status()
        photos = resp.json().get("photos") or []
    except Exception as exc:
        logger.debug("Pexels photo search skipped (%s): %s", query, exc)
        return None

    for ph in photos:
        ph_id = f"pexels_img:{ph.get('id')}"
        if ph_id in used_asset_ids:
            continue
        src = ph.get("src") or {}
        img_url = src.get("large2x") or src.get("landscape" if aspect_ratio == "16:9" else "portrait") or src.get("original")
        if not img_url:
            continue
        dst = output_dir / f"scene_{scene.scene_index:03d}_stock_pexels.jpg"
        if _download_binary(str(img_url), dst, max_bytes=15 * 1024 * 1024) and _verify_image_file(dst):
            used_asset_ids.add(ph_id)
            return dst, f"pexels_photo({query})"
        dst.unlink(missing_ok=True)
    return None


def _try_pixabay_photo(
    query: str,
    scene: SceneClipSpec,
    output_dir: Path,
    *,
    aspect_ratio: str,
    api_key: str,
    used_asset_ids: set,
) -> Optional[Tuple[Path, str]]:
    if not api_key:
        return None
    orientation = "horizontal" if aspect_ratio == "16:9" else "vertical"
    try:
        resp = requests.get(
            "https://pixabay.com/api/",
            headers=_HTTP_HEADERS,
            params={
                "key": api_key,
                "q": query,
                "image_type": "photo",
                "orientation": orientation,
                "per_page": 8,
                "safesearch": "true",
            },
            timeout=15,
        )
        resp.raise_for_status()
        hits = resp.json().get("hits") or []
    except Exception as exc:
        logger.debug("Pixabay photo search skipped (%s): %s", query, exc)
        return None

    for h in hits:
        ph_id = f"pixabay_img:{h.get('id')}"
        if ph_id in used_asset_ids:
            continue
        img_url = h.get("largeImageURL") or h.get("fullHDURL") or h.get("webformatURL")
        if not img_url:
            continue
        dst = output_dir / f"scene_{scene.scene_index:03d}_stock_pixabay.jpg"
        if _download_binary(str(img_url), dst, max_bytes=15 * 1024 * 1024) and _verify_image_file(dst):
            used_asset_ids.add(ph_id)
            return dst, f"pixabay_photo({query})"
        dst.unlink(missing_ok=True)
    return None


def _try_wikimedia_commons(
    query: str,
    scene: SceneClipSpec,
    output_dir: Path,
    *,
    aspect_ratio: str,
    used_asset_ids: set,
) -> Optional[Tuple[Path, str]]:
    try:
        resp = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            headers=_HTTP_HEADERS,
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": query,
                "gsrnamespace": 6,
                "gsrlimit": 12,
                "prop": "imageinfo",
                "iiprop": "url|size|mime",
                "iiurlwidth": 1920,
                "format": "json",
            },
            timeout=15,
        )
        resp.raise_for_status()
        pages = (resp.json().get("query") or {}).get("pages") or {}
    except Exception as exc:
        logger.debug("Wikimedia search skipped (%s): %s", query, exc)
        return None

    for page_id, page in pages.items():
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        mime = str(info.get("mime") or "").lower()
        if mime not in ("image/jpeg", "image/png"):
            continue
        w = int(info.get("width") or 0)
        h = int(info.get("height") or 0)
        if w < 900 or h < 500:
            continue
        if aspect_ratio == "16:9" and w < h * 1.1:
            continue
        asset_id = f"wikimedia:{page_id}"
        if asset_id in used_asset_ids:
            continue
        url = info.get("thumburl") or info.get("url")
        if not url:
            continue
        ext = ".png" if mime == "image/png" else ".jpg"
        dst = output_dir / f"scene_{scene.scene_index:03d}_stock_wikimedia{ext}"
        if _download_binary(str(url), dst, max_bytes=15 * 1024 * 1024) and _verify_image_file(dst):
            used_asset_ids.add(asset_id)
            return dst, f"wikimedia_commons({query})"
        dst.unlink(missing_ok=True)
    return None


def _try_openverse_image(
    query: str,
    scene: SceneClipSpec,
    output_dir: Path,
    *,
    aspect_ratio: str,
    used_asset_ids: set,
) -> Optional[Tuple[Path, str]]:
    try:
        params: Dict[str, Any] = {"q": query, "page_size": 10}
        if aspect_ratio == "16:9":
            params["aspect_ratio"] = "wide"
        resp = requests.get(
            "https://api.openverse.org/v1/images/",
            headers=_HTTP_HEADERS,
            params=params,
            timeout=15,
        )
        resp.raise_for_status()
        results = resp.json().get("results") or []
    except Exception as exc:
        logger.debug("Openverse search skipped (%s): %s", query, exc)
        return None

    for r in results:
        oid = f"openverse:{r.get('id') or r.get('url')}"
        if oid in used_asset_ids:
            continue
        w = int(r.get("width") or 0)
        h = int(r.get("height") or 0)
        if w and h and (w < 850 or h < 480):
            continue
        url = r.get("url")
        if not url:
            continue
        dst = output_dir / f"scene_{scene.scene_index:03d}_stock_openverse.jpg"
        if _download_binary(str(url), dst, max_bytes=15 * 1024 * 1024) and _verify_image_file(dst):
            used_asset_ids.add(oid)
            return dst, f"openverse_image({query})"
        dst.unlink(missing_ok=True)
    return None


def fetch_free_stock_for_scene(
    scene: SceneClipSpec,
    output_dir: Path,
    *,
    topic: str = "",
    niche: str = "",
    aspect_ratio: str = "16:9",
    prefer_video: bool = True,
    pexels_api_key: str = "",
    pixabay_api_key: str = "",
    used_asset_ids: Optional[set] = None,
) -> Tuple[Path, str]:
    """
    Fetches one genuine photographic photo or HD stock video clip for `$0.00` without
    calling any paid API and without ever creating Python geometric placeholder plates.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    used = used_asset_ids if used_asset_ids is not None else set()
    queries = extract_stock_search_queries(scene, topic=topic, niche=niche)

    for q in queries:
        if prefer_video:
            res = _try_pexels_video(q, scene, output_dir, aspect_ratio=aspect_ratio, api_key=pexels_api_key, used_asset_ids=used)
            if res:
                return res
            res = _try_pixabay_video(q, scene, output_dir, api_key=pixabay_api_key, used_asset_ids=used)
            if res:
                return res

        res = _try_pexels_photo(q, scene, output_dir, aspect_ratio=aspect_ratio, api_key=pexels_api_key, used_asset_ids=used)
        if res:
            return res
        res = _try_pixabay_photo(q, scene, output_dir, aspect_ratio=aspect_ratio, api_key=pixabay_api_key, used_asset_ids=used)
        if res:
            return res

    # Zero-key photographic fallbacks
    for q in queries:
        res = _try_wikimedia_commons(q, scene, output_dir, aspect_ratio=aspect_ratio, used_asset_ids=used)
        if res:
            return res
    for q in queries:
        res = _try_openverse_image(q, scene, output_dir, aspect_ratio=aspect_ratio, used_asset_ids=used)
        if res:
            return res

    raise RuntimeError(
        f"Scene {scene.scene_index:02d} ($0 Stock Fetcher): No matching free HD stock clip or photo found for "
        f"queries {queries}. Add a free Pexels/Pixabay API key or upload/generate via Flow Nano Banana 2.1."
    )


def run_zero_cost_stock_batch(
    *,
    project_id: str,
    task_key: str,
    agent1: Agent1Output,
    agent2: Agent2Output,
    custom_dir: Path,
    db: Any = None,
    prefer_video: bool = True,
    skip_attached_scenes: bool = True,
    scene_start: int = 1,
    scene_end: Optional[int] = None,
    pexels_api_key: str = "",
    pixabay_api_key: str = "",
) -> Dict[str, Any]:
    """
    Background worker batch that fills selected/missing scenes with `$0` free stock videos/photos,
    persisting each scene incrementally into SQLite (`agent2_data`).
    """
    custom_dir = Path(custom_dir)
    custom_dir.mkdir(parents=True, exist_ok=True)
    end_s = int(scene_end) if scene_end is not None else len(agent2.scenes)

    def _report(pct: int, msg: str) -> None:
        if db is not None:
            try:
                db.upsert_job(
                    job_id=task_key,
                    project_id=project_id,
                    job_type="zero_cost_visuals",
                    label=f"$0 Stock: {agent2.topic[:28]}",
                    scene_index=0,
                    status="running",
                    progress_pct=max(2, min(99, int(pct))),
                    message=msg,
                )
            except Exception:
                pass

    upd_a2 = agent2.model_dump()
    scenes_by_idx = {int(s["scene_index"]): i for i, s in enumerate(upd_a2["scenes"])}
    targets: List[SceneClipSpec] = []
    for sc in agent2.scenes:
        s_idx = int(sc.scene_index)
        if s_idx < int(scene_start) or s_idx > end_s:
            continue
        has_clip = (
            sc.asset_mode == "custom_upload"
            and bool((sc.custom_asset_path or "").strip())
            and Path(str(sc.custom_asset_path)).exists()
            and Path(str(sc.custom_asset_path)).stat().st_size > 16384
        )
        if skip_attached_scenes and has_clip:
            continue
        targets.append(sc)

    summary: Dict[str, Any] = {
        "scenes_attached": [],
        "scenes_failed": [],
        "sources_used": {},
        "updated_agent2": upd_a2,
    }
    if not targets:
        _report(99, "All selected scenes already have visuals attached!")
        return summary

    used_ids: set = set()
    total = len(targets)
    for idx, sc in enumerate(targets, start=1):
        pct = int(((idx - 1) / float(total)) * 92) + 4
        _report(pct, f"Fetching $0 visual {idx}/{total} (Scene {sc.scene_index:02d})...")
        try:
            asset_path, source_tag = fetch_free_stock_for_scene(
                sc,
                custom_dir,
                topic=agent1.topic,
                niche=agent1.niche,
                aspect_ratio="16:9",
                prefer_video=prefer_video,
                pexels_api_key=pexels_api_key,
                pixabay_api_key=pixabay_api_key,
                used_asset_ids=used_ids,
            )
            pos = scenes_by_idx.get(int(sc.scene_index))
            if pos is not None:
                upd_a2["scenes"][pos]["custom_asset_path"] = str(asset_path)
                upd_a2["scenes"][pos]["asset_mode"] = "custom_upload"
                if db is not None:
                    db.update_project_stage(project_id, agent2_data=upd_a2)
            summary["scenes_attached"].append(int(sc.scene_index))
            summary["sources_used"][int(sc.scene_index)] = source_tag
        except Exception as exc:
            summary["scenes_failed"].append({"scene_index": int(sc.scene_index), "error": str(exc)})

    summary["updated_agent2"] = upd_a2
    _report(99, f"$0 visuals ready: {len(summary['scenes_attached'])}/{total} scenes attached!")
    return summary


# ==============================================================================
# OPENSHORTS-STYLE AUTO-CLIPPER (Long 16:9 -> 1–5 Viral 9:16 Shorts, $0 Local FFmpeg)
# ==============================================================================
def _probe_duration_sec(video_path: Path) -> float:
    from backend.agent3_media_composer import _probe_video_duration_sec

    return _probe_video_duration_sec(video_path)


def _select_highlight_windows(
    total_dur: float,
    num_shorts: int,
    clip_dur: float,
    agent2: Optional[Agent2Output] = None,
) -> List[Tuple[float, float, str]]:
    """Returns non-overlapping `(start_sec, duration_sec, label)` windows for viral Shorts."""
    num_shorts = max(1, min(5, int(num_shorts)))
    eff_clip_dur = min(max(8.0, float(clip_dur)), max(8.0, total_dur))

    candidates: List[Tuple[float, str]] = []
    if agent2 and agent2.scenes and total_dur > 0:
        est_tot = max(1.0, float(sum(max(3.0, float(s.duration_sec)) for s in agent2.scenes)))
        cursor = 0.0
        for sc in agent2.scenes:
            sc_start = (cursor / est_tot) * total_dur
            cursor += max(3.0, float(sc.duration_sec))
            if sc.beat_phase in ("Visual_Hook_0_45s", "Climax_Aha", "Proof_Twist"):
                candidates.append((max(0.0, min(total_dur - eff_clip_dur, sc_start)), sc.chapter_label or sc.beat_phase))

    picked: List[Tuple[float, float, str]] = []
    min_gap = eff_clip_dur * 0.75
    for st_sec, lbl in candidates:
        if any(abs(st_sec - p[0]) < min_gap for p in picked):
            continue
        picked.append((round(st_sec, 2), round(eff_clip_dur, 2), lbl))
        if len(picked) >= num_shorts:
            return picked

    # Fill any remaining slots evenly across total duration
    usable_span = max(0.0, total_dur - eff_clip_dur)
    slots = max(1, num_shorts)
    for k in range(num_shorts):
        if len(picked) >= num_shorts:
            break
        frac = 0.0 if slots == 1 else (k / float(max(1, slots - 1)))
        cand_st = round(frac * usable_span, 2)
        if any(abs(cand_st - p[0]) < min_gap for p in picked) and usable_span >= eff_clip_dur:
            cand_st = round(min(usable_span, max((p[0] + eff_clip_dur for p in picked), default=0.0)), 2)
        picked.append((cand_st, round(eff_clip_dur, 2), f"Highlight #{len(picked) + 1}"))
    return picked[:num_shorts]


def extract_viral_shorts_from_long_video(
    source_video_path: Path,
    output_dir: Path,
    *,
    agent2: Optional[Agent2Output] = None,
    num_shorts: int = 3,
    clip_duration_sec: float = 25.0,
    framing_mode: str = "center_crop",
    burn_captions: bool = True,
    fps: int = 24,
) -> List[Dict[str, Any]]:
    """
    OpenShorts-style `$0` local FFmpeg clipper converting a 16:9 long-form video into
    1–5 vertical `1080x1920` (9:16) YouTube Shorts/Reels clips.
    Supports `center_crop` and `blur_pillar` framing modes + optional `.ass` captions.
    """
    src = Path(source_video_path)
    if not src.exists() or src.stat().st_size < 16384:
        raise FileNotFoundError(f"Long video file not found: {src}")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    total_dur = _probe_duration_sec(src)
    if total_dur < 6.0:
        raise RuntimeError(f"Source video too short ({total_dur:.1f}s) for Shorts extraction.")

    windows = _select_highlight_windows(total_dur, num_shorts, clip_duration_sec, agent2=agent2)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    results: List[Dict[str, Any]] = []

    # Precompute cumulative scene narration timeline when agent2 is provided
    scene_spans: List[Tuple[float, float, SceneClipSpec]] = []
    if agent2 and agent2.scenes:
        est_tot = max(1.0, float(sum(max(3.0, float(s.duration_sec)) for s in agent2.scenes)))
        acc = 0.0
        for sc in agent2.scenes:
            s_t0 = (acc / est_tot) * total_dur
            acc += max(3.0, float(sc.duration_sec))
            s_t1 = (acc / est_tot) * total_dur
            scene_spans.append((s_t0, s_t1, sc))

    for idx, (start_s, dur_s, lbl) in enumerate(windows, start=1):
        out_mp4 = output_dir / f"openshort_{idx:02d}.mp4"
        ass_path: Optional[Path] = None
        if burn_captions and scene_spans:
            win_end = start_s + dur_s
            snippet_parts = [
                sc.voiceover_text.strip()
                for (t0, t1, sc) in scene_spans
                if t1 > start_s and t0 < win_end and (sc.voiceover_text or "").strip()
            ]
            if snippet_parts:
                ass_path = output_dir / f"_openshort_{idx:02d}.ass"
                words: List[TimedWord] = extract_scene_word_timestamps(
                    src,
                    " ".join(snippet_parts[:3]),
                    scene_start_offset_sec=0.0,
                    scene_duration_sec=dur_s,
                    scene_id=idx,
                    use_cloud_transcribe=False,
                )
                write_active_highlight_ass_file(words, ass_path, aspect_ratio="9:16")

        if framing_mode == "blur_pillar":
            base_vf = (
                "[0:v]split=2[bg][fg];"
                "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=22:8[bgb];"
                "[fg]scale=1080:-2[fgc];"
                "[bgb][fgc]overlay=(W-w)/2:(H-h)/2,fps={fps},format=yuv420p"
            ).format(fps=fps)
            use_filter_complex = True
        else:
            base_vf = (
                f"scale=1080:1920:force_original_aspect_ratio=increase,"
                f"crop=1080:1920,setsar=1,fps={fps},format=yuv420p"
            )
            use_filter_complex = False

        if ass_path and ass_path.exists():
            from backend.agent3_media_composer import _ffmpeg_ass_filter_escape

            esc_ass = _ffmpeg_ass_filter_escape(ass_path)
            if use_filter_complex:
                filter_expr = f"{base_vf},ass='{esc_ass}'[vout]"
            else:
                base_vf = f"{base_vf},ass='{esc_ass}'"
        elif use_filter_complex:
            filter_expr = f"{base_vf}[vout]"

        cmd = [
            ffmpeg_exe,
            "-y",
            "-ss", f"{start_s:.3f}",
            "-t", f"{dur_s:.3f}",
            "-i", str(src),
        ]
        if use_filter_complex:
            cmd.extend(["-filter_complex", filter_expr, "-map", "[vout]", "-map", "0:a?"])
        else:
            cmd.extend(["-vf", base_vf])
        cmd.extend([
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "20",
            "-c:a", "aac",
            "-b:a", "128k",
            "-movflags", "+faststart",
            str(out_mp4),
        ])
        subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if ass_path and ass_path.exists():
            ass_path.unlink(missing_ok=True)
        results.append(
            {
                "path": str(out_mp4),
                "title": f"Short #{idx:02d} — {lbl}",
                "start_sec": start_s,
                "duration_sec": dur_s,
            }
        )

    try:
        (output_dir / "openshorts_manifest.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as m_exc:
        logger.debug("Could not write OpenShorts manifest: %s", m_exc)

    return results

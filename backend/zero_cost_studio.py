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
import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import imageio_ffmpeg
import requests
from PIL import Image, ImageEnhance, ImageFilter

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
    "1920s Crime Saga (Peaky Blinders)": "1920s vintage cobblestone street",
    "Prison Escape Thriller (Prison Break)": "prison iron bars corridor",
    "Medieval Dynasty & Empire": "medieval stone castle fortress",
    "Modern Heist & Underworld": "night city alley noir",
}

_HINDI_AND_ENTITY_SUBJECT_MAP: List[Tuple[Tuple[str, ...], str]] = [
    (("पंचमुखी हनुमान", "panchmukhi hanuman", "panchamukhi hanuman", "पांच मुखों", "पञ्चमुखी"), "Panchmukhi Hanuman"),
    (("हनुमान", "बजरंगबली", "मारुति", "अंजनी", "hanuman", "bajrangbali", "anjaneya"), "Lord Hanuman"),
    (("अहिरावण", "ahiravan", "पाताल लोक", "patal lok", "patal"), "Patal Lok temple"),
    (("महादेव", "शिव", "भोलेनाथ", "केदारनाथ", "shiva", "mahadev", "shankar"), "Lord Shiva"),
    (("कृष्ण", "kanha", "govind", "krishna"), "Lord Krishna"),
    (("राम", "श्री राम", "ramayana", "ayodhya", "rama"), "Lord Rama"),
    (("गणेश", "ganpati", "ganesha"), "Lord Ganesha"),
    (("दुर्गा", "durga", "माता रानी"), "Goddess Durga"),
    (("काली", "mahakali", "kali"), "Goddess Kali"),
    (("विष्णु", "नारायण", "vishnu", "narayana"), "Lord Vishnu"),
    (("ब्रह्मा", "brahma"), "Lord Brahma"),
    (("शनि", "shani"), "Shani Dev"),
    (("लक्ष्मी", "lakshmi"), "Goddess Lakshmi"),
    (("सरस्वती", "saraswati"), "Goddess Saraswati"),
    (("महाभारत", "mahabharata", "kurukshetra"), "Mahabharata"),
    (("रामायण", "ramayan"), "Ramayana"),
    (("केदारनाथ", "kedarnath"), "Kedarnath temple"),
    (("काशी", "वाराणसी", "varanasi", "kashi"), "Varanasi ghats temple"),
    (("मंदिर", "temple", "mandir", "गरुड़", "गदा", "diya", "lamps"), "ancient hindu temple"),
    (("गुफा", "cave", "tunnel"), "ancient stone cave"),
    (("peaky", "1920", "birmingham", "tweed", "flat cap"), "1920s vintage street"),
    (("prison", "cellblock", "penitentiary", "bars", "jail"), "prison cell bars"),
]

_GENERIC_NATURE_NOISE_TAGS = {
    "tree", "trees", "leaf", "leaves", "pine", "forest", "woods", "grass", "flower",
    "flowers", "plant", "foliage", "meadow", "branch", "moss", "fern", "mountain",
    "mountains", "hill", "hills", "valley", "hiking", "trail", "woodland", "shrub",
}


def _extract_mapped_entities(text: str) -> List[str]:
    low = (text or "").lower()
    if not low.strip():
        return []
    found: List[str] = []
    for triggers, eng_label in _HINDI_AND_ENTITY_SUBJECT_MAP:
        if any(t in low for t in triggers):
            if eng_label not in found:
                found.append(eng_label)
    return found


def suggest_stock_subject_lock(
    agent1: Optional[Agent1Output],
    agent2: Optional[Agent2Output] = None,
) -> str:
    """
    Detects the core recurring deity/character/entity (English or Hindi Devanagari) from
    Storyboard & Script so `$0` Free Stock locks onto relevant character artwork & temples.
    """
    chunks: List[str] = []
    if agent1 is not None:
        chunks.extend([
            agent1.topic or "",
            agent1.selected_title or "",
            agent1.thumbnail_badge_label or "",
            agent1.thumbnail_graphic_concept or "",
            agent1.character_bible or "",
        ])
    if agent2 is not None:
        chunks.append(agent2.topic or "")
        for sc in (agent2.scenes or [])[:8]:
            chunks.append(sc.chapter_label or "")
            chunks.append(sc.visual_prompt_veo_omni or "")

    entities = _extract_mapped_entities(" ".join(chunks))
    # Prefer specific deities/characters over generic environment tags when both exist
    specific = [e for e in entities if e not in ("ancient hindu temple", "ancient stone cave", "Patal Lok temple")]
    chosen = (specific or entities)[:2]
    return ", ".join(chosen)


def _split_subject_lock_phrases(subject_lock: str) -> List[str]:
    parts = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"[,;/|\n]+", subject_lock or "")]
    return [p for p in parts if len(p) >= 2]


def _pixabay_hit_is_relevant(
    tags_str: str,
    query: str,
    subject_tokens: Sequence[str],
) -> bool:
    """
    Rejects off-topic Pixabay hits (e.g., random pine forests/leaves returned on broad keyword
    matches when we are specifically searching for a named character/deity or temple).
    """
    if not subject_tokens:
        return True
    tags_tokens = {
        tok.lower()
        for tok in re.findall(r"[A-Za-z][A-Za-z0-9]{1,}", tags_str or "")
    }
    if not tags_tokens:
        return False

    q_tokens = {
        tok.lower()
        for tok in re.findall(r"[A-Za-z][A-Za-z0-9]{2,}", query or "")
        if tok.lower() not in {"lord", "goddess", "ancient", "hindu", "indian"}
    }
    subj_set = {
        t.lower()
        for t in subject_tokens
        if len(t) >= 3 and t.lower() not in {"lord", "goddess", "ancient", "hindu", "indian"}
    }
    needed = subj_set | q_tokens

    # Exact token overlap with the locked subject or meaningful query noun
    if needed and (tags_tokens & needed):
        return True

    # Reject pure nature scenery hits unless the query itself explicitly asked for nature
    nature_allowed = bool(needed & _GENERIC_NATURE_NOISE_TAGS)
    if not nature_allowed and tags_tokens.issubset(_GENERIC_NATURE_NOISE_TAGS | {"nature", "landscape", "green", "sky", "clouds", "sunset"}):
        return False

    return False


def _frame_image_to_16x9_if_needed(path: Path, aspect_ratio: str) -> None:
    """
    Frames tall/square portrait artwork (common on Wikimedia Commons idols & murals)
    onto a crisp 1920x1080 blurred-self canvas so heads/crowns are never cropped out.
    """
    if aspect_ratio != "16:9":
        return
    try:
        with Image.open(path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            if w <= 0 or h <= 0 or (w / float(h)) >= 1.25:
                return
            bg = rgb.resize((1920, 1080), Image.Resampling.LANCZOS)
            bg = bg.filter(ImageFilter.GaussianBlur(radius=32))
            bg = ImageEnhance.Brightness(bg).enhance(0.38)
            scale = min(1760.0 / float(w), 1020.0 / float(h))
            nw = max(2, int(round(w * scale)))
            nh = max(2, int(round(h * scale)))
            fg = rgb.resize((nw, nh), Image.Resampling.LANCZOS)
            ox = (1920 - nw) // 2
            oy = (1080 - nh) // 2
            bg.paste(fg, (ox, oy))
            fmt = "PNG" if path.suffix.lower() == ".png" else "JPEG"
            save_kw = {"format": fmt} if fmt == "PNG" else {"format": "JPEG", "quality": 92}
            bg.save(path, **save_kw)
    except Exception as exc:
        logger.debug("16:9 portrait framing skipped for %s: %s", path.name, exc)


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
    subject_lock: str = "",
    character_bible: str = "",
) -> List[str]:
    """
    Pure-Python keyword extractor (zero LLM calls) returning ranked English queries
    suitable for Wikimedia Commons, Openverse, Pixabay, and Pexels.
    When `subject_lock` (or character entities) are present, prioritizes character/deity
    artwork/temple queries rotated by `scene_index` so every scene stays on-subject.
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

    locked_phrases = _split_subject_lock_phrases(subject_lock)
    entity_matches = _extract_mapped_entities(
        " ".join([
            topic or "",
            character_bible or "",
            scene.chapter_label or "",
            scene.voiceover_text or "",
            scene.visual_prompt_veo_omni or "",
        ])
    )

    queries: List[str] = []
    if locked_phrases:
        lead = locked_phrases[0]
        alt = locked_phrases[1] if len(locked_phrases) > 1 else lead
        variants = [
            lead,
            alt,
            f"{lead} statue",
            f"{alt} painting",
            f"{lead} temple",
            f"{alt} idol",
            f"{lead} murti",
            "ancient hindu temple oil lamps" if "Religious" in (niche or "") else q3,
        ]
        # Dedup variants preserving order
        dedup_vars: List[str] = []
        for v in variants:
            v_cln = re.sub(r"\s+", " ", v).strip()
            if v_cln and v_cln not in dedup_vars:
                dedup_vars.append(v_cln)
        # Rotate slightly by scene index so every scene gets diverse yet on-character shots
        if len(dedup_vars) > 1:
            rot = (max(1, int(scene.scene_index)) - 1) % min(len(dedup_vars), 5)
            dedup_vars = dedup_vars[rot:] + dedup_vars[:rot]
        for q in dedup_vars + [q1, q2, q3]:
            cleaned = re.sub(r"\s+", " ", q).strip()
            if cleaned and cleaned not in queries:
                queries.append(cleaned)
        return queries[:8]

    # When no explicit subject_lock is passed, preserve prompt-first q1 when English prompt tokens exist,
    # while inserting mapped Hindi/entity subjects immediately after (or first if prompt has no English nouns).
    candidate_list = (
        [q1] + entity_matches + [q2, q3]
        if q1
        else entity_matches + [q2, q3]
    )
    for q in candidate_list:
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
    subject_tokens: Sequence[str] = (),
) -> Optional[Tuple[Path, str]]:
    if not api_key:
        return None
    try:
        resp = requests.get(
            "https://pixabay.com/api/videos/",
            headers=_HTTP_HEADERS,
            params={"key": api_key, "q": query, "per_page": 12, "safesearch": "true"},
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
        if not _pixabay_hit_is_relevant(str(h.get("tags") or ""), query, subject_tokens):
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
    subject_tokens: Sequence[str] = (),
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
                "image_type": "all",
                "orientation": orientation,
                "per_page": 12,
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
        if not _pixabay_hit_is_relevant(str(h.get("tags") or ""), query, subject_tokens):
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
    allow_portrait: bool = False,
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
                "gsrlimit": 30,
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

    candidates: List[Tuple[int, str, str, str]] = []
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
        if allow_portrait:
            if w < 700 or h < 700:
                continue
        else:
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
        is_landscape_rank = 0 if (w >= h * 1.1) else 1
        ext = ".png" if mime == "image/png" else ".jpg"
        candidates.append((is_landscape_rank, asset_id, str(url), ext))

    candidates.sort(key=lambda x: x[0])
    for _, asset_id, url, ext in candidates:
        dst = output_dir / f"scene_{scene.scene_index:03d}_stock_wikimedia{ext}"
        if _download_binary(url, dst, max_bytes=15 * 1024 * 1024) and _verify_image_file(dst, min_w=700, min_h=500):
            if allow_portrait:
                _frame_image_to_16x9_if_needed(dst, aspect_ratio)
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
    allow_portrait: bool = False,
) -> Optional[Tuple[Path, str]]:
    try:
        params: Dict[str, Any] = {"q": query, "page_size": 25}
        if aspect_ratio == "16:9" and not allow_portrait:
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
        if w and h:
            if allow_portrait:
                if w < 700 or h < 700:
                    continue
            elif w < 850 or h < 480:
                continue
        url = r.get("url")
        if not url:
            continue
        dst = output_dir / f"scene_{scene.scene_index:03d}_stock_openverse.jpg"
        if _download_binary(str(url), dst, max_bytes=15 * 1024 * 1024) and _verify_image_file(dst, min_w=700, min_h=480):
            if allow_portrait:
                _frame_image_to_16x9_if_needed(dst, aspect_ratio)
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
    subject_lock: str = "",
    character_bible: str = "",
    used_asset_ids: Optional[set] = None,
) -> Tuple[Path, str]:
    """
    Fetches one genuine photographic photo, deity/character artwork, or HD stock video clip
    for `$0.00` without calling any paid API and without ever creating Python placeholder plates.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    used = used_asset_ids if used_asset_ids is not None else set()
    queries = extract_stock_search_queries(
        scene,
        topic=topic,
        niche=niche,
        subject_lock=subject_lock,
        character_bible=character_bible,
    )

    locked_phrases = _split_subject_lock_phrases(subject_lock)
    mapped_entities = _extract_mapped_entities(
        " ".join([topic or "", character_bible or "", scene.chapter_label or ""])
    )
    has_character_focus = bool(locked_phrases) or bool(mapped_entities)
    subject_tokens = tuple(
        re.findall(r"[A-Za-z][A-Za-z0-9]{2,}", " ".join(locked_phrases + mapped_entities))
    )

    if has_character_focus:
        # Query-by-query character/artwork search so Wikimedia/Openverse character matches
        # beat generic off-topic Pixabay background videos, while still enforcing Pixabay tag filtering.
        for q in queries:
            res = _try_pixabay_photo(
                q, scene, output_dir, aspect_ratio=aspect_ratio,
                api_key=pixabay_api_key, used_asset_ids=used, subject_tokens=subject_tokens,
            )
            if res:
                return res
            res = _try_wikimedia_commons(
                q, scene, output_dir, aspect_ratio=aspect_ratio,
                used_asset_ids=used, allow_portrait=True,
            )
            if res:
                return res
            res = _try_openverse_image(
                q, scene, output_dir, aspect_ratio=aspect_ratio,
                used_asset_ids=used, allow_portrait=True,
            )
            if res:
                return res
            if prefer_video:
                res = _try_pixabay_video(
                    q, scene, output_dir, api_key=pixabay_api_key,
                    used_asset_ids=used, subject_tokens=subject_tokens,
                )
                if res:
                    return res
                res = _try_pexels_video(
                    q, scene, output_dir, aspect_ratio=aspect_ratio,
                    api_key=pexels_api_key, used_asset_ids=used,
                )
                if res:
                    return res
            res = _try_pexels_photo(
                q, scene, output_dir, aspect_ratio=aspect_ratio,
                api_key=pexels_api_key, used_asset_ids=used,
            )
            if res:
                return res
    else:
        for q in queries:
            if prefer_video:
                res = _try_pexels_video(q, scene, output_dir, aspect_ratio=aspect_ratio, api_key=pexels_api_key, used_asset_ids=used)
                if res:
                    return res
                res = _try_pixabay_video(q, scene, output_dir, api_key=pixabay_api_key, used_asset_ids=used, subject_tokens=subject_tokens)
                if res:
                    return res

            res = _try_pexels_photo(q, scene, output_dir, aspect_ratio=aspect_ratio, api_key=pexels_api_key, used_asset_ids=used)
            if res:
                return res
            res = _try_pixabay_photo(q, scene, output_dir, aspect_ratio=aspect_ratio, api_key=pixabay_api_key, used_asset_ids=used, subject_tokens=subject_tokens)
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
        f"queries {queries}. Add a free Pixabay/Pexels key, adjust Character Lock, or generate via Flow Nano Banana 2.1."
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
    subject_lock: str = "",
) -> Dict[str, Any]:
    """
    Background worker batch that fills selected/missing scenes with `$0` free stock videos/photos,
    persisting each scene incrementally into SQLite (`agent2_data`).
    """
    custom_dir = Path(custom_dir)
    custom_dir.mkdir(parents=True, exist_ok=True)
    end_s = int(scene_end) if scene_end is not None else len(agent2.scenes)
    effective_subject = (subject_lock or "").strip() or suggest_stock_subject_lock(agent1, agent2)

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
    stock_ar = "9:16" if getattr(agent1, "video_format", "long_and_short") == "short_only" else "16:9"
    for idx, sc in enumerate(targets, start=1):
        pct = int(((idx - 1) / float(total)) * 92) + 4
        _report(pct, f"Fetching $0 visual {idx}/{total} (Scene {sc.scene_index:02d})...")
        try:
            asset_path, source_tag = fetch_free_stock_for_scene(
                sc,
                custom_dir,
                topic=agent1.topic,
                niche=agent1.niche,
                aspect_ratio=stock_ar,
                prefer_video=prefer_video,
                pexels_api_key=pexels_api_key,
                pixabay_api_key=pixabay_api_key,
                subject_lock=effective_subject,
                character_bible=agent1.character_bible,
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
    subj_note = f" (Subject: {effective_subject})" if effective_subject else ""
    _report(99, f"$0 visuals ready: {len(summary['scenes_attached'])}/{total} scenes attached{subj_note}!")
    return summary


# ==============================================================================
# OPENSHORTS-STYLE AUTO-CLIPPER (Long 16:9 -> 1–5 Viral 9:16 Shorts, $0 Local FFmpeg)
# ==============================================================================
def _probe_duration_sec(video_path: Path) -> float:
    from backend.agent3_media_composer import _probe_video_duration_sec

    return _probe_video_duration_sec(video_path)


def _clean_detail_short_label(
    raw_label: str,
    *,
    scene: Optional[SceneClipSpec] = None,
    fallback_topic: str = "",
    part_idx: int = 1,
) -> str:
    """Produces a punchy, human-readable Detail Short title (never generic 'Scene 4' or 'Core_Act')."""
    generic_re = re.compile(
        r"^(?:scene\s*#?\d*|highlight\s*#?\d*|detail\s*#?\d*|short\s*#?\d*|"
        r"visual_hook_0_45s|core_act|micro_retention_loop|climax_aha|outro_cta|proof_twist)$",
        re.IGNORECASE,
    )
    cand = re.sub(r"\s+", " ", str(raw_label or "")).strip(" -—–:|")
    if cand and not generic_re.match(cand):
        return cand[:82]
    if scene is not None:
        callout = re.sub(r"\s+", " ", str(getattr(scene, "on_screen_callout", "") or "")).strip(" -—–:|")
        if callout and len(callout) >= 6 and not generic_re.match(callout):
            return callout[:82]
        vo = re.sub(r"\s+", " ", str(getattr(scene, "voiceover_text", "") or "")).strip()
        if vo:
            # Take the first crisp sentence/clause as a meaningful title hook
            clause = re.split(r"[.!?।]\s*", vo, maxsplit=1)[0].strip(" -—–:,")
            if len(clause) >= 10:
                return clause[:78]
    topic_clean = re.sub(r"(?i)#shorts\b", "", str(fallback_topic or "")).strip(" -—–:|")
    if topic_clean:
        return f"{topic_clean[:68]} (Part {part_idx})"
    return f"Key Breakdown #{part_idx}"


def _select_highlight_windows(
    total_dur: float,
    num_shorts: int,
    clip_dur: float,
    agent2: Optional[Agent2Output] = None,
    *,
    skip_opening_sec: float = 0.0,
    fallback_topic: str = "",
) -> List[Tuple[float, float, str]]:
    """
    Returns up to 10 non-overlapping `(start_sec, duration_sec, label)` windows for Detail Shorts.
    Deduplicates chapter labels across ALL priorities so 2 Detail Shorts cover genuinely distinct
    concepts/parts of the video (e.g. Core Detail #1 + Deep Climax Detail #2).
    """
    num_shorts = max(1, min(10, int(num_shorts)))
    eff_clip_dur = min(max(8.0, float(clip_dur)), max(8.0, total_dur))
    max_start = max(0.0, total_dur - eff_clip_dur)
    min_start = max(0.0, min(max_start, float(skip_opening_sec or 0.0)))

    candidates: List[Tuple[float, str, Optional[SceneClipSpec]]] = []
    seen_chapters: set = set()
    scene_timeline: List[Tuple[float, float, SceneClipSpec]] = []
    if agent2 and agent2.scenes and total_dur > 0:
        est_tot = max(1.0, float(sum(max(3.0, float(s.duration_sec)) for s in agent2.scenes)))
        cursor = 0.0
        prio1: List[Tuple[float, str, SceneClipSpec]] = []
        prio2: List[Tuple[float, str, SceneClipSpec]] = []
        prio_fallback: List[Tuple[float, str, SceneClipSpec]] = []
        for sc in agent2.scenes:
            sc_start = (cursor / est_tot) * total_dur
            cursor += max(3.0, float(sc.duration_sec))
            sc_end = (cursor / est_tot) * total_dur
            scene_timeline.append((sc_start, sc_end, sc))
            if sc_start < min_start:
                continue
            clamped_st = max(min_start, min(max_start, sc_start))
            raw_lbl = (sc.chapter_label or sc.on_screen_callout or sc.beat_phase or "").strip()
            lbl = _clean_detail_short_label(raw_lbl, scene=sc, fallback_topic=fallback_topic, part_idx=len(prio1) + len(prio2) + 1)
            lbl_key = lbl.lower()
            if sc.beat_phase in ("Climax_Aha", "Micro_Retention_Loop", "Proof_Twist") or (
                skip_opening_sec <= 0.1 and sc.beat_phase == "Visual_Hook_0_45s"
            ):
                if lbl_key not in seen_chapters:
                    seen_chapters.add(lbl_key)
                    prio1.append((clamped_st, lbl, sc))
                else:
                    prio_fallback.append((clamped_st, lbl, sc))
            elif sc.beat_phase == "Core_Act":
                if lbl_key not in seen_chapters:
                    seen_chapters.add(lbl_key)
                    prio2.append((clamped_st, lbl, sc))
                else:
                    prio_fallback.append((clamped_st, lbl, sc))
            else:
                prio_fallback.append((clamped_st, lbl, sc))
        # For the default 2 Detail Shorts on a full video, pair 1 Core Act detail (first half)
        # with 1 Climax/Twist detail (second half) so the 2 Detail Shorts feel distinct & complementary!
        if num_shorts == 2 and prio1 and prio2 and (max_start - min_start) >= eff_clip_dur * 0.9:
            mid_t = min_start + (max_start - min_start) * 0.48
            early_core = [c for c in prio2 if c[0] <= mid_t] or prio2[:1]
            late_peak = [c for c in prio1 if c[0] >= mid_t] or prio1[:1]
            candidates = early_core[:1] + late_peak[:1] + prio1 + prio2 + prio_fallback
        else:
            candidates = prio1 + prio2 + prio_fallback

    picked: List[Tuple[float, float, str]] = []
    picked_lbls: set = set()
    usable_span = max(0.0, max_start - min_start)
    ideal_step = usable_span / float(max(1, num_shorts))
    min_gap = max(4.0, min(eff_clip_dur * 0.72, ideal_step * 0.78)) if usable_span > eff_clip_dur * 0.5 else 0.0

    # Pass 1: enforce BOTH min_gap AND distinct chapter label
    for st_sec, lbl, _sc in candidates:
        if lbl.lower() in picked_lbls:
            continue
        if min_gap > 0 and any(abs(st_sec - p[0]) < min_gap for p in picked):
            continue
        picked.append((round(st_sec, 2), round(eff_clip_dur, 2), lbl))
        picked_lbls.add(lbl.lower())
        if len(picked) >= num_shorts:
            return sorted(picked, key=lambda x: x[0])

    # Pass 2: if not enough unique labels met min_gap, allow distinct timestamps from remaining candidates
    for st_sec, lbl, _sc in candidates:
        if min_gap > 0 and any(abs(st_sec - p[0]) < min_gap for p in picked):
            continue
        final_lbl = lbl if lbl.lower() not in picked_lbls else f"{lbl[:68]} (Part {len(picked) + 1})"
        picked.append((round(st_sec, 2), round(eff_clip_dur, 2), final_lbl))
        picked_lbls.add(final_lbl.lower())
        if len(picked) >= num_shorts:
            return sorted(picked, key=lambda x: x[0])

    # Fill any remaining slots evenly across [min_start, max_start]
    slots = max(1, num_shorts)
    for k in range(slots * 2):
        if len(picked) >= num_shorts:
            break
        frac = 0.0 if slots == 1 else ((k % slots) / float(max(1, slots - 1)))
        cand_st = round(min_start + frac * usable_span, 2)
        if min_gap > 0 and any(abs(cand_st - p[0]) < min_gap for p in picked):
            sorted_pts = sorted([min_start] + [p[0] for p in picked] + [max_start])
            best_gap_mid = cand_st
            best_gap = -1.0
            for a_pt, b_pt in zip(sorted_pts, sorted_pts[1:]):
                if (b_pt - a_pt) > best_gap:
                    best_gap = b_pt - a_pt
                    best_gap_mid = round((a_pt + b_pt) * 0.5, 2)
            cand_st = max(min_start, min(max_start, best_gap_mid))
        nearest_sc: Optional[SceneClipSpec] = None
        raw_extra = ""
        for t0_l, t1_l, sc in scene_timeline:
            if t0_l <= cand_st <= t1_l:
                nearest_sc = sc
                raw_extra = (sc.chapter_label or sc.on_screen_callout or "").strip()
                break
        lbl_extra = _clean_detail_short_label(
            raw_extra,
            scene=nearest_sc,
            fallback_topic=fallback_topic,
            part_idx=len(picked) + 1,
        )
        if lbl_extra.lower() in picked_lbls:
            lbl_extra = f"{lbl_extra[:68]} (Part {len(picked) + 1})"
        picked.append((cand_st, round(eff_clip_dur, 2), lbl_extra))
        picked_lbls.add(lbl_extra.lower())
    return sorted(picked[:num_shorts], key=lambda x: x[0])


def _build_timed_words_from_transcript_window(
    transcript_segments: Sequence[Dict[str, Any]],
    start_sec: float,
    duration_sec: float,
    *,
    scene_id: int = 1,
) -> List[TimedWord]:
    """
    Converts timestamped transcript segments overlapping `[start_sec, start_sec + duration_sec]`
    into clip-local `TimedWord` entries synchronized to the cut 9:16 Short.
    """
    win_start = float(start_sec)
    win_end = win_start + max(1.0, float(duration_sec))
    words: List[TimedWord] = []

    for seg in transcript_segments:
        txt = re.sub(r"\s+", " ", str(seg.get("text") or "")).strip()
        if not txt:
            continue
        s0 = float(seg.get("start") or 0.0)
        s_dur = max(0.3, float(seg.get("duration") or 2.0))
        s1 = s0 + s_dur
        if s1 <= win_start or s0 >= win_end:
            continue

        clamped_start = max(win_start, s0) - win_start
        clamped_end = min(win_end - 0.04, s1) - win_start
        if clamped_end <= clamped_start + 0.08:
            clamped_end = min(duration_sec - 0.04, clamped_start + 0.35)
        tokens = [t for t in txt.split(" ") if t.strip()]
        if not tokens:
            continue

        total_chars = max(1, sum(max(1, len(t)) for t in tokens))
        cursor = clamped_start
        span = max(0.2, clamped_end - clamped_start)
        for idx_t, tok in enumerate(tokens):
            weight = max(1, len(tok)) / float(total_chars)
            w_dur = span * weight
            w_end = clamped_end if idx_t == len(tokens) - 1 else min(clamped_end, cursor + w_dur)
            words.append(
                TimedWord(
                    word=tok,
                    start_sec=round(max(0.0, cursor), 3),
                    end_sec=round(max(cursor + 0.06, w_end), 3),
                    scene_id=scene_id,
                )
            )
            cursor = w_end

    return words


def extract_viral_shorts_from_long_video(
    source_video_path: Path,
    output_dir: Path,
    *,
    agent2: Optional[Agent2Output] = None,
    num_shorts: int = 2,
    clip_duration_sec: float = 35.0,
    framing_mode: str = "center_crop",
    burn_captions: bool = True,
    fps: int = 24,
    custom_windows: Optional[List[Dict[str, Any]]] = None,
    transcript_segments: Optional[List[Dict[str, Any]]] = None,
    source_metadata: Optional[Dict[str, Any]] = None,
    skip_opening_sec: float = 0.0,
    max_workers: int = 3,
    topic_title: str = "",
) -> List[Dict[str, Any]]:
    """
    OpenShorts-style `$0` local parallel FFmpeg clipper converting a 16:9 long-form video into
    1–10 vertical `1080x1920` (9:16) YouTube Shorts/Reels clips.
    Supports optional `custom_windows` (e.g. AI/heatmap Viral Reel Miner moments),
    synced `transcript_segments` captions, and `center_crop` / `blur_pillar` framing.
    """
    src = Path(source_video_path)
    if not src.exists() or src.stat().st_size < 16384:
        raise FileNotFoundError(f"Long video file not found: {src}")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    total_dur = _probe_duration_sec(src)
    if total_dur < 6.0:
        raise RuntimeError(f"Source video too short ({total_dur:.1f}s) for Shorts extraction.")

    window_specs: List[Dict[str, Any]] = []
    if custom_windows:
        for idx_w, cw in enumerate(custom_windows[:10], start=1):
            st_w = max(0.0, min(max(0.0, total_dur - 8.0), float(cw.get("start_sec") or 0.0)))
            d_w = max(8.0, min(total_dur - st_w, float(cw.get("duration_sec") or clip_duration_sec)))
            window_specs.append(
                {
                    "start_sec": round(st_w, 2),
                    "duration_sec": round(d_w, 2),
                    "title": str(cw.get("title") or f"Viral Moment #{idx_w}").strip(),
                    "viral_score": int(cw.get("viral_score") or 85),
                    "hook_reason": str(cw.get("hook_reason") or "").strip(),
                }
            )
    if not window_specs:
        for st_s, dur_s, lbl in _select_highlight_windows(
            total_dur,
            num_shorts,
            clip_duration_sec,
            agent2=agent2,
            skip_opening_sec=skip_opening_sec,
            fallback_topic=topic_title or (source_metadata or {}).get("title", ""),
        ):
            window_specs.append(
                {
                    "start_sec": st_s,
                    "duration_sec": dur_s,
                    "title": lbl,
                    "viral_score": 82,
                    "hook_reason": "",
                }
            )

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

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

    def _extract_one(idx: int, win: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        start_s = float(win["start_sec"])
        dur_s = float(win["duration_sec"])
        lbl = str(win["title"] or f"Highlight #{idx}")
        out_mp4 = output_dir / f"openshort_{idx:02d}.mp4"
        ass_path: Optional[Path] = None
        if burn_captions:
            words: List[TimedWord] = []
            if transcript_segments:
                words = _build_timed_words_from_transcript_window(
                    transcript_segments,
                    start_s,
                    dur_s,
                    scene_id=idx,
                )
            elif scene_spans:
                win_end = start_s + dur_s
                snippet_parts = [
                    sc.voiceover_text.strip()
                    for (t0, t1, sc) in scene_spans
                    if t1 > start_s and t0 < win_end and (sc.voiceover_text or "").strip()
                ]
                if snippet_parts:
                    words = extract_scene_word_timestamps(
                        src,
                        " ".join(snippet_parts[:3]),
                        scene_start_offset_sec=0.0,
                        scene_duration_sec=dur_s,
                        scene_id=idx,
                        use_cloud_transcribe=False,
                    )
            if words:
                ass_path = output_dir / f"_openshort_{idx:02d}.ass"
                write_active_highlight_ass_file(words, ass_path, aspect_ratio="9:16")

        if framing_mode == "blur_pillar":
            # Fast downscale->blur->upscale backdrop (~20x faster than full-HD 8-pass boxblur with even smoother bokeh!)
            base_vf = (
                "[0:v]split=2[bg][fg];"
                "[bg]scale=180:320:force_original_aspect_ratio=increase,crop=180:320,boxblur=4:2,scale=1080:1920:flags=bilinear[bgb];"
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
        ff_threads = str(max(2, (os.cpu_count() or 4) // max(1, min(4, int(max_workers or 3), len(window_specs)))))
        cmd.extend([
            "-threads", ff_threads,
            "-video_track_timescale", "24000",
            "-bf", "0",
            "-g", "24",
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
        from backend.agent4_youtube_publisher import resolve_guaranteed_short_title

        fallback_tp = topic_title or (source_metadata or {}).get("title", "")
        clean_yt_title = resolve_guaranteed_short_title(
            lbl,
            fallback_title=fallback_tp,
            topic=fallback_tp,
        )
        entry: Dict[str, Any] = {
            "path": str(out_mp4),
            "title": f"Detail Short #{idx:02d} — {lbl}",
            "clean_title": clean_yt_title,
            "short_role": f"detail_{idx}",
            "start_sec": start_s,
            "duration_sec": dur_s,
            "viral_score": int(win.get("viral_score") or 82),
            "hook_reason": str(win.get("hook_reason") or "").strip(),
        }
        if source_metadata:
            entry["source_video_id"] = str(source_metadata.get("video_id") or "")
            entry["source_title"] = str(source_metadata.get("title") or "")
            entry["source_url"] = str(source_metadata.get("webpage_url") or "")
        return idx, entry

    eff_workers = max(1, min(4, int(max_workers or 3), len(window_specs)))
    indexed_results: Dict[int, Dict[str, Any]] = {}
    if eff_workers <= 1 or len(window_specs) <= 1:
        for idx, win in enumerate(window_specs, start=1):
            i_out, ent = _extract_one(idx, win)
            indexed_results[i_out] = ent
    else:
        with ThreadPoolExecutor(max_workers=eff_workers) as pool:
            futs = [pool.submit(_extract_one, idx, win) for idx, win in enumerate(window_specs, start=1)]
            for fut in as_completed(futs):
                i_out, ent = fut.result()
                indexed_results[i_out] = ent

    results: List[Dict[str, Any]] = [indexed_results[i] for i in sorted(indexed_results.keys())]

    try:
        (output_dir / "openshorts_manifest.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as m_exc:
        logger.debug("Could not write OpenShorts manifest: %s", m_exc)

    return results

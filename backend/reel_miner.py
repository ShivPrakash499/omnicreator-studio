"""
OMNI STUDIO — YouTube Viral Reel Miner (`backend/reel_miner.py`)
=================================================================
Turns any public YouTube video URL into 1–5 vertical 1080x1920 (9:16) high-retention
Shorts/Reels with synced active-highlight `.ass` captions:
1. Parses any YouTube URL (`watch?v=`, `youtu.be/`, `/shorts/`, `/live/`, `/embed/`)
2. Downloads 720p/1080p MP4 + metadata (chapters, "Most Replayed" heatmap, subtitles) via `yt-dlp`
3. Fetches exact timestamped transcripts via `youtube-transcript-api` (or WebVTT fallback)
4. Scores & selects top non-overlapping viral moments via Gemini (`FAST_AGENT_MODEL`) OR
   a $0 heuristic scorer (Most Replayed heatmap peaks + Hindi/English viral hook cues + chapters)
5. Cuts 9:16 vertical Reels with burned-in synced captions via `extract_viral_shorts_from_long_video`
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import parse_qs, urlparse

import imageio_ffmpeg
from pydantic import BaseModel, Field

from backend.config import (
    FAST_AGENT_MODEL,
    FRONTIER_LLM_MODEL,
    ModelUnavailableError,
    OmniStudioConfig,
    call_interaction_with_fallback,
    get_genai_client,
)
from backend.zero_cost_studio import extract_viral_shorts_from_long_video

logger = logging.getLogger("omni_studio.reel_miner")

_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

_VIRAL_HOOK_WORDS = {
    # English high-retention triggers
    "secret", "truth", "mistake", "never", "always", "why", "shocking", "exposed",
    "Warning", "warning", "real", "reason", "believe", "actually", "proof", "mystery",
    "hidden", "nobody", "stop", "crazy", "impossible", "biggest", "final", "turn",
    "what", "how", "miracle", "story", "fact", "danger", "trap", "Escape", "escape",
    # Hindi / Hinglish high-retention triggers
    "रहस्य", "सच", "क्यों", "गलती", "चमत्कार", "सावधान", "आखिर", "असंभव",
    "सबसे", "खतरनाक", "छुपा", "यकीन", "कहानी", "सबूत", "बड़ा", "हैरान",
    "rahasya", "sach", "kyon", "galti", "chamatkar", "khatarnak", "kahani",
}


class _MinedMomentSpec(BaseModel):
    start_sec: float
    duration_sec: float
    title: str
    hook_reason: str = ""
    viral_score: int = 86


class _MinedMomentList(BaseModel):
    moments: List[_MinedMomentSpec] = Field(default_factory=list)


def extract_youtube_video_id_from_url(url: str) -> str:
    """Extracts the 11-character YouTube video ID from any standard YouTube URL."""
    raw = (url or "").strip()
    if _YT_ID_RE.match(raw):
        return raw
    if not raw:
        raise ValueError("Please enter a valid YouTube video URL.")

    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    host = (parsed.netloc or "").lower().split(":")[0]
    path_parts = [p for p in (parsed.path or "").split("/") if p]

    vid = ""
    if host.endswith("youtu.be") and path_parts:
        vid = path_parts[0]
    elif "youtube.com" in host or "youtube-nocookie.com" in host:
        qs = parse_qs(parsed.query or "")
        if qs.get("v"):
            vid = str(qs["v"][0])
        elif len(path_parts) >= 2 and path_parts[0] in ("shorts", "live", "embed", "v"):
            vid = path_parts[1]

    vid = vid.strip()
    if not _YT_ID_RE.match(vid):
        raise ValueError(f"Could not find a valid 11-character YouTube video ID in URL: {url}")
    return vid


def _vtt_time_to_seconds(ts: str) -> float:
    parts = ts.strip().replace(",", ".").split(":")
    try:
        if len(parts) == 3:
            return float(parts[0]) * 3600.0 + float(parts[1]) * 60.0 + float(parts[2])
        if len(parts) == 2:
            return float(parts[0]) * 60.0 + float(parts[1])
        return float(parts[0])
    except Exception:
        return 0.0


def parse_vtt_to_transcript_segments(vtt_text: str) -> List[Dict[str, Any]]:
    """Parses a WebVTT subtitle string into normalized `{start, duration, text}` segments."""
    segments: List[Dict[str, Any]] = []
    blocks = re.split(r"\r?\n\r?\n+", (vtt_text or "").strip())
    last_text = ""

    for blk in blocks:
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if not lines:
            continue
        if lines[0].startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        time_idx = -1
        for idx_l, ln in enumerate(lines):
            if "-->" in ln:
                time_idx = idx_l
                break
        if time_idx < 0:
            continue
        t_line = lines[time_idx]
        m = re.search(r"(\d{1,2}:?\d{2}:\d{2}[.,]\d+|\d{2}:\d{2}[.,]\d+)\s*-->\s*(\d{1,2}:?\d{2}:\d{2}[.,]\d+|\d{2}:\d{2}[.,]\d+)", t_line)
        if not m:
            continue
        st = _vtt_time_to_seconds(m.group(1))
        en = _vtt_time_to_seconds(m.group(2))
        dur = max(0.3, round(en - st, 3))
        raw_txt = " ".join(lines[time_idx + 1 :])
        # Remove inline VTT tags like <00:00:05.000><c>word</c>
        cleaned = re.sub(r"<[^>]+>", "", raw_txt)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned or cleaned == last_text:
            continue
        last_text = cleaned
        segments.append({"start": round(st, 3), "duration": dur, "text": cleaned})

    return segments


def fetch_youtube_transcript_segments(
    video_id: str,
    *,
    languages: Sequence[str] = ("hi", "en", "en-IN", "en-US"),
    fallback_vtt_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """
    Fetches timestamped transcript segments using `youtube-transcript-api` (supporting both
    v1.x and v0.6 APIs), falling back to a `yt-dlp` `.vtt` file if provided.
    """
    try:
        from youtube_transcript_api import YouTubeTranscriptApi  # type: ignore

        raw_items: Any = None
        api_obj = YouTubeTranscriptApi()
        if hasattr(api_obj, "fetch"):
            fetched = api_obj.fetch(video_id, languages=list(languages))
            raw_items = list(fetched)
        elif hasattr(YouTubeTranscriptApi, "get_transcript"):
            raw_items = YouTubeTranscriptApi.get_transcript(video_id, languages=list(languages))

        norm: List[Dict[str, Any]] = []
        for it in raw_items or []:
            if isinstance(it, dict):
                txt = str(it.get("text") or "").strip()
                st = float(it.get("start") or 0.0)
                dur = max(0.3, float(it.get("duration") or 2.0))
            else:
                txt = str(getattr(it, "text", "") or "").strip()
                st = float(getattr(it, "start", 0.0) or 0.0)
                dur = max(0.3, float(getattr(it, "duration", 2.0) or 2.0))
            txt = re.sub(r"\s+", " ", txt).strip()
            if txt:
                norm.append({"start": round(st, 3), "duration": round(dur, 3), "text": txt})
        if norm:
            return norm
    except Exception as exc:
        logger.debug("youtube-transcript-api skipped for %s: %s", video_id, exc)

    if fallback_vtt_path and Path(fallback_vtt_path).exists():
        try:
            vtt_txt = Path(fallback_vtt_path).read_text(encoding="utf-8", errors="ignore")
            parsed = parse_vtt_to_transcript_segments(vtt_txt)
            if parsed:
                return parsed
        except Exception as v_exc:
            logger.debug("Fallback VTT parse failed for %s: %s", video_id, v_exc)

    return []


def download_youtube_video_for_mining(
    url: str,
    output_dir: Path,
    *,
    max_height: int = 1080,
    cookies_txt_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Downloads a public YouTube video (<=1080p MP4) plus chapters, Most-Replayed heatmap,
    and subtitles into `output_dir` via `yt-dlp`.
    """
    import yt_dlp  # type: ignore

    vid = extract_youtube_video_id_from_url(url)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    canonical_url = f"https://www.youtube.com/watch?v={vid}"
    out_tmpl = str(output_dir / f"yt_{vid}.%(ext)s")

    js_runtimes: Dict[str, Dict[str, Any]] = {}
    venv_deno = Path(sys.executable).parent / "deno"
    deno_bin = str(venv_deno) if venv_deno.exists() else shutil.which("deno")
    node_bin = shutil.which("node") or shutil.which("nodejs")
    if deno_bin:
        js_runtimes["deno"] = {"path": deno_bin}
    if node_bin:
        js_runtimes["node"] = {"path": node_bin}

    ydl_opts: Dict[str, Any] = {
        "format": (
            f"bestvideo*[height<={int(max_height)}][ext=mp4]+bestaudio[ext=m4a]/"
            f"bestvideo*[height<={int(max_height)}]+bestaudio/"
            f"best[height<={int(max_height)}]/"
            f"bestvideo*+bestaudio/best"
        ),
        "outtmpl": out_tmpl,
        "merge_output_format": "mp4",
        "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        # Never embed subtitle fetching into the main video download so HTTP 429 on
        # timedtext captions never aborts downloading the MP4 itself.
        "writesubtitles": False,
        "writeautomaticsub": False,
        "retries": 2,
        "fragment_retries": 3,
        "extractor_retries": 2,
        "remote_components": ["ejs:github"],
    }
    if js_runtimes:
        ydl_opts["js_runtimes"] = js_runtimes
    if cookies_txt_path and Path(cookies_txt_path).exists():
        ydl_opts["cookiefile"] = str(cookies_txt_path)

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(canonical_url, download=True) or {}
    except Exception as exc:
        err_str = str(exc)
        low_err = err_str.lower()
        if "403" in low_err or "forbidden" in low_err:
            raise RuntimeError(
                "YouTube blocked video data download (HTTP 403 Forbidden) from this cloud server IP. "
                "To mine Reels reliably: (1) upload your own browser cookies.txt in the optional panel above, "
                "(2) switch Source Video to '📁 Upload Any Long Video (.mp4 / .mov)' "
                "(you can still paste the YouTube URL for AI viral hooks & synced captions!), "
                "or (3) run Omni Studio locally on your Mac."
            ) from exc
        if "confirm you're not a bot" in low_err or "sign in to confirm" in low_err or "cookies" in low_err:
            raise RuntimeError(
                "YouTube asked this server IP to verify sign-in. Open the optional "
                "'YouTube cookies.txt' panel below to upload your exported browser cookies, "
                "or upload the MP4 video file directly."
            ) from exc
        raise RuntimeError(f"Could not download YouTube video ({vid}): {err_str}") from exc

    video_path = output_dir / f"yt_{vid}.mp4"
    if not video_path.exists() or video_path.stat().st_size < 16384:
        # Fallback scan if yt-dlp merged into another container extension
        cand_vids = sorted(
            [
                p
                for p in output_dir.glob(f"yt_{vid}.*")
                if p.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov") and p.stat().st_size > 16384
            ],
            key=lambda p: p.stat().st_size,
            reverse=True,
        )
        if not cand_vids:
            raise RuntimeError(f"YouTube download finished for {vid}, but no playable video file was created.")
        video_path = cand_vids[0]

    vtt_files = sorted(output_dir.glob(f"yt_{vid}*.vtt"))
    sub_vtt = vtt_files[0] if vtt_files else None

    return {
        "video_id": vid,
        "title": str(info.get("title") or f"YouTube Video {vid}").strip(),
        "channel": str(info.get("channel") or info.get("uploader") or "").strip(),
        "duration_sec": float(info.get("duration") or 0.0),
        "chapters": info.get("chapters") or [],
        "heatmap": info.get("heatmap") or [],
        "video_path": str(video_path),
        "subtitle_vtt_path": str(sub_vtt) if sub_vtt else "",
        "webpage_url": canonical_url,
    }


def _try_download_subtitles_vtt_nonfatal(
    canonical_url: str,
    output_dir: Path,
    vid: str,
    *,
    cookies_txt_path: Optional[Path] = None,
) -> Optional[Path]:
    """
    Best-effort WebVTT subtitle download kept strictly separate from video download so
    YouTube timedtext HTTP 429 rate-limits return `None` instead of crashing Reel extraction.
    """
    try:
        import yt_dlp  # type: ignore

        sub_opts: Dict[str, Any] = {
            "skip_download": True,
            "outtmpl": str(output_dir / f"yt_{vid}.%(ext)s"),
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["hi", "en"],
            "subtitlesformat": "vtt",
            "ignoreerrors": True,
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
        }
        if cookies_txt_path and Path(cookies_txt_path).exists():
            sub_opts["cookiefile"] = str(cookies_txt_path)
        with yt_dlp.YoutubeDL(sub_opts) as ydl:
            ydl.extract_info(canonical_url, download=True)
    except Exception as exc:
        logger.debug("Non-fatal subtitle VTT fetch skipped for %s: %s", vid, exc)

    vtt_files = sorted(output_dir.glob(f"yt_{vid}*.vtt"))
    return vtt_files[0] if vtt_files else None


def _non_overlapping_top(
    candidates: List[Dict[str, Any]],
    num_reels: int,
    clip_dur: float,
    total_dur: float,
) -> List[Dict[str, Any]]:
    picked: List[Dict[str, Any]] = []
    min_gap = max(8.0, clip_dur * 0.72)
    ordered = sorted(candidates, key=lambda c: float(c.get("viral_score") or 0.0), reverse=True)
    for c in ordered:
        st = float(c["start_sec"])
        if any(abs(st - float(p["start_sec"])) < min_gap for p in picked):
            continue
        picked.append(c)
        if len(picked) >= num_reels:
            break

    # Backfill evenly if fewer candidates passed spacing than requested
    if len(picked) < num_reels:
        usable = max(0.0, total_dur - clip_dur)
        slots = max(1, num_reels)
        for k in range(num_reels):
            if len(picked) >= num_reels:
                break
            frac = 0.0 if slots == 1 else (k / float(max(1, slots - 1)))
            cand_st = round(frac * usable, 2)
            if any(abs(cand_st - float(p["start_sec"])) < min_gap for p in picked):
                continue
            picked.append(
                {
                    "start_sec": cand_st,
                    "duration_sec": round(clip_dur, 2),
                    "title": f"Viral Highlight #{len(picked) + 1}",
                    "hook_reason": "Evenly sampled spotlight segment",
                    "viral_score": 76,
                }
            )

    picked.sort(key=lambda c: float(c["start_sec"]))
    return picked[:num_reels]


def score_and_select_viral_windows(
    *,
    total_dur: float,
    num_reels: int = 3,
    clip_dur: float = 30.0,
    title: str = "",
    transcript_segments: Sequence[Dict[str, Any]] = (),
    chapters: Sequence[Dict[str, Any]] = (),
    heatmap: Sequence[Dict[str, Any]] = (),
    use_ai_scoring: bool = True,
    config: Optional[OmniStudioConfig] = None,
) -> Tuple[List[Dict[str, Any]], str]:
    """
    Identifies top `num_reels` non-overlapping viral moments from a long video using:
    1. Gemini transcript viral-hook analysis (`ai_gemini`) when key + transcript exist
    2. $0 Heatmap + Transcript Hook Keyword + Chapter heuristic scorer (`heuristic_0cr`)
    Returns `(windows, scoring_mode)`.
    """
    num_reels = max(1, min(5, int(num_reels)))
    eff_dur = min(max(8.0, float(clip_dur)), max(8.0, float(total_dur)))
    cfg = config or OmniStudioConfig()

    # 1. Try Gemini viral hook scoring over timestamped transcript
    if use_ai_scoring and cfg.has_valid_gemini_key and len(transcript_segments) >= 4:
        try:
            lines: List[str] = []
            char_budget = 0
            step = 1 if len(transcript_segments) <= 220 else max(1, len(transcript_segments) // 200)
            for seg in transcript_segments[::step]:
                st_s = float(seg.get("start") or 0.0)
                txt = re.sub(r"\s+", " ", str(seg.get("text") or "")).strip()
                if not txt:
                    continue
                line = f"[{st_s:.1f}s] {txt}"
                if char_budget + len(line) > 13500:
                    break
                lines.append(line)
                char_budget += len(line) + 1

            hm_note = ""
            if heatmap:
                top_hm = sorted(heatmap, key=lambda h: float(h.get("value") or 0.0), reverse=True)[:5]
                hm_note = "Most Replayed peaks (sec): " + ", ".join(
                    f"{float(h.get('start_time') or 0):.0f}s" for h in top_hm
                )

            prompt = (
                f"You are an expert YouTube Shorts & Instagram Reels viral editor.\n"
                f"Video Title: {title}\nTotal Duration: {total_dur:.1f}s\n{hm_note}\n"
                f"Select the TOP {num_reels} distinct, non-overlapping, self-contained high-retention moments "
                f"(each ~{eff_dur:.0f}s long, within [0, {max(0.0, total_dur - eff_dur):.1f}s]).\n"
                f"Look for: shocking twists, strong emotional/mythological climaxes, bold claims, or curiosity hooks.\n"
                f"Return JSON matching schema `{{\"moments\": [{{\"start_sec\": float, \"duration_sec\": float, "
                f"\"title\": str (max 7 words, catchy Reel title), \"hook_reason\": str, \"viral_score\": int 70..99}}]}}`.\n\n"
                f"Transcript:\n" + "\n".join(lines)
            )
            client = get_genai_client(cfg.gemini_api_key)
            inter = call_interaction_with_fallback(
                client,
                models=[FRONTIER_LLM_MODEL],
                input=prompt,
                response_format=_MinedMomentList.model_json_schema(),
            )
            parsed = _MinedMomentList.model_validate_json(getattr(inter, "output_text", "") or "{}")
            ai_cands: List[Dict[str, Any]] = []
            for m in parsed.moments:
                st = max(0.0, min(max(0.0, total_dur - 8.0), float(m.start_sec)))
                dur = max(10.0, min(min(60.0, eff_dur + 8.0), total_dur - st, float(m.duration_sec or eff_dur)))
                ai_cands.append(
                    {
                        "start_sec": round(st, 2),
                        "duration_sec": round(dur, 2),
                        "title": (m.title or "Viral Hook Moment").strip()[:72],
                        "hook_reason": (m.hook_reason or "High-retention AI hook").strip()[:140],
                        "viral_score": max(70, min(99, int(m.viral_score or 88))),
                    }
                )
            if len(ai_cands) >= min(num_reels, 1):
                return _non_overlapping_top(ai_cands, num_reels, eff_dur, total_dur), "ai_gemini"
        except ModelUnavailableError:
            raise
        except Exception as exc:
            logger.debug("Gemini viral window scoring fell back to $0 heuristic scorer: %s", exc)

    # 2. Zero-cost heuristic scorer: YouTube Most-Replayed Heatmap + Hook Keywords + Chapters
    max_start = max(0.0, total_dur - eff_dur)
    stride = max(6.0, round(eff_dur * 0.4, 1))
    starts: List[float] = []
    cur = 0.0
    while cur <= max_start + 0.01:
        starts.append(round(cur, 2))
        cur += stride
    if not starts:
        starts = [0.0]
    for hm in heatmap:
        t_hm = float(hm.get("start_time") or 0.0) - (eff_dur * 0.2)
        starts.append(round(max(0.0, min(max_start, t_hm)), 2))
    for ch in chapters:
        t_ch = float(ch.get("start_time") or 0.0)
        starts.append(round(max(0.0, min(max_start, t_ch)), 2))

    # Deduplicate near-identical candidate start positions
    unique_starts: List[float] = []
    for st in sorted(starts):
        if not unique_starts or abs(st - unique_starts[-1]) >= 4.0:
            unique_starts.append(st)

    scored_candidates: List[Dict[str, Any]] = []
    for st in unique_starts:
        en = st + eff_dur
        score = 72.0
        reasons: List[str] = []

        # Heatmap intensity ("Most Replayed")
        hm_vals = [
            float(h.get("value") or 0.0)
            for h in heatmap
            if float(h.get("end_time") or h.get("start_time") or 0.0) >= st
            and float(h.get("start_time") or 0.0) <= en
        ]
        if hm_vals:
            peak_hm = max(hm_vals)
            score += peak_hm * 22.0
            if peak_hm >= 0.65:
                reasons.append("Most-Replayed spike")

        # Transcript hook keyword density
        seg_texts = [
            str(seg.get("text") or "")
            for seg in transcript_segments
            if (float(seg.get("start") or 0.0) + float(seg.get("duration") or 1.5)) >= st
            and float(seg.get("start") or 0.0) <= en
        ]
        joined_txt = " ".join(seg_texts)
        low_txt = joined_txt.lower()
        hook_hits = sum(1 for hw in _VIRAL_HOOK_WORDS if hw.lower() in low_txt)
        punct_hits = joined_txt.count("?") + joined_txt.count("!")
        digit_hits = len(re.findall(r"\b\d+\b", joined_txt))
        if hook_hits or punct_hits or digit_hits:
            score += min(16.0, hook_hits * 2.5 + punct_hits * 1.5 + digit_hits * 1.2)
            reasons.append("High-curiosity dialogue")

        # Chapter alignment & clean chapter title
        matched_title = ""
        for ch in chapters:
            ch_st = float(ch.get("start_time") or 0.0)
            if st - 3.0 <= ch_st <= st + 6.0:
                matched_title = str(ch.get("title") or "").strip()
                score += 6.0
                reasons.append("Chapter hook start")
                break

        if not matched_title and seg_texts:
            snippet = re.sub(r"\s+", " ", seg_texts[0]).strip()
            words = snippet.split(" ")[:7]
            matched_title = " ".join(words).rstrip(",.") or ""

        if not matched_title:
            matched_title = f"Highlight ({int(st // 60):02d}:{int(st % 60):02d})"

        # Slight boost to strong opening hook window if nothing else stood out
        if st <= 5.0 and not hm_vals:
            score += 4.0
            reasons.append("Opening hook")

        scored_candidates.append(
            {
                "start_sec": st,
                "duration_sec": round(eff_dur, 2),
                "title": matched_title[:72],
                "hook_reason": " · ".join(reasons) or "Balanced retention moment",
                "viral_score": max(70, min(98, int(round(score)))),
            }
        )

    return _non_overlapping_top(scored_candidates, num_reels, eff_dur, total_dur), "heuristic_0cr"


def mine_viral_reels_from_youtube(
    youtube_url: str,
    output_dir: Path,
    *,
    num_reels: int = 3,
    clip_duration_sec: float = 30.0,
    framing_mode: str = "center_crop",
    burn_captions: bool = True,
    use_ai_scoring: bool = True,
    cookies_txt_path: Optional[Path] = None,
    fps: int = 24,
    config: Optional[OmniStudioConfig] = None,
) -> Dict[str, Any]:
    """
    End-to-end YouTube Reel Miner: downloads YouTube video, fetches transcript & Most-Replayed
    heatmap, picks top viral moments, and cuts 9:16 1080x1920 vertical Reels with synced captions.
    """
    output_dir = Path(output_dir)
    cache_dir = output_dir / "_yt_source_cache"
    dl = download_youtube_video_for_mining(
        youtube_url,
        cache_dir,
        cookies_txt_path=cookies_txt_path,
    )
    video_p = Path(dl["video_path"])
    total_dur = float(dl.get("duration_sec") or 0.0)
    if total_dur <= 1.0:
        from backend.zero_cost_studio import _probe_duration_sec

        total_dur = _probe_duration_sec(video_p)

    vtt_p = Path(dl["subtitle_vtt_path"]) if dl.get("subtitle_vtt_path") else None
    transcript_segs = fetch_youtube_transcript_segments(
        dl["video_id"],
        fallback_vtt_path=vtt_p,
    )
    if not transcript_segs:
        vtt_fallback = _try_download_subtitles_vtt_nonfatal(
            dl["webpage_url"],
            cache_dir,
            dl["video_id"],
            cookies_txt_path=cookies_txt_path,
        )
        if vtt_fallback:
            transcript_segs = fetch_youtube_transcript_segments(
                dl["video_id"],
                fallback_vtt_path=vtt_fallback,
            )

    windows, scoring_mode = score_and_select_viral_windows(
        total_dur=total_dur,
        num_reels=num_reels,
        clip_dur=clip_duration_sec,
        title=dl["title"],
        transcript_segments=transcript_segs,
        chapters=dl.get("chapters") or (),
        heatmap=dl.get("heatmap") or (),
        use_ai_scoring=use_ai_scoring,
        config=config,
    )

    clips = extract_viral_shorts_from_long_video(
        video_p,
        output_dir,
        num_shorts=num_reels,
        clip_duration_sec=clip_duration_sec,
        framing_mode=framing_mode,
        burn_captions=burn_captions,
        fps=fps,
        custom_windows=windows,
        transcript_segments=transcript_segs,
        source_metadata=dl,
    )

    return {
        "video_id": dl["video_id"],
        "source_title": dl["title"],
        "channel": dl["channel"],
        "webpage_url": dl["webpage_url"],
        "duration_sec": total_dur,
        "transcript_count": len(transcript_segs),
        "scoring_mode": scoring_mode,
        "clips": clips,
    }


def mine_viral_reels_from_local_video(
    video_path: Path,
    output_dir: Path,
    *,
    optional_youtube_url: str = "",
    num_reels: int = 3,
    clip_duration_sec: float = 30.0,
    framing_mode: str = "center_crop",
    burn_captions: bool = True,
    use_ai_scoring: bool = True,
    fps: int = 24,
    config: Optional[OmniStudioConfig] = None,
) -> Dict[str, Any]:
    """
    Hybrid Reel Miner for local/uploaded MP4 videos (zero YouTube stream download needed):
    if `optional_youtube_url` is supplied, fetches YouTube transcript segments best-effort
    for AI Viral Hook Scoring + word-synced burned captions, then cuts 9:16 1080x1920 Reels.
    """
    from backend.zero_cost_studio import _probe_duration_sec

    src_p = Path(video_path)
    if not src_p.exists() or src_p.stat().st_size < 16384:
        raise FileNotFoundError(f"Uploaded video file not found: {src_p}")

    output_dir = Path(output_dir)
    total_dur = _probe_duration_sec(src_p)
    if total_dur < 6.0:
        raise RuntimeError(f"Uploaded video too short ({total_dur:.1f}s) for Reels extraction.")

    vid = ""
    webpage_url = ""
    transcript_segs: List[Dict[str, Any]] = []
    if (optional_youtube_url or "").strip():
        try:
            vid = extract_youtube_video_id_from_url(optional_youtube_url)
            webpage_url = f"https://www.youtube.com/watch?v={vid}"
            transcript_segs = fetch_youtube_transcript_segments(vid)
        except Exception as exc:
            logger.debug("Optional YouTube transcript lookup skipped for local MP4: %s", exc)

    src_title = src_p.stem.replace("_", " ").strip() or "Uploaded Video"
    windows, scoring_mode = score_and_select_viral_windows(
        total_dur=total_dur,
        num_reels=num_reels,
        clip_dur=clip_duration_sec,
        title=src_title,
        transcript_segments=transcript_segs,
        use_ai_scoring=use_ai_scoring,
        config=config,
    )

    meta = {
        "video_id": vid,
        "title": src_title,
        "webpage_url": webpage_url,
    }
    clips = extract_viral_shorts_from_long_video(
        src_p,
        output_dir,
        num_shorts=num_reels,
        clip_duration_sec=clip_duration_sec,
        framing_mode=framing_mode,
        burn_captions=burn_captions,
        fps=fps,
        custom_windows=windows,
        transcript_segments=transcript_segs,
        source_metadata=meta,
    )

    return {
        "video_id": vid,
        "source_title": src_title,
        "channel": "",
        "webpage_url": webpage_url,
        "duration_sec": total_dur,
        "transcript_count": len(transcript_segs),
        "scoring_mode": scoring_mode,
        "clips": clips,
    }

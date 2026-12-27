"""
OMNI STUDIO — Per-Channel Video Queue Batch Autopilot (`backend/channel_batch_runner.py`)
=========================================================================================
Generates every pending video in a channel's To-Do Queue sequentially end-to-end
(Agent 1 SEO/Storyboard → Agent 2 Scene Script → Agent 3 Full Media Render → optional
Agent 4 YouTube Publish) using each channel's exact production defaults:
  - 4 US Channels (CoreArc Systems, MacroCurve Finance, VectorLab 3D, Meridian Brief):
      2D/3D Code Motion Studio + Real Natural Earth Maps + Batched 4x Flow Nano Banana plates
  - DharmaGatha (धर्मगाथा):
      Indian Mythic Comic Format (Bheem vs. Duryodhana style: Amar Chitra Katha panels,
      Multi-Character Cast Lock, Motion-Comic Panel FX, Multi-Speaker Hindi Voices,
      Bold Orchestral War/Devotional Score & Real Foley SFX)

Features:
  - Resumes an existing project if a To-Do row already has a `project_id` with saved Stage 1/2 data.
  - Cooperative per-channel cancellation (`Stop After Current Video`) without corrupting in-flight clips.
  - Real-time SQLite progress updates (`generation_queue` + `channel_todo_items` status transitions).
  - Hard Daily Budget Guard compliance (pauses batch immediately on `BudgetLimitExceededError`).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.agent1_seo_storyboard import run_agent1_seo_and_storyboard
from backend.agent2_scene_scripter import run_agent2_scene_scripting
from backend.agent3_media_composer import run_agent3_media_pipeline
from backend.agent4_youtube_publisher import (
    list_user_youtube_playlists,
    run_agent4_youtube_publish,
)
from backend.multilang_dubbing import (
    infer_default_channel_language,
    infer_youtube_default_language,
)
from backend.channel_blueprints import (
    infer_sfx_profile_from_context,
    match_blueprint_for_channel,
)
from backend.config import (
    DEFAULT_BGM_PRESET,
    DEFAULT_CINEMA_PRESET,
    DHARMAGATHA_COMIC_PRESET,
    OmniStudioConfig,
    is_comic_visual_preset,
    is_dharmagatha_channel,
)
from backend.schemas import Agent1Output, Agent2Output, Agent3Output
from backend.threejs_video_engine import (
    auto_recommend_threejs_style,
    infer_channel_visual_theme,
    sanitize_style_for_tutorial,
)
from storage.db import OmniDatabase, get_db
from worker import BudgetLimitExceededError

logger = logging.getLogger("omni_studio.channel_batch_runner")

_CANCEL_LOCK = threading.Lock()
_CANCELLED_CHANNELS: set[str] = set()


def _cancel_setting_key(channel_id: str) -> str:
    return f"channel_batch_cancel_{(channel_id or '').strip()}"


def _state_setting_key(channel_id: str) -> str:
    return f"channel_batch_state_{(channel_id or '').strip()}"


def save_channel_batch_state(
    db: Optional[OmniDatabase],
    channel_id: str,
    *,
    status: str,
    progress_pct: int,
    message: str,
    total_queued: int = 0,
    completed_count: int = 0,
    failed_count: int = 0,
) -> None:
    if db is None or not (channel_id or "").strip():
        return
    payload = {
        "channel_id": channel_id.strip(),
        "status": status,
        "progress_pct": max(0, min(100, int(progress_pct))),
        "message": message,
        "total_queued": int(total_queued),
        "completed_count": int(completed_count),
        "failed_count": int(failed_count),
        "updated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    db.set_setting(_state_setting_key(channel_id), json.dumps(payload, ensure_ascii=False))


def load_channel_batch_state(db: Optional[OmniDatabase], channel_id: str) -> Dict[str, Any]:
    if db is None or not (channel_id or "").strip():
        return {}
    raw = db.get_setting(_state_setting_key(channel_id), "")
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def request_channel_batch_cancel(channel_id: str, db: Optional[OmniDatabase] = None) -> None:
    """Signals an active channel queue batch to stop cleanly after the current video."""
    cid = (channel_id or "").strip()
    if not cid:
        return
    with _CANCEL_LOCK:
        _CANCELLED_CHANNELS.add(cid)
    if db is not None:
        try:
            db.set_setting(_cancel_setting_key(cid), "1")
        except Exception:
            pass


def clear_channel_batch_cancel(channel_id: str, db: Optional[OmniDatabase] = None) -> None:
    cid = (channel_id or "").strip()
    if not cid:
        return
    with _CANCEL_LOCK:
        _CANCELLED_CHANNELS.discard(cid)
    if db is not None:
        try:
            db.set_setting(_cancel_setting_key(cid), "")
        except Exception:
            pass


def is_channel_batch_cancelled(channel_id: str, db: Optional[OmniDatabase] = None) -> bool:
    cid = (channel_id or "").strip()
    if not cid:
        return False
    with _CANCEL_LOCK:
        if cid in _CANCELLED_CHANNELS:
            return True
    if db is not None:
        try:
            return db.get_setting(_cancel_setting_key(cid), "") == "1"
        except Exception:
            pass
    return False


def resolve_channel_batch_defaults(
    channel_id: str,
    channel_title: str,
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """Resolves the complete default production stack (format, engine, voice, BGM, SFX) for any channel."""
    prof = db.get_channel_profile(channel_id) if (db is not None and channel_id) else None
    prof = prof or {}
    bp = match_blueprint_for_channel(channel_id, channel_title) or {}
    is_dg = is_dharmagatha_channel(channel_title) or (bp.get("blueprint_key") == "dharmagatha")

    niche = (
        prof.get("default_niche")
        or bp.get("default_niche")
        or ("Religious & Devotional" if is_dg else "Education")
    ).strip()
    language_tone = (
        prof.get("default_language")
        or bp.get("default_language")
        or ("Hindi (Expressive Storytelling)" if is_dg else infer_default_channel_language(channel_title, niche))
    ).strip()
    bgm_preset = (
        prof.get("default_bgm_preset")
        or bp.get("default_bgm_preset")
        or (
            "⚔️ Epic Mythological & Mahabharata War (Shankh, Pakhawaj, Taiko & Brass)"
            if is_dg
            else DEFAULT_BGM_PRESET
        )
    ).strip()
    sfx_profile = infer_sfx_profile_from_context(
        sfx_profile=str(prof.get("default_sfx_profile") or bp.get("default_sfx_profile") or ""),
        language_tone=language_tone,
        niche=niche,
        bgm_preset=bgm_preset,
    )
    video_engine = (
        prof.get("default_video_engine")
        or bp.get("default_video_engine")
        or ("comic_motion_studio" if is_dg else "code_motion_studio")
    ).strip()
    cinema_preset = str(
        bp.get("default_cinema_preset")
        or (DHARMAGATHA_COMIC_PRESET if is_dg else DEFAULT_CINEMA_PRESET)
    ).strip()
    is_comic_channel = bool(
        is_dg or video_engine == "comic_motion_studio" or is_comic_visual_preset(cinema_preset)
    )
    animation_style = str(
        bp.get("default_animation_style")
        or ("motion_comic_panel_fx" if is_comic_channel else "cinematic_ken_burns_fx")
    ).strip()
    default_minutes = float(prof.get("default_target_minutes") or bp.get("default_target_minutes") or 7.0)

    return {
        "channel_id": channel_id,
        "channel_title": channel_title,
        "blueprint_key": str(bp.get("blueprint_key") or ("dharmagatha" if is_dg else "custom")),
        "is_dharmagatha": is_dg,
        "is_comic_channel": is_comic_channel,
        "niche": niche,
        "language_tone": language_tone,
        "bgm_preset": bgm_preset,
        "sfx_profile": sfx_profile,
        "video_engine": video_engine,
        "cinema_preset": cinema_preset,
        "animation_style": animation_style,
        "default_target_minutes": default_minutes,
        "bgm_duck_db": -7.0 if is_comic_channel else -11.5,
        "use_lyria_bgm_default": is_comic_channel,
        "enable_multi_speaker": is_comic_channel,
    }


def _match_playlist_id(
    playlist_name: str,
    yt_playlists: List[Dict[str, Any]],
) -> str:
    target = (playlist_name or "").strip().lower()
    if not target:
        return "NONE"
    for pl in yt_playlists or []:
        if str(pl.get("title") or "").strip().lower() == target:
            return str(pl.get("id") or "NONE")
    return "NONE"


def run_channel_todo_batch(
    *,
    channel_id: str,
    channel_title: str,
    task_key: str,
    todo_ids: Optional[List[str]] = None,
    include_in_progress: bool = False,
    content_type_filter: str = "all",
    max_videos: Optional[int] = None,
    auto_publish_privacy: str = "none",
    tts_engine_preference: str = "gemini_tts",
    use_nanobanana_backdrops: Optional[bool] = None,
    backdrop_reuse: str = "chapter",
    use_lyria_bgm: Optional[bool] = None,
    parallel_workers: int = 4,
    flow_mcp_url: str = "",
    nano_banana_tier: str = "highest",
    cost_limit_usd: Optional[float] = None,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """
    Executes the full Agent 1 → Agent 2 → Agent 3 (→ optional Agent 4 YouTube Publish)
    autopilot pipeline for every selected To-Do video on `channel_id`.
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    clear_channel_batch_cancel(channel_id, db=database)

    ch_defaults = resolve_channel_batch_defaults(channel_id, channel_title, db=database)
    all_todos = database.list_channel_todos(channel_id)

    allowed_statuses = ("todo", "in_progress") if include_in_progress else ("todo",)
    id_filter = {str(tid).strip() for tid in (todo_ids or []) if str(tid).strip()}
    ctype_filt = (content_type_filter or "all").strip().lower()

    queue_items: List[Dict[str, Any]] = []
    for row in all_todos:
        tid = str(row.get("id") or "")
        st = str(row.get("status") or "todo").strip().lower()
        ctype = str(row.get("content_type") or "long").strip().lower()
        if id_filter:
            if tid not in id_filter:
                continue
        else:
            if st not in allowed_statuses:
                continue
            if ctype_filt in ("long", "short") and ctype != ctype_filt:
                continue
        queue_items.append(row)

    if max_videos is not None and int(max_videos) > 0:
        queue_items = queue_items[: int(max_videos)]

    total = len(queue_items)
    summary: Dict[str, Any] = {
        "channel_id": channel_id,
        "channel_title": channel_title,
        "engine_mode": ch_defaults["video_engine"],
        "total_queued": total,
        "completed": [],
        "failed": [],
        "cancelled": False,
        "budget_paused": False,
    }

    def _report(pct: int, msg: str, status: str = "running") -> None:
        logger.info("[ChannelBatch %s] %d%% — %s", channel_title[:20], pct, msg)
        save_channel_batch_state(
            database,
            channel_id,
            status=status,
            progress_pct=max(1, min(100, int(pct))),
            message=msg,
            total_queued=total,
            completed_count=len(summary["completed"]),
            failed_count=len(summary["failed"]),
        )

    if total == 0:
        _report(100, f"No pending To-Do videos found for {channel_title}.", status="completed")
        database.set_setting(f"channel_batch_last_summary_{channel_id}", json.dumps(summary, ensure_ascii=False))
        return summary

    # Optional playlist ID lookup if publishing directly to a connected UC... YouTube channel
    do_publish = auto_publish_privacy in ("private", "unlisted", "public") and channel_id.startswith("UC")
    yt_playlists: List[Dict[str, Any]] = []
    if do_publish:
        try:
            yt_playlists = list_user_youtube_playlists(cfg, database, channel_id=channel_id)
        except Exception:
            yt_playlists = []

    eff_use_lyria = (
        bool(ch_defaults["use_lyria_bgm_default"] and cfg.has_valid_gemini_key)
        if use_lyria_bgm is None
        else bool(use_lyria_bgm)
    )
    eff_tts = tts_engine_preference if (tts_engine_preference != "gemini_tts" or cfg.has_valid_gemini_key) else "edge_tts"

    _report(
        3,
        f"🚀 Starting Queue Autopilot for {channel_title}: {total} video(s) ({'Mythic Comic Studio' if ch_defaults['is_comic_channel'] else '2D/3D Code Motion Studio'})...",
    )

    for idx, row in enumerate(queue_items, start=1):
        if is_channel_batch_cancelled(channel_id, db=database):
            summary["cancelled"] = True
            _report(
                int(((idx - 1) / float(total)) * 100),
                f"⏹️ Stopped cleanly after {len(summary['completed'])}/{total} video(s).",
                status="completed",
            )
            break

        tid = str(row["id"])
        title = str(row.get("title") or "").strip()
        ctype = "short" if str(row.get("content_type") or "long").strip().lower() == "short" else "long"
        video_format = "short_only" if ctype == "short" else "long_and_short"
        target_minutes = (
            max(0.5, min(2.0, float(row.get("target_minutes") or 0.75)))
            if ctype == "short"
            else max(1.0, min(10.0, float(row.get("target_minutes") or ch_defaults["default_target_minutes"])))
        )
        pl_name = str(row.get("playlist_name") or "").strip()
        pl_id = _match_playlist_id(pl_name, yt_playlists) if do_publish else "NONE"
        base_pct = int(((idx - 1) / float(total)) * 96) + 2
        step_span = max(4, int(94 / float(total)))

        try:
            database.update_channel_todo_status(tid, "in_progress")

            # Reuse existing project if previously partially generated, else create fresh project row
            existing_pid = str(row.get("project_id") or "").strip()
            existing_proj = database.get_project(existing_pid) if existing_pid else None
            if existing_proj:
                pid = existing_pid
            else:
                pid = database.create_project(
                    title,
                    ch_defaults["niche"],
                    ch_defaults["language_tone"],
                    float(target_minutes),
                    video_format=video_format,
                    target_channel_id=channel_id,
                    target_channel_title=channel_title,
                    target_playlist_id=pl_id,
                    target_playlist_title=pl_name or "(No Playlist)",
                )
                database.update_channel_todo_status(tid, "in_progress", project_id=pid)

            # ── STAGE 1: Agent 1 (SEO, Titles & Storyboard) ──
            _report(
                base_pct,
                f"🎬 Video {idx}/{total} ({title[:38]}): Stage 1/3 — Storyboard & SEO...",
            )
            a1_dict = (existing_proj or {}).get("agent1_data")
            if isinstance(a1_dict, dict) and a1_dict.get("storyboard_beats"):
                a1 = Agent1Output.model_validate(a1_dict)
            else:
                a1 = run_agent1_seo_and_storyboard(
                    topic=title,
                    niche=ch_defaults["niche"],
                    language_tone=ch_defaults["language_tone"],
                    target_duration_minutes=float(target_minutes),
                    video_format=video_format,
                    channel_title=channel_title,
                    config=cfg,
                )
                database.update_project_stage(
                    pid,
                    current_step=1,
                    status="step1_ready",
                    agent1_data=a1.model_dump(),
                    target_channel_id=channel_id,
                    target_channel_title=channel_title,
                    target_playlist_id=pl_id,
                    target_playlist_title=pl_name or "(No Playlist)",
                )

            # ── STAGE 2: Agent 2 (Scene-by-Scene Visual & Dialogue Script) ──
            _report(
                base_pct + int(step_span * 0.2),
                f"🎬 Video {idx}/{total} ({title[:38]}): Stage 2/3 — Scene Script & Character Lock...",
            )
            a2_dict = (existing_proj or {}).get("agent2_data")
            if isinstance(a2_dict, dict) and a2_dict.get("scenes"):
                a2 = Agent2Output.model_validate(a2_dict)
            else:
                a2 = run_agent2_scene_scripting(
                    a1,
                    cinema_preset=ch_defaults["cinema_preset"],
                    enable_multi_speaker=bool(ch_defaults["enable_multi_speaker"]),
                    channel_title=channel_title,
                    config=cfg,
                )
                database.update_project_stage(
                    pid,
                    current_step=2,
                    status="step2_ready",
                    agent2_data=a2.model_dump(),
                )

            # ── STAGE 3: Agent 3 (Full Media Render using Channel's Exact Format) ──
            _report(
                base_pct + int(step_span * 0.4),
                f"🎬 Video {idx}/{total} ({title[:38]}): Stage 3/3 — Rendering {'Comic Panels & Voice' if ch_defaults['is_comic_channel'] else '2D/3D Motion & Voice'}...",
            )
            if ch_defaults["is_comic_channel"]:
                # DharmaGatha Bheem-vs-Duryodhana Mythic Comic Pipeline
                render_quality = "ai_keyframes_kenburns" if cfg.has_valid_gemini_key else "fast_studio_preview"
                auto_3js = False
                tj_style = None
                tj_nb = False
            else:
                # 4 US Flagship Channels — 2D/3D Code Motion Studio + Natural Earth Maps + Batched Nano Banana
                render_quality = "zero_cost_studio"
                auto_3js = True
                tj_style = sanitize_style_for_tutorial(
                    auto_recommend_threejs_style(ch_defaults["niche"], channel_title, title),
                    ch_defaults["niche"],
                    title,
                    channel_title,
                )
                tj_nb = (
                    bool(cfg.has_valid_gemini_key)
                    if use_nanobanana_backdrops is None
                    else bool(use_nanobanana_backdrops)
                )

            from backend.config import resolve_topic_aware_bgm_preset

            eff_topic_bgm = resolve_topic_aware_bgm_preset(
                title,
                ch_defaults["bgm_preset"],
                channel_title=channel_title,
                niche=ch_defaults["niche"],
            )
            a3: Agent3Output = run_agent3_media_pipeline(
                project_id=pid,
                agent1=a1,
                agent2=a2,
                render_quality=render_quality,
                force_ai_cinema=True,
                cinema_preset=ch_defaults["cinema_preset"],
                bgm_preset=eff_topic_bgm,
                bgm_duck_db=float(ch_defaults["bgm_duck_db"]),
                enable_channel_intro=bool(ch_defaults.get("is_comic_channel", False)),
                enable_foley_sfx=True,
                burn_subtitles=True,
                reuse_existing_clips=True,
                prefer_fast_local_tts=(eff_tts != "gemini_tts"),
                use_ai_thumbnail=True,
                tts_engine_preference=eff_tts,
                use_lyria_bgm=eff_use_lyria,
                flow_mcp_url=flow_mcp_url,
                image_animation_style=ch_defaults["animation_style"],
                nano_banana_tier=nano_banana_tier,
                parallel_workers=int(max(1, min(6, parallel_workers))),
                extra_shorts_count=0 if video_format == "short_only" else 2,
                extra_short_duration_sec=35.0,
                auto_render_threejs_missing=auto_3js,
                threejs_style_id=tj_style,
                threejs_use_nanobanana_backdrops=tj_nb,
                threejs_backdrop_reuse=str(backdrop_reuse or "pairs"),
                threejs_use_ai_director=bool(cfg.has_valid_gemini_key),
                threejs_generate_custom_js=bool(cfg.has_valid_gemini_key),
                threejs_show_callout=False,
                cost_limit_usd=cost_limit_usd,
                config=cfg,
                db=database,
            )

            database.update_project_stage(
                pid,
                current_step=4,
                status="step3_rendered",
                agent3_data=a3.model_dump(),
            )

            # ── STAGE 3B: Channel regional pack (US = 13 regions, India = all regional langs; long + Shorts) ──
            try:
                from backend.global_localization import maybe_run_auto_localization

                _report(base_pct + int(step_span * 0.8), f"🌍 Video {idx}/{total} ({title[:38]}): Generating regional dubs, subtitles & thumbnails...")
                maybe_run_auto_localization(pid, a3, config=cfg, db=database)
            except Exception as loc_exc:
                logger.warning("Regional pack skipped for %s: %s", pid, loc_exc)

            # ── OPTIONAL STAGE 4: Direct YouTube Publish ──
            yt_vid_id = ""
            yt_watch_url = ""
            if do_publish:
                _report(
                    base_pct + int(step_span * 0.85),
                    f"🎬 Video {idx}/{total} ({title[:38]}): Uploading to {channel_title} ({auto_publish_privacy})...",
                )
                is_short_pub = ctype == "short"
                vid_path = Path(a3.video_9x16_shorts_path if is_short_pub else a3.video_16x9_path)
                th_path_raw = a3.thumbnail_9x16_path if is_short_pub else a3.thumbnail_16x9_path
                th_path = Path(th_path_raw) if (th_path_raw and Path(th_path_raw).exists()) else None
                from backend.agent4_youtube_publisher import resolve_guaranteed_short_title

                pub_title_eff = (
                    resolve_guaranteed_short_title(a1.selected_title or "", fallback_title=title, topic=title)
                    if is_short_pub
                    else (a1.selected_title or title)
                )
                a4 = run_agent4_youtube_publish(
                    pid,
                    video_path=vid_path,
                    thumbnail_path=th_path,
                    title=pub_title_eff,
                    description=a1.seo_description or title,
                    exact_chapters_text=a3.exact_chapters_text or "",
                    tags=list(a1.tags or []),
                    privacy_status=auto_publish_privacy,
                    playlist_id=(pl_id if pl_id != "NONE" else None),
                    channel_id=channel_id,
                    is_short=is_short_pub,
                    default_language=infer_youtube_default_language(ch_defaults["language_tone"]),
                    config=cfg,
                    db=database,
                )
                yt_vid_id = str(getattr(a4, "video_id", "") or "")
                yt_watch_url = str(getattr(a4, "watch_url", "") or "")
                database.update_project_stage(
                    pid,
                    current_step=4,
                    status="Published",
                    agent4_data=a4.model_dump(),
                    youtube_video_id=yt_vid_id,
                    youtube_url=yt_watch_url,
                )

            database.update_channel_todo_status(
                tid,
                "done",
                project_id=pid,
                youtube_video_id=yt_vid_id,
            )
            summary["completed"].append(
                {
                    "todo_id": tid,
                    "project_id": pid,
                    "title": title,
                    "content_type": ctype,
                    "video_path": a3.video_9x16_shorts_path if ctype == "short" else a3.video_16x9_path,
                    "youtube_video_id": yt_vid_id,
                    "youtube_url": yt_watch_url,
                }
            )
        except BudgetLimitExceededError as b_exc:
            logger.warning("Channel batch paused on daily budget limit at '%s': %s", title, b_exc)
            summary["budget_paused"] = True
            summary["failed"].append({"todo_id": tid, "title": title, "error": str(b_exc)})
            _report(
                base_pct,
                f"🛑 Daily Budget Limit reached after {len(summary['completed'])}/{total} video(s) — paused safely.",
                status="completed",
            )
            break
        except Exception as exc:
            logger.error("Channel batch item '%s' failed: %s", title, exc, exc_info=True)
            summary["failed"].append({"todo_id": tid, "title": title, "error": str(exc)})

    clear_channel_batch_cancel(channel_id, db=database)
    database.set_setting(
        f"channel_batch_last_summary_{channel_id}",
        json.dumps(summary, ensure_ascii=False),
    )

    if not summary["cancelled"] and not summary["budget_paused"]:
        done_n = len(summary["completed"])
        fail_n = len(summary["failed"])
        _report(
            100,
            f"✅ Finished {done_n}/{total} queued video(s) for {channel_title}"
            + (f" ({fail_n} skipped with errors)" if fail_n else " — all ready in Studio!"),
            status="completed",
        )
    return summary

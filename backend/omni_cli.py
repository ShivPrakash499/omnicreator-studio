"""
OMNI STUDIO v2 — Headless Local Engine CLI (`backend/omni_cli.py`)
==================================================================
Clean JSON-stdout CLI bridge that lets Antigravity (`run_workflow` scripts &
Frontier Ultra agents) drive every deterministic local OmniCreator Studio stage
and sync 100% transparently with `storage/omni_studio.db` and Streamlit (`:8501`).

Subcommands:
  list-channels     List all connected YouTube channels & resolved defaults
  channel-context   Dump channel blueprint, defaults, To-Do queue, recent titles & series
  create-project    Create a new SQLite project row (optionally linked to a To-Do row)
  save-stage        Validate & save Agent 1 or Agent 2 JSON straight into SQLite
  attach-motion-js  Syntax-check & attach Frontier-authored Canvas 2D / Three.js code per scene
  flow-hybrid       Run Google Flow Hybrid Cinema (0-cr Character Lock + Hero 1080p AI Video + 0-cr 2K Stills + Thumbnails)
  render-motion     Run parallel local 1080p Headless Chrome 2D/3D + Natural Earth renderer
  assemble          Run full Agent 3 audio/video mastering (Gemini 3.8 TTS + Lyria 2 + FFmpeg + Captions + Shorts)
  dub               Build multi-language Global Dub Pack (accepts Frontier pre-translations!)
  publish           Direct YouTube Data API v3 upload (+ optional Hook Short)
  verify            Zero-compromise QA gate (resolution, loudness, motion score, 4 proof PNG frames)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
os.chdir(REPO_ROOT)

# Route ALL library logging strictly to stderr so stdout stays 100% valid JSON!
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("omni_studio.cli")

from backend.agent3_media_composer import run_agent3_media_pipeline
from backend.agent4_youtube_publisher import (
    list_connected_youtube_channels,
    list_user_youtube_playlists,
    run_agent4_youtube_publish,
)
from backend.channel_batch_runner import resolve_channel_batch_defaults
from backend.channel_blueprints import FLAGSHIP_CHANNEL_BLUEPRINTS, match_blueprint_for_channel
from backend.config import (
    DEFAULT_BGM_PRESET,
    DEFAULT_CINEMA_PRESET,
    OmniStudioConfig,
    sanitize_slug,
)
from backend.flow_mcp_bridge import (
    DEFAULT_FLOW_MCP_URL,
    FlowMCPClient,
    probe_flow_mcp,
    run_flow_hybrid_cinema_pipeline,
)
from backend.multilang_dubbing import (
    GLOBAL_DUB_LANGUAGES,
    generate_multilang_dub_pack,
    infer_youtube_default_language,
)
from backend.meta_publisher import (
    build_meta_caption,
    discover_and_save_meta_pages,
    publish_project_to_meta,
    save_manual_meta_destination,
)
from backend.schemas import Agent1Output, Agent2Output, Agent3Output
from backend.global_localization import run_channel_global_localization
from backend.publish_all import (
    discover_meta_publishable_projects,
    list_endscreen_plans,
    list_pending_studio_tasks,
    mark_studio_task,
    publish_all_rendered,
    stage_studio_uploads,
)
from backend.threejs_video_engine import (
    _validate_canvas_js_syntax,
    auto_recommend_threejs_style,
    infer_channel_visual_theme,
    run_threejs_batch_pipeline,
    sanitize_style_for_tutorial,
)
from storage.db import OmniDatabase, get_db


def _emit_json(payload: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    sys.stdout.flush()


def _resolve_channel(cfg: OmniStudioConfig, db: OmniDatabase, query: str) -> Tuple[str, str]:
    """Resolves a channel ID, handle, blueprint key, or fuzzy title into `(channel_id, channel_title)`."""
    q = (query or "").strip()
    if not q:
        raise ValueError("Channel selector is required.")
    q_low = q.lower()
    connected = list_connected_youtube_channels(cfg, db)
    for ch in connected:
        cid = str(ch.get("channel_id") or "")
        title = str(ch.get("channel_title") or "")
        custom_url = str(ch.get("custom_url") or "")
        if q_low in (cid.lower(), title.lower(), custom_url.lower().lstrip("@")):
            return cid, title
    q_bp = match_blueprint_for_channel("", q) or {}
    q_bp_key = str(q_bp.get("blueprint_key") or "").lower()
    for ch in connected:
        cid = str(ch.get("channel_id") or "")
        title = str(ch.get("channel_title") or "")
        bp = match_blueprint_for_channel(cid, title) or {}
        bp_key = str(bp.get("blueprint_key") or "").lower()
        bp_name = str(bp.get("suggested_name") or "").lower()
        if (
            q_low in title.lower()
            or title.lower() in q_low
            or q_low == bp_key
            or q_low in bp_name
            or (q_bp_key and q_bp_key == bp_key)
        ):
            return cid, title
    # Fallback to flagship blueprints even if OAuth token isn't connected
    for bp in FLAGSHIP_CHANNEL_BLUEPRINTS:
        bp_key = str(bp.get("blueprint_key") or "")
        bp_name = str(bp.get("suggested_name") or bp_key)
        if q_low == bp_key.lower() or q_low in bp_name.lower() or (q_bp_key and q_bp_key == bp_key.lower()):
            return str(bp.get("default_channel_id") or bp.get("channel_id") or bp_key), bp_name
    raise ValueError(f"Could not match channel '{query}'. Connected channels: {[c.get('channel_title') for c in connected]}")


def _load_project_models(
    db: OmniDatabase,
    project_id: str,
    *,
    require_agent1: bool = True,
    require_agent2: bool = False,
    require_agent3: bool = False,
) -> Tuple[Dict[str, Any], Optional[Agent1Output], Optional[Agent2Output], Optional[Agent3Output]]:
    rec = db.get_project(project_id)
    if not rec:
        raise ValueError(f"Project '{project_id}' not found in {db.db_path}.")
    a1 = Agent1Output.model_validate(rec["agent1_data"]) if isinstance(rec.get("agent1_data"), dict) else None
    a2 = Agent2Output.model_validate(rec["agent2_data"]) if isinstance(rec.get("agent2_data"), dict) else None
    a3 = Agent3Output.model_validate(rec["agent3_data"]) if isinstance(rec.get("agent3_data"), dict) else None
    if require_agent1 and a1 is None:
        raise ValueError(f"Project '{project_id}' has no Agent 1 storyboard yet.")
    if require_agent2 and a2 is None:
        raise ValueError(f"Project '{project_id}' has no Agent 2 scene script yet.")
    if require_agent3 and a3 is None:
        raise ValueError(f"Project '{project_id}' has no Agent 3 rendered media yet.")
    return rec, a1, a2, a3


def _project_dir(cfg: OmniStudioConfig, project_id: str, topic: str) -> Path:
    d = cfg.projects_dir / f"{project_id}_{sanitize_slug(topic)}"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ==============================================================================
# SUBCOMMAND HANDLERS
# ==============================================================================
def cmd_list_channels(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    channels = list_connected_youtube_channels(cfg, db)
    out: List[Dict[str, Any]] = []
    for ch in channels:
        cid = str(ch.get("channel_id") or "")
        title = str(ch.get("channel_title") or "")
        defaults = resolve_channel_batch_defaults(cid, title, db=db)
        todos = db.list_channel_todos(cid) if cid else []
        pending_todos = [t for t in todos if str(t.get("status") or "todo").lower() == "todo"]
        out.append({
            "channel_id": cid,
            "channel_title": title,
            "custom_url": ch.get("custom_url") or "",
            "defaults": defaults,
            "pending_todo_count": len(pending_todos),
            "total_todo_count": len(todos),
        })
    flow_info = probe_flow_mcp(fetch_status=False)
    return {
        "ok": True,
        "db_path": str(db.db_path),
        "auth_summary": cfg.active_auth_summary,
        "flow_mcp": flow_info,
        "channels": out,
    }


def cmd_channel_context(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    cid, title = _resolve_channel(cfg, db, args.channel)
    defaults = resolve_channel_batch_defaults(cid, title, db=db)
    bp = match_blueprint_for_channel(cid, title) or {}
    todos = db.list_channel_todos(cid) if cid else []
    recent = [
        p for p in db.list_projects(limit=60)
        if str(p.get("target_channel_id") or "") == cid
        or str(p.get("target_channel_title") or "").lower() == title.lower()
    ][:20]
    series_list = db.list_series(limit=25)
    from backend.global_localization import resolve_channel_localization_plan

    loc_plan = resolve_channel_localization_plan(
        cid, title, language_tone=str(defaults.get("language_tone") or ""), niche=str(defaults.get("niche") or "")
    )
    return {
        "ok": True,
        "channel_id": cid,
        "channel_title": title,
        "defaults": defaults,
        "blueprint": bp,
        "localization_plan": loc_plan,
        "todos": todos,
        "recent_projects": recent,
        "series": [
            {
                "id": s["id"],
                "title": s["title"],
                "sub_niche": s["sub_niche"],
                "characters": (s.get("bible_data") or {}).get("characters") or [],
            }
            for s in series_list
        ],
    }


def cmd_create_project(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    cid, title = _resolve_channel(cfg, db, args.channel)
    defaults = resolve_channel_batch_defaults(cid, title, db=db)
    topic = args.topic.strip()
    if not topic:
        raise ValueError("--topic cannot be empty.")
    niche = (args.niche or "").strip() or defaults["niche"]
    lang = (args.language or "").strip() or defaults["language_tone"]
    fmt = "short_only" if str(args.format or "").strip() == "short_only" else "long_and_short"
    mins = float(args.minutes) if args.minutes is not None else (
        0.75 if fmt == "short_only" else float(defaults["default_target_minutes"])
    )
    playlist_id_val = (getattr(args, "playlist_id", "") or "").strip()
    playlist_title_val = (args.playlist or "").strip()
    if playlist_title_val and not playlist_id_val:
        try:
            for _pl in list_user_youtube_playlists(cfg, db, channel_id=cid):
                if str(_pl.get("title") or "").strip().lower() == playlist_title_val.lower():
                    playlist_id_val = str(_pl.get("id") or "").strip()
                    break
        except Exception:
            pass
    pid = db.create_project(
        topic=topic,
        niche=niche,
        language_tone=lang,
        target_minutes=mins,
        video_format=fmt,
        target_channel_id=cid,
        target_channel_title=title,
        target_playlist_id=playlist_id_val,
        target_playlist_title=playlist_title_val,
        series_id=(args.series_id or "").strip(),
        episode_number=int(args.episode or 0),
    )
    db.set_setting(f"project_origin_{pid}", (args.source or "antigravity_v2").strip())
    if args.todo_id:
        try:
            db.update_channel_todo_status(args.todo_id.strip(), "in_progress", project_id=pid)
        except Exception as exc:
            logger.warning("Could not link todo_id '%s': %s", args.todo_id, exc)
    pdir = _project_dir(cfg, pid, topic)
    return {
        "ok": True,
        "project_id": pid,
        "project_dir": str(pdir),
        "topic": topic,
        "channel_id": cid,
        "channel_title": title,
        "video_format": fmt,
        "target_minutes": mins,
        "defaults": defaults,
    }


def cmd_save_stage(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    rec = db.get_project(args.project_id)
    if not rec:
        raise ValueError(f"Project '{args.project_id}' not found.")
    raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
    stage = int(args.stage)
    if stage == 1:
        raw.setdefault("topic", rec["topic"])
        raw.setdefault("niche", rec["niche"])
        raw.setdefault("language_tone", rec["language_tone"])
        raw.setdefault("video_format", rec.get("video_format") or "long_and_short")
        raw.setdefault("target_duration_minutes", float(rec.get("target_minutes") or 6.0))
        a1 = Agent1Output.model_validate(raw)
        db.update_project_stage(
            args.project_id,
            current_step=1,
            status="step1_ready",
            agent1_data=a1.model_dump(),
        )
        db.set_setting(f"project_origin_{args.project_id}", "antigravity_v2")
        return {
            "ok": True,
            "project_id": args.project_id,
            "stage": 1,
            "selected_title": a1.selected_title,
            "beats_count": len(a1.storyboard_beats),
            "has_character_bible": bool((a1.character_bible or "").strip()),
        }
    if stage == 2:
        raw.setdefault("topic", rec["topic"])
        raw.setdefault("niche", rec["niche"])
        raw.setdefault("language_tone", rec["language_tone"])
        raw.setdefault("video_format", rec.get("video_format") or "long_and_short")
        scenes_raw = raw.get("scenes") or []
        raw.setdefault("total_scenes", len(scenes_raw))
        raw.setdefault(
            "total_estimated_duration_sec",
            round(sum(float(s.get("duration_sec") or 8.0) for s in scenes_raw if isinstance(s, dict)), 1),
        )
        a2 = Agent2Output.model_validate(raw)
        from backend.agent2_scene_scripter import audit_script_repetition

        rep_audit = audit_script_repetition(a2.scenes)
        db.update_project_stage(
            args.project_id,
            current_step=2,
            status="step2_ready",
            agent2_data=a2.model_dump(),
        )
        db.set_setting(f"project_origin_{args.project_id}", "antigravity_v2")
        return {
            "ok": True,
            "project_id": args.project_id,
            "stage": 2,
            "scene_count": len(a2.scenes),
            "total_estimated_duration_sec": a2.total_estimated_duration_sec,
            "voice_cast": a2.voice_cast,
            "repetition_audit": rep_audit,
        }
    raise ValueError(f"Unsupported --stage {stage}; expected 1 or 2.")


def cmd_attach_motion_js(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    rec, _a1, a2, _a3 = _load_project_models(db, args.project_id, require_agent1=False, require_agent2=True)
    assert a2 is not None
    mapping = json.loads(Path(args.file).read_text(encoding="utf-8"))
    if not isinstance(mapping, dict):
        raise ValueError("Motion JS file must be a JSON object keyed by scene index (e.g. {'1': {'custom_canvas_js': '...'}}).")

    upd_a2 = a2.model_dump()
    by_idx = {int(s["scene_index"]): pos for pos, s in enumerate(upd_a2["scenes"])}
    valid_scenes: List[int] = []
    invalid_scenes: List[Dict[str, Any]] = []

    for k, val in mapping.items():
        try:
            s_idx = int(str(k).strip())
        except Exception:
            continue
        pos = by_idx.get(s_idx)
        if pos is None:
            continue
        if isinstance(val, str):
            val = {"custom_canvas_js": val}
        if not isinstance(val, dict):
            continue
        js_code = str(val.get("custom_canvas_js") or "").strip()
        js_code = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", js_code).strip()
        if js_code:
            ok, err = _validate_canvas_js_syntax(js_code)
            if not ok:
                invalid_scenes.append({"scene_index": s_idx, "error": err})
                continue
            payload = dict(upd_a2["scenes"][pos].get("motion_graphic_payload") or {})
            payload["custom_canvas_js"] = js_code
            if val.get("motion_variant"):
                payload["motion_variant"] = str(val["motion_variant"])
            if isinstance(val.get("motion_data"), dict):
                payload["motion_data"] = dict(val["motion_data"])
            upd_a2["scenes"][pos]["motion_graphic_payload"] = payload
            valid_scenes.append(s_idx)

    db.update_project_stage(args.project_id, agent2_data=upd_a2)
    return {
        "ok": len(invalid_scenes) == 0,
        "project_id": args.project_id,
        "valid_scenes": sorted(valid_scenes),
        "invalid_scenes": invalid_scenes,
    }


def _parse_hero_indices(raw_spec: str, a2: Agent2Output, *, max_clips: int = 10) -> Optional[List[int]]:
    from backend.flow_mcp_bridge import _extract_scene_character_lipsync_line

    txt = (raw_spec or "").strip().lower()
    if not txt or txt == "auto":
        return None
    if txt in ("none", "0", "off"):
        return []
    if txt == "all":
        return [int(s.scene_index) for s in a2.scenes]
    out: List[int] = []
    include_dialogue = False
    for tok in txt.split(","):
        t = tok.strip()
        if not t:
            continue
        if t == "hook" and a2.scenes:
            out.append(int(a2.scenes[0].scene_index))
        elif t == "climax" and a2.scenes:
            cl = next(
                (s for s in a2.scenes if "climax" in str(s.beat_phase or "").lower()),
                a2.scenes[int(len(a2.scenes) * 0.72)],
            )
            out.append(int(cl.scene_index))
        elif t in ("dialogue", "lipsync", "characters"):
            include_dialogue = True
        elif t.isdigit():
            out.append(int(t))
    if include_dialogue and a2.scenes:
        char_idxs = [int(s.scene_index) for s in a2.scenes if _extract_scene_character_lipsync_line(s) is not None]
        cap = max(len(set(out)), int(max_clips or 10))
        rem_slots = max(0, cap - len(set(out)))
        cand_chars = [i for i in char_idxs if i not in out]
        if len(cand_chars) <= rem_slots:
            out.extend(cand_chars)
        elif rem_slots > 0:
            step_f = len(cand_chars) / float(rem_slots)
            out.extend(cand_chars[min(len(cand_chars) - 1, int(k * step_f))] for k in range(rem_slots))
    return sorted(set(out))


def cmd_flow_hybrid(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    rec, a1, a2, _a3 = _load_project_models(db, args.project_id, require_agent1=True, require_agent2=True)
    assert a1 is not None and a2 is not None
    defaults = resolve_channel_batch_defaults(
        str(rec.get("target_channel_id") or ""),
        str(rec.get("target_channel_title") or ""),
        db=db,
    )
    pdir = _project_dir(cfg, args.project_id, a1.topic)
    custom_dir = pdir / "custom_assets"
    custom_dir.mkdir(parents=True, exist_ok=True)
    max_fc = int(getattr(args, "max_flow_clips", 8) or 8)
    hero_indices = [] if args.no_hero else _parse_hero_indices(args.hero_scenes, a2, max_clips=max_fc)
    client = FlowMCPClient(base_url=(args.flow_url or "").strip() or DEFAULT_FLOW_MCP_URL)

    summary = run_flow_hybrid_cinema_pipeline(
        project_id=args.project_id,
        task_key=f"{args.project_id}_cli_flow_hybrid",
        agent1=a1,
        agent2=a2,
        custom_dir=custom_dir,
        cinema_preset=(args.cinema_preset or "").strip() or defaults["cinema_preset"],
        db=db,
        client=client,
        create_new_flow_project=bool(args.new_project),
        sync_characters=not bool(args.no_characters),
        hero_scene_indices=hero_indices,
        hero_video_model=args.hero_model,
        hero_resolution=args.hero_resolution,
        hero_duration_sec=int(args.hero_duration),
        hero_max_credits=int(args.hero_max_credits),
        image_model=args.image_model,
        download_quality=args.download_quality,
        concurrency=int(args.concurrency),
        skip_attached_scenes=not bool(args.force),
        generate_thumbnails=not bool(args.no_thumbnails),
        full_hybrid_anim=bool(getattr(args, "full_hybrid_anim", False)),
        max_flow_video_clips=int(getattr(args, "max_flow_clips", 6)),
        max_veo_lite_clips=int(getattr(args, "max_veo_clips", 8)),
    )
    summary.pop("updated_agent2", None)
    return {"ok": True, "project_id": args.project_id, **summary}


def cmd_render_motion(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    rec, a1, a2, _a3 = _load_project_models(db, args.project_id, require_agent1=True, require_agent2=True)
    assert a1 is not None and a2 is not None
    ch_id = str(rec.get("target_channel_id") or "")
    ch_title = str(rec.get("target_channel_title") or "")
    defaults = resolve_channel_batch_defaults(ch_id, ch_title, db=db)
    is_short = getattr(a1, "video_format", "long_and_short") == "short_only"
    width = int(args.width) if args.width else (1080 if is_short else 1920)
    height = int(args.height) if args.height else (1920 if is_short else 1080)
    style_id = (args.style or "").strip() or sanitize_style_for_tutorial(
        auto_recommend_threejs_style(a1.niche, ch_title, a1.topic),
        a1.niche,
        a1.topic,
        ch_title,
    )
    ch_theme = infer_channel_visual_theme(a1)
    if args.backdrops == "on":
        use_nb = True
    elif args.backdrops == "off":
        use_nb = False
    else:
        # Enable topic-related Flow 2K / Nano Banana backdrops for ALL US channels (including CoreArc Systems!)
        use_nb = True

    pdir = _project_dir(cfg, args.project_id, a1.topic)
    custom_dir = pdir / "custom_assets"
    custom_dir.mkdir(parents=True, exist_ok=True)
    summary = run_threejs_batch_pipeline(
        project_id=args.project_id,
        task_key=f"{args.project_id}_cli_motion",
        agent1=a1,
        agent2=a2,
        custom_dir=custom_dir,
        style_id=style_id,
        width=width,
        height=height,
        fps=int(args.fps or cfg.fps),
        skip_attached_scenes=not bool(args.force),
        use_ai_director=not bool(args.skip_llm),
        generate_custom_js=not bool(args.skip_llm),
        use_nanobanana_backdrops=use_nb,
        backdrop_reuse=args.backdrop_reuse,
        show_callout=False,
        show_role_badges=False,
        max_workers=int(args.workers),
        flow_mcp_url=(args.flow_url or "").strip() or DEFAULT_FLOW_MCP_URL,
        nano_banana_tier="highest",
        config=cfg,
        db=db,
    )
    return {
        "ok": len(summary.get("scenes_failed") or []) == 0,
        "project_id": args.project_id,
        "channel_theme": ch_theme,
        "resolution": f"{width}x{height}",
        **summary,
    }


def cmd_assemble(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    rec, a1, a2, _a3 = _load_project_models(db, args.project_id, require_agent1=True, require_agent2=True)
    assert a1 is not None and a2 is not None
    ch_id = str(rec.get("target_channel_id") or "")
    ch_title = str(rec.get("target_channel_title") or "")
    defaults = resolve_channel_batch_defaults(ch_id, ch_title, db=db)

    pdir = _project_dir(cfg, args.project_id, a1.topic)
    custom_dir = pdir / "custom_assets"
    t16 = (args.thumb_16x9 or "").strip()
    t9 = (args.thumb_9x16 or "").strip()
    if not t16 and (custom_dir / "flow_thumb_16x9.png").exists():
        t16 = str(custom_dir / "flow_thumb_16x9.png")
    if not t9 and (custom_dir / "flow_thumb_9x16.png").exists():
        t9 = str(custom_dir / "flow_thumb_9x16.png")

    all_attached = all(
        bool(sc.custom_asset_path and Path(str(sc.custom_asset_path)).exists() and Path(str(sc.custom_asset_path)).stat().st_size > 16384)
        for sc in a2.scenes
    )
    if args.quality == "auto":
        render_quality = "zero_cost_studio" if (all_attached and not defaults["is_comic_channel"]) else "ai_keyframes_kenburns"
    else:
        render_quality = args.quality

    eff_lyria = (
        True if args.lyria == "on"
        else (False if args.lyria == "off" else bool(cfg.has_valid_gemini_key))
    )
    eff_tts = "gemini_tts"  # Strictly Gemini 3.8 Flash TTS (Edge-TTS/Kokoro permanently removed)
    eff_duck = float(args.bgm_duck_db) if args.bgm_duck_db is not None else float(defaults["bgm_duck_db"])

    from backend.config import resolve_topic_aware_bgm_preset

    eff_bgm_preset = (args.bgm_preset or "").strip() or resolve_topic_aware_bgm_preset(
        a1.topic,
        defaults["bgm_preset"],
        channel_title=ch_title,
        niche=a1.niche,
    )
    intro_mode = str(getattr(args, "channel_intro", "auto") or "auto").strip().lower()
    if intro_mode == "on":
        eff_enable_intro = True
    elif intro_mode == "off":
        eff_enable_intro = False
    else:
        # Phase 2 US Retention Rule: skip mid-hook 4s brand bumper on cold-traffic US explainer channels;
        # keep brand intro active on DharmaGatha comic storytelling.
        eff_enable_intro = bool(defaults["is_comic_channel"])

    a3 = run_agent3_media_pipeline(
        project_id=args.project_id,
        agent1=a1,
        agent2=a2,
        render_quality=render_quality,
        force_ai_cinema=True,
        cinema_preset=(args.cinema_preset or "").strip() or defaults["cinema_preset"],
        bgm_preset=eff_bgm_preset,
        bgm_duck_db=eff_duck,
        native_foley_duck_db=getattr(args, "native_foley_db", None),
        narrator_speed=getattr(args, "narrator_speed", None),
        enable_channel_intro=eff_enable_intro,
        enable_foley_sfx=True,
        burn_subtitles=not bool(args.no_subtitles),
        reuse_existing_clips=not bool(args.no_reuse),
        prefer_fast_local_tts=False,
        use_ai_thumbnail=True,
        tts_engine_preference="gemini_tts",
        use_lyria_bgm=eff_lyria,
        flow_mcp_url=(args.flow_url or "").strip() or DEFAULT_FLOW_MCP_URL,
        image_animation_style=(args.animation_style or "").strip() or defaults["animation_style"],
        enable_comic_dialogue_bubbles=bool(args.comic_bubbles),
        nano_banana_tier="highest",
        parallel_workers=int(args.workers),
        extra_shorts_count=int(args.extra_shorts),
        custom_thumbnail_16x9_path=t16 or None,
        custom_thumbnail_9x16_path=t9 or None,
        auto_render_threejs_missing=not defaults["is_comic_channel"],
        config=cfg,
        db=db,
    )
    db.update_project_stage(
        args.project_id,
        current_step=4,
        status="step3_rendered",
        agent3_data=a3.model_dump(),
    )
    # Mark any linked To-Do item done cleanly
    try:
        for t in db.list_channel_todos(ch_id) if ch_id else []:
            if str(t.get("project_id") or "") == args.project_id:
                db.update_channel_todo_status(str(t["id"]), "done", project_id=args.project_id)
    except Exception:
        pass

    cloud_backup_res: Dict[str, Any] = {}
    if not bool(getattr(args, "skip_cloud_sync", False)):
        try:
            from storage.cloud_sync import upload_project_to_all_clouds

            cloud_backup_res = upload_project_to_all_clouds(
                args.project_id,
                a3.model_dump(),
                db=db,
                blocking=True,
            )
        except Exception as cb_exc:
            cloud_backup_res = {"ok": False, "error": str(cb_exc)}

    return {
        "ok": True,
        "project_id": args.project_id,
        "video_16x9_path": a3.video_16x9_path,
        "video_9x16_shorts_path": a3.video_9x16_shorts_path,
        "thumbnail_16x9_path": a3.thumbnail_16x9_path,
        "thumbnail_9x16_path": a3.thumbnail_9x16_path,
        "final_duration_sec": a3.final_duration_sec,
        "shorts_duration_sec": a3.shorts_duration_sec,
        "scene_count_rendered": a3.scene_count_rendered,
        "extra_shorts_count": len(a3.extra_shorts or []),
        "asset_sources": {art.scene_index: art.asset_source for art in (a3.scene_artifacts or [])},
        "cloud_backup": cloud_backup_res,
    }


def cmd_dub(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    rec, a1, a2, a3 = _load_project_models(db, args.project_id, require_agent1=True, require_agent2=True, require_agent3=True)
    assert a1 is not None and a2 is not None and a3 is not None
    langs = [c.strip() for c in (args.languages or "").split(",") if c.strip() in GLOBAL_DUB_LANGUAGES]
    if not langs:
        from backend.global_localization import resolve_channel_localization_plan

        langs = resolve_channel_localization_plan(
            str(rec.get("target_channel_id") or ""),
            str(rec.get("target_channel_title") or ""),
            language_tone=a1.language_tone,
            niche=a1.niche,
        )["targets"]
    pre_tr: Optional[Dict[str, Dict[str, Any]]] = None
    if args.translations_file:
        pre_tr = json.loads(Path(args.translations_file).read_text(encoding="utf-8"))
    manifest = generate_multilang_dub_pack(
        project_id=args.project_id,
        agent1=a1,
        agent2=a2,
        agent3=a3,
        target_lang_codes=langs,
        remux_regional_mp4=bool(args.remux_mp4),
        generate_thumbnails=not bool(args.no_thumbnails),
        indian_style="english_mix",
        skip_existing=not bool(args.force),
        pretranslated_by_lang=pre_tr,
        config=cfg,
        db=db,
        task_key=f"{args.project_id}_cli_dub",
    )
    cloud_backup_res: Dict[str, Any] = {}
    if not bool(getattr(args, "skip_cloud_sync", False)):
        try:
            from storage.cloud_sync import upload_project_to_all_clouds

            cloud_backup_res = upload_project_to_all_clouds(
                args.project_id,
                a3.model_dump(),
                db=db,
                blocking=True,
            )
        except Exception as cb_exc:
            cloud_backup_res = {"ok": False, "error": str(cb_exc)}

    return {
        "ok": True,
        "project_id": args.project_id,
        "zip_path": manifest.get("zip_path") or "",
        "languages": sorted((manifest.get("languages") or {}).keys()),
        "cloud_backup": cloud_backup_res,
    }


def cmd_publish(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    rec, a1, _a2, a3 = _load_project_models(db, args.project_id, require_agent1=True, require_agent2=False, require_agent3=True)
    assert a1 is not None and a3 is not None
    ch_id = (args.channel_id or "").strip() or str(rec.get("target_channel_id") or "")
    if not ch_id:
        raise ValueError("No target YouTube channel_id on project; pass --channel-id.")
    yt_lang = infer_youtube_default_language(a1.language_tone)
    pl_id = str(rec.get("target_playlist_id") or "") or None
    if pl_id == "NONE":
        pl_id = None
    if not pl_id and rec.get("target_playlist_title"):
        try:
            for pl in list_user_youtube_playlists(cfg, db, channel_id=ch_id):
                if str(pl.get("title") or "").strip().lower() == str(rec["target_playlist_title"]).strip().lower():
                    pl_id = str(pl.get("id") or "") or None
                    break
        except Exception:
            pass

    results: Dict[str, Any] = {"ok": True, "project_id": args.project_id, "channel_id": ch_id}
    long_url = ""
    if a3.video_16x9_path and Path(a3.video_16x9_path).exists():
        pub_long = run_agent4_youtube_publish(
            args.project_id,
            video_path=Path(a3.video_16x9_path),
            thumbnail_path=Path(a3.thumbnail_16x9_path) if (a3.thumbnail_16x9_path and Path(a3.thumbnail_16x9_path).exists()) else None,
            title=a1.selected_title or a1.topic,
            description=a1.seo_description or a1.topic,
            exact_chapters_text=a3.exact_chapters_text or "",
            tags=list(a1.tags or []),
            privacy_status=args.privacy,
            playlist_id=pl_id,
            channel_id=ch_id,
            is_short=False,
            default_language=yt_lang,
            config=cfg,
            db=db,
        )
        long_url = pub_long.watch_url
        results["long_video"] = pub_long.model_dump()

    if args.publish_short and a3.video_9x16_shorts_path and Path(a3.video_9x16_shorts_path).exists():
        from backend.agent4_youtube_publisher import resolve_guaranteed_short_title

        pub_short = run_agent4_youtube_publish(
            args.project_id,
            video_path=Path(a3.video_9x16_shorts_path),
            thumbnail_path=Path(a3.thumbnail_9x16_path) if (a3.thumbnail_9x16_path and Path(a3.thumbnail_9x16_path).exists()) else None,
            title=resolve_guaranteed_short_title(a1.selected_title or "", fallback_title=a1.topic, topic=a1.topic),
            description=a1.short_hook_script or a1.seo_description[:400],
            exact_chapters_text="",
            tags=list(a1.tags or []),
            privacy_status=args.short_privacy or args.privacy,
            playlist_id=pl_id,
            channel_id=ch_id,
            is_short=True,
            linked_long_video_url=long_url or None,
            default_language=yt_lang,
            config=cfg,
            db=db,
        )
        results["short_video"] = pub_short.model_dump()
        if long_url and pub_short.video_id:
            try:
                from backend.studio_dub_uploader import is_external_chrome_available, link_shorts_related_videos

                if is_external_chrome_available():
                    results["short_related_link"] = link_shorts_related_videos(
                        short_video_id=pub_short.video_id,
                        headless=True,
                        config=cfg,
                        db=db,
                    )
            except Exception as rel_exc:
                logger.info("Auto Related Video link after Short publish skipped: %s", rel_exc)
    return results


def _probe_and_verify_video(video_path: Path, proof_dir: Path) -> Dict[str, Any]:
    import imageio_ffmpeg
    import numpy as np
    from PIL import Image

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
    info: Dict[str, Any] = {
        "path": str(video_path),
        "exists": video_path.exists(),
        "size_mb": round(video_path.stat().st_size / (1024 * 1024), 2) if video_path.exists() else 0.0,
        "width": 0,
        "height": 0,
        "duration_sec": 0.0,
        "has_audio": False,
        "mean_volume_db": None,
        "max_volume_db": None,
        "motion_delta_avg": 0.0,
        "proof_frames": [],
        "issues": [],
    }
    if not video_path.exists() or video_path.stat().st_size < 32768:
        info["issues"].append("Video file missing or too small.")
        return info

    # 1. Probe stream info & audio loudness in ONE ffmpeg pass
    res = subprocess.run(
        [ffmpeg_exe, "-i", str(video_path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
        timeout=120,
    )
    stderr = res.stderr or ""
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", stderr)
    if m_dur:
        info["duration_sec"] = round(int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3)), 2)
    m_res = re.search(r"Stream #.*Video:.*?,\s*(\d{3,4})x(\d{3,4})", stderr)
    if m_res:
        info["width"] = int(m_res.group(1))
        info["height"] = int(m_res.group(2))
    info["has_audio"] = bool(re.search(r"Stream #.*Audio:", stderr))
    m_mean = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", stderr)
    m_max = re.search(r"max_volume:\s*([-\d.]+)\s*dB", stderr)
    if m_mean:
        info["mean_volume_db"] = float(m_mean.group(1))
    if m_max:
        info["max_volume_db"] = float(m_max.group(1))

    if not info["has_audio"]:
        info["issues"].append("No audio track found.")
    elif info["mean_volume_db"] is not None and info["mean_volume_db"] < -55.0:
        info["issues"].append(f"Audio appears nearly silent ({info['mean_volume_db']} dB).")

    # 2. Extract 4 proof frames + measure real pixel motion across video
    dur = max(2.0, float(info["duration_sec"] or 10.0))
    proof_dir.mkdir(parents=True, exist_ok=True)
    marks = [
        ("proof_01_hook.png", min(dur * 0.08, 2.5)),
        ("proof_02_act1.png", dur * 0.35),
        ("proof_03_act2.png", dur * 0.65),
        ("proof_04_climax.png", min(dur - 0.5, dur * 0.85)),
    ]
    arrays: List[Any] = []
    for fname, ts in marks:
        out_p = proof_dir / fname
        subprocess.run(
            [ffmpeg_exe, "-y", "-ss", f"{max(0.2, ts):.2f}", "-i", str(video_path), "-frames:v", "1", str(out_p)],
            capture_output=True,
            timeout=30,
        )
        if out_p.exists() and out_p.stat().st_size > 4096:
            info["proof_frames"].append(str(out_p))
            with Image.open(out_p) as im:
                arrays.append(np.asarray(im.convert("RGB").resize((160, 90)), dtype=np.float32))
    if len(arrays) >= 2:
        diffs = [float(np.mean(np.abs(arrays[i + 1] - arrays[i]))) for i in range(len(arrays) - 1)]
        info["motion_delta_avg"] = round(sum(diffs) / len(diffs), 2)
        if info["motion_delta_avg"] < 1.8:
            info["issues"].append(f"Low visual motion across video (avg pixel delta {info['motion_delta_avg']}).")

    # 3. Also sample 2 frames 1.5s apart inside the opening hook to confirm real intra-scene motion!
    hook_a = proof_dir / "_hook_m1.png"
    hook_b = proof_dir / "_hook_m2.png"
    for p_tmp, ts in ((hook_a, 0.5), (hook_b, min(dur - 0.3, 2.2))):
        subprocess.run(
            [ffmpeg_exe, "-y", "-ss", f"{max(0.1, ts):.2f}", "-i", str(video_path), "-frames:v", "1", str(p_tmp)],
            capture_output=True,
            timeout=30,
        )
    if hook_a.exists() and hook_b.exists():
        with Image.open(hook_a) as ia, Image.open(hook_b) as ib:
            a_np = np.asarray(ia.convert("RGB").resize((160, 90)), dtype=np.float32)
            b_np = np.asarray(ib.convert("RGB").resize((160, 90)), dtype=np.float32)
            info["hook_intra_scene_motion"] = round(float(np.mean(np.abs(b_np - a_np))), 2)
        hook_a.unlink(missing_ok=True)
        hook_b.unlink(missing_ok=True)

    return info


def cmd_verify(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    _rec, a1, _a2, a3 = _load_project_models(db, args.project_id, require_agent1=True, require_agent2=False, require_agent3=True)
    assert a1 is not None and a3 is not None
    pdir = Path(a3.project_dir)
    proof_dir = pdir / "renders" / "qa_proof"
    target_vid = Path(a3.video_16x9_path) if (a3.video_16x9_path and Path(a3.video_16x9_path).exists()) else Path(a3.video_9x16_shorts_path)
    master_qa = _probe_and_verify_video(target_vid, proof_dir)
    t16_ok = bool(a3.thumbnail_16x9_path and Path(a3.thumbnail_16x9_path).exists() and Path(a3.thumbnail_16x9_path).stat().st_size > 8192)
    t9_ok = bool(a3.thumbnail_9x16_path and Path(a3.thumbnail_9x16_path).exists() and Path(a3.thumbnail_9x16_path).stat().st_size > 8192)
    return {
        "ok": len(master_qa["issues"]) == 0,
        "project_id": args.project_id,
        "master_qa": master_qa,
        "thumbnail_16x9_ok": t16_ok,
        "thumbnail_16x9_path": a3.thumbnail_16x9_path,
        "thumbnail_9x16_ok": t9_ok,
        "thumbnail_9x16_path": a3.thumbnail_9x16_path,
        "shorts_path": a3.video_9x16_shorts_path,
    }


def cmd_meta_list(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    dests = db.list_meta_destinations()
    safe_dests = []
    for d in dests:
        safe_dests.append({
            "id": d["id"],
            "label": d["label"],
            "youtube_channel_id": d.get("youtube_channel_id", ""),
            "fb_page_id": d.get("fb_page_id", ""),
            "fb_page_name": d.get("fb_page_name", ""),
            "has_fb_token": bool(d.get("fb_page_access_token")),
            "ig_user_id": d.get("ig_user_id", ""),
            "ig_username": d.get("ig_username", ""),
            "has_ig_token": bool(d.get("ig_access_token") or d.get("fb_page_access_token")),
            "followers_count": d.get("followers_count", 0),
        })
    return {"ok": True, "destinations": safe_dests}


def cmd_meta_discover(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    yt_chs = list_connected_youtube_channels(cfg, db)
    if args.fb_page_id:
        return save_manual_meta_destination(
            label=args.label or args.fb_page_id,
            fb_page_id=args.fb_page_id,
            fb_page_access_token=args.user_token,
            youtube_channel_id=args.youtube_channel_id or "",
            ig_user_id=args.ig_user_id or "",
            ig_username=args.ig_username or "",
            db=db,
        )
    return discover_and_save_meta_pages(
        user_access_token=args.user_token,
        app_id=args.app_id or "",
        app_secret=args.app_secret or "",
        yt_channels=yt_chs,
        db=db,
    )


def cmd_meta_publish(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    rec, a1, _a2, a3 = _load_project_models(db, args.project_id, require_agent1=True, require_agent2=False, require_agent3=True)
    assert a1 is not None and a3 is not None
    dest = db.get_meta_destination(args.dest_id) if args.dest_id else None
    if dest is None:
        ch_id = str(rec.get("target_channel_id") or "")
        dest = db.get_meta_destination_for_youtube_channel(ch_id)
    if dest is None:
        all_d = db.list_meta_destinations()
        if len(all_d) == 1:
            dest = all_d[0]
    if dest is None:
        raise ValueError("No mapped Meta destination found. Run `omni_cli.py meta-discover` or pass --dest-id.")

    targets = [t.strip().lower() for t in (args.targets or "fb_reel,ig_reel").split(",") if t.strip()]
    long_p = Path(a3.video_16x9_path) if (a3.video_16x9_path and Path(a3.video_16x9_path).exists()) else None
    reel_p: Optional[Path] = None
    reel_title_eff = a1.selected_title or a1.topic
    if int(args.short_index or 0) > 0 and a3.extra_shorts and int(args.short_index) <= len(a3.extra_shorts):
        ex_item = a3.extra_shorts[int(args.short_index) - 1] or {}
        cand = str(ex_item.get("path") or ex_item.get("video_path") or "")
        if cand and Path(cand).exists():
            reel_p = Path(cand)
            reel_title_eff = str(ex_item.get("clean_title") or ex_item.get("title") or reel_title_eff)
    if reel_p is None and a3.video_9x16_shorts_path and Path(a3.video_9x16_shorts_path).exists():
        reel_p = Path(a3.video_9x16_shorts_path)
    t16_p = Path(a3.thumbnail_16x9_path) if (a3.thumbnail_16x9_path and Path(a3.thumbnail_16x9_path).exists()) else None

    yt_url = (args.youtube_url or "").strip() or str(rec.get("youtube_url") or "").strip()
    long_desc = build_meta_caption(
        title=a1.selected_title or a1.topic,
        description=(a1.seo_description or "") + (f"\n\n⏱️ CHAPTERS:\n{a3.exact_chapters_text}" if a3.exact_chapters_text else ""),
        tags=list(a1.tags or []),
        linked_youtube_url=yt_url,
        is_reel=False,
    )
    reel_cap = build_meta_caption(
        title=reel_title_eff,
        description=a1.short_hook_script or a1.seo_description[:400],
        tags=list(a1.tags or []),
        linked_youtube_url=yt_url,
        is_reel=True,
    )
    return publish_project_to_meta(
        project_id=args.project_id,
        destination=dest,
        targets=targets,
        long_video_path=long_p,
        reel_video_path=reel_p,
        thumbnail_16x9_path=t16_p,
        title=a1.selected_title or a1.topic,
        long_description=long_desc,
        reel_caption=reel_cap,
        publish_mode=args.mode,
        scheduled_publish_at_iso=args.schedule_iso or None,
        db=db,
    )


def cmd_localize(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    """Channel-policy regional pack: US = 13 regions, India = all regional langs, for long + every Short."""
    pre_tr: Optional[Dict[str, Dict[str, Any]]] = None
    if args.translations_file:
        pre_tr = json.loads(Path(args.translations_file).read_text(encoding="utf-8"))
    langs_override = [c.strip() for c in (args.languages or "").split(",") if c.strip()] or None
    return run_channel_global_localization(
        args.project_id,
        config=cfg,
        db=db,
        pretranslated_by_lang=pre_tr,
        languages_override=langs_override,
        force=bool(args.force),
        include_shorts=not bool(args.no_shorts),
        generate_thumbnails=not bool(args.no_thumbnails),
    )


def cmd_publish_all(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    pids = [p.strip() for p in (args.project_ids or "").split(",") if p.strip()]
    return publish_all_rendered(
        config=cfg,
        db=db,
        channel_query=args.channel or "",
        project_ids=pids or None,
        dry_run=bool(args.dry_run),
        ensure_localized=not bool(args.skip_localize),
        api_captions=bool(args.api_captions),
        max_projects=int(args.max_projects or 0),
        include_cloud=not bool(args.no_cloud),
        include_meta=not bool(args.skip_meta),
        meta_only=bool(args.meta_only),
        meta_mode=str(args.meta_mode or "published"),
    )


def cmd_meta_pending(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    pids = [p.strip() for p in (args.project_ids or "").split(",") if p.strip()]
    return {
        "ok": True,
        **discover_meta_publishable_projects(
            db,
            channel_query=args.channel or "",
            project_ids=pids or None,
            include_cloud=not bool(args.no_cloud),
        ),
    }


def cmd_studio_pending(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    items = list_pending_studio_tasks(db, project_id=args.project_id or "")
    return {"ok": True, "count": len(items), "videos": items}


def cmd_studio_stage(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    res = stage_studio_uploads(args.project_id, args.role, Path(args.dest), db=db)
    return {"ok": True, **res}


def cmd_studio_mark(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    return mark_studio_task(args.project_id, args.role, args.lang, args.item, args.status, note=args.note or "", db=db)


def cmd_studio_endscreen_plan(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    plans = list_endscreen_plans(db, channel_query=args.channel or "", project_id=args.project_id or "")
    return {"ok": True, "count": len(plans), "videos": plans}


def cmd_studio_login(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    from backend.studio_dub_uploader import launch_studio_chrome_login

    return launch_studio_chrome_login(
        timeout_sec=int(args.timeout or 300),
        cdp_port=int(args.port or 9334),
    )


def cmd_studio_upload(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    from backend.studio_dub_uploader import upload_pending_studio_dubs

    roles = [r.strip() for r in (args.roles or "").split(",") if r.strip()] or None
    items = [it.strip() for it in (args.items or "").split(",") if it.strip()] or None
    return upload_pending_studio_dubs(
        project_id=(args.project_id or "").strip() or None,
        video_id_override=(args.video_id or "").strip() or None,
        channel_filter=(args.channel or "").strip() or None,
        roles_filter=roles,
        items_filter=items,
        api_captions_only=bool(args.api_captions_only),
        push_api_captions_first=bool(args.api_captions_first),
        headless=bool(args.headless),
        force=bool(args.force),
        cdp_port=int(args.port or 9334),
        config=cfg,
        db=db,
    )


def cmd_studio_link_shorts(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    from backend.studio_dub_uploader import link_shorts_related_videos

    return link_shorts_related_videos(
        project_id=(args.project_id or "").strip() or None,
        channel_filter=(args.channel or "").strip() or None,
        short_video_id=(args.short_id or "").strip() or None,
        dry_run=bool(args.dry_run),
        headless=not bool(args.visible),
        force=bool(args.force),
        cdp_port=int(args.port or 9334),
        config=cfg,
        db=db,
    )


def cmd_save_branding(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    ch_id, ch_title, _bp = _resolve_channel(db, args.channel)
    raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
    desc = str(raw.get("description") or "").strip()[:1000]
    kw = str(raw.get("keywords") or "").strip()[:480]
    niche = str(raw.get("recommended_niche") or "").strip()
    db.upsert_channel_profile(
        ch_id,
        channel_title=ch_title,
        default_niche=niche or None,
        description=desc or None,
        keywords=kw or None,
    )
    yt_msg = ""
    if bool(args.push_youtube):
        from backend.agent4_youtube_publisher import update_youtube_channel_branding

        ok_u, yt_msg = update_youtube_channel_branding(
            cfg, db, channel_id=ch_id, description=desc or None, keywords=kw or None
        )
        if not ok_u:
            return {"ok": False, "channel_id": ch_id, "error": yt_msg}
    return {
        "ok": True,
        "channel_id": ch_id,
        "channel_title": ch_title,
        "pushed_to_youtube": bool(args.push_youtube),
        "message": f"Saved branding kit for {ch_title}" + (f" ({yt_msg})" if yt_msg else ""),
    }


def cmd_series_list(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    rows = db.list_series(limit=100)
    out = []
    for row in rows:
        b = row.get("bible_data") or {}
        out.append(
            {
                "series_id": row.get("id") or b.get("series_id", ""),
                "title": row.get("title") or b.get("title", ""),
                "sub_niche": row.get("sub_niche") or b.get("sub_niche", ""),
                "language_tone": row.get("language_tone") or b.get("language_tone", ""),
                "characters": len(b.get("characters") or []),
                "episodes_done": len(b.get("episode_summaries") or []),
                "target_episodes": int(b.get("target_episodes") or 0),
            }
        )
    return {"ok": True, "count": len(out), "series": out}


def cmd_series_save(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    from backend.schemas import SeriesBible

    raw = json.loads(Path(args.file).read_text(encoding="utf-8"))
    bible = SeriesBible.model_validate(raw)
    b_dict = bible.model_dump()
    existing = db.get_series(bible.series_id) if bible.series_id else None
    if existing:
        db.update_series_bible(
            bible.series_id,
            b_dict,
            title=bible.title,
            premise=bible.premise,
        )
        sid = bible.series_id
    else:
        sid = db.create_series(
            title=bible.title,
            premise=bible.premise,
            sub_niche=bible.sub_niche,
            language_tone=bible.language_tone,
            bible_data=b_dict,
            series_id=bible.series_id or None,
        )
    return {"ok": True, "series_id": sid, "title": bible.title, "characters": len(bible.characters)}


def cmd_mine_reels(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    from backend.reel_miner import mine_viral_reels_from_local_video, mine_viral_reels_from_youtube

    src = str(args.source or "").strip()
    if args.project_id:
        rec = db.get_project(args.project_id)
        if not rec:
            raise ValueError(f"Project not found: {args.project_id}")
        a3 = rec.get("agent3_data") or {}
        src = src or str(a3.get("video_16x9_path") or "").strip()
    if not src:
        raise ValueError("Provide --project-id or --source <video_path_or_youtube_url>")
    out_dir = Path(args.out_dir) if args.out_dir else (cfg.projects_dir / f"reels_{args.project_id or 'mined'}")
    out_dir.mkdir(parents=True, exist_ok=True)
    is_yt = src.startswith("http://") or src.startswith("https://")
    if is_yt:
        res = mine_viral_reels_from_youtube(
            youtube_url=src,
            output_dir=out_dir,
            num_reels=int(args.count or 3),
            clip_duration_sec=float(args.duration or 45.0),
            burn_captions=not bool(args.no_captions),
            use_ai_scoring=True,
            config=cfg,
        )
    else:
        res = mine_viral_reels_from_local_video(
            video_path=Path(src),
            output_dir=out_dir,
            num_reels=int(args.count or 3),
            clip_duration_sec=float(args.duration or 45.0),
            burn_captions=not bool(args.no_captions),
            use_ai_scoring=True,
            config=cfg,
        )
    return {"ok": True, "output_dir": str(out_dir), "result": res}


def cmd_queue_list(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    ch_id = ""
    if args.channel:
        ch_id, _t, _bp = _resolve_channel(db, args.channel)
    items = db.list_channel_todos(channel_id=ch_id or None, status=(args.status or "pending"))
    return {"ok": True, "count": len(items), "items": items}


def cmd_gdrive_sync(args: argparse.Namespace, cfg: OmniStudioConfig, db: OmniDatabase) -> Dict[str, Any]:
    from storage.gdrive_sync import delete_all_backed_up_local_videos, sync_all_finished_projects_to_gdrive

    if bool(args.cleanup_only):
        res = delete_all_backed_up_local_videos(db, include_unbacked=False)
        return {"ok": True, "cleanup": res}
    res = sync_all_finished_projects_to_gdrive(db=db, also_sync_gcs=True)
    return {"ok": True, "sync": res}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="omni_cli", description="OmniCreator Studio v2 Headless Engine CLI")
    p.add_argument("--db-path", default="", help="Optional SQLite DB path override")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list-channels")

    p_ctx = sub.add_parser("channel-context")
    p_ctx.add_argument("--channel", required=True)

    p_cr = sub.add_parser("create-project")
    p_cr.add_argument("--channel", required=True)
    p_cr.add_argument("--topic", required=True)
    p_cr.add_argument("--niche", default="")
    p_cr.add_argument("--language", default="")
    p_cr.add_argument("--minutes", type=float, default=None)
    p_cr.add_argument("--format", default="long_and_short", choices=["long_and_short", "short_only"])
    p_cr.add_argument("--playlist", default="")
    p_cr.add_argument("--playlist-id", default="")
    p_cr.add_argument("--todo-id", default="")
    p_cr.add_argument("--series-id", default="")
    p_cr.add_argument("--episode", type=int, default=0)
    p_cr.add_argument("--source", default="antigravity_v2")

    p_sv = sub.add_parser("save-stage")
    p_sv.add_argument("--project-id", required=True)
    p_sv.add_argument("--stage", required=True, type=int, choices=[1, 2])
    p_sv.add_argument("--file", required=True)

    p_js = sub.add_parser("attach-motion-js")
    p_js.add_argument("--project-id", required=True)
    p_js.add_argument("--file", required=True)

    p_fh = sub.add_parser("flow-hybrid")
    p_fh.add_argument("--project-id", required=True)
    p_fh.add_argument("--hero-scenes", default="auto", help="auto | none | hook,climax | 1,5,12")
    p_fh.add_argument(
        "--hero-model",
        default="Veo 3.1 - Lite",
        help="Default: 'Veo 3.1 - Lite' (lowest Flow credit cost). Use 'Omni 1.2 Flash' for shots needing native synced audio.",
    )
    p_fh.add_argument("--hero-resolution", default="720p", choices=["360p", "720p"])
    p_fh.add_argument("--hero-duration", type=int, default=8)
    p_fh.add_argument("--hero-max-credits", type=int, default=30)
    p_fh.add_argument("--image-model", default="Nano Banana 3")
    p_fh.add_argument("--download-quality", default="upscaled", choices=["original", "upscaled"])
    p_fh.add_argument("--concurrency", type=int, default=3)
    p_fh.add_argument("--cinema-preset", default="")
    p_fh.add_argument("--flow-url", default="")
    p_fh.add_argument("--new-project", action="store_true")
    p_fh.add_argument("--no-characters", action="store_true")
    p_fh.add_argument("--no-hero", action="store_true")
    p_fh.add_argument("--no-thumbnails", action="store_true")
    p_fh.add_argument("--force", action="store_true")
    p_fh.add_argument("--full-hybrid-anim", action="store_true", default=False, help="Route scenes via hybrid_video_router (capped Flow Omni 1.2 Flash + parallel Vertex Veo 3.1 Lite + 0-credit 2K panels).")
    p_fh.add_argument("--max-flow-clips", type=int, default=6, help="Cap sequential Flow video clips in hybrid mode (default 6 = <=12 min & <=48 cr).")
    p_fh.add_argument("--max-veo-clips", type=int, default=8, help="Cap Vertex Veo 3.1 Lite I2V clips in hybrid mode (default 8).")

    p_rm = sub.add_parser("render-motion")
    p_rm.add_argument("--project-id", required=True)
    p_rm.add_argument("--style", default="")
    p_rm.add_argument("--width", type=int, default=0)
    p_rm.add_argument("--height", type=int, default=0)
    p_rm.add_argument("--fps", type=int, default=24)
    p_rm.add_argument("--backdrops", default="auto", choices=["auto", "on", "off"])
    p_rm.add_argument("--backdrop-reuse", default="pairs", choices=["pairs", "chapter", "unique"])
    p_rm.add_argument("--workers", type=int, default=4)
    p_rm.add_argument("--flow-url", default="")
    p_rm.add_argument("--skip-llm", action="store_true")
    p_rm.add_argument("--force", action="store_true")
    p_rm.add_argument("--skip-cloud-sync", action="store_true", default=False)

    p_as = sub.add_parser("assemble")
    p_as.add_argument("--project-id", required=True)
    p_as.add_argument("--tts", default="gemini_tts", choices=["gemini_tts"])
    p_as.add_argument("--lyria", default="auto", choices=["auto", "on", "off"])
    p_as.add_argument("--quality", default="auto", choices=["auto", "ai_keyframes_kenburns", "zero_cost_studio", "hybrid_cinema", "full_omni_video"])
    p_as.add_argument("--cinema-preset", default="")
    p_as.add_argument("--bgm-preset", default="")
    p_as.add_argument("--bgm-duck-db", type=float, default=None)
    p_as.add_argument("--native-foley-db", type=float, default=None, help="Ducked dB level for native character reactions/giggles under Narrator (default -10.0 dB).")
    p_as.add_argument("--narrator-speed", type=float, default=None, help="Pitch-preserving Narrator speech tempo multiplier (e.g. 1.10 or 1.15).")
    p_as.add_argument(
        "--channel-intro",
        default="auto",
        choices=["auto", "on", "off"],
        help="Mid-hook channel logo bumper: 'auto' skips 4s bumper on cold-traffic US channels & keeps it on DharmaGatha.",
    )
    p_as.add_argument("--extra-shorts", type=int, default=2)
    p_as.add_argument("--thumb-16x9", default="")
    p_as.add_argument("--thumb-9x16", default="")
    p_as.add_argument("--flow-url", default="")
    p_as.add_argument("--workers", type=int, default=4)
    p_as.add_argument("--no-subtitles", action="store_true")
    p_as.add_argument("--no-reuse", action="store_true")
    p_as.add_argument(
        "--animation-style",
        default="",
        choices=["", "cartoon_2d_full_bleed", "motion_comic_panel_fx", "cinematic_ken_burns_fx", "dramatic_zoom_fx", "gentle_pan"],
        help="Override animation style (e.g. motion_comic_panel_fx for previous still comic panels without bubbles).",
    )
    p_as.add_argument(
        "--comic-bubbles",
        action="store_true",
        default=False,
        help="Enable comic dialogue speech bubbles (OFF by default).",
    )
    p_as.add_argument(
        "--skip-cloud-sync",
        action="store_true",
        default=False,
        help="Skip blocking GCS + Google Drive backup after render.",
    )

    p_db = sub.add_parser("dub")
    p_db.add_argument("--project-id", required=True)
    p_db.add_argument("--languages", default="")
    p_db.add_argument("--translations-file", default="")
    p_db.add_argument("--remux-mp4", action="store_true")
    p_db.add_argument("--no-thumbnails", action="store_true")
    p_db.add_argument("--force", action="store_true")
    p_db.add_argument("--skip-cloud-sync", action="store_true", default=False)

    p_pb = sub.add_parser("publish")
    p_pb.add_argument("--project-id", required=True)
    p_pb.add_argument("--channel-id", default="")
    p_pb.add_argument("--privacy", default="unlisted", choices=["private", "unlisted", "public"])
    p_pb.add_argument("--short-privacy", default="")
    p_pb.add_argument("--publish-short", action="store_true")

    p_vf = sub.add_parser("verify")
    p_vf.add_argument("--project-id", required=True)

    sub.add_parser("meta-list")

    p_md = sub.add_parser("meta-discover", help="Discover/re-sync managed Facebook Pages & paired Instagram accounts")
    p_md.add_argument("--user-token", default="", help="Meta User Access Token (omit to re-sync using saved token)")
    p_md.add_argument("--app-id", default="")
    p_md.add_argument("--app-secret", default="")
    p_md.add_argument("--fb-page-id", default="")
    p_md.add_argument("--ig-user-id", default="")
    p_md.add_argument("--ig-username", default="")
    p_md.add_argument("--label", default="")
    p_md.add_argument("--youtube-channel-id", default="")

    p_mp = sub.add_parser("meta-publish")
    p_mp.add_argument("--project-id", required=True)
    p_mp.add_argument("--targets", default="fb_reel,ig_reel", help="Comma list: fb_long,fb_reel,ig_reel")
    p_mp.add_argument("--dest-id", default="")
    p_mp.add_argument("--mode", default="published", choices=["published", "scheduled", "draft"])
    p_mp.add_argument("--schedule-iso", default="")
    p_mp.add_argument("--short-index", type=int, default=0, help="0 = Hook Short, 1..N = Extra Short #N")
    p_mp.add_argument("--youtube-url", default="")

    p_lz = sub.add_parser("localize", help="Channel-policy dubs + subtitles + thumbnails for long video and all Shorts")
    p_lz.add_argument("--project-id", required=True)
    p_lz.add_argument("--translations-file", default="")
    p_lz.add_argument("--languages", default="", help="Optional override (comma-separated); default = channel policy")
    p_lz.add_argument("--no-shorts", action="store_true")
    p_lz.add_argument("--no-thumbnails", action="store_true")
    p_lz.add_argument("--force", action="store_true")

    p_pa = sub.add_parser("publish-all", help="Upload every rendered, unpublished video to YouTube + mapped Meta (FB/IG) with region-optimal slots")
    p_pa.add_argument("--channel", default="", help="Limit to one channel (id or title substring); default all")
    p_pa.add_argument("--project-ids", default="")
    p_pa.add_argument("--dry-run", action="store_true")
    p_pa.add_argument("--skip-localize", action="store_true")
    p_pa.add_argument("--api-captions", action="store_true", help="Upload subtitles via API (400 quota units each)")
    p_pa.add_argument("--max-projects", type=int, default=0)
    p_pa.add_argument("--no-cloud", action="store_true")
    p_pa.add_argument("--skip-meta", action="store_true", help="Skip Meta (Facebook/Instagram) cross-posting")
    p_pa.add_argument("--meta-only", action="store_true", help="Backfill Meta (Facebook/Instagram) only for rendered & already-uploaded videos")
    p_pa.add_argument("--meta-mode", default="published", choices=["published", "scheduled", "draft"], help="Facebook visibility mode (IG Reels always publish now)")

    p_mpend = sub.add_parser("meta-pending", help="List rendered & already-uploaded videos still pending Meta (FB/IG) cross-posting")
    p_mpend.add_argument("--channel", default="")
    p_mpend.add_argument("--project-ids", default="")
    p_mpend.add_argument("--no-cloud", action="store_true")

    p_sp = sub.add_parser("studio-pending", help="List YouTube Studio per-language audio/subtitle/thumbnail tasks")
    p_sp.add_argument("--project-id", default="")

    p_ss = sub.add_parser("studio-stage", help="Copy one video's pending Studio files into a browser upload folder")
    p_ss.add_argument("--project-id", required=True)
    p_ss.add_argument("--role", required=True, help="long | hook | main_short | detail_1 | detail_2 ...")
    p_ss.add_argument("--dest", required=True)

    p_sm = sub.add_parser("studio-mark", help="Record a Studio browser upload outcome")
    p_sm.add_argument("--project-id", required=True)
    p_sm.add_argument("--role", required=True)
    p_sm.add_argument("--lang", required=True, help="Language code (e.g. de-DE), 'all', or '_video' for end_screen/i_card/related_video")
    p_sm.add_argument("--item", required=True, choices=["audio", "subtitle", "thumbnail", "end_screen", "i_card", "related_video"])
    p_sm.add_argument("--status", required=True, choices=["done", "failed", "unavailable", "pending", "pending_long_public"])
    p_sm.add_argument("--note", default="")

    p_ep = sub.add_parser("studio-endscreen-plan", help="Plan YouTube Studio End Screens & i-button cards for uploaded long videos")
    p_ep.add_argument("--channel", default="")
    p_ep.add_argument("--project-id", default="")

    p_sl = sub.add_parser("studio-login", help="Open external Chrome on YouTube Studio once so persistent profile signs in normally")
    p_sl.add_argument("--timeout", type=int, default=300)
    p_sl.add_argument("--port", type=int, default=9334)

    p_su = sub.add_parser("studio-upload", help="Auto-upload pending .m4a dubs, .srt subtitles & localized .jpg thumbnails via external Chrome Playwright (+ optional API captions)")
    p_su.add_argument("--project-id", default="", help="Optional single project ID (default: all pending projects)")
    p_su.add_argument("--video-id", default="", help="Optional explicit YouTube video ID override")
    p_su.add_argument("--channel", default="", help="Optional channel ID or title filter")
    p_su.add_argument("--roles", default="", help="Comma-separated roles, e.g. long,hook,detail_1,detail_2")
    p_su.add_argument("--items", default="audio,subtitle,thumbnail,related_video", help="Comma-separated items: audio,subtitle,thumbnail,related_video")
    p_su.add_argument("--api-captions-only", action="store_true", help="Upload .srt captions via YouTube Data API only (no browser)")
    p_su.add_argument("--api-captions-first", action="store_true", help="Upload .srt captions via API before launching Chrome for .m4a/thumbnails")
    p_su.add_argument("--headless", action="store_true", help="Run external Chrome headless (requires already-signed-in profile)")
    p_su.add_argument("--force", action="store_true", help="Re-upload even if marked done")
    p_su.add_argument("--port", type=int, default=9334)

    p_sls = sub.add_parser("studio-link-shorts", help="Attach clickable YouTube Studio 'Related video' main-video pills across published Shorts ($0 API quota)")
    p_sls.add_argument("--channel", default="", help="Optional channel ID or title filter (default: all channels)")
    p_sls.add_argument("--project-id", default="", help="Optional project ID filter")
    p_sls.add_argument("--short-id", default="", help="Optional single Short YouTube video ID")
    p_sls.add_argument("--dry-run", action="store_true", help="Preview resolved Short -> Long video links without launching Chrome")
    p_sls.add_argument("--visible", action="store_true", help="Run Chrome with visible window instead of headless")
    p_sls.add_argument("--force", action="store_true", help="Re-link even if already marked done")
    p_sls.add_argument("--port", type=int, default=9334)

    p_sb = sub.add_parser("save-branding", help="Save channel branding JSON (bio, keywords, niche) to SQLite & optional YouTube push")
    p_sb.add_argument("--channel", required=True)
    p_sb.add_argument("--file", required=True)
    p_sb.add_argument("--push-youtube", action="store_true")

    sub.add_parser("series-list", help="List saved multi-episode Series Bibles")

    p_ssv = sub.add_parser("series-save", help="Save a Frontier-authored SeriesBible JSON to storage/series/")
    p_ssv.add_argument("--file", required=True)

    p_mr = sub.add_parser("mine-reels", help="Mine top viral vertical Reels/Shorts from a long video or YouTube URL")
    p_mr.add_argument("--project-id", default="")
    p_mr.add_argument("--source", default="")
    p_mr.add_argument("--out-dir", default="")
    p_mr.add_argument("--count", type=int, default=3)
    p_mr.add_argument("--duration", type=float, default=45.0)
    p_mr.add_argument("--no-captions", action="store_true")

    p_ql = sub.add_parser("queue-list", help="List Channel To-Do Queue items for Antigravity batch runs")
    p_ql.add_argument("--channel", default="")
    p_ql.add_argument("--status", default="pending")

    p_gd = sub.add_parser("gdrive-sync", help="Backup finished renders to Google Drive + optional backed-up local cleanup")
    p_gd.add_argument("--cleanup-only", action="store_true")

    return p


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = OmniStudioConfig()
    db = OmniDatabase(args.db_path) if args.db_path else get_db()

    handlers = {
        "list-channels": cmd_list_channels,
        "channel-context": cmd_channel_context,
        "create-project": cmd_create_project,
        "save-stage": cmd_save_stage,
        "attach-motion-js": cmd_attach_motion_js,
        "flow-hybrid": cmd_flow_hybrid,
        "render-motion": cmd_render_motion,
        "assemble": cmd_assemble,
        "dub": cmd_dub,
        "publish": cmd_publish,
        "verify": cmd_verify,
        "meta-list": cmd_meta_list,
        "meta-discover": cmd_meta_discover,
        "meta-publish": cmd_meta_publish,
        "meta-pending": cmd_meta_pending,
        "localize": cmd_localize,
        "publish-all": cmd_publish_all,
        "studio-pending": cmd_studio_pending,
        "studio-stage": cmd_studio_stage,
        "studio-mark": cmd_studio_mark,
        "studio-endscreen-plan": cmd_studio_endscreen_plan,
        "studio-login": cmd_studio_login,
        "studio-upload": cmd_studio_upload,
        "studio-link-shorts": cmd_studio_link_shorts,
        "save-branding": cmd_save_branding,
        "series-list": cmd_series_list,
        "series-save": cmd_series_save,
        "mine-reels": cmd_mine_reels,
        "queue-list": cmd_queue_list,
        "gdrive-sync": cmd_gdrive_sync,
    }
    try:
        res = handlers[args.cmd](args, cfg, db)
        _emit_json(res)
        return 0 if res.get("ok", True) else 1
    except Exception as exc:
        logger.exception("omni_cli '%s' failed", args.cmd)
        _emit_json({
            "ok": False,
            "cmd": args.cmd,
            "error_type": type(exc).__name__,
            "error": str(exc),
        })
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

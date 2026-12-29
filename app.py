"""
OMNI STUDIO — Generic Multi-Niche Multi-Agent AI Video Engine on Streamlit (`app.py`)
=====================================================================================
Mobile- and tablet-responsive, sequential 4-step multi-agent studio:
  1. SEO & Hooks  ➔  2. Scene Scripting  ➔  3. Media Rendering  ➔  4. YT Publish

State is strictly preserved in `st.session_state` and persisted to SQLite (`storage/omni_studio.db`),
with heavy rendering & resumable YouTube uploads executed asynchronously via `worker.py`.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
import importlib as _importlib
import json
import os
import sys as _sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Ensure macOS Python.org builds always have a valid CA bundle for GCS & Google OAuth
if not os.environ.get("SSL_CERT_FILE"):
    try:
        import certifi as _certifi

        _ca_p = _certifi.where()
        if _ca_p and os.path.exists(_ca_p):
            os.environ["SSL_CERT_FILE"] = _ca_p
            os.environ.setdefault("REQUESTS_CA_BUNDLE", _ca_p)
    except Exception:
        pass

import streamlit as st

_LOCAL_RELOAD_ORDER = (
    "backend.schemas",
    "backend.config",
    "backend.renderers.ai_video",
    "storage.db",
    "storage.cloud_sync",
    "storage.gdrive_sync",
    "backend.flow_mcp_bridge",
    "backend.zero_cost_studio",
    "backend.threejs_video_engine",
    "backend.reel_miner",
    "backend.channel_calendar",
    "backend.series_engine",
    "render_engine.foley_sfx",
    "render_engine.audio_mixer",
    "render_engine.motion_graphics",
    "render_engine.subtitle_engine",
    "render_engine.thumbnail_studio",
    "backend.agent1_seo_storyboard",
    "backend.agent2_scene_scripter",
    "backend.agent3_media_composer",
    "backend.agent4_youtube_publisher",
    "backend.channel_blueprints",
    "backend.channel_batch_runner",
    "backend.trend_researcher",
    "backend.multilang_dubbing",
    "backend.hybrid_video_router",
    "backend.meta_publisher",
    "backend.global_localization",
    "backend.publish_all",
    "backend.studio_dub_uploader",
)
_CORE_CASCADE_MODULES = {
    "backend.schemas",
    "backend.config",
    "backend.renderers.ai_video",
    "storage.db",
    "render_engine.foley_sfx",
    "render_engine.audio_mixer",
    "render_engine.thumbnail_studio",
}


def _reload_stale_local_modules() -> None:
    """Reloads local modules in topological order if their files changed after process boot."""
    cascade_reload = False
    reloaded_storage_db = False
    for mod_name in _LOCAL_RELOAD_ORDER:
        mod = _sys.modules.get(mod_name)
        if mod is None:
            continue
        mod_file = Path(getattr(mod, "__file__", "") or "")
        cur_mtime = mod_file.stat().st_mtime if mod_file.exists() else 0.0
        prev_mtime = getattr(mod, "_OMNI_LOADED_MTIME", None)
        if prev_mtime is None and not cascade_reload:
            setattr(mod, "_OMNI_LOADED_MTIME", cur_mtime)
            continue
        if not cascade_reload and prev_mtime == cur_mtime:
            continue
        prev_adc_cache = (
            dict(getattr(mod, "_VERTEX_ADC_CACHE", {}) or {})
            if mod_name == "backend.config"
            else None
        )
        reloaded_mod = _importlib.reload(mod)
        if mod_name == "backend.config" and prev_adc_cache:
            if prev_adc_cache.get("checked") and prev_adc_cache.get("creds") is not None:
                reloaded_mod._VERTEX_ADC_CACHE.update(prev_adc_cache)
        setattr(reloaded_mod, "_OMNI_LOADED_MTIME", cur_mtime)
        if mod_name in _CORE_CASCADE_MODULES:
            cascade_reload = True
        if mod_name == "storage.db":
            reloaded_storage_db = True
    if reloaded_storage_db:
        worker_mod = _sys.modules.get("worker")
        worker_inst = getattr(worker_mod, "_WORKER_SINGLETON", None) if worker_mod else None
        db_mod = _sys.modules.get("storage.db")
        if worker_inst is not None and db_mod is not None and hasattr(db_mod, "get_db"):
            worker_inst.db = db_mod.get_db()


def _stamp_loaded_module_mtimes() -> None:
    """Records initial on-disk mtimes so cold boots skip reloads until a file actually changes."""
    for mod_name in _LOCAL_RELOAD_ORDER:
        mod = _sys.modules.get(mod_name)
        if mod is None or hasattr(mod, "_OMNI_LOADED_MTIME"):
            continue
        mod_file = Path(getattr(mod, "__file__", "") or "")
        if mod_file.exists():
            setattr(mod, "_OMNI_LOADED_MTIME", mod_file.stat().st_mtime)


try:
    _reload_stale_local_modules()
except Exception:
    pass

from backend.agent1_seo_storyboard import run_agent1_seo_and_storyboard
from backend.agent2_scene_scripter import enhance_all_scenes_to_cinema, run_agent2_scene_scripting
from backend.agent3_media_composer import (
    estimate_render_cost_usd,
    is_python_fallback_plate,
    regenerate_single_scene_frame,
    run_agent3_keyframe_preview_batch,
    run_agent3_media_pipeline,
    select_hybrid_hero_scene_indices,
)
from backend.global_localization import run_agent3_with_global_localization
from backend.publish_all import (
    discover_meta_publishable_projects,
    list_pending_studio_tasks,
    publish_all_rendered,
    publish_project_meta_pack,
)
from backend.agent4_youtube_publisher import (
    attach_thumbnail_to_published_video,
    build_related_videos_description_block,
    build_short_funnel_description,
    build_youtube_oauth_url,
    create_youtube_playlist,
    exchange_oauth_code_and_store,
    extract_youtube_video_id,
    fetch_all_channels_overview,
    fetch_youtube_channel_branding,
    fetch_youtube_channel_dashboard,
    format_channel_streamlit_secret_toml,
    get_valid_youtube_credentials,
    import_youtube_token_json,
    is_youtube_short_video,
    list_connected_youtube_channels,
    list_recent_channel_videos,
    list_user_youtube_playlists,
    post_youtube_top_comment,
    push_youtube_localizations_and_captions,
    resolve_guaranteed_short_title,
    run_agent4_youtube_publish,
    sync_connected_youtube_channels_metadata,
    update_youtube_channel_branding,
)
from render_engine.channel_intro import resolve_channel_intro_theme
from backend.multilang_dubbing import (
    DUB_LANGUAGE_PRESETS,
    GLOBAL_DUB_LANGUAGES,
    INDIAN_DUB_STYLES,
    generate_localized_thumbnails_for_dub_pack,
    generate_multilang_dub_pack,
    infer_default_channel_language,
    infer_primary_dub_code,
    infer_youtube_default_language,
    load_project_dub_manifest,
)

from backend.config import (
    ANIME_2D_PRESET,
    APP_SELECTABLE_LLM_MODELS,
    BGM_SCORE_PRESETS,
    CARTOON_3D_PRESET,
    CINEMA_STYLE_PRESETS,
    DEFAULT_BGM_PRESET,
    DEFAULT_CINEMA_PRESET,
    DHARMAGATHA_COMIC_PRESET,
    FLOW_SANITIZER_VERSION,
    HORROR_COMIC_PRESET,
    SFX_AUDIO_PROFILES,
    SUPPORTED_LANGUAGES,
    SUPPORTED_NICHES,
    UNIVERSAL_COMIC_PRESET,
    ModelUnavailableError,
    OmniStudioConfig,
    VoiceModelUnavailableError,
    build_flow_agent_copy_blocks,
    format_flow_prompts_export_txt,
    format_timestamp,
    get_active_app_llm_selection,
    get_flow_nano_banana_models,
    get_free_stock_api_keys,
    get_language_voice_profile,
    get_nano_banana_model_chain,
    is_comic_visual_preset,
    is_dharmagatha_channel,
    is_character_cast_channel,
    is_stylized_animation_preset,
    is_tutorial_video,
    sanitize_slug,
    set_active_app_llm_selection,
    sync_streamlit_secrets_to_env,
)
from backend.antigravity_bridge import (
    dispatch_to_antigravity,
    is_antigravity_live_api_configured,
    open_antigravity_desktop_app,
)
from backend.channel_blueprints import (
    FLAGSHIP_CHANNEL_BLUEPRINTS,
    infer_sfx_profile_from_context,
    match_blueprint_for_channel,
    seed_flagship_channel_blueprints,
)
from backend.channel_calendar import (
    compute_calendar_consistency_stats,
    generate_channel_branding_copy,
    generate_monthly_youtube_schedule,
    get_channel_calendar_default_times,
    get_recommended_publish_schedule,
    resolve_channel_publish_region,
)
from backend.channel_batch_runner import (
    load_channel_batch_state,
    request_channel_batch_cancel,
    resolve_channel_batch_defaults,
    run_channel_todo_batch,
    save_channel_batch_state,
)
from backend.trend_researcher import (
    TrendResearchReport,
    TrendTopicRecommendation,
    load_channel_trend_report,
    queue_trend_recommendation_to_todo,
    research_all_channels_parallel,
    research_trending_topics_for_channel,
    resolve_channel_trend_profile,
)
from backend.flow_mcp_bridge import (
    DEFAULT_FLOW_MCP_URL,
    FlowMCPClient,
    probe_flow_mcp,
    run_flow_mcp_pipeline,
    run_flow_zero_credit_images_pipeline,
)
from backend.zero_cost_studio import (
    extract_viral_shorts_from_long_video,
    run_zero_cost_stock_batch,
    suggest_stock_subject_lock,
)
from backend.threejs_video_engine import (
    BACKDROP_REUSE_MODES,
    THREEJS_STYLE_PRESETS,
    TUTORIAL_NON_ROBLOX_STYLES,
    auto_recommend_threejs_style,
    infer_channel_visual_theme,
    probe_threejs_runtime,
    run_threejs_batch_pipeline,
    sanitize_style_for_tutorial,
)
from backend.reel_miner import (
    extract_youtube_video_id_from_url,
    mine_viral_reels_from_local_video,
    mine_viral_reels_from_youtube,
)
from backend.schemas import (
    Agent1Output,
    Agent2Output,
    Agent3Output,
    Agent4Output,
    SceneClipSpec,
    SeriesBible,
    SeriesCharacterLock,
    StoryboardBeat,
)
from backend.series_engine import (
    build_series_episode_context,
    generate_locked_character_portrait,
    generate_series_bible_and_cast,
    record_episode_continuity,
)
from render_engine.audio_mixer import (
    GEMINI_VOICE_NAMES_LIST,
    build_episode_voice_cast,
    parse_scene_dialogue_lines,
)
from render_engine.thumbnail_studio import (
    _call_ai_image_generation,
    generate_high_ctr_thumbnail,
)
from storage.cloud_sync import (
    ensure_project_renders_local,
    is_cloud_sync_enabled,
    restore_projects_from_gcs_async,
    restore_projects_from_gcs_once,
)
from storage.gdrive_sync import (
    build_gdrive_oauth_url,
    delete_all_backed_up_local_videos,
    disconnect_gdrive,
    exchange_gdrive_oauth_code_and_store,
    format_gdrive_secret_toml,
    get_gdrive_status,
    get_local_storage_summary,
    has_local_or_cloud_media,
    hydrate_gdrive_token_from_env,
    infer_media_rel_key,
    sync_all_finished_projects_to_gdrive,
)
from storage.db import get_db
from worker import BudgetLimitExceededError, get_worker_manager

try:
    _stamp_loaded_module_mtimes()
except Exception:
    pass


def _safe_file_size(p: Optional[Any]) -> int:
    """Safely returns byte size of a path or 0 if deleted/replaced concurrently."""
    if not p:
        return 0
    try:
        return Path(p).stat().st_size
    except OSError:
        return 0

# ==============================================================================
# PAGE CONFIG & AITUBER-INSPIRED OBSIDIAN + EMERALD-TEAL STUDIO STYLING
# ==============================================================================
st.set_page_config(
    page_title="OMNI CREATOR — AI Video Autopilot Studio",
    page_icon="🎬",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Manrope:wght@400;500;600;700;800&display=swap');

    :root {
        --omni-bg: #08090C;
        --omni-surface: #101218;
        --omni-surface-2: #161922;
        --omni-border: rgba(255, 255, 255, 0.09);
        --omni-border-hi: rgba(0, 212, 170, 0.42);
        --omni-accent: #00D4AA;
        --omni-accent-hi: #00E8BC;
        --omni-accent-deep: #009B7D;
        --omni-amber: #F59E0B;
        --omni-text: #FCFCFC;
        --omni-muted: #9CA3AF;
    }

    html, body, [class*="css"], .stApp {
        font-family: 'Manrope', -apple-system, BlinkMacSystemFont, sans-serif !important;
        color: var(--omni-text);
    }
    .stApp {
        background:
            radial-gradient(ellipse 75% 42% at 50% -8%, rgba(0, 212, 170, 0.13) 0%, rgba(8, 9, 12, 0) 68%),
            radial-gradient(ellipse 45% 30% at 88% 8%, rgba(245, 158, 11, 0.06) 0%, rgba(8, 9, 12, 0) 65%),
            #08090C;
    }
    .block-container {
        padding-top: 1.05rem !important;
        padding-bottom: 3rem !important;
        max-width: 1180px !important;
    }

    /* Floating Glass Pill Navbar (AITuber-inspired, Obsidian + Electric Emerald) */
    .omni-header {
        background: rgba(16, 18, 24, 0.90);
        backdrop-filter: blur(14px);
        border: 1px solid rgba(255, 255, 255, 0.10);
        border-radius: 20px;
        padding: 15px 22px;
        margin-bottom: 14px;
        box-shadow: 0 12px 34px rgba(0, 0, 0, 0.55), inset 0 1px 0 rgba(255, 255, 255, 0.07);
    }
    .omni-header-top {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 12px;
    }
    .omni-brand {
        display: inline-flex;
        align-items: center;
        gap: 11px;
    }
    .omni-brand-icon {
        width: 36px;
        height: 36px;
        border-radius: 10px;
        background: linear-gradient(135deg, #00E5B8 0%, #00A884 100%);
        color: #041310;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        font-size: 1.05rem;
        font-weight: 800;
        box-shadow: 0 0 18px rgba(0, 212, 170, 0.38);
    }
    .omni-header h1 {
        margin: 0;
        font-size: 1.48rem;
        font-weight: 800;
        letter-spacing: -0.4px;
        color: #FCFCFC;
        line-height: 1.1;
    }
    .omni-brand-accent {
        color: #00D4AA;
    }
    .omni-brand-tag {
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.68rem;
        font-weight: 700;
        letter-spacing: 0.12em;
        text-transform: uppercase;
        padding: 3px 9px;
        border-radius: 999px;
        background: rgba(0, 212, 170, 0.12);
        border: 1px solid rgba(0, 212, 170, 0.34);
        color: #5EEAD4;
    }
    .omni-meta-chips {
        display: flex;
        flex-wrap: wrap;
        gap: 8px;
        margin-top: 11px;
    }
    .omni-chip {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 4px 12px;
        border-radius: 999px;
        background: rgba(255, 255, 255, 0.04);
        border: 1px solid rgba(255, 255, 255, 0.10);
        color: #E5E7EB;
        font-size: 0.81rem;
        font-weight: 600;
    }
    .omni-chip-cloud {
        background: rgba(0, 212, 170, 0.14);
        border-color: rgba(0, 212, 170, 0.42);
        color: #6EE7B7;
    }

    /* Section Eyebrow & Display Headings (AITuber signature dot + tracked small caps) */
    .omni-eyebrow {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.74rem;
        font-weight: 700;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: #00D4AA;
        margin: 4px 0 4px 0;
    }
    .omni-eyebrow-dot {
        width: 7px;
        height: 7px;
        border-radius: 50%;
        background: #00D4AA;
        box-shadow: 0 0 8px rgba(0, 212, 170, 0.85);
        display: inline-block;
    }
    .omni-section-h2 {
        margin: 0 0 4px 0;
        font-size: 1.65rem;
        font-weight: 800;
        letter-spacing: -0.5px;
        color: #FCFCFC;
        line-height: 1.18;
    }
    .omni-section-h2 .accent-dot {
        color: #00D4AA;
    }
    .omni-section-sub {
        margin: 0 0 14px 0;
        color: #9CA3AF;
        font-size: 0.92rem;
    }
    .omni-hero-strip {
        background: linear-gradient(135deg, rgba(16, 18, 24, 0.96) 0%, rgba(12, 24, 24, 0.92) 100%);
        border: 1px solid rgba(0, 212, 170, 0.22);
        border-radius: 18px;
        padding: 18px 22px;
        margin-bottom: 16px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 14px;
    }
    .omni-hero-title {
        font-size: 1.52rem;
        font-weight: 800;
        letter-spacing: -0.45px;
        color: #FCFCFC;
        margin: 2px 0 4px 0;
    }
    .omni-hero-grad {
        background: linear-gradient(90deg, #00E5B8 0%, #38BDF8 55%, #F59E0B 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
    }
    .omni-hero-pills {
        display: flex;
        flex-wrap: wrap;
        gap: 7px;
    }
    .omni-pill-mini {
        font-size: 0.76rem;
        font-weight: 700;
        padding: 4px 10px;
        border-radius: 999px;
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.11);
        color: #D1D5DB;
    }

    /* Visual Template Cards (100% Copyright-Free Google Studio Artwork) */
    .omni-tpl-card {
        background: #101218;
        border: 1px solid rgba(255, 255, 255, 0.09);
        border-radius: 16px;
        overflow: hidden;
        margin-bottom: 8px;
        transition: border-color 0.2s ease, transform 0.2s ease, box-shadow 0.2s ease;
    }
    .omni-tpl-card:hover {
        border-color: rgba(0, 212, 170, 0.55);
        box-shadow: 0 10px 26px rgba(0, 0, 0, 0.50), 0 0 0 1px rgba(0, 212, 170, 0.18);
    }
    .omni-tpl-media {
        position: relative;
        width: 100%;
        aspect-ratio: 16 / 9;
        overflow: hidden;
        background: #0B0D12;
    }
    .omni-tpl-media img {
        width: 100%;
        height: 100%;
        object-fit: cover;
        display: block;
    }
    .omni-tpl-overlay {
        position: absolute;
        inset: 0;
        background: linear-gradient(180deg, rgba(8, 9, 12, 0.08) 25%, rgba(8, 9, 12, 0.88) 100%);
    }
    .omni-tpl-badge {
        position: absolute;
        top: 10px;
        left: 10px;
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.68rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        padding: 3px 9px;
        border-radius: 999px;
        background: rgba(8, 9, 12, 0.78);
        border: 1px solid rgba(0, 212, 170, 0.45);
        color: #5EEAD4;
        backdrop-filter: blur(6px);
    }
    .omni-tpl-len {
        position: absolute;
        top: 10px;
        right: 10px;
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.68rem;
        font-weight: 700;
        padding: 3px 8px;
        border-radius: 999px;
        background: rgba(8, 9, 12, 0.78);
        border: 1px solid rgba(245, 158, 11, 0.40);
        color: #FCD34D;
    }
    .omni-tpl-body {
        padding: 11px 14px 12px 14px;
    }
    .omni-tpl-title {
        font-size: 0.96rem;
        font-weight: 800;
        color: #FCFCFC;
        margin: 0 0 3px 0;
        letter-spacing: -0.2px;
    }
    .omni-tpl-desc {
        font-size: 0.79rem;
        color: #9CA3AF;
        margin: 0;
        line-height: 1.35;
    }

    /* Sleek Thin Step Progress Track */
    .omni-step-track {
        height: 5px;
        width: 100%;
        background: #171A23;
        border-radius: 999px;
        overflow: hidden;
        margin: 4px 0 12px 0;
    }
    .omni-step-fill {
        height: 100%;
        border-radius: 999px;
        background: linear-gradient(90deg, #00D4AA 0%, #38BDF8 65%, #F59E0B 100%);
        box-shadow: 0 0 12px rgba(0, 212, 170, 0.55);
        transition: width 0.35s ease;
    }

    /* Signature Primary Buttons (Electric Emerald-Teal with High-Contrast Deep Ink -> WCAG AAA!) */
    div.stButton > button[kind="primary"],
    div.stButton > button[data-testid="stBaseButton-primary"],
    div[data-testid="stFormSubmitButton"] > button {
        background: linear-gradient(180deg, #00E5B8 0%, #00C89E 65%, #00A884 100%) !important;
        color: #041310 !important;
        border: 1px solid #5EEAD4 !important;
        border-radius: 12px !important;
        font-weight: 800 !important;
        letter-spacing: 0.1px !important;
        padding: 0.58rem 1.08rem !important;
        text-shadow: none !important;
        box-shadow: 0 3px 0 #006E58, 0 8px 22px rgba(0, 212, 170, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.45) !important;
        transition: transform 0.10s ease, box-shadow 0.12s ease, filter 0.15s ease !important;
    }
    div.stButton > button[kind="primary"]:hover:not(:disabled),
    div.stButton > button[data-testid="stBaseButton-primary"]:hover:not(:disabled),
    div[data-testid="stFormSubmitButton"] > button:hover:not(:disabled) {
        filter: brightness(1.06) !important;
        transform: translateY(-1px) !important;
        box-shadow: 0 4px 0 #006E58, 0 12px 28px rgba(0, 212, 170, 0.42), inset 0 1px 0 rgba(255, 255, 255, 0.55) !important;
    }
    div.stButton > button[kind="primary"]:active:not(:disabled),
    div.stButton > button[data-testid="stBaseButton-primary"]:active:not(:disabled),
    div[data-testid="stFormSubmitButton"] > button:active:not(:disabled) {
        transform: translateY(2px) !important;
        box-shadow: 0 1px 0 #006E58, 0 3px 8px rgba(0, 212, 170, 0.22) !important;
    }

    /* Secondary Buttons (Matte Graphite Pill Surfaces) */
    div.stButton > button[kind="secondary"],
    div.stButton > button[data-testid="stBaseButton-secondary"] {
        background: linear-gradient(180deg, #191D28 0%, #12151D 100%) !important;
        color: #F3F4F6 !important;
        border: 1px solid rgba(255, 255, 255, 0.12) !important;
        border-radius: 12px !important;
        font-weight: 700 !important;
        padding: 0.55rem 0.95rem !important;
        box-shadow: 0 2px 0 #050608, 0 5px 14px rgba(0, 0, 0, 0.40), inset 0 1px 0 rgba(255, 255, 255, 0.08) !important;
        transition: transform 0.10s ease, box-shadow 0.12s ease, border-color 0.15s ease !important;
    }
    div.stButton > button[kind="secondary"]:hover:not(:disabled),
    div.stButton > button[data-testid="stBaseButton-secondary"]:hover:not(:disabled) {
        background: linear-gradient(180deg, #202636 0%, #161A25 100%) !important;
        border-color: rgba(0, 212, 170, 0.55) !important;
        color: #FFFFFF !important;
        transform: translateY(-1px) !important;
        box-shadow: 0 3px 0 #050608, 0 8px 18px rgba(0, 0, 0, 0.55) !important;
    }
    div.stButton > button[kind="secondary"]:active:not(:disabled),
    div.stButton > button[data-testid="stBaseButton-secondary"]:active:not(:disabled) {
        transform: translateY(1px) !important;
    }

    /* Download Buttons (Warm Amber-Gold Studio Export) */
    div.stDownloadButton > button {
        background: linear-gradient(180deg, #F59E0B 0%, #D97706 100%) !important;
        color: #1A0F00 !important;
        border: 1px solid #FCD34D !important;
        border-radius: 12px !important;
        font-weight: 800 !important;
        box-shadow: 0 3px 0 #92400E, 0 7px 16px rgba(245, 158, 11, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.35) !important;
        transition: transform 0.10s ease, box-shadow 0.12s ease !important;
    }
    div.stDownloadButton > button:hover {
        filter: brightness(1.07) !important;
        transform: translateY(-1px) !important;
    }

    /* Disabled Buttons */
    div.stButton > button:disabled {
        background: #0F1117 !important;
        color: #4B5563 !important;
        border: 1px solid rgba(255, 255, 255, 0.06) !important;
        box-shadow: none !important;
        transform: none !important;
        opacity: 0.70 !important;
    }
    div.stButton > button p, div.stDownloadButton > button p {
        color: inherit !important;
        font-weight: inherit !important;
    }

    /* Solid Structured Processing Deck & Stage Cards */
    .omni-process-deck {
        background: linear-gradient(180deg, #12151E 0%, #0D1017 100%);
        border: 1px solid rgba(0, 212, 170, 0.34);
        border-radius: 16px;
        padding: 18px 20px;
        margin: 14px 0 18px 0;
        box-shadow: 0 12px 28px rgba(0, 0, 0, 0.50), inset 0 1px 0 rgba(255, 255, 255, 0.06);
    }
    .omni-process-hdr {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 12px;
        flex-wrap: wrap;
        gap: 8px;
    }
    .omni-process-title {
        font-size: 1.06rem;
        font-weight: 800;
        color: #FCFCFC;
        display: inline-flex;
        align-items: center;
        gap: 9px;
    }
    .omni-live-dot {
        width: 10px;
        height: 10px;
        border-radius: 50%;
        background: #00D4AA;
        box-shadow: 0 0 12px #00D4AA;
        display: inline-block;
        animation: omniPulse 1.4s ease-in-out infinite;
    }
    .omni-done-dot {
        width: 10px;
        height: 10px;
        border-radius: 50%;
        background: #10B981;
        display: inline-block;
    }
    @keyframes omniPulse {
        0%, 100% { opacity: 1; transform: scale(1); }
        50% { opacity: 0.45; transform: scale(1.25); }
    }
    .omni-stage-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        gap: 12px;
        padding: 10px 14px;
        border-radius: 12px;
        background: #0C0E14;
        border: 1px solid rgba(255, 255, 255, 0.07);
        margin-bottom: 8px;
        font-size: 0.90rem;
    }
    .omni-stage-row-active {
        background: linear-gradient(90deg, rgba(0, 212, 170, 0.14) 0%, rgba(12, 14, 20, 0.96) 100%);
        border-color: rgba(0, 212, 170, 0.50);
    }
    .omni-stage-row-done {
        border-color: rgba(16, 185, 129, 0.35);
    }
    .omni-stage-name { color: #FCFCFC; font-weight: 700; }
    .omni-stage-detail {
        color: #D1D5DB;
        font-size: 0.84rem;
        text-align: right;
        display: inline-flex;
        align-items: center;
        gap: 8px;
    }
    .omni-badge {
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 700;
        white-space: nowrap;
    }
    .omni-badge-done { background: rgba(16, 185, 129, 0.20); color: #6EE7B7; border: 1px solid rgba(16, 185, 129, 0.50); }
    .omni-badge-run  { background: rgba(0, 212, 170, 0.20); color: #5EEAD4; border: 1px solid rgba(0, 212, 170, 0.55); }
    .omni-badge-wait { background: #181B24; color: #9CA3AF; border: 1px solid rgba(255, 255, 255, 0.10); }
    .omni-badge-err  { background: rgba(220, 38, 38, 0.22); color: #FCA5A5; border: 1px solid rgba(248, 113, 113, 0.55); }

    /* Live Cost Estimator Strip */
    .omni-cost-card {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 10px;
        padding: 12px 16px;
        margin: 8px 0 12px 0;
        border-radius: 14px;
        background: linear-gradient(90deg, rgba(0, 212, 170, 0.12) 0%, rgba(16, 18, 24, 0.96) 65%);
        border: 1px solid rgba(0, 212, 170, 0.36);
        box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
    }
    .omni-cost-main { color: #ECFDF5; font-size: 0.96rem; font-weight: 700; }
    .omni-cost-sub  { color: #9CA3AF; font-size: 0.84rem; }
    .omni-cost-save {
        padding: 3px 10px;
        border-radius: 999px;
        background: rgba(0, 212, 170, 0.18);
        color: #5EEAD4;
        border: 1px solid rgba(0, 212, 170, 0.50);
        font-size: 0.77rem;
        font-weight: 700;
    }

    /* Matte Obsidian Surfaces for Containers, Metrics, Expanders, Tabs */
    div[data-testid="stVerticalBlockBorderWrapper"] {
        background: rgba(16, 18, 24, 0.72) !important;
        border-color: rgba(255, 255, 255, 0.09) !important;
        border-radius: 16px !important;
    }
    div[data-testid="stMetric"] {
        background: linear-gradient(180deg, #131620 0%, #0E1017 100%);
        border: 1px solid rgba(255, 255, 255, 0.09);
        border-radius: 14px;
        padding: 12px 16px;
        box-shadow: 0 6px 18px rgba(0, 0, 0, 0.35);
    }
    div[data-testid="stExpander"] {
        border: 1px solid rgba(255, 255, 255, 0.09) !important;
        border-radius: 14px !important;
        background: rgba(16, 18, 24, 0.72) !important;
    }
    button[data-baseweb="tab"][aria-selected="true"] {
        color: #00D4AA !important;
    }
    div[data-baseweb="tab-highlight"] {
        background-color: #00D4AA !important;
    }

    /* Matching Obsidian Lock Screen Card */
    .omni-lock-hero {
        text-align: center;
        padding: 28px 24px 18px 24px;
        background: linear-gradient(155deg, #131722 0%, #0E1017 65%, #090B10 100%);
        border: 1px solid rgba(0, 212, 170, 0.34);
        border-radius: 20px 20px 6px 6px;
        box-shadow: 0 16px 40px rgba(0, 0, 0, 0.62), inset 0 1px 0 rgba(255, 255, 255, 0.08);
        margin-bottom: -10px;
    }
    .omni-lock-emblem {
        width: 66px;
        height: 66px;
        margin: 0 auto 14px auto;
        border-radius: 18px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 1.9rem;
        background: linear-gradient(135deg, #00E5B8 0%, #00A884 100%);
        color: #041310;
        border: 1px solid #5EEAD4;
        box-shadow: 0 4px 0 #006E58, 0 12px 28px rgba(0, 212, 170, 0.38);
    }
    .omni-lock-hero h2 { margin: 0; color: #FCFCFC; font-size: 1.55rem; font-weight: 800; letter-spacing: -0.3px; }
    .omni-lock-hero p  { margin: 6px 0 0 0; color: #9CA3AF; font-size: 0.92rem; }
    div[data-testid="stForm"] {
        background: linear-gradient(180deg, #101218 0%, #0B0D12 100%) !important;
        border: 1px solid rgba(0, 212, 170, 0.28) !important;
        border-top: none !important;
        border-radius: 0 0 20px 20px !important;
        padding: 18px 24px 24px 24px !important;
        box-shadow: 0 18px 40px rgba(0, 0, 0, 0.55) !important;
    }
    @media (max-width: 768px) {
        .block-container {
            padding-left: 0.75rem !important;
            padding-right: 0.75rem !important;
        }
        .omni-header h1 { font-size: 1.24rem; }
        .omni-hero-title { font-size: 1.25rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ==============================================================================
# ISOLATED SESSION STATE INITIALIZATION & SQLITE SYNC
# ==============================================================================
def _init_session_state() -> None:
    defaults: Dict[str, Any] = {
        "omni_step": 0,
        "omni_project_id": None,
        "omni_topic": "",
        "omni_niche": SUPPORTED_NICHES[2],  # AI & Future Tech default
        "omni_language": SUPPORTED_LANGUAGES[0],
        "omni_cinema_preset": DEFAULT_CINEMA_PRESET,
        "omni_bgm_preset": DEFAULT_BGM_PRESET,
        "omni_sfx_profile": "auto",
        "omni_active_todo_id": "",
        "omni_custom_bgm_path": None,
        "omni_target_minutes": 6.0,
        "omni_video_format": "long_and_short",
        "omni_short_seconds": 45,
        "omni_channel_id": "",
        "omni_channel_title": "",
        "omni_playlist_id": "NONE",
        "omni_playlist_title": "(No Playlist)",
        "omni_creation_mode": "standalone",
        "omni_series_id": "",
        "omni_episode_number": 1,
        "newly_connected_secret_toml": "",
        "agent1_output": None,      # Dict matching Agent1Output
        "agent2_output": None,      # Dict matching Agent2Output
        "agent3_output": None,      # Dict matching Agent3Output
        "agent4_output": None,      # Dict matching Agent4Output
        "render_task_key": None,
        "publish_task_key": None,
        "publish_balloons_shown": False,
        "scene_page": 1,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _get_active_series_context(a1_obj: Optional[Agent1Output] = None) -> Optional[Dict[str, Any]]:
    """Loads Series continuity & locked lead portrait path when the active project belongs to a Series."""
    sid = (a1_obj.series_id if a1_obj else "") or st.session_state.get("omni_series_id", "")
    if not sid:
        return None
    s_rec = db.get_series(sid)
    if not s_rec or not s_rec.get("bible_data"):
        return None
    bible = SeriesBible.model_validate(s_rec["bible_data"])
    ep_num = (a1_obj.episode_number if (a1_obj and a1_obj.episode_number) else int(st.session_state.get("omni_episode_number") or 1))
    return build_series_episode_context(bible, ep_num)


def _clear_step1_widget_keys() -> None:
    """Clears cached Step 1 & Step 2 form widget state and bumps form revision nonces so browser inputs never show stale text."""
    for k in list(st.session_state.keys()):
        if k in ("a1_form_rev", "a2_form_rev"):
            continue
        if k.startswith(("a1_", "beat_", "sc_")):
            st.session_state.pop(k, None)
    st.session_state["a1_form_rev"] = int(st.session_state.get("a1_form_rev", 0)) + 1
    st.session_state["a2_form_rev"] = int(st.session_state.get("a2_form_rev", 0)) + 1


def _bump_step2_widget_rev() -> None:
    """Clears cached Step 2 scene inputs and bumps revision nonce so regenerated scenes render fresh voiceovers & prompts."""
    for k in list(st.session_state.keys()):
        if k != "a2_form_rev" and k.startswith("sc_"):
            st.session_state.pop(k, None)
    st.session_state["a2_form_rev"] = int(st.session_state.get("a2_form_rev", 0)) + 1


def _reset_workspace() -> None:
    _clear_step1_widget_keys()
    for k in [
        "omni_step",
        "omni_project_id",
        "omni_topic",
        "omni_episode_number",
        "input_topic_field",
        "input_niche_field",
        "input_lang_field",
        "input_dur_field",
        "input_video_format_field",
        "input_short_sec_field",
        "omni_video_format",
        "omni_short_seconds",
        "agent1_output",
        "agent2_output",
        "agent3_output",
        "agent4_output",
        "render_task_key",
        "publish_task_key",
        "publish_balloons_shown",
        "scene_page",
        "step4_channel_sel",
    ]:
        st.session_state.pop(k, None)
    _init_session_state()


def _load_project_into_session(project_id: str, *, target_step: Optional[int] = None) -> None:
    db = get_db()
    proj = db.get_project(project_id)
    if not proj:
        return
    _clear_step1_widget_keys()
    for k in (
        "input_topic_field",
        "input_niche_field",
        "input_lang_field",
        "input_dur_field",
        "input_video_format_field",
        "input_short_sec_field",
        "step4_channel_sel",
    ):
        st.session_state.pop(k, None)
    a1_saved = proj.get("agent1_data") if isinstance(proj.get("agent1_data"), dict) else {}
    eff_niche = (a1_saved.get("niche") or proj.get("niche") or SUPPORTED_NICHES[0])
    eff_lang = (a1_saved.get("language_tone") or proj.get("language_tone") or SUPPORTED_LANGUAGES[0])
    eff_fmt = str(a1_saved.get("video_format") or proj.get("video_format") or "long_and_short").strip()
    if eff_fmt not in ("long_and_short", "short_only"):
        eff_fmt = "long_and_short"
    eff_mins = float(a1_saved.get("target_duration_minutes") or proj.get("target_minutes") or (0.75 if eff_fmt == "short_only" else 6.0))
    st.session_state["omni_project_id"] = proj["id"]
    st.session_state["omni_topic"] = proj["topic"]
    st.session_state["omni_niche"] = eff_niche if eff_niche in SUPPORTED_NICHES else SUPPORTED_NICHES[0]
    st.session_state["omni_language"] = eff_lang if eff_lang in SUPPORTED_LANGUAGES else SUPPORTED_LANGUAGES[0]
    st.session_state["omni_video_format"] = eff_fmt
    st.session_state["omni_target_minutes"] = eff_mins
    st.session_state["omni_short_seconds"] = max(15, min(120, int(round(eff_mins * 60.0)))) if eff_fmt == "short_only" else 45
    # Always reset channel & playlist strictly from this project (never retain previous project's channel!)
    st.session_state["omni_channel_id"] = str(proj.get("target_channel_id") or "").strip()
    st.session_state["omni_channel_title"] = str(proj.get("target_channel_title") or "").strip()
    st.session_state["omni_playlist_id"] = str(proj.get("target_playlist_id") or "").strip() or "NONE"
    st.session_state["omni_playlist_title"] = str(proj.get("target_playlist_title") or "").strip() or "(No Playlist)"
    st.session_state["agent1_output"] = proj.get("agent1_data")
    st.session_state["agent2_output"] = proj.get("agent2_data")
    st.session_state["agent3_output"] = proj.get("agent3_data")
    st.session_state["agent4_output"] = proj.get("agent4_data")
    if proj.get("series_id"):
        st.session_state["omni_creation_mode"] = "series"
        st.session_state["omni_series_id"] = str(proj.get("series_id") or "")
        st.session_state["omni_episode_number"] = max(1, int(proj.get("episode_number") or 1))
    else:
        st.session_state["omni_creation_mode"] = "standalone"
        st.session_state["omni_series_id"] = ""
        st.session_state["omni_episode_number"] = 1
    st.session_state["omni_step"] = max(0, min(5, int(target_step if target_step is not None else (proj.get("current_step") or 1))))
    st.session_state["publish_balloons_shown"] = False
    # Restore finished video/thumbnail from Google Cloud Storage on-demand if missing locally
    if proj.get("agent3_data"):
        ensure_project_renders_local(project_id, proj["agent3_data"])


# ==============================================================================
# STUDIO PIN / PASSPHRASE LOCK SCREEN (HARDENED — ZERO COMMITTED HASHES)
# ==============================================================================
_PIN_SALT = "omni_studio_pin_v1:"
_PIN_MAX_ATTEMPTS = 5
_PIN_BASE_LOCKOUT_SEC = 60.0


@st.cache_resource
def _get_pin_lockout_store() -> Tuple[threading.Lock, Dict[str, Any]]:
    """Process-wide lockout state shared across all Streamlit reruns and browser sessions."""
    return (
        threading.Lock(),
        {
            "failures": 0,
            "lockout_until": 0.0,
            "lockout_level": 0,
        },
    )


def _is_remote_cloud_runtime() -> bool:
    app_dir = Path(__file__).resolve().parent
    is_streamlit_cloud = (
        str(app_dir).startswith("/mount/src/")
        or bool(os.getenv("STREAMLIT_SHARING_MODE", "").strip())
        or bool(os.getenv("STREAMLIT_CLOUD", "").strip())
        or bool(os.getenv("IS_STREAMLIT_CLOUD", "").strip())
    )
    is_readonly_dir = not os.access(app_dir, os.W_OK)
    return bool(
        is_streamlit_cloud
        or is_readonly_dir
        or os.getenv("K_SERVICE", "").strip()
        or os.getenv("CLOUD_RUN_JOB", "").strip()
        or os.getenv("OMNI_REQUIRE_PIN", "").strip().lower() in ("1", "true", "yes")
    )


def _is_studio_pin_configured() -> bool:
    return bool(
        os.getenv("STUDIO_LOCK_PIN", "").strip()
        or os.getenv("STUDIO_LOCK_PIN_SHA256", "").strip()
    )


def _pin_lockout_remaining_sec(now: Optional[float] = None) -> float:
    ts = time.monotonic() if now is None else float(now)
    lock, state = _get_pin_lockout_store()
    with lock:
        rem = float(state.get("lockout_until", 0.0)) - ts
        return max(0.0, rem)


def _record_pin_failure(now: Optional[float] = None) -> Tuple[int, float]:
    """Records a failed unlock attempt; locks out with escalating cooldown after `_PIN_MAX_ATTEMPTS`."""
    ts = time.monotonic() if now is None else float(now)
    lock, state = _get_pin_lockout_store()
    with lock:
        fails = int(state.get("failures", 0)) + 1
        state["failures"] = fails
        if fails >= _PIN_MAX_ATTEMPTS:
            level = min(3, int(state.get("lockout_level", 0)) + 1)
            cooldown = _PIN_BASE_LOCKOUT_SEC * (3 ** (level - 1))  # 60s -> 180s -> 540s
            state["lockout_level"] = level
            state["lockout_until"] = ts + cooldown
            state["failures"] = 0
            return fails, cooldown
        return fails, 0.0


def _reset_pin_failures() -> None:
    lock, state = _get_pin_lockout_store()
    with lock:
        state["failures"] = 0
        state["lockout_until"] = 0.0
        state["lockout_level"] = 0


def _save_local_studio_pin_to_secrets(pin_value: str) -> Path:
    """Persists a locally chosen passphrase to `.streamlit/secrets.toml` (gitignored & dockerignored, chmod 600)."""
    secrets_path = Path(__file__).resolve().parent / ".streamlit" / "secrets.toml"
    secrets_path.parent.mkdir(parents=True, exist_ok=True)
    escaped = pin_value.replace("\\", "\\\\").replace('"', '\\"')
    new_line = f'STUDIO_LOCK_PIN = "{escaped}"'
    existing = secrets_path.read_text(encoding="utf-8") if secrets_path.exists() else ""
    lines = existing.splitlines()
    replaced = False
    out_lines: List[str] = []
    for ln in lines:
        if ln.strip().startswith("STUDIO_LOCK_PIN") and "=" in ln:
            out_lines.append(new_line)
            replaced = True
        else:
            out_lines.append(ln)
    if not replaced:
        out_lines.append(new_line)
    secrets_path.write_text("\n".join(out_lines).rstrip() + "\n", encoding="utf-8")
    try:
        os.chmod(secrets_path, 0o600)
    except Exception:
        pass
    os.environ["STUDIO_LOCK_PIN"] = pin_value
    return secrets_path


def _verify_studio_pin(entered_pin: str) -> bool:
    candidate = (entered_pin or "").strip()
    if not candidate:
        return False
    override_pin = os.getenv("STUDIO_LOCK_PIN", "").strip()
    if override_pin:
        return hmac.compare_digest(candidate, override_pin)
    configured_sha256 = os.getenv("STUDIO_LOCK_PIN_SHA256", "").strip().lower()
    if configured_sha256:
        digest = hashlib.sha256(f"{_PIN_SALT}{candidate}".encode("utf-8")).hexdigest().lower()
        return hmac.compare_digest(digest, configured_sha256)
    return False


def _enforce_studio_pin_lock() -> None:
    if st.session_state.get("omni_studio_unlocked", False):
        return

    # Hide sidebar completely while locked so private projects & channels stay invisible
    st.markdown(
        """
        <style>
        [data-testid="stSidebar"], [data-testid="collapsedControl"] {
            display: none !important;
        }
        div[data-testid="stTextInput"] input {
            text-align: center !important;
            font-size: 1.25rem !important;
            letter-spacing: 0.2rem !important;
            font-weight: 700 !important;
            padding: 0.65rem 1rem !important;
            background: #090F1E !important;
            border: 1px solid #334155 !important;
            border-radius: 12px !important;
            color: #FFFFFF !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("<div style='height: 6vh;'></div>", unsafe_allow_html=True)
    _, lock_col, _ = st.columns([1.0, 1.35, 1.0])
    with lock_col:
        st.markdown(
            """
            <div class="omni-lock-hero">
                <div class="omni-lock-emblem">🔐</div>
                <h2>OMNI STUDIO</h2>
                <p>Private Creator Workspace · Enter your passphrase or PIN to unlock</p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if not _is_studio_pin_configured():
            if _is_remote_cloud_runtime():
                st.error(
                    "🔒 Studio lock is not configured (`STUDIO_LOCK_PIN` / `STUDIO_LOCK_PIN_SHA256` missing). "
                    "On Streamlit Cloud, open **Manage app → Settings → Secrets** and add "
                    "`STUDIO_LOCK_PIN = \"your-passphrase\"`. On Cloud Run, set it in Secret Manager / environment variables."
                )
                st.stop()

            st.info(
                "First-time local setup: set a Studio passphrase below (saved only to `.streamlit/secrets.toml`, "
                "excluded from Git & Docker), or continue directly on localhost."
            )
            with st.form("omni_local_pin_setup_form", clear_on_submit=False):
                new_pin = st.text_input(
                    "Create Studio Passphrase",
                    type="password",
                    max_chars=64,
                    placeholder="Choose a 6–64 character passphrase",
                    key="omni_local_pin_create",
                )
                setup_btn = st.form_submit_button("🔐 Save Passphrase & Unlock", use_container_width=True)
                if setup_btn:
                    cleaned_new = (new_pin or "").strip()
                    if len(cleaned_new) < 6:
                        st.error("Please choose a passphrase of at least 6 characters.")
                    else:
                        try:
                            _save_local_studio_pin_to_secrets(cleaned_new)
                        except OSError as exc:
                            st.error(
                                f"Cannot write `.streamlit/secrets.toml` on this filesystem ({exc}). "
                                "Set `STUDIO_LOCK_PIN` in your platform's Secrets / environment variables instead."
                            )
                            st.stop()
                        _reset_pin_failures()
                        st.session_state["omni_studio_unlocked"] = True
                        st.session_state.pop("omni_pin_error", None)
                        st.rerun()

            if st.button("💻 Continue on Localhost (No PIN)", use_container_width=True, key="omni_local_dev_bypass"):
                st.session_state["omni_studio_unlocked"] = True
                st.rerun()
            st.stop()

        rem_lock = _pin_lockout_remaining_sec()
        if rem_lock > 0.0:
            st.error(f"⏳ Too many failed attempts. Try again in {int(round(rem_lock))}s.")
            st.stop()

        with st.form("omni_pin_lock_form", clear_on_submit=False):
            pin_val = st.text_input(
                "Studio PIN",
                type="password",
                max_chars=64,
                placeholder="Enter passphrase or PIN",
                label_visibility="collapsed",
                key="omni_pin_input",
            )
            submitted = st.form_submit_button("🔓 Unlock Studio", use_container_width=True)
            if submitted:
                if _verify_studio_pin(pin_val):
                    _reset_pin_failures()
                    st.session_state["omni_studio_unlocked"] = True
                    st.session_state.pop("omni_pin_error", None)
                    st.rerun()
                else:
                    fails, cooldown = _record_pin_failure()
                    time.sleep(0.35)
                    if cooldown > 0.0:
                        st.session_state["omni_pin_error"] = (
                            f"Too many failed attempts. Locked for {int(round(cooldown))}s."
                        )
                    else:
                        left = max(0, _PIN_MAX_ATTEMPTS - fails)
                        st.session_state["omni_pin_error"] = (
                            f"Incorrect passphrase/PIN ({left} attempt{'s' if left != 1 else ''} left before cooldown)."
                        )

        err_msg = st.session_state.get("omni_pin_error")
        if err_msg:
            st.error(f"❌ {err_msg if isinstance(err_msg, str) else 'Incorrect PIN. Please try again.'}")

    st.stop()


sync_streamlit_secrets_to_env()
_enforce_studio_pin_lock()
_init_session_state()
cfg = OmniStudioConfig()
db = get_db()
worker = get_worker_manager()

# Restore cloud-backed projects asynchronously in the background so PIN unlock is instant!
restore_projects_from_gcs_async(db)
try:
    from backend.meta_publisher import hydrate_meta_destinations_from_env as _hydrate_meta_env

    _hydrate_meta_env(db)
except Exception:
    pass
try:
    hydrate_gdrive_token_from_env(db)
except Exception:
    pass
cloud_sync_active = is_cloud_sync_enabled()

# Seed flagship channel blueprints idempotently (metadata & To-Do queues only on normal UI loads; zero image cost!)
if not st.session_state.get("_flagship_blueprints_seeded"):
    try:
        seed_flagship_channel_blueprints(db, force_update_metadata=False, generate_art=False, config=cfg)
    except Exception:
        pass
    st.session_state["_flagship_blueprints_seeded"] = True


def _apply_channel_defaults_to_session(channel_id: str, channel_title: str, *, force: bool = False) -> None:
    """Applies saved per-channel defaults (Format, Cinema/Comic Style, Niche, Reference Voice/Language, BGM Preset, SFX Profile, Length) to session state."""
    if not force and st.session_state.get("agent1_output"):
        return
    prof = db.get_channel_profile(channel_id) or {}
    bp = match_blueprint_for_channel(channel_id, channel_title) or {}
    is_dg = is_dharmagatha_channel(channel_title) or (bp.get("blueprint_key") == "dharmagatha")

    saved_niche = (prof.get("default_niche") or bp.get("default_niche") or ("Religious & Devotional" if is_dg else "")).strip()
    saved_lang = (prof.get("default_language") or bp.get("default_language") or ("Hindi (Expressive Storytelling)" if is_dg else "")).strip() or infer_default_channel_language(
        channel_title, saved_niche
    )
    saved_bgm = (prof.get("default_bgm_preset") or bp.get("default_bgm_preset") or "").strip()
    saved_sfx = (prof.get("default_sfx_profile") or bp.get("default_sfx_profile") or ("mythic_comic" if is_dg else "auto")).strip()
    saved_min = float(prof.get("default_target_minutes") or bp.get("default_target_minutes") or 7.0)
    saved_fmt = str(bp.get("default_video_format") or "long_and_short").strip().lower()
    if saved_fmt not in ("long_and_short", "short_only"):
        saved_fmt = "long_and_short"
    saved_cinema = str(
        bp.get("default_cinema_preset")
        or (DHARMAGATHA_COMIC_PRESET if is_dg else DEFAULT_CINEMA_PRESET)
    ).strip()

    if saved_niche in SUPPORTED_NICHES:
        st.session_state["omni_niche"] = saved_niche
    if saved_lang in SUPPORTED_LANGUAGES:
        st.session_state["omni_language"] = saved_lang
    if saved_bgm in BGM_SCORE_PRESETS:
        st.session_state["omni_bgm_preset"] = saved_bgm
    if saved_sfx in SFX_AUDIO_PROFILES:
        st.session_state["omni_sfx_profile"] = saved_sfx
    if 1.0 <= saved_min <= 12.0:
        st.session_state["omni_target_minutes"] = saved_min
    st.session_state["omni_video_format"] = saved_fmt
    if saved_cinema in CINEMA_STYLE_PRESETS:
        st.session_state["omni_cinema_preset"] = saved_cinema

    if force:
        for _wk in (
            "input_niche_field",
            "input_lang_field",
            "input_bgm_preset_s1",
            "input_dur_field",
            "input_video_format_field",
            "input_cinema_preset_s1",
            "cinema_preset_s2",
            "render_cinema_preset_sel",
            "render_bgm_preset_sel",
            "opt_bgm_level",
        ):
            st.session_state.pop(_wk, None)


def _merge_connected_and_studio_channels(connected_list: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Combines OAuth-connected YouTube channels with configured local Studio Channel Profiles (e.g., The CORE ARC, Trading Titans)."""
    merged = [dict(c) for c in (connected_list or [])]
    seen_ids = {str(c.get("channel_id") or "").strip() for c in merged}
    seen_bp_keys = set()
    for c in merged:
        bp_m = match_blueprint_for_channel(str(c.get("channel_id") or ""), str(c.get("channel_title") or ""))
        if bp_m:
            seen_bp_keys.add(bp_m["blueprint_key"])

    for prof in db.list_channel_profiles():
        pid_c = str(prof.get("channel_id") or "").strip()
        ptitle = str(prof.get("channel_title") or "").strip() or pid_c
        if not pid_c or pid_c in seen_ids:
            continue
        bp_p = match_blueprint_for_channel(pid_c, ptitle)
        if bp_p and bp_p["blueprint_key"] in seen_bp_keys:
            continue
        merged.append(
            {
                "channel_id": pid_c,
                "channel_title": ptitle,
                "account_email": (prof.get("suggested_handle") or "").strip(),
                "is_local_profile": True,
                "suggested_name": (prof.get("suggested_name") or "").strip(),
            }
        )
        seen_ids.add(pid_c)
        if bp_p:
            seen_bp_keys.add(bp_p["blueprint_key"])
    return merged


def _get_cached_youtube_playlists(
    channel_id: str,
    *,
    force_refresh: bool = False,
    ttl_sec: float = 300.0,
) -> List[Dict[str, Any]]:
    """Session-caches YouTube playlists per channel so Step 0 only calls YouTube API once instead of 3x per render."""
    cid = (channel_id or "").strip()
    if not cid or not cid.startswith("UC"):
        return []
    cache_map: Dict[str, Tuple[float, List[Dict[str, Any]]]] = st.session_state.setdefault("yt_playlists_cache", {})
    now = time.monotonic()
    if not force_refresh and cid in cache_map:
        cached_ts, cached_pls = cache_map[cid]
        if (now - cached_ts) < ttl_sec:
            return cached_pls
    pls = list_user_youtube_playlists(cfg, db, channel_id=cid)
    cache_map[cid] = (now, pls)
    return pls


# Sync live YouTube channel names & @handles in the background once per session so login never blocks!
if not st.session_state.get("_yt_channels_live_synced"):
    st.session_state["_yt_channels_live_synced"] = True

    def _bg_sync_yt_meta() -> None:
        try:
            sync_connected_youtube_channels_metadata(cfg, db)
        except Exception:
            pass

    threading.Thread(target=_bg_sync_yt_meta, daemon=True, name="yt_meta_sync_boot").start()

# Hydrate all connected YouTube channels + configured Studio Channel Profiles
all_connected_channels = list_connected_youtube_channels(cfg, db)
all_studio_channels = _merge_connected_and_studio_channels(all_connected_channels)
if all_studio_channels:
    cur_sel_cid = st.session_state.get("omni_channel_id") or ""
    matched_cur_ch = next((c for c in all_studio_channels if (c.get("channel_id") or "") == cur_sel_cid), None)
    if matched_cur_ch:
        # Always keep session display title synced with the live channel title!
        st.session_state["omni_channel_title"] = matched_cur_ch.get("channel_title") or st.session_state.get("omni_channel_title", "")
    elif not cur_sel_cid:
        first_ch = all_studio_channels[0]
        st.session_state["omni_channel_id"] = first_ch.get("channel_id") or ""
        st.session_state["omni_channel_title"] = first_ch.get("channel_title") or "Connected YouTube Channel"
        _apply_channel_defaults_to_session(
            st.session_state["omni_channel_id"],
            st.session_state["omni_channel_title"],
            force=False,
        )

# Handle OAuth 2.0 callback `?code=...` cleanly if Google redirected back to Streamlit
query_code = st.query_params.get("code")
if query_code and st.session_state.get("_oauth_last_code") != str(query_code):
    # Recover exact redirect_uri from OAuth `state` parameter (works even in a brand-new browser tab!)
    query_state = str(st.query_params.get("state") or "").strip()
    st.session_state["_oauth_last_code"] = str(query_code)
    try:
        st.query_params.clear()
    except Exception:
        pass
    if query_state.startswith("gdrive|"):
        gd_redir = query_state.split("|", 1)[1].strip() or "http://localhost:8501"
        ok_gd, msg_gd, saved_gd = exchange_gdrive_oauth_code_and_store(
            str(query_code),
            cfg.youtube_client_secrets,
            redirect_uri=gd_redir,
            db=db,
            config=cfg,
        )
        if ok_gd and saved_gd:
            st.session_state["newly_connected_gdrive_secret_toml"] = format_gdrive_secret_toml(saved_gd)
            st.toast(msg_gd, icon="📁")
        else:
            st.toast(f"Google Drive OAuth note: {msg_gd}", icon="⚠️")
    else:
        cb_redirect = (
            query_state
            if query_state.startswith(("http://", "https://"))
            else (st.session_state.get("omni_oauth_redirect_uri") or "https://onebillionviews.streamlit.app")
        )
        ok_cb, msg_cb, saved_ch = exchange_oauth_code_and_store(
            str(query_code),
            cfg.youtube_client_secrets,
            redirect_uri=cb_redirect,
            db=db,
            config=cfg,
        )
        if ok_cb and saved_ch:
            st.session_state["omni_channel_id"] = saved_ch.get("channel_id") or ""
            st.session_state["omni_channel_title"] = saved_ch.get("channel_title") or ""
            st.session_state["omni_playlist_id"] = "NONE"
            st.session_state["omni_playlist_title"] = "(No Playlist)"
            st.session_state["newly_connected_secret_toml"] = format_channel_streamlit_secret_toml(saved_ch)
            all_connected_channels = list_connected_youtube_channels(cfg, db)
            try:
                seed_flagship_channel_blueprints(db, force_update_metadata=False, generate_art=False, config=cfg)
            except Exception:
                pass
            all_studio_channels = _merge_connected_and_studio_channels(all_connected_channels)
            _apply_channel_defaults_to_session(
                st.session_state["omni_channel_id"],
                st.session_state["omni_channel_title"],
                force=True,
            )
            st.toast(msg_cb, icon="✅")
        else:
            st.toast(f"OAuth exchange note: {msg_cb}", icon="⚠️")


def _format_channel_label(ch: Dict[str, Any], *, with_icon: bool = True) -> str:
    """Formats a clean, human-readable YouTube channel label with ZERO raw `UC...` GUID clutter."""
    ctitle = (ch.get("channel_title") or "Connected Channel").strip()
    sug_name = (ch.get("suggested_name") or "").strip()
    is_local = bool(ch.get("is_local_profile"))
    handle = (ch.get("account_email") or (ch.get("token_dict") or {}).get("connected_custom_url") or "").strip()
    if handle and not handle.startswith("@") and "@" not in handle:
        handle = f"@{handle}"
    prefix = ("🧪 " if is_local else "📺 ") if with_icon else ""
    base = f"{ctitle} → {sug_name}" if (sug_name and sug_name.lower() != ctitle.lower() and is_local) else ctitle
    suffix = " · Local Profile" if is_local else ""
    if handle and handle.lower() not in base.lower():
        return f"{prefix}{base} ({handle}{suffix})"
    return f"{prefix}{base}{suffix}"


def _render_connect_channel_drawer(prefix: str, connected_channels: List[Dict[str, Any]]) -> None:
    """Clean multi-channel YouTube sign-in & management drawer."""
    st.caption(
        "Connect as many YouTube channels as you want. Each channel is saved independently and auto-synced to your encrypted private Cloud Vault."
    )
    _redir_opts = ["https://onebillionviews.streamlit.app", "http://localhost:8501"]
    _default_redir_idx = 0 if _is_remote_cloud_runtime() else 0
    sel_redir = st.selectbox(
        "OAuth Redirect URI:",
        options=_redir_opts,
        index=_default_redir_idx,
        key=f"{prefix}_oauth_redir_sel",
        help="Use https://onebillionviews.streamlit.app (registered on your Google OAuth app). On local Mac, either paste the redirected URL below or switch to http://localhost:8501 if registered.",
    )
    st.session_state["omni_oauth_redirect_uri"] = sel_redir

    auth_url, auth_msg = build_youtube_oauth_url(
        cfg.youtube_client_secrets,
        redirect_uri=sel_redir,
        config=cfg,
        db=db,
    )
    if auth_url:
        st.markdown(
            f"1. **[🌐 Sign In with Google & Select Your YouTube Channel ↗]({auth_url})**\n"
            f"2. Pick your Google Account (e.g. `jwala4work@gmail.com`) and select the specific **Brand Account / Channel** (e.g. **DharmaGatha**), then click **Allow**."
        )
        with st.expander("⚙️ Manual Sign-In & Cloud Backup Keys", expanded=bool(st.session_state.get("newly_connected_secret_toml"))):
            code_in = st.text_input(
                "Paste Redirected URL or Code (only needed on local Mac if using the cloud redirect URI):",
                placeholder="Paste https://onebillionviews.streamlit.app/?code=... or authorization code...",
                key=f"{prefix}_oauth_code_in",
            )
            if st.button("✅ Connect Channel", type="primary", use_container_width=True, key=f"{prefix}_btn_exch"):
                ok_ex, msg_ex, saved_ch = exchange_oauth_code_and_store(
                    code_in,
                    cfg.youtube_client_secrets,
                    redirect_uri=sel_redir,
                    db=db,
                    config=cfg,
                )
                if ok_ex and saved_ch:
                    st.session_state["omni_channel_id"] = saved_ch.get("channel_id") or ""
                    st.session_state["omni_channel_title"] = saved_ch.get("channel_title") or ""
                    st.session_state["omni_playlist_id"] = "NONE"
                    st.session_state["omni_playlist_title"] = "(No Playlist)"
                    st.session_state["newly_connected_secret_toml"] = format_channel_streamlit_secret_toml(saved_ch)
                    st.success(msg_ex)
                    st.rerun()
                else:
                    st.error(msg_ex)
            if connected_channels:
                from backend.agent4_youtube_publisher import sync_connected_channels_to_cloud_vault

                vc1, vc2 = st.columns(2)
                with vc1:
                    if st.button("🔄 Refresh Live Channel Names", use_container_width=True, key=f"{prefix}_btn_sync_names"):
                        with st.spinner("Syncing live channel names & @handles from YouTube..."):
                            refreshed = sync_connected_youtube_channels_metadata(cfg, db)
                        st.success(f"Synced {len(refreshed)} channel(s) from YouTube API!")
                        st.rerun()
                with vc2:
                    if st.button("☁️ Sync Channels to Cloud Vault", use_container_width=True, key=f"{prefix}_btn_sync_vault"):
                        ok_v = sync_connected_channels_to_cloud_vault(config=cfg, db=db, blocking=True)
                        if ok_v:
                            st.success(f"Encrypted & synced {len(connected_channels)} channel(s) to private Cloud Vault (auto-restores on Staging)!")
                        else:
                            st.warning("Cloud Vault sync unavailable — copy the Secrets TOML block below instead.")

                toml_parts = [format_channel_streamlit_secret_toml(c) for c in connected_channels]
                try:
                    _gd_rec_exp = db.get_oauth_token("gdrive")
                    if _gd_rec_exp and _gd_rec_exp.get("token_dict"):
                        toml_parts.append(format_gdrive_secret_toml(_gd_rec_exp))
                except Exception:
                    pass
                all_toml_blocks = "\n\n".join(toml_parts)
                st.caption(
                    f"Optional Streamlit Cloud Secrets backup (`Manage app → Settings → Secrets`) for all "
                    f"{len(connected_channels)} channel(s) (replace old `YOUTUBE_OAUTH_TOKEN_*` entries so old names never persist):"
                )
                st.code(all_toml_blocks, language="toml")
                st.download_button(
                    "⬇️ Download Channel Backup (.toml)",
                    data=all_toml_blocks.encode("utf-8"),
                    file_name="omni_studio_youtube_secrets.toml",
                    mime="text/plain",
                    use_container_width=True,
                    key=f"{prefix}_dl_all_secrets_toml",
                )
    else:
        st.info("YouTube sign-in is not configured yet.")

    if connected_channels:
        st.markdown("---")
        rem_opts: Dict[str, str] = {}
        for c in connected_channels:
            base_lbl = _format_channel_label(c, with_icon=False)
            lbl_u = base_lbl
            n_dup = 2
            while lbl_u in rem_opts:
                lbl_u = f"{base_lbl} #{n_dup}"
                n_dup += 1
            rem_opts[lbl_u] = str(c.get("channel_id") or c.get("provider") or "")
        rc1, rc2 = st.columns([1.6, 1.0])
        with rc1:
            rem_pick = st.selectbox("🗑️ Disconnect a Channel:", options=list(rem_opts.keys()), key=f"{prefix}_rem_sel")
        with rc2:
            st.markdown("<div style='height:26px'></div>", unsafe_allow_html=True)
            if st.button("Disconnect", use_container_width=True, key=f"{prefix}_rem_btn"):
                target_rm = rem_opts[rem_pick]
                db.delete_youtube_channel(str(target_rm))
                if st.session_state.get("omni_channel_id") == target_rm:
                    st.session_state["omni_channel_id"] = ""
                    st.session_state["omni_channel_title"] = ""
                    st.session_state["omni_playlist_id"] = "NONE"
                    st.session_state["omni_playlist_title"] = "(No Playlist)"
                st.rerun()


def _friendly_project_status(status: str) -> str:
    s = (status or "").lower()
    if "publish" in s:
        return "Published"
    if "rendered" in s:
        return "Video Ready"
    if "step3" in s or "step2" in s:
        return "Script Ready"
    if "step1_ready" in s:
        return "Plan Ready"
    return "Draft"


# ==============================================================================
# COMPACT SIDEBAR: MODEL SELECTOR, ANTIGRAVITY FALLBACK, PROJECTS & PUBLISH
# ==============================================================================
def _handle_local_llm_unavailable(
    action: str,
    payload: Dict[str, Any],
    model_err: Exception,
    *,
    status_box: Any = None,
) -> None:
    """Routes to Antigravity Workflow (Gemini Neon XHigh) when fallback is ON, or shows clear error."""
    ag_fb_on = db.get_setting("fallback_to_antigravity", "1") != "0"
    if ag_fb_on:
        res_ag = dispatch_to_antigravity(action, payload, reason=str(model_err), open_app=False, db=db)
        st.session_state["last_antigravity_dispatch"] = res_ag
        if status_box is not None:
            status_box.update(label="⚡ Routed to Antigravity Workflow (Gemini Neon XHigh)", state="complete", expanded=True)
        st.info(f"⚡ **Local model unavailable — fell back to Antigravity (`Gemini Neon XHigh`)**\n\n{res_ag['message']}")
        st.code(res_ag["prompt"], language="markdown")
        if st.button("🚀 Open Antigravity Desktop", key=f"btn_open_ag_{res_ag['job_id']}"):
            open_antigravity_desktop_app()
        st.stop()
    if status_box is not None:
        status_box.update(label="🚫 Selected AI Model Unavailable", state="error", expanded=True)
    st.error(f"🚫 Selected AI Model Unavailable\n\n{model_err}")
    st.stop()


with st.sidebar:
    # ------------------------------------------------------------------
    # 🧠 VERTEX AI / GEMINI MODEL SELECTOR & ANTIGRAVITY FALLBACK (TOP)
    # ------------------------------------------------------------------
    st.markdown("### 🧠 AI Model & Engine")
    _llm_ids = [r["id"] for r in APP_SELECTABLE_LLM_MODELS]
    _llm_lbls = {r["id"]: r["label"] for r in APP_SELECTABLE_LLM_MODELS}
    _saved_llm = db.get_setting("app_selected_llm_model", "gemini-4-neon|xhigh")
    if _saved_llm not in _llm_lbls:
        _saved_llm = "gemini-4-neon|xhigh"
    _picked_llm = st.selectbox(
        "Vertex AI / Gemini Model:",
        options=_llm_ids,
        index=_llm_ids.index(_saved_llm),
        format_func=lambda k: _llm_lbls.get(k, k),
        key="sb_vertex_model_select",
        help="Strict single-model selection for Vertex AI / Gemini API calls (zero silent downgrade). Default: Gemini 4 Neon (XHigh).",
    )
    if _picked_llm != _saved_llm:
        db.set_setting("app_selected_llm_model", _picked_llm)
    _act_m, _act_th = set_active_app_llm_selection(_picked_llm)

    _ag_fb_saved = db.get_setting("fallback_to_antigravity", "1") != "0"
    _ag_fb_new = st.toggle(
        "⚡ Fallback to Antigravity Workflow",
        value=_ag_fb_saved,
        key="tg_fallback_to_antigravity",
        help="When ON, if the selected local Vertex/API model is unavailable, local Produce & Publish automatically route to Antigravity (`Gemini Neon XHigh`).",
    )
    if _ag_fb_new != _ag_fb_saved:
        db.set_setting("fallback_to_antigravity", "1" if _ag_fb_new else "0")
    _ag_live = is_antigravity_live_api_configured(db)
    st.caption(
        f"Active: `{_act_m} ({_act_th})` · Voice: `gemini-3.8-flash-tts` · "
        + ("🟢 Antigravity Live API" if _ag_live else "⚡ Antigravity Handoff Ready")
    )

    _last_ag = st.session_state.get("last_antigravity_dispatch")
    if isinstance(_last_ag, dict) and _last_ag.get("prompt"):
        with st.expander(f"⚡ Last Antigravity Dispatch: {_last_ag.get('title', '')[:28]}", expanded=False):
            st.caption(_last_ag.get("message", ""))
            st.code(_last_ag["prompt"], language="markdown")
            if st.button("🚀 Open Antigravity", use_container_width=True, key="sb_btn_open_ag_last"):
                open_antigravity_desktop_app()

    st.markdown("---")
    st.markdown("### 🗂️ My Projects")
    sb_c1, sb_c2 = st.columns([3, 1])
    with sb_c1:
        if st.button("➕ New Video Project", use_container_width=True, type="primary"):
            _reset_workspace()
            st.rerun()
    with sb_c2:
        if st.button("🔄", key="btn_refresh_projects", help="Sync projects produced by Antigravity v2", use_container_width=True):
            st.rerun()

    # Compact status line (guardrails + cloud sync combined)
    try:
        from backend.hybrid_video_router import get_quota_guardrail_status

        _q_st = get_quota_guardrail_status(db, query_flow_live=False)
        _sync_lbl = "☁️ GCS Sync" if cloud_sync_active else "💾 Local Mode"
        st.caption(
            f"{_sync_lbl} · Vertex `${_q_st['vertex_video_usd_month']:.0f}/${_q_st['vertex_video_cap_usd']:.0f}` · Flow floor `{_q_st['flow_floor']:,} cr`"
        )
    except Exception:
        st.caption("☁️ GCS Auto-Save: Active" if cloud_sync_active else "💾 Local Workspace Mode")
    if cloud_sync_active:
        if st.button("☁️ Refresh Cloud Projects", use_container_width=True):
            with st.status("Syncing projects from Google Cloud...", expanded=False):
                n_restored = restore_projects_from_gcs_once(db, force=True)
            st.toast(f"Cloud sync complete ({n_restored} project(s) updated).", icon="☁️")
            st.rerun()

    # ------------------------------------------------------------------
    # 📁 GOOGLE DRIVE BACKUP & LOCAL DISK CLEANUP
    # ------------------------------------------------------------------
    st.markdown("---")
    st.markdown("### 📁 Google Drive Backup & Disk")
    try:
        _disk_sum = get_local_storage_summary(db)
    except Exception:
        _disk_sum = {
            "total_bytes": 0,
            "video_bytes": 0,
            "backed_up_projects": 0,
            "backed_up_freeable_bytes": 0,
            "unbacked_projects": 0,
            "unbacked_video_bytes": 0,
            "total_projects_on_disk": 0,
        }
    _gb = lambda b: float(b or 0) / (1024 ** 3)
    st.caption(
        f"💾 Local: **{_gb(_disk_sum['total_bytes']):.2f} GB** · "
        f"Backed up: **{_disk_sum['backed_up_projects']}** · "
        f"Freeable: **{_gb(_disk_sum['backed_up_freeable_bytes']):.2f} GB**"
    )

    try:
        _gd_st = get_gdrive_status(db)
    except Exception:
        _gd_st = {"connected": False, "email": "", "folder_url": "", "record": None}

    if not _gd_st["connected"]:
        # Match YouTube OAuth's registered redirect URI (`https://onebillionviews.streamlit.app`) by default
        # so Google never throws Error 400: redirect_uri_mismatch!
        _gd_redir_opts = ["https://onebillionviews.streamlit.app", "http://localhost:8501"]
        _gd_sel_redir = st.selectbox(
            "Drive OAuth Redirect:",
            options=_gd_redir_opts,
            index=0,
            key="sb_gdrive_redir_uri_v2",
            label_visibility="collapsed",
            help="Use https://onebillionviews.streamlit.app (already registered on your Google OAuth app). On local Mac, copy the redirected URL from your browser bar and paste it below without unlocking Cloud.",
        )
        _gd_auth_url, _gd_auth_msg = build_gdrive_oauth_url(
            cfg.youtube_client_secrets,
            redirect_uri=_gd_sel_redir,
            config=cfg,
            db=db,
        )
        if _gd_auth_url:
            st.markdown(f"1. **[🌐 Connect Google Drive ↗]({_gd_auth_url})**")
            st.caption(
                "2. Click **Allow**. On **local Mac**, copy the redirected `onebillionviews.streamlit.app/?code=...` URL "
                "from the browser address bar (don't unlock Cloud) and paste it below:"
            )
            with st.expander("📋 Paste Redirected URL / Code (Local Mac)", expanded=True):
                _gd_code_in = st.text_input(
                    "Redirected URL, Code, or Drive Token JSON:",
                    placeholder="Paste https://onebillionviews.streamlit.app/?code=...",
                    key="sb_gdrive_code_in",
                )
                if st.button("✅ Save Drive Connection", use_container_width=True, key="sb_gdrive_btn_exch"):
                    _ok_g, _msg_g, _saved_g = exchange_gdrive_oauth_code_and_store(
                        _gd_code_in,
                        cfg.youtube_client_secrets,
                        redirect_uri=_gd_sel_redir,
                        db=db,
                        config=cfg,
                    )
                    if _ok_g and _saved_g:
                        st.session_state["newly_connected_gdrive_secret_toml"] = format_gdrive_secret_toml(_saved_g)
                        st.success(_msg_g)
                        st.rerun()
                    else:
                        st.error(_msg_g)
        else:
            st.caption(f"Drive sign-in unavailable: {_gd_auth_msg}")
    else:
        _gd_lbl = _gd_st["email"] or _gd_st["display_name"] or "Connected"
        _gd_folder_link = f" · [Open Folder ↗]({_gd_st['folder_url']})" if _gd_st.get("folder_url") else ""
        st.caption(f"✅ Drive: **{_gd_lbl}**{_gd_folder_link}")

        _auto_del_on = db.get_setting("auto_delete_local_after_gdrive", "0") == "1"
        _auto_del_new = st.toggle(
            "🗑️ Auto-delete local videos after Drive backup",
            value=_auto_del_on,
            key="tg_auto_delete_local_after_gdrive",
            help="When ON, heavy local .mp4/.wav files are removed immediately after Google Drive confirms upload. Thumbnails & subtitles stay locally.",
        )
        if _auto_del_new != _auto_del_on:
            db.set_setting("auto_delete_local_after_gdrive", "1" if _auto_del_new else "0")

        _gd_sync_running = worker.is_running("gdrive_sync_all")
        if _gd_sync_running:
            _gd_prog = getattr(worker, "get_task_progress", lambda _k: None)("gdrive_sync_all") or {}
            st.progress(max(0.02, min(1.0, max(2, int(_gd_prog.get("pct") or 2)) / 100.0)))
            st.caption(str(_gd_prog.get("message") or "Syncing finished videos to Google Drive..."))
        if st.button(
            "⏳ Syncing to Drive..." if _gd_sync_running else "☁️ Sync All Videos to Drive",
            key="btn_gdrive_sync_all",
            use_container_width=True,
            disabled=_gd_sync_running,
            help="Uploads all finished 16:9 videos, Shorts, extra Shorts, thumbnails, subtitles & dub packs to Google Drive (and GCS).",
        ):
            def _run_gd_sync_all() -> Dict[str, Any]:
                def _cb(pct_i: int, msg_i: str) -> None:
                    worker.set_task_progress("gdrive_sync_all", pct_i, msg_i)
                return sync_all_finished_projects_to_gdrive(db=db, also_sync_gcs=True, progress_cb=_cb)

            worker.submit_task(
                task_key="gdrive_sync_all",
                project_id="",
                job_type="gdrive_sync",
                label="Sync All Videos to Google Drive",
                fn=_run_gd_sync_all,
                persist_job=False,
            )
            st.toast("Google Drive backup started in background!", icon="📁")
            st.rerun()

        with st.expander("⚙️ Drive Keys & Advanced Cleanup", expanded=False):
            if _gd_st.get("record"):
                _gd_toml = format_gdrive_secret_toml(_gd_st["record"])
                st.code(_gd_toml, language="toml")
                st.download_button(
                    "⬇️ Download Drive Secret (.toml)",
                    data=_gd_toml.encode("utf-8"),
                    file_name="omni_studio_gdrive_secret.toml",
                    mime="text/plain",
                    use_container_width=True,
                    key="sb_dl_gdrive_toml",
                )
            if st.button("🔌 Disconnect Google Drive", use_container_width=True, key="sb_gdrive_disconnect"):
                disconnect_gdrive(db)
                st.rerun()
            st.markdown("---")
            _force_del_ok = st.checkbox(
                "I understand unbacked local videos cannot be recovered",
                value=False,
                key="sb_chk_force_del_all_local",
            )
            if st.button(
                "⚠️ Delete ALL Local Videos (incl. unbacked)",
                use_container_width=True,
                disabled=not _force_del_ok,
                key="sb_btn_force_del_all_local",
            ):
                _fr = delete_all_backed_up_local_videos(db, include_unbacked=True)
                st.toast(
                    f"Freed {_gb(_fr['freed_bytes']):.2f} GB across {_fr['cleaned_projects']} project(s).",
                    icon="🧹",
                )
                st.rerun()

    if st.button(
        "🧹 Delete Backed-Up Local Videos",
        key="btn_delete_backed_up_local_videos",
        use_container_width=True,
        disabled=(_disk_sum["backed_up_freeable_bytes"] <= 0),
        help="Safely deletes heavy local .mp4/.wav files ONLY for projects already verified in Google Drive or GCS. Keeps thumbnails, subtitles & manifests.",
    ):
        _clean_r = delete_all_backed_up_local_videos(db, include_unbacked=False)
        st.toast(
            f"Freed {_gb(_clean_r['freed_bytes']):.2f} GB across {_clean_r['cleaned_projects']} backed-up project(s)"
            + (f" ({_clean_r['skipped_unbacked']} unbacked kept safe)." if _clean_r["skipped_unbacked"] else "."),
            icon="🧹",
        )
        st.rerun()

    # ------------------------------------------------------------------
    # 🌍 GLOBAL REGIONAL PACK + 🚀 PUBLISH ALL (one command)
    # ------------------------------------------------------------------
    st.markdown("---")
    st.markdown("### 🚀 Publish All")
    auto_loc_on = db.get_setting("auto_global_localization", "1") != "0"
    auto_loc_new = st.toggle(
        "🌍 Auto regional pack after render",
        value=auto_loc_on,
        key="tg_auto_global_localization",
        help="US channels: 13 regions · India channels: Hindi + Tamil, Telugu, Bengali, Marathi, Kannada. Dubbed audio, subtitles & thumbnails for the long video and every Short.",
    )
    if auto_loc_new != auto_loc_on:
        db.set_setting("auto_global_localization", "1" if auto_loc_new else "0")

    include_meta_on = db.get_setting("publish_all_include_meta", "1") != "0"
    include_meta_new = st.toggle(
        "📘📸 Include Meta (FB + IG)",
        value=include_meta_on,
        key="tg_publish_all_include_meta",
        help="Also cross-post rendered & already-uploaded videos to mapped Facebook Pages (Long + Reels) & Instagram Reels.",
    )
    if include_meta_new != include_meta_on:
        db.set_setting("publish_all_include_meta", "1" if include_meta_new else "0")
        include_meta_on = include_meta_new

    def _run_publish_all_job(meta_only_mode: bool = False) -> Dict[str, Any]:
        res_pa = publish_all_rendered(
            config=cfg,
            db=db,
            include_meta=bool(include_meta_on or meta_only_mode),
            meta_only=bool(meta_only_mode),
        )
        failed_list = [f"{f.get('project_id')}: {f.get('error', '')[:120]}" for f in (res_pa.get("failed") or [])]
        meta_failed_list = [f"{f.get('project_id')}: {(f.get('error') or f.get('errors') or '')}"[:140] for f in (res_pa.get("meta_failed") or [])]
        ag_fb_note = ""
        if (failed_list or meta_failed_list or (res_pa.get("studio_pending") or [])) and db.get_setting("fallback_to_antigravity", "1") != "0":
            fb_reason = "; ".join((failed_list + meta_failed_list)[:2]) or f"{len(res_pa.get('studio_pending') or [])} Studio multi-language upload(s) pending"
            ag_res = dispatch_to_antigravity(
                "publish_all",
                {"meta_only": bool(meta_only_mode)},
                reason=fb_reason,
                open_app=False,
                db=db,
            )
            ag_fb_note = str(ag_res.get("message") or "")
        slim = {
            "finished_at": datetime.datetime.now().strftime("%d %b %H:%M"),
            "meta_only": bool(meta_only_mode),
            "published": len(res_pa.get("published") or []),
            "failed": failed_list,
            "skipped": len(res_pa.get("skipped") or []),
            "stopped_for_quota": bool(res_pa.get("stopped_for_quota")),
            "studio_pending": len(res_pa.get("studio_pending") or []),
            "meta_published": len(res_pa.get("meta_published") or []),
            "meta_failed": meta_failed_list,
            "antigravity_fallback": ag_fb_note,
        }
        db.set_setting("publish_all_last_result", json.dumps(slim, ensure_ascii=False))
        return slim

    pa_running = worker.is_running("publish_all_global")
    try:
        _sb_meta_dests = db.list_meta_destinations()
    except Exception:
        _sb_meta_dests = []
    pa_c1, pa_c2 = st.columns(2)
    with pa_c1:
        if st.button("📋 Preview", key="btn_publish_all_preview", use_container_width=True, help="Dry run: list YouTube & Meta videos + scheduled slots"):
            with st.status("Scanning local + cloud renders...", expanded=False):
                st.session_state["publish_all_preview"] = publish_all_rendered(
                    config=cfg,
                    db=db,
                    dry_run=True,
                    include_meta=bool(include_meta_on),
                )
    with pa_c2:
        if st.button(
            "⏳ Publishing..." if pa_running else "🚀 Publish All",
            key="btn_publish_all_run",
            type="primary",
            use_container_width=True,
            disabled=pa_running,
            help="Uploads every rendered video + Shorts to YouTube & mapped Meta (FB/IG) pages",
        ):
            st.session_state.pop("_sb_studio_pending_cache", None)
            worker.submit_task(
                task_key="publish_all_global",
                project_id="",
                job_type="publish_all",
                label="Publish All rendered videos",
                fn=_run_publish_all_job,
                kwargs={"meta_only_mode": False},
                persist_job=False,
            )
            st.toast("Publish All started in the background.", icon="🚀")
            st.rerun()

    if st.button(
        "🤖 Publish via Antigravity (`/publish all`)",
        key="btn_publish_via_antigravity",
        use_container_width=True,
        help="Routes full /publish all (Neon XHigh regional dubs + YouTube + Meta + verified Studio Chrome uploader) to Antigravity Workflow.",
    ):
        _res_pa_ag = dispatch_to_antigravity("publish_all", {"meta_only": False}, open_app=True, db=db)
        st.session_state["last_antigravity_dispatch"] = _res_pa_ag
        st.toast(_res_pa_ag["message"], icon="⚡")
        st.rerun()

    if _sb_meta_dests:
        if st.button(
            "⏳ Backfilling Meta..." if pa_running else "📘📸 Meta Only (FB + IG)",
            key="btn_publish_all_meta_only",
            use_container_width=True,
            disabled=pa_running,
            help="Cross-post all rendered & already-uploaded videos to connected Facebook Pages & Instagram Reels without touching YouTube",
        ):
            worker.submit_task(
                task_key="publish_all_global",
                project_id="",
                job_type="publish_all",
                label="Meta Only backfill (FB + IG)",
                fn=_run_publish_all_job,
                kwargs={"meta_only_mode": True},
                persist_job=False,
            )
            st.toast("Meta backfill (FB + IG) started in the background.", icon="📘")
            st.rerun()

    pa_prev = st.session_state.get("publish_all_preview")
    if pa_prev:
        meta_pl = pa_prev.get("meta_planned") or []
        st.caption(
            f"YT: {len(pa_prev.get('planned') or [])} ready · {len(pa_prev.get('skipped') or [])} skipped"
            + (f"  |  📘📸 Meta: {len(meta_pl)} ready" if include_meta_on else "")
        )
        for row in (pa_prev.get("planned") or [])[:12]:
            lbls = (row.get("schedule") or {}).get("labels") or {}
            loc_ok = "✅" if (row.get("localization") or {}).get("complete") else "🌍"
            st.caption(f"{loc_ok} **{row['channel_title'][:16]}** · {row['topic'][:28]} → {lbls.get('long') or lbls.get('main_short', '')}")
        if meta_pl:
            for mr in meta_pl[:8]:
                t_sum = ", ".join(sorted({pt.get("target", "") for pt in (mr.get("pending_targets") or [])}))
                st.caption(f"📘📸 **{mr.get('fb_page_name') or mr.get('channel_title','')[:14]}** · {str(mr.get('topic') or '')[:26]} ({t_sum})")
    pa_last_raw = db.get_setting("publish_all_last_result", "")
    if pa_last_raw:
        try:
            pa_last = json.loads(pa_last_raw)
            meta_note = f" · 📘📸 Meta {pa_last.get('meta_published', 0)} ok" + (
                f"/{len(pa_last.get('meta_failed') or [])} err" if (pa_last.get("meta_failed") or []) else ""
            )
            st.caption(
                f"Last run {pa_last.get('finished_at', '')}: ✅ {pa_last.get('published', 0)} YT · "
                f"⚠️ {len(pa_last.get('failed') or [])} failed{meta_note}"
                + (" · ⛔ YouTube daily quota reached" if pa_last.get("stopped_for_quota") else "")
            )
            for f_msg in (pa_last.get("failed") or [])[:3]:
                st.caption(f"• {f_msg}")
            for mf_msg in (pa_last.get("meta_failed") or [])[:3]:
                st.caption(f"• Meta: {mf_msg}")
            if pa_last.get("antigravity_fallback"):
                st.caption(f"⚡ {pa_last['antigravity_fallback']}")
        except Exception:
            pass
    try:
        _sp_now = time.monotonic()
        _sp_cached = st.session_state.get("_sb_studio_pending_cache")
        if _sp_cached and (_sp_now - float(_sp_cached[0])) < 60.0:
            n_studio = int(_sp_cached[1])
        else:
            n_studio = len(list_pending_studio_tasks(db))
            st.session_state["_sb_studio_pending_cache"] = (_sp_now, n_studio)
    except Exception:
        n_studio = 0
    from backend.studio_dub_uploader import (
        is_external_chrome_available,
        launch_studio_chrome_login,
        upload_pending_studio_dubs,
    )

    st.markdown("---")
    st.markdown("### 🎙️ Studio Dubs & SRT")
    if n_studio:
        st.info(
            f"🎙️ {n_studio} uploaded video(s) have pending per-language audio / subtitles / thumbnails."
        )
    else:
        st.caption("Auto-upload `.m4a` dubbed audio, `.srt` subtitles & localized thumbnails to YouTube Studio.")

    _sb_dub_key = "studio_dub_upload_global"
    _sb_dub_running = worker.is_running(_sb_dub_key)
    if _sb_dub_running:
        _sb_dp = getattr(worker, "get_task_progress", lambda _k: None)(_sb_dub_key) or {}
        st.progress(max(0.02, min(1.0, max(2, int(_sb_dp.get("pct") or 5)) / 100.0)))
        st.caption(str(_sb_dp.get("message") or "Uploading dubs, .srt & thumbnails..."))
    else:
        _sb_dres = getattr(worker, "get_task_result", lambda _k: None)(_sb_dub_key)
        if isinstance(_sb_dres, dict):
            if _sb_dres.get("ok"):
                st.success(f"✅ {_sb_dres.get('message', 'Studio dub upload complete!')}")
            elif _sb_dres.get("needs_login"):
                st.warning("🔑 External Chrome needs one-time Google Sign-In — click **Sign In Chrome** below.")
            elif _sb_dres.get("error"):
                st.warning(f"⚠️ {_sb_dres['error'][:200]}")

    if is_external_chrome_available():
        _dc1, _dc2 = st.columns([1.45, 1.0])
        with _dc1:
            if st.button(
                "⏳ Uploading Dubs..." if _sb_dub_running else "🤖 Auto-Upload Dubs (Chrome)",
                key="btn_sb_auto_upload_dubs",
                type="primary",
                use_container_width=True,
                disabled=_sb_dub_running,
                help="Drives external Google Chrome on your Mac via Playwright CDP to upload all pending .m4a dubs, .srt captions & localized thumbnails ($0 API quota).",
            ):
                st.session_state.pop("_sb_studio_pending_cache", None)

                def _run_sb_dub_upload() -> Dict[str, Any]:
                    def _cb(p_i: int, m_i: str) -> None:
                        worker.set_task_progress(_sb_dub_key, p_i, m_i)

                    return upload_pending_studio_dubs(config=cfg, db=db, progress_cb=_cb)

                worker.submit_task(
                    task_key=_sb_dub_key,
                    project_id="",
                    job_type="studio_dub_upload",
                    label="Auto-Upload Pending Studio Dubs",
                    fn=_run_sb_dub_upload,
                    persist_job=False,
                )
                st.toast("External Chrome Studio Dub Uploader started!", icon="🤖")
                st.rerun()
        with _dc2:
            if st.button(
                "🔑 Sign In Chrome",
                key="btn_sb_chrome_login",
                use_container_width=True,
                disabled=_sb_dub_running,
                help="Opens persistent external Chrome profile (~/.omni-studio-chrome) on studio.youtube.com for one-time manual Google sign-in.",
            ):
                with st.spinner("Opening external Chrome — please sign into YouTube Studio..."):
                    _lres = launch_studio_chrome_login(timeout_sec=240)
                if _lres.get("ok"):
                    st.success("✅ External Chrome signed into YouTube Studio!")
                else:
                    st.warning(str(_lres.get("message") or _lres.get("error") or "Sign-in incomplete."))
    else:
        if st.button(
            "⏳ Pushing .SRT Captions..." if _sb_dub_running else "📝 Push Pending .SRT Captions (API)",
            key="btn_sb_api_captions_only",
            use_container_width=True,
            disabled=_sb_dub_running,
            help="Pushes pending regional .srt captions directly via YouTube Data API v3 (youtube.force-ssl).",
        ):
            st.session_state.pop("_sb_studio_pending_cache", None)

            def _run_sb_api_caps() -> Dict[str, Any]:
                def _cb_c(p_i: int, m_i: str) -> None:
                    worker.set_task_progress(_sb_dub_key, p_i, m_i)

                return upload_pending_studio_dubs(api_captions_only=True, config=cfg, db=db, progress_cb=_cb_c)

            worker.submit_task(
                task_key=_sb_dub_key,
                project_id="",
                job_type="studio_dub_upload",
                label="Push Pending .SRT Captions (API)",
                fn=_run_sb_api_caps,
                persist_job=False,
            )
            st.toast("Pushing pending .srt captions via YouTube Data API...", icon="📝")
            st.rerun()
        st.caption(
            "💡 **External Chrome Login & `.m4a` Audio Upload** run on your local Mac (`onebillionviews.streamlit.app` runs in the cloud and cannot open Chrome on your Mac). "
            "Open **[http://localhost:8501](http://localhost:8501)** on your Mac to use **🔑 Sign In Chrome** & **🤖 Auto-Upload Dubs**."
        )

    st.markdown("")
    if st.button("🔒 Lock Studio", use_container_width=True, key="btn_lock_studio"):
        st.session_state["omni_studio_unlocked"] = False
        st.session_state.pop("omni_pin_error", None)
        st.rerun()


# ==============================================================================
# STUDIO TEMPLATE SHOWCASE HELPERS (100% COPYRIGHT-FREE GOOGLE STUDIO VISUALS)
# ==============================================================================
@st.cache_data(show_spinner=False)
def _load_ui_asset_b64(filename: str) -> str:
    import base64

    p = Path(__file__).resolve().parent / "assets" / "ui" / filename
    if not p.exists():
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode("ascii")


STUDIO_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "mythology",
        "title": "Epic Mythology & Comic Katha (DharmaGatha)",
        "badge": "COMIC KATHA",
        "length_lbl": "6.0 min · 16:9 + 9:16",
        "desc": "Amar Chitra Katha / Graphic India mythic comic visuals with locked multi-character cast, motion-comic panels & roaring war audio.",
        "image": "tpl_mythology.jpg",
        "niche": "Religious & Devotional",
        "language": "Hindi (Expressive Storytelling)",
        "minutes": 6.0,
        "cinema": DHARMAGATHA_COMIC_PRESET,
        "sample_topic": "महादेव का अनसुना रहस्य: क्यों देवता और असुर दोनों झुकते हैं?",
    },
    {
        "id": "horror_comic",
        "title": "Dark Horror & Supernatural Comic",
        "badge": "HORROR COMIC",
        "length_lbl": "6.0 min · 16:9 + 9:16",
        "desc": "Chilling Junji Ito / Hellboy dark horror graphic novel panels with locked cast continuity, howling wind, creaks & eerie dread score.",
        "image": "tpl_shorts.jpg",
        "niche": "Horror & Supernatural",
        "language": "Hindi (Expressive Storytelling)",
        "minutes": 6.0,
        "cinema": HORROR_COMIC_PRESET,
        "sample_topic": "The Haunted Stepwell of Rajasthan: Why Nobody Returns After Midnight",
    },
    {
        "id": "universal_comic",
        "title": "Universal Graphic Novel / Comic Story (Any Genre)",
        "badge": "ANY GENRE COMIC",
        "length_lbl": "6.0 min · 16:9 + 9:16",
        "desc": "Turn ANY genre (mythology, horror, thriller, sci-fi, crime, biography) into hand-inked motion-comic episodes with locked recurring characters.",
        "image": "tpl_documentary.jpg",
        "niche": "Comic & Graphic Novel",
        "language": "English (Global Dynamic)",
        "minutes": 6.0,
        "cinema": UNIVERSAL_COMIC_PRESET,
        "sample_topic": "The Last Sentinel: How One Lone Warrior Defended an Entire Kingdom",
    },
    {
        "id": "anime_2d",
        "title": "2D Action Anime Series (Avatar Style)",
        "badge": "2D ANIME",
        "length_lbl": "5.0 min · 16:9 + 9:16",
        "desc": "Clean 2D cel-shaded action anime (Avatar / Studio Mir style) with multi-character cast lock, distinct character voices & elemental action I2V.",
        "image": "tpl_mythology.jpg",
        "niche": "Comic & Graphic Novel",
        "language": "Hindi (Expressive Storytelling)",
        "minutes": 5.0,
        "cinema": ANIME_2D_PRESET,
        "sample_topic": "Agni Putra: The Young Monk Who Mastered Storm & Fire",
    },
    {
        "id": "cartoon_3d",
        "title": "3D Stylized Cartoon Film (Pixar / Little Krishna)",
        "badge": "3D CARTOON CGI",
        "length_lbl": "5.0 min · 16:9 + 9:16",
        "desc": "Warm 3D feature-animation style (Pixar / Little Krishna 4K CGI) with locked 3D characters, multi-speaker voices & I2V animated motion.",
        "image": "tpl_mythology.jpg",
        "niche": "Religious & Devotional",
        "language": "Hindi (Expressive Storytelling)",
        "minutes": 5.0,
        "cinema": CARTOON_3D_PRESET,
        "sample_topic": "Bal Krishna & The Golden Flute: How Vrindavan Stopped the Storm",
    },
    {
        "id": "documentary",
        "title": "Long-Form Documentary",
        "badge": "DEEP DIVE",
        "length_lbl": "7.0 min · 16:9",
        "desc": "35mm prestige history & geopolitics deep-dive built for high average view duration.",
        "image": "tpl_documentary.jpg",
        "niche": "History & Geopolitics",
        "language": "Hinglish (Spirited Indian Mentor)",
        "minutes": 7.0,
        "cinema": "🎞️ 35mm Prestige Drama (Christopher Nolan)",
        "sample_topic": "The Lost Library That Changed Ancient World History Forever",
    },
    {
        "id": "shorts",
        "title": "Viral Faceless Shorts",
        "badge": "SHORT ONLY · 9:16",
        "length_lbl": "45s · 9:16 Vertical",
        "desc": "Standalone punchy 9:16 vertical Short on any mystery or story with fast cuts and active captions.",
        "image": "tpl_shorts.jpg",
        "niche": "Stories & Mysteries",
        "language": "Hinglish (Spirited Indian Mentor)",
        "video_format": "short_only",
        "minutes": 0.75,
        "cinema": "🎬 Hollywood IMAX Documentary (Default)",
        "sample_topic": "3 Unexplained Mysteries That Science Still Cannot Solve",
    },
    {
        "id": "science",
        "title": "3D Tutorials & Science",
        "badge": "THREE.JS 3D",
        "length_lbl": "5.5 min · 16:9",
        "desc": "Pure 2D/3D Code Motion & Three.js step-by-step tutorials, diagrams, code pipelines & science visuals ($0 Flow credits).",
        "image": "tpl_science.jpg",
        "niche": "Tutorials & How-To",
        "language": "English (Global Dynamic)",
        "minutes": 5.5,
        "cinema": "🌌 Epic Cosmic & Nature (Interstellar / BBC)",
        "sample_topic": "How Light Bends Through Prisms & Mirrors — Visual 3D Tutorial",
    },
    {
        "id": "finance",
        "title": "Finance & Business",
        "badge": "HIGH CPM",
        "length_lbl": "6.0 min · 16:9",
        "desc": "Luxury modern editorial storytelling for investing, wealth frameworks & case studies.",
        "image": "tpl_finance.jpg",
        "niche": "Finance & Investing",
        "language": "English (Global Dynamic)",
        "minutes": 6.0,
        "cinema": "💎 Commercial Studio Luxury (Apple Keynote)",
        "sample_topic": "How Quiet Compounding Builds Generational Wealth Over 10 Years",
    },
    {
        "id": "tech",
        "title": "AI & Future Tech",
        "badge": "TRENDING",
        "length_lbl": "5.5 min · 16:9",
        "desc": "Futuristic sci-fi studio aesthetic for AI breakthroughs, gadgets & next-gen software.",
        "image": "tpl_tech.jpg",
        "niche": "AI & Future Tech",
        "language": "English (Global Dynamic)",
        "minutes": 5.5,
        "cinema": "🚀 Sci-Fi Cyberpunk Feature (Blade Runner)",
        "sample_topic": "How Autonomous AI Agents Are Replacing Traditional Workflows in 2026",
    },
]


# ==============================================================================
# TOP HEADER & UNIFIED STUDIO NAVIGATION DOCK (AITUBER-INSPIRED OBSIDIAN PILL)
# ==============================================================================
active_ch_lbl = st.session_state.get("omni_channel_title") or "Select Channel"
active_pl_lbl = st.session_state.get("omni_playlist_title") or "No Playlist"
cloud_chip_html = (
    '<span class="omni-chip omni-chip-cloud">☁️ Cloud Sync Active</span>'
    if cloud_sync_active
    else '<span class="omni-chip">💾 Local Studio</span>'
)
st.markdown(
    (
        '<div class="omni-header">'
        '<div class="omni-header-top">'
        '<div class="omni-brand">'
        '<span class="omni-brand-icon">▶</span>'
        '<h1>OMNI<span class="omni-brand-accent">CREATOR</span></h1>'
        '<span class="omni-brand-tag">AUTOPILOT STUDIO</span>'
        '</div>'
        f'<div>{cloud_chip_html}</div>'
        '</div>'
        '<div class="omni-meta-chips">'
        f'<span class="omni-chip">📺 {active_ch_lbl}</span>'
        f'<span class="omni-chip">📂 {active_pl_lbl}</span>'
        f'<span class="omni-chip">🔗 {len(all_connected_channels)} Channel(s) Connected</span>'
        + (
            f'<span class="omni-chip">🎞️ Series Ep {int(st.session_state.get("omni_episode_number") or 1):02d}</span>'
            if st.session_state.get("omni_series_id")
            else ""
        )
        + '</div>'
        '</div>'
    ),
    unsafe_allow_html=True,
)

step = int(st.session_state["omni_step"])
steps_meta = [
    (0, "00 · Channel"),
    (1, "01 · Plan"),
    (2, "02 · Scenes"),
    (3, "03 · Studio"),
    (4, "04 · YouTube"),
    (5, "05 · Meta"),
]

# Sleek unified progress track + numbered step navigation dock
fill_pct = int(((step + 1) / float(len(steps_meta))) * 100)
st.markdown(
    f'<div class="omni-step-track"><div class="omni-step-fill" style="width:{fill_pct}%;"></div></div>',
    unsafe_allow_html=True,
)

nav_cols = st.columns(6)
max_unlocked = 1  # Both Channel and Topic & Plan are always accessible
if st.session_state.get("agent1_output"):
    max_unlocked = max(max_unlocked, 2)
if st.session_state.get("agent2_output"):
    max_unlocked = max(max_unlocked, 3)
if st.session_state.get("agent3_output"):
    max_unlocked = max(max_unlocked, 5)

for idx, (s_num, s_label) in enumerate(steps_meta):
    with nav_cols[idx]:
        disabled = s_num > max_unlocked
        btn_type = "primary" if s_num == step else "secondary"
        display_lbl = f"✓ {s_label.split(' · ', 1)[1]}" if (s_num < step and not disabled) else s_label
        if st.button(display_lbl, key=f"nav_step_{s_num}", use_container_width=True, disabled=disabled, type=btn_type):
            st.session_state["omni_step"] = s_num
            if st.session_state.get("omni_project_id"):
                db.update_project_stage(st.session_state["omni_project_id"], current_step=s_num)
            st.rerun()

st.markdown("")


def _render_thumbnail_regenerator_box(
    *,
    pid: str,
    a1: Agent1Output,
    thumb_dest: Path,
    cfg: OmniStudioConfig,
    key_prefix: str,
    include_avatar_default: bool = False,
    avatar_mode_default: str = "real_photo",
    creator_side_default: str = "left",
    backdrop_hint: Optional[Path] = None,
    aspect_ratio: str = "16:9",
) -> None:
    """Universal Nano Banana Thumbnail Regenerator — supports BOTH 16:9 HD & native 9:16 Shorts vertical covers."""
    is_vert = str(aspect_ratio or "16:9").strip() == "9:16"
    ar_lbl = "9:16 Shorts Cover" if is_vert else "16:9 Thumbnail"
    with st.expander(f"🔄 Regenerate {ar_lbl} (Nano Banana Highest Tier)", expanded=False):
        st.caption(
            f"Generates a native `{'1080×1920 (9:16 Vertical)' if is_vert else '1920×1080 (16:9 HD)'}` poster using "
            f"`{' → '.join(get_nano_banana_model_chain('highest'))}` (or `Nano Banana 3 → Pro → 2.1` on local Flow)."
        )
        r_c1, r_c2 = st.columns([1.4, 1.0])
        with r_c1:
            ed_hl = st.text_input(
                "Thumbnail Headline:",
                value=st.session_state.get(f"{key_prefix}th_hl_{pid}", a1.thumbnail_hook_headline),
                key=f"{key_prefix}in_th_hl_{pid}",
            )
            ed_bg = st.text_input(
                "Badge Label:",
                value=st.session_state.get(f"{key_prefix}th_bg_{pid}", a1.thumbnail_badge_label),
                key=f"{key_prefix}in_th_bg_{pid}",
            )
        with r_c2:
            nb_tier_choice = st.selectbox(
                "🍌 Nano Banana Version:",
                options=["highest", "workhorse"],
                index=0,
                format_func=lambda t: "🏆 Highest Tier (Nano Banana 3 → Pro → 2.1)" if t == "highest" else "⚡ Fast Workhorse (Nano Banana 2.1)",
                key=f"{key_prefix}th_nb_tier_{pid}",
            )
            inc_av = st.checkbox(
                "Show creator photo on thumbnail",
                value=include_avatar_default,
                key=f"{key_prefix}th_av_{pid}",
            )
        ed_concept = st.text_area(
            "Visual Scene Prompt (what Nano Banana draws):",
            value=a1.thumbnail_graphic_concept,
            height=78,
            key=f"{key_prefix}in_th_concept_{pid}",
        )
        if st.button(
            f"🔄 Regenerate Native {ar_lbl} Now",
            type="primary",
            use_container_width=True,
            key=f"{key_prefix}btn_regen_th_box_{pid}",
        ):
            st.session_state[f"{key_prefix}th_hl_{pid}"] = ed_hl
            st.session_state[f"{key_prefix}th_bg_{pid}"] = ed_bg
            a1_upd = a1.model_copy(
                update={
                    "thumbnail_hook_headline": ed_hl.strip() or a1.thumbnail_hook_headline,
                    "thumbnail_badge_label": ed_bg.strip() or a1.thumbnail_badge_label,
                    "thumbnail_graphic_concept": ed_concept.strip() or a1.thumbnail_graphic_concept,
                }
            )
            st.session_state["agent1_output"] = a1_upd.model_dump()
            db.update_project_stage(pid, agent1_data=a1_upd.model_dump())

            eff_bd_hint = backdrop_hint
            if eff_bd_hint is None:
                for cand_bd in (
                    thumb_dest.parent / "_stage3_hero_backdrop.png",
                    thumb_dest.parent / "_thumb_backdrop.png",
                    thumb_dest.parent / "thumbnail_16x9_clean_base.png",
                ):
                    if cand_bd.exists() and cand_bd.stat().st_size > 4096:
                        eff_bd_hint = cand_bd
                        break
            mcp_u = st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL)
            mcp_ok = bool((probe_flow_mcp(mcp_u, fetch_status=False) or {}).get("reachable"))
            with st.spinner(f"Generating fresh Nano Banana native {ar_lbl}..."):
                out_th_p, th_eng = generate_high_ctr_thumbnail(
                    thumb_dest,
                    topic=a1_upd.topic,
                    niche=a1_upd.niche,
                    headline=a1_upd.thumbnail_hook_headline,
                    badge_label=a1_upd.thumbnail_badge_label,
                    graphic_concept=a1_upd.thumbnail_graphic_concept,
                    include_creator_avatar=bool(inc_av),
                    avatar_mode=avatar_mode_default,
                    creator_side=creator_side_default,
                    config=cfg,
                    use_ai_image_api=True,
                    custom_backdrop_path=eff_bd_hint,
                    nano_banana_tier=nb_tier_choice,
                    flow_mcp_url=mcp_u,
                    prefer_flow_local=mcp_ok,
                    cinema_preset=st.session_state.get("omni_cinema_preset", ""),
                    aspect_ratio="9:16" if is_vert else "16:9",
                )
            # Update agent3_output if already present
            cur_a3 = st.session_state.get("agent3_output")
            if isinstance(cur_a3, dict):
                if is_vert:
                    cur_a3["thumbnail_9x16_path"] = str(out_th_p)
                else:
                    cur_a3["thumbnail_16x9_path"] = str(out_th_p)
                st.session_state["agent3_output"] = cur_a3
                db.update_project_stage(pid, agent3_data=cur_a3)
            st.toast(f"{ar_lbl} regenerated via {th_eng}!", icon="🖼️")
            st.rerun()


def _render_zero_cost_visual_builder(
    pid: str,
    a1: Agent1Output,
    a2: Agent2Output,
    custom_dir: Path,
    cinema_preset: str,
    *,
    key_prefix: str,
) -> int:
    """Shared 3-tab-compatible Nano Banana Animated & Optional Free Stock visual builder."""
    zc_task_key = f"zero_cost_vis_{pid}"
    is_zc_running = worker.is_running(zc_task_key)
    attached_cnt = sum(
        1
        for s in a2.scenes
        if s.asset_mode == "custom_upload"
        and bool((s.custom_asset_path or "").strip())
        and _safe_file_size(str(s.custom_asset_path)) > 16384
    )
    missing_cnt = max(0, len(a2.scenes) - attached_cnt)

    st.info(
        f"🍌 **Nano Banana Visual Readiness:** **{attached_cnt}/{len(a2.scenes)}** scenes have images/clips attached "
        f"({'all scenes ready for animated cinema!' if missing_cnt == 0 else f'{missing_cnt} scene(s) need visuals'}). "
        "Nano Banana stills are animated automatically with 6 rotating camera moves + cinema FX."
    )

    mcp_url_zc = st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL)
    mcp_probe_key = f"flow_mcp_probe_{pid}"
    if mcp_probe_key not in st.session_state:
        st.session_state[mcp_probe_key] = probe_flow_mcp(mcp_url_zc, fetch_status=False)
    mcp_info = st.session_state.get(mcp_probe_key) or {}

    zc_col1, zc_col2 = st.columns(2)

    with zc_col1:
        with st.container(border=True):
            flow_nb_chain = " → ".join(get_flow_nano_banana_models("highest"))
            st.markdown("#### 🍌 Flow Nano Banana Images (0 Flow Credits)")
            st.caption(f"Uses local `flow-mcp` (`{flow_nb_chain}`) at 0 Flow credits, then animates every still in Step 3.")
            if not mcp_info.get("reachable"):
                st.warning(f"Local `flow-mcp` offline at `{mcp_url_zc}`. Start `cd ~/flow-mcp && npm run studio` locally OR use **Cloud Nano Banana (Animated)** on the right.")
                if st.button("🔄 Re-check Local Flow MCP", use_container_width=True, key=f"{key_prefix}zc_chk_mcp_{pid}"):
                    st.session_state[mcp_probe_key] = probe_flow_mcp(mcp_url_zc, fetch_status=True)
                    st.rerun()
            else:
                st.success(f"🟢 Local `flow-mcp` connected · **0 Flow credits / image** ({flow_nb_chain})")

            img_mode = st.selectbox(
                "Image Batch Engine:",
                options=["agent_bulk_images", "composer_parallel_images"],
                index=0,
                format_func=lambda m: (
                    "⚡ Flow Agent Bulk Images (Fastest · 0 cr)"
                    if m == "agent_bulk_images"
                    else "🎨 Composer Parallel (Nano Banana 3 → Pro → 2.1 · 0 cr)"
                ),
                key=f"{key_prefix}zc_flow_mode_{pid}",
            )
            r_c1, r_c2 = st.columns(2)
            with r_c1:
                zc_start = st.number_input(
                    "Start Scene #:",
                    min_value=1,
                    max_value=len(a2.scenes),
                    value=1,
                    step=1,
                    key=f"{key_prefix}zc_start_{pid}",
                )
            with r_c2:
                zc_end = st.number_input(
                    "End Scene #:",
                    min_value=int(zc_start),
                    max_value=len(a2.scenes),
                    value=len(a2.scenes),
                    step=1,
                    key=f"{key_prefix}zc_end_{pid}",
                )
            o_c1, o_c2 = st.columns(2)
            with o_c1:
                zc_sync_chars = st.checkbox(
                    "🎭 Sync Characters (0 cr)",
                    value=bool((a1.character_bible or "").strip()) and is_character_cast_channel(str(st.session_state.get("selected_channel_title") or ""), a1.niche),
                    key=f"{key_prefix}zc_chars_{pid}",
                )
                zc_skip_att = st.checkbox("⏭️ Skip attached scenes", value=True, key=f"{key_prefix}zc_skip_{pid}")
            with o_c2:
                zc_thumbs = st.checkbox("🖼️ Also make 0-cr Thumbnails", value=True, key=f"{key_prefix}zc_thumbs_{pid}")
                zc_ref_prev = st.checkbox(
                    "🔗 Reference previous image",
                    value=False,
                    disabled=(img_mode != "composer_parallel_images"),
                    key=f"{key_prefix}zc_refprev_{pid}",
                )

            if st.button(
                "🍌 Generate 0-Credit Images via Flow",
                type="primary",
                use_container_width=True,
                disabled=is_zc_running or not bool(mcp_info.get("reachable")),
                key=f"{key_prefix}btn_flow_0cr_imgs_{pid}",
            ):
                launched = worker.submit_task(
                    task_key=zc_task_key,
                    project_id=pid,
                    job_type="zero_cost_visuals",
                    label=f"Flow 0-Cr Images: {a2.topic[:24]}",
                    fn=run_flow_zero_credit_images_pipeline,
                    kwargs={
                        "project_id": pid,
                        "task_key": zc_task_key,
                        "agent1": a1,
                        "agent2": a2,
                        "custom_dir": custom_dir,
                        "cinema_preset": cinema_preset,
                        "db": db,
                        "client": FlowMCPClient(base_url=mcp_url_zc),
                        "sync_characters": bool(zc_sync_chars),
                        "skip_attached_scenes": bool(zc_skip_att),
                        "scene_start": int(zc_start),
                        "scene_end": int(zc_end),
                        "image_generation_mode": img_mode,
                        "reference_previous": bool(zc_ref_prev),
                        "generate_thumbnails": bool(zc_thumbs),
                        "image_model": get_flow_nano_banana_models("highest")[0],
                    },
                    estimated_cost_usd=0.0,
                )
                if launched:
                    st.toast("Started 0-credit Nano Banana image generation!", icon="🍌")
                    st.rerun()

    with zc_col2:
        with st.container(border=True):
            cloud_nb_chain = " → ".join(get_nano_banana_model_chain("highest"))
            st.markdown("#### ✨ Cloud Nano Banana Stills (Ultra-Low Cost · Animated)")
            st.caption(
                f"Generates consistent character scenes directly via highest Nano Banana tier "
                f"(`{cloud_nb_chain}`) — ~$0.03–$0.05/frame (~10× cheaper than video!) — then animates them with camera & FX!"
            )
            cnb_tier = st.selectbox(
                "🍌 Cloud Nano Banana Tier:",
                options=["highest", "workhorse"],
                index=0,
                format_func=lambda t: (
                    "🏆 Highest Tier (Nano Banana 3 → Pro → 2.1 → Lite)"
                    if t == "highest"
                    else "⚡ Fast Workhorse (Nano Banana 2.1 → 3 → Lite)"
                ),
                key=f"{key_prefix}cnb_tier_{pid}",
            )
            cnb_regen = st.checkbox(
                "🔄 Overwrite existing scene images",
                value=False,
                key=f"{key_prefix}cnb_regen_{pid}",
            )
            _av_refs_cnb = cfg.likeness_reference_paths
            cnb_use_avatar = st.checkbox(
                "🧍 Use My Avatar / Photo in Generated Scene Images",
                value=False,
                disabled=not bool(_av_refs_cnb),
                help="Passes your studio photo as the recurring character likeness reference to Nano Banana 3 / Pro.",
                key=f"{key_prefix}cnb_use_avatar_{pid}",
            )
            est_cnb_usd = round(max(0, len(a2.scenes) if cnb_regen else missing_cnt) * 0.04, 2)
            est_cnb_inr = int(round(est_cnb_usd * 85.5))
            if st.button(
                f"🍌 Generate {'All' if cnb_regen else missing_cnt} Cloud Nano Banana Scenes (~${est_cnb_usd:.2f} / ≈ ₹{est_cnb_inr})",
                type="secondary" if mcp_info.get("reachable") else "primary",
                use_container_width=True,
                disabled=is_zc_running or (not cnb_regen and missing_cnt == 0 and not cfg.has_valid_gemini_key),
                key=f"{key_prefix}btn_cloud_nb_anim_{pid}",
            ):
                _sctx_cnb = _get_active_series_context(a1) or {}
                _lead_p_cnb = (
                    str(_av_refs_cnb[0])
                    if (cnb_use_avatar and _av_refs_cnb)
                    else _sctx_cnb.get("lead_portrait_path")
                )
                _cast_p_cnb = None if (cnb_use_avatar and _av_refs_cnb) else (_sctx_cnb.get("cast_portraits") or None)
                launched_cnb = worker.submit_task(
                    task_key=zc_task_key,
                    project_id=pid,
                    job_type="zero_cost_visuals",
                    label=f"Nano Banana Stills: {a2.topic[:24]}",
                    fn=run_agent3_keyframe_preview_batch,
                    kwargs={
                        "project_id": pid,
                        "agent1": a1,
                        "agent2": a2,
                        "cinema_preset": cinema_preset,
                        "regenerate_existing": bool(cnb_regen),
                        "cost_limit_usd": float(worker.get_daily_cost_limit_usd()),
                        "series_lead_portrait_path": _lead_p_cnb,
                        "series_cast_portraits": _cast_p_cnb,
                        "nano_banana_tier": cnb_tier,
                        "attach_to_custom_assets": True,
                        "config": cfg,
                        "db": db,
                    },
                    estimated_cost_usd=est_cnb_usd,
                )
                if launched_cnb:
                    st.toast("Generating Nano Banana scene stills for animated cinema!", icon="🍌")
                    st.rerun()

    with st.expander("🎬 Optional Fallback: Free HD Stock (Pixabay / Wikimedia — Static Stock Photos & Clips, $0)", expanded=False):
        st.caption("Optional fallback if you want real-world stock photography/clips instead of Nano Banana illustrations.")
        px_key, pb_key = get_free_stock_api_keys(db=db, config=cfg)
        src_badges = [
            f"Pexels: {'✅' if px_key else 'Optional key'}",
            f"Pixabay: {'✅' if pb_key else 'Optional key'}",
            "Wikimedia & Openverse: ✅ Zero-key",
        ]
        st.caption(" · ".join(src_badges))

        with st.expander("🔑 Optional Free Pexels / Pixabay API Keys", expanded=False):
            st.caption("Pixabay (`pixabay.com/api/docs`) + Wikimedia Commons + Openverse work at $0 even while Pexels new-key issuance is paused.")
            in_px = st.text_input("Pexels API Key:", value=px_key, type="password", key=f"{key_prefix}in_pexels_{pid}")
            in_pb = st.text_input("Pixabay API Key:", value=pb_key, type="password", key=f"{key_prefix}in_pixabay_{pid}")
            if st.button("💾 Save Stock Keys", use_container_width=True, key=f"{key_prefix}btn_save_stock_keys_{pid}"):
                db.set_setting("pexels_api_key", in_px.strip())
                db.set_setting("pixabay_api_key", in_pb.strip())
                st.success("✅ Saved free stock API keys locally!")
                st.rerun()

        stock_subject_lock = st.text_input(
            "🎯 Character / Subject Lock (keeps visuals on-topic):",
            value=suggest_stock_subject_lock(a1, a2),
            placeholder="e.g. Panchmukhi Hanuman, Lord Hanuman",
            key=f"{key_prefix}zc_stock_subject_{pid}",
        )
        stock_pref = st.selectbox(
            "Media Type:",
            options=["video_and_photo", "photo_only"],
            index=0,
            format_func=lambda v: "🎥 HD Stock Videos + Photos (Recommended)" if v == "video_and_photo" else "🖼️ HD Photos + Ken Burns Motion",
            key=f"{key_prefix}zc_stock_media_{pid}",
        )
        stock_skip = st.checkbox("⏭️ Skip scenes that already have visuals", value=True, key=f"{key_prefix}zc_stock_skip_{pid}")

        fetch_btn_label = (
            f"🎬 Fetch Free Stock ({missing_cnt} Missing Scenes · $0)"
            if stock_skip
            else f"🎬 Re-Fetch All {len(a2.scenes)} Scenes from Stock ($0)"
        )
        if st.button(
            fetch_btn_label,
            type="secondary",
            use_container_width=True,
            disabled=is_zc_running,
            key=f"{key_prefix}btn_stock_0cr_{pid}",
        ):
            launched_st = worker.submit_task(
                task_key=zc_task_key,
                project_id=pid,
                job_type="zero_cost_visuals",
                label=f"$0 Stock: {a2.topic[:28]}",
                fn=run_zero_cost_stock_batch,
                kwargs={
                    "project_id": pid,
                    "task_key": zc_task_key,
                    "agent1": a1,
                    "agent2": a2,
                    "custom_dir": custom_dir,
                    "db": db,
                    "prefer_video": (stock_pref == "video_and_photo"),
                    "skip_attached_scenes": bool(stock_skip),
                    "pexels_api_key": px_key,
                    "pixabay_api_key": pb_key,
                    "subject_lock": stock_subject_lock,
                },
                estimated_cost_usd=0.0,
            )
            if launched_st:
                st.toast("Fetching $0 free HD stock visuals!", icon="🎬")
                st.rerun()

    zc_jobs = db.get_project_jobs(pid, job_type="zero_cost_visuals")
    if is_zc_running or zc_jobs:
        latest_zc = zc_jobs[-1] if zc_jobs else {"status": "running", "progress_pct": 5, "message": "Preparing visuals..."}
        if is_zc_running:
            st.progress(max(0.02, min(1.0, float(latest_zc.get("progress_pct", 5)) / 100.0)))
            st.caption(f"🍌 {latest_zc.get('message', 'Building Nano Banana visuals...')}")
            time.sleep(2.5)
            fresh_proj = db.get_project(pid)
            if fresh_proj and fresh_proj.get("agent2_data"):
                st.session_state["agent2_output"] = fresh_proj["agent2_data"]
            st.rerun()
        elif latest_zc.get("status") == "failed":
            zc_err = worker.get_task_error(zc_task_key) or latest_zc.get("message", "Visual build paused.")
            st.error(f"Visual Builder paused: {zc_err}")
        elif latest_zc.get("status") == "completed":
            fresh_proj = db.get_project(pid)
            if fresh_proj and fresh_proj.get("agent2_data"):
                st.session_state["agent2_output"] = fresh_proj["agent2_data"]
            st.success(f"✅ {latest_zc.get('message', 'Visuals ready!')}")

    return attached_cnt


def _render_viral_reel_miner_youtube_ui(
    *,
    out_dir: Path,
    flow_custom_dir: Path,
    key_prefix: str,
    pid: str,
    cfg: OmniStudioConfig,
    a2: Optional[Agent2Output] = None,
    rendered_16_p: Optional[Path] = None,
    has_sewn_ready: bool = False,
    sewn_saved_p: Optional[Path] = None,
    any_busy: bool = False,
    allow_send_to_publish: bool = False,
) -> None:
    """
    Shared Viral Reel Miner & OpenShorts Auto-Clipper UI supporting:
    - Any public YouTube Video URL (AI Gemini + Most-Replayed Heatmap + Synced Transcript Captions)
    - Local/Rendered/Flow/Uploaded 16:9 MP4 videos
    """
    flow_custom_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)

    src_options: Dict[str, Any] = {}
    if allow_send_to_publish:
        src_options["🔗 YouTube Video URL (Mine Viral Reels)"] = "youtube_url"
    if _safe_file_size(rendered_16_p) > 16384:
        src_options["🎞️ Current Rendered 16:9 Video"] = rendered_16_p
    if has_sewn_ready and sewn_saved_p is not None:
        src_options["⚡ Uploaded / Sewn Google Flow 16:9 Video"] = sewn_saved_p
    if not allow_send_to_publish:
        src_options["🔗 YouTube Video URL (Mine Viral Reels)"] = "youtube_url"
    src_options["📁 Upload Any Long Video (.mp4 / .mov)"] = "upload_mp4"

    os_src_choice = st.selectbox(
        "Source Video:",
        options=list(src_options.keys()),
        index=0,
        key=f"{key_prefix}os_src_sel_{pid}",
    )
    picked_val = src_options[os_src_choice]
    is_yt_mode = (picked_val == "youtube_url")
    is_upload_mp4 = (picked_val == "upload_mp4")
    chosen_long_path: Optional[Path] = None
    yt_url_input = ""
    opt_yt_for_mp4 = ""
    cookies_saved_path: Optional[Path] = None

    if is_yt_mode:
        yt_url_input = st.text_input(
            "🔗 Paste YouTube Video URL:",
            value=st.session_state.get(f"{key_prefix}yt_url_val_{pid}", ""),
            placeholder="https://www.youtube.com/watch?v=... or https://youtu.be/...",
            key=f"{key_prefix}yt_url_in_{pid}",
        ).strip()
        if yt_url_input:
            st.session_state[f"{key_prefix}yt_url_val_{pid}"] = yt_url_input
        with st.expander("🍪 Optional YouTube cookies.txt (if server IP requests sign-in)", expanded=False):
            st.caption("Public videos normally work without cookies. Only upload your browser `cookies.txt` (Netscape format) if YouTube asks a cloud server IP to sign in.")
            up_ck = st.file_uploader(
                "Upload cookies.txt:",
                type=["txt"],
                key=f"{key_prefix}yt_cookies_{pid}",
            )
            ck_dst = flow_custom_dir / "yt_miner_cookies.txt"
            if up_ck is not None:
                ck_dst.write_bytes(up_ck.getvalue())
                cookies_saved_path = ck_dst
                st.success("✅ Saved cookies.txt for Reel Miner.")
            elif _safe_file_size(ck_dst) > 10:
                cookies_saved_path = ck_dst
                st.caption("✅ Saved `cookies.txt` active.")
    elif is_upload_mp4:
        up_os_vid = st.file_uploader(
            "Upload 16:9 Video for Auto-Clipping:",
            type=["mp4", "mov", "mkv", "webm"],
            key=f"{key_prefix}os_up_long_{pid}",
        )
        tmp_os_in = flow_custom_dir / "openshorts_source_16x9.mp4"
        if up_os_vid is not None:
            tmp_os_in.write_bytes(up_os_vid.getvalue())
            chosen_long_path = tmp_os_in
        elif _safe_file_size(tmp_os_in) > 16384:
            chosen_long_path = tmp_os_in
        opt_yt_for_mp4 = st.text_input(
            "🔗 Optional YouTube URL (for AI viral hook scoring & synced captions):",
            value="",
            placeholder="Optional: https://www.youtube.com/watch?v=...",
            key=f"{key_prefix}mp4_opt_yt_{pid}",
        ).strip()
    else:
        chosen_long_path = Path(picked_val)

    os_c1, os_c2, os_c3 = st.columns(3)
    with os_c1:
        os_num = st.number_input("# of Reels:", min_value=1, max_value=10, value=3, step=1, key=f"{key_prefix}os_num_{pid}")
    with os_c2:
        os_dur = st.number_input("Clip Sec:", min_value=12, max_value=55, value=30 if is_yt_mode else 25, step=5, key=f"{key_prefix}os_dur_{pid}")
    with os_c3:
        os_frame = st.selectbox(
            "9:16 Framing:",
            options=["center_crop", "blur_pillar"],
            index=0,
            format_func=lambda f: "📱 Smart Center Crop" if f == "center_crop" else "🎬 Blurred Cinema Pillar",
            key=f"{key_prefix}os_frame_{pid}",
        )

    opt_c1, opt_c2 = st.columns(2)
    with opt_c1:
        os_burn_cap = st.checkbox("💬 Burn synced word-highlight captions", value=True, key=f"{key_prefix}os_cap_{pid}")
    has_hybrid_yt = is_upload_mp4 and bool(opt_yt_for_mp4)
    with opt_c2:
        os_ai_score = st.checkbox(
            "🧠 AI Viral Hook Scoring (Gemini + Heatmap)",
            value=bool(cfg.has_valid_gemini_key),
            disabled=not (is_yt_mode or has_hybrid_yt),
            key=f"{key_prefix}os_ai_{pid}",
        )

    can_run = (bool(yt_url_input) if is_yt_mode else (chosen_long_path is not None)) and not any_busy
    btn_lbl = "⛏️ Mine Viral 9:16 Reels from YouTube ($0)" if is_yt_mode else "✂️ Extract Viral 9:16 Shorts ($0)"
    if st.button(
        btn_lbl,
        type="primary",
        use_container_width=True,
        disabled=not can_run,
        key=f"{key_prefix}btn_run_openshorts_{pid}",
    ):
        spinner_msg = (
            "Downloading YouTube video, fetching transcript & mining top viral 9:16 Reels..."
            if is_yt_mode
            else "Cutting viral 9:16 Shorts locally with FFmpeg ($0)..."
        )
        with st.spinner(spinner_msg):
            try:
                if is_yt_mode:
                    extract_youtube_video_id_from_url(yt_url_input)
                    res_yt = mine_viral_reels_from_youtube(
                        yt_url_input,
                        out_dir,
                        num_reels=int(os_num),
                        clip_duration_sec=float(os_dur),
                        framing_mode=os_frame,
                        burn_captions=bool(os_burn_cap),
                        use_ai_scoring=bool(os_ai_score),
                        cookies_txt_path=cookies_saved_path,
                        fps=cfg.fps,
                        config=cfg,
                    )
                    clips_meta = res_yt.get("clips") or []
                    st.session_state[f"openshorts_res_{pid}"] = clips_meta
                    st.session_state[f"{key_prefix}yt_meta_{pid}"] = {
                        "video_id": res_yt.get("video_id", ""),
                        "source_title": res_yt.get("source_title", ""),
                        "webpage_url": res_yt.get("webpage_url", yt_url_input),
                        "channel": res_yt.get("channel", ""),
                        "duration_sec": float(res_yt.get("duration_sec") or 0.0),
                        "transcript_count": int(res_yt.get("transcript_count") or 0),
                        "scoring_mode": res_yt.get("scoring_mode", "heuristic_0cr"),
                    }
                    st.success(
                        f"✅ Mined {len(clips_meta)} viral 9:16 Reel(s) from **{res_yt.get('source_title', 'YouTube')}** "
                        f"({res_yt.get('scoring_mode', '0-cost')}, {res_yt.get('transcript_count', 0)} caption segments)!"
                    )
                elif has_hybrid_yt:
                    res_loc = mine_viral_reels_from_local_video(
                        Path(chosen_long_path),
                        out_dir,
                        optional_youtube_url=opt_yt_for_mp4,
                        num_reels=int(os_num),
                        clip_duration_sec=float(os_dur),
                        framing_mode=os_frame,
                        burn_captions=bool(os_burn_cap),
                        use_ai_scoring=bool(os_ai_score),
                        fps=cfg.fps,
                        config=cfg,
                    )
                    clips_meta = res_loc.get("clips") or []
                    st.session_state[f"openshorts_res_{pid}"] = clips_meta
                    st.session_state[f"{key_prefix}yt_meta_{pid}"] = {
                        "video_id": res_loc.get("video_id", ""),
                        "source_title": res_loc.get("source_title", ""),
                        "webpage_url": res_loc.get("webpage_url", opt_yt_for_mp4),
                        "channel": "",
                        "duration_sec": float(res_loc.get("duration_sec") or 0.0),
                        "transcript_count": int(res_loc.get("transcript_count") or 0),
                        "scoring_mode": res_loc.get("scoring_mode", "heuristic_0cr"),
                    }
                    st.success(
                        f"✅ Extracted {len(clips_meta)} viral 9:16 Reel(s) from uploaded MP4 "
                        f"({res_loc.get('scoring_mode', '0-cost')}, {res_loc.get('transcript_count', 0)} caption segments)!"
                    )
                else:
                    clips_meta = extract_viral_shorts_from_long_video(
                        Path(chosen_long_path),
                        out_dir,
                        agent2=a2 if (rendered_16_p is not None and chosen_long_path == rendered_16_p) else None,
                        num_shorts=int(os_num),
                        clip_duration_sec=float(os_dur),
                        framing_mode=os_frame,
                        burn_captions=bool(os_burn_cap),
                        fps=cfg.fps,
                    )
                    st.session_state[f"openshorts_res_{pid}"] = clips_meta
                    st.success(f"✅ Extracted {len(clips_meta)} viral 9:16 Short(s) for $0!")
            except ModelUnavailableError as model_err:
                _handle_local_llm_unavailable(
                    "mine_reels",
                    {"source": yt_url_input if is_yt_mode else str(chosen_long_path or ""), "num_reels": int(os_num)},
                    model_err,
                )
            except Exception as os_exc:
                st.error(f"Viral Reel Miner error: {os_exc}")

    # Load from disk manifest if session state wasn't populated yet
    os_saved = st.session_state.get(f"openshorts_res_{pid}") or []
    if not os_saved and (out_dir / "openshorts_manifest.json").exists():
        try:
            loaded_m = json.loads((out_dir / "openshorts_manifest.json").read_text(encoding="utf-8"))
            if isinstance(loaded_m, list):
                os_saved = [x for x in loaded_m if isinstance(x, dict) and _safe_file_size(x.get("path")) > 16384]
        except Exception:
            os_saved = []

    if os_saved:
        os_cols = st.columns(min(3, len(os_saved)))
        for i_os, item_os in enumerate(os_saved):
            p_os = Path(str(item_os.get("path") or ""))
            if _safe_file_size(p_os) <= 16384:
                continue
            with os_cols[i_os % len(os_cols)]:
                score_val = item_os.get("viral_score")
                score_badge = f" · 🔥 {score_val}/100" if score_val else ""
                st.markdown(f"**{item_os.get('title', f'Reel #{i_os + 1}')}** ({float(item_os.get('duration_sec') or 0):.0f}s{score_badge})")
                if item_os.get("hook_reason"):
                    st.caption(f"🎯 {item_os['hook_reason']} · ⏱️ {float(item_os.get('start_sec') or 0):.0f}s")
                st.video(str(p_os))
                st.download_button(
                    f"⬇️ Download Reel #{i_os + 1}",
                    data=lambda fp=str(p_os): Path(fp).read_bytes(),
                    file_name=p_os.name,
                    mime="video/mp4",
                    use_container_width=True,
                    key=f"{key_prefix}dl_openshort_{pid}_{i_os}",
                )

        if allow_send_to_publish and st.button(
            "🚀 Send Mined Reels to Step 4 (Publish on YouTube)",
            type="secondary",
            use_container_width=True,
            key=f"{key_prefix}send_to_step4_{pid}",
        ):
            yt_meta = st.session_state.get(f"{key_prefix}yt_meta_{pid}") or {}
            src_title = str(yt_meta.get("source_title") or "Viral YouTube Reels").strip()
            src_url = str(yt_meta.get("webpage_url") or os_saved[0].get("source_url") or "").strip()
            src_vid_id = str(yt_meta.get("video_id") or os_saved[0].get("source_video_id") or "").strip()
            pub_proj_dir = out_dir.parent.parent
            pub_renders_dir = out_dir.parent
            pub_renders_dir.mkdir(parents=True, exist_ok=True)
            thumb_p = pub_renders_dir / "thumbnail_16x9.png"
            # Generate/extract a real thumbnail frame from the first mined clip or source video
            if _safe_file_size(thumb_p) <= 2048:
                try:
                    import imageio_ffmpeg as _iio_rm
                    import subprocess as _sub_rm

                    frame_src = Path(str(os_saved[0]["path"]))
                    _sub_rm.run(
                        [_iio_rm.get_ffmpeg_exe(), "-y", "-ss", "1.0", "-i", str(frame_src), "-frames:v", "1", str(thumb_p)],
                        check=True,
                        stdout=_sub_rm.PIPE,
                        stderr=_sub_rm.PIPE,
                    )
                except Exception:
                    from PIL import Image as _PILImg

                    _PILImg.new("RGB", (1280, 720), (14, 18, 28)).save(thumb_p, format="PNG")

            cached_long = out_dir / "_yt_source_cache" / f"yt_{src_vid_id}.mp4" if src_vid_id else Path("")
            long_path_str = str(cached_long) if _safe_file_size(cached_long) > 16384 else str(os_saved[0]["path"])

            dummy_beats = [
                StoryboardBeat(
                    beat_id=bi,
                    phase="Visual_Hook_0_45s" if bi == 1 else ("Climax_Aha" if bi == 4 else ("Outro_CTA" if bi == 5 else "Core_Act")),
                    beat_title=f"Viral Beat {bi}",
                    start_sec=(bi - 1) * 10.0,
                    duration_sec=10.0,
                    narrative_summary=f"Extracted viral segment {bi} from {src_title}.",
                    visual_direction="Vertical 9:16 highlight cut with active captions.",
                )
                for bi in range(1, 6)
            ]
            rm_a1 = Agent1Output(
                topic=src_title,
                niche="Stories & Mysteries",
                language_tone="Hinglish (Spirited Indian Mentor)",
                target_duration_minutes=max(1.0, min(12.0, round(float(yt_meta.get("duration_sec") or 60.0) / 60.0, 1))),
                title_options=[
                    f"{src_title[:84]} #Shorts",
                    f"Viral Moment: {src_title[:75]} #Shorts",
                    f"Watch This Part! {src_title[:74]} #Shorts",
                ],
                selected_title=src_title[:95],
                seo_description=f"Viral highlights mined from {src_title}.\n\nSource Video: {src_url}" if src_url else src_title,
                tags=[f"shorts_{ti}" for ti in range(1, 21)],
                storyboard_beats=dummy_beats,
                hook_script_0_45s=str(os_saved[0].get("title") or src_title),
                climax_misconception_aha=src_title,
                outro_cta_script="Watch the full video via the link below!",
                short_hook_script=str(os_saved[0].get("title") or src_title),
            )
            rm_a3 = Agent3Output(
                project_dir=str(pub_proj_dir),
                video_16x9_path=long_path_str,
                video_9x16_shorts_path=str(os_saved[0]["path"]),
                thumbnail_16x9_path=str(thumb_p),
                ass_subtitles_16x9_path="",
                ass_subtitles_9x16_path="",
                bgm_stem_path="",
                final_duration_sec=float(yt_meta.get("duration_sec") or float(os_saved[0].get("duration_sec") or 30.0)),
                shorts_duration_sec=float(os_saved[0].get("duration_sec") or 30.0),
                short_hook_script=str(os_saved[0].get("title") or src_title),
                scene_count_rendered=len(os_saved),
                exact_chapters_text="",
                generation_mode="youtube_reel_miner_0cr",
            )
            target_pid = db.create_project(
                topic=f"Reel Miner: {src_title[:65]}",
                niche="Stories & Mysteries",
                language_tone="Hinglish (Spirited Indian Mentor)",
                target_minutes=1.0,
            )
            db.update_project_stage(
                target_pid,
                current_step=4,
                status="rendered",
                agent1_data=rm_a1.model_dump(),
                agent3_data=rm_a3.model_dump(),
            )
            st.session_state["omni_project_id"] = target_pid
            st.session_state["agent1_output"] = rm_a1.model_dump()
            st.session_state["agent3_output"] = rm_a3.model_dump()
            st.session_state[f"openshorts_res_{target_pid}"] = os_saved
            if src_url:
                st.session_state[f"pub_short_long_url_{target_pid}"] = src_url
            st.session_state["omni_step"] = 4
            st.rerun()


def _render_series_engine_hub() -> None:
    """
    Renders the OMNI STUDIO: THE SERIES ENGINE creation & continuity studio inside Step 1:
    - Series Selector / New Series Generator (on-the-fly World Rules + 2–4 Locked Cast Members)
    - On-the-Fly Reference Portrait Generator (0-Credit Flow Nano Banana 2.1, Vertex, or Custom Upload)
    - Episode Builder & Previous-Episode Cliffhanger Continuity Tracker
    """
    all_series = db.list_series(limit=50)
    cur_sid = st.session_state.get("omni_series_id", "")

    with st.container(border=True):
        st.markdown("#### 🎞️ Series Bible & World Architect")
        series_labels: Dict[str, str] = {"__NEW__": "➕ Create a New Episodic Series..."}
        for s_rec in all_series:
            eps_cnt = len(db.list_series_episodes(s_rec["id"]))
            series_labels[s_rec["id"]] = f"📺 {s_rec['title']} ({s_rec['sub_niche'].split('(')[0].strip()} · {eps_cnt} Ep)"

        opt_ids = list(series_labels.keys())
        # Honor programmatic selection handoff BEFORE the selectbox widget is instantiated!
        pending_pick = str(st.session_state.pop("_pending_series_select_id", "") or "").strip()
        if pending_pick and pending_pick in series_labels:
            st.session_state["series_selector_pick"] = pending_pick
            st.session_state["omni_series_id"] = "" if pending_pick == "__NEW__" else pending_pick
        elif st.session_state.get("series_selector_pick") not in series_labels:
            st.session_state["series_selector_pick"] = cur_sid if cur_sid in series_labels else "__NEW__"

        picked_sid = st.selectbox(
            "Select Existing Series or Create New:",
            options=opt_ids,
            format_func=lambda sid: series_labels.get(sid, sid),
            key="series_selector_pick",
        )
        if picked_sid != "__NEW__" and picked_sid != cur_sid:
            st.session_state["omni_series_id"] = picked_sid
            st.rerun()

        if picked_sid == "__NEW__":
            st.session_state["omni_series_id"] = ""
            st.caption("Quick-fill a gritty series preset or type your own premise below:")
            qp_cols = st.columns(2)
            _series_presets = [
                (
                    "⚔️ Mahabharata / Mythic Comic Series (Locked Cast)",
                    "Kurukshetra: Chronicles of Dharma",
                    "Serialized Indian mythological graphic-novel epic following Bheem, Duryodhana, and Shri Krishna across Kurukshetra with locked character designs.",
                    "Religious & Devotional",
                    DHARMAGATHA_COMIC_PRESET,
                    "⚔️ Epic Mythological & Mahabharata War (Shankh, Pakhawaj, Taiko & Brass)",
                ),
                (
                    "🕯️ Dark Horror Comic Series (Locked Cast)",
                    "Midnight Haveli: Curse of the Stepwell",
                    "Serialized supernatural horror graphic novel where paranormal investigator Inspector Rudra uncovers an ancient cursed mansion episode by episode.",
                    "Horror & Supernatural",
                    HORROR_COMIC_PRESET,
                    "👻 Dark Horror & Supernatural Dread (Deep Drone, Eerie Strings & Heartbeat)",
                ),
                (
                    "🎌 2D Action Anime Series (Avatar Cel-Shaded)",
                    "Chronicles of the Storm Monk",
                    "High-energy 2D cel-shaded action anime series following a young wind-and-fire warrior defending ancient mountain sanctuaries across serialized episodes.",
                    "Comic & Graphic Novel",
                    ANIME_2D_PRESET,
                    "⚔️ Epic Mythological & Mahabharata War (Shankh, Pakhawaj, Taiko & Brass)",
                ),
                (
                    "🧸 Bal Shri Krishna Vrindavan Series (2D Amar Chitra Katha)",
                    "Vrindavan Tales: Adventures of Bal Shri Krishna",
                    "Clean full-bleed hand-inked 2D Amar Chitra Katha watercolor cartoon series filled with playful Gokul & Vrindavan leelas, toddler mischief, devotional warmth, and epic asura battles with clear life morals.",
                    "Religious & Devotional",
                    DHARMAGATHA_COMIC_PRESET,
                    "🪔 Indian Devotional & Bhakti (Bansuri Flute, Tanpura, Sitar & Strings)",
                ),
                (
                    "🎩 1920s Crime Saga (Peaky Blinders Style)",
                    "The Iron Crown Syndicate",
                    "1920s Birmingham docklands crime empire battling corrupt inspectors, underground bookmakers, and betrayal from within.",
                    "1920s Crime Saga (Peaky Blinders)",
                    "🎩 Gritty 1920s Noir Crime (Peaky Blinders)",
                    "🎩 1920s Gritty Crime & Noir Blues (Dark Guitar, Low Cello & Stomp)",
                ),
                (
                    "⛓️ Prison Escape Thriller (Prison Break Style)",
                    "Blackstone Penitentiary: Zero Hour",
                    "A brilliant structural engineer gets intentionally incarcerated to break his wrongly framed ally out before execution day.",
                    "Prison Escape Thriller (Prison Break)",
                    "⛓️ High-Stakes Prison Thriller (Prison Break)",
                    "⛓️ High-Stakes Prison Escape Tension (Sub-Bass Pulse, Ticks & Dark Strings)",
                ),
            ]
            for qp_i, (b_lbl, p_title, p_prem, p_niche, p_cin, p_bgm) in enumerate(_series_presets):
                with qp_cols[qp_i % 2]:
                    if st.button(b_lbl, use_container_width=True, key=f"series_quick_preset_{qp_i}"):
                        st.session_state["series_new_title"] = p_title
                        st.session_state["series_new_premise"] = p_prem
                        st.session_state["series_new_niche"] = p_niche
                        st.session_state["series_new_cinema"] = p_cin
                        st.session_state["series_new_bgm"] = p_bgm
                        st.rerun()

            s_title_in = st.text_input(
                "Series Title:",
                placeholder="e.g., The Midnight Syndicate of 1925, Cellblock Zero...",
                key="series_new_title",
            )
            s_prem_in = st.text_area(
                "Series Premise & World Conflict:",
                height=72,
                placeholder="Core stakes, era, setting, and what drives every episode...",
                key="series_new_premise",
            )
            sc_1, sc_2, sc_3 = st.columns([1.2, 1.2, 1.0])
            with sc_1:
                series_niche_opts = list(SUPPORTED_NICHES)
                default_sn = (
                    "1920s Crime Saga (Peaky Blinders)"
                    if "1920s Crime Saga (Peaky Blinders)" in series_niche_opts
                    else series_niche_opts[0]
                )
                if st.session_state.get("series_new_niche") not in series_niche_opts:
                    st.session_state["series_new_niche"] = default_sn
                s_niche_in = st.selectbox(
                    "Sub-Niche / Genre:",
                    options=series_niche_opts,
                    key="series_new_niche",
                )
            with sc_2:
                if st.session_state.get("series_new_lang") not in SUPPORTED_LANGUAGES:
                    st.session_state["series_new_lang"] = SUPPORTED_LANGUAGES[0]
                s_lang_in = st.selectbox(
                    "Voice Language & Tone:",
                    options=SUPPORTED_LANGUAGES,
                    key="series_new_lang",
                )
            with sc_3:
                cast_opts = ["Auto (AI decides)", 1, 2, 3, 4, 5, 6]
                if st.session_state.get("series_new_cast_opt") not in cast_opts:
                    st.session_state["series_new_cast_opt"] = "Auto (AI decides)"
                s_cast_opt = st.selectbox(
                    "Locked Characters:",
                    options=cast_opts,
                    key="series_new_cast_opt",
                    help=(
                        "How many recurring main characters to lock with consistent face & wardrobe portraits across all episodes "
                        "(e.g. Bal Krishna, Balarama, Kamsa). Leave on 'Auto (AI decides)' to extract the right cast from your premise — "
                        "you can always add or remove characters after creation!"
                    ),
                )
                s_cast_cnt = None if s_cast_opt == "Auto (AI decides)" else int(s_cast_opt)
            sc_4, sc_5 = st.columns(2)
            with sc_4:
                cin_opts = list(CINEMA_STYLE_PRESETS.keys())
                default_cin = (
                    "🎩 Gritty 1920s Noir Crime (Peaky Blinders)"
                    if "🎩 Gritty 1920s Noir Crime (Peaky Blinders)" in cin_opts
                    else cin_opts[0]
                )
                if st.session_state.get("series_new_cinema") not in cin_opts:
                    st.session_state["series_new_cinema"] = default_cin
                s_cin_in = st.selectbox(
                    "Cinema Look Preset:",
                    options=cin_opts,
                    key="series_new_cinema",
                )
            with sc_5:
                bgm_opts_ser = list(BGM_SCORE_PRESETS.keys())
                if st.session_state.get("series_new_bgm") not in bgm_opts_ser:
                    st.session_state["series_new_bgm"] = bgm_opts_ser[0]
                s_bgm_in = st.selectbox(
                    "Series Score Style:",
                    options=bgm_opts_ser,
                    key="series_new_bgm",
                )

            sc_6, sc_7 = st.columns([1.4, 1.0])
            with sc_6:
                ser_fmt_labels = {
                    "long_and_short": "📺 Long-Form Series (16:9 + 3 Shorts/Ep)",
                    "short_only": "📱 Vertical Shorts Series (9:16 Only)",
                }
                if st.session_state.get("series_new_format") not in ser_fmt_labels:
                    st.session_state["series_new_format"] = "long_and_short"
                s_fmt_in = st.selectbox(
                    "Series Video Format:",
                    options=list(ser_fmt_labels.keys()),
                    format_func=lambda k: ser_fmt_labels.get(k, k),
                    key="series_new_format",
                    help="Choose whether episodes in this series default to Full-Length 16:9 videos (with 3 Shorts) or standalone 9:16 Vertical Shorts (30–60s). You can still override per episode!",
                )
            with sc_7:
                s_target_eps_in = st.number_input(
                    "Planned Season Episodes (0 = Open-Ended):",
                    min_value=0,
                    max_value=50,
                    value=0,
                    step=1,
                    key="series_new_target_eps",
                    help="Leave at 0 for an ongoing open-ended series (create episodes one-by-one as long as you want), or enter a Season target like 6, 10, or 12 episodes.",
                )

            if st.button("✨ Generate Series Bible & Cast On-the-Fly", type="primary", use_container_width=True, key="series_btn_create"):
                if not s_title_in.strip():
                    st.warning("Enter a Series Title first.")
                else:
                    with st.status(f"🎭 Creating '{s_title_in.strip()}' Bible & Cast...", expanded=True) as ser_st:
                        new_sid = db.create_series(
                            s_title_in.strip(),
                            s_prem_in.strip(),
                            s_niche_in,
                            s_lang_in,
                        )
                        try:
                            bible_obj = generate_series_bible_and_cast(
                                title=s_title_in.strip(),
                                premise=s_prem_in.strip(),
                                sub_niche=s_niche_in,
                                language_tone=s_lang_in,
                                cinema_preset=s_cin_in,
                                bgm_preset=s_bgm_in,
                                num_characters=s_cast_cnt,
                                series_id=new_sid,
                                video_format=s_fmt_in,
                                target_episodes=int(s_target_eps_in),
                                config=cfg,
                            )
                        except ModelUnavailableError as model_err:
                            _handle_local_llm_unavailable(
                                "series",
                                {"title": s_title_in.strip(), "premise": s_prem_in.strip(), "channel": str(st.session_state.get("omni_channel_title") or "")},
                                model_err,
                                status_box=ser_st,
                            )
                        db.update_series_bible(new_sid, bible_obj.model_dump())
                        st.session_state["_pending_series_select_id"] = new_sid
                        st.session_state["omni_series_id"] = new_sid
                        st.session_state["omni_niche"] = s_niche_in
                        st.session_state["omni_language"] = s_lang_in
                        st.session_state["omni_cinema_preset"] = s_cin_in
                        st.session_state["omni_bgm_preset"] = s_bgm_in
                        st.session_state["omni_video_format"] = s_fmt_in
                        ser_st.update(label=f"✅ '{bible_obj.title}' & {len(bible_obj.characters)} Locked Characters Ready!", state="complete", expanded=False)
                    st.toast(f"🎬 '{bible_obj.title}' created with {len(bible_obj.characters)} locked characters!", icon="✅")
                    st.rerun()
            return

    # Existing Series Selected -> Cast Lock Studio + Episode Continuity Builder
    ser_rec = db.get_series(picked_sid)
    if not ser_rec or not ser_rec.get("bible_data"):
        st.warning("Could not load Series Bible.")
        return

    bible = SeriesBible.model_validate(ser_rec["bible_data"])
    series_dir = cfg.projects_dir / "series" / sanitize_slug(picked_sid, 24)
    series_dir.mkdir(parents=True, exist_ok=True)
    mcp_url_ser = st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL)

    with st.expander(f"🎭 On-the-Fly Cast Lock Studio · {bible.title} ({len(bible.characters)} Characters)", expanded=True):
        st.caption(
            "Select the **Series Visual Style** first so every generated Character Lock portrait matches your video look "
            "($0 via Flow Nano Banana 3 / 2.1 or Vertex). Every future Episode automatically reuses these locked faces & wardrobe!"
        )
        # Series Visual Style Lock bar RIGHT inside Cast Lock Studio!
        _ser_cin_opts = list(CINEMA_STYLE_PRESETS.keys())
        _cur_ser_cin = bible.cinema_preset if bible.cinema_preset in _ser_cin_opts else DEFAULT_CINEMA_PRESET
        _scin_c1, _scin_c2 = st.columns([1.45, 1.0])
        with _scin_c1:
            _chosen_ser_cin = st.selectbox(
                "🎥 Series Visual Style (Controls Character Lock Portraits & Scenes):",
                options=_ser_cin_opts,
                index=_ser_cin_opts.index(_cur_ser_cin),
                key=f"series_cinema_style_{picked_sid}",
            )
        _is_ser_comic = bool(
            is_comic_visual_preset(_chosen_ser_cin)
            or (bible.sub_niche == "Religious & Devotional" and is_dharmagatha_channel(st.session_state.get("omni_channel_title", ""), bible.sub_niche))
        )
        _chosen_ser_vmode = str(getattr(bible, "visual_mode", "cartoon_2d_full_bleed") or "cartoon_2d_full_bleed")
        with _scin_c2:
            if _is_ser_comic:
                _vmode_opts = ["cartoon_2d_full_bleed", "motion_comic_panel_fx"]
                if _chosen_ser_vmode not in _vmode_opts:
                    _chosen_ser_vmode = "cartoon_2d_full_bleed"
                _chosen_ser_vmode = st.selectbox(
                    "🎨 Comic Animation Format (No Speech Bubbles):",
                    options=_vmode_opts,
                    index=_vmode_opts.index(_chosen_ser_vmode),
                    format_func=lambda v: (
                        "🎬 2D Cartoon Animation (Full-Bleed · Default)"
                        if v == "cartoon_2d_full_bleed"
                        else "🖼️ Still Comic Panels (Bheem vs. Duryodhana · 0 Video Cr)"
                    ),
                    key=f"series_visual_mode_{picked_sid}",
                )
            else:
                st.caption("ℹ️ Switch Series Visual Style on the left, then click **🍌 Flow Portrait (0 cr)** on any character card to regenerate portraits in the new style.")
        if _chosen_ser_cin != bible.cinema_preset or _chosen_ser_vmode != str(getattr(bible, "visual_mode", "cartoon_2d_full_bleed") or "cartoon_2d_full_bleed"):
            bible.cinema_preset = _chosen_ser_cin
            bible.visual_mode = _chosen_ser_vmode
            db.update_series_bible(picked_sid, bible.model_dump())
            st.session_state["omni_cinema_preset"] = _chosen_ser_cin
            st.session_state["omni_dharmagatha_visual_mode"] = _chosen_ser_vmode
            st.toast("Series Visual Style updated! Regenerate any character portrait below to match.", icon="🎨")
        else:
            st.session_state["omni_cinema_preset"] = _chosen_ser_cin
            st.session_state["omni_dharmagatha_visual_mode"] = _chosen_ser_vmode
        if _is_ser_comic:
            st.caption("💡 Changing the style updates future scenes immediately — click **🍌 Flow Portrait (0 cr)** on any card below to refresh its portrait in the new style.")

        ed_world_rules = st.text_area(
            "🌍 Series World & Era Rules Lock:",
            value=bible.world_rules,
            height=70,
            key=f"series_world_{picked_sid}",
        )

        edited_chars: List[SeriesCharacterLock] = []
        for row_s in range(0, len(bible.characters), 2):
            c_cols = st.columns(2)
            for col_off, ch_obj in enumerate(bible.characters[row_s : row_s + 2]):
                ch_i = row_s + col_off
                with c_cols[col_off]:
                    with st.container(border=True):
                        p_exists = bool((ch_obj.portrait_path or "").strip()) and Path(ch_obj.portrait_path).exists()
                        badge_txt = "🔒 Portrait Locked" if p_exists else "📝 Text Lock Ready"
                        ch_hdr_l, ch_hdr_r = st.columns([3.2, 0.9])
                        with ch_hdr_l:
                            st.markdown(f"**{ch_obj.name}** · `{ch_obj.role}` · {badge_txt}")
                        with ch_hdr_r:
                            if len(bible.characters) > 1 and st.button("✕", key=f"series_rm_char_{picked_sid}_{ch_i}", help="Remove this character from the series"):
                                bible.world_rules = ed_world_rules.strip()
                                bible.characters.pop(ch_i)
                                db.update_series_bible(picked_sid, bible.model_dump())
                                st.rerun()
                        if p_exists:
                            st.image(str(ch_obj.portrait_path), width=220)

                        new_ch_name = st.text_input("Name:", value=ch_obj.name, key=f"series_ch_name_{picked_sid}_{ch_i}")
                        new_ch_role = st.text_input("Role:", value=ch_obj.role, key=f"series_ch_role_{picked_sid}_{ch_i}")
                        new_ch_desc = st.text_area(
                            "Immutable Appearance & Wardrobe Lock:",
                            value=ch_obj.visual_description,
                            height=88,
                            key=f"series_ch_desc_{picked_sid}_{ch_i}",
                        )
                        new_ch_obj = SeriesCharacterLock(
                            name=new_ch_name.strip() or ch_obj.name,
                            role=new_ch_role.strip() or ch_obj.role,
                            visual_description=new_ch_desc.strip() or ch_obj.visual_description,
                            portrait_prompt=ch_obj.portrait_prompt,
                            portrait_path=ch_obj.portrait_path,
                            flow_character_synced=ch_obj.flow_character_synced,
                        )

                        pb_1, pb_2 = st.columns(2)
                        with pb_1:
                            if st.button("🍌 Flow Portrait (0 cr)", use_container_width=True, key=f"series_gen_flow_{picked_sid}_{ch_i}"):
                                try:
                                    with st.spinner(f"Generating 0-cr portrait for {new_ch_obj.name}..."):
                                        out_png, _ = generate_locked_character_portrait(
                                            new_ch_obj,
                                            series_dir,
                                            mode="flow_0cr",
                                            flow_mcp_url=mcp_url_ser,
                                            cinema_preset=bible.cinema_preset,
                                            niche=bible.sub_niche,
                                            config=cfg,
                                        )
                                    new_ch_obj.portrait_path = str(out_png)
                                    bible.characters[ch_i] = new_ch_obj
                                    bible.world_rules = ed_world_rules.strip()
                                    db.update_series_bible(picked_sid, bible.model_dump())
                                    st.toast(f"Locked portrait ready for {new_ch_obj.name}!", icon="🔒")
                                    st.rerun()
                                except Exception as p_exc:
                                    st.error(f"Flow portrait skipped: {p_exc}")
                        with pb_2:
                            if st.button("☁️ Vertex Portrait", use_container_width=True, key=f"series_gen_vtx_{picked_sid}_{ch_i}"):
                                try:
                                    with st.spinner(f"Generating Vertex portrait for {new_ch_obj.name}..."):
                                        out_png, _ = generate_locked_character_portrait(
                                            new_ch_obj,
                                            series_dir,
                                            mode="vertex",
                                            cinema_preset=bible.cinema_preset,
                                            niche=bible.sub_niche,
                                            config=cfg,
                                        )
                                    new_ch_obj.portrait_path = str(out_png)
                                    bible.characters[ch_i] = new_ch_obj
                                    bible.world_rules = ed_world_rules.strip()
                                    db.update_series_bible(picked_sid, bible.model_dump())
                                    st.toast(f"Locked portrait ready for {new_ch_obj.name}!", icon="🔒")
                                    st.rerun()
                                except Exception as p_exc:
                                    st.error(f"Vertex portrait skipped: {p_exc}")

                        up_char_img = st.file_uploader(
                            "📁 Upload Custom Portrait (.png/.jpg):",
                            type=["png", "jpg", "jpeg", "webp"],
                            key=f"series_up_port_{picked_sid}_{ch_i}",
                        )
                        if up_char_img is not None:
                            cast_dir = series_dir / "cast"
                            cast_dir.mkdir(parents=True, exist_ok=True)
                            dst_cp = cast_dir / f"{sanitize_slug(new_ch_obj.name, 32)}_custom.png"
                            dst_cp.write_bytes(up_char_img.getvalue())
                            new_ch_obj.portrait_path = str(dst_cp)
                            bible.characters[ch_i] = new_ch_obj
                            db.update_series_bible(picked_sid, bible.model_dump())
                            st.rerun()

                        edited_chars.append(new_ch_obj)

        cast_act_1, cast_act_2, cast_act_3 = st.columns([2.0, 1.1, 1.0])
        with cast_act_1:
            if st.button("🔒 Save & Lock Cast & World Rules", type="primary", use_container_width=True, key=f"series_save_cast_{picked_sid}"):
                bible.world_rules = ed_world_rules.strip()
                bible.characters = edited_chars
                db.update_series_bible(picked_sid, bible.model_dump())
                st.success("✅ Series Cast & World Rules saved and locked!")
        with cast_act_2:
            if st.button("➕ Add Character", use_container_width=True, key=f"series_add_char_{picked_sid}"):
                bible.world_rules = ed_world_rules.strip()
                edited_chars.append(
                    SeriesCharacterLock(
                        name=f"Character {len(edited_chars) + 1}",
                        role="Supporting Character",
                        visual_description="Describe age, facial features, hair, and signature consistent wardrobe.",
                        portrait_prompt="",
                    )
                )
                bible.characters = edited_chars
                db.update_series_bible(picked_sid, bible.model_dump())
                st.rerun()
        with cast_act_3:
            if st.button("🗑️ Delete Series", use_container_width=True, key=f"series_delete_btn_{picked_sid}"):
                db.delete_series(picked_sid)
                st.session_state["_pending_series_select_id"] = "__NEW__"
                st.session_state["omni_series_id"] = ""
                st.toast(f"Deleted series '{bible.title}'.", icon="🗑️")
                st.rerun()

    # Episode Builder & Continuity Tracker
    past_eps = db.list_series_episodes(picked_sid)
    next_ep_default = (max((int(e.get("episode_number") or 0) for e in past_eps), default=0) + 1)
    planned_eps_cnt = int(getattr(bible, "target_episodes", 0) or 0)
    default_ser_fmt = str(getattr(bible, "video_format", "long_and_short") or "long_and_short")
    season_badge = (
        f" · Season Target: {len(past_eps)}/{planned_eps_cnt} Ep"
        if planned_eps_cnt > 0
        else f" · Open-Ended Series ({len(past_eps)} Ep created)"
    )
    fmt_badge = "📱 Shorts (9:16)" if default_ser_fmt == "short_only" else "📺 Long-Form + Shorts (16:9)"
    with st.container(border=True):
        st.markdown(f"#### 📺 Episode Builder · {bible.title}")
        st.caption(f"Default Format: **{fmt_badge}**{season_badge} — episodes stay connected automatically via cliffhanger continuity.")
        if past_eps:
            with st.expander(f"📚 Previously Created Episodes ({len(past_eps)})", expanded=False):
                for ep_r in past_eps:
                    ec1, ec2 = st.columns([3.0, 1.0])
                    with ec1:
                        st.markdown(f"**Ep {int(ep_r.get('episode_number') or 0):02d}:** {ep_r['topic']} · `{_friendly_project_status(ep_r.get('status') or '')}`")
                    with ec2:
                        if st.button("Load ➡️", use_container_width=True, key=f"series_load_ep_{ep_r['id']}"):
                            _load_project_into_session(ep_r["id"])
                            st.rerun()

        ep_fmt_map = {
            "long_and_short": "📺 Long-Form (16:9 + 3 Shorts)",
            "short_only": "📱 Vertical Short Only (9:16)",
        }
        ep_fmt_key = f"series_ep_fmt_{picked_sid}"
        if st.session_state.get(ep_fmt_key) not in ep_fmt_map:
            st.session_state[ep_fmt_key] = default_ser_fmt if default_ser_fmt in ep_fmt_map else "long_and_short"

        # Honor programmatic prefill from the To-Do Series Episodes Dropdown BEFORE instantiating widgets!
        _pend_ep_num = st.session_state.pop("_pending_series_ep_num", None)
        _pend_ep_topic = st.session_state.pop("_pending_series_ep_topic", None)
        if _pend_ep_num is not None:
            st.session_state[f"series_ep_num_{picked_sid}"] = max(1, int(_pend_ep_num))
        if _pend_ep_topic is not None:
            st.session_state[f"series_ep_topic_{picked_sid}"] = str(_pend_ep_topic)

        ep_c1, ep_c2, ep_c3, ep_c4 = st.columns([0.65, 1.95, 1.15, 0.9])
        with ep_c1:
            if f"series_ep_num_{picked_sid}" not in st.session_state:
                st.session_state[f"series_ep_num_{picked_sid}"] = next_ep_default
            ep_num_in = st.number_input(
                "Ep #:",
                min_value=1,
                max_value=999,
                step=1,
                key=f"series_ep_num_{picked_sid}",
            )
        with ep_c2:
            ep_topic_in = st.text_input(
                "Episode Premise / Title Concept:",
                placeholder="e.g., Bal Shri Krishna Outsmarts Putana, The Midnight Arms Deal...",
                key=f"series_ep_topic_{picked_sid}",
            )
        with ep_c3:
            ep_fmt_in = st.selectbox(
                "Episode Format:",
                options=list(ep_fmt_map.keys()),
                format_func=lambda k: ep_fmt_map.get(k, k),
                key=ep_fmt_key,
            )
            # Persist format toggle back onto Series Bible when changed cleanly
            if ep_fmt_in != default_ser_fmt:
                bible.video_format = ep_fmt_in  # type: ignore[assignment]
                db.update_series_bible(picked_sid, bible.model_dump())
        with ep_c4:
            if ep_fmt_in == "short_only":
                ep_short_sec = st.selectbox(
                    "Short Length:",
                    options=[30, 45, 60, 90],
                    index=1,
                    format_func=lambda s: f"{s}s Short",
                    key=f"series_ep_sh_dur_{picked_sid}",
                )
                ep_dur_in = round(float(ep_short_sec) / 60.0, 2)
            else:
                ep_dur_in = st.slider(
                    "Length (min):",
                    min_value=1.0,
                    max_value=10.0,
                    value=6.0,
                    step=0.5,
                    key=f"series_ep_dur_{picked_sid}",
                )

        ep_ctx_preview = build_series_episode_context(bible, int(ep_num_in))
        default_prev_cliff = ep_ctx_preview.get("previous_cliffhanger") or ep_ctx_preview.get("previous_episode_recap") or ""
        ep_prev_cliff_in = st.text_area(
            "⏮️ Previous Episode Cliffhanger / Recap (Auto-Loaded for Continuity):",
            value=default_prev_cliff,
            height=68,
            placeholder="Episode 1 premiere — leave blank or summarize opening conflict.",
            key=f"series_ep_prev_{picked_sid}_{int(ep_num_in)}",
        )

        if st.button("✨ Generate Episode Plan & Storyboard", type="primary", use_container_width=True, key=f"series_btn_gen_ep_{picked_sid}"):
            if not ep_topic_in.strip():
                st.warning("Enter an Episode Premise / Title Concept above first.")
            else:
                ser_ctx = build_series_episode_context(bible, int(ep_num_in))
                if ep_prev_cliff_in.strip():
                    ser_ctx["previous_cliffhanger"] = ep_prev_cliff_in.strip()
                    ser_ctx["previous_episode_recap"] = ep_prev_cliff_in.strip()

                st.session_state["omni_topic"] = ep_topic_in.strip()
                st.session_state["omni_niche"] = bible.sub_niche if bible.sub_niche in SUPPORTED_NICHES else SUPPORTED_NICHES[0]
                st.session_state["omni_language"] = bible.language_tone if bible.language_tone in SUPPORTED_LANGUAGES else SUPPORTED_LANGUAGES[0]
                st.session_state["omni_cinema_preset"] = bible.cinema_preset if bible.cinema_preset in CINEMA_STYLE_PRESETS else DEFAULT_CINEMA_PRESET
                st.session_state["omni_bgm_preset"] = bible.bgm_preset if bible.bgm_preset in BGM_SCORE_PRESETS else DEFAULT_BGM_PRESET
                st.session_state["omni_video_format"] = ep_fmt_in
                st.session_state["omni_target_minutes"] = float(ep_dur_in)
                st.session_state["omni_episode_number"] = int(ep_num_in)

                with st.status(f"🎞️ Scripting {bible.title} · Episode {int(ep_num_in):02d} ({'9:16 Short' if ep_fmt_in == 'short_only' else '16:9 Long-Form'})...", expanded=True) as ep_st:
                    st.write("🔍 Crafting curiosity cold-open hook, retention beats & cliffhanger with locked cast...")
                    try:
                        a1_ep = run_agent1_seo_and_storyboard(
                            topic=ep_topic_in.strip(),
                            niche=st.session_state["omni_niche"],
                            language_tone=st.session_state["omni_language"],
                            target_duration_minutes=float(ep_dur_in),
                            video_format=ep_fmt_in,
                            series_context=ser_ctx,
                            config=cfg,
                        )
                    except ModelUnavailableError as model_err:
                        _handle_local_llm_unavailable(
                            "produce",
                            {
                                "channel": str(st.session_state.get("omni_channel_title") or ""),
                                "topic": f"{bible.title} Ep {int(ep_num_in):02d}: {ep_topic_in.strip()}",
                                "minutes": float(ep_dur_in),
                                "video_format": ep_fmt_in,
                                "series_id": picked_sid,
                            },
                            model_err,
                            status_box=ep_st,
                        )
                    new_ep_pid = db.create_project(
                        ep_topic_in.strip(),
                        st.session_state["omni_niche"],
                        st.session_state["omni_language"],
                        float(ep_dur_in),
                        target_channel_id=st.session_state.get("omni_channel_id", ""),
                        target_channel_title=st.session_state.get("omni_channel_title", ""),
                        target_playlist_id=st.session_state.get("omni_playlist_id", "NONE"),
                        target_playlist_title=st.session_state.get("omni_playlist_title", "(No Playlist)"),
                        series_id=picked_sid,
                        episode_number=int(ep_num_in),
                    )
                    db.update_project_stage(
                        new_ep_pid,
                        current_step=1,
                        status="step1_ready",
                        agent1_data=a1_ep.model_dump(),
                        series_id=picked_sid,
                        episode_number=int(ep_num_in),
                    )
                    record_episode_continuity(db, picked_sid, int(ep_num_in), new_ep_pid, a1_ep)
                    st.session_state["omni_project_id"] = new_ep_pid
                    st.session_state["agent1_output"] = a1_ep.model_dump()
                    _clear_step1_widget_keys()
                    st.session_state["agent2_output"] = None
                    st.session_state["agent3_output"] = None
                    st.session_state["agent4_output"] = None
                    ep_st.update(label=f"✅ Episode {int(ep_num_in):02d} Storyboard Ready!", state="complete", expanded=False)
                st.rerun()


def _fmt_compact_stat(val: Any) -> str:
    try:
        n = int(val or 0)
    except Exception:
        return "0"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 10_000:
        return f"{n / 1_000:.1f}K"
    return f"{n:,}"


def _fmt_short_date(iso_str: str) -> str:
    raw = str(iso_str or "").strip()
    if len(raw) >= 10:
        try:
            dt = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return dt.strftime("%b %d, %Y")
        except Exception:
            return raw[:10]
    return "—"


def _render_channel_published_studio_archive(
    sel_cid: str,
    sel_title: str,
    *,
    key_prefix: str = "ch_pub_arch",
    expanded: bool = True,
) -> None:
    """Shows Published Studio Projects scoped strictly to this channel (kept out of the left sidebar)."""
    bp = match_blueprint_for_channel(sel_cid, sel_title) or {}
    alias_ids: List[str] = []
    if bp.get("channel_id"):
        alias_ids.append(str(bp["channel_id"]))
    if bp.get("blueprint_key") == "core_arc":
        alias_ids.append("studio_core_arc")
    elif bp.get("blueprint_key") == "macrocurve":
        alias_ids.append("studio_trading_titans")

    pub_projs = db.list_published_projects_for_channel(
        sel_cid,
        channel_title=sel_title,
        alias_ids=alias_ids,
        limit=50,
    )
    if not pub_projs:
        return

    _ch_meta_dest = db.get_meta_destination_for_youtube_channel(sel_cid)
    with st.expander(
        f"📚 Published Studio Projects — {sel_title} ({len(pub_projs)}) · Open anytime for Dubs, Detail Shorts or FB/IG",
        expanded=expanded,
    ):
        for idx_pp, pp in enumerate(pub_projs):
            pid_pp = pp["id"]
            is_ag_pp = db.get_setting(f"project_origin_{pid_pp}", "") == "antigravity_v2"
            is_sh_pp = pp.get("video_format") == "short_only"
            fmt_ico_pp = "✨📱" if (is_ag_pp and is_sh_pp) else ("✨🎬" if is_ag_pp else ("📱" if is_sh_pp else "🎬"))
            long_u = str(pp.get("published_long_url") or "").strip()
            sh_urls = list(pp.get("published_short_urls") or [])
            meta_recs = list(pp.get("meta_publish_records") or [])
            pub_date = _fmt_short_date(pp.get("updated_at", ""))

            with st.container(border=True):
                pc1, pc2, pc3 = st.columns([2.4, 0.95, 0.7])
                with pc1:
                    st.markdown(f"**{fmt_ico_pp} {pp['topic']}**")
                    badges: List[str] = [f"📅 {pub_date}"]
                    if long_u and "/shorts/" not in long_u:
                        badges.append(f"[📺 Full Video]({long_u})")
                    if sh_urls:
                        sh_links = " · ".join(
                            f"[📱 Short #{i_s}]({su['url']})" for i_s, su in enumerate(sh_urls[:4], start=1)
                        )
                        badges.append(sh_links)
                    elif long_u and "/shorts/" in long_u:
                        badges.append(f"[📱 Short]({long_u})")
                    if meta_recs:
                        fb_ok = any(m.get("platform") == "facebook" and m.get("status") != "failed" for m in meta_recs)
                        ig_ok = any(m.get("platform") == "instagram" and m.get("status") != "failed" for m in meta_recs)
                        if fb_ok:
                            badges.append("📘 FB ✅")
                        if ig_ok:
                            badges.append("📸 IG ✅")
                        if not fb_ok and not ig_ok and _ch_meta_dest:
                            badges.append("📘📸 Meta Pending")
                    elif _ch_meta_dest:
                        badges.append("📘📸 Meta Pending")
                    st.caption("  ·  ".join(badges))
                with pc2:
                    if st.button(
                        "📂 Open in Studio",
                        use_container_width=True,
                        key=f"{key_prefix}_open_{sel_cid}_{pid_pp}_{idx_pp}",
                    ):
                        with st.status(f"Opening '{pp['topic'][:30]}'...", expanded=False):
                            _load_project_into_session(pid_pp)
                        st.rerun()
                with pc3:
                    if st.button(
                        "📘📸 Meta",
                        use_container_width=True,
                        key=f"{key_prefix}_meta_{sel_cid}_{pid_pp}_{idx_pp}",
                        help="Open directly at Step 05 · Upload to Meta (Facebook & Instagram)",
                    ):
                        with st.status(f"Opening '{pp['topic'][:30]}' at Meta...", expanded=False):
                            _load_project_into_session(pid_pp, target_step=5)
                        st.rerun()


def _render_channel_stats_tab(
    sel_cid: str,
    sel_title: str,
    auth_ok: bool,
    all_channels: List[Dict[str, Any]],
) -> None:
    """Live YouTube Channel Statistics & Uploaded Videos Library (Longs + Shorts) inside Step 0."""
    _render_channel_published_studio_archive(sel_cid, sel_title, key_prefix="stats_pub", expanded=True)

    if not auth_ok:
        st.warning(
            f"⚠️ **{sel_title}** needs an active YouTube sign-in to load live channel statistics and videos. "
            f"Open **➕ Connect or Manage YouTube Channels** above to reconnect."
        )
        return

    cache_map: Dict[str, Dict[str, Any]] = st.session_state.setdefault("ch_stats_cache", {})
    limit_col, ref_col = st.columns([1.4, 0.8])
    with limit_col:
        max_vids_pick = st.selectbox(
            "🎞️ Videos to Load:",
            options=[25, 50, 100],
            index=1,
            format_func=lambda n: f"Latest {n} Uploads (Longs + Shorts)",
            key=f"ch_stats_limit_{sel_cid}",
        )
    cache_key = f"{sel_cid}:{int(max_vids_pick)}"
    with ref_col:
        st.markdown("<div style='height:26px'></div>", unsafe_allow_html=True)
        btn_refresh_stats = st.button(
            "🔄 Refresh Live Stats" if cache_key in cache_map else "📊 Load Live Stats",
            use_container_width=True,
            key=f"ch_stats_refresh_{sel_cid}",
        )

    if btn_refresh_stats:
        with st.spinner(f"Fetching live YouTube statistics & videos for {sel_title}..."):
            cache_map[cache_key] = fetch_youtube_channel_dashboard(
                cfg,
                db,
                channel_id=sel_cid,
                max_videos=int(max_vids_pick),
            )

    if cache_key not in cache_map:
        st.info(
            "Click **📊 Load Live Stats** above to fetch live YouTube subscriber counts, views, and recent uploads "
            "(loaded on demand so Studio unlocks instantly)."
        )
        return

    dash = cache_map.get(cache_key) or {}
    if not dash.get("ok"):
        st.error(dash.get("error") or "Could not load channel statistics from YouTube.")
        return

    ch = dash.get("channel") or {}
    summ = dash.get("summary") or {}
    videos: List[Dict[str, Any]] = list(dash.get("videos") or [])

    # 1. Channel Identity Header Card
    with st.container(border=True):
        hc1, hc2, hc3 = st.columns([0.45, 2.2, 1.35])
        with hc1:
            if ch.get("avatar_url"):
                st.image(ch["avatar_url"], width=76)
            else:
                st.markdown("### 📺")
        with hc2:
            handle_txt = ch.get("custom_url") or ch.get("channel_id") or ""
            ctry_txt = f" · 🌍 {ch['country']}" if ch.get("country") else ""
            joined_txt = f" · Joined {_fmt_short_date(ch.get('published_at', ''))}" if ch.get("published_at") else ""
            st.markdown(f"### {ch.get('title') or sel_title}")
            st.caption(f"**{handle_txt}**{ctry_txt}{joined_txt}")
            if dash.get("fetched_at"):
                st.caption(f"Live via YouTube Data API v3 · Last synced `{dash['fetched_at'][:19].replace('T', ' ')} UTC`")
        with hc3:
            st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
            l_col1, l_col2 = st.columns(2)
            with l_col1:
                if ch.get("channel_url"):
                    st.link_button("🌐 Channel", ch["channel_url"], use_container_width=True)
            with l_col2:
                if ch.get("studio_url"):
                    st.link_button("🎬 Studio", ch["studio_url"], use_container_width=True)

    # 2. Live Channel KPI Cards
    k1, k2, k3, k4, k5 = st.columns(5)
    sub_lbl = "Hidden" if ch.get("hidden_subscriber_count") else _fmt_compact_stat(ch.get("subscriber_count", 0))
    k1.metric("👥 Subscribers", sub_lbl)
    k2.metric("👁️ Total Views", _fmt_compact_stat(ch.get("view_count", 0)))
    k3.metric(
        "🎬 Total Videos",
        f"{int(ch.get('video_count', 0)):,}",
        delta=f"{summ.get('long_count', 0)} Long · {summ.get('shorts_count', 0)} Short" if videos else None,
        delta_color="off",
    )
    k4.metric("📈 Avg Views / Video", _fmt_compact_stat(summ.get("avg_views_per_video", 0)))
    k5.metric(
        "⚡ Recent Engagement",
        f"{float(summ.get('avg_engagement_pct', 0.0)):.2f}%",
        delta=f"👍 {_fmt_compact_stat(summ.get('recent_likes_sum', 0))} · 💬 {_fmt_compact_stat(summ.get('recent_comments_sum', 0))}" if videos else None,
        delta_color="off",
    )

    # 3. Optional Multi-Channel Side-by-Side Comparison (when 2+ channels are connected)
    if len(all_channels) >= 2:
        with st.expander(f"🌐 Compare All Connected Channels ({len(all_channels)} channels)", expanded=False):
            ov_cache = st.session_state.get("ch_overview_cache")
            if st.button("🔄 Load / Refresh All-Channel Comparison", key=f"ch_stats_cmp_btn_{sel_cid}"):
                with st.spinner("Loading live stats for all connected channels..."):
                    ov_cache = fetch_all_channels_overview(cfg, db)
                    st.session_state["ch_overview_cache"] = ov_cache
            if ov_cache:
                st.dataframe(
                    [
                        {
                            "Channel": r["title"],
                            "Handle": r["custom_url"] or r["channel_id"],
                            "Subscribers": int(r["subscribers"]),
                            "Total Views": int(r["views"]),
                            "Videos": int(r["videos"]),
                            "Avg Views/Video": int(r["avg_views"]),
                            "Status": "✅ Active" if r["auth_ok"] else "⚠️ Reconnect",
                        }
                        for r in ov_cache
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption("Click **🔄 Load / Refresh All-Channel Comparison** to compare Subscribers, Views & Videos across all connected channels side-by-side.")

    if not videos:
        st.info(
            "📭 No uploaded videos found on this channel yet. Once you publish your first Long Video or Short in **Step 4**, "
            "it will appear right here with live views, likes, comments & thumbnails!"
        )
        return

    # 4. Views Performance Chart + Top Performing Video Spotlight
    chart_col, top_col = st.columns([1.55, 1.0])
    with chart_col:
        with st.container(border=True):
            ch_hdr1, ch_hdr2 = st.columns([1.4, 0.9])
            with ch_hdr1:
                st.markdown("**📊 Recent Uploads Performance (Latest 15)**")
            with ch_hdr2:
                chart_metric = st.selectbox(
                    "Metric:",
                    options=["views", "likes", "comments"],
                    index=0,
                    format_func=lambda m: {"views": "👁️ Views", "likes": "👍 Likes", "comments": "💬 Comments"}[m],
                    label_visibility="collapsed",
                    key=f"ch_stats_chart_metric_{sel_cid}",
                )
            chart_slice = list(reversed(videos[:15]))
            chart_rows: Dict[str, int] = {}
            for idx_c, v in enumerate(chart_slice, start=1):
                short_t = (v["title"][:22] + "…") if len(v["title"]) > 23 else v["title"]
                lbl_c = f"{idx_c:02d}. {short_t}"
                chart_rows[lbl_c] = int(v.get(chart_metric, 0))
            st.bar_chart(chart_rows, height=235)

    with top_col:
        top_v = summ.get("top_video")
        if top_v:
            with st.container(border=True):
                st.markdown("**🏆 Top Performing Video**")
                if top_v.get("thumbnail_url"):
                    st.image(top_v["thumbnail_url"], use_container_width=True)
                st.markdown(f"**{top_v['title']}**")
                fmt_tag = "📱 Short" if top_v.get("is_short") else "📺 Long"
                st.caption(
                    f"{fmt_tag} · ⏱️ {top_v.get('duration_label', '0:00')} · 📅 {_fmt_short_date(top_v.get('published_at', ''))}\n\n"
                    f"👁️ **{int(top_v.get('views', 0)):,}** views · 👍 **{int(top_v.get('likes', 0)):,}** · "
                    f"💬 **{int(top_v.get('comments', 0)):,}** · ⚡ **{float(top_v.get('engagement_pct', 0.0)):.1f}%**"
                )
                tl1, tl2 = st.columns(2)
                with tl1:
                    st.link_button("▶️ Watch", top_v["watch_url"], use_container_width=True)
                with tl2:
                    st.link_button("🛠️ Studio", top_v["studio_url"], use_container_width=True)

    # 5. Interactive Uploaded Videos Gallery & Stats Table
    st.markdown(f"#### 🎞️ Uploaded Videos ({len(videos)} loaded)")
    f1, f2, f3, f4 = st.columns(4)
    with f1:
        fmt_filter = st.selectbox(
            "Format:",
            options=["all", "long", "short"],
            index=0,
            format_func=lambda x: {"all": "🎬 All Formats", "long": "📺 Long Videos", "short": "📱 Shorts"}[x],
            key=f"ch_vid_fmt_{sel_cid}",
        )
    with f2:
        priv_filter = st.selectbox(
            "Visibility:",
            options=["all", "public", "unlisted", "private"],
            index=0,
            format_func=lambda x: {"all": "🌐 All Visibility", "public": "🌍 Public", "unlisted": "🔗 Unlisted", "private": "🔒 Private"}[x],
            key=f"ch_vid_priv_{sel_cid}",
        )
    with f3:
        sort_by = st.selectbox(
            "Sort By:",
            options=["newest", "views", "likes", "comments"],
            index=0,
            format_func=lambda x: {
                "newest": "🕒 Newest First",
                "views": "👁️ Most Viewed",
                "likes": "👍 Most Liked",
                "comments": "💬 Most Commented",
            }[x],
            key=f"ch_vid_sort_{sel_cid}",
        )
    with f4:
        view_mode = st.selectbox(
            "Display:",
            options=["cards", "table"],
            index=0,
            format_func=lambda x: "🖼️ Video Cards" if x == "cards" else "📋 Stats Table",
            key=f"ch_vid_view_{sel_cid}",
        )

    search_q = st.text_input(
        "🔍 Search channel videos by title:",
        placeholder="Filter videos by keyword...",
        key=f"ch_vid_search_{sel_cid}",
    ).strip().lower()

    filtered = list(videos)
    if fmt_filter == "long":
        filtered = [v for v in filtered if not v.get("is_short")]
    elif fmt_filter == "short":
        filtered = [v for v in filtered if v.get("is_short")]
    if priv_filter != "all":
        filtered = [v for v in filtered if v.get("privacy") == priv_filter]
    if search_q:
        filtered = [v for v in filtered if search_q in str(v.get("title", "")).lower()]

    if sort_by == "views":
        filtered.sort(key=lambda v: int(v.get("views", 0)), reverse=True)
    elif sort_by == "likes":
        filtered.sort(key=lambda v: int(v.get("likes", 0)), reverse=True)
    elif sort_by == "comments":
        filtered.sort(key=lambda v: int(v.get("comments", 0)), reverse=True)
    else:
        filtered.sort(key=lambda v: str(v.get("published_at", "")), reverse=True)

    st.caption(f"Showing **{len(filtered)}** of **{len(videos)}** videos")
    if not filtered:
        st.info("No videos match the current filter.")
        return

    if view_mode == "table":
        table_rows = [
            {
                "Title": v["title"],
                "Type": "📱 Short" if v.get("is_short") else "📺 Long",
                "Visibility": str(v.get("privacy", "")).title(),
                "Published": _fmt_short_date(v.get("published_at", "")),
                "Duration": v.get("duration_label", "0:00"),
                "Views": int(v.get("views", 0)),
                "Likes": int(v.get("likes", 0)),
                "Comments": int(v.get("comments", 0)),
                "Eng %": float(v.get("engagement_pct", 0.0)),
                "Watch": v.get("watch_url", ""),
                "Studio": v.get("studio_url", ""),
            }
            for v in filtered
        ]
        st.dataframe(
            table_rows,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Watch": st.column_config.LinkColumn("Watch", display_text="▶️ Open"),
                "Studio": st.column_config.LinkColumn("Studio", display_text="🛠️ Edit"),
                "Eng %": st.column_config.NumberColumn("Eng %", format="%.2f%%"),
            },
        )
    else:
        priv_badge_map = {"public": "🌍 Public", "unlisted": "🔗 Unlisted", "private": "🔒 Private"}
        for row_start in range(0, len(filtered), 3):
            row_items = filtered[row_start : row_start + 3]
            cols = st.columns(3)
            for col_idx, v in enumerate(row_items):
                with cols[col_idx]:
                    with st.container(border=True):
                        if v.get("thumbnail_url"):
                            st.image(v["thumbnail_url"], use_container_width=True)
                        fmt_b = "📱 Short" if v.get("is_short") else "📺 Long"
                        priv_b = priv_badge_map.get(v.get("privacy", ""), str(v.get("privacy", "")).title())
                        st.caption(f"{fmt_b} · {priv_b} · ⏱️ {v.get('duration_label', '0:00')} · {_fmt_short_date(v.get('published_at', ''))}")
                        disp_title = v["title"] if len(v["title"]) <= 68 else (v["title"][:65].rstrip() + "...")
                        st.markdown(f"**{disp_title}**")
                        st.caption(
                            f"👁️ **{int(v.get('views', 0)):,}** · 👍 **{int(v.get('likes', 0)):,}** · "
                            f"💬 **{int(v.get('comments', 0)):,}** · ⚡ {float(v.get('engagement_pct', 0.0)):.1f}%"
                        )
                        b1, b2 = st.columns(2)
                        with b1:
                            st.link_button("▶️ Watch", v["watch_url"], use_container_width=True)
                        with b2:
                            st.link_button("🛠️ Studio", v["studio_url"], use_container_width=True)


def _render_channel_branding_tab(sel_cid: str, sel_title: str, auth_ok: bool) -> None:
    """Channel Branding Studio: AI-powered Brand Kit, 800x800 Avatar, 2560x1440 Banner, Niche, Bio & Keywords."""
    brand_dir = Path(getattr(db, "db_path", Path("storage/omni_studio.db"))).parent / "channel_branding" / sanitize_slug(sel_cid, 32)
    brand_dir.mkdir(parents=True, exist_ok=True)

    # Apply any generated/pulled widget values cleanly BEFORE widgets render on rerun
    pending_key = f"_ch_brand_pending_{sel_cid}"
    pending_vals = st.session_state.pop(pending_key, None)
    if isinstance(pending_vals, dict):
        for k_w, v_w in pending_vals.items():
            st.session_state[k_w] = v_w

    prof = db.get_channel_profile(sel_cid) or {}
    bp_brand = match_blueprint_for_channel(sel_cid, sel_title) or {}
    sug_name_b = (prof.get("suggested_name") or bp_brand.get("suggested_name") or "").strip()
    sug_handle_b = (prof.get("suggested_handle") or bp_brand.get("suggested_handle") or "").strip()
    ref_chs_b = (prof.get("reference_channels") or bp_brand.get("reference_channels") or "").strip()
    if sug_name_b:
        alt_list = bp_brand.get("alt_names") or []
        alt_txt = f" · Alternatives: `{'` / `'.join(alt_list)}`" if alt_list else ""
        rpm_txt = f" · 🎯 {bp_brand.get('rpm_range')}" if bp_brand.get("rpm_range") else ""
        reason_txt = bp_brand.get("rename_reason") or ""
        already_renamed = sel_title.strip().lower() == sug_name_b.strip().lower()
        with st.container(border=True):
            rc_1, rc_2 = st.columns([2.2, 1.0])
            with rc_1:
                if already_renamed:
                    st.markdown(f"#### ✅ Active US Brand Identity: **{sel_title}** (`{sug_handle_b}`){rpm_txt}")
                    st.caption(f"Reference Benchmarks: **{ref_chs_b or 'Top US Creators'}**")
                else:
                    st.markdown(f"#### 🏷️ Recommended Brand Upgrade: **{sug_name_b}** (`{sug_handle_b}`){rpm_txt}")
                    st.caption(f"Reference Benchmarks: **{ref_chs_b or 'Top US Creators'}**{alt_txt}")
                    if reason_txt:
                        st.markdown(f"<small>{reason_txt}</small>", unsafe_allow_html=True)
            with rc_2:
                studio_cust_url = (
                    f"https://studio.youtube.com/channel/{sel_cid}/editing/profile"
                    if sel_cid.startswith("UC")
                    else "https://studio.youtube.com"
                )
                st.markdown("<div style='height:8px;'></div>", unsafe_allow_html=True)
                st.link_button(
                    "🌐 Open YouTube Studio Branding" if already_renamed else "✏️ Rename Name & Handle in YouTube Studio",
                    url=studio_cust_url,
                    use_container_width=True,
                )

    niche_opts = list(SUPPORTED_NICHES)
    cur_niche_val = prof.get("default_niche") or st.session_state.get("omni_niche", niche_opts[0])
    if cur_niche_val not in niche_opts:
        cur_niche_val = niche_opts[0]
    cur_lang_val = prof.get("default_language") or infer_default_channel_language(sel_title, cur_niche_val)
    if cur_lang_val not in SUPPORTED_LANGUAGES:
        cur_lang_val = SUPPORTED_LANGUAGES[0]
    bgm_opts_ch = list(BGM_SCORE_PRESETS.keys())
    cur_bgm_val = prof.get("default_bgm_preset") or bp_brand.get("default_bgm_preset") or DEFAULT_BGM_PRESET
    if cur_bgm_val not in bgm_opts_ch:
        cur_bgm_val = DEFAULT_BGM_PRESET
    sfx_opts_ch = list(SFX_AUDIO_PROFILES.keys())
    cur_sfx_val = prof.get("default_sfx_profile") or bp_brand.get("default_sfx_profile") or "auto"
    if cur_sfx_val not in sfx_opts_ch:
        cur_sfx_val = "auto"
    raw_saved_dubs = prof.get("default_dub_languages") or ""
    saved_dub_codes: List[str] = []
    if isinstance(raw_saved_dubs, str) and raw_saved_dubs.strip():
        try:
            parsed_d = json.loads(raw_saved_dubs)
            if isinstance(parsed_d, list):
                saved_dub_codes = [str(c) for c in parsed_d if str(c) in GLOBAL_DUB_LANGUAGES]
        except Exception:
            saved_dub_codes = []
    st.session_state.setdefault(f"ch_niche_in_{sel_cid}", cur_niche_val)
    st.session_state.setdefault(f"ch_lang_in_{sel_cid}", cur_lang_val)
    st.session_state.setdefault(f"ch_bgm_in_{sel_cid}", cur_bgm_val)
    st.session_state.setdefault(f"ch_sfx_in_{sel_cid}", cur_sfx_val)
    st.session_state.setdefault(f"ch_dubs_in_{sel_cid}", saved_dub_codes)
    st.session_state.setdefault(f"ch_ctry_in_{sel_cid}", prof.get("country") or bp_brand.get("country") or "IN")
    st.session_state.setdefault(f"ch_desc_in_{sel_cid}", prof.get("description") or "")
    st.session_state.setdefault(f"ch_kw_in_{sel_cid}", prof.get("keywords") or "")
    saved_pic_p = Path(prof["profile_pic_path"]) if prof.get("profile_pic_path") else (brand_dir / "profile_pic.png")
    saved_ban_p = Path(prof["banner_path"]) if prof.get("banner_path") else (brand_dir / "banner_2560x1440.png")

    # Creator Avatar / Likeness control bar (applies to Full Brand Kit, Profile Pic & Banner)
    studio_av_refs = cfg.likeness_reference_paths
    with st.container(border=True):
        av_bar1, av_bar2, av_bar3 = st.columns([1.45, 1.05, 0.55])
        with av_bar1:
            use_ch_avatar = st.checkbox(
                "🧍 Use My Avatar / Photo in Generated Profile Pic & Banner",
                value=False,
                disabled=not bool(studio_av_refs),
                help="Feeds your studio photo into Nano Banana 3 (`gemini-nano-banana-3` → Pro) so generated channel art preserves your real likeness.",
                key=f"ch_use_avatar_{sel_cid}",
            )
            if not studio_av_refs:
                st.caption("Upload a studio photo below to enable creator avatar likeness.")
        with av_bar2:
            av_style_ch = st.selectbox(
                "Avatar Render Style:",
                options=["photoreal", "3d_stylized"],
                index=0,
                format_func=lambda v: "📸 Photoreal Studio Portrait" if v == "photoreal" else "🧊 3D Stylized Character Avatar",
                disabled=not use_ch_avatar,
                label_visibility="collapsed",
                key=f"ch_avatar_style_{sel_cid}",
            )
        with av_bar3:
            if studio_av_refs:
                st.image(str(studio_av_refs[0]), width=58)
        with st.expander("📷 Upload / Update My Avatar Photo (used across Profile Pic, Banner & Scene Images)", expanded=False):
            up_av_ref = st.file_uploader(
                "Upload Creator Reference Photo (.png / .jpg):",
                type=["png", "jpg", "jpeg", "webp"],
                key=f"ch_avatar_ref_up_{sel_cid}",
            )
            if up_av_ref is not None:
                (cfg.likeness_dir / "image_13.png").write_bytes(up_av_ref.getvalue())
                st.success("✅ Updated your creator avatar reference photo!")
                st.rerun()

    active_avatar_refs = studio_av_refs[:2] if (use_ch_avatar and studio_av_refs) else []

    sync_c1, sync_c2, sync_c3 = st.columns([1.4, 1.0, 1.0])
    with sync_c1:
        st.markdown(f"**Branding & SEO for {sel_title}** (`{sel_cid}`)")
        st.caption("Frontier Copy: `gemini-4-neon (xhigh · zero fallback)` · Visuals: `Flow 0-Cr Nano Banana 2K`")
    with sync_c2:
        if st.button(
            "✨ Auto-Generate Full Brand Kit",
            type="primary",
            use_container_width=True,
            key=f"ch_brand_gen_all_{sel_cid}",
        ):
            cur_n = st.session_state.get(f"ch_niche_in_{sel_cid}") or prof.get("default_niche", "")
            cur_d = st.session_state.get(f"ch_desc_in_{sel_cid}") or prof.get("description", "")
            cur_k = st.session_state.get(f"ch_kw_in_{sel_cid}") or prof.get("keywords", "")
            cur_c = st.session_state.get(f"ch_ctry_in_{sel_cid}") or prof.get("country", "IN")
            mcp_u_ch = st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL)
            mcp_ok_ch = bool((probe_flow_mcp(mcp_u_ch, fetch_status=False) or {}).get("reachable"))
            with st.spinner("Generating Niche, Bio, SEO Keywords, Avatar & Banner using Selected Frontier Model + Flow 2K..."):
                try:
                    pack = generate_channel_branding_copy(
                        sel_title,
                        niche=cur_n,
                        current_description=cur_d,
                        current_keywords=cur_k,
                        country=cur_c,
                        weekly_long_goal=int(prof.get("weekly_long_goal") or 1),
                        weekly_shorts_goal=int(prof.get("weekly_shorts_goal") or 10),
                        section="all",
                        include_creator_avatar=bool(use_ch_avatar and active_avatar_refs),
                        avatar_style=av_style_ch,
                        config=cfg,
                    )
                except ModelUnavailableError as model_err:
                    _handle_local_llm_unavailable("branding", {"channel": sel_title}, model_err)
                raw_pic, eng_pic = _call_ai_image_generation(
                    prompt=pack["profile_pic_prompt"],
                    reference_paths=active_avatar_refs,
                    config=cfg,
                    nano_banana_tier="highest",
                    flow_mcp_url=mcp_u_ch,
                    prefer_flow_local=mcp_ok_ch and not bool(active_avatar_refs),
                    aspect_ratio="1:1",
                )
                if raw_pic:
                    from PIL import Image as _PILPic, ImageOps as _PILOps
                    import io as _io_pic

                    with _PILPic.open(_io_pic.BytesIO(raw_pic)) as im_p:
                        _PILOps.fit(im_p.convert("RGB"), (800, 800), method=_PILPic.Resampling.LANCZOS).save(saved_pic_p, format="PNG")
                raw_ban, eng_ban = _call_ai_image_generation(
                    prompt=pack["banner_prompt"],
                    reference_paths=active_avatar_refs,
                    config=cfg,
                    nano_banana_tier="highest",
                    flow_mcp_url=mcp_u_ch,
                    prefer_flow_local=mcp_ok_ch and not bool(active_avatar_refs),
                    aspect_ratio="16:9",
                )
                if raw_ban:
                    from PIL import Image as _PILBan, ImageOps as _PILBanOps
                    import io as _io_ban

                    with _PILBan.open(_io_ban.BytesIO(raw_ban)) as im_b:
                        _PILBanOps.fit(im_b.convert("RGB"), (2560, 1440), method=_PILBan.Resampling.LANCZOS).save(saved_ban_p, format="PNG")

                db.upsert_channel_profile(
                    sel_cid,
                    channel_title=sel_title,
                    default_niche=pack["recommended_niche"],
                    description=pack["description"],
                    keywords=pack["keywords"],
                    country=cur_c or "IN",
                    profile_pic_path=str(saved_pic_p) if _safe_file_size(saved_pic_p) > 512 else prof.get("profile_pic_path", ""),
                    banner_path=str(saved_ban_p) if _safe_file_size(saved_ban_p) > 512 else prof.get("banner_path", ""),
                )
                st.session_state[pending_key] = {
                    f"ch_niche_in_{sel_cid}": pack["recommended_niche"],
                    f"ch_desc_in_{sel_cid}": pack["description"],
                    f"ch_kw_in_{sel_cid}": pack["keywords"],
                }
            vis_note = " + Avatar/Banner" if (raw_pic or raw_ban) else " (Text/SEO ready)"
            st.toast(f"Generated Brand Kit via {pack.get('model_used', 'gemini-4-neon (xhigh)')}{vis_note}!", icon="✨")
            st.rerun()
    with sync_c3:
        if st.button(
            "🔄 Load from YouTube",
            use_container_width=True,
            disabled=not auth_ok,
            key=f"ch_brand_pull_{sel_cid}",
        ):
            live_b, b_msg = fetch_youtube_channel_branding(cfg, db, channel_id=sel_cid)
            if live_b:
                new_desc = live_b.get("description") or prof.get("description", "")
                new_kw = live_b.get("keywords") or prof.get("keywords", "")
                new_ctry = live_b.get("country") or prof.get("country", "IN")
                db.upsert_channel_profile(
                    sel_cid,
                    channel_title=live_b.get("channel_title") or sel_title,
                    description=new_desc,
                    keywords=new_kw,
                    country=new_ctry,
                )
                st.session_state[pending_key] = {
                    f"ch_desc_in_{sel_cid}": new_desc,
                    f"ch_kw_in_{sel_cid}": new_kw,
                    f"ch_ctry_in_{sel_cid}": new_ctry,
                }
                st.success(b_msg)
                st.rerun()
            else:
                st.warning(b_msg)

    vis_c1, vis_c2 = st.columns([1.0, 1.4])

    with vis_c1:
        st.markdown("**🪪 Channel Profile Picture (800×800)**")
        up_pic = st.file_uploader(
            "Upload Profile Pic (.png / .jpg):",
            type=["png", "jpg", "jpeg", "webp"],
            key=f"ch_pic_up_{sel_cid}",
        )
        if up_pic is not None:
            saved_pic_p.write_bytes(up_pic.getvalue())
            db.upsert_channel_profile(sel_cid, channel_title=sel_title, profile_pic_path=str(saved_pic_p))
            st.success("✅ Saved profile picture locally!")
        pic_tweak = st.text_input(
            "Profile Pic Creative Tweak (optional):",
            placeholder="e.g., golden hourglass emblem + dark royal glow",
            label_visibility="collapsed",
            key=f"ch_pic_tweak_{sel_cid}",
        )
        pic_b1, pic_b2 = st.columns(2)
        with pic_b1:
            if st.button(
                "🍌 Generate 800×800 Pic",
                use_container_width=True,
                key=f"ch_pic_gen_nb_{sel_cid}",
            ):
                pic_niche = st.session_state.get(f"ch_niche_in_{sel_cid}") or prof.get("default_niche") or st.session_state.get("omni_niche", "Stories & Mysteries")
                pic_desc_hint = st.session_state.get(f"ch_desc_in_{sel_cid}") or prof.get("description") or sel_title
                mcp_u_ch = st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL)
                mcp_ok_ch = bool((probe_flow_mcp(mcp_u_ch, fetch_status=False) or {}).get("reachable"))
                try:
                    pack_pic = generate_channel_branding_copy(
                        sel_title,
                        niche=pic_niche,
                        current_description=pic_desc_hint,
                        section="profile_pic",
                        include_creator_avatar=bool(use_ch_avatar and active_avatar_refs),
                        avatar_style=av_style_ch,
                        custom_tweak=pic_tweak,
                        config=cfg,
                    )
                except ModelUnavailableError as model_err:
                    _handle_local_llm_unavailable("branding", {"channel": sel_title}, model_err)
                with st.spinner("Generating 800×800 avatar with highest Nano Banana tier (`3 → Pro → 2.1`)..."):
                    raw_p, eng_p = _call_ai_image_generation(
                        prompt=pack_pic["profile_pic_prompt"],
                        reference_paths=active_avatar_refs,
                        config=cfg,
                        nano_banana_tier="highest",
                        flow_mcp_url=mcp_u_ch,
                        prefer_flow_local=mcp_ok_ch and not bool(active_avatar_refs),
                        aspect_ratio="1:1",
                    )
                if raw_p:
                    from PIL import Image as _PILPic, ImageOps as _PILOps
                    import io as _io_pic

                    with _PILPic.open(_io_pic.BytesIO(raw_p)) as im_p:
                        _PILOps.fit(im_p.convert("RGB"), (800, 800), method=_PILPic.Resampling.LANCZOS).save(saved_pic_p, format="PNG")
                    db.upsert_channel_profile(sel_cid, channel_title=sel_title, profile_pic_path=str(saved_pic_p))
                    st.toast(f"Generated 800×800 Profile Pic via {eng_p}!", icon="🪪")
                    st.rerun()
                else:
                    st.warning("Could not reach Nano Banana AI image endpoint — upload an avatar above instead.")
        with pic_b2:
            if st.button(
                "💾 Update Pic Locally",
                use_container_width=True,
                disabled=_safe_file_size(saved_pic_p) <= 512,
                key=f"ch_pic_upd_{sel_cid}",
            ):
                db.upsert_channel_profile(sel_cid, channel_title=sel_title, profile_pic_path=str(saved_pic_p))
                st.success("✅ Profile pic updated locally! Use the Studio link below to set it on YouTube (Google restricts API avatar pushes).")
        if _safe_file_size(saved_pic_p) > 512:
            st.image(str(saved_pic_p), width=160)
            st.download_button(
                "⬇️ Download Avatar (.png)",
                data=saved_pic_p.read_bytes(),
                file_name=saved_pic_p.name,
                mime="image/png",
                key=f"ch_pic_dl_{sel_cid}",
            )
        st.caption(
            f"[Upload Profile Pic in YouTube Studio ↗](https://studio.youtube.com/channel/{sel_cid}/editing/images) "
            "(Google's API supports Banner, Bio & Keywords pushes directly, while YouTube restricts avatar changes to Studio UI)."
        )

    with vis_c2:
        st.markdown("**🖼️ Channel Banner Art (2560×1440)**")
        up_ban = st.file_uploader(
            "Upload Channel Banner (.png / .jpg):",
            type=["png", "jpg", "jpeg", "webp"],
            key=f"ch_ban_up_{sel_cid}",
        )
        if up_ban is not None:
            saved_ban_p.write_bytes(up_ban.getvalue())
            db.upsert_channel_profile(sel_cid, channel_title=sel_title, banner_path=str(saved_ban_p))
            st.success("✅ Saved channel banner locally!")

        ban_tweak = st.text_input(
            "Banner Creative Tweak (optional):",
            placeholder="e.g., epic ancient ruins & warm cinematic rim light",
            label_visibility="collapsed",
            key=f"ch_ban_tweak_{sel_cid}",
        )
        ban_b1, ban_b2 = st.columns(2)
        with ban_b1:
            if st.button(
                "🍌 Generate 16:9 Banner",
                use_container_width=True,
                key=f"ch_ban_gen_nb_{sel_cid}",
            ):
                ban_niche = st.session_state.get(f"ch_niche_in_{sel_cid}") or prof.get("default_niche") or st.session_state.get("omni_niche", "Stories & Mysteries")
                ban_desc_hint = st.session_state.get(f"ch_desc_in_{sel_cid}") or prof.get("description") or sel_title
                mcp_u_ch = st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL)
                mcp_ok_ch = bool((probe_flow_mcp(mcp_u_ch, fetch_status=False) or {}).get("reachable"))
                try:
                    pack_ban = generate_channel_branding_copy(
                        sel_title,
                        niche=ban_niche,
                        current_description=ban_desc_hint,
                        section="banner",
                        include_creator_avatar=bool(use_ch_avatar and active_avatar_refs),
                        avatar_style=av_style_ch,
                        custom_tweak=ban_tweak,
                        config=cfg,
                    )
                except ModelUnavailableError as model_err:
                    _handle_local_llm_unavailable("branding", {"channel": sel_title}, model_err)
                with st.spinner("Generating 2560×1440 channel banner with highest Nano Banana tier..."):
                    raw_b, eng_b = _call_ai_image_generation(
                        prompt=pack_ban["banner_prompt"],
                        reference_paths=active_avatar_refs,
                        config=cfg,
                        nano_banana_tier="highest",
                        flow_mcp_url=mcp_u_ch,
                        prefer_flow_local=mcp_ok_ch and not bool(active_avatar_refs),
                        aspect_ratio="16:9",
                    )
                if raw_b:
                    from PIL import Image as _PILBan, ImageOps as _PILBanOps
                    import io as _io_ban

                    with _PILBan.open(_io_ban.BytesIO(raw_b)) as im_b:
                        _PILBanOps.fit(im_b.convert("RGB"), (2560, 1440), method=_PILBan.Resampling.LANCZOS).save(saved_ban_p, format="PNG")
                    db.upsert_channel_profile(sel_cid, channel_title=sel_title, banner_path=str(saved_ban_p))
                    st.toast(f"Generated 2560×1440 Channel Banner via {eng_b}!", icon="🖼️")
                    st.rerun()
                else:
                    st.warning("Could not reach Nano Banana AI image endpoint — upload a banner image above instead.")
        with ban_b2:
            if st.button(
                "🚀 Update Banner on YouTube" if auth_ok else "💾 Update Banner Locally",
                use_container_width=True,
                disabled=_safe_file_size(saved_ban_p) <= 512,
                key=f"ch_ban_upd_yt_{sel_cid}",
            ):
                db.upsert_channel_profile(sel_cid, channel_title=sel_title, banner_path=str(saved_ban_p))
                if auth_ok:
                    with st.spinner("Uploading 2560×1440 Banner live to YouTube..."):
                        ok_bn, msg_bn = update_youtube_channel_branding(
                            cfg,
                            db,
                            channel_id=sel_cid,
                            banner_image_path=saved_ban_p,
                        )
                    if ok_bn:
                        st.success(f"✅ {msg_bn}")
                    else:
                        st.error(msg_bn)
                else:
                    st.success("✅ Saved banner locally! Connect YouTube to push live.")

        if _safe_file_size(saved_ban_p) > 512:
            st.image(str(saved_ban_p), use_container_width=True)
            st.download_button(
                "⬇️ Download Banner (.png)",
                data=saved_ban_p.read_bytes(),
                file_name=saved_ban_p.name,
                mime="image/png",
                key=f"ch_ban_dl_{sel_cid}",
            )

    m_c1, m_c2, m_c3, m_c4 = st.columns([1.25, 1.25, 0.55, 0.65])
    with m_c1:
        ed_niche_ch = st.selectbox("🎯 Default Channel Niche:", options=niche_opts, key=f"ch_niche_in_{sel_cid}")
    with m_c2:
        ed_lang_ch = st.selectbox(
            "🗣️ Default Language & Reference Voiceover:",
            options=SUPPORTED_LANGUAGES,
            help="Auto-selected whenever you switch to this channel (drives exact US neural voice, cadence & tone).",
            key=f"ch_lang_in_{sel_cid}",
        )
    with m_c3:
        ed_country_ch = st.text_input("🌍 Country:", max_chars=8, key=f"ch_ctry_in_{sel_cid}")
    with m_c4:
        ed_wlong_ch = st.number_input("Long/Wk:", min_value=0, max_value=7, value=int(prof.get("weekly_long_goal") or 1), step=1, key=f"ch_wlong_in_{sel_cid}")

    aud_c1, aud_c2 = st.columns([1.25, 1.25])
    with aud_c1:
        ed_bgm_ch = st.selectbox(
            "🎼 Default Background Music (BGM) Preset:",
            options=bgm_opts_ch,
            help="Auto-selected in Step 1 & Step 3 whenever this channel is active.",
            key=f"ch_bgm_in_{sel_cid}",
        )
    with aud_c2:
        ed_sfx_ch = st.selectbox(
            "🔊 Default Audio & SFX Profile:",
            options=sfx_opts_ch,
            format_func=lambda k: SFX_AUDIO_PROFILES.get(k, k),
            help="Matches reference-channel UI clicks, editorial ticks, science blooms, or map radar cues.",
            key=f"ch_sfx_in_{sel_cid}",
        )

    vp_preview_ch = get_language_voice_profile(ed_lang_ch)
    _ch_gem_voice = vp_preview_ch.get("gemini_voice") or "Orus"
    st.caption(
        f"🎙️ Active Default Voice: `gemini-3.8-flash-tts ({_ch_gem_voice})` · "
        f"🎬 Default Visual Engine: `2D/3D Code Motion Graphics Studio ($0)`"
    )

    ed_dubs_ch = st.multiselect(
        "🌐 Default Multi-Language Dubbing Targets (MrBeast MLA · gemini-3.8-flash-tts):",
        options=list(GLOBAL_DUB_LANGUAGES.keys()),
        format_func=lambda c: f"{GLOBAL_DUB_LANGUAGES[c]['label']} · {GLOBAL_DUB_LANGUAGES[c]['region']}",
        help="Saved per channel so Step 4 Global Dubbing pre-selects your target Europe, LATAM & Indian languages automatically.",
        key=f"ch_dubs_in_{sel_cid}",
    )

    meta_b1, meta_b2 = st.columns(2)
    with meta_b1:
        if st.button("✨ Auto-Detect Niche (Frontier AI)", use_container_width=True, key=f"ch_niche_gen_{sel_cid}"):
            try:
                pack_n = generate_channel_branding_copy(
                    sel_title,
                    current_description=st.session_state.get(f"ch_desc_in_{sel_cid}", prof.get("description", "")),
                    current_keywords=st.session_state.get(f"ch_kw_in_{sel_cid}", prof.get("keywords", "")),
                    section="niche",
                    config=cfg,
                )
            except ModelUnavailableError as model_err:
                _handle_local_llm_unavailable("branding", {"channel": sel_title}, model_err)
            db.upsert_channel_profile(sel_cid, channel_title=sel_title, default_niche=pack_n["recommended_niche"])
            st.session_state[pending_key] = {f"ch_niche_in_{sel_cid}": pack_n["recommended_niche"]}
            st.toast(f"Detected Niche: {pack_n['recommended_niche']} ({pack_n.get('model_used', 'ai')})", icon="🎯")
            st.rerun()
    with meta_b2:
        if st.button(
            "🚀 Save Channel Defaults (Voice, BGM, SFX, Niche & Dubs)" if auth_ok else "💾 Save Channel Defaults (Voice, BGM, SFX, Niche & Dubs)",
            use_container_width=True,
            key=f"ch_meta_upd_{sel_cid}",
        ):
            db.upsert_channel_profile(
                sel_cid,
                channel_title=sel_title,
                default_niche=ed_niche_ch,
                default_language=ed_lang_ch,
                default_bgm_preset=ed_bgm_ch,
                default_voice_id=str(vp_preview_ch.get("gemini_voice") or "Orus"),
                default_voice_rate=str(vp_preview_ch.get("speed") or "1.07"),
                default_sfx_profile=ed_sfx_ch,
                default_dub_languages=list(ed_dubs_ch),
                country=ed_country_ch,
                weekly_long_goal=int(ed_wlong_ch),
            )
            if st.session_state.get("omni_channel_id") == sel_cid:
                _apply_channel_defaults_to_session(sel_cid, sel_title, force=not bool(st.session_state.get("agent1_output")))
            if auth_ok:
                with st.spinner("Updating Channel Country on YouTube..."):
                    ok_mc, msg_mc = update_youtube_channel_branding(cfg, db, channel_id=sel_cid, country=ed_country_ch)
                if ok_mc:
                    st.success(f"✅ Saved Default Voice/BGM/SFX, Niche & {len(ed_dubs_ch)} Dub Target(s) + {msg_mc}")
                else:
                    st.warning(f"Saved locally (YouTube sync note: {msg_mc})")
            else:
                st.success(f"✅ Saved Default Voice, BGM, SFX, Niche & {len(ed_dubs_ch)} Dub Target(s) locally!")

    desc_hdr_c1, desc_hdr_c2, desc_hdr_c3 = st.columns([1.2, 0.9, 0.9])
    with desc_hdr_c1:
        st.markdown("**📝 Channel Description (About / Bio):**")
    with desc_hdr_c2:
        if st.button("✨ Generate Bio", use_container_width=True, key=f"ch_desc_gen_{sel_cid}"):
            with st.spinner("Writing high-converting About/Bio with Selected Frontier Model..."):
                try:
                    pack_d = generate_channel_branding_copy(
                        sel_title,
                        niche=ed_niche_ch,
                        current_description=st.session_state.get(f"ch_desc_in_{sel_cid}", prof.get("description", "")),
                        current_keywords=st.session_state.get(f"ch_kw_in_{sel_cid}", prof.get("keywords", "")),
                        country=ed_country_ch,
                        weekly_long_goal=int(ed_wlong_ch),
                        weekly_shorts_goal=int(prof.get("weekly_shorts_goal") or 10),
                        section="description",
                        config=cfg,
                    )
                except ModelUnavailableError as model_err:
                    _handle_local_llm_unavailable("branding", {"channel": sel_title}, model_err)
            db.upsert_channel_profile(
                sel_cid,
                channel_title=sel_title,
                default_niche=ed_niche_ch,
                description=pack_d["description"],
                country=ed_country_ch,
                weekly_long_goal=int(ed_wlong_ch),
            )
            st.session_state[pending_key] = {f"ch_desc_in_{sel_cid}": pack_d["description"]}
            st.toast(f"Generated Bio via {pack_d.get('model_used', 'gemini-4-neon (xhigh)')}!", icon="📝")
            st.rerun()
    with desc_hdr_c3:
        if st.button(
            "🚀 Update Bio on YouTube" if auth_ok else "💾 Update Bio",
            use_container_width=True,
            key=f"ch_desc_upd_yt_{sel_cid}",
        ):
            latest_desc = st.session_state.get(f"ch_desc_in_{sel_cid}", prof.get("description", ""))
            db.upsert_channel_profile(sel_cid, channel_title=sel_title, description=latest_desc)
            if auth_ok:
                with st.spinner("Updating Channel Bio live on YouTube..."):
                    ok_ds, msg_ds = update_youtube_channel_branding(cfg, db, channel_id=sel_cid, description=latest_desc)
                if ok_ds:
                    st.success(f"✅ {msg_ds}")
                else:
                    st.error(msg_ds)
            else:
                st.success("✅ Updated Channel Bio locally!")

    ed_desc_ch = st.text_area(
        "Channel Description (About / Bio):",
        height=115,
        placeholder="Explain what viewers get from subscribing + upload schedule...",
        label_visibility="collapsed",
        key=f"ch_desc_in_{sel_cid}",
    )

    kw_hdr_c1, kw_hdr_c2, kw_hdr_c3 = st.columns([1.2, 0.9, 0.9])
    with kw_hdr_c1:
        st.markdown("**🏷️ Channel Keywords / SEO Tags:**")
    with kw_hdr_c2:
        if st.button("✨ Generate Keywords", use_container_width=True, key=f"ch_kw_gen_{sel_cid}"):
            with st.spinner("Generating searchable channel keywords with Gemini 4 Neon (XHigh)..."):
                try:
                    pack_k = generate_channel_branding_copy(
                        sel_title,
                        niche=ed_niche_ch,
                        current_description=ed_desc_ch,
                        current_keywords=st.session_state.get(f"ch_kw_in_{sel_cid}", prof.get("keywords", "")),
                        country=ed_country_ch,
                        weekly_long_goal=int(ed_wlong_ch),
                        weekly_shorts_goal=int(prof.get("weekly_shorts_goal") or 10),
                        section="keywords",
                        config=cfg,
                    )
                except ModelUnavailableError as model_err:
                    _handle_local_llm_unavailable("branding", {"channel": sel_title}, model_err)
            db.upsert_channel_profile(
                sel_cid,
                channel_title=sel_title,
                default_niche=ed_niche_ch,
                keywords=pack_k["keywords"],
                country=ed_country_ch,
                weekly_long_goal=int(ed_wlong_ch),
            )
            st.session_state[pending_key] = {f"ch_kw_in_{sel_cid}": pack_k["keywords"]}
            st.toast(f"Generated SEO Keywords via {pack_k.get('model_used', 'gemini-4-neon (xhigh)')}!", icon="🏷️")
            st.rerun()
    with kw_hdr_c3:
        if st.button(
            "🚀 Update Keywords on YouTube" if auth_ok else "💾 Update Keywords",
            use_container_width=True,
            key=f"ch_kw_upd_yt_{sel_cid}",
        ):
            latest_kw = st.session_state.get(f"ch_kw_in_{sel_cid}", prof.get("keywords", ""))
            db.upsert_channel_profile(sel_cid, channel_title=sel_title, keywords=latest_kw)
            if auth_ok:
                with st.spinner("Updating SEO Keywords live on YouTube..."):
                    ok_kw, msg_kw = update_youtube_channel_branding(cfg, db, channel_id=sel_cid, keywords=latest_kw)
                if ok_kw:
                    st.success(f"✅ {msg_kw}")
                else:
                    st.error(msg_kw)
            else:
                st.success("✅ Updated SEO Keywords locally!")

    ed_kw_ch = st.text_input(
        "Channel Keywords / SEO Tags:",
        placeholder='e.g. "hanuman katha" "sanatan dharma" mythology shorts',
        label_visibility="collapsed",
        key=f"ch_kw_in_{sel_cid}",
    )

    act_c1, act_c2 = st.columns(2)
    with act_c1:
        if st.button("💾 Save Branding Locally", use_container_width=True, key=f"ch_brand_save_{sel_cid}"):
            db.upsert_channel_profile(
                sel_cid,
                channel_title=sel_title,
                description=ed_desc_ch,
                keywords=ed_kw_ch,
                country=ed_country_ch,
                default_niche=ed_niche_ch,
                profile_pic_path=str(saved_pic_p) if _safe_file_size(saved_pic_p) > 512 else "",
                banner_path=str(saved_ban_p) if _safe_file_size(saved_ban_p) > 512 else "",
                weekly_long_goal=int(ed_wlong_ch),
            )
            st.success("✅ Channel branding & strategy settings saved locally!")
    with act_c2:
        if st.button(
            "🚀 Push Banner, Description & Keywords to YouTube",
            type="primary",
            use_container_width=True,
            disabled=not auth_ok,
            key=f"ch_brand_push_{sel_cid}",
        ):
            db.upsert_channel_profile(
                sel_cid,
                channel_title=sel_title,
                description=ed_desc_ch,
                keywords=ed_kw_ch,
                country=ed_country_ch,
                default_niche=ed_niche_ch,
                profile_pic_path=str(saved_pic_p) if _safe_file_size(saved_pic_p) > 512 else "",
                banner_path=str(saved_ban_p) if _safe_file_size(saved_ban_p) > 512 else "",
                weekly_long_goal=int(ed_wlong_ch),
            )
            with st.spinner("Updating YouTube channel brandingSettings..."):
                ok_br, msg_br = update_youtube_channel_branding(
                    cfg,
                    db,
                    channel_id=sel_cid,
                    description=ed_desc_ch,
                    keywords=ed_kw_ch,
                    country=ed_country_ch,
                    banner_image_path=saved_ban_p if _safe_file_size(saved_ban_p) > 512 else None,
                )
            if ok_br:
                st.success(f"✅ {msg_br}")
            else:
                st.error(msg_br)


def _render_channel_calendar_tab(sel_cid: str, sel_title: str) -> None:
    """Per-Channel Monthly YouTube Strategy Calendar: weekly Long + 10 Shorts consistency tracker."""
    prof = db.get_channel_profile(sel_cid) or {}
    today_dt = datetime.date.today()
    month_choices = [
        (datetime.date(today_dt.year + (today_dt.month - 1 + m_off) // 12, ((today_dt.month - 1 + m_off) % 12) + 1, 1)).strftime("%Y-%m")
        for m_off in range(-1, 6)
    ]
    cur_mk = today_dt.strftime("%Y-%m")
    mk_c1, mk_c2, mk_c3, mk_c4 = st.columns([1.1, 0.9, 0.9, 1.1])
    with mk_c1:
        picked_mk = st.selectbox(
            "📅 Strategy Month:",
            options=month_choices,
            index=month_choices.index(cur_mk) if cur_mk in month_choices else 1,
            key=f"cal_month_sel_{sel_cid}",
        )
    with mk_c2:
        cal_w_long = st.number_input(
            "Long Videos / Week:",
            min_value=0,
            max_value=7,
            value=int(prof.get("weekly_long_goal") or 1),
            step=1,
            key=f"cal_w_long_{sel_cid}",
        )
    with mk_c3:
        cal_w_shorts = st.number_input(
            "Shorts / Week:",
            min_value=0,
            max_value=21,
            value=int(prof.get("weekly_shorts_goal") or 10),
            step=1,
            key=f"cal_w_shorts_{sel_cid}",
        )
    with mk_c4:
        dow_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        picked_dow = st.selectbox(
            "Weekly Long Video Day:",
            options=list(range(7)),
            index=6,
            format_func=lambda idx: dow_names[idx],
            key=f"cal_dow_{sel_cid}",
        )

    cal_long_t_ist, cal_sh_times_ist, cal_region = get_channel_calendar_default_times(
        sel_cid,
        sel_title,
        country=str(prof.get("country") or ""),
        language_tone=str(prof.get("default_language") or ""),
        niche=str(prof.get("default_niche") or ""),
    )
    gen_c1, gen_c2 = st.columns([1.6, 1.0])
    with gen_c1:
        overwrite_planned = st.checkbox(
            "🔄 Replace un-published (`planned`) slots cleanly when regenerating",
            value=False,
            key=f"cal_overwrite_{sel_cid}",
        )
        st.caption(
            f"{'🇺🇸 US Peak Times' if cal_region == 'US' else '🇮🇳 India Peak Times'}: "
            f"Long @ **{cal_long_t_ist} IST** · Shorts @ **{cal_sh_times_ist[0]}** & **{cal_sh_times_ist[1]} IST**"
        )
    with gen_c2:
        if st.button("🗓️ Generate Monthly Strategy Schedule", type="primary", use_container_width=True, key=f"cal_gen_btn_{sel_cid}"):
            yr_i, mo_i = [int(x) for x in picked_mk.split("-")]
            db.upsert_channel_profile(
                sel_cid,
                channel_title=sel_title,
                weekly_long_goal=int(cal_w_long),
                weekly_shorts_goal=int(cal_w_shorts),
            )
            generate_monthly_youtube_schedule(
                db,
                sel_cid,
                yr_i,
                mo_i,
                weekly_long_count=int(cal_w_long),
                weekly_shorts_count=int(cal_w_shorts),
                long_day_of_week=int(picked_dow),
                long_time_ist=cal_long_t_ist,
                shorts_times_ist=cal_sh_times_ist,
                default_niche=prof.get("default_niche") or st.session_state.get("omni_niche", ""),
                overwrite_planned=bool(overwrite_planned),
            )
            st.success(f"✅ Generated {picked_mk} schedule ({int(cal_w_long)} Long/wk + {int(cal_w_shorts)} Shorts/wk)!")
            st.rerun()

    slots = db.list_channel_calendar_slots(sel_cid, picked_mk)
    stats = compute_calendar_consistency_stats(slots)

    st.markdown("")
    sm1, sm2, sm3, sm4 = st.columns(4)
    sm1.metric("🎯 Consistency", f"{stats['consistency_pct']}%")
    sm2.metric("📺 Long Videos", f"{stats['long_published']}/{stats['long_total']} Pub")
    sm3.metric("📱 Shorts", f"{stats['shorts_published']}/{stats['shorts_total']} Pub")
    sm4.metric("⏭️ Skipped / Due", f"{stats['total_skipped']} Skip · {stats['overdue_planned']} Due")
    if stats["total_slots"] > 0:
        st.progress(max(0.0, min(1.0, stats["consistency_pct"] / 100.0)))

    with st.expander("➕ Add Custom Calendar Slot", expanded=False):
        ac1, ac2, ac3, ac4 = st.columns([1.0, 0.9, 0.9, 1.5])
        with ac1:
            yr_i, mo_i = [int(x) for x in picked_mk.split("-")]
            def_d = today_dt if (today_dt.year == yr_i and today_dt.month == mo_i) else datetime.date(yr_i, mo_i, 1)
            add_date = st.date_input("Date:", value=def_d, key=f"cal_add_d_{sel_cid}")
        with ac2:
            add_type = st.selectbox("Type:", options=["long", "short"], format_func=lambda v: "📺 Long" if v == "long" else "📱 Short", key=f"cal_add_t_{sel_cid}")
        with ac3:
            add_time = st.text_input("Time (IST):", value=cal_long_t_ist, key=f"cal_add_tm_{sel_cid}")
        with ac4:
            add_idea = st.text_input("Topic / Hook Idea:", placeholder="e.g., Panchmukhi Hanuman Ep 2", key=f"cal_add_idea_{sel_cid}")
        if st.button("➕ Add Slot to Calendar", use_container_width=True, key=f"cal_add_btn_{sel_cid}"):
            db.upsert_channel_calendar_slot(
                channel_id=sel_cid,
                month_key=add_date.isoformat()[:7],
                scheduled_date=add_date.isoformat(),
                scheduled_time_ist=add_time.strip() or "18:30",
                content_type=add_type,
                title_idea=add_idea.strip() or ("Long Video" if add_type == "long" else "Viral Short"),
                status="planned",
            )
            st.rerun()

    if not slots:
        st.info("No slots planned for this month yet — click **🗓️ Generate Monthly Strategy Schedule** above to build your Weekly 1 Long + 10 Shorts consistency calendar!")
        return

    flt_c1, flt_c2 = st.columns(2)
    with flt_c1:
        flt_status = st.selectbox("Filter Status:", options=["all", "planned", "published", "skipped"], index=0, key=f"cal_flt_st_{sel_cid}")
    with flt_c2:
        flt_type = st.selectbox("Filter Format:", options=["all", "long", "short"], index=0, key=f"cal_flt_tp_{sel_cid}")

    visible_slots = [
        s for s in slots
        if (flt_status == "all" or s.get("status") == flt_status)
        and (flt_type == "all" or s.get("content_type") == flt_type)
    ]

    for sl in visible_slots:
        sid_s = sl["id"]
        st_val = sl.get("status", "planned")
        icon_st = "🟢 PUBLISHED" if st_val == "published" else ("⏭️ SKIPPED" if st_val == "skipped" else "🟡 PLANNED")
        type_badge = "📺 LONG" if sl.get("content_type") == "long" else "📱 SHORT"
        with st.container(border=True):
            r1, r2, r3 = st.columns([1.2, 2.2, 1.6])
            with r1:
                st.markdown(f"**{sl['scheduled_date']}** · `{sl.get('scheduled_time_ist', '18:30')} IST`")
                st.caption(f"{type_badge} · {icon_st}")
            with r2:
                new_idea = st.text_input(
                    "Title / Topic Idea",
                    value=sl.get("title_idea", ""),
                    label_visibility="collapsed",
                    key=f"cal_idea_{sid_s}",
                )
                if new_idea != sl.get("title_idea", ""):
                    db.update_calendar_slot_status(sid_s, st_val, title_idea=new_idea)
                if sl.get("youtube_url"):
                    st.caption(f"🔗 Live: [{sl['youtube_url']}]({sl['youtube_url']})")
            with r3:
                b1, b2, b3, b4 = st.columns(4)
                with b1:
                    if st.button("✅", help="Mark Published", key=f"cal_pub_{sid_s}", disabled=(st_val == "published")):
                        db.update_calendar_slot_status(sid_s, "published")
                        st.rerun()
                with b2:
                    if st.button("⏭️", help="Mark Skipped", key=f"cal_skip_{sid_s}", disabled=(st_val == "skipped")):
                        db.update_calendar_slot_status(sid_s, "skipped")
                        st.rerun()
                with b3:
                    if st.button("↩️", help="Reset to Planned", key=f"cal_plan_{sid_s}", disabled=(st_val == "planned")):
                        db.update_calendar_slot_status(sid_s, "planned")
                        st.rerun()
                with b4:
                    if st.button("🎬", help="Create This Video Now", key=f"cal_go_{sid_s}"):
                        st.session_state["omni_topic"] = new_idea or sl.get("title_idea", "")
                        if prof.get("default_niche"):
                            st.session_state["omni_niche"] = prof["default_niche"]
                        if sl.get("content_type") == "short":
                            st.session_state["omni_video_format"] = "short_only"
                            st.session_state["omni_short_seconds"] = 45
                            st.session_state["omni_target_minutes"] = 0.75
                        else:
                            st.session_state["omni_video_format"] = "long_and_short"
                            st.session_state["omni_target_minutes"] = 6.0
                        for _wk in ("input_topic_field", "input_niche_field", "input_video_format_field", "input_short_sec_field", "input_dur_field"):
                            st.session_state.pop(_wk, None)
                        st.session_state["omni_step"] = 1
                        st.rerun()


def _launch_todo_item_into_step1(
    sel_cid: str,
    sel_title: str,
    todo_row: Dict[str, Any],
    *,
    youtube_playlists: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """Loads a channel To-Do item + all channel Voice/BGM/SFX/Niche/Playlist defaults straight into Step 1."""
    tid = str(todo_row.get("id") or "")
    if tid and todo_row.get("status") == "todo":
        db.update_channel_todo_status(tid, "in_progress")
    st.session_state["omni_active_todo_id"] = tid
    st.session_state["omni_channel_id"] = sel_cid
    st.session_state["omni_channel_title"] = sel_title
    # Reset previous project draft so we cleanly create a new video for this To-Do title
    st.session_state["omni_project_id"] = None
    st.session_state["agent1_output"] = None
    st.session_state["agent2_output"] = None
    st.session_state["agent3_output"] = None
    st.session_state["agent4_output"] = None

    _apply_channel_defaults_to_session(sel_cid, sel_title, force=True)

    title_txt = str(todo_row.get("title") or "").strip()
    ctype = str(todo_row.get("content_type") or "long").strip().lower()
    tgt_min = float(todo_row.get("target_minutes") or (0.75 if ctype == "short" else 7.0))
    pl_name = str(todo_row.get("playlist_name") or "").strip()

    st.session_state["omni_topic"] = title_txt
    if ctype == "short":
        st.session_state["omni_video_format"] = "short_only"
        st.session_state["omni_short_seconds"] = max(15, min(90, int(round(tgt_min * 60.0 / 15.0) * 15) or 45))
        st.session_state["omni_target_minutes"] = round(st.session_state["omni_short_seconds"] / 60.0, 2)
    else:
        st.session_state["omni_video_format"] = "long_and_short"
        st.session_state["omni_target_minutes"] = max(1.0, min(8.0, tgt_min))

    # Auto-match target YouTube Playlist ID if already created on the connected channel
    if pl_name:
        st.session_state["omni_playlist_title"] = pl_name
        matched_pl_id = "NONE"
        for pl in (youtube_playlists or []):
            if str(pl.get("title") or "").strip().lower() == pl_name.lower():
                matched_pl_id = str(pl.get("id") or "NONE")
                break
        st.session_state["omni_playlist_id"] = matched_pl_id

    for _wk in (
        "input_topic_field",
        "input_niche_field",
        "input_lang_field",
        "input_bgm_preset_s1",
        "input_video_format_field",
        "input_short_sec_field",
        "input_dur_field",
    ):
        st.session_state.pop(_wk, None)

    st.session_state["omni_step"] = 1


def _render_channel_todo_tab(sel_cid: str, sel_title: str, auth_ok: bool) -> None:
    """Per-Channel Curated Playlists + Video To-Do Queue with 1-Click Step 1 Launcher & Channel Default Audio Stack."""
    prof = db.get_channel_profile(sel_cid) or {}
    bp = match_blueprint_for_channel(sel_cid, sel_title) or {}

    # 1. Active Channel Default Audio & Style Stack summary
    def_lang = (prof.get("default_language") or bp.get("default_language") or st.session_state.get("omni_language", "")).strip()
    def_bgm = (prof.get("default_bgm_preset") or bp.get("default_bgm_preset") or DEFAULT_BGM_PRESET).strip()
    def_sfx = (prof.get("default_sfx_profile") or bp.get("default_sfx_profile") or "auto").strip()
    def_niche = (prof.get("default_niche") or bp.get("default_niche") or st.session_state.get("omni_niche", "")).strip()
    ref_chs = (prof.get("reference_channels") or bp.get("reference_channels") or "").strip()
    sug_name = (prof.get("suggested_name") or bp.get("suggested_name") or "").strip()
    sug_handle = (prof.get("suggested_handle") or bp.get("suggested_handle") or "").strip()
    vp = get_language_voice_profile(def_lang)

    with st.container(border=True):
        st.markdown(
            f"#### 🎯 Active Channel Production Defaults — **{sel_title}**"
            + (f" *(Recommended Brand: `{sug_name}` · `{sug_handle}`)*" if sug_name and sug_name.lower() != sel_title.lower() else "")
        )
        d_c1, d_c2, d_c3 = st.columns(3)
        def_eng = (prof.get("default_video_engine") or bp.get("default_video_engine") or "").strip()
        vis_lbl = (
            "🎨 Indian Mythic Comic Studio (Amar Chitra Katha · Character Lock · Motion-Comic FX)"
            if (def_eng == "comic_motion_studio" or is_dharmagatha_channel(sel_title, def_niche))
            else "2D/3D Code Motion Studio ($0)"
        )
        d_c1.caption(f"🧭 **Category:** {def_niche}\n\n🏆 **Benchmarks:** {ref_chs or 'Custom'}")
        d_c2.caption(f"🗣️ **Voiceover:** `{vp.get('edge_voice')}` ({vp.get('edge_rate', '+4%')})\n\n🎬 **Visuals:** {vis_lbl}")
        d_c3.caption(f"🎼 **BGM:** {def_bgm[:48]}\n\n🔊 **SFX:** {SFX_AUDIO_PROFILES.get(def_sfx, def_sfx)[:48]}")

    # 2. Curated YouTube Playlists for this Channel
    raw_pls = prof.get("default_playlists_json") or ""
    curated_pls: List[Dict[str, str]] = []
    if isinstance(raw_pls, str) and raw_pls.strip():
        try:
            parsed_pls = json.loads(raw_pls)
            if isinstance(parsed_pls, list):
                curated_pls = [p for p in parsed_pls if isinstance(p, dict) and p.get("title")]
        except Exception:
            curated_pls = []
    if not curated_pls and bp.get("playlists"):
        curated_pls = list(bp["playlists"])

    yt_playlists = _get_cached_youtube_playlists(sel_cid) if (auth_ok and sel_cid.startswith("UC")) else []
    yt_pl_names_low = {str(p.get("title") or "").strip().lower() for p in yt_playlists}

    if curated_pls:
        pl_h1, pl_h2 = st.columns([1.8, 1.0])
        with pl_h1:
            st.markdown(f"#### 📂 Recommended Channel Playlists ({len(curated_pls)})")
        with pl_h2:
            missing_yt_pls = [p for p in curated_pls if p["title"].strip().lower() not in yt_pl_names_low]
            if auth_ok and sel_cid.startswith("UC") and missing_yt_pls:
                if st.button(
                    f"➕ Create {len(missing_yt_pls)} Missing Playlist(s) on YouTube",
                    use_container_width=True,
                    key=f"todo_create_yt_pls_{sel_cid}",
                ):
                    created_n = 0
                    for pl_spec in missing_yt_pls:
                        c_pl, _ = create_youtube_playlist(
                            pl_spec["title"],
                            description=pl_spec.get("description", ""),
                            privacy_status="public",
                            channel_id=sel_cid,
                            config=cfg,
                            db=db,
                        )
                        if c_pl:
                            created_n += 1
                    st.success(f"✅ Created {created_n}/{len(missing_yt_pls)} playlist(s) on YouTube!")
                    st.rerun()
            elif not auth_ok:
                st.caption("Connect this channel's OAuth to create playlists directly on YouTube.")

        pl_cols = st.columns(min(4, max(1, len(curated_pls))))
        for idx_p, pl_spec in enumerate(curated_pls):
            with pl_cols[idx_p % len(pl_cols)]:
                with st.container(border=True):
                    on_yt = pl_spec["title"].strip().lower() in yt_pl_names_low
                    st.markdown(f"**📂 {pl_spec['title']}**" + (" ✅" if on_yt else ""))
                    st.caption(pl_spec.get("description", "")[:110])

    # 2B. Phase-Wise Series Episodes Tracker Dropdown (e.g. Bal Krishna 19-Ep Series)
    _all_series_todo = db.list_series(limit=50)
    _ch_series_todo: List[Dict[str, Any]] = []
    for _sr in _all_series_todo:
        _sb = _sr.get("bible_data") or {}
        _sr_cid = str(_sb.get("channel_id") or "").strip()
        if _sr_cid == sel_cid or (
            not _sr_cid
            and is_dharmagatha_channel(sel_title, def_niche)
            and str(_sr.get("sub_niche") or "") == "Religious & Devotional"
        ):
            _ch_series_todo.append(_sr)

    if _ch_series_todo:
        with st.container(border=True):
            st.markdown("#### 📺 Series Episodes Tracker (Phase-Wise)")
            _ser_opt_map: Dict[str, Optional[Dict[str, Any]]] = {"__NONE__": None}
            _ser_lbl_map: Dict[str, str] = {"__NONE__": "— None (Show Individual To-Do Queue Below) —"}
            for _sr in _ch_series_todo:
                _sb = _sr.get("bible_data") or {}
                _p_cnt = len(_sb.get("planned_episodes") or []) or len(db.list_series_episodes(_sr["id"]))
                _ser_opt_map[_sr["id"]] = _sr
                _ser_lbl_map[_sr["id"]] = f"📚 {_sr['title']} ({_p_cnt} Episodes)"
            _sel_ser_todo_id = st.selectbox(
                "Select a Series:",
                options=list(_ser_opt_map.keys()),
                index=1 if len(_ch_series_todo) == 1 else 0,
                format_func=lambda k: _ser_lbl_map.get(k, k),
                key=f"todo_series_sel_{sel_cid}",
            )
            _sel_ser_rec = _ser_opt_map.get(_sel_ser_todo_id)
            if _sel_ser_rec:
                _sel_sid = str(_sel_ser_rec["id"])
                _sel_bible = SeriesBible.model_validate(_sel_ser_rec["bible_data"])
                _live_eps = db.list_series_episodes(_sel_sid)
                _ep_by_num: Dict[int, Dict[str, Any]] = {}
                _ep_by_slug: Dict[str, Dict[str, Any]] = {}
                for _le in _live_eps:
                    _enum = int(_le.get("episode_number") or 0)
                    if _enum > 0 and _enum not in _ep_by_num:
                        _ep_by_num[_enum] = _le
                    _esl = sanitize_slug(str(_le.get("topic") or ""), 48)
                    if _esl and _esl not in _ep_by_slug:
                        _ep_by_slug[_esl] = _le

                def _ep_status_pill(proj: Optional[Dict[str, Any]]) -> Tuple[str, bool]:
                    if not proj:
                        return "⏳ Planned / To-Do", False
                    _st_raw = str(proj.get("status") or "").lower()
                    _has_yt = bool(str(proj.get("youtube_video_id") or proj.get("youtube_url") or "").strip())
                    if _has_yt or "publish" in _st_raw:
                        return "✅ Published", True
                    if "render" in _st_raw or "step3" in _st_raw or "video" in _st_raw:
                        return "🎬 Video Ready", True
                    if "step2" in _st_raw or "script" in _st_raw:
                        return "📜 Script Ready", False
                    if "step1" in _st_raw or "plan" in _st_raw:
                        return "📝 Plan Ready", False
                    return "✏️ Draft", False

                _planned_list = list(_sel_bible.planned_episodes or [])
                _seen_ep_nums = {int(e.get("episode_number") or 0) for e in _planned_list}
                for _le in _live_eps:
                    _en = int(_le.get("episode_number") or 0)
                    if _en not in _seen_ep_nums:
                        _planned_list.append({
                            "episode_number": _en or (len(_planned_list) + 1),
                            "phase": "Additional Series Episodes",
                            "section": "",
                            "title": _le.get("topic") or f"Episode {_en}",
                            "story": "",
                            "target_minutes": float(_le.get("target_minutes") or 5.5),
                        })

                _locked_2d_cnt = sum(
                    1 for _c in _sel_bible.characters
                    if bool((_c.portrait_path or "").strip()) and Path(_c.portrait_path).exists()
                )
                _total_done_cnt = sum(
                    1 for _ep in _planned_list
                    if _ep_status_pill(
                        _ep_by_num.get(int(_ep.get("episode_number") or 0))
                        or _ep_by_slug.get(sanitize_slug(str(_ep.get("title") or ""), 48))
                    )[1]
                )
                st.caption(
                    f"🎨 **Style:** `{_sel_bible.cinema_preset[:52]}` · "
                    f"**Format:** `{'2D Cartoon Full-Bleed' if _sel_bible.visual_mode == 'cartoon_2d_full_bleed' else 'Still Comic Panels (Clean)'}` · "
                    f"🔒 **Cast Portraits Locked:** `{_locked_2d_cnt}/{len(_sel_bible.characters)}` · "
                    f"📊 **Completed:** `{_total_done_cnt}/{len(_planned_list)}`"
                )

                # Group episodes preserving phase order
                _phases_order: List[str] = []
                _phase_buckets: Dict[str, List[Dict[str, Any]]] = {}
                for _ep in _planned_list:
                    _ph = str(_ep.get("phase") or "Season Episodes").strip()
                    if _ph not in _phase_buckets:
                        _phases_order.append(_ph)
                        _phase_buckets[_ph] = []
                    _phase_buckets[_ph].append(_ep)

                for _ph_idx, _ph_name in enumerate(_phases_order):
                    _ph_eps = _phase_buckets[_ph_name]
                    _ph_done = sum(
                        1 for _ep in _ph_eps
                        if _ep_status_pill(
                            _ep_by_num.get(int(_ep.get("episode_number") or 0))
                            or _ep_by_slug.get(sanitize_slug(str(_ep.get("title") or ""), 48))
                        )[1]
                    )
                    with st.expander(f"{_ph_name} ({_ph_done}/{len(_ph_eps)} Completed)", expanded=(_ph_idx == 0)):
                        _last_sec = ""
                        for _ep in _ph_eps:
                            _ep_num = int(_ep.get("episode_number") or 0)
                            _ep_title = str(_ep.get("title") or "").strip()
                            _ep_sec = str(_ep.get("section") or "").strip()
                            if _ep_sec and _ep_sec != _last_sec:
                                st.markdown(f"**— {_ep_sec} —**")
                                _last_sec = _ep_sec
                            _ep_proj = (
                                _ep_by_num.get(_ep_num)
                                or _ep_by_slug.get(sanitize_slug(_ep_title, 48))
                            )
                            _st_pill, _ = _ep_status_pill(_ep_proj)
                            with st.container(border=True):
                                _ec1, _ec2, _ec3 = st.columns([2.7, 0.95, 1.05])
                                with _ec1:
                                    st.markdown(f"**Ep {_ep_num:02d} · {_ep_title}**")
                                    if _ep.get("story"):
                                        st.caption(str(_ep["story"]))
                                with _ec2:
                                    st.caption(f"{_st_pill}\n\n⏱️ {float(_ep.get('target_minutes') or 5.5):.1f} min")
                                with _ec3:
                                    if _ep_proj:
                                        if st.button("📂 Open", use_container_width=True, key=f"ser_todo_open_{_sel_sid}_{_ep_num}"):
                                            _load_project_into_session(_ep_proj["id"])
                                            st.rerun()
                                    else:
                                        if st.button("🎬 Plan Ep → Step 1", type="primary", use_container_width=True, key=f"ser_todo_plan_{_sel_sid}_{_ep_num}"):
                                            _apply_channel_defaults_to_session(sel_cid, sel_title, force=True)
                                            st.session_state["omni_creation_mode"] = "series"
                                            st.session_state["_pending_series_select_id"] = _sel_sid
                                            st.session_state["omni_series_id"] = _sel_sid
                                            st.session_state["_pending_series_ep_num"] = _ep_num
                                            st.session_state["_pending_series_ep_topic"] = _ep_title
                                            st.session_state["omni_cinema_preset"] = _sel_bible.cinema_preset
                                            st.session_state["omni_dharmagatha_visual_mode"] = _sel_bible.visual_mode
                                            st.session_state["omni_step"] = 1
                                            st.rerun()

    # 3. Video To-Do Queue
    all_todos = db.list_channel_todos(sel_cid)
    todo_cnt = sum(1 for t in all_todos if t.get("status") == "todo")
    inprog_cnt = sum(1 for t in all_todos if t.get("status") == "in_progress")
    done_cnt = sum(1 for t in all_todos if t.get("status") == "done")

    st.markdown(f"#### 📋 Video To-Do Queue ({todo_cnt} To-Do · {inprog_cnt} In Progress · {done_cnt} Done)")
    all_pl_names = sorted({str(t.get("playlist_name") or "(General)").strip() for t in all_todos})
    f_c1, f_c2 = st.columns([1.4, 1.0])
    with f_c1:
        filter_pl = st.selectbox(
            "Filter by Playlist:",
            options=["All Playlists"] + all_pl_names,
            index=0,
            key=f"todo_filt_pl_{sel_cid}",
        )
    with f_c2:
        filter_st = st.selectbox(
            "Filter by Status:",
            options=["all", "todo", "in_progress", "done", "skipped"],
            index=0,
            format_func=lambda s: {
                "all": "All Statuses",
                "todo": "📝 To-Do Only",
                "in_progress": "⚡ In Progress",
                "done": "✅ Done",
                "skipped": "⏭️ Skipped",
            }.get(s, s),
            key=f"todo_filt_st_{sel_cid}",
        )

    filtered_todos = [
        t for t in all_todos
        if (filter_pl == "All Playlists" or (t.get("playlist_name") or "(General)").strip() == filter_pl)
        and (filter_st == "all" or t.get("status") == filter_st)
    ]

    # 3B. Per-Channel Batch Autopilot — Generate All Videos in Queue / To-Do List!
    batch_task_key = f"channel_batch_{sel_cid}"
    is_batch_running = worker.is_running(batch_task_key)
    ch_batch_defs = resolve_channel_batch_defaults(sel_cid, sel_title, db=db)
    pending_todo_only = [t for t in all_todos if t.get("status") == "todo"]
    pending_with_inprog = [t for t in all_todos if t.get("status") in ("todo", "in_progress")]
    filtered_pending = [t for t in filtered_todos if t.get("status") in ("todo", "in_progress")]
    pending_longs = [t for t in pending_todo_only if (t.get("content_type") or "long") != "short"]
    pending_shorts = [t for t in pending_todo_only if (t.get("content_type") or "long") == "short"]

    with st.container(border=True):
        st.markdown(f"#### 🚀 Channel Queue Autopilot — Generate All Videos for **{sel_title}**")
        eng_badge = (
            "🎨 **DharmaGatha Mythic Comic Studio** (Amar Chitra Katha · Character Lock · Multi-Voice · Bold War/Devotional Score)"
            if ch_batch_defs["is_comic_channel"]
            else "✨ **2D/3D Code Motion Studio** (Batched 4× Nano Banana Plates · Natural Earth Maps · Reference US Voice & SFX)"
        )
        st.caption(
            f"{eng_badge} — runs **Storyboard → Script → Full Video Render** automatically for every queued item and marks each Done."
        )

        bc1, bc2, bc3 = st.columns([1.25, 1.15, 1.0])
        scope_opts: List[Tuple[str, str, List[Dict[str, Any]]]] = [
            ("all_todo", f"📝 All To-Do Videos ({len(pending_todo_only)})", pending_todo_only),
            ("all_pending", f"⚡ All To-Do + In-Progress ({len(pending_with_inprog)})", pending_with_inprog),
            ("filtered", f"🔎 Current Filter Matches ({len(filtered_pending)})", filtered_pending),
            ("next_3", f"⏭️ Next 3 To-Do Videos ({min(3, len(pending_todo_only))})", pending_todo_only[:3]),
            ("next_5", f"⏭️ Next 5 To-Do Videos ({min(5, len(pending_todo_only))})", pending_todo_only[:5]),
            ("long_only", f"📺 Long Videos Only ({len(pending_longs)})", pending_longs),
            ("short_only", f"📱 Shorts Only ({len(pending_shorts)})", pending_shorts),
        ]
        scope_map = {k: (lbl, rows) for k, lbl, rows in scope_opts}
        with bc1:
            picked_scope_k = st.selectbox(
                "Queue Scope:",
                options=[k for k, _, _ in scope_opts],
                index=0,
                format_func=lambda k: scope_map[k][0],
                disabled=is_batch_running,
                key=f"batch_scope_{sel_cid}",
            )
            chosen_batch_rows = scope_map[picked_scope_k][1]
        with bc2:
            pub_opts = ["none", "private", "unlisted", "public"] if (auth_ok and sel_cid.startswith("UC")) else ["none"]
            pub_labels = {
                "none": "💾 Save Ready in Studio (Review First)",
                "private": "🔒 Auto-Upload as Private on YouTube",
                "unlisted": "🔗 Auto-Upload as Unlisted on YouTube",
                "public": "🌍 Auto-Upload as Public on YouTube",
            }
            picked_pub = st.selectbox(
                "After Each Video Finishes:",
                options=pub_opts,
                index=0,
                format_func=lambda v: pub_labels.get(v, v),
                disabled=is_batch_running,
                key=f"batch_pub_{sel_cid}",
            )
        with bc3:
            picked_b_tts = "gemini_tts"
            st.caption("🎙️ **Voice:** Gemini 3.8 Flash TTS (Locked)")

        b_act1, b_act2 = st.columns([2.2, 0.9])
        with b_act1:
            n_to_gen = len(chosen_batch_rows)
            launch_batch_btn = st.button(
                f"🚀 Generate All {n_to_gen} Queued Video(s) for {sel_title}"
                if n_to_gen > 0
                else f"🚀 No Pending Videos in Selected Scope",
                type="primary",
                use_container_width=True,
                disabled=(is_batch_running or n_to_gen == 0),
                key=f"batch_launch_btn_{sel_cid}",
            )
        with b_act2:
            stop_batch_btn = st.button(
                "⏹️ Stop After Current",
                use_container_width=True,
                disabled=not is_batch_running,
                key=f"batch_stop_btn_{sel_cid}",
            )

        if stop_batch_btn and is_batch_running:
            request_channel_batch_cancel(sel_cid, db=db)
            st.toast(f"Stop requested — {sel_title} batch will stop cleanly after the current video finishes.", icon="⏹️")
            st.rerun()

        if launch_batch_btn and n_to_gen > 0:
            batch_ids = [str(r["id"]) for r in chosen_batch_rows]
            daily_cap_b = float(worker.get_daily_cost_limit_usd())
            save_channel_batch_state(
                db,
                sel_cid,
                status="running",
                progress_pct=2,
                message=f"Queued {n_to_gen} video(s) for {sel_title}...",
                total_queued=n_to_gen,
                completed_count=0,
                failed_count=0,
            )
            launched_b = worker.submit_task(
                task_key=batch_task_key,
                project_id="",
                job_type="channel_todo_batch",
                label=f"Queue Batch ({n_to_gen}): {sel_title[:20]}",
                fn=run_channel_todo_batch,
                kwargs={
                    "channel_id": sel_cid,
                    "channel_title": sel_title,
                    "task_key": batch_task_key,
                    "todo_ids": batch_ids,
                    "auto_publish_privacy": picked_pub,
                    "tts_engine_preference": picked_b_tts,
                    "backdrop_reuse": "pairs",
                    "parallel_workers": 4,
                    "flow_mcp_url": st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL),
                    "nano_banana_tier": "highest",
                    "cost_limit_usd": daily_cap_b,
                    "config": cfg,
                    "db": db,
                },
                estimated_cost_usd=0.0,
                persist_job=False,
            )
            if launched_b:
                st.toast(f"Started generating {n_to_gen} queued video(s) for {sel_title}!", icon="🚀")
                st.rerun()

        # Live batch progress bar or last run summary
        batch_state = load_channel_batch_state(db, sel_cid)
        if is_batch_running:
            st.progress(max(0.02, min(1.0, float(batch_state.get("progress_pct", 3)) / 100.0)))
            st.caption(f"⚡ {batch_state.get('message', 'Generating queued videos...')}")
            time.sleep(2.5)
            st.rerun()
        else:
            batch_err = worker.get_task_error(batch_task_key)
            if batch_err:
                st.error(f"Batch stopped with error: {batch_err}")
            raw_last_sum = db.get_setting(f"channel_batch_last_summary_{sel_cid}", "")
            if raw_last_sum:
                try:
                    last_sum = json.loads(raw_last_sum)
                    done_list = last_sum.get("completed") or []
                    fail_list = last_sum.get("failed") or []
                    if done_list or fail_list:
                        st.caption(
                            f"📊 **Last Batch Run:** ✅ {len(done_list)}/{last_sum.get('total_queued', 0)} completed"
                            + (f" · ⚠️ {len(fail_list)} failed" if fail_list else "")
                            + (" · ⏹️ Stopped by user" if last_sum.get("cancelled") else "")
                            + (" · 🛑 Paused by daily budget limit" if last_sum.get("budget_paused") else "")
                        )
                        if fail_list:
                            with st.expander(f"⚠️ View {len(fail_list)} failed item(s) from last batch", expanded=False):
                                for fi in fail_list:
                                    st.error(f"**{fi.get('title', 'Video')}**: {fi.get('error', '')}")
                except Exception:
                    pass

    if not filtered_todos:
        st.info("No To-Do videos match this filter. Add a custom title below!")
    else:
        status_opts = ["todo", "in_progress", "done", "skipped"]
        status_labels = {"todo": "📝 To-Do", "in_progress": "⚡ Active", "done": "✅ Done", "skipped": "⏭️ Skip"}
        for t in filtered_todos:
            tid = str(t["id"])
            is_short_t = (t.get("content_type") == "short")
            fmt_badge = "📱 Short (45s)" if is_short_t else f"📺 Long ({float(t.get('target_minutes') or 7.0):.1f}m)"
            with st.container(border=True):
                tc1, tc2, tc3 = st.columns([2.5, 0.85, 0.95])
                with tc1:
                    st.markdown(f"**{t['title']}**")
                    st.caption(
                        f"📂 `{t.get('playlist_name') or 'General'}` · {fmt_badge}"
                        + (f" · 💡 {t.get('notes')}" if t.get("notes") else "")
                    )
                with tc2:
                    cur_s = t.get("status") if t.get("status") in status_opts else "todo"
                    new_s = st.selectbox(
                        "Status",
                        options=status_opts,
                        index=status_opts.index(cur_s),
                        format_func=lambda s: status_labels.get(s, s),
                        label_visibility="collapsed",
                        key=f"todo_st_{tid}",
                    )
                    if new_s != cur_s:
                        db.update_channel_todo_status(tid, new_s)
                        st.rerun()
                with tc3:
                    linked_pid = str(t.get("project_id") or "").strip()
                    linked_yt_id = str(t.get("youtube_video_id") or "").strip()
                    if linked_pid and t.get("status") == "done":
                        if st.button("📂 Open Ready Video", type="primary", use_container_width=True, key=f"todo_open_{tid}"):
                            _load_project_into_session(linked_pid)
                            st.rerun()
                        if linked_yt_id:
                            st.link_button(
                                "▶️ Watch on YouTube",
                                url=f"https://www.youtube.com/watch?v={linked_yt_id}",
                                use_container_width=True,
                            )
                    else:
                        if st.button("🎬 Create → Step 1", type="primary", use_container_width=True, key=f"todo_go_{tid}"):
                            _launch_todo_item_into_step1(sel_cid, sel_title, t, youtube_playlists=yt_playlists)
                            st.rerun()

    # 4. Add Custom Video To-Do Item
    with st.expander("➕ Add Custom Video Title to This Channel's To-Do Queue", expanded=False):
        nt1, nt2, nt3 = st.columns([1.8, 1.0, 0.8])
        with nt1:
            new_todo_title = st.text_input("Video Title / Topic:", placeholder="e.g., How Cloudflare Stops DDoS Attacks (Visualized)", key=f"todo_add_title_{sel_cid}")
        with nt2:
            pl_suggest_opts = [p["title"] for p in curated_pls] + ["General"]
            new_todo_pl = st.selectbox("Playlist:", options=pl_suggest_opts, key=f"todo_add_pl_{sel_cid}")
        with nt3:
            new_todo_fmt = st.selectbox("Format:", options=["long", "short"], format_func=lambda f: "📺 Long (7m)" if f == "long" else "📱 Short (45s)", key=f"todo_add_fmt_{sel_cid}")
        new_todo_notes = st.text_input("Visual / Hook Notes (optional):", placeholder="Key animated diagrams or hook angle...", key=f"todo_add_notes_{sel_cid}")
        if st.button("➕ Add to Channel To-Do Queue", use_container_width=True, key=f"todo_add_btn_{sel_cid}"):
            if new_todo_title.strip():
                db.upsert_channel_todo(
                    channel_id=sel_cid,
                    playlist_name=new_todo_pl,
                    title=new_todo_title.strip(),
                    content_type=new_todo_fmt,
                    target_minutes=0.75 if new_todo_fmt == "short" else float(prof.get("default_target_minutes") or 7.0),
                    priority_order=len(all_todos) + 1,
                    status="todo",
                    notes=new_todo_notes.strip(),
                )
                st.success(f"✅ Added '{new_todo_title.strip()}' to {sel_title}'s To-Do Queue!")
                st.rerun()

    # 5. All Channel Projects Stacked by Highest Completion Stage (ONLY shown inside selected Channel!)
    _stage_groups = [
        (0, "✅ Published"),
        (1, "🎬 Video Ready (To Publish)"),
        (2, "📜 Script Ready"),
        (3, "📝 Plan Ready"),
        (4, "✏️ Draft"),
    ]
    _ch_alias_ids: List[str] = []
    if bp.get("channel_id"):
        _ch_alias_ids.append(str(bp["channel_id"]))
    if bp.get("blueprint_key") == "core_arc":
        _ch_alias_ids.append("studio_core_arc")
    elif bp.get("blueprint_key") in ("macrocurve", "trading_titans"):
        _ch_alias_ids.append("studio_trading_titans")
    _ch_projs_all = db.list_projects_for_channel(sel_cid, channel_title=sel_title, alias_ids=_ch_alias_ids, limit=80)
    st.markdown(f"#### 📦 Channel Projects — **{sel_title}** ({len(_ch_projs_all)} · Highest Completion First)")
    if not _ch_projs_all:
        st.caption("No studio projects created for this channel yet. Launch one from the To-Do Queue above!")
    else:
        for _rank_i, _rank_lbl in _stage_groups:
            _grp_items = [p for p in _ch_projs_all if int(p.get("_stage_rank", 4)) == _rank_i]
            if not _grp_items:
                continue
            with st.expander(f"{_rank_lbl} ({len(_grp_items)})", expanded=(_rank_i in (1, 2))):
                for _p in _grp_items[:20]:
                    _fmt_ico = "📱" if _p.get("video_format") == "short_only" else "🎬"
                    _m_recs_p = db.list_meta_publish_records(project_id=_p["id"], limit=10) if _rank_i in (0, 1) else []
                    _fb_done_p = any(m.get("platform") == "facebook" and m.get("status") != "failed" for m in _m_recs_p)
                    _ig_done_p = any(m.get("platform") == "instagram" and m.get("status") != "failed" for m in _m_recs_p)
                    _m_tag_p = (" · 📘✅" if _fb_done_p else "") + (" · 📸✅" if _ig_done_p else "")
                    if _rank_i in (0, 1):
                        _pc1, _pc2, _pc3, _pc4 = st.columns([2.55, 1.05, 0.65, 0.75])
                        _pc1.markdown(f"{_fmt_ico} **{_p.get('topic', '')[:70]}**")
                        _pc2.caption(f"{str(_p.get('updated_at') or '')[:10]} · {_friendly_project_status(_p.get('status', ''))}{_m_tag_p}")
                        if _pc3.button("Open", key=f"todo_open_proj_{sel_cid}_{_p['id']}", use_container_width=True):
                            with st.status(f"Opening '{str(_p.get('topic') or '')[:28]}'...", expanded=False):
                                _load_project_into_session(_p["id"])
                            st.rerun()
                        if _pc4.button("📘📸 Meta", key=f"todo_meta_proj_{sel_cid}_{_p['id']}", use_container_width=True, help="Jump directly to Step 05 · Upload to Meta"):
                            with st.status(f"Opening '{str(_p.get('topic') or '')[:28]}' at Meta...", expanded=False):
                                _load_project_into_session(_p["id"], target_step=5)
                            st.rerun()
                    else:
                        _pc1, _pc2, _pc3 = st.columns([3.0, 1.1, 0.9])
                        _pc1.markdown(f"{_fmt_ico} **{_p.get('topic', '')[:72]}**")
                        _pc2.caption(f"{str(_p.get('updated_at') or '')[:10]} · {_friendly_project_status(_p.get('status', ''))}")
                        if _pc3.button("Open", key=f"todo_open_proj_{sel_cid}_{_p['id']}", use_container_width=True):
                            with st.status(f"Opening '{str(_p.get('topic') or '')[:28]}'...", expanded=False):
                                _load_project_into_session(_p["id"])
                            st.rerun()


def _launch_trend_topic_into_step1(
    sel_cid: str,
    sel_title: str,
    rec: TrendTopicRecommendation,
    *,
    youtube_playlists: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """Queues a researched trending topic as in_progress and loads it + channel defaults straight into Step 1."""
    tid, _ = queue_trend_recommendation_to_todo(db, sel_cid, rec, status="in_progress")
    todo_row = {
        "id": tid,
        "channel_id": sel_cid,
        "playlist_name": rec.playlist_name or "General",
        "title": rec.title.strip(),
        "content_type": rec.content_type,
        "target_minutes": 0.75 if rec.content_type == "short" else float(rec.target_minutes or 7.5),
        "status": "in_progress",
        "notes": rec.why_trending_now,
    }
    st.session_state["omni_active_trend_brief"] = rec.model_dump()
    _launch_todo_item_into_step1(
        sel_cid,
        sel_title,
        todo_row,
        youtube_playlists=youtube_playlists,
    )
    # Also preserve DharmaGatha Indian Mythic Comic preset when switching from multi-channel board
    if is_dharmagatha_channel(sel_title):
        if "Religious & Devotional" in SUPPORTED_NICHES:
            st.session_state["omni_niche"] = "Religious & Devotional"
        if DHARMAGATHA_COMIC_PRESET in CINEMA_STYLE_PRESETS:
            st.session_state["omni_cinema_preset"] = DHARMAGATHA_COMIC_PRESET
            st.session_state["input_cinema_preset_s1"] = DHARMAGATHA_COMIC_PRESET
            st.session_state["cinema_preset_s2"] = DHARMAGATHA_COMIC_PRESET
            st.session_state["render_cinema_preset_sel"] = DHARMAGATHA_COMIC_PRESET


def _render_trend_recommendation_card(
    sel_cid: str,
    sel_title: str,
    rec: TrendTopicRecommendation,
    *,
    card_idx: int,
    key_prefix: str,
    youtube_playlists: Optional[List[Dict[str, Any]]] = None,
    show_channel_badge: bool = False,
) -> None:
    """Renders a single researched trending topic card with 1-click Create -> Step 1 and Queue actions."""
    is_short = rec.content_type == "short"
    fmt_badge = "📱 Short (45s)" if is_short else f"📺 Long ({float(rec.target_minutes or 7.5):.1f}m)"
    star_badge = "⭐ **#1 PICK** · " if rec.is_primary_pick else ""
    ch_badge = f"📺 `{sel_title}` · " if show_channel_badge else ""

    with st.container(border=True):
        top_l, top_r = st.columns([2.4, 1.0])
        with top_l:
            st.markdown(f"{star_badge}**{rec.title}**")
            st.caption(
                f"{ch_badge}{fmt_badge} · 📂 `{rec.playlist_name or 'General'}` · "
                f"🔥 Viral Score: **{rec.viral_score}/100**"
                + (f" · 💰 {rec.rpm_or_reach_angle}" if rec.rpm_or_reach_angle else "")
            )
            st.markdown(
                f"<div style='font-size:0.9rem; margin-top:4px;'>📈 <b>Why Trending Now:</b> {rec.why_trending_now} "
                f"<span style='opacity:0.72;'>({rec.trend_signal_source})</span></div>",
                unsafe_allow_html=True,
            )
            with st.expander("🎬 Opening Hook, Engine Visual Plan & Thumbnail Concept", expanded=bool(rec.is_primary_pick)):
                if rec.opening_hook:
                    st.markdown(f"**🎙️ 0–15s Hook:** _{rec.opening_hook}_")
                if rec.engine_visual_plan:
                    st.markdown(f"**🎨 Engine Visual Plan (`$0` Studio):** {rec.engine_visual_plan}")
                if rec.thumbnail_concept:
                    st.markdown(f"**🖼️ Thumbnail Concept:** {rec.thumbnail_concept}")
                if rec.keywords:
                    st.caption("🏷️ Keywords: " + ", ".join(f"`{k}`" for k in rec.keywords[:8]))
        with top_r:
            st.markdown("<div style='height:4px;'></div>", unsafe_allow_html=True)
            if st.button(
                "🎬 Create Video → Step 1",
                type="primary" if rec.is_primary_pick else "secondary",
                use_container_width=True,
                key=f"{key_prefix}_go_{sel_cid}_{card_idx}",
            ):
                _launch_trend_topic_into_step1(
                    sel_cid,
                    sel_title,
                    rec,
                    youtube_playlists=youtube_playlists,
                )
                st.toast(f"Loaded trending topic into Step 1 for {sel_title}!", icon="🔥")
                st.rerun()
            if st.button(
                "➕ Add to To-Do Queue",
                use_container_width=True,
                key=f"{key_prefix}_q_{sel_cid}_{card_idx}",
            ):
                _, created = queue_trend_recommendation_to_todo(db, sel_cid, rec, status="todo")
                if created:
                    st.toast(f"Added '{rec.title[:44]}' to {sel_title}'s To-Do Queue!", icon="✅")
                else:
                    st.toast("Already in this channel's To-Do Queue.", icon="ℹ️")
                st.rerun()


def _render_channel_trend_researcher_tab(
    sel_cid: str,
    sel_title: str,
    auth_ok: bool,
    all_studio_channels: List[Dict[str, Any]],
) -> None:
    """Built-in AI Channel Trend Researcher wired right after channel selection."""
    trend_prof = resolve_channel_trend_profile(sel_cid, sel_title, db=db)
    yt_playlists = (
        _get_cached_youtube_playlists(sel_cid)
        if (auth_ok and sel_cid.startswith("UC"))
        else []
    )

    with st.container(border=True):
        st.markdown(
            f"#### 🔥 AI Trend Researcher — **{sel_title}**"
            + (f" (`{trend_prof.get('handle')}`)" if trend_prof.get("handle") else "")
        )
        p1, p2 = st.columns([1.35, 1.35])
        p1.caption(
            f"🎯 **Audience & RPM:** {trend_prof.get('market')} · **{trend_prof.get('rpm_or_reach')}**\n\n"
            f"🏆 **Reference Style:** {trend_prof.get('reference_channels')}"
        )
        p2.caption(
            f"🎬 **Visual Engine Fit:** {trend_prof.get('visual_engine_guide')}\n\n"
            f"🛡️ **Auto De-Duplication:** Skips all existing projects & To-Do items automatically."
        )

        fc1, fc2, fc3 = st.columns([1.55, 0.95, 0.95])
        with fc1:
            focus_hint = st.text_input(
                "Optional Focus / Angle (leave blank for top live trends today):",
                placeholder=(
                    "e.g., upcoming Ekadashi / Makar Sankranti / Mahabharata war..."
                    if trend_prof.get("archetype") == "dharmagatha"
                    else "e.g., AI data center power, 2027 IRS rules, Nvidia, quantum chips..."
                ),
                key=f"trend_focus_input_{sel_cid}",
            )
        with fc2:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            run_single_btn = st.button(
                f"🔍 Research {sel_title[:22]}",
                type="primary",
                use_container_width=True,
                key=f"trend_run_single_{sel_cid}",
            )
        with fc3:
            st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
            run_all5_btn = st.button(
                "🌍 Research All 5 Channels",
                use_container_width=True,
                help="Runs live parallel trend research across CoreArc Systems, MacroCurve Finance, VectorLab 3D, Meridian Brief, and DharmaGatha.",
                key=f"trend_run_all5_{sel_cid}",
            )

    if run_single_btn:
        with st.status(
            f"🔍 Researching live trends, RSS signals & Google Search for {sel_title}...",
            expanded=True,
        ) as tr_status:
            st.write("📋 Auditing existing projects & To-Do Queue to prevent duplicate topics...")
            st.write("🌐 Pulling live US/India trend feeds + Gemini 4 Neon (XHigh) Search grounding...")
            try:
                rep = research_trending_topics_for_channel(
                    sel_cid,
                    sel_title,
                    db=db,
                    config=cfg,
                    focus_hint=focus_hint,
                    num_long=3,
                    num_short=2,
                    save_to_cache=True,
                )
            except ModelUnavailableError as model_err:
                _handle_local_llm_unavailable(
                    "trends",
                    {"channel": sel_title, "focus_hint": focus_hint},
                    model_err,
                    status_box=tr_status,
                )
            st.session_state[f"trend_report_{sel_cid}"] = rep.model_dump()
            tr_status.update(
                label=f"✅ Found {len(rep.recommendations)} fresh trending ideas for {sel_title}!",
                state="complete",
                expanded=False,
            )
        st.rerun()

    if run_all5_btn:
        # Build deduplicated 5-channel slate (4 US flagship channels + DharmaGatha)
        target_chs: List[Dict[str, Any]] = []
        seen_archetypes: set[str] = set()
        for ch in all_studio_channels:
            c_id = str(ch.get("channel_id") or "").strip()
            c_title = str(ch.get("channel_title") or "").strip()
            if not c_id:
                continue
            arch = str(resolve_channel_trend_profile(c_id, c_title, db=db).get("archetype") or c_id)
            # Prefer real OAuth UC... IDs over local studio_* aliases if both exist
            if arch in seen_archetypes:
                if c_id.startswith("UC"):
                    target_chs = [x for x in target_chs if x.get("_arch") != arch]
                else:
                    continue
            seen_archetypes.add(arch)
            target_chs.append({"channel_id": c_id, "channel_title": c_title, "_arch": arch})

        with st.status(
            f"🌍 Researching live trends in parallel across all {len(target_chs)} channels...",
            expanded=True,
        ) as all_status:
            for ch_item in target_chs:
                st.write(f"🔎 Queued live trend scan for **{ch_item['channel_title']}**...")
            batch_reports = research_all_channels_parallel(
                target_chs,
                db=db,
                config=cfg,
                num_long=2,
                num_short=1,
            )
            for b_cid, b_rep in batch_reports.items():
                st.session_state[f"trend_report_{b_cid}"] = b_rep.model_dump()
            st.session_state["trend_all5_batch_cids"] = [c["channel_id"] for c in target_chs if c["channel_id"] in batch_reports]
            all_status.update(
                label=f"✅ Researched fresh trending topics for {len(batch_reports)} channels!",
                state="complete",
                expanded=False,
            )
        st.rerun()

    # Load cached report for currently selected channel
    cached_dict = st.session_state.get(f"trend_report_{sel_cid}")
    active_report: Optional[TrendResearchReport] = None
    if isinstance(cached_dict, dict):
        try:
            active_report = TrendResearchReport.model_validate(cached_dict)
        except Exception:
            active_report = None
    if active_report is None:
        active_report = load_channel_trend_report(db, sel_cid)
        if active_report is not None:
            st.session_state[f"trend_report_{sel_cid}"] = active_report.model_dump()

    if active_report and active_report.recommendations:
        hdr_l, hdr_r = st.columns([2.2, 0.85])
        with hdr_l:
            mode_lbl = (
                "🌐 Live Google Search + RSS Grounded"
                if active_report.engine_mode == "gemini_search_grounded"
                else "⚡ Curated Offline Trend Slate"
            )
            ts_short = (active_report.researched_at or "")[:16].replace("T", " ") + " UTC"
            st.markdown(f"#### 🎯 Recommended Trending Videos for **{sel_title}**")
            st.caption(f"{mode_lbl} · Researched `{ts_short}`" + (f" · Focus: `{active_report.focus_hint}`" if active_report.focus_hint else ""))
            if active_report.market_summary:
                st.info(f"📰 **Live Niche Pulse:** {active_report.market_summary}")
        with hdr_r:
            st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)
            if st.button(
                f"➕ Queue All {len(active_report.recommendations)} Topics",
                use_container_width=True,
                key=f"trend_queue_all_{sel_cid}",
            ):
                added_cnt = 0
                for rec_item in active_report.recommendations:
                    _, created = queue_trend_recommendation_to_todo(db, sel_cid, rec_item, status="todo")
                    if created:
                        added_cnt += 1
                st.toast(f"Added {added_cnt} new trending topic(s) to {sel_title}'s To-Do Queue!", icon="📋")
                st.rerun()

        if active_report.live_signals_used:
            with st.expander(f"📡 Live Trend Signals Scanned ({len(active_report.live_signals_used)} headlines)", expanded=False):
                for sig in active_report.live_signals_used[:12]:
                    st.caption(f"• {sig}")

        long_recs = [r for r in active_report.recommendations if r.content_type != "short"]
        short_recs = [r for r in active_report.recommendations if r.content_type == "short"]

        if long_recs:
            st.markdown("##### 📺 Top Long-Form Video Picks (16:9)")
            for idx_r, rec in enumerate(long_recs):
                _render_trend_recommendation_card(
                    sel_cid,
                    sel_title,
                    rec,
                    card_idx=idx_r,
                    key_prefix="s0_tr_long",
                    youtube_playlists=yt_playlists,
                )

        if short_recs:
            st.markdown("##### 📱 Companion Vertical Shorts Picks (9:16)")
            for idx_s, rec in enumerate(short_recs):
                _render_trend_recommendation_card(
                    sel_cid,
                    sel_title,
                    rec,
                    card_idx=100 + idx_s,
                    key_prefix="s0_tr_short",
                    youtube_playlists=yt_playlists,
                )
    else:
        st.info(
            f"👆 Click **🔍 Research {sel_title}** above to scan live US/India trends, news & calendars "
            f"(automatically skipping every video already in your projects or To-Do Queue) — or click **🌍 Research All 5 Channels** "
            f"to generate a fresh weekly slate for all 4 US channels + DharmaGatha at once!"
        )

    # Cross-channel master board when user ran "Research All 5 Channels"
    batch_cids = st.session_state.get("trend_all5_batch_cids") or []
    other_batch_cids = [c for c in batch_cids if c != sel_cid]
    if other_batch_cids:
        with st.expander(f"🌍 All-Channel Trend Slate ({len(batch_cids)} Channels Researched — 1-Click Switch & Create)", expanded=True):
            for b_cid in other_batch_cids:
                b_dict = st.session_state.get(f"trend_report_{b_cid}")
                b_rep: Optional[TrendResearchReport] = None
                if isinstance(b_dict, dict):
                    try:
                        b_rep = TrendResearchReport.model_validate(b_dict)
                    except Exception:
                        b_rep = None
                if b_rep is None:
                    b_rep = load_channel_trend_report(db, b_cid)
                if not b_rep or not b_rep.recommendations:
                    continue
                st.markdown(f"###### 📺 {b_rep.channel_name}")
                if b_rep.market_summary:
                    st.caption(b_rep.market_summary)
                # Show top 1 Long + top 1 Short per sibling channel cleanly
                top_long = next((r for r in b_rep.recommendations if r.content_type != "short"), None)
                top_short = next((r for r in b_rep.recommendations if r.content_type == "short"), None)
                picks = [p for p in (top_long, top_short) if p is not None]
                for p_idx, p_rec in enumerate(picks):
                    _render_trend_recommendation_card(
                        b_cid,
                        b_rep.channel_name or b_cid,
                        p_rec,
                        card_idx=500 + p_idx,
                        key_prefix="s0_all5",
                        show_channel_badge=True,
                    )


def _resolve_step4_5_publish_context(pid: str, a1: Agent1Output, a3: Agent3Output) -> Dict[str, Any]:
    """Resolves channel, YouTube links, peak schedule & 9:16 Reel candidates shared by Step 04 (YouTube) and Step 05 (Meta)."""
    fresh_proj = db.get_project(pid) or {}
    pub_logs = db.get_publish_records(project_id=pid, limit=12)

    def _rec_is_short_ctx(rec: Dict[str, Any]) -> bool:
        st_l = str(rec.get("status") or "").lower()
        wu_l = str(rec.get("watch_url") or "").lower()
        ti_l = str(rec.get("title") or "").lower()
        if "short" in st_l or "/shorts/" in wu_l or "#shorts" in ti_l:
            return True
        if "full video" in st_l:
            return False
        vid_chk = str(rec.get("video_id") or "").strip()
        return is_youtube_short_video(vid_chk) if vid_chk else False

    long_pub_rec = next((r for r in pub_logs if r.get("video_id") and not _rec_is_short_ctx(r)), None)
    resolved_long_url = ""
    if long_pub_rec and long_pub_rec.get("video_id"):
        resolved_long_url = f"https://www.youtube.com/watch?v={str(long_pub_rec['video_id']).strip()}"
    elif fresh_proj.get("youtube_video_id"):
        _pv = str(fresh_proj["youtube_video_id"]).strip()
        if not is_youtube_short_video(_pv):
            resolved_long_url = f"https://www.youtube.com/watch?v={_pv}"

    connected_chs = list_connected_youtube_channels(cfg, db)
    proj_ch_id = str(fresh_proj.get("target_channel_id") or "").strip()
    proj_ch_title = str(fresh_proj.get("target_channel_title") or "").strip()
    active_ch_id = proj_ch_id or st.session_state.get("omni_channel_id", "")
    target_ch_display = proj_ch_title or st.session_state.get("omni_channel_title") or "YouTube"
    ch_prof = db.get_channel_profile(active_ch_id) if active_ch_id else None
    ch_country = str((ch_prof or {}).get("country") or "").strip()
    long_sched_rec = get_recommended_publish_schedule(
        active_ch_id,
        target_ch_display,
        country=ch_country,
        language_tone=a1.language_tone,
        niche=a1.niche,
        is_short=False,
    )

    short_candidates: List[Dict[str, Any]] = []
    canonical_topic_title = (a1.selected_title or (a1.title_options[0] if a1.title_options else "") or a1.topic).strip()
    default_short_p = Path(a3.video_9x16_shorts_path) if getattr(a3, "video_9x16_shorts_path", "") else None
    if _safe_file_size(default_short_p) > 16384:
        base_sh_title = resolve_guaranteed_short_title(
            canonical_topic_title,
            fallback_title=a1.topic,
            topic=a1.topic,
            suffix_tag="",
        )
        short_candidates.append({
            "label": (
                f"📱 Standalone Short ({a3.shorts_duration_sec:.1f}s)"
                if (getattr(a1, "video_format", "") == "short_only" or getattr(a3, "video_format", "") == "short_only")
                else f"🎯 Hook Short #1 ({a3.shorts_duration_sec:.1f}s)"
            ),
            "path": default_short_p,
            "default_title": base_sh_title,
            "dur_label": f"{a3.shorts_duration_sec:.1f}s",
        })

    openshorts_dir = Path(a3.project_dir) / "renders" / "openshorts"
    os_manifest_by_name: Dict[str, Dict[str, Any]] = {}
    os_manifest_p = openshorts_dir / "openshorts_manifest.json"
    if os_manifest_p.exists():
        try:
            raw_os_list = json.loads(os_manifest_p.read_text(encoding="utf-8"))
            if isinstance(raw_os_list, list):
                for item in raw_os_list:
                    if isinstance(item, dict) and item.get("path"):
                        os_manifest_by_name[Path(str(item["path"])).name] = item
        except Exception:
            pass
    for item in (getattr(a3, "extra_shorts", None) or []) + (st.session_state.get(f"openshorts_res_{pid}") or []):
        if isinstance(item, dict) and item.get("path"):
            os_manifest_by_name.setdefault(Path(str(item["path"])).name, item)

    if openshorts_dir.exists():
        for idx_os_f, os_mp4 in enumerate(sorted(openshorts_dir.glob("openshort_*.mp4")), start=1):
            if _safe_file_size(os_mp4) <= 16384:
                continue
            meta = os_manifest_by_name.get(os_mp4.name, {})
            raw_lbl = str(meta.get("title") or f"Detail Short #{idx_os_f:02d}").strip()
            os_dur = float(meta.get("duration_sec") or 0.0)
            dur_tag = f"{os_dur:.0f}s" if os_dur > 0 else "9:16"
            clean_topic = raw_lbl.split("—", 1)[1].strip() if "—" in raw_lbl else raw_lbl
            short_candidates.append({
                "label": f"✂️ Detail Short #{idx_os_f}: {clean_topic[:56]} ({dur_tag})",
                "path": os_mp4,
                "default_title": resolve_guaranteed_short_title(
                    str(meta.get("clean_title") or clean_topic),
                    fallback_title=f"{canonical_topic_title} (Part {idx_os_f})" if canonical_topic_title else "",
                    topic=a1.topic,
                    suffix_tag="",
                ),
                "dur_label": dur_tag,
            })

    if not short_candidates:
        short_candidates.append({
            "label": "📱 No 9:16 Short/Reel rendered yet",
            "path": None,
            "default_title": canonical_topic_title,
            "dur_label": "—",
        })

    return {
        "fresh_proj": fresh_proj,
        "connected_chs": connected_chs,
        "active_ch_id": active_ch_id,
        "target_ch_display": target_ch_display,
        "ch_country": ch_country,
        "canonical_topic_title": canonical_topic_title,
        "resolved_long_url": resolved_long_url,
        "short_candidates": short_candidates,
        "long_sched_rec": long_sched_rec,
        "pub_logs": pub_logs,
    }


# ==============================================================================
# PRE-STEP (STEP 0) — CHANNEL, BRANDING & STRATEGY CALENDAR
# ==============================================================================
if step == 0:
    # Daily Channel Notifications — shows which channels should generate / publish TODAY!
    _today_dt = datetime.datetime.now()
    _today_wd = _today_dt.weekday()
    _today_name = _today_dt.strftime("%A, %d %b %Y")
    _due_rows: List[Dict[str, Any]] = []
    for _ch_n in all_studio_channels:
        _cid_n = str(_ch_n.get("channel_id") or "")
        _ctitle_n = str(_ch_n.get("channel_title") or _cid_n)
        _bp_n = match_blueprint_for_channel(_cid_n, _ctitle_n) or {}
        _pub_days_n = list(_bp_n.get("publish_days") or [0, 3])
        _is_pub_day = _today_wd in _pub_days_n
        _ch_projs_n = db.list_projects_for_channel(_cid_n, channel_title=_ctitle_n, limit=25)
        _ready_cnt = sum(1 for p in _ch_projs_n if int(p.get("_stage_rank", 4)) == 1)
        _today_pub = sum(
            1 for p in _ch_projs_n
            if int(p.get("_stage_rank", 4)) == 0 and str(p.get("updated_at") or "").startswith(_today_dt.strftime("%Y-%m-%d"))
        )
        _due_rows.append({
            "cid": _cid_n,
            "title": _ctitle_n,
            "is_long_day": _is_pub_day,
            "ready_cnt": _ready_cnt,
            "today_pub": _today_pub,
            "short_goal": int(_bp_n.get("weekly_shorts_goal") or 5),
        })

    if _due_rows:
        with st.container(border=True):
            st.markdown(f"#### 🔔 Today's Channel Action Desk — **{_today_name}**")
            _notif_cols = st.columns(min(5, max(1, len(_due_rows))))
            for _ni, _nr in enumerate(_due_rows[:5]):
                with _notif_cols[_ni]:
                    if _nr["today_pub"] > 0:
                        _badge = "✅ Published Today"
                        _sub = "Long/Short up · check comments"
                    elif _nr["ready_cnt"] > 0 and _nr["is_long_day"]:
                        _badge = f"🚀 Publish Ready ({_nr['ready_cnt']})"
                        _sub = "Long Video due today!"
                    elif _nr["is_long_day"]:
                        _badge = "🎬 Generate Long + Short"
                        _sub = "Scheduled publish day today"
                    else:
                        _badge = "📱 Generate 1 Short"
                        _sub = f"{_nr['ready_cnt']} ready to publish" if _nr["ready_cnt"] else "Prep next Long video"
                    st.markdown(f"**{_nr['title'][:18]}**\n\n{_badge}")
                    st.caption(_sub)
                    if st.button("Open Queue", key=f"today_open_{_nr['cid']}", use_container_width=True):
                        st.session_state["omni_channel_id"] = _nr["cid"]
                        st.session_state["omni_channel_title"] = _nr["title"]
                        _apply_channel_defaults_to_session(_nr["cid"], _nr["title"], force=False)
                        st.rerun()

    st.markdown(
        '<div class="omni-eyebrow"><span class="omni-eyebrow-dot"></span>AUTOPILOT SETUP · STEP 00</div>'
        '<h2 class="omni-section-h2">Connect Your YouTube Channel &amp; Playlist<span class="accent-dot">.</span></h2>'
        '<div class="omni-section-sub">Choose where your long-form video and 9:16 Hook Short will publish automatically.</div>',
        unsafe_allow_html=True,
    )

    selected_ch_auth_ok = True
    with st.container(border=True):
        if all_studio_channels:
            ch_labels: List[str] = []
            ch_by_label: Dict[str, Optional[Dict[str, Any]]] = {}
            default_ch_idx = 0
            cur_cid = st.session_state.get("omni_channel_id", "")

            for i, ch in enumerate(all_studio_channels):
                cid = ch.get("channel_id") or ""
                base_lbl = _format_channel_label(ch, with_icon=True)
                lbl = base_lbl
                n_dup = 2
                while lbl in ch_by_label:
                    lbl = f"{base_lbl} #{n_dup}"
                    n_dup += 1
                ch_labels.append(lbl)
                ch_by_label[lbl] = ch
                if cid == cur_cid:
                    default_ch_idx = i

            offline_lbl = "🎬 Create Offline / Choose Channel Later"
            ch_labels.append(offline_lbl)
            ch_by_label[offline_lbl] = None

            ch_col, pl_col, sync_col = st.columns([1.25, 0.95, 0.55])
            with ch_col:
                picked_ch_lbl = st.selectbox(
                    "📺 Target YouTube Channel:",
                    options=ch_labels,
                    index=default_ch_idx,
                    key="prestep_channel_sel",
                )
                picked_ch = ch_by_label[picked_ch_lbl]
                if picked_ch:
                    new_cid = picked_ch.get("channel_id") or ""
                    new_ctitle = picked_ch.get("channel_title") or "Connected Channel"
                    if new_cid != st.session_state.get("omni_channel_id"):
                        st.session_state["omni_channel_id"] = new_cid
                        st.session_state["omni_channel_title"] = new_ctitle
                        st.session_state["omni_playlist_id"] = "NONE"
                        st.session_state["omni_playlist_title"] = "(No Playlist)"
                        _apply_channel_defaults_to_session(
                            new_cid,
                            new_ctitle,
                            force=not bool(st.session_state.get("agent1_output")),
                        )
                        # Smart auto-suggest Religious & Devotional BGM + Indian Mythic Comic Visuals for DharmaGatha!
                        low_c = new_ctitle.lower()
                        ch_prof_sw = db.get_channel_profile(new_cid) or {}
                        if not (ch_prof_sw.get("default_bgm_preset") or "").strip() and (
                            is_dharmagatha_channel(new_ctitle)
                            or any(k in low_c for k in ("shyam", "bhakti", "dharm", "katha", "ram", "krishna", "shiv", "devotion", "spirit", "relig", "temple", "sanatan", "gita"))
                        ):
                            if "Religious & Devotional" in SUPPORTED_NICHES:
                                st.session_state["omni_niche"] = "Religious & Devotional"
                            if DHARMAGATHA_COMIC_PRESET in CINEMA_STYLE_PRESETS:
                                st.session_state["omni_cinema_preset"] = DHARMAGATHA_COMIC_PRESET
                                st.session_state["input_cinema_preset_s1"] = DHARMAGATHA_COMIC_PRESET
                                st.session_state["cinema_preset_s2"] = DHARMAGATHA_COMIC_PRESET
                                st.session_state["render_cinema_preset_sel"] = DHARMAGATHA_COMIC_PRESET
                            for b_k in BGM_SCORE_PRESETS.keys():
                                if "Indian Devotional" in b_k:
                                    st.session_state["omni_bgm_preset"] = b_k
                                    break
                else:
                    st.session_state["omni_channel_id"] = ""
                    st.session_state["omni_channel_title"] = "Offline / Select Later"
                    st.session_state["omni_playlist_id"] = "NONE"
                    st.session_state["omni_playlist_title"] = "(No Playlist)"

            sel_cid = st.session_state.get("omni_channel_id", "")
            is_local_ch_profile = bool(sel_cid and not sel_cid.startswith("UC"))
            sel_creds = None
            if sel_cid and not is_local_ch_profile:
                sel_creds, _ = get_valid_youtube_credentials(cfg, db, channel_id=sel_cid)
                selected_ch_auth_ok = sel_creds is not None
            elif is_local_ch_profile:
                selected_ch_auth_ok = False

            with pl_col:
                if sel_cid and selected_ch_auth_ok:
                    playlists = _get_cached_youtube_playlists(sel_cid)
                    pl_map: Dict[str, str] = {"(No Playlist)": "NONE"}
                    for pl in playlists:
                        pl_map[f"📂 {pl['title']}"] = pl["id"]
                    pl_keys = list(pl_map.keys())
                    cur_pl_id = st.session_state.get("omni_playlist_id", "NONE")
                    pl_idx = 0
                    for pi, pk in enumerate(pl_keys):
                        if pl_map[pk] == cur_pl_id:
                            pl_idx = pi
                            break
                    picked_pl_lbl = st.selectbox(
                        f"📂 Target Playlist ({len(playlists)} found on channel):",
                        options=pl_keys,
                        index=pl_idx,
                        key=f"prestep_pl_sel_{sel_cid}",
                    )
                    st.session_state["omni_playlist_id"] = pl_map[picked_pl_lbl]
                    st.session_state["omni_playlist_title"] = picked_pl_lbl.replace("📂 ", "")
                elif sel_cid and is_local_ch_profile:
                    prof_lpl = db.get_channel_profile(sel_cid) or {}
                    try:
                        loc_pls = [p["title"] for p in json.loads(prof_lpl.get("default_playlists_json") or "[]") if isinstance(p, dict) and p.get("title")]
                    except Exception:
                        loc_pls = []
                    picked_lpl = st.selectbox(
                        f"📂 Planned Channel Playlists ({len(loc_pls)} ready):",
                        options=["(No Playlist)"] + [f"📂 {t}" for t in loc_pls],
                        index=0,
                        key=f"prestep_local_pl_sel_{sel_cid}",
                    )
                    st.session_state["omni_playlist_id"] = "NONE"
                    st.session_state["omni_playlist_title"] = picked_lpl.replace("📂 ", "")
                else:
                    st.selectbox("📂 Target Playlist:", options=["(Connect/Select Channel First)"], disabled=True, key="prestep_pl_disabled")

            with sync_col:
                st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                if st.button(
                    "🔄 Sync YouTube",
                    use_container_width=True,
                    help="Pulls updated Channel Names, @Handles, Profile Pictures & Stats live from YouTube.",
                    key="prestep_sync_yt_meta_btn",
                ):
                    with st.spinner("Syncing live channel names & branding from YouTube..."):
                        synced_chs = sync_connected_youtube_channels_metadata(cfg, db)
                        st.session_state["ch_stats_cache"] = {}
                        st.session_state.pop("ch_overview_cache", None)
                        st.session_state.pop("yt_playlists_cache", None)
                        st.session_state.pop("prestep_channel_sel", None)
                        st.session_state["_yt_channels_live_synced"] = True
                    st.toast(f"Synced {len(synced_chs)} YouTube channel(s) live!", icon="🔄")
                    st.rerun()

            if sel_cid:
                if selected_ch_auth_ok:
                    st.success(f"✅ **{st.session_state.get('omni_channel_title')}** is connected and ready for direct publishing (channel defaults auto-applied).")
                elif is_local_ch_profile:
                    st.info(
                        f"🧪 **{st.session_state.get('omni_channel_title')}** is loaded with full Branding, Playlists, Video To-Do Queue, and Default Voice/BGM/SFX! "
                        f"You can create videos immediately — connect Google OAuth below whenever you want 1-click direct YouTube uploads."
                    )
                else:
                    st.warning(
                        f"⚠️ **{st.session_state.get('omni_channel_title')} needs quick reconnection** — "
                        f"click below to sign in again so your playlists and uploads stay active."
                    )

            # Inline Create New Playlist widget for the selected channel
            if sel_cid and selected_ch_auth_ok:
                with st.expander(f"➕ Create a New Playlist on {st.session_state.get('omni_channel_title')}", expanded=False):
                    npl_c1, npl_c2, npl_c3 = st.columns([1.8, 0.9, 1.0])
                    with npl_c1:
                        new_pl_title = st.text_input("New Playlist Name:", placeholder="e.g., Khatu Shyam Katha, Class 10 Maths...", key="prestep_new_pl_title")
                    with npl_c2:
                        new_pl_priv = st.selectbox("Privacy:", options=["public", "unlisted", "private"], index=0, key="prestep_new_pl_priv")
                    with npl_c3:
                        st.markdown("<div style='height:26px'></div>", unsafe_allow_html=True)
                        if st.button("➕ Create Playlist", use_container_width=True, key="prestep_create_pl_btn"):
                            created_pl, pl_msg = create_youtube_playlist(
                                new_pl_title,
                                privacy_status=new_pl_priv,
                                channel_id=st.session_state.get("omni_channel_id"),
                                config=cfg,
                                db=db,
                            )
                            if created_pl:
                                st.session_state.get("yt_playlists_cache", {}).pop(sel_cid, None)
                                st.session_state["omni_playlist_id"] = created_pl["id"]
                                st.session_state["omni_playlist_title"] = created_pl["title"]
                                st.success(pl_msg)
                                st.rerun()
                            else:
                                st.error(pl_msg)
        else:
            st.warning("🔒 **No YouTube Channel Connected Yet** — Connect your first channel below, or proceed to Step 1 in offline mode.")

    with st.expander(
        "➕ Connect or Manage YouTube Channels",
        expanded=(
            not all_connected_channels
            or not selected_ch_auth_ok
            or bool(st.session_state.get("newly_connected_secret_toml"))
        ),
    ):
        _render_connect_channel_drawer("prestep", all_connected_channels)

    cur_ch_id_s0 = st.session_state.get("omni_channel_id", "")
    cur_ch_title_s0 = st.session_state.get("omni_channel_title", "Connected Channel")
    if cur_ch_id_s0:
        ch_tab_trends, ch_tab_todo, ch_tab1, ch_tab0, ch_tab2 = st.tabs([
            "🔥 AI Trend Researcher (Live Topics)",
            "📋 Video To-Do Queue & Playlists",
            "🎨 Channel Branding (Name, Pic, Banner, Bio & Defaults)",
            "📊 Channel Stats & Videos",
            "📅 Monthly Strategy Calendar",
        ])
        with ch_tab_trends:
            _render_channel_trend_researcher_tab(cur_ch_id_s0, cur_ch_title_s0, selected_ch_auth_ok, all_studio_channels)
        with ch_tab_todo:
            _render_channel_todo_tab(cur_ch_id_s0, cur_ch_title_s0, selected_ch_auth_ok)
        with ch_tab1:
            _render_channel_branding_tab(cur_ch_id_s0, cur_ch_title_s0, selected_ch_auth_ok)
        with ch_tab0:
            _render_channel_stats_tab(cur_ch_id_s0, cur_ch_title_s0, selected_ch_auth_ok, all_connected_channels)
        with ch_tab2:
            _render_channel_calendar_tab(cur_ch_id_s0, cur_ch_title_s0)

    st.markdown("")
    if st.button("Continue to Topic & Plan ➡️", type="primary", use_container_width=True):
        st.session_state["omni_step"] = 1
        if st.session_state.get("omni_project_id"):
            db.update_project_stage(
                st.session_state["omni_project_id"],
                current_step=1,
                target_channel_id=st.session_state.get("omni_channel_id", ""),
                target_channel_title=st.session_state.get("omni_channel_title", ""),
                target_playlist_id=st.session_state.get("omni_playlist_id", "NONE"),
                target_playlist_title=st.session_state.get("omni_playlist_title", "(No Playlist)"),
            )
        st.rerun()


# ==============================================================================
# STEP 1 — TOPIC, TITLES & STORYBOARD PLAN
# ==============================================================================
elif step == 1:
    st.markdown(
        (
            '<div class="omni-hero-strip">'
            '<div>'
            '<div class="omni-eyebrow"><span class="omni-eyebrow-dot"></span>01 · BUILT TO GO VIRAL</div>'
            '<div class="omni-hero-title">Create <span class="omni-hero-grad">Faceless AI Videos</span> on Autopilot.</div>'
            '<div class="omni-section-sub" style="margin:0;">Pick a copyright-free studio template below or type any topic — OmniCreator scripts, generates via Google Flow, adds voiceover &amp; captions, and publishes to YouTube.</div>'
            '</div>'
            '<div class="omni-hero-pills">'
            '<span class="omni-pill-mini">⚡ Flow 6-Clip Bulk</span>'
            '<span class="omni-pill-mini">🎬 16:9 + 9:16 Shorts</span>'
            '<span class="omni-pill-mini">🔊 Auto VO + Captions</span>'
            '<span class="omni-pill-mini">🚀 1-Click YouTube</span>'
            '</div>'
            '</div>'
        ),
        unsafe_allow_html=True,
    )

    mode_opts = ["standalone", "series", "reel_miner"]
    cur_cm = st.session_state.get("omni_creation_mode", "standalone")
    picked_cm = st.radio(
        "🎬 Studio Mode:",
        options=mode_opts,
        index=mode_opts.index(cur_cm) if cur_cm in mode_opts else 0,
        format_func=lambda m: (
            "🎬 Standalone Video (Single Topic)"
            if m == "standalone"
            else (
                "🎞️ Series Engine (Multi-Episode Saga · Locked Cast & Cliffhangers)"
                if m == "series"
                else "⛏️ Viral Reel Miner (YouTube URL → 9:16 Reels · $0)"
            )
        ),
        horizontal=True,
        key="s1_creation_mode_radio",
    )
    st.session_state["omni_creation_mode"] = picked_cm

    if picked_cm == "reel_miner":
        rm_pid = st.session_state.get("omni_project_id") or "reel_miner_workspace"
        rm_proj_dir = cfg.projects_dir / f"{sanitize_slug(rm_pid)}_reel_miner"
        with st.container(border=True):
            st.markdown("#### ⛏️ YouTube Viral Reel Miner ($0 Local FFmpeg + AI / Heatmap Hook Finder)")
            st.caption(
                "Paste any public YouTube video link to download it, score the highest-retention moments "
                "(using Gemini + YouTube Most-Replayed heatmap + transcript hooks), and export 9:16 vertical Reels with synced captions."
            )
            _render_viral_reel_miner_youtube_ui(
                out_dir=rm_proj_dir / "renders" / "openshorts",
                flow_custom_dir=rm_proj_dir / "custom_assets",
                key_prefix="s1_rm_",
                pid=rm_pid,
                cfg=cfg,
                any_busy=False,
                allow_send_to_publish=True,
            )
        st.stop()

    if picked_cm == "series":
        _render_series_engine_hub()
    else:
        has_existing_plan = bool(st.session_state.get("agent1_output"))
        with st.expander(
            "🎨 Studio Templates — Pick a Format to Auto-Configure Niche, Voice & Cinema Style",
            expanded=not has_existing_plan,
        ):
            for row_start in range(0, len(STUDIO_TEMPLATES), 3):
                t_cols = st.columns(3)
                for col, tpl in zip(t_cols, STUDIO_TEMPLATES[row_start : row_start + 3]):
                    with col:
                        img_uri = _load_ui_asset_b64(tpl["image"])
                        img_tag = f'<img src="{img_uri}" alt="{tpl["title"]}" />' if img_uri else ""
                        st.markdown(
                            (
                                '<div class="omni-tpl-card">'
                                '<div class="omni-tpl-media">'
                                f'{img_tag}'
                                '<div class="omni-tpl-overlay"></div>'
                                f'<span class="omni-tpl-badge">{tpl["badge"]}</span>'
                                f'<span class="omni-tpl-len">{tpl["length_lbl"]}</span>'
                                '</div>'
                                '<div class="omni-tpl-body">'
                                f'<div class="omni-tpl-title">{tpl["title"]}</div>'
                                f'<div class="omni-tpl-desc">{tpl["desc"]}</div>'
                                '</div>'
                                '</div>'
                            ),
                            unsafe_allow_html=True,
                        )
                        if st.button(
                            f"Use {tpl['title'].split(' ')[0]} Template →",
                            key=f"use_tpl_{tpl['id']}",
                            use_container_width=True,
                        ):
                            if tpl["niche"] in SUPPORTED_NICHES:
                                st.session_state["omni_niche"] = tpl["niche"]
                                st.session_state["input_niche_field"] = tpl["niche"]
                            if tpl["language"] in SUPPORTED_LANGUAGES:
                                st.session_state["omni_language"] = tpl["language"]
                                st.session_state["input_lang_field"] = tpl["language"]
                            tpl_fmt = str(tpl.get("video_format") or "long_and_short")
                            st.session_state["omni_video_format"] = tpl_fmt
                            st.session_state["input_video_format_field"] = tpl_fmt
                            st.session_state["omni_target_minutes"] = float(tpl["minutes"])
                            if tpl_fmt == "short_only":
                                tpl_sec = max(15, min(120, int(round(float(tpl["minutes"]) * 60.0))))
                                st.session_state["omni_short_seconds"] = tpl_sec
                                st.session_state["input_short_sec_field"] = tpl_sec
                            else:
                                st.session_state["input_dur_field"] = float(tpl["minutes"])
                            if tpl["cinema"] in CINEMA_STYLE_PRESETS:
                                st.session_state["omni_cinema_preset"] = tpl["cinema"]
                            if not (st.session_state.get("omni_topic") or "").strip():
                                st.session_state["omni_topic"] = tpl["sample_topic"]
                                st.session_state["input_topic_field"] = tpl["sample_topic"]
                            st.toast(f"Applied '{tpl['title']}' studio template!", icon="✨")
                            st.rerun()

        st.markdown(
            '<div class="omni-eyebrow"><span class="omni-eyebrow-dot"></span>HOW IT WORKS · STEP 01</div>'
            '<h2 class="omni-section-h2">Topic, Titles &amp; Storyboard Plan<span class="accent-dot">.</span></h2>',
            unsafe_allow_html=True,
        )

        # Quick-Pick Bar from Selected Channel's Video To-Do Queue + Live AI Trend Researcher!
        s1_active_cid = st.session_state.get("omni_channel_id", "")
        s1_active_ctitle = st.session_state.get("omni_channel_title", "")
        if s1_active_cid:
            # Inline Live Trend Research Quick-Strip right above Topic Input
            s1_tr_dict = st.session_state.get(f"trend_report_{s1_active_cid}")
            s1_tr_rep: Optional[TrendResearchReport] = None
            if isinstance(s1_tr_dict, dict):
                try:
                    s1_tr_rep = TrendResearchReport.model_validate(s1_tr_dict)
                except Exception:
                    s1_tr_rep = None
            if s1_tr_rep is None:
                s1_tr_rep = load_channel_trend_report(db, s1_active_cid)
                if s1_tr_rep is not None:
                    st.session_state[f"trend_report_{s1_active_cid}"] = s1_tr_rep.model_dump()

            with st.container(border=True):
                if s1_tr_rep and s1_tr_rep.recommendations:
                    tr_s1_c1, tr_s1_c2, tr_s1_c3 = st.columns([1.85, 0.72, 0.58])
                    with tr_s1_c1:
                        tr_opt_map = {
                            f"{'⭐ ' if r.is_primary_pick else ''}{'📱' if r.content_type == 'short' else '📺'} {r.title} (🔥 {r.viral_score})": r
                            for r in s1_tr_rep.recommendations
                        }
                        picked_tr_lbl = st.selectbox(
                            f"🔥 Live Trending Topics Researched for {s1_active_ctitle} ({len(s1_tr_rep.recommendations)} fresh):",
                            options=list(tr_opt_map.keys()),
                            index=0,
                            key=f"s1_quick_trend_sel_{s1_active_cid}",
                        )
                    with tr_s1_c2:
                        st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                        if st.button("⚡ Use Trending Topic", type="primary", use_container_width=True, key=f"s1_quick_trend_use_{s1_active_cid}"):
                            _launch_trend_topic_into_step1(s1_active_cid, s1_active_ctitle, tr_opt_map[picked_tr_lbl])
                            st.toast(f"Loaded trending topic for {s1_active_ctitle}!", icon="🔥")
                            st.rerun()
                    with tr_s1_c3:
                        st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                        if st.button("🔄 Refresh", use_container_width=True, key=f"s1_quick_trend_ref_{s1_active_cid}"):
                            with st.spinner(f"Scanning live trends for {s1_active_ctitle}..."):
                                fresh_rep = research_trending_topics_for_channel(
                                    s1_active_cid,
                                    s1_active_ctitle,
                                    db=db,
                                    config=cfg,
                                    num_long=3,
                                    num_short=2,
                                    save_to_cache=True,
                                )
                                st.session_state[f"trend_report_{s1_active_cid}"] = fresh_rep.model_dump()
                            st.toast(f"Refreshed {len(fresh_rep.recommendations)} live trending ideas!", icon="🔥")
                            st.rerun()
                else:
                    tr_e1, tr_e2 = st.columns([2.1, 0.9])
                    with tr_e1:
                        st.markdown(f"🔥 **Need a viral topic for {s1_active_ctitle}?**")
                        st.caption("Scan live Google Search + US/India RSS trends tailored to this channel's niche, RPM & visual engine (skipping past videos).")
                    with tr_e2:
                        if st.button("🔍 Find Trending Topics", type="primary", use_container_width=True, key=f"s1_quick_trend_init_{s1_active_cid}"):
                            with st.spinner(f"Researching live trending topics for {s1_active_ctitle}..."):
                                fresh_rep = research_trending_topics_for_channel(
                                    s1_active_cid,
                                    s1_active_ctitle,
                                    db=db,
                                    config=cfg,
                                    num_long=3,
                                    num_short=2,
                                    save_to_cache=True,
                                )
                                st.session_state[f"trend_report_{s1_active_cid}"] = fresh_rep.model_dump()
                            st.toast(f"Found {len(fresh_rep.recommendations)} live trending ideas!", icon="🔥")
                            st.rerun()

            s1_pending_todos = [
                t for t in db.list_channel_todos(s1_active_cid)
                if t.get("status") in ("todo", "in_progress")
            ]
            if s1_pending_todos:
                with st.container(border=True):
                    qt_c1, qt_c2 = st.columns([2.1, 0.9])
                    with qt_c1:
                        todo_opt_map = {
                            f"{'📱' if t.get('content_type') == 'short' else '📺'} [{t.get('playlist_name') or 'General'}] {t['title']}": t
                            for t in s1_pending_todos
                        }
                        picked_qt_lbl = st.selectbox(
                            f"📋 Pick Next Video from {s1_active_ctitle}'s To-Do Queue ({len(s1_pending_todos)} planned):",
                            options=list(todo_opt_map.keys()),
                            index=0,
                            key=f"s1_quick_todo_sel_{s1_active_cid}",
                        )
                    with qt_c2:
                        st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                        if st.button("⚡ Load Topic & Channel Defaults", use_container_width=True, key=f"s1_quick_todo_load_{s1_active_cid}"):
                            _launch_todo_item_into_step1(s1_active_cid, s1_active_ctitle, todo_opt_map[picked_qt_lbl])
                            st.toast(f"Loaded '{todo_opt_map[picked_qt_lbl]['title'][:42]}' + {s1_active_ctitle} audio defaults!", icon="📋")
                            st.rerun()

            # Show loaded Trend Brief callout if the active topic came from Trend Researcher
            active_tr_brief = st.session_state.get("omni_active_trend_brief")
            if (
                isinstance(active_tr_brief, dict)
                and (active_tr_brief.get("title") or "").strip()
                and (active_tr_brief.get("title") or "").strip().lower() == (st.session_state.get("omni_topic") or "").strip().lower()
            ):
                with st.expander("🔥 Loaded Trend Research Brief (Why Trending · Hook · Engine Visual Plan)", expanded=False):
                    st.markdown(f"**📈 Why Trending Now:** {active_tr_brief.get('why_trending_now', '')} *({active_tr_brief.get('trend_signal_source', '')})*")
                    if active_tr_brief.get("opening_hook"):
                        st.markdown(f"**🎙️ Suggested Opening Hook:** _{active_tr_brief['opening_hook']}_")
                    if active_tr_brief.get("engine_visual_plan"):
                        st.markdown(f"**🎨 Engine Visual Plan:** {active_tr_brief['engine_visual_plan']}")
                    if active_tr_brief.get("thumbnail_concept"):
                        st.markdown(f"**🖼️ Thumbnail Concept:** {active_tr_brief['thumbnail_concept']}")

        with st.container(border=True):
            fmt_options = ["long_and_short", "short_only"]
            cur_fmt_s1 = st.session_state.get("omni_video_format", "long_and_short")
            if cur_fmt_s1 not in fmt_options:
                cur_fmt_s1 = "long_and_short"
            video_format_val = st.radio(
                "🎬 Video Format:",
                options=fmt_options,
                index=fmt_options.index(cur_fmt_s1),
                horizontal=True,
                format_func=lambda f: (
                    "📺 Long Video (16:9 + Auto Short Cutdown)"
                    if f == "long_and_short"
                    else "📱 Short Video Only (9:16 Vertical · Standalone Short)"
                ),
                help="Choose 'Short Video Only' to script, render, caption & publish a native 9:16 vertical Short on ANY topic without generating a horizontal 16:9 video.",
                key="input_video_format_field",
            )
            st.session_state["omni_video_format"] = video_format_val
            is_short_mode_s1 = video_format_val == "short_only"

            topic_val = st.text_input(
                "🎯 Video Topic:",
                value=st.session_state["omni_topic"],
                placeholder="e.g., Khatu Shyam Baba ka Rahasya, How Electric Cars Work, Python Tutorial for Beginners...",
                key="input_topic_field",
            )
            c1, c2, c3 = st.columns([1.2, 1.3, 0.9])
            with c1:
                niche_val = st.selectbox(
                    "🧭 Category:",
                    options=SUPPORTED_NICHES,
                    index=SUPPORTED_NICHES.index(st.session_state["omni_niche"])
                    if st.session_state["omni_niche"] in SUPPORTED_NICHES
                    else 0,
                    key="input_niche_field",
                )
            with c2:
                lang_val = st.selectbox(
                    "🗣️ Language & Voice Style:",
                    options=SUPPORTED_LANGUAGES,
                    index=SUPPORTED_LANGUAGES.index(st.session_state["omni_language"])
                    if st.session_state["omni_language"] in SUPPORTED_LANGUAGES
                    else 0,
                    key="input_lang_field",
                )
            with c3:
                if is_short_mode_s1:
                    cur_s_sec = int(st.session_state.get("omni_short_seconds", 45))
                    cur_s_sec = max(15, min(120, int(round(cur_s_sec / 15.0) * 15)))
                    short_sec_val = st.slider(
                        "⏱️ Short Length (sec):",
                        min_value=15,
                        max_value=120,
                        value=cur_s_sec,
                        step=15,
                        help="Native 9:16 YouTube Short runtime (30–60s recommended for maximum completion & loop rate).",
                        key="input_short_sec_field",
                    )
                    st.session_state["omni_short_seconds"] = int(short_sec_val)
                    dur_val = round(float(short_sec_val) / 60.0, 2)
                else:
                    cur_l_min = max(1.0, min(8.0, float(st.session_state.get("omni_target_minutes", 6.0))))
                    dur_val = st.slider(
                        "⏱️ Target Length (min):",
                        min_value=1.0,
                        max_value=8.0,
                        value=cur_l_min,
                        step=0.5,
                        help="Longer videos automatically include more visual scenes for smooth pacing.",
                        key="input_dur_field",
                    )

            # Visual Style selector right during Step 1 planning so character lock matches before scripting!
            _s1_cin_opts = list(CINEMA_STYLE_PRESETS.keys())
            _s1_cur_cin = st.session_state.get("omni_cinema_preset", DEFAULT_CINEMA_PRESET)
            if _s1_cur_cin not in _s1_cin_opts:
                _s1_cur_cin = _s1_cin_opts[0]
            _chosen_s1_plan_cin = st.selectbox(
                "🎥 Visual Style (Selected Before Character Lock & Scripting):",
                options=_s1_cin_opts,
                index=_s1_cin_opts.index(_s1_cur_cin),
                help="Locks your visual style up front so character lock portraits, storyboard cues, and scene renders stay 100% consistent.",
                key="input_cinema_preset_s1_plan",
            )
            st.session_state["omni_cinema_preset"] = _chosen_s1_plan_cin
            if is_comic_visual_preset(_chosen_s1_plan_cin) or is_dharmagatha_channel(st.session_state.get("omni_channel_title", ""), niche_val):
                _s1_vm_opts = ["cartoon_2d_full_bleed", "motion_comic_panel_fx"]
                _s1_cur_vm = st.session_state.get("omni_dharmagatha_visual_mode", "cartoon_2d_full_bleed")
                if _s1_cur_vm not in _s1_vm_opts:
                    _s1_cur_vm = "cartoon_2d_full_bleed"
                _s1_vm_pick = st.radio(
                    "🎨 Comic Animation Format (No Speech Bubbles):",
                    options=_s1_vm_opts,
                    index=_s1_vm_opts.index(_s1_cur_vm),
                    horizontal=True,
                    format_func=lambda v: (
                        "🎬 2D Cartoon Animation (Full-Bleed · No Speech Bubbles)"
                        if v == "cartoon_2d_full_bleed"
                        else "🖼️ Still Comic Panels — Clean (No Speech Bubbles · 0 Video Credits)"
                    ),
                    key="s1_dg_visual_mode",
                )
                st.session_state["omni_dharmagatha_visual_mode"] = _s1_vm_pick

            bgm_presets_s1 = list(BGM_SCORE_PRESETS.keys())
            cur_bgm_s1 = st.session_state.get("omni_bgm_preset", DEFAULT_BGM_PRESET)
            bgm_val_s1 = cur_bgm_s1
            st.caption(f"🔒 **Channel Audio Locked:** `{str(cur_bgm_s1)[:54]}` *(override only under Advanced below)*")
            with st.expander("⚙️ Advanced Music Override (Channel Locked by Default)", expanded=False):
                bgm_val_s1 = st.selectbox(
                    "🎼 Background Music Style:",
                    options=bgm_presets_s1,
                    index=bgm_presets_s1.index(cur_bgm_s1) if cur_bgm_s1 in bgm_presets_s1 else 0,
                    help="Locked automatically from your Channel Blueprint. Change only for a one-off episode.",
                    key="input_bgm_preset_s1",
                )
            st.session_state["omni_bgm_preset"] = bgm_val_s1

            _s1_btn_c1, _s1_btn_c2 = st.columns([1.4, 1.0])
            with _s1_btn_c1:
                run_a1 = st.button(
                    "📱 Create Short Video Plan, Titles & Storyboard" if is_short_mode_s1 else "✨ Create Video Plan, Titles & Storyboard",
                    type="primary",
                    use_container_width=True,
                )
            with _s1_btn_c2:
                if st.button(
                    "🤖 Produce Full Video in Antigravity",
                    use_container_width=True,
                    key="btn_s1_produce_antigravity",
                    help="Send this topic directly to Antigravity Workflow (`Gemini Neon XHigh` + Flow 2K + cached BGM + 12-lang dubs).",
                ):
                    if not topic_val.strip():
                        st.warning("Enter a video topic above first.")
                    else:
                        _s1_ag = dispatch_to_antigravity(
                            "produce",
                            {
                                "channel": str(st.session_state.get("omni_channel_title") or ""),
                                "topic": topic_val.strip(),
                                "minutes": float(dur_val),
                                "video_format": video_format_val,
                                "playlist": str(st.session_state.get("omni_playlist_title") or ""),
                            },
                            open_app=True,
                            db=db,
                        )
                        st.session_state["last_antigravity_dispatch"] = _s1_ag
                        st.info(f"⚡ {_s1_ag['message']}")
                        st.code(_s1_ag["prompt"], language="markdown")

        if run_a1:
            if not topic_val.strip():
                st.warning("Enter a video topic above to get started.")
            else:
                st.session_state["omni_series_id"] = ""
                st.session_state["omni_episode_number"] = 1
                st.session_state["omni_topic"] = topic_val.strip()
                st.session_state["omni_niche"] = niche_val
                st.session_state["omni_language"] = lang_val
                st.session_state["omni_video_format"] = video_format_val
                st.session_state["omni_target_minutes"] = float(dur_val)

                fmt_plan_lbl = "Short video plan (9:16)" if is_short_mode_s1 else "video plan"
                with st.status(f"✨ Creating {fmt_plan_lbl} for '{topic_val.strip()}'...", expanded=True) as plan_status:
                    st.write("🔍 Researching trending titles, audience questions & keywords via Gemini 4 Neon (XHigh)...")
                    try:
                        a1_obj = run_agent1_seo_and_storyboard(
                            topic=topic_val.strip(),
                            niche=niche_val,
                            language_tone=lang_val,
                            target_duration_minutes=float(dur_val),
                            video_format=video_format_val,
                            config=cfg,
                        )
                    except ModelUnavailableError as model_err:
                        _handle_local_llm_unavailable(
                            "produce",
                            {
                                "channel": str(st.session_state.get("omni_channel_title") or ""),
                                "topic": topic_val.strip(),
                                "minutes": float(dur_val),
                                "video_format": video_format_val,
                                "playlist": str(st.session_state.get("omni_playlist_title") or ""),
                            },
                            model_err,
                            status_box=plan_status,
                        )
                    st.write("📝 Saving titles, hooks & chapter storyboard to your workspace...")
                    pid = st.session_state.get("omni_project_id")
                    existing_proj_s1 = db.get_project(pid) if pid else None
                    # Start a fresh project record if the user entered a brand-new topic (never overwrite an older video!)
                    if not pid or (
                        existing_proj_s1
                        and sanitize_slug(existing_proj_s1.get("topic") or "") != sanitize_slug(topic_val.strip())
                    ):
                        pid = db.create_project(
                            topic_val.strip(),
                            niche_val,
                            lang_val,
                            float(dur_val),
                            video_format=video_format_val,
                            target_channel_id=st.session_state.get("omni_channel_id", ""),
                            target_channel_title=st.session_state.get("omni_channel_title", ""),
                            target_playlist_id=st.session_state.get("omni_playlist_id", "NONE"),
                            target_playlist_title=st.session_state.get("omni_playlist_title", "(No Playlist)"),
                        )
                        st.session_state["omni_project_id"] = pid
                    db.update_project_stage(
                        pid,
                        current_step=1,
                        status="step1_ready",
                        niche=niche_val,
                        language_tone=lang_val,
                        target_minutes=float(dur_val),
                        video_format=video_format_val,
                        agent1_data=a1_obj.model_dump(),
                        target_channel_id=st.session_state.get("omni_channel_id", ""),
                        target_channel_title=st.session_state.get("omni_channel_title", ""),
                        target_playlist_id=st.session_state.get("omni_playlist_id", "NONE"),
                        target_playlist_title=st.session_state.get("omni_playlist_title", "(No Playlist)"),
                    )
                    st.session_state["agent1_output"] = a1_obj.model_dump()
                    _clear_step1_widget_keys()
                    st.session_state["agent2_output"] = None
                    st.session_state["agent3_output"] = None
                    st.session_state["agent4_output"] = None
                    st.session_state["a1_just_generated_msg"] = (
                        f"✅ Your **{'Standalone Short (9:16)' if is_short_mode_s1 else 'Long + Short'}** titles, description & storyboard are ready in **{lang_val}** — customize anything below."
                    )
                    plan_status.update(label="✅ Video plan & storyboard ready!", state="complete", expanded=False)
                st.rerun()

    just_gen_msg = st.session_state.pop("a1_just_generated_msg", None)
    if just_gen_msg:
        st.success(just_gen_msg)

    a1_data = st.session_state.get("agent1_output")
    if a1_data:
        a1 = Agent1Output.model_validate(a1_data)
        a1_rev = int(st.session_state.get("a1_form_rev", 0))
        cur_selected_lang_s1 = st.session_state.get("input_lang_field", st.session_state.get("omni_language", a1.language_tone))
        cur_selected_fmt_s1 = st.session_state.get("input_video_format_field", st.session_state.get("omni_video_format", a1.video_format))
        if st.session_state.get("omni_creation_mode") != "series" and cur_selected_lang_s1 and cur_selected_lang_s1 != a1.language_tone:
            st.warning(
                f"⚠️ Language is now set to **{cur_selected_lang_s1}**, while the saved plan below was generated in **{a1.language_tone}**. "
                f"Click **✨ Create Video Plan, Titles & Storyboard** above to regenerate the titles, description, tags & storyboard in **{cur_selected_lang_s1}**."
            )
        if st.session_state.get("omni_creation_mode") != "series" and cur_selected_fmt_s1 and cur_selected_fmt_s1 != a1.video_format:
            fmt_new_lbl = "Short Video Only (9:16)" if cur_selected_fmt_s1 == "short_only" else "Long Video (16:9 + Short)"
            fmt_old_lbl = "Short Video Only (9:16)" if a1.video_format == "short_only" else "Long Video (16:9 + Short)"
            st.warning(
                f"⚠️ Video Format is now set to **{fmt_new_lbl}**, while the saved plan below was created for **{fmt_old_lbl}**. "
                f"Click the **Create Plan** button above to regenerate a native **{fmt_new_lbl}** storyboard!"
            )

        with st.expander("📊 Audience Insights & Trending Inspiration", expanded=False):
            if a1.competitor_insights:
                st.markdown("**Top Related Videos on YouTube:**")
                for comp in a1.competitor_insights:
                    st.markdown(
                        f"- **{comp.title}** ({comp.channel_title}) — `{comp.view_count:,} views`"
                    )
            st.markdown("**Key Viewer Questions to Answer:**")
            for q in a1.common_audience_questions:
                st.markdown(f"- {q}")

        with st.expander("📝 Video Title, Description & Thumbnail Concept", expanded=True):
            t_options = list(a1.title_options)
            default_idx = t_options.index(a1.selected_title) if a1.selected_title in t_options else 0
            title_pick_k = f"a1_title_pick_{a1_rev}"
            title_edit_k = f"a1_title_edit_{a1_rev}"

            def _sync_selected_title_to_input(pk: str = title_pick_k, ek: str = title_edit_k) -> None:
                st.session_state[ek] = st.session_state.get(pk, t_options[default_idx])

            picked_title = st.radio(
                "Pick Your Favorite Title:",
                options=t_options,
                index=default_idx,
                key=title_pick_k,
                on_change=_sync_selected_title_to_input,
            )
            if title_edit_k not in st.session_state:
                st.session_state[title_edit_k] = a1.selected_title or picked_title
            edited_title = st.text_input("Refine Selected Title:", key=title_edit_k)
            edited_desc = st.text_area("YouTube Description:", value=a1.seo_description, height=160, key=f"a1_desc_edit_{a1_rev}")
            edited_tags_str = st.text_area("Search Tags (comma-separated):", value=", ".join(a1.tags), height=82, key=f"a1_tags_edit_{a1_rev}")

            th_c1, th_c2 = st.columns(2)
            with th_c1:
                edited_thumb_hl = st.text_input("Thumbnail Headline (2–4 punchy words):", value=a1.thumbnail_hook_headline, key=f"a1_th_hl_{a1_rev}")
            with th_c2:
                edited_thumb_badge = st.text_input("Thumbnail Corner Badge:", value=a1.thumbnail_badge_label, key=f"a1_th_badge_{a1_rev}")
            edited_thumb_concept = st.text_input(
                "Thumbnail Visual Scene Idea:",
                value=a1.thumbnail_graphic_concept,
                key=f"a1_th_concept_{a1_rev}",
            )
            edited_bgm_style = st.text_input(
                "🎼 Background Music Mood:",
                value=a1.bgm_style_reference,
                key=f"a1_bgm_style_{a1_rev}",
            )
            edited_char_bible = st.text_area(
                "🎭 Main Character Look Lock (Same Face Across Every Scene):",
                value=a1.character_bible,
                height=82,
                placeholder=(
                    "Leave blank for non-character topics, or describe exact face, age, hair, forehead markings & outfit "
                    "(e.g., Barbarik: young Indian warrior, early 20s, sharp jawline, red-saffron tilak, golden armor, saffron drape, 3 glowing arrows)."
                ),
                help="Locks one consistent face & costume across every AI scene and video clip. Leave empty if your video has no recurring main character.",
                key=f"a1_char_bible_{a1_rev}",
            )

        with st.expander("🎬 Storyboard & Key Moments", expanded=True):
            edited_hook = st.text_area("⚡ Opening Hook (First 45 Seconds):", value=a1.hook_script_0_45s, height=90, key=f"a1_hook_edit_{a1_rev}")
            edited_climax = st.text_area("💡 Big Reveal / Climax:", value=a1.climax_misconception_aha, height=85, key=f"a1_climax_edit_{a1_rev}")
            edited_cta = st.text_area("📣 Closing Call-to-Action:", value=a1.outro_cta_script, height=80, key=f"a1_cta_edit_{a1_rev}")
            edited_next_cliff = (
                st.text_area(
                    f"🎞️ Next Episode Cliffhanger Teaser (Flows into Ep {max(1, a1.episode_number) + 1:02d}):",
                    value=a1.next_episode_cliffhanger,
                    height=74,
                    key=f"a1_next_cliff_edit_{a1_rev}",
                )
                if a1.series_id
                else ""
            )
            edited_short_hook = st.text_area(
                "📱 Shorts Cliffhanger Hook (10–20s Teaser to Drive Viewers to Full Video):",
                value=a1.short_hook_script,
                height=78,
                placeholder="Leave blank to auto-generate a punchy 10–20s curiosity/fear hook when building your Short.",
                help="26–38 spoken words (~12–18 seconds) opening with a shocking question/fear and pointing viewers to the full video link in the description.",
                key=f"a1_short_hook_edit_{a1_rev}",
            )

            st.markdown("**Chapter Breakdown (with Retention Hooks):**")
            phase_labels = {
                "Visual_Hook_0_45s": "⚡ Opening Hook",
                "Core_Act": "🎬 Story Act",
                "Micro_Retention_Loop": "🎯 Mid-Video Retention Hook",
                "Climax_Aha": "💡 Big Reveal / Climax",
                "Outro_CTA": "📣 Outro & CTA",
            }
            updated_beats = []
            for b in a1.storyboard_beats:
                phase_tag = phase_labels.get(b.phase, b.phase.replace("_", " "))
                with st.container(border=True):
                    bc1, bc2 = st.columns([2.2, 1.0])
                    with bc1:
                        bt = st.text_input(
                            f"Chapter {b.beat_id} · {format_timestamp(b.start_sec)} · {phase_tag}:",
                            value=b.beat_title,
                            key=f"beat_title_{b.beat_id}_{a1_rev}",
                        )
                    with bc2:
                        bd = st.number_input(
                            "Length (sec):",
                            min_value=3.0,
                            max_value=120.0,
                            value=max(3.0, float(b.duration_sec)),
                            step=1.0 if a1.video_format == "short_only" else 5.0,
                            key=f"beat_dur_{b.beat_id}_{a1_rev}",
                        )
                    bs = st.text_area("Story Beat Summary:", value=b.narrative_summary, height=64, key=f"beat_sum_{b.beat_id}_{a1_rev}")
                    br = st.text_input(
                        "🎯 Retention Hook (Keeps Viewers Watching):",
                        value=b.retention_device,
                        key=f"beat_ret_{b.beat_id}_{a1_rev}",
                        help="Curiosity loop, pattern interrupt, or mid-video hook injected by the scriptwriter at this chapter.",
                    )
                    b_dict = b.model_dump()
                    b_dict["beat_title"] = bt
                    b_dict["duration_sec"] = float(bd)
                    b_dict["narrative_summary"] = bs
                    b_dict["retention_device"] = br.strip() or b.retention_device
                    updated_beats.append(b_dict)

        cur_preset = st.session_state.get("omni_cinema_preset", DEFAULT_CINEMA_PRESET)
        chosen_preset_s1 = cur_preset
        _cur_vm_cap = st.session_state.get("omni_dharmagatha_visual_mode", "cartoon_2d_full_bleed")
        _default_ms_s1 = bool(
            is_stylized_animation_preset(chosen_preset_s1)
            or a1.series_id
            or a1.niche in ("Religious & Devotional", "Horror & Supernatural", "Comic & Graphic Novel", "Stories & Mysteries")
        )
        enable_multi_spk_s1 = bool(st.session_state.get("omni_multi_speaker", _default_ms_s1))
        _vm_badge = (
            f" · {'2D Cartoon Full-Bleed' if _cur_vm_cap == 'cartoon_2d_full_bleed' else 'Still Comic Panels (Clean)'}"
            if (is_comic_visual_preset(chosen_preset_s1) or is_dharmagatha_channel(st.session_state.get("omni_channel_title", ""), a1.niche))
            else ""
        )
        st.caption(
            f"🔒 **Selected Visual & Voice Profile:** `{str(cur_preset)[:54]}`{_vm_badge} · "
            f"{'Multi-Character Voices ON' if enable_multi_spk_s1 else 'Narrator-Only'} *(change Visual Style in the planning box above)*"
        )
        with st.expander("⚙️ Advanced Voice Override (Channel Locked by Default)", expanded=False):
            enable_multi_spk_s1 = st.checkbox(
                "🎭 Multi-Character Spoken Voices (Narrator + Cast)",
                value=enable_multi_spk_s1,
                help="Gives Narrator, Hero, Villain, Mentor & Allies distinct Gemini 3.8 TTS voices automatically!",
                key="opt_multi_speaker_s1",
            )
            st.session_state["omni_multi_speaker"] = bool(enable_multi_spk_s1)

        st.markdown("")
        proceed_s2 = st.button("Build Scene-by-Scene Script ➡️", type="primary", use_container_width=True)
        if proceed_s2:
            edited_a1_dict = a1.model_dump()
            if st.session_state.get("omni_creation_mode") != "series" and cur_selected_lang_s1:
                edited_a1_dict["language_tone"] = cur_selected_lang_s1
                st.session_state["omni_language"] = cur_selected_lang_s1
            edited_a1_dict["selected_title"] = edited_title.strip() or a1.selected_title
            edited_a1_dict["seo_description"] = edited_desc.strip() or a1.seo_description
            edited_a1_dict["tags"] = [t.strip() for t in edited_tags_str.split(",") if t.strip()]
            edited_a1_dict["hook_script_0_45s"] = edited_hook.strip() or a1.hook_script_0_45s
            edited_a1_dict["climax_misconception_aha"] = edited_climax.strip() or a1.climax_misconception_aha
            edited_a1_dict["outro_cta_script"] = edited_cta.strip() or a1.outro_cta_script
            if a1.series_id:
                edited_a1_dict["next_episode_cliffhanger"] = edited_next_cliff.strip()
            edited_a1_dict["short_hook_script"] = edited_short_hook.strip()
            edited_a1_dict["thumbnail_hook_headline"] = edited_thumb_hl.strip() or a1.thumbnail_hook_headline
            edited_a1_dict["thumbnail_badge_label"] = edited_thumb_badge.strip() or a1.thumbnail_badge_label
            edited_a1_dict["thumbnail_graphic_concept"] = edited_thumb_concept.strip() or a1.thumbnail_graphic_concept
            edited_a1_dict["bgm_style_reference"] = edited_bgm_style.strip() or a1.bgm_style_reference
            new_bible = edited_char_bible.strip()
            edited_a1_dict["character_bible"] = new_bible
            if new_bible != (a1.character_bible or "").strip():
                edited_a1_dict["character_anchor_prompt"] = new_bible
            edited_a1_dict["storyboard_beats"] = updated_beats

            committed_a1 = Agent1Output.model_validate(edited_a1_dict)
            st.session_state["agent1_output"] = committed_a1.model_dump()
            if committed_a1.series_id:
                record_episode_continuity(
                    db,
                    committed_a1.series_id,
                    max(1, committed_a1.episode_number),
                    st.session_state.get("omni_project_id") or "",
                    committed_a1,
                )

            with st.status("🎬 Writing scene-by-scene narration & visual shots...", expanded=True) as sc_status:
                st.write("✍️ Expanding your storyboard into paced cinema scenes via Gemini 4 Neon (XHigh)...")
                try:
                    a2_obj = run_agent2_scene_scripting(
                        committed_a1,
                        cinema_preset=st.session_state.get("omni_cinema_preset", DEFAULT_CINEMA_PRESET),
                        series_context=_get_active_series_context(committed_a1),
                        enable_multi_speaker=bool(
                            st.session_state.get("omni_multi_speaker", False)
                            and is_character_cast_channel(
                                str(st.session_state.get("selected_channel_title") or ""),
                                committed_a1.niche,
                                st.session_state.get("omni_cinema_preset", DEFAULT_CINEMA_PRESET),
                            )
                        ),
                        channel_title=str(st.session_state.get("selected_channel_title") or ""),
                        config=cfg,
                    )
                except ModelUnavailableError as model_err:
                    _handle_local_llm_unavailable(
                        "produce",
                        {
                            "channel": str(st.session_state.get("selected_channel_title") or st.session_state.get("omni_channel_title") or ""),
                            "topic": committed_a1.topic,
                            "minutes": float(committed_a1.target_duration_minutes or 6.5),
                            "video_format": str(committed_a1.video_format or "long_and_short"),
                        },
                        model_err,
                        status_box=sc_status,
                    )
                st.write("☁️ Saving scenes to your Cloud Studio workspace...")
                st.session_state["agent2_output"] = a2_obj.model_dump()
                _bump_step2_widget_rev()
                st.session_state["omni_step"] = 2
                st.session_state["scene_page"] = 1
                pid = st.session_state["omni_project_id"]
                db.update_project_stage(
                    pid,
                    current_step=2,
                    status="step2_ready",
                    language_tone=committed_a1.language_tone,
                    agent1_data=committed_a1.model_dump(),
                    agent2_data=a2_obj.model_dump(),
                )
                sc_status.update(label=f"✅ {len(a2_obj.scenes)} scenes scripted!", state="complete", expanded=False)
            st.rerun()


# ==============================================================================
# STEP 2 — SCENE-BY-SCENE SCRIPT & VISUALS
# ==============================================================================
elif step == 2:
    st.markdown(
        '<div class="omni-eyebrow"><span class="omni-eyebrow-dot"></span>VISUALS &amp; FLOW AUTOMATION · STEP 02</div>'
        '<h2 class="omni-section-h2">Scene-by-Scene Script &amp; Clip Engine<span class="accent-dot">.</span></h2>'
        '<div class="omni-section-sub">Review every scene, pick your visual cinema style, and bulk-generate + sew clips via Google Flow MCP.</div>',
        unsafe_allow_html=True,
    )
    a1_data = st.session_state.get("agent1_output")
    a2_data = st.session_state.get("agent2_output")

    if not a1_data or not a2_data:
        st.info("Create your Topic & Plan first to unlock scene scripting.")
        if st.button("⬅️ Go to Topic & Plan", use_container_width=True):
            st.session_state["omni_step"] = 1
            st.rerun()
    else:
        a2 = Agent2Output.model_validate(a2_data)
        pid = st.session_state["omni_project_id"]
        custom_dir = cfg.projects_dir / f"{pid}_{sanitize_slug(a2.topic)}" / "custom_assets"
        custom_dir.mkdir(parents=True, exist_ok=True)

        avg_cut = round(a2.total_estimated_duration_sec / max(1, len(a2.scenes)), 1)
        is_short_only_s2 = getattr(a2, "video_format", "long_and_short") == "short_only"
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Format", "📱 Short Only (9:16)" if is_short_only_s2 else "📺 Long + Short")
        m2.metric("Total Scenes", len(a2.scenes))
        m3.metric("Avg Scene Length", f"{avg_cut}s")
        m4.metric("Estimated Runtime", format_timestamp(a2.total_estimated_duration_sec))

        cinema_presets_s2 = list(CINEMA_STYLE_PRESETS.keys())
        cur_p_s2 = st.session_state.get("omni_cinema_preset", DEFAULT_CINEMA_PRESET)
        sel_preset_s2 = cur_p_s2
        cp_c1, cp_c2 = st.columns([1.4, 1.0])
        with cp_c1:
            st.info(f"🔒 **Visual Style Locked:** {cur_p_s2}")
            with st.expander("⚙️ Override Visual Style", expanded=False):
                sel_preset_s2 = st.selectbox(
                    "🎥 Visual Style:",
                    options=cinema_presets_s2,
                    index=cinema_presets_s2.index(cur_p_s2) if cur_p_s2 in cinema_presets_s2 else 0,
                    key="cinema_preset_s2",
                )
                st.session_state["omni_cinema_preset"] = sel_preset_s2
        with cp_c2:
            st.markdown("<div style='height:26px'></div>", unsafe_allow_html=True)
            if st.button("✨ Enhance All Scene Visuals", use_container_width=True):
                with st.status("✨ Upgrading all scene visuals to cinema grade...", expanded=True) as up_st:
                    st.write("🎥 Polishing camera framing, character lock, lighting & sound cues across all scenes...")
                    cur_char_bible = Agent1Output.model_validate(a1_data).character_bible
                    try:
                        boosted_a2 = enhance_all_scenes_to_cinema(
                            a2,
                            cinema_preset=sel_preset_s2,
                            character_bible=cur_char_bible,
                            config=cfg,
                        )
                    except ModelUnavailableError as model_err:
                        _handle_local_llm_unavailable(
                            "produce",
                            {
                                "channel": str(st.session_state.get("omni_channel_title") or ""),
                                "topic": str(st.session_state.get("omni_topic") or ""),
                                "project_id": pid,
                            },
                            model_err,
                            status_box=up_st,
                        )
                    st.session_state["agent2_output"] = boosted_a2.model_dump()
                    db.update_project_stage(pid, agent2_data=boosted_a2.model_dump())
                    _bump_step2_widget_rev()
                    up_st.update(label="✅ All scene visuals enhanced!", state="complete", expanded=False)
                st.rerun()

        per_page = 8
        total_pages = max(1, (len(a2.scenes) + per_page - 1) // per_page)
        pg_c1, pg_c2 = st.columns([1.4, 1.0])
        with pg_c1:
            current_page = st.number_input(
                f"Page (showing {per_page} of {len(a2.scenes)} scenes):",
                min_value=1,
                max_value=total_pages,
                value=min(int(st.session_state.get("scene_page", 1)), total_pages),
                step=1,
                key="scene_page_selector",
            )
            st.session_state["scene_page"] = int(current_page)
        with pg_c2:
            st.markdown("<div style='height:26px'></div>", unsafe_allow_html=True)
            if st.button("🔄 Regenerate Scenes", use_container_width=True):
                with st.status("🔄 Rebuilding scenes from your storyboard...", expanded=True) as rg_st:
                    st.write("✍️ Drafting fresh narration and camera direction via Gemini 4 Neon (XHigh)...")
                    cur_a1_s2_rg = Agent1Output.model_validate(a1_data)
                    try:
                        fresh_a2 = run_agent2_scene_scripting(
                            cur_a1_s2_rg,
                            cinema_preset=sel_preset_s2,
                            series_context=_get_active_series_context(cur_a1_s2_rg),
                            enable_multi_speaker=bool(
                                st.session_state.get("omni_multi_speaker", is_character_cast_channel(str(st.session_state.get("selected_channel_title") or ""), cur_a1_s2_rg.niche, sel_preset_s2))
                                and is_character_cast_channel(str(st.session_state.get("selected_channel_title") or ""), cur_a1_s2_rg.niche, sel_preset_s2)
                            ),
                            channel_title=str(st.session_state.get("selected_channel_title") or ""),
                            config=cfg,
                        )
                    except ModelUnavailableError as model_err:
                        _handle_local_llm_unavailable(
                            "produce",
                            {
                                "channel": str(st.session_state.get("selected_channel_title") or st.session_state.get("omni_channel_title") or ""),
                                "topic": cur_a1_s2_rg.topic,
                                "minutes": float(cur_a1_s2_rg.target_duration_minutes or 6.5),
                                "video_format": str(cur_a1_s2_rg.video_format or "long_and_short"),
                            },
                            model_err,
                            status_box=rg_st,
                        )
                    st.session_state["agent2_output"] = fresh_a2.model_dump()
                    db.update_project_stage(pid, agent2_data=fresh_a2.model_dump())
                    _bump_step2_widget_rev()
                    rg_st.update(label="✅ Scenes regenerated!", state="complete", expanded=False)
                st.rerun()

        # 3-Section Visual Acquisition Panel: $0 Free | Google Flow (Local) | Google Cloud
        cur_a1_for_flow = Agent1Output.model_validate(a1_data)
        attached_flow_cnt = sum(
            1 for s in a2.scenes if s.asset_mode == "custom_upload" and bool((s.custom_asset_path or "").strip())
        )
        s2_vis_tabs = st.tabs([
            f"🆓 $0 Free Visuals ({attached_flow_cnt}/{len(a2.scenes)})",
            "⚡ Google Flow (Local)",
            "☁️ Google Cloud (Vertex AI)",
        ])

        with s2_vis_tabs[0]:
            _render_zero_cost_visual_builder(
                pid,
                cur_a1_for_flow,
                a2,
                custom_dir,
                sel_preset_s2,
                key_prefix="s2_",
            )

        with s2_vis_tabs[1]:
            st.markdown(
                "Have a **Google AI Ultra** subscription? Run the **4-Phase Google Flow Workflow** (**₹0 Cloud video & thumbnail cost**, "
                f"🛡️ PG-13 policy-safe prompts `{FLOW_SANITIZER_VERSION}`): "
                "**(1)** Auto-Run via local `flow-mcp` or paste Memory + Phase 1 Characters + Batches, "
                "**(2)** Sew 16:9 & optional 9:16 Shorts + Thumbnails, then enrich in **Step 3 (`⚡ Google Flow (Local)` tab)**."
            )
            fl_c1, fl_c2 = st.columns([1.15, 1.25])
            with fl_c1:
                flow_txt = format_flow_prompts_export_txt(
                    topic=a2.topic,
                    niche=a2.niche,
                    character_bible=cur_a1_for_flow.character_bible,
                    scenes=a2.scenes,
                    cinema_preset=sel_preset_s2,
                    character_anchor_prompt=cur_a1_for_flow.character_anchor_prompt,
                    thumbnail_hook_headline=cur_a1_for_flow.thumbnail_hook_headline,
                    thumbnail_badge_label=cur_a1_for_flow.thumbnail_badge_label,
                    thumbnail_graphic_concept=cur_a1_for_flow.thumbnail_graphic_concept,
                    language_tone=cur_a1_for_flow.language_tone,
                )
                flow_blocks = build_flow_agent_copy_blocks(
                    topic=a2.topic,
                    niche=a2.niche,
                    character_bible=cur_a1_for_flow.character_bible,
                    scenes=a2.scenes,
                    cinema_preset=sel_preset_s2,
                    character_anchor_prompt=cur_a1_for_flow.character_anchor_prompt,
                    thumbnail_hook_headline=cur_a1_for_flow.thumbnail_hook_headline,
                    thumbnail_badge_label=cur_a1_for_flow.thumbnail_badge_label,
                    thumbnail_graphic_concept=cur_a1_for_flow.thumbnail_graphic_concept,
                    language_tone=cur_a1_for_flow.language_tone,
                )
                fb_btn1, fb_btn2 = st.columns(2)
                with fb_btn1:
                    st.link_button(
                        "🚀 Open Google Flow",
                        url="https://flow.google.com",
                        type="primary",
                        use_container_width=True,
                    )
                with fb_btn2:
                    st.download_button(
                        "📥 Master File (.txt)",
                        data=flow_txt.encode("utf-8"),
                        file_name=f"{sanitize_slug(a2.topic)}_flow_agent_master.txt",
                        mime="text/plain",
                        use_container_width=True,
                        key=f"dl_flow_prompts_{pid}",
                    )
                flow_start_scene = st.number_input(
                    "Assign sequential uploads starting at Scene #:",
                    min_value=1,
                    max_value=len(a2.scenes),
                    value=1,
                    step=1,
                    help="Files named like scene_05.mp4 or 05.mp4 automatically match Scene 5; unnumbered clips fill sequentially from this scene.",
                    key=f"flow_start_sc_{pid}",
                )
            with fl_c2:
                bulk_flow_files = st.file_uploader(
                    "📁 Bulk Drop Google Flow Clips (.mp4, .mov, .png, .jpg):",
                    type=["mp4", "mov", "png", "jpg", "jpeg"],
                    accept_multiple_files=True,
                    key=f"bulk_flow_upload_{pid}",
                )
                if bulk_flow_files and st.button(
                    f"✅ Attach {len(bulk_flow_files)} Clip(s) to Scenes",
                    type="primary",
                    use_container_width=True,
                    key=f"apply_bulk_flow_{pid}",
                ):
                    import re as _re_flow

                    upd_scenes_bulk = [s.model_dump() for s in a2.scenes]
                    seq_cursor = int(flow_start_scene)
                    mapped_msgs: List[str] = []
                    for uf in sorted(bulk_flow_files, key=lambda f: f.name.lower()):
                        m_num = _re_flow.search(r"(?:scene[_\-\s]*|^s?)(\d{1,2})\b", Path(uf.name).stem, flags=_re_flow.IGNORECASE)
                        target_idx = int(m_num.group(1)) if (m_num and 1 <= int(m_num.group(1)) <= len(upd_scenes_bulk)) else seq_cursor
                        if target_idx > len(upd_scenes_bulk):
                            break
                        dest_p = custom_dir / f"scene_{target_idx:03d}_{uf.name}"
                        dest_p.write_bytes(uf.getvalue())
                        upd_scenes_bulk[target_idx - 1]["custom_asset_path"] = str(dest_p)
                        upd_scenes_bulk[target_idx - 1]["asset_mode"] = "custom_upload"
                        st.session_state.pop(f"sc_mode_{target_idx}", None)
                        mapped_msgs.append(f"Scene {target_idx:02d} ← `{uf.name}`")
                        seq_cursor = max(seq_cursor + 1, target_idx + 1)
                    if mapped_msgs:
                        new_a2_dict = a2.model_dump()
                        new_a2_dict["scenes"] = upd_scenes_bulk
                        st.session_state["agent2_output"] = new_a2_dict
                        db.update_project_stage(pid, agent2_data=new_a2_dict)
                        st.success(f"✅ Attached {len(mapped_msgs)} clip(s): " + ", ".join(mapped_msgs[:6]) + ("..." if len(mapped_msgs) > 6 else ""))
                        st.rerun()

            st.markdown("---")
            has_p1_chars = bool(flow_blocks.get("phase1_prompt"))
            flow_batches = flow_blocks.get("batches", [])
            top_tab_labels: List[str] = ["⚡ Auto-Run (Local MCP)", "🧠 1. Memory"]
            if has_p1_chars:
                top_tab_labels.append(f"🎭 2. Phase 1: Characters ({len(flow_blocks['characters'])})")
                top_tab_labels.append(f"🎬 3. Phase 2: Batches (1–{len(flow_batches)})")
                top_tab_labels.append("📋 4. Scene Order Cheat Sheet")
                top_tab_labels.append("📱 5. Phase 3: 9:16 Hook Short")
                top_tab_labels.append("🖼️ 6. Phase 4: Thumbnails")
            else:
                top_tab_labels.append(f"🎬 2. Copy Batches (1–{len(flow_batches)})")
                top_tab_labels.append("📋 3. Scene Order Cheat Sheet")
                top_tab_labels.append("📱 4. 9:16 Hook Short")
                top_tab_labels.append("🖼️ 5. Thumbnails")
            top_tab_labels.append("📎 Full File Kickoff")

            top_tabs = st.tabs(top_tab_labels)
            t_idx = 0
            with top_tabs[t_idx]:
                flow_mcp_task_key = f"flow_mcp_{pid}"
                is_flow_mcp_running = worker.is_running(flow_mcp_task_key)
                fm_c1, fm_c2 = st.columns([2.2, 1.0])
                with fm_c1:
                    mcp_url_in = st.text_input(
                        "Local `flow-mcp` URL:",
                        value=st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL),
                        key=f"flow_mcp_url_in_{pid}",
                        help="Runs on your Mac/Windows machine via GTAI-1/flow-mcp (default http://127.0.0.1:8787). Local-only (not available on Streamlit Cloud).",
                    ).strip().rstrip("/") or DEFAULT_FLOW_MCP_URL
                    st.session_state["flow_mcp_url"] = mcp_url_in
                with fm_c2:
                    st.markdown("<div style='height:26px'></div>", unsafe_allow_html=True)
                    check_mcp_clicked = st.button(
                        "🔄 Check Login & Credits",
                        use_container_width=True,
                        key=f"btn_check_flow_mcp_{pid}",
                    )

                mcp_probe_key = f"flow_mcp_probe_{pid}"
                if check_mcp_clicked:
                    with st.spinner("Checking local flow-mcp session & credits..."):
                        st.session_state[mcp_probe_key] = probe_flow_mcp(mcp_url_in, fetch_status=True)
                elif mcp_probe_key not in st.session_state or st.session_state[mcp_probe_key].get("url") != mcp_url_in:
                    st.session_state[mcp_probe_key] = probe_flow_mcp(mcp_url_in, fetch_status=False)

                mcp_info = st.session_state[mcp_probe_key]
                if not mcp_info.get("reachable"):
                    st.info(
                        "**Local `flow-mcp` not detected at `" + mcp_url_in + "`.**\n\n"
                        "- **Running locally?** Start `flow-mcp` in a terminal (`cd ~/flow-mcp && npm run login`, then `npm run studio`) "
                        "or connect it via Antigravity MCP, then click **🔄 Check Login & Credits**.\n"
                        "- **Running on Streamlit Cloud?** Local Chrome automation cannot run in the cloud — use the **1-click Copy Tabs (1–6)** to the right."
                    )
                else:
                    stat_parts = ["🟢 **Local `flow-mcp` Connected**"]
                    if mcp_info.get("raw_status") is not None:
                        stat_parts.append("✅ Signed In" if mcp_info.get("signed_in") else "⚠️ Not Signed In (`npm run login`)")
                        if mcp_info.get("plan"):
                            stat_parts.append(f"Plan: `{mcp_info['plan']}`")
                        if mcp_info.get("credits") is not None:
                            stat_parts.append(f"Credits: **{mcp_info['credits']}**")
                        if mcp_info.get("active_jobs"):
                            stat_parts.append(f"Queued/Running: `{mcp_info['active_jobs']}`")
                    else:
                        stat_parts.append("Click **🔄 Check Login & Credits** to verify Google Flow sign-in & credit balance.")
                    st.success(" · ".join(stat_parts))
                    if mcp_info.get("error"):
                        st.warning(f"flow-mcp notice: {mcp_info['error']}")

                    mode_c1, mode_c2 = st.columns([1.45, 1.0])
                    with mode_c1:
                        mcp_gen_mode = st.selectbox(
                            "⚡ Generation Engine:",
                            options=["agent_bulk_6", "composer_parallel"],
                            index=0,
                            format_func=lambda m: (
                                "⚡ Flow Agent 6-Clip Bulk (Fastest — Auto Memory + Bulk Paste)"
                                if m == "agent_bulk_6"
                                else "🎬 Direct Composer (1–4x Parallel + Pre-Flight Credit Guard)"
                            ),
                            key=f"mcp_gen_mode_{pid}",
                        )
                    with mode_c2:
                        mcp_audio_lock = st.selectbox(
                            "🔊 Flow Memory Audio Lock:",
                            options=["foley_only", "foley_and_bgm"],
                            index=0,
                            format_func=lambda m: (
                                "Foley/SFX Only (Recommended — Seamless BGM in Step 3)"
                                if m == "foley_only"
                                else "Foley + Flow BGM Style (Experimental)"
                            ),
                            help="Locks consistent sound effects/ambience in Flow Memory. Keep BGM in Step 3 so music never resets every 8s.",
                            key=f"mcp_audio_lock_{pid}",
                        )

                    mcp_custom_sfx_lock = st.text_input(
                        "🎧 Optional Custom Soundscape / Effects Lock (leave blank for auto niche ambience):",
                        value="",
                        placeholder="e.g., Soft Himalayan evening wind, warm crackling brass diyas, distant subtle temple bells",
                        key=f"mcp_custom_sfx_lock_{pid}",
                    )

                    mc1, mc2, mc3, mc4 = st.columns(4)
                    with mc1:
                        mcp_video_model = st.selectbox(
                            "Flow Model:",
                            options=[
                                "Veo 3.1 - Lite",
                                "Omni 1.2 Flash",
                                "Nano Banana 3 (0 cr Images)",
                                "Nano Banana 2.1 (0 cr Images)",
                            ],
                            index=0,
                            format_func=lambda m: (
                                "Veo 3.1 - Lite (Lowest · 5 cr/clip)"
                                if m == "Veo 3.1 - Lite"
                                else (
                                    "Omni 1.2 Flash (360p: 8 cr · 720p: 24 cr)"
                                    if m == "Omni 1.2 Flash"
                                    else (
                                        "🍌 Nano Banana 3 (0 cr Images · Latest)"
                                        if m == "Nano Banana 3 (0 cr Images)"
                                        else "🍌 Nano Banana 2.1 (0 cr Images)"
                                    )
                                )
                            ),
                            help="Veo 3.1 - Lite uses 5 cr/clip. Nano Banana 3 & 2.1 generate full-scene 16:9 cinema stills for 0 credits!",
                            key=f"mcp_vid_model_{pid}",
                        )
                    is_nb_zero_cr = mcp_video_model in ("Nano Banana 3 (0 cr Images)", "Nano Banana 2.1 (0 cr Images)")
                    selected_flow_nb_model = "Nano Banana 3" if mcp_video_model == "Nano Banana 3 (0 cr Images)" else "Nano Banana 2.1"
                    with mc2:
                        mcp_dur = st.number_input(
                            "Clip Sec:",
                            min_value=3,
                            max_value=15,
                            value=8,
                            step=1,
                            disabled=("veo" in mcp_video_model.lower() or is_nb_zero_cr),
                            key=f"mcp_dur_{pid}",
                        )
                    with mc3:
                        mcp_res = st.selectbox(
                            "Resolution:",
                            options=["360p", "720p"],
                            index=0,
                            disabled=("veo" in mcp_video_model.lower() or mcp_gen_mode == "agent_bulk_6" or is_nb_zero_cr),
                            help="360p uses 8 credits/clip vs 24 credits/clip at 720p (Ultra includes free 1080p upscaled download).",
                            key=f"mcp_res_{pid}",
                        )
                    with mc4:
                        mcp_max_cr = st.number_input(
                            "Max Credits/Clip:",
                            min_value=0,
                            max_value=100,
                            value=0 if is_nb_zero_cr else 10,
                            step=5,
                            disabled=(mcp_gen_mode == "agent_bulk_6" or is_nb_zero_cr),
                            key=f"mcp_max_cr_{pid}",
                        )

                    mr1, mr2, mr3, mr4 = st.columns(4)
                    with mr1:
                        mcp_start_sc = st.number_input(
                            "Start Scene #:",
                            min_value=1,
                            max_value=len(a2.scenes),
                            value=1,
                            step=1,
                            key=f"mcp_start_sc_{pid}",
                        )
                    with mr2:
                        mcp_end_sc = st.number_input(
                            "End Scene #:",
                            min_value=int(mcp_start_sc),
                            max_value=len(a2.scenes),
                            value=len(a2.scenes),
                            step=1,
                            key=f"mcp_end_sc_{pid}",
                        )
                    with mr3:
                        if mcp_gen_mode == "agent_bulk_6":
                            mcp_batch_sz = st.selectbox(
                                "📦 Clips / Bulk Prompt:",
                                options=[4, 5, 6, 8],
                                index=2,
                                format_func=lambda n: f"{n} Clips per Flow Agent Paste",
                                key=f"mcp_batch_sz_{pid}",
                            )
                            mcp_concurrency = 3
                        else:
                            mcp_concurrency = st.selectbox(
                                "⚡ Parallel Clips:",
                                options=[1, 2, 3, 4],
                                index=2,
                                format_func=lambda n: "1 (Sequential)" if n == 1 else f"{n}x Parallel (Auto-Sequenced)",
                                help="Renders 2–4 clips concurrently per wave in Flow, then matches each clip back to its exact Scene # via Reuse prompt before sewing.",
                                key=f"mcp_conc_{pid}",
                            )
                            mcp_batch_sz = 6
                    with mr4:
                        mcp_dl_qual = st.selectbox(
                            "Download Quality:",
                            options=["original", "upscaled"],
                            index=0,
                            help="'upscaled' fetches 1080p video / 2K image (free on paid plans, slower).",
                            key=f"mcp_dl_qual_{pid}",
                        )

                    opt_c1, opt_c2 = st.columns(2)
                    with opt_c1:
                        mcp_sync_mem = st.checkbox(
                            "🧠 Auto-Sync Flow Memory (Visuals + Characters + Soundscape)",
                            value=True,
                            disabled=(mcp_gen_mode != "agent_bulk_6"),
                            key=f"mcp_sync_mem_{pid}",
                        )
                        mcp_sync_chars = st.checkbox(
                            "🎭 Phase 1: Sync locked Characters to Flow",
                            value=bool(has_p1_chars),
                            disabled=not has_p1_chars,
                            key=f"mcp_sync_chars_{pid}",
                        )
                        mcp_gen_scenes = st.checkbox(
                            "🎬 Phase 2: Generate 16:9 Scene Clips",
                            value=True,
                            key=f"mcp_gen_scenes_{pid}",
                        )
                        mcp_skip_attached = st.checkbox(
                            "⏭️ Skip scenes already attached (safe resume)",
                            value=True,
                            key=f"mcp_skip_att_{pid}",
                        )
                        mcp_new_proj = st.checkbox(
                            "🆕 Create fresh Flow project first",
                            value=False,
                            key=f"mcp_new_proj_{pid}",
                        )
                    with opt_c2:
                        mcp_auto_sew = st.checkbox(
                            "🧵 Phase 3A: Auto-Sew 16:9 Clips → Step 3 Master",
                            value=True,
                            disabled=is_nb_zero_cr,
                            key=f"mcp_auto_sew_{pid}",
                        )
                        mcp_gen_short = st.checkbox(
                            "📱 Phase 3B: Generate 2 Native 9:16 Hook Shorts",
                            value=False,
                            disabled=is_nb_zero_cr,
                            key=f"mcp_gen_short_{pid}",
                        )
                        mcp_gen_thumbs = st.checkbox(
                            "🖼️ Phase 4: Generate 16:9 + 9:16 Thumbnails",
                            value=False,
                            key=f"mcp_gen_thumbs_{pid}",
                        )
                        mcp_rm_wm = st.checkbox(
                            "✨ Remove corner sparkle watermark on sew",
                            value=False,
                            disabled=is_nb_zero_cr,
                            key=f"mcp_rm_wm_{pid}",
                        )

                    act_c1, act_c2 = st.columns([1.6, 1.0])
                    with act_c1:
                        launch_mcp_btn = st.button(
                            (
                                f"🍌 Auto-Generate 0-Cr Images (Scenes {int(mcp_start_sc):02d}–{int(mcp_end_sc):02d})"
                                if is_nb_zero_cr
                                else f"🚀 Auto-Generate & Sew via Flow MCP (Scenes {int(mcp_start_sc):02d}–{int(mcp_end_sc):02d})"
                            ),
                            type="primary",
                            use_container_width=True,
                            disabled=is_flow_mcp_running,
                            key=f"btn_run_flow_mcp_{pid}",
                        )
                    with act_c2:
                        sew_only_btn = st.button(
                            "🧵 Sew Attached Clips → Step 3",
                            use_container_width=True,
                            disabled=is_flow_mcp_running or attached_flow_cnt == 0,
                            key=f"btn_sew_flow_mcp_{pid}",
                        )

                    if launch_mcp_btn or sew_only_btn:
                        sew_only = bool(sew_only_btn and not launch_mcp_btn)
                        if is_nb_zero_cr and not sew_only:
                            launched_fm = worker.submit_task(
                                task_key=flow_mcp_task_key,
                                project_id=pid,
                                job_type="flow_mcp_batch",
                                label=f"Flow 0-Cr Images: {a2.topic[:24]}",
                                fn=run_flow_zero_credit_images_pipeline,
                                kwargs={
                                    "project_id": pid,
                                    "task_key": flow_mcp_task_key,
                                    "agent1": cur_a1_for_flow,
                                    "agent2": a2,
                                    "custom_dir": custom_dir,
                                    "cinema_preset": sel_preset_s2,
                                    "db": db,
                                    "client": FlowMCPClient(base_url=mcp_url_in),
                                    "create_new_flow_project": bool(mcp_new_proj),
                                    "sync_characters": bool(mcp_sync_chars),
                                    "skip_attached_scenes": bool(mcp_skip_attached),
                                    "scene_start": int(mcp_start_sc),
                                    "scene_end": int(mcp_end_sc),
                                    "image_generation_mode": "agent_bulk_images" if mcp_gen_mode == "agent_bulk_6" else "composer_parallel_images",
                                    "concurrency": int(mcp_concurrency),
                                    "download_quality": mcp_dl_qual,
                                    "generate_thumbnails": bool(mcp_gen_thumbs),
                                    "image_model": selected_flow_nb_model,
                                },
                                estimated_cost_usd=0.0,
                            )
                        else:
                            launched_fm = worker.submit_task(
                                task_key=flow_mcp_task_key,
                                project_id=pid,
                                job_type="flow_mcp_batch",
                                label=f"Flow MCP: {a2.topic[:28]}",
                                fn=run_flow_mcp_pipeline,
                                kwargs={
                                    "project_id": pid,
                                    "task_key": flow_mcp_task_key,
                                    "agent1": cur_a1_for_flow,
                                    "agent2": a2,
                                    "custom_dir": custom_dir,
                                    "cinema_preset": sel_preset_s2,
                                    "db": db,
                                    "client": FlowMCPClient(base_url=mcp_url_in),
                                    "create_new_flow_project": False if sew_only else bool(mcp_new_proj),
                                    "sync_characters": False if sew_only else bool(mcp_sync_chars),
                                    "generate_scenes": False if sew_only else bool(mcp_gen_scenes),
                                    "skip_attached_scenes": bool(mcp_skip_attached),
                                    "scene_start": int(mcp_start_sc),
                                    "scene_end": int(mcp_end_sc),
                                    "auto_sew_16x9": True if sew_only else bool(mcp_auto_sew),
                                    "generate_short_9x16": False if sew_only else bool(mcp_gen_short),
                                    "generate_thumbnails": False if sew_only else bool(mcp_gen_thumbs),
                                    "video_model": mcp_video_model,
                                    "duration_sec": int(mcp_dur),
                                    "resolution": mcp_res,
                                    "download_quality": mcp_dl_qual,
                                    "max_credits_per_clip": int(mcp_max_cr),
                                    "concurrency": int(mcp_concurrency),
                                    "generation_mode": mcp_gen_mode,
                                    "batch_size": int(mcp_batch_sz),
                                    "sync_memory": False if sew_only else bool(mcp_sync_mem),
                                    "audio_lock_mode": mcp_audio_lock,
                                    "custom_audio_lock": mcp_custom_sfx_lock.strip(),
                                    "remove_watermark": bool(mcp_rm_wm),
                                },
                                estimated_cost_usd=0.0,
                            )
                        if launched_fm:
                            st.toast("Started local Google Flow MCP automation!", icon="⚡")
                            st.rerun()

                    fm_jobs = db.get_project_jobs(pid, job_type="flow_mcp_batch")
                    if is_flow_mcp_running or fm_jobs:
                        latest_fm = fm_jobs[-1] if fm_jobs else {"status": "running", "progress_pct": 5, "message": "Starting flow-mcp..."}
                        fm_status = latest_fm.get("status", "")
                        if is_flow_mcp_running:
                            st.progress(max(0.02, min(1.0, float(latest_fm.get("progress_pct", 5)) / 100.0)))
                            st.caption(f"⚡ {latest_fm.get('message', 'Running flow-mcp...')} (Keep your Mac/PC awake while Chrome drives Google Flow)")
                            time.sleep(4.0)
                            fresh_proj = db.get_project(pid)
                            if fresh_proj and fresh_proj.get("agent2_data"):
                                st.session_state["agent2_output"] = fresh_proj["agent2_data"]
                            st.rerun()
                        elif fm_status == "failed":
                            fm_err = worker.get_task_error(flow_mcp_task_key) or latest_fm.get("message", "Flow MCP task failed.")
                            st.error(f"Flow MCP paused: {fm_err}")
                        elif fm_status == "completed":
                            fresh_proj = db.get_project(pid)
                            if fresh_proj and fresh_proj.get("agent2_data"):
                                st.session_state["agent2_output"] = fresh_proj["agent2_data"]
                            st.success(
                                f"✅ {latest_fm.get('message', 'Flow MCP complete!')} "
                                "Go to **Step 3 (`🎞️ Studio`)** — your sewn 16:9 master, shorts & thumbnails are pre-loaded!"
                            )
            t_idx += 1

            with top_tabs[t_idx]:
                st.caption("In Google Flow → right panel **Agent settings → Memory → + Add new** → paste this block once (also enable Flow **⚙️ Settings → Return silent videos** so an audio glitch never rejects a video!):")
                st.code(flow_blocks["memory"], language="text", wrap_lines=True)
            t_idx += 1

            if has_p1_chars:
                with top_tabs[t_idx]:
                    st.caption("Paste into Google Flow's **Describe your goal** box first — Flow creates & saves your locked **Characters**, then stops for your approval:")
                    st.code(flow_blocks["phase1_prompt"], language="text", wrap_lines=True)
                t_idx += 1

            with top_tabs[t_idx]:
                st.caption("Click each batch tab → **1-click Copy** (top-right) → paste into Flow. Every batch asks Flow Agent to rename clips `S01..S06` (if supported) **and** print the exact `Scene # → Clip Name` list:")
                if flow_batches:
                    batch_labels = [
                        (f"✅ {b['label']}" if b["attached_count"] >= b["scene_count"] else b["label"])
                        for b in flow_batches
                    ]
                    b_tabs = st.tabs(batch_labels)
                    for bt, b_info in zip(b_tabs, flow_batches):
                        with bt:
                            st.caption(
                                f"**{b_info['label']}** — {b_info['scene_count']} scenes "
                                f"({b_info['attached_count']}/{b_info['scene_count']} clips uploaded to OMNI STUDIO)"
                            )
                            st.code(b_info["prompt_text"], language="text", wrap_lines=True)
            t_idx += 1

            with top_tabs[t_idx]:
                st.caption("Keep this table open side-by-side with Google Flow's **SceneBuilder → Add media (`Oldest`)** to pick all clips in exact `S01 → S{:02d}` order in ~2 minutes:".format(len(a2.scenes)))
                spotter_rows = flow_blocks.get("spotter_rows", [])
                if spotter_rows:
                    st.dataframe(spotter_rows, use_container_width=True, hide_index=True)
                st.info(f"🧵 **Stitching in Flow UI:** {flow_blocks['phase3_sew_prompt']}")
            t_idx += 1

            with top_tabs[t_idx]:
                st.caption("Paste directly into Google Flow to generate **2 native `9:16` vertical Hook Short clips** (`short_01.mp4` + `short_02.mp4`, 16s total, zero side-cropping!) — upload them in Step 3 so OMNI STUDIO adds your 10–20s Hook voiceover, BGM & vertical captions:")
                st.code(flow_blocks["phase3_short_prompt"], language="text", wrap_lines=True)
            t_idx += 1

            with top_tabs[t_idx]:
                st.caption("Paste into Google Flow to generate BOTH high-CTR thumbnails (**16:9 Long Video** + **9:16 YouTube Shorts**) using `Nano Banana 3` / `Nano Banana Pro` / `Nano Banana 2.1` + your locked Characters:")
                st.code(flow_blocks["phase4_thumbnails_prompt"], language="text", wrap_lines=True)
            t_idx += 1

            with top_tabs[t_idx]:
                st.caption("Optional: If you upload the downloaded 4-Phase Master `.txt` file using `+` in Flow, paste this short kickoff prompt:")
                st.code(flow_blocks["kickoff"], language="text", wrap_lines=True)

        with s2_vis_tabs[2]:
            rem_cloud = max(0, len(a2.scenes) - attached_flow_cnt)
            st.markdown(
                f"☁️ **Google Cloud Vertex AI Generation:** **{rem_cloud}** of **{len(a2.scenes)}** scenes are slated for cloud AI generation "
                "(2D keyframe preview gate ~₹4/frame + optional Veo/Omni I2V hero animation)."
            )
            st.caption("Active Cloud Auth: `" + cfg.active_auth_summary + "` · Continue to **Step 3 → `☁️ Google Cloud (Vertex AI)`** tab to preview frames, set your Daily Budget Cap, and render.")
            if st.button("☁️ Open Step 3: Google Cloud Studio ➡️", type="primary", use_container_width=True, key=f"s2_jump_cloud_{pid}"):
                st.session_state["omni_step"] = 3
                db.update_project_stage(pid, current_step=3, agent2_data=a2.model_dump())
                st.rerun()

        # 🎭 Multi-Speaker Character Voice Casting Panel (Narrator + Hero + Villain + Mentor distinct voices!)
        _cast_profs_s2 = build_episode_voice_cast(
            a2.scenes,
            character_bible=cur_a1_for_flow.character_bible,
            language_tone=cur_a1_for_flow.language_tone,
            cast_overrides=getattr(a2, "voice_cast", None) or None,
        )
        _has_multi_lines_s2 = any(
            bool(s.dialogue_lines) or bool(parse_scene_dialogue_lines(s.voiceover_text))
            for s in a2.scenes
        )
        with st.expander(
            f"🎭 Character Voice Casting ({len(_cast_profs_s2)} Voice Roles · {'Multi-Speaker Active ✅' if _has_multi_lines_s2 else 'Write `Character: line` in any scene to cast'})",
            expanded=_has_multi_lines_s2,
        ):
            st.caption(
                "Assign distinct Gemini 3.8 TTS voices to each speaking character (`Charon` = calm narrator, `Algenib` = booming hero, "
                "`Fenrir` = fierce rival, `Orus` = divine mentor, `Aoede` = female lead, `Puck` = youthful/playful). "
                "In any scene's Voiceover box below, write `CharacterName: dialogue` on separate lines to have characters speak directly!"
            )
            _vc_cols = st.columns(min(3, max(1, len(_cast_profs_s2))))
            _new_voice_cast_s2: Dict[str, str] = dict(getattr(a2, "voice_cast", None) or {})
            for _ci, (_ckey, _cprof) in enumerate(_cast_profs_s2.items()):
                with _vc_cols[_ci % len(_vc_cols)]:
                    _disp = _cprof.get("display_name") or _ckey.title()
                    _cur_v = _cprof.get("gemini_voice", "Charon")
                    _v_idx = GEMINI_VOICE_NAMES_LIST.index(_cur_v) if _cur_v in GEMINI_VOICE_NAMES_LIST else 0
                    _picked_v = st.selectbox(
                        f"🎙️ {_disp} ({_cprof.get('archetype', 'cast')}):",
                        options=GEMINI_VOICE_NAMES_LIST,
                        index=_v_idx,
                        key=f"s2_voice_cast_{pid}_{_ci}_{_ckey}",
                    )
                    _new_voice_cast_s2[_ckey] = _picked_v
                    _new_voice_cast_s2[_disp] = _picked_v
            if st.button("💾 Save Character Voice Cast", use_container_width=True, key=f"s2_btn_save_vcast_{pid}"):
                _upd_vc = a2.model_dump()
                _upd_vc["voice_cast"] = _new_voice_cast_s2
                st.session_state["agent2_output"] = _upd_vc
                db.update_project_stage(pid, agent2_data=_upd_vc)
                st.toast("Character Voice Cast saved! Every character will speak in their assigned voice.", icon="🎭")
                st.rerun()

        start_idx = (int(current_page) - 1) * per_page
        end_idx = min(len(a2.scenes), start_idx + per_page)
        scenes_dicts = [s.model_dump() for s in a2.scenes]
        a2_rev = int(st.session_state.get("a2_form_rev", 0))

        for idx in range(start_idx, end_idx):
            sc = scenes_dicts[idx]
            s_num = sc["scene_index"]
            mode_icon = "🎞️" if sc["asset_mode"] == "custom_upload" else "🎥"
            exp_title = (
                f"{mode_icon} Scene {s_num:02d} ({format_timestamp(sc['start_sec'])} · {sc['duration_sec']}s) "
                f"— {sc['chapter_label'][:42]}"
            )
            with st.expander(exp_title, expanded=(idx == start_idx)):
                new_vo = st.text_area(
                    "🎙️ Voiceover Script (supports multi-speaker lines like `Narrator: ...` / `Bheem: ...`):",
                    value=sc["voiceover_text"],
                    height=74,
                    key=f"sc_vo_{s_num}_{a2_rev}",
                )
                new_vis_prompt = st.text_area(
                    "🎥 Visual Scene Description:",
                    value=sc["visual_prompt_veo_omni"],
                    height=82,
                    key=f"sc_vprompt_{s_num}_{a2_rev}",
                )
                s_col1, s_col2 = st.columns([2.2, 0.8])
                with s_col1:
                    new_sfx = st.text_input(
                        "🔊 Sound Effects:",
                        value=sc.get("sfx_cue", ""),
                        key=f"sc_sfx_{s_num}_{a2_rev}",
                    )
                with s_col2:
                    new_dur = st.number_input(
                        "Length (sec):",
                        min_value=3.0,
                        max_value=14.0,
                        value=max(3.0, float(sc["duration_sec"])),
                        step=0.5,
                        key=f"sc_dur_{s_num}_{a2_rev}",
                    )

                uploaded_asset = st.file_uploader(
                    "📁 Optional: Upload Your Own Clip or Image (supports Google Flow exports)",
                    type=["mp4", "mov", "png", "jpg", "jpeg"],
                    key=f"sc_upload_{s_num}_{a2_rev}",
                )
                new_mode = sc["asset_mode"]
                new_mg = sc.get("motion_graphic_type") or "none"
                new_ssml = sc.get("ssml_voice_cues", "")
                new_callout = sc.get("on_screen_callout", "")
                new_feat_char = bool(sc.get("features_main_character", False))

                with st.expander("⚙️ Advanced Scene Options", expanded=False):
                    new_feat_char = st.checkbox(
                        "🎭 Lock Main Character Face in This Scene",
                        value=new_feat_char,
                        key=f"sc_char_{s_num}_{a2_rev}",
                    )
                    ac1, ac2 = st.columns(2)
                    with ac1:
                        modes = ["ai_video", "motion_graphics", "custom_upload"]
                        new_mode = st.selectbox(
                            "Visual Source:",
                            options=modes,
                            index=modes.index(sc["asset_mode"]) if sc["asset_mode"] in modes else 0,
                            key=f"sc_mode_{s_num}_{a2_rev}",
                        )
                    with ac2:
                        mg_opts = ["none", "manim_formula", "data_chart", "comparison_chart", "timeline_chart"]
                        new_mg = st.selectbox(
                            "Graphic Overlay:",
                            options=mg_opts,
                            index=mg_opts.index(new_mg) if new_mg in mg_opts else 0,
                            key=f"sc_mg_{s_num}_{a2_rev}",
                        )
                    new_ssml = st.text_input(
                        "Vocal Pacing Notes:",
                        value=sc.get("ssml_voice_cues", ""),
                        key=f"sc_ssml_{s_num}_{a2_rev}",
                    )
                    new_callout = st.text_input(
                        "Scene Title Tag:",
                        value=sc.get("on_screen_callout", ""),
                        key=f"sc_callout_{s_num}_{a2_rev}",
                    )

                if uploaded_asset is not None:
                    dest = custom_dir / f"scene_{s_num:03d}_{uploaded_asset.name}"
                    dest.write_bytes(uploaded_asset.getvalue())
                    sc["custom_asset_path"] = str(dest)
                    new_mode = "custom_upload"
                    st.caption(f"✅ Attached clip: `{dest.name}`")
                elif sc.get("custom_asset_path"):
                    st.caption(f"📎 Attached clip: `{Path(sc['custom_asset_path']).name}`")

                sc["asset_mode"] = new_mode
                sc["motion_graphic_type"] = new_mg
                sc["duration_sec"] = float(new_dur)
                sc["visual_prompt_veo_omni"] = new_vis_prompt
                if new_vo != sc["voiceover_text"]:
                    _parsed_dl = parse_scene_dialogue_lines(new_vo)
                    sc["dialogue_lines"] = _parsed_dl
                sc["voiceover_text"] = new_vo
                sc["ssml_voice_cues"] = new_ssml
                sc["sfx_cue"] = new_sfx
                sc["on_screen_callout"] = new_callout
                sc["features_main_character"] = bool(new_feat_char)

        a2_updated_dict = a2.model_dump()
        a2_updated_dict["scenes"] = scenes_dicts
        a2_updated_dict["total_estimated_duration_sec"] = round(sum(s["duration_sec"] for s in scenes_dicts), 1)
        st.session_state["agent2_output"] = a2_updated_dict

        st.markdown("")
        act_c1, act_c2 = st.columns([1, 2])
        with act_c1:
            if st.button("⬅️ Back to Topic & Plan", use_container_width=True):
                db.update_project_stage(pid, current_step=1, agent2_data=a2_updated_dict)
                st.session_state["omni_step"] = 1
                st.rerun()
        with act_c2:
            if st.button("Continue to Video Studio ➡️", type="primary", use_container_width=True):
                validated_a2 = Agent2Output.model_validate(a2_updated_dict)
                st.session_state["agent2_output"] = validated_a2.model_dump()
                st.session_state["omni_step"] = 3
                db.update_project_stage(
                    pid,
                    current_step=3,
                    status="step3_pending_render",
                    agent2_data=validated_a2.model_dump(),
                )
                st.rerun()


# ==============================================================================
# STEP 3 — VIDEO PRODUCTION STUDIO
# ==============================================================================
elif step == 3:
    st.markdown(
        '<div class="omni-eyebrow"><span class="omni-eyebrow-dot"></span>VOICEOVER, BGM &amp; CAPTIONS · STEP 03</div>'
        '<h2 class="omni-section-h2">Video Production Studio<span class="accent-dot">.</span></h2>'
        '<div class="omni-section-sub">Choose your engine below: <b>🆓 $0 Creation</b> (Free Stock / 0-Cr Flow Images + Local TTS), <b>⚡ Google Flow (Local)</b>, or <b>☁️ Google Cloud (Vertex AI)</b>.</div>',
        unsafe_allow_html=True,
    )
    a1_data = st.session_state.get("agent1_output")
    a2_data = st.session_state.get("agent2_output")
    pid = st.session_state.get("omni_project_id")

    if not a1_data or not a2_data or not pid:
        st.info("Complete your Topic & Scenes first to open the Video Production Studio.")
    else:
        a1 = Agent1Output.model_validate(a1_data)
        a2 = Agent2Output.model_validate(a2_data)
        render_task_key = f"render_{pid}"
        zc_task_key_s3 = f"zero_cost_vis_{pid}"
        threejs_task_key_s3 = f"threejs_3d_{pid}"
        active_series_ctx_s3 = _get_active_series_context(a1)
        series_lead_portrait_s3: Optional[str] = (active_series_ctx_s3 or {}).get("lead_portrait_path") or None
        series_cast_portraits_s3: Optional[Dict[str, str]] = (active_series_ctx_s3 or {}).get("cast_portraits") or None

        fresh_proj = db.get_project(pid)
        if fresh_proj and fresh_proj.get("agent3_data"):
            st.session_state["agent3_output"] = fresh_proj["agent3_data"]

        cur_bgm_pre = st.session_state.get("omni_bgm_preset", DEFAULT_BGM_PRESET)
        cur_p_s3 = st.session_state.get("omni_cinema_preset", DEFAULT_CINEMA_PRESET)
        cinema_preset_s3 = cur_p_s3
        selected_bgm_preset_s3 = cur_bgm_pre
        st.caption(
            f"🔒 **Channel Defaults Locked:** `{str(cur_p_s3)[:46]}` · `{str(cur_bgm_pre)[:42]}` · "
            "Brand Flash Intro ON · Mid-Video Subscribe + Bell + Down Arrow ON · Clean Full-Bleed Visuals"
        )
        _is_dg_or_comic_s3 = bool(
            is_dharmagatha_channel(st.session_state.get("omni_channel_title", ""), a1.niche)
            or is_comic_visual_preset(cinema_preset_s3)
        )
        selected_dg_anim_style = "cartoon_2d_full_bleed" if _is_dg_or_comic_s3 else "cinematic_ken_burns_fx"
        if _is_dg_or_comic_s3:
            _dg_mode_opts = ["cartoon_2d_full_bleed", "motion_comic_panel_fx"]
            _cur_dg_mode = st.session_state.get("omni_dharmagatha_visual_mode", "cartoon_2d_full_bleed")
            if _cur_dg_mode not in _dg_mode_opts:
                _cur_dg_mode = "cartoon_2d_full_bleed"
            selected_dg_anim_style = st.radio(
                "🎨 DharmaGatha Visual Format (No Speech Bubbles):",
                options=_dg_mode_opts,
                index=_dg_mode_opts.index(_cur_dg_mode),
                format_func=lambda v: (
                    "🎬 2D Cartoon Animation (Default · Full-Bleed · No Speech Bubbles · Hybrid Flow 360p + Veo Lite)"
                    if v == "cartoon_2d_full_bleed"
                    else "🖼️ Still Comic Panels — Clean (No Speech Bubbles · Previous Bheem vs. Duryodhana Style · 0 Video Credits)"
                ),
                horizontal=False,
                key=f"s3_dg_visual_mode_{pid}",
            )
            st.session_state["omni_dharmagatha_visual_mode"] = selected_dg_anim_style
        with st.expander(
            "⚙️ Advanced Format Overrides (Channel Locked by Default)",
            expanded=(BGM_SCORE_PRESETS.get(cur_bgm_pre) == "__CUSTOM_UPLOAD__"),
        ):
            rc1, rc2 = st.columns([1.25, 1.0])
            with rc1:
                cinema_presets_s3 = list(CINEMA_STYLE_PRESETS.keys())
                cinema_preset_s3 = st.selectbox(
                    "🎥 Visual Style:",
                    options=cinema_presets_s3,
                    index=cinema_presets_s3.index(cur_p_s3) if cur_p_s3 in cinema_presets_s3 else 0,
                    key="render_cinema_preset_sel",
                )
                st.session_state["omni_cinema_preset"] = cinema_preset_s3
                bgm_presets_s3 = list(BGM_SCORE_PRESETS.keys())
                cur_bgm_s3 = st.session_state.get("omni_bgm_preset", DEFAULT_BGM_PRESET)
                selected_bgm_preset_s3 = st.selectbox(
                    "🎼 Background Music Style:",
                    options=bgm_presets_s3,
                    index=bgm_presets_s3.index(cur_bgm_s3) if cur_bgm_s3 in bgm_presets_s3 else 0,
                    key="render_bgm_preset_sel",
                )
                st.session_state["omni_bgm_preset"] = selected_bgm_preset_s3
                st.caption(
                    "🎬 Hollywood Bass/Treble EQ + vocal-pocket mastering & script-synced risers/impacts are active automatically."
                )
            with rc2:
                _bgm_low_s3 = f"{selected_bgm_preset_s3} {a1.niche} {a1.topic}".lower()
                _default_bold_bgm = bool(
                    is_dharmagatha_channel(st.session_state.get("omni_channel_title", ""), a1.niche)
                    or is_comic_visual_preset(cinema_preset_s3)
                    or any(
                        tok in _bgm_low_s3
                        for tok in ("war", "mahabharata", "epic", "battle", "horror", "supernatural", "mytholog", "comic", "crime", "prison", "fight", "duel", "religious", "devotional", "dharmagatha", "katha")
                    )
                )
                bgm_level_opts = [
                    "🔥 Bold & Dramatic (War / Action / Horror)",
                    "🎵 Balanced (Recommended)",
                    "🕊️ Soft & Subtle (Tutorials / Finance)",
                ]
                bgm_level_label = st.selectbox(
                    "🎵 Background Music Volume:",
                    options=bgm_level_opts,
                    index=0 if _default_bold_bgm else 1,
                    help="War, Horror & Comic action scenes sound best at Bold & Dramatic (-7 dB under speech, swelling to -2 dB in pauses).",
                    key="opt_bgm_level",
                )
                bgm_level_map = {
                    "🔥 Bold & Dramatic (War / Action / Horror)": -7.0,
                    "🎵 Balanced (Recommended)": -10.0,
                    "🕊️ Soft & Subtle (Tutorials / Finance)": -14.5,
                }
                selected_bgm_duck_db = bgm_level_map[bgm_level_label]
                enable_foley_sfx = st.checkbox(
                    "🔊 Real Recorded Environmental & Combat SFX (Wind, Clashes, Thunder, Creaks)",
                    value=True,
                    key="opt_enable_foley_sfx",
                )
                burn_subtitles_s3 = st.checkbox(
                    "🔥 Burn-In Subtitles onto Video (Uncheck for Multi-Language Audio / MrBeast MLA)",
                    value=True,
                    help="Turn OFF if you plan to attach multiple dubbed audio tracks on one YouTube video so Spanish/German/Hindi/Tamil viewers use YouTube native CC captions instead of hardcoded text.",
                    key="opt_burn_subtitles_s3",
                )
                is_short_only_intro_chk = getattr(a1, "video_format", "long_and_short") == "short_only"
                _default_intro_s3 = bool(
                    "hindi" in str(getattr(a1, "language_tone", "") or "").lower()
                    or "religious" in str(getattr(a1, "niche", "") or "").lower()
                    or "comic" in str(getattr(a1, "niche", "") or "").lower()
                )
                enable_channel_intro_s3 = (
                    False
                    if is_short_only_intro_chk
                    else st.checkbox(
                        "🎬 Insert Channel Theme Intro Bumper After Opening Hook (~3s)",
                        value=_default_intro_s3,
                        help="Enabled by default on DharmaGatha storytelling; disabled by default on cold-traffic US explainer channels to prevent 00:08 viewer drop-off.",
                        key="opt_enable_channel_intro_s3",
                    )
                )
                if enable_channel_intro_s3:
                    _intro_ch_name = (
                        st.session_state.get("omni_channel_title")
                        or str((db.get_project(pid) or {}).get("target_channel_title") or "")
                        or a1.niche
                    )
                    _intro_th = resolve_channel_intro_theme(_intro_ch_name, a1.niche)
                    _intro_slug = sanitize_slug(_intro_ch_name or str(_intro_th["theme_key"]), 36) or str(_intro_th["theme_key"])
                    _intros_dir = cfg.projects_dir.parent / "channel_intros"
                    _custom_intro_p = _intros_dir / f"{_intro_slug}_custom_intro.mp4"
                    with st.expander(f"🎨 Channel Intro Settings ({_intro_th['display_name']})", expanded=False):
                        if _custom_intro_p.exists() and _custom_intro_p.stat().st_size > 8192:
                            st.success("✅ Custom uploaded channel intro active for all long-form videos on this channel!")
                            if st.button("🔄 Revert to Auto-Generated Theme Intro", key=f"btn_rm_custom_intro_{_intro_slug}_{pid}"):
                                _custom_intro_p.unlink(missing_ok=True)
                                st.rerun()
                        else:
                            st.caption(
                                f"Auto-generating a 3.0s **{_intro_th['display_name']}** animated intro matching your channel theme & signature audio sting (0 credits). "
                                "Or upload your own reusable `.mp4` intro below:"
                            )
                        up_intro_mp4 = st.file_uploader(
                            "Upload Custom Channel Intro (.mp4, 2–7s):",
                            type=["mp4", "mov"],
                            key=f"up_ch_intro_{_intro_slug}_{pid}",
                        )
                        if up_intro_mp4 is not None:
                            _intros_dir.mkdir(parents=True, exist_ok=True)
                            _custom_intro_p.write_bytes(up_intro_mp4.getvalue())
                            st.toast(f"Saved reusable custom intro for {_intro_th['display_name']}!", icon="🎬")
                            st.rerun()

            st.markdown("**⚡ Parallel Speed & 📱 Multi-Shorts Extraction:**")
            is_short_only_shared = getattr(a1, "video_format", "long_and_short") == "short_only"
            if is_short_only_shared:
                selected_parallel_workers_s3 = int(
                    st.slider(
                        "⚡ Parallel Render Workers:",
                        min_value=1,
                        max_value=6,
                        value=4,
                        step=1,
                        help="Runs AI planning, headless Chrome scene rendering, TTS voiceovers & audio mixing in parallel (4–6 workers cuts total time 5×–8×).",
                        key="opt_parallel_workers_s3",
                    )
                )
                selected_extra_shorts_s3 = 0
                selected_extra_short_dur_s3 = 35
                selected_extra_short_framing_s3 = "auto"
            else:
                ps_c1, ps_c2, ps_c3, ps_c4 = st.columns([1.15, 1.15, 0.75, 1.25])
                with ps_c1:
                    selected_parallel_workers_s3 = int(
                        st.slider(
                            "⚡ Parallel Workers:",
                            min_value=1,
                            max_value=6,
                            value=4,
                            step=1,
                            help="Runs AI scene planning (up to 6×), Chrome renders (up to 4×), TTS voiceovers (up to 5×), FFmpeg clips & Shorts in parallel — cuts total render time 5×–8×.",
                            key="opt_parallel_workers_s3",
                        )
                    )
                with ps_c2:
                    selected_extra_shorts_s3 = int(
                        st.number_input(
                            "📱 Detail Shorts (+ 1 Hook Short):",
                            min_value=0,
                            max_value=10,
                            value=2,
                            step=1,
                            help="Default = 2 Detail Shorts + 1 Viral Hook Short (3 Shorts total per video), extracted automatically from distinct chapters of your main video.",
                            key="opt_extra_shorts_count_s3",
                        )
                    )
                with ps_c3:
                    selected_extra_short_dur_s3 = int(
                        st.selectbox(
                            "⏱️ Length:",
                            options=[25, 35, 45, 55],
                            index=1,
                            format_func=lambda s: f"{s}s",
                            disabled=(selected_extra_shorts_s3 == 0),
                            key="opt_extra_short_dur_s3",
                        )
                    )
                with ps_c4:
                    selected_extra_short_framing_s3 = str(
                        st.selectbox(
                            "🖼️ Detail Shorts Framing:",
                            options=["auto", "blur_pillar", "center_crop"],
                            index=0,
                            format_func=lambda m: (
                                "✨ Auto (Full Diagram / Crop Cinema)"
                                if m == "auto"
                                else (
                                    "📐 Fit Full 16:9 Diagram (Best for Charts)"
                                    if m == "blur_pillar"
                                    else "🎬 Fill 9:16 Center Crop (Cinema)"
                                )
                            ),
                            disabled=(selected_extra_shorts_s3 == 0),
                            key="opt_extra_short_framing_s3",
                        )
                    )
                if selected_extra_shorts_s3 > 0:
                    st.caption(
                        f"📱 Default **{1 + selected_extra_shorts_s3}-Short Pack**: **1 Viral Hook Short (10–20s)** + "
                        f"**{selected_extra_shorts_s3} Detail Short(s) ({selected_extra_short_dur_s3}s each from distinct chapters)** in parallel — all ready to publish in Step 4."
                    )

            custom_bgm_file_path: Optional[str] = None
            if BGM_SCORE_PRESETS.get(selected_bgm_preset_s3) == "__CUSTOM_UPLOAD__":
                bgm_dir = cfg.projects_dir / f"{pid}_{sanitize_slug(a1.topic)}" / "audio"
                bgm_dir.mkdir(parents=True, exist_ok=True)
                up_bgm = st.file_uploader(
                    "🎵 Upload Google Flow Music (Lyria 4) / Custom BGM Track (.mp3, .wav, .m4a):",
                    type=["mp3", "wav", "m4a"],
                    key="upload_custom_bgm_s3",
                )
                if up_bgm is not None:
                    dst_bgm = bgm_dir / f"user_custom_bgm{Path(up_bgm.name).suffix.lower()}"
                    dst_bgm.write_bytes(up_bgm.getvalue())
                    st.session_state["omni_custom_bgm_path"] = str(dst_bgm)
                    st.success(f"✅ Music attached: `{up_bgm.name}`")
                if st.session_state.get("omni_custom_bgm_path") and Path(st.session_state["omni_custom_bgm_path"]).exists():
                    custom_bgm_file_path = st.session_state["omni_custom_bgm_path"]
                    st.audio(Path(custom_bgm_file_path).read_bytes())

            st.markdown("**🧍 Optional Presenter Photo:**")
            av_c1, av_c2 = st.columns(2)
            with av_c1:
                include_avatar_thumb = st.checkbox(
                    "Show my photo on Thumbnail",
                    value=False,
                    key="opt_include_avatar_thumb",
                )
            with av_c2:
                include_avatar_video = st.checkbox(
                    "Show presenter badge on Intro & Outro",
                    value=False,
                    key="opt_include_avatar_video",
                )

            creator_side = "left"
            avatar_thumb_mode = "real_photo"
            if include_avatar_thumb:
                opt_c1, opt_c2 = st.columns(2)
                with opt_c1:
                    av_style_lbl = st.selectbox(
                        "Photo Style:",
                        options=[
                            "Real Studio Photo Cutout (Recommended)",
                            "Stylized AI Portrait",
                        ],
                        index=0,
                        key="opt_avatar_thumb_style",
                    )
                    avatar_thumb_mode = "real_photo" if av_style_lbl.startswith("Real") else "ai_pro"
                with opt_c2:
                    creator_side = st.selectbox(
                        "Photo Position:",
                        options=["left", "right"],
                        index=0,
                        key="thumb_creator_side",
                    )

            if include_avatar_thumb or include_avatar_video:
                with st.expander("🪪 Update Your Studio Photo", expanded=False):
                    studio_refs = [p for p in (cfg.likeness_dir / "image_13.png", cfg.likeness_dir / "image_14.png") if p.exists()]
                    if studio_refs:
                        lcols = st.columns(len(studio_refs))
                        for lcol, lp in zip(lcols, studio_refs):
                            with lcol:
                                st.image(str(lp), use_container_width=True)
                    up_ref = st.file_uploader(
                        "Upload New Studio Photo:",
                        type=["png", "jpg", "jpeg"],
                        key="replace_likeness_img",
                    )
                    if up_ref is not None:
                        (cfg.likeness_dir / "image_13.png").write_bytes(up_ref.getvalue())
                        st.success("✅ Studio photo updated!")

        is_rendering = worker.is_running(render_task_key)
        frames_task_key = f"frames_{pid}"
        is_previewing_frames = worker.is_running(frames_task_key)
        is_zc_running_s3 = worker.is_running(zc_task_key_s3)
        is_3js_running_s3 = worker.is_running(threejs_task_key_s3)
        any_busy = is_rendering or is_previewing_frames or is_zc_running_s3 or is_3js_running_s3

        proj_dir_s3 = cfg.projects_dir / f"{pid}_{sanitize_slug(a1.topic)}"
        proj_clips_dir = proj_dir_s3 / "clips_16x9"
        flow_custom_dir = proj_dir_s3 / "custom_assets"
        flow_custom_dir.mkdir(parents=True, exist_ok=True)
        sewn_saved_p = flow_custom_dir / "flow_sewn_master_16x9.mp4"
        t16_saved_p = flow_custom_dir / "flow_thumb_16x9.png"
        t9_saved_p = flow_custom_dir / "flow_thumb_9x16.png"
        saved_custom_shorts = sorted(
            [p for p in flow_custom_dir.glob("flow_short_9x16_*.mp4") if _safe_file_size(p) > 16384]
        )

        has_sewn_ready = _safe_file_size(sewn_saved_p) > 16384
        has_t16_ready = _safe_file_size(t16_saved_p) > 2048
        has_t9_ready = _safe_file_size(t9_saved_p) > 2048

        active_daily_limit = float(worker.get_daily_cost_limit_usd())
        active_ch_title_s3 = st.session_state.get("omni_channel_title", "")
        is_tutorial_s3 = is_tutorial_video(a1.niche, a1.topic, active_ch_title_s3)
        is_short_only_s3 = getattr(a1, "video_format", "long_and_short") == "short_only"
        if is_short_only_s3:
            st.info(
                "📱 **Short Video Only Mode (9:16 Vertical · `1080×1920`)** — Renders ONLY a native standalone vertical YouTube Short "
                "across all scenes with burned 9:16 captions (skips horizontal 16:9 rendering for faster output)."
            )
        if is_tutorial_s3:
            studio_tabs = st.tabs([
                "🧊 Three.js 3D Tutorial Studio ($0 · Default)",
                "🍌 Nano Banana & $0 Studio",
                "⚡ Google Flow (Local)",
                "☁️ Google Cloud (Vertex AI)",
            ])
            tab_threejs, tab_nanobanana, tab_flow, tab_cloud = (
                studio_tabs[0],
                studio_tabs[1],
                studio_tabs[2],
                studio_tabs[3],
            )
        else:
            studio_tabs = st.tabs([
                "🍌 Nano Banana Animated & $0 Studio",
                "🧊 Three.js 3D Code Studio ($0)",
                "⚡ Google Flow (Local)",
                "☁️ Google Cloud (Vertex AI)",
            ])
            tab_nanobanana, tab_threejs, tab_flow, tab_cloud = (
                studio_tabs[0],
                studio_tabs[1],
                studio_tabs[2],
                studio_tabs[3],
            )

        # ==============================================================
        # SECTION 1: 🍌 NANO BANANA ANIMATED & $0 STUDIO
        # ==============================================================
        with tab_nanobanana:
            if is_dharmagatha_channel(active_ch_title_s3, a1.niche) or is_comic_visual_preset(cinema_preset_s3):
                if selected_dg_anim_style == "motion_comic_panel_fx":
                    st.success(
                        "🖼️ **DharmaGatha Still Comic Panels (Clean — No Speech Bubbles · 0 Video Credits):** "
                        "Previous *Bheem vs. Duryodhana* comic panel style · Amar Chitra Katha 2K stills + smooth zoom/pan & ink border · "
                        "Multi-Character Lock · **Speech Bubbles OFF** · Multi-Speaker Hindi Voices + War/Devotional Score & SFX!"
                    )
                else:
                    st.success(
                        "🎬 **DharmaGatha 2D Cartoon Animation (Default · Full-Bleed · No Speech Bubbles):** "
                        "Amar Chitra Katha 2K panels animated via Hybrid Flow `360p→720p` + Vertex `Veo 3.1 Lite` · "
                        "Zero panel borders · **Speech Bubbles OFF** · Multi-Character Lock · Toddler Kanhaiya Voice + Bansuri/War BGM!"
                    )
            elif is_tutorial_s3:
                st.info(
                    "✨ **Tutorial & Explainer Studio Active:** Renders smoothly using the **2D/3D Code Motion & Three.js Engine** "
                    "with animated diagrams, circuits, charts & step-by-step visuals (`$0` Flow credits). "
                    "Any unattached scenes will automatically render in the Code Motion Studio when you click Render."
                )
            st.markdown(
                """
                <div class="omni-cost-card">
                    <div>
                        <div class="omni-cost-main">🍌 Nano Banana Animated Cinema — Highest Tier Stills + Smooth Motion FX</div>
                        <div class="omni-cost-sub">Uses your highest Nano Banana subscription tier (`Nano Banana 3 → Pro → 2.1 → Lite`, or 0 Flow credits locally) to generate vivid character stills and animate them with 6 camera moves + cinema FX.</div>
                    </div>
                    <span class="omni-cost-save">ULTRA LOW / $0</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            _render_zero_cost_visual_builder(
                pid,
                a1,
                a2,
                flow_custom_dir,
                cinema_preset_s3,
                key_prefix="s3_",
            )

            with st.container(border=True):
                st.markdown("#### 🎞️ Animation FX & Final Assembly")
                zc_o1, zc_o2 = st.columns([1.3, 1.0])
                zc_tts_choice = "gemini_tts"
                is_comic_s3 = is_comic_visual_preset(cinema_preset_s3) or is_dharmagatha_channel(active_ch_title_s3, a1.niche)
                with zc_o1:
                    anim_opts_s3 = ["cartoon_2d_full_bleed", "motion_comic_panel_fx", "cinematic_ken_burns_fx", "dramatic_zoom_fx", "gentle_pan"]
                    _def_anim_idx = (
                        anim_opts_s3.index(selected_dg_anim_style)
                        if (is_comic_s3 and selected_dg_anim_style in anim_opts_s3)
                        else (0 if is_comic_s3 else 2)
                    )
                    zc_anim_style = st.selectbox(
                        "🎞️ Image Animation Effect:",
                        options=anim_opts_s3,
                        index=_def_anim_idx,
                        format_func=lambda v: (
                            "🎬 Clean Full-Bleed 2D Cartoon (No Border · No Speech Bubbles)"
                            if v == "cartoon_2d_full_bleed"
                            else (
                                "💥 Still Comic Panel FX (Bheem vs. Duryodhana Ink Border · No Speech Bubbles)"
                                if v == "motion_comic_panel_fx"
                                else (
                                    "🎬 Cinematic 6-Move Ken Burns + Vignette FX"
                                    if v == "cinematic_ken_burns_fx"
                                    else (
                                        "🔥 Dramatic Zoom + Film Grain FX"
                                        if v == "dramatic_zoom_fx"
                                        else "🕊️ Gentle Horizontal Pan & Fade"
                                    )
                                )
                            )
                        ),
                        key=f"s3_zc_anim_fx_{pid}",
                    )
                with zc_o2:
                    zc_nb_tier = st.selectbox(
                        "🍌 Nano Banana Version:",
                        options=["highest", "workhorse"],
                        index=0,
                        format_func=lambda t: "🏆 Highest Tier (Nano Banana 3 → 2.1)" if t == "highest" else "⚡ Fast Workhorse (2.1)",
                        key=f"s3_zc_nb_tier_{pid}",
                    )
                zc_use_ai_thumb = True
                zc_auto_fill = False
                zc_use_lyria = True
                st.caption("🎙️ **Voice:** `gemini-3.8-flash-tts` (Locked) · 🎼 **BGM:** Permanent Cached Channel Lyria Theme · 🖼️ **Thumbnail:** 2K Nano Banana")

                px_k_s3, pb_k_s3 = get_free_stock_api_keys(db=db, config=cfg)
                zc_missing_cnt = sum(
                    1
                    for _s in a2.scenes
                    if not (
                        _s.asset_mode == "custom_upload"
                        and bool((_s.custom_asset_path or "").strip())
                        and _safe_file_size(str(_s.custom_asset_path)) > 16384
                    )
                )
                zc_auto_nb_cloud = bool(zc_missing_cnt > 0 and not zc_auto_fill and cfg.has_valid_gemini_key)
                if is_short_only_s3:
                    zc_btn_lbl = (
                        "📱 Render Mythic Comic Short (9:16 · Auto Nano Banana Panels + Multi-Voice + SFX)"
                        if (zc_auto_nb_cloud and is_comic_s3)
                        else ("📱 Render Vertical Short Video (9:16 · Auto Nano Banana Stills)" if zc_auto_nb_cloud else "📱 Render Vertical Short Video (9:16 · $0)")
                    )
                else:
                    zc_btn_lbl = (
                        "🎨 Render Mythic Comic Video (16:9 + 9:16 · Auto Nano Banana Panels + Character Lock + SFX)"
                        if (zc_auto_nb_cloud and is_comic_s3)
                        else "🍌 Render Nano Banana Animated Video (16:9 + 9:16)"
                    )
                zc_render_btn = st.button(
                    zc_btn_lbl,
                    type="primary",
                    use_container_width=True,
                    disabled=any_busy,
                    key=f"s3_btn_render_zero_{pid}",
                )
                if zc_render_btn:
                    st.session_state["agent3_output"] = None
                    # When user clicks Render directly before generating stills, automatically generate
                    # Nano Banana panels with Multi-Character Lock via `ai_keyframes_kenburns` instead of failing!
                    eff_zc_quality = "ai_keyframes_kenburns" if zc_auto_nb_cloud else "zero_cost_studio"
                    launched_zc = worker.submit_task(
                        task_key=render_task_key,
                        project_id=pid,
                        job_type="master_render",
                        label=f"Mythic Comic Studio: {a1.topic[:24]}" if is_comic_s3 else f"Nano Banana Animated: {a1.topic[:24]}",
                        fn=run_agent3_with_global_localization,
                        kwargs={
                            "project_id": pid,
                            "agent1": a1,
                            "agent2": a2,
                            "render_quality": eff_zc_quality,
                            "force_ai_cinema": True,
                            "cinema_preset": cinema_preset_s3,
                            "bgm_preset": selected_bgm_preset_s3,
                            "custom_bgm_path": custom_bgm_file_path,
                            "bgm_duck_db": selected_bgm_duck_db,
                            "enable_foley_sfx": enable_foley_sfx,
                            "burn_subtitles": bool(burn_subtitles_s3),
                            "enable_channel_intro": bool(enable_channel_intro_s3),
                            "channel_title_override": str(st.session_state.get("omni_channel_title") or ""),
                            "reuse_existing_clips": False,
                            "include_avatar_in_thumbnail": include_avatar_thumb,
                            "avatar_thumbnail_mode": avatar_thumb_mode,
                            "include_avatar_in_video": include_avatar_video,
                            "creator_side": creator_side,
                            "prefer_fast_local_tts": False,
                            "use_ai_thumbnail": bool(zc_use_ai_thumb),
                            "tts_engine_preference": "gemini_tts",
                            "use_lyria_bgm": bool(zc_use_lyria),
                            "zero_cost_auto_stock_missing": bool(zc_auto_fill),
                            "pexels_api_key": px_k_s3,
                            "pixabay_api_key": pb_k_s3,
                            "flow_mcp_url": st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL),
                            "image_animation_style": zc_anim_style,
                            "enable_comic_dialogue_bubbles": False,
                            "nano_banana_tier": zc_nb_tier,
                            "custom_thumbnail_16x9_path": str(t16_saved_p) if has_t16_ready else None,
                            "custom_thumbnail_9x16_path": str(t9_saved_p) if has_t9_ready else None,
                            "series_lead_portrait_path": series_lead_portrait_s3,
                            "series_cast_portraits": series_cast_portraits_s3,
                            "parallel_workers": int(selected_parallel_workers_s3),
                            "extra_shorts_count": int(selected_extra_shorts_s3),
                            "extra_short_duration_sec": float(selected_extra_short_dur_s3),
                            "extra_shorts_framing": selected_extra_short_framing_s3,
                            "config": cfg,
                            "db": db,
                        },
                        estimated_cost_usd=0.0,
                    )
                    if launched_zc:
                        st.session_state["render_task_key"] = render_task_key
                        st.toast("Started $0 Creation video render!", icon="🆓")
                        st.rerun()

            with st.expander("✂️ Viral Reel Miner & OpenShorts Auto-Clipper (YouTube URL or Long Video → 9:16 Reels · $0)", expanded=False):
                st.caption("Extract 1–5 vertical `1080x1920` viral Reels from a YouTube URL or any 16:9 long video at $0 cost with synced captions.")
                a3_cur_os = st.session_state.get("agent3_output") or {}
                rendered_16_p = Path(a3_cur_os.get("video_16x9_path", "")) if a3_cur_os.get("video_16x9_path") else None
                _render_viral_reel_miner_youtube_ui(
                    out_dir=proj_dir_s3 / "renders" / "openshorts",
                    flow_custom_dir=flow_custom_dir,
                    key_prefix="s3_os_",
                    pid=pid,
                    cfg=cfg,
                    a2=a2,
                    rendered_16_p=rendered_16_p,
                    has_sewn_ready=has_sewn_ready,
                    sewn_saved_p=sewn_saved_p,
                    any_busy=any_busy,
                    allow_send_to_publish=False,
                )

        # ==============================================================
        # SECTION 2: 🧊 THREE.JS 3D CODE STUDIO ($0 CREDITS)
        # ==============================================================
        with tab_threejs:
            st.markdown(
                """
                <div class="omni-cost-card">
                    <div>
                        <div class="omni-cost-main">✨ 2D/3D Code Motion &amp; Three.js Studio — Explainers, Finance, Science, History &amp; Tutorials</div>
                        <div class="omni-cost-sub">Renders smooth, auto-verified <b>Veritasium / 3Blue1Brown / ByteByteGo-style 2D/3D motion graphics</b> &amp; isometric 3D voxel diagrams with <b>±1ms animation-synced sound effects</b> — uses <b>0 Flow/Veo Video Credits</b>!</div>
                    </div>
                    <span class="omni-cost-save">CODE MOTION · $0</span>
                </div>
                """,
                unsafe_allow_html=True,
            )

            rt_3js = probe_threejs_runtime()
            if rt_3js.get("ready"):
                st.success(
                    "🟢 Local 2D/3D Code Motion & Three.js Engine Ready (Auto-Verified Motion + Frame-Synced SFX + H.264) · **0 Flow/Cloud Video Credits**"
                )
            else:
                st.warning(
                    f"⚠️ Three.js runtime missing: {', '.join(rt_3js.get('missing') or ['Unknown'])}. "
                    "Ensure Node, Google Chrome, and `threejs_studio` npm dependencies (`npm install`) are present locally."
                )

            style_keys_3js = list(THREEJS_STYLE_PRESETS.keys())
            rec_style_3js = auto_recommend_threejs_style(
                a1.niche,
                active_ch_title_s3,
                topic=a1.topic,
            )
            def_idx_3js = style_keys_3js.index(rec_style_3js) if rec_style_3js in style_keys_3js else 0

            with st.container(border=True):
                tj_c1, tj_c2 = st.columns([1.45, 1.0])
                with tj_c1:
                    sel_style_3js = st.selectbox(
                        "🎭 2D/3D Motion Style Preset (auto-matched to your Niche / Channel):",
                        options=style_keys_3js,
                        index=def_idx_3js,
                        format_func=lambda k: THREEJS_STYLE_PRESETS[k]["label"],
                        key=f"s3_3js_style_{pid}",
                    )
                    st.caption(THREEJS_STYLE_PRESETS[sel_style_3js]["description"])
                with tj_c2:
                    res_choices_3js = [
                        ("1280x720 HD 16:9 (Fast · Recommended)", (1280, 720)),
                        ("1920x1080 Full HD 16:9", (1920, 1080)),
                        ("1080x1920 Vertical 9:16 (Shorts)", (1080, 1920)),
                    ]
                    res_lbls_3js = [r[0] for r in res_choices_3js]
                    picked_res_lbl = st.selectbox(
                        "📐 Render Resolution:",
                        options=res_lbls_3js,
                        index=2 if is_short_only_s3 else 0,
                        key=f"s3_3js_res_{pid}",
                    )
                    tj_w, tj_h = dict(res_choices_3js)[picked_res_lbl]

                tj_r1, tj_r2, tj_r3 = st.columns(3)
                with tj_r1:
                    tj_start = st.number_input(
                        "Start Scene #:",
                        min_value=1,
                        max_value=len(a2.scenes),
                        value=1,
                        step=1,
                        key=f"s3_3js_start_{pid}",
                    )
                with tj_r2:
                    tj_end = st.number_input(
                        "End Scene #:",
                        min_value=int(tj_start),
                        max_value=len(a2.scenes),
                        value=len(a2.scenes),
                        step=1,
                        key=f"s3_3js_end_{pid}",
                    )
                is_motion_style_s3 = sel_style_3js in ("topperslab_edu_3d", "motion_canvas_2d")
                ch_th_s3 = infer_channel_visual_theme(a1)
                tj_tts_choice = "gemini_tts"
                st.caption("🎙️ **Voice:** `gemini-3.8-flash-tts` (Locked) · 🎼 **BGM:** Permanent Cached Channel Lyria Theme · 🍌 **Backdrops:** 2K Flow (0 Credits)")
                with st.expander("⚙️ Advanced Motion Render Settings", expanded=False):
                    adv_c1, adv_c2 = st.columns(2)
                    with adv_c1:
                        tj_fps = st.selectbox("🎞️ Frame Rate:", options=[24, 30], index=0, key=f"s3_3js_fps_{pid}")
                        _bd_opts = list(BACKDROP_REUSE_MODES.keys())
                        tj_bd_reuse = st.selectbox(
                            "⚡ Nano Banana Backdrop Sharing:",
                            options=_bd_opts,
                            index=_bd_opts.index("chapter") if "chapter" in _bd_opts else _bd_opts.index("pairs"),
                            format_func=lambda m: BACKDROP_REUSE_MODES.get(m, m),
                            key=f"s3_3js_bd_reuse_{pid}",
                        )
                    with adv_c2:
                        tj_nb_bg = st.checkbox("🍌 2K Flow Backdrops + Motion Overlays", value=True, key=f"s3_3js_nb_bg_{pid}")
                        tj_skip = st.checkbox("⏭️ Skip already attached scenes", value=False, key=f"s3_3js_skip_{pid}")
                        tj_show_titles = st.checkbox("🏷️ Show Scene Title Boxes", value=False, key=f"s3_3js_show_titles_{pid}")
                        tj_ai_dir = st.checkbox("🧠 AI Scene Choreographer", value=bool(cfg.has_valid_gemini_key), disabled=not bool(cfg.has_valid_gemini_key), key=f"s3_3js_aidir_{pid}")
                        tj_custom_js = st.checkbox("✨ AI Custom Motion JS per Scene", value=bool(cfg.has_valid_gemini_key and is_motion_style_s3), disabled=not bool(cfg.has_valid_gemini_key), key=f"s3_3js_customjs_{pid}")
                        tj_use_lyria = st.checkbox("🎼 Use Cached Channel Lyria BGM Pool", value=True, key=f"s3_3js_lyria_{pid}")

                tb1, tb2, tb3 = st.columns([1.0, 1.2, 1.1])
                with tb1:
                    btn_3js_demo = st.button(
                        f"⚡ 1-Scene Demo (Scene {int(tj_start)})",
                        use_container_width=True,
                        disabled=any_busy or not rt_3js.get("ready"),
                        key=f"s3_3js_btn_demo_{pid}",
                    )
                with tb2:
                    btn_3js_all = st.button(
                        f"✨ Render Scenes {int(tj_start)}–{int(tj_end)} (Local)",
                        type="primary",
                        use_container_width=True,
                        disabled=any_busy or not rt_3js.get("ready"),
                        key=f"s3_3js_btn_all_{pid}",
                    )
                with tb3:
                    if st.button(
                        "🤖 Produce via Antigravity (Neon XHigh)",
                        use_container_width=True,
                        key=f"s3_btn_ag_produce_{pid}",
                        help="Hands full production directly to Antigravity Ultra (`Gemini Neon XHigh`) + Flow MCP + cached channel BGM.",
                    ):
                        _res_ag3 = dispatch_to_antigravity(
                            "produce",
                            {
                                "channel": active_ch_title_s3,
                                "topic": a1.topic,
                                "minutes": float(a1.target_duration_minutes or 6.5),
                                "video_format": str(a1.video_format or "long_and_short"),
                            },
                            open_app=True,
                            db=db,
                        )
                        st.session_state["last_antigravity_dispatch"] = _res_ag3
                        st.toast(_res_ag3["message"], icon="⚡")
                        st.rerun()

                if btn_3js_demo or btn_3js_all:
                    tgt_end = int(tj_start) if btn_3js_demo else int(tj_end)
                    tgt_skip = False if btn_3js_demo else bool(tj_skip)
                    launched_3js = worker.submit_task(
                        task_key=threejs_task_key_s3,
                        project_id=pid,
                        job_type="threejs_3d_render",
                        label=f"Code Motion 3D: {a1.topic[:24]}",
                        fn=run_threejs_batch_pipeline,
                        kwargs={
                            "project_id": pid,
                            "task_key": threejs_task_key_s3,
                            "agent1": a1,
                            "agent2": a2,
                            "custom_dir": flow_custom_dir,
                            "style_id": sanitize_style_for_tutorial(sel_style_3js, a1.niche, a1.topic, active_ch_title_s3),
                            "width": int(tj_w),
                            "height": int(tj_h),
                            "fps": int(tj_fps),
                            "scene_start": int(tj_start),
                            "scene_end": tgt_end,
                            "skip_attached_scenes": tgt_skip,
                            "use_ai_director": bool(tj_ai_dir),
                            "generate_custom_js": bool(tj_custom_js),
                            "use_nanobanana_backdrops": bool(tj_nb_bg),
                            "show_callout": bool(tj_show_titles),
                            "show_role_badges": False,
                            "max_workers": int(selected_parallel_workers_s3),
                            "flow_mcp_url": st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL),
                            "nano_banana_tier": "highest",
                            "backdrop_reuse": str(tj_bd_reuse),
                            "config": cfg,
                            "db": db,
                        },
                        estimated_cost_usd=0.0,
                    )
                    if launched_3js:
                        st.toast("Started $0 2D/3D Code Motion render!", icon="✨")
                        st.rerun()

                tj_jobs = db.get_project_jobs(pid, job_type="threejs_3d_render")
                if is_3js_running_s3 or tj_jobs:
                    latest_tj = tj_jobs[-1] if tj_jobs else {"status": "running", "progress_pct": 4, "message": "Initializing Three.js WebGL..."}
                    if is_3js_running_s3:
                        st.progress(max(0.02, min(1.0, float(latest_tj.get("progress_pct", 5)) / 100.0)))
                        st.caption(f"🧊 {latest_tj.get('message', 'Rendering 3D WebGL scenes...')}")
                        time.sleep(2.0)
                        fresh_proj_3 = db.get_project(pid)
                        if fresh_proj_3 and fresh_proj_3.get("agent2_data"):
                            st.session_state["agent2_output"] = fresh_proj_3["agent2_data"]
                        st.rerun()
                    elif latest_tj.get("status") == "failed":
                        tj_err = worker.get_task_error(threejs_task_key_s3) or latest_tj.get("message", "Three.js render paused.")
                        st.error(f"Three.js 3D Studio paused: {tj_err}")
                    elif latest_tj.get("status") == "done" or latest_tj.get("status") == "completed":
                        fresh_proj_3 = db.get_project(pid)
                        if fresh_proj_3 and fresh_proj_3.get("agent2_data"):
                            st.session_state["agent2_output"] = fresh_proj_3["agent2_data"]
                        st.success(f"✅ {latest_tj.get('message', 'Three.js 3D scenes ready!')}")

                rendered_3js_previews = sorted(flow_custom_dir.glob("scene_*_threejs_preview.png"))
                rendered_3js_clips = sorted([p for p in flow_custom_dir.glob("scene_*_threejs.mp4") if _safe_file_size(p) > 4096])
                if rendered_3js_clips:
                    st.markdown(f"**🎞️ Rendered Three.js 3D Clips ({len(rendered_3js_clips)}/{len(a2.scenes)} scenes attached):**")
                    show_items = rendered_3js_previews[:6] if rendered_3js_previews else rendered_3js_clips[:4]
                    pcols = st.columns(min(3, len(show_items)))
                    for idx_p, item_p in enumerate(show_items):
                        with pcols[idx_p % len(pcols)]:
                            if item_p.suffix.lower() == ".png":
                                st.image(str(item_p), caption=item_p.stem.replace("_threejs_preview", ""), use_container_width=True)
                            else:
                                st.video(str(item_p))

                if rendered_3js_clips or is_tutorial_s3 or is_short_only_s3:
                    if is_short_only_s3:
                        assemble_3js_lbl = (
                            "📱 Assemble Final Vertical 3D Short (9:16 + Voiceover + Captions · $0)"
                            if rendered_3js_clips
                            else "📱 One-Click Render & Assemble Vertical 3D Short (9:16 · Three.js 3D + Voiceover + Captions · $0)"
                        )
                    else:
                        assemble_3js_lbl = (
                            "🎬 Assemble Final 3D Video (16:9 + 9:16 + Voiceover + Subtitles + Nano Banana Thumb · $0)"
                            if rendered_3js_clips
                            else "🎬 One-Click Render & Assemble Full 3D Tutorial Video (Three.js 3D + Voiceover + Subtitles · $0)"
                        )
                    if st.button(
                        assemble_3js_lbl,
                        type="primary",
                        use_container_width=True,
                        disabled=any_busy or (not rendered_3js_clips and not rt_3js.get("ready")),
                        key=f"s3_3js_btn_assemble_{pid}",
                    ):
                        st.session_state["agent3_output"] = None
                        launched_3js_master = worker.submit_task(
                            task_key=render_task_key,
                            project_id=pid,
                            job_type="master_render",
                            label=f"Assemble 3D Video: {a1.topic[:24]}",
                            fn=run_agent3_with_global_localization,
                            kwargs={
                                "project_id": pid,
                                "agent1": a1,
                                "agent2": a2,
                                "render_quality": "zero_cost_studio",
                                "force_ai_cinema": True,
                                "cinema_preset": cinema_preset_s3,
                                "bgm_preset": selected_bgm_preset_s3,
                                "custom_bgm_path": custom_bgm_file_path,
                                "bgm_duck_db": selected_bgm_duck_db,
                                "enable_foley_sfx": enable_foley_sfx,
                                "burn_subtitles": bool(burn_subtitles_s3),
                                "enable_channel_intro": bool(enable_channel_intro_s3),
                                "channel_title_override": str(st.session_state.get("omni_channel_title") or ""),
                                "reuse_existing_clips": False,
                                "include_avatar_in_thumbnail": include_avatar_thumb,
                                "avatar_thumbnail_mode": avatar_thumb_mode,
                                "include_avatar_in_video": include_avatar_video,
                                "creator_side": creator_side,
                                "prefer_fast_local_tts": False,
                                "use_ai_thumbnail": True,
                                "tts_engine_preference": "gemini_tts",
                                "use_lyria_bgm": bool(tj_use_lyria),
                                "zero_cost_auto_stock_missing": False,
                                "flow_mcp_url": st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL),
                                "nano_banana_tier": "highest",
                                "custom_thumbnail_16x9_path": str(t16_saved_p) if has_t16_ready else None,
                                "custom_thumbnail_9x16_path": str(t9_saved_p) if has_t9_ready else None,
                                "series_lead_portrait_path": series_lead_portrait_s3,
                                "series_cast_portraits": series_cast_portraits_s3,
                                "parallel_workers": int(selected_parallel_workers_s3),
                                "extra_shorts_count": int(selected_extra_shorts_s3),
                                "extra_short_duration_sec": float(selected_extra_short_dur_s3),
                                "extra_shorts_framing": selected_extra_short_framing_s3,
                                "auto_render_threejs_missing": True,
                                "threejs_style_id": sanitize_style_for_tutorial(sel_style_3js, a1.niche, a1.topic, active_ch_title_s3),
                                "threejs_use_nanobanana_backdrops": bool(tj_nb_bg),
                                "threejs_backdrop_reuse": str(tj_bd_reuse),
                                "threejs_use_ai_director": bool(tj_ai_dir),
                                "threejs_generate_custom_js": bool(tj_custom_js),
                                "threejs_show_callout": bool(tj_show_titles),
                                "config": cfg,
                                "db": db,
                            },
                            estimated_cost_usd=0.0,
                        )
                        if launched_3js_master:
                            st.session_state["render_task_key"] = render_task_key
                            st.toast("Assembling final Three.js 3D video!", icon="🎬")
                            st.rerun()

        # ==============================================================
        # SECTION 3: ⚡ GOOGLE FLOW (LOCAL)
        # ==============================================================
        with tab_flow:
            mcp_url_s3 = st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL)
            mcp_probe_s3_key = f"flow_mcp_probe_{pid}"
            if mcp_probe_s3_key not in st.session_state:
                st.session_state[mcp_probe_s3_key] = probe_flow_mcp(mcp_url_s3, fetch_status=False)
            mcp_info_s3 = st.session_state.get(mcp_probe_s3_key) or {}

            with st.container(border=True):
                sf_c1, sf_c2, sf_c3 = st.columns([1.8, 1.0, 1.0])
                with sf_c1:
                    if mcp_info_s3.get("reachable"):
                        cr_txt = f" · Credits: **{mcp_info_s3['credits']}**" if mcp_info_s3.get("credits") is not None else ""
                        st.success(f"🟢 Local `flow-mcp` Connected (`{mcp_url_s3}`){cr_txt}")
                    else:
                        st.info(f"⚡ Local `flow-mcp` not running at `{mcp_url_s3}` — upload your Flow exports below or start `flow-mcp`.")
                with sf_c2:
                    if st.button("🔄 Check Flow Credits", use_container_width=True, key=f"s3_flow_chk_{pid}"):
                        st.session_state[mcp_probe_s3_key] = probe_flow_mcp(mcp_url_s3, fetch_status=True)
                        st.rerun()
                with sf_c3:
                    if st.button("🎬 Go to Step 2 Flow Runner", use_container_width=True, key=f"s3_flow_goto_s2_{pid}"):
                        st.session_state["omni_step"] = 2
                        db.update_project_stage(pid, current_step=2)
                        st.rerun()

            with st.container(border=True):
                st.markdown("#### 🎬 Upload Sewn Google Flow Video, Optional 9:16 Short & Thumbnails")
                st.markdown(
                    "Generated & sewed your scenes inside **Google Flow**? Upload or auto-load your downloads below — "
                    "OMNI STUDIO aligns your stitched `16:9` video across all "
                    f"**{len(a2.scenes)} scenes**, and enriches BOTH your Full Video and 10–20s Hook Short with **locked Indian voiceover, "
                    "continuous BGM, Foley SFX & active captions**!"
                )
                fv_r1c1, fv_r1c2 = st.columns(2)
                with fv_r1c1:
                    sewn_up_ver_key = f"sewn_up_ver_{pid}"
                    sewn_up_ver = int(st.session_state.get(sewn_up_ver_key, 0))
                    up_sewn_vid = st.file_uploader(
                        "🎥 1. Sewn 16:9 Flow Master Video (.mp4/.mov · up to 1 GB):",
                        type=["mp4", "mov", "mkv", "webm"],
                        key=f"up_flow_sewn_{pid}_v{sewn_up_ver}",
                    )
                    if up_sewn_vid is not None:
                        import gc as _gc_up
                        import shutil as _shutil_up

                        with st.spinner("Saving video cleanly to disk..."):
                            up_sewn_vid.seek(0)
                            with open(sewn_saved_p, "wb") as _dst_f:
                                _shutil_up.copyfileobj(up_sewn_vid, _dst_f, length=2 * 1024 * 1024)
                        st.session_state[sewn_up_ver_key] = sewn_up_ver + 1
                        _gc_up.collect()
                        st.rerun()
                    if has_sewn_ready:
                        mb_sz = _safe_file_size(sewn_saved_p) / (1024 * 1024)
                        st.success(f"✅ Sewn 16:9 video saved ({mb_sz:.1f} MB)")
                    with st.expander("🔗 Or import via Google Drive / Direct URL (>400 MB)", expanded=False):
                        gdrive_vid_url = st.text_input(
                            "Public Google Drive share link or direct .mp4 URL:",
                            placeholder="https://drive.google.com/file/d/.../view",
                            key=f"gdrive_sewn_url_{pid}",
                        )
                        if gdrive_vid_url.strip() and st.button(
                            "⬇️ Stream Video from Link",
                            use_container_width=True,
                            key=f"btn_fetch_sewn_url_{pid}",
                        ):
                            import re as _re_gd
                            import requests as _req_gd

                            raw_u = gdrive_vid_url.strip()
                            m_gd = _re_gd.search(r"/file/d/([a-zA-Z0-9_-]+)|[?&]id=([a-zA-Z0-9_-]+)", raw_u)
                            dl_u = (
                                f"https://drive.usercontent.google.com/download?id={m_gd.group(1) or m_gd.group(2)}&export=download&confirm=t"
                                if ("drive.google.com" in raw_u and m_gd)
                                else raw_u
                            )
                            try:
                                with st.spinner("Streaming video cleanly to studio disk..."):
                                    with _req_gd.get(dl_u, stream=True, timeout=180) as _r_gd:
                                        _r_gd.raise_for_status()
                                        ctype = (_r_gd.headers.get("Content-Type") or "").lower()
                                        if "text/html" in ctype:
                                            raise RuntimeError("Link returned an HTML page — set Google Drive sharing to 'Anyone with the link'.")
                                        with open(sewn_saved_p, "wb") as _out_gd:
                                            for _chunk in _r_gd.iter_content(chunk_size=1024 * 1024):
                                                if _chunk:
                                                    _out_gd.write(_chunk)
                                st.success(f"✅ Imported ({_safe_file_size(sewn_saved_p) / (1024 * 1024):.1f} MB)!")
                                st.rerun()
                            except Exception as _gd_exc:
                                st.error(f"Could not import link: {_gd_exc}")
                with fv_r1c2:
                    short_up_ver_key = f"short9_up_ver_{pid}"
                    short_up_ver = int(st.session_state.get(short_up_ver_key, 0))
                    up_short_9_vids = st.file_uploader(
                        "📱 2. Optional: Native 9:16 Flow Short Clip(s) (1–2 clips):",
                        type=["mp4", "mov", "mkv", "webm"],
                        accept_multiple_files=True,
                        help="Optional! Upload 1 stitched 9:16 Short or 2 raw 8s 9:16 Flow clips for zero side-cropping. Leave blank to auto-cut from 16:9.",
                        key=f"up_flow_short9_{pid}_v{short_up_ver}",
                    )
                    if up_short_9_vids:
                        import gc as _gc_s9
                        import shutil as _shutil_s9

                        for old_s9 in flow_custom_dir.glob("flow_short_9x16_*.mp4"):
                            old_s9.unlink(missing_ok=True)
                        for idx_s9, uf_s9 in enumerate(sorted(up_short_9_vids, key=lambda f: f.name.lower())[:3], start=1):
                            dst_s9 = flow_custom_dir / f"flow_short_9x16_{idx_s9:02d}.mp4"
                            uf_s9.seek(0)
                            with open(dst_s9, "wb") as _sf:
                                _shutil_s9.copyfileobj(uf_s9, _sf, length=2 * 1024 * 1024)
                        st.session_state[short_up_ver_key] = short_up_ver + 1
                        _gc_s9.collect()
                        st.rerun()
                    if saved_custom_shorts:
                        tot_s9_mb = sum(_safe_file_size(p) for p in saved_custom_shorts) / (1024 * 1024)
                        st.success(f"✅ {len(saved_custom_shorts)} native 9:16 Short clip(s) saved ({tot_s9_mb:.1f} MB)")
                    else:
                        st.caption("Leave blank to auto-build the 10–20s vertical Hook Short from your 16:9 video.")

                fv_r2c1, fv_r2c2 = st.columns(2)
                with fv_r2c1:
                    up_flow_t16 = st.file_uploader(
                        "🖼️ 3. Flow 16:9 Long Thumbnail (.png/.jpg):",
                        type=["png", "jpg", "jpeg", "webp"],
                        key=f"up_flow_t16_{pid}",
                    )
                    if up_flow_t16 is not None:
                        t16_saved_p.write_bytes(up_flow_t16.getvalue())
                        has_t16_ready = True
                    if has_t16_ready:
                        st.image(str(t16_saved_p), caption="16:9 Long Thumbnail", use_container_width=True)
                with fv_r2c2:
                    up_flow_t9 = st.file_uploader(
                        "🖼️ 4. Flow 9:16 Shorts Thumbnail (.png/.jpg):",
                        type=["png", "jpg", "jpeg", "webp"],
                        key=f"up_flow_t9_{pid}",
                    )
                    if up_flow_t9 is not None:
                        t9_saved_p.write_bytes(up_flow_t9.getvalue())
                        has_t9_ready = True
                    if has_t9_ready:
                        st.image(str(t9_saved_p), caption="9:16 Shorts Thumbnail", use_container_width=True)

                st.caption("🎙️ **Voice:** `gemini-3.8-flash-tts` (Locked) · 🎼 **BGM:** Permanent Cached Channel Lyria Theme")
                if has_sewn_ready:
                    is_flow_zc = True
                    enrich_lbl = "✨ Enrich Sewn Flow Video with Gemini 3.8 Voice, Cached Channel BGM, Captions & Short"
                    enrich_btn = st.button(
                        enrich_lbl,
                        type="primary",
                        use_container_width=True,
                        disabled=any_busy,
                        key=f"btn_enrich_sewn_{pid}",
                    )
                    if enrich_btn:
                        st.session_state["agent3_output"] = None
                        try:
                            launched = worker.submit_task(
                                task_key=render_task_key,
                                project_id=pid,
                                job_type="master_render",
                                label=f"Enrich Flow Video: {a1.topic[:32]}",
                                fn=run_agent3_with_global_localization,
                                kwargs={
                                    "project_id": pid,
                                    "agent1": a1,
                                    "agent2": a2,
                                    "render_quality": "zero_cost_studio",
                                    "force_ai_cinema": True,
                                    "cinema_preset": cinema_preset_s3,
                                    "bgm_preset": selected_bgm_preset_s3,
                                    "custom_bgm_path": custom_bgm_file_path,
                                    "bgm_duck_db": selected_bgm_duck_db,
                                    "enable_foley_sfx": enable_foley_sfx,
                                    "burn_subtitles": bool(burn_subtitles_s3),
                                    "reuse_existing_clips": False,
                                    "include_avatar_in_thumbnail": include_avatar_thumb,
                                    "avatar_thumbnail_mode": avatar_thumb_mode,
                                    "include_avatar_in_video": include_avatar_video,
                                    "creator_side": creator_side,
                                    "prefer_fast_local_tts": False,
                                    "tts_engine_preference": "gemini_tts",
                                    "use_lyria_bgm": True,
                                    "use_ai_thumbnail": True,
                                    "flow_mcp_url": mcp_url_s3,
                                    "nano_banana_tier": "highest",
                                    "cost_limit_usd": active_daily_limit,
                                    "sewn_master_video_path": str(sewn_saved_p),
                                    "custom_short_video_paths": [str(p) for p in saved_custom_shorts] if saved_custom_shorts else None,
                                    "custom_thumbnail_16x9_path": str(t16_saved_p) if has_t16_ready else None,
                                    "custom_thumbnail_9x16_path": str(t9_saved_p) if has_t9_ready else None,
                                    "series_lead_portrait_path": series_lead_portrait_s3,
                                    "series_cast_portraits": series_cast_portraits_s3,
                                    "parallel_workers": int(selected_parallel_workers_s3),
                                    "extra_shorts_count": int(selected_extra_shorts_s3),
                                    "extra_short_duration_sec": float(selected_extra_short_dur_s3),
                                    "extra_shorts_framing": selected_extra_short_framing_s3,
                                    "config": cfg,
                                    "db": db,
                                },
                                estimated_cost_usd=0.0 if is_flow_zc else (0.18 if has_t16_ready else 0.22),
                                cost_limit_usd=active_daily_limit,
                            )
                            if launched:
                                st.session_state["render_task_key"] = render_task_key
                                st.toast("Enriching your Google Flow master video!", icon="✨")
                                st.rerun()
                        except BudgetLimitExceededError as b_err:
                            st.error(f"🛑 {b_err}")

        # ==============================================================
        # SECTION 4: ☁️ GOOGLE CLOUD (VERTEX AI)
        # ==============================================================
        with tab_cloud:
            cached_vis_count = (
                len([fp for fp in proj_clips_dir.glob("scene_*_vis.mp4") if _safe_file_size(fp) > 16384])
                if proj_clips_dir.exists()
                else 0
            )
            approved_kf_indices: set = set()
            placeholder_kf_indices: set = set()
            if proj_clips_dir.exists():
                for sc_chk in a2.scenes:
                    if sc_chk.asset_mode == "custom_upload" and bool((sc_chk.custom_asset_path or "").strip()):
                        continue
                    kfp = proj_clips_dir / f"scene_{sc_chk.scene_index:03d}_keyframe.png"
                    if _safe_file_size(kfp) > 16384:
                        if is_python_fallback_plate(kfp):
                            placeholder_kf_indices.add(sc_chk.scene_index)
                        else:
                            approved_kf_indices.add(sc_chk.scene_index)

            # 🛡️ HARD DAILY BUDGET THROTTLE BAR (Prevents Surprise Cloud Bills!)
            cur_limit_usd = worker.get_daily_cost_limit_usd()
            budget_stat = worker.get_daily_budget_status()
            with st.container(border=True):
                bg_c1, bg_c2 = st.columns([2.1, 0.9])
                with bg_c1:
                    spent_inr = int(round(budget_stat["spent_usd"] * 85.5))
                    limit_inr = int(round(budget_stat["limit_usd"] * 85.5))
                    if budget_stat["is_exceeded"]:
                        st.error(
                            f"🛑 **Daily Budget Limit Reached:** `${budget_stat['spent_usd']:.2f}` / `${budget_stat['limit_usd']:.2f}` "
                            f"(≈ ₹{spent_inr:,} / ₹{limit_inr:,}) — paid generation is paused automatically."
                        )
                    else:
                        st.markdown(
                            f"🛡️ **Daily Budget Guard:** `${budget_stat['spent_usd']:.2f}` / `${budget_stat['limit_usd']:.2f}` used today "
                            f"(≈ ₹{spent_inr:,} / ₹{limit_inr:,}) · Auto-pauses if daily cap is crossed"
                        )
                    st.progress(min(1.0, budget_stat["pct_used"] / 100.0))
                with bg_c2:
                    new_daily_limit = st.number_input(
                        "Daily Cap ($ USD):",
                        min_value=1.0,
                        max_value=200.0,
                        value=float(cur_limit_usd),
                        step=1.0,
                        help="Hard daily spend cap enforced before every paid AI image or video API call.",
                        key="daily_budget_limit_in",
                    )
                    if abs(float(new_daily_limit) - float(cur_limit_usd)) > 0.01:
                        worker.set_daily_cost_limit_usd(float(new_daily_limit))
                        st.rerun()

            active_daily_limit = float(new_daily_limit)

            with st.container(border=True):
                st.markdown("#### ☁️ Vertex AI Engine Settings")
                vc_1, vc_2 = st.columns([1.4, 1.0])
                with vc_1:
                    quality_label = st.selectbox(
                        "🎞️ Video Quality:",
                        options=[
                            "⚡ Hybrid Cinema (Recommended — ~70% Lower Cost)",
                            "🖼️ Fast AI Visuals (Ultra Budget — ~90% Lower Cost)",
                            "🎬 Full Motion Cinema (All AI Video — Premium)",
                            "📝 Quick Draft Preview (Free Offline Test)",
                        ],
                        index=0,
                        key="render_quality_sel",
                    )
                    quality_map = {
                        "⚡ Hybrid Cinema (Recommended — ~70% Lower Cost)": "hybrid_cinema",
                        "🖼️ Fast AI Visuals (Ultra Budget — ~90% Lower Cost)": "ai_keyframes_kenburns",
                        "🎬 Full Motion Cinema (All AI Video — Premium)": "full_omni_video",
                        "📝 Quick Draft Preview (Free Offline Test)": "fast_studio_preview",
                    }
                    render_quality = quality_map[quality_label]
                with vc_2:
                    st.markdown("<div style='height:26px'></div>", unsafe_allow_html=True)
                    force_ai_cinema = st.checkbox(
                        "🎬 Full Cinema Visuals on All Scenes",
                        value=True,
                        key="opt_force_ai_cinema",
                    )
                    fast_tts = st.checkbox(
                        "⚡ Quick Voice Mode (Faster Draft)",
                        value=False,
                        key="render_fast_tts",
                    )

            # Resolve per-scene I2V animation selection
            ai_scenes_s3 = [
                s for s in a2.scenes
                if not (s.asset_mode == "custom_upload" and bool((s.custom_asset_path or "").strip()))
            ]
            default_hero_ids = select_hybrid_hero_scene_indices(a2.scenes)
            anim_state_key = f"i2v_anim_mode_{pid}"
            if st.session_state.get(anim_state_key) != render_quality:
                st.session_state[anim_state_key] = render_quality
                for sc_i in a2.scenes:
                    if render_quality == "hybrid_cinema":
                        st.session_state[f"i2v_chk_{pid}_{sc_i.scene_index}"] = (sc_i.scene_index in default_hero_ids)
                    elif render_quality == "full_omni_video":
                        st.session_state[f"i2v_chk_{pid}_{sc_i.scene_index}"] = True
                    else:
                        st.session_state[f"i2v_chk_{pid}_{sc_i.scene_index}"] = False

            selected_i2v_ids: set = {
                s.scene_index
                for s in ai_scenes_s3
                if st.session_state.get(f"i2v_chk_{pid}_{s.scene_index}", s.scene_index in default_hero_ids)
            }

            # STAGE A: HUMAN-IN-THE-LOOP 2D FRAME PREVIEW & APPROVAL GATE (I2V)
            needs_ai_gate = (len(ai_scenes_s3) > 0 and render_quality != "fast_studio_preview")
            frames_approved = not needs_ai_gate
            if needs_ai_gate:
                preview_est = estimate_render_cost_usd(
                    a2.scenes,
                    render_quality,
                    cached_scene_count=0,
                    use_fast_tts=fast_tts,
                    approved_keyframe_indices=approved_kf_indices,
                    animate_scene_indices=selected_i2v_ids,
                )
                prev_usd = preview_est["preview_frames_usd"]
                prev_inr = int(round(prev_usd * 85.5))
                missing_preview_cnt = sum(1 for s in ai_scenes_s3 if s.scene_index not in approved_kf_indices)
                with st.container(border=True):
                    st.markdown("#### 🖼️ Step 1: Preview & Approve 2D Scene Frames First (Image-to-Video Gate)")
                    st.caption(
                        "Verify every scene's face, anatomy, and zero-camera accuracy as cheap 2D frames (~₹4/frame) "
                        "BEFORE animating video clips — fix any single scene for ₹4 instead of wasting ₹560 on retries!"
                    )
                    fp_c1, fp_c2 = st.columns([1.8, 1.0])
                    with fp_c1:
                        gen_frames_lbl = (
                            f"🖼️ Generate {missing_preview_cnt} Missing Preview Frames (~${prev_usd:.2f} / ≈ ₹{prev_inr:,})"
                            if missing_preview_cnt > 0
                            else f"✅ All {len(approved_kf_indices)}/{len(ai_scenes_s3)} Scene Frames Ready for Review"
                        )
                        run_frame_preview = st.button(
                            gen_frames_lbl,
                            type="primary" if missing_preview_cnt > 0 else "secondary",
                            use_container_width=True,
                            disabled=any_busy or (missing_preview_cnt == 0),
                            key=f"btn_gen_preview_frames_{pid}",
                        )
                    with fp_c2:
                        regen_all_frames = st.button(
                            "🔄 Regenerate All Frames",
                            use_container_width=True,
                            disabled=any_busy or (len(approved_kf_indices) == 0),
                            key=f"btn_regen_all_frames_{pid}",
                        )

                    if run_frame_preview or regen_all_frames:
                        try:
                            launched_fp = worker.submit_task(
                                task_key=frames_task_key,
                                project_id=pid,
                                job_type="frame_preview",
                                label=f"Preview Frames: {a1.topic[:28]}",
                                fn=run_agent3_keyframe_preview_batch,
                                kwargs={
                                    "project_id": pid,
                                    "agent1": a1,
                                    "agent2": a2,
                                    "cinema_preset": cinema_preset_s3,
                                    "regenerate_existing": bool(regen_all_frames),
                                    "cost_limit_usd": active_daily_limit,
                                    "series_lead_portrait_path": series_lead_portrait_s3,
                                    "series_cast_portraits": series_cast_portraits_s3,
                                    "config": cfg,
                                    "db": db,
                                },
                                estimated_cost_usd=max(0.05, prev_usd),
                                cost_limit_usd=active_daily_limit,
                            )
                            if launched_fp:
                                st.toast("Generating 2D preview frames...", icon="🖼️")
                                st.rerun()
                        except BudgetLimitExceededError as b_err:
                            st.error(f"🛑 {b_err}")

                    fp_jobs = db.get_project_jobs(pid, job_type="frame_preview")
                    if is_previewing_frames or (fp_jobs and fp_jobs[-1].get("status") == "failed"):
                        latest_fp = fp_jobs[-1] if fp_jobs else {"progress_pct": 5, "message": "Preparing preview frames..."}
                        st.progress(latest_fp["progress_pct"] / 100.0)
                        st.caption(f"🖼️ {latest_fp.get('message', '')}")
                        fp_err = worker.get_task_error(frames_task_key)
                        if fp_err:
                            st.error(f"Frame preview paused: {fp_err}")
                        if is_previewing_frames:
                            time.sleep(2.0)
                            st.rerun()

                    if placeholder_kf_indices:
                        bad_str = ", ".join(f"S{i:02d}" for i in sorted(placeholder_kf_indices))
                        st.error(
                            f"⚠️ **Placeholder/code-plate frames detected on {len(placeholder_kf_indices)} scene(s): `{bad_str}`.** "
                            "Click **Generate Missing Preview Frames** above to replace them with real AI visuals before rendering!"
                        )

                    if approved_kf_indices or placeholder_kf_indices:
                        st.markdown(f"**🔍 Visual Inspection Gallery ({len(approved_kf_indices)}/{len(ai_scenes_s3)} real AI frames ready):**")
                        per_gallery_page = 9
                        g_pages = max(1, (len(ai_scenes_s3) + per_gallery_page - 1) // per_gallery_page)
                        gal_page = (
                            st.number_input(
                                f"Gallery Page (9 frames/page, {g_pages} pages):",
                                min_value=1,
                                max_value=g_pages,
                                value=1,
                                step=1,
                                key=f"gal_page_{pid}",
                            )
                            if g_pages > 1
                            else 1
                        )
                        g_start = (int(gal_page) - 1) * per_gallery_page
                        g_slice = ai_scenes_s3[g_start : g_start + per_gallery_page]
                        for row_i in range(0, len(g_slice), 3):
                            cols_g = st.columns(3)
                            for col_j, sc_g in enumerate(g_slice[row_i : row_i + 3]):
                                with cols_g[col_j]:
                                    kfp_g = proj_clips_dir / f"scene_{sc_g.scene_index:03d}_keyframe.png"
                                    with st.container(border=True):
                                        st.markdown(f"**Scene {sc_g.scene_index:02d}** · {sc_g.chapter_label[:26]}")
                                        if sc_g.scene_index in placeholder_kf_indices:
                                            st.error("⚠️ Placeholder plate — needs AI retry")
                                        elif _safe_file_size(kfp_g) > 16384:
                                            st.image(str(kfp_g), use_container_width=True)
                                        else:
                                            st.info("Not generated yet")
                                        st.checkbox(
                                            "🎬 Animate with I2V (~₹39)",
                                            key=f"i2v_chk_{pid}_{sc_g.scene_index}",
                                            disabled=any_busy,
                                        )
                                        with st.expander("✏️ Edit / Regenerate (~₹4)", expanded=False):
                                            ed_p = st.text_area(
                                                "Scene Prompt:",
                                                value=sc_g.visual_prompt_veo_omni,
                                                height=76,
                                                key=f"i2v_edit_p_{pid}_{sc_g.scene_index}",
                                            )
                                            if st.button(
                                                "🔄 Regenerate This Frame (~₹4)",
                                                use_container_width=True,
                                                disabled=any_busy,
                                                key=f"btn_regen_one_{pid}_{sc_g.scene_index}",
                                            ):
                                                try:
                                                    if ed_p.strip() and ed_p.strip() != sc_g.visual_prompt_veo_omni:
                                                        a2_mod = a2.model_dump()
                                                        for sd in a2_mod["scenes"]:
                                                            if sd["scene_index"] == sc_g.scene_index:
                                                                sd["visual_prompt_veo_omni"] = ed_p.strip()
                                                        st.session_state["agent2_output"] = a2_mod
                                                        db.update_project_stage(pid, agent2_data=a2_mod)
                                                        a2 = Agent2Output.model_validate(a2_mod)
                                                    with st.spinner(f"Regenerating Scene {sc_g.scene_index:02d} frame..."):
                                                        regenerate_single_scene_frame(
                                                            pid,
                                                            a1,
                                                            a2,
                                                            sc_g.scene_index,
                                                            cinema_preset=cinema_preset_s3,
                                                            cost_limit_usd=active_daily_limit,
                                                            config=cfg,
                                                            db=db,
                                                        )
                                                    st.toast(f"Scene {sc_g.scene_index:02d} frame updated!", icon="✅")
                                                    st.rerun()
                                                except BudgetLimitExceededError as b_err:
                                                    st.error(f"🛑 {b_err}")

                        selected_i2v_ids = {
                            s.scene_index
                            for s in ai_scenes_s3
                            if st.session_state.get(f"i2v_chk_{pid}_{s.scene_index}", False)
                        }
                        if missing_preview_cnt > 0:
                            st.warning(
                                f"🛡️ **{missing_preview_cnt} scene(s) still need genuine AI visuals** before Step 2 can unlock "
                                "(no Python placeholder plates allowed in real renders)."
                            )
                            frames_approved = False
                        else:
                            frames_approved = st.checkbox(
                                f"✅ I visually inspected all {len(ai_scenes_s3)} real AI frames above — approve & unlock Step 2 ({len(selected_i2v_ids)} I2V animated + {max(0, len(ai_scenes_s3) - len(selected_i2v_ids))} verified motion visuals)",
                                value=st.session_state.get(f"i2v_approved_{pid}", False),
                                key=f"i2v_approved_{pid}",
                            )
                    else:
                        frames_approved = False

            fresh_est = estimate_render_cost_usd(
                a2.scenes,
                render_quality,
                cached_scene_count=0,
                use_fast_tts=fast_tts,
                approved_keyframe_indices=approved_kf_indices,
                animate_scene_indices=selected_i2v_ids if (needs_ai_gate and approved_kf_indices) else None,
            )
            est_usd = fresh_est["total_usd"]
            est_inr = int(round(est_usd * 85.5))
            full_usd = fresh_est["full_motion_usd"]
            savings_usd = max(0.0, round(full_usd - est_usd, 2))
            custom_cnt = int(fresh_est.get("custom_scenes", 0))
            reused_kf_cnt = int(fresh_est.get("reused_keyframes", 0))
            custom_prefix = f"{custom_cnt} Flow/uploaded clips (₹0 AI video cost) + " if custom_cnt > 0 else ""
            reused_kf_note = f"{reused_kf_cnt} verified frames reused (₹0 extra) + " if reused_kf_cnt > 0 else ""
            char_lock_note = (
                " · 🎭 Same-Face Lock Active"
                if (a1.character_bible or "").strip() and (fresh_est["video_scenes"] + fresh_est["keyframe_scenes"] > 0)
                else (
                    " · 🎭 Auto Same-Face Lock Ready"
                    if render_quality != "fast_studio_preview" and (fresh_est["video_scenes"] + fresh_est["keyframe_scenes"] > 0)
                    else ""
                )
            )
            if custom_cnt >= len(a2.scenes):
                est_detail = f"All {custom_cnt} scenes use your Flow/uploaded clips (₹0 AI video cost) — only voiceover, music, thumbnail & Long+Short assembly"
            elif render_quality == "fast_studio_preview":
                est_detail = "Free offline draft preview (no AI video or image credits used)"
            else:
                est_detail = (
                    f"{custom_prefix}{fresh_est['video_scenes']} I2V animated hero clips + "
                    f"{reused_kf_note}{fresh_est['keyframe_scenes']} new AI visuals + voice, thumbnail & Shorts{char_lock_note}"
                )
            cost_headline = (
                "💰 Step 2 Estimated Credit Cost: Free (₹0)"
                if est_usd <= 0.0
                else f"💰 Step 2 Estimated Credit Cost: ~${est_usd:.2f} (≈ ₹{est_inr:,}) — includes Long + Short"
            )
            save_badge = f'<span class="omni-cost-save">Saves ~${savings_usd:.2f} vs Full Motion</span>' if savings_usd >= 0.50 else ""
            st.markdown(
                f"""
                <div class="omni-cost-card">
                    <div>
                        <div class="omni-cost-main">{cost_headline}</div>
                        <div class="omni-cost-sub">{est_detail}</div>
                    </div>
                    {save_badge}
                </div>
                """,
                unsafe_allow_html=True,
            )

            resume_stitch = False
            if cached_vis_count > 0:
                res_est = estimate_render_cost_usd(a2.scenes, render_quality, cached_scene_count=cached_vis_count, use_fast_tts=fast_tts)
                st.info(
                    f"🎞️ **{cached_vis_count}/{len(a2.scenes)} scene clips are already saved!** "
                    f"Fast Resume reuses them (~${res_est['total_usd']:.2f} estimated cost — no AI video re-render)."
                )
                resume_stitch = st.button(
                    f"⚡ Finish Video from Saved Clips ({cached_vis_count}/{len(a2.scenes)} Ready)",
                    type="primary",
                    use_container_width=True,
                    disabled=any_busy,
                    key="btn_resume_stitch_only",
                )

            btn_r1, btn_r2 = st.columns([2.0, 1.0])
            with btn_r1:
                if is_short_only_s3:
                    step2_lbl = (
                        "📱 Step 2: Animate Approved Frames & Build Vertical Short (9:16)"
                        if (needs_ai_gate and approved_kf_indices)
                        else ("📱 Generate Fresh Vertical Short (9:16)" if cached_vis_count > 0 else "📱 Generate Standalone Vertical Short (9:16)")
                    )
                else:
                    step2_lbl = (
                        "🎬 Step 2: Animate Approved Frames & Build Video + Shorts"
                        if (needs_ai_gate and approved_kf_indices)
                        else ("🎬 Generate Fresh Video & Shorts" if cached_vis_count > 0 else "🎬 Generate Full HD Video & Shorts")
                    )
                start_render = st.button(
                    step2_lbl,
                    type="secondary" if cached_vis_count > 0 else "primary",
                    use_container_width=True,
                    disabled=any_busy or (needs_ai_gate and not frames_approved),
                    help="Preview and approve your 2D frames in Step 1 above first to guarantee zero wasted video credits!" if (needs_ai_gate and not frames_approved) else None,
                    key=f"btn_cloud_render_{pid}",
                )
            with btn_r2:
                regen_thumb = st.button(
                    "🖼️ Regenerate Thumbnail",
                    use_container_width=True,
                    disabled=any_busy,
                    key=f"btn_cloud_regen_thumb_{pid}",
                )

            direct_skip_render = False
            if needs_ai_gate and not frames_approved:
                st.caption("🛡️ **Image-to-Video Safety Gate Active:** Generate & approve your 2D scene frames in Step 1 above to unlock Step 2 animation with zero wasted credits.")
                with st.expander("⚡ Advanced: Direct 1-Click Render (Skip 2D Frame Preview)", expanded=False):
                    direct_skip_render = st.button(
                        "🚀 Render Directly Without Previewing Frames",
                        use_container_width=True,
                        disabled=any_busy,
                        key=f"btn_direct_skip_{pid}",
                    )

            if start_render or direct_skip_render or resume_stitch:
                st.session_state["agent3_output"] = None
                task_est_cost = 0.22 if resume_stitch else est_usd
                try:
                    launched = worker.submit_task(
                        task_key=render_task_key,
                        project_id=pid,
                        job_type="master_render",
                        label=f"{'Resume' if resume_stitch else 'Create'} Video: {a1.topic[:32]}",
                        fn=run_agent3_with_global_localization,
                        kwargs={
                            "project_id": pid,
                            "agent1": a1,
                            "agent2": a2,
                            "render_quality": render_quality,
                            "force_ai_cinema": force_ai_cinema,
                            "cinema_preset": cinema_preset_s3,
                            "bgm_preset": selected_bgm_preset_s3,
                            "custom_bgm_path": custom_bgm_file_path,
                            "bgm_duck_db": selected_bgm_duck_db,
                            "enable_foley_sfx": enable_foley_sfx,
                            "burn_subtitles": bool(burn_subtitles_s3),
                            "enable_channel_intro": bool(enable_channel_intro_s3),
                            "channel_title_override": str(st.session_state.get("omni_channel_title") or ""),
                            "reuse_existing_clips": bool(resume_stitch),
                            "include_avatar_in_thumbnail": include_avatar_thumb,
                            "avatar_thumbnail_mode": avatar_thumb_mode,
                            "include_avatar_in_video": include_avatar_video,
                            "creator_side": creator_side,
                            "prefer_fast_local_tts": fast_tts,
                            "use_ai_thumbnail": True,
                            "animate_scene_indices": selected_i2v_ids if (start_render and approved_kf_indices) else None,
                            "cost_limit_usd": active_daily_limit,
                            "image_animation_style": selected_dg_anim_style if _is_dg_or_comic_s3 else "cinematic_ken_burns_fx",
                            "enable_comic_dialogue_bubbles": False,
                            "series_lead_portrait_path": series_lead_portrait_s3,
                            "series_cast_portraits": series_cast_portraits_s3,
                            "parallel_workers": int(selected_parallel_workers_s3),
                            "extra_shorts_count": int(selected_extra_shorts_s3),
                            "extra_short_duration_sec": float(selected_extra_short_dur_s3),
                            "extra_shorts_framing": selected_extra_short_framing_s3,
                            "config": cfg,
                            "db": db,
                        },
                        estimated_cost_usd=task_est_cost,
                        cost_limit_usd=active_daily_limit,
                    )
                    if launched:
                        st.session_state["render_task_key"] = render_task_key
                        st.toast("Video production started!", icon="🎬")
                        st.rerun()
                except BudgetLimitExceededError as b_err:
                    st.error(f"🛑 {b_err}")

            if regen_thumb:
                a3_existing = st.session_state.get("agent3_output")
                regen_ar = "9:16" if is_short_only_s3 else "16:9"
                if is_short_only_s3:
                    thumb_dest = (
                        Path(a3_existing["thumbnail_9x16_path"])
                        if a3_existing and a3_existing.get("thumbnail_9x16_path")
                        else cfg.projects_dir / f"{pid}_{sanitize_slug(a1.topic)}" / "renders" / "thumbnail_9x16_short.png"
                    )
                else:
                    thumb_dest = (
                        Path(a3_existing["thumbnail_16x9_path"])
                        if a3_existing and a3_existing.get("thumbnail_16x9_path")
                        else cfg.projects_dir / f"{pid}_{sanitize_slug(a1.topic)}" / "renders" / "thumbnail_16x9.png"
                    )
                with st.status(f"🖼️ Designing your new {regen_ar} thumbnail...", expanded=True) as th_st:
                    st.write("🎨 Composing high-contrast artwork & headline...")
                    t_path, _ = generate_high_ctr_thumbnail(
                        thumb_dest,
                        topic=a1.topic,
                        niche=a1.niche,
                        headline=a1.thumbnail_hook_headline,
                        badge_label=a1.thumbnail_badge_label,
                        graphic_concept=a1.thumbnail_graphic_concept,
                        include_creator_avatar=include_avatar_thumb,
                        avatar_mode=avatar_thumb_mode,
                        creator_side=creator_side,
                        config=cfg,
                        use_ai_image_api=True,
                        nano_banana_tier="highest",
                        flow_mcp_url=st.session_state.get("flow_mcp_url", DEFAULT_FLOW_MCP_URL),
                        cinema_preset=cinema_preset_s3,
                        aspect_ratio=regen_ar,
                    )
                    if isinstance(a3_existing, dict):
                        if is_short_only_s3:
                            a3_existing["thumbnail_9x16_path"] = str(t_path)
                        else:
                            a3_existing["thumbnail_16x9_path"] = str(t_path)
                        st.session_state["agent3_output"] = a3_existing
                        db.update_project_stage(pid, agent3_data=a3_existing)
                    th_st.update(label=f"✅ {regen_ar} Thumbnail ready!", state="complete", expanded=False)
                st.image(str(t_path), caption=f"Updated {regen_ar} Thumbnail", width=260 if is_short_only_s3 else None, use_container_width=(not is_short_only_s3))

        # Solid Structured Production Progress Deck
        stage_jobs = db.get_project_jobs(pid, job_type="media_stage")
        if stage_jobs or is_rendering:
            overall_pct = int(sum(j["progress_pct"] for j in stage_jobs) / max(1, len(stage_jobs))) if stage_jobs else 5
            hdr_dot = '<span class="omni-live-dot"></span>' if is_rendering else '<span class="omni-done-dot"></span>'
            hdr_title = "Producing Your Video..." if is_rendering else "Production Progress"
            hdr_badge = (
                f'<span class="omni-badge omni-badge-run">{overall_pct}% Complete</span>'
                if is_rendering
                else f'<span class="omni-badge omni-badge-done">{overall_pct}% Ready</span>'
            )

            rows_html: List[str] = []
            for j in stage_jobs:
                st_val = j.get("status", "queued")
                if st_val == "completed":
                    row_cls = "omni-stage-row omni-stage-row-done"
                    pill = '<span class="omni-badge omni-badge-done">Done</span>'
                elif st_val == "failed":
                    row_cls = "omni-stage-row"
                    pill = '<span class="omni-badge omni-badge-err">Error</span>'
                elif st_val == "running":
                    row_cls = "omni-stage-row omni-stage-row-active"
                    pill = f'<span class="omni-badge omni-badge-run">{j["progress_pct"]}%</span>'
                else:
                    row_cls = "omni-stage-row"
                    pill = '<span class="omni-badge omni-badge-wait">Queued</span>'
                detail_txt = j.get("message") or ""
                rows_html.append(
                    f'<div class="{row_cls}">'
                    f'<span class="omni-stage-name">{j["label"]}</span>'
                    f'<span class="omni-stage-detail"><span>{detail_txt}</span>{pill}</span>'
                    f'</div>'
                )

            st.markdown(
                f"""
                <div class="omni-process-deck">
                    <div class="omni-process-hdr">
                        <span class="omni-process-title">{hdr_dot} {hdr_title}</span>
                        {hdr_badge}
                    </div>
                    {''.join(rows_html)}
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.progress(overall_pct / 100.0)

            err_msg = worker.get_task_error(render_task_key)
            if err_msg:
                st.error(f"Production paused due to an error: {err_msg}")

            if is_rendering:
                st.caption("Working in the background — updating live every 2 seconds...")
                time.sleep(2.0)
                st.rerun()

        # Preview Rendered Deliverables
        a3_data = st.session_state.get("agent3_output")
        if a3_data and not is_rendering:
            a3 = Agent3Output.model_validate(a3_data)
            is_short_only_res = is_short_only_s3 or getattr(a3, "video_format", "long_and_short") == "short_only"
            if is_short_only_res:
                st.success(
                    f"✅ **Your Vertical Short is Ready!** `9:16` (`{format_timestamp(a3.shorts_duration_sec)}`) · "
                    f"{a3.scene_count_rendered} scenes"
                )
                p_c1, p_c2 = st.columns([1.05, 1.0])
                with p_c1:
                    st.markdown("#### 📱 Vertical Short Video (9:16)")
                    if a3.video_9x16_shorts_path and Path(a3.video_9x16_shorts_path).exists():
                        st.video(a3.video_9x16_shorts_path)
                        st.download_button(
                            "⬇️ Download Vertical Short (.mp4)",
                            data=lambda p=a3.video_9x16_shorts_path: Path(p).read_bytes(),
                            file_name=Path(a3.video_9x16_shorts_path).name,
                            mime="video/mp4",
                            use_container_width=True,
                            key=f"dl_9x16_{pid}",
                        )
                with p_c2:
                    st.markdown("#### 🖼️ Shorts Cover Thumbnail")
                    cover_show_p = (
                        a3.thumbnail_9x16_path
                        if (a3.thumbnail_9x16_path and Path(a3.thumbnail_9x16_path).exists())
                        else a3.thumbnail_16x9_path
                    )
                    if cover_show_p and Path(cover_show_p).exists():
                        st.image(cover_show_p, width=260)
                        st.download_button(
                            "⬇️ Download Shorts Cover (.png)",
                            data=lambda p=cover_show_p: Path(p).read_bytes(),
                            file_name=Path(cover_show_p).name,
                            mime="image/png",
                            use_container_width=True,
                            key=f"dl_thumb_{pid}",
                        )
                    t9_short_only_dest = (
                        Path(a3.thumbnail_9x16_path)
                        if a3.thumbnail_9x16_path
                        else Path(a3.project_dir) / "renders" / "thumbnail_9x16_short.png"
                    )
                    _render_thumbnail_regenerator_box(
                        pid=pid,
                        a1=a1,
                        thumb_dest=t9_short_only_dest,
                        cfg=cfg,
                        key_prefix="s3_fin_9x16_",
                        include_avatar_default=include_avatar_thumb,
                        avatar_mode_default=avatar_thumb_mode,
                        creator_side_default=creator_side,
                        aspect_ratio="9:16",
                    )
            else:
                st.success(
                    f"✅ **Your Video is Ready!** Full HD (`{format_timestamp(a3.final_duration_sec)}`) · "
                    f"Shorts (`{format_timestamp(a3.shorts_duration_sec)}`) · {a3.scene_count_rendered} scenes"
                )

                p_c1, p_c2 = st.columns([1.15, 1.0])
                with p_c1:
                    st.markdown("#### 📺 Full HD Video (16:9)")
                    if a3.video_16x9_path and Path(a3.video_16x9_path).exists():
                        st.video(a3.video_16x9_path)
                        st.download_button(
                            "⬇️ Download Full HD Video (.mp4)",
                            data=lambda p=a3.video_16x9_path: Path(p).read_bytes(),
                            file_name=Path(a3.video_16x9_path).name,
                            mime="video/mp4",
                            use_container_width=True,
                            key=f"dl_16x9_{pid}",
                        )
                with p_c2:
                    st.markdown("#### 🖼️ Video Thumbnail")
                    if a3.thumbnail_16x9_path and Path(a3.thumbnail_16x9_path).exists():
                        st.image(a3.thumbnail_16x9_path, use_container_width=True)
                        st.download_button(
                            "⬇️ Download Thumbnail (.png)",
                            data=lambda p=a3.thumbnail_16x9_path: Path(p).read_bytes(),
                            file_name="thumbnail_16x9.png",
                            mime="image/png",
                            use_container_width=True,
                            key=f"dl_thumb_{pid}",
                        )
                    _render_thumbnail_regenerator_box(
                        pid=pid,
                        a1=a1,
                        thumb_dest=Path(a3.thumbnail_16x9_path),
                        cfg=cfg,
                        key_prefix="s3_fin_",
                        include_avatar_default=include_avatar_thumb,
                        avatar_mode_default=avatar_thumb_mode,
                        creator_side_default=creator_side,
                        aspect_ratio="16:9",
                    )

                # Resolve any Extra Highlight Shorts extracted alongside the Hook Short
                extra_sh_dir_s3 = Path(a3.project_dir) / "renders" / "openshorts"
                extra_sh_items_s3: List[Dict[str, Any]] = [
                    x for x in (getattr(a3, "extra_shorts", None) or [])
                    if isinstance(x, dict) and _safe_file_size(x.get("path")) > 16384
                ]
                if not extra_sh_items_s3 and (extra_sh_dir_s3 / "openshorts_manifest.json").exists():
                    try:
                        _m_raw = json.loads((extra_sh_dir_s3 / "openshorts_manifest.json").read_text(encoding="utf-8"))
                        if isinstance(_m_raw, list):
                            extra_sh_items_s3 = [
                                x for x in _m_raw if isinstance(x, dict) and _safe_file_size(x.get("path")) > 16384
                            ]
                    except Exception:
                        pass

                sh_exp_lbl = (
                    f"📱 Vertical Shorts (1 Hook Short + {len(extra_sh_items_s3)} Extra Extracted Shorts) & Video Chapters"
                    if extra_sh_items_s3
                    else "📱 Vertical Short (9:16), Extra Shorts Extractor & Video Chapters"
                )
                with st.expander(sh_exp_lbl, expanded=bool(extra_sh_items_s3)):
                    sh_c1, sh_c2 = st.columns([1.0, 1.2])
                    with sh_c1:
                        st.markdown(f"**🎯 Primary Hook Short ({a3.shorts_duration_sec:.1f}s)**")
                        if a3.video_9x16_shorts_path and Path(a3.video_9x16_shorts_path).exists():
                            st.video(a3.video_9x16_shorts_path)
                            st.download_button(
                                "⬇️ Download Primary Hook Short (.mp4)",
                                data=lambda p=a3.video_9x16_shorts_path: Path(p).read_bytes(),
                                file_name=Path(a3.video_9x16_shorts_path).name,
                                mime="video/mp4",
                                use_container_width=True,
                                key=f"dl_9x16_{pid}",
                            )
                    with sh_c2:
                        st.markdown("**Video Chapters:**")
                        st.code(a3.exact_chapters_text, language="text")
                        t9_exp_dest = (
                            Path(a3.thumbnail_9x16_path)
                            if a3.thumbnail_9x16_path
                            else Path(a3.project_dir) / "renders" / "thumbnail_9x16_short.png"
                        )
                        if t9_exp_dest.exists():
                            st.markdown("**📱 Native 9:16 Shorts Cover Thumbnail (1080×1920):**")
                            st.image(str(t9_exp_dest), width=220)
                            st.download_button(
                                "⬇️ Download 9:16 Shorts Cover (.png)",
                                data=lambda p=str(t9_exp_dest): Path(p).read_bytes(),
                                file_name="thumbnail_9x16_short.png",
                                mime="image/png",
                                use_container_width=True,
                                key=f"dl_thumb_9x16_{pid}",
                            )
                        _render_thumbnail_regenerator_box(
                            pid=pid,
                            a1=a1,
                            thumb_dest=t9_exp_dest,
                            cfg=cfg,
                            key_prefix="s3_short9x16_",
                            include_avatar_default=include_avatar_thumb,
                            avatar_mode_default=avatar_thumb_mode,
                            creator_side_default=creator_side,
                            aspect_ratio="9:16",
                        )
                        char_anchor_img = Path(a3.project_dir) / "renders" / "character_anchor.png"
                        if char_anchor_img.exists():
                            st.markdown("**🎭 Locked Character Reference Face:**")
                            st.image(str(char_anchor_img), width=220)

                    # Instant parallel extraction of N extra Shorts from the already-rendered 16:9 video!
                    if a3.video_16x9_path and Path(a3.video_16x9_path).exists():
                        st.divider()
                        st.markdown("**✂️ Detail Shorts Extracted from Main Video (Default: 2 Detail Shorts + 1 Hook Short = 3 Shorts):**")
                        ex_c1, ex_c2, ex_c3, ex_c4 = st.columns([0.9, 0.8, 1.3, 1.4])
                        with ex_c1:
                            ex_now_cnt = int(
                                st.number_input(
                                    "# Detail Shorts:",
                                    min_value=1,
                                    max_value=10,
                                    value=max(1, len(extra_sh_items_s3) or int(selected_extra_shorts_s3) or 2),
                                    step=1,
                                    key=f"s3_exnow_cnt_{pid}",
                                )
                            )
                        with ex_c2:
                            ex_now_dur = int(
                                st.selectbox(
                                    "Duration:",
                                    options=[25, 35, 45, 55],
                                    index=1,
                                    format_func=lambda s: f"{s}s",
                                    key=f"s3_exnow_dur_{pid}",
                                )
                            )
                        with ex_c3:
                            ex_now_fr = str(
                                st.selectbox(
                                    "Framing:",
                                    options=["blur_pillar", "center_crop"],
                                    index=0 if is_tutorial_s3 else 1,
                                    format_func=lambda m: "📐 Full 16:9 Diagram on 9:16" if m == "blur_pillar" else "🎬 9:16 Center Crop",
                                    key=f"s3_exnow_fr_{pid}",
                                )
                            )
                        with ex_c4:
                            st.markdown("<div style='height:26px'></div>", unsafe_allow_html=True)
                            if st.button(
                                f"⚡ Extract {ex_now_cnt} Detail Short(s) Now ($0)",
                                use_container_width=True,
                                disabled=any_busy,
                                key=f"s3_btn_exnow_{pid}",
                            ):
                                with st.spinner(f"Extracting {ex_now_cnt} distinct Detail Short(s) in parallel..."):
                                    extra_sh_dir_s3.mkdir(parents=True, exist_ok=True)
                                    for _old_s in extra_sh_dir_s3.glob("openshort_*.mp4"):
                                        _old_s.unlink(missing_ok=True)
                                    _skip_open_now = min(18.0, a3.final_duration_sec * 0.12) if a3.final_duration_sec > 48.0 else 0.0
                                    new_ex = extract_viral_shorts_from_long_video(
                                        Path(a3.video_16x9_path),
                                        extra_sh_dir_s3,
                                        agent2=a2,
                                        num_shorts=ex_now_cnt,
                                        clip_duration_sec=float(ex_now_dur),
                                        framing_mode=ex_now_fr,
                                        burn_captions=(not bool(burn_subtitles_s3)),
                                        fps=cfg.fps,
                                        skip_opening_sec=_skip_open_now,
                                        max_workers=min(3, int(selected_parallel_workers_s3)),
                                        topic_title=(a1.selected_title or a1.topic),
                                    )
                                    a3_upd_d = a3.model_dump()
                                    a3_upd_d["extra_shorts"] = new_ex
                                    st.session_state["agent3_output"] = a3_upd_d
                                    st.session_state[f"openshorts_res_{pid}"] = new_ex
                                    db.update_project_stage(pid, agent3_data=a3_upd_d)
                                st.success(f"✅ Extracted {len(new_ex)} extra highlight Short(s) — ready to download below or publish in Step 4!")
                                st.rerun()

                    if extra_sh_items_s3:
                        ex_cols = st.columns(min(3, len(extra_sh_items_s3)))
                        for idx_ex, ex_item in enumerate(extra_sh_items_s3):
                            ex_p = Path(str(ex_item.get("path") or ""))
                            if _safe_file_size(ex_p) <= 16384:
                                continue
                            with ex_cols[idx_ex % len(ex_cols)]:
                                st.markdown(
                                    f"**{ex_item.get('title', f'Extra Short #{idx_ex + 1}')}** "
                                    f"({float(ex_item.get('duration_sec') or 0):.0f}s · starts @ {format_timestamp(float(ex_item.get('start_sec') or 0))})"
                                )
                                st.video(str(ex_p))
                                st.download_button(
                                    f"⬇️ Download Extra Short #{idx_ex + 1}",
                                    data=lambda fp=str(ex_p): Path(fp).read_bytes(),
                                    file_name=ex_p.name,
                                    mime="video/mp4",
                                    use_container_width=True,
                                    key=f"s3_dl_exsh_{pid}_{idx_ex}",
                                )

            st.markdown("")
            if st.button("Continue to Publish ➡️", type="primary", use_container_width=True):
                st.session_state["omni_step"] = 4
                db.update_project_stage(pid, current_step=4)
                st.rerun()


# ==============================================================================
# STEP 4 — PUBLISH TO YOUTUBE
# ==============================================================================
elif step == 4:
    st.markdown(
        '<div class="omni-eyebrow"><span class="omni-eyebrow-dot"></span>PUBLISH EVERYWHERE · STEP 04</div>'
        '<h2 class="omni-section-h2">Direct YouTube Publishing<span class="accent-dot">.</span></h2>'
        '<div class="omni-section-sub">Upload your finished 16:9 master &amp; 9:16 Hook Short directly with SEO metadata, chapters, and high-CTR thumbnails.</div>',
        unsafe_allow_html=True,
    )
    a1_data = st.session_state.get("agent1_output")
    a3_data = st.session_state.get("agent3_output")
    pid = st.session_state.get("omni_project_id")

    if not a1_data or not a3_data or not pid:
        st.info("Finish generating your video in Video Studio first to publish to YouTube.")
    else:
        a1 = Agent1Output.model_validate(a1_data)
        a3 = Agent3Output.model_validate(a3_data)
        long_pub_task_key = f"publish_long_{pid}"
        short_pub_task_key = f"publish_short_{pid}"

        fresh_proj = db.get_project(pid)
        st.session_state["agent4_output"] = (fresh_proj or {}).get("agent4_data")

        # Resolve latest published Long Video & Short Video cleanly (using live YouTube Short detection so a Short NEVER appears in Step 1!)
        pub_logs = db.get_publish_records(project_id=pid, limit=12)

        def _rec_is_short(rec: Dict[str, Any]) -> bool:
            st_l = str(rec.get("status") or "").lower()
            wu_l = str(rec.get("watch_url") or "").lower()
            ti_l = str(rec.get("title") or "").lower()
            if "short" in st_l or "/shorts/" in wu_l or "#shorts" in ti_l:
                return True
            if "full video" in st_l:
                return False
            vid_chk = str(rec.get("video_id") or "").strip()
            return is_youtube_short_video(vid_chk) if vid_chk else False

        long_pub_rec = next((r for r in pub_logs if r.get("video_id") and not _rec_is_short(r)), None)
        short_pub_rec = next((r for r in pub_logs if r.get("video_id") and _rec_is_short(r)), None)

        resolved_long_vid = ""
        resolved_long_url = ""
        resolved_long_studio = ""
        resolved_short_vid = ""
        resolved_short_url = ""
        resolved_short_studio = ""

        if long_pub_rec and long_pub_rec.get("video_id"):
            resolved_long_vid = str(long_pub_rec["video_id"]).strip()
            resolved_long_url = f"https://www.youtube.com/watch?v={resolved_long_vid}"
            resolved_long_studio = long_pub_rec.get("studio_url") or f"https://studio.youtube.com/video/{resolved_long_vid}/edit"

        if short_pub_rec and short_pub_rec.get("video_id"):
            resolved_short_vid = str(short_pub_rec["video_id"]).strip()
            resolved_short_url = f"https://www.youtube.com/shorts/{resolved_short_vid}"
            resolved_short_studio = short_pub_rec.get("studio_url") or f"https://studio.youtube.com/video/{resolved_short_vid}/edit"

        # Legacy project record fallback (`projects.youtube_video_id`): verify accurately whether it's Long or Short!
        proj_yt_vid = str((fresh_proj or {}).get("youtube_video_id") or "").strip()
        if proj_yt_vid:
            if is_youtube_short_video(proj_yt_vid):
                if not resolved_short_vid:
                    resolved_short_vid = proj_yt_vid
                    resolved_short_url = f"https://www.youtube.com/shorts/{proj_yt_vid}"
                    resolved_short_studio = f"https://studio.youtube.com/video/{proj_yt_vid}/edit"
            else:
                if not resolved_long_vid:
                    resolved_long_vid = proj_yt_vid
                    resolved_long_url = f"https://www.youtube.com/watch?v={proj_yt_vid}"
                    resolved_long_studio = f"https://studio.youtube.com/video/{proj_yt_vid}/edit"

        connected_chs_s4 = list_connected_youtube_channels(cfg, db)
        # Always prioritize THIS project's own saved channel (never leak the previous project's channel!)
        proj_ch_id_s4 = str((fresh_proj or {}).get("target_channel_id") or "").strip()
        proj_ch_title_s4 = str((fresh_proj or {}).get("target_channel_title") or "").strip()
        proj_bp_s4 = match_blueprint_for_channel(proj_ch_id_s4, proj_ch_title_s4) or {}
        proj_bp_key_s4 = str(proj_bp_s4.get("blueprint_key") or "").strip().lower()
        active_ch_id_s4 = proj_ch_id_s4 or st.session_state.get("omni_channel_id", "")
        with st.container(border=True):
            if connected_chs_s4:
                ch_opts_s4: Dict[str, Dict[str, Any]] = {}
                default_s4_idx: Optional[int] = None
                for ci, ch in enumerate(connected_chs_s4):
                    cid = str(ch.get("channel_id") or "").strip()
                    ctitle = str(ch.get("channel_title") or "").strip()
                    base_lbl = _format_channel_label(ch, with_icon=True)
                    lbl = base_lbl
                    n_dup = 2
                    while lbl in ch_opts_s4:
                        lbl = f"{base_lbl} #{n_dup}"
                        n_dup += 1
                    ch_opts_s4[lbl] = ch
                    if proj_ch_id_s4 and cid == proj_ch_id_s4:
                        default_s4_idx = ci
                # Fallback 1: match blueprint alias (e.g. studio_core_arc -> THE CORE ARC) or channel title
                if default_s4_idx is None:
                    for ci, ch in enumerate(connected_chs_s4):
                        cid = str(ch.get("channel_id") or "").strip()
                        ctitle = str(ch.get("channel_title") or "").strip()
                        ch_bp_k = str((match_blueprint_for_channel(cid, ctitle) or {}).get("blueprint_key") or "").strip().lower()
                        if proj_bp_key_s4 and ch_bp_k == proj_bp_key_s4:
                            default_s4_idx = ci
                            break
                        if proj_ch_title_s4 and ctitle.lower() == proj_ch_title_s4.lower():
                            default_s4_idx = ci
                            break
                # Fallback 2: infer from project's own niche/language if legacy project had blank target_channel_id
                if default_s4_idx is None:
                    inferred_reg = resolve_channel_publish_region(language_tone=a1.language_tone, niche=a1.niche)
                    for ci, ch in enumerate(connected_chs_s4):
                        cid = str(ch.get("channel_id") or "").strip()
                        ctitle = str(ch.get("channel_title") or "").strip()
                        if inferred_reg == "IN" and is_dharmagatha_channel(ctitle, a1.niche):
                            default_s4_idx = ci
                            break
                        if cid == active_ch_id_s4:
                            default_s4_idx = ci
                            break
                sel_ch_lbl_s4 = st.selectbox(
                    "📺 Target YouTube Channel:",
                    options=list(ch_opts_s4.keys()),
                    index=int(default_s4_idx or 0),
                    key=f"step4_channel_sel_{pid}",
                )
                sel_ch_obj_s4 = ch_opts_s4[sel_ch_lbl_s4]
                active_ch_id_s4 = str(sel_ch_obj_s4.get("channel_id") or "").strip()
                active_ch_title_s4 = str(sel_ch_obj_s4.get("channel_title") or "").strip()
                st.session_state["omni_channel_id"] = active_ch_id_s4
                st.session_state["omni_channel_title"] = active_ch_title_s4
                # If the user explicitly changed the channel for this project, save it cleanly on this project only
                if active_ch_id_s4 and active_ch_id_s4 != proj_ch_id_s4 and not proj_ch_id_s4.startswith("UC"):
                    db.update_project_stage(
                        pid,
                        target_channel_id=active_ch_id_s4,
                        target_channel_title=active_ch_title_s4,
                    )
                creds, tok_rec = get_valid_youtube_credentials(cfg, db, channel_id=active_ch_id_s4)
                if creds and tok_rec:
                    st.success(
                        f"✅ **Ready to Publish** to **{_format_channel_label(tok_rec, with_icon=False)}**"
                    )
                else:
                    st.warning("⚠️ Channel sign-in expired — reconnect below before publishing.")
            else:
                creds, tok_rec = None, None
                st.warning("🔒 **No YouTube Channel Connected Yet** — Connect your channel below to upload directly.")

            with st.expander("➕ Connect or Manage YouTube Channels", expanded=(creds is None)):
                _render_connect_channel_drawer("step4", connected_chs_s4)

        playlists = list_user_youtube_playlists(cfg, db, channel_id=active_ch_id_s4) if creds else []
        recent_ch_videos = (
            list_recent_channel_videos(cfg, db, channel_id=active_ch_id_s4, max_results=12)
            if creds
            else []
        )
        recent_long_videos = [v for v in recent_ch_videos if not v.get("is_short")]
        pl_map = {"(No Playlist)": "NONE"}
        for pl in playlists:
            pl_map[pl["title"]] = pl["id"]
        pl_keys_s4 = list(pl_map.keys())
        pre_pl_id = st.session_state.get("omni_playlist_id", "NONE")
        pl_s4_idx = 0
        for pi, pk in enumerate(pl_keys_s4):
            if pl_map[pk] == pre_pl_id:
                pl_s4_idx = pi
                break

        is_uploading_long = worker.is_running(long_pub_task_key)
        is_uploading_short = worker.is_running(short_pub_task_key)
        any_uploading = is_uploading_long or is_uploading_short
        target_ch_display = st.session_state.get("omni_channel_title") or "YouTube"
        ch_prof_s4_sched = db.get_channel_profile(active_ch_id_s4) if active_ch_id_s4 else None
        ch_country_s4 = str((ch_prof_s4_sched or {}).get("country") or "").strip()
        long_sched_rec = get_recommended_publish_schedule(
            active_ch_id_s4,
            target_ch_display,
            country=ch_country_s4,
            language_tone=a1.language_tone,
            niche=a1.niche,
            is_short=False,
        )
        is_short_only_s4 = (
            getattr(a1, "video_format", "long_and_short") == "short_only"
            or getattr(a3, "video_format", "long_and_short") == "short_only"
        )

        # ======================================================================
        # PUBLISH STEP 1 OF 2 — FULL-LENGTH VIDEO (16:9) [Skipped in Short-Only Mode]
        # ======================================================================
        if not is_short_only_s4:
            with st.container(border=True):
                if resolved_long_url:
                    st.markdown("#### ✅ Step 1 of 2: Full-Length Video (16:9) — Published")
                    st.success(
                        f"📺 **Full-Length Video Live:** [{resolved_long_url}]({resolved_long_url})  ·  "
                        f"[Open in Studio]({resolved_long_studio})"
                    )
                    if resolved_long_vid and creds is not None:
                        _icard_sec = getattr(a3, "i_card_cue_sec", None)
                        _icard_ts = format_timestamp(float(_icard_sec)) if _icard_sec is not None else "mid-video (~45%)"
                        _icard_lbl = str(getattr(a3, "i_card_cue_label", "") or "").strip()
                        _studio_editor_url = f"https://studio.youtube.com/video/{resolved_long_vid}/editor"
                        st.info(
                            f"ℹ️ **YouTube `i`-Button Card & End-Screen Helper** *(YouTube API doesn't expose Info Cards programmatically — 1 click opens the exact editor!)*\n\n"
                            f"- **Exact `i`-Button Cue Timestamp:** `{_icard_ts}`" + (f" ({_icard_lbl})" if _icard_lbl else "") + "\n"
                            f"- 👉 **[Open Info Cards & End-Screen Editor in YouTube Studio]({_studio_editor_url})**"
                        )
                    thumb_p_s4 = Path(a3.thumbnail_16x9_path)
                    if resolved_long_vid and thumb_p_s4.exists() and creds is not None:
                        if st.button(
                            "🖼️ Attach / Update 16:9 Thumbnail on Published Full Video",
                            use_container_width=True,
                            disabled=any_uploading,
                            key=f"btn_attach_thumb_{pid}_{resolved_long_vid}",
                        ):
                            with st.spinner("Optimizing 16:9 thumbnail (<2 MB JPEG) & attaching to YouTube..."):
                                ok_th, msg_th = attach_thumbnail_to_published_video(
                                    resolved_long_vid,
                                    thumb_p_s4,
                                    is_short=False,
                                    channel_id=active_ch_id_s4 or None,
                                    config=cfg,
                                    db=db,
                                )
                            if ok_th:
                                st.success(f"✅ {msg_th}!")
                            else:
                                st.warning(f"⚠️ Could not attach thumbnail: {msg_th}")
                else:
                    st.markdown("#### 📺 Step 1 of 2: Publish Full-Length Video (16:9) First")
                    st.caption("Upload your main video first so its YouTube URL is automatically inserted into your Hook Short's description in Step 2 below.")

                if _safe_file_size(a3.thumbnail_16x9_path) > 1024:
                    st.image(a3.thumbnail_16x9_path, width=320, caption="Current 16:9 Video Thumbnail")
                _render_thumbnail_regenerator_box(
                    pid=pid,
                    a1=a1,
                    thumb_dest=Path(a3.thumbnail_16x9_path),
                    cfg=cfg,
                    key_prefix="s4_pub_",
                )

                # Quick Link & Attach Thumbnail helper for ANY already-uploaded Long Video on this channel!
                thumb_p_existing = Path(a3.thumbnail_16x9_path)
                if creds is not None and thumb_p_existing.exists():
                    with st.expander(
                        "🔗 Already Uploaded the Full-Length Video? Link It & Attach 16:9 Thumbnail Here",
                        expanded=(not resolved_long_url and bool(resolved_short_url)),
                    ):
                        picked_existing_vid = ""
                        if recent_long_videos:
                            lv_opts: Dict[str, str] = {"(Select a Long Video from this channel...)": ""}
                            for lv in recent_long_videos:
                                mm = lv["duration_sec"] // 60
                                ss = lv["duration_sec"] % 60
                                lv_opts[f"📺 {lv['title'][:58]} ({mm}:{ss:02d} · {lv['video_id']})"] = lv["video_id"]
                            picked_lbl = st.selectbox(
                                "Pick Your Published Full-Length Video:",
                                options=list(lv_opts.keys()),
                                key=f"pick_existing_long_{active_ch_id_s4}_{pid}",
                            )
                            picked_existing_vid = lv_opts[picked_lbl]
                        pasted_long_raw = st.text_input(
                            "Or Paste Full-Length Video YouTube URL / Video ID:",
                            value="",
                            placeholder="Leave blank if selected above, or paste https://www.youtube.com/watch?v=...",
                            key=f"paste_existing_long_{pid}",
                        )
                        target_existing_vid = extract_youtube_video_id(pasted_long_raw) or picked_existing_vid
                        if st.button(
                            "🖼️ Link Full Video & Attach 16:9 Thumbnail",
                            type="primary" if (not resolved_long_url and target_existing_vid) else "secondary",
                            use_container_width=True,
                            disabled=(any_uploading or not target_existing_vid),
                            key=f"btn_link_attach_long_{pid}",
                        ):
                            if is_youtube_short_video(target_existing_vid):
                                st.error("❌ That URL belongs to a YouTube Short, not a Full-Length Video! Please pick or paste the Long Video URL.")
                            else:
                                with st.spinner("Linking Full-Length Video & attaching 16:9 thumbnail (<2 MB JPEG)..."):
                                    ok_ex, msg_ex = attach_thumbnail_to_published_video(
                                        target_existing_vid,
                                        thumb_p_existing,
                                        is_short=False,
                                        channel_id=active_ch_id_s4 or None,
                                        config=cfg,
                                        db=db,
                                    )
                                watch_ex = f"https://www.youtube.com/watch?v={target_existing_vid}"
                                studio_ex = f"https://studio.youtube.com/video/{target_existing_vid}/edit"
                                db.upsert_publish_record(
                                    record_id=f"pub_link_{target_existing_vid}",
                                    project_id=pid,
                                    title=a1.selected_title,
                                    privacy_status="public",
                                    video_id=target_existing_vid,
                                    studio_url=studio_ex,
                                    watch_url=watch_ex,
                                    upload_progress_pct=100,
                                    status="Published (Full Video)",
                                )
                                db.update_project_stage(pid, youtube_video_id=target_existing_vid, youtube_url=watch_ex)
                                if ok_ex:
                                    st.success(f"✅ Linked Long Video ({watch_ex}) & {msg_ex}!")
                                    st.rerun()
                                else:
                                    st.warning(f"⚠️ Linked Long Video ({watch_ex}), but thumbnail note: {msg_ex}")

                long_title = st.text_input(
                    "Full Video Title:",
                    value=a1.selected_title,
                    max_chars=100,
                    key=f"pub_long_title_{pid}",
                )
                # Build channel + same-series Related Video candidates for auto-linking in Description & Top Comment!
                rel_candidates_map: Dict[str, Dict[str, str]] = {}
                default_rel_labels: List[str] = []
                # Priority 1: Already-published episodes from the SAME Series
                if getattr(a1, "series_id", ""):
                    for _ser_ep in db.list_series_episodes(a1.series_id):
                        _svid = str(_ser_ep.get("youtube_video_id") or "").strip()
                        if _svid and _svid != resolved_long_vid:
                            _slbl = f"🎞️ Ep {int(_ser_ep.get('episode_number') or 0):02d}: {str(_ser_ep.get('topic') or '')[:52]} ({_svid})"
                            if _slbl not in rel_candidates_map:
                                rel_candidates_map[_slbl] = {"video_id": _svid, "title": str(_ser_ep.get("topic") or "Series Episode")}
                                if len(default_rel_labels) < 2:
                                    default_rel_labels.append(_slbl)
                # Priority 2: Recent published long videos on the target YouTube channel
                for _rv in recent_long_videos:
                    _rvid = str(_rv.get("video_id") or "").strip()
                    if not _rvid or _rvid == resolved_long_vid:
                        continue
                    if any(v["video_id"] == _rvid for v in rel_candidates_map.values()):
                        continue
                    _rlbl = f"📺 {str(_rv.get('title') or '')[:58]} ({_rvid})"
                    rel_candidates_map[_rlbl] = {"video_id": _rvid, "title": str(_rv.get("title") or "Related Video")}
                    if len(default_rel_labels) < 2:
                        default_rel_labels.append(_rlbl)

                picked_rel_labels: List[str] = []
                if rel_candidates_map:
                    picked_rel_labels = st.multiselect(
                        "🔗 Related Videos to Auto-Link in Description & Top Comment (Watch Next):",
                        options=list(rel_candidates_map.keys()),
                        default=default_rel_labels,
                        max_selections=4,
                        key=f"pub_rel_vids_{active_ch_id_s4}_{pid}",
                        help="Selected videos are automatically embedded as clickable YouTube links in your Description and optional pinned-ready Top Comment!",
                    )
                selected_related_vids = [rel_candidates_map[lbl] for lbl in picked_rel_labels if lbl in rel_candidates_map]
                auto_post_comment_s4 = st.checkbox(
                    "💬 Auto-Post Constructive Discussion Question & Related Video Links as Top Comment",
                    value=bool(selected_related_vids),
                    help="Posts a discussion question + clickable Watch Next links under your video right after publishing (works on Public / Unlisted videos; pin it in 1 click in Studio).",
                    key=f"pub_auto_comment_{pid}",
                )

                base_long_desc = a1.seo_description
                if a3.exact_chapters_text and "00:00" not in base_long_desc:
                    base_long_desc = f"{base_long_desc}\n\n⏱️ CHAPTERS:\n{a3.exact_chapters_text}"
                if selected_related_vids:
                    _rv_preview = build_related_videos_description_block(
                        selected_related_vids,
                        language_tone=a1.language_tone,
                    )
                    if _rv_preview and "WATCH NEXT" not in base_long_desc:
                        base_long_desc = f"{base_long_desc}\n\n{_rv_preview}"
                long_desc = st.text_area(
                    "Full Video Description (includes Chapters & Related Video Links):",
                    value=base_long_desc,
                    height=165,
                    key=f"pub_long_desc_{pid}_{len(selected_related_vids)}",
                )

                pc1, pc2, pc3 = st.columns(3)
                with pc1:
                    long_privacy = st.selectbox("🔒 Visibility:", options=["private", "unlisted", "public"], index=0, key=f"pub_long_priv_{pid}")
                with pc2:
                    long_use_sched = st.checkbox("📅 Schedule Publish Time", value=False, key=f"pub_long_sched_{pid}")
                    long_sched_date = st.date_input(
                        "Publish Date (IST):",
                        value=long_sched_rec["date_ist"],
                        disabled=not long_use_sched,
                        key=f"pub_long_sdate_{active_ch_id_s4}_{pid}",
                    )
                    long_sched_time = st.time_input(
                        "Publish Time (IST):",
                        value=long_sched_rec["time_ist"],
                        disabled=not long_use_sched,
                        key=f"pub_long_stime_{active_ch_id_s4}_{pid}",
                    )
                    st.caption(long_sched_rec["summary_badge"])
                with pc3:
                    sel_long_pl_lbl = st.selectbox(
                        "📂 Add to Playlist:",
                        options=pl_keys_s4,
                        index=pl_s4_idx,
                        key=f"pub_long_pl_{active_ch_id_s4}_{pid}",
                    )
                    sel_long_pl_id = pl_map[sel_long_pl_lbl]
                    st.session_state["omni_playlist_id"] = sel_long_pl_id
                    st.session_state["omni_playlist_title"] = sel_long_pl_lbl

                _s4_long_rec = db.get_project(pid) if pid else {}
                _long_avail_s4, _long_src_s4 = has_local_or_cloud_media(
                    _s4_long_rec or {},
                    Path(a3.video_16x9_path) if a3.video_16x9_path else None,
                    "renders/OMNI_FINAL_16x9_1080p.mp4",
                )
                if _long_avail_s4 and _long_src_s4 != "local":
                    st.caption(f"☁️ 16:9 video stored in **{_long_src_s4.upper()}** — upload will stream directly from cloud!")

                submit_long_pub = st.button(
                    f"🚀 Step 1: {'Re-Upload' if resolved_long_url else 'Publish'} Full-Length Video to {target_ch_display}",
                    type="secondary" if resolved_long_url else "primary",
                    use_container_width=True,
                    disabled=(any_uploading or creds is None or not _long_avail_s4),
                    key=f"btn_pub_long_{pid}",
                )

                if submit_long_pub:
                    st.session_state["publish_balloons_shown"] = False
                    sched_iso_long: Optional[str] = None
                    if long_use_sched:
                        ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
                        dt_ist = datetime.datetime.combine(long_sched_date, long_sched_time, tzinfo=ist_tz)
                        sched_iso_long = dt_ist.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    worker.submit_task(
                        task_key=long_pub_task_key,
                        project_id=pid,
                        job_type="youtube_upload_long",
                        label=f"Uploading Full Video to {target_ch_display}",
                        fn=run_agent4_youtube_publish,
                        kwargs={
                            "project_id": pid,
                            "video_path": Path(a3.video_16x9_path),
                            "thumbnail_path": Path(a3.thumbnail_16x9_path),
                            "title": long_title,
                            "description": long_desc,
                            "exact_chapters_text": a3.exact_chapters_text,
                            "tags": a1.tags,
                            "privacy_status": long_privacy,
                            "scheduled_publish_at_iso": sched_iso_long,
                            "playlist_id": None if sel_long_pl_id == "NONE" else sel_long_pl_id,
                            "channel_id": active_ch_id_s4 or None,
                            "is_short": False,
                            "related_videos": selected_related_vids,
                            "auto_post_related_comment": bool(auto_post_comment_s4),
                            "default_language": infer_youtube_default_language(a1.language_tone),
                            "config": cfg,
                            "db": db,
                        },
                    )
                    st.rerun()

                long_jobs = db.get_project_jobs(pid, job_type="youtube_upload_long")
                if long_jobs or is_uploading_long:
                    latest_lu = long_jobs[-1] if long_jobs else {"progress_pct": 5, "message": "Preparing Full Video upload..."}
                    lu_dot = '<span class="omni-live-dot"></span>' if is_uploading_long else '<span class="omni-done-dot"></span>'
                    lu_hdr = "Uploading Full-Length Video..." if is_uploading_long else "Step 1 Upload Status"
                    st.markdown(
                        f"""
                        <div class="omni-process-deck">
                            <div class="omni-process-hdr">
                                <span class="omni-process-title">{lu_dot} {lu_hdr}</span>
                                <span class="omni-badge omni-badge-run">{latest_lu['progress_pct']}%</span>
                            </div>
                            <div class="omni-stage-row omni-stage-row-active">
                                <span class="omni-stage-name">Full HD Video (16:9)</span>
                                <span class="omni-stage-detail">{latest_lu['message']}</span>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                    st.progress(latest_lu["progress_pct"] / 100.0)
                    lu_err = worker.get_task_error(long_pub_task_key)
                    if lu_err:
                        st.error(f"Step 1 upload paused: {lu_err}")
                        if db.get_setting("fallback_to_antigravity", "1") != "0":
                            if st.button("🤖 Complete Publish in Antigravity (`/publish all`)", key=f"btn_s4_lu_ag_fb_{pid}"):
                                _ag_s4 = dispatch_to_antigravity("publish_all", {"meta_only": False}, reason=str(lu_err), open_app=True, db=db)
                                st.session_state["last_antigravity_dispatch"] = _ag_s4
                                st.info(f"⚡ {_ag_s4['message']}")
                                st.code(_ag_s4["prompt"], language="markdown")

        # ======================================================================
        # PUBLISH STEP 2 OF 2 (OR STANDALONE SHORT) — YOUTUBE SHORTS (9:16)
        # ======================================================================
        with st.container(border=True):
            # Discover all available 9:16 Shorts: 1 Hook Short + 2 Detail Shorts + Custom Upload
            short_candidates: List[Dict[str, Any]] = []
            default_short_p = Path(a3.video_9x16_shorts_path) if a3.video_9x16_shorts_path else None
            canonical_topic_title = (a1.selected_title or (a1.title_options[0] if a1.title_options else "") or a1.topic).strip()
            if _safe_file_size(default_short_p) > 16384:
                base_sh_title = resolve_guaranteed_short_title(
                    canonical_topic_title,
                    fallback_title=a1.topic,
                    topic=a1.topic,
                )
                short_candidates.append(
                    {
                        "label": (
                            f"📱 Standalone Vertical Short ({a3.shorts_duration_sec:.1f}s)"
                            if is_short_only_s4
                            else f"🎯 Hook Short #1 ({a3.shorts_duration_sec:.1f}s)"
                        ),
                        "path": default_short_p,
                        "default_title": base_sh_title,
                        "dur_label": f"{a3.shorts_duration_sec:.1f}s",
                    }
                )

            openshorts_dir_s4 = Path(a3.project_dir) / "renders" / "openshorts"
            os_manifest_by_name: Dict[str, Dict[str, Any]] = {}
            os_manifest_p = openshorts_dir_s4 / "openshorts_manifest.json"
            if os_manifest_p.exists():
                try:
                    raw_os_list = json.loads(os_manifest_p.read_text(encoding="utf-8"))
                    if isinstance(raw_os_list, list):
                        for item in raw_os_list:
                            if isinstance(item, dict) and item.get("path"):
                                os_manifest_by_name[Path(str(item["path"])).name] = item
                except Exception:
                    pass
            for item in (getattr(a3, "extra_shorts", None) or []) + (st.session_state.get(f"openshorts_res_{pid}") or []):
                if isinstance(item, dict) and item.get("path"):
                    os_manifest_by_name.setdefault(Path(str(item["path"])).name, item)

            if openshorts_dir_s4.exists():
                for idx_os_f, os_mp4 in enumerate(sorted(openshorts_dir_s4.glob("openshort_*.mp4")), start=1):
                    if _safe_file_size(os_mp4) <= 16384:
                        continue
                    meta = os_manifest_by_name.get(os_mp4.name, {})
                    raw_lbl = str(meta.get("title") or f"Detail Short #{idx_os_f:02d}").strip()
                    os_dur = float(meta.get("duration_sec") or 0.0)
                    dur_tag = f"{os_dur:.0f}s" if os_dur > 0 else "9:16"
                    clean_topic = raw_lbl.split("—", 1)[1].strip() if "—" in raw_lbl else raw_lbl
                    guaranteed_detail_title = resolve_guaranteed_short_title(
                        str(meta.get("clean_title") or clean_topic),
                        fallback_title=f"{canonical_topic_title} (Part {idx_os_f})" if canonical_topic_title else "",
                        topic=a1.topic,
                    )
                    short_candidates.append(
                        {
                            "label": f"✂️ Detail Short #{idx_os_f}: {clean_topic[:56]} ({dur_tag})",
                            "path": os_mp4,
                            "default_title": guaranteed_detail_title,
                            "dur_label": dur_tag,
                        }
                    )

            custom_up_short_p = Path(a3.project_dir) / "custom_assets" / "custom_publish_short_9x16.mp4"
            has_custom_up_short = _safe_file_size(custom_up_short_p) > 16384
            short_candidates.append(
                {
                    "label": "📁 Upload Custom 9:16 Short (.mp4 / .mov)" + (" — ✅ Ready" if has_custom_up_short else ""),
                    "path": custom_up_short_p if has_custom_up_short else None,
                    "default_title": resolve_guaranteed_short_title(canonical_topic_title, fallback_title=a1.topic, topic=a1.topic),
                    "dur_label": "Custom",
                    "is_custom_upload": True,
                }
            )

            short_dur_str = short_candidates[0]["dur_label"] if short_candidates else f"{a3.shorts_duration_sec:.1f}s"
            t9_default_s4 = Path(a3.project_dir) / "renders" / "thumbnail_9x16_short.png"
            resolved_short_thumb_p = (
                Path(a3.thumbnail_9x16_path)
                if (getattr(a3, "thumbnail_9x16_path", "") and Path(a3.thumbnail_9x16_path).exists())
                else (t9_default_s4 if t9_default_s4.exists() else Path(a3.thumbnail_16x9_path))
            )
            if resolved_short_url:
                st.markdown(
                    "#### ✅ Standalone YouTube Short (9:16) — Published"
                    if is_short_only_s4
                    else "#### ✅ Step 2 of 2: Viral Shorts (9:16) — Last Short Published"
                )
                st.success(
                    f"📱 **Published Short Live:** [{resolved_short_url}]({resolved_short_url})  ·  "
                    f"[Open in Studio]({resolved_short_studio}) · Pick another Short below to publish more!"
                )
                if resolved_short_vid and resolved_short_thumb_p.exists() and creds is not None:
                    if st.button(
                        "🖼️ Attach / Update 9:16 Thumbnail on Last Published Short",
                        use_container_width=True,
                        disabled=any_uploading,
                        key=f"btn_attach_short_thumb_{pid}_{resolved_short_vid}",
                    ):
                        with st.spinner("Creating 9:16 vertical cover & attaching to your YouTube Short..."):
                            ok_sth, msg_sth = attach_thumbnail_to_published_video(
                                resolved_short_vid,
                                resolved_short_thumb_p,
                                is_short=True,
                                channel_id=active_ch_id_s4 or None,
                                config=cfg,
                                db=db,
                            )
                        if ok_sth:
                            st.success(f"✅ {msg_sth}!")
                        else:
                            st.warning(f"⚠️ Could not attach Short thumbnail: {msg_sth}")
            else:
                st.markdown(
                    "#### 📱 Publish Standalone YouTube Short (9:16)"
                    if is_short_only_s4
                    else "#### 📱 Step 2 of 2: Publish Viral / Hook Short (9:16) Linking to Full Video"
                )

            t9_pub_dest = (
                Path(a3.thumbnail_9x16_path)
                if getattr(a3, "thumbnail_9x16_path", "")
                else Path(a3.project_dir) / "renders" / "thumbnail_9x16_short.png"
            )
            if _safe_file_size(t9_pub_dest) > 1024:
                st.image(str(t9_pub_dest), width=220, caption="Native 9:16 Shorts Cover Thumbnail (1080×1920)")
            elif _safe_file_size(resolved_short_thumb_p) > 1024 and is_short_only_s4:
                st.image(str(resolved_short_thumb_p), width=220, caption="Current Shorts Cover Thumbnail")
            _render_thumbnail_regenerator_box(
                pid=pid,
                a1=a1,
                thumb_dest=t9_pub_dest,
                cfg=cfg,
                key_prefix="s4_pub_9x16_",
                aspect_ratio="9:16",
            )

            picked_short_lbl = st.selectbox(
                "🎬 Choose Which 9:16 Short to Publish:",
                options=[c["label"] for c in short_candidates],
                index=0,
                key=f"pub_short_pick_{pid}",
            )
            picked_short_obj = next(c for c in short_candidates if c["label"] == picked_short_lbl)
            if picked_short_obj.get("is_custom_upload"):
                up_pub_short = st.file_uploader(
                    "📁 Upload 9:16 Short (.mp4 / .mov):",
                    type=["mp4", "mov", "mkv", "webm"],
                    key=f"pub_short_custom_up_{pid}",
                )
                if up_pub_short is not None:
                    custom_up_short_p.parent.mkdir(parents=True, exist_ok=True)
                    custom_up_short_p.write_bytes(up_pub_short.getvalue())
                    picked_short_obj["path"] = custom_up_short_p
                    st.success(f"✅ Custom Short uploaded ({_safe_file_size(custom_up_short_p) / (1024 * 1024):.1f} MB)!")

            chosen_short_path: Optional[Path] = picked_short_obj.get("path")
            short_dur_str = str(picked_short_obj.get("dur_label") or short_dur_str)

            if _safe_file_size(chosen_short_path) > 16384:
                with st.expander(f"👁️ Preview Selected Short ({picked_short_lbl})", expanded=False):
                    _, pv_mid, _ = st.columns([1.0, 1.1, 1.0])
                    with pv_mid:
                        st.video(str(chosen_short_path))

            # Auto-sync the Full Video URL into the Short's URL input & Description whenever Step 1 completes!
            url_sync_key = f"pub_short_synced_url_{pid}"
            short_url_widget_key = f"pub_short_long_url_{pid}"
            short_desc_widget_key = f"pub_short_desc_{pid}"
            short_title_widget_key = f"pub_short_title_{pid}"
            short_last_pick_key = f"pub_short_last_pick_{pid}"
            effective_hook_txt = (a3.short_hook_script or a1.short_hook_script or "").strip()

            # Re-populate Short title whenever selection changes OR Streamlit GC'd / cleared the widget key!
            fallback_short_title_eff = resolve_guaranteed_short_title(
                picked_short_obj.get("default_title", ""),
                fallback_title=canonical_topic_title,
                topic=a1.topic,
            )
            if (
                st.session_state.get(short_last_pick_key) != picked_short_lbl
                or short_title_widget_key not in st.session_state
                or not str(st.session_state.get(short_title_widget_key) or "").strip()
            ):
                st.session_state[short_last_pick_key] = picked_short_lbl
                st.session_state[short_title_widget_key] = fallback_short_title_eff

            if (
                resolved_long_url
                and (
                    st.session_state.get(url_sync_key) != resolved_long_url
                    or short_url_widget_key not in st.session_state
                    or not str(st.session_state.get(short_desc_widget_key) or "").strip()
                )
            ):
                st.session_state[url_sync_key] = resolved_long_url
                st.session_state[short_url_widget_key] = resolved_long_url
                st.session_state[short_desc_widget_key] = build_short_funnel_description(
                    topic=a1.topic,
                    language_tone=a1.language_tone,
                    short_hook_script=effective_hook_txt,
                    long_video_url=resolved_long_url,
                    tags=a1.tags,
                )
            elif short_desc_widget_key not in st.session_state or not str(st.session_state.get(short_desc_widget_key) or "").strip():
                st.session_state[short_url_widget_key] = resolved_long_url
                if is_short_only_s4 and not resolved_long_url:
                    base_short_only_desc = (a1.seo_description or "").strip()
                    if "#shorts" not in base_short_only_desc.lower():
                        base_short_only_desc = f"{base_short_only_desc}\n\n#Shorts".strip()
                    st.session_state[short_desc_widget_key] = base_short_only_desc
                else:
                    st.session_state[short_desc_widget_key] = build_short_funnel_description(
                        topic=a1.topic,
                        language_tone=a1.language_tone,
                        short_hook_script=effective_hook_txt,
                        long_video_url=resolved_long_url,
                        tags=a1.tags,
                    )

            if not resolved_long_url and not is_short_only_s4:
                st.info("⬆️ Publish your Full-Length Video in **Step 1** above first so its YouTube URL auto-fills below (or paste any existing YouTube video URL manually).")

            short_linked_url = st.text_input(
                "🔗 Optional Related Video URL (Leave blank for standalone Short):" if is_short_only_s4 else "🔗 Full-Length Video YouTube URL (Auto-Embedded in Short Description):",
                placeholder="Optional: paste any related YouTube video URL..." if is_short_only_s4 else "https://www.youtube.com/watch?v=... (auto-filled after Step 1)",
                key=short_url_widget_key,
            )
            # If user manually typed/pasted a URL, auto-sync it into the Short description!
            if short_linked_url.strip() and short_linked_url.strip() not in st.session_state.get(short_desc_widget_key, ""):
                st.session_state[short_desc_widget_key] = build_short_funnel_description(
                    topic=a1.topic,
                    language_tone=a1.language_tone,
                    short_hook_script=effective_hook_txt,
                    long_video_url=short_linked_url.strip(),
                    tags=a1.tags,
                )

            short_title = st.text_input(
                "Short Title (includes #Shorts):",
                max_chars=100,
                key=short_title_widget_key,
            )
            short_desc = st.text_area(
                "Short Description:" if is_short_only_s4 else "Short Description (Full Video URL Embedded at Top):",
                height=135,
                key=short_desc_widget_key,
            )

            picked_short_idx = next(
                (i_c for i_c, c in enumerate(short_candidates) if c["label"] == picked_short_lbl),
                0,
            )
            short_sched_rec = get_recommended_publish_schedule(
                active_ch_id_s4,
                target_ch_display,
                country=ch_country_s4,
                language_tone=a1.language_tone,
                niche=a1.niche,
                is_short=True,
                short_slot_index=picked_short_idx,
            )
            sc1, sc2, sc3 = st.columns(3)
            with sc1:
                short_privacy = st.selectbox("🔒 Short Visibility:", options=["private", "unlisted", "public"], index=0, key=f"pub_short_priv_{pid}")
            with sc2:
                short_use_sched = st.checkbox("📅 Schedule Short", value=False, key=f"pub_short_sched_{pid}")
                short_sched_date = st.date_input(
                    "Short Date (IST):",
                    value=short_sched_rec["date_ist"],
                    disabled=not short_use_sched,
                    key=f"pub_short_sdate_{active_ch_id_s4}_{pid}_{picked_short_idx}",
                )
                short_sched_time = st.time_input(
                    "Short Time (IST):",
                    value=short_sched_rec["time_ist"],
                    disabled=not short_use_sched,
                    key=f"pub_short_stime_{active_ch_id_s4}_{pid}_{picked_short_idx}",
                )
                st.caption(short_sched_rec["summary_badge"])
            with sc3:
                sel_short_pl_lbl = st.selectbox(
                    "📂 Short Playlist:",
                    options=pl_keys_s4,
                    index=pl_s4_idx,
                    key=f"pub_short_pl_{active_ch_id_s4}_{pid}",
                )
                sel_short_pl_id = pl_map[sel_short_pl_lbl]

            _s4_proj_rec = db.get_project(pid) if pid else {}
            _short_rel_s4 = infer_media_rel_key(chosen_short_path, _s4_proj_rec) if chosen_short_path else "renders/OMNI_SHORTS_9x16.mp4"
            _short_avail_s4, _short_src_s4 = has_local_or_cloud_media(_s4_proj_rec or {}, chosen_short_path, _short_rel_s4)
            if _short_avail_s4 and _short_src_s4 != "local":
                st.caption(f"☁️ Short stored in **{_short_src_s4.upper()}** — upload will stream directly from cloud!")

            submit_short_pub = st.button(
                (
                    f"🚀 Publish YouTube Short ({short_dur_str}) to {target_ch_display}"
                    if is_short_only_s4
                    else f"🚀 Step 2: Publish Selected Short ({short_dur_str}) with Full Video Link"
                ),
                type="primary" if (is_short_only_s4 or resolved_long_url) else "secondary",
                use_container_width=True,
                disabled=(any_uploading or creds is None or chosen_short_path is None or not _short_avail_s4),
                key=f"btn_pub_short_{pid}",
            )

            if submit_short_pub and chosen_short_path is not None:
                st.session_state["publish_balloons_shown"] = False
                sched_iso_short: Optional[str] = None
                if short_use_sched:
                    ist_tz = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
                    dt_ist = datetime.datetime.combine(short_sched_date, short_sched_time, tzinfo=ist_tz)
                    sched_iso_short = dt_ist.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                safe_submit_short_title = resolve_guaranteed_short_title(
                    short_title,
                    fallback_title=fallback_short_title_eff,
                    topic=a1.topic,
                )
                worker.submit_task(
                    task_key=short_pub_task_key,
                    project_id=pid,
                    job_type="youtube_upload_short",
                    label=f"Uploading Short ({short_dur_str}) to {target_ch_display}",
                    fn=run_agent4_youtube_publish,
                    kwargs={
                        "project_id": pid,
                        "video_path": chosen_short_path,
                        "thumbnail_path": resolved_short_thumb_p,
                        "title": safe_submit_short_title,
                        "description": short_desc,
                        "exact_chapters_text": "",
                        "tags": a1.tags + ["Shorts"],
                        "privacy_status": short_privacy,
                        "scheduled_publish_at_iso": sched_iso_short,
                        "playlist_id": None if sel_short_pl_id == "NONE" else sel_short_pl_id,
                        "channel_id": active_ch_id_s4 or None,
                        "is_short": True,
                        "linked_long_video_url": short_linked_url.strip() or resolved_long_url,
                        "default_language": infer_youtube_default_language(a1.language_tone),
                        "config": cfg,
                        "db": db,
                    },
                )
                st.rerun()

            short_jobs = db.get_project_jobs(pid, job_type="youtube_upload_short")
            if short_jobs or is_uploading_short:
                latest_su = short_jobs[-1] if short_jobs else {"progress_pct": 5, "message": "Preparing Hook Short upload..."}
                su_dot = '<span class="omni-live-dot"></span>' if is_uploading_short else '<span class="omni-done-dot"></span>'
                su_hdr = "Uploading Hook Short..." if is_uploading_short else "Step 2 Upload Status"
                st.markdown(
                    f"""
                    <div class="omni-process-deck">
                        <div class="omni-process-hdr">
                            <span class="omni-process-title">{su_dot} {su_hdr}</span>
                            <span class="omni-badge omni-badge-run">{latest_su['progress_pct']}%</span>
                        </div>
                        <div class="omni-stage-row omni-stage-row-active">
                            <span class="omni-stage-name">Hook Short (9:16)</span>
                            <span class="omni-stage-detail">{latest_su['message']}</span>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                st.progress(latest_su["progress_pct"] / 100.0)
                su_err = worker.get_task_error(short_pub_task_key)
                if su_err:
                    st.error(f"Step 2 upload paused: {su_err}")

        # ======================================================================
        # GLOBAL MULTI-LANGUAGE DUBBING & LOCALIZATION STUDIO (MRBEAST MLA · $0)
        # ======================================================================
        with st.container(border=True):
            st.markdown("#### 🌍 Global Multi-Language Dubbing & Localization Studio (MrBeast MLA · $0 Neural Voices)")
            primary_dub_code_s4 = infer_primary_dub_code(a1.language_tone)
            st.caption(
                f"Channel: **{target_ch_display}** · Primary Video Language: **{a1.language_tone}** (`{primary_dub_code_s4}`) · "
                "Generate frame-locked dubbed `.m4a` audio tracks (mixed with identical BGM + animation-synced SFX), "
                "localized Titles & Descriptions, and synced `.srt` closed captions across Europe, LATAM & India at **$0 voice cost**."
            )

            # Resolve Agent2Output safely in Step 4 (from session state or SQLite)
            raw_a2_s4 = (
                st.session_state.get("agent2_output")
                or (fresh_proj or {}).get("agent2_data")
                or (db.get_project(pid) or {}).get("agent2_data")
            )
            a2_s4: Optional[Agent2Output] = None
            if isinstance(raw_a2_s4, dict) and raw_a2_s4.get("scenes"):
                try:
                    a2_s4 = Agent2Output(**raw_a2_s4)
                except Exception:
                    a2_s4 = None

            # Always-visible direct YouTube Studio links scoped to the currently selected channel!
            default_target_vid = resolved_long_vid or resolved_short_vid or ""
            ch_studio_upload_url = (
                f"https://studio.youtube.com/channel/{active_ch_id_s4}/videos/upload?d=ud"
                if active_ch_id_s4
                else "https://studio.youtube.com"
            )
            ch_studio_lang_url = (
                f"https://studio.youtube.com/video/{default_target_vid}/translations"
                if default_target_vid
                else (
                    f"https://studio.youtube.com/channel/{active_ch_id_s4}/translations"
                    if active_ch_id_s4
                    else "https://studio.youtube.com"
                )
            )
            st_l1, st_l2 = st.columns(2)
            with st_l1:
                st.link_button(
                    f"⬆️ Open YouTube Studio Upload ({target_ch_display})",
                    url=ch_studio_upload_url,
                    use_container_width=True,
                )
            with st_l2:
                st.link_button(
                    f"🎧 Open Languages / Audio Dubs ({target_ch_display})",
                    url=ch_studio_lang_url,
                    use_container_width=True,
                )

            dub_task_key_s4 = f"multilang_dub_{pid}"
            is_dubbing_s4 = worker.is_running(dub_task_key_s4)

            # Determine smart initial target languages from Channel Profile or Global pack (excluding primary language)
            dub_sel_key = f"s4_dub_langs_{pid}"
            if dub_sel_key not in st.session_state:
                ch_prof_s4 = db.get_channel_profile(active_ch_id_s4) if active_ch_id_s4 else None
                init_dubs: List[str] = []
                if ch_prof_s4 and ch_prof_s4.get("default_dub_languages"):
                    try:
                        parsed_ch_d = json.loads(str(ch_prof_s4["default_dub_languages"]))
                        if isinstance(parsed_ch_d, list):
                            init_dubs = [c for c in parsed_ch_d if c in GLOBAL_DUB_LANGUAGES and c != primary_dub_code_s4]
                    except Exception:
                        init_dubs = []
                if not init_dubs:
                    init_dubs = [c for c in ["en-US", "es-MX", "pt-BR", "de-DE", "fr-FR", "hi-IN"] if c != primary_dub_code_s4]
                st.session_state[dub_sel_key] = init_dubs

            dp_c1, dp_c2 = st.columns([1.35, 0.85])
            with dp_c1:
                preset_pick_s4 = st.selectbox(
                    "⚡ Quick Region Preset Pack:",
                    options=["(Custom Selection)"] + list(DUB_LANGUAGE_PRESETS.keys()),
                    index=0,
                    key=f"s4_dub_preset_{pid}",
                )
            with dp_c2:
                st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                if st.button(
                    "Apply Region Preset",
                    use_container_width=True,
                    disabled=(preset_pick_s4 == "(Custom Selection)" or is_dubbing_s4),
                    key=f"s4_dub_apply_preset_{pid}",
                ):
                    st.session_state[dub_sel_key] = [
                        c for c in DUB_LANGUAGE_PRESETS[preset_pick_s4] if c != primary_dub_code_s4
                    ]
                    st.rerun()

            chosen_dub_langs = st.multiselect(
                "🗣️ Select Target Dub Languages (Europe · LATAM · India · English US):",
                options=list(GLOBAL_DUB_LANGUAGES.keys()),
                format_func=lambda c: f"{GLOBAL_DUB_LANGUAGES[c]['label']} — {GLOBAL_DUB_LANGUAGES[c]['region']}",
                key=dub_sel_key,
            )

            opt_d1, opt_d2 = st.columns([1.2, 1.0])
            default_indian_style_s4 = (
                "pure_native"
                if "religious" in (a1.niche or "").lower() or "devotional" in (a1.niche or "").lower()
                else "english_mix"
            )
            indian_style_keys_s4 = list(INDIAN_DUB_STYLES.keys())
            with opt_d1:
                dub_indian_style_s4 = st.selectbox(
                    "🇮🇳 Indian Languages Style (Hindi · Tamil · Telugu · Bengali · Marathi):",
                    options=indian_style_keys_s4,
                    index=indian_style_keys_s4.index(default_indian_style_s4),
                    format_func=lambda k: INDIAN_DUB_STYLES[k],
                    key=f"s4_dub_indian_style_{pid}",
                    help="English-Mix Hybrid uses conversational Hinglish, Tanglish, Tenglish, Benglish & Marathi+English in both written metadata/captions/thumbnails and audio voiceovers.",
                )
                dub_skip_existing_s4 = st.checkbox(
                    "⏭️ Skip already-generated languages (auto-refreshes Indian langs if style changes)",
                    value=True,
                    key=f"s4_dub_skip_{pid}",
                )
                dub_remux_mp4_s4 = st.checkbox(
                    "🎞️ Also Remux Regional MP4s (~2s/lang · $0 visual re-render, for separate regional channels)",
                    value=False,
                    key=f"s4_dub_remux_{pid}",
                )
            with opt_d2:
                st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                if st.button(
                    f"🎙️ Generate {len(chosen_dub_langs)} Global Dub Pack(s) ($0 · Parallel Fast Engine)",
                    type="primary",
                    use_container_width=True,
                    disabled=(is_dubbing_s4 or not chosen_dub_langs or a2_s4 is None),
                    key=f"s4_btn_gen_dubs_{pid}",
                ):
                    worker.submit_task(
                        task_key=dub_task_key_s4,
                        project_id=pid,
                        job_type="multilang_dub",
                        label=f"Global Dubs ({len(chosen_dub_langs)} langs): {a1.topic[:20]}",
                        fn=generate_multilang_dub_pack,
                        kwargs={
                            "project_id": pid,
                            "agent1": a1,
                            "agent2": a2_s4,
                            "agent3": a3,
                            "target_lang_codes": list(chosen_dub_langs),
                            "remux_regional_mp4": bool(dub_remux_mp4_s4),
                            "generate_thumbnails": True,
                            "indian_style": str(dub_indian_style_s4),
                            "skip_existing": bool(dub_skip_existing_s4),
                            "bgm_duck_db": float(cfg.bgm_duck_db),
                            "enable_foley_sfx": True,
                            "config": cfg,
                            "db": db,
                            "task_key": dub_task_key_s4,
                        },
                        estimated_cost_usd=0.0,
                    )
                    st.toast(f"Generating {len(chosen_dub_langs)} multi-language dub pack(s) in parallel...", icon="🌍")
                    st.rerun()
            if a2_s4 is None:
                st.warning("⚠️ Scene script (`Agent 2`) not found for this project — open Step 2 once before generating multi-language dubs.")

            dub_jobs_s4 = db.get_project_jobs(pid, job_type="multilang_dub")
            if is_dubbing_s4 or dub_jobs_s4:
                latest_dj = dub_jobs_s4[-1] if dub_jobs_s4 else {"status": "running", "progress_pct": 5, "message": "Translating & voicing global dubs..."}
                if is_dubbing_s4:
                    st.progress(max(0.02, min(1.0, float(latest_dj.get("progress_pct", 5)) / 100.0)))
                    st.caption(f"🌍 {latest_dj.get('message', 'Generating multi-language dubs...')}")
                    time.sleep(2.0)
                    st.rerun()
                elif latest_dj.get("status") == "failed":
                    dub_err = worker.get_task_error(dub_task_key_s4) or latest_dj.get("message", "Global dubbing failed.")
                    st.error(f"Global Dubbing paused: {dub_err}")

            dub_manifest_s4 = load_project_dub_manifest(Path(a3.project_dir))
            ready_dubs_map = dub_manifest_s4.get("languages") or {}
            if ready_dubs_map:
                st.success(
                    f"✅ **{len(ready_dubs_map)} Global Language Dub(s) Ready** "
                    f"({', '.join(ready_dubs_map.keys())}) — frame-locked `.m4a` audio + synced `.srt` captions + localized SEO metadata!"
                )

                # Pick target video on the selected channel (auto-filled after Publish, or pick from recent channel videos!)
                vid_pick_map_s4: Dict[str, str] = {}
                if default_target_vid:
                    vid_pick_map_s4[f"✅ Current Project Video ({default_target_vid})"] = default_target_vid
                for rv in (recent_ch_videos or []):
                    rvid = str(rv.get("video_id") or "").strip()
                    rtit = str(rv.get("title") or rvid).strip()[:52]
                    if rvid and rvid not in vid_pick_map_s4.values():
                        vid_pick_map_s4[f"📺 {rtit} ({rvid})"] = rvid

                push_vid_key = f"s4_dub_push_vid_{pid}"
                if vid_pick_map_s4:
                    picked_v_lbl = st.selectbox(
                        f"🎬 Select Video on {target_ch_display} for Localizations & Audio Dubs:",
                        options=list(vid_pick_map_s4.keys()) + ["✏️ Enter Video ID Manually"],
                        index=0,
                        key=f"s4_dub_pick_vid_{active_ch_id_s4}_{pid}",
                    )
                    if picked_v_lbl != "✏️ Enter Video ID Manually":
                        st.session_state[push_vid_key] = vid_pick_map_s4[picked_v_lbl]

                push_c1, push_c2 = st.columns([1.0, 1.3])
                with push_c1:
                    push_vid_in = st.text_input(
                        "Target YouTube Video ID:",
                        value=st.session_state.get(push_vid_key, default_target_vid),
                        placeholder="Auto-fills after Publish (or paste video ID)",
                        key=push_vid_key,
                    )
                resolved_dub_vid = (push_vid_in or "").strip()
                studio_mla_url = (
                    f"https://studio.youtube.com/video/{resolved_dub_vid}/translations"
                    if resolved_dub_vid
                    else ch_studio_lang_url
                )

                # Row 1: 1-Click ZIP download + Generate Localized Thumbnails + YouTube Studio MLA Direct Link
                act_d1, act_d2, act_d3 = st.columns([1.2, 1.0, 1.1])
                with act_d1:
                    zip_raw_s4 = str(dub_manifest_s4.get("zip_path") or "").strip()
                    zip_p_s4 = Path(zip_raw_s4) if zip_raw_s4 else None
                    if zip_p_s4 is not None and zip_p_s4.is_file() and zip_p_s4.stat().st_size > 256:
                        st.download_button(
                            f"⬇️ Download Pack ZIP ({len(ready_dubs_map)} langs · .m4a + .srt + Thumbs)",
                            data=zip_p_s4.read_bytes(),
                            file_name=f"OMNI_DUB_PACK_{sanitize_slug(a1.topic, 28)}.zip",
                            mime="application/zip",
                            use_container_width=True,
                            key=f"s4_dl_dub_zip_{pid}",
                        )
                    else:
                        st.caption("📦 Complete Dub Pack ZIP will appear once all selected languages finish.")
                with act_d2:
                    if st.button(
                        f"🖼️ Generate / Refresh {len(ready_dubs_map)} Localized Thumbnails ($0)",
                        use_container_width=True,
                        disabled=is_dubbing_s4,
                        key=f"s4_btn_gen_dub_thumbs_{pid}",
                    ):
                        with st.spinner(f"Rendering {len(ready_dubs_map)} crisp 1280×720 localized thumbnails..."):
                            generate_localized_thumbnails_for_dub_pack(
                                a1,
                                a3,
                                dub_manifest_s4,
                                list(ready_dubs_map.keys()),
                                force_regenerate=True,
                                indian_style=str(dub_indian_style_s4),
                                config=cfg,
                            )
                        st.toast("Localized thumbnails rendered & added to ZIP pack!", icon="🖼️")
                        st.rerun()
                with act_d3:
                    st.link_button(
                        f"🎧 Upload Dubs & Thumbs in Studio ({target_ch_display})",
                        url=studio_mla_url,
                        use_container_width=True,
                    )

                with push_c2:
                    st.markdown("<div style='height:28px;'></div>", unsafe_allow_html=True)
                    if st.button(
                        f"🚀 Push Localized Titles, Descriptions & .SRT Captions to {target_ch_display} ({len(ready_dubs_map)} langs)",
                        use_container_width=True,
                        disabled=(creds is None or not resolved_dub_vid),
                        key=f"s4_btn_push_locs_{pid}",
                    ):
                        with st.spinner("Pushing localized Titles, Descriptions & .srt Captions via YouTube Data API v3..."):
                            push_res = push_youtube_localizations_and_captions(
                                resolved_dub_vid,
                                dub_manifest_s4,
                                default_language=infer_youtube_default_language(a1.language_tone),
                                channel_id=active_ch_id_s4 or None,
                                config=cfg,
                                db=db,
                            )
                        if push_res.get("ok"):
                            st.success(f"✅ {push_res['message']}")
                        else:
                            st.warning(f"⚠️ {push_res.get('message', 'Localization push could not complete.')}")

                from backend.studio_dub_uploader import (
                    is_external_chrome_available as _s4_chrome_avail,
                    launch_studio_chrome_login as _s4_chrome_login,
                    upload_pending_studio_dubs as _s4_upload_dubs,
                )

                if _s4_chrome_avail():
                    _s4_auto_key = f"studio_chrome_dub_{pid}"
                    _s4_auto_run = worker.is_running(_s4_auto_key)
                    _ac1, _ac2 = st.columns([2.2, 1.0])
                    with _ac1:
                        if st.button(
                            "⏳ Auto-Uploading via External Chrome..." if _s4_auto_run else f"🤖 Auto-Upload All .M4A Dubs, .SRT & Thumbnails via External Chrome ($0 Quota · {len(ready_dubs_map)} langs)",
                            type="primary",
                            use_container_width=True,
                            disabled=(_s4_auto_run or not resolved_dub_vid),
                            key=f"s4_btn_chrome_auto_dub_{pid}",
                        ):
                            st.session_state.pop("_sb_studio_pending_cache", None)

                            def _run_s4_chrome_dub() -> Dict[str, Any]:
                                def _cb_s4(p_i: int, m_i: str) -> None:
                                    worker.set_task_progress(_s4_auto_key, p_i, m_i)

                                return _s4_upload_dubs(
                                    project_id=pid,
                                    video_id_override=resolved_dub_vid,
                                    config=cfg,
                                    db=db,
                                    progress_cb=_cb_s4,
                                )

                            worker.submit_task(
                                task_key=_s4_auto_key,
                                project_id=pid,
                                job_type="studio_dub_upload",
                                label=f"Studio Chrome Dub Upload ({pid})",
                                fn=_run_s4_chrome_dub,
                                persist_job=False,
                            )
                            st.toast("Launching external Chrome to upload .m4a dubs, .srt & thumbnails!", icon="🤖")
                            st.rerun()
                    with _ac2:
                        if st.button(
                            "🔑 Sign In External Chrome (1-Time)",
                            use_container_width=True,
                            disabled=_s4_auto_run,
                            key=f"s4_btn_chrome_login_{pid}",
                        ):
                            with st.spinner("Opening external Chrome on studio.youtube.com — complete Google Sign-In once..."):
                                _lr4 = _s4_chrome_login(timeout_sec=240)
                            if _lr4.get("ok"):
                                st.success("✅ External Chrome profile signed in!")
                            else:
                                st.warning(str(_lr4.get("message") or _lr4.get("error") or "Sign-in incomplete."))
                    if _s4_auto_run:
                        _p4 = getattr(worker, "get_task_progress", lambda _k: None)(_s4_auto_key) or {}
                        st.progress(max(0.02, min(1.0, max(2, int(_p4.get("pct") or 5)) / 100.0)))
                        st.caption(str(_p4.get("message") or "Uploading dubs in external Chrome..."))
                        time.sleep(2.0)
                        st.rerun()
                    else:
                        _r4 = getattr(worker, "get_task_result", lambda _k: None)(_s4_auto_key)
                        if isinstance(_r4, dict):
                            if _r4.get("ok"):
                                st.success(f"✅ {_r4.get('message', 'Uploaded all dubs, subtitles & thumbnails!')}")
                            elif _r4.get("needs_login"):
                                st.warning("🔑 Click **Sign In External Chrome (1-Time)** first so your persistent Chrome profile is logged into YouTube Studio.")
                            elif _r4.get("error"):
                                st.warning(f"⚠️ {_r4['error']}")

                ready_thumb_items = [
                    (lc, entry, Path(str(entry.get("thumbnail_path") or "").strip()))
                    for lc, entry in ready_dubs_map.items()
                    if str(entry.get("thumbnail_path") or "").strip()
                    and Path(str(entry.get("thumbnail_path") or "").strip()).is_file()
                ]
                if ready_thumb_items:
                    with st.expander(f"🖼️ Localized YouTube Thumbnails Gallery ({len(ready_thumb_items)} ready — upload in Studio's Thumbnail column)", expanded=False):
                        t_cols = st.columns(3)
                        for ti, (tlc, tentry, tp) in enumerate(ready_thumb_items):
                            with t_cols[ti % 3]:
                                st.image(str(tp), caption=f"{tentry.get('label', tlc)} · {tentry.get('thumbnail_headline', '')}", use_container_width=True)
                                st.download_button(
                                    f"⬇️ {tlc}_thumb.jpg",
                                    data=tp.read_bytes(),
                                    file_name=tp.name,
                                    mime="image/jpeg",
                                    use_container_width=True,
                                    key=f"s4_dl_gal_thumb_{pid}_{tlc}",
                                )

                with st.expander(f"🎧 Preview & Download Individual Language Dubs ({len(ready_dubs_map)})", expanded=False):
                    for lcode, entry in ready_dubs_map.items():
                        tr_badge = "⚠️ Fallback English" if entry.get("translated_by") == "source_passthrough_offline" else "✅ Translated"
                        st.markdown(
                            f"**{entry.get('label', lcode)}** (`{entry.get('youtube_code', lcode)}` · {entry.get('duration_sec', 0)}s · {tr_badge} · `{entry.get('voice_engine', 'edge_tts')}`)"
                        )
                        st.caption(f"**Title:** {entry.get('title', '')}")
                        m4a_raw = str(entry.get("m4a_path") or "").strip()
                        srt_raw = str(entry.get("srt_path") or "").strip()
                        th_raw = str(entry.get("thumbnail_path") or "").strip()
                        rmp4_raw = str(entry.get("remux_mp4_path") or "").strip()
                        m4a_p = Path(m4a_raw) if m4a_raw else None
                        srt_p = Path(srt_raw) if srt_raw else None
                        th_p = Path(th_raw) if th_raw else None
                        rmp4_p = Path(rmp4_raw) if rmp4_raw else None
                        has_m4a = bool(m4a_p is not None and m4a_p.is_file())
                        has_srt = bool(srt_p is not None and srt_p.is_file())
                        has_th = bool(th_p is not None and th_p.is_file())
                        has_rmp4 = bool(rmp4_p is not None and rmp4_p.is_file())
                        if has_th and th_p is not None:
                            st.image(str(th_p), width=320)
                        if has_m4a and m4a_p is not None:
                            st.audio(m4a_p.read_bytes(), format="audio/mp4")
                        n_dl = 2 + (1 if has_th else 0) + (1 if has_rmp4 else 0)
                        dl_cols = st.columns(n_dl)
                        c_idx = 0
                        with dl_cols[c_idx]:
                            if has_m4a and m4a_p is not None:
                                st.download_button(
                                    f"⬇️ {lcode}.m4a (Audio)",
                                    data=m4a_p.read_bytes(),
                                    file_name=m4a_p.name,
                                    mime="audio/mp4",
                                    use_container_width=True,
                                    key=f"s4_dl_m4a_{pid}_{lcode}",
                                )
                        c_idx += 1
                        with dl_cols[c_idx]:
                            if has_srt and srt_p is not None:
                                st.download_button(
                                    f"⬇️ {lcode}.srt (Captions)",
                                    data=srt_p.read_bytes(),
                                    file_name=srt_p.name,
                                    mime="text/plain",
                                    use_container_width=True,
                                    key=f"s4_dl_srt_{pid}_{lcode}",
                                )
                        if has_th and th_p is not None:
                            c_idx += 1
                            with dl_cols[c_idx]:
                                st.download_button(
                                    f"⬇️ {lcode}_thumb.jpg",
                                    data=th_p.read_bytes(),
                                    file_name=th_p.name,
                                    mime="image/jpeg",
                                    use_container_width=True,
                                    key=f"s4_dl_th_{pid}_{lcode}",
                                )
                        if has_rmp4 and rmp4_p is not None:
                            c_idx += 1
                            with dl_cols[c_idx]:
                                st.download_button(
                                    f"⬇️ {lcode}.mp4 (Video)",
                                    data=rmp4_p.read_bytes(),
                                    file_name=rmp4_p.name,
                                    mime="video/mp4",
                                    use_container_width=True,
                                    key=f"s4_dl_mp4_{pid}_{lcode}",
                                )
                        st.divider()

        # ======================================================================
        # NEXT STEP CARD -> STEP 05 · UPLOAD TO META (FACEBOOK & INSTAGRAM)
        # ======================================================================
        _s4_meta_dests = db.list_meta_destinations()
        _s4_mapped_dest = db.get_meta_destination_for_youtube_channel(active_ch_id_s4) if active_ch_id_s4 else None
        _s4_meta_hist = db.list_meta_publish_records(project_id=pid, limit=20)
        _s4_fb_ok = any(m.get("platform") == "facebook" and m.get("status") != "failed" for m in _s4_meta_hist)
        _s4_ig_ok = any(m.get("platform") == "instagram" and m.get("status") != "failed" for m in _s4_meta_hist)
        with st.container(border=True):
            st.markdown("#### 📘📸 Next Step: Step 05 · Upload to Meta (Facebook & Instagram)")
            if _s4_mapped_dest:
                _ig_lbl = f" + IG `@{_s4_mapped_dest['ig_username']}`" if _s4_mapped_dest.get("ig_username") else ""
                _st_lbl = f" · 📘 FB {'✅' if _s4_fb_ok else 'Pending'} · 📸 IG {'✅' if _s4_ig_ok else 'Pending'}"
                st.caption(f"Mapped target: **{_s4_mapped_dest.get('fb_page_name') or _s4_mapped_dest['label']}**{_ig_lbl}{_st_lbl}")
            else:
                st.caption(f"{len(_s4_meta_dests)} Meta Page(s) connected. Open Step 05 to connect/map a Facebook Page & Instagram account.")
            if st.button(
                "➡️ Continue to Step 05 · Upload to Meta (FB & IG)",
                type="primary",
                use_container_width=True,
                key=f"s4_go_step5_meta_{pid}",
            ):
                st.session_state["omni_step"] = 5
                db.update_project_stage(pid, current_step=5)
                st.rerun()

        if any_uploading:
            st.caption("Uploading in the background — updating live every 1.5 seconds...")
            time.sleep(1.5)
            st.rerun()

        if pub_logs:
            with st.expander("📋 Recent Uploads", expanded=False):
                st.dataframe(pub_logs, use_container_width=True, hide_index=True)

        st.markdown("---")
        if st.button("➕ Start a New Video Project", use_container_width=True, key=f"s4_new_proj_{pid}"):
            _reset_workspace()
            st.rerun()


# ==============================================================================
# STEP 5 — UPLOAD TO META (FACEBOOK LONG VIDEO, FB REELS & INSTAGRAM REELS)
# ==============================================================================
elif step == 5:
    from backend.meta_publisher import (
        REQUIRED_META_SCOPES,
        build_meta_caption,
        discover_and_save_meta_pages,
        format_meta_streamlit_secret_toml,
        load_meta_app_credentials,
        publish_project_to_meta,
        save_manual_meta_destination,
        verify_meta_destination,
    )

    st.markdown(
        '<div class="omni-eyebrow"><span class="omni-eyebrow-dot"></span>CROSS-POST TO META · STEP 05</div>'
        '<h2 class="omni-section-h2">Upload to Meta (Facebook &amp; Instagram)<span class="accent-dot">.</span></h2>'
        '<div class="omni-section-sub">Cross-post rendered or already-uploaded videos to your Facebook Page (16:9 Long + Reels) and Instagram Business Reels.</div>',
        unsafe_allow_html=True,
    )

    a1_data = st.session_state.get("agent1_output")
    a3_data = st.session_state.get("agent3_output")
    pid = st.session_state.get("omni_project_id") or ""
    meta_dests = db.list_meta_destinations()
    saved_app_id, saved_app_secret = load_meta_app_credentials(db)
    connected_chs_s5 = list_connected_youtube_channels(cfg, db)
    active_ch_id_s5 = str(st.session_state.get("omni_channel_id") or "")
    target_ch_display_s5 = str(st.session_state.get("omni_channel_title") or "YouTube")

    if a1_data and a3_data and pid:
        a1 = Agent1Output.model_validate(a1_data)
        a3 = Agent3Output.model_validate(a3_data)
        _mctx = _resolve_step4_5_publish_context(pid, a1, a3)
        active_ch_id_s5 = _mctx["active_ch_id"]
        target_ch_display_s5 = _mctx["target_ch_display"]
        connected_chs_s5 = _mctx["connected_chs"]
    else:
        a1 = None
        a3 = None
        _mctx = None

    mapped_dest = db.get_meta_destination_for_youtube_channel(active_ch_id_s5) if active_ch_id_s5 else None
    key_sfx = pid or "global"

    with st.container(border=True):
        with st.expander(
            f"🔗 Connect & Map Meta (Facebook Pages + Instagram Business) · {len(meta_dests)} connected",
            expanded=(len(meta_dests) == 0),
        ):
            m_tab_auto, m_tab_man, m_tab_map, m_tab_sec = st.tabs([
                "✨ Auto-Discover All Pages & IG Accounts",
                "🔑 Manual Page / System User Token",
                f"🗺️ Channel Mappings ({len(meta_dests)})",
                "☁️ Staging Secrets (.toml)",
            ])

            has_saved_meta_tok = bool((db.get_setting("meta_user_access_token", "") or "").strip())

            with m_tab_auto:
                if has_saved_meta_tok:
                    if st.button(
                        "🔄 Re-Sync Saved Meta Account (Pull New FB Pages & Linked Instagram)",
                        type="primary",
                        use_container_width=True,
                        key=f"meta_resync_saved_{key_sfx}",
                    ):
                        try:
                            with st.spinner("Re-syncing Facebook Pages & linked Instagram Business accounts..."):
                                d_res = discover_and_save_meta_pages(
                                    "",
                                    yt_channels=connected_chs_s5,
                                    db=db,
                                )
                            st.success(f"✅ Synced **{d_res.get('pages_found', 0)}** Facebook Page(s) & linked Instagram accounts!")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Meta re-sync failed: {exc}")
                    st.divider()
                st.info(
                    "**3-Step Setup (One-Time for All 5 Channels):**\n"
                    "1. Link your Instagram Business account(s) to their respective Facebook Pages in **Meta Business Suite** (`business.facebook.com`).\n"
                    "2. Open **Meta Graph API Explorer** (`developers.facebook.com/tools/explorer/`) with your Meta App, select permissions: "
                    f"`{', '.join(REQUIRED_META_SCOPES)}, business_management`, and generate a **User Access Token**.\n"
                    "3. Paste your token below (add App ID & App Secret to auto-upgrade to **never-expiring Page Access Tokens**!)."
                )
                ma1, ma2 = st.columns(2)
                with ma1:
                    meta_app_id_in = st.text_input("Meta App ID (optional — for never-expiring tokens):", value=saved_app_id, key=f"meta_app_id_{key_sfx}")
                with ma2:
                    meta_app_sec_in = st.text_input("Meta App Secret (optional):", value=saved_app_secret, type="password", key=f"meta_app_sec_{key_sfx}")
                meta_user_tok_in = st.text_input(
                    "Meta User Access Token:",
                    type="password",
                    placeholder="EAA...",
                    key=f"meta_user_tok_{key_sfx}",
                )
                if st.button("🔍 Auto-Discover All FB Pages & Instagram Accounts", type="primary", use_container_width=True, key=f"meta_disc_btn_{key_sfx}"):
                    if not meta_user_tok_in.strip():
                        st.warning("Paste a Meta User Access Token first.")
                    else:
                        try:
                            with st.spinner("Discovering your Facebook Pages & linked Instagram Business accounts..."):
                                d_res = discover_and_save_meta_pages(
                                    meta_user_tok_in.strip(),
                                    app_id=meta_app_id_in.strip(),
                                    app_secret=meta_app_sec_in.strip(),
                                    yt_channels=connected_chs_s5,
                                    db=db,
                                )
                            ll_note = " (upgraded to long-lived / never-expiring Page tokens!)" if d_res.get("upgraded_long_lived") else ""
                            st.success(f"✅ Discovered & saved **{d_res.get('pages_found', 0)}** Facebook Page(s){ll_note}!")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Meta discovery failed: {exc}")

            with m_tab_man:
                st.caption("Ideal for a **Meta Business Suite System User Token** or linking a single Page + Instagram ID manually.")
                mm1, mm2 = st.columns(2)
                with mm1:
                    man_lbl = st.text_input("Brand / Page Label:", value=target_ch_display_s5, key=f"meta_man_lbl_{key_sfx}")
                    man_fb_id = st.text_input("Facebook Page ID (numeric):", placeholder="e.g. 109876543210123", key=f"meta_man_fbid_{key_sfx}")
                    man_fb_tok = st.text_input("Page / System User Access Token:", type="password", placeholder="EAA...", key=f"meta_man_tok_{key_sfx}")
                with mm2:
                    man_ig_id = st.text_input("Instagram Business Account ID (optional):", placeholder="e.g. 17841400000000000", key=f"meta_man_igid_{key_sfx}")
                    man_ig_user = st.text_input("Instagram @Handle (optional):", placeholder="@dharmagathaepic", key=f"meta_man_iguser_{key_sfx}")
                    yt_map_opts = {"(Not Mapped)": ""}
                    for _ych in connected_chs_s5:
                        yt_map_opts[_format_channel_label(_ych, with_icon=False)] = _ych.get("channel_id") or ""
                    man_yt_lbl = st.selectbox(
                        "Map to YouTube Channel:",
                        options=list(yt_map_opts.keys()),
                        index=next((i for i, v in enumerate(yt_map_opts.values()) if v == active_ch_id_s5), 0),
                        key=f"meta_man_yt_{key_sfx}",
                    )
                if st.button("💾 Save Facebook & Instagram Destination", use_container_width=True, key=f"meta_man_save_{key_sfx}"):
                    try:
                        save_manual_meta_destination(
                            label=man_lbl,
                            fb_page_id=man_fb_id,
                            fb_page_access_token=man_fb_tok,
                            youtube_channel_id=yt_map_opts.get(man_yt_lbl, ""),
                            ig_user_id=man_ig_id,
                            ig_username=man_ig_user,
                            db=db,
                        )
                        st.success(f"✅ Saved Meta destination **{man_lbl}**!")
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))

            with m_tab_map:
                if has_saved_meta_tok:
                    if st.button(
                        "🔄 Re-Sync New Pages & Linked Instagram Accounts",
                        use_container_width=True,
                        key=f"meta_resync_map_{key_sfx}",
                    ):
                        try:
                            with st.spinner("Syncing Facebook Pages & Instagram Business accounts..."):
                                d_res = discover_and_save_meta_pages("", yt_channels=connected_chs_s5, db=db)
                            st.toast(f"Synced {d_res.get('pages_found', 0)} Page(s)!", icon="✅")
                            st.rerun()
                        except Exception as exc:
                            st.error(f"Meta re-sync failed: {exc}")
                if not meta_dests:
                    st.caption("No Meta Pages connected yet. Use Auto-Discover or Manual Entry above.")
                else:
                    yt_opt_map = {"(Unmapped)": ""}
                    for _ych in connected_chs_s5:
                        yt_opt_map[_format_channel_label(_ych, with_icon=False)] = _ych.get("channel_id") or ""
                    yt_lbls = list(yt_opt_map.keys())
                    yt_vals = list(yt_opt_map.values())
                    for md in meta_dests:
                        did = md["id"]
                        mc1, mc2, mc3, mc4 = st.columns([2.2, 2.0, 0.9, 0.7])
                        with mc1:
                            ig_tag = f" · 📸 `@{md['ig_username']}`" if md.get("ig_username") else (f" · 📸 IG `{md['ig_user_id']}`" if md.get("ig_user_id") else " · *(no IG linked)*")
                            st.markdown(f"**📘 {md.get('fb_page_name') or md['label']}** (`{md.get('fb_page_id') or 'IG-only'}`){ig_tag}")
                        with mc2:
                            cur_yt = md.get("youtube_channel_id") or ""
                            cur_i = yt_vals.index(cur_yt) if cur_yt in yt_vals else 0
                            new_yt_lbl = st.selectbox(
                                "YouTube Mapping",
                                options=yt_lbls,
                                index=cur_i,
                                label_visibility="collapsed",
                                key=f"meta_map_sel_{did}_{key_sfx}",
                            )
                            if yt_opt_map[new_yt_lbl] != cur_yt:
                                db.map_meta_destination_to_youtube_channel(did, yt_opt_map[new_yt_lbl])
                                st.toast(f"Mapped {md['label']} → {new_yt_lbl}", icon="🗺️")
                                st.rerun()
                        with mc3:
                            if st.button("🩺 Test", key=f"meta_ver_{did}_{key_sfx}", use_container_width=True):
                                vres = verify_meta_destination(md)
                                if vres["ok"]:
                                    st.toast(f"OK! FB={'✅' if vres['fb_ok'] else '—'} · IG={'✅' if vres['ig_ok'] else '—'}", icon="✅")
                                else:
                                    st.error(" · ".join(vres.get("errors") or ["Verification failed"]))
                        with mc4:
                            if st.button("🗑️", key=f"meta_del_{did}_{key_sfx}", use_container_width=True):
                                db.delete_meta_destination(did)
                                st.rerun()

            with m_tab_sec:
                if not meta_dests:
                    st.caption("Connect a Meta Page first to export Streamlit Cloud (`staging`) Secrets.")
                else:
                    meta_toml = format_meta_streamlit_secret_toml(
                        meta_dests,
                        app_id=saved_app_id,
                        app_secret=saved_app_secret,
                    )
                    st.caption(
                        "Copy & paste into **Streamlit Cloud (`staging`) → Manage app → Settings → Secrets** "
                        "so your Facebook Page & Instagram connections persist automatically across cloud reboots."
                    )
                    st.code(meta_toml, language="toml")
                    st.download_button(
                        "⬇️ Download Meta Backup (.toml)",
                        data=meta_toml.encode("utf-8"),
                        file_name="omni_studio_meta_secrets.toml",
                        mime="text/plain",
                        use_container_width=True,
                        key=f"meta_dl_secrets_{key_sfx}",
                    )

        if not a1 or not a3 or not pid or _mctx is None:
            st.info("Finish rendering your video in **Step 03 · Studio** first, then return here to upload to Facebook & Instagram.")
            if st.button("⬅️ Back to Channel Dashboard", use_container_width=True, key="s5_back_ch"):
                st.session_state["omni_step"] = 0
                st.rerun()
        elif meta_dests:
            short_candidates = _mctx["short_candidates"]
            canonical_topic_title = _mctx["canonical_topic_title"]
            resolved_long_url = _mctx["resolved_long_url"]
            ch_country_s5 = _mctx["ch_country"]
            long_sched_rec = _mctx["long_sched_rec"]

            dest_opts = {}
            def_dest_idx = 0
            for di, md in enumerate(meta_dests):
                ig_part = f" + IG @{md['ig_username']}" if md.get("ig_username") else (f" + IG {md['ig_user_id']}" if md.get("ig_user_id") else "")
                d_lbl = f"📘 {md.get('fb_page_name') or md['label']}{ig_part}"
                dest_opts[d_lbl] = md
                if mapped_dest and md["id"] == mapped_dest["id"]:
                    def_dest_idx = di
            sel_dest_lbl = st.selectbox(
                "🎯 Target Facebook Page & Instagram Account:",
                options=list(dest_opts.keys()),
                index=def_dest_idx,
                key=f"meta_active_dest_{pid}",
            )
            active_meta_dest = dest_opts[sel_dest_lbl]
            has_fb_ready = bool(active_meta_dest.get("fb_page_id") and active_meta_dest.get("fb_page_access_token"))
            has_ig_ready = bool(active_meta_dest.get("ig_user_id") and (active_meta_dest.get("ig_access_token") or active_meta_dest.get("fb_page_access_token")))

            meta_pub_task_key = f"{pid}_meta_publish"
            is_meta_uploading = worker.is_running(meta_pub_task_key)
            _s5_proj_rec = db.get_project(pid) or {}
            _long_p_s5 = Path(a3.video_16x9_path) if getattr(a3, "video_16x9_path", "") else None
            _long_avail_s5, _long_src_s5 = has_local_or_cloud_media(_s5_proj_rec, _long_p_s5, "renders/OMNI_FINAL_16x9_1080p.mp4")
            _has_long_file = bool(_long_avail_s5)
            _cb_s5 = (_s5_proj_rec.get("agent3_data") or {}).get("cloud_backup") or {}
            _long_cloud_sz = (
                ((_cb_s5.get("gcs") or {}).get("objects") or {}).get("renders/OMNI_FINAL_16x9_1080p.mp4", {}).get("size")
                or ((_cb_s5.get("gdrive") or {}).get("files") or {}).get("renders/OMNI_FINAL_16x9_1080p.mp4", {}).get("size")
                or 0
            )
            _long_mb = (_safe_file_size(_long_p_s5) / (1024 * 1024)) if (_long_src_s5 == "local") else (
                float(_long_cloud_sz) / (1024 * 1024)
            )
            if _long_avail_s5 and _long_src_s5 != "local":
                st.caption(f"☁️ 16:9 video stored in **{_long_src_s5.upper()}** — Meta will pull directly from cloud!")

            def _make_meta_progress_cb(job_label: str) -> Any:
                def _cb(pct: int, msg: str) -> None:
                    try:
                        _set_p = getattr(worker, "set_task_progress", None)
                        if callable(_set_p):
                            _set_p(meta_pub_task_key, pct, msg)
                    except Exception:
                        pass
                    try:
                        db.upsert_job(
                            job_id=meta_pub_task_key,
                            project_id=pid,
                            job_type="meta_publish",
                            label=job_label,
                            scene_index=0,
                            status="running" if int(pct) < 100 else "completed",
                            progress_pct=max(0, min(100, int(pct))),
                            message=str(msg or "")[:300],
                        )
                    except Exception:
                        pass
                return _cb

            if is_meta_uploading:
                _mp_prog = getattr(worker, "get_task_progress", lambda _k: None)(meta_pub_task_key)
                _mp_pct = int((_mp_prog or {}).get("pct") or 0)
                _mp_msg = str((_mp_prog or {}).get("message") or "")
                _mp_elapsed = float((_mp_prog or {}).get("elapsed_sec") or 0.0)
                if not _mp_msg:
                    _db_job = next((j for j in db.get_project_jobs(pid) if j.get("job_id") == meta_pub_task_key), None)
                    if _db_job:
                        _mp_pct = int(_db_job.get("progress_pct") or _mp_pct)
                        _mp_msg = str(_db_job.get("message") or "")
                with st.container(border=True):
                    _el_lbl = f" · {int(_mp_elapsed)}s elapsed" if _mp_elapsed >= 1.0 else ""
                    st.markdown(f"#### ⏳ Uploading to Meta ({max(2, _mp_pct)}%){_el_lbl}")
                    st.progress(max(0.02, min(1.0, max(2, _mp_pct) / 100.0)))
                    st.caption(_mp_msg or f"Streaming media to Facebook / Instagram ({_long_mb:.0f} MB 16:9 file takes a few minutes on broadband)...")
            elif worker.get_task_error(meta_pub_task_key):
                st.error(f"Meta Publish Error: {worker.get_task_error(meta_pub_task_key)}")
            else:
                _mp_res = getattr(worker, "get_task_result", lambda _k: None)(meta_pub_task_key)
                if isinstance(_mp_res, dict) and _mp_res.get("errors"):
                    st.error("Meta upload finished with errors: " + " · ".join(f"{k}: {v}" for k, v in _mp_res["errors"].items()))
                elif isinstance(_mp_res, dict) and _mp_res.get("published"):
                    st.success(f"✅ Meta upload complete! Published {len(_mp_res['published'])} item(s).")

            # One-Click Full Meta Pack (All FB & IG Reels first, then FB Long, skipping already-posted)
            _valid_reels_cnt = sum(
                1 for c in short_candidates
                if has_local_or_cloud_media(
                    _s5_proj_rec,
                    c.get("path"),
                    infer_media_rel_key(c.get("path"), _s5_proj_rec) if c.get("path") else "renders/OMNI_SHORTS_9x16.mp4",
                )[0]
            )
            with st.container(border=True):
                st.markdown("#### 🚀 One-Click Full Meta Pack")
                _pack_parts = []
                if has_fb_ready and _valid_reels_cnt:
                    _pack_parts.append(f"{_valid_reels_cnt}× FB Reels")
                if has_ig_ready and _valid_reels_cnt:
                    _pack_parts.append(f"{_valid_reels_cnt}× IG Reels")
                if has_fb_ready and _has_long_file:
                    _pack_parts.append(f"1× FB 16:9 Long ({_long_mb:.0f} MB)")
                st.caption(
                    f"Uploads **{' + '.join(_pack_parts) or 'nothing ready'}** to **{active_meta_dest.get('fb_page_name') or active_meta_dest['label']}**"
                    + (f" & **`@{active_meta_dest['ig_username']}`**" if active_meta_dest.get("ig_username") else "")
                    + " — Reels upload first, skipping any item already posted."
                )
                if st.button(
                    "🚀 Publish Full Meta Pack (FB Long + All FB & IG Reels)",
                    type="primary",
                    use_container_width=True,
                    disabled=(is_meta_uploading or not _pack_parts),
                    key=f"meta_btn_full_pack_{pid}",
                ):
                    worker.submit_task(
                        task_key=meta_pub_task_key,
                        project_id=pid,
                        job_type="meta_publish",
                        label="Full Meta Pack Upload",
                        fn=publish_project_meta_pack,
                        kwargs=dict(
                            project_id=pid,
                            destination=active_meta_dest,
                            db=db,
                            fb_mode="published",
                            skip_existing=True,
                            detail_progress_cb=_make_meta_progress_cb("Full Meta Pack Upload"),
                        ),
                        persist_job=True,
                    )
                    st.toast("Started Full Meta Pack upload (FB + IG)!", icon="🚀")
                    st.rerun()

            m_pub_tabs = st.tabs([
                "🎬 Publish Individual Reel (Facebook + Instagram 9:16)",
                "📺 Publish Long Video (Facebook Page 16:9)",
            ])

            with m_pub_tabs[0]:
                reel_pick_lbl = st.selectbox(
                    "📱 Choose 9:16 Vertical Short / Reel to Publish:",
                    options=[c["label"] for c in short_candidates],
                    index=0,
                    key=f"meta_reel_pick_{pid}",
                )
                reel_pick_obj = next(c for c in short_candidates if c["label"] == reel_pick_lbl)
                reel_file_p: Optional[Path] = reel_pick_obj.get("path")
                reel_meta_title = resolve_guaranteed_short_title(
                    reel_pick_obj.get("default_title", ""),
                    fallback_title=canonical_topic_title,
                    topic=a1.topic,
                    suffix_tag="",
                )
                default_reel_cap = build_meta_caption(
                    title=reel_meta_title,
                    description=a1.short_hook_script or a1.seo_description[:400],
                    tags=list(a1.tags or []),
                    linked_youtube_url=resolved_long_url or "",
                    is_reel=True,
                )
                meta_reel_caption = st.text_area(
                    "📝 Reels Caption & Hashtags (used for FB & IG):",
                    value=default_reel_cap,
                    height=130,
                    key=f"meta_reel_cap_{pid}",
                )
                rc1, rc2, rc3 = st.columns([1.2, 1.2, 1.4])
                with rc1:
                    pub_to_fb_reel = st.checkbox("📘 Publish Facebook Reel", value=has_fb_ready, disabled=not has_fb_ready, key=f"meta_chk_fbreel_{pid}")
                with rc2:
                    pub_to_ig_reel = st.checkbox("📸 Publish Instagram Reel", value=has_ig_ready, disabled=not has_ig_ready, key=f"meta_chk_igreel_{pid}")
                    ig_share_feed = st.checkbox("Show IG Reel on Profile Grid", value=True, disabled=not pub_to_ig_reel, key=f"meta_ig_feed_{pid}")
                with rc3:
                    fb_reel_mode = st.selectbox(
                        "📘 FB Reel State:",
                        options=["published", "scheduled", "draft"],
                        format_func=lambda v: {"published": "🌍 Publish Now", "scheduled": "📅 Schedule (FB)", "draft": "📝 Save as Draft (FB)"}[v],
                        key=f"meta_fbreel_mode_{pid}",
                    )
                    fb_reel_sched_iso: Optional[str] = None
                    if fb_reel_mode == "scheduled":
                        reel_slot_i = next(
                            (i_r for i_r, c in enumerate(short_candidates) if c["label"] == reel_pick_lbl),
                            0,
                        )
                        meta_reel_sched_rec = get_recommended_publish_schedule(
                            active_ch_id_s5,
                            target_ch_display_s5,
                            country=ch_country_s5,
                            language_tone=a1.language_tone,
                            niche=a1.niche,
                            is_short=True,
                            short_slot_index=reel_slot_i,
                        )
                        fb_reel_sched_iso = st.text_input(
                            f"Schedule ISO UTC (Default: {meta_reel_sched_rec['local_time_label']} / {meta_reel_sched_rec['time_ist_str']} IST):",
                            value=meta_reel_sched_rec["utc_iso"],
                            key=f"meta_fbreel_sched_{active_ch_id_s5}_{pid}_{reel_slot_i}",
                        ).strip() or None

                chosen_reel_targets = ([] if not pub_to_fb_reel else ["fb_reel"]) + ([] if not pub_to_ig_reel else ["ig_reel"])
                _reel_rel_s5 = infer_media_rel_key(reel_file_p, _s5_proj_rec) if reel_file_p else "renders/OMNI_SHORTS_9x16.mp4"
                _reel_avail_s5, _reel_src_s5 = has_local_or_cloud_media(_s5_proj_rec, reel_file_p, _reel_rel_s5)
                if st.button(
                    f"🚀 Publish 9:16 Reel to {' & '.join([('Facebook' if t == 'fb_reel' else 'Instagram') for t in chosen_reel_targets]) or 'Meta'}",
                    type="secondary",
                    use_container_width=True,
                    disabled=(is_meta_uploading or not chosen_reel_targets or not _reel_avail_s5),
                    key=f"meta_btn_pub_reels_{pid}",
                ):
                    worker.submit_task(
                        task_key=meta_pub_task_key,
                        project_id=pid,
                        job_type="meta_publish",
                        label="Meta Reels Upload",
                        fn=publish_project_to_meta,
                        kwargs=dict(
                            project_id=pid,
                            destination=active_meta_dest,
                            targets=chosen_reel_targets,
                            reel_video_path=reel_file_p,
                            title=reel_meta_title,
                            reel_caption=meta_reel_caption,
                            publish_mode=fb_reel_mode,
                            scheduled_publish_at_iso=fb_reel_sched_iso,
                            ig_share_to_feed=bool(ig_share_feed),
                            db=db,
                            progress_cb=_make_meta_progress_cb("Meta Reels Upload"),
                        ),
                        persist_job=True,
                    )
                    st.toast("Started Facebook / Instagram Reels upload!", icon="🚀")
                    st.rerun()

            with m_pub_tabs[1]:
                fb_long_p = Path(a3.video_16x9_path) if getattr(a3, "video_16x9_path", "") else None
                fb_thumb_p = Path(a3.thumbnail_16x9_path) if getattr(a3, "thumbnail_16x9_path", "") else None
                if not has_fb_ready:
                    st.warning("Connect a Facebook Page above to publish 16:9 Long Videos.")
                elif not _has_long_file:
                    st.info("This project is Short-Only (9:16). Use the **Publish Individual Reel** tab for Facebook & Instagram Reels.")
                else:
                    fb_long_title = st.text_input(
                        "Facebook Long Video Title:",
                        value=a1.selected_title or a1.topic,
                        key=f"meta_fblong_title_{pid}",
                    )
                    default_fb_long_desc = build_meta_caption(
                        title="",
                        description=(a1.seo_description or "") + (f"\n\n⏱️ CHAPTERS:\n{a3.exact_chapters_text}" if a3.exact_chapters_text else ""),
                        tags=list(a1.tags or []),
                        linked_youtube_url=resolved_long_url or "",
                        is_reel=False,
                    )
                    fb_long_desc = st.text_area(
                        "Facebook Video Description & Chapters:",
                        value=default_fb_long_desc,
                        height=140,
                        key=f"meta_fblong_desc_{pid}",
                    )
                    fl1, fl2 = st.columns(2)
                    with fl1:
                        fb_long_mode = st.selectbox(
                            "📘 Facebook Visibility:",
                            options=["published", "scheduled", "draft"],
                            format_func=lambda v: {"published": "🌍 Publish Now", "scheduled": "📅 Schedule", "draft": "📝 Save as Draft"}[v],
                            key=f"meta_fblong_mode_{pid}",
                        )
                    with fl2:
                        fb_attach_thumb = st.checkbox(
                            "🖼️ Attach 16:9 Cover Thumbnail",
                            value=(_safe_file_size(fb_thumb_p) > 4096),
                            key=f"meta_fblong_thumb_{pid}",
                        )
                    fb_long_sched_iso: Optional[str] = None
                    if fb_long_mode == "scheduled":
                        fb_long_sched_iso = st.text_input(
                            f"Schedule ISO UTC (Default: {long_sched_rec['local_time_label']} / {long_sched_rec['time_ist_str']} IST):",
                            value=long_sched_rec["utc_iso"],
                            key=f"meta_fblong_sched_{active_ch_id_s5}_{pid}",
                        ).strip() or None
                    if st.button(
                        f"🚀 Publish 16:9 Long Video to {active_meta_dest.get('fb_page_name') or 'Facebook Page'}",
                        type="secondary",
                        use_container_width=True,
                        disabled=is_meta_uploading,
                        key=f"meta_btn_pub_long_{pid}",
                    ):
                        worker.submit_task(
                            task_key=meta_pub_task_key,
                            project_id=pid,
                            job_type="meta_publish",
                            label="Facebook 16:9 Upload",
                            fn=publish_project_to_meta,
                            kwargs=dict(
                                project_id=pid,
                                destination=active_meta_dest,
                                targets=["fb_long"],
                                long_video_path=fb_long_p,
                                thumbnail_16x9_path=fb_thumb_p if fb_attach_thumb else None,
                                title=fb_long_title,
                                long_description=fb_long_desc,
                                publish_mode=fb_long_mode,
                                scheduled_publish_at_iso=fb_long_sched_iso,
                                db=db,
                                progress_cb=_make_meta_progress_cb("Facebook 16:9 Upload"),
                            ),
                            persist_job=True,
                        )
                        st.toast("Started Facebook 16:9 Long Video upload (Google Drive → Meta)!", icon="🚀")
                        st.rerun()

            meta_pub_history = db.list_meta_publish_records(project_id=pid, limit=15)
            if meta_pub_history:
                with st.expander(f"📋 Facebook & Instagram Publish History ({len(meta_pub_history)})", expanded=True):
                    for mh in meta_pub_history:
                        ico = "📸" if mh.get("platform") == "instagram" else "📘"
                        st_ico = "✅" if mh.get("status") != "failed" else "❌"
                        link_txt = f" · [Open Post]({mh['permalink']})" if mh.get("permalink") else ""
                        err_txt = f" — `{mh['error_text'][:140]}`" if mh.get("error_text") else ""
                        st.markdown(
                            f"{st_ico} {ico} **{mh.get('platform','').title()} {mh.get('format_type','').replace('_',' ').title()}** "
                            f"(`{mh.get('status')}`){link_txt}{err_txt}"
                        )

            if is_meta_uploading:
                st.caption("Uploading to Meta in the background — updating live every 1.5 seconds...")
                time.sleep(1.5)
                st.rerun()

    st.markdown("---")
    fb1, fb2 = st.columns(2)
    with fb1:
        if st.button("⬅️ Back to Step 04 · YouTube", use_container_width=True, key=f"s5_back_s4_{key_sfx}"):
            st.session_state["omni_step"] = 4
            if pid:
                db.update_project_stage(pid, current_step=4)
            st.rerun()
    with fb2:
        if st.button("➕ Start a New Video Project", use_container_width=True, key=f"s5_new_proj_{key_sfx}"):
            _reset_workspace()
            st.rerun()

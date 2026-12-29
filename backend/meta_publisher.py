"""
OMNI STUDIO v2 — Cloud-Pull Meta (Facebook + Instagram) Publisher (`backend/meta_publisher.py`)
===============================================================================================
Publishes rendered OmniCreator Studio videos to mapped Facebook Pages and Instagram Business
accounts via Google Drive first -> Meta server-to-server cloud pull (`file_url` / `video_url`)
using the official Meta Graph API (v22.0). Local direct binary uploads to Meta are disabled.

Supported formats:
  1. Facebook Page Long Video (16:9) — `graph-video.facebook.com/{page_id}/videos` `file_url`
     cloud pull with `uploading_phase` polling (keeps Drive link live until ingestion finishes),
     title, chapter description, custom thumbnail upload, and Publish / Schedule / Draft.
  2. Facebook Page Reels (9:16) — `video_reels` + `rupload.facebook.com` `file_url` pull
     with caption, hashtags, and `PUBLISHED` / `SCHEDULED` / `DRAFT` states.
  3. Instagram Business Reels (9:16) — `media (video_url=...)` server-to-server pull
     + async status polling + `media_publish` + live permalink lookup.

Multi-channel 1-to-1 mapping:
  - Auto-discovers ALL Facebook Pages + paired Instagram Business accounts from ONE
    Meta User Access Token (`GET /me/accounts`), optionally upgrading to a 60-day
    Long-Lived User Token -> Never-Expiring Page Access Tokens when App ID & Secret
    are configured.
  - Auto-maps each discovered Page/IG to its matching YouTube channel (DharmaGatha,
    CoreArc Systems, MacroCurve Finance, VectorLab 3D, Meridian Brief) in SQLite.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import requests

from storage.db import OmniDatabase, get_db

logger = logging.getLogger("omni_studio.meta_publisher")

META_GRAPH_VERSION: str = os.getenv("META_GRAPH_VERSION", "v22.0").strip() or "v22.0"
META_GRAPH_BASE: str = f"https://graph.facebook.com/{META_GRAPH_VERSION}"
META_GRAPH_VIDEO_BASE: str = f"https://graph-video.facebook.com/{META_GRAPH_VERSION}"

REQUIRED_META_SCOPES: List[str] = [
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_posts",
    "instagram_basic",
    "instagram_content_publish",
]


class MetaPublishError(RuntimeError):
    """Raised when a Meta Graph API call returns an API or upload error."""


def _parse_graph_response(resp: requests.Response, action: str) -> Dict[str, Any]:
    try:
        data = resp.json()
    except Exception:
        data = {"raw_text": resp.text[:400]}
    if not resp.ok or (isinstance(data, dict) and "error" in data):
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            msg = err.get("error_user_msg") or err.get("message") or str(err)
            code = err.get("code")
            sub = err.get("error_subcode")
            extra = f" (code={code}" + (f", subcode={sub}" if sub else "") + ")" if code is not None else ""
            raise MetaPublishError(f"Meta API {action} failed{extra}: {msg}")
        raise MetaPublishError(f"Meta API {action} failed (HTTP {resp.status_code}): {str(data)[:320]}")
    return data if isinstance(data, dict) else {"data": data}


def _parse_iso_to_unix(iso_str: Optional[str]) -> Optional[int]:
    if not (iso_str or "").strip():
        return None
    raw = iso_str.strip().replace("Z", "+00:00")
    dt_obj = datetime.fromisoformat(raw)
    if dt_obj.tzinfo is None:
        dt_obj = dt_obj.replace(tzinfo=timezone.utc)
    return int(dt_obj.timestamp())


# ==============================================================================
# TOKEN EXCHANGE, PAGE + INSTAGRAM DISCOVERY & 1-TO-1 YOUTUBE MAPPING
# ==============================================================================
def save_meta_app_credentials(
    db: OmniDatabase,
    *,
    app_id: str = "",
    app_secret: str = "",
) -> None:
    if app_id.strip():
        db.set_setting("meta_app_id", app_id.strip())
    if app_secret.strip():
        db.set_setting("meta_app_secret", app_secret.strip())


def load_meta_app_credentials(db: Optional[OmniDatabase] = None) -> Tuple[str, str]:
    app_id = os.getenv("META_APP_ID", "").strip()
    app_secret = os.getenv("META_APP_SECRET", "").strip()
    if db is not None:
        app_id = (db.get_setting("meta_app_id", "") or "").strip() or app_id
        app_secret = (db.get_setting("meta_app_secret", "") or "").strip() or app_secret
    return app_id, app_secret


def format_meta_streamlit_secret_toml(
    destinations: Sequence[Dict[str, Any]],
    *,
    app_id: str = "",
    app_secret: str = "",
) -> str:
    """Formats a valid Streamlit Cloud Secrets TOML block to persist Meta Page/IG connections on staging."""
    clean_rows: List[Dict[str, Any]] = []
    for d in destinations or []:
        if not isinstance(d, dict):
            continue
        clean_rows.append({
            "id": str(d.get("id") or "").strip(),
            "label": str(d.get("label") or "").strip(),
            "youtube_channel_id": str(d.get("youtube_channel_id") or "").strip(),
            "fb_page_id": str(d.get("fb_page_id") or "").strip(),
            "fb_page_name": str(d.get("fb_page_name") or "").strip(),
            "fb_page_access_token": str(d.get("fb_page_access_token") or "").strip(),
            "ig_user_id": str(d.get("ig_user_id") or "").strip(),
            "ig_username": str(d.get("ig_username") or "").strip(),
            "ig_access_token": str(d.get("ig_access_token") or "").strip(),
            "category": str(d.get("category") or "").strip(),
            "followers_count": int(d.get("followers_count") or 0),
        })
    lines: List[str] = []
    if app_id.strip():
        lines.append(f'META_APP_ID = "{app_id.strip()}"')
    if app_secret.strip():
        lines.append(f'META_APP_SECRET = "{app_secret.strip()}"')
    payload = json.dumps(clean_rows, indent=2, ensure_ascii=False)
    lines.append(f"META_DESTINATIONS_JSON = '''\n{payload}\n'''")
    return "\n".join(lines)


def _read_secret_value(key: str) -> str:
    val = os.getenv(key, "").strip()
    if val:
        return val
    try:
        import sys

        if "streamlit" in sys.modules:
            import streamlit as st

            sec = getattr(st, "secrets", None)
            if sec is not None and key in sec:
                return str(sec[key]).strip()
    except Exception:
        pass
    return ""


def hydrate_meta_destinations_from_env(db: Optional[OmniDatabase] = None) -> int:
    """
    Hydrates Meta App credentials and saved Facebook Page / Instagram Business destinations
    from `META_DESTINATIONS_JSON` (env or Streamlit Cloud secrets) into SQLite without
    overwriting existing destinations already present locally.
    """
    database = db or get_db()
    env_app_id = _read_secret_value("META_APP_ID")
    env_app_secret = _read_secret_value("META_APP_SECRET")
    if env_app_id and not (database.get_setting("meta_app_id", "") or "").strip():
        database.set_setting("meta_app_id", env_app_id)
    if env_app_secret and not (database.get_setting("meta_app_secret", "") or "").strip():
        database.set_setting("meta_app_secret", env_app_secret)

    raw_json = _read_secret_value("META_DESTINATIONS_JSON")
    if not raw_json:
        return 0
    try:
        items = json.loads(raw_json)
    except Exception as exc:
        logger.warning("Failed to parse META_DESTINATIONS_JSON: %s", exc)
        return 0
    if not isinstance(items, list):
        return 0

    existing_ids = {str(d.get("id") or "") for d in database.list_meta_destinations()}
    hydrated = 0
    for row in items:
        if not isinstance(row, dict):
            continue
        dest_id = str(row.get("id") or "").strip()
        if not dest_id:
            fb_id = str(row.get("fb_page_id") or "").strip()
            ig_id = str(row.get("ig_user_id") or "").strip()
            dest_id = f"meta_page_{fb_id}" if fb_id else (f"meta_ig_{ig_id}" if ig_id else "")
        if not dest_id or dest_id in existing_ids:
            continue
        if not (str(row.get("fb_page_access_token") or "").strip() or str(row.get("ig_access_token") or "").strip()):
            continue
        database.upsert_meta_destination(
            dest_id=dest_id,
            label=str(row.get("label") or row.get("fb_page_name") or row.get("ig_username") or dest_id).strip(),
            youtube_channel_id=str(row.get("youtube_channel_id") or "").strip(),
            fb_page_id=str(row.get("fb_page_id") or "").strip(),
            fb_page_name=str(row.get("fb_page_name") or "").strip(),
            fb_page_access_token=str(row.get("fb_page_access_token") or "").strip(),
            ig_user_id=str(row.get("ig_user_id") or "").strip(),
            ig_username=str(row.get("ig_username") or "").strip().lstrip("@"),
            ig_access_token=str(row.get("ig_access_token") or "").strip(),
            category=str(row.get("category") or "").strip(),
            followers_count=int(row.get("followers_count") or 0),
        )
        existing_ids.add(dest_id)
        hydrated += 1
    return hydrated


def exchange_for_long_lived_user_token(
    short_lived_token: str,
    *,
    app_id: str,
    app_secret: str,
    timeout: float = 30.0,
) -> Tuple[str, int]:
    """
    Upgrades a short-lived (~1-2 hr) Meta User Access Token into a 60-day Long-Lived
    User Token (`grant_type=fb_exchange_token`). Subsequent `/me/accounts` calls with a
    Long-Lived User Token return **never-expiring Page Access Tokens**!
    """
    resp = requests.get(
        f"{META_GRAPH_BASE}/oauth/access_token",
        params={
            "grant_type": "fb_exchange_token",
            "client_id": app_id.strip(),
            "client_secret": app_secret.strip(),
            "fb_exchange_token": short_lived_token.strip(),
        },
        timeout=timeout,
    )
    data = _parse_graph_response(resp, "exchange_long_lived_token")
    tok = str(data.get("access_token") or "").strip()
    if not tok:
        raise MetaPublishError("Meta token exchange succeeded but returned no access_token.")
    return tok, int(data.get("expires_in") or 5184000)


def _guess_youtube_channel_match(
    page_name: str,
    ig_username: str,
    yt_channels: Sequence[Dict[str, Any]],
) -> str:
    """Fuzzy-matches a discovered Meta Page / IG handle to one of the user's connected YouTube channels."""
    blob = f"{page_name or ''} {ig_username or ''}".lower()
    blob_compact = re.sub(r"[^a-z0-9]+", "", blob)
    keyword_hints = [
        ("dharmagatha", ("dharma", "gatha", "katha", "sanatan", "bhakti")),
        ("corearc", ("corearc", "core_arc", "corearcsystems")),
        ("macrocurve", ("macrocurve", "tradingtitans", "finance")),
        ("vectorlab", ("vectorlab", "topperlab", "topperslab")),
        ("meridian", ("meridian", "historic")),
    ]
    for ch in yt_channels or []:
        cid = str(ch.get("channel_id") or ch.get("resolved_channel_id") or "").strip()
        ctitle = str(ch.get("channel_title") or "").strip().lower()
        ctitle_compact = re.sub(r"[^a-z0-9]+", "", ctitle)
        if not cid:
            continue
        if ctitle_compact and (ctitle_compact in blob_compact or blob_compact in ctitle_compact):
            return cid
        for _tag, toks in keyword_hints:
            if any(t in ctitle_compact for t in toks) and any(t in blob_compact for t in toks):
                return cid
    return ""


def _is_never_expiring_meta_token(
    token: str,
    *,
    app_id: str,
    app_secret: str,
    timeout: float = 15.0,
) -> bool:
    """Returns True if Meta `debug_token` confirms `token` is valid and already never-expiring (`expires_at == 0`)."""
    if not (token.strip() and app_id.strip() and app_secret.strip()):
        return False
    try:
        resp = requests.get(
            f"{META_GRAPH_BASE}/debug_token",
            params={"input_token": token.strip(), "access_token": f"{app_id.strip()}|{app_secret.strip()}"},
            timeout=timeout,
        )
        dbg = (resp.json() or {}).get("data") or {}
        return bool(dbg.get("is_valid")) and int(dbg.get("expires_at") or -1) == 0
    except Exception:
        return False


def discover_and_save_meta_pages(
    user_access_token: str = "",
    *,
    app_id: str = "",
    app_secret: str = "",
    yt_channels: Optional[Sequence[Dict[str, Any]]] = None,
    db: Optional[OmniDatabase] = None,
    timeout: float = 30.0,
) -> Dict[str, Any]:
    """
    Connects a Meta User Access Token (or reuses the saved `meta_user_access_token` in SQLite when omitted),
    upgrades it to a Long-Lived token when `app_id` + `app_secret` are supplied (skipping exchange when the
    token is already permanent `expires_at == 0`), discovers ALL managed Facebook Pages and their paired
    Instagram Business accounts, auto-maps them to connected YouTube channels, and persists everything in
    SQLite `meta_destinations`.
    """
    database = db or get_db()
    tok = (user_access_token or "").strip() or (database.get_setting("meta_user_access_token", "") or "").strip()
    if not tok:
        raise MetaPublishError("A Meta User Access Token is required (none provided or saved in settings).")

    eff_app_id = (app_id or "").strip()
    eff_app_secret = (app_secret or "").strip()
    if not (eff_app_id and eff_app_secret):
        saved_id, saved_sec = load_meta_app_credentials(database)
        eff_app_id = eff_app_id or saved_id
        eff_app_secret = eff_app_secret or saved_sec
    else:
        save_meta_app_credentials(database, app_id=eff_app_id, app_secret=eff_app_secret)

    upgraded_long_lived = False
    if eff_app_id and eff_app_secret:
        if _is_never_expiring_meta_token(tok, app_id=eff_app_id, app_secret=eff_app_secret, timeout=min(timeout, 15.0)):
            upgraded_long_lived = True
        else:
            try:
                tok, _exp = exchange_for_long_lived_user_token(tok, app_id=eff_app_id, app_secret=eff_app_secret, timeout=timeout)
                upgraded_long_lived = True
            except Exception as exc:
                logger.warning("Long-lived Meta token exchange skipped (%s); using provided token directly.", exc)

    # Fetch managed Facebook Pages + paired Instagram Business accounts
    pages: List[Dict[str, Any]] = []
    next_url: Optional[str] = f"{META_GRAPH_BASE}/me/accounts"
    params: Optional[Dict[str, Any]] = {
        "fields": "id,name,access_token,category,fan_count,instagram_business_account{id,username,name,followers_count}",
        "limit": 50,
        "access_token": tok,
    }
    while next_url:
        resp = requests.get(next_url, params=params, timeout=timeout)
        payload = _parse_graph_response(resp, "discover_pages")
        pages.extend(payload.get("data") or [])
        next_url = (payload.get("paging") or {}).get("next")
        params = None  # `next` already carries query params

    # Save master user token cleanly in studio_settings for future refreshes
    database.set_setting("meta_user_access_token", tok)

    saved: List[Dict[str, Any]] = []
    for pg in pages:
        pid = str(pg.get("id") or "").strip()
        pname = str(pg.get("name") or "").strip()
        ptok = str(pg.get("access_token") or "").strip()
        if not pid or not ptok:
            continue
        ig = pg.get("instagram_business_account") if isinstance(pg.get("instagram_business_account"), dict) else {}
        ig_id = str(ig.get("id") or "").strip()
        ig_user = str(ig.get("username") or "").strip().lstrip("@")
        followers = int(ig.get("followers_count") or pg.get("fan_count") or 0)
        dest_id = f"meta_page_{pid}"
        existing_dest = database.get_meta_destination(dest_id) or {}
        existing_yt = str(existing_dest.get("youtube_channel_id") or "").strip()
        matched_yt = existing_yt or _guess_youtube_channel_match(pname, ig_user, yt_channels or [])
        database.upsert_meta_destination(
            dest_id=dest_id,
            label=pname + (f" (@{ig_user})" if ig_user else ""),
            youtube_channel_id=matched_yt,
            fb_page_id=pid,
            fb_page_name=pname,
            fb_page_access_token=ptok,
            ig_user_id=ig_id,
            ig_username=ig_user,
            # For Graph API IG publishing through Facebook Login for Business, either the User token or Page token works;
            # store the upgraded User token (or Page token) on `ig_access_token`.
            ig_access_token=tok if tok else ptok,
            category=str(pg.get("category") or ""),
            followers_count=followers,
        )
        saved.append({
            "id": dest_id,
            "fb_page_id": pid,
            "fb_page_name": pname,
            "ig_user_id": ig_id,
            "ig_username": ig_user,
            "mapped_youtube_channel_id": matched_yt,
            "followers_count": followers,
        })

    return {
        "ok": True,
        "upgraded_long_lived": upgraded_long_lived,
        "pages_found": len(saved),
        "destinations": saved,
    }


def save_manual_meta_destination(
    *,
    label: str,
    fb_page_id: str,
    fb_page_access_token: str,
    youtube_channel_id: str = "",
    ig_user_id: str = "",
    ig_username: str = "",
    ig_access_token: str = "",
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """Manually registers a Facebook Page (and optional Instagram Business ID) — ideal for System User tokens."""
    database = db or get_db()
    pid = (fb_page_id or "").strip()
    ig_id = (ig_user_id or "").strip()
    ptok = (fb_page_access_token or "").strip()
    itok = (ig_access_token or "").strip() or ptok
    if not pid and not ig_id:
        raise MetaPublishError("Provide at least a Facebook Page ID or an Instagram Business User ID.")
    if not ptok and not itok:
        raise MetaPublishError("Provide a valid Meta Page / System User Access Token.")
    dest_id = f"meta_page_{pid}" if pid else f"meta_ig_{ig_id}"
    database.upsert_meta_destination(
        dest_id=dest_id,
        label=(label or pid or ig_username or ig_id).strip(),
        youtube_channel_id=(youtube_channel_id or "").strip(),
        fb_page_id=pid,
        fb_page_name=(label or pid).strip(),
        fb_page_access_token=ptok,
        ig_user_id=ig_id,
        ig_username=(ig_username or "").strip().lstrip("@"),
        ig_access_token=itok,
    )
    rec = database.get_meta_destination(dest_id)
    return {"ok": True, "destination": rec}


def verify_meta_destination(dest: Dict[str, Any], *, timeout: float = 20.0) -> Dict[str, Any]:
    """Checks live Graph API connectivity for both the Facebook Page and linked Instagram Business account."""
    out: Dict[str, Any] = {"ok": False, "fb_ok": False, "ig_ok": False, "fb_info": {}, "ig_info": {}, "errors": []}
    fb_id = str(dest.get("fb_page_id") or "").strip()
    fb_tok = str(dest.get("fb_page_access_token") or "").strip()
    ig_id = str(dest.get("ig_user_id") or "").strip()
    ig_tok = str(dest.get("ig_access_token") or "").strip() or fb_tok

    if fb_id and fb_tok:
        try:
            r = requests.get(
                f"{META_GRAPH_BASE}/{fb_id}",
                params={"fields": "id,name,fan_count,followers_count,instagram_business_account{id,username}", "access_token": fb_tok},
                timeout=timeout,
            )
            info = _parse_graph_response(r, "verify_fb_page")
            out["fb_ok"] = True
            out["fb_info"] = info
            if not ig_id and isinstance(info.get("instagram_business_account"), dict):
                ig_id = str(info["instagram_business_account"].get("id") or "")
        except Exception as exc:
            out["errors"].append(f"Facebook: {exc}")

    if ig_id and ig_tok:
        try:
            r2 = requests.get(
                f"{META_GRAPH_BASE}/{ig_id}",
                params={"fields": "id,username,name,followers_count,media_count", "access_token": ig_tok},
                timeout=timeout,
            )
            out["ig_info"] = _parse_graph_response(r2, "verify_ig_account")
            out["ig_ok"] = True
        except Exception as exc:
            out["errors"].append(f"Instagram: {exc}")

    out["ok"] = bool(out["fb_ok"] or out["ig_ok"])
    return out


# ==============================================================================
# CAPTION / HASHTAG BUILDER
# ==============================================================================
def build_meta_caption(
    *,
    title: str,
    description: str = "",
    tags: Optional[Sequence[str]] = None,
    linked_youtube_url: str = "",
    is_reel: bool = True,
    max_hashtags: int = 10,
    max_chars: int = 2150,
) -> str:
    """Formats a crisp, engaging Facebook/Instagram caption with clean hashtags and optional YouTube link."""
    parts: List[str] = []
    t_clean = (title or "").strip()
    d_clean = (description or "").strip()
    if t_clean:
        parts.append(t_clean)
    if linked_youtube_url.strip():
        parts.append(f"▶️ Full Video on YouTube: {linked_youtube_url.strip()}")
    if d_clean:
        # Keep Reels captions punchy (first 2 short paragraphs), Long FB videos keep full chapters!
        if is_reel:
            body = d_clean.split("⏱️ CHAPTERS:")[0].strip()
            parts.append(body[:600].rstrip())
        else:
            parts.append(d_clean[:1600].rstrip())

    hashtags: List[str] = []
    seen: set[str] = set()
    for raw_tag in tags or []:
        cleaned = re.sub(r"[^\w\u0900-\u097F]+", "", str(raw_tag or "").strip())
        if len(cleaned) < 2:
            continue
        low = cleaned.lower()
        if low in seen:
            continue
        seen.add(low)
        hashtags.append(f"#{cleaned}")
        if len(hashtags) >= max_hashtags:
            break
    if is_reel and "#reels" not in {h.lower() for h in hashtags}:
        hashtags.insert(0, "#Reels")
    if hashtags:
        parts.append(" ".join(hashtags))

    return "\n\n".join(p for p in parts if p)[:max_chars].strip()


# ==============================================================================
# 1. FACEBOOK PAGE LONG VIDEO (16:9) — CLOUD PULL (`file_url`) ONLY
# ==============================================================================
def _wait_for_fb_video_ingestion(
    video_id: str,
    page_access_token: str,
    *,
    max_poll_seconds: int = 300,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> None:
    """
    Polls `GET /{video_id}?fields=status` until Meta finishes downloading the remote
    `file_url` (`uploading_phase.status == 'complete'` or `video_status in ('ready', 'processing')`)
    so the temporary Google Drive permission stays active throughout Meta's pull.
    """
    if not video_id:
        return
    deadline = time.monotonic() + max(15, int(max_poll_seconds))
    first_poll = True
    while time.monotonic() < deadline:
        try:
            r_st = requests.get(
                f"{META_GRAPH_BASE}/{video_id}",
                params={"fields": "status", "access_token": page_access_token.strip()},
                timeout=30.0,
            )
            data = _parse_graph_response(r_st, "fb_video_status")
        except Exception as exc:
            if first_poll:
                logger.warning("FB video status probe skipped for %s (%s); continuing.", video_id, exc)
                return
            logger.debug("FB video status transient poll error for %s: %s", video_id, exc)
            time.sleep(4.0)
            continue

        status = data.get("status")
        if not isinstance(status, dict):
            if first_poll:
                logger.info("FB video status field absent for %s; assuming synchronous ingestion.", video_id)
                return
            time.sleep(4.0)
            continue
        first_poll = False

        up_phase = str((status.get("uploading_phase") or {}).get("status") or "").lower()
        vid_status = str(status.get("video_status") or "").lower()
        if up_phase == "error" or vid_status == "error":
            raise MetaPublishError(f"Facebook video ingestion failed for {video_id}: {status}")
        if up_phase == "complete" or vid_status in ("ready", "processing"):
            if progress_cb:
                progress_cb(88, f"Facebook finished pulling video ({vid_status or up_phase})!")
            return
        if progress_cb:
            progress_cb(60, f"Waiting for Facebook to pull video from cloud ({up_phase or vid_status or 'in_progress'})...")
        time.sleep(4.0)

    logger.warning("Timed out waiting for Facebook video ingestion status on %s; proceeding.", video_id)


def publish_facebook_long_video(
    *,
    page_id: str,
    page_access_token: str,
    video_path: Optional[Path] = None,
    title: str,
    description: str = "",
    thumbnail_path: Optional[Path] = None,
    publish_mode: str = "published",  # "published" | "scheduled" | "draft"
    scheduled_publish_at_iso: Optional[str] = None,
    cloud_video_url: Optional[str] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    timeout: float = 180.0,
) -> Dict[str, Any]:
    """
    Uploads a full-length 16:9 HD `.mp4` to a Facebook Page via Meta's server-to-server
    `file_url` cloud pull (`graph-video.facebook.com/v22.0/{page_id}/videos`).
    Local binary chunked uploads to Meta have been removed.
    """
    _ = video_path  # retained in signature for call-site compatibility
    if not (cloud_video_url or "").strip():
        raise MetaPublishError(
            "cloud_video_url is required for Facebook Long Video (local binary upload has been removed; upload to Google Drive first)."
        )

    endpoint = f"{META_GRAPH_VIDEO_BASE}/{page_id.strip()}/videos"
    mode = (publish_mode or "published").strip().lower()

    def _report(pct: int, msg: str) -> None:
        logger.info("[FB Long %s] %d%% — %s", page_id, pct, msg)
        if progress_cb:
            progress_cb(pct, msg)

    def _attach_fb_thumb(vid: str) -> bool:
        if not (thumbnail_path and Path(thumbnail_path).exists() and vid):
            return False
        try:
            _report(94, "Uploading custom 16:9 cover thumbnail to Facebook...")
            tpath = Path(thumbnail_path)
            with tpath.open("rb") as tf:
                r_th = requests.post(
                    f"{META_GRAPH_BASE}/{vid}/thumbnails",
                    data={"is_preferred": "true", "access_token": page_access_token.strip()},
                    files={"source": (tpath.name, tf, "image/png" if tpath.suffix.lower() == ".png" else "image/jpeg")},
                    timeout=60.0,
                )
            _parse_graph_response(r_th, "fb_video_thumbnail")
            return True
        except Exception as exc:
            logger.warning("Facebook custom thumbnail upload skipped (%s): %s", vid, exc)
            return False

    _report(20, "Sending cloud video URL to Facebook (server-to-server pull)...")
    pull_data: Dict[str, Any] = {
        "file_url": cloud_video_url.strip(),
        "title": (title or "Untitled Video").strip()[:255],
        "description": (description or "").strip()[:5000],
        "access_token": page_access_token.strip(),
    }
    if mode == "scheduled":
        unix_ts = _parse_iso_to_unix(scheduled_publish_at_iso)
        if not unix_ts:
            raise MetaPublishError("scheduled_publish_at_iso is required when publish_mode='scheduled'.")
        pull_data["published"] = "false"
        pull_data["scheduled_publish_time"] = str(unix_ts)
    elif mode == "draft":
        pull_data["published"] = "false"
        pull_data["unpublished_content_type"] = "DRAFT"
    else:
        pull_data["published"] = "true"

    pull_resp: Optional[Dict[str, Any]] = None
    last_pull_exc: Optional[Exception] = None
    for attempt in range(3):
        try:
            r_pull = requests.post(endpoint, data=pull_data, timeout=timeout)
            if r_pull.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                wait_s = 3.0 * (attempt + 1)
                logger.warning("FB Long file_url HTTP %s (attempt %d/3); retrying in %.1fs...", r_pull.status_code, attempt + 1, wait_s)
                time.sleep(wait_s)
                continue
            pull_resp = _parse_graph_response(r_pull, "fb_video_file_url")
            break
        except requests.RequestException as req_exc:
            last_pull_exc = req_exc
            if attempt < 2:
                wait_s = 3.0 * (attempt + 1)
                logger.warning("FB Long file_url network error (attempt %d/3: %s); retrying in %.1fs...", attempt + 1, req_exc, wait_s)
                time.sleep(wait_s)
                continue
            raise
    if pull_resp is None:
        if last_pull_exc:
            raise last_pull_exc
        raise MetaPublishError("Facebook file_url pull failed after 3 attempts.")

    video_id = str(pull_resp.get("id") or "")
    if not video_id:
        raise MetaPublishError("Facebook file_url pull response did not return video id.")

    # Wait until Meta completes downloading the remote file before exiting context manager & revoking Drive ACL
    _wait_for_fb_video_ingestion(video_id, page_access_token, progress_cb=_report)

    thumb_attached = _attach_fb_thumb(video_id)
    permalink = f"https://www.facebook.com/{page_id.strip()}/videos/{video_id}/"
    _report(100, "Facebook 16:9 video published via cloud pull!")
    return {
        "ok": True,
        "platform": "facebook",
        "format_type": "long_video",
        "video_id": video_id,
        "permalink": permalink,
        "publish_mode": mode,
        "thumbnail_attached": thumb_attached,
        "upload_method": "cloud_pull",
    }


# ==============================================================================
# 2. FACEBOOK PAGE REELS (9:16) — CLOUD PULL (`file_url`) ONLY
# ==============================================================================
def publish_facebook_reel(
    *,
    page_id: str,
    page_access_token: str,
    video_path: Optional[Path] = None,
    description: str,
    title: str = "",
    publish_mode: str = "published",  # "published" | "scheduled" | "draft"
    scheduled_publish_at_iso: Optional[str] = None,
    cloud_video_url: Optional[str] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    timeout: float = 180.0,
) -> Dict[str, Any]:
    """
    Uploads a 9:16 vertical `.mp4` to Facebook Page Reels using Meta's official
    `video_reels` + `rupload.facebook.com` server-to-server `file_url` pull.
    Local binary uploads to Meta have been removed.
    """
    _ = video_path  # retained in signature for call-site compatibility
    if not (cloud_video_url or "").strip():
        raise MetaPublishError(
            "cloud_video_url is required for Facebook Reel (local binary upload has been removed; upload to Google Drive first)."
        )

    endpoint = f"{META_GRAPH_BASE}/{page_id.strip()}/video_reels"

    def _report(pct: int, msg: str) -> None:
        logger.info("[FB Reel %s] %d%% — %s", page_id, pct, msg)
        if progress_cb:
            progress_cb(pct, msg)

    # Phase 1: Start Reel Upload Session
    _report(10, "Initializing Facebook Reel upload session...")
    r_start = requests.post(
        endpoint,
        json={"upload_phase": "start"},
        params={"access_token": page_access_token.strip()},
        timeout=60.0,
    )
    start_data = _parse_graph_response(r_start, "fb_reel_start")
    video_id = str(start_data.get("video_id") or "")
    upload_url = str(start_data.get("upload_url") or "")
    if not video_id or not upload_url:
        raise MetaPublishError("Facebook Reel start phase did not return video_id and upload_url.")

    # Phase 2: Server-to-server Cloud Pull via `file_url` header on `rupload.facebook.com`
    _report(45, "Sending cloud Reel URL to Meta rupload (server-to-server pull)...")
    for attempt in range(3):
        try:
            r_up = requests.post(
                upload_url,
                headers={
                    "Authorization": f"OAuth {page_access_token.strip()}",
                    "file_url": cloud_video_url.strip(),
                },
                timeout=timeout,
            )
            if r_up.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                wait_s = 3.0 * (attempt + 1)
                logger.warning("FB Reel cloud pull HTTP %s (attempt %d/3); retrying in %.1fs...", r_up.status_code, attempt + 1, wait_s)
                time.sleep(wait_s)
                continue
            _parse_graph_response(r_up, "fb_reel_rupload_file_url")
            break
        except requests.RequestException as req_exc:
            if attempt < 2:
                wait_s = 3.0 * (attempt + 1)
                logger.warning("FB Reel cloud pull network error (attempt %d/3: %s); retrying in %.1fs...", attempt + 1, req_exc, wait_s)
                time.sleep(wait_s)
                continue
            raise

    # Phase 3: Finish & Publish / Schedule / Draft
    _report(85, "Publishing Facebook Reel...")
    mode = (publish_mode or "published").strip().lower()
    state_map = {"published": "PUBLISHED", "scheduled": "SCHEDULED", "draft": "DRAFT"}
    video_state = state_map.get(mode, "PUBLISHED")
    fin_params: Dict[str, Any] = {
        "access_token": page_access_token.strip(),
        "video_id": video_id,
        "upload_phase": "finish",
        "video_state": video_state,
        "description": (description or title or "").strip()[:2200],
    }
    if title.strip():
        fin_params["title"] = title.strip()[:255]
    if video_state == "SCHEDULED":
        unix_ts = _parse_iso_to_unix(scheduled_publish_at_iso)
        if not unix_ts:
            raise MetaPublishError("scheduled_publish_at_iso is required when publish_mode='scheduled'.")
        fin_params["scheduled_publish_time"] = str(unix_ts)

    r_fin = requests.post(endpoint, params=fin_params, timeout=60.0)
    _parse_graph_response(r_fin, "fb_reel_finish")

    permalink = f"https://www.facebook.com/reel/{video_id}/"
    _report(100, f"Facebook Reel {video_state.lower()} (cloud_pull)!")
    return {
        "ok": True,
        "platform": "facebook",
        "format_type": "reel",
        "video_id": video_id,
        "permalink": permalink,
        "publish_mode": mode,
        "upload_method": "cloud_pull",
    }


# ==============================================================================
# 3. INSTAGRAM BUSINESS REELS (9:16) — CLOUD PULL (`video_url`) ONLY
# ==============================================================================
def publish_instagram_reel(
    *,
    ig_user_id: str,
    access_token: str,
    video_path: Optional[Path] = None,
    caption: str,
    share_to_feed: bool = True,
    thumb_offset_ms: int = 1000,
    max_poll_seconds: int = 240,
    cloud_video_url: Optional[str] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
    timeout: float = 180.0,
) -> Dict[str, Any]:
    """
    Uploads and publishes a 9:16 vertical `.mp4` to an Instagram Business account
    as a Reel via server-to-server `video_url` cloud pull.
    Local binary uploads to Meta have been removed.
    """
    _ = (video_path, timeout)  # retained in signature for call-site compatibility
    if not (cloud_video_url or "").strip():
        raise MetaPublishError(
            "cloud_video_url is required for Instagram Reel (local binary upload has been removed; upload to Google Drive first)."
        )

    ig_id = ig_user_id.strip()
    tok = access_token.strip()

    def _report(pct: int, msg: str) -> None:
        logger.info("[IG Reel %s] %d%% — %s", ig_id, pct, msg)
        if progress_cb:
            progress_cb(pct, msg)

    # Step 1: Server-to-server `video_url` container
    _report(20, "Creating Instagram Reels container from cloud URL...")
    pull_payload: Dict[str, Any] = {
        "media_type": "REELS",
        "video_url": cloud_video_url.strip(),
        "caption": (caption or "").strip()[:2200],
        "share_to_feed": "true" if share_to_feed else "false",
        "access_token": tok,
    }
    if thumb_offset_ms and int(thumb_offset_ms) >= 0:
        pull_payload["thumb_offset"] = str(int(thumb_offset_ms))
    r_create = requests.post(
        f"{META_GRAPH_BASE}/{ig_id}/media",
        data=pull_payload,
        timeout=60.0,
    )
    c_data = _parse_graph_response(r_create, "ig_reel_create_video_url")
    container_id = str(c_data.get("id") or "")
    if not container_id:
        raise MetaPublishError("Instagram video_url container response missing `id`.")
    upload_method = "cloud_pull"

    # Step 3: Poll Container Transcoding Status until FINISHED
    _report(65, "Waiting for Instagram video processing...")
    deadline = time.monotonic() + max(30, int(max_poll_seconds))
    last_status = "IN_PROGRESS"
    while time.monotonic() < deadline:
        r_st = requests.get(
            f"{META_GRAPH_BASE}/{container_id}",
            params={"fields": "status_code,status", "access_token": tok},
            timeout=30.0,
        )
        st_data = _parse_graph_response(r_st, "ig_reel_status")
        last_status = str(st_data.get("status_code") or "").upper()
        if last_status == "FINISHED":
            break
        if last_status in ("ERROR", "EXPIRED"):
            raise MetaPublishError(f"Instagram container processing failed ({last_status}): {st_data.get('status') or st_data}")
        time.sleep(3.5)
    if last_status != "FINISHED":
        raise MetaPublishError(f"Timed out waiting for Instagram Reel container {container_id} (last status={last_status}).")

    # Step 4: Publish the Finished Container
    _report(90, "Publishing Instagram Reel...")
    r_pub = requests.post(
        f"{META_GRAPH_BASE}/{ig_id}/media_publish",
        data={"creation_id": container_id, "access_token": tok},
        timeout=60.0,
    )
    pub_data = _parse_graph_response(r_pub, "ig_reel_publish")
    media_id = str(pub_data.get("id") or "")

    # Fetch live Instagram permalink (best-effort)
    permalink = ""
    if media_id:
        try:
            r_pl = requests.get(
                f"{META_GRAPH_BASE}/{media_id}",
                params={"fields": "permalink", "access_token": tok},
                timeout=20.0,
            )
            pl_data = _parse_graph_response(r_pl, "ig_reel_permalink")
            permalink = str(pl_data.get("permalink") or "")
        except Exception:
            permalink = ""

    _report(100, f"Instagram Reel published ({upload_method})!")
    return {
        "ok": True,
        "platform": "instagram",
        "format_type": "reel",
        "media_id": media_id,
        "container_id": container_id,
        "permalink": permalink,
        "upload_method": upload_method,
    }


# ==============================================================================
# UNIFIED PROJECT CROSS-PUBLISHER (PERSISTS RESULTS TO SQLITE)
# ==============================================================================
def publish_project_to_meta(
    *,
    project_id: str,
    destination: Dict[str, Any],
    targets: Sequence[str],  # any subset of ["fb_long", "fb_reel", "ig_reel"]
    long_video_path: Optional[Path] = None,
    reel_video_path: Optional[Path] = None,
    thumbnail_16x9_path: Optional[Path] = None,
    title: str = "",
    long_description: str = "",
    reel_caption: str = "",
    publish_mode: str = "published",
    scheduled_publish_at_iso: Optional[str] = None,
    ig_share_to_feed: bool = True,
    use_cloud_pull: bool = True,
    db: Optional[OmniDatabase] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Executes one or more Meta publishing targets (`fb_long`, `fb_reel`, `ig_reel`) for a
    rendered OmniCreator Studio project and logs every outcome in `meta_publish_records`.
    Uploads media to Google Drive on demand (or uses existing GCS backup) and instructs
    Meta's servers to pull directly via `file_url` / `video_url`. Local binary uploads to
    Meta are disabled.
    """
    import contextlib

    database = db or get_db()
    dest_id = str(destination.get("id") or "")
    fb_page_id = str(destination.get("fb_page_id") or "").strip()
    fb_token = str(destination.get("fb_page_access_token") or "").strip()
    ig_user_id = str(destination.get("ig_user_id") or "").strip()
    ig_token = str(destination.get("ig_access_token") or "").strip() or fb_token
    proj_rec = database.get_project(project_id) if project_id else None

    results: Dict[str, Any] = {"ok": True, "project_id": project_id, "destination_id": dest_id, "published": {}, "errors": {}}
    clean_targets = [str(t).strip().lower() for t in targets if str(t).strip()]
    if not clean_targets:
        raise MetaPublishError("Select at least one target: fb_long, fb_reel, or ig_reel.")

    def _drive_progress_cb(pct: int, msg: str) -> None:
        if progress_cb:
            mapped = int(round((max(0, min(100, int(pct))) / 100.0) * 45.0))
            progress_cb(mapped, msg)

    def _meta_progress_cb(pct: int, msg: str) -> None:
        if progress_cb:
            mapped = 45 + int(round((max(0, min(100, int(pct))) / 100.0) * 55.0))
            progress_cb(min(100, mapped), msg)

    @contextlib.contextmanager
    def _cloud_ctx(vpath: Optional[Path]) -> Any:
        if not use_cloud_pull:
            raise MetaPublishError("Local direct upload to Meta is disabled; `use_cloud_pull=True` is required.")
        if not project_id:
            raise MetaPublishError("project_id is required to resolve Google Drive / cloud URL for Meta upload.")
        from storage.gdrive_sync import resolve_cloud_pull_url_for_media

        try:
            cm = resolve_cloud_pull_url_for_media(
                project_id,
                vpath,
                proj_rec,
                db=database,
                upload_to_gdrive_if_missing=True,
                progress_cb=_drive_progress_cb,
            )
            url = cm.__enter__()
        except MetaPublishError:
            raise
        except Exception as c_exc:
            raise MetaPublishError(f"Failed to prepare Google Drive / cloud URL for Meta: {c_exc}") from c_exc

        if not url:
            try:
                cm.__exit__(None, None, None)
            except Exception:
                pass
            raise MetaPublishError(
                "Google Drive must be connected (or GCS enabled) with the rendered video available — local direct upload to Meta is disabled."
            )
        try:
            yield url
        finally:
            try:
                cm.__exit__(None, None, None)
            except Exception:
                pass

    for t in clean_targets:
        try:
            if t == "fb_long":
                if not fb_page_id or not fb_token:
                    raise MetaPublishError("Facebook Page ID and Page Access Token are required for fb_long.")
                lp = Path(long_video_path) if long_video_path else None
                with _cloud_ctx(lp) as cloud_url:
                    res = publish_facebook_long_video(
                        page_id=fb_page_id,
                        page_access_token=fb_token,
                        video_path=None,
                        title=title,
                        description=long_description,
                        thumbnail_path=thumbnail_16x9_path,
                        publish_mode=publish_mode,
                        scheduled_publish_at_iso=scheduled_publish_at_iso,
                        cloud_video_url=cloud_url,
                        progress_cb=_meta_progress_cb,
                    )
                database.save_meta_publish_record(
                    project_id=project_id,
                    destination_id=dest_id,
                    platform="facebook",
                    format_type="long_video",
                    media_id=res.get("video_id", ""),
                    permalink=res.get("permalink", ""),
                    caption=title,
                    status=publish_mode,
                    scheduled_publish_at=scheduled_publish_at_iso or "",
                )
                results["published"]["fb_long"] = res

            elif t == "fb_reel":
                if not fb_page_id or not fb_token:
                    raise MetaPublishError("Facebook Page ID and Page Access Token are required for fb_reel.")
                rp = Path(reel_video_path) if reel_video_path else None
                with _cloud_ctx(rp) as cloud_url:
                    res = publish_facebook_reel(
                        page_id=fb_page_id,
                        page_access_token=fb_token,
                        video_path=None,
                        description=reel_caption or long_description,
                        title=title,
                        publish_mode=publish_mode,
                        scheduled_publish_at_iso=scheduled_publish_at_iso,
                        cloud_video_url=cloud_url,
                        progress_cb=_meta_progress_cb,
                    )
                database.save_meta_publish_record(
                    project_id=project_id,
                    destination_id=dest_id,
                    platform="facebook",
                    format_type="reel",
                    media_id=res.get("video_id", ""),
                    permalink=res.get("permalink", ""),
                    caption=reel_caption or title,
                    status=publish_mode,
                    scheduled_publish_at=scheduled_publish_at_iso or "",
                )
                results["published"]["fb_reel"] = res

            elif t == "ig_reel":
                if not ig_user_id or not ig_token:
                    raise MetaPublishError("Instagram Business Account ID and Access Token are required for ig_reel.")
                rp = Path(reel_video_path) if reel_video_path else None
                with _cloud_ctx(rp) as cloud_url:
                    res = publish_instagram_reel(
                        ig_user_id=ig_user_id,
                        access_token=ig_token,
                        video_path=None,
                        caption=reel_caption or title,
                        share_to_feed=ig_share_to_feed,
                        cloud_video_url=cloud_url,
                        progress_cb=_meta_progress_cb,
                    )
                database.save_meta_publish_record(
                    project_id=project_id,
                    destination_id=dest_id,
                    platform="instagram",
                    format_type="reel",
                    media_id=res.get("media_id", ""),
                    permalink=res.get("permalink", ""),
                    caption=reel_caption or title,
                    status="published",
                )
                results["published"]["ig_reel"] = res
            else:
                raise MetaPublishError(f"Unknown Meta publish target '{t}'.")
        except Exception as exc:
            logger.exception("Meta publish target '%s' failed", t)
            results["errors"][t] = str(exc)
            database.save_meta_publish_record(
                project_id=project_id,
                destination_id=dest_id,
                platform="instagram" if t == "ig_reel" else "facebook",
                format_type="long_video" if t == "fb_long" else "reel",
                caption=reel_caption or title,
                status="failed",
                error_text=str(exc),
            )

    results["ok"] = len(results["errors"]) == 0 and len(results["published"]) > 0
    return results

"""
Agent 4: Direct YouTube Publisher Agent (`backend/agent4_youtube_publisher.py`)
===============================================================================
Handles secure OAuth 2.0 authentication (`https://www.googleapis.com/auth/youtube.upload`),
stores refresh tokens durably inside SQLite (`storage/omni_studio.db`), and uploads videos
directly to YouTube using a 4MB chunked resumable upload engine (`MediaFileUpload` with
`chunksize=4*1024*1024, resumable=True` or resilient pure-REST 4MB chunked fallback if
`google-api-python-client` is not installed).

Features:
- Auto-hydrates existing local `config/credentials/youtube_oauth_token.json` into SQLite.
- Supports interactive OAuth 2.0 authorization URL + code exchange right inside Streamlit.
- Exponential backoff & network-drop retry tolerance during 4MB chunked upload.
- Streams real-time upload percentage (0–100%) to SQLite `publish_records` & `generation_queue`.
- Automatically attaches the High-CTR generated thumbnail, writes exact scene-range chapters
  into the description, applies privacy/scheduling (`publishAt`), routes into chosen playlist,
  marks the SQLite project `"Published"`, and returns the Watch URL + YouTube Studio link!
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from backend.config import OmniStudioConfig
from backend.schemas import Agent4Output
from storage.db import OmniDatabase, get_db

logger = logging.getLogger("omni_studio.agent4")

YOUTUBE_SCOPES: List[str] = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]
CHUNK_SIZE_BYTES: int = max(4, int(os.getenv("OMNI_YT_UPLOAD_CHUNK_MB", "32"))) * 1024 * 1024  # Default 32MB resumable chunks (8x fewer round-trips!)


# ==============================================================================
# 1. MULTI-CHANNEL OAUTH 2.0 TOKEN STORAGE & CHANNEL CONNECTION (SQLITE-BACKED)
# ==============================================================================
_LEGACY_CHANNEL_RENAMES: Dict[str, str] = {
    "trading titans": "MacroCurve Finance",
    "topperlab 3d": "VectorLab 3D",
    "topperlab": "VectorLab 3D",
    "historic": "Meridian Brief",
    "the core arc": "CoreArc System",
    "corearc systems": "CoreArc System",
}
_CANONICAL_CHANNEL_BY_ID: Dict[str, Tuple[str, str]] = {
    "UCSgIxfNl4oZa_2lwLAN9FZw": ("DharmaGatha (धर्मगाथा)", "@dharmagathaepic"),
    "UCScMS_zhwD_MHYvmxJRcFMg": ("MacroCurve Finance", "@macrocurvefinance"),
    "UCatnQJXRLzEub2ee_WeJuHw": ("CoreArc System", "@corearcsystems"),
    "UCuYzy1OoXmzIdjRP8cgUmRw": ("VectorLab 3D", "@vectorlab3d"),
    "UCnayJjtG-gXpnFKbXw7N03w": ("Meridian Brief", "@meridianbrief-shift"),
}
_VAULT_HYDRATED_DB_PATHS: set[str] = set()


def _normalize_known_channel_title_and_handle(ch_id: str, ch_title: str, custom_url: str) -> Tuple[str, str]:
    """Upgrades stale pre-rename channel titles stored in older Streamlit Secrets so old names never flash on boot."""
    cid = (ch_id or "").strip()
    title = (ch_title or "").strip()
    handle = (custom_url or "").strip()
    t_low = title.lower()
    if cid in _CANONICAL_CHANNEL_BY_ID:
        can_title, can_handle = _CANONICAL_CHANNEL_BY_ID[cid]
        if not title or t_low in _LEGACY_CHANNEL_RENAMES or title.startswith("YOUTUBE_OAUTH_TOKEN"):
            title = can_title
        if not handle:
            handle = can_handle
    elif t_low in _LEGACY_CHANNEL_RENAMES:
        title = _LEGACY_CHANNEL_RENAMES[t_low]
    return title, handle


def _token_has_force_ssl(tok: Optional[Dict[str, Any]]) -> bool:
    if not isinstance(tok, dict):
        return False
    scopes_raw = tok.get("scopes") or []
    if isinstance(scopes_raw, str):
        return "youtube.force-ssl" in scopes_raw
    return any("youtube.force-ssl" in str(s) for s in scopes_raw)


def _cleanup_replaced_placeholder_profiles(database: OmniDatabase) -> None:
    """Removes stale `studio_*` placeholder rows in `channel_profiles` once real `UC...` channels match those blueprints."""
    try:
        from backend.channel_blueprints import match_blueprint_for_channel

        real_bp_keys: set[str] = set()
        for ch in database.list_youtube_channels():
            cid = str(ch.get("channel_id") or "").strip()
            if cid.startswith("UC"):
                bp = match_blueprint_for_channel(cid, str(ch.get("channel_title") or ""))
                if bp and bp.get("blueprint_key"):
                    real_bp_keys.add(str(bp["blueprint_key"]))
        if not real_bp_keys:
            return
        for prof in database.list_channel_profiles():
            pid = str(prof.get("channel_id") or "").strip()
            if pid.startswith("studio_"):
                bp_p = match_blueprint_for_channel(pid, str(prof.get("channel_title") or ""))
                if bp_p and str(bp_p.get("blueprint_key") or "") in real_bp_keys:
                    with database._connect() as conn:
                        conn.execute("DELETE FROM channel_profiles WHERE channel_id = ?", (pid,))
                        conn.commit()
    except Exception:
        pass


def _resolve_vault_secret_key(
    cfg: OmniStudioConfig,
    database: OmniDatabase,
    extra_tokens: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Derives the shared OAuth client_secret used to encrypt/decrypt the private GCS channel vault."""
    sec_path = cfg.youtube_client_secrets
    if sec_path and sec_path.exists():
        try:
            raw = json.loads(sec_path.read_text(encoding="utf-8"))
            blk = raw.get("web") or raw.get("installed") or raw
            if blk.get("client_secret"):
                return str(blk["client_secret"]).strip()
        except Exception:
            pass
    raw_sec_str = os.getenv("YOUTUBE_CLIENT_SECRETS_JSON", "").strip()
    if not raw_sec_str:
        try:
            import streamlit as st
            if hasattr(st, "secrets") and "YOUTUBE_CLIENT_SECRETS_JSON" in st.secrets:
                val = st.secrets["YOUTUBE_CLIENT_SECRETS_JSON"]
                raw_sec_str = val if isinstance(val, str) else json.dumps(dict(val))
        except Exception:
            pass
    if raw_sec_str:
        try:
            raw = json.loads(raw_sec_str)
            blk = raw.get("web") or raw.get("installed") or raw
            if blk.get("client_secret"):
                return str(blk["client_secret"]).strip()
        except Exception:
            pass
    for rec in (database.list_youtube_channels() or []):
        td = rec.get("token_dict") or {}
        if td.get("client_secret"):
            return str(td["client_secret"]).strip()
    for td in (extra_tokens or []):
        if isinstance(td, dict) and td.get("client_secret"):
            return str(td["client_secret"]).strip()
    return ""


def sync_connected_channels_to_cloud_vault(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    *,
    blocking: bool = False,
) -> bool:
    """Backs up all connected YouTube channels + Google Drive OAuth record to encrypted private GCS vault."""
    if os.getenv("OMNI_DISABLE_CLOUD_SYNC", "").strip().lower() in ("1", "true", "yes"):
        return False
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    secret_key = _resolve_vault_secret_key(cfg, database)
    if not secret_key:
        return False

    def _push() -> bool:
        try:
            from storage.cloud_sync import sync_oauth_vault_to_gcs

            return sync_oauth_vault_to_gcs(database, secret_key)
        except Exception:
            return False

    if blocking:
        return _push()
    import threading

    threading.Thread(target=_push, daemon=True, name="gcs_oauth_vault_sync").start()
    return True


def _save_channel_token_record(
    database: OmniDatabase,
    raw_token: Dict[str, Any],
    *,
    fallback_title: str = "Connected YouTube Channel",
) -> Optional[Dict[str, Any]]:
    """
    Normalizes, enriches via `channels.list(mine=true)`, and stores a YouTube channel token
    under `provider = youtube:<channel_id>` so UNLIMITED channels coexist cleanly in SQLite.
    """
    if not isinstance(raw_token, dict):
        return None
    if not (raw_token.get("refresh_token") or raw_token.get("access_token") or raw_token.get("token")):
        return None

    token_copy = dict(raw_token)
    if token_copy.get("access_token") and not token_copy.get("token"):
        token_copy["token"] = token_copy["access_token"]

    creds = _credentials_from_token_dict(token_copy)
    ch_info = fetch_authenticated_channel_info(creds) if creds else {}

    ch_id = (ch_info.get("channel_id") or token_copy.get("connected_channel_id") or "").strip()
    ch_title = (ch_info.get("channel_title") or token_copy.get("connected_channel_title") or fallback_title).strip()
    custom_url = (ch_info.get("custom_url") or token_copy.get("connected_custom_url") or "").strip()
    if not ch_info.get("channel_title"):
        ch_title, custom_url = _normalize_known_channel_title_and_handle(ch_id, ch_title, custom_url)

    if creds is not None:
        token_copy["token"] = creds.token
        token_copy["access_token"] = creds.token
        if creds.refresh_token:
            token_copy["refresh_token"] = creds.refresh_token
    if ch_id:
        token_copy["connected_channel_id"] = ch_id
    if ch_title:
        token_copy["connected_channel_title"] = ch_title
    if custom_url:
        token_copy["connected_custom_url"] = custom_url

    provider_key = f"youtube:{ch_id}" if ch_id else f"youtube:ch_{uuid.uuid4().hex[:8]}"
    database.save_oauth_token(
        provider_key,
        token_copy,
        account_email=custom_url or ch_info.get("email", ""),
        channel_id=ch_id or provider_key.split(":", 1)[1],
        channel_title=ch_title,
        scopes=list(token_copy.get("scopes") or YOUTUBE_SCOPES),
    )
    return database.get_oauth_token(provider_key)


def hydrate_all_youtube_channels(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> List[Dict[str, Any]]:
    """
    Hydrates ALL configured YouTube channels into SQLite without overwriting existing channels:
    1. Migrates any legacy single `provider='youtube'` SQLite record into `youtube:<channel_id>`.
    2. Loads `YOUTUBE_OAUTH_TOKEN_JSON`, `YOUTUBE_CHANNELS_JSON` (list/dict), AND any
       `YOUTUBE_OAUTH_TOKEN_*` secret from Streamlit Cloud Secrets or environment variables.
    3. Loads all local `config/credentials/youtube_oauth_token*.json` files.
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()

    # 1. Migrate legacy single 'youtube' row into namespaced 'youtube:<channel_id>' & purge duplicates
    legacy = database.get_oauth_token("youtube")
    if legacy and legacy.get("token_dict"):
        _save_channel_token_record(
            database,
            legacy["token_dict"],
            fallback_title=legacy.get("channel_title") or "Connected YouTube Channel",
        )
        database.delete_oauth_token("youtube")
    database.deduplicate_youtube_channels()

    cur_chs = database.list_youtube_channels()
    existing_by_id: Dict[str, Dict[str, Any]] = {}
    existing_refresh_tokens: set[str] = set()
    for ch in cur_chs:
        cid_e = (ch.get("channel_id") or "").strip()
        td_e = dict(ch.get("token_dict") or {})
        old_t = (ch.get("channel_title") or "").strip()
        old_h = (ch.get("account_email") or td_e.get("connected_custom_url") or "").strip()
        norm_t, norm_h = _normalize_known_channel_title_and_handle(cid_e, old_t, old_h)
        if cid_e and (norm_t != old_t or (norm_h and not old_h)):
            td_e["connected_channel_title"] = norm_t
            if norm_h:
                td_e["connected_custom_url"] = norm_h
            database.save_oauth_token(
                ch.get("provider") or f"youtube:{cid_e}",
                td_e,
                account_email=norm_h or old_h,
                channel_id=cid_e,
                channel_title=norm_t,
                scopes=list(td_e.get("scopes") or YOUTUBE_SCOPES),
            )
            ch = database.get_oauth_token(ch.get("provider") or f"youtube:{cid_e}") or ch
        if cid_e:
            existing_by_id[cid_e] = ch
        ref_e = ((ch.get("token_dict") or {}).get("refresh_token") or "").strip()
        if ref_e:
            existing_refresh_tokens.add(ref_e)

    parsed_secret_tokens: List[Tuple[Dict[str, Any], str]] = []

    def _collect_tokens(raw_obj: Any, source_label: str) -> None:
        items: List[Dict[str, Any]] = []
        if isinstance(raw_obj, str):
            txt = raw_obj.strip()
            if not txt:
                return
            try:
                raw_obj = json.loads(txt)
            except Exception:
                return
        if isinstance(raw_obj, list):
            items = [x for x in raw_obj if isinstance(x, dict)]
        elif isinstance(raw_obj, dict):
            if any(k in raw_obj for k in ("refresh_token", "access_token", "token")):
                items = [raw_obj]
            else:
                for lbl, val in raw_obj.items():
                    if isinstance(val, dict) and any(k in val for k in ("refresh_token", "access_token", "token")):
                        v_copy = dict(val)
                        v_copy.setdefault("connected_channel_title", str(lbl))
                        items.append(v_copy)
        for tok in items:
            parsed_secret_tokens.append((tok, source_label))

    def _ingest_token_dict(tok: Dict[str, Any], source_label: str) -> None:
        known_cid = (tok.get("connected_channel_id") or "").strip()
        known_ref = (tok.get("refresh_token") or "").strip()
        if known_cid and known_cid in existing_by_id:
            ex_rec = existing_by_id[known_cid]
            ex_td = ex_rec.get("token_dict") or {}
            # Upgrade existing record ONLY if incoming token adds `youtube.force-ssl` scope that SQLite lacked!
            incoming_upgrades_scope = _token_has_force_ssl(tok) and not _token_has_force_ssl(ex_td)
            if not incoming_upgrades_scope:
                return
        elif known_ref and known_ref in existing_refresh_tokens:
            return
        saved = _save_channel_token_record(database, tok, fallback_title=source_label)
        if saved:
            scid = (saved.get("channel_id") or "").strip()
            if scid:
                existing_by_id[scid] = saved
            sref = ((saved.get("token_dict") or {}).get("refresh_token") or "").strip()
            if sref:
                existing_refresh_tokens.add(sref)

    # 2. Collect secrets from Streamlit Cloud Secrets + Environment variables
    secret_sources: Dict[str, Any] = {}
    try:
        import streamlit as st
        if hasattr(st, "secrets"):
            for k in st.secrets.keys():
                ks = str(k)
                if ks == "YOUTUBE_CHANNELS_JSON" or ks.startswith("YOUTUBE_OAUTH_TOKEN"):
                    secret_sources[ks] = st.secrets[ks]
    except Exception:
        pass
    for k, v in os.environ.items():
        if (k == "YOUTUBE_CHANNELS_JSON" or k.startswith("YOUTUBE_OAUTH_TOKEN")) and k not in secret_sources:
            secret_sources[k] = v

    for skey, sval in secret_sources.items():
        _collect_tokens(sval, skey)

    # 2B. Restore from encrypted private GCS Channel Vault first (carries latest connected channels like DharmaGatha
    # + live renamed titles + `youtube.force-ssl` upgrades across Streamlit Cloud container restarts!)
    db_key_str = str(getattr(database, "db_path", "") or "default")
    if (
        db_key_str not in _VAULT_HYDRATED_DB_PATHS
        and os.getenv("OMNI_DISABLE_CLOUD_SYNC", "").strip().lower() not in ("1", "true", "yes")
    ):
        _VAULT_HYDRATED_DB_PATHS.add(db_key_str)
        try:
            vault_key = _resolve_vault_secret_key(cfg, database, [t for t, _ in parsed_secret_tokens])
            if vault_key:
                from storage.cloud_sync import fetch_oauth_vault_from_gcs

                vault_data = fetch_oauth_vault_from_gcs(vault_key)
                if isinstance(vault_data, dict):
                    for v_ch in (vault_data.get("youtube_channels") or []):
                        if isinstance(v_ch, dict) and isinstance(v_ch.get("token_dict"), dict):
                            v_td = dict(v_ch["token_dict"])
                            if v_ch.get("channel_id"):
                                v_td.setdefault("connected_channel_id", v_ch["channel_id"])
                            if v_ch.get("channel_title"):
                                v_td["connected_channel_title"] = v_ch["channel_title"]
                            if v_ch.get("account_email") and str(v_ch["account_email"]).startswith("@"):
                                v_td.setdefault("connected_custom_url", v_ch["account_email"])
                            _ingest_token_dict(v_td, v_ch.get("channel_title") or "Cloud Vault")
                    v_gd = vault_data.get("gdrive")
                    if isinstance(v_gd, dict) and isinstance(v_gd.get("token_dict"), dict) and not database.get_oauth_token("gdrive"):
                        database.save_oauth_token(
                            "gdrive",
                            v_gd["token_dict"],
                            account_email=str(v_gd.get("account_email") or ""),
                            channel_id="gdrive_root",
                            channel_title=str(v_gd.get("channel_title") or "Google Drive"),
                            scopes=list(v_gd.get("scopes") or ["https://www.googleapis.com/auth/drive.file"]),
                        )
        except Exception as v_exc:
            logger.debug("Cloud OAuth vault hydration skipped: %s", v_exc)

    for tok_item, slbl in parsed_secret_tokens:
        _ingest_token_dict(tok_item, slbl)

    # 3. Collect local token JSON files (`youtube_oauth_token*.json`)
    token_candidates: List[Path] = []
    if cfg.youtube_token_file.exists():
        token_candidates.append(cfg.youtube_token_file)
    cred_dir = cfg.youtube_token_file.parent
    if cred_dir.exists():
        for fp in sorted(cred_dir.glob("youtube_oauth_token*.json")):
            if fp not in token_candidates:
                token_candidates.append(fp)

    for tf in token_candidates:
        try:
            parsed_secret_tokens.clear()
            _collect_tokens(tf.read_text(encoding="utf-8"), tf.stem)
            for tok_item, slbl in parsed_secret_tokens:
                _ingest_token_dict(tok_item, slbl)
        except Exception as exc:
            logger.warning("Could not hydrate local YouTube token file %s: %s", tf, exc)

    database.deduplicate_youtube_channels()
    _cleanup_replaced_placeholder_profiles(database)
    return database.list_youtube_channels()


def list_connected_youtube_channels(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> List[Dict[str, Any]]:
    """Returns all connected YouTube channels (hydrating from Secrets / local files automatically)."""
    return hydrate_all_youtube_channels(config, db)


def hydrate_local_token_into_sqlite(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    channel_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Backward-compatible helper returning the requested (or default first) connected YouTube channel."""
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    hydrate_all_youtube_channels(cfg, database)
    return database.get_youtube_channel(channel_id)


def _parse_utc_naive_expiry(raw_val: Any) -> Optional[datetime]:
    """Parses ISO-8601 `expiry` / `expires_at` strings into naive UTC datetime for `google.oauth2.credentials.Credentials`."""
    if not raw_val:
        return None
    if isinstance(raw_val, datetime):
        return raw_val.astimezone(timezone.utc).replace(tzinfo=None) if raw_val.tzinfo else raw_val
    try:
        s = str(raw_val).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except Exception:
        return None


def _credentials_from_token_dict(
    token_dict: Dict[str, Any],
    *,
    force_refresh: bool = False,
) -> Optional[Credentials]:
    try:
        expiry_dt = _parse_utc_naive_expiry(token_dict.get("expiry") or token_dict.get("expires_at"))
        creds = Credentials(
            token=token_dict.get("token") or token_dict.get("access_token"),
            refresh_token=token_dict.get("refresh_token"),
            token_uri=token_dict.get("token_uri", "https://oauth2.googleapis.com/token"),
            client_id=token_dict.get("client_id"),
            client_secret=token_dict.get("client_secret"),
            scopes=token_dict.get("scopes") or YOUTUBE_SCOPES,
            expiry=expiry_dt,
        )
        # CRITICAL: If expiry is missing OR within 2 minutes of expiring (or force_refresh=True),
        # ALWAYS refresh via `refresh_token`! Otherwise google-auth treats expiry=None as never expired -> HTTP 401!
        now_utc_naive = datetime.now(timezone.utc).replace(tzinfo=None)
        needs_refresh = (
            force_refresh
            or not creds.token
            or creds.expired
            or expiry_dt is None
            or (expiry_dt - now_utc_naive) < timedelta(minutes=2)
        )
        if needs_refresh:
            if creds.refresh_token:
                creds.refresh(Request())
            else:
                return None
        return creds
    except Exception as exc:
        logger.warning("Failed refreshing OAuth credentials: %s", exc)
        return None


def get_valid_youtube_credentials(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    channel_id: Optional[str] = None,
    *,
    force_refresh: bool = False,
) -> Tuple[Optional[Credentials], Optional[Dict[str, Any]]]:
    """Fetches & refreshes OAuth credentials for the specified `channel_id` (or first connected channel)."""
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    record = hydrate_local_token_into_sqlite(cfg, database, channel_id=channel_id)
    if not record or not record.get("token_dict"):
        return None, None
    creds = _credentials_from_token_dict(record["token_dict"], force_refresh=force_refresh)
    if creds is None:
        return None, record
    # Persist refreshed access token + exact expiry back into SQLite under the EXACT same channel key!
    updated_dict = dict(record["token_dict"])
    expiry_iso = (
        creds.expiry.replace(tzinfo=timezone.utc).isoformat()
        if isinstance(creds.expiry, datetime)
        else (datetime.now(timezone.utc) + timedelta(minutes=50)).isoformat()
    )
    updated_dict.update(
        {
            "token": creds.token,
            "access_token": creds.token,
            "expiry": expiry_iso,
            "expires_at": expiry_iso,
            "refresh_token": creds.refresh_token or record["token_dict"].get("refresh_token"),
            "token_uri": creds.token_uri,
            "client_id": creds.client_id,
            "client_secret": creds.client_secret,
            "scopes": list(creds.scopes or YOUTUBE_SCOPES),
        }
    )
    provider_key = record.get("provider") or f"youtube:{record.get('channel_id', 'default')}"
    database.save_oauth_token(
        provider_key,
        updated_dict,
        account_email=record.get("account_email", ""),
        channel_id=record.get("channel_id", ""),
        channel_title=record.get("channel_title", ""),
        scopes=updated_dict["scopes"],
    )
    return creds, database.get_oauth_token(provider_key)


def resolve_oauth_client_config(
    client_secrets_path: Optional[Path] = None,
    *,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Tuple[Optional[Dict[str, str]], str]:
    """
    Resolves Google OAuth Client `(client_id, client_secret, auth_uri, token_uri)` seamlessly from:
    1. Local `client_secret.json`
    2. `YOUTUBE_CLIENT_SECRETS_JSON` Streamlit Secret / env var
    3. Any already-connected YouTube channel token (so adding Channel #2, #3, #4 works on Streamlit Cloud
       with ZERO extra `client_secret.json` setup!).
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    sec_path = client_secrets_path or cfg.youtube_client_secrets

    if sec_path and sec_path.exists():
        try:
            raw = json.loads(sec_path.read_text(encoding="utf-8"))
            blk = raw.get("web") or raw.get("installed") or raw
            if blk.get("client_id") and blk.get("client_secret"):
                return {
                    "client_id": blk["client_id"],
                    "client_secret": blk["client_secret"],
                    "auth_uri": blk.get("auth_uri", "https://accounts.google.com/o/oauth2/auth"),
                    "token_uri": blk.get("token_uri", "https://oauth2.googleapis.com/token"),
                }, "local_client_secret"
        except Exception:
            pass

    # Check Streamlit Secrets / env var `YOUTUBE_CLIENT_SECRETS_JSON`
    raw_sec_str = os.getenv("YOUTUBE_CLIENT_SECRETS_JSON", "").strip()
    if not raw_sec_str:
        try:
            import streamlit as st
            if hasattr(st, "secrets") and "YOUTUBE_CLIENT_SECRETS_JSON" in st.secrets:
                val = st.secrets["YOUTUBE_CLIENT_SECRETS_JSON"]
                raw_sec_str = val if isinstance(val, str) else json.dumps(dict(val))
        except Exception:
            pass
    if raw_sec_str:
        try:
            raw = json.loads(raw_sec_str)
            blk = raw.get("web") or raw.get("installed") or raw
            if blk.get("client_id") and blk.get("client_secret"):
                return {
                    "client_id": blk["client_id"],
                    "client_secret": blk["client_secret"],
                    "auth_uri": blk.get("auth_uri", "https://accounts.google.com/o/oauth2/auth"),
                    "token_uri": blk.get("token_uri", "https://oauth2.googleapis.com/token"),
                }, "secret_client_json"
        except Exception:
            pass

    # Reuse OAuth client_id + client_secret directly from any connected YouTube channel token!
    for ch in hydrate_all_youtube_channels(cfg, database):
        td = ch.get("token_dict") or {}
        if td.get("client_id") and td.get("client_secret"):
            return {
                "client_id": td["client_id"],
                "client_secret": td["client_secret"],
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": td.get("token_uri", "https://oauth2.googleapis.com/token"),
            }, "reused_connected_oauth_app"

    return None, "No Google OAuth Client credentials found (place `client_secret.json` or connect a token first)."


def extract_oauth_code_from_input(raw_input: str) -> str:
    """Accepts EITHER a raw OAuth authorization code OR a full redirected URL (`http://.../?code=4/0A...`)."""
    txt = (raw_input or "").strip()
    if not txt:
        return ""
    if "code=" in txt:
        parsed = urllib.parse.urlparse(txt)
        qs = urllib.parse.parse_qs(parsed.query)
        if qs.get("code"):
            return qs["code"][0].strip()
        # Handle fragments or raw query strings without scheme
        qs2 = urllib.parse.parse_qs(txt.split("?", 1)[-1])
        if qs2.get("code"):
            return qs2["code"][0].strip()
    return txt


def build_youtube_oauth_url(
    client_secrets_path: Optional[Path] = None,
    redirect_uri: str = "http://localhost:8501",
    *,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Tuple[Optional[str], str]:
    """
    Generates a Google OAuth 2.0 consent URL with `prompt=consent select_account` so Google ALWAYS
    displays the Google Account + Brand Account / YouTube Channel Picker (for connecting any channel!).
    """
    oauth_cfg, src_msg = resolve_oauth_client_config(client_secrets_path, config=config, db=db)
    if not oauth_cfg:
        return None, src_msg
    params = {
        "client_id": oauth_cfg["client_id"],
        "redirect_uri": redirect_uri.strip(),
        "response_type": "code",
        "scope": " ".join(YOUTUBE_SCOPES),
        "access_type": "offline",
        "prompt": "consent select_account",
        "state": redirect_uri.strip(),
    }
    return f"{oauth_cfg['auth_uri']}?{urllib.parse.urlencode(params)}", "OK"


def format_channel_streamlit_secret_toml(channel_record: Dict[str, Any]) -> str:
    """Formats a strictly valid ASCII-key Streamlit Cloud Secrets TOML block to persist a channel forever."""
    import re as _re
    title = (channel_record.get("channel_title") or "NEW_CHANNEL").upper()
    slug = _re.sub(r"[^A-Z0-9]+", "_", title).strip("_")[:24] or "CHANNEL"
    secret_key = f"YOUTUBE_OAUTH_TOKEN_{slug}"
    tok_json = json.dumps(channel_record.get("token_dict") or {}, indent=2, ensure_ascii=False)
    return f"{secret_key} = '''\n{tok_json}\n'''"


def exchange_oauth_code_and_store(
    auth_code_or_url: str,
    client_secrets_path: Optional[Path] = None,
    redirect_uri: str = "http://localhost:8501",
    db: Optional[OmniDatabase] = None,
    config: Optional[OmniStudioConfig] = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Exchanges an OAuth 2.0 authorization code (or full redirect URL) for refresh tokens and stores
    the new channel alongside existing channels in SQLite (NEVER overwriting other connected channels!).
    """
    database = db or get_db()
    oauth_cfg, src_msg = resolve_oauth_client_config(client_secrets_path, config=config, db=database)
    if not oauth_cfg:
        return False, src_msg, None

    clean_code = extract_oauth_code_from_input(auth_code_or_url)
    if not clean_code:
        return False, "Paste the authorization code or redirected browser URL first.", None

    try:
        resp = requests.post(
            oauth_cfg["token_uri"],
            data={
                "code": clean_code,
                "client_id": oauth_cfg["client_id"],
                "client_secret": oauth_cfg["client_secret"],
                "redirect_uri": redirect_uri.strip(),
                "grant_type": "authorization_code",
            },
            timeout=15.0,
        )
        if resp.status_code != 200:
            return False, f"Token exchange failed ({resp.status_code}): {resp.text[:260]}", None
        tok = resp.json()
        token_dict = {
            "token": tok.get("access_token"),
            "access_token": tok.get("access_token"),
            "refresh_token": tok.get("refresh_token"),
            "token_uri": oauth_cfg["token_uri"],
            "client_id": oauth_cfg["client_id"],
            "client_secret": oauth_cfg["client_secret"],
            "scopes": YOUTUBE_SCOPES,
        }
        saved = _save_channel_token_record(database, token_dict, fallback_title="Connected YouTube Channel")
        if not saved:
            return False, "Token received but could not save channel record.", None
        _cleanup_replaced_placeholder_profiles(database)
        sync_connected_channels_to_cloud_vault(config=config, db=database, blocking=False)
        ch_name = saved.get("channel_title") or "Authorized Channel"
        ch_id = saved.get("channel_id") or ""
        return True, f"Connected YouTube channel: **{ch_name}** (`{ch_id}`) ✅", saved
    except Exception as exc:
        return False, str(exc), None


def import_youtube_token_json(
    raw_json_text: str,
    *,
    db: Optional[OmniDatabase] = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Imports a pasted or uploaded YouTube OAuth token JSON into SQLite alongside existing channels."""
    database = db or get_db()
    try:
        parsed = json.loads(raw_json_text)
        if isinstance(parsed, list):
            last_saved = None
            cnt = 0
            for item in parsed:
                sv = _save_channel_token_record(database, item)
                if sv:
                    last_saved = sv
                    cnt += 1
            if cnt > 0:
                return True, f"Imported {cnt} YouTube channel(s) ✅", last_saved
            return False, "JSON list did not contain valid YouTube OAuth tokens.", None
        saved = _save_channel_token_record(database, parsed)
        if not saved:
            return False, "JSON is missing `refresh_token` or `access_token`.", None
        return True, f"Connected channel **{saved.get('channel_title')}** (`{saved.get('channel_id')}`) ✅", saved
    except Exception as exc:
        return False, f"Invalid token JSON: {exc}", None


def fetch_authenticated_channel_info(creds: Credentials) -> Dict[str, str]:
    try:
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/channels",
            params={"part": "snippet,statistics,brandingSettings", "mine": "true"},
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=10.0,
        )
        if resp.status_code == 200:
            items = resp.json().get("items", [])
            if items:
                ch = items[0]
                snip = ch.get("snippet", {})
                thumbs = snip.get("thumbnails") or {}
                av_url = (
                    (thumbs.get("high") or {}).get("url")
                    or (thumbs.get("medium") or {}).get("url")
                    or (thumbs.get("default") or {}).get("url")
                    or ""
                )
                ban_url = ((ch.get("brandingSettings") or {}).get("image") or {}).get("bannerExternalUrl") or ""
                return {
                    "channel_id": ch.get("id", ""),
                    "channel_title": (snip.get("title") or "").strip(),
                    "custom_url": (snip.get("customUrl") or "").strip(),
                    "subscribers": ch.get("statistics", {}).get("subscriberCount", "0"),
                    "avatar_url": av_url,
                    "banner_url": ban_url,
                }
    except Exception as exc:
        logger.debug("Channel lookup failed: %s", exc)
    return {}


def sync_connected_youtube_channels_metadata(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> List[Dict[str, Any]]:
    """
    Fetches live channel title, @handle (`customUrl`), avatar URL, and banner URL from YouTube
    Data API v3 for every OAuth-connected channel and updates SQLite `oauth_tokens` + `channel_profiles`
    so channel renames / handle updates done in YouTube Studio appear immediately across Omni Studio.
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    updated_list: List[Dict[str, Any]] = []
    for ch in list_connected_youtube_channels(cfg, database):
        cid = (ch.get("channel_id") or "").strip()
        if not cid:
            continue
        creds, rec = get_valid_youtube_credentials(cfg, database, channel_id=cid)
        if not creds or not rec:
            continue
        info = fetch_authenticated_channel_info(creds)
        live_title = (info.get("channel_title") or "").strip()
        live_handle = (info.get("custom_url") or "").strip()
        if not live_title:
            continue
        tok_d = dict(rec.get("token_dict") or {})
        tok_d["connected_channel_id"] = cid
        tok_d["connected_channel_title"] = live_title
        if live_handle:
            tok_d["connected_custom_url"] = live_handle
        provider_key = rec.get("provider") or f"youtube:{cid}"
        database.save_oauth_token(
            provider_key,
            tok_d,
            account_email=live_handle or rec.get("account_email", ""),
            channel_id=cid,
            channel_title=live_title,
            scopes=tok_d.get("scopes") or YOUTUBE_SCOPES,
        )
        prof = database.get_channel_profile(cid)
        if prof is not None:
            upd_fields: Dict[str, Any] = {"channel_title": live_title}
            if live_handle:
                upd_fields["suggested_handle"] = live_handle
            database.upsert_channel_profile(cid, **upd_fields)
        updated_list.append(
            {
                "channel_id": cid,
                "channel_title": live_title,
                "custom_url": live_handle,
                "avatar_url": info.get("avatar_url", ""),
                "banner_url": info.get("banner_url", ""),
            }
        )
    if updated_list:
        _cleanup_replaced_placeholder_profiles(database)
        sync_connected_channels_to_cloud_vault(config=cfg, db=database, blocking=False)
    return updated_list


def list_user_youtube_playlists(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    channel_id: Optional[str] = None,
) -> List[Dict[str, str]]:
    """
    Lists ALL playlists (paginated up to 150) belonging to the selected YouTube channel:
    1. Primary (OAuth 2.0): fetches Public + Unlisted + Private playlists via `mine=true`
       (auto-refreshes token on HTTP 401 and also checks `channelId` if `mine=true` returns empty).
    2. Fallback (YouTube Data API v3 `YOUTUBE_API_KEY` or public `channelId` query): ensures all
       public playlists still appear immediately even if an OAuth refresh token needs re-auth!
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    creds, ch_rec = get_valid_youtube_credentials(cfg, database, channel_id=channel_id)
    resolved_cid = (channel_id or (ch_rec or {}).get("channel_id") or "").strip()

    def _fetch_paginated(params_base: Dict[str, Any], headers: Optional[Dict[str, str]] = None) -> Tuple[int, List[Dict[str, str]]]:
        collected: List[Dict[str, str]] = []
        seen_pids = set()
        page_token: Optional[str] = None
        last_status = 200
        for _ in range(4):  # up to 200 playlists
            p = dict(params_base)
            p["maxResults"] = 50
            if page_token:
                p["pageToken"] = page_token
            resp = requests.get(
                "https://www.googleapis.com/youtube/v3/playlists",
                params=p,
                headers=headers or {},
                timeout=10.0,
            )
            last_status = resp.status_code
            if resp.status_code != 200:
                return last_status, collected
            data = resp.json()
            for item in data.get("items", []):
                pid = item.get("id")
                if pid and pid not in seen_pids:
                    seen_pids.add(pid)
                    collected.append(
                        {"id": pid, "title": item.get("snippet", {}).get("title", pid)}
                    )
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return last_status, collected

    # 1. Authenticated OAuth fetch (`mine=true` returns ALL public + unlisted + private playlists!)
    if creds is not None:
        try:
            status, items = _fetch_paginated({"part": "snippet", "mine": "true"}, {"Authorization": f"Bearer {creds.token}"})
            if status == 401:
                creds2, _ = get_valid_youtube_credentials(cfg, database, channel_id=resolved_cid or None, force_refresh=True)
                if creds2 is not None:
                    creds = creds2
                    status, items = _fetch_paginated({"part": "snippet", "mine": "true"}, {"Authorization": f"Bearer {creds.token}"})
            if items:
                return items
            # If mine=true returned empty, try explicit channelId with OAuth token
            if resolved_cid.startswith("UC"):
                _, items_cid = _fetch_paginated({"part": "snippet", "channelId": resolved_cid}, {"Authorization": f"Bearer {creds.token}"})
                if items_cid:
                    return items_cid
        except Exception as exc:
            logger.debug("OAuth playlist list skipped: %s", exc)

    # 2. Public YouTube Data API v3 fallback (`YOUTUBE_API_KEY`) so public playlists always appear cleanly
    if resolved_cid.startswith("UC") and cfg.youtube_api_key:
        try:
            _, pub_items = _fetch_paginated({"part": "snippet", "channelId": resolved_cid, "key": cfg.youtube_api_key})
            if pub_items:
                return pub_items
        except Exception as exc:
            logger.debug("Public API playlist fallback skipped: %s", exc)

    return []


def create_youtube_playlist(
    title: str,
    *,
    description: str = "",
    privacy_status: str = "public",
    channel_id: Optional[str] = None,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Tuple[Optional[Dict[str, str]], str]:
    """Creates a brand-new YouTube playlist directly on the selected channel."""
    clean_title = (title or "").strip()
    if not clean_title:
        return None, "Enter a playlist title first."
    creds, ch_rec = get_valid_youtube_credentials(config, db, channel_id=channel_id)
    if not creds:
        return None, "Selected YouTube channel is not authenticated."
    try:
        resp = requests.post(
            "https://www.googleapis.com/youtube/v3/playlists",
            params={"part": "snippet,status"},
            headers={
                "Authorization": f"Bearer {creds.token}",
                "Content-Type": "application/json",
            },
            json={
                "snippet": {"title": clean_title[:150], "description": description[:500]},
                "status": {"privacyStatus": privacy_status},
            },
            timeout=15.0,
        )
        if resp.status_code in (200, 201):
            item = resp.json()
            pl = {"id": item["id"], "title": item.get("snippet", {}).get("title", clean_title)}
            ch_name = (ch_rec or {}).get("channel_title", "channel")
            return pl, f"Created playlist **{pl['title']}** on {ch_name} ✅"
        return None, f"Playlist creation failed ({resp.status_code}): {resp.text[:220]}"
    except Exception as exc:
        return None, str(exc)


# ==============================================================================
# 2. 4MB CHUNKED RESUMABLE UPLOAD ENGINE WITH EXPONENTIAL BACKOFF
# ==============================================================================
YOUTUBE_MAX_THUMBNAIL_BYTES: int = 1_900_000  # YouTube hard cap is 2,097,152 bytes (2 MB)


def _prepare_youtube_thumbnail_bytes(
    thumbnail_path: Path,
    *,
    max_bytes: int = YOUTUBE_MAX_THUMBNAIL_BYTES,
    is_short: bool = False,
) -> Tuple[bytes, str]:
    """
    Guarantees every thumbnail uploaded to YouTube Data API v3 (`thumbnails.set`) strictly obeys
    YouTube's hard 2 MB limit & ideal aspect ratio without losing visual sharpness:
    - Long videos (`is_short=False`): crisp 1280x720 high-quality JPEG (~220-400 KB).
    - Vertical Shorts (`is_short=True`): lush 1080x1920 (9:16) cinema poster preserving 100% of the
      uncropped headline & artwork inside YouTube Shorts' center safe zone over a color-matched
      atmospheric blurred backdrop (zero clipped letters!).
    """
    raw = thumbnail_path.read_bytes()
    suffix = thumbnail_path.suffix.lower()
    if (not is_short) and suffix in (".jpg", ".jpeg") and len(raw) <= max_bytes:
        return raw, "image/jpeg"

    try:
        from io import BytesIO
        from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

        with Image.open(BytesIO(raw)) as im:
            rgb = im.convert("RGB")
            if is_short:
                cw, ch = 1080, 1920
                if rgb.height > rgb.width:
                    # Native vertical 9:16 Shorts thumbnail (e.g., generated in Google Flow) -> full-bleed 1080x1920!
                    scale_v = max(cw / float(rgb.width), ch / float(rgb.height))
                    vw, vh = int(round(rgb.width * scale_v)), int(round(rgb.height * scale_v))
                    v_img = rgb.resize((vw, vh), Image.Resampling.LANCZOS)
                    lx = (vw - cw) // 2
                    ty = (vh - ch) // 2
                    out_img = v_img.crop((lx, ty, lx + cw, ty + ch))
                else:
                    # Landscape 16:9 artwork -> lush 1080x1920 vertical Shorts cover with zero cut-off headline letters
                    scale_bg = max(cw / float(rgb.width), ch / float(rgb.height))
                    bg_w, bg_h = int(round(rgb.width * scale_bg)), int(round(rgb.height * scale_bg))
                    bg = rgb.resize((bg_w, bg_h), Image.Resampling.LANCZOS)
                    left = (bg_w - cw) // 2
                    top = (bg_h - ch) // 2
                    bg = bg.crop((left, top, left + cw, top + ch))
                    bg = bg.filter(ImageFilter.GaussianBlur(radius=38))
                    bg = ImageEnhance.Brightness(bg).enhance(0.46)

                    # Place full uncropped 16:9 artwork centered cleanly inside Shorts safe zone
                    fg_w = 1040
                    fg_h = int(round(fg_w * (rgb.height / float(rgb.width))))
                    fg = rgb.resize((fg_w, fg_h), Image.Resampling.LANCZOS)
                    px = (cw - fg_w) // 2
                    py = max(240, (ch - fg_h) // 2 - 70)

                    # Soft shadow + crisp subtle luminous border frame
                    draw = ImageDraw.Draw(bg)
                    draw.rounded_rectangle(
                        [px - 6, py - 6, px + fg_w + 6, py + fg_h + 6],
                        radius=14,
                        fill=(245, 200, 95),
                    )
                    bg.paste(fg, (px, py))
                    out_img = bg
            else:
                out_img = (
                    rgb.resize((1280, 720), Image.Resampling.LANCZOS)
                    if (rgb.width > 1280 or rgb.height > 720)
                    else rgb
                )

            data = raw
            for q in (93, 88, 82, 75, 68):
                buf = BytesIO()
                out_img.save(buf, format="JPEG", quality=q, optimize=True, subsampling=0 if q >= 88 else 2)
                data = buf.getvalue()
                if len(data) <= max_bytes:
                    return data, "image/jpeg"
            return data, "image/jpeg"
    except Exception as exc:
        logger.warning("Pillow thumbnail optimization skipped (%s); sending raw bytes.", exc)
        mime = "image/png" if suffix == ".png" else "image/jpeg"
        return raw, mime


def _wait_for_video_processing(
    creds: Credentials,
    video_id: str,
    *,
    max_wait_sec: float = 45.0,
    poll_interval_sec: float = 3.0,
) -> str:
    """
    Polls YouTube Data API v3 `videos.list(part=processingDetails)` until a newly uploaded Short
    finishes processing (`succeeded`), preventing YouTube from silently ignoring `thumbnails.set`!
    """
    deadline = time.time() + max_wait_sec
    last_status = "unknown"
    while time.time() < deadline:
        try:
            resp = requests.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "processingDetails,status", "id": video_id},
                headers={"Authorization": f"Bearer {creds.token}"},
                timeout=15.0,
            )
            if resp.status_code == 200:
                items = (resp.json() or {}).get("items") or []
                if items:
                    proc = items[0].get("processingDetails") or {}
                    st = str(proc.get("processingStatus") or "").lower()
                    if st:
                        last_status = st
                    if st in ("succeeded", "failed", "terminated"):
                        return st
        except Exception as exc:
            logger.debug("Processing status poll skipped for %s: %s", video_id, exc)
        time.sleep(poll_interval_sec)
    return last_status


def _attach_thumbnail(
    creds: Credentials,
    video_id: str,
    thumbnail_path: Path,
    *,
    is_short: bool = False,
    wait_for_processing: bool = False,
) -> Tuple[bool, str]:
    if not thumbnail_path.exists():
        return False, f"Thumbnail file not found locally ({thumbnail_path.name})."
    try:
        # Refresh OAuth token if expired during a long 300MB+ video upload!
        if getattr(creds, "expired", False) and getattr(creds, "refresh_token", None):
            try:
                creds.refresh(GoogleAuthRequest())
            except Exception as ref_exc:
                logger.warning("Pre-thumbnail token refresh warning: %s", ref_exc)

        if is_short and wait_for_processing:
            _wait_for_video_processing(creds, video_id, max_wait_sec=45.0, poll_interval_sec=3.0)

        payload_bytes, mime = _prepare_youtube_thumbnail_bytes(thumbnail_path, is_short=is_short)
        last_err = ""
        for attempt in range(1, 3):
            resp = requests.post(
                "https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                params={"videoId": video_id, "uploadType": "media"},
                headers={
                    "Authorization": f"Bearer {creds.token}",
                    "Content-Type": mime,
                },
                data=payload_bytes,
                timeout=35.0,
            )
            if resp.status_code in (200, 201):
                dims_lbl = "9:16 Shorts" if is_short else "16:9 HD"
                return True, f"Custom {dims_lbl} thumbnail attached ({len(payload_bytes) // 1024} KB JPEG)"
            # Parse YouTube's exact diagnostic reason so we never guess blindly!
            reason = ""
            api_msg = ""
            try:
                err_obj = resp.json().get("error") or {}
                api_msg = str(err_obj.get("message") or "")
                errs = err_obj.get("errors") or []
                if errs:
                    reason = str(errs[0].get("reason") or "")
            except Exception:
                api_msg = (resp.text or "")[:200]
            last_err = f"HTTP {resp.status_code} ({reason or 'error'}): {api_msg}".strip()
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2.5)
                continue
            break

        if "403" in last_err and ("forbidden" in last_err.lower() or "permissions" in last_err.lower() or "verify" in last_err.lower()):
            return False, (
                f"YouTube blocked custom thumbnail ({last_err}). Verify your YouTube channel by phone at "
                "https://www.youtube.com/verify (Intermediate Features) to unlock custom thumbnails."
            )
        logger.warning("Thumbnail attachment failed for %s: %s", video_id, last_err)
        return False, last_err
    except Exception as exc:
        logger.warning("Thumbnail attachment warning for %s: %s", video_id, exc)
        return False, str(exc)


_SHORT_DETECT_CACHE: Dict[str, bool] = {}


def extract_youtube_video_id(url_or_id: str) -> str:
    """Extracts an 11-character YouTube video ID from any watch/shorts/studio/youtu.be URL or raw ID."""
    import re as _re

    raw = (url_or_id or "").strip()
    if not raw:
        return ""
    if _re.fullmatch(r"[A-Za-z0-9_-]{11}", raw):
        return raw
    for pat in (
        r"[?&]v=([A-Za-z0-9_-]{11})",
        r"youtu\.be/([A-Za-z0-9_-]{11})",
        r"/shorts/([A-Za-z0-9_-]{11})",
        r"/video/([A-Za-z0-9_-]{11})",
        r"/embed/([A-Za-z0-9_-]{11})",
    ):
        m = _re.search(pat, raw)
        if m:
            return m.group(1)
    return ""


def is_youtube_short_video(video_id: str) -> bool:
    """
    Accurately classifies whether an existing YouTube `video_id` is a YouTube Short (`True`) or
    a regular Long-Form Video (`False`) via lightweight HEAD check on `/shorts/{video_id}`
    (YouTube returns HTTP 200 for Shorts and HTTP 303 redirect to `/watch?v=...` for Long videos).
    """
    vid = extract_youtube_video_id(video_id)
    if not vid:
        return False
    if vid in _SHORT_DETECT_CACHE:
        return _SHORT_DETECT_CACHE[vid]
    try:
        resp = requests.head(
            f"https://www.youtube.com/shorts/{vid}",
            allow_redirects=False,
            timeout=6.0,
        )
        is_sh = (resp.status_code == 200)
        _SHORT_DETECT_CACHE[vid] = is_sh
        return is_sh
    except Exception:
        return False


def _parse_iso8601_duration_sec(iso_dur: str) -> int:
    import re as _re

    m = _re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", (iso_dur or "").strip())
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def list_recent_channel_videos(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    *,
    channel_id: Optional[str] = None,
    max_results: int = 12,
) -> List[Dict[str, Any]]:
    """
    Fetches the connected YouTube channel's recent uploaded videos (including private/unlisted/public)
    with exact duration & Long-vs-Short classification so the user can pick any already-published
    Long Video to attach a thumbnail or link from Step 2 Shorts!
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    creds, _ = get_valid_youtube_credentials(cfg, database, channel_id=channel_id)
    if creds is None:
        return []
    hdrs = {"Authorization": f"Bearer {creds.token}"}
    try:
        ch_r = requests.get(
            "https://www.googleapis.com/youtube/v3/channels",
            params={"part": "contentDetails", "mine": "true"},
            headers=hdrs,
            timeout=15.0,
        )
        if ch_r.status_code != 200:
            return []
        ch_items = (ch_r.json() or {}).get("items") or []
        uploads_pl = (
            ch_items[0].get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
            if ch_items
            else None
        )
        if not uploads_pl:
            return []
        pl_r = requests.get(
            "https://www.googleapis.com/youtube/v3/playlistItems",
            params={"part": "contentDetails", "playlistId": uploads_pl, "maxResults": min(25, max_results)},
            headers=hdrs,
            timeout=15.0,
        )
        if pl_r.status_code != 200:
            return []
        vids = [
            it.get("contentDetails", {}).get("videoId")
            for it in ((pl_r.json() or {}).get("items") or [])
            if it.get("contentDetails", {}).get("videoId")
        ]
        if not vids:
            return []
        vd_r = requests.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={"part": "snippet,contentDetails,status,statistics", "id": ",".join(vids)},
            headers=hdrs,
            timeout=15.0,
        )
        if vd_r.status_code != 200:
            return []
        results: List[Dict[str, Any]] = []
        for item in (vd_r.json() or {}).get("items") or []:
            vid = str(item.get("id") or "")
            snip = item.get("snippet") or {}
            cdet = item.get("contentDetails") or {}
            stat = item.get("status") or {}
            vstats = item.get("statistics") or {}
            thumbs = snip.get("thumbnails") or {}
            thumb_url = (
                (thumbs.get("high") or {}).get("url")
                or (thumbs.get("medium") or {}).get("url")
                or (thumbs.get("default") or {}).get("url")
                or ""
            )
            dur_s = _parse_iso8601_duration_sec(str(cdet.get("duration") or ""))
            title = str(snip.get("title") or "Untitled")
            is_sh = (dur_s > 0 and dur_s <= 62) or ("#shorts" in title.lower())
            if vid:
                _SHORT_DETECT_CACHE[vid] = is_sh
            views_n = int(vstats.get("viewCount") or 0)
            likes_n = int(vstats.get("likeCount") or 0)
            comments_n = int(vstats.get("commentCount") or 0)
            results.append(
                {
                    "video_id": vid,
                    "title": title,
                    "published_at": str(snip.get("publishedAt") or ""),
                    "thumbnail_url": thumb_url,
                    "duration_sec": dur_s,
                    "is_short": is_sh,
                    "privacy": str(stat.get("privacyStatus") or ""),
                    "views": views_n,
                    "likes": likes_n,
                    "comments": comments_n,
                    "watch_url": f"https://www.youtube.com/shorts/{vid}" if is_sh else f"https://www.youtube.com/watch?v={vid}",
                    "studio_url": f"https://studio.youtube.com/video/{vid}/edit",
                }
            )
        return results
    except Exception as exc:
        logger.info("Recent channel videos lookup skipped: %s", exc)
        return []


def attach_thumbnail_to_published_video(
    video_id: str,
    thumbnail_path: Path,
    *,
    is_short: bool = False,
    channel_id: Optional[str] = None,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Tuple[bool, str]:
    """Attaches or updates a custom thumbnail directly on an already-published Long or Short YouTube video."""
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    vid = (video_id or "").strip()
    if not vid:
        return False, "Missing YouTube video ID."
    creds, _ = get_valid_youtube_credentials(cfg, database, channel_id=channel_id)
    if creds is None:
        return False, "Selected YouTube channel is not authenticated. Reconnect it first."
    return _attach_thumbnail(creds, vid, thumbnail_path, is_short=is_short, wait_for_processing=is_short)


def _add_video_to_playlist(creds: Credentials, video_id: str, playlist_id: str) -> bool:
    if not playlist_id or playlist_id == "NONE":
        return False
    try:
        resp = requests.post(
            "https://www.googleapis.com/youtube/v3/playlistItems",
            params={"part": "snippet"},
            headers={
                "Authorization": f"Bearer {creds.token}",
                "Content-Type": "application/json",
            },
            json={
                "snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {"kind": "youtube#video", "videoId": video_id},
                }
            },
            timeout=15.0,
        )
        return resp.status_code in (200, 201)
    except Exception as exc:
        logger.warning("Playlist routing skipped: %s", exc)
        return False


def _resumable_upload_via_googleapiclient(
    creds: Credentials,
    video_path: Path,
    body: Dict[str, Any],
    progress_cb: Callable[[int, str], None],
    *,
    notify_subscribers: bool = True,
) -> Optional[str]:
    """
    Uses `googleapiclient.http.MediaFileUpload(..., chunksize=4*1024*1024, resumable=True)`
    targeting `videos.insert` with exponential backoff on retriable HTTP/network drops.
    """
    try:
        from googleapiclient.discovery import build  # type: ignore
        from googleapiclient.errors import HttpError  # type: ignore
        from googleapiclient.http import MediaFileUpload  # type: ignore

        youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
        media = MediaFileUpload(
            str(video_path),
            mimetype="video/mp4",
            chunksize=CHUNK_SIZE_BYTES,
            resumable=True,
        )
        request = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
            notifySubscribers=bool(notify_subscribers),
        )

        response = None
        retry = 0
        max_retries = 6
        while response is None:
            try:
                status, response = request.next_chunk()
                if status:
                    pct = int(status.progress() * 100)
                    progress_cb(min(95, pct), f"Uploading video... ({pct}%)")
            except HttpError as he:
                if he.resp.status in (500, 502, 503, 504, 429) and retry < max_retries:
                    retry += 1
                    wait = min(32.0, 2.0 ** retry)
                    progress_cb(min(90, 10 * retry), f"Transient HTTP {he.resp.status}; backing off {wait:.0f}s...")
                    time.sleep(wait)
                else:
                    raise
            except (OSError, ConnectionError, TimeoutError) as net_err:
                if retry < max_retries:
                    retry += 1
                    wait = min(32.0, 2.0 ** retry)
                    progress_cb(min(90, 10 * retry), f"Network drop ({net_err}); resuming in {wait:.0f}s...")
                    time.sleep(wait)
                else:
                    raise

        if response and response.get("id"):
            return str(response["id"])
    except ImportError:
        return None
    return None


def _resumable_upload_from_cloud_stream(
    creds: Credentials,
    *,
    chunk_iter: Any,
    total_size: int,
    body: Dict[str, Any],
    progress_cb: Callable[[int, str], None],
    source_label: str = "cloud",
    notify_subscribers: bool = True,
) -> str:
    """
    Streams video chunks directly from GCS or Google Drive into YouTube Data API v3's
    resumable upload endpoint — ZERO permanent local disk file required!
    """
    if total_size <= 0:
        raise RuntimeError(f"Cloud video stream reported invalid size: {total_size}")
    init_resp = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos",
        params={
            "uploadType": "resumable",
            "part": "snippet,status",
            "notifySubscribers": "true" if notify_subscribers else "false",
        },
        headers={
            "Authorization": f"Bearer {creds.token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(total_size),
            "X-Upload-Content-Type": "video/mp4",
        },
        json=body,
        timeout=30.0,
    )
    if init_resp.status_code not in (200, 201):
        raise RuntimeError(f"Resumable upload init failed ({init_resp.status_code}): {init_resp.text[:300]}")
    upload_url = init_resp.headers.get("Location")
    if not upload_url:
        raise RuntimeError("Missing resumable upload Location header from YouTube API.")

    offset = 0
    max_retries = 6
    for chunk in chunk_iter:
        if not chunk:
            continue
        end_byte = offset + len(chunk) - 1
        headers = {
            "Authorization": f"Bearer {creds.token}",
            "Content-Length": str(len(chunk)),
            "Content-Type": "video/mp4",
            "Content-Range": f"bytes {offset}-{end_byte}/{total_size}",
        }
        for attempt in range(1, max_retries + 1):
            try:
                resp = requests.put(upload_url, headers=headers, data=chunk, timeout=180.0)
                if resp.status_code in (200, 201):
                    progress_cb(96, f"Video upload finalized from {source_label}! Attaching metadata...")
                    return str(resp.json()["id"])
                if resp.status_code == 308:
                    offset = end_byte + 1
                    pct = int((offset / float(total_size)) * 95)
                    progress_cb(pct, f"Streaming from {source_label} → YouTube ({pct}%)")
                    break
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
                    wait = min(32.0, 2.0 ** attempt)
                    progress_cb(int((offset / float(total_size)) * 95), f"HTTP {resp.status_code}; retrying in {wait:.0f}s...")
                    time.sleep(wait)
                    continue
                raise RuntimeError(f"Cloud stream chunk upload failed ({resp.status_code}): {resp.text[:250]}")
            except (requests.RequestException, OSError, TimeoutError) as net_err:
                if attempt < max_retries:
                    wait = min(32.0, 2.0 ** attempt)
                    progress_cb(int((offset / float(total_size)) * 95), f"Network drop ({net_err}); retrying in {wait:.0f}s...")
                    time.sleep(wait)
                    continue
                raise
    raise RuntimeError(f"Cloud stream from {source_label} ended before YouTube finalized the upload.")


def _resumable_upload_via_rest_chunks(
    creds: Credentials,
    video_path: Path,
    body: Dict[str, Any],
    progress_cb: Callable[[int, str], None],
    *,
    notify_subscribers: bool = True,
) -> str:
    """
    Pure-REST YouTube Data API v3 4MB chunked resumable upload fallback with exponential backoff
    (guarantees resumable uploads work even if `google-api-python-client` is not installed).
    """
    file_size = video_path.stat().st_size
    init_resp = requests.post(
        "https://www.googleapis.com/upload/youtube/v3/videos",
        params={
            "uploadType": "resumable",
            "part": "snippet,status",
            "notifySubscribers": "true" if notify_subscribers else "false",
        },
        headers={
            "Authorization": f"Bearer {creds.token}",
            "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(file_size),
            "X-Upload-Content-Type": "video/mp4",
        },
        json=body,
        timeout=30.0,
    )
    if init_resp.status_code not in (200, 201):
        raise RuntimeError(f"Resumable upload init failed ({init_resp.status_code}): {init_resp.text[:300]}")

    upload_url = init_resp.headers.get("Location")
    if not upload_url:
        raise RuntimeError("Missing resumable upload Location header from YouTube API.")

    offset = 0
    max_retries = 6
    with open(video_path, "rb") as fp:
        while offset < file_size:
            fp.seek(offset)
            chunk = fp.read(CHUNK_SIZE_BYTES)
            end_byte = offset + len(chunk) - 1
            headers = {
                "Authorization": f"Bearer {creds.token}",
                "Content-Length": str(len(chunk)),
                "Content-Type": "video/mp4",
                "Content-Range": f"bytes {offset}-{end_byte}/{file_size}",
            }
            for attempt in range(1, max_retries + 1):
                try:
                    resp = requests.put(upload_url, headers=headers, data=chunk, timeout=120.0)
                    if resp.status_code in (200, 201):
                        progress_cb(96, "Video upload finalized! Attaching metadata...")
                        return str(resp.json()["id"])
                    if resp.status_code == 308:
                        range_hdr = resp.headers.get("Range", "")
                        if "-" in range_hdr:
                            offset = int(range_hdr.split("-")[1]) + 1
                        else:
                            offset = end_byte + 1
                        pct = int((offset / float(file_size)) * 95)
                        progress_cb(pct, f"Uploading video... ({pct}%)")
                        break
                    if resp.status_code in (429, 500, 502, 503, 504) and attempt < max_retries:
                        wait = min(32.0, 2.0 ** attempt)
                        progress_cb(int((offset / float(file_size)) * 95), f"HTTP {resp.status_code}; retrying in {wait:.0f}s...")
                        time.sleep(wait)
                        continue
                    raise RuntimeError(f"Chunk upload failed ({resp.status_code}): {resp.text[:250]}")
                except (requests.RequestException, OSError) as net_exc:
                    if attempt < max_retries:
                        wait = min(32.0, 2.0 ** attempt)
                        time.sleep(wait)
                        continue
                    raise RuntimeError(f"Resumable upload aborted after retries: {net_exc}") from net_exc

    raise RuntimeError("Upload finished without receiving YouTube video ID.")


def sanitize_youtube_tags(
    tags: List[str],
    *,
    max_total_chars: int = 440,
    max_tag_len: int = 55,
    max_count: int = 30,
) -> List[str]:
    """
    Strictly sanitizes video tags to comply with YouTube Data API v3 rules (preventing HTTP 400 `invalidTags`):
    - Strips `<`, `>`, `#`, quotes, pipes, newlines, and control characters
    - Trims each tag to <= `max_tag_len` chars
    - Deduplicates case-insensitively
    - Enforces total serialized length (including YouTube's quotes around multi-word tags & commas) <= `max_total_chars` (hard API cap is 500)
    """
    import re as _re

    cleaned: List[str] = []
    seen: set = set()
    used_chars = 0
    for raw in tags or []:
        if not raw:
            continue
        t = str(raw)
        # Remove angle brackets, hashtags, quotes, backslashes, control chars, and extra whitespace
        t = _re.sub(r"[<>\"'`#|\\/\r\n\t]+", " ", t)
        t = _re.sub(r"[\x00-\x1f\x7f]", "", t)
        t = _re.sub(r"\s+", " ", t).strip(" ,.;:-_")
        if len(t) < 2:
            continue
        if len(t) > max_tag_len:
            t = t[:max_tag_len].rsplit(" ", 1)[0].strip(" ,.;:-_") or t[:max_tag_len].strip()
        if len(t) < 2:
            continue
        key = t.casefold()
        if key in seen:
            continue
        # YouTube counts multi-word tags as wrapped in double quotes + comma separator
        cost = len(t) + (2 if " " in t else 0) + (1 if cleaned else 0)
        if used_chars + cost > max_total_chars:
            continue
        seen.add(key)
        cleaned.append(t)
        used_chars += cost
        if len(cleaned) >= max_count:
            break
    return cleaned


def _sanitize_youtube_text(text: str, max_len: int) -> str:
    """Removes angle brackets `<` / `>` which YouTube Data API v3 rejects in title/description."""
    import re as _re

    cleaned = _re.sub(r"[<>]", "", (text or "").strip())
    return cleaned[:max_len].strip()


def build_related_videos_description_block(
    related_videos: Sequence[Dict[str, str]],
    *,
    playlist_id: str = "",
    language_tone: str = "",
) -> str:
    """
    Formats a clean clickable `📺 WATCH NEXT / RELATED VIDEOS` block for YouTube descriptions
    from channel/series videos (`[{'video_id': '...', 'title': '...'}]`).
    """
    lang_low = (language_tone or "").lower()
    is_hinglish = "hinglish" in lang_low
    is_hindi = "hindi" in lang_low and not is_hinglish
    header = (
        "📺 संबंधित वीडियो ज़रूर देखें (WATCH NEXT):"
        if is_hindi
        else ("📺 YEH RELATED VIDEOS BHI DEKHO (WATCH NEXT):" if is_hinglish else "📺 WATCH NEXT / RELATED VIDEOS:")
    )
    lines: List[str] = []
    seen: set = set()
    for rv in related_videos or []:
        vid = extract_youtube_video_id(str(rv.get("video_id") or rv.get("url") or ""))
        if not vid or vid in seen:
            continue
        seen.add(vid)
        rtitle = _sanitize_youtube_text(str(rv.get("title") or "Related Video"), 88)
        lines.append(f"▶ {rtitle}: https://youtu.be/{vid}")
        if len(lines) >= 4:
            break
    pl_clean = (playlist_id or "").strip()
    if pl_clean and pl_clean != "NONE":
        lines.append(f"📂 Full Series / Playlist: https://www.youtube.com/playlist?list={pl_clean}")
    if not lines:
        return ""
    return f"{header}\n" + "\n".join(lines)


def post_youtube_top_comment(
    creds: Credentials,
    video_id: str,
    comment_text: str,
) -> Optional[str]:
    """
    Posts a constructive discussion & related-videos top comment under a published YouTube video
    via YouTube Data API v3 `commentThreads.insert` (powered by `youtube.force-ssl` scope).
    Returns the created comment thread ID on success, or None (non-fatal if comments are off or video is private).
    """
    txt = _sanitize_youtube_text(comment_text, 2000)
    if not txt or not (video_id or "").strip():
        return None
    try:
        resp = requests.post(
            "https://www.googleapis.com/youtube/v3/commentThreads",
            params={"part": "snippet"},
            headers={
                "Authorization": f"Bearer {creds.token}",
                "Content-Type": "application/json",
            },
            json={
                "snippet": {
                    "videoId": video_id.strip(),
                    "topLevelComment": {"snippet": {"textOriginal": txt}},
                }
            },
            timeout=15.0,
        )
        if resp.status_code in (200, 201):
            return str(resp.json().get("id") or "")
        logger.info("YouTube top comment skipped (HTTP %s): %s", resp.status_code, resp.text[:180])
    except Exception as exc:
        logger.info("YouTube top comment post skipped: %s", exc)
    return None


def build_short_funnel_description(
    *,
    topic: str,
    language_tone: str,
    short_hook_script: str = "",
    long_video_url: str = "",
    tags: Optional[List[str]] = None,
) -> str:
    """
    Builds a high-conversion YouTube Shorts description that guides viewers to tap YouTube's
    clickable `▶ Related video` pill right above the Short title (since YouTube disables clickable
    URLs inside Shorts descriptions) while preserving the canonical URL for search/desktop reference.
    """
    url_clean = (long_video_url or "").strip()
    lang_low = (language_tone or "").lower()
    is_hinglish = "hinglish" in lang_low
    is_hindi = "hindi" in lang_low and not is_hinglish

    lines: List[str] = []
    if url_clean:
        if is_hindi:
            lines.append("▶️ पूरा वीडियो देखें: नीचे Short के टाइटल के ठीक ऊपर दिए गए ▶ वीडियो लिंक पर टैप करें!")
            lines.append(f"🔗 Full Video: {url_clean}")
        elif is_hinglish:
            lines.append("▶️ Poora Video Dekho: Neeche Short title ke theek upar diye gaye ▶ video link par tap karo!")
            lines.append(f"🔗 Full Video: {url_clean}")
        else:
            lines.append("▶️ Watch the Full Video: Tap the ▶ linked video right above this Short's title!")
            lines.append(f"🔗 Full Video: {url_clean}")
        lines.append("")

    if (short_hook_script or "").strip():
        lines.append(short_hook_script.strip())
        lines.append("")

    # Add compact relevant hashtags (#Shorts always first!)
    hashtags: List[str] = ["#Shorts"]
    seen_h = {"shorts"}
    for t in (tags or [])[:6]:
        tok = "".join(ch for ch in t if ch.isalnum())
        if len(tok) >= 3 and tok.lower() not in seen_h:
            seen_h.add(tok.lower())
            hashtags.append(f"#{tok}")
            if len(hashtags) >= 5:
                break
    lines.append(" ".join(hashtags))
    return "\n".join(lines).strip()


_GENERIC_SHORT_TITLE_RE = re.compile(
    r"^(?:"
    r"untitled(?:\s+video)?|"
    r"(?:detail\s+|viral\s+|extra\s+)?short\s*#?\d*|"
    r"highlight\s*#?\d*|"
    r"viral\s+moment\s*#?\d*|"
    r"scene\s*#?\d*|"
    r"(?:visual_hook_0_45s|core_act|micro_retention_loop|climax_aha|outro_cta|proof_twist)"
    r")$",
    re.IGNORECASE,
)
_SHORT_PREFIX_STRIP_RE = re.compile(
    r"^(?:(?:detail|viral|extra)\s+)?short\s*#?\d*\s*[—–\-:]\s*",
    re.IGNORECASE,
)


def resolve_guaranteed_short_title(
    raw_title: str = "",
    *,
    fallback_title: str = "",
    topic: str = "",
    detail_label: str = "",
    suffix_tag: str = "#Shorts",
) -> str:
    """
    Guarantees every YouTube Short / Meta Reel gets a clean, non-empty, <=100-char title
    ending with `#Shorts` — never blank, never `Untitled Video`, and never generic `Scene 4`.
    """
    def _clean_candidate(val: str) -> str:
        s = re.sub(r"\s+", " ", str(val or "")).strip()
        if not s:
            return ""
        # Normalize accidental `@shorts` typo -> `#Shorts`
        s = re.sub(r"(?i)@shorts\b", "#Shorts", s)
        s = _SHORT_PREFIX_STRIP_RE.sub("", s).strip(" -—–:|")
        s_no_tag = re.sub(r"(?i)#shorts\b", "", s).strip(" -—–:|")
        if not s_no_tag or _GENERIC_SHORT_TITLE_RE.match(s_no_tag):
            return ""
        return _sanitize_youtube_text(s, 100)

    chosen = ""
    for cand in (raw_title, detail_label, fallback_title, topic):
        c = _clean_candidate(cand)
        if c:
            chosen = c
            break
    if not chosen:
        chosen = "Must-See Breakdown"

    if suffix_tag:
        if "#shorts" in chosen.lower():
            # Normalize casing cleanly to `#Shorts`
            chosen = re.sub(r"(?i)#shorts\b", suffix_tag, chosen).strip()
        else:
            max_base = max(20, 100 - len(suffix_tag) - 1)
            base = chosen
            if len(base) > max_base:
                cut = base[:max_base].rsplit(" ", 1)[0].strip()
                base = cut if len(cut) >= max_base // 2 else base[:max_base].strip()
            chosen = f"{base} {suffix_tag}".strip()

    return _sanitize_youtube_text(chosen, 100) or f"Must-See Breakdown {suffix_tag}".strip()


_FINANCE_YMYL_DISCLAIMER = (
    "⚠️ Disclaimer: For educational illustration only — not personalized financial, tax, or investment advice."
)
# Repurposed legacy channels (e.g. MacroCurve Finance's 2016 subscribers) where notifying old mismatched
# subscribers would depress initial CTR while YouTube rebuilds the US topic audience graph.
_SUPPRESS_LEGACY_SUB_NOTIFY_CHANNELS = {
    c.strip()
    for c in os.getenv("OMNI_SUPPRESS_SUB_NOTIFY_CHANNELS", "UCScMS_zhwD_MHYvmxJRcFMg").split(",")
    if c.strip()
}


def _infer_contains_synthetic_media(
    proj_rec: Optional[Dict[str, Any]],
    *,
    channel_id: Optional[str] = None,
) -> bool:
    """
    Returns True when a project depicts realistic AI-generated real-world scenes/events
    (e.g. Veo / Omni / Flow Hero footage on Geopolitics, History, or real-world documentary topics),
    and False for pure 2D/3D educational diagrams, charts, maps, or stylized comic panels.
    """
    if not isinstance(proj_rec, dict):
        return False
    a1 = proj_rec.get("agent1_data") if isinstance(proj_rec.get("agent1_data"), dict) else {}
    a2 = proj_rec.get("agent2_data") if isinstance(proj_rec.get("agent2_data"), dict) else {}
    a3 = proj_rec.get("agent3_data") if isinstance(proj_rec.get("agent3_data"), dict) else {}
    niche = str(a1.get("niche") or proj_rec.get("niche") or "").lower()
    # Stylized comic/mythology and pure chart/diagram explainers are obviously animated/illustrated
    if "religious" in niche or "devotional" in niche or "myth" in niche:
        return False
    realistic_niche = any(k in niche for k in ("geopolitics", "history", "news", "documentary")) or (
        str(channel_id or "").strip() == "UCnayJjtG-gXpnFKbXw7N03w"
    )
    if not realistic_niche:
        return False
    scenes = a2.get("scenes") if isinstance(a2.get("scenes"), list) else []
    for sc in scenes:
        if not isinstance(sc, dict):
            continue
        am = str(sc.get("asset_mode") or "").lower()
        if any(tok in am for tok in ("veo", "omni", "flow_hero", "ai_video", "hero_video")):
            return True
    for art in (a3.get("scene_artifacts") or []):
        if isinstance(art, dict) and any(
            tok in str(art.get("engine") or art.get("mode") or "").lower()
            for tok in ("veo", "omni", "flow_hero")
        ):
            return True
    return False


def run_agent4_youtube_publish(
    project_id: str,
    *,
    video_path: Path,
    thumbnail_path: Optional[Path],
    title: str,
    description: str,
    exact_chapters_text: str,
    tags: List[str],
    privacy_status: str = "private",
    scheduled_publish_at_iso: Optional[str] = None,
    playlist_id: Optional[str] = None,
    channel_id: Optional[str] = None,
    category_id: str = "27",
    is_short: bool = False,
    linked_long_video_url: Optional[str] = None,
    related_videos: Optional[List[Dict[str, str]]] = None,
    auto_post_related_comment: bool = False,
    related_comment_text: str = "",
    default_language: str = "",
    contains_synthetic_media: Optional[bool] = None,
    notify_subscribers: Optional[bool] = None,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Agent4Output:
    """
    Executes Agent 4 (Direct YouTube Publisher Agent) targeting the exact selected `channel_id`:
    - Supports sequential 2-step Long Video -> Short Video publishing where the Short embeds
      the published Long Video's YouTube URL directly in its description!
    - Sanitizes title, description & tags strictly for YouTube Data API v3 (zero `invalidTags` 400 errors!).
    - Uploads video using resumable chunked upload with automatic retry & fallback.
    - Attaches thumbnail & adds to playlist on that channel.
    - Updates SQLite `publish_records` and preserves the canonical Long Video URL in `projects`.
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    record_id = f"pub_{uuid.uuid4().hex[:10]}"

    local_video_exists = bool(video_path and Path(video_path).exists() and Path(video_path).stat().st_size >= 8192)
    proj_rec_pre = database.get_project(project_id) if project_id else None
    cloud_stream_ref: Optional[Dict[str, Any]] = None
    if not local_video_exists:
        try:
            from storage.gdrive_sync import get_cloud_media_ref, infer_media_rel_key

            rel_key_yt = infer_media_rel_key(video_path, proj_rec_pre)
            cloud_stream_ref = get_cloud_media_ref(project_id, proj_rec_pre, rel_key_yt)
        except Exception:
            cloud_stream_ref = None
        if not cloud_stream_ref:
            raise FileNotFoundError(f"Video file not found locally or in cloud backup: {video_path}")

    creds, ch_rec = get_valid_youtube_credentials(cfg, database, channel_id=channel_id)
    if creds is None:
        raise RuntimeError(
            "Selected YouTube channel is not connected. Reconnect it in Channel settings before publishing."
        )
    target_ch_name = (ch_rec or {}).get("channel_title") or "Connected YouTube Channel"

    proj_rec = database.get_project(project_id) if project_id else None
    proj_a1 = (proj_rec or {}).get("agent1_data") if isinstance((proj_rec or {}).get("agent1_data"), dict) else {}

    final_desc = description.strip()
    linked_related_ids: List[str] = []
    if is_short:
        # Guide Shorts viewers to the clickable `▶ Related video` pill above the Short title
        # (since YouTube disables clickable URLs inside Shorts descriptions) while retaining the reference URL.
        linked_clean = (linked_long_video_url or "").strip()
        if linked_clean and linked_clean not in final_desc:
            lang_low_sh = str(proj_a1.get("language_tone") or default_language or "").lower()
            if "hindi" in lang_low_sh and "hinglish" not in lang_low_sh:
                lead_line = f"▶️ पूरा वीडियो देखें: नीचे टाइटल के ठीक ऊपर दिए गए ▶ वीडियो लिंक पर टैप करें!\n🔗 Full Video: {linked_clean}"
            elif "hinglish" in lang_low_sh:
                lead_line = f"▶️ Poora Video Dekho: Neeche title ke theek upar diye gaye ▶ video link par tap karo!\n🔗 Full Video: {linked_clean}"
            else:
                lead_line = f"▶️ Watch Full Video: Tap the ▶ linked video right above this Short's title!\n🔗 Full Video: {linked_clean}"
            final_desc = f"{lead_line}\n\n{final_desc}".strip()
        if related_videos:
            rv_blk = build_related_videos_description_block(
                related_videos,
                playlist_id=playlist_id or "",
                language_tone=str(proj_a1.get("language_tone") or default_language),
            )
            if rv_blk and "youtu.be/" not in final_desc:
                final_desc = f"{final_desc}\n\n{rv_blk}".strip()
            linked_related_ids = [
                extract_youtube_video_id(str(rv.get("video_id") or rv.get("url") or ""))
                for rv in related_videos
                if extract_youtube_video_id(str(rv.get("video_id") or rv.get("url") or ""))
            ]
        if "#shorts" not in final_desc.lower():
            final_desc = f"{final_desc}\n\n#Shorts".strip()
    else:
        # Ensure exact scene-based chapters & clickable Related Videos are embedded in the Long Video description
        if exact_chapters_text.strip() and "00:00" not in final_desc:
            final_desc = f"{final_desc}\n\n⏱️ CHAPTERS:\n{exact_chapters_text.strip()}"
        if related_videos:
            rv_blk = build_related_videos_description_block(
                related_videos,
                playlist_id=playlist_id or "",
                language_tone=str(proj_a1.get("language_tone") or default_language),
            )
            if rv_blk and "WATCH NEXT" not in final_desc:
                final_desc = f"{final_desc}\n\n{rv_blk}".strip()
            linked_related_ids = [
                extract_youtube_video_id(str(rv.get("video_id") or rv.get("url") or ""))
                for rv in related_videos
                if extract_youtube_video_id(str(rv.get("video_id") or rv.get("url") or ""))
            ]
    proj_fallback_title = str(
        proj_a1.get("selected_title")
        or ((proj_a1.get("title_options") or [""])[0] if isinstance(proj_a1.get("title_options"), list) else "")
        or (proj_rec or {}).get("topic")
        or ""
    ).strip()
    proj_topic = str((proj_rec or {}).get("topic") or "").strip()

    if is_short:
        safe_title = resolve_guaranteed_short_title(
            title,
            fallback_title=proj_fallback_title,
            topic=proj_topic,
        )
    else:
        raw_clean = _sanitize_youtube_text(title, 100)
        if not raw_clean or raw_clean.lower() == "untitled video":
            raw_clean = _sanitize_youtube_text(proj_fallback_title or proj_topic, 100)
        safe_title = raw_clean or "Untitled Video"

    eff_cid = str(channel_id or (ch_rec or {}).get("channel_id") or "").strip()
    niche_low = str(proj_a1.get("niche") or (proj_rec or {}).get("niche") or "").lower()
    is_finance_ymyl = eff_cid == "UCScMS_zhwD_MHYvmxJRcFMg" or "finance" in niche_low or "investing" in niche_low
    if is_finance_ymyl and "not personalized" not in final_desc.lower() and "financial advice" not in final_desc.lower():
        final_desc = f"{final_desc}\n\n{_FINANCE_YMYL_DISCLAIMER}".strip()

    safe_desc = _sanitize_youtube_text(final_desc, 4950)
    safe_tags = sanitize_youtube_tags(tags, max_total_chars=440)

    eff_synthetic = (
        bool(contains_synthetic_media)
        if contains_synthetic_media is not None
        else _infer_contains_synthetic_media(proj_rec, channel_id=eff_cid)
    )
    eff_notify_subs = (
        bool(notify_subscribers)
        if notify_subscribers is not None
        else (eff_cid not in _SUPPRESS_LEGACY_SUB_NOTIFY_CHANNELS)
    )

    # YouTube requires privacyStatus='private' when `publishAt` scheduling is specified
    effective_privacy = "private" if scheduled_publish_at_iso else privacy_status.lower()
    status_block: Dict[str, Any] = {
        "privacyStatus": effective_privacy,
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": eff_synthetic,
    }
    if scheduled_publish_at_iso:
        status_block["publishAt"] = scheduled_publish_at_iso

    snippet_block: Dict[str, Any] = {
        "title": safe_title,
        "description": safe_desc,
        "tags": safe_tags,
        "categoryId": category_id,
    }
    if (default_language or "").strip():
        dl_clean = default_language.strip()[:12]
        snippet_block["defaultLanguage"] = dl_clean
        snippet_block["defaultAudioLanguage"] = dl_clean

    body: Dict[str, Any] = {
        "snippet": snippet_block,
        "status": status_block,
    }

    job_key = f"{project_id}_yt_upload_short" if is_short else f"{project_id}_yt_upload_long"
    job_type_key = "youtube_upload_short" if is_short else "youtube_upload_long"
    upload_kind_lbl = "Hook Short (9:16)" if is_short else "Full-Length Video (16:9)"

    def _on_progress(pct: int, msg: str) -> None:
        database.upsert_publish_record(
            record_id=record_id,
            project_id=project_id,
            title=safe_title,
            privacy_status=effective_privacy,
            scheduled_publish_at=scheduled_publish_at_iso,
            playlist_id=playlist_id,
            upload_progress_pct=pct,
            status="uploading",
        )
        database.upsert_job(
            job_id=job_key,
            project_id=project_id,
            job_type=job_type_key,
            label=f"Uploading {upload_kind_lbl} to {target_ch_name}",
            status="running",
            progress_pct=pct,
            message=msg,
        )

    def _do_upload(upload_body: Dict[str, Any]) -> str:
        extra_up_kw = {"notify_subscribers": False} if not eff_notify_subs else {}
        if not local_video_exists and cloud_stream_ref:
            if cloud_stream_ref.get("provider") == "gcs":
                from storage.cloud_sync import iter_gcs_object_chunks

                total_sz, c_iter = iter_gcs_object_chunks(
                    str(cloud_stream_ref["object_name"]),
                    chunk_size=CHUNK_SIZE_BYTES,
                )
                return _resumable_upload_from_cloud_stream(
                    creds,
                    chunk_iter=c_iter,
                    total_size=total_sz,
                    body=upload_body,
                    progress_cb=_on_progress,
                    source_label="GCS",
                    **extra_up_kw,
                )
            if cloud_stream_ref.get("provider") == "gdrive":
                from storage.gdrive_sync import iter_gdrive_file_chunks

                total_sz, c_iter = iter_gdrive_file_chunks(
                    str(cloud_stream_ref["file_id"]),
                    db=database,
                    chunk_size=CHUNK_SIZE_BYTES,
                )
                return _resumable_upload_from_cloud_stream(
                    creds,
                    chunk_iter=c_iter,
                    total_size=total_sz,
                    body=upload_body,
                    progress_cb=_on_progress,
                    source_label="Google Drive",
                    **extra_up_kw,
                )
        vid = _resumable_upload_via_googleapiclient(
            creds,
            video_path,
            upload_body,
            _on_progress,
            **extra_up_kw,
        )
        if not vid:
            vid = _resumable_upload_via_rest_chunks(
                creds,
                video_path,
                upload_body,
                _on_progress,
                **extra_up_kw,
            )
        return vid

    _on_progress(2, f"Starting {upload_kind_lbl} upload to YouTube...")
    try:
        video_id = _do_upload(body)
    except Exception as exc:
        if "invalidtags" in str(exc).lower() or "invalid video keywords" in str(exc).lower():
            logger.warning("YouTube rejected sanitized tags (%s); retrying upload with safe compact tags.", exc)
            _on_progress(4, "Adjusting video keywords for YouTube & retrying upload...")
            fallback_body = json.loads(json.dumps(body))
            fallback_body["snippet"]["tags"] = sanitize_youtube_tags(
                [t for t in safe_tags if t.isascii()], max_total_chars=260, max_count=12
            )
            try:
                video_id = _do_upload(fallback_body)
            except Exception as exc2:
                if "invalidtags" in str(exc2).lower() or "invalid video keywords" in str(exc2).lower():
                    fallback_body["snippet"].pop("tags", None)
                    video_id = _do_upload(fallback_body)
                else:
                    raise
        else:
            raise

    thumb_ok = False
    thumb_detail = ""
    if thumbnail_path and not thumbnail_path.exists():
        try:
            from storage.cloud_sync import ensure_project_renders_local

            ensure_project_renders_local(project_id, (proj_rec or {}).get("agent3_data"), db=database)
        except Exception:
            pass
    if thumbnail_path and thumbnail_path.exists():
        if is_short:
            _on_progress(97, "Waiting for YouTube Shorts processing & attaching 9:16 thumbnail...")
        else:
            _on_progress(97, "Optimizing & attaching video thumbnail (<2 MB)...")
        thumb_ok, thumb_detail = _attach_thumbnail(
            creds,
            video_id,
            thumbnail_path,
            is_short=is_short,
            wait_for_processing=is_short,
        )

    if playlist_id and playlist_id != "NONE":
        _on_progress(99, "Adding video to playlist...")
        _add_video_to_playlist(creds, video_id, playlist_id)

    pinned_comment_id: Optional[str] = None
    if auto_post_related_comment and effective_privacy != "private":
        c_txt = (related_comment_text or "").strip()
        if not c_txt:
            rv_c = build_related_videos_description_block(
                related_videos or [],
                playlist_id=playlist_id or "",
                language_tone=str(proj_a1.get("language_tone") or default_language),
            )
            q_line = (
                (proj_a1.get("common_audience_questions") or [""])[0]
                if isinstance(proj_a1.get("common_audience_questions"), list) and proj_a1.get("common_audience_questions")
                else f"What surprised you most about {proj_topic or safe_title}? Drop your thoughts below!"
            )
            c_txt = f"💬 {q_line}\n\n{rv_c}".strip() if rv_c else f"💬 {q_line}"
        if c_txt:
            pinned_comment_id = post_youtube_top_comment(creds, video_id, c_txt)

    watch_url = f"https://www.youtube.com/shorts/{video_id}" if is_short else f"https://www.youtube.com/watch?v={video_id}"
    studio_url = f"https://studio.youtube.com/video/{video_id}/edit"

    database.upsert_publish_record(
        record_id=record_id,
        project_id=project_id,
        title=safe_title,
        privacy_status=effective_privacy,
        scheduled_publish_at=scheduled_publish_at_iso,
        playlist_id=playlist_id,
        video_id=video_id,
        studio_url=studio_url,
        watch_url=watch_url,
        upload_progress_pct=100,
        status="Published (Short)" if is_short else "Published (Full Video)",
    )
    database.upsert_job(
        job_id=job_key,
        project_id=project_id,
        job_type=job_type_key,
        label=f"Uploading {upload_kind_lbl} to {target_ch_name}",
        status="completed",
        progress_pct=100,
        message=f"{upload_kind_lbl} published to YouTube!",
        output_path=watch_url,
    )
    try:
        pub_cid = str((ch_rec or {}).get("channel_id") or channel_id or "").strip()
        if pub_cid:
            database.auto_mark_calendar_slot_published(
                pub_cid,
                "short" if is_short else "long",
                title=safe_title,
                youtube_video_id=video_id,
                youtube_url=watch_url,
                project_id=project_id,
            )
    except Exception as cal_exc:
        logger.debug("Calendar auto-mark skipped: %s", cal_exc)

    out = Agent4Output(
        record_id=record_id,
        video_id=video_id,
        watch_url=watch_url,
        studio_url=studio_url,
        title=safe_title,
        privacy_status=effective_privacy,
        scheduled_publish_at=scheduled_publish_at_iso,
        playlist_id=playlist_id,
        thumbnail_attached=thumb_ok,
        is_short=is_short,
        linked_long_video_url=(linked_long_video_url or "").strip() or None,
        related_videos_linked=linked_related_ids,
        pinned_comment_id=pinned_comment_id,
        status="Published",
        note=(
            (
                f"Hook Short published to '{target_ch_name}' with Full Video URL & custom 9:16 thumbnail."
                if thumb_ok
                else f"Hook Short published to '{target_ch_name}' with Full Video URL (thumbnail note: {thumb_detail or 'not attached'})."
            )
            if is_short
            else (
                f"Full-Length Video published to '{target_ch_name}' with chapters & custom thumbnail."
                if thumb_ok
                else f"Full-Length Video published to '{target_ch_name}' with chapters (thumbnail note: {thumb_detail or 'not attached'})."
            )
        ),
    )
    # Preserve the Long Video's canonical youtube_video_id & watch_url when publishing a Short in Step 2,
    # while saving the Short's URL on short_only projects (or projects that have no youtube_url yet).
    if is_short:
        existing_yt_url = str((proj_rec or {}).get("youtube_url") or "").strip()
        if existing_yt_url:
            database.update_project_stage(
                project_id,
                current_step=4,
                status="Published",
                agent4_data=out.model_dump(),
            )
        else:
            database.update_project_stage(
                project_id,
                current_step=4,
                status="Published",
                agent4_data=out.model_dump(),
                youtube_video_id=video_id,
                youtube_url=watch_url,
            )
    else:
        database.update_project_stage(
            project_id,
            current_step=4,
            status="Published",
            agent4_data=out.model_dump(),
            youtube_video_id=video_id,
            youtube_url=watch_url,
        )
    return out


# ==============================================================================
# 7. CHANNEL BRANDING READ & SYNC (Description, Keywords, Country, Banner Art)
# ==============================================================================
def fetch_youtube_channel_branding(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    *,
    channel_id: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], str]:
    """Reads live snippet + brandingSettings (description, keywords, banner URL, thumbnail) for the channel."""
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    creds, ch_rec = get_valid_youtube_credentials(cfg, database, channel_id=channel_id)
    if creds is None:
        return None, "Channel is not authenticated. Reconnect it before syncing branding."

    try:
        from googleapiclient.discovery import build

        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        target_cid = (channel_id or (ch_rec or {}).get("channel_id") or "").strip()
        req = (
            yt.channels().list(part="snippet,brandingSettings,statistics", id=target_cid, maxResults=1)
            if target_cid
            else yt.channels().list(part="snippet,brandingSettings,statistics", mine=True, maxResults=1)
        )
        resp = req.execute()
        items = resp.get("items") or []
        if not items:
            return None, "YouTube returned no channel record for this account."
        item = items[0]
        snip = item.get("snippet") or {}
        brand = (item.get("brandingSettings") or {}).get("channel") or {}
        b_img = (item.get("brandingSettings") or {}).get("image") or {}
        thumbs = snip.get("thumbnails") or {}
        pic_url = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url", "")
        return {
            "channel_id": item.get("id", target_cid),
            "channel_title": snip.get("title", ""),
            "description": brand.get("description") or snip.get("description") or "",
            "keywords": brand.get("keywords") or "",
            "country": brand.get("country") or snip.get("country") or "IN",
            "banner_url": b_img.get("bannerExternalUrl") or "",
            "profile_pic_url": pic_url,
            "subscriber_count": int((item.get("statistics") or {}).get("subscriberCount") or 0),
        }, "Loaded live channel branding from YouTube."
    except Exception as exc:
        return None, f"Could not load YouTube channel branding: {exc}"


def update_youtube_channel_branding(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    *,
    channel_id: Optional[str] = None,
    description: Optional[str] = None,
    keywords: Optional[str] = None,
    country: Optional[str] = None,
    banner_image_path: Optional[Path] = None,
) -> Tuple[bool, str]:
    """
    Pushes Banner art (via `channelBanners.insert`), Channel Description, Keywords, and Country
    to the connected YouTube channel (`channels.update(part='brandingSettings')`).
    Note: YouTube Data API v3 does not allow updating profile avatars directly; Studio link handles avatars.
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    creds, ch_rec = get_valid_youtube_credentials(cfg, database, channel_id=channel_id)
    if creds is None:
        return False, "Channel is not authenticated. Reconnect it before updating YouTube branding."

    try:
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload

        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        target_cid = (channel_id or (ch_rec or {}).get("channel_id") or "").strip()
        req = (
            yt.channels().list(part="brandingSettings", id=target_cid, maxResults=1)
            if target_cid
            else yt.channels().list(part="brandingSettings", mine=True, maxResults=1)
        )
        cur_resp = req.execute()
        items = cur_resp.get("items") or []
        if not items:
            return False, "Could not locate channel on YouTube to update branding."
        cur_item = items[0]
        resolved_cid = cur_item["id"]
        branding = dict(cur_item.get("brandingSettings") or {})
        ch_block = dict(branding.get("channel") or {})
        img_block = dict(branding.get("image") or {})

        updated_parts: List[str] = []
        if description is not None:
            ch_block["description"] = description.strip()[:1000]
            updated_parts.append("Channel Bio")
        if keywords is not None:
            ch_block["keywords"] = keywords.strip()[:500]
            updated_parts.append("SEO Keywords")
        if country is not None and country.strip():
            ch_block["country"] = country.strip()[:8]
            updated_parts.append("Country")

        if banner_image_path is not None and Path(banner_image_path).exists():
            bp = Path(banner_image_path)
            # Ensure banner meets YouTube minimum 2048x1152 dimensions (2560x1440 recommended)
            up_banner_p = bp
            try:
                from PIL import Image

                with Image.open(bp) as im:
                    if im.width < 2048 or im.height < 1152:
                        up_banner_p = bp.with_name(f"{bp.stem}_2560x1440.png")
                        im.convert("RGB").resize((2560, 1440), Image.Resampling.LANCZOS).save(up_banner_p, format="PNG")
            except Exception:
                pass
            mime = "image/png" if up_banner_p.suffix.lower() == ".png" else "image/jpeg"
            media = MediaFileUpload(str(up_banner_p), mimetype=mime, resumable=False)
            ban_res = yt.channelBanners().insert(media_body=media).execute()
            ext_url = (ban_res or {}).get("url", "")
            if ext_url:
                img_block["bannerExternalUrl"] = ext_url
                updated_parts.append("Channel Banner")

        branding["channel"] = ch_block
        if img_block:
            branding["image"] = img_block

        yt.channels().update(
            part="brandingSettings",
            body={"id": resolved_cid, "brandingSettings": branding},
        ).execute()
        summary_str = ", ".join(updated_parts) if updated_parts else "channel branding"
        return True, f"Updated {summary_str} live on YouTube!"
    except Exception as exc:
        return False, f"YouTube branding update failed: {exc}"


def _format_duration_label(duration_sec: int) -> str:
    sec = max(0, int(duration_sec or 0))
    hrs, rem = divmod(sec, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins}:{secs:02d}"


def _safe_int(val: Any) -> int:
    try:
        return int(val or 0)
    except Exception:
        return 0


def fetch_youtube_channel_dashboard(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    *,
    channel_id: Optional[str] = None,
    max_videos: int = 50,
) -> Dict[str, Any]:
    """
    Fetches live YouTube channel statistics AND the channel's uploaded videos
    (Longs + Shorts, including Public / Unlisted / Private / Scheduled) with
    per-video views, likes, comments, duration, thumbnails, and engagement stats
    using the already-connected OAuth token (`youtube.readonly` / `youtube`).
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    creds, _ = get_valid_youtube_credentials(cfg, database, channel_id=channel_id)
    if creds is None:
        return {
            "ok": False,
            "error": "YouTube channel token is missing or expired. Reconnect this channel to view live statistics.",
            "channel": {},
            "summary": {},
            "videos": [],
        }

    hdrs = {"Authorization": f"Bearer {creds.token}"}
    try:
        ch_r = requests.get(
            "https://www.googleapis.com/youtube/v3/channels",
            params={"part": "snippet,statistics,contentDetails,brandingSettings", "mine": "true"},
            headers=hdrs,
            timeout=15.0,
        )
        if ch_r.status_code != 200:
            return {
                "ok": False,
                "error": f"YouTube channels API returned HTTP {ch_r.status_code}.",
                "channel": {},
                "summary": {},
                "videos": [],
            }
        ch_items = (ch_r.json() or {}).get("items") or []
        if not ch_items:
            return {
                "ok": False,
                "error": "No YouTube channel found for this OAuth token.",
                "channel": {},
                "summary": {},
                "videos": [],
            }

        ch_raw = ch_items[0]
        resolved_cid = str(ch_raw.get("id") or channel_id or "")
        snip = ch_raw.get("snippet") or {}
        stats = ch_raw.get("statistics") or {}
        cdet = ch_raw.get("contentDetails") or {}
        branding = ch_raw.get("brandingSettings") or {}
        ch_thumbs = snip.get("thumbnails") or {}
        avatar_url = (
            (ch_thumbs.get("high") or {}).get("url")
            or (ch_thumbs.get("medium") or {}).get("url")
            or (ch_thumbs.get("default") or {}).get("url")
            or ""
        )
        custom_url = str(snip.get("customUrl") or "")
        channel_url = (
            f"https://www.youtube.com/{custom_url}"
            if custom_url.startswith("@")
            else (f"https://www.youtube.com/channel/{resolved_cid}" if resolved_cid else "")
        )
        studio_channel_url = f"https://studio.youtube.com/channel/{resolved_cid}" if resolved_cid else "https://studio.youtube.com"

        sub_count = _safe_int(stats.get("subscriberCount"))
        total_views = _safe_int(stats.get("viewCount"))
        total_videos = _safe_int(stats.get("videoCount"))
        hidden_subs = bool(stats.get("hiddenSubscriberCount"))
        uploads_pl = str((cdet.get("relatedPlaylists") or {}).get("uploads") or "")

        channel_info: Dict[str, Any] = {
            "channel_id": resolved_cid,
            "title": str(snip.get("title") or "Connected Channel"),
            "custom_url": custom_url,
            "description": str(snip.get("description") or ""),
            "country": str(snip.get("country") or (branding.get("channel") or {}).get("country") or ""),
            "published_at": str(snip.get("publishedAt") or ""),
            "avatar_url": avatar_url,
            "banner_url": str((branding.get("image") or {}).get("bannerExternalUrl") or ""),
            "subscriber_count": sub_count,
            "hidden_subscriber_count": hidden_subs,
            "view_count": total_views,
            "video_count": total_videos,
            "channel_url": channel_url,
            "studio_url": studio_channel_url,
        }

        # Collect video IDs from the channel's uploads playlist (paginated cleanly up to max_videos)
        target_max = max(1, min(100, int(max_videos or 50)))
        video_ids: List[str] = []
        next_token: Optional[str] = None
        if uploads_pl:
            while len(video_ids) < target_max:
                batch_n = min(50, target_max - len(video_ids))
                pl_params: Dict[str, Any] = {
                    "part": "contentDetails",
                    "playlistId": uploads_pl,
                    "maxResults": batch_n,
                }
                if next_token:
                    pl_params["pageToken"] = next_token
                pl_r = requests.get(
                    "https://www.googleapis.com/youtube/v3/playlistItems",
                    params=pl_params,
                    headers=hdrs,
                    timeout=15.0,
                )
                if pl_r.status_code != 200:
                    break
                pl_json = pl_r.json() or {}
                for it in pl_json.get("items") or []:
                    vid = str((it.get("contentDetails") or {}).get("videoId") or "").strip()
                    if vid and vid not in video_ids:
                        video_ids.append(vid)
                next_token = pl_json.get("nextPageToken")
                if not next_token:
                    break

        # Fetch rich per-video snippets, durations, privacy status & live statistics in chunks of 50
        videos: List[Dict[str, Any]] = []
        for start_i in range(0, len(video_ids), 50):
            chunk_ids = video_ids[start_i : start_i + 50]
            vd_r = requests.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "snippet,contentDetails,status,statistics", "id": ",".join(chunk_ids)},
                headers=hdrs,
                timeout=15.0,
            )
            if vd_r.status_code != 200:
                continue
            for item in (vd_r.json() or {}).get("items") or []:
                vid = str(item.get("id") or "")
                v_snip = item.get("snippet") or {}
                v_cdet = item.get("contentDetails") or {}
                v_stat = item.get("status") or {}
                v_metrics = item.get("statistics") or {}
                v_thumbs = v_snip.get("thumbnails") or {}
                thumb_url = (
                    (v_thumbs.get("high") or {}).get("url")
                    or (v_thumbs.get("medium") or {}).get("url")
                    or (v_thumbs.get("default") or {}).get("url")
                    or ""
                )
                dur_s = _parse_iso8601_duration_sec(str(v_cdet.get("duration") or ""))
                title = str(v_snip.get("title") or "Untitled")
                is_sh = (dur_s > 0 and dur_s <= 62) or ("#shorts" in title.lower())
                if vid:
                    _SHORT_DETECT_CACHE[vid] = is_sh
                views_n = _safe_int(v_metrics.get("viewCount"))
                likes_n = _safe_int(v_metrics.get("likeCount"))
                comments_n = _safe_int(v_metrics.get("commentCount"))
                eng_pct = round(((likes_n + comments_n) / views_n) * 100.0, 2) if views_n > 0 else 0.0
                privacy = str(v_stat.get("privacyStatus") or "unknown").lower()
                publish_at = str(v_stat.get("publishAt") or "")
                videos.append(
                    {
                        "video_id": vid,
                        "title": title,
                        "description": str(v_snip.get("description") or ""),
                        "published_at": str(v_snip.get("publishedAt") or ""),
                        "publish_at": publish_at,
                        "thumbnail_url": thumb_url,
                        "duration_sec": dur_s,
                        "duration_label": _format_duration_label(dur_s),
                        "is_short": is_sh,
                        "format": "Short" if is_sh else "Long",
                        "privacy": privacy,
                        "views": views_n,
                        "likes": likes_n,
                        "comments": comments_n,
                        "engagement_pct": eng_pct,
                        "watch_url": f"https://www.youtube.com/shorts/{vid}" if is_sh else f"https://www.youtube.com/watch?v={vid}",
                        "studio_url": f"https://studio.youtube.com/video/{vid}/edit",
                    }
                )

        # Rollup metrics across fetched uploads
        shorts_count = sum(1 for v in videos if v["is_short"])
        long_count = len(videos) - shorts_count
        public_count = sum(1 for v in videos if v["privacy"] == "public")
        private_unlisted_count = len(videos) - public_count
        recent_views_sum = sum(v["views"] for v in videos)
        recent_likes_sum = sum(v["likes"] for v in videos)
        recent_comments_sum = sum(v["comments"] for v in videos)
        avg_views = (
            int(round(total_views / total_videos))
            if total_videos > 0
            else (int(round(recent_views_sum / len(videos))) if videos else 0)
        )
        avg_eng = round(((recent_likes_sum + recent_comments_sum) / recent_views_sum) * 100.0, 2) if recent_views_sum > 0 else 0.0
        top_video = max(videos, key=lambda x: x["views"]) if videos else None

        return {
            "ok": True,
            "error": "",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "channel": channel_info,
            "summary": {
                "fetched_videos_count": len(videos),
                "long_count": long_count,
                "shorts_count": shorts_count,
                "public_count": public_count,
                "private_or_unlisted_count": private_unlisted_count,
                "recent_views_sum": recent_views_sum,
                "recent_likes_sum": recent_likes_sum,
                "recent_comments_sum": recent_comments_sum,
                "avg_views_per_video": avg_views,
                "avg_engagement_pct": avg_eng,
                "top_video": top_video,
            },
            "videos": videos,
        }
    except Exception as exc:
        logger.warning("Channel dashboard fetch failed for %s: %s", channel_id, exc)
        return {
            "ok": False,
            "error": f"Could not load channel statistics: {exc}",
            "channel": {},
            "summary": {},
            "videos": [],
        }


def fetch_all_channels_overview(
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> List[Dict[str, Any]]:
    """
    Fetches lightweight side-by-side live statistics (Subscribers, Total Views, Total Videos)
    across all connected YouTube channels for the multi-channel comparison view.
    """
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    channels = list_connected_youtube_channels(cfg, database)
    rows: List[Dict[str, Any]] = []
    for ch in channels:
        cid = str(ch.get("channel_id") or "")
        title = str(ch.get("channel_title") or "Connected Channel")
        custom_url = str(ch.get("custom_url") or "")
        creds, _ = get_valid_youtube_credentials(cfg, database, channel_id=cid)
        if creds is None:
            rows.append(
                {
                    "channel_id": cid,
                    "title": title,
                    "custom_url": custom_url,
                    "subscribers": 0,
                    "views": 0,
                    "videos": 0,
                    "avg_views": 0,
                    "auth_ok": False,
                }
            )
            continue
        try:
            resp = requests.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={"part": "snippet,statistics", "mine": "true"},
                headers={"Authorization": f"Bearer {creds.token}"},
                timeout=10.0,
            )
            if resp.status_code == 200:
                items = (resp.json() or {}).get("items") or []
                if items:
                    it = items[0]
                    st_d = it.get("statistics") or {}
                    sn_d = it.get("snippet") or {}
                    subs = _safe_int(st_d.get("subscriberCount"))
                    vws = _safe_int(st_d.get("viewCount"))
                    vids = _safe_int(st_d.get("videoCount"))
                    rows.append(
                        {
                            "channel_id": str(it.get("id") or cid),
                            "title": str(sn_d.get("title") or title),
                            "custom_url": str(sn_d.get("customUrl") or custom_url),
                            "subscribers": subs,
                            "views": vws,
                            "videos": vids,
                            "avg_views": int(round(vws / vids)) if vids > 0 else 0,
                            "auth_ok": True,
                        }
                    )
                    continue
        except Exception as exc:
            logger.debug("Overview fetch skipped for %s: %s", cid, exc)
        rows.append(
            {
                "channel_id": cid,
                "title": title,
                "custom_url": custom_url,
                "subscribers": 0,
                "views": 0,
                "videos": 0,
                "avg_views": 0,
                "auth_ok": True,
            }
        )
    return rows


def push_youtube_localizations_and_captions(
    video_id: str,
    dub_manifest: Dict[str, Any],
    *,
    default_language: str = "en",
    selected_lang_codes: Optional[List[str]] = None,
    push_titles_and_descriptions: bool = True,
    channel_id: Optional[str] = None,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """
    Pushes ALL generated localized Titles & Descriptions (`videos.update(part='snippet,localizations')`)
    AND uploads synced `.srt` closed captions (`captions.insert`) directly to an uploaded YouTube video!

    Note on YouTube Data API v3:
      - Localized titles & descriptions work with standard `youtube` scope.
      - Caption track uploads (`captions.insert`) require `youtube.force-ssl` scope; if an older token
        lacks it, localizations still succeed and `captions_need_reauth=True` is returned cleanly.
      - Secondary dubbed `.m4a` audio tracks have no public YouTube Data API v3 endpoint yet;
        `studio_languages_url` points directly to YouTube Studio -> Languages for fast upload.
    """
    vid = (video_id or "").strip()
    studio_url = f"https://studio.youtube.com/video/{vid}/translations" if vid else "https://studio.youtube.com"
    if not vid:
        return {
            "ok": False,
            "localizations_pushed": [],
            "captions_uploaded": [],
            "captions_need_reauth": False,
            "studio_languages_url": studio_url,
            "message": "Video ID is required to push localizations and captions.",
        }

    cfg = config or OmniStudioConfig()
    database = db or get_db()
    creds, _ch_rec = get_valid_youtube_credentials(cfg, database, channel_id=channel_id)
    if creds is None:
        return {
            "ok": False,
            "localizations_pushed": [],
            "captions_uploaded": [],
            "captions_need_reauth": False,
            "studio_languages_url": studio_url,
            "message": "Selected YouTube channel is not authenticated. Reconnect it in Channels first.",
        }

    langs_dict = (dub_manifest or {}).get("languages") or {}
    if not isinstance(langs_dict, dict) or not langs_dict:
        return {
            "ok": False,
            "localizations_pushed": [],
            "captions_uploaded": [],
            "captions_need_reauth": False,
            "studio_languages_url": studio_url,
            "message": "No generated dub languages found in manifest. Generate a Multi-Language Dub Pack first.",
        }

    target_entries: List[Tuple[str, Dict[str, Any]]] = []
    for lcode, entry in langs_dict.items():
        if not isinstance(entry, dict):
            continue
        if selected_lang_codes and lcode not in selected_lang_codes:
            continue
        target_entries.append((lcode, entry))

    if not target_entries:
        return {
            "ok": False,
            "localizations_pushed": [],
            "captions_uploaded": [],
            "captions_need_reauth": False,
            "studio_languages_url": studio_url,
            "message": "No matching languages selected to push.",
        }

    headers_auth = {"Authorization": f"Bearer {creds.token}"}
    localizations_pushed: List[str] = []
    captions_uploaded: List[str] = []
    captions_need_reauth = False
    errors: List[str] = []

    # 1. Fetch existing video snippet & localizations, then push merged localized titles & descriptions
    if push_titles_and_descriptions:
        try:
            r_get = requests.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "snippet,localizations", "id": vid},
                headers=headers_auth,
                timeout=15.0,
            )
            if r_get.status_code != 200:
                return {
                    "ok": False,
                    "localizations_pushed": [],
                    "captions_uploaded": [],
                    "captions_need_reauth": False,
                    "studio_languages_url": studio_url,
                    "message": f"Could not fetch video {vid} on YouTube (HTTP {r_get.status_code}): {r_get.text[:220]}",
                }
            items = (r_get.json() or {}).get("items") or []
            if not items:
                return {
                    "ok": False,
                    "localizations_pushed": [],
                    "captions_uploaded": [],
                    "captions_need_reauth": False,
                    "studio_languages_url": studio_url,
                    "message": f"Video {vid} not found on the connected YouTube channel.",
                }
            cur_item = items[0]
            snip = dict(cur_item.get("snippet") or {})
            locs = dict(cur_item.get("localizations") or {})

            eff_def_lang = (snip.get("defaultLanguage") or default_language or "en").strip()[:12]
            snip_update: Dict[str, Any] = {
                "title": str(snip.get("title") or "")[:100],
                "description": str(snip.get("description") or "")[:5000],
                "categoryId": str(snip.get("categoryId") or "27"),
                "defaultLanguage": eff_def_lang,
            }
            if snip.get("tags"):
                snip_update["tags"] = snip["tags"]
            if snip.get("defaultAudioLanguage"):
                snip_update["defaultAudioLanguage"] = snip["defaultAudioLanguage"]

            for _lcode, entry in target_entries:
                yt_code = str(entry.get("youtube_code") or "").strip()
                tr_title = str(entry.get("title") or "").strip()[:100]
                tr_desc = str(entry.get("description") or "").strip()[:5000]
                if not yt_code or not tr_title:
                    continue
                locs[yt_code] = {"title": tr_title, "description": tr_desc or snip_update["description"]}
                localizations_pushed.append(yt_code)

            if localizations_pushed:
                r_put = requests.put(
                    "https://www.googleapis.com/youtube/v3/videos",
                    params={"part": "snippet,localizations"},
                    headers={**headers_auth, "Content-Type": "application/json"},
                    json={"id": vid, "snippet": snip_update, "localizations": locs},
                    timeout=20.0,
                )
                if r_put.status_code not in (200, 204):
                    errors.append(f"Localizations update HTTP {r_put.status_code}: {r_put.text[:200]}")
                    localizations_pushed = []
        except Exception as exc:
            errors.append(f"Localizations push error: {exc}")
            localizations_pushed = []

    # 2. Upload synced UTF-8 `.srt` closed caption tracks via `captions.insert` (requires youtube.force-ssl)
    existing_cap_langs: Dict[str, str] = {}
    try:
        r_list = requests.get(
            "https://www.googleapis.com/youtube/v3/captions",
            params={"part": "snippet", "videoId": vid},
            headers=headers_auth,
            timeout=15.0,
        )
        if r_list.status_code == 200:
            for cit in (r_list.json() or {}).get("items") or []:
                cs = cit.get("snippet") or {}
                if cs.get("language"):
                    existing_cap_langs[str(cs["language"]).lower()] = str(cit.get("id") or "")
        elif r_list.status_code == 403:
            captions_need_reauth = True
    except Exception as exc:
        logger.debug("Captions list check skipped: %s", exc)

    if not captions_need_reauth:
        boundary = f"omni_cap_{uuid.uuid4().hex[:12]}"
        for _lcode, entry in target_entries:
            yt_code = str(entry.get("youtube_code") or "").strip()
            srt_raw = str(entry.get("srt_path") or "").strip()
            if not yt_code or not srt_raw:
                continue
            srt_p = Path(srt_raw)
            if not srt_p.is_file() or srt_p.stat().st_size < 10:
                continue
            srt_bytes = srt_p.read_bytes()
            cap_name = str(entry.get("native_name") or yt_code)[:60]
            existing_id = existing_cap_langs.get(yt_code.lower(), "")
            if existing_id:
                meta_obj: Dict[str, Any] = {"id": existing_id, "snippet": {"name": cap_name, "isDraft": False}}
                method = "PUT"
            else:
                meta_obj = {
                    "snippet": {
                        "videoId": vid,
                        "language": yt_code,
                        "name": cap_name,
                        "isDraft": False,
                    }
                }
                method = "POST"

            meta_bytes = json.dumps(meta_obj, ensure_ascii=False).encode("utf-8")
            multipart_body = (
                f"--{boundary}\r\n"
                f"Content-Type: application/json; charset=UTF-8\r\n\r\n"
            ).encode("utf-8") + meta_bytes + (
                f"\r\n--{boundary}\r\n"
                f"Content-Type: application/octet-stream\r\n\r\n"
            ).encode("utf-8") + srt_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

            try:
                r_cap = requests.request(
                    method,
                    "https://www.googleapis.com/upload/youtube/v3/captions",
                    params={"part": "snippet", "uploadType": "multipart"},
                    headers={
                        **headers_auth,
                        "Content-Type": f"multipart/related; boundary={boundary}",
                    },
                    data=multipart_body,
                    timeout=30.0,
                )
                if r_cap.status_code in (200, 201):
                    captions_uploaded.append(yt_code)
                elif r_cap.status_code == 403:
                    captions_need_reauth = True
                    break
                else:
                    errors.append(f"Caption {yt_code} HTTP {r_cap.status_code}: {r_cap.text[:140]}")
            except Exception as exc:
                errors.append(f"Caption {yt_code} error: {exc}")

    parts_msg: List[str] = []
    if localizations_pushed:
        parts_msg.append(f"Pushed {len(localizations_pushed)} localized titles & descriptions ({', '.join(localizations_pushed)})")
    if captions_uploaded:
        parts_msg.append(f"uploaded {len(captions_uploaded)} .srt caption tracks")
    if captions_need_reauth:
        parts_msg.append(
            "reconnect channel once in Channels to enable auto .srt caption upload (`youtube.force-ssl`), "
            "or upload the exported .srt files manually in Studio"
        )
    if errors and not parts_msg:
        parts_msg.append("; ".join(errors[:2]))

    ok_flag = bool(localizations_pushed or captions_uploaded)
    return {
        "ok": ok_flag,
        "localizations_pushed": localizations_pushed,
        "captions_uploaded": captions_uploaded,
        "captions_need_reauth": captions_need_reauth,
        "studio_languages_url": studio_url,
        "errors": errors,
        "message": " · ".join(parts_msg) if parts_msg else "No localization updates applied.",
    }

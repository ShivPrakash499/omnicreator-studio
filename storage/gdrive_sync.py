"""
OMNI STUDIO — Google Drive Backup, Cloud Streaming & Local Disk Cleanup (`storage/gdrive_sync.py`)
=================================================================================================
Provides:
  1. Dedicated Google Drive OAuth 2.0 connection (`drive.file` least-privilege scope), persisted
     in SQLite (`oauth_tokens`, provider=`gdrive`) and Streamlit Secrets (`GDRIVE_OAUTH_TOKEN_JSON`).
  2. Idempotent 16 MB resumable uploads organizing every project under:
       `OmniCreator Studio Backups/<Channel Name>/<project_id>_<slug>/`
     backing up 16:9 Long Video, Primary Short, Extra Shorts (`openshorts/`), thumbnails,
     subtitles (`.ass`), `OMNI_GLOBAL_DUB_PACK.zip`, `dub_manifest.json`, `publish_manifest.json`,
     and `project.json`.
  3. Direct Cloud-to-YouTube chunk streaming (`iter_gdrive_file_chunks`), on-demand single-file
     upload (`ensure_media_file_on_gdrive`), and temporary verified Drive reader URLs up to
     1000 MB (`temporary_gdrive_public_url`, revoked in `finally:`).
  4. Unified Meta server-to-server cloud pull URL resolver (`resolve_cloud_pull_url_for_media`)
     preferring GCS temporary public-read ACL when enabled, otherwise uploading to Google Drive
     on demand and returning a verified temporary Drive URL (up to 1000 MB).
  5. Safe local-disk cleanup (`get_local_storage_summary`, `delete_project_local_videos`,
     `delete_all_backed_up_local_videos`) that preserves thumbnails, subtitles & manifests and
     refuses to delete unbacked videos unless explicitly forced.
"""

from __future__ import annotations

import contextlib
import datetime
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

# Ensure macOS Python.org builds always have a valid CA bundle in CLI / worker / tests
if not os.environ.get("SSL_CERT_FILE"):
    try:
        import certifi as _certifi

        _ca_p = _certifi.where()
        if _ca_p and os.path.exists(_ca_p):
            os.environ["SSL_CERT_FILE"] = _ca_p
            os.environ.setdefault("REQUESTS_CA_BUNDLE", _ca_p)
    except Exception:
        pass

import requests
from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials

from storage.db import OmniDatabase, get_db

logger = logging.getLogger("omni_studio.gdrive_sync")

GDRIVE_SCOPES: List[str] = ["https://www.googleapis.com/auth/drive.file"]
GDRIVE_OAUTH_PROVIDER = "gdrive"
GDRIVE_DEFAULT_ROOT_FOLDER = "OmniCreator Studio Backups"
GDRIVE_CHUNK_BYTES = 32 * 1024 * 1024  # 32 MB aligned to 256 KB
GDRIVE_MAX_DIRECT_PULL_BYTES = 1000 * 1024 * 1024  # Align with Meta's ~1 GB file_url limit
_GDRIVE_META_LOCK = threading.Lock()

_DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
_DRIVE_UPLOAD_BASE = "https://www.googleapis.com/upload/drive/v3"
_FOLDER_MIME = "application/vnd.google-apps.folder"
_PROJECTS_ROOT = Path(__file__).resolve().parent.parent / "storage" / "projects"


# ==============================================================================
# 1. HELPERS & OAUTH 2.0
# ==============================================================================
def _sanitize_drive_name(name: str, fallback: str = "Untitled", max_len: int = 80) -> str:
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", (name or "").strip())
    clean = re.sub(r"\s+", " ", clean).strip(" .")
    return (clean[:max_len].strip() or fallback)


def _escape_drive_query(value: str) -> str:
    return (value or "").replace("\\", "\\\\").replace("'", "\\'")


def _guess_mime(path: Path) -> str:
    ext = path.suffix.lower()
    return {
        ".mp4": "video/mp4",
        ".mov": "video/quicktime",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".zip": "application/zip",
        ".json": "application/json",
        ".ass": "text/plain",
        ".srt": "text/plain",
        ".txt": "text/plain",
    }.get(ext, "application/octet-stream")


def _parse_utc_naive_expiry(raw_val: Any) -> Optional[datetime.datetime]:
    """Parses ISO-8601 `expiry` / `expires_at` strings into naive UTC datetime for `google.oauth2.credentials.Credentials`."""
    if not raw_val:
        return None
    if isinstance(raw_val, datetime.datetime):
        return raw_val.astimezone(datetime.timezone.utc).replace(tzinfo=None) if raw_val.tzinfo else raw_val
    try:
        s = str(raw_val).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(s)
        if dt.tzinfo is not None:
            dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return dt
    except Exception:
        return None


def _extract_code(auth_code_or_url: str) -> str:
    txt = (auth_code_or_url or "").strip()
    if "code=" in txt:
        parsed = urllib.parse.urlparse(txt)
        qs = urllib.parse.parse_qs(parsed.query)
        if qs.get("code"):
            return qs["code"][0].strip()
        qs2 = urllib.parse.parse_qs(txt.split("?", 1)[-1])
        if qs2.get("code"):
            return qs2["code"][0].strip()
    return txt


def _extract_state_redirect(auth_code_or_url: str) -> str:
    txt = (auth_code_or_url or "").strip()
    if "state=" in txt:
        parsed = urllib.parse.urlparse(txt)
        qs = urllib.parse.parse_qs(parsed.query)
        raw_st = (qs.get("state") or [""])[0].strip()
        if not raw_st and "?" in txt:
            qs2 = urllib.parse.parse_qs(txt.split("?", 1)[-1])
            raw_st = (qs2.get("state") or [""])[0].strip()
        if raw_st.startswith("gdrive|"):
            cand = raw_st.split("|", 1)[1].strip()
            if cand.startswith(("http://", "https://")):
                return cand
    return ""


def import_gdrive_token_json(
    raw_text: str,
    *,
    db: Optional[OmniDatabase] = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Imports a `GDRIVE_OAUTH_TOKEN_JSON` JSON or TOML snippet directly into SQLite."""
    database = db or get_db()
    txt = (raw_text or "").strip()
    if "GDRIVE_OAUTH_TOKEN_JSON" in txt and "{" in txt:
        txt = txt[txt.find("{") : txt.rfind("}") + 1]
    try:
        tok = json.loads(txt)
        if not isinstance(tok, dict) or not (tok.get("refresh_token") or tok.get("access_token") or tok.get("token")):
            return False, "JSON is missing `refresh_token` or `access_token`.", None
        email = str(tok.get("account_email") or "").strip()
        database.save_oauth_token(
            GDRIVE_OAUTH_PROVIDER,
            tok,
            account_email=email,
            channel_id="gdrive_root",
            channel_title=email or "Google Drive",
            scopes=list(tok.get("scopes") or GDRIVE_SCOPES),
        )
        saved = database.get_oauth_token(GDRIVE_OAUTH_PROVIDER)
        return True, f"Imported Google Drive token ({email or 'Google Drive'}) ✅", saved
    except Exception as exc:
        return False, f"Invalid Drive token JSON: {exc}", None


def build_gdrive_oauth_url(
    client_secrets_path: Optional[Path] = None,
    redirect_uri: str = "https://onebillionviews.streamlit.app",
    *,
    config: Any = None,
    db: Optional[OmniDatabase] = None,
) -> Tuple[Optional[str], str]:
    """Builds a Google Drive OAuth consent URL with `state='gdrive|<redirect_uri>'`."""
    from backend.agent4_youtube_publisher import resolve_oauth_client_config

    oauth_cfg, src_msg = resolve_oauth_client_config(client_secrets_path, config=config, db=db)
    if not oauth_cfg:
        return None, src_msg
    clean_redir = (redirect_uri or "https://onebillionviews.streamlit.app").strip()
    params = {
        "client_id": oauth_cfg["client_id"],
        "redirect_uri": clean_redir,
        "response_type": "code",
        "scope": " ".join(GDRIVE_SCOPES),
        "access_type": "offline",
        "prompt": "consent select_account",
        "state": f"gdrive|{clean_redir}",
    }
    return f"{oauth_cfg['auth_uri']}?{urllib.parse.urlencode(params)}", "OK"


def _fetch_drive_user_info(access_token: str) -> Dict[str, str]:
    try:
        r = requests.get(
            f"{_DRIVE_API_BASE}/about",
            params={"fields": "user(emailAddress,displayName)"},
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=12.0,
        )
        if r.status_code == 200:
            user = (r.json() or {}).get("user") or {}
            return {
                "email": str(user.get("emailAddress") or "").strip(),
                "display_name": str(user.get("displayName") or "").strip(),
            }
    except Exception as exc:
        logger.debug("Drive user info fetch skipped: %s", exc)
    return {"email": "", "display_name": ""}


def exchange_gdrive_oauth_code_and_store(
    auth_code_or_url: str,
    client_secrets_path: Optional[Path] = None,
    redirect_uri: str = "https://onebillionviews.streamlit.app",
    *,
    db: Optional[OmniDatabase] = None,
    config: Any = None,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """Exchanges OAuth code (or pasted token JSON/TOML) for Google Drive tokens, saves to SQLite, and ensures the root backup folder."""
    from backend.agent4_youtube_publisher import resolve_oauth_client_config

    database = db or get_db()
    raw_in = (auth_code_or_url or "").strip()
    if raw_in.startswith("{") or "GDRIVE_OAUTH_TOKEN_JSON" in raw_in:
        return import_gdrive_token_json(raw_in, db=database)

    oauth_cfg, src_msg = resolve_oauth_client_config(client_secrets_path, config=config, db=database)
    if not oauth_cfg:
        return False, src_msg, None

    clean_code = _extract_code(raw_in)
    if not clean_code:
        return False, "Paste the Google Drive authorization code or redirected URL first.", None

    clean_redir = (_extract_state_redirect(raw_in) or redirect_uri or "https://onebillionviews.streamlit.app").strip()
    try:
        resp = requests.post(
            oauth_cfg["token_uri"],
            data={
                "code": clean_code,
                "client_id": oauth_cfg["client_id"],
                "client_secret": oauth_cfg["client_secret"],
                "redirect_uri": clean_redir,
                "grant_type": "authorization_code",
            },
            timeout=15.0,
        )
        if resp.status_code != 200:
            return False, f"Google Drive token exchange failed ({resp.status_code}): {resp.text[:260]}", None
        tok = resp.json()
        access_tok = str(tok.get("access_token") or "")
        expires_in_s = int(tok.get("expires_in") or 3600)
        expiry_iso = (
            datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
            + datetime.timedelta(seconds=max(60, expires_in_s))
        ).isoformat()
        user_info = _fetch_drive_user_info(access_tok) if access_tok else {"email": "", "display_name": ""}
        token_dict = {
            "token": access_tok,
            "access_token": access_tok,
            "refresh_token": tok.get("refresh_token"),
            "token_uri": oauth_cfg["token_uri"],
            "client_id": oauth_cfg["client_id"],
            "client_secret": oauth_cfg["client_secret"],
            "scopes": GDRIVE_SCOPES,
            "account_email": user_info.get("email") or "",
            "expiry": expiry_iso,
        }
        database.save_oauth_token(
            GDRIVE_OAUTH_PROVIDER,
            token_dict,
            account_email=user_info.get("email") or "",
            channel_id="gdrive_root",
            channel_title=user_info.get("display_name") or user_info.get("email") or "Google Drive",
            scopes=GDRIVE_SCOPES,
        )
        if access_tok:
            try:
                folder_id, folder_url = ensure_gdrive_root_folder(db=database, access_token=access_tok)
                if folder_id:
                    database.set_setting("gdrive_root_folder_url", folder_url)
            except Exception as f_exc:
                logger.warning("Drive root folder creation deferred: %s", f_exc)
        saved = database.get_oauth_token(GDRIVE_OAUTH_PROVIDER)
        lbl = user_info.get("email") or user_info.get("display_name") or "Google Drive"
        return True, f"Connected Google Drive: **{lbl}** ✅", saved
    except Exception as exc:
        return False, str(exc), None


def _read_secret_value(name: str) -> str:
    val = os.getenv(name, "").strip()
    if val:
        return val
    try:
        import streamlit as st

        s_val = st.secrets.get(name)
        if s_val:
            return str(s_val).strip()
    except Exception:
        pass
    return ""


def hydrate_gdrive_token_from_env(db: Optional[OmniDatabase] = None) -> bool:
    """Hydrates `GDRIVE_OAUTH_TOKEN_JSON` from env or Streamlit Secrets into SQLite if missing."""
    database = db or get_db()
    if database.get_oauth_token(GDRIVE_OAUTH_PROVIDER):
        return True
    raw = _read_secret_value("GDRIVE_OAUTH_TOKEN_JSON")
    if not raw:
        return False
    try:
        tok = json.loads(raw)
        if not isinstance(tok, dict) or not (tok.get("refresh_token") or tok.get("access_token") or tok.get("token")):
            return False
        email = str(tok.get("account_email") or "").strip()
        database.save_oauth_token(
            GDRIVE_OAUTH_PROVIDER,
            tok,
            account_email=email,
            channel_id="gdrive_root",
            channel_title=email or "Google Drive",
            scopes=list(tok.get("scopes") or GDRIVE_SCOPES),
        )
        return True
    except Exception as exc:
        logger.debug("Could not hydrate GDRIVE_OAUTH_TOKEN_JSON: %s", exc)
        return False


def format_gdrive_secret_toml(token_rec: Dict[str, Any]) -> str:
    """Formats `GDRIVE_OAUTH_TOKEN_JSON = '''...'''` for Streamlit Cloud Secrets."""
    tok_dict = token_rec.get("token_dict") or {}
    tok_json = json.dumps(tok_dict, indent=2, ensure_ascii=False)
    return f"GDRIVE_OAUTH_TOKEN_JSON = '''\n{tok_json}\n'''"


def get_gdrive_credentials(
    db: Optional[OmniDatabase] = None,
    *,
    force_refresh: bool = False,
) -> Optional[Credentials]:
    """Loads Google Drive OAuth credentials from SQLite, refreshing proactively if expiry is missing or imminent."""
    database = db or get_db()
    rec = database.get_oauth_token(GDRIVE_OAUTH_PROVIDER)
    if not rec:
        hydrate_gdrive_token_from_env(database)
        rec = database.get_oauth_token(GDRIVE_OAUTH_PROVIDER)
    if not rec:
        return None
    tok = dict(rec.get("token_dict") or {})
    if not (tok.get("refresh_token") or tok.get("token") or tok.get("access_token")):
        return None
    expiry_dt = _parse_utc_naive_expiry(tok.get("expiry") or tok.get("expires_at"))
    creds = Credentials(
        token=tok.get("token") or tok.get("access_token"),
        refresh_token=tok.get("refresh_token"),
        token_uri=tok.get("token_uri") or "https://oauth2.googleapis.com/token",
        client_id=tok.get("client_id"),
        client_secret=tok.get("client_secret"),
        scopes=list(tok.get("scopes") or GDRIVE_SCOPES),
        expiry=expiry_dt,
    )
    now_utc_naive = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    # CRITICAL: If expiry is missing (None) OR within 2 minutes of expiring (or force_refresh=True),
    # ALWAYS refresh via `refresh_token`! Otherwise google-auth treats expiry=None as never expired -> HTTP 401!
    needs_refresh = (
        force_refresh
        or not creds.token
        or creds.expired
        or expiry_dt is None
        or (expiry_dt - now_utc_naive) < datetime.timedelta(minutes=2)
    )
    if needs_refresh and creds.refresh_token:
        try:
            creds.refresh(GoogleAuthRequest())
            tok["token"] = creds.token
            tok["access_token"] = creds.token
            if creds.expiry is not None:
                exp_val = creds.expiry
                if exp_val.tzinfo is not None:
                    exp_val = exp_val.astimezone(datetime.timezone.utc).replace(tzinfo=None)
                tok["expiry"] = exp_val.isoformat()
            database.save_oauth_token(
                GDRIVE_OAUTH_PROVIDER,
                tok,
                account_email=str(rec.get("account_email") or tok.get("account_email") or ""),
                channel_id="gdrive_root",
                channel_title=str(rec.get("channel_title") or "Google Drive"),
                scopes=list(creds.scopes or GDRIVE_SCOPES),
            )
        except Exception as exc:
            logger.warning("Google Drive token refresh failed: %s", exc)
            return None
    return creds if creds.token else None


def is_gdrive_connected(db: Optional[OmniDatabase] = None) -> bool:
    """Fast local SQLite check (zero network call on Streamlit reruns)."""
    database = db or get_db()
    rec = database.get_oauth_token(GDRIVE_OAUTH_PROVIDER)
    if not rec:
        return False
    tok = rec.get("token_dict") or {}
    return bool(tok.get("refresh_token") or tok.get("token") or tok.get("access_token"))


def get_gdrive_status(db: Optional[OmniDatabase] = None) -> Dict[str, Any]:
    """Returns fast local connection metadata for UI display (zero network calls)."""
    database = db or get_db()
    rec = database.get_oauth_token(GDRIVE_OAUTH_PROVIDER)
    folder_id = (database.get_setting("gdrive_root_folder_id", "") or "").strip()
    folder_url = (database.get_setting("gdrive_root_folder_url", "") or "").strip()
    if not folder_url and folder_id:
        folder_url = f"https://drive.google.com/drive/folders/{folder_id}"
    return {
        "connected": bool(rec and ((rec.get("token_dict") or {}).get("refresh_token") or (rec.get("token_dict") or {}).get("token"))),
        "email": str((rec or {}).get("account_email") or "").strip(),
        "display_name": str((rec or {}).get("channel_title") or "Google Drive").strip(),
        "folder_id": folder_id,
        "folder_url": folder_url,
        "record": rec,
    }


def disconnect_gdrive(db: Optional[OmniDatabase] = None) -> None:
    database = db or get_db()
    database.delete_oauth_token(GDRIVE_OAUTH_PROVIDER)


# ==============================================================================
# 2. DRIVE FOLDERS & IDEMPOTENT 16 MB RESUMABLE UPLOADS
# ==============================================================================
def _find_or_create_drive_folder(
    access_token: str,
    folder_name: str,
    parent_id: Optional[str] = None,
) -> str:
    clean_name = _sanitize_drive_name(folder_name, fallback="Folder", max_len=100)
    q_parts = [
        f"mimeType = '{_FOLDER_MIME}'",
        f"name = '{_escape_drive_query(clean_name)}'",
        "trashed = false",
    ]
    if parent_id:
        q_parts.append(f"'{_escape_drive_query(parent_id)}' in parents")
    headers = {"Authorization": f"Bearer {access_token}"}
    r = requests.get(
        f"{_DRIVE_API_BASE}/files",
        params={"q": " and ".join(q_parts), "fields": "files(id,name)", "pageSize": 5},
        headers=headers,
        timeout=20.0,
    )
    if r.status_code == 200:
        files = (r.json() or {}).get("files") or []
        if files and files[0].get("id"):
            return str(files[0]["id"])

    meta: Dict[str, Any] = {"name": clean_name, "mimeType": _FOLDER_MIME}
    if parent_id:
        meta["parents"] = [parent_id]
    r_c = requests.post(
        f"{_DRIVE_API_BASE}/files",
        params={"fields": "id,name"},
        headers={**headers, "Content-Type": "application/json"},
        json=meta,
        timeout=20.0,
    )
    if r_c.status_code not in (200, 201):
        raise RuntimeError(f"Drive folder creation failed ({r_c.status_code}): {r_c.text[:250]}")
    return str(r_c.json()["id"])


def ensure_gdrive_root_folder(
    db: Optional[OmniDatabase] = None,
    access_token: Optional[str] = None,
) -> Tuple[str, str]:
    database = db or get_db()
    tok = access_token
    if not tok:
        creds = get_gdrive_credentials(database)
        if creds is None:
            raise RuntimeError("Google Drive is not connected.")
        tok = str(creds.token)

    cached_id = (database.get_setting("gdrive_root_folder_id", "") or "").strip()
    if cached_id:
        try:
            r_chk = requests.get(
                f"{_DRIVE_API_BASE}/files/{cached_id}",
                params={"fields": "id,trashed"},
                headers={"Authorization": f"Bearer {tok}"},
                timeout=12.0,
            )
            if r_chk.status_code == 200 and not (r_chk.json() or {}).get("trashed"):
                url = f"https://drive.google.com/drive/folders/{cached_id}"
                database.set_setting("gdrive_root_folder_url", url)
                return cached_id, url
        except Exception:
            pass

    folder_id = _find_or_create_drive_folder(tok, GDRIVE_DEFAULT_ROOT_FOLDER)
    folder_url = f"https://drive.google.com/drive/folders/{folder_id}"
    database.set_setting("gdrive_root_folder_id", folder_id)
    database.set_setting("gdrive_root_folder_url", folder_url)
    return folder_id, folder_url


def _find_existing_drive_file(
    access_token: str,
    filename: str,
    parent_id: str,
) -> Optional[Dict[str, Any]]:
    q = (
        f"name = '{_escape_drive_query(filename)}' and "
        f"'{_escape_drive_query(parent_id)}' in parents and trashed = false"
    )
    r = requests.get(
        f"{_DRIVE_API_BASE}/files",
        params={"q": q, "fields": "files(id,name,size,webViewLink)", "pageSize": 5},
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=20.0,
    )
    if r.status_code == 200:
        files = (r.json() or {}).get("files") or []
        if files:
            return dict(files[0])
    return None


def upload_file_to_gdrive(
    access_token: str,
    local_path: Path,
    filename: str,
    parent_id: str,
    mime_type: Optional[str] = None,
    *,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Idempotent 16 MB chunked resumable upload to Google Drive v3."""
    p = Path(local_path)
    if not p.exists() or not p.is_file():
        raise FileNotFoundError(f"Local file missing for Drive upload: {p}")
    size = int(p.stat().st_size)
    ctype = mime_type or _guess_mime(p)

    existing = _find_existing_drive_file(access_token, filename, parent_id)
    if existing and int(existing.get("size") or -1) == size and size > 0:
        return {
            "file_id": str(existing["id"]),
            "name": filename,
            "size": size,
            "web_view_link": str(existing.get("webViewLink") or f"https://drive.google.com/file/d/{existing['id']}/view"),
            "skipped": True,
        }

    # Initiate resumable upload session (PATCH if overwriting different-size file, else POST)
    if existing and existing.get("id"):
        init_url = f"{_DRIVE_UPLOAD_BASE}/files/{existing['id']}"
        init_method = "PATCH"
        meta: Dict[str, Any] = {"name": filename}
    else:
        init_url = f"{_DRIVE_UPLOAD_BASE}/files"
        init_method = "POST"
        meta = {"name": filename, "parents": [parent_id]}

    with requests.Session() as sess:
        r_init = sess.request(
            init_method,
            init_url,
            params={"uploadType": "resumable", "fields": "id,name,size,webViewLink"},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": ctype,
                "X-Upload-Content-Length": str(size),
            },
            json=meta,
            timeout=30.0,
        )
        if r_init.status_code not in (200, 201):
            raise RuntimeError(f"Drive resumable init failed ({r_init.status_code}): {r_init.text[:260]}")
        upload_uri = r_init.headers.get("Location")
        if not upload_uri:
            raise RuntimeError("Drive resumable init did not return Location header.")

        if size == 0:
            r_empty = sess.put(
                upload_uri,
                headers={"Content-Length": "0", "Content-Type": ctype},
                data=b"",
                timeout=30.0,
            )
            if r_empty.status_code not in (200, 201):
                raise RuntimeError(f"Drive empty file upload failed ({r_empty.status_code}): {r_empty.text[:200]}")
            res_json = r_empty.json()
        else:
            offset = 0
            res_json = {}
            with open(p, "rb") as fh:
                while offset < size:
                    fh.seek(offset)
                    chunk = fh.read(GDRIVE_CHUNK_BYTES)
                    if not chunk:
                        break
                    end_byte = offset + len(chunk) - 1
                    hdrs = {
                        "Content-Length": str(len(chunk)),
                        "Content-Type": ctype,
                        "Content-Range": f"bytes {offset}-{end_byte}/{size}",
                    }
                    for attempt in range(1, 6):
                        try:
                            r_put = sess.put(upload_uri, headers=hdrs, data=chunk, timeout=180.0)
                            if r_put.status_code in (200, 201):
                                res_json = r_put.json() or {}
                                offset = size
                                if progress_cb:
                                    progress_cb(100, f"Drive upload {filename}: {size // (1024*1024)}/{max(1, size // (1024*1024))} MB")
                                break
                            if r_put.status_code == 308:
                                rng = r_put.headers.get("Range", "")
                                if "-" in rng:
                                    offset = int(rng.split("-")[1]) + 1
                                else:
                                    offset = end_byte + 1
                                if progress_cb:
                                    pct = int((offset / float(size)) * 100)
                                    progress_cb(min(99, pct), f"Drive upload {filename}: {offset // (1024*1024)}/{max(1, size // (1024*1024))} MB")
                                break
                            if r_put.status_code in (429, 500, 502, 503, 504) and attempt < 5:
                                time.sleep(min(24.0, 2.0 ** attempt))
                                continue
                            raise RuntimeError(f"Drive chunk upload failed ({r_put.status_code}): {r_put.text[:250]}")
                        except (requests.RequestException, OSError, TimeoutError):
                            if attempt < 5:
                                time.sleep(min(24.0, 2.0 ** attempt))
                                continue
                            raise

    fid = str(res_json.get("id") or (existing or {}).get("id") or "")
    if not fid:
        raise RuntimeError(f"Drive upload finished without returning file id for {filename}")
    return {
        "file_id": fid,
        "name": filename,
        "size": int(res_json.get("size") or size),
        "web_view_link": str(res_json.get("webViewLink") or f"https://drive.google.com/file/d/{fid}/view"),
        "skipped": False,
    }


# ==============================================================================
# 3. PROJECT BACKUP & RESTORE
# ==============================================================================
def collect_project_backup_files(
    rec: Dict[str, Any],
    *,
    include_dubs: bool = True,
    include_openshorts: bool = True,
) -> List[Dict[str, Any]]:
    """Collects finished deliverables and manifests for a project with canonical relative keys."""
    a3 = rec.get("agent3_data") or {}
    items: List[Dict[str, Any]] = []
    seen_rel: set = set()

    def _add(path_val: Optional[Any], rel_key: str) -> None:
        if not path_val or rel_key in seen_rel:
            return
        p = Path(str(path_val))
        if not p.exists() or not p.is_file() or p.stat().st_size <= 0:
            return
        seen_rel.add(rel_key)
        items.append({
            "local_path": p,
            "rel_key": rel_key,
            "filename": rel_key.split("/")[-1],
            "size": int(p.stat().st_size),
            "mime_type": _guess_mime(p),
        })

    _add(a3.get("video_16x9_path"), "renders/OMNI_FINAL_16x9_1080p.mp4")
    _add(a3.get("video_9x16_shorts_path"), "renders/OMNI_SHORTS_9x16.mp4")
    _add(a3.get("thumbnail_16x9_path"), "renders/thumbnail_16x9.png")
    _add(a3.get("thumbnail_9x16_path"), "renders/thumbnail_9x16_short.png")
    _add(a3.get("ass_subtitles_16x9_path"), "renders/subtitles_16x9.ass")
    _add(a3.get("ass_subtitles_9x16_path"), "renders/subtitles_9x16.ass")

    if include_openshorts:
        for es in a3.get("extra_shorts") or []:
            if not isinstance(es, dict):
                continue
            vp = es.get("video_path") or es.get("path")
            if vp:
                _add(vp, f"renders/openshorts/{Path(str(vp)).name}")
            tp = es.get("thumbnail_path")
            if tp:
                _add(tp, f"renders/openshorts/{Path(str(tp)).name}")

    pdir_str = str(a3.get("project_dir") or "").strip()
    if pdir_str:
        pdir = Path(pdir_str)
        if include_openshorts and (pdir / "renders" / "openshorts").is_dir():
            for fp in sorted((pdir / "renders" / "openshorts").iterdir()):
                if fp.suffix.lower() == ".mp4" or fp.name.lower().endswith("_thumb.png"):
                    _add(fp, f"renders/openshorts/{fp.name}")
        if include_dubs and (pdir / "dubs").is_dir():
            _add(pdir / "dubs" / "OMNI_GLOBAL_DUB_PACK.zip", "dubs/OMNI_GLOBAL_DUB_PACK.zip")
            _add(pdir / "dubs" / "dub_manifest.json", "dubs/dub_manifest.json")
        _add(pdir / "publish" / "publish_manifest.json", "publish/publish_manifest.json")

    return items


def sync_project_to_gdrive(
    project_id: str,
    *,
    db: Optional[OmniDatabase] = None,
    include_dubs: bool = True,
    include_openshorts: bool = True,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Uploads a project's finished videos, Shorts, thumbnails, subs, dubs & manifests to Google Drive."""
    database = db or get_db()
    rec = database.get_project(project_id)
    if not rec:
        return {"ok": False, "project_id": project_id, "error": "Project not found in SQLite."}

    creds = get_gdrive_credentials(database)
    if creds is None or not creds.token:
        return {"ok": False, "project_id": project_id, "error": "Google Drive is not connected."}
    access_token = str(creds.token)

    root_id, _ = ensure_gdrive_root_folder(db=database, access_token=access_token)
    ch_name = _sanitize_drive_name(str(rec.get("target_channel_title") or "General"), fallback="General", max_len=60)
    topic_slug = _sanitize_drive_name(str(rec.get("topic") or "project"), fallback="project", max_len=50)
    ch_folder_id = _find_or_create_drive_folder(access_token, ch_name, parent_id=root_id)
    proj_folder_name = f"{project_id}_{topic_slug}"
    proj_folder_id = _find_or_create_drive_folder(access_token, proj_folder_name, parent_id=ch_folder_id)
    proj_folder_url = f"https://drive.google.com/drive/folders/{proj_folder_id}"

    files_to_sync = collect_project_backup_files(
        rec,
        include_dubs=include_dubs,
        include_openshorts=include_openshorts,
    )

    # Create only needed subfolders lazily
    subfolder_cache: Dict[str, str] = {"": proj_folder_id}

    def _ensure_subfolder(rel_dir: str) -> str:
        if rel_dir in subfolder_cache:
            return subfolder_cache[rel_dir]
        parts = [pt for pt in rel_dir.split("/") if pt]
        parent = proj_folder_id
        acc = ""
        for pt in parts:
            acc = f"{acc}/{pt}" if acc else pt
            if acc not in subfolder_cache:
                subfolder_cache[acc] = _find_or_create_drive_folder(access_token, pt, parent_id=parent)
            parent = subfolder_cache[acc]
        return parent

    a3_cur = dict(rec.get("agent3_data") or {})
    existing_cb = dict(a3_cur.get("cloud_backup") or {})
    existing_gd_files: Dict[str, Any] = dict((existing_cb.get("gdrive") or {}).get("files") or {})

    uploaded = 0
    skipped = 0
    total_bytes = 0
    total_items = max(1, len(files_to_sync) + 1)

    for idx, item in enumerate(files_to_sync, start=1):
        rel_key = item["rel_key"]
        rel_dir = "/".join(rel_key.split("/")[:-1])
        parent_id = _ensure_subfolder(rel_dir)
        base_pct = int(((idx - 1) / float(total_items)) * 100)
        if progress_cb:
            progress_cb(base_pct, f"Drive ({idx}/{len(files_to_sync)}): {item['filename']}")

        def _file_cb(inner_pct: int, inner_msg: str, _b: int = base_pct) -> None:
            if progress_cb:
                span = 100.0 / float(total_items)
                progress_cb(min(99, int(_b + (inner_pct / 100.0) * span)), inner_msg)

        res = upload_file_to_gdrive(
            access_token,
            item["local_path"],
            item["filename"],
            parent_id,
            mime_type=item["mime_type"],
            progress_cb=_file_cb,
        )
        existing_gd_files[rel_key] = {
            "file_id": res["file_id"],
            "size": res["size"],
            "web_view_link": res["web_view_link"],
        }
        total_bytes += int(res["size"])
        if res.get("skipped"):
            skipped += 1
        else:
            uploaded += 1

    # Upload project.json snapshot as well
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(rec, tf, ensure_ascii=False, indent=2)
        tmp_json = Path(tf.name)
    try:
        rj = upload_file_to_gdrive(access_token, tmp_json, "project.json", proj_folder_id, mime_type="application/json")
        existing_gd_files["project.json"] = {
            "file_id": rj["file_id"],
            "size": rj["size"],
            "web_view_link": rj["web_view_link"],
        }
    finally:
        tmp_json.unlink(missing_ok=True)

    gd_meta = {
        "folder_id": proj_folder_id,
        "folder_url": proj_folder_url,
        "channel_folder": ch_name,
        "files": existing_gd_files,
        "synced_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    existing_cb["gdrive"] = gd_meta
    a3_cur["cloud_backup"] = existing_cb
    database.update_project_stage(project_id, agent3_data=a3_cur)

    if progress_cb:
        progress_cb(100, f"Synced {uploaded} new / {skipped} existing file(s) to Drive")
    return {
        "ok": True,
        "project_id": project_id,
        "folder_id": proj_folder_id,
        "folder_url": proj_folder_url,
        "uploaded": uploaded,
        "skipped": skipped,
        "total_bytes": total_bytes,
        "files": existing_gd_files,
    }


def sync_all_finished_projects_to_gdrive(
    db: Optional[OmniDatabase] = None,
    *,
    also_sync_gcs: bool = True,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Syncs every project with local rendered files to Google Drive (and optionally GCS)."""
    from storage.cloud_sync import is_cloud_sync_enabled, upload_project_renders_to_gcs

    database = db or get_db()
    if not is_gdrive_connected(database):
        return {"ok": False, "error": "Google Drive is not connected."}

    auto_del = database.get_setting("auto_delete_local_after_gdrive", "0") == "1"
    all_rows = database.list_projects(limit=2000)
    candidates: List[Dict[str, Any]] = []
    for row in all_rows:
        rec = database.get_project(str(row["id"])) or {}
        if collect_project_backup_files(rec):
            candidates.append(rec)

    if not candidates:
        return {"ok": True, "synced_projects": 0, "failed": [], "total_bytes": 0, "freed_bytes": 0}

    synced = 0
    failed: List[Dict[str, str]] = []
    total_bytes = 0
    freed_bytes = 0
    gcs_on = also_sync_gcs and is_cloud_sync_enabled()

    for idx, rec in enumerate(candidates, start=1):
        pid = str(rec["id"])
        base = int(((idx - 1) / float(len(candidates))) * 100)
        span = 100.0 / float(len(candidates))

        def _proj_cb(inner_pct: int, inner_msg: str, _b: int = base, _s: float = span, _i: int = idx, _t: str = str(rec.get("topic") or pid)[:30]) -> None:
            if progress_cb:
                progress_cb(min(99, int(_b + (inner_pct / 100.0) * _s)), f"[{_i}/{len(candidates)}] {_t}: {inner_msg}")

        try:
            if gcs_on:
                try:
                    upload_project_renders_to_gcs(pid, dict(rec.get("agent3_data") or {}), db=database)
                except Exception as g_exc:
                    logger.warning("GCS sync warning for %s: %s", pid, g_exc)
            res = sync_project_to_gdrive(pid, db=database, progress_cb=_proj_cb)
            if res.get("ok"):
                synced += 1
                total_bytes += int(res.get("total_bytes") or 0)
                if auto_del:
                    del_r = delete_project_local_videos(pid, db=database, require_cloud_backup=True)
                    freed_bytes += int(del_r.get("freed_bytes") or 0)
            else:
                failed.append({"project_id": pid, "error": str(res.get("error") or "unknown")})
        except Exception as exc:
            logger.warning("Drive sync failed for %s: %s", pid, exc)
            failed.append({"project_id": pid, "error": str(exc)[:200]})

    if progress_cb:
        progress_cb(100, f"Synced {synced}/{len(candidates)} project(s) to Google Drive")
    return {
        "ok": len(failed) == 0,
        "synced_projects": synced,
        "total_candidates": len(candidates),
        "failed": failed,
        "total_bytes": total_bytes,
        "freed_bytes": freed_bytes,
    }


def download_file_from_gdrive(
    file_id: str,
    dest_path: Path,
    *,
    db: Optional[OmniDatabase] = None,
) -> bool:
    creds = get_gdrive_credentials(db)
    if creds is None or not creds.token or not file_id:
        return False
    try:
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".gd_part")
        with requests.get(
            f"{_DRIVE_API_BASE}/files/{file_id}",
            params={"alt": "media"},
            headers={"Authorization": f"Bearer {creds.token}"},
            stream=True,
            timeout=180.0,
        ) as r:
            if r.status_code != 200:
                return False
            with open(tmp, "wb") as fp:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        fp.write(chunk)
        tmp.replace(dest)
        return True
    except Exception as exc:
        logger.debug("Drive download skipped for %s: %s", file_id, exc)
        return False


def download_project_file_from_gdrive(
    project_id: str,
    rel_key: str,
    dest_path: Path,
    *,
    db: Optional[OmniDatabase] = None,
) -> bool:
    database = db or get_db()
    rec = database.get_project(project_id) or {}
    gd_files = (((rec.get("agent3_data") or {}).get("cloud_backup") or {}).get("gdrive") or {}).get("files") or {}
    entry = gd_files.get(rel_key)
    if not isinstance(entry, dict) or not entry.get("file_id"):
        return False
    return download_file_from_gdrive(str(entry["file_id"]), dest_path, db=database)


def iter_gdrive_file_chunks(
    file_id: str,
    *,
    db: Optional[OmniDatabase] = None,
    chunk_size: int = 32 * 1024 * 1024,
) -> Tuple[int, Iterator[bytes]]:
    """
    Streams bytes directly from Google Drive API v3 without persisting a local file.
    Returns `(total_size_bytes, chunk_iterator)`.
    """
    creds = get_gdrive_credentials(db)
    if creds is None or not creds.token:
        raise RuntimeError("Google Drive is not connected.")
    r_meta = requests.get(
        f"{_DRIVE_API_BASE}/files/{file_id}",
        params={"fields": "id,size"},
        headers={"Authorization": f"Bearer {creds.token}"},
        timeout=20.0,
    )
    if r_meta.status_code != 200:
        raise RuntimeError(f"Drive file metadata failed ({r_meta.status_code}): {r_meta.text[:200]}")
    total_size = int((r_meta.json() or {}).get("size") or 0)
    if total_size <= 0:
        raise RuntimeError(f"Drive file is empty or missing size: {file_id}")

    def _gen() -> Iterator[bytes]:
        read_step = max(256 * 1024, min(int(chunk_size), 32 * 1024 * 1024))
        with requests.get(
            f"{_DRIVE_API_BASE}/files/{file_id}",
            params={"alt": "media"},
            headers={"Authorization": f"Bearer {creds.token}"},
            stream=True,
            timeout=300.0,
        ) as r:
            if r.status_code != 200:
                raise RuntimeError(f"Drive stream failed ({r.status_code}): {r.text[:200]}")
            buf = bytearray()
            for part in r.iter_content(chunk_size=1024 * 1024):
                if not part:
                    continue
                buf.extend(part)
                while len(buf) >= read_step:
                    yield bytes(buf[:read_step])
                    del buf[:read_step]
            if buf:
                yield bytes(buf)

    return total_size, _gen()


def _resolve_verified_gdrive_direct_url(file_id: str) -> str:
    """
    Resolves and verifies a direct binary download URL on `drive.usercontent.google.com`
    (handles Google Drive's >100 MB virus-scan HTML interstitial by extracting `uuid` & `confirm`).
    Raises RuntimeError if Google still returns HTML instead of video bytes.
    """
    base_url = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
    with requests.get(
        base_url,
        headers={"Range": "bytes=0-1023"},
        allow_redirects=True,
        stream=True,
        timeout=20.0,
    ) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if resp.status_code in (200, 206) and "text/html" not in ctype:
            return base_url
        html_bytes = b""
        if "text/html" in ctype:
            for chunk in resp.iter_content(chunk_size=8192):
                html_bytes += chunk
                if len(html_bytes) >= 65536:
                    break
        else:
            raise RuntimeError(f"Google Drive direct download probe failed (HTTP {resp.status_code}, Content-Type={ctype or 'unknown'}).")

    html_txt = html_bytes.decode("utf-8", errors="ignore")
    m_uuid = re.search(r'name="uuid"\s+value="([^"]+)"', html_txt)
    if m_uuid:
        uuid_val = m_uuid.group(1).strip()
        m_conf = re.search(r'name="confirm"\s+value="([^"]+)"', html_txt)
        confirm_val = m_conf.group(1).strip() if m_conf else "t"
        uuid_url = (
            f"https://drive.usercontent.google.com/download?id={file_id}"
            f"&export=download&confirm={urllib.parse.quote(confirm_val)}&uuid={urllib.parse.quote(uuid_val)}"
        )
        with requests.get(
            uuid_url,
            headers={"Range": "bytes=0-1023"},
            allow_redirects=True,
            stream=True,
            timeout=20.0,
        ) as resp2:
            ctype2 = (resp2.headers.get("Content-Type") or "").lower()
            if resp2.status_code in (200, 206) and "text/html" not in ctype2:
                return uuid_url
    raise RuntimeError("Google Drive direct download returned HTML instead of MP4 bytes.")


def ensure_media_file_on_gdrive(
    project_id: str,
    local_path: Optional[Path],
    rec: Optional[Dict[str, Any]] = None,
    *,
    db: Optional[OmniDatabase] = None,
    rel_key: Optional[str] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Thread-safely ensures a single project media file is uploaded to Google Drive (reusing
    existing Drive files when verified non-trashed and matching size) and persists its
    `file_id` into SQLite `agent3_data.cloud_backup.gdrive.files`.
    """
    database = db or get_db()
    fresh_rec = database.get_project(project_id) if project_id else None
    eff_rec = fresh_rec or rec or {}
    eff_rel = (rel_key or infer_media_rel_key(local_path, eff_rec)).strip()
    if not eff_rel:
        raise RuntimeError("Could not determine Google Drive relative path for media file.")

    creds = get_gdrive_credentials(database)
    if creds is None or not creds.token:
        raise RuntimeError("Google Drive is not connected.")
    access_token = str(creds.token)

    lp = Path(str(local_path)) if local_path else None
    local_exists = bool(lp and lp.is_file() and lp.stat().st_size >= 8192)
    local_size = int(lp.stat().st_size) if (lp and lp.is_file()) else 0

    existing_gd = ((eff_rec.get("agent3_data") or {}).get("cloud_backup") or {}).get("gdrive") or {}
    existing_entry = (existing_gd.get("files") or {}).get(eff_rel) or {}
    existing_fid = str(existing_entry.get("file_id") or "").strip()
    existing_sz = int(existing_entry.get("size") or 0)

    if existing_fid and (not local_exists or existing_sz == local_size):
        r_chk = None
        for attempt in range(2):
            r_chk = requests.get(
                f"{_DRIVE_API_BASE}/files/{existing_fid}",
                params={"fields": "id,size,trashed,webViewLink"},
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=15.0,
            )
            if r_chk.status_code == 401 and attempt == 0:
                creds2 = get_gdrive_credentials(database, force_refresh=True)
                if creds2 and creds2.token:
                    access_token = str(creds2.token)
                    continue
            break
        if r_chk is not None and r_chk.status_code == 200:
            meta = r_chk.json() or {}
            remote_sz = int(meta.get("size") or existing_sz or 0)
            if not meta.get("trashed") and remote_sz > 0 and (not local_exists or remote_sz == local_size):
                return {
                    "file_id": existing_fid,
                    "name": eff_rel.split("/")[-1],
                    "size": remote_sz,
                    "web_view_link": str(
                        meta.get("webViewLink")
                        or existing_entry.get("web_view_link")
                        or f"https://drive.google.com/file/d/{existing_fid}/view"
                    ),
                    "skipped": True,
                }

    if not local_exists or lp is None:
        raise RuntimeError(f"Media file not found locally or in Google Drive: {eff_rel}")

    with _GDRIVE_META_LOCK:
        root_id, _ = ensure_gdrive_root_folder(db=database, access_token=access_token)
        ch_name = _sanitize_drive_name(str(eff_rec.get("target_channel_title") or "General"), fallback="General", max_len=60)
        topic_slug = _sanitize_drive_name(str(eff_rec.get("topic") or "project"), fallback="project", max_len=50)
        ch_folder_id = _find_or_create_drive_folder(access_token, ch_name, parent_id=root_id)
        proj_folder_name = f"{project_id}_{topic_slug}"
        proj_folder_id = _find_or_create_drive_folder(access_token, proj_folder_name, parent_id=ch_folder_id)
        proj_folder_url = f"https://drive.google.com/drive/folders/{proj_folder_id}"

        rel_parts = [pt for pt in eff_rel.split("/") if pt]
        parent_id = proj_folder_id
        for dir_part in rel_parts[:-1]:
            parent_id = _find_or_create_drive_folder(access_token, dir_part, parent_id=parent_id)
        filename = rel_parts[-1]

    if progress_cb:
        progress_cb(2, f"Uploading {filename} ({local_size / (1024 * 1024):.1f} MB) to Google Drive...")
    res = upload_file_to_gdrive(
        access_token,
        lp,
        filename,
        parent_id,
        mime_type=_guess_mime(lp),
        progress_cb=progress_cb,
    )

    with _GDRIVE_META_LOCK:
        latest = database.get_project(project_id) or eff_rec
        a3_cur = dict(latest.get("agent3_data") or {})
        cb_cur = dict(a3_cur.get("cloud_backup") or {})
        gd_cur = dict(cb_cur.get("gdrive") or {})
        files_cur = dict(gd_cur.get("files") or {})
        files_cur[eff_rel] = {
            "file_id": res["file_id"],
            "size": int(res["size"]),
            "web_view_link": res["web_view_link"],
        }
        gd_cur.update({
            "folder_id": gd_cur.get("folder_id") or proj_folder_id,
            "folder_url": gd_cur.get("folder_url") or proj_folder_url,
            "channel_folder": gd_cur.get("channel_folder") or ch_name,
            "files": files_cur,
            "synced_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        })
        cb_cur["gdrive"] = gd_cur
        a3_cur["cloud_backup"] = cb_cur
        database.update_project_stage(project_id, agent3_data=a3_cur)

    return res


@contextlib.contextmanager
def temporary_gdrive_public_url(
    file_id: str,
    *,
    db: Optional[OmniDatabase] = None,
) -> Iterator[Optional[str]]:
    """
    Temporarily grants `anyone` reader permission on a Drive file (up to 1000 MB),
    resolves & verifies a non-HTML direct download URL (extracting `uuid` if Drive shows
    a >100 MB virus-scan form), and ALWAYS revokes the permission in `finally:` using a
    freshly refreshed token.
    """
    creds = get_gdrive_credentials(db)
    if creds is None or not creds.token or not file_id:
        yield None
        return
    access_token = str(creds.token)
    perm_id = ""
    try:
        r_p = None
        for attempt in range(2):
            r_p = requests.post(
                f"{_DRIVE_API_BASE}/files/{file_id}/permissions",
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
                json={"role": "reader", "type": "anyone"},
                timeout=15.0,
            )
            if r_p.status_code == 401 and attempt == 0:
                creds2 = get_gdrive_credentials(db, force_refresh=True)
                if creds2 and creds2.token:
                    access_token = str(creds2.token)
                    continue
            break
        if r_p is None or r_p.status_code not in (200, 201):
            code = r_p.status_code if r_p is not None else "none"
            logger.warning("Could not grant temp Drive reader permission for %s (%s)", file_id, code)
            yield None
            return
        perm_id = str((r_p.json() or {}).get("id") or "")
    except Exception as exc:
        logger.warning("Temp Drive permission error for %s: %s", file_id, exc)
        yield None
        return

    try:
        url = _resolve_verified_gdrive_direct_url(file_id)
        yield url
    finally:
        if perm_id:
            try:
                rev_creds = get_gdrive_credentials(db)
                rev_tok = str(rev_creds.token) if (rev_creds and rev_creds.token) else access_token
                requests.delete(
                    f"{_DRIVE_API_BASE}/files/{file_id}/permissions/{perm_id}",
                    headers={"Authorization": f"Bearer {rev_tok}"},
                    timeout=15.0,
                )
            except Exception as d_exc:
                logger.warning("Could not revoke temp Drive permission %s on %s: %s", perm_id, file_id, d_exc)


# ==============================================================================
# 4. UNIFIED CLOUD MEDIA RESOLUTION & LOCAL DISK CLEANUP
# ==============================================================================
def infer_media_rel_key(local_path: Optional[Path], rec: Optional[Dict[str, Any]] = None) -> str:
    """Maps a project media file path to its canonical cloud relative key (e.g. `renders/OMNI_FINAL_16x9_1080p.mp4`)."""
    if not local_path:
        return ""
    p = Path(str(local_path))
    p_str = str(p).replace("\\", "/")
    a3 = (rec or {}).get("agent3_data") or {}
    if a3.get("video_16x9_path") and str(a3["video_16x9_path"]).replace("\\", "/") == p_str:
        return "renders/OMNI_FINAL_16x9_1080p.mp4"
    if a3.get("video_9x16_shorts_path") and str(a3["video_9x16_shorts_path"]).replace("\\", "/") == p_str:
        return "renders/OMNI_SHORTS_9x16.mp4"
    if a3.get("thumbnail_16x9_path") and str(a3["thumbnail_16x9_path"]).replace("\\", "/") == p_str:
        return "renders/thumbnail_16x9.png"
    if a3.get("thumbnail_9x16_path") and str(a3["thumbnail_9x16_path"]).replace("\\", "/") == p_str:
        return "renders/thumbnail_9x16_short.png"
    if "/renders/openshorts/" in p_str:
        return f"renders/openshorts/{p.name}"
    if p.name in ("OMNI_FINAL_16x9_1080p.mp4", "OMNI_SHORTS_9x16.mp4", "thumbnail_16x9.png", "thumbnail_9x16_short.png", "subtitles_16x9.ass", "subtitles_9x16.ass"):
        return f"renders/{p.name}"
    return f"renders/{p.name}"


def get_cloud_media_ref(
    project_id: str,
    rec: Optional[Dict[str, Any]],
    rel_key: str,
) -> Optional[Dict[str, Any]]:
    """Returns best cloud reference (`{"provider": "gcs"|"gdrive", "object_name"|"file_id": ..., "size": ...}`) if recorded."""
    if not rel_key:
        return None
    cb = ((rec or {}).get("agent3_data") or {}).get("cloud_backup") or {}
    gcs_objs = (cb.get("gcs") or {}).get("objects") or {}
    if isinstance(gcs_objs.get(rel_key), dict) and gcs_objs[rel_key].get("object_name"):
        return {"provider": "gcs", **gcs_objs[rel_key]}
    gd_files = (cb.get("gdrive") or {}).get("files") or {}
    if isinstance(gd_files.get(rel_key), dict) and gd_files[rel_key].get("file_id"):
        return {"provider": "gdrive", **gd_files[rel_key]}
    return None


@contextlib.contextmanager
def resolve_cloud_pull_url_for_media(
    project_id: str,
    local_path: Optional[Path],
    rec: Optional[Dict[str, Any]] = None,
    *,
    db: Optional[OmniDatabase] = None,
    rel_key: Optional[str] = None,
    upload_to_gdrive_if_missing: bool = True,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Iterator[Optional[str]]:
    """
    Yields a temporary server-to-server pull URL for Meta (`file_url` / `video_url`):
      1. Priority 1: GCS temporary public-read URL when GCS sync is enabled and object exists.
      2. Priority 2: Google Drive temporary verified reader URL (uploads the file to Drive on
         demand if `upload_to_gdrive_if_missing=True` and missing or size-mismatched; supports
         up to `GDRIVE_MAX_DIRECT_PULL_BYTES` = 1000 MB).
      3. Otherwise yields `None`.
    """
    from storage.cloud_sync import is_cloud_sync_enabled, temporary_gcs_public_url

    eff_rel = (rel_key or infer_media_rel_key(local_path, rec)).strip()
    if not project_id or not eff_rel:
        yield None
        return

    # 1. GCS temporary public-read URL (when enabled and object already exists)
    if is_cloud_sync_enabled():
        obj_name = f"projects/{project_id}/{eff_rel}"
        with temporary_gcs_public_url(obj_name, upload_if_missing=False) as gcs_url:
            if gcs_url:
                yield gcs_url
                return

    # 2. Google Drive temporary verified reader URL (uploads on demand when missing/stale)
    database = db or get_db()
    fresh_rec = database.get_project(project_id) if project_id else None
    eff_rec = fresh_rec or rec or {}
    cb = (eff_rec.get("agent3_data") or {}).get("cloud_backup") or {}
    gd_entry = ((cb.get("gdrive") or {}).get("files") or {}).get(eff_rel) or {}
    fid = str(gd_entry.get("file_id") or "").strip()
    fsize = int(gd_entry.get("size") or 0)
    local_size = int(Path(local_path).stat().st_size) if (local_path and Path(local_path).is_file()) else 0

    if upload_to_gdrive_if_missing and (not fid or (local_size > 0 and fsize != local_size)):
        if is_gdrive_connected(database):
            gd_res = ensure_media_file_on_gdrive(
                project_id,
                local_path,
                eff_rec,
                db=database,
                rel_key=eff_rel,
                progress_cb=progress_cb,
            )
            fid = str(gd_res.get("file_id") or "").strip()
            fsize = int(gd_res.get("size") or local_size or 0)

    if not fsize and local_size > 0:
        fsize = local_size
    if fid:
        if fsize > GDRIVE_MAX_DIRECT_PULL_BYTES:
            raise RuntimeError(
                f"Video ({fsize / (1024 * 1024):.1f} MB) exceeds Meta's 1000 MB file_url limit."
            )
        with temporary_gdrive_public_url(fid, db=database) as gd_url:
            if gd_url:
                yield gd_url
                return

    yield None


@contextlib.contextmanager
def open_cloud_or_local_video(
    project_id: str,
    local_path: Optional[Path],
    rec: Optional[Dict[str, Any]] = None,
    *,
    db: Optional[OmniDatabase] = None,
    rel_key: Optional[str] = None,
) -> Iterator[Optional[Path]]:
    """
    Yields a readable local `Path` for upload: returns `local_path` directly if present,
    otherwise downloads temporarily from GCS or Google Drive and deletes the temp file in `finally:`.
    """
    if local_path and Path(local_path).is_file() and Path(local_path).stat().st_size > 16384:
        yield Path(local_path)
        return

    from storage.cloud_sync import _download_file_from_gcs

    eff_rel = (rel_key or infer_media_rel_key(local_path, rec)).strip()
    if not project_id or not eff_rel:
        yield None
        return

    suffix = Path(eff_rel).suffix or ".mp4"
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=f"omni_cloud_{project_id[:8]}_", suffix=suffix)
    os.close(tmp_fd)
    tmp_p = Path(tmp_name)
    try:
        ok = _download_file_from_gcs(f"projects/{project_id}/{eff_rel}", tmp_p)
        if not ok:
            ok = download_project_file_from_gdrive(project_id, eff_rel, tmp_p, db=db)
        if ok and tmp_p.is_file() and tmp_p.stat().st_size > 16384:
            yield tmp_p
        else:
            yield None
    finally:
        tmp_p.unlink(missing_ok=True)


def is_project_cloud_backed_up(
    rec: Dict[str, Any],
    *,
    require_gdrive: bool = False,
) -> Tuple[bool, str]:
    """Verifies primary rendered MP4(s) are recorded in `cloud_backup` (`gdrive` and/or `gcs`)."""
    a3 = (rec or {}).get("agent3_data") or {}
    cb = a3.get("cloud_backup") or {}
    vfmt = str(rec.get("video_format") or a3.get("video_format") or "long_and_short")
    required_keys = ["renders/OMNI_SHORTS_9x16.mp4"]
    if vfmt != "short_only" and a3.get("video_16x9_path"):
        required_keys.append("renders/OMNI_FINAL_16x9_1080p.mp4")

    gd_files = (cb.get("gdrive") or {}).get("files") or {}
    gcs_objs = (cb.get("gcs") or {}).get("objects") or {}

    has_gd = all(isinstance(gd_files.get(k), dict) and gd_files[k].get("file_id") for k in required_keys)
    has_gcs = all(isinstance(gcs_objs.get(k), dict) and gcs_objs[k].get("object_name") for k in required_keys)

    if require_gdrive:
        return (True, "both" if has_gcs else "gdrive") if has_gd else (False, "")
    if has_gd and has_gcs:
        return True, "both"
    if has_gd:
        return True, "gdrive"
    if has_gcs:
        return True, "gcs"
    return False, ""


def has_local_or_cloud_media(
    rec: Dict[str, Any],
    local_path: Optional[Path],
    rel_key: str,
) -> Tuple[bool, str]:
    """Returns `(True, 'local'|'gcs'|'gdrive')` if media exists locally OR is backed up in cloud."""
    if local_path:
        try:
            p = Path(str(local_path))
            if p.is_file() and p.stat().st_size > 16384:
                return True, "local"
        except Exception:
            pass
    pid = str((rec or {}).get("id") or "")
    ref = get_cloud_media_ref(pid, rec, rel_key)
    if ref:
        return True, str(ref["provider"])
    return False, ""


def _dir_size(path: Path) -> Tuple[int, int]:
    """Returns `(total_bytes, video_bytes)` recursively inside `path`."""
    total = 0
    vids = 0
    if not path.exists():
        return 0, 0
    for root, _, files in os.walk(path):
        for f in files:
            fp = os.path.join(root, f)
            try:
                sz = os.path.getsize(fp)
            except OSError:
                continue
            total += sz
            if f.lower().endswith((".mp4", ".wav", ".mov")):
                vids += sz
    return total, vids


def get_local_storage_summary(db: Optional[OmniDatabase] = None) -> Dict[str, Any]:
    """Fast local filesystem + SQLite summary for sidebar disk usage display (zero network calls)."""
    database = db or get_db()
    rows = database.list_projects(limit=2000)
    total_bytes = 0
    video_bytes = 0
    backed_up_projects = 0
    backed_up_freeable_bytes = 0
    unbacked_projects = 0
    unbacked_video_bytes = 0
    projects_on_disk = 0

    for row in rows:
        pid = str(row["id"])
        rec = database.get_project(pid) or {}
        a3 = rec.get("agent3_data") or {}
        pdir_s = str(a3.get("project_dir") or "").strip()
        pdir = Path(pdir_s) if pdir_s else None
        if not pdir or not pdir.is_dir():
            matches = list(_PROJECTS_ROOT.glob(f"{pid}*")) if _PROJECTS_ROOT.is_dir() else []
            pdir = matches[0] if matches else None
        if not pdir or not pdir.is_dir():
            continue
        projects_on_disk += 1
        d_total, d_vid = _dir_size(pdir)
        total_bytes += d_total
        video_bytes += d_vid
        backed, _ = is_project_cloud_backed_up(rec)
        if backed:
            backed_up_projects += 1
            backed_up_freeable_bytes += d_vid
        elif d_vid > 0:
            unbacked_projects += 1
            unbacked_video_bytes += d_vid

    return {
        "total_bytes": total_bytes,
        "video_bytes": video_bytes,
        "backed_up_projects": backed_up_projects,
        "backed_up_freeable_bytes": backed_up_freeable_bytes,
        "unbacked_projects": unbacked_projects,
        "unbacked_video_bytes": unbacked_video_bytes,
        "total_projects_on_disk": projects_on_disk,
    }


def delete_project_local_videos(
    project_id: str,
    db: Optional[OmniDatabase] = None,
    *,
    require_cloud_backup: bool = True,
    include_intermediates: bool = True,
) -> Dict[str, Any]:
    """
    Safely deletes heavy local video/audio files for a project while preserving thumbnails (`.png`),
    subtitles (`.ass`/`.srt`), `project.json`, `publish_manifest.json`, and `dub_manifest.json`.
    """
    database = db or get_db()
    rec = database.get_project(project_id)
    if not rec:
        return {"ok": False, "project_id": project_id, "freed_bytes": 0, "skipped_reason": "Project not found"}

    if require_cloud_backup:
        backed, provider = is_project_cloud_backed_up(rec)
        if not backed:
            return {
                "ok": False,
                "project_id": project_id,
                "freed_bytes": 0,
                "skipped_reason": "Not yet verified in Google Drive or GCS",
            }
    else:
        provider = "forced"

    a3 = rec.get("agent3_data") or {}
    cb = a3.get("cloud_backup") or {}
    dub_zip_backed = bool(
        ((cb.get("gdrive") or {}).get("files") or {}).get("dubs/OMNI_GLOBAL_DUB_PACK.zip")
        or ((cb.get("gcs") or {}).get("objects") or {}).get("dubs/OMNI_GLOBAL_DUB_PACK.zip")
    )

    pdir_s = str(a3.get("project_dir") or "").strip()
    pdir = Path(pdir_s) if pdir_s else None
    if not pdir or not pdir.is_dir():
        matches = list(_PROJECTS_ROOT.glob(f"{project_id}*")) if _PROJECTS_ROOT.is_dir() else []
        pdir = matches[0] if matches else None
    if not pdir or not pdir.is_dir():
        return {"ok": True, "project_id": project_id, "freed_bytes": 0, "deleted_files": 0, "provider": provider}

    freed = 0
    deleted = 0

    def _rm_file(fp: Path) -> None:
        nonlocal freed, deleted
        try:
            if fp.is_file():
                sz = fp.stat().st_size
                fp.unlink()
                freed += sz
                deleted += 1
        except OSError:
            pass

    # Heavy final renders (.mp4 / .wav) — keep .png thumbnails & .ass subtitles
    renders_dir = pdir / "renders"
    if renders_dir.is_dir():
        for fp in list(renders_dir.glob("*.mp4")) + list(renders_dir.glob("*.wav")):
            _rm_file(fp)
        os_dir = renders_dir / "openshorts"
        if os_dir.is_dir():
            for fp in list(os_dir.glob("*.mp4")):
                _rm_file(fp)

    if include_intermediates:
        for sub_name in ("clips_16x9", "clips_9x16", "audio"):
            sub_d = pdir / sub_name
            if sub_d.is_dir():
                sz_d, _ = _dir_size(sub_d)
                try:
                    shutil.rmtree(sub_d)
                    freed += sz_d
                    deleted += 1
                except OSError:
                    pass
        cust_d = pdir / "custom_assets"
        if cust_d.is_dir():
            for fp in list(cust_d.glob("*.mp4")):
                _rm_file(fp)
        dub_zip = pdir / "dubs" / "OMNI_GLOBAL_DUB_PACK.zip"
        if dub_zip.is_file() and (dub_zip_backed or not require_cloud_backup):
            _rm_file(dub_zip)

    return {
        "ok": True,
        "project_id": project_id,
        "freed_bytes": freed,
        "deleted_files": deleted,
        "provider": provider,
    }


def delete_all_backed_up_local_videos(
    db: Optional[OmniDatabase] = None,
    *,
    include_unbacked: bool = False,
    include_intermediates: bool = True,
) -> Dict[str, Any]:
    """Cleans local videos across all backed-up projects (or all projects if `include_unbacked=True`)."""
    database = db or get_db()
    rows = database.list_projects(limit=2000)
    cleaned_projects = 0
    skipped_unbacked = 0
    total_freed = 0

    for row in rows:
        pid = str(row["id"])
        res = delete_project_local_videos(
            pid,
            db=database,
            require_cloud_backup=not include_unbacked,
            include_intermediates=include_intermediates,
        )
        if res.get("ok"):
            if int(res.get("freed_bytes") or 0) > 0:
                cleaned_projects += 1
                total_freed += int(res["freed_bytes"])
        elif res.get("skipped_reason") and "Not yet verified" in str(res["skipped_reason"]):
            skipped_unbacked += 1

    return {
        "ok": True,
        "cleaned_projects": cleaned_projects,
        "skipped_unbacked": skipped_unbacked,
        "freed_bytes": total_freed,
    }

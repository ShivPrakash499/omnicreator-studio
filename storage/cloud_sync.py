"""
OMNI STUDIO — Automatic Google Cloud Storage Project Persistence (`storage/cloud_sync.py`)
==========================================================================================
Persists every project workspace (metadata, SEO plan, 36-scene scripts, thumbnails, final
rendered videos, extra Shorts, subtitles, dub packs, and publish manifests) to the user's
private Google Cloud Storage bucket (`omni-studio-<gcp-project>`) using existing Vertex AI
ADC credentials — so projects NEVER disappear when Streamlit Cloud reboots ephemeral
containers, AND so Meta can pull videos directly from GCS with zero Mac upload bandwidth!

Zero extra pip dependencies: uses standard-library streaming HTTP + `google.auth` already
loaded. Sets `certifi` CA bundle automatically so macOS CLI/worker runs never fail with
`SSL: CERTIFICATE_VERIFY_FAILED`.
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import json
import logging
import os
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

# Ensure macOS Python.org builds always have a valid CA bundle in CLI / worker / tests too
if not os.environ.get("SSL_CERT_FILE"):
    try:
        import certifi as _certifi

        _ca_p = _certifi.where()
        if _ca_p and os.path.exists(_ca_p):
            os.environ["SSL_CERT_FILE"] = _ca_p
            os.environ.setdefault("REQUESTS_CA_BUNDLE", _ca_p)
    except Exception:
        pass

from google.auth.transport.requests import Request as GoogleAuthRequest

logger = logging.getLogger("omni_studio.cloud_sync")

_BUCKET_READY_CACHE: Dict[str, bool] = {}
_SYNC_LOCK = threading.Lock()
_RESTORED_FLAG = False
_ASYNC_RESTORE_STARTED = False
_CLOUD_ENABLED_CACHE: Tuple[float, bool] = (0.0, False)
_GCS_CHUNK_SIZE = 8 * 1024 * 1024  # 8 MB aligned to 256 KB
_SSL_CONTEXT_CACHE: Optional[ssl.SSLContext] = None


def _ssl_context() -> ssl.SSLContext:
    global _SSL_CONTEXT_CACHE
    if _SSL_CONTEXT_CACHE is not None:
        return _SSL_CONTEXT_CACHE
    try:
        import certifi

        ca_file = certifi.where()
        if ca_file and os.path.exists(ca_file):
            _SSL_CONTEXT_CACHE = ssl.create_default_context(cafile=ca_file)
            return _SSL_CONTEXT_CACHE
    except Exception:
        pass
    _SSL_CONTEXT_CACHE = ssl.create_default_context()
    return _SSL_CONTEXT_CACHE


def _urlopen(req: Any, timeout: float = 30.0) -> Any:
    return urllib.request.urlopen(req, timeout=timeout, context=_ssl_context())


def _get_gcs_auth() -> Tuple[Optional[str], str, str]:
    """Returns `(bearer_token, gcp_project_id, bucket_name)` or `(None, '', '')`."""
    if os.getenv("OMNI_DISABLE_CLOUD_SYNC", "").strip().lower() in ("1", "true", "yes"):
        return None, "", ""
    try:
        from backend.config import get_vertex_adc_credentials

        creds, gcp_proj = get_vertex_adc_credentials()
        if creds is None or not gcp_proj:
            return None, "", ""
        if not creds.valid or creds.expired or not getattr(creds, "token", None):
            creds.refresh(GoogleAuthRequest())
        token = getattr(creds, "token", None)
        if not token:
            return None, "", ""
        bucket = os.getenv("OMNI_GCS_BUCKET", "").strip() or f"omni-studio-{gcp_proj}"
        return str(token), str(gcp_proj), bucket
    except Exception as exc:
        logger.debug("GCS auth unavailable (%s)", exc)
        return None, "", ""


def is_cloud_sync_enabled() -> bool:
    global _CLOUD_ENABLED_CACHE
    if os.getenv("OMNI_DISABLE_CLOUD_SYNC", "").strip().lower() in ("1", "true", "yes"):
        return False
    now = time.monotonic()
    cached_ts, cached_val = _CLOUD_ENABLED_CACHE
    if cached_ts > 0.0 and (now - cached_ts) < 120.0:
        return cached_val
    tok, _, _ = _get_gcs_auth()
    enabled = bool(tok)
    _CLOUD_ENABLED_CACHE = (now, enabled)
    return enabled


def _ensure_bucket(token: str, gcp_proj: str, bucket: str) -> bool:
    if _BUCKET_READY_CACHE.get(bucket):
        return True
    try:
        req = urllib.request.Request(
            f"https://storage.googleapis.com/storage/v1/b/{urllib.parse.quote(bucket, safe='')}",
            headers={"Authorization": f"Bearer {token}"},
        )
        with _urlopen(req, timeout=12):
            _BUCKET_READY_CACHE[bucket] = True
            return True
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            try:
                body = json.dumps(
                    {"name": bucket, "location": "ASIA-SOUTH1", "storageClass": "STANDARD"}
                ).encode("utf-8")
                req_c = urllib.request.Request(
                    f"https://storage.googleapis.com/storage/v1/b?project={urllib.parse.quote(gcp_proj, safe='')}",
                    data=body,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                    method="POST",
                )
                with _urlopen(req_c, timeout=15):
                    _BUCKET_READY_CACHE[bucket] = True
                    return True
            except Exception as c_exc:
                logger.warning("Could not create GCS bucket %s: %s", bucket, c_exc)
    except Exception as exc:
        logger.warning("GCS bucket probe skipped: %s", exc)
    return False


def gcs_object_info(object_name: str) -> Optional[Dict[str, Any]]:
    """Returns GCS object metadata dict (including integer `size`), or `None` if missing."""
    token, gcp_proj, bucket = _get_gcs_auth()
    if not token or not _ensure_bucket(token, gcp_proj, bucket):
        return None
    try:
        url = (
            f"https://storage.googleapis.com/storage/v1/b/"
            f"{urllib.parse.quote(bucket, safe='')}/o/"
            f"{urllib.parse.quote(object_name, safe='')}"
        )
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        with _urlopen(req, timeout=15) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
        if isinstance(meta, dict):
            meta.setdefault("bucket", bucket)
            meta.setdefault("name", object_name)
            return meta
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            logger.debug("GCS metadata check HTTP %s for %s", exc.code, object_name)
    except Exception as exc:
        logger.debug("GCS metadata check failed for %s: %s", object_name, exc)
    return None


def _upload_bytes_to_gcs(object_name: str, data: bytes, content_type: str = "application/json") -> bool:
    token, gcp_proj, bucket = _get_gcs_auth()
    if not token or not _ensure_bucket(token, gcp_proj, bucket):
        return False
    try:
        url = (
            f"https://storage.googleapis.com/upload/storage/v1/b/"
            f"{urllib.parse.quote(bucket, safe='')}/o?uploadType=media&name="
            f"{urllib.parse.quote(object_name, safe='')}"
        )
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": content_type,
                "Content-Length": str(len(data)),
            },
            method="POST",
        )
        with _urlopen(req, timeout=45):
            return True
    except Exception as exc:
        logger.warning("GCS upload failed for %s: %s", object_name, exc)
        return False


def _upload_file_resumable_to_gcs(
    local_path: Path,
    object_name: str,
    content_type: str = "application/octet-stream",
) -> Tuple[bool, str, int]:
    """Streams a local file to GCS in 8 MB chunks. Returns `(ok, bucket, size_bytes)`."""
    if not local_path.exists() or not local_path.is_file():
        return False, "", 0
    size = int(local_path.stat().st_size)
    if size <= 0:
        return False, "", 0

    token, gcp_proj, bucket = _get_gcs_auth()
    if not token or not _ensure_bucket(token, gcp_proj, bucket):
        return False, "", 0

    # Idempotent skip if GCS already holds the exact same file size
    existing = gcs_object_info(object_name)
    if existing and int(existing.get("size") or -1) == size:
        return True, bucket, size

    if size <= 4 * 1024 * 1024:
        ok = _upload_bytes_to_gcs(object_name, local_path.read_bytes(), content_type=content_type)
        return ok, (bucket if ok else ""), (size if ok else 0)

    try:
        init_url = (
            f"https://storage.googleapis.com/upload/storage/v1/b/"
            f"{urllib.parse.quote(bucket, safe='')}/o?uploadType=resumable&name="
            f"{urllib.parse.quote(object_name, safe='')}"
        )
        init_req = urllib.request.Request(
            init_url,
            data=b"{}",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": content_type,
                "X-Upload-Content-Length": str(size),
            },
            method="POST",
        )
        with _urlopen(init_req, timeout=25) as init_resp:
            session_uri = init_resp.headers.get("Location")
        if not session_uri:
            return False, "", 0

        offset = 0
        with open(local_path, "rb") as fp:
            while offset < size:
                chunk = fp.read(_GCS_CHUNK_SIZE)
                if not chunk:
                    break
                end_byte = offset + len(chunk) - 1
                for attempt in range(1, 5):
                    put_req = urllib.request.Request(
                        session_uri,
                        data=chunk,
                        headers={
                            "Content-Length": str(len(chunk)),
                            "Content-Range": f"bytes {offset}-{end_byte}/{size}",
                        },
                        method="PUT",
                    )
                    try:
                        with _urlopen(put_req, timeout=120):
                            pass
                        break
                    except urllib.error.HTTPError as he:
                        if he.code == 308:  # Resume Incomplete (expected for intermediate chunks)
                            break
                        if he.code in (429, 500, 502, 503, 504) and attempt < 4:
                            time.sleep(min(16.0, 2.0 ** attempt))
                            continue
                        raise
                    except (OSError, TimeoutError, urllib.error.URLError):
                        if attempt < 4:
                            time.sleep(min(16.0, 2.0 ** attempt))
                            continue
                        raise
                offset += len(chunk)
        return True, bucket, size
    except Exception as exc:
        logger.warning("GCS resumable upload failed for %s: %s", object_name, exc)
        return False, "", 0


def _download_file_from_gcs(object_name: str, dest_path: Path) -> bool:
    """Streams a GCS object down to `dest_path` in 1 MB chunks."""
    token, gcp_proj, bucket = _get_gcs_auth()
    if not token or not _ensure_bucket(token, gcp_proj, bucket):
        return False
    try:
        url = (
            f"https://storage.googleapis.com/storage/v1/b/"
            f"{urllib.parse.quote(bucket, safe='')}/o/"
            f"{urllib.parse.quote(object_name, safe='')}?alt=media"
        )
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = dest_path.with_suffix(dest_path.suffix + ".gcs_part")
        with _urlopen(req, timeout=180) as resp, open(tmp_path, "wb") as out_f:
            while True:
                buf = resp.read(1024 * 1024)
                if not buf:
                    break
                out_f.write(buf)
        tmp_path.replace(dest_path)
        return True
    except Exception as exc:
        logger.debug("GCS download skipped for %s: %s", object_name, exc)
        return False


def iter_gcs_object_chunks(
    object_name: str,
    *,
    chunk_size: int = 32 * 1024 * 1024,
) -> Tuple[int, Iterator[bytes]]:
    """
    Opens a streaming download from GCS and returns `(total_size_bytes, chunk_iterator)`.
    Enables direct Cloud-to-YouTube streaming without writing a permanent local file.
    """
    token, gcp_proj, bucket = _get_gcs_auth()
    if not token or not _ensure_bucket(token, gcp_proj, bucket):
        raise RuntimeError("GCS authentication or bucket unavailable.")
    meta = gcs_object_info(object_name)
    if not meta:
        raise FileNotFoundError(f"GCS object not found: {object_name}")
    total_size = int(meta.get("size") or 0)
    if total_size <= 0:
        raise RuntimeError(f"GCS object is empty: {object_name}")

    url = (
        f"https://storage.googleapis.com/storage/v1/b/"
        f"{urllib.parse.quote(bucket, safe='')}/o/"
        f"{urllib.parse.quote(object_name, safe='')}?alt=media"
    )
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})

    def _gen() -> Iterator[bytes]:
        read_step = max(256 * 1024, min(int(chunk_size), 32 * 1024 * 1024))
        with _urlopen(req, timeout=300) as resp:
            buf = bytearray()
            while True:
                part = resp.read(1024 * 1024)
                if not part:
                    if buf:
                        yield bytes(buf)
                    break
                buf.extend(part)
                while len(buf) >= read_step:
                    yield bytes(buf[:read_step])
                    del buf[:read_step]

    return total_size, _gen()


@contextlib.contextmanager
def temporary_gcs_public_url(
    object_name: str,
    *,
    local_fallback_path: Optional[Path] = None,
    upload_if_missing: bool = False,
) -> Iterator[Optional[str]]:
    """
    Grants temporary `allUsers` READER ACL on a GCS object so Meta's servers can pull
    the video directly (`file_url` / `video_url`) with ZERO Mac upload bandwidth, then
    ALWAYS revokes `allUsers` in `finally:` — even if the upload call raises!
    """
    token, gcp_proj, bucket = _get_gcs_auth()
    if not token or not _ensure_bucket(token, gcp_proj, bucket):
        yield None
        return

    meta = gcs_object_info(object_name)
    if meta is None:
        if upload_if_missing and local_fallback_path and Path(local_fallback_path).is_file():
            ok, _, _ = _upload_file_resumable_to_gcs(
                Path(local_fallback_path),
                object_name,
                content_type="video/mp4",
            )
            if not ok:
                yield None
                return
        else:
            yield None
            return

    acl_url = (
        f"https://storage.googleapis.com/storage/v1/b/"
        f"{urllib.parse.quote(bucket, safe='')}/o/"
        f"{urllib.parse.quote(object_name, safe='')}/acl"
    )
    granted = False
    try:
        grant_body = json.dumps({"entity": "allUsers", "role": "READER"}).encode("utf-8")
        req_g = urllib.request.Request(
            acl_url,
            data=grant_body,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with _urlopen(req_g, timeout=15):
            granted = True
    except urllib.error.HTTPError as exc:
        if exc.code == 409:
            granted = True
        else:
            logger.warning("Could not grant temporary GCS ACL for %s (HTTP %s)", object_name, exc.code)
            yield None
            return
    except Exception as exc:
        logger.warning("Could not grant temporary GCS ACL for %s: %s", object_name, exc)
        yield None
        return

    public_url = f"https://storage.googleapis.com/{bucket}/{urllib.parse.quote(object_name, safe='/')}"
    try:
        yield public_url
    finally:
        if granted:
            try:
                tok2, _, _ = _get_gcs_auth()
                rev_req = urllib.request.Request(
                    f"{acl_url}/allUsers",
                    headers={"Authorization": f"Bearer {tok2 or token}"},
                    method="DELETE",
                )
                with _urlopen(rev_req, timeout=15):
                    pass
            except urllib.error.HTTPError as r_exc:
                if r_exc.code != 404:
                    logger.warning("Could not revoke temporary GCS ACL for %s (HTTP %s)", object_name, r_exc.code)
            except Exception as r_exc:
                logger.warning("Could not revoke temporary GCS ACL for %s: %s", object_name, r_exc)


def sync_project_record_async(project_record: Optional[Dict[str, Any]]) -> None:
    """Non-blocking background backup of a single project's full SQLite record to GCS."""
    if not project_record or not project_record.get("id"):
        return
    pid = str(project_record["id"])
    if pid.startswith(("test_", "stitch_verify_")):
        return

    payload = json.dumps(project_record, ensure_ascii=False).encode("utf-8")

    def _bg() -> None:
        _upload_bytes_to_gcs(f"projects/{pid}/project.json", payload, content_type="application/json")

    threading.Thread(target=_bg, daemon=True, name=f"gcs_sync_{pid[:12]}").start()


def _collect_gcs_targets(agent3_dict: Dict[str, Any]) -> List[Tuple[Path, str, str]]:
    """Returns `[(local_path, rel_key, content_type), ...]` for all finished project deliverables."""
    targets: List[Tuple[Path, str, str]] = []
    seen_rel: set = set()

    def _add(p: Optional[Path], rel_key: str, ctype: str) -> None:
        if not p or rel_key in seen_rel:
            return
        try:
            if p.exists() and p.is_file() and p.stat().st_size > 0:
                seen_rel.add(rel_key)
                targets.append((p, rel_key, ctype))
        except Exception:
            pass

    direct_specs = [
        ("thumbnail_16x9_path", "renders/thumbnail_16x9.png", "image/png"),
        ("thumbnail_9x16_path", "renders/thumbnail_9x16_short.png", "image/png"),
        ("video_16x9_path", "renders/OMNI_FINAL_16x9_1080p.mp4", "video/mp4"),
        ("video_9x16_shorts_path", "renders/OMNI_SHORTS_9x16.mp4", "video/mp4"),
        ("ass_subtitles_16x9_path", "renders/subtitles_16x9.ass", "text/plain"),
        ("ass_subtitles_9x16_path", "renders/subtitles_9x16.ass", "text/plain"),
    ]
    for key, rel, ctype in direct_specs:
        p_str = agent3_dict.get(key)
        if p_str:
            _add(Path(str(p_str)), rel, ctype)

    # Extra Shorts from `agent3_dict["extra_shorts"]`
    for es in agent3_dict.get("extra_shorts") or []:
        if not isinstance(es, dict):
            continue
        vp = es.get("video_path") or es.get("path")
        if vp:
            ep = Path(str(vp))
            _add(ep, f"renders/openshorts/{ep.name}", "video/mp4")
        tp = es.get("thumbnail_path")
        if tp:
            etp = Path(str(tp))
            _add(etp, f"renders/openshorts/{etp.name}", "image/png")

    pdir_str = str(agent3_dict.get("project_dir") or "").strip()
    if pdir_str:
        pdir = Path(pdir_str)
        os_dir = pdir / "renders" / "openshorts"
        if os_dir.is_dir():
            for fp in sorted(os_dir.iterdir()):
                if fp.suffix.lower() == ".mp4":
                    _add(fp, f"renders/openshorts/{fp.name}", "video/mp4")
                elif fp.name.lower().endswith("_thumb.png"):
                    _add(fp, f"renders/openshorts/{fp.name}", "image/png")

        dub_dir = pdir / "dubs"
        if dub_dir.is_dir():
            _add(dub_dir / "OMNI_GLOBAL_DUB_PACK.zip", "dubs/OMNI_GLOBAL_DUB_PACK.zip", "application/zip")
            _add(dub_dir / "dub_manifest.json", "dubs/dub_manifest.json", "application/json")

        pub_man = pdir / "publish" / "publish_manifest.json"
        _add(pub_man, "publish/publish_manifest.json", "application/json")

    return targets


def upload_project_renders_to_gcs(
    project_id: str,
    agent3_dict: Dict[str, Any],
    *,
    db: Any = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> int:
    """Uploads all finished deliverables (16:9, Shorts, extra Shorts, thumbs, subs, dubs, manifests) to GCS."""
    if not project_id or project_id.startswith(("test_", "stitch_verify_")):
        return 0
    targets = _collect_gcs_targets(agent3_dict)
    if not targets:
        return 0

    uploaded = 0
    gcs_objects: Dict[str, Dict[str, Any]] = dict(
        ((agent3_dict.get("cloud_backup") or {}).get("gcs") or {}).get("objects") or {}
    )
    bucket_used = ""
    total = len(targets)

    for idx, (local_p, rel_key, ctype) in enumerate(targets, start=1):
        obj_name = f"projects/{project_id}/{rel_key}"
        if progress_cb:
            try:
                pct = int(((idx - 1) / float(total)) * 100)
                progress_cb(pct, f"GCS ({idx}/{total}): {local_p.name}")
            except Exception:
                pass
        ok, bkt, sz = _upload_file_resumable_to_gcs(local_p, obj_name, content_type=ctype)
        if ok:
            uploaded += 1
            bucket_used = bkt or bucket_used
            gcs_objects[rel_key] = {
                "object_name": obj_name,
                "size": sz,
                "bucket": bkt,
            }

    if gcs_objects:
        import datetime

        cb = dict(agent3_dict.get("cloud_backup") or {})
        cb["gcs"] = {
            "bucket": bucket_used or os.getenv("OMNI_GCS_BUCKET", "").strip(),
            "objects": gcs_objects,
            "synced_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        agent3_dict["cloud_backup"] = cb
        if db is not None:
            try:
                rec = db.get_project(project_id)
                if rec:
                    a3_cur = dict(rec.get("agent3_data") or {})
                    a3_cb = dict(a3_cur.get("cloud_backup") or {})
                    a3_cb["gcs"] = cb["gcs"]
                    a3_cur["cloud_backup"] = a3_cb
                    db.update_project_stage(project_id, agent3_data=a3_cur)
            except Exception as exc:
                logger.debug("Could not persist GCS cloud_backup metadata for %s: %s", project_id, exc)
    return uploaded


def upload_project_to_all_clouds(
    project_id: str,
    agent3_dict: Dict[str, Any],
    *,
    db: Any = None,
    blocking: bool = False,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Unified post-render cloud backup orchestrator:
      1. Syncs deliverables to private Google Cloud Storage (if enabled).
      2. Syncs deliverables + artifacts to Google Drive (if connected).
      3. If `auto_delete_local_after_gdrive == '1'` and Drive backup verified primary MP4s,
         safely removes local video files to reclaim disk space.
    """
    if not project_id or project_id.startswith(("test_", "stitch_verify_", "proj_")):
        return {"ok": True, "skipped": True}
    if not blocking and os.getenv("OMNI_DISABLE_CLOUD_SYNC", "").strip().lower() in ("1", "true", "yes"):
        return {"ok": True, "skipped": True}

    def _run() -> Dict[str, Any]:
        summary: Dict[str, Any] = {
            "ok": True,
            "project_id": project_id,
            "gcs_uploaded": 0,
            "gdrive": None,
            "auto_deleted": None,
        }
        if is_cloud_sync_enabled():
            try:
                summary["gcs_uploaded"] = upload_project_renders_to_gcs(
                    project_id,
                    agent3_dict,
                    db=db,
                    progress_cb=progress_cb,
                )
            except Exception as exc:
                logger.warning("GCS backup error for %s: %s", project_id, exc)

        try:
            from storage.gdrive_sync import (
                delete_project_local_videos,
                is_gdrive_connected,
                sync_project_to_gdrive,
            )

            database = db
            if database is None:
                from storage.db import get_db

                database = get_db()

            if is_gdrive_connected(database):
                gd_res = sync_project_to_gdrive(
                    project_id,
                    db=database,
                    progress_cb=progress_cb,
                )
                summary["gdrive"] = gd_res
                if gd_res.get("ok") and database.get_setting("auto_delete_local_after_gdrive", "0") == "1":
                    summary["auto_deleted"] = delete_project_local_videos(
                        project_id,
                        db=database,
                        require_cloud_backup=True,
                    )
        except Exception as exc:
            logger.warning("Google Drive backup error for %s: %s", project_id, exc)
            summary["gdrive_error"] = str(exc)

        return summary

    if blocking:
        return _run()
    t = threading.Thread(target=_run, daemon=True, name=f"cloud_backup_{project_id[:12]}")
    t.start()
    return {"ok": True, "async": True, "thread": t.name}


def ensure_project_renders_local(
    project_id: str,
    agent3_dict: Optional[Dict[str, Any]],
    *,
    db: Any = None,
) -> None:
    """Restores final rendered deliverables onto local disk if missing (tries GCS first, then Google Drive)."""
    if not project_id or not agent3_dict:
        return
    targets = [
        ("thumbnail_16x9_path", "renders/thumbnail_16x9.png"),
        ("thumbnail_9x16_path", "renders/thumbnail_9x16_short.png"),
        ("video_16x9_path", "renders/OMNI_FINAL_16x9_1080p.mp4"),
        ("video_9x16_shorts_path", "renders/OMNI_SHORTS_9x16.mp4"),
        ("ass_subtitles_16x9_path", "renders/subtitles_16x9.ass"),
        ("ass_subtitles_9x16_path", "renders/subtitles_9x16.ass"),
    ]
    for key, rel_key in targets:
        p_str = agent3_dict.get(key)
        if not p_str:
            continue
        p = Path(str(p_str))
        if p.exists() and p.stat().st_size >= 1024:
            continue
        if _download_file_from_gcs(f"projects/{project_id}/{rel_key}", p):
            continue
        try:
            from storage.gdrive_sync import download_project_file_from_gdrive

            download_project_file_from_gdrive(project_id, rel_key, p, db=db)
        except Exception:
            pass

    for es in agent3_dict.get("extra_shorts") or []:
        if not isinstance(es, dict):
            continue
        vp = es.get("video_path") or es.get("path")
        if not vp:
            continue
        ep = Path(str(vp))
        if ep.exists() and ep.stat().st_size >= 1024:
            continue
        rel = f"renders/openshorts/{ep.name}"
        if _download_file_from_gcs(f"projects/{project_id}/{rel}", ep):
            continue
        try:
            from storage.gdrive_sync import download_project_file_from_gdrive

            download_project_file_from_gdrive(project_id, rel, ep, db=db)
        except Exception:
            pass


def restore_projects_from_gcs_async(db: Any) -> bool:
    """Starts `restore_projects_from_gcs_once(db)` in a background daemon thread so UI login never blocks."""
    global _ASYNC_RESTORE_STARTED
    if os.getenv("OMNI_DISABLE_CLOUD_SYNC", "").strip().lower() in ("1", "true", "yes"):
        return False
    with _SYNC_LOCK:
        if _RESTORED_FLAG or _ASYNC_RESTORE_STARTED:
            return False
        _ASYNC_RESTORE_STARTED = True
    threading.Thread(
        target=restore_projects_from_gcs_once,
        args=(db,),
        daemon=True,
        name="gcs_restore_boot",
    ).start()
    return True


def restore_projects_from_gcs_once(db: Any, *, force: bool = False) -> int:
    """
    On fresh container startup (e.g., Streamlit Cloud reboot), fetches all backed-up
    `projects/*/project.json` workspaces from GCS in parallel and hydrates local SQLite!
    """
    global _RESTORED_FLAG
    with _SYNC_LOCK:
        if _RESTORED_FLAG and not force:
            return 0
        _RESTORED_FLAG = True

    token, gcp_proj, bucket = _get_gcs_auth()
    if not token or not _ensure_bucket(token, gcp_proj, bucket):
        return 0

    restored = 0
    try:
        list_url = (
            f"https://storage.googleapis.com/storage/v1/b/"
            f"{urllib.parse.quote(bucket, safe='')}/o?prefix=projects/&maxResults=500"
        )
        req = urllib.request.Request(list_url, headers={"Authorization": f"Bearer {token}"})
        with _urlopen(req, timeout=10) as resp:
            items: List[Dict[str, Any]] = json.loads(resp.read().decode("utf-8")).get("items", []) or []

        names = [str(item.get("name") or "") for item in items if str(item.get("name") or "").endswith("/project.json")]

        def _fetch_one(obj_name: str) -> Optional[Dict[str, Any]]:
            try:
                obj_url = (
                    f"https://storage.googleapis.com/storage/v1/b/"
                    f"{urllib.parse.quote(bucket, safe='')}/o/"
                    f"{urllib.parse.quote(obj_name, safe='')}?alt=media"
                )
                req_o = urllib.request.Request(obj_url, headers={"Authorization": f"Bearer {token}"})
                with _urlopen(req_o, timeout=10) as r_o:
                    rec = json.loads(r_o.read().decode("utf-8"))
                if isinstance(rec, dict) and rec.get("id") and rec.get("topic"):
                    return rec
            except Exception as item_exc:
                logger.debug("Skipped restoring GCS project %s: %s", obj_name, item_exc)
            return None

        if names:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(names))) as pool:
                for rec in pool.map(_fetch_one, names):
                    if rec is not None and db.upsert_project_from_cloud(rec):
                        restored += 1
    except Exception as exc:
        logger.debug("GCS project restore skipped: %s", exc)
    return restored


# ==============================================================================
# ENCRYPTED PRIVATE GCS CHANNEL & OAUTH VAULT (PERSISTS ACROSS STREAMLIT REBOOTS)
# ==============================================================================
_VAULT_OBJECT_NAME = "vault/connected_channels_v1.enc"
_VAULT_RESTORED_DBS: set[str] = set()


def _encrypt_vault_bytes(plaintext: bytes, secret_key: str) -> bytes:
    """Encrypts `plaintext` with PBKDF2-HMAC-SHA256 + CTR-HMAC-SHA256 + authenticated MAC (stdlib only)."""
    import base64
    import hashlib
    import hmac

    salt = os.urandom(16)
    master = hashlib.pbkdf2_hmac("sha256", secret_key.encode("utf-8"), salt, 120_000, dklen=64)
    enc_key, mac_key = master[:32], master[32:]
    out = bytearray(len(plaintext))
    for blk_i in range(0, len(plaintext), 32):
        ks = hmac.new(enc_key, salt + blk_i.to_bytes(8, "big"), hashlib.sha256).digest()
        chunk = plaintext[blk_i : blk_i + 32]
        for j, b_val in enumerate(chunk):
            out[blk_i + j] = b_val ^ ks[j]
    cipher = bytes(out)
    tag = hmac.new(mac_key, b"OMNIV1" + salt + cipher, hashlib.sha256).digest()
    return b"OMNIV1:" + base64.b64encode(salt + tag + cipher)


def _decrypt_vault_bytes(blob: bytes, secret_key: str) -> Optional[bytes]:
    import base64
    import hashlib
    import hmac

    if not blob or not blob.startswith(b"OMNIV1:"):
        return None
    try:
        raw = base64.b64decode(blob[7:])
        if len(raw) < 48:
            return None
        salt, tag, cipher = raw[:16], raw[16:48], raw[48:]
        master = hashlib.pbkdf2_hmac("sha256", secret_key.encode("utf-8"), salt, 120_000, dklen=64)
        enc_key, mac_key = master[:32], master[32:]
        exp_tag = hmac.new(mac_key, b"OMNIV1" + salt + cipher, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, exp_tag):
            return None
        out = bytearray(len(cipher))
        for blk_i in range(0, len(cipher), 32):
            ks = hmac.new(enc_key, salt + blk_i.to_bytes(8, "big"), hashlib.sha256).digest()
            chunk = cipher[blk_i : blk_i + 32]
            for j, b_val in enumerate(chunk):
                out[blk_i + j] = b_val ^ ks[j]
        return bytes(out)
    except Exception:
        return None


def sync_oauth_vault_to_gcs(db: Any, secret_key: str) -> bool:
    """Encrypts and backs up connected YouTube + Google Drive OAuth records to private GCS."""
    if not secret_key or not is_cloud_sync_enabled():
        return False
    try:
        yt_list = db.list_youtube_channels() or []
        gd_rec = db.get_oauth_token("gdrive")
        payload = {
            "version": 1,
            "updated_at": time.time(),
            "youtube_channels": yt_list,
            "gdrive": gd_rec,
        }
        enc = _encrypt_vault_bytes(
            json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8"),
            secret_key,
        )
        return _upload_bytes_to_gcs(_VAULT_OBJECT_NAME, enc, content_type="application/octet-stream")
    except Exception as exc:
        logger.debug("OAuth vault GCS sync skipped: %s", exc)
        return False


def fetch_oauth_vault_from_gcs(secret_key: str) -> Optional[Dict[str, Any]]:
    """Downloads and decrypts the connected channel vault from private GCS if available."""
    if not secret_key or not is_cloud_sync_enabled():
        return None
    token, gcp_proj, bucket = _get_gcs_auth()
    if not token or not _ensure_bucket(token, gcp_proj, bucket):
        return None
    try:
        url = (
            f"https://storage.googleapis.com/storage/v1/b/"
            f"{urllib.parse.quote(bucket, safe='')}/o/"
            f"{urllib.parse.quote(_VAULT_OBJECT_NAME, safe='')}?alt=media"
        )
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        with _urlopen(req, timeout=10) as resp:
            blob = resp.read()
        dec = _decrypt_vault_bytes(blob, secret_key)
        if not dec:
            return None
        parsed = json.loads(dec.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else None
    except urllib.error.HTTPError as he:
        if he.code != 404:
            logger.debug("OAuth vault GCS fetch HTTP %s", he.code)
    except Exception as exc:
        logger.debug("OAuth vault GCS fetch skipped: %s", exc)
    return None

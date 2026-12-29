"""
OMNI STUDIO — Automated YouTube Studio Multi-Language Dub, SRT & Thumbnail Uploader
===================================================================================
Orchestrates two sanctioned, zero-workaround upload paths for regional packs:
  1. Official YouTube Data API v3 (`videos.update` localizations + optional `captions.insert`
     when `youtube.force-ssl` is authorized).
  2. External Google Chrome over CDP via `threejs_studio/studio_dub_uploader.mjs` (`playwright-core`,
     persistent profile `~/.omni-studio-chrome/chrome-profile`), which natively intercepts Chrome
     file choosers to attach `.m4a` dubbed audio tracks, `.srt` subtitles (at $0 / 0 API quota!),
     and localized `.jpg` thumbnails directly on `studio.youtube.com/video/<ID>/translations`,
     automatically switching Brand Accounts (`@dharmagathaepic`, `@macrocurvefinance`, etc.) and
     skipping primary-language auto-generated subtitles.

Never bypasses Google sign-in, 2FA, or CAPTCHAs: if the external Chrome profile is not signed in,
`launch_studio_chrome_login` opens a visible Chrome window so the user signs in normally once.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from backend.config import OmniStudioConfig
from backend.global_localization import resolve_channel_localization_plan
from backend.multilang_dubbing import (
    GLOBAL_DUB_LANGUAGES,
    infer_youtube_default_language,
    load_project_dub_manifest,
)
from backend.publish_all import (
    STUDIO_LANGUAGE_NAMES,
    _build_studio_tasks,
    _localization_payload,
    load_publish_manifest,
    mark_studio_task,
    save_publish_manifest,
)
from backend.schemas import Agent1Output, Agent3Output
from storage.db import OmniDatabase, get_db

logger = logging.getLogger("omni_studio.studio_dub_uploader")

_REPO_ROOT = Path(__file__).resolve().parent.parent
_UPLOADER_MJS = _REPO_ROOT / "threejs_studio" / "studio_dub_uploader.mjs"
_DEFAULT_CHROME_PROFILE = Path.home() / ".omni-studio-chrome" / "chrome-profile"


_SRT_TS_RE = re.compile(r"\d{2}:\d{2}:\d{2}[,.]\d{3}\s*-->\s*\d{2}:\d{2}:\d{2}[,.]\d{3}")
_SCRIPT_RANGES_BY_LANG: Dict[str, Tuple[str, str]] = {
    "ta-IN": (r"[\u0B80-\u0BFF]", "Tamil"),
    "te-IN": (r"[\u0C00-\u0C7F]", "Telugu"),
    "bn-IN": (r"[\u0980-\u09FF]", "Bengali"),
    "kn-IN": (r"[\u0C80-\u0CFF]", "Kannada"),
    "hi-IN": (r"[\u0900-\u097F]", "Devanagari (Hindi)"),
    "mr-IN": (r"[\u0900-\u097F]", "Devanagari (Marathi)"),
}
# Same-language regional pairs where identical short poster text is legitimately possible
_SAME_BASE_LANG_PAIRS = {frozenset({"es-ES", "es-MX"}), frozenset({"pt-PT", "pt-BR"})}


def validate_studio_srt_file(srt_path: Path, lang_code: str, role: str) -> Tuple[bool, str]:
    """
    Strictly validates a `.srt` file before uploading to YouTube Studio:
      - File exists, non-empty, contains valid SRT timestamps.
      - Directory/filename matches `lang_code` AND matches video `role` (prevents uploading a long SRT onto a Short or vice versa!).
      - For Indic languages, verifies the expected native script actually appears in the cues (blocks English passthrough / swapped files!).
    """
    if not srt_path.is_file() or srt_path.stat().st_size < 20:
        return False, f"SRT missing or empty ({srt_path.name})"
    fname = srt_path.name
    parent_name = srt_path.parent.name
    if lang_code not in fname and parent_name != lang_code:
        return False, f"SRT language mismatch: '{fname}' (dir '{parent_name}') does not belong to {lang_code}"
    if role == "long" and (fname.startswith("short_hook_") or fname.startswith("detail_")):
        return False, f"Role mismatch: refusing to upload Short SRT '{fname}' onto Long video"
    if role == "hook" and not fname.startswith("short_hook_"):
        return False, f"Role mismatch: expected 'short_hook_*.srt' for Hook Short, got '{fname}'"
    if role.startswith("detail_") and not fname.startswith(f"{role}_"):
        return False, f"Role mismatch: expected '{role}_*.srt' for {role}, got '{fname}'"

    txt = srt_path.read_text(encoding="utf-8", errors="ignore")
    if not _SRT_TS_RE.search(txt):
        return False, f"Invalid SRT format (no timestamp cues found in '{fname}')"
    if lang_code in _SCRIPT_RANGES_BY_LANG:
        pat, script_name = _SCRIPT_RANGES_BY_LANG[lang_code]
        hits = re.findall(pat, txt)
        if len(hits) < 6:
            return False, f"Wrong-script SRT blocked for {lang_code}: expected {script_name} characters in '{fname}' (found {len(hits)})"
    return True, "ok"


def validate_studio_audio_file(audio_path: Path, lang_code: str, role: str) -> Tuple[bool, str]:
    """Strictly validates a dubbed `.m4a` file matches `lang_code` and `role` before uploading."""
    if not audio_path.is_file() or audio_path.stat().st_size < 4096:
        return False, f"Audio file missing or too small ({audio_path.name})"
    fname = audio_path.name
    parent_name = audio_path.parent.name
    if lang_code not in fname and parent_name != lang_code:
        return False, f"Audio language mismatch: '{fname}' (dir '{parent_name}') does not belong to {lang_code}"
    if role == "long" and (fname.startswith("short_hook_") or fname.startswith("detail_")):
        return False, f"Role mismatch: refusing to upload Short audio '{fname}' onto Long video"
    if role == "hook" and not fname.startswith("short_hook_"):
        return False, f"Role mismatch: expected 'short_hook_*.m4a' for Hook Short, got '{fname}'"
    if role.startswith("detail_") and not fname.startswith(f"{role}_"):
        return False, f"Role mismatch: expected '{role}_*.m4a' for {role}, got '{fname}'"
    return True, "ok"


def validate_studio_thumbnail_file(
    thumb_path: Path,
    lang_code: str,
    role: str,
    *,
    is_short: bool,
    sibling_md5_by_lang: Dict[str, str],
) -> Tuple[bool, str]:
    """
    Strictly validates a localized thumbnail before uploading:
      - Valid JPEG/PNG image bytes > 4KB.
      - Belongs to `lang_code` folder/filename and matches `long` (never uploads `thumb_short_*` onto a 16:9 Long video).
      - Rejects cross-script duplicate thumbnails (e.g. `bn-IN` byte-identical to `mr-IN` / `hi-IN`).
    """
    if is_short:
        return False, "Localized thumbnails are not supported on Shorts in YouTube Studio"
    if not thumb_path.is_file() or thumb_path.stat().st_size < 4096:
        return False, f"Thumbnail missing or too small ({thumb_path.name})"
    fname = thumb_path.name
    parent_name = thumb_path.parent.name
    if lang_code not in fname and parent_name != lang_code:
        return False, f"Thumbnail language mismatch: '{fname}' (dir '{parent_name}') does not belong to {lang_code}"
    if role == "long" and fname.startswith("thumb_short_"):
        return False, f"Role mismatch: refusing to upload portrait '{fname}' onto 16:9 Long video"
    raw_head = thumb_path.read_bytes()[:12]
    if not (raw_head.startswith(b"\xff\xd8\xff") or raw_head.startswith(b"\x89PNG")):
        return False, f"Corrupt thumbnail image header in '{fname}'"
    cur_md5 = hashlib.md5(thumb_path.read_bytes()).hexdigest()
    for other_lc, other_md5 in sibling_md5_by_lang.items():
        if other_lc != lang_code and other_md5 == cur_md5:
            if frozenset({lang_code, other_lc}) not in _SAME_BASE_LANG_PAIRS:
                return (
                    False,
                    f"Blocked duplicate thumbnail for {lang_code}: byte-identical to {other_lc} ('{fname}') — regenerate localized thumbnails first",
                )
    return True, "ok"


def _resolve_abs_file(raw_path: Any) -> Optional[Path]:
    s = str(raw_path or "").strip()
    if not s:
        return None
    p = Path(s)
    if p.is_file():
        return p.resolve()
    p_repo = _REPO_ROOT / s
    if p_repo.is_file():
        return p_repo.resolve()
    return None


def _resolve_node_binary() -> str:
    env_node = os.getenv("NODE_BINARY", "").strip()
    if env_node and Path(env_node).exists():
        return env_node
    found = shutil.which("node")
    if found:
        return found
    for cand in ("/opt/homebrew/bin/node", "/usr/local/bin/node", "/usr/bin/node"):
        if Path(cand).exists():
            return cand
    raise RuntimeError("Node.js binary (`node`) not found on PATH.")


def is_external_chrome_available() -> bool:
    home_apps = Path.home() / "Applications"
    candidates = [
        os.getenv("CHROME_PATH", "").strip(),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        str(home_apps / "Google Chrome.app/Contents/MacOS/Google Chrome"),
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        str(home_apps / "Chromium.app/Contents/MacOS/Chromium"),
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
    ]
    return any(bool(p and Path(p).exists()) for p in candidates)


def ensure_project_publish_manifest_seeded(
    project_id: str,
    *,
    db: Optional[OmniDatabase] = None,
) -> Optional[Dict[str, Any]]:
    """
    Ensures projects published individually via Step 04 (before `publish_all`) still have a
    `publish/publish_manifest.json` with `studio_tasks` so `studio-upload` works on EVERY video.
    """
    database = db or get_db()
    rec = database.get_project(project_id)
    if not rec:
        return None
    a1_raw = rec.get("agent1_data") or {}
    a3_raw = rec.get("agent3_data") or {}
    a4_raw = rec.get("agent4_data") or {}
    pdir_str = str(a3_raw.get("project_dir") or "").strip()
    if not pdir_str:
        return None
    pdir = Path(pdir_str)
    pub_man = load_publish_manifest(pdir)
    if pub_man.get("videos"):
        return pub_man

    vid_long = str(rec.get("youtube_video_id") or a4_raw.get("video_id") or "").strip()
    if not vid_long:
        return None

    dub_man = load_project_dub_manifest(pdir)
    if not (dub_man.get("languages") or {}):
        return None

    lang_tone = str(a1_raw.get("language_tone") or rec.get("language_tone") or "English")
    niche_val = str(a1_raw.get("niche") or rec.get("niche") or "Education")
    fmt_val = str(a1_raw.get("video_format") or a3_raw.get("video_format") or rec.get("video_format") or "long_and_short")

    ch_id = str(rec.get("target_channel_id") or "").strip()
    ch_title = str(rec.get("target_channel_title") or "").strip()
    plan = resolve_channel_localization_plan(
        ch_id,
        ch_title,
        language_tone=lang_tone,
        niche=niche_val,
    )
    is_short_only = fmt_val == "short_only"
    role = "main_short" if is_short_only else "long"
    pub_man = {
        "project_id": project_id,
        "channel_id": ch_id,
        "channel_title": ch_title,
        "playlist_id": str(rec.get("target_playlist_id") or ""),
        "plan": plan,
        "videos": [
            {
                "role": role,
                "is_short": is_short_only,
                "video_id": vid_long,
                "watch_url": f"https://www.youtube.com/watch?v={vid_long}",
                "studio_url": f"https://studio.youtube.com/video/{vid_long}/edit",
                "studio_languages_url": f"https://studio.youtube.com/video/{vid_long}/translations",
                "studio_tasks": _build_studio_tasks(dub_man, role, plan),
            }
        ],
    }
    save_publish_manifest(pdir, pub_man)
    return pub_man


def launch_studio_chrome_login(
    *,
    timeout_sec: int = 300,
    profile_dir: Optional[Path] = None,
    cdp_port: int = 9334,
) -> Dict[str, Any]:
    """
    Opens a visible external Google Chrome window on `https://studio.youtube.com` using the
    dedicated persistent profile so the user signs in once normally.
    """
    if not _UPLOADER_MJS.is_file():
        return {"ok": False, "error": f"Uploader script missing at {_UPLOADER_MJS}"}
    if not is_external_chrome_available():
        return {"ok": False, "error": "Google Chrome is not installed on this machine (unavailable on headless Streamlit Cloud)."}

    node_bin = _resolve_node_binary()
    prof = str(profile_dir or _DEFAULT_CHROME_PROFILE)
    cmd = [
        node_bin,
        str(_UPLOADER_MJS),
        "--login",
        "--profile-dir",
        prof,
        "--port",
        str(int(cdp_port)),
        "--timeout-sec",
        str(max(30, int(timeout_sec))),
    ]
    import sys as _sys

    proc = subprocess.Popen(
        cmd,
        cwd=str(_REPO_ROOT / "threejs_studio"),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    stderr_lines: List[str] = []
    assert proc.stderr is not None
    for raw_ln in proc.stderr:
        ln = raw_ln.strip()
        if not ln:
            continue
        stderr_lines.append(ln)
        if ln.startswith("OMNI_PROGRESS:"):
            try:
                ev = json.loads(ln.split("OMNI_PROGRESS:", 1)[1])
                if ev.get("message"):
                    print(f"[studio-login] {ev['message']}", file=_sys.stderr, flush=True)
            except Exception:
                pass
    stdout_txt = (proc.stdout.read() if proc.stdout else "").strip()
    rc = proc.wait(timeout=max(45, int(timeout_sec) + 30))
    out_txt = stdout_txt.splitlines()
    last_line = out_txt[-1].strip() if out_txt else ""
    try:
        return json.loads(last_line)
    except Exception:
        return {
            "ok": rc == 0,
            "error": ("\n".join(stderr_lines[-5:]) or last_line or "Chrome login exited unexpectedly")[-400:],
        }


def _resolve_channel_handle(channel_id: str, db: OmniDatabase) -> str:
    for ch in db.list_youtube_channels():
        if str(ch.get("channel_id") or "").strip() == channel_id:
            h = str(
                ch.get("account_email")
                or (ch.get("token_dict") or {}).get("connected_custom_url")
                or ""
            ).strip()
            if h and not h.startswith("@") and "@" not in h:
                h = f"@{h}"
            return h if h.startswith("@") else ""
    prof = db.get_channel_profile(channel_id) if channel_id else None
    if prof and prof.get("suggested_handle"):
        return str(prof["suggested_handle"]).strip()
    return ""


def upload_pending_studio_dubs(
    *,
    project_id: Optional[str] = None,
    video_id_override: Optional[str] = None,
    channel_filter: Optional[str] = None,
    roles_filter: Optional[Sequence[str]] = None,
    items_filter: Optional[Sequence[str]] = None,
    api_captions_only: bool = False,
    push_api_captions_first: bool = False,
    headless: bool = False,
    force: bool = False,
    interactive_login_sec: int = 120,
    profile_dir: Optional[Path] = None,
    cdp_port: int = 9334,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Uploads pending multi-language `.m4a` audio tracks, `.srt` subtitles, and localized `.jpg`
    thumbnails across one or all published projects:
      - If `api_captions_only=True` (or external Chrome is unavailable, e.g. on Streamlit Cloud),
        pushes localized Titles/Descriptions + `.srt` subtitles via YouTube Data API v3 (`youtube.force-ssl`).
      - When external Chrome is available, drives `threejs_studio/studio_dub_uploader.mjs` over CDP
        to attach `.m4a` audio + `.srt` subtitles (0 API quota!) + localized `.jpg` thumbnails directly
        in YouTube Studio and marks every completed item in `publish_manifest.json`.
    """
    from backend.agent4_youtube_publisher import push_youtube_localizations_and_captions

    cfg = config or OmniStudioConfig()
    database = db or get_db()
    allowed_roles = {r.strip() for r in (roles_filter or []) if r and r.strip()}
    allowed_items = {
        it.strip()
        for it in (items_filter or ("audio", "subtitle", "thumbnail", "related_video"))
        if it and it.strip()
    }
    filt_low = (channel_filter or "").strip().lower()

    def _report(pct: int, msg: str) -> None:
        logger.info("[StudioDubUpload] %d%% — %s", pct, msg)
        if progress_cb:
            try:
                progress_cb(max(1, min(100, int(pct))), msg)
            except Exception:
                pass

    if project_id:
        ensure_project_publish_manifest_seeded(project_id, db=database)

    raw_rows = [database.get_project(project_id)] if project_id else database.list_projects(limit=2000)
    video_jobs: List[Dict[str, Any]] = []
    api_pushed_captions: List[Dict[str, Any]] = []
    quota_stopped_api = False

    chrome_ok = is_external_chrome_available() and _UPLOADER_MJS.is_file() and not api_captions_only
    run_api_captions = bool(api_captions_only or push_api_captions_first or not chrome_ok)

    for row in raw_rows:
        if not row:
            continue
        pid = str(row.get("id") or "")
        if not pid:
            continue
        # CRITICAL: `list_projects()` returns summary rows without `agent1_data` / `agent3_data`!
        rec = row if ("agent3_data" in row and row.get("agent3_data") is not None) else (database.get_project(pid) or {})
        if not rec:
            continue

        pdir_str = str((rec.get("agent3_data") or {}).get("project_dir") or "").strip()
        if not pdir_str:
            continue
        pdir_raw = Path(pdir_str)
        pdir = pdir_raw if pdir_raw.is_absolute() else (_REPO_ROOT / pdir_raw)
        pub_man = load_publish_manifest(pdir)
        if not pub_man.get("videos"):
            pub_man = ensure_project_publish_manifest_seeded(pid, db=database) or {}
        if not pub_man.get("videos"):
            continue

        ch_id = str(rec.get("target_channel_id") or pub_man.get("channel_id") or "").strip()
        ch_title = str(rec.get("target_channel_title") or pub_man.get("channel_title") or "").strip()
        if filt_low and filt_low not in ch_id.lower() and filt_low not in ch_title.lower():
            continue

        dub_man = load_project_dub_manifest(pdir)
        a1_raw = rec.get("agent1_data") or {}
        yt_default_lang = infer_youtube_default_language(str(a1_raw.get("language_tone") or "English"))
        plan = pub_man.get("plan") or resolve_channel_localization_plan(
            ch_id,
            ch_title,
            language_tone=str(a1_raw.get("language_tone") or "English"),
            niche=str(a1_raw.get("niche") or "Education"),
        )
        ch_handle = _resolve_channel_handle(ch_id, database)

        for v_entry in pub_man.get("videos") or []:
            role = str(v_entry.get("role") or "long")
            if allowed_roles and role not in allowed_roles:
                continue
            vid = str(video_id_override or v_entry.get("video_id") or "").strip()
            if not vid:
                continue
            st_tasks = v_entry.get("studio_tasks") or {}

            # Optional / Fallback API Captions pass (uses `youtube.force-ssl` when authorized)
            if run_api_captions and not quota_stopped_api and "subtitle" in allowed_items:
                pending_sub_langs: List[str] = []
                for lc, t in st_tasks.items():
                    if t.get("is_primary") or not (force or t.get("subtitle") in ("pending", "failed")):
                        continue
                    srt_cand = _resolve_abs_file(t.get("srt_path"))
                    if srt_cand is None:
                        continue
                    s_ok, s_reason = validate_studio_srt_file(srt_cand, lc, role)
                    if not s_ok:
                        logger.error("[StudioPreCheck-API] %s %s %s SRT blocked: %s", pid, role, lc, s_reason)
                        mark_studio_task(pid, role, lc, "subtitle", "failed", note=s_reason, db=database)
                        continue
                    pending_sub_langs.append(lc)
                if pending_sub_langs:
                    _report(10, f"Pushing {len(pending_sub_langs)} .srt caption(s) via YouTube Data API for {vid} ({role})...")
                    sub_plan = dict(plan)
                    sub_plan["targets"] = pending_sub_langs
                    payload = _localization_payload(dub_man, role, sub_plan, with_captions=True, include_primary_captions=False)
                    done_aud_for_sub = [
                        lc for lc in pending_sub_langs if (st_tasks.get(lc) or {}).get("audio") == "done"
                    ]
                    loc_res = push_youtube_localizations_and_captions(
                        vid,
                        payload,
                        default_language=yt_default_lang,
                        push_titles_and_descriptions=bool(len(done_aud_for_sub) == len(pending_sub_langs)),
                        channel_id=ch_id or None,
                        config=cfg,
                        db=database,
                    )
                    uploaded_ycs = set(loc_res.get("captions_uploaded") or [])
                    for lc in pending_sub_langs:
                        yc = st_tasks[lc].get("youtube_code") or GLOBAL_DUB_LANGUAGES.get(lc, {}).get("youtube_code", lc)
                        if yc in uploaded_ycs:
                            mark_studio_task(pid, role, lc, "subtitle", "done_api", note="Uploaded via YouTube Data API", db=database)
                            st_tasks[lc]["subtitle"] = "done_api"
                            api_pushed_captions.append({"project_id": pid, "role": role, "video_id": vid, "lang_code": lc})
                    msg_low = str(loc_res.get("message") or "").lower()
                    if "quota" in msg_low:
                        quota_stopped_api = True

            if not chrome_ok:
                continue

            # Collect remaining pending browser tasks for this video WITH STRICT PRE-UPLOAD VALIDATION!
            is_short_v = bool(v_entry.get("is_short"))
            sibling_thumb_md5: Dict[str, str] = {}
            if not is_short_v:
                for _lc_m, _t_m in st_tasks.items():
                    if _t_m.get("is_primary"):
                        continue
                    _th_p = _resolve_abs_file(_t_m.get("thumb_path"))
                    if _th_p is not None and _th_p.is_file() and _th_p.stat().st_size >= 4096:
                        sibling_thumb_md5[_lc_m] = hashlib.md5(_th_p.read_bytes()).hexdigest()

            lang_jobs: List[Dict[str, Any]] = []
            for lc, t in st_tasks.items():
                if t.get("is_primary"):
                    if t.get("subtitle") == "pending":
                        mark_studio_task(pid, role, lc, "subtitle", "auto_default", note="Auto-generated default video language", db=database)
                    continue
                aud_abs = _resolve_abs_file(t.get("audio_path"))
                srt_abs = _resolve_abs_file(t.get("srt_path"))
                th_abs = _resolve_abs_file(t.get("thumb_path"))
                up_aud = bool(
                    "audio" in allowed_items
                    and (force or t.get("audio") in ("pending", "failed"))
                    and aud_abs is not None
                )
                up_sub = bool(
                    "subtitle" in allowed_items
                    and (force or t.get("subtitle") in ("pending", "failed"))
                    and srt_abs is not None
                )
                up_th = bool(
                    not is_short_v
                    and "thumbnail" in allowed_items
                    and (force or t.get("thumbnail") in ("pending", "failed"))
                    and th_abs is not None
                )
                if is_short_v and t.get("thumbnail") == "pending":
                    mark_studio_task(pid, role, lc, "thumbnail", "unavailable", note="Localized Thumbnail not supported on Shorts", db=database)

                if up_aud and aud_abs is not None:
                    a_ok, a_reason = validate_studio_audio_file(aud_abs, lc, role)
                    if not a_ok:
                        logger.error("[StudioPreCheck] %s %s %s audio blocked: %s", pid, role, lc, a_reason)
                        mark_studio_task(pid, role, lc, "audio", "failed", note=a_reason, db=database)
                        up_aud = False
                if up_sub and srt_abs is not None:
                    s_ok, s_reason = validate_studio_srt_file(srt_abs, lc, role)
                    if not s_ok:
                        logger.error("[StudioPreCheck] %s %s %s SRT blocked: %s", pid, role, lc, s_reason)
                        mark_studio_task(pid, role, lc, "subtitle", "failed", note=s_reason, db=database)
                        up_sub = False
                if up_th and th_abs is not None:
                    t_ok, t_reason = validate_studio_thumbnail_file(
                        th_abs, lc, role, is_short=is_short_v, sibling_md5_by_lang=sibling_thumb_md5
                    )
                    if not t_ok:
                        logger.error("[StudioPreCheck] %s %s %s thumbnail blocked: %s", pid, role, lc, t_reason)
                        mark_studio_task(pid, role, lc, "thumbnail", "failed", note=t_reason, db=database)
                        up_th = False

                if not (up_aud or up_sub or up_th):
                    continue
                lang_jobs.append(
                    {
                        "lang_code": lc,
                        "is_primary": False,
                        "studio_language": t.get("studio_language") or STUDIO_LANGUAGE_NAMES.get(lc, lc),
                        "audio_path": str(aud_abs) if aud_abs else "",
                        "srt_path": str(srt_abs) if srt_abs else "",
                        "thumb_path": str(th_abs) if th_abs else "",
                        "upload_audio": up_aud,
                        "upload_subtitle": up_sub,
                        "upload_thumbnail": up_th,
                    }
                )

            long_vid_for_short = ""
            long_title_for_short = str(a1_raw.get("selected_title") or rec.get("topic") or "").strip()
            want_rel_link = False
            if is_short_v and "related_video" in allowed_items:
                long_vid_for_short = str(
                    v_entry.get("related_video_id")
                    or next(
                        (
                            ve.get("video_id")
                            for ve in (pub_man.get("videos") or [])
                            if ve.get("role") == "long" and ve.get("video_id")
                        ),
                        "",
                    )
                    or rec.get("youtube_video_id")
                    or ""
                ).strip()
                if long_vid_for_short == vid:
                    long_vid_for_short = ""
                rel_st = str((v_entry.get("end_screen_tasks") or {}).get("related_video") or "pending")
                cached_rel = str(database.get_setting(f"short_related_video_linked_{vid}") or "").strip()
                if long_vid_for_short and (
                    force
                    or (rel_st in ("pending", "failed", "pending_long_public") and cached_rel != long_vid_for_short)
                ):
                    want_rel_link = True

            if lang_jobs or want_rel_link:
                video_jobs.append(
                    {
                        "project_id": pid,
                        "role": role,
                        "is_short": is_short_v,
                        "video_id": vid,
                        "channel_id": ch_id,
                        "channel_title": ch_title,
                        "channel_handle": ch_handle,
                        "languages": lang_jobs,
                        "link_related_video": want_rel_link,
                        "related_video_id": long_vid_for_short if want_rel_link else "",
                        "related_video_title": long_title_for_short if want_rel_link else "",
                    }
                )

    if api_captions_only or not chrome_ok:
        return {
            "ok": True,
            "mode": "api_captions_only",
            "chrome_available": is_external_chrome_available(),
            "api_captions_uploaded": api_pushed_captions,
            "quota_stopped_api": quota_stopped_api,
            "message": (
                f"Uploaded {len(api_pushed_captions)} .srt caption track(s) via YouTube Data API."
                + (" (External Chrome unavailable on this host for .m4a audio tracks.)" if not is_external_chrome_available() else "")
            ),
        }

    if not video_jobs:
        _report(100, "No pending YouTube Studio dub, subtitle, or thumbnail tasks remaining!")
        return {
            "ok": True,
            "mode": "external_chrome_playwright",
            "videos_processed": 0,
            "api_captions_uploaded": api_pushed_captions,
            "browser_items_done": 0,
            "browser_items_unavailable": 0,
            "browser_items_failed": 0,
            "message": "All regional dubs, subtitles, and thumbnails are already up to date!",
        }

    node_bin = _resolve_node_binary()
    prof = str(profile_dir or _DEFAULT_CHROME_PROFILE)
    total_items = sum(
        int(bool(vj.get("link_related_video")))
        + sum(
            int(lj["upload_audio"]) + int(lj["upload_subtitle"]) + int(lj["upload_thumbnail"])
            for lj in vj["languages"]
        )
        for vj in video_jobs
    )
    _report(15, f"Launching external Google Chrome uploader for {len(video_jobs)} video(s) ({total_items} item(s))...")

    with tempfile.NamedTemporaryFile("w", suffix="_studio_dub_job.json", delete=False, encoding="utf-8") as tf:
        json.dump({"force": bool(force), "videos": video_jobs}, tf, ensure_ascii=False, indent=2)
        job_manifest_path = Path(tf.name)

    try:
        cmd = [
            node_bin,
            str(_UPLOADER_MJS),
            "--manifest",
            str(job_manifest_path),
            "--profile-dir",
            prof,
            "--port",
            str(int(cdp_port)),
            "--interactive-login-sec",
            str(max(0, int(interactive_login_sec))),
        ]
        if headless:
            cmd.append("--headless")
        if force:
            cmd.append("--force")

        proc = subprocess.Popen(
            cmd,
            cwd=str(_REPO_ROOT / "threejs_studio"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        seen_items = 0
        stderr_lines: List[str] = []
        assert proc.stderr is not None
        for raw_ln in proc.stderr:
            ln = raw_ln.strip()
            if not ln:
                continue
            stderr_lines.append(ln)
            if ln.startswith("OMNI_PROGRESS:"):
                try:
                    ev = json.loads(ln.split("OMNI_PROGRESS:", 1)[1])
                    etype = ev.get("event")
                    if etype == "awaiting_user_login":
                        _report(18, str(ev.get("message") or "Waiting for Google Sign-In in Chrome..."))
                    elif etype == "switching_channel":
                        _report(22, f"Switching YouTube Studio to {ev.get('channelTitle') or ev.get('channelHandle')}...")
                    elif etype == "item_upload":
                        seen_items += 1
                        pct = 24 + int((seen_items / float(max(1, total_items))) * 72)
                        _report(
                            pct,
                            f"Uploading {ev.get('item')} [{ev.get('lang_code')}] on {ev.get('video_id')} ({ev.get('role')})...",
                        )
                except Exception:
                    pass

        stdout_txt = (proc.stdout.read() if proc.stdout else "").strip()
        rc = proc.wait(timeout=30)
    finally:
        job_manifest_path.unlink(missing_ok=True)

    last_json_line = stdout_txt.splitlines()[-1].strip() if stdout_txt else ""
    try:
        parsed_res = json.loads(last_json_line) if last_json_line else {}
    except Exception:
        parsed_res = {"ok": False, "error": (stdout_txt or "\n".join(stderr_lines[-8:]))[-500:]}

    if not parsed_res.get("ok"):
        return {
            "ok": False,
            "needs_login": bool(parsed_res.get("needs_login")),
            "profile_dir": prof,
            "api_captions_uploaded": api_pushed_captions,
            "error": str(parsed_res.get("error") or f"External Chrome uploader exited with code {rc}"),
        }

    done_cnt = 0
    unavail_cnt = 0
    fail_cnt = 0
    video_errors: List[str] = []
    detailed_items: List[Dict[str, Any]] = []
    localizations_unlocked: List[Dict[str, Any]] = []
    for vr in parsed_res.get("videos") or []:
        if vr.get("error"):
            fail_cnt += 1
            video_errors.append(f"{vr.get('video_id')}: {vr.get('error')}")
        newly_done_audio_by_pid_role: Dict[tuple, List[str]] = {}
        for it in vr.get("items") or []:
            st_val = str(it.get("status") or "failed")
            note_val = str(it.get("note") or "")
            pid_it = str(it["project_id"])
            role_it = str(it["role"])
            lc_it = str(it["lang_code"])
            item_it = str(it["item"])
            mark_studio_task(
                pid_it,
                role_it,
                lc_it,
                item_it,
                st_val,
                note=note_val,
                db=database,
            )
            detailed_items.append(it)
            if st_val == "done":
                done_cnt += 1
                if item_it == "audio":
                    newly_done_audio_by_pid_role.setdefault((pid_it, role_it, str(vr.get("video_id") or "")), []).append(lc_it)
                elif item_it == "related_video":
                    matched_vj = next((x for x in video_jobs if x.get("video_id") == vr.get("video_id")), None) or {}
                    if matched_vj.get("related_video_id"):
                        database.set_setting(
                            f"short_related_video_linked_{vr.get('video_id')}",
                            str(matched_vj["related_video_id"]),
                        )
            elif st_val in ("unavailable", "pending_long_public"):
                unavail_cnt += 1
            else:
                fail_cnt += 1

        # Automatically unlock translated YouTube Titles & Descriptions ONLY for languages whose `.m4a` dubbed audio succeeded!
        for (pid_u, role_u, vid_u), _new_lcs in newly_done_audio_by_pid_role.items():
            try:
                rec_u = database.get_project(pid_u) or {}
                pdir_u_raw = Path(str((rec_u.get("agent3_data") or {}).get("project_dir") or ""))
                pdir_u = pdir_u_raw if pdir_u_raw.is_absolute() else (_REPO_ROOT / pdir_u_raw)
                if not vid_u or not pdir_u.is_dir():
                    continue
                pub_u = load_publish_manifest(pdir_u)
                dub_u = load_project_dub_manifest(pdir_u)
                a1_u = rec_u.get("agent1_data") or {}
                ch_id_u = str(rec_u.get("target_channel_id") or pub_u.get("channel_id") or "").strip()
                yt_def_u = infer_youtube_default_language(str(a1_u.get("language_tone") or "English"))
                plan_u = pub_u.get("plan") or resolve_channel_localization_plan(
                    ch_id_u,
                    str(rec_u.get("target_channel_title") or pub_u.get("channel_title") or ""),
                    language_tone=str(a1_u.get("language_tone") or "English"),
                    niche=str(a1_u.get("niche") or "Education"),
                )
                v_ent_u = next((ve for ve in (pub_u.get("videos") or []) if ve.get("video_id") == vid_u or ve.get("role") == role_u), None) or {}
                all_done_aud_langs = [
                    lc for lc, tk in (v_ent_u.get("studio_tasks") or {}).items()
                    if not tk.get("is_primary") and tk.get("audio") == "done"
                ]
                if all_done_aud_langs:
                    loc_u = push_youtube_localizations_and_captions(
                        vid_u,
                        _localization_payload(dub_u, role_u, plan_u, with_captions=False),
                        default_language=yt_def_u,
                        selected_lang_codes=all_done_aud_langs,
                        push_titles_and_descriptions=True,
                        channel_id=ch_id_u or None,
                        config=cfg,
                        db=database,
                    )
                    if loc_u.get("localizations_pushed"):
                        localizations_unlocked.append({
                            "project_id": pid_u,
                            "role": role_u,
                            "video_id": vid_u,
                            "languages": loc_u["localizations_pushed"],
                        })
            except Exception as loc_exc:
                logger.warning("Post-dub localization unlock skipped for %s (%s): %s", vid_u, role_u, loc_exc)

    _report(100, f"Studio upload complete: {done_cnt} uploaded, {unavail_cnt} unavailable, {fail_cnt} failed.")
    err_suffix = f" Errors: {'; '.join(video_errors[:3])}" if video_errors else ""
    return {
        "ok": fail_cnt == 0,
        "mode": "external_chrome_playwright",
        "profile_dir": prof,
        "videos_processed": len(parsed_res.get("videos") or []),
        "api_captions_uploaded": api_pushed_captions,
        "browser_items_done": done_cnt,
        "browser_items_unavailable": unavail_cnt,
        "browser_items_failed": fail_cnt,
        "video_errors": video_errors,
        "items": detailed_items,
        "error": "; ".join(video_errors[:3]) if (fail_cnt > 0 and video_errors) else "",
        "message": (
            f"Uploaded {done_cnt} Studio item(s) across {len(parsed_res.get('videos') or [])} video(s)"
            + (f" (+ {len(api_pushed_captions)} API caption(s))" if api_pushed_captions else "")
            + (f", {unavail_cnt} unavailable/deferred" if unavail_cnt else "")
            + (f", {fail_cnt} failed" if fail_cnt else "")
            + "."
            + err_suffix
        ),
    }


_WATCH_URL_ID_RE = __import__("re").compile(
    r"(?:youtube\.com/watch\?v=|youtu\.be/)([A-Za-z0-9_-]{11})"
)
_STOPWORDS_REL = {
    "the", "and", "for", "with", "that", "this", "from", "your", "into", "why", "how",
    "what", "when", "where", "shorts", "short", "video", "explained", "visually", "actually",
    "never", "every", "just", "most", "more", "than", "over", "under", "part",
}


def _tokenize_title_for_match(text: str) -> set[str]:
    import re as _re

    cleaned = _re.sub(r"(?i)#shorts\b", " ", str(text or ""))
    tokens = _re.findall(r"[\w\u0900-\u097F]{3,}", cleaned.lower())
    return {t for t in tokens if t not in _STOPWORDS_REL and not t.isdigit()}


def _parse_iso8601_duration_sec(dur: str) -> int:
    import re as _re

    m = _re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", str(dur or "").strip())
    if not m:
        return 0
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)


def link_shorts_related_videos(
    *,
    project_id: Optional[str] = None,
    channel_filter: Optional[str] = None,
    short_video_id: Optional[str] = None,
    dry_run: bool = False,
    headless: bool = True,
    force: bool = False,
    interactive_login_sec: int = 90,
    profile_dir: Optional[Path] = None,
    cdp_port: int = 9334,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """
    Discovers all active (`public`, `unlisted`, or `scheduled`) YouTube Shorts across connected
    channels, resolves each Short's exact parent (or best topic-matched) `public`/`unlisted`
    Long-Form video on the same channel, and attaches YouTube Studio's clickable `▶ Related video`
    pill above the Short title via external Google Chrome CDP ($0 API upload quota).
    """
    from googleapiclient.discovery import build
    from backend.agent4_youtube_publisher import get_valid_youtube_credentials

    cfg = config or OmniStudioConfig()
    database = db or get_db()
    filt_low = (channel_filter or "").strip().lower()
    only_short = (short_video_id or "").strip()

    # Build lookup of Short video_id -> (project_id, role, parent_long_id) from publish_manifests & DB
    short_meta_by_vid: Dict[str, Dict[str, str]] = {}
    for row in database.list_projects(limit=2000):
        pid = str(row.get("id") or "")
        if not pid:
            continue
        rec = database.get_project(pid) or {}
        pdir_str = str((rec.get("agent3_data") or {}).get("project_dir") or "").strip()
        pdir = (Path(pdir_str) if Path(pdir_str).is_absolute() else (_REPO_ROOT / pdir_str)) if pdir_str else None
        pub_man = load_publish_manifest(pdir) if (pdir and pdir.is_dir()) else {}
        long_vid = str(
            next(
                (v.get("video_id") for v in (pub_man.get("videos") or []) if v.get("role") == "long" and v.get("video_id")),
                "",
            )
            or rec.get("youtube_video_id")
            or ""
        ).strip()
        for v in pub_man.get("videos") or []:
            svid = str(v.get("video_id") or "").strip()
            if v.get("is_short") and svid:
                short_meta_by_vid[svid] = {
                    "project_id": pid,
                    "role": str(v.get("role") or "hook"),
                    "long_id": str(v.get("related_video_id") or long_vid).strip(),
                    "manifest_status": str((v.get("end_screen_tasks") or {}).get("related_video") or ""),
                }

    try:
        with database._connect() as conn:
            pr_rows = conn.execute(
                """
                SELECT pr.project_id, pr.video_id, pr.watch_url, pr.status, p.youtube_video_id AS proj_long
                FROM publish_records pr
                LEFT JOIN projects p ON p.id = pr.project_id
                WHERE pr.video_id != ''
                """
            ).fetchall()
            for pr in pr_rows:
                svid = str(pr["video_id"] or "").strip()
                wurl = str(pr["watch_url"] or "")
                st_s = str(pr["status"] or "").lower()
                if ("/shorts/" in wurl or "short" in st_s) and svid not in short_meta_by_vid:
                    plong = str(pr["proj_long"] or "").strip()
                    short_meta_by_vid[svid] = {
                        "project_id": str(pr["project_id"] or ""),
                        "role": "hook",
                        "long_id": plong if plong != svid else "",
                        "manifest_status": "",
                    }
    except Exception:
        pass

    planned_jobs: List[Dict[str, Any]] = []
    already_linked: List[Dict[str, Any]] = []
    deferred_private_long: List[Dict[str, Any]] = []

    for ch in database.list_youtube_channels():
        cid = str(ch.get("channel_id") or "").strip()
        ctitle_db = str(ch.get("channel_title") or "").strip()
        if not cid.startswith("UC"):
            continue
        if filt_low and filt_low not in cid.lower() and filt_low not in ctitle_db.lower():
            continue

        creds, _ = get_valid_youtube_credentials(cfg, database, channel_id=cid)
        if not creds:
            continue
        yt = build("youtube", "v3", credentials=creds)
        c_res = yt.channels().list(part="contentDetails,snippet", id=cid).execute()
        c_items = c_res.get("items") or []
        if not c_items:
            continue
        up_pl = c_items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        live_ch_title = str(c_items[0]["snippet"].get("title") or ctitle_db).strip()
        ch_handle = _resolve_channel_handle(cid, database)

        all_vids: List[str] = []
        tok = None
        while True:
            pl_res = yt.playlistItems().list(part="contentDetails", playlistId=up_pl, maxResults=50, pageToken=tok).execute()
            all_vids.extend(it["contentDetails"]["videoId"] for it in pl_res.get("items", []))
            tok = pl_res.get("nextPageToken")
            if not tok:
                break

        details: List[Dict[str, Any]] = []
        for i in range(0, len(all_vids), 50):
            v_res = yt.videos().list(part="snippet,status,contentDetails", id=",".join(all_vids[i : i + 50])).execute()
            details.extend(v_res.get("items", []))

        eligible_longs: Dict[str, Dict[str, Any]] = {}
        scheduled_longs: Dict[str, str] = {}
        active_shorts: List[Dict[str, Any]] = []

        for v in details:
            vid = str(v.get("id") or "").strip()
            snip = v.get("snippet") or {}
            stat = v.get("status") or {}
            cdet = v.get("contentDetails") or {}
            vtitle = str(snip.get("title") or "").strip()
            vdesc = str(snip.get("description") or "").strip()
            priv = str(stat.get("privacyStatus") or "private")
            pub_at = str(stat.get("publishAt") or "").strip()
            dur_sec = _parse_iso8601_duration_sec(str(cdet.get("duration") or ""))

            # Skip retired pure-private videos (e.g. privated 'Untitled Video' or old CBSE archives)
            if priv == "private" and not pub_at:
                continue
            if vtitle.strip().lower() in ("untitled", "untitled video"):
                continue

            blob_low = f"{vtitle} {vdesc}".lower()
            is_sh = ("#shorts" in blob_low) or (vid in short_meta_by_vid) or (0 < dur_sec <= 62 and "#shorts" in vtitle.lower())
            if is_sh:
                active_shorts.append({
                    "video_id": vid,
                    "title": vtitle,
                    "description": vdesc,
                    "privacy": priv,
                    "publish_at": pub_at,
                })
            else:
                if priv in ("public", "unlisted") and dur_sec >= 65:
                    eligible_longs[vid] = {
                        "video_id": vid,
                        "title": vtitle,
                        "tokens": _tokenize_title_for_match(vtitle),
                        "privacy": priv,
                    }
                elif priv == "private" and pub_at:
                    scheduled_longs[vid] = vtitle

        ordered_longs = list(eligible_longs.values())
        for sh in active_shorts:
            svid = sh["video_id"]
            if only_short and svid != only_short:
                continue
            smeta = short_meta_by_vid.get(svid) or {}
            spid = smeta.get("project_id", "")
            if project_id and spid != project_id:
                continue

            target_long_id = ""
            match_source = ""

            # 1. Exact watch?v= URL inside the Short's description
            m_desc = _WATCH_URL_ID_RE.search(sh["description"])
            if m_desc:
                cand_id = m_desc.group(1)
                if cand_id in eligible_longs and cand_id != svid:
                    target_long_id = cand_id
                    match_source = "description_url"
                elif cand_id in scheduled_longs:
                    deferred_private_long.append({
                        "channel_title": live_ch_title,
                        "short_id": svid,
                        "short_title": sh["title"],
                        "scheduled_long_id": cand_id,
                        "scheduled_long_title": scheduled_longs[cand_id],
                    })
                    continue

            # 2. Exact project parent Long video from publish_manifest / DB
            if not target_long_id and smeta.get("long_id"):
                cand_id2 = smeta["long_id"]
                if cand_id2 in eligible_longs and cand_id2 != svid:
                    target_long_id = cand_id2
                    match_source = "project_parent"
                elif cand_id2 in scheduled_longs:
                    deferred_private_long.append({
                        "channel_title": live_ch_title,
                        "short_id": svid,
                        "short_title": sh["title"],
                        "scheduled_long_id": cand_id2,
                        "scheduled_long_title": scheduled_longs[cand_id2],
                    })
                    continue

            # 3. Standalone Short -> Best topic-keyword overlap (or newest public flagship Long video on same channel)
            if not target_long_id and ordered_longs:
                sh_tokens = _tokenize_title_for_match(f"{sh['title']} {sh['description'][:180]}")
                best_long = None
                best_score = 0
                for cand_l in ordered_longs:
                    ov = len(sh_tokens & cand_l["tokens"])
                    if ov > best_score:
                        best_score = ov
                        best_long = cand_l
                if best_long is not None and best_score >= 1:
                    target_long_id = best_long["video_id"]
                    match_source = f"topic_match({best_score})"
                else:
                    target_long_id = ordered_longs[0]["video_id"]
                    match_source = "channel_latest_long"

            if not target_long_id:
                continue

            target_long_title = eligible_longs[target_long_id]["title"]
            cached_done = str(database.get_setting(f"short_related_video_linked_{svid}") or "").strip()
            if not force and (cached_done == target_long_id or smeta.get("manifest_status") == "done"):
                already_linked.append({
                    "channel_title": live_ch_title,
                    "short_id": svid,
                    "short_title": sh["title"],
                    "related_video_id": target_long_id,
                    "related_video_title": target_long_title,
                })
                continue

            planned_jobs.append({
                "project_id": spid,
                "role": smeta.get("role") or "hook",
                "is_short": True,
                "video_id": svid,
                "short_title": sh["title"],
                "channel_id": cid,
                "channel_title": live_ch_title,
                "channel_handle": ch_handle,
                "languages": [],
                "link_related_video": True,
                "related_video_id": target_long_id,
                "related_video_title": target_long_title,
                "match_source": match_source,
            })

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "planned_count": len(planned_jobs),
            "already_linked_count": len(already_linked),
            "deferred_private_long_count": len(deferred_private_long),
            "planned": planned_jobs,
            "deferred_private_long": deferred_private_long,
        }

    if not planned_jobs:
        return {
            "ok": True,
            "linked_count": 0,
            "already_linked_count": len(already_linked),
            "deferred_private_long_count": len(deferred_private_long),
            "deferred_private_long": deferred_private_long,
            "message": "All eligible Shorts already have their YouTube Studio Related Video link attached!",
        }

    if not is_external_chrome_available() or not _UPLOADER_MJS.is_file():
        return {
            "ok": False,
            "error": "External Google Chrome or studio_dub_uploader.mjs is unavailable on this host.",
            "planned_count": len(planned_jobs),
        }

    node_bin = _resolve_node_binary()
    prof = str(profile_dir or _DEFAULT_CHROME_PROFILE)
    with tempfile.NamedTemporaryFile("w", suffix="_studio_link_shorts.json", delete=False, encoding="utf-8") as tf:
        json.dump({"force": bool(force), "videos": planned_jobs}, tf, ensure_ascii=False, indent=2)
        job_path = Path(tf.name)

    try:
        cmd = [
            node_bin,
            str(_UPLOADER_MJS),
            "--manifest",
            str(job_path),
            "--profile-dir",
            prof,
            "--port",
            str(int(cdp_port)),
            "--interactive-login-sec",
            str(max(0, int(interactive_login_sec))),
        ]
        if headless:
            cmd.append("--headless")
        if force:
            cmd.append("--force")

        proc = subprocess.run(
            cmd,
            cwd=str(_REPO_ROOT / "threejs_studio"),
            capture_output=True,
            text=True,
            timeout=max(120, len(planned_jobs) * 35),
        )
        stdout_txt = (proc.stdout or "").strip()
        stderr_txt = (proc.stderr or "").strip()
    finally:
        job_path.unlink(missing_ok=True)

    last_line = stdout_txt.splitlines()[-1].strip() if stdout_txt else ""
    try:
        parsed = json.loads(last_line) if last_line else {}
    except Exception:
        parsed = {"ok": False, "error": (stdout_txt or stderr_txt)[-500:]}

    if not parsed.get("ok"):
        return {
            "ok": False,
            "needs_login": bool(parsed.get("needs_login")),
            "error": str(parsed.get("error") or "studio_dub_uploader.mjs failed"),
        }

    job_by_vid = {j["video_id"]: j for j in planned_jobs}
    linked_done: List[Dict[str, Any]] = []
    deferred_now: List[Dict[str, Any]] = list(deferred_private_long)
    failed_items: List[Dict[str, Any]] = []

    for vr in parsed.get("videos") or []:
        svid = str(vr.get("video_id") or "")
        jmeta = job_by_vid.get(svid) or {}
        if vr.get("error"):
            failed_items.append({"short_id": svid, "error": vr["error"]})
            continue
        for it in vr.get("items") or []:
            if it.get("item") != "related_video":
                continue
            st_v = str(it.get("status") or "failed")
            note_v = str(it.get("note") or "")
            if jmeta.get("project_id"):
                try:
                    mark_studio_task(
                        jmeta["project_id"],
                        jmeta.get("role") or "hook",
                        "_video",
                        "related_video",
                        st_v,
                        note=note_v,
                        db=database,
                    )
                except Exception:
                    pass
            if st_v == "done":
                database.set_setting(f"short_related_video_linked_{svid}", str(jmeta.get("related_video_id") or ""))
                linked_done.append({
                    "channel_title": jmeta.get("channel_title", ""),
                    "short_id": svid,
                    "short_title": jmeta.get("short_title", ""),
                    "related_video_id": jmeta.get("related_video_id", ""),
                    "related_video_title": jmeta.get("related_video_title", ""),
                    "match_source": jmeta.get("match_source", ""),
                    "note": note_v,
                })
            elif st_v in ("pending_long_public", "unavailable"):
                deferred_now.append({
                    "channel_title": jmeta.get("channel_title", ""),
                    "short_id": svid,
                    "short_title": jmeta.get("short_title", ""),
                    "related_video_id": jmeta.get("related_video_id", ""),
                    "note": note_v,
                })
            else:
                failed_items.append({
                    "channel_title": jmeta.get("channel_title", ""),
                    "short_id": svid,
                    "short_title": jmeta.get("short_title", ""),
                    "related_video_id": jmeta.get("related_video_id", ""),
                    "note": note_v,
                })

    return {
        "ok": len(failed_items) == 0,
        "linked_count": len(linked_done),
        "already_linked_count": len(already_linked),
        "deferred_count": len(deferred_now),
        "failed_count": len(failed_items),
        "linked": linked_done,
        "deferred": deferred_now,
        "failed": failed_items,
        "message": (
            f"Linked clickable YouTube Studio Related Video pill on {len(linked_done)} Short(s)"
            + (f" ({len(already_linked)} already linked" + (f", {len(deferred_now)} deferred until scheduled Long goes public)" if deferred_now else ")") if (already_linked or deferred_now) else "")
            + (f"; {len(failed_items)} failed." if failed_items else ".")
        ),
    }

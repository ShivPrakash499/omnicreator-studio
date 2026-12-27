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

import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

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
    proc = subprocess.run(
        cmd,
        cwd=str(_REPO_ROOT / "threejs_studio"),
        capture_output=True,
        text=True,
        timeout=max(45, int(timeout_sec) + 30),
    )
    out_txt = (proc.stdout or "").strip().splitlines()
    last_line = out_txt[-1].strip() if out_txt else ""
    try:
        return json.loads(last_line)
    except Exception:
        return {
            "ok": proc.returncode == 0,
            "error": (proc.stderr or last_line or "Chrome login exited unexpectedly")[-400:],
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
    allowed_items = {it.strip() for it in (items_filter or ("audio", "subtitle", "thumbnail")) if it and it.strip()}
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
                pending_sub_langs = [
                    lc
                    for lc, t in st_tasks.items()
                    if not t.get("is_primary")
                    and (force or t.get("subtitle") in ("pending", "failed"))
                    and _resolve_abs_file(t.get("srt_path")) is not None
                ]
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

            # Collect remaining pending browser tasks for this video
            lang_jobs: List[Dict[str, Any]] = []
            for lc, t in st_tasks.items():
                if t.get("is_primary"):
                    # Ensure legacy manifests that marked primary subtitle "pending" are upgraded cleanly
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
                    "thumbnail" in allowed_items
                    and (force or t.get("thumbnail") in ("pending", "failed"))
                    and th_abs is not None
                )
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

            if lang_jobs:
                video_jobs.append(
                    {
                        "project_id": pid,
                        "role": role,
                        "is_short": bool(v_entry.get("is_short")),
                        "video_id": vid,
                        "channel_id": ch_id,
                        "channel_title": ch_title,
                        "channel_handle": ch_handle,
                        "languages": lang_jobs,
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
        int(lj["upload_audio"]) + int(lj["upload_subtitle"]) + int(lj["upload_thumbnail"])
        for vj in video_jobs
        for lj in vj["languages"]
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
            elif st_val == "unavailable":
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
            + (f", {unavail_cnt} unavailable on format/channel" if unavail_cnt else "")
            + (f", {fail_cnt} failed" if fail_cnt else "")
            + "."
            + err_suffix
        ),
    }

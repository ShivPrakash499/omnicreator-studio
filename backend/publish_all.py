"""
OMNI STUDIO — One-Command "Publish All" (`backend/publish_all.py`)
=================================================================
`publish all` = find every rendered-but-unpublished project (local SQLite + Google Cloud backup),
pick the channel's region-optimal "publish later" slots, upload the long video + every Short to the
designated channel & playlist, push localized titles/descriptions, and write a per-project
`publish/publish_manifest.json` listing the YouTube Studio browser tasks that the YouTube Data API
cannot do (per-language dubbed audio tracks, per-language thumbnails) plus per-language subtitles.

YouTube Data API quota (default 10,000 units/day per Google Cloud project):
  - videos.insert = 1,600 units -> a long video + 3 Shorts = 6,400 units
  - videos.update (localized titles) / thumbnails.set / playlistItems.insert = 50 units each
  - captions.insert = 400 units -> 13 languages x 4 videos would cost 20,800 units, so subtitles are
    uploaded in YouTube Studio by the Antigravity browser step by default (`api_captions=False`).
On `quotaExceeded` the run stops cleanly; remaining projects stay queued for the next run.
"""

from __future__ import annotations

import datetime
import json
import logging
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from backend.config import OmniStudioConfig
from backend.global_localization import (
    SHORT_ROLE_HOOK,
    SHORT_ROLE_MAIN,
    localization_status,
    resolve_channel_localization_plan,
    run_channel_global_localization,
)
from backend.multilang_dubbing import GLOBAL_DUB_LANGUAGES, infer_youtube_default_language, load_project_dub_manifest
from backend.schemas import Agent1Output, Agent3Output
from storage.db import OmniDatabase, get_db

logger = logging.getLogger("omni_studio.publish_all")

PUBLISHABLE_STATUSES = {"step3_rendered"}
STUDIO_ITEMS = ("audio", "subtitle", "thumbnail")
QUOTA_MARKERS = ("quotaexceeded", "uploadlimitexceeded", "dailylimitexceeded", "quota")

# Exact language names shown in YouTube Studio's (English UI) language picker
STUDIO_LANGUAGE_NAMES: Dict[str, str] = {
    "en-US": "English (United States)",
    "de-DE": "German",
    "fr-FR": "French",
    "es-ES": "Spanish (Spain)",
    "it-IT": "Italian",
    "pt-PT": "Portuguese (Portugal)",
    "es-MX": "Spanish (Latin America)",
    "pt-BR": "Portuguese (Brazil)",
    "hi-IN": "Hindi",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
    "bn-IN": "Bengali",
    "mr-IN": "Marathi",
    "kn-IN": "Kannada",
}


def _is_quota_error(exc: BaseException) -> bool:
    low = str(exc).lower()
    return any(m in low for m in QUOTA_MARKERS)


def _publish_manifest_path(project_dir: Path) -> Path:
    return Path(project_dir) / "publish" / "publish_manifest.json"


def load_publish_manifest(project_dir: Path) -> Dict[str, Any]:
    p = _publish_manifest_path(project_dir)
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"videos": []}


def save_publish_manifest(project_dir: Path, manifest: Dict[str, Any]) -> Path:
    p = _publish_manifest_path(project_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    manifest["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    p.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


# ==============================================================================
# 1. DISCOVERY (LOCAL + CLOUD)
# ==============================================================================
def _channel_matches(rec: Dict[str, Any], query: str) -> bool:
    q = (query or "").strip().lower()
    if not q or q in ("all", "*"):
        return True
    return q == str(rec.get("target_channel_id") or "").lower() or q in str(rec.get("target_channel_title") or "").lower()


def discover_publishable_projects(
    db: Optional[OmniDatabase] = None,
    *,
    channel_query: str = "",
    project_ids: Optional[Sequence[str]] = None,
    include_cloud: bool = True,
) -> Dict[str, List[Dict[str, Any]]]:
    """Returns `{"ready": [...], "skipped": [...]}` for every rendered, unpublished project."""
    database = db or get_db()
    cloud_restored = 0
    if include_cloud:
        try:
            from storage.cloud_sync import is_cloud_sync_enabled, restore_projects_from_gcs_once

            if is_cloud_sync_enabled():
                cloud_restored = restore_projects_from_gcs_once(database, force=True)
        except Exception as exc:
            logger.info("Cloud project discovery skipped: %s", exc)

    wanted = {p.strip() for p in (project_ids or []) if p and p.strip()}
    ready: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    # Oldest renders publish first (FIFO), so channel queues go out in the order they were made
    for row in sorted(database.list_projects(limit=2000), key=lambda r: (str(r.get("created_at") or ""), str(r["id"]))):
        pid = str(row["id"])
        if wanted and pid not in wanted:
            continue
        if not wanted and str(row.get("status") or "") not in PUBLISHABLE_STATUSES:
            continue
        if not _channel_matches(row, channel_query):
            continue
        rec = database.get_project(pid) or {}
        a3d = rec.get("agent3_data") or {}
        item = {
            "project_id": pid,
            "topic": rec.get("topic") or "",
            "channel_id": str(rec.get("target_channel_id") or ""),
            "channel_title": str(rec.get("target_channel_title") or ""),
            "video_format": rec.get("video_format") or "long_and_short",
        }
        if not item["channel_id"]:
            skipped.append({**item, "reason": "No target YouTube channel assigned"})
            continue
        if not rec.get("agent1_data") or not a3d:
            skipped.append({**item, "reason": "Render outputs missing (Agent 1/3)"})
            continue
        try:
            from storage.cloud_sync import ensure_project_renders_local

            ensure_project_renders_local(pid, a3d)
        except Exception:
            pass
        main_video = a3d.get("video_16x9_path") if item["video_format"] != "short_only" else a3d.get("video_9x16_shorts_path")
        if not (main_video and Path(str(main_video)).is_file()):
            skipped.append({**item, "reason": "Rendered video file not found locally or in cloud backup"})
            continue
        prior = [r for r in database.get_publish_records(pid, limit=50) if r.get("video_id")]
        if prior and not wanted:
            skipped.append({**item, "reason": f"Already has {len(prior)} YouTube upload(s)"})
            continue
        item["project_dir"] = str(a3d.get("project_dir") or "")
        ready.append(item)
    return {"ready": ready, "skipped": skipped, "cloud_restored": cloud_restored}


# ==============================================================================
# 2. REGION-OPTIMAL "PUBLISH LATER" SCHEDULE (STAGGERED PER CHANNEL)
# ==============================================================================
def _latest_future_schedule_for_channel(db: OmniDatabase, channel_id: str, now_utc: datetime.datetime) -> Optional[datetime.datetime]:
    latest: Optional[datetime.datetime] = None
    for row in db.list_projects(limit=2000):
        if str(row.get("target_channel_id") or "") != channel_id:
            continue
        for pr in db.get_publish_records(str(row["id"]), limit=20):
            raw = str(pr.get("scheduled_publish_at") or "").strip()
            if not raw:
                continue
            try:
                ts = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                continue
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=datetime.timezone.utc)
            if ts > now_utc and (latest is None or ts > latest):
                latest = ts
    return latest


def _fmt_slot_label(utc_iso: str, region: str) -> str:
    from backend.channel_calendar import IST_TZ, US_EASTERN_TZ

    ts = datetime.datetime.fromisoformat(utc_iso.replace("Z", "+00:00"))
    tz = US_EASTERN_TZ if region == "US" else IST_TZ
    loc = ts.astimezone(tz)
    lbl = loc.strftime("%a %d %b %I:%M %p").replace(" 0", " ") + f" {loc.tzname() or ''}".rstrip()
    if region == "US":
        lbl += f" ({ts.astimezone(IST_TZ).strftime('%d %b %H:%M')} IST)"
    return lbl


def plan_publish_schedule(
    candidates: Sequence[Dict[str, Any]],
    *,
    db: Optional[OmniDatabase] = None,
    now_utc: Optional[datetime.datetime] = None,
) -> Dict[str, Dict[str, Any]]:
    """One long video per channel per day at the channel's region peak; Shorts on the following peak slots."""
    from backend.channel_calendar import get_recommended_publish_schedule

    database = db or get_db()
    ref = now_utc or datetime.datetime.now(datetime.timezone.utc)
    per_channel_idx: Dict[str, int] = {}
    per_channel_base: Dict[str, datetime.datetime] = {}
    out: Dict[str, Dict[str, Any]] = {}
    for c in candidates:
        ch = c["channel_id"]
        if ch not in per_channel_base:
            latest = _latest_future_schedule_for_channel(database, ch, ref)
            per_channel_base[ch] = max(ref, latest + datetime.timedelta(hours=20)) if latest else ref
        k = per_channel_idx.get(ch, 0)
        per_channel_idx[ch] = k + 1
        base = per_channel_base[ch] + datetime.timedelta(days=k)
        rec = database.get_project(c["project_id"]) or {}
        a1d = rec.get("agent1_data") or {}
        a3d = rec.get("agent3_data") or {}
        common = {
            "channel_id": ch,
            "channel_title": c.get("channel_title", ""),
            "language_tone": a1d.get("language_tone", ""),
            "niche": a1d.get("niche", ""),
            "now_utc": base,
        }
        long_slot = get_recommended_publish_schedule(
            common["channel_id"], common["channel_title"], language_tone=common["language_tone"],
            niche=common["niche"], is_short=False, now_utc=base,
        )
        shorts_roles: List[str] = []
        if c.get("video_format") == "short_only":
            shorts_roles.append(SHORT_ROLE_MAIN)
        else:
            shorts_roles.append(SHORT_ROLE_HOOK)
            for kk, es in enumerate(a3d.get("extra_shorts") or [], start=1):
                if es.get("path") and Path(str(es["path"])).is_file():
                    shorts_roles.append(str(es.get("short_role") or f"detail_{kk}"))
        slots: Dict[str, str] = {}
        labels: Dict[str, str] = {}
        shorts_anchor = base
        if c.get("video_format") != "short_only":
            slots["long"] = long_slot["utc_iso"]
            labels["long"] = _fmt_slot_label(long_slot["utc_iso"], long_slot["region"])
            # Shorts always follow THEIR long video (Hook +2h/+90m, Detail Shorts on the next peak days)
            shorts_anchor = datetime.datetime.fromisoformat(long_slot["utc_iso"].replace("Z", "+00:00")) - datetime.timedelta(minutes=1)
        for si, role in enumerate(shorts_roles):
            s_slot = get_recommended_publish_schedule(
                common["channel_id"], common["channel_title"], language_tone=common["language_tone"],
                niche=common["niche"], is_short=True, short_slot_index=si, now_utc=shorts_anchor, min_lead_minutes=10,
            )
            slots[role] = s_slot["utc_iso"]
            labels[role] = _fmt_slot_label(s_slot["utc_iso"], s_slot["region"])
        out[c["project_id"]] = {"region": long_slot["region"], "slots_utc": slots, "labels": labels}
    return out


# ==============================================================================
# 3. UPLOAD ONE PROJECT (LONG + ALL SHORTS) + LOCALIZED METADATA
# ==============================================================================
def _resolve_playlist_id(rec: Dict[str, Any], channel_id: str, cfg: OmniStudioConfig, db: OmniDatabase) -> Optional[str]:
    from backend.agent4_youtube_publisher import list_user_youtube_playlists

    pl_id = str(rec.get("target_playlist_id") or "") or None
    if pl_id == "NONE":
        return None
    if not pl_id and rec.get("target_playlist_title"):
        try:
            for pl in list_user_youtube_playlists(cfg, db, channel_id=channel_id):
                if str(pl.get("title") or "").strip().lower() == str(rec["target_playlist_title"]).strip().lower():
                    return str(pl.get("id") or "") or None
        except Exception:
            pass
    return pl_id


def _build_studio_tasks(dub_man: Dict[str, Any], role: str, plan: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    langs = dub_man.get("languages") or {}
    shorts = dub_man.get("shorts") or {}
    tasks: Dict[str, Dict[str, Any]] = {}
    for code in plan.get("targets") or []:
        ent = langs.get(code) or {}
        meta = GLOBAL_DUB_LANGUAGES.get(code, {})
        if role == "long":
            audio_p, srt_p, thumb_p = ent.get("m4a_path"), ent.get("srt_path"), ent.get("thumbnail_path")
        else:
            r_ent = (shorts.get(role) or {}).get(code) or {}
            audio_p, srt_p, thumb_p = r_ent.get("m4a_path"), r_ent.get("srt_path"), ent.get("short_thumbnail_path")
        t = {
            "youtube_code": meta.get("youtube_code", code),
            "language_name": meta.get("native_name", code),
            "studio_language": STUDIO_LANGUAGE_NAMES.get(code, meta.get("native_name", code)),
            "label": meta.get("label", code),
            "audio_path": str(audio_p or ""),
            "srt_path": str(srt_p or ""),
            "thumb_path": str(thumb_p or ""),
        }
        for item, key in (("audio", "audio_path"), ("subtitle", "srt_path"), ("thumbnail", "thumb_path")):
            t[item] = "pending" if (t[key] and Path(t[key]).is_file()) else "missing"
        tasks[code] = t
    primary = plan.get("primary_code") or ""
    prim_caps = dub_man.get("primary_captions") or {}
    prim_srt = prim_caps.get("long" if role == "long" else role, "")
    if primary:
        meta = GLOBAL_DUB_LANGUAGES.get(primary, {})
        tasks[primary] = {
            "youtube_code": meta.get("youtube_code", "en"),
            "language_name": meta.get("native_name", primary),
            "studio_language": STUDIO_LANGUAGE_NAMES.get(primary, meta.get("native_name", primary)),
            "label": f"{meta.get('label', primary)} (original)",
            "audio_path": "",
            "srt_path": str(prim_srt or ""),
            "thumb_path": "",
            "audio": "n/a",
            "subtitle": "pending" if (prim_srt and Path(str(prim_srt)).is_file()) else "missing",
            "thumbnail": "n/a",
            "is_primary": True,
        }
    return tasks


def _localization_payload(dub_man: Dict[str, Any], role: str, plan: Dict[str, Any], *, with_captions: bool) -> Dict[str, Any]:
    langs = dub_man.get("languages") or {}
    shorts = dub_man.get("shorts") or {}
    out: Dict[str, Dict[str, Any]] = {}
    for code in plan.get("targets") or []:
        ent = langs.get(code) or {}
        if not ent:
            continue
        if role == "long":
            title, desc, srt = ent.get("title", ""), ent.get("description", ""), ent.get("srt_path", "")
        else:
            base_t = str(ent.get("title") or "").strip()
            title = (base_t[:90] + " #Shorts").strip() if base_t and "#shorts" not in base_t.lower() else base_t
            desc = str(ent.get("short_hook") or ent.get("description") or "")[:4800]
            srt = ((shorts.get(role) or {}).get(code) or {}).get("srt_path", "")
        out[code] = {
            "youtube_code": ent.get("youtube_code") or GLOBAL_DUB_LANGUAGES.get(code, {}).get("youtube_code", code),
            "native_name": ent.get("native_name", code),
            "title": str(title or "")[:100],
            "description": str(desc or "")[:5000],
            "srt_path": srt if with_captions else "",
        }
    if with_captions:
        prim = plan.get("primary_code") or ""
        prim_srt = (dub_man.get("primary_captions") or {}).get("long" if role == "long" else role, "")
        if prim and prim_srt:
            out[f"_primary_{prim}"] = {
                "youtube_code": plan.get("primary_youtube_code", "en"),
                "native_name": GLOBAL_DUB_LANGUAGES.get(prim, {}).get("native_name", prim),
                "title": "",
                "srt_path": prim_srt,
            }
    return {"languages": out}


def publish_project_everywhere(
    project_id: str,
    schedule: Dict[str, Any],
    *,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    api_captions: bool = False,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Uploads long + every Short with scheduled publish times, playlists, thumbnails & localized titles."""
    from backend.agent4_youtube_publisher import (
        push_youtube_localizations_and_captions,
        resolve_guaranteed_short_title,
        run_agent4_youtube_publish,
    )

    cfg = config or OmniStudioConfig()
    database = db or get_db()
    rec = database.get_project(project_id) or {}
    a1 = Agent1Output.model_validate(rec["agent1_data"])
    a3 = Agent3Output.model_validate(rec["agent3_data"])
    ch_id = str(rec.get("target_channel_id") or "")
    pl_id = _resolve_playlist_id(rec, ch_id, cfg, database)
    yt_lang = infer_youtube_default_language(a1.language_tone)
    plan = resolve_channel_localization_plan(ch_id, str(rec.get("target_channel_title") or ""), language_tone=a1.language_tone, niche=a1.niche)
    proj_dir = Path(a3.project_dir)
    dub_man = load_project_dub_manifest(proj_dir)
    pub_man = load_publish_manifest(proj_dir)
    pub_man.update({
        "project_id": project_id,
        "channel_id": ch_id,
        "channel_title": rec.get("target_channel_title") or "",
        "playlist_id": pl_id or "",
        "plan": plan,
    })
    done_roles = {v.get("role"): v for v in pub_man.get("videos") or [] if v.get("video_id")}
    videos: List[Dict[str, Any]] = list(done_roles.values())
    slots = schedule.get("slots_utc") or {}

    def _say(msg: str) -> None:
        logger.info("[PublishAll %s] %s", project_id[:10], msg)
        if progress_cb:
            try:
                progress_cb(msg)
            except Exception:
                pass

    def _after_upload(role: str, out: Any, is_short: bool) -> Dict[str, Any]:
        entry = {
            "role": role,
            "is_short": is_short,
            "video_id": out.video_id,
            "watch_url": out.watch_url,
            "studio_url": out.studio_url,
            "studio_languages_url": f"https://studio.youtube.com/video/{out.video_id}/translations",
            "studio_editor_url": f"https://studio.youtube.com/video/{out.video_id}/editor",
            "scheduled_at_utc": slots.get(role, ""),
            "studio_tasks": _build_studio_tasks(dub_man, role, plan),
        }
        if not is_short:
            entry["end_screen_tasks"] = {"end_screen": "pending", "i_card": "pending"}
        try:
            loc = push_youtube_localizations_and_captions(
                out.video_id,
                _localization_payload(dub_man, role, plan, with_captions=api_captions),
                default_language=yt_lang,
                channel_id=ch_id,
                config=cfg,
                db=database,
            )
            entry["api"] = {k: loc.get(k) for k in ("localizations_pushed", "captions_uploaded", "captions_need_reauth", "message")}
            for yc in loc.get("captions_uploaded") or []:
                for t in entry["studio_tasks"].values():
                    if t.get("youtube_code") == yc:
                        t["subtitle"] = "done_api"
        except Exception as exc:
            entry["api"] = {"error": str(exc)[:300]}
        videos.append(entry)
        pub_man["videos"] = videos
        save_publish_manifest(proj_dir, pub_man)
        return entry

    long_url = (done_roles.get("long") or {}).get("watch_url", "")
    try:
        if a3.video_format != "short_only" and "long" not in done_roles and a3.video_16x9_path and Path(a3.video_16x9_path).is_file():
            _say(f"Uploading long video (scheduled {schedule.get('labels', {}).get('long', '')})...")
            out_l = run_agent4_youtube_publish(
                project_id,
                video_path=Path(a3.video_16x9_path),
                thumbnail_path=Path(a3.thumbnail_16x9_path) if a3.thumbnail_16x9_path and Path(a3.thumbnail_16x9_path).is_file() else None,
                title=a1.selected_title or a1.topic,
                description=a1.seo_description or a1.topic,
                exact_chapters_text=a3.exact_chapters_text or "",
                tags=list(a1.tags or []),
                privacy_status="private",
                scheduled_publish_at_iso=slots.get("long") or None,
                playlist_id=pl_id,
                channel_id=ch_id,
                is_short=False,
                default_language=yt_lang,
                config=cfg,
                db=database,
            )
            long_url = out_l.watch_url
            _after_upload("long", out_l, False)
            database.update_project_stage(project_id, youtube_video_id=out_l.video_id, youtube_url=out_l.watch_url)

        short_jobs: List[Dict[str, Any]] = []
        t9 = Path(a3.thumbnail_9x16_path) if a3.thumbnail_9x16_path and Path(a3.thumbnail_9x16_path).is_file() else None
        if a3.video_9x16_shorts_path and Path(a3.video_9x16_shorts_path).is_file():
            role = SHORT_ROLE_MAIN if a3.video_format == "short_only" else SHORT_ROLE_HOOK
            short_jobs.append({
                "role": role,
                "path": Path(a3.video_9x16_shorts_path),
                "title": resolve_guaranteed_short_title(a1.selected_title or "", fallback_title=a1.topic, topic=a1.topic),
                "description": a1.short_hook_script or a1.seo_description[:400],
            })
        for kk, es in enumerate(a3.extra_shorts or [], start=1):
            if es.get("path") and Path(str(es["path"])).is_file():
                short_jobs.append({
                    "role": str(es.get("short_role") or f"detail_{kk}"),
                    "path": Path(str(es["path"])),
                    "title": resolve_guaranteed_short_title(
                        str(es.get("clean_title") or es.get("title") or ""), fallback_title=a1.selected_title or a1.topic, topic=a1.topic,
                    ),
                    "description": str(es.get("hook_reason") or a1.short_hook_script or "")[:900],
                })
        for sj in short_jobs:
            if sj["role"] in done_roles:
                continue
            _say(f"Uploading Short '{sj['role']}' (scheduled {schedule.get('labels', {}).get(sj['role'], '')})...")
            out_s = run_agent4_youtube_publish(
                project_id,
                video_path=sj["path"],
                thumbnail_path=t9,
                title=sj["title"],
                description=sj["description"],
                exact_chapters_text="",
                tags=list(a1.tags or []),
                privacy_status="private",
                scheduled_publish_at_iso=slots.get(sj["role"]) or None,
                playlist_id=pl_id,
                channel_id=ch_id,
                is_short=True,
                linked_long_video_url=long_url or None,
                default_language=yt_lang,
                config=cfg,
                db=database,
            )
            _after_upload(sj["role"], out_s, True)
    except Exception as exc:
        pub_man["videos"] = videos
        pub_man["last_error"] = str(exc)[:500]
        save_publish_manifest(proj_dir, pub_man)
        if _is_quota_error(exc):
            raise
        return {"ok": False, "project_id": project_id, "error": str(exc)[:500], "videos": videos}

    database.update_project_stage(project_id, status="Published", current_step=4)
    pub_man.pop("last_error", None)
    save_publish_manifest(proj_dir, pub_man)
    return {"ok": True, "project_id": project_id, "videos": videos}


# ==============================================================================
# 4. PUBLISH ALL ORCHESTRATOR
# ==============================================================================
def publish_all_rendered(
    *,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    channel_query: str = "",
    project_ids: Optional[Sequence[str]] = None,
    dry_run: bool = False,
    ensure_localized: bool = True,
    api_captions: bool = False,
    max_projects: int = 0,
    include_cloud: bool = True,
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    found = discover_publishable_projects(database, channel_query=channel_query, project_ids=project_ids, include_cloud=include_cloud)
    ready = found["ready"][: max_projects] if max_projects and max_projects > 0 else found["ready"]
    schedule = plan_publish_schedule(ready, db=database)

    plan_rows: List[Dict[str, Any]] = []
    for c in ready:
        rec = database.get_project(c["project_id"]) or {}
        a1d = rec.get("agent1_data") or {}
        plan = resolve_channel_localization_plan(c["channel_id"], c["channel_title"], language_tone=a1d.get("language_tone", ""), niche=a1d.get("niche", ""))
        loc = localization_status(Path(c.get("project_dir") or ""), plan["targets"])
        plan_rows.append({**c, "schedule": schedule.get(c["project_id"], {}), "localization": loc, "targets": plan["targets"]})

    result: Dict[str, Any] = {
        "ok": True,
        "dry_run": dry_run,
        "cloud_restored": found.get("cloud_restored", 0),
        "planned": plan_rows,
        "skipped": found["skipped"],
        "published": [],
        "failed": [],
        "stopped_for_quota": False,
    }
    if dry_run:
        return result

    for row in plan_rows:
        pid = row["project_id"]
        try:
            if ensure_localized and not row["localization"].get("complete"):
                if progress_cb:
                    progress_cb(f"{row['topic'][:40]}: generating missing regional pack...")
                run_channel_global_localization(pid, config=cfg, db=database)
            res = publish_project_everywhere(pid, row["schedule"], config=cfg, db=database, api_captions=api_captions, progress_cb=progress_cb)
            (result["published"] if res.get("ok") else result["failed"]).append(res)
        except Exception as exc:
            if _is_quota_error(exc):
                result["stopped_for_quota"] = True
                result["failed"].append({"project_id": pid, "error": f"YouTube API quota reached: {exc}"[:400]})
                break
            result["failed"].append({"project_id": pid, "error": str(exc)[:400]})
    result["studio_pending"] = list_pending_studio_tasks(database)
    result["endscreen_plans"] = list_endscreen_plans(database, channel_query=channel_query)
    result["ok"] = not result["failed"]
    return result


# ==============================================================================
# 5. YOUTUBE STUDIO BROWSER TASKS (AUDIO / SUBTITLES / THUMBNAILS PER LANGUAGE)
# ==============================================================================
def _iter_publish_manifests(db: OmniDatabase, project_id: str = ""):
    for row in db.list_projects(limit=2000):
        pid = str(row["id"])
        if project_id and pid != project_id:
            continue
        rec = db.get_project(pid) or {}
        pdir = str((rec.get("agent3_data") or {}).get("project_dir") or "")
        if not pdir:
            continue
        man = load_publish_manifest(Path(pdir))
        if man.get("videos"):
            yield pid, Path(pdir), man


def list_pending_studio_tasks(db: Optional[OmniDatabase] = None, *, project_id: str = "") -> List[Dict[str, Any]]:
    database = db or get_db()
    out: List[Dict[str, Any]] = []
    for pid, _pdir, man in _iter_publish_manifests(database, project_id):
        for v in man.get("videos") or []:
            pending = {
                code: [it for it in STUDIO_ITEMS if t.get(it) in ("pending", "failed")]
                for code, t in (v.get("studio_tasks") or {}).items()
            }
            pending = {k: v_ for k, v_ in pending.items() if v_}
            if pending:
                out.append({
                    "project_id": pid,
                    "channel_id": man.get("channel_id", ""),
                    "channel_title": man.get("channel_title", ""),
                    "role": v.get("role"),
                    "is_short": bool(v.get("is_short")),
                    "video_id": v.get("video_id"),
                    "studio_languages_url": v.get("studio_languages_url"),
                    "pending": pending,
                })
    return out


def stage_studio_uploads(project_id: str, role: str, dest_dir: Path, *, db: Optional[OmniDatabase] = None) -> Dict[str, Any]:
    """Copies one video's pending per-language files into `dest_dir` with single-segment unique names."""
    database = db or get_db()
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    for pid, _pdir, man in _iter_publish_manifests(database, project_id):
        for v in man.get("videos") or []:
            if v.get("role") != role:
                continue
            vid = str(v.get("video_id") or "video")
            files: List[Dict[str, str]] = []
            for code, t in (v.get("studio_tasks") or {}).items():
                for item, key, ext in (("audio", "audio_path", ".m4a"), ("subtitle", "srt_path", ".srt"), ("thumbnail", "thumb_path", ".jpg")):
                    if t.get(item) not in ("pending", "failed"):
                        continue
                    src = Path(str(t.get(key) or ""))
                    if not src.is_file():
                        continue
                    fname = f"{vid}_{code}_{item}{src.suffix or ext}"
                    shutil.copy2(src, dest / fname)
                    files.append({
                        "lang_code": code,
                        "studio_language": t.get("studio_language") or STUDIO_LANGUAGE_NAMES.get(code, code),
                        "is_original_language": bool(t.get("is_primary")),
                        "item": item,
                        "filename": fname,
                    })
            return {
                "project_id": pid,
                "role": role,
                "video_id": vid,
                "is_short": bool(v.get("is_short")),
                "studio_languages_url": v.get("studio_languages_url"),
                "files": files,
            }
    raise ValueError(f"No published video with role '{role}' found for project {project_id}")


def mark_studio_task(
    project_id: str,
    role: str,
    lang_code: str,
    item: str,
    status: str,
    *,
    note: str = "",
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """Records the browser outcome: status in {done, failed, unavailable, pending}."""
    if item in ("end_screen", "i_card"):
        return mark_endscreen_task(project_id, role, item, status, note=note, db=db)
    if item not in STUDIO_ITEMS:
        raise ValueError(f"item must be one of {STUDIO_ITEMS} or ('end_screen', 'i_card')")
    database = db or get_db()
    for pid, pdir, man in _iter_publish_manifests(database, project_id):
        for v in man.get("videos") or []:
            if v.get("role") != role:
                continue
            codes = list((v.get("studio_tasks") or {}).keys()) if lang_code in ("all", "*") else [lang_code]
            for code in codes:
                t = (v.get("studio_tasks") or {}).get(code)
                if t is None or t.get(item) in ("n/a", "missing"):
                    continue
                t[item] = status
                if note:
                    t[f"{item}_note"] = note[:300]
            save_publish_manifest(pdir, man)
            return {"ok": True, "project_id": pid, "role": role, "lang": lang_code, "item": item, "status": status}
    raise ValueError(f"No published video with role '{role}' found for project {project_id}")


# ==============================================================================
# 6. YOUTUBE STUDIO END SCREEN & `i`-BUTTON CARD PLANNER
# ==============================================================================
def _fmt_mmss(sec: float) -> str:
    s = max(0, int(round(float(sec or 0.0))))
    return f"{s // 60:02d}:{s % 60:02d}"


def _collect_published_long_videos(database: OmniDatabase) -> List[Dict[str, Any]]:
    """Collects every uploaded long-form video from SQLite + publish_manifest.json."""
    out: List[Dict[str, Any]] = []
    seen_pids: set = set()
    for row in database.list_projects(limit=2000):
        pid = str(row["id"])
        rec = database.get_project(pid) or {}
        a1d = rec.get("agent1_data") or {}
        a3d = rec.get("agent3_data") or {}
        if str(a1d.get("video_format") or a3d.get("video_format") or "long_and_short") == "short_only":
            continue
        pdir_str = str(a3d.get("project_dir") or "")
        pdir = Path(pdir_str) if pdir_str else None
        man = load_publish_manifest(pdir) if pdir else {}
        long_entry = next((v for v in (man.get("videos") or []) if v.get("role") == "long" and v.get("video_id")), None)
        vid = str((long_entry or {}).get("video_id") or rec.get("youtube_video_id") or "").strip()
        if not vid or pid in seen_pids:
            continue
        seen_pids.add(pid)
        total_dur = float(a3d.get("final_duration_sec") or a3d.get("total_actual_duration_sec") or a3d.get("total_duration_sec") or 0.0)
        cue_sec = a3d.get("i_card_cue_sec")
        if cue_sec is None and total_dur > 45.0:
            cue_sec = round(total_dur * 0.48, 1)
        elif cue_sec is None:
            cue_sec = 0.0
        out.append({
            "project_id": pid,
            "channel_id": str(rec.get("target_channel_id") or man.get("channel_id") or ""),
            "channel_title": str(rec.get("target_channel_title") or man.get("channel_title") or ""),
            "playlist_id": str(rec.get("target_playlist_id") or man.get("playlist_id") or ""),
            "series_id": str(a1d.get("series_id") or ""),
            "title": str(a1d.get("selected_title") or rec.get("topic") or ""),
            "video_id": vid,
            "watch_url": f"https://www.youtube.com/watch?v={vid}",
            "studio_editor_url": f"https://studio.youtube.com/video/{vid}/editor",
            "studio_edit_url": f"https://studio.youtube.com/video/{vid}/edit",
            "total_duration_sec": round(total_dur, 1),
            "i_card_cue_sec": round(float(cue_sec), 1),
            "i_card_cue_label": str(a3d.get("i_card_cue_label") or ""),
            "updated_at": str(rec.get("updated_at") or ""),
            "project_dir": pdir_str,
            "end_screen_tasks": dict((long_entry or {}).get("end_screen_tasks") or {"end_screen": "pending", "i_card": "pending"}),
        })
    return out


def _pick_related_long_videos(target: Dict[str, Any], pool: List[Dict[str, Any]], *, limit: int = 2) -> List[Dict[str, str]]:
    """Selects up to `limit` best same-channel companion videos (series/playlist match first, then newest)."""
    ch_id = (target.get("channel_id") or "").strip().lower()
    ch_title = (target.get("channel_title") or "").strip().lower()
    pl_id = (target.get("playlist_id") or "").strip()
    ser_id = (target.get("series_id") or "").strip()

    def _same_channel(cand: Dict[str, Any]) -> bool:
        if cand["video_id"] == target["video_id"]:
            return False
        if ch_id and (cand.get("channel_id") or "").strip().lower() == ch_id:
            return True
        if ch_title and (cand.get("channel_title") or "").strip().lower() == ch_title:
            return True
        return False

    cands = [c for c in pool if _same_channel(c)]

    def _score(c: Dict[str, Any]) -> tuple:
        same_ser = 1 if (ser_id and c.get("series_id") == ser_id) else 0
        same_pl = 1 if (pl_id and c.get("playlist_id") == pl_id) else 0
        return (same_ser, same_pl, c.get("updated_at") or "")

    cands.sort(key=_score, reverse=True)
    return [
        {
            "project_id": c["project_id"],
            "video_id": c["video_id"],
            "title": c["title"],
            "watch_url": c["watch_url"],
            "reason": "same_series" if (ser_id and c.get("series_id") == ser_id) else ("same_playlist" if (pl_id and c.get("playlist_id") == pl_id) else "same_channel"),
        }
        for c in cands[:limit]
    ]


def build_video_endscreen_and_card_plan(
    project_id: str,
    *,
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """Builds the exact YouTube Studio End Screen & `i`-button Card configuration plan for one uploaded long video."""
    database = db or get_db()
    pool = _collect_published_long_videos(database)
    target = next((v for v in pool if v["project_id"] == project_id), None)
    if target is None:
        raise ValueError(f"No uploaded long-form video found for project {project_id}")
    related = _pick_related_long_videos(target, pool, limit=2)
    dur = float(target["total_duration_sec"] or 0.0)
    es_start = max(0.0, round(dur - 18.0, 1)) if dur > 25.0 else 0.0
    es_end = round(dur, 1) if dur > 0.0 else 0.0
    i_card_target = related[0] if related else None
    return {
        "project_id": target["project_id"],
        "channel_title": target["channel_title"],
        "title": target["title"],
        "video_id": target["video_id"],
        "watch_url": target["watch_url"],
        "studio_editor_url": target["studio_editor_url"],
        "studio_edit_url": target["studio_edit_url"],
        "total_duration_sec": dur,
        "end_screen": {
            "window_start_sec": es_start,
            "window_end_sec": es_end,
            "window_mmss": f"{_fmt_mmss(es_start)} - {_fmt_mmss(es_end)}" if es_end > 0 else "last 18s",
            "elements": [
                {"type": "specific_video", "target": related[0]} if related else {"type": "best_for_viewer"},
                {"type": "best_for_viewer" if len(related) < 2 else "specific_video", "target": related[1] if len(related) >= 2 else None},
                {"type": "subscribe"},
            ],
            "status": target["end_screen_tasks"].get("end_screen", "pending"),
        },
        "i_card": {
            "cue_sec": target["i_card_cue_sec"],
            "cue_mmss": _fmt_mmss(target["i_card_cue_sec"]),
            "cue_label": target["i_card_cue_label"],
            "target": i_card_target,
            "status": target["end_screen_tasks"].get("i_card", "pending"),
        },
        "related_videos": related,
    }


def list_endscreen_plans(
    db: Optional[OmniDatabase] = None,
    *,
    channel_query: str = "",
    project_id: str = "",
) -> List[Dict[str, Any]]:
    """Lists End Screen & `i`-button Card plans for uploaded long-form videos."""
    database = db or get_db()
    pool = _collect_published_long_videos(database)
    ch_q = (channel_query or "").strip().lower()
    out: List[Dict[str, Any]] = []
    for target in pool:
        if project_id and target["project_id"] != project_id:
            continue
        if ch_q and ch_q not in (target.get("channel_title") or "").lower() and ch_q not in (target.get("channel_id") or "").lower():
            continue
        related = _pick_related_long_videos(target, pool, limit=2)
        dur = float(target["total_duration_sec"] or 0.0)
        es_start = max(0.0, round(dur - 18.0, 1)) if dur > 25.0 else 0.0
        es_end = round(dur, 1) if dur > 0.0 else 0.0
        out.append({
            "project_id": target["project_id"],
            "channel_title": target["channel_title"],
            "title": target["title"],
            "video_id": target["video_id"],
            "watch_url": target["watch_url"],
            "studio_editor_url": target["studio_editor_url"],
            "studio_edit_url": target["studio_edit_url"],
            "total_duration_sec": dur,
            "end_screen": {
                "window_start_sec": es_start,
                "window_end_sec": es_end,
                "window_mmss": f"{_fmt_mmss(es_start)} - {_fmt_mmss(es_end)}" if es_end > 0 else "last 18s",
                "elements": [
                    {"type": "specific_video", "target": related[0]} if related else {"type": "best_for_viewer"},
                    {"type": "best_for_viewer" if len(related) < 2 else "specific_video", "target": related[1] if len(related) >= 2 else None},
                    {"type": "subscribe"},
                ],
                "status": target["end_screen_tasks"].get("end_screen", "pending"),
            },
            "i_card": {
                "cue_sec": target["i_card_cue_sec"],
                "cue_mmss": _fmt_mmss(target["i_card_cue_sec"]),
                "cue_label": target["i_card_cue_label"],
                "target": related[0] if related else None,
                "status": target["end_screen_tasks"].get("i_card", "pending"),
            },
            "related_videos": related,
        })
    return out


def mark_endscreen_task(
    project_id: str,
    role: str,
    item: str,
    status: str,
    *,
    note: str = "",
    db: Optional[OmniDatabase] = None,
) -> Dict[str, Any]:
    """Marks `end_screen` or `i_card` completion inside the project's `publish_manifest.json`."""
    if item not in ("end_screen", "i_card"):
        raise ValueError("item must be 'end_screen' or 'i_card'")
    database = db or get_db()
    rec = database.get_project(project_id) or {}
    pdir_str = str((rec.get("agent3_data") or {}).get("project_dir") or "")
    if not pdir_str:
        raise ValueError(f"Project {project_id} has no project_dir")
    pdir = Path(pdir_str)
    man = load_publish_manifest(pdir)
    target_v = next((v for v in (man.get("videos") or []) if v.get("role") == role), None)
    if target_v is None:
        vid = str(rec.get("youtube_video_id") or "").strip()
        if not vid or role != "long":
            raise ValueError(f"No published video with role '{role}' found for project {project_id}")
        target_v = {
            "role": "long",
            "is_short": False,
            "video_id": vid,
            "watch_url": f"https://www.youtube.com/watch?v={vid}",
            "studio_editor_url": f"https://studio.youtube.com/video/{vid}/editor",
            "studio_languages_url": f"https://studio.youtube.com/video/{vid}/translations",
            "studio_tasks": {},
            "end_screen_tasks": {},
        }
        man.setdefault("videos", []).append(target_v)
    tasks = target_v.setdefault("end_screen_tasks", {})
    tasks[item] = status
    if note:
        tasks[f"{item}_note"] = note[:300]
    save_publish_manifest(pdir, man)
    return {"ok": True, "project_id": project_id, "role": role, "item": item, "status": status}

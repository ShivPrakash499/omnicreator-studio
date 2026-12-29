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
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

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
META_PUBLISHABLE_STATUSES = {"step3_rendered", "Published"}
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
        main_rel = "renders/OMNI_FINAL_16x9_1080p.mp4" if item["video_format"] != "short_only" else "renders/OMNI_SHORTS_9x16.mp4"
        from storage.gdrive_sync import has_local_or_cloud_media

        has_main, _ = has_local_or_cloud_media(rec, Path(str(main_video)) if main_video else None, main_rel)
        if not has_main:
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
            if item == "thumbnail" and role != "long":
                t[item] = "unavailable"
            else:
                t[item] = "pending" if (t[key] and Path(t[key]).is_file()) else "missing"
        tasks[code] = t
    primary = plan.get("primary_code") or ""
    prim_caps = dub_man.get("primary_captions") or {}
    prim_srt = prim_caps.get("long" if role == "long" else role, "")
    if primary:
        meta = GLOBAL_DUB_LANGUAGES.get(primary, {})
        # YouTube automatically generates captions for the video's default spoken language
        # (e.g. Hindi on DharmaGatha, English on US channels), so never nag as "pending"!
        tasks[primary] = {
            "youtube_code": meta.get("youtube_code", "en"),
            "language_name": meta.get("native_name", primary),
            "studio_language": STUDIO_LANGUAGE_NAMES.get(primary, meta.get("native_name", primary)),
            "label": f"{meta.get('label', primary)} (original)",
            "audio_path": "",
            "srt_path": str(prim_srt or ""),
            "thumb_path": "",
            "audio": "n/a",
            "subtitle": "auto_default",
            "thumbnail": "n/a",
            "is_primary": True,
        }
    return tasks


def _localization_payload(
    dub_man: Dict[str, Any],
    role: str,
    plan: Dict[str, Any],
    *,
    with_captions: bool,
    include_primary_captions: bool = False,
) -> Dict[str, Any]:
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
    if with_captions and include_primary_captions:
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
        else:
            long_vid_curr = next((str(v.get("video_id") or "") for v in videos if v.get("role") == "long" and v.get("video_id")), "")
            if not long_vid_curr and done_roles.get("long"):
                long_vid_curr = str(done_roles["long"].get("video_id") or "")
            entry["related_video_id"] = long_vid_curr
            entry["end_screen_tasks"] = {"related_video": "pending" if long_vid_curr else "n/a"}
        try:
            # Never expose translated foreign titles/descriptions before their `.m4a` dubbed audio
            # tracks are live in YouTube Studio (prevents 3-second bounce from non-English clickers!).
            done_audio_langs = [
                lc
                for lc, t in (entry["studio_tasks"] or {}).items()
                if not t.get("is_primary") and t.get("audio") == "done"
            ]
            if done_audio_langs or api_captions:
                loc = push_youtube_localizations_and_captions(
                    out.video_id,
                    _localization_payload(dub_man, role, plan, with_captions=api_captions),
                    default_language=yt_lang,
                    selected_lang_codes=done_audio_langs if (done_audio_langs and not api_captions) else None,
                    push_titles_and_descriptions=bool(done_audio_langs),
                    channel_id=ch_id,
                    config=cfg,
                    db=database,
                )
                entry["api"] = {
                    **{k: loc.get(k) for k in ("localizations_pushed", "captions_uploaded", "captions_need_reauth", "message")},
                    "localizations_deferred_until_audio_dub": not bool(done_audio_langs),
                }
                for yc in loc.get("captions_uploaded") or []:
                    for t in entry["studio_tasks"].values():
                        if t.get("youtube_code") == yc:
                            t["subtitle"] = "done_api"
            else:
                entry["api"] = {
                    "localizations_pushed": [],
                    "captions_uploaded": [],
                    "localizations_deferred_until_audio_dub": True,
                    "message": "Deferred translated titles/descriptions until YouTube Studio dubbed .m4a audio tracks are attached.",
                }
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

    primary_vid = next((v for v in videos if v.get("role") in ("long", SHORT_ROLE_MAIN)), videos[0] if videos else {})
    database.update_project_stage(
        project_id,
        status="Published",
        current_step=4,
        youtube_video_id=str(rec.get("youtube_video_id") or primary_vid.get("video_id") or "") or None,
        youtube_url=str(rec.get("youtube_url") or primary_vid.get("watch_url") or "") or None,
    )
    if ch_id:
        try:
            topic_low = str(rec.get("topic") or "").strip().lower()
            for td in database.list_channel_todos(ch_id):
                if td.get("status") != "done" and (
                    td.get("project_id") == project_id
                    or (topic_low and str(td.get("title") or "").strip().lower() == topic_low)
                ):
                    database.update_channel_todo_status(td["id"], "done", project_id=project_id)
        except Exception:
            pass
    pub_man.pop("last_error", None)
    save_publish_manifest(proj_dir, pub_man)
    return {"ok": True, "project_id": project_id, "videos": videos}


# ==============================================================================
# 3B. META (FACEBOOK PAGE + FB REELS + INSTAGRAM REELS) DISCOVERY & PACK PUBLISHER
# ==============================================================================
def _resolve_project_meta_jobs(rec: Dict[str, Any], *, project_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Resolves 16:9 Facebook long video + all 9:16 Reels (Hook + Detail Shorts) for a project."""
    from backend.agent4_youtube_publisher import resolve_guaranteed_short_title
    from backend.meta_publisher import build_meta_caption

    a1d = rec.get("agent1_data") or {}
    a3d = rec.get("agent3_data") or {}
    if not a1d or not a3d:
        return {"long": None, "reels": [], "youtube_url": ""}

    pdir = project_dir or (Path(str(a3d.get("project_dir"))) if a3d.get("project_dir") else None)
    pub_man = load_publish_manifest(pdir) if pdir else {}
    long_yt_entry = next((v for v in (pub_man.get("videos") or []) if v.get("role") == "long" and v.get("watch_url")), None)
    yt_url = str((long_yt_entry or {}).get("watch_url") or rec.get("youtube_url") or "").strip()

    topic = str(a1d.get("topic") or rec.get("topic") or "").strip()
    sel_title = str(a1d.get("selected_title") or topic).strip()
    seo_desc = str(a1d.get("seo_description") or "").strip()
    short_hook = str(a1d.get("short_hook_script") or seo_desc[:400]).strip()
    chapters = str(a3d.get("exact_chapters_text") or "").strip()
    tags = list(a1d.get("tags") or [])
    vfmt = str(a3d.get("video_format") or a1d.get("video_format") or rec.get("video_format") or "long_and_short")

    from storage.gdrive_sync import has_local_or_cloud_media

    long_job: Optional[Dict[str, Any]] = None
    long_p_str = str(a3d.get("video_16x9_path") or "").strip()
    has_long, _ = has_local_or_cloud_media(rec, Path(long_p_str) if long_p_str else None, "renders/OMNI_FINAL_16x9_1080p.mp4")
    if vfmt != "short_only" and has_long:
        t16_str = str(a3d.get("thumbnail_16x9_path") or "").strip()
        long_job = {
            "role": "long",
            "path": long_p_str or "renders/OMNI_FINAL_16x9_1080p.mp4",
            "title": sel_title,
            "description": build_meta_caption(
                title=sel_title,
                description=seo_desc + (f"\n\n⏱️ CHAPTERS:\n{chapters}" if chapters else ""),
                tags=tags,
                linked_youtube_url=yt_url,
                is_reel=False,
            ),
            "thumbnail_path": t16_str if (t16_str and Path(t16_str).is_file()) else "",
        }

    reels: List[Dict[str, Any]] = []
    main_sh_str = str(a3d.get("video_9x16_shorts_path") or "").strip()
    has_main_sh, _ = has_local_or_cloud_media(rec, Path(main_sh_str) if main_sh_str else None, "renders/OMNI_SHORTS_9x16.mp4")
    if has_main_sh:
        role = SHORT_ROLE_MAIN if vfmt == "short_only" else SHORT_ROLE_HOOK
        r_title = resolve_guaranteed_short_title(sel_title, fallback_title=topic, topic=topic, suffix_tag="")
        reels.append({
            "role": role,
            "path": main_sh_str or "renders/OMNI_SHORTS_9x16.mp4",
            "title": r_title,
            "caption": build_meta_caption(
                title=r_title,
                description=short_hook,
                tags=tags,
                linked_youtube_url=yt_url,
                is_reel=True,
            ),
        })

    for kk, es in enumerate(a3d.get("extra_shorts") or [], start=1):
        if not isinstance(es, dict):
            continue
        es_path = str(es.get("path") or es.get("video_path") or "").strip()
        es_rel = f"renders/openshorts/{Path(es_path).name}" if es_path else ""
        has_es, _ = has_local_or_cloud_media(rec, Path(es_path) if es_path else None, es_rel)
        if not es_path or not has_es:
            continue
        es_role = str(es.get("short_role") or f"detail_{kk}").strip()
        raw_t = str(es.get("clean_title") or es.get("title") or "").strip()
        r_title = resolve_guaranteed_short_title(
            raw_t,
            fallback_title=f"{sel_title} (Part {kk})" if sel_title else topic,
            topic=topic,
            suffix_tag="",
        )
        es_desc = str(es.get("hook_reason") or short_hook or "").strip()
        reels.append({
            "role": es_role,
            "path": es_path,
            "title": r_title,
            "caption": build_meta_caption(
                title=r_title,
                description=es_desc,
                tags=tags,
                linked_youtube_url=yt_url,
                is_reel=True,
            ),
        })

    return {"long": long_job, "reels": reels, "youtube_url": yt_url}


def _pending_meta_targets_for_project(
    project_dir: Optional[Path],
    db: OmniDatabase,
    project_id: str,
    dest: Dict[str, Any],
    jobs: Dict[str, Any],
    *,
    skip_existing: bool = True,
) -> List[Dict[str, str]]:
    """Returns pending `[{"role": ..., "target": "fb_long"|"fb_reel"|"ig_reel"}]` without double-posting."""
    has_fb = bool(dest.get("fb_page_id") and dest.get("fb_page_access_token"))
    has_ig = bool(dest.get("ig_user_id") and (dest.get("ig_access_token") or dest.get("fb_page_access_token")))

    roles_state: Dict[str, Any] = {}
    legacy_ok: List[Dict[str, Any]] = []
    if skip_existing:
        if project_dir:
            roles_state = dict(((load_publish_manifest(project_dir).get("meta") or {}).get("roles")) or {})
        try:
            legacy_ok = [
                r for r in db.list_meta_publish_records(project_id=project_id, limit=100)
                if str(r.get("status") or "").lower() not in ("failed", "")
            ]
        except Exception:
            legacy_ok = []

    def _is_done(role: str, target: str, title: str) -> bool:
        if not skip_existing:
            return False
        st_row = roles_state.get(role) or {}
        if target == "fb_long":
            if str(st_row.get("fb_status") or "").lower() not in ("", "failed"):
                return True
            return any(r.get("platform") == "facebook" and r.get("format_type") == "long_video" for r in legacy_ok)
        plat = "instagram" if target == "ig_reel" else "facebook"
        key = "ig_status" if target == "ig_reel" else "fb_status"
        if str(st_row.get(key) or "").lower() not in ("", "failed"):
            return True
        plat_reels = [r for r in legacy_ok if r.get("platform") == plat and r.get("format_type") == "reel"]
        if not plat_reels:
            return False
        if len(jobs.get("reels") or []) == 1:
            return True
        t_low = (title or "").strip().lower()
        return bool(t_low and any(str(r.get("caption") or "").strip().lower().startswith(t_low) for r in plat_reels))

    pending: List[Dict[str, str]] = []
    long_job = jobs.get("long")
    if has_fb and long_job and not _is_done("long", "fb_long", long_job.get("title", "")):
        pending.append({"role": "long", "target": "fb_long"})
    for reel in jobs.get("reels") or []:
        if has_fb and not _is_done(reel["role"], "fb_reel", reel.get("title", "")):
            pending.append({"role": reel["role"], "target": "fb_reel"})
        if has_ig and not _is_done(reel["role"], "ig_reel", reel.get("title", "")):
            pending.append({"role": reel["role"], "target": "ig_reel"})
    return pending


def discover_meta_publishable_projects(
    db: Optional[OmniDatabase] = None,
    *,
    channel_query: str = "",
    project_ids: Optional[Sequence[str]] = None,
    include_cloud: bool = True,
) -> Dict[str, Any]:
    """Finds rendered AND already-uploaded YouTube projects still pending Facebook/Instagram cross-posting."""
    database = db or get_db()
    cloud_restored = 0
    if include_cloud:
        try:
            from storage.cloud_sync import is_cloud_sync_enabled, restore_projects_from_gcs_once

            if is_cloud_sync_enabled():
                cloud_restored = restore_projects_from_gcs_once(database, force=True)
        except Exception as exc:
            logger.info("Cloud project discovery for Meta skipped: %s", exc)

    wanted = {p.strip() for p in (project_ids or []) if p and p.strip()}
    ready: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    for row in sorted(database.list_projects(limit=2000), key=lambda r: (str(r.get("created_at") or ""), str(r["id"]))):
        pid = str(row["id"])
        if wanted and pid not in wanted:
            continue
        if not wanted and str(row.get("status") or "") not in META_PUBLISHABLE_STATUSES:
            continue
        if not _channel_matches(row, channel_query):
            continue
        rec = database.get_project(pid) or {}
        a3d = rec.get("agent3_data") or {}
        ch_id = str(rec.get("target_channel_id") or "")
        item = {
            "project_id": pid,
            "topic": rec.get("topic") or "",
            "status": str(rec.get("status") or ""),
            "channel_id": ch_id,
            "channel_title": str(rec.get("target_channel_title") or ""),
            "video_format": rec.get("video_format") or "long_and_short",
            "project_dir": str(a3d.get("project_dir") or ""),
        }
        dest = database.get_meta_destination_for_youtube_channel(ch_id) if ch_id else None
        if not dest:
            skipped.append({**item, "reason": "No Meta Page mapped for this channel"})
            continue
        if not rec.get("agent1_data") or not a3d:
            skipped.append({**item, "reason": "Render outputs missing (Agent 1/3)"})
            continue
        try:
            from storage.cloud_sync import ensure_project_renders_local

            ensure_project_renders_local(pid, a3d)
        except Exception:
            pass
        pdir = Path(item["project_dir"]) if item["project_dir"] else None
        jobs = _resolve_project_meta_jobs(rec, project_dir=pdir)
        if not jobs["long"] and not jobs["reels"]:
            skipped.append({**item, "reason": "No rendered MP4 files found locally or in cloud backup"})
            continue
        pending = _pending_meta_targets_for_project(pdir, database, pid, dest, jobs, skip_existing=True)
        if not pending:
            skipped.append({**item, "reason": "Already published to Facebook & Instagram"})
            continue
        ready.append({
            **item,
            "destination_id": str(dest.get("id") or ""),
            "fb_page_name": str(dest.get("fb_page_name") or dest.get("label") or ""),
            "ig_username": str(dest.get("ig_username") or ""),
            "pending_targets": pending,
        })
    return {"ready": ready, "skipped": skipped, "cloud_restored": cloud_restored}


def _safe_meta_fb_schedule(schedule: Optional[Dict[str, Any]], role: str, fb_mode: str) -> Tuple[str, Optional[str]]:
    """Validates Meta's schedule window (15 min .. 70 days); otherwise falls back to immediate `published`."""
    if fb_mode != "scheduled":
        return fb_mode, None
    raw = str(((schedule or {}).get("slots_utc") or {}).get(role) or "").strip()
    if not raw:
        return "published", None
    try:
        ts = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=datetime.timezone.utc)
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        delta_sec = (ts - now_utc).total_seconds()
        if 900 <= delta_sec <= 70 * 86400:
            return "scheduled", raw
    except Exception:
        pass
    return "published", None


def publish_project_meta_pack(
    project_id: str,
    *,
    destination: Optional[Dict[str, Any]] = None,
    schedule: Optional[Dict[str, Any]] = None,
    config: Optional[OmniStudioConfig] = None,
    db: Optional[OmniDatabase] = None,
    fb_mode: str = "published",
    skip_existing: bool = True,
    progress_cb: Optional[Callable[[str], None]] = None,
    detail_progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Dict[str, Any]:
    """Cross-posts a project's 9:16 FB & IG Reels first, then 16:9 FB Long Video, idempotently with live progress."""
    from backend.meta_publisher import publish_project_to_meta

    _ = config  # reserved for future parity
    database = db or get_db()
    rec = database.get_project(project_id) or {}
    ch_id = str(rec.get("target_channel_id") or "")
    dest = destination or (database.get_meta_destination_for_youtube_channel(ch_id) if ch_id else None)
    if not dest:
        return {"ok": True, "skipped": True, "project_id": project_id, "reason": "No Meta Page mapped for this channel"}

    a3d = rec.get("agent3_data") or {}
    pdir = Path(str(a3d.get("project_dir"))) if a3d.get("project_dir") else None
    jobs = _resolve_project_meta_jobs(rec, project_dir=pdir)
    pending = _pending_meta_targets_for_project(pdir, database, project_id, dest, jobs, skip_existing=skip_existing)
    if not pending:
        return {"ok": True, "skipped": True, "project_id": project_id, "reason": "Already published to Facebook & Instagram"}

    grouped: Dict[str, List[str]] = {}
    for pt in pending:
        grouped.setdefault(pt["role"], []).append(pt["target"])

    pub_man = load_publish_manifest(pdir) if pdir else {"videos": []}
    meta_block = pub_man.setdefault("meta", {})
    meta_block.update({
        "destination_id": str(dest.get("id") or ""),
        "fb_page_name": str(dest.get("fb_page_name") or dest.get("label") or ""),
        "ig_username": str(dest.get("ig_username") or ""),
    })
    roles_block = meta_block.setdefault("roles", {})

    def _emit(pct: int, msg: str) -> None:
        logger.info("[MetaPack %s] %d%% — %s", project_id[:10], pct, msg)
        if detail_progress_cb:
            try:
                detail_progress_cb(max(0, min(100, int(pct))), msg)
            except Exception:
                pass
        if progress_cb:
            try:
                progress_cb(msg)
            except Exception:
                pass

    # Upload lightweight 9:16 Reels in PARALLEL (max 3 concurrent) so FB/IG polling overlaps,
    # then upload the heavy 16:9 Long Video last!
    import concurrent.futures
    import threading

    state_lock = threading.Lock()
    reel_by_role = {r["role"]: r for r in jobs.get("reels") or []}
    total_roles = max(1, len(grouped))
    reel_roles: List[str] = [r for r in grouped.keys() if r != "long" and r in reel_by_role]
    has_long_role = "long" in grouped and bool(jobs.get("long"))
    reels_budget = 45.0 if has_long_role else 95.0
    long_budget = 50.0 if reel_roles else 95.0
    reel_progress: Dict[str, int] = {r: 0 for r in reel_roles}

    def _emit_parallel_reel(role_name: str, inner_pct: int, inner_msg: str) -> None:
        with state_lock:
            reel_progress[role_name] = max(0, min(100, int(inner_pct)))
            avg = sum(reel_progress.values()) / max(1, len(reel_progress))
            overall = int(round(2.0 + (avg / 100.0) * reels_budget))
        _emit(min(98, overall), f"[Reels {len(reel_roles)}x parallel · {role_name}] {inner_msg}")

    published_list: List[Dict[str, Any]] = []
    errors: Dict[str, str] = {}

    def _run_reel_role(role: str) -> None:
        tlist = grouped[role]
        rj = reel_by_role[role]
        eff_mode, eff_sched = _safe_meta_fb_schedule(schedule, role, fb_mode)
        lbl_r = f"Reel '{role}' ({', '.join(tlist)})"
        _emit_parallel_reel(role, 3, f"Starting {lbl_r}...")
        res_r = publish_project_to_meta(
            project_id=project_id,
            destination=dest,
            targets=tlist,
            reel_video_path=Path(rj["path"]),
            title=rj["title"],
            reel_caption=rj["caption"],
            publish_mode=eff_mode,
            scheduled_publish_at_iso=eff_sched,
            db=database,
            progress_cb=lambda p_i, m_i, _rn=role: _emit_parallel_reel(_rn, p_i, m_i),
        )
        with state_lock:
            r_entry = roles_block.setdefault(role, {})
            for tk, info in (res_r.get("published") or {}).items():
                if tk == "fb_reel":
                    r_entry.update({
                        "fb_status": eff_mode,
                        "fb_media_id": str(info.get("video_id") or ""),
                        "fb_permalink": str(info.get("permalink") or ""),
                    })
                    published_list.append({"role": role, "target": tk, "status": eff_mode, **info})
                elif tk == "ig_reel":
                    r_entry.update({
                        "ig_status": "published",
                        "ig_media_id": str(info.get("media_id") or ""),
                        "ig_permalink": str(info.get("permalink") or ""),
                    })
                    published_list.append({"role": role, "target": tk, "status": "published", **info})
            for tk, err in (res_r.get("errors") or {}).items():
                if tk == "fb_reel":
                    r_entry["fb_status"] = "failed"
                    r_entry["fb_error"] = str(err)[:300]
                elif tk == "ig_reel":
                    r_entry["ig_status"] = "failed"
                    r_entry["ig_error"] = str(err)[:300]
                errors[f"{role}:{tk}"] = str(err)
            if pdir:
                save_publish_manifest(pdir, pub_man)

    if reel_roles:
        if len(reel_roles) == 1:
            _run_reel_role(reel_roles[0])
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(3, len(reel_roles))) as pool:
                futs = [pool.submit(_run_reel_role, r) for r in reel_roles]
                for fut in concurrent.futures.as_completed(futs):
                    fut.result()

    if has_long_role:
        lj = jobs["long"]
        base_long = 2.0 + (reels_budget if reel_roles else 0.0)
        eff_mode, eff_sched = _safe_meta_fb_schedule(schedule, "long", fb_mode)
        _emit(int(base_long), f"[{total_roles}/{total_roles}] Starting Facebook 16:9 Long Video ({eff_mode})...")
        res_l = publish_project_to_meta(
            project_id=project_id,
            destination=dest,
            targets=["fb_long"],
            long_video_path=Path(lj["path"]),
            thumbnail_16x9_path=Path(lj["thumbnail_path"]) if lj.get("thumbnail_path") else None,
            title=lj["title"],
            long_description=lj["description"],
            publish_mode=eff_mode,
            scheduled_publish_at_iso=eff_sched,
            db=database,
            progress_cb=lambda p_i, m_i: _emit(
                min(99, int(round(base_long + (max(0, min(100, p_i)) / 100.0) * long_budget))),
                f"FB 16:9 Long: {m_i}",
            ),
        )
        with state_lock:
            r_entry = roles_block.setdefault("long", {})
            if "fb_long" in (res_l.get("published") or {}):
                info = res_l["published"]["fb_long"]
                r_entry.update({
                    "fb_status": eff_mode,
                    "fb_media_id": str(info.get("video_id") or ""),
                    "fb_permalink": str(info.get("permalink") or ""),
                })
                published_list.append({"role": "long", "target": "fb_long", "status": eff_mode, **info})
            for tk, err in (res_l.get("errors") or {}).items():
                r_entry["fb_status"] = "failed"
                r_entry["fb_error"] = str(err)[:300]
                errors[f"long:{tk}"] = str(err)
            if pdir:
                save_publish_manifest(pdir, pub_man)

    _emit(100, f"Done: {len(published_list)} uploaded" + (f", {len(errors)} failed" if errors else " ✅"))
    return {
        "ok": len(errors) == 0,
        "project_id": project_id,
        "destination_id": str(dest.get("id") or ""),
        "fb_page_name": str(dest.get("fb_page_name") or dest.get("label") or ""),
        "ig_username": str(dest.get("ig_username") or ""),
        "published": published_list,
        "errors": errors,
    }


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
    include_meta: bool = True,
    meta_only: bool = False,
    meta_mode: str = "published",
    progress_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    cfg = config or OmniStudioConfig()
    database = db or get_db()
    if meta_only:
        meta_found = discover_meta_publishable_projects(
            database,
            channel_query=channel_query,
            project_ids=project_ids,
            include_cloud=include_cloud,
        )
        meta_ready = meta_found["ready"][: max_projects] if max_projects and max_projects > 0 else meta_found["ready"]
        result: Dict[str, Any] = {
            "ok": True,
            "dry_run": dry_run,
            "meta_only": True,
            "cloud_restored": meta_found.get("cloud_restored", 0),
            "planned": [],
            "skipped": [],
            "published": [],
            "failed": [],
            "stopped_for_quota": False,
            "meta_planned": meta_ready,
            "meta_skipped": meta_found["skipped"],
            "meta_published": [],
            "meta_failed": [],
        }
        if dry_run:
            return result
        for mrow in meta_ready:
            pid = mrow["project_id"]
            try:
                mres = publish_project_meta_pack(
                    pid,
                    config=cfg,
                    db=database,
                    fb_mode=meta_mode,
                    progress_cb=progress_cb,
                )
                if mres.get("skipped"):
                    result["meta_skipped"].append({**mrow, "reason": mres.get("reason", "Skipped")})
                elif mres.get("ok"):
                    result["meta_published"].append(mres)
                else:
                    result["meta_failed"].append(mres)
            except Exception as exc:
                result["meta_failed"].append({"project_id": pid, "error": str(exc)[:400]})
        result["ok"] = not result["meta_failed"]
        return result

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

    meta_planned: List[Dict[str, Any]] = []
    meta_skipped: List[Dict[str, Any]] = []
    if include_meta and dry_run:
        mf = discover_meta_publishable_projects(
            database,
            channel_query=channel_query,
            project_ids=project_ids,
            include_cloud=False,  # already restored above if include_cloud=True
        )
        meta_planned = mf["ready"][: max_projects] if max_projects and max_projects > 0 else mf["ready"]
        meta_skipped = mf["skipped"]

    result = {
        "ok": True,
        "dry_run": dry_run,
        "cloud_restored": found.get("cloud_restored", 0),
        "planned": plan_rows,
        "skipped": found["skipped"],
        "published": [],
        "failed": [],
        "stopped_for_quota": False,
        "meta_planned": meta_planned,
        "meta_skipped": meta_skipped,
        "meta_published": [],
        "meta_failed": [],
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

    # Cross-post to Meta AFTER YouTube loop so YouTube quota stops never block Facebook/Instagram!
    if include_meta:
        mf = discover_meta_publishable_projects(
            database,
            channel_query=channel_query,
            project_ids=project_ids,
            include_cloud=False,
        )
        meta_ready = mf["ready"][: max_projects] if max_projects and max_projects > 0 else mf["ready"]
        result["meta_planned"] = meta_ready
        result["meta_skipped"] = mf["skipped"]
        for mrow in meta_ready:
            pid = mrow["project_id"]
            try:
                mres = publish_project_meta_pack(
                    pid,
                    schedule=schedule.get(pid),
                    config=cfg,
                    db=database,
                    fb_mode=meta_mode,
                    progress_cb=progress_cb,
                )
                if mres.get("skipped"):
                    result["meta_skipped"].append({**mrow, "reason": mres.get("reason", "Skipped")})
                elif mres.get("ok"):
                    result["meta_published"].append(mres)
                else:
                    result["meta_failed"].append(mres)
            except Exception as exc:
                result["meta_failed"].append({"project_id": pid, "error": str(exc)[:400]})

    result["studio_pending"] = list_pending_studio_tasks(database)
    result["endscreen_plans"] = list_endscreen_plans(database, channel_query=channel_query)
    # Automatically attach clickable YouTube Studio `Related video` pills on Shorts whose target Long video is public/unlisted
    try:
        from backend.studio_dub_uploader import is_external_chrome_available, link_shorts_related_videos

        if is_external_chrome_available() and (result["published"] or not channel_query):
            result["shorts_related_links"] = link_shorts_related_videos(
                channel_filter=channel_query or None,
                headless=True,
                config=cfg,
                db=database,
            )
    except Exception as rel_exc:
        logger.info("Post-publish Shorts Related Video Studio link skipped: %s", rel_exc)
    result["ok"] = (not result["failed"]) and (not result["meta_failed"])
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
    """Records the browser outcome: status in {done, failed, unavailable, pending, pending_long_public}."""
    if item in ("end_screen", "i_card", "related_video"):
        return mark_endscreen_task(project_id, role, item, status, note=note, db=db)
    if item not in STUDIO_ITEMS:
        raise ValueError(f"item must be one of {STUDIO_ITEMS} or ('end_screen', 'i_card', 'related_video')")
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
    """Marks `end_screen`, `i_card`, or `related_video` completion inside the project's `publish_manifest.json`."""
    if item not in ("end_screen", "i_card", "related_video"):
        raise ValueError("item must be 'end_screen', 'i_card', or 'related_video'")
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

"""
OMNI STUDIO — SQLite Persistence Layer (`storage/db.py`)
========================================================
Manages durable state across reruns and background workers:
1. `projects`: Master project records (topic, niche, language, current_step, status, JSON snapshots for Agents 1-4).
2. `generation_queue`: Per-scene/asset async job queue (voiceover, video_clip, motion_graphic, thumbnail, assembly, upload) with real-time progress %, logs, and artifact paths.
3. `oauth_tokens`: Local encrypted/JSON storage for YouTube Data API v3 OAuth 2.0 credentials & refresh tokens.
4. `publish_records`: Direct YouTube upload history, video IDs, scheduled timestamps, playlist IDs, and Studio links.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

logger = logging.getLogger("omni_studio.db")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class OmniDatabase:
    """Thread-safe SQLite database wrapper with WAL mode for concurrent Streamlit + Worker access."""

    def __init__(self, db_path: Optional[str | Path] = None) -> None:
        resolved = Path(db_path or os.getenv("OMNI_DB_PATH", "storage/omni_studio.db"))
        resolved.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = resolved
        self._lock = threading.RLock()
        try:
            self._init_schema()
        except sqlite3.OperationalError as exc:
            # If deployed container mount is readonly, transparently fall back to writable temp DB
            if "readonly" in str(exc).lower() and db_path is None:
                fallback_p = Path(tempfile.gettempdir()) / "omni_studio.db"
                logger.warning("SQLite path '%s' is readonly (%s); switching to writable '%s'.", self.db_path, exc, fallback_p)
                self.db_path = fallback_p
                self._init_schema()
            else:
                raise

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout = 30000;")
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    niche TEXT NOT NULL,
                    language_tone TEXT NOT NULL,
                    target_minutes REAL DEFAULT 6.0,
                    video_format TEXT DEFAULT 'long_and_short',
                    target_channel_id TEXT DEFAULT '',
                    target_channel_title TEXT DEFAULT '',
                    target_playlist_id TEXT DEFAULT '',
                    target_playlist_title TEXT DEFAULT '',
                    series_id TEXT DEFAULT '',
                    episode_number INTEGER DEFAULT 0,
                    current_step INTEGER DEFAULT 1,
                    status TEXT DEFAULT 'draft',
                    agent1_json TEXT,
                    agent2_json TEXT,
                    agent3_json TEXT,
                    agent4_json TEXT,
                    youtube_video_id TEXT,
                    youtube_url TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS series (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    premise TEXT DEFAULT '',
                    sub_niche TEXT NOT NULL,
                    language_tone TEXT NOT NULL,
                    bible_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS generation_queue (
                    job_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    job_type TEXT NOT NULL,
                    scene_index INTEGER DEFAULT 0,
                    label TEXT NOT NULL,
                    status TEXT DEFAULT 'queued',
                    progress_pct INTEGER DEFAULT 0,
                    message TEXT DEFAULT '',
                    output_path TEXT,
                    error_text TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_queue_project
                    ON generation_queue(project_id, job_type, scene_index);

                CREATE TABLE IF NOT EXISTS oauth_tokens (
                    provider TEXT PRIMARY KEY,
                    account_email TEXT,
                    channel_id TEXT,
                    channel_title TEXT,
                    token_json TEXT NOT NULL,
                    scopes TEXT,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS publish_records (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    video_id TEXT,
                    studio_url TEXT,
                    watch_url TEXT,
                    title TEXT,
                    privacy_status TEXT,
                    scheduled_publish_at TEXT,
                    playlist_id TEXT,
                    upload_progress_pct INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'pending',
                    error_text TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS api_spend_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date_utc TEXT NOT NULL,
                    project_id TEXT DEFAULT '',
                    operation TEXT NOT NULL,
                    model TEXT DEFAULT '',
                    estimated_usd REAL NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_spend_date
                    ON api_spend_log(date_utc);

                CREATE TABLE IF NOT EXISTS studio_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS channel_profiles (
                    channel_id TEXT PRIMARY KEY,
                    channel_title TEXT DEFAULT '',
                    suggested_name TEXT DEFAULT '',
                    suggested_handle TEXT DEFAULT '',
                    reference_channels TEXT DEFAULT '',
                    description TEXT DEFAULT '',
                    keywords TEXT DEFAULT '',
                    country TEXT DEFAULT 'IN',
                    default_niche TEXT DEFAULT '',
                    default_language TEXT DEFAULT '',
                    default_dub_languages TEXT DEFAULT '',
                    default_bgm_preset TEXT DEFAULT '',
                    default_voice_id TEXT DEFAULT '',
                    default_voice_rate TEXT DEFAULT '+4%',
                    default_sfx_profile TEXT DEFAULT 'auto',
                    default_video_engine TEXT DEFAULT 'code_motion_studio',
                    default_target_minutes REAL DEFAULT 7.0,
                    default_playlists_json TEXT DEFAULT '[]',
                    profile_pic_path TEXT DEFAULT '',
                    banner_path TEXT DEFAULT '',
                    weekly_long_goal INTEGER DEFAULT 1,
                    weekly_shorts_goal INTEGER DEFAULT 10,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS channel_todo_items (
                    id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    playlist_name TEXT DEFAULT '',
                    title TEXT NOT NULL,
                    content_type TEXT DEFAULT 'long',
                    target_minutes REAL DEFAULT 7.0,
                    priority_order INTEGER DEFAULT 0,
                    status TEXT DEFAULT 'todo',
                    project_id TEXT DEFAULT '',
                    youtube_video_id TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_todo_channel
                    ON channel_todo_items(channel_id, status, priority_order);

                CREATE TABLE IF NOT EXISTS channel_characters (
                    channel_id TEXT NOT NULL,
                    canonical_slug TEXT NOT NULL,
                    character_name TEXT NOT NULL,
                    aliases_json TEXT DEFAULT '[]',
                    visual_bible TEXT DEFAULT '',
                    portrait_path TEXT DEFAULT '',
                    cinema_preset TEXT DEFAULT '',
                    source_project_id TEXT DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (channel_id, canonical_slug)
                );

                CREATE INDEX IF NOT EXISTS idx_channel_chars_cid
                    ON channel_characters(channel_id);

                CREATE TABLE IF NOT EXISTS channel_calendar_slots (
                    id TEXT PRIMARY KEY,
                    channel_id TEXT NOT NULL,
                    month_key TEXT NOT NULL,
                    scheduled_date TEXT NOT NULL,
                    scheduled_time_ist TEXT DEFAULT '18:30',
                    content_type TEXT NOT NULL,
                    title_idea TEXT DEFAULT '',
                    status TEXT DEFAULT 'planned',
                    project_id TEXT DEFAULT '',
                    youtube_video_id TEXT DEFAULT '',
                    youtube_url TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_cal_channel_month
                    ON channel_calendar_slots(channel_id, month_key, scheduled_date);

                CREATE TABLE IF NOT EXISTS meta_destinations (
                    id TEXT PRIMARY KEY,
                    youtube_channel_id TEXT DEFAULT '',
                    label TEXT NOT NULL,
                    fb_page_id TEXT DEFAULT '',
                    fb_page_name TEXT DEFAULT '',
                    fb_page_access_token TEXT DEFAULT '',
                    ig_user_id TEXT DEFAULT '',
                    ig_username TEXT DEFAULT '',
                    ig_access_token TEXT DEFAULT '',
                    category TEXT DEFAULT '',
                    followers_count INTEGER DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_meta_dest_yt
                    ON meta_destinations(youtube_channel_id);

                CREATE TABLE IF NOT EXISTS meta_publish_records (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    destination_id TEXT DEFAULT '',
                    platform TEXT NOT NULL,
                    format_type TEXT NOT NULL,
                    media_id TEXT DEFAULT '',
                    permalink TEXT DEFAULT '',
                    caption TEXT DEFAULT '',
                    status TEXT DEFAULT 'published',
                    scheduled_publish_at TEXT DEFAULT '',
                    error_text TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_meta_pub_project
                    ON meta_publish_records(project_id, created_at DESC);
                """
            )
            # Safe, race-proof, retryable idempotent migration for existing SQLite databases
            existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(projects)").fetchall()}
            migrations = [
                ("target_channel_id", "TEXT DEFAULT ''"),
                ("target_channel_title", "TEXT DEFAULT ''"),
                ("target_playlist_id", "TEXT DEFAULT ''"),
                ("target_playlist_title", "TEXT DEFAULT ''"),
                ("series_id", "TEXT DEFAULT ''"),
                ("episode_number", "INTEGER DEFAULT 0"),
                ("video_format", "TEXT DEFAULT 'long_and_short'"),
            ]
            for col_name, col_def in migrations:
                if col_name in existing_cols:
                    continue
                for attempt in range(6):
                    try:
                        conn.execute(f"ALTER TABLE projects ADD COLUMN {col_name} {col_def}")
                        existing_cols.add(col_name)
                        break
                    except sqlite3.OperationalError as op_err:
                        err_low = str(op_err).lower()
                        if "duplicate column" in err_low:
                            existing_cols.add(col_name)
                            break
                        if ("locked" in err_low or "busy" in err_low) and attempt < 5:
                            time.sleep(0.25 * (attempt + 1))
                            continue
                        raise

            cp_cols = {r["name"] for r in conn.execute("PRAGMA table_info(channel_profiles)").fetchall()}
            for col_name, col_def in (
                ("default_language", "TEXT DEFAULT ''"),
                ("default_dub_languages", "TEXT DEFAULT ''"),
                ("suggested_name", "TEXT DEFAULT ''"),
                ("suggested_handle", "TEXT DEFAULT ''"),
                ("reference_channels", "TEXT DEFAULT ''"),
                ("default_bgm_preset", "TEXT DEFAULT ''"),
                ("default_voice_id", "TEXT DEFAULT ''"),
                ("default_voice_rate", "TEXT DEFAULT '+4%'"),
                ("default_sfx_profile", "TEXT DEFAULT 'auto'"),
                ("default_video_engine", "TEXT DEFAULT 'code_motion_studio'"),
                ("default_target_minutes", "REAL DEFAULT 7.0"),
                ("default_playlists_json", "TEXT DEFAULT '[]'"),
            ):
                if col_name in cp_cols:
                    continue
                for attempt in range(6):
                    try:
                        conn.execute(f"ALTER TABLE channel_profiles ADD COLUMN {col_name} {col_def}")
                        cp_cols.add(col_name)
                        break
                    except sqlite3.OperationalError as op_err:
                        err_low = str(op_err).lower()
                        if "duplicate column" in err_low:
                            cp_cols.add(col_name)
                            break
                        if ("locked" in err_low or "busy" in err_low) and attempt < 5:
                            time.sleep(0.25 * (attempt + 1))
                            continue
                        raise

    # ------------------------------------------------------------------
    # Series CRUD
    # ------------------------------------------------------------------
    def create_series(
        self,
        title: str,
        premise: str,
        sub_niche: str,
        language_tone: str,
        bible_data: Optional[Dict[str, Any]] = None,
        series_id: Optional[str] = None,
    ) -> str:
        sid = series_id or f"ser_{uuid.uuid4().hex[:10]}"
        now = _utc_now()
        payload = dict(bible_data) if isinstance(bible_data, dict) else {}
        if payload:
            payload["series_id"] = sid
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO series (id, title, premise, sub_niche, language_tone, bible_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sid,
                    title.strip(),
                    (premise or "").strip(),
                    sub_niche.strip(),
                    language_tone.strip(),
                    json.dumps(payload, ensure_ascii=False) if payload else None,
                    now,
                    now,
                ),
            )
        return sid

    def get_series(self, series_id: str) -> Optional[Dict[str, Any]]:
        if not series_id:
            return None
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM series WHERE id = ?", (series_id,)).fetchone()
            if not row:
                return None
            data = dict(row)
            if data.get("bible_json"):
                try:
                    data["bible_data"] = json.loads(data["bible_json"])
                except Exception:
                    data["bible_data"] = None
            else:
                data["bible_data"] = None
            return data

    def list_series(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, premise, sub_niche, language_tone, bible_json, created_at, updated_at
                FROM series
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                if d.get("bible_json"):
                    try:
                        d["bible_data"] = json.loads(d["bible_json"])
                    except Exception:
                        d["bible_data"] = None
                else:
                    d["bible_data"] = None
                out.append(d)
            return out

    def update_series_bible(
        self,
        series_id: str,
        bible_data: Dict[str, Any],
        *,
        title: Optional[str] = None,
        premise: Optional[str] = None,
    ) -> None:
        now = _utc_now()
        fields: List[str] = ["bible_json = ?", "updated_at = ?"]
        payload = dict(bible_data)
        payload["series_id"] = series_id
        values: List[Any] = [json.dumps(payload, ensure_ascii=False), now]
        if title is not None:
            fields.append("title = ?")
            values.append(title.strip())
        if premise is not None:
            fields.append("premise = ?")
            values.append(premise.strip())
        values.append(series_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE series SET {', '.join(fields)} WHERE id = ?", values)

    def delete_series(self, series_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM series WHERE id = ?", (series_id,))

    def list_series_episodes(self, series_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, topic, niche, language_tone, target_minutes, series_id, episode_number,
                       current_step, status, youtube_video_id, youtube_url, created_at, updated_at
                FROM projects
                WHERE series_id = ?
                ORDER BY episode_number ASC, created_at ASC
                """,
                (series_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Channel-Level Persistent Character Lock Vault
    # ------------------------------------------------------------------
    def upsert_channel_character(
        self,
        channel_id: str,
        canonical_slug: str,
        character_name: str,
        *,
        aliases: Optional[List[str]] = None,
        visual_bible: str = "",
        portrait_path: str = "",
        cinema_preset: str = "",
        source_project_id: str = "",
    ) -> Dict[str, Any]:
        cid = (channel_id or "").strip()
        slug = (canonical_slug or "").strip().lower()
        if not cid or not slug:
            raise ValueError("channel_id and canonical_slug are required")
        existing = self.get_channel_character(cid, slug) or {}
        now = _utc_now()
        old_aliases = list(existing.get("aliases") or [])
        merged_aliases: List[str] = []
        seen_a: set = set()
        for a in [character_name, *(aliases or []), *old_aliases]:
            tok = str(a or "").strip().lower()
            if tok and tok not in seen_a:
                seen_a.add(tok)
                merged_aliases.append(tok)
        rec = {
            "channel_id": cid,
            "canonical_slug": slug,
            "character_name": (character_name or existing.get("character_name") or slug).strip(),
            "aliases_json": json.dumps(merged_aliases, ensure_ascii=False),
            "visual_bible": (visual_bible or existing.get("visual_bible") or "").strip(),
            "portrait_path": (portrait_path or existing.get("portrait_path") or "").strip(),
            "cinema_preset": (cinema_preset or existing.get("cinema_preset") or "").strip(),
            "source_project_id": (source_project_id or existing.get("source_project_id") or "").strip(),
            "updated_at": now,
        }
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO channel_characters (
                    channel_id, canonical_slug, character_name, aliases_json,
                    visual_bible, portrait_path, cinema_preset, source_project_id, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(channel_id, canonical_slug) DO UPDATE SET
                    character_name=excluded.character_name,
                    aliases_json=excluded.aliases_json,
                    visual_bible=CASE WHEN length(excluded.visual_bible) > 0 THEN excluded.visual_bible ELSE channel_characters.visual_bible END,
                    portrait_path=CASE WHEN length(excluded.portrait_path) > 0 THEN excluded.portrait_path ELSE channel_characters.portrait_path END,
                    cinema_preset=CASE WHEN length(excluded.cinema_preset) > 0 THEN excluded.cinema_preset ELSE channel_characters.cinema_preset END,
                    source_project_id=CASE WHEN length(excluded.source_project_id) > 0 THEN excluded.source_project_id ELSE channel_characters.source_project_id END,
                    updated_at=excluded.updated_at
                """,
                (
                    rec["channel_id"],
                    rec["canonical_slug"],
                    rec["character_name"],
                    rec["aliases_json"],
                    rec["visual_bible"],
                    rec["portrait_path"],
                    rec["cinema_preset"],
                    rec["source_project_id"],
                    rec["updated_at"],
                ),
            )
        return self.get_channel_character(cid, slug) or rec

    def get_channel_character(self, channel_id: str, canonical_slug: str) -> Optional[Dict[str, Any]]:
        cid = (channel_id or "").strip()
        slug = (canonical_slug or "").strip().lower()
        if not cid or not slug:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM channel_characters WHERE channel_id = ? AND canonical_slug = ?",
                (cid, slug),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            try:
                d["aliases"] = json.loads(d.get("aliases_json") or "[]")
            except Exception:
                d["aliases"] = []
            return d

    def list_channel_characters(self, channel_id: str) -> List[Dict[str, Any]]:
        cid = (channel_id or "").strip()
        if not cid:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM channel_characters WHERE channel_id = ? ORDER BY character_name ASC",
                (cid,),
            ).fetchall()
            out: List[Dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                try:
                    d["aliases"] = json.loads(d.get("aliases_json") or "[]")
                except Exception:
                    d["aliases"] = []
                out.append(d)
            return out

    def find_channel_character(
        self,
        channel_id: str,
        canonical_slug: str,
        tokens: Optional[List[str]] = None,
    ) -> Optional[Dict[str, Any]]:
        direct = self.get_channel_character(channel_id, canonical_slug)
        if direct and direct.get("portrait_path") and Path(str(direct["portrait_path"])).exists():
            return direct
        tok_set = {str(t).strip().lower() for t in (tokens or []) if len(str(t).strip()) >= 4}
        slug_norm = (canonical_slug or "").strip().lower()
        for row in self.list_channel_characters(channel_id):
            pp = str(row.get("portrait_path") or "")
            if not pp or not Path(pp).exists():
                continue
            r_slug = str(row.get("canonical_slug") or "").lower()
            if r_slug == slug_norm:
                return row
            # Avoid colliding `bal_hanuman` with `hanuman` or `bal_krishna` with `krishna`
            if ("bal_" in slug_norm) != ("bal_" in r_slug):
                continue
            aliases = {str(a).strip().lower() for a in (row.get("aliases") or [])}
            aliases.add(str(row.get("character_name") or "").strip().lower())
            if tok_set and any((t in aliases) for t in tok_set):
                return row
        return direct

    def delete_channel_character(self, channel_id: str, canonical_slug: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM channel_characters WHERE channel_id = ? AND canonical_slug = ?",
                ((channel_id or "").strip(), (canonical_slug or "").strip().lower()),
            )

    # ------------------------------------------------------------------
    # Projects CRUD
    # ------------------------------------------------------------------
    def create_project(
        self,
        topic: str,
        niche: str,
        language_tone: str,
        target_minutes: float = 6.0,
        project_id: Optional[str] = None,
        target_channel_id: str = "",
        target_channel_title: str = "",
        target_playlist_id: str = "",
        target_playlist_title: str = "",
        series_id: str = "",
        episode_number: int = 0,
        video_format: str = "long_and_short",
    ) -> str:
        pid = project_id or f"omni_{uuid.uuid4().hex[:10]}"
        now = _utc_now()
        fmt = "short_only" if str(video_format or "").strip() == "short_only" else "long_and_short"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO projects (
                    id, topic, niche, language_tone, target_minutes, video_format,
                    target_channel_id, target_channel_title, target_playlist_id, target_playlist_title,
                    series_id, episode_number,
                    current_step, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'step1_active', ?, ?)
                """,
                (
                    pid,
                    topic.strip(),
                    niche.strip(),
                    language_tone.strip(),
                    float(target_minutes),
                    fmt,
                    (target_channel_id or "").strip(),
                    (target_channel_title or "").strip(),
                    (target_playlist_id or "").strip(),
                    (target_playlist_title or "").strip(),
                    (series_id or "").strip(),
                    int(episode_number or 0),
                    now,
                    now,
                ),
            )
        try:
            from storage.cloud_sync import sync_project_record_async

            sync_project_record_async(self.get_project(pid))
        except Exception:
            pass
        return pid

    def upsert_project_from_cloud(self, rec: Dict[str, Any]) -> bool:
        """Restores a cloud-backed project record into SQLite if missing or newer than local."""
        pid = str(rec.get("id") or "").strip()
        topic = str(rec.get("topic") or "").strip()
        if not pid or not topic:
            return False
        cloud_upd = str(rec.get("updated_at") or _utc_now())
        with self._connect() as conn:
            existing = conn.execute("SELECT updated_at FROM projects WHERE id = ?", (pid,)).fetchone()
            if existing and str(existing["updated_at"] or "") >= cloud_upd:
                return False

            def _to_json_str(data_key: str, json_key: str) -> Optional[str]:
                if rec.get(data_key) is not None:
                    return json.dumps(rec[data_key], ensure_ascii=False)
                val = rec.get(json_key)
                if isinstance(val, str):
                    return val
                if val is not None:
                    return json.dumps(val, ensure_ascii=False)
                return None

            conn.execute(
                """
                INSERT INTO projects (
                    id, topic, niche, language_tone, target_minutes, video_format,
                    target_channel_id, target_channel_title, target_playlist_id, target_playlist_title,
                    series_id, episode_number,
                    current_step, status,
                    agent1_json, agent2_json, agent3_json, agent4_json,
                    youtube_video_id, youtube_url, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    topic=excluded.topic,
                    niche=excluded.niche,
                    language_tone=excluded.language_tone,
                    target_minutes=excluded.target_minutes,
                    video_format=excluded.video_format,
                    target_channel_id=excluded.target_channel_id,
                    target_channel_title=excluded.target_channel_title,
                    target_playlist_id=excluded.target_playlist_id,
                    target_playlist_title=excluded.target_playlist_title,
                    series_id=excluded.series_id,
                    episode_number=excluded.episode_number,
                    current_step=excluded.current_step,
                    status=excluded.status,
                    agent1_json=excluded.agent1_json,
                    agent2_json=excluded.agent2_json,
                    agent3_json=excluded.agent3_json,
                    agent4_json=excluded.agent4_json,
                    youtube_video_id=excluded.youtube_video_id,
                    youtube_url=excluded.youtube_url,
                    updated_at=excluded.updated_at
                """,
                (
                    pid,
                    topic,
                    str(rec.get("niche") or "Education"),
                    str(rec.get("language_tone") or "Hinglish (Spirited Indian Mentor)"),
                    float(rec.get("target_minutes") or 6.0),
                    "short_only" if str(rec.get("video_format") or "").strip() == "short_only" else "long_and_short",
                    str(rec.get("target_channel_id") or ""),
                    str(rec.get("target_channel_title") or ""),
                    str(rec.get("target_playlist_id") or ""),
                    str(rec.get("target_playlist_title") or ""),
                    str(rec.get("series_id") or ""),
                    int(rec.get("episode_number") or 0),
                    int(rec.get("current_step") or 1),
                    str(rec.get("status") or "step1_ready"),
                    _to_json_str("agent1_data", "agent1_json"),
                    _to_json_str("agent2_data", "agent2_json"),
                    _to_json_str("agent3_data", "agent3_json"),
                    _to_json_str("agent4_data", "agent4_json"),
                    rec.get("youtube_video_id"),
                    rec.get("youtube_url"),
                    str(rec.get("created_at") or cloud_upd),
                    cloud_upd,
                ),
            )
        return True

    def get_project(self, project_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not row:
                return None
            data = dict(row)
            for col in ("agent1_json", "agent2_json", "agent3_json", "agent4_json"):
                if data.get(col):
                    try:
                        data[col.replace("_json", "_data")] = json.loads(data[col])
                    except Exception:
                        data[col.replace("_json", "_data")] = None
                else:
                    data[col.replace("_json", "_data")] = None
            return data

    def list_projects(self, limit: int = 25) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, topic, niche, language_tone, target_minutes, video_format, series_id, episode_number,
                       target_channel_id, target_channel_title,
                       current_step, status, youtube_url, created_at, updated_at
                FROM projects
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_active_projects(self, limit: int = 30) -> List[Dict[str, Any]]:
        """Returns only non-published Studio projects for the left sidebar (keeps Published archived per channel)."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, topic, niche, language_tone, target_minutes, video_format, series_id, episode_number,
                       target_channel_id, target_channel_title,
                       current_step, status, youtube_url, created_at, updated_at
                FROM projects
                WHERE LOWER(COALESCE(status, '')) NOT LIKE '%publish%'
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_projects_for_channel(
        self,
        channel_id: str,
        *,
        channel_title: str = "",
        alias_ids: Optional[List[str]] = None,
        limit: int = 80,
    ) -> List[Dict[str, Any]]:
        """
        Returns ALL projects (Published, Video Ready, Script Ready, Plan Ready, Draft) belonging
        to a specific channel, sorted by highest completion stage first, then `updated_at DESC`.
        """
        cid_set = {str(x).strip() for x in ([channel_id] + list(alias_ids or [])) if str(x).strip()}
        title_norm = (channel_title or "").strip().lower()

        def _stage_rank(st: str) -> int:
            s = (st or "").lower()
            if "publish" in s:
                return 0
            if "rendered" in s:
                return 1
            if "step3" in s or "step2" in s:
                return 2
            if "step1_ready" in s:
                return 3
            return 4

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, topic, niche, language_tone, target_minutes, video_format, series_id, episode_number,
                       target_channel_id, target_channel_title,
                       current_step, status, youtube_video_id, youtube_url, created_at, updated_at
                FROM projects
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (max(200, int(limit) * 4),),
            ).fetchall()
            matched: List[Dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                p_cid = str(d.get("target_channel_id") or "").strip()
                p_title = str(d.get("target_channel_title") or "").strip().lower()
                is_match = (p_cid in cid_set) or (
                    bool(title_norm)
                    and bool(p_title)
                    and (p_title == title_norm or title_norm in p_title or p_title in title_norm)
                )
                if not is_match:
                    continue
                d["_stage_rank"] = _stage_rank(str(d.get("status") or ""))
                matched.append(d)
            matched.sort(key=lambda x: (x["_stage_rank"], x.get("updated_at") or ""), reverse=False)
            # Within same stage rank, newest updated first
            matched.sort(key=lambda x: (x["_stage_rank"], -(int("".join(c for c in str(x.get("updated_at") or "")[:19] if c.isdigit()) or 0))))
            return matched[:limit]

    def list_published_projects_for_channel(
        self,
        channel_id: str,
        *,
        channel_title: str = "",
        alias_ids: Optional[List[str]] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """
        Returns all Published Studio projects belonging to a specific channel, enriched with
        their YouTube publish records (Long + Shorts) and Meta (FB/IG) publish records.
        """
        cid_set = {str(x).strip() for x in ([channel_id] + list(alias_ids or [])) if str(x).strip()}
        title_norm = (channel_title or "").strip().lower()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, topic, niche, language_tone, target_minutes, video_format, series_id, episode_number,
                       target_channel_id, target_channel_title,
                       current_step, status, youtube_video_id, youtube_url, created_at, updated_at
                FROM projects
                WHERE LOWER(COALESCE(status, '')) LIKE '%publish%'
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (max(100, int(limit) * 3),),
            ).fetchall()
            matched: List[Dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                p_cid = str(d.get("target_channel_id") or "").strip()
                p_title = str(d.get("target_channel_title") or "").strip().lower()
                is_match = (p_cid in cid_set) or (
                    bool(title_norm) and bool(p_title) and (p_title == title_norm or title_norm in p_title or p_title in title_norm)
                )
                if not is_match:
                    continue
                pub_rows = conn.execute(
                    """
                    SELECT id, video_id, watch_url, studio_url, title, privacy_status, status, created_at
                    FROM publish_records
                    WHERE project_id = ?
                    ORDER BY created_at DESC
                    """,
                    (d["id"],),
                ).fetchall()
                meta_rows = conn.execute(
                    """
                    SELECT id, platform, format_type, media_id, permalink, status, created_at
                    FROM meta_publish_records
                    WHERE project_id = ?
                    ORDER BY created_at DESC
                    """,
                    (d["id"],),
                ).fetchall()
                d["publish_records"] = [dict(pr) for pr in pub_rows]
                d["meta_publish_records"] = [dict(mr) for mr in meta_rows]
                long_url = str(d.get("youtube_url") or "").strip()
                short_urls: List[Dict[str, str]] = []
                for pr in d["publish_records"]:
                    w_url = str(pr.get("watch_url") or "").strip()
                    st_l = str(pr.get("status") or "").lower()
                    if "short" in st_l or "/shorts/" in w_url:
                        if w_url:
                            short_urls.append({"title": str(pr.get("title") or ""), "url": w_url})
                    elif w_url and not long_url:
                        long_url = w_url
                d["published_long_url"] = long_url
                d["published_short_urls"] = short_urls
                matched.append(d)
                if len(matched) >= limit:
                    break
            return matched

    def update_project_stage(
        self,
        project_id: str,
        *,
        current_step: Optional[int] = None,
        status: Optional[str] = None,
        niche: Optional[str] = None,
        language_tone: Optional[str] = None,
        target_minutes: Optional[float] = None,
        video_format: Optional[str] = None,
        agent1_data: Optional[Dict[str, Any]] = None,
        agent2_data: Optional[Dict[str, Any]] = None,
        agent3_data: Optional[Dict[str, Any]] = None,
        agent4_data: Optional[Dict[str, Any]] = None,
        youtube_video_id: Optional[str] = None,
        youtube_url: Optional[str] = None,
        target_channel_id: Optional[str] = None,
        target_channel_title: Optional[str] = None,
        target_playlist_id: Optional[str] = None,
        target_playlist_title: Optional[str] = None,
        series_id: Optional[str] = None,
        episode_number: Optional[int] = None,
    ) -> None:
        fields: List[str] = ["updated_at = ?"]
        values: List[Any] = [_utc_now()]

        if current_step is not None:
            fields.append("current_step = ?")
            values.append(int(current_step))
        if status is not None:
            fields.append("status = ?")
            values.append(status)

        eff_niche = niche or (str(agent1_data.get("niche") or "").strip() if isinstance(agent1_data, dict) else "")
        eff_lang = language_tone or (str(agent1_data.get("language_tone") or "").strip() if isinstance(agent1_data, dict) else "")
        eff_mins = (
            target_minutes
            if target_minutes is not None
            else (agent1_data.get("target_duration_minutes") if isinstance(agent1_data, dict) else None)
        )
        eff_fmt = (
            video_format
            or (str(agent1_data.get("video_format") or "").strip() if isinstance(agent1_data, dict) else "")
        )
        if eff_niche:
            fields.append("niche = ?")
            values.append(eff_niche)
        if eff_lang:
            fields.append("language_tone = ?")
            values.append(eff_lang)
        if eff_mins is not None:
            fields.append("target_minutes = ?")
            values.append(float(eff_mins))
        if eff_fmt in ("long_and_short", "short_only"):
            fields.append("video_format = ?")
            values.append(eff_fmt)

        if agent1_data is not None:
            fields.append("agent1_json = ?")
            values.append(json.dumps(agent1_data, ensure_ascii=False))
        if agent2_data is not None:
            fields.append("agent2_json = ?")
            values.append(json.dumps(agent2_data, ensure_ascii=False))
        if agent3_data is not None:
            fields.append("agent3_json = ?")
            values.append(json.dumps(agent3_data, ensure_ascii=False))
        if agent4_data is not None:
            fields.append("agent4_json = ?")
            values.append(json.dumps(agent4_data, ensure_ascii=False))
        if youtube_video_id is not None:
            fields.append("youtube_video_id = ?")
            values.append(youtube_video_id)
        if youtube_url is not None:
            fields.append("youtube_url = ?")
            values.append(youtube_url)
        if target_channel_id is not None:
            fields.append("target_channel_id = ?")
            values.append(target_channel_id)
        if target_channel_title is not None:
            fields.append("target_channel_title = ?")
            values.append(target_channel_title)
        if target_playlist_id is not None:
            fields.append("target_playlist_id = ?")
            values.append(target_playlist_id)
        if target_playlist_title is not None:
            fields.append("target_playlist_title = ?")
            values.append(target_playlist_title)
        if series_id is not None:
            fields.append("series_id = ?")
            values.append(series_id)
        if episode_number is not None:
            fields.append("episode_number = ?")
            values.append(int(episode_number))

        values.append(project_id)
        with self._connect() as conn:
            conn.execute(f"UPDATE projects SET {', '.join(fields)} WHERE id = ?", values)
        try:
            from storage.cloud_sync import sync_project_record_async

            sync_project_record_async(self.get_project(project_id))
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Generation Queue CRUD (Async Worker Telemetry)
    # ------------------------------------------------------------------
    def clear_project_jobs(self, project_id: str, job_type: Optional[str] = None) -> None:
        with self._connect() as conn:
            if job_type:
                conn.execute(
                    "DELETE FROM generation_queue WHERE project_id = ? AND job_type = ?",
                    (project_id, job_type),
                )
            else:
                conn.execute("DELETE FROM generation_queue WHERE project_id = ?", (project_id,))

    def upsert_job(
        self,
        *,
        job_id: str,
        project_id: str,
        job_type: str,
        label: str,
        scene_index: int = 0,
        status: str = "queued",
        progress_pct: int = 0,
        message: str = "",
        output_path: Optional[str] = None,
        error_text: Optional[str] = None,
    ) -> str:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO generation_queue (
                    job_id, project_id, job_type, scene_index, label,
                    status, progress_pct, message, output_path, error_text,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status = excluded.status,
                    progress_pct = excluded.progress_pct,
                    message = excluded.message,
                    output_path = COALESCE(excluded.output_path, generation_queue.output_path),
                    error_text = excluded.error_text,
                    updated_at = excluded.updated_at
                """,
                (
                    job_id,
                    project_id,
                    job_type,
                    int(scene_index),
                    label,
                    status,
                    int(max(0, min(100, progress_pct))),
                    message,
                    output_path,
                    error_text,
                    now,
                    now,
                ),
            )
        return job_id

    def get_project_jobs(self, project_id: str, job_type: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if job_type:
                rows = conn.execute(
                    """
                    SELECT * FROM generation_queue
                    WHERE project_id = ? AND job_type = ?
                    ORDER BY scene_index ASC, created_at ASC
                    """,
                    (project_id, job_type),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM generation_queue
                    WHERE project_id = ?
                    ORDER BY created_at ASC, scene_index ASC
                    """,
                    (project_id,),
                ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # OAuth Token Persistence
    # ------------------------------------------------------------------
    def save_oauth_token(
        self,
        provider: str,
        token_dict: Dict[str, Any],
        *,
        account_email: str = "",
        channel_id: str = "",
        channel_title: str = "",
        scopes: Optional[List[str]] = None,
    ) -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO oauth_tokens (
                    provider, account_email, channel_id, channel_title,
                    token_json, scopes, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider) DO UPDATE SET
                    account_email = excluded.account_email,
                    channel_id = excluded.channel_id,
                    channel_title = excluded.channel_title,
                    token_json = excluded.token_json,
                    scopes = excluded.scopes,
                    updated_at = excluded.updated_at
                """,
                (
                    provider,
                    account_email,
                    channel_id,
                    channel_title,
                    json.dumps(token_dict, ensure_ascii=False),
                    ",".join(scopes or []),
                    now,
                ),
            )

    def get_oauth_token(self, provider: str = "youtube") -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM oauth_tokens WHERE provider = ?", (provider,)).fetchone()
            if not row:
                return None
            record = dict(row)
            try:
                record["token_dict"] = json.loads(record["token_json"])
            except Exception:
                record["token_dict"] = {}
            return record

    def delete_oauth_token(self, provider: str = "youtube") -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM oauth_tokens WHERE provider = ?", (provider,))

    # ------------------------------------------------------------------
    # Meta (Facebook Pages + Instagram Business) Destinations & History
    # ------------------------------------------------------------------
    def upsert_meta_destination(
        self,
        *,
        dest_id: str,
        label: str,
        youtube_channel_id: str = "",
        fb_page_id: str = "",
        fb_page_name: str = "",
        fb_page_access_token: str = "",
        ig_user_id: str = "",
        ig_username: str = "",
        ig_access_token: str = "",
        category: str = "",
        followers_count: int = 0,
    ) -> str:
        did = (dest_id or "").strip() or f"meta_{uuid.uuid4().hex[:10]}"
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO meta_destinations (
                    id, youtube_channel_id, label,
                    fb_page_id, fb_page_name, fb_page_access_token,
                    ig_user_id, ig_username, ig_access_token,
                    category, followers_count, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    youtube_channel_id = CASE WHEN excluded.youtube_channel_id != '' THEN excluded.youtube_channel_id ELSE meta_destinations.youtube_channel_id END,
                    label = excluded.label,
                    fb_page_id = excluded.fb_page_id,
                    fb_page_name = excluded.fb_page_name,
                    fb_page_access_token = CASE WHEN excluded.fb_page_access_token != '' THEN excluded.fb_page_access_token ELSE meta_destinations.fb_page_access_token END,
                    ig_user_id = CASE WHEN excluded.ig_user_id != '' THEN excluded.ig_user_id ELSE meta_destinations.ig_user_id END,
                    ig_username = CASE WHEN excluded.ig_username != '' THEN excluded.ig_username ELSE meta_destinations.ig_username END,
                    ig_access_token = CASE WHEN excluded.ig_access_token != '' THEN excluded.ig_access_token ELSE meta_destinations.ig_access_token END,
                    category = excluded.category,
                    followers_count = excluded.followers_count,
                    updated_at = excluded.updated_at
                """,
                (
                    did,
                    (youtube_channel_id or "").strip(),
                    (label or fb_page_name or ig_username or did).strip(),
                    (fb_page_id or "").strip(),
                    (fb_page_name or "").strip(),
                    (fb_page_access_token or "").strip(),
                    (ig_user_id or "").strip(),
                    (ig_username or "").strip().lstrip("@"),
                    (ig_access_token or "").strip(),
                    (category or "").strip(),
                    int(followers_count or 0),
                    now,
                ),
            )
        return did

    def map_meta_destination_to_youtube_channel(self, dest_id: str, youtube_channel_id: str) -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                "UPDATE meta_destinations SET youtube_channel_id = ?, updated_at = ? WHERE id = ?",
                ((youtube_channel_id or "").strip(), now, dest_id.strip()),
            )

    def list_meta_destinations(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM meta_destinations ORDER BY updated_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_meta_destination(self, dest_id: str) -> Optional[Dict[str, Any]]:
        if not (dest_id or "").strip():
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM meta_destinations WHERE id = ?",
                (dest_id.strip(),),
            ).fetchone()
            return dict(row) if row else None

    def get_meta_destination_for_youtube_channel(self, youtube_channel_id: str) -> Optional[Dict[str, Any]]:
        cid = (youtube_channel_id or "").strip()
        if not cid:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM meta_destinations WHERE youtube_channel_id = ? ORDER BY updated_at DESC LIMIT 1",
                (cid,),
            ).fetchone()
            return dict(row) if row else None

    def delete_meta_destination(self, dest_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM meta_destinations WHERE id = ?", (dest_id.strip(),))

    def save_meta_publish_record(
        self,
        *,
        project_id: str,
        destination_id: str,
        platform: str,
        format_type: str,
        media_id: str = "",
        permalink: str = "",
        caption: str = "",
        status: str = "published",
        scheduled_publish_at: str = "",
        error_text: str = "",
    ) -> str:
        rid = f"mpub_{uuid.uuid4().hex[:10]}"
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO meta_publish_records (
                    id, project_id, destination_id, platform, format_type,
                    media_id, permalink, caption, status, scheduled_publish_at, error_text, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rid,
                    project_id,
                    destination_id,
                    platform,
                    format_type,
                    media_id,
                    permalink,
                    (caption or "")[:1000],
                    status,
                    scheduled_publish_at or "",
                    (error_text or "")[:1000],
                    now,
                ),
            )
        return rid

    def list_meta_publish_records(self, project_id: Optional[str] = None, limit: int = 40) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if project_id:
                rows = conn.execute(
                    "SELECT * FROM meta_publish_records WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                    (project_id, int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM meta_publish_records ORDER BY created_at DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            return [dict(r) for r in rows]

    def list_youtube_channels(self) -> List[Dict[str, Any]]:
        """Lists ALL unique connected YouTube channels stored in SQLite (`youtube` or `youtube:<channel_id>`)."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM oauth_tokens
                WHERE provider = 'youtube' OR provider LIKE 'youtube:%'
                ORDER BY
                    CASE WHEN channel_id LIKE 'UC%' THEN 0 ELSE 1 END ASC,
                    updated_at DESC
                """
            ).fetchall()
            out: List[Dict[str, Any]] = []
            seen_ids = set()
            seen_refresh = set()
            seen_titles = set()
            for r in rows:
                rec = dict(r)
                try:
                    rec["token_dict"] = json.loads(rec["token_json"])
                except Exception:
                    rec["token_dict"] = {}
                cid = (rec.get("channel_id") or rec["token_dict"].get("connected_channel_id") or "").strip()
                ref_tok = (rec["token_dict"].get("refresh_token") or "").strip()
                title_norm = (rec.get("channel_title") or rec["token_dict"].get("connected_channel_title") or "").strip().lower()
                if cid and cid in seen_ids:
                    continue
                if ref_tok and ref_tok in seen_refresh:
                    continue
                if title_norm and not cid.startswith("UC") and title_norm in seen_titles:
                    continue
                if cid:
                    seen_ids.add(cid)
                if ref_tok:
                    seen_refresh.add(ref_tok)
                if title_norm:
                    seen_titles.add(title_norm)
                rec["resolved_channel_id"] = cid or rec["provider"]
                out.append(rec)
            return out

    def deduplicate_youtube_channels(self) -> int:
        """
        Physically purges redundant duplicate YouTube channel rows from SQLite (same channel_id,
        same refresh_token, or legacy placeholder rows duplicating a real `UC...` channel).
        Returns the number of duplicate rows removed.
        """
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT provider, channel_id, channel_title, token_json, updated_at
                FROM oauth_tokens
                WHERE provider = 'youtube' OR provider LIKE 'youtube:%'
                ORDER BY
                    CASE WHEN channel_id LIKE 'UC%' THEN 0 ELSE 1 END ASC,
                    CASE WHEN provider LIKE 'youtube:UC%' THEN 0 ELSE 1 END ASC,
                    updated_at DESC
                """
            ).fetchall()
            keep_providers = set()
            seen_ids = set()
            seen_refresh = set()
            seen_titles = set()
            to_delete: List[str] = []
            for r in rows:
                prov = r["provider"]
                try:
                    td = json.loads(r["token_json"])
                except Exception:
                    td = {}
                cid = (r["channel_id"] or td.get("connected_channel_id") or "").strip()
                ref_tok = (td.get("refresh_token") or "").strip()
                title_norm = (r["channel_title"] or td.get("connected_channel_title") or "").strip().lower()

                is_dup = False
                if cid and cid in seen_ids:
                    is_dup = True
                elif ref_tok and ref_tok in seen_refresh:
                    is_dup = True
                elif title_norm and not cid.startswith("UC") and title_norm in seen_titles:
                    is_dup = True

                if is_dup:
                    to_delete.append(prov)
                else:
                    keep_providers.add(prov)
                    if cid:
                        seen_ids.add(cid)
                    if ref_tok:
                        seen_refresh.add(ref_tok)
                    if title_norm:
                        seen_titles.add(title_norm)

            for prov in to_delete:
                conn.execute("DELETE FROM oauth_tokens WHERE provider = ?", (prov,))
            return len(to_delete)

    def get_youtube_channel(self, channel_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Fetches a specific connected YouTube channel by `channel_id` (or first connected channel if omitted)."""
        channels = self.list_youtube_channels()
        if not channels:
            return None
        if not channel_id:
            return channels[0]
        target = channel_id.strip()
        for ch in channels:
            if ch.get("channel_id") == target or ch.get("provider") == f"youtube:{target}" or ch.get("provider") == target:
                return ch
        return None

    def delete_youtube_channel(self, channel_id: str) -> None:
        target = (channel_id or "").strip()
        if not target:
            return
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM oauth_tokens WHERE channel_id = ? OR provider = ? OR provider = ?",
                (target, f"youtube:{target}", target),
            )

    # ------------------------------------------------------------------
    # Publish Records CRUD
    # ------------------------------------------------------------------
    def upsert_publish_record(
        self,
        *,
        record_id: str,
        project_id: str,
        title: str,
        privacy_status: str,
        scheduled_publish_at: Optional[str] = None,
        playlist_id: Optional[str] = None,
        video_id: Optional[str] = None,
        studio_url: Optional[str] = None,
        watch_url: Optional[str] = None,
        upload_progress_pct: int = 0,
        status: str = "uploading",
        error_text: Optional[str] = None,
    ) -> str:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO publish_records (
                    id, project_id, video_id, studio_url, watch_url,
                    title, privacy_status, scheduled_publish_at, playlist_id,
                    upload_progress_pct, status, error_text, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    video_id = COALESCE(excluded.video_id, publish_records.video_id),
                    studio_url = COALESCE(excluded.studio_url, publish_records.studio_url),
                    watch_url = COALESCE(excluded.watch_url, publish_records.watch_url),
                    upload_progress_pct = excluded.upload_progress_pct,
                    status = excluded.status,
                    error_text = excluded.error_text,
                    updated_at = excluded.updated_at
                """,
                (
                    record_id,
                    project_id,
                    video_id,
                    studio_url,
                    watch_url,
                    title,
                    privacy_status,
                    scheduled_publish_at,
                    playlist_id,
                    int(max(0, min(100, upload_progress_pct))),
                    status,
                    error_text,
                    now,
                    now,
                ),
            )
        return record_id

    def get_publish_records(self, project_id: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if project_id:
                rows = conn.execute(
                    "SELECT * FROM publish_records WHERE project_id = ? ORDER BY updated_at DESC LIMIT ?",
                    (project_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM publish_records ORDER BY updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Daily API Spend Tracking & Studio Settings (Budget Throttle)
    # ------------------------------------------------------------------
    def record_api_spend(
        self,
        project_id: str,
        operation: str,
        estimated_usd: float,
        *,
        model: str = "",
    ) -> float:
        """Records an estimated paid AI API call (USD) for today's UTC date and returns updated daily total."""
        amt = max(0.0, float(estimated_usd))
        now = _utc_now()
        today = now[:10]
        with self._connect() as conn:
            if amt > 0.0:
                conn.execute(
                    """
                    INSERT INTO api_spend_log (date_utc, project_id, operation, model, estimated_usd, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (today, (project_id or "").strip(), operation.strip(), (model or "").strip(), amt, now),
                )
            row = conn.execute(
                "SELECT COALESCE(SUM(estimated_usd), 0.0) AS total FROM api_spend_log WHERE date_utc = ?",
                (today,),
            ).fetchone()
            return round(float(row["total"] if row else 0.0), 4)

    def get_daily_spend_usd(self, date_utc: Optional[str] = None) -> float:
        target_day = (date_utc or _utc_now()[:10]).strip()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(estimated_usd), 0.0) AS total FROM api_spend_log WHERE date_utc = ?",
                (target_day,),
            ).fetchone()
            return round(float(row["total"] if row else 0.0), 4)

    def get_daily_spend_breakdown(self, date_utc: Optional[str] = None) -> List[Dict[str, Any]]:
        target_day = (date_utc or _utc_now()[:10]).strip()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT operation, COUNT(*) AS calls, ROUND(SUM(estimated_usd), 3) AS total_usd
                FROM api_spend_log
                WHERE date_utc = ?
                GROUP BY operation
                ORDER BY total_usd DESC
                """,
                (target_day,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_setting(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM studio_settings WHERE key = ?", (key.strip(),)).fetchone()
            return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO studio_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key.strip(), str(value), now),
            )

    # ------------------------------------------------------------------
    # Channel Branding Profiles & Monthly Strategy Calendar
    # ------------------------------------------------------------------
    def get_channel_profile(self, channel_id: str) -> Optional[Dict[str, Any]]:
        cid = (channel_id or "").strip()
        if not cid:
            return None
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM channel_profiles WHERE channel_id = ?", (cid,)).fetchone()
            return dict(row) if row else None

    def list_channel_profiles(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM channel_profiles ORDER BY updated_at DESC, channel_title ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_channel_profile(self, channel_id: str, **fields: Any) -> Dict[str, Any]:
        cid = (channel_id or "").strip()
        if not cid:
            raise ValueError("channel_id is required")
        existing = self.get_channel_profile(cid) or {}
        now = _utc_now()
        raw_dubs = fields.get("default_dub_languages", existing.get("default_dub_languages", ""))
        if isinstance(raw_dubs, (list, tuple)):
            dubs_str = json.dumps([str(x).strip() for x in raw_dubs if str(x).strip()])
        else:
            dubs_str = str(raw_dubs or "")
        raw_pls = fields.get("default_playlists_json", existing.get("default_playlists_json", "[]"))
        if isinstance(raw_pls, (list, tuple, dict)):
            pls_str = json.dumps(raw_pls, ensure_ascii=False)
        else:
            pls_str = str(raw_pls or "[]")
        rec = {
            "channel_id": cid,
            "channel_title": str(fields.get("channel_title", existing.get("channel_title", "")) or ""),
            "suggested_name": str(fields.get("suggested_name", existing.get("suggested_name", "")) or ""),
            "suggested_handle": str(fields.get("suggested_handle", existing.get("suggested_handle", "")) or ""),
            "reference_channels": str(fields.get("reference_channels", existing.get("reference_channels", "")) or ""),
            "description": str(fields.get("description", existing.get("description", "")) or ""),
            "keywords": str(fields.get("keywords", existing.get("keywords", "")) or ""),
            "country": str(fields.get("country", existing.get("country", "IN")) or "IN"),
            "default_niche": str(fields.get("default_niche", existing.get("default_niche", "")) or ""),
            "default_language": str(fields.get("default_language", existing.get("default_language", "")) or ""),
            "default_dub_languages": dubs_str,
            "default_bgm_preset": str(fields.get("default_bgm_preset", existing.get("default_bgm_preset", "")) or ""),
            "default_voice_id": str(fields.get("default_voice_id", existing.get("default_voice_id", "")) or ""),
            "default_voice_rate": str(fields.get("default_voice_rate", existing.get("default_voice_rate", "+4%")) or "+4%"),
            "default_sfx_profile": str(fields.get("default_sfx_profile", existing.get("default_sfx_profile", "auto")) or "auto"),
            "default_video_engine": str(fields.get("default_video_engine", existing.get("default_video_engine", "code_motion_studio")) or "code_motion_studio"),
            "default_target_minutes": float(fields.get("default_target_minutes", existing.get("default_target_minutes", 7.0)) or 7.0),
            "default_playlists_json": pls_str,
            "profile_pic_path": str(fields.get("profile_pic_path", existing.get("profile_pic_path", "")) or ""),
            "banner_path": str(fields.get("banner_path", existing.get("banner_path", "")) or ""),
            "weekly_long_goal": max(0, int(fields.get("weekly_long_goal", existing.get("weekly_long_goal", 1)) or 1)),
            "weekly_shorts_goal": max(0, int(fields.get("weekly_shorts_goal", existing.get("weekly_shorts_goal", 10)) or 10)),
            "updated_at": now,
        }
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO channel_profiles (
                    channel_id, channel_title, suggested_name, suggested_handle, reference_channels,
                    description, keywords, country,
                    default_niche, default_language, default_dub_languages,
                    default_bgm_preset, default_voice_id, default_voice_rate,
                    default_sfx_profile, default_video_engine, default_target_minutes,
                    default_playlists_json, profile_pic_path, banner_path,
                    weekly_long_goal, weekly_shorts_goal, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(channel_id) DO UPDATE SET
                    channel_title=excluded.channel_title,
                    suggested_name=excluded.suggested_name,
                    suggested_handle=excluded.suggested_handle,
                    reference_channels=excluded.reference_channels,
                    description=excluded.description,
                    keywords=excluded.keywords,
                    country=excluded.country,
                    default_niche=excluded.default_niche,
                    default_language=excluded.default_language,
                    default_dub_languages=excluded.default_dub_languages,
                    default_bgm_preset=excluded.default_bgm_preset,
                    default_voice_id=excluded.default_voice_id,
                    default_voice_rate=excluded.default_voice_rate,
                    default_sfx_profile=excluded.default_sfx_profile,
                    default_video_engine=excluded.default_video_engine,
                    default_target_minutes=excluded.default_target_minutes,
                    default_playlists_json=excluded.default_playlists_json,
                    profile_pic_path=excluded.profile_pic_path,
                    banner_path=excluded.banner_path,
                    weekly_long_goal=excluded.weekly_long_goal,
                    weekly_shorts_goal=excluded.weekly_shorts_goal,
                    updated_at=excluded.updated_at
                """,
                (
                    rec["channel_id"],
                    rec["channel_title"],
                    rec["suggested_name"],
                    rec["suggested_handle"],
                    rec["reference_channels"],
                    rec["description"],
                    rec["keywords"],
                    rec["country"],
                    rec["default_niche"],
                    rec["default_language"],
                    rec["default_dub_languages"],
                    rec["default_bgm_preset"],
                    rec["default_voice_id"],
                    rec["default_voice_rate"],
                    rec["default_sfx_profile"],
                    rec["default_video_engine"],
                    rec["default_target_minutes"],
                    rec["default_playlists_json"],
                    rec["profile_pic_path"],
                    rec["banner_path"],
                    rec["weekly_long_goal"],
                    rec["weekly_shorts_goal"],
                    rec["updated_at"],
                ),
            )
        return rec

    # ------------------------------------------------------------------
    # Channel Video To-Do Queue & Playlists
    # ------------------------------------------------------------------
    def list_channel_todos(
        self,
        channel_id: str,
        *,
        status: Optional[str] = None,
        playlist_name: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        cid = (channel_id or "").strip()
        if not cid:
            return []
        clauses = ["channel_id = ?"]
        vals: List[Any] = [cid]
        if status and status.strip().lower() != "all":
            clauses.append("status = ?")
            vals.append(status.strip().lower())
        if playlist_name and playlist_name.strip().lower() != "all":
            clauses.append("playlist_name = ?")
            vals.append(playlist_name.strip())
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM channel_todo_items
                WHERE {' AND '.join(clauses)}
                ORDER BY priority_order ASC, created_at ASC
                """,
                tuple(vals),
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_channel_todo(
        self,
        *,
        todo_id: Optional[str] = None,
        channel_id: str,
        playlist_name: str = "",
        title: str,
        content_type: str = "long",
        target_minutes: float = 7.0,
        priority_order: int = 0,
        status: str = "todo",
        project_id: str = "",
        youtube_video_id: str = "",
        notes: str = "",
    ) -> str:
        tid = (todo_id or "").strip() or f"todo_{uuid.uuid4().hex[:10]}"
        now = _utc_now()
        norm_type = "short" if (content_type or "").strip().lower() == "short" else "long"
        norm_status = (status or "todo").strip().lower()
        if norm_status not in ("todo", "in_progress", "done", "skipped"):
            norm_status = "todo"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO channel_todo_items (
                    id, channel_id, playlist_name, title, content_type,
                    target_minutes, priority_order, status, project_id,
                    youtube_video_id, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    playlist_name=excluded.playlist_name,
                    title=excluded.title,
                    content_type=excluded.content_type,
                    target_minutes=excluded.target_minutes,
                    priority_order=excluded.priority_order,
                    status=excluded.status,
                    project_id=excluded.project_id,
                    youtube_video_id=excluded.youtube_video_id,
                    notes=excluded.notes,
                    updated_at=excluded.updated_at
                """,
                (
                    tid,
                    channel_id.strip(),
                    (playlist_name or "").strip(),
                    (title or "").strip(),
                    norm_type,
                    float(target_minutes or (0.75 if norm_type == "short" else 7.0)),
                    int(priority_order or 0),
                    norm_status,
                    (project_id or "").strip(),
                    (youtube_video_id or "").strip(),
                    (notes or "").strip(),
                    now,
                    now,
                ),
            )
        return tid

    def update_channel_todo_status(
        self,
        todo_id: str,
        status: str,
        *,
        project_id: Optional[str] = None,
        youtube_video_id: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> bool:
        norm_status = (status or "todo").strip().lower()
        if norm_status not in ("todo", "in_progress", "done", "skipped"):
            raise ValueError(f"Unsupported todo status: {status}")
        now = _utc_now()
        sets = ["status = ?", "updated_at = ?"]
        vals: List[Any] = [norm_status, now]
        for col, v in (("project_id", project_id), ("youtube_video_id", youtube_video_id), ("notes", notes)):
            if v is not None:
                sets.append(f"{col} = ?")
                vals.append(str(v).strip())
        vals.append(todo_id.strip())
        with self._connect() as conn:
            cur = conn.execute(f"UPDATE channel_todo_items SET {', '.join(sets)} WHERE id = ?", tuple(vals))
            return cur.rowcount > 0

    def delete_channel_todo(self, todo_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM channel_todo_items WHERE id = ?", (todo_id.strip(),))
            return cur.rowcount > 0

    def list_channel_calendar_slots(self, channel_id: str, month_key: str) -> List[Dict[str, Any]]:
        cid = (channel_id or "").strip()
        mk = (month_key or "").strip()
        if not cid or not mk:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM channel_calendar_slots
                WHERE channel_id = ? AND month_key = ?
                ORDER BY scheduled_date ASC, scheduled_time_ist ASC, content_type ASC, created_at ASC
                """,
                (cid, mk),
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_channel_calendar_slot(
        self,
        *,
        slot_id: Optional[str] = None,
        channel_id: str,
        month_key: str,
        scheduled_date: str,
        scheduled_time_ist: str = "18:30",
        content_type: str = "short",
        title_idea: str = "",
        status: str = "planned",
        project_id: str = "",
        youtube_video_id: str = "",
        youtube_url: str = "",
        notes: str = "",
    ) -> str:
        sid = (slot_id or "").strip() or f"cal_{uuid.uuid4().hex[:10]}"
        now = _utc_now()
        norm_type = "long" if (content_type or "").strip().lower() == "long" else "short"
        norm_status = (status or "planned").strip().lower()
        if norm_status not in ("planned", "published", "skipped"):
            norm_status = "planned"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO channel_calendar_slots (
                    id, channel_id, month_key, scheduled_date, scheduled_time_ist,
                    content_type, title_idea, status, project_id,
                    youtube_video_id, youtube_url, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    scheduled_date=excluded.scheduled_date,
                    scheduled_time_ist=excluded.scheduled_time_ist,
                    content_type=excluded.content_type,
                    title_idea=excluded.title_idea,
                    status=excluded.status,
                    project_id=excluded.project_id,
                    youtube_video_id=excluded.youtube_video_id,
                    youtube_url=excluded.youtube_url,
                    notes=excluded.notes,
                    updated_at=excluded.updated_at
                """,
                (
                    sid,
                    channel_id.strip(),
                    month_key.strip(),
                    scheduled_date.strip(),
                    scheduled_time_ist.strip(),
                    norm_type,
                    title_idea.strip(),
                    norm_status,
                    project_id.strip(),
                    youtube_video_id.strip(),
                    youtube_url.strip(),
                    notes.strip(),
                    now,
                    now,
                ),
            )
        return sid

    def update_calendar_slot_status(
        self,
        slot_id: str,
        status: str,
        *,
        title_idea: Optional[str] = None,
        project_id: Optional[str] = None,
        youtube_video_id: Optional[str] = None,
        youtube_url: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> bool:
        norm_status = (status or "planned").strip().lower()
        if norm_status not in ("planned", "published", "skipped"):
            raise ValueError(f"Unsupported calendar status: {status}")
        now = _utc_now()
        sets = ["status = ?", "updated_at = ?"]
        vals: List[Any] = [norm_status, now]
        for col, v in (
            ("title_idea", title_idea),
            ("project_id", project_id),
            ("youtube_video_id", youtube_video_id),
            ("youtube_url", youtube_url),
            ("notes", notes),
        ):
            if v is not None:
                sets.append(f"{col} = ?")
                vals.append(str(v).strip())
        vals.append(slot_id.strip())
        with self._connect() as conn:
            cur = conn.execute(f"UPDATE channel_calendar_slots SET {', '.join(sets)} WHERE id = ?", tuple(vals))
            return cur.rowcount > 0

    def delete_planned_calendar_slots(self, channel_id: str, month_key: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM channel_calendar_slots WHERE channel_id = ? AND month_key = ? AND status = 'planned'",
                (channel_id.strip(), month_key.strip()),
            )
            return int(cur.rowcount or 0)

    def auto_mark_calendar_slot_published(
        self,
        channel_id: str,
        content_type: str,
        *,
        title: str = "",
        youtube_video_id: str = "",
        youtube_url: str = "",
        project_id: str = "",
        published_date_iso: Optional[str] = None,
    ) -> Optional[str]:
        """
        Finds the closest `planned` slot of `content_type` ('long' or 'short') in the target
        channel's month and marks it `published`, or creates a published log slot if none existed.
        """
        cid = (channel_id or "").strip()
        if not cid:
            return None
        norm_type = "long" if (content_type or "").strip().lower() == "long" else "short"
        date_str = (published_date_iso or _utc_now()[:10]).strip()[:10]
        month_key = date_str[:7]
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id FROM channel_calendar_slots
                WHERE channel_id = ? AND month_key = ? AND content_type = ? AND status = 'planned'
                ORDER BY ABS(julianday(scheduled_date) - julianday(?)) ASC, scheduled_time_ist ASC
                LIMIT 1
                """,
                (cid, month_key, norm_type, date_str),
            ).fetchone()
        if row:
            sid = str(row["id"])
            self.update_calendar_slot_status(
                sid,
                "published",
                title_idea=title[:140] if title else None,
                project_id=project_id,
                youtube_video_id=youtube_video_id,
                youtube_url=youtube_url,
            )
            return sid
        return self.upsert_channel_calendar_slot(
            channel_id=cid,
            month_key=month_key,
            scheduled_date=date_str,
            scheduled_time_ist="18:30" if norm_type == "long" else "19:30",
            content_type=norm_type,
            title_idea=title[:140] if title else ("Long Video" if norm_type == "long" else "Viral Short"),
            status="published",
            project_id=project_id,
            youtube_video_id=youtube_video_id,
            youtube_url=youtube_url,
        )


_DB_SINGLETON: Optional[OmniDatabase] = None
_DB_SINGLETON_LOCK = threading.Lock()


def get_db() -> OmniDatabase:
    global _DB_SINGLETON
    if _DB_SINGLETON is None:
        with _DB_SINGLETON_LOCK:
            if _DB_SINGLETON is None:
                _DB_SINGLETON = OmniDatabase()
    return _DB_SINGLETON

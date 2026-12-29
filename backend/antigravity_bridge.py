"""
OMNI STUDIO — Antigravity Workflow Fallback & Dispatch Bridge (`backend/antigravity_bridge.py`)
===============================================================================================
Connects the local Streamlit App (`app.py`) cleanly to Antigravity Ultra (`Gemini Neon (XHigh)`)
using only documented, sanctioned interfaces:

  1. Live Direct Dispatch via Antigravity's documented `ConversationService` Connect HTTP+JSON API
     (`http://$ANTIGRAVITY_LS_ADDRESS/product.v1.ConversationService/CreateConversation` with
     `x-antigravity-csrf-token: $ANTIGRAVITY_CSRF_TOKEN`) when those credentials are provided via
     environment variables or saved by the user in Studio Settings.
  2. Clean Local Handoff when running standalone outside an Antigravity shell: persists the
     structured job to `storage/antigravity_dispatch_queue.json`, copies the exact `Gemini Neon (XHigh)`
     workflow prompt to clipboard (`pbcopy` on macOS), and optionally focuses Antigravity.app so the
     user can paste (`Cmd+V`) and run immediately with zero manual setup.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

logger = logging.getLogger("omni_studio.antigravity_bridge")

_REPO_ROOT = Path(__file__).resolve().parent.parent
_QUEUE_FILE = _REPO_ROOT / "storage" / "antigravity_dispatch_queue.json"
ANTIGRAVITY_FRONTIER_MODEL = "Gemini Neon (XHigh)"


def resolve_antigravity_api_config(db: Any = None) -> Tuple[str, str, str]:
    """
    Returns `(ls_address, csrf_token, project_id)` strictly from documented environment variables
    or explicit user-saved SQLite settings. Never probes undocumented daemon files.
    """
    addr = os.getenv("ANTIGRAVITY_LS_ADDRESS", "").strip()
    token = os.getenv("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    proj_id = os.getenv("ANTIGRAVITY_PROJECT_ID", "").strip()
    if db is not None:
        try:
            addr = addr or str(db.get_setting("antigravity_ls_address", "") or "").strip()
            token = token or str(db.get_setting("antigravity_csrf_token", "") or "").strip()
            proj_id = proj_id or str(db.get_setting("antigravity_project_id", "") or "").strip()
        except Exception:
            pass
    return addr, token, proj_id


def is_antigravity_live_api_configured(db: Any = None) -> bool:
    addr, token, _pid = resolve_antigravity_api_config(db)
    return bool(addr and token)


def build_antigravity_prompt(action: str, payload: Optional[Dict[str, Any]] = None) -> Tuple[str, str]:
    """Builds a crisp `(title, prompt)` pair invoking the exact Antigravity skill/workflow on Gemini Neon (XHigh)."""
    p = payload or {}
    act = (action or "produce").strip().lower()
    ch = str(p.get("channel") or p.get("channel_title") or "").strip()
    topic = str(p.get("topic") or "").strip()
    pid = str(p.get("project_id") or "").strip()
    fmt = str(p.get("video_format") or "long_and_short").strip()
    mins = float(p.get("minutes") or 6.5)

    if act == "produce":
        title = f"Produce: {ch or 'Omni Studio'} — {topic[:42] or 'Next Queued Video'}"
        is_dg = "dharma" in ch.lower() or "धर्म" in ch
        hero_model = "Omni 1.2 Flash" if is_dg else "Veo 3.1 - Lite"
        hero_scenes = "hook,dialogue,climax" if is_dg else "hook,climax"
        args_obj: Dict[str, Any] = {
            "channel": ch or "DharmaGatha",
            "minutes": mins,
            "format": fmt,
            "hero_mode": str(p.get("hero_mode") or "hybrid"),
            "hero_model": hero_model,
            "hero_scenes": hero_scenes,
            "extra_shorts": int(p.get("extra_shorts") if p.get("extra_shorts") is not None else 2),
            "tts": "gemini_tts",
            "lyria": "on",
            "localize": str(p.get("localize") or "on"),
            "publish_privacy": "",
        }
        if topic:
            args_obj["topic"] = topic
        if p.get("todo_id"):
            args_obj["todo_id"] = str(p["todo_id"])
        if p.get("playlist"):
            args_obj["playlist"] = str(p["playlist"])
        if p.get("series_id"):
            args_obj["series_id"] = str(p["series_id"])
        prompt = (
            f"Use the `omni-studio-producer` skill to produce this video via `run_workflow` with "
            f"`/Users/shivprakash/.gemini/config/plugins/omni-studio-producer/workflows/produce_video.py` "
            f"(strictly locked to `Gemini Neon (XHigh)` + `gemini-3.8-flash-tts`, zero Edge-TTS):\n\n"
            f"```json\n{json.dumps(args_obj, ensure_ascii=False, indent=2)}\n```\n\n"
            f"Inspect proof frames + thumbnail visually before presenting the finished video."
        )
        return title, prompt

    if act == "publish_all":
        ch_note = f" for channel '{ch}'" if ch else " across all channels"
        meta_flag = " (--meta-only)" if p.get("meta_only") else ""
        title = f"Publish All{meta_flag}: {ch or 'All Channels'}"
        prompt = (
            f"Run `/publish all` using the `omni-global-publisher` skill{ch_note}{meta_flag}: "
            f"1) dry run (`publish-all --dry-run`), 2) fill any missing regional packs via `produce_dubs.py` "
            f"(`Gemini Neon (XHigh)` + `gemini-3.8-flash-tts`), 3) upload to YouTube & Meta (`publish-all`), "
            f"4) run hardened verified `studio-upload` + `studio-link-shorts`, and 5) report results."
        )
        return title, prompt

    if act == "dub":
        title = f"Regional Dub Pack: {pid or topic[:36]}"
        prompt = (
            f"Use `run_workflow` with `/Users/shivprakash/.gemini/config/plugins/omni-studio-producer/workflows/produce_dubs.py` "
            f"(`Gemini Neon (XHigh)` + `gemini-3.8-flash-tts`) for `project_id`: `{pid}`"
            + (f" (`force: true`)" if p.get("force") else "")
            + "."
        )
        return title, prompt

    if act == "trends":
        title = f"Trend Research: {ch or 'All 5 Channels'}"
        focus = str(p.get("focus_hint") or "").strip()
        prompt = (
            f"Use the `omni-channel-trend-researcher` skill (locked to `Gemini Neon (XHigh)`) to research live "
            f"high-CTR, high-RPM topics for {ch or 'all 5 OmniCreator Studio channels'}"
            + (f" focusing on: {focus}" if focus else "")
            + ", deduplicate against `storage/omni_studio.db`, and offer to push top picks to the To-Do queue."
        )
        return title, prompt

    if act == "branding":
        title = f"Channel Branding Kit: {ch or 'Channel'}"
        prompt = (
            f"Use `run_workflow` with `/Users/shivprakash/.gemini/config/plugins/omni-studio-producer/workflows/produce_branding.py` "
            f"(`Gemini Neon (XHigh)` + 0-credit Flow 2K Nano Banana) to generate Bio, SEO Keywords, 1:1 Avatar, and 16:9 Banner "
            f"for channel `{ch}` (tweak: `{p.get('tweak', '')}`)."
        )
        return title, prompt

    if act == "series":
        title = f"Series Bible: {topic[:40] or ch}"
        prompt = (
            f"Use the `omni-studio-producer` skill (`Gemini Neon (XHigh)`) to design a full Series Bible with locked cast "
            f"portraits and world rules for `{topic}` on channel `{ch}` and save it via `backend/omni_cli.py series-save`."
        )
        return title, prompt

    if act == "mine_reels":
        title = f"Viral Reel Miner: {pid or topic[:36]}"
        prompt = (
            f"Use the `omni-studio-producer` skill (`Gemini Neon (XHigh)`) to mine top viral 45-second vertical Reels/Shorts "
            f"from `{p.get('source_path') or pid}` via `backend/omni_cli.py mine-reels`."
        )
        return title, prompt

    title = f"Omni Studio Task: {act}"
    prompt = f"Run OmniCreator Studio task `{act}` with payload:\n```json\n{json.dumps(p, ensure_ascii=False, indent=2)}\n```"
    return title, prompt


def _append_dispatch_queue(entry: Dict[str, Any]) -> Path:
    _QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    items: List[Dict[str, Any]] = []
    if _QUEUE_FILE.is_file():
        try:
            raw = json.loads(_QUEUE_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                items = raw
        except Exception:
            items = []
    items.insert(0, entry)
    items = items[:50]
    _QUEUE_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    return _QUEUE_FILE


def list_recent_antigravity_dispatches(limit: int = 10) -> List[Dict[str, Any]]:
    if not _QUEUE_FILE.is_file():
        return []
    try:
        raw = json.loads(_QUEUE_FILE.read_text(encoding="utf-8"))
        return raw[:limit] if isinstance(raw, list) else []
    except Exception:
        return []


def _copy_to_clipboard(text: str) -> bool:
    if sys.platform == "darwin" and shutil.which("pbcopy"):
        try:
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True, timeout=3)
            return True
        except Exception:
            return False
    return False


def open_antigravity_desktop_app() -> bool:
    if sys.platform == "darwin" and Path("/Applications/Antigravity.app").exists():
        try:
            subprocess.Popen(["open", "-a", "Antigravity"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:
            return False
    return False


def dispatch_to_antigravity(
    action: str,
    payload: Optional[Dict[str, Any]] = None,
    *,
    reason: str = "",
    open_app: bool = False,
    db: Any = None,
) -> Dict[str, Any]:
    """
    Routes a production, publishing, localization, trend, branding, or series job to Antigravity
    (`Gemini Neon (XHigh)`):
      1. If `ANTIGRAVITY_LS_ADDRESS` + `ANTIGRAVITY_CSRF_TOKEN` are available, directly calls
         `ConversationService/CreateConversation` to start the Antigravity workflow immediately.
      2. Otherwise saves the job to `storage/antigravity_dispatch_queue.json`, copies the ready-to-run
         prompt to clipboard (`pbcopy`), and optionally activates Antigravity.app for 1-paste launch.
    """
    title, prompt = build_antigravity_prompt(action, payload)
    job_id = f"agy_{uuid.uuid4().hex[:10]}"
    addr, token, proj_id = resolve_antigravity_api_config(db)

    conv_id = ""
    live_err = ""
    if addr and token:
        url = f"http://{addr.replace('http://', '').replace('https://', '').rstrip('/')}/product.v1.ConversationService/CreateConversation"
        body: Dict[str, Any] = {
            "title": title,
            "model": ANTIGRAVITY_FRONTIER_MODEL,
            "tags": ["omni-studio-app", f"action:{action}"],
            "prompt": [{"text": prompt}],
        }
        if proj_id:
            body["projectId"] = proj_id
        try:
            resp = requests.post(
                url,
                headers={
                    "Content-Type": "application/json",
                    "Connect-Protocol-Version": "1",
                    "x-antigravity-csrf-token": token,
                },
                json=body,
                timeout=8.0,
            )
            if resp.status_code == 200:
                data = resp.json() or {}
                conv_id = str((data.get("conversation") or {}).get("id") or "")
            else:
                live_err = f"HTTP {resp.status_code}: {resp.text[:160]}"
        except Exception as exc:
            live_err = str(exc)[:180]

    copied = False
    opened = False
    if not conv_id:
        copied = _copy_to_clipboard(prompt)
        if open_app:
            opened = open_antigravity_desktop_app()

    record = {
        "id": job_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "title": title,
        "model": ANTIGRAVITY_FRONTIER_MODEL,
        "mode": "antigravity_live_conversation" if conv_id else "antigravity_handoff",
        "conversation_id": conv_id,
        "reason": reason[:240],
        "prompt": prompt,
        "payload": payload or {},
    }
    q_path = _append_dispatch_queue(record)

    if conv_id:
        msg = f"Dispatched live to Antigravity ({ANTIGRAVITY_FRONTIER_MODEL}) — Conversation `{conv_id}` is now running!"
    else:
        clip_note = " Prompt copied to clipboard — press ⌘V in Antigravity to run." if copied else " Copy the prompt below into Antigravity."
        msg = f"Queued for Antigravity Workflow ({ANTIGRAVITY_FRONTIER_MODEL}).{clip_note}"
        if live_err:
            msg += f" (Live API note: {live_err})"

    return {
        "ok": True,
        "job_id": job_id,
        "mode": record["mode"],
        "conversation_id": conv_id,
        "title": title,
        "model": ANTIGRAVITY_FRONTIER_MODEL,
        "prompt": prompt,
        "clipboard_copied": copied,
        "app_opened": opened,
        "queue_path": str(q_path),
        "live_error": live_err,
        "message": msg,
    }

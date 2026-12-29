"""
OMNI STUDIO — Local Google Flow MCP Bridge (`backend/flow_mcp_bridge.py`)
=========================================================================
Connects local OMNI STUDIO runs directly to a running `GTAI-1/flow-mcp`
instance over its authenticated localhost JSON API (`http://127.0.0.1:8787`),
automating the entire 4-Phase Google Flow pipeline:

  Phase 1: Sync locked `@Characters` from `Agent1Output.character_bible`
  Phase 2: Queue PG-13 sanitized 16:9 video scenes in strict order, polling
           progress & attaching each finished `.mp4` directly to Step 2 scenes
  Phase 3: Auto-sew completed 16:9 clips into `flow_sewn_master_16x9.mp4`
           (via `flow-mcp /api/assemble` with local FFmpeg fallback) + optional
           native 9:16 Hook Short clips (`flow_short_9x16_01..02.mp4`)
  Phase 4: Optional 16:9 + 9:16 Thumbnails (`flow_thumb_16x9.png`,
           `flow_thumb_9x16.png`) via Nano Banana

Cloud-safe by design: on Streamlit Community Cloud / headless Docker where no
local `flow-mcp` process exists, `probe_flow_mcp()` returns cleanly in <1.5s
with zero errors and zero extra dependencies.
"""

from __future__ import annotations

import logging
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import requests

from backend.config import (
    _clean_flow_ambient_sound_cue,
    _scrub_camera_gear_and_anachronisms,
    build_cinematic_video_prompt,
    canonical_character_slug,
    detect_scene_characters,
    format_flow_agent_memory_block,
    get_niche_profile,
    is_comic_visual_preset,
    is_narrator_speaker,
    naturalize_character_dialogue,
    normalize_canonical_channel_id,
    parse_characters_from_bible,
    sanitize_policy_safe_visual_text,
    sanitize_slug,
)
from backend.schemas import Agent1Output, Agent2Output

logger = logging.getLogger("omni_studio.flow_mcp")

_FLOW_PROJECT_LOCK = threading.Lock()
_FLOW_PROJECT_VERIFIED_AT: Dict[str, float] = {}
_FLOW_OPEN_FAIL_UNTIL: Dict[str, float] = {}

DEFAULT_FLOW_MCP_PORT = int(os.getenv("FLOW_MCP_PORT", "8787") or "8787")
DEFAULT_FLOW_MCP_URL = (
    os.getenv("FLOW_MCP_URL", f"http://127.0.0.1:{DEFAULT_FLOW_MCP_PORT}").strip().rstrip("/")
)


def default_flow_mcp_home() -> Path:
    env_home = (os.getenv("FLOW_MCP_HOME") or "").strip()
    return Path(env_home).expanduser() if env_home else (Path.home() / ".flow-mcp")


def default_flow_mcp_token_path() -> Path:
    return default_flow_mcp_home() / "token"


def stage_fast_flow_upload_image(raw_path: Optional[str], *, max_bytes: int = 2_200_000) -> Optional[str]:
    """
    Compresses oversized local 2K/4K PNGs (often 20-26 MB) into cached 1080p q=93 JPEGs (<1 MB)
    before uploading to Google Flow so `first_frame` / `reference_images` uploads never hit Flow's 90s timeout.
    Leaves `asset:<title>` references, `.mp4` clips, and already-compact images untouched.
    """
    if not raw_path:
        return raw_path
    s = str(raw_path).strip()
    if not s or s.startswith("asset:"):
        return s
    p = Path(s)
    if not p.exists() or p.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        return s
    try:
        st = p.stat()
        if st.st_size <= max_bytes and p.suffix.lower() in (".jpg", ".jpeg"):
            return s
        if st.st_size <= max_bytes:
            return s
        import hashlib
        from PIL import Image

        cache_dir = default_flow_mcp_home() / "staged_fast_uploads"
        cache_dir.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha1(f"{p.resolve()}|{st.st_size}|{int(st.st_mtime)}".encode("utf-8")).hexdigest()[:14]
        staged = cache_dir / f"{p.stem[:36]}_{key}.jpg"
        if staged.exists() and staged.stat().st_size > 4096:
            return str(staged)
        with Image.open(p) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            max_edge = max(w, h)
            if max_edge > 1920:
                scale = 1920.0 / float(max_edge)
                rgb = rgb.resize((max(2, int(round(w * scale))), max(2, int(round(h * scale)))), Image.Resampling.LANCZOS)
            rgb.save(staged, format="JPEG", quality=93)
        return str(staged)
    except Exception as exc:
        logger.debug("Fast Flow upload staging skipped for %s: %s", s, exc)
        return s


class FlowMCPError(RuntimeError):
    """Raised when a local flow-mcp HTTP call fails or returns an API error."""


class FlowMCPClient:
    """Thin HTTP client for `GTAI-1/flow-mcp`'s localhost JSON API (`src/server.ts`)."""

    def __init__(
        self,
        base_url: str = DEFAULT_FLOW_MCP_URL,
        token_path: Optional[Path] = None,
        token_override: Optional[str] = None,
    ) -> None:
        self.base_url = (base_url or DEFAULT_FLOW_MCP_URL).strip().rstrip("/")
        self.token_path = Path(token_path) if token_path else default_flow_mcp_token_path()
        self.token_override = (token_override or "").strip() or None

    def read_token(self) -> str:
        if self.token_override:
            return self.token_override
        if not self.token_path.exists():
            raise FlowMCPError(
                f"flow-mcp token file not found at {self.token_path}. "
                "Start `flow-mcp` (e.g. `npm run studio` or via Antigravity MCP) first."
            )
        token = self.token_path.read_text(encoding="utf-8").strip()
        if not token:
            raise FlowMCPError(f"flow-mcp token file at {self.token_path} is empty.")
        return token

    def health(self, timeout: float = 1.5) -> bool:
        try:
            resp = requests.get(f"{self.base_url}/api/health", timeout=timeout)
            if resp.status_code != 200:
                return False
            data = resp.json()
            return isinstance(data, dict) and data.get("name") == "flow-mcp"
        except Exception:
            return False

    def call(
        self,
        method: str,
        payload: Optional[Dict[str, Any]] = None,
        *,
        timeout: float = 180.0,
    ) -> Any:
        token = self.read_token()
        url = f"{self.base_url}/api/{method}"
        try:
            resp = requests.post(
                url,
                headers={
                    "content-type": "application/json",
                    "x-flow-token": token,
                },
                json=payload if payload is not None else {},
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise FlowMCPError(f"Could not reach flow-mcp at {url}: {exc}") from exc

        try:
            data = resp.json()
        except Exception as exc:
            raise FlowMCPError(
                f"flow-mcp `/api/{method}` returned non-JSON HTTP {resp.status_code}: {resp.text[:200]}"
            ) from exc

        if not resp.ok:
            msg = data.get("error") if isinstance(data, dict) else str(data)
            raise FlowMCPError(msg or f"flow-mcp `/api/{method}` failed with HTTP {resp.status_code}")
        return data

    # --- Typed wrappers matching `GTAI-1/flow-mcp/src/core.ts` shapes ---

    def status(self, detailed: bool = True) -> Dict[str, Any]:
        return self.call("status", {"detailed": bool(detailed)}, timeout=45.0)

    def new_project(self, title: Optional[str] = None) -> Dict[str, Any]:
        body: Dict[str, Any] = {}
        if title:
            body["title"] = title[:80]
        res = self.call("new_project", body, timeout=90.0)
        with _FLOW_PROJECT_LOCK:
            _FLOW_PROJECT_VERIFIED_AT[self.base_url] = time.monotonic()
        return res

    def ensure_project_open(
        self,
        title: Optional[str] = None,
        *,
        force_check: bool = False,
        cache_ttl_sec: float = 120.0,
    ) -> bool:
        """
        Thread-safely ensures Google Flow is signed in AND has an active project open.
        If `inProject` is False, automatically calls `new_project(title=...)` so callers
        NEVER fail with 'Signed in, but no project is open'.
        Returns True if a new project was created, False if one was already open.
        """
        now_t = time.monotonic()
        with _FLOW_PROJECT_LOCK:
            if not force_check and (now_t - _FLOW_PROJECT_VERIFIED_AT.get(self.base_url, 0.0)) < cache_ttl_sec:
                return False
            if not force_check and now_t < _FLOW_OPEN_FAIL_UNTIL.get(self.base_url, 0.0):
                raise FlowMCPError(
                    "Google Flow Chrome is not yet in a project (cooldown active). Open/sign into a Flow project window to enable 0-credit Flow."
                )
            st = self.status(detailed=False)
            flow = st.get("flow") if isinstance(st, dict) else {}
            if not isinstance(flow, dict):
                flow = {}
            signed_in = flow.get("signedIn")
            if signed_in is None:
                signed_in = flow.get("signed_in", flow.get("logged_in", True))
            if signed_in is False:
                _FLOW_OPEN_FAIL_UNTIL[self.base_url] = time.monotonic() + 60.0
                raise FlowMCPError(
                    "Google Flow is not signed in. Sign in to Google Flow in the Flow Chrome window and retry."
                )
            in_proj = bool(
                flow.get("inProject")
                or flow.get("project_open")
                or flow.get("projectOpen")
                or flow.get("project")
                or flow.get("project_title")
            )
            if in_proj:
                _FLOW_PROJECT_VERIFIED_AT[self.base_url] = time.monotonic()
                _FLOW_OPEN_FAIL_UNTIL.pop(self.base_url, None)
                return False
            proj_title = (title or "OmniCreator Studio").strip()[:80]
            logger.info("Flow Chrome signed in with no open project; auto-creating project '%s'...", proj_title)
            try:
                self.call("new_project", {"title": proj_title}, timeout=90.0)
            except Exception:
                _FLOW_OPEN_FAIL_UNTIL[self.base_url] = time.monotonic() + 60.0
                raise
            _FLOW_PROJECT_VERIFIED_AT[self.base_url] = time.monotonic()
            _FLOW_OPEN_FAIL_UNTIL.pop(self.base_url, None)
            return True

    def characters(self, *, auto_open_project: bool = True) -> List[Dict[str, Any]]:
        if auto_open_project:
            self.ensure_project_open()
        out = self.call("characters", {}, timeout=60.0)
        return out if isinstance(out, list) else []

    def character(
        self,
        *,
        name: str,
        describe: Optional[str] = None,
        image: Optional[str] = None,
        look: Optional[str] = None,
        aspect_ratio: str = "3:4",
        personality: Optional[str] = None,
        voice: Optional[str] = None,
        auto_open_project: bool = True,
    ) -> Dict[str, Any]:
        if auto_open_project:
            self.ensure_project_open()
        body: Dict[str, Any] = {"name": name[:60]}
        if image:
            body["image"] = stage_fast_flow_upload_image(str(image))
            if look:
                body["look"] = look[:1200]
        else:
            body["describe"] = (describe or name)[:1200]
            body["aspect_ratio"] = aspect_ratio
        if personality:
            body["personality"] = personality[:500]
        if voice:
            body["voice"] = voice
        return self.call("character", body, timeout=240.0)

    def character_edit(
        self,
        *,
        name: str,
        change: Optional[str] = None,
        look: Optional[str] = None,
        auto_open_project: bool = True,
    ) -> Dict[str, Any]:
        if auto_open_project:
            self.ensure_project_open()
        body: Dict[str, Any] = {"name": name[:60]}
        if change:
            body["change"] = change[:600]
        if look:
            body["look"] = look[:1500]
        return self.call("character_edit", body, timeout=240.0)

    def generate(
        self,
        *,
        project: str,
        scenes: List[Dict[str, Any]],
        concurrency: int = 1,
        auto_open_project: bool = True,
    ) -> Dict[str, Any]:
        if auto_open_project:
            self.ensure_project_open(title=f"OmniStudio - {project[:48]}")
        staged_scenes: List[Dict[str, Any]] = []
        for sc in scenes:
            sc_copy = dict(sc)
            if sc_copy.get("first_frame"):
                sc_copy["first_frame"] = stage_fast_flow_upload_image(str(sc_copy["first_frame"]))
            if sc_copy.get("last_frame"):
                sc_copy["last_frame"] = stage_fast_flow_upload_image(str(sc_copy["last_frame"]))
            if sc_copy.get("reference_images"):
                sc_copy["reference_images"] = [
                    stage_fast_flow_upload_image(str(r)) for r in sc_copy["reference_images"] if r
                ]
            staged_scenes.append(sc_copy)
        payload: Dict[str, Any] = {"project": project, "scenes": staged_scenes}
        c = max(1, min(4, int(concurrency)))
        if c > 1:
            payload["concurrency"] = c
        return self.call("generate", payload, timeout=60.0)

    def download(
        self,
        *,
        project: str,
        assets: Optional[List[str]] = None,
        collection: Optional[str] = None,
        quality: str = "upscaled",
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "project": project,
            "quality": quality if quality in ("original", "upscaled") else "upscaled",
        }
        if assets:
            payload["assets"] = list(assets)[:30]
        if collection:
            payload["collection"] = collection
        return self.call("download", payload, timeout=180.0)

    def agent_memory(self, *, title: str, description: str, auto_open_project: bool = True) -> Dict[str, Any]:
        if auto_open_project:
            self.ensure_project_open(title=title[:60])
        return self.call(
            "agent_memory",
            {"title": title[:80], "description": description[:4000]},
            timeout=90.0,
        )

    def agent_videos(
        self,
        *,
        project: str,
        scenes: List[str],
        scene_numbers: Optional[List[int]] = None,
        batch_size: int = 6,
        aspect_ratio: str = "16:9",
        model: Optional[str] = None,
        duration: int = 8,
        download_quality: str = "upscaled",
        memory: Optional[Dict[str, str]] = None,
        references: Optional[List[Dict[str, str]]] = None,
        scene_references: Optional[List[List[str]]] = None,
        auto_open_project: bool = True,
    ) -> Dict[str, Any]:
        if auto_open_project:
            self.ensure_project_open(title=f"OmniStudio - {project[:48]}")
        payload: Dict[str, Any] = {
            "project": project,
            "scenes": list(scenes),
            "batch_size": max(1, min(8, int(batch_size))),
            "aspect_ratio": aspect_ratio,
            "duration": max(3, min(15, int(duration))),
        }
        if scene_numbers:
            payload["scene_numbers"] = [int(n) for n in scene_numbers]
        if model and model.strip():
            payload["model"] = model.strip()
        if download_quality in ("original", "upscaled"):
            payload["download_quality"] = download_quality
        if memory and memory.get("description"):
            payload["memory"] = {
                "title": str(memory.get("title") or "OMNI STUDIO Project Rules")[:80],
                "description": str(memory["description"])[:4000],
            }
        if references:
            payload["references"] = references
        if scene_references is not None:
            payload["scene_references"] = scene_references
        return self.call("agent_videos", payload, timeout=60.0)

    def agent_images(
        self,
        *,
        project: str,
        scenes: List[str],
        aspect_ratio: str = "16:9",
        download_quality: str = "upscaled",
        references: Optional[List[Dict[str, str]]] = None,
        scene_references: Optional[List[List[str]]] = None,
        auto_open_project: bool = True,
    ) -> Dict[str, Any]:
        """Triggers Flow's 0-credit image batch agent (`POST /api/agent`, Nano Banana 2K)."""
        if auto_open_project:
            self.ensure_project_open(title=f"OmniStudio - {project[:48]}")
        payload: Dict[str, Any] = {
            "project": project,
            "scenes": list(scenes),
            "aspect_ratio": aspect_ratio,
        }
        if download_quality in ("original", "upscaled"):
            payload["download_quality"] = download_quality
        if references:
            payload["references"] = references
        if scene_references is not None:
            payload["scene_references"] = scene_references
        return self.call("agent", payload, timeout=60.0)

    def narrate(
        self,
        *,
        project: str,
        text: str,
        engine: str = "kokoro",
        voice: Optional[str] = None,
        speed: Optional[float] = None,
        style: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Generates $0 local narration via Kokoro or unbilled Free-Tier Gemini TTS on flow-mcp (`POST /api/narrate`)."""
        payload: Dict[str, Any] = {
            "project": project,
            "engine": engine,
            "text": text[:3000],
        }
        if voice and voice.strip():
            payload["voice"] = voice.strip()
        if speed is not None:
            payload["speed"] = max(0.5, min(2.0, float(speed)))
        if style and style.strip():
            payload["style"] = style.strip()[:200]
        return self.call("narrate", payload, timeout=180.0)

    def wait(
        self,
        *,
        job_ids: Optional[List[str]] = None,
        timeout_seconds: int = 30,
    ) -> Dict[str, Any]:
        clamped = max(5, min(120, int(timeout_seconds)))
        body: Dict[str, Any] = {"timeout_seconds": clamped}
        if job_ids is not None:
            body["job_ids"] = list(job_ids)
        return self.call("wait", body, timeout=float(clamped + 30))

    def cancel(self, job_id: str) -> Dict[str, Any]:
        return self.call("cancel", {"job_id": job_id}, timeout=30.0)

    def retry(self, job_ids: Optional[List[str]] = None) -> Dict[str, Any]:
        body: Dict[str, Any] = {}
        if job_ids is not None:
            body["job_ids"] = list(job_ids)
        return self.call("retry", body, timeout=30.0)

    def assemble(
        self,
        *,
        project: str,
        clips: Optional[List[str]] = None,
        output_name: str = "final_flow_video_16x9",
        clip_volume: float = 1.0,
        remove_watermark: bool = False,
    ) -> Dict[str, Any]:
        body: Dict[str, Any] = {
            "project": project,
            "output_name": output_name,
            "clip_volume": float(max(0.0, min(1.0, clip_volume))),
            "hold_last_frame": False,
        }
        if clips:
            body["clips"] = [str(Path(c).resolve()) for c in clips]
        if remove_watermark:
            body["remove_watermark"] = True
        return self.call("assemble", body, timeout=600.0)

    def outputs(self) -> Dict[str, Any]:
        return self.call("outputs", {}, timeout=30.0)


def probe_flow_mcp(
    base_url: str = DEFAULT_FLOW_MCP_URL,
    *,
    fetch_status: bool = False,
    token_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Fast, non-throwing status probe for Streamlit UI.
    Safe to call on Streamlit Community Cloud (returns reachable=False quickly).
    """
    client = FlowMCPClient(base_url=base_url, token_path=token_path)
    info: Dict[str, Any] = {
        "url": client.base_url,
        "reachable": False,
        "token_present": client.token_path.exists(),
        "signed_in": False,
        "project_open": False,
        "credits": None,
        "plan": None,
        "active_jobs": 0,
        "pacing": None,
        "error": "",
        "raw_status": None,
    }
    if not client.health(timeout=1.5):
        return info
    info["reachable"] = True
    if not info["token_present"]:
        info["error"] = f"Server responded at {client.base_url}, but token file {client.token_path} is missing."
        return info
    if not fetch_status:
        return info
    try:
        st = client.status(detailed=True)
        info["raw_status"] = st
        flow = st.get("flow") if isinstance(st, dict) else {}
        if isinstance(flow, dict):
            info["signed_in"] = bool(flow.get("signed_in") or flow.get("signedIn") or flow.get("logged_in"))
            info["project_open"] = bool(
                flow.get("inProject")
                or flow.get("project_open")
                or flow.get("projectOpen")
                or flow.get("project")
                or flow.get("project_title")
            )
            info["credits"] = flow.get("credits") if flow.get("credits") is not None else flow.get("credits_left")
            info["plan"] = flow.get("plan")
            if flow.get("hint") and not info["error"]:
                info["hint"] = str(flow["hint"])
        jobs = st.get("jobs") if isinstance(st, dict) else []
        if isinstance(jobs, list):
            info["active_jobs"] = sum(
                1 for j in jobs if isinstance(j, dict) and j.get("status") in ("queued", "running")
            )
        info["pacing"] = st.get("pacing") if isinstance(st, dict) else None
    except Exception as exc:
        info["error"] = str(exc)
    return info


# ==============================================================================
# SCENE / SHORT / THUMBNAIL PAYLOAD BUILDERS (reusing OmniCreator PG-13 rules)
# ==============================================================================
def _extract_scene_character_lipsync_line(sc: Any) -> Optional[Tuple[str, str, str]]:
    """
    Returns `(speaker, naturalized_text, emotion)` when `sc` is a dedicated character-speaking
    scene (1+ non-Narrator character dialogue lines and 0 Narrator lines) so Flow `Omni 1.2 Flash`
    can render frame-accurate Hindi lip-sync directly on camera without narrator overlap.
    """
    raw_dl = getattr(sc, "dialogue_lines", None) if not isinstance(sc, dict) else sc.get("dialogue_lines")
    if not raw_dl:
        return None
    char_lines: List[Tuple[str, str, str]] = []
    for entry in raw_dl:
        if isinstance(entry, dict):
            spk = str(entry.get("speaker") or "Narrator").strip()
            txt = str(entry.get("text") or "").strip()
            emo = str(entry.get("emotion") or "").strip()
        else:
            spk = str(getattr(entry, "speaker", "Narrator") or "Narrator").strip()
            txt = str(getattr(entry, "text", "") or "").strip()
            emo = str(getattr(entry, "emotion", "") or "").strip()
        if not txt:
            continue
        if is_narrator_speaker(spk):
            return None
        char_lines.append((spk, naturalize_character_dialogue(txt, speaker=spk), emo))
    if not char_lines:
        return None
    first_spk = char_lines[0][0]
    joined_txt = " ".join(t for _, t, _ in char_lines).strip()
    first_emo = next((e for _, _, e in char_lines if e), "")
    return (first_spk, joined_txt, first_emo) if joined_txt else None


def _build_clean_scene_prompt(
    sc: Any,
    *,
    fallback_idx: int,
    niche: str,
    cinema_preset: Optional[str],
    duration_sec: int,
    aspect_label: str = "16:9 widescreen",
) -> str:
    s_idx = sc.scene_index if hasattr(sc, "scene_index") else sc.get("scene_index", fallback_idx)
    raw_vp = sc.visual_prompt_veo_omni if hasattr(sc, "visual_prompt_veo_omni") else sc.get("visual_prompt_veo_omni", "")
    cam_c = sc.camera_and_lighting_cue if hasattr(sc, "camera_and_lighting_cue") else sc.get("camera_and_lighting_cue", "")
    sfx_c = sc.sfx_cue if hasattr(sc, "sfx_cue") else sc.get("sfx_cue", "")

    full_clean = build_cinematic_video_prompt(
        raw_vp,
        niche=niche,
        cinema_preset=cinema_preset,
        camera_cue=cam_c,
        sfx_cue=sfx_c,
        duration_sec=float(duration_sec),
        scene_index=int(s_idx),
    )
    visual_core = full_clean.split("Sound design:")[0].strip()
    visual_core = re.sub(r",?\s*no\s+dialogue", "", visual_core, flags=re.IGNORECASE).strip()
    ambient_cue = _clean_flow_ambient_sound_cue(sfx_c)
    is_comic_mode = is_comic_visual_preset(cinema_preset)
    style_guard = (
        "Full-bleed edge-to-edge 2D hand-inked Amar Chitra Katha Indian watercolor graphic-novel illustration, "
        "crisp dark ink outlines, luminous gouache shading, expressive warm stylized faces, rich timeless Vedic colors, PG-13."
        if is_comic_mode
        else (
            "PG-13 theatrical 35mm cinema composition, natural lifelike proportions, rich atmospheric lighting, clean unobstructed frame."
        )
    )
    lipsync_info = _extract_scene_character_lipsync_line(sc)
    if lipsync_info is not None:
        char_spk, char_line, char_emo = lipsync_info
        emo_clause = f" with {char_emo.replace('_', ' ')} expression" if char_emo else " with warm expressive acting"
        return (
            f"{visual_core} "
            f'LIP-SYNC HINDI DIALOGUE (EXACT VERBATIM LINE): {char_spk} speaks this exact Hindi line clearly on camera{emo_clause} and accurate lip-sync: "{char_line}" '
            f"After finishing this exact line, hold a warm natural expression without improvising extra words. "
            f"Ambient sound: {ambient_cue}, subtle natural courtyard/environmental ambience only (strictly NO background music, NO narrator voiceover). "
            f"Execution: Single unbroken continuous {int(duration_sec)}-second {aspect_label} theatrical shot with clear character lip-sync. "
            f"{style_guard}"
        )
    return (
        f"{visual_core} "
        f"NON-SPEAKING VISUAL ACTING ONLY: Characters on screen must NEVER speak words or move their lips as if talking — "
        f"show ONLY closed-mouth expressions, warm smiles, playful non-verbal giggles/laughs, eye reactions, or physical action while an off-screen narrator tells the story! "
        f"Ambient sound: {ambient_cue}, subtle natural environmental ambience and warm non-verbal character reactions/giggles only (strictly NO spoken words, NO dialogue, NO background music). "
        f"Execution: Single unbroken continuous {int(duration_sec)}-second {aspect_label} theatrical shot with lived-in natural micro-motion. "
        f"{style_guard}"
    )


def _apply_channel_cast_locks_to_parsed_chars(
    parsed_chars: List[Dict[str, Any]],
    *,
    db: Any,
    project_id: str,
) -> List[Dict[str, Any]]:
    """
    Prioritizes Series-level locked cast from `series.bible_data` FIRST (so e.g. 8-year-old
    Shri Balarama in the Bal Krishna series is NEVER overwritten by DharmaGatha's 40-year-old
    Mahabharata Balarama!), then falls back to the channel-wide `channel_characters` vault.
    """
    if db is None or not project_id or not parsed_chars:
        return parsed_chars
    try:
        proj_rec = db.get_project(project_id)
        if not proj_rec:
            return parsed_chars
        series_id = str(proj_rec.get("series_id") or "").strip()
        series_chars: List[Dict[str, Any]] = []
        if series_id:
            try:
                srec = db.get_series(series_id)
                sb = (srec or {}).get("bible_data") if isinstance(srec, dict) else None
                if isinstance(sb, dict):
                    series_chars = [c for c in (sb.get("characters") or []) if isinstance(c, dict)]
            except Exception as _s_exc:
                logger.debug("Could not load series cast for '%s': %s", series_id, _s_exc)

        canon_cid = normalize_canonical_channel_id(
            str(proj_rec.get("target_channel_id") or ""),
            str(proj_rec.get("target_channel_title") or ""),
        )
        out: List[Dict[str, Any]] = []
        for ch in parsed_chars:
            ch_copy = dict(ch)
            c_name_low = str(ch_copy.get("name") or "").strip().lower()
            c_name_norm = re.sub(r"[^a-z0-9]+", "", c_name_low)
            c_slug = canonical_character_slug(str(ch_copy.get("name") or ""))
            c_toks = [str(t).lower().strip() for t in (ch_copy.get("tokens") or []) if len(str(t).strip()) >= 4]

            # Priority 1: Match against Series Bible cast (exact/normalized first, then token overlap)
            matched_series: Optional[Dict[str, Any]] = None
            for sc_entry in series_chars:
                sn_low = str(sc_entry.get("name") or "").strip().lower()
                sn_norm = re.sub(r"[^a-z0-9]+", "", sn_low)
                if sn_low == c_name_low or (c_name_norm and sn_norm == c_name_norm):
                    matched_series = sc_entry
                    break
            if matched_series is None and series_chars:
                best_sc = None
                best_score = 0
                for sc_entry in series_chars:
                    sn_low = str(sc_entry.get("name") or "").strip().lower()
                    sn_toks = {t for t in re.findall(r"[a-z]{4,}", sn_low) if t not in ("shri", "lord", "devi", "mata")}
                    # Also keep toddler/vrindavan qualifiers distinct when present in both names
                    score = sum(1 for tok in c_toks if tok in sn_toks)
                    if "toddler" in c_name_low and "toddler" in sn_low:
                        score += 3
                    if "vrindavan" in c_name_low and "vrindavan" in sn_low:
                        score += 3
                    if score > best_score:
                        best_score = score
                        best_sc = sc_entry
                if best_sc is not None and best_score >= 1:
                    matched_series = best_sc

            if matched_series is not None:
                s_desc = str(matched_series.get("visual_description") or "").strip()
                s_pp = str(matched_series.get("portrait_prompt") or "").strip()
                s_path = str(matched_series.get("portrait_path") or "").strip()
                if s_desc:
                    ch_copy["description"] = s_desc
                if s_path:
                    ch_copy["locked_portrait_path"] = s_path
                ch_copy["canonical_slug"] = c_slug
                ch_copy["series_cast_locked"] = True
                if s_pp:
                    ch_copy["portrait_prompt"] = s_pp
                elif s_desc:
                    ch_copy["portrait_prompt"] = (
                        f"{ch_copy['portrait_prompt'].split(':')[0]}: "
                        f"{matched_series.get('name') or ch_copy.get('name')}, {s_desc}. "
                        "Clean neutral studio portrait backdrop, crisp unobstructed lighting."
                    )
                out.append(ch_copy)
                continue

            # Priority 2: Channel-wide vault fallback (for non-series characters)
            if canon_cid:
                locked = db.find_channel_character(canon_cid, c_slug, list(ch_copy.get("tokens") or []))
                if locked and (locked.get("visual_bible") or "").strip():
                    ch_copy["description"] = str(locked["visual_bible"]).strip()
                    ch_copy["canonical_slug"] = c_slug
                    ch_copy["locked_portrait_path"] = str(locked.get("portrait_path") or "")
                    ch_copy["portrait_prompt"] = (
                        f"{ch_copy['portrait_prompt'].split(':')[0]}: "
                        f"{locked['character_name']}, {ch_copy['description']}. "
                        "Clean neutral studio portrait backdrop, crisp unobstructed lighting."
                    )
            out.append(ch_copy)
        return out
    except Exception:
        return parsed_chars


def _resolve_flow_char_ref_name(char_entry: Dict[str, Any], available_names: Sequence[str]) -> Optional[str]:
    """
    Resiliently matches a parsed character card to Google Flow's stored character name
    (handles `@` prefixes, casing differences, punctuation, or legacy role-prefixed Flow names).
    """
    avail_clean = [str(n).strip() for n in (available_names or []) if str(n).strip()]
    if not avail_clean:
        return None
    target_name = str(char_entry.get("name") or "").strip()
    target_low = target_name.lstrip("@").strip().lower()
    target_slug = re.sub(r"[^a-z0-9]+", "", target_low)
    for n in avail_clean:
        nl = n.lstrip("@").strip().lower()
        if nl == target_low or (target_slug and re.sub(r"[^a-z0-9]+", "", nl) == target_slug):
            return n
    toks = [str(t).lower().strip() for t in (char_entry.get("tokens") or []) if len(str(t).strip()) >= 5]
    if toks:
        hits = [
            n for n in avail_clean
            if any(re.search(rf"\b{re.escape(tok)}\b", n.lstrip("@").lower()) for tok in toks)
        ]
        if len(hits) == 1:
            return hits[0]
    return None


def build_flow_mcp_scene_payloads(
    *,
    agent1: Agent1Output,
    agent2: Agent2Output,
    cinema_preset: Optional[str] = None,
    video_model: str = "Veo 3.1 - Lite",
    duration_sec: int = 8,
    resolution: str = "360p",
    max_credits: int = 10,
    download_quality: str = "original",
    chain_previous: bool = False,
    scene_indices: Optional[Sequence[int]] = None,
    available_character_names: Optional[Sequence[str]] = None,
) -> Tuple[List[int], List[Dict[str, Any]]]:
    """
    Converts OmniCreator scenes into schema-valid `flow-mcp` `/api/generate` scene objects.
    Returns `(selected_scene_indices, scene_payloads)` in exact 1-to-1 order.
    """
    chars = parse_characters_from_bible(
        agent1.character_bible,
        agent1.character_anchor_prompt,
        cinema_preset=cinema_preset,
        niche=agent2.niche,
    )
    wanted_set = set(int(i) for i in scene_indices) if scene_indices is not None else None
    is_omni = "omni" in (video_model or "").lower()
    clamped_dur = max(3, min(15, int(duration_sec))) if is_omni else 8

    out_indices: List[int] = []
    out_scenes: List[Dict[str, Any]] = []

    for offset, sc in enumerate(agent2.scenes):
        s_idx = int(sc.scene_index)
        if wanted_set is not None and s_idx not in wanted_set:
            continue

        lipsync_info_sc = _extract_scene_character_lipsync_line(sc)
        eff_model_sc = "Omni 1.2 Flash" if lipsync_info_sc is not None else (video_model.strip() if video_model and video_model.strip() else "")
        eff_is_omni = "omni" in eff_model_sc.lower() or lipsync_info_sc is not None
        if lipsync_info_sc is not None:
            est_sec = int(math.ceil(len(lipsync_info_sc[1].split()) * 0.46 + 1.8))
            sc_dur = max(5, min(10, est_sec))
        else:
            sc_dur = clamped_dur

        prompt_text = _build_clean_scene_prompt(
            sc,
            fallback_idx=offset + 1,
            niche=agent2.niche,
            cinema_preset=cinema_preset,
            duration_sec=sc_dur,
            aspect_label="16:9 widescreen",
        )
        scene_chars = detect_scene_characters(
            f"{sc.visual_prompt_veo_omni or ''} {sc.on_screen_callout or ''}",
            chars,
            features_main_character=bool(sc.features_main_character),
        )
        refs: List[str] = []
        for ch in scene_chars[:3]:
            exact_name = _resolve_flow_char_ref_name(ch, available_character_names or ())
            if exact_name and f"asset:{exact_name}" not in refs:
                refs.append(f"asset:{exact_name}")

        item: Dict[str, Any] = {
            "prompt": prompt_text,
            "type": "video",
            "aspect_ratio": "16:9",
            "max_credits": max(0, int(max_credits)),
            "variants": 1,
            "retries": 1,
            "on_screen_text": False,
        }
        if eff_model_sc:
            item["model"] = eff_model_sc
        if eff_is_omni:
            item["duration"] = sc_dur
            eff_res = resolution if resolution in ("360p", "720p") else "360p"
            item["resolution"] = eff_res
        if download_quality in ("original", "upscaled"):
            item["download_quality"] = download_quality

        # Flow's composer accepts reference_images OR chain_previous/first_frame, never both.
        if refs:
            item["reference_images"] = refs
        elif chain_previous and len(out_scenes) > 0:
            item["chain_previous"] = True

        out_indices.append(s_idx)
        out_scenes.append(item)

    return out_indices, out_scenes


def build_flow_mcp_short_payloads(
    *,
    agent1: Agent1Output,
    agent2: Agent2Output,
    cinema_preset: Optional[str] = None,
    video_model: str = "Veo 3.1 - Lite",
    resolution: str = "360p",
    max_credits: int = 10,
    download_quality: str = "original",
    available_character_names: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Builds 2 native 9:16 vertical Hook Short video scenes (8s each) matching Step 2 Tab 5."""
    chars = parse_characters_from_bible(
        agent1.character_bible,
        agent1.character_anchor_prompt,
        cinema_preset=cinema_preset,
        niche=agent2.niche,
    )
    is_omni = "omni" in (video_model or "").lower()

    picks = list(agent2.scenes[:2])
    if not picks:
        return []
    if len(agent2.scenes) >= 5:
        climax_idx = min(len(agent2.scenes) - 2, max(2, int(len(agent2.scenes) * 0.72)))
        picks = [agent2.scenes[0], agent2.scenes[climax_idx]]

    payloads: List[Dict[str, Any]] = []
    for idx, sc in enumerate(picks, start=1):
        prompt_text = _build_clean_scene_prompt(
            sc,
            fallback_idx=idx,
            niche=agent2.niche,
            cinema_preset=cinema_preset,
            duration_sec=8,
            aspect_label="9:16 vertical portrait centered in the middle third",
        )
        scene_chars = detect_scene_characters(
            f"{sc.visual_prompt_veo_omni or ''} {sc.on_screen_callout or ''}",
            chars,
            features_main_character=bool(sc.features_main_character),
        )
        refs: List[str] = []
        for ch in scene_chars[:3]:
            exact_name = _resolve_flow_char_ref_name(ch, available_character_names or ())
            if exact_name and f"asset:{exact_name}" not in refs:
                refs.append(f"asset:{exact_name}")

        item: Dict[str, Any] = {
            "prompt": prompt_text,
            "type": "video",
            "aspect_ratio": "9:16",
            "max_credits": max(0, int(max_credits)),
            "variants": 1,
            "retries": 1,
            "on_screen_text": False,
        }
        if video_model and video_model.strip():
            item["model"] = video_model.strip()
        if is_omni:
            item["duration"] = 8
            if resolution in ("360p", "720p"):
                item["resolution"] = resolution
        if download_quality in ("original", "upscaled"):
            item["download_quality"] = download_quality
        if refs:
            item["reference_images"] = refs
        payloads.append(item)
    return payloads


def build_flow_mcp_zero_credit_image_payloads(
    *,
    agent1: Agent1Output,
    agent2: Agent2Output,
    cinema_preset: Optional[str] = None,
    image_model: str = "Nano Banana 3",
    aspect_ratio: str = "16:9",
    download_quality: str = "original",
    reference_previous: bool = False,
    scene_indices: Optional[Sequence[int]] = None,
    available_character_names: Optional[Sequence[str]] = None,
) -> Tuple[List[int], List[Dict[str, Any]]]:
    """
    Converts OmniCreator scenes into 0-credit Nano Banana `type='image'` payloads for
    Google Flow (`max_credits=0`), returning `(selected_scene_indices, scene_payloads)`.
    """
    chars = parse_characters_from_bible(
        agent1.character_bible,
        agent1.character_anchor_prompt,
        cinema_preset=cinema_preset,
        niche=agent2.niche,
    )
    wanted_set = set(int(i) for i in scene_indices) if scene_indices is not None else None
    aspect_lbl = "16:9 widescreen" if aspect_ratio == "16:9" else "9:16 vertical portrait"

    out_indices: List[int] = []
    out_scenes: List[Dict[str, Any]] = []

    for offset, sc in enumerate(agent2.scenes):
        s_idx = int(sc.scene_index)
        if wanted_set is not None and s_idx not in wanted_set:
            continue

        raw_vp = sc.visual_prompt_veo_omni or ""
        cam_c = sc.camera_and_lighting_cue or ""
        full_clean = build_cinematic_video_prompt(
            raw_vp,
            niche=agent2.niche,
            cinema_preset=cinema_preset,
            camera_cue=cam_c,
            sfx_cue="",
            aspect_ratio=aspect_ratio,
            duration_sec=6.0,
            scene_index=s_idx,
        )
        visual_core = full_clean.split("Sound design:")[0].strip()
        visual_core = re.sub(r",?\s*no\s+dialogue", "", visual_core, flags=re.IGNORECASE).strip()
        if is_comic_visual_preset(cinema_preset):
            prompt_text = (
                f"Full-bleed {aspect_lbl} 2D hand-inked Amar Chitra Katha Indian watercolor graphic-novel illustration. "
                f"{visual_core} Crisp dark ink outlines, luminous gouache shading, expressive warm stylized faces, rich Vedic palette."
            )
        else:
            prompt_text = (
                f"Theatrical {aspect_lbl} 35mm cinema still frame. {visual_core} "
                "Natural lifelike proportions, rich volumetric lighting, clean unobstructed composition."
            )

        scene_chars = detect_scene_characters(
            f"{sc.visual_prompt_veo_omni or ''} {sc.on_screen_callout or ''}",
            chars,
            features_main_character=bool(sc.features_main_character),
        )
        refs: List[str] = []
        for ch in scene_chars[:3]:
            exact_name = _resolve_flow_char_ref_name(ch, available_character_names or ())
            if exact_name and f"asset:{exact_name}" not in refs:
                refs.append(f"asset:{exact_name}")

        item: Dict[str, Any] = {
            "prompt": prompt_text,
            "type": "image",
            "aspect_ratio": aspect_ratio,
            "max_credits": 0,
            "variants": 1,
            "retries": 1,
            "on_screen_text": False,
        }
        if image_model and image_model.strip():
            item["model"] = image_model.strip()
        if download_quality in ("original", "upscaled"):
            item["download_quality"] = download_quality
        if refs:
            item["reference_images"] = refs
        if reference_previous and len(out_scenes) > 0:
            item["reference_previous"] = True

        out_indices.append(s_idx)
        out_scenes.append(item)

    return out_indices, out_scenes


def build_flow_mcp_thumbnail_payloads(
    *,
    agent1: Agent1Output,
    image_model: str = "Nano Banana 3",
    download_quality: str = "original",
    available_character_names: Optional[Sequence[str]] = None,
    video_reference_image_path: Optional[Path] = None,
    scene_visual_hint: str = "",
) -> List[Dict[str, Any]]:
    """Builds 2 thumbnail image payloads: [16:9 Long Video, 9:16 YouTube Shorts], anchored to the real video visuals."""
    prof = get_niche_profile(agent1.niche)
    chars = parse_characters_from_bible(agent1.character_bible, agent1.character_anchor_prompt, niche=agent1.niche)
    refs: List[str] = []
    for c in chars[:3]:
        exact_n = _resolve_flow_char_ref_name(c, available_character_names or ())
        if exact_n and f"asset:{exact_n}" not in refs:
            refs.append(f"asset:{exact_n}")
    if video_reference_image_path is not None:
        vref_p = Path(video_reference_image_path)
        if vref_p.exists() and vref_p.stat().st_size > 4096:
            refs = refs[:2] + [str(vref_p.resolve())]
    refs = refs[:3]
    safe_concept = sanitize_policy_safe_visual_text(
        _scrub_camera_gear_and_anachronisms(
            agent1.thumbnail_graphic_concept or f"Dramatic epic cinematic key art representing {agent1.topic}"
        )
    )
    if scene_visual_hint and scene_visual_hint.strip():
        clean_hint = sanitize_policy_safe_visual_text(_scrub_camera_gear_and_anachronisms(scene_visual_hint.strip()[:180]))
        if clean_hint and clean_hint.lower()[:35] not in safe_concept.lower():
            safe_concept = f"{safe_concept}. Match the exact visual world, lighting, and hero subject of the actual video: {clean_hint}"
    headline = (agent1.thumbnail_hook_headline or "").strip()
    badge = (agent1.thumbnail_badge_label or prof.get("badge_prefix", "")).strip()

    hl_16 = (
        f'Bold ultra-legible high-CTR headline text "{headline}" in saffron-gold and crisp white letters '
        f"with thick dark outline in the opposite visual third (100% inside safe margins)"
        + (f', with a compact corner badge reading "{badge}".' if badge else ".")
        if headline
        else "Dramatic composition with generous negative space on one side for bold YouTube title text."
    )
    hl_9 = (
        f'Bold centered high-CTR headline text "{headline}" in bright golden-white with thick dark outline '
        f"in the upper-middle safe zone (keep bottom 25% visually uncluttered for YouTube Shorts UI)."
        if headline
        else "Keep top and bottom 20% clean so YouTube Shorts UI never covers faces."
    )

    p16 = (
        f"Theatrical 16:9 widescreen YouTube movie-poster key art: {safe_concept}. "
        f"Style: {prof['visual_style']}. High-contrast volumetric rim lighting and sharp subject separation. {hl_16}"
    )
    p9 = (
        f"Full-bleed 9:16 vertical YouTube Shorts poster cover: {safe_concept}. "
        f"Main subject framed cleanly in the center with radiant rim lighting. {hl_9}"
    )

    items: List[Dict[str, Any]] = []
    for aspect, prompt in (("16:9", p16), ("9:16", p9)):
        entry: Dict[str, Any] = {
            "prompt": prompt,
            "type": "image",
            "aspect_ratio": aspect,
            "max_credits": 0,
            "variants": 1,
            "retries": 1,
        }
        if image_model and image_model.strip():
            entry["model"] = image_model.strip()
        if download_quality in ("original", "upscaled"):
            entry["download_quality"] = download_quality
        if refs:
            entry["reference_images"] = list(refs)
        items.append(entry)
    return items


# ==============================================================================
# LOCAL FFMPEG SEWING FALLBACK (if flow-mcp host lacks system ffmpeg on PATH)
# ==============================================================================
def _resolve_ffmpeg_exe() -> Optional[str]:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _stitch_clips_with_local_ffmpeg(clip_paths: Sequence[Path], out_path: Path) -> Path:
    ffmpeg = _resolve_ffmpeg_exe()
    if not ffmpeg:
        raise FlowMCPError("Neither flow-mcp assemble nor local FFmpeg is available to sew clips.")
    valid = [Path(p).resolve() for p in clip_paths if Path(p).exists() and Path(p).stat().st_size > 16384]
    if not valid:
        raise FlowMCPError("No valid video clips available to sew.")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        for p in valid:
            escaped = str(p).replace("'", "'\\''")
            tf.write(f"file '{escaped}'\n")
        list_file = Path(tf.name)

    try:
        # Fast stream-copy concat first (instant when Flow outputs share codec/res/fps)
        cmd_copy = [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(out_path),
        ]
        res = subprocess.run(cmd_copy, capture_output=True, text=True, timeout=300)
        if res.returncode == 0 and out_path.exists() and out_path.stat().st_size > 16384:
            return out_path

        # Fallback re-encode concat if streams differed
        cmd_enc = [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(out_path),
        ]
        res2 = subprocess.run(cmd_enc, capture_output=True, text=True, timeout=600)
        if res2.returncode != 0 or not out_path.exists() or out_path.stat().st_size <= 16384:
            raise FlowMCPError(f"Local FFmpeg stitch failed: {(res2.stderr or res.stderr)[-300:]}")
        return out_path
    finally:
        list_file.unlink(missing_ok=True)


def _save_image_as_png(src_path: Path, dst_png: Path) -> Path:
    dst_png.parent.mkdir(parents=True, exist_ok=True)
    if src_path.suffix.lower() == ".png":
        shutil.copy2(src_path, dst_png)
        return dst_png
    try:
        from PIL import Image

        with Image.open(src_path) as im:
            im.convert("RGB").save(dst_png, format="PNG")
        return dst_png
    except Exception:
        shutil.copy2(src_path, dst_png)
        return dst_png


def _poll_jobs_until_done(
    client: FlowMCPClient,
    job_ids: List[str],
    *,
    on_job_done: Optional[Callable[[Dict[str, Any]], None]] = None,
    on_progress: Optional[Callable[[int, int, str], None]] = None,
    poll_timeout_s: int = 30,
    max_wait_s: int = 7200,
) -> List[Dict[str, Any]]:
    """Polls `/api/wait` in short increments so live progress & incremental file saves update continuously."""
    if not job_ids:
        return []
    seen_done: set[str] = set()
    latest_by_id: Dict[str, Dict[str, Any]] = {}
    started = time.monotonic()

    while True:
        res = client.wait(job_ids=job_ids, timeout_seconds=poll_timeout_s)
        jobs = res.get("jobs") if isinstance(res, dict) else []
        pacing = (res.get("pacing") or "") if isinstance(res, dict) else ""

        done_cnt = 0
        failed_cnt = 0
        running_desc = ""
        for j in jobs:
            if not isinstance(j, dict) or not j.get("id"):
                continue
            jid = str(j["id"])
            latest_by_id[jid] = j
            st = j.get("status")
            if st == "done":
                done_cnt += 1
                if jid not in seen_done:
                    seen_done.add(jid)
                    if on_job_done:
                        on_job_done(j)
            elif st in ("failed", "cancelled", "skipped"):
                failed_cnt += 1
            elif st == "running":
                running_desc = j.get("progress") or j.get("scene") or "generating..."

        completed_total = done_cnt + failed_cnt
        if on_progress:
            extra = f" · {pacing}" if pacing else (f" · {running_desc}" if running_desc else "")
            on_progress(
                completed_total,
                len(job_ids),
                f"{done_cnt}/{len(job_ids)} done" + (f", {failed_cnt} failed" if failed_cnt else "") + extra,
            )

        if bool(res.get("finished")) or completed_total >= len(job_ids):
            break
        if (time.monotonic() - started) > max_wait_s:
            raise FlowMCPError(
                f"Timed out waiting for flow-mcp jobs after {max_wait_s}s ({done_cnt}/{len(job_ids)} finished)."
            )

    return [latest_by_id[jid] for jid in job_ids if jid in latest_by_id]


# ==============================================================================
# END-TO-END BACKGROUND ORCHESTRATOR (wired to worker.py + storage/db.py)
# ==============================================================================
def run_flow_mcp_pipeline(
    *,
    project_id: str,
    task_key: str,
    agent1: Agent1Output,
    agent2: Agent2Output,
    custom_dir: Path,
    cinema_preset: Optional[str] = None,
    db: Any = None,
    client: Optional[FlowMCPClient] = None,
    create_new_flow_project: bool = False,
    sync_characters: bool = True,
    generate_scenes: bool = True,
    skip_attached_scenes: bool = True,
    scene_start: int = 1,
    scene_end: Optional[int] = None,
    auto_sew_16x9: bool = True,
    generate_short_9x16: bool = False,
    generate_thumbnails: bool = False,
    video_model: str = "Veo 3.1 - Lite",
    image_model: str = "Nano Banana 3",
    duration_sec: int = 8,
    resolution: str = "360p",
    download_quality: str = "original",
    max_credits_per_clip: int = 10,
    concurrency: int = 3,
    generation_mode: str = "agent_bulk_6",
    batch_size: int = 6,
    sync_memory: bool = True,
    audio_lock_mode: str = "foley_only",
    custom_audio_lock: str = "",
    chain_previous: bool = False,
    remove_watermark: bool = False,
) -> Dict[str, Any]:
    """
    Runs Phases 1–4 via local `GTAI-1/flow-mcp`, incrementally attaching every finished
    scene clip into `agent2_data` (persisted to SQLite) and placing sewn master video,
    9:16 Hook Shorts, and 16:9/9:16 thumbnails straight into Step 3's `custom_assets/`.
    """
    custom_dir = Path(custom_dir)
    custom_dir.mkdir(parents=True, exist_ok=True)
    mcp = client or FlowMCPClient()
    flow_proj_slug = f"{sanitize_slug(agent2.topic)[:36]}_{project_id[:8]}"

    def _report(pct: int, msg: str) -> None:
        logger.info("[FlowMCP %s] %d%% — %s", project_id[:8], pct, msg)
        if db is not None:
            try:
                db.upsert_job(
                    job_id=task_key,
                    project_id=project_id,
                    job_type="flow_mcp_batch",
                    label=f"Flow MCP: {agent2.topic[:28]}",
                    scene_index=0,
                    status="running",
                    progress_pct=max(1, min(99, int(pct))),
                    message=msg,
                )
            except Exception:
                pass

    _report(2, "Connecting to local flow-mcp server...")
    if not mcp.health(timeout=2.5):
        raise FlowMCPError(
            f"Local flow-mcp server is not reachable at {mcp.base_url}. "
            "Start it via Antigravity MCP or `cd ~/flow-mcp && npm run studio`."
        )

    st = mcp.status(detailed=True)
    flow_state = st.get("flow") if isinstance(st, dict) else {}
    if isinstance(flow_state, dict) and (flow_state.get("signed_in") is False or flow_state.get("signedIn") is False):
        raise FlowMCPError(
            "Google Flow is not signed in. Run `cd ~/flow-mcp && npm run login`, sign in to Google Flow, and retry."
        )

    summary: Dict[str, Any] = {
        "flow_project": flow_proj_slug,
        "generation_mode": generation_mode,
        "memory_synced": False,
        "characters_created": [],
        "characters_existing": [],
        "scenes_attached": [],
        "scenes_failed": [],
        "sewn_master_path": "",
        "short_paths": [],
        "thumb_16x9_path": "",
        "thumb_9x16_path": "",
        "total_credits_used": 0,
    }

    if create_new_flow_project:
        _report(5, f"Creating fresh Flow project '{agent2.topic[:40]}'...")
        mcp.new_project(title=agent2.topic[:60])
    else:
        mcp.ensure_project_open(title=agent2.topic[:60])

    # ------------------------------------------------------------------
    # PHASE 1: Sync Characters from `character_bible` (+ Channel-Wide Cast Lock Vault!)
    # ------------------------------------------------------------------
    existing_char_names: List[str] = []
    parsed_chars = _apply_channel_cast_locks_to_parsed_chars(
        parse_characters_from_bible(
            agent1.character_bible,
            agent1.character_anchor_prompt,
            cinema_preset=cinema_preset,
            niche=agent2.niche,
        ),
        db=db,
        project_id=project_id,
    )
    if sync_characters and parsed_chars:
        _report(8, "Checking existing characters in Google Flow...")
        try:
            existing_list = mcp.characters()
            existing_char_names = [
                str(c.get("name", "")).strip() for c in existing_list if isinstance(c, dict) and c.get("name")
            ]
        except Exception as exc:
            logger.warning("Could not list existing Flow characters: %s", exc)

        existing_low = {n.lower() for n in existing_char_names}
        summary["characters_existing"] = list(existing_char_names)

        for c_i, ch in enumerate(parsed_chars, start=1):
            c_name = ch["name"].strip()
            if c_name.lower() in existing_low:
                continue
            _report(
                8 + int((c_i / max(1, len(parsed_chars))) * 7),
                f"Phase 1: Creating locked character '{c_name}' in Google Flow...",
            )
            try:
                locked_img = str(ch.get("locked_portrait_path") or "").strip()
                locked_p = (Path(locked_img) if Path(locked_img).is_absolute() else (Path(__file__).resolve().parent.parent / locked_img)) if locked_img else None
                if locked_p and locked_p.is_file() and locked_p.stat().st_size > 4096:
                    mcp.character(
                        name=c_name,
                        image=str(locked_p.resolve()),
                        look=str(ch.get("description") or ch["portrait_prompt"])[:1200],
                    )
                else:
                    mcp.character(
                        name=c_name,
                        describe=ch["portrait_prompt"][:1200],
                        aspect_ratio="16:9",
                    )
                existing_char_names.append(c_name)
                existing_low.add(c_name.lower())
                summary["characters_created"].append(c_name)
            except Exception as exc:
                logger.warning("Character creation failed for '%s': %s", c_name, exc)

    # ------------------------------------------------------------------
    # PHASE 2: Bulk Queue & Poll 16:9 Video Scenes
    # ------------------------------------------------------------------
    upd_a2 = agent2.model_dump()
    scenes_by_idx = {int(s["scene_index"]): idx for idx, s in enumerate(upd_a2["scenes"])}

    if generate_scenes:
        end_s = int(scene_end) if scene_end is not None else len(agent2.scenes)
        target_indices: List[int] = []
        for sc in agent2.scenes:
            s_idx = int(sc.scene_index)
            if s_idx < int(scene_start) or s_idx > end_s:
                continue
            has_local_clip = (
                sc.asset_mode == "custom_upload"
                and bool((sc.custom_asset_path or "").strip())
                and Path(str(sc.custom_asset_path)).exists()
                and Path(str(sc.custom_asset_path)).stat().st_size > 16384
            )
            if skip_attached_scenes and has_local_clip:
                continue
            target_indices.append(s_idx)

        if target_indices:
            sel_indices, scene_payloads = build_flow_mcp_scene_payloads(
                agent1=agent1,
                agent2=agent2,
                cinema_preset=cinema_preset,
                video_model=video_model,
                duration_sec=duration_sec,
                resolution=resolution,
                max_credits=max_credits_per_clip,
                download_quality=download_quality,
                chain_previous=chain_previous,
                scene_indices=target_indices,
                available_character_names=existing_char_names,
            )

            # Optional Project Memory Sync (Visuals + Locked Characters + Consistent Soundscape/Foley Lock)
            memory_text = format_flow_agent_memory_block(
                topic=agent2.topic,
                niche=agent2.niche,
                character_bible=agent1.character_bible,
                cinema_preset=cinema_preset,
                character_anchor_prompt=agent1.character_anchor_prompt,
                audio_lock_mode=audio_lock_mode,
                custom_audio_lock=custom_audio_lock,
                bgm_style_reference=agent1.bgm_style_reference,
            )
            memory_title = f"OMNI STUDIO — {agent2.topic[:48]}"

            if generation_mode == "agent_bulk_6" and not chain_previous:
                if sync_memory:
                    _report(15, "Syncing Project Memory (Visual Style + Characters + Soundscape Lock) to Google Flow...")
                    try:
                        mem_res = mcp.agent_memory(title=memory_title, description=memory_text)
                        summary["memory_synced"] = bool(isinstance(mem_res, dict) and mem_res.get("updated", True))
                    except Exception as mem_exc:
                        logger.warning("Flow Agent Memory sync skipped: %s", mem_exc)

                chunk_sz = max(1, min(8, int(batch_size)))
                char_refs: List[Dict[str, str]] = []
                seen_cr: set = set()
                for ch in parsed_chars[:6]:
                    exact_n = _resolve_flow_char_ref_name(ch, existing_char_names)
                    if exact_n and exact_n not in seen_cr:
                        seen_cr.add(exact_n)
                        char_refs.append({"image": f"asset:{exact_n}", "name": exact_n})

                total_target = len(sel_indices)
                processed_so_far = 0
                num_chunks = max(1, (total_target + chunk_sz - 1) // chunk_sz)

                for c_idx in range(num_chunks):
                    c_start = c_idx * chunk_sz
                    c_end = min(total_target, c_start + chunk_sz)
                    chunk_nums = sel_indices[c_start:c_end]
                    chunk_objs = scene_payloads[c_start:c_end]
                    chunk_prompts = [p["prompt"] for p in chunk_objs]
                    chunk_scene_refs: List[List[str]] = []
                    for p_obj in chunk_objs:
                        r_names = [
                            r.split("asset:", 1)[1].strip()
                            for r in (p_obj.get("reference_images") or [])
                            if isinstance(r, str) and r.startswith("asset:")
                        ]
                        chunk_scene_refs.append(r_names)

                    _report(
                        18 + int((processed_so_far / max(1, total_target)) * 56),
                        f"Phase 2 (Flow Agent Bulk Batch {c_idx + 1}/{num_chunks}): Scenes {chunk_nums[0]:02d}–{chunk_nums[-1]:02d} ({len(chunk_nums)} clips at once)...",
                    )
                    av_res = mcp.agent_videos(
                        project=flow_proj_slug,
                        scenes=chunk_prompts,
                        scene_numbers=chunk_nums,
                        batch_size=len(chunk_prompts),
                        aspect_ratio="16:9",
                        model=video_model,
                        duration=duration_sec,
                        download_quality=download_quality,
                        references=char_refs if char_refs else None,
                        scene_references=chunk_scene_refs if char_refs else None,
                    )
                    av_jobs = av_res.get("jobs") if isinstance(av_res, dict) else []
                    av_ids = [str(j.get("id", "")) for j in av_jobs if j.get("id")]

                    def _on_bulk_done(job: Dict[str, Any]) -> None:
                        files = [Path(f) for f in (job.get("files") or []) if f]
                        attached_in_chunk: set[int] = set()
                        for fpath in files:
                            if not fpath.exists() or fpath.suffix.lower() not in (".mp4", ".mov", ".webm"):
                                continue
                            m_sc = re.search(r"scene[-_]?(\d{1,3})", fpath.stem, flags=re.IGNORECASE)
                            if not m_sc:
                                continue
                            s_num = int(m_sc.group(1))
                            if s_num not in scenes_by_idx:
                                continue
                            dest = custom_dir / f"scene_{s_num:03d}_flow{fpath.suffix.lower()}"
                            shutil.copy2(fpath, dest)
                            list_pos = scenes_by_idx[s_num]
                            upd_a2["scenes"][list_pos]["custom_asset_path"] = str(dest)
                            upd_a2["scenes"][list_pos]["asset_mode"] = "custom_upload"
                            attached_in_chunk.add(s_num)
                            if s_num not in summary["scenes_attached"]:
                                summary["scenes_attached"].append(s_num)
                        if attached_in_chunk and db is not None:
                            try:
                                db.update_project_stage(project_id, agent2_data=upd_a2)
                            except Exception as db_exc:
                                logger.warning("Failed to persist bulk Flow scenes: %s", db_exc)
                        if isinstance(job.get("credits"), (int, float)):
                            summary["total_credits_used"] += int(job["credits"])

                    def _on_bulk_progress(_d: int, _t: int, detail: str) -> None:
                        pct = 18 + int((processed_so_far / max(1, total_target)) * 56)
                        _report(pct, f"Phase 2 (Batch {c_idx + 1}/{num_chunks} · S{chunk_nums[0]:02d}–S{chunk_nums[-1]:02d}): {detail}")

                    fin_av = _poll_jobs_until_done(
                        mcp,
                        av_ids,
                        on_job_done=_on_bulk_done,
                        on_progress=_on_bulk_progress,
                    )
                    for fj in fin_av:
                        for miss_n in (fj.get("failed_scenes") or []):
                            summary["scenes_failed"].append(
                                {"scene_index": int(miss_n), "status": "missing", "error": fj.get("note") or fj.get("error") or "Dropped by Flow Agent"}
                            )
                        if fj.get("status") != "done" and not fj.get("failed_scenes"):
                            for cn in chunk_nums:
                                if cn not in summary["scenes_attached"]:
                                    summary["scenes_failed"].append(
                                        {"scene_index": int(cn), "status": fj.get("status"), "error": fj.get("error") or ""}
                                    )
                    processed_so_far += len(chunk_nums)
            else:
                eff_conc = 1 if chain_previous else max(1, min(4, int(concurrency)))
                mode_note = f"{eff_conc}x parallel" if eff_conc > 1 else "sequential"
                _report(16, f"Phase 2: Queuing {len(scene_payloads)} scene(s) in Google Flow ({video_model} · {mode_note})...")
                gen_res = mcp.generate(project=flow_proj_slug, scenes=scene_payloads, concurrency=eff_conc)
                queued_jobs = gen_res.get("jobs") if isinstance(gen_res, dict) else []
                job_to_scene: Dict[str, int] = {}
                job_ids: List[str] = []
                for j, s_idx in zip(queued_jobs, sel_indices):
                    jid = str(j.get("id", ""))
                    if jid:
                        job_ids.append(jid)
                        job_to_scene[jid] = s_idx

                def _on_scene_done(job: Dict[str, Any]) -> None:
                    jid = str(job.get("id", ""))
                    s_idx = job_to_scene.get(jid)
                    if s_idx is None:
                        return
                    files = [Path(f) for f in (job.get("files") or []) if f]
                    vid = next((f for f in files if f.suffix.lower() in (".mp4", ".mov", ".webm") and f.exists()), None)
                    if vid is None:
                        return
                    dest = custom_dir / f"scene_{s_idx:03d}_flow{vid.suffix.lower()}"
                    shutil.copy2(vid, dest)
                    list_pos = scenes_by_idx.get(s_idx)
                    if list_pos is not None:
                        upd_a2["scenes"][list_pos]["custom_asset_path"] = str(dest)
                        upd_a2["scenes"][list_pos]["asset_mode"] = "custom_upload"
                        if db is not None:
                            try:
                                db.update_project_stage(project_id, agent2_data=upd_a2)
                            except Exception as db_exc:
                                logger.warning("Failed to persist attached Flow scene %s: %s", s_idx, db_exc)
                    summary["scenes_attached"].append(s_idx)
                    if isinstance(job.get("credits"), (int, float)):
                        summary["total_credits_used"] += int(job["credits"])

                def _on_scene_progress(done_n: int, total_n: int, detail: str) -> None:
                    pct = 18 + int((done_n / max(1, total_n)) * 58)
                    _report(pct, f"Phase 2 (16:9 Clips): {detail}")

                final_jobs = _poll_jobs_until_done(
                    mcp,
                    job_ids,
                    on_job_done=_on_scene_done,
                    on_progress=_on_scene_progress,
                )
                for j in final_jobs:
                    jid = str(j.get("id", ""))
                    s_idx = job_to_scene.get(jid)
                    if j.get("status") != "done" and s_idx is not None:
                        summary["scenes_failed"].append(
                            {"scene_index": s_idx, "status": j.get("status"), "error": j.get("error") or j.get("note") or ""}
                        )
        else:
            _report(75, "Phase 2: All selected scenes already have clips attached — skipping generation.")

    # ------------------------------------------------------------------
    # PHASE 3A: Auto-Sew Attached 16:9 Clips into `flow_sewn_master_16x9.mp4`
    # ------------------------------------------------------------------
    if auto_sew_16x9:
        ordered_clips: List[Path] = []
        for s_dict in sorted(upd_a2["scenes"], key=lambda x: int(x["scene_index"])):
            p_raw = (s_dict.get("custom_asset_path") or "").strip()
            if p_raw:
                p_obj = Path(p_raw)
                if p_obj.exists() and p_obj.suffix.lower() in (".mp4", ".mov", ".webm") and p_obj.stat().st_size > 16384:
                    ordered_clips.append(p_obj)

        if ordered_clips:
            sewn_dst = custom_dir / "flow_sewn_master_16x9.mp4"
            _report(78, f"Phase 3: Sewing {len(ordered_clips)} clips into flow_sewn_master_16x9.mp4...")
            sewed_ok = False
            try:
                asm = mcp.assemble(
                    project=flow_proj_slug,
                    clips=[str(p.resolve()) for p in ordered_clips],
                    output_name="final_flow_video_16x9",
                    clip_volume=1.0,
                    remove_watermark=remove_watermark,
                )
                asm_file = asm.get("file") or asm.get("output") or asm.get("path") if isinstance(asm, dict) else None
                if asm_file and Path(asm_file).exists() and Path(asm_file).stat().st_size > 16384:
                    shutil.copy2(Path(asm_file), sewn_dst)
                    sewed_ok = True
            except Exception as asm_exc:
                logger.warning("flow-mcp /api/assemble failed (%s); falling back to local FFmpeg.", asm_exc)

            if not sewed_ok:
                _stitch_clips_with_local_ffmpeg(ordered_clips, sewn_dst)
            summary["sewn_master_path"] = str(sewn_dst)

    # ------------------------------------------------------------------
    # PHASE 3B: Optional Native 9:16 Hook Short Clips
    # ------------------------------------------------------------------
    if generate_short_9x16:
        short_payloads = build_flow_mcp_short_payloads(
            agent1=agent1,
            agent2=agent2,
            cinema_preset=cinema_preset,
            video_model=video_model,
            resolution=resolution,
            max_credits=max_credits_per_clip,
            download_quality=download_quality,
            available_character_names=existing_char_names,
        )
        if short_payloads:
            _report(84, f"Phase 3 (9:16 Shorts): Queuing {len(short_payloads)} native vertical Hook Short clip(s)...")
            s_res = mcp.generate(
                project=f"{flow_proj_slug}_shorts",
                scenes=short_payloads,
                concurrency=min(2, max(1, int(concurrency))),
            )
            s_jobs = s_res.get("jobs") if isinstance(s_res, dict) else []
            s_ids = [str(j.get("id", "")) for j in s_jobs if j.get("id")]
            short_slot = {jid: idx for idx, jid in enumerate(s_ids, start=1)}

            def _on_short_done(job: Dict[str, Any]) -> None:
                slot = short_slot.get(str(job.get("id", "")), 1)
                files = [Path(f) for f in (job.get("files") or []) if f]
                vid = next((f for f in files if f.suffix.lower() in (".mp4", ".mov", ".webm") and f.exists()), None)
                if vid:
                    dst = custom_dir / f"flow_short_9x16_{slot:02d}.mp4"
                    shutil.copy2(vid, dst)
                    summary["short_paths"].append(str(dst))
                if isinstance(job.get("credits"), (int, float)):
                    summary["total_credits_used"] += int(job["credits"])

            _poll_jobs_until_done(
                mcp,
                s_ids,
                on_job_done=_on_short_done,
                on_progress=lambda d, t, txt: _report(84 + int((d / max(1, t)) * 7), f"Phase 3 (9:16 Shorts): {txt}"),
            )

    # ------------------------------------------------------------------
    # PHASE 4: Optional 16:9 + 9:16 Thumbnails
    # ------------------------------------------------------------------
    if generate_thumbnails:
        thumb_payloads = build_flow_mcp_thumbnail_payloads(
            agent1=agent1,
            image_model=image_model,
            download_quality=download_quality,
            available_character_names=existing_char_names,
        )
        if thumb_payloads:
            _report(92, "Phase 4: Generating 16:9 + 9:16 Thumbnails in Google Flow...")
            t_res = mcp.generate(
                project=f"{flow_proj_slug}_thumbs",
                scenes=thumb_payloads,
                concurrency=min(2, max(1, int(concurrency))),
            )
            t_jobs = t_res.get("jobs") if isinstance(t_res, dict) else []
            t_ids = [str(j.get("id", "")) for j in t_jobs if j.get("id")]
            thumb_targets = {
                t_ids[0]: ("thumb_16x9_path", custom_dir / "flow_thumb_16x9.png"),
            }
            if len(t_ids) >= 2:
                thumb_targets[t_ids[1]] = ("thumb_9x16_path", custom_dir / "flow_thumb_9x16.png")

            def _on_thumb_done(job: Dict[str, Any]) -> None:
                tgt = thumb_targets.get(str(job.get("id", "")))
                if not tgt:
                    return
                key_name, dst_png = tgt
                files = [Path(f) for f in (job.get("files") or []) if f]
                img = next(
                    (f for f in files if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and f.exists()),
                    None,
                )
                if img:
                    _save_image_as_png(img, dst_png)
                    summary[key_name] = str(dst_png)
                if isinstance(job.get("credits"), (int, float)):
                    summary["total_credits_used"] += int(job["credits"])

            _poll_jobs_until_done(
                mcp,
                t_ids,
                on_job_done=_on_thumb_done,
                on_progress=lambda d, t, txt: _report(92 + int((d / max(1, t)) * 6), f"Phase 4 (Thumbnails): {txt}"),
            )

    summary["updated_agent2"] = upd_a2
    _report(99, f"Flow MCP complete! {len(summary['scenes_attached'])} clip(s) attached.")
    return summary


def run_flow_zero_credit_images_pipeline(
    *,
    project_id: str,
    task_key: str,
    agent1: Agent1Output,
    agent2: Agent2Output,
    custom_dir: Path,
    cinema_preset: Optional[str] = None,
    db: Any = None,
    client: Optional[FlowMCPClient] = None,
    create_new_flow_project: bool = False,
    sync_characters: bool = True,
    skip_attached_scenes: bool = True,
    scene_start: int = 1,
    scene_end: Optional[int] = None,
    image_generation_mode: str = "agent_bulk_images",
    concurrency: int = 3,
    download_quality: str = "original",
    reference_previous: bool = False,
    generate_thumbnails: bool = True,
    image_model: str = "Nano Banana 3",
) -> Dict[str, Any]:
    """
    Generates 16:9 scene stills (and optional 16:9 + 9:16 thumbnails) at 0 Google Flow credits
    using Nano Banana 3 / Pro / 2.1 (`POST /api/agent` or `POST /api/generate` with `max_credits=0`),
    attaching each `.png` directly into `agent2_data` for `$0` Ken-Burns cinema rendering!
    """
    custom_dir = Path(custom_dir)
    custom_dir.mkdir(parents=True, exist_ok=True)
    mcp = client or FlowMCPClient()
    flow_proj_slug = f"{sanitize_slug(agent2.topic)[:32]}_{project_id[:8]}_img0cr"

    def _report(pct: int, msg: str) -> None:
        logger.info("[Flow0Cr %s] %d%% — %s", project_id[:8], pct, msg)
        if db is not None:
            try:
                db.upsert_job(
                    job_id=task_key,
                    project_id=project_id,
                    job_type="zero_cost_visuals",
                    label=f"Flow 0-Cr Images: {agent2.topic[:24]}",
                    scene_index=0,
                    status="running",
                    progress_pct=max(2, min(99, int(pct))),
                    message=msg,
                )
            except Exception:
                pass

    _report(2, "Connecting to local flow-mcp (0-Credit Nano Banana mode)...")
    if not mcp.health(timeout=2.5):
        raise FlowMCPError(
            f"Local flow-mcp server is not reachable at {mcp.base_url}. "
            "Start `cd ~/flow-mcp && npm run studio` first."
        )

    st = mcp.status(detailed=True)
    flow_state = st.get("flow") if isinstance(st, dict) else {}
    if isinstance(flow_state, dict) and (flow_state.get("signed_in") is False or flow_state.get("signedIn") is False):
        raise FlowMCPError("Google Flow is not signed in. Run `cd ~/flow-mcp && npm run login` first.")

    summary: Dict[str, Any] = {
        "flow_project": flow_proj_slug,
        "characters_created": [],
        "scenes_attached": [],
        "scenes_failed": [],
        "thumb_16x9_path": "",
        "thumb_9x16_path": "",
        "total_credits_used": 0,
    }

    if create_new_flow_project:
        _report(5, f"Creating fresh Flow project '{agent2.topic[:36]}'...")
        mcp.new_project(title=agent2.topic[:60])
    else:
        mcp.ensure_project_open(title=agent2.topic[:60])

    existing_char_names: List[str] = []
    parsed_chars = _apply_channel_cast_locks_to_parsed_chars(
        parse_characters_from_bible(
            agent1.character_bible,
            agent1.character_anchor_prompt,
            cinema_preset=cinema_preset,
            niche=agent2.niche,
        ),
        db=db,
        project_id=project_id,
    )
    if sync_characters and parsed_chars:
        _report(8, "Checking existing characters in Google Flow (0 credits)...")
        try:
            existing_list = mcp.characters()
            existing_char_names = [
                str(c.get("name", "")).strip() for c in existing_list if isinstance(c, dict) and c.get("name")
            ]
        except Exception:
            existing_char_names = []
        existing_low = {n.lower() for n in existing_char_names}
        for c_i, ch in enumerate(parsed_chars, start=1):
            c_name = ch["name"].strip()
            if c_name.lower() in existing_low:
                continue
            _report(8 + int((c_i / max(1, len(parsed_chars))) * 6), f"Syncing 0-credit Character '{c_name}'...")
            try:
                locked_img = str(ch.get("locked_portrait_path") or "").strip()
                locked_p = (Path(locked_img) if Path(locked_img).is_absolute() else (Path(__file__).resolve().parent.parent / locked_img)) if locked_img else None
                if locked_p and locked_p.is_file() and locked_p.stat().st_size > 4096:
                    mcp.character(
                        name=c_name,
                        image=str(locked_p.resolve()),
                        look=str(ch.get("description") or ch["portrait_prompt"])[:1200],
                    )
                else:
                    mcp.character(name=c_name, describe=ch["portrait_prompt"][:1200], aspect_ratio="16:9")
                existing_char_names.append(c_name)
                existing_low.add(c_name.lower())
                summary["characters_created"].append(c_name)
            except Exception as exc:
                logger.warning("0-cr character sync failed for '%s': %s", c_name, exc)

    upd_a2 = agent2.model_dump()
    scenes_by_idx = {int(s["scene_index"]): idx for idx, s in enumerate(upd_a2["scenes"])}
    end_s = int(scene_end) if scene_end is not None else len(agent2.scenes)
    target_indices: List[int] = []
    for sc in agent2.scenes:
        s_idx = int(sc.scene_index)
        if s_idx < int(scene_start) or s_idx > end_s:
            continue
        has_local_asset = (
            sc.asset_mode == "custom_upload"
            and bool((sc.custom_asset_path or "").strip())
            and Path(str(sc.custom_asset_path)).exists()
            and Path(str(sc.custom_asset_path)).stat().st_size > 16384
        )
        if skip_attached_scenes and has_local_asset:
            continue
        target_indices.append(s_idx)

    if target_indices:
        flow_ar = "9:16" if getattr(agent1, "video_format", "long_and_short") == "short_only" else "16:9"
        sel_indices, img_payloads = build_flow_mcp_zero_credit_image_payloads(
            agent1=agent1,
            agent2=agent2,
            cinema_preset=cinema_preset,
            image_model=image_model,
            aspect_ratio=flow_ar,
            download_quality=download_quality,
            reference_previous=reference_previous,
            scene_indices=target_indices,
            available_character_names=existing_char_names,
        )

        char_refs: List[Dict[str, str]] = []
        seen_cr_z: set = set()
        for ch in parsed_chars[:6]:
            exact_n = _resolve_flow_char_ref_name(ch, existing_char_names)
            if exact_n and exact_n not in seen_cr_z:
                seen_cr_z.add(exact_n)
                char_refs.append({"image": f"asset:{exact_n}", "name": exact_n})

        if image_generation_mode == "agent_bulk_images" and not reference_previous:
            chunk_sz = 10
            num_chunks = max(1, (len(sel_indices) + chunk_sz - 1) // chunk_sz)
            done_so_far = 0
            for c_idx in range(num_chunks):
                c0 = c_idx * chunk_sz
                c1 = min(len(sel_indices), c0 + chunk_sz)
                chunk_nums = sel_indices[c0:c1]
                chunk_objs = img_payloads[c0:c1]
                chunk_prompts = [p["prompt"] for p in chunk_objs]
                chunk_scene_refs = [
                    [r.split("asset:", 1)[1].strip() for r in (p.get("reference_images") or []) if isinstance(r, str) and r.startswith("asset:")]
                    for p in chunk_objs
                ]
                _report(
                    16 + int((done_so_far / max(1, len(sel_indices))) * 64),
                    f"Flow {image_model} Batch {c_idx + 1}/{num_chunks}: Scenes {chunk_nums[0]:02d}–{chunk_nums[-1]:02d} (0 cr)...",
                )
                ai_res = mcp.agent_images(
                    project=flow_proj_slug,
                    scenes=chunk_prompts,
                    aspect_ratio=flow_ar,
                    download_quality=download_quality,
                    references=char_refs if char_refs else None,
                    scene_references=chunk_scene_refs if char_refs else None,
                )
                ai_jobs = ai_res.get("jobs") if isinstance(ai_res, dict) else []
                ai_ids = [str(j.get("id", "")) for j in ai_jobs if j.get("id")]

                def _on_agent_img_done(job: Dict[str, Any]) -> None:
                    files = [
                        Path(f) for f in (job.get("files") or [])
                        if f and Path(f).exists() and Path(f).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
                    ]
                    if not files:
                        return
                    attached_any = False
                    # Match by scene-NN filename if present, else positional in chunk_nums
                    unmatched_files: List[Path] = []
                    used_nums: set = set()
                    for fpath in files:
                        m_sc = re.search(r"scene[-_]?(\d{1,3})", fpath.stem, flags=re.IGNORECASE)
                        if m_sc and int(m_sc.group(1)) in chunk_nums:
                            s_num = int(m_sc.group(1))
                            used_nums.add(s_num)
                            dst_png = custom_dir / f"scene_{s_num:03d}_flow_img.png"
                            _save_image_as_png(fpath, dst_png)
                            pos = scenes_by_idx[s_num]
                            upd_a2["scenes"][pos]["custom_asset_path"] = str(dst_png)
                            upd_a2["scenes"][pos]["asset_mode"] = "custom_upload"
                            if s_num not in summary["scenes_attached"]:
                                summary["scenes_attached"].append(s_num)
                            attached_any = True
                        else:
                            unmatched_files.append(fpath)
                    rem_nums = [n for n in chunk_nums if n not in used_nums]
                    for fpath, s_num in zip(unmatched_files, rem_nums):
                        dst_png = custom_dir / f"scene_{s_num:03d}_flow_img.png"
                        _save_image_as_png(fpath, dst_png)
                        pos = scenes_by_idx[s_num]
                        upd_a2["scenes"][pos]["custom_asset_path"] = str(dst_png)
                        upd_a2["scenes"][pos]["asset_mode"] = "custom_upload"
                        if s_num not in summary["scenes_attached"]:
                            summary["scenes_attached"].append(s_num)
                        attached_any = True
                    if attached_any and db is not None:
                        db.update_project_stage(project_id, agent2_data=upd_a2)

                _poll_jobs_until_done(
                    mcp,
                    ai_ids,
                    on_job_done=_on_agent_img_done,
                    on_progress=lambda _d, _t, txt: _report(
                        16 + int((done_so_far / max(1, len(sel_indices))) * 64),
                        f"{image_model} (Batch {c_idx + 1}/{num_chunks}): {txt}",
                    ),
                )
                done_so_far += len(chunk_nums)
        else:
            eff_conc = 1 if reference_previous else max(1, min(4, int(concurrency)))
            _report(16, f"Queuing {len(img_payloads)} 0-credit {image_model} image(s)...")
            gen_res = mcp.generate(project=flow_proj_slug, scenes=img_payloads, concurrency=eff_conc)
            q_jobs = gen_res.get("jobs") if isinstance(gen_res, dict) else []
            job_to_sc = {str(j["id"]): s_idx for j, s_idx in zip(q_jobs, sel_indices) if j.get("id")}
            j_ids = list(job_to_sc.keys())

            def _on_single_img_done(job: Dict[str, Any]) -> None:
                s_idx = job_to_sc.get(str(job.get("id", "")))
                if s_idx is None:
                    return
                files = [Path(f) for f in (job.get("files") or []) if f]
                img = next(
                    (f for f in files if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and f.exists()),
                    None,
                )
                if not img:
                    return
                dst_png = custom_dir / f"scene_{s_idx:03d}_flow_img.png"
                _save_image_as_png(img, dst_png)
                pos = scenes_by_idx.get(s_idx)
                if pos is not None:
                    upd_a2["scenes"][pos]["custom_asset_path"] = str(dst_png)
                    upd_a2["scenes"][pos]["asset_mode"] = "custom_upload"
                    if db is not None:
                        db.update_project_stage(project_id, agent2_data=upd_a2)
                if s_idx not in summary["scenes_attached"]:
                    summary["scenes_attached"].append(s_idx)

            fin_j = _poll_jobs_until_done(
                mcp,
                j_ids,
                on_job_done=_on_single_img_done,
                on_progress=lambda d, t, txt: _report(18 + int((d / max(1, t)) * 64), f"0-Credit Images: {txt}"),
            )
            for j in fin_j:
                s_idx = job_to_sc.get(str(j.get("id", "")))
                if j.get("status") != "done" and s_idx is not None:
                    summary["scenes_failed"].append({"scene_index": s_idx, "error": j.get("error") or j.get("note") or ""})

    if generate_thumbnails:
        flow_video_ref: Optional[Path] = next(
            (p for p in [custom_dir / "scene_001_flow_img.png", *sorted(custom_dir.glob("scene_*_flow_img.png"))] if p.exists() and p.stat().st_size > 16384),
            None,
        )
        sc1_hint = (agent2.scenes[0].visual_prompt_veo_omni or "").strip()[:180] if agent2.scenes else ""
        thumb_models = [image_model] + [
            m for m in ("Nano Banana 3", "Nano Banana Pro", "Nano Banana 2.1") if m != image_model
        ]
        for t_model in thumb_models:
            if summary.get("thumb_16x9_path"):
                break
            thumb_payloads = build_flow_mcp_thumbnail_payloads(
                agent1=agent1,
                image_model=t_model,
                download_quality=download_quality,
                available_character_names=existing_char_names,
                video_reference_image_path=flow_video_ref,
                scene_visual_hint=sc1_hint,
            )
            if not thumb_payloads:
                continue
            _report(88, f"Generating 0-credit 16:9 + 9:16 {t_model} thumbnails...")
            try:
                t_res = mcp.generate(project=f"{flow_proj_slug}_thumbs", scenes=thumb_payloads, concurrency=2)
                t_jobs = t_res.get("jobs") if isinstance(t_res, dict) else []
                t_ids = [str(j.get("id", "")) for j in t_jobs if j.get("id")]
                thumb_targets = {t_ids[0]: ("thumb_16x9_path", custom_dir / "flow_thumb_16x9.png")} if t_ids else {}
                if len(t_ids) >= 2:
                    thumb_targets[t_ids[1]] = ("thumb_9x16_path", custom_dir / "flow_thumb_9x16.png")

                def _on_t_done(job: Dict[str, Any]) -> None:
                    tgt = thumb_targets.get(str(job.get("id", "")))
                    if not tgt:
                        return
                    key_name, dst_png = tgt
                    files = [Path(f) for f in (job.get("files") or []) if f]
                    img = next((f for f in files if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and f.exists()), None)
                    if img:
                        _save_image_as_png(img, dst_png)
                        summary[key_name] = str(dst_png)

                _poll_jobs_until_done(mcp, t_ids, on_job_done=_on_t_done)
            except Exception as th_exc:
                logger.info("Flow thumbnail batch (%s) fell back: %s", t_model, th_exc)

    summary["updated_agent2"] = upd_a2
    _report(99, f"0-Credit Nano Banana images complete! {len(summary['scenes_attached'])} scene(s) attached.")
    return summary


def run_flow_hybrid_cinema_pipeline(
    *,
    project_id: str,
    task_key: str,
    agent1: Agent1Output,
    agent2: Agent2Output,
    custom_dir: Path,
    cinema_preset: Optional[str] = None,
    db: Any = None,
    client: Optional[FlowMCPClient] = None,
    create_new_flow_project: bool = False,
    sync_characters: bool = True,
    hero_scene_indices: Optional[Sequence[int]] = None,
    hero_video_model: str = "Veo 3.1 - Lite",
    hero_resolution: str = "720p",
    hero_duration_sec: int = 8,
    hero_max_credits: int = 30,
    image_model: str = "Nano Banana 3",
    download_quality: str = "upscaled",
    concurrency: int = 3,
    skip_attached_scenes: bool = True,
    generate_thumbnails: bool = True,
    full_hybrid_anim: bool = False,
    max_flow_video_clips: int = 6,
    max_veo_lite_clips: int = 8,
) -> Dict[str, Any]:
    """
    Highest-Quality Hybrid Cinema Pipeline powered by Google AI Ultra's included Google Flow MCP:
      1. Auto-opens or reuses a Google Flow project (`ensure_project_open`) — never stalls on `inProject=False`.
      2. Syncs recurring characters via 0-credit `flow_character` for 100% locked faces, crowns, armor & outfits.
      3. Generates **Hero Motion Video Clips** (`Veo 3.1 - Lite` by default for lowest Flow credit burn — 50%
         cheaper on Ultra — or `Omni 1.2 Flash` when native synchronized audio/Foley motion is required,
         upscaled FREE to 1080p) for the highest-retention scenes (Opening Hook + Climax by default).
      4. Generates **0-credit 2K Nano Banana artwork** (`download_quality='upscaled'`, `max_credits=0`) with
         character lock for all remaining scenes (`concurrency=3`).
      5. Generates **0-credit 2K 16:9 + 9:16 YouTube Thumbnails** using locked characters.
      6. Incrementally attaches every `.mp4` and `.png` into `agent2_data` & SQLite `omni_studio.db`.
    """
    custom_dir = Path(custom_dir)
    custom_dir.mkdir(parents=True, exist_ok=True)
    mcp = client or FlowMCPClient()
    flow_proj_slug = f"{sanitize_slug(agent2.topic)[:30]}_{project_id[:8]}_hyb"
    flow_ar = "9:16" if getattr(agent1, "video_format", "long_and_short") == "short_only" else "16:9"

    def _report(pct: int, msg: str) -> None:
        logger.info("[FlowHybrid %s] %d%% — %s", project_id[:8], pct, msg)
        if db is not None:
            try:
                db.upsert_job(
                    job_id=task_key,
                    project_id=project_id,
                    job_type="flow_hybrid_cinema",
                    label=f"Flow Hybrid Cinema: {agent2.topic[:24]}",
                    scene_index=0,
                    status="running",
                    progress_pct=max(2, min(99, int(pct))),
                    message=msg,
                )
            except Exception:
                pass

    _report(2, "Connecting to local Google Flow MCP (Hybrid Cinema 1080p/2K mode)...")
    if not mcp.health(timeout=2.5):
        raise FlowMCPError(
            f"Local flow-mcp server is not reachable at {mcp.base_url}. "
            "Ensure Antigravity's Flow MCP server is running."
        )

    if create_new_flow_project:
        _report(4, f"Creating fresh Flow project '{agent2.topic[:44]}'...")
        mcp.new_project(title=agent2.topic[:60])
    else:
        mcp.ensure_project_open(title=agent2.topic[:60])

    summary: Dict[str, Any] = {
        "flow_project": flow_proj_slug,
        "characters_created": [],
        "characters_existing": [],
        "hero_video_scenes": [],
        "veo_lite_scenes": [],
        "image_scenes": [],
        "scenes_attached": [],
        "scenes_failed": [],
        "thumb_16x9_path": "",
        "thumb_9x16_path": "",
        "total_credits_used": 0,
        "quota_state": None,
    }

    # 1. Sync 0-Credit Locked Characters (+ Channel-Wide Cast Lock Vault!)
    existing_char_names: List[str] = []
    parsed_chars = _apply_channel_cast_locks_to_parsed_chars(
        parse_characters_from_bible(
            agent1.character_bible,
            agent1.character_anchor_prompt,
            cinema_preset=cinema_preset,
            niche=agent2.niche,
        ),
        db=db,
        project_id=project_id,
    )
    if sync_characters and parsed_chars:
        _report(7, "Syncing 0-credit Character Identity Lock sheets in Google Flow...")
        try:
            existing_list = mcp.characters(auto_open_project=False)
            existing_char_names = [
                str(c.get("name", "")).strip() for c in existing_list if isinstance(c, dict) and c.get("name")
            ]
        except Exception:
            existing_char_names = []
        summary["characters_existing"] = list(existing_char_names)
        existing_low = {n.lower() for n in existing_char_names}
        for c_i, ch in enumerate(parsed_chars[:6], start=1):
            c_name = ch["name"].strip()
            if _resolve_flow_char_ref_name(ch, existing_char_names) or c_name.lower() in existing_low:
                continue
            _report(7 + int((c_i / max(1, len(parsed_chars[:6]))) * 7), f"Locking 0-credit Flow Character '{c_name}'...")
            try:
                locked_img = str(ch.get("locked_portrait_path") or "").strip()
                locked_p = (Path(locked_img) if Path(locked_img).is_absolute() else (Path(__file__).resolve().parent.parent / locked_img)) if locked_img else None
                if locked_p and locked_p.is_file() and locked_p.stat().st_size > 4096:
                    mcp.character(
                        name=c_name,
                        image=str(locked_p.resolve()),
                        look=str(ch.get("description") or ch["portrait_prompt"])[:1200],
                        auto_open_project=False,
                    )
                else:
                    mcp.character(
                        name=c_name,
                        describe=ch["portrait_prompt"][:1200],
                        aspect_ratio="3:4",
                        auto_open_project=False,
                    )
                existing_char_names.append(c_name)
                existing_low.add(c_name.lower())
                summary["characters_created"].append(c_name)
            except Exception as exc:
                logger.warning("Flow character lock failed for '%s': %s", c_name, exc)

    # 2. Partition pending scenes into Hero Motion Videos vs. 0-Credit 2K Stills
    upd_a2 = agent2.model_dump()
    scenes_by_idx = {int(s["scene_index"]): idx for idx, s in enumerate(upd_a2["scenes"])}
    all_indices = [int(sc.scene_index) for sc in agent2.scenes]

    if hero_scene_indices is not None:
        hero_set = {int(i) for i in hero_scene_indices if int(i) in scenes_by_idx}
    else:
        hero_set = set()
        if all_indices:
            hero_set.add(all_indices[0])  # Scene 1: Scroll-stopping Hook!
        climax_sc = next(
            (sc for sc in agent2.scenes if "climax" in str(sc.beat_phase or "").lower()),
            agent2.scenes[int(len(agent2.scenes) * 0.72)] if len(agent2.scenes) >= 4 else None,
        )
        if climax_sc is not None:
            hero_set.add(int(climax_sc.scene_index))

    pending_hero: List[int] = []
    pending_imgs: List[int] = []
    pending_veo_i2v: set[int] = set()
    quota_state: Optional[Dict[str, Any]] = None

    if full_hybrid_anim:
        from backend.hybrid_video_router import (
            animate_image_via_vertex_veo_lite,
            decide_scene_animation_backend,
            get_quota_guardrail_status,
        )

        quota_state = get_quota_guardrail_status(db, flow_url=mcp.base_url, query_flow_live=True)
        summary["quota_state"] = quota_state
        flow_cr_left = quota_state.get("flow_credits_remaining")
        flow_floor = int(quota_state.get("flow_floor") or 1500)
        flow_cap = max(0, int(max_flow_video_clips))
        veo_cap = max(0, int(max_veo_lite_clips))

        # Score Flow Omni candidates so we keep Hook + Climax + highest-impact dialogue moments
        # within `max_flow_video_clips` (prevents 60–90 min single-tab browser bottlenecks!)
        flow_candidates: List[Tuple[int, int]] = []
        veo_candidates: List[int] = []
        still_only: List[int] = []
        for sc in agent2.scenes:
            s_idx = int(sc.scene_index)
            has_local = (
                sc.asset_mode == "custom_upload"
                and bool((sc.custom_asset_path or "").strip())
                and Path(str(sc.custom_asset_path)).exists()
                and Path(str(sc.custom_asset_path)).stat().st_size > 16384
            )
            if skip_attached_scenes and has_local:
                continue
            choice = decide_scene_animation_backend(sc, quota_state)
            bp_low = str(sc.beat_phase or "").lower()
            n_char_lines = sum(
                1 for dl in (getattr(sc, "dialogue_lines", None) or [])
                if str((dl.get("speaker") if isinstance(dl, dict) else getattr(dl, "speaker", "")) or "").strip().lower()
                not in ("", "narrator", "voiceover", "सूत्रधार")
            )
            prio = (
                (100 if s_idx == 1 or "hook" in bp_low else 0)
                + (85 if "climax" in bp_low else 0)
                + min(40, n_char_lines * 15)
            )
            if choice == "flow_omni_360p":
                flow_candidates.append((prio, s_idx))
            elif choice == "vertex_veo_lite":
                veo_candidates.append(s_idx)
            else:
                still_only.append(s_idx)

        flow_candidates.sort(key=lambda pair: (-pair[0], pair[1]))
        chosen_flow_set: set[int] = set()
        overflow_from_flow: List[int] = []
        for _prio, s_idx in flow_candidates:
            if len(chosen_flow_set) < flow_cap and (flow_cr_left is None or (flow_cr_left - 8) >= flow_floor):
                chosen_flow_set.add(s_idx)
                if flow_cr_left is not None:
                    flow_cr_left -= 8
            else:
                overflow_from_flow.append(s_idx)

        pending_hero = sorted(chosen_flow_set)
        all_veo_pool = overflow_from_flow + veo_candidates
        if quota_state.get("vertex_allowed") and veo_cap > 0 and all_veo_pool:
            # Spread Veo Lite I2V clips evenly across the story arc up to `veo_cap`
            if len(all_veo_pool) <= veo_cap:
                chosen_veo = set(all_veo_pool)
            else:
                step_f = len(all_veo_pool) / float(veo_cap)
                chosen_veo = {all_veo_pool[min(len(all_veo_pool) - 1, int(i * step_f))] for i in range(veo_cap)}
        else:
            chosen_veo = set()

        pending_veo_i2v = set(chosen_veo)
        pending_imgs = sorted(set(overflow_from_flow + veo_candidates + still_only))
        _report(
            15,
            f"Hybrid Router plan (capped <= {flow_cap} Flow / {veo_cap} Veo): {len(pending_hero)} Flow Omni 360p clip(s) + "
            f"{len(pending_veo_i2v)} Vertex Veo 3.1 Lite 720p I2V clip(s) + "
            f"{max(0, len(pending_imgs) - len(pending_veo_i2v))} 0-credit 2K motion panel(s).",
        )
    else:
        for sc in agent2.scenes:
            s_idx = int(sc.scene_index)
            has_local = (
                sc.asset_mode == "custom_upload"
                and bool((sc.custom_asset_path or "").strip())
                and Path(str(sc.custom_asset_path)).exists()
                and Path(str(sc.custom_asset_path)).stat().st_size > 16384
            )
            if skip_attached_scenes and has_local:
                continue
            if s_idx in hero_set:
                pending_hero.append(s_idx)
            else:
                pending_imgs.append(s_idx)

    # 3. Generate Hero Motion Video Clips (True 1080p/720p Upscaled Cinema!)
    if pending_hero:
        eff_hero_max_cr = min(hero_max_credits, 15) if full_hybrid_anim else hero_max_credits
        h_indices, h_payloads = build_flow_mcp_scene_payloads(
            agent1=agent1,
            agent2=agent2,
            cinema_preset=cinema_preset,
            video_model=hero_video_model,
            duration_sec=hero_duration_sec,
            resolution=hero_resolution,
            max_credits=eff_hero_max_cr,
            download_quality=download_quality,
            chain_previous=False,
            scene_indices=pending_hero,
            available_character_names=existing_char_names,
        )
        for p_obj in h_payloads:
            p_obj["aspect_ratio"] = flow_ar
        _report(16, f"Rendering {len(h_payloads)} Hero AI Video clip(s) ({hero_video_model} · {download_quality})...")
        h_res = mcp.generate(
            project=f"{flow_proj_slug}_hero",
            scenes=h_payloads,
            concurrency=min(2, len(h_payloads)),
            auto_open_project=False,
        )
        h_jobs = h_res.get("jobs") if isinstance(h_res, dict) else []
        h_map = {str(j["id"]): s_idx for j, s_idx in zip(h_jobs, h_indices) if isinstance(j, dict) and j.get("id")}

        def _on_hero_done(job: Dict[str, Any]) -> None:
            s_idx = h_map.get(str(job.get("id", "")))
            if s_idx is None:
                return
            files = [Path(f) for f in (job.get("files") or []) if f]
            vid = next((f for f in files if f.suffix.lower() in (".mp4", ".mov", ".webm") and f.exists()), None)
            if not vid:
                return
            dst = custom_dir / f"scene_{s_idx:03d}_flow_hero{vid.suffix.lower()}"
            shutil.copy2(vid, dst)
            pos = scenes_by_idx.get(s_idx)
            if pos is not None:
                upd_a2["scenes"][pos]["custom_asset_path"] = str(dst)
                upd_a2["scenes"][pos]["asset_mode"] = "custom_upload"
                if db is not None:
                    db.update_project_stage(project_id, agent2_data=upd_a2)
            if s_idx not in summary["hero_video_scenes"]:
                summary["hero_video_scenes"].append(s_idx)
            if s_idx not in summary["scenes_attached"]:
                summary["scenes_attached"].append(s_idx)
            if isinstance(job.get("credits"), (int, float)):
                summary["total_credits_used"] += int(job["credits"])

        fin_h = _poll_jobs_until_done(
            mcp,
            list(h_map.keys()),
            on_job_done=_on_hero_done,
            on_progress=lambda d, t, txt: _report(18 + int((d / max(1, t)) * 24), f"Hero Video ({d}/{t}): {txt}"),
        )
        for fj in fin_h:
            s_idx = h_map.get(str(fj.get("id", "")))
            if fj.get("status") != "done" and s_idx is not None and s_idx not in summary["scenes_attached"]:
                # Gracefully degrade any failed hero clip to a 0-credit 2K still (+ optional Vertex I2V) so production never stalls!
                pending_imgs.append(s_idx)
                if full_hybrid_anim and quota_state and quota_state.get("vertex_allowed"):
                    pending_veo_i2v.add(s_idx)

    # 4. Generate 0-Credit 2K Nano Banana Stills for Remaining Scenes
    pending_imgs = sorted(set(pending_imgs))
    if pending_imgs:
        img_indices, img_payloads = build_flow_mcp_zero_credit_image_payloads(
            agent1=agent1,
            agent2=agent2,
            cinema_preset=cinema_preset,
            image_model=image_model,
            aspect_ratio=flow_ar,
            download_quality=download_quality,
            reference_previous=False,
            scene_indices=pending_imgs,
            available_character_names=existing_char_names,
        )
        _report(45, f"Generating {len(img_payloads)} 0-credit 2K Nano Banana scenes...")
        rem_indices = list(img_indices)
        rem_payloads = list(img_payloads)

        # Fast Batch Agent Path (`/api/agent`): attaches all locked character references ONCE,
        # pastes all prompts instantly via `insertText` with 0 inter-scene pause, and downloads 1 Collection ZIP!
        if len(rem_payloads) >= 2:
            try:
                ref_map_ag: Dict[str, Dict[str, str]] = {}
                scene_refs_ag: List[List[str]] = []
                batch_prompts_ag: List[str] = []
                for p_item in rem_payloads:
                    batch_prompts_ag.append(str(p_item.get("prompt") or ""))
                    s_rnames: List[str] = []
                    for r_str in (p_item.get("reference_images") or []):
                        r_clean = str(r_str).strip()
                        short_n = (r_clean[6:] if r_clean.lower().startswith("asset:") else Path(r_clean).stem)[:38].strip()
                        if short_n:
                            if short_n.lower() not in ref_map_ag and len(ref_map_ag) < 10:
                                ref_map_ag[short_n.lower()] = {"image": r_clean, "name": short_n, "kind": "character"}
                            if short_n.lower() in ref_map_ag:
                                s_rnames.append(ref_map_ag[short_n.lower()]["name"])
                    scene_refs_ag.append(s_rnames)

                ag_res = mcp.agent_images(
                    project=f"{flow_proj_slug}_ag_imgs",
                    scenes=batch_prompts_ag,
                    aspect_ratio=flow_ar,
                    download_quality=download_quality,
                    references=list(ref_map_ag.values()) if ref_map_ag else None,
                    scene_references=scene_refs_ag if ref_map_ag else None,
                    auto_open_project=False,
                )
                ag_jobs = [j for j in (ag_res.get("jobs") or []) if isinstance(j, dict) and j.get("id")]
                if ag_jobs:
                    fin_ag = _poll_jobs_until_done(
                        mcp,
                        [str(ag_jobs[0]["id"])],
                        on_progress=lambda d, t, txt: _report(50 + int((d / max(1, t)) * 30), f"Flow Batch Agent: {txt}"),
                    )
                    ag_j = fin_ag[0] if fin_ag else {}
                    ag_files = [Path(str(f)) for f in (ag_j.get("files") or []) if f]
                    next_rem_i: List[int] = []
                    next_rem_p: List[Dict[str, Any]] = []
                    for pos_k, (s_idx, p_item) in enumerate(zip(rem_indices, rem_payloads)):
                        stem_tag = f"scene-{pos_k + 1:02d}"
                        matched_img = next(
                            (fp for fp in ag_files if fp.exists() and fp.stem.lower().startswith(stem_tag)),
                            ag_files[pos_k] if (pos_k < len(ag_files) and len(ag_files) == len(rem_indices) and ag_files[pos_k].exists()) else None,
                        )
                        if matched_img is not None and matched_img.exists():
                            dst_png = custom_dir / f"scene_{s_idx:03d}_flow_img.png"
                            _save_image_as_png(matched_img, dst_png)
                            pos = scenes_by_idx.get(s_idx)
                            if pos is not None:
                                upd_a2["scenes"][pos]["custom_asset_path"] = str(dst_png)
                                upd_a2["scenes"][pos]["asset_mode"] = "custom_upload"
                                if db is not None:
                                    db.update_project_stage(project_id, agent2_data=upd_a2)
                            if s_idx not in summary["image_scenes"]:
                                summary["image_scenes"].append(s_idx)
                            if s_idx not in summary["scenes_attached"]:
                                summary["scenes_attached"].append(s_idx)
                        else:
                            next_rem_i.append(s_idx)
                            next_rem_p.append(p_item)
                    rem_indices = next_rem_i
                    rem_payloads = next_rem_p
            except Exception as _ag_exc:
                logger.info("Flow Batch Agent panels falling back to per-scene generate: %s", _ag_exc)

        if rem_payloads:
            i_res = mcp.generate(
                project=f"{flow_proj_slug}_imgs",
                scenes=rem_payloads,
                concurrency=max(1, min(4, int(concurrency))),
                auto_open_project=False,
            )
            i_jobs = i_res.get("jobs") if isinstance(i_res, dict) else []
            i_map = {str(j["id"]): s_idx for j, s_idx in zip(i_jobs, rem_indices) if isinstance(j, dict) and j.get("id")}

            def _on_img_done(job: Dict[str, Any]) -> None:
                s_idx = i_map.get(str(job.get("id", "")))
                if s_idx is None:
                    return
                files = [Path(f) for f in (job.get("files") or []) if f]
                img = next((f for f in files if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and f.exists()), None)
                if not img:
                    return
                dst_png = custom_dir / f"scene_{s_idx:03d}_flow_img.png"
                _save_image_as_png(img, dst_png)
                pos = scenes_by_idx.get(s_idx)
                if pos is not None:
                    upd_a2["scenes"][pos]["custom_asset_path"] = str(dst_png)
                    upd_a2["scenes"][pos]["asset_mode"] = "custom_upload"
                    if db is not None:
                        db.update_project_stage(project_id, agent2_data=upd_a2)
                if s_idx not in summary["image_scenes"]:
                    summary["image_scenes"].append(s_idx)
                if s_idx not in summary["scenes_attached"]:
                    summary["scenes_attached"].append(s_idx)

            fin_i = _poll_jobs_until_done(
                mcp,
                list(i_map.keys()),
                on_job_done=_on_img_done,
                on_progress=lambda d, t, txt: _report(76 + int((d / max(1, t)) * 10), f"2K 0-Credit Panels ({d}/{t}): {txt}"),
            )
            for fj in fin_i:
                s_idx = i_map.get(str(fj.get("id", "")))
                if fj.get("status") != "done" and s_idx is not None:
                    summary["scenes_failed"].append({"scene_index": s_idx, "error": fj.get("error") or fj.get("note") or ""})

    # 4B. Full Hybrid Animation: Animate designated 2K Flow panels via Vertex AI Veo 3.1 Lite (720p silent I2V)
    if full_hybrid_anim and pending_veo_i2v:
        from backend.hybrid_video_router import animate_image_via_vertex_veo_lite

        veo_targets: List[Tuple[int, Path, str, Path]] = []
        for s_idx in sorted(pending_veo_i2v):
            if s_idx in summary["hero_video_scenes"]:
                continue
            pos = scenes_by_idx.get(s_idx)
            if pos is None:
                continue
            png_cand = custom_dir / f"scene_{s_idx:03d}_flow_img.png"
            if not png_cand.exists() or png_cand.stat().st_size <= 16384:
                continue
            sc_dict = upd_a2["scenes"][pos]
            raw_vp = str(sc_dict.get("visual_prompt_veo_omni") or "").strip()
            cam_c = str(sc_dict.get("camera_and_lighting_cue") or "").strip()
            anim_prompt = (
                f"Smooth gentle 2D hand-inked Amar Chitra Katha watercolor cartoon animation bringing this exact "
                f"full-bleed illustration to life with subtle character blinking, warm breathing, flowing silk, "
                f"and drifting light. {raw_vp} {cam_c} "
                "Keep identical character faces, proportions, outfits, colors, and crisp dark ink outlines edge-to-edge. "
                "ZERO comic panel borders, ZERO white margins, ZERO speech bubbles, ZERO text, ZERO 3D CGI."
                if is_comic_visual_preset(cinema_preset)
                else f"Smooth cinematic animation bringing this exact frame to life. {raw_vp} {cam_c} ZERO text, ZERO watermarks."
            )
            out_mp4 = custom_dir / f"scene_{s_idx:03d}_veo_lite.mp4"
            veo_targets.append((s_idx, png_cand, anim_prompt, out_mp4))

        if veo_targets:
            _report(86, f"Animating {len(veo_targets)} 2K panel(s) via Vertex AI Veo 3.1 Lite 720p I2V...")
            _veo_lock = threading.Lock()
            _veo_done = 0

            def _run_veo_one(item: Tuple[int, Path, str, Path]) -> Tuple[int, Optional[Path], str]:
                s_i, src_p, pr_txt, dst_m = item
                try:
                    res_p, backend_tag = animate_image_via_vertex_veo_lite(
                        src_p,
                        pr_txt,
                        dst_m,
                        project_id=project_id,
                        duration_sec=8,
                        aspect_ratio=flow_ar,
                        resolution="720p",
                        db=db,
                    )
                    return s_i, res_p, backend_tag
                except Exception as exc:
                    return s_i, None, str(exc)

            with ThreadPoolExecutor(max_workers=3) as pool:
                futs = [pool.submit(_run_veo_one, vt) for vt in veo_targets]
                for fut in as_completed(futs):
                    s_i, res_p, info_txt = fut.result()
                    with _veo_lock:
                        _veo_done += 1
                        if res_p is not None and res_p.exists() and res_p.stat().st_size > 16384:
                            pos = scenes_by_idx.get(s_i)
                            if pos is not None:
                                upd_a2["scenes"][pos]["custom_asset_path"] = str(res_p)
                                upd_a2["scenes"][pos]["asset_mode"] = "custom_upload"
                                if db is not None:
                                    db.update_project_stage(project_id, agent2_data=upd_a2)
                            if s_i not in summary["veo_lite_scenes"]:
                                summary["veo_lite_scenes"].append(s_i)
                            if s_i not in summary["scenes_attached"]:
                                summary["scenes_attached"].append(s_i)
                            logger.info("[FlowHybrid %s] Scene %02d upgraded via %s", project_id[:8], s_i, info_txt)
                        else:
                            logger.warning(
                                "[FlowHybrid %s] Scene %02d Veo Lite I2V kept 2K PNG fallback: %s",
                                project_id[:8], s_i, info_txt[:180],
                            )
                        _report(
                            86 + int((_veo_done / max(1, len(veo_targets))) * 4),
                            f"Vertex Veo Lite I2V ({_veo_done}/{len(veo_targets)})",
                        )

    # 5. Generate 0-Credit 2K 16:9 + 9:16 Thumbnails (anchored to the actual video's generated 2K still!)
    if generate_thumbnails:
        hyb_video_ref: Optional[Path] = next(
            (p for p in [custom_dir / "scene_001_flow_img.png", *sorted(custom_dir.glob("scene_*_flow_img.png"))] if p.exists() and p.stat().st_size > 16384),
            None,
        )
        sc1_hint_hyb = (agent2.scenes[0].visual_prompt_veo_omni or "").strip()[:180] if agent2.scenes else ""
        thumb_payloads = build_flow_mcp_thumbnail_payloads(
            agent1=agent1,
            image_model=image_model,
            download_quality=download_quality,
            available_character_names=existing_char_names,
            video_reference_image_path=hyb_video_ref,
            scene_visual_hint=sc1_hint_hyb,
        )
        if thumb_payloads:
            _report(90, "Generating 0-credit 2K 16:9 + 9:16 Thumbnails in Google Flow...")
            try:
                t_res = mcp.generate(
                    project=f"{flow_proj_slug}_thumbs",
                    scenes=thumb_payloads,
                    concurrency=2,
                    auto_open_project=False,
                )
                t_jobs = t_res.get("jobs") if isinstance(t_res, dict) else []
                t_ids = [str(j["id"]) for j in t_jobs if isinstance(j, dict) and j.get("id")]
                t_targets = {t_ids[0]: ("thumb_16x9_path", custom_dir / "flow_thumb_16x9.png")} if t_ids else {}
                if len(t_ids) >= 2:
                    t_targets[t_ids[1]] = ("thumb_9x16_path", custom_dir / "flow_thumb_9x16.png")

                def _on_th_done(job: Dict[str, Any]) -> None:
                    tgt = t_targets.get(str(job.get("id", "")))
                    if not tgt:
                        return
                    key_name, dst_png = tgt
                    files = [Path(f) for f in (job.get("files") or []) if f]
                    img = next((f for f in files if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and f.exists()), None)
                    if img:
                        _save_image_as_png(img, dst_png)
                        summary[key_name] = str(dst_png)

                _poll_jobs_until_done(mcp, t_ids, on_job_done=_on_th_done)
            except Exception as exc:
                logger.warning("Flow Hybrid Cinema thumbnails fell back: %s", exc)

    summary["hero_video_scenes"] = sorted(summary["hero_video_scenes"])
    summary["veo_lite_scenes"] = sorted(summary["veo_lite_scenes"])
    summary["image_scenes"] = sorted(summary["image_scenes"])
    summary["scenes_attached"] = sorted(summary["scenes_attached"])
    summary["updated_agent2"] = upd_a2
    _report(
        99,
        f"Flow Hybrid Cinema ready! {len(summary['hero_video_scenes'])} hero video(s) + "
        f"{len(summary['veo_lite_scenes'])} Veo Lite I2V clip(s) + "
        f"{len(summary['image_scenes'])} 2K panel(s) attached ({summary['total_credits_used']} Flow cr).",
    )
    return summary

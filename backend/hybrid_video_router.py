"""
OmniCreator Studio — Hybrid Video Router & Monthly Quota Guardrails (`backend/hybrid_video_router.py`)
====================================================================================================
Protects ALL 5 channels from mid-month quota exhaustion by splitting animation work cleanly between:
1. **Google Flow `Omni 1.2 Flash` (`360p` -> free Flow `720p HD` upscale = `8 credits / 8s clip`)**
   - Used for expressive character acting, dialogue, laughs, Hook & Climax scenes.
   - Protected by `FLOW_CREDIT_SAFETY_FLOOR = 1500` credits so other channels never stall.
2. **Vertex AI `Veo 3.1 Lite` (`720p`, silent, I2V from 0-credit 2K Flow panel = `$0.24 / 8s clip`)**
   - Used for narrator, establishing, nature, and wide action scenes.
   - Protected by `MONTHLY_VERTEX_VIDEO_CAP_USD = 30.0` so `$10/mo` stays strictly reserved
     for Gemini 3.8 Flash TTS & cached `lyria-002` BGM across all 5 channels.
3. **Graceful Local Fallback (`threejs_25d`)**
   - If both caps are hit, scenes fall back to crisp local 2.5D animated motion (0 credits, $0.00).
"""

from __future__ import annotations

import datetime
import logging
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from google.genai import types as genai_types

from backend.config import OmniStudioConfig, get_genai_client, get_vertex_adc_credentials
from backend.flow_mcp_bridge import FlowMCPClient

logger = logging.getLogger("omni_studio.hybrid_video_router")

MONTHLY_VERTEX_VIDEO_CAP_USD: float = 30.0
FLOW_CREDIT_SAFETY_FLOOR: int = 1500
VEO_LITE_720P_SILENT_8S_USD: float = 0.24  # $0.03/sec * 8s

_VERTEX_VIDEO_OPS = ("veo_video", "veo_i2v_video", "veo_lite_i2v", "omni_video")
_VEO_LITE_MODELS = (
    "veo-3.1-lite-generate-001",
    "veo-3.1-lite-generate-preview",
)
_DEFAULT_FLOW_URLS = ("http://127.0.0.1:8788", "http://127.0.0.1:8787")


def get_monthly_vertex_video_spend(db: Any, month_prefix: Optional[str] = None) -> float:
    """Returns total logged Vertex/Gemini video spend in USD for the given `YYYY-MM` month."""
    if db is None:
        return 0.0
    ym = (month_prefix or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m")).strip()
    placeholders = ",".join("?" for _ in _VERTEX_VIDEO_OPS)
    try:
        with db._connect() as conn:
            row = conn.execute(
                f"""
                SELECT COALESCE(SUM(estimated_usd), 0.0) AS total
                FROM api_spend_log
                WHERE date_utc LIKE ? AND operation IN ({placeholders})
                """,
                (f"{ym}-%", *_VERTEX_VIDEO_OPS),
            ).fetchone()
            return round(float(row["total"] if row else 0.0), 4)
    except Exception as exc:
        logger.debug("Could not query monthly vertex video spend: %s", exc)
        return 0.0


def probe_flow_credits_remaining(flow_url: str = "") -> Optional[int]:
    """Best-effort query for live Google Flow remaining credits (prefers port 8788 updated server)."""
    urls = [flow_url.strip()] if (flow_url or "").strip() else list(_DEFAULT_FLOW_URLS)
    for u in urls:
        try:
            c = FlowMCPClient(base_url=u)
            if not c.health(timeout=1.5):
                continue
            st = c.call("status", {}, timeout=12.0)
            flow_info = st.get("flow") if isinstance(st, dict) else {}
            cr = flow_info.get("credits_remaining") if isinstance(flow_info, dict) else None
            if isinstance(cr, (int, float)):
                return int(cr)
        except Exception:
            continue
    return None


def get_quota_guardrail_status(
    db: Any,
    *,
    flow_url: str = "",
    vertex_cap_usd: float = MONTHLY_VERTEX_VIDEO_CAP_USD,
    flow_floor: int = FLOW_CREDIT_SAFETY_FLOOR,
    query_flow_live: bool = False,
) -> Dict[str, Any]:
    """Returns consolidated monthly Vertex video cap + Flow floor status."""
    v_used = get_monthly_vertex_video_spend(db)
    v_rem = max(0.0, round(float(vertex_cap_usd) - v_used, 4))
    flow_cr = probe_flow_credits_remaining(flow_url) if query_flow_live else None
    vertex_allowed = (v_used + VEO_LITE_720P_SILENT_8S_USD) <= float(vertex_cap_usd)
    flow_allowed = True if flow_cr is None else (flow_cr - 8) >= int(flow_floor)
    return {
        "vertex_video_usd_month": round(v_used, 2),
        "vertex_video_cap_usd": round(float(vertex_cap_usd), 2),
        "vertex_video_remaining_usd": round(v_rem, 2),
        "flow_credits_remaining": flow_cr,
        "flow_floor": int(flow_floor),
        "vertex_allowed": bool(vertex_allowed),
        "flow_allowed": bool(flow_allowed),
    }


def decide_scene_animation_backend(
    scene_spec: Any,
    quota_state: Dict[str, Any],
) -> str:
    """
    Routes one scene to its optimal animation backend while enforcing both safety guardrails:
      - Dialogue / expressive character acting / Hook / Climax -> `flow_omni_360p` (8 cr, keeps laughs/acting!)
      - Pure Narrator / wide establishing / nature / battle B-roll -> `vertex_veo_lite` ($0.24 silent 720p I2V)
      - Graceful overflow -> cross-fallback between the two -> `threejs_25d` (0 cr, $0.00).
    """
    if isinstance(scene_spec, dict):
        phase = str(scene_spec.get("beat_phase") or "").lower()
        dl = scene_spec.get("dialogue_lines") or []
        vo = str(scene_spec.get("voiceover_text") or "").lower()
        sfx = str(scene_spec.get("sfx_cue") or "").lower()
        idx = int(scene_spec.get("scene_index") or 0)
    else:
        phase = str(getattr(scene_spec, "beat_phase", "") or "").lower()
        dl = getattr(scene_spec, "dialogue_lines", None) or []
        vo = str(getattr(scene_spec, "voiceover_text", "") or "").lower()
        sfx = str(getattr(scene_spec, "sfx_cue", "") or "").lower()
        idx = int(getattr(scene_spec, "scene_index", 0) or 0)

    has_char_dialogue = False
    for line in dl:
        spk = str((line.get("speaker") if isinstance(line, dict) else getattr(line, "speaker", "")) or "").strip().lower()
        if spk and spk not in ("narrator", "sutradhar", "सूत्रधार", "host", "storyteller", "voiceover"):
            has_char_dialogue = True
            break

    is_expressive = bool(
        idx == 1
        or "hook" in phase
        or "climax" in phase
        or has_char_dialogue
        or any(tok in sfx for tok in ("laugh", "giggle", "chuckle", "cry", "cheer", "roar", "हँसी", "मुस्कान"))
        or any(tok in vo for tok in ("!", "हँस", "मुस्कुरा", "पुकारा"))
    )

    flow_ok = bool(quota_state.get("flow_allowed", True))
    vertex_ok = bool(quota_state.get("vertex_allowed", False))

    if is_expressive:
        if flow_ok:
            return "flow_omni_360p"
        if vertex_ok:
            return "vertex_veo_lite"
        return "threejs_25d"

    if vertex_ok:
        return "vertex_veo_lite"
    if flow_ok:
        return "flow_omni_360p"
    return "threejs_25d"


def animate_image_via_vertex_veo_lite(
    image_path: Path,
    prompt: str,
    output_mp4: Path,
    *,
    project_id: str = "",
    duration_sec: int = 8,
    aspect_ratio: str = "16:9",
    resolution: str = "720p",
    db: Any = None,
    config: Optional[OmniStudioConfig] = None,
    vertex_cap_usd: float = MONTHLY_VERTEX_VIDEO_CAP_USD,
) -> Tuple[Path, str]:
    """
    Animates a 0-credit 2K Flow panel into a smooth 720p silent video clip via Vertex AI `Veo 3.1 Lite`
    (`~$0.24 / 8s clip`), strictly enforcing `MONTHLY_VERTEX_VIDEO_CAP_USD` ($30/mo default).
    """
    src_img = Path(image_path)
    out_mp4 = Path(output_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    if not src_img.exists():
        raise FileNotFoundError(f"Input keyframe image not found: {src_img}")

    cfg = config or OmniStudioConfig()
    v_used = get_monthly_vertex_video_spend(db)
    est_cost = round(0.03 * max(4, min(8, int(duration_sec))), 4)
    if v_used + est_cost > float(vertex_cap_usd):
        raise RuntimeError(
            f"Monthly Vertex video cap reached (${v_used:.2f} / ${vertex_cap_usd:.2f}); "
            "routing remaining clips to Google Flow 360p to preserve $10/mo TTS buffer."
        )

    v_creds, v_proj = get_vertex_adc_credentials()
    if v_creds is None or not v_proj:
        raise RuntimeError("Vertex AI ADC credentials not configured for Veo 3.1 Lite.")

    client = get_genai_client(cfg.gemini_api_key)
    mime_type = "image/jpeg" if src_img.suffix.lower() in (".jpg", ".jpeg") else "image/png"
    img_bytes = src_img.read_bytes()
    if src_img.suffix.lower() == ".webp":
        # Convert WebP to PNG bytes for broad Vertex I2V compatibility
        from PIL import Image
        import io
        buf = io.BytesIO()
        with Image.open(src_img) as im:
            im.convert("RGB").save(buf, "PNG")
        img_bytes = buf.getvalue()
        mime_type = "image/png"

    clean_prompt = (prompt or "Smooth cinematic animated motion bringing this exact illustrated frame to life.").strip()
    last_err: Optional[Exception] = None

    for model_id in _VEO_LITE_MODELS:
        try:
            op = client.models.generate_videos(
                model=model_id,
                prompt=clean_prompt,
                image=genai_types.Image(image_bytes=img_bytes, mime_type=mime_type),
                config=genai_types.GenerateVideosConfig(
                    aspect_ratio=aspect_ratio,
                    duration_seconds=max(4, min(8, int(duration_sec))),
                    resolution=resolution,
                    generate_audio=False,
                    number_of_videos=1,
                    negative_prompt="text, subtitles, speech bubbles, watermark, 3D CGI, live action photo, morphing face, extra limbs",
                ),
            )
            deadline = time.time() + 420.0
            while not getattr(op, "done", False):
                if time.time() > deadline:
                    raise TimeoutError(f"Timed out waiting for Vertex {model_id} I2V.")
                time.sleep(8.0)
                op = client.operations.get(op)

            resp = getattr(op, "response", None) or getattr(op, "result", None)
            gen_vids = list(getattr(resp, "generated_videos", None) or [])
            if not gen_vids:
                err_obj = getattr(op, "error", None)
                raise RuntimeError(f"Vertex {model_id} returned no video (error={err_obj})")

            vid_obj = gen_vids[0].video
            vid_bytes = getattr(vid_obj, "video_bytes", None)
            if not vid_bytes:
                try:
                    vid_bytes = client.files.download(file=vid_obj)
                except Exception:
                    pass
            if not vid_bytes or len(vid_bytes) < 8192:
                raise RuntimeError(f"Vertex {model_id} returned empty video payload.")

            out_mp4.write_bytes(bytes(vid_bytes))
            if db is not None:
                try:
                    db.record_api_spend(project_id or "", "veo_lite_i2v", est_cost, model=model_id)
                except Exception:
                    pass
            return out_mp4, f"vertex_veo_lite({model_id})"
        except Exception as exc:
            last_err = exc
            err_low = str(exc).lower()
            logger.warning("Vertex Veo Lite model '%s' failed: %s", model_id, exc)
            if any(k in err_low for k in ("not found", "404", "unsupported", "invalid argument", "model")):
                continue
            break

    raise RuntimeError(f"Vertex Veo 3.1 Lite I2V failed: {last_err}")


def probe_video_has_audio(media_path: Path) -> bool:
    """Returns True if the given video file contains an audio stream."""
    try:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        r = subprocess.run([ff, "-i", str(media_path)], capture_output=True, text=True, timeout=15)
        return "Audio:" in (r.stderr or "")
    except Exception:
        return False

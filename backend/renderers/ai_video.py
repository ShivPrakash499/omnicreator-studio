"""
OMNI STUDIO (Series Engine) — Strict Visual Constraint & I2V Anchor Guard (`backend/renderers/ai_video.py`)
=============================================================================================================
Enforces negative visual constraints across episodic series prompts and resolves locked
cross-episode character anchor portraits before any Vertex/Omni/Flow I2V animation call:
1. Suppresses physical film cameras, tripods, boom mics, film crews, studio rigs.
2. Suppresses modern anachronisms (smartphones, laptops, modern cars, neon LED billboards) in
   1920s period or medieval eras, plus PG-13 policy violations and surreal morph artifacts.
3. Reuses locked Series Lead Portrait PNG bytes across Episode 1, 2, 3... at $0 extra anchor cost.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Tuple

from backend.config import _scrub_camera_gear_and_anachronisms, sanitize_policy_safe_visual_text

SERIES_NEGATIVE_VISUAL_CONSTRAINTS: str = (
    "NEGATIVE VISUAL GUARD: strictly zero physical film cameras, zero tripods, zero dollies, zero boom mics, "
    "zero film crew, zero studio lights or modern gear in frame, zero modern smartphones or modern vehicles in "
    "period scenes, zero surreal facial distortion, zero extra fingers, zero morphed anatomy, zero UI text, "
    "zero captions, zero watermarks."
)

_CAMERA_RIG_PATTERN = re.compile(
    r"(?<!no\s)(?<!zero\s)\b(?:tripod|gimbal|steadicam|boom\s*mic|film\s*crew|cameraman|camera\s+crew|camera\s+rig|arri|panavision|red\s+cinema)\b",
    flags=re.IGNORECASE,
)

_GORE_PATTERN = re.compile(
    r"\b(?:gore|dismembered|severed\s+limb|open\s+wound|spilling\s+blood|splattered\s+blood)\b",
    flags=re.IGNORECASE,
)

_HISTORICAL_MODERN_PATTERN = re.compile(
    r"\b(?:smartphone|iphone|laptop|ipad|led\s+screen|cctv\s+monitor|suv|helicopter|modern\s+sedan|neon\s+sign)\b",
    flags=re.IGNORECASE,
)


def _is_historical_era(period_era: str) -> bool:
    low = (period_era or "").lower()
    return any(tok in low for tok in ("1920", "peaky", "medieval", "dynasty", "ancient", "mytholog", "devotional", "historical"))


def validate_visual_prompt_constraints(prompt: str, *, period_era: str = "") -> List[str]:
    """
    Checks a visual generation prompt for forbidden camera/rig terms, PG-13 gore terms,
    or modern anachronisms in period settings. Returns a list of violation descriptions.
    """
    violations: List[str] = []
    txt = (prompt or "").strip()
    if not txt:
        return ["Prompt is empty"]

    # Strip trailing negative constraint block if already appended before validating positive content
    positive_part = txt.split("NEGATIVE VISUAL GUARD:")[0]

    for m in _CAMERA_RIG_PATTERN.findall(positive_part):
        violations.append(f"camera_hardware:{m}")
    for m in _GORE_PATTERN.findall(positive_part):
        violations.append(f"pg13_gore:{m}")
    if _is_historical_era(period_era):
        for m in _HISTORICAL_MODERN_PATTERN.findall(positive_part):
            violations.append(f"period_anachronism:{m}")
    return violations


def sanitize_and_lock_series_visual_prompt(
    prompt: str,
    *,
    character_bible: str = "",
    world_rules: str = "",
    period_era: str = "",
) -> str:
    """
    Scrubs camera hardware/rig leakage, PG-13 policy hazards, and period anachronisms,
    reinforces period world rules if missing, and appends explicit negative visual constraints.
    """
    cleaned = sanitize_policy_safe_visual_text(_scrub_camera_gear_and_anachronisms(prompt or ""))
    if _is_historical_era(period_era):
        cleaned = _HISTORICAL_MODERN_PATTERN.sub("period-accurate physical detail", cleaned)
    # Remove any residual camera-rig words not caught upstream
    cleaned = _CAMERA_RIG_PATTERN.sub("cinematic framing", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()

    # Strip any older duplicated negative guard before re-attaching canonically
    cleaned = cleaned.split("NEGATIVE VISUAL GUARD:")[0].strip()

    parts = [cleaned.rstrip(".") + "."]
    if world_rules and world_rules.strip():
        wr_short = world_rules.strip().splitlines()[0][:180].rstrip(".")
        if wr_short.lower()[:28] not in cleaned.lower():
            parts.append(f"World continuity: {wr_short}.")
    if character_bible and character_bible.strip() and "CHARACTER LOCK" not in cleaned:
        cb_short = " ".join(character_bible.strip().splitlines())[:180].rstrip(".")
        parts.append(f"Locked character continuity: {cb_short}.")
    parts.append(SERIES_NEGATIVE_VISUAL_CONSTRAINTS)
    return " ".join(parts).strip()


def resolve_series_anchor_bytes(
    *,
    series_lead_portrait_path: Optional[str | Path] = None,
    project_anchor_path: Optional[Path] = None,
) -> Tuple[Optional[bytes], Optional[Path]]:
    """
    Resolves the locked character portrait bytes, prioritizing the Series Lead Portrait PNG
    so Episode 1, 2, 3... share the exact same face & costume at $0 extra anchor cost.
    """
    candidates: List[Path] = []
    if series_lead_portrait_path:
        candidates.append(Path(series_lead_portrait_path))
    if project_anchor_path:
        candidates.append(Path(project_anchor_path))

    for p in candidates:
        try:
            if p.exists() and p.is_file() and p.stat().st_size > 8192:
                return p.read_bytes(), p
        except Exception:
            continue
    return None, None

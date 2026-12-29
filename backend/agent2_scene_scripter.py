"""
Agent 2: Multi-Model Visual & Vocal Scripting Agent (`backend/agent2_scene_scripter.py`)
========================================================================================
Expands Agent 1's edited Storyboard Manifest into granular, scene-by-scene production manifests:
- Enforces the **8-Second Visual Reset Rule** (~8–12s per clip → 30–50 granular scenes for a 5–8 min video).
- Maps visual generation prompts for Vertex Veo 3.1 / Gemini Omni 1.2 Flash / Google Flow strictly
  to the selected niche's visual grammar with zero hallucination.
- Automatically detects analytical, quantitative, comparative, chronological, or formula scenes and
  tags them for zero-hallucination procedural motion graphics (`manim_formula`, `data_chart`,
  `comparison_chart`, `timeline_chart`).
- Generates expressive, spirited Indian vocal cues (Hinglish / Hindi / English) with exact phonetic
  pacing, emotion tags, and `<break time="0.4s"/>` SSML pauses.
"""

from __future__ import annotations

import json
import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from pydantic import Field

from backend.config import (
    CINEMATIC_SHOT_CHOREOGRAPHY,
    DEFAULT_CINEMA_PRESET,
    FAST_AGENT_MODEL,
    REASONING_FALLBACK_MODEL,
    SCRIPT_FRONTIER_MODEL,
    STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE,
    FRONTIER_LLM_MODEL,
    ModelUnavailableError,
    OmniStudioConfig,
    build_cinematic_video_prompt,
    call_interaction_with_fallback,
    enforce_deity_honorifics,
    format_timestamp,
    get_cinema_preset,
    get_comic_style_profile,
    get_frontier_models_chain,
    get_genai_client,
    get_niche_profile,
    is_character_cast_channel,
    is_comic_visual_preset,
    is_narrator_speaker,
    is_stylized_animation_preset,
    naturalize_character_dialogue,
    parse_characters_from_bible,
    resolve_current_model,
)
from backend.schemas import Agent1Output, Agent2Output, DialogueLine, SceneClipSpec

logger = logging.getLogger("omni_studio.agent2")


def _channel_narration_craft_guide(agent1: Agent1Output) -> str:
    """
    Returns channel-authentic narration cadence, pause placement, and concise on-screen label rules
    matching the 4 flagship reference styles (ByteByteGo, Plain Bagel/Humphrey Yang, Real Engineering/Veritasium, Wendover/RealLifeLore).
    """
    script_clarity = (
        "NARRATION CLARITY & SEPARATION RULE:\n"
        "  - Write crisp, natural, high-retention spoken English/Hindi tailored to the topic — tight active-voice sentences that flow smoothly aloud.\n"
        "  - Anchor tricky ideas in a concrete real-world example first before naming a specialized term. Use numbers, ratios, or formulas only when genuinely helpful to accuracy — never force artificial jargon bans or filler adjectives.\n"
        "  - Keep spoken narration focused strictly on the story/explanation itself: do NOT leak music-mood, lighting, color, or visual-format instructions into spoken script text.\n\n"
    )
    blob = f"{agent1.niche} {agent1.topic} {agent1.language_tone} {agent1.selected_title}".lower()
    if any(k in blob for k in ("bytebytego", "fireship", "reducible", "system design", "ai & future tech", "coding", "stripe", "kafka", "redis", "kubernetes", "sql", "microservice", "llm", "api", "payment")):
        return (
            script_clarity
            + "REFERENCE CHANNEL VOICE & SCRIPT CRAFT — BYTEBYTEGO / FIRESHIP (TECHNICAL & AI EXPLAINER):\n"
            "  - Cadence: Crisp, authoritative tech explainer at ~145 WPM. Short, sharp 10–14 word sentences with zero fluff.\n"
            "  - Structure: Open with a concrete engineering failure or performance mystery, trace the exact mechanism step by step, then reveal the design fix.\n"
            "  - Conversational Flow: Write smooth, natural multi-sentence American English with everyday contractions ('here\\'s', 'doesn\\'t', 'you\\'d') and ZERO artificial `<break>` tags.\n"
            "  - Concrete Anchors: Use exact numbers, latencies, throughput, and sharp labels ('90% Idle Chip', '1 Word at a Time', '10× Cheaper', 'Double-Charge Guard').\n"
            "  - `on_screen_callout`: Strictly 2–4 sharp words (e.g., '90% Idle Chip', 'One Word at a Time', 'Cache Hit').\n\n"
        )
    if any(k in blob for k in ("plain bagel", "money & macro", "whiteboard finance", "personal finance", "finance", "roth ira", "401(k)", "mortgage", "tax", "compound", "federal reserve", "inflation", "etf", "stock")):
        return (
            script_clarity
            + "REFERENCE CHANNEL VOICE & SCRIPT CRAFT — THE PLAIN BAGEL / HUMPHREY YANG (FINANCE & MACRO):\n"
            "  - Cadence: Calm, trustworthy North American financial educator at ~142 WPM. Zero hype.\n"
            "  - Structure: Anchor every rule in ONE concrete scenario ('Compare Alex and Sam, both age 55...'). Translate tax/policy codes into clear everyday dollar impact.\n"
            "  - Conversational Flow: Write smooth, calm multi-sentence North American English with natural contractions ('here\\'s', 'doesn\\'t', 'you\\'d') and ZERO artificial `<break>` tags.\n"
            "  - Concrete Anchors: Side-by-side dollar outcomes and simple percentages ('$500/Month → $1.04M', 'Pay Tax Now vs. Later', '$4,000 Raise Cliff').\n"
            "  - `on_screen_callout`: Strictly 2–4 crisp words (e.g., 'Tax-Free Growth', '$4,000 Pay Cliff', 'Hidden Tax Trap').\n\n"
        )
    if any(k in blob for k in ("3blue1brown", "veritasium", "branch education", "science & space", "education", "tutorials", "physics", "quantum", "transistor", "circuit", "electric", "satellite", "gps", "fiber optic", "relativity", "math")):
        return (
            script_clarity
            + "REFERENCE CHANNEL VOICE & SCRIPT CRAFT — VERITASIUM / REAL ENGINEERING / JARED OWEN (3D ENGINEERING & SCIENCE):\n"
            "  - Cadence: Curious, authoritative storyteller at ~142 WPM. Build physical intuition part by part so viewers see exactly how the system works.\n"
            "  - Structure: Contrast expectation against real physics/engineering ('On Earth, gravity pools fuel at the bottom of a tank. In orbit, it floats in weightless bubbles.').\n"
            "  - Conversational Flow: Write smooth, curious multi-sentence STEM storytelling with natural contractions ('here\\'s', 'doesn\\'t', 'you\\'d') and ZERO artificial `<break>` tags.\n"
            "  - Concrete Anchors: Real physical forces, temperatures, speeds, and concise mechanism names ('Thermal Fade', 'Vented Rotor', 'Hydraulic Clamp').\n"
            "  - `on_screen_callout`: Strictly 2–4 sharp visual words (e.g., 'Floating Fuel Blobs', 'Vented Rotor Cooling', 'Hydraulic Clamp').\n\n"
        )
    if any(k in blob for k in ("wendover", "polymatter", "reallifelore", "history & geopolitics", "business & case", "geopolitics", "supply chain", "logistics", "chokepoint", "rail", "nvidia", "tsmc", "airline", "shipping", "semiconductor")):
        return (
            script_clarity
            + "REFERENCE CHANNEL VOICE & SCRIPT CRAFT — WENDOVER PRODUCTIONS / REALLIFELORE / VOX (GLOBAL DOCUMENTARY):\n"
            "  - Cadence: Crisp, engaging documentary narrator at ~145 WPM. Connect geography, economics, and engineering via sharp cause-and-effect sentences.\n"
            "  - Structure: Lead with one unforgettable contrast ('A melting ocean shortcut cuts 2 weeks off Asia-to-Europe shipping — yet almost no giant cargo ships dare use it.').\n"
            "  - Conversational Flow: Write smooth, investigative documentary English with natural contractions ('here\\'s', 'doesn\\'t', 'you\\'d') and ZERO artificial `<break>` tags.\n"
            "  - Concrete Anchors: Clear distances, transit days, capacities, and cost ratios ('14 Days Faster', '3-Meter Solid Ice', '90% of World Chips').\n"
            "  - `on_screen_callout`: Strictly 2–4 crisp cartographic words (e.g., '14 Days Faster', '3-Meter Ice Wall', 'Two-Speed Ocean').\n\n"
        )
    return script_clarity


def _compute_chapters_markdown(scenes: List[SceneClipSpec]) -> str:
    seen_labels: List[str] = []
    lines: List[str] = []
    cursor = 0.0
    for sc in scenes:
        sc.start_sec = round(cursor, 1)
        lbl = (sc.chapter_label or sc.beat_phase.replace("_", " ")).strip()
        if lbl and lbl not in seen_labels:
            seen_labels.append(lbl)
            lines.append(f"{format_timestamp(cursor)} - {lbl}")
        cursor += sc.duration_sec
    return "\n".join(lines)


def _expand_deterministic_scenes(
    agent1: Agent1Output,
    desired_scene_count: int,
    *,
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
) -> Agent2Output:
    """
    Deterministic multi-niche cinematography expander guaranteeing 8-12s scene pacing
    (30-50 scenes for 5-8 min) with rotating 8-shot Hollywood framing choreography.
    """
    prof = get_niche_profile(agent1.niche)
    preset = get_cinema_preset(cinema_preset)
    is_short_only = getattr(agent1, "video_format", "long_and_short") == "short_only"
    eff_format = "short_only" if is_short_only else "long_and_short"
    target_ar = "9:16" if is_short_only else "16:9"
    total_target_sec = (
        max(15.0, min(180.0, float(agent1.target_duration_minutes) * 60.0))
        if is_short_only
        else max(60.0, float(agent1.target_duration_minutes) * 60.0)
    )
    num_scenes = (
        max(4, min(20, int(desired_scene_count)))
        if is_short_only
        else max(8, min(55, int(desired_scene_count)))
    )

    beats = agent1.storyboard_beats
    total_beat_dur = sum(b.duration_sec for b in beats) or total_target_sec
    is_hinglish = "hinglish" in agent1.language_tone.lower()
    is_hindi = "hindi" in agent1.language_tone.lower() and not is_hinglish

    scenes: List[SceneClipSpec] = []
    scene_idx = 1
    cursor = 0.0

    # Distribute scene quota proportionally across storyboard beats
    beat_quotas: List[int] = []
    assigned = 0
    for idx, b in enumerate(beats):
        if idx == len(beats) - 1:
            q = max(1, num_scenes - assigned)
        else:
            q = max(1, int(round((b.duration_sec / total_beat_dur) * num_scenes)))
            q = min(q, max(1, num_scenes - assigned - (len(beats) - 1 - idx)))
        beat_quotas.append(q)
        assigned += q

    for b, q in zip(beats, beat_quotas):
        for sub_i in range(q):
            sub_ratio = f"Part {sub_i + 1}/{q}" if q > 1 else "Core Shot"
            dur = (
                round(max(4.0, min(8.0, b.duration_sec / float(q))), 1)
                if is_short_only
                else round(max(7.5, min(12.0, b.duration_sec / float(q))), 1)
            )

            # Default ALL scenes to seamless AI Cinema (`ai_video`) so no flat Python charts interrupt the video!
            # Users can still manually toggle any individual scene to `motion_graphics` in Step 2 if desired.
            asset_mode = "ai_video"
            mg_type = "none"

            if b.phase == "Visual_Hook_0_45s" and sub_i == 0:
                vo = agent1.hook_script_0_45s
            elif b.phase == "Climax_Aha" and sub_i == 0:
                vo = agent1.climax_misconception_aha
            elif b.phase == "Outro_CTA" and sub_i == q - 1:
                vo = agent1.outro_cta_script
            else:
                if is_hinglish:
                    if b.phase == "Micro_Retention_Loop" and sub_i == 0 and not is_short_only:
                        vo = (
                            f"Ek second ruko — {b.beat_title} ka yeh twist dekh kar aapko kya lagta hai? "
                            f"Comment mein apna point of view zaroor likho! Aur agar isse juda poora breakdown dekhna hai, "
                            f"toh upar right corner ke i-button par click karke humara related video zaroor check karo."
                        )
                    else:
                        vo = (
                            f"{b.beat_title} ke is critical angle ko dekho — {b.narrative_summary} "
                            f"Dhyan dena: {b.retention_device} yahan pura perspective change kar deta hai!"
                        )
                elif is_hindi:
                    if b.phase == "Micro_Retention_Loop" and sub_i == 0 and not is_short_only:
                        vo = (
                            f"एक पल रुकिए — {b.beat_title} के इस मोड़ पर आपका क्या विचार है? "
                            f"नीचे कमेंट में अपना दृष्टिकोण ज़रूर लिखिए। और इससे जुड़ी गहराई जानने के लिए ऊपर दाईं ओर दिए i-बटन पर क्लिक करके हमारा संबंधित वीडियो अवश्य देखें।"
                        )
                    else:
                        vo = (
                            f"{b.beat_title} के इस महत्वपूर्ण पहलू को समझिए — {b.narrative_summary} "
                            f"यही बिंदु पूरी कहानी को स्पष्ट कर देता है।"
                        )
                else:
                    if b.phase == "Micro_Retention_Loop" and sub_i == 0 and not is_short_only:
                        vo = (
                            f"Pause and think about {b.beat_title} for a second — which side of this trade-off would you choose? "
                            f"Drop your take in the comments below! And if you want the full companion breakdown, tap the i-button in the top right corner to watch our related video."
                        )
                    else:
                        vo = (
                            f"Look closely at {b.beat_title} ({sub_ratio}): {b.narrative_summary} "
                            f"Notice how {b.retention_device.lower()} reveals what really drives {agent1.topic}."
                        )

            split_char = "।" if "।" in vo else "."
            vo_parts = [p.strip() for p in vo.split(split_char) if p.strip()]
            tone_tag = (
                "[Energetic, warm Indian creator tone]"
                if (is_hinglish or is_hindi)
                else "[Authoritative, engaging global documentary narrator tone]"
            )
            if len(vo_parts) >= 2:
                ssml_cues = (
                    f"{tone_tag} {vo_parts[0]}{split_char} "
                    f"<break time=\"0.4s\"/> {f'{split_char} '.join(vo_parts[1:])}{split_char}"
                )
            else:
                ssml_cues = f"{tone_tag} {vo}"

            choreo = CINEMATIC_SHOT_CHOREOGRAPHY[(scene_idx - 1) % len(CINEMATIC_SHOT_CHOREOGRAPHY)]
            cam = f"{choreo['shot_type']}: {choreo['camera_move']}. {choreo['lighting']}."
            raw_shot = (
                f"{choreo['shot_type']} bringing '{b.beat_title}' ({sub_ratio}) to life for '{agent1.topic}'. "
                f"Scene action: {b.visual_direction}. "
                f"Camera choreography: {choreo['camera_move']}. "
                f"Lighting & atmosphere: {choreo['lighting']}; {preset['lighting_signature']}. "
                f"Film aesthetic: {preset['camera_rig']}; {preset['color_grade']}; {prof['visual_style']}."
            )
            visual_prompt = build_cinematic_video_prompt(
                raw_shot,
                niche=agent1.niche,
                cinema_preset=cinema_preset,
                camera_cue=cam,
                sfx_cue=f"realistic environmental ambience and physical foley matching '{b.beat_title}'",
                aspect_ratio=target_ar,
                duration_sec=dur,
                scene_index=scene_idx,
            )

            mg_payload: Dict[str, Any] = {}

            scenes.append(
                SceneClipSpec(
                    scene_index=scene_idx,
                    beat_phase=b.phase,
                    chapter_label=b.beat_title,
                    start_sec=round(cursor, 1),
                    duration_sec=dur,
                    asset_mode=asset_mode,  # type: ignore[arg-type]
                    motion_graphic_type=mg_type,  # type: ignore[arg-type]
                    motion_graphic_payload=mg_payload,
                    visual_prompt_veo_omni=visual_prompt,
                    camera_and_lighting_cue=cam,
                    voiceover_text=vo,
                    ssml_voice_cues=ssml_cues,
                    on_screen_callout=f"{b.beat_title[:42]}",
                    sfx_cue=f"realistic environmental ambience and physical foley matching '{b.beat_title}'",
                )
            )
            cursor += dur
            scene_idx += 1

    chapters_md = _compute_chapters_markdown(scenes)
    return Agent2Output(
        topic=agent1.topic,
        niche=agent1.niche,
        language_tone=agent1.language_tone,
        video_format=eff_format,  # type: ignore[arg-type]
        total_scenes=len(scenes),
        total_estimated_duration_sec=round(sum(s.duration_sec for s in scenes), 1),
        chapters_markdown=chapters_md,
        scenes=scenes,
    )


_SPEAKER_LINE_PREFIX_RE = re.compile(
    r"(?m)^\s*(?:[A-Za-z][A-Za-z0-9\s.'()_-]{1,36}|[\u0900-\u097F][\u0900-\u097F\s.'()_-]{1,30})\s*:\s*"
)
_PREMATURE_OUTRO_CTA_RE = re.compile(
    r"(?:\bsubscribe\b|सब्सक्राइब|चैनल को अभी सब्सक्राइब|कमेंट में.*हर हर|कमेंट में.*जय |यदि यह कथा हृदय को छू)",
    re.IGNORECASE,
)


def _strip_speaker_labels_for_audit(text: str) -> str:
    return re.sub(r"\s+", " ", _SPEAKER_LINE_PREFIX_RE.sub("", str(text or ""))).strip()


def audit_script_repetition(scenes: List[Any]) -> Dict[str, Any]:
    """
    Audits a list of `SceneClipSpec` (or dicts) for ALL 4 script-repetition bugs:
      1. Exact duplicate sentences (>=18 chars) across different scenes
      2. High lexical overlap (Jaccard >= 0.32 for consecutive chunk-boundary scenes, >= 0.38 for any distant scenes)
      3. Out-of-order narrative phase loops (`Outro_CTA` or `Climax_Aha` followed later by `Core_Act`)
      4. Premature Subscribe / closing Outro CTAs appearing in the first 78% of scenes
    Returns `{ok, flagged_scene_indices, repeated_sentences, high_overlap_pairs, phase_loop_scenes}`.
    """
    n_tot = len(scenes)
    if n_tot < 2:
        return {
            "ok": True,
            "flagged_scene_indices": [],
            "repeated_sentences": [],
            "high_overlap_pairs": [],
            "phase_loop_scenes": [],
        }

    def _get(obj: Any, key: str, default: Any = "") -> Any:
        return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)

    clean_vos: List[Tuple[int, str, str]] = []
    for pos, sc in enumerate(scenes, start=1):
        s_idx = int(_get(sc, "scene_index", pos) or pos)
        bp = str(_get(sc, "beat_phase", "Core_Act") or "Core_Act")
        vo = _strip_speaker_labels_for_audit(str(_get(sc, "voiceover_text", "")))
        clean_vos.append((s_idx, bp, vo))

    flagged: set = set()
    repeated_sentences: List[Dict[str, Any]] = []
    high_overlap_pairs: List[Dict[str, Any]] = []
    phase_loop_scenes: List[int] = []

    # 1. Exact duplicate sentences across different scenes
    seen_sents: Dict[str, int] = {}
    for s_idx, _bp, vo in clean_vos:
        for raw_s in re.split(r"[।.!?\n]+", vo.lower()):
            st = re.sub(r"\s+", " ", raw_s).strip(" ,;:-—\"'")
            if len(st) < 18:
                continue
            prev_idx = seen_sents.get(st)
            if prev_idx is not None and prev_idx != s_idx:
                repeated_sentences.append({"first_scene": prev_idx, "repeat_scene": s_idx, "sentence": st[:110]})
                flagged.add(s_idx)
            else:
                seen_sents[st] = s_idx

    # 2. High lexical overlap (Jaccard) across adjacent chunk boundaries & distant story loops
    token_sets = [
        (s_idx, set(re.findall(r"[a-z0-9\u0900-\u097f]{3,}", vo.lower())))
        for s_idx, _bp, vo in clean_vos
    ]
    for i in range(n_tot):
        idx_a, set_a = token_sets[i]
        if len(set_a) < 4:
            continue
        for j in range(i + 1, n_tot):
            idx_b, set_b = token_sets[j]
            if len(set_b) < 4:
                continue
            union_sz = len(set_a | set_b)
            if union_sz <= 0:
                continue
            jac = len(set_a & set_b) / float(union_sz)
            thresh = 0.32 if (j == i + 1) else 0.38
            if jac >= thresh:
                high_overlap_pairs.append({"scene_a": idx_a, "scene_b": idx_b, "jaccard": round(jac, 2)})
                flagged.add(idx_b)

    # 3. Premature Outro CTA or out-of-order phase reset (e.g., Outro_CTA at S18 in a 42-scene video!)
    # Note: An intentional mid-video `Micro_Retention_Loop` (~25%..78% mark) IS allowed to carry a brief
    # Subscribe + Bell + `i`-button engagement cue, so only flag CTA text on non-Micro_Retention_Loop early scenes!
    early_cutoff = max(1, int(n_tot * 0.78))
    mid_loop_min = max(2, int(n_tot * 0.22))
    saw_outro_early = False
    for pos, (s_idx, bp, vo) in enumerate(clean_vos, start=1):
        bp_low = bp.lower()
        is_mid_retention_phase = ("micro_retention" in bp_low or "retention_loop" in bp_low) and (mid_loop_min <= pos <= early_cutoff)
        is_premature_outro_phase = ("outro" in bp_low) and (pos <= early_cutoff)
        is_premature_cta_text = (pos <= early_cutoff) and (not is_mid_retention_phase) and bool(_PREMATURE_OUTRO_CTA_RE.search(vo))
        if is_premature_outro_phase or is_premature_cta_text:
            saw_outro_early = True
            phase_loop_scenes.append(s_idx)
            flagged.add(s_idx)
        elif saw_outro_early and ("core" in bp_low) and pos <= early_cutoff + 2:
            phase_loop_scenes.append(s_idx)
            flagged.add(s_idx)

    return {
        "ok": len(flagged) == 0,
        "flagged_scene_indices": sorted(flagged),
        "repeated_sentences": repeated_sentences,
        "high_overlap_pairs": high_overlap_pairs,
        "phase_loop_scenes": sorted(set(phase_loop_scenes)),
    }


def _repair_repeated_scenes_with_llm(
    client: Any,
    models_chain: List[str],
    agent1: Agent1Output,
    scenes: List[SceneClipSpec],
    audit: Dict[str, Any],
    *,
    vo_lang_rule: str,
    enable_multi_speaker: bool = False,
) -> List[SceneClipSpec]:
    """
    Single-pass Continuity Editor: rewrites ONLY the scenes flagged by `audit_script_repetition`
    using full awareness of the complete episode arc + exact adjacent scenes (`S-1` and `S+1`),
    so zero lines, beats, or outros ever repeat!
    """
    flagged_ids = list(audit.get("flagged_scene_indices") or [])
    if not flagged_ids or not scenes:
        return scenes
    # Prioritize premature outro/loop scenes and exact sentence repeats first so worst issues always get fixed!
    prio_ids: List[int] = []
    for x in (
        list(audit.get("phase_loop_scenes") or [])
        + [int(r.get("repeat_scene") or 0) for r in (audit.get("repeated_sentences") or [])]
        + flagged_ids
    ):
        xi = int(x)
        if xi > 0 and xi not in prio_ids:
            prio_ids.append(xi)
    target_ids = prio_ids[:16]
    by_idx = {int(s.scene_index): s for s in scenes}
    full_arc_lines = [
        f"S{s.scene_index:02d} [{s.beat_phase} | {s.chapter_label}]: {_strip_speaker_labels_for_audit(s.voiceover_text)[:120]}"
        for s in scenes
    ]
    repair_targets = []
    for fid in target_ids:
        cur = by_idx.get(fid)
        if cur is None:
            continue
        prev_s = by_idx.get(fid - 1)
        next_s = by_idx.get(fid + 1)
        repair_targets.append({
            "scene_index": fid,
            "locked_beat_phase": cur.beat_phase,
            "locked_chapter_label": cur.chapter_label,
            "prev_scene_text": prev_s.voiceover_text if prev_s else "",
            "current_repeated_text": cur.voiceover_text,
            "next_scene_text": next_s.voiceover_text if next_s else "",
        })
    if not repair_targets:
        return scenes

    from pydantic import BaseModel as _PydBase

    class _RepairedOne(_PydBase):
        scene_index: int
        voiceover_text: str
        ssml_voice_cues: str
        dialogue_lines: List[DialogueLine] = Field(default_factory=list)
        on_screen_callout: str = ""

    class _RepairOut(_PydBase):
        scenes: List[_RepairedOne]

    repair_prompt = (
        f"You are a Senior Continuity Script Editor fixing script repetition inside ONE continuous video.\n"
        f"Topic: {agent1.topic} | Language: {agent1.language_tone} ({vo_lang_rule})\n"
        f"REPETITION ISSUES DETECTED:\n"
        f"- Repeated sentences: {json.dumps(audit.get('repeated_sentences', [])[:8], ensure_ascii=False)}\n"
        f"- High-overlap scene pairs: {json.dumps(audit.get('high_overlap_pairs', [])[:8], ensure_ascii=False)}\n"
        f"- Premature outro/loop scenes: {audit.get('phase_loop_scenes', [])}\n\n"
        f"FULL EPISODE ARC (already written — DO NOT repeat ANY event, line, or outro from other scenes!):\n"
        + "\n".join(full_arc_lines)
        + "\n\nREWRITE ONLY THESE FLAGGED SCENES so each scene bridges smoothly from `prev_scene_text` to `next_scene_text` "
        f"with 100% FRESH, NON-REPEATING narrative progression matching its `locked_beat_phase`:\n"
        + ("- Preserve multi-speaker `dialogue_lines` (`speaker`, `text`, `emotion`, `voice_archetype`) matching `voiceover_text`.\n" if enable_multi_speaker else "")
        + "- REVERENT DEITY HONORIFICS (Narrator & Callouts ONLY — Keep Character Dialogue Natural!): In `Narrator` narration and `on_screen_callout`, ALWAYS address deities respectfully (`Shri Krishna` / `Bal Shri Krishna` / `श्रीकृष्ण` / `कान्हा जी`, `Shri Ram` / `प्रभु श्रीराम`, `Shri Hanuman` / `हनुमान जी`, `Bhagwan Shiv` / `महादेव`, `Shri Balarama` / `बलराम जी`, `Radha Rani` / `राधा रानी`, `Maa Yashoda` / `माँ यशोदा`, `Lord Brahma`, `Indra Dev`, `Bhagwan Vishnu`, `Maa Durga`, `Shri Ganesh`). Inside character `dialogue_lines`, keep family/age relationships natural — Maa Yashoda, Nand Baba, elder brother Balarama, and friends naturally call little Krishna `कान्हा` or `लल्ला` (NEVER `कान्हा जी`)!\n"
        + "- STRICTLY ZERO subscribe/outro/moral-wrapup CTAs unless `locked_beat_phase` is `'Outro_CTA'` or `'Micro_Retention_Loop'`!\n"
        + f"Flagged scenes JSON:\n{json.dumps(repair_targets, ensure_ascii=False)}\n"
        f"Return STRICT JSON matching the schema."
    )
    try:
        inter = call_interaction_with_fallback(
            client,
            models=models_chain,
            max_retries=1,
            input=repair_prompt,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": _RepairOut.model_json_schema(),
            },
        )
        raw = (getattr(inter, "output_text", None) or "").strip()
        if raw:
            parsed = _RepairOut.model_validate_json(raw)
            for rep in parsed.scenes:
                orig = by_idx.get(int(rep.scene_index))
                if orig is not None and (rep.voiceover_text or "").strip():
                    orig.voiceover_text = rep.voiceover_text.strip()
                    orig.ssml_voice_cues = (rep.ssml_voice_cues or rep.voiceover_text).strip()
                    if enable_multi_speaker and rep.dialogue_lines:
                        orig.dialogue_lines = rep.dialogue_lines
                    if (rep.on_screen_callout or "").strip():
                        orig.on_screen_callout = rep.on_screen_callout.strip()[:48]
            logger.info("Repaired %d repeated scene(s) cleanly via Continuity Editor.", len(parsed.scenes))
    except ModelUnavailableError:
        raise
    except Exception as rep_exc:
        logger.warning("Continuity repetition repair skipped cleanly: %s", rep_exc)
    return scenes


def _plan_master_micro_beat_outline(
    client: Any,
    agent1: Agent1Output,
    baseline_scenes: List[SceneClipSpec],
    *,
    vo_lang_rule: str,
) -> Dict[int, str]:
    """
    Global Continuity Beat Sheet planner (strictly locked to `gemini-4-neon`, xhigh) matching
    Antigravity `produce_video.py` Phase 3A: assigns every scene `1..N` ONE unique, non-repeating
    `micro_beat` before batch scripting so multi-batch scripts never repeat or spoil later beats.
    """
    if len(baseline_scenes) <= 10:
        return {}
    from pydantic import BaseModel as _PydOutlineBase

    class _MicroBeatRow(_PydOutlineBase):
        scene_index: int
        unique_micro_beat: str

    class _MicroBeatPlan(_PydOutlineBase):
        plan: List[_MicroBeatRow]

    scaffold_rows = [
        {
            "scene_index": s.scene_index,
            "beat_phase": s.beat_phase,
            "chapter_label": s.chapter_label,
            "duration_sec": s.duration_sec,
        }
        for s in baseline_scenes
    ]
    beats_summary = [
        {
            "beat_id": b.beat_id,
            "phase": b.phase,
            "title": b.beat_title,
            "summary": b.narrative_summary,
        }
        for b in agent1.storyboard_beats
    ]
    outline_prompt = (
        f"You are a Master Narrative Continuity Architect planning ONE continuous {len(baseline_scenes)}-scene video.\n"
        f"Topic: {agent1.topic} | Niche: {agent1.niche} | Language: {agent1.language_tone} ({vo_lang_rule})\n"
        f"Storyboard Chapters:\n{json.dumps(beats_summary, ensure_ascii=False)}\n"
        f"Scene Scaffold ({len(baseline_scenes)} scenes):\n{json.dumps(scaffold_rows, ensure_ascii=False)}\n\n"
        f"Assign EVERY scene `1..{len(baseline_scenes)}` ONE distinct, concrete `unique_micro_beat` (14-24 words) so:\n"
        f"1. Zero events, examples, analogies, or confrontations ever repeat across any two scenes.\n"
        f"2. Scene 1 (`Visual_Hook_0_45s`) is a cold-open curiosity teaser ONLY (never explains Chapter 1 prematurely).\n"
        f"3. Only the mid-video `Micro_Retention_Loop` (~45-55% mark) includes a brief viewer question + Subscribe/Bell cue, and only final `Outro_CTA` scenes deliver the closing wrap-up.\n"
        f"4. For devotional/mythology stories, always use reverent deity honorifics (`Shri Krishna`, `Bal Shri Krishna`, `श्रीकृष्ण`, `Shri Balarama`, `Maa Yashoda`, `Shri Ram`, `Bhagwan Shiv`, etc.).\n"
        f"Return STRICT JSON matching the schema."
    )
    try:
        inter = call_interaction_with_fallback(
            client,
            models=[FRONTIER_LLM_MODEL],
            max_retries=1,
            input=outline_prompt,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": _MicroBeatPlan.model_json_schema(),
            },
        )
        raw = (getattr(inter, "output_text", None) or "").strip()
        if raw:
            parsed = _MicroBeatPlan.model_validate_json(raw)
            return {
                int(r.scene_index): r.unique_micro_beat.strip()
                for r in parsed.plan
                if (r.unique_micro_beat or "").strip()
            }
    except ModelUnavailableError:
        raise
    except Exception as exc:
        logger.debug("Master micro-beat outline fallback to baseline scaffold: %s", exc)
    return {}


def run_agent2_scene_scripting(
    agent1: Agent1Output,
    *,
    target_scene_count: Optional[int] = None,
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
    series_context: Optional[Dict[str, Any]] = None,
    enable_multi_speaker: bool = False,
    channel_title: str = "",
    config: Optional[OmniStudioConfig] = None,
) -> Agent2Output:
    """
    Executes Agent 2 (Multi-Model Visual & Vocal Scripting Agent).
    Produces 30–50 granular 8–12s Hollywood-grade scenes for Long videos, OR 4–18 rapid 4–7s vertical scenes for Short-Only videos.
    """
    cfg = config or OmniStudioConfig()
    is_series_mode = bool(agent1.series_id or (series_context and series_context.get("series_id")))
    has_locked_cast = bool(is_series_mode or (agent1.character_bible or "").strip())
    allow_cast = is_character_cast_channel(channel_title, agent1.niche, cinema_preset) or has_locked_cast
    if not allow_cast:
        enable_multi_speaker = False
    is_short_only = getattr(agent1, "video_format", "long_and_short") == "short_only"
    eff_format = "short_only" if is_short_only else "long_and_short"
    target_ar = "9:16" if is_short_only else "16:9"
    if is_short_only:
        total_sec = max(15.0, min(180.0, float(agent1.target_duration_minutes) * 60.0))
        computed_scenes = int(round(total_sec / 6.0))
        desired_count = target_scene_count or max(4, min(18, computed_scenes))
    else:
        total_sec = max(60.0, float(agent1.target_duration_minutes) * 60.0)
        # 8-Second Visual Reset Rule: ~10s avg cut length -> 30 scenes for 5 min, 36 for 6 min, 48 for 8 min
        computed_scenes = int(round(total_sec / 10.0))
        desired_count = target_scene_count or max(12, min(50, computed_scenes))

    baseline = _expand_deterministic_scenes(agent1, desired_count, cinema_preset=cinema_preset)
    world_rules = str((series_context or {}).get("world_rules") or "").strip()

    if is_series_mode:
        from backend.renderers.ai_video import sanitize_and_lock_series_visual_prompt

        for sc_b in baseline.scenes:
            sc_b.visual_prompt_veo_omni = sanitize_and_lock_series_visual_prompt(
                sc_b.visual_prompt_veo_omni,
                character_bible=agent1.character_bible,
                world_rules=world_rules,
                period_era=agent1.niche,
            )

    if not cfg.has_valid_gemini_key:
        return baseline

    try:
        client = get_genai_client(cfg.gemini_api_key)
        prof = get_niche_profile(agent1.niche)
        preset = get_cinema_preset(cinema_preset)

        # Generate in clean strictly beat-locked sequential batches (single pass for <=22 scenes!)
        total_planned = len(baseline.scenes)
        batch_size = total_planned if total_planned <= 22 else 18
        total_batches = max(1, (total_planned + batch_size - 1) // batch_size)
        enriched_scenes: List[SceneClipSpec] = []
        models_chain = get_frontier_models_chain(prefer="neon")

        lang_low = (agent1.language_tone or "").lower()
        is_pure_en = ("english" in lang_low) and ("hinglish" not in lang_low) and ("hindi" not in lang_low)
        vo_lang_rule = (
            "STRICT PURE GLOBAL ENGLISH ONLY — 100% International English with ZERO Hindi, Hinglish, or Romanized Hindi words anywhere!"
            if is_pure_en
            else f"strictly in {agent1.language_tone}"
        )
        ssml_style_desc = (
            "dynamic global documentary narrator emotion cues"
            if is_pure_en
            else "expressive Indian creator emotion cues"
        )
        master_micro_beats = _plan_master_micro_beat_outline(
            client,
            agent1,
            baseline.scenes,
            vo_lang_rule=vo_lang_rule,
        )

        for batch_idx, b_start in enumerate(range(0, total_planned, batch_size), start=1):
            slice_scenes = baseline.scenes[b_start : b_start + batch_size]
            slice_phases = {str(s.beat_phase) for s in slice_scenes}
            slice_chapters = {str(s.chapter_label) for s in slice_scenes}
            is_first_batch = batch_idx == 1
            is_final_batch = batch_idx == total_batches
            has_hook_in_batch = "Visual_Hook_0_45s" in slice_phases
            has_climax_in_batch = "Climax_Aha" in slice_phases
            has_outro_in_batch = "Outro_CTA" in slice_phases

            char_bible_block = (
                f"LOCKED CHARACTER IDENTITY BIBLE (CRITICAL — ZERO FACE DRIFT ACROSS ALL SCENES!):\n"
                f"  {agent1.character_bible}\n"
                f"  - Whenever the main protagonist appears on screen, set `features_main_character = true` AND describe them strictly matching the EXACT age, face, forehead markings/tilak, hairstyle, facial hair, and costume colors above (NEVER change their age, add/remove beards, or alter their outfit).\n"
                f"  - Whenever a scene is purely a wide landscape, temple exterior, crowd, or object close-up without the main protagonist in frame, set `features_main_character = false`.\n\n"
                if (agent1.character_bible or "").strip()
                else ""
            )
            prev_story_block = ""
            if enriched_scenes:
                prev_recap = [
                    f"S{ps.scene_index:02d} [{ps.beat_phase} | {ps.chapter_label}]: {_strip_speaker_labels_for_audit(ps.voiceover_text)[:130]}"
                    for ps in enriched_scenes
                ]
                last_prev_line = _strip_speaker_labels_for_audit(enriched_scenes[-1].voiceover_text)
                prev_story_block = (
                    "ALL PREVIOUS SCENES ALREADY WRITTEN (STRICT ANTI-REPETITION LOCK — EVERY EVENT BELOW ALREADY HAPPENED! "
                    "NEVER re-tell, re-introduce, or replay ANY beat, line, reveal, or confrontation listed below!):\n"
                    + "\n".join(f"  - {line}" for line in prev_recap)
                    + f"\n  -> EXACT ENDING OF PREVIOUS SCENE S{enriched_scenes[-1].scene_index:02d}: \"{last_prev_line}\"\n"
                    + f"  -> Scene S{slice_scenes[0].scene_index:02d} MUST pick up immediately on the VERY NEXT MOMENT without repeating a single phrase from S{enriched_scenes[-1].scene_index:02d}!\n\n"
                )
            # Only show chapter retention hooks belonging to THIS batch so earlier batches NEVER jump ahead to Climax/Outro!
            retention_hooks_summary = "\n".join(
                f"  - Chapter {b.beat_id} ({b.beat_title} · {b.phase}): {b.retention_device}"
                for b in agent1.storyboard_beats
                if (b.retention_device or "").strip() and (b.beat_title in slice_chapters or b.phase in slice_phases)
            )
            slice_micro_plan = [
                {"scene_index": s.scene_index, "beat_phase": s.beat_phase, "unique_micro_beat": master_micro_beats[s.scene_index]}
                for s in slice_scenes
                if s.scene_index in master_micro_beats
            ]
            micro_beat_block = (
                f"LOCKED MASTER CONTINUITY BEAT SHEET FOR THIS BATCH (cover ONLY each scene's assigned `unique_micro_beat` — NEVER steal later beats or repeat earlier ones!):\n"
                f"  {json.dumps(slice_micro_plan, ensure_ascii=False)}\n\n"
                if slice_micro_plan
                else ""
            )
            has_mid_retention_in_batch = "Micro_Retention_Loop" in slice_phases
            mid_cta_clause = (
                "Allow ONE brief mid-video viewer question + Subscribe/Bell + `i`-button cue ONLY inside the `Micro_Retention_Loop` scene; keep all `Core_Act` scenes 100% CTA-free!"
                if has_mid_retention_in_batch
                else "DO NOT ask viewers to subscribe or say goodbye!"
            )
            batch_scope_guard = (
                f"STRICT BATCH SCOPE LOCK — BATCH {batch_idx} OF {total_batches} "
                f"(Writing ONLY Scenes {slice_scenes[0].scene_index}..{slice_scenes[-1].scene_index} out of {total_planned} TOTAL scenes!):\n"
                f"  - PRESERVE each scene's EXACT `beat_phase` and `chapter_label` from the Baseline Scaffold JSON below — NEVER overwrite a `Core_Act` scene into `Climax_Aha` or `Outro_CTA`!\n"
                + (
                    f"  - THIS IS NOT THE FINAL BATCH! Still {total_planned - slice_scenes[-1].scene_index} more scene(s) remain AFTER this batch! "
                    f"STRICTLY FORBIDDEN in this batch: DO NOT resolve the final climax, DO NOT write an ending/moral summary, and {mid_cta_clause}\n"
                    if not is_final_batch
                    else "  - THIS IS THE FINAL BATCH: Deliver the climax payoff & closing CTA ONLY in the scenes marked `Climax_Aha` / `Outro_CTA` at the end — NEVER repeat earlier story events!\n"
                )
                + "  - REVERENT DEITY HONORIFICS (MANDATORY FOR DEVOTIONAL / MYTHOLOGY): Always use respectful honorifics (`Shri Krishna` / `Bal Shri Krishna` / `श्रीकृष्ण` / `कान्हा जी`, `Shri Ram` / `प्रभु श्रीराम`, `Shri Hanuman` / `हनुमान जी`, `Bhagwan Shiv` / `महादेव`, `Shri Balarama` / `बलराम जी`, `Radha Rani` / `राधा रानी`, `Maa Yashoda` / `माँ यशोदा`, `Lord Brahma`, `Indra Dev`, `Bhagwan Vishnu`, `Maa Durga`, `Shri Ganesh`) — NEVER call deities by a bare first name!\n\n"
                + micro_beat_block
            )
            beat_anchor_lines = ""
            if has_hook_in_batch and is_first_batch:
                beat_anchor_lines += f"Opening Hook Direction (use ONLY in `Visual_Hook_0_45s` scenes): {agent1.hook_script_0_45s}\n"
            if has_climax_in_batch:
                beat_anchor_lines += f"Climax Misconception Reveal (use ONLY in `Climax_Aha` scenes): {agent1.climax_misconception_aha}\n"
            if has_outro_in_batch and is_final_batch:
                beat_anchor_lines += f"Final Outro CTA (use ONLY in the final `Outro_CTA` scenes): {agent1.outro_cta_script}\n"
            channel_craft_block = _channel_narration_craft_guide(agent1)
            c_prof_s2 = get_comic_style_profile(cinema_preset, agent1.niche) if is_stylized_animation_preset(cinema_preset) else {}
            comic_art_block = (
                f"STYLIZED ANIMATION / COMIC VISUAL DIRECTION ({c_prof_s2.get('style_name', 'Stylized Animation')}):\n"
                f"  - Describe EVERY `visual_prompt_veo_omni` strictly in this art style: "
                f"{c_prof_s2.get('art_direction', '')}. Palette: {c_prof_s2.get('palette', '')}.\n"
                f"  - Strictly ZERO speech bubbles, ZERO comic caption boxes, and ZERO on-screen sound-effect letters!\n\n"
                if is_stylized_animation_preset(cinema_preset)
                else ""
            )
            parsed_cast_names = [
                ch["name"] for ch in parse_characters_from_bible(agent1.character_bible, agent1.character_anchor_prompt)
            ]
            multi_speaker_block = (
                "MULTI-CHARACTER SPOKEN DIALOGUE MODE (ACTIVE — STRICT VISUAL-TO-VOICE SYNC!):\n"
                f"  - Cast speakers available: Narrator"
                + (f", {', '.join(parsed_cast_names[:4])}" if parsed_cast_names else ", plus named characters from the story")
                + ".\n"
                "  - ONE ON-SCREEN CHARACTER PER SCENE MAX: Each scene may have ONLY `Narrator`, OR one character `X`, OR brief `Narrator` setup + one character `X`. NEVER put two different characters (e.g. Duryodhana + Bheem) speaking back-to-back in the same static scene — split replies into separate shot-reverse-shot scenes!\n"
                "  - VISUAL-SPEAKER LOCK: Whenever a non-Narrator character `X` speaks in `dialogue_lines`, `X` MUST be clearly visible as the primary foreground subject in `visual_prompt_veo_omni`. For flashbacks, wide landscapes, or off-screen subjects where `X` is NOT visible on screen, assign `speaker='Narrator'`!\n"
                "  - `voice_archetype` must strictly match the character's REAL age & gender (NEVER use 'youth' for adult gods/warriors; 'youth' is ONLY for young children!).\n"
                "  - ALSO keep `voiceover_text` synchronized cleanly as newline-separated `Speaker: dialogue text` lines matching `dialogue_lines` (all spoken text strictly in the requested language).\n\n"
                if enable_multi_speaker
                else "NARRATOR-ONLY VOICE MODE: Leave `dialogue_lines` strictly as `[]` and `features_main_character` as `false` for every scene.\n\n"
            )
            prompt = (
                f"You are Agent 2 — an Award-Winning Film Director & Vocal Scriptwriter inside OMNI STUDIO.\n"
                f"Topic: {agent1.topic} | Niche: {agent1.niche} | Language & Tone: {agent1.language_tone}\n"
                + (
                    f"Series Mode: {agent1.series_title or (series_context or {}).get('series_title', '')} · Episode #{agent1.episode_number or (series_context or {}).get('episode_number', 1)}\n"
                    f"World & Period Lock: {world_rules}\n"
                    if is_series_mode
                    else ""
                )
                + f"Cinema Look Preset: {cinema_preset}\n"
                f"  - Visual Aesthetic: {preset['camera_rig']}\n"
                f"  - Lighting Signature: {preset['lighting_signature']}\n"
                f"  - Color Grade: {preset['color_grade']}\n"
                f"  - Motion Style: {preset['motion_feel']}\n"
                f"Niche Visual Aesthetic: {prof['visual_style']}\n"
                f"Selected Title: {agent1.selected_title}\n"
                f"{batch_scope_guard}"
                f"{beat_anchor_lines}"
                + (
                    f"Chapter Retention Hooks for THIS batch ONLY:\n{retention_hooks_summary}\n\n"
                    if retention_hooks_summary
                    else "\n"
                )
                + f"{channel_craft_block}"
                f"{comic_art_block}"
                f"{multi_speaker_block}"
                f"{char_bible_block}"
                f"{prev_story_block}"
                f"Rewrite and elevate these {len(slice_scenes)} consecutive scenes (indices {slice_scenes[0].scene_index} to {slice_scenes[-1].scene_index}) "
                f"into breathtaking, filmable, high-retention {'9:16 VERTICAL YOUTUBE SHORT cinema (fast 4-7 second cuts, centered vertical portrait framing, zero filler)' if is_short_only else 'cinema (8-12 seconds each)'}:\n"
                f"1. `voiceover_text`: Natural, punchy, human-paced non-repetitive narration ({vo_lang_rule}; {'~12-17 spoken words per 5-6s vertical Short scene so it feels electric and complete inside the Short' if is_short_only else '~18-26 spoken words per 10s scene matching ~150 WPM with natural visual-settle breathing room'}).\n"
                + (
                    "   - **SCENE 1 COLD-OPEN HOOK RULE (CRITICAL — DISTINCT FROM MAIN CONTENT!):** For `scene_index == 1` (`Visual_Hook_0_45s`), NEVER read like the start of Chapter 1! Open with a high-energy, provocative highlight + curiosity question + persuasive trailer hook that makes viewers stay until the climax! Right after Scene 1 finishes, the Channel Theme Intro plays — then Scene 2 begins the actual deep dive.\n"
                    if ("hindi" in (agent1.language_tone or "").lower() or "hinglish" in (agent1.language_tone or "").lower())
                    else "   - **SCENE 1 COLD-OPEN HOOK RULE (ZERO LOGO INTERRUPTION):** For `scene_index == 1` (`Visual_Hook_0_45s`), open immediately with a surprising everyday paradox contrast and hook question that transitions seamlessly straight into Scene 2's visual proof with zero commercial intro delay.\n"
                )
                + (
                    ""
                    if is_short_only
                    else (
                        "   - **MID-VIDEO SUBSCRIBE + BELL, COMMENT & `i`-BUTTON CUE:** On the mid-video `Micro_Retention_Loop` scene (~45-55% mark), "
                        "weave ONE natural Subscribe & Bell callout ('If you are liking the video and would like to support us, please subscribe and hit the bell button so you get notified for the next episode!' — or authentic Hindi equivalent for Hindi videos), "
                        "a constructive topic question for the comments, AND a natural top-right **`i` button** related-video cue.\n"
                        "   - **CLIMAX PERSUASIVE PEAK & MORAL:** On `Climax_Aha` scenes, elevate writing into gripping, high-conviction dramatic emphasis that rewards staying until the reveal — AND for Religious & Devotional / DharmaGatha / mythology stories, explicitly deliver a warm, memorable **Moral of the Story / जीवन की सीख** right inside the climax!\n"
                        "   - **REVERENT DEITY HONORIFICS RULE (NARRATOR & METADATA ONLY — NATURAL IN-STORY DIALOGUE!):** In ALL `Narrator` lines and `on_screen_callout` tags, ALWAYS address deities with respectful honorifics — `Shri Krishna` / `Bal Shri Krishna` / `Bhagwan Shri Krishna` / `श्रीकृष्ण` / `कान्हा जी`, `Shri Ram` / `प्रभु श्रीराम`, `Shri Hanuman` / `हनुमान जी`, `Bhagwan Shiv` / `महादेव`, `Shri Balarama` / `बलराम जी`, `Radha Rani` / `राधा रानी`, `Maa Yashoda` / `माँ यशोदा`, `Lord Brahma` / `ब्रह्मा जी`, `Indra Dev` / `देवराज इंद्र`, `Bhagwan Vishnu` / `भगवान विष्णु`, `Maa Durga` / `माँ दुर्गा`, `Shri Ganesh` / `गणेश जी`. Inside in-story character `dialogue_lines`, keep interpersonal family/age relationships natural: parents and elders (`Maa Yashoda`, `Nand Baba`), older brother `Shri Balarama`, and boyhood friends naturally call him `कान्हा` or `लल्ला` — NEVER `कान्हा जी`!\n"
                    )
                )
                + f"2. `ssml_voice_cues`: Exact same spoken narration words enhanced with {ssml_style_desc} and explicit `<break time=\"0.45s\"/>` (or `0.6s`) visual-settle pauses after chapter openers and right before key reveals, analogies, or diagram pivots.\n"
                f"3. `visual_prompt_veo_omni` (CRITICAL — STRICT ZERO-DEFECT CINEMA FORMULA FOR GEMINI OMNI 1.2 FLASH & VEO 3.1):\n"
                f"   Every single scene prompt MUST be 55-95 words of PURE ASCII ENGLISH (NEVER mix Hindi/Devanagari or foreign words inside `visual_prompt_veo_omni`!) containing ALL FIVE layers:\n"
                f"   (a) PURE FRAMING & PERSPECTIVE (strictly alternate consecutive scenes: Wide Aerial Establishing -> Low-Angle Forward Tracking -> Intimate Macro Close-Up -> Smooth Circular Orbital View -> High Bird's-Eye Overhead -> Graceful Slow-Motion Close-Up -> Foreground Parallax Reveal -> Horizon Pull-Back). NEVER write film hardware or rig names ('ARRI', 'Panavision', 'RED', 'Kodak', 'Steadicam', 'gimbal', 'dolly', 'crane', 'drone', 'tripod', 'Camera') — AI video models literally draw physical video cameras in the middle of the scene when you name them!\n"
                f"   (b) LITERAL ANATOMICAL & PHYSICAL REALISM + POLICY-SAFE PG-13 CINEMA (CRITICAL!): Describe EVERY human, animal, and physical action with 100% literal biological and physical clarity so the video model NEVER hallucinates absurd visuals. For example, if a sacred cow pours milk onto an earthen mound, explicitly write 'pure white milk streaming naturally downward from the cow's udder beneath her belly onto the sacred earth while her head and closed mouth remain calm and serene' — NEVER write vague phrasing like 'cow pouring milk onto the sand'. For historical/mythological scenes, keep 100% era-authentic ancient props and zero modern objects. POLICY-SAFE PG-13 RULE (SO VEO / GOOGLE FLOW / OMNI NEVER BLOCK A SCENE): NEVER write graphic blood, open wounds, bleeding, flesh-cutting, gore, corpses, severed limbs, self-harm, or harm to children in `visual_prompt_veo_omni` or `sfx_cue`. Convey mythic gravity cinematically via weathered scars, flickering brass lamps, swirling ash/embers, dramatic silhouettes, bowed heads, and intense lighting.\n"
                f"   (c) LIVED-IN ATMOSPHERE & MICRO-DETAILS: Foreground/midground/background depth layers, natural surface reflections, drifting dust motes, temple incense, rain droplets, atmospheric haze, or natural background life. NEVER describe flat charts, slides, wireframe grids, or UI overlays.\n"
                f"   (d) MOTIVATED LIGHTING & FILM GRADE: Practical key lights, dramatic rim backlighting, volumetric sunbeams, shallow depth of field, cohesive with '{cinema_preset}'.\n"
                f"   (e) SINGLE UNBROKEN TAKE: Explicitly end with single unbroken continuous shot, no scene cuts, no dialogue, zero cameras or modern gear, and {STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE}\n"
                f"4. `camera_and_lighting_cue`: Concise 1-line framing & lighting note (NO camera brand names or rig hardware).\n"
                f"5. `sfx_cue` (CRITICAL — FRAME-SYNCED CINEMA FOLEY SOUND DESIGN): Describe the EXACT realistic physical sound effects "
                f"heard during the visible action of this scene (e.g., 'taut bowstring creak, explosive arrow release twang, and whistling flaming arrow cutting through air', "
                f"'revolving metallic divine chakra resonant cosmic hum with swirling wind vortex', 'distant temple conch shankh and rolling thunder', "
                f"'rain pattering on wet stone with gentle wind', 'crackling fire embers and breeze'). NEVER write cartoon beeps, 'ting', 'kinetic click', or generic risers.\n"
                f"6. Keep `asset_mode='ai_video'` and `motion_graphic_type='none'` for EVERY scene (zero flat Python charts).\n"
                f"7. Provide a crisp 3-6 word `on_screen_callout` in proper English for each scene.\n\n"
                f"Baseline scaffold JSON:\n{json.dumps([s.model_dump() for s in slice_scenes], ensure_ascii=False)}"
            )

            from pydantic import BaseModel as _PydBase

            class _SceneBatch(_PydBase):
                scenes: List[SceneClipSpec]

            interaction = call_interaction_with_fallback(
                client,
                models=models_chain,
                max_retries=2,
                input=prompt,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": _SceneBatch.model_json_schema(),
                },
            )
            raw = (getattr(interaction, "output_text", None) or "").strip()
            if raw:
                batch_obj = _SceneBatch.model_validate_json(raw)
                if len(batch_obj.scenes) == len(slice_scenes):
                    # Lock beat_phase & chapter_label back to scaffold so no early batch can ever jump to Climax/Outro!
                    for gen_sc, base_sc in zip(batch_obj.scenes, slice_scenes):
                        gen_sc.beat_phase = base_sc.beat_phase
                        if base_sc.chapter_label:
                            gen_sc.chapter_label = base_sc.chapter_label
                    enriched_scenes.extend(batch_obj.scenes)
                    continue
            enriched_scenes.extend(slice_scenes)

        # Normalize sequential indices first, then run automated Script Repetition Audit & Auto-Repair!
        for idx, sc in enumerate(enriched_scenes, start=1):
            sc.scene_index = idx
        rep_audit = audit_script_repetition(enriched_scenes)
        if not rep_audit["ok"]:
            logger.info(
                "Agent 2 detected %d repeated/overlapping scene(s) (%s); running Continuity Editor repair pass...",
                len(rep_audit["flagged_scene_indices"]),
                rep_audit["flagged_scene_indices"],
            )
            enriched_scenes = _repair_repeated_scenes_with_llm(
                client,
                models_chain,
                agent1,
                enriched_scenes,
                rep_audit,
                vo_lang_rule=vo_lang_rule,
                enable_multi_speaker=enable_multi_speaker,
            )

        # Lock ai_video & polish every prompt through the cinema guard
        for idx, sc in enumerate(enriched_scenes, start=1):
            sc.scene_index = idx
            sc.asset_mode = "ai_video"
            sc.motion_graphic_type = "none"
            sc.visual_prompt_veo_omni = build_cinematic_video_prompt(
                sc.visual_prompt_veo_omni,
                niche=agent1.niche,
                cinema_preset=cinema_preset,
                camera_cue=sc.camera_and_lighting_cue,
                sfx_cue=sc.sfx_cue,
                aspect_ratio=target_ar,
                duration_sec=sc.duration_sec,
                scene_index=idx,
            )
            if is_series_mode:
                from backend.renderers.ai_video import sanitize_and_lock_series_visual_prompt

                sc.visual_prompt_veo_omni = sanitize_and_lock_series_visual_prompt(
                    sc.visual_prompt_veo_omni,
                    character_bible=agent1.character_bible,
                    world_rules=world_rules,
                    period_era=agent1.niche,
                )
        chapters_md = _compute_chapters_markdown(enriched_scenes)
        auto_voice_cast: Dict[str, str] = {}
        if not allow_cast:
            for sc in enriched_scenes:
                sc.dialogue_lines = []
                sc.features_main_character = False
        elif enable_multi_speaker or any(bool(s.dialogue_lines) for s in enriched_scenes):
            from render_engine.audio_mixer import build_episode_voice_cast

            cast_profs = build_episode_voice_cast(
                enriched_scenes,
                character_bible=agent1.character_bible,
                language_tone=agent1.language_tone,
            )
            auto_voice_cast = {
                (v.get("display_name") or k): v.get("gemini_voice", "Charon")
                for k, v in cast_profs.items()
            }
        _is_devotional_ctx = any(
            tok in f"{agent1.niche} {agent1.topic} {cinema_preset}".lower()
            for tok in ("religious", "devotional", "dharmagatha", "myth", "krishna", "ramayan", "mahabharat", "hanuman", "shiv", "gokul", "vrindavan", "comic")
        )
        if _is_devotional_ctx:
            for sc in enriched_scenes:
                sc.on_screen_callout = enforce_deity_honorifics(sc.on_screen_callout, include_english_ram=True)
                if sc.dialogue_lines:
                    rebuilt_vo_parts: List[str] = []
                    for dl in sc.dialogue_lines:
                        if isinstance(dl, dict):
                            spk_d = str(dl.get("speaker") or "Narrator")
                            txt_d = str(dl.get("text") or "")
                            if txt_d:
                                fixed_d = (
                                    enforce_deity_honorifics(txt_d, include_english_ram=True)
                                    if is_narrator_speaker(spk_d)
                                    else naturalize_character_dialogue(txt_d, speaker=spk_d)
                                )
                                dl["text"] = fixed_d
                                rebuilt_vo_parts.append(fixed_d)
                        else:
                            spk_d = str(getattr(dl, "speaker", "Narrator") or "Narrator")
                            txt_d = str(getattr(dl, "text", "") or "")
                            if txt_d:
                                fixed_d = (
                                    enforce_deity_honorifics(txt_d, include_english_ram=True)
                                    if is_narrator_speaker(spk_d)
                                    else naturalize_character_dialogue(txt_d, speaker=spk_d)
                                )
                                dl.text = fixed_d
                                rebuilt_vo_parts.append(fixed_d)
                    if rebuilt_vo_parts:
                        sc.voiceover_text = " ".join(rebuilt_vo_parts)
                        sc.ssml_voice_cues = sc.voiceover_text
                else:
                    sc.voiceover_text = enforce_deity_honorifics(sc.voiceover_text, include_english_ram=True)
                    sc.ssml_voice_cues = enforce_deity_honorifics(sc.ssml_voice_cues, include_english_ram=True)
        return Agent2Output(
            topic=agent1.topic,
            niche=agent1.niche,
            language_tone=agent1.language_tone,
            video_format=eff_format,  # type: ignore[arg-type]
            total_scenes=len(enriched_scenes),
            total_estimated_duration_sec=round(sum(s.duration_sec for s in enriched_scenes), 1),
            chapters_markdown=chapters_md,
            voice_cast=auto_voice_cast,
            scenes=enriched_scenes,
        )
    except ModelUnavailableError:
        raise
    except Exception as exc:
        logger.info("Agent 2 LLM scripting fell back to structured baseline scenes: %s", exc)
        return baseline


def enhance_all_scenes_to_cinema(
    agent2: Agent2Output,
    *,
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
    character_bible: str = "",
    config: Optional[OmniStudioConfig] = None,
) -> Agent2Output:
    """
    Upgrades ALL scene visual prompts in an existing `Agent2Output` in-place to Hollywood-grade
    cinematography while strictly preserving the user's edited voiceovers, SSML cues, durations,
    and custom uploads. Enforces `character_bible` across every protagonist scene when provided.
    """
    cfg = config or OmniStudioConfig()
    prof = get_niche_profile(agent2.niche)
    preset = get_cinema_preset(cinema_preset)
    upgraded_scenes = [SceneClipSpec.model_validate(s.model_dump()) for s in agent2.scenes]
    clean_bible = (character_bible or "").strip()

    if cfg.has_valid_gemini_key:
        try:
            client = get_genai_client(cfg.gemini_api_key)
            models_chain = get_frontier_models_chain(prefer="neon")
            from pydantic import BaseModel as _PydBase

            class _CinemaRewriteItem(_PydBase):
                scene_index: int
                visual_prompt_veo_omni: str
                camera_and_lighting_cue: str
                sfx_cue: str
                features_main_character: Optional[bool] = None

            class _CinemaRewriteBatch(_PydBase):
                items: List[_CinemaRewriteItem]

            char_bible_block = (
                f"LOCKED CHARACTER IDENTITY BIBLE (CRITICAL — ZERO FACE DRIFT ACROSS ALL SCENES!):\n"
                f"  {clean_bible}\n"
                f"  - Whenever the main protagonist appears on screen, set `features_main_character = true` AND "
                f"describe them strictly matching the EXACT age, face, forehead markings/tilak, hairstyle, facial hair, "
                f"and costume colors above (NEVER change age, add/remove beards, or alter attire).\n"
                f"  - Whenever a scene is purely a landscape, temple exterior, crowd, or prop close-up without the "
                f"main protagonist in frame, set `features_main_character = false`.\n\n"
                if clean_bible
                else ""
            )

            batch_size = 18
            for b_start in range(0, len(upgraded_scenes), batch_size):
                chunk = upgraded_scenes[b_start : b_start + batch_size]
                compact_in = [
                    {
                        "scene_index": s.scene_index,
                        "chapter_label": s.chapter_label,
                        "duration_sec": s.duration_sec,
                        "voiceover_text": s.voiceover_text,
                        "current_visual_prompt": s.visual_prompt_veo_omni,
                        "current_sfx_cue": s.sfx_cue,
                        "features_main_character": s.features_main_character,
                    }
                    for s in chunk
                ]
                prompt = (
                    f"You are an Academy-Award Film Director & Supervising Sound Editor upgrading scenes for "
                    f"Gemini Omni 1.2 Flash, Veo 3.1, and Google Flow.\n"
                    f"Topic: {agent2.topic} | Niche: {agent2.niche} | Cinema Look: {cinema_preset}\n"
                    f"Visual Aesthetic & Grade: {preset['camera_rig']}; {preset['lighting_signature']}; {preset['color_grade']}\n"
                    f"Niche Visual Grammar: {prof['visual_style']}\n\n"
                    f"{char_bible_block}"
                    f"Rewrite `visual_prompt_veo_omni`, `camera_and_lighting_cue`, `sfx_cue`, and `features_main_character` "
                    f"for each scene below into spotless 55-90 word PURE ASCII ENGLISH "
                    f"{'vivid hand-inked ' + get_comic_style_profile(cinema_preset, agent2.niche)['style_name'] + ' comic book illustration prompts (bold ink linework, genre-matched cel-shading, ZERO speech bubbles or text)' if is_comic_visual_preset(cinema_preset) else 'photorealistic single-take cinema prompts'}:\n"
                    f"- Alternate pure perspective scales across consecutive scenes (Wide Establishing, Low-Angle Forward Tracking, "
                    f"Intimate Macro Close-Up, Smooth Circular Orbital View, High Bird's-Eye Overhead, Graceful Slow-Motion Close-Up, "
                    f"Foreground Parallax, Horizon Pull-Back). NEVER mention camera brands or physical rigs ('ARRI', 'Panavision', "
                    f"'RED', 'Steadicam', 'gimbal', 'dolly', 'crane', 'drone', 'tripod', 'Camera') so NO camera ever appears in frame!\n"
                    f"- Enforce 100% literal anatomical & physical realism (e.g., if a cow pours milk onto earth, explicitly specify "
                    f"'pure white milk streaming downward from her udder beneath her belly while her mouth remains closed and calm') "
                    f"and 100% era-authentic props with zero modern objects in ancient/historical scenes.\n"
                    f"- Replace any chart, slide, text card, infographic, or wireframe grid imagery with vivid physical "
                    f"real-world environments, tactile materials, atmospheric depth (mist/dust/reflections), and natural motion.\n"
                    f"- In `sfx_cue`, write concrete physical sound effects matching the action (e.g. bowstring snap & arrow whistle, "
                    f"revolving metallic chakra cosmic hum, rolling thunder, fire crackle) — zero cartoon beeps or clicks.\n"
                    f"- Strictly pure English ASCII in visual prompts, single unbroken shot, no scene cuts, no spoken dialogue, zero foreign letters.\n\n"
                    f"Scenes:\n{json.dumps(compact_in, ensure_ascii=False)}"
                )
                interaction = call_interaction_with_fallback(
                    client,
                    models=models_chain,
                    max_retries=2,
                    input=prompt,
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": _CinemaRewriteBatch.model_json_schema(),
                    },
                )
                raw = (getattr(interaction, "output_text", None) or "").strip()
                if raw:
                    parsed = _CinemaRewriteBatch.model_validate_json(raw)
                    by_idx = {it.scene_index: it for it in parsed.items}
                    for s in chunk:
                        if s.scene_index in by_idx:
                            s.visual_prompt_veo_omni = by_idx[s.scene_index].visual_prompt_veo_omni
                            s.camera_and_lighting_cue = by_idx[s.scene_index].camera_and_lighting_cue
                            if by_idx[s.scene_index].sfx_cue.strip():
                                s.sfx_cue = by_idx[s.scene_index].sfx_cue.strip()
                            if by_idx[s.scene_index].features_main_character is not None:
                                s.features_main_character = bool(by_idx[s.scene_index].features_main_character)
        except ModelUnavailableError:
            raise
        except Exception as exc:
            logger.info("LLM batch cinema prompt enhancer fell back to deterministic DP polish: %s", exc)

    # Guarantee every scene is normalized to ai_video (unless user attached custom upload) + cinema-polished
    for idx, sc in enumerate(upgraded_scenes, start=1):
        sc.scene_index = idx
        if sc.asset_mode != "custom_upload":
            sc.asset_mode = "ai_video"
            sc.motion_graphic_type = "none"
        sc.visual_prompt_veo_omni = build_cinematic_video_prompt(
            sc.visual_prompt_veo_omni,
            niche=agent2.niche,
            cinema_preset=cinema_preset,
            camera_cue=sc.camera_and_lighting_cue,
            sfx_cue=sc.sfx_cue,
            duration_sec=sc.duration_sec,
            scene_index=idx,
        )

    return Agent2Output(
        topic=agent2.topic,
        niche=agent2.niche,
        language_tone=agent2.language_tone,
        total_scenes=len(upgraded_scenes),
        total_estimated_duration_sec=round(sum(s.duration_sec for s in upgraded_scenes), 1),
        chapters_markdown=_compute_chapters_markdown(upgraded_scenes),
        scenes=upgraded_scenes,
    )

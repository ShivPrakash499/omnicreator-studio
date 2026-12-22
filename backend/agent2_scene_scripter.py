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
from typing import Any, Dict, List, Optional

from backend.config import (
    CINEMATIC_SHOT_CHOREOGRAPHY,
    DEFAULT_CINEMA_PRESET,
    FAST_AGENT_MODEL,
    REASONING_FALLBACK_MODEL,
    SCRIPT_FRONTIER_MODEL,
    STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE,
    OmniStudioConfig,
    build_cinematic_video_prompt,
    call_interaction_with_fallback,
    format_timestamp,
    get_cinema_preset,
    get_comic_style_profile,
    get_genai_client,
    get_niche_profile,
    is_comic_visual_preset,
    is_stylized_animation_preset,
    parse_characters_from_bible,
    resolve_current_model,
)
from backend.schemas import Agent1Output, Agent2Output, SceneClipSpec

logger = logging.getLogger("omni_studio.agent2")


def _channel_narration_craft_guide(agent1: Agent1Output) -> str:
    """
    Returns channel-authentic narration cadence, pause placement, and crisp on-screen label rules
    matching the 4 flagship reference styles (ByteByteGo, The Plain Bagel, 3Blue1Brown, Wendover).
    """
    blob = f"{agent1.niche} {agent1.topic} {agent1.language_tone} {agent1.selected_title}".lower()
    if any(k in blob for k in ("bytebytego", "fireship", "reducible", "system design", "ai & future tech", "coding", "stripe", "kafka", "redis", "kubernetes", "sql", "microservice", "llm", "api", "payment")):
        return (
            "REFERENCE CHANNEL VOICE & SCRIPT CRAFT — BYTEBYTEGO / FIRESHIP (SYSTEM DESIGN & TECH):\n"
            "  - Cadence: Calm, confident senior software engineer at ~150 WPM. Write crisp 11-16 word declarative sentences.\n"
            "  - Structure: Use clean Limitation -> Mechanism pivots ('A simple retry fails because... Instead, Stripe attaches an idempotency key.'). Avoid hype filler or repetitive rhetorical questions.\n"
            "  - Visual-Settle Pauses: Place `<break time=\"0.45s\"/>` in `ssml_voice_cues` right after short numbered headers ('One, Idempotency Keys. <break time=\"0.45s\"/> ...') and right before architecture/formula takeaways.\n"
            "  - Concrete Anchors: Include real engineering terms, payloads, metrics, or modular formulas ('10,000 TPS', 'HTTP 409', 'UUID v4', 'Reliability = Key + Lock + Ledger') so motion graphics render crisp labeled boxes, code snippets, and equations.\n"
            "  - `on_screen_callout`: Strictly 2-4 crisp whiteboard words (e.g., 'Idempotency Key', 'Double-Charge Trap', 'Distributed Lock').\n\n"
        )
    if any(k in blob for k in ("plain bagel", "money & macro", "whiteboard finance", "personal finance", "finance", "roth ira", "401(k)", "mortgage", "tax", "compound", "federal reserve", "inflation", "etf", "stock")):
        return (
            "REFERENCE CHANNEL VOICE & SCRIPT CRAFT — THE PLAIN BAGEL / MONEY & MACRO (FINANCE & MACRO):\n"
            "  - Cadence: Calm, trustworthy, analytical North American finance educator at ~145 WPM. Zero hype or get-rich-quick exaggeration.\n"
            "  - Structure: Ground every concept in exact dollar figures, percentages, and side-by-side tradeoffs ('At 7% annually, $500 a month compounds to $1.04 million over 36 years.').\n"
            "  - Visual-Settle Pauses: Place `<break time=\"0.5s\"/>` in `ssml_voice_cues` right before surprising math revelations, tax-bracket transitions, or fee-drag totals.\n"
            "  - Concrete Anchors: Embed crisp numbers and formulas ('22% Marginal Rate', 'FV = PMT * ((1+r)^n - 1)/r', '0.75% Expense Drag') so charts and waterfall breakdowns stay quantitative.\n"
            "  - `on_screen_callout`: Strictly 2-4 crisp executive words (e.g., 'Tax-Free Growth', '22% Bracket Cliff', 'Compound Curve').\n\n"
        )
    if any(k in blob for k in ("3blue1brown", "veritasium", "branch education", "science & space", "education", "tutorials", "physics", "quantum", "transistor", "circuit", "electric", "satellite", "gps", "fiber optic", "relativity", "math")):
        return (
            "REFERENCE CHANNEL VOICE & SCRIPT CRAFT — 3BLUE1BROWN / VERITASIUM / BRANCH EDUCATION (SCIENCE & STEM):\n"
            "  - Cadence: Warm, deeply curious STEM explainer at ~145 WPM. Build physical intuition FIRST, then reveal the mathematical or physical law.\n"
            "  - Structure: Contrast naive intuition against reality ('Most people assume electrons race down the wire. In reality, energy flows through the surrounding field.').\n"
            "  - Visual-Settle Pauses: Place `<break time=\"0.5s\"/>` in `ssml_voice_cues` right before aha-moment insights and key equations.\n"
            "  - Concrete Anchors: Name real physical quantities, scales, and formulas ('0.1 mm/s Drift', 'S = (1/mu0)(E x B)', '38 Microseconds/Day') so the 3D/blackboard animation visualizes genuine physics.\n"
            "  - `on_screen_callout`: Strictly 2-4 crisp blackboard words (e.g., 'Poynting Vector', 'Silicon Gate', 'Time Dilation').\n\n"
        )
    if any(k in blob for k in ("wendover", "polymatter", "reallifelore", "history & geopolitics", "business & case", "geopolitics", "supply chain", "logistics", "chokepoint", "rail", "nvidia", "tsmc", "airline", "shipping", "semiconductor")):
        return (
            "REFERENCE CHANNEL VOICE & SCRIPT CRAFT — WENDOVER PRODUCTIONS / POLYMATTER / REALLIFELORE (GEOPOLITICS & LOGISTICS):\n"
            "  - Cadence: Authoritative, incisive video-essay narrator at ~148 WPM. Crisp cause-and-effect chains connecting geography, economics, and engineering.\n"
            "  - Structure: Lead with a striking scale contrast or logistical paradox, then trace the route/cost step-by-step across regions.\n"
            "  - Visual-Settle Pauses: Place `<break time=\"0.45s\"/>` in `ssml_voice_cues` on geographic pivots, corridor bottlenecks, and cost-multiplier reveals.\n"
            "  - Concrete Anchors: Include real regions, corridors, tonnage, distances, and dollar costs ('21% Global Oil', 'Strait of Malacca', '$1.2B per Mile', '90% Advanced Chips').\n"
            "  - `on_screen_callout`: Strictly 2-4 crisp cartographic words (e.g., 'Malacca Bottleneck', '10x Rail Cost', 'TSMC Supply Web').\n\n"
        )
    return ""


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


def run_agent2_scene_scripting(
    agent1: Agent1Output,
    *,
    target_scene_count: Optional[int] = None,
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
    series_context: Optional[Dict[str, Any]] = None,
    enable_multi_speaker: bool = False,
    config: Optional[OmniStudioConfig] = None,
) -> Agent2Output:
    """
    Executes Agent 2 (Multi-Model Visual & Vocal Scripting Agent).
    Produces 30–50 granular 8–12s Hollywood-grade scenes for Long videos, OR 4–18 rapid 4–7s vertical scenes for Short-Only videos.
    """
    cfg = config or OmniStudioConfig()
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
    is_series_mode = bool(agent1.series_id or (series_context and series_context.get("series_id")))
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

        # Generate in clean batches of up to 18 scenes per call to preserve high prompt quality & prevent truncation
        batch_size = 18
        enriched_scenes: List[SceneClipSpec] = []
        models_chain = [
            resolve_current_model(FAST_AGENT_MODEL, "gemini-3.8-flash"),
            resolve_current_model(REASONING_FALLBACK_MODEL, "gemini-4-argon"),
            resolve_current_model(SCRIPT_FRONTIER_MODEL, "gemini-4-hydrogen"),
            "gemini-3.5-flash-lite",
        ]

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

        for b_start in range(0, len(baseline.scenes), batch_size):
            slice_scenes = baseline.scenes[b_start : b_start + batch_size]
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
                    f"Scene {ps.scene_index}: {ps.voiceover_text[:95]}"
                    for ps in enriched_scenes[-18:]
                ]
                prev_story_block = (
                    "PREVIOUS SCENES ALREADY NARRATED (CRITICAL — ADVANCE THE STORY FORWARD, NEVER REPEAT THESE EVENTS OR VISUALS!):\n"
                    + "\n".join(f"  - {line}" for line in prev_recap)
                    + "\n\n"
                )
            retention_hooks_summary = "\n".join(
                f"  - Chapter {b.beat_id} ({b.beat_title} · {b.phase}): {b.retention_device}"
                for b in agent1.storyboard_beats
                if (b.retention_device or "").strip()
            )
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
                "MULTI-CHARACTER SPOKEN DIALOGUE MODE (ACTIVE — DISTINCT VOICES PER CHARACTER!):\n"
                f"  - Cast speakers available: Narrator"
                + (f", {', '.join(parsed_cast_names[:4])}" if parsed_cast_names else ", plus named characters from the story")
                + ".\n"
                "  - For EVERY scene, populate `dialogue_lines` as a list of 1 to 2 short spoken turns (`speaker`, `text`, `emotion`, `voice_archetype` in {'narrator','hero','villain','mentor','female','youth','elder'}).\n"
                "  - Let `Narrator` set the stage and pacing, while letting on-screen characters speak vivid, short, punchy in-character dialogue lines directly in dramatic confrontation, reveal, and climax scenes!\n"
                "  - ALSO keep `voiceover_text` synchronized cleanly as newline-separated `Speaker: dialogue text` lines matching `dialogue_lines` (all spoken text strictly in the requested language).\n\n"
                if enable_multi_speaker
                else ""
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
                f"Opening Hook Direction: {agent1.hook_script_0_45s}\n"
                f"Climax Misconception Reveal: {agent1.climax_misconception_aha}\n"
                f"Chapter Retention Hooks (weave these curiosity loops & pattern interrupts naturally into the corresponding chapter's narration & visuals):\n{retention_hooks_summary}\n\n"
                f"{channel_craft_block}"
                f"{comic_art_block}"
                f"{multi_speaker_block}"
                f"{char_bible_block}"
                f"{prev_story_block}"
                f"Rewrite and elevate these {len(slice_scenes)} consecutive scenes (indices {slice_scenes[0].scene_index} to {slice_scenes[-1].scene_index}) "
                f"into breathtaking, filmable, high-retention {'9:16 VERTICAL YOUTUBE SHORT cinema (fast 4-7 second cuts, centered vertical portrait framing, zero filler)' if is_short_only else 'cinema (8-12 seconds each)'}:\n"
                f"1. `voiceover_text`: Natural, punchy, human-paced non-repetitive narration ({vo_lang_rule}; {'~12-17 spoken words per 5-6s vertical Short scene so it feels electric and complete inside the Short' if is_short_only else '~18-26 spoken words per 10s scene matching ~150 WPM with natural visual-settle breathing room'}).\n"
                f"   - **SCENE 1 COLD-OPEN HOOK RULE (CRITICAL — DISTINCT FROM MAIN CONTENT!):** For `scene_index == 1` (`Visual_Hook_0_45s`), NEVER read like the start of Chapter 1! Open with a high-energy, provocative highlight + curiosity question + persuasive trailer hook that makes viewers stay until the climax! Right after Scene 1 finishes, the Channel Theme Intro plays — then Scene 2 begins the actual deep dive.\n"
                + (
                    ""
                    if is_short_only
                    else (
                        "   - **MID-VIDEO CONSTRUCTIVE COMMENT & `i`-BUTTON CUE:** On the mid-video `Micro_Retention_Loop` scene (~middle of this video), "
                        "weave ONE natural, constructive question inviting viewers to share their real perspective in the comments AND explicitly invite them "
                        "to tap the **`i` button in the top-right corner** to watch our related deep-dive video (do NOT sound spammy — tie it directly to the topic!).\n"
                        "   - **CLIMAX PERSUASIVE PEAK:** On `Climax_Aha` scenes, elevate writing into gripping, high-conviction dramatic emphasis that rewards staying until the reveal.\n"
                    )
                )
                + f"2. `ssml_voice_cues`: Exact same spoken narration words enhanced with {ssml_style_desc} and explicit `<break time=\"0.45s\"/>` (or `0.6s`) visual-settle pauses after chapter openers and right before key reveals, formulas, or diagram pivots.\n"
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
                    enriched_scenes.extend(batch_obj.scenes)
                    continue
            enriched_scenes.extend(slice_scenes)

        # Normalize sequential indices, lock ai_video & polish every prompt through the cinema guard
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
        if enable_multi_speaker or any(bool(s.dialogue_lines) for s in enriched_scenes):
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
            models_chain = [
                resolve_current_model(FAST_AGENT_MODEL, "gemini-3.8-flash"),
                resolve_current_model(REASONING_FALLBACK_MODEL, "gemini-4-argon"),
            ]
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

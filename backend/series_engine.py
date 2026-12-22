"""
OMNI STUDIO (Series Engine) — Episodic Narrative & Cast Lock (`backend/series_engine.py`)
=========================================================================================
Manages continuous multi-episode video sagas (e.g., 1920s Crime, Prison Escape Thriller,
Medieval Dynasty) with:
1. On-the-fly Series Bible + Locked Recurring Cast generation (Gemini or rich offline baseline)
2. Zero-credit Google Flow OR Vertex AI on-the-fly reference portrait generation saved to disk
3. Immutable `Name: physical + wardrobe` Bible text compatible with `parse_characters_from_bible`
4. Episode-to-episode cliffhanger & recap continuity tracking in SQLite (`series` table)
"""

from __future__ import annotations

import base64
import io
import json
import logging
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from google.genai import types as genai_types
from PIL import Image
from pydantic import BaseModel, Field

from backend.config import (
    DEFAULT_BGM_PRESET,
    DEFAULT_CINEMA_PRESET,
    FAST_AGENT_MODEL,
    IMAGE_CONTINUITY_MODEL,
    REASONING_FALLBACK_MODEL,
    SCRIPT_FRONTIER_MODEL,
    STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE,
    OmniStudioConfig,
    call_interaction_with_fallback,
    get_flow_nano_banana_models,
    get_genai_client,
    get_nano_banana_model_chain,
    get_niche_profile,
    get_vertex_adc_credentials,
    get_comic_style_profile,
    is_comic_visual_preset,
    is_stylized_animation_preset,
    resolve_current_model,
    sanitize_policy_safe_visual_text,
    sanitize_slug,
)
from backend.schemas import Agent1Output, SeriesBible, SeriesCharacterLock

logger = logging.getLogger("omni_studio.series_engine")


def _build_baseline_series_bible(
    title: str,
    premise: str,
    sub_niche: str,
    language_tone: str,
    *,
    cinema_preset: str,
    bgm_preset: str,
    num_characters: Optional[int],
    series_id: str,
    video_format: str = "long_and_short",
    target_episodes: int = 0,
) -> SeriesBible:
    low = (sub_niche or "").lower()
    clean_title = title.strip() or "The Crimson Syndicate"
    clean_premise = (premise or "").strip() or f"An atmospheric multi-episode saga set in the world of {clean_title}."

    if "1920" in low or "peaky" in low or "crime" in low:
        world_rules = (
            "1920s British industrial street & dockland world: rain-slicked cobblestones, drifting coal smoke, "
            "amber gaslight lamps, horse carts and vintage 1920s sedans only, wool flat caps and heavy tweed overcoats, "
            "strictly zero modern smartphones, zero neon LEDs, zero cameras."
        )
        cast_pool = [
            SeriesCharacterLock(
                name="Vikram",
                role="Lead Protagonist / Mastermind",
                visual_description=(
                    "32-year-old sharp-featured Indian-heritage gang strategist with cropped dark textured hair, neatly trimmed stubble, "
                    "intense steel-dark eyes, tailored dark charcoal three-piece wool waistcoat, crisp white collarless shirt, heavy tweed overcoat, "
                    "dark wool flat cap and brass pocket watch chain"
                ),
            ),
            SeriesCharacterLock(
                name="Inspector Harlan",
                role="Antagonist / Ruthless Lawman",
                visual_description=(
                    "48-year-old stern broad-shouldered detective with silver-streaked slicked hair, weathered jaw, cold grey eyes, "
                    "charcoal bowler hat, double-breasted dark trenchcoat and leather gloves"
                ),
            ),
            SeriesCharacterLock(
                name="Meera",
                role="Key Ally / Bookkeeper & Strategist",
                visual_description=(
                    "29-year-old poised intelligent bookkeeper with sleek dark bob hair, calm piercing gaze, tailored emerald-green 1920s wool coat, "
                    "amber brooch and leather ledger"
                ),
            ),
            SeriesCharacterLock(
                name="Rajan",
                role="Enforcer / Brother-in-Arms",
                visual_description=(
                    "35-year-old rugged heavy-set loyal enforcer with thick dark beard, weathered scar near eyebrow, brown herringbone jacket, "
                    "rolled shirt sleeves and peaked flat cap"
                ),
            ),
        ]
    elif "prison" in low or "break" in low:
        world_rules = (
            "High-security penitentiary & structural escape world: towering brutalist concrete cellblocks, cold iron cell bars, "
            "shadowed steam maintenance tunnels, rain-swept searchlight courtyard, faded utility jackets and hand-sketched architectural blueprints, "
            "strictly zero cameras or modern studio rigs."
        )
        cast_pool = [
            SeriesCharacterLock(
                name="Aarav",
                role="Lead Protagonist / Structural Architect",
                visual_description=(
                    "31-year-old sharp-eyed structural engineer with close-cropped dark hair, light stubble, calm calculating gaze, "
                    "faded steel-grey prison utility shirt over dark thermal tee and rolled forearm sleeves"
                ),
            ),
            SeriesCharacterLock(
                name="Captain Bellick",
                role="Antagonist / Chief Guard",
                visual_description=(
                    "45-year-old intimidating senior prison captain with stern square jaw, buzzcut brown hair, starched dark navy correctional uniform, "
                    "brass badge and heavy iron keyring"
                ),
            ),
            SeriesCharacterLock(
                name="Kabir",
                role="Key Ally / Veteran Cellmate",
                visual_description=(
                    "38-year-old observant veteran inmate with weathered brown beard, dark knit beanie, worn canvas prison jacket "
                    "and quiet intense expression"
                ),
            ),
            SeriesCharacterLock(
                name="Dr. Naina",
                role="Inside Contact / Infirmary Doctor",
                visual_description=(
                    "33-year-old compassionate yet guarded infirmary physician with dark tied-back hair, crisp white medical coat over navy blouse "
                    "and stethoscope"
                ),
            ),
        ]
    elif "horror" in low or "supernatural" in low or "ghost" in low or "mystery" in low:
        world_rules = (
            "Haunted moonlit supernatural thriller world: mist-shrouded crumbling manor corridors, desolate wind-swept "
            "open fields, flickering antique brass lanterns, stark shadows, creeping fog, strictly PG-13 psychological "
            "dread with zero cameras or studio gear."
        )
        cast_pool = [
            SeriesCharacterLock(
                name="Dev",
                role="Lead Protagonist / Paranormal Investigator",
                visual_description=(
                    "32-year-old intense investigator with messy dark hair, tired piercing eyes, light beard stubble, "
                    "weathered dark olive field coat over black turtleneck, holding a warm glowing vintage brass lantern"
                ),
            ),
            SeriesCharacterLock(
                name="Ananya",
                role="Key Ally / Archivist & Folklore Historian",
                visual_description=(
                    "29-year-old sharp-witted historian with dark braided hair, round tortoise-shell glasses, "
                    "deep burgundy wool shawl over cream blouse, clutching an ancient leather-bound folklore journal"
                ),
            ),
            SeriesCharacterLock(
                name="The Shadow Keeper",
                role="Antagonist / Spectral Entity",
                visual_description=(
                    "Tall gaunt shrouded figure in tattered midnight-black ancient cloak with glowing pale amber eyes "
                    "barely visible beneath a deep hood, surrounded by curling cold silver mist"
                ),
            ),
        ]
    elif "religious" in low or "devotional" in low or "myth" in low or "dharm" in low or "mahabharat" in low:
        world_rules = (
            "Sacred ancient Indian mythological epic world: twilight Kurukshetra battlegrounds, carved sandstone "
            "temples glowing with brass oil diyas, golden chariots, authentic silk dhotis, ornate gold crowns, "
            "strictly ancient era-authentic with zero modern items or cameras."
        )
        cast_pool = [
            SeriesCharacterLock(
                name="Bheem",
                role="Lead Hero / Mighty Warrior",
                visual_description=(
                    "Titanic broad-shouldered ancient Indian warrior with thick dark flowing hair, fierce determined eyes, "
                    "trimmed dark warrior beard, bold crimson forehead tilak, gleaming golden armlets, vibrant saffron silk "
                    "dhoti with ornate golden waist belt, wielding a colossal engraved golden mace"
                ),
            ),
            SeriesCharacterLock(
                name="Duryodhana",
                role="Main Rival / Proud Crown Prince",
                visual_description=(
                    "Imposing muscular royal warrior prince with arched fierce brows, thick curled dark mustache and trimmed "
                    "royal beard, towering ornate golden crown, gleaming crimson-and-gold chest armor, billowing crimson cloak, "
                    "gripping a heavy spiked golden mace"
                ),
            ),
            SeriesCharacterLock(
                name="Shri Krishna",
                role="Divine Guide / Strategist",
                visual_description=(
                    "Serene radiant blue-hued divine figure with calm compassionate eyes, golden crown adorned with a "
                    "vibrant peacock feather, luminous white U-shaped forehead tilak, shimmering golden yellow pitambara "
                    "silk dhoti and royal garlands surrounded by subtle golden aura"
                ),
            ),
        ]
    elif "medieval" in low or "dynasty" in low:
        world_rules = (
            "Medieval stone fortress & dynastic war world: torchlit war rooms with parchment maps, cold overcast skies, "
            "forged steel plate, chainmail and fur-trimmed wool cloaks, strictly medieval era-authentic with zero modern items."
        )
        cast_pool = [
            SeriesCharacterLock(
                name="Rudra",
                role="Lead Protagonist / Exiled Commander",
                visual_description=(
                    "33-year-old seasoned warrior-prince with shoulder-length dark hair, neatly trimmed beard, faint weathered brow scar, "
                    "engraved dark steel shoulder plates over coarse crimson tunic and fur-lined cloak"
                ),
            ),
            SeriesCharacterLock(
                name="Lord Malhar",
                role="Antagonist / Usurper Regent",
                visual_description=(
                    "50-year-old calculating nobleman with silver-threaded beard, dark velvet royal robe, gold signet ring and steel-trimmed mantle"
                ),
            ),
            SeriesCharacterLock(
                name="Kaveri",
                role="Key Ally / Royal Spymaster",
                visual_description=(
                    "28-year-old sharp-witted spymaster with braided dark hair, hooded indigo travel cloak, leather satchel and subtle silver dagger sheath"
                ),
            ),
            SeriesCharacterLock(
                name="Sena",
                role="Veteran Shield-Bearer",
                visual_description=(
                    "40-year-old scarred loyal shield-captain in dented iron brigandine armor and leather gauntlets"
                ),
            ),
        ]
    else:
        prof = get_niche_profile(sub_niche)
        world_rules = (
            f"Gritty serialized cinema universe tailored to '{clean_title}' ({sub_niche}): {prof['visual_style']}. "
            "Maintain consistent recurring faces, costumes, lighting grade, and zero physical cameras."
        )
        cast_pool = [
            SeriesCharacterLock(
                name="Arjun",
                role="Lead Protagonist",
                visual_description=(
                    "32-year-old charismatic high-stakes strategist with sharp jawline, short dark swept hair, trimmed beard, "
                    "intense eyes, dark tailored charcoal overcoat over crisp collared shirt"
                ),
            ),
            SeriesCharacterLock(
                name="Viktor",
                role="Antagonist / Mastermind Rival",
                visual_description=(
                    "46-year-old formidable rival with silver temples, cold piercing stare, structured dark trenchcoat and steel wristwatch"
                ),
            ),
            SeriesCharacterLock(
                name="Rhea",
                role="Key Ally / Specialist",
                visual_description=(
                    "29-year-old razor-sharp specialist with shoulder-length dark hair, midnight leather jacket and calm analytical poise"
                ),
            ),
            SeriesCharacterLock(
                name="Dev",
                role="Field Operative",
                visual_description=(
                    "36-year-old agile operative with dark stubble, matte slate bomber jacket and vigilant posture"
                ),
            ),
        ]

    eff_baseline_n = 3 if (num_characters is None or int(num_characters) <= 0) else max(1, min(6, int(num_characters)))
    selected_cast = cast_pool[:eff_baseline_n]
    is_comic_series = is_stylized_animation_preset(cinema_preset)
    c_prof_series = get_comic_style_profile(cinema_preset, sub_niche) if is_comic_series else {}
    for ch in selected_cast:
        if is_comic_series:
            ch.portrait_prompt = (
                f"{c_prof_series.get('style_name', 'Graphic Novel & Comic Book Art')} character reference sheet portrait of "
                f"{ch.name} ({ch.role}), {ch.visual_description}, {c_prof_series.get('art_direction', 'bold black ink linework')}, "
                f"waist-up three-quarter angle against a {c_prof_series.get('portrait_bg', 'clean neutral parchment-slate backdrop')}, "
                f"ZERO speech bubbles, ZERO text, ZERO cameras, ZERO watermarks."
            )
        else:
            ch.portrait_prompt = (
                f"Photorealistic 8K cinematic character portrait of {ch.name} ({ch.role}), "
                f"{ch.visual_description}, three-quarter angle against a plain warm dark-gray neutral studio backdrop, "
                f"soft dramatic rim key light, natural skin pores, zero text, zero cameras, zero watermarks."
            )

    eff_fmt = "short_only" if str(video_format or "").strip() == "short_only" else "long_and_short"
    return SeriesBible(
        series_id=series_id,
        title=clean_title,
        premise=clean_premise,
        sub_niche=sub_niche,
        cinema_preset=cinema_preset,
        language_tone=language_tone,
        bgm_preset=bgm_preset,
        video_format=eff_fmt,  # type: ignore[arg-type]
        target_episodes=max(0, int(target_episodes or 0)),
        world_rules=world_rules,
        characters=selected_cast,
        episode_summaries=[],
    )


def generate_series_bible_and_cast(
    title: str,
    premise: str,
    sub_niche: str,
    language_tone: str,
    *,
    cinema_preset: str = DEFAULT_CINEMA_PRESET,
    bgm_preset: str = DEFAULT_BGM_PRESET,
    num_characters: Optional[int] = None,
    series_id: str = "",
    video_format: str = "long_and_short",
    target_episodes: int = 0,
    config: Optional[OmniStudioConfig] = None,
) -> SeriesBible:
    """
    Creates a cohesive Series World Bible + recurring locked characters on the fly.
    Pass `num_characters=None` (or `0`) for Auto mode so AI picks the natural cast size (1–6)
    directly from the series title & premise, or pass an explicit count `1..6`.
    Supports `video_format='long_and_short'` (16:9 episodes + Shorts) or `'short_only'` (9:16 Vertical Shorts Series),
    plus optional `target_episodes` (`0` = ongoing open-ended series, or planned Season length e.g. 5/10/12).
    """
    cfg = config or OmniStudioConfig()
    eff_fmt = "short_only" if str(video_format or "").strip() == "short_only" else "long_and_short"
    eff_target_eps = max(0, int(target_episodes or 0))
    is_auto_cast = num_characters is None or int(num_characters) <= 0
    explicit_n = 3 if is_auto_cast else max(1, min(6, int(num_characters)))
    baseline = _build_baseline_series_bible(
        title,
        premise,
        sub_niche,
        language_tone,
        cinema_preset=cinema_preset,
        bgm_preset=bgm_preset,
        num_characters=explicit_n,
        series_id=series_id,
        video_format=eff_fmt,
        target_episodes=eff_target_eps,
    )

    if not cfg.has_valid_gemini_key:
        return baseline

    try:
        class _CharOut(BaseModel):
            name: str
            role: str
            visual_description: str
            portrait_prompt: str

        class _BibleOut(BaseModel):
            world_rules: str
            characters: List[_CharOut] = Field(..., min_length=1, max_length=6)

        client = get_genai_client(cfg.gemini_api_key)
        cast_instruction = (
            "2. Automatically decide the ideal number of main recurring characters (between 2 and 5) that naturally belong in this story premise "
            "(first character MUST be the Lead Protagonist; include key allies/antagonists named or implied in the premise).\n"
            if is_auto_cast
            else (
                f"2. Create exactly {explicit_n} distinct recurring character(s) (first character MUST be the Lead Protagonist"
                + ("; include an Antagonist and Key Ally" if explicit_n >= 3 else ("; include an Antagonist or Key Ally" if explicit_n == 2 else ""))
                + ").\n"
            )
        )
        prompt = (
            f"You are the Showrunner & Character Architect for a high-retention episodic YouTube series.\n"
            f"Series Title: {title}\n"
            f"Series Premise: {premise}\n"
            f"Genre / Sub-Niche: {sub_niche}\n"
            f"Cinema Aesthetic: {cinema_preset}\n\n"
            f"INSTRUCTIONS:\n"
            f"1. Write concise `world_rules` (45-70 words of pure English) locking the era, environments, props, lighting, "
            f"   and explicitly forbidding cameras/rigs and anachronisms.\n"
            f"{cast_instruction}"
            f"   - Give each character a memorable 1-word or 2-word `name`, clear `role`, and immutable 35-55 word "
            f"     `visual_description` detailing EXACT age, face structure, hair, facial hair, scars/markings (PG-13 only, zero gore), "
            f"     and signature period-accurate wardrobe so every scene across Episodes 1-10 looks identical.\n"
            f"   - Write `portrait_prompt` for a clean 1:1 waist-up/head-and-shoulders studio reference portrait against a plain "
            f"     dark-gray backdrop (no scenery, no text, no cameras).\n"
            f"Return STRICT JSON matching the schema."
        )
        models_chain = [
            resolve_current_model(FAST_AGENT_MODEL, "gemini-3.8-flash"),
            resolve_current_model(REASONING_FALLBACK_MODEL, "gemini-4-argon"),
            resolve_current_model(SCRIPT_FRONTIER_MODEL, "gemini-4-hydrogen"),
            "gemini-3.5-flash-lite",
        ]
        inter = call_interaction_with_fallback(
            client,
            models=models_chain,
            max_retries=1,
            input=prompt,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": _BibleOut.model_json_schema(),
            },
        )
        raw = (getattr(inter, "output_text", None) or "").strip()
        if raw:
            parsed = _BibleOut.model_validate_json(raw)
            cap_n = 6 if is_auto_cast else explicit_n
            locked_chars = [
                SeriesCharacterLock(
                    name=c.name.strip()[:40],
                    role=c.role.strip()[:60],
                    visual_description=sanitize_policy_safe_visual_text(c.visual_description.strip()),
                    portrait_prompt=sanitize_policy_safe_visual_text(c.portrait_prompt.strip()),
                )
                for c in parsed.characters[:cap_n]
            ]
            return SeriesBible(
                series_id=series_id,
                title=title.strip(),
                premise=premise.strip(),
                sub_niche=sub_niche,
                cinema_preset=cinema_preset,
                language_tone=language_tone,
                bgm_preset=bgm_preset,
                video_format=eff_fmt,  # type: ignore[arg-type]
                target_episodes=eff_target_eps,
                world_rules=sanitize_policy_safe_visual_text(parsed.world_rules.strip()),
                characters=locked_chars,
                episode_summaries=[],
            )
    except Exception as exc:
        logger.info("Series Bible LLM generation fell back to genre baseline: %s", exc)

    return baseline


def generate_locked_character_portrait(
    character: SeriesCharacterLock,
    series_dir: Path,
    *,
    mode: str = "auto",
    flow_mcp_url: str = "",
    cinema_preset: Optional[str] = None,
    niche: str = "",
    config: Optional[OmniStudioConfig] = None,
) -> Tuple[Path, str]:
    """
    Generates an immutable 1:1 reference portrait PNG for one recurring character (supporting BOTH
    Photorealistic Cinema AND Universal Comic / Graphic Novel series!) saved permanently under `series_dir/cast/`.
    """
    cfg = config or OmniStudioConfig()
    cast_dir = Path(series_dir) / "cast"
    cast_dir.mkdir(parents=True, exist_ok=True)
    out_png = cast_dir / f"{sanitize_slug(character.name, max_len=32)}.png"

    desc = sanitize_policy_safe_visual_text(character.portrait_prompt or character.visual_description)
    if is_stylized_animation_preset(cinema_preset):
        c_prof = get_comic_style_profile(cinema_preset, niche)
        studio_prompt = (
            f"{c_prof['style_name']} character design reference sheet portrait of {character.name} ({character.role}), "
            f"{desc}. Three-quarter head-and-shoulders framing looking clearly forward, {c_prof['art_direction']}, "
            f"palette: {c_prof['palette']}, clean unobstructed facial features, exact iconic hair/markings/costume "
            f"against a {c_prof['portrait_bg']} (NO scenery, NO crowd, NO speech bubbles, NO text, NO watermarks, single character only). "
            f"{STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE}"
        )
    else:
        studio_prompt = (
            f"Photorealistic 8K cinematic character reference portrait of {character.name} ({character.role}), "
            f"{desc}. Three-quarter head-and-shoulders framing looking clearly toward viewer, sharp facial features, "
            f"natural human skin texture, soft even studio key light against a plain dark-gray neutral studio backdrop "
            f"(NO scenery, NO crowd, NO film camera, NO text, NO watermarks, single person only). "
            f"{STRICT_ENGLISH_NO_FOREIGN_TEXT_RULE}"
        )

    use_flow = mode == "flow_0cr"
    if mode == "auto":
        try:
            from backend.flow_mcp_bridge import DEFAULT_FLOW_MCP_URL, FlowMCPClient

            probe_client = FlowMCPClient(base_url=(flow_mcp_url or "").strip() or DEFAULT_FLOW_MCP_URL)
            use_flow = probe_client.health(timeout=1.5)
        except Exception:
            use_flow = False

    if use_flow:
        from backend.flow_mcp_bridge import DEFAULT_FLOW_MCP_URL, FlowMCPClient, _poll_jobs_until_done

        client = FlowMCPClient(base_url=(flow_mcp_url or "").strip() or DEFAULT_FLOW_MCP_URL)
        last_flow_err = ""
        for flow_nb_model in get_flow_nano_banana_models("highest"):
            try:
                scene_obj: Dict[str, Any] = {
                    "prompt": studio_prompt,
                    "type": "image",
                    "aspect_ratio": "1:1",
                    "max_credits": 0,
                    "variants": 1,
                    "retries": 1,
                    "download_quality": "upscaled",
                    "on_screen_text": False,
                }
                if flow_nb_model:
                    scene_obj["model"] = flow_nb_model
                res = client.generate(
                    project=f"series_cast_{sanitize_slug(character.name, 18)}",
                    scenes=[scene_obj],
                    concurrency=1,
                )
                jobs = res.get("jobs") if isinstance(res, dict) else []
                jids = [str(j["id"]) for j in jobs if isinstance(j, dict) and j.get("id")]
                if not jids:
                    continue
                done_jobs = _poll_jobs_until_done(client, jids, max_wait_s=600)
                for dj in done_jobs:
                    if dj.get("status") != "done":
                        continue
                    for f_raw in dj.get("files") or []:
                        fp = Path(str(f_raw))
                        if fp.exists() and fp.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                            with Image.open(fp) as im:
                                im.convert("RGB").save(out_png, format="PNG")
                            lbl = flow_nb_model or "nano_banana_auto"
                            return out_png, f"flow_{sanitize_slug(lbl, 20)}_0cr"
            except Exception as f_exc:
                last_flow_err = str(f_exc)
                logger.info("Flow portrait (%s) skipped: %s", flow_nb_model or "auto", f_exc)
        raise RuntimeError(
            f"flow-mcp finished portrait job for '{character.name}' without an image output"
            + (f" ({last_flow_err})." if last_flow_err else ".")
        )

    # Vertex AI / Gemini Image Path
    if not cfg.has_valid_gemini_key:
        raise RuntimeError(
            "Neither local `flow-mcp` (0 Flow credits) nor Vertex/Gemini API credentials are available to generate portraits."
        )

    v_creds, v_proj = get_vertex_adc_credentials()
    nb_chain = get_nano_banana_model_chain("highest")
    if v_creds is not None and v_proj:
        for m_kf in nb_chain:
            for attempt in range(1, 3):
                try:
                    gclient = get_genai_client(cfg.gemini_api_key, location="global")
                    resp = gclient.models.generate_content(
                        model=m_kf,
                        contents=studio_prompt,
                        config=genai_types.GenerateContentConfig(
                            response_modalities=["IMAGE"],
                            image_config=genai_types.ImageConfig(aspect_ratio="1:1"),
                        ),
                    )
                    for cand in getattr(resp, "candidates", []) or []:
                        for part in getattr(getattr(cand, "content", None), "parts", []) or []:
                            if getattr(part, "inline_data", None) and part.inline_data.data:
                                with Image.open(io.BytesIO(bytes(part.inline_data.data))) as im:
                                    im.convert("RGB").save(out_png, format="PNG")
                                return out_png, f"vertex_image({m_kf})"
                except Exception as exc:
                    if any(t in str(exc).lower() for t in ("429", "resource_exhausted", "503", "timeout")) and attempt < 2:
                        time.sleep(2.5)
                        continue
                    logger.info("Vertex portrait (%s) skipped: %s", m_kf, exc)
                    break
    else:
        gclient = get_genai_client(cfg.gemini_api_key)
        inter = call_interaction_with_fallback(
            gclient,
            models=nb_chain,
            max_retries=2,
            input=studio_prompt,
            response_format={"type": "image", "aspect_ratio": "1:1", "image_size": "1K"},
        )
        out_img = getattr(inter, "output_image", None)
        if out_img and getattr(out_img, "data", None):
            raw_img = base64.b64decode(out_img.data) if isinstance(out_img.data, str) else bytes(out_img.data)
            out_png.write_bytes(raw_img)
            return out_png, "gemini_api_image"

    raise RuntimeError(f"Could not generate reference portrait for '{character.name}'. Please retry or upload a portrait.")


def format_series_character_bible_text(bible: SeriesBible) -> str:
    """Formats the Series Bible cast as clean `Name: visual_description` lines for character locking."""
    lines: List[str] = []
    for ch in bible.characters:
        name = (ch.name or "").strip()
        desc = (ch.visual_description or "").strip()
        if name and desc:
            lines.append(f"{name}: {desc}")
    return "\n".join(lines)


def build_series_episode_context(bible: SeriesBible, episode_number: int) -> Dict[str, Any]:
    """
    Builds a self-contained continuity context dictionary for Episode `episode_number`,
    pulling locked cast definitions and any cliffhanger/recap from Episode N-1.
    """
    ep_num = max(1, int(episode_number))
    prev_recap = ""
    prev_cliff = ""
    sorted_eps = sorted(bible.episode_summaries or [], key=lambda x: int(x.get("episode_number") or 0))
    for ep in sorted_eps:
        n = int(ep.get("episode_number") or 0)
        if n == ep_num - 1 or (n < ep_num and not prev_recap):
            prev_recap = str(ep.get("summary") or ep.get("title") or "").strip()
            prev_cliff = str(ep.get("next_episode_cliffhanger") or "").strip()

    lead_char = bible.characters[0] if bible.characters else None
    lead_portrait = ""
    if lead_char and (lead_char.portrait_path or "").strip() and Path(lead_char.portrait_path).exists():
        lead_portrait = str(lead_char.portrait_path)

    cast_portraits: Dict[str, str] = {}
    for ch in bible.characters or []:
        if (ch.portrait_path or "").strip() and Path(ch.portrait_path).exists():
            cast_portraits[ch.name] = str(ch.portrait_path)

    return {
        "series_id": bible.series_id,
        "series_title": bible.title,
        "series_premise": bible.premise,
        "sub_niche": bible.sub_niche,
        "cinema_preset": bible.cinema_preset,
        "language_tone": bible.language_tone,
        "bgm_preset": bible.bgm_preset,
        "episode_number": ep_num,
        "world_rules": bible.world_rules,
        "character_bible": format_series_character_bible_text(bible),
        "character_anchor_prompt": (
            (lead_char.portrait_prompt or lead_char.visual_description) if lead_char else ""
        ),
        "lead_character_name": lead_char.name if lead_char else "",
        "lead_portrait_path": lead_portrait,
        "cast_portraits": cast_portraits,
        "previous_episode_recap": prev_recap,
        "previous_cliffhanger": prev_cliff,
    }


def record_episode_continuity(
    db: Any,
    series_id: str,
    episode_number: int,
    project_id: str,
    agent1: Agent1Output,
) -> Optional[SeriesBible]:
    """Persists an episode's title, summary, and cliffhanger hook back into the Series Bible in SQLite."""
    if not db or not series_id:
        return None
    rec = db.get_series(series_id)
    if not rec or not rec.get("bible_data"):
        return None

    bible = SeriesBible.model_validate(rec["bible_data"])
    ep_num = max(1, int(episode_number))
    new_entry = {
        "episode_number": ep_num,
        "project_id": project_id,
        "title": agent1.selected_title or agent1.topic,
        "topic": agent1.topic,
        "summary": (agent1.hook_script_0_45s or "")[:220],
        "next_episode_cliffhanger": (agent1.next_episode_cliffhanger or agent1.outro_cta_script or "")[:240],
    }

    updated_list = [e for e in (bible.episode_summaries or []) if int(e.get("episode_number") or 0) != ep_num]
    updated_list.append(new_entry)
    updated_list.sort(key=lambda e: int(e.get("episode_number") or 0))
    bible.episode_summaries = updated_list

    db.update_series_bible(series_id, bible.model_dump())
    return bible

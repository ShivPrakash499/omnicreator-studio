from __future__ import annotations

import io
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from backend.channel_blueprints import FLAGSHIP_CHANNEL_BLUEPRINTS
from backend.config import (
    BGM_SCORE_PRESETS,
    OmniStudioConfig,
    get_language_voice_profile,
)
from backend.flow_mcp_bridge import build_flow_mcp_thumbnail_payloads
from backend.schemas import Agent1Output, SceneClipSpec
from backend.threejs_video_engine import _build_scenic_backdrop_prompt
from render_engine.audio_mixer import (
    GEMINI_CHARACTER_VOICE_ROSTER,
    _compose_topic_lyria_prompt,
    _strip_ssml_for_plain_tts,
    _synthesize_hollywood_script_synced_score,
)
from render_engine.subtitle_engine import (
    _clean_spoken_text,
    extract_multi_speaker_word_timestamps,
    write_active_highlight_ass_file,
)
from render_engine.thumbnail_studio import generate_high_ctr_thumbnail

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_sample_agent1(
    *,
    topic: str = "How Stripe Processes 10,000 Payments Per Second",
    niche: str = "System Design, Coding & AI Mechanics",
) -> Agent1Output:
    return Agent1Output(
        topic=topic,
        niche=niche,
        language_tone="English (US)",
        title_options=[
            f"{topic} (Explained Visually)",
            f"Inside Stripe's 10,000 Payments/Sec Architecture",
            f"How Global Payment Systems Never Double-Charge You",
        ],
        selected_title=f"{topic} (Explained Visually)",
        seo_description="Deep dive into distributed payment systems.",
        tags=[f"tag{i}" for i in range(1, 22)],
        storyboard_beats=[
            {
                "beat_id": 1,
                "phase": "Visual_Hook_0_45s",
                "beat_title": "Payment Gateway",
                "start_sec": 0,
                "duration_sec": 30,
                "visual_direction": "Glowing global payment gateway routing server nodes",
                "narrative_summary": "Every second, thousands of card charges cross the globe.",
            },
            {
                "beat_id": 2,
                "phase": "Core_Act",
                "beat_title": "Idempotency Keys",
                "start_sec": 30,
                "duration_sec": 90,
                "visual_direction": "Distributed Redis cache deduplicating payment retries",
                "narrative_summary": "Idempotency keys prevent double charging during network retries.",
            },
            {
                "beat_id": 3,
                "phase": "Outro_CTA",
                "beat_title": "System Summary",
                "start_sec": 120,
                "duration_sec": 30,
                "visual_direction": "Full global settlement flow diagram",
                "narrative_summary": "Clean architecture keeps financial systems resilient.",
            },
        ],
        hook_script_0_45s="Every single second, thousands of card charges cross the globe.",
        climax_misconception_aha="Most people think payments hit one database — they actually use idempotent distributed ledgers.",
        outro_cta_script="Subscribe to CoreArc Systems for more visual engineering breakdowns.",
        thumbnail_hook_headline="10,000 PAY/SEC",
        thumbnail_badge_label="SYSTEM DESIGN",
        thumbnail_graphic_concept="Glowing global payment gateway routing server nodes",
        character_bible="",
        character_anchor_prompt="",
    )


class TestAVQualityUpgrades(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1. Zero speaker names before dialogue on videos or spoken audio
    # ------------------------------------------------------------------
    def test_subtitle_engine_strips_speaker_names_and_uses_transparent_bg(self) -> None:
        self.assertEqual(_clean_spoken_text("Sutradhar: The battle begins now."), "The battle begins now.")
        self.assertEqual(_clean_spoken_text("Hanuman: Jai Shri Ram!"), "Jai Shri Ram!")
        self.assertEqual(_clean_spoken_text("सूत्रधार: कुरुक्षेत्र का महायुद्ध आरंभ हुआ।"), "कुरुक्षेत्र का महायुद्ध आरंभ हुआ।")
        self.assertEqual(_clean_spoken_text("अर्जुन: हे माधव, मेरा रथ मध्य में ले चलिए।"), "हे माधव, मेरा रथ मध्य में ले चलिए।")
        # Numeric ratios/times must NOT be stripped!
        self.assertEqual(_clean_spoken_text("3:1 reward ratio at 10:30 AM"), "3:1 reward ratio at 10:30 AM")

        self.assertEqual(_strip_ssml_for_plain_tts("Sutradhar: Welcome warriors!"), "Welcome warriors!")
        self.assertEqual(_strip_ssml_for_plain_tts("हनुमान: जय श्री राम!"), "जय श्री राम!")

        with tempfile.TemporaryDirectory() as td:
            ass_path = Path(td) / "captions.ass"
            tw = extract_multi_speaker_word_timestamps(
                [
                    {"speaker": "Sutradhar", "text": "Sutradhar: The sacred mace battle begins.", "start_sec": 0.0, "end_sec": 2.0},
                    {"speaker": "Bheem", "text": "Bheem: Duryodhana, face your destiny!", "start_sec": 2.0, "end_sec": 4.0},
                    {"speaker": "हनुमान", "text": "हनुमान: अब लंका में धर्म की विजय होगी।", "start_sec": 4.0, "end_sec": 7.0},
                ],
                scene_start_offset_sec=0.0,
                scene_id=1,
            )
            write_active_highlight_ass_file(tw, ass_path, aspect_ratio="16:9")
            content = ass_path.read_text(encoding="utf-8")

            # ZERO speaker badge styles or inline speaker prefixes anywhere in the ASS file
            self.assertNotIn("SpeakerBadge", content)
            for forbidden in ("Sutradhar", "Bheem:", "Hanuman", "Arjun:", "सूत्रधार", "हनुमान", "अर्जुन"):
                self.assertNotIn(forbidden, content)

            # Transparent subtitle background (BorderStyle=1 + BackColour=&H00000000)
            self.assertIn("&H00000000", content)
            self.assertIn(",1,4.5,2.5,", content)

    # ------------------------------------------------------------------
    # 2. Deep, heavy, warm baritone male narrators & characters
    # ------------------------------------------------------------------
    def test_male_voices_are_deep_baritone_and_de_robotized(self) -> None:
        for role in ("narrator", "hero", "villain", "mentor", "elder"):
            spec = GEMINI_CHARACTER_VOICE_ROSTER[role]
            pitch = str(spec["edge_pitch"])
            self.assertTrue(pitch.startswith("-"), f"Male role '{role}' should have deep negative pitch, got {pitch}")
            m = re.match(r"^-(\d+)Hz$", pitch)
            self.assertIsNotNone(m, f"Unexpected pitch format for {role}: {pitch}")
            self.assertGreaterEqual(int(m.group(1)), 6, f"Male role '{role}' pitch should be <= -6Hz, got {pitch}")
            eq = str(spec["eq_af"])
            self.assertRegex(
                eq,
                r"equalizer=f=2[789]\d\d:[^,]*:g=-",
                f"Male role '{role}' should attenuate robotic ~2.8-2.9kHz nasal harshness: {eq}",
            )

        hi_prof = get_language_voice_profile("hi")
        self.assertIn(hi_prof["gemini_voice"], ("Algenib", "Charon", "Orus"))
        self.assertTrue(str(hi_prof["edge_pitch"]).startswith("-"))

        en_prof = get_language_voice_profile("en")
        self.assertIn(en_prof["gemini_voice"], ("Charon", "Algenib", "Orus"))
        self.assertIn("Christopher", en_prof["edge_voice"])

        # US channel blueprints should not use thin GuyNeural +4% anymore
        bp_by_key = {str(bp.get("blueprint_key") or ""): bp for bp in FLAGSHIP_CHANNEL_BLUEPRINTS}
        for key in ("core_arc", "trading_titans", "topperlab", "historic"):
            bp = bp_by_key[key]
            self.assertNotIn("GuyNeural", bp["default_voice_id"])
            self.assertFalse(str(bp["default_voice_rate"]).startswith("+"))

    # ------------------------------------------------------------------
    # 3. Bright, pleasant major-key BGM for US channels
    # ------------------------------------------------------------------
    def test_us_channel_bgm_presets_and_lyria_prompts_are_bright_and_pleasant(self) -> None:
        us_keys = [
            "💻 Crisp Tech & System Design Lo-Fi Pulse (ByteByteGo / Fireship Style)",
            "🔬 Curious Science & Piano Wonder (3Blue1Brown / Veritasium Style)",
            "🗺️ Geopolitics & Business Essay (Wendover / PolyMatter Editorial Pulse)",
            "💼 Executive Finance & Documentary (Sleek Piano, Strings & Modern Pulse)",
        ]
        for preset_name in us_keys:
            desc = BGM_SCORE_PRESETS[preset_name].lower()
            self.assertTrue(
                any(w in desc for w in ("bright", "uplifting", "major", "pleasant", "sunny", "cheerful", "warm")),
                f"Preset '{preset_name}' should sound bright & pleasant: {desc}",
            )
            for gloomy in ("dark-mode", "minor key", "taut", "depressing", "somber", "melancholic"):
                self.assertNotIn(gloomy, desc, f"Preset '{preset_name}' still contains gloomy term '{gloomy}'")

        # Verify bright major-key US guidance in Lyria prompt composer & procedural synth
        src_audio = (REPO_ROOT / "render_engine" / "audio_mixer.py").read_text(encoding="utf-8")
        self.assertIn("BRIGHT, UPLIFTING, PLEASANT MAJOR KEY", src_audio)
        self.assertIn("v5_bright_us_bgm", src_audio)

        # Fallback prompt (offline, no key) should use bright major-key preset wording
        tech_key = us_keys[0]
        offline_cfg = OmniStudioConfig(gemini_api_key="")
        lyria_prompt = _compose_topic_lyria_prompt(
            topic="How Stripe Processes 10,000 Payments/Second",
            niche="System Design, Coding & AI Mechanics",
            bgm_style_reference=BGM_SCORE_PRESETS[tech_key],
            config=offline_cfg,
        ).lower()
        self.assertIn("bright", lyria_prompt)
        self.assertIn("major", lyria_prompt)

        with tempfile.TemporaryDirectory() as td:
            wav_out = Path(td) / "us_bright_test.wav"
            _synthesize_hollywood_script_synced_score(
                wav_out,
                duration_sec=5.0,
                topic="How Kubernetes Schedules Pods",
                niche="System Design, Coding & AI Mechanics",
                bgm_preset=tech_key,
                bgm_style_reference=BGM_SCORE_PRESETS[tech_key],
            )
            self.assertTrue(wav_out.exists() and wav_out.stat().st_size > 10000)

    # ------------------------------------------------------------------
    # 4. Zero dark text boxes & valid motion_canvas_studio.mjs syntax
    # ------------------------------------------------------------------
    def test_motion_canvas_js_syntax_borderless_themes_and_corearc_backdrop(self) -> None:
        mjs_path = REPO_ROOT / "threejs_studio" / "lib" / "motion_canvas_studio.mjs"
        chk = subprocess.run(["node", "--check", str(mjs_path)], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, f"motion_canvas_studio.mjs syntax error:\n{chk.stderr}")

        src = mjs_path.read_text(encoding="utf-8")
        # All 4 US themes must have transparent cardBg (no dark boxes!)
        self.assertEqual(src.count("cardBg: 'rgba(0, 0, 0, 0)'"), 4)
        # drawChannelBackdrop must NOT skip backdropImg for light themes / CoreArc
        self.assertNotIn("if (backdropImg && !th.isLight)", src)
        # drawNaturalText must be exported in createMotionHelpers for Frontier/AI JS
        self.assertIn("export function drawNaturalText(", src)
        self.assertIn("drawNaturalText,\n    drawStudioBackdrop,", src)

    # ------------------------------------------------------------------
    # 5. CoreArc Flow 2K backdrop prompt & Thumbnail <-> Video continuity
    # ------------------------------------------------------------------
    def test_corearc_scenic_backdrop_and_thumbnail_video_reference_continuity(self) -> None:
        a1 = _make_sample_agent1()
        sc = SceneClipSpec(
            scene_index=1,
            beat_phase="hook",
            chapter_label="Payment Gateway",
            duration_sec=6.0,
            voiceover_text="Stripe routes ten thousand card requests per second.",
            visual_prompt_veo_omni="Luminous fiber-optic cloud data center routing encrypted payment packets",
            on_screen_callout="10,000 PAY/SEC",
            camera_and_lighting_cue="Slow dolly forward",
            sfx_and_bgm_cue="Clean pulse",
        )
        bd_prompt = _build_scenic_backdrop_prompt(sc, a1, {"channel_visual_theme": "bytebytego_tech"})
        self.assertIn("cloud data center", bd_prompt.lower())
        self.assertIn("stripe", bd_prompt.lower())

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # Create a real non-trivial PNG simulating Scene 1's Flow 2K backdrop
            ref_png = td_p / "scene_001_backdrop.png"
            img = Image.new("RGB", (640, 360), (14, 48, 92))
            img.save(ref_png, format="PNG")
            # Ensure >4KB file size
            if ref_png.stat().st_size <= 4096:
                buf = io.BytesIO()
                Image.effect_noise((640, 360), 80).convert("RGB").save(buf, format="PNG")
                ref_png.write_bytes(buf.getvalue())

            captured: dict = {}

            def _fake_ai_gen(**kwargs):
                captured.update(kwargs)
                out_buf = io.BytesIO()
                Image.new("RGB", (1280, 720), (18, 60, 110)).save(out_buf, format="PNG")
                return out_buf.getvalue(), "mock_flow_2k"

            out_thumb = td_p / "thumb_16x9.png"
            cfg = OmniStudioConfig()
            with mock.patch("render_engine.thumbnail_studio._call_ai_image_generation", side_effect=_fake_ai_gen):
                p_out, eng = generate_high_ctr_thumbnail(
                    out_thumb,
                    topic=a1.topic,
                    niche=a1.niche,
                    headline=a1.thumbnail_hook_headline,
                    badge_label=a1.thumbnail_badge_label,
                    graphic_concept=a1.thumbnail_graphic_concept,
                    config=cfg,
                    use_ai_image_api=True,
                    video_reference_image_path=ref_png,
                    prefer_flow_local=True,
                    aspect_ratio="16:9",
                )
            self.assertTrue(p_out.exists())
            self.assertIn("mock_flow_2k", eng)
            self.assertEqual(captured.get("reference_paths"), [ref_png])
            self.assertIn("VISUAL CONTINUITY WITH THE ACTUAL VIDEO", captured.get("prompt", ""))

            # Flow MCP thumbnail payloads also include the real video reference image!
            flow_payloads = build_flow_mcp_thumbnail_payloads(
                agent1=a1,
                video_reference_image_path=ref_png,
                scene_visual_hint=sc.visual_prompt_veo_omni,
            )
            self.assertEqual(len(flow_payloads), 2)
            for pl in flow_payloads:
                self.assertIn(str(ref_png.resolve()), pl.get("reference_images", []))
                self.assertIn("exact visual world", pl.get("prompt", "").lower())

    def test_series_hub_auto_cast_and_pending_selection_handoff(self) -> None:
        from backend.series_engine import generate_series_bible_and_cast

        offline_cfg = OmniStudioConfig(gemini_api_key="")
        b_auto = generate_series_bible_and_cast(
            "Vrindavan Tales: Adventures of Bal Krishna",
            "Playful 3D CGI series about Bal Krishna and friends.",
            "Religious & Devotional",
            "Hindi (Expressive Storytelling)",
            num_characters=None,
            config=offline_cfg,
        )
        self.assertGreaterEqual(len(b_auto.characters), 1)
        b_solo = generate_series_bible_and_cast(
            "Solo Explorer",
            "A lone explorer navigating ancient ruins.",
            "History & Mysteries",
            "English (US)",
            num_characters=1,
            config=offline_cfg,
        )
        self.assertEqual(len(b_solo.characters), 1)

        app_src = (REPO_ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn('st.session_state["_pending_series_select_id"] = new_sid', app_src)
        self.assertIn('pending_pick = str(st.session_state.pop("_pending_series_select_id", "") or "").strip()', app_src)
        self.assertIn("format_func=lambda sid: series_labels.get(sid, sid)", app_src)


if __name__ == "__main__":
    unittest.main()

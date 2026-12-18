"""Unit tests for Reference-Channel Visual Themes, Syntax Guard & Expressive Paused Narration."""

from __future__ import annotations

import unittest

from backend.agent2_scene_scripter import _channel_narration_craft_guide
from backend.schemas import Agent1Output, StoryboardBeat
from backend.threejs_video_engine import (
    _validate_canvas_js_syntax,
    infer_channel_visual_theme,
)
from render_engine.audio_mixer import (
    _parse_pause_segments,
    _prepare_gemini_expressive_transcript,
)


def _mk_agent1(niche: str, topic: str, lang: str) -> Agent1Output:
    return Agent1Output(
        topic=topic,
        niche=niche,
        language_tone=lang,
        target_duration_minutes=6.0,
        selected_title=topic,
        title_options=[topic, f"{topic} 2", f"{topic} 3"],
        seo_description="Description",
        tags=[f"tag{i}" for i in range(20)],
        thumbnail_headline="TEST",
        thumbnail_badge="TEST",
        thumbnail_visual_concept="Test visual",
        bgm_style_reference="Test score",
        hook_script_0_45s="Hook script.",
        climax_misconception_aha="Aha script.",
        outro_cta_script="Subscribe.",
        storyboard_beats=[
            StoryboardBeat(
                beat_id=i,
                phase="Core_Act",
                beat_title=f"Beat {i}",
                start_sec=float((i - 1) * 10),
                duration_sec=10.0,
                narrative_summary="Summary",
                visual_direction="Visual",
                retention_device="Hook",
            )
            for i in range(1, 4)
        ],
    )


class TestReferenceStyleAndVoice(unittest.TestCase):
    def test_infer_channel_visual_theme_maps_all_four_flagships(self) -> None:
        a_tech = _mk_agent1(
            "AI & Future Tech",
            "How Stripe Processes 10,000 Payments Per Second",
            "English (US Tech · Fireship / ByteByteGo Style)",
        )
        a_fin = _mk_agent1(
            "Personal Finance & Investing",
            "Roth IRA vs 401(k) — Visual Tax Breakdown",
            "English (US Finance · Plain Bagel / Money & Macro Style)",
        )
        a_sci = _mk_agent1(
            "Science & Space",
            "How Electricity Actually Travels",
            "English (US STEM · 3Blue1Brown / Veritasium Style)",
        )
        a_geo = _mk_agent1(
            "History & Geopolitics",
            "Why US High-Speed Rail Costs 10x More",
            "English (US Documentary · Wendover / PolyMatter Style)",
        )
        self.assertEqual(infer_channel_visual_theme(a_tech), "bytebytego_tech")
        self.assertEqual(infer_channel_visual_theme(a_fin), "plain_bagel_finance")
        self.assertEqual(infer_channel_visual_theme(a_sci), "blue3brown_science")
        self.assertEqual(infer_channel_visual_theme(a_geo), "wendover_geo")

    def test_validate_canvas_js_syntax_detects_valid_and_broken_js(self) -> None:
        good = "const x = 1; return function(ctx, W, H, t, u) { ctx.fillRect(0, 0, W, H); };"
        bad = "const x = 1; return function(ctx, W, H, t, u { ctx.fillRect(0, 0, W, H); };"
        ok_good, err_good = _validate_canvas_js_syntax(good)
        ok_bad, err_bad = _validate_canvas_js_syntax(bad)
        self.assertTrue(ok_good, msg=f"Unexpected error: {err_good}")
        self.assertFalse(ok_bad)
        self.assertTrue(len(err_bad) > 0)

    def test_prepare_gemini_expressive_transcript_preserves_pauses_and_strips_stage_directions(self) -> None:
        vo = "One, Idempotency Keys. A naive retry charges twice. Stripe checks Redis first."
        ssml = (
            "[Calm senior engineer] One, Idempotency Keys. <break time=\"0.45s\"/> "
            "A naive retry charges twice. <break time=\"0.7s\"/> "
            "Stripe checks Redis first. <break time=\"1.0s\"/>"
        )
        out = _prepare_gemini_expressive_transcript(vo, ssml)
        self.assertNotIn("[Calm", out)
        self.assertNotIn("<break", out)
        self.assertIn("<short pause>", out)
        self.assertIn("<pause>", out)
        self.assertFalse(out.endswith("<long pause>"))

    def test_prepare_gemini_expressive_transcript_auto_inserts_breath_pause_on_untagged_text(self) -> None:
        vo = "One, Idempotency Keys. Stripe attaches a unique UUID key to every request."
        out = _prepare_gemini_expressive_transcript(vo, "")
        self.assertIn("<short pause>", out)

    def test_parse_pause_segments_honors_breaks_and_caps_segment_count(self) -> None:
        vo = "A. B. C. D. E. F."
        ssml = (
            'A. <break time="0.45s"/> B. <break time="0.2s"/> C. <break time="0.8s"/> '
            'D. <break time="0.2s"/> E. <break time="0.3s"/> F.'
        )
        segs = _parse_pause_segments(vo, ssml, max_segments=4)
        self.assertLessEqual(len(segs), 4)
        self.assertGreaterEqual(len(segs), 2)
        self.assertEqual(segs[-1][1], 0.0)
        self.assertTrue(any(p >= 0.75 for _, p in segs[:-1]))

    def test_channel_narration_craft_guide_covers_all_four_channels(self) -> None:
        g_tech = _channel_narration_craft_guide(_mk_agent1("AI & Future Tech", "How Stripe Works", "English"))
        g_fin = _channel_narration_craft_guide(_mk_agent1("Personal Finance & Investing", "Roth IRA Math", "English"))
        g_sci = _channel_narration_craft_guide(_mk_agent1("Science & Space", "Transistor Physics", "English"))
        g_geo = _channel_narration_craft_guide(_mk_agent1("History & Geopolitics", "Strait of Malacca", "English"))
        self.assertIn("BYTEBYTEGO", g_tech)
        self.assertIn("PLAIN BAGEL", g_fin)
        self.assertIn("3BLUE1BROWN", g_sci)
        self.assertIn("WENDOVER", g_geo)

    def test_select_highlight_windows_supports_up_to_ten_shorts_with_skip_opening(self) -> None:
        from backend.schemas import Agent2Output, SceneClipSpec
        from backend.zero_cost_studio import _select_highlight_windows

        a1 = _mk_agent1("AI & Future Tech", "How Stripe Works", "English")
        scenes = [
            SceneClipSpec(
                scene_index=i,
                beat_phase="Visual_Hook_0_45s" if i == 1 else ("Climax_Aha" if i == 6 else "Core_Act"),
                chapter_label=f"Stage {i} Architecture",
                start_sec=float((i - 1) * 30),
                duration_sec=10.0,
                visual_prompt_veo_omni="Crisp whiteboard system design animation showing server pipeline.",
                voiceover_text=f"Stage {i} processes incoming requests cleanly with atomic locks.",
            )
            for i in range(1, 11)
        ]
        a2 = Agent2Output(
            topic=a1.topic,
            niche=a1.niche,
            language_tone=a1.language_tone,
            total_scenes=len(scenes),
            total_estimated_duration_sec=100.0,
            scenes=scenes,
        )
        wins = _select_highlight_windows(360.0, 8, 30.0, agent2=a2, skip_opening_sec=18.0)
        self.assertEqual(len(wins), 8)
        self.assertTrue(all(w[0] >= 18.0 for w in wins))
        # Must be sorted chronologically
        starts = [w[0] for w in wins]
        self.assertEqual(starts, sorted(starts))

    def test_agent3_output_serializes_extra_shorts(self) -> None:
        from backend.schemas import Agent3Output

        a3 = Agent3Output(
            project_dir="/tmp/proj",
            video_16x9_path="/tmp/proj/final.mp4",
            video_9x16_shorts_path="/tmp/proj/hook.mp4",
            thumbnail_16x9_path="/tmp/proj/thumb.png",
            ass_subtitles_9x16_path="/tmp/proj/s9.ass",
            bgm_stem_path="/tmp/proj/bgm.wav",
            final_duration_sec=180.0,
            shorts_duration_sec=16.0,
            scene_count_rendered=18,
            exact_chapters_text="00:00 - Intro",
            extra_shorts=[
                {"path": "/tmp/proj/openshort_01.mp4", "title": "Short #01 — Key Lock", "start_sec": 24.0, "duration_sec": 35.0},
                {"path": "/tmp/proj/openshort_02.mp4", "title": "Short #02 — Ledger", "start_sec": 90.0, "duration_sec": 35.0},
            ],
        )
        dumped = a3.model_dump()
        self.assertEqual(len(dumped["extra_shorts"]), 2)
        reloaded = Agent3Output.model_validate(dumped)
        self.assertEqual(reloaded.extra_shorts[1]["title"], "Short #02 — Ledger")

    def test_dharmagatha_comic_preset_and_prompt_generation(self) -> None:
        from backend.config import (
            CINEMA_STYLE_PRESETS,
            DHARMAGATHA_COMIC_PRESET,
            build_cinematic_video_prompt,
            is_comic_visual_preset,
            is_dharmagatha_channel,
            parse_characters_from_bible,
        )

        self.assertIn(DHARMAGATHA_COMIC_PRESET, CINEMA_STYLE_PRESETS)
        self.assertTrue(is_comic_visual_preset(DHARMAGATHA_COMIC_PRESET))
        self.assertFalse(is_comic_visual_preset("🎬 Hollywood IMAX Documentary (Default)"))
        self.assertTrue(is_dharmagatha_channel("DharmaGatha (धर्मगाथा)"))
        self.assertFalse(is_dharmagatha_channel("CoreArc Systems"))

        comic_p = build_cinematic_video_prompt(
            "Lord Krishna stands beside Arjuna on the golden chariot at twilight Kurukshetra.",
            niche="Religious & Devotional",
            cinema_preset=DHARMAGATHA_COMIC_PRESET,
        )
        self.assertIn("graphic novel", comic_p.lower())
        self.assertIn("zero speech bubbles", comic_p.lower())

        chars = parse_characters_from_bible(
            "Shri Krishna: serene blue-hued divine charioteer with peacock crown and saffron pitambara",
            cinema_preset=DHARMAGATHA_COMIC_PRESET,
        )
        self.assertEqual(len(chars), 1)
        self.assertIn("graphic novel", chars[0]["portrait_prompt"].lower())


if __name__ == "__main__":
    unittest.main()

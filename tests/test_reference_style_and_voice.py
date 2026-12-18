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


if __name__ == "__main__":
    unittest.main()

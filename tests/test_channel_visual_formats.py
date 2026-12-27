"""Regression tests for approved DharmaGatha lighter palette, progressive blueprint chains, MacroCurve backdrops, and Meridian Brief preservation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.config import (
    CINEMA_STYLE_PRESETS,
    DHARMAGATHA_COMIC_PRESET,
    get_comic_style_profile,
)
from backend.schemas import Agent1Output, SceneClipSpec
from backend.threejs_video_engine import (
    _build_scenic_backdrop_prompt,
    _heuristic_scene_blueprint,
    build_progressive_blueprint_edit_prompt,
    generate_progressive_blueprint_chain,
    group_scenes_for_progressive_chains,
    is_progressive_blueprint_theme,
)


class ChannelVisualFormatTests(unittest.TestCase):
    def test_dharmagatha_lighter_palette_removes_yellow_wash(self) -> None:
        preset = CINEMA_STYLE_PRESETS[DHARMAGATHA_COMIC_PRESET]
        prof = get_comic_style_profile(DHARMAGATHA_COMIC_PRESET, "Religious & Devotional")

        self.assertIn("cerulean", preset["color_grade"].lower())
        self.assertIn("ivory", preset["color_grade"].lower())
        self.assertIn("no heavy yellow", preset["color_grade"].lower())
        self.assertIn("cool-ivory", prof["portrait_bg"].lower())
        self.assertNotIn("parchment", prof["portrait_bg"].lower())

    def test_progressive_blueprint_disabled_for_realistic_2k_flow_backdrops(self) -> None:
        # All 4 US channels now generate literal 2K realistic dark-cinema Flow MCP backdrops
        # rather than flat #1B4F91 schematic blueprint mats.
        self.assertFalse(is_progressive_blueprint_theme("bytebytego_tech"))
        self.assertFalse(is_progressive_blueprint_theme("blue3brown_science"))
        self.assertFalse(is_progressive_blueprint_theme("wendover_geo"))
        self.assertFalse(is_progressive_blueprint_theme("plain_bagel_finance"))

    def test_progressive_chain_grouping_and_iterative_edit_prompts(self) -> None:
        scenes = [
            SceneClipSpec(scene_index=1, chapter_label="Brake Heat", voiceover_text="Spinning wheel", visual_prompt_veo_omni="car brake rotor"),
            SceneClipSpec(scene_index=2, chapter_label="Brake Heat", voiceover_text="Friction heat", visual_prompt_veo_omni="caliper clamping rotor"),
            SceneClipSpec(scene_index=3, chapter_label="Brake Heat", voiceover_text="Vented cooling", visual_prompt_veo_omni="air cooling vents"),
            SceneClipSpec(scene_index=4, chapter_label="Brake Heat", voiceover_text="Next anchor", visual_prompt_veo_omni="brake pads wear"),
        ]
        chains = group_scenes_for_progressive_chains(scenes, max_chain_len=3)
        self.assertEqual([[s.scene_index for s in c] for c in chains], [[1, 2, 3], [4]])

        a1 = Agent1Output.model_construct(topic="How Disc Brakes Work", niche="Science & Space", selected_title="How Disc Brakes Work")
        p0 = build_progressive_blueprint_edit_prompt(scenes[0], a1, step_index=0, ch_theme="blue3brown_science")
        p1 = build_progressive_blueprint_edit_prompt(scenes[1], a1, step_index=1, ch_theme="blue3brown_science")
        p2 = build_progressive_blueprint_edit_prompt(scenes[2], a1, step_index=2, ch_theme="blue3brown_science")
        self.assertIn("#1B4F91", p0)
        self.assertIn("EDIT THIS EXACT IMAGE", p1)
        self.assertIn("orange-red", p1.lower())
        self.assertIn("EDIT THIS EXACT IMAGE", p2)
        self.assertIn("electric-cyan", p2.lower())

        # Verify iterative edit chain passes previous PNG as reference_paths
        fake_png = b"\x89PNG\r\n\x1a\n" + (b"P" * 10000)
        captured_refs: list[list[str]] = []

        def _fake_call(**kwargs):  # noqa: ANN003
            captured_refs.append(list(kwargs.get("reference_paths") or []))
            return fake_png, "mock_nb3"

        with tempfile.TemporaryDirectory() as td:
            with (
                patch("backend.flow_mcp_bridge.probe_flow_mcp", return_value={"reachable": False}),
                patch("render_engine.thumbnail_studio._call_ai_image_generation", side_effect=_fake_call),
            ):
                from backend.config import OmniStudioConfig

                res = generate_progressive_blueprint_chain(
                    chains[0], a1, Path(td), ch_theme="blue3brown_science", config=OmniStudioConfig(gemini_api_key="test-key")
                )
        self.assertEqual(len(res), 3)
        self.assertEqual(captured_refs[0], [])
        self.assertEqual(len(captured_refs[1]), 1)
        self.assertTrue(captured_refs[1][0].endswith("scene_001_backdrop.png"))
        self.assertEqual(len(captured_refs[2]), 1)
        self.assertTrue(captured_refs[2][0].endswith("scene_002_backdrop.png"))

    def test_macrocurve_finance_backdrops_show_money_banks_and_govt_offices(self) -> None:
        a1 = Agent1Output.model_construct(
            topic="How the Fed Sets Interest Rates",
            niche="Finance & Investing",
            language_tone="English (US)",
            selected_title="Fed Rates Explained",
        )
        prompts = []
        for idx in (1, 2, 3, 4):
            sc = SceneClipSpec(scene_index=idx, chapter_label="Rates", voiceover_text="Rates change loans across banks.", visual_prompt_veo_omni="central bank rate decision")
            bp = _heuristic_scene_blueprint(sc, a1, "motion_canvas_2d")
            bp["channel_visual_theme"] = "plain_bagel_finance"
            prompts.append(_build_scenic_backdrop_prompt(sc, a1, bp).lower())
        joined = " ".join(prompts)
        self.assertIn("federal reserve", joined)
        self.assertIn("bank", joined)
        self.assertIn("treasury", joined)
        self.assertIn("dollar banknotes", joined)

    def test_meridian_brief_map_backdrop_untouched(self) -> None:
        a1 = Agent1Output.model_construct(
            topic="Why US High-Speed Rail Costs More",
            niche="History & Geopolitics",
            language_tone="English (US)",
            selected_title="US Rail Costs",
        )
        sc = SceneClipSpec(scene_index=1, chapter_label="Corridor", voiceover_text="Map route across California.", visual_prompt_veo_omni="rail corridor across California")
        bp = _heuristic_scene_blueprint(sc, a1, "motion_canvas_2d")
        bp["channel_visual_theme"] = "wendover_geo"
        p = _build_scenic_backdrop_prompt(sc, a1, bp).lower()
        self.assertIn("wendover", p)
        self.assertNotIn("#1b4f91", p)
        self.assertNotIn("blueprint mat", p)

    def test_high_ctr_thumbnail_split_mode_and_clean_default_overlay(self) -> None:
        from PIL import Image
        from render_engine.thumbnail_studio import _apply_high_ctr_typography_overlay, _split_headline_sides

        self.assertEqual(_split_headline_sides("STATIC → AI ART"), ("STATIC", "AI ART", "→"))
        self.assertEqual(_split_headline_sides("day 1 -> genius"), ("DAY 1", "GENIUS", "→"))
        self.assertEqual(_split_headline_sides("Roth vs 401k"), ("ROTH", "401K", "VS"))
        self.assertIsNone(_split_headline_sides("WHY AI LIES"))

        bg = Image.new("RGB", (1280, 720), (30, 40, 60))
        out_split = _apply_high_ctr_typography_overlay(
            bg, headline="STATIC → AI ART", badge_label="30 PASSES", topic="AI Art", niche="AI & Future Tech", aspect_ratio="16:9"
        )
        self.assertEqual(out_split.size, (1920, 1080))
        # Ensure top-left pink badge fill (220,28,52) is NOT drawn by default
        px_badge_area = out_split.getpixel((110, 82))
        self.assertFalse(px_badge_area[0] > 190 and px_badge_area[1] < 60 and px_badge_area[2] < 80, f"Unexpected pink badge pixel: {px_badge_area}")

        out_vert = _apply_high_ctr_typography_overlay(
            bg, headline="WHY AI LIES", badge_label="3 FIXES", topic="AI Hallucinations", niche="AI & Future Tech", aspect_ratio="9:16"
        )
        self.assertEqual(out_vert.size, (1080, 1920))

    def test_stage2_thumbnails_prefer_vertex_when_gemini_key_present(self) -> None:
        src = Path("backend/agent3_media_composer.py").read_text(encoding="utf-8")
        self.assertIn("thumb_prefer_flow = bool(is_zero_cost_mode and not cfg.has_valid_gemini_key)", src)
        self.assertIn("prefer_flow_local=thumb_prefer_flow", src)


if __name__ == "__main__":
    unittest.main()

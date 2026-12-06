"""Unit & FFmpeg integration tests for Nano Banana highest-tier selection, still FX animation, channel branding & monthly calendar."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

import imageio_ffmpeg
from PIL import Image

from backend.agent3_media_composer import _animate_still_image_cinematic
from backend.channel_calendar import (
    compute_calendar_consistency_stats,
    generate_channel_branding_copy,
    generate_monthly_youtube_schedule,
)
from backend.config import OmniStudioConfig, get_flow_nano_banana_models, get_nano_banana_model_chain
from render_engine.thumbnail_studio import _call_ai_image_generation
from storage.db import OmniDatabase


class StudioUpgradesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.db = OmniDatabase(self.root / "studio_upgrades.db")

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_nano_banana_highest_and_workhorse_chains(self) -> None:
        hi = get_nano_banana_model_chain("highest")
        self.assertGreaterEqual(len(hi), 3)
        self.assertEqual(hi[0], "gemini-3-pro-image")
        self.assertIn("gemini-nano-banana-2.1", hi)
        self.assertIn("gemini-3.1-flash-lite-image", hi)

        wk = get_nano_banana_model_chain("workhorse")
        self.assertEqual(wk[0], "gemini-nano-banana-2.1")

        flow_hi = get_flow_nano_banana_models("highest")
        self.assertEqual(flow_hi, ["Nano Banana Pro", "Nano Banana 2.1"])
        flow_wk = get_flow_nano_banana_models("workhorse")
        self.assertEqual(flow_wk, ["Nano Banana 2.1", "Nano Banana Pro"])

    def test_animate_still_image_cinematic_all_styles_and_moves(self) -> None:
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        src_img = self.root / "nano_banana_still.png"
        Image.new("RGB", (1280, 720), (35, 85, 145)).save(src_img, format="PNG")

        for sc_idx, style in (
            (1, "cinematic_ken_burns_fx"),
            (2, "dramatic_zoom_fx"),
            (5, "gentle_pan"),
        ):
            out_mp4 = self.root / f"anim_{sc_idx}_{style}.mp4"
            _animate_still_image_cinematic(
                src_img,
                out_mp4,
                w=640,
                h=360,
                fps=24,
                n_frames=48,
                scene_index=sc_idx,
                animation_style=style,
            )
            self.assertTrue(out_mp4.exists())
            self.assertGreater(out_mp4.stat().st_size, 8192)
            probe = subprocess.run([ffmpeg_exe, "-i", str(out_mp4)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertIn("640x360", probe.stderr)

    def test_channel_branding_profile_crud(self) -> None:
        cid = "UC_TEST_BRAND_123"
        pic_p = self.root / "pic.png"
        ban_p = self.root / "ban.png"
        Image.new("RGB", (400, 400), (10, 20, 30)).save(pic_p, format="PNG")
        Image.new("RGB", (1280, 720), (40, 20, 10)).save(ban_p, format="PNG")

        saved = self.db.upsert_channel_profile(
            cid,
            channel_title="Devlok Tales",
            description="Epic Indian mythology stories & Shorts.",
            keywords="hanuman katha, sanatan dharma, mythology shorts",
            country="IN",
            default_niche="Religious & Devotional",
            profile_pic_path=str(pic_p),
            banner_path=str(ban_p),
            weekly_long_goal=1,
            weekly_shorts_goal=10,
        )
        self.assertEqual(saved["channel_id"], cid)
        loaded = self.db.get_channel_profile(cid)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["channel_title"], "Devlok Tales")
        self.assertEqual(loaded["weekly_shorts_goal"], 10)
        self.assertEqual(loaded["banner_path"], str(ban_p))

    def test_monthly_youtube_calendar_strategy_published_skipped_and_automark(self) -> None:
        cid = "UC_CAL_TEST_999"
        slots = generate_monthly_youtube_schedule(
            self.db,
            cid,
            2026,
            12,
            weekly_long_count=1,
            weekly_shorts_count=10,
            long_day_of_week=6,  # Sunday
            default_niche="Religious & Devotional",
        )
        longs = [s for s in slots if s["content_type"] == "long"]
        shorts = [s for s in slots if s["content_type"] == "short"]
        # December 2026 has 4 Sundays + ~40+ Shorts (10/week across 31 days)
        self.assertEqual(len(longs), 4)
        self.assertGreaterEqual(len(shorts), 35)

        # Mark first Long video skipped, auto-mark next Long & Short published
        self.db.update_calendar_slot_status(longs[0]["id"], "skipped")
        pub_long_id = self.db.auto_mark_calendar_slot_published(
            cid,
            "long",
            title="Panchmukhi Hanuman Full Katha",
            youtube_video_id="vidLong001",
            youtube_url="https://www.youtube.com/watch?v=vidLong001",
            published_date_iso="2026-12-12",
        )
        self.assertIsNotNone(pub_long_id)
        self.assertNotEqual(pub_long_id, longs[0]["id"])

        self.db.auto_mark_calendar_slot_published(
            cid,
            "short",
            title="Hanuman Viral Hook #1",
            youtube_video_id="vidShort001",
            youtube_url="https://www.youtube.com/shorts/vidShort001",
            published_date_iso="2026-12-04",
        )

        refreshed = self.db.list_channel_calendar_slots(cid, "2026-12")
        stats = compute_calendar_consistency_stats(refreshed, today_iso="2026-12-15")
        self.assertEqual(stats["long_skipped"], 1)
        self.assertEqual(stats["long_published"], 1)
        self.assertEqual(stats["shorts_published"], 1)
        self.assertGreater(stats["consistency_pct"], 0)

    def test_channel_branding_copy_generator_heuristic_and_ai_chain(self) -> None:
        from unittest.mock import MagicMock, patch

        # 1. Offline heuristic mode
        cfg_no_key = MagicMock(has_valid_gemini_key=False, gemini_api_key="")
        topper_pack = generate_channel_branding_copy(
            "TopperLab 3D",
            section="all",
            config=cfg_no_key,
        )
        self.assertEqual(topper_pack["recommended_niche"], "Education")
        self.assertIn("TopperLab 3D", topper_pack["description"])
        self.assertTrue(topper_pack["keywords"])
        self.assertIn("1:1", topper_pack["profile_pic_prompt"])
        self.assertIn("2560x1440", topper_pack["banner_prompt"])

        dharma_pack = generate_channel_branding_copy("DharmaGatha", section="niche", config=cfg_no_key)
        self.assertEqual(dharma_pack["recommended_niche"], "Religious & Devotional")

        # 2. Frontier Gemini 4 Carbon call chain
        cfg_key = OmniStudioConfig(gemini_api_key="test-valid-key-placeholder")
        fake_inter = MagicMock()
        fake_inter.output_text = (
            '{"recommended_niche": "Science & Space", '
            '"description": "TopperLab 3D makes Physics, Optics, and STEM crystal clear with 3D visuals!", '
            '"keywords": "\\"TopperLab 3D\\" \\"physics 3d\\" \\"optics ray diagram\\"", '
            '"profile_pic_prompt": "3D emerald glowing prism sphere icon 1:1", '
            '"banner_prompt": "Widescreen 2560x1440 futuristic dark 3D science laboratory banner"}'
        )
        fake_inter.model = "gemini-4-carbon"
        with (
            patch("backend.channel_calendar.get_genai_client", return_value=MagicMock()),
            patch("backend.channel_calendar.call_interaction_with_fallback", return_value=fake_inter) as mock_call,
        ):
            ai_pack = generate_channel_branding_copy("TopperLab 3D", config=cfg_key)
            self.assertEqual(ai_pack["recommended_niche"], "Science & Space")
            self.assertIn("TopperLab 3D makes Physics", ai_pack["description"])
            models_arg = mock_call.call_args.kwargs.get("models") or []
            self.assertEqual(models_arg[0], "gemini-4-carbon")

        # 3. Creator Avatar Likeness + Custom Tweak support
        av_pack = generate_channel_branding_copy(
            "Historic",
            niche="History & Geopolitics",
            include_creator_avatar=True,
            avatar_style="3d_stylized",
            custom_tweak="golden hourglass crown",
            config=cfg_no_key,
        )
        self.assertIn("reference photo", av_pack["profile_pic_prompt"].lower())
        self.assertIn("golden hourglass crown", av_pack["profile_pic_prompt"].lower())
        self.assertIn("reference photo", av_pack["banner_prompt"].lower())
        self.assertIn("golden hourglass crown", av_pack["banner_prompt"].lower())

    def test_call_ai_image_generation_supports_aspect_ratio_1x1(self) -> None:
        from unittest.mock import MagicMock, patch

        cfg_no_key = MagicMock(has_valid_gemini_key=False, gemini_api_key="")
        with patch("render_engine.thumbnail_studio._try_flow_mcp_thumbnail", return_value=(b"fake_png", "flow(Nano Banana Pro)")) as mock_flow:
            raw, eng = _call_ai_image_generation(
                prompt="Minimalist 1:1 logo emblem",
                reference_paths=[],
                config=cfg_no_key,
                nano_banana_tier="highest",
                prefer_flow_local=True,
                aspect_ratio="1:1",
            )
            self.assertEqual(raw, b"fake_png")
            self.assertIn("Nano Banana Pro", eng)
            self.assertEqual(mock_flow.call_args.kwargs.get("aspect_ratio"), "1:1")

        # When creator reference photo is provided + cloud credentials exist, do NOT drop reference into Flow
        ref_img = self.root / "creator_ref.png"
        Image.new("RGB", (128, 128), (50, 90, 130)).save(ref_img, format="PNG")
        cfg_with_key = MagicMock(has_valid_gemini_key=True, gemini_api_key="test-key")
        fake_part = MagicMock()
        fake_part.inline_data.data = b"vertex_avatar_png"
        fake_cand = MagicMock()
        fake_cand.content.parts = [fake_part]
        fake_resp = MagicMock()
        fake_resp.candidates = [fake_cand]
        fake_client = MagicMock()
        fake_client.models.generate_content.return_value = fake_resp
        with (
            patch("render_engine.thumbnail_studio._try_flow_mcp_thumbnail") as mock_flow_skip,
            patch("render_engine.thumbnail_studio.get_genai_client", return_value=fake_client),
            patch("render_engine.thumbnail_studio.get_vertex_adc_credentials", return_value=(MagicMock(), "proj-123")),
        ):
            raw2, eng2 = _call_ai_image_generation(
                prompt="Creator avatar 1:1",
                reference_paths=[ref_img],
                config=cfg_with_key,
                nano_banana_tier="highest",
                prefer_flow_local=True,
                aspect_ratio="1:1",
            )
            mock_flow_skip.assert_not_called()
            self.assertEqual(raw2, b"vertex_avatar_png")
            self.assertIn("gemini-3-pro-image", eng2)


if __name__ == "__main__":
    unittest.main()

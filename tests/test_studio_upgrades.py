"""Unit & FFmpeg integration tests for Nano Banana highest-tier selection, still FX animation, channel branding & monthly calendar."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image

from backend.agent3_media_composer import _animate_still_image_cinematic
from backend.channel_calendar import (
    compute_calendar_consistency_stats,
    generate_channel_branding_copy,
    generate_monthly_youtube_schedule,
)
from backend.config import OmniStudioConfig, get_flow_nano_banana_models, get_nano_banana_model_chain
from render_engine.audio_mixer import generate_niche_bgm_stem
from render_engine.foley_sfx import synthesize_scene_foley_fallback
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
        self.assertGreaterEqual(len(hi), 4)
        self.assertEqual(hi[0], "gemini-nano-banana-3")
        self.assertIn("gemini-3-pro-image", hi)
        self.assertIn("gemini-nano-banana-2.1", hi)
        self.assertIn("gemini-3.1-flash-lite-image", hi)

        wk = get_nano_banana_model_chain("workhorse")
        self.assertEqual(wk[0], "gemini-nano-banana-2.1")
        self.assertIn("gemini-nano-banana-3", wk)

        flow_hi = get_flow_nano_banana_models("highest")
        self.assertEqual(flow_hi, ["Nano Banana 3", "Nano Banana Pro", "Nano Banana 2.1"])
        flow_wk = get_flow_nano_banana_models("workhorse")
        self.assertEqual(flow_wk, ["Nano Banana 2.1", "Nano Banana 3", "Nano Banana Pro"])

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
            self.assertIn("gemini-nano-banana-3", eng2)

    def test_hollywood_script_synced_bgm_has_rich_bass_and_treble(self) -> None:
        bgm_wav = self.root / "bgm_hollywood" / "score.wav"
        timeline = [
            {
                "start_sec": 0.0,
                "duration_sec": 5.0,
                "beat_phase": "Visual_Hook_0_45s",
                "voiceover_text": "1975 Fall of Saigon: US Embassy officers race to the rooftop helicopter.",
            },
            {
                "start_sec": 5.0,
                "duration_sec": 6.0,
                "beat_phase": "Core_Act",
                "voiceover_text": "Diplomatic cables revealed a secret countdown inside the embassy.",
            },
            {
                "start_sec": 11.0,
                "duration_sec": 5.0,
                "beat_phase": "Climax_Aha",
                "voiceover_text": "The final Huey lifts off as communist tanks breach the palace gates!",
            },
        ]
        bgm_path = generate_niche_bgm_stem(
            output_wav_path=bgm_wav,
            topic="Vietnam War: Fall of Saigon",
            niche="History & Geopolitics",
            bgm_style_reference="Hans Zimmer Epic Cinema",
            duration_sec=16.0,
            use_lyria_api=False,
            bgm_preset="Hans Zimmer Epic Cinema",
            scene_timeline=timeline,
        )
        self.assertTrue(Path(bgm_path).exists())
        meta_path = Path(bgm_path).with_suffix(".engine.txt")
        self.assertTrue(meta_path.exists())
        self.assertIn("hollywood", meta_path.read_text(encoding="utf-8").lower())

        with wave.open(str(bgm_path), "rb") as wf:
            sr = wf.getframerate()
            nch = wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
        if nch > 1:
            samples = samples.reshape(-1, nch).mean(axis=1)
        rms = float(np.sqrt(np.mean(samples**2)))
        self.assertGreater(rms, 0.03, "Hollywood score RMS should be substantial, not faint")

        # Verify spectral energy exists in BOTH punchy sub-bass (35-180Hz) AND crisp treble (2500-10000Hz)
        freqs = np.fft.rfftfreq(len(samples), d=1.0 / sr)
        mag = np.abs(np.fft.rfft(samples))
        total_e = float(np.sum(mag**2)) + 1e-12
        bass_ratio = float(np.sum(mag[(freqs >= 35.0) & (freqs <= 180.0)] ** 2)) / total_e
        treble_ratio = float(np.sum(mag[(freqs >= 2500.0) & (freqs <= 10000.0)] ** 2)) / total_e
        self.assertGreater(bass_ratio, 0.08, f"Expected punchy cinema bass energy, got {bass_ratio:.4f}")
        self.assertGreater(treble_ratio, 0.015, f"Expected crisp treble energy (>2.5kHz), got {treble_ratio:.4f}")

    def test_script_synced_foley_sfx_war_evac_and_beat_impacts(self) -> None:
        evac_wav = self.root / "foley_evac.wav"
        res1 = synthesize_scene_foley_fallback(
            output_foley_wav=evac_wav,
            sfx_cue="helicopter evacuation",
            visual_prompt="US Embassy rooftop evacuation helicopter hovering in daylight",
            duration_sec=5.0,
            scene_index=1,
            beat_phase="Visual_Hook_0_45s",
            voiceover_text="US Embassy officers sprint toward the Huey chopper on the Saigon rooftop",
        )
        self.assertIsNotNone(res1)
        self.assertTrue(evac_wav.exists())

        intel_wav = self.root / "foley_intel.wav"
        res2 = synthesize_scene_foley_fallback(
            output_foley_wav=intel_wav,
            sfx_cue="classified radio telegraph",
            visual_prompt="Embassy briefing room diplomatic radio console",
            duration_sec=4.0,
            scene_index=5,
            beat_phase="Climax_Aha",
            voiceover_text="A secret diplomatic radio cable ticks down before midnight",
        )
        self.assertIsNotNone(res2)
        self.assertTrue(intel_wav.exists())

        for wp in (evac_wav, intel_wav):
            with wave.open(str(wp), "rb") as wf:
                samples = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float64) / 32768.0
            self.assertGreater(float(np.sqrt(np.mean(samples**2))), 0.01, f"{wp.name} appears silent")

    def test_pure_english_language_lock_filters_hinglish_tags_prompts_and_db_sync(self) -> None:
        from unittest.mock import MagicMock, patch
        import json as _json

        from backend.agent1_seo_storyboard import (
            _build_dynamic_baseline_storyboard,
            _filter_tags_for_language,
            run_agent1_seo_and_storyboard,
        )
        from backend.agent2_scene_scripter import _expand_deterministic_scenes

        # 1. Tag filter strips Hindi/Hinglish autocomplete noise for pure English but preserves for Hinglish
        mixed_tags = ["vietnam war", "vietnam war in hindi", "vietnam war hinglish", "cu chi tunnels", "tet offensive"]
        en_tags = _filter_tags_for_language(mixed_tags, topic="Vietnam War", language_tone="English (Global Dynamic)")
        self.assertEqual(en_tags, ["vietnam war", "cu chi tunnels", "tet offensive"])
        hi_tags = _filter_tags_for_language(mixed_tags, topic="Vietnam War", language_tone="Hinglish (Spirited Indian Mentor)")
        self.assertIn("vietnam war hinglish", hi_tags)

        # 2. Agent 1 prompt injects strict pure-English lock and post-filters leaked Hinglish tags
        baseline_en = _build_dynamic_baseline_storyboard(
            "Vietnam War", "History & Geopolitics", "English (Global Dynamic)", 6.0, [], []
        )
        payload = baseline_en.model_dump()
        payload["tags"] = ["vietnam war in hindi", "vietnam war hinglish"] + [f"vietnam history {i}" for i in range(1, 22)]
        fake_inter = MagicMock()
        fake_inter.output_text = _json.dumps(payload)
        cfg_key = OmniStudioConfig(gemini_api_key="test-valid-key-placeholder")
        with (
            patch("backend.agent1_seo_storyboard.scan_youtube_top_videos", return_value=[]),
            patch("backend.agent1_seo_storyboard.fetch_youtube_autocomplete_keywords", return_value=[]),
            patch("backend.agent1_seo_storyboard.get_genai_client", return_value=MagicMock()),
            patch("backend.agent1_seo_storyboard.call_interaction_with_fallback", return_value=fake_inter) as mock_call,
        ):
            a1_en = run_agent1_seo_and_storyboard(
                "Vietnam War",
                "History & Geopolitics",
                "English (Global Dynamic)",
                config=cfg_key,
            )
            prompt_sent = mock_call.call_args.kwargs.get("input", "")
            self.assertIn("100% PURE GLOBAL ENGLISH ONLY", prompt_sent)
            self.assertTrue(all("hindi" not in t.lower() and "hinglish" not in t.lower() for t in a1_en.tags))

        # 3. Agent 2 deterministic expansion uses global narrator cues (NOT Indian creator tone) for English
        a2_en = _expand_deterministic_scenes(baseline_en, desired_scene_count=8)
        self.assertTrue(all("global documentary narrator" in s.ssml_voice_cues.lower() for s in a2_en.scenes))
        self.assertTrue(all("indian creator" not in s.ssml_voice_cues.lower() for s in a2_en.scenes))

        # 4. SQLite update_project_stage syncs projects.language_tone from Hinglish -> English
        pid = self.db.create_project("Vietnam War", "History & Geopolitics", "Hinglish (Spirited Indian Mentor)", 6.0)
        self.db.update_project_stage(pid, agent1_data=baseline_en.model_dump())
        reloaded = self.db.get_project(pid)
        self.assertEqual(reloaded["language_tone"], "English (Global Dynamic)")


if __name__ == "__main__":
    unittest.main()

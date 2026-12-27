from __future__ import annotations

import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from backend.agent1_seo_storyboard import _build_dynamic_baseline_storyboard
from backend.agent2_scene_scripter import _expand_deterministic_scenes
from backend.agent4_youtube_publisher import (
    build_related_videos_description_block,
    post_youtube_top_comment,
)
from backend.config import OmniStudioConfig
from backend.schemas import Agent3Output, SeriesBible
from backend.series_engine import generate_series_bible_and_cast
from render_engine.audio_mixer import _shift_edge_hz, _shift_edge_pct
from render_engine.channel_intro import ensure_channel_theme_intro, resolve_channel_intro_theme

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestGrowthAndIntroUpgrades(unittest.TestCase):
    # ------------------------------------------------------------------
    # 1 & 2. Series Video Format (Shorts vs Long-Form) & Season Count
    # ------------------------------------------------------------------
    def test_series_bible_supports_short_only_format_and_planned_episodes(self) -> None:
        offline_cfg = OmniStudioConfig(gemini_api_key="")
        b_short = generate_series_bible_and_cast(
            "Vrindavan Shorts: 60s Leelas of Bal Krishna",
            "Fast vertical 3D animated mythological episodes.",
            "Religious & Devotional",
            "Hindi (Expressive Storytelling)",
            video_format="short_only",
            target_episodes=12,
            num_characters=None,
            config=offline_cfg,
        )
        self.assertEqual(b_short.video_format, "short_only")
        self.assertEqual(b_short.target_episodes, 12)
        reloaded = SeriesBible.model_validate(b_short.model_dump())
        self.assertEqual(reloaded.video_format, "short_only")
        self.assertEqual(reloaded.target_episodes, 12)

    # ------------------------------------------------------------------
    # 3. YouTube Related Videos Description Block & Top Comment API
    # ------------------------------------------------------------------
    def test_related_videos_description_block_and_top_comment_post(self) -> None:
        block_en = build_related_videos_description_block(
            [
                {"video_id": "dQw4w9WgXcQ", "title": "How Stripe Handles 10,000 Payments/Sec"},
                {"url": "https://www.youtube.com/watch?v=abcdefghijk", "title": "Kafka Architecture Explained"},
            ],
            playlist_id="PL1234567890",
            language_tone="English (US)",
        )
        self.assertIn("WATCH NEXT / RELATED VIDEOS:", block_en)
        self.assertIn("https://youtu.be/dQw4w9WgXcQ", block_en)
        self.assertIn("https://youtu.be/abcdefghijk", block_en)
        self.assertIn("playlist?list=PL1234567890", block_en)

        block_hi = build_related_videos_description_block(
            [{"video_id": "dQw4w9WgXcQ", "title": "भीम बनाम दुर्योधन"}],
            language_tone="Hindi (Expressive Storytelling)",
        )
        self.assertIn("संबंधित वीडियो", block_hi)

        fake_creds = mock.Mock(token="ya29.fake_token")
        fake_resp = mock.Mock(status_code=200)
        fake_resp.json.return_value = {"id": "UgzFakeThreadId123"}
        with mock.patch("backend.agent4_youtube_publisher.requests.post", return_value=fake_resp) as m_post:
            cid = post_youtube_top_comment(fake_creds, "vid_abc12345", "Which moment shocked you? Watch next: https://youtu.be/dQw4w9WgXcQ")
        self.assertEqual(cid, "UgzFakeThreadId123")
        called_url = m_post.call_args.args[0]
        called_json = m_post.call_args.kwargs["json"]
        self.assertIn("commentThreads", called_url)
        self.assertEqual(called_json["snippet"]["videoId"], "vid_abc12345")

    # ------------------------------------------------------------------
    # 4. Mid-Video Constructive Comment Question & i-Button Cue
    # ------------------------------------------------------------------
    def test_mid_video_constructive_comment_and_i_button_cue_in_long_form(self) -> None:
        a1 = _build_dynamic_baseline_storyboard(
            topic="Why High-Speed Rail Costs 10x More in the US",
            niche="Geopolitics & Business Case Studies",
            language_tone="English (US)",
            target_duration_minutes=5.0,
            competitors=[],
            autocomplete_kws=[],
            video_format="long_and_short",
        )
        a2 = _expand_deterministic_scenes(a1, desired_scene_count=12)
        all_vo = " ".join(s.voiceover_text.lower() for s in a2.scenes)
        self.assertIn("comment", all_vo)
        self.assertIn("i-button", all_vo)
        self.assertIn("related video", all_vo)

        # Agent3Output schema supports intro_bumper_duration_sec & i_card_cue_sec cleanly
        a3 = Agent3Output(
            project_dir="/tmp/p",
            video_9x16_shorts_path="/tmp/s.mp4",
            thumbnail_16x9_path="/tmp/t.png",
            ass_subtitles_9x16_path="/tmp/s.ass",
            bgm_stem_path="/tmp/b.wav",
            final_duration_sec=305.0,
            shorts_duration_sec=15.0,
            scene_count_rendered=12,
            exact_chapters_text="00:00 - Hook",
            intro_bumper_duration_sec=3.0,
            i_card_cue_sec=142.5,
            i_card_cue_label="The Hidden Turning Point",
        )
        self.assertEqual(a3.intro_bumper_duration_sec, 3.0)
        self.assertEqual(a3.i_card_cue_sec, 142.5)

    # ------------------------------------------------------------------
    # 5A. Channel Theme Intro Bumper Generator (All 5 Channels + Real Render!)
    # ------------------------------------------------------------------
    def test_channel_theme_intro_mapping_and_real_render_cache(self) -> None:
        self.assertEqual(resolve_channel_intro_theme("CoreArc Systems")["theme_key"], "corearc_tech")
        self.assertEqual(resolve_channel_intro_theme("MacroCurve Finance")["theme_key"], "macrocurve_finance")
        self.assertEqual(resolve_channel_intro_theme("VectorLab 3D")["theme_key"], "vectorlab_science")
        self.assertEqual(resolve_channel_intro_theme("Meridian Brief")["theme_key"], "meridian_geo")
        self.assertEqual(resolve_channel_intro_theme("DharmaGatha")["theme_key"], "dharmagatha_mythic")

        with tempfile.TemporaryDirectory() as td:
            mp4_p, wav_p, frames, dur = ensure_channel_theme_intro(
                "CoreArc Systems",
                "System Design, Coding & AI Mechanics",
                intros_dir=Path(td),
                width=640,
                height=360,
                fps=24,
                duration_sec=2.0,
            )
            self.assertTrue(mp4_p.exists() and mp4_p.stat().st_size > 12000)
            self.assertTrue(wav_p.exists() and wav_p.stat().st_size > 8000)
            self.assertEqual(frames, 48)
            self.assertAlmostEqual(dur, 2.0, places=2)
            with wave.open(str(wav_p), "rb") as wf:
                self.assertEqual(wf.getframerate(), 24000)
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getnframes(), 48000)

            # Second call should reuse cached file cleanly without re-encoding
            mtime_before = mp4_p.stat().st_mtime
            mp4_p2, wav_p2, frames2, _ = ensure_channel_theme_intro(
                "CoreArc Systems",
                "System Design, Coding & AI Mechanics",
                intros_dir=Path(td),
                width=640,
                height=360,
                fps=24,
                duration_sec=2.0,
            )
            self.assertEqual(mp4_p2, mp4_p)
            self.assertEqual(wav_p2, wav_p)
            self.assertEqual(frames2, frames)
            self.assertEqual(mp4_p2.stat().st_mtime, mtime_before)

    # ------------------------------------------------------------------
    # 5B. High-Energy Persuasive Marketing Voice Lift on Hook & Climax
    # ------------------------------------------------------------------
    def test_hook_climax_high_energy_marketing_voice_shift(self) -> None:
        self.assertEqual(_shift_edge_hz("-5Hz", +7), "+2Hz")
        self.assertEqual(_shift_edge_hz("-6Hz", +7), "+1Hz")
        self.assertEqual(_shift_edge_pct("-1%", +6), "+5%")

        audio_src = (REPO_ROOT / "render_engine" / "audio_mixer.py").read_text(encoding="utf-8")
        self.assertIn("HIGH-ENERGY PERSUASIVE MARKETING TRAILER HOOK", audio_src)
        self.assertIn("asetrate=24000*1.042,aresample=24000,atempo=", audio_src)
        self.assertIn("v7_continuous_us_multilingual_hd", audio_src)
        self.assertIn("v5_dynamic_hook_climax", audio_src)

        a3_src = (REPO_ROOT / "backend" / "agent3_media_composer.py").read_text(encoding="utf-8")
        self.assertIn('delivery_mode="hook_climax_hype" if is_hype_scene else "standard"', a3_src)
        self.assertIn("ensure_channel_theme_intro", a3_src)


if __name__ == "__main__":
    unittest.main()

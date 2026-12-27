"""Unit & audio-synthesis tests for the 4 Flagship US Channel Blueprints, To-Do Queue & Reference Voice/BGM/SFX Profiles."""

from __future__ import annotations

import json
import tempfile
import unittest
import wave
from pathlib import Path

from backend.agent1_seo_storyboard import _is_pure_english_language
from backend.channel_blueprints import (
    FLAGSHIP_CHANNEL_BLUEPRINTS,
    infer_sfx_profile_from_context,
    match_blueprint_for_channel,
    seed_flagship_channel_blueprints,
)
from backend.config import BGM_SCORE_PRESETS, SFX_AUDIO_PROFILES, SUPPORTED_LANGUAGES, get_language_voice_profile
from backend.multilang_dubbing import infer_primary_dub_code
from render_engine.audio_mixer import generate_niche_bgm_stem
from render_engine.foley_sfx import synthesize_scene_foley_fallback
from storage.db import OmniDatabase


class ChannelBlueprintsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.db = OmniDatabase(self.root / "blueprints_test.db")

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_seed_four_flagship_channels_playlists_todos_and_idempotency(self) -> None:
        res1 = seed_flagship_channel_blueprints(self.db, force_update_metadata=True, generate_art=False)
        self.assertEqual(len(res1), 5)
        self.assertEqual(len(self.db.list_channel_profiles()), 5)

        expected_map = {
            "core_arc": ("CoreArc System", "en-US-AndrewMultilingualNeural", "tech_ui", "US", 4, 12),
            "trading_titans": ("MacroCurve Finance", "en-US-BrianMultilingualNeural", "finance_editorial", "US", 4, 12),
            "topperlab": ("VectorLab 3D", "en-US-BrianMultilingualNeural", "science_lab", "US", 4, 12),
            "historic": ("Meridian Brief", "en-US-AndrewMultilingualNeural", "geo_documentary", "US", 4, 12),
            "dharmagatha": ("DharmaGatha (धर्मगाथा)", "hi-IN-MadhurNeural", "mythic_comic", "IN", 5, 8),
        }

        for r in res1:
            bp_key = r["blueprint_key"]
            sug_name, exp_voice, exp_sfx, exp_country, exp_pl_cnt, exp_todo_cnt = expected_map[bp_key]
            self.assertEqual(r["suggested_name"], sug_name)
            self.assertEqual(r["playlists_count"], exp_pl_cnt)
            self.assertEqual(r["todos_total"], exp_todo_cnt)

            prof = self.db.get_channel_profile(r["channel_id"])
            self.assertIsNotNone(prof)
            self.assertEqual(prof["country"], exp_country)
            self.assertEqual(prof["default_voice_id"], exp_voice)
            self.assertEqual(prof["default_sfx_profile"], exp_sfx)
            self.assertIn(prof["default_language"], SUPPORTED_LANGUAGES)
            self.assertIn(prof["default_bgm_preset"], BGM_SCORE_PRESETS)
            self.assertIn(prof["default_sfx_profile"], SFX_AUDIO_PROFILES)
            if exp_country == "US":
                self.assertTrue(_is_pure_english_language(prof["default_language"]))
                self.assertEqual(infer_primary_dub_code(prof["default_language"]), "en-US")
            else:
                self.assertEqual(infer_primary_dub_code(prof["default_language"]), "hi-IN")

            pls = json.loads(prof["default_playlists_json"])
            self.assertEqual(len(pls), exp_pl_cnt)

            todos = self.db.list_channel_todos(r["channel_id"])
            self.assertEqual(len(todos), exp_todo_cnt)
            # Mark first item in_progress & verify re-seeding never duplicates or resets it
            first_tid = todos[0]["id"]
            self.db.update_channel_todo_status(first_tid, "in_progress")

        # Re-seed idempotently
        res2 = seed_flagship_channel_blueprints(self.db, force_update_metadata=False, generate_art=False)
        for r in res2:
            exp_todo_cnt2 = expected_map[r["blueprint_key"]][5]
            self.assertEqual(r["todos_added"], 0)
            self.assertEqual(r["todos_total"], exp_todo_cnt2)
            todos_after = self.db.list_channel_todos(r["channel_id"])
            self.assertEqual(todos_after[0]["status"], "in_progress")

        # Verify blueprint matching works on both old names & suggested renames
        self.assertEqual(match_blueprint_for_channel("", "The CORE ARC")["blueprint_key"], "core_arc")
        self.assertEqual(match_blueprint_for_channel("", "CoreArc Systems")["blueprint_key"], "core_arc")
        self.assertEqual(match_blueprint_for_channel("", "Trading Titans")["blueprint_key"], "trading_titans")
        self.assertEqual(match_blueprint_for_channel("", "MacroCurve Finance")["blueprint_key"], "trading_titans")
        self.assertEqual(match_blueprint_for_channel("", "TopperLab 3D")["blueprint_key"], "topperlab")
        self.assertEqual(match_blueprint_for_channel("", "historic")["blueprint_key"], "historic")

    def test_reference_channel_voice_bgm_and_sfx_synthesis(self) -> None:
        for bp in FLAGSHIP_CHANNEL_BLUEPRINTS:
            vp = get_language_voice_profile(bp["default_language"])
            self.assertEqual(vp["edge_voice"], bp["default_voice_id"])
            self.assertEqual(vp["edge_rate"], bp["default_voice_rate"])

            inferred_sfx = infer_sfx_profile_from_context(
                language_tone=bp["default_language"],
                niche=bp["default_niche"],
                bgm_preset=bp["default_bgm_preset"],
            )
            self.assertEqual(inferred_sfx, bp["default_sfx_profile"])

            # Synthesize short BGM stem for each reference channel style
            bgm_wav = self.root / f"bgm_{bp['blueprint_key']}.wav"
            out_bgm = generate_niche_bgm_stem(
                output_wav_path=bgm_wav,
                topic=bp["todo_videos"][0]["title"],
                niche=bp["default_niche"],
                bgm_style_reference=bp["reference_channels"],
                duration_sec=6.0,
                use_lyria_api=False,
                bgm_preset=bp["default_bgm_preset"],
            )
            self.assertTrue(Path(out_bgm).is_file())
            with wave.open(str(out_bgm), "rb") as wf:
                self.assertGreater(wf.getnframes(), 24000 * 5)

            # Synthesize SFX layer for each reference channel profile
            sfx_wav = self.root / f"sfx_{bp['blueprint_key']}.wav"
            out_sfx = synthesize_scene_foley_fallback(
                sfx_wav,
                sfx_cue="",
                visual_prompt=bp["todo_videos"][0]["title"],
                duration_sec=4.0,
                scene_index=2,
                sfx_profile=bp["default_sfx_profile"],
            )
            self.assertIsNotNone(out_sfx)
            self.assertTrue(sfx_wav.is_file() and sfx_wav.stat().st_size > 4096)


if __name__ == "__main__":
    unittest.main()

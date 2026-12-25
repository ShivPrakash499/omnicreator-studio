"""Regression tests for intro concat-safety, DharmaGatha voice-sync, narrator-only channels, and End Screen planner."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import imageio_ffmpeg
import numpy as np

from backend.config import is_character_cast_channel
from backend.publish_all import build_video_endscreen_and_card_plan, list_endscreen_plans, mark_endscreen_task
from render_engine.audio_mixer import build_episode_voice_cast, _infer_character_archetype
from render_engine.channel_intro import ensure_channel_theme_intro, overlay_intro_flash_sfx_on_wav, synth_cinematic_flash_whoosh
from render_engine.comic_dialogue_bubble import get_character_bubble_style, render_comic_dialogue_overlays
from storage.db import OmniDatabase


class TestIntroVoiceNarratorAndEndScreen(unittest.TestCase):
    def test_is_character_cast_channel_strictly_dharmagatha(self) -> None:
        self.assertTrue(is_character_cast_channel("DharmaGatha (धर्मगाथा)"))
        self.assertTrue(is_character_cast_channel("DharmaGatha"))
        self.assertFalse(is_character_cast_channel("THE CORE ARC"))
        self.assertFalse(is_character_cast_channel("CoreArc Systems"))
        self.assertFalse(is_character_cast_channel("MacroCurve Finance"))
        self.assertFalse(is_character_cast_channel("VectorLab 3D"))
        self.assertFalse(is_character_cast_channel("Meridian Brief"))
        self.assertFalse(is_character_cast_channel("Random Tech Channel", "AI & Software"))
        # Future comic-style storytelling channels automatically get Character Lock + Multi-Speaker + Comic Bubbles!
        self.assertTrue(is_character_cast_channel("Nova Legends", "Sci-Fi Storytelling", cinema_preset="Indian Mythic Graphic Novel / Comic Book"))
        self.assertTrue(is_character_cast_channel("Galaxy Comics", "Storytelling"))
        self.assertEqual(get_character_bubble_style("Shri Krishna", "Hindi (Devanagari)")["label"], "श्रीकृष्ण")
        self.assertEqual(get_character_bubble_style("Captain Nova", "English (US)")["label"], "CAPTAIN NOVA")

    def test_dharmagatha_cast_no_puck_no_duplicates_and_strips_quotes(self) -> None:
        bible = (
            "Bheem: 38-year-old towering muscular Pandava warrior wielding a golden mace radiating divine sparks.\n"
            "Duryodhana: 38-year-old imposing proud Kaurava prince in crimson silk.\n"
            "Shri Krishna: Eternal youthful 35-year-old divine figure with a serene lotus-shaped face.\n"
            "Balarama: 40-year-old tall powerfully built elder Yadava master.\n"
        )
        scenes = [
            {"dialogue_lines": [{"speaker": "Narrator", "text": "Intro"}]},
            {"dialogue_lines": [{"speaker": "Bheem", "text": "War!"}]},
            {"dialogue_lines": [{"speaker": "Duryodhana", "text": "Come!"}]},
            {"dialogue_lines": [{"speaker": "Shri Krishna", "text": "Stop!", "voice_archetype": "luminous youthful divine strategist"}]},
            {"dialogue_lines": [{"speaker": "Balarama", "text": "Rules!"}]},
            {"dialogue_lines": [{"speaker": "Arjuna", "text": "Watch!"}]},
        ]
        # Reproduce the exact broken LLM overrides from omni_d0b634107a
        bad_overrides = {
            '"Shri Krishna"': "Orus",
            "Balarama": "Puck",
            "Bheem": "Fenrir",
            "Duryodhana": "Algenib",
            "Narrator": "Charon",
            "Arjuna": "Puck",
        }
        cast = build_episode_voice_cast(
            scenes,
            character_bible=bible,
            language_tone="Hindi (Devanagari)",
            cast_overrides=bad_overrides,
        )
        self.assertEqual(cast["shri krishna"]["gemini_voice"], "Orus")
        self.assertEqual(cast["shri krishna"]["archetype"], "mentor")
        self.assertEqual(cast["shri krishna"]["edge_voice"], "hi-IN-MadhurNeural")
        self.assertEqual(cast["balarama"]["archetype"], "elder")
        self.assertEqual(cast["arjuna"]["archetype"], "noble_warrior")
        self.assertEqual(cast["bheem"]["archetype"], "hero")
        self.assertEqual(cast["duryodhana"]["archetype"], "villain")
        # ZERO Puck on any adult character and ALL 6 voices unique!
        voices = [cast[k]["gemini_voice"] for k in ("narrator", "bheem", "duryodhana", "shri krishna", "balarama", "arjuna")]
        self.assertNotIn("Puck", voices)
        self.assertEqual(len(set(voices)), 6)

    def test_child_krishna_still_gets_youth_puck(self) -> None:
        self.assertEqual(_infer_character_archetype("Bal Krishna"), "youth")
        self.assertEqual(_infer_character_archetype("Little Krishna"), "youth")
        self.assertEqual(_infer_character_archetype("Shri Krishna", character_bible="Shri Krishna: Eternal youthful 35-year-old divine figure"), "mentor")

    def test_intro_encode_is_concat_safe_24k_tbn_bt709(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            intro_mp4, intro_wav, n_frames, dur = ensure_channel_theme_intro(
                "DharmaGatha",
                "Indian Mythology",
                intros_dir=td,
                width=640,
                height=360,
                fps=24,
                duration_sec=3.0,
                use_vertex_ai=False,
            )
            self.assertEqual(n_frames, 72)
            self.assertAlmostEqual(dur, 3.0, places=2)
            ff = imageio_ffmpeg.get_ffmpeg_exe()
            probe = subprocess.run([ff, "-i", str(intro_mp4)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).stderr
            self.assertIn("24k tbn", probe)
            self.assertIn("bt709", probe)
            self.assertIn("SAR 1:1", probe)

    def test_endscreen_planner_and_mark_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            db_path = td / "test.db"
            db = OmniDatabase(str(db_path))
            p1_dir = td / "p1"
            p2_dir = td / "p2"
            p1_dir.mkdir()
            p2_dir.mkdir()

            db.create_project("Video One", "AI", "English (US)", project_id="p1")
            db.update_project_stage(
                "p1",
                status="step3_rendered",
                target_channel_id="UC_CORE",
                target_channel_title="THE CORE ARC",
                target_playlist_id="PL_1",
                youtube_video_id="VID_1",
                agent1_data={"selected_title": "Video One", "video_format": "long_and_short"},
                agent3_data={
                    "project_dir": str(p1_dir),
                    "final_duration_sec": 300.0,
                    "i_card_cue_sec": 140.0,
                    "i_card_cue_label": "Mid Hook",
                },
            )
            db.create_project("Video Two", "AI", "English (US)", project_id="p2")
            db.update_project_stage(
                "p2",
                status="step3_rendered",
                target_channel_id="UC_CORE",
                target_channel_title="THE CORE ARC",
                target_playlist_id="PL_1",
                youtube_video_id="VID_2",
                agent1_data={"selected_title": "Video Two", "video_format": "long_and_short"},
                agent3_data={"project_dir": str(p2_dir), "final_duration_sec": 420.0},
            )

            plan = build_video_endscreen_and_card_plan("p1", db=db)
            self.assertEqual(plan["video_id"], "VID_1")
            self.assertEqual(plan["end_screen"]["window_mmss"], "04:42 - 05:00")
            self.assertEqual(plan["i_card"]["cue_mmss"], "02:20")
            self.assertEqual(plan["i_card"]["target"]["video_id"], "VID_2")
            self.assertEqual(plan["studio_editor_url"], "https://studio.youtube.com/video/VID_1/editor")

            mark_endscreen_task("p1", "long", "end_screen", "done", note="configured", db=db)
            refreshed = list_endscreen_plans(db, project_id="p1")
            self.assertEqual(refreshed[0]["end_screen"]["status"], "done")
            self.assertEqual(refreshed[0]["i_card"]["status"], "pending")

    def test_comic_dialogue_bubble_renders_transparent_devanagari_png(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            out_png = Path(tmp) / "bubble.png"
            paths = render_comic_dialogue_overlays([
                {
                    "out_png": str(out_png),
                    "width": 1920,
                    "height": 1080,
                    "speaker_label": "श्रीकृष्ण",
                    "dialogue_text": "अधर्म मिटाना ही धर्म है!",
                    "accent_color": "#1D4ED8",
                    "target_x": 0.72,
                    "target_y": 0.30,
                    "placement": "top_left",
                }
            ])
            self.assertEqual(paths, [out_png])
            self.assertTrue(out_png.exists())
            with Image.open(out_png) as im:
                self.assertEqual(im.size, (1920, 1080))
                self.assertEqual(im.mode, "RGBA")
                bbox = im.getbbox()
                self.assertIsNotNone(bbox)
                self.assertGreater(bbox[2] - bbox[0], 300)

    def test_synth_cinematic_flash_whoosh_peaks_at_apex(self) -> None:
        wav = synth_cinematic_flash_whoosh(sr=24000, duration_sec=0.56, peak_pos=0.48)
        self.assertEqual(len(wav), int(round(0.56 * 24000)))
        self.assertTrue(np.isfinite(wav).all())
        peak_idx = int(np.argmax(np.abs(wav)))
        peak_ratio = peak_idx / float(len(wav))
        # Should hit solidly around the flash apex (0.35..0.70 of clip duration)
        self.assertGreater(peak_ratio, 0.30)
        self.assertLess(peak_ratio, 0.72)
        self.assertGreater(float(np.max(np.abs(wav))), 0.6)

    def test_overlay_intro_flash_sfx_on_wav(self) -> None:
        import wave

        with tempfile.TemporaryDirectory() as tmp:
            w = Path(tmp) / "master.wav"
            sr = 24000
            silence = np.zeros(sr * 8, dtype=np.int16)
            with wave.open(str(w), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(silence.tobytes())
            overlay_intro_flash_sfx_on_wav(w, [2.0, 6.0], sr=sr)
            with wave.open(str(w), "rb") as wf:
                arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float64) / 32768.0
            # Peak bursts should appear right near t=2.0s and t=6.0s!
            self.assertGreater(float(np.max(np.abs(arr[int(1.7 * sr) : int(2.3 * sr)]))), 0.4)
            self.assertGreater(float(np.max(np.abs(arr[int(5.7 * sr) : int(6.3 * sr)]))), 0.4)
            self.assertLess(float(np.max(np.abs(arr[int(3.5 * sr) : int(4.5 * sr)]))), 0.02)


if __name__ == "__main__":
    unittest.main()

"""Unit & FFmpeg integration tests for YouTube Viral Reel Miner (`backend/reel_miner.py`)."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import PropertyMock, patch

import imageio_ffmpeg

from backend.config import OmniStudioConfig
from backend.reel_miner import (
    download_youtube_video_for_mining,
    extract_youtube_video_id_from_url,
    mine_viral_reels_from_local_video,
    mine_viral_reels_from_youtube,
    parse_vtt_to_transcript_segments,
    score_and_select_viral_windows,
)


class ReelMinerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        p_key = patch.object(
            OmniStudioConfig,
            "has_valid_gemini_key",
            new_callable=PropertyMock,
            return_value=False,
        )
        p_key.start()
        self.addCleanup(p_key.stop)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_extract_youtube_video_id_variants(self) -> None:
        self.assertEqual(
            extract_youtube_video_id_from_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s"),
            "dQw4w9WgXcQ",
        )
        self.assertEqual(
            extract_youtube_video_id_from_url("https://youtu.be/dQw4w9WgXcQ?si=abc"),
            "dQw4w9WgXcQ",
        )
        self.assertEqual(
            extract_youtube_video_id_from_url("https://www.youtube.com/shorts/abc123XYZ_9"),
            "abc123XYZ_9",
        )
        self.assertEqual(
            extract_youtube_video_id_from_url("https://www.youtube.com/live/qwe456RTY-1?feature=share"),
            "qwe456RTY-1",
        )
        with self.assertRaises(ValueError):
            extract_youtube_video_id_from_url("https://example.com/not-youtube")

    def test_parse_vtt_and_dedup_hindi_english(self) -> None:
        sample_vtt = (
            "WEBVTT\nKind: captions\nLanguage: hi\n\n"
            "00:00:01.000 --> 00:00:03.500\n"
            "<00:00:01.000><c>पाताल लोक का सबसे बड़ा रहस्य!</c>\n\n"
            "00:00:03.500 --> 00:00:05.000\n"
            "पाताल लोक का सबसे बड़ा रहस्य!\n\n"
            "00:00:05.200 --> 00:00:08.000\n"
            "Why did Panchmukhi Hanuman appear?\n"
        )
        segs = parse_vtt_to_transcript_segments(sample_vtt)
        self.assertEqual(len(segs), 2)
        self.assertEqual(segs[0]["text"], "पाताल लोक का सबसे बड़ा रहस्य!")
        self.assertAlmostEqual(segs[0]["start"], 1.0, places=2)
        self.assertIn("Panchmukhi Hanuman", segs[1]["text"])

    def test_heuristic_scorer_picks_heatmap_and_hook_peaks(self) -> None:
        transcript = [
            {"start": 4.0, "duration": 4.0, "text": "Normal introduction greeting."},
            {"start": 48.0, "duration": 5.0, "text": "The shocking hidden secret nobody told you! Why did this happen?"},
            {"start": 53.0, "duration": 5.0, "text": "पाताल लोक का चमत्कार और अहिरावण का सच!"},
            {"start": 108.0, "duration": 5.0, "text": "Outro summary closing statement."},
        ]
        heatmap = [
            {"start_time": 45.0, "end_time": 65.0, "value": 0.96},
            {"start_time": 100.0, "end_time": 115.0, "value": 0.25},
        ]
        chapters = [
            {"start_time": 46.0, "title": "The Hidden Truth Revealed"},
        ]
        windows, mode = score_and_select_viral_windows(
            total_dur=130.0,
            num_reels=2,
            clip_dur=22.0,
            title="Mystery Documentary",
            transcript_segments=transcript,
            chapters=chapters,
            heatmap=heatmap,
            use_ai_scoring=False,
        )
        self.assertEqual(mode, "heuristic_0cr")
        self.assertEqual(len(windows), 2)
        # Ensure one of the selected windows hits the high-heatmap + chapter hook peak (~45s)
        self.assertTrue(any(35.0 <= w["start_sec"] <= 55.0 and w["viral_score"] >= 85 for w in windows))
        # Ensure non-overlapping spacing
        self.assertGreaterEqual(abs(windows[1]["start_sec"] - windows[0]["start_sec"]), 15.0)

    def test_mine_viral_reels_from_youtube_end_to_end_with_captions(self) -> None:
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        src_16x9 = self.root / "yt_test1234567.mp4"
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-f", "lavfi", "-i", "testsrc=duration=22:size=640x360:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=22",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest",
                str(src_16x9),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        fake_transcript = [
            {"start": 0.5, "duration": 3.5, "text": "Watch this shocking Hanuman Ji miracle secret!"},
            {"start": 10.5, "duration": 4.0, "text": "Five sacred lights extinguished inside Patal Lok."},
        ]
        fake_dl = {
            "video_id": "test1234567",
            "title": "Panchmukhi Hanuman Secret Explained",
            "channel": "Devotional Insights",
            "duration_sec": 22.0,
            "chapters": [{"start_time": 0.0, "title": "Miracle Hook"}],
            "heatmap": [{"start_time": 0.0, "end_time": 12.0, "value": 0.92}],
            "video_path": str(src_16x9),
            "subtitle_vtt_path": "",
            "webpage_url": "https://www.youtube.com/watch?v=test1234567",
        }
        out_dir = self.root / "mined_out"
        with (
            patch("backend.reel_miner.download_youtube_video_for_mining", return_value=fake_dl),
            patch("backend.reel_miner.fetch_youtube_transcript_segments", return_value=fake_transcript),
        ):
            res = mine_viral_reels_from_youtube(
                "https://www.youtube.com/watch?v=test1234567",
                out_dir,
                num_reels=2,
                clip_duration_sec=10.0,
                framing_mode="center_crop",
                burn_captions=True,
                use_ai_scoring=False,
                fps=24,
            )

        self.assertEqual(res["video_id"], "test1234567")
        self.assertEqual(res["transcript_count"], 2)
        self.assertEqual(len(res["clips"]), 2)
        manifest_p = out_dir / "openshorts_manifest.json"
        self.assertTrue(manifest_p.exists())
        manifest_data = json.loads(manifest_p.read_text(encoding="utf-8"))
        self.assertEqual(len(manifest_data), 2)
        self.assertEqual(manifest_data[0]["source_video_id"], "test1234567")

        for item in res["clips"]:
            clip_p = Path(item["path"])
            self.assertTrue(clip_p.exists())
            self.assertGreater(clip_p.stat().st_size, 16384)
            probe = subprocess.run([ffmpeg_exe, "-i", str(clip_p)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertIn("1080x1920", probe.stderr)

    def test_subtitle_429_does_not_abort_video_download_or_mining(self) -> None:
        captured_opts: dict = {}
        dl_dir = self.root / "dl_429"
        dl_dir.mkdir(parents=True, exist_ok=True)
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        fake_vid = dl_dir / "yt_8z8rbI7xBlE.mp4"
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-f", "lavfi", "-i", "testsrc=duration=22:size=640x360:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=22",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest",
                str(fake_vid),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        class _FakeYDL:
            def __init__(self, opts):
                captured_opts.update(opts)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def extract_info(self, url, download=True):
                if captured_opts.get("skip_download"):
                    raise RuntimeError("HTTP Error 429: Too Many Requests")
                return {
                    "title": "Devotional Katha",
                    "channel": "Channel",
                    "duration": 22.0,
                    "chapters": [],
                    "heatmap": [{"start_time": 2.0, "end_time": 10.0, "value": 0.9}],
                }

        with patch("yt_dlp.YoutubeDL", _FakeYDL):
            dl_res = download_youtube_video_for_mining(
                "https://www.youtube.com/watch?v=8z8rbI7xBlE",
                dl_dir,
            )
        self.assertFalse(captured_opts.get("writesubtitles"))
        self.assertFalse(captured_opts.get("writeautomaticsub"))
        self.assertEqual(dl_res["video_id"], "8z8rbI7xBlE")

        # Simulate end-to-end mining when both transcript API and optional subtitle VTT fail with 429
        out_dir = self.root / "mined_429"
        with (
            patch("backend.reel_miner.download_youtube_video_for_mining", return_value=dl_res),
            patch("backend.reel_miner.fetch_youtube_transcript_segments", return_value=[]),
            patch("backend.reel_miner._try_download_subtitles_vtt_nonfatal", return_value=None),
        ):
            res = mine_viral_reels_from_youtube(
                "https://www.youtube.com/watch?v=8z8rbI7xBlE",
                out_dir,
                num_reels=2,
                clip_duration_sec=10.0,
                framing_mode="blur_pillar",
                burn_captions=True,
                use_ai_scoring=False,
            )
        self.assertEqual(res["transcript_count"], 0)
        self.assertEqual(len(res["clips"]), 2)
        self.assertTrue(Path(res["clips"][0]["path"]).exists())

    def test_http_403_forbidden_shows_actionable_cloud_guidance(self) -> None:
        class _Blocked403YDL:
            def __init__(self, opts):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def extract_info(self, url, download=True):
                raise RuntimeError("ERROR: unable to download video data: HTTP Error 403: Forbidden")

        with patch("yt_dlp.YoutubeDL", _Blocked403YDL):
            with self.assertRaises(RuntimeError) as ctx:
                download_youtube_video_for_mining(
                    "https://www.youtube.com/watch?v=8z8rbI7xBlE",
                    self.root / "blocked_403",
                )
        msg = str(ctx.exception)
        self.assertIn("403 Forbidden", msg)
        self.assertIn("Upload Any Long Video", msg)
        self.assertIn("cookies.txt", msg)

    def test_mine_viral_reels_from_local_video_hybrid_transcript(self) -> None:
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        local_mp4 = self.root / "my_uploaded_long.mp4"
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-f", "lavfi", "-i", "testsrc=duration=22:size=640x360:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=22",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest",
                str(local_mp4),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        fake_transcript = [
            {"start": 1.0, "duration": 4.0, "text": "Why did this hidden mystery happen?"},
            {"start": 12.0, "duration": 4.0, "text": "Watch the shocking secret reveal right now!"},
        ]
        out_dir = self.root / "local_hybrid_out"
        with patch("backend.reel_miner.fetch_youtube_transcript_segments", return_value=fake_transcript):
            res = mine_viral_reels_from_local_video(
                local_mp4,
                out_dir,
                optional_youtube_url="https://www.youtube.com/watch?v=8z8rbI7xBlE",
                num_reels=2,
                clip_duration_sec=10.0,
                framing_mode="center_crop",
                burn_captions=True,
                use_ai_scoring=False,
            )
        self.assertEqual(res["video_id"], "8z8rbI7xBlE")
        self.assertEqual(res["transcript_count"], 2)
        self.assertEqual(len(res["clips"]), 2)
        for item in res["clips"]:
            p = Path(item["path"])
            self.assertTrue(p.exists())
            probe = subprocess.run([ffmpeg_exe, "-i", str(p)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertIn("1080x1920", probe.stderr)


if __name__ == "__main__":
    unittest.main()

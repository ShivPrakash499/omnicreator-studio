"""Unit & integration tests for $0 Creation Studio (`backend/zero_cost_studio.py` & $0 integrations)."""

from __future__ import annotations

import io
import json
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import imageio_ffmpeg
from PIL import Image

from backend.agent3_media_composer import estimate_render_cost_usd
from backend.flow_mcp_bridge import FlowMCPClient, run_flow_zero_credit_images_pipeline
from backend.schemas import Agent1Output, Agent2Output, SceneClipSpec, StoryboardBeat
from backend.zero_cost_studio import (
    extract_stock_search_queries,
    extract_viral_shorts_from_long_video,
    fetch_free_stock_for_scene,
    suggest_stock_subject_lock,
)
from render_engine.thumbnail_studio import generate_high_ctr_thumbnail


def _make_sample_agents() -> tuple[Agent1Output, Agent2Output]:
    beats = [
        StoryboardBeat(
            beat_id=i,
            phase="Visual_Hook_0_45s" if i == 1 else ("Climax_Aha" if i == 4 else "Core_Act"),
            beat_title=f"Beat {i}",
            start_sec=(i - 1) * 8.0,
            duration_sec=8.0,
            narrative_summary=f"Summary for beat {i}.",
            visual_direction=f"Temple visual {i}.",
        )
        for i in range(1, 6)
    ]
    a1 = Agent1Output(
        topic="Hidden Mystery of Kedarnath Temple",
        niche="Religious & Devotional",
        language_tone="Hinglish",
        title_options=["Title 1", "Title 2", "Title 3"],
        selected_title="Title 1",
        seo_description="Description text.",
        tags=[f"tag{i}" for i in range(1, 21)],
        storyboard_beats=beats,
        hook_script_0_45s="Hook script.",
        climax_misconception_aha="Climax script.",
        outro_cta_script="Outro script.",
        thumbnail_hook_headline="MYSTERY REVEALED!",
        thumbnail_badge_label="SACRED",
        thumbnail_graphic_concept="Ancient stone Himalayan temple glowing with brass oil lamps at dusk",
        character_bible="Sage: Elderly Himalayan monk in saffron robes with white beard.",
    )
    scenes = [
        SceneClipSpec(
            scene_index=i,
            chapter_label=f"Temple Dawn {i}",
            start_sec=(i - 1) * 8.0,
            duration_sec=8.0,
            visual_prompt_veo_omni=(
                f"Cinematic 35mm anamorphic wide shot of ancient Himalayan stone temple snow peaks in scene {i} with glowing lamps."
            ),
            voiceover_text=f"Narration line for scene {i} explaining the ancient Himalayan temple story.",
            sfx_cue="mountain wind",
            features_main_character=(i == 1),
        )
        for i in range(1, 7)
    ]
    a2 = Agent2Output(
        topic=a1.topic,
        niche=a1.niche,
        language_tone=a1.language_tone,
        total_scenes=len(scenes),
        total_estimated_duration_sec=48.0,
        scenes=scenes,
    )
    return a1, a2


def _make_valid_jpeg_bytes(color: tuple[int, int, int] = (20, 90, 140), size: tuple[int, int] = (1280, 720)) -> bytes:
    """Builds a real photographic-noise JPEG (>20 KB) that passes PIL verification and is_python_fallback_plate."""
    import random

    rng = random.Random(42)
    img = Image.new("RGB", size, color)
    px = img.load()
    # Add natural texture variation so image bytes easily exceed 16 KB and never look like a flat plate
    for y in range(0, size[1], 4):
        for x in range(0, size[0], 4):
            r = max(0, min(255, color[0] + rng.randint(-45, 45)))
            g = max(0, min(255, color[1] + rng.randint(-45, 45)))
            b = max(0, min(255, color[2] + rng.randint(-45, 45)))
            for dy in range(4):
                for dx in range(4):
                    if x + dx < size[0] and y + dy < size[1]:
                        px[x + dx, y + dy] = (r, g, b)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


class _FakeDB:
    def __init__(self) -> None:
        self.jobs: List[Dict[str, Any]] = []
        self.stages: List[Dict[str, Any]] = []

    def upsert_job(self, **kwargs: Any) -> None:
        self.jobs.append(kwargs)

    def update_project_stage(self, project_id: str, **kwargs: Any) -> None:
        self.stages.append({"project_id": project_id, **kwargs})


class _MockHTTPResponse:
    def __init__(self, *, json_data: Any = None, raw_bytes: bytes = b"", status_code: int = 200) -> None:
        self._json = json_data
        self._raw = raw_bytes
        self.status_code = status_code

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self) -> Any:
        return self._json

    def iter_content(self, chunk_size: int = 65536):
        yield self._raw

    def __enter__(self) -> "_MockHTTPResponse":
        return self

    def __exit__(self, *args: Any) -> bool:
        return False


class ZeroCostStudioTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_extract_stock_search_queries_strips_jargon_and_non_ascii(self) -> None:
        sc = SceneClipSpec(
            scene_index=1,
            chapter_label="महादेव मंदिर",
            visual_prompt_veo_omni=(
                "Cinematic 35mm anamorphic shallow depth of field shot of "
                "ancient sandstone temple glowing brass lamps Himalayan glacier at twilight"
            ),
            voiceover_text="भगवान शिव की प्राचीन कथा केदारनाथ मंदिर में।",
        )
        queries = extract_stock_search_queries(
            sc,
            topic="Hidden Mystery of Kedarnath",
            niche="Religious & Devotional",
        )
        self.assertGreaterEqual(len(queries), 2)
        for q in queries:
            self.assertTrue(q.isascii())
            self.assertNotIn("35mm", q.lower())
            self.assertNotIn("anamorphic", q.lower())
        self.assertIn("sandstone", queries[0])

    def test_fetch_free_stock_pexels_video_and_wikimedia_fallback_dedup(self) -> None:
        sc1 = SceneClipSpec(
            scene_index=1,
            chapter_label="Mountain Sunrise",
            visual_prompt_veo_omni="Snowy Himalayan mountain peaks above clouds",
            voiceover_text="Scene one narration line.",
        )
        sc2 = SceneClipSpec(
            scene_index=2,
            chapter_label="Mountain Peaks",
            visual_prompt_veo_omni="Snowy Himalayan mountain peaks above clouds",
            voiceover_text="Scene two narration line.",
        )
        fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + (b"V" * 24000)
        fake_jpg = _make_valid_jpeg_bytes()

        def fake_get(url: str, **kwargs: Any) -> _MockHTTPResponse:
            if "api.pexels.com/videos/search" in url:
                return _MockHTTPResponse(
                    json_data={
                        "videos": [
                            {
                                "id": 101,
                                "video_files": [
                                    {"file_type": "video/mp4", "width": 1280, "link": "https://cdn.example/101.mp4"}
                                ],
                            }
                        ]
                    }
                )
            if "cdn.example/101.mp4" in url:
                return _MockHTTPResponse(raw_bytes=fake_mp4)
            if "commons.wikimedia.org" in url:
                return _MockHTTPResponse(
                    json_data={
                        "query": {
                            "pages": {
                                "555": {
                                    "imageinfo": [
                                        {
                                            "mime": "image/jpeg",
                                            "width": 1600,
                                            "height": 900,
                                            "thumburl": "https://upload.example/555.jpg",
                                        }
                                    ]
                                }
                            }
                        }
                    }
                )
            if "upload.example/555.jpg" in url:
                return _MockHTTPResponse(raw_bytes=fake_jpg)
            return _MockHTTPResponse(json_data={})

        used_ids: set = set()
        with patch("backend.zero_cost_studio.requests.get", side_effect=fake_get):
            p1, src1 = fetch_free_stock_for_scene(
                sc1,
                self.root,
                topic="Himalayas",
                niche="Religious & Devotional",
                prefer_video=True,
                pexels_api_key="test-pexels-key",
                used_asset_ids=used_ids,
            )
            self.assertTrue(p1.exists())
            self.assertIn("pexels_video", src1)
            self.assertIn("pexels_vid:101", used_ids)

            # Second scene skips already-used Pexels id 101 and falls through cleanly to zero-key Wikimedia
            p2, src2 = fetch_free_stock_for_scene(
                sc2,
                self.root,
                topic="Himalayas",
                niche="Religious & Devotional",
                prefer_video=True,
                pexels_api_key="test-pexels-key",
                used_asset_ids=used_ids,
            )
            self.assertTrue(p2.exists())
            self.assertIn("wikimedia_commons", src2)
            self.assertIn("wikimedia:555", used_ids)

    def test_estimate_cost_zero_cost_studio_and_thumbnail_backdrop(self) -> None:
        a1, a2 = _make_sample_agents()
        est = estimate_render_cost_usd(a2.scenes, "zero_cost_studio", use_fast_tts=True)
        self.assertEqual(est["total_usd"], 0.0)
        self.assertEqual(est["preview_frames_usd"], 0.0)
        self.assertEqual(est["video_scenes"], 0)
        self.assertEqual(est["keyframe_scenes"], 0)

        bd_jpg = self.root / "scene_001_bd.jpg"
        bd_jpg.write_bytes(_make_valid_jpeg_bytes((40, 120, 90), (1600, 900)))
        thumb_out = self.root / "thumb_out.png"
        out_p, eng = generate_high_ctr_thumbnail(
            thumb_out,
            topic=a1.topic,
            niche=a1.niche,
            headline=a1.thumbnail_hook_headline,
            badge_label=a1.thumbnail_badge_label,
            graphic_concept=a1.thumbnail_graphic_concept,
            use_ai_image_api=False,
            custom_backdrop_path=bd_jpg,
        )
        self.assertEqual(eng, "zero_cost_scene_backdrop")
        self.assertTrue(out_p.exists())
        with Image.open(out_p) as im:
            self.assertEqual(im.size, (1920, 1080))

    def test_flow_mcp_agent_images_narrate_and_zero_cr_pipeline(self) -> None:
        token = "zc-test-tok"
        tok_path = self.root / "flow_tok"
        tok_path.write_text(token, encoding="utf-8")
        out_dir = self.root / "flow_imgs"
        out_dir.mkdir(parents=True, exist_ok=True)
        recorded: List[tuple[str, Any]] = []
        valid_png = io.BytesIO()
        Image.open(io.BytesIO(_make_valid_jpeg_bytes())).save(valid_png, format="PNG")
        png_bytes = valid_png.getvalue()

        # Pre-create dummy output files
        for idx in range(1, 7):
            (out_dir / f"scene-0{idx}.png").write_bytes(png_bytes)
        (out_dir / "thumb-16.png").write_bytes(png_bytes)
        (out_dir / "thumb-9.png").write_bytes(png_bytes)
        kokoro_wav = out_dir / "narration-01.m4a"
        kokoro_wav.write_bytes(b"AUDIO" * 1024)

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def _send(self, code: int, data: Any) -> None:
                raw = json.dumps(data).encode("utf-8")
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:
                if self.path == "/api/health":
                    self._send(200, {"name": "flow-mcp"})
                else:
                    self._send(404, {})

            def do_POST(self) -> None:
                ln = int(self.headers.get("content-length") or 0)
                body = json.loads(self.rfile.read(ln).decode("utf-8")) if ln else {}
                method = self.path.split("/api/")[-1]
                recorded.append((method, body))
                if method == "status":
                    self._send(200, {"flow": {"signed_in": True, "credits": 12}})
                elif method == "characters":
                    self._send(200, [{"name": "Sage"}])
                elif method == "agent":
                    self._send(
                        200,
                        {
                            "output_dir": str(out_dir),
                            "jobs": [
                                {
                                    "id": "job_img_agent_1",
                                    "status": "done",
                                    "files": [str(out_dir / f"scene-0{i}.png") for i in range(1, 7)],
                                }
                            ],
                        },
                    )
                elif method == "generate":
                    self._send(
                        200,
                        {
                            "jobs": [
                                {"id": "job_th_16", "status": "done", "files": [str(out_dir / "thumb-16.png")]},
                                {"id": "job_th_9", "status": "done", "files": [str(out_dir / "thumb-9.png")]},
                            ]
                        },
                    )
                elif method == "wait":
                    jids = body.get("job_ids") or []
                    jobs_out = []
                    for jid in jids:
                        if jid == "job_img_agent_1":
                            jobs_out.append(
                                {
                                    "id": jid,
                                    "status": "done",
                                    "files": [str(out_dir / f"scene-0{i}.png") for i in range(1, 7)],
                                }
                            )
                        elif jid == "job_th_16":
                            jobs_out.append({"id": jid, "status": "done", "files": [str(out_dir / "thumb-16.png")]})
                        elif jid == "job_th_9":
                            jobs_out.append({"id": jid, "status": "done", "files": [str(out_dir / "thumb-9.png")]})
                    self._send(200, {"finished": True, "jobs": jobs_out})
                elif method == "narrate":
                    self._send(
                        200,
                        {"output_dir": str(out_dir), "credits": 0, "engine": "kokoro", "voice": "am_michael", "file": str(kokoro_wav)},
                    )
                else:
                    self._send(200, {})

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            client = FlowMCPClient(base_url=f"http://127.0.0.1:{port}", token_path=tok_path)
            nar = client.narrate(project="omni_kokoro", text="Hello world from Kokoro.", engine="kokoro")
            self.assertEqual(nar["engine"], "kokoro")
            self.assertEqual(nar["credits"], 0)

            a1, a2 = _make_sample_agents()
            db = _FakeDB()
            custom_dir = self.root / "proj_custom"
            res = run_flow_zero_credit_images_pipeline(
                project_id="proj_zc_001",
                task_key="zero_cost_vis_proj_zc_001",
                agent1=a1,
                agent2=a2,
                custom_dir=custom_dir,
                db=db,
                client=client,
                sync_characters=True,
                generate_thumbnails=True,
            )
            self.assertEqual(sorted(res["scenes_attached"]), [1, 2, 3, 4, 5, 6])
            self.assertEqual(res["total_credits_used"], 0)
            self.assertTrue((custom_dir / "scene_001_flow_img.png").exists())
            self.assertTrue((custom_dir / "flow_thumb_16x9.png").exists())
            self.assertTrue((custom_dir / "flow_thumb_9x16.png").exists())
            agent_calls = [b for m, b in recorded if m == "agent"]
            self.assertEqual(len(agent_calls), 1)
            gen_calls = [b for m, b in recorded if m == "generate"]
            self.assertTrue(all(s["max_credits"] == 0 for s in gen_calls[0]["scenes"]))
        finally:
            srv.shutdown()
            srv.server_close()

    def test_extract_viral_shorts_from_long_video_center_and_blur(self) -> None:
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        src_16x9 = self.root / "long_master.mp4"
        subprocess.run(
            [
                ffmpeg_exe,
                "-y",
                "-f", "lavfi", "-i", "testsrc=duration=14:size=640x360:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=14",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest",
                str(src_16x9),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        out_crop = self.root / "shorts_crop"
        res_crop = extract_viral_shorts_from_long_video(
            src_16x9,
            out_crop,
            num_shorts=2,
            clip_duration_sec=8.0,
            framing_mode="center_crop",
            burn_captions=False,
        )
        self.assertEqual(len(res_crop), 2)
        manifest_p = out_crop / "openshorts_manifest.json"
        self.assertTrue(manifest_p.exists())
        manifest_data = json.loads(manifest_p.read_text(encoding="utf-8"))
        self.assertEqual(len(manifest_data), 2)
        for item in res_crop:
            p = Path(item["path"])
            self.assertTrue(p.exists())
            self.assertGreater(p.stat().st_size, 16384)

        out_blur = self.root / "shorts_blur"
        res_blur = extract_viral_shorts_from_long_video(
            src_16x9,
            out_blur,
            num_shorts=1,
            clip_duration_sec=8.0,
            framing_mode="blur_pillar",
            burn_captions=False,
        )
        self.assertEqual(len(res_blur), 1)
        p_b = Path(res_blur[0]["path"])
        self.assertTrue(p_b.exists())
        # Probe output dimensions to verify 1080x1920 vertical format
        probe = subprocess.run(
            [ffmpeg_exe, "-i", str(p_b)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertIn("1080x1920", probe.stderr)

    def test_hindi_hanuman_subject_lock_and_character_first_queries(self) -> None:
        a1, a2 = _make_sample_agents()
        a1_hi = a1.model_copy(
            update={
                "topic": "पांच मुखों का रहस्य: पंचमुखी हनुमान",
                "selected_title": "पाताल लोक में पंचमुखी हनुमान का विराट अवतार",
                "thumbnail_badge_label": "PANCHMUKHI HANUMAN",
                "thumbnail_graphic_concept": "Five-faced Panchmukhi Hanuman in glowing Patal Lok cave temple",
                "character_bible": "Panchmukhi Hanuman: five-faced divine warrior with golden crown and mace.",
            }
        )
        subj = suggest_stock_subject_lock(a1_hi, a2)
        self.assertIn("Panchmukhi Hanuman", subj)
        self.assertIn("Hanuman", subj)

        q_s1 = extract_stock_search_queries(
            a2.scenes[0],
            topic=a1_hi.topic,
            niche=a1_hi.niche,
            subject_lock=subj,
            character_bible=a1_hi.character_bible,
        )
        q_s2 = extract_stock_search_queries(
            a2.scenes[1],
            topic=a1_hi.topic,
            niche=a1_hi.niche,
            subject_lock=subj,
            character_bible=a1_hi.character_bible,
        )
        self.assertTrue(any("hanuman" in q.lower() for q in q_s1[:2]))
        self.assertNotEqual(q_s1[0], q_s2[0])

    def test_pixabay_relevance_filter_rejects_unrelated_nature_and_frames_portrait_wikimedia(self) -> None:
        sc = SceneClipSpec(
            scene_index=1,
            chapter_label="पाताल लोक के पाँच रहस्यमयी दीपक",
            visual_prompt_veo_omni="Cinematic view of Panchmukhi Hanuman inside glowing cave temple",
            voiceover_text="पाताल लोक में अहिरावण के सामने पंचमुखी हनुमान प्रकट हुए।",
            features_main_character=True,
        )
        # Portrait Wikimedia artwork (900x1200) -> should be accepted & auto-framed to 1920x1080!
        portrait_jpg = _make_valid_jpeg_bytes((190, 95, 25), (900, 1200))

        def fake_get(url: str, **kwargs: Any) -> _MockHTTPResponse:
            if "pixabay.com/api/" in url:
                # Pixabay returns an unrelated pine forest / mountain clip -> must be rejected by relevance guard!
                return _MockHTTPResponse(
                    json_data={
                        "hits": [
                            {
                                "id": 999,
                                "tags": "forest, pine trees, green leaves, mountain",
                                "largeImageURL": "https://cdn.example/forest.jpg",
                                "videos": {"medium": {"url": "https://cdn.example/forest.mp4", "size": 50000}},
                            }
                        ]
                    }
                )
            if "commons.wikimedia.org" in url:
                return _MockHTTPResponse(
                    json_data={
                        "query": {
                            "pages": {
                                "777": {
                                    "imageinfo": [
                                        {
                                            "mime": "image/jpeg",
                                            "width": 900,
                                            "height": 1200,
                                            "thumburl": "https://upload.example/hanuman_777.jpg",
                                        }
                                    ]
                                }
                            }
                        }
                    }
                )
            if "upload.example/hanuman_777.jpg" in url:
                return _MockHTTPResponse(raw_bytes=portrait_jpg)
            return _MockHTTPResponse(json_data={})

        used_ids: set = set()
        with patch("backend.zero_cost_studio.requests.get", side_effect=fake_get):
            out_p, src = fetch_free_stock_for_scene(
                sc,
                self.root,
                topic="पांच मुखों का रहस्य",
                niche="Religious & Devotional",
                prefer_video=True,
                pixabay_api_key="test-pixabay-key",
                subject_lock="Panchmukhi Hanuman, Lord Hanuman",
                used_asset_ids=used_ids,
            )
        self.assertTrue(out_p.exists())
        self.assertIn("wikimedia_commons", src)
        self.assertNotIn("pixabay_img:999", used_ids)
        self.assertNotIn("pixabay_vid:999", used_ids)
        with Image.open(out_p) as framed:
            self.assertEqual(framed.size, (1920, 1080))


if __name__ == "__main__":
    unittest.main()

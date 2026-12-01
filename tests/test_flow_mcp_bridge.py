"""Unit & mock-HTTP integration tests for `backend/flow_mcp_bridge.py`."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List

from backend.flow_mcp_bridge import (
    FlowMCPClient,
    FlowMCPError,
    build_flow_mcp_scene_payloads,
    build_flow_mcp_short_payloads,
    build_flow_mcp_thumbnail_payloads,
    probe_flow_mcp,
    run_flow_mcp_pipeline,
)
from backend.schemas import Agent1Output, Agent2Output, SceneClipSpec, StoryboardBeat


def _make_sample_agents() -> tuple[Agent1Output, Agent2Output]:
    beats = [
        StoryboardBeat(
            beat_id=i,
            phase="Visual_Hook_0_45s" if i == 1 else "Core_Act",
            beat_title=f"Beat {i}",
            start_sec=(i - 1) * 16.0,
            duration_sec=16.0,
            narrative_summary=f"Summary for beat {i}.",
            visual_direction=f"Cinematic direction {i}.",
        )
        for i in range(1, 6)
    ]
    a1 = Agent1Output(
        topic="Hidden Mystery of Ashwatthama",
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
        thumbnail_hook_headline="IMMORTAL CURSE!",
        thumbnail_badge_label="MAHABHARATA",
        thumbnail_graphic_concept="Ancient warrior standing before glowing twilight temple ruins",
        character_bible=(
            "Ashwatthama: 34-year-old tall ancient Indian warrior with weathered skin, intense eyes, "
            "sacred ash forehead mark, matted dark hair, worn saffron dhoti."
        ),
    )
    scenes = [
        SceneClipSpec(
            scene_index=i,
            chapter_label=f"Chapter {i}",
            start_sec=(i - 1) * 8.0,
            duration_sec=8.0,
            visual_prompt_veo_omni=(
                f"Ashwatthama walks slowly across torchlit sandstone ruins in scene {i}."
                if i % 2 == 1
                else f"Empty mist-covered ancient Himalayan temple exterior at dawn in scene {i}."
            ),
            voiceover_text=f"Narration line for scene {i} with enough characters.",
            sfx_cue="distant temple bell and evening wind",
            features_main_character=(i % 2 == 1),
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


class _FakeDB:
    def __init__(self) -> None:
        self.jobs: List[Dict[str, Any]] = []
        self.stages: List[Dict[str, Any]] = []

    def upsert_job(self, **kwargs: Any) -> None:
        self.jobs.append(kwargs)

    def update_project_stage(self, project_id: str, **kwargs: Any) -> None:
        self.stages.append({"project_id": project_id, **kwargs})


class FlowMCPBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.token = "test-secret-token-123"
        self.token_path = self.root / "token"
        self.token_path.write_text(self.token, encoding="utf-8")
        self.out_dir = self.root / "flow_out"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.recorded_calls: List[tuple[str, Any]] = []
        self.created_chars: List[str] = []

        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def _send(self, code: int, payload: Any) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path == "/api/health":
                    self._send(200, {"name": "flow-mcp"})
                else:
                    self._send(404, {"error": "Not found"})

            def do_POST(self) -> None:
                if self.headers.get("x-flow-token") != outer.token:
                    return self._send(401, {"error": "Missing or wrong token."})
                length = int(self.headers.get("content-length", "0"))
                raw = self.rfile.read(length).decode("utf-8") if length else "{}"
                data = json.loads(raw or "{}")
                method = self.path.removeprefix("/api/")
                outer.recorded_calls.append((method, data))

                if method == "status":
                    return self._send(200, {
                        "flow": {"signed_in": True, "project_open": True, "plan": "Pro", "credits": 420},
                        "pacing": None,
                        "jobs": [],
                    })
                if method == "characters":
                    return self._send(200, [{"name": n, "use_as": f"asset:{n}"} for n in outer.created_chars])
                if method == "character":
                    outer.created_chars.append(data["name"])
                    return self._send(200, {"name": data["name"], "use_as": f"asset:{data['name']}"})
                if method == "agent_memory":
                    return self._send(200, {"title": data.get("title"), "updated": True})
                if method == "agent_videos":
                    nums = data.get("scene_numbers") or list(range(1, len(data["scenes"]) + 1))
                    files = []
                    for n in reversed(nums):
                        fpath = outer.out_dir / f"scene-{int(n):02d}.mp4"
                        fpath.write_bytes((f"BULK_{int(n):02d}_" * 4096).encode("utf-8"))
                        files.append(str(fpath))
                    job = {
                        "id": f"bulk_{data['project']}_{nums[0]}",
                        "status": "done",
                        "credits": 10 * len(nums),
                        "files": files,
                    }
                    outer._last_jobs = [job]
                    return self._send(200, {"output_dir": str(outer.out_dir), "jobs": [job]})
                if method == "generate":
                    jobs = []
                    for idx, sc in enumerate(data["scenes"], start=1):
                        ext = ".png" if sc.get("type") == "image" else ".mp4"
                        fpath = outer.out_dir / f"{data['project']}_scene-{idx:02d}{ext}"
                        # Stamp distinct bytes per scene so out-of-order sequencing can be verified
                        fpath.write_bytes((f"SCENE_{idx:02d}_" * 4096).encode("utf-8"))
                        jobs.append({
                            "id": f"job_{data['project']}_{idx}",
                            "status": "done",
                            "credits": 10 if ext == ".mp4" else 0,
                            "files": [str(fpath)],
                        })
                    outer._last_jobs = jobs
                    return self._send(200, {"output_dir": str(outer.out_dir), "jobs": jobs})
                if method == "wait":
                    wanted = set(data.get("job_ids") or [])
                    jobs = [j for j in getattr(outer, "_last_jobs", []) if not wanted or j["id"] in wanted]
                    # Return jobs in reverse/out-of-order sequence to prove bridge sequences strictly by scene_index
                    return self._send(200, {"finished": True, "pacing": None, "jobs": list(reversed(jobs))})
                if method == "assemble":
                    out_mp4 = outer.out_dir / f"{data.get('output_name', 'final')}.mp4"
                    out_mp4.write_bytes(b"M" * 65536)
                    return self._send(200, {"file": str(out_mp4), "clips": len(data.get("clips") or [])})
                return self._send(404, {"error": f"Unknown method {method}"})

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmpdir.cleanup()

    def test_probe_and_auth_error(self) -> None:
        info = probe_flow_mcp(self.base_url, fetch_status=True, token_path=self.token_path)
        self.assertTrue(info["reachable"])
        self.assertTrue(info["signed_in"])
        self.assertEqual(info["credits"], 420)
        self.assertEqual(info["plan"], "Pro")

        bad = FlowMCPClient(base_url=self.base_url, token_override="wrong-token")
        with self.assertRaises(FlowMCPError):
            bad.status()

    def test_payload_builders(self) -> None:
        a1, a2 = _make_sample_agents()
        indices, scenes = build_flow_mcp_scene_payloads(
            agent1=a1,
            agent2=a2,
            video_model="Omni 1.2 Flash",
            duration_sec=8,
            resolution="720p",
            available_character_names=["Ashwatthama"],
        )
        self.assertEqual(indices, [1, 2, 3, 4, 5, 6])
        self.assertEqual(scenes[0]["reference_images"], ["asset:Ashwatthama"])
        self.assertNotIn("reference_images", scenes[1])
        self.assertEqual(scenes[0]["duration"], 8)
        self.assertEqual(scenes[0]["resolution"], "720p")

        # Veo model omits duration & resolution
        _, veo_scenes = build_flow_mcp_scene_payloads(
            agent1=a1,
            agent2=a2,
            video_model="Veo 3.1 - Lite",
            scene_indices=[1, 2],
        )
        self.assertNotIn("duration", veo_scenes[0])
        self.assertNotIn("resolution", veo_scenes[0])

        shorts = build_flow_mcp_short_payloads(agent1=a1, agent2=a2, available_character_names=["Ashwatthama"])
        self.assertEqual(len(shorts), 2)
        self.assertTrue(all(s["aspect_ratio"] == "9:16" for s in shorts))

        thumbs = build_flow_mcp_thumbnail_payloads(agent1=a1, available_character_names=["Ashwatthama"])
        self.assertEqual([t["aspect_ratio"] for t in thumbs], ["16:9", "9:16"])
        self.assertTrue(all(t["type"] == "image" for t in thumbs))

    def test_end_to_end_pipeline(self) -> None:
        a1, a2 = _make_sample_agents()
        custom_dir = self.root / "project_custom_assets"
        db = _FakeDB()
        client = FlowMCPClient(base_url=self.base_url, token_path=self.token_path)

        res = run_flow_mcp_pipeline(
            project_id="proj_12345678",
            task_key="flow_mcp_proj_12345678",
            agent1=a1,
            agent2=a2,
            custom_dir=custom_dir,
            db=db,
            client=client,
            sync_characters=True,
            generate_scenes=True,
            scene_start=1,
            scene_end=3,
            generation_mode="composer_parallel",
            concurrency=3,
            auto_sew_16x9=True,
            generate_short_9x16=True,
            generate_thumbnails=True,
        )

        self.assertEqual(res["characters_created"], ["Ashwatthama"])
        # Even though wait() returned jobs out of order [3, 2, 1], every clip must map to its exact scene_index
        self.assertEqual(sorted(res["scenes_attached"]), [1, 2, 3])
        self.assertEqual(res["scenes_failed"], [])
        self.assertTrue((custom_dir / "flow_sewn_master_16x9.mp4").exists())
        self.assertTrue((custom_dir / "flow_short_9x16_01.mp4").exists())
        self.assertTrue((custom_dir / "flow_short_9x16_02.mp4").exists())
        self.assertTrue((custom_dir / "flow_thumb_16x9.png").exists())
        self.assertTrue((custom_dir / "flow_thumb_9x16.png").exists())
        self.assertEqual(res["total_credits_used"], 50)
        # Verify generate received concurrency=3 and assemble received clips strictly in [001, 002, 003] order
        gen_calls = [p for m, p in self.recorded_calls if m == "generate"]
        self.assertEqual(gen_calls[0]["concurrency"], 3)
        asm_calls = [p for m, p in self.recorded_calls if m == "assemble"]
        self.assertEqual(len(asm_calls), 1)
        self.assertEqual(
            [Path(c).name for c in asm_calls[0]["clips"]],
            ["scene_001_flow.mp4", "scene_002_flow.mp4", "scene_003_flow.mp4"],
        )
        # Verify each saved clip holds its exact matching scene bytes (not swapped!)
        for idx in (1, 2, 3):
            content = (custom_dir / f"scene_{idx:03d}_flow.mp4").read_bytes()
            self.assertTrue(content.startswith(f"SCENE_{idx:02d}_".encode("utf-8")))
        # Verify agent2 scenes 1-3 were persisted as custom_upload
        self.assertEqual(len(db.stages), 3)
        latest_scenes = db.stages[-1]["agent2_data"]["scenes"]
        for i in range(3):
            self.assertEqual(latest_scenes[i]["asset_mode"], "custom_upload")
            self.assertTrue(Path(latest_scenes[i]["custom_asset_path"]).exists())

    def test_agent_bulk_6_mode_with_memory_and_sewing(self) -> None:
        a1, a2 = _make_sample_agents()
        custom_dir = self.root / "bulk_custom_assets"
        db = _FakeDB()
        client = FlowMCPClient(base_url=self.base_url, token_path=self.token_path)

        res = run_flow_mcp_pipeline(
            project_id="proj_bulk_9999",
            task_key="flow_mcp_proj_bulk_9999",
            agent1=a1,
            agent2=a2,
            custom_dir=custom_dir,
            db=db,
            client=client,
            generation_mode="agent_bulk_6",
            batch_size=6,
            sync_memory=True,
            audio_lock_mode="foley_only",
            custom_audio_lock="Soft Himalayan breeze and distant temple bell",
            sync_characters=True,
            generate_scenes=True,
            scene_start=1,
            scene_end=6,
            auto_sew_16x9=True,
        )

        self.assertTrue(res["memory_synced"])
        self.assertEqual(sorted(res["scenes_attached"]), [1, 2, 3, 4, 5, 6])
        self.assertTrue((custom_dir / "flow_sewn_master_16x9.mp4").exists())
        mem_calls = [p for m, p in self.recorded_calls if m == "agent_memory"]
        self.assertEqual(len(mem_calls), 1)
        self.assertIn("SOUNDSCAPE & FOLEY LOCK", mem_calls[0]["description"])
        self.assertIn("Soft Himalayan breeze and distant temple bell", mem_calls[0]["description"])

        av_calls = [p for m, p in self.recorded_calls if m == "agent_videos"]
        self.assertEqual(len(av_calls), 1)
        self.assertEqual(av_calls[0]["scene_numbers"], [1, 2, 3, 4, 5, 6])

        asm_calls = [p for m, p in self.recorded_calls if m == "assemble"]
        self.assertEqual(
            [Path(c).name for c in asm_calls[0]["clips"]],
            [f"scene_{i:03d}_flow.mp4" for i in range(1, 7)],
        )
        for i in range(1, 7):
            self.assertTrue((custom_dir / f"scene_{i:03d}_flow.mp4").read_bytes().startswith(f"BULK_{i:02d}_".encode("utf-8")))


if __name__ == "__main__":
    unittest.main()

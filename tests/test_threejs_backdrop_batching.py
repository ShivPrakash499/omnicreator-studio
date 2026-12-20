import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

from backend.schemas import Agent1Output, SceneClipSpec, StoryboardBeat
from backend.threejs_video_engine import (
    FlowBackdropBatchPrefetcher,
    group_scenes_for_backdrops,
)


def _scene(i: int, chapter: str) -> SceneClipSpec:
    return SceneClipSpec(
        scene_index=i,
        chapter_label=chapter,
        duration_sec=8.0,
        visual_prompt_veo_omni="Aerial view of a massive data center campus with power substations",
        voiceover_text="Hyperscale AI data centers are now limited by power grid transformers.",
    )


def _agent1() -> Agent1Output:
    beats = [
        StoryboardBeat(
            beat_id=i,
            phase="Core_Act",
            beat_title=f"Beat {i}",
            start_sec=(i - 1) * 10.0,
            duration_sec=10.0,
            narrative_summary="AI power grid narrative segment.",
            visual_direction="Aerial documentary framing.",
        )
        for i in range(1, 5)
    ]
    return Agent1Output(
        topic="Why the World Is Running Out of Power for AI",
        niche="History & Geopolitics",
        language_tone="English (US · Geopolitics & Essays — Wendover/PolyMatter)",
        title_options=["T1", "T2", "T3"],
        selected_title="AI Power Wall",
        seo_description="desc",
        tags=[f"tag{i}" for i in range(1, 22)],
        storyboard_beats=beats,
        hook_script_0_45s="Hook",
        climax_misconception_aha="Aha",
        outro_cta_script="Subscribe",
    )


# 1x1 PNG padded so it passes the >12KB "real image" size gate
_FAKE_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20000


class _FakeFlowClient:
    instances: List["_FakeFlowClient"] = []

    def __init__(self, base_url: str = "") -> None:
        self.base_url = base_url
        self.generate_calls: List[Dict[str, Any]] = []
        _FakeFlowClient.instances.append(self)

    def health(self, timeout: float = 1.5) -> bool:
        return True

    def generate(self, *, project: str, scenes: List[Dict[str, Any]], concurrency: int = 1) -> Dict[str, Any]:
        self.generate_calls.append({"project": project, "scenes": scenes, "concurrency": concurrency})
        return {"jobs": [{"id": f"job{i}", "status": "queued"} for i in range(len(scenes))]}


class BackdropBatchingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        _FakeFlowClient.instances.clear()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_grouping_modes(self) -> None:
        scenes = [_scene(i, "Chapter A") for i in range(1, 5)] + [_scene(i, "Chapter B") for i in range(5, 10)]
        self.assertEqual(len(group_scenes_for_backdrops(scenes, "unique")), 9)
        self.assertEqual(len(group_scenes_for_backdrops(scenes, "chapter")), 2)
        pairs = group_scenes_for_backdrops(scenes, "pairs")
        # Chapter A: [1,2],[3,4] ; Chapter B: [5,6],[7,8],[9]
        self.assertEqual([[int(s.scene_index) for s in g] for g in pairs], [[1, 2], [3, 4], [5, 6], [7, 8], [9]])

    def test_single_batched_flow_call_with_concurrency_and_fanout(self) -> None:
        scenes = [_scene(i, "Chapter A") for i in range(1, 5)] + [_scene(i, "Chapter B") for i in range(5, 7)]
        groups = group_scenes_for_backdrops(scenes, "pairs")  # 3 plates for 6 scenes
        src_files: Dict[str, Path] = {}
        for i in range(len(groups)):
            p = self.dir / f"flow_out_{i}.png"
            p.write_bytes(_FAKE_PNG)
            src_files[f"job{i}"] = p

        def _fake_poll(client: Any, job_ids: List[str], *, on_job_done=None, **_kw: Any) -> List[Dict[str, Any]]:
            out = []
            for jid in job_ids:
                job = {"id": jid, "status": "done", "files": [str(src_files[jid])]}
                if on_job_done:
                    on_job_done(job)
                out.append(job)
            return out

        with patch("backend.flow_mcp_bridge.FlowMCPClient", _FakeFlowClient), patch(
            "backend.flow_mcp_bridge._poll_jobs_until_done", side_effect=_fake_poll
        ):
            pf = FlowBackdropBatchPrefetcher(
                groups, _agent1(), self.dir, style_id="motion_canvas_2d", concurrency=4
            ).start()
            results = {int(s.scene_index): pf.wait_for(int(s.scene_index), timeout=10) for s in scenes}

        # Exactly ONE Flow generate call, with all 3 plates and concurrency=4 (not 6 serial calls)
        all_calls = [c for inst in _FakeFlowClient.instances for c in inst.generate_calls]
        self.assertEqual(len(all_calls), 1)
        self.assertEqual(len(all_calls[0]["scenes"]), 3)
        self.assertEqual(all_calls[0]["concurrency"], 4)
        self.assertTrue(all(s["max_credits"] == 0 and s["type"] == "image" for s in all_calls[0]["scenes"]))
        # Every scene (including shared-plate siblings) received a backdrop file
        for s_idx, path in results.items():
            self.assertIsNotNone(path, f"scene {s_idx} missing backdrop")
            self.assertTrue(path.exists())
        self.assertEqual(pf.generated_count, 3)

    def test_existing_plates_are_reused_without_any_flow_call(self) -> None:
        scenes = [_scene(1, "A"), _scene(2, "A")]
        FlowBackdropBatchPrefetcher.backdrop_path(self.dir, 1).write_bytes(_FAKE_PNG)
        groups = group_scenes_for_backdrops(scenes, "pairs")
        with patch("backend.flow_mcp_bridge.FlowMCPClient", _FakeFlowClient):
            pf = FlowBackdropBatchPrefetcher(groups, _agent1(), self.dir, style_id="motion_canvas_2d").start()
            self.assertIsNotNone(pf.wait_for(2, timeout=5))
        self.assertEqual(sum(len(i.generate_calls) for i in _FakeFlowClient.instances), 0)

    def test_planners_released_when_flow_unreachable(self) -> None:
        class _DownClient(_FakeFlowClient):
            def health(self, timeout: float = 1.5) -> bool:
                return False

        scenes = [_scene(1, "A"), _scene(2, "B")]
        groups = group_scenes_for_backdrops(scenes, "unique")
        with patch("backend.flow_mcp_bridge.FlowMCPClient", _DownClient):
            pf = FlowBackdropBatchPrefetcher(groups, _agent1(), self.dir, style_id="motion_canvas_2d").start()
            done = threading.Event()
            res: Dict[str, Any] = {}

            def _waiter() -> None:
                res["p"] = pf.wait_for(1, timeout=30)
                done.set()

            threading.Thread(target=_waiter, daemon=True).start()
            self.assertTrue(done.wait(5), "planner should be released immediately when Flow is down")
        self.assertIsNone(res["p"])
        self.assertFalse(pf.flow_used)


if __name__ == "__main__":
    unittest.main()

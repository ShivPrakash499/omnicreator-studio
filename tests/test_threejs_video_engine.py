"""Unit & real Chrome WebGL render tests for Three.js 3D Video Engine."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image

from backend.schemas import Agent1Output, Agent2Output, SceneClipSpec, StoryboardBeat
from backend.threejs_video_engine import (
    auto_recommend_threejs_style,
    plan_threejs_scene_blueprint,
    probe_threejs_runtime,
    render_threejs_scene_clip,
    run_threejs_batch_pipeline,
)
from storage.db import OmniDatabase


class ThreeJSVideoEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.db = OmniDatabase(self.root / "threejs_test.db")

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _sample_project(self, *, niche: str = "History & Geopolitics", topic: str = "Battle of Panipat") -> tuple[Agent1Output, Agent2Output]:
        beats = [
            StoryboardBeat(
                beat_id=i,
                phase=ph,
                beat_title=f"Beat {i}",
                start_sec=(i - 1) * 10.0,
                duration_sec=10.0,
                narrative_summary=f"Detailed narrative segment {i} for {topic}.",
                visual_direction=f"Dramatic 3D scene {i} framing.",
            )
            for i, ph in enumerate(["Visual_Hook_0_45s", "Core_Act", "Micro_Retention_Loop", "Climax_Aha", "Outro_CTA"], start=1)
        ]
        a1 = Agent1Output(
            topic=topic,
            niche=niche,
            language_tone="Hinglish (Spirited Indian Mentor)",
            title_options=["Title 1", "Title 2", "Title 3"],
            selected_title=f"{topic} 3D Documentary",
            seo_description="Full 3D explanation.",
            tags=[f"tag{i}" for i in range(1, 22)],
            storyboard_beats=beats,
            hook_script_0_45s="Shocking opening hook!",
            climax_misconception_aha="Key turning point reveal!",
            outro_cta_script="Subscribe for more!",
        )
        scenes = [
            SceneClipSpec(
                scene_index=i,
                beat_phase="Core_Act",
                chapter_label=f"Chapter {i}: Strategy Map" if niche == "History & Geopolitics" else f"Chapter {i}: Concave Mirror Focus",
                start_sec=(i - 1) * 8.0,
                duration_sec=8.0,
                asset_mode="ai_video",
                visual_prompt_veo_omni=(
                    "War room strategy map with commanders planning siege"
                    if niche == "History & Geopolitics"
                    else "Concave mirror reflecting parallel light rays through principal focus F"
                ),
                voiceover_text=(
                    "Army commanders gathered around the war room map before the fortress siege."
                    if niche == "History & Geopolitics"
                    else "Parallel rays hit the concave mirror and converge cleanly at the focal point F."
                ),
                on_screen_callout="1526 WAR STRATEGY" if niche == "History & Geopolitics" else "1/f = 1/v + 1/u",
            )
            for i in range(1, 7)
        ]
        a2 = Agent2Output(
            topic=topic,
            niche=niche,
            language_tone=a1.language_tone,
            total_scenes=len(scenes),
            total_estimated_duration_sec=48.0,
            scenes=scenes,
        )
        return a1, a2

    def test_runtime_probe_and_style_recommendations(self) -> None:
        rt = probe_threejs_runtime()
        self.assertTrue(rt["ready"], f"Three.js runtime missing pieces: {rt['missing']}")
        self.assertEqual(auto_recommend_threejs_style("History & Geopolitics"), "roblox_history_3d")
        self.assertEqual(auto_recommend_threejs_style("Religious & Devotional"), "roblox_history_3d")
        self.assertEqual(auto_recommend_threejs_style("Education", "ToppersLab 3D"), "topperslab_edu_3d")
        self.assertEqual(auto_recommend_threejs_style("Science & Space"), "topperslab_edu_3d")
        self.assertEqual(auto_recommend_threejs_style("1920s Crime Saga (Peaky Blinders)"), "fern_noir_3d")

    def test_offline_choreographer_selects_accurate_sets(self) -> None:
        a1_h, a2_h = self._sample_project(niche="History & Geopolitics", topic="Battle of Panipat")
        bp_h = plan_threejs_scene_blueprint(a2_h.scenes[0], a1_h, style_id="roblox_history_3d", use_ai_director=False)
        self.assertEqual(bp_h["style_id"], "roblox_history_3d")
        self.assertEqual(bp_h["set_variant"], "war_room_map")
        self.assertGreaterEqual(len(bp_h["characters"]), 2)

        a1_e, a2_e = self._sample_project(niche="Education", topic="Spherical Mirrors Optics")
        bp_e = plan_threejs_scene_blueprint(a2_e.scenes[0], a1_e, style_id="topperslab_edu_3d", use_ai_director=False)
        self.assertEqual(bp_e["style_id"], "topperslab_edu_3d")
        self.assertEqual(bp_e["set_variant"], "optics_mirror_lens")

    def test_real_webgl_renders_roblox_history_and_topperslab_edu(self) -> None:
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

        for style_id, set_var, label, callout in (
            ("roblox_history_3d", "battlefield_fortress", "HISTORY 3D", "SIEGE OF 1526"),
            ("topperslab_edu_3d", "optics_mirror_lens", "TOPPERSLAB 3D", "CONCAVE MIRROR: 1/f = 1/v + 1/u"),
        ):
            out_mp4 = self.root / f"{style_id}_real.mp4"
            prev_png = self.root / f"{style_id}_real.png"
            render_threejs_scene_clip(
                {
                    "style_id": style_id,
                    "set_variant": set_var,
                    "callout": callout,
                    "chapter_label": label,
                    "camera_shot": "slow_orbit",
                },
                out_mp4,
                preview_png=prev_png,
                width=640,
                height=360,
                fps=12,
                duration_sec=1.5,
            )
            self.assertTrue(out_mp4.exists(), f"{style_id} MP4 not created")
            self.assertGreater(out_mp4.stat().st_size, 15000, f"{style_id} MP4 too small")
            self.assertTrue(prev_png.exists(), f"{style_id} preview PNG not created")

            # Verify WebGL rendered actual vivid 3D content (not blank black/white frame)
            arr = np.asarray(Image.open(prev_png))
            self.assertEqual(arr.shape[:2], (360, 640))
            self.assertGreater(float(arr.std()), 15.0, f"{style_id} frame appears blank")

            probe = subprocess.run([ffmpeg_exe, "-i", str(out_mp4)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            self.assertIn("640x360", probe.stderr)

    def test_batch_pipeline_attaches_threejs_clips_to_sqlite_project(self) -> None:
        a1, a2 = self._sample_project(niche="History & Geopolitics", topic="Ashoka Empire")
        pid = self.db.create_project(topic=a1.topic, niche=a1.niche, language_tone=a1.language_tone, project_id="proj_3js_batch")
        self.db.update_project_stage(pid, agent1_data=a1.model_dump(), agent2_data=a2.model_dump())

        # Override one scene duration to keep batch test fast (~2s render) while testing real batch wiring
        a2.scenes[0].duration_sec = 6.0
        custom_dir = self.root / "custom_assets"
        res = run_threejs_batch_pipeline(
            project_id=pid,
            task_key=f"threejs_3d_{pid}",
            agent1=a1,
            agent2=a2,
            custom_dir=custom_dir,
            style_id="roblox_history_3d",
            width=640,
            height=360,
            fps=12,
            scene_start=1,
            scene_end=1,
            skip_attached_scenes=False,
            use_ai_director=False,
            generate_custom_js=False,
            db=self.db,
        )
        self.assertEqual(res["scenes_rendered"], [1])
        self.assertEqual(res["scenes_failed"], [])
        self.assertEqual(res["total_credits_used"], 0)
        proj = self.db.get_project(pid)
        sc0 = proj["agent2_data"]["scenes"][0]
        self.assertEqual(sc0["asset_mode"], "custom_upload")
        self.assertTrue(Path(sc0["custom_asset_path"]).exists())


if __name__ == "__main__":
    unittest.main()

"""Unit & real Chrome WebGL render tests for Three.js 3D Video Engine."""

from __future__ import annotations

import json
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
    render_threejs_preview_sheet,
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
        self.assertFalse(bp_e.get("show_presenter", True))
        self.assertEqual(bp_e.get("characters"), [])

        bp_vox = plan_threejs_scene_blueprint(a2_e.scenes[0], a1_e, style_id="pixel_explainer_3d", use_ai_director=False)
        self.assertEqual(bp_vox["style_id"], "pixel_explainer_3d")
        self.assertFalse(bp_vox.get("show_presenter", True))
        self.assertEqual(bp_vox.get("characters"), [])

    def test_vietnam_embassy_choreography_lighting_and_faction_badges(self) -> None:
        a1_v, a2_v = self._sample_project(niche="History & Geopolitics", topic="Vietnam War: Fall of Saigon 1975")
        sc_day = a2_v.scenes[0].model_copy(
            update={
                "chapter_label": "US Embassy Rooftop Evacuation",
                "visual_prompt_veo_omni": (
                    "Bright afternoon daylight on the US Embassy rooftop in Saigon. "
                    "American diplomatic officers evacuate toward a Huey helicopter while Communist North Vietnamese forces advance."
                ),
                "voiceover_text": (
                    "In the harsh afternoon heat of April 30 1975, US Embassy officers rushed to the rooftop "
                    "evacuation helicopter as Communist troops moved through Saigon."
                ),
                "on_screen_callout": "OPERATION FREQUENT WIND · 1975",
            }
        )
        bp_day = plan_threejs_scene_blueprint(sc_day, a1_v, style_id="roblox_history_3d", use_ai_director=False)
        self.assertEqual(bp_day["set_variant"], "embassy_rooftop_evac")
        self.assertIn(bp_day["lighting_mood"], ("daylight_clear", "golden_sunset", "tropical_overcast", "indoor_bright"))
        self.assertGreaterEqual(len(bp_day["characters"]), 3)
        factions = {c.get("faction") for c in bp_day["characters"]}
        self.assertIn("us_flag", factions)
        self.assertTrue(
            bool(factions & {"communist_star", "vietnam_communist"}),
            f"Expected Communist faction badge in cast, got {factions}",
        )
        # Verify characters have active movement paths (not frozen static clones)
        has_path = any(
            c.get("endX") is not None and (abs(float(c["endX"]) - float(c.get("x", 0))) > 0.4 or abs(float(c.get("endZ", 0)) - float(c.get("z", 0))) > 0.4)
            for c in bp_day["characters"]
        )
        self.assertTrue(has_path, "Expected characters to have real start->end movement paths")

        # Verify dark lighting is ONLY used when the script describes night/midnight
        sc_night = a2_v.scenes[1].model_copy(
            update={
                "chapter_label": "Midnight Jungle Ambush",
                "visual_prompt_veo_omni": "Dark midnight jungle ambush in monsoon rain under a shadowy night sky",
                "voiceover_text": "At midnight, patrols moved silently through the dark moonlit forest.",
            }
        )
        bp_night = plan_threejs_scene_blueprint(sc_night, a1_v, style_id="roblox_history_3d", use_ai_director=False)
        self.assertEqual(bp_night["lighting_mood"], "tense_night")
        self.assertEqual(bp_night["set_variant"], "jungle_patrol")

    def test_narrative_acting_sets_tv_despair_protest_letter_tunnels_and_no_forced_titles(self) -> None:
        a1_v, a2_v = self._sample_project(niche="History & Geopolitics", topic="Vietnam War")

        # 1. TV broadcast in despair
        sc_tv = a2_v.scenes[0].model_copy(
            update={
                "chapter_label": "Shock on Evening News",
                "voiceover_text": "Families watched on television in shock as breaking news announced the US lost the war.",
                "visual_prompt_veo_omni": "American living room family watching TV news broadcast in despair",
            }
        )
        bp_tv = plan_threejs_scene_blueprint(sc_tv, a1_v, style_id="roblox_history_3d", use_ai_director=False)
        self.assertEqual(bp_tv["set_variant"], "tv_broadcast_living_room")
        self.assertEqual(bp_tv["tv_headline"], "U.S. LOSES VIETNAM WAR")
        self.assertFalse(bp_tv["show_callout"])
        self.assertFalse(bp_tv["show_role_badges"])

        # 2. Street crowd protest & despair
        sc_pr = a2_v.scenes[1].model_copy(
            update={
                "chapter_label": "Nationwide Backlash",
                "voiceover_text": "Anti-war protesters marched through American streets in despair and public outrage.",
                "visual_prompt_veo_omni": "Crowds marching with protest signs outside city buildings",
            }
        )
        bp_pr = plan_threejs_scene_blueprint(sc_pr, a1_v, style_id="roblox_history_3d", use_ai_director=False)
        self.assertEqual(bp_pr["set_variant"], "street_crowd_despair_protest")

        # 3. Underground Cu Chi tunnel cutaway
        sc_tun = a2_v.scenes[2].model_copy(
            update={
                "chapter_label": "250-Mile Underground City",
                "voiceover_text": "Beneath the jungle floor lay the 250-mile underground Cu Chi tunnel network.",
                "visual_prompt_veo_omni": "Subterranean tunnels hidden below jungle patrols",
            }
        )
        bp_tun = plan_threejs_scene_blueprint(sc_tun, a1_v, style_id="roblox_history_3d", use_ai_director=False)
        self.assertEqual(bp_tun["set_variant"], "underground_tunnel_cutaway")

        # 4. Oval Office unread letter desk
        sc_let = a2_v.scenes[3].model_copy(
            update={
                "chapter_label": "The Unread Letter",
                "voiceover_text": "In 1946, Ho Chi Minh's unread letter sat ignored on President Truman's desk in Washington.",
                "visual_prompt_veo_omni": "Presidential desk with unread diplomatic letter",
            }
        )
        bp_let = plan_threejs_scene_blueprint(sc_let, a1_v, style_id="roblox_history_3d", use_ai_director=False)
        self.assertEqual(bp_let["set_variant"], "oval_office_desk_letter")
        self.assertEqual(bp_let["document_title"], "HANOI · 1946")

        # 5. Real WebGL render of multi-shot TV Broadcast Living Room (viral ~1.1s fast-cut coverage + vivid grade)
        out_tv = self.root / "tv_room_test.mp4"
        prev_tv = self.root / "tv_room_test.png"
        bp_tv["cut_pacing"] = "viral"
        bp_tv["scene_index"] = 4
        render_threejs_scene_clip(bp_tv, out_tv, preview_png=prev_tv, width=640, height=360, fps=12, duration_sec=4.0)
        self.assertTrue(out_tv.exists())
        self.assertGreater(out_tv.stat().st_size, 15000)
        arr = np.asarray(Image.open(prev_tv))
        self.assertGreater(float(arr.std()), 20.0)

        # Verify viral auto-coverage actually produces distinct hard-cut shots across the clip
        ff_exe = imageio_ffmpeg.get_ffmpeg_exe()
        f1 = self.root / "tv_t03.png"
        f2 = self.root / "tv_t22.png"
        subprocess.run([ff_exe, "-y", "-ss", "0.3", "-i", str(out_tv), "-frames:v", "1", str(f1)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run([ff_exe, "-y", "-ss", "2.2", "-i", str(out_tv), "-frames:v", "1", str(f2)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        a1_px = np.asarray(Image.open(f1), dtype=np.float32)
        a2_px = np.asarray(Image.open(f2), dtype=np.float32)
        self.assertGreater(float(np.abs(a1_px - a2_px).mean()), 12.0, "Expected distinct multi-shot hard cuts across viral clip")

    def test_real_webgl_renders_bright_daylight_embassy_with_backdrop_plate(self) -> None:
        # Synthesize a bright sunlit Saigon skyline panorama plate (mimicking Nano Banana backdrop)
        h_bg, w_bg = 360, 640
        bg_arr = np.zeros((h_bg, w_bg, 3), dtype=np.uint8)
        bg_arr[:170, :] = [110, 178, 238]   # bright azure daylight sky
        bg_arr[170:260, :] = [212, 188, 146]  # sunlit tropical colonial skyline
        bg_arr[260:, :] = [108, 128, 92]    # Saigon trees / street horizon
        backdrop_png = self.root / "saigon_daylight_backdrop.png"
        Image.fromarray(bg_arr, mode="RGB").save(backdrop_png, format="PNG")

        out_mp4 = self.root / "vietnam_embassy_daylight.mp4"
        prev_png = self.root / "vietnam_embassy_daylight.png"
        render_threejs_scene_clip(
            {
                "style_id": "roblox_history_3d",
                "set_variant": "embassy_rooftop_evac",
                "lighting_mood": "daylight_clear",
                "backdrop_image_path": str(backdrop_png),
                "callout": "FALL OF SAIGON · APRIL 1975",
                "chapter_label": "US EMBASSY ROOFTOP EVACUATION",
                "camera_shot": "hero_dolly_in",
                "characters": [
                    {
                        "name": "US Embassy Officer",
                        "role_label": "US EMBASSY OFFICER",
                        "faction": "us_flag",
                        "uniform": "embassy_suit",
                        "shirt": "#1c3354",
                        "pants": "#141d2e",
                        "helmet": "officer_cap",
                        "prop": "briefcase",
                        "x": -3.2,
                        "z": 1.6,
                        "endX": -0.6,
                        "endZ": -0.4,
                        "action": "evacuate_run",
                        "scale": 1.05,
                    },
                    {
                        "name": "US Marine Guard",
                        "role_label": "US MARINE",
                        "faction": "us_flag",
                        "uniform": "us_olive",
                        "shirt": "#4b5c3e",
                        "pants": "#3c4a32",
                        "helmet": "military_helmet",
                        "prop": "radio",
                        "x": -0.4,
                        "z": 1.9,
                        "endX": -0.2,
                        "endZ": 1.5,
                        "action": "radio_call",
                        "scale": 1.05,
                    },
                    {
                        "name": "Communist Commander",
                        "role_label": "NVA COMMANDER",
                        "faction": "communist_star",
                        "uniform": "nva_khaki",
                        "shirt": "#6c6a43",
                        "pants": "#535234",
                        "helmet": "pith_helmet",
                        "prop": "flag_pole",
                        "x": 3.4,
                        "z": 1.7,
                        "endX": 1.6,
                        "endZ": 0.9,
                        "action": "march",
                        "scale": 1.06,
                    },
                ],
            },
            out_mp4,
            preview_png=prev_png,
            width=640,
            height=360,
            fps=12,
            duration_sec=1.5,
        )
        self.assertTrue(out_mp4.exists())
        self.assertGreater(out_mp4.stat().st_size, 15000)
        self.assertTrue(prev_png.exists())

        arr = np.asarray(Image.open(prev_png))
        self.assertEqual(arr.shape[:2], (360, 640))
        self.assertGreater(float(arr.std()), 20.0, "Daylight embassy frame should have high visual detail")
        self.assertGreater(float(arr.mean()), 65.0, f"Daylight embassy frame should be bright, not dark (mean={arr.mean():.1f})")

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
            use_nanobanana_backdrops=False,
            db=self.db,
        )
        self.assertEqual(res["scenes_rendered"], [1])
        self.assertEqual(res["scenes_failed"], [])
        self.assertEqual(res["total_credits_used"], 0)
        proj = self.db.get_project(pid)
        sc0 = proj["agent2_data"]["scenes"][0]
        self.assertEqual(sc0["asset_mode"], "custom_upload")
        self.assertTrue(Path(sc0["custom_asset_path"]).exists())

    def test_viral_town_story_sets_preview_sheet_and_sfx_events(self) -> None:
        a1, a2 = self._sample_project(niche="Viral Shorts", topic="In This Town Clapping Turns Night")

        sc_plaza = a2.scenes[0].model_copy(
            update={
                "chapter_label": "The Mayor's Speech",
                "voiceover_text": "In this town square, the mayor stepped onto the plaza podium by the fountain and banned clapping.",
                "visual_prompt_veo_omni": "Mayor at town plaza fountain banning clapping",
            }
        )
        bp_plaza = plan_threejs_scene_blueprint(sc_plaza, a1, style_id="roblox_viral_story_3d", use_ai_director=False)
        self.assertEqual(bp_plaza["set_variant"], "town_plaza_fountain")
        self.assertEqual(bp_plaza["lighting_mood"], "golden_viral")
        self.assertEqual(bp_plaza["look_preset"], "golden_viral")

        sc_class = a2.scenes[1].model_copy(
            update={
                "chapter_label": "Pop Quiz Loophole",
                "voiceover_text": "When the teacher announced a surprise pop quiz in the school classroom, one kid clapped.",
                "visual_prompt_veo_omni": "Students at desks in classroom",
            }
        )
        bp_class = plan_threejs_scene_blueprint(sc_class, a1, style_id="roblox_viral_story_3d", use_ai_director=False)
        self.assertEqual(bp_class["set_variant"], "school_classroom")

        sc_street = a2.scenes[2].model_copy(
            update={
                "chapter_label": "Suburban Avenue",
                "voiceover_text": "Down the suburban street past the ice cream truck, everyone froze.",
                "visual_prompt_veo_omni": "Colorful town street with houses and ice cream truck",
            }
        )
        bp_street = plan_threejs_scene_blueprint(sc_street, a1, style_id="roblox_viral_story_3d", use_ai_director=False)
        self.assertEqual(bp_street["set_variant"], "suburban_town_street")

        # 1. Fast pre-render contact sheet QA
        sheet_jpg = self.root / "plaza_sheet.jpg"
        bp_plaza["mood_flips"] = [{"t": 1.6, "mood": "tense_night"}]
        bp_plaza["fx_mode"] = "comic_pop"
        bp_plaza["sign_card"] = "NO\nCLAPPING"
        bp_plaza["stamp_text"] = "DISMISSED!"
        render_threejs_preview_sheet(bp_plaza, sheet_jpg, width=640, height=360, fps=12, duration_sec=3.5)
        self.assertTrue(sheet_jpg.exists())
        self.assertGreater(sheet_jpg.stat().st_size, 15000)
        sheet_arr = np.asarray(Image.open(sheet_jpg))
        self.assertGreater(float(sheet_arr.std()), 25.0)

        # 2. Full render emits deterministic .events.json SFX cue sidecar
        out_mp4 = self.root / "plaza_viral.mp4"
        render_threejs_scene_clip(bp_plaza, out_mp4, width=640, height=360, fps=12, duration_sec=3.5)
        self.assertTrue(out_mp4.exists())
        self.assertGreater(out_mp4.stat().st_size, 15000)
        events_json = out_mp4.with_suffix(".events.json")
        self.assertTrue(events_json.exists(), "Expected deterministic .events.json SFX cue sidecar")
        ev_payload = json.loads(events_json.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(ev_payload.get("sfx_events", [])), 3)
        sfx_names = {e.get("sfx") for e in ev_payload["sfx_events"]}
        self.assertTrue(bool(sfx_names & {"night_hit", "stamp", "pop", "ding"}), f"Expected key SFX cues, got {sfx_names}")


if __name__ == "__main__":
    unittest.main()

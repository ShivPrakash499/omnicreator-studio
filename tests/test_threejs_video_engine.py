"""Unit & real Chrome WebGL render tests for Three.js 3D Video Engine."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from unittest.mock import patch

import imageio_ffmpeg
import numpy as np
from PIL import Image

from backend.config import OmniStudioConfig, is_tutorial_video
from backend.schemas import Agent1Output, Agent2Output, SceneClipSpec, StoryboardBeat
from backend.threejs_video_engine import (
    THREEJS_STUDIO_DIR,
    TUTORIAL_NON_ROBLOX_STYLES,
    auto_recommend_threejs_style,
    plan_threejs_scene_blueprint,
    probe_threejs_runtime,
    render_threejs_preview_sheet,
    render_threejs_scene_clip,
    run_threejs_batch_pipeline,
    sanitize_style_for_tutorial,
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

    def test_tutorial_detection_and_non_roblox_enforcement(self) -> None:
        # Positive tutorial / explainer cases
        self.assertTrue(is_tutorial_video("Tutorials & How-To", "Git Branching"))
        self.assertTrue(is_tutorial_video("Education", "Concave Mirror Optics"))
        self.assertTrue(is_tutorial_video("Science & Space", "How Prisms Refract Light"))
        self.assertTrue(is_tutorial_video("AI & Future Tech", "Python Tutorial for Beginners"))
        self.assertTrue(is_tutorial_video("AI & Future Tech", "How to Setup Docker Step by Step"))
        self.assertTrue(is_tutorial_video("Finance & Investing", "Candlestick Chart Crash Course"))
        self.assertTrue(is_tutorial_video("", "How DNS Works"))
        self.assertTrue(is_tutorial_video("AI & Future Tech", "Optics Guide", channel_title="TopperLab 3D"))

        # Negative cases (documentaries & viral Roblox stories MUST stay unaffected!)
        self.assertFalse(is_tutorial_video("History & Geopolitics", "Vietnam War"))
        self.assertFalse(is_tutorial_video("History & Geopolitics", "How Vietnam Outlasted the Most Powerful Military"))
        self.assertFalse(is_tutorial_video("History & Geopolitics", "Battle of Panipat Explained"))
        self.assertFalse(is_tutorial_video("Stories & Mysteries", "In This Town Clapping Turns Night"))
        self.assertFalse(is_tutorial_video("Stories & Mysteries", "Ancient Mystery of Mount Kailash Explained"))
        self.assertFalse(is_tutorial_video("Religious & Devotional", "Mahadev ka Rahasya"))

        # Style recommendation & hard coercion for tutorials
        self.assertIn(auto_recommend_threejs_style("Tutorials & How-To", topic="Python Tutorial"), TUTORIAL_NON_ROBLOX_STYLES)
        self.assertIn(auto_recommend_threejs_style("AI & Future Tech", topic="How to Build REST APIs"), TUTORIAL_NON_ROBLOX_STYLES)
        self.assertEqual(
            sanitize_style_for_tutorial("roblox_history_3d", niche="Tutorials & How-To", topic="Git Tutorial"),
            "topperslab_edu_3d",
        )
        self.assertEqual(
            sanitize_style_for_tutorial("roblox_viral_story_3d", niche="AI & Future Tech", topic="Python Tutorial for Beginners"),
            "topperslab_edu_3d",
        )
        self.assertEqual(
            sanitize_style_for_tutorial("pixel_explainer_3d", niche="Tutorials & How-To", topic="Git Tutorial"),
            "pixel_explainer_3d",
        )
        # Non-tutorial documentary retains Roblox style
        self.assertEqual(
            sanitize_style_for_tutorial("roblox_history_3d", niche="History & Geopolitics", topic="Vietnam War"),
            "roblox_history_3d",
        )

        # Blueprint planner coerces even an explicit Roblox style_id on tutorial videos
        a1_tut, a2_tut = self._sample_project(niche="Tutorials & How-To", topic="Python Tutorial for Beginners")
        sc_tut = a2_tut.scenes[0].model_copy(
            update={
                "chapter_label": "Step 1: Setup Virtual Environment",
                "voiceover_text": "In this Python tutorial step, we create a virtual environment and install dependencies cleanly.",
                "visual_prompt_veo_omni": "Clean 3D workflow pipeline showing code setup, virtual env, and package execution",
                "on_screen_callout": "PYTHON VENV SETUP",
            }
        )
        for bad_style in ("roblox_history_3d", "roblox_viral_story_3d", "fern_noir_3d"):
            bp = plan_threejs_scene_blueprint(sc_tut, a1_tut, style_id=bad_style, use_ai_director=False)
            self.assertIn(bp["style_id"], TUTORIAL_NON_ROBLOX_STYLES)
            self.assertEqual(bp["set_variant"], "tutorial_pipeline_3d")
            self.assertFalse(bp.get("show_presenter", True))
            self.assertTrue(bp.get("no_roblox_characters"))
            self.assertEqual(bp.get("characters"), [])
            self.assertEqual(len(bp.get("tutorial_steps", [])), 3)

    def test_webgl_tutorial_pipeline_and_hard_block_roblox_custom_js(self) -> None:
        rt = probe_threejs_runtime()
        self.assertTrue(rt["ready"])

        # 1. Real Chrome WebGL render of the pure-3D tutorial_pipeline_3d scene (zero Roblox characters)
        a1_tut, a2_tut = self._sample_project(niche="Tutorials & How-To", topic="Docker Tutorial Step by Step")
        sc_tut = a2_tut.scenes[0].model_copy(
            update={
                "chapter_label": "Build & Run Container",
                "voiceover_text": "Step 1 writes the Dockerfile, step 2 builds the image, and step 3 starts the container.",
                "visual_prompt_veo_omni": "Three-stage 3D architecture pipeline with flowing packets",
                "on_screen_callout": "DOCKER PIPELINE",
            }
        )
        bp_tut = plan_threejs_scene_blueprint(sc_tut, a1_tut, style_id="roblox_history_3d", use_ai_director=False)
        self.assertEqual(bp_tut["style_id"], "topperslab_edu_3d")
        self.assertEqual(bp_tut["set_variant"], "tutorial_pipeline_3d")
        self.assertTrue(bp_tut["no_roblox_characters"])

        out_mp4 = self.root / "tutorial_pipeline.mp4"
        prev_png = self.root / "tutorial_pipeline_preview.png"
        render_threejs_scene_clip(bp_tut, out_mp4, preview_png=prev_png, width=640, height=360, fps=12, duration_sec=2.0)
        self.assertTrue(out_mp4.exists())
        self.assertGreater(out_mp4.stat().st_size, 10000)
        self.assertTrue(prev_png.exists())
        arr = np.asarray(Image.open(prev_png))
        self.assertGreater(float(arr.std()), 20.0, "Expected rich non-blank 3D tutorial pipeline render")

        # 2. Direct Playwright WebGL verification: custom_scene_js calling helpers.createRobloxCharacter()
        #    AND raw spec with style_id='roblox_history_3d' + no_roblox_characters=True MUST spawn 0 Roblox rigs!
        probe_mjs = self.root / "probe_block_roblox.mjs"
        probe_mjs.write_text(
            """
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { createRequire } from 'node:module';

const studioDir = process.argv[2];
const chromeExe = process.argv[3];
const require = createRequire(path.join(studioDir, 'package.json'));
const { chromium } = require('playwright-core');

const MIME = { '.html': 'text/html', '.js': 'application/javascript', '.mjs': 'application/javascript' };
const server = http.createServer((req, res) => {
  const clean = (req.url || '/').split('?')[0];
  const rel = clean === '/' ? 'scene_stage.html' : clean.replace(/^\\/+/, '');
  const fp = path.resolve(studioDir, rel);
  fs.readFile(fp, (err, data) => {
    if (err) { res.writeHead(404); res.end('NF'); return; }
    res.writeHead(200, { 'Content-Type': MIME[path.extname(fp)] || 'application/octet-stream' });
    res.end(data);
  });
});

await new Promise((r) => server.listen(0, '127.0.0.1', r));
const port = server.address().port;
const browser = await chromium.launch({
  executablePath: chromeExe,
  headless: true,
  args: ['--no-sandbox', '--enable-webgl', '--ignore-gpu-blocklist', '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
});
const page = await browser.newPage({ viewport: { width: 640, height: 360 } });
await page.goto(`http://127.0.0.1:${port}/scene_stage.html`, { waitUntil: 'networkidle' });

const resCustom = await page.evaluate(async () => {
  return await window.__initScene({
    style_id: 'topperslab_edu_3d',
    no_roblox_characters: true,
    show_presenter: false,
    width: 640,
    height: 360,
    duration_sec: 2.0,
    custom_scene_js: `
      scene.background = new THREE.Color('#091324');
      const rig = helpers.createRobloxCharacter({ role_label: 'EXPLAINER' });
      scene.add(rig.root);
      const box = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshBasicMaterial({ color: '#00d4aa' }));
      scene.add(box);
      return (t) => { box.rotation.y = t; helpers.animateRobloxCharacter(rig, t, 'point_explain', 0); };
    `,
  });
});

const resCoerced = await page.evaluate(async () => {
  return await window.__initScene({
    style_id: 'roblox_history_3d',
    set_variant: 'embassy_rooftop_evac',
    no_roblox_characters: true,
    show_presenter: true,
    width: 640,
    height: 360,
    duration_sec: 2.0,
  });
});

console.log(JSON.stringify({ resCustom, resCoerced }));
await browser.close();
server.close();
""",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [rt["node_exe"], str(probe_mjs), str(THREEJS_STUDIO_DIR), rt["chrome_exe"]],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(proc.returncode, 0, f"WebGL probe failed: {proc.stderr}\n{proc.stdout}")
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertTrue(data["resCustom"]["ok"])
        self.assertTrue(data["resCustom"]["usedCustom"])
        self.assertTrue(data["resCustom"]["robloxCharactersBlocked"])
        self.assertEqual(data["resCustom"]["rigCount"], 0, "Blocked custom_scene_js MUST spawn 0 Roblox rigs")
        self.assertGreaterEqual(data["resCustom"]["robloxCharacterBlockedCalls"], 1)

        self.assertTrue(data["resCoerced"]["ok"])
        self.assertTrue(data["resCoerced"]["robloxCharactersBlocked"])
        self.assertEqual(data["resCoerced"]["rigCount"], 0, "no_roblox_characters=True MUST spawn 0 Roblox rigs even if roblox style_id was passed")

    def test_agent3_auto_routes_tutorial_video_to_threejs_without_roblox(self) -> None:
        import wave
        from backend.agent3_media_composer import run_agent3_media_pipeline

        a1_tut, a2_full = self._sample_project(niche="Tutorials & How-To", topic="How to Use Git Step by Step")
        a2_one = a2_full.model_copy(
            update={
                "total_scenes": 1,
                "total_estimated_duration_sec": 3.0,
                "scenes": [
                    a2_full.scenes[0].model_copy(
                        update={
                            "duration_sec": 3.0,
                            "chapter_label": "Git Init & Commit",
                            "voiceover_text": "Start by running git init to create a fresh local repository.",
                            "visual_prompt_veo_omni": "Clean 3D git workflow diagram",
                            "custom_asset_path": "",
                            "asset_mode": "ai_video",
                        }
                    )
                ],
            }
        )

        # Create real 2-second test MP4 clip via Three.js so Agent 3 can assemble end-to-end quickly
        def _write_wav(path: Path, dur: float = 2.0) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(24000)
                wf.writeframes(b"\x00\x00" * int(24000 * dur))

        captured_threejs_calls: list[dict] = []

        def _fake_threejs_batch(**kwargs):
            captured_threejs_calls.append(kwargs)
            cdir = Path(kwargs["custom_dir"])
            cdir.mkdir(parents=True, exist_ok=True)
            out_clip = cdir / "scene_001_threejs.mp4"
            # Generate a tiny valid H.264 MP4 via ffmpeg
            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
            subprocess.run(
                [
                    ffmpeg_exe, "-y", "-f", "lavfi", "-i", "color=c=#091324:s=640x360:d=2.0:r=24",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_clip),
                ],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            return {
                "style_id": kwargs["style_id"],
                "scenes_rendered": [1],
                "scenes_failed": [],
                "video_paths": {1: str(out_clip)},
                "preview_paths": {},
                "backdrops_generated": [],
                "total_credits_used": 0,
            }

        def _fake_tts(text, ssml_voice_cues, out_wav, **kwargs):
            _write_wav(Path(out_wav), 2.0)
            return Path(out_wav), 2.0, "mock_tts"

        def _fake_thumb(out_path, **kwargs):
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (1280, 720), (9, 19, 36)).save(out_path, format="PNG")
            return Path(out_path), "mock_thumb"

        def _fake_bgm(out_wav, **kwargs):
            _write_wav(Path(out_wav), 2.5)
            Path(out_wav).with_suffix(".engine.txt").write_text("mock_bgm", encoding="utf-8")
            return Path(out_wav)

        cfg = OmniStudioConfig(projects_dir=self.root / "projects", gemini_api_key="")
        self.db.create_project(
            topic=a1_tut.topic,
            niche=a1_tut.niche,
            language_tone=a1_tut.language_tone,
            target_minutes=1.0,
            project_id="proj_tut_auto",
        )

        with (
            patch("backend.threejs_video_engine.probe_threejs_runtime", return_value={"ready": True, "missing": []}),
            patch("backend.threejs_video_engine.run_threejs_batch_pipeline", side_effect=_fake_threejs_batch),
            patch("backend.agent3_media_composer.synthesize_scene_voiceover", side_effect=_fake_tts),
            patch("backend.agent3_media_composer.generate_high_ctr_thumbnail", side_effect=_fake_thumb),
            patch("backend.agent3_media_composer.generate_niche_bgm_stem", side_effect=_fake_bgm),
            patch("backend.agent3_media_composer._generate_character_anchor_portrait") as mock_anchor,
        ):
            out = run_agent3_media_pipeline(
                project_id="proj_tut_auto",
                agent1=a1_tut,
                agent2=a2_one,
                render_quality="zero_cost_studio",
                zero_cost_auto_stock_missing=True,
                enable_foley_sfx=False,
                use_ai_thumbnail=False,
                config=cfg,
                db=self.db,
            )

        self.assertEqual(len(captured_threejs_calls), 1, "Tutorial video MUST automatically invoke Three.js batch pipeline")
        self.assertIn(captured_threejs_calls[0]["style_id"], TUTORIAL_NON_ROBLOX_STYLES)
        self.assertFalse(captured_threejs_calls[0]["use_nanobanana_backdrops"])
        mock_anchor.assert_not_called()
        self.assertTrue(Path(out.video_16x9_path).exists())
        self.assertEqual(out.scene_artifacts[0].asset_source, "threejs_3d_engine")

    def test_short_only_end_to_end_pipeline_native_9x16_without_16x9(self) -> None:
        import wave
        from backend.agent1_seo_storyboard import run_agent1_seo_and_storyboard
        from backend.agent2_scene_scripter import run_agent2_scene_scripting
        from backend.agent3_media_composer import run_agent3_media_pipeline

        cfg = OmniStudioConfig(projects_dir=self.root / "projects", gemini_api_key="", youtube_api_key="")

        # 1. Agent 1 standalone Short-Only planning on ANY topic (offline deterministic test)
        with (
            patch.object(OmniStudioConfig, "has_valid_gemini_key", False),
            patch("backend.agent1_seo_storyboard.fetch_youtube_autocomplete_keywords", return_value=[]),
        ):
            a1 = run_agent1_seo_and_storyboard(
                topic="Python List Comprehension Tutorial",
                niche="Tutorials & How-To",
                language_tone="English (Global Dynamic)",
                target_duration_minutes=0.75,
                video_format="short_only",
                config=cfg,
            )
            a2 = run_agent2_scene_scripting(a1, config=cfg)

        self.assertEqual(a1.video_format, "short_only")
        self.assertEqual(len(a1.storyboard_beats), 4)
        self.assertTrue(any("#shorts" in t.lower() for t in a1.title_options))
        self.assertIn("#Shorts", a1.seo_description)
        self.assertNotIn("full video link", a1.outro_cta_script.lower())

        # 2. Agent 2 rapid vertical scene scripting
        self.assertEqual(a2.video_format, "short_only")
        self.assertGreaterEqual(len(a2.scenes), 4)
        self.assertLessEqual(len(a2.scenes), 12)
        self.assertTrue(all(3.0 <= sc.duration_sec <= 8.5 for sc in a2.scenes))

        # 3. DB persists video_format='short_only' cleanly
        pid = self.db.create_project(
            topic=a1.topic,
            niche=a1.niche,
            language_tone=a1.language_tone,
            target_minutes=a1.target_duration_minutes,
            video_format="short_only",
            project_id="proj_short_only_e2e",
        )
        self.assertEqual(self.db.get_project(pid)["video_format"], "short_only")

        # 4. Agent 3 native 9:16 vertical render (skips 16:9 completely, auto-routes tutorial to 1080x1920 Three.js!)
        a2_two = a2.model_copy(
            update={
                "total_scenes": 3,
                "scenes": [s.model_copy(update={"custom_asset_path": "", "asset_mode": "ai_video"}) for s in a2.scenes[:3]],
            }
        )

        def _write_wav(path: Path, dur: float = 2.0) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(24000)
                wf.writeframes(b"\x00\x00" * int(24000 * dur))

        captured_tj: list[dict] = []

        def _fake_tj_vertical(**kwargs):
            captured_tj.append(kwargs)
            cdir = Path(kwargs["custom_dir"])
            cdir.mkdir(parents=True, exist_ok=True)
            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
            vpaths = {}
            for sc_i in kwargs["agent2"].scenes:
                out_c = cdir / f"scene_{sc_i.scene_index:03d}_threejs.mp4"
                subprocess.run(
                    [
                        ffmpeg_exe, "-y", "-f", "lavfi", "-i", "color=c=#0b1830:s=540x960:d=2.0:r=24",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_c),
                    ],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                vpaths[int(sc_i.scene_index)] = str(out_c)
            return {
                "style_id": kwargs["style_id"],
                "scenes_rendered": list(vpaths.keys()),
                "scenes_failed": [],
                "video_paths": vpaths,
                "preview_paths": {},
                "backdrops_generated": [],
                "total_credits_used": 0,
            }

        def _fake_tts(text, ssml_voice_cues, out_wav, **kwargs):
            _write_wav(Path(out_wav), 2.0)
            return Path(out_wav), 2.0, "mock_tts"

        def _fake_thumb(out_path, **kwargs):
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (1280, 720), (12, 24, 48)).save(out_path, format="PNG")
            return Path(out_path), "mock_thumb"

        def _fake_bgm(out_wav, **kwargs):
            _write_wav(Path(out_wav), 7.5)
            Path(out_wav).with_suffix(".engine.txt").write_text("mock_bgm", encoding="utf-8")
            return Path(out_wav)

        with (
            patch("backend.threejs_video_engine.probe_threejs_runtime", return_value={"ready": True, "missing": []}),
            patch("backend.threejs_video_engine.run_threejs_batch_pipeline", side_effect=_fake_tj_vertical),
            patch("backend.agent3_media_composer.synthesize_scene_voiceover", side_effect=_fake_tts),
            patch("backend.agent3_media_composer.generate_high_ctr_thumbnail", side_effect=_fake_thumb),
            patch("backend.agent3_media_composer.generate_niche_bgm_stem", side_effect=_fake_bgm),
        ):
            out = run_agent3_media_pipeline(
                project_id=pid,
                agent1=a1,
                agent2=a2_two,
                render_quality="zero_cost_studio",
                enable_foley_sfx=False,
                use_ai_thumbnail=False,
                config=cfg,
                db=self.db,
            )

        self.assertEqual(len(captured_tj), 1)
        self.assertEqual((captured_tj[0]["width"], captured_tj[0]["height"]), (1080, 1920))
        self.assertIn(captured_tj[0]["style_id"], TUTORIAL_NON_ROBLOX_STYLES)
        self.assertEqual(out.video_format, "short_only")
        self.assertEqual(out.video_16x9_path, "", "Short-only pipeline MUST skip creating a 16:9 horizontal video")
        self.assertTrue(Path(out.video_9x16_shorts_path).exists())
        self.assertTrue(Path(out.thumbnail_9x16_path).exists())
        with Image.open(out.thumbnail_9x16_path) as im_cov:
            self.assertEqual(im_cov.size, (1080, 1920))

        # Verify output MP4 is genuinely vertical 1080x1920 via ffmpeg stream inspection
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        probe = subprocess.run([ffmpeg_exe, "-i", out.video_9x16_shorts_path], capture_output=True, text=True)
        self.assertIn("1080x1920", probe.stderr, f"Expected native 1080x1920 vertical Short, ffmpeg info:\n{probe.stderr[-500:]}")

    def test_motion_canvas_2d_renders_landscape_portrait_motion_gate_and_custom_fallback(self) -> None:
        # 1. Verify Finance & Tech recommend motion_canvas_2d and consecutive scenes vary motion_variant
        self.assertEqual(auto_recommend_threejs_style("Personal Finance & Investing"), "motion_canvas_2d")
        self.assertEqual(auto_recommend_threejs_style("AI & Future Tech"), "motion_canvas_2d")

        a1_f, a2_f = self._sample_project(niche="Personal Finance & Investing", topic="How Compound Interest Builds Wealth")
        prev_mv = ""
        seen_mvs = []
        for sc in a2_f.scenes[:4]:
            bp = plan_threejs_scene_blueprint(
                sc,
                a1_f,
                style_id="motion_canvas_2d",
                use_ai_director=False,
                prev_motion_variant=prev_mv,
            )
            self.assertEqual(bp["style_id"], "motion_canvas_2d")
            self.assertTrue(bp["no_roblox_characters"])
            self.assertEqual(bp["characters"], [])
            mv = bp["motion_variant"]
            self.assertNotEqual(mv, prev_mv, "Consecutive scenes must not repeat identical motion_variant")
            seen_mvs.append(mv)
            prev_mv = mv

        # 2. Real Chrome Canvas render in 16:9 Landscape (circuit_poynting_field)
        out_16 = self.root / "motion_circuit_16x9.mp4"
        prev_16 = self.root / "motion_circuit_16x9.png"
        render_threejs_scene_clip(
            {
                "style_id": "topperslab_edu_3d",
                "motion_variant": "circuit_poynting_field",
                "motion_data": {
                    "headline": "POYNTING ENERGY FIELD",
                    "subline": "ELECTROMAGNETIC FLOW",
                    "equation": "S = (1/μ₀) E × B",
                },
                "no_roblox_characters": True,
                "show_presenter": False,
            },
            out_16,
            preview_png=prev_16,
            width=640,
            height=360,
            fps=12,
            duration_sec=3.0,
        )
        self.assertTrue(out_16.exists() and out_16.stat().st_size > 15000)
        self.assertTrue(prev_16.exists())
        ev_16 = json.loads(out_16.with_suffix(".events.json").read_text(encoding="utf-8"))
        self.assertTrue(ev_16["used_motion_canvas"])
        self.assertTrue(ev_16["motion_metrics"]["ok"])
        self.assertGreater(ev_16["motion_metrics"]["motionChangedPct"], 4.0)
        self.assertGreaterEqual(len(ev_16["sfx_events"]), 4)

        # Verify actual decoded MP4 frames exhibit real visible motion (not a static diagram!)
        ff_exe = imageio_ffmpeg.get_ffmpeg_exe()
        fr_a = self.root / "mc_t04.png"
        fr_b = self.root / "mc_t24.png"
        subprocess.run([ff_exe, "-y", "-ss", "0.4", "-i", str(out_16), "-frames:v", "1", str(fr_a)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run([ff_exe, "-y", "-ss", "2.4", "-i", str(out_16), "-frames:v", "1", str(fr_b)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        diff_mean = float(np.abs(np.asarray(Image.open(fr_a), dtype=np.float32) - np.asarray(Image.open(fr_b), dtype=np.float32)).mean())
        self.assertGreater(diff_mean, 5.0, f"Expected real frame-to-frame motion in Motion Canvas MP4, got diff={diff_mean}")

        # 3. Real Chrome Canvas render in 9:16 Portrait Shorts (finance_growth_curve)
        out_9 = self.root / "motion_finance_9x16.mp4"
        prev_9 = self.root / "motion_finance_9x16.png"
        render_threejs_scene_clip(
            {
                "style_id": "motion_canvas_2d",
                "motion_variant": "finance_growth_curve",
                "motion_data": {
                    "headline": "COMPOUND GROWTH ENGINE",
                    "subline": "$500/MO AT 10% FOR 30 YEARS",
                    "equation": "A = P(1 + r)^t",
                },
                "no_roblox_characters": True,
            },
            out_9,
            preview_png=prev_9,
            width=360,
            height=640,
            fps=12,
            duration_sec=2.5,
        )
        self.assertTrue(out_9.exists() and out_9.stat().st_size > 12000)
        with Image.open(prev_9) as im9:
            self.assertEqual(im9.size, (360, 640))
        ev_9 = json.loads(out_9.with_suffix(".events.json").read_text(encoding="utf-8"))
        self.assertTrue(ev_9["used_motion_canvas"])
        self.assertTrue(ev_9["motion_metrics"]["ok"])

        # 4. Motion Verification Gate MUST reject a frozen/static custom_canvas_js and auto-fallback!
        out_static = self.root / "motion_static_fallback.mp4"
        render_threejs_scene_clip(
            {
                "style_id": "motion_canvas_2d",
                "motion_variant": "myth_vs_truth",
                "custom_canvas_js": """
                    return function(ctx, W, H, t, u) {
                        ctx.fillStyle = '#0c1830';
                        ctx.fillRect(0, 0, W, H);
                        ctx.fillStyle = '#38bdf8';
                        ctx.fillRect(W * 0.25, H * 0.25, W * 0.5, H * 0.5);
                    };
                """,
            },
            out_static,
            width=480,
            height=270,
            fps=10,
            duration_sec=2.0,
        )
        ev_static = json.loads(out_static.with_suffix(".events.json").read_text(encoding="utf-8"))
        self.assertTrue(ev_static["used_motion_canvas"])
        self.assertFalse(ev_static["used_custom_canvas"], "Frozen custom_canvas_js must be rejected by motion gate")
        self.assertEqual(ev_static["custom_fallback_reason"], "low_motion")
        self.assertTrue(ev_static["motion_metrics"]["ok"], "Fallback built-in motion scene must pass motion gate")

        # 5. Genuinely animated custom_canvas_js with custom emitSfx cues MUST pass gate & emit exact SFX timestamps!
        out_custom = self.root / "motion_custom_ok.mp4"
        render_threejs_scene_clip(
            {
                "style_id": "motion_canvas_2d",
                "custom_canvas_js": """
                    helpers.emitSfx(0.25, 'switch_snap', 0.92, true);
                    helpers.emitSfx(0.70, 'power_bloom', 0.95, true);
                    return function(ctx, W, H, t, u) {
                        helpers.drawStudioBackdrop(ctx, W, H, t, '#00d4aa');
                        const x = helpers.lerp(W * 0.12, W * 0.88, helpers.easeInOutCubic(u));
                        const r = helpers.lerp(18, 56, helpers.easeOutCubic(u));
                        helpers.drawGlowCircle(ctx, x, H * 0.5, r, '#fde047', 1.0, r * 2.8);
                    };
                """,
            },
            out_custom,
            width=480,
            height=270,
            fps=10,
            duration_sec=2.0,
        )
        ev_custom = json.loads(out_custom.with_suffix(".events.json").read_text(encoding="utf-8"))
        self.assertTrue(ev_custom["used_custom_canvas"], f"Valid animated custom JS should pass gate: {ev_custom}")
        self.assertEqual(ev_custom["custom_fallback_reason"], "")
        self.assertTrue(ev_custom["motion_metrics"]["ok"])
        sfx_names = [e["sfx"] for e in ev_custom["sfx_events"]]
        self.assertEqual(sfx_names, ["switch_snap", "power_bloom"])
        self.assertAlmostEqual(ev_custom["sfx_events"][0]["t"], 0.5, places=2)
        self.assertAlmostEqual(ev_custom["sfx_events"][1]["t"], 1.4, places=2)

    def test_animation_synced_events_foley_sample_accuracy_and_agent3_priority(self) -> None:
        import wave
        from backend.agent3_media_composer import run_agent3_media_pipeline
        from render_engine.foley_sfx import SAMPLE_RATE, synthesize_synced_events_foley

        def _window_rms(wav_p: Path, t0: float, t1: float) -> float:
            with wave.open(str(wav_p), "rb") as wf:
                raw = wf.readframes(wf.getnframes())
            arr = np.frombuffer(raw, dtype="<i2").astype(np.float64)
            i0 = max(0, int(round(t0 * SAMPLE_RATE)))
            i1 = min(arr.size, int(round(t1 * SAMPLE_RATE)))
            seg = arr[i0:i1]
            return float(np.sqrt(np.mean(seg * seg))) if seg.size else 0.0

        # 1. Exact 1:1 timestamp accuracy check
        ev_json = self.root / "scene_001_threejs.events.json"
        ev_json.write_text(
            json.dumps(
                {
                    "duration_sec": 3.0,
                    "fps": 24,
                    "used_motion_canvas": True,
                    "sfx_events": [
                        {"t": 0.50, "sfx": "switch_snap", "gain": 0.95},
                        {"t": 1.60, "sfx": "stamp_slam", "gain": 1.00},
                        {"t": 2.40, "sfx": "chime", "gain": 0.85},
                    ],
                }
            ),
            encoding="utf-8",
        )
        wav_exact = self.root / "foley_exact.wav"
        res = synthesize_synced_events_foley(ev_json, wav_exact, target_duration_sec=3.0, scene_index=1)
        self.assertIsNotNone(res)
        self.assertGreater(_window_rms(wav_exact, 0.50, 0.60), 1200.0, "Expected crisp switch_snap burst at t=0.50s")
        self.assertGreater(_window_rms(wav_exact, 1.60, 1.75), 2500.0, "Expected punchy stamp_slam burst at t=1.60s")
        self.assertGreater(_window_rms(wav_exact, 2.40, 2.55), 1200.0, "Expected chime burst at t=2.40s")
        self.assertLess(_window_rms(wav_exact, 0.05, 0.42), 25.0, "Quiet window before first event must be silent")
        self.assertLess(_window_rms(wav_exact, 1.05, 1.50), 25.0, "Quiet window between events must be silent")

        # 2. Time-stretch alignment (src_dur=2.0 -> target_dur=3.0 => 1.5x stretch, so t_src=1.0 lands at t_out=1.50s)
        ev_stretch = self.root / "stretch.events.json"
        ev_stretch.write_text(
            json.dumps({"duration_sec": 2.0, "fps": 24, "sfx_events": [{"t": 1.00, "sfx": "stamp_slam", "gain": 1.0}]}),
            encoding="utf-8",
        )
        wav_stretch = self.root / "foley_stretch.wav"
        synthesize_synced_events_foley(ev_stretch, wav_stretch, target_duration_sec=3.0, scene_index=2)
        self.assertLess(_window_rms(wav_stretch, 0.95, 1.15), 25.0, "Stretched clip must NOT fire early at unstretched t=1.0s")
        self.assertGreater(_window_rms(wav_stretch, 1.50, 1.68), 2500.0, "Stretched clip MUST fire at exact warped t=1.50s")

        # 3. Trim alignment (src_dur=4.0 -> target_dur=3.0 => 1.0x speed trim, so t_src=1.0 stays at t_out=1.00s)
        ev_trim = self.root / "trim.events.json"
        ev_trim.write_text(
            json.dumps({"duration_sec": 4.0, "fps": 24, "sfx_events": [{"t": 1.00, "sfx": "stamp_slam", "gain": 1.0}]}),
            encoding="utf-8",
        )
        wav_trim = self.root / "foley_trim.wav"
        synthesize_synced_events_foley(ev_trim, wav_trim, target_duration_sec=3.0, scene_index=3)
        self.assertLess(_window_rms(wav_trim, 0.70, 0.88), 25.0, "Trimmed clip must NOT compress timestamp early")
        self.assertGreater(_window_rms(wav_trim, 1.00, 1.18), 2500.0, "Trimmed clip MUST fire at exact 1.0x t=1.00s")

        # 4. Agent 3 Stage 4 automatically picks `.events.json` as Priority 1 when enable_foley_sfx=True
        a1_t, a2_t = self._sample_project(niche="Science & Space", topic="How Electricity Travels")
        custom_clip = self.root / "scene_001_threejs.mp4"
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        subprocess.run(
            [
                ffmpeg_exe, "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=3.0:r=24",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(custom_clip),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.assertGreater(custom_clip.stat().st_size, 16384)
        # Note: ev_json already lives right beside custom_clip as scene_001_threejs.events.json!
        a2_one = a2_t.model_copy(
            update={
                "total_scenes": 1,
                "total_estimated_duration_sec": 3.0,
                "scenes": [
                    a2_t.scenes[0].model_copy(
                        update={
                            "duration_sec": 3.0,
                            "asset_mode": "custom_upload",
                            "custom_asset_path": str(custom_clip),
                        }
                    )
                ],
            }
        )
        cfg = OmniStudioConfig(projects_dir=self.root / "projects", gemini_api_key="")
        self.db.create_project(
            topic=a1_t.topic,
            niche=a1_t.niche,
            language_tone=a1_t.language_tone,
            target_minutes=1.0,
            project_id="proj_ev_sfx",
        )

        def _write_wav(path: Path, dur: float = 3.0) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(24000)
                wf.writeframes(b"\x00\x00" * int(24000 * dur))

        def _fake_tts(text, ssml_voice_cues, out_wav, **kwargs):
            _write_wav(Path(out_wav), 3.0)
            return Path(out_wav), 3.0, "mock_tts"

        def _fake_thumb(out_path, **kwargs):
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (1280, 720), (9, 19, 36)).save(out_path, format="PNG")
            return Path(out_path), "mock_thumb"

        def _fake_bgm(out_wav, **kwargs):
            _write_wav(Path(out_wav), 3.5)
            Path(out_wav).with_suffix(".engine.txt").write_text("mock_bgm", encoding="utf-8")
            return Path(out_wav)

        with (
            patch("backend.agent3_media_composer.synthesize_scene_voiceover", side_effect=_fake_tts),
            patch("backend.agent3_media_composer.generate_high_ctr_thumbnail", side_effect=_fake_thumb),
            patch("backend.agent3_media_composer.generate_niche_bgm_stem", side_effect=_fake_bgm),
            patch("backend.agent3_media_composer.synthesize_synced_events_foley", wraps=synthesize_synced_events_foley) as spy_ev_foley,
            patch("backend.agent3_media_composer.synthesize_scene_foley_fallback") as mock_fallback_foley,
        ):
            out_ev = run_agent3_media_pipeline(
                project_id="proj_ev_sfx",
                agent1=a1_t,
                agent2=a2_one,
                render_quality="zero_cost_studio",
                enable_foley_sfx=True,
                use_ai_thumbnail=False,
                config=cfg,
                db=self.db,
            )

        self.assertEqual(spy_ev_foley.call_count, 1, "Agent 3 Stage 4 MUST invoke synthesize_synced_events_foley as Priority 1")
        mock_fallback_foley.assert_not_called()
        jobs_map = {j["job_id"]: j["message"] for j in self.db.get_project_jobs("proj_ev_sfx")}
        self.assertIn("frame-synced animation SFX mixed (1 scene(s))", jobs_map.get("proj_ev_sfx_bgm_mix", ""))
        self.assertTrue(Path(out_ev.video_16x9_path).exists())


if __name__ == "__main__":
    unittest.main()

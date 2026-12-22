import inspect
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.agent3_media_composer import run_agent3_media_pipeline
from backend.agent4_youtube_publisher import (
    resolve_guaranteed_short_title,
    run_agent4_youtube_publish,
)
from backend.schemas import Agent2Output, SceneClipSpec
from backend.zero_cost_studio import (
    _select_highlight_windows,
    extract_viral_shorts_from_long_video,
)
from storage.db import OmniDatabase


class TestSidebarAndShortsUpgrades(unittest.TestCase):
    def test_sidebar_excludes_published_and_channel_archive_includes_them(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = OmniDatabase(Path(tmp) / "test_sidebar.db")

            # Active projects (should appear in left sidebar)
            p_draft = db.create_project(
                topic="Active Draft Video",
                niche="Tech",
                language_tone="English (US)",
                target_minutes=6.0,
                target_channel_id="UC_CORE",
                target_channel_title="THE CORE ARC",
            )
            p_ready = db.create_project(
                topic="Rendered Ready Video",
                niche="Religious & Devotional",
                language_tone="Hindi",
                target_minutes=6.0,
                target_channel_id="UC_DHARMA",
                target_channel_title="DharmaGatha (धर्मगाथा)",
            )
            db.update_project_stage(p_ready, current_step=4, status="step3_rendered")

            # Published projects across two channels (should NOT appear in sidebar, SHOULD appear in each channel)
            p_pub_dharma = db.create_project(
                topic="महादेव नीलकंठ कथा",
                niche="Religious & Devotional",
                language_tone="Hindi",
                target_minutes=6.0,
                target_channel_id="UC_DHARMA",
                target_channel_title="DharmaGatha (धर्मगाथा)",
            )
            db.update_project_stage(
                p_pub_dharma,
                current_step=4,
                status="Published",
                youtube_video_id="vid_dharma_1",
                youtube_url="https://www.youtube.com/watch?v=vid_dharma_1",
            )
            db.upsert_publish_record(
                record_id="pub_1",
                project_id=p_pub_dharma,
                title="महादेव नीलकंठ कथा #Shorts",
                privacy_status="public",
                video_id="sh_dharma_1",
                watch_url="https://www.youtube.com/shorts/sh_dharma_1",
                studio_url="https://studio.youtube.com/video/sh_dharma_1/edit",
                upload_progress_pct=100,
                status="Published (Short)",
            )

            p_pub_core = db.create_project(
                topic="Post-Quantum RSA #Shorts",
                niche="Tech",
                language_tone="English (US)",
                target_minutes=0.75,
                video_format="short_only",
                target_channel_id="UC_CORE",
                target_channel_title="THE CORE ARC",
            )
            db.update_project_stage(p_pub_core, current_step=4, status="Published")
            db.upsert_publish_record(
                record_id="pub_2",
                project_id=p_pub_core,
                title="Post-Quantum RSA #Shorts",
                privacy_status="public",
                video_id="sh_core_1",
                watch_url="https://www.youtube.com/shorts/sh_core_1",
                studio_url="https://studio.youtube.com/video/sh_core_1/edit",
                upload_progress_pct=100,
                status="Published (Short)",
            )

            active = db.list_active_projects(limit=25)
            active_ids = {p["id"] for p in active}
            self.assertEqual(active_ids, {p_draft, p_ready})
            self.assertNotIn(p_pub_dharma, active_ids)
            self.assertNotIn(p_pub_core, active_ids)

            dharma_arch = db.list_published_projects_for_channel("UC_DHARMA", channel_title="DharmaGatha (धर्मगाथा)")
            self.assertEqual([p["id"] for p in dharma_arch], [p_pub_dharma])
            self.assertEqual(dharma_arch[0]["published_long_url"], "https://www.youtube.com/watch?v=vid_dharma_1")
            self.assertEqual(len(dharma_arch[0]["published_short_urls"]), 1)

            core_arch = db.list_published_projects_for_channel("UC_CORE", channel_title="THE CORE ARC")
            self.assertEqual([p["id"] for p in core_arch], [p_pub_core])
            self.assertEqual(core_arch[0]["published_short_urls"][0]["url"], "https://www.youtube.com/shorts/sh_core_1")

    def test_guaranteed_short_title_never_empty_or_untitled(self) -> None:
        # Empty / generic / Untitled Video / @shorts typo all resolve cleanly
        self.assertEqual(
            resolve_guaranteed_short_title("", fallback_title="The 4 New 2027 IRS Rules", topic="IRS Rules"),
            "The 4 New 2027 IRS Rules #Shorts",
        )
        self.assertEqual(
            resolve_guaranteed_short_title("Untitled Video", fallback_title="How Stripe Prevents Double Charges"),
            "How Stripe Prevents Double Charges #Shorts",
        )
        self.assertEqual(
            resolve_guaranteed_short_title("Detail Short #01 — Scene 4", fallback_title="Inside 2nm Chips"),
            "Inside 2nm Chips #Shorts",
        )
        self.assertEqual(
            resolve_guaranteed_short_title("The Copper Wall @shorts"),
            "The Copper Wall #Shorts",
        )
        long_title = "A" * 120
        res_long = resolve_guaranteed_short_title(long_title)
        self.assertLessEqual(len(res_long), 100)
        self.assertTrue(res_long.endswith("#Shorts"))

    def test_agent4_publish_short_recovers_blank_title_from_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = OmniDatabase(Path(tmp) / "test_pub_title.db")
            pid = db.create_project(
                topic="The 4 New 2027 IRS Retirement Rules",
                niche="Finance",
                language_tone="English (US)",
                target_minutes=0.75,
                video_format="short_only",
                target_channel_id="UC_MACRO",
                target_channel_title="MacroCurve Finance",
            )
            db.update_project_stage(
                pid,
                current_step=3,
                status="step3_rendered",
                agent1_data={
                    "selected_title": "4 New 2027 IRS Retirement Rules Starting Next Week",
                    "title_options": ["4 New 2027 IRS Retirement Rules Starting Next Week"],
                },
            )
            mp4 = Path(tmp) / "short.mp4"
            mp4.write_bytes(b"\x00" * 32000)

            captured_bodies = []

            def _fake_upload(creds, vpath, upload_body, on_progress):
                captured_bodies.append(upload_body)
                return "yt_short_999"

            with (
                patch(
                    "backend.agent4_youtube_publisher.get_valid_youtube_credentials",
                    return_value=(MagicMock(), {"channel_id": "UC_MACRO", "channel_title": "MacroCurve Finance"}),
                ),
                patch(
                    "backend.agent4_youtube_publisher._resumable_upload_via_googleapiclient",
                    side_effect=_fake_upload,
                ),
            ):
                out = run_agent4_youtube_publish(
                    pid,
                    video_path=mp4,
                    thumbnail_path=None,
                    title="",  # Blank title submitted — MUST NEVER become "Untitled Video"!
                    description="Watch closely!",
                    exact_chapters_text="",
                    tags=["IRS", "retirement"],
                    privacy_status="private",
                    channel_id="UC_MACRO",
                    is_short=True,
                    db=db,
                )

            self.assertEqual(out.title, "4 New 2027 IRS Retirement Rules Starting Next Week #Shorts")
            self.assertEqual(captured_bodies[0]["snippet"]["title"], "4 New 2027 IRS Retirement Rules Starting Next Week #Shorts")
            # Also confirm short_only project persisted its watch_url on projects row
            proj_after = db.get_project(pid)
            assert proj_after is not None
            self.assertEqual(proj_after["youtube_url"], "https://www.youtube.com/shorts/yt_short_999")

    def test_default_three_shorts_and_distinct_detail_chapters(self) -> None:
        # 1. Pipeline defaults MUST be 2 Detail Shorts (+ 1 Hook Short = 3 Shorts total)
        sig_a3 = inspect.signature(run_agent3_media_pipeline)
        self.assertEqual(sig_a3.parameters["extra_shorts_count"].default, 2)
        sig_ex = inspect.signature(extract_viral_shorts_from_long_video)
        self.assertEqual(sig_ex.parameters["num_shorts"].default, 2)

        # 2. _select_highlight_windows MUST pick 2 DISTINCT chapter titles even when Climax has 2 scenes in the same chapter
        scenes = [
            SceneClipSpec(
                scene_index=1,
                beat_phase="Visual_Hook_0_45s",
                chapter_label="The Opening Shock",
                duration_sec=10.0,
                visual_prompt_veo_omni="Cinematic aerial view of semiconductor wafer fab glowing at dusk",
                voiceover_text="Hook narration line.",
            ),
            SceneClipSpec(
                scene_index=2,
                beat_phase="Core_Act",
                chapter_label="How CoWoS Packaging Actually Works",
                duration_sec=12.0,
                visual_prompt_veo_omni="Clean isometric 3D diagram of CoWoS silicon interposer and HBM stacks",
                voiceover_text="Here is how CoWoS silicon interposers connect HBM stacks.",
            ),
            SceneClipSpec(
                scene_index=3,
                beat_phase="Core_Act",
                chapter_label="Scene 3",  # generic label — should clean via on_screen_callout
                duration_sec=12.0,
                visual_prompt_veo_omni="High-contrast diagram of ASML EUV 13.5nm laser lithography mirror",
                voiceover_text="ASML EUV lithography uses 13.5 nanometer light.",
                on_screen_callout="ASML 13.5nm EUV Laser Mirror",
            ),
            SceneClipSpec(
                scene_index=4,
                beat_phase="Climax_Aha",
                chapter_label="The $50B Monopoly Wall",
                duration_sec=12.0,
                visual_prompt_veo_omni="Animated world supply chain chokepoint map between Taiwan and US",
                voiceover_text="Climax part 1 narration.",
            ),
            SceneClipSpec(
                scene_index=5,
                beat_phase="Micro_Retention_Loop",
                chapter_label="The $50B Monopoly Wall",  # duplicate chapter!
                duration_sec=12.0,
                visual_prompt_veo_omni="Animated bar chart showing 50 billion dollar fab construction costs",
                voiceover_text="Climax part 2 narration.",
            ),
        ]
        a2 = Agent2Output(
            topic="Nvidia TSMC Monopoly",
            niche="Documentary",
            language_tone="English (US)",
            total_scenes=len(scenes),
            total_estimated_duration_sec=sum(s.duration_sec for s in scenes),
            scenes=scenes,
        )
        wins = _select_highlight_windows(
            300.0,
            2,
            35.0,
            agent2=a2,
            skip_opening_sec=18.0,
            fallback_topic="Nvidia TSMC Monopoly",
        )
        self.assertEqual(len(wins), 2)
        self.assertNotEqual(wins[0][2].lower(), wins[1][2].lower())
        self.assertNotIn("scene ", wins[0][2].lower())
        self.assertNotIn("scene ", wins[1][2].lower())


if __name__ == "__main__":
    unittest.main()

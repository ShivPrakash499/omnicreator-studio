"""Streamlit AppTest end-to-end UI smoke tests across Steps 0–4, Channel Branding, Calendar & Thumbnail Studio."""

from __future__ import annotations

import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from streamlit.testing.v1 import AppTest

import storage.db as db_mod
import worker as worker_mod
from backend.schemas import Agent1Output, Agent2Output, Agent3Output, SceneClipSpec, StoryboardBeat
from storage.db import OmniDatabase


class AppUISmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        import streamlit as st

        # Prime Streamlit's one-time secrets parser first so it cannot overwrite test env vars during Test #1
        try:
            _ = list(st.secrets.keys())
        except Exception:
            pass

        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.prev_singleton = db_mod._DB_SINGLETON
        self.prev_worker = worker_mod._WORKER_SINGLETON
        self.prev_pin = os.environ.get("STUDIO_LOCK_PIN")
        self.prev_db_path = os.environ.get("OMNI_DB_PATH")
        self.prev_disable_gcs = os.environ.get("OMNI_DISABLE_CLOUD_SYNC")

        os.environ["STUDIO_LOCK_PIN"] = "9999"
        os.environ["OMNI_DB_PATH"] = str(self.root / "ui_smoke.db")
        os.environ["OMNI_DISABLE_CLOUD_SYNC"] = "1"
        self.tmp_db = OmniDatabase(self.root / "ui_smoke.db")
        db_mod._DB_SINGLETON = self.tmp_db
        worker_mod._WORKER_SINGLETON = None

        # Stamp on-disk mtimes for local modules so app._reload_stale_local_modules() skips reloading patched modules
        for mname in (
            "backend.schemas",
            "backend.config",
            "backend.renderers.ai_video",
            "storage.db",
            "storage.cloud_sync",
            "storage.gdrive_sync",
            "backend.flow_mcp_bridge",
            "backend.zero_cost_studio",
            "backend.threejs_video_engine",
            "backend.reel_miner",
            "backend.channel_calendar",
            "backend.series_engine",
            "render_engine.foley_sfx",
            "render_engine.audio_mixer",
            "render_engine.motion_graphics",
            "render_engine.subtitle_engine",
            "render_engine.thumbnail_studio",
            "backend.agent1_seo_storyboard",
            "backend.agent2_scene_scripter",
            "backend.agent3_media_composer",
            "backend.agent4_youtube_publisher",
            "backend.channel_blueprints",
            "backend.channel_batch_runner",
            "backend.trend_researcher",
            "backend.multilang_dubbing",
            "backend.hybrid_video_router",
            "backend.meta_publisher",
            "backend.global_localization",
            "backend.publish_all",
            "backend.studio_dub_uploader",
        ):
            mod = importlib.import_module(mname)
            mfile = Path(getattr(mod, "__file__", "") or "")
            if mfile.exists():
                setattr(mod, "_OMNI_LOADED_MTIME", mfile.stat().st_mtime)

    def tearDown(self) -> None:
        db_mod._DB_SINGLETON = self.prev_singleton
        worker_mod._WORKER_SINGLETON = self.prev_worker
        for env_k, prev_v in (
            ("STUDIO_LOCK_PIN", self.prev_pin),
            ("OMNI_DB_PATH", self.prev_db_path),
            ("OMNI_DISABLE_CLOUD_SYNC", self.prev_disable_gcs),
        ):
            if prev_v is None:
                os.environ.pop(env_k, None)
            else:
                os.environ[env_k] = prev_v
        self.tmpdir.cleanup()

    def _build_sample_outputs(self) -> tuple[dict, dict, dict]:
        beats = [
            StoryboardBeat(
                beat_id=i,
                phase=ph,
                beat_title=f"Beat {i}",
                start_sec=(i - 1) * 12.0,
                duration_sec=12.0,
                narrative_summary=f"Detailed narrative summary for beat {i} covering core story progression.",
                visual_direction=f"Dramatic wide shot {i} with warm cinematic rim lighting.",
            )
            for i, ph in enumerate(
                ["Visual_Hook_0_45s", "Core_Act", "Micro_Retention_Loop", "Climax_Aha", "Outro_CTA"],
                start=1,
            )
        ]
        a1 = Agent1Output(
            topic="Ancient Mystery of Mount Kailash",
            niche="Stories & Mysteries",
            language_tone="Hinglish (Spirited Indian Mentor)",
            target_duration_minutes=6.0,
            title_options=["Title One Hook", "Title Two Hook", "Title Three Hook"],
            selected_title="Ancient Mystery of Mount Kailash Explained",
            seo_description="Full documentary deep dive into Mount Kailash.",
            tags=[f"tag{i}" for i in range(1, 22)],
            storyboard_beats=beats,
            hook_script_0_45s="Kya aap jaante hain Mount Kailash par koi kyun nahi chadh paaya?",
            climax_misconception_aha="Sabse bada raaz iski symmetry aur energy field mein chhupa hai.",
            outro_cta_script="Channel ko subscribe karein aur bell icon zaroor dabayein.",
            short_hook_script="Mount Kailash par aaj tak koi kyun nahi chadh paaya? Aakhri 5 second miss mat karna!",
            thumbnail_hook_headline="IMPOSSIBLE PEAK!",
            thumbnail_badge_label="MYSTERY",
            thumbnail_graphic_concept="Glowing golden temple silhouette beneath starlit Himalayan peak",
        )
        scenes = [
            SceneClipSpec(
                scene_index=idx,
                beat_phase="Core_Act",
                chapter_label=f"Chapter {idx}",
                start_sec=(idx - 1) * 10.0,
                duration_sec=10.0,
                asset_mode="ai_video",
                visual_prompt_veo_omni=f"Cinematic documentary visual scene {idx} of Himalayan peak at golden hour.",
                voiceover_text=f"Scene {idx} narration explaining the fascinating mystery behind this sacred mountain.",
            )
            for idx in range(1, 7)
        ]
        a2 = Agent2Output(
            topic=a1.topic,
            niche=a1.niche,
            language_tone=a1.language_tone,
            total_scenes=len(scenes),
            total_estimated_duration_sec=60.0,
            chapters_markdown="00:00 Intro",
            scenes=scenes,
        )

        thumb_p = self.root / "thumb_16x9.png"
        Image.new("RGB", (640, 360), (20, 40, 90)).save(thumb_p, format="PNG")
        proj_dir = self.root / "proj_smoke"
        proj_dir.mkdir(parents=True, exist_ok=True)
        a3 = Agent3Output(
            project_dir=str(proj_dir),
            video_16x9_path=str(proj_dir / "missing_long.mp4"),
            video_9x16_shorts_path=str(proj_dir / "missing_short.mp4"),
            thumbnail_16x9_path=str(thumb_p),
            ass_subtitles_16x9_path=str(proj_dir / "subs_16x9.ass"),
            ass_subtitles_9x16_path=str(proj_dir / "subs_9x16.ass"),
            bgm_stem_path=str(proj_dir / "bgm.wav"),
            final_duration_sec=60.0,
            shorts_duration_sec=15.0,
            short_hook_script=a1.short_hook_script,
            scene_count_rendered=6,
            exact_chapters_text="00:00 Intro",
        )
        return a1.model_dump(), a2.model_dump(), a3.model_dump()

    def test_steps_0_to_4_and_branding_calendar_ui_smoke(self) -> None:
        mock_ch = [{"channel_id": "UC_TEST_UI_SMOKE", "channel_title": "Test Smoke Channel", "source": "mock"}]
        a1_d, a2_d, a3_d = self._build_sample_outputs()
        self.tmp_db.create_project(
            topic=a1_d["topic"],
            niche=a1_d["niche"],
            language_tone=a1_d["language_tone"],
            target_minutes=6.0,
            project_id="proj_ui_smoke",
        )
        self.tmp_db.update_project_stage("proj_ui_smoke", current_step=0, agent1_data=a1_d, agent2_data=a2_d, agent3_data=a3_d)

        with (
            patch("storage.db.get_db", return_value=self.tmp_db),
            patch("backend.agent4_youtube_publisher.list_connected_youtube_channels", return_value=mock_ch),
            patch("backend.agent4_youtube_publisher.list_user_youtube_playlists", return_value=[]),
            patch("backend.agent4_youtube_publisher.get_valid_youtube_credentials", return_value=(None, "mock offline")),
        ):
            app_path = str(Path(__file__).resolve().parent.parent / "app.py")
            at = AppTest.from_file(app_path, default_timeout=45)
            at.run()
            self.assertEqual(len(at.exception), 0, f"Lock screen raised: {at.exception}")

            # Unlock Studio
            at.text_input(key="omni_pin_input").set_value("9999")
            unlock_btns = [b for b in at.button if "Unlock Studio" in (b.label or "")]
            self.assertTrue(unlock_btns, "Unlock button not found")
            unlock_btns[0].click().run()
            self.assertEqual(len(at.exception), 0, f"Step 0 after unlock raised: {at.exception}")

            # Verify all Channel Branding Generate + Per-Section Update buttons & Avatar checkbox are present
            expected_btn_keys = [
                "ch_brand_gen_all_UC_TEST_UI_SMOKE",
                "ch_pic_gen_nb_UC_TEST_UI_SMOKE",
                "ch_pic_upd_UC_TEST_UI_SMOKE",
                "ch_ban_gen_nb_UC_TEST_UI_SMOKE",
                "ch_ban_upd_yt_UC_TEST_UI_SMOKE",
                "ch_niche_gen_UC_TEST_UI_SMOKE",
                "ch_meta_upd_UC_TEST_UI_SMOKE",
                "ch_desc_gen_UC_TEST_UI_SMOKE",
                "ch_desc_upd_yt_UC_TEST_UI_SMOKE",
                "ch_kw_gen_UC_TEST_UI_SMOKE",
                "ch_kw_upd_yt_UC_TEST_UI_SMOKE",
            ]
            btn_by_key = {b.key: b for b in at.button if b.key}
            for gk in expected_btn_keys:
                self.assertIn(gk, btn_by_key, f"Missing branding button: {gk}")
            chk_keys = {c.key for c in at.checkbox if c.key}
            self.assertIn("ch_use_avatar_UC_TEST_UI_SMOKE", chk_keys, "Missing Use My Avatar checkbox on Step 0")

            import io as _io_smoke

            buf_png = _io_smoke.BytesIO()
            Image.new("RGB", (64, 64), (10, 180, 140)).save(buf_png, format="PNG")
            sample_png_bytes = buf_png.getvalue()
            mock_pack = {
                "recommended_niche": "Education",
                "description": "Generated bio via Gemini 4 Carbon for weekly 3D explainers.",
                "keywords": '"test smoke channel" "3d education" "shorts"',
                "profile_pic_prompt": "Crisp 1:1 3D emblem",
                "banner_prompt": "Crisp 2560x1440 banner",
                "model_used": "gemini-4-carbon",
            }
            with (
                patch("backend.channel_calendar.generate_channel_branding_copy", return_value=mock_pack),
                patch("render_engine.thumbnail_studio._call_ai_image_generation", return_value=(sample_png_bytes, "vertex(gemini-3-pro-image)")),
            ):
                # Click Individual Bio Generate button
                [b for b in at.button if b.key == "ch_desc_gen_UC_TEST_UI_SMOKE"][0].click().run()
                self.assertEqual(len(at.exception), 0, f"Bio Generate raised: {at.exception}")
                self.assertIn("Gemini 4 Carbon", (self.tmp_db.get_channel_profile("UC_TEST_UI_SMOKE") or {}).get("description", ""))

                # Click Full Brand Kit Generate button (Niche + Bio + Keywords + 800x800 Avatar + 2560x1440 Banner)
                [b for b in at.button if b.key == "ch_brand_gen_all_UC_TEST_UI_SMOKE"][0].click().run()
                self.assertEqual(len(at.exception), 0, f"Full Brand Kit Generate raised: {at.exception}")
                prof_after = self.tmp_db.get_channel_profile("UC_TEST_UI_SMOKE") or {}
                self.assertEqual(prof_after.get("default_niche"), "Education")
                self.assertTrue(Path(prof_after.get("profile_pic_path", "")).exists())
                self.assertTrue(Path(prof_after.get("banner_path", "")).exists())

                # Click per-section Update buttons cleanly (Bio, Keywords, Niche/Country, Banner)
                for upd_k in (
                    "ch_meta_upd_UC_TEST_UI_SMOKE",
                    "ch_desc_upd_yt_UC_TEST_UI_SMOKE",
                    "ch_kw_upd_yt_UC_TEST_UI_SMOKE",
                    "ch_ban_upd_yt_UC_TEST_UI_SMOKE",
                    "ch_pic_upd_UC_TEST_UI_SMOKE",
                ):
                    [b for b in at.button if b.key == upd_k][0].click().run()
                    self.assertEqual(len(at.exception), 0, f"Per-section update {upd_k} raised: {at.exception}")

            # Save Channel Branding locally
            brand_save_btns = [b for b in at.button if b.key == "ch_brand_save_UC_TEST_UI_SMOKE"]
            self.assertTrue(brand_save_btns, "Channel Branding Save button missing")
            brand_save_btns[0].click().run()
            self.assertEqual(len(at.exception), 0, f"Channel Branding Save raised: {at.exception}")
            self.assertIsNotNone(self.tmp_db.get_channel_profile("UC_TEST_UI_SMOKE"))

            # Generate Monthly Strategy Calendar
            cal_gen_btns = [b for b in at.button if b.key == "cal_gen_btn_UC_TEST_UI_SMOKE"]
            self.assertTrue(cal_gen_btns, "Calendar Generate button missing")
            cal_gen_btns[0].click().run()
            self.assertEqual(len(at.exception), 0, f"Calendar Generate raised: {at.exception}")
            cal_pub_btns = [b for b in at.button if (b.key or "").startswith("cal_pub_")]
            self.assertGreater(len(cal_pub_btns), 5, "Expected generated monthly calendar slot buttons")

            # Verify Steps 1, 2, 3, and 4 all render with zero exceptions
            at.session_state["omni_project_id"] = "proj_ui_smoke"
            at.session_state["omni_topic"] = a1_d["topic"]
            at.session_state["omni_niche"] = a1_d["niche"]
            at.session_state["agent1_output"] = a1_d
            at.session_state["agent2_output"] = a2_d
            at.session_state["agent3_output"] = a3_d

            for step in (1, 2, 3, 4, 5):
                at.session_state["omni_step"] = step
                at.run()
                self.assertEqual(
                    len(at.exception),
                    0,
                    f"Step {step} raised exception: {[ (e.message, e.stack_trace) for e in at.exception ]}",
                )
                if step == 3:
                    chk_s3 = {c.key for c in at.checkbox if c.key}
                    self.assertIn("s3_cnb_use_avatar_proj_ui_smoke", chk_s3, "Missing Step 3 Use My Avatar checkbox")
                if step == 4:
                    # Confirm Thumbnail Regenerator & Step 5 Meta CTA button rendered cleanly on Step 4
                    regen_btns = [b for b in at.button if (b.key or "").endswith("btn_regen_th_box_proj_ui_smoke")]
                    self.assertTrue(regen_btns, "Thumbnail Regenerator button missing on Step 4")
                    go_meta_btns = [b for b in at.button if b.key == "s4_go_step5_meta_proj_ui_smoke"]
                    self.assertTrue(go_meta_btns, "Continue to Step 05 Meta button missing on Step 4")

            # Also smoke-test Step 5 WITH a connected Meta destination mapped to the channel
            self.tmp_db.upsert_meta_destination(
                dest_id="meta_smoke_1",
                label="Test Smoke (@testsmoke)",
                youtube_channel_id="UC_TEST_UI_SMOKE",
                fb_page_id="1234567890",
                fb_page_name="Test Smoke Page",
                fb_page_access_token="TOK_SMOKE",
                ig_user_id="178414000001",
                ig_username="testsmoke",
                ig_access_token="TOK_SMOKE",
            )
            at.session_state["omni_step"] = 5
            at.run()
            self.assertEqual(
                len(at.exception),
                0,
                f"Step 5 (with Meta dest) raised exception: {[ (e.message, e.stack_trace) for e in at.exception ]}",
            )
            self.assertTrue(
                any(b.key == "meta_btn_full_pack_proj_ui_smoke" for b in at.button),
                "One-Click Full Meta Pack button missing on Step 5",
            )

    def test_step1_language_switch_hinglish_to_english_refreshes_all_fields(self) -> None:
        mock_ch = [{"channel_id": "UC_TEST_UI_LANG", "channel_title": "Historic Channel", "source": "mock"}]
        a1_hi, _, _ = self._build_sample_outputs()
        a1_hi["topic"] = "Vietnam War"
        a1_hi["niche"] = "History & Geopolitics"
        a1_hi["language_tone"] = "Hinglish (Spirited Indian Mentor)"
        a1_hi["seo_description"] = "Vietnam War Explained in Hinglish! Kya aap jaante hain America kyun haara?"
        a1_hi["tags"] = ["vietnam war", "vietnam war in hindi", "vietnam war hinglish"] + [f"tag{i}" for i in range(1, 20)]
        a1_hi["thumbnail_hook_headline"] = "AMERICA KYUN HAARA?"

        a1_en = dict(a1_hi)
        a1_en["language_tone"] = "English (Global Dynamic)"
        a1_en["title_options"] = [
            "Why a Superpower Lost to a 250-Mile Underground City",
            "The Vietnam War Secret That Changed Modern Strategy",
            "How Vietnam Outlasted the World's Strongest Military",
        ]
        a1_en["selected_title"] = a1_en["title_options"][0]
        a1_en["seo_description"] = "Pure English documentary breakdown of the Cu Chi tunnels and the Vietnam War."
        a1_en["tags"] = ["vietnam war", "vietnam war documentary", "cu chi tunnels"] + [f"history_{i}" for i in range(1, 20)]
        a1_en["thumbnail_hook_headline"] = "250 MILES UNDERGROUND"
        a1_en["hook_script_0_45s"] = "In 1966, the US Army built a fortress directly above a 250-mile underground city."
        a1_en_model = Agent1Output.model_validate(a1_en)

        self.tmp_db.create_project(
            topic="Vietnam War",
            niche="History & Geopolitics",
            language_tone="Hinglish (Spirited Indian Mentor)",
            target_minutes=6.0,
            project_id="proj_lang_switch",
        )
        self.tmp_db.update_project_stage("proj_lang_switch", current_step=1, agent1_data=a1_hi)

        with (
            patch("storage.db.get_db", return_value=self.tmp_db),
            patch("backend.agent4_youtube_publisher.list_connected_youtube_channels", return_value=mock_ch),
            patch("backend.agent4_youtube_publisher.list_user_youtube_playlists", return_value=[]),
            patch("backend.agent4_youtube_publisher.get_valid_youtube_credentials", return_value=(None, "mock offline")),
            patch("backend.agent1_seo_storyboard.run_agent1_seo_and_storyboard", return_value=a1_en_model),
        ):
            app_path = str(Path(__file__).resolve().parent.parent / "app.py")
            at = AppTest.from_file(app_path, default_timeout=45)
            at.run()
            at.text_input(key="omni_pin_input").set_value("9999")
            [b for b in at.button if "Unlock Studio" in (b.label or "")][0].click().run()

            # Load Step 1 with the old Hinglish plan mounted in widgets first
            at.session_state["omni_project_id"] = "proj_lang_switch"
            at.session_state["omni_topic"] = "Vietnam War"
            at.session_state["omni_niche"] = "History & Geopolitics"
            at.session_state["omni_language"] = "Hinglish (Spirited Indian Mentor)"
            at.session_state["agent1_output"] = a1_hi
            at.session_state["omni_step"] = 1
            at.run()
            self.assertEqual(len(at.exception), 0, f"Step 1 Hinglish render failed: {at.exception}")

            desc_before = [ta.value for ta in at.text_area if (ta.key or "").startswith("a1_desc_edit_")][0]
            self.assertIn("Hinglish", desc_before)

            # Switch Language & Voice Style to English (Global Dynamic) and regenerate plan
            at.selectbox(key="input_lang_field").select("English (Global Dynamic)").run()
            self.assertEqual(len(at.exception), 0)
            self.assertTrue(
                any("Language is now set to" in (w.value or "") for w in at.warning),
                "Expected language-mismatch warning before regenerating",
            )

            gen_btns = [b for b in at.button if "Create Video Plan, Titles & Storyboard" in (b.label or "")]
            self.assertTrue(gen_btns, "Create Video Plan button not found")
            gen_btns[0].click().run()
            self.assertEqual(len(at.exception), 0, f"Step 1 English regen raised: {at.exception}")

            # Every single Step 1 widget MUST now show the fresh pure English text (zero stale Hinglish!)
            desc_after = [ta.value for ta in at.text_area if (ta.key or "").startswith("a1_desc_edit_")][0]
            tags_after = [ta.value for ta in at.text_area if (ta.key or "").startswith("a1_tags_edit_")][0]
            hl_after = [ti.value for ti in at.text_input if (ti.key or "").startswith("a1_th_hl_")][0]
            hook_after = [ta.value for ta in at.text_area if (ta.key or "").startswith("a1_hook_edit_")][0]
            self.assertIn("Pure English documentary breakdown", desc_after)
            self.assertNotIn("Hinglish", desc_after)
            self.assertNotIn("hinglish", tags_after.lower())
            self.assertEqual(hl_after, "250 MILES UNDERGROUND")
            self.assertIn("250-mile underground city", hook_after)

            # SQLite project row language_tone MUST also be updated to English (Global Dynamic)
            saved_proj = self.tmp_db.get_project("proj_lang_switch")
            self.assertEqual(saved_proj["language_tone"], "English (Global Dynamic)")

    def test_step0_channel_stats_and_videos_dashboard_ui(self) -> None:
        from types import SimpleNamespace
        from backend.agent4_youtube_publisher import (
            fetch_all_channels_overview,
            fetch_youtube_channel_dashboard,
        )

        # 1. Verify backend YouTube Data API v3 dashboard parser + overview aggregator
        class _FakeResp:
            def __init__(self, payload: dict, status_code: int = 200) -> None:
                self._payload = payload
                self.status_code = status_code

            def json(self) -> dict:
                return self._payload

        def _fake_requests_get(url: str, params=None, headers=None, timeout=10.0):
            if url.endswith("/channels"):
                return _FakeResp(
                    {
                        "items": [
                            {
                                "id": "UC_HIST_DEMO",
                                "snippet": {
                                    "title": "historic",
                                    "customUrl": "@historic-epic",
                                    "country": "US",
                                    "publishedAt": "2026-01-10T10:00:00Z",
                                    "thumbnails": {"high": {"url": "https://img.youtube.com/vi/abc/hqdefault.jpg"}},
                                },
                                "statistics": {
                                    "subscriberCount": "1420",
                                    "viewCount": "48500",
                                    "videoCount": "12",
                                    "hiddenSubscriberCount": False,
                                },
                                "contentDetails": {"relatedPlaylists": {"uploads": "UU_HIST_DEMO"}},
                                "brandingSettings": {"channel": {"country": "US"}},
                            }
                        ]
                    }
                )
            if url.endswith("/playlistItems"):
                return _FakeResp(
                    {
                        "items": [
                            {"contentDetails": {"videoId": "vidLong001"}},
                            {"contentDetails": {"videoId": "vidShort01"}},
                        ]
                    }
                )
            if url.endswith("/videos"):
                return _FakeResp(
                    {
                        "items": [
                            {
                                "id": "vidLong001",
                                "snippet": {
                                    "title": "Why a Superpower Lost to a 250-Mile Underground City",
                                    "publishedAt": "2026-12-06T12:00:00Z",
                                    "thumbnails": {"high": {"url": "https://img.youtube.com/vi/vidLong001/hqdefault.jpg"}},
                                },
                                "contentDetails": {"duration": "PT6M46S"},
                                "status": {"privacyStatus": "public"},
                                "statistics": {"viewCount": "28400", "likeCount": "1950", "commentCount": "142"},
                            },
                            {
                                "id": "vidShort01",
                                "snippet": {
                                    "title": "Cu Chi Tunnels Secret #shorts",
                                    "publishedAt": "2026-12-07T09:00:00Z",
                                    "thumbnails": {"high": {"url": "https://img.youtube.com/vi/vidShort01/hqdefault.jpg"}},
                                },
                                "contentDetails": {"duration": "PT42S"},
                                "status": {"privacyStatus": "unlisted"},
                                "statistics": {"viewCount": "20100", "likeCount": "1100", "commentCount": "58"},
                            },
                        ]
                    }
                )
            return _FakeResp({}, status_code=404)

        fake_creds = SimpleNamespace(token="fake_access_token")
        mock_channels = [
            {"channel_id": "UC_HIST_DEMO", "channel_title": "historic", "custom_url": "@historic-epic", "source": "mock"},
            {"channel_id": "UC_TOPP_DEMO", "channel_title": "TopperLab 3D", "custom_url": "@topperlab3d", "source": "mock"},
        ]

        with (
            patch("backend.agent4_youtube_publisher.get_valid_youtube_credentials", return_value=(fake_creds, "")),
            patch("backend.agent4_youtube_publisher.list_connected_youtube_channels", return_value=mock_channels),
            patch("backend.agent4_youtube_publisher.requests.get", side_effect=_fake_requests_get),
        ):
            dash = fetch_youtube_channel_dashboard(db=self.tmp_db, channel_id="UC_HIST_DEMO", max_videos=25)
            self.assertTrue(dash["ok"])
            self.assertEqual(dash["channel"]["subscriber_count"], 1420)
            self.assertEqual(dash["channel"]["view_count"], 48500)
            self.assertEqual(dash["summary"]["long_count"], 1)
            self.assertEqual(dash["summary"]["shorts_count"], 1)
            self.assertEqual(dash["summary"]["top_video"]["video_id"], "vidLong001")
            self.assertEqual(dash["videos"][0]["duration_label"], "6:46")
            self.assertEqual(dash["videos"][1]["duration_label"], "0:42")
            self.assertGreater(dash["videos"][0]["engagement_pct"], 7.0)

            overview = fetch_all_channels_overview(db=self.tmp_db)
            self.assertEqual(len(overview), 2)
            self.assertTrue(all(r["auth_ok"] for r in overview))

        # 2. Verify Step 0 'Channel Stats & Videos' tab renders cleanly in Streamlit AppTest
        with (
            patch("storage.db.get_db", return_value=self.tmp_db),
            patch("backend.agent4_youtube_publisher.list_connected_youtube_channels", return_value=mock_channels),
            patch("backend.agent4_youtube_publisher.list_user_youtube_playlists", return_value=[]),
            patch("backend.agent4_youtube_publisher.get_valid_youtube_credentials", return_value=(fake_creds, "")),
            patch("backend.agent4_youtube_publisher.fetch_youtube_channel_dashboard", return_value=dash),
            patch("backend.agent4_youtube_publisher.fetch_all_channels_overview", return_value=overview),
        ):
            app_path = str(Path(__file__).resolve().parent.parent / "app.py")
            at = AppTest.from_file(app_path, default_timeout=45)
            at.run()
            at.text_input(key="omni_pin_input").set_value("9999")
            [b for b in at.button if "Unlock Studio" in (b.label or "")][0].click().run()
            self.assertEqual(len(at.exception), 0, f"Step 0 Channel Stats tab raised: {at.exception}")

            # Verify live stats are deferred on login (instant unlock!) until user clicks Load Live Stats
            load_stats_btns = [b for b in at.button if b.key == "ch_stats_refresh_UC_HIST_DEMO"]
            self.assertTrue(load_stats_btns, "Load Live Stats button missing")
            self.assertNotIn("👥 Subscribers", [m.label for m in at.metric])
            load_stats_btns[0].click().run()
            self.assertEqual(len(at.exception), 0, f"Loading live stats raised: {at.exception}")

            metric_lbls = [m.label for m in at.metric]
            self.assertIn("👥 Subscribers", metric_lbls)
            self.assertIn("👁️ Total Views", metric_lbls)
            self.assertIn("🎬 Total Videos", metric_lbls)

            # Switch to Stats Table display & filter Shorts + click Multi-Channel Comparison
            at.selectbox(key="ch_vid_view_UC_HIST_DEMO").select("table").run()
            self.assertEqual(len(at.exception), 0, f"Stats table mode raised: {at.exception}")
            at.selectbox(key="ch_vid_fmt_UC_HIST_DEMO").select("short").run()
            self.assertEqual(len(at.exception), 0, f"Shorts filter raised: {at.exception}")
            cmp_btns = [b for b in at.button if b.key == "ch_stats_cmp_btn_UC_HIST_DEMO"]
            self.assertTrue(cmp_btns, "All-channel comparison button missing")
            cmp_btns[0].click().run()
            self.assertEqual(len(at.exception), 0, f"All-channel comparison raised: {at.exception}")

    def test_step3_tutorial_defaults_to_threejs_without_roblox_styles(self) -> None:
        mock_ch = [{"channel_id": "UC_TUT_UI", "channel_title": "TopperLab 3D", "source": "mock"}]
        a1_d, a2_d, a3_d = self._build_sample_outputs()
        a1_d["topic"] = "Python Tutorial for Beginners"
        a1_d["niche"] = "Tutorials & How-To"
        a2_d["topic"] = a1_d["topic"]
        a2_d["niche"] = a1_d["niche"]
        self.tmp_db.create_project(
            topic=a1_d["topic"],
            niche=a1_d["niche"],
            language_tone=a1_d["language_tone"],
            target_minutes=5.0,
            project_id="proj_tut_ui",
        )
        self.tmp_db.update_project_stage("proj_tut_ui", current_step=3, agent1_data=a1_d, agent2_data=a2_d, agent3_data=a3_d)

        with (
            patch("storage.db.get_db", return_value=self.tmp_db),
            patch("backend.agent4_youtube_publisher.list_connected_youtube_channels", return_value=mock_ch),
            patch("backend.agent4_youtube_publisher.list_user_youtube_playlists", return_value=[]),
            patch("backend.agent4_youtube_publisher.get_valid_youtube_credentials", return_value=(None, "mock offline")),
        ):
            app_path = str(Path(__file__).resolve().parent.parent / "app.py")
            at = AppTest.from_file(app_path, default_timeout=45)
            at.run()
            at.text_input(key="omni_pin_input").set_value("9999")
            [b for b in at.button if "Unlock Studio" in (b.label or "")][0].click().run()

            at.session_state["omni_project_id"] = "proj_tut_ui"
            at.session_state["omni_topic"] = a1_d["topic"]
            at.session_state["omni_niche"] = a1_d["niche"]
            at.session_state["agent1_output"] = a1_d
            at.session_state["agent2_output"] = a2_d
            at.session_state["agent3_output"] = a3_d
            at.session_state["omni_step"] = 3
            at.run()
            self.assertEqual(len(at.exception), 0, f"Step 3 tutorial UI raised: {at.exception}")

            from backend.threejs_video_engine import THREEJS_STYLE_PRESETS

            style_sb = at.selectbox(key="s3_3js_style_proj_tut_ui")
            self.assertEqual(style_sb.value, "topperslab_edu_3d")
            self.assertEqual(len(style_sb.options), len(THREEJS_STYLE_PRESETS))
            self.assertFalse(any("roblox" in opt.lower() or "fern" in opt.lower() for opt in style_sb.options))

            one_click_btns = [b for b in at.button if b.key == "s3_3js_btn_assemble_proj_tut_ui"]
            self.assertTrue(one_click_btns, "Expected one-click Three.js tutorial assemble button on Step 3")

            # Verify Step 4 Global Multi-Language Dubbing & Localization Studio renders & submits without NameError
            at.session_state["omni_step"] = 4
            at.run()
            self.assertEqual(len(at.exception), 0, f"Step 4 dubbing UI raised: {at.exception}")
            dub_ms = at.multiselect(key="s4_dub_langs_proj_tut_ui")
            self.assertGreaterEqual(len(dub_ms.options), 13)
            dub_gen_btns = [b for b in at.button if b.key == "s4_btn_gen_dubs_proj_tut_ui"]
            self.assertTrue(dub_gen_btns, "Expected Global Multi-Language Dub generation button on Step 4")

            submitted_dub_calls: list[dict] = []
            with patch("worker.BackgroundWorkerManager.submit_task", side_effect=lambda **kw: submitted_dub_calls.append(kw) or True):
                dub_gen_btns[0].click().run()
            self.assertEqual(len(at.exception), 0, f"Clicking Generate Global Dubs raised: {at.exception}")
            self.assertEqual(len(submitted_dub_calls), 1, "Expected dubbing background task to be submitted")
            self.assertEqual(submitted_dub_calls[0]["job_type"], "multilang_dub")
            self.assertIsNotNone(submitted_dub_calls[0]["kwargs"].get("agent2"))

    def test_short_only_mode_steps_1_to_4_ui_smoke(self) -> None:
        from backend.agent1_seo_storyboard import run_agent1_seo_and_storyboard
        from backend.agent2_scene_scripter import run_agent2_scene_scripting
        from backend.config import OmniStudioConfig

        mock_ch = [{"channel_id": "UC_SHORT_UI", "channel_title": "Shorts Demo Channel", "source": "mock"}]
        cfg_off = OmniStudioConfig(projects_dir=self.root / "projects", gemini_api_key="", youtube_api_key="")
        with (
            patch.object(OmniStudioConfig, "has_valid_gemini_key", False),
            patch("backend.agent1_seo_storyboard.fetch_youtube_autocomplete_keywords", return_value=[]),
        ):
            a1_sh = run_agent1_seo_and_storyboard(
                topic="How Black Holes Evaporate",
                niche="Science & Space",
                language_tone="English (Global Dynamic)",
                target_duration_minutes=0.75,
                video_format="short_only",
                config=cfg_off,
            )
            a2_sh = run_agent2_scene_scripting(a1_sh, config=cfg_off)
        proj_dir = self.root / "proj_short_ui"
        proj_dir.mkdir(parents=True, exist_ok=True)
        thumb_16 = proj_dir / "thumb_16x9.png"
        thumb_9 = proj_dir / "thumb_9x16.png"
        Image.new("RGB", (640, 360), (20, 30, 60)).save(thumb_16, format="PNG")
        Image.new("RGB", (360, 640), (20, 30, 60)).save(thumb_9, format="PNG")
        dummy_short_mp4 = proj_dir / "OMNI_SHORTS_9x16.mp4"
        dummy_short_mp4.write_bytes(b"\x00" * 32768)
        a3_sh = Agent3Output(
            project_dir=str(proj_dir),
            video_format="short_only",
            video_16x9_path="",
            video_9x16_shorts_path=str(dummy_short_mp4),
            thumbnail_16x9_path=str(thumb_16),
            thumbnail_9x16_path=str(thumb_9),
            ass_subtitles_16x9_path="",
            ass_subtitles_9x16_path=str(proj_dir / "subs_9x16.ass"),
            bgm_stem_path=str(proj_dir / "bgm.wav"),
            final_duration_sec=45.0,
            shorts_duration_sec=45.0,
            short_hook_script=a1_sh.hook_script_0_45s,
            scene_count_rendered=len(a2_sh.scenes),
            exact_chapters_text="00:00 Hook",
        )

        with (
            patch("storage.db.get_db", return_value=self.tmp_db),
            patch("backend.agent4_youtube_publisher.list_connected_youtube_channels", return_value=mock_ch),
            patch("backend.agent4_youtube_publisher.list_user_youtube_playlists", return_value=[]),
            patch("backend.agent4_youtube_publisher.get_valid_youtube_credentials", return_value=(None, "mock offline")),
            patch("backend.agent1_seo_storyboard.run_agent1_seo_and_storyboard", return_value=a1_sh),
        ):
            app_path = str(Path(__file__).resolve().parent.parent / "app.py")
            at = AppTest.from_file(app_path, default_timeout=45)
            at.run()
            at.text_input(key="omni_pin_input").set_value("9999")
            [b for b in at.button if "Unlock Studio" in (b.label or "")][0].click().run()

            # Step 1: Select Short Video Only format and create a Short plan on any topic
            at.session_state["omni_step"] = 1
            at.run()
            self.assertEqual(len(at.exception), 0, f"Step 1 init raised: {at.exception}")

            at.radio(key="input_video_format_field").set_value("short_only").run()
            self.assertEqual(len(at.exception), 0, f"Switching to short_only raised: {at.exception}")
            slider_keys = {s.key for s in at.slider if s.key}
            self.assertIn("input_short_sec_field", slider_keys, "Expected Short Length (sec) slider in short_only mode")

            at.text_input(key="input_topic_field").set_value("How Black Holes Evaporate")
            plan_btns = [b for b in at.button if "Create Short Video Plan" in (b.label or "")]
            self.assertTrue(plan_btns, "Expected 'Create Short Video Plan' button in short_only mode")
            plan_btns[0].click().run()
            self.assertEqual(len(at.exception), 0, f"Step 1 Short plan creation raised: {at.exception}")

            created_pid = at.session_state["omni_project_id"]
            self.assertEqual(self.tmp_db.get_project(created_pid)["video_format"], "short_only")

            # Step 2, Step 3, Step 4 in Short Video Only mode
            at.session_state["agent2_output"] = a2_sh.model_dump()
            at.session_state["agent3_output"] = a3_sh.model_dump()
            for stp in (2, 3, 4):
                at.session_state["omni_step"] = stp
                at.run()
                self.assertEqual(len(at.exception), 0, f"Step {stp} short_only raised: {at.exception}")
                if stp == 3:
                    res_sb = at.selectbox(key=f"s3_3js_res_{created_pid}")
                    self.assertIn("9:16", res_sb.value, f"Expected 9:16 default resolution in Step 3, got {res_sb.value}")
                if stp == 4:
                    btn_keys_s4 = {b.key for b in at.button if b.key}
                    self.assertNotIn(f"btn_pub_long_{created_pid}", btn_keys_s4, "Long 16:9 publish button MUST be hidden in short_only mode")
                    self.assertIn(f"btn_pub_short_{created_pid}", btn_keys_s4, "Standalone Short publish button MUST be present on Step 4")


if __name__ == "__main__":
    unittest.main()

"""Unit tests for OmniCreator Studio v2 (Antigravity-First Engine Bridge + Flow Auto-Project)."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.config import SCRIPT_FRONTIER_MODEL, get_flow_nano_banana_models
from backend.flow_mcp_bridge import (
    _FLOW_PROJECT_VERIFIED_AT,
    FlowMCPClient,
    run_flow_hybrid_cinema_pipeline,
)
from backend.omni_cli import main as omni_cli_main
from backend.schemas import Agent1Output, Agent2Output, SceneClipSpec, StoryboardBeat
from backend.threejs_video_engine import plan_threejs_scene_blueprint
from storage.db import OmniDatabase


def _sample_agent1(topic: str = "Why Stripe Handles 10,000 Payments/Sec", niche: str = "AI & Future Tech") -> Agent1Output:
    return Agent1Output(
        topic=topic,
        niche=niche,
        language_tone="English (US · Tech & System Design — Fireship/ByteByteGo)",
        video_format="long_and_short",
        target_duration_minutes=5.0,
        title_options=[topic, f"{topic} Explained", f"Inside {topic}"],
        selected_title=topic,
        seo_description="Deep dive architecture breakdown.",
        tags=[f"tag{i}" for i in range(22)],
        storyboard_beats=[
            StoryboardBeat(beat_id=1, phase="Visual_Hook_0_45s", beat_title="Hook", start_sec=0.0, duration_sec=20.0, narrative_summary="Hook summary", visual_direction="Animated load balancer"),
            StoryboardBeat(beat_id=2, phase="Core_Act", beat_title="Core", start_sec=20.0, duration_sec=40.0, narrative_summary="Core summary", visual_direction="Idempotency keys"),
            StoryboardBeat(beat_id=3, phase="Climax_Aha", beat_title="Climax", start_sec=60.0, duration_sec=20.0, narrative_summary="Climax summary", visual_direction="Ledger commit"),
        ],
        hook_script_0_45s="What happens in the 300 milliseconds after you click Buy Now?",
        climax_misconception_aha="Double-entry ledger isolation prevents double charges.",
        outro_cta_script="Subscribe for weekly system design breakdowns.",
        short_hook_script="Ever wondered why double-clicking Pay doesn't charge you twice?",
        thumbnail_hook_headline="10,000 TPS!",
        thumbnail_badge_label="SYSTEM DESIGN",
        thumbnail_graphic_concept="Glowing payment pipeline architecture with load balancer and ledger nodes",
        character_bible="",
        character_anchor_prompt="",
    )


def _sample_agent2(a1: Agent1Output) -> Agent2Output:
    return Agent2Output(
        topic=a1.topic,
        niche=a1.niche,
        language_tone=a1.language_tone,
        video_format=a1.video_format,
        total_scenes=3,
        total_estimated_duration_sec=24.0,
        scenes=[
            SceneClipSpec(
                scene_index=1,
                beat_phase="Visual_Hook_0_45s",
                chapter_label="The 300ms Click",
                start_sec=0.0,
                duration_sec=8.0,
                visual_prompt_veo_omni="Animated clean whiteboard architecture diagram of checkout client hitting API gateway",
                voiceover_text="The moment you click Buy Now, your request races into an API gateway handling ten thousand payments a second.",
                on_screen_callout="10,000 TPS GATEWAY",
            ),
            SceneClipSpec(
                scene_index=2,
                beat_phase="Core_Act",
                chapter_label="Idempotency Keys",
                start_sec=8.0,
                duration_sec=8.0,
                visual_prompt_veo_omni="Redis idempotency key lookup caching transaction state across retries",
                voiceover_text="If your phone loses Wi-Fi and retries twice, an idempotency key guarantees you are never double-charged.",
                on_screen_callout="IDEMPOTENCY KEY",
            ),
            SceneClipSpec(
                scene_index=3,
                beat_phase="Climax_Aha",
                chapter_label="Immutable Ledger",
                start_sec=16.0,
                duration_sec=8.0,
                visual_prompt_veo_omni="Double-entry immutable ledger committing balanced debit and credit rows",
                voiceover_text="Finally, every cent lands inside an immutable double-entry ledger built for zero-loss reconciliation.",
                on_screen_callout="DOUBLE-ENTRY LEDGER",
            ),
        ],
    )


class TestAntigravityV2Bridge(unittest.TestCase):
    def test_config_removes_402_carbon_default_and_has_auto_flow_model(self) -> None:
        self.assertNotEqual(SCRIPT_FRONTIER_MODEL, "gemini-4-carbon")
        flow_models = get_flow_nano_banana_models("highest")
        self.assertIn("", flow_models)

    def test_flow_client_auto_opens_project_when_in_project_false(self) -> None:
        _FLOW_PROJECT_VERIFIED_AT.clear()
        client = FlowMCPClient(base_url="http://127.0.0.1:9999", token_override="tok")
        calls = []

        def fake_call(method, payload=None, *, timeout=180.0):
            calls.append((method, payload))
            if method == "status":
                return {"flow": {"signedIn": True, "inProject": False}}
            if method == "new_project":
                return {"created": True}
            if method == "generate":
                return {"jobs": [{"id": "j1"}]}
            return {}

        with patch.object(client, "call", side_effect=fake_call):
            res = client.generate(project="demo_proj", scenes=[{"prompt": "hi", "type": "image", "max_credits": 0}])
            self.assertEqual(res["jobs"][0]["id"], "j1")
            # Second generate within TTL must NOT call status or new_project again!
            client.generate(project="demo_proj", scenes=[{"prompt": "hi2", "type": "image", "max_credits": 0}])

        self.assertEqual([m for m, _ in calls], ["status", "new_project", "generate", "generate"])

    def test_flow_hybrid_cinema_splits_hero_videos_and_zero_credit_stills(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            a1 = _sample_agent1("Karna Kavach Kundal", "Religious & Devotional")
            a1.character_bible = "Karna: 30-year-old radiant Mahabharata warrior with golden celestial armor kavach and shining kundal earrings."
            a2 = _sample_agent2(a1)
            fake_mp4 = tmp_path / "flow_hero.mp4"
            fake_mp4.write_bytes(b"\x00" * 30000)
            fake_png = tmp_path / "flow_img.png"
            fake_png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20000)

            mock_client = MagicMock(spec=FlowMCPClient)
            mock_client.base_url = "http://127.0.0.1:8787"
            mock_client.health.return_value = True
            mock_client.ensure_project_open.return_value = False
            mock_client.characters.return_value = []
            mock_client.character.return_value = {"created": True}

            def fake_generate(*, project, scenes, concurrency=1, auto_open_project=True):
                prefix = "h" if project.endswith("_hero") else ("t" if project.endswith("_thumbs") else "i")
                return {"jobs": [{"id": f"{prefix}_{idx}"} for idx in range(len(scenes))]}

            def fake_wait(*, job_ids=None, timeout_seconds=30):
                jobs = []
                for jid in (job_ids or []):
                    if jid.startswith("h_"):
                        jobs.append({"id": jid, "status": "done", "files": [str(fake_mp4)], "credits": 24})
                    else:
                        jobs.append({"id": jid, "status": "done", "files": [str(fake_png)], "credits": 0})
                return {"finished": True, "jobs": jobs}

            mock_client.generate.side_effect = fake_generate
            mock_client.wait.side_effect = fake_wait

            out = run_flow_hybrid_cinema_pipeline(
                project_id="proj_karna",
                task_key="tk_1",
                agent1=a1,
                agent2=a2,
                custom_dir=tmp_path / "custom_assets",
                client=mock_client,
                hero_scene_indices=[1, 3],
            )
            self.assertEqual(out["hero_video_scenes"], [1, 3])
            self.assertEqual(out["image_scenes"], [2])
            self.assertEqual(out["scenes_attached"], [1, 2, 3])
            self.assertEqual(out["total_credits_used"], 48)
            self.assertTrue(Path(out["thumb_16x9_path"]).exists())
            self.assertTrue(Path(out["thumb_9x16_path"]).exists())
            self.assertTrue(out["updated_agent2"]["scenes"][0]["custom_asset_path"].endswith(".mp4"))
            self.assertTrue(out["updated_agent2"]["scenes"][1]["custom_asset_path"].endswith(".png"))
            self.assertTrue(out["updated_agent2"]["scenes"][2]["custom_asset_path"].endswith(".mp4"))

    def test_preauthored_frontier_motion_js_skips_vertex_llm(self) -> None:
        a1 = _sample_agent1()
        a2 = _sample_agent2(a1)
        valid_js = (
            "helpers.emitSfx(0.05, 'whoosh', 0.4, true);\n"
            "return function(ctx, W, H, t, u) {\n"
            "  ctx.save(); ctx.scale(W/1920, H/1080);\n"
            "  helpers.drawChannelBackdrop(ctx, 1920, 1080, t, 'bytebytego_tech');\n"
            "  ctx.restore();\n"
            "};"
        )
        a2.scenes[0].motion_graphic_payload = {"custom_canvas_js": valid_js, "motion_variant": "pipeline_flow"}
        with patch("backend.threejs_video_engine.get_genai_client") as mock_genai:
            bp = plan_threejs_scene_blueprint(
                a2.scenes[0],
                a1,
                style_id="motion_canvas_2d",
                use_ai_director=True,
                generate_custom_js=True,
            )
            mock_genai.assert_not_called()
        self.assertEqual(bp["custom_canvas_js"], valid_js)
        self.assertEqual(bp["motion_variant"], "pipeline_flow")

    def test_omni_cli_create_save_and_attach_motion_js_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp_path = Path(td)
            db_path = tmp_path / "test_omni.db"
            db = OmniDatabase(db_path)
            db.upsert_channel_profile("UC_TEST_COREARC", channel_title="CoreArc Systems", default_niche="AI & Future Tech")
            db.save_oauth_token(
                "youtube::UC_TEST_COREARC",
                {"token": "x", "refresh_token": "r", "connected_channel_id": "UC_TEST_COREARC", "connected_channel_title": "CoreArc Systems"},
                channel_id="UC_TEST_COREARC",
                channel_title="CoreArc Systems",
            )

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = omni_cli_main(["--db-path", str(db_path), "create-project", "--channel", "CoreArc Systems", "--topic", "How Kafka Works"])
            self.assertEqual(rc, 0)
            created = json.loads(buf.getvalue())
            self.assertTrue(created["ok"])
            pid = created["project_id"]

            a1 = _sample_agent1("How Kafka Works")
            a2 = _sample_agent2(a1)
            a1_file = tmp_path / "a1.json"
            a2_file = tmp_path / "a2.json"
            a1_file.write_text(a1.model_dump_json(), encoding="utf-8")
            a2_file.write_text(a2.model_dump_json(), encoding="utf-8")

            for stage, fpath in (("1", a1_file), ("2", a2_file)):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    rc_s = omni_cli_main(["--db-path", str(db_path), "save-stage", "--project-id", pid, "--stage", stage, "--file", str(fpath)])
                self.assertEqual(rc_s, 0)
                self.assertTrue(json.loads(buf.getvalue())["ok"])

            js_map = tmp_path / "motion_js.json"
            js_map.write_text(json.dumps({
                "1": {"custom_canvas_js": "return function(ctx, W, H, t, u) { ctx.fillRect(0, 0, W, H); };"},
                "2": {"custom_canvas_js": "return function(ctx, W, H, t, u) { BROKEN((( };"},
            }), encoding="utf-8")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc_js = omni_cli_main(["--db-path", str(db_path), "attach-motion-js", "--project-id", pid, "--file", str(js_map)])
            res_js = json.loads(buf.getvalue())
            self.assertEqual(rc_js, 1)
            self.assertEqual(res_js["valid_scenes"], [1])
            self.assertEqual(len(res_js["invalid_scenes"]), 1)
            self.assertEqual(res_js["invalid_scenes"][0]["scene_index"], 2)
            self.assertEqual(db.get_setting(f"project_origin_{pid}"), "antigravity_v2")


if __name__ == "__main__":
    unittest.main()

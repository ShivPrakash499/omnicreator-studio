"""Verification tests for security hardening, budget guard fix, Veo 3.1 Lite default, and per-channel Lyria BGM pooling."""

from __future__ import annotations

import ast
import base64
import inspect
import math
import os
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.config import OmniStudioConfig
from backend.flow_mcp_bridge import run_flow_hybrid_cinema_pipeline
from backend.omni_cli import build_parser
from render_engine.audio_mixer import (
    generate_niche_bgm_stem,
    get_wav_duration_sec,
    list_channel_bgm_pool_tracks,
    resolve_channel_bgm_pool_dir,
)
from storage.db import OmniDatabase
from worker import BackgroundWorkerManager, BudgetLimitExceededError

REPO_ROOT = Path(__file__).resolve().parent.parent
PRODUCE_VIDEO_PATH = Path(
    "/Users/shivprakash/.gemini/config/plugins/omni-studio-producer/workflows/produce_video.py"
)


def _write_test_wav(path: Path, duration_sec: float = 4.0, sr: int = 24000, freq: float = 220.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    n_frames = int(duration_sec * sr)
    frames = bytearray()
    for i in range(n_frames):
        val = int(12000 * math.sin(2.0 * math.pi * freq * (i / float(sr))))
        frames.extend(struct.pack("<h", val))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(bytes(frames))
    return path


class AuditHardeningAndCreditOptimizationTests(unittest.TestCase):
    def test_dockerignore_excludes_secrets_databases_and_media(self) -> None:
        text = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8")
        for required_entry in (
            ".env",
            ".streamlit/secrets.toml",
            "storage/*.db*",
            "*.db",
            "config/credentials/",
            "config/google_accounts/",
            "storage/projects/",
            "storage/channel_cast/",
            "storage/channel_bgm/",
            "threejs_studio/node_modules/",
        ):
            self.assertIn(required_entry, text, f".dockerignore missing required exclusion: {required_entry}")

    def test_cloudbuild_disables_unauthenticated_public_access(self) -> None:
        text = (REPO_ROOT / "cloudbuild.yaml").read_text(encoding="utf-8")
        self.assertNotIn("--allow-unauthenticated", text)
        self.assertIn("--no-allow-unauthenticated", text)

    def test_app_pin_hardening_no_committed_hash_and_lockout_present(self) -> None:
        src = (REPO_ROOT / "app.py").read_text(encoding="utf-8")
        self.assertNotIn("_DEFAULT_PIN_SHA256", src)
        self.assertNotIn("f03dabdfb92e77221be8899d6488b0ea8bd80f4110e2a41fff46dc297dac854e", src)
        self.assertIn("max_chars=64", src)
        self.assertIn("_PIN_MAX_ATTEMPTS", src)
        self.assertIn("_record_pin_failure", src)
        self.assertIn("STUDIO_LOCK_PIN_SHA256", src)

    def test_worker_submit_task_enforces_estimated_cost_before_launch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = OmniDatabase(Path(td) / "budget_test.db")
            db.create_project(
                topic="Budget Guard Test",
                niche="Tech",
                language_tone="US English",
                target_minutes=5.0,
                project_id="proj_budget",
            )
            mgr = BackgroundWorkerManager(db=db, cost_limit_usd=10.0)
            try:
                mgr.record_api_spend("proj_budget", "prev_render", 8.50, model="vertex")
                ran = []

                # Spend ($8.50) + Estimate ($3.00) = $11.50 > $10.00 -> MUST raise BEFORE launching!
                with self.assertRaises(BudgetLimitExceededError) as ctx:
                    mgr.submit_task(
                        task_key="job_over_budget",
                        project_id="proj_budget",
                        job_type="render",
                        label="Over Budget Render",
                        fn=lambda: ran.append("should_not_run"),
                        estimated_cost_usd=3.00,
                        cost_limit_usd=10.0,
                    )
                self.assertAlmostEqual(ctx.exception.requested_usd, 3.00, places=2)
                self.assertEqual(ran, [])

                # Spend ($8.50) + Estimate ($1.00) = $9.50 <= $10.00 -> MUST be allowed!
                launched = mgr.submit_task(
                    task_key="job_within_budget",
                    project_id="proj_budget",
                    job_type="render",
                    label="Within Budget Render",
                    fn=lambda: ran.append("ok"),
                    estimated_cost_usd=1.00,
                    cost_limit_usd=10.0,
                )
                self.assertTrue(launched)
            finally:
                mgr._executor.shutdown(wait=True)

    def test_veo_3_1_lite_is_default_hero_video_model_everywhere(self) -> None:
        sig = inspect.signature(run_flow_hybrid_cinema_pipeline)
        self.assertEqual(sig.parameters["hero_video_model"].default, "Veo 3.1 - Lite")

        parser = build_parser()
        ns = parser.parse_args(["flow-hybrid", "--project-id", "proj_123"])
        self.assertEqual(ns.hero_model, "Veo 3.1 - Lite")

        if PRODUCE_VIDEO_PATH.exists():
            wf_src = PRODUCE_VIDEO_PATH.read_text(encoding="utf-8")
            # Validate top-level await script parses cleanly when wrapped in async def
            indented = "\n".join(f"    {ln}" for ln in wf_src.splitlines())
            ast.parse(f"async def _wf():\n{indented}\n")
            self.assertIn('hero_model = str(args.get("hero_model") or "Veo 3.1 - Lite").strip()', wf_src)

    def test_channel_lyria_bgm_pool_caches_first_and_reuses_for_zero_api_calls(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pool_root = root / "channel_bgm"
            cfg = OmniStudioConfig(projects_dir=root / "projects", gemini_api_key="")

            # Create two fake Vertex Lyria WAV stems to return from a mocked Vertex response
            stem_a = _write_test_wav(root / "mock_stem_a.wav", duration_sec=4.0, freq=220.0)
            stem_b = _write_test_wav(root / "mock_stem_b.wav", duration_sec=4.0, freq=330.0)
            fake_resp = MagicMock()
            fake_resp.status_code = 200
            fake_resp.json.return_value = {
                "predictions": [
                    {"bytesBase64Encoded": base64.b64encode(stem_a.read_bytes()).decode("ascii")},
                    {"bytesBase64Encoded": base64.b64encode(stem_b.read_bytes()).decode("ascii")},
                ]
            }
            fake_creds = MagicMock()
            fake_creds.token = "fake-token"

            with (
                patch("render_engine.audio_mixer.get_vertex_adc_credentials", return_value=(fake_creds, "test-proj")),
                patch("render_engine.audio_mixer._compose_topic_lyria_prompt", return_value="Warm bright instrumental acoustic groove"),
                patch("render_engine.audio_mixer.requests.post", return_value=fake_resp) as mock_post,
            ):
                ep1_bgm = root / "ep1" / "topic_film_score_bgm.wav"
                generate_niche_bgm_stem(
                    ep1_bgm,
                    topic="How Stripe Handles 10000 Payments Per Second",
                    niche="Technology & AI",
                    bgm_style_reference="Upbeat tech groove",
                    duration_sec=6.0,
                    bgm_preset="US Tech Explainer (Bright Crisp)",
                    config=cfg,
                    use_lyria_api=True,
                    channel_id="UC_COREARC_TEST",
                    reuse_channel_bgm_pool=True,
                    channel_bgm_pool_root=pool_root,
                )
                self.assertEqual(mock_post.call_count, 1)
                self.assertTrue(ep1_bgm.exists())
                self.assertGreaterEqual(get_wav_duration_sec(ep1_bgm), 5.5)

                bucket = resolve_channel_bgm_pool_dir(
                    pool_root,
                    channel_id="UC_COREARC_TEST",
                    bgm_preset="US Tech Explainer (Bright Crisp)",
                    niche="Technology & AI",
                )
                cached_tracks = list_channel_bgm_pool_tracks(bucket)
                self.assertEqual(len(cached_tracks), 1)
                self.assertTrue(cached_tracks[0].with_suffix(".meta.json").exists())

                # Episode 2 on same channel + same preset MUST reuse track_01.wav with ZERO new Lyria calls!
                ep2_bgm = root / "ep2" / "topic_film_score_bgm.wav"
                generate_niche_bgm_stem(
                    ep2_bgm,
                    topic="How Kafka Processes Billions of Messages",
                    niche="Technology & AI",
                    bgm_style_reference="Upbeat tech groove",
                    duration_sec=6.0,
                    bgm_preset="US Tech Explainer (Bright Crisp)",
                    config=cfg,
                    use_lyria_api=True,
                    channel_id="UC_COREARC_TEST",
                    reuse_channel_bgm_pool=True,
                    channel_bgm_pool_root=pool_root,
                )
                self.assertEqual(mock_post.call_count, 1, "Episode 2 should reuse channel BGM pool without calling Lyria!")
                self.assertTrue(ep2_bgm.exists())
                self.assertGreaterEqual(get_wav_duration_sec(ep2_bgm), 5.5)
                ep2_meta = ep2_bgm.with_suffix(".engine.txt").read_text(encoding="utf-8")
                self.assertIn("cached_channel_lyria_pool(track_01.wav)", ep2_meta)

                # Different preset on same channel uses a separate bucket (does NOT cross-contaminate moods!)
                ep3_bgm = root / "ep3" / "topic_film_score_bgm.wav"
                generate_niche_bgm_stem(
                    ep3_bgm,
                    topic="Kurukshetra Climax War",
                    niche="Religious & Devotional",
                    bgm_style_reference="Epic drums",
                    duration_sec=6.0,
                    bgm_preset="Epic War & Climax Drums",
                    config=cfg,
                    use_lyria_api=True,
                    channel_id="UC_COREARC_TEST",
                    reuse_channel_bgm_pool=True,
                    channel_bgm_pool_root=pool_root,
                )
                self.assertEqual(mock_post.call_count, 2, "Different BGM preset must use its own isolated pool bucket!")

    def test_app_pin_long_passphrase_cloud_fail_closed_and_lockout(self) -> None:
        from streamlit.testing.v1 import AppTest

        app_path = str(REPO_ROOT / "app.py")
        prev_env = {
            k: os.environ.get(k)
            for k in (
                "STUDIO_LOCK_PIN",
                "STUDIO_LOCK_PIN_SHA256",
                "K_SERVICE",
                "STREAMLIT_SHARING_MODE",
                "OMNI_DISABLE_CLOUD_SYNC",
            )
        }
        try:
            os.environ["OMNI_DISABLE_CLOUD_SYNC"] = "1"
            # Prevent Streamlit's st.secrets from injecting the real local `.streamlit/secrets.toml` PIN
            with patch("streamlit.runtime.secrets.Secrets._parse", return_value={}):
                # 1a. Cloud Run with no PIN configured MUST fail closed (never fall back to a hardcoded PIN!)
                os.environ.pop("STUDIO_LOCK_PIN", None)
                os.environ.pop("STUDIO_LOCK_PIN_SHA256", None)
                os.environ.pop("STREAMLIT_SHARING_MODE", None)
                os.environ["K_SERVICE"] = "omnicreator-studio"
                at_cloud = AppTest.from_file(app_path, default_timeout=30)
                at_cloud.run()
                self.assertEqual(len(at_cloud.exception), 0, f"Cloud fail-closed raised: {at_cloud.exception}")
                err_texts = " ".join(e.value for e in at_cloud.error)
                self.assertIn("STUDIO_LOCK_PIN", err_texts)
                self.assertEqual(len(at_cloud.text_input), 0, "Fail-closed cloud lock should not render unlock inputs")

                # 1b. Streamlit Community Cloud with no PIN configured MUST also fail closed cleanly!
                os.environ.pop("K_SERVICE", None)
                os.environ.pop("STUDIO_LOCK_PIN", None)
                os.environ.pop("STUDIO_LOCK_PIN_SHA256", None)
                os.environ["STREAMLIT_SHARING_MODE"] = "1"
                at_st_cloud = AppTest.from_file(app_path, default_timeout=30)
                at_st_cloud.run()
                self.assertEqual(len(at_st_cloud.exception), 0, f"Streamlit Cloud fail-closed raised: {at_st_cloud.exception}")
                st_err_texts = " ".join(e.value for e in at_st_cloud.error)
                self.assertIn("STUDIO_LOCK_PIN", st_err_texts)
                self.assertEqual(len(at_st_cloud.text_input), 0, "Fail-closed Streamlit Cloud lock should not render unlock inputs")

            # 2. Long passphrase (>8 chars) works cleanly & 5 wrong attempts trigger cooldown lockout
            os.environ.pop("K_SERVICE", None)
            os.environ.pop("STREAMLIT_SHARING_MODE", None)
            os.environ["STUDIO_LOCK_PIN"] = "correct-horse-battery-staple-2026"
            at = AppTest.from_file(app_path, default_timeout=30)
            at.run()
            for _ in range(5):
                at.text_input(key="omni_pin_input").set_value("wrong-passphrase")
                [b for b in at.button if "Unlock Studio" in (b.label or "")][0].click().run()
            # 6th render (even in a brand-new session) must show active lockout message and hide form
            at_locked = AppTest.from_file(app_path, default_timeout=30)
            at_locked.run()
            locked_errs = " ".join(e.value for e in at_locked.error)
            self.assertIn("Too many failed attempts", locked_errs)
            self.assertEqual(len(at_locked.text_input), 0, "Locked state should hide PIN input during cooldown")
        finally:
            try:
                import streamlit as st
                st.cache_resource.clear()
            except Exception:
                pass
            for k, v in prev_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


if __name__ == "__main__":
    unittest.main()

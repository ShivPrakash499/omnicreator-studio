"""
Unit tests for Automated YouTube Studio Dub Uploader (`backend/studio_dub_uploader.py`),
Encrypted GCS Channel Vault, Topic-Aware BGM Mood Routing, Mid-Video Retention CTA Audit,
and Flow Hybrid Clip Guardrails.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.agent2_scene_scripter import audit_script_repetition
from backend.agent4_youtube_publisher import (
    _normalize_known_channel_title_and_handle,
    hydrate_all_youtube_channels,
)
from backend.config import OmniStudioConfig, get_flow_nano_banana_models, resolve_topic_aware_bgm_preset
from backend.publish_all import _build_studio_tasks, load_publish_manifest
from backend.schemas import DialogueLine, SceneClipSpec
from backend.studio_dub_uploader import (
    _UPLOADER_MJS,
    ensure_project_publish_manifest_seeded,
    upload_pending_studio_dubs,
)
from storage.cloud_sync import _decrypt_vault_bytes, _encrypt_vault_bytes
from storage.db import OmniDatabase


class StudioDubUploaderAndBugfixTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db = OmniDatabase(self.root / "test_dub_uploader.db")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_uploader_mjs_syntax_is_valid(self) -> None:
        self.assertTrue(_UPLOADER_MJS.is_file())
        res = subprocess.run(["node", "--check", str(_UPLOADER_MJS)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"node --check failed: {res.stderr}")

    def test_encrypted_vault_roundtrip_and_tamper_detection(self) -> None:
        raw = json.dumps({"youtube_channels": [{"channel_id": "UCSgIxfNl4oZa_2lwLAN9FZw", "title": "DharmaGatha"}]}).encode("utf-8")
        enc = _encrypt_vault_bytes(raw, "super_secret_oauth_client_key")
        self.assertTrue(enc.startswith(b"OMNIV1:"))
        dec = _decrypt_vault_bytes(enc, "super_secret_oauth_client_key")
        self.assertEqual(dec, raw)
        # Wrong key or tampered payload must return None
        self.assertIsNone(_decrypt_vault_bytes(enc, "wrong_key"))
        tampered = enc[:-4] + b"AAAA"
        self.assertIsNone(_decrypt_vault_bytes(tampered, "super_secret_oauth_client_key"))

    def test_channel_hydration_normalizes_legacy_names_and_upgrades_force_ssl(self) -> None:
        title, handle = _normalize_known_channel_title_and_handle("UCScMS_zhwD_MHYvmxJRcFMg", "Trading Titans", "")
        self.assertEqual(title, "MacroCurve Finance")
        self.assertEqual(handle, "@macrocurvefinance")

        # Seed old token without force-ssl
        old_tok = {
            "access_token": "old_acc",
            "refresh_token": "old_ref",
            "client_id": "cid",
            "client_secret": "csec",
            "connected_channel_id": "UCSgIxfNl4oZa_2lwLAN9FZw",
            "connected_channel_title": "DharmaGatha (धर्मगाथा)",
            "scopes": ["https://www.googleapis.com/auth/youtube.upload"],
        }
        self.db.save_oauth_token(
            "youtube:UCSgIxfNl4oZa_2lwLAN9FZw",
            old_tok,
            account_email="@dharmagathaepic",
            channel_id="UCSgIxfNl4oZa_2lwLAN9FZw",
            channel_title="DharmaGatha (धर्मगाथा)",
            scopes=old_tok["scopes"],
        )

        # Incoming token adds youtube.force-ssl
        upgraded_tok = dict(old_tok)
        upgraded_tok["refresh_token"] = "new_force_ssl_ref"
        upgraded_tok["scopes"] = [
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube.force-ssl",
        ]
        tok_file = self.root / "youtube_oauth_token_dharmagatha.json"
        tok_file.write_text(json.dumps(upgraded_tok), encoding="utf-8")
        cfg = OmniStudioConfig()
        cfg.youtube_token_file = tok_file

        with (
            patch.dict("os.environ", {"OMNI_DISABLE_CLOUD_SYNC": "1"}),
            patch("backend.agent4_youtube_publisher._credentials_from_token_dict", return_value=None),
        ):
            chs = hydrate_all_youtube_channels(cfg, self.db)
        dg = next(c for c in chs if c["channel_id"] == "UCSgIxfNl4oZa_2lwLAN9FZw")
        self.assertIn("https://www.googleapis.com/auth/youtube.force-ssl", dg["token_dict"]["scopes"])
        self.assertEqual(dg["token_dict"]["refresh_token"], "new_force_ssl_ref")

    def test_topic_aware_bgm_preset_routes_bal_krishna_to_devotional_flute_and_war_to_drums(self) -> None:
        war_p = "⚔️ Epic Mythological & Mahabharata War (Shankh, Pakhawaj, Taiko & Brass)"
        dev_p = "🪔 Indian Devotional & Bhakti (Bansuri Flute, Tanpura, Sitar & Strings)"
        self.assertEqual(
            resolve_topic_aware_bgm_preset(
                "Makhan Chor Bal Shri Krishna: Vrindavan Leela with Maa Yashoda",
                war_p,
                channel_title="DharmaGatha (धर्मगाथा)",
                niche="Religious & Devotional",
            ),
            dev_p,
        )
        self.assertEqual(
            resolve_topic_aware_bgm_preset(
                "Kurukshetra Mahabharat Yudh: Barbarik vs Karna",
                war_p,
                channel_title="DharmaGatha (धर्मगाथा)",
                niche="Religious & Devotional",
            ),
            war_p,
        )
        self.assertNotIn("Nano Banana Pro", get_flow_nano_banana_models("highest"))

    def test_repetition_audit_allows_mid_video_micro_retention_subscribe_cta(self) -> None:
        sample_lines = [
            "Morning mist drifts across Gokul courtyard as clay pots chill near the wooden pillar.",
            "Inside the quiet kitchen, fresh butter gleams white inside a high hanging earthen matki.",
            "Little footsteps tiptoe softly across cool terracotta tiles while sparrows chirp overhead.",
            "Young friends stack wooden stools carefully beneath the carved teak ceiling beam.",
            "If you are enjoying this episode, please subscribe and hit the bell icon right now!",
            "Golden sunlight catches a laughing smile as warm cream spills onto tiny palms.",
            "Mother enters carrying brass lamps and pauses beside the open doorway in surprise.",
            "Gentle flute notes echo down Yamuna riverbanks while cows graze beneath kadamba trees.",
            "Timeless devotion reminds every household that pure affection outweighs strict formality.",
            "Share your favorite childhood memory below and watch our next Vrindavan episode!",
        ]
        scenes = []
        for idx, vo in enumerate(sample_lines, start=1):
            phase = "Micro_Retention_Loop" if idx == 5 else ("Outro_CTA" if idx == 10 else "Core_Act")
            scenes.append(
                SceneClipSpec(
                    scene_index=idx,
                    beat_phase=phase,
                    chapter_label=f"Ch {idx}",
                    duration_sec=8.0,
                    visual_prompt_veo_omni=f"Scene {idx} visual action.",
                    voiceover_text=vo,
                )
            )
        audit_ok = audit_script_repetition(scenes)
        self.assertTrue(audit_ok["ok"], f"Mid-video Micro_Retention_Loop CTA should not be flagged: {audit_ok}")

        # Premature subscribe inside early Core_Act scene MUST still be flagged
        scenes[2].voiceover_text = "Please subscribe immediately and click notifications right away!"
        audit_bad = audit_script_repetition(scenes)
        self.assertFalse(audit_bad["ok"])
        self.assertIn(3, audit_bad["phase_loop_scenes"])

    def test_primary_language_subtitle_is_auto_default_and_external_chrome_uploader_marks_tasks(self) -> None:
        pdir = self.root / "omni_ep1"
        (pdir / "dubs" / "ta-IN").mkdir(parents=True, exist_ok=True)
        (pdir / "renders").mkdir(parents=True, exist_ok=True)
        aud_p = pdir / "dubs" / "ta-IN" / "dub_ta-IN.m4a"
        srt_p = pdir / "dubs" / "ta-IN" / "dub_ta-IN.srt"
        th_p = pdir / "dubs" / "ta-IN" / "thumb_ta-IN.jpg"
        prim_srt = pdir / "dubs" / "hi-IN_primary.srt"
        for fp in (aud_p, srt_p, th_p, prim_srt):
            fp.write_bytes(b"DATA" * 64)

        dub_man = {
            "primary_captions": {"long": str(prim_srt)},
            "languages": {
                "ta-IN": {
                    "youtube_code": "ta",
                    "native_name": "தமிழ்",
                    "title": "பால ஸ்ரீ கிருஷ்ணா",
                    "description": "விளக்கம்",
                    "m4a_path": str(aud_p),
                    "srt_path": str(srt_p),
                    "thumbnail_path": str(th_p),
                }
            },
        }
        (pdir / "dubs" / "dub_manifest.json").write_text(json.dumps(dub_man), encoding="utf-8")

        plan = {"primary_code": "hi-IN", "primary_youtube_code": "hi", "targets": ["ta-IN"]}
        tasks = _build_studio_tasks(dub_man, "long", plan)
        self.assertEqual(tasks["hi-IN"]["subtitle"], "auto_default")
        self.assertEqual(tasks["ta-IN"]["audio"], "pending")
        self.assertEqual(tasks["ta-IN"]["subtitle"], "pending")
        self.assertEqual(tasks["ta-IN"]["thumbnail"], "pending")

        pid = self.db.create_project(
            topic="Bal Shri Krishna Makhan Leela",
            niche="Religious & Devotional",
            language_tone="Hindi (Expressive Storytelling)",
            target_minutes=6.5,
            target_channel_id="UCSgIxfNl4oZa_2lwLAN9FZw",
            target_channel_title="DharmaGatha (धर्मगाथा)",
        )
        self.db.update_project_stage(
            pid,
            status="published",
            youtube_video_id="-GVeCtVWTzY",
            agent1_data={
                "topic": "Bal Shri Krishna Makhan Leela",
                "niche": "Religious & Devotional",
                "language_tone": "Hindi (Expressive Storytelling)",
                "target_duration_minutes": 6.5,
                "selected_title": "Bal Shri Krishna Makhan Leela",
                "title_options": ["Bal Shri Krishna Makhan Leela"],
                "seo_description": "Desc",
                "tags": [f"t{i}" for i in range(20)],
                "storyboard_beats": [],
            },
            agent3_data={
                "project_dir": str(pdir),
                "video_16x9_path": "",
                "video_9x16_shorts_path": "",
                "thumbnail_16x9_path": "",
                "ass_subtitles_16x9_path": "",
                "ass_subtitles_9x16_path": "",
                "bgm_stem_path": "",
                "final_duration_sec": 390.0,
                "shorts_duration_sec": 18.0,
                "scene_count_rendered": 35,
                "exact_chapters_text": "00:00 Hook",
            },
        )
        seeded = ensure_project_publish_manifest_seeded(pid, db=self.db)
        self.assertIsNotNone(seeded)

        fake_node_stdout = json.dumps(
            {
                "ok": True,
                "videos": [
                    {
                        "project_id": pid,
                        "role": "long",
                        "video_id": "-GVeCtVWTzY",
                        "items": [
                            {"project_id": pid, "role": "long", "video_id": "-GVeCtVWTzY", "lang_code": "ta-IN", "item": "audio", "status": "done", "note": "Uploaded .m4a"},
                            {"project_id": pid, "role": "long", "video_id": "-GVeCtVWTzY", "lang_code": "ta-IN", "item": "subtitle", "status": "done", "note": "Uploaded .srt"},
                            {"project_id": pid, "role": "long", "video_id": "-GVeCtVWTzY", "lang_code": "ta-IN", "item": "thumbnail", "status": "done", "note": "Uploaded .jpg"},
                        ],
                    }
                ],
            }
        )
        fake_proc = MagicMock()
        fake_proc.stderr = iter(['OMNI_PROGRESS:{"event":"item_upload","item":"audio","lang_code":"ta-IN","video_id":"-GVeCtVWTzY","role":"long"}\n'])
        fake_proc.stdout.read.return_value = fake_node_stdout
        fake_proc.wait.return_value = 0

        with (
            patch("backend.studio_dub_uploader.is_external_chrome_available", return_value=True),
            patch("subprocess.Popen", return_value=fake_proc),
        ):
            # Call with project_id=None (Sidebar global scan via db.list_projects() summary rows!)
            res = upload_pending_studio_dubs(project_id=None, db=self.db)

        self.assertTrue(res["ok"])
        self.assertEqual(res["browser_items_done"], 3)
        updated_man = load_publish_manifest(pdir)
        ta_st = updated_man["videos"][0]["studio_tasks"]["ta-IN"]
        self.assertEqual(ta_st["audio"], "done")
        self.assertEqual(ta_st["subtitle"], "done")
        self.assertEqual(ta_st["thumbnail"], "done")


if __name__ == "__main__":
    unittest.main()

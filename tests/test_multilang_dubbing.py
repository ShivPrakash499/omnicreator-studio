"""Unit & end-to-end tests for Global Multi-Language Dubbing, Channel Language Profiles & YouTube Localization API."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
import wave
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import imageio_ffmpeg
from PIL import Image

from backend.agent4_youtube_publisher import YOUTUBE_SCOPES, push_youtube_localizations_and_captions
from backend.config import SUPPORTED_LANGUAGES, OmniStudioConfig, get_language_voice_profile
from backend.multilang_dubbing import (
    DUB_LANGUAGE_PRESETS,
    GLOBAL_DUB_LANGUAGES,
    INDIAN_DUB_LANG_CODES,
    INDIAN_DUB_STYLES,
    generate_multilang_dub_pack,
    infer_default_channel_language,
    infer_primary_dub_code,
    infer_youtube_default_language,
    load_project_dub_manifest,
)
from backend.schemas import (
    Agent1Output,
    Agent2Output,
    Agent3Output,
    RenderedSceneArtifact,
    SceneClipSpec,
    StoryboardBeat,
)
from storage.db import OmniDatabase


class MultiLangDubbingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.db = OmniDatabase(self.root / "dub_test.db")

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_global_dub_catalog_covers_master_europe_latam_and_india(self) -> None:
        expected_codes = {
            "en-US",
            "de-DE", "fr-FR", "es-ES", "it-IT", "pt-PT",
            "es-MX", "pt-BR",
            "hi-IN", "ta-IN", "te-IN", "bn-IN", "mr-IN", "kn-IN",
        }
        self.assertEqual(set(GLOBAL_DUB_LANGUAGES.keys()), expected_codes)
        self.assertIn("https://www.googleapis.com/auth/youtube.force-ssl", YOUTUBE_SCOPES)
        self.assertEqual(len(DUB_LANGUAGE_PRESETS), 5)
        self.assertIn("english_mix", INDIAN_DUB_STYLES)
        self.assertIn("pure_native", INDIAN_DUB_STYLES)
        for ic in INDIAN_DUB_LANG_CODES:
            self.assertTrue(GLOBAL_DUB_LANGUAGES[ic].get("english_mix_prompt_name"), f"Missing english_mix_prompt_name for {ic}")

        for code, meta in GLOBAL_DUB_LANGUAGES.items():
            self.assertTrue(meta["edge_voice"], f"Missing edge_voice for {code}")
            self.assertTrue(meta["youtube_code"], f"Missing youtube_code for {code}")

        # Smart primary channel language inference
        self.assertIn("Hindi", infer_default_channel_language("DharmaGatha (धर्मगाथा)", "Religious & Devotional"))
        self.assertIn("Hinglish", infer_default_channel_language("TopperLab 3D", "Education"))
        self.assertIn("English", infer_default_channel_language("historic", "History & Geopolitics"))

        # Primary voice profiles resolve cleanly across all SUPPORTED_LANGUAGES
        for lang in SUPPORTED_LANGUAGES:
            vp = get_language_voice_profile(lang)
            self.assertTrue(vp["edge_voice"])
            self.assertTrue(vp["language_code"])

        self.assertEqual(infer_primary_dub_code("Hindi (Expressive Storytelling)"), "hi-IN")
        self.assertEqual(infer_primary_dub_code("Hinglish (Spirited Indian Mentor)"), "hi-IN")
        self.assertEqual(infer_primary_dub_code("English (Global Dynamic)"), "en-US")
        self.assertEqual(infer_youtube_default_language("Spanish - LATAM (Español Latino)"), "es-419")

    def test_channel_profile_persists_default_language_and_dub_targets(self) -> None:
        self.db.upsert_channel_profile(
            "UC_DHARMA",
            channel_title="DharmaGatha",
            default_niche="Religious & Devotional",
            default_language="Hindi (Expressive Storytelling)",
            default_dub_languages=["en-US", "ta-IN", "te-IN", "bn-IN", "mr-IN", "es-MX"],
        )
        prof = self.db.get_channel_profile("UC_DHARMA")
        self.assertIsNotNone(prof)
        self.assertEqual(prof["default_language"], "Hindi (Expressive Storytelling)")
        self.assertEqual(
            json.loads(prof["default_dub_languages"]),
            ["en-US", "ta-IN", "te-IN", "bn-IN", "mr-IN", "es-MX"],
        )

    def test_generate_multilang_dub_pack_frame_locked_m4a_srt_remux_and_zip(self) -> None:
        proj_dir = self.root / "proj_dub_e2e"
        audio_dir = proj_dir / "audio"
        renders_dir = proj_dir / "renders"
        custom_dir = proj_dir / "custom_assets"
        for d in (audio_dir, renders_dir, custom_dir):
            d.mkdir(parents=True, exist_ok=True)

        # Create dummy BGM WAV (11s) + master 9s MP4 + scene 1 .events.json sidecar
        bgm_p = audio_dir / "topic_film_score_bgm.wav"
        with wave.open(str(bgm_p), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(b"\x00\x00" * (24000 * 11))

        clip1 = custom_dir / "scene_001_threejs.mp4"
        clip1.with_suffix(".events.json").write_text(
            json.dumps({
                "duration_sec": 3.0,
                "fps": 24,
                "sfx_events": [{"t": 0.6, "sfx": "switch_snap", "gain": 0.9}, {"t": 2.0, "sfx": "power_bloom", "gain": 0.9}],
            }),
            encoding="utf-8",
        )
        master_mp4 = renders_dir / "OMNI_FINAL_16x9_1080p.mp4"
        thumb_base = renders_dir / "thumbnail_16x9.png"
        Image.new("RGB", (1280, 720), (14, 24, 42)).save(thumb_base, format="PNG")
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        subprocess.run(
            [
                ff, "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:d=9.0:r=24",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", "9.0", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(master_mp4),
            ],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        a1 = Agent1Output(
            topic="How Electricity Actually Travels",
            niche="Science & Space",
            language_tone="English (Global Dynamic)",
            title_options=["How Electricity Actually Travels", "T2", "T3"],
            selected_title="How Electricity Actually Travels",
            seo_description="Electricity flows through electromagnetic fields, not electrons.",
            tags=[f"tag{i}" for i in range(1, 22)],
            storyboard_beats=[
                StoryboardBeat(
                    beat_id=i, phase=ph, beat_title=f"Beat {i}",
                    start_sec=(i - 1) * 3.0, duration_sec=3.0, narrative_summary=f"Beat {i}", visual_direction="Circuit",
                )
                for i, ph in enumerate(("Visual_Hook_0_45s", "Core_Act", "Climax_Aha"), start=1)
            ],
            hook_script_0_45s="Electricity does not flow inside wires.",
            climax_misconception_aha="Poynting fields deliver the power.",
            outro_cta_script="Subscribe for more science!",
        )
        a2 = Agent2Output(
            topic=a1.topic,
            niche=a1.niche,
            language_tone=a1.language_tone,
            total_scenes=3,
            total_estimated_duration_sec=9.0,
            scenes=[
                SceneClipSpec(
                    scene_index=1, beat_phase="Visual_Hook_0_45s", chapter_label="The Switch Myth",
                    start_sec=0.0, duration_sec=3.0, asset_mode="custom_upload",
                    custom_asset_path=str(clip1),
                    visual_prompt_veo_omni="Battery and bulb circuit",
                    voiceover_text="Flip a light switch and the bulb turns on instantly.",
                    on_screen_callout="POYNTING FIELD",
                ),
                SceneClipSpec(
                    scene_index=2, beat_phase="Core_Act", chapter_label="Field Energy",
                    start_sec=3.0, duration_sec=3.0, asset_mode="ai_video",
                    visual_prompt_veo_omni="Electromagnetic field rings",
                    voiceover_text="Energy travels through the invisible field outside the copper wire.",
                    on_screen_callout="S = E x B",
                ),
                SceneClipSpec(
                    scene_index=3, beat_phase="Climax_Aha", chapter_label="The Poynting Proof",
                    start_sec=6.0, duration_sec=3.0, asset_mode="ai_video",
                    visual_prompt_veo_omni="Glowing bulb and formula",
                    voiceover_text="That is why power reaches the bulb at near light speed.",
                    on_screen_callout="LIGHT SPEED FLOW",
                ),
            ],
        )
        a3 = Agent3Output(
            project_dir=str(proj_dir),
            video_16x9_path=str(master_mp4),
            video_9x16_shorts_path="",
            thumbnail_16x9_path=str(thumb_base),
            ass_subtitles_9x16_path="",
            bgm_stem_path=str(bgm_p),
            final_duration_sec=9.0,
            shorts_duration_sec=0.0,
            scene_count_rendered=3,
            exact_chapters_text="00:00 The Switch Myth\n00:03 Field Energy\n00:06 The Poynting Proof",
            scene_artifacts=[
                RenderedSceneArtifact(scene_index=1, audio_path="", actual_audio_duration_sec=3.0, visual_path="", asset_source="threejs_3d_engine"),
                RenderedSceneArtifact(scene_index=2, audio_path="", actual_audio_duration_sec=3.0, visual_path="", asset_source="threejs_3d_engine"),
                RenderedSceneArtifact(scene_index=3, audio_path="", actual_audio_duration_sec=3.0, visual_path="", asset_source="threejs_3d_engine"),
            ],
        )

        cfg = OmniStudioConfig(projects_dir=self.root, gemini_api_key="")
        target_langs = ["de-DE", "es-MX", "pt-BR", "hi-IN", "ta-IN"]
        with patch.object(OmniStudioConfig, "has_valid_gemini_key", False):
            manifest = generate_multilang_dub_pack(
                project_id="proj_dub_e2e",
                agent1=a1,
                agent2=a2,
                agent3=a3,
                target_lang_codes=target_langs,
                remux_regional_mp4=True,
                generate_thumbnails=True,
                offline_tts_only=True,
                config=cfg,
                db=self.db,
                task_key="dub_task_1",
            )

        self.assertEqual(set(manifest["languages"].keys()), set(target_langs))
        for lc in target_langs:
            entry = manifest["languages"][lc]
            m4a_p = Path(entry["m4a_path"])
            srt_p = Path(entry["srt_path"])
            mp4_p = Path(entry["remux_mp4_path"])
            th_p = Path(entry["thumbnail_path"])
            self.assertTrue(m4a_p.exists() and m4a_p.stat().st_size > 2048, f"Missing .m4a for {lc}")
            self.assertTrue(srt_p.exists() and "00:00:00,000 -->" in srt_p.read_text(encoding="utf-8"))
            self.assertTrue(mp4_p.exists() and mp4_p.stat().st_size > 8192, f"Missing remuxed .mp4 for {lc}")
            self.assertTrue(th_p.is_file() and th_p.stat().st_size > 4096, f"Missing localized thumb for {lc}")
            with Image.open(th_p) as im:
                self.assertEqual(im.size, (1280, 720))
            self.assertAlmostEqual(float(entry["duration_sec"]), 9.0, delta=0.12)

        # ZIP pack contains manifest + every .m4a, .srt & localized thumb .jpg
        zip_p = Path(manifest["zip_path"])
        self.assertTrue(zip_p.exists())
        with zipfile.ZipFile(zip_p, "r") as zf:
            names = set(zf.namelist())
            self.assertIn("dub_manifest.json", names)
            for lc in target_langs:
                self.assertIn(f"{lc}/dub_{lc}.m4a", names)
                self.assertIn(f"{lc}/dub_{lc}.srt", names)
                self.assertIn(f"{lc}/thumb_{lc}.jpg", names)

        # Manifest reloads cleanly from disk
        reloaded = load_project_dub_manifest(proj_dir)
        self.assertEqual(set(reloaded["languages"].keys()), set(target_langs))

        # Smart skip_existing cache reuses existing dubs & thumbnails without re-translating or re-synthesizing!
        with (
            patch.object(OmniStudioConfig, "has_valid_gemini_key", False),
            patch("backend.multilang_dubbing.translate_project_for_dub_language") as spy_tr,
            patch("backend.multilang_dubbing._batch_synthesize_language_voice_pcm") as spy_tts,
            patch("backend.multilang_dubbing.translate_thumbnail_copy_batch") as spy_th_tr,
        ):
            manifest_cached = generate_multilang_dub_pack(
                project_id="proj_dub_e2e",
                agent1=a1,
                agent2=a2,
                agent3=a3,
                target_lang_codes=target_langs,
                remux_regional_mp4=True,
                generate_thumbnails=True,
                skip_existing=True,
                offline_tts_only=True,
                config=cfg,
                db=self.db,
                task_key="dub_task_cached",
            )
        spy_tr.assert_not_called()
        spy_tts.assert_not_called()
        spy_th_tr.assert_not_called()
        self.assertEqual(set(manifest_cached["languages"].keys()), set(target_langs))

    def test_push_youtube_localizations_and_captions_api_and_403_graceful_fallback(self) -> None:
        srt_de = self.root / "dub_de-DE.srt"
        srt_de.write_text("1\n00:00:00,000 --> 00:00:03,000\nHallo Welt\n", encoding="utf-8")
        srt_hi = self.root / "dub_hi-IN.srt"
        srt_hi.write_text("1\n00:00:00,000 --> 00:00:03,000\nनमस्ते दुनिया\n", encoding="utf-8")

        manifest = {
            "languages": {
                "de-DE": {"youtube_code": "de", "native_name": "Deutsch", "title": "Wie Strom wirklich fließt", "description": "Deutsche Beschreibung", "srt_path": str(srt_de)},
                "hi-IN": {"youtube_code": "hi", "native_name": "हिन्दी", "title": "बिजली असल में कैसे चलती है", "description": "हिन्दी विवरण", "srt_path": str(srt_hi)},
            }
        }
        fake_creds = MagicMock()
        fake_creds.token = "fake_token"

        # Case 1: Full success (localizations + captions uploaded)
        def _fake_get(url, **kwargs):
            r = MagicMock()
            r.status_code = 200
            if "videos" in url:
                r.json.return_value = {"items": [{"id": "VID123", "snippet": {"title": "Orig", "description": "Desc", "categoryId": "27"}, "localizations": {}}]}
            else:
                r.json.return_value = {"items": []}
            return r

        put_payloads = []

        def _fake_put(url, **kwargs):
            put_payloads.append(kwargs.get("json"))
            r = MagicMock()
            r.status_code = 200
            return r

        cap_calls = []

        def _fake_request(method, url, **kwargs):
            cap_calls.append((method, url))
            r = MagicMock()
            r.status_code = 200
            return r

        with (
            patch("backend.agent4_youtube_publisher.get_valid_youtube_credentials", return_value=(fake_creds, {"channel_id": "UC1"})),
            patch("backend.agent4_youtube_publisher.requests.get", side_effect=_fake_get),
            patch("backend.agent4_youtube_publisher.requests.put", side_effect=_fake_put),
            patch("backend.agent4_youtube_publisher.requests.request", side_effect=_fake_request),
        ):
            res = push_youtube_localizations_and_captions("VID123", manifest, default_language="en", db=self.db)

        self.assertTrue(res["ok"])
        self.assertEqual(res["localizations_pushed"], ["de", "hi"])
        self.assertEqual(res["captions_uploaded"], ["de", "hi"])
        self.assertFalse(res["captions_need_reauth"])
        self.assertEqual(put_payloads[0]["localizations"]["de"]["title"], "Wie Strom wirklich fließt")
        self.assertEqual(put_payloads[0]["snippet"]["defaultLanguage"], "en")
        self.assertEqual(len(cap_calls), 2)

        # Case 2: Legacy token missing youtube.force-ssl (403 on captions) still succeeds on localizations!
        def _fake_get_403_caps(url, **kwargs):
            r = MagicMock()
            if "videos" in url:
                r.status_code = 200
                r.json.return_value = {"items": [{"id": "VID123", "snippet": {"title": "Orig", "description": "Desc", "categoryId": "27"}}]}
            else:
                r.status_code = 403
            return r

        with (
            patch("backend.agent4_youtube_publisher.get_valid_youtube_credentials", return_value=(fake_creds, {"channel_id": "UC1"})),
            patch("backend.agent4_youtube_publisher.requests.get", side_effect=_fake_get_403_caps),
            patch("backend.agent4_youtube_publisher.requests.put", side_effect=_fake_put),
        ):
            res_403 = push_youtube_localizations_and_captions("VID123", manifest, default_language="en", db=self.db)

        self.assertTrue(res_403["ok"])
        self.assertEqual(res_403["localizations_pushed"], ["de", "hi"])
        self.assertEqual(res_403["captions_uploaded"], [])
        self.assertTrue(res_403["captions_need_reauth"])
        self.assertIn("youtube.force-ssl", res_403["message"])


if __name__ == "__main__":
    unittest.main()

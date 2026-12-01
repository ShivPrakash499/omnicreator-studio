"""Unit tests ensuring Agent 3 NEVER silently writes Python placeholder plates into real AI renders."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.agent3_media_composer import (
    _render_kinetic_cinematic_plate,
    generate_scene_keyframe_image,
    is_python_fallback_plate,
)
from backend.config import OmniStudioConfig
from backend.schemas import SceneClipSpec


class Agent3NoCodePlatesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.scene = SceneClipSpec(
            scene_index=9,
            chapter_label="Sacred Temple",
            visual_prompt_veo_omni="Wide aerial view over an ancient Himalayan stone temple at twilight with glowing brass diyas.",
            voiceover_text="Narration line long enough for schema validation.",
            on_screen_callout="Why Does Shiva Grant Boons?",
        )

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_detects_tagged_and_untagged_python_plates_vs_real_images(self) -> None:
        plate_p = self.root / "scene_009_keyframe.png"
        _render_kinetic_cinematic_plate(
            plate_p,
            scene=self.scene,
            topic="Mahadev",
            niche="Religious & Devotional",
            size=(1280, 720),
        )
        self.assertTrue(is_python_fallback_plate(plate_p))

        # Re-save stripping PNG metadata to simulate legacy untagged plates on disk
        from PIL import Image

        legacy_p = self.root / "legacy_plate.png"
        with Image.open(plate_p) as im:
            im.convert("RGB").save(legacy_p, format="PNG")
        self.assertTrue(is_python_fallback_plate(legacy_p))

        # Verify real photographic studio images are NOT falsely flagged
        real_img = Path(__file__).resolve().parent.parent / "assets" / "ui" / "tpl_mythology.jpg"
        if real_img.exists():
            self.assertFalse(is_python_fallback_plate(real_img))

    def test_generate_keyframe_refuses_silent_plate_on_total_failure(self) -> None:
        out_p = self.root / "scene_009_keyframe.png"
        cfg = OmniStudioConfig()
        cfg.gemini_api_key = "test-key"

        fake_client = MagicMock()
        fake_client.models.generate_content.side_effect = RuntimeError("429 RESOURCE_EXHAUSTED")
        fake_client.models.generate_images.side_effect = RuntimeError("429 RESOURCE_EXHAUSTED")

        with (
            patch("backend.agent3_media_composer.get_vertex_adc_credentials", return_value=(object(), "test-proj")),
            patch("backend.agent3_media_composer.get_genai_client", return_value=fake_client),
            patch("backend.agent3_media_composer._pace_vertex_image_call"),
            patch("backend.agent3_media_composer._check_daily_budget_or_raise"),
            patch("time.sleep"),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                generate_scene_keyframe_image(
                    self.scene,
                    out_p,
                    topic="Mahadev",
                    niche="Religious & Devotional",
                    allow_fallback_plate=False,
                    config=cfg,
                )
        self.assertIn("No placeholder plate was written", str(ctx.exception))
        self.assertFalse(out_p.exists())

    def test_generate_keyframe_falls_back_to_imagen3_before_failing(self) -> None:
        out_p = self.root / "scene_009_imagen.png"
        cfg = OmniStudioConfig()
        cfg.gemini_api_key = "test-key"

        fake_client = MagicMock()
        fake_client.models.generate_content.side_effect = RuntimeError("429 RESOURCE_EXHAUSTED")

        fake_img_obj = MagicMock()
        fake_img_obj.image.image_bytes = b"\x89PNG\r\n\x1a\n" + (b"X" * 16384)
        fake_im_resp = MagicMock()
        fake_im_resp.generated_images = [fake_img_obj]
        fake_client.models.generate_images.return_value = fake_im_resp

        with (
            patch("backend.agent3_media_composer.get_vertex_adc_credentials", return_value=(object(), "test-proj")),
            patch("backend.agent3_media_composer.get_genai_client", return_value=fake_client),
            patch("backend.agent3_media_composer._pace_vertex_image_call"),
            patch("backend.agent3_media_composer._check_daily_budget_or_raise"),
            patch("backend.agent3_media_composer._record_paid_api_spend"),
            patch("time.sleep"),
        ):
            path, tag = generate_scene_keyframe_image(
                self.scene,
                out_p,
                topic="Mahadev",
                niche="Religious & Devotional",
                allow_fallback_plate=False,
                config=cfg,
            )
        self.assertEqual(path, out_p)
        self.assertIn("vertex_imagen(imagen-3.0-generate-002)", tag)
        self.assertTrue(out_p.exists())


if __name__ == "__main__":
    unittest.main()

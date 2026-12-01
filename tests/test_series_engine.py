"""Unit & continuity integration tests for OMNI STUDIO: THE SERIES ENGINE."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import PropertyMock, patch

from PIL import Image

from backend.agent1_seo_storyboard import run_agent1_seo_and_storyboard
from backend.agent2_scene_scripter import run_agent2_scene_scripting
from backend.config import OmniStudioConfig, parse_characters_from_bible
from backend.renderers.ai_video import (
    SERIES_NEGATIVE_VISUAL_CONSTRAINTS,
    resolve_series_anchor_bytes,
    sanitize_and_lock_series_visual_prompt,
    validate_visual_prompt_constraints,
)
from backend.series_engine import (
    build_series_episode_context,
    format_series_character_bible_text,
    generate_series_bible_and_cast,
    record_episode_continuity,
)
from storage.db import OmniDatabase


class SeriesEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.db = OmniDatabase(self.root / "series_test.db")
        self.offline_cfg = OmniStudioConfig(gemini_api_key="")

        p_key = patch.object(
            OmniStudioConfig,
            "has_valid_gemini_key",
            new_callable=PropertyMock,
            return_value=False,
        )
        p_key.start()
        self.addCleanup(p_key.stop)

        p_yt = patch(
            "backend.agent1_seo_storyboard.fetch_youtube_autocomplete_keywords",
            return_value=[],
        )
        p_yt.start()
        self.addCleanup(p_yt.stop)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_sqlite_series_crud_and_episode_ordering(self) -> None:
        bible = generate_series_bible_and_cast(
            title="The Iron Crown Syndicate",
            premise="1920s gang empire fighting corrupt lawmen",
            sub_niche="1920s Crime Saga (Peaky Blinders)",
            language_tone="Hinglish (Spirited Indian Mentor)",
            num_characters=3,
            config=self.offline_cfg,
        )
        sid = self.db.create_series(
            bible.title,
            bible.premise,
            bible.sub_niche,
            bible.language_tone,
            bible_data=bible.model_dump(),
        )
        rec = self.db.get_series(sid)
        self.assertIsNotNone(rec)
        self.assertEqual(rec["title"], "The Iron Crown Syndicate")
        self.assertEqual(len(rec["bible_data"]["characters"]), 3)
        # Check period wardrobe terms are locked cleanly
        joined_cast = format_series_character_bible_text(bible)
        self.assertIn("flat cap", joined_cast.lower())
        parsed = parse_characters_from_bible(joined_cast)
        self.assertGreaterEqual(len(parsed), 2)

        # Create Episode 2 before Episode 1 to verify episode_number ASC ordering
        p2 = self.db.create_project("Betrayal at the Docks", bible.sub_niche, bible.language_tone, 6.0, series_id=sid, episode_number=2)
        p1 = self.db.create_project("The Midnight Deal", bible.sub_niche, bible.language_tone, 6.0, series_id=sid, episode_number=1)
        eps = self.db.list_series_episodes(sid)
        self.assertEqual([e["id"] for e in eps], [p1, p2])
        self.assertEqual([e["episode_number"] for e in eps], [1, 2])

    def test_prison_break_bible_and_visual_constraint_guard(self) -> None:
        bible = generate_series_bible_and_cast(
            title="Cellblock Zero",
            premise="An architect infiltrates prison to break out his framed brother",
            sub_niche="Prison Escape Thriller (Prison Break)",
            language_tone="English (Global Dynamic)",
            num_characters=3,
            config=self.offline_cfg,
        )
        self.assertGreaterEqual(len(bible.characters), 3)
        self.assertTrue("prison" in bible.world_rules.lower() or "penitentiary" in bible.world_rules.lower())

        dirty = (
            "Camera crew films with an ARRI Alexa on a tripod while Vikram holds a smartphone in a 1920s street."
        )
        violations = validate_visual_prompt_constraints(dirty, period_era="1920s Crime Saga (Peaky Blinders)")
        self.assertTrue(any("camera_hardware" in v for v in violations))
        self.assertTrue(any("period_anachronism" in v for v in violations))

        locked = sanitize_and_lock_series_visual_prompt(
            dirty,
            character_bible=format_series_character_bible_text(bible),
            world_rules=bible.world_rules,
            period_era="1920s Crime Saga (Peaky Blinders)",
        )
        self.assertIn(SERIES_NEGATIVE_VISUAL_CONSTRAINTS, locked)
        positive_prompt = locked.split("NEGATIVE VISUAL GUARD:")[0].lower()
        self.assertNotIn("smartphone", positive_prompt)
        self.assertNotIn("arri", positive_prompt)
        self.assertEqual(
            validate_visual_prompt_constraints(locked, period_era="1920s Crime Saga (Peaky Blinders)"),
            [],
        )

    def test_series_anchor_resolution_prefers_series_portrait(self) -> None:
        ser_port = self.root / "lead_series.png"
        proj_port = self.root / "proj_anchor.png"
        Image.new("RGB", (512, 512), (20, 40, 80)).save(ser_port, format="PNG")
        Image.new("RGB", (512, 512), (80, 20, 20)).save(proj_port, format="PNG")

        # Ensure file > 8KB by appending PNG comment chunk or saving detailed image
        ser_port.write_bytes(b"\x89PNG\r\n\x1a\n" + (b"S" * 12000))
        proj_port.write_bytes(b"\x89PNG\r\n\x1a\n" + (b"P" * 12000))

        raw, picked = resolve_series_anchor_bytes(
            series_lead_portrait_path=str(ser_port),
            project_anchor_path=proj_port,
        )
        self.assertEqual(picked, ser_port)
        self.assertIsNotNone(raw)
        self.assertIn(b"SSSS", raw)

    def test_episode_continuity_and_agent1_agent2_series_wiring(self) -> None:
        bible = generate_series_bible_and_cast(
            title="The Iron Crown Syndicate",
            premise="1920s gang empire in Birmingham",
            sub_niche="1920s Crime Saga (Peaky Blinders)",
            language_tone="Hinglish (Spirited Indian Mentor)",
            num_characters=2,
            config=self.offline_cfg,
        )
        sid = self.db.create_series(
            bible.title,
            bible.premise,
            bible.sub_niche,
            bible.language_tone,
            bible_data=bible.model_dump(),
        )
        bible.series_id = sid
        self.db.update_series_bible(sid, bible.model_dump())

        # Episode 1 Storyboard (forced offline fallback via setUp patch on has_valid_gemini_key=False)
        ctx1 = build_series_episode_context(bible, episode_number=1)
        a1_ep1 = run_agent1_seo_and_storyboard(
            topic="The Midnight Deal at Garrison",
            niche=bible.sub_niche,
            language_tone=bible.language_tone,
            target_duration_minutes=3.0,
            series_context=ctx1,
            config=self.offline_cfg,
        )
        self.assertEqual(a1_ep1.series_id, sid)
        self.assertEqual(a1_ep1.episode_number, 1)
        self.assertIn("Vikram", a1_ep1.character_bible)
        self.assertTrue(bool(a1_ep1.next_episode_cliffhanger.strip()))

        p1 = self.db.create_project("The Midnight Deal", bible.sub_niche, bible.language_tone, 3.0, series_id=sid, episode_number=1)
        updated_bible = record_episode_continuity(self.db, sid, 1, p1, a1_ep1)
        self.assertIsNotNone(updated_bible)

        # Build Episode 2 context -> inherits Episode 1 cliffhanger!
        ctx2 = build_series_episode_context(updated_bible, episode_number=2)
        self.assertEqual(ctx2["previous_cliffhanger"], a1_ep1.next_episode_cliffhanger[:240])

        a1_ep2 = run_agent1_seo_and_storyboard(
            topic="Retaliation at the Shipyard",
            niche=bible.sub_niche,
            language_tone=bible.language_tone,
            target_duration_minutes=3.0,
            series_context=ctx2,
            config=self.offline_cfg,
        )
        self.assertEqual(a1_ep2.episode_number, 2)
        self.assertEqual(a1_ep2.previous_episode_recap, ctx2["previous_cliffhanger"])

        a2_ep2 = run_agent2_scene_scripting(
            a1_ep2,
            target_scene_count=12,
            cinema_preset=bible.cinema_preset,
            series_context=ctx2,
            config=self.offline_cfg,
        )
        self.assertEqual(len(a2_ep2.scenes), 12)
        self.assertTrue(
            all(SERIES_NEGATIVE_VISUAL_CONSTRAINTS in s.visual_prompt_veo_omni for s in a2_ep2.scenes)
        )


if __name__ == "__main__":
    unittest.main()

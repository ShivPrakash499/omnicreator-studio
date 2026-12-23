"""Regression tests for DharmaGatha & parallel-processing Character Lock fixes."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch

from backend.agent3_media_composer import (
    generate_scene_keyframe_image,
    resolve_and_ensure_cast_portraits,
)
from backend.config import (
    DHARMAGATHA_COMIC_PRESET,
    OmniStudioConfig,
    detect_scene_characters,
    parse_characters_from_bible,
)
from backend.flow_mcp_bridge import (
    _resolve_flow_char_ref_name,
    build_flow_mcp_scene_payloads,
    build_flow_mcp_zero_credit_image_payloads,
)
from backend.schemas import Agent1Output, Agent2Output, SceneClipSpec


def _fake_img_response(size: int = 16384) -> MagicMock:
    part = MagicMock()
    part.inline_data.data = b"\x89PNG\r\n\x1a\n" + (b"Z" * size)
    cand = MagicMock()
    cand.content.parts = [part]
    resp = MagicMock()
    resp.candidates = [cand]
    return resp


def _empty_img_response() -> MagicMock:
    cand = MagicMock()
    cand.content.parts = []
    resp = MagicMock()
    resp.candidates = [cand]
    return resp


class CharacterLockParserTests(unittest.TestCase):
    def test_samudra_manthan_excludes_attire_header_and_preserves_description(self) -> None:
        bible = (
            "Lord Shiva (Neelkanth Mahadev): Appears as a 30-year-old divine ascetic with a muscular frame. "
            "Attire: multi-strand rudraksha malas around neck and biceps, coiled king cobra around shoulders, "
            "and an authentic tiger-skin dhoti wrap, carrying a tall antique bronze Trishul."
        )
        chars = parse_characters_from_bible(bible, cinema_preset=DHARMAGATHA_COMIC_PRESET, niche="Religious & Devotional")
        names = [c["name"] for c in chars]
        self.assertEqual(names, ["Lord Shiva (Neelkanth Mahadev)"])
        self.assertNotIn("Attire", names)
        self.assertIn("tiger-skin dhoti", chars[0]["description"].lower())
        self.assertIn("graphic novel", chars[0]["portrait_prompt"].lower())

    def test_dattatreya_strips_role_parens_and_skips_attire(self) -> None:
        bible = (
            "Lord Dattatreya (Primary Protagonist): Radiant 28-year-old divine yogi with three serene faces. "
            "Attire: saffron silk dhoti and golden rudraksha garlands."
        )
        chars = parse_characters_from_bible(bible)
        self.assertEqual([c["name"] for c in chars], ["Lord Dattatreya"])
        self.assertNotIn("primary", chars[0]["tokens"])
        self.assertNotIn("protagonist", chars[0]["tokens"])
        self.assertIn("dattatreya", chars[0]["tokens"])

    def test_role_colon_prefix_extracts_real_character_names(self) -> None:
        bible = (
            "Primary Protagonist: Shri Krishna — 28-year-old divine charioteer with peacock crown and saffron pitambara. "
            "Secondary Character: Arjuna — 30-year-old archer with silver armor and Gandiva bow."
        )
        chars = parse_characters_from_bible(bible)
        self.assertEqual([c["name"] for c in chars], ["Shri Krishna", "Arjuna"])
        hits_k = detect_scene_characters("Krishna guides the golden chariot across Kurukshetra.", chars)
        self.assertEqual([c["name"] for c in hits_k], ["Shri Krishna"])
        hits_a = detect_scene_characters("Arjun lowers his bow in sorrow.", chars)
        self.assertEqual([c["name"] for c in hits_a], ["Arjuna"])

    def test_role_dash_prefix_and_karna_disguise_tags_stripped(self) -> None:
        b1 = (
            "Primary Protagonist - Lord Hanuman: Immortal Vanara warrior. "
            "Secondary Character - Lord Rama: Serene Ikshvaku prince."
        )
        c1 = parse_characters_from_bible(b1)
        self.assertEqual([c["name"] for c in c1], ["Lord Hanuman", "Lord Rama"])

        b2 = (
            "Suryaputra Karna (Primary): 28-year-old warrior with golden solar armor. "
            "Lord Indra in disguise (Secondary): elder brahmin asking for kavach."
        )
        c2 = parse_characters_from_bible(b2)
        self.assertEqual([c["name"] for c in c2], ["Suryaputra Karna", "Lord Indra"])
        self.assertNotIn("secondary", c2[1]["tokens"])
        self.assertNotIn("disguise", c2[1]["tokens"])

    def test_numbered_bible_and_alias_matching(self) -> None:
        bible = (
            "1. Lord Hanuman: Vanara warrior-sage with golden mace. "
            "2. Lord Rama: 32-year-old prince with Kodanda bow."
        )
        chars = parse_characters_from_bible(bible)
        self.assertEqual([c["name"] for c in chars], ["Lord Hanuman", "Lord Rama"])

        war = parse_characters_from_bible(
            "Bheem: mighty Pandava warrior with iron mace. "
            "Duryodhana: Kaurava prince in crimson silk."
        )
        hits = detect_scene_characters("Bhima faces Duryodhan in open ground.", war)
        self.assertEqual([c["name"] for c in hits], ["Bheem", "Duryodhana"])

    def test_pawan_dev_vayu_parenthetical_alias_preserved(self) -> None:
        bible = (
            "Bal Hanuman: 5-year-old divine child-vanara. "
            "Pawan Dev (Vayu): towering wind deity. "
            "Devaraj Indra: king of gods. "
            "Lord Brahma: four-faced creator."
        )
        chars = parse_characters_from_bible(bible)
        self.assertEqual(len(chars), 4)
        self.assertEqual(chars[1]["name"], "Pawan Dev (Vayu)")
        self.assertIn("vayu", chars[1]["tokens"])

    def test_protagonist_wrappers_primary_deity_and_attribute_headers_cleaned(self) -> None:
        b_wrap = (
            "PROTAGONIST (Bhima): 38-year-old warrior. "
            "ANTAGONIST (Duryodhana): 39-year-old king."
        )
        self.assertEqual([c["name"] for c in parse_characters_from_bible(b_wrap)], ["Bhima", "Duryodhana"])

        b_num_wrap = (
            "PROTAGONIST 1 (Bhima): warrior. "
            "PROTAGONIST 2 (Maharishi Vyasa): sage."
        )
        self.assertEqual([c["name"] for c in parse_characters_from_bible(b_num_wrap)], ["Bhima", "Maharishi Vyasa"])

        b_deity = (
            "Primary Deity: Lord Vishnu (Chaturbhuja Narayana), timeless 28-year-old. "
            "Secondary Narrator: Acharya Devvrat, 58-year-old scholar."
        )
        self.assertEqual([c["name"] for c in parse_characters_from_bible(b_deity)], ["Lord Vishnu", "Acharya Devvrat"])

        b_attr = (
            "Protagonist: Lord Shri Ram (28-year-old prince). "
            "Forehead marking: vertical tilak. "
            "Signature Props: Kodanda bow."
        )
        self.assertEqual([c["name"] for c in parse_characters_from_bible(b_attr)], ["Lord Shri Ram"])

        b_nodash = "Primary character Ho Chi Minh: leader. Secondary character Robert McNamara: secretary."
        self.assertEqual([c["name"] for c in parse_characters_from_bible(b_nodash)], ["Ho Chi Minh", "Robert McNamara"])

        b_anchor = "Commander Minh (Primary Historical Visual Anchor): calm officer."
        self.assertEqual([c["name"] for c in parse_characters_from_bible(b_anchor)], ["Commander Minh"])


class CharacterLockRetryAndParallelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.cfg = OmniStudioConfig(gemini_api_key="test-key")
        self.scene = SceneClipSpec(
            scene_index=36,
            chapter_label="Divine Bond",
            visual_prompt_veo_omni="Low-angle shot toward the serene face of Lord Hanuman holding a golden ring.",
            voiceover_text="Hanuman bowed calmly before the mountain of rings.",
            features_main_character=True,
        )
        self.fake_ref = b"\x89PNG\r\n\x1a\n" + (b"R" * 12000)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_transient_error_and_429_never_drop_character_lock_or_hit_flash_lite_first(self) -> None:
        out_p = self.root / "scene_036.png"
        calls: list[tuple[str, bool]] = []

        def _fake_gen(model: str, contents, config):  # noqa: ANN001
            has_ref = isinstance(contents, list)
            calls.append((model, has_ref))
            if len(calls) == 1:
                raise RuntimeError("transient json parse glitch")
            if len(calls) == 2:
                raise RuntimeError("429 RESOURCE_EXHAUSTED")
            return _fake_img_response()

        fake_client = MagicMock()
        fake_client.models.generate_content.side_effect = _fake_gen

        with (
            patch("backend.agent3_media_composer.get_vertex_adc_credentials", return_value=(object(), "test-proj")),
            patch("backend.agent3_media_composer.get_genai_client", return_value=fake_client),
            patch("backend.agent3_media_composer._pace_vertex_image_call"),
            patch("backend.agent3_media_composer._check_daily_budget_or_raise"),
            patch("backend.agent3_media_composer._record_paid_api_spend"),
            patch("backend.agent3_media_composer._IMG_MODEL_429_UNTIL", {}),
            patch("time.sleep"),
        ):
            _, tag = generate_scene_keyframe_image(
                self.scene,
                out_p,
                topic="Hanuman Ring Mystery",
                niche="Religious & Devotional",
                cinema_preset=DHARMAGATHA_COMIC_PRESET,
                character_anchor_bytes=self.fake_ref,
                character_bible="Lord Hanuman: bronze-gold skin, vertical sindoor tilak.",
                use_character_anchor=True,
                cast_reference_items=[{"name": "Lord Hanuman", "description": "bronze-gold", "portrait_bytes": self.fake_ref}],
                allow_fallback_plate=False,
                config=self.cfg,
            )

        self.assertIn("ref_lock=1", tag)
        self.assertNotIn("ref_lock_dropped", tag)
        self.assertTrue(all(has_ref for _m, has_ref in calls), f"Expected all calls to keep ref_lock, got {calls}")
        self.assertTrue(all("flash-lite" not in m for m, _r in calls), f"Should stay on top-tier models: {calls}")

    def test_empty_response_on_first_model_keeps_ref_lock_on_next_model(self) -> None:
        out_p = self.root / "scene_036_empty.png"
        calls: list[tuple[str, bool]] = []

        def _fake_gen(model: str, contents, config):  # noqa: ANN001
            has_ref = isinstance(contents, list)
            calls.append((model, has_ref))
            if len(calls) == 1:
                return _empty_img_response()
            return _fake_img_response()

        fake_client = MagicMock()
        fake_client.models.generate_content.side_effect = _fake_gen

        with (
            patch("backend.agent3_media_composer.get_vertex_adc_credentials", return_value=(object(), "test-proj")),
            patch("backend.agent3_media_composer.get_genai_client", return_value=fake_client),
            patch("backend.agent3_media_composer._pace_vertex_image_call"),
            patch("backend.agent3_media_composer._check_daily_budget_or_raise"),
            patch("backend.agent3_media_composer._record_paid_api_spend"),
            patch("backend.agent3_media_composer._IMG_MODEL_429_UNTIL", {}),
            patch("time.sleep"),
        ):
            _, tag = generate_scene_keyframe_image(
                self.scene,
                out_p,
                topic="Hanuman Ring Mystery",
                niche="Religious & Devotional",
                cinema_preset=DHARMAGATHA_COMIC_PRESET,
                character_anchor_bytes=self.fake_ref,
                character_bible="Lord Hanuman: bronze-gold skin.",
                use_character_anchor=True,
                cast_reference_items=[{"name": "Lord Hanuman", "description": "bronze-gold", "portrait_bytes": self.fake_ref}],
                allow_fallback_plate=False,
                config=self.cfg,
            )

        self.assertEqual(len(calls), 2)
        self.assertTrue(all(has_ref for _m, has_ref in calls), f"Second model dropped ref_lock unexpectedly: {calls}")
        self.assertIn("ref_lock=1", tag)

    def test_persistent_safety_empties_log_explicit_drop_tag_instead_of_silent_drop(self) -> None:
        out_p = self.root / "scene_036_safety.png"
        calls: list[tuple[str, bool]] = []

        def _fake_gen(model: str, contents, config):  # noqa: ANN001
            has_ref = isinstance(contents, list)
            calls.append((model, has_ref))
            if has_ref:
                return _empty_img_response()
            return _fake_img_response()

        fake_client = MagicMock()
        fake_client.models.generate_content.side_effect = _fake_gen

        with (
            patch("backend.agent3_media_composer.get_vertex_adc_credentials", return_value=(object(), "test-proj")),
            patch("backend.agent3_media_composer.get_genai_client", return_value=fake_client),
            patch("backend.agent3_media_composer._pace_vertex_image_call"),
            patch("backend.agent3_media_composer._check_daily_budget_or_raise"),
            patch("backend.agent3_media_composer._record_paid_api_spend"),
            patch("backend.agent3_media_composer._IMG_MODEL_429_UNTIL", {}),
            patch("time.sleep"),
        ):
            _, tag = generate_scene_keyframe_image(
                self.scene,
                out_p,
                topic="Hanuman Ring Mystery",
                niche="Religious & Devotional",
                cinema_preset=DHARMAGATHA_COMIC_PRESET,
                character_anchor_bytes=self.fake_ref,
                character_bible="Lord Hanuman: bronze-gold skin.",
                use_character_anchor=True,
                cast_reference_items=[{"name": "Lord Hanuman", "description": "bronze-gold", "portrait_bytes": self.fake_ref}],
                allow_fallback_plate=False,
                config=self.cfg,
            )

        self.assertIn("ref_lock_dropped=safety", tag)
        self.assertGreaterEqual(sum(1 for _m, r in calls if r), 4)

    def test_resolve_cast_supports_six_characters_and_reuses_legacy_prefixed_series_portrait(self) -> None:
        ser_cast = self.root / "series" / "ramayan_divine_shorts" / "cast"
        ser_cast.mkdir(parents=True, exist_ok=True)
        legacy_png = ser_cast / "primary_protagonist_lord_hanuman.png"
        legacy_png.write_bytes(self.fake_ref)

        cfg = OmniStudioConfig(gemini_api_key="")
        bible = "Primary Protagonist - Lord Hanuman: Vanara warrior. Secondary Character - Lord Rama: serene prince."
        a1 = Agent1Output.model_construct(
            topic="Hanuman Sindoor",
            niche="Religious & Devotional",
            language_tone="Hindi (Expressive Storytelling)",
            target_minutes=1.0,
            character_bible=bible,
            character_anchor_prompt="",
            series_id="ramayan_divine_shorts",
        )
        a2 = Agent2Output.model_construct(topic=a1.topic, total_duration_sec=8.0, scenes=[self.scene])
        with (
            patch.object(OmniStudioConfig, "series_dir", new_callable=PropertyMock, return_value=self.root / "series"),
            patch("backend.agent3_media_composer._generate_single_cast_portrait_image", return_value=None),
        ):
            cast, _ = resolve_and_ensure_cast_portraits(
                a1, a2, self.root / "renders", cinema_preset=DHARMAGATHA_COMIC_PRESET, config=cfg
            )
        self.assertEqual([c["name"] for c in cast if c.get("portrait_bytes")], ["Lord Hanuman"])
        self.assertEqual([c["name"] for c in cast], ["Lord Hanuman", "Lord Rama"])
        self.assertEqual(Path(cast[0]["portrait_path"]), legacy_png)
        self.assertTrue(bool(cast[0]["portrait_bytes"]))

    def test_flow_mcp_matches_aliases_and_at_prefix_names(self) -> None:
        a1 = Agent1Output.model_construct(
            topic="Bheem vs Duryodhana",
            niche="Religious & Devotional",
            character_bible="Bheem: mighty warrior. Duryodhana: proud prince.",
            character_anchor_prompt="",
        )
        sc = SceneClipSpec(
            scene_index=1,
            beat_phase="Climax_Aha",
            chapter_label="Duel",
            duration_sec=8.0,
            voiceover_text="Final duel",
            visual_prompt_veo_omni="Bhima clashes maces with Duryodhan in open ground.",
            features_main_character=True,
        )
        a2 = Agent2Output.model_construct(topic=a1.topic, niche=a1.niche, scenes=[sc])
        chars = parse_characters_from_bible(a1.character_bible, cinema_preset=DHARMAGATHA_COMIC_PRESET, niche=a1.niche)
        self.assertEqual(_resolve_flow_char_ref_name(chars[0], ["@Bheem", "Duryodhana"]), "@Bheem")

        _idx, v_payloads = build_flow_mcp_scene_payloads(
            agent1=a1,
            agent2=a2,
            cinema_preset=DHARMAGATHA_COMIC_PRESET,
            available_character_names=["@Bheem", "Duryodhana"],
        )
        self.assertEqual(v_payloads[0]["reference_images"], ["asset:@Bheem", "asset:Duryodhana"])

        _idx2, i_payloads = build_flow_mcp_zero_credit_image_payloads(
            agent1=a1,
            agent2=a2,
            cinema_preset=DHARMAGATHA_COMIC_PRESET,
            available_character_names=["@Bheem", "Duryodhana"],
        )
        self.assertEqual(i_payloads[0]["reference_images"], ["asset:@Bheem", "asset:Duryodhana"])


if __name__ == "__main__":
    unittest.main()

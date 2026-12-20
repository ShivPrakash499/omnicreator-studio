import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.config import OmniStudioConfig
from backend.trend_researcher import (
    TrendResearchReport,
    TrendTopicRecommendation,
    collect_existing_channel_topics,
    load_channel_trend_report,
    queue_trend_recommendation_to_todo,
    research_all_channels_parallel,
    research_trending_topics_for_channel,
    resolve_channel_trend_profile,
)
from storage.db import OmniDatabase


class TrendResearcherTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_omni.db"
        self.db = OmniDatabase(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_resolve_profiles_for_all_five_channels(self) -> None:
        cases = [
            ("UCatnQJXRLzEub2ee_WeJuHw", "CoreArc Systems", "core_arc"),
            ("studio_trading_titans", "MacroCurve Finance", "macrocurve"),
            ("UCuYzy1OoXmzIdjRP8cgUmRw", "VectorLab 3D", "vectorlab"),
            ("UCnayJjtG-gXpnFKbXw7N03w", "Meridian Brief", "meridian"),
            ("UCSgIxfNl4oZa_2lwLAN9FZw", "DharmaGatha (धर्मगाथा)", "dharmagatha"),
        ]
        for cid, title, expected_arch in cases:
            prof = resolve_channel_trend_profile(cid, title, db=self.db)
            self.assertEqual(prof["archetype"], expected_arch)
            self.assertTrue(len(prof["playlists"]) >= 2)
            self.assertTrue(len(prof["rss_feeds"]) >= 2)
            self.assertTrue(bool(prof["visual_engine_guide"]))

    def test_deduplication_and_sqlite_cache_and_queue_insert(self) -> None:
        cid = "UCnayJjtG-gXpnFKbXw7N03w"
        # Seed an existing To-Do and project to ensure deduplication picks up both
        self.db.upsert_channel_todo(
            channel_id=cid,
            playlist_name="Global Infrastructure & Logistics",
            title="Why the World Is Running Out of Power for AI (The Next Grid Crisis)",
            content_type="long",
            target_minutes=8.0,
            priority_order=1,
            status="todo",
        )
        self.db.create_project(
            "Why US High-Speed Rail Costs 10x More Than Europe & Japan",
            "History & Geopolitics",
            "English (US)",
            8.0,
            target_channel_id=cid,
            target_channel_title="Meridian Brief",
        )

        existing = collect_existing_channel_topics(cid, "Meridian Brief", db=self.db)
        self.assertEqual(len(existing), 2)

        # Offline fallback skips the near-duplicate AI Power topic and saves cache cleanly
        fake_cfg = OmniStudioConfig()
        fake_cfg.gemini_api_key = ""
        with patch.object(OmniStudioConfig, "has_valid_gemini_key", new=property(lambda _self: False)), patch(
            "backend.trend_researcher.fetch_live_trend_signals_for_channel",
            return_value=["[Global Logistics] Eurasian rail rerouting"],
        ):
            report = research_trending_topics_for_channel(
                cid,
                "Meridian Brief",
                db=self.db,
                config=fake_cfg,
                save_to_cache=True,
            )

        self.assertEqual(report.engine_mode, "offline_fallback")
        titles = [r.title for r in report.recommendations]
        self.assertNotIn("Why the World Is Running Out of Power for AI (The Next Grid Crisis)", titles)
        self.assertTrue(len(report.recommendations) >= 2)

        loaded = load_channel_trend_report(self.db, cid)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.channel_id, cid)
        self.assertEqual(len(loaded.recommendations), len(report.recommendations))

        # Queue top pick -> inserted at top priority; second call is idempotent
        top_rec = report.recommendations[0]
        tid1, created1 = queue_trend_recommendation_to_todo(self.db, cid, top_rec, status="todo")
        tid2, created2 = queue_trend_recommendation_to_todo(self.db, cid, top_rec, status="todo")
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(tid1, tid2)

    def test_gemini_search_grounded_flow_and_parallel_5_channels(self) -> None:
        mock_payload = TrendResearchReport(
            channel_id="UCSgIxfNl4oZa_2lwLAN9FZw",
            channel_name="DharmaGatha (धर्मगाथा)",
            channel_archetype="dharmagatha",
            researched_at="2026-12-20T10:00:00Z",
            market_summary="Gita Jayanti & Makar Sankranti drive massive search volume.",
            recommendations=[
                TrendTopicRecommendation(
                    title="जब श्रीकृष्ण ने समय रोक दिया: महाभारत का रहस्य",
                    content_type="long",
                    target_minutes=7.5,
                    playlist_name="Mahabharata Untold Wars & Mysteries",
                    why_trending_now="Gita Jayanti search wave across India.",
                    trend_signal_source="Google Search + Hindu Panchang",
                    viral_score=96,
                    rpm_or_reach_angle="Pan-India Hindi + Tamil/Telugu Dubs",
                    opening_hook="कुरुक्षेत्र में समय रुक गया था...",
                    engine_visual_plan="Amar Chitra Katha panels with Krishna & Arjuna.",
                    thumbnail_concept="Vishwaroop Krishna over chariot",
                    keywords=["gita jayanti", "mahabharata"],
                    is_primary_pick=True,
                ),
                TrendTopicRecommendation(
                    title="दत्तात्रेय जयंती का रहस्य #Shorts",
                    content_type="short",
                    target_minutes=0.75,
                    playlist_name="Festival & Ekadashi Special (Shorts)",
                    why_trending_now="Dattatreya Jayanti on Margashirsha Purnima.",
                    trend_signal_source="Panchang Calendar",
                    viral_score=92,
                    is_primary_pick=True,
                ),
            ],
        )
        fake_interaction = MagicMock()
        fake_interaction.output_text = mock_payload.model_dump_json()

        channels = [
            {"channel_id": "UCatnQJXRLzEub2ee_WeJuHw", "channel_title": "CoreArc Systems"},
            {"channel_id": "studio_trading_titans", "channel_title": "MacroCurve Finance"},
            {"channel_id": "UCuYzy1OoXmzIdjRP8cgUmRw", "channel_title": "VectorLab 3D"},
            {"channel_id": "UCnayJjtG-gXpnFKbXw7N03w", "channel_title": "Meridian Brief"},
            {"channel_id": "UCSgIxfNl4oZa_2lwLAN9FZw", "channel_title": "DharmaGatha (धर्मगाथा)"},
        ]
        cfg = OmniStudioConfig()
        with patch.object(OmniStudioConfig, "has_valid_gemini_key", new=property(lambda _self: True)), patch(
            "backend.trend_researcher.get_genai_client", return_value=MagicMock()
        ), patch(
            "backend.trend_researcher.call_interaction_with_fallback", return_value=fake_interaction
        ), patch(
            "backend.trend_researcher.fetch_live_trend_signals_for_channel",
            return_value=["[Trend] Live headline"],
        ):
            batch = research_all_channels_parallel(channels, db=self.db, config=cfg)

        self.assertEqual(len(batch), 5)
        for ch in channels:
            rep = batch[ch["channel_id"]]
            self.assertEqual(rep.engine_mode, "gemini_search_grounded")
            self.assertEqual(len(rep.recommendations), 2)
            self.assertIsNotNone(load_channel_trend_report(self.db, ch["channel_id"]))


if __name__ == "__main__":
    unittest.main()

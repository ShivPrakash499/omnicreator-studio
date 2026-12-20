import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.channel_batch_runner import (
    load_channel_batch_state,
    request_channel_batch_cancel,
    resolve_channel_batch_defaults,
    run_channel_todo_batch,
    save_channel_batch_state,
)
from worker import BackgroundWorkerManager, BudgetLimitExceededError
from backend.channel_blueprints import seed_flagship_channel_blueprints
from backend.config import DHARMAGATHA_COMIC_PRESET, OmniStudioConfig
from backend.schemas import Agent1Output, Agent2Output, Agent3Output, SceneClipSpec, StoryboardBeat
from storage.db import OmniDatabase


def _fake_a1(topic: str, niche: str, language_tone: str, video_format: str = "long_and_short") -> Agent1Output:
    beats = [
        StoryboardBeat(
            beat_id=i,
            phase="Core_Act",
            beat_title=f"Beat {i}",
            start_sec=(i - 1) * 10.0,
            duration_sec=10.0,
            narrative_summary=f"Narrative beat {i} for {topic}.",
            visual_direction=f"Visual direction {i}.",
        )
        for i in range(1, 5)
    ]
    return Agent1Output(
        topic=topic,
        niche=niche,
        language_tone=language_tone,
        video_format=video_format,
        target_duration_minutes=0.75 if video_format == "short_only" else 7.0,
        title_options=[topic, f"{topic} 2", f"{topic} 3"],
        selected_title=topic,
        seo_description=f"Description for {topic}",
        tags=[f"tag{i}" for i in range(1, 22)],
        storyboard_beats=beats,
        hook_script_0_45s="Hook script.",
        climax_misconception_aha="Climax reveal.",
        outro_cta_script="Subscribe!",
    )


def _fake_a2(a1: Agent1Output) -> Agent2Output:
    scenes = [
        SceneClipSpec(
            scene_index=i,
            chapter_label=f"Chapter {i}",
            duration_sec=8.0,
            visual_prompt_veo_omni=f"Epic scene {i} visual prompt describing action clearly.",
            voiceover_text=f"Narration line for scene {i} with clear meaning.",
        )
        for i in range(1, 4)
    ]
    return Agent2Output(
        topic=a1.topic,
        niche=a1.niche,
        language_tone=a1.language_tone,
        total_scenes=len(scenes),
        total_estimated_duration_sec=24.0,
        scenes=scenes,
    )


def _fake_a3(project_id: str, a1: Agent1Output, tmp_dir: Path) -> Agent3Output:
    m_mp4 = tmp_dir / f"{project_id}_master.mp4"
    s_mp4 = tmp_dir / f"{project_id}_short.mp4"
    th = tmp_dir / f"{project_id}_thumb.png"
    ass = tmp_dir / f"{project_id}_subs.ass"
    bgm = tmp_dir / f"{project_id}_bgm.wav"
    m_mp4.write_bytes(b"mp4")
    s_mp4.write_bytes(b"mp4")
    th.write_bytes(b"png")
    ass.write_text("", encoding="utf-8")
    bgm.write_bytes(b"wav")
    return Agent3Output(
        project_dir=str(tmp_dir),
        video_format=a1.video_format,
        video_16x9_path=str(m_mp4),
        video_9x16_shorts_path=str(s_mp4),
        thumbnail_16x9_path=str(th),
        thumbnail_9x16_path=str(th),
        ass_subtitles_16x9_path=str(ass),
        ass_subtitles_9x16_path=str(ass),
        bgm_stem_path=str(bgm),
        final_duration_sec=24.0,
        shorts_duration_sec=12.0,
        scene_count_rendered=3,
        exact_chapters_text="00:00 - Chapter 1",
    )


class ChannelBatchRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db = OmniDatabase(self.tmp_dir / "test_batch.db")
        seed_flagship_channel_blueprints(self.db, force_update_metadata=True, generate_art=False)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_resolve_defaults_dharmagatha_comic_vs_us_code_motion(self) -> None:
        dg = resolve_channel_batch_defaults("UCSgIxfNl4oZa_2lwLAN9FZw", "DharmaGatha (धर्मगाथा)", db=self.db)
        self.assertTrue(dg["is_dharmagatha"])
        self.assertTrue(dg["is_comic_channel"])
        self.assertEqual(dg["video_engine"], "comic_motion_studio")
        self.assertEqual(dg["cinema_preset"], DHARMAGATHA_COMIC_PRESET)
        self.assertEqual(dg["animation_style"], "motion_comic_panel_fx")
        self.assertTrue(dg["enable_multi_speaker"])
        self.assertEqual(dg["bgm_duck_db"], -7.0)

        mb = resolve_channel_batch_defaults("UCnayJjtG-gXpnFKbXw7N03w", "Meridian Brief", db=self.db)
        self.assertFalse(mb["is_comic_channel"])
        self.assertEqual(mb["video_engine"], "code_motion_studio")
        self.assertEqual(mb["sfx_profile"], "geo_documentary")

    def test_batch_runs_dharmagatha_comic_queue_and_marks_done(self) -> None:
        cid = "UCSgIxfNl4oZa_2lwLAN9FZw"
        todos = self.db.list_channel_todos(cid)[:2]
        tids = [t["id"] for t in todos]
        captured_a3_kwargs = []

        def _mock_a1(topic, niche, language_tone, **kw):
            return _fake_a1(topic, niche, language_tone, video_format=kw.get("video_format", "long_and_short"))

        def _mock_a2(a1, **kw):
            self.assertEqual(kw.get("cinema_preset"), DHARMAGATHA_COMIC_PRESET)
            self.assertTrue(kw.get("enable_multi_speaker"))
            return _fake_a2(a1)

        def _mock_a3(project_id, agent1, agent2, **kw):
            captured_a3_kwargs.append(kw)
            return _fake_a3(project_id, agent1, self.tmp_dir)

        cfg = OmniStudioConfig()
        with patch.object(OmniStudioConfig, "has_valid_gemini_key", new=property(lambda _s: True)), patch(
            "backend.channel_batch_runner.run_agent1_seo_and_storyboard", side_effect=_mock_a1
        ), patch(
            "backend.channel_batch_runner.run_agent2_scene_scripting", side_effect=_mock_a2
        ), patch(
            "backend.channel_batch_runner.run_agent3_media_pipeline", side_effect=_mock_a3
        ):
            summary = run_channel_todo_batch(
                channel_id=cid,
                channel_title="DharmaGatha (धर्मगाथा)",
                task_key="test_batch_dg",
                todo_ids=tids,
                config=cfg,
                db=self.db,
            )

        self.assertEqual(len(summary["completed"]), 2)
        self.assertEqual(len(summary["failed"]), 0)
        self.assertEqual(captured_a3_kwargs[0]["image_animation_style"], "motion_comic_panel_fx")
        self.assertEqual(captured_a3_kwargs[0]["render_quality"], "ai_keyframes_kenburns")
        self.assertFalse(captured_a3_kwargs[0]["auto_render_threejs_missing"])

        # Both To-Do items are marked done and linked to created projects
        updated = {t["id"]: t for t in self.db.list_channel_todos(cid)}
        for tid in tids:
            self.assertEqual(updated[tid]["status"], "done")
            self.assertTrue(bool(updated[tid]["project_id"]))

    def test_batch_cancel_and_budget_guard(self) -> None:
        cid = "UCnayJjtG-gXpnFKbXw7N03w"
        todos = self.db.list_channel_todos(cid)[:3]
        tids = [t["id"] for t in todos]
        calls = {"n": 0}

        def _mock_a1(topic, niche, language_tone, **kw):
            return _fake_a1(topic, niche, language_tone, video_format=kw.get("video_format", "long_and_short"))

        def _mock_a2(a1, **kw):
            return _fake_a2(a1)

        def _mock_a3(project_id, agent1, agent2, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                request_channel_batch_cancel(cid, db=self.db)
            return _fake_a3(project_id, agent1, self.tmp_dir)

        cfg = OmniStudioConfig()
        with patch.object(OmniStudioConfig, "has_valid_gemini_key", new=property(lambda _s: True)), patch(
            "backend.channel_batch_runner.run_agent1_seo_and_storyboard", side_effect=_mock_a1
        ), patch(
            "backend.channel_batch_runner.run_agent2_scene_scripting", side_effect=_mock_a2
        ), patch(
            "backend.channel_batch_runner.run_agent3_media_pipeline", side_effect=_mock_a3
        ):
            summary = run_channel_todo_batch(
                channel_id=cid,
                channel_title="Meridian Brief",
                task_key="test_batch_cancel",
                todo_ids=tids,
                config=cfg,
                db=self.db,
            )

        self.assertTrue(summary["cancelled"])
        self.assertEqual(len(summary["completed"]), 1)

        # Now test BudgetLimitExceededError pauses immediately
        def _mock_a3_budget(*_a, **_kw):
            raise BudgetLimitExceededError(spent_usd=10.0, limit_usd=10.0, requested_usd=0.5)

        with patch.object(OmniStudioConfig, "has_valid_gemini_key", new=property(lambda _s: True)), patch(
            "backend.channel_batch_runner.run_agent1_seo_and_storyboard", side_effect=_mock_a1
        ), patch(
            "backend.channel_batch_runner.run_agent2_scene_scripting", side_effect=_mock_a2
        ), patch(
            "backend.channel_batch_runner.run_agent3_media_pipeline", side_effect=_mock_a3_budget
        ):
            summary_b = run_channel_todo_batch(
                channel_id=cid,
                channel_title="Meridian Brief",
                task_key="test_batch_budget",
                todo_ids=tids[1:],
                config=cfg,
                db=self.db,
            )
        self.assertTrue(summary_b["budget_paused"])
        self.assertEqual(len(summary_b["failed"]), 1)

    def test_worker_submit_task_without_foreign_key_error(self) -> None:
        """Exercises the exact `worker.submit_task(..., persist_job=False)` button click path against real SQLite FK constraints."""
        cid = "UCSgIxfNl4oZa_2lwLAN9FZw"
        todos = self.db.list_channel_todos(cid)[:1]
        tids = [t["id"] for t in todos]
        mgr = BackgroundWorkerManager(max_workers=2, db=self.db)

        def _mock_a1(topic, niche, language_tone, **kw):
            return _fake_a1(topic, niche, language_tone, video_format=kw.get("video_format", "long_and_short"))

        def _mock_a2(a1, **kw):
            return _fake_a2(a1)

        def _mock_a3(project_id, agent1, agent2, **kw):
            return _fake_a3(project_id, agent1, self.tmp_dir)

        cfg = OmniStudioConfig()
        save_channel_batch_state(self.db, cid, status="running", progress_pct=2, message="Queued...", total_queued=1)
        with patch.object(OmniStudioConfig, "has_valid_gemini_key", new=property(lambda _s: True)), patch(
            "backend.channel_batch_runner.run_agent1_seo_and_storyboard", side_effect=_mock_a1
        ), patch(
            "backend.channel_batch_runner.run_agent2_scene_scripting", side_effect=_mock_a2
        ), patch(
            "backend.channel_batch_runner.run_agent3_media_pipeline", side_effect=_mock_a3
        ):
            launched = mgr.submit_task(
                task_key=f"channel_batch_{cid}",
                project_id="",
                job_type="channel_todo_batch",
                label="Queue Batch (1): DharmaGatha",
                fn=run_channel_todo_batch,
                kwargs={
                    "channel_id": cid,
                    "channel_title": "DharmaGatha (धर्मगाथा)",
                    "task_key": f"channel_batch_{cid}",
                    "todo_ids": tids,
                    "config": cfg,
                    "db": self.db,
                },
                estimated_cost_usd=0.0,
                persist_job=False,
            )
            self.assertTrue(launched)
            fut = mgr._active_futures[f"channel_batch_{cid}"]
            res = fut.result(timeout=15)

        self.assertIsNone(mgr.get_task_error(f"channel_batch_{cid}"))
        self.assertEqual(len(res["completed"]), 1)
        state = load_channel_batch_state(self.db, cid)
        self.assertEqual(state.get("status"), "completed")
        self.assertEqual(state.get("progress_pct"), 100)
        self.assertEqual(state.get("completed_count"), 1)

    def test_config_series_dir_exists_for_cast_portrait_resolution(self) -> None:
        cfg = OmniStudioConfig(projects_dir=self.tmp_dir / "projects")
        sdir = cfg.series_dir
        self.assertTrue(sdir.exists())
        self.assertEqual(sdir, (self.tmp_dir / "projects" / "series"))


if __name__ == "__main__":
    unittest.main()

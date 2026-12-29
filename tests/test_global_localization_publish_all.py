"""Tests for channel-aware global localization (long + Shorts) and one-command Publish All."""

from __future__ import annotations

import datetime
import json
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from backend.config import OmniStudioConfig
from backend.global_localization import (
    compute_long_scene_timeline,
    generate_shorts_dub_pack,
    parse_srt_cues,
    resolve_channel_localization_plan,
    slice_srt_window,
)
from backend.multilang_dubbing import GLOBAL_DUB_LANGUAGES, generate_multilang_dub_pack, write_dub_srt_file
from backend.publish_all import (
    discover_meta_publishable_projects,
    list_pending_studio_tasks,
    load_publish_manifest,
    mark_studio_task,
    plan_publish_schedule,
    publish_all_rendered,
    stage_studio_uploads,
)
from backend.schemas import (
    Agent1Output,
    Agent2Output,
    Agent3Output,
    Agent4Output,
    RenderedSceneArtifact,
    SceneClipSpec,
    StoryboardBeat,
)
from storage.db import OmniDatabase

SR = 24000


def _wav(path: Path, sec: float, freq: float = 220.0, amp: int = 9000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(sec * SR)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(b"".join(struct.pack("<h", int(amp * math.sin(2 * math.pi * freq * i / SR))) for i in range(n)))
    return path


def _probe_sec(p: Path) -> float:
    import subprocess

    import imageio_ffmpeg

    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-i", str(p)], capture_output=True, text=True)
    import re

    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def _models(root: Path, *, language_tone: str = "English (US)", intro: float = 1.0, with_extra: bool = True):
    beats = [
        StoryboardBeat(beat_id=i, phase=ph, beat_title=f"B{i}", start_sec=0.0, duration_sec=3.0,
                       narrative_summary="Narrative summary for this beat.", visual_direction="Wide shot.")
        for i, ph in enumerate(["Visual_Hook_0_45s", "Core_Act", "Micro_Retention_Loop", "Climax_Aha", "Outro_CTA"], start=1)
    ]
    a1 = Agent1Output(
        topic="How Batteries Work", niche="Science & Physics", language_tone=language_tone, target_duration_minutes=1.0,
        title_options=["T1", "T2", "T3"], selected_title="How Batteries Really Work", seo_description="00:00 Intro\nA deep dive.",
        tags=[f"tag{i}" for i in range(22)], storyboard_beats=beats, hook_script_0_45s="Hook line here.",
        climax_misconception_aha="Aha.", outro_cta_script="Subscribe.", short_hook_script="Your phone battery hides a secret!",
        thumbnail_hook_headline="BATTERY SECRET", thumbnail_badge_label="", thumbnail_graphic_concept="battery",
    )
    scenes = [
        SceneClipSpec(scene_index=i, beat_phase="Core_Act", chapter_label=f"C{i}", start_sec=(i - 1) * 3.0, duration_sec=3.0,
                      asset_mode="ai_video", visual_prompt_veo_omni="Battery cutaway visual scene.", voiceover_text=f"Scene {i} narration about batteries.")
        for i in (1, 2, 3)
    ]
    a2 = Agent2Output(topic=a1.topic, niche=a1.niche, language_tone=a1.language_tone, total_scenes=3,
                      total_estimated_duration_sec=9.0, chapters_markdown="00:00 Intro", scenes=scenes)
    proj = root / "proj"
    renders = proj / "renders"
    audio = proj / "audio"
    bgm = _wav(audio / "topic_film_score_bgm.wav", 12.0, freq=110.0, amp=3000)
    # Master audio: scene1 (3s) + intro (1s, 880Hz marker) + scene2 (3s)
    master = renders / "master_audio_16x9.wav"
    s1 = _wav(root / "_s1.wav", 3.0, 220)
    it = _wav(root / "_intro.wav", intro, 880, 12000) if intro > 0 else None
    s2 = _wav(root / "_s2.wav", 3.0, 330)
    s3 = _wav(root / "_s3.wav", 3.0, 440)
    renders.mkdir(parents=True, exist_ok=True)
    with wave.open(str(master), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        for p in [s1, it, s2, s3]:
            if p:
                with wave.open(str(p), "rb") as rf:
                    wf.writeframes(rf.readframes(rf.getnframes()))
    long_mp4 = renders / "OMNI_FINAL_16x9_1080p.mp4"
    long_mp4.write_bytes(b"0" * 20000)
    short_mp4 = renders / "OMNI_SHORTS_9x16.mp4"
    short_mp4.write_bytes(b"0" * 20000)
    extras = []
    if with_extra:
        ex_p = renders / "openshorts" / "openshort_01.mp4"
        ex_p.parent.mkdir(parents=True, exist_ok=True)
        ex_p.write_bytes(b"0" * 20000)
        extras = [{"path": str(ex_p), "title": "Detail", "clean_title": "Battery Detail", "short_role": "detail_1", "start_sec": 3.5, "duration_sec": 2.5}]
    a3 = Agent3Output(
        project_dir=str(proj), video_16x9_path=str(long_mp4), video_9x16_shorts_path=str(short_mp4),
        thumbnail_16x9_path="", thumbnail_9x16_path="", ass_subtitles_9x16_path="", bgm_stem_path=str(bgm),
        final_duration_sec=9.0 + intro, shorts_duration_sec=4.0, short_hook_script=a1.short_hook_script,
        scene_count_rendered=3, exact_chapters_text="00:00 Intro", intro_bumper_duration_sec=intro, extra_shorts=extras,
        scene_artifacts=[RenderedSceneArtifact(scene_index=i, audio_path="", actual_audio_duration_sec=3.0, visual_path="", asset_source="t") for i in (1, 2, 3)],
    )
    return a1, a2, a3


class ChannelPolicyTests(unittest.TestCase):
    def test_us_channels_get_13_regions_and_india_gets_all_regional_with_kannada(self) -> None:
        us = resolve_channel_localization_plan("", "THE CORE ARC", language_tone="English (US · Tech)")
        self.assertEqual(us["region"], "US")
        self.assertEqual(us["primary_code"], "en-US")
        self.assertEqual(len(us["targets"]), 12)
        self.assertEqual(len(us["all_codes"]), 13)
        self.assertNotIn("kn-IN", us["targets"])

        ind = resolve_channel_localization_plan("", "DharmaGatha (धर्मगाथा)", language_tone="Hindi (Expressive Storytelling)")
        self.assertEqual(ind["region"], "IN")
        self.assertEqual(ind["primary_code"], "hi-IN")
        self.assertEqual(ind["targets"], ["ta-IN", "te-IN", "bn-IN", "mr-IN", "kn-IN"])
        self.assertEqual(GLOBAL_DUB_LANGUAGES["kn-IN"]["gemini_voice"], "Orus")
        self.assertNotIn("edge_voice", GLOBAL_DUB_LANGUAGES["kn-IN"])


class LongAndShortsDubTests(unittest.TestCase):
    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.cfg = OmniStudioConfig(projects_dir=self.root / "projects", gemini_api_key="")

    def tearDown(self) -> None:
        self.td.cleanup()

    def test_long_dub_splices_intro_and_shifts_subtitles_and_accepts_frontier_scene_texts(self) -> None:
        a1, a2, a3 = _models(self.root, intro=1.0)
        pre = {"de-DE": {"title": "Wie Batterien funktionieren", "description": "00:00 Intro", "short_hook": "Dein Akku hat ein Geheimnis!",
                         "thumbnail_headline": "AKKU GEHEIMNIS", "thumbnail_badge": "", "scene_texts": {"1": "Szene eins.", "2": "Szene zwei.", "3": "Szene drei."}}}

        def _fake_gem_tts(text, out_wav, **kw):
            _wav(Path(out_wav), 2.8, freq=260.0)
            return 2.8, "gemini_tts(gemini-3.8-flash-tts:Charon)"

        with patch("backend.multilang_dubbing.synthesize_gemini_tts_wav", side_effect=_fake_gem_tts):
            man = generate_multilang_dub_pack("p1", a1, a2, a3, ["de-DE"], generate_thumbnails=False,
                                              pretranslated_by_lang=pre, config=self.cfg)
            ent = man["languages"]["de-DE"]
            self.assertTrue(ent["intro_synced"])
            self.assertTrue(ent["voice_engine"].startswith("gemini_tts(gemini-3.8-flash-tts"))
            self.assertAlmostEqual(_probe_sec(Path(ent["m4a_path"])), 10.0, delta=0.15)
            cues = parse_srt_cues(Path(ent["srt_path"]))
            self.assertEqual(cues[0][2], "Szene eins.")
            self.assertAlmostEqual(cues[1][0], 4.0, delta=0.05)  # scene 2 starts after 3s scene + 1s intro
            self.assertAlmostEqual(cues[2][0], 7.0, delta=0.05)
            self.assertEqual(ent["short_hook"], "Dein Akku hat ein Geheimnis!")

            tl = compute_long_scene_timeline(a2, a3, fps=24)
            self.assertAlmostEqual(tl[1][1], 4.0, delta=0.01)

            shorts = generate_shorts_dub_pack(a1, a3, man, ["de-DE"], config=self.cfg)
            hook = shorts["hook"]["de-DE"]
            self.assertAlmostEqual(_probe_sec(Path(hook["m4a_path"])), 4.0, delta=0.15)
            det = shorts["detail_1"]["de-DE"]
            self.assertAlmostEqual(_probe_sec(Path(det["m4a_path"])), 2.5, delta=0.15)
            self.assertTrue(Path(det["srt_path"]).is_file())

    def test_slice_srt_window_retimes_cues(self) -> None:
        src = write_dub_srt_file([(0.0, 3.0, "one"), (4.0, 7.0, "two")], self.root / "a.srt")
        out = slice_srt_window(src, 3.5, 2.5, self.root / "b.srt")
        cues = parse_srt_cues(out)
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0][2], "two")
        self.assertAlmostEqual(cues[0][0], 0.5, delta=0.01)


class PublishAllTests(unittest.TestCase):
    def setUp(self) -> None:
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.db = OmniDatabase(self.root / "pa.db")
        self.cfg = OmniStudioConfig(projects_dir=self.root / "projects", gemini_api_key="")

    def tearDown(self) -> None:
        self.td.cleanup()

    def _add_project(self, pid: str, title: str, tone: str, sub: str) -> Agent3Output:
        a1, a2, a3 = _models(self.root / sub, language_tone=tone)
        self.db.create_project(topic=a1.topic, niche=a1.niche, language_tone=tone, target_minutes=1.0, project_id=pid,
                               target_channel_id="UC_" + "".join(ch for ch in title if ch.isalnum())[:12], target_channel_title=title)
        self.db.update_project_stage(pid, status="step3_rendered", current_step=4, agent1_data=a1.model_dump(),
                                     agent2_data=a2.model_dump(), agent3_data=a3.model_dump())
        return a3

    def test_schedule_staggers_per_channel_and_shorts_follow_long(self) -> None:
        self._add_project("pa1", "THE CORE ARC", "English (US)", "core1")
        self._add_project("pa2", "THE CORE ARC", "English (US)", "core2")
        self._add_project("pa3", "DharmaGatha (धर्मगाथा)", "Hindi (Expressive Storytelling)", "dg1")
        found = publish_all_rendered(config=self.cfg, db=self.db, dry_run=True, include_cloud=False)
        self.assertEqual({r["project_id"] for r in found["planned"]}, {"pa1", "pa2", "pa3"})
        now = datetime.datetime(2026, 12, 24, 6, 0, tzinfo=datetime.timezone.utc)
        sched = plan_publish_schedule(found["planned"], db=self.db, now_utc=now)

        def ts(pid, role):
            return datetime.datetime.fromisoformat(sched[pid]["slots_utc"][role].replace("Z", "+00:00"))

        self.assertEqual(abs((ts("pa2", "long") - ts("pa1", "long")).days), 1)
        for pid in ("pa1", "pa2", "pa3"):
            self.assertLess(ts(pid, "long"), ts(pid, "hook"))
            self.assertLess(ts(pid, "hook"), ts(pid, "detail_1"))
        self.assertEqual(sched["pa3"]["region"], "IN")
        self.assertIn("IST", sched["pa3"]["labels"]["long"])

    def test_publish_uploads_long_and_all_shorts_then_studio_tasks_stage_and_mark(self) -> None:
        a3 = self._add_project("pb1", "DharmaGatha (धर्मगाथा)", "Hindi (Expressive Storytelling)", "dgp")
        dubs = Path(a3.project_dir) / "dubs" / "kn-IN"
        dubs.mkdir(parents=True, exist_ok=True)
        files = {}
        for nm in ("dub_kn-IN.m4a", "dub_kn-IN.srt", "thumb_kn-IN.jpg", "short_hook_kn-IN.m4a", "short_hook_kn-IN.srt", "thumb_short_kn-IN.jpg"):
            (dubs / nm).write_bytes(b"x" * 3000)
            files[nm] = str(dubs / nm)
        man = {"languages": {"kn-IN": {"youtube_code": "kn", "native_name": "Kanglish", "title": "ಕನ್ನಡ ಶೀರ್ಷಿಕೆ", "description": "d",
                                       "short_hook": "hook", "m4a_path": files["dub_kn-IN.m4a"], "srt_path": files["dub_kn-IN.srt"],
                                       "thumbnail_path": files["thumb_kn-IN.jpg"], "short_thumbnail_path": files["thumb_short_kn-IN.jpg"]}},
               "shorts": {"hook": {"kn-IN": {"m4a_path": files["short_hook_kn-IN.m4a"], "srt_path": files["short_hook_kn-IN.srt"]}}}}
        (dubs.parent / "dub_manifest.json").write_text(json.dumps(man), encoding="utf-8")

        uploads = []

        def _fake_upload(project_id, **kw):
            uploads.append(kw)
            n = len(uploads)
            return Agent4Output(record_id=f"r{n}", video_id=f"VID{n}", watch_url=f"https://youtu.be/VID{n}", studio_url="s",
                                title=kw["title"], privacy_status="private", scheduled_publish_at=kw.get("scheduled_publish_at_iso"))

        with (
            patch("backend.agent4_youtube_publisher.run_agent4_youtube_publish", side_effect=_fake_upload),
            patch("backend.agent4_youtube_publisher.push_youtube_localizations_and_captions",
                  return_value={"localizations_pushed": ["kn"], "captions_uploaded": [], "captions_need_reauth": False, "message": "ok"}),
            patch("backend.agent4_youtube_publisher.list_user_youtube_playlists", return_value=[]),
        ):
            res = publish_all_rendered(config=self.cfg, db=self.db, include_cloud=False, ensure_localized=False)

        self.assertTrue(res["ok"], res)
        self.assertEqual(len(uploads), 3)  # long + hook + detail_1
        self.assertTrue(all(u["privacy_status"] == "private" and u["scheduled_publish_at_iso"] for u in uploads))
        self.assertFalse(uploads[0]["is_short"])
        self.assertTrue(uploads[1]["is_short"] and uploads[1]["linked_long_video_url"] == "https://youtu.be/VID1")
        self.assertEqual(self.db.get_project("pb1")["status"], "Published")

        pending = list_pending_studio_tasks(self.db)
        long_task = next(p for p in pending if p["role"] == "long")
        self.assertEqual(set(long_task["pending"]["kn-IN"]), {"audio", "subtitle", "thumbnail"})
        staged = stage_studio_uploads("pb1", "long", self.root / "uploads", db=self.db)
        names = {f["filename"] for f in staged["files"]}
        self.assertIn("VID1_kn-IN_audio.m4a", names)
        self.assertTrue(all("/" not in n for n in names))
        self.assertEqual(next(f for f in staged["files"] if f["lang_code"] == "kn-IN")["studio_language"], "Kannada")
        for item in ("audio", "subtitle", "thumbnail"):
            mark_studio_task("pb1", "long", "kn-IN", item, "done", db=self.db)
        self.assertFalse(any(p["role"] == "long" and "kn-IN" in p["pending"] for p in list_pending_studio_tasks(self.db)))

        # Re-running never re-uploads a published project
        again = publish_all_rendered(config=self.cfg, db=self.db, dry_run=True, include_cloud=False)
        self.assertEqual(again["planned"], [])

    def test_quota_error_stops_run_and_keeps_remaining_queued(self) -> None:
        self._add_project("pq1", "THE CORE ARC", "English (US)", "q1")
        self._add_project("pq2", "THE CORE ARC", "English (US)", "q2")
        with (
            patch("backend.agent4_youtube_publisher.run_agent4_youtube_publish", side_effect=RuntimeError("HTTP 403 quotaExceeded")),
            patch("backend.agent4_youtube_publisher.list_user_youtube_playlists", return_value=[]),
        ):
            res = publish_all_rendered(config=self.cfg, db=self.db, include_cloud=False, ensure_localized=False)
        self.assertTrue(res["stopped_for_quota"])
        self.assertEqual(len(res["failed"]), 1)
        self.assertEqual(self.db.get_project("pq2")["status"], "step3_rendered")

    def test_discover_and_publish_meta_pack_for_rendered_and_already_uploaded_projects(self) -> None:
        a3_pub = self._add_project("mp_pub", "DharmaGatha (धर्मगाथा)", "Hindi (Expressive Storytelling)", "mppub")
        self.db.update_project_stage("mp_pub", status="Published", current_step=4, youtube_url="https://youtu.be/EXISTING1")
        a3_ren = self._add_project("mp_ren", "DharmaGatha (धर्मगाथा)", "Hindi (Expressive Storytelling)", "mpren")
        self._add_project("mp_unmap", "THE CORE ARC", "English (US)", "mpunmap")

        dg_ch_id = str(self.db.get_project("mp_pub")["target_channel_id"])
        self.db.upsert_meta_destination(
            dest_id="meta_dg_test",
            label="DharmaGatha (@dharmagathaepic)",
            youtube_channel_id=dg_ch_id,
            fb_page_id="1478893498649351",
            fb_page_name="DharmaGatha",
            fb_page_access_token="PAGE_TOK",
            ig_user_id="17841453741112122",
            ig_username="dharmagathaepic",
            ig_access_token="IG_TOK",
        )

        found = discover_meta_publishable_projects(self.db, include_cloud=False)
        self.assertEqual({r["project_id"] for r in found["ready"]}, {"mp_pub", "mp_ren"})
        self.assertTrue(any(s["project_id"] == "mp_unmap" for s in found["skipped"]))

        calls = []

        def _fake_fb_long(**kw):
            calls.append(("fb_long", kw["title"]))
            return {"ok": True, "video_id": f"fbl_{len(calls)}", "permalink": f"https://fb.com/v/{len(calls)}"}

        def _fake_fb_reel(**kw):
            calls.append(("fb_reel", kw["title"]))
            return {"ok": True, "video_id": f"fbr_{len(calls)}", "permalink": f"https://fb.com/r/{len(calls)}"}

        def _fake_ig_reel(**kw):
            calls.append(("ig_reel", kw["caption"][:20]))
            return {"ok": True, "media_id": f"igr_{len(calls)}", "permalink": f"https://ig.com/reel/{len(calls)}"}

        from contextlib import nullcontext

        with (
            patch("storage.gdrive_sync.resolve_cloud_pull_url_for_media", side_effect=lambda *a, **kw: nullcontext("https://drive.usercontent.google.com/download?id=dummy&export=download&confirm=t")),
            patch("backend.meta_publisher.publish_facebook_long_video", side_effect=_fake_fb_long),
            patch("backend.meta_publisher.publish_facebook_reel", side_effect=_fake_fb_reel),
            patch("backend.meta_publisher.publish_instagram_reel", side_effect=_fake_ig_reel),
        ):
            res = publish_all_rendered(config=self.cfg, db=self.db, include_cloud=False, include_meta=True, meta_only=True)

        self.assertTrue(res["ok"], res)
        self.assertEqual(len(res["meta_published"]), 2)
        self.assertEqual(len(res["meta_failed"]), 0)
        # Each project has 1 long + 2 reels (hook + detail_1) -> 2 * (1 fb_long + 2 fb_reel + 2 ig_reel) = 10 calls
        self.assertEqual(sum(1 for t, _ in calls if t == "fb_long"), 2)
        self.assertEqual(sum(1 for t, _ in calls if t == "fb_reel"), 4)
        self.assertEqual(sum(1 for t, _ in calls if t == "ig_reel"), 4)

        self.assertEqual(len(self.db.list_meta_publish_records(project_id="mp_pub")), 5)
        self.assertEqual(len(self.db.list_meta_publish_records(project_id="mp_ren")), 5)
        man_pub = load_publish_manifest(Path(a3_pub.project_dir))
        self.assertEqual(man_pub["meta"]["ig_username"], "dharmagathaepic")
        self.assertEqual(man_pub["meta"]["roles"]["long"]["fb_status"], "published")
        self.assertEqual(man_pub["meta"]["roles"]["hook"]["ig_status"], "published")
        man_ren = load_publish_manifest(Path(a3_ren.project_dir))
        self.assertEqual(man_ren["meta"]["roles"]["detail_1"]["fb_status"], "published")

        # Re-discovery must be idempotent (nothing left pending)
        again = discover_meta_publishable_projects(self.db, include_cloud=False)
        self.assertEqual(again["ready"], [])

    def test_short_funnel_description_and_related_video_manifest_tracking(self) -> None:
        from backend.agent4_youtube_publisher import build_short_funnel_description

        desc_en = build_short_funnel_description(
            topic="Why Airplane Windows Have That Tiny Hole",
            language_tone="English (US)",
            short_hook_script="That tiny hole keeps 100% of cabin pressure on the outer pane.",
            long_video_url="https://www.youtube.com/watch?v=J6K4PzXZS1E",
            tags=["aviation", "science"],
        )
        self.assertIn("above this Short's title", desc_en)
        self.assertNotIn("Tap the link above to watch", desc_en)
        self.assertIn("#Shorts", desc_en)

        a3 = self._add_project("rel1", "CoreArc System", "English (US)", "relp")
        uploads = []

        def _fake_upload(project_id, **kw):
            uploads.append(kw)
            n = len(uploads)
            return Agent4Output(
                record_id=f"rr{n}",
                video_id=f"RVID{n}",
                watch_url=f"https://www.youtube.com/watch?v=RVID{n}" if not kw.get("is_short") else f"https://www.youtube.com/shorts/RVID{n}",
                studio_url="s",
                title=kw["title"],
                privacy_status="private",
                scheduled_publish_at=kw.get("scheduled_publish_at_iso"),
            )

        with (
            patch("backend.agent4_youtube_publisher.run_agent4_youtube_publish", side_effect=_fake_upload),
            patch("backend.agent4_youtube_publisher.list_user_youtube_playlists", return_value=[]),
            patch("backend.studio_dub_uploader.is_external_chrome_available", return_value=False),
        ):
            res = publish_all_rendered(config=self.cfg, db=self.db, include_cloud=False, ensure_localized=False, include_meta=False)

        self.assertTrue(res["ok"], res)
        man = load_publish_manifest(Path(a3.project_dir))
        hook_v = next(v for v in man["videos"] if v["role"] == "hook")
        self.assertEqual(hook_v["related_video_id"], "RVID1")
        self.assertEqual(hook_v["end_screen_tasks"]["related_video"], "pending")

        mark_studio_task("rel1", "hook", "_video", "related_video", "done", note="Linked in Studio", db=self.db)
        man_after = load_publish_manifest(Path(a3.project_dir))
        hook_after = next(v for v in man_after["videos"] if v["role"] == "hook")
        self.assertEqual(hook_after["end_screen_tasks"]["related_video"], "done")


if __name__ == "__main__":
    unittest.main()

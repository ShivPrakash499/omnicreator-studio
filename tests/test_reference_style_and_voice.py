"""Unit tests for Reference-Channel Visual Themes, Syntax Guard & Expressive Paused Narration."""

from __future__ import annotations

import unittest

from backend.agent2_scene_scripter import _channel_narration_craft_guide
from backend.schemas import Agent1Output, StoryboardBeat
from backend.threejs_video_engine import (
    _validate_canvas_js_syntax,
    infer_channel_visual_theme,
)
from render_engine.audio_mixer import (
    _parse_pause_segments,
    _prepare_gemini_expressive_transcript,
)


def _mk_agent1(niche: str, topic: str, lang: str) -> Agent1Output:
    return Agent1Output(
        topic=topic,
        niche=niche,
        language_tone=lang,
        target_duration_minutes=6.0,
        selected_title=topic,
        title_options=[topic, f"{topic} 2", f"{topic} 3"],
        seo_description="Description",
        tags=[f"tag{i}" for i in range(20)],
        thumbnail_headline="TEST",
        thumbnail_badge="TEST",
        thumbnail_visual_concept="Test visual",
        bgm_style_reference="Test score",
        hook_script_0_45s="Hook script.",
        climax_misconception_aha="Aha script.",
        outro_cta_script="Subscribe.",
        storyboard_beats=[
            StoryboardBeat(
                beat_id=i,
                phase="Core_Act",
                beat_title=f"Beat {i}",
                start_sec=float((i - 1) * 10),
                duration_sec=10.0,
                narrative_summary="Summary",
                visual_direction="Visual",
                retention_device="Hook",
            )
            for i in range(1, 4)
        ],
    )


class TestReferenceStyleAndVoice(unittest.TestCase):
    def test_infer_channel_visual_theme_maps_all_four_flagships(self) -> None:
        a_tech = _mk_agent1(
            "AI & Future Tech",
            "How Stripe Processes 10,000 Payments Per Second",
            "English (US Tech · Fireship / ByteByteGo Style)",
        )
        a_fin = _mk_agent1(
            "Personal Finance & Investing",
            "Roth IRA vs 401(k) — Visual Tax Breakdown",
            "English (US Finance · Plain Bagel / Money & Macro Style)",
        )
        a_sci = _mk_agent1(
            "Science & Space",
            "How Electricity Actually Travels",
            "English (US STEM · 3Blue1Brown / Veritasium Style)",
        )
        a_geo = _mk_agent1(
            "History & Geopolitics",
            "Why US High-Speed Rail Costs 10x More",
            "English (US Documentary · Wendover / PolyMatter Style)",
        )
        self.assertEqual(infer_channel_visual_theme(a_tech), "bytebytego_tech")
        self.assertEqual(infer_channel_visual_theme(a_fin), "plain_bagel_finance")
        self.assertEqual(infer_channel_visual_theme(a_sci), "blue3brown_science")
        self.assertEqual(infer_channel_visual_theme(a_geo), "wendover_geo")

    def test_validate_canvas_js_syntax_detects_valid_and_broken_js(self) -> None:
        good = "const x = 1; return function(ctx, W, H, t, u) { ctx.fillRect(0, 0, W, H); };"
        bad = "const x = 1; return function(ctx, W, H, t, u { ctx.fillRect(0, 0, W, H); };"
        ok_good, err_good = _validate_canvas_js_syntax(good)
        ok_bad, err_bad = _validate_canvas_js_syntax(bad)
        self.assertTrue(ok_good, msg=f"Unexpected error: {err_good}")
        self.assertFalse(ok_bad)
        self.assertTrue(len(err_bad) > 0)

    def test_prepare_gemini_expressive_transcript_preserves_pauses_and_strips_stage_directions(self) -> None:
        vo = "One, Idempotency Keys. A naive retry charges twice. Stripe checks Redis first."
        ssml = (
            "[Calm senior engineer] One, Idempotency Keys. <break time=\"0.45s\"/> "
            "A naive retry charges twice. <break time=\"0.7s\"/> "
            "Stripe checks Redis first. <break time=\"1.0s\"/>"
        )
        out = _prepare_gemini_expressive_transcript(vo, ssml)
        self.assertNotIn("[Calm", out)
        self.assertNotIn("<break", out)
        self.assertIn("<short pause>", out)
        self.assertIn("<pause>", out)
        self.assertFalse(out.endswith("<long pause>"))

    def test_prepare_gemini_expressive_transcript_auto_inserts_breath_pause_on_untagged_text(self) -> None:
        vo = "One, Idempotency Keys. Stripe attaches a unique UUID key to every request."
        out = _prepare_gemini_expressive_transcript(vo, "")
        self.assertIn("<short pause>", out)

    def test_parse_pause_segments_honors_breaks_and_caps_segment_count(self) -> None:
        vo = "A. B. C. D. E. F."
        ssml = (
            'A. <break time="0.45s"/> B. <break time="0.2s"/> C. <break time="0.8s"/> '
            'D. <break time="0.2s"/> E. <break time="0.3s"/> F.'
        )
        segs = _parse_pause_segments(vo, ssml, max_segments=4)
        self.assertLessEqual(len(segs), 4)
        self.assertGreaterEqual(len(segs), 2)
        self.assertEqual(segs[-1][1], 0.0)
        self.assertTrue(any(p >= 0.75 for _, p in segs[:-1]))

    def test_channel_narration_craft_guide_covers_all_four_channels(self) -> None:
        g_tech = _channel_narration_craft_guide(_mk_agent1("AI & Future Tech", "How Stripe Works", "English"))
        g_fin = _channel_narration_craft_guide(_mk_agent1("Personal Finance & Investing", "Roth IRA Math", "English"))
        g_sci = _channel_narration_craft_guide(_mk_agent1("Science & Space", "Transistor Physics", "English"))
        g_geo = _channel_narration_craft_guide(_mk_agent1("History & Geopolitics", "Strait of Malacca", "English"))
        self.assertIn("BYTEBYTEGO", g_tech)
        self.assertIn("PLAIN BAGEL", g_fin)
        self.assertIn("VERITASIUM", g_sci)
        self.assertIn("WENDOVER", g_geo)

    def test_select_highlight_windows_supports_up_to_ten_shorts_with_skip_opening(self) -> None:
        from backend.schemas import Agent2Output, SceneClipSpec
        from backend.zero_cost_studio import _select_highlight_windows

        a1 = _mk_agent1("AI & Future Tech", "How Stripe Works", "English")
        scenes = [
            SceneClipSpec(
                scene_index=i,
                beat_phase="Visual_Hook_0_45s" if i == 1 else ("Climax_Aha" if i == 6 else "Core_Act"),
                chapter_label=f"Stage {i} Architecture",
                start_sec=float((i - 1) * 30),
                duration_sec=10.0,
                visual_prompt_veo_omni="Crisp whiteboard system design animation showing server pipeline.",
                voiceover_text=f"Stage {i} processes incoming requests cleanly with atomic locks.",
            )
            for i in range(1, 11)
        ]
        a2 = Agent2Output(
            topic=a1.topic,
            niche=a1.niche,
            language_tone=a1.language_tone,
            total_scenes=len(scenes),
            total_estimated_duration_sec=100.0,
            scenes=scenes,
        )
        wins = _select_highlight_windows(360.0, 8, 30.0, agent2=a2, skip_opening_sec=18.0)
        self.assertEqual(len(wins), 8)
        self.assertTrue(all(w[0] >= 18.0 for w in wins))
        # Must be sorted chronologically
        starts = [w[0] for w in wins]
        self.assertEqual(starts, sorted(starts))

    def test_agent3_output_serializes_extra_shorts(self) -> None:
        from backend.schemas import Agent3Output

        a3 = Agent3Output(
            project_dir="/tmp/proj",
            video_16x9_path="/tmp/proj/final.mp4",
            video_9x16_shorts_path="/tmp/proj/hook.mp4",
            thumbnail_16x9_path="/tmp/proj/thumb.png",
            ass_subtitles_9x16_path="/tmp/proj/s9.ass",
            bgm_stem_path="/tmp/proj/bgm.wav",
            final_duration_sec=180.0,
            shorts_duration_sec=16.0,
            scene_count_rendered=18,
            exact_chapters_text="00:00 - Intro",
            extra_shorts=[
                {"path": "/tmp/proj/openshort_01.mp4", "title": "Short #01 — Key Lock", "start_sec": 24.0, "duration_sec": 35.0},
                {"path": "/tmp/proj/openshort_02.mp4", "title": "Short #02 — Ledger", "start_sec": 90.0, "duration_sec": 35.0},
            ],
        )
        dumped = a3.model_dump()
        self.assertEqual(len(dumped["extra_shorts"]), 2)
        reloaded = Agent3Output.model_validate(dumped)
        self.assertEqual(reloaded.extra_shorts[1]["title"], "Short #02 — Ledger")

    def test_dharmagatha_comic_preset_and_prompt_generation(self) -> None:
        from backend.config import (
            CINEMA_STYLE_PRESETS,
            DHARMAGATHA_COMIC_PRESET,
            build_cinematic_video_prompt,
            is_comic_visual_preset,
            is_dharmagatha_channel,
            parse_characters_from_bible,
        )

        self.assertIn(DHARMAGATHA_COMIC_PRESET, CINEMA_STYLE_PRESETS)
        self.assertTrue(is_comic_visual_preset(DHARMAGATHA_COMIC_PRESET))
        self.assertFalse(is_comic_visual_preset("🎬 Hollywood IMAX Documentary (Default)"))
        self.assertTrue(is_dharmagatha_channel("DharmaGatha (धर्मगाथा)"))
        self.assertFalse(is_dharmagatha_channel("CoreArc Systems"))

        comic_p = build_cinematic_video_prompt(
            "Lord Krishna stands beside Arjuna on the golden chariot at twilight Kurukshetra.",
            niche="Religious & Devotional",
            cinema_preset=DHARMAGATHA_COMIC_PRESET,
        )
        self.assertIn("graphic novel", comic_p.lower())
        self.assertIn("zero speech bubbles", comic_p.lower())

        chars = parse_characters_from_bible(
            "Shri Krishna: serene blue-hued divine charioteer with peacock crown and saffron pitambara",
            cinema_preset=DHARMAGATHA_COMIC_PRESET,
        )
        self.assertEqual(len(chars), 1)
        self.assertIn("graphic novel", chars[0]["portrait_prompt"].lower())

    def test_universal_comic_profiles_cover_horror_religious_scifi_crime(self) -> None:
        from backend.config import (
            CINEMA_STYLE_PRESETS,
            DHARMAGATHA_COMIC_PRESET,
            HORROR_COMIC_PRESET,
            SUPPORTED_NICHES,
            UNIVERSAL_COMIC_PRESET,
            get_comic_style_profile,
            is_comic_visual_preset,
        )

        self.assertIn("Horror & Supernatural", SUPPORTED_NICHES)
        self.assertIn("Comic & Graphic Novel", SUPPORTED_NICHES)
        for preset in (UNIVERSAL_COMIC_PRESET, HORROR_COMIC_PRESET, DHARMAGATHA_COMIC_PRESET):
            self.assertIn(preset, CINEMA_STYLE_PRESETS)
            self.assertTrue(is_comic_visual_preset(preset))

        horror_prof = get_comic_style_profile(HORROR_COMIC_PRESET, "Horror & Supernatural")
        self.assertEqual(horror_prof["border_hex"], "0xDC2626")
        self.assertIn("horror", horror_prof["style_name"].lower())

        myth_prof = get_comic_style_profile(UNIVERSAL_COMIC_PRESET, "Religious & Devotional")
        self.assertEqual(myth_prof["border_hex"], "0xF59E0B")
        self.assertIn("myth", myth_prof["style_name"].lower())

        scifi_prof = get_comic_style_profile(UNIVERSAL_COMIC_PRESET, "AI & Future Tech")
        self.assertEqual(scifi_prof["border_hex"], "0x38BDF8")

        crime_prof = get_comic_style_profile(UNIVERSAL_COMIC_PRESET, "1920s Crime Saga (Peaky Blinders)")
        self.assertEqual(crime_prof["border_hex"], "0xD97706")

    def test_lyria_prompt_sanitizer_removes_proper_nouns_for_recitation_safety(self) -> None:
        from render_engine.audio_mixer import _sanitize_lyria_prompt

        raw = "Hans Zimmer Mahabharata Kurukshetra war score for Bheem vs Duryodhana with Blade Runner synth"
        cleaned, fallback = _sanitize_lyria_prompt(raw, "Religious & Devotional", "⚔️ Epic Mythological & Mahabharata War")
        for variant in (cleaned, fallback):
            low = variant.lower()
            for forbidden in ("hans zimmer", "mahabharata", "kurukshetra", "bheem", "duryodhana", "blade runner"):
                self.assertNotIn(forbidden, low)
            self.assertIn("instrumental", low)
            self.assertIn("no vocals", low)

    def test_multi_character_series_cast_lock_and_scene_matching(self) -> None:
        import tempfile
        from pathlib import Path
        from backend.agent3_media_composer import match_scene_cast_references, resolve_and_ensure_cast_portraits
        from backend.config import HORROR_COMIC_PRESET, OmniStudioConfig
        from backend.schemas import Agent1Output, Agent2Output, SceneClipSpec
        from backend.series_engine import _build_baseline_series_bible, build_series_episode_context

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            bible = _build_baseline_series_bible(
                "Midnight Haveli",
                "A paranormal detective battles an ancient curse across episodes.",
                "Horror & Supernatural",
                "Hindi (Expressive Storytelling)",
                cinema_preset=HORROR_COMIC_PRESET,
                bgm_preset="👻 Dark Horror & Supernatural Dread (Deep Drone, Eerie Strings & Heartbeat)",
                num_characters=3,
                series_id="ser_horror_test",
            )
            self.assertEqual(len(bible.characters), 3)
            self.assertIn("graphic novel", bible.characters[0].portrait_prompt.lower())

            # Fake locked portraits on disk for all 3 series cast members
            fake_png = b"\x89PNG\r\n\x1a\n" + (b"\x00" * 9000)
            for ch in bible.characters:
                p = td_p / f"{ch.name.replace(' ', '_').lower()}.png"
                p.write_bytes(fake_png)
                ch.portrait_path = str(p)

            ctx = build_series_episode_context(bible, episode_number=2)
            self.assertEqual(len(ctx["cast_portraits"]), 3)

            a1 = Agent1Output.model_construct(
                topic="Episode 2: The Cursed Stepwell",
                niche="Horror & Supernatural",
                language_tone="Hindi (Expressive Storytelling)",
                target_minutes=3.0,
                character_bible=ctx["character_bible"],
                character_anchor_prompt=ctx["character_anchor_prompt"],
                series_id="",
            )
            sc1 = SceneClipSpec(
                scene_index=1,
                beat_phase="Visual_Hook_0_45s",
                chapter_label="Entry",
                duration_sec=8.0,
                voiceover_text="Dev and Ananya step into the dark haveli with a brass lantern.",
                visual_prompt_veo_omni="Dev and Ananya stand together before the haunted stepwell.",
                camera_and_lighting_cue="Low angle",
                sfx_cue="howling wind",
                features_main_character=True,
            )
            a2 = Agent2Output.model_construct(topic=a1.topic, total_duration_sec=8.0, scenes=[sc1])
            cfg = OmniStudioConfig(gemini_api_key="")
            cast_entries, _ = resolve_and_ensure_cast_portraits(
                a1,
                a2,
                td_p / "renders",
                series_cast_portraits=ctx["cast_portraits"],
                cinema_preset=HORROR_COMIC_PRESET,
                config=cfg,
            )
            self.assertEqual(len(cast_entries), 3)
            self.assertTrue(all(bool(c.get("portrait_bytes")) for c in cast_entries))

            matched = match_scene_cast_references(sc1, cast_entries, has_explicit_flags=True)
            matched_names = [m["name"] for m in matched]
            self.assertGreaterEqual(len(matched_names), 2)
            self.assertTrue(any("Dev" in n for n in matched_names))
            self.assertTrue(any("Ananya" in n for n in matched_names))

    def test_foley_sfx_detects_open_ground_howling_wind_and_combat_offline(self) -> None:
        import os
        import tempfile
        from pathlib import Path
        from render_engine.foley_sfx import _compute_wav_rms, detect_scene_sfx_cues, synthesize_scene_foley_fallback

        cues = detect_scene_sfx_cues(
            "open ground howling battlefield wind and golden mace clash",
            "Wide battlefield across Kurukshetra under storm clouds with fire embers",
            "",
            "Climax_Aha",
        )
        self.assertIn("open_ground_wind", cues)
        self.assertIn("weapon_clash", cues)
        self.assertIn("thunder", cues)
        self.assertIn("fire", cues)

        prev_off = os.environ.get("OMNI_OFFLINE_SFX")
        os.environ["OMNI_OFFLINE_SFX"] = "1"
        try:
            with tempfile.TemporaryDirectory() as td:
                out_w = Path(td) / "test_foley.wav"
                res = synthesize_scene_foley_fallback(
                    out_w,
                    sfx_cue="howling wind across open ground, heavy mace clash",
                    visual_prompt="Wide open battlefield under howling storm wind",
                    duration_sec=3.0,
                    scene_index=1,
                    beat_phase="Climax_Aha",
                )
                self.assertIsNotNone(res)
                self.assertTrue(out_w.exists())
                self.assertGreater(_compute_wav_rms(out_w), 500.0)
        finally:
            if prev_off is None:
                os.environ.pop("OMNI_OFFLINE_SFX", None)
            else:
                os.environ["OMNI_OFFLINE_SFX"] = prev_off

    def test_anime_2d_and_cartoon_3d_presets_and_multi_speaker_casting(self) -> None:
        import tempfile
        from pathlib import Path
        from backend.config import (
            ANIME_2D_PRESET,
            CARTOON_3D_PRESET,
            CINEMA_STYLE_PRESETS,
            build_cinematic_video_prompt,
            get_comic_style_profile,
            is_3d_cartoon_preset,
            is_anime_2d_preset,
            is_stylized_animation_preset,
        )
        from render_engine.audio_mixer import build_episode_voice_cast, parse_scene_dialogue_lines
        from render_engine.subtitle_engine import extract_multi_speaker_word_timestamps, write_active_highlight_ass_file

        self.assertIn(ANIME_2D_PRESET, CINEMA_STYLE_PRESETS)
        self.assertIn(CARTOON_3D_PRESET, CINEMA_STYLE_PRESETS)
        self.assertTrue(is_anime_2d_preset(ANIME_2D_PRESET))
        self.assertTrue(is_3d_cartoon_preset(CARTOON_3D_PRESET))
        self.assertTrue(is_stylized_animation_preset(ANIME_2D_PRESET))
        self.assertTrue(is_stylized_animation_preset(CARTOON_3D_PRESET))

        anime_p = build_cinematic_video_prompt("Young monk conjures a wind vortex", niche="Comic & Graphic Novel", cinema_preset=ANIME_2D_PRESET)
        self.assertIn("cel-shaded", anime_p.lower())
        cgi_p = build_cinematic_video_prompt("Little Krishna reaches for butter pot", niche="Religious & Devotional", cinema_preset=CARTOON_3D_PRESET)
        self.assertIn("3d stylized", cgi_p.lower())
        self.assertIn("zero 2d ink outlines", cgi_p.lower())
        self.assertIn("3d", get_comic_style_profile(CARTOON_3D_PRESET)["style_name"].lower())

        # Multi-speaker inline parser & unique voice casting
        inline_script = (
            "Narrator: वृंदावन की सुबह थी।\n"
            "Bal Krishna: मैया, मैंने माखन नहीं खाया!\n"
            "Maiya Yashoda: अरे कान्हा, सच बता!"
        )
        parsed = parse_scene_dialogue_lines(inline_script)
        self.assertEqual(len(parsed), 3)
        self.assertEqual([p["speaker"] for p in parsed], ["Narrator", "Bal Krishna", "Maiya Yashoda"])

        cast = build_episode_voice_cast(
            [{"voiceover_text": inline_script, "dialogue_lines": []}],
            language_tone="Hindi (Expressive Storytelling)",
        )
        voices = [cast[k]["gemini_voice"] for k in ("narrator", "bal krishna", "maiya yashoda")]
        self.assertEqual(len(set(voices)), 3)  # All 3 speakers get distinct voices!
        self.assertEqual(cast["narrator"]["gemini_voice"], "Charon")
        self.assertEqual(cast["bal krishna"]["gemini_voice"], "Puck")
        self.assertEqual(cast["maiya yashoda"]["gemini_voice"], "Aoede")

        # Clean transparent word-highlight ASS subtitles (speaker labels stripped so screen stays clutter-free)
        segs = [
            {"speaker": "सूत्रधार", "text": "वृंदावन की सुबह", "start_sec": 0.1, "end_sec": 2.0, "color_ass": "&H0060D8FF"},
            {"speaker": "Bal Shri Krishna", "text": "मैंने माखन नहीं खाया!", "start_sec": 2.4, "end_sec": 4.5, "color_ass": "&H0080FFA8"},
        ]
        words = extract_multi_speaker_word_timestamps(segs, scene_start_offset_sec=0.0, scene_id=1)
        self.assertGreaterEqual(len(words), 6)
        with tempfile.TemporaryDirectory() as td:
            ass_p = Path(td) / "multi.ass"
            write_active_highlight_ass_file(words, ass_p)
            txt = ass_p.read_text(encoding="utf-8")
            self.assertIn("Style: Default", txt)
            self.assertIn("वृंदावन", txt)
            self.assertIn("माखन", txt)
            self.assertNotIn("● सूत्रधार", txt)

    def test_native_9x16_shorts_thumbnail_generation_and_cover_fit(self) -> None:
        import tempfile
        from pathlib import Path
        from PIL import Image
        from render_engine.thumbnail_studio import (
            _detect_topic_visual_kind,
            _fit_cover_rgba,
            generate_high_ctr_thumbnail,
        )

        # Verify topic-aware editorial visual classifier routes all 5 channel archetypes cleanly
        self.assertEqual(_detect_topic_visual_kind("Why 30-Year Mortgages Cost Double", "Personal Finance & Investing"), "finance")
        self.assertEqual(_detect_topic_visual_kind("How Stripe Handles 10,000 Payments/Sec", "AI & Tech Explained"), "tech")
        self.assertEqual(_detect_topic_visual_kind("How Electricity Actually Travels", "Science & Engineering"), "science")
        self.assertEqual(_detect_topic_visual_kind("Why US High-Speed Rail Costs 10x More", "History & Geopolitics"), "geopolitics")
        self.assertEqual(_detect_topic_visual_kind("Bheem vs Duryodhana Climax Duel", "Mythology & Dharma"), "story_comic")

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # 1) Offline compositor native 9:16 Shorts cover -> exact 1080x1920
            out_9x16 = td_p / "thumb_9x16.png"
            p9, eng9 = generate_high_ctr_thumbnail(
                out_9x16,
                topic="How Stripe Handles 10,000 Payments/Sec",
                niche="AI & Tech Explained",
                headline="10,000 TPS SECRET",
                badge_label="SYSTEM DESIGN",
                graphic_concept="Glowing payment pipeline",
                use_ai_image_api=False,
                aspect_ratio="9:16",
            )
            self.assertEqual(p9, out_9x16)
            self.assertIn("9:16", eng9)
            with Image.open(p9) as im9:
                self.assertEqual(im9.size, (1080, 1920))

            # 2) Landscape 16:9 custom backdrop -> cover-fitted native 1080x1920 (no squishing!)
            bd_16x9 = td_p / "scene_frame_16x9.png"
            Image.new("RGB", (1920, 1080), (18, 42, 84)).save(bd_16x9, format="PNG")
            out_9x16_bd = td_p / "thumb_9x16_from_bd.png"
            p9_bd, eng9_bd = generate_high_ctr_thumbnail(
                out_9x16_bd,
                topic="Why 30-Year Mortgages Cost Double",
                niche="Personal Finance & Investing",
                headline="MORTGAGE TRAP",
                badge_label="MONEY MATH",
                graphic_concept="Compound curve",
                use_ai_image_api=False,
                custom_backdrop_path=bd_16x9,
                aspect_ratio="9:16",
            )
            self.assertIn("9:16", eng9_bd)
            with Image.open(p9_bd) as im9_bd:
                self.assertEqual(im9_bd.size, (1080, 1920))

            # 3) Standard 16:9 Long Video thumbnail -> exact 1920x1080
            out_16x9 = td_p / "thumb_16x9.png"
            p16, eng16 = generate_high_ctr_thumbnail(
                out_16x9,
                topic="How Stripe Handles 10,000 Payments/Sec",
                niche="AI & Tech Explained",
                headline="10,000 TPS SECRET",
                badge_label="SYSTEM DESIGN",
                graphic_concept="Glowing payment pipeline",
                use_ai_image_api=False,
                aspect_ratio="16:9",
            )
            self.assertEqual(eng16, "local_studio_compositor")
            with Image.open(p16) as im16:
                self.assertEqual(im16.size, (1920, 1080))

            # 4) Aspect-preserving cover-fit check (1:1 -> 9:16 preserves exact target size)
            sq = Image.new("RGBA", (1024, 1024), (20, 40, 80, 255))
            fitted = _fit_cover_rgba(sq, 1080, 1920)
            self.assertEqual(fitted.size, (1080, 1920))


if __name__ == "__main__":
    unittest.main()

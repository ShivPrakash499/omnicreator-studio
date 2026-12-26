from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from backend.agent1_seo_storyboard import _build_dynamic_baseline_storyboard
from backend.agent2_scene_scripter import (
    audit_script_repetition,
    run_agent2_scene_scripting,
)
from backend.config import OmniStudioConfig
from backend.schemas import SceneClipSpec

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_scene(idx: int, phase: str, vo: str, chap: str = "Chapter") -> SceneClipSpec:
    return SceneClipSpec(
        scene_index=idx,
        beat_phase=phase,
        chapter_label=chap,
        duration_sec=8.5,
        visual_prompt_veo_omni="Cinematic widescreen shot showing distinct advancing narrative moment with rich depth.",
        voiceover_text=vo,
    )


class TestScriptRepetitionGuard(unittest.TestCase):
    def test_audit_catches_chunk_boundary_repeat_and_premature_hindi_outro(self) -> None:
        # Reproduce exact bugs observed on CoreArc (S16<->S17) & DharmaGatha (S18 premature outro + S14<->S24 loop)
        scenes = [
            _make_scene(1, "Visual_Hook_0_45s", "Imagine watching the ocean churn until cosmic poison erupts across three worlds."),
            _make_scene(2, "Core_Act", "The gods and demons agreed to pull Mount Mandara together using Vasuki."),
            _make_scene(3, "Core_Act", "Lord Vishnu appeared as the giant tortoise Kurma to steady the mountain."),
            _make_scene(4, "Core_Act", "Now let's test The Spotlight Trick on our opening riddle. The trophy would not fit in the suitcase because IT was too big."),
            _make_scene(5, "Core_Act", "Let's test The Spotlight Trick live. The trophy would not fit in the suitcase because IT was too big."),
            _make_scene(6, "Outro_CTA", "यदि यह कथा हृदय को छू गई हो तो चैनल को अभी सब्सक्राइब करें और कमेंट में हर हर महादेव लिखें।"),
            _make_scene(7, "Core_Act", "Meanwhile on snowy Mount Kailash, Shiva meditated in absolute stillness."),
            _make_scene(8, "Core_Act", "Devas begged Shiva to save creation from the scorching dark flames."),
            _make_scene(9, "Climax_Aha", "Parvati held his throat so the poison neither sank inside nor burned the outer cosmos."),
            _make_scene(10, "Outro_CTA", "Subscribe now for more hidden stories of timeless dharma!"),
        ]
        rep = audit_script_repetition(scenes)
        self.assertFalse(rep["ok"])
        # S05 duplicates S04's sentence & high Jaccard overlap!
        self.assertIn(5, rep["flagged_scene_indices"])
        self.assertTrue(any(r["repeat_scene"] == 5 for r in rep["repeated_sentences"]))
        # S06 is a premature Outro_CTA at 60% of the video!
        self.assertIn(6, rep["phase_loop_scenes"])
        self.assertIn(6, rep["flagged_scene_indices"])

    def test_audit_passes_clean_non_repeating_hindi_and_english_scripts(self) -> None:
        scenes = [
            _make_scene(1, "Visual_Hook_0_45s", "जब नन्हे बाल हनुमान ने उगते सूर्य को मीठा फल समझकर छलाँग लगाई, तो तीनों लोक दहल उठे!"),
            _make_scene(2, "Core_Act", "अंजना गिरि की शांत कुटिया में प्रातःकाल भूखे मारुति ने क्षितिज पर लालिमा देखी।"),
            _make_scene(3, "Core_Act", "सूर्य देव के सात घोड़ों वाले रथ पर तेज शांत हो गया और राहु क्रोधित हो उठा।"),
            _make_scene(4, "Micro_Retention_Loop", "राहु को पीछे धकेलने के बाद स्वर्ग की सभा में देवराज इंद्र ने ऐरावत मँगवाया।"),
            _make_scene(5, "Climax_Aha", "पवन देव ने प्राण-वायु रोक दी और सभी देवताओं ने हनुमान को अमर वरदान प्रदान किए।"),
            _make_scene(6, "Outro_CTA", "कमेंट में जय बजरंगबली लिखें और धर्मगाथा चैनल को अभी सब्सक्राइब करें!"),
        ]
        rep = audit_script_repetition(scenes)
        self.assertTrue(rep["ok"], f"Clean script should pass audit, got: {rep}")
        self.assertEqual(rep["flagged_scene_indices"], [])

    def test_agent2_batch_lock_prevents_climax_outro_leak_and_repairs_duplicates(self) -> None:
        a1 = _build_dynamic_baseline_storyboard(
            topic="Samudra Manthan: How Shiva Became Neelkanth",
            niche="Religious & Devotional",
            language_tone="English (US)",
            target_duration_minutes=6.0,
            competitors=[],
            autocomplete_kws=[],
            video_format="long_and_short",
        )
        captured_prompts: list[str] = []

        def _fake_call_interaction(_client, **kwargs):
            prompt_txt = str(kwargs.get("input") or "")
            captured_prompts.append(prompt_txt)
            # Determine if this is the Continuity Repair pass or a normal batch pass
            if "Senior Continuity Script Editor" in prompt_txt:
                m_start = prompt_txt.find("Flagged scenes JSON:\n")
                raw_arr = prompt_txt[m_start + len("Flagged scenes JSON:\n") :].split("\nReturn STRICT JSON")[0]
                targets = json.loads(raw_arr)
                repaired = {
                    "scenes": [
                        {
                            "scene_index": t["scene_index"],
                            "voiceover_text": f"rep{t['scene_index']}sun rep{t['scene_index']}riv rep{t['scene_index']}mtn rep{t['scene_index']}tmp rep{t['scene_index']}vic.",
                            "ssml_voice_cues": f"rep{t['scene_index']}sun rep{t['scene_index']}riv rep{t['scene_index']}mtn rep{t['scene_index']}tmp rep{t['scene_index']}vic.",
                            "dialogue_lines": [],
                            "on_screen_callout": f"FRESH STEP {t['scene_index']}",
                        }
                        for t in targets
                    ]
                }
                return mock.Mock(output_text=json.dumps(repaired))

            if "Master Narrative Continuity Architect" in prompt_txt:
                plan = {
                    "plan": [
                        {"scene_index": i, "unique_micro_beat": f"Distinct progressive micro-beat {i} advancing story forward."}
                        for i in range(1, 37)
                    ]
                }
                return mock.Mock(output_text=json.dumps(plan))

            m_idx = prompt_txt.find("Baseline scaffold JSON:\n")
            scaffold = json.loads(prompt_txt[m_idx + len("Baseline scaffold JSON:\n") :])
            # Deliberately simulate a rogue Batch 1 trying to jump to Outro_CTA AND duplicate a sentence!
            out_sc = []
            for sc in scaffold:
                sc_copy = dict(sc)
                idx = int(sc_copy["scene_index"])
                if idx == 18:
                    sc_copy["beat_phase"] = "Outro_CTA"  # Rogue early outro!
                    sc_copy["voiceover_text"] = "Subscribe now to the channel because this story is over!"
                elif idx == 19:
                    sc_copy["voiceover_text"] = "Unique narrative line for scene seventeen repeated verbatim across chunk seam."
                elif idx == 17:
                    sc_copy["voiceover_text"] = "Unique narrative line for scene seventeen repeated verbatim across chunk seam."
                else:
                    sc_copy["voiceover_text"] = (
                        f"alpha{idx}beta gamma{idx}delta omega{idx}sigma kappa{idx}theta lambda{idx}zeta phi{idx}psi."
                    )
                out_sc.append(sc_copy)
            return mock.Mock(output_text=json.dumps({"scenes": out_sc}))

        cfg = OmniStudioConfig(gemini_api_key="AIzaSyFakeKeyForUnitTesting1234567890")
        with (
            mock.patch("backend.agent2_scene_scripter.get_genai_client", return_value=mock.Mock()),
            mock.patch("backend.agent2_scene_scripter.call_interaction_with_fallback", side_effect=_fake_call_interaction),
        ):
            a2 = run_agent2_scene_scripting(a1, target_scene_count=36, config=cfg)

        # Verify Master Micro-Beat Outline ran first AND Batch 1 prompt did NOT leak Climax or Outro direction!
        self.assertGreaterEqual(len(captured_prompts), 4)  # Master Outline + Batch 1 + Batch 2 + Repair pass!
        self.assertIn("Master Narrative Continuity Architect", captured_prompts[0])
        batch1_prompt = captured_prompts[1]
        self.assertIn("LOCKED MASTER CONTINUITY BEAT SHEET FOR THIS BATCH", batch1_prompt)
        self.assertIn("THIS IS NOT THE FINAL BATCH", batch1_prompt)
        self.assertNotIn("Final Outro CTA", batch1_prompt)
        self.assertNotIn("Climax Misconception Reveal", batch1_prompt)
        # Verify S18's rogue Outro_CTA phase was locked back to scaffold AND repaired!
        s18 = next(s for s in a2.scenes if s.scene_index == 18)
        self.assertNotEqual(s18.beat_phase, "Outro_CTA")
        self.assertNotIn("subscribe", s18.voiceover_text.lower())
        # Verify final script passes the repetition audit 100%!
        final_audit = audit_script_repetition(a2.scenes)
        self.assertTrue(final_audit["ok"], f"Post-repair script still had repetition: {final_audit}")

    def test_produce_video_workflow_uses_master_outline_and_repair_pass(self) -> None:
        wf_path = Path("/Users/shivprakash/.gemini/config/plugins/omni-studio-producer/workflows/produce_video.py")
        if wf_path.exists():
            src = wf_path.read_text(encoding="utf-8")
            self.assertIn("Master Continuity Outliner", src)
            self.assertIn("LOCKED MASTER BEAT SHEET FOR YOUR SLICE ONLY", src)
            self.assertIn("Continuity Repetition Editor", src)


if __name__ == "__main__":
    unittest.main()

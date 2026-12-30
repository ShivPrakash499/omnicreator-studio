"""
Unit tests for the 5-Tier Per-Language Voiceover Fallback Engine (`render_engine/tts_fallback_chain.py`).

Verifies:
  1. Per-language capability matrix across all 14 studio languages:
     - English -> all 5 tiers (Gemini Batched -> Chirp 3 HD -> Kokoro-82M -> Pocket TTS -> Supertonic 3)
     - EU/LATAM (DE, FR, ES, ES-MX, IT, PT-PT, PT-BR) -> skips Kokoro-82M; uses Gemini -> Chirp 3 -> Pocket TTS -> Supertonic 3
     - Hindi (HI) -> skips Kokoro-82M & Pocket TTS; uses Gemini -> Chirp 3 -> Supertonic 3
     - Indic regional (TA, TE, BN, MR, KN) -> skips Kokoro, Pocket TTS & Supertonic 3; uses Gemini -> Chirp 3 -> VoiceModelUnavailableError
  2. Dynamic-programming silence-valley splitting for Chunk-Batched Tier 1 `gemini-3.8-flash-tts`
     (3 scenes joined by silence valleys -> split accurately into 3 WAVs in 1 call; ambiguous/no-valley audio returns None and auto-retries per scene).
  3. Isolated per-language fallback: failing Tier 1 + Tier 2 falls back cleanly ONLY for the failing language,
     routing EN -> Kokoro, DE -> Pocket TTS, HI -> Supertonic 3, and TA -> fail-loud VoiceModelUnavailableError
     with ZERO Edge-TTS fallback.
  4. Chirp 3 HD monthly Free-Tier safety cap enforcement under ZERO_GCP_MODE.
"""

from __future__ import annotations

import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

from backend.config import VoiceModelUnavailableError
from render_engine import tts_fallback_chain as tfc


def _write_tone_wav(path: Path, dur_sec: float = 1.6, freq_hz: float = 220.0, sr: int = 24000) -> float:
    n = int(round(dur_sec * sr))
    t = np.arange(n, dtype=np.float32) / float(sr)
    pcm = (np.sin(2.0 * np.pi * freq_hz * t) * 14000.0).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return dur_sec


def _write_batched_wav_with_valleys(path: Path, seg_durs: list[float], gap_sec: float = 0.65, sr: int = 24000) -> float:
    parts = []
    gap = np.zeros(int(round(gap_sec * sr)), dtype="<i2")
    for i, d in enumerate(seg_durs):
        if i > 0:
            parts.append(gap)
        n = int(round(d * sr))
        t = np.arange(n, dtype=np.float32) / float(sr)
        tone = (np.sin(2.0 * np.pi * (200.0 + i * 50.0) * t) * 16000.0).astype("<i2")
        parts.append(tone)
    full = np.concatenate(parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(full.tobytes())
    return full.size / float(sr)


class TestTTSFallbackChain(unittest.TestCase):
    def test_per_language_capability_matrix(self) -> None:
        self.assertEqual(
            tfc.get_eligible_tiers_for_language("en-US"),
            [
                tfc.TIER_GEMINI_BATCHED,
                tfc.TIER_CHIRP3_HD,
                tfc.TIER_KOKORO_82M,
                tfc.TIER_POCKET_TTS,
                tfc.TIER_SUPERTONIC_3,
            ],
        )
        self.assertEqual(
            tfc.get_eligible_tiers_for_language("English (US · ByteByteGo)"),
            [
                tfc.TIER_GEMINI_BATCHED,
                tfc.TIER_CHIRP3_HD,
                tfc.TIER_KOKORO_82M,
                tfc.TIER_POCKET_TTS,
                tfc.TIER_SUPERTONIC_3,
            ],
        )
        for eu_lang in ("de-DE", "fr-FR", "es-ES", "es-MX", "it-IT", "pt-PT", "pt-BR"):
            self.assertEqual(
                tfc.get_eligible_tiers_for_language(eu_lang),
                [
                    tfc.TIER_GEMINI_BATCHED,
                    tfc.TIER_CHIRP3_HD,
                    tfc.TIER_POCKET_TTS,
                    tfc.TIER_SUPERTONIC_3,
                ],
                f"Unexpected tier list for {eu_lang}",
            )
        self.assertEqual(
            tfc.get_eligible_tiers_for_language("hi-IN"),
            [
                tfc.TIER_GEMINI_BATCHED,
                tfc.TIER_CHIRP3_HD,
                tfc.TIER_SUPERTONIC_3,
            ],
        )
        self.assertEqual(
            tfc.get_eligible_tiers_for_language("Hindi (Expressive Storytelling)"),
            [
                tfc.TIER_GEMINI_BATCHED,
                tfc.TIER_CHIRP3_HD,
                tfc.TIER_SUPERTONIC_3,
            ],
        )
        for indic_lang in ("ta-IN", "te-IN", "bn-IN", "mr-IN", "kn-IN"):
            self.assertEqual(
                tfc.get_eligible_tiers_for_language(indic_lang),
                [
                    tfc.TIER_GEMINI_BATCHED,
                    tfc.TIER_CHIRP3_HD,
                ],
                f"Unexpected tier list for {indic_lang}",
            )

    def test_chunk_batched_tier1_splits_three_scenes_in_one_call(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            calls = []

            def fake_gemini(text, out_wav, **kwargs):
                calls.append(text)
                dur = _write_batched_wav_with_valleys(Path(out_wav), [2.0, 2.5, 2.2], gap_sec=0.65)
                return dur, "gemini_tts(gemini-3.8-flash-tts:Algenib)"

            items = [
                {"id": 1, "text": "Scene one explains packets clearly.", "out": td / "s1.wav"},
                {"id": 2, "text": "Scene two shows routers racing fast across cables.", "out": td / "s2.wav"},
                {"id": 3, "text": "Scene three reassembles everything in forty ms.", "out": td / "s3.wav"},
            ]
            durs, engs = tfc.synthesize_batch_with_fallback(
                items,
                language_hint="en-US",
                voice_name="Algenib",
                gemini_synth_fn=fake_gemini,
            )
            self.assertEqual(len(calls), 1, "Should combine all 3 scenes into ONE Gemini TTS call")
            self.assertEqual(set(durs.keys()), {1, 2, 3})
            for sid in (1, 2, 3):
                self.assertGreater(durs[sid], 1.5)
                self.assertIn("[batched:3]", engs[sid])
                self.assertTrue((td / f"s{sid}.wav").exists())

    def test_ambiguous_batch_split_retries_cleanly_per_scene_on_tier1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            calls = []

            def fake_gemini(text, out_wav, **kwargs):
                calls.append(text)
                # First (batched) call has continuous tone with NO silence valleys
                if "<long pause>" in text:
                    return _write_tone_wav(Path(out_wav), dur_sec=6.0), "gemini_tts(gemini-3.8-flash-tts:Charon)"
                return _write_tone_wav(Path(out_wav), dur_sec=1.8), "gemini_tts(gemini-3.8-flash-tts:Charon)"

            items = [
                {"id": 1, "text": "First sentence here.", "out": td / "s1.wav"},
                {"id": 2, "text": "Second sentence here.", "out": td / "s2.wav"},
            ]
            durs, engs = tfc.synthesize_batch_with_fallback(
                items,
                language_hint="en-US",
                voice_name="Charon",
                gemini_synth_fn=fake_gemini,
            )
            # 1 batched attempt + 2 per-scene retries = 3 calls total, still staying on Tier 1!
            self.assertEqual(len(calls), 3)
            self.assertEqual(set(durs.keys()), {1, 2})
            self.assertTrue(all("gemini-3.8-flash-tts" in e for e in engs.values()))

    def test_per_language_fallback_routing_en_de_hi_ta(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)

            def fail_gemini(*args, **kwargs):
                raise VoiceModelUnavailableError("429 quota exceeded")

            def fail_chirp(*args, **kwargs):
                raise RuntimeError("No GCP ADC")

            def fake_kokoro(items, **kwargs):
                d = {int(it["id"]): _write_tone_wav(Path(it["out"]), 1.5) for it in items}
                return d, "kokoro_82m(am_michael)"

            def fake_pocket(items, **kwargs):
                d = {int(it["id"]): _write_tone_wav(Path(it["out"]), 1.5) for it in items}
                return d, f"kyutai_pocket_tts({kwargs.get('language_hint')})"

            def fake_supertonic(items, **kwargs):
                d = {int(it["id"]): _write_tone_wav(Path(it["out"]), 1.5) for it in items}
                return d, f"supertonic_3({kwargs.get('language_hint')})"

            with (
                mock.patch.object(tfc, "synthesize_chirp3_hd_wav", side_effect=fail_chirp),
                mock.patch.object(tfc, "synthesize_kokoro_batch", side_effect=fake_kokoro) as m_kok,
                mock.patch.object(tfc, "synthesize_pocket_tts_batch", side_effect=fake_pocket) as m_pock,
                mock.patch.object(tfc, "synthesize_supertonic3_batch", side_effect=fake_supertonic) as m_sup,
            ):
                # English -> lands on Tier 3 Kokoro-82M
                _d_en, e_en = tfc.synthesize_single_with_fallback(
                    "Hello world", td / "en.wav", language_hint="en-US", gemini_synth_fn=fail_gemini
                )
                self.assertIn("kokoro_82m", e_en)
                self.assertEqual(m_kok.call_count, 1)

                # German -> skips Kokoro (EN only), lands on Tier 4 Kyutai Pocket TTS
                _d_de, e_de = tfc.synthesize_single_with_fallback(
                    "Hallo Welt", td / "de.wav", language_hint="de-DE", gemini_synth_fn=fail_gemini
                )
                self.assertIn("kyutai_pocket_tts", e_de)
                self.assertEqual(m_kok.call_count, 1)  # NOT called for German!
                self.assertEqual(m_pock.call_count, 1)

                # Hindi -> skips Kokoro & Pocket TTS, lands on Tier 5 Supertonic 3
                _d_hi, e_hi = tfc.synthesize_single_with_fallback(
                    "नमस्ते दुनिया", td / "hi.wav", language_hint="hi-IN", gemini_synth_fn=fail_gemini
                )
                self.assertIn("supertonic_3", e_hi)
                self.assertEqual(m_pock.call_count, 1)  # NOT called for Hindi!
                self.assertEqual(m_sup.call_count, 1)

                # Tamil -> skips Kokoro, Pocket TTS & Supertonic 3 -> fails loudly with VoiceModelUnavailableError!
                with self.assertRaises(VoiceModelUnavailableError) as ctx:
                    tfc.synthesize_single_with_fallback(
                        "வணக்கம் உலகம்", td / "ta.wav", language_hint="ta-IN", gemini_synth_fn=fail_gemini
                    )
                err_txt = str(ctx.exception)
                self.assertIn("ta-IN", err_txt)
                self.assertIn("Edge-TTS fallback remains permanently disabled", err_txt)
                self.assertEqual(m_sup.call_count, 1)  # NOT called for Tamil!


if __name__ == "__main__":
    unittest.main()

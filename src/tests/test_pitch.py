"""Signal-level tests using isolated synthetic tones and no audio assets."""

import unittest

import numpy as np

from melodytranscriber.pitch import detect_notes


SR = 22050


def tone(frequency, seconds=0.5):
    t = np.arange(round(seconds * SR)) / SR
    envelope = np.clip(np.minimum(t, seconds - t) / 0.012, 0, 1)
    return envelope * np.sin(2 * np.pi * frequency * t)


class PitchTests(unittest.TestCase):
    def test_silence_and_noise(self):
        noise = np.random.default_rng(10).normal(0, 0.1, SR)
        for audio in (np.zeros(SR), noise):
            notes, diag = detect_notes(audio, SR)
            self.assertEqual(notes, [])
            self.assertEqual(set(diag), {"time", "f0", "prob", "rms", "onset"})
            self.assertTrue(all(v.shape == diag["time"].shape for v in diag.values()))

    def test_noisy_tone_and_rests(self):
        noise = np.random.default_rng(42).normal(0, 0.12, 2 * SR)
        pad = np.zeros(SR // 2)
        for frequency, pitch in [(65.406, 36), (110, 45), (440, 69), (1760, 93)]:
            with self.subTest(frequency=frequency):
                audio = np.r_[pad, tone(frequency, 1), pad] + noise
                notes, _ = detect_notes(audio, SR)
                self.assertEqual([n.pitch for n in notes], [pitch])
                self.assertAlmostEqual(notes[0].start_time, 0.5, delta=0.03)
                self.assertAlmostEqual(notes[0].end_time, 1.5, delta=0.03)

    def test_reattacks(self):
        notes, _ = detect_notes(np.tile(tone(440), 3), SR)
        self.assertEqual([n.pitch for n in notes], [69, 69, 69])
        for i, note in enumerate(notes):
            self.assertAlmostEqual(note.start_time, i * 0.5, delta=0.015)
            self.assertAlmostEqual(note.end_time, (i + 1) * 0.5, delta=0.015)

    def test_vibrato_and_portamento(self):
        t = np.arange(SR) / SR
        vibrato = 0.55 * np.sin(2 * np.pi * 6 * t)
        glide = 12 * np.clip((t - 0.46) / 0.08, 0, 1)
        for bend, pitches in [(vibrato, [69]), (glide, [69, 81])]:
            phase = np.cumsum(440 * 2 ** (bend / 12)) * (2 * np.pi / SR)
            notes, _ = detect_notes(np.sin(phase), SR)
            self.assertEqual([n.pitch for n in notes], pitches)

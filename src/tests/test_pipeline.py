"""End-to-end synthetic calibration tests (no downloaded recordings)."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
import wave
import xml.etree.ElementTree as ET

import numpy as np

from melodytranscriber.audio_io import load_audio
from melodytranscriber.models import NoteEvent
from melodytranscriber.pitch import detect_notes
from melodytranscriber.rhythm import transcribe_rhythm
from transcribe import run, arguments


def calibration(path):
    # Irregular test intervals, held notes and repeated attacks at 100 quarter/min.
    pitches = [60, 67, 64, 62, 69, 65, 71, 60, 62, 67, 65, 65, 64, 69, 72, 60]
    durations = [4, 2, 2, 4, 4, 6, 2, 4, 2, 2, 4, 4, 4, 4, 8, 8]
    rate = 44100
    audio = [np.zeros(round(.28 * rate))]
    cursor = 0
    for p, d in zip(pitches, durations):
        t = np.arange(round(d * .15 * rate)) / rate
        envelope = np.clip(np.minimum(t / .006, (t[-1] - t) / .014), 0., 1.)
        phase = 2*np.pi * 440 * 2**((p-69)/12) * t
        audio.append(envelope * (.62 if cursor % 16 == 0 else .32)
                     * (np.sin(phase) + .25*np.sin(2*phase)))
        cursor += d
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "NONE"))
        wav.writeframes((np.concatenate(audio) * 32000).astype("<i2").tobytes())
    return pitches, durations


class PipelineTests(unittest.TestCase):
    def test_wav(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "测试 100.wav"
            expected, lengths = calibration(source)
            result = run(arguments([str(source), "--debug", "-o", td]))
            notes = [n for n in result["notes"] if n["pitch"] is not None]
            self.assertEqual([n["pitch"] for n in notes], expected)
            self.assertEqual([n["duration_ticks"] for n in notes], lengths)
            self.assertAlmostEqual(result["bpm"], 100, delta=.3)
            self.assertEqual(result["meter"], "4/4")
            for suffix in [".musicxml", ".svg", "_jianpu.svg", "_debug.svg"]:
                ET.parse(root / (source.stem + suffix))
            self.assertEqual((root / (source.stem + ".mid")).read_bytes()[:4], b"MThd")

    @unittest.skipUnless(os.name == "nt", "Windows media encoder")
    def test_mp4_video(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "signal.wav"
            video = Path(td) / "测试 video.mp4"
            expected, lengths = calibration(source)
            video.touch()
            script = Path(__file__).with_name("make_video.ps1")
            subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive",
                            "-ExecutionPolicy", "RemoteSigned", "-File", str(script),
                            str(source), str(video)], check=True, timeout=90)
            y, sr = load_audio(video)
            notes, _ = detect_notes(y, sr)
            self.assertEqual([n.pitch for n in notes], expected)
            score, _ = transcribe_rhythm(notes, "C")
            self.assertEqual([n.duration_ticks for n in score.notes if n.pitch], lengths)
            self.assertAlmostEqual(score.bpm, 100, delta=.3)

    def test_inferred_meter(self):
        for meter in (2, 3, 4):
            for bpm in (72, 96, 120, 150):
                notes = [NoteEvent(60, i*60/bpm, (i+.96)*60/bpm, 1,
                                   112 if i % meter == 0 else 80) for i in range(16)]
                score, _ = transcribe_rhythm(notes, "C")
                self.assertEqual(score.meter, f"{meter}/4")
                self.assertAlmostEqual(score.bpm, bpm, delta=.1)

    def test_pickup_and_rests(self):
        notes = [NoteEvent(61, .25, .5, 1, 80), NoteEvent(70, 1., 3.25, 1, 80)]
        score, timing = transcribe_rhythm(notes, "Db", bpm=120, meter="4/4", downbeat=.5)
        self.assertEqual(score.pickup_ticks, 2)
        self.assertEqual([n.duration_ticks for n in score.notes], [2, 4, 18, 10])
        self.assertEqual([n.pitch for n in score.notes], [61, None, 70, None])
        self.assertEqual(timing.downbeat, .5)

    def test_inferred_pickup(self):
        notes = [NoteEvent(60, .1, .35, 1, 65)]
        notes.extend(NoteEvent(60, .35+i*.5, .82+i*.5, 1, 110 if i%3 == 0 else 70)
                     for i in range(12))
        score, timing = transcribe_rhythm(notes, "C", bpm=120)
        self.assertEqual((score.meter, score.pickup_ticks), ("3/4", 2))
        self.assertAlmostEqual(timing.downbeat, .35)

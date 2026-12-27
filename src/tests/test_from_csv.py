"""CSV correction and unquantized listening checks."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave
from xml.etree import ElementTree as ET

import numpy as np

from from_csv import audition, load_notes, main


class CsvReviewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.csv = self.root / "edited.csv"
        self.csv.write_text(
            "midi_pitch,start_s,end_s,corrected_pitch\n"
            "57,0.10,0.60,69\n"
            "81,0.73,1.23,\n", encoding="utf-8-sig")

    def test_preview_keeps_corrected_pitch_and_absolute_time(self):
        notes = load_notes(self.csv)
        path = self.root / "preview.wav"
        audition(notes, path)
        with wave.open(str(path)) as wav:
            sr = wav.getframerate()
            y = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        self.assertEqual(len(y), round(1.23 * sr))
        self.assertFalse(y[:round(.10 * sr)].any())
        self.assertFalse(y[round(.60 * sr):round(.73 * sr)].any())
        for start, expected in ((.10, 440), (.73, 880)):
            i = round(start * sr)
            peak = np.abs(np.fft.rfft(y[i:i + sr//2])).argmax()
            self.assertEqual(2 * peak, expected)
        audition(notes, path, trim_leading=True)
        with wave.open(str(path)) as wav:
            self.assertEqual(wav.getnframes(), round(1.13 * sr))

    @patch("melodytranscriber.score.shutil.which", return_value=None)
    def test_cli_and_midi(self, _):
        before = self.csv.read_bytes()
        args = [str(self.csv), "-o", str(self.root), "--bpm", "120",
                "--meter", "2/4", "--key", "C", "--downbeat", "0.10"]
        self.assertEqual(main(args), 0)
        self.assertEqual(before, self.csv.read_bytes())
        xml = ET.parse(self.root / "edited_review.musicxml")
        # The last note crosses a 2/4 barline. Its tied continuation is not an attack.
        self.assertEqual(len(xml.findall(".//tie[@type='stop']")), 1)
        attacks = [n.findtext("pitch/octave") for n in xml.findall(".//note")
                   if n.find("pitch") is not None and n.find("tie[@type='stop']") is None]
        self.assertEqual(attacks, ["4", "5"])
        midi = (self.root / "edited_review.mid").read_bytes()
        for pitch in (69, 81):
            self.assertIn(bytes([0x90, pitch, 80]), midi)
        for kind in [".svg", "_jianpu.svg"]:
            ET.parse(self.root / ("edited_review" + kind))

    def test_direct_edit(self):
        self.csv.write_text("midi_pitch,start_s,end_s\n64,0,0.5\n", encoding="utf-8")
        self.assertEqual(load_notes(self.csv)[0].pitch, 64)

    def test_invalid_csv(self):
        for row in ["60,0,.5,128", "60,0,.5,61.5", "60,.5,.2,", "60,nan,1,"]:
            self.csv.write_text("midi_pitch,start_s,end_s,corrected_pitch\n" + row)
            with self.assertRaisesRegex(ValueError, "line 2"):
                load_notes(self.csv)
        self.csv.write_text("time_s,f0_hz,periodicity,rms,onset\n")
        with self.assertRaisesRegex(ValueError, "note CSV"):
            load_notes(self.csv)

"""Score export invariants on isolated notes, scales and rhythm exercises."""

from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from melodytranscriber.models import NoteEvent, Score, ScoreNote
from melodytranscriber.score import estimate_key, export_score, make_bars


class ScoreTests(unittest.TestCase):
    def test_key(self):
        notes = [NoteEvent(p, i, i + 1, 1., 80)
                 for i, p in enumerate((60, 62, 64, 65, 67, 69, 71, 72))]
        self.assertEqual(estimate_key(notes), 'C')
        self.assertEqual(estimate_key([]), 'C')

    def test_compound_meter(self):
        score = Score([ScoreNote(63, 0, 6), ScoreNote(None, 6, 6)], 90, '6/8', 'Cm')
        bar, = make_bars(score)
        self.assertEqual([s.ticks for s in bar], [6, 6])
        self.assertEqual((bar[0].step, bar[0].alter, bar[0].accidental), ("E", -1, None))

    def test_beam_groups(self):
        notes = [ScoreNote(60, i * 2, 2) for i in range(6)]
        simple, = make_bars(Score(notes, 90, '3/4', 'C'))
        compound, = make_bars(Score(notes, 90, '6/8', 'C'))
        self.assertEqual([s.beams[0] for s in simple], ['begin', 'end'] * 3)
        self.assertEqual([s.beams[0] for s in compound], ['begin', 'continue', 'end'] * 2)

    @patch("melodytranscriber.score.shutil.which", return_value=None)
    def test_pickup_ties_rests_and_escaping(self, _):
        score = Score([ScoreNote(65, 0, 20), ScoreNote(None, 20, 4),
                       ScoreNote(66, 24, 4)], 110, '3/4', 'G', pickup_ticks=4)
        with TemporaryDirectory() as tmp:
            xml, midi, staff, numbered = export_score(score, Path(tmp), "A & B")
            root = ET.parse(xml).getroot()
            self.assertEqual(root.findtext("work/work-title"), "A & B")
            measures = root.findall("./part/measure")
            self.assertEqual(measures[0].get("implicit"), "yes")
            self.assertEqual([sum(int(d.text) for d in m.findall("note/duration"))
                              for m in measures], [4, 12, 12])
            self.assertEqual([t.get("type") for t in root.findall(".//tie")],
                             ["start", "stop", "start", "stop"])
            self.assertEqual(root.findtext(".//accidental"), "natural")
            self.assertEqual(len(root.findall(".//rest")), 1)
            for path in (staff, numbered):
                self.assertTrue(ET.parse(path).getroot().tag.endswith("svg"))
            data = midi.read_bytes()
            self.assertEqual(data[:4], b"MThd")
            self.assertEqual(struct.unpack(">I", data[18:22])[0], len(data) - 22)
            self.assertEqual(data.count(bytes((0x90, 65))), 1)
            self.assertTrue(data.endswith(b"\xff\x2f\x00"))


if __name__ == "__main__":
    unittest.main()

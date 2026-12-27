"""Audition corrected CSV notes and export a quantized MIDI and sheet music."""
import argparse
import csv
import math
from pathlib import Path
import sys
import wave

import numpy as np

from melodytranscriber.models import BAR_TICKS, NoteEvent
from melodytranscriber.rhythm import transcribe_rhythm
from melodytranscriber.score import MAJOR, MINOR, estimate_key, export_score


def _integer(value, name, low, high):
    num = float(value)
    if not num.is_integer() or not low <= num <= high:
        raise ValueError(f"{name} must be an integer in {low}..{high}")
    return int(num)


def load_notes(path: Path) -> list[NoteEvent]:
    """Parse transcribe.py's event CSV, including optional manual overrides."""
    notes = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, skipinitialspace=True)
        names = [s.strip() for s in reader.fieldnames or []]
        if not {"midi_pitch", "start_s", "end_s"}.issubset(names):
            raise ValueError("Expected midi_pitch,start_s,end_s. Use the note CSV, not *_frames.csv.")
        if len(set(names)) != len(names):
            raise ValueError("Duplicate CSV column names")
        reader.fieldnames = names
        for row in reader:
            try:
                if None in row:
                    raise ValueError("more fields than header columns")
                fields = {k: (v or "").strip() for k, v in row.items()}
                if not any(fields.values()):
                    continue
                pitch = fields.get("corrected_pitch") or fields["midi_pitch"]
                pitch = _integer(pitch, "pitch", 0, 127)
                start, end = float(fields["start_s"]), float(fields["end_s"])
                if not 0 <= start < end < math.inf:
                    raise ValueError("expected 0 <= start_s < end_s")
                if notes and start < notes[-1].end_time:
                    raise ValueError("notes must be ordered and non-overlapping")
                prob = float(fields.get("periodicity") or 1)
                if not 0 <= prob <= 1:
                    raise ValueError("periodicity must be in 0..1")
                velocity = _integer(fields.get("velocity") or 80, "velocity", 1, 127)
                notes.append(NoteEvent(pitch, start, end, prob, velocity))
            except ValueError as exc:
                raise ValueError(f"{path.name}, CSV line {reader.line_num}: {exc}") from exc
    if not notes:
        raise ValueError("No notes in CSV")
    return notes


def audition(notes: list[NoteEvent], path: Path, trim_leading=False):
    """Render the original timeline without tempo estimation or note merging."""
    rate = 44100
    origin = notes[0].start_time if trim_leading else 0.
    if (notes[-1].end_time - origin) * rate * 2 > 2**32 - 44:
        raise ValueError("Audio exceeds the WAV size limit. Check the CSV time units.")
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "NONE"))
        for note in notes:
            start = round((note.start_time - origin) * rate)
            end = round((note.end_time - origin) * rate)
            while wav.tell() < start:
                wav.writeframesraw(b"\0\0" * min(rate, start - wav.tell()))
            hz = 440 * 2**((note.pitch - 69) / 12)
            length = end - start
            # Brief fades keep individual attacks audible without clicks.
            fade = max(1, min(.008 * rate, length / 4))
            for offset in range(0, length, rate):
                i = np.arange(offset, min(offset + rate, length))
                envelope = np.minimum(1, np.minimum(i, length - 1 - i) / fade)
                signal = np.sin(2 * np.pi * hz * i / rate) * envelope
                wav.writeframesraw((signal * 18000).astype("<i2").tobytes())


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path, help="event CSV, optionally with corrected_pitch")
    p.add_argument("-o", "--output", type=Path, default=Path("output/review"))
    p.add_argument("--bpm", type=float, help="quarter notes per minute")
    p.add_argument("--meter", choices=BAR_TICKS)
    p.add_argument("--key", choices=MAJOR + MINOR)
    p.add_argument("--downbeat", type=float, help="known barline in original file seconds")
    p.add_argument("--trim-leading", action="store_true", help="start WAV at the first note")
    a = p.parse_args(argv)
    if a.bpm is not None and not 20 <= a.bpm <= 400:
        p.error("expected 20 <= bpm <= 400")
    if a.downbeat is not None and not 0 <= a.downbeat < math.inf:
        p.error("expected a nonnegative finite --downbeat")
    try:
        notes = load_notes(a.input)
        stem = a.input.stem + "_review"
        a.output.mkdir(parents=True, exist_ok=True)
        preview = a.output / (stem + ".wav")
        audition(notes, preview, a.trim_leading)
        print(f"{len(notes)} CSV notes | WAV offset: "
              f"{notes[0].start_time if a.trim_leading else 0:g}s | {preview}")
        score, timing = transcribe_rhythm(notes, a.key or estimate_key(notes),
                                          a.bpm, a.meter, a.downbeat)
        paths = export_score(score, a.output, stem)
        count = sum(n.pitch is not None for n in score.notes)
        print(f"{count} quantized notes | {score.bpm:g} BPM | {score.meter} | {score.key}")
        if not any(f.suffix == ".pdf" for f in paths):
            timing.warnings.append("PDF unavailable. Open SVG or MusicXML, or install Inkscape.")
        for warning in timing.warnings:
            print("Warning:", warning, file=sys.stderr)
        for path in paths:
            print(path)
    except (ValueError, OSError, csv.Error, wave.Error) as exc:
        print("Error:", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""MelodyTranscriber CLI. Run python src/transcribe.py --help."""
import argparse
import csv
from dataclasses import asdict
import json
import math
from pathlib import Path
import sys

from melodytranscriber.models import BAR_TICKS
from melodytranscriber.score import MAJOR, MINOR, estimate_key, export_score


def number(s):
    value = float(s)
    if not math.isfinite(value):
        raise argparse.ArgumentTypeError("expected a finite number")
    return value


def arguments(argv=None):
    p = argparse.ArgumentParser(description="Transcribe a steady, single melody into sheet music.")
    p.add_argument("input", type=Path, help="local audio/video file (WAV, MP4, ...)")
    p.add_argument("-o", "--output", type=Path, default=Path("output"), help="output directory")
    p.add_argument("--mode", choices=["mono"], default="mono")
    p.add_argument("--bpm", type=number, help="quarter notes/minute, including in 6/8")
    p.add_argument("--meter", choices=BAR_TICKS, help="force time signature (6/8 requires override)")
    p.add_argument("--key", choices=MAJOR + MINOR, help="force major/minor key, e.g. Bb or F#m")
    p.add_argument("--downbeat", type=number, help="known barline in seconds from file start")
    p.add_argument("--start", type=number, default=0., help="begin at second N")
    p.add_argument("--end", type=number, help="stop at second N")
    p.add_argument("--fmin", type=number, default=65., help="lowest pitch in Hz (default 65)")
    p.add_argument("--fmax", type=number, default=1800., help="highest pitch in Hz (default 1800)")
    p.add_argument("--debug", action="store_true", help="also save pitch/beat trace and frame CSV")
    a = p.parse_args(argv)
    if a.start < 0 or (a.end is not None and a.end <= a.start):
        p.error("expected 0 <= start < end")
    if a.bpm is not None and not 20 <= a.bpm <= 400:
        p.error("expected 20 <= bpm <= 400")
    if a.downbeat is not None and a.downbeat < 0:
        p.error("--downbeat cannot be negative")
    if not 20 <= a.fmin < a.fmax <= 8000:
        p.error("expected 20 <= fmin < fmax <= 8000 Hz")
    return a


def run(a):
    from melodytranscriber.audio_io import load_audio
    from melodytranscriber.pitch import detect_notes
    from melodytranscriber.rhythm import transcribe_rhythm

    y, sr = load_audio(a.input, a.start, a.end)
    if a.downbeat is not None and not a.start <= a.downbeat <= a.start + len(y)/sr:
        raise ValueError("--downbeat must lie inside the selected audio")
    notes, features = detect_notes(y, sr, a.fmin, min(a.fmax, sr / 2))
    reference = None if a.downbeat is None else a.downbeat - a.start
    score, timing = transcribe_rhythm(notes, a.key or estimate_key(notes), a.bpm,
                                     a.meter, reference)
    stem, out = a.input.stem, a.output
    files = export_score(score, out, stem)
    if not any(f.suffix == ".pdf" for f in files):
        timing.warnings.append("PDF unavailable. Open SVG or MusicXML, or install Inkscape.")
    raw, summary = out / f"{stem}.csv", out / f"{stem}.json"
    with raw.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["midi_pitch", "start_s", "end_s", "duration_s", "periodicity", "velocity"])
        for n in notes:
            writer.writerow([n.pitch, round(n.start_time + a.start, 6),
                             round(n.end_time + a.start, 6), round(n.end_time-n.start_time, 6),
                             round(n.confidence, 4), n.velocity])
    if a.debug:
        from melodytranscriber.debug import diagnostics
        files.extend(diagnostics(out, stem, features, notes, score, timing, a.start))
    timing.downbeat += a.start
    data = dict(input=str(a.input), sample_rate=sr, start_s=a.start, duration_s=len(y)/sr,
                detected_notes=len(notes), key=score.key, ticks_per_quarter=4,
                **asdict(timing), notes=[asdict(n) for n in score.notes])
    summary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(notes)} notes detected | {score.bpm:g} BPM | {score.meter} | {score.key}"
          f" | grid RMS {timing.rms_error_ms:.1f} ms")
    for message in timing.warnings:
        print("Warning:", message, file=sys.stderr)
    for path in [*files, raw, summary]:
        print(path)
    return data


def main(argv=None):
    args = arguments(argv)
    try:
        run(args)
    except ModuleNotFoundError as exc:
        print(f"Missing {exc.name}. Install src/requirements.txt with this Python.", file=sys.stderr)
        return 1
    except (ValueError, OSError, EOFError) as exc:
        print("Error:", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

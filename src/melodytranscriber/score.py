"""Key estimation, notation spelling, MusicXML 4.0 and standard MIDI output."""

from dataclasses import dataclass
from itertools import groupby
from math import sqrt
from pathlib import Path
import shutil
import struct
import subprocess
import warnings
import xml.etree.ElementTree as ET

from .models import NoteEvent, Score, TICKS_PER_QUARTER as TPQ


# Circle of fifths in MusicXML order, from seven flats to seven sharps.
MAJOR = "Cb Gb Db Ab Eb Bb F C G D A E B F# C#".split()
MINOR = "Abm Ebm Bbm Fm Cm Gm Dm Am Em Bm F#m C#m G#m D#m A#m".split()
LETTERS = "CDEFGAB"
NATURAL = (0, 2, 4, 5, 7, 9, 11)
VALUES = {16: "whole", 12: "half", 8: "half", 6: "quarter", 4: "quarter",
          3: "eighth", 2: "eighth", 1: "16th"}
DOTTED = (3, 6, 12)


def estimate_key(notes: list[NoteEvent]) -> str:
    """Correlate duration-weighted chroma with Krumhansl-Kessler profiles."""
    if not notes:
        return "C"
    chroma = [0.] * 12
    for n in notes:
        chroma[n.pitch % 12] += max(0, n.end_time - n.start_time)
    # Cadences supply a small amount of extra evidence in short melodies.
    chroma[notes[-1].pitch % 12] += 0.06 * sum(chroma)
    profiles = (
        (MAJOR, [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]),
        (MINOR, [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]),
    )
    candidates = []
    for names, profile in profiles:
        centered = [p - sum(profile) / 12 for p in profile]
        norm = sqrt(sum(p * p for p in centered))
        for i, key in enumerate(names):
            tonic = (7 * (i - 7) + (9 if names is MINOR else 0)) % 12
            value = sum(x * centered[(j - tonic) % 12] for j, x in enumerate(chroma))
            candidates.append((round(value / norm, 9), -abs(i - 7), key))
    return max(candidates)[2]


def fifths(key: str) -> int:
    keys = MINOR if key.endswith("m") else MAJOR
    if key in keys:
        return keys.index(key) - 7
    # Accept enharmonic input such as G# major and use a conventional signature.
    tonic = NATURAL[LETTERS.index(key[0])] + key.count("#") - key.count("b")
    relative = (tonic + (3 if keys is MINOR else 0)) % 12
    return min((n for n in range(-7, 8) if 7 * n % 12 == relative), key=abs)


def signature(f: int) -> dict[str, int]:
    return {step: (1 if f > 0 else -1) for step in ("FCGDAEB" if f > 0 else "BEADGCF")[:abs(f)]}


@dataclass
class Symbol:
    """One printable fragment, already split on barlines and tied if needed."""
    pitch: int | None
    ticks: int
    offset: int
    tied_in: bool
    tied_out: bool
    step: str = ""
    octave: int = 0
    alter: int = 0
    accidental: int | None = None
    beams: tuple[str, ...] = ()


def _beam(bar, beat):
    """Join adjacent short notes within a beat; split groups on rests."""
    def group(s):
        if s.ticks < 4 and s.pitch is not None:
            return s.offset // beat
        return None

    for index, items in groupby(bar, group):
        symbols = list(items)
        if index is None or len(symbols) < 2:
            continue
        for i, s in enumerate(symbols):
            first = i == 0
            last = i == len(symbols) - 1
            s.beams = ("begin" if first else "end" if last else "continue",)
            if s.ticks == 1:
                left = not first and symbols[i - 1].ticks == 1
                right = not last and symbols[i + 1].ticks == 1
                if left or right:
                    short = "continue" if left and right else "begin" if right else "end"
                else:
                    short = "forward hook" if first else "backward hook"
                s.beams += (short,)


def _spell(s: Symbol, f: int, state: dict) -> None:
    if s.pitch is None:
        return
    sig = signature(f)
    options = []
    for i, semitone in enumerate(NATURAL):
        alter = (s.pitch - semitone + 6) % 12 - 6
        if abs(alter) > 1:
            continue
        step = LETTERS[i]
        # Prefer in-key spelling, then naturals and alterations matching the key.
        cost = (alter != sig.get(step, 0), abs(alter), alter < 0 if f >= 0 else alter > 0)
        options.append((cost, step, alter, (s.pitch - semitone - alter) // 12 - 1))
    _, s.step, s.alter, s.octave = min(options)
    pos = (s.step, s.octave)
    if not s.tied_in and state.get(pos, sig.get(s.step, 0)) != s.alter:
        s.accidental = s.alter
        state[pos] = s.alter


def make_bars(score: Score) -> list[list[Symbol]]:
    beats, unit = map(int, score.meter.split("/"))
    length = beats * TPQ * 4 // unit
    beat = 6 if score.meter == "6/8" else TPQ
    offset = length - (score.pickup_ticks or length)
    f = fifths(score.key)
    bars, bar, state = [], [], {}
    for n in score.notes:
        remain = n.duration_ticks
        while remain:
            limit = min(remain, length - offset)
            if offset % beat and limit > beat - offset % beat:
                limit = beat - offset % beat
            ticks = next(t for t in VALUES if t <= limit)
            s = Symbol(n.pitch, ticks, offset,
                       n.pitch is not None and remain < n.duration_ticks,
                       n.pitch is not None and remain > ticks)
            _spell(s, f, state)
            bar.append(s)
            remain -= ticks
            offset += ticks
            if offset == length:
                bars.append(bar)
                bar, state, offset = [], {}, 0
    if bar:
        bars.append(bar)
    for bar in bars:
        _beam(bar, beat)
    return bars


def _xml(score: Score, bars, title: str, bass: bool, path: Path):
    def tag(parent, name, value=None, **attrs):
        child = ET.SubElement(parent, name, attrs)
        if value is not None:
            child.text = str(value)
        return child

    root = ET.Element("score-partwise", version="4.0")
    tag(tag(root, "work"), "work-title", title)
    tag(tag(tag(root, "part-list"), "score-part", id="P1"), "part-name", "Melody")
    part = tag(root, "part", id="P1")
    f = fifths(score.key)
    for i, bar in enumerate(bars):
        measure = tag(part, "measure", number=str(i + int(not score.pickup_ticks)))
        if i == 0:
            if score.pickup_ticks:
                measure.set("implicit", "yes")
            attr = tag(measure, "attributes")
            tag(attr, "divisions", TPQ)
            key = tag(attr, "key")
            tag(key, "fifths", f)
            tag(key, "mode", "minor" if score.key.endswith("m") else "major")
            time = tag(attr, "time")
            numerator, denominator = score.meter.split("/")
            tag(time, "beats", numerator)
            tag(time, "beat-type", denominator)
            clef = tag(attr, "clef")
            tag(clef, "sign", "F" if bass else "G")
            tag(clef, "line", 4 if bass else 2)
            direction = tag(measure, "direction", placement="above")
            metro = tag(tag(direction, "direction-type"), "metronome")
            tag(metro, "beat-unit", "quarter")
            tag(metro, "per-minute", round(score.bpm, 2))
            tag(direction, "sound", tempo=str(round(score.bpm, 2)))
        for s in bar:
            note = tag(measure, "note")
            if s.pitch is None:
                tag(note, "rest")
            else:
                pitch = tag(note, "pitch")
                tag(pitch, "step", s.step)
                if s.alter:
                    tag(pitch, "alter", s.alter)
                tag(pitch, "octave", s.octave)
            tag(note, "duration", s.ticks)
            ties = [t for t, present in (("stop", s.tied_in), ("start", s.tied_out)) if present]
            for t in ties:
                tag(note, "tie", type=t)
            tag(note, "type", VALUES[s.ticks])
            if s.ticks in DOTTED:
                tag(note, "dot")
            if s.accidental is not None:
                tag(note, "accidental", {-1: "flat", 0: "natural", 1: "sharp"}[s.accidental])
            for number, beam in enumerate(s.beams, 1):
                tag(note, "beam", beam, number=str(number))
            if ties:
                notation = tag(note, "notations")
                for t in ties:
                    tag(notation, "tied", type=t)
        if i == len(bars) - 1:
            tag(tag(measure, "barline", location="right"), "bar-style", "light-heavy")
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def _vlq(value: int) -> bytes:
    parts = [value & 127]
    while value > 127:
        value >>= 7
        parts.append(128 | (value & 127))
    return bytes(reversed(parts))


def _midi(score: Score, path: Path):
    """Format 0 MIDI. Keep a single sustained note through every written tie."""
    ppq = 480
    numerator, denominator = map(int, score.meter.split("/"))
    track = bytearray(b"\0\xff\x51\x03")
    track.extend(round(60_000_000 / score.bpm).to_bytes(3, "big"))
    track.extend(b"\0\xff\x58\x04")
    track.extend([numerator, denominator.bit_length() - 1, 36 if score.meter == "6/8" else 24, 8])
    track.extend(b"\0\xff\x59\x02")
    track.extend([fifths(score.key) & 255, int(score.key.endswith("m"))])
    elapsed = 0
    for n in score.notes:
        duration = n.duration_ticks * ppq // TPQ
        if n.pitch is None:
            elapsed += duration
            continue
        track.extend(_vlq(elapsed) + bytes([0x90, n.pitch, max(1, min(127, n.velocity))]))
        track.extend(_vlq(duration) + bytes([0x80, n.pitch, 0]))
        elapsed = 0
    track.extend(_vlq(elapsed) + b"\xff\x2f\x00")
    path.write_bytes(struct.pack(">4sIHHH4sI", b"MThd", 6, 0, 1, ppq, b"MTrk", len(track)) + track)


def export_score(score: Score, output_dir: Path, stem: str) -> list[Path]:
    from .notation import render

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    bars = make_bars(score)
    pitches = sorted(n.pitch for n in score.notes if n.pitch is not None)
    bass = bool(pitches and pitches[len(pitches) // 2] < 60)
    xml, mid = (output_dir / f"{stem}.{ext}" for ext in ("musicxml", "mid"))
    _xml(score, bars, stem, bass, xml)
    _midi(score, mid)
    outputs = [xml, mid]
    inkscape = shutil.which("inkscape")
    for numbered in (False, True):
        svg = output_dir / (stem + ("_jianpu.svg" if numbered else ".svg"))
        paged_svg = render(score, bars, stem, bass, numbered, svg)
        outputs.append(svg)
        if inkscape:
            pdf = svg.with_suffix(".pdf")
            try:
                subprocess.run([inkscape, "--pipe", "--export-filename=" + str(pdf.resolve())],
                               input=paged_svg, capture_output=True, check=True, timeout=120)
                if pdf.is_file():
                    outputs.append(pdf)
            except (OSError, subprocess.SubprocessError) as exc:
                warnings.warn(f"PDF export failed, SVG retained: {exc}")
    return outputs

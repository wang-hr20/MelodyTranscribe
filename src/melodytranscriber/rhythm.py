"""Constant-tempo beat inference and monophonic sixteenth-note quantization."""
from dataclasses import dataclass

import numpy as np

from .models import BAR_TICKS, NoteEvent, ScoreNote, Score


@dataclass
class Timing:
    bpm: float
    meter: str
    downbeat: float  # seconds in the selected audio
    pickup_ticks: int
    rms_error_ms: float
    warnings: list[str]


def _tempo(times):
    """Fit several local IOI scales, then refine using distant onsets.

    Penalize awkward subdivisions and extreme beat rates. A soft prior resolves
    the unavoidable octave ambiguity of equally spaced unaccented attacks.
    """
    if len(times) < 2:
        return 120.0
    bpm = np.arange(45., 210.01, 0.25)
    step = bpm[:, None] / 15
    cost = 0.042 * np.log2(bpm / 105)**2
    for lag, weight in [(1, 1.), (2, .45), (4, .32), (8, .25), (16, .20)]:
        if lag >= len(times):
            break
        diff = times[lag:] - times[:-lag]
        ticks = step * diff[::max(1, len(diff)//500)]
        rounded = np.rint(ticks)
        error = np.minimum((ticks - rounded)**2, .16)
        penalty = .065 * (rounded % 2 != 0) + .038 * (rounded % 4 != 0)
        if lag == 1:
            penalty += .25 * (rounded < 1) + .018 * (rounded > 4)
        cost += weight * (error + penalty).mean(axis=1)
    best = bpm[cost.argmin()]
    # On a steady take resolve sub-BPM errors before rounding long passages.
    grid = best / 15 * (times - times[0])
    idx = np.rint(grid)
    if len(times) > 2 and np.ptp(idx) and np.percentile(abs(grid - idx), 85) < .38:
        slope = np.polyfit(idx, times, 1)[0]
        if slope > 0 and abs(15 / slope - best) < 1.5:
            best = 15 / slope
    return round(float(best), 2)


def _meter(notes, ticks, meter, fixed_phase):
    """Find a repeating accent pattern. Allow an initial partial measure."""
    strength = np.array([n.velocity for n in notes], float)
    best, choice = 6., (meter or "4/4", 0, False)
    if len(notes) < 5 or np.ptp(strength) < 8:
        return choice
    for name in ([meter] if meter else ["2/4", "3/4", "4/4"]):
        bar = BAR_TICKS[name]
        for phase in ([0] if fixed_phase else range(bar)):
            first = (ticks - phase) % bar == 0
            count = np.unique(ticks[first]).size
            if count < (3 if phase else 2) or (~first).sum() < 2:
                continue
            contrast = strength[first].mean() - strength[~first].mean()
            # Don't favor a rare loud note over a consistent recurring accent.
            expected = 1 + (ticks[-1] - ticks[first][0]) // bar
            quality = contrast * count / expected - (3 if phase else 0)
            if quality > best:
                best, choice = quality, (name, phase, True)
    return choice


def _snap(events, offsets):
    """Choose one onset per tick, resolving collisions by duration and clarity."""
    chosen = {}
    for event, x in zip(events, offsets):
        tick = max(0, round(float(x)))
        quality = event.confidence * (event.end_time - event.start_time)
        if tick not in chosen or chosen[tick][0] < quality:
            chosen[tick] = (quality, event)
    return [(k, item[1]) for k, item in chosen.items()]


def transcribe_rhythm(notes: list[NoteEvent], key: str, bpm=None, meter=None,
                      downbeat=None) -> tuple[Score, Timing]:
    if not notes:
        raise ValueError("No stable notes found. Try a cleaner monophonic recording.")
    times = np.array([n.start_time for n in notes])
    warnings = []
    if bpm is None:
        bpm = _tempo(times)
        if len(times) < 4:
            warnings.append("Too few onsets for reliable tempo. Check --bpm.")
    tick = 15.0 / bpm
    fixed_phase = downbeat is not None
    if downbeat is None:
        # Estimate onset phase robustly; don't interpret lead-in silence as bars.
        residual = (times - times[0]) / tick
        phase = float(np.median(residual - np.rint(residual)))
        downbeat = max(0., float(times[0] + phase * tick))
    positions = (times - downbeat) / tick
    raw = np.rint(positions).astype(int)
    infer_meter = meter is None
    meter, shift, strong = _meter(notes, raw, meter, fixed_phase)
    if infer_meter and not strong:
        warnings.append("Ambiguous accents. Using 4/4; override with --meter.")
    if shift:
        downbeat += shift * tick
        raw -= shift
        positions -= shift
    bar = BAR_TICKS[meter]
    # A supplied reference can be any known barline. Discard full silent bars.
    first = int(raw[0])
    pickup = -first % bar if first < 0 else 0
    origin = first if first < 0 else first // bar * bar
    start = downbeat + origin * tick
    downbeat = start + pickup * tick
    selected = _snap(notes, positions - origin)
    if len(selected) != len(notes):
        warnings.append(f"{len(notes)-len(selected)} onset(s) collided at 1/16 resolution.")
    error = float(np.sqrt(np.mean((positions - raw)**2)) * tick * 1000)
    if error > tick * 210:
        warnings.append("Loose grid fit. Check tempo, timing drift or tuplets.")
    result = []
    cursor = 0
    for i, (at, event) in enumerate(selected):
        if at > cursor:
            result.append(ScoreNote(None, cursor, at - cursor))
        finish = (event.end_time - start) / tick
        end = max(at + 1, round(finish))
        if i + 1 < len(selected):
            following = selected[i + 1][0]
            # Ignore small articulation gaps, preserving intentional rests.
            if following - finish < min(.85, .22 * (following - at)):
                end = following
            end = min(end, following)
        result.append(ScoreNote(event.pitch, at, end-at, event.velocity))
        cursor = end
    padding = (pickup - cursor) % bar
    if padding:
        result.append(ScoreNote(None, cursor, padding))
    return (Score(result, bpm, meter, key, pickup),
            Timing(bpm, meter, downbeat, pickup, error, warnings))

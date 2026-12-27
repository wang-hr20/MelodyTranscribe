"""Offline monophonic transcription with an FFT-based YIN pitch estimator.

The diagnostic 'prob' is a periodicity score (1 - normalized difference),
not a calibrated probability. All diagnostic arrays share the same time axis.
"""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from .models import NoteEvent


def _yin(frames, sr, fmin, fmax):
    """Find the first sufficiently periodic lag and refine it to sub-sample precision."""
    n = frames.shape[1]
    lo = max(2, int(sr / fmax))
    hi = int(np.ceil(sr / fmin))
    # Padding by hi+1 suffices for the portion of the autocorrelation we use.
    size = 1 << (n + hi).bit_length()
    spectrum = np.fft.rfft(frames, n=size)
    corr = np.fft.irfft(spectrum.real**2 + spectrum.imag**2, n=size)
    energy = np.pad(np.cumsum(frames**2, axis=1), ((0, 0), (1, 0)))
    lag = np.arange(1, hi + 2)
    # Compare overlapping portions of the frame, correcting for their length.
    diff = energy[:, n - lag] + energy[:, -1:] - energy[:, lag] - 2 * corr[:, lag]
    diff = np.maximum(diff, 0.0) / (n - lag)
    cmnd = diff * lag / (np.cumsum(diff, axis=1) + 1e-20)
    cmnd = np.pad(cmnd, ((0, 0), (1, 0)), constant_values=1)
    d = cmnd[:, lo:hi + 1]
    minima = (d <= cmnd[:, lo - 1:hi]) & (d < cmnd[:, lo + 1:hi + 2])
    # Prefer the shortest near-optimal period. Under noise, the deepest trough
    # alone often picks a multiple of the true period, creating octave errors.
    best = np.where(minima, d, np.inf).min(axis=1, keepdims=True)
    good = minima & (d <= np.maximum(0.10, best + 0.055))
    first = lo + good.argmax(axis=1, keepdims=True)
    # Noise can split one broad low-frequency trough into several local minima.
    nearby = good & (np.arange(lo, hi + 1) <= first * 1.12)
    k = lo + np.argmin(np.where(nearby, d, np.inf), axis=1)
    rows = np.arange(len(frames))
    left, center, right = (cmnd[rows, k + delta] for delta in (-1, 0, 1))
    offset = (left - right) / (2 * np.maximum(left + right - 2 * center, 1e-12))
    freq = sr / (k + np.clip(offset, -0.5, 0.5))
    valid = minima.any(axis=1) & (freq >= fmin * 0.995) & (freq <= fmax * 1.005)
    score = np.where(valid, np.clip(1 - center, 0, 1), 0.0)
    return np.where(score >= 0.55, freq, np.nan), score


def _features(y, sr, fmin, fmax, hop):
    # A longer pitch window resolves low notes while a shorter envelope window
    # locates attacks and brief pauses between two notes of the same pitch.
    half = int(np.ceil(sr * max(0.023, 1.75 / fmin)))
    radius = min(round(0.012 * sr), half)
    frames = sliding_window_view(np.pad(y, half), 2 * half)[::hop]
    time = np.arange(len(frames)) * (hop / sr)
    f0 = np.empty_like(time)
    prob = np.empty_like(time)
    rms = np.empty_like(time)
    window = np.hanning(2 * radius)
    window /= window.sum()
    # Bound working memory independently of the recording length.
    batch = max(1, min(256, 400000 // (2 * half)))
    for start in range(0, len(time), batch):
        s = slice(start, start + batch)
        x = frames[s].astype(np.float64)
        short = x[:, half - radius:half + radius]
        centered = short - np.sum(short * window, axis=1, keepdims=True)
        rms[s] = np.sqrt(np.sum(centered**2 * window, axis=1))
        x -= x.mean(axis=1, keepdims=True)
        f0[s], prob[s] = _yin(x, sr, fmin, fmax)
    floor = max(1e-7, 0.015 * np.percentile(rms, 99.5))
    quiet = rms < floor
    f0[quiet] = np.nan
    prob[quiet] = 0
    onset = np.maximum(0, np.diff(rms, prepend=0)) / np.maximum(rms, floor)
    return dict(time=time, f0=f0, prob=prob, rms=rms, onset=onset)


def _attacks(rms, width):
    """Mark sustained amplitude recoveries after pronounced local valleys."""
    pad = np.pad(rms, width, mode="edge")
    peak = sliding_window_view(pad, width + 1).max(axis=1)
    bottom = (rms <= pad[width - 1:-width - 1]) & (rms < pad[width + 1:1 - width])
    # A soft reattack following a loud note can dip only moderately below
    # the quieter peak. Require recovery on both sides of the valley.
    smaller = np.minimum(peak[:-width], peak[width:])
    geometric = np.sqrt(peak[:-width] * peak[width:])
    return np.flatnonzero(bottom & (rms < np.minimum(.79 * smaller, .59 * geometric)))


def _plateaus(midi, a, b, min_frames):
    """Keep persistent pitch changes and discard short intermediate glide notes."""
    m = midi[a:b]
    valid = np.flatnonzero(np.isfinite(m))
    if len(valid) < min_frames // 2:
        return
    m = np.interp(np.arange(len(m)), valid, m[valid])
    span = max(1, min_frames // 3)
    m = np.median(sliding_window_view(np.pad(m, span, mode="edge"), 2 * span + 1), axis=1)
    # Hysteresis keeps a vibrato around one semitone center from chattering.
    held = np.empty(len(m), dtype=int)
    pitch = round(m[0])
    for i, p in enumerate(m):
        if abs(p - pitch) > 0.75:
            pitch = round(p)
        held[i] = pitch
    edges = np.r_[0, np.flatnonzero(np.diff(held)) + 1, len(held)]
    stable = []
    for left, right in zip(edges, edges[1:]):
        if right - left < min_frames:
            continue
        pitch = round(np.median(m[left:right]))
        if stable and pitch == stable[-1][2]:
            left = stable.pop()[0]
        stable.append((left, right, pitch))
    if not stable:
        stable.append((0, len(m), round(np.median(m))))
    start = a
    for i, (_, right, pitch) in enumerate(stable):
        end = b if i + 1 == len(stable) else a + (right + stable[i + 1][0]) // 2
        yield start, end, pitch
        start = end


def detect_notes(y, sr, fmin=65.0, fmax=1800.0):
    """Return non-overlapping NoteEvents (seconds, MIDI) and frame diagnostics."""
    y = np.asarray(y)
    if y.ndim != 1 or not y.size or not np.isfinite(y).all():
        raise ValueError("Expected a non-empty finite mono audio array")
    if sr < 1000 or not 0 < fmin < fmax <= sr / 2:
        raise ValueError("Expected 0 < fmin < fmax <= sr/2 and sr >= 1000")
    hop = round(sr * 0.006)
    step = hop / sr
    features = _features(y, sr, fmin, fmax, hop)
    f0, rms, prob = (features[k] for k in ("f0", "rms", "prob"))
    midi = 69 + 12 * np.log2(f0 / 440)
    voiced = np.flatnonzero(np.isfinite(midi))
    if not len(voiced):
        return [], features

    min_frames = round(0.060 / step)
    attacks = _attacks(rms, round(0.075 / step))
    gaps = np.flatnonzero(np.diff(voiced) > round(0.042 / step)) + 1
    peak = max(np.percentile(rms[voiced], 98), 1e-7)
    notes = []
    for phrase in np.split(voiced, gaps):
        first, last = phrase[0], phrase[-1] + 1
        if last - first < min_frames:
            continue
        cuts = [first]
        for attack in attacks[np.searchsorted(attacks, first):np.searchsorted(attacks, last)]:
            if min(attack - cuts[-1], last - attack) >= min_frames:
                cuts.append(attack)
        cuts.append(last)
        for a, b in zip(cuts, cuts[1:]):
            for start, end, pitch in _plateaus(midi, a, b, min_frames):
                level = np.percentile(rms[start:end], 85) / peak
                notes.append(NoteEvent(
                    pitch=int(np.clip(pitch, 0, 127)),
                    start_time=float(start * step),
                    end_time=float(min(end * step, len(y) / sr)),
                    confidence=float(np.median(prob[start:end])),
                    velocity=int(np.clip(round(110 * np.sqrt(level)), 1, 127)),
                ))
    return notes, features

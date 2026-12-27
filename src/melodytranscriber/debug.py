"""Inspectable F0, energy, performed and quantized pitches on a shared clock."""
import math
import numpy as np
from .models import BAR_TICKS


def diagnostics(out, stem, f, notes, score, timing, start):
    frames = out / f"{stem}_frames.csv"
    svg = out / f"{stem}_debug.svg"
    t = f["time"]
    np.savetxt(frames, np.column_stack([t + start, f["f0"], f["prob"], f["rms"], f["onset"]]),
               header="time_s,f0_hz,periodicity,rms,onset", delimiter=",", comments="", fmt="%.6g")
    midi = 69 + 12 * np.log2(f["f0"] / 440)
    low = min(n.pitch for n in notes) - 2
    high = max(low + 12, max(n.pitch for n in notes) + 2)
    tick = 15 / score.bpm
    bar = BAR_TICKS[score.meter]
    origin = timing.downbeat - score.pickup_ticks * tick
    span = 12.
    rows = max(1, math.ceil(t[-1]/span))
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1260 {62+rows*330}" '
             'font-family="Arial, sans-serif" font-size="13" fill="#24324a">',
             '<rect width="100%" height="100%" fill="white"/>',
             '<text x="60" y="32" font-size="17" font-weight="bold">Pitch (MIDI)</text>',
             '<text x="220" y="32" fill="#738193">F0 estimate</text>',
             '<text x="355" y="32" fill="#1266ad">Detected notes</text>',
             '<text x="500" y="32" fill="#cd541b">Quantized notes</text>',
             '<text x="670" y="32">Thick grid lines mark barlines</text>']
    peak = np.max(f["rms"]) or 1.
    for row in range(rows):
        left = row * span
        right = left + span
        def x(sec):
            return 62 + (sec-left) * 97
        def y(pitch):
            return 203 - (pitch-low)*184/(high-low)
        parts.append(f'<g transform="translate(0,{60+330*row})">')
        for p in range(low, high+1, max(1, math.ceil((high-low)/10))):
            parts.append(f'<path d="M62 {y(p):.1f}h1164" stroke="#e5e9ed"/>'
                         f'<text x="27" y="{y(p)+4:.1f}">{p}</text>')
        for k in range(math.ceil((left-timing.downbeat)/tick), int((right-timing.downbeat)/tick)+1):
            if k % (6 if score.meter == "6/8" else 4):
                continue
            color = "#73939e" if k % bar == 0 else "#d7dee3"
            parts.append(f'<path d="M{x(timing.downbeat+k*tick):.1f} 6v258" '
                         f'stroke="{color}" stroke-width="{1 if k%bar else 2}"/>')
        for second in range(int(span)+1):
            parts.append(f'<text x="{x(left+second)}" y="288" text-anchor="middle">'
                         f'{left+start+second:g}s</text>')
        indices = range(*np.searchsorted(t, [left, right]))
        energy = " ".join(f"{x(t[i]):.1f},{264-45*f['rms'][i]/peak:.1f}" for i in indices)
        parts.append(f'<text x="15" y="250">RMS</text><polyline points="{energy}" '
                     'stroke="#468a76" fill="none"/>')
        trace = " ".join(f"M{x(t[i]):.1f} {y(midi[i]):.1f}h1" for i in indices
                         if low <= midi[i] <= high)
        parts.append(f'<path stroke="#85929e" stroke-width="3" d="{trace}"/>')
        def segment(a, b, p, color, shift):
            if a < right and b > left:
                parts.append(f'<path d="M{x(max(a,left)):.1f} {y(p)+shift:.1f}H{x(min(b,right))-.7:.1f}" '
                             f'stroke="{color}" stroke-width="3"/>')
        for n in notes:
            segment(n.start_time, n.end_time, n.pitch, "#1266ad", -3)
        for n in score.notes:
            if n.pitch is not None:
                a = origin + n.start_tick*tick
                segment(a, a+n.duration_ticks*tick, n.pitch, "#cd541b", 3)
        parts.append("</g>")
    svg.write_text("".join(parts) + "</svg>", encoding="utf-8")
    return [frames, svg]

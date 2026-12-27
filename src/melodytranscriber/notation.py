"""Small, dependency-free SVG engraver for monophonic staff and numbered scores."""

import xml.etree.ElementTree as ET

from .score import DOTTED, LETTERS, MAJOR, NATURAL, fifths, signature


WIDTH, HEIGHT = 1200, 1697
LEFT, RIGHT = 76, WIDTH - 76
INK, MUTED = "#182530", "#45667b"


def _tag(g, name, **attrs):
    return ET.SubElement(g, name, {k.replace("_", "-"): str(v) for k, v in attrs.items()})


def _text(g, x, y, value, size=26, anchor="middle", color=INK, weight=400, font="Arial"):
    _tag(g, "text", x=x, y=y, font_family=font, font_size=size, font_weight=weight,
         fill=color, text_anchor=anchor).text = str(value)


def _line(g, x1, y1, x2, y2, width=2, color=INK):
    _tag(g, "line", x1=x1, y1=y1, x2=x2, y2=y2, stroke=color, stroke_width=width)


def _path(g, x, y, d, width=0, transform=""):
    _tag(g, "path", d=d, transform=f"translate({x} {y}) {transform}",
         fill="none" if width else INK, stroke=INK if width else "none",
         stroke_width=width, stroke_linecap="round")


def _dot(g, x, y, r=2.8):
    _tag(g, "circle", cx=x, cy=y, r=r, fill=INK)


def _accidental(g, x, y, alter):
    if alter == 1:
        _path(g, x, y, "M-3 -12V15 M3 -15V12", 1.6)
        _path(g, x, y, "M-7 -4l14 -5v4l-14 5Z M-7 5l14 -5v4l-14 5Z")
    elif alter == -1:
        _path(g, x, y, "M-4 -18V9", 2)
        _path(g, x, y, "M-4 -2C7 -12 13 0 -4 10V8C6 0 3 -6 -4 0Z")
    else:
        _path(g, x, y, "M-4 -15V9L4 6V15 M4 6V-9L-4 -6", 2)


def _clef(g, x, y, bass):
    if bass:
        _path(g, x, y, "M-14 -10C-14 -31 15 -30 15 -11Q16 11 -19 23"
              "Q9 8 7 -12C6 -27 -10 -26 -12 -14Z")
        _dot(g, x - 9, y - 11, 5)
        for dy in (-18, -6):
            _dot(g, x + 22, y + dy)
    else:
        _path(g, x, y, "M-3 17C-19 9 -9 -9 3 -7C23 -5 21 24 0 25"
              "C-14 26 -23 18 -21 3C-18 -14 15 -29 3 -51"
              "C-10 -41 -8 -29 -4 -11L6 33C9 48 -13 49 -13 38"
              "C-13 35 -10 32 -7 33C-1 34 -1 42 -8 42"
              "C-1 47 6 41 4 33L-6 -12C-10 -31 -12 -45 3 -57"
              "C23 -23 -15 -12 -16 6C-18 18 -8 24 1 23"
              "C17 21 16 1 3 0C-6 -1 -11 11 -3 17Z")


def _staff_start(g, score, x, y, bass):
    _clef(g, x + 29, y, bass)
    x += 68
    f = fifths(score.key)
    offsets = (-4, -1, -5, -2, 1, -3, 0) if f > 0 else (0, -3, 1, -2, 2, -1, 3)
    for dy in offsets[:abs(f)]:
        _accidental(g, x, y + 6 * (dy + 2 * int(bass)), 1 if f > 0 else -1)
        x += 16
    for num, dy in zip(score.meter.split("/"), (-3, 21)):
        _text(g, x + 11, y + dy, num, 31, weight=700, font="Times New Roman")


def _rest(g, x, y, ticks):
    if ticks >= 8:
        _tag(g, "rect", x=x - 9, y=y - (12 if ticks == 16 else 6), width=18, height=6)
    elif ticks >= 4:
        _path(g, x, y, "M-5 -19L6 -6L0 1L7 10Q-6 6 -1 20"
              "Q-16 6 2 6L-6 -3L0 -10Z")
    else:
        for i in range(2 if ticks == 1 else 1):
            _dot(g, x - 5 - i * 4, y - 10 + i * 11, 4)
            _path(g, x - i * 4, y + i * 11, "M-6 -8Q1 -5 7 -12L0 9", 2.2)


def _position(s, bass):
    return (22 if bass else 34) - (s.octave * 7 + LETTERS.index(s.step))  # D3 / B4


def _beam_geometry(bar, y, bass):
    """Assign a common direction and beam height to each beamed note group."""
    group, geometry = [], {}
    for s in bar:
        if not s.beams:
            continue
        group.append(s)
        if s.beams[0] == "end":
            positions = [_position(n, bass) for n in group]
            side = 1 if sum(positions) > 0 else -1
            beam_y = y + side * min(0, min(side*p for p in positions) * 6 - 41)
            for n in group:
                geometry[n.offset] = side, beam_y
            group = []
    return geometry


def _staff_note(g, s, x, y, bass, beam, previous):
    """Staff spacing is 12 units, the vertical coordinate is the middle line."""
    if s.pitch is None:
        _rest(g, x, y, s.ticks)
        if s.ticks in DOTTED:
            _dot(g, x + 15, y - 6)
        return y
    pos = _position(s, bass)
    cy = y + 6 * pos
    for i in range(6, abs(pos) + 1, 2):
        ly = y + i * (6 if pos > 0 else -6)
        _line(g, x - 14, ly, x + 14, ly, 1.6)
    if s.accidental is not None:
        _accidental(g, x - 21, cy, s.accidental)
    if s.ticks in DOTTED:
        _dot(g, x + 16, cy - (0 if pos % 2 else 6))
    _tag(g, "ellipse", cx=x, cy=cy, rx=10 if s.ticks == 16 else 8, ry=5.6, fill=INK,
         transform=f"rotate(-20 {x} {cy})")
    if s.ticks >= 8:
        _tag(g, "ellipse", cx=x, cy=cy, rx=6, ry=3, fill="white",
             transform=f"rotate({42 if s.ticks == 16 else -32} {x} {cy})")
    if s.ticks < 16:
        side = 1 if pos > 0 else -1
        stem_y = cy - max(42, abs(pos) * 6) * side
        if beam:
            side, stem_y = beam
        stem_x = x + 7 * side
        _line(g, stem_x, cy, stem_x, stem_y, 1.9)
        if beam:
            for i, kind in enumerate(s.beams):
                by = stem_y + side * (i * 10 + 2)
                if kind in ("continue", "end"):
                    _line(g, previous + 7 * side, by, stem_x, by, 5)
                elif "hook" in kind:
                    _line(g, stem_x, by, stem_x + (15 if kind == "forward hook" else -15), by, 5)
        elif s.ticks < 4:
            for i in range(2 if s.ticks == 1 else 1):
                _path(g, stem_x, stem_y + side * i * 10,
                      "M0 0C1 8 18 13 10 30Q13 16 0 10Z", transform=f"scale(1 {side})")
    return cy


def _degree(s, f):
    """Movable do. The relative major's tonic in octave 4 is the unmarked 1."""
    base = MAJOR[f + 7][0]
    index = (s.octave - 4) * 7 + LETTERS.index(s.step) - LETTERS.index(base)
    octave, number = divmod(index, 7)
    alter = s.alter - signature(f).get(s.step, 0)
    if abs(alter) > 1:
        # Spell a rare double alteration with the adjacent scale degree.
        root = 60 + NATURAL[LETTERS.index(base)] + signature(f).get(base, 0)
        octave, pc = divmod(s.pitch - root, 12)
        number = max(i for i, p in enumerate(NATURAL) if p <= pc)
        alter = pc - NATURAL[number]
    return number + 1, octave, alter


def _number(g, s, x, y, f, width):
    n, octave, alter = (0, 0, 0) if s.pitch is None else _degree(s, f)
    count = max(1, s.ticks // 4)
    step = width / count
    x0 = x - (count - 1) * step / 2
    if alter:
        _accidental(g, x0 - 19, y - 9, alter)
    _text(g, x0, y + 11, n, 34, weight=500)
    for i in range(1, count):
        xx = x0 + i * step
        if n == 0:
            _text(g, xx, y + 11, 0, 34)
        else:
            _line(g, xx - 10, y, xx + 10, y, 2.7)
    if s.ticks in (3, 6):
        _dot(g, x0 + 17, y + 2, 3.3)
    lines = 2 if s.ticks == 1 else int(s.ticks < 4)
    for i in range(lines):
        beam = s.beams[i] if s.beams else ""
        left = step/2 if beam in ("continue", "end") else 12
        right = step/2 if beam in ("continue", "begin") else (21 if s.ticks == 3 else 12)
        _line(g, x0 - left, y + 18 + i * 6, x0 + right, y + 18 + i * 6)
    for i in range(abs(octave)):
        _dot(g, x0, y + (-21 - 8 * i if octave > 0 else 22 + lines * 6 + i * 8))
    return x0


def _size(s, numbered):
    if numbered:
        return max(1, s.ticks // 4) * 47 + (16 if s.ticks in (3, 6) else 0)
    return 46 + s.ticks * 2 + (14 if s.accidental is not None else 0)


def _rows(bars, numbered, available):
    row, width = [], 0
    for i, bar in enumerate(bars):
        w = 26 + sum(_size(s, numbered) for s in bar)
        if row and (width + w > available or len(row) >= 4):
            yield row, width
            row, width = [], 0
        row.append((i, bar, w))
        width += w
    if row:
        yield row, width


def _row(g, score, bars, row, width, y, start, bass, numbered):
    f = fifths(score.key)
    scale = min(2.25, (RIGHT - start) / width)
    end = start + width * scale
    if not numbered:
        for offset in (-24, -12, 0, 12, 24):
            _line(g, LEFT, y + offset, end, y + offset, 1.25)
        _line(g, LEFT, y - 24, LEFT, y + 24)
        _staff_start(g, score, LEFT, y, bass)
    else:
        _line(g, start, y - 23, start, y + 23)
    x = start
    previous = None
    for i, bar, w in row:
        beams = {} if numbered else _beam_geometry(bar, y, bass)
        _text(g, x + 3, y - (60 if numbered else 91),
              i + int(not score.pickup_ticks), 17, "start", MUTED)
        x += 13 * scale
        for s in bar:
            span = _size(s, numbered) * scale
            center = x + span / 2
            if numbered:
                center = _number(g, s, center, y, f, span)
                tie_y = y - 41
            else:
                note_y = _staff_note(g, s, center, y, bass, beams.get(s.offset), previous)
                tie_y = note_y + (-11 if note_y <= y else 11)
            if s.tied_in:
                xx = previous if previous is not None else start
                arc = -14 if tie_y < y else 14
                _path(g, xx, tie_y, f"M0 0 Q{(center-xx)/2} {arc} {center-xx} 0", 2)
            previous = center
            x += span
        x += 13 * scale
        _line(g, x, y - 24, x, y + 24, 2)
        if i == len(bars) - 1:
            _line(g, x + 7, y - 24, x + 7, y + 24, 5)
    if row[-1][1][-1].tied_out:
        _path(g, previous, tie_y,
              f"M0 0 Q{(x-previous)/2} {-12 if tie_y < y else 12} {x-previous} 0", 2)


def render(score, bars, title, bass, numbered, path):
    """Stack pages in the SVG for browsers; Inkscape exports each as an A4 page."""
    f = fifths(score.key)
    start = LEFT if numbered else LEFT + 112 + 16 * abs(f)
    rows = list(_rows(bars, numbered, RIGHT - start))
    per_page, spacing = (10, 141) if numbered else (6, 228)
    pages = max(1, (len(rows) + per_page - 1) // per_page)
    svg = ET.Element("svg", {
        "xmlns": "http://www.w3.org/2000/svg",
        "xmlns:inkscape": "http://www.inkscape.org/namespaces/inkscape",
        "xmlns:sodipodi": "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd",
        "width": "210mm", "height": f"{297*pages}mm", "viewBox": f"0 0 {WIDTH} {HEIGHT*pages}",
    })
    view = _tag(svg, "sodipodi:namedview")
    for page in range(pages):
        _tag(view, "inkscape:page", x=0, y=HEIGHT * page, width=WIDTH, height=HEIGHT)
        g = _tag(svg, "g", transform=f"translate(0 {HEIGHT*page})")
        _tag(g, "rect", width=WIDTH, height=HEIGHT, fill="white")
        # Leave room for wide characters, including CJK file names.
        size = 45 if len(title) < 16 else 34
        capacity = int(700 / size)
        _text(g, LEFT, 94, title if len(title) <= capacity else title[:capacity-1] + "…",
              size, "start", weight=700)
        _text(g, RIGHT, 90, "NUMBERED NOTATION" if numbered else "MELODY",
              19, "end", MUTED, 700)
        _line(g, LEFT, 121, RIGHT, 121, 2, MUTED)
        label = f"1 = {MAJOR[f+7]}" if numbered else f"Key   {score.key}"
        if numbered and score.key.endswith("m"):
            label += "    /    " + score.key
        _text(g, LEFT, 170, label, 25, "start", weight=700)
        _text(g, LEFT + 310, 170, score.meter, 25, "start", weight=700)
        _tag(g, "ellipse", cx=LEFT+466, cy=165, rx=8, ry=5.5, fill=INK,
             transform=f"rotate(-22 {LEFT+466} 165)")
        _line(g, LEFT+473, 165, LEFT+473, 141)
        _text(g, LEFT+484, 170, f"= {round(score.bpm, 1):g}", 25, "start")
        first = page * per_page
        for j, (row, width) in enumerate(rows[first:first+per_page]):
            y = (276 if numbered else 320) + j * spacing
            _row(g, score, bars, row, width, y, start, bass, numbered)
        _text(g, RIGHT, HEIGHT - 55, f"{page+1}  /  {pages}", 18, "end", MUTED)
    # Browsers use one tall canvas. Inkscape needs a first-page viewport and
    # explicit page rectangles to emit one multi-page PDF.
    svg.remove(view)
    ET.ElementTree(svg).write(path, encoding="utf-8", xml_declaration=True)
    svg.insert(0, view)
    svg.set("height", "297mm")
    svg.set("viewBox", f"0 0 {WIDTH} {HEIGHT}")
    return ET.tostring(svg, encoding="utf-8", xml_declaration=True)

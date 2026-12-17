#!/usr/bin/env python3
"""Nest laser-cut plates on shop stock and write a verified cutting DXF.

Default shop stock is 2400 x 1200 mm; the bottom 100 mm is the clamp strip, leaving
a 2400 x 1100 mm usable zone above it. Parts
are packed into the narrowest left-hand strip that fits, preserving a large,
rectangular remnant. Plate IDs are single-stroke open LWPOLYLINE geometry; DXF
TEXT/MTEXT entities are deliberately not used.
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import ezdxf
from shapely import affinity
from shapely.geometry import LineString, MultiLineString, Polygon, box
from shapely.ops import polylabel, unary_union

from fixture_common import load_spec, poly, write_json

DEFAULTS = {
    "gap_mm": 8.0,
    "margin_mm": 15.0,
    "stock_size_mm": [2400.0, 1200.0],
    "usable_origin_mm": [0.0, 100.0],  # bottom 100 mm is the machine clamp strip
    "usable_size_mm": [2400.0, 1100.0],
    "strip_width_step_mm": 10.0,
    "etch_height_mm": 3.5,
    "etch_edge_clearance_mm": 0.8,
    "seat_part_numbers": True,  # etch each standing plate's part number beside its footprint on the base
    "seat_etch_height_mm": 5.0,
    # "build_order": every plate gets its fit-up number (braces first) in its middle and the seat repeats it beside each
    # of that plate's tab slots; each cap/pad cheek repeats the cap's number below its cap tab; 6/9/16/19... are underlined. "part_numbers": legacy plate-name + part-number marks.
    "etch_style": "build_order",
    "build_order_height_mm": 8.0,
    "build_order_seat_height_mm": 4.0,
    "name_labels": None,  # None = only with etch_style "part_numbers"
}

# Compact 16-segment-style, single-line industrial alphabet. Each token names
# one line segment; connected tokens are joined into the fewest open polylines.
SEGMENTS = {
    "a": ((0.18, 1.00), (0.82, 1.00)),
    "b": ((0.82, 1.00), (0.82, 0.50)),
    "c": ((0.82, 0.50), (0.82, 0.00)),
    "d": ((0.18, 0.00), (0.82, 0.00)),
    "e": ((0.18, 0.00), (0.18, 0.50)),
    "f": ((0.18, 0.50), (0.18, 1.00)),
    "g1": ((0.18, 0.50), (0.50, 0.50)),
    "g2": ((0.50, 0.50), (0.82, 0.50)),
    "h": ((0.18, 1.00), (0.50, 0.50)),
    "i": ((0.82, 1.00), (0.50, 0.50)),
    "j": ((0.50, 0.50), (0.18, 0.00)),
    "k": ((0.50, 0.50), (0.82, 0.00)),
    "l": ((0.50, 1.00), (0.50, 0.50)),
    "m": ((0.50, 0.50), (0.50, 0.00)),
    "n": ((0.18, 1.00), (0.82, 0.00)),
    "o": ((0.82, 1.00), (0.18, 0.00)),
}

GLYPHS = {
    "0": "abcdef", "1": "bc", "2": "abdeg1g2", "3": "abcdg1g2",
    "4": "bcfg1g2", "5": "acdfg1g2", "6": "acdefg1g2", "7": "abc",
    "8": "abcdefg1g2", "9": "abcdfg1g2",
    "A": "abcefg1g2", "B": "abcdg2lm", "C": "adef", "D": "abcdef",
    "E": "adefg1g2", "F": "aefg1g2", "G": "acdefg2", "H": "bcefg1g2",
    "I": "adlm", "J": "bcde", "K": "efg1ik", "L": "def", "M": "bcefhi",
    "N": "bcefn", "O": "abcdef", "P": "abefg1g2", "Q": "abcdefk",
    "R": "abefg1g2k", "S": "acdfg1g2", "T": "alm", "U": "bcdef",
    "V": "efik", "W": "bcefjk", "X": "hijk", "Y": "him", "Z": "adjk",
    "-": "g1g2", "_": "d",
}


def fits(a, b):
    return a[0] >= b[0] - 1e-7 and a[1] >= b[1] - 1e-7 and a[2] <= b[2] + 1e-7 and a[3] <= b[3] + 1e-7


def pack(plates, width, height, gap, margin):
    """Largest-first, 0/90-degree, best-short-side-fit rectangle packing."""
    free = [(margin, margin, width - margin + gap, height - margin + gap)]
    out = []
    for data in sorted(plates, key=lambda item: -Polygon(item["outer"]).area):
        profile = poly(data)
        candidates = []
        for angle in (0, 90):
            rotated = affinity.rotate(profile, angle, origin=(0, 0))
            bounds = rotated.bounds
            part_w = bounds[2] - bounds[0] + gap
            part_h = bounds[3] - bounds[1] + gap
            for free_rect in free:
                dw = free_rect[2] - free_rect[0] - part_w
                dh = free_rect[3] - free_rect[1] - part_h
                if min(dw, dh) >= -1e-6:
                    score = (min(dw, dh), max(dw, dh), free_rect[1], free_rect[0])
                    candidates.append((score, rotated, bounds, part_w, part_h, angle, free_rect))
        if not candidates:
            return None
        _, rotated, bounds, part_w, part_h, angle, free_rect = min(candidates, key=lambda candidate: candidate[0])
        x, y = free_rect[:2]
        used = (x, y, x + part_w, y + part_h)
        offset = [x - bounds[0], y - bounds[1]]
        out.append((data, affinity.translate(rotated, xoff=offset[0], yoff=offset[1]), angle, offset))
        new = []
        for rect in free:
            if rect[2] <= used[0] or rect[0] >= used[2] or rect[3] <= used[1] or rect[1] >= used[3]:
                new.append(rect)
                continue
            if rect[0] < used[0]:
                new.append((rect[0], rect[1], used[0], rect[3]))
            if rect[2] > used[2]:
                new.append((used[2], rect[1], rect[2], rect[3]))
            if rect[1] < used[1]:
                new.append((rect[0], rect[1], rect[2], used[1]))
            if rect[3] > used[3]:
                new.append((rect[0], used[3], rect[2], rect[3]))
        free = [
            rect for index, rect in enumerate(new)
            if rect[2] - rect[0] > 0.01 and rect[3] - rect[1] > 0.01
            and not any(index != other and fits(rect, parent) and (rect != parent or other < index) for other, parent in enumerate(new))
        ]
    return out


def _tokens(code):
    tokens = []
    index = 0
    while index < len(code):
        token = code[index:index + 2]
        if token in SEGMENTS:
            tokens.append(token)
            index += 2
        elif code[index] in SEGMENTS:
            tokens.append(code[index])
            index += 1
        else:
            raise ValueError(f"Unknown stroke token in {code!r} at {index}")
    return tokens


def _same(a, b):
    return abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9


def _join_segments(segments):
    remaining = list(segments)
    paths = []
    while remaining:
        start, end = remaining.pop(0)
        path = [start, end]
        changed = True
        while changed:
            changed = False
            for index, (a, b) in enumerate(remaining):
                if _same(path[-1], a):
                    path.append(b)
                elif _same(path[-1], b):
                    path.append(a)
                elif _same(path[0], b):
                    path.insert(0, a)
                elif _same(path[0], a):
                    path.insert(0, b)
                else:
                    continue
                remaining.pop(index)
                changed = True
                break
        # A cycle is split into two open polylines so etch geometry never forms
        # a closed contour, while retaining every intended stroke segment.
        if len(path) > 3 and _same(path[0], path[-1]):
            midpoint = (len(path) - 1) // 2
            paths.extend((path[:midpoint + 1], path[midpoint:]))
        else:
            paths.append(path)
    return paths


def stroke_text(text, height, center, angle=0):
    """Return joined open stroke paths and their unjoined source segment count."""
    label = text.upper()
    unsupported = sorted(set(label) - set(GLYPHS) - {" ", "."})
    if unsupported:
        raise ValueError(f"Unsupported etch characters in {text!r}: {''.join(unsupported)}")
    advance = 0.92 * height
    glyph_width = 0.72 * height
    paths = []
    source_segments = 0
    cursor = 0.0
    for char in label:
        if char == " ":
            cursor += 0.60 * height
            continue
        if char == ".":
            size = 0.10 * height
            paths.append([(cursor + glyph_width / 2 - size, 0.0), (cursor + glyph_width / 2 + size, 0.0)])
            source_segments += 1
            cursor += advance
            continue
        segments = []
        for token in _tokens(GLYPHS[char]):
            a, b = SEGMENTS[token]
            segments.append(((cursor + a[0] * glyph_width, a[1] * height), (cursor + b[0] * glyph_width, b[1] * height)))
        source_segments += len(segments)
        paths.extend(_join_segments(segments))
        cursor += advance
    width = max(cursor - (advance - glyph_width), glyph_width)
    translated = []
    radians = math.radians(angle)
    cosine, sine = math.cos(radians), math.sin(radians)
    for path in paths:
        transformed = []
        for x, y in path:
            x -= width / 2
            y -= height / 2
            transformed.append((center[0] + x * cosine - y * sine, center[1] + x * sine + y * cosine))
        translated.append(transformed)
    return translated, source_segments


def place_label(text, profile, nominal_height, edge_clearance):
    safe = profile.buffer(-edge_clearance)
    if safe.is_empty:
        safe = profile
    centers = []
    try:
        point = polylabel(safe, tolerance=0.1)
        centers.append((point.x, point.y))
    except Exception:
        pass
    point = safe.representative_point()
    centers.append((point.x, point.y))
    height = nominal_height
    while height >= 1.0 - 1e-8:
        for center in centers:
            for angle in (0, 90):
                paths, source_segments = stroke_text(text, height, center, angle)
                geometry = MultiLineString(paths)
                if safe.buffer(1e-7).covers(geometry):
                    return paths, source_segments, height, angle
        height = round(height - 0.25, 6)
    raise ValueError(f"Etch label {text!r} cannot fit inside its nested plate profile")


def seat_marks(seat, plates, thickness, avoid, height):
    """Part number of every upright standing on `seat` (tabbed or welded on), etched beside its footprint in seat-local mm.

    Placed against the seat's final profile (tab slots and clamp cut-outs already cut), clear of every
    footprint, of each other and of `avoid` (the seat's own name label)."""
    import numpy as np
    from shapely.ops import unary_union
    o, su, sv, sw = (np.array(seat[k], float) for k in ("origin", "u", "v", "w"))
    local = lambda p: np.array([(p - o) @ su, (p - o) @ sv])
    feet = []
    for d in plates:
        if d is seat or not all(k in d for k in ("origin", "u", "v", "w")): continue
        po, pu, pv, pw = (np.array(d[k], float) for k in ("origin", "u", "v", "w"))
        m = np.array([pw @ su, pw @ sv])
        if abs(pw @ sw) > 1e-6: continue                                   # only uprights leave a footprint
        low = [local(po + pu * x + pv * y) for x, y in d["outer"] if abs((po + pu * x + pv * y - o) @ sw - thickness / 2) < 1e-3]
        if len(low) < 2: continue
        a, b = min(low, key=tuple), max(low, key=tuple)
        m /= np.linalg.norm(m)
        feet.append((d.get("part_number") or d["name"], d["name"], a, b, m))
    if not feet: return []
    keep = unary_union([Polygon([a + m * thickness / 2, b + m * thickness / 2, b - m * thickness / 2, a - m * thickness / 2])
                        for *_, a, b, m in feet])
    room, marks, taken = poly(seat).buffer(-2.0), [], [avoid.buffer(1.0)] if avoid is not None else []
    for text, name, a, b, m in feet:
        along = (b - a) / np.linalg.norm(b - a)
        angle = math.degrees(math.atan2(along[1], along[0]))
        angle = angle - 180 if angle > 90 else angle + 180 if angle <= -90 else angle
        tries = [(h, frac, side, extra) for h in (height, 3.5) for extra in (0.0, 4.0, 8.0)
                 for frac in sorted(np.linspace(0.05, 0.95, 19), key=lambda z: abs(z - 0.5)) for side in (1, -1)]
        for h, frac, side, extra in tries:
            at = a + (b - a) * frac + m * side * (thickness / 2 + 2.5 + h / 2 + extra)
            q = MultiLineString(stroke_text(text, h, tuple(at), angle)[0]).buffer(0.3)
            if room.covers(q) and q.distance(keep) > 1.5 and all(q.distance(t) > 1.0 for t in taken):
                marks.append({"text": text, "at": [round(float(v), 4) for v in at], "angle": round(angle, 4), "height_mm": h, "for": name})
                taken.append(q); break
        else:
            raise ValueError(f"No room on {seat['name']} to etch {text} beside {name}: widen the seat or pass explicit etch_marks")
    return marks


def _number_mark(text, height, at, angle=0.0):
    """Etch marks for one fit-up number; numbers containing 6 or 9 get an underline so they cannot be read upside down."""
    marks = [{"text": text, "at": [round(float(at[0]), 4), round(float(at[1]), 4)], "angle": round(float(angle), 4), "height_mm": height}]
    paths = stroke_text(text, height, at, angle)[0]
    if "6" in text or "9" in text:
        width = len(text) * 0.92 * height - 0.2 * height
        y = -height / 2 - max(1.0, 0.25 * height)
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        line = [(at[0] + x * c - y * s, at[1] + x * s + y * c) for x in (-width / 2, width / 2)]
        paths = paths + [line]
        marks.append({"path": [[round(float(px), 4), round(float(py), 4)] for px, py in line]})
    return marks, MultiLineString(paths)


def build_order(spec, plates):
    """Fit-up order of every plate except seats: spec.assembly_layers if given, else top-slotted braces, then the
    other seated uprights, then everything else (caps, pads) in spec order."""
    seats = {d.get("seat") for d in plates if d.get("seat")}
    names = [d["name"] for d in plates if d["name"] not in seats]
    listed = [n for layer in spec.get("assembly_layers", []) for n in layer if n in names]
    if not listed:
        braces = {j[side] for j in spec.get("joints", []) for side in ("a", "b") if j.get(f"{side}_slot") == "top"}
        by = {d["name"]: d for d in plates}
        listed = ([n for n in names if n in braces and by[n].get("seat")] + [n for n in names if n not in braces and by[n].get("seat")])
    return listed + [n for n in names if n not in listed]


def build_order_marks(spec, plates, parameters, edge_clearance):
    """Number every plate in fit-up order and repeat the number on its seat beside each of its tab slots."""
    import numpy as np
    from shapely.geometry import box as _box
    order = build_order(spec, plates)
    by = {d["name"]: d for d in plates}
    if any(by[n].get("etch_marks") is not None for n in order) or any(d.get("etch_marks") is not None for d in plates if d["name"] not in order):
        return None  # explicit marks anywhere keep the job's own scheme
    number = {n: str(i + 1) for i, n in enumerate(order)}
    H, HS = float(parameters["build_order_height_mm"]), float(parameters["build_order_seat_height_mm"])
    for n in order:
        d = by[n]; profile = poly(d); safe = profile.buffer(-max(edge_clearance, 1.5))
        x0, y0, x1, y1 = profile.bounds
        body = profile.intersection(_box(x0 - 1, 0.0, x1 + 1, y1 + 1)) if d.get("seat") else profile  # without tabs
        bx0, by0, bx1, by1 = body.bounds; cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
        spots = sorted(((cx + dx, cy + dy) for dx in np.arange(-60, 60.5, 0.5) for dy in np.arange(-60, 60.5, 0.5)),
                       key=lambda q: math.hypot(q[0] - cx, q[1] - cy))
        hit = None
        for h in sorted({H, 6.0, 5.0, 4.0}, reverse=True):
            if h > H: continue
            for at in spots:
                marks, geometry = _number_mark(number[n], h, at)
                if safe.covers(geometry.buffer(0.6)):
                    hit = marks; break
            if hit: break
        if not hit:
            raise ValueError(f"No room on {n} to etch its build-order number {number[n]}")
        d["etch_marks"], d["build_order"] = hit, int(number[n])
    thickness = float(spec["thickness_mm"])
    # Caps/pads sit on cheeks, not the seat: each cheek repeats its cap's number just below the cap tab.
    for j in spec.get("joints", []):
        if j.get("a_slot") != "tab" or j.get("a") not in number or j.get("b") not in number:
            continue
        cheek, cap = by[j["a"]], by[j["b"]]
        co, cu, cv = (np.array(cheek[k], float) for k in ("origin", "u", "v"))
        cap_bottom = (np.array(cap["origin"], float) - co) @ cv - thickness / 2   # cap underside in cheek-local y
        profile = poly(cheek); safe = profile.buffer(-max(edge_clearance, 1.5))
        tab = profile.intersection(_box(profile.bounds[0] - 1, cap_bottom - 1e-6, profile.bounds[2] + 1, profile.bounds[3] + 1))
        if tab.is_empty:
            continue
        tx = (tab.bounds[0] + tab.bounds[2]) / 2
        own = unary_union([_number_mark(m["text"], m["height_mm"], m["at"], m.get("angle", 0))[1].buffer(0.8)
                           for m in cheek["etch_marks"] if "text" in m])
        found = None
        for h in (HS, 3.5):
            for dy in (1.5, 2.5, 3.5, 5.0, 7.0):
                for dx in (0.0, 2.0, -2.0, 4.0, -4.0, 8.0, -8.0, 12.0, -12.0):
                    ms, g = _number_mark(number[cap["name"]], h, (tx + dx, cap_bottom - dy - h / 2))
                    g = g.buffer(0.4)
                    if safe.covers(g) and g.distance(own) > 0.0:
                        found = ms; break
                if found: break
            if found: break
        if not found:
            raise ValueError(f"No room on {cheek['name']} to etch cap number {number[cap['name']]} below its tab")
        cheek["etch_marks"] = cheek["etch_marks"] + found
    for seat in [d for d in plates if d["name"] in {p.get("seat") for p in plates}]:
        o, su, sv, sw = (np.array(seat[k], float) for k in ("origin", "u", "v", "w"))
        local = lambda p: np.array([(p - o) @ su, (p - o) @ sv])
        room = poly(seat).buffer(-2.0); holes = [Polygon(h) for h in seat.get("holes", [])]
        cut = unary_union(holes) if holes else Polygon()
        taken, marks = [], []
        for n in order:
            d = by[n]
            if d.get("seat") != seat["name"]: continue
            po, pu, pv = (np.array(d[k], float) for k in ("origin", "u", "v"))
            xs = [x for x, y in d["outer"] if y <= 1e-6]
            a, b = local(po + pu * min(xs)), local(po + pu * max(xs))
            along = (b - a) / np.linalg.norm(b - a); side = np.array([-along[1], along[0]])
            angle = math.degrees(math.atan2(along[1], along[0]))
            angle = angle - 180 if angle > 90 else angle + 180 if angle <= -90 else angle
            line = LineString([a, b])
            mine = [h for h in holes if line.distance(h.centroid) < 1.0]
            anchors = [np.array(h.centroid.coords[0]) for h in mine] or [(a + b) / 2]  # welded-on plate: mark its centre
            for c in anchors:
                found = None
                for h in (HS, 3.5):
                    for e in (6.5, -6.5, 7.5, -7.5, 9.0, -9.0):
                        for t in (0.0, 1.0, -1.0, 2.0, -2.0):
                            ms, g = _number_mark(number[n], h, tuple(c + side * e + along * t), angle)
                            g = g.buffer(0.4)
                            if room.covers(g) and (cut.is_empty or g.distance(cut) > 0.8) and all(g.distance(q) > 0.8 for q in taken):
                                found = (ms, g); break
                        if found: break
                    if found: break
                if not found:
                    raise ValueError(f"No room on {seat['name']} to etch build-order number {number[n]} beside {n}: pass explicit etch_marks")
                taken.append(found[1]); marks += found[0]
        from base_datum import audit, etch_marks
        report = audit(spec)
        if (report.get("base") or {}).get("name") == seat["name"]:
            # seat frame is world XY, so only its origin offsets the marks
            found, missing = etch_marks(affinity.translate(poly(seat), float(o[0]), float(o[1])), report,
                                        [affinity.translate(g, float(o[0]), float(o[1])) for g in taken])
            marks += [{**m, "at": [m["at"][0] - float(o[0]), m["at"][1] - float(o[1])]} for m in found]
            seat["datum_marks"] = {"etched": [m["text"] for m in found], "no_room": missing}
        seat["etch_marks"] = marks
    return [{"number": int(number[n]), "name": n, "part_number": by[n].get("part_number"), "seat": by[n].get("seat")} for n in order]


def _outline(modelspace, geometry, layer):
    polygons = [geometry] if isinstance(geometry, Polygon) else list(getattr(geometry, "geoms", []))
    for polygon in polygons:
        if polygon.is_empty:
            continue
        modelspace.add_lwpolyline(list(polygon.exterior.coords)[:-1], close=True, dxfattribs={"layer": layer})
        for ring in polygon.interiors:
            modelspace.add_lwpolyline(list(ring.coords)[:-1], close=True, dxfattribs={"layer": layer})


def _shop_nest(plates, parameters):
    stock_w, stock_h = map(float, parameters["stock_size_mm"])
    origin_x, origin_y = map(float, parameters["usable_origin_mm"])
    usable_w, usable_h = map(float, parameters["usable_size_mm"])
    gap, margin = float(parameters["gap_mm"]), float(parameters["margin_mm"])
    step = float(parameters["strip_width_step_mm"])
    if step <= 0:
        raise ValueError("strip_width_step_mm must be positive")
    stock = box(0, 0, stock_w, stock_h)
    usable = box(origin_x, origin_y, origin_x + usable_w, origin_y + usable_h)
    if not stock.covers(usable):
        raise ValueError("The configured usable nesting zone must lie inside the physical stock")
    minimum = max(min(profile.bounds[2] - profile.bounds[0], profile.bounds[3] - profile.bounds[1]) + 2 * margin for profile in map(poly, plates))
    width = max(2 * margin, math.ceil(minimum / step) * step)
    nested = None
    while width <= usable_w + 1e-7:
        nested = pack(plates, width, usable_h, gap, margin)
        if nested:
            break
        width += step
    if not nested:
        raise ValueError("No single-sheet solution fits the configured usable zone. Use a documented multi-sheet workflow; do not omit plates or enlarge stock silently.")
    if origin_x or origin_y:
        nested = [(data, affinity.translate(profile, xoff=origin_x, yoff=origin_y), angle, [offset[0] + origin_x, offset[1] + origin_y]) for data, profile, angle, offset in nested]
    return nested, (stock_w, stock_h), (origin_x, origin_y, usable_w, usable_h), width


def _legacy_nest(plates, parameters):
    w0, w1, width_step = parameters["sheet_width_mm"]
    h0, h1, height_step = parameters["sheet_height_mm"]
    for _, width, height in sorted((w * h, w, h) for w in range(w0, w1 + 1, width_step) for h in range(h0, h1 + 1, height_step)):
        nested = pack(plates, width, height, parameters["gap_mm"], parameters["margin_mm"])
        if nested:
            return nested, (float(width), float(height)), (0.0, 0.0, float(width), float(height)), float(width)
    raise ValueError("No single-sheet solution found in the configured legacy sizes. Use a documented multi-sheet workflow; do not omit plates or enlarge stock silently.")


def nest(spec, dxf_path, only=None, thickness_mm=None):
    """only: names of the plates to put on this sheet (default all); thickness_mm: sheet thickness reported."""
    user_parameters = spec.get("nest", {})
    parameters = {**DEFAULTS, **user_parameters}
    if parameters["etch_style"] not in ("build_order", "part_numbers"):
        raise ValueError("nest.etch_style must be 'build_order' or 'part_numbers'")
    if parameters["name_labels"] is None:
        parameters["name_labels"] = parameters["etch_style"] == "part_numbers"
    plates = spec["plates"]
    fit_up = None
    if parameters["etch_style"] == "build_order":
        fit_up = build_order_marks(spec, plates, parameters, float(parameters["etch_edge_clearance_mm"]))
    if only is not None:
        plates = [d for d in plates if d["name"] in set(only)]
    if "sheet_width_mm" in user_parameters and "sheet_height_mm" in user_parameters:
        nested, stock_size, usable_data, strip_width = _legacy_nest(plates, parameters)
        legacy = True
    else:
        nested, stock_size, usable_data, strip_width = _shop_nest(plates, parameters)
        legacy = False
    stock_w, stock_h = stock_size
    origin_x, origin_y, usable_w, usable_h = usable_data
    stock = box(0, 0, stock_w, stock_h)
    usable = box(origin_x, origin_y, origin_x + usable_w, origin_y + usable_h)
    used_strip = box(origin_x, origin_y, origin_x + strip_width, origin_y + usable_h)
    clamp_exclusion = stock.difference(usable)

    doc = ezdxf.new("R2010")
    doc.units = 4
    for layer, color in (
        ("CUT", 7), ("ETCH", 3), ("STOCK_REFERENCE", 8), ("USABLE_REFERENCE", 4),
        ("CLAMP_EXCLUSION_REFERENCE", 1), ("NEST_REFERENCE", 6),
    ):
        doc.layers.new(layer, dxfattribs={"color": color})
    modelspace = doc.modelspace()
    _outline(modelspace, stock, "STOCK_REFERENCE")
    _outline(modelspace, usable, "USABLE_REFERENCE")
    if not clamp_exclusion.is_empty:
        _outline(modelspace, clamp_exclusion, "CLAMP_EXCLUSION_REFERENCE")
    _outline(modelspace, used_strip, "NEST_REFERENCE")

    expected = []
    etch_source_segments = 0
    etch_polylines = 0
    labels_inside = True
    for data, profile, angle, offset in nested:
        data["nest_rotation_degrees"], data["nest_offset"] = angle, offset
        for ring in [profile.exterior] + list(profile.interiors):
            coords = list(ring.coords)[:-1]
            modelspace.add_lwpolyline(coords, close=True, dxfattribs={"layer": "CUT"})
            expected.append(Polygon(coords))
        if parameters["name_labels"]:
            paths, source_segments, label_height, label_angle = place_label(
                data["name"], profile, float(parameters["etch_height_mm"]), float(parameters["etch_edge_clearance_mm"])
            )
        else:
            paths, source_segments, label_height, label_angle = [], 0, None, None
        label_geometry = MultiLineString(paths)
        if paths:
            labels_inside = labels_inside and profile.buffer(1e-7).covers(label_geometry)
        for path in paths:
            modelspace.add_lwpolyline(path, close=False, dxfattribs={"layer": "ETCH"})
        data["etch_height_mm"] = label_height
        data["etch_rotation_degrees"] = label_angle
        etch_source_segments += source_segments
        etch_polylines += len(paths)
        # Extra marks in plate-local coordinates: explicit etch_marks, else part numbers beside seat footprints.
        safe = profile.buffer(-float(parameters["etch_edge_clearance_mm"]))
        cosine, sine = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        marks = data.get("etch_marks")
        if marks is None and parameters["etch_style"] == "part_numbers" and parameters["seat_part_numbers"] and any(d.get("seat") == data["name"] for d in plates):
            label_local = affinity.rotate(affinity.translate(label_geometry, -offset[0], -offset[1]), -angle, origin=(0, 0))
            marks = data["etch_marks"] = seat_marks(data, plates, float(spec["thickness_mm"]), label_local, float(parameters["seat_etch_height_mm"]))
        for mark in marks or []:
            if "path" in mark:  # plain etched polyline (e.g. a leader from a number to its slot), plate-local mm
                paths, source_segments = [[tuple(map(float, q)) for q in mark["path"]]], len(mark["path"]) - 1
            else:
                paths, source_segments = stroke_text(mark["text"], float(mark["height_mm"]), mark["at"], mark.get("angle", 0))
            paths = [[(x * cosine - y * sine + offset[0], x * sine + y * cosine + offset[1]) for x, y in path] for path in paths]
            if not safe.buffer(1e-7).covers(MultiLineString(paths)):
                raise ValueError(f"Etch mark {mark.get('text', 'path')!r} on {data['name']} leaves the plate or crosses a cut")
            for path in paths:
                modelspace.add_lwpolyline(path, close=False, dxfattribs={"layer": "ETCH"})
            etch_source_segments += source_segments
            etch_polylines += len(paths)
    doc.saveas(dxf_path)

    back = ezdxf.readfile(dxf_path)
    cuts = list(back.modelspace().query('LWPOLYLINE[layer=="CUT"]'))
    etch = list(back.modelspace().query('LWPOLYLINE[layer=="ETCH"]'))
    text_entities = list(back.modelspace().query('TEXT[layer=="ETCH"]')) + list(back.modelspace().query('MTEXT[layer=="ETCH"]'))
    assert len(cuts) == len(expected) and all(entity.closed for entity in cuts)
    assert len(etch) == etch_polylines and all(not entity.closed for entity in etch) and not text_entities
    error = max(Polygon([(vertex[0], vertex[1]) for vertex in entity.get_points()]).symmetric_difference(profile).area for entity, profile in zip(cuts, expected))
    assert error < 1e-5 and back.units == 4
    inside = all(usable.buffer(1e-4).covers(profile) for _, profile, _, _ in nested)
    distances = [a.distance(b) for index, (_, a, _, _) in enumerate(nested) for _, b, _, _ in nested[index + 1:]]
    min_gap = min(distances) if distances else None   # one plate on the sheet: no gap to measure
    plate_area = sum(poly(data).area for data in plates)
    remnant_width = max(0.0, usable_w - strip_width)
    strip_area = strip_width * usable_h
    status = "pass" if inside and labels_inside and (min_gap is None or min_gap >= float(parameters["gap_mm"]) - 1e-3) else "fail"
    return {
        "plate_count": len(plates),
        "sheet_mm": [stock_w, stock_h],
        "physical_sheet_mm": [stock_w, stock_h],
        "usable_origin_mm": [origin_x, origin_y],
        "usable_size_mm": [usable_w, usable_h],
        "used_strip_mm": [strip_width, usable_h],
        "clamp_exclusion_area_mm2": round(clamp_exclusion.area, 3),
        "largest_rectangular_remnant_mm": [remnant_width, usable_h],
        "thickness_mm": spec["thickness_mm"] if thickness_mm is None else thickness_mm,
        "plates": [d["name"] for d in plates],
        "area_utilization_percent": round(100 * plate_area / strip_area, 1),
        "strip_utilization_percent": round(100 * plate_area / strip_area, 1),
        "usable_sheet_utilization_percent": round(100 * plate_area / usable.area, 1),
        "physical_sheet_utilization_percent": round(100 * plate_area / stock.area, 1),
        "min_gap_mm": min_gap,
        "gap_limit_mm": float(parameters["gap_mm"]),
        "margin_mm": float(parameters["margin_mm"]),
        "inside_margin": inside,
        "closed_cut_contours": len(cuts),
        "etch_labels": len(plates) if parameters["name_labels"] else 0,
        "etch_style": parameters["etch_style"],
        "build_order": fit_up,
        "datum_marks": next((d["datum_marks"] for d in spec["plates"] if d.get("datum_marks")), None),
        "etch_polylines": len(etch),
        "etch_source_segments": etch_source_segments,
        "etch_text_entities": len(text_entities),
        "etch_labels_inside_profiles": labels_inside,
        "legacy_stock_search": legacy,
        "dxf_units": "mm",
        "dxf_roundtrip_max_area_error_mm2": error,
        "status": status,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", help="spec whose plates are final (for example, build.py output)")
    parser.add_argument("dxf")
    parser.add_argument("report")
    args = parser.parse_args()
    report = nest(load_spec(args.spec), Path(args.dxf))
    write_json(args.report, report)
    print(report)


if __name__ == "__main__":
    main()

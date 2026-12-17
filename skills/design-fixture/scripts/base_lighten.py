#!/usr/bin/env python3
"""Smallest practical laser-cut base: trimmed round what stands on it, then rounded cutouts in what is left.

Trim: a plain rectangular base is pulled in on all four sides and its empty corners are cut away. The B and C edges
stay straight (at least 60 % of each side), square, whole mm from their datums, and still meet at a solid corner.
A base drawn in any other shape is taken as deliberate and only gets cutouts. "base_trim": false turns trimming off.

Kept solid: a rim (so the B and C reference edges stay straight and stiff), webs between cutouts, and the steel round
every upright, tab slot, stacked plate, base-mounted clamp, pin, and datum or gauge point on the base face.
base_stiffness.py picks how far this may go; weld distortion is not calculated.  "base_lighten": false in the spec turns it off.
"""
from __future__ import annotations

import copy
import math

import numpy as np
from shapely.affinity import translate
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

RIM, WEB, UPRIGHT, HOLE, POINT = 20.0, 25.0, 15.0, 10.0, 20.0
MIN_SIDE, MAX_SIDE, CORNER, GRID = 30.0, 180.0, 8.0, 5.0
MAX_WINDOWS = 12
KEEP_EDGE, NECK, MIN_NOTCH, NOTCH_AREA = 0.6, 30.0, 20.0, 1500.0
SPARE = 30.0            # base further than this past the last thing standing on it is reported as spare
DENSITY = 7.85e-6


def seat_plate(spec):
    from fixture_common import seat_names
    seats = seat_names(spec)
    return next((d for d in spec['plates'] if d['name'] in seats), None)


def keep_out(spec, seat):
    """Seat-local geometry that must stay solid, already grown by its clearance, and the bare footprints."""
    from fixture_common import poly, world_xy
    ox, oy = map(float, seat['origin'][:2]); T = float(spec['thickness_mm'])
    local = lambda g: translate(g, -ox, -oy)
    solid, feet = [], []
    for d in spec['plates']:
        if d.get('seat') == seat['name']:
            xs = [x for x, y in d['outer'] if y <= 1e-6]
            feet.append(local(world_xy(d, box(min(xs), -T / 2, max(xs), T / 2)))); solid.append(feet[-1].buffer(UPRIGHT))
        elif d.get('rests_on') == seat['name']:
            feet.append(local(translate(poly(d), *map(float, d['origin'][:2])))); solid.append(feet[-1].buffer(HOLE))
    for h in seat.get('holes', []):
        solid.append(Polygon(h).buffer(HOLE))
    for c in spec.get('clamps', []):
        if c.get('mount_plate') == seat['name']:
            # footprint is 60 x 50 behind the pad; cover it whichever way the arm points
            arm = np.array(c['arm_direction'][:2], float); arm = arm / max(np.linalg.norm(arm), 1e-9)
            p = np.array(c['contact'][:2], float) - arm * 70
            feet.append(local(Point(p).buffer(40))); solid.append(feet[-1].buffer(HOLE))
    points = [c['contact'] for c in spec.get('contacts', []) if c.get('rib') == seat['name']]
    points += [b['point'] for b in spec.get('pin_bearings', [])]
    points += [b['point_mm'] for b in (spec.get('inspection') or {}).get('pin_bearings', [])]
    points += [s['point_mm'] for f in (spec.get('inspection') or {}).get('flanges', []) for s in f.get('checks', [])
               if seat['name'] in (s.get('rib'), s.get('body'), s.get('fixture_shape')) and s.get('point_mm')]
    for b in pin_boxes(spec, seat):             # pins, bushes and carriers modelled in the placed STEP and reaching the base
        feet.append(local(box(b[0], b[1], b[3], b[4]))); solid.append(feet[-1].buffer(POINT))
    for p in points:
        feet.append(local(Point(p[:2]))); solid.append(feet[-1].buffer(POINT))
    return unary_union(solid), feet


def pin_boxes(spec, seat):
    if not spec.get('_dir') or not (spec.get('workpiece') or {}).get('placed_step'): return []
    from export_step import read_step
    from fixture_common import spec_path, top_face_z
    from verify import bbox
    top = top_face_z(spec, seat)
    boxes = [bbox(s) for n, s in read_step(spec_path(spec, spec['workpiece']['placed_step'])).items()
             if n.split('/')[-1].startswith(('REF_PIN_', 'REF_BUSH_', 'REF_CARRIER_'))]
    return [b for b in boxes if b[2] < top + 1.0]


def largest(free, bounds):
    """Biggest axis-aligned rectangle of free grid cells (histogram method), each side up to MAX_SIDE."""
    x0, y0, _, _ = bounds; ny, nx = free.shape; cap = int(MAX_SIDE // GRID)
    best, heights = (0, None), np.zeros(nx, int)
    for j in range(ny):
        heights = np.where(free[j], heights + 1, 0)
        for i in range(nx):
            h = cap
            for k in range(i, min(i + cap, nx)):
                h = min(h, int(heights[k]))
                if h * GRID < MIN_SIDE: break
                w = k - i + 1
                if w * GRID >= MIN_SIDE and w * h > best[0]:
                    best = (w * h, (x0 + i * GRID, y0 + (j + 1 - h) * GRID, x0 + (k + 1) * GRID, y0 + (j + 1) * GRID))
    return best[1]


def windows(outline, solid):
    from shapely import contains_xy, prepare
    room = outline.buffer(-RIM, join_style=2).difference(solid); out = []
    if room.is_empty: return out
    # cutouts line up with the base's own longest edge, so a turned base still gets square ones
    pts = np.array(outline.exterior.coords); seg = np.diff(pts, axis=0); d = seg[np.argmax(np.linalg.norm(seg, axis=1))]
    from shapely.affinity import rotate
    turn = math.degrees(math.atan2(d[1], d[0])) % 90
    turn = 0.0 if min(turn, 90 - turn) < 1e-6 else turn
    work = rotate(room, -turn, origin=(0, 0))
    while len(out) < MAX_WINDOWS and not work.is_empty:
        b = work.bounds; nx, ny = int((b[2] - b[0]) // GRID), int((b[3] - b[1]) // GRID)
        if min(nx, ny) < 1: break
        prepare(work); X, Y = np.meshgrid(b[0] + GRID * np.arange(nx + 1), b[1] + GRID * np.arange(ny + 1))
        node = contains_xy(work.buffer(1e-6), X, Y)
        hit = largest(node[:-1, :-1] & node[1:, :-1] & node[:-1, 1:] & node[1:, 1:], b)
        if hit is None: break
        rect = box(*hit)
        if work.buffer(1e-6).covers(rect):
            out.append(rotate(rect.buffer(-CORNER).buffer(CORNER, quad_segs=4), turn, origin=(0, 0)))
        work = work.difference(rect.buffer(WEB, join_style=2))
    return out


def trim(spec, seat, solid):
    """New outline (seat-local) trimmed to the keep-out geometry, or (None, why)."""
    import base_datum
    if not spec.get('base_trim', True): return None, 'turned off (base_trim: false)'
    ref = base_datum.reference(spec); b, c = ref['B'], ref['C']
    if not b or not c: return None, 'needs a B and a C datum first'
    nb, nc = np.array(b['normal'], float), np.array(c['normal'], float)
    if abs(nb[2]) > 1e-4 or abs(nc[2]) > 1e-4 or abs(nb @ nc) > 1e-4: return None, 'B and C are not square to each other and the base'
    outline = Polygon(seat['outer'])
    if outline.area < 0.999 * outline.minimum_rotated_rectangle.area: return None, 'base outline was drawn to shape'
    if solid.is_empty: return None, 'nothing stands on the base yet'
    o = np.array(seat['origin'][:2], float)
    # datum frame: s from edge C, t from edge B, both growing into the base
    S, T = nc[:2] / np.linalg.norm(nc[:2]), nb[:2] / np.linalg.norm(nb[:2])
    from shapely.affinity import affine_transform
    M = np.array([S, T]); inv = np.linalg.inv(M)
    fwd = lambda g: affine_transform(g, [M[0, 0], M[0, 1], M[1, 0], M[1, 1], 0, 0])
    back = lambda g: affine_transform(g, [inv[0, 0], inv[0, 1], inv[1, 0], inv[1, 1], 0, 0])
    work, old = fwd(solid), fwd(outline).bounds
    at = [float((np.array(d['point']) - o) @ n) for d, n in ((c, S), (b, T))]
    x0, y0, x1, y1 = work.bounds
    x0, y0 = at[0] - math.ceil(at[0] - x0 - 1e-6), at[1] - math.ceil(at[1] - y0 - 1e-6)
    # never grow the base; an edge already closer in stays where it is
    x0, y0, x1, y1 = max(x0, old[0]), max(y0, old[1]), min(x1, old[2]), min(y1, old[3])
    W, D = x1 - x0, y1 - y0; shape = box(x0, y0, x1, y1)
    def notch(sx, sy):
        cx, cy = (x1 if sx else x0), (y1 if sy else y0)
        # cutting this corner must leave KEEP_EDGE of edge C (s = x0) and of edge B (t = y0)
        wmax = W * (1 - KEEP_EDGE) if not sy else W - NECK
        dmax = D * (1 - KEEP_EDGE) if not sx else D - NECK
        best = (0.0, None); a = MIN_NOTCH
        while a <= wmax + 1e-9:
            lo, hi = 0, int(dmax // GRID)
            rect = lambda n: box(*sorted((cx, cx - a if sx else cx + a)), *[0, 0]) if n == 0 else box(
                min(cx, cx - a if sx else cx + a), min(cy, cy - n * GRID if sy else cy + n * GRID),
                max(cx, cx - a if sx else cx + a), max(cy, cy - n * GRID if sy else cy + n * GRID))
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if rect(mid).intersection(work).area < 1e-6: lo = mid
                else: hi = mid - 1
            if lo * GRID >= MIN_NOTCH and a * lo * GRID > best[0]: best = (a * lo * GRID, rect(lo))
            a += GRID
        return best
    for _, sx, sy in sorted(((notch(*k)[0], *k) for k in ((1, 1), (0, 1), (1, 0))), reverse=True):
        area, rect = notch(sx, sy)
        if rect is None or area < NOTCH_AREA: continue
        cut = shape.difference(rect)
        if cut.geom_type == 'Polygon' and cut.buffer(-NECK / 2 + 0.1).geom_type == 'Polygon': shape = cut
    shape = shape.buffer(CORNER, join_style=2).buffer(-CORNER, quad_segs=4)      # rounds inside corners only: adds steel, never removes it
    out = back(shape.simplify(0.01))
    if out.geom_type != 'Polygon' or not out.buffer(1e-3).covers(solid.intersection(outline)): return None, 'no safe trimmed shape found'
    return out, 'trimmed'


def lighten(spec, cutouts=True):
    """Smallest, lightest base that is still stiff enough: trimmed + cutouts, trimmed solid, drawn size + cutouts, drawn solid."""
    from base_stiffness import measure
    seat = seat_plate(spec)
    if seat is None or (spec.get('base_datum') or {}).get('bolted'): return apply(spec, cutouts, True)
    start, first = copy.deepcopy(seat), None
    for shaped in (True, False):
        for cut in ((True, False) if cutouts else (False,)):
            seat.clear(); seat.update(copy.deepcopy(start)); report = apply(spec, cut, shaped)
            report['stiff_enough'] = all(r['ok'] for r in measure(spec, seat))
            if first is None: first = (copy.deepcopy(seat), report)
            if report['stiff_enough']:
                if not shaped: report['trim'] = 'full size kept for stiffness'
                if cutouts and not cut and spec.get('base_lighten', True): report['cutouts_note'] = 'left out for stiffness'
                return report
    seat.clear(); seat.update(first[0])        # nothing passes on shape alone: the stiffness check says what to add
    return first[1]


def apply(spec, cutouts, shaped):
    """Adds the cutouts to the seat plate (also listed in seat['windows']) and returns weights and spare base."""
    seat = seat_plate(spec)
    if seat is None:
        return {'status': 'not_applicable', 'windows': 0, 'spare_mm': {}}
    from fixture_common import plate_thickness, poly
    old = [Polygon(w) for w in seat.pop('windows', [])]
    if old: seat['holes'] = [h for h in seat['holes'] if not any(Polygon(h).symmetric_difference(w).area < 1e-3 for w in old)]
    solid, feet = keep_out(spec, seat)
    kg = lambda: round(poly(seat).area * plate_thickness(spec, seat) * DENSITY, 2)
    before, drawn = kg(), Polygon(seat['outer'])
    shape, why = trim(spec, seat, solid) if shaped else (None, 'drawn size')
    if shape is not None and shape.area < drawn.area - 1.0:
        seat['outer'] = [[round(float(x), 4) + 0.0, round(float(y), 4) + 0.0] for x, y in list(shape.exterior.coords)[:-1]]
    outline = Polygon(seat['outer'])
    found = windows(outline, solid) if cutouts and spec.get('base_lighten', True) else []
    rings = [[[round(float(x), 4), round(float(y), 4)] for x, y in list(g.exterior.coords)[:-1]] for g in found]
    seat['holes'] = list(seat.get('holes', [])) + rings
    if rings: seat['windows'] = rings
    if 'area_mm2' in seat: seat['area_mm2'] = poly(seat).area
    x0, y0, x1, y1 = outline.bounds; spare = {}
    if feet:
        a0, b0, a1, b1 = unary_union(feet).bounds
        for side, gap in (('-X', a0 - x0), ('+X', x1 - a1), ('-Y', b0 - y0), ('+Y', y1 - b1)):
            if gap > SPARE: spare[side] = round(gap)
    return {'status': 'pass', 'windows': len(rings), 'trim': why, 'plan_area_saved_percent': round(100 * (1 - outline.area / drawn.area)), 'base_kg_before': before, 'base_kg': kg(), 'size_mm': [round(x1 - x0, 1), round(y1 - y0, 1)],
            'spare_mm': spare, 'scope': 'weld distortion is a trial check'}

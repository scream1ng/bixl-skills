#!/usr/bin/env python3
"""Multi-station base (robot cell): repeat one verified station on a trimmed, lightened base.

Input is the station's built spec (concept `evaluated-spec.json` or build output) whose seat plate holds the
tab slots. Default mount (`--mount subplate`): the base fills one 700 mm half of the robot sub-plate
(references/hardware/robot-subplate.json): 696 mm long, Ø6.6 holes on that half's six M6 holes, two Ø8 H7 dowel
holes (laser pilot, ream after welding), notched clear of the M10 hold-down heads + Allen-key zone, and no
upright or tab slot inside an M6 key zone. One base fits either half. `--mount corner` keeps the old trimmed base
with corner bolt slots. The base is then lightened with rounded windows wherever no upright stands (>= --window-clear from every upright,
>= 5 mm from every tab slot). The middle windows between rows double as hand holds.

Writes BASE.dxf (CUT layer, mm), BASE.svg (top view) and BASE.json (size, weight, slot/window list).
Usage:
  base_half.py evaluated-spec.json OUTDIR --cols 4 --rows 2 --pitch 170 --row-spacing 290 --thickness 10
"""
from __future__ import annotations
import argparse, json, math, sys
from pathlib import Path
import numpy as np
from shapely.geometry import Polygon, Point, box
from shapely.affinity import translate
from shapely.ops import unary_union
import ezdxf

STEEL = 7.85e-6  # kg/mm3
SUBPLATE = json.loads((Path(__file__).resolve().parent.parent / 'references/hardware/robot-subplate.json').read_text())


def subplate_layout(sub, env_w, env_h, front, rear, dowels):
    """Base outline, bolt/dowel holes and station placement on one half (half-local mm: x along, y from loading edge)."""
    b, mh, hd, dw = sub['base'], sub['mount_holes'], sub['hold_down_bolts'], sub['dowels']
    L, xi, half = b['length_mm'], b['x_inset_mm'], sub['half_length_mm']
    if env_w > L - 2 * front:
        raise ValueError(f'stations span {env_w:.0f} mm; one half takes at most {L - 2 * front:.0f} mm: fewer --cols or a smaller --pitch')
    yc = sub['size_mm'][1] / 2
    y0 = math.floor(min(yc - env_h / 2 - front, min(mh['y_mm']) - b['y_margin_mm']))   # whole-mm depth: either long edge can be B
    y1 = math.ceil(max(yc + env_h / 2 + rear, max(mh['y_mm']) + b['y_margin_mm']))
    if y0 < 0 or y1 > sub['size_mm'][1]:
        raise ValueError(f'stations need {y1 - y0:.0f} mm across; the sub-plate is {sub["size_mm"][1]} mm')
    loc = lambda x, y: (x - xi, y - y0)
    keys = [loc(x, y) for x in sorted({c[0] % half for c in hd['centres_mm']}) for y in sorted({c[1] for c in hd['centres_mm']})]
    keys = sorted(set(keys) | {(L - x, y) for x, y in keys})          # mirror so one base fits both halves
    outline = box(0, 0, L, y1 - y0).difference(unary_union([Point(k).buffer(hd['key_zone_dia_mm'] / 2, quad_segs=16) for k in keys]))
    bolts = [Point(loc(x, y)).buffer(mh['base_clearance_hole_dia_mm'] / 2, quad_segs=16) for x in mh['per_half_x_mm'] for y in mh['y_mm']]
    dws = [Point(loc(*dw['per_half_mm'][k])).buffer(dw['base_laser_pilot_dia_mm'] / 2, quad_segs=16) for k in ('round', 'slot')] if dowels else []
    return {'outline': outline, 'bolts': bolts, 'dowels': dws, 'keys': keys, 'origin': (xi, y0), 'W': L, 'D': y1 - y0,
            'station_centre': (L / 2, yc - y0)}


def uprights(spec):
    fp = []
    for p in spec['plates']:
        if not p.get('seat'):
            continue
        us = [q[0] for q in p['outer'] if q[1] < 1]
        o, u = np.array(p['origin'], float), np.array(p['u'], float)
        a, b = o + u * min(us), o + u * max(us)
        fp.append(Polygon([(a[0], a[1]), (b[0], b[1]), (b[0] + 1e-3, b[1] + 1e-3), (a[0] + 1e-3, a[1] + 1e-3)]).buffer(2.5, cap_style=2))
    return fp


def whole_datums(spec, sx, sy):
    """Nudge the stations (under 1 mm) so the first station's B and C datums are whole mm from the base edges."""
    import base_datum
    ref = base_datum.reference(spec)
    for d in (ref['B'], ref['C']):
        if not d: continue
        i = next((i for i in (0, 1) if abs(abs(d['normal'][i]) - 1) < 1e-4), None)
        if i == 0: sx += round(d['point'][0] + sx) - (d['point'][0] + sx)
        if i == 1: sy += round(d['point'][1] + sy) - (d['point'][1] + sy)
    return sx, sy


def datum_edges(spec, res):
    """B/C sizes of every station from the finished base edges, for etching and the setting-out sheet."""
    import base_datum
    ref, rows = base_datum.reference(spec), []
    sx, sy = res['shift']
    for k, (dx, dy) in enumerate(res['offsets'], 1):
        row = {'station': k}
        for key in 'BC':
            d = ref[key]
            if not d: continue
            e = base_datum.check_edge(res['outline'], {**d, 'point': [d['point'][0] + dx + sx, d['point'][1] + dy + sy]})
            row[key] = {'offset_mm': e.get('offset_mm'), 'straight_mm': round(e.get('straight_mm', 0), 1), 'status': e['status'], 'reason': e['reason'],
                        'out': e.get('out'), 'ends': e.get('ends')}
        rows.append(row)
    return rows


def slot(cx, cy, L, w):
    return box(cx - L / 2 + w / 2, cy - w / 2, cx + L / 2 - w / 2, cy + w / 2).union(
        Point(cx - L / 2 + w / 2, cy).buffer(w / 2, quad_segs=16)).union(Point(cx + L / 2 - w / 2, cy).buffer(w / 2, quad_segs=16))


def build(spec, cols, rows, pitch, row_spacing, thickness=10.0, front=20.0, rear=25.0, slot_size=(30.0, 14.0),
          window_clear=15.0, windows=True, mount='corner', dowels=True, sub=SUBPLATE, shift=(0.0, 0.0)):
    seat = next(p for p in spec['plates'] if p['name'] in {q.get('seat') for q in spec['plates']})
    sb = Polygon(seat['outer'])
    light = [Polygon(w) for w in seat.get('windows', [])]      # the station's own cutouts: this base cuts its own
    slots = [h for h in seat['holes'] if not any(Polygon(h).symmetric_difference(w).area < 1e-3 for w in light)]
    xs = [(-(cols - 1) / 2 + i) * pitch for i in range(cols)]
    offs = [(x, r * row_spacing) for r in range(rows) for x in xs]
    env = unary_union([translate(sb, dx, dy) for dx, dy in offs]).envelope
    ox0, oy0, ox1, oy1 = env.bounds
    sp = None
    if mount == 'subplate':
        sp = subplate_layout(sub, ox1 - ox0 + 2 * abs(shift[0]), oy1 - oy0 + 2 * abs(shift[1]), front, rear, dowels)
        W, D = sp['W'], sp['D']
        sx, sy = sp['station_centre'][0] - (ox0 + ox1) / 2 + shift[0], sp['station_centre'][1] - (oy0 + oy1) / 2 + shift[1]
        outline = sp['outline']
        sx, sy = whole_datums(spec, sx, sy)
    else:
        sx, sy = -ox0, -oy0 + front
        W, D = ox1 - ox0, oy1 - oy0 + front + rear
        outline = box(0, 0, W, D)
    holes = [translate(Polygon(h), dx + sx, dy + sy) for dx, dy in offs for h in slots]
    fp = [translate(g, dx + sx, dy + sy) for dx, dy in offs for g in uprights(spec)]
    if sp:
        mount = sp['bolts'] + sp['dowels']
        kz = sub['mount_holes']['key_zone_dia_mm'] / 2
        for i, m in enumerate(sp['bolts']):
            c = m.centroid
            if any(c.distance(g) < kz for g in fp) or any(c.distance(h) < kz for h in holes):
                raise ValueError(f'an upright or tab slot sits in the Allen-key zone of M6 bolt {i + 1} at base '
                                 f'({c.x:.0f}, {c.y:.0f}); move the stations with --shift X Y or change --pitch/--row-spacing')
        for m in sp['dowels']:
            if any(m.distance(g) < 5 for g in fp + holes):
                raise ValueError(f'an upright or tab slot is within 5 mm of the dowel hole at base ({m.centroid.x:.0f}, {m.centroid.y:.0f}); '
                                 'move the stations with --shift X Y')
        for g in fp + holes:
            if not outline.buffer(-1).covers(g):
                raise ValueError('a station upright or tab slot runs into an M10 hold-down key zone or off the base')
    else:
        L, w = slot_size
        mount = [slot(L, front * 0.75, L, w), slot(W - L, front * 0.75, L, w), slot(L, D - front * 0.75, L, w), slot(W - L, D - front * 0.75, L, w)]
        for m in mount:
            if min(m.distance(f) for f in fp) < w / 2 + 3 or min(m.distance(h) for h in holes) < 5:
                raise ValueError('corner bolt slot too close to the fixture; increase --front/--rear')
    win = []
    if windows:
        rnd = lambda g: g.buffer(-6).buffer(6)
        used = unary_union([g.buffer(window_clear) for g in fp] + [h.buffer(5) for h in holes])
        frame = outline.buffer(-15)
        cols_x = [x + sx for x in xs]
        cand = []
        U = unary_union(uprights(spec)); ux0, uy0, ux1, uy1 = U.bounds
        for r in range(rows):  # between station columns
            yo = r * row_spacing + sy
            for i in range(cols - 1):
                cand.append(box(cols_x[i] + ux1 + window_clear, yo + uy0 + window_clear,
                                cols_x[i + 1] + ux0 - window_clear, yo + uy1 - window_clear))
        for r in range(rows - 1):  # between rows (hand holds)
            ya, yb = r * row_spacing + sy + uy1 + window_clear, (r + 1) * row_spacing + sy + uy0 - window_clear
            for c in cols_x:
                cand.append(box(c - pitch / 2 + 12.5, ya, c + pitch / 2 - 12.5, yb))
        for c in cand:  # shrink each rectangle until clear; keep >= 25 mm webs between windows
            x0, y0, x1, y1 = c.bounds
            if x1 - x0 < 25 or y1 - y0 < 25:
                continue
            for k in np.arange(0, min(x1 - x0, y1 - y0) / 2 - 12, 1.0):
                g = box(x0 + k, y0 + k, x1 - k, y1 - k)
                if (not g.intersects(used) and frame.covers(g) and all(g.distance(m) > 10 for m in mount)
                        and all(g.distance(o) >= 25 for o in win)):
                    break
            else:
                continue
            g = rnd(g)
            if g.area > 1500 and min(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1]) >= 25:
                win.append(g)
    cuts = holes + mount + win
    area = outline.area - sum(g.area for g in cuts)
    sub_rep = None
    if sp:
        T = thickness
        sub_rep = {"half_origin_mm": [round(v, 2) for v in sp['origin']], "m6_holes": len(sp['bolts']),
                   "bolt": f"M6 x {int(T + 15)} socket head (base {T:g} + 15 mm into the 20 mm sub-plate)",
                   "dowel_holes": len(sp['dowels']),
                   "dowel_note": sub['dowels']['pilot_note'] if sp['dowels'] else 'no dowel holes (--no-dowels)',
                   "m10_key_zones_local": sp['keys']}
    res = {"outline": outline, "subplate": sub_rep, "W": W, "D": D, "thickness": thickness, "holes": holes, "mount": mount, "windows": win, "offsets": offs,
            "shift": (sx, sy), "weight_kg": area * thickness * STEEL, "stations": len(offs), "seat_outline": sb}
    res['datum_edges'] = datum_edges(spec, res)
    return res


def write(res, out, name='BASE'):
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    W, D = res['W'], res['D']
    doc = ezdxf.new('R2010'); doc.units = 4; doc.layers.add('CUT', color=7)
    msp = doc.modelspace()
    msp.add_lwpolyline(list(res['outline'].exterior.coords)[:-1], close=True, dxfattribs={'layer': 'CUT'})
    for g in res['holes'] + res['mount'] + res['windows']:
        msp.add_lwpolyline(list(g.exterior.coords)[:-1], close=True, dxfattribs={'layer': 'CUT'})
    etched = []
    first = (res.get('datum_edges') or [{}])[0]
    if 'B' in first and 'C' in first:            # station 1 sizes beside the two reference edges
        from base_datum import etch_marks
        from nest_dxf import stroke_text
        solid = Polygon(res['outline'].exterior.coords, [list(g.exterior.coords) for g in res['holes'] + res['mount'] + res['windows']])
        marks, _ = etch_marks(solid, {'items': {'secondary': first['B'], 'tertiary': first['C']}})
        doc.layers.add('ETCH', color=3)
        for m in marks:
            etched.append(m['text'])
            for path in stroke_text(m['text'], m['height_mm'], m['at'], m['angle'])[0]:
                msp.add_lwpolyline(path, close=False, dxfattribs={'layer': 'ETCH'})
    doc.saveas(out / f'{name}.dxf')
    k, pad = 1.2, 60
    P = lambda x, y: f'{pad + x * k:.1f},{pad + (D - y) * k:.1f}'
    poly = lambda g, a: f'<polygon points="{" ".join(P(*c) for c in list(g.exterior.coords)[:-1])}" {a}/>'
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W * k + 2 * pad:.0f} {D * k + 2 * pad + 40:.0f}" font-family="Arial" font-size="13">',
         '<rect width="100%" height="100%" fill="white"/>', poly(res['outline'], 'fill="#e8edf2" stroke="#1d2733" stroke-width="1.5"')]
    sx, sy = res['shift']
    for dx, dy in res['offsets']:
        s.append(poly(translate(res['seat_outline'], dx + sx, dy + sy), 'fill="none" stroke="#9aa7b4" stroke-dasharray="4 3"'))
    s += [poly(g, 'fill="#1d2733"') for g in res['holes']] + [poly(g, 'fill="#c0392b"') for g in res['mount'] + res['windows']]
    s.append(f'<text x="{pad + W * k / 2:.0f}" y="{pad - 20}" text-anchor="middle">{W:.0f}</text>')
    s.append(f'<text x="{pad - 12}" y="{pad + D * k / 2:.0f}" text-anchor="end">{D:.0f}</text>')
    s.append(f'<text x="{pad + W * k / 2:.0f}" y="{pad + D * k + 30:.0f}" text-anchor="middle">Operator + robot edge</text>')
    s.append(f'<text x="{pad}" y="{pad + D * k + 58:.0f}" font-size="12">Black: tab slots. Red: {"M6 bolt holes, dowel pilots" if res["subplate"] else "corner bolt slots"} + lightening windows. {res["thickness"]:g} mm, {res["weight_kg"]:.1f} kg</text></svg>')
    (out / f'{name}.svg').write_text('\n'.join(s))
    rep = {"size_mm": [round(W, 1), round(D, 1), res['thickness']], "weight_kg": round(res['weight_kg'], 1),
           "stations": res['stations'], "tab_slots": len(res['holes']), "corner_slots": 0 if res['subplate'] else len(res['mount']),
           "subplate": res['subplate'],
           "windows": [[round(v, 1) for v in g.bounds] for g in res['windows']], "station_offsets_mm": res['offsets'],
           "datum_edges": [{k: ({'offset_mm': v['offset_mm'], 'status': v['status'], 'reason': v['reason']} if isinstance(v, dict) else v)
                            for k, v in row.items()} for row in res.get('datum_edges', [])], "datum_etched": etched,
           "base_origin_shift_mm": res['shift'], "dxf": f'{name}.dxf'}
    (out / f'{name}.json').write_text(json.dumps(rep, indent=1))
    return rep


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('spec'); ap.add_argument('out')
    ap.add_argument('--cols', type=int, required=True); ap.add_argument('--rows', type=int, default=1)
    ap.add_argument('--pitch', type=float, required=True); ap.add_argument('--row-spacing', type=float, default=0.0)
    ap.add_argument('--thickness', type=float, default=10.0)
    ap.add_argument('--front', type=float, default=20.0); ap.add_argument('--rear', type=float, default=25.0)
    ap.add_argument('--no-windows', action='store_true'); ap.add_argument('--name', default='BASE')
    ap.add_argument('--mount', choices=['subplate', 'corner'], default='subplate',
                    help='subplate: one half of the robot sub-plate (default); corner: old corner bolt slots')
    ap.add_argument('--no-dowels', action='store_true', help='leave out the two Ø8 H7 dowel holes')
    ap.add_argument('--shift', type=float, nargs=2, default=[0.0, 0.0], metavar=('X', 'Y'),
                    help='move the stations off the base centre (subplate mount), e.g. to clear a bolt or dowel')
    a = ap.parse_args()
    spec = json.loads(Path(a.spec).read_text())
    res = build(spec, a.cols, a.rows, a.pitch, a.row_spacing, a.thickness, a.front, a.rear, windows=not a.no_windows,
                mount=a.mount, dowels=not a.no_dowels, shift=tuple(a.shift))
    rep = write(res, a.out, a.name)
    print(f"base {rep['size_mm'][0]} x {rep['size_mm'][1]} x {rep['size_mm'][2]} mm, {rep['weight_kg']} kg, {rep['stations']} stations, {len(rep['windows'])} windows")
    for row in rep['datum_edges']:
        print(f"station {row['station']}: " + ', '.join(f"{k} {row[k]['offset_mm']:g} mm ({row[k]['status']})" for k in 'BC' if k in row))


if __name__ == '__main__':
    main()

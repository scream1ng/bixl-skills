#!/usr/bin/env python3
"""Base plate built off the part's datums, so the fixture can be set out on a marking-out table.

Primary (A) face parallel to the table, at a whole-millimetre height. One straight base edge parallel to the
secondary (B) plane and a second one, square to it, parallel to the tertiary (C) plane, each a whole-millimetre
offset away (to the pin centre when a hole or slot is the datum). Nothing overhangs those two edges or hangs below
the base. Nominal CAD only: laser-cut edges are for setting up; acceptance is measured from the A pads and B/C stops.

  base_datum.py evaluated-spec.json [concept.step]            check (exit 1 on a fail)
  base_datum.py spec.json [assembly.step] --sheet OUT.html    printable setting-out sheet
"""
from __future__ import annotations

import argparse
import html
import json
import math
import sys
from pathlib import Path

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

TOL_MM, WHOLE_MM, PARALLEL = 0.01, 0.01, 1e-4
MIN_EDGE_SHARE = 0.5          # continuous straight length / base extent along that edge
MAX_EDGE_KG = 15.0            # heavier fixtures stay flat and are checked with a square
PLAN_CLEAR_MM = 15.0          # datum review, before a base exists: base edge at least this far outside the part
DENSITY = {'steel': 7.85e-6, 'printed': 1.24e-6}
ITEMS = ('primary', 'secondary', 'tertiary', 'overhang', 'underside', 'stability')
TIP_MM = 10.0                 # loaded centre of gravity at least this far inside the base's footprint
leaf = lambda n: n.split('/')[-1]


def num(v):
    return f'{round(float(v), 2):g}'


def settings(spec):
    cfg = spec.get('base_datum') or {}
    if cfg.get('method') not in (None, 'on_edge', 'flat'):
        raise ValueError("base_datum.method must be 'on_edge' or 'flat'")
    for key in ('max_edge_kg', 'limit_mm'):
        v = cfg.get(key)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0):
            raise ValueError(f'base_datum.{key} must be a positive number')
    return cfg


def waivers(spec):
    out = {}
    for w in spec.get('base_datum_waivers', []):
        if w.get('item') not in ITEMS or not str(w.get('user_quote') or '').strip():
            raise ValueError(f"base_datum_waivers needs an item ({', '.join(ITEMS)}) and the user's own words in user_quote")
        out[w['item']] = w['user_quote']
    return out


def reference(spec):
    """Datum planes/centres of the reference part: the named one, else the part carrying the first A point."""
    from assembly_locating import fixed
    contacts = [c for c in spec.get('contacts', []) if fixed(c)]
    role = lambda r: [c for c in contacts if str(c.get('role', '')).lower() == r and c.get('part') == part]
    part = settings(spec).get('part') or next((c.get('part') for c in contacts if str(c.get('role', '')).lower() == 'primary'), None)
    out = {'part': part, 'A': None, 'B': None, 'C': None}
    if part is None:
        return out
    if part not in {c.get('part') for c in contacts}:
        raise ValueError(f'base_datum.part {part!r} has no fixed contacts')
    a = role('primary')
    if a:
        out['A'] = {'ids': [c['name'] for c in a], 'normals': [list(map(float, c['normal'])) for c in a],
                    'z': [float(c['contact'][2]) for c in a]}
    rows = {p['id']: p for p in spec.get('pin_locators', [])}
    declared = [{'pin': b.get('pin'), 'point': b['point'], 'axis': b['axis']} for b in spec.get('pin_bearings', [])]
    for b in (spec.get('inspection') or {}).get('pin_bearings', []):
        declared.append({'pin': b.get('id'), 'point': b['point_mm'], 'axis': [0, 0, 1], 'round': len(b.get('directions', [])) == 2,
                         'part': b.get('part')})
    pins = []
    for b in declared:
        row = rows.get(b['pin'], {})
        if abs(abs(float(b['axis'][2])) - 1) > PARALLEL or row.get('part', b.get('part', part)) != part:
            continue
        pins.append({'id': b['pin'], 'point': np.array(b['point'], float)[:2],
                     'round': b.get('round', row.get('type', 'round') == 'round')})

    def at(c):
        """Datum point of a side contact: the pin centre when the contact is the wall of a hole on a pin."""
        p, n = np.array(c['contact'], float)[:2], np.array(c['normal'], float)
        for pin in pins:
            d = np.linalg.norm(pin['point'] - p)
            # a hole wall bears straight off the pin centre; a flat stop a pin radius away does not
            if d < 16 and d > 1e-6 and abs(abs(np.dot(pin['point'] - p, n[:2])) / d - 1) < 1e-3 and c.get('rib') is None:
                return pin['point'], pin['id']
        return p, None

    def side(cs):
        c = cs[0]; n = np.array(c['normal'], float); p, pin = at(c)
        return {'ids': [x['name'] for x in cs], 'kind': 'hole' if pin else 'face', 'pin': pin,
                'normal': n.tolist(), 'point': p.tolist()}
    b, c = role('secondary'), role('tertiary')
    if b: out['B'] = side(b)
    if c: out['C'] = side(c)
    round_pin = next((p for p in pins if p['round']), None)
    if out['B'] is None and round_pin:            # hole datum: base edges follow the fixture axes through the pin centre
        n = [0.0, 1.0, 0.0] if out['C'] is None or abs(out['C']['normal'][1]) < 0.5 else [1.0, 0.0, 0.0]
        out['B'] = {'ids': [round_pin['id']], 'kind': 'hole', 'pin': round_pin['id'], 'normal': n, 'point': round_pin['point'].tolist()}
    if out['C'] is None and out['B'] is not None:
        pin = round_pin or next(iter(pins), None)
        if pin:
            bn = out['B']['normal']
            out['C'] = {'ids': [pin['id']], 'kind': 'hole', 'pin': pin['id'], 'normal': [bn[1], -bn[0], 0.0], 'point': pin['point'].tolist()}
    return out


def base_outline(spec, shapes=None):
    """World-XY outline of the base, z of its underside, and its name; None when no base exists yet."""
    from fixture_common import plate_thickness, seat_names
    plates = spec.get('plates') or []
    seats = seat_names(spec)
    flat = [d for d in plates if abs(d['w'][2]) > 1 - PARALLEL and not d.get('rests_on')]
    base = next((d for d in plates if d['name'] in seats), None) or (min(flat, key=lambda d: d['origin'][2]) if flat else None)
    if base is not None:
        o, u, v = (np.array(base[k], float) for k in ('origin', 'u', 'v'))
        ring = [tuple((o + u * x + v * y)[:2]) for x, y in base['outer']]
        return Polygon(ring), float(o[2]) - plate_thickness(spec, base) / 2, base['name']
    names = {b['name'] for key in ('printed_bodies', 'block_bodies') for b in spec.get(key) or []}
    bodies = {n: s for n, s in (shapes or {}).items() if leaf(n) in names}
    if not bodies:
        return None
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    found = []
    for name, shape in bodies.items():
        exp = TopExp_Explorer(shape, TopAbs_FACE)
        while exp.More():
            face = TopoDS.Face_s(exp.Current()); exp.Next()
            surf = BRepAdaptor_Surface(face, True)
            if surf.GetType() != GeomAbs_Plane or abs(abs(surf.Plane().Axis().Direction().Z()) - 1) > PARALLEL:
                continue
            walk, pts = BRepTools_WireExplorer(BRepTools.OuterWire_s(face), face), []
            while walk.More():
                p = BRep_Tool.Pnt_s(walk.CurrentVertex()); pts.append((p.X(), p.Y())); walk.Next()
            if len(pts) >= 3:
                found.append((round(surf.Plane().Location().Z(), 4), Polygon(pts).buffer(0), name))
    if not found:
        return None
    z = min(f[0] for f in found)
    _, outline, name = max((f for f in found if f[0] < z + TOL_MM), key=lambda f: f[1].area)
    return outline, z, leaf(name)


def edge(outline, out):
    """The outermost edge in direction `out`: position, longest unbroken straight length, extent, end points."""
    out = np.array(out, float)[:2]; along = np.array([-out[1], out[0]])
    pts = np.array(outline.exterior.coords)
    pos, ext = float((pts @ out).max()), float(np.ptp(pts @ along))
    runs = sorted(sorted((float(a @ along), float(b @ along))) for a, b in zip(pts[:-1], pts[1:])
                  if min(a @ out, b @ out) > pos - TOL_MM)
    merged = []
    for a, b in runs:
        if merged and a <= merged[-1][1] + TOL_MM: merged[-1][1] = max(merged[-1][1], b)
        else: merged.append([a, b])
    best = max(merged, key=lambda r: r[1] - r[0], default=[0.0, 0.0])
    return {'out': out.tolist(), 'position': pos, 'straight_mm': best[1] - best[0], 'extent_mm': ext,
            'ends': [(out * pos + along * t).tolist() for t in best]}


def check_edge(outline, datum):
    """Base edge for one side datum: the stop's own side first, the far side if that one is unusable."""
    n = np.array(datum['normal'], float)
    if abs(n[2]) > PARALLEL:
        return {'status': 'fail', 'reason': 'datum face is not square to the base, so no base edge can be parallel to it'}
    tried = []
    for out in (-n[:2], n[:2]):
        e = edge(outline, out)
        off = e['position'] - float(np.array(datum['point']) @ np.array(e['out']))
        row = {**e, 'offset_mm': round(off, 4), 'status': 'fail'}
        if e['straight_mm'] < MIN_EDGE_SHARE * e['extent_mm']:
            row['reason'] = f"no straight base edge parallel to it ({e['straight_mm']:.0f} of {e['extent_mm']:.0f} mm is straight)"
        elif abs(off - round(off)) > WHOLE_MM:
            row['reason'] = f'base edge is {off:.2f} mm away: make it {math.ceil(off - WHOLE_MM)}'
        else:
            row.update(status='pass', reason=f"straight base edge, {num(off)} mm away")
        tried.append(row)
        if row['status'] == 'pass': break
    return next((r for r in tried if r['status'] == 'pass'), tried[0])


def fixture_solids(spec, shapes):
    """Everything that moves with the base: plates, bodies, pins and clamps, never the workpiece."""
    own = {d['name'] for d in spec.get('plates') or []}
    own |= {b['name'] for key in ('printed_bodies', 'block_bodies') for b in spec.get(key) or []}
    return {n: s for n, s in shapes.items()
            if leaf(n) in own or leaf(n).startswith(('HW_', 'REF_PIN_', 'REF_BUSH_', 'REF_CARRIER_'))}


def reach(shape, out):
    """Furthest point of a solid along a horizontal direction."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf
    t = gp_Trsf(); t.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), -math.atan2(out[1], out[0]))
    return float(tight_box(BRepBuilderAPI_Transform(shape, t, True).Shape())[3])


def tight_box(shape):
    """Exact extents: the quick box is loose round curved clamp faces and would report false overhangs."""
    from OCP.BRepBndLib import BRepBndLib
    from OCP.Bnd import Bnd_Box
    b = Bnd_Box(); BRepBndLib.AddOptimal_s(shape, b, False, False)
    return b.Get()


def weight_kg(spec, shapes):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    printed, total = {b['name'] for b in spec.get('printed_bodies') or []}, 0.0
    for name, shape in fixture_solids(spec, shapes).items():
        g = GProp_GProps(); BRepGProp.VolumeProperties_s(shape, g)
        total += abs(g.Mass()) * DENSITY['printed' if leaf(name) in printed else 'steel']
    return total


def stability(spec, shapes, outline):
    """Free-standing on the bench: the loaded centre of gravity, and every point pressed down on, sits over the base."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    printed, own = {b['name'] for b in spec.get('printed_bodies') or []}, fixture_solids(spec, shapes)
    hull, total, moment = outline.convex_hull, 0.0, np.zeros(2)
    for name, shape in shapes.items():
        if name not in own and not leaf(name).startswith(('Part_', 'REF_source_')): continue
        g = GProp_GProps(); BRepGProp.VolumeProperties_s(shape, g)
        kg = abs(g.Mass()) * DENSITY['printed' if leaf(name) in printed else 'steel']; c = g.CentreOfMass()
        total += kg; moment += kg * np.array([c.X(), c.Y()])
    cog = moment / max(total, 1e-9); p = Point(cog)
    inside = p.distance(hull.exterior) if hull.covers(p) else -p.distance(hull)
    press = [(c['name'], c['contact']) for c in spec.get('contacts', []) if abs(abs(c['normal'][2]) - 1) < PARALLEL]
    press += [('clamp ' + c['tag'], c['contact']) for c in spec.get('clamps', []) if abs(abs(c['surface_normal'][2]) - 1) < PARALLEL]
    off = [n for n, q in press if not hull.buffer(TOL_MM).covers(Point(q[:2]))]
    bad = ([f'loaded centre of gravity is only {inside:.0f} mm inside the base'] if inside < TIP_MM else []) + (
        [f"pressing on {', '.join(off)} is outside the base"] if off else [])
    return {'status': 'fail' if bad else 'pass', 'cog_mm': cog.round(1).tolist(), 'cog_inside_mm': round(inside, 1),
            'reason': 'it could tip: ' + '; '.join(bad) + ' (widen the base there, or set base_trim to false)' if bad
            else f'loaded centre of gravity {inside:.0f} mm inside the base'}


def audit(spec, shapes=None):
    cfg, waived, ref = settings(spec), waivers(spec), reference(spec)
    base = base_outline(spec, shapes)
    out = {'part': ref['part'], 'datums': ref, 'items': {}, 'method': None, 'weight_kg': None,
           'scope': 'nominal CAD; clamps in their supplied pose; laser-cut edges are set-up references, not acceptance datums'}
    if base is None or ref['part'] is None:
        out.update(status='unknown', next_action='No base or no primary datum to check yet')
        return out
    outline, z0, name = base
    items = out['items']; out['base'] = {'name': name, 'underside_z': z0}
    a = ref['A']
    if a is None:
        items['primary'] = {'status': 'unknown', 'reason': 'no primary contacts'}
    elif any(abs(abs(n[2]) - 1) > PARALLEL for n in a['normals']) or np.ptp(a['z']) > TOL_MM:
        items['primary'] = {'status': 'fail', 'reason': 'primary face is not parallel to the base: turn the part so it is'}
    else:
        h = a['z'][0] - z0
        whole = abs(h - round(h)) <= WHOLE_MM
        items['primary'] = {'status': 'pass' if whole else 'fail', 'height_mm': round(h, 4),
                            'reason': f'A is {num(h)} mm above the table' + ('' if whole else f': make it {math.ceil(h - WHOLE_MM)}')}
    for key, item in (('B', 'secondary'), ('C', 'tertiary')):
        items[item] = check_edge(outline, ref[key]) if ref[key] else {
            'status': 'unknown', 'reason': f'no {item} datum (stop or pin) declared on {ref["part"]}'}
    b, c = items['secondary'], items['tertiary']
    if b.get('out') and c.get('out') and abs(float(np.dot(b['out'], c['out']))) > PARALLEL:
        c.update(status='fail', reason='tertiary edge is not square to the secondary edge')
    if shapes:
        solids = fixture_solids(spec, shapes)
        kg = weight_kg(spec, shapes); limit = float(cfg.get('max_edge_kg', MAX_EDGE_KG))
        out['weight_kg'] = round(kg, 1)
        out['method'] = cfg.get('method') or ('on_edge' if kg <= limit else 'flat')
        over = []
        for item in (b, c):
            if not item.get('out'): continue
            for n, s in solids.items():
                past = reach(s, item['out']) - item['position']
                if past > 0.05: over.append({'solid': leaf(n), 'past_mm': round(past, 2), 'edge': 'B' if item is b else 'C'})
        hard = out['method'] == 'on_edge'
        items['overhang'] = {'status': 'fail' if over and hard else 'pass', 'solids': over,
                             'reason': ('past the reference edges: ' + ', '.join(sorted({f"{o['solid']} {o['past_mm']:g} mm over {o['edge']}" for o in over}))
                                        + ('' if hard else ' (allowed: this fixture is checked lying flat)')) if over else 'nothing past the reference edges'}
        low = [leaf(n) for n, s in solids.items() if float(tight_box(s)[2]) < z0 - 0.05]
        items['underside'] = {'status': 'fail' if low else 'pass', 'solids': low,
                              'reason': 'below the base, so it would rock on the table: ' + ', '.join(low) if low else 'nothing below the base'}
        items['stability'] = {'status': 'pass', 'reason': 'bolted down'} if cfg.get('bolted') else stability(spec, shapes, outline)
    for item, quote in waived.items():
        if item in items and items[item]['status'] != 'pass':
            items[item].update(status='exception', user_quote=quote)
    states = [r['status'] for r in items.values()]
    out['status'] = 'fail' if 'fail' in states else 'unknown' if 'unknown' in states else 'exception' if 'exception' in states else 'pass'
    bad = [f'{k}: {r["reason"]}' for k, r in items.items() if r['status'] in ('fail', 'unknown')]
    if bad:
        out['next_action'] = '; '.join(bad) + ". If it cannot be met, record the user's own words in base_datum_waivers"
    return out


def plan(spec, points_xy, z_low):
    """Base edges to show at the datum review: the real ones when a base is drawn, else where they will go."""
    ref = reference(spec); rows, notes = [], []
    base = base_outline(spec) if spec.get('plates') else None
    report = audit(spec) if base else None
    pts = np.array(points_xy, float)
    if base: pts = np.vstack([pts, np.array(base[0].exterior.coords)])
    for key, item in (('B', 'secondary'), ('C', 'tertiary')):
        d = ref[key]
        if d is None: notes.append(f'{key}: no {item} datum yet'); continue
        n = np.array(d['normal'], float)
        if abs(n[2]) > PARALLEL: notes.append(f'{key}: datum face is not square to the base'); continue
        if report and report['items'][item].get('out'):
            r = report['items'][item]
            rows.append({'name': key, 'offset_mm': r['offset_mm'], 'ends': r['ends'], 'ok': r['status'] == 'pass', 'planned': False})
            if r['status'] != 'pass': notes.append(f"{key}: {r['reason']}")
            continue
        out = -n[:2] / np.linalg.norm(n[:2]); along = np.array([-out[1], out[0]])
        at = float(np.array(d['point']) @ out)
        off = math.ceil((float((pts @ out).max()) - at + PLAN_CLEAR_MM) / 5) * 5
        lo, hi = float((pts @ along).min()) - PLAN_CLEAR_MM, float((pts @ along).max()) + PLAN_CLEAR_MM
        rows.append({'name': key, 'offset_mm': float(off), 'ends': [(out * (at + off) + along * t).tolist() for t in (lo, hi)],
                     'ok': True, 'planned': True})
    a = ref['A']; table = None
    if a and all(abs(abs(n[2]) - 1) <= PARALLEL for n in a['normals']) and np.ptp(a['z']) <= TOL_MM:
        z0 = base[1] if base else a['z'][0] - math.ceil(max(a['z'][0] - z_low, 0) / 10 + 1) * 10
        table = {'z': z0, 'height_mm': round(a['z'][0] - z0, 4), 'planned': not base}
    elif a: notes.append('A: primary face is not parallel to the base')
    if len(rows) == 2:
        u = [np.subtract(*r['ends']) for r in rows]
        if abs(np.dot(*u)) > PARALLEL * np.linalg.norm(u[0]) * np.linalg.norm(u[1]): notes.append('B and C are not square to each other')
    return {'part': ref['part'], 'edges': rows, 'table': table, 'notes': notes}


def etch_marks(outline, report, taken=()):
    """'B 70', 'C 80' beside the two reference edges and 'A 65' next to B; outline in the same XY frame as the report.

    Returns (marks for nest etch_marks, names that found no room).
    """
    from nest_dxf import stroke_text
    from shapely.geometry import MultiLineString
    items, marks, missing, taken = report['items'], [], [], list(taken)
    room = outline.buffer(-2.0)
    jobs = [(k, items.get(i, {})) for k, i in (('B', 'secondary'), ('C', 'tertiary'))]
    jobs = [(k, r, f"{k} {num(r['offset_mm'])}") for k, r in jobs if r.get('status') == 'pass']
    if jobs and items.get('primary', {}).get('status') == 'pass':
        jobs.append(('A', jobs[0][1], f"A {num(items['primary']['height_mm'])}"))
    own = []                                    # 'A 65' kept well apart from 'B 70' so they never read as one number
    for key, r, text in jobs:
        out = np.array(r['out']); a, b = (np.array(p) for p in r['ends'])
        along = (b - a) / np.linalg.norm(b - a); length = float(np.linalg.norm(b - a))
        angle = (math.degrees(math.atan2(along[1], along[0])) + 90) % 180 - 90
        slides = sorted(np.arange(12, length - 12 + 1e-9, 2.0), key=lambda t: abs(t - length / 2))
        hit = None
        for h in (5.0, 3.5):
            for inset in (3.0 + h / 2, 12.0 + h / 2):
                for t in slides:
                    at = a + along * t - out * inset
                    g = MultiLineString(stroke_text(text, h, tuple(at), angle)[0]).buffer(0.4)
                    if room.covers(g) and all(g.distance(q) > 0.8 for q in taken) and all(g.distance(q) > 12 for q in own):
                        hit = ({'text': text, 'at': [round(float(x), 4) for x in at], 'angle': round(angle, 4), 'height_mm': h}, g); break
                if hit: break
            if hit: break
        if hit: marks.append(hit[0]); own.append(hit[1])
        else: missing.append(text)
    return marks, missing


def setting_out(spec, report):
    """One row per locator direction: nominal from the table/edges (set-up) and from A/B/C (acceptance)."""
    ref, items = report['datums'], report['items']
    b, c = items.get('secondary', {}), items.get('tertiary', {})
    z0, za = report['base']['underside_z'], ref['A']['z'][0] if ref['A'] else None
    def along(item, datum, p):
        if not item.get('out') or not datum: return None
        o = np.array(item['out'])
        return item['position'] - float(np.array(p[:2]) @ o), float((np.array(datum['point']) - np.array(p[:2])) @ o)
    rows = []
    def add(label, kind, axis, p):
        pair = (p[2] - z0, p[2] - za) if axis == 'Z' and za is not None else along(b, ref['B'], p) if axis == 'Y' else along(c, ref['C'], p) if axis == 'X' else None
        if pair: rows.append({'id': label, 'what': kind, 'axis': axis, 'setup_mm': round(pair[0], 2) + 0.0, 'accept_mm': round(pair[1], 2) + 0.0})
    on_pin = {x['ids'][0] for x in (ref['B'], ref['C']) if x and x['kind'] == 'hole' and x['ids'][0] != x['pin']}
    for k in spec.get('contacts', []):
        if k['name'] in on_pin: continue        # measured at the pin centre below
        n, p = np.array(k['normal'], float), [float(x) for x in k['contact']]
        hit = [ax for ax, d in (('Z', [0, 0, 1]), ('Y', (b.get('out') or [9, 9]) + [0]), ('X', (c.get('out') or [9, 9]) + [0]))
               if abs(abs(float(n @ np.array(d, float))) - 1) < PARALLEL]
        label = {'primary': 'Pad', 'secondary': 'Stop', 'tertiary': 'Stop'}.get(str(k.get('role', '')).lower(), 'Support')
        for ax in hit or ['X', 'Y', 'Z']: add(k['name'], label if hit else label + ' (sloped: point)', ax, p)
    seen = set()
    for q in list(spec.get('pin_bearings', [])) + [{'pin': x.get('id'), 'point': x['point_mm']} for x in (spec.get('inspection') or {}).get('pin_bearings', [])]:
        if q['pin'] in seen: continue
        seen.add(q['pin'])
        for ax in 'XY': add(q['pin'], 'Pin centre', ax, [float(x) for x in q['point']])
    return rows


AXIS = {'Z': 'Height (Z)', 'Y': 'From edge B (Y)', 'X': 'From edge C (X)'}


def sheet(spec, shapes=None):
    """Printable setting-out sheet (HTML); '' when the base has no usable reference edges."""
    report = audit(spec, shapes)
    if report.get('base') is None or not (report['items']['secondary'].get('out') and report['items']['tertiary'].get('out')):
        return ''
    esc = lambda v: html.escape(str(v)); cfg = settings(spec)
    outline = base_outline(spec, shapes)[0]; rows = setting_out(spec, report); items = report['items']
    x0, y0, x1, y1 = outline.bounds; k = min(520 / (x1 - x0), 300 / (y1 - y0)); pad = 46
    P = lambda p: (pad + (p[0] - x0) * k, pad + (y1 - p[1]) * k)
    pts = lambda g: ' '.join(f'{a:.1f},{b:.1f}' for a, b in map(P, g))
    svg = [f'<svg viewBox="0 0 {(x1 - x0) * k + 2 * pad:.0f} {(y1 - y0) * k + 2 * pad:.0f}" role="img" aria-label="Base from above">',
           f'<polygon points="{pts(outline.exterior.coords)}" fill="#eef1f4" stroke="#445"/>']
    for key, item in (('B', items['secondary']), ('C', items['tertiary'])):
        (ax, ay), (bx, by) = map(P, item['ends']); o = item['out']
        svg.append(f'<line x1="{ax:.1f}" y1="{ay:.1f}" x2="{bx:.1f}" y2="{by:.1f}" stroke="#0f6e56" stroke-width="4"/>')
        svg.append(f'<text x="{(ax + bx) / 2 + o[0] * 24:.1f}" y="{(ay + by) / 2 - o[1] * 24 + 5:.1f}" text-anchor="middle" font-weight="bold">{key}</text>')
    spots = {c['name']: c['contact'] for c in spec.get('contacts', [])}
    spots.update({q['pin']: q['point'] for q in spec.get('pin_bearings', [])})
    for name, p in spots.items():
        x, y = P(p); svg.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="#b0482a"/><text x="{x + 7:.1f}" y="{y - 5:.1f}">{esc(name)}</text>')
    svg.append('</svg>')
    stand = {'on_edge': 'Stand it on edge B, then on edge C, clamped to an angle plate. The height gauge reads every size.',
             'flat': 'Leave it flat. Heights with the height gauge; B and C sizes with a square and calipers.'}.get(report['method'], 'Method not set.')
    first = {x['ids'][0] for x in (report['datums']['B'], report['datums']['C'])}
    accept = lambda r: 'datum' if r['id'] in first and r['axis'] != 'Z' and abs(r['accept_mm']) < TOL_MM else num(r['accept_mm'])
    limit = f"&plusmn;{num(cfg['limit_mm'])}" if cfg.get('limit_mm') else ''
    body = ''.join(f"<tr><td>{esc(r['id'])}</td><td>{esc(r['what'])}</td><td>{AXIS[r['axis']]}</td><td>{num(r['setup_mm'])}</td>"
                   f"<td>{accept(r)}</td><td>{limit}</td><td></td><td></td></tr>" for r in rows)
    weight = f"{report['weight_kg']:g} kg. " if report['weight_kg'] is not None else ''
    waived = ''.join(f"<li>{esc(i)}: {esc(r['reason'])} (accepted: {esc(r['user_quote'])})</li>" for i, r in items.items() if r['status'] == 'exception')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Setting-out sheet {esc(spec['project_id'])} {esc(spec['revision'])}</title>
<style>@page{{size:A4;margin:12mm}}body{{font:13px Arial,sans-serif;color:#111;max-width:760px;margin:16px auto;padding:0 12px}}h1{{font-size:19px;margin:0 0 4px}}
table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #889;padding:5px 6px;text-align:left}}th{{background:#eef1f4}}tr{{break-inside:avoid}}td:nth-child(7),td:nth-child(8){{width:80px}}svg{{width:100%;max-height:330px}}svg text{{font:13px Arial}}ul{{margin:6px 0;padding-left:20px}}</style></head><body>
<h1>Setting-out sheet: {esc(spec['project_id'])} rev {esc(spec['revision'])}</h1>
<p>Datum part: {esc(report['part'])}. Datums: {esc(cfg.get('datum_source') or 'proposed by the designer, not from a drawing')}. {weight}All sizes mm.</p>
{''.join(svg)}
<ul><li>{stand}</li><li>Check after welding. Wipe the base and table, and confirm the fixture does not rock.</li>
<li>Use the table and edges B and C to set up only. Accept on the &ldquo;from A/B/C&rdquo; size, measured from the A pads and the first B and C stop (or pin centre).</li>{waived}</ul>
<table><tr><th>Locator</th><th>Type</th><th>Direction</th><th>Set-up size from table or edge</th><th>Size from A/B/C</th><th>Limit</th><th>Actual</th><th>OK</th></tr>{body}</table>
<p>Checked by: ____________________ &nbsp; Date: ______________</p></body></html>
"""


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('spec'); p.add_argument('step', nargs='?'); p.add_argument('--sheet')
    a = p.parse_args()
    spec = json.loads(Path(a.spec).read_text()); shapes = None
    if a.step:
        from export_step import read_step
        shapes = read_step(a.step)
    report = audit(spec, shapes)
    if a.sheet:
        text = sheet(spec, shapes)
        if not text: raise ValueError(report.get('next_action', 'no reference edges'))
        Path(a.sheet).write_text(text, encoding='utf-8'); print(a.sheet)
    else:
        print(json.dumps(report, indent=1))
    return 1 if report['status'] == 'fail' else 0


if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try: sys.exit(main())
    except ValueError as exc: raise SystemExit('BASE DATUM STOPPED: ' + str(exc))

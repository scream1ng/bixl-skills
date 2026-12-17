#!/usr/bin/env python3
"""Screen a free-standing laser-cut base for bending, and report uprights that are not tied into one rib grid.

Each direction is a beam: real plate section (cutouts and tab slots removed) plus every upright running that way,
added on its own centroid because stitch welds and tabs do not make plate and rib act as one piece. A 1000 N push is
tried at every position between supports at the two ends; the worst deflection must stay within the limit. The weak
place is nearly always a gap where no upright runs through and the bare plate carries the bend.
A comparison screen: twist, weld shrinkage, fatigue and clamp dynamics are not calculated.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from shapely.affinity import rotate, translate
from shapely.geometry import LineString, Polygon

LOAD_N, LIMIT_MM, E_STEEL, STEP = 1000.0, 0.10, 205000.0, 2.0


def settings(spec):
    cfg = spec.get('base_stiffness') or {}
    for key in ('load_n', 'limit_mm'):
        v = cfg.get(key)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0):
            raise ValueError(f'base_stiffness.{key} must be a positive number')
    return float(cfg.get('load_n', LOAD_N)), float(cfg.get('limit_mm', LIMIT_MM))


def groups(spec, seat):
    """Uprights on the base grouped by the cross-halving joints that tie them together."""
    names = [d['name'] for d in spec['plates'] if d.get('seat') == seat['name']]
    root = {n: n for n in names}
    def find(n):
        while root[n] != n: n = root[n]
        return n
    for j in spec.get('joints', []):
        if j.get('a') in root and j.get('b') in root: root[find(j['a'])] = find(j['b'])
    out = {}
    for n in names: out.setdefault(find(n), []).append(n)
    return sorted(out.values(), key=len, reverse=True)


def rib_inertia(d, T, s):
    """Second moment of one upright at local station s (own centroid, above the base only)."""
    y1 = max(y for _, y in d['outer'])
    cut = Polygon(d['outer'], d.get('holes') or []).intersection(LineString([(s, 0.0), (s, y1 + 1)]))
    pieces = [g for g in getattr(cut, 'geoms', [cut]) if g.geom_type == 'LineString' and g.length > 1e-6]
    if not pieces: return 0.0
    rows = [(g.length * T, (g.bounds[1] + g.bounds[3]) / 2, T * g.length ** 3 / 12) for g in pieces]
    A = sum(a for a, _, _ in rows); c = sum(a * y for a, y, _ in rows) / A
    return sum(i + a * (y - c) ** 2 for a, y, i in rows)


def section(spec, seat, angle):
    """Stations along one base direction and the second moment (mm4) of plate + uprights at each."""
    from fixture_common import plate_thickness
    tb, T = plate_thickness(spec, seat), float(spec['thickness_mm'])
    plate = rotate(Polygon(seat['outer'], seat.get('holes') or []), -angle, origin=(0, 0))
    x0, y0, x1, y1 = plate.bounds; n = max(int((x1 - x0) // STEP), 8)
    xs = x0 + (np.arange(n) + 0.5) * (x1 - x0) / n
    I = np.array([plate.intersection(LineString([(x, y0 - 1), (x, y1 + 1)])).length * tb ** 3 / 12 for x in xs])
    d = np.array([math.cos(math.radians(angle)), math.sin(math.radians(angle))])
    for p in spec['plates']:
        if p.get('seat') != seat['name']: continue
        u, o = np.array(p['u'][:2], float), np.array(p['origin'][:2], float) - np.array(seat['origin'][:2], float)
        along = float(u @ d)
        if abs(along) < 0.7: continue
        I += np.array([rib_inertia(p, T, (x - float(o @ d)) / along) for x in xs]) * along ** 2
    return xs, np.maximum(I, 1e-6), (x1 - x0)


def deflection(xs, I, span, load):
    """Worst deflection under the load over all load positions (unit-load integration), its position and weak station."""
    x = xs - xs[0] + span / len(xs) / 2; dx = span / len(xs); worst = (0.0, 0.0, 0.0)
    for a in x:
        m = np.where(x <= a, x * (span - a) / span, a * (span - x) / span)
        part = load * m ** 2 / (E_STEEL * I) * dx
        if part.sum() > worst[0]: worst = (float(part.sum()), float(a), float(xs[int(np.argmax(part))]))
    return worst


def measure(spec, seat):
    load, limit = settings(spec); pts = np.array(seat['outer'] + seat['outer'][:1], float); seg = np.diff(pts, axis=0)
    v = seg[np.argmax(np.linalg.norm(seg, axis=1))]; turn = math.degrees(math.atan2(v[1], v[0])) % 90
    rows = []
    for angle in (turn, turn + 90):
        xs, I, span = section(spec, seat, angle); d, _, weak = deflection(xs, I, span, load)
        rows.append({'direction_deg': round(angle, 1), 'span_mm': round(span, 1), 'deflection_mm': round(d, 3), 'weak_at_mm': round(weak, 1),
                     'ok': d <= limit})
    return rows


def audit(spec):
    from base_lighten import seat_plate
    load, limit = settings(spec); seat = seat_plate(spec)
    if seat is None: return {'status': 'not_applicable'}
    g = groups(spec, seat)
    out = {'rib_groups': g, 'load_n': load, 'limit_mm': limit,
           'scope': 'beam screen of nominal CAD; twist, weld shrinkage, fatigue and clamp dynamics are not calculated'}
    if (spec.get('base_datum') or {}).get('bolted'):
        return {**out, 'status': 'pass', 'directions': [], 'reason': 'bolted to the robot sub-plate, which carries the bending'}
    rows = measure(spec, seat); bad = [r for r in rows if not r['ok']]
    out.update(status='fail' if bad else 'pass', directions=rows)
    if bad:
        w = max(bad, key=lambda r: r['deflection_mm'])
        tie = '; '.join(' + '.join(x) for x in g) if len(g) > 1 else ''
        out['next_action'] = (f"base bends {w['deflection_mm']} mm under {load:g} N (limit {limit:g}): "
            + (f"run braces through to join the separate rib groups ({tie})" if tie else 'use taller or longer through-braces')
            + ', else a thicker base (10 mm)')
        why = (spec.get('base_stiffness_exception') or {}).get('reason')
        if why is not None:
            if not str(why).strip(): raise ValueError("base_stiffness_exception needs the user's own words in reason")
            out.update(status='exception', reason=why)
    return out


if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('spec')
    r = audit(json.loads(Path(p.parse_args().spec).read_text())); print(json.dumps(r, indent=1)); sys.exit(r['status'] == 'fail')

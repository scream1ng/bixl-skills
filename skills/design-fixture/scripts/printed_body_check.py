#!/usr/bin/env python3
"""Pre-concept checks on a printed checking body (shop standard v1.16).

    python scripts/printed_body_check.py spec.json [body.step]

Checks, against the placed part (REF_ and HW_ solids ignored):
  solid      one valid solid
  clearance  nothing but datums (pads, posts, printed pins, guards/backup rests) within gap of the part; < gap - 0.1 mm fails
  overhang   no down-facing body face above the base bottom (prints support-free)
  stations   9 rays per inspection station land at the nominal gap (+/- 0.001)
  slits      vertical rays from a ~1 mm grid on every down-facing part face must meet body within the expected
             drop + 1 mm, and no steep body wall may stand inside the part outline away from datums
             (catches slits/ledges between offset regions, however narrow)
  slivers    faces under 0.2 mm2 or thinner than 0.3 mm (reported, not failed: they close the solid)
Prints JSON; exit 1 on any failure.
"""
import json, sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from printed_offset_body import (faces, down_facing, area, bbox, box, boolean, read_step, largest_solid,
                                 BRepAlgoAPI_Cut, BRepAdaptor_Surface)
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.TopAbs import TopAbs_IN, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer
from OCP.gp import gp_Lin, gp_Pnt, gp_Dir, gp_Ax2, gp_Pnt2d


def check(spec_path, body_path=None):
    spec_path = Path(spec_path).resolve(); spec = json.loads(spec_path.read_text()); root = spec_path.parent
    cfg = spec.get('printed_build') or {}; name = cfg.get('body') or spec['printed_bodies'][0]['name']
    gap = cfg.get('gap_mm', 3.0)
    body_path = Path(body_path or cfg.get('out') or f'body/{name}.step'); body_path = body_path if body_path.is_absolute() else root / body_path
    body = read_step(body_path)[name]
    placed = Path(spec['workpiece']['placed_step']); placed = placed if placed.is_absolute() else root / placed
    parts = [s for k, s in read_step(placed).items() if k.split('/')[-1].startswith('Part_')]
    out, fails = {}, []
    n, e = 0, TopExp_Explorer(body, TopAbs_SOLID)
    while e.More(): n += 1; e.Next()
    out['solid'] = {'solids': n, 'valid': BRepCheck_Analyzer(body).IsValid()}
    if n != 1 or not out['solid']['valid']: fails.append('solid')
    # clearance with datum zones blanked
    keep, datum_xy = [], []
    for c in spec.get('contacts', []):
        if c.get('rib') != name: continue
        p = np.array(c['contact'], float); datum_xy.append(p[:2])
        keep.append(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(p[0], p[1], p[2] - 40), gp_Dir(0, 0, 1)), 7.0, 80).Shape())
    for pin in cfg.get('printed_pins', []):
        lo, hi = bbox(read_step(placed)[pin]); keep.append(box(lo - 4, hi + 4))
    for g in spec.get('guards', []):                    # backup rests / guard posts sit deliberately close (e.g. 0.2 mm low)
        if 'point' not in g: continue
        p = np.array(g['point'], float); datum_xy.append(p[:2])
        keep.append(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(p[0], p[1], p[2] - 40), gp_Dir(0, 0, 1)), 7.0, 80).Shape())
    rest = boolean(BRepAlgoAPI_Cut, body, keep) if keep else body
    gaps = []
    for p in parts:
        d = BRepExtrema_DistShapeShape(rest, p); d.Perform(); q = d.PointOnShape1(1)
        gaps.append((d.Value(), [round(x, 2) for x in q.Coord()]))
    g = min(gaps); out['clearance'] = {'min_non_datum_mm': round(g[0], 4), 'at': g[1], 'limit_mm': gap - 0.1}
    if g[0] < gap - 0.1: fails.append('clearance')
    # overhangs
    zbot = bbox(body)[0][2]; over = []
    for f in faces(body):
        from printed_offset_body import normals
        ns = normals(f, 3)
        if len(ns) and (ns[:, 2] < -0.05).any() and bbox(f)[0][2] > zbot + 0.01: over.append(round(float(bbox(f)[0][2]), 2))
    out['overhang'] = over
    if over: fails.append('overhang')
    # stations and slits share one ray caster
    ray = IntCurvesFace_ShapeIntersector(); ray.Load(body, 1e-7)
    def hit(p, d, far=60):
        ray.Perform(gp_Lin(gp_Pnt(*p), gp_Dir(*d)), 0, far)
        return min((ray.WParameter(i) for i in range(1, ray.NbPnt() + 1)), default=None)
    st = {}
    for fl in spec.get('inspection', {}).get('flanges', []):
        for c in fl.get('checks', []):
            if c.get('kind') != 'surface_gap' or 'patch' not in c: continue
            P, D = np.array(c['point_mm']), np.array(c['direction']); U, V = np.array(c['patch']['u']), np.array(c['patch']['v'])
            w, h = c['patch'].get('width_mm', 10), c['patch'].get('height_mm', 6)
            vals = [hit(P + a * w * U + b * h * V, D) for a in (-.45, 0, .45) for b in (-.45, 0, .45)]
            st[c['id']] = [None if v is None else round(v, 4) for v in vals]
            if any(v is None or abs(v - c.get('nominal_gap_mm', gap)) > 1e-3 for v in vals): fails.append('stations:' + c['id'])
    out['stations'] = st
    slits, over_part, waived = [], 0, 0
    pray = IntCurvesFace_ShapeIntersector(); from OCP.TopoDS import TopoDS_Compound; from OCP.BRep import BRep_Builder
    comp = TopoDS_Compound(); bb = BRep_Builder(); bb.MakeCompound(comp)
    for p in parts: bb.Add(comp, p)
    pray.Load(comp, 1e-7)
    def part_below(p):                                  # first part surface straight below, skipping the face itself
        pray.Perform(gp_Lin(gp_Pnt(*p), gp_Dir(0, 0, -1)), 0.05, 400)
        return min((pray.WParameter(i) for i in range(1, pray.NbPnt() + 1)), default=None)
    boxes = [w for w in cfg.get('unsupported_waivers', []) if w.get('user_quote') and len(w.get('xy_box', [])) == 4]
    for part in parts:
        for f in faces(part):
            down, ns = down_facing(f)
            if not down: continue
            nz = abs(ns[:, 2]).min(); a = BRepAdaptor_Surface(f)
            u0, u1, v0, v1 = a.FirstUParameter(), a.LastUParameter(), a.FirstVParameter(), a.LastVParameter()
            lo, hi = bbox(f); k = int(max(2, min(120, np.ptp([lo[:2], hi[:2]], axis=0).max())))
            for i in range(k):
                for j in range(k):
                    u, v = u0 + (u1 - u0) * (i + .5) / k, v0 + (v1 - v0) * (j + .5) / k
                    if BRepClass_FaceClassifier(f, gp_Pnt2d(u, v), 1e-6).State() != TopAbs_IN: continue
                    p = np.array(a.Value(u, v).Coord())
                    if any(np.linalg.norm(p[:2] - q) < 7.0 for q in datum_xy): continue   # pads/posts sit at the datum
                    d = hit(p, (0, 0, -1))
                    if d is None or d > gap / nz + 1.0:
                        pb = part_below(p)
                        if pb is not None and (d is None or pb < d): over_part += 1; continue   # the part itself is below: no body can reach
                        if any(b['xy_box'][0] <= p[0] <= b['xy_box'][2] and b['xy_box'][1] <= p[1] <= b['xy_box'][3] for b in boxes): waived += 1; continue
                        slits.append([round(x, 2) for x in p])
    # walls: a steep body face standing inside the part outline (away from datums) is a slit or ledge
    from printed_offset_body import outline_xy, normals
    from shapely.geometry import Point
    from shapely.ops import unary_union
    inner = unary_union([outline_xy(f) for p in parts for f in faces(p) if down_facing(f)[0]]).buffer(-1.0)
    pins = [bbox(read_step(placed)[pin]) for pin in cfg.get('printed_pins', []) + cfg.get('steel_pins', [])]
    walls = []
    for f in faces(body):
        ns = normals(f, 3)
        if not len(ns) or abs(ns[:, 2]).max() > 0.2: continue
        lo, hi = bbox(f)
        if hi[2] - lo[2] < 0.3: continue
        a = BRepAdaptor_Surface(f); c = np.array(a.Value((a.FirstUParameter() + a.LastUParameter()) / 2,
                                                          (a.FirstVParameter() + a.LastVParameter()) / 2).Coord())
        if not inner.contains(Point(c[0], c[1])): continue
        if any(np.linalg.norm(c[:2] - q) < 7.0 for q in datum_xy): continue
        if any((c[:2] > b[0][:2] - 4).all() and (c[:2] < b[1][:2] + 4).all() for b in pins): continue
        walls.append([round(x, 2) for x in c])
    slits += walls
    out['slits'] = {'count': len(slits), 'points': slits[:20], 'walls_inside_outline': len(walls),
                    'over_part_skipped': over_part, 'waived': waived,
                    'note': 'faces over another part face cannot be reached from below; waived areas need a user_quote'}
    if slits: fails.append('slits')
    sliver = []
    for f in faces(body):
        lo, hi = bbox(f); dims = sorted(hi - lo); a = area(f)
        if a < 0.2 or (dims[1] < 0.3 and dims[2] > 2): sliver.append({'area_mm2': round(a, 3), 'at': [round(x, 2) for x in lo]})
    out['slivers'] = {'count': len(sliver), 'faces': sliver[:20], 'note': 'reported only; closed faces, not gaps'}
    out['status'] = 'fail' if fails else 'pass'; out['fails'] = fails
    return out


if __name__ == '__main__':
    r = check(*sys.argv[1:3]); print(json.dumps(r, indent=1)); sys.exit(1 if r['fails'] else 0)

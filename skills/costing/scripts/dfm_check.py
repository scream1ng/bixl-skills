#!/usr/bin/env python3
"""Design-review check of a customer's sheet-metal STEP for the quote sheet.

Usage: python dfm_check.py PART.step [--margin 1.5] > REVIEW.json

Finds every bend in each solid (pairs of coaxial cylindrical faces, inside radius r and r + t) and checks:
  corner relief   unbent material within `margin` of a bend end, beside the bend zone
  bend stub       a flange edge stops before the bend end, so the bend radius sticks out
  bend spacing    two bend zones closer than `margin`
  hole near bend  a hole within 2 x thickness of a bend
  no bend radii   a folded sheet body modelled with sharp corners
  flat plates     several flat plates joined into one fabrication (no bends at all)
Findings are design-review notes for the customer, not costed changes. Requires the CAD engine
(cadquery-ocp) and numpy.
"""
import argparse, json, math, sys
from pathlib import Path

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.BRepTools import BRepTools
from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
from OCP.BRep import BRep_Tool
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Pnt, gp_Vec

sys.path.insert(0, str(Path(__file__).resolve().parent))
from step_geometry import props, read_bodies  # noqa: E402

_face = getattr(TopoDS, 'Face_s', None) or TopoDS.Face      # name differs across OCP versions
_vertex = getattr(TopoDS, 'Vertex_s', None) or TopoDS.Vertex


def vec(d):
    return np.array([d.X(), d.Y(), d.Z()])


def faces(solid):
    out, ex = [], TopExp_Explorer(solid, TopAbs_FACE)
    while ex.More():
        out.append(_face(ex.Current())); ex.Next()
    return out


def uv_bounds(f):
    u0, u1, v0, v1 = BRepTools.UVBounds_s(f)
    return u0, u1, v0, v1


def cylinders(solid):
    """Cylindrical faces: axis point/dir, x/y dirs, radius, angular and axial range."""
    out = []
    for f in faces(solid):
        s = BRepAdaptor_Surface(f)
        if s.GetType() != GeomAbs_Cylinder:
            continue
        c = s.Cylinder(); ax = c.Position()
        u0, u1, v0, v1 = uv_bounds(f)
        out.append(dict(face=f, r=c.Radius(), p=vec(ax.Location()), a=vec(ax.Direction()), x=vec(ax.XDirection()),
                        y=vec(ax.YDirection()), u0=u0, u1=u1, v0=v0, v1=v1, full=(u1 - u0) > 2 * math.pi - 0.05))
    return out


def same_axis(c1, c2, tol=0.05):
    if abs(abs(c1['a'] @ c2['a']) - 1) > 1e-6:
        return False
    d = c2['p'] - c1['p']
    return np.linalg.norm(d - (d @ c1['a']) * c1['a']) < tol


def bends(solid):
    """Group partial cylinders into bends: inner r and outer r + t on one axis."""
    cyl = [c for c in cylinders(solid) if not c['full']]
    groups = []
    for c in cyl:
        for g in groups:
            if same_axis(g[0], c):
                g.append(c); break
        else:
            groups.append([c])
    out = []
    for g in groups:
        radii = sorted({round(c['r'], 3) for c in g})
        if len(radii) < 2:
            continue
        ri, ro = radii[0], radii[-1]
        inner = [c for c in g if abs(c['r'] - ri) < 1e-3]
        outer = [c for c in g if abs(c['r'] - ro) < 1e-3]
        ref = inner[0]
        # express every face in the reference frame of the first inner face
        def to_ref(c):
            sgn = 1 if c['a'] @ ref['a'] > 0 else -1
            shift = (c['p'] - ref['p']) @ ref['a']
            v0, v1 = sorted((sgn * c['v0'] + shift, sgn * c['v1'] + shift))
            return v0, v1
        spans = sorted(to_ref(c) for c in inner + outer)
        merged = []
        for v0, v1 in spans:                          # contiguous axial segments of this bend
            if merged and v0 <= merged[-1][1] + 1e-3:
                merged[-1][1] = max(merged[-1][1], v1)
            else:
                merged.append([v0, v1])
        for v0, v1 in merged:
            out.append(dict(ri=ri, ro=ro, t=ro - ri, p=ref['p'], a=ref['a'], x=ref['x'], y=ref['y'],
                            u0=ref['u0'], u1=ref['u1'], v0=v0, v1=v1, faces=[c['face'] for c in inner + outer]))
    return out


def prism(points2d, b, v_from, v_to):
    """Prism over a cross-section polygon (bend frame coordinates) between two axial positions."""
    poly = BRepBuilderAPI_MakePolygon()
    for x, y in points2d:
        q = b['p'] + x * b['x'] + y * b['y'] + v_from * b['a']
        poly.Add(gp_Pnt(*q))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(*((v_to - v_from) * b['a']))).Shape()


def common_volume(solid, tool):
    c = BRepAlgoAPI_Common(solid, tool)
    return props(c.Shape(), 'vol') if c.IsDone() else 0.0


def zones(b, margin, lo, hi):
    """Cross-sections: the bend zone (annular sector) and a band of each flange from `lo` to `hi` past the tangent."""
    def P(r, u):
        return (r * math.cos(u), r * math.sin(u))
    def T(u):
        return (-math.sin(u), math.cos(u))
    ri, ro = b['ri'] - 0.05, b['ro'] + 0.05
    us = np.linspace(b['u0'], b['u1'], 24)
    sector = [P(ro, u) for u in us] + [P(ri, u) for u in us[::-1]]
    out = {'sector': sector}
    for key, u, sgn in (('start', b['u0'], -1), ('end', b['u1'], 1)):
        t = np.array(T(u)) * sgn
        a, c = np.array(P(b['ri'], u)), np.array(P(b['ro'], u))
        out[key] = [tuple(a + lo * t), tuple(c + lo * t), tuple(c + hi * t), tuple(a + hi * t)]
    return out


def check_bend(solid, b, margin):
    issues = []
    z_beyond = zones(b, margin, 0.0, margin)
    z_edge = zones(b, margin, 0.1, margin)
    t = b['t']
    for end, (v_in, v_out) in (('start', (b['v0'], b['v0'] - 3)), ('end', (b['v1'], b['v1'] + 3))):
        lo, hi = sorted((v_in, v_out))
        vol = sum(common_volume(solid, prism(z_beyond[k], b, lo, hi)) for k in ('sector', 'start', 'end'))
        if vol > 0.3:
            issues.append(('corner relief', f'unbent material beside a bend end ({vol:.1f} mm³ within {margin} mm): needs a relief cut'))
        e0, e1 = (b['v0'], b['v0'] + 0.5) if end == 'start' else (b['v1'] - 0.5, b['v1'])
        full = t * (margin - 0.1) * 0.5
        for side in ('start', 'end'):
            got = common_volume(solid, prism(z_edge[side], b, e0, e1))
            if got < 0.99 * full:
                issues.append(('bend stub', 'a flange edge stops before the bend end, so the bend radius sticks out'))
                break
    return issues


def dist(a, b):
    d = BRepExtrema_DistShapeShape(a, b); d.Perform()
    return d.Value() if d.IsDone() else 1e9


def plane_fit(f, n=7):
    """Normal and max deviation (mm) of a best-fit plane through points sampled on a face."""
    a = BRepAdaptor_Surface(f); u0, u1, v0, v1 = uv_bounds(f)
    pts = []
    for u in np.linspace(u0, u1, n):
        for v in np.linspace(v0, v1, n):
            p = a.Value(u, v); pts.append([p.X(), p.Y(), p.Z()])
    P = np.array(pts); c = P.mean(0)
    _, _, vt = np.linalg.svd(P - c)
    nrm = vt[-1]
    return nrm, float(np.abs((P - c) @ nrm).max())


def thin_sheet(solid):
    """(thickness 2V/A, spread along the largest flat face's normal, areas of large faces that are not flat)."""
    area, vol = props(solid, 'area'), props(solid, 'vol')
    t = 2 * vol / area if area else 0
    planes, curved = [], []
    for f in faces(solid):
        a = BRepAdaptor_Surface(f); A = props(f, 'area')
        if a.GetType() == GeomAbs_Plane:
            planes.append((A, vec(a.Plane().Axis().Direction())))
        elif a.GetType() != GeomAbs_Cylinder:
            nrm, dev = plane_fit(f)
            (planes if dev < 0.05 else curved).append((A, nrm) if dev < 0.05 else (A, dev))
    if not planes:
        return t, None, []
    big = max(A for A, _ in planes)
    nrm = max(planes, key=lambda x: x[0])[1]
    pts, ex = [], TopExp_Explorer(solid, TopAbs_VERTEX)
    while ex.More():
        p = BRep_Tool.Pnt_s(_vertex(ex.Current())); pts.append(np.array([p.X(), p.Y(), p.Z()]) @ nrm); ex.Next()
    twisted = [(A, dev) for A, dev in curved if A >= 0.1 * big]
    return t, (max(pts) - min(pts)) if pts else None, twisted


def check_solid(solid, name, margin):
    out = {'body': name, 'issues': []}
    bs = bends(solid)
    t, normals, twisted = thin_sheet(solid)      # normals = spread along the main face normal
    out['bends'] = len(bs); out['bend_ends'] = 2 * len(bs)
    if bs:
        out['thickness_mm'] = round(float(np.median([b['t'] for b in bs])), 2)
        out['inside_radius_mm'] = round(float(np.median([b['ri'] for b in bs])), 2)
    else:
        out['thickness_mm'] = round(t, 2)
    def add(rule, text, b=None):
        where = None
        if b is not None:
            mid = b['p'] + b['a'] * (b['v0'] + b['v1']) / 2
            where = [round(float(v), 1) for v in mid]
        out['issues'].append({'rule': rule, 'text': text, 'near_mm': where})
    for b in bs:
        for rule, text in check_bend(solid, b, margin):
            add(rule, text, b)
    for i, b1 in enumerate(bs):
        for b2 in bs[i + 1:]:
            d = min(dist(f1, f2) for f1 in b1['faces'] for f2 in b2['faces'])
            if d < margin:
                add('bend spacing', f'two bend zones {d:.1f} mm apart: needs a corner relief', b1)
    holes = [c for c in cylinders(solid) if c['full'] and c['r'] < 60]
    for h in holes:
        if not bs:
            break
        d = min(dist(h['face'], f) for b in bs for f in b['faces'])
        if d < 2 * out['thickness_mm']:
            add('hole near bend', f"ø{2 * h['r']:.1f} hole {d:.1f} mm from a bend (needs ≥ 2t = {2 * out['thickness_mm']:.1f} mm) or it distorts")
    if twisted:
        dev = max(d for _, d in twisted)
        add('not flat', f'main faces are not flat (up to {dev:.1f} mm off a plane): this plate cannot be laser cut from flat sheet as modelled')
    elif not bs and normals is not None and t < 8:
        out['flat_plate'] = bool(normals <= max(1.5 * t, t + 1.5))  # all of it within about one sheet thickness (2V/A under-reads narrow plates)
        if not out['flat_plate']:
            add('no bend radii', 'folded sheet body with sharp corners: no bend radii modelled, so the flat pattern and fit cannot be checked')
    return out


SMALL_FRAC = 0.02      # under 2 % of the largest body: nuts, studs, weld beads


def check_file(path, margin=1.5):
    bodies = read_bodies(str(path))
    vols = [props(s, 'vol') for s, _ in bodies]; limit = SMALL_FRAC * max(vols, default=0)
    small = [{'body': n, 'volume_mm3': round(v)} for (_, n), v in zip(bodies, vols) if v < limit]
    bodies = [b for b, v in zip(bodies, vols) if v >= limit]
    res = [check_solid(s, n, margin) for s, n in bodies]
    plates = [r for r in res if r.get('flat_plate')]
    notes = []
    if len(plates) >= 3 and len(plates) >= len(res) / 2:
        notes.append({'rule': 'flat plates', 'text': f'{len(plates)} flat plates joined edge to edge, no bends: every joint is a weld seam; folding from fewer blanks usually costs less'})
    n_issues = sum(len(r['issues']) for r in res)
    return {'file': Path(path).name, 'bodies': len(res), 'bends': sum(r['bends'] for r in res),
            'bend_ends': sum(r['bend_ends'] for r in res), 'issues': n_issues + len(notes), 'file_notes': notes,
            'by_body': res, 'small_bodies_not_reviewed': small}


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('step'); ap.add_argument('--margin', type=float, default=1.5)
    a = ap.parse_args()
    print(json.dumps(check_file(a.step, a.margin), indent=1, ensure_ascii=False))

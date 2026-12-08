"""Bent sheet-metal parts for build123d: formed solid, flat pattern (DXF) and shop-rule checks from one model.

Model a part face by face in 3D; every bend is defined on its parent face, and the flat pattern follows
from the bend allowance. Typical use (see references/sheet-metal.md):

    from sheet_metal import SheetPart
    p = SheetPart('bracket', t=3.0, r=2.6, k=0.42)          # thickness, inside radius, K-factor
    p.root('base', origin=(0, 0, 0), u=(1, 0, 0), v=(0, 1, 0))  # face plane: origin + two in-plane axes
    p.set_poly('base', [(0, 0, 0), (100, 0, 0), (100, 60, 0), (0, 60, 0)])
    p.bend('base', 'flange', A=(0, 60, 0), B=(100, 60, 0), toward=(50, 100, 0), deg=90)
    p.set_poly('flange', [(0, 60, 0), (100, 60, 0), (100, 60, 30), (0, 60, 30)])
    p.finalize()
    result = p.check(die_v=16)        # must pass before any preview, board or delivery
    p.export_step('bracket.step'); p.dxf('bracket_flat.dxf')

Conventions: each face polygon is drawn on the face's S plane (the plane through `origin`), with thickness on
the +normal side (normal = u × v). A bend's A-B line is the virtual sharp (mould line) on the parent's S plane;
`toward` is any point on the parent's plane on the side the child leaves from. deg > 0 folds the child
toward the thickness side; deg < 0 away from it. Child polygons are drawn on the child's S plane in 3D;
`set_poly` places them through the computed fold, so a point off the plane raises an error.
"""
import math

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
from build123d import (BuildLine, BuildSketch, CenterArc, Face, Line, Location, Plane, Solid, Vector, Wire,
                       export_step, extrude, make_face)
from OCP.gp import gp_Trsf
from OCP.TopLoc import TopLoc_Location

MARGIN = 1.5      # every bend end: edge straight, or material cut away, to this far past both tangents (mm)


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def _frame(origin, u, v):
    u = unit(u); v = unit(v - np.dot(v, u) * u); z = np.cross(u, v)
    T = np.eye(4); T[:3, 0] = u; T[:3, 1] = v; T[:3, 2] = z; T[:3, 3] = origin
    return T


def _rot_about(p, axis, ang):
    a = unit(axis); K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    R = np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * K @ K
    T = np.eye(4); T[:3, :3] = R; T[:3, 3] = np.asarray(p) - R @ np.asarray(p)
    return T


def _trans(v):
    T = np.eye(4); T[:3, 3] = v
    return T


def _loc(T):
    tr = gp_Trsf(); tr.SetValues(*[float(x) for x in T[:3, :].flatten()])
    return Location(TopLoc_Location(tr))


class SheetFace:
    def __init__(self, name, T):
        self.name, self.T, self.Ti = name, T, np.linalg.inv(T)
        self.poly, self.holes, self.cuts, self.adds = None, [], [], []

    def flat(self, p3, tol=0.05):
        q = self.Ti @ np.append(np.asarray(p3, float), 1)
        if abs(q[2]) > tol:
            raise ValueError(f'{self.name}: point {tuple(p3)} is {q[2]:.3f} mm off the face plane')
        return q[:2]


class SheetPart:
    def __init__(self, name, t, r, k):
        self.name, self.t, self.r, self.k = name, float(t), float(r), float(k)
        self.faces, self.bends, self.flat, self.overlap = {}, [], None, None

    # ---- modelling -------------------------------------------------------------------------------
    def root(self, name, origin, u, v):
        f = SheetFace(name, _frame(np.asarray(origin, float), np.asarray(u, float), np.asarray(v, float)))
        self.faces[name] = f
        return f

    def set_poly(self, face, pts3):
        f = self.faces[face]; f.poly = Polygon([f.flat(p) for p in pts3])
        if not f.poly.is_valid:
            raise ValueError(f'{face}: polygon is self-intersecting')

    def cut_poly(self, face, pts3):
        f = self.faces[face]; f.cuts.append(Polygon([f.flat(p) for p in pts3]))

    def add_poly(self, face, pts3):
        f = self.faces[face]; f.adds.append(Polygon([f.flat(p) for p in pts3]))

    def hole(self, face, p3, d):
        f = self.faces[face]; f.holes.append((*f.flat(p3, tol=self.t + 0.1), float(d)))

    def bend(self, parent, child, A, B, toward, deg, E0=None, E1=None, relief=MARGIN):
        """Fold `child` off `parent` along the virtual sharp A-B. E0/E1 limit the bend's length (default A..B).
        `relief` cuts the parent back to the bend tangent for this far past each end."""
        p = self.faces[parent]; a = p.flat(A); b = p.flat(B); tw = p.flat(toward, tol=1e9)
        d = unit(b - a); n = np.array([-d[1], d[0]])
        if abs((tw - a) @ n) < 1:
            raise ValueError(f'{parent}->{child}: `toward` point lies on the bend line')
        if (tw - a) @ n < 0:
            a, b, d, n = b, a, -d, -n
        th = math.radians(deg); R = (self.r + self.t) if deg > 0 else self.r
        sb = math.tan(abs(th) / 2) * R                       # sharp to tangent (setback)
        BA = abs(th) * (self.r + self.k * self.t)            # bend allowance
        Pt = a - sb * n; zc = (self.t + self.r) if deg > 0 else -self.r
        T = p.T @ _rot_about([Pt[0], Pt[1], zc], [d[0], d[1], 0], th) @ _trans([-BA * n[0], -BA * n[1], 0])
        self.faces[child] = SheetFace(child, T)
        e0 = (p.flat(E0 if E0 is not None else A, tol=1e9) - Pt) @ d
        e1 = (p.flat(E1 if E1 is not None else B, tol=1e9) - Pt) @ d
        e0, e1 = min(e0, e1), max(e0, e1)
        self.bends.append(dict(parent=parent, child=child, Pt=Pt, d=d, n=n, deg=float(deg), BA=BA, sb=sb,
                               a0=e0, a1=e1, relief=relief, zc=zc))
        return self.faces[child]

    def _rect(self, bd, a0, a1, w0, w1):
        P, d, n = bd['Pt'], bd['d'], bd['n']
        return Polygon([P + a0 * d + w0 * n, P + a1 * d + w0 * n, P + a1 * d + w1 * n, P + a0 * d + w1 * n])

    def finalize(self):
        big = 1e5
        for f in self.faces.values():
            if f.poly is None:
                raise ValueError(f'{f.name}: set_poly was never called')
        for bd in self.bends:
            p, c = self.faces[bd['parent']], self.faces[bd['child']]
            p.poly = p.poly.difference(self._rect(bd, bd['a0'] - bd['relief'], bd['a1'] + bd['relief'], 0, bd['sb'] + 1.0))
            c.poly = c.poly.intersection(self._rect(bd, -big, big, bd['BA'], big))
            bd['strip'] = self._rect(bd, bd['a0'], bd['a1'], 0, bd['BA'])
        for f in self.faces.values():
            for c in f.adds:
                f.poly = f.poly.union(c)
            for c in f.cuts:
                f.poly = f.poly.difference(c)
            if f.poly.geom_type != 'Polygon':
                f.poly = max(f.poly.geoms, key=lambda g: g.area)
        polys = [f.poly for f in self.faces.values()] + [b['strip'] for b in self.bends]
        total = sum(p.area for p in polys)
        self.flat = unary_union([p.buffer(1e-4) for p in polys]).buffer(-1e-4)
        self.overlap = total - self.flat.area
        return self

    # ---- outputs ---------------------------------------------------------------------------------
    def _prism(self, poly, holes):
        ext = Wire.make_polygon([Vector(x, y, 0) for x, y in list(poly.exterior.coords)[:-1]], close=True)
        inner = [Wire.make_polygon([Vector(x, y, 0) for x, y in list(i.coords)[:-1]], close=True) for i in poly.interiors]
        inner += [Wire.make_circle(dia / 2, Plane((x, y, 0))) for x, y, dia in holes]
        return Solid.extrude(Face(ext, inner), Vector(0, 0, self.t))

    def solid(self):
        out = [self._prism(f.poly, f.holes).moved(_loc(f.T)) for f in self.faces.values()]
        for bd in self.bends:
            p = self.faces[bd['parent']]; P, d, n = bd['Pt'], bd['d'], bd['n']; th = bd['deg']
            o = P + bd['a0'] * d
            pl = Plane(origin=(o[0], o[1], 0), x_dir=(n[0], n[1], 0), z_dir=(d[0], d[1], 0))
            st = -90 if th > 0 else 90
            with BuildSketch(pl) as sk:
                with BuildLine():
                    a1 = CenterArc((0, bd['zc']), self.r, st, th); a2 = CenterArc((0, bd['zc']), self.r + self.t, st, th)
                    Line(a1 @ 0, a2 @ 0); Line(a1 @ 1, a2 @ 1)
                make_face()
            out.append(extrude(sk.sketch, amount=bd['a1'] - bd['a0']).solids()[0].moved(_loc(p.T)))
        r = out[0]
        for o in out[1:]:
            r = r.fuse(o)
        try:
            r = r.clean()
        except Exception:
            pass
        return r

    def export_step(self, path):
        s = self.solid(); export_step(s, str(path))
        return s

    def dxf(self, path):
        """Flat pattern, inside face up: CUT (profile, holes), BEND (centre lines), TEXT (UP/DOWN angle)."""
        import ezdxf
        doc = ezdxf.new('R2010'); doc.units = 4; m = doc.modelspace()
        doc.layers.add('CUT', color=7); doc.layers.add('BEND', color=1); doc.layers.add('TEXT', color=3)
        g = self.flat; minx, miny, _, _ = g.bounds; sh = lambda x, y: (x - minx, y - miny)
        def ring(c):
            m.add_lwpolyline([sh(x, y) for x, y in list(c.coords)[:-1]], close=True, dxfattribs={'layer': 'CUT'})
        ring(g.exterior); [ring(i) for i in g.interiors]
        for f in self.faces.values():
            for x, y, dia in f.holes:
                m.add_circle(sh(x, y), dia / 2, dxfattribs={'layer': 'CUT'})
        for bd in self.bends:
            P, d, n = bd['Pt'], bd['d'], bd['n']
            c0 = P + bd['a0'] * d + bd['BA'] / 2 * n; c1 = P + bd['a1'] * d + bd['BA'] / 2 * n
            m.add_line(sh(*c0), sh(*c1), dxfattribs={'layer': 'BEND'})
            m.add_text(f"{'UP' if bd['deg'] > 0 else 'DOWN'} {abs(bd['deg']):.1f}", height=4,
                       dxfattribs={'layer': 'TEXT'}).set_placement(sh(*((c0 + c1) / 2)))
        doc.saveas(str(path))

    # ---- shop-rule checks ------------------------------------------------------------------------
    def check(self, die_v=16.0, solid=None, margin=MARGIN):
        """Run the rules in references/sheet-metal.md on the flat pattern. Returns
        {'ok', 'bend_ends', 'issues': [...], 'summary'}; every issue names the bend or feature."""
        if self.flat is None:
            raise ValueError('finalize() first')
        g, t, issues = self.flat, self.t, []
        ends = 0
        for bd in self.bends:
            BA, name = bd['BA'], f"{bd['parent']}->{bd['child']}"
            for end, sg in (('start', -1), ('end', 1)):
                ends += 1
                e = bd['a0'] if sg < 0 else bd['a1']
                lo, hi = (e - 3, e) if sg < 0 else (e, e + 3)
                beyond = g.intersection(self._rect(bd, lo, hi, -margin, BA + margin)).area
                inner = (e, e + 0.5) if sg < 0 else (e - 0.5, e)
                full = 0.5 * (margin - 0.1)
                par = g.intersection(self._rect(bd, *inner, -margin, -0.1)).area / full
                chi = g.intersection(self._rect(bd, *inner, BA + 0.1, BA + margin)).area / full
                if beyond > 0.05:
                    issues.append(dict(rule='corner relief', where=f'{name} {end}',
                                       text=f'unbent material within {margin} mm of the bend end ({beyond:.1f} mm²): cut a relief to {margin} mm past both tangents'))
                for side, cov in ((bd['parent'], par), (bd['child'], chi)):
                    if cov < 0.99:
                        issues.append(dict(rule='bend stub', where=f'{name} {end}',
                                           text=f'{side} edge stops before the bend end: run the edge straight to {margin} mm past the tangent, or shorten the bend'))
        for i, a in enumerate(self.bends):
            for b in self.bends[i + 1:]:
                gap = a['strip'].distance(b['strip'])
                if gap < margin:
                    issues.append(dict(rule='bend spacing', where=f"{a['parent']}->{a['child']} / {b['parent']}->{b['child']}",
                                       text=f'bend zones {gap:.2f} mm apart (need {margin} mm): add a corner relief'))
        strips = [b['strip'] for b in self.bends]
        for f in self.faces.values():
            for x, y, dia in f.holes:
                gap = min((Point(x, y).buffer(dia / 2, 32).distance(s) for s in strips), default=1e9)
                if gap < 2 * t:
                    issues.append(dict(rule='hole near bend', where=f'{f.name} hole ø{dia:g}',
                                       text=f'hole edge {gap:.1f} mm from a bend tangent (need {2 * t:g} = 2t) or it will distort'))
        for ring in g.interiors:
            poly = Polygon(ring)
            if any(poly.distance(s) < 1e-3 for s in strips):
                continue                                  # opening a flange folds out of
            gap = min((poly.distance(s) for s in strips), default=1e9)
            if gap < 2 * t:
                c = poly.centroid
                issues.append(dict(rule='cut-out near bend', where=f'cut-out at ({c.x:.0f}, {c.y:.0f}) on the flat',
                                   text=f'{gap:.1f} mm from a bend tangent (need {2 * t:g} = 2t)'))
        min_flange = 0.77 * die_v                         # outside mould line to edge, 90° air bend
        for bd in self.bends:
            need = min_flange - bd['sb']
            if need <= 0:
                continue
            L = bd['a1'] - bd['a0']
            for side, (w0, w1) in ((bd['child'], (bd['BA'], bd['BA'] + need)), (bd['parent'], (-need, 0))):
                cov = g.intersection(self._rect(bd, bd['a0'], bd['a1'], w0, w1)).area / (L * need)
                if cov < 0.9:
                    issues.append(dict(rule='short flange', where=f"{bd['parent']}->{bd['child']} ({side} side)",
                                       text=f'flange shorter than {min_flange:.1f} mm for a V{die_v:g} die over part of the bend'))
        if self.overlap > 1.0:
            issues.append(dict(rule='flat overlap', where=self.name, text=f'flat pattern overlaps itself by {self.overlap:.1f} mm²'))
        if solid is not None:
            flat_vol = (g.area - sum(math.pi * h[2] ** 2 / 4 for f in self.faces.values() for h in f.holes)) * t
            dev = (flat_vol - solid.volume) / solid.volume
            if abs(dev) > 0.01:
                issues.append(dict(rule='flat vs solid', where=self.name, text=f'flat area × t differs from the formed solid by {dev:.1%}'))
        ok = not issues
        return {'ok': ok, 'bend_ends': ends, 'issues': issues,
                'summary': f"{self.name}: {ends} bend ends, {len(self.bends)} bends, {len(issues)} issue{'s' if len(issues) != 1 else ''}"}


Part = SheetPart   # older name

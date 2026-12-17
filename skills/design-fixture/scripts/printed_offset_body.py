#!/usr/bin/env python3
"""Printed checking body: block under the exact part outline minus everything above each face's 3 mm offset.

Shop standard (v1.16). Replaces the per-face prism + side-relief recipe, which left slits at joggles
(tilted-face offsets shift sideways) and ledges at sheet edges.

    python scripts/printed_offset_body.py spec.json [--out body/BODY_MAIN.step]

Reads `printed_build` from the spec (all optional except `body`):
    {"body": "BODY_MAIN", "out": "body/BODY_MAIN.step", "gap_mm": 3, "base_mm": 10, "nest_mm": 7,
     "margin_mm": 6, "pad_d_mm": 8, "post": {"width_mm": 6, "depth_mm": 8, "above_contact_mm": 1.5},
     "insert_hole": {"d_mm": 7, "depth_mm": 7}, "printed_pins": ["REF_PIN_P1"]}
Primary contacts with rib == body get Ø pad_d pads; Secondary/Tertiary contacts get vertical stop posts
(contact face on the part edge, `depth` away from the part, `width` along the edge; keep posts on the
straight part of an edge). Clamps with mount_body == body get the standard GH-201-B pedestal (top at the
mount plane) with insert holes. REF_PIN_* solids listed in printed_pins are fused into the body.
Prints one JSON line: body path, volume, faces, offset/column face ids.
"""
import argparse, json, sys
from pathlib import Path
import numpy as np
from shapely.geometry import MultiPoint, Polygon

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_step import read_step, write_step
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID, TopAbs_REVERSED, TopAbs_VERTEX, TopAbs_WIRE
from OCP.TopoDS import TopoDS
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface, BRepAdaptor_Curve
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.GeomAbs import GeomAbs_Plane
from OCP.GCPnts import GCPnts_QuasiUniformDeflection
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeFace, BRepBuilderAPI_Transform, BRepBuilderAPI_MakePolygon,
                                BRepBuilderAPI_NurbsConvert)
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffsetShape
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse, BRepAlgoAPI_Cut, BRepAlgoAPI_Common
from OCP.TopTools import TopTools_ListOfShape
from OCP.gp import gp_Vec, gp_Trsf, gp_Pnt, gp_Ax2, gp_Dir
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopLoc import TopLoc_Location
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.ShapeFix import ShapeFix_Shape, ShapeFix_Wireframe, ShapeFix_FixSmallFace
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain

HARDWARE = Path(__file__).resolve().parent.parent / 'references/hardware'
DOWN_ANY, DOWN_MEAN = -0.02, -0.5


def faces(shape):
    out, e = [], TopExp_Explorer(shape, TopAbs_FACE)
    while e.More(): out.append(TopoDS.Face_s(e.Current())); e.Next()
    return out


def normals(f, n=5):
    a = BRepAdaptor_Surface(f); res = []
    for i in range(n):
        for j in range(n):
            u = a.FirstUParameter() + (a.LastUParameter() - a.FirstUParameter()) * (i + .5) / n
            v = a.FirstVParameter() + (a.LastVParameter() - a.FirstVParameter()) * (j + .5) / n
            p = BRepLProp_SLProps(a, u, v, 1, 1e-6)
            if not p.IsNormalDefined(): continue
            d = np.array(p.Normal().Coord())
            res.append(-d if f.Orientation() == TopAbs_REVERSED else d)
    return np.array(res)


def down_facing(f):
    ns = normals(f)
    return len(ns) and (ns[:, 2] < DOWN_ANY).all() and ns[:, 2].mean() < DOWN_MEAN, ns


def area(s):
    g = GProp_GProps(); BRepGProp.SurfaceProperties_s(s, g); return g.Mass()


def volume(s):
    g = GProp_GProps(); BRepGProp.VolumeProperties_s(s, g); return g.Mass()


def bbox(s):
    b = Bnd_Box(); BRepBndLib.AddOptimal_s(s, b, False, False)
    return np.array(b.CornerMin().Coord()), np.array(b.CornerMax().Coord())


def box(p0, p1):
    return BRepPrimAPI_MakeBox(gp_Pnt(*p0), gp_Pnt(*p1)).Shape()


def boolean(op, shape, tools, fuzzy=0.01):
    try: return _boolean(op, shape, tools, fuzzy)
    except ValueError:
        if len(tools) < 2: raise
    # one-shot boolean failed (seen with ~25 columns on a channel bracket): merge the tools pairwise first
    if op is BRepAlgoAPI_Fuse: return tree_fuse([shape] + list(tools), fuzzy)
    raise ValueError(f'{op.__name__} failed')


def tree_fuse(shapes, fuzzy=0.01):
    while len(shapes) > 1:
        nxt = []
        for i in range(0, len(shapes), 2):
            if i + 1 == len(shapes): nxt.append(shapes[i]); continue
            try: nxt.append(_boolean(BRepAlgoAPI_Fuse, shapes[i], [shapes[i + 1]], fuzzy))
            except ValueError: nxt.append(_boolean(BRepAlgoAPI_Fuse, shapes[i], [shapes[i + 1]], fuzzy * 5))
        shapes = nxt
    return shapes[0]


def _boolean(op, shape, tools, fuzzy=0.01):
    a, t = TopTools_ListOfShape(), TopTools_ListOfShape()
    a.Append(shape)
    for x in tools: t.Append(x)
    b = op(); b.SetArguments(a); b.SetTools(t); b.SetFuzzyValue(fuzzy); b.Build()
    if not b.IsDone(): raise ValueError(f'{op.__name__} failed')
    if op is BRepAlgoAPI_Fuse: b.SimplifyResult()
    return b.Shape()


def prism_poly(pts, z0, z1):
    mp = BRepBuilderAPI_MakePolygon()
    for x, y in pts: mp.Add(gp_Pnt(x, y, z0))
    mp.Close()
    return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(mp.Wire()).Face(), gp_Vec(0, 0, z1 - z0)).Shape()


def largest_solid(s):
    best, e = None, TopExp_Explorer(s, TopAbs_SOLID)
    while e.More():
        v = volume(e.Current())
        if best is None or v > best[0]: best = (v, e.Current())
        e.Next()
    return TopoDS.Solid_s(best[1])


def first_vertex(f):
    return np.array(BRep_Tool.Pnt_s(TopoDS.Vertex_s(TopExp_Explorer(f, TopAbs_VERTEX).Current())).Coord())


def outline_xy(f):
    """Plan polygon of a face's outer wire (chordal 0.01 mm), in wire order."""
    ex, ring = BRepTools_WireExplorer(BRepTools.OuterWire_s(f)), []
    while ex.More():
        e = ex.Current(); d = GCPnts_QuasiUniformDeflection(BRepAdaptor_Curve(e), 0.01)
        pts = [tuple(d.Value(k).Coord()[:2]) for k in range(1, d.NbPoints() + 1)]
        if e.Orientation() == TopAbs_REVERSED: pts = pts[::-1]
        ring += pts if not ring else pts[1:]; ex.Next()
    return Polygon(ring).buffer(0)


def edge_faces(part):
    from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    from OCP.TopExp import TopExp
    from OCP.TopAbs import TopAbs_EDGE
    m = TopTools_IndexedDataMapOfShapeListOfShape(); TopExp.MapShapesAndAncestors_s(part, TopAbs_EDGE, TopAbs_FACE, m)
    return m


def grown_outline(f, n, grow, ctx):
    """Plan outline of planar face f, widened by `grow` along its sheet-edge sides and along shared edges whose
    neighbour bends toward the offset side (there the neighbour's offset shrinks and leaves a strip). Edges whose
    neighbour bends away are not widened: the plane's extension would sit below the neighbour's offset and cut a
    step into the support surface."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union
    from OCP.BRepTools import BRepTools as BT
    base = outline_xy(f)
    if ctx is None: return base.buffer(grow, quad_segs=8)
    ex, pieces, chain = BRepTools_WireExplorer(BRepTools.OuterWire_s(f)), [], []
    while ex.More():
        e = ex.Current(); d = GCPnts_QuasiUniformDeflection(BRepAdaptor_Curve(e), 0.01)
        pts = [tuple(d.Value(k).Coord()) for k in range(1, d.NbPoints() + 1)]
        if e.Orientation() == TopAbs_REVERSED: pts = pts[::-1]
        widen = True
        if ctx.Contains(e):
            for anc in ctx.FindFromKey(e):
                g = TopoDS.Face_s(anc)
                if g.IsSame(f): continue
                down, _ = down_facing(g)
                if not down: continue                      # neighbour is a sheet edge: outline side, widen
                u0, u1, v0, v1 = BT.UVBounds_s(g); a = BRepAdaptor_Surface(g)
                pg = np.array(a.Value((u0 + u1) / 2, (v0 + v1) / 2).Coord()); pe = np.array(pts[len(pts) // 2])
                widen = float((pg - pe) @ n) > 0          # neighbour on the offset side: concave, widen
        if widen: chain += [p[:2] for p in pts] if not chain else [p[:2] for p in pts[1:]]
        elif chain: pieces.append(chain); chain = []
        ex.Next()
    if chain:
        if pieces and np.allclose(pieces[0][0], chain[-1]): pieces[0] = chain + pieces[0][1:]
        else: pieces.append(chain)
    grown = [LineString(c).buffer(grow, cap_style=2, join_style=2, mitre_limit=3) for c in pieces if len(c) > 1]
    return unary_union([base] + grown).buffer(0)


def column(f, z0, z1):
    """Exact vertical column over face f (planar faces hole-filled): the face swept through z0..z1."""
    if BRepAdaptor_Surface(f).GetType() == GeomAbs_Plane:
        f = BRepBuilderAPI_MakeFace(BRepTools.OuterWire_s(f)).Face()
    t = gp_Trsf(); t.SetTranslation(gp_Vec(0, 0, -200))
    sweep = BRepPrimAPI_MakePrism(BRepBuilderAPI_Transform(f, t, True).Shape(), gp_Vec(0, 0, 400)).Shape()
    return BRepAlgoAPI_Common(sweep, box((-1e4, -1e4, z0), (1e4, 1e4, z1))).Shape()


def offset_upper(f, ns, gap, ctx=None):
    """Solid above the face's gap offset. Flats: exact offset plane over the outline grown by the offset's sideways
    shift + 1.0 mm (covers the face's own column, so no slit or spike, with minimal over-cut of neighbours). Bends: the face offset away from the part, as a B-spline."""
    if BRepAdaptor_Surface(f).GetType() == GeomAbs_Plane:
        n = ns.mean(0); n /= np.linalg.norm(n)
        grow = gap * float(np.hypot(n[0], n[1])) + 1.0    # the offset's sideways shift + margin: covers its own column
        poly = grown_outline(f, n, grow, ctx)
        p0 = first_vertex(f) + n * gap
        mp = BRepBuilderAPI_MakePolygon()
        for x, y in list(poly.exterior.coords)[:-1]:
            mp.Add(gp_Pnt(x, y, p0[2] - (n[0] * (x - p0[0]) + n[1] * (y - p0[1])) / n[2]))
        mp.Close(); fo = BRepBuilderAPI_MakeFace(mp.Wire(), True).Face()
    else:
        f = extend_along_axis(f, 2 * gap)            # bend ends at the sheet edge: its offset shifts sideways off its column
        best = None
        for sg in (gap, -gap):                       # offset direction follows the surface, not the solid
            off = BRepOffsetAPI_MakeOffsetShape(); off.PerformBySimple(f, sg); cand = faces(off.Shape())[0]
            zc = bbox(cand); zc = (zc[0][2] + zc[1][2]) / 2
            if best is None or zc < best[0]: best = (zc, cand)
        fo = TopoDS.Face_s(BRepBuilderAPI_NurbsConvert(best[1], True).Shape())   # offset surfaces break distance checks
    return valid_or_fixed(BRepPrimAPI_MakePrism(fo, gp_Vec(0, 0, 400)).Shape())


def valid_or_fixed(shape):
    """Some bend offsets (short end radii, wall-foot bends) give an invalid prism; ShapeFix repairs them."""
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.ShapeFix import ShapeFix_Shape
    if BRepCheck_Analyzer(shape).IsValid(): return shape
    sf = ShapeFix_Shape(shape); sf.Perform(); return sf.Shape()


def extend_along_axis(f, length):
    """Bend face rebuilt from its surface with the straight (axis) parameter extended by `length` both ways.
    The straight direction is the parameter whose iso-lines stay straight; extension is linear, so it only
    reaches past the sheet edge, never over a neighbouring face."""
    from OCP.BRepTools import BRepTools as BT
    from OCP.GeomConvert import GeomConvert
    from OCP.GeomLib import GeomLib
    from OCP.Geom import Geom_BSplineSurface
    try:
        surf = GeomConvert.SurfaceToBSplineSurface_s(BRep_Tool.Surface_s(f))
        u0, u1, v0, v1 = BT.UVBounds_s(f)
        def bow(along_u):                              # max deviation of an iso-line from its chord
            dev = 0.0
            for t in (0.0, 0.5, 1.0):
                if along_u:
                    v = v0 + (v1 - v0) * t; a, b, m = (np.array(surf.Value(x, v).Coord()) for x in (u0, u1, (u0 + u1) / 2))
                else:
                    u = u0 + (u1 - u0) * t; a, b, m = (np.array(surf.Value(u, x).Coord()) for x in (v0, v1, (v0 + v1) / 2))
                dev = max(dev, np.linalg.norm(m - (a + b) / 2))
            return dev
        along_u = bow(True) < bow(False)
        if min(bow(True), bow(False)) > 0.01: return f
        for after in (False, True): GeomLib.ExtendSurfByLength_s(surf, length, 1, along_u, after)
        U0, U1, V0, V1 = surf.Bounds()
        bounds = (U0, U1, v0, v1) if along_u else (u0, u1, V0, V1)
        g = BRepBuilderAPI_MakeFace(surf, *bounds, 1e-6).Face()
        if f.Orientation() == TopAbs_REVERSED: g = TopoDS.Face_s(g.Reversed())
        return g
    except Exception:
        return f


def plan_points(shape):
    BRepMesh_IncrementalMesh(shape, 0.5); pts = []
    for f in faces(shape):
        loc = TopLoc_Location(); t = BRep_Tool.Triangulation_s(f, loc)
        if t is None: continue
        tr = loc.Transformation()                  # placed STEP faces carry locations
        pts += [t.Node(k).Transformed(tr).Coord()[:2] for k in range(1, t.NbNodes() + 1)]
    return pts


def clamp_frame(clamp):
    M = np.array(clamp['mount_transform'], float)
    if not np.allclose(M[:3, 2], [0, 0, 1], atol=1e-6):
        raise ValueError(f"{clamp['tag']}: printed pedestal needs a clamp mounted on a horizontal face")
    return lambda x, y, z=0.0: (M @ np.array([x, y, z, 1.0]))[:3]


def square_to_datums(outline, ref):
    """The outline plus a straight B edge and C edge (60 % of each side, meeting square), whole mm from their datums.
    The far corner stays trimmed to the outline: smaller and quicker to print than a full rectangle."""
    b, c = ref['B'], ref['C']
    if not b or not c or abs(b['normal'][2]) > 1e-4 or abs(c['normal'][2]) > 1e-4: return outline
    nb, nc = np.array(b['normal'][:2]), np.array(c['normal'][:2])
    if abs(nb @ nc) > 1e-4: return outline
    pts = np.array(outline.exterior.coords); lim = []
    for n, d in ((nb, b), (nc, c)):
        at, s = float(np.array(d['point']) @ n), pts @ n
        lim.append((at - float(np.ceil(at - s.min() - 1e-6)), float(s.max())))
    M = np.array([nb, nc]); (b0, b1), (c0, c1) = lim
    ring = [np.linalg.solve(M, np.array(q)) for q in ((b0, c0), (b0, c0 + 0.6 * (c1 - c0)), (b0 + 0.6 * (b1 - b0), c0))]
    return MultiPoint([tuple(map(float, p)) for p in ring] + [tuple(p) for p in pts]).convex_hull


def build(spec_path, out=None):
    spec_path = Path(spec_path).resolve(); spec = json.loads(spec_path.read_text()); root = spec_path.parent
    cfg = spec.get('printed_build') or {}
    name = cfg.get('body') or (spec.get('printed_bodies') or [{}])[0].get('name')
    if not name: raise ValueError('printed_build.body (or a printed_bodies entry) names the body')
    gap = cfg.get('gap_mm', 3.0); post = {'width_mm': 6, 'depth_mm': 8, 'above_contact_mm': 1.5, **cfg.get('post', {})}
    hole = {'d_mm': 7.0, 'depth_mm': 7.0, **cfg.get('insert_hole', {})}
    placed = Path(spec['workpiece']['placed_step']); placed = placed if placed.is_absolute() else root / placed
    shapes = read_step(placed)
    parts = [s for k, s in shapes.items() if k.split('/')[-1].startswith('Part_')]
    if not parts: raise ValueError('No Part_ solids in the placed STEP')
    zmin = min(bbox(p)[0][2] for p in parts); zmax = max(bbox(p)[1][2] for p in parts)
    base_top = zmin - gap - cfg.get('nest_mm', 7.0); base_bot = base_top - cfg.get('base_mm', 10.0)
    columns, uppers, used = [], [], []
    for pi, part in enumerate(parts):
        ctx = edge_faces(part)
        for i, f in enumerate(faces(part), 1):
            down, ns = down_facing(f)
            if not down: continue
            columns.append(column(f, base_top - 0.5, zmax + 60)); uppers.append(offset_upper(f, ns, gap, ctx)); used.append(i)
    if not columns: raise ValueError('No down-facing faces found')
    adds, plan = [], []
    for c in spec.get('contacts', []):
        if c.get('rib') != name: continue
        p, n = np.array(c['contact'], float), np.array(c['normal'], float); n /= np.linalg.norm(n)
        if c.get('role', '').lower() == 'primary':
            r = cfg.get('pad_d_mm', 8.0) / 2; b = p - n * (gap + 0.5)
            adds.append(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*b), gp_Dir(*n)), r, gap + 0.5).Shape())
        else:
            h = np.array([n[0], n[1], 0.0]); h /= np.linalg.norm(h); u = np.array([-h[1], h[0], 0.0])
            w, d = post['width_mm'] / 2, post['depth_mm']
            q = [p[:2] + s * w * u[:2] - t * d * h[:2] for s, t in ((-1, 0), (1, 0), (1, 1), (-1, 1))]
            adds.append(prism_poly([tuple(x) for x in q], base_bot + 2, p[2] + post['above_contact_mm'])); plan += [tuple(x) for x in q]
    hw = json.loads((HARDWARE / 'gh-201-b.json').read_text())
    holes = []
    for clamp in spec.get('clamps', []):
        if clamp.get('mount_body') != name: continue
        if clamp.get('hardware') != 'GH-201-B': raise ValueError(f"{clamp['tag']}: only GH-201-B pedestals are standard")
        T = clamp_frame(clamp); sp = hw['standard_mount_plate']; cx, cy = sp['centre_canonical_mm']
        ax, ay = sp['along_x_mm'] / 2, sp['across_y_mm'] / 2
        foot = [tuple(T(cx + sx * ax, cy + sy * ay)[:2]) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        top = T(0, 0)[2]; adds.append(prism_poly(foot, base_bot + 2, top)); plan += foot
        for hx, hy, _ in hw['mounting']['hole_centres_canonical_mm']:
            c = T(hx, hy, -hole['depth_mm'])
            holes.append(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*c), gp_Dir(0, 0, 1)), hole['d_mm'] / 2, hole['depth_mm'] + 0.5).Shape())
    for pin in cfg.get('printed_pins', []):
        if pin not in shapes: raise ValueError(f'printed pin {pin} is not in the placed STEP')
        adds.append(shapes[pin])
    for pin in cfg.get('steel_pins', []):              # bought/ground dowels: press bore = pin shape, ream after print
        if pin not in shapes: raise ValueError(f'steel pin {pin} is not in the placed STEP')
        holes.append(shapes[pin])
    for key, bucket in (('add_steps', adds), ('cut_steps', holes)):   # job-specific solids (wall posts, rests, reliefs)
        for rel in cfg.get(key, []):
            path = Path(rel); path = path if path.is_absolute() else root / path
            bucket.extend(read_step(path).values())
    import base_datum
    ref = base_datum.reference(spec); squared = cfg.get('base_outline', 'square') == 'square'
    if ref['A'] and squared:          # A pads a whole-mm height above the table: the base only gets thicker
        base_bot = ref['A']['z'][0] - float(np.ceil(ref['A']['z'][0] - base_bot - 1e-6))
    outline = MultiPoint(sum((plan_points(p) for p in parts), []) + plan).convex_hull.buffer(cfg.get('margin_mm', 6.0), join_style=2)
    if squared: outline = square_to_datums(outline, ref)
    base = prism_poly(list(outline.exterior.coords)[:-1], base_bot, base_top)
    body = boolean(BRepAlgoAPI_Fuse, base, columns)
    body = largest_solid(boolean(BRepAlgoAPI_Cut, body, [boolean(BRepAlgoAPI_Fuse, uppers[0], uppers[1:])] if len(uppers) > 1 else uppers))
    if adds: body = boolean(BRepAlgoAPI_Fuse, body, adds)
    if holes: body = boolean(BRepAlgoAPI_Cut, body, holes)
    body = largest_solid(body)
    u = ShapeUpgrade_UnifySameDomain(body, True, True, True); u.SetLinearTolerance(0.01); u.SetAngularTolerance(1e-4); u.Build()
    fw = ShapeFix_Wireframe(u.Shape()); fw.SetPrecision(0.05); fw.FixSmallEdges()
    fs = ShapeFix_FixSmallFace(); fs.Init(fw.Shape()); fs.SetPrecision(0.05); fs.Perform()
    sf = ShapeFix_Shape(fs.FixShape()); sf.Perform(); body = largest_solid(sf.Shape())
    out = Path(out or cfg.get('out') or f'body/{name}.step'); out = out if out.is_absolute() else root / out
    out.parent.mkdir(parents=True, exist_ok=True)
    write_step(out, {name: body}); body = read_step(out)[name]; write_step(out, {name: body})   # settle tolerances
    return {'body': str(out), 'name': name, 'volume_mm3': round(volume(body), 1), 'faces': len(faces(body)),
            'offset_faces': used, 'base_z': [base_bot, base_top]}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0]); ap.add_argument('spec'); ap.add_argument('--out')
    a = ap.parse_args()
    try: print(json.dumps(build(a.spec, a.out)))
    except ValueError as e: print('PRINTED BODY STOPPED: ' + str(e)); sys.exit(2)

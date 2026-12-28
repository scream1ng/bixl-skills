---
name: "cad-compare"
description: "v1.1 · Compare two STEP revisions of a part or weldment and deliver an annotated HTML report — old left in red, overlay in the middle, new right in green, balloons with leader arrows, and an old | feature | new table per changed part. Use when a user drops two STEP files and asks what changed, the differences, or a revision comparison."
---

# CAD Compare

Two STEP files → matched bodies → exact geometric diff → one self-contained HTML report. Every number comes from OCP geometry (volumes, boolean differences, cylinder faces); never read a dimension off a picture.

## Setup

The engine is `scripts/cadcmp.py`. If the skill folder has no `scripts/cadcmp.py`, write the code block at the end of this file to `scripts/cadcmp.py` in the working directory (outside the folder holding the STEP files), unchanged.

Install once: `pip install --break-system-packages 'cadquery-ocp>=8,<9' vtk numpy pillow scipy` (playwright is optional, for `shot`). Tell the user the CAD engine takes about a minute to install. If it cannot install, say so plainly and stop: every number needs exact CAD. Copy each uploaded STEP into its own empty folder before reading it. Report a script error as one plain sentence plus the next action, never raw output.

## Workflow

1. **Old vs new.** The left column is always old, the right always new. Pass `run OLD NEW OUT`. The script prints a note when OLD's STEP header date is later than NEW's. If the dates and file names don't settle which is old, ask the user one question.
2. `python -I scripts/cadcmp.py run OLD.stp NEW.stp OUT` (about 20–60 s). It prints a JSON summary and writes `OUT/cad-compare-*.html`, `OUT/compare.json` (every auto-detected row, keyed P1… and W) and `OUT/edits.json` (created once).
3. `python -I scripts/cadcmp.py shot OUT` and read every `OUT/shotN.png`. Check that each part's views show the change, balloons don't sit on the part, and nothing is clipped.
4. **Make it read like an engineer wrote it.** Edit `OUT/edits.json` only, then re-run `run` (same OUT):
   - Name every part from its shape (main bracket, boss, ring, sub-bracket…), with a short `sub` (e.g. `3.0 mm sheet`) and a one-line `summary` for the overview list.
   - Rewrite generic rows into what changed in shop terms. For example, `Material removed 57.9 × 56.2 × 6.6` becomes `Top flange length · 57.9 → 52.5 (−5.4)`, and `Ø3 holes` becomes `Locating holes`. Only use numbers you measured. If you need one the script doesn't print, measure it with OCP first.
   - Hide rows that add nothing (`Volume`, `Small face offsets`, an `Envelope` that just restates another row). Keep any change the user would want to know about.
   - `badge: "Minor"` for changes under about 0.5 mm. `Redesigned` is set automatically when less than 60% of the volume is shared.
   - If a view hides the change, set `view` to another iso direction (e.g. `[-0.6, 1, 0.5]`) and re-run.
5. Deliver the HTML with SendUserFile as a file. Don't publish it as an artifact link, because customer CAD geometry shouldn't be hosted. In one or two lines, say what changed most and anything that was not detected.
6. Apply the user's comments the same way (edits.json → re-run → shot → check). If a comment needs something edits.json can't express (a new detection rule, layout), that is a skill change: say so and only change `cadcmp.py` if the user asks.

## edits.json

```
{"title": "...", "subtitle": "...", "old_label": "0006_2", "new_label": "0012_1", "notes": "", "density_kg_m3": 7850,
 "up": [0,0,1], "overview_view": [x,y,z], "file": "name.html",
 "parts": {"P1": {"name": "Main bracket", "sub": "3.0 mm sheet", "summary": "flange −5.4, Ø11", "badge": "Modified",
                  "view": [-0.6,1,0.5], "rows": {"D": {"feature": "Top flange length", "old": "57.9", "new": "52.5 (−5.4)"}},
                  "hide_rows": ["A","F"], "add_rows": [{"feature": "Corner radii", "old": "R2", "new": "R0.8"}], "hide": false},
           "W": {"name": "Welds", ...}}}
```
Part ids follow `compare.json`. Row letters are the balloon letters. Rows added with `add_rows` have no balloon. Ids stay stable as long as the two STEP files don't change.

## What it detects

- **Matching**: identical bodies first. The rest are paired by centroid, size and volume. Bodies under 2% of the largest volume (welds, beads, small hardware) go into one "Welds / small bodies" card, paired by position and long axis (optimal assignment).
- **Per changed part**: envelope (sorted L × W × H), holes and cylinders that changed size, length or position, holes that appear or disappear (grouped by Ø), material regions added or removed (boolean pieces), faces shifted by ≤ 0.35 mm (counted, not drawn), and volume.
- **Views**: the iso direction showing the most changed area. Old view: changed faces and regions in red. New view: in green. The overlay leaves out ≤ 0.35 mm slivers. Redesigned parts are tinted whole.
- **Overview**: both assemblies side by side, with numbered balloons that link to each card. Unchanged parts appear as thumbnails at the bottom.

## Not detected

Not detected: changes to embosses, louvres and forms other than as material regions or envelope, bend radius or angle as a named feature, threads, material or thickness specs, product names or metadata, and changes in bodies that moved as a whole with no shape change (they show as moved/reshaped). Parts with fully different body splits (one body becoming two) appear as removed plus added. Write anything you notice but did not measure as "not checked". Never present it as a finding.

## Rules

- Numbers only from geometry. Unknowns stay unknown.
- Keep the HTML one file, under 1 MB.
- Never edit the rendered HTML by hand. Change edits.json and re-run.

## scripts/cadcmp.py

```python
#!/usr/bin/env python3
"""cad-compare v1.1 - compare two STEP revisions, write an annotated HTML report.
usage: cadcmp.py run OLD.stp NEW.stp OUT [--swap]
       cadcmp.py shot OUT            (full-page PNG of the report, needs playwright)
Edit OUT/edits.json and re-run `run` to rename parts, rewrite rows, change views."""
import sys, os, re, json, math, io, base64, argparse
import numpy as np, vtk
from vtk.util.numpy_support import vtk_to_numpy
from PIL import Image
from OCP.STEPControl import STEPControl_Reader
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_SOLID, TopAbs_FACE, TopAbs_EDGE, TopAbs_REVERSED
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRep import BRep_Tool, BRep_Builder
from OCP.BRepTools import BRepTools
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Compound
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Cylinder
from OCP.GCPnts import GCPnts_TangentialDeflection
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Common

GREY, GHOST, RED, GRN, REDT, GRNT = '#cfccc3', '#e9e7e1', '#E24B4A', '#1D9E75', '#F09595', '#5DCAA5'
SMALL_FRAC, SLIVER_T, REDESIGN = 0.02, 0.35, 0.6


# ---------------- geometry
def it(s, t):
    e = TopExp_Explorer(s, t)
    while e.More():
        yield e.Current(); e.Next()


def props(s, surf=False):
    g = GProp_GProps()
    (BRepGProp.SurfaceProperties_s if surf else BRepGProp.VolumeProperties_s)(s, g)
    c = g.CentreOfMass(); return g.Mass(), np.array([c.X(), c.Y(), c.Z()])


def bbox(s):
    b = Bnd_Box(); BRepBndLib.Add_s(s, b, True); a, c = b.CornerMin(), b.CornerMax()
    return np.array([a.X(), a.Y(), a.Z()]), np.array([c.X(), c.Y(), c.Z()])


def comp(shapes):
    c = TopoDS_Compound(); b = BRep_Builder(); b.MakeCompound(c)
    for s in shapes: b.Add(c, s)
    return c


def cut(a, b): return BRepAlgoAPI_Cut(a, b).Shape()
def common(a, b): return BRepAlgoAPI_Common(a, b).Shape()


def step_stamp(p):
    txt = open(p, errors='ignore').read(4000)
    m = re.search(r"FILE_NAME\s*\(\s*(?:/\*.*?\*/)?\s*'([^']*)'\s*,\s*(?:/\*.*?\*/)?\s*'([^']*)'", txt, re.S)
    return (m.group(1), m.group(2)) if m else (os.path.basename(p), '')


def load(p):
    r = STEPControl_Reader(); r.ReadFile(p); r.TransferRoots()
    out = []
    for s in it(r.OneShape(), TopAbs_SOLID):
        v, c = props(s); a, b = bbox(s)
        out.append(dict(shape=s, vol=v, c=c, mn=a, mx=b, size=b - a, nf=sum(1 for _ in it(s, TopAbs_FACE))))
    out.sort(key=lambda d: -d['vol']); return out


def same_body(a, b):
    if abs(a['vol'] - b['vol']) > 1e-4 * a['vol'] + 0.05 or np.linalg.norm(a['c'] - b['c']) > 0.02 or np.abs(a['size'] - b['size']).max() > 0.02: return False
    # Holes moved evenly apart keep volume, centre and size: every face must also be where it was.
    fa, fb = ([(ar, c) for _, _, ar, c in faceinfo(x['shape'])] for x in (a, b))
    hit = lambda p, S: any(abs(p[0] - q[0]) < 0.05 + 1e-4 * p[0] and np.linalg.norm(p[1] - q[1]) < 0.02 for q in S)
    if len(fa) == len(fb) and all(hit(p, fb) for p in fa) and all(hit(q, fa) for q in fb): return True
    return sum(abs(props(s)[0]) for x, y in ((a, b), (b, a)) for s in it(cut(x['shape'], y['shape']), TopAbs_SOLID)) < 0.5  # same shape, faces split differently


def faceinfo(s):
    out = []
    for f in it(s, TopAbs_FACE):
        ar, c = props(f, True); out.append((f, BRepAdaptor_Surface(TopoDS.Face(f)).GetType(), ar, c))
    return out


def cylinders(s):
    """full cylinders grouped by axis: holes (material outside) and bosses"""
    grp = {}
    for f in it(s, TopAbs_FACE):
        face = TopoDS.Face(f); a = BRepAdaptor_Surface(face)
        if a.GetType() != GeomAbs_Cylinder: continue
        cy = a.Cylinder(); d = cy.Axis().Direction(); d = np.array([d.X(), d.Y(), d.Z()])
        i = np.argmax(np.abs(d)); d = d * np.sign(d[i])
        l = cy.Location(); p = np.array([l.X(), l.Y(), l.Z()]); p0 = p - (p @ d) * d
        u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
        ar, c = props(f, True)
        k = (round(cy.Radius() * 2, 2), tuple(np.round(d, 2)), tuple(np.round(p0, 1)), face.Orientation() == TopAbs_REVERSED)
        g = grp.setdefault(k, dict(dia=k[0], hole=k[3], span=0, faces=[], cs=[], ar=0, len=abs(v1 - v0)))
        g['span'] += math.degrees(u1 - u0); g['faces'].append(f); g['cs'].append(c * ar); g['ar'] += ar
    out = []
    for g in grp.values():
        if g['span'] >= 359:
            g['c'] = sum(g['cs']) / g['ar']; out.append(g)
    return out


# ---------------- mesh + render
_cache = {}


def mesh(shape):
    if id(shape) in _cache: return _cache[id(shape)][:4]
    BRepMesh_IncrementalMesh(shape, 0.03, False, 0.25, True)
    pts, tris, off = [], [], 0
    for f in it(shape, TopAbs_FACE):
        face = TopoDS.Face(f); loc = TopLoc_Location(); t = BRep_Tool.Triangulation_s(face, loc)
        if t is None: continue
        tr = loc.Transformation()
        for i in range(1, t.NbNodes() + 1):
            p = t.Node(i).Transformed(tr); pts.append((p.X(), p.Y(), p.Z()))
        rev = face.Orientation() == TopAbs_REVERSED
        for i in range(1, t.NbTriangles() + 1):
            a, b, c = t.Triangle(i).Get()
            tris.append((off + a - 1, off + c - 1, off + b - 1) if rev else (off + a - 1, off + b - 1, off + c - 1))
        off += t.NbNodes()
    lines = []
    for e in it(shape, TopAbs_EDGE):
        try:
            d = GCPnts_TangentialDeflection(BRepAdaptor_Curve(TopoDS.Edge(e)), 0.1, 0.02)
            lines.append([(d.Value(i).X(), d.Value(i).Y(), d.Value(i).Z()) for i in range(1, d.NbPoints() + 1)])
        except Exception:
            pass
    P, T = np.array(pts).reshape(-1, 3), np.array(tris, int).reshape(-1, 3)
    _cache[id(shape)] = (P, T, lines, vtkpolys(P, T, lines), shape)
    return P, T, lines, _cache[id(shape)][3]


def vtkpolys(P, T, lines):
    vp = vtk.vtkPoints()
    for p in P: vp.InsertNextPoint(*p)
    ca = vtk.vtkCellArray()
    for t in T:
        ca.InsertNextCell(3); [ca.InsertCellPoint(int(i)) for i in t]
    pd = vtk.vtkPolyData(); pd.SetPoints(vp); pd.SetPolys(ca)
    n = vtk.vtkPolyDataNormals(); n.SetInputData(pd); n.SetFeatureAngle(35); n.SplittingOn(); n.Update()
    lp, la = vtk.vtkPoints(), vtk.vtkCellArray()
    for ln in lines:
        ids = [lp.InsertNextPoint(*p) for p in ln]
        pl = vtk.vtkPolyLine(); pl.GetPointIds().SetNumberOfIds(len(ids))
        for k, i in enumerate(ids): pl.GetPointIds().SetId(k, i)
        la.InsertNextCell(pl)
    ld = vtk.vtkPolyData(); ld.SetPoints(lp); ld.SetLines(la)
    return (n.GetOutput() if len(T) else None), ld


def rgb(h): h = h.lstrip('#'); return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def render(items, d, up=(0, 0, 1), size=(520, 520), focus=None, pins=(), side=0.58, margin=1.12, ss=2):
    W, H = size[0] * ss, size[1] * ss
    ren = vtk.vtkRenderer(); ren.SetBackground(1, 1, 1)
    win = vtk.vtkRenderWindow(); win.SetOffScreenRendering(1); win.AddRenderer(ren); win.SetSize(W, H)
    allp = []
    for x in items:
        P, T, _, (pd, ld) = mesh(x['shape'])
        if pd is not None and x.get('surf', True):
            m = vtk.vtkPolyDataMapper(); m.SetInputData(pd); m.SetResolveCoincidentTopologyToPolygonOffset()
            a = vtk.vtkActor(); a.SetMapper(m); pr = a.GetProperty()
            pr.SetColor(*rgb(x['color'])); pr.SetOpacity(x.get('opacity', 1)); pr.SetAmbient(.35); pr.SetDiffuse(.7); pr.SetSpecular(.08)
            ren.AddActor(a)
        if x.get('edges', True):
            m = vtk.vtkPolyDataMapper(); m.SetInputData(ld); a = vtk.vtkActor(); a.SetMapper(m); pr = a.GetProperty()
            pr.SetColor(*rgb(x.get('edge_color', '#2c2c2a'))); pr.SetLineWidth(1.3 * ss); pr.SetOpacity(x.get('edge_opacity', 1)); ren.AddActor(a)
        if x.get('fit', True) and len(P): allp.append(P)
    if focus is not None:
        F = np.array(focus); lo_, hi_ = F.min(0), F.max(0)
        P = np.array([[x, y, z] for x in (lo_[0], hi_[0]) for y in (lo_[1], hi_[1]) for z in (lo_[2], hi_[2])])
    else:
        P = np.vstack(allp)
    c = (P.min(0) + P.max(0)) / 2
    d = np.array(d, float); d /= np.linalg.norm(d)
    u = np.array(up, float); u = u - d * (u @ d); u /= np.linalg.norm(u); r = np.cross(d, u)
    Q = P - c; c = c + r * ((Q @ r).max() + (Q @ r).min()) / 2 + u * ((Q @ u).max() + (Q @ u).min()) / 2
    hw, hh = np.ptp(Q @ r) / 2, np.ptp(Q @ u) / 2
    cam = ren.GetActiveCamera(); cam.ParallelProjectionOn(); cam.SetFocalPoint(*c); cam.SetPosition(*(c + d * 3000)); cam.SetViewUp(*u)
    cam.SetParallelScale(max(hh * margin, hw * H / W / side)); cam.SetClippingRange(1, 8000)
    vtk.vtkLightKit().AddLightsToRenderer(ren); win.Render()
    f = vtk.vtkWindowToImageFilter(); f.SetInput(win); f.ReadFrontBufferOff(); f.Update()
    img = f.GetOutput(); w_, h_, _ = img.GetDimensions()
    arr = vtk_to_numpy(img.GetPointData().GetScalars()).reshape(h_, w_, -1)[::-1, :, :3]
    im = Image.fromarray(arr.astype(np.uint8)).resize(size, Image.LANCZOS)
    out = []
    for p in pins:
        co = vtk.vtkCoordinate(); co.SetCoordinateSystemToWorld(); co.SetValue(*p)
        x, y = co.GetComputedDoubleDisplayValue(ren); out.append((x / ss, size[1] - y / ss))
    return im, out


def webp(im):
    b = io.BytesIO(); im.save(b, 'WEBP', quality=88); return 'data:image/webp;base64,' + base64.b64encode(b.getvalue()).decode()


DIRS = [(sx, sy, 0.6) for sx in (1, -1) for sy in (1, -1)] + [(sx, sy, -0.6) for sx in (1, -1) for sy in (1, -1)]


def best_dir(shapes, up):
    """iso direction showing the most highlighted area"""
    best, bd = -1, DIRS[0]
    for dd in DIRS:
        if up[2] and dd[2] < 0: continue
        d = np.array(dd, float); d /= np.linalg.norm(d); sc = 0
        for s in shapes:
            P, T, _, _ = mesh(s)
            if not len(T): continue
            n = np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]); sc += np.clip(n @ d, 0, None).sum()
        if sc > best: best, bd = sc, dd
    return list(bd)


# ---------------- comparison
def fmt(x): return f'{x:.1f}'.rstrip('0').rstrip('.') if abs(x - round(x)) > 0.05 else f'{round(x):.0f}'
def fdia(x): return 'Ø' + fmt(x)


def near_pt(shape, c):
    P = mesh(shape)[0]
    return tuple(P[np.argmin(np.linalg.norm(P - c, axis=1))]) if len(P) else tuple(c)


def match(O, N):
    pairs, uo, un = [], set(range(len(O))), set(range(len(N)))
    for i in list(uo):
        for j in list(un):
            if same_body(O[i], N[j]): pairs.append((i, j, True)); uo.discard(i); un.discard(j); break
    big = max(x['vol'] for x in O + N)
    cand = []
    for i in uo:
        for j in un:
            a, b = O[i], N[j]
            if (a['vol'] < SMALL_FRAC * big) != (b['vol'] < SMALL_FRAC * big): continue
            cost = np.linalg.norm(a['c'] - b['c']) + np.linalg.norm(a['size'] - b['size']) + 50 * abs(a['vol'] - b['vol']) / max(a['vol'], b['vol'])
            lim = 0.6 * max(np.linalg.norm(a['size']), np.linalg.norm(b['size'])) + (5 if a['vol'] < SMALL_FRAC * big else 30)
            if cost < lim: cand.append((cost, i, j))
    for _, i, j in sorted(cand):
        if i in uo and j in un: pairs.append((i, j, False)); uo.discard(i); un.discard(j)
    return pairs, sorted(uo), sorted(un), big


def solid_pieces(s):
    """boolean-difference solids thicker than the sliver limit"""
    out = []
    for p in it(s, TopAbs_SOLID):
        v, _ = props(p)
        if v >= 1 and 2 * v / props(p, True)[0] >= SLIVER_T: out.append(p)
    return out


def short_labels(a, b):
    """strip the common prefix/suffix of two file stems (at separators) -> revision labels + shared title"""
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]: i += 1
    while i > 0 and a[i - 1] not in '_- .': i -= 1
    j = 0
    while j < min(len(a), len(b)) - i and a[-1 - j] == b[-1 - j]: j += 1
    while j > 0 and a[len(a) - j] not in '_- .': j -= 1
    la, lb = a[i:len(a) - j].strip('_- .'), b[i:len(b) - j].strip('_- .')
    if not la or not lb or len(la) > 24 or len(lb) > 24: return a[:24], b[:24], b
    return la, lb, (a[:i] + a[len(a) - j:]).strip('_- .').replace('_-', ' ').replace('__', '_')


def diff_part(a, b):
    """a=old body, b=new body. returns rows, highlight data"""
    A, B = a['shape'], b['shape']
    com = common(A, B); vc = sum(props(s)[0] for s in it(com, TopAbs_SOLID))
    redesign = vc < REDESIGN * max(a['vol'], b['vol'])
    rows = []
    sa, sb = np.sort(a['size'])[::-1], np.sort(b['size'])[::-1]
    if np.abs(sa - sb).max() > 0.1:
        rows.append(dict(feature='Envelope', old=' × '.join(fmt(x) for x in sa), new=' × '.join(fmt(x) for x in sb), po=[], pn=[]))
    ca, cb = cylinders(A), cylinders(B)
    used_b, hl_o, hl_n, expl = set(), [], [], []
    for x in ca:
        best = None
        for k, y in enumerate(cb):
            if k in used_b or x['hole'] != y['hole']: continue
            dd = np.linalg.norm(x['c'] - y['c'])
            if dd < 0.6 and abs(x['dia'] - y['dia']) < 0.01 and abs(x['len'] - y['len']) < 0.6: best = (k, 'same'); break
            if dd < 0.6 and abs(x['dia'] - y['dia']) >= 0.01 and best is None: best = (k, 'dia')
            elif abs(x['dia'] - y['dia']) < 0.01 and dd < 25 and (best is None or best[1] == 'len'):
                best = (k, 'len' if abs(x['len'] - y['len']) > 0.2 and dd < x['len'] else 'mov')
        if best is None:
            continue
        k, kind = best; y = cb[k]; used_b.add(k); x['m'] = 1
        if kind == 'same': continue
        what = 'Hole' if x['hole'] else 'Ø cylinder'
        po, pn = [tuple(x['c'])], [tuple(y['c'])]
        if kind == 'dia':
            rows.append(dict(feature=what + ' size', old=fdia(x['dia']), new=fdia(y['dia']), po=po, pn=pn))
        elif kind == 'len':
            rows.append(dict(feature=f'{fdia(x["dia"])} {"hole" if x["hole"] else "cylinder"} length', old=fmt(x['len']), new=f'{fmt(y["len"])} ({y["len"] - x["len"]:+.1f})', po=po, pn=pn))
        else:
            dv = y['c'] - x['c']
            rows.append(dict(feature=f'{fdia(x["dia"])} {"hole" if x["hole"] else "cylinder"} position', old='base', new='moved ' + ' '.join(f'{"XYZ"[i]}{dv[i]:+.1f}' for i in range(3) if abs(dv[i]) > 0.3), po=po, pn=pn))
        hl_o += x['faces']; hl_n += y['faces']; expl += [x['c'], y['c']]
    lone_o = [x for x in ca if 'm' not in x and x['hole']]
    lone_n = [y for k, y in enumerate(cb) if k not in used_b and y['hole']]
    for grp, side in ((lone_o, 'o'), (lone_n, 'n')):
        by = {}
        for h in grp: by.setdefault(h['dia'], []).append(h)
        for dia, hs in by.items():
            n = len(hs); lab = f'{n}× {fdia(dia)}' if n > 1 else fdia(dia)
            rows.append(dict(feature=f'{fdia(dia)} hole{"s" if n > 1 else ""}', old=lab if side == 'o' else '—', new=lab if side == 'n' else '—',
                             po=[tuple(h['c']) for h in hs] if side == 'o' else [], pn=[tuple(h['c']) for h in hs] if side == 'n' else []))
            for h in hs: (hl_o if side == 'o' else hl_n).extend(h['faces']); expl.append(h['c'])
    regions = {'o': [], 'n': []}; sliver = 0
    if not redesign:
        for side, X, Y in (('o', A, B), ('n', B, A)):
            for p in it(cut(X, Y), TopAbs_SOLID):
                v, c = props(p)
                if v < 1: continue
                ar, _ = props(p, True); mn, mx = bbox(p)
                if 2 * v / ar < SLIVER_T: sliver += 1; continue
                if any(np.all(e >= mn - 0.6) and np.all(e <= mx + 0.6) for e in expl) and np.ptp(np.array([mn, mx]), 0).max() < 40: continue
                regions[side].append(p)
                sz = ' × '.join(fmt(x) for x in np.sort(mx - mn)[::-1])
                rows.append(dict(feature='Material ' + ('removed' if side == 'o' else 'added'), old=sz if side == 'o' else '—', new=sz if side == 'n' else '—',
                                 po=[near_pt(p, c)] if side == 'o' else [], pn=[near_pt(p, c)] if side == 'n' else []))
        if sliver:
            rows.append(dict(feature='Small face offsets', old='base', new=f'{sliver} region{"s" if sliver > 1 else ""} ≤ {SLIVER_T} mm', po=[], pn=[]))
    dv = b['vol'] - a['vol']
    if abs(dv) > 1: rows.append(dict(feature='Volume', old=f'{a["vol"]:.0f} mm³', new=f'{b["vol"]:.0f} mm³ ({dv:+.0f})', po=[], pn=[]))
    return dict(rows=rows, redesign=redesign, hl_o=hl_o, hl_n=hl_n, reg_o=regions['o'], reg_n=regions['n'], common=com)


def weld_rows(O, N, ro, rn):
    rows, cand, uo, un = [], [], set(ro), set(rn)
    for i in ro:
        for j in rn:
            d = np.linalg.norm(O[i]['c'] - N[j]['c'])
            cost = d + 20 * (np.argmax(O[i]['size']) != np.argmax(N[j]['size']))
            if d < 25: cand.append((cost, i, j))
    try:
        from scipy.optimize import linear_sum_assignment
        ro_, rn_ = sorted(ro), sorted(rn); C = np.full((len(ro_), len(rn_)), 1e6)
        for cst, i, j in cand: C[ro_.index(i), rn_.index(j)] = cst
        r_, c_ = linear_sum_assignment(C); cand = [(C[x, y], ro_[x], rn_[y]) for x, y in zip(r_, c_) if C[x, y] < 1e6]
    except ImportError:
        pass
    for d, i, j in sorted(cand):
        if i in uo and j in un:
            uo.discard(i); un.discard(j); a, b = O[i], N[j]; la, lb = a['size'].max(), b['size'].max()
            dv = b['c'] - a['c']; mv = ' '.join(f'{"XYZ"[k]}{dv[k]:+.1f}' for k in range(3) if abs(dv[k]) > 0.5)
            rows.append(dict(feature='Bead', old=f'{fmt(la)} long', new=(f'{fmt(lb)} long' if abs(la - lb) > 0.3 else 'same length') + (f', {mv}' if mv else ', reshaped'),
                             po=[tuple(a['c'])], pn=[tuple(b['c'])]))
    for i in sorted(uo): rows.append(dict(feature='Bead removed', old=f'{fmt(O[i]["size"].max())} long', new='—', po=[tuple(O[i]['c'])], pn=[]))
    for j in sorted(un): rows.append(dict(feature='Bead added', old='—', new=f'{fmt(N[j]["size"].max())} long', po=[], pn=[tuple(N[j]['c'])]))
    return rows


# ---------------- html
KC = {'old': RED, 'new': GRN, 'num': '#2c2c2a'}
CSS = '''*{box-sizing:border-box;min-width:0}body{margin:0;background:#f5f4f0;color:#1f1e1c;font:14px/1.45 -apple-system,"Segoe UI",Inter,Helvetica,Arial,sans-serif}
.wrap{max-width:1320px;margin:0 auto;padding:24px}.top{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;flex-wrap:wrap;margin-bottom:14px}
h1{font-size:22px;font-weight:600;margin:0}.st{color:#6b6a64;margin-top:2px}.chips{display:flex;gap:8px;flex-wrap:wrap}
.chip{background:#fff;border:1px solid #e3e1da;border-radius:8px;padding:6px 10px;font-size:13px}.chip b{font-weight:600}
.legend{display:flex;gap:16px;font-size:12.5px;color:#5f5e5a;margin:0 0 14px;flex-wrap:wrap}.legend i,.sw{display:inline-block;width:11px;height:11px;border-radius:3px;margin:0 5px 0 6px;vertical-align:-1px}
.card{background:#fff;border:1px solid #e3e1da;border-radius:12px;padding:14px 16px;margin-bottom:14px}
.card header{display:flex;align-items:center;gap:12px;margin-bottom:10px}
.num,.pn{width:28px;height:28px;border-radius:50%;background:#2c2c2a;color:#fff;display:grid;place-items:center;font-weight:600;flex:none;font-size:13px}
h2{font-size:16px;margin:0;font-weight:600}.sub{color:#6b6a64;font-size:12.5px}
.badge{margin-left:auto;font-size:12px;padding:3px 10px;border-radius:999px;font-weight:500}.mod{background:#FAEEDA;color:#854F0B}.red{background:#FCEBEB;color:#A32D2D}
.add{background:#E1F5EE;color:#085041}.min{background:#E6F1FB;color:#185FA5}
.tri{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.colh{font-size:13px;font-weight:600;text-align:center;margin-bottom:6px;padding:5px;border-radius:6px}
.colh.o{background:#FCEBEB;color:#A32D2D}.colh.v{background:#f1efe8;color:#5f5e5a;font-weight:500}.colh.n{background:#E1F5EE;color:#085041}
figure{margin:0}.iw{position:relative;border:1px solid #eeece6;border-radius:8px;overflow:hidden;background:#fff}.iw img{display:block;width:100%;height:auto}
.ann{position:absolute;inset:0;width:100%;height:100%}.ann text{fill:#fff;font:700 14px -apple-system,"Segoe UI",Inter,Arial,sans-serif}
.cmp{margin-top:12px;border-top:1px solid #eeece6}.row{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;padding:7px 0;border-bottom:1px solid #f1efe8;align-items:center}
.row .ov{text-align:right;color:#A32D2D;font-variant-numeric:tabular-nums}.row .nv{color:#085041;font-weight:600;font-variant-numeric:tabular-nums}.row .na{color:#b4b2a9;font-weight:400}
.row .ft{display:flex;align-items:center;gap:8px;justify-content:center;font-weight:600;font-size:13px;text-align:center}
.tl{flex:none;width:20px;height:20px;border-radius:50%;color:#fff;font-size:11px;font-weight:700;display:grid;place-items:center;background:#2c2c2a}
.ovg{display:grid;grid-template-columns:minmax(0,1fr) 230px minmax(0,1fr);gap:14px;align-items:center}.ovl{display:flex;flex-direction:column;gap:9px}
a.li{display:flex;gap:10px;align-items:center;font-weight:600;font-size:13.5px;color:inherit;text-decoration:none}a.li em{display:block;font-style:normal;font-weight:400;color:#6b6a64;font-size:12.5px}
.un{display:flex;gap:14px;align-items:center;flex-wrap:wrap}.un figure{width:130px}.un img{width:100%;border:1px solid #eeece6;border-radius:8px}
figcaption{font-size:12px;color:#6b6a64;text-align:center;margin-top:4px}.unl{font-weight:600;color:#6b6a64;width:90px}.foot{color:#8a8983;font-size:12px;margin-top:6px}
@media(max-width:800px){.tri,.ovg{grid-template-columns:1fr}.row{grid-template-columns:1fr 1.3fr 1fr;font-size:12.5px}}@media print{body{background:#fff}.card{break-inside:avoid}}'''


def esc(s): return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def balloons(im, anchors, kind, r=14, gap=36):
    W, H = im.size
    a = np.asarray(im.convert('L')); xs = np.where((a < 245).any(0))[0]
    x0, x1 = (xs.min(), xs.max()) if len(xs) else (0, W); cx = (x0 + x1) / 2
    sides = {'L': [], 'R': []}
    for lab, pts in anchors.items():
        if not pts: continue
        sides['L' if np.mean([p[0] for p in pts]) < cx else 'R'].append([lab, np.mean([p[1] for p in pts]), pts])
    col = KC[kind]; svg = ''
    for s, lst in sides.items():
        lst.sort(key=lambda t: t[1]); bx = max(r + 4, x0 - 46) if s == 'L' else min(W - r - 4, x1 + 46); ys = []
        for _, y, _ in lst: ys.append(max(r + 4, y if not ys else max(y, ys[-1] + gap)))
        over = (ys[-1] - (H - r - 4)) if ys else 0
        if over > 0: ys = [max(r + 4, y - over) for y in ys]
        for (lab, _, pts), by in zip(lst, ys):
            for px, py in pts:
                dx, dy = px - bx, py - by; L = max(1e-6, math.hypot(dx, dy))
                svg += f'<line x1="{bx + dx / L * r:.1f}" y1="{by + dy / L * r:.1f}" x2="{px:.1f}" y2="{py:.1f}" stroke="{col}" stroke-width="1.6" marker-end="url(#a{kind})"/>'
            svg += f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{r}" fill="{col}" stroke="#fff" stroke-width="2"/><text x="{bx:.1f}" y="{by + 4.6:.1f}" text-anchor="middle">{esc(lab)}</text>'
    return (f'<svg class="ann" viewBox="0 0 {W} {H}"><defs><marker id="a{kind}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
            f'<path d="M0,1 L10,5 L0,9 z" fill="{col}"/></marker></defs>{svg}</svg>')


def fig(items, d, up, pins=None, kind='old', size=(520, 520), **kw):
    pins = pins or {}; keys = [(k, p) for k, ps in pins.items() for p in ps]
    im, pp = render(items, d, up, size=size, pins=[p for _, p in keys], **kw)
    anchors = {}
    for (k, _), xy in zip(keys, pp): anchors.setdefault(k, []).append(xy)
    return f'<div class="iw"><img src="{webp(im)}" alt="">{balloons(im, anchors, kind) if anchors else ""}</div>'


def body_items(sh, hl_faces, regions, col):
    """grey body, hl faces + region solids coloured"""
    base = cut(sh, comp(regions)) if regions else sh
    ids = set()
    hl = [f for f in it(base, TopAbs_FACE) if any(f.IsSame(h) for h in hl_faces)]
    rest = [f for f in it(base, TopAbs_FACE) if not any(f.IsSame(h) for h in hl)]
    out = [dict(shape=comp(rest), color=GREY, edges=False)]
    if hl: out.append(dict(shape=comp(hl), color=col, edges=False))
    out += [dict(shape=r, color=col, edges=False) for r in regions]
    out.append(dict(shape=base, color=GREY, surf=False))
    return out


def run(a):
    old, new = a.old, a.new
    if a.swap: old, new = new, old
    so, sn = step_stamp(old), step_stamp(new)
    if so[1] and sn[1] and so[1] > sn[1] and not a.swap:
        print(f'note: OLD file is dated later ({so[1]} > {sn[1]}). Re-run with --swap if that is wrong.')
    os.makedirs(a.out, exist_ok=True)
    ep = os.path.join(a.out, 'edits.json')
    E = json.load(open(ep)) if os.path.exists(ep) else {}
    up = E.get('up', [0, 0, 1]); dens = E.get('density_kg_m3', 7850)
    O, N = load(old), load(new)
    pairs, ro, rn, big = match(O, N)
    small = lambda x: x['vol'] < SMALL_FRAC * big
    stem = lambda x: re.sub(r'\.(stp|step)$', '', os.path.basename(x), flags=re.I)
    alo, aln, atitle = short_labels(stem(so[0]), stem(sn[0]))
    lo = E.get('old_label') or alo; ln = E.get('new_label') or aln
    parts, unchanged = [], []
    for i, j, same in pairs:
        if same: unchanged.append(j); continue
        if small(O[i]): ro.append(i); rn.append(j); continue
        parts.append(dict(i=i, j=j))
    rbig_o = [i for i in ro if not small(O[i])]; rbig_n = [j for j in rn if not small(N[j])]
    ws_o = [i for i in ro if small(O[i])]; ws_n = [j for j in rn if small(N[j])]
    for i in rbig_o: parts.append(dict(i=i, j=None))
    for j in rbig_n: parts.append(dict(i=None, j=j))
    parts.sort(key=lambda p: -(N[p['j']]['vol'] if p['j'] is not None else O[p['i']]['vol']))
    report = dict(old=old, new=new, old_label=lo, new_label=ln, parts=[])
    cards, ovlist, ovpins = [], [], {}
    for n_, p in enumerate(parts, 1):
        pid = f'P{n_}'; pe = E.get('parts', {}).get(pid, {})
        if pe.get('hide'): continue
        a_ = O[p['i']] if p['i'] is not None else None; b_ = N[p['j']] if p['j'] is not None else None
        ref = b_ or a_
        if a_ and b_:
            D = diff_part(a_, b_); rows = D['rows']; badge = ('Redesigned', 'red') if D['redesign'] else ('Modified', 'mod')
        else:
            D = None; rows = [dict(feature='Body', old='present' if a_ else '—', new='present' if b_ else '—', po=[], pn=[])]
            badge = ('Removed', 'red') if a_ else ('Added', 'add')
        for k, r in enumerate(rows): r['id'] = chr(65 + k)
        for r in rows:
            r.update({k: v for k, v in pe.get('rows', {}).get(r['id'], {}).items() if k in ('feature', 'old', 'new')})
        rows = [r for r in rows if r['id'] not in pe.get('hide_rows', [])] + [dict(id='', po=[], pn=[], **x) for x in pe.get('add_rows', [])]
        name = pe.get('name', f'Part {n_}'); sub = pe.get('sub', ' × '.join(fmt(x) for x in np.sort(ref['size'])[::-1]) + f' · {ref["vol"] * dens * 1e-9:.3f} kg')
        badge = (pe['badge'], badge[1]) if 'badge' in pe else badge
        report['parts'].append(dict(id=pid, name=name, badge=badge[0], rows=[{k: r[k] for k in ('id', 'feature', 'old', 'new')} for r in rows]))
        ovlist.append((str(n_), name, pe.get('summary', rows[0]['feature'] + ' ' + rows[0]['new'] if rows else ''), pid)); ovpins[str(n_)] = [tuple(ref['c'])]
        po = {r['id']: r['po'] for r in rows if r['id'] and r['po']}; pn = {r['id']: r['pn'] for r in rows if r['id'] and r['pn']}
        if D:
            if D['redesign']:
                io_, in_ = [dict(shape=a_['shape'], color=RED)], [dict(shape=b_['shape'], color=GRN)]
            else:
                io_ = body_items(a_['shape'], D['hl_o'], D['reg_o'], RED); in_ = body_items(b_['shape'], D['hl_n'], D['reg_n'], GRN)
            if D['redesign']:
                iv = [dict(shape=D['common'], color=GREY), dict(shape=cut(a_['shape'], b_['shape']), color=RED, opacity=.75), dict(shape=cut(b_['shape'], a_['shape']), color=GRN)]
            else:
                ro_ = solid_pieces(cut(a_['shape'], b_['shape'])); rn_ = solid_pieces(cut(b_['shape'], a_['shape']))
                iv = [dict(shape=cut(b_['shape'], comp(rn_)) if rn_ else b_['shape'], color=GREY)] + [dict(shape=x, color=GRN) for x in rn_] + [dict(shape=x, color=RED, opacity=.75) for x in ro_]
            vd = pe.get('view') or best_dir([x['shape'] for x in io_ + in_ if x['color'] != GREY] or [b_['shape']], up)
            foc = np.vstack([a_['mn'], a_['mx'], b_['mn'], b_['mx']])
            imgs = [fig(io_, vd, up, po, 'old', focus=foc), fig(iv, vd, up, None, focus=foc), fig(in_, vd, up, pn, 'new', focus=foc)]
        else:
            vd = pe.get('view') or best_dir([ref['shape']], up)
            items = [dict(shape=ref['shape'], color=RED if a_ else GRN)]
            blank = '<div class="iw" style="aspect-ratio:1;display:grid;place-items:center;color:#b4b2a9">—</div>'
            f_ = fig(items, vd, up)
            imgs = [f_ if a_ else blank, f_, blank if a_ else f_]
        cards.append(card(n_, pid, name, sub, badge, imgs, rows, lo, ln))
    # welds / small bodies
    if ws_o or ws_n:
        pe = E.get('parts', {}).get('W', {})
        rows = weld_rows(O, N, ws_o, ws_n)
        for k, r in enumerate(rows): r['id'] = chr(65 + k) if k < 26 else f'{k}'
        for r in rows: r.update({k: v for k, v in pe.get('rows', {}).get(r['id'], {}).items() if k in ('feature', 'old', 'new')})
        rows = [r for r in rows if r['id'] not in pe.get('hide_rows', [])]
        n_ = len(cards) + 1; name = pe.get('name', 'Welds / small bodies')
        ctx = [x['shape'] for x in sorted(O, key=lambda x: -x['vol'])[:4]]
        ghost = lambda S: [dict(shape=x['shape'], color=GHOST, opacity=.4, edge_opacity=.2, fit=False) for x in S if not small(x)]
        sw = [dict(shape=N[j]['shape'], color='#888780', fit=False) for j in unchanged if small(N[j])]
        pts = np.vstack([O[i]['mn'] for i in ws_o] + [O[i]['mx'] for i in ws_o] + [N[j]['mn'] for j in ws_n] + [N[j]['mx'] for j in ws_n])
        foc = np.vstack([pts.min(0) - 15, pts.max(0) + 15])
        vd = pe.get('view') or best_dir([O[i]['shape'] for i in ws_o] + [N[j]['shape'] for j in ws_n], up)
        io_ = ghost(O) + sw + [dict(shape=O[i]['shape'], color=RED) for i in ws_o]
        in_ = ghost(N) + sw + [dict(shape=N[j]['shape'], color=GRN) for j in ws_n]
        iv = ghost(N) + sw + [dict(shape=O[i]['shape'], color=RED) for i in ws_o] + [dict(shape=N[j]['shape'], color=GRN) for j in ws_n]
        po = {r['id']: r['po'] for r in rows if r['po']}; pn = {r['id']: r['pn'] for r in rows if r['pn']}
        imgs = [fig(io_, vd, up, po, 'old', focus=foc, side=.7), fig(iv, vd, up, None, focus=foc, side=.7), fig(in_, vd, up, pn, 'new', focus=foc, side=.7)]
        cards.append(card(n_, 'W', name, pe.get('sub', f'{len(ws_o)} old / {len(ws_n)} new bodies differ · parts ghosted'), (pe.get('badge', 'Modified'), 'mod'), imgs, rows, lo, ln))
        ovlist.append((str(n_), name, pe.get('summary', f'{len(rows)} changes'), 'W')); ovpins[str(n_)] = [tuple(O[ws_o[0]]['c'] if ws_o else N[ws_n[0]]['c'])]
        report['parts'].append(dict(id='W', name=name, rows=[{k: r[k] for k in ('id', 'feature', 'old', 'new')} for r in rows]))
    # overview
    chg_o = {p['i'] for p in parts if p['i'] is not None} | set(ws_o); chg_n = {p['j'] for p in parts if p['j'] is not None} | set(ws_n)
    vo = E.get('overview_view') or best_dir([N[j]['shape'] for j in chg_n] or [N[0]['shape']], up)
    oo = [dict(shape=x['shape'], color=(REDT if not small(x) else RED) if k in chg_o else GREY) for k, x in enumerate(O)]
    on = [dict(shape=x['shape'], color=(GRNT if not small(x) else GRN) if k in chg_n else GREY) for k, x in enumerate(N)]
    lst = ''.join(f'<a class="li" href="#{pid}"><span class="pn">{n}</span><div>{esc(t)}<em>{esc(e)}</em></div></a>' for n, t, e, pid in ovlist)
    ov = (f'<section class="card"><div class="ovg"><div><div class="colh o">{esc(lo)} · old</div>{fig(oo, vo, up, ovpins, "num", size=(560, 640), side=.55)}</div>'
          f'<div class="ovl">{lst}</div><div><div class="colh n">{esc(ln)} · new</div>{fig(on, vo, up, ovpins, "num", size=(560, 640), side=.55)}</div></div></section>')
    # unchanged strip
    uthumbs = []
    for j in [j for j in unchanged if not small(N[j])][:8]:
        im, _ = render([dict(shape=N[j]['shape'], color=GREY)], best_dir([N[j]['shape']], up), up, size=(220, 220))
        uthumbs.append(f'<figure><img src="{webp(im)}" alt=""><figcaption>{" × ".join(fmt(x) for x in np.sort(N[j]["size"])[::-1])}</figcaption></figure>')
    nsu = sum(1 for j in unchanged if small(N[j]))
    un = f'<section class="card un"><div class="unl">Unchanged</div>{"".join(uthumbs)}<div class="sub">{len(unchanged) - nsu} parts{f" + {nsu} small bodies" if nsu else ""}</div></section>' if unchanged else ''
    mo, mn_ = sum(x['vol'] for x in O) * dens * 1e-9, sum(x['vol'] for x in N) * dens * 1e-9
    title = E.get('title', atitle)
    html = f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CAD compare · {esc(title)}</title><style>{CSS}</style></head><body><div class="wrap">
<div class="top"><div><h1>{esc(title)}</h1><div class="st">{esc(E.get('subtitle', ''))} <b style="color:#A32D2D">{esc(lo)}</b> {esc(so[1][:10])} → <b style="color:#085041">{esc(ln)}</b> {esc(sn[1][:10])}</div></div>
<div class="chips"><span class="chip"><b>{len(cards)}</b> changed</span><span class="chip"><b>{len(unchanged)}</b> unchanged bodies</span><span class="chip">Mass <b>{mo:.3f} → {mn_:.3f} kg</b></span></div></div>
<div class="legend"><span><i style="background:{RED}"></i>old · {esc(lo)} · always left</span><span><i style="background:{GRN}"></i>new · {esc(ln)} · always right</span><span><i style="background:{GREY}"></i>unchanged</span></div>
{ov}{"".join(cards)}{un}<div class="foot">{esc(E.get('notes', ''))} Bodies matched by position and size, compared by boolean difference in the shared assembly frame, mm. Mass at {dens} kg/m³.</div></div></body></html>'''
    fn = os.path.join(a.out, E.get('file', 'cad-compare-' + re.sub(r'[^A-Za-z0-9_-]+', '-', title)[:60] + '.html'))
    open(fn, 'w').write(html)
    json.dump(report, open(os.path.join(a.out, 'compare.json'), 'w'), indent=1, ensure_ascii=False)
    if not os.path.exists(ep):
        json.dump(dict(title=title, subtitle='', old_label=lo, new_label=ln, notes='', parts={x['id']: dict(name=x['name']) for x in report['parts']}), open(ep, 'w'), indent=1, ensure_ascii=False)
    print(json.dumps(dict(html=fn, kb=len(html) // 1024, changed=len(cards), unchanged=len(unchanged), mass=[round(mo, 3), round(mn_, 3)],
                          parts=[(x['id'], x['name'], len(x['rows'])) for x in report['parts']])))


def card(n, pid, name, sub, badge, imgs, rows, lo, ln):
    r = ''
    for x in rows:
        b = f'<span class="tl">{esc(x["id"])}</span>' if x['id'] and (x['po'] or x['pn']) else ''
        r += (f'<div class="row"><div class="ov{" na" if x["old"] == "—" else ""}">{esc(x["old"])}</div><div class="ft">{b}{esc(x["feature"])}</div>'
              f'<div class="nv{" na" if x["new"] == "—" else ""}">{esc(x["new"])}</div></div>')
    return (f'<section class="card" id="{pid}"><header><span class="num">{n}</span><div><h2>{esc(name)}</h2><div class="sub">{esc(sub)}</div></div>'
            f'<span class="badge {badge[1]}">{esc(badge[0])}</span></header><div class="tri"><div><div class="colh o">{esc(lo)} · old</div>{imgs[0]}</div>'
            f'<div><div class="colh v">Overlay ·<i class="sw" style="background:{RED}"></i>old only<i class="sw" style="background:{GRN}"></i>new only</div>{imgs[1]}</div>'
            f'<div><div class="colh n">{esc(ln)} · new</div>{imgs[2]}</div></div><div class="cmp">{r}</div></section>')


def shot(a):
    from playwright.sync_api import sync_playwright
    fn = max((f for f in os.listdir(a.out) if f.endswith('.html')), key=lambda f: os.path.getmtime(os.path.join(a.out, f)))
    with sync_playwright() as p:
        kw = {'executable_path': '/usr/bin/google-chrome'} if os.path.exists('/usr/bin/google-chrome') else {}
        b = p.chromium.launch(**kw); pg = b.new_page(viewport={'width': 1360, 'height': 900})
        pg.goto('file://' + os.path.abspath(os.path.join(a.out, fn))); pg.screenshot(path=os.path.join(a.out, 'shot.png'), full_page=True); b.close()
    im = Image.open(os.path.join(a.out, 'shot.png')); h = im.height
    for k, y in enumerate(range(0, h, 1500)): im.crop((0, y, im.width, min(h, y + 1500))).save(os.path.join(a.out, f'shot{k}.png'))
    print(f'{(h + 1499) // 1500} pages: {a.out}/shot0.png ...')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest='cmd', required=True)
    r = sp.add_parser('run'); r.add_argument('old'); r.add_argument('new'); r.add_argument('out'); r.add_argument('--swap', action='store_true')
    s = sp.add_parser('shot'); s.add_argument('out')
    a = ap.parse_args(); run(a) if a.cmd == 'run' else shot(a)
```
#!/usr/bin/env python3
"""Robot cell bed layout: repeat one station (its assembly/concept STEP) on base_half.py bases inside the bed.

Writes LAYOUT.html (self-contained Three.js viewer from the jsDelivr CDN, instanced meshes) and LAYOUT.step
(exact CAD of the whole side: every base, plate, pin, clamp, clamp tip and part, for checking in your CAD).
The station STEP's own seat plate is replaced by the base(s) from base_half.py.

Usage:
  bed_layout.py STATION.step BASE_DIR OUTDIR --seat BASE --bases 2 --gap 40 --bed 1400 700 --title "..."
BASE_DIR holds BASE.dxf + BASE.json from base_half.py (station offsets and origin shift come from BASE.json).
"""
from __future__ import annotations
import argparse, base64, json, sys
from pathlib import Path
import numpy as np
import ezdxf
from shapely.geometry import Polygon

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from export_step import read_step, write_step, solid
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopoDS import TopoDS
from OCP.BRep import BRep_Tool
from OCP.TopLoc import TopLoc_Location
from OCP.gp import gp_Trsf, gp_Vec
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform

COL = {'plate': '#8fa3b5', 'part': '#d98c3a', 'nut': '#b9bec4', 'pin': '#4a5560', 'tip': '#e0b62f', 'hw': '#c0392b', 'base': '#6f8193'}


def mesh(s, defl):
    BRepMesh_IncrementalMesh(s, defl, False, 0.5, True)
    P, I = [], []
    e = TopExp_Explorer(s, TopAbs_FACE)
    while e.More():
        f = TopoDS.Face_s(e.Current()); loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(f, loc)
        if tri:
            tr = loc.Transformation(); o = len(P)
            for i in range(1, tri.NbNodes() + 1):
                p = tri.Node(i).Transformed(tr); P.append((p.X(), p.Y(), p.Z()))
            rev = f.Orientation() == TopAbs_REVERSED
            for i in range(1, tri.NbTriangles() + 1):
                a, b, c = tri.Triangle(i).Get()
                I.append((o + a - 1, o + c - 1, o + b - 1) if rev else (o + a - 1, o + b - 1, o + c - 1))
        e.Next()
    return {'p': base64.b64encode(np.array(P, np.float32).tobytes()).decode(),
            'i': base64.b64encode(np.array(I, np.uint32).tobytes()).decode()}


def moved(s, dx, dy):
    t = gp_Trsf(); t.SetTranslation(gp_Vec(dx, dy, 0))
    return BRepBuilderAPI_Transform(s, t, True).Shape()


def base_solid(base_dir, thickness):
    doc = ezdxf.readfile(Path(base_dir) / 'BASE.dxf')
    rings = [Polygon([tuple(v[:2]) for v in e.get_points()]) for e in doc.modelspace().query('LWPOLYLINE[layer=="CUT"]')]
    outer = max(rings, key=lambda r: r.area)
    d = {'name': 'BASE', 'origin': [0, 0, -thickness / 2], 'u': [1, 0, 0], 'v': [0, 1, 0], 'w': [0, 0, 1],
         'outer': list(outer.exterior.coords)[:-1], 'holes': [list(r.exterior.coords)[:-1] for r in rings if r is not outer]}
    return solid(d, thickness), outer.bounds


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('station'); ap.add_argument('base_dir'); ap.add_argument('out')
    ap.add_argument('--seat', default='BASE', help="station seat plate name to drop")
    ap.add_argument('--bases', type=int, default=2); ap.add_argument('--gap', type=float, default=40.0)
    ap.add_argument('--bed', type=float, nargs=2, default=[1400.0, 700.0])
    ap.add_argument('--title', default='Robot bed layout')
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    rep = json.loads((Path(a.base_dir) / 'BASE.json').read_text())
    T = float(rep['size_mm'][2]); W, D = rep['size_mm'][:2]
    bsolid, _ = base_solid(a.base_dir, T)
    sx, sy = rep['base_origin_shift_mm']
    st = {k.split('/')[-1]: v for k, v in read_step(a.station).items()}
    st.pop(a.seat, None)
    kind = lambda k: ('tip' if '_TIP' in k else 'hw' if k.startswith('HW_') else 'part' if k == 'Part_0001'
                      else 'nut' if k.startswith('Part_') else 'pin' if k.startswith('REF_') else 'plate')
    total = a.bases * W + (a.bases - 1) * a.gap
    base_x = [-total / 2 + i * (W + a.gap) for i in range(a.bases)]          # base front-left corners (bed centred)
    by0 = -D / 2
    geoms = {k: {**mesh(v, 1.0 if k.startswith('HW_') else 0.3), 'c': COL[kind(k)]} for k, v in st.items()}
    geoms['BASE'] = {**mesh(bsolid, 0.5), 'c': COL['base']}
    inst, shapes = [], {}
    for bi, bx in enumerate(base_x):
        inst.append(['BASE', bx, by0]); shapes[f'B{bi + 1}_BASE'] = moved(bsolid, bx, by0)
        for si, (ox, oy) in enumerate(rep['station_offsets_mm']):
            dx, dy = bx + sx + ox, by0 + sy + oy
            for k, v in st.items():
                inst.append([k, dx, dy]); shapes[f'B{bi + 1}S{si + 1}_{k}'] = moved(v, dx, dy)
    write_step(out / 'LAYOUT.step', shapes, 'bed_layout')
    n = a.bases * rep['stations']
    summary = (f"{a.bases} identical bases {W:.0f} × {D:.0f} × {T:g} mm (~{rep['weight_kg']} kg each), {rep['stations']} stations each, "
               f"{n} per side, inside the {a.bed[0]:.0f} × {a.bed[1]:.0f} bed.")
    tpl = (HERE.parent / 'assets' / 'bed_layout_template.html').read_text()
    html = tpl.replace('__TITLE__', a.title).replace('__SUMMARY__', summary).replace(
        '__SCENE__', json.dumps({'g': geoms, 'i': inst, 'bed': a.bed}))
    (out / 'LAYOUT.html').write_text(html)
    fits = total <= a.bed[0] and D <= a.bed[1]
    print(f"{n} stations, bases span {total:.0f} x {D:.0f} mm, {'fits' if fits else 'DOES NOT FIT'} the {a.bed[0]:.0f} x {a.bed[1]:.0f} bed; html {len(html)} bytes")
    if not fits:
        sys.exit(2)


if __name__ == '__main__':
    main()

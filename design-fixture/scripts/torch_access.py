#!/usr/bin/env python3
"""Robot torch access screen for fillet welds (robot weld cell jobs).

Models the MIG torch as two coaxial cylinders - nozzle (default D25, from 15 mm off the joint to 75 mm) and
neck (default D40, 75 to 200 mm) - and tests every sample point of every seam against the fixture, clamp
hardware (open or closed as exported), clamp tips and pins. Workpiece bodies (Part_*) are not obstacles.

Each seam point tries work angle 45 deg / travel 0 first, then work 35/55/30/60 and travel +-15/+-30.
A point is "clear" at the first combination with no body closer than --clearance.

Seams JSON (fixture frame, mm):
  {"seams": [{"name": "nut", "points": [[x,y,z], ...], "out": [[ox,oy,oz], ...], "up": [ux,uy,uz]}]}
  out = unit normal of the wall face pointing away from the joint (per point), up = normal of the face the
  part sits on (one vector). Travel direction is taken along the polyline.
Helper: --hex-nut "x,y,z,af[,corner_angle_deg]" builds the seam round a hex nut foot (3 points per flat).

Usage: torch_access.py ASSEMBLY.step REPORT.json (--seams seams.json | --hex-nut ...) [--extra placed.step]
Report status is never "pass" for weld access as a whole: it lists clear/blocked points for the user and robot
programmer. It does not prove reach, wrist limits or cable routing.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_step import read_step
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib

TRIES = [(45, 0)] + [(w, t) for t in (0, 15, -15, 30, -30) for w in (35, 55, 45, 30, 60)]


def hex_nut_seam(x, y, z, af, corner_deg=0.0, per_flat=3):
    R = af / np.sqrt(3)
    c = [np.array([x + R * np.cos(np.radians(corner_deg + 60 * i)), y + R * np.sin(np.radians(corner_deg + 60 * i))]) for i in range(6)]
    pts, outs = [], []
    for i in range(6):
        a, b = c[i], c[(i + 1) % 6]
        n = (a + b) / 2 - np.array([x, y]); n /= np.linalg.norm(n)
        for f in (np.arange(per_flat) + 0.5) / per_flat:
            q = a + (b - a) * f
            pts.append([q[0], q[1], z]); outs.append([n[0], n[1], 0.0])
    return {"name": "hex_nut", "points": pts, "out": outs, "up": [0, 0, 1.0]}


def screen(step, seams, extra=None, nozzle=(12.5, 15, 75), neck=(20.0, 75, 200), clearance=1.0, standoff=2.0):
    shapes = {k.split('/')[-1]: v for k, v in read_step(step).items()}
    if extra:
        shapes.update({k.split('/')[-1]: v for k, v in read_step(extra).items() if not k.split('/')[-1].startswith('Part_')})
    obst = {k: v for k, v in shapes.items() if not k.startswith(('Part_', 'REF_source_'))}
    boxes = {}
    for k, v in obst.items():
        b = Bnd_Box(); BRepBndLib.Add_s(v, b); boxes[k] = b.Get()

    def hits(p, d):
        out = set()
        for r, s0, s1 in (nozzle, neck):
            a = p + d * s0
            c = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*a), gp_Dir(*d)), r, s1 - s0).Shape()
            lo = np.minimum(a, p + d * s1) - r; hi = np.maximum(a, p + d * s1) + r
            for k, v in obst.items():
                bx = boxes[k]
                if bx[0] > hi[0] or bx[3] < lo[0] or bx[1] > hi[1] or bx[4] < lo[1] or bx[2] > hi[2] or bx[5] < lo[2]:
                    continue
                m = BRepExtrema_DistShapeShape(c, v)
                if m.IsDone() and m.Value() < clearance:
                    out.add(k)
        return sorted(out)

    rows = []
    for seam in seams:
        P = np.array(seam["points"], float); O = np.array(seam["out"], float); up = np.array(seam["up"], float)
        for i, (p, o) in enumerate(zip(P, O)):
            t = P[(i + 1) % len(P)] - P[i - 1]; t -= up * (t @ up); t /= np.linalg.norm(t)
            q = p + o * standoff + up * standoff
            best, first = None, None
            for work, travel in TRIES:
                d = o * np.cos(np.radians(work)) + up * np.sin(np.radians(work))
                d = d * np.cos(np.radians(travel)) + t * np.sin(np.radians(travel)); d /= np.linalg.norm(d)
                h = hits(q, d)
                if first is None: first = h
                if not h:
                    best = {"work_deg": work, "travel_deg": travel}; break
            rows.append({"seam": seam["name"], "index": i, "point": [round(float(v), 3) for v in p],
                         "clear_at": best, "blocked_at_45_by": first})
    clear45 = sum(1 for r in rows if r["clear_at"] == {"work_deg": 45, "travel_deg": 0})
    blocked = [r for r in rows if r["clear_at"] is None]
    return {"torch": {"nozzle_diameter_mm": 2 * nozzle[0], "neck_diameter_mm": 2 * neck[0], "nozzle_from_joint_mm": nozzle[1],
                      "length_mm": neck[2], "clearance_mm": clearance},
            "points": len(rows), "clear_at_45": clear45, "clear_with_adjustment": len(rows) - clear45 - len(blocked),
            "blocked": len(blocked), "blocked_points": [{"seam": r["seam"], "index": r["index"], "point": r["point"], "by": r["blocked_at_45_by"]} for r in blocked],
            "rows": rows,
            "status": "unknown",
            "scope": "sample clearance only; reach, wrist limits, cable routing and the real clamp closing pose are not proved"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step"); ap.add_argument("report")
    ap.add_argument("--seams"); ap.add_argument("--hex-nut", action="append", default=[])
    ap.add_argument("--extra", help="extra STEP whose non-Part_ bodies are added as obstacles")
    a = ap.parse_args()
    seams = json.loads(Path(a.seams).read_text())["seams"] if a.seams else []
    for h in a.hex_nut:
        v = [float(x) for x in h.split(",")]
        seams.append(hex_nut_seam(*v))
    if not seams:
        ap.error("give --seams or --hex-nut")
    r = screen(a.step, seams, a.extra)
    Path(a.report).write_text(json.dumps(r, indent=1))
    print(f"torch access: {r['points']} points, {r['clear_at_45']} clear at 45 deg, {r['clear_with_adjustment']} clear with angle change, {r['blocked']} blocked")


if __name__ == "__main__":
    main()

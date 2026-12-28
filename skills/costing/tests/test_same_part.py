"""A left and a right hand part, or a moved hole, must not be counted as one part."""
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/step_geometry.py'


class SamePart(unittest.TestCase):
    def step(self, path, *solids):
        from OCP.BRep import BRep_Builder
        from OCP.TopoDS import TopoDS_Compound
        c = TopoDS_Compound(); b = BRep_Builder(); b.MakeCompound(c)
        for s in solids: b.Add(c, s)
        w = STEPControl_Writer(); w.Transfer(c, STEPControl_AsIs); w.Write(str(path))

    def bracket(self, hole=(20, 40), mirror=False, turn=0, shift=0):
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
        from OCP.gp import gp_Ax1, gp_Trsf
        s = BRepAlgoAPI_Fuse(BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 100, 60, 3).Shape(), BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 100, 3, 40).Shape()).Shape()
        s = BRepAlgoAPI_Cut(s, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(hole[0], hole[1], -1), gp_Dir(0, 0, 1)), 5, 5).Shape()).Shape()
        moves = [gp_Trsf(), gp_Trsf(), gp_Trsf()]
        if mirror: moves[0].SetMirror(gp_Ax2(gp_Pnt(50, 0, 0), gp_Dir(1, 0, 0)))
        moves[1].SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), math.radians(turn)); moves[2].SetTranslation(gp_Vec(shift, 0, 0))
        for m in moves: s = BRepBuilderAPI_Transform(s, m, True).Shape()
        return s

    def quantities(self, *solids):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'a.step'; self.step(p, *solids); return self.read(p)

    def test_left_and_right_hand_are_two_items(self):
        self.assertEqual(self.quantities(self.bracket(), self.bracket(mirror=True, shift=200)), [1, 1])

    def test_hole_in_another_place_is_another_item(self):
        self.assertEqual(self.quantities(self.bracket(), self.bracket(hole=(50, 30), shift=200)), [1, 1])

    def test_turned_copy_is_the_same_item(self):
        self.assertEqual(self.quantities(self.bracket(), self.bracket(turn=90, shift=300), self.bracket(turn=180, shift=600)), [3])

    def read(self, path):
        r = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True, check=True)
        return sorted(b['qty'] for b in json.loads(r.stdout[r.stdout.index('{'):])['bodies'])

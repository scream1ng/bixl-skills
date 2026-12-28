"""Runs the engine embedded in SKILL.md. Needs cadquery-ocp 8.x, vtk, numpy and Pillow."""
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

SKILL = Path(__file__).resolve().parents[1] / 'SKILL.md'
code = max(re.findall(r'```python\n(.*?)```', SKILL.read_text(encoding='utf-8'), re.S), key=len)
engine = types.ModuleType('cadcmp'); exec(compile(code, 'cadcmp.py', 'exec'), engine.__dict__)


def plate(*holes):
    s = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 120, 60, 3).Shape()
    for x in holes:
        s = BRepAlgoAPI_Cut(s, BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, 30, -1), gp_Dir(0, 0, 1)), 5.5, 8).Shape()).Shape()
    return s


class Compare(unittest.TestCase):
    def pairs(self, old, new):
        with tempfile.TemporaryDirectory() as d:
            sides = []
            for n, s in (('a', old), ('b', new)):
                w = STEPControl_Writer(); w.Transfer(s, STEPControl_AsIs); w.Write(f'{d}/{n}.stp'); sides.append(engine.load(f'{d}/{n}.stp'))
            pairs, *_ = engine.match(*sides)
            i, j, same = pairs[0]
            return same, [] if same else [r['feature'] for r in engine.diff_part(sides[0][i], sides[1][j])['rows']]

    def test_same_file_is_unchanged(self):
        self.assertEqual(self.pairs(plate(40, 80), plate(40, 80)), (True, []))

    def test_wider_hole_spacing_is_a_change(self):
        # Volume, centre and size all stay the same when two holes move evenly apart.
        same, rows = self.pairs(plate(40, 80), plate(25, 95))
        self.assertFalse(same)
        self.assertEqual(rows, ['Ø11 hole position'] * 2)


if __name__ == '__main__':
    unittest.main()

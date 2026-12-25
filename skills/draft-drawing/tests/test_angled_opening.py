"""A rectangular hole cut at an angle to the part must not stop the drawing."""
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent / 'scripts'))
import math
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf
import workflow


def plate(path, angle):
    """120 x 80 x 3 plate with one 20 x 10 hole turned by `angle` degrees about its centre (60, 40)."""
    turn = gp_Trsf(); turn.SetRotation(gp_Ax1(gp_Pnt(60, 40, 0), gp_Dir(0, 0, 1)), math.radians(angle))
    hole = BRepBuilderAPI_Transform(BRepPrimAPI_MakeBox(gp_Pnt(50, 35, -1), 20, 10, 5).Shape(), turn, True).Shape()
    w = STEPControl_Writer(); w.Transfer(BRepAlgoAPI_Cut(BRepPrimAPI_MakeBox(120, 80, 3).Shape(), hole).Shape(), STEPControl_AsIs); w.Write(str(path))


class AngledOpening(unittest.TestCase):
    def draw(self, angle):
        with tempfile.TemporaryDirectory() as d:
            plate(Path(d) / 'p.step', angle)
            return workflow.render(Path(d) / 'p.step', Path(d))[0]

    def test_square_to_the_part(self):
        self.assertIn(self.draw(0)['items'][0]['rectangles'][0]['long_dir'][-1], 'XYZ')

    def test_turned_30_degrees_still_draws(self):
        r = self.draw(30)['items'][0]['rectangles'][0]
        self.assertEqual((r['long_dir'], r['length_mm'], r['width_mm']), ('oblique', 20.0, 10.0))


if __name__ == '__main__':
    unittest.main()

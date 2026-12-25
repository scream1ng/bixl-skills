"""Nuts, studs and weld beads in a customer STEP are not reviewed as laser-cut plates."""
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
try:
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.gp import gp_Pnt
    from dfm_check import check_file
except ImportError:
    check_file = None


def sharp_l(x, size, t):
    return BRepAlgoAPI_Fuse(BRepPrimAPI_MakeBox(gp_Pnt(x, 0, 0), size, size, t).Shape(), BRepPrimAPI_MakeBox(gp_Pnt(x, 0, 0), t, size, size).Shape()).Shape()


def review(*shapes):
    with tempfile.TemporaryDirectory() as d:
        w = STEPControl_Writer()
        for s in shapes: w.Transfer(s, STEPControl_AsIs)
        w.Write(str(Path(d) / 'p.step')); return check_file(Path(d) / 'p.step')


@unittest.skipIf(check_file is None, 'OCP not installed')
class SmallBodies(unittest.TestCase):
    def test_hardware_beside_a_plate_is_listed_not_reviewed(self):
        r = review(BRepPrimAPI_MakeBox(gp_Pnt(100, 0, 0), 200, 150, 3).Shape(), sharp_l(0, 8, 1.5), sharp_l(20, 8, 1.5))
        self.assertEqual((r['issues'], len(r['by_body']), len(r['small_bodies_not_reviewed'])), (0, 1, 2))

    def test_a_real_second_part_is_still_reviewed(self):
        r = review(BRepPrimAPI_MakeBox(gp_Pnt(100, 0, 0), 200, 150, 3).Shape(), sharp_l(0, 40, 2))
        self.assertEqual([i['rule'] for b in r['by_body'] for i in b['issues']], ['no bend radii'])
        self.assertEqual(r['small_bodies_not_reviewed'], [])


if __name__ == '__main__':
    unittest.main()

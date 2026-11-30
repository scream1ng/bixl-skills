"""sheet_metal.py: flat pattern, outputs and shop-rule checks; run in the CAD environment."""
import importlib.util
import math
import tempfile
import unittest
from pathlib import Path

path = Path(__file__).resolve().parents[1] / 'scripts/sheet_metal.py'
spec = importlib.util.spec_from_file_location('sheet_metal', path)
sm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sm)

T, R, K = 3.0, 2.6, 0.42


def bracket(flange=30.0, hole_y=None, inset=0.0, relief=False):
    """100 x 60 base with one 90° flange off the y=60 edge; `inset` shortens the bend from both ends."""
    p = sm.SheetPart('bracket', T, R, K)
    p.root('base', (0, 0, 0), (1, 0, 0), (0, 1, 0))
    p.set_poly('base', [(0, 0, 0), (100, 0, 0), (100, 60, 0), (0, 60, 0)])
    E0, E1 = (inset, 60, 0), (100 - inset, 60, 0)
    p.bend('base', 'flange', (0, 60, 0), (100, 60, 0), (50, 100, 0), 90, E0=E0, E1=E1)
    p.set_poly('flange', [(inset, 60, 0), (100 - inset, 60, 0), (100 - inset, 60, flange), (inset, 60, flange)])
    if relief:
        sb = R + T
        for x0, x1 in ((0, inset), (100 - inset, 100)):
            p.cut_poly('base', [(x0, 60 - sb - 1.5, 0), (x1, 60 - sb - 1.5, 0), (x1, 60, 0), (x0, 60, 0)])
    if hole_y is not None:
        p.hole('base', (50, hole_y, 0), 8)
    return p.finalize()


def tray(corner_relief):
    """Base with two adjacent flanges meeting at one corner."""
    p = sm.SheetPart('tray', T, R, K)
    p.root('base', (0, 0, 0), (1, 0, 0), (0, 1, 0))
    p.set_poly('base', [(0, 0, 0), (100, 0, 0), (100, 80, 0), (0, 80, 0)])
    c = (R + T + 1.5) if corner_relief else 0.0
    p.bend('base', 'f1', (0, 80, 0), (100, 80, 0), (50, 120, 0), 90, E0=(0, 80, 0), E1=(100 - c, 80, 0))
    p.set_poly('f1', [(0, 80, 0), (100 - c, 80, 0), (100 - c, 80, 25), (0, 80, 25)])
    p.bend('base', 'f2', (100, 0, 0), (100, 80, 0), (140, 40, 0), 90, E0=(100, 0, 0), E1=(100, 80 - c, 0))
    p.set_poly('f2', [(100, 0, 0), (100, 80 - c, 0), (100, 80 - c, 25), (100, 0, 25)])
    if corner_relief:
        p.cut_poly('base', [(100 - c, 80 - c, 0), (101, 80 - c, 0), (101, 81, 0), (100 - c, 81, 0)])
    return p.finalize()


def rules(part):
    return sorted({i['rule'] for i in part.check(die_v=16)['issues']})


class SheetMetalTests(unittest.TestCase):
    def test_flat_length_uses_bend_allowance(self):
        p = bracket()
        sb, BA = R + T, math.pi / 2 * (R + K * T)
        _, miny, _, maxy = p.flat.bounds
        self.assertAlmostEqual(maxy - miny, (60 - sb) + BA + (30 - sb), places=3)

    def test_clean_bracket_passes_and_matches_solid(self):
        p = bracket()
        res = p.check(die_v=16, solid=p.solid())
        self.assertTrue(res['ok'], res['issues'])
        self.assertEqual(res['bend_ends'], 2)

    def test_outputs(self):
        p = bracket()
        with tempfile.TemporaryDirectory() as d:
            s = p.export_step(Path(d) / 'b.step'); p.dxf(Path(d) / 'b.dxf')
            self.assertTrue(s.is_valid)
            import ezdxf
            layers = {e.dxf.layer for e in ezdxf.readfile(Path(d) / 'b.dxf').modelspace()}
            self.assertEqual(layers, {'CUT', 'BEND', 'TEXT'})

    def test_inset_bend_without_relief_fails(self):
        self.assertIn('corner relief', rules(bracket(inset=20)))

    def test_inset_bend_with_relief_passes(self):
        self.assertEqual(rules(bracket(inset=20, relief=True)), [])

    def test_meeting_flanges_need_corner_relief(self):
        self.assertIn('bend spacing', rules(tray(corner_relief=False)))
        self.assertEqual(rules(tray(corner_relief=True)), [])

    def test_hole_near_bend(self):
        self.assertIn('hole near bend', rules(bracket(hole_y=48)))
        self.assertEqual(rules(bracket(hole_y=30)), [])

    def test_short_flange(self):
        self.assertIn('short flange', rules(bracket(flange=8)))

    def test_point_off_face_rejected(self):
        p = sm.SheetPart('x', T, R, K)
        p.root('base', (0, 0, 0), (1, 0, 0), (0, 1, 0))
        with self.assertRaises(ValueError):
            p.set_poly('base', [(0, 0, 0), (10, 0, 5), (10, 10, 0)])


if __name__ == '__main__':
    unittest.main()

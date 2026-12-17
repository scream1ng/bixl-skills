"""v1.11: separate base thickness, clamp-tip solids, base_half, torch access helpers."""
import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from build import build
from fixture_common import load_spec, validate_spec, plate_thickness
from export_step import read_step, write_step
from validate_delivery import validate
import tabs_slots
import base_half
import torch_access


def thick_base(spec, t=10.0):
    s = copy.deepcopy(spec)
    s['base_thickness_mm'] = t
    seat = {p.get('seat') for p in s['plates'] if p.get('seat')}
    for p in s['plates']:
        if p['name'] in seat:
            p['origin'][2] = -t / 2
    return s


class BaseThicknessTests(unittest.TestCase):
    def setUp(self):
        self.spec = load_spec(ROOT / 'examples/flat-plate/spec.json')

    def test_plate_thickness_and_engagement(self):
        s = thick_base(self.spec)
        validate_spec(s)
        seat = next(p for p in s['plates'] if p['name'] in {q.get('seat') for q in s['plates']})
        other = next(p for p in s['plates'] if p is not seat)
        self.assertEqual(plate_thickness(s, seat), 10.0)
        self.assertEqual(plate_thickness(s, other), s['thickness_mm'])
        self.assertAlmostEqual(tabs_slots.params(s)['engagement_mm'], 9.8)
        self.assertAlmostEqual(tabs_slots.params(self.spec)['engagement_mm'], 4.8)

    def test_base_origin_must_put_top_at_zero(self):
        s = thick_base(self.spec)
        seat = next(p for p in s['plates'] if p['name'] in {q.get('seat') for q in s['plates']})
        seat['origin'][2] = -2.5
        with self.assertRaisesRegex(ValueError, 'base origin z'):
            validate_spec(s)


class ThickBasePipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(); cls.root = Path(cls.temp.name)
        src = ROOT / 'examples/flat-plate'
        for f in src.iterdir():
            if f.is_file():
                shutil.copy(f, cls.root / f.name)
        spec = thick_base(json.loads((cls.root / 'spec.json').read_text()))
        (cls.root / 'spec.json').write_text(json.dumps(spec))
        cls.result = build(cls.root / 'spec.json', cls.root / 'out', log=lambda *x: None)
        cls.delivery = Path(cls.result['delivery'])

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_two_dxfs_and_valid_delivery(self):
        names = sorted(p.name for p in self.delivery.glob('*.dxf'))
        self.assertEqual(len(names), 2)
        self.assertTrue(any(n.endswith('-base.dxf') for n in names))
        self.assertEqual(validate(self.delivery), [])

    def test_base_solid_is_ten_mm(self):
        from OCP.Bnd import Bnd_Box
        from OCP.BRepBndLib import BRepBndLib
        step = next(self.delivery.glob('*.step'))
        shapes = {k.split('/')[-1]: v for k, v in read_step(step).items()}
        spec = load_spec(self.root / 'spec.json')
        seat = next(p['name'] for p in spec['plates'] if p['name'] in {q.get('seat') for q in spec['plates']})
        b = Bnd_Box(); BRepBndLib.Add_s(shapes[seat], b); g = b.Get()
        self.assertAlmostEqual(g[5] - g[2], 10.0, places=3)
        self.assertAlmostEqual(g[5], 0.0, places=3)


class TipAndRobotTools(unittest.TestCase):
    def test_hex_seam(self):
        s = torch_access.hex_nut_seam(0, 0, 50, 41.0)
        self.assertEqual(len(s['points']), 18)
        for p, o in zip(s['points'], s['out']):
            self.assertAlmostEqual((p[0] * o[0] + p[1] * o[1]), 20.5, places=6)   # every point on a flat, 20.5 out

    def test_clamp_tip_solid_exported(self):
        import export_step
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCP.gp import gp_Pnt
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            for f in (ROOT / 'examples/flat-plate').iterdir():
                if f.is_file():
                    shutil.copy(f, t / f.name)
            spec = load_spec(t / 'spec.json')
            if not spec.get('clamps'):
                self.skipTest('example has no clamp')
            tag = spec['clamps'][0]['tag']
            placed = t / spec['workpiece']['placed_step']
            shapes = {k.split('/')[-1]: v for k, v in read_step(placed).items()}
            shapes[f'HW_{tag}_TIP'] = BRepPrimAPI_MakeBox(gp_Pnt(500, 500, 500), gp_Pnt(510, 510, 510)).Shape()
            shapes['HW_X9_TIP'] = BRepPrimAPI_MakeBox(gp_Pnt(600, 600, 600), gp_Pnt(610, 610, 610)).Shape()
            write_step(placed, shapes)
            export_step.export(spec, t / 'a.step')
            names = {k.split('/')[-1] for k in read_step(t / 'a.step')}
            self.assertIn(f'HW_{tag}_TIP', names)
            self.assertNotIn('HW_X9_TIP', names)   # only tips of clamps in the spec are carried

    def test_base_half_layout(self):
        spec = load_spec(ROOT / 'examples/flat-plate/spec.json')
        with tempfile.TemporaryDirectory() as t:
            out = build(ROOT / 'examples/flat-plate/spec.json', Path(t) / 'b', log=lambda *x: None, step=False)
            built = copy.deepcopy(spec); built['plates'] = out['plates']
            seat = next(p for p in built['plates'] if p['name'] in {q.get('seat') for q in built['plates']})
            sb = base_half.Polygon(seat['outer']).bounds
            pitch = sb[2] - sb[0] + 40
            res = base_half.build(built, 2, 1, pitch, 0.0, 10.0)
            rep = base_half.write(res, Path(t) / 'bh')
            self.assertEqual(rep['stations'], 2)
            self.assertEqual(rep['tab_slots'], 2 * (len(seat['holes']) - len(seat.get('windows', []))))
            self.assertTrue((Path(t) / 'bh' / 'BASE.dxf').is_file())
            for g in res['mount'] + res['windows']:
                self.assertTrue(all(g.distance(h) >= 5 - 1e-6 for h in res['holes']))


if __name__ == '__main__':
    unittest.main()

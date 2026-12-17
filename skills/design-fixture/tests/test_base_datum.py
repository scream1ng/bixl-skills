"""v1.18: base plate follows the part's A/B/C datums; whole-mm sizes, reference edges, etching and setting-out sheet."""
import copy
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import base_datum as bd
import base_half
from preview import blockers
from shapely.geometry import MultiLineString, Polygon


def example():
    return json.loads((ROOT / 'examples/flat-plate/spec.json').read_text())


def base(spec):
    return next(d for d in spec['plates'] if d['name'] == 'BASE')


def box(a, b):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    return BRepPrimAPI_MakeBox(gp_Pnt(*a), gp_Pnt(*b)).Shape()


class Edges(unittest.TestCase):
    def test_example_sizes(self):
        r = bd.audit(example())
        self.assertEqual(r['status'], 'pass', r)
        self.assertEqual((r['items']['primary']['height_mm'], r['items']['secondary']['offset_mm'], r['items']['tertiary']['offset_mm']), (65, 70, 80))

    def test_height_is_taken_from_the_underside(self):
        s = example(); s['base_thickness_mm'] = 10; base(s)['origin'][2] = -5.0
        self.assertEqual(bd.audit(s)['items']['primary']['height_mm'], 70)

    def test_odd_offset_names_the_next_whole_size(self):
        s = example(); base(s)['outer'] = [[-160, -120.4], [160, -120.4], [160, 150.3], [-160, 150.3]]
        r = bd.audit(s)
        self.assertEqual(r['items']['secondary']['status'], 'fail'); self.assertIn('make it 71', r['next_action'])
        self.assertEqual(blockers({'base_datum': r})[0]['items'], ['secondary'])

    def test_skewed_part_fails_both_edges(self):
        s = example(); c, n = math.cos(math.radians(8)), math.sin(math.radians(8))
        base(s)['u'], base(s)['v'] = [c, n, 0], [-n, c, 0]
        r = bd.audit(s)
        self.assertEqual([r['items'][k]['status'] for k in ('secondary', 'tertiary')], ['fail', 'fail'])

    def test_whole_fixture_turned_together_still_passes(self):
        s = example(); a = math.radians(30); M = [[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]
        rot = lambda p: [M[0][0] * p[0] + M[0][1] * p[1], M[1][0] * p[0] + M[1][1] * p[1], p[2]]
        base(s)['u'], base(s)['v'] = rot([1, 0, 0]), rot([0, 1, 0])
        for k in s['contacts']: k['contact'], k['normal'] = rot(k['contact']), rot(k['normal'])
        self.assertEqual(bd.audit(s)['status'], 'pass')

    def test_notched_edge_fails_then_far_edge_is_used(self):
        s = example()
        teeth = [[-160, -120], [-60, -120], [-60, -100], [-20, -100], [-20, -120], [60, -120], [60, -100], [100, -100], [100, -120], [160, -120]]
        base(s)['outer'] = teeth + [[160, 150], [-160, 150]]
        r = bd.audit(s)['items']['secondary']
        self.assertEqual((r['status'], r['offset_mm'], r['out'][1]), ('pass', 200, 1.0))
        base(s)['outer'] = teeth + [[160, 130], [0, 150], [-160, 130]]
        self.assertIn('no straight base edge', bd.audit(s)['items']['secondary']['reason'])

    def test_tilted_primary_and_waiver(self):
        s = example()
        for k in s['contacts'][:3]: k['normal'] = [0, math.sin(.2), math.cos(.2)]
        self.assertEqual(bd.audit(s)['items']['primary']['status'], 'fail')
        s['base_datum_waivers'] = [{'item': 'primary', 'user_quote': 'tilt it for the torch'}]
        self.assertEqual(bd.audit(s)['status'], 'exception')
        s['base_datum_waivers'][0]['user_quote'] = ' '
        with self.assertRaises(ValueError): bd.audit(s)

    def test_tertiary_not_square(self):
        s = example()
        next(c for c in s['contacts'] if c['name'] == 'C1')['normal'] = [math.cos(.1), math.sin(.1), 0]
        base(s)['outer'] = [[-160, -120], [160, -120], [160, 150], [-160 - 270 * math.tan(.1), 150]]
        self.assertIn('not square', bd.audit(s)['items']['tertiary']['reason'])

    def test_missing_tertiary_is_unknown_not_pass(self):
        s = example(); s['contacts'] = [c for c in s['contacts'] if c['name'] != 'C1']
        r = bd.audit(s); self.assertEqual(r['status'], 'unknown'); self.assertIn('tertiary', r['next_action'])

    def test_hole_datum_measures_to_pin_centre(self):
        s = example(); s['contacts'] = s['contacts'][:3]
        s['pin_locators'] = [{'id': 'P1', 'type': 'round', 'part': 'Plate'}, {'id': 'P2', 'type': 'diamond', 'relief_direction': [1, 0, 0], 'part': 'Plate'}]
        s['pin_bearings'] = [{'pin': 'P1', 'point': [-60, -20, 60], 'axis': [0, 0, 1]}, {'pin': 'P2', 'point': [60, -20, 60], 'axis': [0, 0, 1]}]
        r = bd.audit(s)
        self.assertEqual((r['status'], r['items']['secondary']['offset_mm'], r['items']['tertiary']['offset_mm']), ('pass', 100, 100))
        rows = {(x['id'], x['axis']): x['setup_mm'] for x in bd.setting_out(s, r)}
        self.assertEqual((rows['P2', 'X'], rows['P2', 'Y']), (220, 100))

    def test_bad_settings(self):
        for cfg in ({'method': 'sideways'}, {'limit_mm': -1}, {'part': 'Nope'}):
            with self.assertRaises(ValueError): bd.audit({**example(), 'base_datum': cfg})


class Solids(unittest.TestCase):
    def shapes(self, **extra):
        return {'BASE': box((-160, -120, -5), (160, 150, 0)), 'Part_Plate': box((-400, -50, 60), (80, 50, 66)), **extra}

    def test_overhang_blocks_light_fixture_only(self):
        sh = self.shapes(HW_T1_HANDLE=box((0, -140, 20), (10, -100, 30)))
        r = bd.audit(example(), sh)
        self.assertEqual(r['method'], 'on_edge'); self.assertEqual(r['items']['overhang']['status'], 'fail')
        self.assertEqual([(o['solid'], o['past_mm']) for o in r['items']['overhang']['solids']], [('HW_T1_HANDLE', 20.0)])   # workpiece ignored
        r = bd.audit({**example(), 'base_datum': {'max_edge_kg': 1}}, sh)
        self.assertEqual((r['method'], r['items']['overhang']['status']), ('flat', 'pass'))

    def test_solid_below_the_base_rocks(self):
        r = bd.audit(example(), self.shapes(REF_PIN_1=box((0, 0, -8), (5, 5, 10))))
        self.assertEqual(r['items']['underside']['status'], 'fail')


class Outputs(unittest.TestCase):
    def test_etch_marks_fit_and_do_not_collide(self):
        from nest_dxf import stroke_text
        s = example(); r = bd.audit(s); marks, missing = bd.etch_marks(Polygon(base(s)['outer']), r)
        self.assertEqual(([m['text'] for m in marks], missing), (['B 70', 'C 80', 'A 65'], []))
        g = [MultiLineString(stroke_text(m['text'], m['height_mm'], m['at'], m['angle'])[0]) for m in marks]
        self.assertTrue(all(Polygon(base(s)['outer']).covers(x) for x in g))
        self.assertTrue(all(g[i].distance(g[j]) > 10 for i in range(3) for j in range(i)))
        from nest_dxf import GLYPHS
        self.assertNotIn(GLYPHS['B'], [GLYPHS[d] for d in '0123456789'])

    def test_sheet(self):
        s = example(); s['project_id'] = 'A<b>'; text = bd.sheet(s)
        self.assertIn('A&lt;b&gt;', text); self.assertNotIn('A<b>', text); self.assertNotIn('&plusmn;', text)
        for name in ('A1', 'A2', 'A3', 'B1', 'B2', 'C1'): self.assertIn(f'<td>{name}</td>', text)
        s['base_datum'] = {'limit_mm': 0.2}; self.assertIn('&plusmn;0.2', bd.sheet(s))
        s['contacts'] = s['contacts'][:3]; self.assertEqual(bd.sheet(s), '')

    def test_planned_edges_without_a_base(self):
        s = example(); s['plates'] = []
        p = bd.plan(s, [(-80, -50), (80, 50)], 60)
        self.assertEqual([(e['name'], e['offset_mm'], e['planned']) for e in p['edges']], [('B', 15, True), ('C', 15, True)])
        self.assertEqual(p['table']['height_mm'] % 10, 0); self.assertEqual(p['notes'], [])

    def test_robot_base_sizes_are_whole(self):
        s = example()
        for c in s['contacts']: c['contact'] = [c['contact'][0] + .37, c['contact'][1] - .21, c['contact'][2]]
        res = base_half.build(s, 1, 1, 200.0, 0.0, 10.0, mount='subplate')
        self.assertEqual(res['D'], round(res['D']))
        for k in 'BC':
            row = res['datum_edges'][0][k]; self.assertEqual(row['status'], 'pass', row)
        import ezdxf
        with tempfile.TemporaryDirectory() as t:
            rep = base_half.write(res, t)
            self.assertEqual(len(rep['datum_etched']), 2)
            self.assertTrue(len(ezdxf.readfile(Path(t) / 'BASE.dxf').modelspace().query('LWPOLYLINE[layer=="ETCH"]')))


class PrintedBase(unittest.TestCase):
    def test_printed_base_is_square_and_whole(self):
        from export_step import read_step
        from printed_body_check import check
        from printed_offset_body import build
        from test_v116 import spec_for
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); s = spec_for(t)
            s['contacts'].append({'name': 'C1', 'contact': [20.0, 0.0, 1.5], 'normal': [0, 1, 0], 'part': 'Strap', 'rib': 'BODY_MAIN', 'role': 'Tertiary'})
            (t / 'spec.json').write_text(json.dumps(s)); body = build(t / 'spec.json')['body']
            r = bd.audit(s, read_step(body))
            self.assertEqual([r['items'][k]['status'] for k in ('primary', 'secondary', 'tertiary')], ['pass'] * 3, r)
            self.assertEqual(check(t / 'spec.json')['fails'], [])


if __name__ == '__main__':
    unittest.main()

"""v1.18: automatic base cutouts keep the rim, webs and everything that stands on the base; spare base is reported."""
import json
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import base_datum
import base_half
import base_lighten as bl
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union


def example():
    return json.loads((ROOT / 'examples/flat-plate/spec.json').read_text())


class Lighten(unittest.TestCase):
    """Cutouts on the drawn rectangle; trimming has its own tests below."""
    def setUp(self):
        self.spec = example(); self.spec['base_trim'] = False; self.seat = bl.seat_plate(self.spec)

    def test_clearances_and_one_piece(self):
        r = bl.lighten(self.spec); w = [Polygon(x) for x in self.seat['windows']]
        self.assertTrue(w); self.assertLess(r['base_kg'], r['base_kg_before'])
        outline = Polygon(self.seat['outer']); self.seat['holes'] = [h for h in self.seat['holes'] if h not in self.seat['windows']]
        _, feet = bl.keep_out(self.spec, self.seat)
        for i, g in enumerate(w):
            self.assertGreaterEqual(g.distance(outline.exterior), bl.RIM - 1e-3)
            self.assertGreaterEqual(min(g.distance(f) for f in feet), bl.UPRIGHT - 0.1)
            self.assertTrue(all(g.distance(o) >= bl.WEB - 1e-3 for o in w[:i]))
        self.assertEqual(outline.difference(unary_union(w)).geom_type, 'Polygon')

    def test_repeat_gives_the_same_base(self):
        bl.lighten(self.spec); once = json.dumps(self.seat['holes']); bl.lighten(self.spec)
        self.assertEqual(once, json.dumps(self.seat['holes']))

    def test_pins_base_datums_and_base_mounted_clamp_stay_on_steel(self):
        self.spec['pin_bearings'] = [{'pin': 'P', 'point': [120, 0, 0], 'axis': [0, 0, 1]}]
        self.spec['contacts'].append({'name': 'A9', 'contact': [-135, 100, 0], 'normal': [0, 0, 1], 'rib': self.seat['name']})
        self.spec['clamps'][0].update(mount_plate=self.seat['name'], contact=[120, -60, 0], arm_direction=[0, 1, 0])
        bl.lighten(self.spec); w = unary_union([Polygon(x) for x in self.seat.get('windows', [])])
        for p in ((120, 0), (-135, 100)): self.assertGreaterEqual(w.distance(Point(p)), bl.POINT - 0.1)

    def test_off_switch_and_spare(self):
        self.spec['base_lighten'] = False; r = bl.lighten(self.spec)
        self.assertEqual((r['windows'], r['base_kg']), (0, r['base_kg_before'])); self.assertNotIn('windows', self.seat)
        self.assertEqual(r['spare_mm'], {'-X': 45, '+X': 95})

    def test_reference_edges_survive(self):
        bl.lighten(self.spec); self.assertEqual(base_datum.audit(self.spec)['status'], 'pass')

    def test_robot_base_ignores_station_cutouts(self):
        plain = base_half.build(example(), 1, 1, 200.0, 0.0, 10.0, mount='subplate')
        bl.lighten(self.spec); cut = base_half.build(self.spec, 1, 1, 200.0, 0.0, 10.0, mount='subplate')
        self.assertEqual((len(plain['holes']), plain['weight_kg']), (len(cut['holes']), cut['weight_kg']))


class Trim(unittest.TestCase):
    def setUp(self):
        self.spec = example(); self.seat = bl.seat_plate(self.spec); self.drawn = Polygon(self.seat['outer'])

    def test_smaller_shape_keeps_the_datum_relation(self):
        r = bl.lighten(self.spec); shape = Polygon(self.seat['outer']); a = base_datum.audit(self.spec)
        self.assertEqual(a['status'], 'pass', a); self.assertLess(shape.area, 0.6 * self.drawn.area); self.assertTrue(self.drawn.covers(shape))
        self.assertEqual(r['spare_mm'], {})
        b, c = a['items']['secondary'], a['items']['tertiary']
        for e in (b, c):
            self.assertGreaterEqual(e['straight_mm'], bl.KEEP_EDGE * e['extent_mm'] - 1e-6); self.assertEqual(e['offset_mm'], round(e['offset_mm']))
        self.assertTrue(any(Point(p).distance(Point(q)) < 0.01 for p in b['ends'] for q in c['ends']))       # edges meet square
        _, feet = bl.keep_out(self.spec, self.seat)
        self.assertTrue(all(shape.buffer(-bl.UPRIGHT + 0.1).covers(f) for f in feet))

    def test_turned_fixture_trims_the_same(self):
        area = lambda s: (bl.lighten(s), Polygon(bl.seat_plate(s)['outer']).area)[1]
        want = area(example()); a = math.radians(30); c, s = math.cos(a), math.sin(a)
        rot = lambda p: [c * p[0] - s * p[1], s * p[0] + c * p[1], p[2]]
        t = example(); seat = bl.seat_plate(t); seat['outer'] = [rot([*p, 0])[:2] for p in seat['outer']]
        for d in t['plates']:
            if d is not seat: d['origin'] = rot(d['origin'])
            if d is not seat: d['u'], d['v'], d['w'] = rot(d['u']), rot(d['v']), rot(d['w'])
        for k in t['contacts']: k['contact'], k['normal'] = rot(k['contact']), rot(k['normal'])
        self.assertAlmostEqual(area(t), want, delta=1.0); self.assertEqual(base_datum.audit(t)['status'], 'pass')

    def test_left_alone_when_drawn_to_shape_off_or_no_datums(self):
        self.seat['outer'] = [[-160, -120], [160, -120], [160, 60], [80, 150], [-160, 150]]; self.assertIn('drawn to shape', bl.lighten(self.spec)['trim'])
        s = example(); s['contacts'] = s['contacts'][:3]; self.assertIn('needs a B and a C', bl.lighten(s)['trim'])
        s = example(); s['base_trim'] = False; bl.lighten(s); self.assertEqual(Polygon(bl.seat_plate(s)['outer']).area, self.drawn.area)

    def test_repeat_is_stable(self):
        bl.lighten(self.spec); once = json.dumps(self.seat); bl.lighten(self.spec); self.assertEqual(once, json.dumps(self.seat))

    def test_tipping_is_caught(self):
        from test_base_datum import box
        sh = {'BASE': box((-160, -120, -5), (160, 150, 0)), 'Part_Plate': box((-80, -50, 60), (80, 50, 66))}
        self.assertEqual(base_datum.audit(self.spec, sh)['items']['stability']['status'], 'pass')
        sh['Part_Plate'] = box((150, -50, 60), (900, 50, 100))
        self.assertIn('centre of gravity', base_datum.audit(self.spec, sh)['items']['stability']['reason'])
        self.spec['base_datum'] = {'bolted': True}; self.assertEqual(base_datum.audit(self.spec, sh)['items']['stability']['status'], 'pass')
        self.seat['outer'] = [[-160, -120], [160, -120], [160, 20], [-160, 20]]; self.spec['base_datum'] = {}
        sh['Part_Plate'] = box((-80, -50, 60), (80, 50, 66))
        self.assertIn('clamp T1', base_datum.audit(self.spec, sh)['items']['stability']['reason'])


if __name__ == '__main__':
    unittest.main()

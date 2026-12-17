"""v1.19: base bending screen, joined rib grid, and base shape chosen by stiffness."""
import copy
import json
import math
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import base_lighten as bl
import base_stiffness as bs
from preview import blockers


def example():
    s = json.loads((ROOT / 'examples/flat-plate/spec.json').read_text()); s.pop('base_stiffness_exception'); return s


def joined(s):
    by = {d['name']: d for d in s['plates']}
    for n in ('X1', 'X2'): by[n]['outer'] = [[-92, 0], [-92, 40], [122, 40], [122, 0]]
    by['XS']['outer'] = [[-115, 0], [-115, 40], [55, 40], [55, 0]]; by['XC']['outer'] = [[-80, 0], [-80, 40], [30, 40], [30, 0]]
    s['joints'] += [{'a': a, 'b': b, 'xy': xy} for a, b, xy in (('XS', 'X1', [-12, -70]), ('XS', 'X2', [12, -70]), ('XK', 'X1', [-12, 95]),
                                                               ('XK', 'X2', [12, 95]), ('XS', 'XC', [-100, -70]))]
    return s


class Beam(unittest.TestCase):
    def test_bare_plate_matches_the_hand_formula(self):
        s = {'thickness_mm': 5, 'base_thickness_mm': 10, 'plates': []}
        seat = {'name': 'BASE', 'origin': [0, 0, -5], 'outer': [[0, 0], [300, 0], [300, 200], [0, 200]], 'holes': []}
        s['plates'] = [seat, {'name': 'R', 'seat': 'BASE', 'origin': [0, 1000, 0], 'u': [0, 1, 0], 'outer': [[0, 0], [1, 0], [1, 1]]}]
        row = bs.measure(s, seat)[0]
        self.assertAlmostEqual(row['deflection_mm'], 1000 * 300 ** 3 / (48 * 205000 * 200 * 10 ** 3 / 12), delta=0.003)

    def test_rib_inertia(self):
        self.assertAlmostEqual(bs.rib_inertia({'outer': [[0, 0], [100, 0], [100, 40], [0, 40]]}, 5, 50), 5 * 40 ** 3 / 12, places=3)

    def test_turned_base_gives_the_same_answer(self):
        want = [r['deflection_mm'] for r in bs.audit(example())['directions']]
        s = example(); a = math.radians(30); c, n = math.cos(a), math.sin(a); rot = lambda p: [c * p[0] - n * p[1], n * p[0] + c * p[1], *p[2:]]
        seat = bl.seat_plate(s); seat['outer'] = [rot(p) for p in seat['outer']]
        for d in s['plates']:
            if d is not seat: d['origin'], d['u'] = rot(d['origin']), rot(d['u'])
        np.testing.assert_allclose(sorted(r['deflection_mm'] for r in bs.audit(s)['directions']), sorted(want), atol=0.01)


class Grid(unittest.TestCase):
    def test_separate_groups_fail_and_are_named(self):
        s = example(); bl.lighten(s); r = bs.audit(s)
        self.assertEqual((r['status'], len(r['rib_groups'])), ('fail', 4)); self.assertIn('K1 + K2 + XK', r['next_action'])
        self.assertEqual(blockers({'base_stiffness': r})[0]['check'], 'base_stiffness')

    def test_joined_grid_passes_on_the_trimmed_base(self):
        s = joined(example()); rep = bl.lighten(s); r = bs.audit(s)
        self.assertEqual((r['status'], len(r['rib_groups']), rep['trim']), ('pass', 1, 'trimmed'))
        self.assertLess(max(x['deflection_mm'] for x in r['directions']), 0.05)

    def test_exception_needs_words_and_never_passes(self):
        s = example(); s['base_stiffness_exception'] = {'reason': 'light tack jig'}; self.assertEqual(bs.audit(s)['status'], 'exception')
        s['base_stiffness_exception'] = {'reason': ' '}
        with self.assertRaises(ValueError): bs.audit(s)
        with self.assertRaises(ValueError): bs.audit({**example(), 'base_stiffness': {'limit_mm': 0}})

    def test_bolted_robot_base(self):
        self.assertEqual(bs.audit({**example(), 'base_datum': {'bolted': True}})['status'], 'pass')


class Choice(unittest.TestCase):
    def pick(self, limit):
        s = example(); s['base_stiffness'] = {'limit_mm': limit}; r = bl.lighten(s)
        return r, max(x['deflection_mm'] for x in bs.audit(s)['directions'])

    def test_keeps_more_plate_when_the_limit_needs_it(self):
        loose, d = self.pick(1.0); self.assertEqual(loose['trim'], 'trimmed'); self.assertTrue(loose['stiff_enough'])
        s = example(); s['base_trim'] = False; s['base_lighten'] = False; bl.lighten(s)
        solid = max(x['deflection_mm'] for x in bs.audit(s)['directions']); self.assertLess(solid, d)
        full, got = self.pick(round((solid + d) / 2, 3))
        self.assertTrue(full['stiff_enough']); self.assertLessEqual(got, (solid + d) / 2 + 1e-3); self.assertGreaterEqual(full['base_kg'], loose['base_kg'])


if __name__ == '__main__':
    unittest.main()

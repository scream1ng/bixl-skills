"""v1.20: two long through-ribs double as clamp cheeks; parallel uprights keep a 25 mm working gap."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import brace_merge
import cap_joints
from preview import generate


class JoinedGrid(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads((ROOT / 'examples/joined-grid/spec.json').read_text()); self.by = {d['name']: d for d in self.spec['plates']}

    def test_concept_passes_without_exceptions(self):
        with tempfile.TemporaryDirectory() as t:
            r = generate(ROOT / 'examples/joined-grid/spec.json', t, render=False)
        self.assertEqual(r['blocking'], [])
        for k in ('brace_merge', 'base_stiffness', 'base_datum', 'cross_support', 'cap_joints', 'interference', 'material_width'): self.assertEqual(r['checks'][k], 'pass', k)
        self.assertEqual(len(r['stiffness']['rib_groups']), 1)

    def test_long_ribs_carry_no_datum(self):
        used = {c.get('rib') for c in self.spec['contacts']}; self.assertFalse(used & {'K1', 'K2'})

    def test_brace_beside_a_cheek_is_stopped(self):
        cap_joints.design(self.spec, lambda *a: None)          # marks K1/K2 as clamp cheeks, as the concept run does
        near = copy.deepcopy(self.by['K1']); near['name'] = 'X9'; near['origin'][0] = -12.0; self.spec['plates'].append(near)   # the old 5 mm gap
        r = brace_merge.audit(self.spec); self.assertEqual(r['status'], 'fail')
        self.assertIn(('K1', 'X9', 5.0), [(p['a'], p['b'], p.get('face_gap_mm')) for p in r['pairs']])
        near['brace_merge_exception'] = {'with': 'K1', 'reason': 'user said ok'}
        self.assertEqual(brace_merge.audit(self.spec)['status'], 'unknown')

    def test_ribs_in_line_or_spaced_out_are_fine(self):
        far = copy.deepcopy(self.by['XK']); far['name'] = 'X9'; far['origin'][1] = 125.0; self.spec['plates'].append(far)
        self.assertNotIn('X9', [p['b'] for p in brace_merge.audit(self.spec)['pairs'] if 'face_gap_mm' in p])


if __name__ == '__main__':
    unittest.main()

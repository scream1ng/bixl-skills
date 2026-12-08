"""v1.15: robot sub-plate base (one per half, M6 holes, dowels, M10 key notches) and bed layout key-access check."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from build import build
from fixture_common import load_spec
import base_half

SUB = json.loads((ROOT / 'references/hardware/robot-subplate.json').read_text())


def built_spec(t):
    spec = load_spec(ROOT / 'examples/flat-plate/spec.json')
    out = build(ROOT / 'examples/flat-plate/spec.json', Path(t) / 'b', log=lambda *x: None, step=True)
    b = copy.deepcopy(spec); b['plates'] = out['plates']
    return b, out


class SubplateBase(unittest.TestCase):
    def test_holes_notches_and_fit(self):
        with tempfile.TemporaryDirectory() as t:
            spec, _ = built_spec(t)
            res = base_half.build(spec, 1, 1, 200.0, 0.0, 10.0, mount='subplate')
            rep = base_half.write(res, Path(t) / 'bh')
            self.assertEqual(rep['size_mm'][0], 696)
            self.assertEqual(rep['corner_slots'], 0)
            sp = rep['subplate']
            self.assertEqual(sp['m6_holes'], 6)
            self.assertEqual(sp['dowel_holes'], 2)
            self.assertIn('M6 x 25', sp['bolt'])
            x0, y0 = sp['half_origin_mm']
            got = sorted((round(m.centroid.x + x0, 3), round(m.centroid.y + y0, 3)) for m in res['mount'][:6])
            want = sorted((float(x), float(y)) for x in SUB['mount_holes']['per_half_x_mm'] for y in SUB['mount_holes']['y_mm'])
            self.assertEqual(got, want)
            dw = SUB['dowels']['per_half_mm']
            got_d = sorted((round(m.centroid.x + x0, 3), round(m.centroid.y + y0, 3)) for m in res['mount'][6:])
            self.assertEqual(got_d, sorted(tuple(map(float, dw[k])) for k in ('round', 'slot')))
            # base stays out of every M10 key zone in both halves (one base fits either half)
            r = SUB['hold_down_bolts']['key_zone_dia_mm'] / 2
            outline = res['outline']
            for half in (0, 700):
                for x, y in SUB['hold_down_bolts']['centres_mm']:
                    if half <= x < half + 700:
                        c = base_half.Point(x - half - x0, y - y0)
                        self.assertGreaterEqual(outline.distance(c), r - 1e-6)
            for g in res['windows']:
                self.assertTrue(all(g.distance(m) > 10 for m in res['mount']))

    def test_no_dowels_and_too_wide(self):
        with tempfile.TemporaryDirectory() as t:
            spec, _ = built_spec(t)
            res = base_half.build(spec, 1, 1, 200.0, 0.0, 10.0, mount='subplate', dowels=False)
            self.assertEqual(len(res['mount']), 6)
            with self.assertRaises(ValueError):
                base_half.build(spec, 8, 1, 200.0, 0.0, 10.0, mount='subplate')

    def test_bed_layout_left_half(self):
        with tempfile.TemporaryDirectory() as t:
            spec, out = built_spec(t)
            (Path(t) / 'ev.json').write_text(json.dumps(spec))
            r = subprocess.run([sys.executable, str(ROOT / 'scripts/base_half.py'), str(Path(t) / 'ev.json'), str(Path(t) / 'bh'),
                                '--cols', '1', '--pitch', '200'], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            step = next(Path(t, 'b').rglob('*.step'))
            seat = next(p['name'] for p in spec['plates'] if p['name'] in {q.get('seat') for q in spec['plates']})
            for n in (1, 2):
                r = subprocess.run([sys.executable, str(ROOT / 'scripts/bed_layout.py'), str(step), str(Path(t) / 'bh'),
                                    str(Path(t) / f'lay{n}'), '--seat', seat, '--bases', str(n)], capture_output=True, text=True)
                self.assertIn(r.returncode, (0, 3), r.stdout + r.stderr)
                self.assertTrue((Path(t) / f'lay{n}' / 'LAYOUT.step').is_file())


if __name__ == '__main__':
    unittest.main()

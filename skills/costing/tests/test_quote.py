"""quote.py and render_report.py: totals must match the calculator and the page must be well formed."""
import json
import math
import re
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / 'scripts'))
from calculate import calculate
from quote import run
from render_report import render

EX = ROOT / 'examples/bracket'


class QuoteTests(unittest.TestCase):
    def setUp(self):
        self.spec = json.loads((EX / 'quote.json').read_text())

    def test_matches_separate_handling_row(self):
        # The v1.3 example charged handling in its own row; v1.4 puts it in the laser run. Same money.
        old = calculate(json.loads((EX / 'input.json').read_text()))
        new = run(self.spec)['quantities']['100']['result']
        self.assertAlmostEqual(old['per_assembly'], new['per_assembly'], places=6)

    def test_handling_is_whole_sheets(self):
        for q, v in run(self.spec)['quantities'].items():
            r = v['result']; row = next(x for x in r['rows'] if x['id'] == 'bracket-laser')
            sheets = math.ceil(int(q) / 54)
            self.assertAlmostEqual(row['cycle_seconds']['sheet_load_unload'] * int(q), sheets * 600, places=6)

    def test_laser_setup_per_part_number(self):
        # User rule v1.6: 0.25 h laser setup per part number per run, even when parts share one sheet.
        spec = json.loads(json.dumps(self.spec)); spec['quantities'] = [1]
        spec['base']['components'].append({'id': 'plate', 'name': 'Plate', 'parent_id': 'assembly',
                                           'quantity_per_parent': 1, 'make_buy': 'make'})
        row = dict(next(r for r in spec['base']['rows'] if r['id'] == 'bracket-laser'), id='plate-laser', component_id='plate')
        spec['base']['rows'].append(row)
        spec['stock'][0]['parts']['plate'] = {'per_sheet': 54, 'laser_row': 'plate-laser'}
        r = run(spec)['quantities']['1']['result']
        setup = next(x for x in r['rows'] if x['id'].endswith('-laser-setup'))
        self.assertAlmostEqual(setup['batch_cost'], 2 * 0.25 * (56.91 + 154.06), places=6)

    def test_laser_row_with_setup_rejected(self):
        spec = json.loads(json.dumps(self.spec))
        next(r for r in spec['base']['rows'] if r['id'] == 'bracket-laser')['setup_h'] = 0.25
        next(r for r in spec['base']['rows'] if r['id'] == 'bracket-laser')['setup_count'] = 1
        with self.assertRaises(ValueError):
            run(spec)

    def test_quantity_in_base_rejected(self):
        spec = json.loads(json.dumps(self.spec)); spec['base']['quantity'] = 5
        with self.assertRaises(ValueError):
            run(spec)

    def test_report_renders(self):
        res = run(self.spec)
        meta = json.loads((EX / 'report_meta.json').read_text())
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'r.html'
            render(res, meta, out)
            page = out.read_text()
        self.assertNotIn('/*QUOTE*/', page)
        ids = re.findall(r'\bid="([^"]+)"', page)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn('"status":"known-cost subtotal"', page)   # unpriced e-coat carried through

    def test_adjustable_factors_rebuild_costs(self):
        # The page recalculates from rate x factor, hours x rate x factor and $/sheet x factor; at saved values these must equal the calculator.
        res = run(self.spec)
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'r.html'
            render(res, json.loads((EX / 'report_meta.json').read_text()), out)
            q = json.loads(re.search(r'const Q=(\{.*?\});\n', out.read_text(), re.S).group(1))
        rt = lambda k: (q['res'][k]['lab'] or 0) + (q['res'][k]['oh'] or 0)
        n = 0
        for v in q['views'].values():
            for b in (b for p in v['pages'] for b in p['blocks']):
                for o in b['prod']:
                    if o.get('f') is not None:
                        want = o['val'] * rt(o['res']) * o['f'] if o['kind'] == 'setup' else rt(o['res']) * o['f']
                        self.assertAlmostEqual(want, o['cost'], places=9); n += 1
                for x in b['mat']:
                    if x.get('f') is not None:
                        self.assertAlmostEqual(q['stock'][x['st']]['price'] * x['f'], x['cost'], places=9); n += 1
        self.assertGreater(n, 0)

    def test_unknown_meta_rejected(self):
        with self.assertRaises(ValueError):
            render(run(self.spec), {'title': 'x', 'colour': 'red'}, '/tmp/never.html')

class SheetRounding(unittest.TestCase):
    def test_shares_that_add_up_to_whole_sheets(self):
        # 50/60 + 50/3 + 50/3 + 50/60 sheets is 35 on paper and a hair over 35 in floating point.
        ids = ['a', 'b', 'c', 'd']
        base = {'schema_version': 2, 'components': [{'id': 'top', 'name': 'Top', 'parent_id': None, 'quantity_per_parent': 1, 'make_buy': 'make'}]
                + [{'id': i, 'name': i, 'parent_id': 'top', 'quantity_per_parent': 1, 'make_buy': 'make'} for i in ids],
                'rows': [{'id': 'l' + i, 'name': 'Laser', 'kind': 'process', 'category': 'component_processing', 'basis': 'x', 'component_id': i,
                          'setup_h': 0, 'setup_count': 0, 'pcs_per_h': 60, 'resource': 'laser', 'cycle_seconds': {'cut': 60}, 'cycle_basis': 'x'} for i in ids]}
        stock = [{'id': 's', 'description': 'Sheet', 'sheet_price': 100, 'sheet_size_mm': [1200, 2400], 'price_basis': 'x',
                  'parts': {i: {'per_sheet': n, 'laser_row': 'l' + i} for i, n in zip(ids, (60, 3, 3, 60))}}]
        out = run({'quantities': [50], 'base': base, 'stock': stock})['quantities']['50']
        self.assertEqual(out['display']['sheets']['s']['purchase_sheets'], 35)

    def test_blank_larger_than_the_sheet_is_reported(self):
        import argparse
        import nest
        from shapely.geometry import box
        a = argparse.Namespace(sheet=[1200, 2400], margin=10, gap=5, clamp=100)
        parts = {'BIG': box(0, 0, 1300, 1250)}
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / 'n.html'
            nest.html({'BIG': ([], nest.summary([], parts, a))}, parts, a, page, 'Big', 100)
            self.assertIn('Does not fit', page.read_text())

class NestPictures(unittest.TestCase):
    def nest(self, d, layouts, svg='<svg ><path id="n_0" d="M0 0Z"/></svg>'):
        (Path(d) / 'n.svg').write_text(svg)
        (Path(d) / 'n.json').write_text(json.dumps({'layouts': {k: {'counts': {k: n}, 'utilisation': .5} for k, n in layouts.items()}}))
        return Path(d) / 'n.svg', Path(d) / 'n.json'

    def test_part_missing_from_a_shared_nest_is_refused(self):
        from render_report import nest_thumb
        with tempfile.TemporaryDirectory() as d:
            files = self.nest(d, {'left': 10, 'right': 40})
            self.assertEqual(nest_thumb(*files, 'right')['per_sheet'], 40)
            with self.assertRaisesRegex(ValueError, 'no nest named'):
                nest_thumb(*files, 'bracket')                       # used to show the left part's 10 per sheet

    def test_same_id_for_two_shapes_is_refused(self):
        q = run(json.loads((EX / 'quote.json').read_text()))
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            one, two = self.nest(a, {'x': 1}), self.nest(b, {'y': 1}, '<svg ><path id="n_0" d="M9 9Z"/></svg>')
            meta = {'parts': {'x': {'nest_svg': str(one[0]), 'nest_json': str(one[1])}, 'y': {'nest_svg': str(two[0]), 'nest_json': str(two[1])}}}
            with self.assertRaisesRegex(ValueError, 'wrong part'):
                render(q, meta, Path(a) / 'p.html')


if __name__ == '__main__':
    unittest.main()

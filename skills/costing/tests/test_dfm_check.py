"""Design review of customer STEP files (skipped without the CAD engine)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; FIX = ROOT / 'tests/fixtures'
sys.path.insert(0, str(ROOT / 'scripts'))
try:
    import OCP  # noqa: F401
    from dfm_check import check_file
except ImportError:
    check_file = None


def rules(name):
    r = check_file(FIX / name)
    return sorted({i['rule'] for b in r['by_body'] for i in b['issues']} | {n['rule'] for n in r['file_notes']}), r


@unittest.skipIf(check_file is None, 'OCP not installed')
class DesignReview(unittest.TestCase):
    def test_clean_bracket(self):
        found, r = rules('bracket_ok.step')
        self.assertEqual(found, []); self.assertEqual(r['bends'], 1)
        b = r['by_body'][0]
        self.assertAlmostEqual(b['thickness_mm'], 3.0, places=2); self.assertAlmostEqual(b['inside_radius_mm'], 2.6, places=2)

    def test_unrelieved_bend_end(self):
        self.assertIn('corner relief', rules('bracket_no_relief.step')[0])

    def test_flanges_meeting_without_relief(self):
        self.assertIn('bend spacing', rules('tray_no_corner_relief.step')[0])

    def test_hole_near_bend(self):
        self.assertEqual(rules('bracket_hole_near_bend.step')[0], ['hole near bend'])

    def test_sharp_fold(self):
        self.assertEqual(rules('sharp_L.step')[0], ['no bend radii'])

    def test_flat_plate_fabrication(self):
        found, r = rules('three_plates.step')
        self.assertEqual(found, ['flat plates'])


class ReviewNotesOnSheet(unittest.TestCase):
    def test_notes_render_and_are_validated(self):
        from quote import run
        from render_report import render
        spec = json.loads((ROOT / 'examples/bracket/quote.json').read_text())
        meta = json.loads((ROOT / 'examples/bracket/report_meta.json').read_text())
        meta['review'] = ['Bracket: bend ends relieved, no issues found (1 bend checked).']
        with tempfile.TemporaryDirectory() as d:
            render(run(spec), meta, Path(d) / 'r.html')
            self.assertIn('1 bend checked', (Path(d) / 'r.html').read_text())
            meta['review'] = [{'not': 'text'}]
            with self.assertRaises(ValueError):
                render(run(spec), meta, Path(d) / 'r2.html')


if __name__ == '__main__':
    unittest.main()

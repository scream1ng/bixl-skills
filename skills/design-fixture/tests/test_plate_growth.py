"""v1.21: a revision that patches problems with extra plates is stopped before it is shown."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import workflow as wf


class PlateGrowth(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        shutil.copytree(ROOT / 'examples/joined-grid', Path(tmp.name) / 'in')
        self.spec, self.out = Path(tmp.name) / 'in/spec.json', Path(tmp.name) / 'out'
        self.base = json.loads(self.spec.read_text()); self.record = None

    def show(self, revision, plates, **extra):
        """Run one concept revision with this many plates; geometry is not under test here."""
        rows = (self.base['plates'] * 3)[:plates]
        rows = [{**d, 'name': f'N{i}'} for i, d in enumerate(rows)]
        snap = wf.snapshot(self.spec)[1]
        self.record = self.record or {**wf.initialize(self.spec, 'weld'), 'datum_review': {'datum_digest': snap['datum_digest']}}
        self.record['revision'] = revision
        path = self.spec.with_name('now.json')
        path.write_text(json.dumps({**self.base, 'plates': rows, 'revision': revision, **extra}))
        with patch('preview.generate', return_value={'blocking': [], 'checks': {}}):
            return wf.run_concept(path, self.out, self.record)

    def stopped(self, revision, plates, **extra):
        with self.assertRaisesRegex(ValueError, 'plates'): self.show(revision, plates, **extra)

    def test_patching_history_is_stopped_and_the_redraw_passes(self):
        self.show('R7', 15)
        for revision, n in (('R9', 22), ('R10', 20), ('R11', 23), ('R14', 23)): self.stopped(revision, n)
        self.show('R15', 13)

    def test_small_or_steady_changes_pass(self):
        for revision, n in (('R1', 29), ('R2', 29), ('R3', 31), ('R4', 28)): self.show(revision, n)

    def test_two_extra_plates_on_a_small_fixture_pass(self):
        self.show('R1', 6); self.show('R2', 8); self.stopped('R3', 9)

    def test_user_quote_accepts_growth_and_sets_the_new_reference(self):
        self.show('R1', 10)
        self.stopped('R2', 13, plate_growth_exception={'revision': 'R2', 'user_quote': ' '})
        self.stopped('R2', 13, plate_growth_exception={'revision': 'R1', 'user_quote': 'add a second side clamp'})
        self.show('R2', 13, plate_growth_exception={'revision': 'R2', 'user_quote': 'add a second side clamp'})
        self.show('R3', 14); self.stopped('R4', 18)

    def test_stopped_revision_does_not_become_the_reference(self):
        self.show('R1', 10); self.stopped('R2', 16); self.stopped('R3', 16)

    def test_counts_survive_checkpoint(self):
        self.show('R1', 12)
        data = {**self.base, 'revision': 'R2', 'decisions': ['x']}; self.spec.write_text(json.dumps(data))
        fresh = wf.checkpoint(self.spec, self.record)
        self.assertEqual(fresh['plates_shown'], self.record['plates_shown'])


if __name__ == '__main__':
    unittest.main()

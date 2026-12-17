"""v1.16: continuous printed offset body, its pre-concept check (slits), and the flat printed package."""
import json, sys, tempfile, unittest
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from export_step import read_step, write_step
from printed_offset_body import build, box, boolean, BRepAlgoAPI_Cut
from printed_body_check import check
from package_printed import package_run
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.gp import gp_Pnt, gp_Vec


def joggle_strap():
    """3 mm strap: low flat y0-40, joggle up 8 mm over y40-60, high flat y60-100, 40 wide in X."""
    mp = BRepBuilderAPI_MakePolygon()
    for y, z in ((0, 0), (40, 0), (60, 8), (100, 8), (100, 11), (60, 11), (40, 3), (0, 3)): mp.Add(gp_Pnt(0, y, z))
    mp.Close()
    return BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(mp.Wire()).Face(), gp_Vec(40, 0, 0)).Shape()


def spec_for(root):
    write_step(root / 'placed.step', {'Part_0001': joggle_strap()})
    A = [(10, 8), (30, 8), (20, 32)]
    return {'schema_version': '1.2', 'project_id': 'T-116', 'revision': 'R1', 'units': 'mm',
            'workpiece': {'placed_step': 'placed.step', 'source_files': ['placed.step'], 'parts': {'Strap': 'Part_0001'}},
            'contacts': [{'name': f'A{i+1}', 'contact': [x, y, 0.0], 'normal': [0, 0, 1], 'part': 'Strap', 'rib': 'BODY_MAIN',
                          'role': 'Primary'} for i, (x, y) in enumerate(A)] +
                        [{'name': 'B1', 'contact': [40.0, 20.0, 1.5], 'normal': [-1, 0, 0], 'part': 'Strap', 'rib': 'BODY_MAIN', 'role': 'Secondary'}],
            'printed_bodies': [{'name': 'BODY_MAIN', 'finished_step': 'body/BODY_MAIN.step'}],
            'printed_build': {'body': 'BODY_MAIN'},
            'inspection': {'flanges': [{'id': 'F1', 'checks': [
                {'id': 'F1-S1', 'kind': 'surface_gap', 'point_mm': [20.0, 80.0, 8.0], 'direction': [0, 0, -1],
                 'patch': {'u': [1, 0, 0], 'v': [0, 1, 0], 'width_mm': 10, 'height_mm': 6}}]}]}}


class PrintedOffsetBody(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); cls.root = Path(cls.tmp.name)
        (cls.root / 'spec.json').write_text(json.dumps(spec_for(cls.root)))
        cls.result = build(cls.root / 'spec.json')
        cls.report = check(cls.root / 'spec.json')

    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()

    def test_continuous_body_passes(self):
        r = self.report
        self.assertEqual(r['solid'], {'solids': 1, 'valid': True})
        self.assertEqual(r['fails'], [], r)
        self.assertEqual(r['slits']['count'], 0)
        self.assertEqual(r['overhang'], [])
        self.assertTrue(all(abs(v - 3) < 1e-3 for v in r['stations']['F1-S1']))
        self.assertGreaterEqual(r['clearance']['min_non_datum_mm'], 2.9)

    def test_slit_is_caught(self):
        body = read_step(self.result['body'])['BODY_MAIN']
        cut = boolean(BRepAlgoAPI_Cut, body, [box((-1, 49.8, -8), (41, 50.3, 30))])   # 0.5 mm slit under the joggle
        write_step(self.root / 'slit.step', {'BODY_MAIN': cut})
        r = check(self.root / 'spec.json', self.root / 'slit.step')
        self.assertIn('slits', r['fails'])


class FlatPrintedPackage(unittest.TestCase):
    def test_four_files_one_folder(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as t:
            t = Path(t); d = t / 'DELIVERY'; d.mkdir()
            write_step(d / 'T-fixture-assembly.step', {'Part_0001': box((0, 0, 0), (10, 10, 3)), 'BODY_MAIN': box((0, 0, -10), (10, 10, -3)),
                                                       'REF_PIN_P1': box((4, 4, -3), (6, 6, 2)), 'HW_K1_A': box((20, 0, 0), (25, 5, 5))})
            for n in ('assembled.png', 'empty-fixture.png'): Image.new('RGB', (4, 4)).save(d / n)
            (d / 'JSON').mkdir(); (d / 'PRINT').mkdir()
            spec = {'project_id': 'T', 'revision': 'R2', 'printed_bodies': [{'name': 'BODY_MAIN'}], 'workpiece': {'parts': {'Strap': 'Part_0001'}}}
            (t / 'spec.json').write_text(json.dumps(spec))
            z = package_run(t / 'spec.json', t / 'project.json', d, t)
            names = sorted(ZipFile(z).namelist())
            self.assertEqual(names, ['T-R2/T-R2-assembled.png', 'T-R2/T-R2-assembly-part-clamp.step',
                                     'T-R2/T-R2-fixture-only.png', 'T-R2/T-R2-fixture-print.step'])
            ZipFile(z).extractall(t / 'x')
            self.assertEqual(sorted(read_step(t / 'x/T-R2/T-R2-assembly-part-clamp.step')), ['BODY_MAIN', 'HW_K1_A', 'Strap'])
            self.assertEqual(list(read_step(t / 'x/T-R2/T-R2-fixture-print.step')), ['BODY_MAIN'])
            # with B and C datums the setting-out sheet joins the same flat folder (v1.18)
            spec['contacts'] = [{'name': 'A1', 'contact': [5, 5, 0], 'normal': [0, 0, 1], 'part': 'Strap', 'role': 'Primary'},
                                {'name': 'B1', 'contact': [5, 0, 1], 'normal': [0, 1, 0], 'part': 'Strap', 'role': 'Secondary'},
                                {'name': 'C1', 'contact': [0, 5, 1], 'normal': [1, 0, 0], 'part': 'Strap', 'role': 'Tertiary'}]
            (t / 'spec.json').write_text(json.dumps(spec))
            names = ZipFile(package_run(t / 'spec.json', t / 'project.json', d, t)).namelist()
            self.assertEqual(len(names), 5); self.assertIn('T-R2/T-R2-setting-out.html', names)


if __name__ == '__main__':
    unittest.main()

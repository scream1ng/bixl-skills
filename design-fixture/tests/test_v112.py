"""v1.12: flat-on-base (datum A on the base face), stop ribs laid along the part edges, stacked clamp mounts."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from build import build
from fixture_common import load_spec, validate_spec, is_face_contact
from export_step import read_step, write_step
from validate_delivery import validate
import clamp_mount

X, Y, Z = [1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def flat_spec(work):
    """160 x 100 x 6 example plate lying on a 10 mm base; stop ribs SB (front edge) and SC (left edge)."""
    from OCP.gp import gp_Trsf, gp_Vec
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    src = load_spec(ROOT / 'examples/flat-plate/spec.json')
    shapes = {k.split('/')[-1]: v for k, v in read_step(ROOT / 'examples/flat-plate/workpiece.step').items()}
    t = gp_Trsf(); t.SetTranslation(gp_Vec(0, 0, -60))
    write_step(work / 'placed.step', {k: BRepBuilderAPI_Transform(v, t, True).Shape() for k, v in shapes.items()})
    def con(n, p, nn, rib, role):
        return {"name": n, "contact": p, "normal": nn, "part": "Plate", "rib": rib, "role": role,
                "constraint_role": "fixed_datum", "face": {"type": "plane", "point": p, "outward_normal": [-v for v in nn]}}
    H = 14.0   # low stop ribs; fingers touch the part edge with their 5 mm cut edge (point contacts)
    def yz(n, pn, x, y0, y1, c, role):
        return {"name": n, "part_number": pn, "role": role, "origin": [x, 0, 0], "u": Y, "v": Z, "w": X,
                "outer": rect(y0, 0, y1, H), "holes": [], "contacts": c, "seat": "BASE"}
    def xz(n, pn, y, x0, x1, c, role):
        return {"name": n, "part_number": pn, "role": role, "origin": [0, y, 0], "u": X, "v": Z, "w": [0, -1.0, 0],
                "outer": rect(x0, 0, x1, H), "holes": [], "contacts": c, "seat": "BASE"}
    plates = [
        {"name": "BASE", "part_number": "FX01", "role": "Base; datum A face", "origin": [0, 0, -5.0], "u": X, "v": Y, "w": Z,
         "outer": rect(-130, -110, 100, 150), "holes": [], "contacts": ["A1", "A2", "A3"]},
        yz("S1", "FX02", -40.0, -80, -50, ["B1"], "Stop finger B1"),
        yz("S2", "FX02", 40.0, -80, -50, ["B2"], "Stop finger B2"),
        xz("XB", "FX03", -65.0, -110, 55, [], "Brace behind the B fingers"),
        yz("YB", "FX04", -95.0, -80, 15, [], "Brace behind the C finger"),
        xz("SC", "FX05", 0.0, -110, -80, ["C1"], "Stop finger C1"),
        {"name": "P_T1", "part_number": "FX06", "role": "Clamp mount lying on the base", "origin": [0, 0, 2.5],
         "u": X, "v": Y, "w": Z, "outer": [], "holes": [], "contacts": [], "rests_on": "BASE"},
    ]
    joints = [("S1", "XB", [-40.0, -65.0]), ("S2", "XB", [40.0, -65.0]), ("YB", "XB", [-95.0, -65.0]), ("SC", "YB", [-95.0, 0.0])]
    spec = {
        "schema_version": "1.2", "project_id": "FLAT-ON-BASE", "revision": "R1", "units": "mm",
        "thickness_mm": 5.0, "base_thickness_mm": 10.0, "min_width_mm": 10.0, "plates": plates,
        "joints": [{"a": a, "b": b, "xy": xy, "lap_height_mm": H, "slot_width_mm": 5.2, "a_slot": "bottom", "b_slot": "top"}
                   for a, b, xy in joints],
        "contacts": [con("A1", [-50.0, -30.0, 0.0], Z, "BASE", "Primary"), con("A2", [50.0, -30.0, 0.0], Z, "BASE", "Primary"),
                     con("A3", [0.0, 30.0, 0.0], Z, "BASE", "Primary"),
                     con("B1", [-40.0, -50.0, 3.0], Y, "S1", "Secondary"), con("B2", [40.0, -50.0, 3.0], Y, "S2", "Secondary"),
                     con("C1", [-80.0, 0.0, 3.0], X, "SC", "Tertiary")],
        "locating_groups": {"plate": ["A1", "A2", "A3", "B1", "B2", "C1"]},
        "clamps": [{"tag": "T1", "hardware": "GH-201-B", "mount_plate": "P_T1", "contact": [0.0, 30.0, 6.0],
                    "surface_normal": Z, "arm_direction": [0, -1.0, 0], "apply_hole_pattern": True, "part": "Plate", "support": "A3"}],
        "workpiece": {"placed_step": "placed.step", "source_files": ["placed.step"], "parts": src['workpiece']['parts'],
                      "source_to_fixture": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, -60], [0, 0, 0, 1]]},
        "insertion": {"offsets_mm": [0.5, 2, 8, 30, 100], "default_axis": Z, "along_w": []},
        "assumptions": ["test fixture"],
    }
    from shapely.geometry import Polygon, box
    by = {p["name"]: p for p in plates}
    for j in spec["joints"]:
        for side, lo, hi in (("a", -1, H / 2), ("b", H / 2, H + 5)):
            d = by[j[side]]
            s0 = j["xy"][0] - d["origin"][0] if d["u"] == X else j["xy"][1] - d["origin"][1]
            d["outer"] = [list(map(float, q)) for q in Polygon(d["outer"]).difference(box(s0 - 2.6, lo, s0 + 2.6, hi)).exterior.coords[:-1]]
    spec["supports"] = [{"id": c["name"], "plate": c["rib"], "part": "Plate", "contact": c["contact"], "normal": c["normal"]}
                        for c in spec["contacts"] if c["role"] == "Primary"]
    spec["retention"] = [{"members": [p["name"], "BASE"], "method": "weld", "status": "unknown"} for p in plates if p["name"] != "BASE"]
    # the standard clamp outline for the lying mount plate
    pt = by["P_T1"]; pt["outer"] = rect(-500, -500, 500, 500)
    row, _, _ = clamp_mount.place(spec["clamps"][0], pt, 5.0, 5.0)
    pt["outer"] = [[round(a, 6), round(b, 6)] for a, b in row["standard_outline_local"]]
    (work / 'spec.json').write_text(json.dumps(spec, indent=1))
    return spec


class FaceContactRules(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.work = Path(self.t.name)
        self.spec = flat_spec(self.work)

    def tearDown(self):
        self.t.cleanup()

    def test_valid_and_classified(self):
        validate_spec(copy.deepcopy(self.spec))
        by = {c["name"]: c for c in self.spec["contacts"]}
        self.assertTrue(is_face_contact(self.spec, by["A1"]))
        self.assertFalse(is_face_contact(self.spec, by["B1"]))   # cut-edge finger

    def test_base_underside_and_wrong_height_rejected(self):
        s = copy.deepcopy(self.spec); s["contacts"][0]["normal"] = [0, 0, -1.0]
        with self.assertRaises(ValueError):
            validate_spec(s)
        s = copy.deepcopy(self.spec); s["contacts"][0]["contact"][2] = 1.0
        with self.assertRaises(ValueError):
            validate_spec(s)

    def test_rib_face_strip_rejected(self):
        """A stop rib laid along the edge (its face on the part) is a strip contact: rejected, use cut-edge fingers."""
        s = copy.deepcopy(self.spec)
        xb = next(p for p in s["plates"] if p["name"] == "XB")
        c = next(c for c in s["contacts"] if c["name"] == "B1")
        c["rib"] = "XB"; c["contact"] = [-40.0, -62.5, 3.0]
        with self.assertRaisesRegex(ValueError, "cut-edge"):
            validate_spec(s)

    def test_stacked_plate_must_sit_on_support(self):
        s = copy.deepcopy(self.spec); next(p for p in s["plates"] if p["name"] == "P_T1")["origin"][2] = 3.0
        with self.assertRaisesRegex(ValueError, "top face"):
            validate_spec(s)


class FlatOnBaseBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory(); cls.work = Path(cls.t.name)
        flat_spec(cls.work)
        cls.result = build(cls.work / 'spec.json', cls.work / 'out', log=lambda *x: None)
        cls.delivery = Path(cls.result['delivery'])
        cls.v = json.loads(next(cls.delivery.glob('JSON/verification.json')).read_text())

    @classmethod
    def tearDownClass(cls):
        cls.t.cleanup()

    def check(self, name):
        return next(c for c in self.v['checks'] if c['name'] == name)

    def test_delivery_valid(self):
        self.assertEqual(validate(self.delivery), [])

    def test_contacts_rank_mount(self):
        for n in ('contacts', 'constraint_independence', 'mounting_height', 'cap_joints', 'interference'):
            with self.subTest(n):
                c = next((c for c in self.v['checks'] if c['name'] == n), None)
                if c is not None:
                    self.assertIn(c['status'], ('pass',), (n, c.get('measured'), c.get('reason')))

    def test_screw_clearance_in_base(self):
        spec = json.loads((self.delivery / 'JSON').joinpath('design-spec.json').read_text()) if (self.delivery / 'JSON' / 'design-spec.json').is_file() else None
        plates = self.result['plates']
        base = next(p for p in plates if p['name'] == 'BASE')
        self.assertGreaterEqual(len(base['holes']), 4 + 2)   # 4 screw clearances + SB/SC tab slots


if __name__ == '__main__':
    unittest.main()

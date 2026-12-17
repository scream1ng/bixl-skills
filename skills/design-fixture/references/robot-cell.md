# Robot weld cell (Backwell IXL)

Read when the job mentions the robot, the cell or the turntable. Everything in weld-workflow and the
SKILL.md shop standards still applies; this file adds the cell facts and the extra deliverables.

## Cell
- Two-sided turntable, sides A/B. Fixture bed 700 x 1400 mm per side, covered by a 20 mm robot sub-plate
  (`hardware/robot-subplate.json`, source `assets/Robot Sub-Plate.STEP`).
- The operator loads at the outer **long (1400 mm)** edge; the table turns 180 deg; the robot welds from that
  **same** edge. The centre screen is behind the fixtures. Put clamp handles, pin pulls and the unload direction
  on that edge.
- No maximum fixture height is set yet: record it in `open_items`.

## Sub-plate
- Two 700 mm halves with the same pattern: six M6 tapped holes per half (x 15/350/685 from the half's end,
  y 225/475 from the loading edge), tapped through.
- Four M10 socket-head hold-down bolts at (80|1320, 80|620) stand 10 mm proud. Keep a Ø40 column clear above
  each, full height, for the Allen key: no base, plate, clamp or pin in it.
- Dowels (agreed for the new common sub-plate; the current plate has none): per half, round Ø8 H7 at
  (100, 350) and an 8 H7 slot along x at (600, 350). The base gets two Ø8 H7 reamed holes with dowels pressed
  in. If the user says the plate in use has no dowels, run `base_half.py --no-dowels` and say the base then
  only locates on M6 bolt clearance (about ±0.3 mm), so the robot path may need touching up after a refit.

## Stations
- Design and verify **one** station with the normal workflow (datum -> concept -> finalize). Its seat plate is
  only the station footprint; the real base comes from `base_half.py`.
- Every station is identical so one robot program covers them. Part and feature orientation must be keyed
  (e.g. a nut flat held by the clamp tip) so the robot path repeats.
- Spacing: at least 50 mm hand gap between parts; rows far enough apart that the rear row's clamp handles
  (open and closed) and the torch clear the front row. Fill **one half** with as many stations as fit.

## Base
- **One fixture per half, always.** Each base is a complete fixture on one 700 mm half, so a low-volume job
  runs on the left half alone; a busy job adds an identical second base on the right half. Never one base
  across both halves.
- `base_half.py` (default `--mount subplate`): 696 mm long (2 mm in from each half end, so the two bases meet
  at the centre line), as deep as the stations need but always covering both M6 rows. Ø6.6 holes on the
  half's six M6 holes (bolts M6 x 25 socket head on a 10 mm base: base + 15, never longer, or they hit the
  turntable), two dowel pilots, notches round any M10 key zone it would reach, rounded lightening windows
  clear of every upright (15 mm), tab slot (5 mm) and bolt/dowel hole (10 mm). It stops if an upright or tab
  slot sits inside an M6 key zone (Ø24) or within 5 mm of a dowel hole: move the stations with `--shift X Y`
  or change the pitch. The windows between rows double as hand holds. 10 mm thick: set
  `base_thickness_mm: 10` in the station spec (seat origin z = -5) so the tabs are made 9.8 mm long. Aim for
  about 25 kg or less per base.
- Datum edges: the base edges are the B and C references. `base_half.py` makes the depth a whole mm, nudges the
  stations (under 1 mm) so station 1's B and C sizes are whole, etches them, and prints the sizes for every station
  (`datum_edges` in BASE.json). Use a whole-mm pitch so every station is whole. A `fail` there means a key-zone notch
  has broken up the edge: measure that direction from the dowels and say so. Set `base_datum: {"method": "flat", "bolted": true}`
  in the station spec: a robot base is checked lying flat, not stood on edge. The station package's SETTING-OUT.html is for
  the station footprint, so add the BASE.json sizes when the real base is set out.
- The base check covers footprints only. A cap, pad, clamp or pin that overhangs a bolt is caught by
  `bed_layout.py` (exit 3, naming the solid and the bolt).
- Not row strips or one base per station: every extra piece is another set of dowels and datums to align.

## Torch access
`torch_access.py ASSEMBLY.step report.json --hex-nut "x,y,z,af"` or `--seams seams.json`.
Torch = D25 nozzle (15-75 mm from the joint) + D40 neck (to 200 mm). Each seam point tries 45 deg work angle,
then 35/55/30/60 and +-15/+-30 travel. Report: points clear at 45 deg, clear with an angle change, blocked
(and by what). Blocked joints need a stated sequence (weld, turn the part, re-clamp, weld the rest) or a
fixture change. The screen is sample clearance only: reach, wrist limits and the real clamp closing pose
are not proved, so it stays `unknown`, never `pass`.

## Deliverables (in addition to the normal package)
1. `base_half.py SPEC OUT --cols C --rows R --pitch P --row-spacing Q --thickness 10 [--shift X Y]` ->
   BASE.dxf/.svg/.json (use the concept `evaluated-spec.json` or the built spec, which carry the tab slots).
   BASE.json `subplate` gives the bolt size and the dowel reaming note: put both in BUILD-ORDER.txt.
2. `bed_layout.py STATION.step OUT_BASE OUT --seat <seat plate> --bases 1|2 --title "..."` -> LAYOUT.html
   (send it) + LAYOUT.step (whole side on the sub-plate with the M10 heads, exact CAD). `--bases 1` shows the
   left half only. Exit 3 = a solid blocks an Allen-key column: fix it before showing the layout.
3. Torch report in plain words: which joints the robot welds in which clamping.
At finalize add BASE.dxf, BASE.svg and LAYOUT.step to the zip under `robot-bed/`.

# Robot weld cell (Backwell IXL)

Read when the job mentions the robot, the cell or the turntable. Everything in weld-workflow and the
SKILL.md shop standards still applies; this file adds the cell facts and the extra deliverables.

## Cell
- Two-sided turntable, sides A/B. Fixture bed 700 x 1400 mm per side.
- The operator loads at the outer edge; the table turns 180 deg; the robot welds from that **same** edge.
  The centre screen is behind the fixtures. Put clamp handles, pin pulls and the unload direction on that edge.
- Assumed until the user gives them (record in `open_items`): bed bolt pattern, maximum fixture height.

## Stations
- Design and verify **one** station with the normal workflow (datum -> concept -> finalize). Its seat plate is
  only the station footprint; the real base comes from `base_half.py`.
- Every station is identical so one robot program covers them. Part and feature orientation must be keyed
  (e.g. a nut flat held by the clamp tip) so the robot path repeats.
- Spacing: at least 50 mm hand gap between parts; rows far enough apart that the rear row's clamp handles
  (open and closed) and the torch clear the front row. Fill the bed with as many stations as fit.

## Base
- Two identical bases per side, trimmed to the stations (`base_half.py`): corner bolt slots 14 x 30 with
  washer clearance, rounded lightening windows clear of every upright (15 mm) and tab slot (5 mm). The
  windows between rows double as hand holds. 10 mm thick: set `base_thickness_mm: 10` in the station spec
  (seat origin z = -5) so the tabs are made 9.8 mm long. Aim for about 25 kg or less per base.
- Not row strips or one base per station: every extra piece is another set of dowels and datums to align.

## Torch access
`torch_access.py ASSEMBLY.step report.json --hex-nut "x,y,z,af"` or `--seams seams.json`.
Torch = D25 nozzle (15-75 mm from the joint) + D40 neck (to 200 mm). Each seam point tries 45 deg work angle,
then 35/55/30/60 and +-15/+-30 travel. Report: points clear at 45 deg, clear with an angle change, blocked
(and by what). Blocked joints need a stated sequence (weld, turn the part, re-clamp, weld the rest) or a
fixture change. The screen is sample clearance only: reach, wrist limits and the real clamp closing pose
are not proved, so it stays `unknown`, never `pass`.

## Deliverables (in addition to the normal package)
1. `base_half.py SPEC OUT --cols C --rows R --pitch P --row-spacing Q --thickness 10` -> BASE.dxf/.svg/.json
   (use the concept `evaluated-spec.json` or the built spec, which carry the tab slots).
2. `bed_layout.py STATION.step OUT_BASE OUT --bases 2 --gap 40 --bed 1400 700 --title "..."` ->
   LAYOUT.html (send it) + LAYOUT.step (whole side, exact CAD).
3. Torch report in plain words: which joints the robot welds in which clamping.
At finalize add BASE.dxf, BASE.svg and LAYOUT.step to the zip under `robot-bed/`.

# design-fixture v1.15 (2026-12-01, robot sub-plate)

- references/hardware/robot-subplate.json + assets/Robot Sub-Plate.STEP: measured sub-plate (1400 x 700 x 20, M6 tapped mount pattern per half, M10 socket-head hold-downs with Ø40 Allen-key zones) and the agreed common dowel layout (round Ø8 H7 at (100, 350), slot at (600, 350) per half).
- scripts/base_half.py: `--mount subplate` (CLI default): 696 mm base per half on the six M6 holes (Ø6.6), two Ø8 H7 dowel pilots (`--no-dowels` to omit), notches round M10 key zones, stops on uprights/tab slots in an M6 key zone (Ø24) or near a dowel; `--shift X Y` moves stations. `--mount corner` keeps the old corner slots; `build()` default unchanged.
- scripts/bed_layout.py: sub-plate bases placed per half from the left (`--bases 1` = left half only), sub-plate and M10 heads as REF_ solids, Allen-key column check over every M10 and base M6 bolt (exit 3).
- references/robot-cell.md: loading from the long edge, one fixture per half always, sub-plate rules, bolt length, no height limit yet.
- SKILL.md: routing table and base-plate rule point to the sub-plate.
- tests/test_v115.py: hole positions, dowels, M10 notches, too-wide stations, bed layout with 1 and 2 bases.

# design-fixture v1.14 (2026-11-29)

- Merges the v1.10.1-v1.13.0 work below with the repo's v1.7-v1.9 line.
- scripts/package_delivery.py + workflow.py: a passing `finalize` packages `OUT/<project_id>-<revision>.zip` itself again (DELIVERY, source/, BUILD-ORDER.txt); robot-bed/ and the supplier DXF/ folder are added to that same zip.
- tests/test_pipeline.py: zip packaging and single-root STEP tests restored.

# design-fixture v1.13.0 (2026-11-27, clamp band end-weld fixture job)

- SKILL.md: ask weld seams/sides/wrap-arounds before datums; torch screen against the part itself.
- SKILL.md + scripts/unload_path.py: straight lift stays the default; a straight slide-out is allowed only when it clearly simplifies the fixture, declared as `assembly_locating.unload_direction` (+ `unload_direction_reason`) and screened along that direction.
- SKILL.md: toggle clamps on thin parts bolt straight to the base (spindle/saddle adjustable), no spacer plates; base in `cap_joints.skip`.
- SKILL.md: clamp cap and cheeks flush (trim the cap, never overhang); non-stop cheeks >= 5 mm clear of the part.
- SKILL.md: on bent parts locate off the welded face, not a hole/slot on a bend.
- SKILL.md + scripts/fixture_common.py, audit_width.py: upright rib-face stop on a broad flat face allowed via `face_contact_waivers` (user quote required).
- SKILL.md: rubber clamp cap by default; no shaped tips doing locating work.
- scripts/cap_joints.py, clamp_mount.py, mount_compactness.py, hardware_geometry.py, mount_height.py: clamp placement uses the real mount-plate thickness (a clamp on a 10 mm base sat 2.5 mm into it).
- SKILL.md gotchas: tab feet growing into stops; fixture-side solids forcing a fresh datum ack; retired plate names.

# design-fixture v1.8.2 (includes v1.7, v1.8, v1.8.1)

v1.7
- scripts/export_step.py: assembly STEP is one named root assembly (opens in Rhino and SolidWorks).
- SKILL.md: finalize delivers one zip; never hand-edit exports after the build.

v1.8 – build-order etching (default)
- scripts/nest_dxf.py: `nest.etch_style: "build_order"` (default)
  - every plate etched with its fit-up number in its middle (braces first, then uprights, then caps; follows assembly_layers)
  - base repeats the number beside each of that plate's tab slots, along the slot
  - numbers containing 6 or 9 are underlined; plate names are no longer etched
  - order stored per plate (`build_order`) and in verification `measurements.cutting_audit.build_order`
  - `etch_style: "part_numbers"` brings back the old names + part numbers
  - etch_marks may contain plain lines: `{"path": [[x, y], ...]}`
- references/laser-cut-construction.md: etching rule updated.
- SKILL.md: zip also carries BUILD-ORDER.txt.
- tests/test_nest_dxf.py: 3 old tests pinned to "part_numbers" style (same checks); 3 new tests for build order,
  underlines and explicit-mark override. Full suite 220/220 OK.

v1.8.1 – continuous etch digits
- scripts/nest_dxf.py: vertical stroke segments b, c, e, f now meet at mid-height (0.50 instead of 0.48/0.52),
  so connected strokes join into one polyline. Digits 1, 2, 5, 6, 7, 9 etch as a single continuous line
  (0 and 8 stay split so no etch forms a closed contour; 6/9 underline stays a separate stroke).

v1.8.2 – cap numbers on cheeks
- scripts/nest_dxf.py: in build_order etching, each cheek carrying a clamp cap or pin pad (a cap-tab joint) also gets
  the cap's number at the seat height (4 mm, 3.5 mm fallback) just below its cap tab, clear of the cheek's own number.
  No room is an error, never a silent skip.
- references/laser-cut-construction.md: documents the cheek marks.

v1.10.1 – GH-201-B spindle at arm end (visual)
- assets/hardware/GH-201-B.step: spindle/pad, nuts and washers moved 15.5 mm along the arm slot to its outer end. Clamp placement and clamping point unchanged (placement_reach_mm).
- references/hardware/gh-201-b.json: asset sha256 and saved pad contact updated to match.

v1.11.0 – shop practice + robot weld cell
- SKILL.md: shop practice for all weld fixtures (practical/laser first, clamp every welded part incl. nuts, clamp-tip
  options, stops from clamp cheeks, stepped pin for nut-on-plate, turn-and-reclamp sequences, base sized for space and
  weight); robot/cell/turntable routes straight to a weld fixture; robot-cell row in the reading table.
- references/robot-cell.md (new): cell facts (700 x 1400 bed, operator and robot on the same edge), station rules,
  two bases per side, torch screen, deliverables.
- references/clamping.md: clamp tips — rubber cap default; HW_<tag>_TIP solids for extensions, welded blocks, stepped tips.
- spec `base_thickness_mm` (optional): seat plate exported at that thickness (top at z=0), tab engagement = base - 0.2,
  base nested to its own `<project>-fixture-base.dxf`; validator accepts that one extra DXF; construction record carries it.
- export_step.py: `HW_<tag>_TIP*` solids in the placed STEP are carried into the assembly for clamps in the spec.
- nest_dxf.py: `nest(..., only=, thickness_mm=)`; a single-plate sheet reports min_gap_mm null instead of inf.
- scripts/torch_access.py (new): nozzle/neck torch screen round seams (hex-nut helper); reports clear/adjusted/blocked.
- scripts/base_half.py (new): trimmed multi-station base with corner bolt slots and lightening windows (DXF/SVG/JSON).
- scripts/bed_layout.py + assets/bed_layout_template.html (new): whole-side 3D layout HTML and STEP.
- tests/test_v111.py (new, 7 tests).

v1.12.0 – flat-on-base
- Face contacts: datum A on the top face of the base (or a stacked plate) (fixture_common.is_face_contact;
  validate_spec accepts it; audit_width skips it). B/C stay point contacts on cut-edge fingers (or base dowels);
  a rib face laid along the part edge is rejected (strip contact rocks on dust/spatter).
- tabs_slots.part_keepout: in flat-on-base jobs the workpiece footprint is an obstacle for tab feet.
- `rests_on`: stacked plates lying flat on another plate (spacers, low clamp mounts) — validated to sit on and within
  their support; no cap tabs (cap_joints reports pass "stacked"); clamp screw positions get D6 clearance holes in the
  plate underneath; mounting height passes when within half a plate of the clamped face (spindle takes the remainder).
- tabs_slots: a top slot of a low rib reaching below foot_height is protected from tab-foot refill (lap joints on
  short stop ribs).
- SKILL.md: flat-on-base and thin-part clamp-mount practice; dowels may stand directly in a base of 10 mm or more.
- references/spec-format.md: base_thickness_mm, clamp_tips, rests_on, face contacts.
- tests/test_v112.py (new, 7 tests incl. a full flat-on-base build with point-contact stop fingers that validates).

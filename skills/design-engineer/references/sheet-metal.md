# Sheet-metal parts

Read this before modelling any bent sheet-metal part, laser-cut blank or weldment made of them. Build every sheet part with `scripts/sheet_metal.py` (formed STEP, flat DXF and the checks below from one model). Do not hand-model bends as separate plates or as solids without bend radii.

## Bend basis

- Use the user's measured bend deduction or K-factor when given. Otherwise state the basis as an estimate: IXL press brake is an LVD PPEB with J10 upper tooling, usually V12 or V16 dies (also V6, V8, V24, V30); for 3 mm mild steel on V16 use inside radius 2.6 and K-factor 0.42, labelled typical, not measured.
- Minimum flange from the outside mould line: about 0.77 × die opening (V16 → 12.3 mm). Long thin flanges, and bends longer than the tooling (segments up to ~500 mm per profile), need a note.
- Prefer one blank per part with parallel bends; avoid box bends that need deep-box tooling unless agreed.

## Corner rule (user's standard)

At **every end of every bend**, either
- the part edge runs **straight through the bend zone** and on to **1.5 mm past both bend tangents**, or
- material is **cut away (corner relief) to 1.5 mm past both tangents**.

Never leave a modelled stub, ear or sliver at a bend end. The user has had to point this out more than once.

- **Where two bends meet** (box corners, a flange folded off a flange, a gusset off a lip): their bend zones must be at least 1.5 mm apart. Stop one bend short and cut a relief slot through both zones, at least the sheet thickness wide.
- **A bend shorter than its face** (inset from the edges): cut relief slots beside each end, at least the sheet thickness wide, running 1.5 mm past both tangents.
- **Tapered or slanted edges next to a bend**: keep the edge straight (perpendicular to the bend) through the bend zone, then start the taper.
- **Mitred collar or box flanges**: run the flange end straight for 2 mm past the tangent before the mitre, and cut a square corner relief in the base, 1.5 mm past both tangents.

## Features near bends

- Holes and cut-outs: edge at least 2 × thickness from the nearest bend tangent, or they distort.
- Weld locations: use laser tabs and notches so the blank marks each stitch and the parts locate without a jig.
- Keep welds out of fit-critical zones (e.g. sliding clearances).

## Checks (must pass)

`part.finalize()` then `part.check(die_v=16, solid=part.solid())` before the proposal board and again before delivery. It tests every bend end (corner relief or straight edge to 1.5 mm past both tangents, no stubs), bend-zone spacing, holes and cut-outs within 2t of a bend, minimum flange for the die, flat overlap and flat area × t against the formed solid (±1 %). Report the result per part, e.g. "lid: 10 bend ends, 5 bends, 0 issues", and put it on the board under the part's element. A failing check is fixed in the model, never waived silently.

The check covers what the flat pattern can show. Still look at a close-up render of each corner type in the formed part, and check assembly interference and fit separately.

# BIXL Skills

Backwell IXL's assistant skills for sheet-metal engineering, in **one plugin**. One zip, nine skills.

<p align="center">
  <a href="../../releases/download/bixl-skills-v1.0/BIXL-skills-1.0.zip"><b>Download BIXL-skills-1.0.zip</b></a>
  &nbsp;·&nbsp; <a href="../../releases">Release notes</a>
</p>

## Install

1. claude.ai → Customize → Plugins → Add → Add marketplace → paste `scream1ng/bixl-skills`.
2. Keep **Sync automatically** on → Sync, then enable **bixl-skills**.
3. Ask for what you need; Claude picks the skill.

Updates arrive by themselves with each release. Already uploaded the zip? Remove that plugin first, or every skill shows twice. On a Team or Enterprise plan an admin may need to allow the marketplace.

No marketplace? Download the zip (link above), upload it as a plugin, do not unzip it. To update, upload the new zip.

## What's inside

| Skill | Version | What it does |
|---|---|---|
| **costing** | v1.6 | Fabrication cost estimate from a drawing or STEP |
| **design-engineer** | v1.8 | Ideas, photos or STEP into CAD or visual models |
| **draft-drawing** | v1.3 | A3 shop drawing from a STEP file |
| **design-fixture** | v1.15 | Weld and checking fixtures from STEP or drawing |
| **design-backbar** | v1.7 | Backgauge jig plates for non-parallel bend edges |
| **cad-compare** | v1.0 | What changed between two STEP revisions, as an HTML report |
| **draft-icl** | v1.2 | Inspection check list (ICL) on the company Excel form |
| **draft-pfc** | v1.2 | Process flow chart (PFC) from a D365 BOM |
| **draft-sop** | v1.0 | Picture-first SOP on the IXL Word template |

Versions update automatically on each release; release notes list them too.

<details>
<summary>Maintainers: releasing</summary>

See [`release.sh`](release.sh). Bump the changed skill's stamp in its `SKILL.md` description, then `./release.sh 1.1 "notes"`, or push `.github/plugin-releases/<version>.md` to `main`. Each skill's version is that stamp.
</details>

---

## design-fixture

[SKILL.md](design-fixture/SKILL.md) · local scripts need [`scripts/requirements.txt`](design-fixture/scripts/requirements.txt) (OCP 7.8.x)

![Stage gates](flow.svg)

The checks: cap tabs, rib width, cross ribs, clamp plate size, straight unload, pin clearance, brace merge, flange coverage (checking fixtures). A failed check stops the concept with no preview.

Default construction is 5 mm laser-cut tab-and-slot ribs. Blocks (weld) and printed solid (check) are explicit alternatives. Finalizing generates the package; it is not engineering approval.

## draft-drawing

[SKILL.md](draft-drawing/SKILL.md) · local scripts need [`scripts/requirements.txt`](draft-drawing/scripts/requirements.txt) (OCP 7.8.x, matplotlib)

![Workflow](draft-flow.svg)

STEP file in, measured numbers out: overall size, flanges, bends, hole and slot positions, and total steel weight. Every number comes from exact OCP geometry, never a picture.

`workflow.py preview` writes a single self-contained `preview.html` (3D plus one tab per sheet) with comment pins. Comments are applied by editing `drawing.json` and re-running the preview. The A3 PDF is only generated on an explicit request, and `finalize` refuses if the STEP or settings changed since the last preview. What is not measured — flat pattern, tolerances, GD&T, welds, threads — is listed as NOT DIMENSIONED, never passed off as checked.

## costing

[SKILL.md](costing/SKILL.md) · `calculate.py` is standard-library Python; STEP geometry and nesting need [`scripts/requirements.txt`](costing/scripts/requirements.txt) (OCP 7.8.x, shapely, scipy, matplotlib)

![Workflow](costing-flow.svg)

Drawing in, internal budget estimate out: per-part laser, bend, weld and finish costs, IXL baseline material pricing, and a selling price at 28% gross margin. AUD ex GST. Every total comes from `calculate.py`; unknown costs stay Unpriced, never zero. It is a budget estimate, not a supplier quotation.

## design-backbar

[SKILL.md](design-backbar/SKILL.md) · scripts in `scripts/`; they need `cadquery-ocp` 7.8.x, `ezdxf` and `numpy` (installed by `uv run`, see the skill)

![Workflow](backbar-flow.svg)

STEP of the formed part in (a supplied flat pattern is used if present, otherwise the flat is estimated by unfolding at K=0.50), one DXF per plate out. Bends with a genuinely parallel edge are gauged directly with no plate. Otherwise a 100 × 6 mm plate over the LVD backgauge finger with a pocket cut to the blank outline + 0.1 mm, so a slanted blank edge gauges square on a blank cut without tabs. Parallel bends gauged from the same end share one plate. For CADMAN-B it also writes the folded part as a STEP with a 5 mm gauge tab whose edge lies on the blank-tip line; the tab exists only in that STEP. The preview takes pinned review comments. Numbers come from exact OCP geometry, except an estimated unfold. Die, punch and flange collisions, backgauge reach and the full bend sequence are not checked. A part that does not fit the standard plate is an error, not a resized plate. Edges are trimmed only on explicit request.

## design-engineer

[SKILL.md](design-engineer/SKILL.md) · `surface_from_grid.py` and the stage-preview generator `preview.py` need [`scripts/requirements.txt`](design-engineer/scripts/requirements.txt) (build123d 0.13, OCP 8.0, scipy, Pillow)

![Workflow](engineer-flow.svg)

References, ideas or an existing STEP in; an editable build123d model, a Blender visual model, or both, out. Geometry and appearance are reviewed as separate tracks, and estimated dimensions are labelled as estimates. A valid solid or a good render is not a manufacturability check.

## draft-icl

Formerly `design-icl`. [SKILL.md](draft-icl/SKILL.md) · preview needs only Python; Excel export needs [`scripts/requirements.txt`](draft-icl/scripts/requirements.txt) (CairoSVG, lxml, pypdf) plus the system Cairo library

![Workflow](icl-flow.svg)

A STEP file or dimensioned drawing in; a process-specific check list and a dimensioned wireframe out, first as an HTML preview with pinned comments, then, on explicit approval, filled into the company ICL Excel form. Default tolerances: laser cut ±0.2 mm, bending and welding ±0.5 mm, clinch-fastener holes ±0.2 mm; drawing tolerances win. Laser and Bending export to their bundled forms; Welding previews only until its company form is supplied. Unknown limits stay TBC. Approval generates the document; it is not physical validation.

## draft-pfc

[SKILL.md](draft-pfc/SKILL.md) · import, preview and Excel export need only Python; optional CAD isometric views need [`scripts/render-requirements.txt`](draft-pfc/scripts/render-requirements.txt) (cadquery, numpy, Pillow)

![Workflow](pfc-flow.svg)

A D365 BOM or the draft calc parts table (spreadsheet or screenshot) in, plus optional STEP or drawing; a process flow chart out, first as an HTML preview with pinned comments, then, on explicit approval, drawn as editable native shapes on the company PFC Excel form. Component branches, materials, hardware and packing stay attached to the stage that consumes them; unknowns stay TBC. The bundled form is a masked copy (placeholder codes, no author, no macros). Approval generates the document; it is not a production release.

## draft-sop

[SKILL.md](draft-sop/SKILL.md) · needs `python-docx` and `Pillow`; `--render` uses LibreOffice

![Workflow](sop-flow.svg)

Photos in, one dressed photo per step with red marks and numbered callouts, one line of text (≤10 words). `sop.py prep` dresses photos (turn, level, crop, light) and writes a 0.1 grid copy for placing marks. `preview` writes a self-contained HTML with comment pins. `export` only runs on recorded approval and fills the 12 IXL templates via the BIXL Studio engine, with annotations as native Word shapes you can edit.

## cad-compare

[SKILL.md](cad-compare/SKILL.md) · the engine `scripts/cadcmp.py` is embedded in SKILL.md and written out on first use; needs `cadquery-ocp` 8.x, `vtk`, `numpy`, `Pillow`, `scipy` (`playwright` optional, for screenshots)

![Workflow](compare-flow.svg)

Two STEP files in (old and new), one self-contained HTML report out: old on the left in red, an overlay in the middle, new on the right in green, with balloons and an old | feature | new table for each changed part. Bodies are matched by position, size and volume. Changes are measured with exact OCP booleans and cylinder faces: envelope, holes added, removed, resized or moved, material added or removed. Part names and row wording are edited in `edits.json` and the report is re-run, never hand-edited. Bend radius or angle, threads, embosses, material specs and metadata are not detected and are reported as not checked.

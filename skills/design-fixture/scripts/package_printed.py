"""Printed checking fixture delivery: one flat folder, two STEP files, two PNGs and the setting-out sheet, zipped.

    <project_id>-<revision>/
        <name>-assembly-part-clamp.step   part + printed body + clamp hardware + steel dowels (no other REF_ copies: printed pins are in the body)
        <name>-fixture-print.step         printed body(ies) only, for slicing and editing
        <name>-assembled.png
        <name>-fixture-only.png
        <name>-setting-out.html           locator sizes for the marking-out table (left out when the base has no B and C edges)
No STL (not editable), no JSON records, no subfolders: records stay in the work folder (shop standard v1.16).
"""
import json, shutil, sys, tempfile
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

sys.path.insert(0, str(Path(__file__).resolve().parent))


def package_run(spec_path, record_path, delivery, out):
    from export_step import read_step, write_step
    spec_path, delivery = Path(spec_path).resolve(), Path(delivery).resolve()
    spec = json.loads(spec_path.read_text())
    name = f"{spec['project_id']}-{spec['revision']}"
    steps = sorted(delivery.glob('*-fixture-assembly.step'))
    if len(steps) != 1 or not (delivery / 'assembled.png').is_file() or not (delivery / 'empty-fixture.png').is_file():
        raise ValueError('No finalized printed delivery to package: ' + str(delivery))
    shapes = read_step(steps[0])
    bodies = {b['name'] for b in spec.get('printed_bodies', [])}
    if not bodies or not bodies <= set(shapes):
        raise ValueError('Printed bodies missing from the assembly STEP')
    leaf = lambda k: k.split('/')[-1]
    parts = {k: s for k, s in shapes.items() if leaf(k).startswith('Part_')}
    names = {v: k for k, v in spec['workpiece'].get('parts', {}).items()}
    assembly = {(names.get(leaf(k), leaf(k)) if k in parts else k): s for k, s in shapes.items() if not leaf(k).startswith('REF_')}
    printed = set((spec.get('printed_build') or {}).get('printed_pins', []))
    for pin in spec.get('pin_locators', []):            # steel dowels are fitted parts: keep them, under a plain name
        ref = pin.get('shape_name', '')
        hit = [k for k in shapes if leaf(k) == ref]
        if ref.startswith('REF_PIN') and ref not in printed and hit:
            assembly[f"PIN_{pin['id']}_{pin.get('type', 'round').upper()}"] = shapes[hit[0]]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / name; folder.mkdir()
        write_step(folder / f'{name}-assembly-part-clamp.step', assembly)
        write_step(folder / f'{name}-fixture-print.step', {b: shapes[b] for b in sorted(bodies)})
        shutil.copy(delivery / 'assembled.png', folder / f'{name}-assembled.png')
        shutil.copy(delivery / 'empty-fixture.png', folder / f'{name}-fixture-only.png')
        from base_datum import sheet
        setting_out = sheet(spec, shapes)
        if setting_out: (folder / f'{name}-setting-out.html').write_text(setting_out, encoding='utf-8')
        for f in folder.iterdir():                      # reopen: each STEP must read back with its solids
            if f.suffix == '.step' and not read_step(f): raise ValueError('Empty STEP written: ' + f.name)
        destination = Path(out) / f'{name}.zip'
        with ZipFile(destination, 'w', ZIP_DEFLATED) as archive:
            for f in sorted(folder.iterdir()): archive.write(f, f'{name}/{f.name}')
    with ZipFile(destination) as archive:
        entries = archive.namelist()
        if archive.testzip() or len(entries) != 4 + bool(setting_out) or any(e.count('/') != 1 for e in entries):
            raise ValueError('Package must be one flat folder of 2 STEP + 2 PNG + the setting-out sheet')
    return destination

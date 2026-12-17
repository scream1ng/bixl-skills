"""Builds spec.json from the flat-plate example: two long through-ribs replace the two braces and two clamp cheeks."""
import json
from pathlib import Path

here = Path(__file__).resolve().parent
s = json.loads((here.parent / 'flat-plate/spec.json').read_text())
s.pop('base_stiffness_exception'); s['project_id'] = 'EXAMPLE-JOINED-GRID'
SLOT, HALF = 2.6, 20.0


def rib(x0, x1, top, bottom_slots=(), top_slots=()):
    """Outline from x0 to x1; top = [(from, height), ...]; slots are 5.2 wide and 20 deep."""
    pts = [(x0, 0.0)]
    for c in sorted(bottom_slots): pts += [(c - SLOT, 0.0), (c - SLOT, HALF), (c + SLOT, HALF), (c + SLOT, 0.0)]
    pts.append((x1, 0.0))
    rise = []
    for (a, h), b in zip(top, [t[0] for t in top[1:]] + [x1]):
        rise.append((a, h))
        for c in sorted(top_slots):
            if a <= c < b: rise += [(c - SLOT, h), (c - SLOT, HALF), (c + SLOT, HALF), (c + SLOT, h)]
        rise.append((b, h))
    return [list(p) for p in pts + rise[::-1]]


by = {d['name']: d for d in s['plates']}
s['plates'] = [d for d in s['plates'] if d['name'] not in ('X1', 'X2')]
for n in ('K1', 'K2'):      # one long rib each side: ties B, A and the clamp together and carries the clamp plate at its tall end
    by[n]['role'] = 'Through rib + clamp support'
    by[n]['outer'] = rib(-83, 122, [(-83, 40.0), (79, 61.0)], bottom_slots=(-70, 95), top_slots=(-30, 30))
by['R1']['outer'] = rib(-65, 65, [(-65, 50.0), (-60, 60.0), (-40, 50.0), (40, 60.0), (60, 50.0)], bottom_slots=(-22, 22))
by['R2']['outer'] = rib(-35, 35, [(-35, 50.0), (-10, 60.0), (10, 50.0)], bottom_slots=(-22, 22))
by['XS']['outer'] = rib(-115, 70, [(-115, 40.0)], top_slots=(-100, -55, -22, 22, 55))
by['XC']['outer'] = rib(-85, 30, [(-85, 40.0)], bottom_slots=(-70,), top_slots=(0,))
for n, x in (('S1', -55.0), ('S2', 55.0)): by[n]['origin'][0] = x
for c in s['contacts']:
    if c['name'] in ('B1', 'B2'): c['contact'][0] = c['face']['point'][0] = -55.0 if c['name'] == 'B1' else 55.0
lap = lambda a, b, x, y: {'a': a, 'b': b, 'xy': [x, y], 'lap_height_mm': 40.0, 'slot_width_mm': 5.2, 'a_slot': 'bottom', 'b_slot': 'top'}
s['joints'] = [lap(r, k, x, y) for r, y in (('R1', -30.0), ('R2', 30.0)) for k, x in (('K1', -22.0), ('K2', 22.0))]
s['joints'] += [lap(k, b, x, y) for k, x in (('K1', -22.0), ('K2', 22.0)) for b, y in (('XS', -70.0), ('XK', 95.0))]
s['joints'] += [lap('S1', 'XS', -55.0, -70.0), lap('S2', 'XS', 55.0, -70.0), lap('XC', 'XS', -100.0, -70.0), lap('C1', 'XC', -100.0, 0.0)]
s['assembly_layers'] = [['XS', 'XK'], ['XC', 'K1', 'K2', 'S1', 'S2'], ['R1', 'R2', 'C1'], ['P_T1']]
s['retention'] = [r for r in s['retention'] if not {'X1', 'X2'} & set(r['members'])]
(here / 'spec.json').write_text(json.dumps(s, indent=1) + '\n')

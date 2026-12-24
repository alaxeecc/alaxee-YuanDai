"""Plan-only checks for an experimental kitchen layout, in metres.

The fridge has no working door mesh. The sweep is an assumed 90-degree leaf,
not a product specification, collision or human-clearance certification.
"""
from copy import deepcopy
from pathlib import Path
import yaml
import space_audit

HOME = Path(__file__).resolve().parent
FRIDGE = (2.46, 10.20, 3.06, 10.88)  # conservative enclosure including handles
ISLAND = (1.8, 7.6, 2.4, 9.25)
COUNTERTOP = (1.77, 7.57, 2.58, 9.28)
STOOLS = ((2.59, 7.84, 2.97, 8.22), (2.59, 8.51, 2.97, 8.89))
# A hypothetical left-hinged door, opening towards the south into the room.
DOOR = {'at': (2.48, 10.24, 3.04, 10.24), 'swing': 'south'}


def audit_candidate(plan):
    plan = deepcopy(plan)
    furniture = {item['id']: item for item in plan['furniture']['kitchen']}
    if furniture['fridge']['rect'] != [0.05, 6.0, 0.75, 6.6] or furniture['bar']['rect'] != [1.8, 7.6, 2.4, 9.6]:
        raise ValueError('The baseline plan changed; refit the candidate first')
    furniture['fridge']['rect'] = list(FRIDGE)
    furniture['bar']['rect'] = list(ISLAND)
    pairs, doors, outside = space_audit.audit(plan)
    # The baseline auditor treats the old fridge/counter pair as an assembly;
    # the relocated fridge is independent and must be checked separately.
    area = space_audit.overlap(furniture['fridge'], furniture['counter_w'])
    if area > 1e-6:
        pairs.append(('kitchen', 'fridge', 'counter_w', area))
    return pairs, doors, outside


def sweep_hits(rect):
    return space_audit.door_hits(DOOR, {'rect': rect}, step=.01)


def main():
    plan = yaml.safe_load((HOME / 'floorplan.yaml').read_text(encoding='utf-8'))
    pairs, doors, outside = audit_candidate(plan)
    obstacles = {'island_top': COUNTERTOP, 'south_stool': STOOLS[0], 'north_stool': STOOLS[1],
                 'north_counter': (0.05, 10.35, 2.42, 10.95),
                 # Conservative measured living-room toy body bounds, not its fur.
                 'living_toy_body': (3.38, 10.02, 4.33, 10.96)}
    hits = [name for name, rect in obstacles.items() if sweep_hits(rect)]
    print(f'Plan bbox overlaps={len(pairs)}, sampled room-door contacts={len(doors)}, outside={len(outside)}')
    print('Assumed fridge door sampled against selected obstacles:', hits or 'none')
    print(f'Fridge front to island end, y projection: {10.20 - COUNTERTOP[3]:.2f} m')
    print('Not a working door, ventilation, human clearance, or full mesh collision test.')
    if pairs or doors or outside or hits:
        raise SystemExit(1)


if __name__ == '__main__':
    main()

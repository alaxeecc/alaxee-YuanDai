"""Build an isolated, partial plan overlay for the bathroom Blender study.

This is NOT the formal floorplan or a complete mesh/door/human representation.
Coordinates are metres; bbox approximations intentionally include empty space.
"""
from copy import deepcopy


EXPECTED = {
    ('kitchen', 'fridge'): ('rect', [0.05, 6.0, 0.75, 6.6]),
    ('kitchen', 'bar'): ('rect', [1.8, 7.6, 2.4, 9.6]),
    ('hall', 'coat_rack'): ('circle', [0.4, 5.55, 0.22]),
    ('closet', 'closet_ottoman'): ('circle', [1.75, 1.05, 0.28]),
    ('living', 'coffee_table'): ('circle', [5.6, 9.1, 0.45]),
}


def derive(plan):
    """Derive a separate approximate candidate; reject a changed baseline."""
    if plan.get('version') != 7:
        raise ValueError('Expected plan version 7; re-evaluate the overlay.')
    result = deepcopy(plan)
    furniture = {(room, obj['id']): obj for room, items in result['furniture'].items() for obj in items}
    if len(furniture) != sum(map(len, result['furniture'].values())):
        raise ValueError('Duplicate furniture identifier within a room')
    for ident, (field, expected) in EXPECTED.items():
        if ident not in furniture or furniture[ident].get(field) != expected:
            raise ValueError(f'Unexpected baseline for {ident}; refit overlay')
    doors = {d['id']: d for d in result['doors']}
    if len(doors) != len(result['doors']):
        raise ValueError('Duplicate door identifier')
    if (doors.get('closet_door', {}).get('at') != [1.4, 2.8, 2.2, 2.8]
            or doors['closet_door'].get('swing') != 'south'
            or doors.get('bath_door', {}).get('at') != [4.4, 2.6, 5.2, 2.6]
            or doors['bath_door'].get('swing') != 'south'):
        raise ValueError('Unexpected door baseline; refit overlay')

    fridge = furniture['kitchen', 'fridge']
    fridge['rect'] = [2.48, 10.14, 3.04, 10.80]  # closed body and handles, evaluated XY bound
    fridge['note'] = '候选：关门包围投影，开门、通风、产品要求不包含。'
    bar = furniture['kitchen', 'bar']
    bar['rect'] = [1.77, 7.57, 2.58, 9.28]  # overhanging countertop projection, not a floor footprint
    bar['note'] = '候选：台面包围投影；高脚凳另列，不代表真实通行截面。'
    kitchen = result['furniture']['kitchen']
    if any(obj['id'] in ('bar_stool_0', 'bar_stool_1') for obj in kitchen):
        raise ValueError('Candidate stool IDs already exist')
    for i, y in enumerate((8.03, 8.70)):
        kitchen.append({'id': f'bar_stool_{i}', 'name': f'吧台凳样板{i + 1}',
                        'circle': [2.78, y, .19], 'h': .78,
                        'note': '坐垫包围投影，非坐人姿态或移动后的空间。'})
    ottoman = furniture['closet', 'closet_ottoman']
    ottoman['circle'] = [2.20, 1.75, .23]
    coat = furniture['hall', 'coat_rack']
    del coat['circle']
    coat['rect'] = [.122, 5.12, .32, 5.82]
    coat['name'] = '玄关壁挂与衣物样板'
    coat['h'] = 1.91
    coat['note'] = '悬挂物最大范围投影到地面，非落地柜。'
    table = furniture['living', 'coffee_table']
    del table['circle']
    table['rect'] = [5.05, 8.75, 6.15, 9.45]
    table['name'] = '客厅椭圆茶几样板'
    table['note'] = '椭圆台面外接矩形的保守投影。'
    # Wall openings remain on their original centre lines for NavGrid. These
    # endpoints only approximate hinge and width; they are not the mesh pivots.
    shower = furniture['bath', 'shower']
    shower['note'] = '候选淋浴门向内开启；此处仅记录原有托盘占地，不包含活动门扇。'
    window = next((w for w in result.get('windows', []) if w.get('id') == 'east_glass'), None)
    if window is None:
        raise ValueError('Expected east_glass window')
    window['note'] = '候选：浴室固定玻璃，添加概念遮挡帘与两侧纱帘；安装及隐私尚未验证。'
    doors['closet_door']['swing'] = 'north'
    doors['bath_door']['at'] = [5.2, 2.6, 4.4, 2.6]
    result['version'] = '7-study-candidate'
    result['candidate_metadata'] = {
        'status': 'isolated_partial_overlay_not_production',
        'source_scene': 'yuandai_home_bathroom_study.blend',
        'baseline_plan_version': 7,
        'door_at_semantics': 'wall opening centreline and approximate hinge side, not model door size or physical pivot',
        'excluded': ['dynamic doors and windows', 'shower door and moving shade', 'fabrics and particle fur',
                     'real person or products', 'unlisted geometric differences', 'vertical clearance'],
    }
    return result

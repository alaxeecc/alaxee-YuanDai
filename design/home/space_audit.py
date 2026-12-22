"""Reproducible plan-level spatial audit; footprints are not collision meshes."""
from __future__ import annotations

import argparse
import ast
import html
import math
from pathlib import Path
import yaml

HOME = Path(__file__).resolve().parent
# Rugs are deliberately under furniture; fixtures and seats are not.
NON_SOLID = {"rug_bed", "rug_living", "entry_rug"}
# These pieces form one assembly, rather than competing for floor space.
ASSEMBLIES = {frozenset(("counter_w", "counter_n")), frozenset(("counter_w", "fridge")),
              frozenset(("vanity", "desk")), frozenset(("wardrobe_w", "wardrobe_s"))}


def bounds(item):
    if "rect" in item:
        return tuple(item["rect"])
    x, y, r = item["circle"]
    return (x-r, y-r, x+r, y+r)


def overlap(a, b):
    """Positive-area overlap of plan bounding boxes (circles are conservative)."""
    a, b = bounds(a), bounds(b)
    return max(0, min(a[2], b[2])-max(a[0], b[0])) * max(0, min(a[3], b[3])-max(a[1], b[1]))


def door_sector(door, x, y):
    """Quarter-circle door sweep in plan; door axis starts closed along at[2:4]."""
    x0,y0,x1,y1 = door['at']
    vx,vy = x1-x0,y1-y0
    r = math.hypot(vx,vy)
    if not r:
        raise ValueError('zero-width door')
    dx,dy = x-x0,y-y0
    # The side selected by swing specifies the open-leaf direction.
    sx,sy = {'east':(1,0),'west':(-1,0),'north':(0,1),'south':(0,-1)}[door['swing']]
    return dx*dx+dy*dy <= r*r and dx*vx+dy*vy >= 0 and dx*sx+dy*sy >= 0


def door_hits(door, item, step=0.025):
    """Sample rectangle or circle, not a guarantee of precise mesh/door collisions."""
    x0,y0,x1,y1 = bounds(item)
    nx = max(1, math.ceil((x1-x0)/step)); ny = max(1, math.ceil((y1-y0)/step))
    for i in range(nx+1):
        for j in range(ny+1):
            x,y = x0+(x1-x0)*i/nx,y0+(y1-y0)*j/ny
            if 'circle' in item:
                cx,cy,r=item['circle']
                if (x-cx)**2+(y-cy)**2 > r*r: continue
            if door_sector(door,x,y): return True
    return False


def load_cameras(path=HOME / 'blender/build_home.py'):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    assignment = next(n for n in tree.body if isinstance(n, ast.Assign) and
                      any(isinstance(t, ast.Name) and t.id == 'CAMERAS' for t in n.targets))
    return ast.literal_eval(assignment.value)


def audit(plan):
    rooms = {r['id']:r for r in plan['rooms']}
    pairs, doors, outside = [], [], []
    for rid, items in plan['furniture'].items():
        room = rooms[rid]['rect']
        solids = [i for i in items if i['id'] not in NON_SOLID]
        for n, a in enumerate(solids):
            b = bounds(a)
            if b[0]<room[0]-1e-6 or b[1]<room[1]-1e-6 or b[2]>room[2]+1e-6 or b[3]>room[3]+1e-6:
                outside.append((rid,a['id']))
            for other in solids[n+1:]:
                if frozenset((a['id'],other['id'])) in ASSEMBLIES: continue
                area = overlap(a,other)
                if area > 1e-6: pairs.append((rid,a['id'],other['id'],area))
            for door in plan['doors']:
                if door_hits(door,a): doors.append((rid,door['id'],a['id']))
    return pairs, doors, outside


def svg(plan, cameras):
    scale, margin = 70, 55
    width,height=plan['outline']
    def xy(x,y): return margin+x*scale, margin+(height-y)*scale
    def rect(r,fill,stroke):
        x0,y0,x1,y1=r; x,y=xy(x0,y1)
        return f'<rect x="{x:.1f}" y="{y:.1f}" width="{(x1-x0)*scale:.1f}" height="{(y1-y0)*scale:.1f}" fill="{fill}" stroke="{stroke}"/>'
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width*scale+2*margin:.0f}" height="{height*scale+2*margin:.0f}" viewBox="0 0 {width*scale+2*margin:.0f} {height*scale+2*margin:.0f}">',
         '<rect width="100%" height="100%" fill="#faf7f2"/><g font-family="sans-serif" font-size="10">']
    for room in plan['rooms']:
        out.append(rect(room['rect'],'#f4ece8','#a99288'))
        x,y=xy(*room['label_at']); out.append(f'<text x="{x:.1f}" y="{y:.1f}" fill="#785d58">{html.escape(room["name"])}</text>')
    for rid, items in plan['furniture'].items():
        for item in items:
            fill = '#e8d3cd' if item['id'] not in NON_SOLID else '#f9f2ee'
            out.append(rect(bounds(item),fill,'#bc9f96'))
            x,y=xy(bounds(item)[0]+0.02,bounds(item)[3]-0.10)
            out.append(f'<text x="{x:.1f}" y="{y:.1f}" fill="#4d3f3b" font-size="8">{html.escape(item["id"])}</text>')
    for d in plan['doors']:
        x0,y0,x1,y1=d['at']; x,y=xy(x0,y0); u,v=xy(x1,y1)
        out.append(f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="#a65354" stroke-width="3"/>')
        r=math.hypot(x1-x0,y1-y0); sx,sy={'east':(1,0),'west':(-1,0),'north':(0,1),'south':(0,-1)}[d['swing']]
        # Draw a sampled quadrant, avoiding SVG sweep-flag ambiguity.
        dx,dy=(x1-x0)/r,(y1-y0)/r
        points=[xy(x0+r*(dx*math.cos(t*math.pi/40)+sx*math.sin(t*math.pi/40)),y0+r*(dy*math.cos(t*math.pi/40)+sy*math.sin(t*math.pi/40))) for t in range(21)]
        out.append('<polyline fill="none" stroke="#a65354" stroke-dasharray="3 2" points="'+ ' '.join(f'{px:.1f},{py:.1f}' for px,py in points)+'"/>')
    for name in ('bedroom_main','living_main','kitchen_main','bath_main','hall_entry','closet_main'):
        cam=cameras[name]; x,y=xy(*cam['loc'][:2]); u,v=xy(*cam['look'][:2])
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="#345b8b"/><line x1="{x:.1f}" y1="{y:.1f}" x2="{x+(u-x)*.2:.1f}" y2="{y+(v-y)*.2:.1f}" stroke="#345b8b" stroke-width="2"/>')
    out.append('</g></svg>');return '\n'.join(out)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--svg', type=Path); args=ap.parse_args()
    plan=yaml.safe_load((HOME/'floorplan.yaml').read_text(encoding='utf-8'))
    pairs,doors,outside=audit(plan)
    print('Plan v%s | bbox overlaps: %s | door sweep contacts: %s | room boundary: %s' % (plan['version'],len(pairs),len(doors),len(outside)))
    for rid,a,b,area in pairs: print(f'OVERLAP {rid}: {a} / {b} bbox={area:.3f}m²')
    for rid,d,i in doors: print(f'DOOR {rid}: {d} / {i}')
    for rid,i in outside: print(f'OUTSIDE {rid}: {i}')
    if args.svg: args.svg.write_text(svg(plan,load_cameras()),encoding='utf-8')

if __name__=='__main__': main()

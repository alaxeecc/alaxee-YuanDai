import json, struct
p = r'D:\AData\ComfyUI_windows_portable\ComfyUI\output\mesh\ComfyUI_00001_.glb'
d = open(p, 'rb').read()
magic, ver, length = struct.unpack('<III', d[:12])
print('magic', hex(magic), 'ver', ver, 'length', length, flush=True)
off = 12
j = None
bin_off = None
bin_len = None
while off < len(d):
    clen, ctype = struct.unpack('<II', d[off:off+8])
    off += 8
    chunk = d[off:off+clen]
    off += clen
    ct = ctype.to_bytes(4, 'little').decode('ascii', 'replace')
    print('chunk', ct, clen, flush=True)
    if ct == 'JSON':
        j = json.loads(chunk)
    elif ct == 'BIN':
        bin_off = off - clen
        bin_len = clen
print('json keys', list(j.keys()), flush=True)
print('meshes', len(j.get('meshes', [])), flush=True)
for i, m in enumerate(j.get('meshes', [])):
    print(' mesh', i, m.get('name'), 'prims', len(m.get('primitives', [])), flush=True)
    for pr in m.get('primitives', []):
        pos = pr.get('attributes', {}).get('POSITION')
        print('   POSITION accessor', pos, 'mode', pr.get('mode'), 'material', pr.get('material'), flush=True)
print('nodes', len(j.get('nodes', [])), flush=True)
print('materials', len(j.get('materials', [])), flush=True)
print('accessors', len(j.get('accessors', [])), flush=True)
for i, m in enumerate(j.get('materials', [])):
    print(' material', i, m.get('name'), flush=True)

# bbox of all POSITION accessors (considering they may be float vec3)
import math
accs = j.get('accessors', [])
bufviews = j.get('bufferViews', [])
def read_accessor_minmax(a):
    mn = a.get('min')
    mx = a.get('max')
    if mn is not None and mx is not None:
        return mn, mx
    return None, None

allmin = [1e9, 1e9, 1e9]
allmax = [-1e9, -1e9, -1e9]
for m in j.get('meshes', []):
    for pr in m.get('primitives', []):
        posi = pr.get('attributes', {}).get('POSITION')
        if posi is None:
            continue
        a = accs[posi]
        mn, mx = read_accessor_minmax(a)
        if mn is None:
            continue
        for k in range(3):
            allmin[k] = min(allmin[k], mn[k])
            allmax[k] = max(allmax[k], mx[k])
        print(' accessor', posi, 'min', mn, 'max', mx, flush=True)
print('OVERALL min', allmin, flush=True)
print('OVERALL max', allmax, flush=True)
size = [allmax[k]-allmin[k] for k in range(3)]
print('OVERALL size (meters)', size, flush=True)
print('OVERALL size (cm)', [round(s*100,1) for s in size], flush=True)
print('center', [ (allmin[k]+allmax[k])/2 for k in range(3) ], flush=True)

# -*- coding: utf-8 -*-
import io
p = 'ui2api.py'
s = io.open(p, encoding='utf-8').read()
s = s.replace('''        for lk in sg.get("links", []):
            lid, oid, oslot, tid, tslot, typ = lk
            if oid == -10:''', '''        for lk in sg.get("links", []):
            lid, oid, oslot, tid, tslot, typ = norm_link(lk)
            if oid == -10:''')
s = s.replace('''        for lk in sg.get("links", []):
            if lk[1] == -10:''', '''        for lk in sg.get("links", []):
            lk = norm_link(lk)
            if lk[1] == -10:''')
s = s.replace('''        for lk in sg.get("links", []):
            if lk[3] == -20:''', '''        for lk in sg.get("links", []):
            lk = norm_link(lk)
            if lk[3] == -20:''')
io.open(p, 'w', encoding='utf-8').write(s)
print('patched')

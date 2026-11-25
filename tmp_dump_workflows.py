import json, os, sys
os.chdir(r'D:\AData\ComfyUI_windows_portable\ComfyUI\user\default\workflows')
out = []
def walk(nodes, depth=0):
    for n in nodes:
        t = n.get('type','')
        w = n.get('widgets_values', [])
        line = '  '*depth + t
        if isinstance(w, list):
            s = ' '.join(str(x)[:200] for x in w if not isinstance(x,(dict,list)))
            if s.strip(): line += ' | ' + s[:500]
        out.append(line)
        if n.get('nodes'):
            walk(n['nodes'], depth+1)
for f in ['Yuandai_Asian_Realism_Pony_V3_ComfyUI_Workflow.json','Z-Image-Turbo-Face-Identity-Lock-Full-Body.json','01_ZImageTurbo_INT8_BaseGeneration.json','minimax_h3_image_12gb_vram.json','Turbo_qwen_image_2_1_image_edit.json','Z_Image_Base_T2Img.json','flux2_klein_text_to_image.json']:
    try:
        j = json.load(open(f, encoding='utf-8'))
    except Exception as e:
        out.append('== %s ERR %s' % (f, e)); continue
    out.append('==== %s  keys:%s' % (f, list(j.keys())[:8]))
    walk(j.get('nodes', []))
    defs = j.get('definitions') or {}
    for sg in (defs.get('subgraphs') or []):
        out.append('  -- subgraph: %s' % sg.get('name'))
        walk(sg.get('nodes', []), 1)
open(r'C:\AData\Projects\alaxee-YuanDai\tmp_wf_dump.txt','w',encoding='utf-8').write('\n'.join(out))
print('done', len(out))

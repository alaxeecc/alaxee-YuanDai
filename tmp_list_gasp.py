import os
base = r'C:\Users\Alaxee\Documents\Unreal Projects\KpopGirlRyu\Content\YuanDai'
if not os.path.isdir(base):
    print('YuanDai folder missing')
else:
    for root, dirs, files in os.walk(base):
        rel = os.path.relpath(root, base)
        print(rel, '|', len(dirs), 'dirs', len(files), 'files')
        for f in files[:10]:
            print('   ', f)

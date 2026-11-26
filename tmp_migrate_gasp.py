import unreal

SRC = [
    '/Game/Characters/UEFN_Mannequin/Animations/Walk/M_Relaxed_Walk_Loop_F',
    '/Game/Characters/UEFN_Mannequin/Animations/Idle/M_Relaxed_Stand_Idle_Loop',
    '/Game/Characters/UEFN_Mannequin/Animations/Idle/M_Neutral_Stand_Idle_Loop',
    '/Game/Characters/UEFN_Mannequin/Animations/Idle/M_Relaxed_Stand_Idle_Break_v02',
    '/Game/Characters/UEFN_Mannequin/Animations/Idle/M_Relaxed_Stand_Idle_Break_v05',
    '/Game/Characters/UEFN_Mannequin/Animations/Idle/M_Relaxed_Stand_Idle_Break_v09',
    '/Game/Characters/UEFN_Mannequin/Animations/Idle/M_Relaxed_Stand_Idle_Break_v12',
    '/Game/Characters/UEFN_Mannequin/Animations/Crouch/M_Neutral_Crouch_Idle_Loop',
]
DEST = 'C:/Users/Alaxee/Documents/Unreal Projects/KpopGirlRyu/Content/YuanDai/GASP_Source/'

# 先确认源资产都在
ar = unreal.AssetRegistryHelpers.get_asset_registry()
missing = [s for s in SRC if not ar.get_asset_by_object_path(s)]
if missing:
    unreal.log_warning('MIGRATE missing sources: %s' % missing)
else:
    at = unreal.AssetToolsHelpers.get_asset_tools()
    try:
        at.migrate_packages(SRC, DEST)
        unreal.log('MIGRATE_DONE 8 anims -> %s' % DEST)
    except Exception as e:
        unreal.log_error('MIGRATE_ERROR: %s' % e)

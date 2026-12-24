"""Run inside the NEW project made by prepare_project.py, in Unreal Editor.

Imports a glTF *scene* with Interchange, not just a collection of loose meshes.
Adds basic preview lighting, saves only the isolated test level and its imported
assets, and writes a local diagnostic report. Does not touch production projects.
UE APIs differ by version; errors or incomplete results require local inspection.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import traceback

import unreal

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from prepare_project import EXPECTED_SHA256, MARKER, PROJECT_NAME, sha256

DEST = '/Game/YuanDaiHomeReview/Imported'
LEVEL = '/Game/YuanDaiHomeReview/ReviewLevel'


def validate_project(project_dir: Path):
    project_dir = project_dir.resolve(strict=True)
    marker_path = project_dir / MARKER
    if not marker_path.is_file():
        raise RuntimeError('Not an isolated review project: missing marker. Do not continue.')
    marker = json.loads(marker_path.read_text(encoding='utf-8'))
    if (marker.get('schema') != 1 or marker.get('purpose') != 'isolated-home-review'
            or marker.get('project_name') != PROJECT_NAME
            or Path(marker.get('project_dir', '')).resolve() != project_dir):
        raise RuntimeError('Review marker does not match this project; do not continue.')
    project_file = Path(unreal.Paths.get_project_file_path()).resolve()
    if project_file != (project_dir / f'{PROJECT_NAME}.uproject').resolve():
        raise RuntimeError('Open the dedicated review .uproject, not another project.')
    if marker.get('glb_sha256') != EXPECTED_SHA256:
        raise RuntimeError('Marker has an unexpected GLB fingerprint.')
    glb = Path(marker['glb_path']).resolve(strict=True)
    if not glb.is_file() or glb.suffix.lower() != '.glb' or sha256(glb) != EXPECTED_SHA256:
        raise RuntimeError('The original GLB is missing or its SHA-256 does not match.')
    content = project_dir / 'Content'
    if content.exists() and any(p.is_file() and p.suffix.lower() in ('.uasset', '.umap') for p in content.rglob('*')):
        raise RuntimeError('Project already has content; create a fresh isolated project instead of overwriting.')
    if (project_dir / 'YUANDAI_HOME_IMPORT_STARTED.lock').exists():
        raise RuntimeError('Import was already attempted; create a fresh isolated project, do not overwrite.')
    for symbol in ('InterchangeManager', 'ImportAssetParameters', 'LevelEditorSubsystem',
                   'EditorLevelLibrary', 'EditorAssetLibrary', 'StaticMeshComponent', 'SkyLight', 'DirectionalLight'):
        if not hasattr(unreal, symbol):
            raise RuntimeError(f'Missing UE API {symbol}; check the editor version and required plugins.')
    return glb


def run():
    project = Path(unreal.Paths.project_dir()).resolve()
    glb = validate_project(project)
    manager = unreal.InterchangeManager.get_interchange_manager_scripted()
    source = unreal.InterchangeManager.create_source_data(str(glb))
    if not manager or not source:
        raise RuntimeError('Could not initialise Interchange; check that the glTF translator is enabled.')
    if hasattr(manager, 'can_translate_source_data') and not manager.can_translate_source_data(source):
        raise RuntimeError('Interchange has no translator for this GLB; enable its glTF/Interchange plugins.')
    level_api = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not level_api:
        raise RuntimeError('LevelEditorSubsystem is not available.')
    # Exclusive lock is never automatically removed, including on error.
    # A failed/partial import is inspected or discarded, never overwritten.
    lock = project / 'YUANDAI_HOME_IMPORT_STARTED.lock'
    with lock.open('x', encoding='utf-8') as stream:
        stream.write('An import was attempted. Create a new review project to retry.\n')
    report = {'status': 'failed', 'engine_version': unreal.SystemLibrary.get_engine_version(),
              'source_sha256': EXPECTED_SHA256, 'destination': DEST, 'level': LEVEL,
              'notes': ['Generated in an isolated review project.',
                        'Appearance, scale, imported cameras, collisions and UE performance require manual validation.',
                        'Blender procedural materials, area lights and fur do not fully transfer to glTF.']}
    report_dir = project / 'Saved' / 'YuanDaiHomeReview'
    report_dir.mkdir(parents=True, exist_ok=True)
    try:
        # This closes the current level without saving. The guard above requires a
        # brand-new dedicated project, not an existing project or content.
        if not level_api.new_level(LEVEL):
            raise RuntimeError('Could not create the isolated review level.')
        before = {a.get_path_name() for a in unreal.EditorLevelLibrary.get_all_level_actors()}
        params = unreal.ImportAssetParameters()
        params.set_editor_property('is_automated', True)
        # Do not override the version-specific default scene pipeline stack.
        if not manager.import_scene(DEST, source, params):
            raise RuntimeError('Interchange scene import returned failure. Inspect the Output Log; no success assumed.')
        actors = unreal.EditorLevelLibrary.get_all_level_actors()
        imported = [a for a in actors if a.get_path_name() not in before]
        meshes = sum(len(a.get_components_by_class(unreal.StaticMeshComponent)) for a in imported)
        assets = list(unreal.EditorAssetLibrary.list_assets(DEST, recursive=True, include_folder=False))
        report.update(imported_actor_count=len(imported), static_mesh_components=meshes,
                      imported_asset_count=len(assets))
        if meshes < 1 or len(assets) < 1:
            raise RuntimeError('No imported mesh components or assets were found; scene assembly is unverified.')
        # Basic temporary directional/skylight for visibility; not a recreated
        # Blender lighting rig and not a guarantee of usable indoor illumination.
        spawn = unreal.EditorLevelLibrary.spawn_actor_from_class
        sky = spawn(unreal.SkyLight, unreal.Vector(0, 0, 500), unreal.Rotator(0, 0, 0))
        sun = spawn(unreal.DirectionalLight, unreal.Vector(0, 0, 500), unreal.Rotator(0, -45, 0))
        if not sky or not sun:
            raise RuntimeError('Could not create basic preview lights.')
        sky.set_actor_label('YD Review Skylight')
        sun.set_actor_label('YD Review Sun')
        saved_assets = unreal.EditorAssetLibrary.save_directory(DEST, only_if_is_dirty=True, recursive=True)
        saved_level = level_api.save_current_level()
        report.update(assets_saved=bool(saved_assets), level_saved=bool(saved_level))
        if not saved_assets or not saved_level:
            raise RuntimeError('Assets or review level could not be saved.')
        report['status'] = 'imported_pending_visual_validation'
        unreal.log_warning('YUANDAI: Imported; check assembly, lighting, cameras, orientation and materials manually. See local report.')
    except Exception as exc:
        report['error'] = str(exc)
        report['traceback'] = traceback.format_exc()
        unreal.log_error(f'YUANDAI review import failed: {exc}')
        raise
    finally:
        (report_dir / 'import_report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        unreal.log(f'YUANDAI local report: {report_dir / "import_report.json"}')


if __name__ == '__main__':
    run()

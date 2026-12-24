from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import types

import pytest

DIR = Path(__file__).resolve().parents[1] / 'design/home/ue_review'
sys.path.insert(0, str(DIR))
import prepare_project as prepare


def fresh_project(tmp_path, monkeypatch):
    source = tmp_path / 'source.glb'
    source.write_bytes(b'test glb')
    monkeypatch.setattr(prepare, 'sha256', lambda _: prepare.EXPECTED_SHA256)
    project = prepare.create_project(tmp_path / 'review', source, '5.5')
    return project.parent, source


def test_prepare_refuses_existing_project_and_bad_hash(tmp_path, monkeypatch):
    source = tmp_path / 'model.glb'
    source.write_bytes(b'not the expected glb')
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        prepare.create_project(tmp_path / 'new', source, '5.5')
    assert not (tmp_path / 'new').exists()
    monkeypatch.setattr(prepare, 'sha256', lambda _: prepare.EXPECTED_SHA256)
    existing = tmp_path / 'existing'
    existing.mkdir()
    (existing / 'keep.txt').write_text('keep')
    with pytest.raises(FileExistsError):
        prepare.create_project(existing, source, '5.5')
    assert (existing / 'keep.txt').read_text() == 'keep'
    with pytest.raises(ValueError, match='major.minor'):
        prepare.create_project(tmp_path / 'bad', source, 'latest')


def test_prepare_refuses_repository_and_existing_ue_project(tmp_path, monkeypatch):
    source = tmp_path / 'model.glb'
    source.write_bytes(b'model')
    monkeypatch.setattr(prepare, 'sha256', lambda _: prepare.EXPECTED_SHA256)
    repo = tmp_path / 'repo'
    repo.mkdir()
    (repo / '.git').mkdir()
    with pytest.raises(ValueError, match='outside repositories'):
        prepare.create_project(repo / 'test-project', source, '5.5')
    other = tmp_path / 'old-project'
    other.mkdir()
    (other / 'old.uproject').write_text('{}')
    with pytest.raises(ValueError, match='existing UE projects'):
        prepare.create_project(other / 'test-project', source, '5.5')


def fake_unreal(project, meshes=1, fail_import=False):
    state = types.SimpleNamespace(actors=[], new_levels=[], log=[])

    class MeshComponent: pass
    class SkyLight: pass
    class DirectionalLight: pass
    class Actor:
        def __init__(self, name, count=0): self.name, self.count = name, count
        def get_path_name(self): return self.name
        def get_components_by_class(self, cls): return [object()] * self.count
        def set_actor_label(self, label): self.label = label
    class Manager:
        def can_translate_source_data(self, source): return True
        def import_scene(self, dest, source, params):
            if fail_import: return False
            state.actors.append(Actor('imported', meshes))
            return True
    class InterchangeManager:
        @staticmethod
        def get_interchange_manager_scripted(): return Manager()
        @staticmethod
        def create_source_data(path): return path
    class ImportAssetParameters:
        def set_editor_property(self, name, value): setattr(self, name, value)
    class LevelEditor:
        def new_level(self, path): state.new_levels.append(path); return True
        def save_current_level(self): return True
    class EditorLevelLibrary:
        @staticmethod
        def get_all_level_actors(): return state.actors[:]
        @staticmethod
        def spawn_actor_from_class(cls, location, rotation):
            actor = Actor(cls.__name__)
            state.actors.append(actor)
            return actor
    class EditorAssetLibrary:
        @staticmethod
        def list_assets(dest, recursive, include_folder): return ['/Game/asset']
        @staticmethod
        def save_directory(dest, only_if_is_dirty, recursive): return True
    ue = types.SimpleNamespace(
        Paths=types.SimpleNamespace(project_dir=lambda: str(project),
                                    get_project_file_path=lambda: str(project / f'{prepare.PROJECT_NAME}.uproject')),
        SystemLibrary=types.SimpleNamespace(get_engine_version=lambda: 'test UE'),
        InterchangeManager=InterchangeManager, ImportAssetParameters=ImportAssetParameters,
        LevelEditorSubsystem=LevelEditor, EditorLevelLibrary=EditorLevelLibrary,
        EditorAssetLibrary=EditorAssetLibrary, StaticMeshComponent=MeshComponent,
        SkyLight=SkyLight, DirectionalLight=DirectionalLight,
        get_editor_subsystem=lambda _: LevelEditor(), Vector=lambda *a: a, Rotator=lambda *a: a,
        log=lambda msg: state.log.append(msg), log_warning=lambda msg: state.log.append(msg),
        log_error=lambda msg: state.log.append(msg),
    )
    return ue, state


def load_importer(monkeypatch, ue):
    monkeypatch.setitem(sys.modules, 'unreal', ue)
    spec = importlib.util.spec_from_file_location('home_ue_import_test', DIR / 'import_home.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_import_saves_diagnostic_and_refuses_second_run(tmp_path, monkeypatch):
    project, source = fresh_project(tmp_path, monkeypatch)
    ue, state = fake_unreal(project)
    importer = load_importer(monkeypatch, ue)
    importer.run()
    report = json.loads((project / 'Saved/YuanDaiHomeReview/import_report.json').read_text())
    assert report['status'] == 'imported_pending_visual_validation'
    assert report['static_mesh_components'] == 1
    assert report['assets_saved'] and report['level_saved']
    assert state.new_levels == [importer.LEVEL]
    assert source.read_bytes() == b'test glb'
    with pytest.raises(RuntimeError, match='already attempted'):
        importer.run()


def test_import_failure_is_reported_and_not_retried(tmp_path, monkeypatch):
    project, _ = fresh_project(tmp_path, monkeypatch)
    ue, state = fake_unreal(project, fail_import=True)
    importer = load_importer(monkeypatch, ue)
    with pytest.raises(RuntimeError, match='scene import returned failure'):
        importer.run()
    report = json.loads((project / 'Saved/YuanDaiHomeReview/import_report.json').read_text())
    assert report['status'] == 'failed'
    assert (project / 'YUANDAI_HOME_IMPORT_STARTED.lock').is_file()
    with pytest.raises(RuntimeError, match='already attempted'):
        importer.run()
    assert len(state.new_levels) == 1


def test_guard_rejects_existing_content_or_other_project(tmp_path, monkeypatch):
    project, _ = fresh_project(tmp_path, monkeypatch)
    ue, state = fake_unreal(project)
    importer = load_importer(monkeypatch, ue)
    content = project / 'Content'
    content.mkdir()
    (content / 'keep.uasset').write_text('do not overwrite')
    with pytest.raises(RuntimeError, match='already has content'):
        importer.run()
    assert not state.new_levels
    assert (content / 'keep.uasset').read_text() == 'do not overwrite'
    (content / 'keep.uasset').unlink()
    ue.Paths.get_project_file_path = lambda: str(project / 'other.uproject')
    with pytest.raises(RuntimeError, match='dedicated review'):
        importer.run()
    assert not state.new_levels

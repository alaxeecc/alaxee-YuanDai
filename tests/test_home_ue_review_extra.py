from __future__ import annotations

import json

import pytest

from test_home_ue_review import fake_unreal, fresh_project, load_importer


def test_zero_meshes_is_not_reported_as_success(tmp_path, monkeypatch):
    project, _ = fresh_project(tmp_path, monkeypatch)
    ue, _ = fake_unreal(project, meshes=0)
    importer = load_importer(monkeypatch, ue)
    with pytest.raises(RuntimeError, match='No imported mesh'):
        importer.run()
    report = json.loads((project / 'Saved/YuanDaiHomeReview/import_report.json').read_text())
    assert report['status'] == 'failed'
    assert report['static_mesh_components'] == 0


def test_wrong_marker_stops_before_changes(tmp_path, monkeypatch):
    project, _ = fresh_project(tmp_path, monkeypatch)
    marker_path = project / 'YUANDAI_HOME_REVIEW.json'
    marker = json.loads(marker_path.read_text())
    marker['project_dir'] = str(tmp_path / 'elsewhere')
    marker_path.write_text(json.dumps(marker))
    ue, state = fake_unreal(project)
    importer = load_importer(monkeypatch, ue)
    with pytest.raises(RuntimeError, match='does not match'):
        importer.run()
    assert not state.new_levels
    assert not (project / 'YUANDAI_HOME_IMPORT_STARTED.lock').exists()


def test_failed_save_cannot_claim_success(tmp_path, monkeypatch):
    project, _ = fresh_project(tmp_path, monkeypatch)
    ue, _ = fake_unreal(project)
    ue.EditorAssetLibrary.save_directory = lambda *a, **kw: False
    importer = load_importer(monkeypatch, ue)
    with pytest.raises(RuntimeError, match='could not be saved'):
        importer.run()
    report = json.loads((project / 'Saved/YuanDaiHomeReview/import_report.json').read_text())
    assert report['status'] == 'failed'
    assert report['assets_saved'] is False

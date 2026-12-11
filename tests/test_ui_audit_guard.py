"""Safety regressions for the disposable UI fixture launcher."""
from __future__ import annotations

import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).parent / "e2e" / "run_isolated_layout.py"
spec = importlib.util.spec_from_file_location("ui_audit_fixture", SCRIPT)
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


def test_fixture_environment_does_not_inherit_credentials_or_real_data_locations(tmp_path, monkeypatch):
    monkeypatch.setenv("YUANDAI_API_KEY", "synthetic-secret-never-inherited")
    monkeypatch.setenv("HTTP_PROXY", "http://synthetic-proxy.invalid")
    monkeypatch.setenv("YUANDAI_HOME", "/synthetic-real-home")
    monkeypatch.setenv("LOCALAPPDATA", "/synthetic-local-appdata")
    monkeypatch.setenv("CHROME_PATH", "/synthetic-chromium")
    env = fixture.child_environment(tmp_path, "a" * 64, 12345)
    assert "YUANDAI_API_KEY" not in env and "HTTP_PROXY" not in env
    assert env["CHROME_PATH"] == "/synthetic-chromium"
    for key in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "YUANDAI_HOME", "YUANDAI_BACKUP_DIR"):
        assert Path(env[key]).is_relative_to(tmp_path)
    assert env["YUANDAI_NO_PY_HOOK"] == "1"

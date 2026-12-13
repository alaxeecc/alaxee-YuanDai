"""设置文件替换：失败时旧内容仍可读，读者不应看到半份 YAML。"""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from yuandai import config


def test_local_settings_write_failure_keeps_previous_file(tmp_path, monkeypatch):
    path = tmp_path / "settings.yaml"
    config.write_local_settings({"old": "safe"}, path)
    before = path.read_bytes()

    def fail_replace(source, target):
        assert source.parent == target.parent
        raise OSError("模拟替换失败")

    monkeypatch.setattr(config.os, "replace", fail_replace)
    with pytest.raises(OSError, match="模拟替换失败"):
        config.write_local_settings({"new": "value"}, path)
    assert path.read_bytes() == before
    assert config.read_local_settings(path) == {"old": "safe"}
    assert not list(tmp_path.glob(".settings.yaml.*.tmp"))


def test_local_settings_survive_windows_reader_conflict(tmp_path, monkeypatch):
    path = tmp_path / "settings.yaml"
    config.write_local_settings({"old": True}, path)
    replace = os.replace
    attempts = []

    def busy_once(src, dst):
        assert config.read_local_settings(dst) == {"old": True}
        attempts.append(src)
        if len(attempts) == 1:
            error = PermissionError("busy")
            error.winerror = 5
            raise error
        replace(src, dst)

    monkeypatch.setattr(config.os, "replace", busy_once)
    config.write_local_settings({"new": True}, path)
    assert config.read_local_settings(path) == {"new": True}
    assert not list(tmp_path.glob(".settings.yaml.*.tmp"))


@pytest.mark.skipif(os.name != "nt", reason="Windows 上替换时短暂占用")
def test_read_local_settings_retries_busy_file_without_losing_settings(tmp_path, monkeypatch):
    path = tmp_path / "settings.yaml"
    config.write_local_settings({"version": "saved"}, path)
    read = config._read_yaml
    busy = True

    def read_after_replace(target):
        nonlocal busy
        if busy:
            busy = False
            raise PermissionError("busy")
        return read(target)

    monkeypatch.setattr(config, "_read_yaml", read_after_replace)
    assert config.read_local_settings(path) == {"version": "saved"}

    def denied(target):
        raise PermissionError("denied")

    monkeypatch.setattr(config, "_read_yaml", denied)
    with pytest.raises(PermissionError, match="denied"):
        config.read_local_settings(path)


def test_local_settings_dump_failure_keeps_previous_file(tmp_path, monkeypatch):
    path = tmp_path / "settings.yaml"
    config.write_local_settings({"old": 1}, path)
    before = path.read_bytes()

    def failed_dump(data, stream, **kwargs):
        stream.write("partially written")
        raise ValueError("模拟写入失败")

    monkeypatch.setattr(config.yaml, "safe_dump", failed_dump)
    with pytest.raises(ValueError, match="模拟写入失败"):
        config.write_local_settings({"new": 2}, path)
    assert path.read_bytes() == before
    assert not list(tmp_path.glob(".settings.yaml.*.tmp"))


def test_local_settings_reader_sees_old_file_until_replace(tmp_path, monkeypatch):
    path = tmp_path / "settings.yaml"
    config.write_local_settings({"version": "old"}, path)
    before_replace, release = Event(), Event()
    replace = config.os.replace

    def blocked_replace(src, dst):
        before_replace.set()
        assert release.wait(5)
        replace(src, dst)

    monkeypatch.setattr(config.os, "replace", blocked_replace)
    with ThreadPoolExecutor(max_workers=1) as pool:
        write = pool.submit(config.write_local_settings, {"version": "new"}, path)
        try:
            assert before_replace.wait(5)
            assert config.read_local_settings(path) == {"version": "old"}
        finally:
            release.set()
        write.result(timeout=5)
    assert config.read_local_settings(path) == {"version": "new"}


def test_local_settings_preserves_mode_and_symlink(tmp_path):
    path = tmp_path / "settings.yaml"
    config.write_local_settings({"old": 1}, path)
    path.chmod(0o600)
    link = tmp_path / "link.yaml"
    try:
        link.symlink_to(path)
    except OSError:
        pytest.skip("当前平台不允许创建符号链接")
    config.write_local_settings({"new": 2}, link)
    assert link.is_symlink() and config.read_local_settings(path) == {"new": 2}
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("action", ["write", "remove"])
def test_env_edits_serialize_and_preserve_other_entries(tmp_path, monkeypatch, action):
    path = tmp_path / ".env"
    path.write_text("# comment\nA=old\nB=keep\n", encoding="utf-8")
    entered, release, started, finished = (Event() for _ in range(4))
    original = config._atomic_write

    def delayed(target, callback):
        if not entered.is_set():
            entered.set()
            assert release.wait(5)
        return original(target, callback)

    monkeypatch.setattr(config, "_atomic_write", delayed)

    def second():
        started.set()
        if action == "write":
            config.write_env_value(path, "C", "new")
        else:
            assert config.remove_env_value(path, "B")
        finished.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(config.write_env_value, path, "A", "updated")
        try:
            assert entered.wait(5)
            future = pool.submit(second)
            assert started.wait(5)
            assert not finished.wait(0.3)
        finally:
            release.set()
        first.result(timeout=5)
        future.result(timeout=5)
    result = config.read_env_file(path)
    assert result["A"] == "updated"
    if action == "write":
        assert result == {"A": "updated", "B": "keep", "C": "new"}
    else:
        assert result == {"A": "updated"}
    assert path.read_text(encoding="utf-8").startswith("# comment\n")


def test_env_failed_replace_preserves_old_contents(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("KEY=before\n", encoding="utf-8")
    before = path.read_bytes()

    def fail(*args):
        raise OSError("replace failed")

    monkeypatch.setattr(config.os, "replace", fail)
    with pytest.raises(OSError, match="replace failed"):
        config.write_env_value(path, "KEY", "after")
    assert path.read_bytes() == before
    assert not list(tmp_path.glob("..env.*.tmp"))

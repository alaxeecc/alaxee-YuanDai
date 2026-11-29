"""12-27 他说：在 GitHub 上切换了一下分支，之前的设置全没了，连自定义的端口也没了。

data/ 在项目文件夹里；合并前的老分支没把 data/ 设成忽略、还提交了 data/memory/facts.jsonl，切过去再切回来 data/ 就空了
（或者被 GitHub Desktop 收进了老分支的暂存里）。现在：项目文件夹外面有一份备份，data/ 被清空了下次打开自动找回。
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import keepsafe as ks


def _fill(data: Path) -> None:
    (data / "chats").mkdir(parents=True)
    (data / "memory").mkdir()
    (data / "brain" / "engine" / "b12835").mkdir(parents=True)
    (data / "logs").mkdir()
    (data / "settings.local.yaml").write_text("avatar:\n  port: 12345\nnet:\n  proxy: 127.0.0.1:7897\n", encoding="utf-8")
    (data / "chats" / "c1.json").write_text('{"title": "晚安"}', encoding="utf-8")
    (data / "memory" / "facts.jsonl").write_text('{"text": "他养了一只猫叫团子"}\n', encoding="utf-8")
    (data / "brain" / "state.json").write_text('{"model": "27B"}', encoding="utf-8")
    (data / "brain" / "engine" / "b12835" / "llama-server.exe").write_bytes(b"x" * 100)
    (data / "logs" / "desktop.log").write_text("log", encoding="utf-8")


def test_settings_and_chats_come_back_after_a_branch_switch_empties_data(tmp_path):
    data, env, root = tmp_path / "repo" / "data", tmp_path / "repo" / ".env", tmp_path / "home" / "backup"
    data.mkdir(parents=True)
    env.write_text("YUANDAI_API_KEY=sk-1\n", encoding="utf-8")
    assert ks.guard(data, env, root) is None                      # 第一次用：没得找回，放个记号
    _fill(data)
    assert ks.backup(data, env, root) >= 4
    latest = root / ks._key(data) / "latest"
    assert (latest / "settings.local.yaml").exists() and (latest / "brain" / "state.json").exists()
    assert not (latest / "logs").exists() and not (latest / "brain" / "engine").exists()   # 日志、引擎不备份
    # 切到老分支、再切回来：data/ 被整个收走了，.env 也没了
    shutil.rmtree(data)
    env.unlink()
    data.mkdir()
    assert ks.backup(data, env, root) == 0                        # 没有记号：不拿空的当最新的
    r = ks.guard(data, env, root)
    assert r and r["settings"] and r["env"] and r["chats"] == 1 and r["memory"]
    assert "port: 12345" in (data / "settings.local.yaml").read_text(encoding="utf-8")   # 自定义端口回来了
    assert env.read_text(encoding="utf-8") == "YUANDAI_API_KEY=sk-1\n"
    say = ks.notice(data)
    assert "切换了 git 分支" in say and "设置" in say and "1 段聊天" in say
    assert ks.notice(data) == ""                                  # 只提示一次


def test_nothing_is_overwritten_and_deleting_one_file_on_purpose_is_respected(tmp_path):
    data, root = tmp_path / "data", tmp_path / "backup"
    data.mkdir()
    ks.guard(data, None, root)
    _fill(data)
    ks.backup(data, None, root)
    (data / "settings.local.yaml").unlink()                       # “删掉这个文件恢复默认”：记号还在，不找回
    assert ks.guard(data, None, root) is None and not (data / "settings.local.yaml").exists()
    ks.backup(data, None, root)
    assert (root / ks._key(data) / "latest" / "settings.local.yaml").exists()   # 备份只增不删
    # 记号没了，但有的文件还在：已有的不覆盖
    (data / ks.MARK).unlink()
    (data / "chats" / "c1.json").write_text('{"title": "新的"}', encoding="utf-8")
    ks.guard(data, None, root)
    assert json.loads((data / "chats" / "c1.json").read_text(encoding="utf-8"))["title"] == "新的"
    assert (data / "settings.local.yaml").exists()


def test_a_fresh_download_in_another_folder_gets_the_latest_backup(tmp_path):
    root = tmp_path / "backup"
    old = tmp_path / "old" / "data"
    old.mkdir(parents=True)
    ks.guard(old, None, root)
    _fill(old)
    ks.backup(old, None, root)
    new = tmp_path / "new" / "data"
    r = ks.guard(new, None, root)
    assert r and (new / "settings.local.yaml").exists() and (new / ks.MARK).exists()
    days = list((root / ks._key(old) / "days").iterdir())
    assert len(days) == 1                                         # 每天一份


def test_big_files_are_left_out(tmp_path, monkeypatch):
    data, root = tmp_path / "data", tmp_path / "backup"
    data.mkdir()
    ks.guard(data, None, root)
    monkeypatch.setattr(ks, "MAX_FILE", 10)
    (data / "small.json").write_text("{}", encoding="utf-8")
    (data / "huge.bin").write_bytes(b"x" * 100)
    ks.backup(data, None, root)
    latest = root / ks._key(data) / "latest"
    assert (latest / "small.json").exists() and not (latest / "huge.bin").exists()


def test_backup_lives_outside_the_project_folder():
    from yuandai.config import PROJECT_ROOT
    win = ks.backup_root({"LOCALAPPDATA": r"C:\Users\me\AppData\Local"}) if sys.platform == "win32" else None
    root = ks.backup_root({})
    assert PROJECT_ROOT not in root.parents and root != PROJECT_ROOT
    assert ks.backup_root({"YUANDAI_BACKUP_DIR": "/tmp/yd-bk"}) == Path("/tmp/yd-bk")
    if win is not None:
        assert str(win).startswith(r"C:\Users\me\AppData\Local")

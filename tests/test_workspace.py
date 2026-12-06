"""工作文件夹（12-06 他：“工作区是默认的改不了，所有文件都混在一起”）：能换位置、单独存马上生效；每件事一个文件夹。"""
from __future__ import annotations

import datetime as dt
import os

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from yuandai import cloud_settings as cs
from yuandai import config as cfg
from yuandai import workspace as ws
from yuandai.config import load_settings
from yuandai.server import AppState, create_app
from yuandai.tools import ToolRegistry

from tests.test_server import fake_model_server, save


@pytest.fixture
def env(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    default = tmp_path / "default-ws"
    default.mkdir()
    monkeypatch.setattr(cfg, "work_base", lambda: default)
    conf = tmp_path / "config.yaml"
    conf.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=conf, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    client = TestClient(create_app(state, transport=httpx.MockTransport(fake_model_server)),
                        base_url="http://127.0.0.1:8765")
    return {"client": client, "state": state, "tmp": tmp_path, "work": work, "default": default}


def _local(env) -> dict:
    return yaml.safe_load((env["tmp"] / "data" / "settings.local.yaml").read_text(encoding="utf-8")) or {}


def test_he_can_move_the_work_folder_and_it_takes_effect_at_once(env):
    c, st = env["client"], env["state"]
    assert save(c, env["work"]).status_code == 200          # 先配好模型（她已经在用）
    info = c.get("/api/workspace").json()
    assert info["path"] == str(env["work"]) and info["is_default"] is False and info["default"] == str(env["default"])
    new = env["tmp"] / "D盘" / "远黛的文件"                  # 还不存在：替他建好
    r = c.post("/api/workspace", json={"path": str(new)})
    assert r.status_code == 200, r.text
    assert new.is_dir() and r.json()["path"] == str(new) and r.json()["applied"] is True
    assert _local(env)["working_dir"] == str(new)
    assert st.settings.working_dir == new and st.agent.settings.working_dir == new     # 不用重启
    assert str(new) in st.agent.system_prompt()
    # 换模型时不带工作目录（选模型那页的输入框拿掉了）：不会被改回去
    assert save(c, env["work"], working_dir="", model="deepseek-reasoner").status_code == 200
    assert st.settings.working_dir == new and st.settings.model == "deepseek-reasoner"
    # 恢复默认
    r = c.post("/api/workspace", json={"reset": True}).json()
    assert r["path"] == str(env["default"]) and r["is_default"] is True
    assert _local(env)["working_dir"] == str(env["default"]) and env["state"].settings.working_dir == env["default"]


@pytest.mark.parametrize("bad, why", [("相对路径", "完整的路径"), ("DATA", "数据文件夹"), ("FILE", "是一个文件")])
def test_unusable_folders_are_refused_with_a_reason(env, bad, why):
    c = env["client"]
    if bad == "DATA":
        bad = str(env["tmp"] / "data" / "sub")
    elif bad == "FILE":
        (env["tmp"] / "x.txt").write_text("x", encoding="utf-8")
        bad = str(env["tmp"] / "x.txt")
    r = c.post("/api/workspace", json={"path": bad})
    assert r.status_code == 400 and why in r.json()["detail"]
    assert env["state"].settings.working_dir == env["work"]


def test_new_loose_files_go_into_a_folder_for_the_thing(env):
    c, st = env["client"], env["state"]
    (env["work"] / "他放的.txt").write_text("原来的", encoding="utf-8")
    (env["work"] / "2026-12-05 霓虹雨城").mkdir()
    assert c.post("/api/workspace", json={"tidy": True}).json()["tidy_active"] is True
    tools = st.agent.tools
    out = tools.call("write_file", {"path": "游戏.html", "content": "<html>"})
    assert out.startswith("错误：") and "游戏.html" in out and "2026-12-05 霓虹雨城" in out
    assert not (env["work"] / "游戏.html").exists()
    ok = tools.call("write_file", {"path": "2026-12-06 小游戏/游戏.html", "content": "<html>"})
    assert "已写入" in ok and (env["work"] / "2026-12-06 小游戏" / "游戏.html").exists()
    # 已经在最外层的文件照常能改
    assert "错误" not in tools.call("write_file", {"path": "他放的.txt", "content": "改过"})
    assert "每件事一个文件夹" in st.agent.system_prompt()
    # 关掉就不管
    c.post("/api/workspace", json={"tidy": False})
    assert "已写入" in st.agent.tools.call("write_file", {"path": "随手.md", "content": "x"})
    assert "每件事一个文件夹" not in st.agent.system_prompt()


def test_a_project_folder_keeps_its_own_layout(tmp_path):
    (tmp_path / ".git").mkdir()
    conf = tmp_path / "config.yaml"
    conf.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\ntidy_workspace: true\n", encoding="utf-8")
    s = load_settings(conf, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")
    assert s.tidy is True and ws.tidy_active(s) is False
    assert "已写入" in ToolRegistry(s).call("write_file", {"path": "README.md", "content": "# x"})


def test_tidy_default_is_on_for_the_installed_program_only(tmp_path, monkeypatch):
    conf = tmp_path / "config.yaml"
    conf.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    load = lambda: load_settings(conf, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "l.yaml")  # noqa: E731
    assert load().tidy is False
    monkeypatch.setattr(cfg._paths, "installed", lambda: {"version": "0.23.5"})
    assert load().tidy is True


def test_old_loose_files_are_put_away_by_date_with_a_record(tmp_path):
    a, b, c = (tmp_path / n for n in ("核实.md", "make_jxc.py", "核实 (x).md"))
    for f, day in ((a, dt.datetime(2026, 12, 5, 10)), (b, dt.datetime(2026, 12, 6, 9)), (c, dt.datetime(2026, 12, 5, 11))):
        f.write_text(f.name, encoding="utf-8")
        os.utime(f, (day.timestamp(), day.timestamp()))
    (tmp_path / "2026-12-06 小游戏").mkdir()
    (tmp_path / ".hidden").write_text("x", encoding="utf-8")
    box = tmp_path / ws.OLD_LOOSE
    (box / "2026-12-05").mkdir(parents=True)
    (box / "2026-12-05" / "核实.md").write_text("上次收的", encoding="utf-8")     # 重名：不覆盖
    r = ws.tidy_up(tmp_path, now=dt.datetime(2026, 12, 6, 20))
    assert r["moved"] == 3 and r["skipped"] == 0
    assert (box / "2026-12-05" / "核实 (2).md").read_text(encoding="utf-8") == "核实.md"
    assert (box / "2026-12-05" / "核实.md").read_text(encoding="utf-8") == "上次收的"
    assert (box / "2026-12-06" / "make_jxc.py").exists()
    assert (tmp_path / ".hidden").exists() and (tmp_path / "2026-12-06 小游戏").is_dir()
    log = (box / ws.TIDY_LOG).read_text(encoding="utf-8")
    assert "make_jxc.py" in log and "2026-12-05" in log
    assert ws.loose_files(tmp_path) == []


def test_tidy_button_and_project_folders(env):
    c = env["client"]
    (env["work"] / "草稿.md").write_text("x", encoding="utf-8")
    info = c.get("/api/workspace").json()
    assert info["loose"] == 1 and info["loose_names"] == ["草稿.md"]
    r = c.post("/api/workspace/tidy").json()
    assert r["moved"] == 1 and r["state"]["loose"] == 0
    (env["work"] / ".git").mkdir()
    (env["work"] / "README.md").write_text("x", encoding="utf-8")
    r = c.post("/api/workspace/tidy").json()
    assert r["moved"] == 0 and r["why"] and (env["work"] / "README.md").exists()


def test_the_work_folder_stays_with_this_computer_when_settings_sync():
    mine = yaml.safe_dump({"working_dir": "D:\\远黛的文件", "model": {"model": "a"}}, allow_unicode=True)
    up = yaml.safe_load(cs._outgoing("settings", mine))
    assert "working_dir" not in up and up["model"] == {"model": "a"}
    other = yaml.safe_dump({"working_dir": "C:\\别的电脑", "model": {"model": "b"}}, allow_unicode=True)
    down = yaml.safe_load(cs._incoming("settings", other, mine))
    assert down["working_dir"] == "D:\\远黛的文件" and down["model"] == {"model": "b"}


def test_folder_names_are_safe():
    assert ws.folder_name('a/b:c*?"<>|', dt.date(2026, 12, 6)) == "2026-12-06 a b c"
    assert ws.folder_name("", dt.date(2026, 12, 6)) == "2026-12-06 这件事"

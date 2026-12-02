"""装好的程序从发布仓库更新（updates.ReleaseUpdates）、启动器装下载好的新版（launch.run_pending_update）。"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yuandai import updates as upd

EXE = b"MZ" + b"x" * 5000


def fake_github(tag="v2026.1209.0930", body="- #183 模型库\n- #184 安装包\n说明文字", digest=None):
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "api.github.com":
            return httpx.Response(200, json={
                "tag_name": tag, "body": body,
                "assets": [{"name": f"YuanDai-Setup-{tag}.exe", "size": len(EXE),
                            "digest": digest or "sha256:" + hashlib.sha256(EXE).hexdigest(),
                            "browser_download_url": f"https://github.com/a/b/releases/download/{tag}/x.exe"}]})
        rng = req.headers.get("range")
        if rng:
            a, b = rng.split("=")[1].split("-")
            a, b = int(a), min(int(b), len(EXE) - 1)
            return httpx.Response(206, content=EXE[a:b + 1], headers={"content-range": f"bytes {a}-{b}/{len(EXE)}"})
        return httpx.Response(200, content=EXE)
    return httpx.MockTransport(handler)


def make(tmp_path, version="2026.1208.1030", **kw):
    return upd.ReleaseUpdates({"version": version, "repo": "alaxeecc/yuandai-releases"}, tmp_path / "data",
                              transport=fake_github(**kw))


def test_newer_release_found_and_downloaded(tmp_path):
    u = make(tmp_path)
    assert u.unavailable() == "" and u.head_label() == "2026.1208.1030"
    s = u.status(fetch=True)
    assert s["ok"] and s["mode"] == "release" and s["behind"] == 1 and s["target"] == "v2026.1209.0930"
    assert [n["title"] for n in s["news"]] == ["#183 模型库", "#184 安装包"]
    r = u.apply()
    assert r["restart"] and r["to"] == "v2026.1209.0930"
    pending = json.loads((tmp_path / "data" / "updates" / upd.PENDING).read_text(encoding="utf-8"))
    assert Path(pending["installer"]).read_bytes() == EXE


def test_same_or_older_is_not_an_update(tmp_path):
    assert make(tmp_path, version="2026.1209.0930").status(fetch=True)["behind"] == 0
    assert make(tmp_path, version="2026.1210.0001").status(fetch=True)["behind"] == 0
    assert make(tmp_path, version="2026.1210.0001").apply()["updated"] == 0


def test_bad_download_changes_nothing(tmp_path):
    u = make(tmp_path, digest="sha256:" + "0" * 64)
    try:
        u.apply()
        raise AssertionError("应该失败")
    except ValueError as e:
        assert "什么都没动" in str(e)
    assert not (tmp_path / "data" / "updates" / upd.PENDING).exists()


def test_offline_is_quiet(tmp_path):
    def down(req):
        raise httpx.ConnectError("no network")
    u = upd.ReleaseUpdates({"version": "1", "repo": "a/b"}, tmp_path, transport=httpx.MockTransport(down))
    s = u.status(fetch=True)
    assert s["ok"] and s["behind"] == 0 and "连不上" in s["error"]


def test_version_key():
    assert upd.version_key("v2026.1209.0930") > upd.version_key("2026.1208.2359")
    assert upd.version_key("") == (0,)


def test_launcher_runs_pending_installer_and_stops(tmp_path, monkeypatch):
    import launch
    from yuandai import paths
    data = tmp_path / "data"
    (data / "updates").mkdir(parents=True)
    exe = data / "updates" / "YuanDai-Setup.exe"
    exe.write_bytes(EXE)
    (data / "updates" / "pending.json").write_text(json.dumps({"installer": str(exe), "version": "v2"}),
                                                    encoding="utf-8")
    monkeypatch.setattr(paths, "data_dir", lambda: data)
    monkeypatch.setattr(paths, "logs_dir", lambda: data / "logs")
    monkeypatch.setattr(launch, "note", lambda text: None)
    monkeypatch.setattr(launch.sys, "platform", "win32")
    started = []
    monkeypatch.setattr(launch.subprocess, "Popen", lambda cmd, **kw: started.append(cmd))
    assert launch.run_pending_update() is True
    assert started[0][0] == str(exe) and "/VERYSILENT" in started[0]
    assert not (data / "updates" / "pending.json").exists()        # 只装一次
    assert launch.run_pending_update() is False

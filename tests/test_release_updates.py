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


def web_only_github(tag="v2026.1209.0930", sha=True, assets_page=True, exe=EXE):
    """接口回 403（一小时 60 次用完了）：只有网页能用。"""
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        if req.url.host == "api.github.com":
            return httpx.Response(403, json={"message": "API rate limit exceeded"})
        path = req.url.path
        if path.endswith("/releases/latest"):
            return httpx.Response(302, headers={"location": f"https://github.com/alaxeecc/yuandai-releases/releases/tag/{tag}"})
        if "/expanded_assets/" in path:
            if not assets_page:
                return httpx.Response(500)
            name = f"YuanDai-Setup-{tag[1:]}.exe"
            digest = f'<span class="Truncate-text">sha256:{hashlib.sha256(exe).hexdigest()}</span>' if sha else ""
            return httpx.Response(200, text=(
                f'<a href="/alaxeecc/yuandai-releases/releases/download/{tag}/{name}" rel="nofollow">'
                f'<span class="text-bold">{name}</span></a>{digest}<span>99.5 MB</span>'
                f'<a href="/alaxeecc/yuandai-releases/archive/refs/tags/{tag}.zip">Source code</a>'))
        if "/releases/download/" in path:
            return httpx.Response(200, content=exe)
        return httpx.Response(404)
    return httpx.MockTransport(handler), seen


def test_rate_limited_api_falls_back_to_the_web_page(tmp_path):
    t, seen = web_only_github()
    u = upd.ReleaseUpdates({"version": "2026.1208.1030", "repo": "alaxeecc/yuandai-releases"}, tmp_path / "d", transport=t)
    s = u.status(fetch=True)
    assert s["error"] == "" and s["behind"] == 1 and s["target"] == "v2026.1209.0930"
    asset = u._asset(u._latest)
    assert asset["name"] == "YuanDai-Setup-2026.1209.0930.exe" and asset["digest"] == "sha256:" + hashlib.sha256(EXE).hexdigest()
    r = u.apply()
    assert r["restart"] and r["to"] == "v2026.1209.0930"
    pending = json.loads((tmp_path / "d" / "updates" / upd.PENDING).read_text(encoding="utf-8"))
    assert Path(pending["installer"]).read_bytes() == EXE
    assert any(x.endswith("/releases/download/v2026.1209.0930/YuanDai-Setup-2026.1209.0930.exe") for x in seen)


def test_web_fallback_without_sha_uses_github_only_and_checks_it_is_an_installer(tmp_path):
    t, seen = web_only_github(assets_page=False)
    u = upd.ReleaseUpdates({"version": "2026.1208.1030", "repo": "alaxeecc/yuandai-releases"}, tmp_path / "d", transport=t)
    assert u.status(fetch=True)["behind"] == 1
    u.apply()
    assert not any("gh-proxy" in x or "ghfast" in x or "ghproxy" in x for x in seen)   # 没法核对：不用第三方镜像
    t, _ = web_only_github(sha=False, exe=b"<html>blocked</html>" * 300)
    u = upd.ReleaseUpdates({"version": "2026.1208.1030", "repo": "alaxeecc/yuandai-releases"}, tmp_path / "e", transport=t)
    try:
        u.apply()
        raise AssertionError("应该失败")
    except ValueError as e:
        assert "不是安装程序" in str(e)
    assert not (tmp_path / "e" / "updates" / upd.PENDING).exists()
    t, _ = web_only_github(tag="v2026.1208.1030")
    u = upd.ReleaseUpdates({"version": "2026.1208.1030", "repo": "alaxeecc/yuandai-releases"}, tmp_path / "f", transport=t)
    assert u.status(fetch=True)["behind"] == 0


def test_version_key():
    assert upd.version_key("v2026.1209.0930") > upd.version_key("2026.1208.2359")
    assert upd.version_key("") == (0,)


def test_new_version_numbers_beat_old_date_numbers():
    """12-05 改成 0.9.0 这种版本号：装着日期版本的（过渡版以后）必须看得到 0.9.0 是新的。"""
    k = upd.version_key
    assert k("v0.9.0") > k("v2026.1204.2309") > k("2026.1204.2235")
    assert k("v0.9.1") > k("v0.9.0")
    assert k("v0.10.0") > k("v0.9.9")          # 不是按字面比
    assert k("v1.0.0") > k("v0.99.3")
    assert k("v1.0") == k("1.0.0")
    assert k("v0.9.0") > k("")


def test_installed_date_version_sees_new_release(tmp_path):
    """装着过渡版（日期版本号）的电脑：发布仓库最新的是 v0.9.0，应该提示有新版本。"""
    t, _ = web_only_github(tag="v0.9.0")
    u = upd.ReleaseUpdates({"version": "2026.1205.0930", "repo": "alaxeecc/yuandai-releases"}, tmp_path / "g", transport=t)
    s = u.status(fetch=True)
    assert s["behind"] == 1 and s["target"] == "v0.9.0"
    t, _ = web_only_github(tag="v0.9.0")
    u = upd.ReleaseUpdates({"version": "0.9.0", "repo": "alaxeecc/yuandai-releases"}, tmp_path / "h", transport=t)
    assert u.status(fetch=True)["behind"] == 0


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

"""Windows 安装包的几个文件（packaging/windows/）互相对得上、程序要用的文件都打进去了。

真正的安装包只能在 Windows 机器上做（GitHub Actions）；这里先把容易漏的挡在前面：
以后程序多读了一个程序文件夹里的文件，安装包里却没有，装好的远黛就会少东西。
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIN = ROOT / "packaging" / "windows"


def included() -> set[str]:
    text = (WIN / "build.ps1").read_text(encoding="utf-8-sig")
    block = re.search(r"\$include = @\((.*?)\)", text, re.S).group(1)
    return set(re.findall(r'"([^"]+)"', block))


def test_everything_the_program_reads_from_its_folder_is_packed():
    inc = included()
    refs = subprocess.run(["git", "grep", "-hoE", r'(PROJECT_ROOT|ROOT) / "[^"]+"', "--", "yuandai/*.py", "launch.py"],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout
    names = {m for m in re.findall(r'/ "([^"]+)"', refs)} - {".venv", "python", "data", ".env", "installed.json"}   # 老位置的 .env；installed.json 打包时写
    assert names and names <= inc, names - inc
    for name in inc:
        assert (ROOT / name).exists(), name
    for private in ("tests", "docs", "memory", "design", "AGENTS.md", "PROJECT_STATE.md", ".env"):
        assert private not in inc


SHOULD = ROOT / "packaging" / "should_build.sh"


def test_release_check_rebuilds_when_packed_files_change():
    pattern = re.search(r"RELEVANT='([^']+)'", SHOULD.read_text(encoding="utf-8")).group(1)
    for name in included() - {".env.example", "README.md"}:
        probe = name + ("/x.py" if (ROOT / name).is_dir() else "")
        assert re.match(pattern, probe), name


def run_check(tmp_path, last_body: str, changed: str, force: str = "") -> dict:
    """用假的 gh 跑 should_build.sh：main 最新是 bbbb，上一个 Release 的说明是 last_body，中间改了 changed。"""
    import os
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    (fake / "gh").write_text(
        "#!/usr/bin/env bash\n"
        'case "$*" in\n'
        '  *commits/main*) echo bbbb ;;\n'
        f'  *"release view"*) printf %s {last_body!r} ;;\n'
        f'  *compare*) printf "%s\\n" {changed!r} ;;\n'
        "esac\n", encoding="utf-8")
    (fake / "gh").chmod(0o755)
    out = tmp_path / "out.txt"
    out.write_text("", encoding="utf-8")
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}", "GITHUB_OUTPUT": str(out), "SOURCE_TOKEN": "x",
           "GH_TOKEN": "y", "RELEASE_REPO": "a/b", "FORCE": force}
    subprocess.run(["bash", str(SHOULD)], env=env, check=True, capture_output=True)
    return dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").split())


def test_release_check_builds_only_for_program_changes(tmp_path):
    body = "- 模型库（#183）\n\n<!-- sha:aaaa -->"
    assert run_check(tmp_path, body, "yuandai/server.py\ndocs/x.md") == {"sha": "bbbb", "go": "true"}
    assert run_check(tmp_path, body, "docs/x.md\ntests/test_x.py\nPROJECT_STATE.md")["go"] == "false"
    assert run_check(tmp_path, body, "docs/x.md", force="true")["go"] == "true"        # 手动点的
    assert run_check(tmp_path, "", "docs/x.md")["go"] == "true"                          # 还没发过
    assert run_check(tmp_path, "- x\n\n<!-- sha:bbbb -->", "yuandai/a.py")["go"] == "false"   # 已经是最新的


def test_installer_relaunches_after_silent_update_and_keeps_her_things():
    iss = (WIN / "yuandai.iss").read_text(encoding="utf-8-sig")
    run = iss.split("\n[Run]\n")[1].split("\n[")[0]
    assert "postinstall" in run and "skipifsilent" not in run       # 远黛里点“更新”（悄悄装）：装完自己打开
    assert r"DefaultDirName={localappdata}\Programs\YuanDai" in iss and "PrivilegesRequired=lowest" in iss
    deleted = re.findall(r'Name: "\{app\}\\([^"]+)"', iss.split("\n[InstallDelete]\n")[1].split("\n[Files]")[0])
    assert deleted == ["yuandai", "python"]                            # 她的东西不在程序文件夹里，也不删
    launch = (ROOT / "launch.py").read_text(encoding="utf-8")
    assert "/VERYSILENT" in launch and "OutputBaseFilename=YuanDai-Setup-" in iss   # 下载的是 .exe（updates.py）

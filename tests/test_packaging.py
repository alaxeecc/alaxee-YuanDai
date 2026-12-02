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
    names = {m for m in re.findall(r'/ "([^"]+)"', refs)} - {".venv", "python", "data"}
    assert names and names <= inc, names - inc
    for name in inc:
        assert (ROOT / name).exists(), name
    for private in ("tests", "docs", "memory", "design", "AGENTS.md", "PROJECT_STATE.md", ".env"):
        assert private not in inc


def test_release_workflow_rebuilds_when_packed_files_change():
    wf = (WIN / "release-workflow.yml").read_text(encoding="utf-8")
    pattern = re.search(r"grep -qE '([^']+)'", wf).group(1)
    for name in included() - {".env.example", "README.md"}:
        probe = name + ("/x.py" if (ROOT / name).is_dir() else "")
        assert re.match(pattern, probe), name


def test_installer_relaunches_after_silent_update_and_keeps_her_things():
    iss = (WIN / "yuandai.iss").read_text(encoding="utf-8-sig")
    run = iss.split("\n[Run]\n")[1].split("\n[")[0]
    assert "postinstall" in run and "skipifsilent" not in run       # 远黛里点“更新”（悄悄装）：装完自己打开
    assert r"DefaultDirName={localappdata}\Programs\YuanDai" in iss and "PrivilegesRequired=lowest" in iss
    deleted = re.findall(r'Name: "\{app\}\\([^"]+)"', iss.split("\n[InstallDelete]\n")[1].split("\n[Files]")[0])
    assert deleted == ["yuandai", "python"]                            # 她的东西不在程序文件夹里，也不删
    launch = (ROOT / "launch.py").read_text(encoding="utf-8")
    assert "/VERYSILENT" in launch and "OutputBaseFilename=YuanDai-Setup-" in iss   # 下载的是 .exe（updates.py）

"""Windows 安装包的几个文件（packaging/windows/）互相对得上、程序要用的文件都打进去了。

真正的安装包只能在 Windows 机器上做（GitHub Actions）；这里先把容易漏的挡在前面：
以后程序多读了一个程序文件夹里的文件，安装包里却没有，装好的远黛就会少东西。
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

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
    # 安装包是公开下载的：有他邮箱、路径、云端项目的文档不带。测试从 12-03 起带上（她在装好的程序里自己修程序要跑，self_repair.py）
    for private in ("docs", "memory", "design", "AGENTS.md", "PROJECT_STATE.md", ".env"):
        assert private not in inc
    assert {"tests", "pytest.ini", "requirements-dev.txt"} <= inc


SHOULD = ROOT / "packaging" / "should_build.sh"


def test_release_check_rebuilds_when_packed_files_change():
    pattern = re.search(r"RELEVANT='([^']+)'", SHOULD.read_text(encoding="utf-8")).group(1)
    # 只改了测试不用重新出安装包（装好的程序里的测试是给她自己修程序跑的，下一次改程序时一起带上）
    for name in included() - {".env.example", "README.md", "tests", "pytest.ini"}:
        probe = name + ("/x.py" if (ROOT / name).is_dir() else "")
        assert re.match(pattern, probe), name


def run_check(tmp_path, last_body: str, changed: str, force: str = "", gate: int | None = None) -> dict:
    """用假的 gh 跑 should_build.sh：main 最新是 bbbb，上一个 Release 的说明是 last_body，中间改了 changed。"""
    import shutil
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("这台电脑上没有 bash（Windows 默认没有）：发布仓库的脚本只能在 Linux/CI 上验")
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
    if gate is not None:                     # 记忆考试关卡（packaging/exam_gate.py）换成假的：退出码 gate
        (fake / "python3").write_text(f"#!/usr/bin/env bash\nexit {gate}\n", encoding="utf-8")
        (fake / "python3").chmod(0o755)
    out = tmp_path / "out.txt"
    out.write_text("", encoding="utf-8")
    env = {**os.environ, "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}", "GITHUB_OUTPUT": str(out),
           "SOURCE_TOKEN": "x", "GH_TOKEN": "y", "RELEASE_REPO": "a/b", "FORCE": force,
           "EXAM_GATE": "on" if gate is not None else "off"}
    subprocess.run([bash, str(SHOULD)], env=env, check=True, capture_output=True)
    return dict(line.split("=", 1) for line in out.read_text(encoding="utf-8").split())


def test_release_check_builds_only_for_program_changes(tmp_path):
    body = "- 模型库（#183）\n\n<!-- sha:aaaa -->"
    assert run_check(tmp_path, body, "yuandai/server.py\ndocs/x.md") == {"sha": "bbbb", "go": "true"}
    assert run_check(tmp_path, body, "docs/x.md\ntests/test_x.py\nPROJECT_STATE.md")["go"] == "false"
    assert run_check(tmp_path, body, "docs/x.md", force="true")["go"] == "true"        # 手动点的
    assert run_check(tmp_path, "", "docs/x.md")["go"] == "true"                          # 还没发过
    assert run_check(tmp_path, "- x\n\n<!-- sha:bbbb -->", "yuandai/a.py")["go"] == "false"   # 已经是最新的


def test_release_check_stops_only_when_the_memory_exam_says_so(tmp_path):
    body = "- x\n\n<!-- sha:aaaa -->"
    assert run_check(tmp_path, body, "yuandai/a.py", gate=3)["go"] == "false"            # 分数掉了
    assert run_check(tmp_path, body, "yuandai/a.py", gate=0)["go"] == "true"
    assert run_check(tmp_path, body, "yuandai/a.py", gate=1)["go"] == "true"             # 关卡自己出错：不卡发版
    assert run_check(tmp_path, body, "yuandai/a.py", gate=127)["go"] == "true"           # 没有 python3


def test_installer_relaunches_after_silent_update_and_keeps_her_things():
    iss = (WIN / "yuandai.iss").read_text(encoding="utf-8-sig")
    run = iss.split("\n[Run]\n")[1].split("\n[")[0]
    assert "postinstall" in run and "skipifsilent" not in run       # 远黛里点“更新”（悄悄装）：装完自己打开
    assert r"DefaultDirName={localappdata}\Programs\YuanDai" in iss and "PrivilegesRequired=lowest" in iss
    deleted = re.findall(r'Name: "\{app\}\\([^"]+)"', iss.split("\n[InstallDelete]\n")[1].split("\n[Files]")[0])
    assert "app\\yuandai" in deleted and "app\\python" in deleted          # 程序和自带的 Python 每次整个换新
    for name in deleted:                                               # 她的东西不在程序文件夹里，也不删
        assert not re.search(r"(^|\\)(data|workspace|\.env)$", name), name
    launch = (ROOT / "launch.py").read_text(encoding="utf-8")
    assert "/VERYSILENT" in launch and "OutputBaseFilename=YuanDai-Setup-" in iss   # 下载的是 .exe（updates.py）


def section(iss: str, name: str) -> str:
    return iss.split(f"\n[{name}]\n")[1].split("\n[")[0]


def test_installed_folder_is_launcher_plus_app():
    """装好的文件夹：最上面是带她图标的 远黛.exe，其余（程序、Python、卸载程序）都收在 app\\ 里；
    桌面、开始菜单、装完打开、开机自动启动都指向 远黛.exe。"""
    iss = (WIN / "yuandai.iss").read_text(encoding="utf-8-sig")
    assert r"UninstallFilesDir={app}\app" in iss and r"UninstallDisplayIcon={app}\远黛.exe" in iss
    for block in (section(iss, "Icons"), section(iss, "Run")):
        targets = re.findall(r'Filename: "([^"]+)"', block)
        targets = [t for t in targets if t != r"{sys}\ie4uinit.exe"]     # 装完让 Windows 重读图标缓存（桌面图标换过）
        assert targets and set(targets) == {r"{app}\远黛.exe"}, targets
    from yuandai import native_window
    assert section(iss, "Icons").count(f'AppUserModelID: "{native_window.APP_ID}"') == 2   # 固定到任务栏的就是她的窗口
    assert """'"' + ExpandConstant('{app}\\远黛.exe') + '" --quiet'""" in iss           # 开机自动启动也改成 远黛.exe
    # 老的排法（文件都摊在安装文件夹里）更新上来：摊着的都清掉
    deleted = set(re.findall(r'Name: "\{app\}\\([^"]+)"', section(iss, "InstallDelete")))
    for name in included():
        assert name in deleted or (name.startswith("requirements") and "requirements*.txt" in deleted), name
    assert {"unins000.exe", "unins000.dat", "installed.json"} <= deleted


def test_installer_is_chinese_and_branded():
    iss = (WIN / "yuandai.iss").read_text(encoding="utf-8-sig")
    assert 'MessagesFile: "ChineseSimplified.isl"' in iss and "ZhIsl" not in iss     # 不再打包时现下载（地址没了就成了英文）
    isl = (WIN / "ChineseSimplified.isl").read_bytes()
    assert isl.startswith(b"\xef\xbb\xbf") and "LanguageName=简体中文" in isl.decode("utf-8-sig")
    assert "DisableWelcomePage=no" in iss and "WizardImageFile=" in iss and "WizardSmallImageFile=" in iss
    build = (WIN / "build.ps1").read_text(encoding="utf-8-sig")
    assert "raw.githubusercontent.com" not in build and "/DArtDir=" in build and "art.py" in build


def test_launcher_and_python_agree_on_names():
    """远黛.exe（C）和 Python 这边约好的名字：对不上的话启动画面收不起来 / 任务栏分成两组 / 找不到入口。"""
    c = (WIN / "launcher" / "launcher.c").read_text(encoding="utf-8")
    from yuandai import native_window, paths

    def wide(macro: str) -> str:
        raw = re.search(rf'#define {macro} L"([^"]+)"', c).group(1)
        return raw.encode("ascii").decode("unicode_escape")
    assert wide("SPLASH_CLASS") == paths.SPLASH_CLASS
    assert wide("APP_ID") == native_window.APP_ID
    assert wide("APP_TITLE") == native_window.TITLE
    assert wide("ENTRY_NAME") == "远黛.pyw" and (ROOT / "远黛.pyw").exists()
    assert paths.LAUNCHER_NAME == "远黛.exe"
    for env in ("YUANDAI_EXE", "YUANDAI_SPLASH", "spawn-python"):
        assert env in c
    assert '"--quiet"' in (ROOT / "yuandai" / "desktop.py").read_text(encoding="utf-8") or "--quiet" in c


def test_art_for_splash_and_wizard(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("art", WIN / "art.py")
    art = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(art)
    art.main(tmp_path, "2026.1202.1337")
    from PIL import Image
    assert not (tmp_path / "splash.bmp").exists()          # 启动画面不再是一张卡片图（12-03：图标自己的动画，没有外框）
    for pct, size in art.WIZ_LARGE.items():
        assert Image.open(tmp_path / f"wizard-large-{pct}.bmp").size == size
    for pct, size in art.WIZ_SMALL.items():
        raw = (tmp_path / f"wizard-small-{pct}.bmp").read_bytes()
        assert raw[:2] == b"BM" and int.from_bytes(raw[28:30], "little") == 32      # 32 位带透明
        assert int.from_bytes(raw[18:22], "little") == size[0]
    rc = (tmp_path / "launcher.rc").read_text(encoding="utf-8")
    assert "FILEVERSION 2026,1202,1337,0" in rc and '"FileDescription", "远黛"' in rc
    icon = re.search(r'1 ICON "([^"]+)"', rc).group(1)
    assert Path(icon).exists()
    frames = re.findall(r'^(\d+) RCDATA "([^"]+)"', rc, re.M)
    assert frames and all(Path(f).exists() for _, f in frames)
    ids = {int(i) for i, _ in frames}
    meta = json.loads((WIN / "splash" / "frames.json").read_text(encoding="utf-8"))
    assert ids == set(range(200, 200 + meta["intro"])) | set(range(300, 300 + meta["loop"])) | {400}
    assert (tmp_path / "launcher.manifest").exists()


def test_splash_is_the_icon_animation_without_a_frame():
    """12-03：启动动画就用图标本身的动画，不要外框。launcher.c 的帧数要和生成的帧一致，透明那圈和无框图标同一条曲线。"""
    c = (WIN / "launcher" / "launcher.c").read_text(encoding="utf-8")
    meta = json.loads((WIN / "splash" / "frames.json").read_text(encoding="utf-8"))
    for name, key in (("SPLASH_FPS", "fps"), ("SPLASH_INTRO", "intro"), ("SPLASH_LOOP", "loop"), ("SPLASH_LOOP_FROM", "loop_from")):
        assert re.search(rf"#define {name} {meta[key]}\b", c), name
    assert "UpdateLayeredWindow" in c and "ULW_ALPHA" in c                     # 每个像素自己的透明度
    assert "CS_DROPSHADOW" not in c and "LWA_ALPHA" not in c                  # 没有卡片的阴影、圆角底板
    assert len(list((WIN / "splash").glob("intro-*.jpg"))) == meta["intro"]
    assert len(list((WIN / "splash").glob("loop-*.jpg"))) == meta["loop"]
    assert meta["layout"] == "color-over-alpha" and "g_icon * 2" in c         # 每帧上半颜色、下半透明度：只有画里的东西，没有底色
    assert not (WIN / "splash" / "mask.png").exists() and "RES_MASK" not in c
    from PIL import Image
    S = meta["size"]
    for name in ("intro-000.jpg", "intro-030.jpg", "loop-000.jpg"):
        f = Image.open(WIN / "splash" / name).convert("L")
        assert f.size == (S, S * 2)
        assert f.getpixel((2, S + 2)) < 8 and f.getpixel((S - 3, S * 2 - 3)) < 8   # 四个角全透明（没有方底）
    f = Image.open(WIN / "splash" / "loop-000.jpg").convert("L")
    assert f.getpixel((S * 88 // 140, S + S * 53 // 140)) > 200                      # 晨星那里不透明
    assert f.getpixel((S // 2, S + 20)) < 60                                            # 上边中间（原来天空的地方）现在透明


def test_launcher_env_is_visible_to_python_and_inno_comes_from_github():
    """2026-12-02 CI 两处失败：远黛.exe 设的环境变量 Python 里读不到（只改了 Windows 那份，os.environ 读 C 运行库那份）；
    choco 上没有 Inno Setup 6.7.4。"""
    import re

    c = (WIN / "launcher" / "launcher.c").read_text(encoding="utf-8")
    assert "_wputenv_s(name, value)" in c
    assert len(re.findall(r"SetEnvironmentVariableW\(", c)) == 1          # 只在 set_env 里：每个变量两份都改
    for name in ("YUANDAI_EXE", "YUANDAI_SPLASH", "PYTHONHOME", "PYTHONPATH"):
        assert f'set_env(L"{name}"' in c
    ps = (WIN / "build.ps1").read_text(encoding="utf-8-sig")
    assert "choco install" not in ps
    assert "github.com/jrsoftware/issrc/releases/download/is-6_7_4/innosetup-6.7.4.exe" in ps
    assert "Get-AuthenticodeSignature" in ps


def test_lock_file_pins_every_requirement_the_installer_installs():
    """requirements-lock-windows.txt 钉死安装包组件的版本（12-04）：requirements*.txt 加了组件或改了范围却没重新生成，
    pip -c 会装不上（版本不在范围里）或者新组件没钉住。这里先挡住，提示跑 packaging/lock_deps.sh。"""
    req = pytest.importorskip("packaging.requirements")
    lock = {}
    for line in (ROOT / "requirements-lock-windows.txt").read_text(encoding="utf-8").splitlines():
        if "==" in line and not line.startswith("#"):
            name, ver = line.split("==")
            lock[re.sub(r"[-_.]+", "-", name.strip().lower())] = ver.strip()
    win = {"sys_platform": "win32", "platform_system": "Windows", "os_name": "nt", "python_version": "3.12",
           "python_full_version": "3.12.10", "platform_machine": "AMD64", "implementation_name": "cpython"}
    wanted = ["pip", "pytest>=8.0"]
    for f in ("requirements.txt", "requirements-voice.txt", "requirements-desktop.txt"):
        wanted += [x.split(" #")[0].strip() for x in (ROOT / f).read_text(encoding="utf-8").splitlines()
                   if x.strip() and not x.lstrip().startswith(("#", "-"))]
    for line in wanted:
        r = req.Requirement(line)
        if r.marker and not r.marker.evaluate(win):
            continue
        name = re.sub(r"[-_.]+", "-", r.name.lower())
        assert name in lock, f"{name} 没钉版本：跑 bash packaging/lock_deps.sh"
        assert r.specifier.contains(lock[name], prereleases=True), f"{name}=={lock[name]} 不满足 {r.specifier}：跑 bash packaging/lock_deps.sh"
    text = (WIN / "build.ps1").read_text(encoding="utf-8-sig")
    assert "-c $lock" in text and "requirements-lock-windows.txt" in text


def test_release_runs_the_tests_before_building():
    """做安装包之前先跑测试（2026-12-05；守门的写法来自豆包的 #264）。

    防的是以后有人嫌慢把这段删掉、挪到打包后面、或者不按锁文件装（那样测的和安装包里装的不是同一套版本）。
    v2026.1204.1919 在 Windows 上第一次全过，拦截打开了（$TestsBlock = $true）：不许悄悄改回“只报告”。
    """
    ps = (WIN / "ci.ps1").read_text(encoding="utf-8-sig")
    assert (WIN / "ci.ps1").read_bytes().startswith(b"\xef\xbb\xbf")     # Windows PowerShell 5.1 没 BOM 会把中文读坏
    testing = ps.index("-m pytest")
    building = ps.index('windows\\build.ps1"')
    assert testing < building, "跑测试必须排在打安装包之前"
    install = ps.index("-c requirements-lock-windows.txt")
    assert install < testing, "装测试组件时就按锁文件钉版本"
    assert "$TestsBlock = $true" in ps and 'throw "发布前测试没全过' in ps   # 没过就不出安装包
    assert "$pipCode -ne 0" in ps                                          # 组件没装上也算没过，不能当成“测试全过”
    npm = ps.index("Get-Command npm.cmd")
    assert install < npm < testing, "PI shim 的 npm 依赖必须在测试前装好"
    assert "$npmCode -ne 0" in ps and "$pipCode -ne 0 -or $npmCode -ne 0" in ps  # npm/pip 装不上都要拦住
    assert "-m pytest -q -p no:cacheprovider -W ignore tests" in ps          # 整个 tests 都跑，含防黑框检查
    assert "YUANDAI_SKIP_TESTS" in ps and "::warning title=这次没跑发布前测试" in ps   # 紧急跳过必须留痕

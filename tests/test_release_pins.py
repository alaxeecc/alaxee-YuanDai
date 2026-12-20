"""发布前守门（离线）：ci.ps1 跑哪些测试、Windows 安装包组件钉了哪些版本，两边别悄悄走样。

守的是三件已经踩过或差点踩到的事：
1. 发布前测试只跑 tests、漏了离线能跑的 memory/；又或者把当前基线会红的 tests/test_weekly_blind.py
   （等 A 窗口接入 yuandai.turn_memory）和需要 npm ci / 浏览器的 tests/e2e 放进必跑项，导致出不了包。
2. build.ps1 单独装 ziglang==0.17.1 编启动器，但 requirements-lock-windows.txt 里没有它：锁文件管不到这份，
   重新跑 packaging/lock_deps.sh 也不会把它带回来。
3. memory/ 的符号链接用例在无权限的 Windows 上因 WinError 1314 失败（应该跳过），把整个 memory 套件染红。
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIN = ROOT / "packaging" / "windows"
CI = WIN / "ci.ps1"
BUILD = WIN / "build.ps1"
LOCK = ROOT / "requirements-lock-windows.txt"
LOCK_SCRIPT = ROOT / "packaging" / "lock_deps.sh"


def read_ps1(path):
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), f"{path.name} 丢了 UTF-8 BOM：Windows PowerShell 5.1 会把中文读坏"
    return raw.decode("utf-8-sig")


def pytest_args(text):
    match = re.search(r'-ArgumentList\s+"([^"]*-m pytest[^"]*)"', text)
    assert match, "ci.ps1 里找不到 pytest 调用"
    return match.group(1)


def lock_entries():
    lines = [line for line in LOCK.read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.startswith("#")]
    return lines


def test_ci_runs_memory_offline_and_excludes_known_red_or_online_categories():
    ps = read_ps1(CI)
    tokens = pytest_args(ps).split()
    assert "tests" in tokens and "memory" in tokens, "发布前测试要同时跑 tests 和离线可跑的 memory/"
    ignored = sorted(t for t in tokens if t.startswith("--ignore="))
    assert ignored == ["--ignore=tests/e2e", "--ignore=tests/test_weekly_blind.py"], ignored
    # 排除的理由要写在脚本里，不能只是一个没有出处的 --ignore
    assert "turn_memory" in ps and "A 窗口" in ps, "test_weekly_blind.py 排除原因：等 A 接入 turn_memory 后再加入"
    assert "npm ci" in ps and "tests/e2e" in ps, "e2e 不纳入的原因：要 npm ci 联网装依赖 + 浏览器，不能离线跑"
    assert "memory/*.mjs" in ps, "memory 的 node 测试当前基线有失败，要在注释里写明"
    # 顺序不能变：按锁文件装组件 → 跑测试 → 才打安装包（test_packaging 守得更细，这里顺带钉住）
    assert ps.index("-c requirements-lock-windows.txt") < ps.index("-m pytest") < ps.index('windows\\build.ps1"')


def test_excluded_categories_stay_excluded_for_the_recorded_reason():
    # test_weekly_blind.py 还在仓库里：A 接入 turn_memory 后应把它从 --ignore 里去掉
    assert (ROOT / "tests" / "test_weekly_blind.py").exists()
    # tests/e2e 确实没有 pytest 能收集的用例，且依赖 npm 装浏览器自动化组件
    e2e = ROOT / "tests" / "e2e"
    assert not list(e2e.glob("test_*.py")), "tests/e2e 有 pytest 用例了：评估能否离线纳入 ci.ps1"
    package = (e2e / "package.json").read_text(encoding="utf-8")
    assert "puppeteer-core" in package and "@sparticuz/chromium" in package
    # 安装包源码不带 memory/（build.ps1 的 $include 不含它），memory 测试只在仓库里跑
    build = read_ps1(BUILD)
    include = re.search(r"\$include = @\((.*?)\)", build, re.S).group(1)
    assert '"memory"' not in include and '"memory/' not in include


def test_memory_symlink_tests_skip_when_windows_denies_symlink_privilege():
    for rel in ("memory/test_memory_safety.py", "memory/test_v2_python.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "winerror" in text and "1314" in text, f"{rel} 遇到 WinError 1314 要跳过，不是失败"


def test_lock_pins_ziglang_that_build_ps1_installs_separately():
    build = read_ps1(BUILD)
    match = re.search(r"pip install[^\r\n]*pillow ziglang==([\w.]+)[^\r\n]*-c \$lock", build)
    assert match, "build.ps1 里找不到单独装的 pillow / ziglang 那一步"
    ziglang = match.group(1)
    lock = dict(line.split("==") for line in lock_entries())
    assert lock.get("ziglang") == ziglang, f"锁文件里的 ziglang 要和 build.ps1 钉的 {ziglang} 一致"
    assert "pillow" in lock, "build.ps1 单独装的 pillow 也要在锁文件里"
    # 重新生成锁文件时也要带上 ziglang，不然一跑 lock_deps.sh 就丢了
    script = LOCK_SCRIPT.read_text(encoding="utf-8")
    assert f"ziglang=={ziglang}" in script
    # ci.ps1 装测试组件时同样按锁文件钉版本
    assert "-c requirements-lock-windows.txt" in read_ps1(CI)


def test_lock_entries_are_exact_single_pins_and_sorted():
    lines = lock_entries()
    assert len(lines) >= 90
    for line in lines:
        assert re.fullmatch(r"[A-Za-z0-9_.+-]+==[A-Za-z0-9_.!+-]+", line), f"锁文件里有不是单个版本钉死的行：{line!r}"
    names = [re.sub(r"[-_.]+", "-", line.split("==")[0].lower()) for line in lines]
    assert names == sorted(names), "锁文件按组件名排序"
    assert len(names) == len(set(names)), "锁文件里同一个组件只能钉一次"
    assert names.count("ziglang") == 1

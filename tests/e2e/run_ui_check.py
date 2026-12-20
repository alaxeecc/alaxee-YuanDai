"""网页界面自检：像用户一样把每个页面、每个主要按钮走一遍，检查屏幕上实际看到的东西。

用法（开发者，每次推送前运行）：
    cd tests/e2e && npm install          # 第一次：安装无头浏览器
    python tests/e2e/run_ui_check.py      # 在项目根目录运行

做法：把程序复制到临时目录（不碰你的 data/ 和 .env），用假模型服务和测试用 MCP 服务，
通过 launch.py 真实启动远黛，再用无头浏览器按 ui_check.mjs 里的步骤操作。
截图保存在临时目录的 shots/ 下，路径会打印出来。
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def find_browser() -> str | None:
    """自检用的浏览器：优先 CHROME_PATH；否则找本机 Edge/Chrome。
    @sparticuz/chromium 解出来的是 Linux ELF，Windows 上不能用（2026-12-03 实测）。
    """
    if os.environ.get("CHROME_PATH"):
        return os.environ["CHROME_PATH"]
    if os.name == "nt":
        bases = [os.environ.get("ProgramFiles(x86)"), os.environ.get("PROGRAMFILES"), os.environ.get("LOCALAPPDATA")]
        rels = [("Microsoft", "Edge", "Application", "msedge.exe"), ("Google", "Chrome", "Application", "chrome.exe")]
        for rel in rels:
            for base in bases:
                if base:
                    p = os.path.join(base, *rel)
                    if os.path.isfile(p):
                        return p
    return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_http(url: str, seconds: float = 60) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:  # noqa: BLE001
            time.sleep(0.2)
    return False


def make_voice_wav(tmp: Path) -> Path | None:
    """浏览器假麦克风用的录音：1 秒安静 + 一句真人说的英文 “ready” + 3 秒安静（浏览器会循环播放）。

    用 Pipecat 自带的一小段真人录音，这样说话检测、说完判断都是真的在跑；没装语音组件就跳过语音检查。
    """
    import wave

    found = next(iter(sorted((ROOT / ".venv").glob("**/nova_sonic/ready.wav"))), None)
    if found is None:
        return None
    with wave.open(str(found)) as w:
        rate, speech = w.getframerate(), w.readframes(w.getnframes())
    out = tmp / "voice.wav"
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(rate * 2) + speech + bytes(rate * 2 * 3))
    return out


def start_pi_shim():
    """memory/supabase/shim.mjs：返回 (进程, '{"port":…,"key":…}')；没装依赖或以 root 运行（PostgreSQL 不允许）时返回 None。"""
    shim_dir = ROOT / "memory" / "supabase"
    if not (shim_dir / "node_modules" / "pg").exists() or (hasattr(os, "geteuid") and os.geteuid() == 0):
        print("（没装 memory/supabase 的依赖，云端记忆只检查界面；装法：cd memory/supabase && npm ci --ignore-scripts）")
        return None
    p = subprocess.Popen(["node", "shim.mjs"], cwd=shim_dir, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                         env={k: v for k, v in os.environ.items() if not k.startswith("PG")}, creationflags=NO_WINDOW, encoding="utf-8")
    line = p.stdout.readline().strip()
    return (p, line) if line.startswith("{") else None


def link_venv(app: Path) -> None:
    if os.name == "nt":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(app / ".venv"), str(ROOT / ".venv")],
                       check=True, capture_output=True, creationflags=NO_WINDOW)
    else:
        (app / ".venv").symlink_to(ROOT / ".venv", target_is_directory=True)


def app_environment(app: Path, *ports: int) -> dict[str, str]:
    # 仅给临时副本及其 Python 子进程装守卫。否则“免费备用”会发现本机正在用的网关并试问真实模型。
    env = {k: v for k, v in os.environ.items() if not k.startswith("YUANDAI_") and not k.endswith("_API_KEY")}
    env.update(YUANDAI_HOME=str(app), YUANDAI_BACKUP_DIR=str(app.parent / "backup"),
               PYTHONPATH=str(app), PIP_NO_INDEX="1", UI_TEST_PORTS=",".join(map(str, ports)))
    shutil.copy2(HERE / "fixture_network.py", app / "sitecustomize.py")
    if env.get("YD_TEST_OFFLINE_VOICE") == "1":
        shutil.copy2(HERE.parent / "fixture_voice.py", app / "fixture_voice.py")
    return env


def main() -> int:
    venv_py = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not venv_py.exists():
        print("请先双击启动一次远黛（或运行 python launch.py），建好 .venv 再自检。")
        return 2
    if not (HERE / "node_modules").exists():
        print("请先在 tests/e2e 目录运行 npm install")
        return 2

    tmp = Path(tempfile.mkdtemp(prefix="yuandai-ui-"))
    app = tmp / "app"
    app.mkdir()
    for name in ("yuandai", "skills", "evals", "world"):
        shutil.copytree(ROOT / name, app / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("launch.py", "config.yaml", "requirements.txt", "requirements-voice.txt"):
        shutil.copy2(ROOT / name, app / name)
    (app / "hello.txt").write_text("远黛你好", encoding="utf-8")
    # 一个带评估用例的 Skill：界面自检点“一键评估”（假模型：用了它的回答里有“演示做法”）
    demo = app / "data" / "skills" / "ui-demo"
    (demo / "evals").mkdir(parents=True)
    (demo / "SKILL.md").write_text("---\nname: ui-demo\ndescription: 界面自检用的演示技能\nmetadata:\n  version: '1'\n"
                                   "---\n\n# 演示做法\n先打招呼，再回答。\n\n## 验收标准\n- 先打招呼\n", encoding="utf-8")
    (demo / "evals" / "evals.json").write_text(json.dumps({"skill_name": "ui-demo", "evals": [
        {"id": 1, "prompt": "评估演示：问个好", "expected_output": "用演示做法回答",
         "assertions": ["回答里用了演示做法"]}]}, ensure_ascii=False), encoding="utf-8")
    # 她自己修好、等他同意的一处改动（self_repair.py）：界面自检看得到原因、改动，点“不要”能扔掉。
    # 这份程序是复制出来的、不是 git 仓库，页面上还会说“现在修不了”——怎么点都动不到真的程序。
    fix = app / "data" / "self_repair"
    (fix / "fix001").mkdir(parents=True)
    (fix / "fix001" / "fix.patch").write_text(
        "diff --git a/calc.py b/calc.py\n--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n def add(a, b):\n-    return a - b\n"
        "+    return a + b\n", encoding="utf-8")
    (fix / "items.json").write_text(json.dumps([{
        "id": "fix001", "t": time.time() - 600, "updated": time.time() - 60, "problem": "界面自检：加法写成了减法",
        "evidence": "", "source": "self", "key": "", "status": "proposed", "attempts": 1, "files": ["calc.py", "tests/test_calc.py"],
        "lines": 6, "answer": "原因：加法写成了减法\n改了什么：改回加法\n怎么验证的：加了测试",
        "tests": "全部测试：2 passed in 0.01s"}], ensure_ascii=False), encoding="utf-8")
    link_venv(app)

    model_port, ui_port = free_port(), free_port()
    # 备份放临时目录：不然 keepsafe 会把这台电脑上别的远黛的备份（设置、代理……）“找回”到这份全新的程序里，
    # 后面一串检查跟着失败（2026-12-04 发现：保存设置后模型没换上、对话没有回答，都是这个原因）
    # Windows 的远黛默认把数据放在 %LOCALAPPDATA%\YuanDai\data，界面自检必须把自己关在临时 app 目录里，
    # 不然读到的是开发者真数据（507 条记忆、真 MCP），几十步都跟着错（2026-12-03 实测）
    oauth_port = free_port()
    env = app_environment(app, model_port, ui_port, oauth_port)
    env["YUANDAI_LOCAL_QUIET"] = "10"   # 假模型在本机：别让她等 3 分钟才去想自己的事（“她的房间”那步只等 60 秒）
    procs = []
    try:
        # 测试用的 MCP / 假模型也是远黛的依赖：用同一个 .venv，别依赖开发者全局 Python
        py = str(venv_py)
        procs.append(subprocess.Popen([py, str(ROOT / "tests" / "fixtures" / "mcp_oauth_server.py"), str(oauth_port), "--ui-demo"],
                                      creationflags=NO_WINDOW))
        procs.append(subprocess.Popen([py, str(HERE / "fake_model.py"), str(model_port)],
                                      env={**os.environ, "OAUTH_MCP_URL": f"http://127.0.0.1:{oauth_port}/mcp"},
                                      creationflags=NO_WINDOW))
        log = open(tmp / "yuandai.log", "w", encoding="utf-8")
        procs.append(subprocess.Popen([py, "launch.py", "--no-browser", "--port", str(ui_port)],
                                      cwd=app, env=env, stdout=log, stderr=subprocess.STDOUT,
                                      start_new_session=os.name != "nt", creationflags=NO_WINDOW))
        if not wait_http(f"http://127.0.0.1:{ui_port}/api/ping") or not wait_http(
                f"http://127.0.0.1:{model_port}/v1/models"):
            print("远黛或假模型服务没有启动，日志：", tmp / "yuandai.log")
            return 1
        voice_wav = make_voice_wav(tmp)
        shim = start_pi_shim()     # 假 Supabase（真实的云端记忆 SQL）；没装依赖就只检查界面的前几步
        if shim:
            procs.append(shim[0])
        node_env = {**os.environ,
                    "CHROME_PATH": find_browser() or "",
                    "VOICE_WAV": str(voice_wav or ""),
                    "BASE": f"http://127.0.0.1:{ui_port}",
                    "MODEL_BASE": f"http://127.0.0.1:{model_port}/v1",
                    "APP_DIR": str(app),
                    "PY": str(venv_py),
                    "DEMO_MCP": str(ROOT / "tests" / "fixtures" / "mcp_demo_server.py"),
                    "SHOTS": str(tmp / "shots"),
                    "OAUTH_MCP_URL": f"http://127.0.0.1:{oauth_port}/mcp",
                    "PI_SHIM": shim[1] if shim else ""}
        code = subprocess.call(["node", str(HERE / "ui_check.mjs")], env=node_env, cwd=HERE, stdout=sys.stdout, stderr=sys.stderr, creationflags=NO_WINDOW)
        print(f"截图：{tmp / 'shots'}    远黛日志：{tmp / 'yuandai.log'}")
        return code
    finally:
        for p in procs:
            if p.stdin:                       # 假 Supabase：关掉 stdin 它就退出并删掉临时数据库
                p.stdin.close()
                continue
            if os.name != "nt":
                try:
                    os.killpg(p.pid, 15)      # launch.py 和它启动的远黛一起结束
                except (ProcessLookupError, PermissionError):
                    p.terminate()
            else:
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                               creationflags=NO_WINDOW)
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    sys.exit(main())

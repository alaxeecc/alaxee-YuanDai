"""界面体检：每个页面 × 三种窗口宽度，自动查“看起来、用起来精不精致”的毛病，写报告和截图。

用法（开发者，改了界面以后运行；第一次先在 tests/e2e 里 npm install）：
    python tests/e2e/run_ui_audit.py            # 报告在打印出来的目录里的 report.md

和 run_ui_check.py 一样：程序复制到临时目录，用假模型服务，通过 launch.py 真实启动，不碰你的 data/ 和 .env。
有“错”时退出码是 1；“提醒”要人看一眼截图再决定。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_ui_check import ROOT, NO_WINDOW, find_browser, free_port, link_venv, wait_http  # noqa: E402


def main() -> int:
    venv_py = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not venv_py.exists() or not (HERE / "node_modules").exists():
        print("先建好 .venv（双击启动一次远黛）并在 tests/e2e 里 npm install")
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="yuandai-audit-"))
    app = tmp / "app"
    app.mkdir()
    for name in ("yuandai", "skills", "evals", "world"):
        shutil.copytree(ROOT / name, app / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("launch.py", "config.yaml", "requirements.txt", "requirements-voice.txt"):
        shutil.copy2(ROOT / name, app / name)
    (app / "design" / "home").mkdir(parents=True)
    shutil.copy2(ROOT / "design" / "home" / "floorplan.yaml", app / "design" / "home" / "floorplan.yaml")
    (app / "hello.txt").write_text("远黛你好", encoding="utf-8")
    link_venv(app)
    model_port, ui_port = free_port(), free_port()
    env = {k: v for k, v in os.environ.items() if not k.startswith("YUANDAI_")}
    env["YUANDAI_HOME"] = str(app)
    env["YUANDAI_BACKUP_DIR"] = str(tmp / "backup")    # 不从这台电脑别的远黛的备份里“找回”设置（见 run_ui_check.py）
    procs = []
    try:
        procs.append(subprocess.Popen([sys.executable, str(HERE / "fake_model.py"), str(model_port)], creationflags=NO_WINDOW))
        log = open(tmp / "yuandai.log", "w", encoding="utf-8")
        procs.append(subprocess.Popen([sys.executable, "launch.py", "--no-browser", "--port", str(ui_port)], cwd=app,
                                      env=env, creationflags=NO_WINDOW, stdout=log, stderr=subprocess.STDOUT, start_new_session=os.name != "nt"))
        if not wait_http(f"http://127.0.0.1:{ui_port}/api/ping") or not wait_http(f"http://127.0.0.1:{model_port}/v1/models"):
            print("远黛或假模型服务没有启动，日志：", tmp / "yuandai.log")
            return 1
        out = tmp / "audit"
        result = subprocess.run(["node", str(HERE / "ui_audit.mjs")], cwd=HERE, capture_output=True, creationflags=NO_WINDOW, env={
            **os.environ, "BASE": f"http://127.0.0.1:{ui_port}", "MODEL_BASE": f"http://127.0.0.1:{model_port}/v1",
            "CHROME_PATH": find_browser() or "", "OUT": str(out)})
        print(f"截图和报告：{out}")
        print((result.stdout + result.stderr).decode('utf8', 'replace'))
        return result.returncode
    finally:
        for p in procs:
            if os.name != "nt":
                try:
                    os.killpg(p.pid, 15)
                except (ProcessLookupError, PermissionError):
                    p.terminate()
            else:
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    sys.exit(main())

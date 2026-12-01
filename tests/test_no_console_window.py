"""Windows 上桌面版（远黛.pyw）没有黑窗口：程序里每个子进程都要带 CREATE_NO_WINDOW，不然一调用就弹一个黑框。

12-02：#137 加的“查新版”调 git 没带，打开网页时弹了几百个黑框（黑框抢走焦点、关掉后焦点回来又查一次）。
这里扫一遍 yuandai/ 的代码，新加的子进程调用忘了带也会挂。"""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "yuandai"
CALLS = ("run", "Popen", "check_output", "call", "check_call")


def test_every_subprocess_call_hides_its_window():
    missing = []
    for f in sorted(ROOT.rglob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in CALLS
                    and isinstance(n.func.value, ast.Name) and n.func.value.id == "subprocess"):
                kws = {k.arg for k in n.keywords}
                if "creationflags" not in kws and None not in kws:        # None：**kw（jobs / run_command 自己拼好了）
                    missing.append(f"{f.relative_to(ROOT.parent)}:{n.lineno}")
    assert not missing, "这些子进程在 Windows 上会弹黑框，加上 creationflags=getattr(subprocess, \"CREATE_NO_WINDOW\", 0)：\n" + "\n".join(missing)
    src = (ROOT / "webui" / "app.js").read_text(encoding="utf-8")
    assert 'addEventListener("focus", () => checkUpdates' not in src     # 拿到焦点就调 git 的循环别再回来


def test_update_status_is_reused_for_a_minute(tmp_path):
    """网页轮询 /api/updates：一分钟内直接用上次的结果，不每次都跑一串 git。"""
    from yuandai.updates import Updates
    now = [1000.0]
    up = Updates(tmp_path, clock=lambda: now[0])
    up.last, up._last_at = {"ok": True, "behind": 3}, now[0]
    up.unavailable = lambda: (_ for _ in ()).throw(AssertionError("不该再调 git"))
    assert up.status(max_age=60)["behind"] == 3
    now[0] += 61
    up.unavailable = lambda: "不是 git 仓库"
    assert up.status(max_age=60) == {"ok": False, "why": "不是 git 仓库"}

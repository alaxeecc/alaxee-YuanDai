"""场景考试第二批 · 浏览器真用（12-09，CAPABILITY_TOP 缺口「电脑操作 / 浏览器真用」◐ 的评测量部分）。

缺口行写的是“靠场景考试第二批评测驱动”：先把**能客观打分的电脑操作考试**做出来，
分数暴露哪里不熟练，再按数据补能力（不凭感觉改提示词）。

- 考场 = 仓库里的离线小站 `evals/site/`（内容写死、不外联，分数不受当天网上内容影响）。
- 题目 = `evals/browser_tasks.yaml`（只用程序能判定的检查：回执码、页面上的数字、点没点过）。
- 真链路 = 和她平时一模一样的 Playwright MCP（ext_catalog 的 browser 服务）：
  browser__ 工具、快照、点击、填表全走真实那条路——考的就是真操作，不是模拟。
- 没装 Node / 服务起不来：整场不开跑，报告里写清原因（不硬跑十道全错的）。

跑法：评估页「浏览器真用」按钮，或 `python -m yuandai.browser_exam`。
边界（v1）：只考浏览器；桌面（windows-mcp 会动他的鼠标键盘，不能进标准考试）以后另说。
"""
from __future__ import annotations

import json
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parent.parent / "evals" / "site"
BROWSER_SUITE = Path(__file__).resolve().parent.parent / "evals" / "browser_tasks.yaml"


class _QuietHandler(SimpleHTTPRequestHandler):
    """别把每个请求都打到测试输出 / 日志里。"""

    def log_message(self, *args) -> None:  # noqa: D102 — http.server 的回调
        pass


@contextmanager
def serve_site():
    """起本地考场（127.0.0.1 随机端口），产出 {site} 基址；用完自动关。"""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(_QuietHandler, directory=str(SITE_DIR)))
    threading.Thread(target=httpd.serve_forever, daemon=True, name="browser-exam-site").start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}"
    finally:
        httpd.shutdown()
        httpd.server_close()


def load_browser_suite(path: Path | None = None) -> dict:
    """读题（沿用 evals 的 lint：重复 id、不认识的检查、写坏的正则都会报出来）。"""
    from . import evals
    return evals.load_suite(path or BROWSER_SUITE)


def with_site(suite: dict, site: str) -> dict:
    """题目里的 {site} 换成这次的考场地址。"""
    tasks = [{**t, "prompt": str(t.get("prompt") or "").replace("{site}", site)} for t in suite["tasks"]]
    return {**suite, "tasks": tasks}


def mcp_for_eval(data_dir: Path, work_root: Path):
    """评估用的浏览器服务：和她平时同一个 spec（npx @playwright/mcp --headless msedge），
    写进这次临时的 data/mcp.json，只连浏览器这一个服务。
    没装 Node 时 ext_catalog.mcp_spec 就会报清楚（“还没有 Node.js…”）。"""
    from . import ext_catalog
    from .extensions import McpOnly
    from .mcp_client import McpManager

    item = ext_catalog.get("browser")
    spec = ext_catalog.mcp_spec(item)
    cfg_path = data_dir / "mcp.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps({"mcpServers": {item["server"]: spec}}, ensure_ascii=False, indent=2),
                        encoding="utf-8")
    mcp = McpManager(config_path=cfg_path, log_dir=data_dir / "logs", work_root=work_root)
    return McpOnly(mcp, work_root=work_root)


def preflight() -> str:
    """真连一次浏览器服务：起不来（没 Node / 首次下载失败 / 没有 navigate 工具）返回原因，能用返回空串。"""
    tmp = Path(tempfile.mkdtemp(prefix="yuandai-browser-preflight-"))
    ext = None
    try:
        ext = mcp_for_eval(tmp, tmp)
        ext.start(wait=True)
        names = [t.name for t in ext.mcp.tools()]
        if not any(n.endswith("browser_navigate") for n in names):
            status = json.dumps(ext.mcp.status(), ensure_ascii=False)[:400]
            return "浏览器服务连上了但没有 browser_navigate：" + status
        return ""
    except Exception as e:  # noqa: BLE001 — 开不了考场就把原因交出去
        return str(e)
    finally:
        if ext is not None:
            try:
                ext.close()
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(tmp, ignore_errors=True)


def run_browser_suite(settings, suite: dict | None = None, llm_factory=None, on_progress=None,
                      should_stop=None, check_first: bool = True, guidance=None, planning: bool = True,
                      self_check: bool = True, lessons=None, skill_dirs=None,
                      ids: list[str] | None = None) -> dict:
    """跑整场浏览器真用考试：先探考场（开不了就整场不跑、写明原因），再起小站、替 {site}、真跑。
    签名和 evals.run_suite 对齐（server 的评估口子按同一套 kwargs 分发）；
    lessons / skill_dirs 不接：浏览器题不带她的做事方法和技能，考的就是操作本身。
    suite：已经读出来的题（{site} 还没替换）；不给就自己读。ids：只跑指定几道（命令行用）。"""
    from . import evals

    raw = suite or load_browser_suite()
    problem = preflight()
    if problem:
        now = time.time()
        return {"id": time.strftime("e%Y%m%d-%H%M%S"), "started": now, "finished": now,
                "suite": "browser", "suite_version": raw.get("version", 0),
                "model": settings.model, "runtime": evals.runtime_fingerprint(guidance, planning=bool(planning)),
                "planning": bool(planning), "self_check": bool(self_check), "guidance": list(guidance or []),
                "results": [], "stopped": False, "complete": False,
                "aborted": "浏览器考场没开起来：" + problem,
                "summary": evals.summarize_results([])}
    with serve_site() as site:
        tasks = with_site(raw, site)["tasks"]
        if ids:
            tasks = [t for t in tasks if t["id"] in ids]
        report = evals.run_suite(settings, {**raw, "tasks": tasks}, llm_factory=llm_factory,
                                 on_progress=on_progress, should_stop=should_stop, check_first=check_first,
                                 guidance=guidance, planning=planning, self_check=self_check)
    report["suite"] = "browser"
    return report


def main(argv: list[str] | None = None) -> int:
    """命令行跑一场：python -m yuandai.browser_exam [题 id …]"""
    from .config import load_settings
    from . import evals

    settings = load_settings()
    ids = list(argv or ())

    def progress(p: dict) -> None:
        print(f"[{p['index'] + 1}/{p['total']}] {p['current']} …", flush=True)

    print(f"浏览器真用（场景考试第二批）：模型 {settings.model}")
    report = run_browser_suite(settings, on_progress=progress, check_first=True, ids=ids or None)
    if report.get("aborted"):
        print(report["aborted"])
    for r in report["results"]:
        bad = "；".join(f"{c['check']}：{c['detail']}" for c in r["checks"] if not c["ok"])
        print(f"  {'✓' if r['passed'] else '✗'} {r['title']}" + (f"（{bad}）" if bad else ""))
    s = report.get("summary") or {}
    path = evals.save_report(report, settings.data_dir)
    print(f"\n通过 {s.get('passed', 0)}/{s.get('total', 0)}，报告：{path}")
    return 0 if not report.get("aborted") and s.get("passed") == s.get("total") else 1


if __name__ == "__main__":
    raise SystemExit(main())

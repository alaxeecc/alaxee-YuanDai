"""“给她加本事”：精选的 Skills 和 MCP 服务，一键加上、一键拿掉。

Skills 和 MCP 本身很强，但要自己去 GitHub 找、复制一段 JSON、装 Node.js……对不写代码的人太难。
这里列出几项确实能让远黛更能干、来源可靠、在 Windows 上能用的：

- Skill：从 GitHub 下载（anthropics/skills，Apache-2.0），和手动粘贴地址安装走同一条路（skills_install）。
- MCP：把一段配置合并进 data/mcp.json（不动你自己加的其他服务），然后重新连接，连上了才算加好；
  连不上会显示原因，拿掉就是把这一段删掉。
- 需要的运行环境（Node.js 的 npx、uv 的 uvx）可以一键装进远黛自己的 Python 环境（pip install nodejs-wheel / uv），
  不改系统、不需要管理员权限；电脑上本来就装了的直接用。
- 平台账号（GitHub……）：用平台官方的远程 MCP 服务，不用装任何东西；他在卡片上粘贴一个 Token（secret），
  先拿平台的接口核对一下（Token 对不对、是哪个账号），存进 .env，mcp.json 里只写 ${变量名}。拿掉时 Token 一起删。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import httpx

from .mcp_client import validate_config_text

SKILLS_REPO = "https://github.com/anthropics/skills/tree/main/skills/"

CATALOG: list[dict] = [
    # ---------- Skills：教她怎么把一类事做好 ----------
    {"id": "pdf", "type": "skill", "skill": "pdf", "url": SKILLS_REPO + "pdf", "name": "PDF 文件",
     "gives": "读 PDF 里的文字和表格、合并拆分、填 PDF 表单、做新的 PDF。",
     "try": "把桌面上那份 PDF 里的表格整理成 Excel", "needs_shell": True},
    {"id": "docx", "type": "skill", "skill": "docx", "url": SKILLS_REPO + "docx", "name": "Word 文档",
     "gives": "写报告、简历、合同这样的 Word 文档；改别人的稿子时保留原来的格式和批注。",
     "try": "照这几点帮我写一份 Word 版的周报", "needs_shell": True},
    {"id": "xlsx", "type": "skill", "skill": "xlsx", "url": SKILLS_REPO + "xlsx", "name": "Excel 表格",
     "gives": "整理数据、写公式、做图表，读懂你给她的表格。",
     "try": "把这个月的花费整理成表格，按类别汇总", "needs_shell": True},
    {"id": "pptx", "type": "skill", "skill": "pptx", "url": SKILLS_REPO + "pptx", "name": "PPT 演示",
     "gives": "按你的大纲做一份 PPT，或者修改已有的 PPT。",
     "try": "把这份总结做成 8 页左右的 PPT", "needs_shell": True},
    # ---------- MCP：让她能用别的软件 ----------
    {"id": "browser", "type": "mcp", "server": "browser", "runtime": "node", "name": "自己用浏览器",
     "spec": {"command": "npx", "args": ["-y", "@playwright/mcp@latest", "--browser", "msedge"]},
     "gives": "她能自己打开 Edge 浏览网页、点按钮、填表、截图。网上搜不到、要点好几下才能看到的内容也能查。",
     "try": "打开仁川机场官网，看看明天上午去东京的航班", "source": "微软 Playwright 官方（@playwright/mcp）"},
    {"id": "docs", "type": "mcp", "server": "context7", "runtime": "node", "name": "查最新的编程文档",
     "spec": {"command": "npx", "args": ["-y", "@upstash/context7-mcp"]},
     "gives": "写代码时先查各个库最新版本的官方用法，少用过时的写法、少编不存在的函数。",
     "try": "用最新版的 FastAPI 写一个上传文件的接口", "source": "Upstash Context7（@upstash/context7-mcp）"},
    # ---------- 平台账号：她能直接在网站上替你办事 ----------
    {"id": "github", "type": "mcp", "server": "github", "runtime": "", "name": "GitHub",
     # GitHub 官方的远程 MCP 服务（github/github-mcp-server），用个人 Token 登录；X-MCP-Toolsets 选要哪些功能
     "spec": {"url": "https://api.githubcopilot.com/mcp/",
              "headers": {"Authorization": "Bearer ${GITHUB_PERSONAL_ACCESS_TOKEN}",
                          "X-MCP-Toolsets": "default,actions,notifications,gists,labels"}},
     "gives": "她能直接用你的 GitHub 账号做事：看和建仓库、读改代码文件、提 issue、开和合并 PR、看 Actions 跑没跑过、看通知。",
     "try": "看看我 GitHub 上最近哪个仓库有新的 issue，帮我回一下",
     "warn": "她会用你的账号真的去改、去发（建仓库、提交、合并 PR）。不放心的话，Token 只勾需要的权限，或者让她做之前先问你。",
     "source": "GitHub 官方（github/github-mcp-server，远程服务，不用装东西）",
     "secret": {"env": "GITHUB_PERSONAL_ACCESS_TOKEN", "label": "GitHub Token",
                "url": "https://github.com/settings/tokens/new?description=YuanDai&scopes=repo,workflow,read:org,notifications,gist,read:user",
                "steps": "点右边的链接，用你的 GitHub 账号登录 → 权限已经勾好了，“Expiration”可以选久一点（比如 90 天或 No expiration）"
                         " → 拉到最下面点绿色的“Generate token” → 把 ghp_ 开头的那串复制下来粘贴到这里。",
                "check": "https://api.github.com/user", "account": "login"}},
    {"id": "windows", "type": "mcp", "server": "windows", "runtime": "uv", "name": "操作 Windows 软件",
     # 0.9 起必须写 serve 子命令（只写 windows-mcp 会打印用法就退出 → “Connection closed”）；固定版本，免得它再改命令行把她弄坏。
     # 它要 Python 3.14：写明 --python 3.14，电脑上 PATH 里先找到的是别的版本时 uv 也会用 3.14（没有就自己下一个）。
     # 关掉它自带的匿名统计（posthog），启动时不用连外网。
     "spec": {"command": "uvx", "args": ["--python", "3.14", "windows-mcp@0.9.0", "serve"], "env": {"ANONYMIZED_TELEMETRY": "false"}},
     "old_args": [["windows-mcp"]], "advanced": True,
     "gives": "她能看到你屏幕上的窗口，打开软件、点按钮、打字、切换窗口。",
     "warn": "会真的移动你的鼠标、敲你的键盘：她在用的时候你别同时操作电脑；不需要时拿掉。",
     "try": "打开记事本，把今天的待办写进去", "source": "CursorTouch Windows-MCP（windows-mcp）"},
]

RUNTIMES = {
    "node": {"exe": "npx", "pip": "nodejs-wheel", "name": "Node.js（npx）"},
    "uv": {"exe": "uvx", "pip": "uv", "name": "uv（uvx）"},
}


def _scripts_dir() -> Path:
    return Path(sys.executable).parent


def find_runtime(kind: str) -> str:
    """找运行环境：先找远黛自己 Python 环境里的（一键装的就在这里），再找电脑上装过的。找不到返回空。"""
    exe = RUNTIMES[kind]["exe"]
    for name in ((exe + ".exe", exe + ".cmd", exe) if os.name == "nt" else (exe,)):
        p = _scripts_dir() / name
        if p.is_file():
            return str(p)
    return shutil.which(exe) or ""


def install_runtime(kind: str, timeout: int = 900) -> tuple[bool, str]:
    """把运行环境装进远黛自己的 Python 环境（pip），不用管理员权限。"""
    if kind not in RUNTIMES:
        return False, f"不认识的运行环境：{kind}"
    if find_runtime(kind):
        return True, f"{RUNTIMES[kind]['name']}已经可以用了"
    cmd = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", RUNTIMES[kind]["pip"]]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,  # noqa: S603
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return False, "下载太久没完成（网络慢？），可以再点一次"
    except OSError as e:
        return False, f"没能运行 pip：{e}"
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-3:]
        return False, "安装没成功：" + " / ".join(tail)[:300]
    if not find_runtime(kind):
        return False, f"装完了但没找到 {RUNTIMES[kind]['exe']}，请把 data/logs 里的日志发给开发者"
    return True, f"{RUNTIMES[kind]['name']}装好了"


def get(item_id: str) -> dict | None:
    return next((x for x in CATALOG if x["id"] == item_id), None)


# ---------- mcp.json 的读写：只动自己这一段 ----------

def _read_json(path: Path) -> dict:
    text = path.read_text(encoding="utf-8-sig").strip() if path.exists() else ""
    if not text:
        return {"mcpServers": {}}
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("mcp.json 不是一个 JSON 对象，先在下面的框里改好")
    if not isinstance(data.get("mcpServers"), dict):
        data["mcpServers"] = {}
    return data


def _write_json(path: Path, data: dict) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2)
    validate_config_text(text)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text + "\n", encoding="utf-8")
    tmp.replace(path)


def mcp_spec(item: dict) -> dict:
    """要写进 mcp.json 的那一段：命令换成找到的完整路径（装在远黛环境里的不在系统 PATH 上）。远程服务原样写。"""
    spec = json.loads(json.dumps(item["spec"]))
    if not item.get("runtime"):
        return spec
    found = find_runtime(item["runtime"])
    if not found:
        raise ValueError(f"还没有{RUNTIMES[item['runtime']]['name']}，先点“准备运行环境”")
    spec["command"] = found
    return spec


def add_mcp(config_path: Path, item: dict) -> None:
    data = _read_json(config_path)
    current = data["mcpServers"].get(item["server"])
    if current is not None and not _is_ours(current, item):
        raise ValueError(f"mcp.json 里已经有一个叫“{item['server']}”的服务（是你自己加的），没有覆盖它")
    data["mcpServers"][item["server"]] = mcp_spec(item)
    _write_json(config_path, data)


def remove_mcp(config_path: Path, item: dict) -> bool:
    data = _read_json(config_path)
    current = data["mcpServers"].get(item["server"])
    if current is None:
        return False
    if not _is_ours(current, item):
        raise ValueError(f"“{item['server']}”是你自己加的配置，请在下面的框里改")
    del data["mcpServers"][item["server"]]
    _write_json(config_path, data)
    return True


def _is_ours(spec: dict, item: dict) -> bool:
    """mcp.json 里同名的这段是不是这里加的（参数一样或是以前版本加的，命令是同一个程序）。"""
    if not isinstance(spec, dict):
        return False
    if spec.get("url") or item["spec"].get("url"):          # 远程服务：地址一样就是这里加的
        return str(spec.get("url") or "").rstrip("/") == str(item["spec"].get("url") or "").rstrip("/")
    cmd = str(spec.get("command") or "").replace("\\", "/").rsplit("/", 1)[-1].lower()   # Windows 路径在哪都拆得开
    args = list(spec.get("args") or [])
    return cmd.split(".")[0] == item["spec"]["command"] and (args == item["spec"]["args"] or args in item.get("old_args", []))


def upgrade_config(config_path: Path) -> list[str]:
    """以前版本加进 mcp.json、现在已经不能用的写法换成新的（命令路径、disabled 等保留），返回改了哪些服务。
    例如 windows-mcp 0.9 以后要写 serve 子命令，老配置一启动就退出。别的服务、用户自己写的都不动。"""
    try:
        data = _read_json(config_path)
    except (ValueError, OSError):
        return []
    changed = []
    for item in CATALOG:
        if item["type"] != "mcp" or not item.get("runtime"):
            continue
        spec = data["mcpServers"].get(item["server"])
        if not isinstance(spec, dict) or not _is_ours(spec, item) or list(spec.get("args") or []) == item["spec"]["args"]:
            continue
        spec["args"] = list(item["spec"]["args"])
        for k, v in (item["spec"].get("env") or {}).items():
            spec.setdefault("env", {}).setdefault(k, v)
        changed.append(item["server"])
    if changed:
        _write_json(config_path, data)
    return changed


# ---------- 平台账号的 Token ----------

def check_secret(item: dict, token: str, transport: httpx.BaseTransport | None = None, proxy: str | None = None) -> str:
    """拿平台自己的接口核对 Token：对的话返回账号名，不对抛 ValueError（话是给他看的）。"""
    sec = item["secret"]
    token = token.strip()
    if not token:
        raise ValueError(f"先粘贴{sec['label']}")
    if any(c.isspace() for c in token) or len(token) < 20:
        raise ValueError(f"这不像{sec['label']}（太短，或者中间有空格），再复制一次试试")
    try:
        with httpx.Client(transport=transport, proxy=None if transport else proxy, trust_env=False,
                          timeout=httpx.Timeout(15, connect=8)) as c:
            r = c.get(sec["check"], headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                                             "User-Agent": "yuandai"})
    except httpx.HTTPError as e:
        from .net import explain
        raise ValueError(f"没能核对{sec['label']}：{explain(e)}") from e
    if r.status_code in (401, 403):
        raise ValueError(f"{item['name']} 说这个 Token 不对或者已经过期（{r.status_code}）：重新生成一个再粘贴")
    if r.status_code >= 400:
        raise ValueError(f"没能核对{sec['label']}：{item['name']} 返回 {r.status_code}")
    try:
        return str(r.json().get(sec.get("account", "login")) or "")
    except ValueError:
        return ""


# ---------- 给界面看的状态 ----------

def overview(ext_status: dict, config_path: Path, allow_shell: bool, env: dict | None = None) -> dict:
    skills = {s["name"]: s for s in ext_status.get("skills", [])}
    servers = {s["name"]: s for s in ext_status.get("mcp", {}).get("servers", [])} \
        if isinstance(ext_status.get("mcp"), dict) else {}
    try:
        configured = _read_json(config_path)["mcpServers"]
    except (ValueError, OSError):
        configured = {}
    runtimes = {k: find_runtime(k) for k in RUNTIMES}
    items = []
    for x in CATALOG:
        it = {k: x[k] for k in ("id", "type", "name", "gives", "try") if k in x}
        it.update(advanced=bool(x.get("advanced")), warn=x.get("warn", ""), source=x.get("source", "anthropics/skills（Apache-2.0）"))
        if x["type"] == "skill":
            s = skills.get(x["skill"])
            it["added"] = s is not None
            it["state"] = ("off" if s.get("status") == "disabled" else "on") if s else "none"
            it["blocked"] = "" if allow_shell else "要先在“权限”里打开“允许执行系统命令”，她才能用这项本事"
        else:
            spec = configured.get(x["server"])
            it["added"] = spec is not None and _is_ours(spec, x)
            it["conflict"] = spec is not None and not it["added"]
            srv = servers.get(x["server"]) or {}
            it["state"] = srv.get("status", "none") if it["added"] else "none"
            it["error"] = srv.get("error", "") if it["added"] else ""
            it["tools"] = len(srv.get("tools") or []) if it["added"] else 0
            it["runtime"] = x["runtime"]
            it["blocked"] = "" if not x["runtime"] or runtimes[x["runtime"]] else f"需要{RUNTIMES[x['runtime']]['name']}"
            if x.get("secret"):
                sec = x["secret"]
                it["secret"] = {k: sec[k] for k in ("label", "url", "steps")}
                it["secret"]["saved"] = bool((env or {}).get(sec["env"]))
        items.append(it)
    return {"items": items, "runtimes": {k: {"path": v, "name": RUNTIMES[k]["name"]} for k, v in runtimes.items()},
            "allow_shell": allow_shell}

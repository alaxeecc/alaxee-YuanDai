"""她自己接平台（Notion、飞书、高德……任何有 MCP 服务的平台）。

做法（他选的“让她能接任何平台”）：
- 她自己去找这个平台官方的 MCP 服务（web_search / web_fetch 看它的说明），写好配置，用 connect_platform 提出来。
  需要 Token 的地方只写 ${变量名}，并说明这个 Token 去哪拿、怎么拿。
- 界面上弹出“她想接入 X”的卡片：会连哪个地址 / 运行什么程序、要哪些 Token（各有“去拿 ↗”链接和步骤）。
  他在卡片里贴 Token、点“同意并接入”才会真的写进 mcp.json；Token 存进 .env，不经过聊天，她看不到。
- 安全：她只能引用这次申请里新声明的变量（不能把已有的 Key 塞进别的网站的请求头里）；变量名不能占用已有的
  （不会覆盖他的模型 Key）；不能覆盖他自己加的、或“给她加本事”加的服务；要在本机运行程序的，要先打开“允许执行系统命令”。
- 只支持网页登录（OAuth）的远程服务：config 写 "auth": "oauth"，不用 Token；他同意后卡片上出现“去登录 X ↗”，
  在浏览器里授权，平台跳回远黛就连上了（mcp_client.py 的网页登录）。
- 他同意 / 拒绝之后，下一句话时告诉她结果（dynamic_context 里的一段）。她接的平台她自己可以断开（连同 Token 一起删）。
- 12-06 起开源的也能接，而且低风险的她自己装（self_install.py 先查来源、钉版本）：不要 Token、不碰钱 / 他的账号 /
  发消息 / 删文件 / 系统设置、来源也不可疑的，直接装上，告诉他，设置页能一键拿掉；其余照旧弹卡片等他确认，卡片上写明为什么要他看。

文件：data/platforms.json = {"asks": [申请], "owned": {服务名: {...}}}
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from . import config as cfg
from . import ext_catalog as ec
from . import self_install as si
from .mcp_client import parse_config

NAME_OK = re.compile(r"^[a-z][a-z0-9_-]{1,30}$")
ENV_OK = re.compile(r"^[A-Z][A-Z0-9_]{2,63}$")
VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
TOKEN_PREFIX = re.compile(r"^(ghp_|gho_|github_pat_|sk-|sk_|xox[bpa]-|ntn_|secret_|AKIA|eyJ)")
KEEP_DONE = 20                 # 处理过的申请留几条（给界面和她看结果）


def _vars_in(value: Any) -> set[str]:
    if isinstance(value, str):
        return set(VAR.findall(value))
    if isinstance(value, list):
        return set().union(*(_vars_in(v) for v in value)) if value else set()
    if isinstance(value, dict):
        return set().union(*(_vars_in(v) for v in value.values())) if value else set()
    return set()


def looks_secret(text: str) -> bool:
    """像不像 Token 本身（不是 ${变量}）：常见前缀，或者一长串字母数字混在一起。"""
    t = str(text).strip().removeprefix("Bearer ").strip()
    if VAR.search(t):
        return False
    if TOKEN_PREFIX.match(t):
        return True
    return len(t) >= 24 and re.fullmatch(r"[A-Za-z0-9_\-]+", t) is not None \
        and re.search(r"[A-Za-z]", t) is not None and re.search(r"[0-9]", t) is not None


def _literal_secret(spec: dict) -> str:
    """配置里直接写了 Token 的地方（返回位置，给她的错误信息用）；没有就是空。"""
    from urllib.parse import parse_qsl, urlsplit
    for key in ("headers", "env"):
        for k, v in (spec.get(key) or {}).items():
            if isinstance(v, str) and looks_secret(v):
                return f"{key} 里的 {k}"
    for k, v in parse_qsl(urlsplit(str(spec.get("url") or "")).query):
        if looks_secret(v):
            return f"url 里的 {k}="
    for v in spec.get("args") or []:
        if isinstance(v, str) and looks_secret(v):
            return f"args 里的 {v[:6]}…"
    return ""


def _https(url: str) -> bool:
    return isinstance(url, str) and url.startswith(("https://", "http://"))


class Platforms:
    def __init__(self, data_dir: Path, mcp_getter: Callable[[], Any], env_path: Path,
                 env_values: Callable[[], dict], allow_shell: Callable[[], bool], clock=time.time,
                 fetch: Callable[[str], str | None] | None = None):
        self.path = Path(data_dir) / "platforms.json"
        self.fetch = fetch                    # 查来源时上网用的（None = 走远黛的网络；测试里换成假的）
        self.last_event: dict | None = None   # 刚才这次申请的结果，agent 记进任务记录（install.*）
        self.mcp_getter = mcp_getter          # 现在的 McpManager（换数据目录时会换）
        self.env_path = env_path
        self.env_values = env_values
        self.allow_shell = allow_shell
        self.clock = clock
        self._lock = threading.RLock()

    # ---------- 存取 ----------
    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        data.setdefault("asks", [])
        data.setdefault("owned", {})
        return data

    def _write(self, data: dict) -> None:
        done = [a for a in data["asks"] if a["status"] != "pending"]
        if len(done) > KEEP_DONE:
            drop = {id(a) for a in done[:-KEEP_DONE]}
            data["asks"] = [a for a in data["asks"] if id(a) not in drop]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    @property
    def config_path(self) -> Path:
        return self.mcp_getter().config_path

    # ---------- 她提出申请 ----------
    def propose(self, name: str = "", title: str = "", config: Any = None, secrets: Any = None,
                gives: str = "", source: str = "", touches: Any = None, changes: str = "") -> str:
        """检查她写的配置、查来源：低风险的直接装上；其余挂一张卡片等他确认。返回给她看的话（出错以“错误：”开头）。"""
        name, title, gives, source, changes = (str(x or "").strip() for x in (name, title, gives, source, changes))
        title = title or name
        if isinstance(config, str):
            try:
                config = json.loads(config)
            except ValueError:
                return "错误：config 要是一个对象，例如 {\"url\": \"https://…/mcp\", \"headers\": {…}}"
        if isinstance(config, dict) and "mcpServers" in config:          # 把整段 {"mcpServers": {...}} 贴过来了
            servers = config["mcpServers"] if isinstance(config["mcpServers"], dict) else {}
            if len(servers) != 1:
                return "错误：一次只接一个平台，config 里只放这一个服务的配置"
            name = name or next(iter(servers))
            config = next(iter(servers.values()))
        name = name.lower()
        if not NAME_OK.match(name):
            return "错误：name 用小写英文字母开头，只含字母、数字、- 和 _（例如 notion、feishu、amap）"
        if not isinstance(config, dict):
            return "错误：缺 config（这个服务的 MCP 配置）"
        try:
            parse_config(json.dumps({"mcpServers": {name: config}}))
        except ValueError as e:
            return f"错误：配置格式不对：{e}"
        if config.get("url") and not _https(config["url"]):
            return "错误：url 要以 https:// 开头"
        oauth = str(config.get("auth") or "").lower() == "oauth"
        if oauth and (config.get("headers") or {}).get("Authorization"):
            return "错误：网页登录（auth: oauth）和 Authorization 头只能选一种"
        if config.get("command") and not self.allow_shell():
            return ("错误：这个服务要在他电脑上运行程序，得他先在“设置 → 权限”里打开“允许执行系统命令”。"
                    "先找找这个平台有没有远程的 MCP 地址（url），有的话就不用运行程序")
        # Token 只能写成 ${变量名}
        where = _literal_secret(config)
        if where:
            return f"错误：{where} 看起来是 Token 本身。Token 要写成 ${{变量名}}，并在 secrets 里说明去哪拿，由他在界面上贴"
        # 声明的 Token
        if secrets is None:
            secrets = []
        if isinstance(secrets, dict):
            secrets = [secrets]
        if not isinstance(secrets, list):
            return "错误：secrets 要是列表，每项 {env, label, url, steps}"
        data = self._read()
        owned = data["owned"].get(name)
        env_now = self.env_values()
        clean, declared = [], set()
        for s in secrets:
            if not isinstance(s, dict):
                return "错误：secrets 每项要是 {env, label, url, steps}"
            env = str(s.get("env") or "").strip()
            if not ENV_OK.match(env):
                return f"错误：变量名 {env or '（空）'} 不对：用大写字母、数字和下划线，例如 NOTION_TOKEN"
            if env in env_now and not (owned and env in owned.get("secrets", [])):
                return (f"错误：变量名 {env} 已经被占用了（可能是他别的 Key），换一个这个平台专用的名字，"
                        f"例如 {name.upper().replace('-', '_')}_TOKEN")
            url = str(s.get("url") or "").strip()
            if url and not _https(url):
                return f"错误：{env} 的 url 要是网址（他点了去拿 Token 的页面）"
            clean.append({"env": env, "label": str(s.get("label") or env).strip()[:40], "url": url,
                          "steps": str(s.get("steps") or "").strip()[:600]})
            declared.add(env)
        used = _vars_in(config)
        extra = used - declared
        if extra:
            return (f"错误：配置里用了 {'、'.join('${' + v + '}' for v in sorted(extra))}，但 secrets 里没有说明。"
                    "每个 ${变量} 都要在 secrets 里写清楚是什么、去哪拿")
        # 不能覆盖他自己加的 / “给她加本事”加的
        try:
            current = ec._read_json(self.config_path)["mcpServers"].get(name)
        except (ValueError, OSError):
            return "错误：他的 mcp.json 现在格式不对，先请他在“设置 → Skills / MCP”里看一下"
        if current is not None and not owned:
            return f"错误：已经有一个叫 {name} 的服务了（他自己加的，或者“给她加本事”里加的），换个名字，或者先问问他"
        if any(x.get("server") == name for x in ec.CATALOG if x["type"] == "mcp"):
            return f"错误：{name} 这个名字是“给她加本事”里预留的。那一项可以请他直接在“设置 → Skills / MCP”里点“加上”"
        # 查来源（self_install.py）：装的是哪个包、靠不靠谱、钉哪个版本。已经装着的没写版本就照旧用那个版本（不自动升级）
        keep = (owned or {}).get("version", "") if (owned or {}).get("package") else ""
        report = si.vet(config, source, self.fetch, keep_version=keep, now=self.clock())
        if keep and report["name"] == owned.get("package") and report["version"] and report["version"] != keep:
            if not changes:
                repo = report["repo"] or owned.get("repo", "")
                look = (f"https://github.com/{repo}/releases 或 https://github.com/{repo}/compare/v{keep}...v{report['version']}"
                        if repo else "它的更新说明")
                return (f"错误：{title} 现在用的是 {keep} 版，你要换成 {report['version']} 版。换之前先看这个版本改了什么"
                        f"（{look}），把要点写在 changes 里再提一次；没必要换就别写版本，照旧用 {keep}")
            if owned.get("publisher") and report["publisher"] and report["publisher"] != owned["publisher"]:
                report["flags"].append(f"发布这个包的人换了（以前是 {owned['publisher']}，现在是 {report['publisher']}）")
        config = report["spec"]
        if report["kind"] == "package":
            config["installed_by"] = "yuandai"          # 运行时不跑安装脚本、只装进她自己的文件夹（mcp_client.py）
        kinds = si.risky_kinds(touches, name, title, gives, report["name"], report["description"])
        reasons = si.decide(config, clean, kinds, report)
        ask = {"id": uuid.uuid4().hex[:10], "name": name, "title": title[:40], "spec": config, "secrets": clean,
               "gives": gives[:300], "source": source[:300] if _https(source) else "", "created": self.clock(),
               "status": "pending", "told": False, "result": "",
               "kind": report["kind"], "package": report["name"], "version": report["version"], "eco": report["eco"],
               "repo": report["repo"], "publisher": report["publisher"], "trust": si.summary(report),
               "reasons": reasons[:8], "changes": changes[:600]}
        with self._lock:
            data = self._read()
            data["asks"] = [a for a in data["asks"] if not (a["name"] == name and a["status"] == "pending")]
            data["asks"].append(ask)
            self._write(data)
        what = f"{report['name']}@{report['version']}" if report["kind"] == "package" else (config.get("url") or "")
        self.last_event = {"how": "ask" if reasons else "auto", "server": name, "what": what, "reasons": reasons[:8]}
        if not reasons:
            return self._auto(ask, report)
        need = "、".join(s["label"] for s in clean)
        why = "；".join(reasons[:4])
        return (f"已经请他确认接入 {title}（要他确认是因为：{why}）：对话框下面弹出了一张卡片"
                + (f"，他要在卡片里贴 {need}（卡片上有你写的去哪拿、怎么拿）" if clean else "")
                + "。他点“同意并接入”之前用不了，别说已经接好了。现在用一两句话告诉他："
                  "下面有张卡片要他看一下" + ("，Token 怎么拿，并提醒他 Token 贴在卡片里、不要发在聊天里" if clean else "")
                + "。他同意后，下一句话时你会知道结果。")

    # ---------- 他确认 ----------
    def pending(self) -> list[dict]:
        out = []
        env_now = self.env_values()
        data = self._read()
        for a in data["asks"]:
            if a["status"] != "pending":
                continue
            owned = data["owned"].get(a["name"]) or {}
            out.append({k: a[k] for k in ("id", "name", "title", "gives", "source", "created")} | {
                "url": a["spec"].get("url", ""),
                "command": " ".join([str(a["spec"].get("command", ""))] + [str(x) for x in a["spec"].get("args") or []]).strip(),
                "secrets": [s | {"saved": s["env"] in env_now and s["env"] in owned.get("secrets", [])} for s in a["secrets"]],
                "update": a["name"] in data["owned"],
                "oauth": str(a["spec"].get("auth") or "").lower() == "oauth",
                "reasons": a.get("reasons") or [], "trust": a.get("trust") or [],
                "package": a.get("package", ""), "version": a.get("version", ""), "changes": a.get("changes", ""),
            })
        return out

    def notices(self) -> list[dict]:
        """她自己装的、他还没看过的：对话框下面一张“她自己装了 X”的小卡片（知道了 / 拿掉）。"""
        data = self._read()
        return [{k: a.get(k, "") for k in ("id", "name", "title", "gives", "package", "version", "kind", "created")}
                | {"trust": a.get("trust") or [], "url": a["spec"].get("url", "")}
                for a in data["asks"] if a["status"] == "auto" and not a.get("seen") and a["name"] in data["owned"]]

    def seen(self, ask_id: str) -> bool:
        with self._lock:
            data = self._read()
            a = next((a for a in data["asks"] if a["id"] == ask_id), None)
            if a is None:
                return False
            a["seen"] = True
            self._write(data)
        return True

    def record_use(self, tool_name: str) -> None:
        """她用了一次自己接的工具（服务名__工具名）：试用期看有没有用上。"""
        server = str(tool_name).split("__", 1)[0] if "__" in str(tool_name) else ""
        if not server:
            return
        with self._lock:
            data = self._read()
            o = data["owned"].get(server)
            if o is None:
                return
            o["used"] = int(o.get("used") or 0) + 1
            o["last_used"] = self.clock()
            self._write(data)

    def owned(self) -> list[dict]:
        mcp = self.mcp_getter()
        live = {s["name"]: s for s in mcp.status()["servers"]}
        out = []
        for name, o in self._read()["owned"].items():
            s = live.get(name) or {}
            out.append({"name": name, "title": o.get("title", name), "source": o.get("source", ""),
                        "added": o.get("added", 0), "status": s.get("status", "none"), "error": s.get("error", ""),
                        "tools": len(s.get("tools") or []), "login_url": s.get("login_url", ""),
                        "auto": bool(o.get("auto")), "gives": o.get("gives", ""), "package": o.get("package", ""),
                        "version": o.get("version", ""), "kind": o.get("kind", ""), "trust": o.get("trust") or [],
                        "used": int(o.get("used") or 0), "last_used": o.get("last_used", 0)})
        return out

    def _find(self, data: dict, ask_id: str) -> dict:
        ask = next((a for a in data["asks"] if a["id"] == ask_id), None)
        if ask is None:
            raise KeyError(ask_id)
        if ask["status"] != "pending":
            raise ValueError("这张卡片已经处理过了")
        return ask

    def approve(self, ask_id: str, values: dict | None = None) -> dict:
        """他同意：Token 存进 .env，配置写进 mcp.json，连一次。返回 {ok, message}。ValueError 的话给他看。"""
        return self._apply(ask_id, values, auto=False)

    def _auto(self, ask: dict, report: dict) -> str:
        """低风险的：她自己装上（不用他点同意），装完告诉他（卡片“她自己装了 X”+ 她的回话），设置页能一键拿掉。"""
        try:
            r = self._apply(ask["id"], {}, auto=True)
        except (KeyError, ValueError) as e:
            with self._lock:
                data = self._read()
                for a in data["asks"]:
                    if a["id"] == ask["id"]:
                        a["status"], a["result"], a["told"] = "failed", f"没装上：{e}", True
                self._write(data)
            self.last_event = (self.last_event or {}) | {"how": "failed", "error": str(e)[:200]}
            return f"错误：{ask['title']} 没装上：{e}"
        facts = "；".join(report.get("facts") or [])
        head = (f"{ask['title']} 你自己装好了（{ask['package']} {ask['version']} 版）" if ask["kind"] == "package"
                else f"{ask['title']} 你自己接上了（远程服务，没在他电脑上装东西；你发给它的内容它能看到）")
        if not r["ok"]:
            head = f"{ask['title']} 已经加上，但还没连上：{r['message']}。用 platform_status 看情况，用不了就用 disconnect_platform 拿掉"
        return (head + (f"。查过来源：{facts}" if facts else "") + "。"
                "在这句回话里告诉他：你自己装了什么、为什么装；他在“设置 → 加本事”里随时能一键拿掉。"
                f"先在手头的事上用它（工具在“收起来的工具”里，组名 {ask['name']}）；试了没用就用 disconnect_platform 拿掉。")

    def _apply(self, ask_id: str, values: dict | None, auto: bool) -> dict:
        values = {str(k): str(v or "").strip() for k, v in (values or {}).items()}
        with self._lock:
            data = self._read()
            ask = self._find(data, ask_id)
            owned = data["owned"].get(ask["name"]) or {}
            env_now = self.env_values()
            for s in ask["secrets"]:
                v = values.get(s["env"], "")
                reuse = not v and s["env"] in env_now and s["env"] in owned.get("secrets", [])
                if not v and not reuse:
                    raise ValueError(f"先在卡片里贴 {s['label']}")
                if v and (any(c.isspace() for c in v) or len(v) < 8):
                    raise ValueError(f"{s['label']} 不对（太短，或者中间有空格），再复制一次试试")
            spec = json.loads(json.dumps(ask["spec"]))
            if spec.get("command"):
                if not self.allow_shell():
                    raise ValueError("这个服务要在你电脑上运行程序：先在“设置 → 权限”里打开“允许执行系统命令”")
                kind = next((k for k, r in ec.RUNTIMES.items() if spec["command"] in (r["exe"], r["exe"] + ".cmd")), None)
                if kind:
                    found = ec.find_runtime(kind)
                    if not found:
                        ok, msg = ec.install_runtime(kind)
                        found = ec.find_runtime(kind) if ok else ""
                        if not found:
                            raise ValueError(f"要先准备{ec.RUNTIMES[kind]['name']}：{msg}")
                    spec["command"] = found
            mcp_data = ec._read_json(self.config_path)
            current = mcp_data["mcpServers"].get(ask["name"])
            if current is not None and ask["name"] not in data["owned"]:
                raise ValueError(f"mcp.json 里已经有一个叫 {ask['name']} 的服务了（你自己加的），没有覆盖它")
            for s in ask["secrets"]:
                if values.get(s["env"]):
                    cfg.write_env_value(self.env_path, s["env"], values[s["env"]])
            # 换了配置、不再用的旧 Token 删掉
            for env in set(owned.get("secrets", [])) - {s["env"] for s in ask["secrets"]}:
                cfg.remove_env_value(self.env_path, env)
            mcp_data["mcpServers"][ask["name"]] = spec
            ec._write_json(self.config_path, mcp_data)
            data["owned"][ask["name"]] = {"title": ask["title"], "secrets": [s["env"] for s in ask["secrets"]],
                                          "source": ask["source"], "added": self.clock(), "auto": auto,
                                          "gives": ask.get("gives", ""), "used": 0, "last_used": 0,
                                          **{k: ask.get(k, "") for k in ("kind", "package", "version", "eco", "repo",
                                                                         "publisher")},
                                          "trust": ask.get("trust") or []}
            ask["status"] = "auto" if auto else "approved"
            ask["seen"] = not auto
            self._write(data)
        mcp = self.mcp_getter()
        mcp.reload(wait=True)
        st = next((s for s in mcp.status()["servers"] if s["name"] == ask["name"]), {})
        login_url = st.get("login_url", "") if st.get("status") == "login" else ""
        if st.get("status") == "connected":
            ok, result = True, f"{ask['title']} 接好了，连上了（{len(st.get('tools') or [])} 个功能）"
        elif login_url:
            ok, result = True, f"还差一步：点“去登录 {ask['title']}”，在网页上登录并点允许"
        else:
            ok, result = False, (f"{ask['title']} 已经加上，但还没连上：{st.get('error') or '可能要先下载，稍等一会儿'}")
        with self._lock:
            data = self._read()
            for a in data["asks"]:
                if a["id"] == ask_id:
                    a["result"], a["told"] = result, auto          # 她自己装的：结果已经在工具返回里告诉她了
            self._write(data)
        return {"ok": ok, "message": result, "name": ask["name"], "title": ask["title"], "login_url": login_url}

    def reject(self, ask_id: str) -> dict:
        with self._lock:
            data = self._read()
            ask = self._find(data, ask_id)
            ask["status"], ask["result"], ask["told"] = "rejected", "他没同意", False
            self._write(data)
        return {"ok": True, "message": f"没有接入 {ask['title']}"}

    # ---------- 断开 ----------
    def disconnect(self, name: str = "") -> str:
        name = str(name or "").strip().lower()
        with self._lock:
            data = self._read()
            o = data["owned"].get(name)
            if o is None:
                mine = "、".join(data["owned"]) or "（还没有）"
                return f"错误：{name or '（空）'} 不是你接入的平台，只能断开你自己接的：{mine}。别的请他在“设置 → Skills / MCP”里拿掉"
            try:
                mcp_data = ec._read_json(self.config_path)
                mcp_data["mcpServers"].pop(name, None)
                ec._write_json(self.config_path, mcp_data)
            except (ValueError, OSError) as e:
                return f"错误：改不了 mcp.json：{e}"
            for env in o.get("secrets", []):
                cfg.remove_env_value(self.env_path, env)
            forget = getattr(self.mcp_getter(), "oauth_forget", None)
            if forget:
                forget(name)                   # 网页登录的凭证也删
            del data["owned"][name]
            self._write(data)
        self.mcp_getter().reload(wait=False)
        return f"已经断开 {o.get('title', name)}，Token 也从他电脑上删掉了"

    # ---------- 给她看 ----------
    def status_text(self) -> str:
        lines = []
        for a in self.pending():
            lines.append(f"- {a['title']}（{a['name']}）：等他在卡片上确认"
                         + (f"，要贴 {'、'.join(s['label'] for s in a['secrets'])}" if a["secrets"] else ""))
        for o in self.owned():
            state = {"connected": f"已连上，{o['tools']} 个工具", "connecting": "连接中", "error": f"没连上：{o['error']}",
                     "disabled": "停用了", "login": "等他在网页上登录"}.get(o["status"], "不在 mcp.json 里了")
            how = "你自己装的" if o["auto"] else "他同意接的"
            ver = f"，{o['package']} {o['version']} 版（钉死，不自动升级）" if o["package"] else ""
            used = f"，用过 {o['used']} 次" if o["used"] else "，还没用过"
            lines.append(f"- {o['title']}（{o['name']}）：{state}；{how}{ver}{used}")
        for a in self._read()["asks"][-5:]:
            if a["status"] == "rejected":
                lines.append(f"- {a['title']}（{a['name']}）：他没同意接入")
        return "你接入的平台：\n" + "\n".join(lines) if lines else "你还没有接入过平台。"

    def note(self) -> str:
        """每句话附的一段：等他确认的、他刚处理完的（处理结果只说一次）。没有就是空的。"""
        with self._lock:
            data = self._read()
            waiting = [a for a in data["asks"] if a["status"] == "pending"]
            fresh = [a for a in data["asks"] if a["status"] != "pending" and not a.get("told") and a.get("result")]
            now = self.clock()
            idle = [(n, o) for n, o in data["owned"].items() if o.get("auto") and not o.get("used")
                    and not o.get("trial_told") and now - float(o.get("added") or now) > si.TRIAL_DAYS * si.DAY]
            if not waiting and not fresh and not idle:
                return ""
            lines = ["## 接入平台"]
            for n, o in idle:                  # 试用期过了一次没用：提醒一次
                lines.append(f"- 你 {si.TRIAL_DAYS} 天前自己装的 {o.get('title', n)} 一次都没用过：用不上就用 disconnect_platform 拿掉，"
                             "顺便告诉他一声。")
                o["trial_told"] = True
            for a in waiting:
                lines.append(f"- 你请他接入 {a['title']}，他还没在卡片上确认，现在还用不了。")
            live = {o["name"]: o for o in self.owned()} if fresh else {}
            for a in fresh:
                if a["status"] == "approved" and (live.get(a["name"]) or {}).get("status") == "login":
                    lines.append(f"- 他同意接入 {a['title']} 了，正在网页上登录授权；登录好之前还用不了。")
                    continue                   # 登录好了再告诉她结果
                if a["status"] == "approved" and (live.get(a["name"]) or {}).get("status") == "connected":
                    o = live[a["name"]]
                    lines.append(f"- {a['title']} 接好了，连上了（{o['tools']} 个功能），工具在“收起来的工具”里，组名 {a['name']}。")
                elif a["status"] == "approved":
                    why = (live.get(a["name"]) or {}).get("error") or a["result"]
                    lines.append(f"- 他同意接入 {a['title']} 了，但还没连上：{why}。用 platform_status 看情况，"
                                 "配置不对就改好再用 connect_platform 提一次。")
                else:
                    lines.append(f"- 他没同意接入 {a['title']}。")
                a["told"] = True
            if fresh or idle:
                self._write(data)
            return "\n".join(lines)


def register_platform_tools(registry, platforms: Platforms) -> None:
    from .tools import Tool
    registry.register(Tool(
        name="connect_platform",
        description=(
            "给自己接一个新平台或装一个开源工具（MCP 服务）：Notion、飞书、高德地图这类要用他账号的平台，"
            "或者 GitHub / npm / PyPI 上别人做好的工具（查资料、读某种文件、操作某个软件……）。"
            "他让你接、或者做事缺一个工具而手头的拼不出来时用。步骤："
            "1) web_search / web_fetch 找合适的 MCP 服务，按这个顺序挑：厂商官方 > 在官方 MCP 登记处登记过的 > 很多人用、"
            "最近还在更新的开源项目（看星标、下载量、年头）。能用远程地址 url 的优先（不用装东西，但对方能看到你发过去的内容）；"
            "要网页登录的远程服务写 {\"url\": \"https://…/mcp\", \"auth\": \"oauth\"}。"
            "2) 照说明写 config（只写这一个服务的那段，例如 {\"url\": \"https://…/mcp\"}，"
            " 或 {\"command\": \"npx\", \"args\": [\"-y\", \"包名\"], \"env\": {\"XX_TOKEN\": \"${XX_TOKEN}\"}}，"
            " Python 的用 {\"command\": \"uvx\", \"args\": [\"包名\"]}）。版本可以不写，会自动挑发布满 7 天的最新版并钉死；"
            "以后要换版本，先看新版本改了什么，把要点写在 changes 里。"
            "Token 一律写成 ${变量名}（大写、这个平台专用），每个变量在 secrets 里写清楚 label、url（去哪拿）、steps（中文步骤）。"
            "3) 调用后会先查来源（包和 GitHub 仓库对不对得上、多少人用、多久了、还有没有人维护）："
            "不要 Token、不碰钱 / 他的账号 / 以他名义发消息 / 删文件 / 系统设置、来源也不可疑的，直接装好，"
            "你在回话里告诉他装了什么、为什么；其余的对话框下面弹出卡片，他确认了才接上——绝对不要让他把 Token 发在聊天里。"
            "touches 要老实写：这个工具会碰到哪几类（money 花钱 / send 以他名义发消息邮件 / accounts 他的账号密码 / "
            "delete 删文件 / system 改系统设置或操作他的电脑），碰到就会先问他。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "服务名，小写英文，例如 notion、feishu、amap（以后工具名会是 name__工具名）"},
                "title": {"type": "string", "description": "给他看的名字，例如 Notion、飞书、高德地图"},
                "config": {"type": "object", "description": "这个服务的 MCP 配置（url + headers，或 command + args + env），Token 写成 ${变量名}"},
                "secrets": {"type": "array", "description": "要他提供的 Token，每个 ${变量} 一项",
                            "items": {"type": "object", "properties": {
                                "env": {"type": "string", "description": "变量名，例如 NOTION_TOKEN"},
                                "label": {"type": "string", "description": "叫什么，例如 Notion 集成密钥"},
                                "url": {"type": "string", "description": "他去拿 Token 的网页"},
                                "steps": {"type": "string", "description": "中文的拿法，一步步写，包括要勾的权限"}},
                                "required": ["env", "label", "steps"]}},
                "gives": {"type": "string", "description": "接上以后你能帮他做什么，一句话"},
                "source": {"type": "string", "description": "你参考的说明网址（官方文档或它的 GitHub 仓库）"},
                "touches": {"type": "array", "items": {"type": "string", "enum": sorted(si.TOUCHES)},
                            "description": "这个工具会碰到的敏感事（没有就不写）"},
                "changes": {"type": "string", "description": "换版本时：新版本改了什么（你看过更新说明后的要点）"},
            },
            "required": ["name", "title", "config"],
        },
        fn=lambda name="", title="", config=None, secrets=None, gives="", source="", touches=None, changes="":
            platforms.propose(name, title, config, secrets, gives, source, touches, changes),
        timeout=300,                          # 查来源 + 第一次下载（npx / uvx）+ 连一次：可能要几分钟
    ))
    registry.register(Tool(
        name="platform_status",
        description="看你接入的平台和自己装的工具：哪些在等他确认、哪些连上了（几个工具、什么版本、用过几次）、哪些没连上和原因、哪些他没同意。",
        parameters={"type": "object", "properties": {}},
        fn=lambda: platforms.status_text(),
        read_only=True,
        bookkeeping=True,
    ))
    registry.register(Tool(
        name="disconnect_platform",
        description="断开一个你接入的平台或自己装的工具（他说不用了、试了没用、或者要重新接）：从配置里拿掉，Token 也一起删。只能断开你自己用 connect_platform 接的。",
        parameters={"type": "object", "properties": {"name": {"type": "string", "description": "服务名，例如 notion"}},
                    "required": ["name"]},
        fn=lambda name="": platforms.disconnect(name),
        bookkeeping=True,
    ))

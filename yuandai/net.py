"""上网：自己找代理、国内国外分开走、下载自己挑最快的地址（2026-11-28）。

他说：“下载东西好慢，有时候要开 Clash TUN 模式才能下载……我也不知道该怎么改网络她才能正常使用。”
以前远黛上网全靠系统设置：Clash 只开着（没开系统代理）时，GitHub、Hugging Face 这些国外网站连不上或很慢；
开了系统代理又把国内的 DeepSeek、智谱也绕到国外再回来。现在：

- **自己找代理**（设置 → 高级 → 网络，默认“自动”）：环境变量（HTTPS_PROXY…）→ Windows 系统代理 →
  本机常见的代理端口（Clash 7890、Clash Verge 7897、v2rayN 10809……，真的发一次 CONNECT 确认是代理）。
  所以 Clash 只要开着就行，不用开 TUN，也不用开系统代理。
- **国内直连、国外走代理**：DeepSeek、智谱、通义、硅基流动、Kimi、魔搭、hf-mirror、Gitee、必应国内版……直连；
  本机和局域网永远直连；别的走代理（有代理时）。哪条路连不上就换另一条再试，记住 30 分钟（route / failed）。
- **下载**（download）：同一个文件列好几个地址（官方直连、官方走代理、国内镜像），先各试 1MB 看谁快，
  再分成小块、几路同时下（单个连接被限速时快很多）；中途某个地址变慢或出错，后面的块换别的地址；
  断了下次接着下（.part 旁边记着下完了哪些块）；下完核对 sha256，下坏了删掉。
- **她开的子程序**（MCP 的 npx / uvx）：把代理告诉它们（HTTP_PROXY），没有代理时 npm / PyPI 换国内源。

全局一个 NET（server.reload 时按设置 configure）。测试里可以 NET.configure(mode="off")。
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import os
import re
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import httpx

# 国内的服务：直连（走代理反而绕远、还可能被拒）
DIRECT_SUFFIXES = (
    ".cn", "deepseek.com", "bigmodel.cn", "aliyuncs.com", "aliyun.com", "alibabacloud.com", "siliconflow.cn",
    "moonshot.cn", "modelscope.cn", "hf-mirror.com", "gitee.com", "npmmirror.com", "baidu.com", "bdstatic.com",
    "qq.com", "tencentcloudapi.com", "volces.com", "volcengine.com", "xfyun.cn", "minimax.chat", "minimaxi.com",
    "stepfun.com", "lingyiwanwu.com", "baichuan-ai.com", "sensenova.cn", "doubao.com", "bytedance.com",
    "cn.bing.com", "163.com", "126.net", "bilibili.com", "zhihu.com", "weibo.com", "jd.com", "taobao.com",
    "gh-proxy.com", "ghproxy.net", "ghfast.top",
)
# 本机常见的代理端口：(端口, 一般是哪个软件)
PROXY_PORTS = [(7890, "Clash"), (7897, "Clash Verge"), (7899, "Clash Verge"), (10809, "v2rayN"), (20171, "v2rayA"),
               (1087, "V2rayU"), (8889, "代理软件"), (7891, "Clash"), (8118, "代理软件"), (1080, "代理软件")]
DETECT_EVERY = 120          # 多久重新找一次代理（Clash 可能后开）
REMEMBER = 1800             # 某个网站换了路以后记多久
RETRY_PAUSE = 1.0           # 下载某一块出错后歇几秒再试（网络抖一下常见）
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) yuandai"

# GitHub 下载加速（国内）：前面加上它们的地址。都是第三方的，时好时坏，所以和官方地址一起比速度；
# 下载的文件按 GitHub 给的 sha256 核对，镜像给的东西不对也不会用上。
GH_ACCEL = ("https://gh-proxy.com/", "https://ghfast.top/", "https://ghproxy.net/")
CHECK_SITES = [("GitHub", "https://github.com"), ("GitHub 下载加速", "https://gh-proxy.com"),
               ("Hugging Face", "https://huggingface.co"), ("HF 国内镜像", "https://hf-mirror.com"),
               ("魔搭社区", "https://modelscope.cn"), ("DeepSeek", "https://api.deepseek.com"),
               ("智谱", "https://open.bigmodel.cn"), ("搜索（DuckDuckGo）", "https://duckduckgo.com"),
               ("搜索（必应）", "https://cn.bing.com"), ("npm", "https://registry.npmjs.org"),
               ("PyPI", "https://pypi.org")]


def host_of(url: str) -> str:
    try:
        return (urlparse(url if "//" in url else "http://" + url).hostname or "").lower()
    except ValueError:
        return ""


def is_local_host(host: str) -> bool:
    if not host or host in ("localhost", "host.docker.internal") or host.endswith((".local", ".lan")):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def route_note(via: str | None, tried_both: bool = False) -> str:
    """被对方按 IP 拒绝时附上的一句：这次是怎么出去的（他好判断是 Key 的 IP 限制、还是要开代理 / 换节点）。"""
    if tried_both:
        return "（直连和走代理都试过了，都被拒：多半是 Key 设了 IP 限制，或者代理节点所在地区也不支持）"
    if via:
        return f"（这次是走代理 {via} 出去的）"
    return "（这次是直连出去的，没找到代理：国外的服务要开着 Clash 之类的代理）"


def is_domestic(host: str) -> bool:
    for s in DIRECT_SUFFIXES:
        s = s.lstrip(".")
        if host == s or host.endswith("." + s):
            return True
    return False


ENV_PROXY_KEYS = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")


def _norm_proxy(value: str) -> str:
    v = (value or "").strip()
    if not v:
        return ""
    if "://" not in v:
        v = "http://" + v
    if v.startswith(("socks", "SOCKS")):
        return ""            # 没装 socks 支持：只用 http 代理（Clash / v2rayN 的混合端口都是 http）
    return v.rstrip("/")


def registry_proxy() -> str:
    """Windows 系统代理（Clash 的“系统代理”开关写的就是这里）。"""
    if not sys.platform.startswith("win"):
        return ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as k:
            if not winreg.QueryValueEx(k, "ProxyEnable")[0]:
                return ""
            server = str(winreg.QueryValueEx(k, "ProxyServer")[0] or "")
    except OSError:
        return ""
    if "=" in server:                       # http=127.0.0.1:7890;https=127.0.0.1:7890;socks=...
        parts = dict(p.split("=", 1) for p in server.split(";") if "=" in p)
        server = parts.get("https") or parts.get("http") or ""
    return _norm_proxy(server)


def probe_port(port: int, timeout: float = 0.4) -> bool:
    """本机这个端口是不是一个 http 代理：连上，发一句 CONNECT，看回不回 200。"""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as s:
            s.settimeout(3)
            s.sendall(b"CONNECT www.gstatic.com:443 HTTP/1.1\r\nHost: www.gstatic.com:443\r\n\r\n")
            head = s.recv(64)
            return head.startswith(b"HTTP/") and b" 200" in head.split(b"\r\n", 1)[0]
    except OSError:
        return False


@dataclass
class Found:
    url: str = ""
    source: str = ""          # 从哪找到的（给他看）


def resolve(raw) -> dict:
    """设置里的网络：{"mode": auto / off / manual, "proxy": "http://127.0.0.1:7890"}。"""
    raw = raw if isinstance(raw, dict) else {}
    mode = str(raw.get("mode") or "auto").lower()
    return {"mode": mode if mode in ("auto", "off", "manual") else "auto", "proxy": str(raw.get("proxy") or "").strip()}


class Net:
    locked = False            # 测试里锁成不用代理

    def __init__(self, environ: dict | None = None, probe: Callable[[int], bool] = probe_port,
                 registry: Callable[[], str] = registry_proxy):
        self.mode = "auto"                  # auto / off / manual
        self.manual = ""
        self.environ = environ
        self.probe = probe
        self.registry = registry
        self._found = Found()
        self._found_at = 0.0
        self._pref: dict[str, tuple[str, float]] = {}    # 网站 → ("direct" / "proxy", 记到什么时候)
        self._lock = threading.Lock()
        self._reach: dict[str, tuple[bool, float]] = {}
        self.dead_env: list[str] = []     # 环境变量里写着、但端口没开的代理（给子程序时清掉）

    # ---------- 设置 ----------
    def configure(self, mode: str = "auto", manual: str = "") -> None:
        if self.locked:
            return
        mode = mode if mode in ("auto", "off", "manual") else "auto"
        if (mode, manual) != (self.mode, self.manual):
            self.mode, self.manual = mode, _norm_proxy(manual)
            self._found_at = 0.0
            self._pref.clear()

    def detect(self, force: bool = False) -> Found:
        """找代理。自动模式下两分钟重新找一次：过期了先用上次的结果，后台去找（不让一次请求干等）。"""
        if self.mode == "off":
            return Found()
        if self.mode == "manual":
            return Found(self.manual, "你填的") if self.manual else Found()
        now = time.time()
        if not force and self._found_at and now - self._found_at < DETECT_EVERY:
            return self._found
        if not force and self._found_at:
            if self._lock.acquire(blocking=False):
                self._found_at = now           # 别的线程不再重复去找
                threading.Thread(target=self._refresh, daemon=True, name="net-detect").start()
            return self._found
        with self._lock:
            if not force and self._found_at and time.time() - self._found_at < DETECT_EVERY:
                return self._found
            self._found, self._found_at = self._scan(), time.time()
            return self._found

    def _refresh(self) -> None:
        try:
            self._found, self._found_at = self._scan(), time.time()
        finally:
            self._lock.release()

    def _scan(self) -> Found:
        env = os.environ if self.environ is None else self.environ
        dead: list[str] = []
        for key in ENV_PROXY_KEYS:
            v = _norm_proxy(env.get(key, ""))
            if not v:
                continue
            # 环境变量写的是本机端口（他让终端走 Clash，写成了用户环境变量）：Clash 没开时那个端口是死的，
            # 照用的话她上外网、开子程序全连不上（12-03）。先试一下，死的就当没写，接着往下找。
            u = urlparse(v)
            if is_local_host(u.hostname or "") and u.port and not self.probe(u.port):
                dead.append(key)
                continue
            self.dead_env = dead
            return Found(v, f"环境变量 {key}")
        self.dead_env = dead
        v = self.registry()
        if v:
            return Found(v, "Windows 系统代理")
        with ThreadPoolExecutor(max_workers=len(PROXY_PORTS)) as ex:      # 几个端口一起试（Windows 上连没开的端口要等一会儿）
            hits = list(ex.map(lambda pa: self.probe(pa[0]), PROXY_PORTS))
        for (port, app), ok in zip(PROXY_PORTS, hits):
            if ok:
                return Found(f"http://127.0.0.1:{port}", f"{app}（端口 {port}）")
        return Found()

    def proxy(self) -> str:
        return self.detect().url

    # ---------- 每个网站走哪条路 ----------
    def route(self, url: str) -> str | None:
        """这个地址走代理（返回代理地址）还是直连（None）。"""
        host = host_of(url)
        if is_local_host(host):
            return None
        p = self.proxy()
        if not p:
            return None
        pref = self._pref.get(host)
        if pref and pref[1] > time.time():
            return p if pref[0] == "proxy" else None
        return None if is_domestic(host) else p

    def failed(self, url: str, used: str | None) -> str | None:
        """这条路连不上：换另一条（返回新的路；没有别的路返回原来的）。记住 30 分钟。"""
        host = host_of(url)
        p = self.proxy()
        if not p or is_local_host(host):
            return used
        other = None if used else p
        self._pref[host] = ("proxy" if other else "direct", time.time() + REMEMBER)
        return other

    def client(self, url: str = "", via: str | None | bool = True, **kw) -> httpx.Client:
        """按路线建一个 httpx 客户端（不再听系统设置，免得本机地址也绕进代理）。via=True：按 route 定。"""
        proxy = self.route(url) if via is True else (via or None)
        kw.setdefault("headers", {"User-Agent": UA})
        kw.setdefault("follow_redirects", True)
        if kw.get("transport") is not None:
            proxy = None
        return httpx.Client(proxy=proxy, trust_env=False, **kw)

    def request(self, method: str, url: str, transport: httpx.BaseTransport | None = None, **kw) -> httpx.Response:
        """发一个请求；连不上就换另一条路再试一次。"""
        via = self.route(url)
        timeout = kw.pop("timeout", 30)
        for attempt in range(2):
            try:
                with self.client(url, via=via, timeout=timeout, transport=transport) as c:
                    return c.request(method, url, **kw)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError, httpx.ReadTimeout) as e:
                other = self.failed(url, via)
                if attempt or other == via:
                    raise e
                via = other
        raise RuntimeError("unreachable")

    def get(self, url: str, **kw) -> httpx.Response:
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw) -> httpx.Response:
        return self.request("POST", url, **kw)

    def reachable(self, url: str, timeout: float = 4) -> bool:
        hit = self._reach.get(url)
        if hit and hit[1] > time.time():
            return hit[0]
        try:
            ok = self.get(url, timeout=timeout).status_code < 500
        except Exception:  # noqa: BLE001
            ok = False
        self._reach[url] = (ok, time.time() + 600)
        return ok

    # ---------- 她开的子程序 ----------
    def subprocess_env(self) -> dict[str, str]:
        """给 npx / uvx 这些子程序的环境变量：有代理就告诉它们；没有代理又连不上国外源就换国内源。"""
        env: dict[str, str] = {}
        real = os.environ if self.environ is None else self.environ
        p = self.proxy()
        for k in self.dead_env:             # 继承来的死代理清掉（空 = 不用代理；curl、git、npm、pip 都这么认）
            env[k] = ""
        if p:
            for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
                env[k] = p
            no = "localhost,127.0.0.1,::1," + ",".join(s.lstrip(".") for s in DIRECT_SUFFIXES)
            env["NO_PROXY"] = env["no_proxy"] = no
        elif self.mode != "off":
            if not real.get("npm_config_registry") and not self.reachable("https://registry.npmjs.org"):
                env["npm_config_registry"] = "https://registry.npmmirror.com"
            if not (real.get("UV_DEFAULT_INDEX") or real.get("UV_INDEX_URL")) and not self.reachable("https://pypi.org/simple/"):
                env["UV_DEFAULT_INDEX"] = "https://pypi.tuna.tsinghua.edu.cn/simple"
        return env

    # ---------- 给设置页看 ----------
    def status(self) -> dict:
        f = self.detect()
        return {"mode": self.mode, "manual": self.manual, "proxy": f.url, "source": f.source}

    def check(self, sites=CHECK_SITES, timeout: float = 6, transport: httpx.BaseTransport | None = None) -> list[dict]:
        """几个常用网站直连 / 走代理各要多久（毫秒，None = 连不上）。"""
        p = self.detect(force=True).url

        def one(site):
            name, url = site
            out = {"name": name, "url": url, "domestic": is_domestic(host_of(url)), "direct": None, "proxy": None}
            for key, via in (("direct", None), ("proxy", p)):
                if key == "proxy" and not p:
                    continue
                t0 = time.time()
                try:
                    with self.client(url, via=via, timeout=timeout, transport=transport) as c:
                        r = c.get(url)
                    if r.status_code < 500:
                        out[key] = int((time.time() - t0) * 1000)
                except Exception:  # noqa: BLE001
                    pass
            out["route"] = "proxy" if self.route(url) else "direct"
            return out
        with ThreadPoolExecutor(max_workers=8) as ex:
            return list(ex.map(one, sites))


NET = Net()


# ---------------------------------------------------------------- 下载：几个地址比速度、分块、几路同时、能接着下、核对
@dataclass
class Source:
    label: str
    url: str
    proxy: str | None = None


def sources_for(label: str, url: str, net: Net | None = None) -> list[Source]:
    """一个地址的直连和走代理两种（有代理、又不是国内网站时）。"""
    net = net or NET
    out = [Source(label, url, None)]
    p = net.proxy()
    if p and not is_domestic(host_of(url)) and not is_local_host(host_of(url)):
        out.append(Source(label + "（走代理）", url, p))
    return out


def github_sources(url: str, net: Net | None = None) -> list[Source]:
    """GitHub 的下载：官方（直连 / 走代理）+ 国内加速镜像。"""
    out = sources_for("GitHub", url, net)
    out += [Source(f"GitHub 加速（{host_of(a)}）", a + url) for a in GH_ACCEL]
    return out


class DownloadError(RuntimeError):
    pass


def explain(e: BaseException) -> str:
    """网络出错用大白话说。"""
    if isinstance(e, httpx.ProxyError):
        return "代理连不上（Clash 是不是关了？）"
    if isinstance(e, (httpx.ConnectTimeout, httpx.ConnectError)):
        return "连不上那个网站（国外网站要开着 Clash 之类的代理软件，不用 TUN）"
    if isinstance(e, httpx.ReadTimeout):
        return "网站太久没回应，稍后再试"
    if isinstance(e, httpx.HTTPStatusError):
        return f"网站返回 {e.response.status_code}"
    if isinstance(e, OSError) and getattr(e, "errno", None) == 28:
        return "硬盘空间不够了"
    return f"{type(e).__name__}: {e}"


def _client_for(src: Source, transport, timeout=None) -> httpx.Client:
    return httpx.Client(proxy=None if transport is not None else src.proxy, trust_env=False, follow_redirects=True,
                        transport=transport, headers={"User-Agent": UA},
                        timeout=timeout or httpx.Timeout(30, connect=12))


def probe_source(src: Source, transport=None, nbytes: int = 1 << 20, limit: float = 10.0) -> dict:
    """试下载开头 1MB：多快、文件多大、支不支持分块。"""
    t0 = time.time()
    got = 0
    try:
        with _client_for(src, transport, httpx.Timeout(limit, connect=min(limit, 8))) as c:
            with c.stream("GET", src.url, headers={"Range": f"bytes=0-{nbytes - 1}"}) as r:
                if r.status_code not in (200, 206):
                    return {"ok": False, "error": f"返回 {r.status_code}"}
                total = 0
                cr = r.headers.get("content-range", "")
                m = re.search(r"/(\d+)$", cr)
                if m:
                    total = int(m.group(1))
                elif r.status_code == 200:
                    total = int(r.headers.get("content-length") or 0)
                for chunk in r.iter_bytes(64 * 1024):
                    got += len(chunk)
                    if got >= nbytes or time.time() - t0 > limit:
                        break
        dt = max(time.time() - t0, 0.05)
        return {"ok": got > 0, "speed": got / dt, "total": total, "ranges": r.status_code == 206}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}"}


def sha256_file(path: Path, progress: Callable[[float], None] | None = None) -> str:
    h = hashlib.sha256()
    size = max(path.stat().st_size, 1)
    done = 0
    with open(path, "rb") as f:
        while True:
            b = f.read(8 << 20)
            if not b:
                break
            h.update(b)
            done += len(b)
            if progress:
                progress(done / size)
    return h.hexdigest()


def download(sources: list[Source], target: Path, size: int = 0, sha256: str = "",
             progress: Callable[[str], None] | None = None, transport: httpx.BaseTransport | None = None,
             workers: int = 4, piece: int = 0, name: str = "") -> str:
    """把文件下到 target。返回最后主要用的地址名。失败抛 DownloadError（话是给他看的）。"""
    target = Path(target)
    name = name or target.name
    say = progress or (lambda _t: None)
    if target.exists() and (not size or target.stat().st_size == size):
        return "已经有了"
    target.parent.mkdir(parents=True, exist_ok=True)
    say(f"正在比较 {len(sources)} 个下载地址哪个快…")
    with ThreadPoolExecutor(max_workers=max(1, len(sources))) as ex:
        probes = list(ex.map(lambda s: probe_source(s, transport), sources))
    for p in probes:          # 大小对不上的（镜像给了个出错网页之类）不用
        if p.get("ok") and size and p.get("total") != size:
            p.update(ok=False, error=f"大小不对（{p.get('total') or '不知道'}）")
    alive = [(s, p) for s, p in zip(sources, probes) if p.get("ok")]
    if not alive:
        tried = "、".join(f"{s.label}（{p.get('error', '不通')}）" for s, p in zip(sources, probes))
        raise DownloadError(f"{name} 的下载地址都用不了：{tried}。开着 Clash 之类的代理软件就行（不用开 TUN），她会自己找到")
    alive.sort(key=lambda sp: sp[1]["speed"], reverse=True)
    size = size or max((p.get("total") or 0) for _, p in alive)
    if size:
        import shutil
        part0 = target.with_name(target.name + ".part")
        need = size - (part0.stat().st_size if part0.exists() else 0) + (256 << 20)
        free = shutil.disk_usage(target.parent).free
        if free < need:
            raise DownloadError(f"硬盘空间不够：{name} 要 {size / 1024 ** 3:.1f} GB，"
                                f"{target.parent.anchor or target.parent} 只剩 {free / 1024 ** 3:.1f} GB")
    ranged = [(s, p) for s, p in alive if p.get("ranges")]
    if not size or not ranged:                      # 不支持分块：一个连接从头下
        return _single(alive[0][0], target, size, sha256, say, transport, name)
    piece = piece or (32 << 20 if size > (512 << 20) else 4 << 20)
    n_pieces = math.ceil(size / piece)
    part = target.with_name(target.name + ".part")
    meta_path = target.with_name(target.name + ".part.json")
    meta = {}
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    done: set[int] = set()
    if part.exists() and meta.get("size") == size and meta.get("piece") == piece and meta.get("sha256", "") == sha256:
        done = {int(i) for i in meta.get("done", [])}
    elif part.exists() and not meta and 0 < part.stat().st_size <= size:
        done = set(range(part.stat().st_size // piece))      # 以前一个连接从头下的：前面完整的块留着
        with open(part, "r+b") as f:
            f.truncate(size)
    else:
        with open(part, "wb") as f:
            f.truncate(size)
    speed = {s.label: p["speed"] for s, p in ranged}
    fails: dict[str, int] = {s.label: 0 for s, _ in ranged}
    srcs = {s.label: s for s, _ in ranged}
    lock = threading.Lock()
    todo = [i for i in range(n_pieces) if i not in done]
    state = {"bytes": 0, "t0": time.time(), "used": ranged[0][0].label, "error": ""}
    window: list[tuple[float, int]] = []

    def save() -> None:
        try:
            meta_path.write_text(json.dumps({"size": size, "piece": piece, "sha256": sha256, "done": sorted(done)}),
                                 encoding="utf-8")
        except OSError:
            pass

    def best() -> Source | None:
        ok = [lab for lab in srcs if fails[lab] < 3]
        return srcs[max(ok, key=lambda lab: speed[lab])] if ok else None

    def report() -> None:
        now = time.time()
        have = sum(min(piece, size - i * piece) for i in done)
        window.append((now, state["bytes"]))
        while window and now - window[0][0] > 10:
            window.pop(0)
        rate = (window[-1][1] - window[0][1]) / max(window[-1][0] - window[0][0], 0.5) if len(window) > 1 else 0
        say(f"正在下载 {name}：{have * 100 // size}%（{have / 1024 ** 3:.2f}/{size / 1024 ** 3:.2f} GB，"
            f"{rate / 1024 ** 2:.1f} MB/秒，{state['used']}）")

    def worker() -> None:
        clients: dict[str, httpx.Client] = {}
        try:
            with open(part, "r+b") as f:
                while True:
                    with lock:
                        if state["error"] or not todo:
                            return
                        idx = todo.pop(0)
                    start = idx * piece
                    end = min(size, start + piece) - 1
                    for _attempt in range(8):
                        src = best()
                        if src is None:
                            with lock:
                                state["error"] = "所有下载地址都反复出错"
                            return
                        c = clients.get(src.label) or clients.setdefault(src.label, _client_for(src, transport))
                        t0 = time.time()
                        try:
                            buf = bytearray()
                            with c.stream("GET", src.url, headers={"Range": f"bytes={start}-{end}"}) as r:
                                if r.status_code != 206:
                                    raise DownloadError(f"返回 {r.status_code}")
                                for chunk in r.iter_bytes(256 * 1024):
                                    buf += chunk
                                    with lock:
                                        state["bytes"] += len(chunk)
                            if len(buf) != end - start + 1:
                                raise DownloadError("这一块没下全")
                            f.seek(start)
                            f.write(buf)
                            dt = max(time.time() - t0, 0.05)
                            with lock:
                                speed[src.label] = 0.6 * speed[src.label] + 0.4 * (len(buf) / dt)
                                fails[src.label] = 0
                                state["used"] = src.label
                                done.add(idx)
                                if len(done) % 4 == 0:
                                    f.flush()
                                    save()
                                report()
                            break
                        except Exception:  # noqa: BLE001 — 这个地址这次不行：降低它的分数，换一个
                            with lock:
                                fails[src.label] += 1
                                speed[src.label] *= 0.3
                            time.sleep(RETRY_PAUSE * min(_attempt + 1, 5))
                    else:
                        with lock:
                            state["error"] = "有一块反复下不下来"
                        return
        finally:
            for c in clients.values():
                c.close()

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(max(1, min(workers, len(todo) or 1)))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    save()
    if state["error"] or len(done) < n_pieces:
        raise DownloadError(f"{name} 没下完：{state['error'] or '中断了'}（下次会接着下）")
    _finish(part, target, sha256, say, name)
    meta_path.unlink(missing_ok=True)
    return state["used"]


def _single(src: Source, target: Path, size: int, sha256: str, say, transport, name: str) -> str:
    part = target.with_name(target.name + ".part")
    got = part.stat().st_size if part.exists() else 0
    t0 = time.time()
    headers = {"Range": f"bytes={got}-"} if got else {}
    with _client_for(src, transport) as c, c.stream("GET", src.url, headers=headers) as r:
        if r.status_code == 416 and got:          # 已经下完了
            r.close()
            _finish(part, target, sha256, say, name)
            return src.label
        r.raise_for_status()
        if r.status_code != 206:
            got = 0
        total = size or (got + int(r.headers.get("content-length") or 0))
        with open(part, "ab" if got else "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                got += len(chunk)
                if total:
                    say(f"正在下载 {name}：{got * 100 // total}%（{got / 1024 ** 2 / max(time.time() - t0, .1):.1f} MB/秒，"
                        f"{src.label}）")
    _finish(part, target, sha256, say, name)
    return src.label


def _finish(part: Path, target: Path, sha256: str, say, name: str) -> None:
    if sha256:
        got = sha256_file(part, lambda x: say(f"正在核对 {name} 有没有下坏：{int(x * 100)}%"))
        if got.lower() != sha256.lower():
            part.unlink(missing_ok=True)
            target.with_name(target.name + ".part.json").unlink(missing_ok=True)
            raise DownloadError(f"{name} 下坏了（核对不上），已经删掉，再试一次会重新下")
    part.replace(target)


__all__ = ["NET", "Net", "Source", "download", "sources_for", "github_sources", "DownloadError", "is_domestic",
           "is_local_host", "host_of", "sha256_file", "probe_source"]

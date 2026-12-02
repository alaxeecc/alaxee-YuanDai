"""花了多少钱：每次问模型都记一笔（谁用的、哪个模型、多少 token、命中缓存多少），按公开价估算花费；
以及省钱的规矩：每月预算、UE 开着时本机模型让出显卡。

- 记账：data/usage/YYYY-MM.jsonl，一行一次调用。接口在回复里报告了用量才有（云端服务边写边传时
  会要求它在最后报告：stream_options.include_usage）。没报告的只记次数。
- 估算：按下面 DEFAULT_PRICES（每百万 token 的公开价，2026-11 核对）或用户在 设置 → 花费 里填的价。
  **只是估算**，以服务商后台的账单为准；缓存命中的价各家写法不一，没写的按输入价的十分之一估。
- 用途（purpose）：调用的地方用 as_purpose("过日子", fn) 标上；同一个线程里 fn 发出的请求都记在这个用途下。
- 预算：一个月的估算花费到了 80%，后台的事（过日子、整理记忆）只用免费的模型；到了 100%，所有事都只用免费的。
  免费 = 本机模型，或价格是 0 的模型（例如智谱的 GLM-4.x-Flash）。
- 让显卡：UE 编辑器（或打包好的她的程序）开着时，不用本机模型，换成别的（routing.py 里按顺序换）。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

CURRENCY = "$"
BUDGET_SOFT = 0.8           # 到了预算的这个比例：后台的事只用免费模型
PURPOSES = ("聊天", "任务", "UE 里干活", "检查", "过日子", "主动说话", "整理记忆", "其他")
DEFAULT_HEAVY_APPS = ["UnrealEditor.exe", "UnrealEditor-Win64-DebugGame.exe", "UE4Editor.exe"]

# 每百万 token 的价格（美元）：in = 输入（没命中缓存），cached = 命中缓存的输入，out = 输出；
# offpeak = 非高峰时段的折扣（DeepSeek：北京时间工作日 9–12 点、14–18 点以外半价）。
# 按模型名匹配（小写，按顺序第一个匹配的算数）。来源：各家定价页（2026-11）；cached 没有公开数的按 in/10 估。
DEFAULT_PRICES: list[tuple[str, dict]] = [
    (r"deepseek.*(pro|reasoner)", {"in": 1.32, "cached": 0.132, "out": 3.96, "offpeak": 0.5}),
    (r"deepseek", {"in": 0.30, "cached": 0.03, "out": 1.20, "offpeak": 0.5}),
    (r"^glm-4(\.\d+)?v?-flash", {"in": 0.0, "cached": 0.0, "out": 0.0}),      # 智谱免费的 Flash
    (r"^glm-5(\.\d+)?-flash", {"in": 0.15, "cached": 0.015, "out": 0.50}),
    (r"^glm-5", {"in": 1.40, "cached": 0.26, "out": 4.40}),
    (r":free$", {"in": 0.0, "cached": 0.0, "out": 0.0}),                      # OpenRouter 的免费模型
]


def is_peak(t: float) -> bool:
    """DeepSeek 的高峰时段：UTC 工作日 1–4 点、6–10 点（北京时间 9–12 点、14–18 点）。"""
    g = time.gmtime(t)
    return g.tm_wday < 5 and (1 <= g.tm_hour < 4 or 6 <= g.tm_hour < 10)


def _num(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f >= 0 else None


def clean_prices(raw: Any) -> dict[str, dict]:
    """设置里用户填的价：{模型名: {in, cached, out}}（每百万 token）。坏掉的条目忽略。"""
    out: dict[str, dict] = {}
    for model, p in (raw.items() if isinstance(raw, dict) else []):
        if not isinstance(p, dict) or not str(model).strip():
            continue
        pin, pout = _num(p.get("in")), _num(p.get("out"))
        if pin is None or pout is None:
            continue
        cached = _num(p.get("cached"))
        out[str(model).strip()[:100]] = {"in": pin, "out": pout, "cached": pin / 10 if cached is None else cached}
    return out


def resolve(raw: Any) -> dict:
    """settings.local.yaml 的 cost 一节 → {monthly_budget, stepback_every, local_yield, heavy_apps, escalate, prices}。"""
    c = raw if isinstance(raw, dict) else {}
    budget = _num(c.get("monthly_budget")) or 0.0
    apps = c.get("heavy_apps")
    apps = [str(a).strip() for a in apps if str(a).strip()][:20] if isinstance(apps, list) else list(DEFAULT_HEAVY_APPS)
    # 什么时候用复杂任务的模型（12-02 他说“复杂模型太贵了”：云端记录里 pro 的钱几乎都花在“卡住了 / 检查没过就换它
    # 把剩下的全做完”——带着几十步的上文又做了 72、96、252 步）。think = 只请它想（退一步看、检查），不让它做（新的默认；
    # 以前默认的 stuck 也按 think 算——那是默认值，不是他挑的）；plan = 一分步骤就换它做（他明确挑过的老做法）。
    esc = str(c.get("escalate") or "think")
    esc = "think" if esc == "stuck" else esc
    try:            # 每做多少步工具退一步看一次（stepback.py；0 = 不做）
        every = max(0, min(200, int(c.get("stepback_every", 20))))
    except (TypeError, ValueError):
        every = 20
    return {"monthly_budget": round(budget, 2), "stepback_every": every,
            "local_yield": str(c.get("local_yield", True)).lower() not in ("false", "0", "off", "no"),
            "heavy_apps": apps,
            "escalate": esc if esc in ("think", "plan") else "think",
            "prices": clean_prices(c.get("prices"))}


@dataclass
class Price:
    inp: float
    cached: float
    out: float
    offpeak: float = 1.0
    source: str = "默认"        # 默认 / 你填的 / 本机 / 未知

    @property
    def free(self) -> bool:
        return self.source != "未知" and self.inp == 0 and self.out == 0

    def to_dict(self) -> dict:
        return {"in": self.inp, "cached": self.cached, "out": self.out, "offpeak": self.offpeak,
                "source": self.source, "free": self.free}


_FREE_NAME = re.compile(r"(^|[/:_\-.])free([/:_\-.]|$)")


def price_of(model: str, local: bool, overrides: dict[str, dict] | None = None) -> Price:
    if local:
        return Price(0, 0, 0, source="本机")
    o = (overrides or {}).get(model)
    if o:
        return Price(o["in"], o["cached"], o["out"], source="你填的")
    if _FREE_NAME.search((model or "").lower()):
        # 名字里写着 free 的（OpenRouter 的 :free、magpie 里 opencode-zen-free/…-free）：不花钱，别按同名收费模型的价钱算
        return Price(0, 0, 0, source="免费")
    name = (model or "").lower().rsplit("/", 1)[-1] if ":free" not in (model or "") else (model or "").lower()
    for pattern, p in DEFAULT_PRICES:
        if re.search(pattern, name):
            return Price(p["in"], p["cached"], p["out"], p.get("offpeak", 1.0))
    return Price(0, 0, 0, source="未知")


# ---------------------------------------------------------------- 用途（同一个线程里）
_tls = threading.local()


def current_purpose() -> str:
    return getattr(_tls, "purpose", "") or "其他"


def as_purpose(purpose: str, fn: Callable[[], Any]) -> Any:
    """在这个用途下做 fn（fn 里发出的模型请求都记在这个用途下）。"""
    prev = getattr(_tls, "purpose", "")
    _tls.purpose = purpose
    try:
        return fn()
    finally:
        _tls.purpose = prev


def read_usage(usage: Any) -> dict | None:
    """接口报告的用量 → {in, cached, out}（in 包含命中缓存的部分）。没报告就是 None。"""
    if not isinstance(usage, dict):
        return None
    pin, pout = usage.get("prompt_tokens"), usage.get("completion_tokens")
    if not isinstance(pin, (int, float)) and not isinstance(pout, (int, float)):
        return None
    cached = usage.get("prompt_cache_hit_tokens")                       # DeepSeek
    if not isinstance(cached, (int, float)):
        details = usage.get("prompt_tokens_details") or {}
        cached = details.get("cached_tokens") if isinstance(details, dict) else None   # OpenAI / 智谱 / 其他
    if not isinstance(cached, (int, float)):
        cached = usage.get("cached_tokens")
    return {"in": int(pin or 0), "cached": int(cached or 0), "out": int(pout or 0)}


def cost_of(u: dict, price: Price, at: float) -> float | None:
    if price.source == "未知":
        return None
    cached = min(u["cached"], u["in"])
    c = ((u["in"] - cached) * price.inp + cached * price.cached + u["out"] * price.out) / 1e6
    if price.offpeak != 1.0 and not is_peak(at):
        c *= price.offpeak
    return c


# ---------------------------------------------------------------- 账本
class UsageLedger:
    def __init__(self, root: Path, overrides: Callable[[], dict] | None = None):
        self.root = Path(root)
        self.overrides = overrides or (lambda: {})
        self._lock = threading.Lock()
        self._month_cache: tuple[str, float, float] | None = None    # (月份, 文件修改时间, 花费)

    def _file(self, at: float) -> Path:
        return self.root / (time.strftime("%Y-%m", time.localtime(at)) + ".jsonl")

    def record(self, model: str, base_url: str, local: bool, usage: Any, at: float | None = None) -> dict:
        at = time.time() if at is None else at
        u = read_usage(usage)
        price = price_of(model, local, self.overrides())
        row = {"t": round(at, 1), "purpose": current_purpose(), "model": model,
               "host": (urlparse(base_url or "").hostname or "")[:80], "local": bool(local)}
        if u is not None:
            cost = cost_of(u, price, at)
            row.update(u, cost=None if cost is None else round(cost, 7))
        else:
            row["unreported"] = True
        line = json.dumps(row, ensure_ascii=False)
        with self._lock:
            f = self._file(at)
            f.parent.mkdir(parents=True, exist_ok=True)
            with open(f, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
            self._month_cache = None
        return row

    def rows(self, month: str | None = None) -> list[dict]:
        f = self.root / f"{month or time.strftime('%Y-%m')}.jsonl"
        if not f.exists():
            return []
        out = []
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict):
                out.append(r)
        return out

    def month_cost(self) -> float:
        """这个月估算花了多少（读文件有缓存：文件没变就不重读）。"""
        month = time.strftime("%Y-%m")
        f = self.root / f"{month}.jsonl"
        mtime = f.stat().st_mtime if f.exists() else 0.0
        c = self._month_cache
        if c and c[0] == month and c[1] == mtime:
            return c[2]
        total = sum(float(r.get("cost") or 0) for r in self.rows(month))
        self._month_cache = (month, mtime, total)
        return total

    def purpose_cost(self, purpose: str, month: str | None = None) -> float:
        """这个月某个用途花了多少（她自己的项目按项目算预算用）。按文件修改时间缓存。"""
        month = month or time.strftime("%Y-%m")
        f = self.root / f"{month}.jsonl"
        mtime = f.stat().st_mtime if f.exists() else 0.0
        c = getattr(self, "_purpose_cache", None)
        if not c or c[0] != month or c[1] != mtime:
            costs: dict[str, float] = {}
            for r in self.rows(month):
                k = str(r.get("purpose") or "其他")
                costs[k] = costs.get(k, 0.0) + float(r.get("cost") or 0)
            c = self._purpose_cache = (month, mtime, costs)
        return round(c[2].get(purpose, 0.0), 6)

    def summary(self, days: int = 14) -> dict:
        rows = self.rows()
        today = time.strftime("%Y-%m-%d")

        def blank() -> dict:
            return {"calls": 0, "in": 0, "cached": 0, "out": 0, "cost": 0.0, "unpriced": 0, "unreported": 0}

        def add(acc: dict, r: dict) -> None:
            acc["calls"] += 1
            if r.get("unreported"):
                acc["unreported"] += 1
                return
            for k in ("in", "cached", "out"):
                acc[k] += int(r.get(k) or 0)
            if r.get("cost") is None:
                acc["unpriced"] += 1
            else:
                acc["cost"] += float(r["cost"])

        month, day = blank(), blank()
        by_purpose: dict[str, dict] = {}
        by_model: dict[str, dict] = {}
        by_day: dict[str, dict] = {}
        for r in rows:
            d = time.strftime("%Y-%m-%d", time.localtime(float(r.get("t") or 0)))
            add(month, r)
            if d == today:
                add(day, r)
            add(by_purpose.setdefault(str(r.get("purpose") or "其他"), blank()), r)
            m = by_model.setdefault(str(r.get("model") or "?"), blank() | {"local": bool(r.get("local"))})
            add(m, r)
            add(by_day.setdefault(d, blank()), r)
        order = {p: i for i, p in enumerate(PURPOSES)}

        def rounded(acc: dict) -> dict:
            return acc | {"cost": round(acc["cost"], 4)}
        return {
            "currency": CURRENCY,
            "month": rounded(month), "today": rounded(day),
            "by_purpose": [{"purpose": k} | rounded(v)
                           for k, v in sorted(by_purpose.items(), key=lambda kv: (-kv[1]["cost"], order.get(kv[0], 99)))],
            "by_model": [{"model": k} | rounded(v) for k, v in sorted(by_model.items(), key=lambda kv: -kv[1]["cost"])],
            "days": [{"date": k} | rounded(v) for k, v in sorted(by_day.items())[-days:]],
        }


_ledger: UsageLedger | None = None


def set_ledger(ledger: UsageLedger | None) -> None:
    global _ledger
    _ledger = ledger


def get_ledger() -> UsageLedger | None:
    return _ledger


def record(model: str, base_url: str, local: bool, usage: Any) -> None:
    """models.py 每次拿到回复后调用；没设账本（测试、命令行）就什么都不做。记账出错不影响回答。"""
    ledger = _ledger
    if ledger is None:
        return
    try:
        ledger.record(model, base_url, local, usage)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- 占显卡的程序开着没有
class HeavyApps:
    """UE 编辑器这类吃显卡的程序是不是开着（每 15 秒最多查一次）。"""

    def __init__(self, names: Callable[[], list[str]], runner: Callable[[], str] | None = None, every: float = 15.0):
        self.names = names
        self.runner = runner or _process_list
        self.every = every
        self._at = 0.0
        self._found = ""
        self._lock = threading.Lock()

    def running(self) -> str:
        """开着的那个程序名；都没开就是空字符串。查不了（例如没权限）也当没开。"""
        with self._lock:
            now = time.monotonic()
            if self._at and now - self._at < self.every:
                return self._found
            self._at = now
            try:
                listing = self.runner().lower()
            except Exception:  # noqa: BLE001
                listing = ""
            self._found = next((n for n in self.names() if n and n.lower() in listing), "")
            return self._found


def _process_list() -> str:
    if sys.platform.startswith("win"):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return subprocess.run(["tasklist", "/NH", "/FO", "CSV"], capture_output=True, text=True, timeout=10,
                              creationflags=flags, errors="replace").stdout
    return subprocess.run(["ps", "-A", "-o", "comm="], capture_output=True, text=True, timeout=10,
                          errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout


# ---------------------------------------------------------------- 守门：这次能不能用这个模型
class Blocked(RuntimeError):
    """按省钱的规矩这次不能用（预算、显卡让给 UE）。"""


class Gate:
    """routing.RoutedLLM 每试一个模型前问一次：返回不能用的原因，能用就是空字符串。"""

    def __init__(self, cost: Callable[[], dict], ledger: UsageLedger | None, heavy: HeavyApps | None):
        self.cost = cost
        self.ledger = ledger
        self.heavy = heavy

    def level(self) -> tuple[float, float]:
        """(这个月估算花了多少, 预算)；预算 0 = 不限。"""
        budget = float(self.cost().get("monthly_budget") or 0)
        spent = self.ledger.month_cost() if self.ledger is not None else 0.0
        return spent, budget

    def check(self, kind: str, client: Any) -> str:
        s = getattr(client, "settings", None)
        if s is None:
            return ""
        local = bool(getattr(client, "local", False))
        c = self.cost()
        if local:
            app = self.heavy.running() if self.heavy is not None and c.get("local_yield", True) else ""
            return f"{app} 开着，本机模型把显卡让给它" if app else ""
        price = price_of(getattr(s, "model", ""), False, c.get("prices"))
        if price.free or getattr(client, "pool_free", False):      # 免费模型池里的（free_pool.py）不花钱
            return ""
        spent, budget = self.level()
        if budget <= 0:
            return ""
        if spent >= budget:
            return f"这个月的预算 {CURRENCY}{budget:g} 用完了（估算已花 {CURRENCY}{spent:.2f}），只用免费的模型"
        if kind == "background" and spent >= budget * BUDGET_SOFT:
            return f"这个月的预算快用完了（估算已花 {CURRENCY}{spent:.2f} / {CURRENCY}{budget:g}），后台的事只用免费的模型"
        return ""

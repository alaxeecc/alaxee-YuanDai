"""一组模型这次先用谁（12-07 路由第 2 次）：五种路由方式、测速、一段对话粘住同一个模型。

- 按顺序：他排的顺序。
- 轮流：每次从下一个开始（摊开各家的免费额度）。
- 最快：按实测的“第一个字多久 + 写 300 个字多久”排，最近 20 分钟的记录分量最大；每 5 次拿 1 次去试没测过的。
- 最便宜：免费的在前（usage.price_of 的标价），一样便宜的照他排的顺序。
- 按比例：1–1000 的权重，平滑交替（9:1 就是十次里九次先用前一个，而且不会连着十次都是同一个）。

粘住：这段对话 5 分钟内刚答过的那个放最前（对方缓存还热：读得快、更省，口气也不会一句一变）。
速度只从 api_health.json 里读（每次问都记了首字、每秒写多少），丢了会自己重新测，不同步。
"""
from __future__ import annotations

import threading
import time
from typing import Any

ORDER, ROUND, FAST, CHEAP, WEIGHT = "order", "round", "fast", "cheap", "weight"
MODES = {ORDER: "按顺序", ROUND: "轮流", FAST: "最快", CHEAP: "最便宜", WEIGHT: "按比例"}
MODE_NOTE = {
    ORDER: "按你排的顺序，前面的用不了才换后面的",
    ROUND: "每次换下一个开始，摊开各家的免费额度",
    FAST: "按实测速度，最快的先上（每 5 次试一次没测过的）",
    CHEAP: "免费的先上，一样便宜的按你排的顺序",
    WEIGHT: "按你给的比例交替用",
}
HALF_LIFE = 20 * 60         # 测速：20 分钟前的一次只算一半
WARM_FOR = 5 * 60           # 一段对话粘住同一个模型多久（对方的缓存一般 5 分钟）
EXPLORE_EVERY = 5           # 最快：每几次拿一次去试没测过的
REPLY_TOKENS = 300          # 估一次回答多久：首字 + 写这么多 token


def _wmedian(pairs: list[tuple[float, float]]) -> float:
    """带权重的中位数：[(值, 权重)]。"""
    pairs = sorted(pairs)
    total = sum(w for _, w in pairs)
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= total / 2:
            return v
    return pairs[-1][0] if pairs else 0.0


def speed(rec: dict | None, now: float | None = None) -> dict | None:
    """一个模型实测多快：{ttft 秒, tps, n 次, expect 秒（首字 + 写 300 token）, n_chars 平常一次带多少字}。没测过 → None。"""
    if not rec:
        return None
    now = time.time() if now is None else now
    rows = [r for r in (rec.get("log") or []) if r.get("ok") and not r.get("probe") and r.get("ttft")][-30:]
    if not rows:
        return None
    w = [max(0.5 ** (max(0.0, now - float(r.get("t") or now)) / HALF_LIFE), 0.05) for r in rows]
    ttft = _wmedian([(float(r["ttft"]) / 1000, x) for r, x in zip(rows, w)])
    tp = [(float(r["tps"]), x) for r, x in zip(rows, w) if r.get("tps")]
    tps = sum(v * x for v, x in tp) / sum(x for _, x in tp) if tp else 0.0
    chars = _wmedian([(float(r.get("n") or 0), x) for r, x in zip(rows, w)])
    expect = ttft + (REPLY_TOKENS / tps if tps > 0 else 0.0)
    return {"ttft": round(ttft, 2), "tps": round(tps, 1), "n": len(rows), "expect": round(expect, 2),
            "chars": int(chars)}


def rec_of(health, client) -> dict | None:
    st = getattr(client, "settings", None)
    if health is None or st is None or not getattr(st, "base_url", None):
        return None
    try:
        from ..api_health import key_of
        return health.data.get(key_of(st.base_url, st.model))
    except Exception:  # noqa: BLE001
        return None


def key_of_client(label: str, client) -> tuple:
    st = getattr(client, "settings", None)
    return (str(getattr(st, "base_url", id(client)) or "").rstrip("/"), getattr(st, "model", label))


def is_local(client) -> bool:
    if getattr(client, "local", None) is not None:
        return bool(client.local)
    st = getattr(client, "settings", None)
    try:
        from ..models import is_local_url
        return bool(st is not None and is_local_url(getattr(st, "base_url", "") or ""))
    except Exception:  # noqa: BLE001
        return False


def price(client) -> float:
    """估的价钱（每百万 token，读 + 2×写）。免费 / 免费档 / 本机 / magpie 这种本机网关 = 0；不知道价钱的算 1（比免费贵、比标了价的便宜）。"""
    st = getattr(client, "settings", None)
    model = str(getattr(st, "model", "") or "")
    base = str(getattr(st, "base_url", "") or "")
    try:
        from .pick import _free
        if is_local(client) or (base and _free(base, model)):
            return 0.0
        from ..usage import price_of
        p = price_of(model, False, None)
        if p.free:
            return 0.0
        if p.source == "未知":
            return 1.0
        return float(p.inp) + float(p.out) * 2      # 一次一般读多写少，写的更贵：按 1:2 估
    except Exception:  # noqa: BLE001
        return 1.0


class Arranger:
    """一个组每次的先后（轮流、按比例、最快的“试没测过的”都要记着上一次）。线程安全。"""

    def __init__(self, mode: str = ORDER, weights: dict[str, int] | None = None):
        self.mode = mode if mode in MODES else ORDER
        self.weights = {k: max(1, min(1000, int(v or 1))) for k, v in (weights or {}).items()}
        self._lock = threading.Lock()
        self._turn = 0
        self._cur: dict[str, float] = {}
        self._asked = 0

    def arrange(self, members: list[tuple[str, Any]], health=None, now: float | None = None) -> tuple[list, str]:
        """→ (排好的成员, 为什么先用第一个（白话）)。members 是他排的顺序。"""
        if len(members) <= 1:
            return list(members), ""
        now = time.time() if now is None else now
        with self._lock:
            if self.mode == ROUND:
                i = self._turn % len(members)
                self._turn += 1
                return members[i:] + members[:i], "轮到它了"
            if self.mode == WEIGHT:
                return self._weighted(members)
            if self.mode == CHEAP:
                priced = [(price(c), i, (lb, c)) for i, (lb, c) in enumerate(members)]
                priced.sort(key=lambda x: (x[0], x[1]))
                out = [x[2] for x in priced]
                return out, "免费" if priced[0][0] == 0 else "最便宜"
            if self.mode == FAST:
                return self._fastest(members, health, now)
        return list(members), "排在第一个"

    def _weighted(self, members: list) -> tuple[list, str]:
        # 平滑加权轮询（nginx 的做法）：每次每个加上自己的权重，最大的先用，用了的减去总数
        labels = [lb for lb, _ in members]
        for lb in list(self._cur):
            if lb not in labels:
                self._cur.pop(lb)
        total = 0
        for lb in labels:
            w = self.weights.get(lb, 1)
            self._cur[lb] = self._cur.get(lb, 0.0) + w
            total += w
        best = max(labels, key=lambda lb: (self._cur[lb], -labels.index(lb)))
        self._cur[best] -= total
        first = next(m for m in members if m[0] == best)
        rest = sorted([m for m in members if m[0] != best], key=lambda m: -self.weights.get(m[0], 1))
        return [first] + rest, f"按比例轮到它（{self.weights.get(best, 1)} / {total}）"

    def _fastest(self, members: list, health, now: float) -> tuple[list, str]:
        sp = {i: speed(rec_of(health, c), now) for i, (_, c) in enumerate(members)}
        known = sorted((i for i in sp if sp[i]), key=lambda i: (sp[i]["expect"], i))
        unknown = [i for i in range(len(members)) if not sp[i]]
        self._asked += 1
        # 没测过的（本机的除外：一试就要加载模型）：每 5 次拿 1 次先试它
        fresh = [i for i in unknown if not is_local(members[i][1])]
        if fresh and (not known or self._asked % EXPLORE_EVERY == 0):
            first = fresh[0]
            order = [first] + known + [i for i in unknown if i != first]
            return [members[i] for i in order], "还没测过速度，试一次"
        order = known + unknown
        why = f"最快：平时首字 {sp[known[0]]['ttft']:.1f} 秒" if known else "排在第一个"
        return [members[i] for i in order], why


class Warm:
    """一段对话刚用过哪个模型（5 分钟内）：下一句先找它。scope = 哪段对话（agent 的 session_id）。"""

    def __init__(self, ttl: float = WARM_FOR):
        self.ttl = ttl
        self._lock = threading.Lock()
        self._seen: dict[str, tuple[tuple, float]] = {}

    def note(self, scope: str, key: tuple, now: float | None = None) -> None:
        if not scope:
            return
        with self._lock:
            self._seen[scope] = (key, time.time() if now is None else now)
            if len(self._seen) > 64:
                for k in sorted(self._seen, key=lambda k: self._seen[k][1])[:len(self._seen) - 64]:
                    self._seen.pop(k, None)

    def get(self, scope: str, now: float | None = None) -> tuple | None:
        if not scope:
            return None
        now = time.time() if now is None else now
        with self._lock:
            hit = self._seen.get(scope)
        if hit and now - hit[1] < self.ttl:
            return hit[0]
        return None

    def ago(self, scope: str, now: float | None = None) -> float:
        now = time.time() if now is None else now
        hit = self._seen.get(scope)
        return now - hit[1] if hit else 0.0


# ---------------------------------------------------------------- 哪段对话（粘住用）
# 记在 models._think 里：models.carry 交给别的线程（首字守护）时一起带过去
def with_scope(scope: str, call):
    """call 里问模型时算作这段对话（agent 主循环包一层；后台的事不包 = 不粘）。"""
    from ..models import _think
    prev = getattr(_think, "scope", "")
    _think.scope = scope or ""
    try:
        return call()
    finally:
        _think.scope = prev


def current_scope() -> str:
    from ..models import _think
    return getattr(_think, "scope", "")

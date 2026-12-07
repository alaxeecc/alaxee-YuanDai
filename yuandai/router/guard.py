"""首字守护（12-07 路由第 2 次）：一个模型还没出任何字就等得比它平时久很多，悄悄换下一个。

- 平时多久：api_health.json 里这个模型最近答话的“第一个字多久”（近的分量大，order.speed）。
- 超过平时的 3 倍（最少 8 秒、最多 2 分钟）还没出字 → 取消，换下一个。没测过的按 30 秒算。
  这次要带的字比它平时多一倍以上（长对话第一次读、缓存凉了）：多给一半时间。
- 只在还没出字时换：思考、文字、工具参数，出了任何一样就不再计时，一直等它写完（卡住由 agent 的卡住判定管）。
- 本机模型不管（加载、读长提示慢是正常的）；后面没有别的可换时不管；不是边写边传的（后台的事）不管。

做法：这一个模型放在另一个线程里问（models.carry 带上想不想、前台、运行数据这些设置）。超时以后不再等它，
它那边只要再收到任何东西就会被中止（回调抛 StreamAbandoned，连接随之断开），写不到界面上，也不会记成它答的。
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

from .order import is_local, rec_of, speed

MIN_WAIT = 8.0
TIMES = 3.0
UNKNOWN_WAIT = 30.0
MAX_WAIT = 120.0


class FirstTokenLate(RuntimeError):
    """还没出字就等得太久：换下一个（routing 接住，不报给他）。"""

    def __init__(self, waited: float, usual: float | None):
        self.waited, self.usual = waited, usual
        usual_txt = f"，平时约 {usual:.0f} 秒" if usual else ""
        super().__init__(f"首字等了 {waited:.0f} 秒还没出{usual_txt}（timeout）")


def limit_for(client: Any, health, chars: int = 0, now: float | None = None) -> tuple[float, float | None] | None:
    """→ (最多等几秒, 平时首字几秒)；本机模型 → None（不守）。"""
    if is_local(client):
        return None
    sp = speed(rec_of(health, client), now)
    if not sp or sp["n"] < 3:
        return UNKNOWN_WAIT, (sp or {}).get("ttft")
    wait = max(MIN_WAIT, TIMES * float(sp["ttft"]))
    if chars and sp.get("chars") and chars > 2 * sp["chars"]:
        wait *= 1.5
    return min(MAX_WAIT, wait), float(sp["ttft"])


class Ticket:
    """一次问模型的票：started = 已经出字了；dead = 超时被放弃了（之后它那边的回调一律中止）。"""

    def __init__(self):
        self._lock = threading.Lock()
        self.started = threading.Event()
        self.dead = False

    def first(self) -> None:
        from ..models import StreamAbandoned
        with self._lock:
            if self.dead:
                raise StreamAbandoned()
            self.started.set()

    def give_up(self) -> bool:
        """超时：还没出字就放弃它（→ True）；刚好出字了 → False（接着等它写完）。"""
        with self._lock:
            if self.started.is_set():
                return False
            self.dead = True
            return True

    def wrap(self, fn: Callable | None) -> Callable | None:
        """回调包一层：被放弃以后它那边再来的字一律中止，不往界面上写。"""
        if fn is None:
            return None
        from ..models import StreamAbandoned

        def run(*a, **k):
            if self.dead:
                raise StreamAbandoned()
            self.first()          # 回调来了就是出字了（不靠 models._first_out 的接入——假的、别家的客户端——也算）
            return fn(*a, **k)
        for attr in ("draft", "reset"):
            if hasattr(fn, attr):
                setattr(run, attr, getattr(fn, attr))
        return run


def run(call: Callable[[], Any], wait: float, usual: float | None, ticket: Ticket, poll: float = 0.05) -> Any:
    """在另一个线程里做 call；wait 秒内没出字 → FirstTokenLate（它那边被放弃）；出了字就一直等它做完。"""
    from ..models import carry, with_first
    box: dict = {}
    done = threading.Event()
    work = carry(lambda: with_first(ticket.first, call))

    def go() -> None:
        try:
            box["value"] = work()
        except BaseException as e:  # noqa: BLE001 — 交给调用方
            box["error"] = e
        finally:
            done.set()
    threading.Thread(target=go, daemon=True, name="yuandai-first-token").start()
    start = time.monotonic()
    while not done.is_set() and not ticket.started.is_set():
        if time.monotonic() - start >= wait and ticket.give_up():
            raise FirstTokenLate(time.monotonic() - start, usual)
        done.wait(poll)
    done.wait()
    if "error" in box:
        raise box["error"]
    return box.get("value")

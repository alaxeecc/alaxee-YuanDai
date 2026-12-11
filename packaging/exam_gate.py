"""发布关卡：记忆考试的分数掉了不出包（TOP_AGENT.md〇-1）。

他的远黛装上新版本后空闲时用免费模型自己考记忆考试（yuandai/exam_auto.py），分数传到云端（exam.memory 事件）。
公开仓库每半小时看要不要出新安装包（packaging/should_build.sh），出之前跑这个：
- 看最新那一版的分数（同一版考了几次取平均），和前面最多 3 个版本（同一套题、同一个模型）的中位数比；
- 掉了 DROP 以上（20 题里 3 题）→ 不出包，直到查清楚：修好了以后新的分数回来，或者在 packaging/exam_ack.txt 写一行
  “版本号 查过了，原因……”（开发者写，不用他做什么）；
- 还没有分数、换了模型 / 换了题没法比、云端连不上 → 照常出包（只提示），不因为关卡自己出问题卡住发版。

只用远黛里本来就带着的 Publishable key 调 pi_exam_scores（只给分数，见 memory/supabase/migrations/20261206100000_pi_exam_scores.sql），
不往 GitHub 放任何 Key。公开仓库的日志看得到输出，所以只打印版本号和几分，不打印题目。

用法：python3 packaging/exam_gate.py   退出码 0 = 可以出包，3 = 分数掉了不出。
（不用 1：Python 自己出错退出也是 1，关卡自己坏了不能当成“分数掉了”。）
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import urllib.request
from pathlib import Path

# 和 yuandai/pi_cloud.py 的 DEFAULT_URL / DEFAULT_KEY 一样（tests/test_exam_gate.py 守着）。公开仓库只拉 packaging/，读不到那个文件
URL = "https://tctpvythljtfetyeyelc.supabase.co"
KEY = "sb_publishable_QOHFRr144oAPBx8rDW6iBg_XHDZ6gJV"
DROP = 0.15            # 掉这么多算掉了
MIN_VALID = 0.8        # 有效的题（不是模型出错）至少占这么多才算数
PREV = 3               # 和前面几个版本比
ACK = Path(__file__).with_name("exam_ack.txt")
BLOCK = 3


def fetch(url: str = URL, key: str = KEY, timeout: float = 20) -> list[dict]:
    req = urllib.request.Request(f"{url}/rest/v1/rpc/pi_exam_scores", data=b'{"lim": 60}', method="POST",
                                 headers={"apikey": key, "Authorization": f"Bearer {key}",
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 — 固定的 https 地址
        data = json.loads(r.read().decode("utf-8"))
    return data if isinstance(data, list) else []


def acked(path: Path = ACK) -> set[str]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return set()
    return {ln.split()[0] for ln in lines if ln.strip() and not ln.lstrip().startswith("#")}


def usable(r: dict) -> bool:
    try:
        return bool(r.get("complete")) and float(r["valid"]) > 0 and float(r["valid"]) >= MIN_VALID * float(r["total"]) \
            and r.get("passed") is not None
    except (KeyError, TypeError, ValueError):
        return False


def decide(rows: list[dict], ok_versions: set[str] | None = None) -> tuple[bool, str]:
    """(能不能出包, 一句话)。rows 新的在前。"""
    rows = sorted([r for r in rows if usable(r)], key=lambda r: -float(r.get("ts") or 0))
    if not rows:
        return True, "未验证：还没有记忆考试的分数，照常出包"
    key = (rows[0].get("exam_v"), rows[0].get("model"))
    same = [r for r in rows if (r.get("exam_v"), r.get("model")) == key]
    order: list[str] = []
    rates: dict[str, list[float]] = {}
    for r in same:
        v = str(r.get("version") or "")
        if v not in rates:
            order.append(v)
            rates[v] = []
        rates[v].append(float(r["passed"]) / float(r["valid"]))
    cur_v = order[0]
    cur = statistics.mean(rates[cur_v])
    prev = [statistics.mean(rates[v]) for v in order[1:1 + PREV]]
    where = f"{cur_v} 记忆考试 {round(cur * 100)}%（{len(rates[cur_v])} 次）"
    if not prev:
        return True, where + "；未验证版本间退化：同一套题、同一个模型还没有更早的分数可比，照常出包"
    base = statistics.median(prev)
    if base - cur >= DROP - 1e-9:
        if cur_v in (ok_versions or set()):
            return True, where + f"，比前几版（{round(base * 100)}%）低，但 exam_ack.txt 写了查过，照常出包"
        return False, where + f"，比前几版（{round(base * 100)}%）掉了 {round((base - cur) * 100)} 分：不出包，先查清楚" \
                              "（修好后等新的分数，或在 packaging/exam_ack.txt 写上这一版和原因）"
    return True, where + f"，前几版 {round(base * 100)}%，没有掉"


def _summary(message: str) -> None:
    """在 CI 检查摘要中保留关卡结果；摘要不可写时不改变既有发布策略。"""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("### 记忆考试发布检查\n\n" + message + "\n")
    except OSError:
        pass


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows 的控制台编码打不出中文时别崩
    except (AttributeError, ValueError):
        pass
    try:
        rows = fetch()
    except Exception as e:  # noqa: BLE001 — 关卡自己出问题不卡发版
        msg = f"未验证：云端连不上（{type(e).__name__}），按现有策略照常出包"
        print(f"::warning title=没看到记忆考试分数::{msg}")
        _summary(msg)
        return 0
    ok, msg = decide(rows, acked())
    print(("::notice title=记忆考试::" if ok else "::warning title=记忆考试分数掉了::") + msg)
    _summary(msg)
    return 0 if ok else BLOCK


if __name__ == "__main__":
    sys.exit(main())

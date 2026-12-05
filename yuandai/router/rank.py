"""每个模型有多强（12-05 他：“能检测到使用的模型都是什么吗……能力太差的就尽量不要去调用它，优先级往后放”）。

不写死哪个模型强：按两样算一个 0~1 的能力分。
  · 先天：名字里写着的档次和大小（pro / max / ultra 往上，lite / mini / nano 往下，参数量；MoE 按每次真用到的那部分）；
  · 实测：在远黛这里的真实表现（api_health 记的最近 60 次：成没成、会不会用工具；检查员判过“做得不对”的次数）。
用过 5 次以上，实测占的分量越来越大；没用过就只看先天。
三档：强（≥ 0.65）、一般、弱（< 0.4，或者最近老失败）。弱的排到后备的最后，别的都用不了才轮到（routing._weak_last）；
复杂任务的模型比日常的分高，复杂 / 要紧的事才换它（agent._route_by_grade）。

magpie 的组（group/…、auto/…）按它最近真正派去答话的那几个模型算（api_health 记的 served：magpie 每次在
X-Magpie-Model 里说是谁答的）。
"""
from __future__ import annotations

import re
from typing import Any

STRONG, MID, WEAK = "strong", "mid", "weak"
TIER_WORD = {STRONG: "强", MID: "一般", WEAK: "弱"}

# 名字里的档次词：只看通用的词，不认具体哪家哪个模型
_UP = re.compile(r"(?<![a-z])(pro|max|ultra|opus|large|plus|reasoner|r1|thinking|sonnet)(?![a-z])")
_DOWN_HARD = re.compile(r"(?<![a-z])(lite|nano|tiny|micro)(?![a-z])")
_DOWN_MID = re.compile(r"(?<![a-z])(mini|small|haiku)(?![a-z])")
_DOWN_SOFT = re.compile(r"(?<![a-z])(flash|turbo|air|fast|instant|speed)(?![a-z])")
_PARAMS = re.compile(r"(?<![a-z0-9.])(\d+(?:\.\d+)?)b(?![a-z])")
_ACTIVE = re.compile(r"(?<![a-z0-9])a(\d+(?:\.\d+)?)b(?![a-z])")
GROUP = re.compile(r"^(group|auto)/", re.I)


def prior(model: str) -> float:
    """只看名字估的先天分（0~1，什么都看不出来是 0.55）。"""
    name = (model or "").lower().replace("_", "-")
    name = name.rsplit("/", 1)[-1] if not GROUP.match(name) else name
    s = 0.55
    if _UP.search(name):
        s += 0.25
    if _DOWN_HARD.search(name):
        s -= 0.25
    elif _DOWN_MID.search(name):
        s -= 0.12
    elif _DOWN_SOFT.search(name):
        s -= 0.08
    act = _ACTIVE.search(name)
    sizes = [float(x) for x in _PARAMS.findall(name)]
    total = max(sizes) if sizes else 0.0
    # MoE（35b-a3b）：每次只用到一小部分，但比同样大小的小模型强得多，按两者的几何平均算
    size = (float(act.group(1)) * total) ** 0.5 if act and total else float(act.group(1)) if act else total
    if size:
        # 真用到的参数：≤ 4B 很弱，≤ 10B 弱，≤ 40B 一般偏下，≥ 200B 强
        s += -0.3 if size <= 4 else -0.2 if size <= 10 else -0.06 if size <= 40 else 0.12 if size >= 200 else 0.04
    if "uncensored" in name or "abliterated" in name or "heretic" in name:
        s -= 0.05                     # 去过审核的改版：一般比原版笨一点
    return max(0.05, min(0.95, s))


def score(rec: dict | None, model: str, now: float | None = None) -> float:
    """能力分：先天 + 实测。rec 是 api_health 里这个模型那一条（没有就只看先天）。"""
    base = prior(model)
    if GROUP.match(model or "") and rec and rec.get("served"):
        served = rec["served"]
        tot = sum(int(v.get("n") or 0) for v in served.values()) or 1
        base = sum(prior(k) * int(v.get("n") or 0) for k, v in served.items()) / tot
    if not rec:
        return round(base, 3)
    log = [r for r in rec.get("log") or [] if not r.get("probe")]
    calls = len(log)
    s = base
    if calls >= 5:
        rate = sum(1 for r in log if r.get("ok")) / calls
        w = min(1.0, calls / 30)      # 用得越多越信实测
        s += w * max(-0.35, min(0.1, (rate - 0.85) * 0.9))
    judged = rec.get("judged") or {}
    bad, good = int(judged.get("bad") or 0), int(judged.get("good") or 0)
    if bad:
        s -= min(0.3, 0.1 * bad) * (1 - min(0.6, good / max(1, bad + good)))
    if rec.get("tools") is False:
        s -= 0.15                     # 不会用工具：做事基本靠不住
    if rec.get("sticky"):
        s -= 0.3                      # Key 不对 / 没额度 / 下架：现在就用不了
    return round(max(0.0, min(1.0, s)), 3)


def tier(rec: dict | None, model: str) -> str:
    s = score(rec, model)
    if rec:
        log = [r for r in rec.get("log") or [] if not r.get("probe")][-20:]
        if len(log) >= 8 and sum(1 for r in log if r.get("ok")) / len(log) < 0.6:
            return WEAK                # 最近老失败：不管名字多强，先往后放
    return STRONG if s >= 0.65 else WEAK if s < 0.4 else MID


def of_client(client: Any, health=None) -> tuple[str, float]:
    """一个模型客户端是哪一档、几分。认不出来（测试里的假客户端、本机模型没有记录）→ (mid, 0.55)。"""
    st = getattr(client, "settings", None)
    model = str(getattr(st, "model", "") or "")
    if not model:
        return MID, 0.55
    rec = None
    if health is not None and getattr(st, "base_url", None):
        try:
            from ..api_health import key_of
            rec = health.data.get(key_of(st.base_url, model))
        except Exception:  # noqa: BLE001
            rec = None
    return tier(rec, model), score(rec, model)

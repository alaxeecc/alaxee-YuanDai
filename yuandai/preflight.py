"""开工前预检（顶级 Agent 第 5 条，方案 5.2）：一条赚钱路子动手前，先把几道硬坎查清楚，过不去就不做。

为什么：`PLAN_2026-12.md` 里那几次 130 步、116 步的失败，都是做了很久才发现“只能在手机 App 上做”“要刷脸”
“测试通道下线了”“钱进不了国内”。`money/routes.yaml` 里一直有一句“动手前第一步去官方页面核实，任何一条过不去就停掉”，
但那只是一段文字，没有东西逼着做、也没有地方记查到了什么。

现在：
- 每个项目（调研项目除外）有一份预检，六条（ITEMS），每条写结果和看到的原文 / 网址：
  ok 没问题 / him 要他做一次（注册、实名、绑收款）/ no 过不去 / unknown 官方页面没写、查不到。
- 还没做预检：项目提示里放在最前面，这次先做这个；venture_ask（找他注册、花钱……）先不让用——没查清楚就让他去注册，
  最后发现路子不通，白折腾他一趟。
- 有一条 no：程序直接把项目停了（`Ventures.finish(stop)`），告诉他哪条过不去、证据是什么。她查错了他说“继续”就接着做。
- 全过了：项目提示里留一行“预检过了”，unknown 的那几条列出来，做的时候顺手确认。
"""
from __future__ import annotations

import time

ITEMS = [
    ("web", "网页上能做完", "注册、干活、交付、收钱，整个流程都能在电脑网页上做，不是只能在手机 App / 小程序里"),
    ("identity", "实名和门槛", "要不要实名、刷脸、等级、作品数、几年经验、考试；要实名的，他做一次能不能过"),
    ("cooldown", "冷却和锁定", "审核要多久、新号限制、交易冷却、提现锁定期"),
    ("legal", "合法守规矩", "合法；平台规则允不允许这样做（AI 生成、代做、搬运、批量）"),
    ("support", "要不要一直守着", "要不要随时回客服 / 买家消息、视频通话、限时响应"),
    ("payout", "钱能到他国内的账户", "用什么收钱（PayPal、Payoneer、支付宝、国内银行卡）、起提金额、手续费"),
]
KEYS = [k for k, _n, _h in ITEMS]
NAMES = {k: n for k, n, _h in ITEMS}
OK, HIM, NO, UNKNOWN = "ok", "him", "no", "unknown"
RESULT_TEXT = {OK: "没问题", HIM: "要他做一次", NO: "过不去", UNKNOWN: "没查到"}
MIN_EVIDENCE = 6          # 证据至少几个字（“没问题”这种不算证据）


def needed(v: dict) -> bool:
    """这个项目要不要预检：调研项目不用（它本来就是在比较路子）。"""
    return v.get("kind") != "research"


def state(v: dict) -> str:
    """"" 不用 / "todo" 还没做 / "passed" 过了 / "failed" 有过不去的。"""
    if not needed(v):
        return ""
    pf = v.get("preflight") or {}
    items = pf.get("items") or {}
    if not items:
        return "todo"
    return "failed" if any(x.get("result") == NO for x in items.values()) else "passed"


def check(items) -> tuple[dict, str]:
    """她交上来的六条 → ({key: {"result", "evidence"}}, 错误)。少一条、结果不认识、没写证据都不收。"""
    if isinstance(items, dict):
        items = [{"item": k, **(x if isinstance(x, dict) else {"result": x})} for k, x in items.items()]
    if not isinstance(items, list):
        return {}, "错误：items 要是列表，每项 {item, result, evidence}"
    got: dict = {}
    for x in items:
        if not isinstance(x, dict):
            continue
        key = str(x.get("item") or "").strip().lower()
        if key not in NAMES:
            return {}, f"错误：item “{key}” 不认识，只能是 {'、'.join(KEYS)}"
        result = str(x.get("result") or "").strip().lower()
        if result not in RESULT_TEXT:
            return {}, f"错误：{key} 的 result “{result}” 不认识，只能是 ok / him / no / unknown"
        evidence = str(x.get("evidence") or "").strip()[:400]
        if len(evidence) < MIN_EVIDENCE:
            return {}, f"错误：{key}（{NAMES[key]}）要写证据：官方页面上的原话或网址；查不到就写在哪里找过"
        got[key] = {"result": result, "evidence": evidence}
    missing = [k for k in KEYS if k not in got]
    if missing:
        return {}, "错误：六条都要查，还差：" + "、".join(f"{k}（{NAMES[k]}）" for k in missing)
    return got, ""


def record(v: dict, items: dict, now: float | None = None) -> None:
    v["preflight"] = {"t": round(now if now is not None else time.time(), 1), "items": items}


def failed_items(v: dict) -> list[tuple[str, dict]]:
    items = (v.get("preflight") or {}).get("items") or {}
    return [(k, items[k]) for k in KEYS if items.get(k, {}).get("result") == NO]


def todo_text() -> str:
    lines = ["## 开工前预检（还没做，这次先做这个）",
             "动手之前先去官方页面（帮助中心、规则、收款说明）把这六条查清楚，用 venture_preflight 记下每条的结果和看到的原文 / 网址。"
             "以前好几次做了一百多步才发现只能在手机上做、要刷脸、钱进不了国内——这一步就是为了别再这样。",
             "结果：ok 没问题 / him 要他做一次（注册、实名、绑收款）/ no 过不去 / unknown 官方没写、查不到（写在哪里找过）。"
             "有一条 no，程序会把这个项目停下并告诉他；查清楚之前别找他注册、别花钱。"]
    lines += [f"- {k}（{n}）：{h}" for k, n, h in ITEMS]
    return "\n".join(lines)


def brief_text(v: dict) -> str:
    """放进项目提示里的那一段（不用预检的项目：空）。"""
    s = state(v)
    if not s:
        return ""
    if s == "todo":
        return todo_text()
    items = v["preflight"]["items"]
    if s == "failed":
        bad = "；".join(f"{NAMES[k]}：{x['evidence']}" for k, x in failed_items(v))
        return ("## 开工前预检：有过不去的（" + bad + "）\n"
                "他看过还是让你接着做：先确认那一条现在是不是还过不去（规则可能变了、可能是你当时看错了），"
                "过得去就用 venture_preflight 重新记一遍；还是过不去就告诉他做不了（venture_finish）。")
    him = [NAMES[k] for k in KEYS if items[k]["result"] == HIM]
    unknown = [NAMES[k] for k in KEYS if items[k]["result"] == UNKNOWN]
    line = "## 开工前预检：过了"
    if him:
        line += "。要他做一次的：" + "、".join(him)
    if unknown:
        line += "。当时没查到、做的时候顺手确认：" + "、".join(unknown)
    return line


def stop_reason(v: dict) -> str:
    return "开工前预检没过：" + "；".join(f"{NAMES[k]}——{x['evidence']}" for k, x in failed_items(v))[:380]


def tool_spec() -> dict:
    return {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "description": "六条都要写：" + "；".join(f"{k}={n}" for k, n, _h in ITEMS),
                "items": {"type": "object", "properties": {
                    "item": {"type": "string", "enum": KEYS},
                    "result": {"type": "string", "enum": list(RESULT_TEXT)},
                    "evidence": {"type": "string", "description": "官方页面上的原话或网址；查不到写在哪里找过"},
                }, "required": ["item", "result", "evidence"]},
            },
        },
        "required": ["items"],
    }


__all__ = ["ITEMS", "KEYS", "state", "check", "record", "brief_text", "stop_reason", "tool_spec", "needed"]

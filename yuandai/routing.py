"""按任务选模型：日常对话、复杂任务、后台的事各用一个模型，出错时自动换下一个。

- 日常对话：设置页最上面选的模型（原来的那个）。和你聊天、简单的事都用它。
- 复杂任务：她判断这是多步骤任务（开始列计划，update_plan），或者检查员说做得不对时，
  这个任务剩下的部分换成它（agent.py 的 _escalate）。检查员也用它（用户选的“用强模型检查”）。
- 后台的事：她自己过日子（life.py）、整理记忆（memory_keeper.py）。这些晚几分钟也没关系，适合放免费模型。
- 备用：最好是免费的（本机模型以外的，例如智谱的 glm-4.7-flash）。本机模型把显卡让给 UE、
  或这个月的预算用完时（usage.py 的 Gate），就轮到它。
- 看图：他发来图片、她要看工具返回的截图时用（vision.py）。日常模型不会看图（例如 DeepSeek）就在这里选一个会看图的；
  没设置就试日常模型。只用来看图，不参与上面的“出错自动换”。
- 出错自动换：选的模型连不上、限流（重试完仍然 429）、服务出错，或者按省钱的规矩这次不能用（usage.Gate），
  就换下一个能用的，并告诉界面换成了哪个。
  顺序：日常 → 复杂 → 后台 → 备用；复杂 → 日常 → 后台 → 备用；后台 → 备用 → 日常（后台的事不换到贵的复杂任务模型）。

设置存在 data/settings.local.yaml 的 routing 一节：{strong: {provider, model}, background: {...}, spare: {...}, verifier}。
服务和 Key 用“模型服务”里已有的那一套（同一家服务只填一次 Key）。没设置的那一栏就用日常对话的模型。
"""
from __future__ import annotations

import re

import dataclasses
import json
from typing import Any

from .providers import get_provider

ROLES = {"strong": "复杂任务", "background": "后台的事", "spare": "备用", "vision": "看图"}
VERIFIERS = ("strong", "main")


def resolve(local: dict | None, env: dict[str, str], customs: list[dict] | None = None) -> dict:
    """settings.local.yaml 的 routing → {strong: {...}, background: {...}, verifier}。每栏 enabled=False 时用日常模型。"""
    raw = (local or {}).get("routing") if isinstance((local or {}).get("routing"), dict) else {}
    out: dict[str, Any] = {}
    for role in ROLES:
        r = raw.get(role) if isinstance(raw.get(role), dict) else {}
        pid, model = str(r.get("provider") or "").strip(), str(r.get("model") or "").strip()
        entry = {"provider": pid, "model": model, "enabled": False, "problem": "", "name": "", "base_url": "",
                 "api_key": "", "key_env": ""}
        if not pid or pid == "off":
            entry["problem"] = "没有设置，用日常对话的模型"
        else:
            p = get_provider(pid, customs or [])
            if p is None:
                entry["problem"] = "这个服务已经被删除了，请重新选"
            else:
                key = (env.get(p["key_env"], "") or "").strip() if p.get("key_env") else ""
                entry.update(name=p["name"], base_url=str(p["base_url"]).rstrip("/"), api_key=key,
                             key_env=p.get("key_env", ""))
                if not model:
                    entry["problem"] = "还没选模型"
                elif p.get("needs_key") and not key:
                    entry["problem"] = f"还没有填「{p['name']}」的 Key"
                else:
                    entry["enabled"] = True
        out[role] = entry
    v = str(raw.get("verifier") or "strong")
    out["verifier"] = v if v in VERIFIERS else "strong"
    out["candidates"] = _candidates(local or {}, env, customs or [])
    return out


def _candidates(local: dict, env: dict[str, str], customs: list[dict]) -> list[dict]:
    """他用过的模型（设置里“最近用过”）：要紧 / 复杂的事可以从里面挑一个更强的（router/pick.py 决定挑不挑）。
    只要地址、Key 齐全的；和日常模型同一个的不要。"""
    main = (local.get("model") or {}) if isinstance(local.get("model"), dict) else {}
    out, seen = [], {(str(main.get("base_url") or "").rstrip("/"), str(main.get("model") or ""))}
    for r in local.get("recent") or []:
        if not isinstance(r, dict) or not r.get("provider") or not r.get("model"):
            continue
        p = get_provider(str(r["provider"]), customs)
        if p is None:
            continue
        key = (env.get(p["key_env"], "") or "").strip() if p.get("key_env") else ""
        url = str(r.get("base_url") or p.get("base_url") or "").rstrip("/")
        if not url or (p.get("needs_key") and not key) or (url, str(r["model"])) in seen:
            continue
        seen.add((url, str(r["model"])))
        out.append({"provider": str(r["provider"]), "model": str(r["model"]), "base_url": url, "api_key": key})
    return out[:8]


def settings_for(base, route: dict):
    """日常设置的一份拷贝，换成这一栏的地址、模型和 Key。"""
    return dataclasses.replace(base, base_url=route["base_url"], model=route["model"], api_key=route["api_key"])


def label_of(llm) -> str:
    return getattr(llm, "label", "") or getattr(getattr(llm, "settings", None), "model", "") or "模型"


def _brief(e: Exception) -> str:
    text = f"{type(e).__name__}: {e}"
    if "context size" in text or "context length" in text or "exceed_context" in text:
        return "话太长，放不下"
    if "reasoning_content" in text:
        return "要传回思考内容"
    for key, word in (("429", "限流"), ("RateLimit", "限流"), ("ConnectError", "连不上"), ("Timeout", "超时"),
                      ("401", "Key 不对"), ("403", "没有权限"), ("50", "服务出错")):
        if key in text:
            return word
    try:                                                   # 别的错：按 api_health 认得的种类说（模型名不对、不会用工具…）
        from . import api_health
        word = api_health.KINDS.get(api_health.classify(text), ("出错",))[0]
    except Exception:  # noqa: BLE001
        word = "出错"
    if word != "出错":
        return word
    m = re.search(r"返回 (\d{3})", text)
    return f"出错 {m.group(1)}" if m else "出错"


def _key(label: str, client) -> tuple:
    st = getattr(client, "settings", None)
    return (str(getattr(st, "base_url", id(client)) or "").rstrip("/"), getattr(st, "model", label))


def _uniq(chain: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    seen, uniq = set(), []
    for label, client in chain:
        k = _key(label, client)
        if client is not None and k not in seen:
            seen.add(k)
            uniq.append((label, client))
    return uniq


class RoutedLLM:
    """按顺序试几个模型：第一个用不了就换下一个。notice 里记着这次换了什么（界面显示一次后清掉）。

    gate（usage.Gate）：每试一个之前问一次能不能用（预算、显卡让给 UE）；kind = main / strong / background。"""

    def __init__(self, chain: list[tuple[str, Any]], gate=None, kind: str = "main", extra=None):
        self.gate, self.kind = gate, kind
        # extra() → 免费模型池里现在能用的（free_pool.py），每次问的时候接在自己选的几个后面
        self.extra = extra
        self.chain = _uniq(chain)
        self.notice = ""
        self.used = self.chain[0][0] if self.chain else ""

    @property
    def label(self) -> str:
        return self.chain[0][0] if self.chain else ""

    @property
    def settings(self):
        return getattr(self.chain[0][1], "settings", None) if self.chain else None

    @property
    def on_wait(self):
        return getattr(self.chain[0][1], "on_wait", None) if self.chain else None

    @on_wait.setter
    def on_wait(self, fn) -> None:
        for _, c in self.chain:
            if hasattr(c, "on_wait"):
                c.on_wait = fn

    def take_notice(self) -> str:
        n, self.notice = self.notice, ""
        return n

    def chat(self, messages: list[dict], tools: list[dict] | None = None, on_text=None,
             on_reasoning=None, on_alive=None) -> dict:
        from . import api_health
        from .models import StreamAbandoned, chat_with
        from .usage import Blocked
        first: Exception | None = None
        reasons, blocked, later = [], [], []
        said = {"any": False}
        health = api_health.get_health()
        chars = 0
        if health is not None:
            try:
                chars = len(json.dumps(messages, ensure_ascii=False))
            except (TypeError, ValueError):
                chars = 0

        draft = bool(getattr(on_text, "draft", False))   # 只是界面上的草稿：显示过也能换下一个模型

        def relay(text: str) -> None:
            if not draft:
                said["any"] = True
            on_text(text)
        if draft:
            relay.draft = True                            # type: ignore[attr-defined]

        def attempt(client, more: bool):
            if draft and getattr(on_text, "reset", None) is not None:
                on_text.reset()                           # 换了一个模型从头写：上一个写了一半的草稿清掉
            return api_health.with_spare(more, lambda: chat_with(
                client, messages, tools, relay if on_text is not None else None,
                on_reasoning=on_reasoning, on_alive=on_alive))

        chain = self.chain
        if self.extra is not None:
            try:
                chain = _uniq(list(self.chain) + list(self.extra() or []))
            except Exception:  # noqa: BLE001 — 池子出错不影响自己选的那几个
                chain = self.chain
        chain, weak = _weak_last(chain, health)
        n = len(chain)
        for i, (label, client) in enumerate(chain):
            why = self.gate.check(self.kind, client) if self.gate is not None else ""
            if why:
                blocked.append(f"{label}：{why}")
                reasons.append(f"{label}（{why}）")
                continue
            st = getattr(client, "settings", None)
            # 刚失败过、短时间内肯定还会失败的（今天的免费次数用完、刚被限流、Key 不对、话太长它收不下……）：先跳过，
            # 都不行再回头试它（api_health.py）
            skip = health.skip_reason(st.base_url, st.model, chars, bool(tools), getattr(st, "api_key", "")) \
                if health is not None and st is not None and getattr(st, "base_url", None) and n > 1 else ""
            if skip:
                later.append((label, client))
                reasons.append(f"{label}（{skip}）")
                continue
            try:
                resp = attempt(client, i < n - 1 or bool(later))
            except Exception as e:  # noqa: BLE001 — 换下一个；都不行再把第一个错误报给用户
                # 已经说出去一部分了：换模型会从头再说一遍，直接报错；这一步已经不要了：也别再换下一个
                if said["any"] or isinstance(e, StreamAbandoned):
                    raise
                first = first or e
                reasons.append(f"{label}（{_brief(e)}）")
                continue
            if i > 0 or reasons:
                self.notice = f"{'、'.join(reasons)}暂时用不了，这次换成 {label}"
            self.used = label
            return _mark(resp, label, label in weak, client)
        for j, (label, client) in enumerate(later):          # 别的都不行：跳过的也试一下，总比直接报错好
            try:
                resp = attempt(client, j < len(later) - 1)
            except Exception as e:  # noqa: BLE001
                if said["any"] or isinstance(e, StreamAbandoned):
                    raise
                first = first or e
                continue
            self.notice = f"别的都用不了，这次还是用了 {label}"
            self.used = label
            return _mark(resp, label, label in weak, client)
        if first is None:
            raise Blocked("现在没有能用的模型。" + "；".join(blocked) + "。可以在 设置 → 按任务选模型 里加一个免费的「备用」"
                          "模型（例如智谱的 glm-4.7-flash），或在 设置 → 花费 里调预算。")
        raise first


def _weak_last(chain: list[tuple[str, Any]], health) -> tuple[list[tuple[str, Any]], set[str]]:
    """能力弱的往后放（12-05 他：“能力太差的就尽量不要去调用它，优先级往后放”；router/rank.py 算哪个弱）。
    他排在第一个的不动（那是他自己选的）；后面的按原顺序，先强的、一般的，弱的排到最后。"""
    if len(chain) < 3 or health is None:
        return chain, set()
    from .router import rank
    weak = {label for label, c in chain[1:] if rank.of_client(c, health)[0] == rank.WEAK}
    if not weak:
        return chain, weak
    return [chain[0]] + [x for x in chain[1:] if x[0] not in weak] + [x for x in chain[1:] if x[0] in weak], weak


def _mark(resp: Any, label: str, weak: bool, client: Any = None) -> Any:
    """回答上记着这次是哪个答的（agent 记进 model.responded；magpie 说的真实模型 models.served_by 已经放进去了）。"""
    if not isinstance(resp, dict):
        return resp
    route = dict(resp.get("_route") or {}, used=label)
    st = getattr(client, "settings", None)
    if st is not None and getattr(st, "model", None):
        route["base_url"], route["model"] = str(getattr(st, "base_url", "") or ""), str(st.model)
    if weak:
        route["weak"] = True
    return dict(resp, _route=route)


def build(settings, main_client, client_factory, gate=None, pool=None) -> dict:
    """按设置组装：{"main": 日常（带后备）, "strong": 复杂任务或 None, "background": 后台, "verify": 检查员或 None,
    "vision": 看图或 None}。

    client_factory(settings) → 一个模型客户端（测试里换成假的）。gate：省钱的规矩（usage.Gate），没有就不管。
    pool() → 免费模型池里现在能用的 [(名字, 客户端)]（free_pool.py），接在日常、复杂任务、后台后面；None = 不接。"""
    routes = getattr(settings, "routes", None) or {}
    main_label = settings.model or "日常模型"
    clients = {"main": (main_label, main_client)}
    for role in ROLES:
        r = routes.get(role) or {}
        if r.get("enabled"):
            clients[role] = (r["model"], client_factory(settings_for(settings, r)))
    has = clients.keys()

    def chain(order, kind):
        return RoutedLLM([clients[k] for k in order if k in has], gate=gate, kind=kind, extra=pool)
    main = chain(("main", "strong", "background", "spare"), "main") \
        if len(has) > 1 or gate is not None or pool is not None else main_client
    strong = chain(("strong", "main", "background", "spare"), "strong") if "strong" in has else None
    # 没设后台、也没设备用：None（用的地方自己拿日常模型并接上免费池，见 server.background_llm）
    background = chain(("background", "spare", "main"), "background") if has & {"background", "spare"} else None
    verify = strong if strong is not None and routes.get("verifier", "strong") == "strong" else None
    # 看图：他发的图是要马上回答的事，按日常对话守省钱的规矩
    vision = RoutedLLM([clients["vision"]], gate=gate, kind="main") if "vision" in has else None
    if isinstance(main, RoutedLLM) and routes.get("candidates"):
        made: list = []

        def candidates() -> list:            # 用到时才建（大多数话用不到）
            if not made:
                made.extend((r["model"], client_factory(settings_for(settings, r))) for r in routes["candidates"])
            return made
        main.candidates = candidates
    return {"main": main, "strong": strong, "background": background, "verify": verify, "vision": vision}

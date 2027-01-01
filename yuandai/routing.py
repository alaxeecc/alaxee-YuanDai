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
（12-02 起 routing 一节没有界面、不生效，config.drop_hidden 会删掉它。）

12-07 路由第 2–4 次（docs/PLAN_ROUTER.md，“像 magpie 那样丝滑、无感”）：
- 模型组（router/groups.py）：日常对话可以选一个组（settings.local.yaml 的 model_groups + main_group），
  五种路由方式（router/order.py）：按顺序 / 轮流 / 最快 / 最便宜 / 按比例。
- 一段对话粘住同一个模型 5 分钟（缓存热、口气不变）；首字守护（router/guard.py）：还没出字就超过平时 3 倍，悄悄换下一个。
- 写到一半断了：交给同一个（云端）或下一个接着写（router/resume.py）。
- 换模型不打扰：不再在对话里冒“××暂时用不了，这次换成××”，回答下面那行本来就写着谁答的；
  只有要他动手的（Key 不对、没权限、没余额、模型下架了）才说一句。每次经过记在“最近 50 次”（router/log.py）。
- 自动成组：同一个模型别家也有，接在它后面（router/groups.Twins）。
"""
from __future__ import annotations

import re

import dataclasses
import json
from typing import Any

from .providers import get_provider

ROLES = {"strong": "复杂任务", "background": "后台的事", "spare": "备用", "vision": "看图"}
VERIFIERS = ("strong", "main")


def entry_of(pid: str, model: str, env: dict[str, str], customs: list[dict] | None = None) -> dict:
    """一栏（或组里的一个）：服务 + 模型 → 地址、Key、能不能用、为什么不能用。"""
    pid, model = str(pid or "").strip(), str(model or "").strip()
    entry = {"provider": pid, "model": model, "enabled": False, "problem": "", "name": "", "base_url": "",
             "api_key": "", "key_env": ""}
    if not pid or pid == "off":
        entry["problem"] = "没有设置，用日常对话的模型"
        return entry
    p = get_provider(pid, customs or [])
    if p is None:
        entry["problem"] = "这个服务已经被删除了，请重新选"
        return entry
    key = (env.get(p["key_env"], "") or "").strip() if p.get("key_env") else ""
    entry.update(name=p["name"], base_url=str(p["base_url"]).rstrip("/"), api_key=key, key_env=p.get("key_env", ""))
    if not model:
        entry["problem"] = "还没选模型"
    elif p.get("needs_key") and not key:
        entry["problem"] = f"还没有填「{p['name']}」的 Key"
    else:
        entry["enabled"] = True
    return entry


def resolve(local: dict | None, env: dict[str, str], customs: list[dict] | None = None) -> dict:
    """settings.local.yaml 的 routing → {strong: {...}, background: {...}, verifier}。每栏 enabled=False 时用日常模型。
    还有 groups（model_groups，router/groups.py）和 main_group（日常对话用的是哪个组；空 = 单个模型）。"""
    from .router import groups as groups_mod
    raw = (local or {}).get("routing") if isinstance((local or {}).get("routing"), dict) else {}
    out: dict[str, Any] = {}
    for role in ROLES:
        r = raw.get(role) if isinstance(raw.get(role), dict) else {}
        out[role] = entry_of(r.get("provider"), r.get("model"), env, customs)
    v = str(raw.get("verifier") or "strong")
    out["verifier"] = v if v in VERIFIERS else "strong"
    out["candidates"] = _candidates(local or {}, env, customs or [])
    out["groups"] = groups_mod.resolve(local or {}, env, customs or [], entry_of)
    main_group = str((local or {}).get("main_group") or "")
    out["main_group"] = main_group if any(g["id"] == main_group for g in out["groups"]) else ""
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
    """按顺序试几个模型：第一个用不了就换下一个（12-07 起悄悄换，见文件开头）。

    gate（usage.Gate）：每试一个之前问一次能不能用（预算、显卡让给 UE）；kind = main / strong / background。
    group：日常对话选的是一个组时 {name, mode, size, weights}——chain 的前 size 个是组里的，按路由方式排先后。
    twins：自动成组（router/groups.Twins），别家的同一个模型接在它后面。
    notice：要他动手的那种（Key 不对、没权限……），界面显示一次后清掉；switched：每次换了模型的经过（只记进任务记录）。"""

    def __init__(self, chain: list[tuple[str, Any]], gate=None, kind: str = "main", extra=None, group: dict | None = None,
                 twins=None):
        from .router import order
        self.gate, self.kind = gate, kind
        # extra() → 免费模型池里现在能用的（free_pool.py），每次问的时候接在自己选的几个后面
        self.extra = extra
        self.chain = _uniq(chain)
        self.group = dict(group or {})
        self.arranger = order.Arranger(self.group.get("mode", order.ORDER), self.group.get("weights")) \
            if self.group.get("size") else None
        self.twins = twins
        self.warm = order.Warm()
        self.notice = ""
        self.switched = ""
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

    def take_switched(self) -> str:
        n, self.switched = self.switched, ""
        return n

    # ------------------------------------------------------------ 这次的先后
    def _arrange(self, health, scope: str) -> tuple[list[tuple[str, Any]], str, set[str]]:
        from .router import order
        base, why = list(self.chain), ""
        size = int(self.group.get("size") or 0)
        warm = self.warm.get(scope)
        # 这段对话刚用过组里的某个：直接用它，不去动轮流 / 按比例的计数（不然下一段对话会跳过一个）
        held = warm is not None and any(order.key_of_client(lb, c) == warm for lb, c in base[:size])
        if self.arranger is not None and size > 1 and not held:
            head, why = self.arranger.arrange(base[:size], health)
            base = head + base[size:]
        if self.twins is not None:
            out = []
            for label, client in base:
                out.append((label, client))
                try:
                    out += self.twins.of(client)
                except Exception:  # noqa: BLE001 — 找不到别家的不影响
                    pass
            base = out
        if self.extra is not None:
            try:
                base += list(self.extra() or [])
            except Exception:  # noqa: BLE001 — 池子出错不影响自己选的那几个
                pass
        chain, weak = _weak_last(_uniq(base), health)
        if warm is not None:
            idx = next((i for i, (lb, c) in enumerate(chain) if order.key_of_client(lb, c) == warm), -1)
            if idx > 0:
                chain = [chain[idx]] + chain[:idx] + chain[idx + 1:]
            if idx >= 0:
                why = f"这段对话 {max(1, int(self.warm.ago(scope)))} 秒前刚用它答过（缓存还热）"
        return chain, why, weak

    # ------------------------------------------------------------ 问
    def chat(self, messages: list[dict], tools: list[dict] | None = None, on_text=None,
             on_reasoning=None, on_alive=None) -> dict:
        from . import api_health
        from .models import StreamAbandoned, chat_with, partial_of
        from .router import guard, order, resume as resume_mod
        from .router.log import Trace, get_log
        from .usage import Blocked
        # These fields describe this request's outcome.  Clear them before
        # arranging the chain so a failed request cannot expose the previous
        # successful model or fallback notice to the next request.
        self.used = ""
        self.switched = ""
        self.notice = ""
        health = api_health.get_health()
        chars = 0
        if health is not None:
            try:
                chars = len(json.dumps(messages, ensure_ascii=False))
            except (TypeError, ValueError):
                chars = 0
        draft = bool(getattr(on_text, "draft", False))   # 只是界面上的草稿：显示过也能换下一个模型
        streaming = on_text is not None or on_reasoning is not None or on_alive is not None
        scope = order.current_scope() if self.kind != "background" else ""
        chain, why, weak = self._arrange(health, scope)
        own = {label for label, _ in self.chain}
        trace = Trace(self.kind, str(self.group.get("name") or ""), str(self.group.get("mode") or ""))
        trace.why(why)
        said = {"any": False}
        state: dict[str, Any] = {"resume": None, "asked": 0, "late": 0}
        first: Exception | None = None
        blocked: list[str] = []
        switches: list[str] = []
        needs_him: list[str] = []

        def relay_to(target):
            def relay(text: str) -> None:
                if not draft:
                    said["any"] = True
                target(text)
            if draft:
                relay.draft = True                        # type: ignore[attr-defined]
            return relay

        def attempt(client, more: bool):
            if state["asked"] and on_alive is not None:
                on_alive()                                # 他已经点了停：别再去问下一个（agent 的回调这时会抛 StreamAbandoned）
            state["asked"] += 1
            before = state["resume"]
            msgs = messages if before is None else resume_mod.messages_for(messages, before)
            joiner = resume_mod.Joiner(before, on_text) if before is not None and on_text is not None else None
            if before is None and draft and getattr(on_text, "reset", None) is not None:
                on_text.reset()                           # 换了一个模型从头写：上一个写了一半的草稿清掉
            text_cb = relay_to(joiner.feed if joiner is not None else on_text) if on_text is not None else None
            limit = guard.limit_for(client, health, chars) if more and streaming else None
            if limit is None:
                resp = api_health.with_spare(more, lambda: chat_with(
                    client, msgs, tools, text_cb, on_reasoning=on_reasoning, on_alive=on_alive))
            else:
                ticket = guard.Ticket()
                resp = guard.run(lambda: api_health.with_spare(more, lambda: chat_with(
                    client, msgs, tools, ticket.wrap(text_cb), on_reasoning=ticket.wrap(on_reasoning),
                    on_alive=ticket.wrap(on_alive))), limit[0], limit[1], ticket)
            if joiner is not None:
                joiner.end()
            if before is not None and isinstance(resp, dict):
                resp = dict(resp, content=resume_mod.join(before, resp.get("content")),
                            _route=dict(resp.get("_route") or {}, continued=True))
            return resp

        def sticky_word(label: str, client, text: str = "") -> str:
            """要他动手的毛病（Key 不对、没权限、没余额、下架了）→ 一句白话；别的 → 空。只管他自己选的。"""
            if label not in own:
                return ""
            kind = api_health.classify(text) if text else ""
            if not text and health is not None:
                st = getattr(client, "settings", None)
                rec = health.data.get(api_health.key_of(getattr(st, "base_url", ""), getattr(st, "model", ""))) \
                    if st is not None else None
                kind = ((rec or {}).get("cool") or {}).get("kind", "")
            if kind not in api_health.STICKY:
                return ""
            word, _why, how = api_health.KINDS.get(kind, api_health.KINDS["other"])
            return f"{label}：{word}。{how}"

        def finish(label: str, client, resp):
            if switches:
                self.switched = f"{'、'.join(switches)}，这次用 {label} 答的"
            if needs_him:
                self.notice = f"{needs_him[0]}（这次换成 {label} 答的）"
            self.used = label
            if label not in weak:
                self.warm.note(scope, order.key_of_client(label, client))
            trace.add(label, "答了" + ("（接着前面写的）" if state["resume"] is not None else ""), ok=True)
            out = _mark(resp, label, label in weak, client, group=str(self.group.get("name") or ""),
                        tries=state["asked"], late=state["late"])
            log = get_log()
            if log is not None:
                log.add(trace.done(label, out.get("_route") if isinstance(out, dict) else None))
            return out

        def give_up(why_text: str) -> None:
            log = get_log()
            if log is not None:
                log.add(trace.done(error=why_text))

        todo = list(chain)
        later: list[tuple[str, Any]] = []
        retried: set[tuple] = set()
        later_phase = False
        i = 0
        n = len(chain)
        while True:
            if i >= len(todo):
                if later and not later_phase:       # 别的都不行：跳过的也试一下，总比直接报错好
                    later_phase = True
                    todo.extend(later)
                    later = []
                    continue
                break
            label, client = todo[i]
            i += 1
            if not later_phase:
                why_not = self.gate.check(self.kind, client) if self.gate is not None else ""
                if why_not:
                    blocked.append(f"{label}：{why_not}")
                    switches.append(f"{label}（{why_not}）")
                    trace.add(label, f"跳过：{why_not}")
                    continue
                st = getattr(client, "settings", None)
                # 刚失败过、短时间内肯定还会失败的（今天的免费次数用完、刚被限流、Key 不对、话太长它收不下……）：先跳过，
                # 都不行再回头试它（api_health.py）
                skip = health.skip_reason(st.base_url, st.model, chars, bool(tools), getattr(st, "api_key", "")) \
                    if health is not None and st is not None and getattr(st, "base_url", None) and n > 1 else ""
                if skip:
                    later.append((label, client))
                    switches.append(f"{label}（{skip}）")
                    trace.add(label, f"先跳过：{skip}")
                    word = sticky_word(label, client)
                    if word:
                        needs_him.append(word)
                    continue
            more = i < len(todo) or bool(later)
            try:
                resp = attempt(client, more)
            except StreamAbandoned:
                give_up("停下了")
                raise
            except Exception as e:  # noqa: BLE001 — 换下一个；都不行再把第一个错误报给用户
                brief = _brief(e)
                if isinstance(e, guard.FirstTokenLate):
                    state["late"] += 1
                    brief = f"首字等了 {e.waited:.0f} 秒还没出" + (f"（平时约 {e.usual:.0f} 秒）" if e.usual else "")
                    _record_late(health, client, e, chars, bool(tools))
                first = first or e
                part = partial_of(e)
                if state["resume"] is not None and part and part.get("text") and not part.get("calls"):
                    state["resume"] = resume_mod.join(state["resume"], part["text"])   # 接着写的那个也断了：写出来的也留着
                elif state["resume"] is None and resume_mod.can_resume(part):
                    state["resume"] = part["text"]
                if state["resume"] is not None:          # 在接着写：换谁都接着前面写的字往下写
                    key = _key(label, client)
                    if part and key not in retried and not order.is_local(client):
                        retried.add(key)
                        todo.insert(i, (label, client))   # 云端的先让它自己接着写一次（缓存热、口气一样）
                    switches.append(f"{label}（写到一半断了，接着写）" if part else f"{label}（{brief}）")
                    trace.add(label, "写到一半断了，接着写" if part else brief)
                    continue
                if said["any"]:
                    give_up(brief)
                    raise                               # 已经说出去一部分了、又接不上：从头再说会重复，报错
                word = sticky_word(label, client, f"{type(e).__name__}: {e}")
                if word:
                    needs_him.append(word)
                switches.append(f"{label}（{brief}）")
                trace.add(label, brief)
                continue
            return finish(label, client, resp)
        give_up(_brief(first) if first else "没有能用的模型")
        if first is None:
            raise Blocked("现在没有能用的模型。" + "；".join(blocked) + "。可以在 设置 → 模型组 里建一个组，"
                          "放进几个免费的备用模型（例如智谱的 glm-4.7-flash），一个用不了她会换下一个。")
        raise first


def _record_late(health, client, e, chars: int, tools: bool) -> None:
    """首字守护换掉的：记一笔“超时”（api_health 会让它歇一分钟，连着慢就歇更久），能力分里的成功率也算上。"""
    st = getattr(client, "settings", None)
    if health is None or st is None or not getattr(st, "base_url", None):
        return
    try:
        health.record(st.base_url, st.model, False, str(e), e.waited * 1000, chars, tools, api_key=getattr(st, "api_key", ""))
    except Exception:  # noqa: BLE001
        pass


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


def _mark(resp: Any, label: str, weak: bool, client: Any = None, group: str = "", tries: int = 1, late: int = 0) -> Any:
    """回答上记着这次是哪个答的（agent 记进 model.responded；magpie 说的真实模型 models.served_by 已经放进去了）。
    group：日常对话用的组；tries：这次一共问了几个（换过模型就 > 1）；late：几个是首字守护换掉的。"""
    if not isinstance(resp, dict):
        return resp
    route = dict(resp.get("_route") or {}, used=label)
    st = getattr(client, "settings", None)
    if st is not None and getattr(st, "model", None):
        route["base_url"], route["model"] = str(getattr(st, "base_url", "") or ""), str(st.model)
    if weak:
        route["weak"] = True
    if group:
        route["group"] = group
    if tries > 1:
        route["tries"] = tries
    if late:
        route["late"] = late
    return dict(resp, _route=route)


def group_members(settings, main_client, client_factory) -> tuple[list[tuple[str, Any]], dict]:
    """日常对话选的组 → ([(名字, 客户端)], {name, mode, size, weights})；没选组 / 组里一个能用的都没有 → ([], {})。
    组里和日常设置同一个的（选组时日常设置就是组里的第一个）用同一个客户端。同名的（两家都有）名字后面带上是哪家的。"""
    routes = getattr(settings, "routes", None) or {}
    g = next((x for x in routes.get("groups") or [] if x.get("id") == routes.get("main_group")), None)
    if not g:
        return [], {}
    usable = [m for m in g.get("members") or [] if m.get("enabled")]
    names = [m["model"] for m in usable]
    mine = (str(getattr(settings, "base_url", "") or "").rstrip("/"), getattr(settings, "model", ""))
    out, weights = [], {}
    for m in usable:
        label = m["model"] if names.count(m["model"]) == 1 else f"{m['model']} · {m.get('name') or m['provider']}"
        same = (str(m.get("base_url") or "").rstrip("/"), m["model"]) == mine
        out.append((label, main_client if same else client_factory(settings_for(settings, m))))
        weights[label] = int(m.get("weight") or 1)
    if not out:
        return [], {}
    return out, {"name": g.get("name", ""), "mode": g.get("mode", "order"), "size": len(out), "weights": weights,
                 "id": g.get("id", "")}


def build(settings, main_client, client_factory, gate=None, pool=None, twins=None) -> dict:
    """按设置组装：{"main": 日常（带后备）, "strong": 复杂任务或 None, "background": 后台, "verify": 检查员或 None,
    "vision": 看图或 None}。

    client_factory(settings) → 一个模型客户端（测试里换成假的）。gate：省钱的规矩（usage.Gate），没有就不管。
    pool() → 免费模型池里现在能用的 [(名字, 客户端)]（free_pool.py），接在日常、复杂任务、后台后面；None = 不接。
    twins：自动成组（router/groups.Twins）；日常对话选了组时，组里的按路由方式排在最前。"""
    routes = getattr(settings, "routes", None) or {}
    main_label = settings.model or "日常模型"
    clients = {"main": (main_label, main_client)}
    for role in ROLES:
        r = routes.get(role) or {}
        if r.get("enabled"):
            clients[role] = (r["model"], client_factory(settings_for(settings, r)))
    has = clients.keys()
    members, group = group_members(settings, main_client, client_factory)

    def chain(order, kind):
        return RoutedLLM([clients[k] for k in order if k in has], gate=gate, kind=kind, extra=pool, twins=twins)
    if members:
        main = RoutedLLM(members + [clients[k] for k in ("strong", "background", "spare") if k in has],
                         gate=gate, kind="main", extra=pool, group=group, twins=twins)
    else:
        main = chain(("main", "strong", "background", "spare"), "main") \
            if len(has) > 1 or gate is not None or pool is not None or twins is not None else main_client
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

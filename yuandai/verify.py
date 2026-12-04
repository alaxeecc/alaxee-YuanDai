"""完成检查：模型说“做完了”不算数，要用证据核对。

两层检查：
1. 客观核对（不花钱，只要用过工具就做）：写过的文件现在是否真的存在、内容是否就是写入的内容；
   哪些工具调用失败了、失败后有没有成功重试；有没有中断后结果不明的调用。
2. 检查员（多一次模型调用，可在设置里关闭）：另起一个只看证据的“检查员”角色，
   对照用户要求、工具记录和最终回答，判断任务是否真的完成、回答是否有证据支撑。
   用的是同一个模型，但不带远黛的对话上下文，只看证据；以后可以换成单独的检查模型。

结论：pass（通过）/ fail（发现问题）/ unsure（无法确认）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .recall import RECALL_TOOL, grams, pieces

UNKNOWN_OUTCOME = "【结果不明】"

PASS, FAIL, UNSURE = "pass", "fail", "unsure"
VERDICT_TEXT = {PASS: "通过", FAIL: "发现问题", UNSURE: "无法确认"}

REVIEW_PROMPT = """你是远黛的独立检查员。远黛是用户的个人伙伴，刚刚为用户做完一个任务（她说话口语、随意，这是她的风格，不影响判断）。
你的工作：只根据下面给出的证据，判断远黛是否真的完成了用户的要求，以及最终回答是否有证据支撑。

判断规则：
- 用户要求的每一项都要核对。没做到、只做了一部分、或回答里有工具记录无法支撑的说法（编造），都算 fail。
- 远黛如实说明“做不到/找不到”并给出原因，且工具记录确实支持这一点，算 pass。
- 用户的问题本身是闲聊或不需要工具的，只要回答合理就算 pass。
- 证据不足以判断时，用 unsure，不要猜。
- 不要因为措辞、格式、详略扣分，只看是否完成、是否属实。
- 如果给了远黛自己整理的“要求清单”，逐条核对；但清单是她自己列的，可能漏项或理解偏了，一切以用户原话为准。
- 如果给了“技能规定的验收标准”，也逐条核对，没做到的写进 problems；和用户原话冲突时以用户为准。
- 远黛用 record_check 记的验收结果（过了 / 没过 / 验不了 + 她看到的原文）：对照它前面的工具结果核实，
  记“过了”但工具结果里看不到、或者对不上的，写进 problems；她自己记了“没过 / 验不了”又在回答里如实说了的，不算编造。

只输出一个 JSON 对象，不要输出其他文字：
{"verdict": "pass 或 fail 或 unsure", "reason": "一句话结论", "problems": ["具体问题，没有就留空列表"]}"""


def trace_from_messages(messages: list[dict]) -> list[dict]:
    """从消息列表还原工具调用记录：[{id, name, args, result}]（result 为 None 表示没有结果）。"""
    calls: list[dict] = []
    by_id: dict[str, dict] = {}
    for m in messages:
        if m.get("role") == "assistant":
            for tc in m.get("tool_calls") or []:
                fn = tc.get("function") or {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except (json.JSONDecodeError, TypeError):
                    args = {}
                item = {"id": tc.get("id", ""), "name": fn.get("name", ""),
                        "args": args if isinstance(args, dict) else {}, "result": None}
                calls.append(item)
                by_id[item["id"]] = item
        elif m.get("role") == "tool":
            item = by_id.get(m.get("tool_call_id", ""))
            if item is not None:
                item["result"] = m.get("content") or ""
    return calls


def _failed(result: str | None) -> bool:
    return result is None or result.startswith("错误") or result.startswith(UNKNOWN_OUTCOME)


def _read_any(p: Path) -> str:
    from .tools import read_text
    return read_text(p)[0]


def objective_checks(trace: list[dict], working_dir: Path, read_only: Any = None) -> list[dict]:
    """客观核对。read_only(name) -> bool 用来判断之后的调用会不会改动文件。"""
    is_ro = read_only or (lambda _n: False)
    checks: list[dict] = []

    # 1) 写过的文件：取每个路径最后一次成功写入，之后没有其他可能改文件的操作时，核对内容
    last_write: dict[str, int] = {}
    for i, c in enumerate(trace):
        if c["name"] == "write_file" and not _failed(c["result"]) and isinstance(c["args"].get("path"), str):
            last_write[c["args"]["path"]] = i
    for path, i in last_write.items():
        later = [c["name"] for c in trace[i + 1:]
                 if c["name"] != "write_file" and not is_ro(c["name"])]
        p = Path(path)
        if not p.is_absolute():
            p = working_dir / p
        if later:
            checks.append({"name": f"文件 {path}", "ok": None,
                           "detail": f"写入后又执行了 {later[0]}，可能被改动，未核对内容"})
            continue
        try:
            actual = _read_any(p)
        except OSError:
            checks.append({"name": f"文件 {path}", "ok": False, "detail": "写入后文件不存在或读不出来"})
            continue
        expected = str(trace[i]["args"].get("content", ""))
        if actual.replace("\r\n", "\n") == expected.replace("\r\n", "\n"):
            checks.append({"name": f"文件 {path}", "ok": True, "detail": f"存在，内容与写入一致（{len(expected)} 字符）"})
        else:
            checks.append({"name": f"文件 {path}", "ok": False, "detail": "文件内容和写入的内容不一致"})

    # 1b) 改过的文件（edit_file）：每个路径最后一次成功修改之后没有别的改动时，核对新内容还在
    last_edit: dict[str, int] = {}
    for i, c in enumerate(trace):
        if c["name"] == "edit_file" and not _failed(c["result"]) and isinstance(c["args"].get("path"), str):
            last_edit[c["args"]["path"]] = i
    for path, i in last_edit.items():
        if path in last_write and last_write[path] > i:
            continue                                    # 后来整个重写了：上面核对过
        later = [c["name"] for c in trace[i + 1:]
                 if not is_ro(c["name"]) and not (c["name"] in ("edit_file", "write_file")
                                                  and c["args"].get("path") != path)]
        new = str(trace[i]["args"].get("new_text", "")).replace("\r\n", "\n")
        if later or not new.strip():
            continue                                    # 又被改过，或者是删除：不核对
        p = Path(path)
        if not p.is_absolute():
            p = working_dir / p
        try:
            actual = _read_any(p).replace("\r\n", "\n")
        except OSError:
            checks.append({"name": f"文件 {path}", "ok": False, "detail": "修改后文件不存在或读不出来"})
            continue
        ok = new in actual
        checks.append({"name": f"文件 {path}", "ok": ok,
                       "detail": "改动在文件里" if ok else "最后一次修改的新内容不在文件里"})

    # 1c) 生成的 Word / Excel（make_document）：最后一次成功生成之后没别的改动时，核对文件在、打得开、读得出文字
    last_doc: dict[str, int] = {}
    for i, c in enumerate(trace):
        if c["name"] == "make_document" and not _failed(c["result"]) and isinstance(c["args"].get("path"), str):
            last_doc[c["args"]["path"]] = i
    for path, i in last_doc.items():
        if [c for c in trace[i + 1:] if not is_ro(c["name"]) and c["args"].get("path") in (path, None)]:
            continue
        p = Path(path)
        if not p.is_absolute():
            p = working_dir / p
        try:
            from .documents import DocError, extract
            d = extract(p)
            checks.append({"name": f"文件 {path}", "ok": True, "detail": f"存在，打得开（{d.summary()}）"})
        except (OSError, DocError) as e:
            checks.append({"name": f"文件 {path}", "ok": False, "detail": f"生成后打不开：{e}"})

    # 2) 失败的工具调用：之后同名工具成功过算已恢复
    for i, c in enumerate(trace):
        if c["result"] is not None and c["result"].startswith("错误"):
            recovered = any(d["name"] == c["name"] and not _failed(d["result"]) for d in trace[i + 1:])
            checks.append({"name": f"工具 {c['name']} 失败", "ok": None,
                           "detail": ("之后重试成功" if recovered else "之后没有成功重试") + "：" + c["result"][:120]})
        elif c["result"] is not None and c["result"].startswith(UNKNOWN_OUTCOME):
            checks.append({"name": f"工具 {c['name']} 结果不明", "ok": None,
                           "detail": "任务中断时这一步可能已执行也可能没执行"})
    return checks


# 回答里具体的、能在工具结果里找到原文的东西：邮箱、网址、3 位以上的数字、英文词组（页面上的按钮名、状态）
_CLAIM = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://\S+|\d[\d.,:/-]{2,}\d|[A-Za-z][A-Za-z0-9'’-]{3,}(?: [A-Za-z][A-Za-z0-9'’-]+)*")


def _claims(answer: str) -> list[str]:
    out: list[str] = []
    for m in _CLAIM.findall(answer or ""):
        m = m.strip(".,;:!?)（）。，")
        if len(m) >= 4 and m.lower() not in (x.lower() for x in out):
            out.append(m)
    return out[:30]


def _supporting(res: str, claims: list[str], head: int, room: int = 1200) -> str:
    """claims 里在这里找到的会被拿掉（同一句原文整份记录只给一次，别把检查员的上下文撑满）。"""
    """长结果被截掉的部分里，回答提到的原文（邮箱、数字、页面上的英文）前后各一小段：
    12-03 云端：她读了 Apify 收款页，回答“邮箱写成了 alaxeecc@gmal.com”，页面上确实是这样，
    可检查员只看到每条结果的开头几百字，判她编造，回答下面挂着“✗ 检查发现问题”和“把没做好的补上”。"""
    low, rest = res.lower(), []
    for c in list(claims):
        if low.find(c.lower(), 0, head) >= 0:     # 开头那段里已经有了
            claims.remove(c)
            continue
        i = low.find(c.lower(), head)
        if i < 0:
            continue
        claims.remove(c)
        a, b = max(head, i - 120), min(len(res), i + len(c) + 120)
        rest.append(f"…{res[a:b]}…")
        if sum(len(x) for x in rest) > room:
            break
    return ("\n（截掉的部分里和回答有关的原文：）\n" + "\n".join(rest)) if rest else ""


# 回答里的中文转述（“最近 7 天新增的不删”）：按句切开，到被截掉的原文里按两字片段的重合度找最贴的那段。
# 12-04 云端：她第三版回答里的“90 条上限”“6 个只读工具”“最近 40 件事带起因”原文里都有，可检查员每份 README
# 只看到开头一千来字，_supporting 又只认邮箱、数字、英文，6 处全判成“记录里看不到依据”。
_CLAUSE = re.compile(r"[。！？；!?;\n]+|，(?=.{12,})")
CLAUSE_COVER = 0.55


def _clauses(answer: str) -> list[str]:
    out: list[str] = []
    for c in _CLAUSE.split(answer or ""):
        c = c.strip(" -*·•>　\t")
        if len(re.findall(r"[\u3400-\u9fff]", c)) >= 6 and c not in out:
            out.append(c[:120])
    return out[:60]


def _paraphrase_support(res: str, clauses: list[str], head: int, room: int) -> list[str]:
    """res 被截掉的部分里，和回答某句意思最贴的段落（每句最多一段，同一段只给一次）。"""
    if not clauses or len(res) <= head:
        return []
    cand = [(start, piece, grams(piece)) for start, piece in pieces(res) if start + len(piece) > head]
    picked: dict[int, tuple[float, str]] = {}
    for c in clauses:
        qg = grams(c)
        if len(qg) < 5:
            continue
        best = max(((len(qg & g) / len(qg), start, piece) for start, piece, g in cand), default=None)
        if best and best[0] >= CLAUSE_COVER and best[1] not in picked:
            picked[best[1]] = (best[0], best[2])
    out, used = [], 0
    for start, (cover, piece) in sorted(picked.items(), key=lambda kv: -kv[1][0]):
        if used + len(piece) > room:
            break
        out.append(f"…（第 {start} 字起）{piece.strip()}…")
        used += len(piece)
    return out


def _dedupe(trace: list[dict]) -> list[dict]:
    """同样的读取做了几次（修正时重读一遍）只给最后一次；task_recall 取回本任务某一步的原文，原文那条已经在了，只留一行。
    不然证据预算被重复的原文对半切，每条能看到的更少（12-04：重读以后检查员每份 README 只看到 1000 字）。"""
    last: dict[str, int] = {}
    for i, c in enumerate(trace):
        if c.get("result") is not None and not str(c["result"]).startswith("错误"):
            last[c["name"] + json.dumps(c["args"], ensure_ascii=False, sort_keys=True)] = i
    out, seen = [], {}
    for i, c in enumerate(trace):
        key = c["name"] + json.dumps(c["args"], ensure_ascii=False, sort_keys=True)
        if key in last and last[key] != i:
            seen[key] = seen.get(key, 0) + 1
            continue
        if c["name"] == RECALL_TOOL and str(c.get("result") or "").startswith("【这次任务第"):
            c = {**c, "result": str(c["result"]).split("\n", 1)[0] + "（取回的是上面那一步的原文，这里不重复）"}
        if seen.get(key):
            c = {**c, "repeat": seen[key] + 1}
        out.append(c)
    return out


def _evidence(goal: str, trace: list[dict], answer: str, checks: list[dict], budget: int = 20000,
              requirements: list[str] | None = None, criteria: list[str] | None = None) -> str:
    parts = [f"## 用户要求\n{goal}\n"]
    if criteria:
        parts.append("## 技能规定的验收标准（远黛这次用了这些技能，逐条核对）")
        parts += [f"{i}. {c}" for i, c in enumerate(criteria, 1)]
        parts.append("")
    if requirements:
        parts.append("## 远黛自己整理的要求清单（可能漏项，以用户原话为准）")
        parts += [f"{i}. {r}" for i, r in enumerate(requirements, 1)]
        parts.append("")
    parts.append("## 远黛的工具调用记录（按顺序）")
    if not trace:
        parts.append("（没有调用工具）")
    trace = _dedupe(trace)
    per = max(600, budget // max(1, len(trace)))
    claims = _claims(answer)
    clauses = _clauses(answer)
    extra_room = budget // 2                      # 截掉的部分里和回答对得上的原文，总共最多给这么多
    for n, c in enumerate(trace, 1):
        if c["name"] == "load_skill" and (c["result"] or "").startswith('<skill_content name="'):
            # 技能全文对核对没用（要核对的验收标准已经单独列出），只占检查员的上下文和 token
            parts.append(f"### {n}. load_skill {json.dumps(c['args'], ensure_ascii=False)}\n（读取了技能说明，"
                         f"共 {len(c['result'])} 字符，这里省略）")
            continue
        args = json.dumps(c["args"], ensure_ascii=False)
        if len(args) > 800:
            args = args[:800] + "…"
        res = c["result"] if c["result"] is not None else "（没有结果）"
        if len(res) > per:
            full = res
            res = res[:per] + f"…（共 {len(res)} 字符，已截断）" + _supporting(full, claims, per)
            more = _paraphrase_support(full, clauses, per, min(max(1500, per), extra_room))
            if more:
                extra_room -= sum(len(x) for x in more)
                res += "\n（截掉的部分里，和回答里的说法意思对得上的原文段落：）\n" + "\n".join(more)
        again = f"（同样的读取做了 {c['repeat']} 次，这里只给最后一次）" if c.get("repeat") else ""
        parts.append(f"### {n}. {c['name']} {args}{again}\n{res}")
    if checks:
        parts.append("## 程序客观核对的结果")
        for ch in checks:
            mark = {True: "通过", False: "不通过", None: "提示"}[ch["ok"]]
            parts.append(f"- [{mark}] {ch['name']}：{ch['detail']}")
    parts.append(f"## 远黛的最终回答\n{answer or '（空）'}")
    return "\n".join(parts)


# 检查员说“看不到依据 / 编造”的问题：程序先去完整的原文里找，找到了让它对着原文重判一次。
_NO_EVIDENCE = re.compile(r"看不到|找不到|无法核实|无法核对|无法确认|没有.{0,6}(?:支撑|依据|证据|记录)|不支持|无法由|无法支撑|"
                          r"未.{0,24}(?:支撑|提及|出现|找到|看到)|编造|凭空|没有出现|未见|得不到|无从")
_QUOTED = re.compile(r"[“「\"]([^”」\"]{4,160})[”」\"]")

RECHECK_COVER = 0.45   # 只是把原文段落找给检查员看，由它对着原文判、不替它下结论：门槛低一点，宁可多给一段
RECHECK_NOTE = """## 程序补充：你说“看不到依据”的说法，在远黛读到的完整原文里找到了这些段落（原文，一字未改）
上面的工具记录为了篇幅只给了每条结果的一部分，所以你没看到。请对照这些原文重新判断：原文里确实有的，不算编造，
不要再写进 problems；原文里也找不到的，照旧写。只输出 JSON。"""


def _subclaims(text: str) -> list[str]:
    """检查员一句里常把好几件事并在一起（“90 条上限、按权重淘汰、最近 7 天新增不删”），原文里它们隔着好几行：一件一件找。"""
    out = []
    for part in re.split(r"[、，,；;。]|以及|并且|而且", text):
        part = part.strip(" “”「」\"'（）()")
        if len(grams(part)) >= 3 and part not in out:
            out.append(part)
    return out[:8]


def _recheck_passages(trace: list[dict], problems: list[str], limit: int = 9000) -> list[str]:
    """检查员说没依据的每一条：取引号里的话（没有引号就用整句），拆成一件件事，到完整的工具结果里按意思找最贴的段落。"""
    from .recall import best_passages
    out: list[str] = []
    seen: set[tuple[int, int]] = set()
    used = 0
    for prob in problems:
        if not _NO_EVIDENCE.search(prob):
            continue
        for q in (_QUOTED.findall(prob) or [prob])[:4]:
            found_here: list[str] = []
            for sub in _subclaims(q) or [q]:
                best = None
                for k, c in enumerate(trace):
                    res = str(c.get("result") or "")
                    if not res or c["name"] == RECALL_TOOL:
                        continue
                    for cover, start, piece in best_passages(res, sub, limit=1, min_cover=RECHECK_COVER):
                        if best is None or cover > best[0]:
                            best = (cover, k, c, start, piece)
                if best is None:
                    continue
                cover, k, c, start, piece = best
                if (k, start) in seen:
                    found_here.append(f"  · “{sub[:60]}”：见上一段")
                    continue
                seen.add((k, start))
                found_here.append(f"  · “{sub[:60]}”→ {c['name']} {json.dumps(c['args'], ensure_ascii=False)[:140]}"
                                  f" 第 {start} 字起：{piece.strip()[:520]}")
            if found_here:
                block = f"- 说法“{q[:100]}”：\n" + "\n".join(found_here)
                out.append(block)
                used += len(block)
            if used > limit:
                return out
    return out


def parse_verdict(text: str | None) -> dict:
    """从检查员的回复里取出 JSON；取不出来就是“无法确认”。"""
    text = text or ""
    m = re.search(r"\{.*\}", text, re.S)
    data: Any = None
    if m:
        try:
            data = json.loads(m.group(0))
        except json.JSONDecodeError:
            data = None
    if not isinstance(data, dict):
        return {"verdict": UNSURE, "reason": "检查员的回复无法解析", "problems": []}
    v = str(data.get("verdict", "")).strip().lower()
    if v not in (PASS, FAIL, UNSURE):
        v = UNSURE
    problems = data.get("problems") or []
    if not isinstance(problems, list):
        problems = [str(problems)]
    return {"verdict": v, "reason": str(data.get("reason", ""))[:300],
            "problems": [str(p)[:300] for p in problems][:8]}


def verify(llm, goal: str, messages: list[dict], answer: str, working_dir: Path,
           read_only=None, use_model: bool = True, requirements: list[str] | None = None,
           criteria: list[str] | None = None) -> dict:
    """返回 {verdict, verdict_text, reason, problems, checks, by_model, model_calls}。"""
    trace = trace_from_messages(messages)
    checks = objective_checks(trace, working_dir, read_only)
    hard_fail = [c for c in checks if c["ok"] is False]
    result = {"verdict": PASS, "reason": "", "problems": [], "checks": checks,
              "by_model": False, "model_calls": 0}
    if use_model:
        try:
            resp = llm.chat([
                {"role": "system", "content": REVIEW_PROMPT},
                {"role": "user", "content": _evidence(goal, trace, answer, checks, requirements=requirements,
                                                               criteria=criteria)},
            ])
            result["model_calls"] = 1
            result.update(parse_verdict(resp.get("content")))
            result["by_model"] = True
            found = _recheck_passages(trace, result["problems"]) if result["verdict"] == FAIL else []
            if found:
                first = dict(result)
                evidence = _evidence(goal, trace, answer, checks, requirements=requirements, criteria=criteria)
                resp = llm.chat([
                    {"role": "system", "content": REVIEW_PROMPT},
                    {"role": "user", "content": evidence + "\n\n" + RECHECK_NOTE + "\n" + "\n".join(found)},
                ])
                result["model_calls"] = 2
                result.update(parse_verdict(resp.get("content")))
                result["rechecked"] = {"first": first["verdict"], "first_problems": first["problems"],
                                       "found": len(found)}
        except Exception as e:  # noqa: BLE001 — 检查失败不影响已经完成的回答
            result.update({"verdict": UNSURE, "reason": f"检查员调用失败：{type(e).__name__}: {e}"[:300]})
    else:
        result["reason"] = "已核对文件和工具记录（未启用检查员）"
    if hard_fail:
        result["verdict"] = FAIL
        result["problems"] = [f"{c['name']}：{c['detail']}" for c in hard_fail] + list(result["problems"])
        if not result["reason"] or result["reason"].startswith("已核对"):
            result["reason"] = "程序核对发现问题"
    if not result["reason"]:
        result["reason"] = VERDICT_TEXT[result["verdict"]]
    result["verdict_text"] = VERDICT_TEXT[result["verdict"]]
    return result

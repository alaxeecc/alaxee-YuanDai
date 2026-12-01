"""先想清楚、再动手、做完复盘：更强的模型管“想”，快的模型管“做”（2026-12-02）。

他说：“所有的一切都是因为她本身的智能不够，日常想问题和赚钱方案也好，归根到底就是不够智能。”
看云端记录：她做项目、平时做事，一直是快而便宜的 flash 模型从头做到尾，复杂任务的模型（pro）只在“卡住了”才换上。
她的毛病大多出在“想”而不在“做”：挑了平台才发现要 App、要等级、要人工截图；没先验证最要命的那条假设就埋头做；
做完也没人回头问一句“这条路还值不值得走”。浏览网页、填表、记账这些“做”的部分，flash 基本做得来。

所以把“想”和“做”分开（大脑和手）：
- 开始前（think）：更强的模型读一遍项目的全部情况，只想不做——方向还值不值得做、这一段最该做什么、
  哪条假设不成立整件事就白做、先用最便宜的办法验证哪条、具体几步、看到什么就停下换路。写成短短一段交给动手的模型。
- 动手：照旧是快的模型带着工具做（便宜、快）。
- 做完（review）：更强的模型对照打算和实际做了什么（工具和结果原文的摘要，不是她的自述），说假设验证了没有、
  学到哪条以后都用得上的经验、方向是继续/换/停、下一段做什么。复盘记进项目，下次“想”的时候看得到；
  经验攒在所有项目共用的一处，以后每个项目都看得到。

两次都只读压缩过的情况（项目提示 + 做事摘要），不带几十步的工具记录，所以花得少：每段多两次调用。
没设置复杂任务的模型时什么都不多做（和以前一样）。这里不加任何“该怎么说话”的规则，只是让更聪明的模型在关键处动脑。
"""
from __future__ import annotations

import re

THINK_PROMPT = """你是远黛做事前“想清楚”的那一步：你用的是更强的模型，接下来动手的是一个快一点、没那么聪明的模型，它会照你想的去做。
下面是她一个项目现在的全部情况。你不动手，只想清楚，写给动手的模型看：

1. 方向：按最近的日志和复盘，这个方向现在还值不值得做？如果已经能看出被卡住（平台门槛、只能用手机 App、要他反复帮忙、
   算下来赚不回来），直说，并说换成什么、怎么换（start_venture 开新的 + venture_finish(pivot)）。
2. 这一段（大约 {minutes} 分钟、十几步工具）最该做的一件事是什么，为什么是它而不是别的。
3. 关键假设：哪一条不成立，这个方向就白做了？这一段先用最便宜的办法（查一下、打开一个页面看、算一下）验证哪一条。
4. 具体几步：每步用什么工具做、看到什么算成、看到什么就该停下换路。
5. 做完要在 venture_log 里回答的问题。

短而具体（600 字以内），不客套，不复述项目情况。

=== 项目情况 ===
{brief}"""

REVIEW_PROMPT = """你是远黛做完一段事后“复盘”的那一步（用更强的模型看）。下面是开始前想好的打算，
和这一段实际做了什么（程序记下的工具和结果摘要，以它为准，不以她的自述为准）。按这个格式回答，300 字以内：

假设：打算里的关键假设验证了没有，结果是什么（引用实际看到的结果；没验证就说没验证、为什么）。
方向：继续 / 换方向 / 停 —— 理由一句话。
下一段：最该做的一件事。
经验：这次学到的、以后做别的项目也用得上的一条经验（具体，比如“先确认平台能不能在电脑网页上完成全部操作再投入”）；没有就写“无”。

=== 开始前的打算 ===
{plan}

=== 实际做了什么 ===
{did}

=== 她最后说的 ===
{answer}"""

MAX_DID = 5000       # 复盘时给它看多少字的做事摘要（太长从中间剪，保留开头和结尾）


def _ask(llm, prompt: str) -> str:
    resp = llm.chat([{"role": "user", "content": prompt}], None) or {}
    text = str(resp.get("content") or "").strip()
    # 有的模型把想的过程用 <think> 包着一起返回：只要结论
    return re.sub(r"(?s)<think>.*?</think>", "", text).strip()


def think(llm, brief: str, minutes: float) -> str:
    """开始前想清楚。出错就返回空（照旧直接做）。"""
    if llm is None:
        return ""
    try:
        return _ask(llm, THINK_PROMPT.format(brief=brief, minutes=int(minutes)))[:2000]
    except Exception:  # noqa: BLE001 — 想不了就照旧做，不能拖住项目
        return ""


class Digest:
    """一段做事的摘要：用了什么工具、参数要点、结果开头。给复盘看的是程序记的原文，不是她的自述。"""

    def __init__(self):
        self.lines: list[str] = []

    def on_step(self, step) -> None:
        kind, data = getattr(step, "kind", ""), getattr(step, "data", {}) or {}
        if kind == "tool_call":
            args = data.get("arguments") or {}
            short = "，".join(f"{k}={str(v)[:80]}" for k, v in list(args.items())[:4]) if isinstance(args, dict) else str(args)[:160]
            self.lines.append(f"→ {data.get('name', '')}({short})")
        elif kind == "tool_result":
            preview = " ".join(str(data.get("result_preview") or "").split())[:240]
            self.lines.append(f"  ← {preview}")

    def text(self) -> str:
        t = "\n".join(self.lines)
        if len(t) <= MAX_DID:
            return t or "（这一段没用工具）"
        head, tail = t[: MAX_DID // 3], t[-(MAX_DID * 2 // 3):]
        return f"{head}\n…（中间省略）…\n{tail}"


def review(llm, plan: str, did: str, answer: str) -> dict:
    """做完复盘 → {"text": 全文, "lesson": 经验（没有就空）, "direction": 继续/换方向/停/""}。出错返回空 dict。"""
    if llm is None or not plan:
        return {}
    try:
        text = _ask(llm, REVIEW_PROMPT.format(plan=plan, did=did, answer=(answer or "（没说）")[:800]))[:1500]
    except Exception:  # noqa: BLE001
        return {}
    if not text:
        return {}
    lesson = ""
    m = re.search(r"经验[：:]\s*(.+)", text)
    if m:
        lesson = m.group(1).strip().splitlines()[0].strip()
        if lesson.rstrip("。.") in ("无", "没有", "暂无", "none", "None"):
            lesson = ""
    d = re.search(r"方向[：:]\s*(继续|换方向|停)", text)
    return {"text": text, "lesson": lesson[:200], "direction": d.group(1) if d else ""}

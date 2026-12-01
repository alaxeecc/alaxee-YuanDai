"""做长任务时“退一步看”：每做一段，请更强的模型从外面看一眼还该不该这么做下去（2026-12-02）。

他说：她的毛病归根到底是不够智能；又说暂时要控制成本。看云端记录（12-01）：花钱最多的是几个大任务——
“扫了”一句话做了 132 步（23 次截图 + 20 次看图 + 20 次点击 + 15 次打开网页），25 分钟后还是“部分完成”；
别的 112 步、77 步、68 步也一样：快的模型在网页上一步一步试，同一个障碍前反复换着法子点，没有人停下来问一句
“这条路还走得通吗、是不是该先回去问他”。每一步都带着越来越长的上文，越往后越贵。

程序以前只管“完全一样的调用重复了好几次”（planning.LoopWatch / 原地打转就停），换着法子绕圈它看不出来——
这要动脑判断，不是规则能写全的。所以像 thinking.py 一样把“想”和“做”分开：
- 每做 EVERY 步真正的工具（记账类的不算），或者程序看出卡住了（反复做同一件事、连着出错），把这一段程序记下的工具和结果原文摘要（不是她的自述）、他要的事、
  她的计划交给更强的模型（“按任务选模型”里的复杂任务模型；没设就不做，和 thinking.py 一样），只判断不动手：有没有真进展、继续 / 换办法 / 停下汇报、下一步做什么。
- 判断原文附在最新的工具结果后面给她看（和别的程序提示一样，他看不到），她接着做。不加任何写死的规则。
- 判断是“停下汇报”而她又做了 STOP_GRACE 步还在调工具：程序先停在这里（和原地打转一样可以点“继续”），
  把判断写给他看——再往下多半是白花钱。
- 一次只读压缩过的摘要（几千字），比任务本身每一步带的上文小得多；出错就跳过，不拖住任务。
- 复杂任务的模型是本机的不做：本机模型只有一个位置，另问一段会把她正在做的上文挤掉，下一步要从头再读。
设置：config / 设置里的 cost.stepback_every（默认 EVERY；0 = 不做）。
"""
from __future__ import annotations

import re

EVERY = 20             # 每做这么多步真正的工具退一步看一次
STUCK_MIN = 3          # 卡住了（反复、连着出错）提前看：上次看过以后至少又做了这么多步
STOP_GRACE = 2         # 判断该停下了，她还接着调这么多步工具：程序先停
MAX_DID = 6000         # 给它看多少字的摘要（太长从中间剪）
VERDICTS = ("继续", "换办法", "停下汇报")

PROMPT = """你是远黛做事时“退一步看”的那一步：她已经连着做了 {n} 步（这个任务一共做了 {total} 步），你用更强的模型从外面看一眼。
你不动手，只判断，写给她看。做事的是一个快一点、没那么聪明的模型，每一步都要花钱。

=== 他要的事 ===
{goal}

=== 她的计划 ===
{plan}

=== 她手上的工具 ===
自带的：读写文件、运行命令、网页搜索、打开网页等。外部服务的工具组（open_tools 打开就能用）：{tools}

=== 上次退一步看时的判断 ===
{last}

=== 这一段实际做了什么（程序记的工具和结果原文摘要，以它为准，不以她的自述为准）===
{did}

注意：
- 步数只是记录，没有步数上限、没有“预算用完”这回事，别拿步数当停下的理由；按“再做下去有没有希望”判断。
- “停下汇报”只用在：他要的已经做完了；或者剩下的路只有他能走（登录、验证码、扫码、付钱、要他给的权限或密钥）；或者真的没路了。
  还有明显没走的路——他点名要的东西还没查、手上有现成的工具能查——就是“换办法”，写清楚用哪个工具查什么。
- 她查的对象和他说的不一样（比如他说的是 GitHub 上的仓库、网上的服务，她在翻本机的文件夹），也是“换办法”。
- 摘要里的结论要看清来源：命令出错时 `|| echo …` 打出来的字不是真结果。

按这个格式回答，250 字以内，不客套，不复述过程：
进展：离他要的结果近了多少，引用实际看到的结果。是真有新进展，还是在重复、绕圈、在同一个障碍前换着法子反复试？
判断：继续 / 换办法 / 停下汇报
理由：一句话。按成本算再做下去的希望大不大；障碍是不是只有他才能解决（登录、验证码、扫码、付钱、要手机 App）。
下一步：继续就写最该做的一件事；换办法就写具体换成什么、为什么它能绕过现在的障碍；停下汇报就写该怎么跟他说——做到哪了、卡在哪、要他做什么。"""


def every(settings) -> int:
    cost = getattr(settings, "cost", None) or {}
    try:
        return max(0, int(cost.get("stepback_every", EVERY)))
    except (TypeError, ValueError):
        return EVERY


class StepBack:
    """一个任务一个：记下做了什么，到点了给出要问的话、收下判断。"""

    def __init__(self, every_n: int = EVERY):
        self.every = every_n
        self.lines: list[str] = []          # 上次退一步看以后做的
        self.since = 0                      # 上次以后做了几步真正的工具
        self.total = 0
        self.last = ""                      # 上次的判断全文
        self.verdict = ""
        self.after_stop = 0                 # 判断“停下汇报”以后她又调了几步工具

    def add(self, name: str, args, result: str, real: bool = True) -> None:
        if not real:
            return
        self.since += 1
        self.total += 1
        if self.verdict == "停下汇报":
            self.after_stop += 1
        a = args if isinstance(args, dict) else {}
        short = "，".join(f"{k}={' '.join(str(v).split())[:80]}" for k, v in list(a.items())[:4])
        self.lines.append(f"→ {name}({short})")
        self.lines.append("  ← " + " ".join(str(result or "").split())[:220])

    def due(self) -> bool:
        return self.every > 0 and self.since >= self.every

    def must_stop(self) -> bool:
        return self.verdict == "停下汇报" and self.after_stop > STOP_GRACE

    def did(self) -> str:
        t = "\n".join(self.lines)
        if len(t) <= MAX_DID:
            return t
        return f"{t[: MAX_DID // 3]}\n…（中间省略）…\n{t[-(MAX_DID * 2 // 3):]}"

    def prompt(self, goal: str, plan: str, tools: str = "") -> str:
        return PROMPT.format(n=self.since, total=self.total, goal=(goal or "（没写）")[:1500],
                             plan=plan or "（没列计划）", tools=tools or "（没有）", last=self.last or "（第一次）",
                             did=self.did())

    def take(self, text: str) -> str:
        """收下判断（模型的原话）；返回判断（继续 / 换办法 / 停下汇报；看不出来就空）。不管成不成，这一段都重新数。"""
        self.lines, self.since = [], 0
        text = re.sub(r"(?s)<think>.*?</think>", "", text or "").strip()
        if not text:
            return ""
        m = re.search(r"判断[：:]\s*(继续|换办法|停下汇报|停下|停)", text)
        v = m.group(1) if m else ""
        v = "停下汇报" if v in ("停下", "停") else v
        self.last, self.verdict, self.after_stop = text[:1200], v, 0
        return v

    def note(self, who: str) -> str:
        """附在工具结果后面给她看的话。"""
        tail = ("\n照这个判断：别再调用工具了，现在就直接回答他（做到哪了、卡在哪、要他做什么）。"
                if self.verdict == "停下汇报" else "")
        return f"〔退一步看（程序请 {who} 看了你这一段，他看不到这条）：\n{self.last}{tail}〕"


def ask(llm, prompt: str) -> str:
    resp = llm.chat([{"role": "user", "content": prompt}], None) or {}
    return str(resp.get("content") or "").strip()

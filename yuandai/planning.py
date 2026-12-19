"""任务计划与做事过程中的自我提醒（P2：认知与动态规划，第一版）。

怎么判断任务大小：不另外调用一次模型去“分类”（多花一次调用、多一次被限流的机会），
而是在系统提示里说清楚——简单问题直接答；多步骤任务先用 update_plan 列出
“要求清单”（用户的每项要求和限制）和“步骤”，做的过程中按看到的证据更新计划。

运行时（不花额外的模型调用）：
- 计划随任务存下来（事件 plan.updated、任务信息 plan），中断后继续时接着用；
- 同样的参数反复调用同一个工具、连续失败、步数快用完时，在工具结果后面附一句提醒；
- 要给最终回答时计划里还有没做完的步骤：提醒一次（做完、或标为放弃并说明）；
- 检查员拿到她自己列的要求清单，逐条核对（清单可能漏项，以用户原话为准）。

验收（2026-12-03，他说“像 Antigravity 那样能自动测试、反复验证的一整套流程，远黛没有给我这样的感觉”）：
- 动手前在计划里写验收条件（checks：做完以后看到什么算做好、用什么去看），他在计划里看得到；
- 交差前程序让她逐条真去验（用工具看当前的样子，不是回忆），用 record_check 记“过了 / 没过 / 验不了”和看到的原文；
  记“过了”之前，上一次改动以后必须真用工具看过（程序数着：读、看页面、截图、跑命令算“看”，写文件、点页面算“改”）；
  验完以后又改了东西，之前过了的要重新验（改了可能把别的弄坏）；
- 没过的接着改、再验，最多问三次；交差时附验收单（每条 ✓/✗ 和证据、截图），检查员也拿它对照工具记录。
- 改了代码、页面的（tryout.py，他选的第 4 项）：交差前程序按项目自己的办法加上“真跑一遍”的验收条件（跑项目自带的测试、
  浏览器打开点一遍、没测试就真调用一下），读代码不算——上一次改代码以后真跑过命令 / 真在浏览器里打开过才能记“过了”。
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

from . import tryout
from .tools import Tool, ToolRegistry
from .verify import UNKNOWN_OUTCOME

PENDING, IN_PROGRESS, DONE, DROPPED = "pending", "in_progress", "done", "dropped"
STATUS_TEXT = {PENDING: "待做", IN_PROGRESS: "进行中", DONE: "完成", DROPPED: "放弃"}
_ALIASES = {
    "todo": PENDING, "not_started": PENDING, "待做": PENDING, "未开始": PENDING,
    "doing": IN_PROGRESS, "in-progress": IN_PROGRESS, "inprogress": IN_PROGRESS, "active": IN_PROGRESS,
    "进行中": IN_PROGRESS, "正在做": IN_PROGRESS,
    "completed": DONE, "complete": DONE, "finished": DONE, "完成": DONE, "已完成": DONE,
    "skipped": DROPPED, "cancelled": DROPPED, "canceled": DROPPED, "abandoned": DROPPED,
    "放弃": DROPPED, "取消": DROPPED, "跳过": DROPPED,
}
MAX_ITEMS = 20
MAX_CHARS = 200

TOOL_NAME = "update_plan"
NOTE_TOOL = "task_note"
# 结构化笔记（顶级 Agent 第 5 条，方案 5.2）：收成摘要时按这几类排，“挡路的”和程序收的“撞过的坎”放在一起
NOTE_KINDS = {"confirmed": "已经确认的", "blocker": "挡路的（别再原样试）", "next": "接下来要做的"}
CHECK_TOOL = "record_check"

# 验收条件的结果
CHECK_PENDING, CHECK_PASS, CHECK_FAIL, CHECK_CANT = "pending", "pass", "fail", "cant"
CHECK_TEXT = {CHECK_PENDING: "还没验", CHECK_PASS: "过了", CHECK_FAIL: "没过", CHECK_CANT: "验不了"}
_CHECK_ALIASES = {"passed": CHECK_PASS, "ok": CHECK_PASS, "yes": CHECK_PASS, "过了": CHECK_PASS, "通过": CHECK_PASS,
                  "failed": CHECK_FAIL, "no": CHECK_FAIL, "没过": CHECK_FAIL, "不通过": CHECK_FAIL,
                  "cannot": CHECK_CANT, "can't": CHECK_CANT, "unknown": CHECK_CANT, "skip": CHECK_CANT,
                  "验不了": CHECK_CANT, "无法验证": CHECK_CANT}
MAX_CHECKS = 10
VERIFY_ASKS = 3            # 交差前最多让她验几次（第一次 + 改完再验两次）
CHANGES_FOR_CHECKS = 2     # 没写验收条件、却已经动手改了这么多次：交差前让她补上再验
# 跑命令多半是在验（跑测试、看输出），算“看”不算“改”；真用命令改了东西，检查员看记录照样看得到
LOOK_COMMANDS = {"run_command", "start_command", "check_command"}
# 浏览器里看页面的（服务没声明只读时也算看）
LOOK_SUFFIXES = ("browser_snapshot", "browser_take_screenshot", "browser_find", "browser_console_messages",
                 "browser_network_requests", "browser_tabs")
EVIDENCE_MIN = 6
_IMAGE = re.compile(r"^mcp-\d{8}-\d{6}-[0-9a-f]{6}\.(?:png|jpg|webp|gif)$")

# 第几次用完全一样的参数调用同一个工具时提醒；连续几次失败时提醒；还剩几轮时提醒
REPEAT_AT = 3
FAIL_STREAK_AT = 3
BUDGET_LEFT = 3
BUDGET_MIN_STEPS = 10      # 最大步数太小（测试、特殊设置）时不提醒，否则刚开始就提醒

HINT_REPEAT = ("【提醒】这是第 {n} 次用完全一样的参数调用 {name}，结果也一模一样——再调一次还是这样。"
               "先弄清它为什么是这个结果（报错原文说的是什么、前提对不对），再决定改哪里；或者用 update_plan 换条路。")
# 同一个工具报同样的错（参数可能改过）：小改重试一般没用，先找原因（12-06 NEON ASSAULT：同一个 SyntaxError 撞了十几次）
SAME_ERROR_AT = 2
HINT_SAME_ERROR = ("【提醒】{name} 第 {n} 次报同样的错：{err}\n"
                   "小改一下再试一般没用。先在回复里写一句你认为的原因（具体到哪一行、哪个前提），"
                   "再用一步最小的检查证实它（读出错的那一行、看服务还在不在、看文件在不在、单独跑一小段），证实了再改。")
# 一模一样的调用、一模一样地失败了几次，中间也没有任何一步成功过（环境没变）：不再执行，直接告诉她
BLOCK_AT = 2
BLOCKED = ("错误：这次没有执行。这个调用和前面 {n} 次一字不差，那 {n} 次都是同样的错，之后也没有别的步骤成功过——"
           "环境没变，再跑结果还是一样。上次的错：{err}\n先找出原因再改参数或换办法。")
HINT_FAILS = ("【提醒】已经连续 {n} 次工具调用失败。先想清楚为什么失败（路径、参数、权限、前提对不对），"
              "用 update_plan 换条路；实在做不到就如实告诉用户做到了哪一步、卡在哪里。")
HINT_BUDGET = ("【提醒】这个任务最多还能再走 {n} 轮。先把最关键的部分做完；做不完就在回答里说清楚"
               "做到了哪一步、还差什么（用户可以点“继续”接着做）。")
VERIFY_PROMPT = """【交差前先验收】{intro}
{checks}

- 一条一条真去验：用工具看现在的样子（读文件、打开页面看 / 截图、跑测试或命令看输出），不要凭记忆、不要凭“应该没问题”。
- 每验完一条用 record_check 记下：过了 / 没过 / 验不了，evidence 写你看到的原文（页面上的字、命令输出、文件里的那一行）；
  有截图的（[图片 mcp-…png]）把文件名填进 image，他在验收单里看得到。
- 没过的：接着改，改完再验这一条。改了东西以后，之前过了的也要再看一眼（改了可能把别的弄坏）。
- 标着“真跑一遍”的（程序按项目加的）：要真把命令跑起来 / 在浏览器里真打开点一遍，读一遍代码不算；没过的看报错改到过为止。
- 确实验不了的（要他本人登录、要等审核、没有权限）记“验不了”，evidence 写为什么。
- 全部记完再给最终回答。回答里说做成了什么、哪条没做成为什么；不用把验收单抄一遍（他在下面看得到）。"""
VERIFY_INTRO_FIRST = "你定的验收条件："
VERIFY_INTRO_AGAIN = "还有这些没验完 / 没过 / 改过之后要重新验（这是第 {n} 次提醒，最多 {most} 次，之后按现在的样子交差）："
NEED_CHECKS_PROMPT = """【交差前先验收】这件事你动手改了东西，但还没写验收条件。先用 update_plan 的 checks 写 1～5 条：
做完以后看到什么才算做好（具体、看得见：页面上出现了什么、文件里有什么、命令输出什么），以及用什么去看；
然后一条一条真去验（用工具看现在的样子），每条用 record_check 记下结果和看到的原文，再给最终回答。"""

UNFINISHED_PROMPT = """【计划里还有没做完的步骤】
{steps}

如果其实已经做完了，用 update_plan 标成 done；没做的要么接着做完，要么标成 dropped 并写明原因、在回答里告诉用户。然后再给最终回答。"""


def _clean(text) -> str:
    return " ".join(str(text or "").split())[:MAX_CHARS]


def normalize_check(value) -> str | None:
    s = str(value or "").strip().lower()
    if s in CHECK_TEXT and s != CHECK_PENDING:
        return s
    return _CHECK_ALIASES.get(s) or _CHECK_ALIASES.get(str(value or "").strip())


def _parse_checks(items) -> list[dict] | str:
    """[{"what", "how"}] 或文字列表 → [{"text", "how"}]；出错返回错误说明。"""
    if isinstance(items, str):
        items = [x for x in items.splitlines()]
    if not isinstance(items, list):
        return "错误：checks 要是列表，每项是 {\"what\": 看到什么算做好, \"how\": 用什么去看}"
    out = []
    for i, c in enumerate(items[:MAX_CHECKS], 1):
        if isinstance(c, str):
            c = {"what": c}
        if not isinstance(c, dict):
            return f"错误：第 {i} 条验收条件要写成 {{\"what\": …, \"how\": …}}"
        text = _clean(c.get("what") or c.get("text") or c.get("check"))
        if not text:
            continue
        out.append({"text": text, "how": _clean(c.get("how"))})
    return out


def normalize_status(value) -> str | None:
    s = str(value or "").strip().lower()
    if s in STATUS_TEXT:
        return s
    return _ALIASES.get(s) or _ALIASES.get(str(value or "").strip())


@dataclass
class Plan:
    requirements: list[str] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)      # [{"text", "status"}]
    version: int = 0
    reason: str = ""                                     # 最近一次改计划的依据
    # 验收条件：[{"text", "how", "status", "evidence", "image", "stale"}]（stale：过了以后又改了东西，要重新验）
    checks: list[dict] = field(default_factory=list)
    # 程序数的（不存）：第几个真正的工具调用、上一次“改”和“看”是第几个、一共改了几次
    seq: int = 0
    last_change: int = 0
    last_look: int = 0
    changes: int = 0
    # 真跑一遍（tryout.py）：改过的代码 / 页面文件、上一次改代码、上一次命令跑成、上一次用浏览器是第几个调用、跑过的命令
    code_files: list[str] = field(default_factory=list)
    last_code: int = 0
    last_run: int = 0
    last_browse: int = 0
    runs: list[dict] = field(default_factory=list)

    # ----- 状态
    def empty(self) -> bool:
        return not self.requirements and not self.steps and not self.checks

    def open_steps(self) -> list[dict]:
        return [s for s in self.steps if s["status"] in (PENDING, IN_PROGRESS)]

    def open_checks(self) -> list[dict]:
        """还要她去验的：没验的、没过的、过了以后又改过东西的。验不了的不再问（她说了为什么）。"""
        return [c for c in self.checks if c["status"] in (CHECK_PENDING, CHECK_FAIL)
                or (c["status"] == CHECK_PASS and c.get("stale"))]

    def check_summary(self) -> dict:
        n = {k: 0 for k in CHECK_TEXT}
        for c in self.checks:
            n[c["status"]] += 1
        stale = sum(1 for c in self.checks if c["status"] == CHECK_PASS and c.get("stale"))
        out = {"total": len(self.checks), "passed": n[CHECK_PASS] - stale, "failed": n[CHECK_FAIL],
               "cant": n[CHECK_CANT], "unverified": n[CHECK_PENDING] + stale}
        auto = [c for c in self.checks if c.get("auto")]
        if auto:      # 真跑一遍（tryout.py）：程序加了几条、过了几条、其中改完她自己就跑过（程序直接记过了）的几条
            out.update(tried=len(auto), tried_passed=sum(1 for c in auto if c["status"] == CHECK_PASS and not c.get("stale")),
                       tried_by_herself=sum(1 for c in auto if str(c.get("evidence", "")).startswith("程序看到：")))
        return out

    def to_dict(self) -> dict:
        d = {"requirements": list(self.requirements), "steps": [dict(s) for s in self.steps],
             "version": self.version, "reason": self.reason}
        if self.checks:
            d["checks"] = [dict(c) for c in self.checks]
        return d

    @classmethod
    def from_dict(cls, data) -> "Plan":
        if not isinstance(data, dict):
            return cls()
        steps = []
        for s in data.get("steps") or []:
            if isinstance(s, dict) and _clean(s.get("text")):
                steps.append({"text": _clean(s.get("text")), "status": normalize_status(s.get("status")) or PENDING})
        checks = []
        for c in data.get("checks") or []:
            if isinstance(c, dict) and _clean(c.get("text")):
                checks.append({"text": _clean(c["text"]), "how": _clean(c.get("how")),
                               "status": c.get("status") if c.get("status") in CHECK_TEXT else CHECK_PENDING,
                               "evidence": str(c.get("evidence") or "")[:400], "image": str(c.get("image") or ""),
                               "stale": bool(c.get("stale")),
                               **({"auto": True, "need": str(c.get("need") or "")} if c.get("auto") else {}),
                               **({"ran": c["ran"]} if isinstance(c.get("ran"), dict) else {})})
        return cls(requirements=[_clean(r) for r in data.get("requirements") or [] if _clean(r)],
                   steps=steps, version=int(data.get("version") or 0), reason=_clean(data.get("reason")),
                   checks=checks)

    # ----- 程序数着她做了什么（agent._exec_tool 每个真正的工具调用之后）
    def saw(self, name: str, read_only: bool, ok: bool = True, shows_after: bool = False) -> None:
        """看 = 只读的工具、跑命令、看页面；改 = 别的（写文件、点页面）。出错的不算（没看到、多半也没改成）。
        shows_after：结果里附着改完以后的样子（浏览器每个动作后附的页面要点），这一下也算看过了。
        改了以后，之前过了的验收条件要重新验。"""
        if not ok:
            return
        self.seq += 1
        if read_only or name in LOOK_COMMANDS or name.endswith(LOOK_SUFFIXES):
            self.last_look = self.seq
            return
        self.last_change = self.seq
        self.changes += 1
        if shows_after:
            self.last_look = self.seq
        for c in self.checks:
            if c["status"] == CHECK_PASS:
                c["stale"] = True

    def track(self, name: str, args, result: str, ok: bool, top) -> None:
        """真跑一遍（tryout.py）：在 saw() 之后调用，记下改了哪个代码文件、跑成了什么命令、用没用浏览器。"""
        if not ok:
            return
        f = tryout.changed_file(name, args, top)
        if f is not None:
            if str(f) not in self.code_files:
                self.code_files.append(str(f))
            self.last_code = self.seq
        r = tryout.ran(name, args, result)
        if r is not None:
            self.runs = (self.runs + [{**r, "at": self.seq}])[-20:]
            if r["exit"] in (0, None):
                self.last_run = self.seq
        if tryout.is_browser(name):
            self.last_browse = self.seq

    def add_ways(self, ways: list[dict]) -> int:
        """把“真跑一遍”的试法加成验收条件（已经有的不重复加；她自己写的条件里已经写了同一个命令的也不加）。
        改完以后她已经跑过的（命令里有 keys 里的字、退出码 0）：直接记“过了”，附上跑了什么——程序亲眼看到的，不用再问一轮。"""
        have = " ".join(c["text"] + " " + c.get("how", "") for c in self.checks)
        added = 0
        for w in ways:
            if len(self.checks) >= MAX_CHECKS or any(c["text"] == _clean(w["text"]) for c in self.checks):
                continue
            cmds = re.findall(r"`([^`]+)`", w.get("how", ""))
            if cmds and any(("pytest" if "pytest" in cmd else cmd) in have for cmd in cmds):
                continue
            # since = 上一次改代码：改完以后已经跑过 / 看过的，不用为了“程序刚加的条件”再跑一遍
            c = {"text": _clean(w["text"]), "how": _clean(w.get("how")), "status": CHECK_PENDING,
                 "evidence": "", "image": "", "stale": False, "since": self.last_code, "auto": True, "need": w.get("need", "")}
            keys = [k for k in w.get("keys") or [] if k]
            done = [r for r in self.runs if r["at"] > self.last_code and any(k in r["command"] for k in keys)]
            if done and done[-1]["exit"] == 0:
                r = done[-1]
                c.update(status=CHECK_PASS, at=self.seq, ran={"command": r["command"], "exit": 0},
                         evidence=f"程序看到：改完以后跑了 {r['command'][:120]}，退出码 0")
            self.checks.append(c)
            added += 1
        return added

    def record(self, index, result, evidence: str = "", image: str = "", media_dir=None) -> str:
        """record_check：记一条验收的结果。返回给她看的话；“错误：”开头表示没记上。"""
        if not self.checks:
            return "错误：还没有验收条件。先用 update_plan 的 checks 写下做完以后看到什么算做好，再去验"
        try:
            i = int(index)
        except (TypeError, ValueError):
            return f"错误：index 写第几条验收条件（1～{len(self.checks)}）"
        if not 1 <= i <= len(self.checks):
            return f"错误：只有 {len(self.checks)} 条验收条件，没有第 {i} 条"
        status = normalize_check(result)
        if status is None:
            return f"错误：result “{result}” 不认识，只能是 pass（过了）/ fail（没过）/ cant（验不了）"
        evidence = " ".join(str(evidence or "").split())[:400]
        if len(evidence) < EVIDENCE_MIN:
            return ("错误：evidence 写你看到的原文（页面上的字、命令输出、文件里的那一行），验不了的写为什么。"
                    "没看就别记")
        c = self.checks[i - 1]
        if status == CHECK_PASS and (self.last_look < self.last_change or c.get("since", 0) >= self.last_look):
            what = "上一次改动以后" if self.last_look < self.last_change else "写下这条验收条件以后"
            return (f"错误：{what}还没用工具看过现在的样子，不能记“过了”。先真去看一眼（读文件、看页面 / 截图、"
                    "跑测试或命令），看到了再记")
        after = max(c.get("since", 0), self.last_code)
        ran = None
        if status == CHECK_PASS and c.get("need") == tryout.NEED_RUN:
            if self.last_run <= after:
                return ("错误：这条要真跑一遍：上一次改代码以后还没真把命令跑起来过（读代码不算）。"
                        "用 run_command / start_command 跑它说的测试或命令，看了输出再记")
            done = [r for r in self.runs if r["at"] > after]
            ran = next((r for r in reversed(done) if r["exit"] == 0), None) or done[-1]
        if status == CHECK_PASS and c.get("need") == tryout.NEED_BROWSER and self.last_browse <= after:
            return ("错误：这条要在浏览器里真打开点一遍：上一次改了以后还没用浏览器打开过。打开、点一遍、截图，看到了再记")
        image = str(image or "").strip()
        note = ""
        if image:
            if not _IMAGE.match(image) or (media_dir is not None and not (media_dir / image).is_file()):
                note, image = f"（截图 {image} 找不到，没附上：填工具结果里 [图片 mcp-…] 的那个文件名）", ""
        c.update(status=status, evidence=evidence, image=image, stale=False, at=self.seq)
        c.pop("ran", None)
        if ran is not None:
            c["ran"] = {"command": ran["command"], "exit": ran["exit"]}
        left = len(self.open_checks())
        return (f"记下了：第 {i} 条{CHECK_TEXT[status]}。{note}"
                + (f"还有 {left} 条要验。" if left else "验收条件都记完了。"))

    # ----- 更新（工具）
    def update(self, requirements=None, steps=None, reason: str = "", checks=None) -> str:
        """返回给模型看的结果；以“错误：”开头表示没更新。没给的部分保持原样。"""
        new_checks = self.checks
        if checks is not None:
            parsed = _parse_checks(checks)
            if isinstance(parsed, str):
                return parsed
            old = {c["text"]: c for c in self.checks}
            new_checks = []
            for c in parsed:      # 原样留着的条件：结果也留着；新写的从“还没验”开始，要写下以后再看过才能记过了
                prev = old.get(c["text"])
                new_checks.append({**prev, "how": c["how"] or prev.get("how", "")} if prev else
                                  {**c, "status": CHECK_PENDING, "evidence": "", "image": "", "stale": False,
                                   "since": self.seq})
        new_req = self.requirements
        if requirements is not None:
            if isinstance(requirements, str):
                requirements = [x for x in requirements.splitlines()]
            if not isinstance(requirements, list):
                return "错误：requirements 要是文字列表，每项一条要求"
            new_req = [_clean(r) for r in requirements if _clean(r)][:MAX_ITEMS]
        new_steps = self.steps
        if steps is not None:
            if not isinstance(steps, list):
                return "错误：steps 要是列表，每项是 {\"text\": 步骤, \"status\": pending/in_progress/done/dropped}"
            out = []
            for i, s in enumerate(steps[:MAX_ITEMS], 1):
                if isinstance(s, str):
                    s = {"text": s, "status": PENDING}
                if not isinstance(s, dict) or not _clean(s.get("text")):
                    return f"错误：第 {i} 个步骤没有 text"
                status = normalize_status(s.get("status", PENDING))
                if status is None:
                    return (f"错误：第 {i} 个步骤的 status “{s.get('status')}” 不认识，"
                            "只能是 pending / in_progress / done / dropped")
                out.append({"text": _clean(s["text"]), "status": status})
            new_steps = out
        if not new_req and not new_steps and not new_checks:
            return "错误：计划是空的。至少写出 requirements（用户的要求）或 steps（打算怎么做）"
        self.requirements, self.steps, self.checks = new_req, new_steps, new_checks
        self.version += 1
        self.reason = _clean(reason)
        return f"计划已更新（第 {self.version} 版）。\n" + self.render()

    def render(self) -> str:
        lines = []
        if self.requirements:
            lines.append("要求清单：")
            lines += [f"{i}. {r}" for i, r in enumerate(self.requirements, 1)]
        if self.steps:
            lines.append("步骤：")
            lines += [f"[{STATUS_TEXT[s['status']]}] {s['text']}" for s in self.steps]
        if self.checks:
            lines.append("验收条件：")
            lines += [check_line(i, c) for i, c in enumerate(self.checks, 1)]
        return "\n".join(lines)


def check_line(i: int, c: dict) -> str:
    state = "过了，但之后又改过，要重新验" if c["status"] == CHECK_PASS and c.get("stale") else CHECK_TEXT[c["status"]]
    how = f"（怎么看：{c['how']}）" if c.get("how") else ""
    auto = "【真跑一遍】" if c.get("auto") else ""
    return f"{i}. [{state}] {auto}{c['text']}{how}"


def register_plan_tool(registry: ToolRegistry, get_plan, media_dir=lambda: None) -> None:
    """get_plan() 返回当前任务的 Plan（每个任务一份）；media_dir() 是截图存的地方（验收单里附截图用）。"""
    registry.register(Tool(
        name=TOOL_NAME,
        when_to_use="多步骤任务列要求/步骤/验收条件；发现情况不对就改路",
        description=(
            "多步骤任务用的计划：列出用户的要求清单和你打算怎么做，做的过程中随时更新。"
            "简单问题、闲聊不要用。第一次调用写 requirements 和 steps；之后每完成一步、"
            "或者发现情况和预想不一样（文件不在、资料矛盾、前提不对、方法行不通）就再调用一次，"
            "给出完整的 steps（带最新状态），reason 写明依据。requirements 没变可以不写。"
            "这个工具只是记下计划，不会替你做任何事。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "requirements": {
                    "type": "array", "items": {"type": "string"},
                    "description": "用户的每一项要求和限制，逐条摘出来（包括“只改某处”“不要动别的”、格式、字数、顺序等条件），"
                                   "不要漏，也不要自己加",
                },
                "steps": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string", "description": "这一步做什么"},
                            "status": {"type": "string", "enum": [PENDING, IN_PROGRESS, DONE, DROPPED]},
                        },
                        "required": ["text", "status"],
                    },
                    "description": "完整的步骤列表和每步的状态：pending=待做，in_progress=正在做，done=完成，dropped=放弃（要在 reason 里写原因）",
                },
                "reason": {"type": "string", "description": "为什么这样定/这样改：看到了什么证据"},
                "checks": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "what": {"type": "string", "description": "做完以后看到什么算做好（具体、看得见）"},
                            "how": {"type": "string", "description": "用什么去看（读哪个文件 / 打开哪个页面截图 / 跑什么命令）"},
                        },
                        "required": ["what"],
                    },
                    "description": "验收条件（1～5 条，动手改东西的任务第一次就写）：做完以后看到什么才算做好、用什么去看。"
                                   "例：“下载页上出现 3 个商品、价格和表格一致｜打开页面截图”“运行 python main.py 没有报错、"
                                   "输出 OK｜run_command”。交差前要一条一条真去验，用 record_check 记结果",
                },
            },
            "required": ["steps"],
        },
        fn=lambda requirements=None, steps=None, reason="", checks=None: get_plan().update(
            requirements, steps, reason, checks),
        read_only=True,       # 只改内存里的计划：中断后重做没有副作用
        bookkeeping=True,     # 不改用户的文件，不需要检查员复核
    ))
    registry.register(Tool(
        name=CHECK_TOOL,
        when_to_use="每条验收条件真用工具看完后记结果",
        description=(
            "记一条验收的结果（验收条件写在 update_plan 的 checks 里）。先用工具真去看现在的样子"
            "（读文件、看页面 / 截图、跑测试或命令），再记：pass 过了 / fail 没过 / cant 验不了。"
            "evidence 写你看到的原文；改完东西以后没再看过，程序不让记“过了”。"
        ),
        parameters={"type": "object", "properties": {
            "index": {"type": "integer", "description": "第几条验收条件（从 1 开始）"},
            "result": {"type": "string", "enum": [CHECK_PASS, CHECK_FAIL, CHECK_CANT]},
            "evidence": {"type": "string", "description": "看到的原文（页面上的字、命令输出、文件里的那一行）；验不了的写为什么"},
            "image": {"type": "string", "description": "可选：能证明的截图，填工具结果里 [图片 mcp-…png] 的文件名"},
        }, "required": ["index", "result", "evidence"]},
        fn=lambda index=0, result="", evidence="", image="": get_plan().record(
            index, result, evidence, image, media_dir()),
        read_only=True,
        bookkeeping=True,
    ))
    # 任务笔记（2026-12-03，分段做，context.py）：长任务较早的步骤会收成每步一行的摘要、原始结果不再发给模型，
    # 以后要用的东西她先记下来——收的时候笔记原文保留。笔记就在任务记录里（这次调用的参数），不另外存。
    registry.register(Tool(
        name=NOTE_TOOL,
        when_to_use="长任务里查到的、以后还要用的记一句（确认的/挡路的/接下来）",
        description=(
            "长任务的笔记：查到以后还要用的东西记一句。做得久了，较早的步骤只剩一行摘要、原始结果不再给你看，"
            "这里记的会按类原样留着。kind：confirmed 已经确认的（网址、数字、名单、结论，带出处）/ blocker 挡路的"
            "（试过不行的办法和原因，以后别再原样试）/ next 接下来要做的。一次记一条，400 字以内；"
            "简单任务不用记。账号密码验证码不要记。"
        ),
        parameters={"type": "object", "properties": {
            "text": {"type": "string", "description": "要记下的内容"},
            "kind": {"type": "string", "enum": list(NOTE_KINDS), "description": "confirmed / blocker / next；不好分就不写"},
        }, "required": ["text"]},
        fn=_note,
        read_only=True,
        bookkeeping=True,
    ))


def _note(text: str = "", kind: str = "") -> str:
    text = " ".join(str(text or "").split())
    if not text:
        return "错误：text 写要记下的内容"
    if kind and str(kind).strip().lower() not in NOTE_KINDS:
        return f"错误：kind 只能是 {' / '.join(NOTE_KINDS)}，不好分就不写"
    if len(text) > 400:
        return f"错误：一条笔记 400 字以内（现在 {len(text)} 字），分几条记"
    return "记下了。以后较早的步骤收成摘要时，这条会原样留着。"


def error_line(result: str) -> str:
    """出错结果里最能说明问题的一行（跳过“错误：”“### Error”这类开头），最多 160 字。"""
    text = str(result or "")
    if text.startswith("错误："):
        text = text[3:]
    for raw in text.split("\n"):
        line = raw.strip().strip("#").strip()
        if line and line.lower() not in ("error", "result", "错误") and not line.startswith("【"):
            return line[:160]
    return text.strip()[:160]


def _err_sig(err: str) -> str:
    """同样的错：去掉数字、引号里的具体内容，只看样子。"""
    return re.sub(r"\d+", "#", re.sub(r"(['\"]).*?\1", "…", err.lower()))[:100]


@dataclass
class LoopWatch:
    """一个任务里的自我提醒：同样的调用反复做、连续失败、步数快用完。"""
    counts: dict = field(default_factory=dict)
    fail_streak: int = 0
    failed_calls: dict = field(default_factory=dict)   # 调用（名字+参数）→ (连着同样失败几次, 结果指纹, 报错第一行)
    same_errors: dict = field(default_factory=dict)    # 工具 + 报错的样子 → 出现几次（成功一次就清空）
    budget_warned: bool = False
    unfinished_asked: bool = False
    promise_asked: bool = False     # 答应了以后的事却没安排好（later.py）：这一轮已经提醒过了
    evidence_asked: bool = False    # 说的“记下了 / 测试过了”对不上这一轮的工具记录（honesty.unbacked）：提醒过了，下一版再看一眼
    verify_asks: int = 0            # 交差前让她验了几次（最多 VERIFY_ASKS）
    bench_asked: bool = False       # 副本里的改动没合并回去（workbench.py）：这一轮已经提醒过了
    repaired: bool = False          # 检查员要她修正过（之后的回答他才第一次看到）
    meta_asked: bool = False        # 修正后的回答在提“上一版”（他根本没看过）：已经让她重写过一次

    @staticmethod
    def _call_key(name: str, args: dict) -> str:
        try:
            return name + json.dumps(args or {}, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            return name + repr(args)

    def blocked(self, name: str, args: dict) -> str:
        """一模一样的调用已经一模一样地失败了 BLOCK_AT 次、之后没有任何一步成功过：返回不执行的说明（否则空字符串）。"""
        if name == TOOL_NAME:
            return ""
        got = self.failed_calls.get(self._call_key(name, args))
        if not got or got[0] < BLOCK_AT:
            return ""
        return BLOCKED.format(n=got[0], err=got[2])

    def after_tool(self, name: str, args: dict, result: str) -> str:
        """返回要附在工具结果后面的提醒（没有就是空字符串）。"""
        if name == TOOL_NAME:
            return ""
        hints = []
        key = self._call_key(name, args)
        call = key
        # 结果也一样才算重复（12-01：她在微店后台点一下、看一眼页面——browser_snapshot 每次参数都是空的，
        # 页面却变了；以前第 3 次就提醒“结果不会变”，还因此换成更贵的模型，那个模型又超时）
        key += "\n" + hashlib.sha1(str(result).encode("utf-8", "replace")).hexdigest()
        self.counts[key] = self.counts.get(key, 0) + 1
        if self.counts[key] >= REPEAT_AT:
            hints.append(HINT_REPEAT.format(n=self.counts[key], name=name))
        if result.startswith("错误"):
            digest = key.rsplit("\n", 1)[-1]
            err = error_line(result)
            if not result.startswith("错误：这次没有执行"):
                old = self.failed_calls.get(call)
                self.failed_calls[call] = ((old[0] + 1) if old and old[1] == digest else 1, digest, err)
                sig = name + "\n" + _err_sig(err)
                self.same_errors[sig] = self.same_errors.get(sig, 0) + 1
                if self.same_errors[sig] == SAME_ERROR_AT and self.counts[key] < REPEAT_AT:
                    hints.append(HINT_SAME_ERROR.format(name=name, n=self.same_errors[sig], err=err))
            self.fail_streak += 1
            if self.fail_streak == FAIL_STREAK_AT:
                hints.append(HINT_FAILS.format(n=self.fail_streak))
        elif not result.startswith(UNKNOWN_OUTCOME):  # 不明既不证明环境变了，也不挡住重试停止
            self.fail_streak = 0
            self.failed_calls.clear()          # 有一步成功了：环境可能变了（服务开起来了、文件写好了），之前失败的可以再试
            self.same_errors.clear()
        return "\n".join(hints)

    def budget_hint(self, steps: int, max_steps: int) -> str:
        if self.budget_warned or max_steps < BUDGET_MIN_STEPS or max_steps - steps != BUDGET_LEFT:
            return ""
        self.budget_warned = True
        return HINT_BUDGET.format(n=BUDGET_LEFT)


def needs_own_checks(plan: Plan, asked: int) -> bool:
    """动手改了好几次、自己却一条验收条件都没写（程序加的“真跑一遍”不算）：第一次让她补上。"""
    return asked <= 1 and plan.changes >= CHANGES_FOR_CHECKS and not any(not c.get("auto") for c in plan.checks)


def verify_prompt(plan: Plan, asked: int) -> str:
    """asked：这是第几次让她验（从 1 开始）。"""
    if not plan.checks:
        return NEED_CHECKS_PROMPT
    if needs_own_checks(plan, asked):
        todo = plan.open_checks()
        if not todo:
            return NEED_CHECKS_PROMPT
        return NEED_CHECKS_PROMPT + "\n\n程序按项目加的、也要验的：\n" + "\n".join(
            check_line(plan.checks.index(c) + 1, c) for c in todo)
    first = asked <= 1 and all(c["status"] == CHECK_PENDING for c in plan.checks)
    todo = plan.checks if first else plan.open_checks()
    lines = [check_line(plan.checks.index(c) + 1, c) for c in todo]
    intro = VERIFY_INTRO_FIRST if first else VERIFY_INTRO_AGAIN.format(n=asked, most=VERIFY_ASKS)
    return VERIFY_PROMPT.format(intro=intro, checks="\n".join(lines))


def unfinished_prompt(plan: Plan) -> str:
    return UNFINISHED_PROMPT.format(
        steps="\n".join(f"- [{STATUS_TEXT[s['status']]}] {s['text']}" for s in plan.open_steps()))

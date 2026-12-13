"""障碍清单：同一道坎换着法子撞，第三次就停下（顶级 Agent 方案 C 线“障碍清单 + 三次停”；D5“受阻后先查记忆”）。

planning.LoopWatch 已经管两种打转：参数和结果都一模一样的调用、连着失败。管不到的是这种——
换了工具、换了网址、换了参数，挡住她的还是同一件事：额度用完（429）、要登录、要验证码、只能在手机上做、
要实名、地区不支持、被网站拒绝、连不上。12-02 那天 134 个任务里 20 个是 429 额度、9 个是连不上，
她一遍遍换姿势硬试，钱和时间都花在同一道坎上。

这里做三件事（只读，不写记忆、不改工具）：
1. 认出这是哪一类坎（`classify`）：只看出错的结果；没出错的结果只认几句很确定的话（页面要你过验证码之类），
   不然页面上随便一个“登录”按钮都会被当成坎。
2. 第一次撞上：查一下记忆里有没有和这道坎有关的（他以前说过“微店只能手机上提现”这种），
   有就附在工具结果后面——方案的 D5：受阻 / 出错之后先看看自己知道什么，再决定下一步。
3. 同一类坎第 3 次（以及之后每 2 次）：明说停下——换一条根本不同的路，或者如实告诉他卡在哪、要他做什么。

每撞一次记一笔 obstacle.hit（运行账本，checkup.py 能数），第 3 次再记 obstacle.stop。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

STOP_AT = 3          # 同一类坎撞到第几次明说停下
STOP_EVERY = 2       # 之后每隔几次再说一遍（不是每次都说，免得把工具结果淹掉）
RECALL_MAX = 3       # 第一次撞上时最多附几条记忆
RECALL_CHARS = 600   # 附的记忆一共最多多少字（方案：决策点检索 ≤5 条 / ≤600 字）

# (类别, 给人看的名字, 出错结果里认它的说法, 没出错的结果里也认的说法——只放很确定的)
# 12-05 用云端最近 14 天出错的工具结果核过（docs/TOP_AGENT.md 里有数）：真撞得最多的是“连不上”（69 次，10 个任务撞满 3 次）、
# “猜了个不存在的工具名”（41+9 次，12 个任务里 9 个撞满 3 次）、“读工作目录外面”（约 21 次）、“要改远黛自己的程序被拦”（9 次）。
KINDS: list[tuple[str, str, str, str]] = [
    ("no_such_tool", "没有这个工具（名字是猜的）",
     r"unknown tool|tool '[^']*' not found|未知工具|没有叫 ?\S+ ?的工具组",
     r""),
    ("outside_root", "要动工作目录外面的东西",
     r"不允许(读取|写入|访问|修改)工作目录以外|not within an allowed root",
     r""),
    ("self_guard", "要改远黛自己的程序（平常的工具不许）",
     r"会改远黛程序自己的东西",
     r""),
    ("browser_busy", "浏览器被别的窗口占着",
     r"browser is already in use",
     r""),
    ("quota", "额度用完 / 限流",
     r"\b429\b|too many requests|rate.?limit|quota|insufficient.?balance|余额不足|额度(已)?用完|超出.{0,6}额度|请求过于频繁|限流",
     r""),
    ("login", "要先登录",
     r"\b401\b|unauthori[sz]ed|not logged in|login required|please (log|sign) in|未登录|登录(已)?(过期|失效)|请先登录|需要登录|cookie.{0,10}(过期|失效|expired)",
     r"请先登录后|登录后(才能|可)(查看|继续|操作)"),
    ("verify", "要过验证（验证码 / 短信 / 人机）",
     r"captcha|recaptcha|hcaptcha|验证码|人机验证|安全验证|滑块|短信验证|two.?factor|2fa|verification code",
     r"请完成(安全|人机)验证|拖动滑块|captcha|请输入(短信)?验证码"),
    ("mobile_only", "只能在手机上做",
     r"仅支持(在)?(手机|移动端|app)|请(在|使用|下载)(手机|app|客户端)|请用手机扫码|only available (on|in) (the )?(mobile|app)",
     r"仅支持(在)?(手机|移动端|app)|请(在|使用)手机(端|app)?(上)?(完成|操作|打开)|请用手机扫码"),
    ("kyc", "要实名 / 身份认证",
     r"实名认证|身份认证|人脸(识别|认证)|上传身份证|\bkyc\b|identity verification",
     r"请先(完成)?实名认证|需要(完成)?实名认证|完成身份认证后"),
    ("region", "地区不支持",
     r"not available in your (country|region)|unsupported (country|region)|地区不支持|不支持(您|你)?所在(的)?地区|境外(用户|ip)",
     r"not available in your (country|region)|不支持(您|你)?所在(的)?地区"),
    ("forbidden", "被拒绝访问",
     r"\b403\b|forbidden|access denied|拒绝访问|没有权限|无权(限)?访问|blocked by|被(网站|对方)拒绝",
     r""),
    ("network", "连不上",
     r"connection refused|connecterror|connection (reset|aborted)|timed? ?out|winerror 100(61|54|60)|name or service not known|"
     r"getaddrinfo|连不上|无法连接|网络(不通|错误|异常)|ssl.{0,20}eof",
     r""),
]

_COMPILED = [(k, label, re.compile(err, re.I), re.compile(ok, re.I) if ok else None) for k, label, err, ok in KINDS]
LABELS = {k: label for k, label, _, _ in KINDS}


def classify(result: str, failed: bool) -> str:
    """这个工具结果是哪一类坎；不是坎返回空字符串。failed：工具结果是不是出错了（错误开头 / 结果不确定）。"""
    text = str(result or "")[:4000]
    for kind, _label, err, ok in _COMPILED:
        if failed and err.search(text):
            return kind
        if not failed and ok is not None and ok.search(text):
            return kind
    return ""


HINT_FIRST = "【你记得的】撞上“{label}”这道坎。和它有关、你记得的：\n{items}\n先对一下这些，再决定下一步。"
HINT_STOP = ("【停一下】“{label}”这道坎已经第 {n} 次挡住你了（{where}）。别再换个姿势硬试同一件事：{advice}")
ADVICE_DEFAULT = "换一条根本不同的路；或者如实告诉他做到了哪一步、卡在这里、需要他做什么（比如他在手机上点一下、给个验证码）。"
ADVICE = {
    "no_such_tool": "别再猜工具名了。先看清有哪些（工具列表、open_tools 列出的组；MCP 服务先列它的工具），照着真名字调用；真没有就换别的办法。",
    "outside_root": "换个路径也一样被拦：这是权限边界，不是路径写错。只在工作目录里做；确实要碰外面的，告诉他是哪个文件、为什么，请他开权限或者他自己拿给你。",
    "self_guard": "改远黛自己的程序只能走 fix_myself（会在副本里改、跑测试、等他看）。别换命令绕过去。",
    "browser_busy": "浏览器被另一个窗口占着，换命令也没用：先关掉占着它的那个（或者等它用完），再接着做。",
    "network": "连不上不是你的参数问题，再试多半还是连不上。先做不用联网的部分；要联网的告诉他哪个地址连不上，等网络好了再接着。",
    "quota": "额度 / 限流不是换个姿势能绕过去的。停下，告诉他哪个服务没额度了；他说过换备用的就换，没说过就问他。",
}


def recall_text(memories: list, max_items: int = RECALL_MAX, max_chars: int = RECALL_CHARS) -> str:
    from .memory import NOT_ABOUT_HIM
    lines, used = [], 0
    for m in memories[:max_items]:
        text = str(getattr(m, "content", "") or "").strip().replace("\n", " ")
        if not text:
            continue
        if getattr(m, "source", "") == "agent_inferred" and getattr(m, "kind", "") not in NOT_ABOUT_HIM:
            text = "（远黛猜的，仅供参考）" + text
        room = max_chars - used
        if room <= 20:
            break
        if len(text) > room:
            text = text[: room - 1] + "…"
        lines.append("- " + text)
        used += len(text)
    return "\n".join(lines)


@dataclass
class ObstacleLog:
    """一个任务里撞过的坎：类别 → 在哪撞的（工具名，按顺序）。"""
    hits: dict = field(default_factory=dict)

    def after_tool(self, name: str, result: str, failed: bool,
                   recall: Callable[[str], list] | None = None) -> tuple[str, str, int]:
        """返回 (要附在工具结果后面的话, 类别, 这一类第几次)。不是坎：("", "", 0)。
        recall(query) -> 记忆列表：第一次撞上时用来查记忆；读不出来就当没有。"""
        kind = classify(result, failed)
        if not kind:
            return "", "", 0
        where = self.hits.setdefault(kind, [])
        where.append(name)
        n, label = len(where), LABELS[kind]
        if n == 1 and recall is not None:
            try:
                found = recall(f"{label} {name} {str(result)[:200]}")
            except Exception:  # noqa: BLE001 — 查不到记忆不能挡住做事（运行账本 fell_back 由调用方记）
                found = []
            items = recall_text(found or [])
            return (HINT_FIRST.format(label=label, items=items) if items else ""), kind, n
        if n >= STOP_AT and (n - STOP_AT) % STOP_EVERY == 0:
            uniq = list(dict.fromkeys(where))
            return HINT_STOP.format(label=label, n=n, where="、".join(uniq[:4]),
                                    advice=ADVICE.get(kind, ADVICE_DEFAULT)), kind, n
        return "", kind, n

    def summary(self) -> dict:
        return {k: len(v) for k, v in self.hits.items()}

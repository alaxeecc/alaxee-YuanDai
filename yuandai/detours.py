"""从自己走过的弯路里学（evolve 第 6 步，2026-11-27）。

以前她只从“用户指出做错”和“程序看得出的 AI 腔”里学。可真实做事时，最常见的是另一种情况：
事情最后做成了，但中间走了弯路——在 Windows 上敲了 Linux 的命令、路径写错了、某个工具的参数格式不对，
报错了再换个写法才成功。用户不会为这种事纠正她，可下次她还会再错一遍、再浪费几步。
人就是这样长经验的：摔过一次，下次就知道了。

- 发现（不用模型）：每一轮做成了的任务，看任务记录里的工具调用——同一个工具先出错、后来又成功了，就是一次弯路
  （`stumbles` / `recovered`）。每轮的出错也记进真实成绩（outcomes 的 `stumbles`），后面检验经验有没有用要靠它。
- 总结（后台的模型）：把那次的经过交给模型，问“下次用这个工具时记住什么，就能一次做对”。只要能用到以后的、
  关于这台电脑和这个工具的经验（“这台电脑是 Windows，run_command 要用 PowerShell 的写法”），
  不要这次任务的细节；没有值得记的就不写。
- 程序把关：工具必须是这次真出过错的；100 字以内；不像密钥；和这个工具已有的（包括以前改掉的）经验不重复；
  一天最多 PER_DAY 条。
- 生效：记进“学到的做事方法”（via=evolve，标签 tool:工具名），并且**写进那个工具的说明里**——
  她每次要用这个工具时都看得到（不靠和话题相关才挑进提示）。每个工具最多 TOOL_NOTES_MAX 条，多了换掉最旧的。
- 没走通的也学（12-02）：12-01 她在微店传商品图，browser_file_upload 两次报错、后来没再试成——以前只学“走通了的弯路”，
  这种一直没弄成的反而一条经验都留不下，只能等开发者去改。现在一直没成功的工具（`unsolved`）也交给模型，
  按报错和经过猜“下次先怎么做”（外部原因——没登录、网站坏了、要他做的事——不写）。猜的经验带标签 guess，
  写进工具说明时注明“还没验证”；之后用这个工具成功了（同样的错没再出现）就转正，同样的错再出现 GUESS_RECUR_LIMIT 次就改掉。
- 实践检验（不用模型、不用用户）：学到以后，同一个工具又出了**同样的错**（错误信息很像）RECUR_LIMIT 次，
  说明这条经验没帮上，改掉它（在记忆里否定，原文保留）；下次再走弯路时会重新总结一条。
  用户在记忆页否定、在能力页撤回也都可以，但不是必须的。
"""
from __future__ import annotations

import json
import re

from .verify import UNKNOWN_OUTCOME

TOOL_TAG = "tool:"
PER_DAY = 3                  # 一天最多从弯路里学几条
PER_RUN = 2                  # 一次整理完最多总结几次弯路（每次一个模型调用）
TOOL_NOTES_MAX = 5           # 每个工具最多带几条经验（写进工具说明里的）
RECUR_LIMIT = 2              # 学到以后同样的错又出现几次，就当它没帮上
GUESS_RECUR_LIMIT = 1        # 没走通时猜的经验：同样的错再出现一次就改掉（猜错了别留着误导她）
GUESS_TAG = "guess"          # 没走通时猜的、还没验证的经验
SAME_ERROR = 0.5             # 两条错误信息有多像才算“同样的错”
NOTE_MAX_CHARS = 100
MAX_CANDIDATES = 20
TRACE_CHARS = 5000

PROMPT = """你在帮远黛长经验。远黛是用户电脑上的助手，下面是她一次真实做事的经过：事情最后做成了，
但中间用工具时出了错，换了做法才成功（走了弯路）。

请想一想：**下次再用这个工具时，记住哪一条经验，就能一次做对、不再走这段弯路？**
- 写关于这台电脑、这个工具本身的经验，要能用到以后别的任务上，例如
  “这台电脑是 Windows，run_command 要用 PowerShell 的写法（Get-ChildItem 而不是 ls -la）”
  “edit_file 的 old 要和文件里一字不差，先 read_file 再改”。
- 不要写这次任务的细节（文件名、数字、用户要的内容），不要复述报错，不要写泛泛的道理（“要仔细”“先检查”）。
- 写成一句话，100 字以内，说清“什么情况下 → 怎么做”；看得出原因的把原因带上（“因为……，所以……”），下次才知道为什么这样做。
- 如果只是偶然出错（网络抖了一下、文件刚好被占用），或者下面“已有的经验”里已经有同样意思的，就不写。

只输出一个 JSON 对象，不要输出其他文字：{{"tool": "经验说的是哪个工具（下面出过错的工具名）", "note": "经验"}}
不值得记就输出 {{"tool": "", "note": ""}}。

## 用户要她做的事
{user}

## 做事的经过（按顺序）
{trace}

## 这些工具已有的经验
{existing}"""


PROMPT_STUCK = """你在帮远黛长经验。远黛是用户电脑上的助手，下面是她一次真实做事的经过：她用某个工具时出了错，
后来**一直没弄成**。

请根据报错信息和经过想一想：**下次再用这个工具时，先怎么做，就可能不再卡在这里？**
- 只写能从报错和经过里看出来的、关于这个工具本身的用法（例如报错说“要先打开选择文件框”，
  那就是“传文件前先点网页上的上传按钮，等选择文件框出来再调用”）。
- 如果卡住是外部原因——没登录、没权限、网站坏了、要付费、要用户本人去做的事、网络问题——不写，那不是用法问题。
- 不要写这次任务的细节（文件名、数字、用户要的内容），不要复述报错，不要写泛泛的道理（“要仔细”“先检查”）。
- 写成一句话，100 字以内，说清“什么情况下 → 怎么做”，带上你从报错看出的原因。下面“已有的经验”里已经有同样意思的，或者看不出原因，就不写。

只输出一个 JSON 对象，不要输出其他文字：{{"tool": "经验说的是哪个工具（下面出过错的工具名）", "note": "经验"}}
不值得记、看不出原因就输出 {{"tool": "", "note": ""}}。

## 用户要她做的事
{user}

## 做事的经过（按顺序）
{trace}

## 这些工具已有的经验
{existing}"""


def _flat(events: list[dict]) -> list[dict]:
    """任务记录的事件（字段在 data 里）摊平成 {"type", 字段...}。"""
    out = []
    for e in events or []:
        if isinstance(e, dict):
            data = e.get("data") if isinstance(e.get("data"), dict) else {}
            out.append({**data, "type": e.get("type")})
    return out


def _outcome(ev: dict) -> str:
    head = str(ev.get("result_preview") or "")[:20]
    if ev.get("unknown") or head.startswith(UNKNOWN_OUTCOME):
        return "结果不明"
    m = re.match(r"\[exit=(-?\d+)\]", head)
    if ev.get("ok") is False or (m and m.group(1) != "0"):
        return "出错"
    return "成功"


def stumbles(events: list[dict]) -> list[dict]:
    """这次任务里出错的工具调用：[{"tool", "err", "args", "i"}]（i = 第几次工具调用）。"""
    events = _flat(events)
    calls = {e.get("call_id"): e for e in events if e.get("type") == "tool.called"}
    out, i = [], 0
    for e in events:
        if e.get("type") != "tool.finished":
            continue
        i += 1
        if _outcome(e) == "出错":
            args = (calls.get(e.get("call_id")) or {}).get("arguments")
            out.append({"tool": str(e.get("name") or ""), "err": str(e.get("result_preview") or "")[:300],
                        "args": json.dumps(args, ensure_ascii=False)[:300] if args is not None else "", "i": i})
    return out


def recovered(events: list[dict]) -> list[str]:
    """先出错、后来又用成功了的工具（走了弯路，但走通了）。"""
    events = _flat(events)
    failed_at: dict[str, int] = {}
    out: list[str] = []
    for e in (x for x in events if x.get("type") == "tool.finished"):
        name = str(e.get("name") or "")
        outcome = _outcome(e)
        if outcome == "出错":
            failed_at.setdefault(name, 1)
        elif outcome == "成功" and name in failed_at and name not in out:
            out.append(name)
    return out


def unsolved(events: list[dict]) -> list[str]:
    """出了错、之后再也没用成功的工具（卡住了，没走通）。"""
    events = _flat(events)
    state: dict[str, bool] = {}           # 工具 → 最后一次是不是出错
    for e in (x for x in events if x.get("type") == "tool.finished"):
        name = str(e.get("name") or "")
        outcome = _outcome(e)
        if outcome == "出错":
            state[name] = True
        elif outcome == "成功" and name in state:
            state[name] = False
    return [k for k, v in state.items() if v]


def succeeded(events: list[dict]) -> list[str]:
    """这次用成功过的工具（检验经验时用：学到以后用这个工具成功了）。"""
    out: list[str] = []
    for e in _flat(events):
        name = str(e.get("name") or "")
        if e.get("type") == "tool.finished" and _outcome(e) == "成功" and name not in out:
            out.append(name)
    return out


def trace_text(events: list[dict], limit: int = TRACE_CHARS) -> str:
    events = _flat(events)
    calls = {e.get("call_id"): e for e in events if e.get("type") == "tool.called"}
    lines = []
    for e in events:
        if e.get("type") != "tool.finished":
            continue
        args = (calls.get(e.get("call_id")) or {}).get("arguments")
        mark = _outcome(e)
        lines.append(f"{len(lines) + 1}. {e.get('name')}({json.dumps(args, ensure_ascii=False)[:240] if args is not None else ''})"
                     f" → {mark}：{' '.join(str(e.get('result_preview') or '').split())[:300]}")
    text = "\n".join(lines)
    return text if len(text) <= limit else text[:limit // 2] + "\n……\n" + text[-limit // 2:]


def tool_of(memory) -> str:
    for t in getattr(memory, "tags", None) or []:
        if str(t).startswith(TOOL_TAG):
            return str(t)[len(TOOL_TAG):]
    return ""


def tool_notes(memories: list) -> dict[str, list[str]]:
    """有效的工具经验，按工具分（写进工具说明里）。"""
    from .memory import ACTIVE, LESSON
    out: dict[str, list] = {}
    for m in sorted(memories, key=lambda m: m.created_at):
        name = tool_of(m)
        if name and m.kind == LESSON and m.status == ACTIVE:
            guess = GUESS_TAG in (m.tags or [])
            out.setdefault(name, []).append(m.content + ("（上次没弄成时猜的，还没验证）" if guess else ""))
    return {k: v[-TOOL_NOTES_MAX:] for k, v in out.items()}


def describe(description: str, notes: list[str]) -> str:
    if not notes:
        return description
    return description + "\n（你自己用它时摸索出的经验：" + "；".join(notes) + "）"


__all__ = ["stumbles", "recovered", "unsolved", "succeeded", "trace_text", "tool_notes", "tool_of", "describe", "TOOL_TAG"]

"""动手前先对一下（顶级 Agent 方案 B 线 D4：“高影响动作之前查记忆”）。

收不回来的那几类工具——改她自己的程序、把副本合回 / 扔掉、开项目、记钱、断开平台；MCP 里名字带
发送 / 发布 / 付款 / 下单 / 删除的——这个任务里第一次要用时，先翻一下记忆里有没有他立过的规矩
（“别”“不要”“先问我”“必须”……）。有：这一次先不做，把那几条摆给她，让她对一下再用同样的参数调用一次
（程序记得这一次已经对过，第二次直接放行）。没有：直接做，一点不耽误。

一个任务里同一个工具最多拦一次：方案的预算是“决策点多花的调用 ≤ 1 次”。
只读记忆，不写；拦下的那一次记一笔 precheck.held（运行账本）。
"""
from __future__ import annotations

import json
import re

HIGH = "high"

# 内置工具里做了就收不回来的（新加这种工具记得加进来；tests/test_precheck.py 守着这份名单）
HIGH_IMPACT_TOOLS = frozenset({
    "fix_myself",          # 改她自己的程序
    "workbench_finish",    # 副本里的改动合回他的文件
    "workbench_discard",   # 扔掉副本里的改动
    "start_venture",       # 开一个项目（会花钱、花时间）
    "venture_control",     # 暂停 / 结束项目
    "venture_money",       # 记一笔钱
    "disconnect_platform",  # 断开平台登录
})

# MCP 工具（别人写的，没法逐个标）：名字里带这些动作的按高影响处理
HIGH_NAME = re.compile(
    r"(^|[_\-.])(send|post|publish|pay|payment|purchase|buy|order|checkout|transfer|withdraw|refund|"
    r"delete|remove|drop|submit|reply|comment|tweet|merge)([_\-.]|$)", re.I)

# 12-05 云端记录：她一天用 PowerShell 99 次、cloudflare 执行 36 次、网页里直接跑代码 21 次（包括改他的代理配置），
# 名单只认“名字里带 send / delete…”，这些一次都没拦过。命令、代码类的工具名字说明不了做了什么，要看这一次的内容：
# 改东西的（删、改、装、停、写文件、改注册表、发 POST……）按“做了收不回来”，只读的（Get-、ls、cat、查询）照常直接做。
COMMAND_TOOL = re.compile(r"powershell|shell|bash|cmd|terminal|command|console", re.I)
CODE_TOOL = re.compile(r"run_code|execute|exec|evaluate|script|eval|sql|query", re.I)
FILES_TOOL = re.compile(r"filesystem|file_system", re.I)
COMMAND_CHANGES = re.compile(
    r"\b(?:Set|Remove|New|Move|Rename|Stop|Restart|Clear|Disable|Enable|Uninstall|Install|Register|Unregister|Add|Export|"
    r"Copy|Suspend|Resume|Reset|Send|Publish|Update|Grant|Revoke|Unblock|Expand|Compress|Mount|Dismount|Push|Save)-[A-Za-z]+"
    r"|\bStart-(?!Sleep)[A-Za-z]+|\bOut-File\b|\bWrite-(?!Host|Output|Verbose|Debug|Information|Warning|Error)[A-Za-z]+"
    r"|(?:^|[\s;&|(])(?:rm|del|erase|rmdir|rd|mv|move|ren|rename|xcopy|robocopy|mkdir|md|chmod|chown|kill|pkill|taskkill|shutdown|"
    r"cp|mklink|attrib|icacls|takeown|netsh|schtasks|setx|winget|choco|scoop|sudo|tee)(?=\s|$)"
    r"|\breg(?:\.exe)?\s+(?:add|delete|import|copy|restore)\b|\bsc(?:\.exe)?\s+(?:stop|start|delete|config|create)\b"
    r"|\b(?:pip|pip3|uv|npm|pnpm|yarn)\s+(?:install|uninstall|remove|add|i|publish)\b"
    r"|\bsed\s+-i|\.write_text\(|\.write_bytes\(|\bopen\([^)]*['\"][wax]b?\+?['\"]|\bos\.(?:remove|unlink|rename|replace)\(|\bshutil\.(?:rmtree|move|copy\w*)\("
    r"|\bgit\s+(?:push|reset|clean|checkout|commit|rebase|merge|rm|mv|restore|stash)\b"
    r"|-Method\s+['\"]?(?:Post|Put|Patch|Delete)\b|\s-X\s*['\"]?(?:POST|PUT|PATCH|DELETE)\b"
    r"|(?:^|\s)>{1,2}\s*(?!&|\$null|null\b)[\w$\"'./\\:~]",
    re.I)
CODE_CHANGES = re.compile(
    r"method\s*[:=]\s*['\"`](?:POST|PUT|PATCH|DELETE)['\"`]|\.(?:delete|create|update|edit|put|post|patch|remove|"
    r"submit|send|publish|purge|deploy|write|writeFile|unlink|rmdir|rename)\s*\(|\bfs\.\w*(?:write|unlink|rm|rename)",
    re.I)
CLICKS_CHANGES = re.compile(      # 网页里跑代码去点“发布 / 提交 / 付款……”的按钮，和直接点一样是在动手
    r"(?:getByText|getByRole|getByLabel|locator|querySelector\w*|\$\$?)\([^)]{0,80}(?:发布|提交|发送|确认|支付|付款|删除|购买|下单|领取|上架|保存|"
    r"publish|submit|send|delete|confirm|pay|buy|checkout|save)", re.I)
SQL_CHANGES = re.compile(
    r"\b(?:insert\s+into|update\s+[\w.\"]+\s+set|delete\s+from|drop\s+\w|alter\s+\w|truncate\s|grant\s|revoke\s|"
    r"create\s+(?:or\s+replace\s+)?(?:table|index|function|view|policy|trigger|schema|extension|type|role)\b)", re.I)
FILES_CHANGES = re.compile(r"\b(?:delete|remove|move|rename|write|overwrite|append|copy|create|mkdir)\b", re.I)


def _arg_text(args: dict) -> str:
    out = []
    for v in (args or {}).values():
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, (list, tuple)):
            out.extend(x for x in v if isinstance(x, str))
    return "\n".join(out)


def change_in(name: str, args: dict) -> str:
    """命令、代码、文件类工具：这一次的内容在改什么（删、改、装、停、写、发 POST……），返回认出来的那个动作，没在改就返回空。
    名字说明不了做了什么，看内容。动作用来区分“同一个工具的不同动手”：改配置和停服务各对一次规矩。"""
    n = name or ""
    text = _arg_text(args)
    if not text:
        return ""
    found = None
    if COMMAND_TOOL.search(n):
        found = COMMAND_CHANGES.search(text)
    elif CODE_TOOL.search(n):
        found = CODE_CHANGES.search(text) or CLICKS_CHANGES.search(text) or SQL_CHANGES.search(text)
    elif FILES_TOOL.search(n):
        found = FILES_CHANGES.search(" ".join(str(v) for k, v in (args or {}).items()
                                              if k.lower() in ("mode", "action", "operation", "op", "type")))
    return re.sub(r"\s+", " ", found.group(0)).strip().lower()[:40] if found else ""


# 他立过的规矩：记忆里带这些字的，才在动手前摆出来（不然随便一条沾边的事实都会把她拦下）
CAUTION = re.compile(r"别|不要|不许|不准|禁止|先问|先跟我|先和我|先告诉我|确认|必须|只能|一定要|千万|记得先")

MAX_ITEMS, MAX_CHARS = 3, 600

HOLD = ("【先别动手】{name} 做了就收不回来。动手前核对以下记忆，推测不能当作他的要求或授权：\n{items}\n"
        "都对得上，就用同样的参数再调用一次 {name}（这次直接执行）；对不上就换做法，或者先问他。")


def impact_of(name: str, read_only: bool, declared: str = "") -> str:
    if declared:
        return declared
    if name in HIGH_IMPACT_TOOLS:
        return HIGH
    if read_only:
        return "low"
    return HIGH if HIGH_NAME.search(name or "") else ""


def query_for(name: str, description: str, args: dict) -> str:
    try:
        arg_text = json.dumps(args or {}, ensure_ascii=False)
    except (TypeError, ValueError):
        arg_text = repr(args)
    return f"{name} {(description or '').splitlines()[0][:120] if description else ''} {arg_text[:300]}"


def rules_from(memories: list) -> list:
    """搜出来的记忆里，像规矩的那几条（带“别 / 不要 / 先问 / 必须”……）。"""
    return [m for m in memories if CAUTION.search(str(getattr(m, "content", "") or ""))][:MAX_ITEMS]


def hold_text(name: str, rules: list) -> str:
    from .obstacles import recall_text
    return HOLD.format(name=name, items=recall_text(rules, MAX_ITEMS, MAX_CHARS))

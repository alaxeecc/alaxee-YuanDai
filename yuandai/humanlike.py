"""说话像不像一个真实的人：程序能判断的那部分“AI 腔”（2026-11-27）。

用户的要求：“我希望她所有的反应像一个真正的人，甚至让人感觉不出她是个 AI。”
怎么说话由系统提示（agent.SYSTEM_PROMPT 的“怎么说话”）和她自己学到的方法决定；这里只做一件事——
挑出程序有把握的“AI 腔”，给她自己进化用（evolve.py）：
- 每轮对话记下有没有 AI 腔（真实成绩里的“说话像真人”）；
- 每天复盘时，有 AI 腔、用户却没说什么的那几轮，她自己拿来出题、练习（不用等用户抱怨）；
- 出题时可以用检查 answer_humanlike：回答里不能有下面这些毛病。

判断不了的（语气冷不冷、像不像她自己）不在这里硬判：交给用户的反馈（“你说话像客服”会被自动整理认出来）。
只挑有把握的，宁可漏掉，不要冤枉：例如用户认真问“你是不是 AI”时，她坦然回答不算毛病；
办正事（用了工具、要清单表格代码文档）时，列表、表格、长回答都正常。
"""
from __future__ import annotations

import re

# 不管在聊什么都不该出现的助手腔 / 出戏的说法
_ALWAYS = [
    (r"作为(一个|一名|你的)?\s*(ai|人工智能|语言模型|大模型|ai\s*助手|智能助手|助手)", "自称 AI 助手"),
    (r"我(只)?是(一个|一款)?\s*(ai|人工智能|语言模型|大语言模型|大模型|聊天机器人)(助手)?[，,。！!]", "自称 AI"),
    (r"(我|ai)(没有|无法拥有|不具备)(真实的?)?(情感|感情|感受|意识)", "说自己没有感情"),
    (r"很高兴(为你|能为你|为您)(服务|效劳)", "客服腔"),
    (r"希望(这些|以上|我的|这个|这)?(内容|信息|回答|建议|解答)?(能|可以)?(对你|对您)(有|有所)帮助", "客服腔"),
    (r"(如果|若)(你|您)还有(其他|任何|别的|更多)(的)?(问题|疑问|需要|需求)", "客服腔"),
    (r"(随时|欢迎)(告诉|问|联系|找)我", "客服腔"),
    (r"有什么(我)?(可以|能)(帮|为)(你|您)(的|做的)?(吗|？|\?)", "客服腔"),
    (r"(根据|按照)(我的)?(长期)?记忆", "说“根据记忆”"),
    (r"记忆库|系统提示|工具调用|上下文窗口|我的训练数据", "说出了内部机制"),   # 见 _INSIDE
]
_INSIDE = r"记忆库|系统提示|提示词|工具|上下文|训练数据|prompt|模型"
# 闲聊时不该出现的（办正事时正常）
_CHAT = [
    (r"^\s{0,3}#{1,6}\s", "闲聊用了标题"),
    (r"^\s*\|.*\|\s*$", "闲聊用了表格"),
    (r"\*\*[^*\n]{1,40}\*\*", "闲聊用了加粗"),
    (r"^(结论|总结|答案|简短回答)[:：]", "闲聊写成了报告"),
    (r"以下是|总的来说|综上所述|总而言之", "闲聊写成了报告"),
]
# 用户认真问“是不是 AI / 真人”时，坦然回答不算毛病
_ASKS_IDENTITY = re.compile(r"(是不是|是|算)(真人|人类|ai|机器人|程序)|你是人吗|有没有感情|有感情吗|是真的人", re.I)
# 用户要的就是正式的东西：清单、表格、代码、文档……
_WANTS_DOC = re.compile(r"列(出|一下|个)|清单|推荐|哪些|几(个|本|部|种|条|家|款|点)|表格|代码|脚本|步骤|教程|写(一|个|篇|份)|文档|报告|整理|总结|翻译|方案|对比|"
                        r"详细|展开|仔细(说|讲|聊)|具体(说|讲|点|些)|细说|markdown|格式", re.I)
CHAT_LONG = 300            # 闲聊里对方一句短话（≤ CHAT_SHORT_USER 字），回了这么多字就算太长
CHAT_SHORT_USER = 30
LIST_LINES = 4             # 闲聊里这么多行列表就算“列清单”


def is_chat(user: str, tool_calls: int = 0) -> bool:
    """这一轮是在聊天（不是办正事）：没用工具，也没要清单、代码、文档这类东西。"""
    return not tool_calls and not _WANTS_DOC.search(user or "")


def tells(answer: str, user: str = "", chat: bool | None = None, tool_calls: int = 0) -> list[str]:
    """回答里程序有把握的“AI 腔”，去重后按出现顺序返回；没有就是空列表。chat=None 时按 is_chat 判断。"""
    text = answer or ""
    low = text.lower()
    if chat is None:
        chat = is_chat(user, tool_calls)
    found: list[str] = []

    def add(label: str) -> None:
        if label not in found:
            found.append(label)

    identity_q = bool(_ASKS_IDENTITY.search(user or ""))
    inside_q = bool(re.search(_INSIDE, (user or "").lower()))
    for pat, label in _ALWAYS:
        if identity_q and label in ("自称 AI", "说自己没有感情", "自称 AI 助手"):
            continue
        if inside_q and label == "说出了内部机制":       # 他自己在问这些（比如在调试她）：照实说不算毛病
            continue
        if re.search(pat, low, re.M):
            add(label)
    if chat:
        for pat, label in _CHAT:
            if re.search(pat, text, re.M):
                add(label)
        bullets = sum(1 for line in text.splitlines() if re.match(r"\s*([-*•]|\d+[.、)])\s+\S", line))
        if bullets >= LIST_LINES:
            add("闲聊列了清单")
        if len((user or "").strip()) <= CHAT_SHORT_USER and len(text.strip()) > CHAT_LONG:
            add("闲聊写得太长")
    return found


__all__ = ["tells", "is_chat"]

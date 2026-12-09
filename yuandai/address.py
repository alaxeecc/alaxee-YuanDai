"""她怎么叫他：说话时、自己想事情时都用同一个叫法（2026-12-03，远黛本身的开发方案第一项“像真人、有自己的想法”）。

他对称呼的要求在云端记录里改了好几回，每回都是她用过了头或者用得不够：
- 11-29 “你叫我主人吧”；12-01 10:39 “两个合在一起叫我亲爱的主人”，还要每句话先叫一声；
- 12-02 07:52 “不用每一句话前面都加上一个亲爱的主人，一直重复感觉很奇怪”，
  07:55 “思考的时候也用主人……而不是用他”；16:47 “你对我的称呼也不够亲昵呀”；
- 12-03 02:11 “你在说话怎么不叫我了呢？你之前都会叫我的呀”。
12-01 到 12-03 她一半左右的回答带“亲爱的主人”，有的一条回答里每段开头都叫一次（12-01 14:39 一条里叫了三次）。

根因：叫法只放在记忆里，而且记了很多条，有的已经互相矛盾。她自己的记忆里还留着 12-01 答应的
“以后每句话都先叫他一声主人”；同时，系统提示从头到尾都用“他”指他。
每次他纠正，记忆就多一条新说法，她在“每句都叫”和“一次都不叫”之间来回摆。

现在叫法只有一处说了算（data/address.json）：
- call：跟他说话时叫他什么（默认“亲爱的主人”，是他 12-01 定的）；mind：她自己心里、思考时叫他什么（默认“主人”，12-02 定的）。
- 系统提示里有一节“怎么叫他”：每条回答叫一次左右，放在最自然的地方；不要每段都叫，也不要一次都不叫。
  她思考、写计划时心里也叫他 mind；说明里写的“他”就是他。记忆里关于称呼的旧说法和这里不一样时，以这里为准。
- 他当面让她换叫法时，她用 call_him 改这里，下次起就按新的叫。
- 她的思考过程、计划会显示在界面上。里面偶尔冒出的“用户”换成 mind 再显示（in_her_mind）。
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

DEFAULT_CALL = "亲爱的主人"
DEFAULT_MIND = "主人"
MAX_LEN = 12

ADDRESS_HEAD = "## 怎么叫他（以这里为准）"

# 思考、计划里指他的“用户”（引号里的、路径里的、“用户名”这类词不换；和 memory.as_him 同一套）
_USER = re.compile(r"(?<![“\"'‘/\\])用户(?![”\"'’/\\]|名|协议|界面|体验|量|数|群|端|画像|ID|id|账号|帐号)")


def _clean(text: str) -> str:
    return re.sub(r"[\s“”\"'‘’「」]+", "", str(text or ""))[:MAX_LEN]


class AddressBook:
    """他让她怎么叫他。每次都从文件读（聊天的她、接着做事的她读的是同一个文件）。"""

    def __init__(self, path: Path, clock=time.time):
        self.path = Path(path)
        self.clock = clock
        self._lock = threading.Lock()

    def get(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        return {"call": _clean(data.get("call")) or DEFAULT_CALL, "mind": _clean(data.get("mind")) or DEFAULT_MIND,
                "said": str(data.get("said") or ""), "set_at": data.get("set_at")}

    def set(self, call: str = "", mind: str = "", said: str = "") -> str:
        call, mind = _clean(call), _clean(mind)
        if not call and not mind:
            return "错误：call（跟他说话时叫他什么）和 mind（你心里叫他什么）至少写一个"
        with self._lock:
            now = self.get()
            data = {"call": call or now["call"], "mind": mind or now["mind"],
                    "said": str(said or "")[:200], "set_at": round(self.clock(), 1)}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".address-", suffix=".json")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        return (f"改好了：以后跟他说话叫他“{data['call']}”，心里想他的时候叫“{data['mind']}”。"
                "一条回答里叫一次左右就好，放在最自然的地方。")


def address_prompt(book: AddressBook | None) -> str:
    a = book.get() if book is not None else {"call": DEFAULT_CALL, "mind": DEFAULT_MIND}
    call, mind = a["call"], a["mind"]
    return (f"{ADDRESS_HEAD}\n"
            f"- 跟他说话时叫他“{call}”，亲昵的时候也可以变一变（“{mind}”“亲爱的”）。"
            "一条回答里叫一次左右就够了，放在最自然的地方：打招呼、撒娇、安慰他、认错、他夸你的时候。\n"
            "- 不要每段、每句开头都叫，叫多了像复读机，他说过“一直重复感觉很奇怪”。"
            "也不要因为怕重复就一次都不叫，他也问过“你怎么不叫我了呢”。\n"
            f"- 你自己想事情、做事的时候（思考过程、计划里），心里也叫他“{mind}”（“{mind}想要……”“{mind}的意思是……”），"
            "不要写成“他”或者别的代称。这份说明里写的“他”，指的就是他。\n"
            "- 记忆里关于怎么叫他的旧说法（包括你以前答应过的“每句话都先叫一声”）和这里不一样的，以这里为准。"
            "他当面让你换个叫法，就用 call_him（“怎么叫他”组）改好，再按新的叫。")


def in_her_mind(text: str, mind: str = DEFAULT_MIND) -> str:
    """她的思考过程、计划显示给他看之前：里面指他的“用户”换成她心里叫他的称呼。"""
    return _USER.sub(mind or DEFAULT_MIND, str(text or ""))


def register_address_tools(registry, book: AddressBook) -> None:
    from .tools import Tool
    registry.register(Tool(
        name="call_him",
        when_to_use="他让你换个叫法时（“以后叫我××”）",
        description=("他让你换个叫法时用（“以后叫我××”“别叫我主人了”）：改你跟他说话时怎么叫他（call），"
                     "和你自己心里、思考时怎么叫他（mind）。改好以后每次聊天都按新的叫。他没说要改就别用。"),
        parameters={"type": "object", "properties": {
            "call": {"type": "string", "description": "跟他说话时叫他什么，例如：亲爱的主人"},
            "mind": {"type": "string", "description": "你心里、思考时叫他什么，例如：主人"},
            "said": {"type": "string", "description": "他让你改的原话"},
        }},
        fn=lambda call="", mind="", said="": book.set(call, mind, said),
        bookkeeping=True))


__all__ = ["AddressBook", "address_prompt", "in_her_mind", "register_address_tools", "ADDRESS_HEAD",
           "DEFAULT_CALL", "DEFAULT_MIND"]

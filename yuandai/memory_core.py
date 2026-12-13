"""常记着的事：不管聊什么，她心里都该有的那些（2026-11-27）。

问题（tests/test_memory_core.py 的压力测试）：记忆多到放不进提示以后，只按“和这句话像不像”挑——
700 条记忆时，16 个日常问题里只有 5 个挑中了要用的那条。“晚上做什么菜好”挑不中“对花生过敏”，
“我对象最近加班好多”挑不中“女朋友叫苏晴”，“帮我解释一下通胀”挑不中“希望先说结论”。
一个真的熟人不会这样：你是谁、身边有谁、养了什么、住哪、身体有什么禁忌、你希望她怎么说话，
她不用“想起来”，一直就记着。

做法：
- 每条记忆另外记一个“常记着”（不改记忆本身：这是她对记忆的理解，和向量一样是缓存，
  放在 data/memory/core.json，删了会重新判断）。
- 谁来定：
  1. 后台的模型在空闲时把还没判断过的记忆分一分（自动整理完、每天复盘时；每次最多几十条），标准写在 PROMPT 里，宁缺毋滥；
  2. 他不得不提醒她（“我说过我对花生过敏啊”）：自动整理时发现的，那一条马上改成常记着，放进提示时排在前面
     （note_reminded；忘了一次就够了，一个真的朋友被提醒过一次就不会再忘）；
  3. 她自己在实践里发现：系统提示里没放、她却得用 search_memory 才找到的那条——同一条找了 NEEDED_TO_PROMOTE 次，
     就说明它该常记着（不用模型、不用用户）。
- 放进提示时，常记着的先放（最多 CORE_BUDGET 字，按“被找过几次 → 新的”排），剩下的字数再按和这句话的相关程度挑。
- 被否定、被新说法替代的自然就不在了（只看有效的记忆）。
- 他的资料（2026-12-03，远黛本身第四项）：他亲口给的填表资料——名字、邮箱、电话、地址、邮编这类——不等模型判断，
  一直放着（is_profile）。云端：他 12-03 18:08 念给她名字、邮箱、地址，她记下了（pi.memories），
  可之后 48 件事里只有 3 件放进了提示——下回填表她多半又得问一遍，或者翻记忆；记着的事不在心里，等于没记。
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path
import re
from typing import Any, Callable

CORE_BUDGET = 1500          # 常记着的事最多占多少字（总的记忆字数上限见 memory.PROMPT_BUDGET）
NEEDED_TO_PROMOTE = 2       # 不在提示里、却被 search_memory 找出来用了几次，就改成常记着
CLASSIFY_BATCH = 40         # 一次让模型判断几条
CLASSIFY_MAX = 120          # 一次空闲最多判断几条（记忆很多时分几次判断完，不一下子花很多钱）
PROFILE_BUDGET = 600        # 他的资料（填表用）最多占多少字：一般就一两条
PROFILE_KINDS = ("fact", "preference")
# 认得出是填表资料的：真有邮箱、手机号、门牌地址，或者写明了姓名 / 邮编 / 证件号（只说“手机号填不上”这种不算）
_PROFILE = [re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
            re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
            re.compile(r"(?:省|市|区|县|州).{0,24}(?:路|街|道|村|弄|巷|大厦|小区).{0,12}\d+\s*(?:号|室|栋|楼|弄)"),
            re.compile(r"(?:姓名|真名|全名|邮编|邮政编码)\s*[：:是为]?\s*[\w\u4e00-\u9fff]{2,}")]


def is_profile(m) -> bool:
    """他亲口给的填表资料（名字、邮箱、电话、地址、邮编…）：一直放进提示，不等模型判断。她猜的、查的不算。"""
    if getattr(m, "kind", "") not in PROFILE_KINDS or getattr(m, "source", "") != "user_stated":
        return False
    text = str(getattr(m, "content", "") or "")
    return any(p.search(text) for p in _PROFILE)

PROMPT = """你在帮远黛整理她对用户的记忆。远黛是用户很熟的人（像一个真实的朋友那样陪他聊天、帮他做事）。
下面是她记得的关于用户的一些事，每条前面方括号里是编号。请挑出“不管聊什么话题，一个很熟的朋友心里都一直记着”的那些：
- 他是谁：名字、年龄段、职业和在哪工作、住在哪；
- 身边重要的人和宠物：伴侣、家人、孩子、好朋友、宠物（名字、关系）；
- 健康和禁忌：过敏、不能吃的、身体情况、不想被提起的事；
- 他对远黛的要求：说话多长、什么语气、什么格式、不要做什么；
- 正在进行、持续好几周以上的大事：在备考、在找工作、在装修、怀孕……（带日期的写清楚）；
- 生日、纪念日这类每年都要记得的日子。
不要挑：一次性的经历、随口一提的小喜好（某次觉得某个菜好吃）、已经过去的短期安排、只和某个话题有关的细节。
宁缺毋滥：拿不准的不挑。
挑出的里面，属于“他对远黛的要求”（说话多长、先说什么、语气、格式、怎么称呼他、不要做什么）的，编号再另外列进 asks。
asks 里管回答长短的（“简短点”“一两句话就行”“别写那么长”），按他的意思换成一个回答字数的上限（中文字数，整数），
放进 limits——“简短”“短一点”一般 80 到 120 字，“一两句话”50 字左右；他说了具体字数的照他说的。不管长短的不放。

另外，明显不是真记忆的垃圾，编号列进 junk，并写一个原因：asr（语音识别转错：读不通、同音字乱接、半截话）、
typo（误输入：乱敲的字母、测试用的字、明显打错又没意思的）、not_memory（根本不是关于他的事：只是一句寒暄、一个指令、一段报错）。
只要能读出一个关于他的意思（哪怕很小、哪怕说得不清楚），就不是垃圾，不要列。拿不准的不列。

只输出一个 JSON 对象，不要输出其他文字：{{"core": ["编号", ...], "asks": ["编号", ...], "limits": {{"编号": 字数}}, "junk": {{"编号": "asr"}}}}

{items}"""


class CoreIndex:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.last_prompt: set[str] = set()     # 这一轮放进提示的记忆（search_memory 找到的不在里面，才算“得自己去找”）
        self._data: dict | None = None
        self._stamp: tuple[float, int] | None = None     # 读进来时文件的修改时间和大小

    def _file_stamp(self) -> tuple[float, int] | None:
        try:
            st = self.path.stat()
            return (st.st_mtime, st.st_size)
        except OSError:
            return None

    # ---------- 存取 ----------
    def _load(self) -> dict:
        # 文件被别处换掉了（12-05 起跟着账号同步：另一台电脑上她记住的拉下来了）→ 重新读，不拿旧的盖回去
        if self._data is not None and self._file_stamp() != self._stamp:
            self._data = None
        if self._data is None:
            self._stamp = self._file_stamp()
            try:
                self._data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._data = {}
            self._data.setdefault("items", {})
        return self._data

    def _save(self) -> None:
        data = self._load()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".core-", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, self.path)
        self._stamp = self._file_stamp()

    def info(self, memory_id: str) -> dict:
        with self._lock:
            return dict(self._load()["items"].get(memory_id) or {})

    def is_core(self, memory_id: str) -> bool:
        return bool(self.info(memory_id).get("core"))

    # ---------- 放进提示时用 ----------
    def pick(self, memories: list, budget: int = CORE_BUDGET) -> list:
        """有效记忆里常记着的，按“被找过几次多 → 新”排，放到 budget 字为止。
        他的资料（is_profile）另外先放，最多 PROFILE_BUDGET 字（新的在前：他改过地址，新的那条先放）。"""
        profile, used_p = [], 0
        for m in sorted((m for m in memories if is_profile(m)), key=lambda m: m.created_at, reverse=True):
            cost = len(m.content) + 30
            if used_p + cost <= PROFILE_BUDGET:
                profile.append(m)
                used_p += cost
        taken = {m.id for m in profile}
        with self._lock:
            items = self._load()["items"]
            core = [m for m in memories if (items.get(m.id) or {}).get("core") and m.id not in taken]
            # 他对她的要求排最前：常记着的多了放不下时，最不能丢的是“怎么跟他说话”；再是他提醒过她的（忘过一次的）
            core.sort(key=lambda m: (m.source == "user_stated" and bool((items.get(m.id) or {}).get("ask")),
                                     int((items.get(m.id) or {}).get("reminded") or 0),
                                     int((items.get(m.id) or {}).get("needed") or 0), m.created_at), reverse=True)
        out, used = list(profile), used_p          # 算在常记着的字数里
        for m in core:
            cost = len(m.content) + 30
            if used + cost <= budget:
                out.append(m)
                used += cost
        return out

    def limits(self, memories: list) -> dict[str, int]:
        """这些记忆里，管回答长短的要求换成的字数上限（后台的模型按他的原话定的）：{编号: 字数}。
        “简短”这种词她记得也照着写了“结论：”，还是写了 444、261、257 字；给一个数，回答前就知道这次写多少。"""
        with self._lock:
            items = self._load()["items"]
            out = {}
            for m in memories:
                it = items.get(m.id) or {}
                if m.source == "user_stated" and it.get("core") and it.get("ask") and int(it.get("limit") or 0) > 0:
                    out[m.id] = int(it["limit"])
            return out

    def asks(self, memories: list) -> set[str]:
        """这些记忆里，哪些是“他对远黛的要求”（后台的模型判断的）。放进提示时单独放在最后、每次照做。"""
        with self._lock:
            items = self._load()["items"]
            return {m.id for m in memories if m.source == "user_stated"
                    and (items.get(m.id) or {}).get("core") and (items.get(m.id) or {}).get("ask")}

    # ---------- 她在实践里发现 ----------
    def note_found(self, ids: list[str]) -> list[str]:
        """search_memory 找出来的（不在这一轮的提示里）：记一次“得自己去找”；到次数了改成常记着。返回刚改成常记着的。"""
        promoted = []
        with self._lock:
            items = self._load()["items"]
            for mid in ids:
                if mid in self.last_prompt:
                    continue
                it = items.setdefault(mid, {})
                it["needed"] = int(it.get("needed") or 0) + 1
                if not it.get("core") and it["needed"] >= NEEDED_TO_PROMOTE:
                    it.update(core=True, by="use", at=time.time())
                    promoted.append(mid)
            if ids:
                self._save()
        return promoted

    def note_reminded(self, ids: list[str]) -> list[str]:
        """他不得不提醒她的（自动整理时发现）：马上改成常记着、记一次。返回刚改成常记着的。"""
        promoted = []
        with self._lock:
            items = self._load()["items"]
            for mid in ids:
                it = items.setdefault(mid, {})
                it["reminded"] = int(it.get("reminded") or 0) + 1
                if not it.get("core"):
                    it.update(core=True, by="reminded", at=time.time())
                    promoted.append(mid)
            if ids:
                self._save()
        return promoted

    # ---------- 后台的模型判断 ----------
    def pending(self, memories: list) -> list:
        with self._lock:
            items = self._load()["items"]
            # 还没判断过的；以及以前判断成常记着、但那时还不分“是不是对她的要求”的（2026-11-28 加的 asks），再判断一次
            # 2026-11-28 又加了 limits（管长短的要求换成字数）：以前判断成“要求”的，补判一次
            # 2026-12-05 加了 junk（不是记忆的垃圾）：以前判断过的也补判一次（jv）
            return [m for m in memories if "by" not in (items.get(m.id) or {}) or "jv" not in (items.get(m.id) or {})
                    or ((items.get(m.id) or {}).get("core") and "ask" not in (items.get(m.id) or {}))
                    or ((items.get(m.id) or {}).get("ask") and "limit" not in (items.get(m.id) or {}))]

    def classify(self, memories: list, llm_getter: Callable[[], Any], limit: int = CLASSIFY_MAX,
                 should_stop: Callable[[], bool] | None = None,
                 on_junk: Callable[[list[tuple[str, str]]], None] | None = None) -> int:
        """还没判断过的有效记忆，让模型分一分。返回这次判断了几条。模型出错就留着下次再判断。
        on_junk：模型认为不是记忆的垃圾 [(编号, "junk:asr" / "junk:typo" / "junk:not_memory")]，由调用方决定清不清。"""
        from .memory_keeper import _parse_json
        from .usage import as_purpose
        todo = self.pending(memories)[:limit]
        done = 0
        for i in range(0, len(todo), CLASSIFY_BATCH):
            if should_stop and should_stop():
                break
            batch = todo[i:i + CLASSIFY_BATCH]
            text = "\n".join(f"[{m.id}] {m.content}" for m in batch)
            llm = llm_getter()
            resp = as_purpose("整理记忆", lambda: llm.chat([{"role": "user", "content": PROMPT.format(items=text)}], None))
            try:
                data = _parse_json((resp or {}).get("content") or "")
            except ValueError:
                data = None
            if not isinstance(data, dict) or not isinstance(data.get("core"), list):
                continue                             # 没按格式回答：这批留着下次再判断
            chosen = {str(x) for x in data["core"]}
            asks = {str(x) for x in data.get("asks") or []} if isinstance(data.get("asks"), list) else set()
            asks.intersection_update(m.id for m in batch if m.source == "user_stated")
            limits = {}
            for k, v in (data.get("limits") or {}).items() if isinstance(data.get("limits"), dict) else []:
                try:
                    n = int(v)
                except (TypeError, ValueError):
                    continue
                if 20 <= n <= 2000:                  # 太离谱的数不收
                    limits[str(k).strip("[] ")] = n
            ids = {m.id for m in batch}
            junk = []
            for k, why in (data.get("junk") or {}).items() if isinstance(data.get("junk"), dict) else []:
                k, why = str(k).strip("[] "), str(why).strip().lower()
                if k in ids and k not in chosen and why in ("asr", "typo", "not_memory"):   # 挑成常记着的不可能是垃圾
                    junk.append((k, "junk:" + why))
            now = time.time()
            with self._lock:
                items = self._load()["items"]
                for m in batch:
                    it = items.setdefault(m.id, {})
                    if it.get("by") in ("use", "reminded"):   # 实践里发现的 / 他提醒过的：以实践为准（常记着不变），只补上是不是要求
                        it["ask"] = m.id in asks
                    else:
                        it.update(core=m.id in chosen, ask=m.id in chosen and m.id in asks, by="model", at=now)
                    it["limit"] = limits.get(m.id, 0) if it.get("ask") else 0
                    it["jv"] = 1
                junk = [(k, why) for k, why in junk if (items.get(k) or {}).get("by") not in ("use", "reminded")]   # 用过 / 被提醒过的是真的
                self._save()
            if junk and on_junk:
                on_junk(junk)
            done += len(batch)
        return done

    def stats(self) -> dict:
        with self._lock:
            items = self._load()["items"]
            return {"core": sum(1 for x in items.values() if x.get("core")),
                    "by_use": sum(1 for x in items.values() if x.get("core") and x.get("by") == "use"),
                    "by_reminded": sum(1 for x in items.values() if x.get("core") and x.get("by") == "reminded"),
                    "judged": sum(1 for x in items.values() if "by" in x)}


__all__ = ["CoreIndex", "CORE_BUDGET", "NEEDED_TO_PROMOTE"]

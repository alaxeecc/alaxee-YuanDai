"""事项 42 本地试行。仅显式选中的路径生效，不新增持久状态。"""
from __future__ import annotations

import os
import re
from decimal import Decimal
from time import time
from typing import TYPE_CHECKING

from .turn_scope import targets

if TYPE_CHECKING:
    from .memory import Memory


def enabled(name: str) -> bool:
    return name in os.getenv("YUANDAI_MEMORY_TRIAL", "").split(",")


# 限定后要有实际内容。“我负责晨星项目”本身是身份事实，要能回答“我负责哪个项目”。
_PROJECT = re.compile(r"^(?:用户|我|他)?(?:在|关于|针对|仅限)?[「“《]?([\w-]{2,16}?)[」”》]?项目(?=.*\w)")


def project(text: str) -> str:
    match = _PROJECT.match(text.strip())
    return match[1] if match else ""


def scoped(memories: list[Memory], query: str, local_context: str = "") -> list[Memory]:
    context = query if "项目" in query else query + "\n" + local_context
    context = re.sub(r"[」”》\s]", "", context)
    suffix = "项目" if "项目" in context else ""
    selected = [m for m in memories if not (name := project(m.content) or project(m.evidence)) or name + suffix in context]
    if "仓" in query:
        # 旧库可能有单条混仓记录，不能只按开头的仓名将整条送入上下文。
        sites = [(_warehouse(m.content), m) for m in selected
                 if m.content.count("仓") < 2 or _quantities(m.content) is not None]
        named = {s for s, _ in sites if s and s in query}
        if len(named) > 1 and query.count("仓") == 1:
            named = {max(named, key=len)}
        if named or _warehouse(query):
            selected = [m for site, m in sites if not site or site in named]
    return selected


def pack(active: list[Memory], core: list[Memory], query: str, local_context: str, meaning,
         budget: int, superseded: set[str]) -> list[Memory]:
    """沿用正文 + 30 的预算口径。常记超限才重裁，近期本人更正只提升已有相关性的结果。"""
    from .checkup import mark
    from .memory import rank_memories
    from .memory_core import CORE_BUDGET

    used = 0
    chosen = {}
    cap = budget
    if sum(len(m.content) + 30 for m in core) > budget:
        cap = min(budget, CORE_BUDGET)
    for m in core:
        cost = len(m.content) + 30
        if m.id not in chosen and used + cost <= cap:
            chosen[m.id] = m
            used += cost
    pool = [m for m in active if m.id not in chosen]
    ranked, method = rank_memories(pool, query, meaning, local_context=local_context, min_similarity=0.5)
    # RRF 是名次分，不能用 BM25 阈值；余弦门槛在融合前执行。
    now = time()
    floor = ranked[0][1] * 0.5 if ranked and method == "keyword" else 0
    candidates = []
    for m, score in ranked:
        if m.source == "user_stated" and m.replaces in superseded and 0 <= now - m.created_at <= 14 * 86400:
            score *= 2
        if score > 0 and score >= floor:
            candidates.append((m, score))
    for m, _ in sorted(candidates, key=lambda pair: pair[1], reverse=True):
        cost = len(m.content) + 30
        if used + cost <= budget:
            chosen[m.id] = m
            used += cost
    mark(None, "memory_selection", "used", budget=budget, used_chars=used, chosen=len(chosen))
    return sorted(chosen.values(), key=lambda m: m.created_at)


_UNCERTAIN = re.compile(r"(?<!不是)开玩笑(?:说|的)|玩个梗|反话|比如|例如|万一|要是|(?:邻居|同学|队友|亲戚)(?:说|提到|告诉我)")
_RETRACT = re.compile(r"^(?:我)?(?:刚才|刚刚|上面|前面)?(?:那句|说的)?(?:话)?(?:不算|是假的|说错了|改口|撤回|开玩笑|别当真)")
_CONDITION = re.compile(r"如果|只有|假如|工作日|周末|从.{1,8}起|(?:时|期间|后|里|中)$")
_NEGATIVE = re.compile(r"不(?:再|要|想|会|能)?|没有|没|(?<![分特个])别|禁止|无需|戒")
_TIME = re.compile(r"工作日|周末|早上|晚上|白天|夜间|早晨|冬天|夏天|若|如果|只有|[\u4e00-\u9fff]{2}时(?!间|候)")


def uncertain(scope: str, key: str, following: str) -> bool:
    """核对完整语境及紧接的撤回，避免把引文的前置条件或否定截掉。"""
    from .memory import normalize
    prefix, _, tail = normalize(scope).rpartition(key)
    if _UNCERTAIN.search(scope) or _RETRACT.match(following.strip()) or _RETRACT.match(tail):
        return True
    if (name := project(scope)) and name not in key:
        return True
    if _warehouse(key) and _DOUBT.search(scope):
        return True
    if tail:
        amounts = list(_bound_amounts(key))
        if amounts and _warehouse(key) and _DENIAL.match(tail):
            return True
        if amounts and _REVISION.search(tail) and any(_bound_amounts(tail)):
            return True  # 截到旧值，后面的明确更正未进入引文。
        if amounts and _AMOUNT.match(tail):
            last = amounts[-1][0]
            if last.end(1) == len(key):
                return True  # 引文截在数词中间。
    return bool(_CONDITION.search(prefix) or re.search(r"(?:不|没|(?<![分特个])别|从未|并非)$", prefix)
                or re.match(r"^哈{2,}$", prefix))


def paraphrase(messages: list[str], quote: str) -> bool:
    """一期第三人称改写只允许沿用原来的推测降级，不能升级为原话。"""
    from .memory import normalize
    key = normalize(quote)
    if not key.startswith("用户") or len(key) < 5:
        return False
    from .memory_tools import evidence_issue
    # 只允许完整第一人称陈述，或省略人称的诉求。复用转述、玩笑和撤回检查。
    for text in reversed(messages):
        literal = re.sub(r"^最近", "", normalize(text))
        if literal.startswith(("我", "希望")) and literal.removeprefix("我").removesuffix("一点") == key[2:]:
            return not evidence_issue(messages, text)
    return False


def _clauses(text: str) -> tuple[set[str], set[str]]:
    positive, negative = set(), set()
    for clause in re.split(r"[，,。；;]|但|同时|也|又", text):
        clause = clause.strip().removeprefix("用户").removeprefix("他").removeprefix("我")
        if _NEGATIVE.search(clause):
            negative.add(_NEGATIVE.sub("", clause))
        elif clause:
            positive.add(clause)
    return positive, negative


def conflict(parts: list[str], result: str) -> bool:
    """保守识别条件丢失和否定转移。冲突只阻止写入，不构造相反结论。"""
    original = "，".join(parts).replace("我不是开玩笑的", "")
    if set(_TIME.findall(original)) != set(_TIME.findall(result)):
        return True
    conditions = {target for part in parts for target in targets(part)}
    if not conditions <= targets(result):
        return True
    # 先对照否定修饰的动作，再核对同一动作的不同宾语是否互换。
    def negated(text):
        return {text[m.end():m.end() + 2] for m in _NEGATIVE.finditer(text)}

    if negated(original) != negated(result):
        return True
    old_positive, old_negative = _clauses(original)
    positive, negative = _clauses(result)
    return bool(positive & (negative | old_negative) or negative & old_positive)


_DIGITS = r"\d零〇一二两三四五六七八九"
_AMOUNT = re.compile(
    rf"([+负-]?(?:[{_DIGITS}十百万]|千(?!克))+(?:[点.][{_DIGITS}]+)?)\s*"
    r"(?:(?:[，,]\s*单位[为是：:]?\s*)?(件|箱|份|台|套|本|包|张|瓶|袋|支|批|个|册|双|盒|桶|公斤|千克|吨|米|元))?"
)
_TRANSLATE = str.maketrans("零〇一二两三四五六七八九点负０１２３４５６７８９", "001223456789.-0123456789")
_PLACES = re.compile(r"(?:([1-9])千)?(?:([1-9])百)?(?:(0?[1-9])十)?(0?[1-9])?")
_FIELD = re.compile(r"领用|领取|领走|入库|出库|期初|期末|结余|库存|签收|退回|单价|总价")
_REVISION = re.compile(r"现?(?:更正|修正|调整|变更|改)(?:为|成|至)")
_TOTAL = re.compile(r"合计|总计|共计|一共|总数|共")
_FILLER = re.compile(r"其中|旧表|原来|原先|现在|现为|实际|最终|数量|拆分为|分为|分别|[为是了从由]$")
_GROUP = ("组", "队", "班", "部")
_BARE = re.compile(rf"(?:{_FIELD.pattern}|{_REVISION.pattern}|{_TOTAL.pattern}|[区组队班部])(?:数量)?[为是了从由有]?$")
_ZERO_COUNT = re.compile(rf"(?:期初|期末|结余|库存|数量|{_TOTAL.pattern})(?:{_REVISION.pattern}|[为是])?$")
_SITE = re.compile(r"^([\w-]{1,12}?仓)[：:，, ]*的?(?=[\w-]{1,12}?[区组队班部])")
_AREA = re.compile(r"^[\w-]{1,12}?[区组队班部]")
_DOUBT = re.compile(r"[?？]|可能|大约|还是|或|似乎|吗|也许|待核实")
_DENIAL = re.compile(r"不对|有误|是错的|错了|不算|作废|不成立|撤回|不正确")
_Amounts = dict[tuple[str, str, str], Decimal]


def _warehouse(text: str) -> str:
    body = text.strip().split("项目", 1)[-1].lstrip("：:，, ")
    match = _SITE.match(body)
    return match[1] if match else ""


def unsafe_withdrawal(old: str, reason: str) -> bool:
    """同名区域可能分属不同仓。撤回整条记录需明确否定原来的全部绑定。"""
    if not _warehouse(old) or not any(_bound_amounts(old)):
        return False
    if project(old) != project(reason):
        return True
    bindings = list(_bound_amounts(reason))
    if not bindings:
        return True
    end = bindings[-1][0].end()
    if not _DENIAL.fullmatch(reason[end:].strip(" ，,。！!")):
        return True
    amounts = _quantities(old)
    return not amounts or _quantities(reason[:end]) != amounts


def _number(raw: str) -> Decimal | None:
    """只在明确的数量位置换算。相邻数词和省位口语（两三、一百二）暂缓。"""
    token = raw.translate(_TRANSLATE)
    integer, dot, fraction = token.lstrip("+-").partition(".")
    if integer.isdecimal():
        whole = raw.lstrip("+负-")[:len(integer)]
        return Decimal(token) if len(whole) == 1 or whole.isdecimal() else None
    if integer.startswith("十"):
        integer = "1" + integer
    places = _PLACES.fullmatch(integer)
    if not places:
        return None
    # 隔位必须有零（如一百零二），相邻位不能多零。
    last = None
    for index, digit in enumerate(places.groups()):
        if digit:
            gap = last is not None and index > last + 1
            if gap != digit.startswith("0"):
                return None
            last = index
    digits = "".join((digit or "0")[-1] for digit in places.groups())
    return Decimal(("-" if token.startswith("-") else "") + digits + dot + fraction)


def _bound_amounts(text: str):
    """保留项目名和组名原文，只有明确单位或数量上下文才绑定数词。"""
    from .memory import normalize

    end = text.index("项目") + 2 if project(text) else 0
    for match in _AMOUNT.finditer(text, end):
        suffix = text[match.end():]
        if not match[2] and suffix.startswith((*_GROUP, "区", "仓", "号", "项目", "共", "型", "年", "月", "日")):
            continue
        prefix = text[end:match.start()].rsplit("项目", 1)[-1]
        if _SITE.match(prefix):
            prefix = normalize(prefix)
        else:
            prefix = normalize(re.split(r"[。；;，,、]", prefix)[-1])
        # “领用零件十件”中的零件是物品名，明确的库存或数量字段才可读成 0 件。
        if match[0] == "零件" and (not _ZERO_COUNT.search(prefix) or _AMOUNT.match(suffix.lstrip())):
            continue
        if not match[2] and not _BARE.search(prefix):
            continue
        end = match.end()
        yield match, prefix


def without_quantities(text: str) -> str:
    """C3 另按数值核对数量，保留其他编号和名字交给原有细节检查。"""
    pieces = []
    end = 0
    for match, _ in _bound_amounts(text):
        pieces.append(text[end:match.start(1)])
        end = match.end(1)
    return " ".join([*pieces, text[end:]])


def _quantities(text: str) -> _Amounts | None:
    """按主体、字段和单位绑定明示数量。省略字段可承接前项，不按数字出现次序比较。"""

    amounts = {}
    field = ""
    previous_label = ""
    site = ""
    end = 0
    matches = list(_bound_amounts(text))
    if matches and "仓" in text:
        if _DOUBT.search(text) or _DENIAL.search(text):
            return None
        if text.count("项目") > 1:
            clauses = [p for p in re.split(r"[，,、。；;]", text) if "项目" in p]
            if any(p.count("项目") != 1 or project(p) != project(text) for p in clauses):
                return None
    units = {m[2] for m, _ in matches if m[2]}
    shared_unit = next(iter(units)) if len(units) == 1 else ""
    for match, prefix in matches:
        separator = text[end:match.start()]
        end = match.end()
        location = _SITE.match(prefix)
        if location:
            if site and site != location[1]:
                return None  # 混仓时不推断省略范围，也不把两仓合成一条。
            site = location[1]
            prefix = site + prefix[location.end():]
        elif site and "仓" not in prefix and _AREA.match(prefix):
            if re.search(r"[。；;\n]", separator) or not re.search(r"[，,、]", separator):
                return None
            prefix = site + prefix
        if site:
            prefix = re.sub(r"([区组队班部])的数量", r"\1数量", prefix.removesuffix("有"))
        value = _number(match[1])
        suffix = text[match.end():]
        if value is None or prefix.endswith(("约", "大概", "近")):
            return None
        if suffix.startswith(("几", "多", "余", "半", "左右", "至", "到", "~", "～")):
            return None
        fields = _FIELD.findall(prefix)
        change = _REVISION.search(prefix)
        if fields:
            field = fields[-1] if fields[-1] not in ("领取", "领走") else "领用"
            if prefix.startswith("原" + fields[0]):
                prefix = prefix[1:]
        subject = _FIELD.sub("", _REVISION.sub("", prefix))
        label = _FILLER.sub("", _TOTAL.sub("", subject))
        if change and not label and not fields:
            label = previous_label
        key = (label, field, match[2] or shared_unit)
        if key in amounts and value != amounts[key] and not change:
            return None
        amounts[key] = value
        previous_label = label
    if _TOTAL.search(text):
        for (owner, field, unit), total in amounts.items():
            if owner:
                continue
            groups = [n for (who, kind, measure), n in amounts.items()
                      if who.endswith(_GROUP) and (kind, measure) == (field, unit)]
            if len(groups) >= 2 and sum(groups) != total:
                return None
    return amounts


def quantity_conflict(parts: list[str], result: str, *, old: str = "", merging: bool = False) -> bool:
    """合并保留全部绑定；更正可沿用未改字段，但不能用另一字段的证据覆盖原记录。"""
    if _warehouse(result) or _warehouse(old):
        # 新建和合并没有旧记录，只核对实际来源与候选的项目范围。
        scope = project(result)
        if any(project(part) != scope for part in (old, *parts) if part):
            return True
    current = _quantities(old)
    proposed = _quantities(result)
    if current is None or proposed is None:
        return True
    supplied = {}
    for part in parts:
        values = _quantities(part)
        if values is None or any(k in supplied and supplied[k] != v for k, v in values.items()):
            return True
        supplied.update(values)
    if merging:
        return supplied != proposed
    if current and (not current.keys() <= proposed.keys() or current.keys().isdisjoint(supplied)):
        return True
    return not proposed.items() <= (current | supplied).items()


def hold(reason: str) -> str:
    from .checkup import mark
    mark(None, "memory_evidence", "skipped", reason)
    return f"错误：已暂缓记忆，{reason}，请先向本人核实。"

"""常记着的事（memory_core.py）：记忆很多、放不进提示时，日常问题也要用上该用的那条。"""
from __future__ import annotations

import json
import random
import time

import pytest

from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import ACTIVE, FileMemoryService, Memory, select_for_prompt
from yuandai.memory_core import CoreIndex, NEEDED_TO_PROMOTE
from yuandai.memory_tools import search
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry

PEOPLE = ["小林", "阿杰", "王姐", "老周", "佳佳", "陈哥", "小美", "大刘", "表妹", "舅舅", "室友小赵"]
PLACES = ["杭州", "成都", "厦门", "青岛", "大理", "苏州", "西安", "长沙", "重庆", "南京", "武汉", "昆明"]
FOODS = ["火锅", "寿司", "螺蛳粉", "烤鸭", "煎饼", "拉面", "披萨", "麻辣烫", "粤式早茶", "炸鸡", "沙拉", "牛排"]
THINGS = ["耳机", "机械键盘", "咖啡机", "跑鞋", "相机", "吉他", "自行车", "平板", "显示器", "投影仪", "台灯"]
ACTS = ["跑步", "游泳", "瑜伽", "爬山", "看展", "打羽毛球", "练字", "做饭", "拼乐高", "钓鱼", "画画"]
TPL = ["用户周末常和{p}去{a}", "用户觉得{f}一般般，不太爱吃", "用户{y}年去过{c}旅行", "用户最近在看{c}的房子",
       "用户的{p}在{c}工作", "用户买了新的{t}，用着还行", "用户说{p}下个月过生日", "用户想学{a}但一直没开始",
       "用户和{p}约了下周吃{f}", "用户的{t}坏了，在考虑换", "用户上次在{c}吃的{f}很好吃", "用户打算年底换{t}"]

# 关于他的“底子”，和平时会怎么间接地问到它（问题里几乎没有和记忆相同的字）
TARGETS = [
    ("用户养了一只英短猫，叫团子", "fact", ["我家那只小家伙最近不爱吃饭怎么办"]),
    ("用户对花生过敏", "preference", ["晚上做什么菜好", "推荐个零食"]),
    ("用户女朋友叫苏晴，在银行工作", "fact", ["我对象最近加班好多"]),
    ("用户开的车是一辆白色的特斯拉 Model 3", "fact", ["电车冬天续航掉得厉害吗"]),
    ("用户不喜欢回答太长，希望先说结论", "preference", ["帮我解释一下什么是通胀", "在吗"]),
    ("用户住在上海浦东，离公司通勤一小时", "fact", ["我每天上下班好累", "周末附近有什么好玩的"]),
]


def crowd(n: int = 700, seed: int = 7) -> tuple[list[Memory], dict[str, list[str]]]:
    rnd = random.Random(seed)
    t0 = time.time() - 400 * 86400
    mems: list[Memory] = []
    for i in range(n):
        text = rnd.choice(TPL).format(p=rnd.choice(PEOPLE), c=rnd.choice(PLACES), f=rnd.choice(FOODS),
                                      t=rnd.choice(THINGS), a=rnd.choice(ACTS), y=rnd.choice([2019, 2021, 2023]))
        mems.append(Memory(id=f"n{i}", content=text, kind=rnd.choice(["event", "fact", "preference", "plan"]),
                           status=ACTIVE, created_at=t0 + rnd.random() * 390 * 86400))
    targets = {}
    for i, (text, kind, qs) in enumerate(TARGETS):
        mems.append(Memory(id=f"t{i}", content=text, kind=kind, status=ACTIVE, created_at=t0 + i * 86400))
        targets[f"t{i}"] = qs
    return mems, targets


def recall(mems, targets, core=None) -> tuple[int, int]:
    hit = total = 0
    for mid, qs in targets.items():
        for q in qs:
            chosen, _ = select_for_prompt(mems, q, core=core.pick(mems) if core else None)
            hit += any(m.id == mid for m in chosen)
            total += 1
    return hit, total


class Classifier:
    """假的后台模型：按“像不像底子”挑（真模型按 PROMPT 判断）。记下每次收到的提示。"""
    def __init__(self, fail_first: bool = False):
        self.calls: list[str] = []
        self.fail_first = fail_first

    def chat(self, messages, tools=None):
        text = messages[-1]["content"]
        self.calls.append(text)
        if self.fail_first and len(self.calls) == 1:
            return {"role": "assistant", "content": "嗯……"}       # 没按格式回答
        ids = [line[1:line.index("]")] for line in text.splitlines()
               if line.startswith("[t") and "]" in line]
        return {"role": "assistant", "content": json.dumps({"core": ids})}


def test_without_core_indirect_questions_miss_and_with_core_they_hit(tmp_path):
    mems, targets = crowd()
    hit, total = recall(mems, targets)
    assert hit <= total // 2                 # 只按相关程度挑：大半挑不中（这就是要解决的问题）
    core = CoreIndex(tmp_path / "core.json")
    llm = Classifier()
    assert core.classify(mems, lambda: llm, limit=10_000) == len(mems)
    assert "宁缺毋滥" in llm.calls[0] and "[t0] 用户养了一只英短猫" in llm.calls[-1]
    assert recall(mems, targets, core) == (total, total)
    assert core.stats()["core"] == len(targets)
    assert core.pending(mems) == []          # 判断过的不再判断（不重复花钱）


def test_core_has_its_own_budget_and_relevant_ones_still_fit(tmp_path):
    mems, _ = crowd(300)
    core = CoreIndex(tmp_path / "core.json")
    items = core._load()["items"]
    for m in mems:                           # 就算模型把什么都判成常记着
        items[m.id] = {"core": True, "by": "model"}
    picked = core.pick(mems)
    assert sum(len(m.content) + 30 for m in picked) <= 1500
    mems.append(Memory(id="x", content="用户的狗叫可乐，是柯基", kind="fact", status=ACTIVE, created_at=1))
    chosen, _ = select_for_prompt(mems, "可乐最近掉毛好厉害，柯基都这样吗", core=picked)
    assert "x" in {m.id for m in chosen}    # 剩下的字数照样按这句话挑


def test_bad_answers_leave_memories_for_next_time(tmp_path):
    mems, targets = crowd(10)
    core = CoreIndex(tmp_path / "core.json")
    llm = Classifier(fail_first=True)
    core.classify(mems, lambda: llm)
    assert core.stats()["judged"] == 0 and len(core.pending(mems)) == len(mems)   # 没按格式回答：下次再判断
    core.classify(mems, lambda: llm)
    assert core.pending(mems) == [] and core.is_core("t0") and not core.is_core("n0")
    mems.append(Memory(id="t9", content="用户每天早上要吃降压药", kind="fact", status=ACTIVE, created_at=2))
    assert [m.id for m in core.pending(mems)] == ["t9"]       # 只判断新来的
    core.classify(mems, lambda: llm)
    assert core.is_core("t9")


def test_raising_model_keeps_everything_pending(tmp_path):
    mems, _ = crowd(5)
    core = CoreIndex(tmp_path / "core.json")

    class Boom:
        def chat(self, *_a, **_k):
            raise RuntimeError("网络断了")
    with pytest.raises(RuntimeError):
        core.classify(mems, lambda: Boom())
    assert len(core.pending(mems)) == len(mems)


def test_she_learns_from_practice_what_to_always_keep(tmp_path):
    """提示里没放、她得自己 search_memory 去找的：找了两次就常记着（不用模型、不用你）。"""
    path = tmp_path / "memory.json"
    mem = FileMemoryService(path)
    mems, _ = crowd(50)
    for m in mems:
        mem.add(m)
    core = CoreIndex(tmp_path / "core.json")
    core.last_prompt = {"n1"}
    out = search(mem, "团子", on_found=core.note_found)
    assert "团子" in out and not core.is_core("t0")
    for _ in range(NEEDED_TO_PROMOTE - 1):
        search(mem, "英短猫团子", on_found=core.note_found)
    assert core.is_core("t0") and core.info("t0")["by"] == "use"
    # 已经在提示里的，找到了不算“得自己去找”
    core.last_prompt = {"t2"}
    for _ in range(3):
        search(mem, "苏晴", on_found=core.note_found)
    assert not core.is_core("t2")
    # 模型以后再判断，也不推翻实践里发现的
    class No:
        def chat(self, *_a, **_k):
            return {"role": "assistant", "content": '{"core": []}'}
    core.classify(mem.list_all(), lambda: No())
    assert core.is_core("t0")
    # 存在磁盘上，重新打开还在
    assert CoreIndex(tmp_path / "core.json").is_core("t0")


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {tmp_path}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


def test_agent_puts_core_memories_into_every_prompt(settings):
    mem = FileMemoryService(settings.memory_file)
    mems, _ = crowd(400)
    for m in mems:
        mem.add(m)
    agent = Agent(settings, MockLLM([]), ToolRegistry(settings), mem)
    block, _ = agent.memory_prompt("晚上做什么菜好")
    assert "花生过敏" not in block
    llm = Classifier()
    agent.core.classify(mem.list_all(), lambda: llm, limit=10_000)
    block, chosen = agent.memory_prompt("晚上做什么菜好")
    assert "花生过敏" in block and "叫团子" in block and "先说结论" in block
    assert agent.core.last_prompt == {m.id for m in chosen}
    # 被你否定了：不再当作有效的放进去
    mem.negate("t1", "早就不过敏了")
    _, chosen = agent.memory_prompt("晚上做什么菜好")
    assert "t1" not in {m.id for m in chosen}


def test_guess_cannot_become_a_request_or_limit_even_with_a_stale_index(settings):
    from yuandai.memory import format_memory_prompt

    mem = FileMemoryService(settings.memory_file)
    guess = Memory(id="g", content="他希望周报只写二十字", kind="preference", source="agent_inferred")
    real = Memory(id="r", content="周报先写结论", kind="preference")
    mem.add(guess)
    mem.add(real)
    agent = Agent(settings, MockLLM([]), ToolRegistry(settings), mem)
    agent.core._load()["items"]["g"] = {"core": True, "ask": True, "limit": 20}
    block, _ = agent.memory_prompt("写周报")
    assert agent.last_reply_limit == 0
    assert "远黛猜的" in block and "亲口说过" in block
    assert real.content in block.split("亲口说过")[-1] and guess.content not in block.split("亲口说过")[-1]
    for asks in (set(), {"g"}):
        text = format_memory_prompt([guess], [], 1, asks=asks, limits={"g": 20})
        assert "亲口说过" not in text and "20 字以内" not in text and "远黛猜的" in text


def test_follow_up_questions_use_the_previous_message(settings):
    mem = FileMemoryService(settings.memory_file)
    mems, _ = crowd(400)
    for m in mems:
        mem.add(m)
    mem.add(Memory(id="z", content="用户的奶奶住在绍兴，腿脚不太好", kind="fact", status=ACTIVE, created_at=3))
    agent = Agent(settings, MockLLM([]), ToolRegistry(settings), mem)
    agent._history = [{"role": "user", "content": "我奶奶最近腿疼"}, {"role": "assistant", "content": "怎么了？"}]
    _, chosen = agent.memory_prompt("那要不要带她去医院看看")
    assert "z" in {m.id for m in chosen}


def test_memories_api_marks_core(tmp_path):
    import httpx
    from fastapi.testclient import TestClient
    from yuandai.server import AppState, create_app
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    st = AppState(config_path=cfg, env_path=tmp_path / ".env",
                  local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    st.mind_every = None
    app = create_app(st, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": []})))
    with TestClient(app, base_url="http://127.0.0.1:8765") as c:
        st.memory.add(Memory(id="a1", content="用户对花生过敏", kind="preference", status=ACTIVE))
        st.memory.add(Memory(id="a2", content="用户上周吃了火锅", kind="event", status=ACTIVE))
        assert st.core_once()["outcome"] == "idle"               # 你刚说过话：不去判断

        class Pick:
            def chat(self, messages, tools=None):
                if "什么时候该想起它" in messages[0]["content"]:          # 同一段空闲顺手补的（memory_cues.py）
                    return {"role": "assistant", "content": '{"a1": "推荐吃的、点外卖的时候", "a2": ""}'}
                return {"role": "assistant", "content": '{"core": ["a1"]}'}
        st.background = Pick()
        r = st.core_once(force=True)
        assert r["outcome"] == "done" and r["core"] == 1 and r["cues"] == {"cued": 1, "judged": 2}
        got = {m["id"]: m["core"] for m in c.get("/api/memories").json()["memories"]}
        assert got == {"a1": True, "a2": False}
        assert st.core_once(force=True)["outcome"] == "idle"     # 都判断过了


def test_requests_to_her_are_marked_and_old_core_items_rejudged(tmp_path):
    from yuandai.memory import Memory, format_memory_prompt
    from yuandai.memory_core import CoreIndex
    mems = [Memory(id="a", content="用户希望回答简短，先说结论", kind="preference"),
            Memory(id="b", content="用户对花生过敏", kind="fact"),
            Memory(id="c", content="用户周末常去爬山", kind="preference")]
    idx = CoreIndex(tmp_path / "core.json")
    # 以前判断过（那时还不分要求）：常记着的要再判断一次，不是常记着的不用
    idx._load()["items"].update(a={"core": True, "by": "model", "jv": 1}, b={"core": True, "by": "model", "jv": 1},
                                    c={"core": False, "by": "model", "jv": 1})   # jv：查过是不是垃圾（12-05），见 test_memory_purge
    assert [m.id for m in idx.pending(mems)] == ["a", "b"]

    class Judge:
        def chat(self, messages, tools=None):
            return {"role": "assistant", "content": '{"core": ["a", "b"], "asks": ["a"]}', "tool_calls": []}
    idx.classify(mems, lambda: Judge())
    assert idx.pending(mems) == [] and idx.asks(mems) == {"a"}
    assert [m.id for m in idx.pick(mems)][0] == "a"                     # 要求排最前
    text = format_memory_prompt(mems, [], 3, asks=idx.asks(mems))
    tail = text.split("## 他对你的要求", 1)[1]
    assert "回答简短" in tail and "爬山" not in tail and "爬山" in text  # 别的喜好放在前面，不和要求挤在一起
    # 不知道哪些是要求（还没判断）时照旧：喜好一节放最后
    assert "## 他的喜好和对你的要求" in format_memory_prompt(mems, [], 3)


def test_his_form_details_are_always_in_mind_without_waiting_for_the_model(tmp_path):
    """远黛本身第四项：12-03 他念给她名字、邮箱、地址，她记下了，之后 48 件事里只有 3 件放进了提示。
    他亲口给的填表资料不等模型判断，一直放着；只是提到“手机号”、她猜的、他否定的都不算。"""
    from yuandai.memory_core import is_profile
    card = Memory(id="p1", kind="fact", source="user_stated", status=ACTIVE, created_at=10,
                  content="他的常用填写信息：姓名 xiaoming；常用邮箱 xiaoming@example.com；地址是上海市浦东新区某某路幸福小区7号304")
    assert is_profile(card)
    assert is_profile(Memory(content="他的手机号是 13912345678", kind="fact", source="user_stated"))
    assert is_profile(Memory(content="他家邮编 200122", kind="preference", source="user_stated"))
    for m in [Memory(content="用户在 Apify 收款信息里发现手机号项填不上中国号码", kind="fact", source="user_stated"),
              Memory(content="他的百度账号绑定的是 199 开头的手机号", kind="fact", source="user_stated"),
              Memory(content="他的邮箱可能是 a@b.com", kind="fact", source="agent_inferred"),
              Memory(content="远黛帮他把收款邮箱改成了 xiaoming@example.com", kind="event", source="user_stated"),
              Memory(content="用户住在上海浦东，离公司通勤一小时", kind="fact", source="user_stated")]:
        assert not is_profile(m), m.content
    mems, _ = crowd(700)
    mems.append(card)
    core = CoreIndex(tmp_path / "core.json")                     # 模型还没判断过任何一条
    for q in ["帮我在这个网站注册个账号", "晚上吃什么", "Apify 的收款页面要填 billing details"]:
        chosen, _ = select_for_prompt(mems, q, core=core.pick(mems))
        assert "p1" in {m.id for m in chosen}, q
    # 字数照样算在常记着里；改过地址的，新的那条先放
    newer = Memory(id="p2", kind="fact", source="user_stated", status=ACTIVE, created_at=20,
                   content="他搬家了，新地址是上海市徐汇区漕溪北路88号1201，邮编 200030")
    picked = core.pick(mems + [newer])
    assert [m.id for m in picked][:2] == ["p2", "p1"] and sum(len(m.content) + 30 for m in picked) <= 1500

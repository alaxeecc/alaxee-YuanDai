import json

from yuandai.memory import ACTIVE, Memory, stated_answer


def test_cross_device_serialization_applies_latest_requirements():
    # 设备 A：产出一份序列化后的记忆序列（合成数据，完全离线）。
    device_a = [
        Memory(
            id="m1",
            content="fact-content",
            kind="fact",
            source="user_confirmed",  # 旧来源标识：Device B 需要按“新要求”做归一化
            created_at=1000.0,
            tags=["t1"],
            status=ACTIVE,
            evidence="e1",
            via="agent_inferred",
            replaces="",
            events=[{"at": 2000, "action": "negated", "reason": "r1"}],
        ),
        Memory(
            id="m2",
            content="pref-content",
            kind="preference",
            source="agent_inferred",
            created_at=1100.0,
            tags=[],
            status=ACTIVE,
            evidence="",
            via="manual",
            replaces="m1",
            events=[],
        ),
    ]

    serialized = [m.to_json() for m in device_a]

    # 设备 B：反序列化（模拟另一设备/进程加载同一份序列化内容）。
    device_b = [Memory.from_json(s) for s in serialized]

    # 新要求 1：user_confirmed 会被归一化到 user_stated。
    assert device_b[0].source == "user_stated"

    # 新要求 2：未知字段不应污染当前 schema（这里用“额外字段”模拟需求变化）。
    extra = json.loads(serialized[0])
    extra["requirement_version"] = 2
    extra["unknown_policy_field"] = {"x": 1}
    # 即使“旧标识”仍出现，依然要应用最新归一化规则。
    extra["source"] = "user_confirmed"
    device_b2 = Memory.from_json(json.dumps(extra, ensure_ascii=False))
    assert device_b2.source == "user_stated"
    assert device_b2.id == "m1"
    assert device_b2.content == "fact-content"
    assert device_b2.kind == "fact"
    assert device_b2.events == [{"at": 2000, "action": "negated", "reason": "r1"}]



def test_cross_device_change_survives_serialization():
    # 设备 A 写出一条合成旧要求，设备 B 读入后按他的新要求做“否定旧 + 新增 replaces”。
    old = Memory(id="old", content="SYNTHETIC_OLD", created_at=1000, source="user_stated")
    device_b = [Memory.from_json(old.to_json())]
    device_b[0].status = "negated"
    device_b[0].events.append({"at": 3000, "action": "negated", "reason": "SYNTHETIC_NEW"})
    new = Memory(id="new", content="SYNTHETIC_NEW", created_at=3000, source="user_stated", replaces="old")
    device_b.append(new)

    # 模拟同步到另一台设备：整批序列化、反序列化，要求仍按新说法生效。
    device_c = [Memory.from_json(m.to_json()) for m in device_b]
    by_id = {m.id: m for m in device_c}
    assert by_id["old"].status == "negated"
    assert by_id["new"].status == ACTIVE
    assert stated_answer(device_c, by_id["old"]).id == "new"

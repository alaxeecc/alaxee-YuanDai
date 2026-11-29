"""#107：她会画画——硅基流动的免费画图模型 Kolors（painter.py）。网络全是假的。"""
from __future__ import annotations

import base64
import json

import httpx
import pytest

from yuandai.agent import Agent
from yuandai.config import Settings
from yuandai.models import MockLLM
from yuandai.painter import MODEL, NEGATIVE, Painter, PaintError, draw_tool, image_ext
from yuandai.vision import ANY_NAME, Looker

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
IMG_URL = "https://sc-maas.oss-cn-shanghai.aliyuncs.com/outputs/abc.png?Expires=1"


def fake_api(seen: list, status: int = 200, body: dict | None = None, reject_sizes=()):
    def handle(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/images/generations":
            sent = json.loads(req.content)
            seen.append({"auth": req.headers.get("authorization"), **sent})
            if sent["image_size"] in reject_sizes:
                return httpx.Response(400, json={"code": 20012, "message": "image_size invalid", "data": None})
            if status != 200:
                return httpx.Response(status, json=body or {"message": "nope"})
            return httpx.Response(200, json=body or {"images": [{"url": IMG_URL}], "timings": {"inference": 3.1},
                                                      "seed": 1234})
        if req.url.host == "sc-maas.oss-cn-shanghai.aliyuncs.com":
            return httpx.Response(200, content=PNG, headers={"content-type": "image/png"})
        return httpx.Response(404)
    return httpx.MockTransport(handle)


def make_painter(tmp_path, seen, key="sk-silicon", **kw):
    return Painter(lambda: {"SILICONFLOW_API_KEY": key} if key else {}, tmp_path / "media", transport=fake_api(seen, **kw))


def test_draw_saves_the_picture_right_away(tmp_path):
    seen: list = []
    p = make_painter(tmp_path, seen)
    got = p.draw("  一只橘猫\n趴在窗台上  ", "portrait")
    assert ANY_NAME.match(got["file"]) and got["file"].endswith(".png")   # 和他发来的图同样的名字：看图、发图都认
    assert (tmp_path / "media" / got["file"]).read_bytes() == PNG          # 地址一小时就失效：马上存下来
    assert got["size"] == "960x1280" and got["seed"] == 1234 and not got["fell_back"]
    req = seen[0]
    assert req["auth"] == "Bearer sk-silicon" and req["model"] == MODEL == "Kwai-Kolors/Kolors"
    assert req["prompt"] == "一只橘猫 趴在窗台上" and req["negative_prompt"] == NEGATIVE
    assert "seed" not in req and p.drawn == [got["file"]] and p.count == 1
    p.draw("猫", "不认识的尺寸", negative="狗", seed=7)
    assert seen[1]["image_size"] == "1024x1024" and seen[1]["negative_prompt"] == "狗" and seen[1]["seed"] == 7


def test_no_key_or_empty_prompt_says_what_to_do(tmp_path):
    seen: list = []
    p = make_painter(tmp_path, seen, key="")
    assert not p.ready() and p.status()["ready"] is False
    with pytest.raises(PaintError, match="硅基流动的 Key"):
        p.draw("猫")
    with pytest.raises(PaintError, match="没写要画什么"):
        make_painter(tmp_path, seen).draw("   ")
    assert seen == []                                                       # 没 Key 不发请求


@pytest.mark.parametrize("status,words", [(401, "Key 不对"), (403, "实名"), (429, "太快"), (503, "太忙"),
                                          (500, "出错（500）")])
def test_service_errors_are_explained(tmp_path, status, words):
    p = make_painter(tmp_path, [], status=status)
    with pytest.raises(PaintError, match=words):
        p.draw("猫")
    assert words in p.last_error and p.drawn == [] and not (tmp_path / "media").exists()


def test_landscape_falls_back_to_square_when_rejected(tmp_path):
    seen: list = []
    got = make_painter(tmp_path, seen, reject_sizes=("1280x960",)).draw("海边", "landscape")
    assert [s["image_size"] for s in seen] == ["1280x960", "1024x1024"] and got["fell_back"]
    assert got["size"] == "1024x1024"


def test_broken_replies(tmp_path):
    with pytest.raises(PaintError, match="没有图"):
        make_painter(tmp_path, [], body={"images": []}).draw("猫")

    def not_image(req):
        if req.url.path.endswith("/generations"):
            return httpx.Response(200, json={"images": [{"url": "https://x.example/a.png"}]})
        return httpx.Response(200, content=b"<html>oops</html>")
    p = Painter(lambda: {"SILICONFLOW_API_KEY": "k"}, tmp_path / "m", transport=httpx.MockTransport(not_image))
    with pytest.raises(PaintError, match="不是图片"):
        p.draw("猫")

    def timeout(req):
        raise httpx.ReadTimeout("slow", request=req)
    p.transport = httpx.MockTransport(timeout)
    with pytest.raises(PaintError, match="超时"):
        p.draw("猫")
    assert image_ext(b"\xff\xd8\xff\xe0") == "jpg" and image_ext(b"RIFF1234WEBPVP8 ") == "webp"


def test_the_tool_tells_her_how_to_send_it(tmp_path):
    p = make_painter(tmp_path, [])
    tool = draw_tool(lambda: p)
    assert tool.name == "draw_image" and tool.parameters["required"] == ["prompt"]
    out = tool.fn(prompt="猫")
    assert out.startswith("画好了：img-") and f"【图片：{p.drawn[-1]}】" in out
    assert "没画成" in draw_tool(lambda: make_painter(tmp_path, [], key="")).fn(prompt="猫")
    assert "不能画图" in draw_tool(lambda: None).fn(prompt="猫")


def make_agent(tmp_path, replies, painter):
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    agent = Agent(Settings(working_dir=work, data_dir=tmp_path / "data", verify="off"), llm=MockLLM(replies))
    agent.looker = Looker(lambda: None, tmp_path / "data" / "media", work)
    agent.painter = painter
    return agent


def draw_call(i=1, prompt="一只橘猫"):
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": f"c{i}", "name": "draw_image", "arguments": {"prompt": prompt}}]}


def test_she_draws_and_sends_it_in_chat(tmp_path):
    painter = Painter(lambda: {"SILICONFLOW_API_KEY": "k"}, tmp_path / "data" / "media", transport=fake_api([]))
    agent = make_agent(tmp_path, [], painter)
    assert "draw_image" in agent.tools.all_tools()
    assert "draw_image" in agent.system_prompt(dynamic=False)               # 有 Key：告诉她会画画
    # 画了却忘了写【图片：…】
    agent.llm = MockLLM([draw_call(1), {"role": "assistant", "content": "画好啦，你看看喜不喜欢"}])
    r = agent.chat("给我画只猫")
    name = painter.drawn[-1]
    assert r.answer == "画好啦，你看看喜不喜欢" and r.media == {"image": {"file": name}}   # 忘了写也带上
    assert (tmp_path / "data" / "media" / name).read_bytes() == PNG
    # 下一句没画：不会再把旧图带上
    agent.llm = MockLLM([{"role": "assistant", "content": "嗯嗯"}])
    assert agent.chat("谢谢").media == {}
    # 写了文件名：发她写的那张
    agent.llm = MockLLM([{"role": "assistant", "content": f"再给你看一次\n【图片：{name}】"}])
    r = agent.chat("刚才那张呢")
    assert r.answer == "再给你看一次" and r.media == {"image": {"file": name}}


def test_without_painter_or_key_she_is_not_told(tmp_path):
    agent = make_agent(tmp_path, [], None)
    assert "draw_image" not in agent.system_prompt(dynamic=False)
    assert "draw_image" not in agent.tools.all_tools()
    agent.painter = Painter(lambda: {}, tmp_path / "m")
    assert "draw_image" not in agent.system_prompt(dynamic=False)          # 没 Key：不提（他让画时工具会说去填 Key）


def test_settings_api(tmp_path):
    from fastapi.testclient import TestClient

    from yuandai.server import AppState, create_app
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    state.paint_transport = state.agent.painter.transport = fake_api([])   # 重建时也用假的网络
    c = TestClient(create_app(state, transport=httpx.MockTransport(lambda r: httpx.Response(500))),
                   base_url="http://127.0.0.1:8765")
    info = c.get("/api/paint").json()
    assert info["ready"] is False and info["model"] == MODEL
    r = c.post("/api/paint/test", json={"prompt": "", "size": "square"}).json()
    assert r["ok"] is False and "Key" in r["error"]
    (tmp_path / ".env").write_text("SILICONFLOW_API_KEY=sk-test\n", encoding="utf-8")
    assert c.get("/api/paint").json()["ready"] is True                     # 填了 Key 马上能画（不用重启）
    r = c.post("/api/paint/test", json={"prompt": "海边", "size": "phone"}).json()
    assert r["ok"] and r["size"] == "720x1280"
    assert c.get("/api/media/" + r["file"]).content == PNG
    assert c.get("/api/paint").json()["drawn"] == 1

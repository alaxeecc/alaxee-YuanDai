"""她能看图（vision.py）：他发图片、回答前先看；look_at_image 再仔细看；看不成如实说。"""
from __future__ import annotations

import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from yuandai.agent import Agent
from yuandai.config import load_settings
from yuandai.memory import FileMemoryService
from yuandai.models import MockLLM
from yuandai.tools import ToolRegistry
from yuandai.vision import ANY_NAME, Looker, decode_upload, save_upload, seen_block

# 最小的 1x1 PNG
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


@pytest.fixture
def settings(tmp_path):
    cfg = tmp_path / "config.yaml"
    (tmp_path / "work").mkdir()
    cfg.write_text(f"working_dir: {tmp_path / 'work'}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    return load_settings(cfg, env_path=tmp_path / ".env", environ={}, local_path=tmp_path / "local.yaml")


class Eyes:
    """假的看图模型：记下收到的消息，回答固定的描述。"""

    def __init__(self, text="一张照片：一只橘猫趴在窗台上晒太阳，窗外是蓝天。", error=None):
        self.text, self.error, self.calls = text, error, []

    def chat(self, messages, tools=None):
        self.calls.append(messages)
        if self.error:
            raise self.error
        return {"role": "assistant", "content": self.text, "tool_calls": []}


def test_upload_only_takes_images(tmp_path):
    media = tmp_path / "media"
    name = save_upload(PNG, media)
    assert name and ANY_NAME.match(name) and (media / name).read_bytes() == PNG
    assert save_upload(b"not an image at all", media) is None
    assert decode_upload("data:image/png;base64," + base64.b64encode(PNG).decode()) == PNG


def test_describe_sends_the_image_and_remembers_it(tmp_path):
    media = tmp_path / "media"
    name = save_upload(PNG, media)
    eyes = Eyes()
    looker = Looker(lambda: eyes, media)
    seen = looker.describe(name, "看看我家猫")
    assert "橘猫" in seen
    content = eyes.calls[0][0]["content"]
    assert content[0]["type"] == "text" and "看看我家猫" in content[0]["text"]
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert looker.describe(name) == seen and len(eyes.calls) == 1        # 同一张图不重复看
    assert Looker(lambda: eyes, media).describe(name) == seen            # 重开也记得（seen.json）


def test_failing_to_see_is_said_plainly(tmp_path):
    media = tmp_path / "media"
    name = save_upload(PNG, media)
    looker = Looker(lambda: Eyes(error=RuntimeError("400 this model does not support image input")), media)
    seen = looker.describe(name)
    assert seen.startswith("（没看成") and "看图" in seen
    with_model = Looker(lambda: Eyes(error=RuntimeError("timeout")), media, has_vision_model=lambda: True)
    assert "看图的模型出错了" in with_model.describe(name)
    assert looker.describe("img-20260101-000000-abcdef.png").startswith("（没看成：没有这张图片")


def test_look_at_image_tool_sees_media_and_working_dir_files(settings):
    agent = Agent(settings, MockLLM([]), ToolRegistry(settings), FileMemoryService(settings.memory_file))
    names = lambda: {t["function"]["name"] for t in agent.tools.schemas()}  # noqa: E731
    assert "look_at_image" not in names()                                 # 不能看图时没有这个工具
    eyes = Eyes(text="表格第三行写着：房租 3200")
    agent.looker = Looker(lambda: eyes, settings.data_dir / "media", settings.working_dir)
    assert "look_at_image" in names()
    (settings.working_dir / "bill.png").write_bytes(PNG)
    out = agent.tools.call("look_at_image", {"image": "bill.png", "question": "第三行写的什么"})
    assert "房租 3200" in out and "第三行写的什么" in eyes.calls[0][0]["content"][0]["text"]
    assert agent.tools.call("look_at_image", {"image": "notes.txt"}).startswith("错误")
    assert "不在工作目录里" in agent.tools.call("look_at_image", {"image": "/etc/hostname.png"})
    assert agent.tools.call("look_at_image", {"image": "mcp-20260101-000000-abcdef.png"}).startswith("错误")


def test_she_looks_before_answering_and_remembers_what_she_saw(settings):
    llm = MockLLM([{"role": "assistant", "content": "好可爱的橘猫！"}, {"role": "assistant", "content": "在窗台上。"}])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    media = settings.data_dir / "media"
    name = save_upload(PNG, media)
    agent.looker = Looker(lambda: Eyes(), media)
    steps = []
    r = agent.chat("看看我家猫", images=[name], on_step=steps.append)
    assert r.ok
    sent = llm.calls[0][-1]["content"]
    assert sent.startswith("看看我家猫\n\n[他发来一张图片") and f"[图片 {name}] 一张照片：一只橘猫" in sent
    assert [s.data["state"] for s in steps if s.kind == "look"] == ["looking", "done"]
    user = agent.history[0]
    assert user["content"] == "看看我家猫" and user["images"][0]["name"] == name and "橘猫" in user["images"][0]["seen"]
    agent.log_turn("看看我家猫", r.answer, r)
    rec = json.loads(settings.chat_log.read_text(encoding="utf-8").splitlines()[-1])
    assert rec["images"] == [name] and "橘猫" in rec["seen"]
    # 下一句接着问：上一张图里有什么还在对话里
    agent.chat("它在哪")
    ctx = llm.calls[1]
    assert any("橘猫" in m["content"] and m["role"] == "user" for m in ctx[1:-1])
    assert "[他发来" not in ctx[-1]["content"]


def test_without_eyes_she_says_she_could_not_see(settings):
    llm = MockLLM([{"role": "assistant", "content": "这张图我没看到。"}])
    agent = Agent(settings, llm, ToolRegistry(settings), FileMemoryService(settings.memory_file))
    name = save_upload(PNG, settings.data_dir / "media")
    agent.chat("这是什么", images=[name, "../etc/passwd"])
    sent = llm.calls[0][-1]["content"]
    assert "（没看成：现在不能看图）" in sent and "passwd" not in sent
    assert seen_block([]) == ""


# ---------- 网页：传图、带图发消息 ----------

@pytest.fixture
def env(tmp_path):
    from yuandai.server import AppState, create_app
    work = tmp_path / "work"
    work.mkdir()
    cfg = tmp_path / "config.yaml"
    cfg.write_text(f"working_dir: {work}\ndata_dir: {tmp_path / 'data'}\n", encoding="utf-8")
    state = AppState(config_path=cfg, env_path=tmp_path / ".env",
                     local_path=tmp_path / "data" / "settings.local.yaml", environ={})
    client = TestClient(create_app(state, transport=httpx.MockTransport(lambda r: httpx.Response(500))),
                        base_url="http://127.0.0.1:8765")
    client.post("/api/settings", json={"provider": "deepseek", "base_url": "https://api.deepseek.com/v1/",
                                       "model": "deepseek-chat", "api_key": "sk-good-key-1234",
                                       "working_dir": str(work), "temperature": 0.3, "permissions": {"allow_shell": False}})
    return {"client": client, "state": state}


def test_web_upload_then_chat_with_image(env):
    c, st = env["client"], env["state"]
    r = c.post("/api/images", json={"data": "data:image/png;base64," + base64.b64encode(PNG).decode()})
    assert r.status_code == 200
    name = r.json()["name"]
    assert c.get(f"/api/media/{name}").content == PNG
    assert c.post("/api/images", json={"data": base64.b64encode(b"hello world, not a picture").decode()}).status_code == 400
    st.vision = Eyes()
    st.agent.llm = MockLLM([{"role": "assistant", "content": "橘猫在晒太阳呢。"}])
    with c.stream("POST", "/api/chat", json={"message": "", "images": [name]}) as resp:
        assert resp.status_code == 200
        events = [json.loads(line[6:]) for line in resp.iter_lines() if line.startswith("data: ")]
    looks = [e for e in events if e["type"] == "look"]
    assert looks[-1]["state"] == "done" and "橘猫" in looks[-1]["seen"]
    assert events[-1]["ok"] is True
    hist = c.get("/api/history").json()["messages"]
    assert hist[0]["content"] == "（发来一张图片）" and hist[0]["images"][0]["name"] == name
    # 找不到的图片、什么都没有的消息：不收
    assert c.post("/api/chat", json={"message": "看", "images": ["img-20260101-000000-abcdef.png"]}).status_code == 400
    assert c.post("/api/chat", json={"message": "  "}).status_code == 422


def test_vision_route_is_saved_and_used(env):
    c, st = env["client"], env["state"]
    body = {"strong": {"provider": ""}, "background": {"provider": ""}, "spare": {"provider": ""},
            "vision": {"provider": "zhipu", "model": "glm-vision-test", "api_key": "zk-1234567890"}, "verifier": "strong"}
    r = c.post("/api/routing", json=body)
    assert r.status_code == 200, r.text
    info = c.get("/api/routing").json()
    assert info["roles"]["vision"]["enabled"] and info["roles"]["vision"]["model"] == "glm-vision-test"
    assert st.vision is not None and st.agent.looker is not None and st.agent.looker.has_vision_model()


def test_big_screenshots_are_shrunk_before_looking():
    """12-02 云端：整个桌面 3280x3040 的截图送去看，模型 135 秒没看完。按总像素缩小；窄长的小截图不动。"""
    import io
    from PIL import Image
    from yuandai.vision import LOOK_MAX_PIXELS, shrink

    def png(w, h):
        out = io.BytesIO()
        Image.new("RGB", (w, h), (200, 30, 90)).save(out, format="PNG")
        return out.getvalue()

    big = png(3280, 3040)
    data, ext = shrink(big, "png")
    w, h = Image.open(io.BytesIO(data)).size
    assert ext == "png" and w * h <= LOOK_MAX_PIXELS and abs(w / h - 3280 / 3040) < 0.01
    bar = png(2560, 140)
    assert shrink(bar, "png") == (bar, "png")
    assert shrink(b"not an image", "jpg") == (b"not an image", "jpg")


def test_she_finds_pictures_saved_by_the_browser_or_in_her_project(tmp_path):
    """云端 12-01/12-02：浏览器截的图实际在 mcp-files/browser/.playwright-mcp/ 下，项目里做的预览图在子文件夹里，
    她按文件名去看，程序连着几次说“找不到”。现在按文件名找一找；工作目录（和浏览器存文件的地方）以外的照样不看。"""
    eyes = Eyes(text="闲鱼商品页，价格 5.9")
    media, work, mcp = tmp_path / "media", tmp_path / "work", tmp_path / "data" / "mcp-files"
    (mcp / "browser" / ".playwright-mcp").mkdir(parents=True)
    (mcp / "browser" / ".playwright-mcp" / "xianyu-item.png").write_bytes(PNG)
    work.mkdir()
    looker = Looker(lambda: eyes, media, work, extra_dirs=[mcp])
    p, why = looker.resolve(str(mcp / "browser" / "xianyu-item.png"))          # 她以为在 browser/ 下
    assert why == "" and p.name == "xianyu-item.png" and ".playwright-mcp" in p.parts
    assert looker.resolve("xianyu-item.png")[1] == ""
    assert "不在工作目录里" in looker.resolve("/etc/hostname.png")[1]
    assert "找不到" in looker.resolve("nothing-here.png")[1]

    project = tmp_path / "ventures" / "v4" / "files"
    (project / "previews").mkdir(parents=True)
    (project / "previews" / "员工考勤表_预览图.png").write_bytes(PNG)
    in_project = looker.for_folder(project)
    p, why = in_project.resolve("员工考勤表_预览图.png")
    assert why == "" and p.parent.name == "previews"
    assert "找不到" in looker.resolve("员工考勤表_预览图.png")[1]              # 平时的工作目录里没有
    assert in_project.resolve("xianyu-item.png")[1] == ""                    # 项目里也看得到浏览器截的

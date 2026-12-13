"""界面自检用的假模型服务（OpenAI 兼容接口），不联网、不需要 Key。

python tests/e2e/fake_model.py <端口>

- GET  /v1/models：返回一批聊天模型 + 画图/向量等其他类型
- POST /v1/chat/completions：
  - “连接测试” → 回复“你好”
  - 消息里有“读文件” → 调用 read_file 读 hello.txt
  - 消息里有“加法” → 调用 MCP 工具 demo__add(2, 3)
  - 消息里有“接上示例平台” → 调用 connect_platform（她自己接平台，界面弹出卡片）
  - 消息里有“接上要登录的平台” → 调用 connect_platform，网页登录（OAuth）的假平台（地址在环境变量 OAUTH_MCP_URL）
  - 消息里有“截个图” → 调用 MCP 工具 demo__viewport-shot（像 UE 那样把图片当 base64 文字返回）
  - 消息里有“慢任务” → 等 2 秒再调用 read_file（用来测试“停止”和“继续”）
  - 回答末尾写着是哪个模型做的（用来测“按任务选模型”：多步骤任务换成复杂任务的模型）
  - 刚收到工具结果 → 回复“工具结果：…”（任务里有“要修正”时先回复一份“初稿”）
  - 检查员（完成检查）→ 回答里有“初稿”判为发现问题，否则通过
  - “【独立检查发现问题】” → 回复修正后的回答（任务里有“修不好”时仍是初稿 → 照样算做完，结论只记在任务记录里）
  - “【继续】用户让你把上次没做好的部分补上” → 回复补好的完整回答
  - 她自己过日子的提示（“（这条不是他发的…”且要求回答 JSON）→ 接下来做一件 1 分钟的事；
    只在她刚“凑近了说”过、之后还没主动说过时，记下一个想跟你说的念头（让界面自检能等到她主动说话）
  - 主动找你说话的提示（“（这条不是他发的…”）→ 带【动作：挥手】的一句
  - “撒个娇” → 系统提示里有配动作的说明时，回答开头带【动作：凑近】
  - “想一想” → 边写边传（stream）：先慢慢吐 1.5 秒思考过程（reasoning_content 和 <think>），再回答
  - 其他 → 回复“收到：<原话>”
  - 评估 Skill：“评估演示”且技能目录里有 ui-demo → 她自己调用 load_skill 读它，读到后回答“按演示做法：…”；
    评分员 → 回答里有“演示做法”判为做到了（所以“用 Skill”通过、“不用”不通过）
  - 模型名为 bad-key-model 时一律返回 401（模拟 Key 不对）
- POST /v1/embeddings：假向量，同一组里的词（猫/小家伙/团子……）方向相同，用来测“按意思找记忆”
"""
import json
import os
import re
import math
import struct
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELS = ["deepseek-chat", "deepseek-reasoner", "gpt-4o", "gpt-4o-mini", "claude-sonnet-4-5",
          "gemini-2.5-pro", "gemini-2.5-flash", "qwen3-max", "kimi-k2", "glm-4.6",
          "text-embedding-3-small", "dall-e-3", "whisper-1", "flux-1-schnell"]


LONG_ANSWER = """好的，我把周末去釜山的安排整理好了。

## 行程

1. **周六上午**：从仁川坐 KTX 到釜山站，大约 2 小时 40 分钟。
2. **周六下午**：海云台海边走走，傍晚去广安里看大桥的灯。
3. **周日**：甘川文化村，下午回程。

## 预算

| 项目 | 大概花费 | 备注 |
|---|---|---|
| KTX 往返 | 120,000 韩元 | 提前一周买有折扣 |
| 住宿一晚 | 90,000 韩元 | 海云台附近 |
| 吃饭 | 80,000 韩元 | 猪肉汤饭、生鱼片 |

## 小提示

- 周末人多，景点早点去；
- 订票的网址是 https://www.letskorail.com/ebizbf/EbizBfTicketSearch.do?from=incheon&to=busan&date=2026-11-28&adult=1&return=true 这个页面；
- 下面这段可以直接复制到备忘录：

```
周六 07:10 仁川 → 09:50 釜山
周日 16:30 釜山 → 19:10 仁川
```

需要的话我再帮你查天气。"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        out = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_GET(self):  # noqa: N802
        if self.path.rstrip("/").endswith("/models"):
            self._send({"object": "list", "data": [{"id": m} for m in MODELS]})
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):  # noqa: N802
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.rstrip("/").endswith("/audio/transcriptions"):
            # 语音识别：收到的应该是一段 WAV（multipart 上传）
            if b"RIFF" not in raw or b"WAVE" not in raw or len(raw) < 4000:
                self._send({"error": {"message": "没有收到音频"}}, 400)
            else:
                self._send({"text": "现在几点了"})
            return
        if self.path.rstrip("/").endswith("/audio/speech"):
            # 语音合成：返回 0.6 秒 24 kHz 的 16 位 PCM（440 Hz 正弦波）
            out = b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * 440 * i / 24000)))
                           for i in range(int(24000 * 0.6)))
            self.send_response(200)
            self.send_header("Content-Type", "audio/pcm")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        body = json.loads(raw)
        if self.path.rstrip("/").endswith("/embeddings"):
            groups = [("猫", "小家伙", "团子", "宠物"), ("例会", "开会", "会议")]
            inputs = body["input"] if isinstance(body["input"], list) else [body["input"]]
            data = [{"index": i, "embedding": [0.1] + [float(sum(t.count(w) for w in g)) for g in groups]}
                    for i, t in enumerate(inputs)]
            self._send({"data": data, "model": body.get("model")})
            return
        if body.get("model") == "bad-key-model":  # 模拟 Key 不对
            out = b'{"error": {"message": "Incorrect API key provided"}}'
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        msgs = body["messages"]
        last = msgs[-1]
        if isinstance(last.get("content"), list):          # 看图（vision.py）：带图片的请求，假装看到了
            has_image = any(part.get("type") == "image_url" for part in last["content"])
            seen = "一张粉色的小测试图，中间什么也没有。" if has_image else "没看到图片。"
            self._send({"choices": [{"message": {"role": "assistant", "content": seen}}],
                        "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50}})
            return
        # 只看他说的话：远黛附在后面的“此刻的背景”里有更早聊天的笔记（“读文件”“分步任务”…），别让假模型误认
        BG = "【此刻的背景（远黛自己附上的参考，不是他说的话）】"
        own = lambda m: (m.get("content") or "").split(BG)[0].rstrip() if m.get("role") == "user" else (m.get("content") or "")  # noqa: E731
        text = last.get("content") or ""
        if last.get("role") == "user":
            # 远黛在他的话前面附的记录（#126“〔这一轮你实际做的…〕”、隔了一阵才说的时间“〔12-04 05:03〕”）：
            # 去掉再按他说了什么分支（以前没去掉，“模拟出错”“帮我做个长回答”“记住：”都认不出来了）
            text = re.sub(r"^(?:〔[^〕]*〕\s*)+", "", text)
        last = {**last, "content": text}
        said = own(last)                     # 他这句话本身（不带背景）：下面按“他说了什么”分支的用这个
        if last["role"] == "user" and text.startswith("模拟出错"):   # 只认用户直接说的（记忆整理的提示里也会带着这句聊天）     # 界面体检：回答出错时界面怎么显示
            out = b'{"error": {"message": "Incorrect API key provided"}}'
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
            return
        goal = next((own(m) for m in reversed(msgs)
                     if m["role"] == "user" and not (m.get("content") or "").startswith(("【", "（这条不是"))), "")
        if msgs[0]["role"] == "user" and text.startswith("你是远黛的记忆整理员") and "## 记忆\n" in text:
            # 整理合并：说旺财的几条合成一条
            ids = re.findall(r"^- \[([^\]]+)\] .*旺财", text, re.M)
            groups = [{"ids": ids, "content": "用户家的狗叫旺财，是一只柴犬"}] if len(ids) >= 2 else []
            msg = {"role": "assistant", "content": json.dumps({"groups": groups}, ensure_ascii=False)}
        elif msgs[0]["role"] == "user" and text.startswith("你是远黛的记忆整理员"):
            # 自动整理记忆：只认“最近的对话”里的“我家的狗叫旺财”
            recent = text.split("## 最近的对话")[-1]
            found = [{"content": "用户家的狗叫旺财", "kind": "fact", "said_by_user": True,
                      "evidence": "我家的狗叫旺财"}] if "我家的狗叫旺财" in recent else []
            # 被纠正：“不是这样的，我说的晚点是晚上九点以后” → 学到一条做事方法
            lessons = [{"lesson": "用户说“晚点”一般指晚上九点以后，约时间时按这个理解",
                        "evidence": "我说的晚点是晚上九点以后"}] if "我说的晚点是晚上九点以后" in recent else []
            # 她自己说过的（selfhood.py）：依据是她回答里的原话
            mine = [{"kind": "taste", "content": "远黛说她也很喜欢狗", "evidence": "收到：我家的狗叫旺财"}] \
                if "远黛：收到：我家的狗叫旺财" in recent else []
            msg = {"role": "assistant", "content": json.dumps({"memories": found, "corrections": [], "lessons": lessons,
                                                               "self_notes": mine}, ensure_ascii=False)}
        elif msgs[0]["role"] == "user" and text.startswith("你是远黛的改进顾问"):
            # 自我改进：提出一条通用的心得（不含任何任务答案）
            msg = {"role": "assistant", "content": json.dumps({
                "diagnosis": "简单的知识问题没有直接给出答案。", "changes": "加了一条：简单问题直接给出答案。",
                "rules": ["简单的知识问题直接给出答案和单位，不要复述问题。"]}, ensure_ascii=False)}
        elif "## 工作心得" in msgs[0]["content"] and "公里" in text and last["role"] == "user":
            msg = {"role": "assistant", "content": "1 公里等于 1000 米。"}   # 采用心得后这题能做对
        elif msgs[0]["role"] == "system" and msgs[0]["content"].startswith("你是评分员"):
            ok = "演示做法" in text.split("## 助手的最终回答")[-1].split("## 助手写出")[0]
            msg = {"role": "assistant", "content": json.dumps({"results": [
                {"text": "回答里用了演示做法", "passed": ok, "evidence": "看到了“演示做法”" if ok else "回答里没有演示做法"}],
                "summary": "ok"}, ensure_ascii=False)}
        elif last["role"] == "user" and "评估演示" in text and "- ui-demo：" in msgs[0]["content"]:
            msg = self._call("load_skill", {"name": "ui-demo"})
        elif last["role"] == "tool" and '<skill_content name="ui-demo">' in text:
            msg = {"role": "assistant", "content": "按演示做法：先打招呼，再回答。"}
        elif text.startswith("记住：") and last["role"] == "user":
            said = text.split("\n\n【")[0]          # 去掉远黛自己附上的“此刻的背景”
            msg = self._call("remember", {"content": "用户" + said[3:].lstrip("我"), "kind": "fact",
                                          "said_by_user": True, "evidence": said[3:]})
        elif last["role"] == "user" and said == "点餐要避开什么？":
            # 只回显本轮实际收到的有效记录；之前的消息、否定和旧版本都不能用来通过自检。
            current = re.split(r"以前的情况（|否定过下面这些", text.partition(BG)[2])[0]
            foods = re.findall(r"^- \[[^\]]+\].*?对(花生|腰果)过敏", current, re.M)
            msg = {"role": "assistant", "content": "点餐避开：" + "、".join(foods)}
        elif last["role"] == "user" and (change := re.fullmatch(r"请更正记忆 \[([^\]]+)\]，以这条新说法为准：(.+)", said)):
            msg = self._call("correct_memory", {"memory_id": change[1], "reason": change[2], "new_content": change[2]})
        elif msgs[0]["role"] == "system" and msgs[0]["content"].startswith("你是远黛的独立检查员"):
            final = text.split("## 远黛的最终回答")[-1]
            if "初稿" in final:
                verdict = {"verdict": "fail", "reason": "回答不完整", "problems": ["初稿不完整"]}
            else:
                verdict = {"verdict": "pass", "reason": "回答和工具结果一致", "problems": []}
            msg = {"role": "assistant", "content": json.dumps(verdict, ensure_ascii=False)}
        elif last["role"] == "user" and "【独立检查发现问题】" in text[:80]:
            # 任务里有“修不好”：修正后还是不完整 → 部分完成
            msg = {"role": "assistant", "content": "初稿：还是只写了一半" if "修不好" in goal else "修正后的完整回答"}
        elif last["role"] == "user" and text.startswith("【继续】用户让你把上次没做好的部分补上"):
            msg = {"role": "assistant", "content": "补好了：这次是完整的回答"}
        elif "分步任务" in goal and msgs[0]["role"] == "system" and "update_plan" in msgs[0]["content"]:
            # 多步骤任务：先列计划 → 读文件 → 按读到的更新计划 → 回答（证明计划说明送到了模型、计划显示在页面上）
            after = msgs[max(i for i, m in enumerate(msgs) if m["role"] == "user" and own(m) == goal) + 1:]
            n = sum(1 for m in after if m["role"] == "tool")
            if n == 0:
                msg = self._call("update_plan", {"requirements": ["读 hello.txt", "告诉用户里面写了什么"],
                                                 "steps": [{"text": "读 hello.txt", "status": "in_progress"},
                                                           {"text": "回答", "status": "pending"}]})
            elif n == 1:
                msg = self._call("read_file", {"path": "hello.txt"})
            elif n == 2:
                msg = self._call("update_plan", {"steps": [{"text": "读 hello.txt", "status": "done"},
                                                           {"text": "回答", "status": "done"}],
                                                 "reason": "已经读到文件内容"})
            else:
                msg = {"role": "assistant", "content": f"分步任务完成：hello.txt 里写着问候语。（{body.get('model')} 做的）"}
        elif last["role"] == "tool":
            msg = {"role": "assistant", "content": ("初稿：只写了一半" if ("要修正" in goal or "修不好" in goal)
                                                    else "工具结果：" + text[:200])}
        elif "连接测试" in said:
            msg = {"role": "assistant", "content": "你好"}
        elif "慢任务" in said:
            time.sleep(2)
            msg = self._call("read_file", {"path": "hello.txt"})
        elif "读文件" in said:
            msg = self._call("read_file", {"path": "hello.txt"})
        elif "几点" in said:   # 语音对话：能看出系统提示里有没有“语音对话”的要求
            voice = "## 语音对话" in msgs[0]["content"]
            msg = {"role": "assistant", "content": ("语音模式：" if voice else "") + "现在是下午三点。"}
        elif last["role"] == "user" and text.startswith(("（这条不是用户发的", "（这条不是他发的")) and "只回答一个 JSON" in text:
            msg = {"role": "assistant", "content": json.dumps(self._life(text), ensure_ascii=False)}
        elif last["role"] == "user" and text.startswith(("（这条不是用户发的", "（这条不是他发的")):
            # 她主动找你说话：带个挥手的动作
            msg = {"role": "assistant", "content": "【动作：挥手】\n跟你说一声，我刚刚在房间里忙自己的事呢。"}
        elif "撒个娇" in said and last["role"] == "user":
            # 屏幕小世界：系统提示里有配动作的说明时，她选“凑近”（证明说明真的送到了模型）
            gesture = "【动作：凑近】\n" if "【动作：X】" in msgs[0]["content"] else ""
            msg = {"role": "assistant", "content": gesture + "收到：" + text[:100]}
        elif "想一想" in said and last["role"] == "user" and body.get("stream"):
            self._think_then_answer()
            return
        elif text.startswith("帮我做个长回答") and last["role"] == "user":     # 界面体检：标题、列表、代码、表格、很长的网址
            msg = {"role": "assistant", "content": LONG_ANSWER}
        elif "加法" in said:
            msg = self._call("demo__add", {"a": 2, "b": 3})
        elif "接上要登录的平台" in said:   # 网页登录（OAuth）的平台：不用 Token
            msg = self._call("connect_platform", {
                "name": "loginapp", "title": "登录示例", "gives": "能在登录示例上办事",
                "config": {"url": os.environ.get("OAUTH_MCP_URL", "https://mcp.example.invalid/mcp"), "auth": "oauth"}})
        elif "接上示例平台" in said:     # 她自己接平台（platforms.py）：提申请，界面弹卡片
            msg = self._call("connect_platform", {
                "name": "example", "title": "示例平台", "gives": "能在示例平台上办事",
                "config": {"url": os.environ.get("OAUTH_MCP_URL", "https://mcp.example.invalid/mcp"),
                           "headers": {"Authorization": "Bearer ${EXAMPLE_PLATFORM_TOKEN}"}},
                "secrets": [{"env": "EXAMPLE_PLATFORM_TOKEN", "label": "示例 Token", "url": "https://example.com/tokens",
                             "steps": "登录后点“生成 Token”，复制下来"}]})
        elif "截个图" in said:
            msg = self._call("demo__viewport-shot", {})
        elif "〔他随这句话发来的文件" in said:   # 他发来的文件（documents.py）：看得到转好的文字
            found = re.search(r"暗号是\S+", said)
            msg = {"role": "assistant", "content": "读到了：" + (found.group(0) if found else "什么也没读到")}
        else:
            msg = {"role": "assistant", "content": "收到：" + text.split("\n")[0][:100]}
        self._send({"choices": [{"message": msg}], "usage": {"prompt_tokens": 40, "completion_tokens": 10,
                                                             "total_tokens": 50}})

    PLAN = [("在书架前挑一本书", "bookshelf", "stand_browse"), ("窝在沙发上看书", "sofa", "sit_read"),
            ("站在窗边看外面", "window", "stand_window"), ("在桌前写写画画", "desk", "sit_write"),
            ("托着腮发会儿呆", "desk", "sit_chin"), ("靠在沙发上刷手机", "sofa", "sit_phone"),
            ("无聊了躺一会儿", "sofa", "lie_rest")]
    step = 0

    @classmethod
    def _life(cls, text):
        cls.step += 1
        doing, spot, pose = cls.PLAN[cls.step % len(cls.PLAN)]
        nxt = {"doing": doing, "spot": spot, "pose": pose, "minutes": 1}
        if "\"away\"" in text:          # 回想没运行的那段
            return {"away": [{"doing": "窝在沙发上看书", "spot": "sofa", "pose": "sit_read", "minutes": 30,
                              "happened": "书里写到一片海"}], "next": nxt}
        recent = text.split("最近的事：")[-1]
        tell = ""
        if (recent.rfind("凑近了说") > recent.rfind("她想跟你说件事") and "你还记着想跟用户说" not in text):
            tell = "窗台上落了一只小鸟"
        return {"happened": "窗台上落了一只小鸟" if tell else "", "tell": tell, "next": nxt}

    def _think_then_answer(self):
        """像本机推理模型那样：想很久（一直在吐思考），最后才回答。"""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def put(delta):
            chunk = {"choices": [{"index": 0, "delta": delta}]}
            self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()

        put({"role": "assistant"})
        for i in range(6):
            time.sleep(0.25)
            put({"reasoning_content": f"第{i + 1}步，"})
        put({"content": "<think>再核对一遍。</think>"})
        put({"content": "想好了：答案是 42。"})
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    @staticmethod
    def _call(name, args):
        return {"role": "assistant", "content": "", "tool_calls": [{
            "id": "call_1", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()

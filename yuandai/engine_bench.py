"""引擎 × 模型 搭配实测（12-09 他：“现在引擎选择全靠远黛自己，她现在未必有能力为模型选择最优的引擎吧，
等她自己尝试个遍不知道什么时候，想测试不同的搭配效果现在是没办法测试的”）

不占用远黛进程、不写任何配置：直接用 HTTP 把一台机器上开着的各种本机 / 云端引擎压一遍
（同一个提示、同样的参数、跑 N 轮），把读取 / 写入速度、首字延迟平均值并排打出来。
远黛自己挑引擎是按“聊天里攒下的 live timings + 快筛（_proven_engine / _screen_engine）”，
这个工具只补一件事：他想随时主动把几种搭配一次性压完、拿到新鲜数字，不用等她自己慢慢攒。

用法：

    python -m yuandai.engine_bench [--file combos.yaml] [-n 3] [--max-tokens 256]
        [--only 名称子串] [--output 报告.md] [--jsonl 记录.jsonl]
    python -m yuandai.engine_bench --list http://127.0.0.1:1234/v1   # 看看这个端点里有哪些模型

combos.yaml 格式（list 里每项一个引擎×模型搭配）：

    combos:
      - name: lm-studio-当前加载          # 只是标签，给他看的
        base_url: http://127.0.0.1:1234/v1
        model: qwen4-35b-a3b
      - name: magnitude-本机
        base_url: http://127.0.0.1:10100/inference/v1
        model: local:qwen4-35b:abc123def456
        extra_body:
          chat_template_kwargs: { enable_thinking: false }
      - name: ollama
        base_url: http://127.0.0.1:11434/v1
        model: qwen3:14b

- 本机模型不一般不需要 api_key，填了也能用；两种都行。
- 每个搭配跑 N 轮（默认 3），每轮间隔 0.5 秒。只对收到非空白正文且没报错的轮次取平均；全失败不报速度。
- 只测速度和首字延迟：**不代替能力考题（brain_exam），换不换引擎还得看她选得准不准**——
  这个工具的用处是“让所有候选都有人压过一遍”，她再选就是有根据的选。
- 别拿这个压云端收费接口（能烧钱），它本来是给本机引擎用的。
"""
from __future__ import annotations

import dataclasses
import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import yaml

READ_PROMPT = "\n".join([
    "他说昨天上午十一点和老周通了电话，老周说周六答应陪土豆去宠物医院复查。",
    "他妹妹读研的材料专业课很多，他帮不上忙，只能帮忙买台灯和椅子。",
    "他喜欢在晚上十点以后写代码，但最近早上九点要开会，醒得很早。",
    "他不太能吃辣，咖啡只喝美式。今天先跟谈改外观配色的事。",
    "他提过生日在十一月，今年想买点什么好东西犒劳自己。",
]) + "\n问：用一句话说，土豆是谁？"

CHAT_PROMPT = "用一句话介绍你自己。"

@dataclasses.dataclass
class Combo:
    name: str
    base_url: str
    model: str
    api_key_env: str = ""
    extra_body: dict = dataclasses.field(default_factory=dict)
    temperature: float | None = None
    max_tokens: int | None = None

@dataclasses.dataclass
class Sample:
    ok: bool
    ttft: float = 0.0
    out_tokens: float = 0.0
    write_tok_s: float = 0.0
    wall: float = 0.0
    estimated: bool = False
    err: str = ""

def _api_key(env_name: str) -> str:
    if not env_name:
        return ""
    import os
    return os.environ.get(env_name, "")

def _url(base: str) -> str:
    return base.rstrip("/") + "/chat/completions"

class _StreamError(Exception):
    """引擎在 HTTP 200 的流里报错，不携带可能含敏感数据的原文。"""


def _count_stream_chunks(line: str) -> tuple[str | None, dict | None]:
    """只有 SSE 结束标志返回 None，正文里的字面量 [DONE] 仍是文本。"""
    line = line.strip()
    if line.startswith("event:") and line[6:].strip() == "error":
        raise _StreamError
    if not line.startswith("data:"):
        return "", None
    data = line[5:].strip()
    if data == "[DONE]":
        return None, None
    if not data:
        return "", None
    obj = json.loads(data)
    if obj.get("error") is not None or obj.get("type") == "error":
        raise _StreamError
    choice = (obj.get("choices") or [{}])[0]
    if choice.get("finish_reason") == "error" or choice.get("error") is not None:
        raise _StreamError
    content = (choice.get("delta") or {}).get("content")
    return content if isinstance(content, str) else "", obj.get("usage")

def _count_tokens(text: str) -> int:
    """只有引擎没报 usage 时用的估算：中日韩字符按 1 token，其余按 4 字符 1 token。"""
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff" or "\u3040" <= ch <= "\u30ff" or "\uac00" <= ch <= "\ud7af")
    other = len(text) - cjk
    return max(1, cjk + other // 4)

def run_one(combo: Combo, prompt: str, max_tokens: int, timeout: float = 180.0) -> Sample:
    headers = {"Content-Type": "application/json"}
    key = _api_key(combo.api_key_env)
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body: dict[str, Any] = {
        "model": combo.model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": combo.max_tokens or max_tokens,
        "temperature": 0.2 if combo.temperature is None else combo.temperature,
    }
    if combo.extra_body:
        body.update(combo.extra_body)
    s = Sample(ok=False)
    t0 = time.perf_counter()
    ttft = None
    parts: list[str] = []
    reported_tokens = None
    try:
        with httpx.stream("POST", _url(combo.base_url), json=body, headers=headers, timeout=timeout) as r:
            if r.status_code != 200:
                s.err = f"HTTP {r.status_code}"
                return s
            for raw in r.iter_lines():
                text, usage = _count_stream_chunks(raw)
                if text is None:
                    break
                if isinstance(usage, dict) and usage.get("completion_tokens"):
                    reported_tokens = float(usage["completion_tokens"])
                if text:
                    if ttft is None and text.strip():
                        ttft = time.perf_counter() - t0
                    parts.append(text)
    except _StreamError:
        s.err = "引擎在流内报错" if ttft is None else "引擎在流内报错，已丢弃部分输出"
        return s
    except Exception as e:  # noqa: BLE001 — 错误正文、异常消息可能含请求内容或密钥
        s.err = f"请求或解析响应失败（{type(e).__name__}）"
        return s
    if ttft is None:  # 仅 usage 或结束标志都不能证明收到回答，不能估算 token 和速度。
        s.err = "流结束时未收到有效文本"
        return s
    wall = time.perf_counter() - t0
    if reported_tokens:
        out_tok, est = reported_tokens, False
    else:
        out_tok, est = float(_count_tokens("".join(parts))), True
    s.ok = True
    s.wall = wall
    s.ttft = ttft
    s.out_tokens = float(out_tok)
    s.estimated = est
    write_time = max(wall - s.ttft, 1e-6)
    s.write_tok_s = s.out_tokens / write_time
    return s

def list_models(base_url: str, timeout: float = 30.0) -> list[str]:
    """GET /v1/models（兼容 Ollama/LM Studio/llama.cpp/vLLM/Magnitude；没有再试 /models）。"""
    url = base_url.rstrip("/")
    urls = [url + "/models"]
    if url.endswith("/v1"):                 # 也试试根路径下的 /models（少数引擎只在那里放）
        urls.append(url[:-3] + "/models")
    for u in urls:
        try:
            r = httpx.get(u, timeout=timeout)
        except Exception:
            continue
        if r.status_code == 200:
            data = (r.json() or {}).get("data") or (r.json() or {}).get("models") or []
            return [str(m.get("id") or m.get("name")) for m in data if isinstance(m, dict)]
    return []

def load_combos(path: Path, only: str = "") -> list[Combo]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw = (data or {}).get("combos") or []
    out = []
    for i, item in enumerate(raw):
        c = Combo(
            name=str(item.get("name") or f"combo-{i + 1}"),
            base_url=str(item.get("base_url") or ""),
            model=str(item.get("model") or ""),
            api_key_env=str(item.get("api_key_env") or ""),
            extra_body=dict(item.get("extra_body") or {}),
            temperature=item.get("temperature"),
            max_tokens=item.get("max_tokens"),
        )
        if not c.base_url or not c.model:
            continue
        if only and only not in c.name:
            continue
        out.append(c)
    return out

def score(samples: list[Sample]) -> dict:
    ok = [s for s in samples if s.ok]
    if not ok:
        first_err = next((s.err for s in samples if s.err), "all samples failed")
        return {"ok": False, "err": first_err}
    n = len(ok)
    avg_write = sum(s.write_tok_s for s in ok) / n
    avg_ttft = sum(s.ttft for s in ok) / n
    avg_tok = sum(s.out_tokens for s in ok) / n
    est = any(s.estimated for s in ok)
    return {"ok": True, "write_tok_s": round(avg_write, 2), "ttft_s": round(avg_ttft, 2),
            "out_tokens": round(avg_tok, 1), "estimated": est, "runs": n}

def render_table(rows: list[tuple[str, str, dict]], use_est: bool) -> str:
    lines = ["| 搭配 | 写速度 (tok/s) | 首字 (s) | 输出 token | 说明 |",
             "|---|---|---|---|---|"]
    for name, model, r in rows:
        if r.get("ok"):
            mark = "*" if r.get("estimated") else ""
            lines.append(f"| {name} | {r['write_tok_s']}{mark} | {r['ttft_s']} | {r['out_tokens']} | 平均 {r['runs']} 轮 |")
        else:
            lines.append(f"| {name} | **失败** | — | — | {r.get('err', '')[:80]} |")
    if use_est:
        lines.append("")
        lines.append("\\* 该引擎没报 usage：token 数按字符估算（误差可接受，只用来横向对比）。")
    return "\n".join(lines)

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="本机引擎 × 模型 搭配实测")
    ap.add_argument("--file", type=Path, default=Path("engine_bench.yaml"), help="combos.yaml 路径")
    ap.add_argument("--list", dest="list_url", default="", help="列出某个端点里的模型后退出")
    ap.add_argument("-n", "--runs", type=int, default=3, help="每个搭配跑几轮（默认 3）")
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--only", default="")
    ap.add_argument("--output", type=Path, default=None, help="把报告写到这个 Markdown 文件")
    ap.add_argument("--jsonl", type=Path, default=None, help="把原始结果写进这个 JSONL")
    args = ap.parse_args(argv)

    if args.list_url:
        models = list_models(args.list_url)
        print("端点里的模型：" if models else "拿不到模型列表（端点没开 / 地址不对）")
        for m in models:
            print(" -", m)
        return 0 if models else 1

    if not args.file.is_file():
        print(f"找不到 {args.file} —— 先写一份 combos.yaml（格式见 yuandai/engine_bench.py 模块文档）。")
        return 2
    combos = load_combos(args.file, args.only)
    if not combos:
        print("combos.yaml 里没有可用的搭配（每项都要 base_url + model）。")
        return 2

    rows: list[tuple[str, str, dict]] = []
    jsonl_lines = []
    use_est = False
    for combo in combos:
        print(f"== {combo.name} ==  ({combo.model})", flush=True)
        samples = []
        for i in range(max(1, args.runs)):
            s = run_one(combo, CHAT_PROMPT, args.max_tokens)
            if not s.ok:
                print(f"   第{i + 1}轮：快测失败（{s.err}），改用阅读提示重试", flush=True)
                s = run_one(combo, READ_PROMPT, args.max_tokens)
            samples.append(s)
            if s.ok:
                print(f"   第{i + 1}轮：首字 {s.ttft:.2f}s，写 {s.write_tok_s:.2f} tok/s（{'估算' if s.estimated else 'usage'}）", flush=True)
            else:
                print(f"   第{i + 1}轮：出错 {s.err[:200]}", flush=True)
            time.sleep(0.5)
        r = score(samples)
        if r.get("estimated"):
            use_est = True
        rows.append((combo.name, combo.model, r))
        jsonl_lines.append(json.dumps({"name": combo.name, "model": combo.model, **r}, ensure_ascii=False))

    table = render_table(rows, use_est)
    print()
    print(table)
    if args.output:
        args.output.write_text(table + "\n", encoding="utf-8")
        print(f"\n报告已写到 {args.output}")
    if args.jsonl:
        args.jsonl.write_text("\n".join(jsonl_lines) + "\n", encoding="utf-8")
        print(f"原始记录已写到 {args.jsonl}")
    return 0

if __name__ == "__main__":
    sys.exit(main())

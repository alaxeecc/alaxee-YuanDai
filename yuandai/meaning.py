"""按意思找记忆：把记忆和这句话都变成向量（embedding），意思相近的排在前面。

为什么要：记忆多到放不进系统提示时，原来只按关键词挑——“我家那只小家伙”和“用户养了一只英短猫”
一个字都对不上，就想不起来。向量能把意思相近、用词不同的找出来。

怎么做（docs/MEMORY.md 第 4 节）：
- 向量服务走 OpenAI 兼容的 /embeddings 接口，和聊天模型分开设置（DeepSeek 等很多聊天服务没有这个接口）。
  默认用硅基流动的 BAAI/bge-m3（免费、中文好）：已经有硅基流动 Key（例如语音识别用过）就直接能用。
- 和关键词一起排（RRF 融合）：关键词精确、向量懂意思，两边互补；向量服务没设置或出错时只按关键词，
  不影响聊天（出错后 2 分钟内不再试）。
- 向量只是缓存（data/memory/vectors.json），不是记忆本身：换了向量模型就重新算，删掉也没关系。
  记忆的原文、来源和经过仍只在 facts.jsonl（和 PI 的“摘要不能替代来源”一致）。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from .net import NET

# 服务预设：key_env 和聊天模型、语音用的是同一套变量名（同一家服务只填一次 Key）
PROVIDERS = [
    {"id": "siliconflow", "name": "硅基流动 BAAI/bge-m3（免费，中文好）", "base_url": "https://api.siliconflow.cn/v1",
     "model": "BAAI/bge-m3", "key_env": "SILICONFLOW_API_KEY", "needs_key": True,
     "key_url": "https://cloud.siliconflow.cn/account/ak"},
    {"id": "openai", "name": "OpenAI text-embedding-3-small（收费）", "base_url": "https://api.openai.com/v1",
     "model": "text-embedding-3-small", "key_env": "OPENAI_API_KEY", "needs_key": True,
     "key_url": "https://platform.openai.com/api-keys"},
    {"id": "ollama", "name": "本机 Ollama（需要先 ollama pull bge-m3）", "base_url": "http://127.0.0.1:11434/v1",
     "model": "bge-m3", "key_env": "", "needs_key": False, "key_url": ""},
    {"id": "custom", "name": "其他（OpenAI 兼容的 /embeddings 接口）", "base_url": "", "model": "",
     "key_env": "YUANDAI_MEANING_KEY", "needs_key": False, "key_url": ""},
    {"id": "off", "name": "不用（只按关键词找）", "base_url": "", "model": "", "key_env": "", "needs_key": False,
     "key_url": ""},
]
_BY_ID = {p["id"]: p for p in PROVIDERS}
DEFAULT_PROVIDER = "siliconflow"

TIMEOUT = 8.0          # 秒：聊天在等它，宁可退回关键词也不能卡住
RETRY_AFTER = 120.0    # 出错后多久再试
BATCH = 32             # 一次请求最多几段文字
QUERY_CACHE = 32
RRF_K = 60


def resolve(local: dict | None, env: dict[str, str]) -> dict:
    """settings.local.yaml 的 meaning 一节 + Key → 真正要用的设置。enabled=False 时只按关键词。"""
    raw = local if isinstance(local, dict) else {}
    pid = str(raw.get("provider") or DEFAULT_PROVIDER)
    if pid not in _BY_ID:
        pid = DEFAULT_PROVIDER
    p = _BY_ID[pid]
    base_url = (str(raw.get("base_url") or "").strip() if pid == "custom" else p["base_url"]).rstrip("/")
    model = str(raw.get("model") or "").strip() or p["model"]
    key = (env.get(p["key_env"], "") or "").strip() if p["key_env"] else ""
    problem = ""
    if pid == "off":
        problem = "没有开启（只按关键词找）"
    elif not base_url or not model:
        problem = "还没填接口地址和模型名"
    elif p["needs_key"] and not key:
        problem = f"还没有填「{p['name'].split('（')[0]}」的 Key"
    return {"provider": pid, "name": p["name"], "base_url": base_url, "model": model, "api_key": key,
            "key_env": p["key_env"], "needs_key": p["needs_key"], "enabled": not problem, "problem": problem}


def normalize(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def cosine(a: list[float], b: list[float]) -> float:
    """两个都已归一化：点积就是余弦相似度。"""
    return sum(x * y for x, y in zip(a, b))


def rrf(*rankings: list[str], k: int = RRF_K) -> dict[str, float]:
    """倒数排名融合：每个排名里第 r 名得 1/(k+r)。"""
    out: dict[str, float] = {}
    for ranking in rankings:
        for r, key in enumerate(ranking, 1):
            out[key] = out.get(key, 0.0) + 1.0 / (k + r)
    return out


class EmbeddingError(Exception):
    pass


def embed_remote(cfg: dict, texts: list[str], transport: httpx.BaseTransport | None = None) -> list[list[float]]:
    """调用 OpenAI 兼容的 /embeddings。出错抛 EmbeddingError（话是给用户看的）。"""
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = f"Bearer {cfg['api_key']}"
    out: list[list[float]] = []
    try:
        with httpx.Client(base_url=cfg["base_url"], timeout=TIMEOUT, headers=headers, transport=transport, trust_env=False,
                          proxy=None if transport is not None else NET.route(cfg["base_url"])) as http:
            for i in range(0, len(texts), BATCH):
                part = texts[i:i + BATCH]
                r = http.post("/embeddings", json={"model": cfg["model"], "input": part, "encoding_format": "float"})
                if r.status_code >= 400:
                    raise EmbeddingError(_explain(r))
                data = r.json().get("data")
                if not isinstance(data, list) or len(data) != len(part):
                    raise EmbeddingError("向量服务的回复格式不对（没有 data 或条数对不上）")
                for item in sorted(data, key=lambda d: d.get("index", 0)):
                    vec = item.get("embedding")
                    if not isinstance(vec, list) or not vec:
                        raise EmbeddingError("向量服务的回复里没有向量（可能这个模型不是向量模型）")
                    out.append(normalize([float(x) for x in vec]))
    except httpx.TimeoutException as e:
        raise EmbeddingError(f"向量服务 {TIMEOUT:.0f} 秒没有回应") from e
    except httpx.HTTPError as e:
        raise EmbeddingError(f"连不上向量服务（{type(e).__name__}）。请检查网络、代理和地址") from e
    except ValueError as e:
        raise EmbeddingError("向量服务的回复不是 JSON") from e
    return out


def _explain(r: httpx.Response) -> str:
    try:
        msg = r.json()
        msg = (msg.get("error") or {}).get("message") if isinstance(msg.get("error"), dict) else msg.get("message") or msg
    except ValueError:
        msg = r.text
    msg = str(msg)[:200]
    if r.status_code in (401, 403):
        return f"向量服务说 Key 不对或没有权限（{r.status_code}）：{msg}"
    if r.status_code == 404:
        return f"向量服务没有这个接口或模型（404），请检查地址和模型名：{msg}"
    if r.status_code == 429:
        return f"向量服务说请求太频繁（429）：{msg}"
    return f"向量服务出错（{r.status_code}）：{msg}"


class MeaningIndex:
    """记忆的向量缓存 + 查询。线程安全；出错后一段时间内直接返回 None（调用方退回关键词）。"""

    def __init__(self, path: Path, cfg: dict, embed=None):
        self.path = Path(path)
        self.cfg = dict(cfg or {})
        self._embed = embed or (lambda texts: embed_remote(self.cfg, texts))
        self._lock = threading.Lock()
        self._items: dict[str, dict] | None = None
        self._queries: dict[str, list[float]] = {}
        self.error = ""
        self.failed_at = 0.0
        self.last_ok = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.cfg.get("enabled"))

    @property
    def model_key(self) -> str:
        return f"{self.cfg.get('base_url', '')}|{self.cfg.get('model', '')}"

    def status(self) -> dict:
        cooling = self.failed_at and time.time() - self.failed_at < RETRY_AFTER
        return {"enabled": self.enabled, "problem": self.cfg.get("problem", ""), "error": self.error,
                "cooling": bool(cooling), "last_ok": self.last_ok, "cached": len(self._load())}

    # ----- 缓存
    def _load(self) -> dict[str, dict]:
        if self._items is None:
            items: dict[str, dict] = {}
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("model") == self.model_key and isinstance(data.get("items"), dict):
                    items = data["items"]
            except (OSError, ValueError):
                pass
            self._items = items
        return self._items

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".vectors-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"model": self.model_key, "items": self._items}, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError:
            pass   # 只是缓存：存不下下次重算

    @staticmethod
    def _hash(text: str) -> str:
        return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]

    def _call(self, texts: list[str]) -> list[list[float]] | None:
        if not self.enabled or not texts:
            return None if not self.enabled else []
        if self.failed_at and time.time() - self.failed_at < RETRY_AFTER:
            return None
        try:
            vecs = self._embed(texts)
        except Exception as e:  # noqa: BLE001 — 任何问题都退回关键词，不影响聊天
            self.error = str(e)[:300] if isinstance(e, EmbeddingError) else f"{type(e).__name__}: {e}"[:300]
            self.failed_at = time.time()
            return None
        self.error, self.failed_at, self.last_ok = "", 0.0, time.time()
        return vecs

    # ----- 对外
    def vectors(self, items: list[tuple[str, str]]) -> dict[str, list[float]] | None:
        """[(id, 文字)] → {id: 向量}。缺的一次补算并存盘；服务不可用时返回 None。"""
        with self._lock:
            cache = self._load()
            missing = [(k, t) for k, t in items if (cache.get(k) or {}).get("h") != self._hash(t)]
            if missing:
                vecs = self._call([t for _, t in missing])
                if vecs is None:
                    return None
                for (k, t), v in zip(missing, vecs):
                    cache[k] = {"h": self._hash(t), "v": [round(x, 6) for x in v]}
                self._save()
            return {k: cache[k]["v"] for k, _ in items if k in cache}

    def query(self, text: str) -> list[float] | None:
        text = " ".join((text or "").split())[:2000]
        if not text:
            return None
        with self._lock:
            if text in self._queries:
                return self._queries[text]
            vecs = self._call([text])
            if not vecs:
                return None
            if len(self._queries) >= QUERY_CACHE:
                self._queries.pop(next(iter(self._queries)))
            self._queries[text] = vecs[0]
            return vecs[0]

    def similarities(self, query: str, items: list[tuple[str, str]]) -> dict[str, float] | None:
        """{id: 和这句话的余弦相似度}；服务不可用时 None。"""
        if not self.enabled or not items:
            return None
        q = self.query(query)
        if q is None:
            return None
        vecs = self.vectors(items)
        if vecs is None:
            return None
        return {k: cosine(q, v) for k, v in vecs.items()}

    def test(self) -> dict[str, Any]:
        """设置页“测试”：算三句话的相似度，让用户看到“意思相近的分数更高”。"""
        if not self.enabled:
            return {"ok": False, "error": self.cfg.get("problem") or "没有开启"}
        texts = ["我家那只小家伙叫什么来着？", "用户养了一只英短猫，名叫年糕", "用户每周三下午要开部门例会"]
        t0 = time.time()
        try:
            vecs = self._embed(texts)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e)[:300]}
        self.error, self.failed_at, self.last_ok = "", 0.0, time.time()
        return {"ok": True, "ms": int((time.time() - t0) * 1000), "dims": len(vecs[0]), "query": texts[0],
                "pairs": [{"text": texts[1], "score": round(cosine(vecs[0], vecs[1]), 3)},
                          {"text": texts[2], "score": round(cosine(vecs[0], vecs[2]), 3)}]}

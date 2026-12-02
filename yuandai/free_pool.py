"""免费模型池：他填过 Key 的每家服务（和不用 Key 的几家）里标成免费的模型，自动收集、自动试、自动轮换。

12-02 他：“网上有很多免费的额度……可以自动检测免费模型……或许只是免费 api 就足够满足我使用”。
以前只能手动选日常 / 后台 / 备用几个，几个都用完今天的次数（429）她就停下，项目一做就失败。现在：
- 每 6 小时把各家的模型列表拉一遍，挑出标成免费的（列表里价格是 0、名字带 free、各家已知免费的，见 api_health.free_note），
  能聊天、没说不会用工具的才要；
- 新出现的、没试过的，每个问一句很短的（带一个工具）试一次（每次最多 POOL_PROBE 个，花不了多少次数）；
- 每次问模型时，自己选的那几个后面接上池子里能用的（routing.RoutedLLM 的 extra）：今天次数用完、限流、
  连不上的自动跳过（api_health 记着），换下一个，一家出问题不至于全停。
池子只放免费的，不会花钱。他可以在模型列表顶上关掉。
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

REFRESH = 6 * 3600        # 多久重新拉一次列表
POOL_MAX = 10             # 接在后面的最多几个（太多的话都不行时要试很久）
PER_HOST = 3              # 同一家最多几个（一家出问题不至于全停）
POOL_PROBE = 12           # 每次最多试几个新的
BILLS_AFTER_FREE = ("dashscope",)   # 通义千问：新账户的免费额度用完直接扣费
_SKIP_NAMES = ("embed", "rerank", "tts", "whisper", "image", "audio", "guard", "ocr", "asr", "speech", "kolors",
               "flux", "-vl", "vl-", "omni", "search", "moderation", "draw", "video")
# 名字里能看出来的、做事比较靠谱的系列（越靠前越先用）；看不出来的按参数量
_FAMILIES = ("deepseek-v4", "kimi-k3", "glm-5", "qwen4", "qwen3.8", "qwen3.7", "minimax-m3", "gpt-oss-120b",
             "deepseek", "kimi", "glm", "qwen3", "gpt-oss", "llama-4", "llama-3.3", "gemma", "mistral", "qwen")


def size_b(model: str) -> float:
    """名字里写的参数量（B）：qwen3-235b-a22b → 235；看不出来是 0。"""
    m = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)b(?![a-z])", (model or "").lower())
    return max((float(x) for x in m), default=0.0)


def family_rank(model: str) -> int:
    low = (model or "").lower()
    return next((i for i, f in enumerate(_FAMILIES) if f in low), len(_FAMILIES))


def wanted(model: dict) -> bool:
    """模型列表里的一项（_model_info + free 标记）要不要放进池子。"""
    mid = str(model.get("id") or "").lower()
    if model.get("kind", "chat") != "chat" or model.get("free") not in ("free", "tier"):
        return False
    if model.get("tools") is False or any(w in mid for w in _SKIP_NAMES):
        return False
    return True


def spread_key(m: dict) -> str:
    """一家最多放几个时的“一家”：平常是一个地址；magpie 这样的本机网关背后是很多家，按模型名前面的服务名分
    （magpie 的模型名是“服务/模型”，比如 opencode-zen-free/deepseek-v4.1-flash-free）。"""
    from .models import gateway_name
    base = m.get("base_url", "")
    model = str(m.get("model") or "")
    if gateway_name(base) and "/" in model:
        return f"{base}|{model.split('/', 1)[0]}"
    return base


class FreePool:
    """data/free_pool.json：{"at": 上次拉列表, "models": [{provider, base_url, model}], "probed": {key: 时间}}。"""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.refreshing = False
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        raw = raw if isinstance(raw, dict) else {}
        self.at = float(raw.get("at") or 0)
        self.models: list[dict] = [m for m in raw.get("models") or [] if isinstance(m, dict) and m.get("model")]
        self.probed: dict[str, float] = dict(raw.get("probed") or {})
        self.errors: list[dict] = list(raw.get("errors") or [])
        self._clients: dict[tuple, Any] = {}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"at": self.at, "models": self.models, "probed": self.probed,
                                       "errors": self.errors}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def due(self, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        return not self.refreshing and now - self.at >= REFRESH

    # ------------------------------------------------------------ 拉列表、试新的
    def refresh(self, sources: list[tuple[dict, str, str]], list_models: Callable[[str, str], list[dict]],
                annotate: Callable[[str, dict], str], probe: Callable[[str, str, str], None] | None = None,
                now: float | None = None) -> dict:
        """sources：(服务, 地址, Key)；list_models(地址, Key) → 模型列表；annotate(地址, 模型) → free / tier / paid / ""；
        probe(地址, 模型, Key)：问一句很短的（成没成由客户端记进 api_health）。"""
        now = time.time() if now is None else now
        self.refreshing = True
        try:
            found, errors = [], []
            for p, base, key in sources:
                if any(h in base.lower() for h in BILLS_AFTER_FREE):
                    continue                    # 送的额度用完就自动扣钱的：不放进池子（他说过先不充值，也别悄悄花钱）
                try:
                    items = list_models(base, key)
                except Exception as e:  # noqa: BLE001 — 一家拿不到不影响别家
                    if not p.get("gateway"):        # magpie 没开不算错（开了下次就拉到了）
                        errors.append({"provider": p.get("name", ""), "error": str(e)[:200]})
                    continue
                for m in items:
                    m = dict(m, free=annotate(base, m))
                    if wanted(m):
                        found.append({"provider": p["id"], "name": p.get("name", ""), "base_url": base.rstrip("/"),
                                      "model": m["id"], "free": m["free"]})
            tried = 0
            if probe is not None:
                for m in found:
                    k = f"{m['base_url']}|{m['model']}"
                    if tried >= POOL_PROBE or now - float(self.probed.get(k) or 0) < 7 * 86400:
                        continue
                    key = next((s[2] for s in sources if s[1].rstrip("/") == m["base_url"]), "")
                    try:
                        probe(m["base_url"], m["model"], key)
                    except Exception:  # noqa: BLE001
                        pass
                    self.probed[k] = round(now, 1)
                    tried += 1
            with self._lock:
                self.models, self.errors, self.at = found, errors, now
                self.probed = {k: v for k, v in self.probed.items() if now - v < 30 * 86400}
                self._save()
            return {"found": len(found), "probed": tried, "errors": errors}
        finally:
            self.refreshing = False

    # ------------------------------------------------------------ 排顺序
    def ranked(self, health=None, now: float | None = None, limit: int = POOL_MAX) -> list[dict]:
        """能用的排前面：试过能用（成功率高、快）→ 没试过 → 暂时用不了的不要。同一家最多 PER_HOST 个。"""
        now = time.time() if now is None else now
        rows = []
        for m in self.models:
            rec = health.data.get(f"{m['base_url']}|{m['model']}") if health is not None else None
            log = [r for r in (rec or {}).get("log") or [] if now - float(r.get("t") or 0) < 7 * 86400]
            oks = sum(1 for r in log if r.get("ok"))
            if rec and (rec.get("sticky") or rec.get("tools") is False):
                continue                                  # Key 不对 / 下架了 / 不会用工具：不要
            big = int((rec or {}).get("too_big") or 0)
            if big and big < 20000:
                continue                                  # 她一次的请求它收不下
            rate = oks / len(log) if log else None
            ms = [r["ms"] for r in log if r.get("ok") and r.get("ms")]
            tier = 0 if rate is not None and rate >= 0.6 else 1 if rate is None else 2
            rows.append((tier, family_rank(m["model"]), -size_b(m["model"]), -(rate or 0),
                         (sum(ms) / len(ms)) if ms else 9e9, m, rate))
        rows.sort(key=lambda r: r[:5])
        out, per = [], {}
        for *_, m, rate in rows:
            k = spread_key(m)
            if per.get(k, 0) >= PER_HOST:
                continue
            per[k] = per.get(k, 0) + 1
            out.append(dict(m, rate=None if rate is None else round(rate, 2)))
            if len(out) >= limit:
                break
        return out

    def clients(self, make: Callable[[str, str, str], Any], keys: dict[str, str], health=None) -> list[tuple[str, Any]]:
        """接在后面用的客户端（同一个模型复用同一个，别每次重建连接）。keys：地址 → Key。"""
        out = []
        for m in self.ranked(health):
            key = keys.get(m["base_url"], "")
            ck = (m["base_url"], m["model"], key)
            c = self._clients.get(ck)
            if c is None:
                c = self._clients[ck] = make(m["base_url"], m["model"], key)
            out.append((m["model"], c))
        return out

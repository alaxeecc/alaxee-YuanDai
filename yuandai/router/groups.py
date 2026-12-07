"""模型组（12-07 路由第 2、4 次）：一组 = 一串模型，可以来自 magpie、他自己填的任何一家、免费池，按一种路由方式轮着用。

存在 settings.local.yaml 的 model_groups（跟着设置同步，重装后还在）；正在用哪个组是 main_group。
（不放进 routing：那一节是 12-02 拿掉界面的“按任务分工”，config.drop_hidden 会删掉它。组有界面：顶栏换模型的面板、设置页。）

    model_groups:
      - id: g-1a2b3c
        name: 稳
        mode: order            # order 按顺序 / round 轮流 / fast 最快 / cheap 最便宜 / weight 按比例
        template: steady       # 用模板建的、他没改过：成员跟着实测自己更新；他一改就清空，不再跟着变
        members:
          - {provider: magpie, model: group/smart-split}
          - {provider: deepseek, model: deepseek-v4.1-flash, weight: 3}

自动成组：同一个模型在两家以上都有（magpie 和他自己填的 Key 都有 DeepSeek V4.1 Flash），一家挂了另一家顶上，
他什么都不用设（Twins）。免费的不会自动顶上收费的那家（他说过别悄悄花钱）。各家有哪些模型记在 data/model_catalog.json（缓存）。
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .order import MODES, ORDER, ROUND, FAST, CHEAP, price, speed

GROUP_MODEL = re.compile(r"^(group|auto)/", re.I)
MAX_MEMBERS = 12
MAX_GROUPS = 20

# 模板：建组时一点就有（强弱靠标价、名字里的档次和这里的实测，不写死模型名）
TEMPLATES = {
    "steady": {"name": "稳", "mode": ORDER, "note": "最强的 2–3 个，按顺序：前面的用不了才换后面的"},
    "fast": {"name": "快", "mode": FAST, "note": "实测最快的几个，最快的先上"},
    "cheap": {"name": "省", "mode": CHEAP, "note": "免费的优先，能力够用的排前面"},
    "round": {"name": "轮流", "mode": ROUND, "note": "几个免费的轮着用，摊开各家的额度"},
}


def new_id() -> str:
    return "g-" + secrets.token_hex(3)


def clean(raw: Any) -> list[dict]:
    """settings.local.yaml 的 model_groups → 干净的列表（坏的条目丢掉，不报错）。"""
    out, seen = [], set()
    for g in raw if isinstance(raw, list) else []:
        if not isinstance(g, dict):
            continue
        gid = str(g.get("id") or "").strip()[:24] or new_id()
        if gid in seen:
            continue
        seen.add(gid)
        mode = str(g.get("mode") or ORDER)
        members, keys = [], set()
        for m in g.get("members") or []:
            if not isinstance(m, dict) or not m.get("provider") or not m.get("model"):
                continue
            k = (str(m["provider"]), str(m["model"]))
            if k in keys:
                continue
            keys.add(k)
            try:
                w = max(1, min(1000, int(m.get("weight") or 1)))
            except (TypeError, ValueError):
                w = 1
            members.append({"provider": k[0], "model": k[1], **({"weight": w} if w != 1 else {})})
        tpl = str(g.get("template") or "")
        out.append({"id": gid, "name": str(g.get("name") or "").strip()[:30] or "我的组",
                    "mode": mode if mode in MODES else ORDER, "members": members[:MAX_MEMBERS],
                    **({"template": tpl} if tpl in TEMPLATES else {})})
    return out[:MAX_GROUPS]


def resolve(local: dict, env: dict[str, str], customs: list[dict], entry: Callable[..., dict]) -> list[dict]:
    """→ [{id, name, mode, template?, members: [routing 的一栏（地址、Key、能不能用、为什么）+ weight]}]。"""
    groups = clean((local or {}).get("model_groups"))
    for g in groups:
        g["members"] = [dict(entry(m["provider"], m["model"], env, customs), weight=int(m.get("weight") or 1))
                        for m in g["members"]]
    return groups


# ---------------------------------------------------------------- 模板
def from_template(tid: str, cands: list[dict], health=None, now: float | None = None) -> list[dict]:
    """按模板从他能用的模型里挑成员。cands：[{provider, model, base_url, client?}]（收藏、最近用过、正在用的、免费池）。
    → [{provider, model}]。挑法：稳 = 能力分最高的 3 个；快 = 实测最快的 4 个；省 = 免费里能力最高的 4 个；
    轮流 = 免费里不弱的 4 个。都排除弱的（老失败、不会工具），除非剩下的不够 2 个。"""
    from . import rank
    from ..api_health import key_of
    rows = []
    for c in cands:
        rec = health.data.get(key_of(c.get("base_url", ""), c["model"])) if health is not None else None
        stub = _Stub(c.get("base_url", ""), c["model"])
        rows.append({**c, "score": rank.score(rec, c["model"], now), "tier": rank.tier(rec, c["model"]),
                     "price": price(stub), "speed": speed(rec, now)})
    good = [r for r in rows if r["tier"] != rank.WEAK]
    if len(good) < 2:
        good = rows
    if tid == "steady":
        pick = sorted(good, key=lambda r: -r["score"])[:3]
    elif tid == "fast":
        known = sorted((r for r in good if r["speed"]), key=lambda r: r["speed"]["expect"])
        pick = (known + [r for r in good if not r["speed"]])[:4]
    elif tid == "cheap":
        pick = sorted(good, key=lambda r: (r["price"] > 0, r["price"], -r["score"]))[:4]
    elif tid == "round":
        free = [r for r in good if r["price"] == 0]
        pick = sorted(free or good, key=lambda r: -r["score"])[:4]
    else:
        pick = []
    return [{"provider": r["provider"], "model": r["model"]} for r in pick]


class _Stub:
    """只为了算价钱：order.price 要的是“有 settings 的客户端”。"""

    def __init__(self, base_url: str, model: str):
        self.settings = type("S", (), {"base_url": base_url, "model": model})()
        self.local = None


# ---------------------------------------------------------------- 各家有哪些模型（缓存）
class Catalog:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.data: dict[str, dict] = raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            self.data = {}

    def put(self, base: str, models: list) -> None:
        ids = [str(m.get("id") if isinstance(m, dict) else m) for m in models or []
               if (not isinstance(m, dict) or m.get("kind", "chat") == "chat") and (m.get("id") if isinstance(m, dict) else m)]
        base = (base or "").rstrip("/")
        with self._lock:
            if self.data.get(base, {}).get("ids") == ids:
                self.data[base]["t"] = round(time.time(), 1)
                return
            self.data[base] = {"t": round(time.time(), 1), "ids": ids[:2000]}
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")
                tmp.replace(self.path)
            except OSError:
                pass

    def ids(self, base: str) -> list[str]:
        return list((self.data.get((base or "").rstrip("/")) or {}).get("ids") or [])


def norm(model: str) -> str:
    """同一个模型在不同家的名字：去掉前面的厂商路径和 :free / -free（deepseek/deepseek-v4.1-flash = deepseek-v4.1-flash）。"""
    m = (model or "").strip().lower().rsplit("/", 1)[-1]
    for suf in (":free", "-free"):
        if m.endswith(suf):
            m = m[: -len(suf)]
    return m


class Twins:
    """自动成组：同一个模型在别家也有 → 接在它后面，一家挂了另一家顶上。
    sources() → [(服务 id, 名字, 地址, Key)]（填过 Key 的云端服务、magpie 这种网关）；make(地址, 模型, Key) → 客户端。"""

    def __init__(self, sources: Callable[[], list[tuple[str, str, str, str]]], catalog: Catalog,
                 make: Callable[[str, str, str], Any]):
        self.sources, self.catalog, self.make = sources, catalog, make
        self._made: dict[tuple, Any] = {}
        self._lock = threading.Lock()

    def find(self, base: str, model: str) -> list[tuple[str, str, str, str, str]]:
        """→ [(服务 id, 名字, 地址, 模型, Key)]：别家的同一个模型。"""
        from ..models import is_local_url
        if not model or GROUP_MODEL.match(model) or is_local_url(base or ""):
            return []
        n, mine, out = norm(model), (base or "").rstrip("/"), []
        try:
            srcs = list(self.sources() or [])
        except Exception:  # noqa: BLE001
            return []
        for pid, name, b, key in srcs:
            b = (b or "").rstrip("/")
            if b == mine or is_local_url(b):
                continue
            hit = next((mid for mid in self.catalog.ids(b) if norm(mid) == n and not GROUP_MODEL.match(mid)), None)
            if hit:
                out.append((pid, name, b, hit, key))
        return out

    def of(self, client: Any) -> list[tuple[str, Any]]:
        st = getattr(client, "settings", None)
        if st is None:
            return []
        mine = price(client)
        out = []
        for _pid, name, b, mid, key in self.find(getattr(st, "base_url", ""), getattr(st, "model", "")):
            if mine == 0 and price(_Stub(b, mid)) > 0:
                continue                       # 免费的不自动顶上收费的那家
            with self._lock:
                c = self._made.get((b, mid))
                if c is None:
                    try:
                        c = self._made[(b, mid)] = self.make(b, mid, key)
                    except Exception:  # noqa: BLE001
                        continue
            out.append((f"{mid} · {name}", c))
        return out[:3]

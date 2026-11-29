"""他能等多久：不用写死的秒数，从他的反应里学。

以前很多地方是死规定（一句要 40 秒以上算太慢、最多想 20 秒……），对他不一定对：有的人等一分钟也没关系，有的人十秒就急了；
聊天和让她做事能等的也不一样。这里记下每一轮她用了多久、他是什么反应，慢慢估出“他愿意等多久”，别的地方按这个来判断：
- 他按了停止、等的时候催了（“怎么这么慢”“在吗”“？？”）、答完马上抱怨慢：这么久已经太久了 → 往下调得快；
- 等了比估的还久，他也没说什么、接着聊：能等这么久 → 往上调得慢（宁可快一点）。
没学到之前用一般人的估计（聊天 25 秒、做事 150 秒）。
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

PRIOR = {"chat": 25.0, "task": 150.0}
FLOOR = {"chat": 8.0, "task": 30.0}
CEIL = {"chat": 120.0, "task": 900.0}
# 他在等的时候 / 刚答完时说的这些话：嫌慢了
IMPATIENT = re.compile(r"好慢|太慢|这么慢|真慢|很慢|慢死|有点慢|慢了|卡住|卡了|好卡|没反应|没动静|怎么还|还没好|还没完|还要多久|"
                       r"在吗|人呢|快点|快一点|等半天|等了半天|"
                       r"^\s*[?？。.…]+\s*$|^\s*(喂|hello|hi)\s*[?？!！]*\s*$", re.I)


def sounds_impatient(text: str) -> bool:
    t = str(text or "").strip()
    return bool(t) and len(t) <= 40 and bool(IMPATIENT.search(t))


class Patience:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self.data = self._load()

    def _load(self) -> dict:
        try:
            d = json.loads(self.path.read_text(encoding="utf-8")) if self.path else {}
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def seconds(self, kind: str = "chat") -> float:
        """他大概愿意等多少秒（这一类）。"""
        rec = self.data.get(kind) or {}
        return float(rec.get("ok") or PRIOR.get(kind, PRIOR["chat"]))

    def observe(self, kind: str, waited: float, how: str) -> float:
        """记一次：how = "quiet"（等完了没说什么）/ "stopped"（按了停止）/ "nudged"（催了、嫌慢）。返回新的估计。"""
        kind = kind if kind in PRIOR else "chat"
        waited = max(0.0, float(waited or 0))
        with self._lock:
            rec = self.data.setdefault(kind, {})
            cur = float(rec.get("ok") or PRIOR[kind])
            if how in ("stopped", "nudged"):
                bad = waited * 0.85                    # 等到这时候已经不耐烦了：比这短一点才算行
                if bad < cur:
                    cur = cur * 0.5 + bad * 0.5
                rec["impatient"] = int(rec.get("impatient") or 0) + 1
            elif how == "quiet" and waited > cur:
                cur = cur * 0.9 + waited * 0.1        # 等了这么久也没说什么：慢慢往上调
                rec["quiet_long"] = int(rec.get("quiet_long") or 0) + 1
            else:
                return cur
            cur = round(min(CEIL[kind], max(FLOOR[kind], cur)), 1)
            rec["ok"] = cur
            rec["n"] = int(rec.get("n") or 0) + 1
            rec["last"] = {"how": how, "waited": round(waited, 1), "at": time.time()}
            self._save()
            return cur

    def info(self) -> dict:
        out = {}
        for kind in PRIOR:
            rec = self.data.get(kind) or {}
            out[kind] = {"seconds": self.seconds(kind), "learned": bool(rec.get("n")),
                         "impatient": int(rec.get("impatient") or 0), "quiet_long": int(rec.get("quiet_long") or 0)}
        return out

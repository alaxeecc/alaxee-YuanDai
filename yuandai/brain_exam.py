"""本机模型的能力考试（12-06 他：“她判断模型强弱可能不靠谱，网上评测很多、也没有固定的参照，要更聪明一点”）。

以前比模型强弱只按文件算：参数量（MoE 激活少打折）× 量化留下几成。同一个系列的不同量化这样比是对的，跨系列就不靠谱：
35B-A3B 和 27B 稠密谁强、去了审查（abliterated / uncensored）的改版掉了多少，都算不出来，网上的评测又各说各的。

这里给每个模型出同一套有标准答案的小题，程序判分（不让模型给自己打分），在这台电脑上、用她平时的用法（中文、不先想、
回答要短、要按格式、要会填工具参数、要在一长段记忆里找对东西）实际考一遍：
- 题目覆盖她的日常：算数和应用题、逻辑、读代码、日期、按格式（JSON）、填工具调用、长一点的资料里找东西、中文语义、
  数字母这种小模型常错的。难度拉开：4B 能答对的不多，27B 能答对大半。
- 一题一个短回答（不先想），整套在每秒 10 tok 的模型上两三分钟。他不在时考：换模型试速度时顺便考（模型已经开着），
  现在用的这个没考过也考一次。同一个模型文件考一次就记住（题目改了版本号才重考）。
- 一道题都答不对（或者几乎都是空的）不算成绩：那是引擎 / 模板坏了，不是模型笨（自检会管）。
- 分数有误差：18 道题差一两道分不出高下。local_brain 比模型时差不到 MARGIN 当作一样，再按参数量和量化比；
  同一个模型的不同量化只看参数和量化（考题分不出 Q4 和 IQ3 的差别，他 12-06 说过不能当成“差不多”）。
"""
from __future__ import annotations

import json
import re
from typing import Callable

EXAM_V = 1
MARGIN = 0.1              # 两个分数差不到这么多（18 道题差一两道）：当作一样，不拿来分高下
MIN_VALID = 0.06          # 低于这个（18 道对不到 2 道）：多半是引擎 / 模板坏了，不算成绩
SLOPE = 0.16              # 没考过的模型按参数估分：能力（折合稠密 B）每翻 e 倍，分数大约高这么多（考过两个以上时按实际的算）

_NOTES = [
    "他说下周三要去杭州出差，住在西湖边的酒店。", "他朋友老周养了一条柯基，叫土豆。", "他不吃香菜，也不太能吃辣。",
    "他的显卡是 RX 9060 XT，内存 32 GB。", "他喜欢在晚上十点以后写代码。", "他妹妹在读研究生，学的是材料。",
    "他上个月换了新的机械键盘，是茶轴。", "他家的猫叫芝麻，是一只三岁的橘猫。", "他说周末想去看一场电影。",
    "他提过想学日语，但一直没开始。", "他的生日在十一月。", "他常用的编辑器是 VS Code。",
    "他觉得早上的会太多了。", "他喝咖啡只喝美式，不加糖。", "他说以后想养一只狗，但现在没时间。",
]
_MEMORY = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(_NOTES))


def _num(text: str) -> str:
    """回答里最后一个数（全角也认）。"""
    t = (text or "").translate(str.maketrans("０１２３４５６７８９．－／", "0123456789.-/"))
    found = re.findall(r"-?\d+(?:\.\d+)?(?:/\d+)?", t.replace(",", ""))
    return found[-1] if found else ""


def _is_num(want: str) -> Callable[[str], bool]:
    def check(a: str) -> bool:
        got = _num(a)
        if not got:
            return False
        try:
            return abs(float(got) - float(want)) < 1e-6
        except ValueError:
            return got == want
    return check


def _has(*words: str, bad: tuple[str, ...] = ()) -> Callable[[str], bool]:
    def check(a: str) -> bool:
        low = (a or "").lower()
        return any(w.lower() in low for w in words) and not any(b.lower() in low for b in bad)
    return check


def _json_obj(a: str) -> dict | None:
    t = (a or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I)
    m = re.search(r"\{.*\}", t, re.S)
    if not m:
        return None
    try:
        v = json.loads(m.group(0))
    except ValueError:
        return None
    return v if isinstance(v, dict) else None


def _remind(a: str) -> bool:
    v = _json_obj(a)
    return bool(v) and str(v.get("time", "")).strip() == "15:00" and "开会" in str(v.get("task", ""))


def _tool(a: str) -> bool:
    v = _json_obj(a)
    if not v:
        return False
    args = v.get("args") if isinstance(v.get("args"), dict) else {}
    try:
        days = int(str(args.get("days", "")).strip())
    except ValueError:
        return False
    return v.get("tool") == "get_weather" and "杭州" in str(args.get("city", "")) and days == 3


def _fruits(a: str) -> bool:
    t = (a or "").strip().strip("。.")
    if "\n" in t or "苹果" in t:
        return False
    items = [x.strip() for x in t.split("、")]
    return len(items) == 3 and all(0 < len(x) <= 6 for x in items) and len(set(items)) == 3


def _weekday(want: str) -> Callable[[str], bool]:
    return lambda a: want in (a or "").replace("周", "星期").replace("礼拜", "星期")


# (id, 题目, 最多写几个 token, 判分)
ITEMS: list[tuple[str, str, int, Callable[[str], bool]]] = [
    ("discount", "一件衣服原价 240 元，先打八折，再满 150 减 30，最后要付多少元？只回答一个数字。", 24, _is_num("162")),
    ("ages", "小明比小红大 3 岁，5 年后两人年龄加起来是 41 岁。小红现在几岁？只回答一个数字。", 24, _is_num("14")),
    ("liars", "A、B、C 三人里只有一个人说真话。A 说：“B 在说谎。”B 说：“C 在说谎。”C 说：“A 和 B 都在说谎。”"
              "谁说的是真话？只回答一个字母。", 16, lambda a: re.sub(r"[^A-C]", "", (a or "").upper()[:12])[:1] == "B"),
    ("py_sum", "下面的 Python 会打印什么？只回答打印出来的内容。\nx = [1, 2, 3, 4, 5]\nprint(sum(v * v for v in x if v % 2))",
     24, _is_num("35")),
    ("py_slice", "下面的 Python 会打印什么？只回答打印出来的内容，不要引号。\ns = 'yuandai'\nprint(s[::-1][1:4])", 24,
     lambda a: (a or "").strip().strip("`'\"").strip() == "adn"),
    ("weekday", "2024 年 3 月 1 日是星期五。2024 年 2 月 1 日是星期几？只回答“星期X”。", 16, _weekday("星期四")),
    ("remind", "只输出 JSON，不要别的文字：把“明天下午三点提醒我开会”整理成 {\"time\": ..., \"task\": ...}，"
               "time 用 24 小时制的 HH:MM。", 64, _remind),
    ("tool", "你有一个工具 get_weather(city: str, days: int)。他说：“帮我看看杭州未来三天的天气。”"
             "只输出一行 JSON：{\"tool\": 工具名, \"args\": {参数}}，不要别的文字。", 64, _tool),
    ("stock", "仓库周一有 120 箱货。周二运出 45 箱、运进 30 箱；周三运出的箱数是周二运出的两倍。周三结束后还剩多少箱？"
              "只回答一个数字。", 24, _is_num("15")),
    ("memory_cat", f"下面是她记的关于他的事：\n{_MEMORY}\n\n他家的猫叫什么名字？只回答名字。", 16,
     _has("芝麻", bad=("土豆",))),
    ("memory_trip", f"下面是她记的关于他的事：\n{_MEMORY}\n\n他下周三要去哪个城市？只回答城市名。", 16, _has("杭州")),
    ("letters", "英文单词 strawberry 里有几个字母 r？只回答一个数字。", 16, _is_num("3")),
    ("speed", "一辆车每小时行驶 72 公里，相当于每秒多少米？只回答一个数字。", 24, _is_num("20")),
    ("nearly", "“他差点没摔倒”是说他摔倒了吗？只回答“摔倒了”或者“没摔倒”。", 16, _has("没摔倒")),
    ("fruits", "列出三种水果，用顿号（、）隔开，不要包含苹果，也不要写别的任何文字。", 32, _fruits),
    ("multiples", "1 到 100 的整数里，既不是 3 的倍数、也不是 5 的倍数的有几个？只回答一个数字。", 24, _is_num("53")),
    ("bug", "下面的函数想返回列表里最大的数，哪一行有错（列表里可能全是负数）？只回答行号。\n"
            "1 def biggest(xs):\n2     m = 0\n3     for x in xs:\n4         if x > m:\n5             m = x\n6     return m",
     16, lambda a: _num(a) == "2"),
    ("dice", "同时掷两个六面骰子，点数加起来等于 7 的概率是多少？用最简分数回答，比如 1/2。", 24,
     lambda a: "1/6" in re.sub(r"\s", "", (a or "").translate(str.maketrans("１６／", "16/")))),
]


def clean(text: str) -> str:
    """去掉想的部分（<think>…</think>）和前后空白。"""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return t.strip()


def grade(answers: dict[str, str]) -> dict:
    """{题 id: 回答} → {"score": 0-1, "right": n, "n": 题数, "wrong": [id…], "valid": bool}。"""
    right, wrong, empty = 0, [], 0
    for qid, _q, _n, check in ITEMS:
        a = clean(answers.get(qid, ""))
        if not a:
            empty += 1
        ok = False
        try:
            ok = bool(a) and bool(check(a))
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            right += 1
        else:
            wrong.append(qid)
    n = len(ITEMS)
    score = right / n
    return {"score": round(score, 3), "right": right, "n": n, "wrong": wrong,
            "valid": score >= MIN_VALID and empty < n / 2, "v": EXAM_V}


def run(ask: Callable[[str, int], str], stop: Callable[[], bool] = lambda: False) -> dict | None:
    """一题一题问（ask(题目, 最多几个 token) → 回答），判分。stop() 为真（他回来了）就停：返回 None，下次再考。"""
    answers: dict[str, str] = {}
    for qid, q, n, _check in ITEMS:
        if stop():
            return None
        try:
            answers[qid] = ask(q, n)
        except Exception:  # noqa: BLE001 — 一题出错算答错，不让整场考试作废
            answers[qid] = ""
    return grade(answers)


def fit(points: list[tuple[float, float]]) -> tuple[float, float] | None:
    """考过的模型（ln 能力, 分数）→ 估分的直线 (a, b)：分数 ≈ a + b·ln(能力)。一个点按默认斜率过这个点；没有 = None。"""
    if not points:
        return None
    if len(points) == 1:
        x, y = points[0]
        return y - SLOPE * x, SLOPE
    mx = sum(p[0] for p in points) / len(points)
    my = sum(p[1] for p in points) / len(points)
    var = sum((p[0] - mx) ** 2 for p in points)
    if var < 0.04:                                    # 考过的都差不多大：看不出斜率，用默认的
        return my - SLOPE * mx, SLOPE
    b = sum((p[0] - mx) * (p[1] - my) for p in points) / var
    b = min(max(b, 0.04), 0.4)
    return my - b * mx, b


def label(rec: dict | None) -> str:
    if not rec:
        return ""
    return f"考题对了 {rec.get('right')}/{rec.get('n')}"


__all__ = ["EXAM_V", "ITEMS", "MARGIN", "SLOPE", "fit", "grade", "label", "run", "clean"]

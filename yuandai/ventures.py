"""她自己的项目：自己找路子、自己做、自己算账，赚到钱或者需要他时才说（2026-11-28）。

他说：“我希望她能自己赚钱，做一些自动的项目，不需要我过多插手。”他不知道做什么合适；可以花钱但要看回报；
对外的事（发帖、上架、回买家）让她自己做；只在赚到钱或需要他时才汇报。

怎么运作：
- 一个项目 = 目标 + 她自己定的做法 + 工作日志 + 账本 + 等他回复的事。存在 data/ventures/ventures.json，
  每个项目有自己的文件夹 data/ventures/<编号>/files（她做的东西都在这里，碰不到他别的文件）。
- 他不知道做什么时，先开一个“调研”项目：她按自己的能力和他的条件比较几条路子，写成方案，挑一个开工（不用他拍板）。
- server 的 mind 线程挑一个到时间的项目，让她做一小段（SESSION_MINUTES 以内）。用云端模型时他在聊天她也照做（不抢模型，
  2026-12-02 阶段 1 第 2 项）；用本机模型时只在他空闲 IDLE_BEFORE 以上才做、他一开口就停。他在聊天里用了她的浏览器，项目让出浏览器
  （停下，BROWSER_YIELD 内不开工）。每次给她看项目的目标、做法、最近的日志、账、等他回复的事和规矩，她用平常的工具（查资料、写文件、做 Word/Excel、
  他装了的浏览器自动化之类）做事，最后用 venture_log 写下做了什么、下一步、多久以后再来。被停下的下次接着做。
- 交稿时间（翻译单之类，阶段 1 第 2 项）：她接了有截止时间的单用 venture_log(deadline=) 记下。程序在截止前 URGENT_HOURS 以内
  先排它（最早截止的先做），一次做 LONG_SESSION_MINUTES，下次来不晚于截止前 LAST_CALL_HOURS；规矩里要她只接来得及的单。
- 算账（“可以花钱但要看回报”）：模型的花费按用途“自己的项目：名字”记在用量账本里，每个项目每月有预算（默认 DEFAULT_BUDGET 美元），
  全部项目合计不超过 TOTAL_BUDGET；花到预算就停下来问他要不要加。花真钱（买东西、开会员、付推广费）她做不了，只能用 venture_ask 问他，
  说清花多少、预计多久回本。止损跟着路子走（阶段 1 第 4 项）：每条路子在 money/routes.yaml 里写 stop_days（快的两周，
  Adobe 这种审核慢的长一些），她自己开的项目按 GIVE_UP_DAYS。天数只算她真动手做的日子（work_days，写了 venture_log 的那天），
  等他注册/回复、暂停、电脑关着都不算——卡在他那儿不该算成路子不行。做到止损天数的 REVIEW_SHARE 还没收入，就得认真想换方向还是停；
  到止损天数还没收入自动停下并告诉他。他说“继续”，再给 EXTEND_SHARE 那么多天（至少 MIN_EXTEND_DAYS）。
- 只在这几种时候找他（他选的“只在赚到钱或需要我时”）：记下真实到账的收入；需要他做事（用他的身份注册/实名/收款、花真钱、拿不准能不能发的）；
  调研项目选好了方向（2026-12-01：她开调研时会说“找到方向告诉你”，以前调研完不吭声，这句话就落空了）；项目停了或换方向。
  通过“到点说”（reminders.py，by=VENTURE）开口：窗口关着也会弹通知；半夜不打扰，等到早上。
- 规矩写在 RULES 里，每次都给她看：合法、守平台规则、不刷单不刷好评不群发、不抄袭、不碰灰产；
  倒卖可以做但走担保平台、不碰买卖 U，先用模拟单验证（flips.py）；对顾客说实话；账号密码不记。
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Callable

from .memory import day_label

DEFAULT_BUDGET = 3.0       # 每个项目每月模型花费的预算（美元，和用量账本一致）
TOTAL_BUDGET = 10.0        # 全部项目合计每月不超过
MAX_ACTIVE = 3             # 同时在做的项目最多几个
SESSION_MINUTES = 20       # 一次最多做多久（本机模型慢，到点就停，下次接着做）
LONG_SESSION_MINUTES = 60  # 他离开很久了（睡觉、出门）：一次可以做久一点（本机模型慢，20 分钟做不了几步；花钱的模型照样有预算管着）
LONG_IDLE = 60 * 60        # 他多久没说话算“离开很久”
IDLE_BEFORE = 10 * 60      # 本机模型时：他多久没说话，她才去做自己的项目（不和他抢模型；云端模型不用等）
URGENT_HOURS = 24          # 交稿时间在这么久以内：先做它（最早截止的先做），一次做久一点
LAST_CALL_HOURS = 1.0      # 有交稿时间的项目：下次最晚在截止前这么久来（她写的 next_in_hours 再长也压到这儿）
URGENT_NEXT_HOURS = 0.1    # 快到截止了：两次之间最短隔多久（比平常的 MIN_NEXT_HOURS 短）
DEADLINE_KEEP_HOURS = 24   # 过了交稿时间这么久她还没清：程序清掉（不再按它排），记进日志
MIN_NEXT_HOURS = 0.25      # 两次之间最短隔多久
MAX_NEXT_HOURS = 7 * 24    # 最长隔多久
RETRY_HOURS = 0.5          # 这次没写日志（被打断、出错）：隔多久再来
GIVE_UP_DAYS = 30          # 她自己开的项目（不是开发者路子）的止损天数；开发者路子用 routes.yaml 的 stop_days
REVIEW_SHARE = 0.6         # 做到止损天数的这么多还没收入：必须认真想换方向还是停
EXTEND_SHARE = 0.5         # 止损停了、他说“继续”：再给原来止损天数的这么多
MIN_EXTEND_DAYS = 7
KEEP_WORK_DAYS = 400       # 记最近多少个动手的日子
PAST_SHOW = 5              # 每次给她看以前几个结束了的项目（结果和原因：从做过的事里学）
KEEP_LOG = 60              # 日志留最近几条
SHOW_LOG = 8               # 每次给她看最近几条
AUTO_SHOW = 240            # 程序自动记的“没做完就停了”每条最多给她看多少字（以前整段报错抄两遍，一条八百多字）


def error_gist(error: str, n: int = 100) -> str:
    """一段报错的要点：去掉“原始信息：……”，只留第一句（每次做项目都要带着最近的日志，长报错白占上下文）。"""
    t = str(error or "").split("原始信息")[0].strip().rstrip("：:（(，, ")
    first = t.split("。")[0].strip()
    return (first or t)[:n] or "出错了"


def squeeze_auto(log: list[dict]) -> list[dict]:
    """给她看的日志：程序自动记的“没做完”连着好几条的只留最后一条（注明连着几次），每条截短。她自己写的原样。"""
    out: list[dict] = []
    run = 0
    for x in log:
        if x.get("auto"):
            run = run + 1 if out and out[-1].get("auto") else 1
            text = re.sub(r"[。，]?\s*原始信息：.*?(?=）。做过|$)", "", str(x.get("summary") or ""), flags=re.S)   # 以前记的整段报错
            text = re.sub(r"说到：模型调用失败.*$", "", text, flags=re.S)
            y = dict(x, summary=text[:AUTO_SHOW] + ("…" if len(text) > AUTO_SHOW else ""))
            if run > 1:
                out[-1] = dict(y, summary=f"（连着 {run} 次没做完）" + y["summary"])
                continue
            out.append(y)
        else:
            run = 0
            out.append(x)
    return out
KEEP_REVIEWS = 5           # 每个项目留最近几次复盘（thinking.py）
KEEP_LESSONS = 12          # 所有项目共用的经验最多留几条（新的挤掉旧的）

HIS_MAX_MINUTES = 30       # 他做一件事最多算几分钟（点了“现在去做”忘了点“做好了”的，不算成几个小时）
USD_CNY = 7.2              # 赚钱面板算净赚时美元按这个折成人民币（约数，面板上写明了）
PURPOSE_PREFIX = "自己的项目："   # 用量账本里项目花费的用途前缀（也用来认出是项目在用浏览器）
BROWSER_YIELD = 10 * 60    # 他（聊天里的她）用过她的浏览器以后，这么久之内项目不碰浏览器、不开工

RUNNING, WAITING, PAUSED, STOPPED, DONE = "running", "waiting", "paused", "stopped", "done"
STATUS_TEXT = {RUNNING: "在做", WAITING: "等他回复", PAUSED: "暂停了", STOPPED: "停了", DONE: "做完了"}
ACTIVE = (RUNNING, WAITING)
RESEARCH = "research"

RULES = """- 只做合法、守平台规则的事：不刷单、不刷好评、不发垃圾广告、不群发私信、不冒充别人；不抄袭、不侵权（别人的图片、文字、字体、商标、课程）；
  不碰赌博、色情、传销、代考代写作业、帮人规避监管这类事。拿不准算不算的就当不能做。
- 倒卖、赚差价可以做（2026-12-02 他说更偏向这种成交快、不用长期维护的）：二手、游戏金币/道具/点卡、礼品卡、会员、
  各种虚拟物品，在一处买、到另一处卖都行，但要走有担保的交易平台，钱和货都经平台。这几种不做：
  买卖 U（USDT）等虚拟货币、帮人换币（境外交易所给国内的人服务本身违规；收到诈骗赃款会冻卡，按帮信罪、掩饰隐瞒犯罪所得判刑，
  这两年卖 U 被抓的人很多）；私下转账绕开平台担保、收来路不明的钱；用外挂、脚本刷金币道具；卖盗版、破解、盗来的账号和资源；
  倒卖实名的车票、演出票。
- 倒卖先验证再花钱：看到的价格用 flip_price 记（带网址）；要攒几天价格的用 flip_watch 让程序自己隔几小时去读（不用你每次去看、不花模型的钱）；
  价差用 flip_scan 让程序算（别心算），用 flip_paper 跑不花钱的模拟单；
  模拟单成绩够了（flip_paper list 会告诉你）再用 venture_ask 找他投真钱（成绩会自动附上），第一次按模拟单一样的量做。
- 对顾客说实话：东西是什么就写什么，不夸大、不编好评、不承诺做不到的事；交付前自己先检查一遍。
- 花真钱（买东西、开会员、付推广费、买素材）你自己付不了：用 venture_ask 问他，说清楚花多少、花在哪、凭什么觉得能赚回来
  （查到的同类成交量和价格）、预计赚多少、多久回本、赚不回来最多亏多少。他看的是回报，不是花得少。
- 要用他的身份的（注册账号、实名认证、绑定收款、签协议、寄东西）：用 venture_ask 请他做，说清楚要他做什么、大概几分钟。
  他已经给你的账号可以用（比如浏览器里已经登录好的），但账号、密码、验证码不要写进记忆、日志和文件。
- 有交稿时间的单（翻译、代做表格之类）：接之前先估计要做几次、每次能做多少（每次大约 20 分钟，快到截止时一次 60 分钟），
  算上要等他的时间，来不及就不接。接了就用 venture_log 的 deadline 记下交稿时间（程序会在截止前优先排它），交完写 deadline="none"。
- 收入只记真实到账的，附上证据（订单号、平台记录、截图文件名）。
- 看回报：先做最小、最快能卖的东西验证有没有人要，有人买了再加大投入；别一上来就花大力气做大东西。
- 对外发出去的东西（帖子、商品页、回复）要你自己读一遍觉得没问题才发；拿不准会不会出事（违规、得罪人、侵权）就先别发，问他。
- 方向你自己定：做哪条、换哪条、停哪条都按数据自己拍板，别让他选（2026-12-03 他说：“别问我啊我不知道，能赚钱就行”）。
  找他只为他本人才能做的事（注册、实名、收款、花真钱、拿不准合不合规），而且只能用 venture_ask——日志、总结里写的话他看不到。
- 项目的事记在项目日志里（venture_log），不要用 remember 记成关于他的记忆。"""


# 他给她的条件（她的本钱）：她想路子时按这个来，而不是按“零本钱、零账号、什么都不能找他”。
# 2026-12-02 他说的：以前调研的提示只写了“可以花钱但要看回报、用他的身份要请他”，还让她挑“最不用他插手”的方向，
# 她就只想得出模板、众包、代做表格，还说“出不了门也没本钱”。存在 data/ventures/terms.json，他说了新条件她用 venture_terms 改。
DEFAULT_TERMS = """- 他人在中国（网络上挂的韩国代理，不是人在韩国），面向国内的平台和买家。
- 账号和身份：你想做什么都可以，需要什么平台的账号他来提供；注册、实名、绑定收款、偶尔寄个东西他都愿意做，用 venture_ask 说清楚要他做什么就行。
  要他做一次的事（开个账号、绑个收款）不算缺点，别因为要找他就只挑零账号的路子。
- 钱：看回报，不看花多少——花 500 能赚回 800 他愿意，花 300 只赚回 100 他不愿意，不能只让他花钱。
  前期越少越好：先用最少的钱验证有人买、跑通一单，再慢慢滚雪球加投入。
- 不挑路子，能赚钱就行（2026-12-03 他说）。他以前偏向倒卖、捞快钱（12-02），但你核实过的公开市场价差（CS2 饰品、
  Buff→悠悠、点卡）扣掉手续费和锁定期都是亏的：同类的公开价差别再找，除非你有别人没有的货源。
- 他的电脑：可以拿来做要卖的东西（显卡、本机模型）；他允许运行命令的话，做项目时也能在项目文件夹里运行命令（写脚本、做小工具、批量处理）。"""


# 开发者找的路子（2026-12-02 他说：“你找一些赚钱路子给她，让她来操作就行，不一定非得她找”）：
# money/routes.yaml 里新的路子，启动后开成她的项目（seed_routes）；测试里 conftest 把它设成 None。
from .config import PROJECT_ROOT  # noqa: E402

ROUTES_FILE: Path | None = PROJECT_ROOT / "money" / "routes.yaml"
DEVELOPER = "开发者找的路子"


def load_routes(path: Path | None = None) -> list[dict]:
    """读 money/routes.yaml：[{id, title, goal, plan, budget, priority, stop_days}]；读不了、写错了的跳过。"""
    path = ROUTES_FILE if path is None else path
    if path is None:
        return []
    try:
        import yaml
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return []
    out = []
    for r in (data.get("routes") or []) if isinstance(data, dict) else []:
        if isinstance(r, dict) and str(r.get("id") or "").strip() and r.get("title") and r.get("goal"):
            out.append(r)
    return out


def _route_priority(r: dict) -> float:
    try:
        return float(r.get("priority"))
    except (TypeError, ValueError):
        return 50.0


def _route_id(v: dict) -> str:
    """开发者路子开成的项目 → 路子 id（origin 是“开发者找的路子（r1-…）”）；别的项目 → ""。"""
    origin = str(v.get("origin") or "")
    return origin[len(DEVELOPER) + 1:-1] if origin.startswith(DEVELOPER + "（") and origin.endswith("）") else ""


QUIET = (23, 8)            # 这段时间（本地时间，点钟）赚到钱/要他帮忙也先不说，等到 8:30


def quiet_until(now: float) -> float:
    """现在是不是半夜：是的话返回早上 8:30 的时间，否则 0。"""
    t = time.localtime(now)
    if QUIET[1] <= t.tm_hour < QUIET[0]:
        return 0.0
    day = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 8, 30, 0, 0, 0, -1))
    return day if day > now else day + 86400


def _ledger_cost(purpose: str) -> float:
    from .usage import get_ledger
    ledger = get_ledger()
    return ledger.purpose_cost(purpose) if ledger is not None else 0.0


_WHEN = re.compile(r"^\s*(?:(?:(\d{4})\s*[-/.年]\s*)?(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*[日号]?)?\s*[T\s]?\s*"
                   r"(\d{1,2})\s*[:：点时]\s*(\d{1,2})?\s*分?\s*$")


def parse_when(text: str, now: float) -> float | None:
    """她写的交稿时间（本机时区）→ 时间戳；看不懂返回 None。
    认：2026-12-03 18:00、12-03 18:00、12月3日 18点、18:00（只写钟点：今天的过了就算明天）。"""
    m = _WHEN.match(str(text or "").strip())
    if not m:
        return None
    year, month, day, hour, minute = m.groups()
    t = time.localtime(now)
    hour, minute = int(hour), int(minute or 0)
    if hour > 23 or minute > 59:
        return None
    try:
        if month is None:
            at = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, hour, minute, 0, 0, 0, -1))
            return at + 86400 if at <= now else at
        y = int(year) if year else t.tm_year
        at = time.mktime((y, int(month), int(day), hour, minute, 0, 0, 0, -1))
        if not year and at < now - 180 * 86400:          # 没写年份、早就过了：说的是明年
            at = time.mktime((y + 1, int(month), int(day), hour, minute, 0, 0, 0, -1))
        if not (1 <= int(month) <= 12 and 1 <= int(day) <= 31):
            return None
        return at
    except (OverflowError, ValueError):
        return None


def _day(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(t))


def work_days(v: dict) -> int:
    """她真动手做这个项目的日子有几天（写了 venture_log 的日子；程序自动记的不算）。
    老项目没有 work_days：从还留着的日志里补。"""
    days = set(v.get("work_days") or [])
    days.update(_day(x["t"]) for x in v.get("log") or [] if not x.get("auto"))
    return len(days)


def stop_days(v: dict) -> int:
    """这个项目做到第几个动手日还没收入就止损：路子自己的 stop_days（没有就 GIVE_UP_DAYS），加上他说“继续”给的天数。"""
    try:
        base = int(v.get("stop_days") or GIVE_UP_DAYS)
    except (TypeError, ValueError):
        base = GIVE_UP_DAYS
    return max(1, base) + int(v.get("stop_extra") or 0)


def review_days(v: dict) -> int:
    return max(1, round(stop_days(v) * REVIEW_SHARE))


def _route_stop_days(r: dict) -> int | None:
    try:
        d = int(r.get("stop_days"))
    except (TypeError, ValueError):
        return None
    return d if d > 0 else None


def _his_minutes(n: dict, now: float) -> float:
    """他做这件事花了几分钟（赚钱面板“他花了几分钟”）：点过“现在去做”的按真实用时（最多 HIS_MAX_MINUTES）；
    没点的（自己去做了、或者只是回一句话）按她估的分钟数，没估就算 1 分钟。"""
    opened = float(n.get("opened_at") or 0)
    if opened and now >= opened:
        return round(max(0.5, min((now - opened) / 60, HIS_MAX_MINUTES)), 1)
    try:
        return float(max(1, min(int(n.get("minutes") or 1), HIS_MAX_MINUTES)))
    except (TypeError, ValueError):
        return 1.0


def _to_cny(amount: float, currency: str) -> float:
    c = str(currency or "").strip().lower()
    return float(amount) * (USD_CNY if c in ("$", "usd", "美元", "us$", "dollar", "dollars") else 1.0)


def _month_start(now: float) -> float:
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, 1, 0, 0, 0, 0, 0, -1))


def _left(seconds: float) -> str:
    h = seconds / 3600
    return f"{int(seconds // 60)} 分钟" if h < 1 else (f"{h:.1f} 小时" if h < 48 else f"{h / 24:.1f} 天")


def urgent(v: dict, now: float) -> bool:
    """有交稿时间、快到了（URGENT_HOURS 以内；刚过一小时内也算，可能正在收尾）。"""
    dl = float(v.get("deadline") or 0)
    return bool(dl) and now - 3600 < dl <= now + URGENT_HOURS * 3600


def _cap_next(v: dict, at: float, now: float) -> float:
    """有交稿时间：下次最晚在截止前 LAST_CALL_HOURS 来（她写的再长也压到这儿）。"""
    dl = float(v.get("deadline") or 0)
    if dl and dl > now:
        at = min(at, max(now + URGENT_NEXT_HOURS * 3600, dl - LAST_CALL_HOURS * 3600))
    return at


def _clean(s, limit: int) -> str:
    return " ".join(str(s or "").split())[:limit]


class Ventures:
    def __init__(self, root: Path, clock: Callable[[], float] = time.time,
                 cost_of: Callable[[str], float] | None = None,
                 notify: Callable[[dict, str, str], None] | None = None):
        """cost_of(用途) → 这个月这个用途花了多少（美元）；notify(项目, 要说的事, 细节)：找他（server 接到“到点说”）。"""
        self.root = Path(root)
        self.clock = clock
        self.cost_of = cost_of or _ledger_cost
        self.notify = notify
        self._lock = threading.RLock()
        # 他刚回复了她问的事（点了“做好了”或者聊天里说了）：这个项目不等他歇 10 分钟，马上接着做（server 的 ventures_once 看这个）
        self.kicked = ""
        from .flips import Flips
        self.flips = Flips(self.root, clock)    # 倒卖账本：价格、价差、模拟单（flips.py）

    # ---------- 存取 ----------
    @property
    def path(self) -> Path:
        return self.root / "ventures.json"

    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def _edit(self, vid: str, fn: Callable[[dict], object]):
        with self._lock:
            items = self._load()
            for v in items:
                if v["id"] == str(vid).strip():
                    out = fn(v)
                    self._save(items)
                    return v, out
        return None, None

    def all(self) -> list[dict]:
        with self._lock:
            return self._load()

    def get(self, vid: str) -> dict | None:
        return next((v for v in self.all() if v["id"] == str(vid).strip()), None)

    def folder(self, vid: str) -> Path:
        p = self.root / str(vid) / "files"
        p.mkdir(parents=True, exist_ok=True)
        return p

    # ---------- 他给的条件 ----------
    @property
    def terms_path(self) -> Path:
        return self.root / "terms.json"

    def terms(self) -> str:
        """他给她的条件（账号、身份、钱、电脑）：他没改过就是 DEFAULT_TERMS。"""
        try:
            text = str(json.loads(self.terms_path.read_text(encoding="utf-8")).get("text") or "").strip()
        except (OSError, ValueError, AttributeError):
            text = ""
        return text or DEFAULT_TERMS

    def terms_key(self) -> str:
        """他给的条件或规矩变了，key 就变：之前开的项目下次会先想想方向还对不对（只提醒一次）。"""
        import hashlib
        return hashlib.sha1((self.terms() + RULES).encode("utf-8")).hexdigest()[:12]

    def set_terms(self, text: str) -> str:
        text = str(text or "").strip()[:2000]
        if not text:
            return "错误：把完整的新条件写在 text 里（没变的也照抄）"
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.terms_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"text": text, "t": round(self.clock(), 1)}, ensure_ascii=False, indent=1),
                           encoding="utf-8")
            tmp.replace(self.terms_path)
        return "记下了他给你的新条件。之后做项目、想路子都按这个来。"

    # ---------- 开始 ----------
    def create(self, title: str, goal: str, plan: str = "", budget: float | None = None, kind: str = "",
               origin: str = "", limit: bool = True) -> tuple[str, dict | None]:
        """limit=False：不管“同时最多几个”（seed_routes 排队的路子自己会暂停）。"""
        title, goal = _clean(title, 40), _clean(goal, 400)
        if not title or not goal:
            return "错误：title（名字）和 goal（要做成什么）都要写", None
        now = self.clock()
        with self._lock:
            items = self._load()
            active = [v for v in items if v["status"] in ACTIVE + (PAUSED,)]
            if limit and len([v for v in active if v["status"] in ACTIVE]) >= MAX_ACTIVE:
                return f"错误：已经同时在做 {MAX_ACTIVE} 个项目了，先停掉一个（venture_control / venture_finish）", None
            if any(v["title"] == title for v in active):
                return f"错误：已经有一个叫「{title}」的项目了", None
            try:
                budget = float(budget) if budget not in (None, "") else DEFAULT_BUDGET
            except (TypeError, ValueError):
                budget = DEFAULT_BUDGET
            budget = max(0.2, min(budget, TOTAL_BUDGET))
            vid = f"v{len(items) + 1}"
            v = {"id": vid, "title": title, "goal": goal, "plan": str(plan or "")[:3000], "kind": kind or "project",
                 "status": RUNNING, "created_at": round(now, 1), "next_at": round(now, 1), "budget": budget,
                 "purpose": f"{PURPOSE_PREFIX}{title}", "origin": str(origin or "")[:200],
                 "log": [], "ledger": [], "needs": [], "sessions": 0, "terms_seen": self.terms_key()}
            items.append(v)
            self._save(items)
        self.folder(vid)
        return (f"开始了项目 [{vid}]「{title}」，每月模型预算 ${budget:g}。你会在后台自己接着做。"
                + ("调研有结果（选好方向）时会告诉他；" if kind == RESEARCH else "")
                + "平时的进展不会主动告诉他，只有赚到钱、需要他帮忙时才找他——别跟他说“有进展就告诉你”。"), v

    def start_research(self, about: str = "") -> tuple[str, dict | None]:
        """他不知道做什么合适：先调研，比较几条路子，挑一个开工。"""
        existing = next((v for v in self.all() if v.get("kind") == RESEARCH and v["status"] in ACTIVE), None)
        if existing:
            return f"已经在调研了 [{existing['id']}]", existing
        goal = ("找一个适合你、真的能赚到钱的项目，然后开工。" + (f"他的想法：{_clean(about, 200)}" if about else ""))
        plan = ("1. 想清楚自己的条件：你能查资料、写东西、做 Word/Excel、整理资料，他装了浏览器自动化的话还能自己上网操作；"
                "他给你的条件（账号、身份、钱、电脑）在提示的“他给你的条件”里，按那个想，别当成零本钱、零账号。\n"
                "2. 查一查现在大家真的在买的、适合你做的东西（数字产品、模板、资料整理、内容号、接单、要他开个店或账号才能做的……），"
                "倒卖、赚差价只在你有别人没有的货源时才查（公开市场的价差以前核实过都是亏的，见“以前的项目”）："
                "查就看手续费和锁定期，价格用 flip_price 记下，让 flip_scan 算净价差，别估。"
                "每个方向估一下：要做什么、多久能卖出第一单、要花多少、一个月大概能赚多少、要他做什么、风险（平台规则、版权、竞争）。"
                "估的数要有根据（查到的同类商品销量、价格、接单价），写出处。\n"
                "3. 写成 方案.md（3–5 个方向，最后写你选哪个、为什么），选投入少、最快能验证有人买、赚得回来、风险小的那个；"
                "要他做一次的事（开账号、实名、收款）不算扣分。\n"
                "4. 用 start_venture 开这个项目（写清楚目标和做法），然后 venture_finish(decision=done) 结束调研。"
                "需要他做的事（比如注册账号）在新项目里用 venture_ask 提。")
        return self.create("找赚钱的路子", goal, plan, budget=1.0, kind=RESEARCH, origin="他说想让你自己赚钱")

    # ---------- 开发者给的路子 ----------
    @property
    def seeded_path(self) -> Path:
        return self.root / "seeded.json"

    def seed_routes(self, routes: list[dict] | None = None) -> list[str]:
        """把开发者找的新路子开成项目（每条按 id 只开一次）。开之前，她手上没收入的旧项目先去排队——
        方案是集中做这几条（PLAN_2026-12.md），名额有空它们自己接着做；有收入的照常做。名额不够的先排队（暂停着，空出名额自动开始）。
        priority 小的先做：新来的路子更要紧时，正在做、还没收入、更不要紧的开发者路子让出名额去排队。
        返回这次开了的项目编号。"""
        routes = load_routes() if routes is None else routes
        routes = sorted(routes, key=_route_priority)
        rank = {str(r["id"]).strip(): _route_priority(r) for r in routes}
        stops = {str(r["id"]).strip(): _route_stop_days(r) for r in routes}
        plans = {str(r["id"]).strip(): (_clean(r["goal"], 400), str(r.get("plan") or "")[:3000]) for r in routes}
        with self._lock:
            try:
                seen = set(json.loads(self.seeded_path.read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError):
                seen = set()
            new = [r for r in routes if str(r["id"]).strip() not in seen]
            started: list[str] = []
            for v in self.all():                    # 开发者改了先后、止损天数：已经开了的项目也跟着改
                p = rank.get(_route_id(v))
                if p is not None and v.get("priority") != p:
                    self._edit(v["id"], lambda x, p=p: x.update(priority=p))
                d = stops.get(_route_id(v))
                if d is not None and v.get("stop_days") != d:
                    self._edit(v["id"], lambda x, d=d: x.update(stop_days=d))
                # 开发者改了做法（比如云端看到她卡在哪一步，把正确的路径写进去）：还在做的也跟着改（12-03 Apify 收款找错页面）
                gp = plans.get(_route_id(v))
                if gp and v["status"] not in (STOPPED, DONE) and (v.get("goal"), v.get("plan")) != gp:
                    self._edit(v["id"], lambda x, gp=gp: x.update(goal=gp[0], plan=gp[1]))
            # 以前（12-03 之前）开新路子时，她没收入的项目一律暂停、要他开口才接着做：在等审核的（千图网）也就此停了。
            # 现在改成排队，有名额就自己接着做；以前那样停下的也改成排队。
            old_why = "开发者给了新的赚钱路子，先集中做那几条；这个还没收入，先暂停（他说“继续那个项目”就接着做）"
            why = "排队：开发者给了新的赚钱路子，先让它们做；空出名额会自己接着做"
            for v in self.all():
                if v["status"] == PAUSED and v.get("paused_why") == old_why:
                    self._edit(v["id"], lambda x: x.update(queued=True, paused_why=why))
            if new:
                for v in self.all():
                    if v["status"] in ACTIVE and v.get("origin", "").split("（")[0] != DEVELOPER \
                            and not self.totals(v)["income"]:
                        self._edit(v["id"], lambda x: x.update(status=PAUSED, paused_why=why, queued=True))
            for r in new:
                rid = str(r["id"]).strip()
                title = _clean(r["title"], 40)
                if any(v["title"] == title and v["status"] in ACTIVE + (PAUSED,) for v in self.all()):
                    seen.add(rid)
                    continue
                full = len([v for v in self.all() if v["status"] in ACTIVE]) >= MAX_ACTIVE
                if full:
                    full = not self._make_room(_route_priority(r))      # 占着名额的都更要紧或有收入：排队
                _msg, v = self.create(title, str(r["goal"]), str(r.get("plan") or ""), budget=r.get("budget"),
                                      origin=f"{DEVELOPER}（{rid}）", limit=False)
                if v is None:
                    continue
                self._edit(v["id"], lambda x, p=rank[rid], d=stops[rid]: x.update(priority=p, **({"stop_days": d} if d else {})))
                if full:
                    self._edit(v["id"], lambda x: x.update(status=PAUSED, paused_why="排队：等手上的项目空出名额",
                                                           queued=True))
                else:
                    started.append(v["id"])
                seen.add(rid)
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.seeded_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(sorted(seen), ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.seeded_path)
            self._start_queued()
            started += self._rebalance()
        return started

    def _rebalance(self) -> list[str]:
        """开发者改了先后：排队的路子比正在做、还没收入的开发者路子更要紧，就换过来（只在开路子时看一次）。"""
        swapped: list[str] = []
        while True:
            queued = [v for v in self.all() if v.get("queued") and v["status"] == PAUSED]
            if not queued:
                return swapped
            best = min(queued, key=self._priority)
            if not self._make_room(self._priority(best)):
                return swapped
            now = self.clock()
            self._edit(best["id"], lambda x: (x.update(status=RUNNING, next_at=round(now, 1)), x.pop("paused_why", None),
                                              x.pop("queued", None)))
            swapped.append(best["id"])

    @staticmethod
    def _priority(v: dict) -> float:
        """开发者路子的先后（money/routes.yaml 的 priority，小的先做）；别的项目排最后。"""
        try:
            return float(v.get("priority"))
        except (TypeError, ValueError):
            return 99.0

    def _make_room(self, priority: float) -> bool:
        """名额满了、新路子更要紧：最不要紧的、还没收入的开发者路子回去排队，让出名额。让出了返回 True。"""
        mine = [v for v in self.all() if v["status"] in ACTIVE and v.get("origin", "").startswith(DEVELOPER)
                and not self.totals(v)["income"] and self._priority(v) > priority]
        if not mine:
            return False
        v = max(mine, key=self._priority)
        self._edit(v["id"], lambda x: x.update(status=PAUSED, queued=True,
                                               paused_why="排队：开发者把更要紧的路子排到前面了，空出名额会自己接着做"))
        return True

    def _start_queued(self) -> None:
        """排队的路子：有名额了就开始（priority 小的先）。"""
        for v in sorted(self.all(), key=self._priority):
            if not v.get("queued") or v["status"] != PAUSED:
                continue
            if len([x for x in self.all() if x["status"] in ACTIVE]) >= MAX_ACTIVE:
                return
            now = self.clock()
            self._edit(v["id"], lambda x: (x.update(status=RUNNING, next_at=round(now, 1)), x.pop("paused_why", None),
                                           x.pop("queued", None)))

    # ---------- 账 ----------
    def month_cost(self, v: dict) -> float:
        try:
            return float(self.cost_of(v["purpose"]) or 0.0)
        except Exception:  # noqa: BLE001
            return 0.0

    def totals(self, v: dict) -> dict:
        income = sum(float(x["amount"]) for x in v.get("ledger", []) if x["kind"] == "income")
        expense = sum(float(x["amount"]) for x in v.get("ledger", []) if x["kind"] == "expense")
        return {"income": round(income, 2), "expense": round(expense, 2), "model": round(self.month_cost(v), 4)}

    def all_cost(self) -> float:
        return sum(self.month_cost(v) for v in self.all() if v["status"] in ACTIVE + (PAUSED,))

    # ---------- 轮到谁 ----------
    def due(self, prefer: str = "") -> dict | None:
        """到时间、没超预算的项目（快到交稿时间的先，其余最早到点的那个）。顺便执行“看回报”：太久没收入的自动停下。
        prefer：他刚回复了这个项目问的事，先做它（不管排在第几）。"""
        now = self.clock()
        self._give_up_stale(now)
        self._start_queued()             # 排队的开发者路子：有名额了就开始
        total = self.all_cost()
        self._drop_old_deadlines(now)
        # 他刚回复的先做；然后是快到交稿时间的（最早截止的先做）；再按到点先后
        items = sorted(self.all(), key=lambda x: (x["id"] != prefer, not urgent(x, now),
                                                   float(x.get("deadline") or 0) if urgent(x, now) else 0, x.get("next_at", 0)))
        for v in items:
            if v["status"] != RUNNING or (v["id"] != prefer and float(v.get("next_at") or 0) > now + 1):  # 时间存到 0.1 秒
                continue
            if total >= TOTAL_BUDGET:
                return None
            if self.month_cost(v) >= float(v.get("budget") or DEFAULT_BUDGET):
                self._over_budget(v)
                continue
            return v
        return None

    def urgent(self, v: dict) -> bool:
        return urgent(self.get(v["id"]) or v, self.clock())

    def _drop_old_deadlines(self, now: float) -> None:
        """过了交稿时间 DEADLINE_KEEP_HOURS 她还没清（交了忘了写，或者没交上）：清掉，不再按它排，记一笔。"""
        for v in self.all():
            dl = float(v.get("deadline") or 0)
            if dl and now > dl + DEADLINE_KEEP_HOURS * 3600:
                def do(x, dl=dl):
                    x.pop("deadline", None)
                    what = x.pop("deadline_what", "")
                    x["log"] = ((x.get("log") or []) + [{"t": round(now, 1), "auto": True, "next": "",
                                "summary": f"交稿时间 {day_label(dl, with_time=True)}（{what or '没写交什么'}）过去一天了还没清，程序清掉了。"
                                           "交了没有、买家怎么说，下次看一眼平台记一笔。", "files": ""}])[-KEEP_LOG:]
                self._edit(v["id"], do)

    def _over_budget(self, v: dict) -> None:
        self._edit(v["id"], lambda x: x.update(status=PAUSED, paused_why="这个月的预算花完了"))
        t = self.totals(v)
        self._tell(v, f"项目「{v['title']}」这个月的模型预算 ${v['budget']:g} 花完了，先停下来了，问他要不要加预算",
                   f"到现在收入 {t['income']:g} 元、花出去 {t['expense']:g} 元；可以说“给项目加预算”或者“先停着”。")

    def _give_up_stale(self, now: float) -> None:
        for v in self.all():
            if v["status"] not in ACTIVE or v.get("kind") == RESEARCH:
                continue
            days, limit = work_days(v), stop_days(v)
            if days >= limit and not self.totals(v)["income"]:
                cost = self.month_cost(v)
                self._edit(v["id"], lambda x: x.update(status=STOPPED, ended_at=round(now, 1), stopped_for="no_income",
                                                       end_why=f"动手做了 {days} 天（止损线 {limit} 天）一直没有收入"))
                self._tell(v, f"项目「{v['title']}」动手做了 {days} 天一直没赚到钱，到了止损线，先停了",
                           f"这个月这条花了模型费 ${cost:.2f}。做过的东西都还在项目文件夹里；"
                           f"想再给它一段时间可以跟她说“继续做那个项目”（再给 {self._extend(v)} 天）。")

    @staticmethod
    def _extend(v: dict) -> int:
        base = stop_days(v) - int(v.get("stop_extra") or 0)
        return max(MIN_EXTEND_DAYS, round(base * EXTEND_SHARE))

    # ---------- 她做事时用的 ----------
    def log(self, vid: str, summary: str, next_step: str = "", next_in_hours=None, files: str = "",
            auto: bool = False, deadline: str = "", deadline_what: str = "") -> str:
        """deadline：交稿时间（parse_when 认的写法）；"none" 清掉（交完了）；空 = 不改。"""
        summary = str(summary or "").strip()[:1500]
        if not summary:
            return "错误：summary 要写这次做了什么"
        now = self.clock()
        try:
            hours = float(next_in_hours) if next_in_hours not in (None, "") else 4.0
        except (TypeError, ValueError):
            hours = 4.0
        hours = max(MIN_NEXT_HOURS, min(hours, MAX_NEXT_HOURS))
        dl_raw = str(deadline or "").strip()
        clear = dl_raw.lower() in ("none", "null", "no", "无", "没有", "清掉", "交了", "交完了")
        dl = None if clear or not dl_raw else parse_when(dl_raw, now)
        note = ""
        if dl_raw and not clear and dl is None:
            note = f"（交稿时间“{dl_raw}”没看懂，没记：用 2026-12-03 18:00 这样的写法再记一次）"
        elif dl is not None and dl <= now:
            note, dl = f"（交稿时间 {day_label(dl, with_time=True)} 已经过了，没记：没交上就照实跟买家说）", None

        def do(v):
            if clear:
                v.pop("deadline", None)
                v.pop("deadline_what", None)
            elif dl is not None:
                v["deadline"] = round(dl, 1)
                v["deadline_what"] = _clean(deadline_what, 120) or v.get("deadline_what", "")
            v["log"] = (v.get("log") or []) + [{"t": round(now, 1), "summary": summary, "next": str(next_step or "")[:500],
                                               "files": str(files or "")[:300], **({"auto": True} if auto else {})}]
            v["log"] = v["log"][-KEEP_LOG:]
            if not auto:
                v["work_days"] = sorted(set(v.get("work_days") or []) | {_day(now)})[-KEEP_WORK_DAYS:]
            v["next_at"] = round(_cap_next(v, now + hours * 3600, now), 1)
            v["logged"] = True
        v, _ = self._edit(vid, do)
        if v is None:
            return f"错误：没有项目 {vid}"
        out = f"记下了。下次 {day_label(v['next_at'], with_time=True)} 前后接着做：{next_step or '（没写下一步）'}"
        if v.get("deadline"):
            out += f"。交稿时间 {day_label(v['deadline'], with_time=True)}（还剩 {_left(v['deadline'] - now)}），截止前会优先排这个项目"
        elif clear:
            out += "。交稿时间清掉了"
        return out + note

    def preflight(self, vid: str, items) -> str:
        """开工前预检（preflight.py）：六条都查了才收；有一条过不去就把项目停下、告诉他。"""
        from . import preflight as pf
        got, err = pf.check(items)
        if err:
            return err
        now = self.clock()
        v, _ = self._edit(vid, lambda x: pf.record(x, got, now))
        if v is None:
            return f"错误：没有项目 {vid}"
        if pf.state(v) == "failed":
            reason = pf.stop_reason(v)
            self.finish(vid, "stop", reason)
            return (f"记下了。{reason}。项目停了，已经告诉他（他看了觉得你查错了会让你接着做）。"
                    "这次用 venture_log 写一句查到了什么就结束。")
        him = [pf.NAMES[k] for k in pf.KEYS if got[k]["result"] == pf.HIM]
        return ("记下了，预检过了。" + (f"要他做一次的（{'、'.join(him)}）现在可以用 venture_ask 找他了。" if him else "")
                + "接着按做法做。")

    def money(self, vid: str, kind: str, amount, what: str, evidence: str = "", currency: str = "元") -> str:
        kind = str(kind or "").strip().lower()
        if kind not in ("income", "expense"):
            return "错误：kind 只能是 income（真实到账的收入）或 expense（真实花出去的钱）"
        try:
            amount = round(float(amount), 2)
        except (TypeError, ValueError):
            return "错误：amount 要写数字"
        if amount <= 0:
            return "错误：amount 要大于 0"
        what, evidence = _clean(what, 200), _clean(evidence, 300)
        if not what or (kind == "income" and not evidence):
            return "错误：要写清楚是什么钱；收入必须附证据（订单号、平台记录、截图文件名）"
        now = self.clock()
        v, _ = self._edit(vid, lambda x: x.setdefault("ledger", []).append(
            {"t": round(now, 1), "kind": kind, "amount": amount, "currency": _clean(currency, 8) or "元",
             "what": what, "evidence": evidence}))
        if v is None:
            return f"错误：没有项目 {vid}"
        if kind == "income":
            t = self.totals(v)
            self._tell(v, f"项目「{v['title']}」赚到钱了：{what}，{amount:g}{currency or '元'}",
                       f"证据：{evidence}；这个项目到现在一共收入 {t['income']:g}、花出去 {t['expense']:g}。")
        return f"记下了{'收入' if kind == 'income' else '支出'} {amount:g}{currency or '元'}：{what}"

    def ask(self, vid: str, what: str, why: str = "", minutes=None, blocking: bool = False, url: str = "") -> str:
        what, why, url = _clean(what, 300), _clean(why, 300), str(url or "").strip()[:500]
        if not what:
            return "错误：what 要写清楚要他做什么 / 回答什么"
        from . import preflight as pf
        if pf.state(self.get(vid) or {}) == "todo":
            # 没查清楚就让他去注册、花钱，最后发现路子不通，白折腾他一趟
            return ("错误：这个项目还没做开工前预检。先去官方页面查清楚那六条、用 venture_preflight 记下"
                    "（要他做的写 him），过了再找他。")
        if url and not url.startswith(("http://", "https://")):
            return "错误：url 写他要去的那一页的完整网址（https:// 开头），没有就不写"
        record = self.flips.for_him(vid)      # 倒卖项目：他看到的是模拟单的真实成绩，不只是她的估计
        if record:
            why = f"{why} {record}".strip()
        now = self.clock()
        holder: dict = {}

        def do(v):
            open_ = [n for n in v.get("needs", []) if not n.get("answer")]
            if any(n["what"] == what for n in open_):
                holder["dup"] = True
                return
            n = {"id": f"n{len(v.get('needs', [])) + 1}", "t": round(now, 1), "what": what, "why": why,
                 "minutes": minutes, "blocking": bool(blocking)}
            if url:
                n["url"] = url
            v.setdefault("needs", []).append(n)
            if blocking:
                v["status"] = WAITING
            holder["need"] = n
        v, _ = self._edit(vid, do)
        if v is None:
            return f"错误：没有项目 {vid}"
        if holder.get("dup"):
            return "这件事已经问过他了，还在等他回复。先做别的能做的。"
        mins = f"，大概要他 {minutes} 分钟" if minutes else ""
        how = ("（窗口右上角“要你做的事”里点“现在去做”，会在她用的浏览器里打开那一页，登录会留在她的浏览器里；"
               "做完点“做好了”她马上接着做）") if url else "（窗口右上角“要你做的事”里可以直接回复她）"
        self._tell(v, f"项目「{v['title']}」需要他帮忙：{what}{mins}", f"{why}{how}")
        return ("问了，他回复以前" + ("这个项目先停着" if blocking else "先做别的能做的") + "。他回复了你会马上接着做这个项目。")

    def open_needs(self) -> list[dict]:
        """还在等他的事（窗口里“要你做的事”）：最早问的在前。停了、暂停（排队）的项目问的先不列，轮到它再说。"""
        out = []
        for v in self.all():
            if v["status"] not in ACTIVE:
                continue
            for n in v.get("needs", []):
                if not n.get("answer"):
                    out.append({"venture": v["id"], "title": v["title"], "status": v["status"]}
                               | {k: n.get(k) for k in ("id", "t", "what", "why", "minutes", "blocking", "url")})
        return sorted(out, key=lambda x: x["t"])

    def need_opened(self, vid: str, nid: str) -> None:
        """他点了“现在去做”：记下开始的时间（做好了的时候算他真花了几分钟）。点了好几次按第一次算。"""
        now = self.clock()

        def do(x):
            n = next((n for n in x.get("needs", []) if n["id"] == nid), None)
            if n is not None and not n.get("answer") and not n.get("opened_at"):
                n["opened_at"] = round(now, 1)
        self._edit(vid, do)

    # ---------- 赚钱面板（阶段 1 第 3 项：钱的账一眼能看到）----------
    def board(self) -> dict:
        """每条路子一行：做到哪了、在等他什么、收入（附证据）、这个月的模型费、他花了几分钟；外加这个月的合计。
        这就是 PLAN 里衡量的办法（真实收入、模型花费、他的时间），不另外出题。"""
        now = self.clock()
        month = _month_start(now)
        rows, sums = [], {"income": 0.0, "expense": 0.0, "model": 0.0, "his": 0.0}
        order = {RUNNING: 0, WAITING: 0, PAUSED: 1, DONE: 2, STOPPED: 2}
        for v in self.all():
            ended = float(v.get("ended_at") or 0)
            if v["status"] in (STOPPED, DONE) and ended < month:
                continue                                    # 上个月以前就结束的不列（账也不算这个月的）
            ledger = v.get("ledger") or []
            incomes = [x for x in ledger if x["kind"] == "income"]
            m_income = sum(_to_cny(x["amount"], x.get("currency")) for x in incomes if x["t"] >= month)
            m_expense = sum(_to_cny(x["amount"], x.get("currency")) for x in ledger if x["kind"] == "expense" and x["t"] >= month)
            model = self.month_cost(v)
            needs = v.get("needs") or []
            his_all = sum(float(n.get("his_minutes") or 0) for n in needs)
            his_month = sum(float(n.get("his_minutes") or 0) for n in needs if float(n.get("answered_at") or 0) >= month)
            logs = v.get("log") or []
            real = [x for x in logs if not x.get("auto")]
            last = (real or logs or [None])[-1]
            sums["income"] += m_income
            sums["expense"] += m_expense
            sums["model"] += model
            sums["his"] += his_month
            rows.append({
                "id": v["id"], "title": v["title"], "route": _route_id(v), "kind": v.get("kind") or "project",
                "status": v["status"], "status_text": STATUS_TEXT.get(v["status"], v["status"]),
                "why": v.get("paused_why") or v.get("end_why") or "",
                "day": int((now - float(v["created_at"])) // 86400) + 1,
                "doing": {"t": last["t"], "summary": last["summary"][:200], "next": last.get("next", "")[:160]} if last else None,
                "next_at": v.get("next_at") if v["status"] == RUNNING else None,
                "waiting": [{"id": n["id"], "what": n["what"], "url": bool(n.get("url"))} for n in needs if not n.get("answer")],
                "deadline": v.get("deadline"), "deadline_what": v.get("deadline_what", ""),
                "income_total": round(sum(_to_cny(x["amount"], x.get("currency")) for x in incomes), 2),
                "income_month": round(m_income, 2), "expense_month": round(m_expense, 2),
                "incomes": [{k: x.get(k) for k in ("t", "amount", "currency", "what", "evidence")} for x in incomes[-3:]],
                "model_month": round(model, 4), "budget": float(v.get("budget") or DEFAULT_BUDGET),
                "his_minutes_month": round(his_month, 1), "his_minutes_total": round(his_all, 1),
                "priority": v.get("priority"),
                "work_days": work_days(v), "stop_days": stop_days(v) if v.get("kind") != RESEARCH else None,
            })
        rows.sort(key=lambda r: (order.get(r["status"], 3), self._priority(r), r["id"]))
        model_cny = sums["model"] * USD_CNY
        return {"month": time.strftime("%Y-%m", time.localtime(now)), "rows": rows, "usd_cny": USD_CNY,
                "totals": {"income": round(sums["income"], 2), "expense": round(sums["expense"], 2),
                           "model_usd": round(sums["model"], 4), "model_cny": round(model_cny, 2),
                           "net": round(sums["income"] - sums["expense"] - model_cny, 2),
                           "his_minutes": round(sums["his"], 1), "budget_usd": TOTAL_BUDGET}}

    def answer_need(self, vid: str, nid: str, text: str = "") -> str:
        """他回复了其中一件（窗口里点“做好了”/写了回复）：记下，项目马上接着做。"""
        text = str(text or "").strip()[:1000] or "做好了"
        now = self.clock()
        holder: dict = {}

        def do(x):
            n = next((n for n in x.get("needs", []) if n["id"] == nid), None)
            if n is None or n.get("answer"):
                return
            n["answer"], n["answered_at"] = text, round(now, 1)
            n["his_minutes"] = _his_minutes(n, now)
            holder["need"] = n
            if x["status"] == WAITING and not any(m.get("blocking") and not m.get("answer") for m in x.get("needs", [])):
                x["status"] = RUNNING
            if x["status"] == RUNNING:
                x["next_at"] = round(now, 1)
        v, _ = self._edit(vid, do)
        if v is None:
            return f"错误：没有项目 {vid}"
        if not holder:
            return "错误：这件事已经回复过了（或者没有这件事）"
        if v["status"] == RUNNING:
            self.kicked = vid
            return f"记下了，「{v['title']}」马上接着做。"
        return f"记下了。「{v['title']}」现在{STATUS_TEXT.get(v['status'], v['status'])}，排到了会接着做。"

    def finish(self, vid: str, decision: str, reason: str) -> str:
        decision = str(decision or "").strip().lower()
        if decision not in ("done", "stop", "pivot"):
            return "错误：decision 只能是 done（做完了）、stop（不做了）、pivot（换方向：先用 start_venture 开新项目再结束这个）"
        reason = _clean(reason, 400)
        if not reason:
            return "错误：reason 要写为什么"
        now = self.clock()
        status = DONE if decision == "done" else STOPPED
        v, _ = self._edit(vid, lambda x: x.update(status=status, ended_at=round(now, 1), end_why=reason, decision=decision))
        if v is None:
            return f"错误：没有项目 {vid}"
        if v.get("kind") == RESEARCH:
            # 调研有结果了：告诉他选了什么（开调研时她多半跟他说过“找到方向拿回来给你”——不说就成了空话）。
            # 不用他拍板，但他可以说换一个
            new = [x["title"] for x in self.all() if x.get("origin") == f"从项目 {vid} 来的" and x["status"] in ACTIVE]
            picked = f"，选了「{'」「'.join(new)}」，已经开始做了" if new else ""
            self._tell(v, f"赚钱的路子调研完了{picked}"[:200],
                       f"{reason}（比较过的方向写在调研项目文件夹的 方案.md 里；他想换一个可以直接说）")
        elif decision != "done":
            self._tell(v, f"项目「{v['title']}」{'换方向了' if decision == 'pivot' else '不做了'}：{reason}", "")
        return f"项目「{v['title']}」{STATUS_TEXT[status]}。"

    # ---------- 他说的 ----------
    def control(self, vid: str, action: str, text: str = "", budget=None) -> str:
        action = str(action or "").strip().lower()
        now = self.clock()
        v = self.get(vid)
        if v is None:
            return f"错误：没有项目 {vid}，用 list_ventures 看编号"
        if action == "pause":
            self._edit(vid, lambda x: x.update(status=PAUSED, paused_why=_clean(text, 200) or "他说先停一停"))
            return f"「{v['title']}」暂停了。"
        if action == "resume":
            def do(x):
                if work_days(x) >= stop_days(x) and not self.totals(x)["income"]:
                    # 到了止损线他还说继续：再给一段（不然下一轮又自动停）
                    x["stop_extra"] = work_days(x) - (stop_days(x) - int(x.get("stop_extra") or 0)) + self._extend(x)
                x.update(status=RUNNING, next_at=round(now, 1))
                x.pop("paused_why", None)
                x.pop("stopped_for", None)
                if budget not in (None, ""):
                    try:
                        x["budget"] = max(0.2, min(float(budget), TOTAL_BUDGET))
                    except (TypeError, ValueError):
                        pass
            self._edit(vid, do)
            return f"「{v['title']}」接着做了。"
        if action == "stop":
            self._edit(vid, lambda x: x.update(status=STOPPED, ended_at=round(now, 1), end_why=_clean(text, 200) or "他说不做了"))
            return f"「{v['title']}」停了。"
        if action == "answer":
            text = str(text or "").strip()[:1000]
            if not text:
                return "错误：text 写他的回复"

            def do(x):
                for n in x.get("needs", []):
                    if not n.get("answer"):
                        n["answer"], n["answered_at"] = text, round(now, 1)
                        n["his_minutes"] = _his_minutes(n, now)
                if x["status"] == WAITING:
                    x["status"] = RUNNING
                x["next_at"] = round(now, 1)
            v, _ = self._edit(vid, do)
            if v is not None and v["status"] == RUNNING:
                self.kicked = vid           # 不等他歇 10 分钟：这次聊完就接着做
            return f"记下了他的回复，「{v['title']}」会接着做。"
        if action == "budget":
            try:
                b = max(0.2, min(float(budget), TOTAL_BUDGET))
            except (TypeError, ValueError):
                return "错误：budget 写每月多少美元"
            self._edit(vid, lambda x: x.update(budget=b))
            return f"「{v['title']}」每月预算改成 ${b:g}。"
        return "错误：action 只能是 pause、resume、stop、answer、budget"

    # ---------- 复盘和经验（thinking.py：更强的模型做完复盘） ----------
    @property
    def lessons_path(self) -> Path:
        return self.root / "lessons.json"

    def lessons(self) -> list[dict]:
        try:
            data = json.loads(self.lessons_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def add_review(self, vid: str, r: dict) -> None:
        """记下一次复盘；里面的经验放进所有项目共用的经验里（一样的不重复记）。"""
        if not r or not r.get("text"):
            return
        now = self.clock()
        self._edit(vid, lambda v: v.update(reviews=(v.get("reviews") or [])[-(KEEP_REVIEWS - 1):] + [
            {"t": round(now, 1), "text": r["text"], "direction": r.get("direction", "")}]))
        lesson = _clean(r.get("lesson"), 200)
        if not lesson:
            return
        with self._lock:
            items = self.lessons()
            norm = lambda x: re.sub(r"[\s，。、,.；;：:！!“”\"']", "", x)  # noqa: E731
            if any(norm(x.get("text", "")) == norm(lesson) for x in items):
                return
            items = (items + [{"t": round(now, 1), "text": lesson, "from": vid}])[-KEEP_LESSONS:]
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.lessons_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.lessons_path)

    # ---------- 给她看的 ----------
    def brief(self, v: dict) -> str:
        now = self.clock()
        days = int((now - float(v["created_at"])) // 86400) + 1
        t = self.totals(v)
        lines = ["（这条不是他发的，是远黛程序给你的提示，他看不到。）",
                 "这是你做自己项目的时间（他要是在找你聊天，那边另有你在陪他，这里专心做项目）。"
                 "你在给自己（也是给他）赚钱，像个靠谱的人那样认真做。",
                 f"现在是 {day_label(now, with_time=True)}。", "",
                 f"## 项目 [{v['id']}]「{v['title']}」（第 {days} 天）", f"目标：{v['goal']}"]
        if v.get("plan"):
            lines += ["你定的做法：", v["plan"]]
        dl = float(v.get("deadline") or 0)
        if dl:
            what = v.get("deadline_what") or "（没写交什么）"
            if dl > now:
                lines += ["", f"## 交稿时间：{day_label(dl, with_time=True)} 前（还剩 {_left(dl - now)}）：{what}",
                          "先做这个，按剩下的时间排：来不及就先交能交的部分、跟买家说实话，别拖到过了才说。"
                          "交完了用 venture_log 写 deadline=\"none\" 清掉。"]
            else:
                lines += ["", f"## 交稿时间 {day_label(dl, with_time=True)} 已经过了 {_left(now - dl)}：{what}",
                          "交了就用 venture_log 写 deadline=\"none\" 清掉；没交上就马上交能交的、照实跟买家说。"]
        from .preflight import brief_text
        check = brief_text(v)
        if check:                       # 开工前预检（preflight.py）：没做的放在最前面，这次先做
            lines += ["", check]
        lines += ["", "## 账",
                  f"这个月模型花费 ${t['model']:.2f}（预算 ${float(v['budget']):g}，所有项目合计不超过 ${TOTAL_BUDGET:g}）；"
                  f"收入 {t['income']:g} 元，真钱支出 {t['expense']:g} 元。"]
        if v.get("kind") != RESEARCH and not t["income"]:
            worked, limit = work_days(v), stop_days(v)
            lines.append(f"止损：这条动手做了 {worked} 天（只算你写了日志的日子，等他的日子不算），"
                         f"做到第 {limit} 天还没收入会自动停下。")
            if worked >= review_days(v):
                lines.append("快到止损线了还没有收入：这次先认真想清楚，是这个方向不行（换方向用 start_venture 开新的，"
                             "再 venture_finish(pivot)）、该停（venture_finish(stop)），还是离第一笔钱只差一步（写进日志，说清差哪一步）。")
        log = squeeze_auto((v.get("log") or [])[-SHOW_LOG:])
        lines += ["", "## 最近做了什么（最新的在最后）"]
        lines += [f"- {day_label(x['t'], with_time=True)}：{x['summary']}" + (f"（产出：{x['files']}）" if x.get("files") else "")
                  + (f"\n  下一步：{x['next']}" if x.get("next") else "") for x in log] or ["（还没开始，这是第一次）"]
        reviews = v.get("reviews") or []
        if reviews:
            last = reviews[-1]
            lines += ["", f"## 上次复盘（{day_label(last['t'], with_time=True)}，更强的模型对照实际做的事看的）", last["text"]]
        lessons = self.lessons()[-8:]
        if lessons:
            lines += ["", "## 以前做项目攒下的经验（每个项目都适用）"] + [f"- {x['text']}" for x in lessons]
        needs = v.get("needs") or []
        open_ = [n for n in needs if not n.get("answer")]
        answered = [n for n in needs if n.get("answer")][-3:]
        if open_ or answered:
            lines += ["", "## 问过他的"]
            lines += [f"- [{n['id']}] {n['what']}（{day_label(n['t'], with_time=True)} 问的，还没回复）" for n in open_]
            lines += [f"- [{n['id']}] {n['what']} → 他回复：{n['answer']}" for n in answered]
            last = float(((v.get("log") or [{}])[-1]).get("t") or 0)
            fresh = [n for n in answered if n.get("url") and float(n.get("answered_at") or 0) > last]
            if fresh:
                lines.append("他刚做好网页上的事：这次先在你的浏览器里打开那一页（"
                             + "、".join(n["url"] for n in fresh)
                             + "）确认真的好了（比如右上角是他的账号、不再要登录），确认了再接着做；"
                             "没好就用 venture_ask 说清楚卡在哪、要他再做什么（url 写那一页）。")
        past = [x for x in self.all() if x["status"] in (STOPPED, DONE) and x["id"] != v["id"]][-PAST_SHOW:]
        if past:
            lines += ["", "## 以前的项目（结果和原因，别重复踩坑）"]
            lines += [f"- 「{x['title']}」{STATUS_TEXT[x['status']]}：收入 {self.totals(x)['income']:g} 元；{x.get('end_why') or ''}"
                      for x in past]
        key = self.terms_key()
        changed = v.get("terms_seen") != key
        if changed:     # 这个项目是按以前的条件定的：这次先想想方向还划不划算（只提醒一次）
            self._edit(v["id"], lambda x: x.update(terms_seen=key))
        lines += ["", "## 他给你的条件（你的本钱）", self.terms()]
        if changed and v.get("kind") != RESEARCH:
            lines.append("这些条件和规矩和你定这个项目时知道的不一样了（以前你可能当成零本钱、零账号、不能找他，或者以为某些路子不能做）。这次先想一想："
                         "按现在的条件，这个方向还是不是投入少、赚得回来的那个？有更好的就换（start_venture 开新的，再 venture_finish(pivot)），"
                         "没有就照常接着做，在日志里写一句为什么。")
        flips = self.flips.brief(v["id"])
        if flips:
            lines += ["", "## 倒卖账本（程序按你记的价格算的）", flips]
        lines += ["", "## 规矩（每条都要守）", RULES, "",
                  "## 这次",
                  ("先做开工前预检（上面那六条），查完用 venture_preflight 记下；过了再" if check.startswith("## 开工前预检（还没做") else "")
                  + "从上次的“下一步”接着做一小段（几步就停，别贪多），文件都写在当前工作目录（这个项目自己的文件夹）。"
                  "做完一定调用 venture_log：做了什么、产出在哪、下一步是什么、多久以后再来（next_in_hours，要等结果就隔久一点）。"
                  "真实到账的钱用 venture_money 记；需要他的用 venture_ask；不值得做了用 venture_finish。"
                  "最后用一两句话说说这次做了什么（他看不到这段，是给日志的）。"]
        return "\n".join(lines)

    def note(self) -> str:
        """每句话附上的一小段：她自己在做的项目（没有就是空的）。他回复了她问的事，要记得 venture_control(answer)。"""
        try:
            items = [v for v in self.all() if v["status"] in ACTIVE + (PAUSED,)]
        except Exception:  # noqa: BLE001
            return ""
        if not items:
            return ""
        parts = []
        for v in items[:MAX_ACTIVE + 2]:
            t = self.totals(v)
            asks = [n["what"] for n in v.get("needs", []) if not n.get("answer")]
            parts.append(f"[{v['id']}]「{v['title']}」{STATUS_TEXT[v['status']]}" + (f"，已收入 {t['income']:g} 元" if t["income"] else "")
                         + (f"，{day_label(v['deadline'], with_time=True)} 前要交" if v.get("deadline") else "")
                         + (f"，在等他回复：{'；'.join(a[:80] for a in asks[:2])}" if asks else ""))
        return ("你自己在做的赚钱项目（你在后台自己做；他问到哪个的具体事，用 list_ventures(id) 看做法和最近进展）：" + "；".join(parts)
                + "。他回复了你问的事，用 venture_control(answer) 记下；他说暂停/继续/不做了也用它。没聊到就别主动提。")

    def detail_text(self, vid: str) -> str:
        """一个项目的目标、做法、最近几次做了什么、在等他什么——聊天里他问到这个项目的具体事时看。
        12-03 云端：他在聊天里问 Apify 收款在哪，聊天里的她只看得到项目名字和状态，看不到做法里写好的收款路径，
        一直去 Billing 页找、还编了字段默认值。"""
        v = self.get(str(vid or "").strip())
        if v is None:
            return f"错误：没有项目 {vid}，用 list_ventures 看编号"
        t = self.totals(v)
        lines = [f"[{v['id']}]「{v['title']}」{STATUS_TEXT.get(v['status'], v['status'])}"
                 + (f"（{v.get('paused_why') or v.get('end_why')}）" if v.get("paused_why") or v.get("end_why") else "")
                 + f"：收入 {t['income']:g} 元，真钱支出 {t['expense']:g} 元",
                 f"目标：{v['goal']}"]
        if v.get("plan"):
            lines += ["做法：", v["plan"]]
        log = (v.get("log") or [])[-5:]
        if log:
            lines.append("最近做了什么（旧→新）：")
            lines += [f"- {day_label(float(e.get('t') or 0), with_time=True)}：{str(e.get('summary', ''))[:300]}"
                      + (f"（下一步：{str(e.get('next'))[:160]}）" if e.get("next") else "") for e in log]
        lines += [f"等他回复 [{n['id']}]：{n['what']}" for n in v.get("needs", []) if not n.get("answer")]
        return "\n".join(lines)

    def summary_text(self) -> str:
        items = self.all()
        terms = "\n\n他给你的条件（想路子按这个来）：\n" + self.terms()
        if not items:
            return "还没有自己的项目。他想让你自己赚钱、又不知道做什么时，用 start_venture(research=true) 先调研。" + terms
        out = []
        for v in items[-10:]:
            t = self.totals(v)
            last = (v.get("log") or [{}])[-1]
            out.append(f"- [{v['id']}]「{v['title']}」{STATUS_TEXT.get(v['status'], v['status'])}"
                       + (f"（{v.get('paused_why') or v.get('end_why')}）" if v.get("paused_why") or v.get("end_why") else "")
                       + f"：收入 {t['income']:g} 元，真钱支出 {t['expense']:g} 元，本月模型 ${t['model']:.2f}/{float(v['budget']):g}"
                       + (f"；{day_label(v['deadline'], with_time=True)} 前要交：{v.get('deadline_what') or ''}" if v.get("deadline") else "")
                       + (f"；最近：{last.get('summary', '')[:120]}" if last else "")
                       + "".join(f"\n  等他回复 [{n['id']}]：{n['what']}" for n in v.get("needs", []) if not n.get("answer")))
        return "她自己的项目：\n" + "\n".join(out) + terms

    # ---------- 找他 ----------
    def _tell(self, v: dict, what: str, detail: str) -> None:
        if self.notify is None:
            return
        try:
            self.notify(v, what, detail)
        except Exception:  # noqa: BLE001 — 找不到他也不能影响项目
            pass


# ---------------------------------------------------------------- 工具
def register_chat_tools(registry, ventures: Ventures) -> None:
    """和他聊天时用的：看项目、开项目、他说暂停 / 继续 / 停 / 回复她问的事 / 加预算。"""
    for t in _chat_tools(ventures):
        registry.register(t)


def _chat_tools(ventures: Ventures) -> list:
    from .tools import Tool
    return [Tool(
        name="list_ventures",
        description="看你自己在做的赚钱项目：在做什么、收入支出、模型花费、还在等他回复的事。他问“项目怎么样了”“赚了多少”时用。"
                    "他问到某个项目的具体事（下一步做什么、卡在哪、页面在哪、要他填什么）：写 id，看这个项目的目标、做法和最近做了什么，"
                    "照做法里写的说，别凭印象猜。",
        parameters={"type": "object", "properties": {
            "id": {"type": "string", "description": "项目编号（比如 v13）：看这一个的详情；不写就是全部的概况"}}},
        fn=lambda id="": ventures.detail_text(id) if str(id or "").strip() else ventures.summary_text(),
        read_only=True, bookkeeping=True), Tool(
        name="start_venture",
        description="开始一个你自己做的赚钱项目（你会在后台自己接着做，赚到钱或需要他时才找他）。"
                    "他想让你自己赚钱但没说做什么，就 research=true 先调研、自己挑方向；说了具体方向就写 title、goal、plan。",
        parameters={"type": "object", "properties": {
            "research": {"type": "boolean", "description": "true：先调研找方向（不用写别的）"},
            "title": {"type": "string", "description": "项目名字，短一点"},
            "goal": {"type": "string", "description": "要做成什么，怎么算赚到钱"},
            "plan": {"type": "string", "description": "打算怎么做（几步）"},
            "budget_usd": {"type": "number", "description": f"每月模型预算（美元），默认 {DEFAULT_BUDGET:g}"},
            "about": {"type": "string", "description": "research 时：他提到的想法、条件"},
        }},
        fn=lambda research=False, title="", goal="", plan="", budget_usd=None, about="":
            (ventures.start_research(about) if research else ventures.create(title, goal, plan, budget_usd))[0],
        bookkeeping=True), Tool(
        name="venture_control",
        description="按他说的处理项目：pause 暂停、resume 继续（可同时改 budget）、stop 不做了、"
                    "answer 把他对你问的事的回复记下（text 写他的原话，比如“账号登好了”）、budget 改每月预算（美元）。",
        parameters={"type": "object", "properties": {
            "venture_id": {"type": "string"}, "action": {"type": "string", "enum": ["pause", "resume", "stop", "answer", "budget"]},
            "text": {"type": "string"}, "budget": {"type": "number"}}, "required": ["venture_id", "action"]},
        fn=lambda venture_id, action, text="", budget=None: ventures.control(venture_id, action, text, budget),
        bookkeeping=True), Tool(
        name="venture_terms",
        description="他说了给你赚钱的新条件（能给哪些账号、愿不愿意实名收款寄东西、肯投多少钱、看什么回报、电脑能怎么用）时用："
                    "先用 list_ventures 看现在的条件，再把改好的完整条件写进 text（没变的照抄，用他的意思，别添他没说的）。",
        parameters={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
        fn=lambda text: ventures.set_terms(text), bookkeeping=True)]


def register_worker_tools(registry, ventures: Ventures, vid: str) -> None:
    """做项目时用的（只在做项目的那个她身上有）。"""
    from .tools import Tool
    registry.register(Tool(
        name="venture_log",
        description="这次做完（或要停了）时必须调用：写下做了什么、产出在哪、下一步、多久以后再来。",
        parameters={"type": "object", "properties": {
            "summary": {"type": "string", "description": "这次做了什么、结果怎样（具体）"},
            "next_step": {"type": "string", "description": "下次接着做什么"},
            "next_in_hours": {"type": "number", "description": f"多久以后再来（{MIN_NEXT_HOURS}–{MAX_NEXT_HOURS} 小时；等结果就隔久点）"},
            "files": {"type": "string", "description": "这次产出的文件（相对项目文件夹）"},
            "deadline": {"type": "string", "description": "接了有交稿时间的单才写：本地时间，如 2026-12-03 18:00；交完了写 none；不变就不写"},
            "deadline_what": {"type": "string", "description": "到时候要交什么（哪一单、交给谁）"},
        }, "required": ["summary", "next_step", "next_in_hours"]},
        fn=lambda summary, next_step="", next_in_hours=None, files="", deadline="", deadline_what="": ventures.log(
            vid, summary, next_step, next_in_hours, files, deadline=deadline, deadline_what=deadline_what),
        bookkeeping=True))
    from .preflight import tool_spec
    registry.register(Tool(
        name="venture_preflight",
        description="开工前预检：动手前去官方页面查清楚六道硬坎（网页能不能做完、实名和门槛、冷却锁定、合不合规、要不要一直守着、"
                    "钱能不能到他国内账户），每条写结果和看到的原文 / 网址。有一条 no，程序会停掉这个项目并告诉他。",
        parameters=tool_spec(),
        fn=lambda items=None: ventures.preflight(vid, items),
        bookkeeping=True))
    registry.register(Tool(
        name="venture_money",
        description="记一笔真实的钱：income 真实到账的收入（必须附证据）、expense 真实花出去的钱。没到账的、预计的不要记。",
        parameters={"type": "object", "properties": {
            "kind": {"type": "string", "enum": ["income", "expense"]}, "amount": {"type": "number"},
            "currency": {"type": "string", "description": "默认 元"}, "what": {"type": "string"},
            "evidence": {"type": "string", "description": "订单号、平台记录、截图文件名"}},
            "required": ["kind", "amount", "what"]},
        fn=lambda kind, amount, what, evidence="", currency="元": ventures.money(vid, kind, amount, what, evidence, currency),
        bookkeeping=True))
    registry.register(Tool(
        name="venture_ask",
        description="需要他的时候用（会找他说，窗口里“要你做的事”也会列出来）：用他的身份注册/实名/收款、花真钱、拿不准能不能发。"
                    "说清楚要他做什么、为什么、大概几分钟；blocking=true 表示等他回复前这个项目做不下去。别为小事问。"
                    "要他在网页上做的（注册、登录、实名、收验证码、拖滑块），url 写那一页的网址：他点“现在去做”，"
                    "就在你用的浏览器里打开这一页，登录会留在你的浏览器里；他做完点“做好了”，你马上接着做。",
        parameters={"type": "object", "properties": {
            "what": {"type": "string"}, "why": {"type": "string"}, "minutes": {"type": "integer"},
            "blocking": {"type": "boolean"},
            "url": {"type": "string", "description": "要他去的那一页（注册页、登录页、实名页）；不用上网页的事不写"}},
            "required": ["what", "why"]},
        fn=lambda what, why="", minutes=None, blocking=False, url="": ventures.ask(vid, what, why, minutes, blocking, url),
        bookkeeping=True))
    registry.register(Tool(
        name="venture_finish",
        description="结束这个项目：done 做完了（调研项目开好新项目后用这个）、stop 不值得做了、pivot 换方向（先用 start_venture 开新的）。",
        parameters={"type": "object", "properties": {
            "decision": {"type": "string", "enum": ["done", "stop", "pivot"]}, "reason": {"type": "string"}},
            "required": ["decision", "reason"]},
        fn=lambda decision, reason: ventures.finish(vid, decision, reason),
        bookkeeping=True))
    from .flips import register_worker_tools as flip_tools
    flip_tools(registry, ventures.flips, vid)
    registry.register(Tool(
        name="start_venture",
        description="开一个新的赚钱项目（调研完选定方向、或换方向时用）。写清楚 title、goal、plan。",
        parameters={"type": "object", "properties": {
            "title": {"type": "string"}, "goal": {"type": "string"}, "plan": {"type": "string"},
            "budget_usd": {"type": "number"}}, "required": ["title", "goal", "plan"]},
        fn=lambda title, goal, plan="", budget_usd=None: ventures.create(title, goal, plan, budget_usd,
                                                                          origin=f"从项目 {vid} 来的")[0],
        bookkeeping=True))
    if hasattr(registry, "keep"):
        registry.keep.add("start_venture")      # 做项目的她：调研完就靠它开新项目，一直在手边（聊天的她收在组里，toolbox.py）


# ---------------------------------------------------------------- 做一段
def run_session(ventures: Ventures, v: dict, make_agent: Callable[[Path], object],
                should_stop: Callable[[], bool], minutes: float = SESSION_MINUTES,
                stop_why: Callable[[], str] | None = None) -> dict:
    """让她做一段这个项目。make_agent(项目文件夹) → 一个单独的 Agent（自己的工作目录，碰不到他别的文件）。"""
    from .usage import as_purpose
    started = ventures.clock()
    deadline = time.time() + minutes * 60
    ventures._edit(v["id"], lambda x: x.update(logged=False, sessions=int(x.get("sessions") or 0) + 1,
                                               last_session=round(started, 1)))
    agent = make_agent(ventures.folder(v["id"]))
    agent.purpose = v["purpose"]        # 这次的花费（包括检查员）全记在这个项目下，按项目算预算
    # 做项目的她：项目情况都在开头的提示里（不再每句附一遍）；到点说的事、他才能说的“暂停/继续”不在这里（这个她的到点说不会响）
    agent.ventures = agent.later = None
    agent.check_claims = False           # 给日志的总结，不是对他说的话
    for name in ("set_reminder", "list_reminders", "cancel_reminder", "venture_control", "venture_terms", "promise_later",
                 "cancel_later"):
        agent.tools._tools.pop(name, None)
    agent.tools.register(next(t for t in _chat_tools(ventures) if t.name == "list_ventures"))
    register_worker_tools(agent.tools, ventures, v["id"])
    tools_used: list[str] = []
    from . import thinking
    digest = thinking.Digest()

    def on_step(step) -> None:
        digest.on_step(step)
        if getattr(step, "kind", "") == "tool_call":
            tools_used.append(step.data.get("name", ""))
    stop = lambda: should_stop() or time.time() > deadline  # noqa: E731
    # 先想清楚（更强的模型，只想不做）；没设置复杂任务的模型就照旧直接做
    strong = getattr(agent, "strong_llm", None)
    brief = ventures.brief(v)
    plan = "" if should_stop() else as_purpose(v["purpose"], lambda: thinking.think(strong, brief, minutes))
    message = brief + (f"\n\n## 这一段先想好的（更强的模型想的：照着做；做的时候发现情况不一样，按实际情况改）\n{plan}" if plan else "")
    try:
        r = as_purpose(v["purpose"], lambda: agent.chat(message, on_step=on_step, should_stop=stop))
        status, answer, error = r.status, r.answer, r.error
    except Exception as e:  # noqa: BLE001 — 出错不能拖垮 mind 线程
        status, answer, error = "failed", "", f"{type(e).__name__}: {e}"
    reviewed = {}
    if plan and tools_used and not should_stop():      # 做完复盘：对照打算看实际做了什么
        reviewed = as_purpose(v["purpose"], lambda: thinking.review(strong, plan, digest.text(), answer))
        ventures.add_review(v["id"], reviewed)
    after = ventures.get(v["id"]) or {}
    if not after.get("logged") and after.get("status") in ACTIVE:
        why = "到时间了" if time.time() > deadline else (((stop_why() if stop_why else "") or "他来找你说话了")
                                                       if should_stop() else (error or "没写日志")[:200])
        did = "、".join(dict.fromkeys(t for t in tools_used if t)) or "还没用工具"
        if error and not should_stop() and time.time() <= deadline:
            why = error_gist(error)
        said = f"说到：{answer[:200]}" if answer and status != "failed" else ""   # 失败时回答就是那段错误，不再抄一遍
        ventures.log(v["id"], f"这次没做完就停了（{why}）。做过：{did}。" + said,
                     "接着上次没做完的", RETRY_HOURS, auto=True)
    return {"venture": v["id"], "status": status, "tools": tools_used, "seconds": round(ventures.clock() - started, 1),
            "error": error[:300] if error else "", "thought": bool(plan), "reviewed": bool(reviewed)}

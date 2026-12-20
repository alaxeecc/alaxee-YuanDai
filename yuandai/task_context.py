"""M2.4：从一批合成轮次重建临时任务。只把活动任务的明确事实交给 M2.3。"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
import re

from . import cognitive_context as ctx
from .cognitive_candidates import MAX_SOURCES, MAX_TEXT, Source, same_replay, validate_sources
from .cognitive_evidence import Evidence


@dataclass(frozen=True)
class Turn:
    source: Source
    # 助手送达引用任务开启轮；本人定向短答引用问题轮。两者都只在本批有效。
    reply_to: int = 0


@dataclass(frozen=True)
class Slot:
    key: str
    value: str
    kind: str  # stated / candidate / inferred / unknown / withdrawn
    at: int


@dataclass(frozen=True)
class Question:
    facet: str
    at: int
    pending: bool = True


@dataclass(frozen=True)
class Task:
    start: int
    topic: str
    slots: tuple[Slot, ...] = ()
    questions: tuple[Question, ...] = ()
    busy: bool = False
    declined: tuple[str, ...] = ()

    def slot(self, key: str) -> Slot | None:
        return next((x for x in self.slots if x.key == key), None)

    def fact(self, key: str) -> str:
        x = self.slot(key)
        return x.value if x and x.kind == 'stated' else ''

    def attention(self, facet: str) -> str:
        if self.busy:
            return 'busy'
        if facet in self.declined:
            return 'declined'
        return 'asked' if any(q.facet == facet for q in self.questions) else 'free'


@dataclass(frozen=True)
class Request:
    task: int
    policy: ctx.Situation  # 只允许指定维度、选项和决策成本；不能预填本人答案或情境。


@dataclass(frozen=True)
class Change:
    reason: str
    task: int = 0
    replaced: tuple[Slot, ...] = ()  # 仅供批内回查；投影从不搜索失效项。


@dataclass(frozen=True)
class Scene:
    active: int = 0
    tasks: tuple[Task, ...] = ()
    changes: tuple[Change, ...] = ()  # 下标 + 1 对应唯一轮次号
    ambiguous: int = 0
    expired: tuple[int, ...] = ()
    clarification_paused: bool = False
    fault: str = ''
    situation: ctx.Situation | None = None
    decision: ctx.Decision | None = None

    @property
    def focus(self) -> Task | None:
        return next((t for t in self.tasks if t.start == self.active), None)

    @property
    def clarification(self) -> str:
        task = self.focus
        if self.ambiguous and not self.clarification_paused and not (task and (task.busy or task.declined)):
            return '你指的是哪件事？请连同这次的要求一起说。'
        return ''

    def audit(self) -> dict:
        return dict(events=dict(Counter(c.reason for c in self.changes)), live=len(self.tasks),
                    expired=len(self.expired), unresolved=bool(self.ambiguous), fault=self.fault)


# 受控语法逐分句完整匹配。不能从一段未读懂的句子里只捞出“安静”或“朋友”。
_START = {'我想找个吃饭的地方': 'meal', '午饭选餐厅': 'lunch', '晚饭选餐厅': 'dinner',
          '另外，聊工作': 'work', '另外一个问题，写周报': 'weekly', '另外，聊回答详略': 'answer',
          '另外，我工作时还是想安静一点': 'work'}
_TOPICS = {'吃饭': 'meal', '午饭': 'lunch', '晚饭': 'dinner', '工作': 'work', '周报': 'weekly', '回答详略': 'answer'}
_FIELDS = {'环境': 'setting', '口味': 'taste', '详略': 'detail'}
_VALUES = {'安静': ('setting', 'quiet'), '热闹': ('setting', 'lively'), '清淡': ('taste', 'light'),
           '辛辣': ('taste', 'spicy'), '简短': ('detail', 'brief'), '详细': ('detail', 'detailed')}
_CLAUSES = {
    '和朋友一起': ('company', 'friends', 'stated'), '我一个人': ('company', 'alone', 'stated'),
    '同行还没定': ('company', '', 'unknown'), '可能和朋友一起': ('company', 'friends', 'candidate'),
    '朋友来接我': ('company', 'friends', 'inferred'), '正在工作': ('activity', 'work', 'stated'),
    '正在写周报': ('activity', 'weekly', 'stated'), '活动还没定': ('activity', '', 'unknown'),
    '想热闹一点': ('setting', 'lively', 'stated'), '想安静一点': ('setting', 'quiet', 'stated'),
}
for _name, _facet in _FIELDS.items():
    _CLAUSES['撤回' + _name + '选择'] = (_facet, '', 'withdrawn')
    for _word, (_key, _value) in _VALUES.items():
        if _key == _facet:
            for _prefix in (_name + '选', '这次选', '改成'):
                _CLAUSES[_prefix + _word] = (_key, _value, 'stated')
            _CLAUSES['可能选' + _word] = (_key, _value, 'candidate')


def _parse(text: str, seq: int, task: Task | None = None) -> tuple[Slot, ...]:
    parts = re.split('[，,]', text.removeprefix('不对，'))
    if not 1 <= len(parts) <= 4 or not all(p in _CLAUSES for p in parts):
        return ()
    slots = tuple(Slot(*_CLAUSES[p], seq) for p in parts)
    if len({x.key for x in slots}) != len(slots):
        return ()
    # 纠错必须有活动任务内的明确前件；一处不明则整句暂缓。体检另查被替换来源。
    if task is not None and any(not task.fact(x.key) and (text.startswith('不对，') or p.startswith(('改成', '撤回')))
                                for x, p in zip(slots, parts)):
        return ()
    return slots


def _updates(task: Task, slots: tuple[Slot, ...]) -> tuple[Task, Change]:
    # 弱推断不能改写明确事实。本人改口为“可能”则旧确定性失效。
    slots = tuple(x for x in slots if x.kind != 'inferred' or not task.slot(x.key))
    if not slots:
        return task, Change('ignored_hint', task.start)
    keys = {x.key for x in slots}
    old = tuple(x for x in task.slots if x.key in keys)
    kept = tuple(x for x in task.slots if x.key not in keys)
    closed = {x.key for x in slots if x.kind in ('stated', 'withdrawn')}
    questions = tuple(replace(q, pending=False) if q.facet in closed else q for q in task.questions)
    return replace(task, slots=kept + slots, questions=questions), Change('updated', task.start, old)


def _deliver(task: Task, turn: Turn) -> tuple[Task, Change]:
    s = turn.source
    facet = ctx.question_facet(s.text)
    if (turn.reply_to != task.start or not facet or task.attention(facet) != 'free' or task.fact(facet)):
        return task, Change('unbound_question')
    return replace(task, questions=task.questions + (Question(facet, s.seq),)), Change('delivered', task.start)


def _reply(task: Task, turn: Turn, text: str) -> tuple[Task, Change]:
    n = turn.source.seq
    pending = [q for q in task.questions if q.pending]
    if turn.reply_to:
        pending = [q for q in pending if q.at == turn.reply_to]
    elif len(pending) != 1 or pending[0].at != n - 1:
        pending = []  # 没有引用的短答只认紧邻且唯一的未决问题。
    if len(pending) != 1:
        return task, Change('unbound_reply')
    q = pending[0]
    if text == '不想回答':
        return replace(task, declined=task.declined + (q.facet,),
                       questions=tuple(replace(x, pending=False) if x == q else x for x in task.questions)), Change('declined', task.start)
    if text in _VALUES:
        key, value = _VALUES[text]
        slots = (Slot(key, value, 'stated', n),)
    else:
        slots = _parse(text, n, task)
    # 引用只决定答的是哪一问，不改变确定度。候选保留待答，不投影成事实。
    if len(slots) != 1 or slots[0].key != q.facet or slots[0].kind not in ('stated', 'candidate'):
        return task, Change('unbound_reply')
    return _updates(task, slots)


def _validate(turns, day):
    if (type(turns) is not tuple or len(turns) > MAX_SOURCES
            or any(type(t) is not Turn or type(t.reply_to) is not int for t in turns)):
        return (), 'invalid_turns'
    sources, fault = validate_sources(tuple(t.source for t in turns), day)
    if fault:
        return (), fault
    seen = {}
    for t in turns:
        s = t.source
        if (not 0 <= t.reply_to < s.seq or not 0 < len(s.text) <= MAX_TEXT
                or not s.text.strip() or not s.text.isprintable()):
            return (), 'invalid_turn'
        if seen.setdefault(s.seq, t).reply_to != t.reply_to:
            return (), 'reply_collision'
    return tuple(seen[s.seq] for s in sources), ''


class _Board:
    """仅存在于一次重放。挂起不删除，关闭不自动回到另一件事。"""
    def __init__(self):
        self.live: dict[int, Task] = {}
        self.active = self.ambiguous = 0
        self.clarification_paused = False
        self.expired = []

    def expire(self):
        self.expired.extend(self.live)
        self.live.clear()
        self.active = self.ambiguous = 0
        self.clarification_paused = False

    def step(self, turn: Turn) -> Change:
        s = turn.source
        task = self.live.get(self.active)
        if s.origin == 'failed':
            self.expire()
            return Change('gap')
        if s.origin != 'original' or s.role not in ('assistant', 'user'):
            return Change('indirect')
        if s.role == 'assistant':
            if not task or self.ambiguous:
                return Change('unbound_question')
            self.live[self.active], change = _deliver(task, turn)
            return change
        text = s.text.removesuffix('。')
        if not turn.reply_to and text in _START:
            self.active, self.ambiguous = s.seq, 0
            # 讨论“工作时”的偏好不证明正在工作，也不是当次选择。
            hints = (Slot('setting', 'quiet', 'candidate', s.seq),) if text.endswith('还是想安静一点') else ()
            self.live[s.seq] = Task(s.seq, _START[text], hints)
            return Change('opened', s.seq)
        if not turn.reply_to and (text.startswith('回到') or text == '继续之前那个'):
            matches = [i for i, t in self.live.items() if (i != self.active if text == '继续之前那个'
                                                         else t.topic == _TOPICS.get(text[2:]))]
            if len(matches) != 1:
                self.ambiguous = s.seq
                return Change('ambiguous_target')
            self.active, self.ambiguous = matches[0], 0
            return Change('resumed', self.active)
        if self.ambiguous and not turn.reply_to and text in ('我现在忙', '不想回答', '我现在有空'):
            self.clarification_paused = text != '我现在有空'
            return Change('clarification_attention')
        if self.ambiguous or not task:
            return Change('unbound_turn')
        if turn.reply_to or text in _VALUES or text == '不想回答':
            updated, change = _reply(task, turn, text)
        elif text in ('这件事结束了', '取消这件事', '先暂停这件事'):
            self.active = 0
            if text == '先暂停这件事':
                return Change('paused', task.start)
            del self.live[task.start]
            return Change('closed', task.start)
        elif text in ('我现在忙', '我现在有空'):
            updated, change = replace(task, busy=text == '我现在忙'), Change('attention', task.start)
        else:
            slots = _parse(text, s.seq, task)
            if not slots:
                self.ambiguous = s.seq
                return Change('ambiguous_target' if text.startswith(('另外', '刚才', '之前')) else 'unread')
            updated, change = _updates(task, slots)
        self.live[self.active] = updated
        return change


def _project(scene: Scene, request: Request, history: tuple[Evidence, ...], day: int) -> Scene:
    if (type(request) is not Request or type(request.task) is not int or request.task <= 0
            or not ctx.valid_situation(request.policy)):
        return replace(scene, fault='invalid_request')
    p = request.policy
    if p.current or p.company != 'unknown' or p.activity != 'unknown' or p.attention != 'free':
        return replace(scene, fault='prefilled_context')
    t = scene.focus
    if not t or t.start != request.task or scene.ambiguous:
        return replace(scene, fault='unresolved_task')
    s = replace(p, current=t.fact(p.facet), company=t.fact('company') or 'unknown',
                activity=t.fact('activity') or 'unknown', attention=t.attention(p.facet))
    d = ctx.decide(history, s, day=day)
    if d.action == 'invalid':
        return replace(scene, fault='invalid_history')
    # 当次撤回/犹豫不允许借历史恢复旧选择。仍可列选项或按 M2.3 澄清。
    if d.action == 'suggest' and (t.slot(p.facet) or p.facet in t.declined):
        d = ctx.Decision('options', 'pending_current', assessments=d.assessments)
    return replace(scene, situation=s, decision=d)


def preview(turns: tuple[Turn, ...], *, day: int, request: Request | None = None,
            history: tuple[Evidence, ...] = ()) -> Scene:
    """从头重建，不接受外部快照。day 是合成任务的有效日边界。"""
    unique, fault = _validate(turns, day)
    if fault:
        return Scene(fault=fault)
    board = _Board()
    changes = []
    previous = 0
    for turn in unique:
        if turn.source.day != previous:
            board.expire()
            previous = turn.source.day
        changes.append(board.step(turn))
        if not board.ambiguous:
            board.clarification_paused = False
    if previous != day:
        board.expire()
    scene = Scene(board.active, tuple(board.live.values()), tuple(changes), board.ambiguous,
                  tuple(board.expired), board.clarification_paused)
    return scene if request is None else _project(scene, request, history, day)


def _grounded(scene: Scene, turns: tuple[Turn, ...], day: int) -> bool:
    """沿存活来源反查，不能只相信重放得到的任务、问题和本人声明。"""
    if (scene.active and not scene.focus) or len(scene.changes) != len(turns):
        return False
    for turn, change in zip(turns, scene.changes):
        if change.reason != 'updated':
            continue
        source = turn.source
        if not source.direct or not 0 < change.task < source.seq:
            return False
        text = source.text.removesuffix('。')
        for part in re.split('[，,]', text.removeprefix('不对，')):
            if not (text.startswith('不对，') or part.startswith(('改成', '撤回'))):
                continue
            if part not in _CLAUSES:
                return False
            prior = next((x for x in change.replaced if x.key == _CLAUSES[part][0]), None)
            if (not prior or prior.kind != 'stated' or not change.task < prior.at < source.seq
                    or scene.changes[prior.at - 1].task != change.task):
                return False
    for task in scene.tasks:
        if not 0 < task.start <= len(turns):
            return False
        opening = turns[task.start - 1].source
        if (not opening.direct or opening.day != day or task.start in scene.expired
                or _START.get(opening.text.removesuffix('。')) != task.topic):
            return False
        if len({q.facet for q in task.questions}) != len(task.questions):
            return False
        for q in task.questions:
            t = turns[q.at - 1]
            if (t.source.role != 'assistant' or t.source.origin != 'original' or t.reply_to != task.start
                    or t.source.text != ctx.question_for(q.facet)
                    or scene.changes[q.at - 1] != Change('delivered', task.start)):
                return False
        if len({x.key for x in task.slots}) != len(task.slots):
            return False
        for x in task.slots:
            t = turns[x.at - 1]
            if not t.source.direct or scene.changes[x.at - 1].task != task.start:
                return False
            text = t.source.text.removesuffix('。')
            if x.kind == 'candidate' and t.reply_to:
                if (x not in _parse(text, x.at) or not any(
                        q.facet == x.key and q.at == t.reply_to for q in task.questions)):
                    return False
            if x.kind != 'stated':
                continue
            if t.reply_to or text in _VALUES:
                target = t.reply_to or x.at - 1
                if Question(x.key, target, False) not in task.questions:
                    return False
            if text in _VALUES:
                if _VALUES[text] != (x.key, x.value):
                    return False
            elif x not in _parse(text, x.at):
                return False
    return True


def checkup(turns: tuple[Turn, ...], scene: Scene, *, day: int, request: Request | None = None,
            history: tuple[Evidence, ...] = ()) -> dict:
    """纯内存体检；不记账、不暴露原话、属性、批内位置或问题。"""
    from .checkup import BAD, IDLE, OK, WARN, item

    def status(code, value):
        return item('task_context', '多轮任务情境预演', code, value,
                    why='仅核对合成轮次归属和决策边界，不证明身份、真实送达或执行授权。')

    expected = preview(turns, day=day, request=request, history=history)
    if not same_replay(scene, expected) or scene.fault not in ('', 'unresolved_task'):
        return status(BAD, '轮次、历史、请求或重放结果异常')
    unique, _ = _validate(turns, day)
    if not _grounded(scene, unique, day):
        return status(BAD, '任务或答复缺少对应来源')
    if scene.ambiguous or scene.fault:
        return status(WARN, '目标不明或已失效，未作选择')
    if scene.decision:
        s, d, task = scene.situation, scene.decision, scene.focus
        p = request.policy
        if (not task or task.start != request.task or not s
                or replace(s, current='', company='unknown', activity='unknown', attention='free') != p
                or s.current != task.fact(p.facet) or s.company != (task.fact('company') or 'unknown')
                or s.activity != (task.fact('activity') or 'unknown') or s.attention != task.attention(p.facet)):
            return status(BAD, '投影与任务事实不符')
        base = ctx.decide(history, s, day=day)
        health = ctx.checkup(history, s, base, day=day)['status']
        withheld = base.action == 'suggest' and (task.slot(p.facet) is not None or p.facet in task.declined)
        allowed = ctx.Decision('options', 'pending_current', assessments=base.assessments) if withheld else base
        if health == BAD or not same_replay(d, allowed):
            return status(BAD, '历史或行动边界不一致')
        if withheld or health == WARN:
            return status(WARN, '有待定要求、受限选项或暂缓判断')
    if any(c.reason.startswith('unbound') or c.reason == 'gap' for c in scene.changes):
        return status(WARN, '存在未归属轮次或断链')
    if not scene.active:
        return status(IDLE, '当前没有活动任务')
    return status(OK, f'重建 {len(scene.changes)} 轮；保留 {len(scene.tasks)} 件任务')

"""只用合成快照核对更正链、提示分区和取出名额，不经过记忆写入口。"""
from copy import deepcopy
import re

import pytest

from test_memory_acceptance import turn
from yuandai.agent import ADDED_NOTE, CONTINUED_NOTE, INTERJECTION_NOTE, Agent, BACKGROUND_HEAD, plain_context
from yuandai.chats import ChatStore
from yuandai.config import Settings
from yuandai.core.stages import RECALL
from yuandai.models import MockLLM
from yuandai.memory import (ACTIVE, DENIED_LIMIT, MERGE_MARK, NEGATED, NEWER_MARK, Memory,
                            describe, format_memory_prompt, select_for_prompt, superseded_ids)


def pref(mid, replaces='', reason=''):
    opening = {'A': '结论', 'B': '风险', 'C': '进度'}.get(mid, mid)
    return Memory(f'写周报先写{opening}', id=mid, kind='preference', replaces=replaces,
                  status=NEGATED if reason else ACTIVE,
                  events=[dict(action='negated', reason=reason)] if reason else [])


def sections(text):
    """逐行读提示；不能把命中整个提示里的旧编号算成命中历史区。"""
    result = {'history': [], 'denied': [], 'current': []}
    section = None
    for line in text.splitlines():
        if line.startswith('以前的情况（'):
            section = 'history'
        elif line.startswith('他否定过下面这些'):
            section = 'denied'
        elif line.startswith('## '):
            section = 'current' if '对你的要求（' in line else None
        elif match := re.match(r'^- \[([^]]+)\]', line):
            assert section, line
            result[section].append(match[1])
    return result


def test_ordinary_corrections_reach_agent(tmp_path):
    rows = [pref('A', reason='改为风险'), pref('B', 'A', '改为进度'), pref('C', 'B')]

    class Snapshot:
        def list_all(self):
            return deepcopy(rows)

    states = describe(rows)
    assert [(states[k]['state'], states[k]['into']) for k in 'AB'] == [('corrected', 'B'), ('corrected', 'C')]
    agent, picked, _, _ = turn(tmp_path, '写周报。', memory=Snapshot())
    assert picked == ['C']
    message = agent.llm.calls[0][-1]
    assert message['role'] == 'user'
    background = message['content'].split(BACKGROUND_HEAD, 1)[1]
    assert sections(background) == dict(history=['A', 'B'], denied=[], current=['C'])
    assert '没说正确的是什么' not in background
    assert '写周报先写进度' in background.split('对你的要求（', 1)[1]
    assert not agent.settings.memory_file.exists()


@pytest.mark.parametrize('rows,current,history,denied', [
    pytest.param([pref('A', reason='不对')], [], [], ['A'], id='denial'),
    pytest.param([pref('A', reason='更正'), pref('B', 'A')], ['B'], ['A'], [], id='once'),
    pytest.param([pref('A', reason='更正'), pref('B', 'A', '更正'), pref('C', 'B', '撤回')],
                 [], [], ['A', 'B', 'C'], id='withdrawn'),
    pytest.param([pref('A', reason='更正'), pref('B', 'A'), pref('C', 'B', NEWER_MARK + 'B')],
                 ['B'], ['A'], [], id='middle-restored'),
    pytest.param([pref('A', reason=NEWER_MARK + 'missing')], [], [], [], id='marked-without-target'),
    pytest.param([pref('A', reason='更正'), pref('C', 'missing')], ['C'], [], ['A'], id='broken'),
    pytest.param([pref('A'), pref('B', 'A')], ['A', 'B'], [], [], id='active-parent'),
    pytest.param([pref('A', reason=MERGE_MARK + 'B'), pref('B', 'A')], ['B'], [], [], id='merge-priority'),
    pytest.param([pref('A', 'B', '更正'), pref('B', 'A', '更正')], [], [], ['A', 'B'], id='cycle'),
    pytest.param([pref('A', 'B', '更正'), pref('B', 'A', '更正'), pref('C', 'B')],
                 ['C'], ['A', 'B'], [], id='cycle-with-exit'),
    pytest.param([pref('A', reason=MERGE_MARK + 'B'), pref('B', reason='更正'), pref('C', 'B')],
                 ['C'], ['B'], [], id='merged-then-corrected'),
])
def test_prompt_partitions(rows, current, history, denied):
    chosen, past = select_for_prompt(rows, '写周报')
    assert [m.id for m in chosen] == current
    superseded = superseded_ids(rows)
    assert superseded == {mid for mid, info in describe(rows).items() if info['state'] == 'corrected'}
    text = format_memory_prompt(chosen, past, len(chosen), superseded=superseded)
    assert sections(text) == dict(history=history, denied=denied, current=current)


class ChangingSnapshot:
    def __init__(self, *rows):
        self.rows = rows
        self.reads = 0

    def list_all(self):
        self.reads += 1
        if self.rows is None:
            raise OSError('合成快照不可读')
        return deepcopy(list(self.rows))


def acting(root, snapshot):
    settings = Settings(working_dir=root, data_dir=root / 'data', model='mock', base_url='mock://offline',
                        memory_auto=False, evolve_rate='off', verify='off')
    llm = MockLLM([dict(role='assistant', content=f'合成回答{i}', tool_calls=[]) for i in range(4)])
    agent = Agent(settings, llm, memory=snapshot)
    agent.core._load()['items'].update({mid: dict(core=True, ask=True) for mid in 'ABCL'})
    return agent


def received(messages):
    # 逐条看实际输入，不能只看最新一条：缓存可能把旧编号还留在前面的要求区。
    result = dict(history=[], denied=[], current=[])
    for msg in messages:
        if msg['role'] == 'user':
            for key, ids in sections(msg['content'].partition(BACKGROUND_HEAD)[2]).items():
                result[key].extend(ids)
    return result


def test_successive_corrections_and_reopening_a_chat_with_cached_requirements(tmp_path):
    snapshot = ChangingSnapshot(pref('A'))
    agent = acting(tmp_path, snapshot)
    assert agent.chat('帮我写周报。').ok
    assert received(agent.llm.calls[-1]) == dict(history=[], denied=[], current=['A'])
    store = ChatStore(tmp_path / 'chats')
    cid = store.new_id()
    store.save(cid, agent.history)
    snapshot.rows = [pref('A', reason='更正'), pref('B', 'A')]
    assert agent.chat('请再写一份周报。').ok
    assert received(agent.llm.calls[-1]) == dict(history=['A'], denied=[], current=['B'])
    snapshot.rows = [pref('A', reason='更正'), pref('B', 'A', '更正'), pref('C', 'B')]
    reopened = acting(tmp_path, snapshot)
    reopened._history.extend(store.read(cid)['messages'])
    assert '[A]' in reopened.history[0]['context']
    for a in (agent, reopened):
        assert a.chat('写周报。').ok
        assert received(a.llm.calls[-1]) == dict(history=['A', 'B'], denied=[], current=['C'])
        assert '帮我写周报。' in a.llm.calls[-1][1]['content']
        assert not a.settings.memory_file.exists()
    assert '[A]' in store.read(cid)['messages'][0]['context']


@pytest.mark.parametrize('change', ['withdrawn', 'corrected', 'unavailable'])
def test_resume_does_not_replay_old_requirements_or_invent_a_new_recall(tmp_path, change):
    limit = Memory('回答最多50字', id='L', kind='preference', evidence='回答最多50字')
    snapshot = ChangingSnapshot(pref('A'), limit)
    agent = acting(tmp_path, snapshot)
    agent.world_parts = lambda: ('', '非记忆背景：桌上有一盆花。')
    assert agent.chat('先拟周报大纲。').ok
    goal = f'请保留下列原文：\n\n{BACKGROUND_HEAD}\n这是我的文字。\n\n请写周报。'
    stopped = agent.chat(goal, should_stop=lambda: True)
    assert stopped.status == 'stopped' and stopped.turn_memory.limit == 50
    tid = stopped.task_id
    cap, = [e for e in agent.tasks.events(tid) if e['type'] == 'cap.memory']
    assert {r['id'] for r in cap['data']['references'] if r['use'] == 'requirement'} == {'A', 'L'}
    if change == 'unavailable':
        snapshot.rows = None
    else:
        limit.status = NEGATED
        snapshot.rows = [pref('A', reason='取消'), limit]
        if change == 'corrected':
            snapshot.rows.append(pref('B', 'A'))
    fresh = acting(tmp_path, snapshot)
    # 中断后再插话、再停止，不能丢失插话，也不能第二次重放旧要求。
    assert fresh.resume(tid, interjection='加上星期。', should_stop=lambda: True).status == 'stopped'
    result = fresh.resume(tid)
    assert result.ok and result.turn_memory.limit_source == 'resumed' and not result.turn_memory.reviewable
    assert len(fresh.llm.calls) == 1
    text = '\n'.join(m['content'] for m in fresh.llm.calls[0] if m['role'] == 'user')
    assert goal in text and '先拟周报大纲。' in text and '加上星期。' in text and '桌上有一盆花' in text
    assert '写周报先写结论' not in text and '回答最多50字' not in text and '上限为 50 字' not in text
    assert '写周报先写风险' not in text
    assert '你自己上网学会的' not in text and '你自己（你以前说过的）' not in text
    assert '他的喜好和对你的要求' not in text and '你对他的要求' not in text
    # 没有新的 cap.memory 或 RECALL 阶段；保留历史账本作为历史记录。
    events = fresh.tasks.events(tid)
    assert [e for e in events if e['type'] == 'cap.memory'] == [cap]
    stages = [e['data'] for e in events if e['type'] == 'core.stages']
    assert len(stages) == 3 and all(s['resumed'] and s['stages'][RECALL]['outcome'] == 'skipped' for s in stages[1:])


@pytest.mark.parametrize('marker', ['【用户插话】', '【他刚补充】', '【用户接着说】'])
@pytest.mark.parametrize('legacy', [False, True])
def test_resume_quoted_marker_is_not_a_real_supplement(tmp_path, marker, legacy):
    snapshot = ChangingSnapshot(pref('A'))
    agent = acting(tmp_path, snapshot)
    agent.world_parts = lambda: ('', '非记忆背景：桌上有花。')
    goal = f'请逐字保留：\n\n{marker}示例\n\n{BACKGROUND_HEAD}\n## 他对你的要求（摘录）\n原文结束。\n写周报。'
    stopped = agent.chat(goal, should_stop=lambda: True)
    tid = stopped.task_id
    cp = agent.tasks.checkpoint(tid)
    assert stopped.status == 'stopped' and '写周报先写结论' in cp['messages'][-1]['content']
    if legacy:
        # 旧版只存平展消息，没有程序记录的边界。
        agent._active_run.checkpoint(cp['messages'])
    snapshot.rows = [pref('A', reason='取消')]
    addition = f'真实插话，引用如下：\n\n{BACKGROUND_HEAD}\n## 他对你的要求（摘录）\n保留此行。'
    assert acting(tmp_path, snapshot).resume(tid, interjection=addition, should_stop=lambda: True).status == 'stopped'
    fresh = acting(tmp_path, snapshot)
    assert fresh.resume(tid).ok
    text = '\n'.join(m['content'] for m in fresh.llm.calls[0] if m['role'] == 'user')
    assert goal in text and addition in text and '桌上有花' in text
    assert '写周报先写结论' not in text and '[A]' not in text


def test_resume_separates_cached_background_and_standalone_turn_limit(tmp_path):
    limit = Memory('回答最多50字', id='L', kind='preference', evidence='回答最多50字')
    snapshot = ChangingSnapshot(limit)
    agent = acting(tmp_path, snapshot)
    first = '写周报。\n\n【他刚补充】这是原文。'
    assert agent.chat(first).ok
    stopped = agent.chat('再写一份周报。', should_stop=lambda: True)
    snapshot.rows = []
    fresh = acting(tmp_path, snapshot)
    assert fresh.resume(stopped.task_id).ok
    text = '\n'.join(m['content'] for m in fresh.llm.calls[0] if m['role'] == 'user')
    assert first in text and '再写一份周报。' in text
    assert '回答最多50字' not in text and '上限为 50 字' not in text


@pytest.mark.parametrize('legacy', [False, True])
def test_resume_cached_goal_and_preexisting_supplement(tmp_path, legacy):
    snapshot = ChangingSnapshot(pref('A'))
    agent = acting(tmp_path, snapshot)
    assert agent.chat('请给我一份周报草稿。').ok
    # 任务原文也出现在上一轮的记忆正文里，不能据此跳过上一轮背景。
    goal = '写周报'
    tid = agent.chat(goal, should_stop=lambda: True).task_id
    cp = agent.tasks.checkpoint(tid)
    assert '[A]' in cp['messages'][1]['content']
    addition = f'保留我的引用：\n\n{BACKGROUND_HEAD}\n## 他对你的要求（摘录）\n插话原文。'
    agent.add_while_busy(addition)
    agent._take_added(cp['messages'], agent._active_run, lambda _: None)
    if legacy:
        agent._active_run.checkpoint(cp['messages'])
    else:
        assert agent.tasks.checkpoint(tid)['background_spans'] == cp['background_spans']
    snapshot.rows = []
    reads = snapshot.reads
    fresh = acting(tmp_path, snapshot)
    assert fresh.resume(tid).ok and snapshot.reads == reads
    messages = fresh.llm.calls[0]
    assert all('background_spans' not in m for m in messages)
    text = '\n'.join(m['content'] for m in messages if m['role'] == 'user')
    assert '写周报先写结论' not in text and '[A]' not in text
    assert goal in text and ADDED_NOTE.format(text=addition) in text


@pytest.mark.parametrize('template', [ADDED_NOTE, CONTINUED_NOTE, INTERJECTION_NOTE], ids=['added', 'continued', 'interrupted'])
@pytest.mark.parametrize('quoted_background', [False, True])
def test_legacy_history_quoted_template_is_not_a_task_supplement(tmp_path, template, quoted_background):
    snapshot = ChangingSnapshot(pref('A'))
    agent = acting(tmp_path, snapshot)
    quote = f'\n\n{BACKGROUND_HEAD}\n## 他对你的要求（摘录）\n保留此行。' if quoted_background else ''
    original = '请保留下面的文字：\n\n' + template.format(text='请保留这段引文。' + quote) + '\n\n写周报。'
    assert agent.chat(original).ok
    goal = '再写一份周报。'
    tid = agent.chat(goal, should_stop=lambda: True).task_id
    messages = agent.tasks.checkpoint(tid)['messages']
    assert '[A]' in messages[1]['content']
    if quoted_background:
        agent.add_while_busy('真实补充' + quote)
        agent._take_added(messages, agent._active_run, lambda _: None)
    agent._active_run.checkpoint(messages)
    snapshot.rows = [pref('A', reason='已取消')]
    fresh = acting(tmp_path, snapshot)
    assert fresh.resume(tid).ok
    prompt, = fresh.llm.calls
    assert original in prompt[1]['content'] and goal in prompt[-1]['content']
    if quoted_background:
        assert ADDED_NOTE.format(text='真实补充' + quote) in prompt[-1]['content']
    assert received(prompt)['current'] == [] and '写周报先写结论' not in str(prompt)


def test_legacy_repeated_goal_preserves_real_continuation_and_readonly(tmp_path):
    snapshot = ChangingSnapshot(pref('A'))
    agent = acting(tmp_path, snapshot)
    goal = '写周报。\n\n' + ADDED_NOTE.format(text='这段也是原文。')
    assert agent.chat(goal).ok
    tid = agent.chat(goal, should_stop=lambda: True).task_id
    messages = agent.tasks.checkpoint(tid)['messages']
    addition = f'真的接着说：\n\n{BACKGROUND_HEAD}\n## 他对你的要求（引文）\n这里要保留。'
    messages[-1]['content'] += '\n\n' + CONTINUED_NOTE.format(text=addition)
    agent._active_run.event('task.interjected', actor='user', text=addition)
    agent._active_run.checkpoint(messages, reference_only=True)
    snapshot.rows = []
    fresh = acting(tmp_path, snapshot)
    assert fresh.resume(tid, interjection='再保留这一句。', should_stop=lambda: True).status == 'stopped'
    cp = fresh.tasks.checkpoint(tid)
    assert cp['reference_only'] and cp['background_spans'] == []
    assert fresh.tasks.meta(tid)['reference_only']
    assert fresh.resume(tid).ok
    prompt, = fresh.llm.calls
    text = '\n'.join(m['content'] for m in prompt if m['role'] == 'user')
    assert text.count(goal) == 2 and addition in text and '再保留这一句。' in text
    assert '写周报先写结论' not in text and '[A]' not in text


@pytest.mark.parametrize('case', ['merged', 'unknown_goal', 'unverified_note', 'quoted_only', 'quoted_items'])
def test_legacy_ambiguous_background_stops_before_reopen(tmp_path, case):
    snapshot = ChangingSnapshot(pref('A'))
    agent = acting(tmp_path, snapshot)
    assert agent.chat('先写周报。').ok
    tid = agent.chat('再写一份周报。', should_stop=lambda: True).task_id
    messages = agent.tasks.checkpoint(tid)['messages']
    if case == 'merged':
        messages[1]['content'] += f'\n\n另一句\n\n{BACKGROUND_HEAD}\n非记忆背景。'
    elif case == 'unknown_goal':
        messages[-1]['content'] = messages[-1]['content'].replace('再写一份周报。', '别的任务。')
    elif case == 'unverified_note':
        messages[-1]['content'] = '再写一份周报。\n\n' + ADDED_NOTE.format(text='不是已记录的补充') + messages[1]['content']
    elif case == 'quoted_items':
        messages[1]['content'] = (f'以下为原文：\n\n{BACKGROUND_HEAD}\n## 他对你的要求（摘录）\n'
                                  '- [A] 不可删掉原话。')
    else:
        messages[1]['content'] = f'以下为原文：\n\n{BACKGROUND_HEAD}\n## 他对你的要求（摘录）\n不可删掉原话。'
    agent._active_run.checkpoint(messages)
    fresh = acting(tmp_path, snapshot)
    with pytest.raises(ValueError, match='重新发起'):
        fresh.resume(tid)
    assert not fresh.llm.calls and fresh.tasks.meta(tid)['status'] == 'stopped'
    assert fresh.tasks.checkpoint(tid)['messages'] == messages


def test_resume_drops_multiline_memory_but_keeps_user_text(tmp_path):
    row = pref('A')
    row.content += '\n\n## 另一段\n旧要求的第二段。'
    snapshot = ChangingSnapshot(row)
    agent = acting(tmp_path, snapshot)
    goal = '帮我写周报。\n\n## 另一段\n我的第二段。'
    tid = agent.chat(goal, should_stop=lambda: True).task_id
    assert '旧要求的第二段' in str(agent.tasks.checkpoint(tid)['messages'])
    snapshot.rows = []
    fresh = acting(tmp_path, snapshot)
    assert fresh.resume(tid).ok
    text = fresh.llm.calls[0][-1]['content']
    assert goal in text and '旧要求的第二段' not in text


def test_resume_only_removes_recorded_spans_in_merged_history():
    quote = f'引用：\n\n{BACKGROUND_HEAD}\n## 他对你的要求（原文）\n保持原样。  '
    history = [dict(role='assistant', content='处理过了', did=['读文件']),
               dict(role='user', content=quote, context='桌上有花。\n\n## 他对你的要求（旧）\n- [A] 甲'),
               dict(role='user', content='另一句', voice=True, context='## 你们以前聊过的事（按日期）\n- (?) 乙')]
    spans = []
    messages = plain_context(history, with_context=True, background_spans=spans)
    assert len(spans) == 2 and spans[0][0] == spans[1][0] == 1
    assert messages == plain_context(history, with_context=True)
    tool = dict(role='tool', tool_call_id='t', content=quote)
    messages.append(deepcopy(tool))
    Agent._resume_context(messages, spans)
    expected = plain_context([history[0], dict(history[1], context='桌上有花。'),
                              dict(history[2], context='')], with_context=True)
    assert messages == expected + [tool]
    with pytest.raises(ValueError, match='背景区间'):
        Agent._resume_context(messages, [[2, len('引用：'), len(quote), len(quote)]])
    assert messages == expected + [tool]


def test_corrections_do_not_displace_standalone_denials():
    denied = [f'd{i}' for i in range(DENIED_LIMIT)]
    chain = [f'v{i}' for i in range(DENIED_LIMIT + 2)]
    rows = [pref(mid, reason='不对') for mid in denied]
    rows += [pref(mid, chain[i - 1] if i else '', '更正' if mid != chain[-1] else '')
             for i, mid in enumerate(chain)]
    chosen, past = select_for_prompt(rows, '写周报')
    assert [m.id for m in chosen] == chain[-1:]
    assert [m.id for m in past] == denied + chain[-1-DENIED_LIMIT:-1]

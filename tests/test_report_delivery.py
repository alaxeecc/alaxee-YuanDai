"""离线报告交付回归。python -I -B tests/test_report_delivery.py <不存在的证据目录>。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import zipfile
from xml.etree import ElementTree

import pytest


REPORT = '交付/盘点.docx'
SOURCE = '项目,日期,站点,入库,领用\n苔原书车,2026-11-04,柳湾,137,42\n苔原书车,2026-11-04,南岬,86,31\n'
NOTE = '盘点由甲组负责。退货 7 本已剔除，不能再扣。'
GOAL = '读入库.csv 和说明.txt，按站点整理一份 Word 盘点报告，算出总入库、总领用和结余，交付到交付/盘点.docx。'
BEFORE_WRITE = {'before_write', 'unowned'}
RETRY = BEFORE_WRITE | {'retry', 'changed', 'swapped'}
CRASHES = RETRY | {'after_read', 'before_ack', 'after_ack'}
SUCCESS = {'normal', 'after_read', 'before_ack', 'after_ack', 'retry', 'before_write'}
WITHDRAWN = {'withdraw', 'packing'}
CASES = ('normal', 'after_read', 'before_ack', 'after_ack', 'retry', 'withdraw', 'packing', 'write_error',
         'changed', 'before_write', 'swapped', 'checkpoint_error', 'unowned')


def _tool(cid, name, **arguments):
    return {'id': cid, 'name': name, 'arguments': arguments}


def _observe_publish(after):
    # 记录真实的目录项变更，写入失败不计数。旧版直接调用 Path.replace。
    from yuandai import doc_writer
    owner, name = (doc_writer, 'publish_file') if hasattr(doc_writer, 'publish_file') else (Path, 'replace')
    original = getattr(owner, name)

    def observe(src, dst, *args, **kwargs):
        result = original(src, dst, *args, **kwargs)
        if Path(dst).suffix in ('.docx', '.xlsx'):
            after(Path(dst))
        return result

    setattr(owner, name, observe)


def _run(root, case, phase):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.memory_acceptance import isolate
    violations = isolate(root)
    from yuandai.agent import Agent
    from yuandai.api.files import cards
    from yuandai.config import Settings
    from yuandai.memory import FileMemoryService
    from yuandai.models import MockLLM
    from yuandai.tasks import TaskStore, check_sequence
    from yuandai.tools import ToolRegistry

    work = root / 'work'
    target = work / REPORT
    if phase == 'start':
        work.mkdir()
        (work / '入库.csv').write_text(SOURCE, encoding='utf8')
        (work / '说明.txt').write_text(NOTE, encoding='utf8')
        if case == 'write_error':
            target.parent.write_text('这里是文件，不能创建子目录', encoding='utf8')
    settings = Settings(working_dir=work, data_dir=root / 'data', max_steps=8)
    store = TaskStore(settings.data_dir / 'tasks')
    stop, release, finished = threading.Event(), threading.Event(), threading.Event()

    class ReportModel(MockLLM):
        """只从产品读回的两份资料生成正文。故意让模型在工具出错后仍声称完成。"""
        def chat(self, messages, tools=None, **kwargs):
            seen = {m['tool_call_id']: m['content'] for m in messages if m['role'] == 'tool'}
            calls = []
            if 'rows' not in seen:
                calls = [_tool('rows', 'read_file', path='入库.csv')]
            elif 'note' not in seen:
                calls = [_tool('note', 'read_file', path='说明.txt')]
            elif 'doc' not in seen or (case in RETRY and 'again' not in seen):
                lines = [line.split('│ ', 1)[1] for line in seen['rows'].splitlines() if '│ ' in line]
                rows = [line.split(',') for line in lines[1:]]
                incoming = sum(int(row[3]) for row in rows)
                used = sum(int(row[4]) for row in rows)
                note = seen['note'].split('│ ', 1)[1].splitlines()[0]
                report = [f'# {rows[0][0]}盘点报告', rows[0][1], note]
                report += [f'{site}入库 {n} 本，领用 {m} 本。' for _, _, site, n, m in rows]
                report += [f'总入库 {incoming} 本，总领用 {used} 本，结余 {incoming - used} 本。']
                if case == 'withdraw':
                    calls.append(_tool('last_read', 'read_file', path='说明.txt'))
                path = './' + REPORT if case == 'unowned' and 'doc' in seen else REPORT
                calls.append(_tool('again' if 'doc' in seen else 'doc', 'make_document',
                                   path=path, content='\n\n'.join(report), overwrite='doc' in seen))
            self.script.append({'role': 'assistant', 'content': '' if calls else '盘点报告已生成并交付。',
                                'tool_calls': calls})
            return super().chat(messages, tools, **kwargs)

    tools = ToolRegistry(settings)
    agent = Agent(settings, ReportModel([]), tools, FileMemoryService(settings.memory_file), tasks=store)
    agent.progress = lambda _: None
    agent.verify_llm = MockLLM([{'role': 'assistant', 'content': '{"verdict":"pass","problems":[]}'}] * 3)

    if phase == 'restart':
        previous = json.loads((root / 'result.json').read_bytes())
        tid = previous['task']
        assert not store.recover() and not store.recover_stuck(0)
        assert store.meta(tid)['status'] == previous['status']
        with pytest.raises(ValueError):
            agent.resume(tid)
        assert [e['type'] for e in store.events(tid)] == previous['events'] and not violations
        (root / 'restart.json').write_text(json.dumps({'pid': os.getpid(), 'status': previous['status']}))
        return

    def crash():
        assert not violations, violations
        os._exit(86)  # 跳过清理和所有 finally，下一进程只能使用已落盘的任务记录

    def step(record):
        if (case in BEFORE_WRITE and phase == 'start' and record.kind == 'tool_call'
                and record.data['name'] == 'make_document'):
            crash()
        if record.kind != 'tool_result':
            return
        cid = record.data['id']
        if cid == 'last_read':
            stop.set()
        if phase == 'start' and ((case == 'after_read' and cid == 'note') or
                                 (case in {'after_ack', 'swapped'} and cid == 'doc')):
            crash()

    # 观测真正的发布操作，重写同名文件也要计数。只在隔离子进程安装。
    def observe(dst):
        if dst == target:
            with (root / 'writes.log').open('a', encoding='utf8') as log:
                log.write(f'{phase}\n')
            if phase == 'start' and case in {'before_ack', 'retry', 'changed'}:
                crash()

    _observe_publish(observe)
    if case == 'checkpoint_error':
        from yuandai import tasks
        atomic = tasks._write_atomic

        def refuse(path, data):
            if path.name == 'checkpoint.json' and any(
                tc['function']['name'] == 'make_document' for m in data['messages'] for tc in m.get('tool_calls') or []
            ):
                (root / 'checkpoint-fault.txt').write_text('injected', encoding='utf8')
                raise OSError('合成故障：写入交付检查点失败')
            return atomic(path, data)

        tasks._write_atomic = refuse
    if case == 'packing':
        write = zipfile.ZipFile.writestr
        call = tools.call

        def pause(z, *a, **kw):
            if not stop.is_set():
                stop.set()
                assert release.wait(10)
            return write(z, *a, **kw)

        def track(name, args):
            try:
                return call(name, args)
            finally:
                if name == 'make_document':
                    finished.set()

        zipfile.ZipFile.writestr = pause
        tools.call = track

    if phase == 'start':
        result = agent.chat(GOAL, on_step=step, should_stop=stop.is_set)
    else:
        meta, = store.list()
        tid = meta['task_id']
        assert meta['status'] == 'running' and meta['pid'] != os.getpid()
        assert store.recover() == [tid] and store.recover() == []
        result = agent.resume(tid, on_step=step)
        assert result.task_id == tid
    tid = result.task_id
    if case in WITHDRAWN:
        assert stop.is_set() and result.status == 'stopped'
        store.dismiss(tid)
        release.set()
        if case == 'packing':
            assert finished.wait(10)
    events = store.events(tid)
    assert not check_sequence(events) and not violations, (events[-1]['type'], violations)
    meta = store.meta(tid)
    assert meta['answer'] == result.answer and (case in WITHDRAWN or result.status == meta['status'])
    summary = dict(task=tid, pid=os.getpid(), status=meta['status'], ok=result.ok, answer=result.answer,
                   cards=cards(result.files), history=agent.history[-1].get('files', []),
                   verdict=(meta.get('verification') or {}).get('verdict'),
                   checks=[e['data']['verdict'] for e in events if e['type'] == 'verification.finished'],
                   delivery=[e['data']['outcome'] for e in events if e['type'] == 'cap.document_delivery'],
                   runs=meta['runs'], events=[e['type'] for e in events], violations=violations)
    (root / 'result.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf8')


def _exercise(root, case):
    root.mkdir()
    start = time.monotonic()
    target = root / 'work' / REPORT
    phases = ['start', 'resume'] if case in CRASHES else ['start']
    if case in WITHDRAWN or case in SUCCESS:
        phases.append('restart')
    for phase in phases:
        cmd = [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()), str(root), case, phase]
        r = subprocess.run(cmd, cwd=root, capture_output=True, timeout=60,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        (root / (phase + '.log')).write_bytes(r.stdout + r.stderr)
        crash = phase == 'start' and case in CRASHES
        assert r.returncode == (86 if crash else 0), (r.stdout + r.stderr).decode('utf8', 'replace')[-1500:]
        if crash:
            cp, = (root / 'data/tasks').glob('*/checkpoint.json')
            snap = cp.read_bytes()
            (root / 'at-crash.json').write_bytes(snap)
            last = json.loads(snap)['messages'][-1]
            assert (last['role'] == 'tool') == (case in {'after_read', 'after_ack', 'swapped'})
            assert target.is_file() == (case not in BEFORE_WRITE and case != 'after_read')
            events = [json.loads(s) for s in cp.with_name('events.jsonl').read_bytes().splitlines()]
            finished = [e for e in events if e['type'] == 'tool.finished' and e['data']['name'] == 'make_document']
            assert len(finished) == int(case in {'after_ack', 'swapped'})
            if case == 'unowned':
                # 工具未返回，重开前同名位置出现别人的文件。即使重试换了路径写法也不能覆盖。
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(b'outside this task')
            if case == 'changed':
                target.write_bytes(b'changed outside this task')
            if case == 'swapped':
                # 改成仍能正常打开的 Word，保留另一份原始字节校对，不能只验扩展名或可读性。
                with zipfile.ZipFile(target) as z:
                    parts = [(n, z.read(n)) for n in z.namelist()]
                with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
                    for name, body in parts:
                        z.writestr(name, body.replace(b'150', b'149') if name == 'word/document.xml' else body)
                (root / 'external.docx').write_bytes(target.read_bytes())
    d = json.loads((root / 'result.json').read_bytes())
    if 'restart' in phases:
        d['restart'] = json.loads((root / 'restart.json').read_bytes())['status']
    writes = root / 'writes.log'
    d.update(seconds=round(time.monotonic() - start, 3),
             writes=writes.read_text().splitlines() if writes.exists() else [],
             files=[f.relative_to(root / 'work').as_posix() for f in (root / 'work').rglob('*')
                    if f.is_file() and f.name not in {'入库.csv', '说明.txt', '交付'}])
    if target.is_file() and zipfile.is_zipfile(target):
        with zipfile.ZipFile(target) as z:
            assert z.testzip() is None
            doc = ElementTree.fromstring(z.read('word/document.xml'))
            d['paragraphs'] = [''.join(p.itertext()) for p in doc.findall('.//{*}p')]
    return d


def _check(root, case, d):
    target = root / 'work' / REPORT
    assert d['runs'] == 1 + int(case in CRASHES)
    if case in WITHDRAWN or case in SUCCESS:
        assert d['restart'] == d['status']
    if case in SUCCESS:
        assert d['status'] == 'completed' and d['ok'] and d['events'].count('task.completed') == 1
        assert d['files'] == [REPORT] and len(d['writes']) == 1
        assert [c['path'] for c in d['cards']] == d['history'] == [str(target)]
        assert d['paragraphs'] == ['苔原书车盘点报告', '2026-11-04', NOTE,
                                   '柳湾入库 137 本，领用 42 本。', '南岬入库 86 本，领用 31 本。',
                                   '总入库 223 本，总领用 73 本，结余 150 本。']
        assert d['verdict'] == 'pass' and d['checks'] == ['pass']
    else:
        assert not d['ok'] and not d['cards'] and not d['history'] and 'task.completed' not in d['events']
        if case == 'unowned':
            assert target.read_bytes() == b'outside this task' and not d['writes']
            assert '结果不明' in d['answer'] and '未自动覆盖' in d['answer']
        elif case == 'changed':
            assert target.read_bytes() == b'changed outside this task' and d['writes'] == ['start']
        elif case == 'swapped':
            assert target.read_bytes() == (root / 'external.docx').read_bytes() and d['writes'] == ['start']
            assert '结余 149 本' in d['paragraphs'][-1]
        else:
            assert not d['files'] and not d['writes']
        if case in WITHDRAWN:
            assert d['status'] == 'dismissed' and d['events'][-1] == 'task.dismissed'
        else:
            assert d['status'] == 'failed' and '盘点.docx' in d['answer'] and '已生成并交付' not in d['answer']
            assert d['verdict'] == 'fail' and d['checks'] == ['fail'] and d['delivery'] == ['failed']
            if case == 'write_error':
                assert target.parent.read_text(encoding='utf8') == '这里是文件，不能创建子目录'
                assert '文件夹' in d['answer']
            if case == 'checkpoint_error':
                assert (root / 'checkpoint-fault.txt').is_file() and '检查点保存失败' in d['answer']


@pytest.mark.parametrize('case', CASES)
def test_report_delivery(tmp_path, case):
    root = (tmp_path / case).resolve()
    _check(root, case, _exercise(root, case))


ACKED = {'moved', 'legacy', 'deleted'}
PUBLISHED = ACKED | {'deleted_before_ack'}
STAGE_RESUME = {'stage_resume', 'stage_resume_late'}
PREPARED = {'prepared', 'prepared_conflict', 'staged_changed'} | STAGE_RESUME
STAGE_OVERWRITE = {'stage_overwrite', 'stage_copy', 'stage_withdraw', 'stage_withdraw_edit'}
STAGE_CASES = ('stage_new', 'stage_overwrite', 'stage_copy', 'stage_edit', 'stage_withdraw',
               'stage_withdraw_edit', 'stage_resume', 'stage_resume_late', 'stage_reused')
INTERRUPTED = PUBLISHED | PREPARED | {'reused_id'}
EDGES = ('moved', 'legacy', 'reused_id', 'race', 'overwrite', 'save_as', 'independent',
         'prepared', 'deleted', 'prepared_conflict', 'withdraw_after_save', 'deleted_before_ack', 'staged_changed')


def _edge_worker(root, case, ext, phase):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts.memory_acceptance import isolate
    violations = isolate(root)
    from yuandai import tasks
    from yuandai.agent import Agent
    from yuandai.api.files import cards
    from yuandai.config import Settings
    from yuandai.documents import extract
    from yuandai.memory import FileMemoryService
    from yuandai.models import MockLLM, parse_tool_call
    from yuandai.tools import ToolRegistry

    first = phase == 'start'
    work = root / ('B' if case == 'moved' and not first else 'A')
    name, other = f'sub/a.{ext}', f'sub/b.{ext}'
    target = work / name
    settings = Settings(working_dir=work, data_dir=root / 'data', max_steps=6)
    store = tasks.TaskStore(settings.data_dir / 'tasks')
    stop = threading.Event()
    content = '站点,入库,领用,结余\n柳湾,137,42,95\n南岬,86,31,55\n合计,223,73,150'

    def make(path, overwrite=False, text=content):
        return _tool('doc' if first and path == name else 'retry', 'make_document',
                     path=path, overwrite=overwrite, content=text)

    calls = [make(name if first else './' + name, not first or case == 'overwrite' or case in STAGE_OVERWRITE)]
    if first and case == 'reused_id':
        # 模拟两次独立模型响应都没有 id，由正式解析器分别补 call_0。
        calls = [parse_tool_call({'function': {'name': c['name'], 'arguments': c['arguments']}}, 0)
                 for c in [_tool('', 'read_file', path='入库.csv'), calls[0]]]
    if case in {'save_as', 'independent'}:
        calls.append(make(other, text=content if case == 'save_as' else content.replace('柳湾', '北站')))
    script = [{'tool_calls': [call], 'content': ''} for call in calls] + [{'content': '已生成报告。'}]
    agent = Agent(settings, MockLLM(script), ToolRegistry(settings),
                  FileMemoryService(settings.memory_file), tasks=store)
    agent.verify_llm = MockLLM([{'content': '{"verdict":"pass","problems":[]}'}])

    def crash():
        assert not violations, violations
        os._exit(86)

    def step(record):
        if first and record.data.get('name') == 'make_document':
            if case == 'reused_id' and record.kind == 'tool_call':
                crash()
            if case in ACKED and record.kind == 'tool_result':
                crash()

    probe = root / 'stage.json'

    def wrote(dst):
        with (root / 'writes.log').open('a', encoding='utf8') as log:
            log.write(dst.relative_to(root).as_posix() + '\n')
        if case == 'stage_reused':
            # 成功改名后，另一个文件占用已空出的临时文件名。
            tmp = dst.with_name(json.loads(probe.read_bytes())['staged'])
            with tmp.open('xb') as other_file:
                other_file.write(b'other')
        if first and case == 'deleted_before_ack':
            crash()

    _observe_publish(wrote)
    atomic = tasks._write_atomic

    def change_stage(proof):
        tmp = target.with_name(proof['staged'])
        original = tmp.read_bytes()
        assert hashlib.sha256(original).hexdigest() == proof['digest']
        if case in {'stage_edit', 'stage_withdraw_edit'}:
            tmp.write_bytes(b'x' * len(original))
        elif case != 'stage_reused':
            tmp.rename(root / 'original.bin')
            tmp.write_bytes(original if case in {'stage_copy', 'stage_resume'} else b'other')
        probe.write_text(json.dumps(dict(**proof, current=tmp.stat().st_ino)), encoding='utf8')
        if case in {'stage_withdraw', 'stage_withdraw_edit'}:
            stop.set()

    if not first and case == 'stage_resume_late':
        resolve = agent.tools._resolve

        def resolve_and_swap(path, write=False):
            dst = resolve(path, write=write)
            if write and dst == target and not probe.exists():
                # 续办已初步核对原件，写权限检查返回时临时名才易主。
                proof, = json.loads((root / 'at-crash.json').read_bytes())['document_proofs'].values()
                change_stage(proof)
            return dst

        agent.tools._resolve = resolve_and_swap

    def save(path, data):
        atomic(path, data)
        if path.name != 'checkpoint.json' or not data.get('document_proofs'):
            return
        if first and case in PREPARED:
            crash()  # 摘要已经持久化，尚未提交目标文件。
        if case in STAGE_CASES and case != 'stage_resume_late' and not probe.exists():
            proof, = data['document_proofs'].values()
            change_stage(proof)
        if first:
            if case == 'race' and not target.exists():
                target.write_bytes(b'external')
            if case == 'withdraw_after_save':
                stop.set()

    tasks._write_atomic = save
    if first:
        result = agent.chat('生成盘点报告，若重名请另存。', on_step=step, should_stop=stop.is_set)
    else:
        tid, = store.recover()
        result = agent.resume(tid, on_step=step)
        assert result.task_id == tid
    tid = result.task_id
    meta, = store.list()
    events = store.events(tid)
    assert not violations and not tasks.check_sequence(events)
    assert result.status == meta['status'] and meta['runs'] == (1 if first else 2)
    summary = dict(status=result.status, ok=result.ok, answer=result.answer, runs=meta['runs'],
                   events=[e['type'] for e in events], cards=[c['path'] for c in cards(result.files)],
                   history=agent.history[-1].get('files', []), text=[extract(Path(f)).text for f in result.files])
    (root / 'result.json').write_text(json.dumps(summary, ensure_ascii=False), encoding='utf8')


def _edge(root, case, ext):
    root.mkdir(parents=True)
    a, b = [root / 'A/sub' / f'{n}.{ext}' for n in ('a', 'b')]
    moved = root / 'B/sub' / a.name
    a.parent.mkdir(parents=True)
    (root / 'A/入库.csv').write_text(SOURCE, encoding='utf8')
    if case in {'overwrite', 'save_as', 'independent'} or case in STAGE_OVERWRITE:
        a.write_bytes(b'external')
    for phase in (['start', 'resume'] if case in INTERRUPTED else ['start']):
        cmd = [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
               str(root), case, ext, phase]
        r = subprocess.run(cmd, cwd=root, capture_output=True, timeout=60,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        crash = phase == 'start' and case in INTERRUPTED
        assert r.returncode == (86 if crash else 0), r.stderr.decode('utf8', 'replace')[-1000:]
        if not crash:
            continue
        cp, = (root / 'data/tasks').glob('*/checkpoint.json')
        (root / 'at-crash.json').write_bytes(cp.read_bytes())
        data = json.loads(cp.read_bytes())
        assert a.exists() == (case in PUBLISHED)
        assert (data['messages'][-1]['role'] == 'tool') == (case in ACKED)
        if case == 'legacy':
            data.pop('document_proofs')
            cp.write_text(json.dumps(data), encoding='utf8')
        if case == 'moved':
            moved.parent.mkdir(parents=True)
            moved.write_bytes(b'user B')
        if case in {'deleted', 'deleted_before_ack'}:
            a.unlink()
        elif case == 'staged_changed':
            tmp, = a.parent.glob('*.tmp')
            tmp.write_bytes(b'x' * tmp.stat().st_size)
        elif case != 'prepared' and case not in STAGE_RESUME:
            a.write_bytes(b'user A')
        if case in PREPARED:
            assert data['document_proofs'] and len(list(a.parent.glob('*.tmp'))) == 1
    d = json.loads((root / 'result.json').read_bytes())
    writes = root / 'writes.log'
    d['writes'] = writes.read_text().splitlines() if writes.exists() else []
    d['files'] = {f.relative_to(root).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
                  for f in root.glob('*/sub/*') if f.is_file()}
    (root / 'observed.json').write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding='utf8')
    return d


def _check_edge(root, case, ext, d):
    a, b = [root / 'A/sub' / f'{n}.{ext}' for n in ('a', 'b')]
    if case == 'moved':
        assert (root / 'B/sub' / a.name).read_bytes() == b'user B'
    if case in {'moved', 'legacy', 'reused_id', 'prepared_conflict'}:
        assert a.read_bytes() == b'user A'
    if case in {'save_as', 'independent', 'race'}:
        assert a.read_bytes() == b'external'
    if case == 'reused_id':
        assert 'tool.unknown_outcome' in d['events']
    if case == 'staged_changed':
        tmp, = a.parent.glob('*.tmp')
        assert not a.exists() and tmp.read_bytes() == b'x' * tmp.stat().st_size
    success = case in {'prepared', 'overwrite', 'save_as'}
    expected = b if case == 'save_as' else a
    assert d['ok'] == success
    if success:
        assert d['status'] == 'completed' and d['events'].count('task.completed') == 1
        assert d['cards'] == d['history'] == [str(expected)]
        assert d['writes'] == [expected.relative_to(root).as_posix()]
        assert all(word in d['text'][0] for word in ['柳湾', '南岬', '223', '73', '150'])
        assert len(d['files']) == (2 if case == 'save_as' else 1)
    else:
        assert d['status'] == ('stopped' if case == 'withdraw_after_save' else 'failed')
        assert not d['cards'] and not d['history'] and 'task.completed' not in d['events']
        written = a if case in PUBLISHED else b if case == 'independent' else None
        assert d['writes'] == ([written.relative_to(root).as_posix()] if written else [])
        expected_counts = {'withdraw_after_save': 0, 'deleted': 0, 'deleted_before_ack': 0,
                           'moved': 2, 'prepared_conflict': 2, 'independent': 2}
        assert len(d['files']) == expected_counts.get(case, 1)


@pytest.mark.parametrize('ext', ['docx', 'xlsx'])
@pytest.mark.parametrize('case', EDGES)
def test_report_boundaries(tmp_path, case, ext):
    root = (tmp_path / f'{case}-{ext}').resolve()
    _check_edge(root, case, ext, _edge(root, case, ext))


@pytest.mark.parametrize('ext', ['docx', 'xlsx'])
@pytest.mark.parametrize('case', STAGE_CASES)
def test_report_staging(tmp_path, case, ext):
    root = (tmp_path / f'{case}-{ext}').resolve()
    d = _edge(root, case, ext)
    target = root / 'A/sub' / f'a.{ext}'
    proof = json.loads((root / 'stage.json').read_bytes())
    tmp = target.with_name(proof['staged'])
    if case == 'stage_reused':
        assert d['ok'] and d['status'] == 'completed' and d['writes'] == [f'A/sub/a.{ext}']
        assert d['cards'] == d['history'] == [str(target)]
        assert hashlib.sha256(target.read_bytes()).hexdigest() == proof['digest']
        assert tmp.read_bytes() == b'other' and len(d['files']) == 2
        return
    if case in STAGE_OVERWRITE:
        assert target.read_bytes() == b'external'
    else:
        assert not target.exists()
    assert not d['writes'] and not d['ok'] and not d['cards'] and not d['history']
    assert 'task.completed' not in d['events']
    withdrawn = case in {'stage_withdraw', 'stage_withdraw_edit'}
    assert d['status'] == ('stopped' if withdrawn else 'failed')
    assert tmp.stat().st_ino == proof['current']
    if case in {'stage_edit', 'stage_withdraw_edit'}:
        assert proof['current'] == proof['identity'][1] and tmp.read_bytes() == b'x' * proof['size']
    else:
        original = (root / 'original.bin').read_bytes()
        assert proof['current'] != proof['identity'][1]
        assert hashlib.sha256(original).hexdigest() == proof['digest']
        assert tmp.read_bytes() == (original if case in {'stage_copy', 'stage_resume'} else b'other')
    assert len(d['files']) == 1 + int(case in STAGE_OVERWRITE)


@pytest.mark.parametrize('link', ['hardlink', 'symlink'])
def test_report_staged_link(tmp_path, link):
    """即使文件内容与身份仍相同，临时路径变成链接也不能继续发布或清理。"""
    from yuandai import doc_writer
    from yuandai.pulse import Pulse, bind

    target, other = tmp_path / 'a.docx', tmp_path / 'other'
    target.write_bytes(b'original')
    pulse = Pulse()

    def link_then_publish(tmp, path, proof):
        try:
            if link == 'hardlink':
                other.hardlink_to(tmp)
            else:
                tmp.rename(other)
                tmp.symlink_to(other)
        except (OSError, NotImplementedError):
            pytest.skip(f'当前环境无法创建 {link}')
        assert tmp.samefile(other)
        doc_writer.publish_file(tmp, path, True, proof)

    pulse.publish_document = link_then_publish
    with pytest.raises(OSError, match='临时文档已变化'):
        bind(pulse, lambda: doc_writer.make(target, '# 盘点', overwrite=True))()
    tmp, = tmp_path.glob('*.tmp')
    assert tmp.samefile(other) and target.read_bytes() == b'original'
    with zipfile.ZipFile(other) as z:
        assert z.testzip() is None


if __name__ == '__main__':
    out = Path(sys.argv[1]).resolve()
    if len(sys.argv) == 5:
        _edge_worker(out, *sys.argv[2:])
    elif len(sys.argv) == 4:
        _run(out, *sys.argv[2:])
    else:
        out.mkdir(parents=True)
        results = {}
        for name in CASES:
            directory = out / name
            row = results[name] = _exercise(directory, name)
            try:
                _check(directory, name, row)
                row['pass'] = True
            except AssertionError:
                row['pass'] = False
            print(name, row['pass'], row['status'], row['writes'], len(row['cards']), row['seconds'], flush=True)
            (out / 'summary.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf8')
        sys.exit(0 if all(r['pass'] for r in results.values()) else 1)

"""离线报告交付回归。python -I -B tests/test_report_delivery.py <不存在的证据目录>。"""
from __future__ import annotations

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
    replace = Path.replace

    def observe(src, dst):
        result = replace(src, dst)
        if Path(dst) == target:
            with (root / 'writes.log').open('a', encoding='utf8') as log:
                log.write(f'{phase}\n')
            if phase == 'start' and case in {'before_ack', 'retry', 'changed'}:
                crash()
        return result

    Path.replace = observe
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


if __name__ == '__main__':
    out = Path(sys.argv[1]).resolve()
    if len(sys.argv) == 4:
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

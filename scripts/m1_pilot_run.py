"""P1 独立入口。默认只做断网预检；未核实的计费条件不能通过参数或环境变量自我批准。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import sysconfig
import tempfile
import time
from typing import Protocol

ROOT = Path(__file__).resolve().parents[1]
LEDGER_DIR = ROOT / 'tmp_m1_p1_ledger'


class Billing(Protocol):
    """只由已审核的服务条款及逐次账单适配器提供；本地估值、月预算和余额差不能实现该契约。"""
    tariff_digest: str
    worst_micro_yuan: int

    def input_ceiling(self, seq: int, body: bytes) -> int: ...
    def confirmed_charge(self, seq: int, receipt) -> tuple[str, int] | None:
        """须从独立实扣凭据取得（响应编号摘要，人民币微元）；不能从用量估算。"""
        ...


# 只有核实事前计费上界和逐次核销来源后，才能接入具体适配器。没有用户可翻转的放行开关。
VERIFIED_BILLING: Billing | None = None


def preflight() -> tuple[list[list[dict]], dict]:
    from scripts import m1_pilot_cases as fixtures, m1_pilot_pair as pair
    messages = fixtures.frozen_messages()
    bodies = [hashlib.sha256(pair.request(seq, row).content).hexdigest()
              for seq, row in enumerate(messages[:2], 1)]
    return messages, dict(messages=len(messages), first_pair=bodies, controls=fixtures.controls())


def _one(client, req, seq, messages, first):
    """不取账号余额或模型列表；只接受原始 URL 上单条有界的非流式回执。"""
    import httpx
    from scripts import m1_pilot_budget as budget, m1_pilot_pair as pair
    from yuandai.turn_semantics import TIMEOUT
    expected = pair.request(seq, messages)
    if (req.url != expected.url or req.method != expected.method or req.content != expected.content
            or not req.headers.get('Authorization') or req.headers.get('host') != expected.headers['host']
            or set(req.headers) != set(expected.headers) | {'authorization'}):
        raise budget.Halt('发送前请求核对失败')
    start = time.monotonic()
    response = client.send(req, stream=True, follow_redirects=False)
    try:
        if response.status_code != 200 or response.history or response.headers.get('content-encoding', 'identity') != 'identity':
            raise budget.Halt('状态、重定向或压缩异常')
        body = bytearray()
        for chunk in response.iter_bytes():
            if time.monotonic() - start >= TIMEOUT or len(body) + len(chunk) > 16384:
                raise budget.Halt('等待或大小超限')
            body.extend(chunk)
    finally:
        response.close()
    elapsed = time.monotonic() - start
    if elapsed >= TIMEOUT:
        raise budget.Halt('迟到结果不采纳')
    bounded = httpx.Response(200, content=bytes(body), request=response.request)
    receipt = pair.verify(seq, messages, bounded, first)
    return receipt, round(elapsed * 1000)


def _replay(seq, messages, receipt):
    """把已核验标签按冻结原句交回正式裁决，避免只检查分类 JSON 而漏掉生效或恢复错误。"""
    from scripts import m1_pilot_budget as budget, m1_pilot_cases as fixtures
    from yuandai.turn_semantics import Reader
    case = fixtures.cases()[seq]  # 0 为明确要求，1、2 才是首段的候选轮
    def read(actual):
        if actual != messages:
            raise budget.Halt('回放输入漂移')
        sentence, = json.loads(actual[1]['content'])['sentences']
        hints = [dict(dimension='depth', value='expand', sentence=1, quote=sentence['text'])] if receipt.expanded else []
        return json.dumps({'hints': hints})
    a = case.decision()
    b = case.decision(Reader(read))
    expected = ('applied', 0, 'exception') if seq == 1 else ('abstained', 100, 'requirement')
    if (a.limit != 100 or not a.reviewable or b.reviewable or b.failure
            or (b.semantic, b.limit, b.decisions[0].use) != expected):
        raise budget.Halt('首段未放宽、未恢复或复盘资格异常')
    return b.semantic


def _execute(directory: Path, messages, billing: Billing, transport, *, authorize=None) -> list[dict]:
    """一次性首段。测试只用内存传输；真实传输只允许经审核的计费适配器和固定账本。"""
    import httpx
    from scripts import m1_pilot_access as access, m1_pilot_budget as budget, m1_pilot_pair as pair
    from yuandai.turn_semantics import TIMEOUT
    if transport is None:
        if (VERIFIED_BILLING is None or billing is not VERIFIED_BILLING or directory != LEDGER_DIR
                or authorize is None):
            raise budget.Halt('真实请求缺少已核实的计费与核销依据')
    elif type(transport) is not httpx.MockTransport:
        raise budget.Halt('未知传输方式')
    pin = pair.binding(messages[:2], billing.tariff_digest)
    ceilings = [billing.input_ceiling(i, pair.request(i, row).content) for i, row in enumerate(messages[:2], 1)]
    worst = billing.worst_micro_yuan
    if (any(type(n) is not int or not 0 < n <= budget.MAX_INPUT for n in ceilings)
            or type(worst) is not int or not 0 < worst * 2 <= budget.CAP):
        raise budget.Halt('首段输入或费用上界不可用')
    path = directory / 'usage.sqlite3'
    results = []
    first = None
    sign = authorize if authorize is not None else access.first_pair_access
    with sign(messages[:2]) as requests:
        directory.mkdir(exist_ok=False)  # 已运行或中断后，不自动创建第二本账或重发
        budget.initialize(path, [budget.digest(m) for m in messages], pin, worst)
        try:
            with httpx.Client(transport=transport, trust_env=False, timeout=TIMEOUT, follow_redirects=False) as client:
                for seq, req in enumerate(requests, 1):
                    if (pair.binding(messages[:2], billing.tariff_digest) != pin or billing.worst_micro_yuan != worst
                            or billing.input_ceiling(seq, req.content) != ceilings[seq - 1]):
                        raise budget.Halt('请求绑定或计费条件变化')
                    if budget.reserve(path, pin, messages[seq-1], ceilings[seq-1]) != seq:
                        raise budget.Halt('预留顺序异常')
                    receipt, elapsed = _one(client, req, seq, messages[seq-1], first)
                    req.headers.pop('Authorization', None)
                    budget.note_response(path, seq, receipt.response_digest)
                    decision = _replay(seq, messages[seq-1], receipt)
                    bill = billing.confirmed_charge(seq, receipt)
                    if bill is None:
                        raise budget.Halt('没有匹配的实扣凭据')
                    bill_digest, charge = bill
                    budget.settle(path, seq, charge=charge, inputs=receipt.inputs, outputs=receipt.outputs,
                                  passed=True, bill_digest=bill_digest)
                    results.append(dict(seq=seq, semantic=decision, inputs=receipt.inputs, outputs=receipt.outputs,
                                        elapsed_ms=elapsed, micro_yuan=charge))
                    first = receipt
        except (Exception, KeyboardInterrupt):
            budget.stop(path)
            raise budget.Halt('首段已停，未确认费用保留预留，不重发') from None
    return results


def _main() -> int:
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        print('需要独立进程：python -I -S -B -X utf8 scripts/m1_pilot_run.py')
        return 2
    if sys.argv[1:] not in ([], ['--first'], ['--status']):
        print('不接受自定义地址、输入、价格、文件或凭据参数。')
        return 2
    sys.path.insert(0, str(ROOT))
    if sys.argv[1:] == ['--status']:
        from scripts import m1_pilot_budget as budget
        if not LEDGER_DIR.exists():
            print('本工作区无 P1 付费账本。未联网，不代表服务端余额。')
            return 0
        path = LEDGER_DIR / 'usage.sqlite3'
        if path.is_symlink() or path.resolve() != path:
            raise budget.Halt('账本路径异常')
        print(json.dumps(budget.checkup(path), ensure_ascii=False))
        return 0
    if sys.argv[1:] == ['--first']:
        if VERIFIED_BILLING is None:
            print('P1 未发送：事前计费上界及逐次核销依据未核实。无需提供密钥。')
            return 3
        from scripts import m1_pilot_access as access
        try:
            with access.pair_authorizer() as authorize:
                return _isolated(authorize)
        except access.AccessUnavailable:
            print('P1 未发送：专用临时变量缺失或不可用。')
            return 3
    return _isolated(None)


def _isolated(authorize) -> int:
    for name in list(os.environ):
        if name.upper() not in ('SYSTEMROOT', 'SYSTEMDRIVE', 'WINDIR', 'LANG', 'LC_ALL'):
            del os.environ[name]
    sys.path.extend(dict.fromkeys(sysconfig.get_path(k) for k in ('purelib', 'platlib')))
    original = Path.cwd()
    with tempfile.TemporaryDirectory(prefix='tmp_m1check_', dir=ROOT) as tmp:
        root = Path(tmp).resolve()
        os.chdir(root)
        try:
            for name in ('HOME', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP', 'TMPDIR'):
                os.environ[name] = str(root)
            os.environ.update(YUANDAI_HOME=str(root/'home'), YUANDAI_BACKUP_DIR=str(root/'backup'), YUANDAI_NO_PY_HOOK='1')
            tempfile.tempdir = str(root)
            violations = []
            if authorize is None:
                from scripts.memory_acceptance import guard
                sys.addaudithook(guard(root, violations))
            messages, report = preflight()
            if violations:
                raise RuntimeError('离线边界异常')
            if authorize is None:
                print('P1 禁网预检；对照为规则和模拟策略，不是模型成绩。')
                print(json.dumps(report, ensure_ascii=False, indent=2))
                print('真实请求未启用；未创建付费账本。')
                return 0
            results = _execute(LEDGER_DIR, messages, VERIFIED_BILLING, None, authorize=authorize)
            print(json.dumps(results, ensure_ascii=False))
            print('首段已核销，等待复核。')
            return 0
        finally:
            os.chdir(original)


if __name__ == '__main__':
    try:
        code = _main()
    except (Exception, KeyboardInterrupt):
        print('P1 停止。检查本地账本；禁止自动重试。')
        code = 2
    sys.exit(code)

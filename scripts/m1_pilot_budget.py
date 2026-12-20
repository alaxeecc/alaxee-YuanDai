"""P1 唯一试验账本的离线组件。只做本地预留/核销，不发请求、读凭据或判断服务是否获准。"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

# 金额用整数微元；禁止把 0、浮点数或未知价格解释成无限额度。
CAP = 1_000_000
MAX_INPUT, MAX_OUTPUT = 1024, 384
COUNT = 12
MANIFEST = '245b7406d18c56a0761a248f439b0e7858629fc820ed03a04a6c984d49c9e0dd'


class Halt(RuntimeError):
    pass


def digest(messages: list[dict]) -> str:
    return hashlib.sha256(json.dumps(messages, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _valid(value, upper):
    return type(value) is int and 0 <= value <= upper


@contextmanager
def _transaction(path: Path):
    # 重启只能打开原账本；文件缺失、锁冲突、事务失败均直接抛错，不能获得预留。
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=rw', uri=True, timeout=0)) as db:
        db.execute('PRAGMA synchronous=FULL')
        with db:
            db.execute('BEGIN IMMEDIATE')
            yield db


def initialize(path: Path, hashes: list[str], binding: str, worst: int) -> None:
    """仅首次建账。binding 为获准服务、模型、代码和费率版本的联合摘要，worst 是核实后的单次全包上界。"""
    if (len(hashes) != COUNT or any(not re.fullmatch('[0-9a-f]{64}', h) for h in hashes)
            or hashlib.sha256(''.join(hashes).encode()).hexdigest() != MANIFEST):
        raise Halt('不是 P1 冻结的消息序列')
    if not re.fullmatch('[0-9a-f]{64}', binding) or not _valid(worst, CAP) or not worst:
        raise Halt('版本或费用上界不可用')
    path.touch(exist_ok=False)
    with _transaction(path) as db:
        db.execute('CREATE TABLE pilot (binding TEXT, worst INTEGER, stopped TEXT, reviewed INTEGER DEFAULT 0)')
        db.execute("INSERT INTO pilot (binding, worst, stopped) VALUES (?, ?, '')", (binding, worst))
        db.execute('CREATE TABLE calls (seq INTEGER PRIMARY KEY, digest TEXT UNIQUE, held INTEGER, paid INTEGER, '
                   'ceiling INTEGER, response_digest TEXT UNIQUE)')
        db.executemany('INSERT INTO calls (seq, digest) VALUES (?, ?)', enumerate(hashes, 1))


def _state(db):
    (binding, worst, stopped, reviewed), = db.execute('SELECT * FROM pilot')
    rows = db.execute('SELECT seq, digest, held, paid, ceiling FROM calls ORDER BY seq').fetchall()
    if (len(rows) != COUNT or hashlib.sha256(''.join(r[1] for r in rows).encode()).hexdigest() != MANIFEST
            or not _valid(worst, CAP) or not worst):
        raise Halt('账本不完整')
    n = paid = pending = 0
    for i, (seq, _, held, charge, ceiling) in enumerate(rows, 1):
        if seq != i or (held is None and (charge is not None or ceiling is not None)):
            raise Halt('账本顺序异常')
        if held is None:
            continue
        if held != worst or pending or i != n + 1 or not _valid(ceiling, MAX_INPUT) or not ceiling:
            raise Halt('预留异常')
        n += 1
        if charge is None:
            pending = held
        elif _valid(charge, held):
            paid += charge
        else:
            raise Halt('结算异常')
    if paid + pending > CAP or reviewed not in (0, 1) or (n > 2 and not reviewed) or (reviewed and n < 2):
        raise Halt('账本金额或首段复核异常')
    return binding, worst, stopped, n, paid, pending, bool(reviewed)


def checkup(path: Path) -> dict:
    with _transaction(path) as db:
        _, worst, stopped, n, paid, pending, reviewed = _state(db)
        pause = n == 2 and not reviewed
        # 仅列出已核销序号和金额；未明请求只有预留，不把它报成真实支出。
        settled = [dict(seq=seq, micro_yuan=charge) for seq, charge in
                   db.execute('SELECT seq, paid FROM calls WHERE paid IS NOT NULL ORDER BY seq')]
        return dict(attempts=n, paid=paid, pending=pending, remaining=CAP-paid-pending, stopped=stopped,
                    settled=settled, pending_seq=n if pending else None,
                    needs_review=pause and not pending and not stopped,
                    can_reserve=not (stopped or pending or pause or n >= COUNT or paid + worst > CAP))


def confirm_first_pair(path: Path, binding: str) -> None:
    """仅在调用方复核首段分类、恢复及实际账单后执行；未结算时不可放行。"""
    with _transaction(path) as db:
        pinned, _, stopped, n, _, pending, reviewed = _state(db)
        if binding != pinned or stopped or pending or n != 2 or reviewed:
            raise Halt('首段不满足复核条件')
        db.execute('UPDATE pilot SET reviewed=1')


def stop(path: Path) -> None:
    """超时、叫停、晚回执等未明请求保留全额预留，不能自行恢复。"""
    with _transaction(path) as db:
        _state(db)
        db.execute("UPDATE pilot SET stopped='主动停止或结果未明' WHERE stopped=''")


def reserve(path: Path, binding: str, messages: list[dict], input_ceiling: int) -> int:
    """唯一顺序、一次在途。提交预留后才返回序号；未知结果不能重放。"""
    with _transaction(path) as db:
        pinned, worst, stopped, n, paid, pending, reviewed = _state(db)
        if n == 2 and not reviewed:
            raise Halt('首段尚未复核')
        if stopped or pending or n == COUNT:
            raise Halt(stopped or ('有未核销预留' if pending else '次数用尽'))
        expected, = db.execute('SELECT digest FROM calls WHERE seq=?', (n+1,)).fetchone()
        if binding != pinned or digest(messages) != expected:
            reason = '运行版本或消息不符'
        elif not _valid(input_ceiling, MAX_INPUT) or not input_ceiling:
            reason = '输入上界未核实或超限'
        elif paid + pending + worst > CAP:
            reason = '超过整轮上限'
        else:
            db.execute('UPDATE calls SET held=?, ceiling=? WHERE seq=?', (worst, input_ceiling, n+1))
            return n+1
        db.execute('UPDATE pilot SET stopped=?', (reason,))
    raise Halt(reason)


def note_response(path: Path, seq: int, response_digest: str) -> None:
    """先绑定回执再核销。账单未明也保留定位依据，但不保存原始编号和响应。"""
    with _transaction(path) as db:
        _, _, stopped, n, _, pending, _ = _state(db)
        if stopped or not pending or type(seq) is not int or seq != n or not re.fullmatch('[a-f0-9]{64}', response_digest):
            raise Halt('无法绑定本次回执')
        result = db.execute('UPDATE calls SET response_digest=? WHERE seq=? AND response_digest IS NULL',
                            (response_digest, seq))
        if result.rowcount != 1:
            raise Halt('回执已绑定')


def settle(path: Path, seq: int, *, charge: int, inputs: int, outputs: int, passed: bool,
           bill_digest: str | None = None) -> None:
    """只接收已核实的最终金额与用量；停机不可逆。没有回执时保留原预留，绝不按零元处理。"""
    with _transaction(path) as db:
        _, _, stopped, n, _, held, _ = _state(db)
        if stopped or not held or type(seq) is not int or seq != n:
            raise Halt(stopped or '没有对应预留')
        ceiling, response_digest = db.execute('SELECT ceiling, response_digest FROM calls WHERE seq=?', (seq,)).fetchone()
        if not response_digest or bill_digest != response_digest:
            reason = '账单和回执不匹配'
        elif not _valid(charge, held) or not _valid(inputs, ceiling) or not inputs or not _valid(outputs, MAX_OUTPUT):
            reason = '费用或用量无法核实'
        else:
            db.execute('UPDATE calls SET paid=? WHERE seq=?', (charge, seq))
            if passed is True:
                return
            reason = '停机条件触发'
        db.execute('UPDATE pilot SET stopped=?', (reason,))
    raise Halt(reason)

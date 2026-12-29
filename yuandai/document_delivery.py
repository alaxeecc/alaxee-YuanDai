"""make_document 的本机交付核验。检查点里的摘要只用于比对，不授予读写权限。"""
from __future__ import annotations

import hashlib
from pathlib import Path

from .tools import OutsideRootError, ToolRegistry, fit_arguments
from .verify import UNKNOWN_OUTCOME, trace_from_messages


def _request(args: dict) -> tuple[str, str]:
    fitted, _ = fit_arguments(ToolRegistry._make_document, args)
    return str(fitted.get('path') or ''), str(fitted.get('content') or '')


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def publish(run, args, tmp: Path, target: Path, save, stopped) -> None:
    """原子替换前先记下临时文件的确切字节。崩溃后必须再对照目标文件。"""
    if stopped():
        raise InterruptedError('已停止生成文档')
    path, content = _request(args)
    proof = {'target': str(target), 'source': hashlib.sha256(content.encode()).hexdigest(),
             'digest': _digest(tmp), 'size': tmp.stat().st_size}
    previous = run.document_proofs.get(path)
    run.document_proofs[path] = proof
    try:
        if not save():
            raise OSError('文档交付检查点保存失败，未写入目标文件')
        if stopped():
            raise InterruptedError('已停止生成文档')
        tmp.replace(target)
    except OSError:
        # 已知未发布时不留下假凭据，下一次正常重试仍然可用。
        if previous is None:
            run.document_proofs.pop(path, None)
        else:
            run.document_proofs[path] = previous
        raise


def _verified(run, tools, args: dict) -> Path | None:
    """同一任务、同一目标和同一正文才可复用；文件变化时禁止继续覆盖。"""
    if not run.document_proofs:
        return None
    path, content = _request(args)
    try:
        target = tools._resolve(path)
        proof = run.document_proofs.get(path) or next(
            (p for p in run.document_proofs.values() if Path(p['target']) == target), None)
        if not proof:
            return None
        matches = (target == Path(proof['target']) and target.is_file()
                   and target.stat().st_size == proof['size'] and _digest(target) == proof['digest'])
        same_request = hashlib.sha256(content.encode()).hexdigest() == proof['source']
    except (OutsideRootError, OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        raise ValueError('无法核对原文档，未自动覆盖。') from exc
    if not matches:
        raise ValueError('文档已变化或缺失，无法确认交付。请先检查文件，未自动覆盖。')
    return target if same_request else None


def reconcile(run, tools, args: dict, messages=()) -> str:
    """续办时核对原件。工具未确认时，即使模型换了路径写法也不能覆盖来历不明的文件。"""
    try:
        path = _verified(run, tools, args)
    except ValueError as exc:
        return f'错误：{exc}'
    if path:
        return f'已核对原文档 {path}，内容一致，无需重复生成。'
    for call in trace_from_messages(messages):
        if call['name'] != 'make_document' or not (call['result'] or '').startswith(UNKNOWN_OUTCOME):
            continue
        try:
            target = tools._resolve(_request(args)[0])
            if target == tools._resolve(_request(call['args'])[0]) and target.exists():
                return '错误：上次生成结果不明，无法确认同名文件的来源，未自动覆盖。'
        except (OutsideRootError, OSError, ValueError, RuntimeError):
            return '错误：无法核对上次生成的文档，未自动覆盖。'
    return ''


def confirm(run, tools, messages, files: list[str]) -> str:
    """只检查文档交付，不让检查模型的判断代替磁盘上的结果。"""
    if not any((tc.get('function') or {}).get('name') == 'make_document'
               for m in messages if m.get('role') == 'assistant' for tc in m.get('tool_calls') or []):
        return ''
    from .checkup import mark
    latest = {Path(_request(c['args'])[0]): c for c in trace_from_messages(messages) if c['name'] == 'make_document'}
    for call in latest.values():
        name, _ = _request(call['args'])
        result = call['result'] or UNKNOWN_OUTCOME
        try:
            target = _verified(run, tools, call['args'])
        except ValueError as exc:
            target, result = None, f'错误：{exc}'
        if target and not result.startswith('错误'):
            if str(target) not in files:
                files.append(str(target))
            mark(run, 'document_delivery', 'used')
            continue
        detail = result.splitlines()[0] if result.startswith('错误') else '没有可核对的交付记录。'
        if 'FileExistsError' in detail:
            detail = '保存位置已有同名文件，无法建立文件夹。请换个位置后继续。'
        mark(run, 'document_delivery', 'failed', detail[:160])
        return f'未能确认交付 {name or "文档"}。{detail[:240]}'
    return ''

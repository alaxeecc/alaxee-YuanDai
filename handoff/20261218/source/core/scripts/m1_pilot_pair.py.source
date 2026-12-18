"""P1 首段的请求封装和回执核验。只构造请求，不读取密钥、不提供联网发送入口。"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

import httpx

from scripts import m1_pilot_budget as budget
from yuandai.turn_semantics import _parse, _unique

URL = 'https://api.deepseek.com/chat/completions'
MODEL = 'deepseek-flash'
RELEASE = 'DeepSeek-V4.1-Flash-1214'
PAIR = ('1235667dd278881a0e6c3b100341aaee6060c7ce1c0d7b7a8eaba2374458f4d2',
        '14406255922a874fe4834b5056d83716459808aae359c0a8824297fbdf5502f2')


def request(seq: int, messages: list[dict]) -> httpx.Request:
    if type(seq) is not int or seq not in (1, 2) or budget.digest(messages) != PAIR[seq - 1]:
        raise budget.Halt('不是冻结的首段消息')
    return httpx.Request('POST', URL, json={
        'model': MODEL, 'messages': messages, 'thinking': {'type': 'disabled'},
        'response_format': {'type': 'json_object'}, 'temperature': 0, 'tool_choice': 'none',
        'stream': False, 'max_tokens': budget.MAX_OUTPUT,
    })


def binding(messages: list[list[dict]], tariff_digest: str) -> str:
    """绑定当前运行代码、完整请求和另行核实的费率版本。摘要不是计价证明或授权。"""
    if len(messages) != 2 or not re.fullmatch('[a-f0-9]{64}', tariff_digest):
        raise budget.Halt('缺少首段消息或费率版本')
    root = Path(__file__).resolve().parents[1]
    files = ('scripts/m1_pilot_pair.py', 'scripts/m1_pilot_budget.py', 'scripts/m1_pilot_access.py',
             'scripts/m1_pilot_cases.py', 'scripts/m1_pilot_run.py', 'yuandai/turn_memory.py',
             'yuandai/turn_semantics.py', 'yuandai/memory.py', 'yuandai/memory_tools.py')
    hashes = [hashlib.sha256((root / f).read_bytes()).hexdigest() for f in files]
    bodies = [request(i, msg).content.decode('utf8') for i, msg in enumerate(messages, 1)]
    return hashlib.sha256(json.dumps([URL, RELEASE, bodies, hashes, tariff_digest]).encode()).hexdigest()


@dataclass(frozen=True)
class Receipt:
    fingerprint: str
    inputs: int
    outputs: int
    expanded: bool
    cache_hits: int
    response_digest: str


def _counts(fields: dict, names: tuple[str, ...]) -> tuple[int, ...]:
    values = tuple(fields[name] for name in names)
    if any(type(n) is not int or n < 0 for n in values):
        raise ValueError
    return values


def verify(seq: int, messages: list[dict], response: httpx.Response, first: Receipt | None = None) -> Receipt:
    """回执只提供用量，不证明实际扣款。失败时不返回服务端原文，调用方必须停止并保留预留。"""
    frozen = request(seq, messages)
    try:
        sent = response.request
        if (sent.method != 'POST' or sent.url != frozen.url or sent.content != frozen.content
                or response.history or response.status_code != 200 or len(response.content) > 16384):
            raise ValueError
        data = json.loads(response.content, object_pairs_hook=_unique)
        fp = data['system_fingerprint']
        if data['model'] != MODEL or not isinstance(fp, str) or not fp.strip() or len(fp) > 128:
            raise ValueError
        fingerprint = hashlib.sha256(fp.encode()).hexdigest()
        response_id = data['id']
        if not isinstance(response_id, str) or not re.fullmatch(r'[!-~]{1,256}', response_id):
            raise ValueError
        response_digest = hashlib.sha256(response_id.encode()).hexdigest()
        if seq == 2 and (not first or not first.expanded or first.fingerprint != fingerprint
                         or first.response_digest == response_digest):
            raise ValueError
        choice, = data['choices']
        msg, usage = choice['message'], data['usage']
        if (choice['finish_reason'] != 'stop' or msg['role'] != 'assistant' or msg.get('refusal')
                or msg.get('reasoning_content') or any(obj.get(k) for obj in (data, choice, msg)
                for k in ('tool_calls', 'function_call', 'server_tool_calls'))):
            raise ValueError
        inp, out, total, hit, miss = _counts(usage, ('prompt_tokens', 'completion_tokens', 'total_tokens',
                                                       'prompt_cache_hit_tokens', 'prompt_cache_miss_tokens'))
        if not (0 < inp <= budget.MAX_INPUT and 0 < out <= budget.MAX_OUTPUT and inp + out == total and hit + miss == inp):
            raise ValueError
        cached = usage.get('prompt_tokens_details', {})
        if not isinstance(cached, dict) or ('cached_tokens' in cached and _counts(cached, ('cached_tokens',)) != (hit,)):
            raise ValueError
        tools = usage.get('server_tool_use', {})
        if not isinstance(tools, dict) or any(_counts(tools, tuple(tools))):
            raise ValueError
        details = usage.get('completion_tokens_details', {})
        if not isinstance(details, dict) or ('reasoning_tokens' in details and _counts(details, ('reasoning_tokens',)) != (0,)):
            raise ValueError
        body = json.loads(frozen.content)['messages'][1]['content']
        sentence, = json.loads(body)['sentences']
        reading = _parse(msg['content'], [sentence['text']], ('depth',))
        expanded = reading.depth == 'expand'
        if expanded != (seq == 1):
            raise ValueError
        return Receipt(fingerprint, inp, out, expanded, hit, response_digest)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, RuntimeError, RecursionError):
        raise budget.Halt('首段回执或分类不符合预登记，停止，未确认费用不释放') from None


def rehearse(path: Path, messages: list[list[dict]], transport: httpx.MockTransport) -> tuple[Receipt, Receipt]:
    """只用于隔离预演，模拟两张全额账单；没有替换为真实客户端的开关。"""
    if type(transport) is not httpx.MockTransport:
        raise budget.Halt('预演仅允许内存传输')
    pair = messages[:2]
    pin = binding(pair, hashlib.sha256(b'P1-offline-fixture').hexdigest())
    simulated = 2 * budget.MAX_INPUT + 8 * budget.MAX_OUTPUT
    budget.initialize(path, [budget.digest(m) for m in messages], pin, simulated)
    receipts = []
    with httpx.Client(transport=transport, trust_env=False, follow_redirects=False) as client:
        for seq, msg in enumerate(pair, 1):
            req = request(seq, msg)
            if budget.reserve(path, pin, msg, budget.MAX_INPUT) != seq:
                raise budget.Halt('预留序号不符')
            try:
                reply = client.send(req)
                rec = verify(seq, msg, reply, receipts[0] if receipts else None)
                budget.note_response(path, seq, rec.response_digest)
                budget.settle(path, seq, charge=simulated, inputs=rec.inputs, outputs=rec.outputs, passed=True,
                              bill_digest=rec.response_digest)
                receipts.append(rec)
            except Exception:
                budget.stop(path)
                raise budget.Halt('预演中止，不重发，保留待核销金额') from None
    return receipts[0], receipts[1]

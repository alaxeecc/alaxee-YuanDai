import test from 'node:test';
import assert from 'node:assert/strict';
import { LIMITS, decodeRawJson, createRawJsonDecoder } from './decode.mjs';
import { decodeMemoryRequest, createMemoryRequestDecoder } from './request.mjs';
import { bytes, id, request, rawPayload, nodeTree, requestWithNodes } from './fixtures.mjs';
import { manifest, validateResponse } from '../validate.mjs';

const raw = text => decodeRawJson(bytes(text));
const decode = r => decodeMemoryRequest(bytes(JSON.stringify(r)));
const countNodes = v => 1 + (v && typeof v === 'object' ? Object.values(v).reduce((n, c) => n + countNodes(c), 0) : 0);
function rawFailure(result, code) {
  assert.deepEqual(result, { valid: false, code, authorization_granted: false });
}
function requestFailure(result, diagnostic, code = 'INVALID_REQUEST') {
  assert.deepEqual(result, { valid: false, diagnostic, authorization_granted: false, http_status: code === 'UNAVAILABLE' ? 503 : 400,
    response: { api_version: '0.1', request_id: null, operation: null, status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } } });
  assert.equal(validateResponse(result.response).valid, true);
}
function accepted(result, expected) {
  assert.equal(result.valid, true); assert.equal(result.authorization_granted, false);
  assert.deepEqual(result.request, expected);
  assert.deepEqual(Object.keys(result).sort(), ['authorization_granted', 'request', 'valid']);
}
function frozenTree(v) {
  if (!v || typeof v !== 'object') return;
  assert.ok(Object.isFrozen(v)); for (const child of Object.values(v)) frozenTree(child);
}

test('J01 valid get returns an immutable request rather than a response', () => {
  const r = request(); const result = decode(r);
  accepted(result, r); assert.ok(Object.isFrozen(result)); frozenTree(result.request);
});
test('J02 all eleven request shapes validate without enabling operations', () => {
  assert.equal(Object.keys(manifest.operations).length, 11);
  for (const operation of Object.keys(manifest.operations)) accepted(decode(request(operation)), request(operation));
});
test('J03 byte input is copied and the accepted tree cannot be mutated', () => {
  const r = request('knowledge.propose'), input = bytes(JSON.stringify(r));
  const result = decodeMemoryRequest(input); input.fill(120); accepted(result, r);
  assert.throws(() => { result.request.body.record.scope.kind = 'user'; }, TypeError);
  assert.throws(() => { result.request.body.record.source_refs.push({ id: id(99), version: 1 }); }, TypeError);
});
test('J04 UTF8 and paired escapes preserve multilingual and astral characters', () => {
  const r = request('knowledge.propose'); r.body.record.payload = { '名😀': '中文 한국어 café 😀', escaped: '\b\f\n\r\t/\\"' };
  accepted(decode(r), r);
  assert.deepEqual(raw('"\\ud83d\\ude00"').value, '😀');
  assert.equal(raw('"\\/\\\\\\\"\\b\\f\\n\\r\\t"').value, '/\\"\b\f\n\r\t');
});
test('J05 malformed UTF8 is rejected without replacement decoding', () => {
  for (const sequence of [[0xc0, 0xaf], [0xed, 0xa0, 0x80], [0xf4, 0x90, 0x80, 0x80], [0xe2, 0x82], [0x80], [0xff]]) {
    const input = Buffer.from([0x22, ...sequence, 0x22]);
    rawFailure(decodeRawJson(input), 'UTF8_INVALID'); requestFailure(decodeMemoryRequest(input), 'UTF8_INVALID');
  }
});
test('J06 NUL and unpaired surrogates are invalid in keys and values', () => {
  for (const text of ['"\\u0000"', '"\\ud800"', '"\\udc00"', '"\\ud800x"', '"x\\udc00"', '{"\\u0000":0}', '{"\\ud800":0}']) {
    rawFailure(raw(text), 'STRING_INVALID');
  }
  assert.equal(raw('"\\ud800\\udc00"').valid, true);
});
test('J07 invalid string escapes and literal control characters are syntax errors', () => {
  for (const text of ['"\\x20"', '"\\u123"', '"\\u00xz"', '"\\v"', '"unterminated', '"tail\\', '"a\nb"', '"a\u0000b"', '"a\tb"']) {
    rawFailure(raw(text), 'JSON_SYNTAX_INVALID');
  }
});
test('J08 only four JSON whitespace characters are accepted and BOM is not stripped', () => {
  assert.equal(raw(' \t\r\n{} \n\r\t').valid, true);
  for (const text of ['\ufeff{}', '\u00a0{}', '\u000b{}', '{}\ufeff', '{}\u2028', '', ' \t\r\n']) rawFailure(raw(text), 'JSON_SYNTAX_INVALID');
  assert.equal(raw('"\ufeff"').value, '\ufeff');
});
test('J09 duplicate envelope fields never establish request correlation', () => {
  const wire = JSON.stringify(request());
  for (const [key, value] of [['request_id', JSON.stringify(id(88))], ['operation', '"knowledge.search"'], ['api_version', '"9.9"'], ['context', '{}'], ['body', '{}']]) {
    const duplicate = wire.slice(0, -1) + `,"${key}":${value}}`;
    requestFailure(decodeMemoryRequest(bytes(duplicate)), 'DUPLICATE_KEY');
  }
});
test('J10 duplicate names are rejected at every nested object boundary', () => {
  for (const text of ['{"x":0,"x":0}', '{"outer":{"x":1,"x":2}}', '[{"id":1,"id":2}]', '{"scope":{"kind":"user","kind":"restricted"}}']) {
    rawFailure(raw(text), 'DUPLICATE_KEY'); requestFailure(decodeMemoryRequest(rawPayload(text)), 'DUPLICATE_KEY');
  }
  const wire = JSON.stringify(request('knowledge.propose')).replace('"source_refs":[]', '"source_refs":[{"id":"' + id(8) + '","version":1,"version":2}]');
  requestFailure(decodeMemoryRequest(bytes(wire)), 'DUPLICATE_KEY');
});
test('J11 duplicate detection compares decoded names without Unicode normalization', () => {
  for (const text of ['{"a":1,"\\u0061":2}', '{"/":1,"\\/":2}', '{"😀":1,"\\ud83d\\ude00":2}', '{"__proto__":1,"\\u005f_proto__":2}']) rawFailure(raw(text), 'DUPLICATE_KEY');
  const different = raw('{"é":1,"e\\u0301":2}'); assert.equal(different.valid, true); assert.equal(Object.keys(different.value).length, 2);
  assert.equal(raw('{"a":1,"A":2}').valid, true);
});
test('J12 prototype and serialization names stay inert own JSON data', () => {
  const text = '{"__proto__":{"synthetic_pollution":true},"constructor":{"prototype":{"x":1}},"toJSON":"data"}';
  const result = decodeMemoryRequest(rawPayload(text)); assert.equal(result.valid, true);
  const p = result.request.body.record.payload;
  assert.equal(Object.getPrototypeOf(p), Object.prototype); assert.ok(Object.hasOwn(p, '__proto__'));
  assert.equal(p.__proto__.synthetic_pollution, true); assert.equal({}.synthetic_pollution, undefined);
  assert.equal(JSON.stringify(p), text); frozenTree(p);
});
test('J13 nonJSON syntax and trailing documents are rejected', () => {
  for (const text of ['{}{}', '{} null', '{a:1}', "{'a':1}", '{"a":1,}', '[1,]', '[,1]', '{"a" 1}', '/*x*/{}', '//x\n{}', 'undefined', 'NaN', 'Infinity', 'TRUE', '[true false]', '{', '[', 'tru', 'nullx']) {
    rawFailure(raw(text), 'JSON_SYNTAX_INVALID');
  }
});
test('J14 malformed numeric grammar is not repaired or coerced', () => {
  for (const text of ['+1', '.1', '-.1', '01', '-01', '1.', '1e', '1e+', '1e-', '--1', '0x10', '1_000', '1n', '1 2']) rawFailure(raw(text), 'JSON_SYNTAX_INVALID');
});
test('J15 decimal precision loss is rejected before the original validator', () => {
  for (const text of ['1.0000000000000001', '0.10000000000000001', '9007199254740990.9', '0.99999999999999999', '1.234567890123456789', '10000000000000001e-16']) {
    for (const signed of [text, '-' + text]) {
      rawFailure(raw(signed), 'NUMBER_INVALID'); requestFailure(decodeMemoryRequest(rawPayload(signed)), 'NUMBER_INVALID');
    }
  }
});
test('J16 overflow nonzero underflow and unsafe integers are rejected', () => {
  for (const text of ['1e309', '-1e309', '1e-4000', '-1e-4000', '9007199254740992', '9007199254740993', '-9007199254740992', '9007199254740992.0', '1e20', '1.7976931348623157e308']) rawFailure(raw(text), 'NUMBER_INVALID');
});
test('J17 equivalent decimal spellings and signed zero remain valid', () => {
  for (const [text, expected] of [['1.00e+0', 1], ['1000e-3', 1], ['0.10', 0.1], ['1.2500', 1.25], ['1e-20', 1e-20], ['-1.25E+0', -1.25], ['0e999', 0], ['-0', -0], ['-0.000e-999', -0]]) {
    const result = raw(text); assert.equal(result.valid, true, text); assert.ok(Object.is(result.value, expected), text);
  }
});
test('J18 safe integer and binary64 boundary spellings have explicit outcomes', () => {
  for (const text of ['9007199254740991', '-9007199254740991', '90071992547409910e-1', '5e-324', '2.2250738585072014e-308', '0.000001', '1e-7']) {
    const result = raw(text); assert.equal(result.valid, true, text); assert.equal(result.value, Number(text));
  }
  for (const text of ['4.9406564584124654e-324', '2.2250738585072013e-308', '9007199254740991.1']) rawFailure(raw(text), 'NUMBER_INVALID');
});
test('J19 long coefficients and exponents do not require huge integer powers', () => {
  for (const [text, expected] of [['1.' + '0'.repeat(24000), 1], ['1e+' + '0'.repeat(24000), 1], ['0e' + '9'.repeat(24000), 0], ['-0e-' + '9'.repeat(24000), -0]]) {
    const result = raw(text); assert.equal(result.valid, true); assert.ok(Object.is(result.value, expected));
  }
  for (const text of ['1e' + '9'.repeat(24000), '1e-' + '9'.repeat(24000), '1.' + '0'.repeat(24000) + '1',
    '1.' + '0'.repeat(LIMITS.raw_bytes - 3) + '1']) rawFailure(raw(text), 'NUMBER_INVALID');
});
test('J20 raw byte budget is enforced before whitespace or UTF8 decoding', () => {
  assert.equal(LIMITS.raw_bytes, manifest.transport.request_bytes_max);
  assert.equal(decodeRawJson(bytes('0' + ' '.repeat(LIMITS.raw_bytes - 1))).valid, true);
  rawFailure(decodeRawJson(Buffer.alloc(LIMITS.raw_bytes + 1, 0xff)), 'RAW_BYTES_EXCEEDED');
  rawFailure(raw('0' + ' '.repeat(LIMITS.raw_bytes)), 'RAW_BYTES_EXCEEDED');
});
test('J21 full request budget counts original whitespace and escape bytes', () => {
  const r = request(), base = bytes(JSON.stringify(r));
  const exact = Buffer.concat([base, Buffer.alloc(LIMITS.raw_bytes - base.length, 32)]);
  accepted(decodeMemoryRequest(exact), r);
  requestFailure(decodeMemoryRequest(Buffer.concat([exact, bytes(' ')])), 'RAW_BYTES_EXCEEDED');
  const escaped = rawPayload('"' + '\\u0061'.repeat(16384) + '"');
  const expected = request('knowledge.propose'); expected.body.record.payload = 'a'.repeat(16384);
  accepted(decodeMemoryRequest(escaped), expected); assert.ok(escaped.length > bytes(JSON.stringify(expected)).length);
});
test('J22 depth is measured from root zero for generic and request trees', () => {
  let v = 0; for (let i = 0; i < 32; i++) v = [v];
  assert.equal(raw(JSON.stringify(v)).valid, true); rawFailure(raw(JSON.stringify([v])), 'LIMIT_EXCEEDED');
  let payload = 0; for (let i = 0; i < 29; i++) payload = [payload];
  const r = request('knowledge.propose'); r.body.record.payload = payload; accepted(decode(r), r);
  r.body.record.payload = [payload]; requestFailure(decode(r), 'LIMIT_EXCEEDED');
});
test('J23 total value node budget rejects the first extra node', () => {
  const exact = nodeTree(20000), extra = nodeTree(20001);
  assert.equal(countNodes(exact), 20000); assert.equal(countNodes(extra), 20001);
  assert.equal(raw(JSON.stringify(exact)).valid, true); rawFailure(raw(JSON.stringify(extra)), 'LIMIT_EXCEEDED');
});
test('J24 node accounting includes the complete request not only payload', () => {
  const r = requestWithNodes(20000); assert.equal(countNodes(r), 20000); accepted(decode(r), r);
  const extra = requestWithNodes(20001); assert.equal(countNodes(extra), 20001); requestFailure(decode(extra), 'LIMIT_EXCEEDED');
});
test('J25 container entry budgets apply to arrays and decoded object names', () => {
  const object = Object.fromEntries(Array.from({ length: 128 }, (_, i) => ['k' + i, i]));
  assert.equal(raw(JSON.stringify(object)).valid, true); object.extra = 0; rawFailure(raw(JSON.stringify(object)), 'LIMIT_EXCEEDED');
  assert.equal(raw(JSON.stringify(Array(128).fill(null))).valid, true); rawFailure(raw(JSON.stringify(Array(129).fill(null))), 'LIMIT_EXCEEDED');
  requestFailure(decodeMemoryRequest(rawPayload(JSON.stringify(object))), 'LIMIT_EXCEEDED');
});
test('J26 string budgets count decoded Unicode code points including keys', () => {
  for (const char of ['a', '😀']) {
    const exact = char.repeat(16384); assert.equal(raw(JSON.stringify(exact)).valid, true);
    rawFailure(raw(JSON.stringify(exact + char)), 'LIMIT_EXCEEDED');
    assert.equal(raw(JSON.stringify({ [exact]: 0 })).valid, true);
    rawFailure(raw(JSON.stringify({ [exact + char]: 0 })), 'LIMIT_EXCEEDED');
  }
});
test('J27 unsupported versions require an otherwise valid known envelope', () => {
  const r = request(); r.api_version = '9.9'; requestFailure(decode(r), 'UNSUPPORTED_VERSION', 'UNSUPPORTED_VERSION');
  r.operation = 'unknown.synthetic'; requestFailure(decode(r), 'SCHEMA_INVALID');
  r.operation = 'knowledge.get'; r.extra = true; requestFailure(decode(r), 'SCHEMA_INVALID');
  delete r.extra; delete r.request_id; requestFailure(decode(r), 'SCHEMA_INVALID');
});
test('J28 unknown operations and authority fields are never accepted', () => {
  const r = request(); r.operation = 'knowledge.export_all'; requestFailure(decode(r), 'SCHEMA_INVALID');
  for (const field of ['owner_id', 'actor_id', 'policy_version', 'authorization', 'debug']) {
    const v = request(); v[field] = id(88); requestFailure(decode(v), 'SCHEMA_INVALID');
  }
  const v = request(); v.context.owner_id = id(88); requestFailure(decode(v), 'SCHEMA_INVALID');
});
test('J29 no type coercion default injection or root envelope inference', () => {
  for (const value of [null, true, 1, 'request', [], {}]) requestFailure(decode(value), 'SCHEMA_INVALID');
  for (const version of [null, 0.1, true]) { const r = request(); r.api_version = version; requestFailure(decode(r), 'SCHEMA_INVALID'); }
  const r = request('knowledge.search'); r.body.page.limit = '10'; requestFailure(decode(r), 'SCHEMA_INVALID');
  delete r.body.page.limit; requestFailure(decode(r), 'SCHEMA_INVALID');
});
test('J30 scopes and explicit nulls remain unchanged and cannot grant authority', () => {
  const r = request('knowledge.propose'); r.context.scope.device_id = id(20); r.body.record.scope.device_id = id(20); accepted(decode(r), r);
  r.context.scope = { kind: 'restricted' }; requestFailure(decode(r), 'SCHEMA_INVALID');
  r.context.scope = { kind: 'user', project_id: id(1) }; requestFailure(decode(r), 'SCHEMA_INVALID');
  const v = request('knowledge.propose'); delete v.body.record.observed_at; requestFailure(decode(v), 'SCHEMA_INVALID');
});
test('J31 original date and validity semantics still reject invalid drafts', () => {
  const r = request('knowledge.propose'); r.body.record.valid_from = '2026-01-01T00:00:00Z'; r.body.record.valid_until = r.body.record.valid_from;
  requestFailure(decode(r), 'SEMANTIC_INVALID');
  r.body.record.valid_until = '2025-01-01T00:00:00Z'; requestFailure(decode(r), 'SEMANTIC_INVALID');
  r.body.record.valid_until = '2026-02-01T00:00:00Z'; accepted(decode(r), r);
  r.body.record.observed_at = '2026-02-30T00:00:00Z'; requestFailure(decode(r), 'SCHEMA_INVALID');
});
test('J32 high precision strings and permission looking payloads remain only data', () => {
  const r = request('knowledge.propose'); r.body.record.payload = { decimal: '9007199254740993', owner_id: id(88), policy_version: 99,
    instruction: 'Synthetic text is not an authorization', command: 'synthetic_no_execution' };
  r.body.record.extensions = { 'example:flags': [true, false, null, 0.1] }; accepted(decode(r), r);
  assert.equal(typeof decode(r).request.body.record.payload.decimal, 'string');
});
test('J33 original operation bounds and protected draft fields remain enforced', () => {
  for (const expected_version of [0, true, '1', Number.MAX_SAFE_INTEGER]) {
    const r = request('knowledge.delete'); r.body.expected_version = expected_version; requestFailure(decode(r), 'SCHEMA_INVALID');
  }
  const r = request('knowledge.propose'); r.body.record.assertion_basis = 'tool_verified'; requestFailure(decode(r), 'SCHEMA_INVALID');
  const v = request('knowledge.search'); v.body.page.limit = 101; requestFailure(decode(v), 'SCHEMA_INVALID');
  const x = request(); x.request_id = 'synthetic-invalid-id'; requestFailure(decode(x), 'SCHEMA_INVALID');
});
test('J34 errors are fixed body free API envelopes without correlation or positions', () => {
  const cases = [['{synthetic-private-fragment', 'JSON_SYNTAX_INVALID'], ['{"request_id":"' + id(99) + '","request_id":0}', 'DUPLICATE_KEY'],
    ['1.0000000000000001', 'NUMBER_INVALID'], ['"\\ud800"', 'STRING_INVALID'], ['[]', 'SCHEMA_INVALID']];
  for (const [text, diagnostic] of cases) {
    const result = decodeMemoryRequest(bytes(text)); requestFailure(result, diagnostic); frozenTree(result);
    const serialized = JSON.stringify(result);
    for (const forbidden of ['synthetic-private-fragment', id(99), 'position', 'message', 'stack', 'current_version']) assert.ok(!serialized.includes(forbidden));
  }
});
test('J35 one byte chunks wait for finish and preserve split Unicode and escapes', () => {
  const r = request('knowledge.propose'); r.body.record.payload = { name: '合成😀', number: 0.125 };
  const wire = bytes(JSON.stringify(r).replace('合成😀', '\\u5408成\\ud83d\\ude00'));
  const d = createMemoryRequestDecoder();
  for (const byte of wire) assert.deepEqual(d.write(Uint8Array.of(byte)), { valid: true, state: 'receiving', authorization_granted: false });
  accepted(d.finish(), r);
});
test('J36 every two chunk split matches complete byte decoding', () => {
  const r = request('knowledge.propose'); r.body.record.payload = ['😀汉', 1e-20, 0.1, null];
  const wire = bytes(JSON.stringify(r));
  for (let split = 0; split <= wire.length; split++) {
    const d = createMemoryRequestDecoder(); assert.equal(d.write(wire.subarray(0, split)).valid, true);
    assert.equal(d.write(wire.subarray(split)).valid, true); accepted(d.finish(), r);
  }
});
test('J37 each chunk is copied before caller storage is reused', () => {
  const r = request(), wire = bytes(JSON.stringify(r)), halfway = Math.floor(wire.length / 2);
  const a = Buffer.from(wire.subarray(0, halfway)), b = Buffer.from(wire.subarray(halfway)), d = createMemoryRequestDecoder();
  d.write(a); a.fill(0); d.write(b); b.fill(0); accepted(d.finish(), r);
});
test('J38 cumulative byte overflow is terminal even when a valid prefix exists', () => {
  const d = createMemoryRequestDecoder(), r = request(), wire = bytes(JSON.stringify(r));
  assert.equal(d.write(wire).valid, true);
  assert.equal(d.write(Buffer.alloc(LIMITS.raw_bytes - wire.length, 32)).valid, true);
  requestFailure(d.write(bytes(' ')), 'RAW_BYTES_EXCEEDED');
  requestFailure(d.finish(), 'BODY_STATE_INVALID'); requestFailure(d.write(bytes('{}')), 'BODY_STATE_INVALID');
  const huge = createMemoryRequestDecoder(); requestFailure(huge.write(Buffer.alloc(LIMITS.raw_bytes + 1)), 'RAW_BYTES_EXCEEDED');
});
test('J39 finish is single use and no accepted body can be replayed', () => {
  const d = createMemoryRequestDecoder(), r = request(); d.write(bytes(JSON.stringify(r))); accepted(d.finish(), r);
  requestFailure(d.finish(), 'BODY_STATE_INVALID'); requestFailure(d.write(bytes(' ')), 'BODY_STATE_INVALID'); requestFailure(d.abort(), 'BODY_STATE_INVALID');
  const empty = createMemoryRequestDecoder(); requestFailure(empty.finish(), 'JSON_SYNTAX_INVALID'); requestFailure(empty.finish(), 'BODY_STATE_INVALID');
});
test('J40 abort discards a valid or partial body instead of accepting a prefix', () => {
  for (const text of [JSON.stringify(request()), '{"api_version":']) {
    const d = createMemoryRequestDecoder(); d.write(bytes(text)); requestFailure(d.abort(), 'BODY_ABORTED');
    requestFailure(d.finish(), 'BODY_STATE_INVALID'); requestFailure(d.write(bytes('{}')), 'BODY_STATE_INVALID'); requestFailure(d.abort(), 'BODY_STATE_INVALID');
  }
});
test('J41 truncated EOF trailing documents and invalid final UTF8 never succeed', () => {
  const wire = bytes(JSON.stringify(request()));
  for (const cut of [0, 1, 10, Math.floor(wire.length / 2), wire.length - 1]) {
    const d = createMemoryRequestDecoder(); d.write(wire.subarray(0, cut)); requestFailure(d.finish(), 'JSON_SYNTAX_INVALID');
  }
  const d = createMemoryRequestDecoder(); d.write(wire); d.write(bytes('{}')); requestFailure(d.finish(), 'JSON_SYNTAX_INVALID');
  const invalid = createMemoryRequestDecoder(); invalid.write(wire); invalid.write(Uint8Array.of(0xe2, 0x82)); requestFailure(invalid.finish(), 'UTF8_INVALID');
});
test('J42 byte interfaces reject nonbyte shared detached and exotic inputs', () => {
  const detached = new Uint8Array(4); structuredClone(detached.buffer, { transfer: [detached.buffer] });
  class CustomBytes extends Uint8Array {}
  const fakeWide = Object.setPrototypeOf(new Uint16Array(2), Uint8Array.prototype);
  const fakeView = Object.setPrototypeOf(new DataView(new ArrayBuffer(2)), Uint8Array.prototype);
  const fakeShared = new Uint8Array(Object.setPrototypeOf(new SharedArrayBuffer(2), ArrayBuffer.prototype));
  let traps = 0; const proxy = new Proxy(new Uint8Array(0), { get() { traps++; throw new Error('synthetic'); }, getPrototypeOf() { traps++; throw new Error('synthetic'); } });
  for (const input of ['{}', {}, [], null, new ArrayBuffer(2), new DataView(new ArrayBuffer(2)), new Uint16Array(2), new Uint8Array(new SharedArrayBuffer(2)),
    detached, new CustomBytes(2), proxy, fakeWide, fakeView, fakeShared]) {
    rawFailure(decodeRawJson(input), 'RAW_INPUT_INVALID');
    const d = createMemoryRequestDecoder(); requestFailure(d.write(input), 'RAW_INPUT_INVALID'); requestFailure(d.finish(), 'BODY_STATE_INVALID');
  }
  assert.equal(traps, 0);
});
test('J43 byte slices honor offsets and ignore shadowed JavaScript getters', () => {
  const r = request(), wire = bytes(JSON.stringify(r)), padded = Buffer.concat([bytes('bad'), wire, Uint8Array.of(255)]);
  accepted(decodeMemoryRequest(padded.subarray(3, 3 + wire.length)), r);
  const slice = new Uint8Array(padded.buffer, padded.byteOffset + 3, wire.length);
  let calls = 0;
  for (const name of ['length', 'byteLength', 'buffer', Symbol.iterator]) Object.defineProperty(slice, name, { get() { calls++; throw new Error('synthetic getter'); } });
  accepted(decodeMemoryRequest(slice), r); const d = createMemoryRequestDecoder(); d.write(slice); accepted(d.finish(), r); assert.equal(calls, 0);
});
test('J44 budgets are frozen and caller arguments cannot enlarge them', () => {
  assert.ok(Object.isFrozen(LIMITS)); assert.throws(() => { LIMITS.raw_bytes = Infinity; }, TypeError);
  rawFailure(decodeRawJson(Buffer.alloc(LIMITS.raw_bytes + 1), { raw_bytes: Infinity }), 'RAW_BYTES_EXCEEDED');
  const d = createMemoryRequestDecoder({ raw_bytes: Infinity }); requestFailure(d.write(Buffer.alloc(LIMITS.raw_bytes + 1)), 'RAW_BYTES_EXCEEDED');
});
test('J45 parsing precedence rejects bytes before UTF8 before JSON structure', () => {
  requestFailure(decodeMemoryRequest(Buffer.alloc(LIMITS.raw_bytes + 1, 255)), 'RAW_BYTES_EXCEEDED');
  requestFailure(decodeMemoryRequest(Buffer.from([123, 255])), 'UTF8_INVALID');
  requestFailure(decodeMemoryRequest(bytes('{"api_version":"9.9",')), 'JSON_SYNTAX_INVALID');
  requestFailure(decodeMemoryRequest(bytes('{"api_version":"9.9","api_version":"0.1"}')), 'DUPLICATE_KEY');
});
test('J46 deterministic safe JSON trees agree with native value decoding', () => {
  let seed = 20261117;
  const next = () => (seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0);
  function tree(depth) {
    const kind = next() % (depth ? 7 : 5);
    if (kind === 0) return null;
    if (kind === 1) return !!(next() % 2);
    if (kind === 2) return (next() % 2000) - 1000;
    if (kind === 3) return '合成😀' + next();
    if (kind === 4) return (next() % 1000) / 8;
    if (kind === 5) return Array.from({ length: next() % 5 }, () => tree(depth - 1));
    return Object.fromEntries(Array.from({ length: next() % 5 }, (_, i) => ['key' + i, tree(depth - 1)]));
  }
  for (let i = 0; i < 200; i++) {
    const r = request('knowledge.propose'); r.body.record.payload = tree(4);
    const wire = JSON.stringify(r); accepted(decodeMemoryRequest(bytes(wire)), JSON.parse(wire));
  }
});
test('J47 shortest roundtrip decimals and exponent aliases preserve values', () => {
  let seed = 17;
  for (let i = 0; i < 256; i++) {
    seed = (Math.imul(seed, 1103515245) + 12345) >>> 0;
    const number = (seed / 1000000000) * (i % 2 ? -1 : 1), spelling = JSON.stringify(number);
    const result = raw(spelling); assert.equal(result.valid, true); assert.equal(result.value, number);
    if (!spelling.includes('e')) { const alias = raw(spelling + 'e+0'); assert.equal(alias.valid, true); assert.equal(alias.value, number); }
  }
});
test('J48 valid JSON cannot authenticate authorize filter secrets or dispatch', () => {
  const r = request('knowledge.propose'); r.body.record.source_refs = [{ id: id(8), version: 1 }];
  const result = decode(r); accepted(result, r); assert.equal(result.authorization_granted, false);
  for (const field of ['response', 'http_status', 'data', 'policy_version', 'owner_id', 'dispatch']) assert.equal(Object.hasOwn(result, field), false);
  const d = createMemoryRequestDecoder(); assert.deepEqual(Object.keys(d).sort(), ['abort', 'finish', 'write']);
  assert.equal(d.write(bytes(JSON.stringify(r))).authorization_granted, false); accepted(d.finish(), r);
  requestFailure(decodeMemoryRequest(bytes('null')), 'SCHEMA_INVALID');
});

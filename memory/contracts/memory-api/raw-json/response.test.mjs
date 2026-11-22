import { networkAttemptCount } from '../../identity/supabase-es256/network-guard.mjs';
import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import { LIMITS, decodeRawJson, createRawJsonDecoder,
  RESPONSE_LIMITS, decodeResponseJson, createResponseJsonDecoder } from './decode.mjs';
import { manifest } from '../validate.mjs';
import { nodeTree } from './fixtures.mjs';

const bytes = text => Buffer.from(text, 'utf8');
const prefix = ' '.repeat(262144);
const failure = (result, code) => assert.deepEqual(result, { valid: false, code, authorization_granted: false });
const frozen = value => {
  if (!value || typeof value !== 'object') return;
  assert(Object.isFrozen(value));
  for (const item of Object.values(value)) frozen(item);
};
after(() => assert.equal(networkAttemptCount(), 0));

test('FJ01 fixed profiles separate raw budgets without widening any structural limit or granting authority', () => {
  assert.equal(LIMITS.raw_bytes, manifest.transport.request_bytes_max);
  assert.equal(RESPONSE_LIMITS.raw_bytes, manifest.transport.response_bytes_max);
  assert.equal(LIMITS.raw_bytes, 262144); assert.equal(RESPONSE_LIMITS.raw_bytes, 1048576);
  assert.deepEqual({ ...RESPONSE_LIMITS, raw_bytes: LIMITS.raw_bytes }, LIMITS);
  for (const limits of [LIMITS, RESPONSE_LIMITS]) {
    assert(Object.isFrozen(limits)); assert.throws(() => { limits.raw_bytes = Infinity; }, TypeError);
  }
  const input = bytes('0' + ' '.repeat(LIMITS.raw_bytes));
  failure(decodeRawJson(input), 'RAW_BYTES_EXCEEDED');
  const request = createRawJsonDecoder(); failure(request.write(input), 'RAW_BYTES_EXCEEDED');
  assert.deepEqual(decodeResponseJson(input), { valid: true, value: 0, authorization_granted: false });
});

test('FJ02 one-shot response accepts the exact raw cap and rejects the first extra byte before UTF8', () => {
  const exact = bytes('null' + ' '.repeat(RESPONSE_LIMITS.raw_bytes - 4));
  assert.equal(exact.length, 1048576);
  assert.deepEqual(decodeResponseJson(exact), { valid: true, value: null, authorization_granted: false });
  failure(decodeResponseJson(Buffer.concat([exact, bytes(' ')])), 'RAW_BYTES_EXCEEDED');
  failure(decodeResponseJson(Buffer.alloc(RESPONSE_LIMITS.raw_bytes + 1, 255)), 'RAW_BYTES_EXCEEDED');
});

test('FJ03 genuine JSON content can exceed the old cap without truncation or structural relaxation', () => {
  const value = Array.from({ length: 64 }, (_, i) => String.fromCharCode(65 + i % 26).repeat(16380));
  const input = bytes(JSON.stringify(value));
  assert(input.length > 1000000 && input.length < RESPONSE_LIMITS.raw_bytes);
  const result = decodeResponseJson(input);
  assert.equal(result.valid, true); assert.equal(result.authorization_granted, false);
  assert.deepEqual(result.value, value); frozen(result.value);
  failure(decodeRawJson(input), 'RAW_BYTES_EXCEEDED');
});

test('FJ04 chunk collection copies storage and preserves split UTF8 and escapes beyond the old cap', () => {
  const value = { name: '合成😀', escaped: '😀', fraction: 0.125 };
  const input = bytes(prefix + JSON.stringify(value).replace('"escaped":"😀"', '"escaped":"\\ud83d\\ude00"'));
  const emoji = input.indexOf(bytes('😀'));
  const escape = input.indexOf(bytes('\\ud83d'));
  for (const split of [262143, 262144, 262145, emoji + 1, emoji + 2, emoji + 3, escape + 1, escape + 5, escape + 8]) {
    const decoder = createResponseJsonDecoder();
    const a = Buffer.from(input.subarray(0, split)), b = Buffer.from(input.subarray(split));
    assert.deepEqual(decoder.write(a), { valid: true, state: 'receiving', authorization_granted: false }); a.fill(0);
    assert.equal(decoder.write(b).valid, true); b.fill(0);
    const result = decoder.finish(); assert.equal(result.valid, true); assert.deepEqual(result.value, value); frozen(result.value);
  }
});

test('FJ05 escaped duplicate names and lossy numbers after 256 KiB are still rejected', () => {
  for (const text of ['{"a":1,"\\u0061":2}', '{"outer":{"x":1,"x":2}}', '{"__proto__":1,"\\u005f_proto__":2}']) {
    failure(decodeResponseJson(bytes(prefix + text)), 'DUPLICATE_KEY');
  }
  for (const text of ['1.0000000000000001', '0.10000000000000001', '9007199254740993', '1e309', '1e-4000']) {
    failure(decodeResponseJson(bytes(prefix + '{"late":' + text + '}')), 'NUMBER_INVALID');
  }
});

test('FJ06 malformed UTF8, BOM, NUL, surrogates, truncation and trailing documents remain invalid after the old cap', () => {
  failure(decodeResponseJson(Buffer.concat([bytes(prefix + '"'), Buffer.from([0xc0, 0xaf]), bytes('"')])), 'UTF8_INVALID');
  for (const text of ['\ufeff{}', '{}{}', '{"x":', '"unterminated']) {
    failure(decodeResponseJson(bytes(prefix + text)), 'JSON_SYNTAX_INVALID');
  }
  for (const text of ['"\\u0000"', '"\\ud800"', '{"\\udc00":0}']) {
    failure(decodeResponseJson(bytes(prefix + text)), 'STRING_INVALID');
  }
  const decoder = createResponseJsonDecoder(); decoder.write(bytes(prefix + '{}')); decoder.write(Uint8Array.of(0xe2, 0x82));
  failure(decoder.finish(), 'UTF8_INVALID');
});

test('FJ07 depth, nodes, entries and decoded string budgets are unchanged in the response profile', () => {
  let deep = 0; for (let i = 0; i < 32; i++) deep = [deep];
  for (const value of [deep, nodeTree(20000), Array(128).fill(null), '😀'.repeat(16384)]) {
    assert.equal(decodeResponseJson(bytes(prefix + JSON.stringify(value))).valid, true);
  }
  for (const value of [[deep], nodeTree(20001), Array(129).fill(null), '😀'.repeat(16385)]) {
    failure(decodeResponseJson(bytes(prefix + JSON.stringify(value))), 'LIMIT_EXCEEDED');
  }
});

test('FJ08 streaming excess is terminal and cannot publish an otherwise valid prefix', () => {
  const decoder = createResponseJsonDecoder();
  assert.equal(decoder.write(bytes('{}')).valid, true);
  assert.equal(decoder.write(Buffer.alloc(RESPONSE_LIMITS.raw_bytes - 2, 32)).valid, true);
  failure(decoder.write(bytes(' ')), 'RAW_BYTES_EXCEEDED');
  failure(decoder.finish(), 'BODY_STATE_INVALID'); failure(decoder.write(bytes('{}')), 'BODY_STATE_INVALID');
  const one = createResponseJsonDecoder(); failure(one.write(Buffer.alloc(RESPONSE_LIMITS.raw_bytes + 1)), 'RAW_BYTES_EXCEEDED');
  failure(one.finish(), 'BODY_STATE_INVALID');
});

test('FJ09 finish and abort retain the original single-use state machine and immutable outputs', () => {
  const decoder = createResponseJsonDecoder();
  const receiving = decoder.write(bytes(prefix + '{"__proto__":{"x":1},"toJSON":"data"}'));
  assert(!Object.hasOwn(receiving, 'value')); assert(Object.isFrozen(receiving));
  const result = decoder.finish(); assert.equal(result.valid, true); frozen(result); frozen(result.value);
  assert.equal(Object.getPrototypeOf(result.value), Object.prototype); assert(Object.hasOwn(result.value, '__proto__'));
  assert.equal({}.x, undefined);
  failure(decoder.finish(), 'BODY_STATE_INVALID'); failure(decoder.abort(), 'BODY_STATE_INVALID');
  const aborted = createResponseJsonDecoder(); aborted.write(bytes(prefix + '{}'));
  failure(aborted.abort(), 'BODY_ABORTED'); failure(aborted.finish(), 'BODY_STATE_INVALID');
});

test('FJ10 byte inputs keep intrinsic offsets and reject shared, detached and exotic storage', () => {
  const encoded = bytes(prefix + '{"ok":true}'), padded = Buffer.concat([bytes('bad'), encoded, bytes('bad')]);
  const view = padded.subarray(3, 3 + encoded.length); let calls = 0;
  for (const name of ['byteLength', 'buffer', 'length', Symbol.iterator]) {
    Object.defineProperty(view, name, { get() { calls++; throw new Error('synthetic getter'); } });
  }
  assert.deepEqual(decodeResponseJson(view).value, { ok: true });
  const decoder = createResponseJsonDecoder(); assert.equal(decoder.write(view).valid, true);
  assert.deepEqual(decoder.finish().value, { ok: true }); assert.equal(calls, 0);
  const detached = new Uint8Array(2); structuredClone(detached.buffer, { transfer: [detached.buffer] });
  class Exotic extends Uint8Array {}
  for (const value of [detached, new Uint8Array(new SharedArrayBuffer(2)), new Exotic(2), new Uint16Array(2), '{}']) {
    failure(decodeResponseJson(value), 'RAW_INPUT_INVALID');
    const d = createResponseJsonDecoder(); failure(d.write(value), 'RAW_INPUT_INVALID'); failure(d.finish(), 'BODY_STATE_INVALID');
  }
});

test('FJ11 large numeric lexemes retain exact decimal checks without large integer powers', () => {
  const exact = '1.' + '0'.repeat(RESPONSE_LIMITS.raw_bytes - 2);
  const valid = decodeResponseJson(bytes(exact)); assert.equal(valid.valid, true); assert.equal(valid.value, 1);
  const invalid = exact.slice(0, -1) + '1';
  failure(decodeResponseJson(bytes(invalid)), 'NUMBER_INVALID');
  failure(decodeRawJson(bytes(exact)), 'RAW_BYTES_EXCEEDED');
});

test('FJ12 original-size lexical outcomes agree and caller arguments cannot enlarge either profile', () => {
  const values = ['null', 'true', '-0', '1.00e+0', '5e-324', '{"a":[1,0.1,"合成😀"]}',
    '{"__proto__":{"x":1}}', '{"a":1,"\\u0061":2}', '1.0000000000000001', '9007199254740992',
    '\ufeff{}', '"\\ud800"', '{}{}', '', '[1,]', '{"x":', '1e-4000'];
  for (const text of values) assert.deepEqual(decodeResponseJson(bytes(text)), decodeRawJson(bytes(text)));
  let getters = 0; const options = { get raw_bytes() { getters++; return Infinity; } };
  failure(decodeResponseJson(Buffer.alloc(RESPONSE_LIMITS.raw_bytes + 1), options), 'RAW_BYTES_EXCEEDED');
  const response = createResponseJsonDecoder(options);
  failure(response.write(Buffer.alloc(RESPONSE_LIMITS.raw_bytes + 1)), 'RAW_BYTES_EXCEEDED');
  failure(decodeRawJson(Buffer.alloc(LIMITS.raw_bytes + 1), options), 'RAW_BYTES_EXCEEDED');
  assert.equal(getters, 0);
});

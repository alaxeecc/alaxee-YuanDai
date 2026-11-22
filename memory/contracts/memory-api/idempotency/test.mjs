import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHash, createHmac, createSecretKey, generateKeyPairSync } from 'node:crypto';
import { manifest, validateRequest } from '../validate.mjs';
import { bytes, id, request, rawPayload } from '../raw-json/fixtures.mjs';
import { createWriteFingerprinter, FINGERPRINT_CONTRACT } from './fingerprint.mjs';

// Deliberately public synthetic key material; not production credentials or a secret-store example.
const material = Buffer.alloc(32, 0x58), secret = createSecretKey(material), identity = Object.freeze({ owner_id: id(30), actor_id: id(31) });
const config = () => ({ key_version: 'synthetic-v1', hmac_key: secret });
const api = createWriteFingerprinter(config());
const encode = value => bytes(JSON.stringify(value));
const sha = text => createHash('sha256').update(text, 'utf8').digest('hex');
const contextText = `{"destination_id":"${id(7)}","purpose":"development","scope":{"kind":"restricted","project_id":"${id(1)}"}}`;
const outer = (body, operation = 'knowledge.propose') => `{"api_version":"0.1","body":${body},"context":${contextText},"operation":"${operation}"}`;
// Independent, literal expected projection; do NOT sort expected values with the implementation under test.
const proposeText = payload => outer(`{"record":{"claimed_basis":"user_stated","domain":"engineering","kind":"experience","observed_at":null,"payload":${payload},"scope":{"kind":"restricted","project_id":"${id(1)}"},"source_refs":[],"title":"Synthetic raw JSON boundary","valid_from":null,"valid_until":null}}`);
function acceptedRaw(input, instance = api, who = identity) {
  const out = instance.fingerprint(input, who); assert.equal(out.valid, true); assert.equal(out.authorization_granted, false);
  assert(Object.isFrozen(out) && Object.isFrozen(out.fingerprint));
  assert.match(out.fingerprint.request_digest, /^[0-9a-f]{64}$/); assert.match(out.fingerprint.key_digest, /^[0-9a-f]{64}$/);
  return out.fingerprint;
}
function accepted(r = request('knowledge.propose'), instance = api, who = identity) {
  assert.equal(validateRequest(r).valid, true, 'SYNTHETIC_REQUEST_MUST_BE_CONTRACT_VALID'); return acceptedRaw(encode(r), instance, who);
}
function rejected(input, code = 'INVALID_REQUEST', ...identities) {
  const out = api.fingerprint(input, identities.length ? identities[0] : identity); assert.deepEqual(out, { valid: false, code, authorization_granted: false }); assert(Object.isFrozen(out)); return out;
}
function reversed(v) {
  if (Array.isArray(v)) return v.map(reversed);
  return v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).reverse().map(([k, child]) => [k, reversed(child)])) : v;
}
const payloadRequest = payload => { const r = request('knowledge.propose'); r.body.record.payload = payload; return r; };

test('K01 a known literal canonical review projection produces the protected fingerprint tuple', () => {
  const r = request('knowledge.review'), expected = outer(`{"decision":"confirm","expected_version":1,"record_id":"${id(2)}"}`, 'knowledge.review');
  assert.deepEqual(accepted(r), { fingerprint_contract: FINGERPRINT_CONTRACT, api_version: '0.1', ...identity,
    operation: 'knowledge.review', key_version: 'synthetic-v1', request_digest: sha(expected),
    key_digest: createHmac('sha256', material).update(r.idempotency_key, 'utf8').digest('hex') });
  assert.equal(FINGERPRINT_CONTRACT, 'alaxee.idempotency-fingerprint:0.1');
});

test('K02 correlation IDs and idempotency keys are excluded from the canonical request digest', () => {
  const r = request('knowledge.review'), first = accepted(r); r.request_id = id(90);
  assert.deepEqual(accepted(r), first, 'RETRY_CORRELATION_ID_MUST_NOT_CHANGE_IDENTITY');
  r.idempotency_key = 'synthetic_other_key_0002'; const other = accepted(r);
  assert.equal(other.request_digest, first.request_digest); assert.notEqual(other.key_digest, first.key_digest);
});

test('K03 recursive object member order and JSON whitespace do not change the projection digest', () => {
  const r = payloadRequest({ z: { beta: 2, alpha: 1 }, a: [{ right: true, left: false }] });
  const first = accepted(r); assert.deepEqual(accepted(reversed(r)), first);
  assert.deepEqual(acceptedRaw(bytes(' \r\n' + JSON.stringify(reversed(r), null, 2) + '\t ')), first);
});

test('K04 integer looking object property names use lexical rather than enumeration order', () => {
  const payload = '{"2":"two","10":"ten","00":"zero","nested":{"9":9,"100":100}}';
  const expected = '{"00":"zero","10":"ten","2":"two","nested":{"100":100,"9":9}}';
  assert.equal(acceptedRaw(rawPayload(payload)).request_digest, sha(proposeText(expected)));
});

test('K05 Unicode property ordering uses raw UTF16 units including supplementary characters', () => {
  const payload = String.raw`{"\ufb33":7,"\ud83d\ude00":6,"\u20ac":5,"\u00f6":4,"\u0080":3,"1":2,"\r":1}`;
  const expected = '{"\\r":1,"1":2,"' + String.fromCharCode(0x80) + '":3,"ö":4,"€":5,"😀":6,"דּ":7}';
  assert.equal(acceptedRaw(rawPayload(payload)).request_digest, sha(proposeText(expected)));
  const supplementary = String.raw`{"\ue000":2,"\ud83d\ude00":1}`;
  assert.equal(acceptedRaw(rawPayload(supplementary)).request_digest, sha(proposeText('{"😀":1,"\ue000":2}')));
});

test('K06 decoded escape aliases produce exact ECMAScript string serialization and UTF8 hashes', () => {
  const payload = String.raw`{"z":"\u0061\/\b\t\n\f\r\"\\","a":"\u4e2d\ud83d\ude00"}`;
  const expected = String.raw`{"a":"中😀","z":"a/\b\t\n\f\r\"\\"}`;
  assert.equal(acceptedRaw(rawPayload(payload)).request_digest, sha(proposeText(expected)));
  assert.equal(acceptedRaw(rawPayload('"合成☃"')).request_digest, sha(proposeText('"合成☃"')));
});

test('K07 array element order remains significant while objects inside arrays are canonicalized', () => {
  const r = payloadRequest([{ b: 2, a: 1 }, 'second', null]), first = accepted(r);
  assert.equal(first.request_digest, sha(proposeText('[{"a":1,"b":2},"second",null]')));
  assert.deepEqual(accepted(reversed(r)), first);
  r.body.record.payload.reverse(); assert.notEqual(accepted(r).request_digest, first.request_digest);
});

test('K08 JSON types and missing versus null values are never business normalized', () => {
  const values = [null, false, true, 0, '0', '', [], {}, { a: null }], hashes = values.map(value => accepted(payloadRequest(value)).request_digest);
  assert.equal(new Set(hashes).size, values.length);
});

test('K09 equivalent accepted decimal spellings and signed zero have one canonical representation', () => {
  for (const variants of [['0.1', '0.10', '1e-1', '10e-2'], ['0', '-0', '0.0', '-0.000e999999']]) {
    const hashes = variants.map(value => acceptedRaw(rawPayload(value)).request_digest); assert.equal(new Set(hashes).size, 1);
    assert.equal(hashes[0], sha(proposeText(variants[0])));
  }
});

test('K10 allowed decimal boundary spellings match literal canonical numeric expectations', () => {
  for (const [input, expected] of [['1E-7', '1e-7'], ['0.0000010', '0.000001'], ['0.000000000000000000000000001', '1e-27'],
    ['5.0e-324', '5e-324'], ['9007199254740991', '9007199254740991'], ['333333333.3333333', '333333333.3333333']]) {
    assert.equal(acceptedRaw(rawPayload(input)).request_digest, sha(proposeText(expected)));
  }
});

test('K11 precision strings Unicode normalization and whitespace remain exact data', () => {
  for (const values of [['0.10', '0.1'], ['é', 'e\u0301'], ['text', ' text ']]) {
    assert.notEqual(accepted(payloadRequest(values[0])).request_digest, accepted(payloadRequest(values[1])).request_digest);
  }
});

test('K12 equal instants with different accepted timestamp spellings stay different requests', () => {
  const r = request('knowledge.propose'); r.body.record.observed_at = '2025-01-01T00:00:00Z'; const first = accepted(r);
  r.body.record.observed_at = '2025-01-01T00:00:00.000Z'; assert.notEqual(accepted(r).request_digest, first.request_digest);
});

test('K13 the whole body including target base version decision and reason affects the digest', () => {
  const review = request('knowledge.review'), first = accepted(review);
  for (const change of [r => { r.body.expected_version = 2; }, r => { r.body.record_id = id(42); }, r => { r.body.decision = 'reject'; }]) {
    const r = structuredClone(review); change(r); assert.notEqual(accepted(r).request_digest, first.request_digest, 'WHOLE_BODY_MUST_BE_BOUND');
  }
  const revise = request('knowledge.revise'), original = accepted(revise);
  for (const change of [r => { r.body.reason_code = 'new_information'; }, r => { r.body.record.title += ' changed'; }, r => { r.body.record.claimed_basis = 'inferred'; }]) {
    const r = structuredClone(revise); change(r); assert.notEqual(accepted(r).request_digest, original.request_digest);
  }
});

test('K14 purpose destination and every context scope selector remain bound to the request', () => {
  const base = request('knowledge.review'), first = accepted(base);
  const variants = [r => { r.context.purpose = 'personal'; }, r => { r.context.destination_id = id(43); },
    r => { r.context.scope.project_id = id(44); }, r => { r.context.scope.device_id = id(45); }, r => { r.context.scope = { kind: 'user' }; }];
  for (const change of variants) { const r = structuredClone(base); change(r); assert.notEqual(accepted(r).request_digest, first.request_digest, 'COMPLETE_CONTEXT_MUST_BE_BOUND'); }
});

test('K15 only the seven existing mutation operations can be fingerprinted and none are executed', () => {
  let mutations = 0, reads = 0; const hashes = [];
  for (const [operation, spec] of Object.entries(manifest.operations)) {
    const r = request(operation); assert.equal(validateRequest(r).valid, true);
    if (spec.mutation) { const f = accepted(r); assert.equal(f.operation, operation); hashes.push(f.request_digest); mutations++; }
    else { rejected(encode(r), 'NOT_MUTATING_OPERATION'); reads++; }
  }
  assert.equal(mutations, 7); assert.equal(reads, 4); assert.equal(new Set(hashes).size, 7);
});

test('K16 HMAC uses the configured secret and raw selector while key version is explicit metadata', () => {
  const r = request('knowledge.review'), first = accepted(r);
  const changedSecret = createWriteFingerprinter({ key_version: 'synthetic-v1', hmac_key: createSecretKey(Buffer.alloc(32, 0x59)) });
  const other = accepted(r, changedSecret); assert.notEqual(other.key_digest, first.key_digest, 'HMAC_MUST_DEPEND_ON_SECRET');
  assert.equal(other.request_digest, first.request_digest);
  const relabelled = accepted(r, createWriteFingerprinter({ ...config(), key_version: 'synthetic-v2' }));
  assert.equal(relabelled.key_digest, first.key_digest); assert.equal(relabelled.request_digest, first.request_digest);
  assert.notDeepEqual(relabelled, first, 'VERSION_RELABEL_IS_NOT_SECRET_ROTATION_OR_A_LOOKUP_PROOF');
});

test('K17 Owner Actor and operation are separate lookup tuple fields not self authenticated claims', () => {
  const r = request('knowledge.review'), first = accepted(r);
  for (const who of [{ ...identity, owner_id: id(50) }, { ...identity, actor_id: id(51) }]) {
    const f = accepted(r, api, who); assert.notDeepEqual(f, first); assert.equal(f.key_digest, first.key_digest); assert.equal(f.request_digest, first.request_digest);
  }
  const deprecate = accepted(request('knowledge.deprecate')); assert.equal(deprecate.key_digest, first.key_digest); assert.notEqual(deprecate.operation, first.operation);
  const forgedButShaped = api.fingerprint(encode(r), { owner_id: id(999), actor_id: id(998) });
  assert.equal(forgedButShaped.valid, true); assert.equal(forgedButShaped.authorization_granted, false, 'FORMAT_VALID_IDENTITY_IS_NOT_AUTHENTICATION');
});

test('K18 constructor captures immutable KeyObject material rather than mutable config or exported copies', () => {
  const c = config(), instance = createWriteFingerprinter(c), r = request('knowledge.review'), first = accepted(r, instance);
  c.key_version = 'synthetic-changed'; c.hmac_key = createSecretKey(Buffer.alloc(32, 0x60));
  secret.export().fill(0); assert.deepEqual(accepted(r, instance), first); assert(Object.isFrozen(instance));
});

test('K19 duplicate keys bad UTF8 malformed documents and precision loss cannot get fingerprints', () => {
  const text = JSON.stringify(request('knowledge.propose'));
  for (const input of [bytes(text.replace('"operation":', '"operation":"knowledge.get","operation":')),
    bytes(text.replace('"operation":', '"\\u006fperation":"knowledge.get","operation":')), bytes(text + '{}'), bytes(text.slice(0, -1)),
    Buffer.from([0xc3, 0x28]), rawPayload('0.10000000000000001'), rawPayload('9007199254740992'), rawPayload('333333333.33333329'),
    rawPayload('"\\ud800"'), rawPayload('"\\u0000"')]) rejected(input);
});

test('K20 complete envelope validation remains required before fingerprinting any accepted fields', () => {
  const base = request('knowledge.review');
  for (const change of [r => { delete r.idempotency_key; }, r => { r.idempotency_key = 'short'; }, r => { r.authorization = 'Bearer synthetic-not-a-credential'; },
    r => { r.owner_id = identity.owner_id; }, r => { r.context.actor_id = identity.actor_id; }, r => { r.operation = 'arbitrary.execute'; }, r => { delete r.body.expected_version; }]) {
    const r = structuredClone(base); change(r); rejected(encode(r));
  }
  const otherVersion = structuredClone(base); otherVersion.api_version = '9.9'; rejected(encode(otherVersion), 'UNSUPPORTED_VERSION');
});

test('K21 missing malformed accessor and nonplain identity inputs never become lookup authority', () => {
  const input = encode(request('knowledge.review')); let invoked = false;
  const accessor = { actor_id: identity.actor_id }; Object.defineProperty(accessor, 'owner_id', { enumerable: true, get() { invoked = true; return identity.owner_id; } });
  for (const who of [undefined, null, {}, { ...identity, owner_id: 'not-an-id' }, { ...identity, actor_id: identity.actor_id.toUpperCase() + 'A' },
    { ...identity, session_id: id(80) }, { ...identity, [Symbol('unexpected')]: true }, Object.assign(Object.create(null), identity), accessor]) rejected(input, 'IDENTITY_CONTEXT_INVALID', who);
  assert.equal(invoked, false);
});

test('K22 explicit bounded key configuration rejects raw secrets accessors and wrong key types', () => {
  let invoked = false; const accessor = { key_version: 'synthetic-v1' };
  Object.defineProperty(accessor, 'hmac_key', { enumerable: true, get() { invoked = true; return secret; } });
  const privateKey = generateKeyPairSync('ec', { namedCurve: 'prime256v1' }).privateKey;
  for (const c of [null, {}, { hmac_key: secret }, { ...config(), key_version: '' }, { ...config(), key_version: 'x'.repeat(33) },
    { ...config(), key_version: 'Not Canonical' }, { ...config(), unexpected: true }, { ...config(), [Symbol('extra')]: true },
    { ...config(), hmac_key: material }, { ...config(), hmac_key: createSecretKey(Buffer.alloc(16)) }, { ...config(), hmac_key: privateKey }, accessor]) {
    assert.throws(() => createWriteFingerprinter(c), e => e instanceof assert.AssertionError && e.code === 'ERR_ASSERTION');
  }
  assert.equal(invoked, false);
});

test('K23 exact raw byte edge is accepted but a larger body is never normalized into budget', () => {
  const r = request('knowledge.review'), plain = encode(r), exact = Buffer.concat([plain, Buffer.alloc(manifest.transport.request_bytes_max - plain.length, 32)]);
  assert.deepEqual(acceptedRaw(exact), accepted(r)); rejected(Buffer.concat([exact, bytes(' ')]));
});

test('K24 prototype constructor and toJSON names remain inert JSON data without executing anything', () => {
  const payload = '{"toJSON":"not-a-hook","constructor":{"prototype":{"synthetic":true}},"__proto__":{"synthetic":true}}';
  const expected = '{"__proto__":{"synthetic":true},"constructor":{"prototype":{"synthetic":true}},"toJSON":"not-a-hook"}';
  assert.equal(acceptedRaw(rawPayload(payload)).request_digest, sha(proposeText(expected))); assert.equal(Object.prototype.synthetic, undefined);
  const r = payloadRequest({ owner_id: id(90), command: 'synthetic inert text' }); assert.equal(api.fingerprint(encode(r), identity).authorization_granted, false);
});

test('K25 source reference order versions and optional extensions cannot silently disappear', () => {
  const r = request('knowledge.propose'); r.body.record.source_refs = [{ id: id(61), version: 1 }, { id: id(62), version: 1 }];
  const first = accepted(r); r.body.record.source_refs.reverse(); assert.notEqual(accepted(r).request_digest, first.request_digest);
  const reordered = accepted(r); r.body.record.source_refs[0].version = 2; assert.notEqual(accepted(r).request_digest, reordered.request_digest);
  const without = accepted(r); r.body.record.extensions = {}; assert.notEqual(accepted(r).request_digest, without.request_digest);
  const empty = accepted(r); r.body.record.extensions = { 'example:flags': [true, false, null, 0.1] }; assert.notEqual(accepted(r).request_digest, empty.request_digest);
});

test('K26 only actual stable byte profiles are accepted and shadowed accessors are not evaluated', () => {
  const b = encode(request('knowledge.review')), first = acceptedRaw(b); assert.deepEqual(acceptedRaw(new Uint8Array(b)), first);
  let invoked = false; const shadowed = Buffer.from(b);
  for (const name of ['length', 'buffer', 'byteLength']) Object.defineProperty(shadowed, name, { get() { invoked = true; throw new Error('SYNTHETIC_PRIVATE_ACCESSOR'); } });
  assert.deepEqual(acceptedRaw(shadowed), first); assert.equal(invoked, false);
  const shared = new Uint8Array(new SharedArrayBuffer(b.length)); shared.set(b);
  const detached = new Uint8Array(b); structuredClone(detached.buffer, { transfer: [detached.buffer] });
  for (const input of [JSON.stringify(request('knowledge.review')), request('knowledge.review'), new DataView(b.buffer), new Uint16Array(4), shared, detached]) rejected(input);
});

test('K27 outputs are immutable protected metadata without body raw key credential or correlation echoes', () => {
  const r = payloadRequest({ marker: 'SYNTHETIC_BODY_DO_NOT_ECHO' }), out = api.fingerprint(encode(r), identity), text = JSON.stringify(out);
  assert.equal(out.valid, true); assert.equal(out.authorization_granted, false); assert(Object.isFrozen(out) && Object.isFrozen(out.fingerprint));
  for (const fragment of ['SYNTHETIC_BODY_DO_NOT_ECHO', r.idempotency_key, r.request_id, 'hmac_key', 'receipt', 'committed', 'replayed']) assert(!text.includes(fragment));
  assert.throws(() => { out.fingerprint.owner_id = id(99); }, TypeError);
  assert.equal(out.fingerprint.owner_id, identity.owner_id); assert.equal(out.fingerprint.actor_id, identity.actor_id);
  assert.deepEqual(Object.keys(out.fingerprint).sort(), ['fingerprint_contract','api_version','owner_id','actor_id','operation','key_version','key_digest','request_digest'].sort());
});

test('K28 stateless hashing does not consume keys detect conflicts or claim committed execution', () => {
  const r = request('knowledge.review'), first = accepted(r); rejected(bytes('not JSON'));
  for (let i = 0; i < 20; i++) assert.deepEqual(accepted(r), first);
  r.body.decision = 'reject'; const conflictCandidate = api.fingerprint(encode(r), identity);
  assert.equal(conflictCandidate.valid, true); assert.equal(conflictCandidate.authorization_granted, false);
  assert.equal(conflictCandidate.fingerprint.key_digest, first.key_digest); assert.notEqual(conflictCandidate.fingerprint.request_digest, first.request_digest);
  // A future authorized ledger/coordinator must arbitrate this; a fingerprint alone is neither receipt nor replay protection.
  assert.deepEqual(accepted(request('knowledge.review')), first);
});

const upstream = JSON.parse(readFileSync(new URL('./jcs-vectors.json', import.meta.url), 'utf8'));
test('K29 pinned public JCS vectors match independently supplied canonical payload bytes', () => {
  assert.equal(upstream.commit, '32a48195b9b20fe67b1795e39e4509f14d860b45');
  assert.deepEqual(upstream.vectors.map(v => v.name), ['arrays', 'french', 'structures', 'unicode', 'values', 'weird']);
  for (const vector of upstream.vectors) {
    for (const side of ['input', 'output']) {
      const item = vector[side], b = Buffer.from(item.utf8, 'utf8');
      assert.equal(item.path, `testdata/${side}/${vector.name}.json`);
      assert.equal(sha(b), item.sha256); assert.equal(createHash('sha1').update(`blob ${b.length}\0`).update(b).digest('hex'), item.git_blob);
    }
  }
  const acceptedVectors = upstream.vectors.filter(v => v.api_profile === 'accepted_as_payload'); assert.equal(acceptedVectors.length, 5);
  for (const vector of acceptedVectors) {
    const expected = sha(proposeText(vector.output.utf8));
    assert.equal(acceptedRaw(rawPayload(vector.input.utf8)).request_digest, expected, vector.name);
    assert.equal(acceptedRaw(rawPayload(vector.output.utf8)).request_digest, expected, vector.name);
  }
});

test('K30 full JCS values outside the stricter API numeric profile stay rejected not silently rounded', () => {
  const vector = upstream.vectors.find(v => v.name === 'values'); assert.equal(vector.api_profile, 'reject_precision_loss_and_unsafe_integer');
  rejected(rawPayload(vector.input.utf8)); rejected(rawPayload(vector.output.utf8));
  rejected(rawPayload('333333333.33333329')); rejected(rawPayload('1E30'));
  // The API profile is intentionally a subset of JCS; no generic unchecked canonicalizer is exported.
});

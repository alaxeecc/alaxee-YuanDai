import test, { before, beforeEach, afterEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { SignJWT, exportJWK, generateKeyPair } from 'jose';
import { startSyntheticCluster } from '../postgres/cluster.mjs';
import { contextA, withAdmin } from '../postgres/fixtures.mjs';
import { validateRequest, validateResponse, validateExchange, manifest } from '../memory-api/validate.mjs';
import { LIMITS } from '../memory-api/raw-json/decode.mjs';
import { request as contractRequest } from '../memory-api/raw-json/fixtures.mjs';
import { audience, requestContextA2, requestContextB } from './fixtures.mjs';
import { F, S, X, issuer, claims, requestContextA, install, reset, request, search, expectedA, visibleA, logicalState } from './read-api-fixtures.mjs';
import { createRawReadApi } from './raw-read-api.mjs';

let cluster, pool, keys, rogue, publicJWKS, api, leases = 0;
const header = { alg: 'ES256', kid: 'pi111-ephemeral-key', typ: 'JWT' };
const bytes = text => Buffer.from(text, 'utf8');
const encode = value => bytes(JSON.stringify(value));
const sign = (c = claims(), key = keys.privateKey) => new SignJWT(c).setProtectedHeader(header).sign(key);
const credential = async c => 'Bearer ' + await sign(c);
const makeApi = (options = {}) => createRawReadApi({ issuer, audience, publicJWKS,
  connect: async () => { leases++; return pool.connect(); }, ...options });
async function dispatch(r = request(), options = {}) {
  const { boundary = api, c = claims() } = options;
  const auth = Object.hasOwn(options, 'authorization') ? options.authorization : await credential(c);
  return boundary.dispatch(encode(r), auth);
}
function rejected(r, out, code) {
  assert.deepEqual(out, { api_version: '0.1', request_id: r?.request_id ?? null, operation: r?.operation ?? null,
    status: 'error', error: { code, retryable: code === 'UNAVAILABLE' } });
  assert.equal(validateResponse(out).valid, true);
  if (r) assert.equal(validateExchange(r, out).valid, true);
}
function success(r, out) {
  assert.equal(out.status, 'ok'); assert.equal(validateExchange(r, out).valid, true); return out.data;
}
function receiving(out) { assert.deepEqual(out, { valid: true, state: 'receiving', authorization_granted: false }); }
function bodyFailure(out, diagnostic) {
  assert.equal(out.valid, false); assert.equal(out.authorization_granted, false); assert.equal(out.diagnostic, diagnostic);
  rejected(null, out.response, 'INVALID_REQUEST');
}
async function noBindings() {
  for (const table of ['pi14_fixture.bindings', 'pi15_control.bound_sessions']) {
    const result = await cluster.admin.query(`SELECT count(*)::integer AS n FROM ${table} WHERE session_login='pi15_gateway'`);
    assert.equal(result.rows[0].n, 0, 'REQUEST_BINDING_LEAK');
  }
}
async function firstPage(boundary = api) {
  const r = search(), out = await dispatch(r, { boundary }); success(r, out); assert.notEqual(out.data.next_cursor, null); return out;
}
async function revokeSession() {
  await cluster.admin.query("UPDATE pi15_control.sessions SET state='revoked' WHERE issuer=$1 AND subject=$2 AND session_id=$3", [issuer, S.subjectA, S.sessionA]);
}
before(async () => {
  assert.equal(process.env.PI14_SQL_CONTROL, undefined);
  cluster = await startSyntheticCluster(); pool = await install(cluster);
  keys = await generateKeyPair('ES256'); rogue = await generateKeyPair('ES256');
  publicJWKS = { keys: [{ ...await exportJWK(keys.publicKey), kid: header.kid, alg: 'ES256', use: 'sig' }] };
  console.log('PI111_META ' + JSON.stringify({ engine: cluster.engine, ...cluster.settings, jose: '6.2.17',
    entry: 'raw bytes and bounded manual chunks -> API 0.1 -> ES256 -> current registered identity -> controlled SQL',
    transport: 'in-process and owned Unix socket only; no TCP/HTTP', gateway_is_trusted: true }));
});
beforeEach(async () => { await reset(cluster); leases = 0; api = makeApi(); });
afterEach(noBindings);
after(async () => { try { if (pool) await pool.end(); } finally { if (cluster) await cluster.stop(); } });

test('Q01 signed raw get returns the complete actually stored synthetic Record', async () => {
  const r = request(); assert.deepEqual(success(r, await dispatch(r)).item, expectedA()); assert.equal(leases, 1);
});

test('Q02 raw search pages contain only authorized whole Records without gaps', async () => {
  const items = []; let cursor = null, pages = 0;
  do {
    const r = search({ cursor, requestId: F.id(920 + pages) }), out = await dispatch(r);
    items.push(...success(r, out).items); cursor = out.data.next_cursor; pages++; assert(pages <= 10);
  } while (cursor !== null);
  assert.deepEqual(items.map(i => i.record_id), visibleA); assert.equal(pages, 3);
  assert(items.every(i => i.owner_id === F.ownerA)); assert.equal(new Set(items.map(i => i.revision_id)).size, items.length);
});

test('Q03 complete valid bytes without a separate identity cannot read or acquire SQL', async () => {
  const unsafeAuth = { toString() { assert.fail('AUTH_COERCION_MUST_NOT_RUN'); } };
  for (const r of [request(), search()]) for (const authorization of [undefined, null, 1, unsafeAuth, '', 'Basic unused', 'Bearer a.b.c']) {
    rejected(r, await dispatch(r, { authorization }), 'UNAUTHENTICATED');
  }
  assert.equal(leases, 0);
});

test('Q04 body credentials and self asserted authority cannot replace transport identity', async () => {
  const auth = await credential();
  for (const mutate of [r => { r.authorization = auth; }, r => { r.owner_id = F.ownerB; },
    r => { r.context.actor_id = F.actorB; }, r => { r.context.session_id = S.sessionB; },
    r => { r.context.scope.grant = '*'; }, r => { r.body.policy_version = 1; }]) {
    const r = request(); mutate(r); rejected(null, await api.dispatch(encode(r), auth), 'INVALID_REQUEST');
  }
  assert.equal(leases, 0);
});

test('Q05 tampered and untrusted signatures fail at the real composed verifier', async () => {
  const token = await sign(), parts = token.split('.');
  parts[1] = bytes(JSON.stringify(claims({ subject: S.subjectB, session: S.sessionB }))).toString('base64url');
  for (const token of [parts.join('.'), await sign(claims(), rogue.privateKey)]) {
    const r = request(); rejected(r, await dispatch(r, { authorization: 'Bearer ' + token }), 'UNAUTHENTICATED');
  }
  assert.equal(leases, 0);
});

test('Q06 signed privilege claims do not change the server registered Owner or Actor', async () => {
  const c = claims({ owner_id: F.ownerB, actor_id: F.actorB, role: 'admin', credential_epoch: 99, grant: '*' });
  const r = request(); assert.deepEqual(success(r, await dispatch(r, { c })).item, expectedA());
  const hidden = request({ record: F.itemB }); rejected(hidden, await dispatch(hidden, { c }), 'NOT_FOUND');
});

test('Q07 revoked still unexpired credentials deny raw get search and continuation', async () => {
  const cursor = (await firstPage()).data.next_cursor, c = claims(), authorization = await credential(c);
  assert(c.exp > Math.floor(Date.now() / 1000)); await revokeSession();
  for (const r of [request(), search(), search({ cursor })]) rejected(r, await dispatch(r, { authorization }), 'UNAUTHENTICATED');
});

test('Q08 another entry of one Owner retains its own project and Actor permissions', async () => {
  const c = claims({ session: S.sessionA2 }), allowed = request({ context: requestContextA2, record: F.itemBeta });
  assert.equal(success(allowed, await dispatch(allowed, { c })).item.record_id, F.itemBeta);
  const hidden = request({ context: requestContextA2 }); rejected(hidden, await dispatch(hidden, { c }), 'NOT_FOUND');
  rejected(allowed, await dispatch(allowed), 'FORBIDDEN');
});

test('Q09 another Owner cannot borrow a cursor even when epoch numbers coincide', async () => {
  await cluster.admin.query('UPDATE pi14_core.principals b SET policy_epoch=a.policy_epoch,data_epoch=a.data_epoch FROM pi14_core.principals a WHERE a.owner_id=$1 AND b.owner_id=$2', [F.ownerA, F.ownerB]);
  const cursor = (await firstPage()).data.next_cursor, r = search({ cursor, context: requestContextB });
  rejected(r, await dispatch(r, { c: claims({ subject: S.subjectB, session: S.sessionB }) }), 'STALE_CURSOR');
});

test('Q10 same Owner other Actor cannot borrow a raw search cursor', async () => {
  const cursor = (await firstPage()).data.next_cursor, r = search({ cursor, context: requestContextA2 });
  rejected(r, await dispatch(r, { c: claims({ session: S.sessionA2 }) }), 'STALE_CURSOR');
});

test('Q11 same Actor separate registered session cannot borrow a raw search cursor', async () => {
  const cursor = (await firstPage()).data.next_cursor, r = search({ cursor });
  rejected(r, await dispatch(r, { c: claims({ session: X.sameActorSession }) }), 'STALE_CURSOR');
});

test('Q12 separate raw entry instances do not share cursor capability maps', async () => {
  const cursor = (await firstPage()).data.next_cursor, r = search({ cursor });
  rejected(r, await dispatch(r, { boundary: makeApi() }), 'STALE_CURSOR');
});

test('Q13 changed query filter limit or complete context cannot reuse a cursor', async () => {
  const cursor = (await firstPage()).data.next_cursor;
  for (const options of [{ query: 'Read' }, { filter: { domains: ['engineering'] } }, { limit: 3 },
    { context: { ...requestContextA, scope: { ...requestContextA.scope, task_id: F.task } } }]) {
    const r = search({ cursor, ...options }); rejected(r, await dispatch(r), 'STALE_CURSOR');
  }
});

test('Q14 current Grant removal is a refusal not cached or empty success', async () => {
  const r = search(); success(r, await dispatch(r));
  await cluster.admin.query("UPDATE pi14_core.grants SET actions=ARRAY['read'] WHERE grant_id=$1", [F.grantA]);
  rejected(r, await dispatch(r), 'FORBIDDEN'); success(request(), await dispatch());
});

test('Q15 unsupported stored Source Evidence and verification metadata block the whole raw result', async () => {
  for (const column of ['source_refs', 'evidence_refs', 'verification_at']) {
    await cluster.admin.query(`UPDATE pi16_core.revision_metadata SET ${column}=${column === 'verification_at' ? "'2025-01-03Z'" : '$2::jsonb'} WHERE record_id=$1`,
      column === 'verification_at' ? [F.itemA] : [F.itemA, JSON.stringify([{ id: F.other, version: 1 }])]);
    for (const r of [request(), search()]) rejected(r, await dispatch(r), 'UNAVAILABLE');
    await cluster.admin.query(`UPDATE pi16_core.revision_metadata SET ${column}=${column === 'verification_at' ? 'NULL' : "'[]'::jsonb"} WHERE record_id=$1`, [F.itemA]);
  }
});

test('Q16 missing stored metadata is an integrity failure never an invented Record', async () => {
  await cluster.admin.query('DELETE FROM pi16_core.revision_metadata WHERE record_id=$1', [F.itemA]);
  for (const r of [request(), search()]) rejected(r, await dispatch(r), 'INTEGRITY_ERROR');
});

test('Q17 hidden and missing IDs look alike while a permitted empty search stays honest', async () => {
  const hidden = request({ record: F.itemB }), missing = request({ record: F.other });
  const a = await dispatch(hidden), b = await dispatch(missing); rejected(hidden, a, 'NOT_FOUND'); rejected(missing, b, 'NOT_FOUND'); assert.deepEqual(a, b);
  const r = search({ query: 'no matching synthetic content' }); assert.deepEqual(success(r, await dispatch(r)), { items: [], next_cursor: null });
});

test('Q18 raw duplicate and escaped duplicate keys are rejected before checkout', async () => {
  const text = JSON.stringify(request()), auth = await credential();
  for (const input of [text.replace('"operation":', '"operation":"knowledge.search","operation":'),
    text.replace('"operation":', '"\\u006fperation":"knowledge.get","operation":'),
    text.replace('"record_id":', `"record_id":"${F.itemB}","record_id":`)]) {
    rejected(null, await api.dispatch(bytes(input), auth), 'INVALID_REQUEST');
  }
  assert.equal(leases, 0);
});

test('Q19 malformed UTF8 JSON and silently rounded numeric lexemes never reach SQL', async () => {
  const auth = await credential(), text = JSON.stringify(search());
  for (const input of [Buffer.from([0xc3, 0x28]), bytes(text + '{}'), bytes(text.slice(0, -1)),
    bytes(text.replace('"limit":2', '"limit":2.0000000000000001')), bytes(text.replace('sample', '\\u0000'))]) {
    rejected(null, await api.dispatch(input, auth), 'INVALID_REQUEST');
  }
  assert.equal(leases, 0);
});

test('Q20 actual raw byte cap applies before parsing including harmless whitespace', async () => {
  const r = request(), plain = JSON.stringify(r), auth = await credential();
  const exact = bytes(plain + ' '.repeat(LIMITS.raw_bytes - Buffer.byteLength(plain)));
  assert.equal(exact.length, LIMITS.raw_bytes); assert.deepEqual(success(r, await api.dispatch(exact, auth)).item, expectedA());
  rejected(null, await api.dispatch(Buffer.concat([exact, bytes(' ')]), auth), 'INVALID_REQUEST'); assert.equal(leases, 1);
});

test('Q21 all nine other valid contract operations remain disabled before SQL', async () => {
  const auth = await credential(); let disabled = 0;
  for (const operation of Object.keys(manifest.operations)) if (!['knowledge.get', 'knowledge.search'].includes(operation)) {
    const r = contractRequest(operation); assert.equal(validateRequest(r).valid, true);
    rejected(r, await api.dispatch(encode(r), auth), 'INVALID_REQUEST'); disabled++;
  }
  assert.equal(disabled, 9); assert.equal(leases, 0);
});

test('Q22 unknown versions and invalid envelopes never reflect unaccepted correlation fields', async () => {
  const r = { ...request(), api_version: '9.9' };
  rejected(null, await dispatch(r), 'UNSUPPORTED_VERSION');
  rejected(null, await dispatch({ ...r, owner_id: F.ownerA }), 'INVALID_REQUEST');
  rejected(null, await dispatch({ ...request(), operation: 'arbitrary.execute' }), 'INVALID_REQUEST'); assert.equal(leases, 0);
});

test('Q23 a complete buffered JSON document cannot dispatch until trusted EOF finish', async () => {
  const r = request(), body = api.createBody(); receiving(body.write(encode(r))); assert.equal(leases, 0);
  receiving(body.write(bytes(' \n'))); assert.equal(leases, 0);
  assert.deepEqual(success(r, await body.finish(await credential())).item, expectedA()); assert.equal(leases, 1);
});

test('Q24 byte chunks may split every multibyte codepoint without changing the request', async () => {
  const query = '合成☃';
  await withAdmin(cluster, contextA, c => c.query('UPDATE pi14_core.revisions SET title=$1 WHERE record_id=$2', ['Read sample ' + query, F.itemA]));
  const r = search({ query }), body = api.createBody(), input = encode(r);
  for (const octet of input) receiving(body.write(new Uint8Array([octet])));
  assert.equal(leases, 0); const out = await body.finish(await credential());
  assert.deepEqual(success(r, out).items.map(i => i.record_id), [F.itemA]); assert.equal(out.data.items[0].title, 'Read sample ' + query);
});

test('Q25 accepted input chunks are copied not borrowed mutable storage', async () => {
  const r = request(), body = api.createBody(), input = encode(r); receiving(body.write(input)); input.fill(0);
  assert.deepEqual(success(r, await body.finish(await credential())).item, expectedA());
});

test('Q26 cumulative overflow terminally rejects even an otherwise complete valid prefix', async () => {
  const r = request(), body = api.createBody(), input = encode(r), auth = await credential();
  receiving(body.write(input)); receiving(body.write(bytes(' '.repeat(LIMITS.raw_bytes - input.length))));
  bodyFailure(body.write(bytes(' ')), 'RAW_BYTES_EXCEEDED');
  rejected(null, await body.finish(auth), 'INVALID_REQUEST'); bodyFailure(body.write(new Uint8Array()), 'BODY_STATE_INVALID');
  bodyFailure(body.abort(), 'BODY_STATE_INVALID'); assert.equal(leases, 0);
});

test('Q27 abort consumes the body without dispatch or later authenticated replay', async () => {
  const body = api.createBody(); receiving(body.write(encode(request()))); bodyFailure(body.abort(), 'BODY_ABORTED');
  rejected(null, await body.finish(await credential()), 'INVALID_REQUEST'); bodyFailure(body.write(bytes('{}')), 'BODY_STATE_INVALID');
  bodyFailure(body.abort(), 'BODY_STATE_INVALID'); assert.equal(leases, 0);
});

test('Q28 concurrent finish calls dispatch once and cannot replay the accepted request', async () => {
  const r = request(), body = api.createBody(), auth = await credential(); receiving(body.write(encode(r)));
  const first = body.finish(auth), second = body.finish(auth); bodyFailure(body.abort(), 'BODY_STATE_INVALID');
  bodyFailure(body.write(bytes(' ')), 'BODY_STATE_INVALID');
  const [a, b] = await Promise.all([first, second]); assert.deepEqual(success(r, a).item, expectedA()); rejected(null, b, 'INVALID_REQUEST'); assert.equal(leases, 1);
});

test('Q29 missing finish credentials consume the body and cannot be supplied by a retry', async () => {
  const r = request(), auth = await credential(), body = api.createBody(auth); receiving(body.write(encode(r)));
  rejected(r, await body.finish(), 'UNAUTHENTICATED'); rejected(null, await body.finish(auth), 'INVALID_REQUEST'); assert.equal(leases, 0);
});

test('Q30 a session revoked while bytes are buffered is checked at finish not at write', async () => {
  const r = request(), body = api.createBody(), auth = await credential(); receiving(body.write(encode(r))); assert.equal(leases, 0);
  await revokeSession(); rejected(r, await body.finish(auth), 'UNAUTHENTICATED'); assert.equal(leases, 1);
});

test('Q31 a Grant revoked while bytes are buffered cannot publish selected content', async () => {
  const r = search(), body = api.createBody(); receiving(body.write(encode(r)));
  await cluster.admin.query("UPDATE pi14_core.grants SET state='revoked' WHERE grant_id=$1", [F.grantA]);
  rejected(r, await body.finish(await credential()), 'FORBIDDEN'); assert.equal(leases, 1);
});

test('Q32 buffered context cannot make identity B borrow identity A authority', async () => {
  const r = request(), body = api.createBody(), authB = await credential(claims({ subject: S.subjectB, session: S.sessionB }));
  receiving(body.write(encode(r))); rejected(r, await body.finish(authB), 'FORBIDDEN');
  const b = request({ context: requestContextB, record: F.itemB }), other = api.createBody(); receiving(other.write(encode(b)));
  assert.equal(success(b, await other.finish(authB)).item.owner_id, F.ownerB);
});

test('Q33 mixed concurrent raw and chunked requests never share pooled identity bindings', async () => {
  const pid = (await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid;
  const authA = await credential(), authB = await credential(claims({ subject: S.subjectB, session: S.sessionB }));
  const requests = Array.from({ length: 8 }, (_, i) => i % 2 ? request({ context: requestContextB, record: F.itemB }) : search());
  const outputs = await Promise.all(requests.map((r, i) => {
    const auth = i % 2 ? authB : authA;
    if (i % 3) return api.dispatch(encode(r), auth);
    const body = api.createBody(); receiving(body.write(encode(r))); return body.finish(auth);
  }));
  for (let i = 0; i < outputs.length; i++) {
    const data = success(requests[i], outputs[i]);
    if (i % 2) assert.equal(data.item.owner_id, F.ownerB); else assert(data.items.every(v => v.owner_id === F.ownerA));
  }
  assert.equal((await pool.query('SELECT pg_backend_pid() AS pid')).rows[0].pid, pid);
});

test('Q34 composed reads and disabled writes leave logical content and governance unchanged', async () => {
  const before = await logicalState(cluster);
  for (const r of [request(), search(), request({ record: F.itemB })]) await dispatch(r);
  for (const operation of ['knowledge.propose', 'knowledge.delete', 'consent.revoke']) {
    const r = contractRequest(operation); rejected(r, await dispatch(r), 'INVALID_REQUEST');
  }
  assert.deepEqual(await logicalState(cluster), before);
});

test('Q35 connection failures return only fixed correlated errors without fallback content', async () => {
  let attempts = 0;
  const boundary = makeApi({ connect: async () => { attempts++; throw new Error('SYNTHETIC_PRIVATE_CONNECTION_FRAGMENT'); } });
  const r = request(); rejected(r, await dispatch(r, { boundary }), 'UNAVAILABLE');
  const body = boundary.createBody(); receiving(body.write(encode(r))); rejected(r, await body.finish(await credential()), 'UNAVAILABLE');
  assert.equal(attempts, 2); assert.deepEqual(success(r, await dispatch(r)).item, expectedA());
});

test('Q36 invalid partial or nonbyte input cannot dispatch a prefix or poison a new body', async () => {
  const auth = await credential(), text = JSON.stringify(request());
  for (const input of [bytes(text.slice(0, -1)), bytes(text + '!')]) {
    const body = api.createBody(); receiving(body.write(input)); rejected(null, await body.finish(auth), 'INVALID_REQUEST');
    rejected(null, await body.finish(auth), 'INVALID_REQUEST');
  }
  const body = api.createBody(); bodyFailure(body.write(text), 'RAW_INPUT_INVALID');
  rejected(null, await body.finish(auth), 'INVALID_REQUEST'); assert.equal(leases, 0);
  const r = request(), clean = api.createBody(); receiving(clean.write(encode(r))); assert.deepEqual(success(r, await clean.finish(auth)).item, expectedA());
  assert.deepEqual(Object.keys(api).sort(), ['createBody', 'dispatch']); assert(Object.isFrozen(api) && Object.isFrozen(clean));
});

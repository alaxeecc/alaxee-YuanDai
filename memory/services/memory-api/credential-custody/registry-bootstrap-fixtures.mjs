/** OWNED LOCAL bootstrap harness. No host seed: all initial writes go through the NEW journal's stage(). */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import net from 'node:net';
import { randomBytes, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';

assert.equal(process.env.PI1_REGISTRY_BOOTSTRAP_TEST, 'fresh-local-registry-bootstrap-v1', 'USE_REGISTRY_BOOTSTRAP_RUNNER');
assert.equal(process.argv.length, 2, 'REGISTRY_BOOTSTRAP_TEST_NO_ARGUMENTS');
export const root = process.env.REGISTRY_BOOTSTRAP_TEST_ROOT;
const temporary = process.env.TMPDIR;
assert(typeof root === 'string' && typeof temporary === 'string' && path.dirname(root) === temporary
  && /^registry-bootstrap-state-/.test(path.basename(root)) && /^registry-bootstrap-local-/.test(path.basename(temporary)));
for (const [directory, marker] of [[temporary, 'owned-runner'], [root, 'owned-state']]) {
  const stat = fs.lstatSync(directory), mark = fs.lstatSync(path.join(directory, marker));
  assert(stat.isDirectory() && stat.uid === process.getuid() && (stat.mode & 0o777) === 0o700
    && mark.isFile() && mark.uid === process.getuid() && (mark.mode & 0o777) === 0o600);
}
let denials = 0, unexpected = 0, calls = 0;
const connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  const option = Array.isArray(args[0]) ? args[0][0] : args[0];
  const socket = typeof option === 'string' ? option : option?.path;
  const host = typeof option === 'number' ? (typeof args[1] === 'string' ? args[1] : 'localhost')
    : option?.host ?? option?.hostname ?? 'localhost';
  if (socket ? !path.resolve(socket).startsWith(temporary + path.sep) : !['127.0.0.1', '::1', 'localhost'].includes(host)) {
    denials++; throw new Error('REGISTRY_BOOTSTRAP_EXTERNAL_NETWORK_FORBIDDEN');
  }
  return connect.apply(this, args);
};
// Install the outbound tripwire before loading the dependency graph. Not an OS sandbox or malicious-host boundary.
const { SignJWT, generateKeyPair, exportJWK } = await import('jose');
const { createRegistryCredentialPolicy, REGISTRY_PROFILE, REGISTRY_SINGLETON } = await import('./registry-policy.mjs');
const { Miniflare, Log, LogLevel, Response: LocalResponse } = await import('miniflare');
const { build, stop: stopCompiler } = await import('esbuild');
const open = new Set(); let built = false;
export const counters = () => ({ network_denials: denials, unexpected_outbound: unexpected, synthetic_refresh_calls: calls, open_runtimes: open.size });
export const jsonResponse = value => new LocalResponse(typeof value === 'string' ? value : JSON.stringify(value),
  { status: 200, headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } });
export const rawResponse = (body, init) => new LocalResponse(body, init);
export async function fixture() {
  const keys = await generateKeyPair('ES256', { extractable: false });
  const config = { enabled: true, origin: 'https://registry-bootstrap.synthetic.invalid', apiKey: 'sb_publishable_synthetic_registry_bootstrap',
    subject: randomUUID(), sessionId: randomUUID(), generation: randomUUID(), credentialEpoch: 1, validUntil: Math.floor(Date.now() / 1000) + 7200,
    wrapKeyId: 'local-synthetic-registry-bootstrap', publicJWKS: { keys: [{ ...await exportJWK(keys.publicKey),
      kid: 'synthetic-bootstrap-auth', alg: 'ES256', use: 'sig' }] } };
  const sign = claims => new SignJWT(claims).setProtectedHeader({ alg: 'ES256', kid: 'synthetic-bootstrap-auth', typ: 'JWT' }).sign(keys.privateKey);
  const claims = () => ({ iss: config.origin + '/auth/v1', sub: config.subject, session_id: config.sessionId, aud: 'authenticated',
    role: 'pi1_memory_rpc_gateway_v1', is_anonymous: false, aal: 'aal1', iat: Math.floor(Date.now() / 1000) - 2,
    exp: Math.floor(Date.now() / 1000) + 240, pi1_registry_gateway: { profile: REGISTRY_PROFILE, authority: 'project_registry',
      generation: config.generation, credential_epoch: config.credentialEpoch } });
  return { config, wrappingKey: randomBytes(32).toString('base64url'),
    refreshToken: 'synthetic-initial-refresh-' + randomBytes(24).toString('hex'),
    nextRefresh: 'synthetic-next-refresh-' + randomBytes(24).toString('hex'),
    token: changes => sign({ ...claims(), ...changes }),
    ordinaryAccess: () => {
      const value = { ...claims(), role: 'authenticated', exp: Math.floor(Date.now() / 1000) + 3600 };
      delete value.pi1_registry_gateway; return sign(value);
    },
  };
}
export function tokenResponse(f, accessToken, refreshToken = f.nextRefresh) {
  return { access_token: accessToken, refresh_token: refreshToken, token_type: 'bearer',
    expires_in: 3600, expires_at: Math.floor(Date.now() / 1000) + 3600, user: { id: 'synthetic-only-not-identity-proof' } };
}
export async function runtime(f, { directory, configuration = f?.config, wrappingKey = f?.wrappingKey, handler, syncAckLoss } = {}) {
  if (!built) {
    try {
      await build({ entryPoints: { worker: fileURLToPath(new URL('./registry-bootstrap-worker-fixture.mjs', import.meta.url)),
        driver: fileURLToPath(new URL('./registry-bootstrap-driver-fixture.mjs', import.meta.url)) }, outdir: root, outExtension: { '.js': '.mjs' },
        bundle: true, format: 'esm', platform: 'browser', target: 'es2022', conditions: ['workerd', 'worker', 'browser'],
        external: ['cloudflare:workers', 'node:buffer'], inject: [fileURLToPath(new URL('./worker-buffer.mjs', import.meta.url))], logLevel: 'silent' });
      for (const name of ['worker.mjs', 'driver.mjs']) fs.chmodSync(path.join(root, name), 0o600);
      built = true;
    } finally { stopCompiler(); }
  }
  directory ??= fs.mkdtempSync(path.join(root, 'store-')); fs.chmodSync(directory, 0o700);
  assert(path.dirname(directory) === root && /^store-/.test(path.basename(directory)) && !fs.lstatSync(directory).isSymbolicLink());
  const bindings = {};
  if (configuration !== undefined) bindings.LOCAL_BOOTSTRAP_CONFIGURATION = JSON.stringify(configuration);
  if (wrappingKey !== undefined) bindings.LOCAL_BOOTSTRAP_WRAPPING_KEY = wrappingKey;
  if (syncAckLoss !== undefined) bindings.LOCAL_SYNTHETIC_SYNC_ACK_LOSS = syncAckLoss;
  const mf = new Miniflare({ host: '127.0.0.1', port: 0, inspectorPort: 0, cf: false, log: new Log(LogLevel.NONE),
    unsafeInspectDurableObjects: true, // LOCAL SQL faults/inspection ONLY, never a production binding or initial seed.
    durableObjectsPersist: directory,
    workers: [{ name: 'registry-bootstrap-local', modules: true, modulesRoot: root, scriptPath: path.join(root, 'worker.mjs'),
      compatibilityDate: '2026-07-30', compatibilityFlags: ['nodejs_compat'], bindings,
      durableObjects: { LOCAL_REGISTRY_BOOTSTRAP: { className: 'LocalRegistryBootstrapFixture', useSQLite: true } },
      outboundService: async request => {
        if (request.url !== 'https://registry-bootstrap.synthetic.invalid/auth/v1/token?grant_type=refresh_token' || request.method !== 'POST') {
          unexpected++; throw new Error('REGISTRY_BOOTSTRAP_UNEXPECTED_OUTBOUND');
        }
        calls++;
        assert.equal(request.headers.get('apikey'), 'sb_publishable_synthetic_registry_bootstrap');
        assert.equal(request.headers.get('content-type'), 'application/json');
        const op = request.headers.get('x-local-pending-sync-op'); assert.match(op, /^[0-9a-f-]{36}$/);
        const input = await request.json(); assert.deepEqual(Object.keys(input), ['refresh_token']);
        assert.equal(typeof input.refresh_token, 'string');
        if (handler === undefined) { unexpected++; throw new Error('REGISTRY_BOOTSTRAP_NO_EXCHANGE_EXPECTED'); }
        return handler(input, { operationId: op });
      },
    }, { name: 'registry-bootstrap-driver', modules: true, modulesRoot: root, scriptPath: path.join(root, 'driver.mjs'),
      compatibilityDate: '2026-07-30', compatibilityFlags: ['nodejs_compat'],
      durableObjects: { LOCAL_REGISTRY_BOOTSTRAP: { className: 'LocalRegistryBootstrapFixture', scriptName: 'registry-bootstrap-local', useSQLite: true } },
      outboundService: () => { unexpected++; throw new Error('REGISTRY_BOOTSTRAP_DRIVER_OUTBOUND_FORBIDDEN'); },
    }] });
  open.add(mf);
  try { await mf.ready; }
  catch (startupError) {
    try { await mf.dispose(); } finally { open.delete(mf); }
    throw startupError;
  }
  const namespace = await mf.getDurableObjectNamespace('LOCAL_REGISTRY_BOOTSTRAP'), id = namespace.idFromName(REGISTRY_SINGLETON);
  const httpStub = namespace.get(id), driver = await mf.getWorker('registry-bootstrap-driver');
  async function invoke(operation, args = [], name = REGISTRY_SINGLETON) {
    const result = await driver.fetch('https://unrouted-registry-driver.synthetic.invalid/', {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ operation, args, name }) });
    const data = await result.json();
    if (!data.ok) throw new Error(data.message);
    assert.equal(result.status, 200); return data.value;
  }
  const stub = Object.fromEntries(['status', 'stage', 'attempt', 'isolateLocally', 'syncTrace', 'credentials', 'enrol', 'reset']
    .map(method => [method, (...args) => invoke(method, args)]));
  const storage = await mf.unsafeGetDurableObjectStorage('registry-bootstrap-local', 'LocalRegistryBootstrapFixture', { name: REGISTRY_SINGLETON });
  const row = async () => (await storage.exec('SELECT * FROM registry_bootstrap_v1'))[0];
  const policy = () => createRegistryCredentialPolicy(JSON.stringify(configuration), wrappingKey, id.toString());
  async function assertInitial(expected = f.refreshToken) {
    const r = await row(), p = await policy(); assert.equal(r.credential_version, 0); assert.equal(r.binding, p.binding);
    const key = await crypto.subtle.importKey('raw', Buffer.from(wrappingKey, 'base64url'), 'AES-GCM', false, ['decrypt']);
    const bytes = new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: Buffer.from(r.nonce, 'base64url'),
      additionalData: new TextEncoder().encode(JSON.stringify(['registry-bootstrap-initial.v1-local-candidate', p.binding, r.op_id, 1])) },
    key, Buffer.from(r.envelope, 'base64url')));
    try { assert.equal(JSON.parse(new TextDecoder().decode(bytes)).refreshToken === expected, true, 'INITIAL_SET_MISMATCH'); }
    finally { bytes.fill(0); }
  }
  async function assertStoredSet(accessToken, refreshToken = f.nextRefresh) {
    const r = await row(), p = await policy(); assert.equal(r.credential_version, 1); assert.equal(r.binding, p.binding);
    const value = await p.unseal({ version: r.credential_version, expires_at: r.expires_at, nonce: r.nonce, envelope: r.envelope });
    assert.equal(value.accessToken === accessToken && value.refreshToken === refreshToken, true, 'SEALED_SET_MISMATCH');
  }
  return { mf, namespace, directory, stub, storage, row, policy, assertInitial, assertStoredSet,
    otherStatus: name => invoke('status', [], name), fetch: (...args) => httpStub.fetch(...args),
    async close() { if (open.has(mf)) { await mf.dispose(); open.delete(mf); } },
  };
}
export async function disposeAll() {
  const results = await Promise.allSettled([...open].map(async mf => {
    await mf.dispose(); open.delete(mf);
  }));
  const errors = results.filter(r => r.status === 'rejected').map(r => r.reason);
  if (errors.length) throw new AggregateError(errors, 'REGISTRY_BOOTSTRAP_DISPOSAL_FAILED');
}
export function assertEncrypted(directory, secrets) {
  let files = 0;
  function visit(p) {
    const stat = fs.lstatSync(p); assert(!stat.isSymbolicLink());
    if (stat.isDirectory()) { for (const name of fs.readdirSync(p)) visit(path.join(p, name)); return; }
    assert(stat.isFile()); const body = fs.readFileSync(p); files++;
    for (const secret of secrets) assert.equal(body.includes(Buffer.from(secret)), false, 'PLAINTEXT_IN_LOCAL_PERSISTENCE');
  }
  visit(directory); assert(files > 0);
}

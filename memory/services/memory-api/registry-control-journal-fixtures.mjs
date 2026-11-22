/** LOCAL TEST harness: actual isolated workerd/SQLite journals, explicit MOCK external transport and synthetic Access tuple. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import net from 'node:net';
import { randomBytes, randomUUID } from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
assert.equal(process.env.PI1_REGISTRY_CONTROL_JOURNAL_TEST, 'fresh-local-control-journal-v1', 'USE_REGISTRY_CONTROL_JOURNAL_RUNNER');
assert.equal(process.argv.length, 2, 'REGISTRY_CONTROL_JOURNAL_TEST_NO_ARGUMENTS');
export const root = process.env.REGISTRY_CONTROL_JOURNAL_ROOT;
const parent = process.env.TMPDIR;
assert(typeof root === 'string' && typeof parent === 'string' && path.dirname(root) === parent
  && /^control-journal-state-/.test(path.basename(root)) && /^memory-rcj-/.test(path.basename(parent)));
for (const [directory, name] of [[parent, 'owned-runner'], [root, 'owned-state']]) {
  const s = fs.lstatSync(directory), m = fs.lstatSync(path.join(directory, name));
  assert(s.isDirectory() && !s.isSymbolicLink() && s.uid === process.getuid() && (s.mode & 0o777) === 0o700);
  assert(m.isFile() && !m.isSymbolicLink() && m.uid === process.getuid() && (m.mode & 0o777) === 0o600);
}
assert.equal(fs.readFileSync(path.join(parent, 'owned-runner'), 'utf8'), fs.readFileSync(path.join(root, 'owned-state'), 'utf8'));
let denials = 0, unexpected = 0, starts = 0, stops = 0, observations = 0, built = false;
const open = new Set(), connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  const o = Array.isArray(args[0]) ? args[0][0] : args[0], socket = typeof o === 'string' ? o : o?.path;
  const host = typeof o === 'number' ? (typeof args[1] === 'string' ? args[1] : 'localhost') : o?.host ?? o?.hostname ?? 'localhost';
  if (socket ? !path.resolve(socket).startsWith(parent + path.sep) : !['127.0.0.1', '::1', 'localhost'].includes(host)) {
    denials++; throw new Error('REGISTRY_CONTROL_JOURNAL_EXTERNAL_NETWORK_FORBIDDEN');
  }
  return connect.apply(this, args);
}; // Test-process tripwire, NOT an OS sandbox. Local Miniflare RPC sockets are necessary and confined to this owned harness.
const cc = createRequire(new URL('./credential-custody/package.json', import.meta.url)), identity = createRequire(new URL('../../contracts/identity/package.json', import.meta.url));
const { Miniflare, Log, LogLevel, Response: LocalResponse } = await import(pathToFileURL(cc.resolve('miniflare')).href);
const { build, stop: stopCompiler } = cc('esbuild');
const { generateKeyPair, exportJWK, SignJWT } = await import(pathToFileURL(identity.resolve('jose')).href);
const pair = await generateKeyPair('RS256', { modulusLength: 2048, extractable: false });
const jwk = { ...await exportJWK(pair.publicKey), kid: 'synthetic-control-journal', alg: 'RS256', use: 'sig', key_ops: ['verify'] };
const now = () => Math.floor(Date.now() / 1000), singleton = 'registry-stop-intent.v1-local-candidate';
const hex = n => randomBytes(n).toString('hex');
export const flags = Object.freeze({ registryStopConfirmed: false, authorizationGranted: false, credentialsPublished: false, hostedAdmission: false });
export const scope = Object.freeze({ profile: 'cloudflare-access-registry-control.v1-local-candidate', registry_profile: 'supabase-auth-registry-read.v1-local-candidate',
  miniflare: '4.20260730.0', workerd: '1.20260730.1', esbuild: '0.28.2', jose: '6.2.17', storage: 'actual local DO SQLite',
  actual_isolated_control_worker: true, actual_original_journals: true, private_capabilities_mocked: false,
  synthetic_access_identity: true, external_transport_mocked: true, public_http_entry: false,
  real_auth: false, database_started: false, hyperdrive_started: false, cloud_access: false, production_control_authentication: false,
  registry_stop_confirmed: false, credentials_published: false, authorization_granted: false, hosted_admission: false,
  independent_currentness: false, duration_bound_proven: false });
export const counters = () => ({ runtime_starts: starts, open_runtimes: open.size, synthetic_stop_bridge_calls: stops,
  synthetic_observation_bridge_calls: observations, network_denials: denials, unexpected_outbound: unexpected });
export const jsonResponse = (body, status = 200) => new LocalResponse(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
export const observationEnvelope = (bound, outcome = 'UNRESOLVED') => ({ ...bound, observation: { outcome,
  localExactCommitObserved: outcome !== 'UNRESOLVED', localCurrentRowMatches: outcome === 'EXACT_COMMITTED_CURRENT_MATCH', ...flags } });
export function image() {
  return { singleton: true, issuer: 'https://control-journal.synthetic.invalid/auth/v1', subject: randomUUID(), session_id: randomUUID(), generation: randomUUID(),
    credential_epoch: 1, enabled: true, state: 'active', valid_from: new Date(Date.now() - 60000).toISOString().replace('Z', '+00:00'),
    valid_until: new Date(Date.now() + 3600000).toISOString().replace('Z', '+00:00'), max_token_seconds: 300 };
}
export async function runtime({ directory, targetId = randomUUID(), controlTargetId = targetId, enabled = true, context = 'matching', timeoutMs = 1500,
  loseSyncAck, delaySync, delayIntentStatus, stopHandler, observeHandler } = {}) {
  if (!built) {
    try {
      await build({ entryPoints: { worker: fileURLToPath(new URL('./registry-control-journal-worker-fixture.mjs', import.meta.url)),
        driver: fileURLToPath(new URL('./registry-control-journal-driver-fixture.mjs', import.meta.url)) }, outdir: root, outExtension: { '.js': '.mjs' },
        bundle: true, format: 'esm', platform: 'browser', target: 'es2022', conditions: ['workerd', 'worker', 'browser'],
        external: ['cloudflare:workers', 'node:crypto', 'node:buffer'], inject: [fileURLToPath(new URL('./credential-custody/worker-buffer.mjs', import.meta.url))], logLevel: 'silent' });
      for (const file of ['worker.mjs', 'driver.mjs']) fs.chmodSync(path.join(root, file), 0o600); built = true;
    } finally { stopCompiler(); }
  }
  directory ??= fs.mkdtempSync(path.join(root, 'store-')); fs.chmodSync(directory, 0o700);
  assert.equal(path.dirname(directory), root); assert.match(path.basename(directory), /^store-/); assert(!fs.lstatSync(directory).isSymbolicLink());
  const config = { enabled, controlOrigin: 'https://control-journal-entry.synthetic.invalid', accountId: hex(16),
    issuer: 'https://synthetic-control-journal.cloudflareaccess.com', audience: hex(32), controllerId: randomUUID(), targetId: controlTargetId,
    validUntil: now() + 3600, timeoutMs, publicJWKS: { keys: [jwk] } };
  const base = { modules: true, modulesRoot: root, scriptPath: path.join(root, 'worker.mjs'), compatibilityDate: '2026-07-30', compatibilityFlags: ['nodejs_compat'] };
  const guard = { LOCAL_TEST_GUARD: 'fresh-local-control-journal-v1' };
  let storage; const bridgeCalls = { stop: 0, observe: 0 };
  const mf = new Miniflare({ host: '127.0.0.1', port: 0, inspectorPort: 0, cf: false, log: new Log(LogLevel.NONE), unsafeInspectDurableObjects: true,
    durableObjectsPersist: directory, workers: [{ ...base, name: 'registry-control-journal-local',
      bindings: { ...guard, LOCAL_JOURNAL_CONFIGURATION: JSON.stringify({ enabled: true, targetId, timeoutMs: 3000 }),
        ...(loseSyncAck ? { LOCAL_LOSE_SYNC_ACK: loseSyncAck } : {}), ...(delaySync ? { LOCAL_DELAY_SYNC: delaySync } : {}),
        ...(delayIntentStatus ? { LOCAL_DELAY_INTENT_STATUS: delayIntentStatus } : {}) },
      durableObjects: { LOCAL_JOURNAL: { className: 'LocalRegistryControlJournalFixture', useSQLite: true } },
      outboundService: async request => {
        if (!['https://registry-control-journal.synthetic.invalid/stop', 'https://registry-control-journal.synthetic.invalid/observe'].includes(request.url) || request.method !== 'POST') {
          unexpected++; throw new Error('REGISTRY_CONTROL_JOURNAL_UNEXPECTED_OUTBOUND'); }
        const expected = await request.json(), row = (await storage.exec('SELECT * FROM registry_stop_intent_v1'))[0];
        assert.equal(row.phase, 'pending'); assert.equal(row.revision, 2); assert.equal(row.target_id, targetId);
        assert.equal(expected.operationId, row.operation_id); assert.equal(expected.targetId, row.target_id);
        assert.deepEqual(expected.beforeImage, JSON.parse(row.before_image)); assert.deepEqual(expected.afterImage, JSON.parse(row.after_image));
        assert.equal(request.headers.get('x-local-sync-op'), row.operation_id); assert.equal(request.headers.has('cf-access-jwt-assertion'), false);
        assert.equal(request.headers.has('authorization'), false);
        if (request.url.endsWith('/stop')) {
          assert.deepEqual(Object.keys(expected), ['targetId', 'operationId', 'beforeImage', 'afterImage']);
          stops++; bridgeCalls.stop++; return stopHandler ? stopHandler(expected) : jsonResponse({ synthetic_transport_completed: true });
        }
        assert.deepEqual(Object.keys(expected), ['profile', 'objectId', 'targetId', 'observationSequence', 'operationId', 'beforeImage', 'afterImage']);
        assert.equal(expected.objectId, row.object_id); assert.equal(expected.profile, row.profile);
        const h = (await storage.exec('SELECT * FROM registry_stop_observation_v1 ORDER BY sequence DESC LIMIT 1'))[0];
        assert.equal(h.phase, 'observing'); assert.equal(h.operation_id, row.operation_id); assert.equal(h.sequence, expected.observationSequence);
        assert.equal(h.intent_image, JSON.stringify(row)); assert.equal(request.headers.get('x-local-sync-sequence'), String(h.sequence));
        observations++; bridgeCalls.observe++; return observeHandler ? observeHandler(expected) : jsonResponse(observationEnvelope(expected));
      },
    }, { ...base, name: 'registry-control-entry-local', bindings: { ...guard, LOCAL_CONTROL_CONFIGURATION: JSON.stringify(config), LOCAL_SYNTHETIC_CONTEXT: context },
      durableObjects: { LOCAL_JOURNAL: { className: 'LocalRegistryControlJournalFixture', scriptName: 'registry-control-journal-local', useSQLite: true } },
      outboundService: () => { unexpected++; throw new Error('REGISTRY_CONTROL_ENTRY_OUTBOUND_FORBIDDEN'); },
    }, { ...base, name: 'registry-control-journal-driver', scriptPath: path.join(root, 'driver.mjs'), bindings: guard,
      serviceBindings: { LOCAL_CONTROL: { name: 'registry-control-entry-local', entrypoint: 'LocalRegistryControlEntryFixture' } },
      durableObjects: { LOCAL_JOURNAL: { className: 'LocalRegistryControlJournalFixture', scriptName: 'registry-control-journal-local', useSQLite: true } },
      outboundService: () => { unexpected++; throw new Error('REGISTRY_CONTROL_JOURNAL_DRIVER_OUTBOUND_FORBIDDEN'); },
    }] });
  open.add(mf); starts++;
  try { await mf.ready; } catch (error) { await mf.dispose(); open.delete(mf); throw error; }
  const driver = await mf.getWorker('registry-control-journal-driver'), control = await mf.getWorker('registry-control-entry-local');
  const ns = await mf.getDurableObjectNamespace('LOCAL_JOURNAL'), stub = ns.get(ns.idFromName(singleton));
  config.objectId = ns.idFromName(singleton).toString();
  storage = await mf.unsafeGetDurableObjectStorage('registry-control-journal-local', 'LocalRegistryControlJournalFixture', { name: singleton });
  const token = await new SignJWT({ iss: config.issuer, aud: [config.audience], sub: config.controllerId, type: 'app', iat: now() - 2, exp: now() + 240 })
    .setProtectedHeader({ alg: 'RS256', kid: jwk.kid, typ: 'JWT' }).sign(pair.privateKey);
  async function invoke(operation, input) {
    const r = await driver.fetch('https://unrouted-control-journal-driver.synthetic.invalid/', { method: 'POST', body: JSON.stringify({ operation, input }) });
    const v = await r.json(); if (!v.ok) throw new Error(v.code); assert.equal(r.status, 200); return v.value;
  }
  return { mf, directory, targetId, config, token, storage, bridgeCalls,
    prepare: before => invoke('prepare', before), snapshot: () => invoke('snapshot'), drain: () => invoke('drain'), counts: () => invoke('counts'),
    probeBinding: binding => invoke('probe-binding', binding),
    call: (action, body = {}, change = {}) => invoke('request', { url: config.controlOrigin + '/registry-control/' + action, method: 'POST',
      headers: { origin: config.controlOrigin, 'sec-fetch-site': 'same-origin', 'sec-fetch-mode': 'same-origin', 'sec-fetch-dest': 'empty',
        'x-registry-control': '1', 'content-type': 'application/json', 'cf-access-jwt-assertion': token, ...change }, body: JSON.stringify(body) }),
    publicFetch: (...args) => mf.dispatchFetch(...args), controlFetch: (...args) => control.fetch(...args), journalFetch: (...args) => stub.fetch(...args),
    async close() { if (open.has(mf)) { await mf.dispose(); open.delete(mf); } } };
}
export async function disposeAll() { for (const mf of open) { await mf.dispose(); open.delete(mf); } }

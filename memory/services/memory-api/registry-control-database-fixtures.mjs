/** NEW owned LOCAL test harness. Native Worker pg/Hyperdrive binding MODEL, raw loopback bytes and actual fresh Unix-only PG. NOT cloud Hyperdrive/TLS/cache proof. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import net from 'node:net';
import { once } from 'node:events';
import { randomUUID, randomBytes } from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { startSyntheticCluster } from '../../contracts/postgres/cluster.mjs';
import { install as installCore } from '../../contracts/postgres/fixtures.mjs';
assert.equal(process.env.PI1_REGISTRY_CONTROL_DATABASE_TEST, 'fresh-local-control-database-v1', 'USE_REGISTRY_CONTROL_DATABASE_RUNNER');
assert.equal(process.argv.length, 2, 'REGISTRY_CONTROL_DATABASE_TEST_NO_ARGUMENTS');
export const root = process.env.REGISTRY_CONTROL_DATABASE_ROOT;
const parent = process.env.TMPDIR;
assert(typeof root === 'string' && typeof parent === 'string' && path.dirname(root) === parent
  && /^control-database-state-/.test(path.basename(root)) && /^memory-rcd-/.test(path.basename(parent)));
for (const [dir, marker] of [[parent, 'owned-runner'], [root, 'owned-state']]) {
  const d = fs.lstatSync(dir), m = fs.lstatSync(path.join(dir, marker));
  assert(d.isDirectory() && !d.isSymbolicLink() && d.uid === process.getuid() && (d.mode & 0o777) === 0o700);
  assert(m.isFile() && !m.isSymbolicLink() && m.uid === process.getuid() && (m.mode & 0o777) === 0o600);
}
assert.equal(fs.readFileSync(path.join(parent, 'owned-runner'), 'utf8'), fs.readFileSync(path.join(root, 'owned-state'), 'utf8'));
let denials = 0, unexpected = 0, starts = 0, pgStarts = 0, nativeConnects = 0, wireCommits = 0, droppedCommitAcks = 0, built = false;
let lastSettings = null;
const runtimes = new Set(), databases = new Set(), relays = new Set(), connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  const o = Array.isArray(args[0]) ? args[0][0] : args[0], socket = typeof o === 'string' ? o : o?.path;
  const host = typeof o === 'number' ? (typeof args[1] === 'string' ? args[1] : 'localhost') : o?.host ?? o?.hostname ?? 'localhost';
  if (socket ? !path.resolve(socket).startsWith(parent + path.sep) : !['127.0.0.1', '::1', 'localhost'].includes(host)) {
    denials++; throw new Error('REGISTRY_CONTROL_DATABASE_EXTERNAL_NETWORK_FORBIDDEN');
  }
  return connect.apply(this, args);
}; // Process tripwire, NOT an OS network sandbox. Child PG has listen_addresses='', existing cluster guard unchanged.
const cc = createRequire(new URL('./credential-custody/package.json', import.meta.url)), pg = createRequire(new URL('../../contracts/postgres/package.json', import.meta.url));
const identity = createRequire(new URL('../../contracts/identity/package.json', import.meta.url));
const { Miniflare, Log, LogLevel } = await import(pathToFileURL(cc.resolve('miniflare')).href);
const { build, stop: stopCompiler } = cc('esbuild');
const { generateKeyPair, exportJWK, SignJWT } = await import(pathToFileURL(identity.resolve('jose')).href);
const pair = await generateKeyPair('RS256', { modulusLength: 2048, extractable: false });
const jwk = { ...await exportJWK(pair.publicKey), kid: 'synthetic-control-database', use: 'sig', alg: 'RS256', key_ops: ['verify'] };
const now = () => Math.floor(Date.now() / 1000), hex = n => randomBytes(n).toString('hex'), singleton = 'registry-stop-intent.v1-local-candidate';
export const scope = Object.freeze({ profile: 'cloudflare-access-registry-control.v1-local-candidate', registry_profile: 'supabase-auth-registry-read.v1-local-candidate',
  pg: '8.23.1', pg_cloudflare: '1.4.1', miniflare: '4.20260730.0', workerd: '1.20260730.1', esbuild: '0.28.2', jose: '6.2.17',
  actual_control_worker: true, actual_original_journals: true, actual_local_pg: true, local_hyperdrive_binding_model: true,
  raw_byte_relay_not_sql_mock: true, database_transport_mocked: false, synthetic_access_identity: true,
  cloud_hyperdrive: false, cloud_cache_disabled_verified: false, cloud_tls_verified: false, cloud_pool_or_no_replay_verified: false,
  real_auth: false, cloud_access: false, production_control_authenticated: false, registry_stop_confirmed: false,
  credentials_published: false, authorization_granted: false, independent_currentness: false, hosted_admission: false, duration_bound_proven: false });
export const counters = () => ({ runtime_starts: starts, pg_starts: pgStarts, native_socket_connections: nativeConnects,
  wire_commit_tags: wireCommits, synthetic_wire_commit_ack_drops: droppedCommitAcks, open_runtimes: runtimes.size,
  open_databases: databases.size, open_relays: relays.size, network_denials: denials, unexpected_outbound: unexpected, pg_settings: lastSettings });

async function byteRelay(socketPath, { dropCommitAck = false, holdFirstSelect = false } = {}) {
  assert(path.resolve(socketPath).startsWith(parent + path.sep));
  const sockets = new Set(), releases = new Set(), tags = [];
  let connections = 0, drops = 0, held = false, dropUsed = false, holdUsed = false, resolveHeld;
  const heldPromise = new Promise(resolve => { resolveHeld = resolve; });
  const server = net.createServer(front => {
    const back = net.createConnection({ path: socketPath }); connections++; nativeConnects++;
    for (const s of [front, back]) { sockets.add(s); s.once('close', () => sockets.delete(s)); }
    let pending = Buffer.alloc(0), queued = [], holding = false, released = false;
    const retire = () => { front.destroy(); back.destroy(); queued = []; pending = Buffer.alloc(0); releases.delete(release); };
    const release = () => { if (released) return; released = true; holding = false; held = false;
      if (!front.destroyed) for (const b of queued) front.write(b); queued = []; releases.delete(release); };
    releases.add(release);
    for (const s of [front, back]) { s.on('error', retire); s.once('close', retire); }
    front.pipe(back); // Raw PG startup/auth/query bytes, never a SQL/HTTP simulator. Nothing is logged or persisted.
    back.on('data', chunk => {
      try {
        pending = Buffer.concat([pending, chunk]); assert(pending.length <= 1048576);
        while (pending.length >= 5) {
          const length = pending.readUInt32BE(1); assert(length >= 4 && length <= 1048576);
          if (pending.length < length + 1) break;
          const frame = pending.subarray(0, length + 1); pending = pending.subarray(length + 1);
          if (frame[0] === 67) { // PostgreSQL CommandComplete. Only retain the non-secret command tag, not DataRow/auth payloads.
            const tag = frame.subarray(5, frame.length - 1).toString('utf8').split(' ')[0]; tags.push(tag);
            if (tag === 'COMMIT') { wireCommits++; if (dropCommitAck && !dropUsed) {
              dropUsed = true; drops++; droppedCommitAcks++; retire(); return; // REAL COMMIT tag arrived, then synthetic ACK loss before Worker sees it.
            } }
            if (tag === 'SELECT' && holdFirstSelect && !holdUsed) { holdUsed = true; holding = true; held = true; resolveHeld(); }
          }
          if (holding) queued.push(frame); else front.write(frame);
        }
      } catch { unexpected++; retire(); }
    });
  });
  await new Promise((resolve, reject) => { server.once('error', reject); server.listen(0, '127.0.0.1', () => { server.off('error', reject); resolve(); }); });
  const address = server.address(); assert(address && typeof address !== 'string'); relays.add(server);
  return { port: address.port, tags, heldPromise, release: () => { for (const r of [...releases]) r(); },
    counts: () => ({ connections, drops, openSockets: sockets.size, held }),
    async close() { for (const r of [...releases]) r(); const closing = new Promise(resolve => server.close(resolve));
      const closed = [...sockets].map(s => { const p = once(s, 'close').catch(() => {}); s.destroy(); return p; });
      await Promise.all([closing, ...closed]); assert.equal(sockets.size, 0); relays.delete(server); } };
}

export async function database({ dropStopCommitAck = false, dropObserveCommitAck = false, holdStopSelect = false } = {}) {
  const cluster = await startSyntheticCluster(), a = cluster.admin, targetId = randomUUID(), passwords = new Map();
  let stop, observe, closed = false;
  const STOP = 'pi1_rgc_stop_local_v1', OBSERVE = 'pi1_rgc_observe_local_v1';
  pgStarts++; lastSettings = cluster.settings;
  const owner = { async close() { if (closed) return; if (stop) await stop.close(); if (observe) await observe.close();
    await cluster.stop(); passwords.clear(); databases.delete(owner); closed = true; } }; databases.add(owner);
  try {
    await installCore(cluster);
    for (const file of ['identity_fixture.sql', 'read_api_fixture.sql']) await a.query(fs.readFileSync(new URL('../../contracts/identity/sql/' + file, import.meta.url), 'utf8'));
    await a.query("SET pi1.memory_rpc_fixture='fresh-synthetic-only'"); await a.query(fs.readFileSync(new URL('./sql/read-fixture.sql', import.meta.url), 'utf8'));
    await a.query("SET pi1.registry_gateway_fixture='fresh-registry-authority-only-v1'"); await a.query(fs.readFileSync(new URL('./sql/registry-gateway-fixture.sql', import.meta.url), 'utf8'));
    await a.query("SET pi1.registry_stop_fixture='fresh-registry-stop-only-v1'"); await a.query(fs.readFileSync(new URL('./sql/registry-stop-fixture.sql', import.meta.url), 'utf8'));
    for (const table of ['pi1_rgw_control_v1.gateway', 'pi1_rgc_control_v1.target', 'pi1_rgc_control_v1.receipts']) assert.equal((await a.query('SELECT count(*)::int AS n FROM ' + table)).rows[0].n, 0);
    for (const role of [STOP, OBSERVE]) { const password = hex(24); passwords.set(role, password); await a.query('ALTER ROLE ' + role + " LOGIN PASSWORD '" + password + "'"); }
    await a.query('INSERT INTO pi1_rgc_control_v1.target(target_id,profile) VALUES($1,$2)', [targetId, scope.registry_profile]);
    await a.query(`INSERT INTO pi1_rgw_control_v1.gateway(issuer,subject,session_id,generation,credential_epoch,enabled,state,valid_from,valid_until)
      VALUES('https://control-database.synthetic.invalid/auth/v1',$1,$2,$3,1,true,'active',clock_timestamp()-interval '1 minute',clock_timestamp()+interval '1 hour')`, [randomUUID(), randomUUID(), randomUUID()]);
    const socket = path.join(a.connectionParameters.host, '.s.PGSQL.5432');
    stop = await byteRelay(socket, { dropCommitAck: dropStopCommitAck, holdFirstSelect: holdStopSelect });
    observe = await byteRelay(socket, { dropCommitAck: dropObserveCommitAck });
    const url = (role, relay) => { const u = new URL('postgresql://127.0.0.1:' + relay.port + '/postgres');
      u.username = role; u.password = passwords.get(role); u.searchParams.set('sslmode', 'disable'); return u.href; }; // ONLY owned LOCAL model, never a deployment configuration.
    return { targetId, stop, observe, settings: cluster.settings, engine: cluster.engine,
      bindings: swapped => swapped ? { LOCAL_STOP_DATABASE: url(OBSERVE, observe), LOCAL_OBSERVE_DATABASE: url(STOP, stop) }
        : { LOCAL_STOP_DATABASE: url(STOP, stop), LOCAL_OBSERVE_DATABASE: url(OBSERVE, observe) },
      registration: async () => JSON.parse((await a.query('SELECT to_jsonb(g)::text AS body FROM pi1_rgw_control_v1.gateway g')).rows[0].body),
      receipts: async () => (await a.query('SELECT count(*)::int AS n FROM pi1_rgc_control_v1.receipts')).rows[0].n,
      advance: () => a.query("UPDATE pi1_rgw_control_v1.gateway SET enabled=true,state='active',credential_epoch=credential_epoch+1 WHERE singleton"),
      rejectCommit: () => a.query(`CREATE FUNCTION pi1_rgc_control_v1.rcd_reject_commit() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION USING ERRCODE='40001',MESSAGE='RCD_SYNTHETIC_COMMIT_REJECTED'; END $$;
        CREATE CONSTRAINT TRIGGER zz_rcd_reject_commit AFTER INSERT ON pi1_rgc_control_v1.receipts
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION pi1_rgc_control_v1.rcd_reject_commit()`),
      close: owner.close };
  } catch (error) { await owner.close(); throw error; }
}

export async function runtime(db, { directory, swapped = false, databaseEnabled = true, missingStopBinding = false, databaseTimeoutMs = 1800, entryTimeoutMs = 2500 } = {}) {
  if (!built) {
    try {
      const result = await build({ entryPoints: { worker: fileURLToPath(new URL('./registry-control-database-worker-fixture.mjs', import.meta.url)),
        driver: fileURLToPath(new URL('./registry-control-journal-driver-fixture.mjs', import.meta.url)) }, outdir: root, outExtension: { '.js': '.mjs' },
        bundle: true, format: 'esm', platform: 'node', target: 'es2022', conditions: ['workerd', 'worker'], metafile: true, logLevel: 'silent',
        external: ['cloudflare:workers', 'cloudflare:sockets', 'pg-native'], define: { 'process.env.NODE_PG_FORCE_NATIVE': '""' },
        banner: { js: "import { createRequire as __createRequire } from 'node:module'; const require = __createRequire('file:///rcd-owned-worker.mjs');" },
        plugins: [{ name: 'existing-pinned-pg-not-transport-replacement', setup(b) {
          b.onResolve({ filter: /^pg$/ }, () => ({ path: pg.resolve('pg') }));
        } }] });
      const inputs = Object.keys(result.metafile.inputs); assert(inputs.some(p => p.includes('pg-cloudflare/dist/index.js')));
      assert(!inputs.some(p => p.includes('session-runtime-probe') || p.endsWith('node-stream.cjs')), 'RCD_OLD_TLS_OVERRIDE_FORBIDDEN');
      assert(fs.readFileSync(path.join(root, 'worker.mjs'), 'utf8').includes('cloudflare:sockets'));
      for (const file of ['worker.mjs', 'driver.mjs']) fs.chmodSync(path.join(root, file), 0o600); built = true;
    } finally { stopCompiler(); }
  }
  directory ??= fs.mkdtempSync(path.join(root, 'store-'));
  assert.equal(path.dirname(directory), root); assert.match(path.basename(directory), /^store-/);
  const ds = fs.lstatSync(directory); assert(ds.isDirectory() && !ds.isSymbolicLink() && ds.uid === process.getuid() && (ds.mode & 0o777) === 0o700);
  const config = { enabled: true, controlOrigin: 'https://control-database-entry.synthetic.invalid', accountId: hex(16),
    issuer: 'https://synthetic-control-database.cloudflareaccess.com', audience: hex(32), controllerId: randomUUID(), targetId: db.targetId,
    validUntil: now() + 3600, timeoutMs: entryTimeoutMs, publicJWKS: { keys: [jwk] } };
  const base = { modules: true, modulesRoot: root, scriptPath: path.join(root, 'worker.mjs'), compatibilityDate: '2026-07-30', compatibilityFlags: ['nodejs_compat'] };
  const guard = { LOCAL_TEST_GUARD: 'fresh-local-control-journal-v1' }; // Reused entry/driver's guard, PLUS the independent database harness guard above/below.
  const hd = db.bindings(swapped); if (missingStopBinding) delete hd.LOCAL_STOP_DATABASE;
  const denyOutbound = () => { unexpected++; throw new Error('RCD_HTTP_OUTBOUND_FORBIDDEN'); };
  const mf = new Miniflare({ host: '127.0.0.1', port: 0, inspectorPort: 0, cf: false, log: new Log(LogLevel.NONE), unsafeInspectDurableObjects: true,
    durableObjectsPersist: directory, workers: [{ ...base, name: 'registry-control-database-local',
      bindings: { LOCAL_DATABASE_TEST_GUARD: 'fresh-local-control-database-v1', LOCAL_DATABASE_CONFIGURATION: JSON.stringify({ enabled: databaseEnabled, targetId: db.targetId, timeoutMs: databaseTimeoutMs }) },
      hyperdrives: hd, durableObjects: { LOCAL_JOURNAL: { className: 'LocalRegistryControlDatabaseFixture', useSQLite: true } }, outboundService: denyOutbound,
    }, { ...base, name: 'registry-control-database-entry', bindings: { ...guard, LOCAL_CONTROL_CONFIGURATION: JSON.stringify(config), LOCAL_SYNTHETIC_CONTEXT: 'matching' },
      durableObjects: { LOCAL_JOURNAL: { className: 'LocalRegistryControlDatabaseFixture', scriptName: 'registry-control-database-local', useSQLite: true } }, outboundService: denyOutbound,
    }, { ...base, name: 'registry-control-database-driver', scriptPath: path.join(root, 'driver.mjs'), bindings: guard,
      serviceBindings: { LOCAL_CONTROL: { name: 'registry-control-database-entry', entrypoint: 'LocalRegistryControlEntryFixture' } },
      durableObjects: { LOCAL_JOURNAL: { className: 'LocalRegistryControlDatabaseFixture', scriptName: 'registry-control-database-local', useSQLite: true } }, outboundService: denyOutbound }] });
  runtimes.add(mf); const runtimeNumber = ++starts;
  try { await mf.ready; } catch (error) { await mf.dispose(); runtimes.delete(mf); throw error; }
  const driver = await mf.getWorker('registry-control-database-driver');
  const ns = await mf.getDurableObjectNamespace('LOCAL_JOURNAL'); config.objectId = ns.idFromName(singleton).toString();
  const token = await new SignJWT({ iss: config.issuer, aud: [config.audience], sub: config.controllerId, type: 'app', iat: now() - 2, exp: now() + 240 })
    .setProtectedHeader({ alg: 'RS256', kid: jwk.kid, typ: 'JWT' }).sign(pair.privateKey);
  async function invoke(operation, input) {
    const r = await driver.fetch('https://unrouted-control-database-driver.synthetic.invalid/', { method: 'POST', body: JSON.stringify({ operation, input }) });
    const v = await r.json(); if (!v.ok) throw new Error(v.code); assert.equal(r.status, 200); return v.value;
  }
  return { directory, config, token, targetId: db.targetId, prepare: v => invoke('prepare', v), snapshot: () => invoke('snapshot'), drain: () => invoke('drain'), counts: () => invoke('counts'),
    call: (action, body = {}) => invoke('request', { url: config.controlOrigin + '/registry-control/' + action, method: 'POST',
      headers: { origin: config.controlOrigin, 'sec-fetch-site': 'same-origin', 'sec-fetch-mode': 'same-origin', 'sec-fetch-dest': 'empty',
        'x-registry-control': '1', 'content-type': 'application/json', 'cf-access-jwt-assertion': token }, body: JSON.stringify(body) }),
    async close() { if (runtimes.has(mf)) {
      let timer;
      try { const s = await Promise.race([invoke('snapshot'), new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('RCD_SNAPSHOT_DEADLINE')), 750); })]);
        console.log('RCD_LOCAL_DRIVER_TRACE ' + JSON.stringify({ runtime: runtimeNumber, ready: s.ready, trace: s.trace, open_driver_clients: s.openDriverClients })); }
      catch { console.log('RCD_LOCAL_DRIVER_TRACE ' + JSON.stringify({ runtime: runtimeNumber, snapshot_unavailable: true })); }
      finally { clearTimeout(timer); await mf.dispose(); runtimes.delete(mf); }
    } } };
}
export async function disposeAll() { for (const mf of runtimes) { await mf.dispose(); runtimes.delete(mf); } for (const d of databases) await d.close(); }

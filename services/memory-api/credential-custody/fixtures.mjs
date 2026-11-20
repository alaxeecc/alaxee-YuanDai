/** LOCAL official-runtime harness. Only marked fresh storage and synthetic identity/HTTP inputs. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import net from 'node:net';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { SignJWT, generateKeyPair, exportJWK } from 'jose';
import { completeProfile, parseConfiguration, verifyAccess, seal, unseal, SINGLETON, PROFILE } from './policy.mjs';

assert.equal(process.env.PI1_CUSTODY_TEST, 'fresh-local-only-v1', 'USE_CUSTODY_LAUNCHER');
export const root = process.env.CUSTODY_TEST_ROOT;
assert(typeof root === 'string' && path.dirname(root) === process.env.TMPDIR && /^custody-state-/.test(path.basename(root)));
assert(fs.lstatSync(root).isDirectory() && fs.lstatSync(root).uid === process.getuid() && (fs.lstatSync(root).mode & 0o777) === 0o700);
assert(fs.lstatSync(path.join(root, 'owned-state')).isFile());
const temporary = path.dirname(root), parentStat = fs.lstatSync(temporary);
assert(/^custody-local-/.test(path.basename(temporary)) && parentStat.isDirectory() && parentStat.uid === process.getuid()
  && (parentStat.mode & 0o777) === 0o700 && fs.lstatSync(path.join(temporary,'owned-runner')).isFile());
let denials = 0, unexpected = 0, calls = 0, sequence = 0;
const originalConnect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  let option = Array.isArray(args[0]) ? args[0][0] : args[0];
  const socketPath = typeof option === 'string' ? option : option?.path;
  const host = typeof option === 'number' ? (typeof args[1] === 'string' ? args[1] : 'localhost')
    : option?.host ?? option?.hostname ?? 'localhost';
  if (socketPath ? !path.resolve(socketPath).startsWith(temporary + path.sep) : !['127.0.0.1','::1','localhost'].includes(host)) {
    denials++; throw new Error('CUSTODY_TEST_EXTERNAL_NETWORK_FORBIDDEN');
  }
  return originalConnect.apply(this, args);
};
const { Miniflare, Log, LogLevel, Response: LocalResponse } = await import('miniflare');
const { build, stop: stopCompiler } = await import('esbuild');
const bundle = path.join(root, 'worker.mjs'), open = new Set();
let built = false;
export const counters = () => ({ network_denials:denials, unexpected_outbound:unexpected, synthetic_refresh_calls:calls, open_runtimes:open.size });
export const jsonResponse = data => new LocalResponse(typeof data === 'string' ? data : JSON.stringify(data),
  { status:200, headers:{ 'content-type':'application/json', 'cache-control':'no-store' } });
export const rawResponse = (body, init) => new LocalResponse(body, init);
export async function fixture() {
  const key = await generateKeyPair('ES256', { extractable:false });
  const config = { enabled:true, origin:'https://custody.synthetic.invalid', apiKey:'sb_publishable_synthetic_custody',
    subject:'00000000-0000-4000-8000-000000006001', sessionId:'00000000-0000-4000-8000-000000006002',
    generation:'00000000-0000-4000-8000-000000006003', credentialEpoch:1, validUntil:Math.floor(Date.now()/1000)+3600,
    wrapKeyId:'synthetic-envelope-key', publicJWKS:{ keys:[{ ...await exportJWK(key.publicKey), kid:'synthetic-auth', alg:'ES256', use:'sig' }] } };
  return { config, wrappingKey:randomBytes(32).toString('base64url'), refreshToken:'synthetic-refresh-'+randomBytes(16).toString('hex'),
    async token(changes = {}) {
      const now = Math.floor(Date.now()/1000);
      return new SignJWT({ iss:config.origin+'/auth/v1', sub:config.subject, session_id:config.sessionId, aud:'authenticated',
        role:'pi1_memory_rpc_gateway_v1', is_anonymous:false, aal:'aal1', iat:now-2, exp:now+240,
        pi1_gateway:{ profile:PROFILE, generation:config.generation, credential_epoch:config.credentialEpoch }, ...changes })
        .setProtectedHeader({ alg:'ES256', typ:'JWT', kid:'synthetic-auth' }).sign(key.privateKey);
    } };
}
export async function runtime(f, { directory, configuration = f?.config, wrappingKey = f?.wrappingKey, handler } = {}) {
  if (!built) {
    try {
      await build({ entryPoints:{ worker:fileURLToPath(new URL('./worker-fixture.mjs', import.meta.url)),
        driver:fileURLToPath(new URL('./driver-fixture.mjs', import.meta.url)) }, outdir:root, outExtension:{'.js':'.mjs'},
        bundle:true, format:'esm', platform:'browser', target:'es2022', conditions:['workerd','worker','browser'],
        external:['cloudflare:workers','node:buffer'], inject:[fileURLToPath(new URL('./worker-buffer.mjs', import.meta.url))],
        logLevel:'silent' });
      fs.chmodSync(bundle,0o600); built = true;
    } finally { stopCompiler(); }
  }
  directory ??= fs.mkdtempSync(path.join(root,'store-')); fs.chmodSync(directory,0o700);
  assert(path.dirname(directory) === root && path.basename(directory).startsWith('store-'));
  const bindings = {};
  if (configuration !== undefined) bindings.CUSTODY_CONFIGURATION = JSON.stringify(configuration);
  if (wrappingKey !== undefined) bindings.CUSTODY_WRAPPING_KEY = wrappingKey;
  const mf = new Miniflare({ host:'127.0.0.1', port:0, inspectorPort:0, cf:false, log:new Log(LogLevel.NONE),
    unsafeInspectDurableObjects:true, // LOCAL host-only seed/fault injection; never a deployable binding.
    durableObjectsPersist:directory,
    workers:[{ name:'custody-local', modules:true, modulesRoot:root, scriptPath:bundle, compatibilityDate:'2026-07-30',
      compatibilityFlags:['nodejs_compat'], bindings,
      durableObjects:{ GATEWAY_CREDENTIALS:{ className:'GatewayCredentialCustody', useSQLite:true } },
      outboundService:async request => {
      if (request.url !== 'https://custody.synthetic.invalid/auth/v1/token?grant_type=refresh_token' || request.method !== 'POST') {
        unexpected++; throw new Error('CUSTODY_TEST_UNEXPECTED_OUTBOUND');
      }
      calls++;
      assert.equal(request.headers.get('apikey'),'sb_publishable_synthetic_custody');
      assert.equal(request.headers.get('content-type'),'application/json');
      const input = await request.json(); assert.deepEqual(Object.keys(input),['refresh_token']);
      assert.equal(typeof input.refresh_token,'string');
      if (!handler) { unexpected++; throw new Error('CUSTODY_TEST_NO_REFRESH_EXPECTED'); }
      return handler(input);
    } }, { name:'custody-test-driver', modules:true, modulesRoot:root, scriptPath:path.join(root,'driver.mjs'),
      compatibilityDate:'2026-07-30', compatibilityFlags:['nodejs_compat'],
      durableObjects:{ GATEWAY_CREDENTIALS:{ className:'GatewayCredentialCustody', scriptName:'custody-local', useSQLite:true } },
      outboundService:() => { unexpected++; throw new Error('CUSTODY_TEST_DRIVER_OUTBOUND_FORBIDDEN'); },
    }] });
  open.add(mf);
  try { await mf.ready; }
  catch (startupError) {
    try { await mf.dispose(); }
    catch (cleanupError) { throw new AggregateError([startupError,cleanupError],`CUSTODY_TEST_STARTUP_AND_DISPOSAL_FAILED: ${startupError.message}`); }
    finally { open.delete(mf); }
    throw startupError;
  }
  const namespace = await mf.getDurableObjectNamespace('GATEWAY_CREDENTIALS');
  const httpStub = namespace.get(namespace.idFromName(SINGLETON));
  const driver = await mf.getWorker('custody-test-driver');
  async function invoke(operation, args = [], name = SINGLETON) {
    const result = await driver.fetch('https://unrouted-driver.synthetic.invalid/', {
      method:'POST', body:JSON.stringify({operation,args,name}), headers:{'content-type':'application/json'} });
    const data = await result.json();
    if (!data.ok) throw new Error(data.message);
    assert.equal(result.status,200); return data.value;
  }
  // Node-facing test facade only. The driver awaits real Workers RPC; it does not fake credentials or state.
  const stub = { credentials:(...args) => invoke('credentials',args), fetch:(...args) => httpStub.fetch(...args),
    enrol:() => invoke('enrol'), reset:() => invoke('reset') };
  const storage = await mf.unsafeGetDurableObjectStorage('custody-local','GatewayCredentialCustody',{ name:SINGLETON });
  const meta = async () => (await storage.exec('SELECT schema_version,state,version,binding,expires_at,op_id,reason FROM gateway_credentials_v1 WHERE slot=1'))[0];
  // This LOCAL Miniflare host API is not exported as a production DO RPC or HTTP route.
  async function seed(accessToken) {
    const before = await meta(); assert.equal(before.version,0); assert.equal(before.state,'isolated');
    const p = await completeProfile(parseConfiguration(JSON.stringify(configuration)),wrappingKey,namespace.idFromName(SINGLETON).toString());
    const claim = await verifyAccess(accessToken,p), encrypted = await seal(p,{accessToken,refreshToken:f.refreshToken},1,claim.expiresAt);
    await storage.exec(`UPDATE gateway_credentials_v1 SET state='active',version=1,binding=?,expires_at=?,nonce=?,envelope=?,reason='none'
      WHERE slot=1 AND version=0 AND state='isolated'`,p.binding,claim.expiresAt,encrypted.nonce,encrypted.envelope);
    assert.equal((await meta()).version,1);
  }
  async function assertCredentialSet(accessToken, refreshToken, version) {
    const row = (await storage.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1'))[0];
    const p = await completeProfile(parseConfiguration(JSON.stringify(configuration)),wrappingKey,namespace.idFromName(SINGLETON).toString());
    assert.equal(row.version,version);
    assert.deepEqual(await unseal(p,row),{accessToken,refreshToken});
  }
  return { mf, stub, namespace, directory, storage, meta, seed, assertCredentialSet, id:++sequence,
    otherCredentials:name => invoke('credentials',[],name),
    async close() { if (open.has(mf)) { await mf.dispose(); open.delete(mf); } } };
}
export async function disposeAll() {
  const results = await Promise.allSettled([...open].map(async mf => {
    try { await mf.dispose(); } finally { open.delete(mf); }
  }));
  const failures = results.filter(result => result.status === 'rejected').map(result => result.reason);
  if (failures.length) throw new AggregateError(failures,'CUSTODY_TEST_DISPOSAL_FAILED');
}
export function assertEncrypted(directory, secrets) {
  let files = 0;
  function visit(p) {
    const stat = fs.lstatSync(p); assert(!stat.isSymbolicLink());
    if (stat.isDirectory()) { for (const f of fs.readdirSync(p)) visit(path.join(p,f)); return; }
    assert(stat.isFile()); const body = fs.readFileSync(p); files++;
    for (const secret of secrets) assert.equal(body.includes(Buffer.from(secret)),false,'PLAINTEXT_CREDENTIAL_IN_PERSISTENCE');
  }
  visit(directory); assert(files>0);
}

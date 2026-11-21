/** LOCAL TEST ONLY. Standard pg/pg-cloudflare -> native LOCAL Hyperdrive binding model -> owned loopback byte relay -> fresh Unix-only PG. NO hosted/TLS/cache proof. */
import { DurableObject } from 'cloudflare:workers';
import { Client } from 'pg';
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { createLocalRegistryControlDatabase } from './registry-control-database.mjs';
import { createLocalRegistryStopIntent, STOP_INTENT_SINGLETON } from './registry-stop-intent.mjs';
import { createLocalRegistryStopSettlement } from './registry-stop-settlement.mjs';
export { LocalRegistryControlEntryFixture } from './registry-control-journal-worker-fixture.mjs'; // Same tested entry and narrow RPC glue, NOT a forwarded Access context.
const PROFILE = 'supabase-auth-registry-read.v1-local-candidate';
const bad = () => { throw new Error('REGISTRY_CONTROL_DATABASE_FIXTURE_UNAVAILABLE'); };
const need = b => { if (!b) bad(); };
const json = text => { const r = decodeRawJson(new TextEncoder().encode(text)); need(r.valid); return r.value; };
const notFound = () => new Response(null, { status: 404 });
// Privileged fixture-only diagnostics: preserve bounded driver errors, never passwords, claims, SQL parameters or stack/object dumps.
function diagnostic(error, secrets = []) {
  let message = typeof error?.message === 'string' ? error.message : 'NO_DRIVER_MESSAGE';
  for (const secret of secrets) if (typeof secret === 'string' && secret) message = message.replaceAll(secret, '[local-binding]');
  return { name: ['Error', 'TypeError', 'RangeError'].includes(error?.name) ? error.name : 'Error',
    code: typeof error?.code === 'string' && /^[A-Z0-9_]{1,64}$/.test(error.code) ? error.code : null,
    message: message.replace(/[\u0000-\u001f\u007f]/g, ' ').slice(0, 320) };
}
export class LocalRegistryControlDatabaseFixture extends DurableObject {
  #ready; #binding; #trace = []; #active = new Set(); #wire = new Set(); #clients = new Set();
  constructor(ctx, env) {
    super(ctx, env);
    this.#ready = (async () => {
      need(env.LOCAL_DATABASE_TEST_GUARD === 'fresh-local-control-database-v1'
        && ctx.id.equals(env.LOCAL_JOURNAL.idFromName(STOP_INTENT_SINGLETON)));
      const c = json(env.LOCAL_DATABASE_CONFIGURATION);
      this.#binding = Object.freeze({ profile: PROFILE, objectId: ctx.id.toString(), targetId: c.targetId });
      const connector = (name, capability) => async (...args) => {
        need(args.length === 0); const h = env[name]; need(h);
        const fields = { host: h.host, port: h.port, database: h.database, user: h.user, password: h.password };
        need(typeof fields.host === 'string' && fields.host.endsWith('.hyperdrive.local') && Number.isInteger(fields.port) && fields.port > 0
          && fields.database === 'postgres' && ['pi1_rgc_stop_local_v1', 'pi1_rgc_observe_local_v1'].includes(fields.user)
          && typeof fields.password === 'string' && fields.password.length > 0);
        // This false is ONLY the local binding's front channel. No production direct-PG TLS checks are being disabled or claimed.
        const client = new Client({ ...fields, ssl: false, sslnegotiation: 'postgres', replication: false, binary: false,
          options: '-c search_path=pg_catalog', client_encoding: 'UTF8', application_name: 'rcd-owned-synthetic',
          connectionTimeoutMillis: 1500, statement_timeout: 2000, query_timeout: 2500, keepAlive: false });
        this.#clients.add(client); client.on('error', () => {}); client.once('end', () => this.#clients.delete(client));
        const transport = client.connection.stream.constructor.name;
        this.#trace.push({ kind: 'driver', capability, action: 'connect', transport: ['CloudflareSocket', 'Socket'].includes(transport) ? transport : 'OTHER' });
        try { need(transport === 'CloudflareSocket'); await client.connect();
          this.#trace.push({ kind: 'driver', capability, action: 'connected', transport });
        } catch (error) { this.#trace.push({ kind: 'driver', capability, action: 'connect-failed', error: diagnostic(error, [fields.password, fields.host]) });
          try { await client.end(); } catch {} bad(); }
        let ending;
        return { query: async (text, values) => {
          const command = text.split(' ')[0]; this.#trace.push({ kind: 'driver', capability, action: 'query', command });
          try { const r = await client.query(text, values); this.#trace.push({ kind: 'driver', capability, action: 'returned', command: r.command }); return r; }
          catch (error) { this.#trace.push({ kind: 'driver', capability, action: 'query-failed', command, error: diagnostic(error, [fields.password, fields.host]) }); bad(); }
        }, end: () => ending ??= (async () => { await client.end(); this.#trace.push({ kind: 'driver', capability, action: 'end' }); })() };
      };
      need(env.LOCAL_STOP_DATABASE && env.LOCAL_OBSERVE_DATABASE); // No fallback URL/credentials, discovery, pool or alternative binding.
      const transport = createLocalRegistryControlDatabase({ ...this.#binding, enabled: c.enabled, timeoutMs: c.timeoutMs }, { ...this.#binding,
        connectStop: connector('LOCAL_STOP_DATABASE', 'stop'), connectObserve: connector('LOCAL_OBSERVE_DATABASE', 'observe') }); need(transport);
      const gate = f => ctx.blockConcurrencyWhile(f);
      const storage = kind => ({ sql: ctx.storage.sql, transactionSync: f => ctx.storage.transactionSync(f), sync: async () => {
        await ctx.storage.sync(); const row = kind === 'intent'
          ? ctx.storage.sql.exec('SELECT phase,operation_id FROM registry_stop_intent_v1').toArray()[0]
          : ctx.storage.sql.exec('SELECT phase,operation_id FROM registry_stop_observation_v1 ORDER BY sequence DESC LIMIT 1').toArray()[0];
        this.#trace.push({ kind: 'sync', component: kind, phase: row?.phase ?? 'startup' });
      } });
      const call = (kind, method) => async expected => {
        const row = kind === 'intent' ? ctx.storage.sql.exec('SELECT phase,operation_id FROM registry_stop_intent_v1').toArray()[0]
          : ctx.storage.sql.exec('SELECT phase,operation_id FROM registry_stop_observation_v1 ORDER BY sequence DESC LIMIT 1').toArray()[0];
        need(row.phase === (kind === 'intent' ? 'pending' : 'observing') && row.operation_id === expected.operationId
          && this.#trace.filter(t => t.kind === 'sync' && t.component === kind).at(-1)?.phase === row.phase);
        const work = transport[method](expected); this.#wire.add(work); try { return await work; } finally { this.#wire.delete(work); }
      };
      const intent = await createLocalRegistryStopIntent({ storage: storage('intent'), blockConcurrencyWhile: gate },
        { enabled: true, targetId: c.targetId, timeoutMs: 3000 }, ctx.id.toString(), call('intent', 'send'));
      const settlement = await createLocalRegistryStopSettlement({ storage: storage('observation'), blockConcurrencyWhile: gate },
        { enabled: true, targetId: c.targetId, timeoutMs: 3000 }, ctx.id.toString(), call('observation', 'observe'));
      return { intent, settlement };
    })().catch(error => { this.#trace.push({ kind: 'startup-failed', error: diagnostic(error) }); return null; });
  }
  async #call(component, method, binding) {
    const p = await this.#ready; need(p && binding && Object.keys(binding).length === 3
      && ['profile', 'objectId', 'targetId'].every(k => binding[k] === this.#binding[k]));
    const work = p[component][method](); this.#active.add(work); try { return await work; } finally { this.#active.delete(work); }
  }
  intentStatus(binding) { return this.#call('intent', 'status', binding); }
  dispatchOriginal(binding) { return this.#call('intent', 'dispatch', binding); }
  observationStatus(binding) { return this.#call('settlement', 'status', binding); }
  observeOriginal(binding) { return this.#call('settlement', 'observe', binding); }
  async fixturePrepare(image) { const p = await this.#ready; need(p); return p.intent.prepare(image); }
  async fixtureSnapshot() { const p = await this.#ready; return { ready: !!p,
    intent: p ? this.ctx.storage.sql.exec('SELECT * FROM registry_stop_intent_v1').toArray()[0] : null,
    history: p ? this.ctx.storage.sql.exec('SELECT * FROM registry_stop_observation_v1 ORDER BY sequence').toArray() : [],
    trace: this.#trace, openDriverClients: this.#clients.size }; }
  async fixtureDrain() { await Promise.allSettled([...this.#active, ...this.#wire]); return true; }
  fetch() { return notFound(); }
}
export default { fetch() { return notFound(); } };

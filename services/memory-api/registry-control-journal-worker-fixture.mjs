/** LOCAL TEST ONLY: separate control Worker -> private DO -> actual original journals. NOT a deployable/authenticated Worker. */
import { DurableObject, WorkerEntrypoint } from 'cloudflare:workers';
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { createLocalRegistryControlEntry } from './registry-control-entry.mjs';
import { snapshotLocalRegistryControlRpcValue } from './registry-control-rpc-value.mjs';
import { createLocalRegistryStopIntent, STOP_INTENT_SINGLETON } from './registry-stop-intent.mjs';
import { createLocalRegistryStopSettlement } from './registry-stop-settlement.mjs';
const MARK = 'fresh-local-control-journal-v1', PROFILE = 'supabase-auth-registry-read.v1-local-candidate';
const bad = () => { throw new Error('REGISTRY_CONTROL_JOURNAL_FIXTURE_UNAVAILABLE'); };
const need = b => { if (!b) bad(); };
function json(text) { const r = decodeRawJson(new TextEncoder().encode(text)); need(r.valid); return r.value; }
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const notFound = () => new Response(null, { status: 404, headers: { 'cache-control': 'no-store' } });

export class LocalRegistryControlJournalFixture extends DurableObject {
  #ready; #trace = []; #active = null; #binding; #faultUsed = false; #intentStatusCalls = 0;
  constructor(ctx, env) {
    super(ctx, env);
    this.#ready = (async () => {
      need(env.LOCAL_TEST_GUARD === MARK && ctx.id.equals(env.LOCAL_JOURNAL.idFromName(STOP_INTENT_SINGLETON)));
      const c = json(env.LOCAL_JOURNAL_CONFIGURATION);
      this.#binding = Object.freeze({ profile: PROFILE, objectId: ctx.id.toString(), targetId: c.targetId });
      const gate = work => ctx.blockConcurrencyWhile(work);
      const storage = kind => ({ sql: ctx.storage.sql, transactionSync: work => ctx.storage.transactionSync(work), sync: async () => {
        await ctx.storage.sync(); // REAL SQLite sync, then explicit synthetic ACK loss/delay (not physical failure).
        const row = kind === 'intent' ? ctx.storage.sql.exec('SELECT phase,revision,operation_id FROM registry_stop_intent_v1').toArray()[0]
          : ctx.storage.sql.exec('SELECT sequence,phase,operation_id FROM registry_stop_observation_v1 ORDER BY sequence DESC LIMIT 1').toArray()[0];
        const trace = { kind, ...(row ?? { phase: 'startup', sequence: 0, operation_id: null }) }; this.#trace.push(trace);
        if (env.LOCAL_DELAY_SYNC === kind + ':' + trace.phase) await pause(600);
        if (!this.#faultUsed && env.LOCAL_LOSE_SYNC_ACK === kind + ':' + trace.phase) { this.#faultUsed = true; bad(); }
      } });
      const exchange = async (action, expected) => {
        const kind = action === 'stop' ? 'intent' : 'observation', synced = this.#trace.filter(t => t.kind === kind).at(-1);
        need(synced?.phase === (action === 'stop' ? 'pending' : 'observing') && synced.operation_id === expected.operationId);
        const { signal, ...bound } = expected;
        const body = action === 'stop' ? { targetId: bound.targetId, operationId: bound.operationId, beforeImage: bound.beforeImage, afterImage: bound.afterImage } : bound;
        const r = await fetch('https://registry-control-journal.synthetic.invalid/' + action, { method: 'POST', redirect: 'manual',
          credentials: 'omit', cache: 'no-store', signal, headers: { 'content-type': 'application/json',
            'x-local-sync-op': expected.operationId, 'x-local-sync-sequence': String(synced.sequence ?? 0) }, body: JSON.stringify(body) });
        need(r.status === 200 && !r.redirected && r.body && !r.headers.has('content-encoding'));
        const reader = r.body.getReader(), chunks = []; let size = 0;
        try { for (;;) { const p = await reader.read(); need(!signal.aborted); if (p.done) break;
          size += p.value.byteLength; need(size <= 16384); chunks.push(p.value); } }
        finally { try { await reader.cancel(); } catch {} }
        const bytes = new Uint8Array(size); let at = 0;
        for (const chunk of chunks) { bytes.set(chunk, at); at += chunk.byteLength; }
        const decoded = decodeRawJson(bytes); need(decoded.valid && !signal.aborted); return decoded.value;
      };
      const intent = await createLocalRegistryStopIntent({ blockConcurrencyWhile: gate, storage: storage('intent') }, c,
        ctx.id.toString(), expected => exchange('stop', expected));
      const settlement = await createLocalRegistryStopSettlement({ blockConcurrencyWhile: gate, storage: storage('observation') }, c,
        ctx.id.toString(), expected => exchange('observe', expected));
      return { intent, settlement };
    })().catch(() => null);
  }
  async #call(component, method, binding) {
    const p = await this.#ready; need(p);
    // Fixed SERVER envelope from the private binding, never Access context or a caller-supplied auth flag.
    need(binding && Object.keys(binding).length === 3 && ['profile', 'objectId', 'targetId'].every(k => binding[k] === this.#binding[k]));
    this.#trace.push({ kind: 'rpc', component, method });
    if (component === 'intent' && method === 'status') this.#intentStatusCalls++;
    const work = (async () => { const result = await p[component][method]();
      if (component === 'intent' && method === 'status' && this.env.LOCAL_DELAY_INTENT_STATUS === 'after-first' && this.#intentStatusCalls > 1) await pause(300);
      return result;
    })(); this.#active = work;
    try { return await work; } finally { if (this.#active === work) this.#active = null; }
  }
  intentStatus(binding) { return this.#call('intent', 'status', binding); }
  dispatchOriginal(binding) { return this.#call('intent', 'dispatch', binding); }
  observationStatus(binding) { return this.#call('settlement', 'status', binding); }
  observeOriginal(binding) { return this.#call('settlement', 'observe', binding); }
  // Test-driver-only operations. No deployment config/binding or HTTP route exposes these to a user/data plane.
  async fixturePrepare(image) { const p = await this.#ready; need(p); return p.intent.prepare(image); }
  async fixtureSnapshot() {
    await this.#ready;
    return { intent: this.ctx.storage.sql.exec('SELECT * FROM registry_stop_intent_v1').toArray()[0],
      history: this.ctx.storage.sql.exec('SELECT * FROM registry_stop_observation_v1 ORDER BY sequence').toArray(), trace: this.#trace };
  }
  async fixtureDrain() { try { await this.#active; } catch {} return true; }
  fetch() { return notFound(); }
}

let opened;
const controlCounts = { intentStatus: 0, dispatch: 0, observationStatus: 0, observe: 0, fullIdentityReads: 0 };
export class LocalRegistryControlEntryFixture extends WorkerEntrypoint {
  async #entry() {
    need(this.env.LOCAL_TEST_GUARD === MARK);
    if (!opened) opened = (async () => {
      const c = json(this.env.LOCAL_CONTROL_CONFIGURATION); need(c && typeof c === 'object' && !Array.isArray(c) && !Object.hasOwn(c, 'objectId'));
      const namespace = this.env.LOCAL_JOURNAL, id = namespace.idFromName(STOP_INTENT_SINGLETON);
      const binding = Object.freeze({ profile: PROFILE, objectId: id.toString(), targetId: c.targetId });
      const call = (counter, method) => async function () { need(arguments.length === 0); controlCounts[counter]++;
        // RPC result disposal must not leave a request/session-bound stub cached across later invocations.
        const stub = namespace.get(namespace.idFromName(STOP_INTENT_SINGLETON));
        return snapshotLocalRegistryControlRpcValue(await stub[method](binding)); };
      // The four ENTRY capabilities are zero-argument closures; the DO checks native object/target server binding before invoking an original zero-arg method.
      return createLocalRegistryControlEntry(JSON.stringify({ ...c, objectId: id.toString() }), { ...binding,
        intent: { status: call('intentStatus', 'intentStatus'), dispatch: call('dispatch', 'dispatchOriginal') },
        settlement: { status: call('observationStatus', 'observationStatus'), observe: call('observe', 'observeOriginal') } });
    })().catch(() => null);
    return opened;
  }
  async fixtureRequest(input) {
    const entry = await this.#entry(); if (!entry) return { status: 503, headers: [], body: '{"code":"LOCAL_ENTRY_CLOSED"}' };
    const request = new Request(input.url, { method: input.method, headers: input.headers, body: input.body });
    // EXPLICIT SYNTHETIC local identity, not propagated Access. Missing mode tests the real binding-context absence; no getIdentity lookup.
    const c = json(this.env.LOCAL_CONTROL_CONFIGURATION);
    const ctx = this.env.LOCAL_SYNTHETIC_CONTEXT === 'matching' ? { access: { aud: c.audience,
      getIdentity() { controlCounts.fullIdentityReads++; bad(); } } } : {};
    const r = await entry.fetch(request, ctx); return { status: r.status, headers: Array.from(r.headers), body: await r.text() };
  }
  fixtureCounts() { need(this.env.LOCAL_TEST_GUARD === MARK); return { ...controlCounts }; }
  fetch() { return notFound(); }
}
export default { fetch() { return notFound(); } };

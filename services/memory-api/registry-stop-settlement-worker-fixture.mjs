/** LOCAL TEST FACADE ONLY. Ordinary HTTP is always 404; no production binding/control/release entry. */
import { DurableObject } from 'cloudflare:workers';
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { createLocalRegistryStopIntent, STOP_INTENT_SINGLETON } from './registry-stop-intent.mjs';
import { createLocalRegistryStopSettlement } from './registry-stop-settlement.mjs';
const bad = () => { throw new Error('REGISTRY_STOP_SETTLEMENT_UNAVAILABLE'); };
export class LocalRegistryStopSettlementFixture extends DurableObject {
  #ready; #trace = []; #probeReads = 0;
  constructor(ctx, env) {
    super(ctx, env);
    this.#ready = (async () => {
      if (!ctx.id.equals(env.LOCAL_STOP_SETTLEMENT.idFromName(STOP_INTENT_SINGLETON))) return null;
      const gate = fn => ctx.blockConcurrencyWhile(fn);
      const intent = await createLocalRegistryStopIntent({ blockConcurrencyWhile: gate, storage: {
        sql: ctx.storage.sql, transactionSync: fn => ctx.storage.transactionSync(fn), sync: async () => {
          await ctx.storage.sync(); const row = ctx.storage.sql.exec('SELECT phase,revision,operation_id FROM registry_stop_intent_v1').toArray()[0];
          this.#trace.push({ kind: 'intent', ...row });
        },
      } }, JSON.parse(env.LOCAL_INTENT_CONFIGURATION), ctx.id.toString(), async expected => {
        const synced = this.#trace.filter(r => r.kind === 'intent').at(-1);
        if (synced?.phase !== 'pending' || synced.operation_id !== expected.operationId) bad();
        const response = await fetch('https://registry-stop-settlement.synthetic.invalid/stop', {
          method: 'POST', redirect: 'manual', credentials: 'omit', cache: 'no-store', signal: expected.signal,
          headers: { 'content-type': 'application/json', 'x-local-pending-sync-op': expected.operationId },
          body: JSON.stringify({ targetId: expected.targetId, operationId: expected.operationId, beforeImage: expected.beforeImage, afterImage: expected.afterImage }),
        });
        if (response.status !== 200 || response.redirected || !response.body) bad();
        const reader = response.body.getReader(); let size = 0;
        try { for (;;) { const part = await reader.read(); if (expected.signal.aborted) bad(); if (part.done) break; size += part.value.byteLength; if (size > 16384) bad(); } }
        finally { try { await reader.cancel(); } catch {} }
      });
      let faultUsed = false;
      const observeOriginal = async expected => {
        const synced = this.#trace.filter(r => r.kind === 'observation').at(-1);
        if (synced?.phase !== 'observing' || synced.sequence !== expected.observationSequence || synced.operation_id !== expected.operationId) bad();
        const { signal, ...bound } = expected;
        const response = await fetch('https://registry-stop-settlement.synthetic.invalid/observe', {
          method: 'POST', redirect: 'manual', credentials: 'omit', cache: 'no-store', signal,
          headers: { 'content-type': 'application/json', 'x-local-observation-sync-sequence': String(synced.sequence) }, body: JSON.stringify(bound),
        });
        if (response.status !== 200 || response.redirected || !response.body || response.headers.has('content-encoding')) bad();
        const reader = response.body.getReader(), chunks = []; let size = 0;
        try {
          for (;;) { const part = await reader.read(); if (signal.aborted) bad(); if (part.done) break;
            size += part.value.byteLength; if (size > 16384) bad(); chunks.push(part.value); }
        } finally { try { await reader.cancel(); } catch {} }
        const bytes = new Uint8Array(size); let at = 0;
        for (const chunk of chunks) { bytes.set(chunk, at); at += chunk.byteLength; }
        const decoded = decodeRawJson(bytes); if (!decoded.valid || signal.aborted) bad(); const value = decoded.value;
        // Trusted LOCAL fault seam; probes never arrive through a public/caller settlement interface.
        if (env.LOCAL_RESULT_PROBE === 'getter') Object.defineProperty(value, 'profile', { get: () => { this.#probeReads++; return expected.profile; }, enumerable: true });
        if (env.LOCAL_RESULT_PROBE === 'toJSON') value.toJSON = () => { this.#probeReads++; return value; };
        if (env.LOCAL_RESULT_PROBE === 'symbol') value[Symbol('extra')] = true;
        if (env.LOCAL_RESULT_PROBE === 'hidden') Object.defineProperty(value, 'extra', { value: true });
        if (env.LOCAL_RESULT_PROBE === 'prototype') Object.setPrototypeOf(value, { extra: true });
        return value;
      };
      const settlement = await createLocalRegistryStopSettlement({ blockConcurrencyWhile: gate, storage: {
        sql: ctx.storage.sql, transactionSync: fn => ctx.storage.transactionSync(fn), sync: async () => {
          await ctx.storage.sync(); // REAL sync first; the following ACK loss/delay is synthetic, not storage/replication failure.
          const row = ctx.storage.sql.exec('SELECT sequence,phase,operation_id FROM registry_stop_observation_v1 ORDER BY sequence DESC LIMIT 1').toArray()[0];
          const trace = { kind: 'observation', ...(row ?? { sequence: 0, phase: 'startup', operation_id: null }) }; this.#trace.push(trace);
          if (trace.phase === env.LOCAL_SYNC_DELAY_PHASE) await new Promise(resolve => setTimeout(resolve, 600));
          if (!faultUsed && trace.phase === env.LOCAL_SYNC_ACK_LOSS) { faultUsed = true; bad(); }
        },
      } }, env.LOCAL_CONFIGURATION === undefined ? undefined : JSON.parse(env.LOCAL_CONFIGURATION), ctx.id.toString(), observeOriginal);
      return { intent, settlement };
    })().catch(() => null);
  }
  async #call(component, method, args) { const p = await this.#ready; if (!p?.[component]) bad(); return p[component][method](...args); }
  intentStatus(...args) { return this.#call('intent', 'status', args); }
  readOriginal(...args) { return this.#call('intent', 'readOriginal', args); }
  prepare(...args) { return this.#call('intent', 'prepare', args); }
  dispatch(...args) { return this.#call('intent', 'dispatch', args); }
  status(...args) { return this.#call('settlement', 'status', args); }
  observe(...args) { return this.#call('settlement', 'observe', args); }
  async syncTrace() { await this.#ready; return this.#trace; }
  async probeReads() { await this.#ready; return this.#probeReads; }
  fetch() { return new Response(null, { status: 404, headers: { 'cache-control': 'no-store' } }); }
}
export default { fetch() { return new Response(null, { status: 404, headers: { 'cache-control': 'no-store' } }); } };

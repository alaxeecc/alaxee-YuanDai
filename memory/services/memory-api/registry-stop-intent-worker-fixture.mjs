/** LOCAL TEST FACADE ONLY. No deploy config/router/management authentication is provided. */
import { DurableObject } from 'cloudflare:workers';
import { createLocalRegistryStopIntent, STOP_INTENT_SINGLETON } from './registry-stop-intent.mjs';
const bad = () => { throw new Error('REGISTRY_STOP_INTENT_UNAVAILABLE'); };
export class LocalRegistryStopIntentFixture extends DurableObject {
  #ready; #trace = [];
  constructor(ctx, env) {
    super(ctx, env);
    this.#ready = (async () => {
      if (!ctx.id.equals(env.LOCAL_STOP_INTENT.idFromName(STOP_INTENT_SINGLETON))) return null;
      let faultUsed = false;
      const storage = { sql: ctx.storage.sql, transactionSync: fn => ctx.storage.transactionSync(fn), sync: async () => {
        await ctx.storage.sync(); // REAL sync first. Fault below is synthetic ACK loss, NOT physical disk/replication failure.
        const row = ctx.storage.sql.exec('SELECT phase,revision,operation_id FROM registry_stop_intent_v1').toArray()[0];
        this.#trace.push(row);
        if (row.phase === env.LOCAL_SYNC_DELAY_PHASE) await new Promise(resolve => setTimeout(resolve, 600));
        if (!faultUsed && row.phase === env.LOCAL_SYNC_ACK_LOSS) { faultUsed = true; bad(); }
      } };
      const send = async expected => {
        const synced = this.#trace.at(-1);
        if (synced?.phase !== 'pending' || synced.revision !== 2 || synced.operation_id !== expected.operationId) bad();
        const response = await fetch('https://registry-stop-intent.synthetic.invalid/stop', {
          method: 'POST', redirect: 'manual', credentials: 'omit', cache: 'no-store', signal: expected.signal,
          headers: { 'content-type': 'application/json', 'x-local-pending-sync-op': synced.operation_id },
          body: JSON.stringify({ targetId: expected.targetId, operationId: expected.operationId, beforeImage: expected.beforeImage, afterImage: expected.afterImage }),
        });
        if (response.status !== 200 || response.redirected || !response.body || response.headers.has('content-encoding')) bad();
        const reader = response.body.getReader(); let size = 0;
        try {
          for (;;) { const part = await reader.read(); if (expected.signal.aborted) bad(); if (part.done) break;
            size += part.value.byteLength; if (size > 16384) bad(); }
        } finally { try { await reader.cancel(); } catch {} }
        // Full EOF only indicates this synthetic transport finished. The journal never accepts it as registry settlement.
      };
      const configuration = env.LOCAL_CONFIGURATION === undefined ? undefined : JSON.parse(env.LOCAL_CONFIGURATION);
      return createLocalRegistryStopIntent({ storage, blockConcurrencyWhile: fn => ctx.blockConcurrencyWhile(fn) }, configuration, ctx.id.toString(), send);
    })().catch(() => null);
  }
  async #call(method, args) { const p = await this.#ready; if (p === null) bad(); return p[method](...args); }
  status(...args) { return this.#call('status', args); }
  readOriginal(...args) { return this.#call('readOriginal', args); }
  prepare(...args) { return this.#call('prepare', args); }
  dispatch(...args) { return this.#call('dispatch', args); }
  async syncTrace() { await this.#ready; return this.#trace; }
  async prepareAndMutate(image) {
    const p = await this.#ready; if (p === null) bad(); const pending = p.prepare(image);
    image.credential_epoch++; image.issuer = 'https://mutated.synthetic.invalid/auth/v1'; return pending;
  }
  async probeMalformed(image, mode) {
    const p = await this.#ready; if (p === null) bad(); let reads = 0;
    if (mode === 'getter') Object.defineProperty(image, 'issuer', { get() { reads++; return 'https://getter.synthetic.invalid/auth/v1'; } });
    if (mode === 'toJSON') image.toJSON = () => { reads++; return image; };
    if (mode === 'hidden') Object.defineProperty(image, 'extra', { value: true });
    if (mode === 'symbol') image[Symbol('extra')] = true;
    if (mode === 'prototype') Object.setPrototypeOf(image, { extra: true });
    try { await p.prepare(image); return { rejected: false, reads }; }
    catch (error) { return { rejected: error.message === 'REGISTRY_STOP_INTENT_UNAVAILABLE', reads }; }
  }
  fetch() { return new Response(null, { status: 404, headers: { 'cache-control': 'no-store' } }); }
}
export default { fetch() { return new Response(null, { status: 404, headers: { 'cache-control': 'no-store' } }); } };

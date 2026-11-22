/** LOCAL TEST ENTRY ONLY. No deploy config imports this class. RPC below is an unrouted harness, NOT control-plane authentication. */
import { DurableObject } from 'cloudflare:workers';
import { createLocalRegistryBootstrap } from './registry-bootstrap.mjs';
import { REGISTRY_SINGLETON } from './registry-policy.mjs';
import { requireValue, UNAVAILABLE } from './policy.mjs';

export class LocalRegistryBootstrapFixture extends DurableObject {
  #ready; #syncTrace = [];
  constructor(ctx, env) {
    super(ctx, env);
    this.#ready = (async () => {
      if (!ctx.id.equals(env.LOCAL_REGISTRY_BOOTSTRAP.idFromName(REGISTRY_SINGLETON))) return null;
      let faultUsed = false;
      const storage = {
        sql: ctx.storage.sql,
        transactionSync: work => ctx.storage.transactionSync(work),
        sync: async () => {
          await ctx.storage.sync(); // REAL sync first; the optional fault simulates a LOST ACK, not a disk failure.
          const row = ctx.storage.sql.exec('SELECT phase,revision,op_id FROM registry_bootstrap_v1').toArray()[0];
          this.#syncTrace.push(row);
          if (!faultUsed && row.phase === env.LOCAL_SYNTHETIC_SYNC_ACK_LOSS) {
            faultUsed = true; throw new Error('SYNTHETIC_SYNC_ACK_UNKNOWN');
          }
        },
      };
      const exchange = async ({ refreshToken, signal }) => {
        const last = this.#syncTrace.at(-1);
        requireValue(last?.phase === 'pending' && last.revision === 2);
        const url = 'https://registry-bootstrap.synthetic.invalid/auth/v1/token?grant_type=refresh_token';
        let reader;
        const response = await fetch(url, { method: 'POST', redirect: 'manual', credentials: 'omit', cache: 'no-store', signal,
          headers: { apikey: 'sb_publishable_synthetic_registry_bootstrap', 'content-type': 'application/json',
            accept: 'application/json', 'accept-encoding': 'identity', 'x-local-pending-sync-op': last.op_id },
          body: JSON.stringify({ refresh_token: refreshToken }) });
        try {
          requireValue(response.status === 200 && !response.redirected && response.url === url && response.body !== null
            && /^application\/json(?:;\s*charset=utf-8)?$/i.test(response.headers.get('content-type') ?? '')
            && !response.headers.has('content-encoding'));
          const declared = response.headers.get('content-length');
          requireValue(declared === null || (/^(?:0|[1-9][0-9]{0,4})$/.test(declared) && Number(declared) <= 65536));
          reader = response.body.getReader(); const chunks = []; let size = 0;
          for (;;) {
            const part = await reader.read(); requireValue(!signal.aborted);
            if (part.done) break;
            requireValue(part.value instanceof Uint8Array && part.value.byteLength <= 65536 - size);
            chunks.push(part.value); size += part.value.byteLength;
          }
          requireValue(declared === null || Number(declared) === size);
          const bytes = new Uint8Array(size); let offset = 0;
          for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
          return bytes;
        } finally { if (reader) try { reader.cancel().catch(() => {}); } catch {} }
      };
      return createLocalRegistryBootstrap({ storage, blockConcurrencyWhile: work => ctx.blockConcurrencyWhile(work) },
        env.LOCAL_BOOTSTRAP_CONFIGURATION, env.LOCAL_BOOTSTRAP_WRAPPING_KEY, ctx.id.toString(), exchange);
    })().catch(() => null); // No credential or vendor error crosses even this test-only facade.
  }
  async #call(method, args) {
    const primitive = await this.#ready;
    if (primitive === null) throw new Error(UNAVAILABLE);
    return primitive[method](...args);
  }
  status(...args) { return this.#call('status', args); }
  stage(...args) { return this.#call('stage', args); }
  attempt(...args) { return this.#call('attempt', args); }
  isolateLocally(...args) { return this.#call('isolateLocally', args); }
  async syncTrace() { await this.#ready; return this.#syncTrace; } // Non-secret TEST instrumentation only.
  fetch() { return new Response(null, { status: 404, headers: { 'cache-control': 'no-store' } }); }
}
export default { fetch() { return new Response(null, { status: 404, headers: { 'cache-control': 'no-store' } }); } };

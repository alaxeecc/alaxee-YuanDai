/** Default-closed internal DO candidate. No public token endpoint, enrol/reset RPC, alarm, or deployment. */
import { DurableObject } from 'cloudflare:workers';
import { parseConfiguration, completeProfile, verifyAccess, seal, unseal, jsonBytes, opaqueRefresh,
  requireValue, SINGLETON, UNAVAILABLE, MAX_VERSION, REFRESH_MARGIN_SECONDS } from './policy.mjs';
import { INITIALIZE, METADATA } from './storage.mjs';

export class GatewayCredentialCustody extends DurableObject {
  #ctx; #sql; #ready; #profile = null; #halted = false;
  constructor(ctx, env) {
    super(ctx, env); this.#ctx = ctx;
    this.#ready = ctx.blockConcurrencyWhile(async () => {
      try {
        this.#sql = ctx.storage.sql; this.#sql.exec(INITIALIZE).toArray();
        const c = parseConfiguration(env.CUSTODY_CONFIGURATION);
        if (!c) { this.#isolate('disabled'); await ctx.storage.sync(); return; }
        // Only this fixed-name object in its own configured namespace may release credentials.
        requireValue(ctx.id.equals(env.GATEWAY_CREDENTIALS.idFromName(SINGLETON)));
        const p = await completeProfile(c, env.CUSTODY_WRAPPING_KEY, ctx.id.toString());
        const row = this.#meta();
        if (row.version > 0 && row.binding !== p.binding) {
          this.#isolate('binding_mismatch'); await ctx.storage.sync(); return;
        }
        this.#profile = p;
      } catch {
        this.#halted = true;
        try { this.#isolate('startup_rejected'); await ctx.storage.sync(); } catch { /* No persistence claim. */ }
      }
    });
  }
  #meta() {
    const rows = this.#sql.exec(METADATA).toArray();
    requireValue(rows.length === 1 && rows[0].schema_version === 1); return rows[0];
  }
  #isolate(reason, version) {
    this.#sql.exec(`UPDATE gateway_credentials_v1 SET state='isolated',op_id=NULL,reason=?
      WHERE slot=1 AND state='active' AND (? IS NULL OR version=?)`, reason, version ?? null, version ?? null).toArray();
  }
  #matches(row, state, op = null) {
    const current = this.#meta();
    return current.state === state && current.version === row.version && current.binding === row.binding
      && current.expires_at === row.expires_at && current.op_id === op;
  }
  #check(start, wall, p) {
    const now = Math.floor(Date.now() / 1000);
    requireValue(!this.#halted && this.#profile === p && performance.now() - start < p.timeoutMs
      && now >= wall && now < p.validUntil);
    return now;
  }
  async #gate(work) {
    // Every acquire admission and completed-set write uses this short DO input gate. NEVER hold it over Auth I/O.
    // Catch ordinary policy/storage rejection inside the callback: blockConcurrencyWhile rejection resets a DO.
    const outcome = await this.#ctx.blockConcurrencyWhile(async () => {
      try { return { value:await work() }; } catch { return null; }
    });
    requireValue(outcome !== null); return outcome.value;
  }
  async #rejectActive(reason, version) {
    try {
      await this.#gate(async () => { this.#isolate(reason, version); await this.#ctx.storage.sync(); });
    } catch { this.#halted = true; } // A failed isolation write never permits an in-memory fallback.
  }
  async credentials() {
    let row;
    try {
      requireValue(arguments.length === 0); await this.#ready;
      const p = this.#profile; requireValue(p !== null);
      const start = performance.now(), wall = Math.floor(Date.now() / 1000);
      const prepared = await this.#gate(async () => {
        this.#check(start, wall, p);
        row = this.#sql.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1').toArray()[0];
        requireValue(row && row.schema_version === 1 && row.state === 'active' && row.binding === p.binding
          && Number.isSafeInteger(row.version) && row.version >= 1 && row.version <= MAX_VERSION && row.op_id === null);
        const old = await unseal(p, row), claim = await verifyAccess(old.accessToken, p, true);
        requireValue(row.expires_at === claim.expiresAt && this.#matches(row, 'active'));
        const now = this.#check(start, wall, p);
        if (claim.expiresAt - now > REFRESH_MARGIN_SECONDS) return { old, claim, op:null };
        requireValue(row.version < MAX_VERSION);
        const op = crypto.randomUUID();
        this.#ctx.storage.transactionSync(() => {
          const changed = this.#sql.exec(`UPDATE gateway_credentials_v1 SET state='refresh_pending',op_id=?,reason='refresh_pending'
            WHERE slot=1 AND state='active' AND version=? AND binding=? RETURNING version,op_id`, op, row.version, p.binding).toArray();
          // RETURNING proves the conditional row transition; fully consume all cursors before awaiting.
          requireValue(changed.length === 1 && changed[0].version === row.version && changed[0].op_id === op);
          // A pending marker cannot authorize dispatch while silently changing the retained encrypted set.
          const pending = this.#sql.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1').toArray();
          requireValue(pending.length === 1);
          const actual = pending[0];
          requireValue(actual.slot === 1 && actual.schema_version === 1 && actual.state === 'refresh_pending'
            && actual.version === row.version && actual.binding === row.binding && actual.expires_at === row.expires_at
            && actual.nonce === row.nonce && actual.envelope === row.envelope
            && actual.op_id === op && actual.reason === 'refresh_pending');
        });
        await this.#ctx.storage.sync(); // Pending, base version, unique operation and tuple binding reach disk BEFORE dispatch.
        this.#check(start, wall, p); requireValue(this.#matches(row, 'refresh_pending', op));
        return { old, claim, op };
      });
      let credentials = Object.freeze({ apiKey:p.apiKey, gatewayToken:prepared.old.accessToken });
      if (prepared.op !== null) {
        const result = await this.#refresh(row, prepared, start, wall, p);
        row = { ...row, version:result.version, expires_at:result.expiresAt };
        credentials = result.credentials;
      }
      const finishedAt = this.#check(start, wall, p);
      requireValue(this.#matches(row, 'active') && row.expires_at - finishedAt > REFRESH_MARGIN_SECONDS);
      return credentials; // No await after the final state/clock check before publication.
    } catch {
      // Never clear pending, repeat refresh, or overwrite another operation's/newer version's state.
      if (row?.state === 'active') await this.#rejectActive('credential_rejected', row.version);
      throw new Error(UNAVAILABLE);
    }
  }
  async #refresh(row, { old, claim:oldClaim, op }, start, wall, p) {
    const nextVersion = row.version + 1, controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), Math.max(1, p.timeoutMs - (performance.now() - start)));
    let reader, activated = false;
    try {
      this.#check(start, wall, p); requireValue(this.#matches(row, 'refresh_pending', op));
      const url = p.origin + '/auth/v1/token?grant_type=refresh_token';
      // Workers supports manual, not redirect:error. Only the original URL's HTTP 200 is accepted below.
      const response = await fetch(url, { method:'POST', redirect:'manual', credentials:'omit', cache:'no-store', signal:controller.signal,
        headers:{ apikey:p.apiKey, 'content-type':'application/json', accept:'application/json', 'accept-encoding':'identity' },
        body:JSON.stringify({ refresh_token:old.refreshToken }) });
      requireValue(response.status === 200 && !response.redirected && response.url === url && response.body !== null
        && /^application\/json(?:;\s*charset=utf-8)?$/i.test(response.headers.get('content-type') ?? '')
        && !response.headers.has('content-encoding'));
      const declared = response.headers.get('content-length');
      requireValue(declared === null || (/^(?:0|[1-9][0-9]{0,4})$/.test(declared) && Number(declared) <= 65536));
      reader = response.body.getReader(); const chunks = []; let size = 0;
      for (;;) {
        const part = await reader.read(); this.#check(start, wall, p);
        if (part.done) break;
        requireValue(part.value instanceof Uint8Array && part.value.byteLength <= 65536 - size);
        chunks.push(part.value); size += part.value.byteLength;
      }
      requireValue(declared === null || Number(declared) === size);
      const bytes = new Uint8Array(size); let offset = 0;
      for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
      let result;
      try { result = jsonBytes(bytes); } finally { bytes.fill(0); }
      requireValue(result !== null && typeof result === 'object' && !Array.isArray(result)
        && result.token_type === 'bearer' && opaqueRefresh(result.refresh_token) && result.refresh_token !== old.refreshToken);
      const claim = await verifyAccess(result.access_token, p);
      requireValue(claim.issuedAt >= oldClaim.issuedAt);
      // expires_in/expires_at (and unrelated user metadata) never substitute for the verified JWT tuple/exp.
      const encrypted = await seal(p, { accessToken:result.access_token, refreshToken:result.refresh_token }, nextVersion, claim.expiresAt);
      await this.#gate(async () => {
        const now = this.#check(start, wall, p);
        requireValue(claim.expiresAt - now > REFRESH_MARGIN_SECONDS && this.#matches(row, 'refresh_pending', op));
        // A statement/cursor error (e.g. AFTER UPDATE RAISE(FAIL)) need not undo its row changes.
        // Roll back the whole completion on ANY synchronous error, including result validation.
        this.#ctx.storage.transactionSync(() => {
          const stored = this.#sql.exec(`UPDATE gateway_credentials_v1 SET state='active',version=?,expires_at=?,nonce=?,envelope=?,op_id=NULL,reason='none'
            WHERE slot=1 AND state='refresh_pending' AND version=? AND binding=? AND op_id=? RETURNING version`,
            nextVersion, claim.expiresAt, encrypted.nonce, encrypted.envelope, row.version, p.binding, op).toArray();
          requireValue(stored.length === 1 && stored[0].version === nextVersion);
          // RETURNING alone can precede AFTER-trigger changes. Check the actual complete row,
          // including both encrypted-set fields, before the transaction can stop rolling back.
          const completed = this.#sql.exec('SELECT * FROM gateway_credentials_v1 WHERE slot=1').toArray();
          requireValue(completed.length === 1);
          const actual = completed[0];
          requireValue(actual.slot === 1 && actual.schema_version === 1 && actual.state === 'active'
            && actual.version === nextVersion && actual.binding === p.binding && actual.expires_at === claim.expiresAt
            && actual.nonce === encrypted.nonce && actual.envelope === encrypted.envelope
            && actual.op_id === null && actual.reason === 'none');
        });
        activated = true;
        await this.#ctx.storage.sync(); // Whole new access+refresh set and increased version BEFORE any acquire can publish it.
        this.#check(start, wall, p);
        requireValue(this.#matches({ ...row, version:nextVersion, expires_at:claim.expiresAt }, 'active'));
      });
      return { credentials:Object.freeze({ apiKey:p.apiKey, gatewayToken:result.access_token }), version:nextVersion, expiresAt:claim.expiresAt };
    } catch {
      if (activated) await this.#rejectActive('completion_unavailable', nextVersion);
      throw new Error(UNAVAILABLE);
    } finally {
      clearTimeout(timer); controller.abort();
      if (reader) { try { reader.cancel().catch(() => {}); } catch {} }
    }
  }
  // Binding-only RPC above; no caller-controlled URL, bootstrap, reset, token HTTP route, or management capability.
  fetch() { return new Response(null, { status:404, headers:{ 'cache-control':'no-store' } }); }
}

/** LOCAL one-shot bootstrap journal primitive. No HTTP/RPC entry, Auth client, registration writer or credential publication. */
import { createRegistryCredentialPolicy } from './registry-policy.mjs';
import { parseConfiguration, opaqueRefresh, requireValue, from64, to64, jsonBytes, UNAVAILABLE,
  REFRESH_MARGIN_SECONDS } from './policy.mjs';

const encoder = new TextEncoder();
const fields = ['slot', 'schema_version', 'phase', 'revision', 'credential_version', 'binding', 'expires_at', 'nonce', 'envelope', 'op_id', 'reason'];
const mutable = fields.slice(2);
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const same = (a, b) => fields.every(k => a[k] === b[k]);
const unavailable = () => new Error(UNAVAILABLE);
const initialize = `CREATE TABLE registry_bootstrap_v1 (
  slot INTEGER PRIMARY KEY CHECK(slot=1), schema_version INTEGER NOT NULL CHECK(schema_version=1),
  phase TEXT NOT NULL CHECK(phase IN ('empty','staged','pending','sealed_unreleased','isolated')),
  revision INTEGER NOT NULL CHECK(revision BETWEEN 0 AND 4),
  credential_version INTEGER NOT NULL CHECK(credential_version IN (0,1)),
  binding TEXT NOT NULL, expires_at INTEGER NOT NULL CHECK(expires_at BETWEEN 0 AND 253402300799),
  nonce TEXT, envelope TEXT, op_id TEXT, reason TEXT NOT NULL,
  CHECK((nonce IS NULL AND envelope IS NULL AND op_id IS NULL) OR (nonce IS NOT NULL AND envelope IS NOT NULL AND op_id IS NOT NULL))
) STRICT;
INSERT INTO registry_bootstrap_v1 VALUES(1,1,'empty',0,0,'',0,NULL,NULL,NULL,'unprovisioned');`;

/** Trusted INTERNAL constructor inputs, not caller authorization. exchange is an explicit complete-bytes test seam, NOT Auth. */
export async function createLocalRegistryBootstrap(ctx, rawConfiguration, wrappingKey, objectId, exchange) {
  try {
    const c = parseConfiguration(rawConfiguration);
    if (c === null) return null; // Default closed, no key or storage access.
    requireValue(typeof exchange === 'function');
    const p = await createRegistryCredentialPolicy(rawConfiguration, wrappingKey, objectId);
    const raw = from64(wrappingKey); let initialKey;
    try { initialKey = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt', 'decrypt']); }
    finally { raw.fill(0); }
    const storage = ctx.storage, sql = storage.sql, timeoutMs = c.timeoutMs ?? 10000;
    let halted = false, stageConsumed = false, stagedHere = null;
    function read() {
      const rows = sql.exec('SELECT * FROM registry_bootstrap_v1').toArray();
      requireValue(rows.length === 1); const r = rows[0];
      requireValue(Object.keys(r).length === fields.length && fields.every(k => Object.hasOwn(r, k)) && r.slot === 1 && r.schema_version === 1
        && Number.isInteger(r.revision) && r.revision >= 0 && r.revision <= 4 && [0, 1].includes(r.credential_version)
        && Number.isSafeInteger(r.expires_at) && r.expires_at >= 0 && r.expires_at <= 253402300799);
      const blank = r.binding === '' && r.credential_version === 0 && r.expires_at === 0
        && r.nonce === null && r.envelope === null && r.op_id === null;
      const encrypted = typeof r.binding === 'string' && /^[A-Za-z0-9_-]{43}$/.test(r.binding)
        && typeof r.op_id === 'string' && uuid.test(r.op_id) && typeof r.nonce === 'string' && r.nonce.length === 16
        && typeof r.envelope === 'string' && r.envelope.length > 0 && r.envelope.length <= 20000;
      const states = {
        empty: r.revision === 0 && blank && r.reason === 'unprovisioned',
        staged: r.revision === 1 && encrypted && r.credential_version === 0 && r.expires_at === 0 && r.reason === 'initial_refresh_staged',
        pending: r.revision === 2 && encrypted && r.credential_version === 0 && r.expires_at === 0 && r.reason === 'initial_refresh_pending',
        sealed_unreleased: r.revision === 3 && encrypted && r.credential_version === 1 && r.expires_at > 0 && r.reason === 'local_sealed_not_authorized',
        isolated: r.revision >= 1 && (blank || encrypted) && ['stage_unavailable', 'pending_unavailable', 'completion_unavailable', 'startup_rejected', 'local_isolation'].includes(r.reason),
      };
      requireValue(Object.hasOwn(states, r.phase) && states[r.phase] === true); return Object.freeze(r);
    }
    async function gate(work) {
      // Catch normal rejection inside the short input gate; NEVER hold it over exchange/HTTP.
      const result = await ctx.blockConcurrencyWhile(async () => {
        try { return { value: await work() }; } catch { return null; }
      });
      requireValue(result !== null); return result.value;
    }
    function transition(before, expected) {
      storage.transactionSync(() => {
        requireValue(same(read(), before));
        const changed = sql.exec(`UPDATE registry_bootstrap_v1 SET ${mutable.map(k => k + '=?').join(',')}
          WHERE slot=1 AND schema_version=1 AND phase=? AND revision=? RETURNING revision`,
          ...mutable.map(k => expected[k]), before.phase, before.revision).toArray();
        requireValue(changed.length === 1 && changed[0].revision === expected.revision);
        // RETURNING may precede AFTER-trigger side effects. Validate ALL actual fields while rollback is still possible.
        requireValue(same(read(), expected));
      });
    }
    const initialAAD = op => encoder.encode(JSON.stringify(['registry-bootstrap-initial.v1-local-candidate', p.binding, op, 1]));
    async function sealInitial(refreshToken, op) {
      const iv = crypto.getRandomValues(new Uint8Array(12)), bytes = encoder.encode(JSON.stringify({ refreshToken }));
      try {
        const encrypted = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: initialAAD(op) }, initialKey, bytes);
        return { nonce: to64(iv), envelope: to64(new Uint8Array(encrypted)) };
      } finally { bytes.fill(0); }
    }
    async function openInitial(row) {
      requireValue(row.binding === p.binding && row.credential_version === 0 && row.envelope.length <= 4096);
      const iv = from64(row.nonce); requireValue(iv.length === 12);
      const bytes = new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv,
        additionalData: initialAAD(row.op_id) }, initialKey, from64(row.envelope)));
      try {
        const value = jsonBytes(bytes);
        requireValue(value !== null && typeof value === 'object' && !Array.isArray(value)
          && Object.keys(value).length === 1 && Object.hasOwn(value, 'refreshToken') && opaqueRefresh(value.refreshToken));
        return value.refreshToken;
      } finally { bytes.fill(0); }
    }
    function check(start, wall, signal) {
      const ms = Date.now();
      requireValue(!halted && performance.now() - start < timeoutMs && ms >= wall && Math.floor(ms / 1000) < c.validUntil
        && (signal === undefined || !signal.aborted));
      return Math.floor(ms / 1000);
    }
    function receipt(row) {
      return Object.freeze({ phase: row.phase, revision: row.revision, credentialVersion: row.credential_version,
        operationId: row.op_id, binding: row.binding, expiresAt: row.expires_at,
        credentialsPublished: false, authorizationGranted: false, registryCommitConfirmed: false });
    }
    async function isolate(reason, eligible = () => true) {
      stagedHere = null;
      return gate(async () => {
        const row = read();
        if (row.phase === 'isolated') {
          // A prior sync ACK may be unknown in this SAME instance. A local read is not a new persistence acknowledgement.
          await storage.sync(); requireValue(same(read(), row)); return row;
        }
        if (!eligible(row)) return row;
        const next = { ...row, phase: 'isolated', revision: row.revision + 1, reason };
        transition(row, next); await storage.sync(); requireValue(same(read(), next)); return next;
      });
    }
    await gate(async () => {
      storage.transactionSync(() => {
        const found = sql.exec("SELECT name FROM sqlite_master WHERE type='table' AND name='registry_bootstrap_v1'").toArray();
        requireValue(found.length <= 1);
        if (found.length === 0) sql.exec(initialize).toArray(); // Never reinsert an empty/missing row in an EXISTING table.
        read();
      });
      await storage.sync();
    });
    const existing = read();
    if (!['empty', 'isolated'].includes(existing.phase)) {
      try {
        requireValue(existing.binding === p.binding);
        if (existing.credential_version === 0) await openInitial(existing);
        else await p.unseal({ version: 1, expires_at: existing.expires_at, nonce: existing.nonce, envelope: existing.envelope });
      } catch { await isolate('startup_rejected'); }
    }
    // No restart resumes stage/attempt or obtains a volatile dispatch lease. Old snapshots still need independent recovery evidence.
    return Object.freeze({
      async status() {
        try { requireValue(arguments.length === 0); return await gate(() => receipt(read())); }
        catch { throw unavailable(); }
      },
      async stage(refreshToken) {
        let entered = false, op;
        try {
          requireValue(arguments.length === 1 && opaqueRefresh(refreshToken));
          const start = performance.now(), wall = Date.now();
          const row = await gate(async () => {
            check(start, wall); const before = read();
            requireValue(!stageConsumed && before.phase === 'empty'); stageConsumed = true; entered = true;
            op = crypto.randomUUID(); const encrypted = await sealInitial(refreshToken, op);
            check(start, wall);
            const next = { ...before, phase: 'staged', revision: 1, binding: p.binding, ...encrypted,
              op_id: op, reason: 'initial_refresh_staged' };
            transition(before, next); await storage.sync(); check(start, wall); requireValue(same(read(), next));
            stagedHere = op; return next;
          });
          check(start, wall); requireValue(same(read(), row) && stagedHere === op);
          return receipt(row); // Only metadata, never the refresh value or an authorization verdict.
        } catch {
          if (entered) try { await isolate('stage_unavailable', r => r.phase === 'empty' || (r.phase === 'staged' && r.op_id === op)); }
          catch { halted = true; }
          throw unavailable();
        }
      },
      async attempt() {
        let before, pending, completed, entered = false, timer, controller;
        try {
          requireValue(arguments.length === 0); const start = performance.now(), wall = Date.now();
          const prepared = await gate(async () => {
            check(start, wall); before = read();
            requireValue(before.phase === 'staged' && before.binding === p.binding && stagedHere === before.op_id);
            stagedHere = null; entered = true; // Consume this instance's one dispatch lease BEFORE any fallible work.
            const refreshToken = await openInitial(before); check(start, wall); requireValue(same(read(), before));
            pending = { ...before, phase: 'pending', revision: 2, reason: 'initial_refresh_pending' };
            transition(before, pending); await storage.sync(); check(start, wall); requireValue(same(read(), pending));
            return { refreshToken };
          });
          controller = new AbortController();
          const aborted = new Promise((resolve, reject) => controller.signal.addEventListener('abort', () => reject(unavailable()), { once: true }));
          timer = setTimeout(() => controller.abort(), Math.max(1, timeoutMs - (performance.now() - start)));
          const work = Promise.resolve().then(() => {
            check(start, wall, controller.signal); requireValue(same(read(), pending));
            return exchange(Object.freeze({ refreshToken: prepared.refreshToken, signal: controller.signal })); // Exactly ONE call; no gate held.
          });
          const bytes = await Promise.race([work, aborted]); check(start, wall, controller.signal);
          requireValue(bytes instanceof Uint8Array && bytes.byteLength <= 65536);
          let result;
          try { result = jsonBytes(bytes); } finally { bytes.fill(0); } // Exchange must deliver full EOF, not a body prefix.
          requireValue(result !== null && typeof result === 'object' && !Array.isArray(result) && result.token_type === 'bearer'
            && opaqueRefresh(result.refresh_token) && result.refresh_token !== prepared.refreshToken);
          const claim = await p.verifyAccess(result.access_token); check(start, wall, controller.signal);
          requireValue(claim.expiresAt - Math.floor(Date.now() / 1000) > REFRESH_MARGIN_SECONDS);
          const encrypted = await p.seal({ accessToken: result.access_token, refreshToken: result.refresh_token }, 1, claim.expiresAt);
          const row = await gate(async () => {
            requireValue(claim.expiresAt - check(start, wall, controller.signal) > REFRESH_MARGIN_SECONDS);
            const next = { ...pending, phase: 'sealed_unreleased', revision: 3, credential_version: 1,
              expires_at: claim.expiresAt, ...encrypted, reason: 'local_sealed_not_authorized' };
            transition(pending, next); completed = next;
            await storage.sync(); requireValue(claim.expiresAt - check(start, wall, controller.signal) > REFRESH_MARGIN_SECONDS);
            requireValue(same(read(), next)); return next;
          });
          requireValue(claim.expiresAt - check(start, wall, controller.signal) > REFRESH_MARGIN_SECONDS && same(read(), row));
          return receipt(row); // Still NOT a credential publisher or registry/current-head authority.
        } catch {
          // Failed completion transaction leaves the EXACT pending row; unknown external results NEVER clear/retry it.
          try {
            if (completed) await isolate('completion_unavailable', r => same(r, completed));
            else if (entered) await isolate('pending_unavailable', r => r.phase === 'staged' && r.op_id === before.op_id);
          } catch { halted = true; }
          throw unavailable();
        } finally { clearTimeout(timer); controller?.abort(); }
      },
      async isolateLocally() {
        let entered = false;
        try {
          requireValue(arguments.length === 0); entered = true;
          const row = await isolate('local_isolation'); return receipt(row);
        } catch { if (entered) halted = true; throw unavailable(); }
      },
    });
  } catch { throw unavailable(); }
}

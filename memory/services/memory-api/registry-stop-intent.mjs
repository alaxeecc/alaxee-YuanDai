/** LOCAL non-secret stop-intent journal only. No credentials, control authentication, registry client or release gate. */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
const PROFILE = 'supabase-auth-registry-read.v1-local-candidate';
export const STOP_INTENT_SINGLETON = 'registry-stop-intent.v1-local-candidate';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const IMAGE = ['singleton', 'issuer', 'subject', 'session_id', 'generation', 'credential_epoch', 'enabled', 'state', 'valid_from', 'valid_until', 'max_token_seconds'];
const FIELDS = ['slot', 'schema_version', 'profile', 'object_id', 'target_id', 'phase', 'revision', 'operation_id', 'before_image', 'after_image', 'reason'];
const bad = () => { throw new Error('REGISTRY_STOP_INTENT_UNAVAILABLE'); };
function data(raw, required, optional = []) {
  if (!raw || typeof raw !== 'object' || ![Object.prototype, null].includes(Object.getPrototypeOf(raw))) bad();
  const keys = Reflect.ownKeys(raw), out = {};
  if (required.some(k => !Object.hasOwn(raw, k)) || keys.some(k => typeof k !== 'string' || !required.includes(k) && !optional.includes(k))) bad();
  for (const k of keys) { const d = Object.getOwnPropertyDescriptor(raw, k); if (!Object.hasOwn(d, 'value')) bad(); Object.defineProperty(out, k, { value: d.value, enumerable: true }); }
  return out;
}
function image(raw) {
  const r = data(raw, IMAGE), out = {};
  if (r.singleton !== true || typeof r.issuer !== 'string' || !r.issuer.isWellFormed() || r.issuer.length > 256) bad();
  const u = new URL(r.issuer);
  if (u.protocol !== 'https:' || u.username || u.password || u.port || u.search || u.hash || u.origin + '/auth/v1' !== r.issuer) bad();
  if (!['subject', 'session_id', 'generation'].every(k => typeof r[k] === 'string' && UUID.test(r[k]))
    || !Number.isSafeInteger(r.credential_epoch) || r.credential_epoch < 1 || r.credential_epoch > Number.MAX_SAFE_INTEGER - 1
    || typeof r.enabled !== 'boolean' || !['active', 'isolated', 'refresh_pending', 'revoked'].includes(r.state)
    || !r.enabled && r.state === 'revoked' || !Number.isInteger(r.max_token_seconds) || r.max_token_seconds < 60 || r.max_token_seconds > 300) bad();
  for (const k of ['valid_from', 'valid_until']) if (typeof r[k] !== 'string'
    || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00$/.test(r[k]) || !Number.isFinite(Date.parse(r[k]))) bad();
  if (Date.parse(r.valid_until) <= Date.parse(r.valid_from)) bad();
  for (const k of IMAGE) out[k] = r[k]; // Stable, primitive-only exact PG image; never call caller toJSON/getters.
  return Object.freeze(out);
}
const after = before => Object.freeze({ ...before, enabled: false, state: 'revoked', credential_epoch: before.credential_epoch + 1 });
const same = (a, b) => FIELDS.every(k => a[k] === b[k]);
function parse(text) {
  if (typeof text !== 'string' || !text.isWellFormed() || new TextEncoder().encode(text).length > 8192) bad();
  const r = decodeRawJson(new TextEncoder().encode(text)); if (!r.valid) bad(); return r.value;
}
const flags = { registryStopConfirmed: false, authorizationGranted: false, credentialsPublished: false, hostedAdmission: false };

/** All inputs are trusted INTERNAL seams, not authorization or independent-currentness evidence. */
export async function createLocalRegistryStopIntent(ctx, rawConfiguration, objectId, send) {
  try {
    if (rawConfiguration === null || rawConfiguration === undefined) return null;
    const c = data(rawConfiguration, ['enabled'], ['targetId', 'timeoutMs']); if (c.enabled !== true) return null;
    if (typeof c.targetId !== 'string' || !UUID.test(c.targetId) || typeof objectId !== 'string' || !/^[0-9a-f]{64}$/.test(objectId) || typeof send !== 'function') bad();
    const targetId = c.targetId, timeoutMs = c.timeoutMs ?? 3000;
    if (!Number.isInteger(timeoutMs) || timeoutMs < 50 || timeoutMs > 3000) bad();
    const storage = ctx.storage, sql = storage.sql;
    let halted = false, prepareConsumed = true, stagedHere = null; // Existing EMPTY rows never restore allocation permission (RGI17).
    function read() {
      const rows = sql.exec('SELECT * FROM registry_stop_intent_v1').toArray(); if (rows.length !== 1) bad();
      const r = data(rows[0], FIELDS);
      if (r.slot !== 1 || r.schema_version !== 1 || r.profile !== PROFILE || r.object_id !== objectId || r.target_id !== targetId) bad();
      if (r.phase === 'empty') {
        if (r.revision !== 0 || r.operation_id !== null || r.before_image !== null || r.after_image !== null || r.reason !== 'unprovisioned') bad();
      } else {
        if (!['staged', 'pending', 'isolated'].includes(r.phase) || r.revision !== (r.phase === 'pending' ? 2 : 1)
          || r.reason !== { staged: 'intent_staged', pending: 'dispatch_unconfirmed', isolated: 'prepare_unconfirmed' }[r.phase]
          || typeof r.operation_id !== 'string' || !UUID.test(r.operation_id)) bad();
        const before = image(parse(r.before_image));
        if (JSON.stringify(before) !== r.before_image || JSON.stringify(after(before)) !== r.after_image) bad();
      }
      return Object.freeze(r);
    }
    async function gate(work) {
      const out = await ctx.blockConcurrencyWhile(async () => { try { return { value: await work() }; } catch { return null; } });
      if (out === null) bad(); return out.value;
    }
    function transition(before, next) {
      storage.transactionSync(() => {
        if (!same(read(), before)) bad();
        const changed = sql.exec(`UPDATE registry_stop_intent_v1 SET phase=?,revision=?,operation_id=?,before_image=?,after_image=?,reason=?
          WHERE slot=1 AND phase=? AND revision=? RETURNING revision`, next.phase, next.revision, next.operation_id, next.before_image, next.after_image,
          next.reason, before.phase, before.revision).toArray();
        if (changed.length !== 1 || changed[0].revision !== next.revision || !same(read(), next)) bad();
      }); // Check the complete REAL row while rollback is still possible, not only RETURNING.
    }
    const receipt = r => Object.freeze({ phase: r.phase, revision: r.revision, operationId: r.operation_id, ...flags });
    const original = r => r.phase === 'empty' ? null : Object.freeze({ targetId: r.target_id, operationId: r.operation_id,
      beforeImage: image(parse(r.before_image)), afterImage: Object.freeze(parse(r.after_image)), ...flags });
    const live = (deadline, signal) => { if (halted || performance.now() >= deadline || signal?.aborted) bad(); };
    await gate(async () => {
      storage.transactionSync(() => {
        const found = sql.exec("SELECT name FROM sqlite_master WHERE type='table' AND name='registry_stop_intent_v1'").toArray();
        if (found.length === 0) {
          sql.exec(`CREATE TABLE registry_stop_intent_v1 (
            slot INTEGER PRIMARY KEY CHECK(slot=1),schema_version INTEGER NOT NULL CHECK(schema_version=1),
            profile TEXT NOT NULL,object_id TEXT NOT NULL,target_id TEXT NOT NULL,
            phase TEXT NOT NULL CHECK(phase IN ('empty','staged','pending','isolated')),revision INTEGER NOT NULL CHECK(revision BETWEEN 0 AND 2),
            operation_id TEXT,before_image TEXT,after_image TEXT,reason TEXT NOT NULL
          ) STRICT;`).toArray();
          sql.exec("INSERT INTO registry_stop_intent_v1 VALUES(1,1,?,?,?,'empty',0,NULL,NULL,NULL,'unprovisioned')", PROFILE, objectId, targetId).toArray();
          prepareConsumed = false; // Only THIS fresh constructor plus its acknowledged startup sync can ever prepare once.
        }
        read(); // Existing missing/corrupt row is NEVER seeded or replaced.
      });
      await storage.sync(); read();
    });
    // Recreating a runtime NEVER recreates an allocation/dispatch lease, even for an empty/valid staged intent.
    return Object.freeze({
      async status() { try { if (arguments.length !== 0) bad(); return await gate(() => receipt(read())); } catch { bad(); } },
      async readOriginal() { try { if (arguments.length !== 0) bad(); return await gate(() => original(read())); } catch { bad(); } },
      async prepare(rawBefore) {
        let entered = false, planned;
        try {
          if (arguments.length !== 1) bad(); const beforeImage = image(rawBefore), deadline = performance.now() + timeoutMs;
          const row = await gate(async () => {
            live(deadline); const before = read(); if (prepareConsumed || before.phase !== 'empty') bad();
            prepareConsumed = true; entered = true;
            const next = planned = { ...before, phase: 'staged', revision: 1, operation_id: crypto.randomUUID(), before_image: JSON.stringify(beforeImage),
              after_image: JSON.stringify(after(beforeImage)), reason: 'intent_staged' };
            transition(before, next); await storage.sync(); live(deadline); if (!same(read(), next)) bad();
            stagedHere = next.operation_id; return next;
          });
          live(deadline); if (!same(read(), row)) bad(); return receipt(row);
        } catch {
          if (entered) {
            halted = true; stagedHere = null;
            // A transaction rollback must not leave a reusable empty slot after recreation (RGI05).
            // Write ONLY a non-dispatchable failure marker carrying this SAME original intent; never retry prepare/send.
            // Existing staged/pending/isolated rows (including unknown ACKs) are never overwritten or re-acknowledged.
            try { await gate(async () => {
              const current = read();
              if (current.phase === 'empty' && planned) {
                const isolated = { ...planned, phase: 'isolated', reason: 'prepare_unconfirmed' };
                transition(current, isolated); await storage.sync(); if (!same(read(), isolated)) bad();
              }
            }); } catch {} // If even the failure marker cannot be stored, stay halted; this is NOT a physical-storage recovery facility.
          }
          bad();
        }
      },
      async dispatch() {
        let entered = false, timer, controller;
        try {
          if (arguments.length !== 0) bad(); const deadline = performance.now() + timeoutMs;
          const pending = await gate(async () => {
            live(deadline); const before = read(); if (before.phase !== 'staged' || stagedHere !== before.operation_id) bad();
            stagedHere = null; entered = true; // Consume the only volatile lease BEFORE any fallible pending work.
            const next = { ...before, phase: 'pending', revision: 2, reason: 'dispatch_unconfirmed' };
            transition(before, next); await storage.sync(); live(deadline); if (!same(read(), next)) bad(); return next;
          });
          controller = new AbortController();
          const aborted = new Promise((_, reject) => controller.signal.addEventListener('abort', () => reject(new Error('REGISTRY_STOP_INTENT_UNAVAILABLE')), { once: true }));
          timer = setTimeout(() => controller.abort(), Math.max(1, deadline - performance.now()));
          const work = Promise.resolve().then(() => {
            live(deadline, controller.signal); if (!same(read(), pending)) bad();
            return send(Object.freeze({ ...original(pending), signal: controller.signal })); // ONE call outside the input gate; NEVER an automatic retry.
          });
          await Promise.race([work, aborted]); live(deadline, controller.signal);
          if (!same(read(), pending)) bad(); return receipt(pending);
          // Even a complete callback success is NOT trusted registry/currentness settlement. Keep the ORIGINAL pending unchanged.
        } catch { if (entered) halted = true; bad(); }
        finally { clearTimeout(timer); controller?.abort(); }
      },
    });
  } catch { bad(); }
}

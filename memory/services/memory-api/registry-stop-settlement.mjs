/** LOCAL private observation history only. Never updates intent, dispatches stop, proves currentness or releases credentials. */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
const PROFILE = 'supabase-auth-registry-read.v1-local-candidate', LIMIT = 64;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const I = ['slot', 'schema_version', 'profile', 'object_id', 'target_id', 'phase', 'revision', 'operation_id', 'before_image', 'after_image', 'reason'];
const F = ['singleton', 'issuer', 'subject', 'session_id', 'generation', 'credential_epoch', 'enabled', 'state', 'valid_from', 'valid_until', 'max_token_seconds'];
const H = ['sequence', 'schema_version', 'profile', 'object_id', 'target_id', 'operation_id', 'intent_image', 'phase', 'outcome', 'match_when_observed'];
const OUTCOMES = ['UNRESOLVED', 'EXACT_COMMITTED_CURRENT_MATCH', 'EXACT_COMMITTED_CURRENT_DIFFERS'];
const FLAGS = Object.freeze({ registryStopConfirmed: false, authorizationGranted: false, credentialsPublished: false, hostedAdmission: false,
  currentMatchEstablished: false, independentCurrentnessEstablished: false });
const bad = () => { throw new Error('REGISTRY_STOP_SETTLEMENT_UNAVAILABLE'); };
function data(raw, required, optional = []) {
  if (!raw || typeof raw !== 'object' || ![Object.prototype, null].includes(Object.getPrototypeOf(raw))) bad();
  const keys = Reflect.ownKeys(raw), out = {};
  if (required.some(k => !Object.hasOwn(raw, k)) || keys.some(k => typeof k !== 'string' || !required.includes(k) && !optional.includes(k))) bad();
  for (const k of keys) { const d = Object.getOwnPropertyDescriptor(raw, k); if (!Object.hasOwn(d, 'value')) bad(); Object.defineProperty(out, k, { value: d.value, enumerable: true }); }
  return out;
}
function parse(text, max = 16384) {
  if (typeof text !== 'string' || !text.isWellFormed()) bad(); const bytes = new TextEncoder().encode(text);
  if (bytes.length > max) bad(); const r = decodeRawJson(bytes); if (!r.valid) bad(); return r.value;
}
function beforeImage(raw) {
  const r = data(raw, F), out = {};
  if (r.singleton !== true || typeof r.issuer !== 'string' || !r.issuer.isWellFormed() || r.issuer.length > 256) bad();
  const u = new URL(r.issuer);
  if (u.protocol !== 'https:' || u.username || u.password || u.port || u.search || u.hash || u.origin + '/auth/v1' !== r.issuer) bad();
  if (!['subject', 'session_id', 'generation'].every(k => typeof r[k] === 'string' && UUID.test(r[k]))
    || !Number.isSafeInteger(r.credential_epoch) || r.credential_epoch < 1 || r.credential_epoch > Number.MAX_SAFE_INTEGER - 1
    || typeof r.enabled !== 'boolean' || !['active', 'isolated', 'refresh_pending', 'revoked'].includes(r.state) || !r.enabled && r.state === 'revoked'
    || !Number.isInteger(r.max_token_seconds) || r.max_token_seconds < 60 || r.max_token_seconds > 300) bad();
  for (const k of ['valid_from', 'valid_until']) if (typeof r[k] !== 'string'
    || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00$/.test(r[k]) || !Number.isFinite(Date.parse(r[k]))) bad();
  if (Date.parse(r.valid_until) <= Date.parse(r.valid_from)) bad();
  for (const k of F) out[k] = r[k]; return Object.freeze(out);
}
function intent(raw, targetId, objectId) {
  const r = data(raw, I), out = {};
  if (r.slot !== 1 || r.schema_version !== 1 || r.profile !== PROFILE || r.object_id !== objectId || r.target_id !== targetId
    || r.phase !== 'pending' || r.revision !== 2 || r.reason !== 'dispatch_unconfirmed' || typeof r.operation_id !== 'string' || !UUID.test(r.operation_id)) bad();
  const before = beforeImage(parse(r.before_image, 8192)), after = { ...before, enabled: false, state: 'revoked', credential_epoch: before.credential_epoch + 1 };
  if (JSON.stringify(before) !== r.before_image || JSON.stringify(after) !== r.after_image) bad();
  for (const k of I) out[k] = r[k]; return Object.freeze(out);
}
function observation(raw, expected) {
  const envelope = data(raw, ['profile', 'objectId', 'targetId', 'operationId', 'beforeImage', 'afterImage', 'observationSequence', 'observation']);
  for (const k of ['profile', 'objectId', 'targetId', 'operationId', 'observationSequence']) if (envelope[k] !== expected[k]) bad();
  for (const k of ['beforeImage', 'afterImage']) {
    const actual = data(envelope[k], F); if (!F.every(field => actual[field] === expected[k][field])) bad();
  }
  const r = data(envelope.observation, ['outcome', 'localExactCommitObserved', 'localCurrentRowMatches', 'registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission']);
  if (!OUTCOMES.includes(r.outcome) || r.localExactCommitObserved !== (r.outcome !== 'UNRESOLVED')
    || r.localCurrentRowMatches !== (r.outcome === 'EXACT_COMMITTED_CURRENT_MATCH')
    || ['registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission'].some(k => r[k] !== false)) bad();
  return Object.freeze({ outcome: r.outcome, match: r.outcome === 'UNRESOLVED' ? null : Number(r.localCurrentRowMatches) });
}
const same = (a, b) => H.every(k => a[k] === b[k]);
const sameHistory = (a, b) => a.length === b.length && a.every((r, n) => same(r, b[n]));
const exact = r => r.phase === 'recorded' && r.outcome !== 'UNRESOLVED';

/** observeOriginal is an EXPLICIT TRUSTED read-only seam, NOT a caller-supplied boolean, production identity or source proof. */
export async function createLocalRegistryStopSettlement(ctx, rawConfiguration, objectId, observeOriginal) {
  try {
    if (rawConfiguration === undefined || rawConfiguration === null) return null;
    const c = data(rawConfiguration, ['enabled'], ['targetId', 'timeoutMs']); if (c.enabled !== true) return null;
    if (typeof c.targetId !== 'string' || !UUID.test(c.targetId) || typeof objectId !== 'string' || !/^[0-9a-f]{64}$/.test(objectId) || typeof observeOriginal !== 'function') bad();
    const targetId = c.targetId, timeoutMs = c.timeoutMs ?? 3000;
    if (!Number.isInteger(timeoutMs) || timeoutMs < 50 || timeoutMs > 3000) bad();
    const storage = ctx.storage, sql = storage.sql; let busy = false, halted = false;
    const readIntent = () => {
      const rows = sql.exec('SELECT * FROM registry_stop_intent_v1').toArray(); if (rows.length !== 1) bad(); return intent(rows[0], targetId, objectId);
    };
    function read() {
      const rows = sql.exec('SELECT * FROM registry_stop_observation_v1 ORDER BY sequence LIMIT 65').toArray(); if (rows.length > LIMIT) bad();
      let bound;
      const out = rows.map((raw, n) => {
        const r = data(raw, H);
        if (r.sequence !== n + 1 || r.schema_version !== 1 || r.profile !== PROFILE || r.object_id !== objectId || r.target_id !== targetId) bad();
        const i = intent(parse(r.intent_image), targetId, objectId); if (JSON.stringify(i) !== r.intent_image || r.operation_id !== i.operation_id) bad();
        bound ??= r.intent_image; if (r.intent_image !== bound) bad();
        if (r.phase === 'observing') { if (n !== rows.length - 1 || r.outcome !== null || r.match_when_observed !== null) bad(); }
        else if (r.phase !== 'recorded' || !OUTCOMES.includes(r.outcome)
          || r.match_when_observed !== (r.outcome === 'UNRESOLVED' ? null : Number(r.outcome === 'EXACT_COMMITTED_CURRENT_MATCH'))) bad();
        return Object.freeze(r);
      });
      if (bound && JSON.stringify(readIntent()) !== bound) bad(); return out;
    }
    async function gate(work) {
      const out = await ctx.blockConcurrencyWhile(async () => { try { return { value: await work() }; } catch { return null; } });
      if (out === null) bad(); return out.value;
    }
    function summary(history, acknowledged = false) {
      const last = history.at(-1);
      return Object.freeze({ disposition: !last ? 'NO_OBSERVATIONS' : last.phase === 'observing' ? 'OBSERVATION_PENDING' : 'STORED_HISTORY',
        observationCount: history.length, everHistoricalCommitObserved: history.some(exact), observationWriteAcknowledged: acknowledged,
        history: Object.freeze(history.map(r => Object.freeze({ observationSequence: r.sequence, phase: r.phase, observationOutcome: r.outcome,
          historicalCommitObserved: exact(r), currentRowMatchedWhenObserved: r.match_when_observed === null ? null : r.match_when_observed === 1 }))), ...FLAGS });
    }
    await gate(async () => {
      storage.transactionSync(() => {
        const found = sql.exec("SELECT name FROM sqlite_master WHERE type='table' AND name='registry_stop_observation_v1'").toArray();
        if (found.length === 0) sql.exec(`CREATE TABLE registry_stop_observation_v1 (
          sequence INTEGER PRIMARY KEY CHECK(sequence BETWEEN 1 AND 64), schema_version INTEGER NOT NULL CHECK(schema_version=1),
          profile TEXT NOT NULL, object_id TEXT NOT NULL, target_id TEXT NOT NULL, operation_id TEXT NOT NULL, intent_image TEXT NOT NULL,
          phase TEXT NOT NULL CHECK(phase IN ('observing','recorded')), outcome TEXT, match_when_observed INTEGER
        ) STRICT;`).toArray();
        read(); // Never seed an intent or change any existing observation/history.
      });
      await storage.sync(); read();
    });
    return Object.freeze({
      async status() { try { if (arguments.length !== 0) bad(); return await gate(() => summary(read())); } catch { bad(); } },
      async observe() {
        if (arguments.length !== 0) bad(); if (halted || busy) bad(); busy = true;
        let abandoned = false, timer, controller = new AbortController();
        const deadline = performance.now() + timeoutMs;
        const live = () => { if (abandoned || halted || controller.signal.aborted || performance.now() >= deadline) bad(); };
        try {
          // Gate/sync work stays awaited by THIS event, with NO timer racing/aborting a held input gate (RGS14).
          // Its deadline is checked after sync; no promise of forcibly settling an uncooperative trusted storage seam.
          const { prior, pending } = await gate(async () => {
            live(); const i = readIntent(), encoded = JSON.stringify(i), prior = read();
            if (prior.length === LIMIT || prior.at(-1)?.phase === 'observing') bad();
            const pending = { sequence: prior.length + 1, schema_version: 1, profile: PROFILE, object_id: objectId, target_id: targetId,
              operation_id: i.operation_id, intent_image: encoded, phase: 'observing', outcome: null, match_when_observed: null };
            storage.transactionSync(() => {
              live(); if (!sameHistory(read(), prior) || JSON.stringify(readIntent()) !== encoded) bad();
              const added = sql.exec(`INSERT INTO registry_stop_observation_v1 VALUES(?,1,?,?,?,?,?,'observing',NULL,NULL) RETURNING sequence`,
                pending.sequence, PROFILE, objectId, targetId, i.operation_id, encoded).toArray();
              if (added.length !== 1 || added[0].sequence !== pending.sequence || !sameHistory(read(), [...prior, pending])) bad(); live();
            });
            await storage.sync(); live(); if (!sameHistory(read(), [...prior, pending])) bad(); return { prior, pending };
          });
          live(); const i = intent(parse(pending.intent_image), targetId, objectId);
          const expected = Object.freeze({ profile: PROFILE, objectId, targetId, observationSequence: pending.sequence,
            operationId: i.operation_id, beforeImage: beforeImage(parse(i.before_image)), afterImage: Object.freeze(parse(i.after_image)), signal: controller.signal });
          const aborted = new Promise((_, reject) => controller.signal.addEventListener('abort', () => reject(new Error('REGISTRY_STOP_SETTLEMENT_UNAVAILABLE')), { once: true }));
          timer = setTimeout(() => controller.abort(), Math.max(1, deadline - performance.now()));
          const work = Promise.resolve().then(() => { live(); return observeOriginal(expected); });
          const observed = observation(await Promise.race([work, aborted]), expected); clearTimeout(timer); timer = undefined; live();
          // Only the ONE external observation is raced, OUTSIDE the gate; retire its timer before entering another gate.
          if (prior.some(exact) && observed.outcome === 'UNRESOLVED') bad(); // Missing evidence can never erase a previously recorded exact historical fact.
          const recorded = { ...pending, phase: 'recorded', outcome: observed.outcome, match_when_observed: observed.match };
          const history = await gate(async () => {
            live(); storage.transactionSync(() => {
              live(); if (!sameHistory(read(), [...prior, pending])) bad();
              const changed = sql.exec(`UPDATE registry_stop_observation_v1 SET phase='recorded',outcome=?,match_when_observed=?
                WHERE sequence=? AND phase='observing' RETURNING sequence`, observed.outcome, observed.match, pending.sequence).toArray();
              if (changed.length !== 1 || changed[0].sequence !== pending.sequence || !sameHistory(read(), [...prior, recorded])) bad(); live();
            });
            await storage.sync(); live(); const actual = read(); if (!sameHistory(actual, [...prior, recorded])) bad(); return actual;
          });
          live(); return summary(history, true); // ACK for THIS observation write only, never original intent, registry stop or present-day currentness.
        } catch { halted = true; bad(); }
        finally { abandoned = true; clearTimeout(timer); controller.abort(); busy = false; }
      },
    });
  } catch { bad(); }
}

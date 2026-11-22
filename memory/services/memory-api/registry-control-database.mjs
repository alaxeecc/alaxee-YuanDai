/** Default-off LOCAL PG protocol candidate. Explicit trusted connectors ONLY; no env/URL discovery, retry, authorization or hosted Hyperdrive proof. */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';
import { createLocalRegistryStopObserver } from './registry-stop-observer.mjs';
const PROFILE = 'supabase-auth-registry-read.v1-local-candidate';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const IMAGE = ['singleton', 'issuer', 'subject', 'session_id', 'generation', 'credential_epoch', 'enabled', 'state', 'valid_from', 'valid_until', 'max_token_seconds'];
const FLAGS = ['registryStopConfirmed', 'authorizationGranted', 'credentialsPublished', 'hostedAdmission'];
const bad = () => { throw new Error('REGISTRY_CONTROL_DATABASE_UNAVAILABLE'); };
const need = b => { if (!b) bad(); };
function data(raw, required, optional = []) {
  need(raw && typeof raw === 'object' && [Object.prototype, null].includes(Object.getPrototypeOf(raw)));
  const keys = Reflect.ownKeys(raw), out = {};
  need(required.every(k => Object.hasOwn(raw, k)) && keys.every(k => typeof k === 'string' && [...required, ...optional].includes(k)));
  for (const k of keys) { const d = Object.getOwnPropertyDescriptor(raw, k); need(Object.hasOwn(d, 'value'));
    Object.defineProperty(out, k, { value: d.value, enumerable: true }); }
  return Object.freeze(out);
}
function image(raw) {
  const r = data(raw, IMAGE); need(r.singleton === true && typeof r.issuer === 'string' && r.issuer.length <= 256 && r.issuer.isWellFormed());
  const u = new URL(r.issuer); need(u.origin + '/auth/v1' === r.issuer && u.protocol === 'https:'
    && !u.username && !u.password && !u.port && !u.search && !u.hash);
  need(['subject', 'session_id', 'generation'].every(k => typeof r[k] === 'string' && UUID.test(r[k]))
    && Number.isSafeInteger(r.credential_epoch) && r.credential_epoch >= 1 && typeof r.enabled === 'boolean'
    && ['active', 'revoked', 'isolated', 'refresh_pending'].includes(r.state)
    && Number.isInteger(r.max_token_seconds) && r.max_token_seconds >= 60 && r.max_token_seconds <= 300);
  for (const k of ['valid_from', 'valid_until']) need(typeof r[k] === 'string'
    && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00$/.test(r[k]) && Number.isFinite(Date.parse(r[k])));
  need(Date.parse(r.valid_from) < Date.parse(r.valid_until)); return r;
}
const equal = (a, b) => IMAGE.every(k => a[k] === b[k]);
function original(raw, c, observation) {
  const keys = observation ? ['profile', 'objectId', 'targetId', 'observationSequence', 'operationId', 'beforeImage', 'afterImage', 'signal']
    : ['targetId', 'operationId', 'beforeImage', 'afterImage', ...FLAGS, 'signal'];
  const r = data(raw, keys), beforeImage = image(r.beforeImage), afterImage = image(r.afterImage);
  need(r.targetId === c.targetId && typeof r.operationId === 'string' && UUID.test(r.operationId)
    && beforeImage.credential_epoch < Number.MAX_SAFE_INTEGER && (beforeImage.enabled || beforeImage.state !== 'revoked')
    && equal(afterImage, { ...beforeImage, enabled: false, state: 'revoked', credential_epoch: beforeImage.credential_epoch + 1 })
    && r.signal instanceof AbortSignal && !r.signal.aborted);
  if (observation) need(r.profile === PROFILE && r.objectId === c.objectId && Number.isInteger(r.observationSequence)
    && r.observationSequence >= 1 && r.observationSequence <= 64);
  else need(FLAGS.every(k => r[k] === false));
  return Object.freeze({ ...r, beforeImage, afterImage });
}
function applied(response, c, expected) {
  need(response?.command === 'SELECT' && response.rowCount === 1 && Array.isArray(response.rows) && response.rows.length === 1);
  const row = data(response.rows[0], ['body']); need(typeof row.body === 'string' && row.body.isWellFormed() && Buffer.byteLength(row.body) <= 16384);
  const decoded = decodeRawJson(Buffer.from(row.body)); need(decoded.valid);
  const r = data(decoded.value, ['disposition', 'operation_id', 'target_id', 'before_image', 'after_image', 'authorization_granted']);
  need(r.disposition === 'STOP_APPLIED_IN_CALLER_TX' && r.operation_id === expected.operationId && r.target_id === c.targetId
    && r.authorization_granted === false && equal(image(r.before_image), expected.beforeImage) && equal(image(r.after_image), expected.afterImage));
}

export function createLocalRegistryControlDatabase(rawConfiguration, rawConnectors) {
  try {
    if (rawConfiguration === null || rawConfiguration === undefined) return null;
    const raw = data(rawConfiguration, ['enabled'], ['profile', 'objectId', 'targetId', 'timeoutMs']); if (raw.enabled !== true) return null;
    need(arguments.length === 2 && raw.profile === PROFILE && typeof raw.objectId === 'string' && /^[0-9a-f]{64}$/.test(raw.objectId)
      && typeof raw.targetId === 'string' && UUID.test(raw.targetId));
    const timeoutMs = raw.timeoutMs ?? 2000; need(Number.isInteger(timeoutMs) && timeoutMs >= 50 && timeoutMs <= 3000);
    const c = Object.freeze({ profile: PROFILE, objectId: raw.objectId, targetId: raw.targetId, timeoutMs });
    const p = data(rawConnectors, ['profile', 'objectId', 'targetId', 'connectStop', 'connectObserve']);
    need(['profile', 'objectId', 'targetId'].every(k => p[k] === c[k]) && typeof p.connectStop === 'function' && typeof p.connectObserve === 'function');
    const connectStop = p.connectStop, connectObserve = p.connectObserve;
    const observer = createLocalRegistryStopObserver({ enabled: true, targetId: c.targetId, timeoutMs }, connectObserve);
    let stopUsed = false;
    return Object.freeze({
      async send(rawExpected) {
        let client, closing, timer, onAbort, expected, abandoned = false;
        const close = () => client ? closing ??= Promise.resolve().then(() => client.end()) : Promise.resolve();
        try {
          need(arguments.length === 1 && !stopUsed); stopUsed = true; // Consume BEFORE validation/connect; no reconnect/retry permission, including failure.
          expected = original(rawExpected, c, false); const expires = performance.now() + timeoutMs;
          const live = () => need(!abandoned && !expected.signal.aborted && performance.now() < expires);
          const work = (async () => {
            try {
              live(); client = await connectStop(); live(); need(client && typeof client.query === 'function' && typeof client.end === 'function');
              const query = async (sql, values) => { live(); const r = await client.query(sql, values); live(); return r; };
              need((await query('BEGIN ISOLATION LEVEL READ COMMITTED')).command === 'BEGIN');
              await query("SET LOCAL lock_timeout='500ms'"); await query("SET LOCAL statement_timeout='1000ms'");
              applied(await query('SELECT pi1_rgc_private_v1.stop_gateway($1::uuid,$2::uuid,$3::jsonb)::text AS body',
                [c.targetId, expected.operationId, JSON.stringify(expected.beforeImage)]), c, expected);
              // Function return is NOT COMMIT. An unknown COMMIT is never retried or resolved by a replacement write.
              need((await query('COMMIT')).command === 'COMMIT'); await close(); live();
              return Object.freeze({ disposition: 'LOCAL_TRANSPORT_COMPLETED', registryStopConfirmed: false,
                authorizationGranted: false, credentialsPublished: false, hostedAdmission: false });
            } finally { if (abandoned) void close().catch(() => {}); }
          })();
          const stopped = new Promise((_, reject) => {
            onAbort = () => reject(new Error('REGISTRY_CONTROL_DATABASE_UNAVAILABLE'));
            timer = setTimeout(onAbort, timeoutMs); expected.signal.addEventListener('abort', onAbort, { once: true });
            if (expected.signal.aborted) onAbort();
          });
          return await Promise.race([work, stopped]);
        } catch { bad(); }
        finally {
          abandoned = true; clearTimeout(timer); expected?.signal.removeEventListener('abort', onAbort);
          let cleanup; try { await Promise.race([close(), new Promise(resolve => { cleanup = setTimeout(resolve, 250); })]); }
          catch {} finally { clearTimeout(cleanup); }
          // end()/timeout is best-effort retirement, NOT proof of rollback/cancellation or a fixed completion bound.
        }
      },
      async observe(rawExpected) {
        try {
          need(arguments.length === 1); const expected = original(rawExpected, c, true);
          const observation = await observer.observe({ operationId: expected.operationId, beforeImage: expected.beforeImage, afterImage: expected.afterImage });
          need(!expected.signal.aborted && ['UNRESOLVED', 'EXACT_COMMITTED_CURRENT_MATCH', 'EXACT_COMMITTED_CURRENT_DIFFERS'].includes(observation.outcome));
          const { signal, ...bound } = expected; return Object.freeze({ ...bound, observation });
        } catch { bad(); }
      },
    });
  } catch { bad(); }
}

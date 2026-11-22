/** Unrouted LOCAL read-only primitive, not a management API, currentness authority, retryer or release gate. */
import { decodeRawJson } from '../../contracts/memory-api/raw-json/decode.mjs';

const PROFILE = 'supabase-auth-registry-read.v1-local-candidate';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const FIELDS = Object.freeze(['singleton', 'issuer', 'subject', 'session_id', 'generation', 'credential_epoch',
  'enabled', 'state', 'valid_from', 'valid_until', 'max_token_seconds']);
const UNAVAILABLE = () => { throw new Error('REGISTRY_STOP_OBSERVER_UNAVAILABLE'); };
function data(value, keys, optional = []) {
  if (!value || typeof value !== 'object' || ![Object.prototype, null].includes(Object.getPrototypeOf(value))) UNAVAILABLE();
  const own = Reflect.ownKeys(value);
  if (own.some(key => typeof key !== 'string' || !keys.includes(key) && !optional.includes(key))
    || keys.some(key => !Object.hasOwn(value, key))) UNAVAILABLE();
  const out = {};
  for (const key of own) {
    const descriptor = Object.getOwnPropertyDescriptor(value, key);
    if (!Object.hasOwn(descriptor, 'value')) UNAVAILABLE();
    Object.defineProperty(out, key, { value: descriptor.value, enumerable: true });
  }
  return out;
}
const equal = (a, b) => FIELDS.every(key => a[key] === b[key]);
function image(raw, maxEpoch = Number.MAX_SAFE_INTEGER) {
  const out = data(raw, FIELDS);
  if (out.singleton !== true || typeof out.issuer !== 'string' || out.issuer.length < 1 || out.issuer.length > 256
    || !out.issuer.isWellFormed() || /[\u0000-\u001f\u007f]/.test(out.issuer)
    || !['subject', 'session_id', 'generation'].every(key => typeof out[key] === 'string' && UUID.test(out[key]))
    || !Number.isSafeInteger(out.credential_epoch) || out.credential_epoch < 1 || out.credential_epoch > maxEpoch
    || typeof out.enabled !== 'boolean' || !['active', 'isolated', 'revoked', 'refresh_pending'].includes(out.state)
    || !Number.isInteger(out.max_token_seconds) || out.max_token_seconds < 60 || out.max_token_seconds > 300) UNAVAILABLE();
  for (const key of ['valid_from', 'valid_until']) {
    if (typeof out[key] !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?\+00:00$/.test(out[key])
      || !Number.isFinite(Date.parse(out[key]))) UNAVAILABLE();
  }
  // This deliberately narrow LOCAL profile accepts PG UTC text; it does not round/rewrite the exact persisted image.
  if (Date.parse(out.valid_until) <= Date.parse(out.valid_from)) UNAVAILABLE();
  return Object.freeze(out);
}
function capture(raw) {
  const input = data(raw, ['operationId', 'beforeImage', 'afterImage']);
  if (typeof input.operationId !== 'string' || !UUID.test(input.operationId)) UNAVAILABLE();
  const beforeImage = image(input.beforeImage, Number.MAX_SAFE_INTEGER - 1), afterImage = image(input.afterImage);
  if (!equal(afterImage, { ...beforeImage, enabled: false, state: 'revoked', credential_epoch: beforeImage.credential_epoch + 1 })
    || !beforeImage.enabled && beforeImage.state === 'revoked') UNAVAILABLE();
  return Object.freeze({ operationId: input.operationId, beforeImage, afterImage });
}
function result(outcome, exact = false, matches = false) {
  return Object.freeze({ outcome, localExactCommitObserved: exact, localCurrentRowMatches: matches,
    registryStopConfirmed: false, authorizationGranted: false, credentialsPublished: false, hostedAdmission: false });
}
function parseResponse(response, targetId, expected) {
  if (response?.command !== 'SELECT' || response.rowCount !== 1 || !Array.isArray(response.rows) || response.rows.length !== 1) UNAVAILABLE();
  const { body } = data(response.rows[0], ['body']);
  if (typeof body !== 'string' || !body.isWellFormed() || Buffer.byteLength(body) > 16384) UNAVAILABLE();
  const decoded = decodeRawJson(Buffer.from(body));
  if (!decoded.valid) UNAVAILABLE();
  const row = data(decoded.value, ['profile', 'target_id', 'operation_id', 'status', 'before_image', 'after_image', 'current_image', 'operation_xid']);
  if (row.profile !== PROFILE || row.target_id !== targetId || row.operation_id !== expected.operationId) UNAVAILABLE();
  const current = row.current_image === null ? null : image(row.current_image);
  if (row.status === 'UNRESOLVED') {
    if (row.before_image !== null || row.after_image !== null || row.operation_xid !== null) UNAVAILABLE();
    return result('UNRESOLVED'); // Even an identical revoked row or known xid absence cannot establish this operation's COMMIT.
  }
  if (!['EXACT_COMMITTED_CURRENT_MATCH', 'EXACT_COMMITTED_CURRENT_DIFFERS'].includes(row.status)
    || typeof row.operation_xid !== 'string' || !/^[1-9][0-9]{0,19}$/.test(row.operation_xid)
    || BigInt(row.operation_xid) > 18446744073709551615n
    || !equal(image(row.before_image), expected.beforeImage) || !equal(image(row.after_image), expected.afterImage)) UNAVAILABLE();
  const matches = current !== null && equal(current, expected.afterImage);
  if ((row.status === 'EXACT_COMMITTED_CURRENT_MATCH') !== matches) UNAVAILABLE();
  return result(row.status, true, matches);
}

/** connect is an EXPLICIT TRUSTED local transport seam. It supplies no authentication/currentness proof. */
export function createLocalRegistryStopObserver(rawConfiguration, connect) {
  if (rawConfiguration === undefined || rawConfiguration === null) return null;
  let configuration;
  try {
    configuration = data(rawConfiguration, ['enabled'], ['targetId', 'timeoutMs']);
    if (configuration.enabled !== true) return null; // No connector invocation or target discovery while disabled.
    if (typeof configuration.targetId !== 'string' || !UUID.test(configuration.targetId) || typeof connect !== 'function') UNAVAILABLE();
    const timeout = configuration.timeoutMs ?? 3000;
    if (!Number.isInteger(timeout) || timeout < 50 || timeout > 3000) UNAVAILABLE();
    configuration = Object.freeze({ targetId: configuration.targetId, timeoutMs: timeout });
  } catch { UNAVAILABLE(); }
  let busy = false, halted = false;
  return Object.freeze({
    async observe(rawExpectation) {
      if (halted) return result('UNAVAILABLE');
      if (busy) return result('BUSY');
      let expected;
      try { expected = capture(rawExpectation); } catch { return result('INVALID_EXPECTATION'); }
      busy = true;
      let client, closing, timer, abandoned = false;
      const expires = performance.now() + configuration.timeoutMs;
      const live = () => { if (abandoned || performance.now() >= expires) UNAVAILABLE(); };
      const close = () => {
        if (!client) return Promise.resolve();
        return closing ??= Promise.resolve().then(() => client.end());
      };
      const work = (async () => {
        try {
          client = await connect(); live();
          if (!client || typeof client.query !== 'function' || typeof client.end !== 'function') UNAVAILABLE();
          const query = async (text, parameters) => { live(); const value = await client.query(text, parameters); live(); return value; };
          if ((await query('BEGIN ISOLATION LEVEL READ COMMITTED READ ONLY')).command !== 'BEGIN') UNAVAILABLE();
          await query("SET LOCAL lock_timeout='500ms'");
          await query("SET LOCAL statement_timeout='1000ms'");
          const response = await query('SELECT pi1_rgc_private_v1.observe_stop($1::uuid,$2::uuid,$3::jsonb,$4::jsonb)::text AS body',
            [configuration.targetId, expected.operationId, JSON.stringify(expected.beforeImage), JSON.stringify(expected.afterImage)]);
          const observation = parseResponse(response, configuration.targetId, expected);
          // SELECT return is NOT observation settlement. ROLLBACK command or lost COMMIT ACK never becomes success.
          if ((await query('COMMIT')).command !== 'COMMIT') UNAVAILABLE();
          await close(); live();
          return observation;
        } finally {
          if (abandoned) void close().catch(() => {}); // A late connection/result may only be retired, never queried/published.
        }
      })();
      try {
        return await Promise.race([work, new Promise((_, reject) => {
          timer = setTimeout(() => reject(new Error('REGISTRY_STOP_OBSERVER_UNAVAILABLE')), configuration.timeoutMs);
        })]);
      } catch {
        halted = true; // No automatic reobservation, write retry, clearing intent or reopening this instance.
        return result('UNAVAILABLE');
      } finally {
        abandoned = true; clearTimeout(timer);
        // Only read-only sessions are owned here; closing does not settle/rollback the UNKNOWN original writer.
        // A hung trusted connector is outside the OS boundary. Late cleanup is best effort, this instance stays closed.
        let cleanupTimer;
        try { await Promise.race([close(), new Promise(resolve => { cleanupTimer = setTimeout(resolve, 250); })]); }
        catch { halted = true; }
        finally { clearTimeout(cleanupTimer); busy = false; }
      }
    },
  });
}

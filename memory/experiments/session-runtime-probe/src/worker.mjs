import { CASES, importKeys, verifyControl, encryptionChecks, fixtureHandle, requireThat } from './crypto.mjs';
import { readConfig, connectDatabase } from './database.mjs';
import { seedFixture, rotateFixture, observeFixture, readSyntheticCookie } from './protocol.mjs';

const PATH = '/__pi1_synthetic_probe/v1';
const DISABLED = 'Intelligence entry is not enabled.';
const HEADERS = Object.freeze({ 'Cache-Control': 'no-store', 'Content-Type': 'application/json; charset=utf-8',
  'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer',
  'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'" });
const DENIAL = Object.freeze({ currentness_proven: false, authorization_granted: false, service_allowed: false });
function disabled() { return new Response(DISABLED, { status: 503, headers: { ...HEADERS, 'Content-Type': 'text/plain; charset=utf-8' } }); }
function reply(value, status = 200, cookie = null) {
  const headers = { ...HEADERS };
  if (cookie) headers['Set-Cookie'] = cookie;
  return new Response(JSON.stringify({ ...value, ...DENIAL }), { status, headers });
}
async function readStep(request) {
  if (request.headers.get('Content-Type') !== 'application/json' || request.headers.has('Content-Encoding')) return null;
  const reader = request.body?.getReader();
  if (!reader) return null;
  let text = '', size = 0, ended = false, timer;
  const deadline = new Promise(resolve => { timer = setTimeout(() => resolve(null), 1000); });
  try {
    for (;;) {
      const chunk = await Promise.race([reader.read(), deadline]);
      if (chunk === null) return null;
      const { value, done } = chunk;
      if (done) { ended = true; break; }
      size += value.byteLength;
      if (size > 32) return null;
      text += new TextDecoder('utf-8', { fatal: true }).decode(value);
    }
  } finally {
    clearTimeout(timer);
    if (!ended) void reader.cancel().catch(() => {});
    reader.releaseLock();
  }
  // One canonical, tiny command. No supplied fixture IDs, handles, SQL, URL or fault switch.
  const match = /^\{"step":([1-9]|1[0-9]|20)\}$/.exec(text);
  return match ? Number(match[1]) : null;
}
async function check(db, keys, run, name, expected) {
  const row = await observeFixture(db, keys, run, name);
  for (const [key, value] of Object.entries(expected)) requireThat(row[key] === value, 'PROBE_STATE_CHECK');
  requireThat(row.old_rejected, 'PROBE_OLD_HANDLE_REACTIVATED');
  return row;
}
async function runStep(step, db, keys, config, request) {
  const run = config.runTag;
  switch (step) {
    case 1: return { checks: { ...await db.diagnostics(), ...db.tls }, transaction_pool_proven: false };
    case 2:
      for (const name of CASES) await seedFixture(db, keys, run, name);
      return { synthetic_fixtures: CASES.length, plaintext_persisted: false };
    case 3: return rotateFixture(db, keys, run, 'happy');
    case 4: {
      requireThat(readSyntheticCookie(request.headers.get('Cookie')) === await fixtureHandle(keys, run, 'happy', 1), 'PROBE_COOKIE_CHECK');
      return { checks: await check(db, keys, run, 'happy', { phase: 'active', version: 1, exchange_markers: 1, successor_usable: true }) };
    }
    case 5: case 6: return rotateFixture(db, keys, run, 'race');
    case 7: return { checks: await check(db, keys, run, 'race', { phase: 'active', version: 1, exchange_markers: 1 }) };
    case 8: return rotateFixture(db, keys, run, 'exchange_loss', 'exchange_loss');
    case 9:
      requireThat((await rotateFixture(db, keys, run, 'exchange_loss')).status === 'closed');
      return { checks: await check(db, keys, run, 'exchange_loss', { phase: 'in_flight', version: 0, exchange_markers: 1, successor_usable: false }) };
    case 10: return rotateFixture(db, keys, run, 'save_commit_loss', 'save_commit_loss');
    case 11: return rotateFixture(db, keys, run, 'save_rollback_loss', 'save_rollback_loss');
    case 12: return { checks: [
      await check(db, keys, run, 'save_commit_loss', { phase: 'sealed', version: 1, exchange_markers: 1, successor_usable: false }),
      await check(db, keys, run, 'save_rollback_loss', { phase: 'in_flight', version: 0, exchange_markers: 1, successor_usable: false }),
    ] };
    case 13: return rotateFixture(db, keys, run, 'publish_commit_loss', 'publish_commit_loss');
    case 14:
      requireThat((await rotateFixture(db, keys, run, 'publish_commit_loss')).status === 'closed');
      return { checks: await check(db, keys, run, 'publish_commit_loss', { phase: 'active', version: 1, exchange_markers: 1 }) };
    case 15: return rotateFixture(db, keys, run, 'response_loss', 'response_loss');
    case 16:
      requireThat((await rotateFixture(db, keys, run, 'response_loss')).status === 'closed');
      return { checks: await check(db, keys, run, 'response_loss', { phase: 'active', version: 1, exchange_markers: 1 }) };
    case 17: return rotateFixture(db, keys, run, 'reserve_commit_loss', 'reserve_commit_loss');
    case 18: return { checks: {
      reserve: await check(db, keys, run, 'reserve_commit_loss', { phase: 'in_flight', version: 0, exchange_markers: 0, successor_usable: false }),
      encryption: await encryptionChecks(keys, run),
    } };
    case 20: return { ...await db.call('finish', [run]), checks: await db.diagnostics() };
    default: throw new Error('PROBE_STEP');
  }
}

export default {
  async fetch(request, env) {
    // Public entry NEVER becomes an application. No config parsing, key use or socket here.
    const url = new URL(request.url);
    if (env.PROBE_ENABLED !== 'true' || request.method !== 'POST' || url.pathname !== PATH || url.search) return disabled();
    let config, keys, step;
    try {
      config = readConfig(env);
      if (url.origin !== config.origin || !/^[A-Za-z0-9_-]{43}$/.test(request.headers.get('X-PI1-Probe-MAC') ?? '')) return disabled();
      step = await readStep(request);
      if (!step) return disabled();
      keys = await importKeys(config);
      if (!await verifyControl(keys, config.runTag, step, request.headers.get('X-PI1-Probe-MAC'))) return disabled();
    } catch { return disabled(); }
    let db, claimed = false, claimAttempted = false, claimKnown = false, value,
      outcome = 'failed', fatal = false, cleanupOK = true, failureDetails;
    // Exactly ONE connection attempt in THIS handler, including the TLS-negative slot.
    if (step === 19) {
      try {
        db = await connectDatabase(config, { wrongHostname: true });
        await db.close();
        return reply({ step, fatal: true, code: 'TLS_NEGATIVE_ACCEPTED' }, 503);
      } catch (error) {
        return error.identityRejected && error.identityChecks === 1 && error.connectionClosed
          ? reply({ step, injected: true, tls_hostname_rejected: true, sql_sent: false, connections_created: 1, connection_closed: true })
          : reply({ step, fatal: true, code: 'TLS_NEGATIVE_UNPROVEN' }, 503);
      }
    }
    try {
      db = await connectDatabase(config);
      claimAttempted = true;
      const claim = await db.call('claim', [config.runTag, step]); claimKnown = true;
      if (!claim.ok) { value = { status: 'closed', code: 'SLOT_OR_BUDGET_CLOSED' }; outcome = 'closed'; }
      else {
        claimed = true;
        value = await runStep(step, db, keys, config, request);
        outcome = value.injected ? 'injected' : value.status === 'closed' ? 'closed' : 'ok';
        // Injection must produce the intended unknown, not quietly pass on an unexpected branch.
        const expected = ({ 8: 'exchange', 10: 'save', 11: 'save', 13: 'publish', 15: 'response', 17: 'reserve' })[step];
        if (expected) requireThat(value.status === 'unknown' && value.point === expected && value.injected, 'PROBE_INJECTION_NOT_REACHED');
      }
    } catch (error) {
      fatal = true;
      failureDetails = error.safeDiagnostics ?? { code: /^PROBE_[A-Z0-9_]+$/.test(error.message) ? error.message : 'REDACTED' };
    }
    finally {
      // A broken/unknown natural connection is NEVER replaced merely to finish a log entry.
      if (claimed && db?.isUsable()) {
        try { requireThat((await db.call('complete', [config.runTag, step, outcome])).ok); }
        catch { cleanupOK = false; }
      } else if (claimed || (claimAttempted && !claimKnown)) cleanupOK = false;
      if (db) { try { await db.close(); } catch { cleanupOK = false; } }
    }
    if (fatal || !cleanupOK) return reply({ step, fatal: true, code: 'STOP_AND_DISABLE', unresolved_call: !cleanupOK, failure: failureDetails }, 503);
    const { cookie = null, ...safe } = value;
    // Deliberately suppress the success/cookie after a known publish commit for slot 15.
    // Its classified 503 is an APP injection, NOT a natural network-loss measurement.
    return reply({ step, ...safe, connections_created: 1, connection_closed: true }, step === 15 ? 503 : 200, cookie);
  },
};

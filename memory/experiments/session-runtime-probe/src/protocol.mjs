import { fixtureHandle, lookupHash, material, open, seal, requireThat } from './crypto.mjs';

export class OutcomeUnknown extends Error {
  constructor(point, injected = false) {
    super('PROBE_OUTCOME_UNKNOWN'); this.point = point; this.injected = injected;
  }
}
export const COOKIE_NAME = '__Host-PI1SyntheticProbe';
export function syntheticCookie(handle) {
  requireThat(/^[A-Za-z0-9_-]{43}$/.test(handle), 'PROBE_HANDLE');
  return `${COOKIE_NAME}=${handle}; Path=/; Secure; HttpOnly; SameSite=Strict`;
}
export function readSyntheticCookie(header) {
  if (typeof header !== 'string' || header.length > 1024) return null;
  const parts = header.split(';').map(x => x.trim()).filter(x => x.startsWith(COOKIE_NAME + '='));
  if (parts.length !== 1) return null;
  const value = parts[0].slice(COOKIE_NAME.length + 1);
  return /^[A-Za-z0-9_-]{43}$/.test(value) ? value : null;
}
export async function seedFixture(db, keys, run, name) {
  const handle = await fixtureHandle(keys, run, name, 0);
  const hash = await lookupHash(keys, handle);
  const cipher = await seal(keys, run, name, 0, material(name, 0));
  requireThat((await db.call('seed', [run, name, hash, cipher])).ok, 'PROBE_SEED');
}

/**
 * Real persistent PG protocol. Each db.call is its own ACKNOWLEDGED transaction.
 * No read-by-case fallback, timer reclaim, retry, old-handle restore or in-memory lock.
 * The only exchange here is a local transform of recognisably unusable synthetic data.
 */
export async function rotateFixture(db, keys, run, name, fault = 'none') {
  const handle = await fixtureHandle(keys, run, name, 0);
  const oldHash = await lookupHash(keys, handle);
  const operation = crypto.randomUUID();
  try {
    // A known COMMIT must remove the old lookup BEFORE we even decrypt its material.
    const reserved = await db.call('reserve', [run, name, oldHash, 0, operation],
      fault === 'reserve_commit_loss' ? 'commit_ack_loss' : 'none');
    if (!reserved.ok) return { status: 'closed', cookie: null, exchange_attempted: false };
    const oldCipher = Uint8Array.from(atob(reserved.ciphertext), c => c.charCodeAt(0));
    const previous = await open(keys, run, name, 0, oldCipher);
    requireThat(previous.kind === 'pi1-synthetic-only');
    // Durable attempt marker. Losing its ACK does NOT permit a retry or an exchange.
    requireThat((await db.call('note_exchange', [run, name, operation])).ok, 'PROBE_EXCHANGE_MARKER');
    const successor = material(name, 1); // ONE synthetic exchange; no network/provider API.
    if (fault === 'exchange_loss') throw new OutcomeUnknown('exchange', true);
    const successorHash = await lookupHash(keys, await fixtureHandle(keys, run, name, 1));
    const successorCipher = await seal(keys, run, name, 1, successor);
    requireThat((await db.call('save', [run, name, operation, successorHash, successorCipher],
      fault === 'save_commit_loss' ? 'commit_ack_loss' :
        fault === 'save_rollback_loss' ? 'rollback_ack_loss' : 'none')).ok, 'PROBE_SAVE');
    // Sealed rows reject ALL handles. Publication is a SEPARATE acknowledged commit.
    requireThat((await db.call('publish', [run, name, operation],
      fault === 'publish_commit_loss' ? 'commit_ack_loss' : 'none')).ok, 'PROBE_PUBLISH');
    if (fault === 'response_loss') throw new OutcomeUnknown('response', true);
    const nextHandle = await fixtureHandle(keys, run, name, 1);
    return { status: 'published', cookie: syntheticCookie(nextHandle), exchange_attempted: true };
  } catch (error) {
    if (error instanceof OutcomeUnknown) {
      return { status: 'unknown', cookie: null, point: error.point, injected: error.injected };
    }
    // Natural SQL/crypto errors never restore old state and never publish a candidate.
    throw error;
  }
}
export async function observeFixture(db, keys, run, name) {
  const old = await lookupHash(keys, await fixtureHandle(keys, run, name, 0));
  const next = await lookupHash(keys, await fixtureHandle(keys, run, name, 1));
  const a = await db.call('observe', [run, name, old]);
  const b = await db.call('observe', [run, name, next]);
  return { case: name, phase: a.phase, version: a.version, exchange_markers: a.exchange_markers,
    old_rejected: a.usable === false, successor_usable: b.usable, in_flight: a.in_flight };
}

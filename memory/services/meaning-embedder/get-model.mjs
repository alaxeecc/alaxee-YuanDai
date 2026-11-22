/**
 * Puts the pinned model files into ./model, verified byte-for-byte against model-manifest.json.
 *   node get-model.mjs              download the pinned npm tarball (sha512-checked), extract ONLY the listed files as data
 *   node get-model.mjs --from DIR   copy from a local directory you already have (e.g. an official download)
 * Never runs code from the source, never installs it, never contacts anything but the pinned URL. A file that does not hash
 * exactly as pinned is refused (nothing is written). One-time setup on the user's own device; no account, no fee.
 */
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { gunzipSync } from 'node:zlib';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const manifest = JSON.parse(fs.readFileSync(path.join(here, 'model-manifest.json'), 'utf8'));
const target = path.join(here, 'model');
const sha256 = b => createHash('sha256').update(b).digest('hex');

/** Minimal ustar reader: regular files only, returns the requested entries. */
export function tarEntries(tar, wanted) {
  const out = new Map(); let ended = false;
  for (let off = 0; off + 512 <= tar.length;) {
    const h = tar.subarray(off, off + 512);
    if (h.every(b => b === 0)) { ended = true; break; }
    const field = (a, b) => h.subarray(a, b).toString('latin1').replace(/\0.*$/s, '');
    const size = parseInt(field(124, 136).trim() || '0', 8);
    if (!Number.isSafeInteger(size) || size < 0) throw new Error('TAR_INVALID');
    const prefix = field(257, 263).startsWith('ustar') ? field(345, 500) : '';
    const name = prefix ? prefix + '/' + field(0, 100) : field(0, 100);
    const type = field(156, 157) || '0';
    const start = off + 512;
    if (start + size > tar.length) throw new Error('TAR_TRUNCATED');
    if ((type === '0') && wanted.has(name)) {
      if (out.has(name)) throw new Error('TAR_DUPLICATE_ENTRY');
      out.set(name, Buffer.from(tar.subarray(start, start + size)));
    }
    off = start + Math.ceil(size / 512) * 512;
  }
  if (!ended) throw new Error('TAR_TRUNCATED'); // No end-of-archive block: never trust a partial archive.
  return out;
}

function verified(files) {
  for (const [rel, spec] of Object.entries(manifest.files)) {
    const b = files.get(rel);
    if (!b || b.length !== spec.bytes || sha256(b) !== spec.sha256) throw new Error('MODEL_FILE_MISMATCH ' + rel);
  }
  return files;
}

async function fromNpm() {
  const s = manifest.source;
  if (s.kind !== 'npm-tarball' || !s.url.startsWith('https://registry.npmjs.org/')) throw new Error('SOURCE_NOT_ALLOWED');
  const res = await fetch(s.url, { redirect: 'error' });
  if (!res.ok) throw new Error('DOWNLOAD_FAILED ' + res.status);
  const tgz = Buffer.from(await res.arrayBuffer());
  if ('sha512-' + createHash('sha512').update(tgz).digest('base64') !== s.integrity) throw new Error('TARBALL_INTEGRITY_MISMATCH');
  const byPath = tarEntries(gunzipSync(tgz), new Set(Object.values(s.paths)));
  return new Map(Object.entries(s.paths).map(([rel, p]) => [rel, byPath.get(p)]));
}

function fromDir(dir) {
  return new Map(Object.keys(manifest.files).map(rel => {
    const p = path.join(dir, rel);
    const st = fs.lstatSync(p, { throwIfNoEntry: false });
    return [rel, st?.isFile() ? fs.readFileSync(p) : undefined];
  }));
}

export async function getModel(argv = process.argv.slice(2)) {
  if (!(argv.length === 0 || (argv.length === 2 && argv[0] === '--from'))) throw new Error('USAGE: node get-model.mjs [--from DIR]');
  const files = verified(argv.length ? fromDir(path.resolve(argv[1])) : await fromNpm());
  const staging = fs.mkdtempSync(path.join(here, '.model-staging-'));
  try {
    for (const [rel, b] of files) {
      fs.mkdirSync(path.dirname(path.join(staging, rel)), { recursive: true });
      fs.writeFileSync(path.join(staging, rel), b, { mode: 0o644, flag: 'wx' });
    }
    fs.writeFileSync(path.join(staging, 'MODEL_ID'), manifest.model_id + '\n', { mode: 0o644, flag: 'wx' });
    fs.rmSync(target, { recursive: true, force: true });
    fs.renameSync(staging, target);
  } catch (e) { fs.rmSync(staging, { recursive: true, force: true }); throw e; }
  return manifest.model_id;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  getModel().then(id => console.log(JSON.stringify({ status: 'MODEL_READY', model_id: id, dir: 'model/' })),
    e => { console.error(JSON.stringify({ status: 'MODEL_NOT_READY', error: String(e.message).slice(0, 200) })); process.exitCode = 1; });
}

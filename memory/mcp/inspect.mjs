/**
 * Trusted, read-only memory readiness inspection. NOT a tenth tool or an API
 * accepting request-selected roots. No writes, repairs, lock acquisition, network,
 * personal content, IDs, filenames, paths, hashes or exception messages in output.
 */
import { lstatSync, readFileSync, readdirSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { isAbsolute, join, resolve } from 'node:path';
import { createTools, readJsonl, scanJsonlFiles, trimString, _isPlainObject } from './server.mjs';

export const _inspectionIO = { lstatSync, readFileSync, readdirSync }; // Trusted test seam only.
const knownErrors = new Set(['FILE_READ_ERROR', 'FILE_DECODE_ERROR', 'NUMERIC_CONTRACT', 'RECORD_SCHEMA', 'MEMORY_CONFLICT']);
const formatIssues = new Set(['LEGACY_ARRAY_FORMAT', 'LEGACY_RECOVERY_USED', 'UNRECOVERED_CONTENT', 'NON_FACT_RECORDS', 'HARDLINK_TARGETS']);
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const failure = code => Object.assign(new Error(code), { code });
function directory(path) {
  const info = _inspectionIO.lstatSync(path);
  if (info.isSymbolicLink() || !info.isDirectory()) throw failure('FILE_READ_ERROR');
}
function checkedFile(root, relative) {
  directory(root);
  const parts = relative.split('/');
  for (let n = 1; n < parts.length; n++) directory(join(root, ...parts.slice(0, n)));
  const path = join(root, ...parts), info = _inspectionIO.lstatSync(path);
  if (info.isSymbolicLink() || !info.isFile()) throw failure('FILE_READ_ERROR');
  return { path, info };
}
function scratch(root) {
  let lock = false, temporary = 0;
  function visit(dir) {
    for (const entry of _inspectionIO.readdirSync(dir, { withFileTypes: true })) {
      if (dir === root && entry.name === '.pi-write.lock') { lock = true; continue; }
      if (entry.name.startsWith('.pi-write-') && entry.name.endsWith('.tmp')) { temporary++; continue; }
      if (entry.isDirectory() && !entry.isSymbolicLink()) visit(join(dir, entry.name));
    }
  }
  visit(root);
  return { lock, temporary };
}

export function inspectMemory(options) {
  if (!_isPlainObject(options) || Object.keys(options).some(key => !['dataDir', 'maxFiles', 'maxBytes'].includes(key))
      || typeof options.dataDir !== 'string' || !isAbsolute(options.dataDir)) throw failure('INVALID_PARAMS');
  const { maxFiles = 1000, maxBytes = 16 * 1024 * 1024 } = options;
  if (![maxFiles, maxBytes].every(value => Number.isSafeInteger(value) && value > 0)) throw failure('INVALID_PARAMS');
  const dataDir = resolve(options.dataDir), root = join(dataDir, 'memory');
  const issues = new Map();
  const report = {
    schema_version: 1, scope: 'memory-files-only', read_only: true, write_certified: false,
    consistency: 'best_effort', checked_at: new Date().toISOString(), status: 'incomplete', counts_complete: false,
    counts: { files: null, readable_files: 0, physical_records: null, fact_ids: null,
      current_facts: null, history_events: null, version_rows: null, cross_file_fact_ids: null,
      non_fact_records: null, temporary_files: null },
    checks: { readability: 'not_run', current_view: 'not_run', writer_lock: 'unknown', layout: 'unknown' },
    issues: [], limitations: ['NO_CONTENT_VERIFICATION', 'NO_WRITE_CERTIFICATION', 'NO_ATOMIC_SNAPSHOT', 'NO_AUTOMATIC_REPAIR'],
  };
  const add = (code, severity = 'warning', count = 1) => {
    const previous = issues.get(code);
    if (previous) previous.count += count;
    else issues.set(code, { code, severity, count });
  };
  const errorCode = error => {
    const code = error?.code;
    return knownErrors.has(code) || ['INSPECTION_CHANGED', 'INSPECTION_LIMIT'].includes(code) ? code
      : typeof code === 'string' && code.startsWith('E') ? 'FILE_READ_ERROR' : 'INSPECTION_FAILED';
  };
  let partial = false, blocked = false, lockObserved = false;
  const observeScratch = () => {
    const observed = scratch(root);
    lockObserved ||= observed.lock;
    report.counts.temporary_files = Math.max(report.counts.temporary_files ?? 0, observed.temporary);
  };
  try {
    directory(dataDir); directory(root);
    observeScratch();
    const files = scanJsonlFiles(root, root);
    report.counts.files = files.length;
    if (files.length > maxFiles) throw failure('INSPECTION_LIMIT');
    const byId = new Map(), fingerprints = new Map();
    let recordsCount = 0, factRows = 0, otherRows = 0, bytesRead = 0;
    for (const relative of files) {
      try {
        const { path, info } = checkedFile(root, relative);
        if (bytesRead + info.size > maxBytes) throw failure('INSPECTION_LIMIT');
        const before = _inspectionIO.readFileSync(path);
        bytesRead += before.length;
        if (bytesRead > maxBytes) throw failure('INSPECTION_LIMIT');
        // The actual production reader, not a separately implemented parser.
        const records = readJsonl(path);
        const after = _inspectionIO.readFileSync(path);
        if (!before.equals(after)) throw failure('INSPECTION_CHANGED');
        fingerprints.set(relative, digest(after));
        report.counts.readable_files++;
        recordsCount += records.length;
        if (info.nlink !== 1) add('HARDLINK_TARGETS');
        const content = trimString(after.toString('utf8'));
        if (content) {
          try { if (Array.isArray(JSON.parse(content))) add('LEGACY_ARRAY_FORMAT'); }
          catch {
            try { for (const line of content.split('\n').map(trimString).filter(Boolean)) JSON.parse(line); }
            catch { add('LEGACY_RECOVERY_USED'); }
          }
          if (!records.length && !/^\[\s*\]$/.test(content)) add('UNRECOVERED_CONTENT', 'error');
        }
        for (const record of records) {
          if (_isPlainObject(record) && typeof record.fact_id === 'string' && trimString(record.fact_id)) {
            if (!byId.has(record.fact_id)) byId.set(record.fact_id, new Set());
            byId.get(record.fact_id).add(relative); factRows++;
          } else otherRows++;
        }
      } catch (error) {
        partial = true; add(errorCode(error), 'error');
        if (error?.code === 'INSPECTION_LIMIT') break;
      }
    }
    if (!partial) {
      report.counts_complete = true;
      Object.assign(report.counts, { physical_records: recordsCount, fact_ids: byId.size,
        version_rows: factRows - byId.size, cross_file_fact_ids: [...byId.values()].filter(paths => paths.size > 1).length,
        non_fact_records: otherRows });
      if (otherRows) add('NON_FACT_RECORDS', 'warning', otherRows);
      if (report.counts.cross_file_fact_ids) add('MULTI_FILE_COPIES', 'warning', report.counts.cross_file_fact_ids);
      report.checks.readability = 'pass';
      try {
        // This nonblank search traverses *all* current facts and validates all
        // histories/conflicts in production. Every valid fact has this JSON key.
        const results = createTools({ dataDir }).memory_search({ query: 'fact_id' }).results;
        const facts = results.filter(record => _isPlainObject(record) && typeof record.fact_id === 'string' && trimString(record.fact_id));
        if (facts.length !== byId.size) throw failure('INSPECTION_CHANGED');
        report.counts.current_facts = facts.length;
        report.counts.history_events = facts.reduce((sum, fact) => sum + fact.history.length, 0);
        report.checks.current_view = 'pass';
      } catch (error) {
        const code = errorCode(error); add(code, 'error');
        if (['MEMORY_CONFLICT', 'RECORD_SCHEMA'].includes(code)) { blocked = true; report.checks.current_view = 'fail'; }
        else partial = true;
      }
      // Detect ordinary concurrent changes instead of presenting partial totals
      // as an authoritative snapshot. This is NOT a filesystem transaction.
      if (JSON.stringify(scanJsonlFiles(root, root)) !== JSON.stringify(files)) throw failure('INSPECTION_CHANGED');
      for (const [relative, expected] of fingerprints) {
        const { path, info } = checkedFile(root, relative);
        if (info.size > maxBytes || digest(_inspectionIO.readFileSync(path)) !== expected) throw failure('INSPECTION_CHANGED');
      }
    } else report.checks.readability = 'fail';
    observeScratch();
  } catch (error) { partial = true; add(errorCode(error), 'error'); }
  if (lockObserved) add('WRITE_LOCK_OBSERVED');
  if (report.counts.temporary_files) add('WRITER_TEMP_OBSERVED', 'warning', report.counts.temporary_files);
  report.checks.writer_lock = report.counts.temporary_files === null ? 'unknown' : lockObserved ? 'attention' : 'pass';
  report.checks.layout = partial ? 'unknown' : [...issues.keys()].some(code => formatIssues.has(code) || code === 'MULTI_FILE_COPIES') ? 'attention' : 'pass';
  if (partial) {
    report.counts_complete = false;
    for (const key of ['physical_records', 'fact_ids', 'current_facts', 'history_events', 'version_rows', 'cross_file_fact_ids', 'non_fact_records']) report.counts[key] = null;
    if (report.checks.current_view === 'pass') report.checks.current_view = 'not_run';
  }
  report.issues = [...issues.values()].sort((a, b) => a.code.localeCompare(b.code, 'en'));
  report.status = partial ? 'incomplete' : blocked || report.issues.some(issue => issue.severity === 'error') ? 'blocked' : report.issues.length ? 'attention' : 'clear';
  return report;
}

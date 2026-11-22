/** Dedicated offline runner. Copies ONLY these public modules and the installed locked JOSE runtime. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash, randomUUID } from 'node:crypto';
import { spawnSync } from 'node:child_process';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const directory = 'contracts/identity/supabase-es256';
const unit = 'pi1-supabase-es256-local-assertion';
const reportRelative = 'docs/verification/pi1-supabase-es256-validation.json';
const sourceNames = ['verifier.mjs', 'verifier.test.mjs', 'network-guard.mjs', 'verify.mjs'];
const metadataNames = ['contracts/identity/package.json', 'contracts/identity/package-lock.json'];
const expectedIds = Array.from({ length: 36 }, (_, index) => `S${String(index + 1).padStart(2, '0')}`);
const sha256 = data => createHash('sha256').update(data).digest('hex');
const files = [];
const directories = [];
let scratch;
let phase = 'preflight';
let safeDiagnostic = {};
let report;

function regular(file) {
  const stat = fs.lstatSync(file);
  assert(stat.isFile() && !stat.isSymbolicLink(), 'REGULAR_FILE_REQUIRED');
  return stat;
}
function read(relative) {
  const file = path.join(root, relative);
  regular(file);
  return fs.readFileSync(file);
}
function fingerprint(relative) {
  const data = read(relative);
  return { path: relative, bytes: data.length, sha256: sha256(data) };
}
function addDirectory(absolute) {
  assert(absolute === scratch || absolute.startsWith(scratch + path.sep));
  fs.mkdirSync(absolute, { mode: 0o700 });
  const stat = fs.lstatSync(absolute);
  directories.push({ path: absolute, dev: stat.dev, ino: stat.ino });
}
function save(relative, data) {
  const absolute = path.join(scratch, relative);
  assert(absolute.startsWith(scratch + path.sep));
  const parents = [];
  for (let parent = path.dirname(absolute); parent !== scratch; parent = path.dirname(parent)) parents.push(parent);
  for (const parent of parents.reverse()) {
    if (!directories.some(item => item.path === parent)) addDirectory(parent);
  }
  const bytes = Buffer.isBuffer(data) ? data : Buffer.from(data);
  fs.writeFileSync(absolute, bytes, { flag: 'wx', mode: 0o600 });
  const stat = regular(absolute);
  files.push({ path: absolute, bytes: bytes.length, sha256: sha256(bytes), dev: stat.dev, ino: stat.ino });
  return absolute;
}
function cleanup() {
  if (!scratch) return;
  // No recursive deletion: validate our entire owned inventory before unlinking anything.
  for (const file of files) {
    const stat = regular(file.path);
    assert.equal(stat.dev, file.dev); assert.equal(stat.ino, file.ino);
    assert.equal(stat.size, file.bytes); assert.equal(sha256(fs.readFileSync(file.path)), file.sha256);
  }
  for (const item of directories) {
    const stat = fs.lstatSync(item.path);
    assert(stat.isDirectory() && !stat.isSymbolicLink());
    assert.equal(stat.dev, item.dev); assert.equal(stat.ino, item.ino);
  }
  for (const file of [...files].reverse()) fs.unlinkSync(file.path);
  for (const item of [...directories].reverse()) fs.rmdirSync(item.path);
  scratch = undefined;
}
function installedSources() {
  const result = [];
  function walk(relative) {
    const absolute = path.join(root, relative);
    const stat = fs.lstatSync(absolute);
    assert(stat.isDirectory() && !stat.isSymbolicLink());
    for (const name of fs.readdirSync(absolute).sort()) {
      assert(/^[A-Za-z0-9_.-]+$/.test(name));
      const next = `${relative}/${name}`;
      const child = fs.lstatSync(path.join(root, next));
      assert(!child.isSymbolicLink());
      if (child.isDirectory()) walk(next);
      else {
        assert(child.isFile() && name.endsWith('.js'));
        result.push(fingerprint(next));
      }
    }
  }
  regular(path.join(root, 'contracts/identity/node_modules/jose/package.json'));
  result.push(fingerprint('contracts/identity/node_modules/jose/package.json'));
  walk('contracts/identity/node_modules/jose/dist/webapi');
  assert(result.length > 1 && result.length <= 256);
  assert(result.reduce((total, file) => total + file.bytes, 0) <= 2 * 1024 * 1024);
  return result;
}
function variant(name, verifier) {
  const location = path.join(scratch, name);
  addDirectory(location);
  for (const source of ['verifier.mjs', 'verifier.test.mjs', 'network-guard.mjs']) {
    save(`${name}/${source}`, source === 'verifier.mjs' ? verifier : read(`${directory}/${source}`));
  }
  return location;
}
function child(location, pattern) {
  const args = [
    '--import', path.join(location, 'network-guard.mjs'),
    '--test', '--test-concurrency=1', '--test-reporter=tap',
    ...(pattern ? [`--test-name-pattern=^${pattern} `] : []),
    path.join(location, 'verifier.test.mjs'),
  ];
  const result = spawnSync(process.execPath, args, {
    cwd: location,
    // No inherited HOME, PG*, proxy, cloud credentials, NODE_OPTIONS, or npm configuration.
    env: { HOME: scratch, TMPDIR: scratch, LANG: 'C.UTF-8', TZ: 'UTC', NODE_OPTIONS: '', NODE_DISABLE_COMPILE_CACHE: '1' },
    encoding: 'utf8', timeout: 45000, maxBuffer: 1024 * 1024,
  });
  const output = result.stdout ?? '';
  const cases = [...output.matchAll(/^(ok|not ok)\s+\d+\s+-\s+(S\d{2})\b([^\n]*)/gm)].map(match => ({
    id: match[2], passed: match[1] === 'ok', skipped: /# SKIP|# TODO/.test(match[3]),
  }));
  const count = name => {
    const match = output.match(new RegExp(`^# ${name} (\\d+)$`, 'm'));
    return match ? Number(match[1]) : null;
  };
  const counts = Object.fromEntries(['tests', 'pass', 'fail', 'cancelled', 'skipped', 'todo'].map(name => [name, count(name)]));
  // Raw TAP/diagnostics may contain in-memory fixtures if an assertion fails: never print or persist them.
  safeDiagnostic = {
    phase, child_exit_code: result.status, child_signal: result.signal,
    failed_method_ids: cases.filter(item => !item.passed && !item.skipped).map(item => item.id),
    counts,
  };
  return { status: result.status, signal: result.signal, spawnError: Boolean(result.error), cases, counts };
}
function replaceOnce(source, from, to) {
  assert.equal(source.split(from).length, 2, 'MUTATION_ANCHOR_MUST_BE_UNIQUE');
  return source.replace(from, to);
}

try {
  assert(Number(process.versions.node.split('.')[0]) >= 22);
  const args = process.argv.slice(2);
  assert(args.length === 0 || (args.length === 2 && args[0] === '--report' && args[1] === reportRelative), 'INVALID_ARGUMENTS');
  const sources = sourceNames.map(name => fingerprint(`${directory}/${name}`));
  const metadata = metadataNames.map(fingerprint);
  const pkg = JSON.parse(read(metadataNames[0]));
  const lock = JSON.parse(read(metadataNames[1]));
  const installed = JSON.parse(read('contracts/identity/node_modules/jose/package.json'));
  assert.equal(pkg.devDependencies.jose, '6.2.17');
  assert.equal(lock.packages['node_modules/jose'].version, '6.2.17');
  assert.equal(installed.name, 'jose'); assert.equal(installed.version, '6.2.17');
  assert(!installed.dependencies || Object.keys(installed.dependencies).length === 0);
  const verifierSource = read(`${directory}/verifier.mjs`).toString('utf8');
  assert.deepEqual([...verifierSource.matchAll(/from '([^']+)'/g)].map(match => match[1]),
    ['jose/key/import', 'jose/jwt/verify', 'jose/decode/protected_header']);
  const dependency = installedSources();

  scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'pi-es256-test-'));
  fs.chmodSync(scratch, 0o700);
  const rootStat = fs.lstatSync(scratch);
  directories.push({ path: scratch, dev: rootStat.dev, ino: rootStat.ino });
  save('owner.json', JSON.stringify({ unit, nonce: randomUUID() }) + '\n');
  for (const file of dependency) {
    const prefix = 'contracts/identity/node_modules/';
    save(`node_modules/${file.path.slice(prefix.length)}`, read(file.path));
  }

  phase = 'baseline_suite';
  const baseline = child(variant('baseline', verifierSource));
  assert.equal(baseline.spawnError, false); assert.equal(baseline.signal, null); assert.equal(baseline.status, 0);
  assert.deepEqual(baseline.cases.map(item => item.id), expectedIds);
  assert(baseline.cases.every(item => item.passed && !item.skipped));
  assert.deepEqual(baseline.counts, { tests: 36, pass: 36, fail: 0, cancelled: 0, skipped: 0, todo: 0 });

  const signatureStart = '        const verified = await jwtVerify(token, keys.get(header.kid), {';
  const signatureEnd = '          maxTokenAge: lifetime,\n        });';
  const signatureBlock = verifierSource.slice(verifierSource.indexOf(signatureStart),
    verifierSource.indexOf(signatureEnd) + signatureEnd.length);
  assert(signatureBlock.startsWith(signatureStart) && signatureBlock.endsWith(signatureEnd));
  const mutations = [
    {
      id: 'C01', target: 'S04', change: 'skip_signature_verification_in_temporary_copy',
      source: replaceOnce(verifierSource, signatureBlock,
        "        const verified = { payload: JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8')) };"),
    },
    {
      id: 'C02', target: 'S10', change: 'remove_both_issuer_checks_in_temporary_copy',
      source: replaceOnce(replaceOnce(verifierSource, '          issuer,\n', ''), 'claims.iss !== issuer || ', ''),
    },
    {
      id: 'C03', target: 'S18', change: 'remove_present_nbf_ordering_check_in_temporary_copy',
      source: replaceOnce(verifierSource,
        "        if (own(claims, 'nbf') && (!numericDate(claims.nbf) || claims.nbf < claims.iat\n          || claims.nbf > startedAt || claims.nbf >= claims.exp)) return REJECTED;",
        '        // Deliberately broken temporary control: omit application nbf ordering.'),
    },
  ];
  const controls = [];
  for (const mutation of mutations) {
    phase = mutation.id;
    const observation = child(variant(mutation.id, mutation.source), mutation.target);
    assert.equal(observation.spawnError, false); assert.equal(observation.signal, null); assert.equal(observation.status, 1);
    assert.deepEqual(observation.cases.filter(item => !item.passed && !item.skipped).map(item => item.id), [mutation.target]);
    assert.equal(observation.counts.fail, 1); assert.equal(observation.counts.cancelled, 0); assert.equal(observation.counts.todo, 0);
    assert(observation.cases.every(item => item.id === mutation.target || item.skipped));
    controls.push({ id: mutation.id, target_method: mutation.target, change: mutation.change, expected_assertion_failure_observed: true });
  }

  phase = 'input_stability';
  assert.deepEqual(sourceNames.map(name => fingerprint(`${directory}/${name}`)), sources);
  assert.deepEqual(metadataNames.map(fingerprint), metadata);
  assert.deepEqual(installedSources(), dependency);
  report = {
    schema_version: 1,
    unit,
    result: 'passed',
    scope: 'local_synthetic_signature_and_claim_profile_only',
    runtime: { node: process.version, platform: process.platform, arch: process.arch },
    methods: { expected: 36, passed: 36, failed: 0, cancelled: 0, skipped: 0, todo: 0, ids: expectedIds },
    controls,
    inputs: [...sources, ...metadata],
    dependency: {
      name: 'jose', version: installed.version, runtime_files_fingerprinted: dependency.length,
      runtime_bytes: dependency.reduce((total, file) => total + file.bytes, 0),
      sorted_path_and_sha256_digest: sha256(dependency.map(file => `${file.path}\0${file.sha256}\n`).join('')),
      before_after_equal: true, installed_source_is_not_an_independent_supply_chain_audit: true,
    },
    isolation: {
      copied_inputs: 'three_local_modules_and_installed_public_jose_runtime_only',
      inherited_environment: false,
      network_tripwires: 'fetch_WebSocket_net_tls_http_https_dgram_common_entrypoints',
      baseline_network_tripwire_attempts: 0,
      os_network_sandbox: false,
      raw_test_output_persisted: false,
      private_keys_exportable: false,
      token_or_key_material_in_report: false,
      owned_scratch_removed: false,
    },
    boundaries: {
      actual_provider_login_tested: false,
      actual_provider_jwt_compatibility_proven: false,
      remote_jwks_or_key_rotation_tested: false,
      current_session_or_account_status_proven: false,
      owner_actor_or_grant_mapping_implemented: false,
      credential_storage_pkce_or_refresh_implemented: false,
      database_or_cloud_experiments_run: false,
      http_browser_or_edge_runtime_tested: false,
      currentness_proven: false,
      authorization_granted: false,
      service_allowed: false,
      phase_pi1_accepted: false,
    },
  };
  phase = 'cleanup';
  cleanup();
  report.isolation.owned_scratch_removed = true;

  phase = 'report';
  if (args.length === 2) {
    const destination = path.join(root, reportRelative);
    assert.equal(fs.realpathSync(path.dirname(destination)), path.dirname(destination));
    if (fs.existsSync(destination)) {
      regular(destination);
      const existing = JSON.parse(fs.readFileSync(destination, 'utf8'));
      assert.equal(existing.unit, unit); assert.equal(existing.schema_version, 1);
    }
    fs.writeFileSync(destination, JSON.stringify(report, null, 2) + '\n', { mode: 0o644 });
  }
  console.log(JSON.stringify({ unit, result: report.result, methods: report.methods,
    negative_controls: controls.length, owned_scratch_removed: true,
    authorization_granted: false, service_allowed: false }, null, 2));
} catch {
  console.error(JSON.stringify({ ...safeDiagnostic, result: 'failed', phase }));
  process.exitCode = 1;
} finally {
  if (scratch) {
    try { cleanup(); }
    catch { console.error('OWNED_SCRATCH_CLEANUP_FAILED'); process.exitCode = 1; }
  }
}

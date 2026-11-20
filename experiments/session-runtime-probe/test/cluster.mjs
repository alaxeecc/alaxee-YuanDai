/** This run's fresh loopback/TLS PG only. No supplied path, DB URL or old harness. */
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import net from 'node:net';
import crypto from 'node:crypto';
import { createRequire } from 'node:module';
import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { setTimeout as delay } from 'node:timers/promises';
import pg from 'pg';
import { requireThat as check } from '../src/crypto.mjs';
const packageRoot = path.resolve(path.dirname(createRequire(import.meta.url).resolve('@embedded-postgres/linux-x64')), '..');
const native = path.join(packageRoot, 'native');
function prepareNewPublicBinary() {
  check(process.platform === 'linux' && process.arch === 'x64', 'TEST_LINUX_X64_REQUIRED');
  check(JSON.parse(fs.readFileSync(path.join(packageRoot, 'package.json'))).version === '17.11.0-beta.19', 'TEST_BINARY_VERSION');
  const expected = [
    ['libecpg.so.6.17','libecpg.so'],['libecpg.so.6.17','libecpg.so.6'],
    ['libecpg_compat.so.3.17','libecpg_compat.so'],['libecpg_compat.so.3.17','libecpg_compat.so.3'],
    ['libicudata.so.60.2','libicudata.so'],['libicudata.so.60.2','libicudata.so.60'],
    ['libicui18n.so.60.2','libicui18n.so'],['libicui18n.so.60.2','libicui18n.so.60'],
    ['libicuuc.so.60.2','libicuuc.so'],['libicuuc.so.60.2','libicuuc.so.60'],
    ['libpgtypes.so.3.17','libpgtypes.so'],['libpgtypes.so.3.17','libpgtypes.so.3'],
    ['libpq.so.5.17','libpq.so'],['libpq.so.5.17','libpq.so.5'],
  ].map(([source,target]) => ({ source: 'native/lib/' + source, target: 'native/lib/' + target }));
  check(JSON.stringify(JSON.parse(fs.readFileSync(path.join(native, 'pg-symlinks.json')))) === JSON.stringify(expected), 'TEST_SYMLINK_MANIFEST');
  for (const { source, target } of expected) {
    const src = path.join(packageRoot, source), dest = path.join(packageRoot, target);
    check(fs.lstatSync(src).isFile(), 'TEST_LIBRARY_FILE');
    const relative = path.relative(path.dirname(dest), src);
    if (fs.existsSync(dest)) check(fs.lstatSync(dest).isSymbolicLink() && fs.readlinkSync(dest) === relative, 'TEST_SYMLINK');
    else fs.symlinkSync(relative, dest);
  }
  for (const name of ['initdb','postgres']) {
    check(fs.lstatSync(path.join(native, 'bin', name)).isFile(), 'TEST_EXECUTABLE_FILE');
    fs.accessSync(path.join(native, 'bin', name), fs.constants.X_OK);
  }
}
export async function freshCluster(options = {}) {
  check(options && Object.keys(options).every(k => k === 'dnsOnlyCertificate') &&
    (options.dnsOnlyCertificate === undefined || typeof options.dnsOnlyCertificate === 'boolean'), 'TEST_FIXTURE_OPTIONS');
  const host = options.dnsOnlyCertificate ? 'localhost' : '127.0.0.1';
  check(process.getuid() !== 0, 'TEST_NONROOT_REQUIRED');
  check(!Object.keys(process.env).some(k => k.startsWith('PG') || k === 'NODE_PG_FORCE_NATIVE'), 'TEST_SANITIZED_ENV_REQUIRED');
  fs.accessSync('/usr/bin/openssl', fs.constants.X_OK);
  prepareNewPublicBinary();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'pi1-synth-runtime-'));
  fs.chmodSync(dir, 0o700);
  const identity = fs.lstatSync(dir), marker = crypto.randomBytes(24).toString('hex');
  fs.writeFileSync(path.join(dir, '.owned'), marker, { mode: 0o600, flag: 'wx' });
  const data = path.join(dir, 'pg'), socket = path.join(dir, 'socket');
  fs.mkdirSync(socket, { mode: 0o700 });
  const passwords = Object.fromEntries(['admin','maintenance','runtime'].map(n => [n, crypto.randomBytes(32).toString('base64url')]));
  const env = { PATH: '/usr/bin:/bin', HOME: dir, LANG: 'C', LC_ALL: 'C', TZ: 'UTC', LD_LIBRARY_PATH: path.join(native, 'lib') };
  let server, stopped = false;
  const clients = new Set();
  function owned() {
    const s = fs.lstatSync(dir);
    check(s.isDirectory() && s.ino === identity.ino && s.dev === identity.dev &&
      fs.readFileSync(path.join(dir, '.owned'), 'utf8') === marker, 'TEST_OWNERSHIP_CHANGED');
  }
  function command(file, args, code) {
    const result = spawnSync(file, args, { env, encoding: 'utf8', timeout: 30000, maxBuffer: 512 * 1024 });
    check(result.status === 0, code); return result.stdout;
  }
  async function stop() {
    if (stopped) return;
    const errors = [];
    for (const client of [...clients]) { try { await client.end(); } catch { errors.push('TEST_CLIENT_CLOSE'); } }
    if (server?.pid && server.exitCode === null && server.signalCode === null) {
      const exited = once(server, 'exit'); server.kill('SIGTERM');
      if (!await Promise.race([exited.then(() => true), delay(8000, false, { ref: false })])) {
        server.kill('SIGKILL'); await exited; errors.push('TEST_SERVER_FORCED_STOP');
      }
    }
    owned(); fs.rmSync(dir, { recursive: true }); stopped = true;
    check(errors.length === 0, errors[0]);
  }
  try {
    check(Buffer.byteLength(socket) + 20 < 104, 'TEST_UNIX_SOCKET_PATH_TOO_LONG');
    const version = command(path.join(native, 'bin/postgres'), ['--version'], 'TEST_ENGINE_VERSION');
    check(/^postgres \(PostgreSQL\) 17\.11\s*$/.test(version), 'TEST_ENGINE_DRIFT');
    const pwFile = path.join(dir, 'init-password');
    fs.writeFileSync(pwFile, passwords.admin + '\n', { mode: 0o600, flag: 'wx' });
    command(path.join(native, 'bin/initdb'), ['-D', data, '-U', 'probe_fixture_admin', '--pwfile=' + pwFile,
      '--auth-local=scram-sha-256', '--auth-host=scram-sha-256', '--encoding=UTF8', '--locale=C', '--no-instructions'], 'TEST_INITDB');
    fs.unlinkSync(pwFile);
    command('/usr/bin/openssl', ['req','-x509','-newkey','rsa:2048','-nodes','-keyout',dir+'/ca.key','-out',dir+'/ca.crt',
      '-subj','/CN=PI1 Synthetic Local CA','-days','1','-sha256'], 'TEST_TLS_CA');
    command('/usr/bin/openssl', ['req','-new','-newkey','rsa:2048','-nodes','-keyout',dir+'/server.key','-out',dir+'/server.csr',
      '-subj','/CN=localhost'], 'TEST_TLS_CSR');
    fs.writeFileSync(dir+'/server.ext', `subjectAltName=DNS:localhost${options.dnsOnlyCertificate ? '' : ',IP:127.0.0.1'}\nbasicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\n`, { mode: 0o600 });
    command('/usr/bin/openssl', ['x509','-req','-in',dir+'/server.csr','-CA',dir+'/ca.crt','-CAkey',dir+'/ca.key',
      '-set_serial','1','-out',dir+'/server.crt','-days','1','-sha256','-extfile',dir+'/server.ext'], 'TEST_TLS_LEAF');
    command('/usr/bin/openssl', ['req','-x509','-newkey','rsa:2048','-nodes','-keyout',dir+'/untrusted.key','-out',dir+'/untrusted.crt',
      '-subj','/CN=PI1 Untrusted Synthetic Local CA','-days','1','-sha256'], 'TEST_TLS_UNTRUSTED_CA');
    for (const file of ['ca.key','server.key','ca.crt','server.crt','server.csr','untrusted.key','untrusted.crt']) fs.chmodSync(path.join(dir, file), 0o600);
    // Obtain a loopback port; no public preview/listener, no caller-controlled address.
    const chooser = net.createServer(); chooser.listen(0, '127.0.0.1'); await once(chooser, 'listening');
    const port = chooser.address().port; await new Promise(resolve => chooser.close(resolve));
    server = spawn(path.join(native, 'bin/postgres'), ['-D', data, '-k', socket, '-p', String(port),
      '-c','listen_addresses=127.0.0.1','-c','unix_socket_permissions=0700','-c','max_connections=16',
      '-c','shared_buffers=16MB','-c','ssl=on','-c','ssl_cert_file='+dir+'/server.crt','-c','ssl_key_file='+dir+'/server.key',
      '-c','ssl_min_protocol_version=TLSv1.2','-c','log_statement=none','-c','log_min_error_statement=panic',
      '-c','log_error_verbosity=terse','-c','statement_timeout=8000','-c','idle_in_transaction_session_timeout=10000'],
    { env, stdio: ['ignore','pipe','pipe'] });
    await new Promise((resolve, reject) => {
      let tail = '';
      const timer = setTimeout(() => finish(new Error('TEST_PG_START_TIMEOUT')), 15000);
      const onError = () => finish(new Error('TEST_PG_START_FAILED'));
      function finish(error) { clearTimeout(timer); server.off('error', onError); server.off('exit', onError);
        server.stdout.off('data', chunk); server.stderr.off('data', chunk); error ? reject(error) : resolve(); }
      function chunk(buffer) { tail = (tail + buffer.toString('utf8')).slice(-4096);
        if (tail.includes('database system is ready to accept connections')) finish(); }
      server.once('error', onError); server.once('exit', onError); server.stdout.on('data', chunk); server.stderr.on('data', chunk);
    });
    server.stdout.resume(); server.stderr.resume(); // Never persist or print server/query/credential logs.
    const ca = fs.readFileSync(dir+'/ca.crt', 'utf8');
    async function connect(who = 'runtime') {
      owned(); check(['admin','maintenance','runtime'].includes(who), 'TEST_LOGIN_SELECTOR');
      const user = { admin: 'probe_fixture_admin', maintenance: 'probe_fixture_maintenance', runtime: 'pi1_probe_runtime_v1' }[who];
      const client = new pg.Client({ host, port, database: 'probe_fixture', user, password: passwords[who],
        ssl: { ca, rejectUnauthorized: true }, sslnegotiation: 'postgres', replication: 'false', options: '-c search_path=pg_catalog',
        application_name: 'pi1-synthetic-local-test', client_encoding: 'UTF8', connectionTimeoutMillis: 4000, query_timeout: 8000 });
      client.on('error', () => {}); await client.connect(); clients.add(client); client.once('end', () => clients.delete(client));
      return client;
    }
    // Initial bootstrap is ONLY in this fresh synthetic cluster, never target migration.
    const bootstrap = new pg.Client({ host: socket, port, database: 'postgres', user: 'probe_fixture_admin', password: passwords.admin,
      ssl: false, sslnegotiation: 'postgres', replication: 'false', options: '-c search_path=pg_catalog', application_name: 'pi1-fixture-bootstrap',
      client_encoding: 'UTF8', connectionTimeoutMillis: 4000, query_timeout: 8000 });
    bootstrap.on('error', () => {}); await bootstrap.connect(); clients.add(bootstrap); bootstrap.once('end', () => clients.delete(bootstrap));
    await bootstrap.query('CREATE DATABASE probe_fixture');
    await bootstrap.query(`CREATE ROLE probe_fixture_maintenance LOGIN CREATEROLE NOSUPERUSER NOBYPASSRLS NOCREATEDB NOREPLICATION PASSWORD '${passwords.maintenance}'`);
    await bootstrap.query('GRANT CONNECT, CREATE ON DATABASE probe_fixture TO probe_fixture_maintenance');
    await bootstrap.end();
    return { admin: await connect('admin'), maintenance: await connect('maintenance'), connect, stop, passwords,
      untrustedCA: fs.readFileSync(dir+'/untrusted.crt','utf8'),
      configDatabase: { host, port, name: 'probe_fixture', user: 'pi1_probe_runtime_v1', password: passwords.runtime, ca },
      engine: 'PostgreSQL 17.11', noExternalTarget: true };
  } catch (error) {
    try { await stop(); } catch (cleanupError) { cleanupError.cleanupUnconfirmed = true; throw cleanupError; }
    throw error;
  }
}

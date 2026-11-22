/** One LOCAL synthetic HTTP handler in a fresh Node process. Private IPC, never a server. */
import pg from 'pg';
import worker from '../src/worker.mjs';
let connections = 0, providerFetches = 0;
const connect = pg.Client.prototype.connect;
pg.Client.prototype.connect = function (...args) {
  if (this.user === 'pi1_probe_runtime_v1') connections++;
  return connect.apply(this,args);
};
globalThis.fetch = async () => { providerFetches++; throw new Error('TEST_NO_PROVIDER_FETCH_ALLOWED'); };
try {
  if (Object.keys(process.env).some(k => k.startsWith('PG') || k === 'NODE_PG_FORCE_NATIVE')) throw new Error('TEST_CHILD_ENV');
  let text = '';
  for await (const chunk of process.stdin) {
    text += chunk.toString('utf8');
    if (Buffer.byteLength(text) > 32768) throw new Error('TEST_CHILD_INPUT_SIZE');
  }
  const input = JSON.parse(text);
  const config = JSON.parse(input.env.PROBE_CONFIG);
  if (config.database.host !== '127.0.0.1' || config.database.name !== 'probe_fixture' ||
    config.origin !== 'https://pi1-synthetic.invalid') throw new Error('TEST_CHILD_LOCAL_ONLY');
  const response = await worker.fetch(new Request(input.url,{ method: input.method, headers: input.headers, body: input.body }),input.env);
  const body = await response.text();
  // This stdout is an anonymous pipe captured by the NEW harness, not tool output.
  // Cookie/config never go to a file, test report, exception message or parent stdout.
  process.stdout.write(JSON.stringify({ status: response.status, headers: [...response.headers], body, connections, providerFetches }));
} catch {
  process.stdout.write(JSON.stringify({ error: 'TEST_CHILD_REQUEST_FAILED' })); process.exitCode = 1;
}

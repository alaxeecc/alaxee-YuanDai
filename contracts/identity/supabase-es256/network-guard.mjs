/** Test-process tripwires, NOT an OS/network sandbox or a product component. */
import net from 'node:net';
import tls from 'node:tls';
import http from 'node:http';
import https from 'node:https';
import dgram from 'node:dgram';
import { syncBuiltinESMExports } from 'node:module';

let attempts = 0;
function forbidden() {
  attempts += 1;
  throw new Error('LOCAL_ASSERTION_TEST_NETWORK_FORBIDDEN');
}
for (const [module, names] of [
  [net, ['connect', 'createConnection', 'createServer']],
  [tls, ['connect', 'createServer']],
  [http, ['get', 'request', 'createServer']],
  [https, ['get', 'request', 'createServer']],
  [dgram, ['createSocket']],
]) {
  for (const name of names) module[name] = forbidden;
}
net.Socket.prototype.connect = forbidden;
net.Server.prototype.listen = forbidden;
globalThis.fetch = forbidden;
if ('WebSocket' in globalThis) globalThis.WebSocket = class { constructor() { forbidden(); } };
syncBuiltinESMExports();

export function networkAttemptCount() {
  return attempts;
}

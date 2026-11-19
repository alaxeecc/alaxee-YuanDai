import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';
const root = path.dirname(fileURLToPath(import.meta.url));
const sha = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
export async function buildWorker() {
  const pgRoot = path.join(root, 'node_modules/pg');
  if (JSON.parse(fs.readFileSync(path.join(pgRoot, 'package.json'), 'utf8')).version !== '8.23.1' ||
    sha(fs.readFileSync(path.join(pgRoot, 'lib/stream.js'))) !== '0bd4001775301604ddf7c94152e05f6f30a9354876717bdae2ab636d00eb12ba' ||
    sha(fs.readFileSync(path.join(pgRoot, 'lib/connection.js'))) !== 'f93e914bf408657f2301393489da561a5a464e9c30f4f51b681b18a21a5f1c84') {
    throw new Error('PROBE_REVIEW_DRIVER_TRANSPORT_AGAIN');
  }
  let replacements = 0;
  const result = await build({ absWorkingDir: root, entryPoints: ['src/worker.mjs'], bundle: true,
    outfile: 'bundle/worker.mjs', platform: 'node', target: 'es2022', format: 'esm',
    sourcemap: false, minify: false, metafile: true, legalComments: 'eof',
    external: ['pg-native'], define: { 'process.env.NODE_PG_FORCE_NATIVE': '""' },
    // workerd does not provide import.meta.url. Resolution is builtin-only; this is
    // a constant synthetic module identity, NOT a readable file or remote URL.
    banner: { js: "import { createRequire as __createRequire } from 'node:module'; const require = __createRequire('file:///pi1-synthetic-worker.mjs');" },
    plugins: [{ name: 'reviewed-node-tls-pg-transport', setup(b) {
      b.onResolve({ filter: /^\.\/stream$/ }, args => {
        if (args.importer !== path.join(pgRoot, 'lib/connection.js')) return;
        replacements++;
        return { path: path.join(root, 'src/node-stream.cjs') };
      });
    } }],
  });
  if (replacements !== 1 || Object.keys(result.metafile.inputs).some(p => p.includes('pg-cloudflare'))) {
    throw new Error('PROBE_TRANSPORT_SELECTION');
  }
  const bytes = fs.readFileSync(path.join(root, 'bundle/worker.mjs'));
  if (bytes.includes(Buffer.from('cloudflare:sockets'))) throw new Error('PROBE_UNREVIEWED_SOCKET_PATH');
  const summary = { format: 'pi1-synthetic-worker-build/v1', pg: '8.23.1',
    node_tls_transport_replacements: replacements, bytes: bytes.length, sha256: sha(bytes) };
  fs.writeFileSync(path.join(root, 'bundle/build.json'), JSON.stringify(summary, null, 2) + '\n');
  return summary;
}
if (process.argv[1] === fileURLToPath(import.meta.url)) {
  try { console.log(JSON.stringify(await buildWorker())); }
  catch { console.error('PROBE_BUILD_FAILED'); process.exitCode = 1; }
}

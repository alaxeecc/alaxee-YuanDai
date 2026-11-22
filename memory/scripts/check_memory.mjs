#!/usr/bin/env node
/** Read-only, summary-only CLI. No default real root; never writes reports to disk.
 * --example is explicitly synthetic and cleans only its own new temporary tree.
 */
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { inspectMemory } from '../mcp/inspect.mjs';
import { runInspectionExample } from '../demo/inspection_examples.mjs';

export function runCheck(args) {
  if (args.length !== 2 || !['--data-dir', '--example'].includes(args[0])) throw Object.assign(new Error('Invalid arguments'), { code: 'INVALID_PARAMS' });
  return args[0] === '--example' ? runInspectionExample(args[1]) : inspectMemory({ dataDir: args[1] });
}
if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    const report = runCheck(process.argv.slice(2));
    console.log(JSON.stringify(report, null, 2));
    process.exitCode = report.status === 'clear' ? 0 : 1;
  } catch {
    // Do not echo paths, arbitrary arguments or filesystem error messages.
    console.error('Usage: node scripts/check_memory.mjs --example healthy|conflict|locked|invalid|legacy');
    console.error('Or: node scripts/check_memory.mjs --data-dir <explicit absolute data directory>');
    process.exitCode = 2;
  }
}

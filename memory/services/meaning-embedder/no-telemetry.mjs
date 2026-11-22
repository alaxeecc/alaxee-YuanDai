/**
 * Must be imported BEFORE onnxruntime-node (ES module imports are evaluated in order).
 *
 * The onnxruntime-node 1.31.1 Linux binary contains Microsoft's 1DS telemetry with its own HTTP client. Observed here
 * with a fresh HOME and an LD_PRELOAD shim that logs and blocks native network calls:
 *   - default: at the first session it writes ~/.cache/Microsoft/DeveloperTools/.onnxruntime/{deviceid,onnxruntime.db}
 *     and ~/.ses, queues a "ProcessInfo" event (device id, OS, CPU model, program path, VM detection; no memory text),
 *     and about a minute later tries to reach mobile.events.data.microsoft.com (4 attempts, all blocked);
 *   - ORT_DISABLE_TELEMETRY=1: no files written and no network attempt.
 * So the switch is forced on here, whatever the caller's environment says. Node writes process.env through to the real
 * process environment, which is what the native library reads.
 */
process.env.ORT_DISABLE_TELEMETRY = '1';
export const TELEMETRY_DISABLED = true;

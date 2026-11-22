/** LOCAL getWorker-only RPC driver. Not a production/public router. */
import { STOP_INTENT_SINGLETON } from './registry-stop-intent.mjs';
const allowed = ['intentStatus', 'readOriginal', 'prepare', 'dispatch', 'status', 'observe', 'syncTrace', 'probeReads', 'settle', 'reset', 'clear', 'release', 'credentials'];
export default { async fetch(request, env) {
  const { operation, args = [], name = STOP_INTENT_SINGLETON } = await request.json();
  if (!allowed.includes(operation)) return new Response(null, { status: 404 });
  try {
    const stub = env.LOCAL_STOP_SETTLEMENT.get(env.LOCAL_STOP_SETTLEMENT.idFromName(name));
    return Response.json({ ok: true, value: await stub[operation](...args) });
  } catch { return Response.json({ ok: false, message: 'REGISTRY_STOP_SETTLEMENT_UNAVAILABLE' }, { status: 500 }); }
} };

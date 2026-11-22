/** LOCAL TEST DRIVER. Miniflare getWorker only; never connected to a production/public HTTP router. */
import { STOP_INTENT_SINGLETON } from './registry-stop-intent.mjs';
const allowed = ['status', 'readOriginal', 'prepare', 'dispatch', 'syncTrace', 'prepareAndMutate', 'probeMalformed', 'reset', 'enrol', 'credentials'];
export default { async fetch(request, env) {
  const { operation, args = [], name = STOP_INTENT_SINGLETON } = await request.json();
  if (!allowed.includes(operation)) return new Response(null, { status: 404 });
  try {
    const stub = env.LOCAL_STOP_INTENT.get(env.LOCAL_STOP_INTENT.idFromName(name));
    const value = await stub[operation](...args);
    return Response.json({ ok: true, value });
  } catch { return Response.json({ ok: false, message: 'REGISTRY_STOP_INTENT_UNAVAILABLE' }, { status: 500 }); }
} };

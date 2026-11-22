/** LOCAL TEST DRIVER ONLY, reached by Miniflare getWorker(), never by its HTTP router. No production handoff/management endpoint. */
import { REGISTRY_SINGLETON } from './registry-policy.mjs';
export default {
  async fetch(request, env) {
    const { operation, args = [], name = REGISTRY_SINGLETON } = await request.json();
    const stub = env.LOCAL_REGISTRY_BOOTSTRAP.get(env.LOCAL_REGISTRY_BOOTSTRAP.idFromName(name));
    try {
      let value;
      if (operation === 'status') value = await stub.status(...args);
      else if (operation === 'stage') value = await stub.stage(...args);
      else if (operation === 'attempt') value = await stub.attempt(...args);
      else if (operation === 'isolateLocally') value = await stub.isolateLocally(...args);
      else if (operation === 'syncTrace') value = await stub.syncTrace();
      else if (operation === 'credentials') value = await stub.credentials();
      else if (operation === 'enrol') value = await stub.enrol();
      else if (operation === 'reset') value = await stub.reset();
      else throw new Error('REGISTRY_BOOTSTRAP_TEST_UNKNOWN_OPERATION');
      return Response.json({ ok: true, value }, { headers: { 'cache-control': 'no-store' } });
    } catch (error) {
      return Response.json({ ok: false, message: error.message }, { status: 500, headers: { 'cache-control': 'no-store' } });
    }
  },
};

/** LOCAL TEST DRIVER ONLY. Not a deployment entry, route, production credential handoff, or token service.
 * Miniflare's Node proxy does not unwrap Workers RPC promises; await the REAL binding RPC in workerd.
 * The harness reaches this unrouted worker by getWorker().fetch(), never by the runtime's HTTP router.
 */
import { SINGLETON } from './policy.mjs';

export default {
  async fetch(request, env) {
    const { operation, name = SINGLETON, args = [] } = await request.json();
    const stub = env.GATEWAY_CREDENTIALS.get(env.GATEWAY_CREDENTIALS.idFromName(name));
    try {
      let value;
      if (operation === 'credentials') value = await stub.credentials(...args);
      else if (operation === 'enrol') value = await stub.enrol({});
      else if (operation === 'reset') value = await stub.reset({});
      else throw new Error('CUSTODY_TEST_UNKNOWN_DRIVER_OPERATION');
      return Response.json({ ok:true, value }, { headers:{ 'cache-control':'no-store' } });
    } catch (error) {
      return Response.json({ ok:false, message:error.message }, { status:500, headers:{ 'cache-control':'no-store' } });
    }
  },
};

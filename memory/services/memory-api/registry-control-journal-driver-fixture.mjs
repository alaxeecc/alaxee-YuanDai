/** LOCAL getWorker-only fixture driver, never a production/public route or Access-context forwarder. */
import { STOP_INTENT_SINGLETON } from './registry-stop-intent.mjs';
export default { async fetch(request, env) {
  if (env.LOCAL_TEST_GUARD !== 'fresh-local-control-journal-v1') return new Response(null, { status: 404 });
  const { operation, input } = await request.json();
  try {
    let value;
    if (operation === 'request') value = await env.LOCAL_CONTROL.fixtureRequest(input);
    else if (operation === 'counts') value = await env.LOCAL_CONTROL.fixtureCounts();
    else {
      const stub = env.LOCAL_JOURNAL.get(env.LOCAL_JOURNAL.idFromName(STOP_INTENT_SINGLETON));
      if (operation === 'prepare') value = await stub.fixturePrepare(input);
      else if (operation === 'snapshot') value = await stub.fixtureSnapshot();
      else if (operation === 'drain') value = await stub.fixtureDrain();
      else if (operation === 'probe-binding') value = await stub.dispatchOriginal(input);
      else return new Response(null, { status: 404 });
    }
    return Response.json({ ok: true, value });
  } catch { return Response.json({ ok: false, code: 'REGISTRY_CONTROL_JOURNAL_FIXTURE_UNAVAILABLE' }, { status: 503 }); }
} };

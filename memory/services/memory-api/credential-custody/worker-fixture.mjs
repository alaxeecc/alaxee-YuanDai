// LOCAL TEST ENTRY ONLY. No enrol/debug/admin methods are added to the production Durable Object.
export { GatewayCredentialCustody } from './custody.mjs';
export default { fetch() { return new Response(null, { status:404, headers:{ 'cache-control':'no-store' } }); } };

import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { buildSchema, buildManifest } from './schema_source.mjs';
import { buildCases } from './fixture_source.mjs';
import { manifest, readFixtureCases, runFixtureSuite, validateRequest, validateResponse, validateExchange } from './validate.mjs';

const cases = readFixtureCases(new URL('./v0.1/cases.jsonl',import.meta.url));
const example = name => structuredClone(cases.find(c=>c.id===name).value);
const operations = ['knowledge.get','knowledge.search','knowledge.history','knowledge.propose','knowledge.revise',
  'knowledge.review','knowledge.deprecate','knowledge.delete','consent.revoke','source.pause','operation.get'];
const throwsCode = (fn,code) => assert.throws(fn,e=>e.code===code);

test('generated artifacts match independently authored sources', () => {
  assert.equal(readFileSync(new URL('./v0.1/schema.json',import.meta.url),'utf8'),JSON.stringify(buildSchema(),null,2)+'\n');
  assert.equal(readFileSync(new URL('./v0.1/operations.json',import.meta.url),'utf8'),JSON.stringify(buildManifest(),null,2)+'\n');
  assert.equal(readFileSync(new URL('./v0.1/cases.jsonl',import.meta.url),'utf8'),buildCases().map(c=>JSON.stringify(c)).join('\n')+'\n');
});

test('fixed corpus has its reviewed size, unique ids and both polarities', () => {
  assert.equal(cases.length,159);
  assert.equal(new Set(cases.map(c=>c.id)).size,159);
  assert.equal(cases.filter(c=>c.expect==='valid').length,76);
  assert.equal(cases.filter(c=>c.expect==='invalid').length,83);
});

test('every operation has independent request response and exchange examples', () => {
  assert.deepEqual(Object.keys(manifest.operations),operations);
  for (const op of operations) for (const type of ['request','response','exchange']) {
    assert.ok(cases.some(c=>c.type===type&&c.expect==='valid'&&(type==='exchange'?c.value.request:c.value).operation===op));
  }
  for(const code of Object.keys(manifest.error_http_status)) {
    assert.ok(cases.some(c=>c.type==='response'&&c.expect==='valid'&&c.value.error?.code===code));
  }
});

test('all fixed positive and negative contract cases meet their exact expectation', () => {
  const s=runFixtureSuite(cases);
  assert.deepEqual(s,{unit:'synthetic_contract_cases',total:159,valid:76,invalid:83,passed:159,skipped:0,
    by_type:{request:61,response:58,exchange:40},by_rejection:{SCHEMA_INVALID:59,SEMANTIC_INVALID:11,JSON_VALUE_INVALID:2,EXCHANGE_INVALID:11}});
});

test('schema references are local only and transport does not add credentials to JSON', () => {
  const schema=buildSchema();
  function inspect(v){if(!v||typeof v!=='object')return;for(const [k,x]of Object.entries(v)){if(k==='$ref')assert.ok(x.startsWith('#/$defs/'));else inspect(x);}}
  inspect(schema);
  assert.equal(manifest.transport.method,'POST');
  assert.equal(manifest.transport.path,'/memory/v0.1/dispatch');
  assert.equal(manifest.transport.authenticated_actor_required,true);
  for(const [op,spec]of Object.entries(manifest.operations)){
    assert.ok(schema.$defs[spec.request]);assert.ok(schema.$defs[spec.response]);
    const p=schema.$defs[spec.request].properties;
    assert.equal(Object.hasOwn(p,'owner_id'),false);
    assert.equal(Object.hasOwn(p,'idempotency_key'),spec.mutation);
    assert.equal(spec.success_http_status,op==='knowledge.delete'?202:200);
  }
});

test('validation never coerces strips or defaults request fields', () => {
  const v=example('knowledge_search_request_ok');v.body.page.limit='10';v.unexpected=true;
  const before=JSON.stringify(v);
  assert.deepEqual(validateRequest(v),{valid:false,code:'SCHEMA_INVALID'});
  assert.equal(JSON.stringify(v),before);
  const good=example('knowledge_propose_request_ok'), snapshot=JSON.stringify(good);
  assert.deepEqual(validateRequest(good),{valid:true});assert.equal(JSON.stringify(good),snapshot);
});

test('semantic and exchange checks never mutate response data', () => {
  const v=example('knowledge_history_exchange_ok'), before=JSON.stringify(v);
  assert.deepEqual(validateExchange(v.request,v.response),{valid:true});assert.equal(JSON.stringify(v),before);
  v.response.data.revisions.reverse();const reversed=JSON.stringify(v);
  assert.deepEqual(validateResponse(v.response),{valid:false,code:'SEMANTIC_INVALID'});assert.equal(JSON.stringify(v),reversed);
});

test('nonfinite values and non JSON primitives are rejected before schema execution', () => {
  for(const bad of [NaN,Infinity,-Infinity,undefined,1n,()=>true,Symbol('synthetic')]){
    const v=example('knowledge_propose_request_ok');v.body.record.payload=bad;
    assert.deepEqual(validateRequest(v),{valid:false,code:'JSON_VALUE_INVALID'});
  }
});

test('cycle custom prototypes and accessors are not serialized or executed', () => {
  let invoked=0;
  const getter={get synthetic(){invoked++;return true;}};
  const toJSON={toJSON(){invoked++;return {};}};
  const cycle={};cycle.self=cycle;
  for(const payload of [getter,toJSON,cycle,new Date(0)]){
    const v=example('knowledge_propose_request_ok');v.body.record.payload=payload;
    assert.deepEqual(validateRequest(v),{valid:false,code:'JSON_VALUE_INVALID'});
  }
  assert.equal(invoked,0);
});

test('sparse arrays array properties symbols and hidden fields are not JSON trees', () => {
  const a=new Array(2),b=[1];b.extra=2;
  const c={};c[Symbol('synthetic')]=true;
  const d={};Object.defineProperty(d,'hidden',{value:true,enumerable:false});
  for(const payload of [a,b,c,d]){
    const v=example('knowledge_propose_request_ok');v.body.record.payload=payload;
    assert.deepEqual(validateRequest(v),{valid:false,code:'JSON_VALUE_INVALID'});
  }
});

test('null prototype JSON objects and literal prototype-like keys stay ordinary data', () => {
  const v=example('knowledge_propose_request_ok');
  v.body.record.payload=Object.assign(Object.create(null),{flag:true});
  assert.deepEqual(validateRequest(v),{valid:true});
  v.body.record.payload=JSON.parse('{"__proto__":{"synthetic_polluted":true}}');
  assert.deepEqual(validateRequest(v),{valid:true});assert.equal({}.synthetic_polluted,undefined);
});

test('JSONB-incompatible Unicode is rejected in keys as well as values', () => {
  for(const key of ['synthetic\u0000','synthetic\ud800']){
    const v=example('knowledge_propose_request_ok');v.body.record.payload={[key]:true};
    assert.deepEqual(validateRequest(v),{valid:false,code:'JSON_VALUE_INVALID'});
  }
});

test('depth and node budgets fail explicitly instead of truncating', () => {
  const v=example('knowledge_propose_request_ok');let p=null;
  for(let i=0;i<34;i++)p=[p];v.body.record.payload=p;
  assert.deepEqual(validateRequest(v),{valid:false,code:'LIMIT_EXCEEDED'});
  v.body.record.payload=Array.from({length:128},()=>Array.from({length:128},()=>[null,null]));
  assert.deepEqual(validateRequest(v),{valid:false,code:'LIMIT_EXCEEDED'});
});

test('UTF8 request and response byte budgets are separate from per-string lengths', () => {
  const request=example('knowledge_propose_request_ok');request.body.record.payload=Array(20).fill('x'.repeat(16000));
  assert.deepEqual(validateRequest(request),{valid:false,code:'LIMIT_EXCEEDED'});
  const response=example('knowledge_get_response_ok');response.data.item.payload=Array(70).fill('x'.repeat(16000));
  assert.deepEqual(validateResponse(response),{valid:false,code:'LIMIT_EXCEEDED'});
});

test('a structural evidence reference does not authenticate or verify its content', () => {
  // This valid fictional reference is deliberate: this validator cannot check a DB, identity, grant, signature or proposition.
  assert.deepEqual(validateResponse(example('verified_evidence_shape_ok')),{valid:true});
});

test('object target and version binding covers every conditional mutation', () => {
  for(const op of ['knowledge.revise','knowledge.review','knowledge.deprecate','knowledge.delete','consent.revoke','source.pause']){
    const v=example(op.replace('.','_')+'_exchange_ok');
    const field=op==='knowledge.delete'?'resource_version':'version';
    v.response.data[field]++;
    assert.deepEqual(validateExchange(v.request,v.response),{valid:false,code:'EXCHANGE_INVALID'});
  }
});

test('error diagnostics carry fixed codes and do not echo submitted values', () => {
  const v=example('knowledge_get_request_ok');v.synthetic_private_marker='fictional-sensitive-marker';
  assert.equal(JSON.stringify(validateRequest(v)),JSON.stringify({valid:false,code:'SCHEMA_INVALID'}));
});

test('empty and duplicate fixture suites cannot report success', () => {
  throwsCode(()=>runFixtureSuite([]),'EMPTY_FIXTURE_SUITE');
  throwsCode(()=>runFixtureSuite([cases[0],cases[0]]),'DUPLICATE_CASE_ID');
});

test('intentionally wrong valid and invalid expectations are both detected', () => {
  const a=structuredClone(cases);a[0].expect='invalid';a[0].error='SCHEMA_INVALID';
  throwsCode(()=>runFixtureSuite(a),'FIXTURE_EXPECTATION_MISMATCH');
  const b=structuredClone(cases),negative=b.find(c=>c.expect==='invalid');negative.expect='valid';negative.error=null;
  throwsCode(()=>runFixtureSuite(b),'FIXTURE_EXPECTATION_MISMATCH');
  throwsCode(()=>runFixtureSuite(cases.filter(c=>c.expect==='valid')),'FIXTURE_POLARITY_MISSING');
});

test('programmatic fixture suites cannot bypass envelope validation', () => {
  const invalid=cases.find(c=>c.expect==='invalid');
  for(const bad of [{...cases[0],id:'bad_expectation',expect:'unexpected'},
    {...cases[0],id:'bad_type',type:'unknown'}, {...cases[0],id:'bad_field',unexpected:true},null]){
    throwsCode(()=>runFixtureSuite([cases[0],invalid,bad]),'FIXTURE_ENVELOPE_INVALID');
  }
});

test('malformed fixture lines and unknown envelope fields are fatal', () => {
  const dir=mkdtempSync(join(tmpdir(),'pi12-fixture-unit-'));
  try{
    const file=join(dir,'synthetic.jsonl');writeFileSync(file,'{broken synthetic json}\n');
    throwsCode(()=>readFixtureCases(file),'FIXTURE_PARSE_ERROR');
    writeFileSync(file,JSON.stringify({...cases[0],unexpected:true})+'\n');
    throwsCode(()=>readFixtureCases(file),'FIXTURE_ENVELOPE_INVALID');
    writeFileSync(file,'  \n');throwsCode(()=>readFixtureCases(file),'EMPTY_FIXTURE_SUITE');
  }finally{rmSync(dir,{recursive:true,force:true});}
});

#!/usr/bin/env node
/** Fixed, fictional examples, authored independently of the Schema/validator. */
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
const copy = structuredClone;
const id = n => `11111111-1111-4111-8111-${String(n).padStart(12,'0')}`;
const T = '2026-01-01T00:00:00.000Z';
const context = { purpose: 'development', scope: { kind: 'restricted', project_id: id(10) }, destination_id: id(11) };
const draft = { domain: 'engineering', kind: 'experience', title: 'Fictional synthetic example', payload: { summary: 'Use an isolated synthetic store.' },
  scope: { kind: 'restricted', project_id: id(10) }, source_refs: [], claimed_basis: 'user_stated', observed_at: null, valid_from: null, valid_until: null };
const record = { record_id: id(2), owner_id: id(1), revision_id: id(3), version: 1,
  domain: draft.domain, kind: draft.kind, title: draft.title, payload: draft.payload, scope: draft.scope, sensitivity: 'standard',
  source_refs: [], evidence_refs: [], assertion_basis: 'user_stated', lifecycle_state: 'candidate',
  created_at: T, updated_at: T, observed_at: null, valid_from: null, valid_until: null, verification_at: null };
const active = { ...copy(record), revision_id: id(4), version: 2, assertion_basis: 'user_confirmed', lifecycle_state: 'active', evidence_refs: [{id: id(21),version: 1}] };
const receipt = { record_id: id(2), revision_id: id(4), version: 2 };
const bodies = {
  'knowledge.get': { record_id: id(2) },
  'knowledge.search': { query: 'synthetic', filter: {}, page: { limit: 10, cursor: null } },
  'knowledge.history': { record_id: id(2), page: {limit: 10, cursor: null} },
  'knowledge.propose': {record: draft},
  'knowledge.revise': { record_id: id(2), expected_version: 1, record: draft, reason_code: 'correction' },
  'knowledge.review': { record_id: id(2), expected_version: 1, decision: 'confirm' },
  'knowledge.deprecate': { record_id: id(2), expected_version: 1, reason_code: 'obsolete' },
  'knowledge.delete': { record_id: id(2), expected_version: 1 },
  'consent.revoke': { grant_id: id(30), expected_version: 1 },
  'source.pause': { connection_id: id(31), expected_version: 1 },
  'operation.get': { operation_id: id(40) },
};
const operationData = { operation_id: id(40), kind: 'knowledge.delete', state: 'running', phase: 'access_fenced', access_effect: 'blocked',
  backup_status: 'not_assessed', external_copy_status: 'not_assessed', completion_scope: 'managed_online_and_expired_backups' };
const data = {
  'knowledge.get': { item: record },
  'knowledge.search': { items: [active], next_cursor: null },
  'knowledge.history': { record_id: id(2), revisions: [record, active], next_cursor: null },
  'knowledge.propose': { ...receipt, revision_id: id(3), version: 1, outcome: 'created', lifecycle_state: 'candidate' },
  'knowledge.revise': { ...receipt, outcome: 'revised', lifecycle_state: 'candidate' },
  'knowledge.review': { ...receipt, outcome: 'confirmed', lifecycle_state: 'active' },
  'knowledge.deprecate': { ...receipt, outcome: 'deprecated', lifecycle_state: 'deprecated' },
  'knowledge.delete': { record_id: id(2), operation_id: id(40), resource_version: 2, state: 'accepted', access_effect: 'blocked' },
  'consent.revoke': { grant_id: id(30), version: 2, outcome: 'revoked', access_effect: 'revoked' },
  'source.pause': { connection_id: id(31), version: 2, outcome: 'paused', capture_effect: 'stopped' },
  'operation.get': operationData,
};
const mutating = ['knowledge.propose','knowledge.revise','knowledge.review','knowledge.deprecate','knowledge.delete','consent.revoke','source.pause'];
export function buildCases() {
  const cases = [];
  const add = (type, name, value, error = null) => cases.push({ id: name, type, expect: error ? 'invalid' : 'valid', error, value: copy(value) });
  const change = (type, name, base, edit, error = 'SCHEMA_INVALID') => { const v = copy(base); edit(v); add(type, name, v, error); };
  const reqs = {}, resps = {};
  for (const [op,body] of Object.entries(bodies)) {
    const name = op.replaceAll('.', '_');
    const req = { api_version: '0.1', request_id: id(100), operation: op, context, body,
      ...(mutating.includes(op) ? { idempotency_key: 'synthetic_key_0001' } : {}) };
    const resp = { api_version: '0.1', request_id: id(100), operation: op, status: 'ok', policy_version: 1, data: data[op] };
    reqs[op] = copy(req); resps[op] = copy(resp);
    add('request', name + '_request_ok', req);
    add('response', name + '_response_ok', resp);
    add('exchange', name + '_exchange_ok', {request: req, response: resp});
  }
  const propose = reqs['knowledge.propose'], get = reqs['knowledge.get'], search = reqs['knowledge.search'];
  const getResponse = resps['knowledge.get'], searchResponse = resps['knowledge.search'], historyResponse = resps['knowledge.history'];
  const exchange = op => ({request: reqs[op], response: resps[op]});
  for (const code of ['INVALID_REQUEST','UNSUPPORTED_VERSION','UNAUTHENTICATED','FORBIDDEN','NOT_FOUND','VERSION_CONFLICT',
    'IDEMPOTENCY_CONFLICT','IDEMPOTENCY_EXPIRED','STALE_CURSOR','BUSY','UNAVAILABLE','INTEGRITY_ERROR']) {
    const op = code === 'STALE_CURSOR' ? 'knowledge.search' : 'knowledge.revise';
    const r = { api_version:'0.1', request_id:id(100), operation:op, status:'error', error:{code, retryable:['BUSY','UNAVAILABLE'].includes(code)} };
    add('response', 'error_' + code.toLowerCase() + '_ok', r);
    add('exchange', 'error_' + code.toLowerCase() + '_exchange_ok', {request:reqs[op],response:r});
  }
  add('response', 'uncorrelated_error_ok', {api_version:'0.1',request_id:null,operation:null,status:'error',error:{code:'INVALID_REQUEST',retryable:false}});
  change('request','user_scope_ok',propose,v=>{v.body.record.scope={kind:'user'};v.context.scope={kind:'user'};}, null);
  change('request','conjunctive_scope_ok',propose,v=>{v.body.record.scope.device_id=id(50);},null);
  change('request','namespaced_extension_ok',propose,v=>{v.body.record.extensions={'example:flags':[true,false,null,1,1.25]};},null);
  change('request','finite_values_ok',propose,v=>{v.body.record.payload=[null,true,false,0,1.5,Number.MAX_SAFE_INTEGER,-Number.MAX_SAFE_INTEGER,1e-20,'9007199254740993'];},null);
  change('request','explicit_validity_ok',propose,v=>{v.body.record.valid_from=T;v.body.record.valid_until='2026-02-01T00:00:00Z';},null);
  change('response','search_empty_ok',searchResponse,v=>{v.data.items=[];},null);
  change('response','history_gap_ok',historyResponse,v=>{v.data.revisions[1].version=4;},null);
  change('response','history_empty_ok',historyResponse,v=>{v.data.revisions=[];},null);
  change('response','verified_evidence_shape_ok',getResponse,v=>{v.data.item.assertion_basis='tool_verified';v.data.item.verification_at=T;v.data.item.evidence_refs=[{id:id(21),version:1}];},null);
  change('response','operation_complete_ok',resps['operation.get'],v=>{Object.assign(v.data,{state:'succeeded',phase:'complete',backup_status:'expired',external_copy_status:'not_recallable'});},null);
  for (const state of ['pending','partial','failed']) change('response','operation_'+state+'_ok',resps['operation.get'],v=>{v.data.state=state;},null);
  for (const op of ['knowledge.revise','knowledge.deprecate','consent.revoke','source.pause']) change('exchange',op.replace('.','_')+'_noop_ok',exchange(op),v=>{
    v.response.data.outcome='unchanged';v.response.data.version=1;
  },null);
  change('exchange','review_reject_ok',exchange('knowledge.review'),v=>{v.request.body.decision='reject';v.response.data.outcome='rejected';v.response.data.lifecycle_state='rejected';},null);

  change('request','owner_spoof_rejected',propose,v=>{v.owner_id=id(1);});
  change('request','actor_spoof_rejected',propose,v=>{v.actor_id=id(1);});
  change('request','policy_spoof_rejected',propose,v=>{v.policy_version=1;});
  change('request','token_in_envelope_rejected',propose,v=>{v.authentication='not-a-credential-synthetic';});
  change('request','unknown_version_rejected',get,v=>{v.api_version='9.9';});
  change('request','unknown_operation_rejected',get,v=>{v.operation='knowledge.export_all';});
  change('request','uppercase_id_rejected',get,v=>{v.body.record_id='AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA';});
  change('request','malformed_id_rejected',get,v=>{v.request_id='not-an-id';});
  change('request','unknown_context_rejected',get,v=>{v.context.owner_id=id(1);});
  change('request','missing_destination_rejected',get,v=>{delete v.context.destination_id;});
  change('request','empty_scope_rejected',propose,v=>{v.body.record.scope={};});
  change('request','unbounded_restricted_scope_rejected',propose,v=>{v.body.record.scope={kind:'restricted'};});
  change('request','ambiguous_user_scope_rejected',propose,v=>{v.body.record.scope={kind:'user',project_id:id(10)};});
  change('request','legacy_global_scope_rejected',propose,v=>{v.body.record.scope={kind:'global'};});
  change('request','empty_title_rejected',propose,v=>{v.body.record.title='   ';});
  change('request','oversized_title_rejected',propose,v=>{v.body.record.title='x'.repeat(201);});
  change('request','missing_null_field_rejected',propose,v=>{delete v.body.record.valid_from;});
  change('request','duplicate_source_ref_rejected',propose,v=>{v.body.record.source_refs=[{id:id(20),version:1},{id:id(20),version:1}];});
  change('request','unversioned_source_rejected',propose,v=>{v.body.record.source_refs=[{id:id(20)}];});
  change('request','unsafe_payload_integer_rejected',propose,v=>{v.body.record.payload=9007199254740992;});
  change('request','bare_extension_rejected',propose,v=>{v.body.record.extensions={free_form:true};});
  change('request','protected_field_in_draft_rejected',propose,v=>{v.body.record.assertion_basis='user_confirmed';});
  change('request','verified_claim_rejected',propose,v=>{v.body.record.claimed_basis='tool_verified';});
  change('request','lifecycle_claim_rejected',propose,v=>{v.body.record.lifecycle_state='active';});
  change('request','source_time_not_utc_rejected',propose,v=>{v.body.record.observed_at='2026-01-01T09:00:00+09:00';});
  change('request','invalid_calendar_date_rejected',propose,v=>{v.body.record.observed_at='2026-02-30T00:00:00Z';});
  change('request','leap_second_rejected',propose,v=>{v.body.record.observed_at='2026-01-01T00:00:60Z';});
  change('request','reversed_validity_rejected',propose,v=>{v.body.record.valid_from='2026-02-01T00:00:00Z';v.body.record.valid_until=T;},'SEMANTIC_INVALID');
  change('request','equal_validity_rejected',propose,v=>{v.body.record.valid_from=T;v.body.record.valid_until=T;},'SEMANTIC_INVALID');
  change('request','nul_text_rejected',propose,v=>{v.body.record.payload='synthetic\u0000value';},'JSON_VALUE_INVALID');
  change('request','unpaired_unicode_rejected',propose,v=>{v.body.record.payload='\ud800';},'JSON_VALUE_INVALID');
  for (const bad of [0,true,'1',9007199254740992]) change('request','expected_version_'+String(bad)+'_rejected',reqs['knowledge.revise'],v=>{v.body.expected_version=bad;});
  change('request','version_overflow_rejected',reqs['knowledge.revise'],v=>{v.body.expected_version=Number.MAX_SAFE_INTEGER;});
  change('request','missing_expected_version_rejected',reqs['knowledge.delete'],v=>{delete v.body.expected_version;});
  change('request','missing_idempotency_rejected',propose,v=>{delete v.idempotency_key;});
  change('request','short_idempotency_rejected',propose,v=>{v.idempotency_key='short';});
  change('request','read_idempotency_rejected',get,v=>{v.idempotency_key='synthetic_key_0001';});
  change('request','string_page_limit_rejected',search,v=>{v.body.page.limit='10';});
  change('request','oversized_page_rejected',search,v=>{v.body.page.limit=101;});
  change('request','empty_filter_enum_rejected',search,v=>{v.body.filter.states=[];});
  change('request','invalid_cursor_encoding_rejected',search,v=>{v.body.page.cursor='../../synthetic-path';});
  change('request','unknown_review_decision_rejected',reqs['knowledge.review'],v=>{v.body.decision='auto_verify';});

  change('response','unknown_response_field_rejected',getResponse,v=>{v.owner=id(1);});
  change('response','missing_response_policy_rejected',getResponse,v=>{delete v.policy_version;});
  change('response','missing_classification_rejected',getResponse,v=>{delete v.data.item.sensitivity;});
  change('response','verified_without_evidence_rejected',getResponse,v=>{v.data.item.assertion_basis='tool_verified';v.data.item.verification_at=T;});
  change('response','confirmed_without_evidence_rejected',getResponse,v=>{v.data.item.assertion_basis='user_confirmed';});
  change('response','verified_without_time_rejected',getResponse,v=>{v.data.item.assertion_basis='externally_verified';v.data.item.evidence_refs=[{id:id(21),version:1}];});
  change('response','unverified_with_verification_time_rejected',getResponse,v=>{v.data.item.verification_at=T;});
  change('response','tombstone_body_rejected',getResponse,v=>{v.data.item.lifecycle_state='tombstoned';});
  change('response','invalid_creation_order_rejected',getResponse,v=>{v.data.item.created_at='2026-02-01T00:00:00Z';},'SEMANTIC_INVALID');
  change('response','duplicate_search_id_rejected',searchResponse,v=>{const a=copy(v.data.items[0]);a.version=3;a.revision_id=id(5);v.data.items.push(a);},'SEMANTIC_INVALID');
  change('response','unsorted_search_rejected',searchResponse,v=>{const a=copy(v.data.items[0]);a.record_id=id(1);a.revision_id=id(5);v.data.items.push(a);},'SEMANTIC_INVALID');
  change('response','empty_page_with_cursor_rejected',searchResponse,v=>{v.data.items=[];v.data.next_cursor='synthetic_cursor_0001';},'SEMANTIC_INVALID');
  change('response','mixed_record_history_rejected',historyResponse,v=>{v.data.revisions[1].record_id=id(8);},'SEMANTIC_INVALID');
  change('response','mixed_owner_history_rejected',historyResponse,v=>{v.data.revisions[1].owner_id=id(8);},'SEMANTIC_INVALID');
  change('response','reversed_history_rejected',historyResponse,v=>{v.data.revisions.reverse();},'SEMANTIC_INVALID');
  change('response','duplicate_history_version_rejected',historyResponse,v=>{v.data.revisions[1].version=1;},'SEMANTIC_INVALID');
  change('response','revision_auto_confirm_rejected',resps['knowledge.revise'],v=>{v.data.lifecycle_state='active';});
  change('response','review_outcome_mismatch_rejected',resps['knowledge.review'],v=>{v.data.lifecycle_state='rejected';});
  change('response','delete_without_fence_rejected',resps['knowledge.delete'],v=>{v.data.access_effect='allowed';});
  change('response','revoke_expanding_rights_rejected',resps['consent.revoke'],v=>{v.data.access_effect='granted';});
  change('response','premature_delete_completion_rejected',resps['operation.get'],v=>{v.data.state='succeeded';});
  change('response','complete_phase_without_success_rejected',resps['operation.get'],v=>{v.data.phase='complete';});
  change('response','claim_external_erasure_rejected',resps['operation.get'],v=>{v.data.external_copy_status='all_erased';});
  const errorResponse={api_version:'0.1',request_id:id(100),operation:'knowledge.get',status:'error',error:{code:'NOT_FOUND',retryable:false}};
  change('response','unknown_error_code_rejected',errorResponse,v=>{v.error.code='SECRET_EXISTS';});
  change('response','permanent_error_retry_rejected',errorResponse,v=>{v.error.retryable=true;});
  change('response','error_body_leak_rejected',errorResponse,v=>{v.error.debug='Fictional content must not appear here';});
  change('exchange','request_id_binding_rejected',exchange('knowledge.get'),v=>{v.response.request_id=id(101);},'EXCHANGE_INVALID');
  change('exchange','record_id_binding_rejected',exchange('knowledge.get'),v=>{v.response.data.item.record_id=id(9);},'EXCHANGE_INVALID');
  change('exchange','response_version_binding_rejected',exchange('knowledge.revise'),v=>{v.response.data.version=3;},'EXCHANGE_INVALID');
  change('exchange','noop_version_binding_rejected',exchange('knowledge.revise'),v=>{v.response.data.outcome='unchanged';},'EXCHANGE_INVALID');
  change('exchange','review_decision_binding_rejected',exchange('knowledge.review'),v=>{v.request.body.decision='reject';},'EXCHANGE_INVALID');
  change('exchange','job_id_binding_rejected',exchange('operation.get'),v=>{v.response.data.operation_id=id(9);},'EXCHANGE_INVALID');
  change('exchange','page_limit_binding_rejected',exchange('knowledge.history'),v=>{v.request.body.page.limit=1;},'EXCHANGE_INVALID');
  change('exchange','filter_binding_rejected',exchange('knowledge.search'),v=>{v.request.body.filter.domains=['device'];},'EXCHANGE_INVALID');
  change('exchange','query_binding_rejected',exchange('knowledge.search'),v=>{v.request.body.query='ABSENT_SYNTHETIC_TERM';},'EXCHANGE_INVALID');
  change('exchange','default_active_filter_rejected',exchange('knowledge.search'),v=>{v.response.data.items=[record];},'EXCHANGE_INVALID');
  add('exchange','wrong_operation_error_rejected',{request:get,response:{...errorResponse,operation:'knowledge.search'}},'EXCHANGE_INVALID');
  add('exchange','write_only_error_on_read_rejected',{request:get,response:{...errorResponse,error:{code:'IDEMPOTENCY_CONFLICT',retryable:false}}},'SEMANTIC_INVALID');
  return cases;
}
if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  const mode=process.argv[2];
  if (process.argv.length!==3 || !['--write','--check'].includes(mode)) {
    console.error('Usage: node contracts/memory-api/fixture_source.mjs --write|--check');process.exitCode=2;
  } else {
    const path=new URL('./v0.1/cases.jsonl',import.meta.url), expected=buildCases().map(c=>JSON.stringify(c)).join('\n')+'\n';
    if(mode==='--write'){mkdirSync(fileURLToPath(new URL('./v0.1/',import.meta.url)),{recursive:true});writeFileSync(path,expected);}
    else if(readFileSync(path,'utf8')!==expected)throw new Error('Fixed synthetic fixture artifact drift');
    console.log(mode==='--write'?'Generated fixed synthetic contract examples.':'Synthetic fixture artifact matches its authoring source.');
  }
}

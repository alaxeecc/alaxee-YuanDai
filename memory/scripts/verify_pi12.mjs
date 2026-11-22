#!/usr/bin/env node
/** PI-1.2 offline-only runner. Explicit public inputs; no data/, network or DB. */
import assert from 'node:assert/strict';
import { accessSync, constants, copyFileSync, existsSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const root=fileURLToPath(new URL('../',import.meta.url));
const base='contracts/memory-api/';
const files=['package.json','package-lock.json','schema_source.mjs','fixture_source.mjs','validate.mjs','test.mjs',
  'v0.1/schema.json','v0.1/operations.json','v0.1/cases.jsonl'].map(p=>base+p).concat('scripts/verify_pi12.mjs');
const read=p=>readFileSync(p,'utf8');
const hash=p=>createHash('sha256').update(readFileSync(join(root,p))).digest('hex');
const fingerprints=()=>Object.fromEntries(files.map(p=>{assert.ok(lstatSync(join(root,p)).isFile(),'NONREGULAR_INPUT');return[p,hash(p)];}));
const report={scope:'PI-1.2 offline executable contracts only',contract_version:'0.1',status:'running',started_utc:new Date().toISOString(),
  environment:{platform:process.platform,arch:process.arch,node:process.version},
  input_policy:'Only ten named public source/contract/fixture/package files; installed pinned development dependencies; no runtime data.',
  runner_controls:[],
  exclusions:['HTTP/raw JSON parser','server/Auth/RLS/real authorization','PostgreSQL constraints or transactions','concurrency/idempotency service execution',
    'deletion/revocation/restore implementation','real memory or private checkpoint','MCP/Agent integration','cloud resources/sync/deployment','Windows workstation']};
let staged, reportPath;
function abort(code){throw new Error(code);}
function run(args,expected=0){
  const env={...process.env,NODE_OPTIONS:'',NODE_DISABLE_COMPILE_CACHE:'1'};delete env.NODE_PATH;
  const c=spawnSync(process.execPath,args,{cwd:staged,encoding:'utf8',timeout:90000,maxBuffer:4*1024*1024,env});
  if(c.error||c.signal||c.status!==expected)abort('UNEXPECTED_CHILD_EXIT');
  return c;
}
function nodeSummary(text,expected){
  const count=name=>{const matches=[...text.matchAll(new RegExp(`^# ${name} (\\d+)$`,'gm'))];if(matches.length!==1)abort('NODE_SUMMARY_MISSING');return Number(matches[0][1]);};
  const s={unit:'node_test_methods',total:count('tests'),passed:count('pass'),failed:count('fail'),cancelled:count('cancelled'),skipped:count('skipped'),todo:count('todo')};
  if(!s.total||s.failed||s.cancelled||s.skipped||s.todo||s.total!==s.passed||s.total!==expected)abort('NODE_SUITE_FAILED');
  return s;
}
try{
  for(let i=2;i<process.argv.length;i++){
    if(process.argv[i]==='--report'&&process.argv[i+1]&&!reportPath)reportPath=resolve(process.argv[++i]);else abort('USAGE_ERROR');
  }
  if(reportPath&&reportPath!==join(root,'docs/verification/pi12-validation.json')){reportPath=undefined;abort('REPORT_PATH_NOT_ALLOWED');}
  accessSync(process.execPath,constants.X_OK);
  const pkg=JSON.parse(read(join(root,base,'package.json'))),lock=JSON.parse(read(join(root,base,'package-lock.json')));
  assert.equal(pkg.private,true,'PACKAGE_MUST_BE_PRIVATE');assert.equal(pkg.dependencies,undefined,'NO_PRODUCTION_DEPENDENCIES');
  assert.deepEqual(pkg.devDependencies,{ajv:'8.20.0','ajv-formats':'3.0.1'},'DIRECT_DEPENDENCY_DRIFT');
  assert.deepEqual(lock.packages[''].devDependencies,pkg.devDependencies,'LOCKFILE_DRIFT');
  const modules=join(root,base,'node_modules');assert.ok(lstatSync(modules).isDirectory(),'NO_INSTALLED_DEPS');
  report.environment.development_dependencies={};
  for(const [path,p]of Object.entries(lock.packages)){
    if(!path)continue;
    assert.ok(/^node_modules\/(?:@[^/]+\/)?[^/]+$/.test(path),'UNEXPECTED_DEPENDENCY_PATH');
    assert.equal(p.dev,true,'UNEXPECTED_PRODUCTION_DEPENDENCY');assert.ok(!p.hasInstallScript,'INSTALL_SCRIPT_NOT_ALLOWED');
    assert.ok(p.resolved.startsWith('https://registry.npmjs.org/')&&p.integrity.startsWith('sha512-'),'UNPINNED_DEPENDENCY');
    const installed=JSON.parse(read(join(root,base,path,'package.json')));
    assert.equal(installed.version,p.version,'INSTALLED_DEPENDENCY_DRIFT');
    report.environment.development_dependencies[installed.name]=installed.version;
  }
  report.inputs_sha256=fingerprints();
  const scratch=join(root,base,'.scratch');mkdirSync(scratch,{recursive:true});
  assert.ok(lstatSync(scratch).isDirectory(),'SCRATCH_MUST_NOT_BE_A_SYMLINK');
  staged=mkdtempSync(join(scratch,'verify-'));
  for(const file of files){const dest=join(staged,file);mkdirSync(dirname(dest),{recursive:true});copyFileSync(join(root,file),dest);}
  let syntax=0;
  for(const file of files.filter(f=>f.endsWith('.mjs'))){run(['--check',file]);syntax++;}
  report.syntax={checked_modules:syntax};
  const source=read(join(staged,base,'test.mjs'));
  const names=[...source.matchAll(/^test\('([^']+)', /gm)].map(m=>m[1]);
  if(!names.length||new Set(names).size!==names.length)abort('EMPTY_OR_DUPLICATE_TEST_INVENTORY');
  report.suites={node_unit:nodeSummary(run(['--test','--test-reporter=tap',base+'test.mjs']).stdout,names.length)};
  const fixture=run([base+'validate.mjs']);
  assert.equal(fixture.stderr,'','UNEXPECTED_FIXTURE_DIAGNOSTIC');
  report.suites.fixed_fixtures=JSON.parse(fixture.stdout);
  const f=report.suites.fixed_fixtures;
  if(!f.total||f.total!==f.passed||f.total!==f.valid+f.invalid||!f.valid||!f.invalid||f.skipped)abort('INVALID_FIXTURE_SUMMARY');
  const rows=read(join(staged,base,'v0.1/cases.jsonl')).trim().split('\n').map(JSON.parse);
  const positive=rows.find(r=>r.expect==='valid'),negative=rows.find(r=>r.expect==='invalid');
  function fixtureControl(name,contents,expectedCode){
    const file=join(staged,name+'.jsonl');writeFileSync(file,contents);
    const c=run([base+'validate.mjs','--cases',file],1);
    assert.equal(c.stdout,'','CONTROL_UNEXPECTED_STDOUT');
    assert.deepEqual(JSON.parse(c.stderr),{status:'failed',code:expectedCode},'WRONG_FAILURE_REASON');
    report.runner_controls.push({name,expected_exit:1,observed_exit:c.status,detected:expectedCode});
  }
  fixtureControl('empty_cases',' \n','EMPTY_FIXTURE_SUITE');
  fixtureControl('duplicate_case_id',[positive,positive].map(v=>JSON.stringify(v)).join('\n')+'\n','DUPLICATE_CASE_ID');
  fixtureControl('valid_case_deliberately_mislabeled',JSON.stringify({...positive,expect:'invalid',error:'SCHEMA_INVALID'})+'\n','FIXTURE_EXPECTATION_MISMATCH');
  fixtureControl('invalid_case_deliberately_mislabeled',JSON.stringify({...negative,expect:'valid',error:null})+'\n','FIXTURE_EXPECTATION_MISMATCH');
  fixtureControl('malformed_fixture','{invalid synthetic json}\n','FIXTURE_PARSE_ERROR');
  fixtureControl('unknown_fixture_field',JSON.stringify({...positive,unknown:true})+'\n','FIXTURE_ENVELOPE_INVALID');
  const failure=join(staged,'intentional-failure.test.mjs');
  writeFileSync(failure,"import test from 'node:test';import assert from 'node:assert/strict';test('deliberate control',()=>assert.fail('synthetic control'));\n");
  const failed=run(['--test','--test-reporter=tap',failure],1);
  assert.throws(()=>nodeSummary(failed.stdout,1),e=>e.message==='NODE_SUITE_FAILED');
  report.runner_controls.push({name:'intentional_node_assertion',expected_exit:1,observed_exit:failed.status,detected:'NODE_SUITE_FAILED'});
  const skipped=join(staged,'intentional-skip.test.mjs');
  writeFileSync(skipped,"import test from 'node:test';test.skip('synthetic skipped control',()=>{});\n");
  const skip=run(['--test','--test-reporter=tap',skipped]);
  assert.throws(()=>nodeSummary(skip.stdout,1),e=>e.message==='NODE_SUITE_FAILED');
  report.runner_controls.push({name:'node_skip_is_not_a_pass',expected_exit:0,observed_exit:skip.status,detected:'NODE_SUITE_FAILED'});
  // Detect source edits during execution; reports are not inputs and cannot self-hash.
  assert.deepEqual(fingerprints(),report.inputs_sha256,'SOURCE_CHANGED_DURING_VALIDATION');
  for(const file of files)assert.equal(createHash('sha256').update(readFileSync(join(staged,file))).digest('hex'),report.inputs_sha256[file],'STAGED_INPUT_CHANGED');
  report.input_fingerprints_unchanged=true;
  report.status='passed';
}catch(error){
  report.status='failed';report.failure=error instanceof assert.AssertionError?(error.message.split('\n')[0]):error.message;
  process.exitCode=1;
}finally{
  if(staged)rmSync(staged,{recursive:true,force:true});
  report.finished_utc=new Date().toISOString();
  if(reportPath){
    assert.ok(lstatSync(dirname(reportPath)).isDirectory(),'REPORT_PARENT_MUST_NOT_BE_A_SYMLINK');
    if(existsSync(reportPath))assert.ok(lstatSync(reportPath).isFile(),'REPORT_MUST_NOT_BE_A_SYMLINK');
    writeFileSync(reportPath,JSON.stringify(report,null,2)+'\n');
  }
  console.log(JSON.stringify(report,null,2));
}

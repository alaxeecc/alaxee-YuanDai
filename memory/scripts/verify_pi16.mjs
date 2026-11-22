#!/usr/bin/env node
/** PI-1.6: named public get/search inputs, pinned reused dev packages, NEW owned fake PostgreSQL only. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash,randomBytes} from 'node:crypto';
import {spawn} from 'node:child_process';
const root=fileURLToPath(new URL('../',import.meta.url));
const inputs=[
  ...['package.json','package-lock.json','prepare.mjs','cluster.mjs','fixtures.mjs','sql/context_fixture.sql','sql/baseline.sql'].map(f=>'contracts/postgres/'+f),
  ...['package.json','package-lock.json','fixtures.mjs','sql/identity_fixture.sql','read-api.mjs','read-api-fixtures.mjs','read-api-test.mjs','sql/read_api_fixture.sql'].map(f=>'contracts/identity/'+f),
  ...['package.json','package-lock.json','validate.mjs','v0.1/schema.json','v0.1/operations.json'].map(f=>'contracts/memory-api/'+f),
  'scripts/verify_pi16.mjs'
];
const groups=[['contracts/postgres',{'@embedded-postgres/linux-x64':'17.11.0-beta.19',pg:'8.23.1'}],
  ['contracts/identity',{jose:'6.2.17'}],['contracts/memory-api',{ajv:'8.20.0','ajv-formats':'3.0.1'}]];
const expectedMethods=48,hash=p=>createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints=()=>Object.fromEntries(inputs.map(f=>{const p=path.join(root,f);assert(fs.lstatSync(p).isFile(),'NONREGULAR_PUBLIC_INPUT');return [f,hash(p)];}));
const report={scope:'PI-1.6 isolated controlled Memory API 0.1 get/search validation, synthetic data only',status:'running',started_utc:new Date().toISOString(),
  environment:{platform:process.platform,arch:process.arch,node:process.version},
  input_policy:'Twenty-one named public inputs; three unchanged private development-only package/lock pairs. No data/, private checkpoint, external connection/key configuration, HTTP/raw JSON entry or public listener.',
  runner_controls:[],exclusions:[
    'live Supabase Auth/login/pairing/refresh, provider compatibility, remote JWKS and production key custody',
    'HTTP/MCP wire/raw request JSON parsing, TLS/network and final network-send revocation atomicity',
    'other nine API operations, application writes, nonactive management views, Source/Evidence authorization',
    'production pool/proxy, durable/distributed cursors, resource-hard sandbox or performance/SLA certification',
    'backup/restore/deletion/retention/migration/independent governance and whole PI-1 release acceptance',
    'cloud resources/spending, existing database, real memories/private checkpoint, existing nine tools',
    'Windows/Cline/LocModel, deployment/merge'
  ]};
let staged,identity,marker,reportPath,activeChild,interrupted=false;
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>{
  interrupted=true;if(activeChild?.pid)try{process.kill(-activeChild.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')process.exitCode=1;}
});
function abort(code){throw new Error(code);}
function owned(){const s=fs.lstatSync(staged);assert(s.isDirectory()&&s.dev===identity.dev&&s.ino===identity.ino,'RUNNER_TEMP_CHANGED');assert.equal(fs.readFileSync(path.join(staged,'owned-by-this-run'),'utf8'),marker,'RUNNER_MARKER_CHANGED');}
function summary(text){
  const count=name=>{const m=[...text.matchAll(new RegExp(`^# ${name} (\\d+)$`,'gm'))];assert.equal(m.length,1,'NODE_SUMMARY_MISSING');return Number(m[0][1]);};
  return {unit:'node_read_api_test_methods_not_a_sum_of_case_variants_or_database_queries',total:count('tests'),passed:count('pass'),failed:count('fail'),cancelled:count('cancelled'),skipped:count('skipped'),todo:count('todo')};
}
function inventory(names){
  if(!names.length)abort('EMPTY_TEST_INVENTORY');
  if(new Set(names).size!==names.length||new Set(names.map(n=>n.slice(0,3))).size!==names.length)abort('DUPLICATE_TEST_INVENTORY');
  assert.deepEqual(names.map(n=>n.slice(0,3)),Array.from({length:expectedMethods},(_,i)=>'R'+String(i+1).padStart(2,'0')),'TEST_INVENTORY_DRIFT');return names;
}
function passed(text,names){
  const s=summary(text);if(!s.total||s.failed||s.cancelled||s.skipped||s.todo||s.passed!==s.total)abort('NODE_SUITE_FAILED');
  const observed=[...text.matchAll(/^ok \d+ - (R\d{2} .+)$/gm)].map(m=>m[1]);
  if(s.total!==names.length||JSON.stringify(observed)!==JSON.stringify(names))abort('METHOD_INVENTORY_MISMATCH');return {...s,methods:observed};
}
async function run(args,{expected=0}={}){
  owned();if(interrupted)abort('VERIFICATION_INTERRUPTED');
  const env={PATH:path.dirname(process.execPath)+':/usr/bin:/bin',HOME:path.join(staged,'home'),TMPDIR:staged,LANG:'C',LC_ALL:'C',TZ:'UTC',NODE_DISABLE_COMPILE_CACHE:'1'};
  const child=spawn(process.execPath,args,{cwd:staged,env,detached:true,stdio:['ignore','pipe','pipe']});activeChild=child;
  let out='',err='',fault;
  const kill=()=>{if(child.pid)try{process.kill(-child.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')fault='PROCESS_GROUP_CLEANUP_FAILED';}};
  const timer=setTimeout(()=>{fault='CHILD_TIMEOUT';kill();},90000);
  const collect=(stream,b)=>{if(stream==='out')out+=b.toString('utf8');else err+=b.toString('utf8');if(out.length+err.length>4*1024*1024){fault='CHILD_OUTPUT_BUDGET';kill();}};
  child.stdout.on('data',b=>collect('out',b));child.stderr.on('data',b=>collect('err',b));
  const result=await new Promise(resolve=>{child.once('error',()=>{fault='CHILD_SPAWN_FAILED';resolve({status:null,signal:null});});child.once('close',(status,signal)=>resolve({status,signal}));});
  clearTimeout(timer);activeChild=undefined;
  if(child.pid)try{process.kill(-child.pid,0);fault??='CHILD_LEFT_PROCESS_GROUP';kill();}catch(e){if(e.code!=='ESRCH')fault??='PROCESS_GROUP_INSPECTION_FAILED';}
  if(interrupted)abort('VERIFICATION_INTERRUPTED');if(fault)abort(fault);
  if(result.signal||result.status!==expected){process.stderr.write(out+err);abort('UNEXPECTED_CHILD_EXIT');}
  assert.equal(err,'','UNEXPECTED_CHILD_STDERR');return {...result,stdout:out};
}
function detected(name,fn,code,extra={}){assert.throws(fn,e=>e.message===code,'RUNNER_CONTROL_DID_NOT_DETECT_FAULT');report.runner_controls.push({name,detected:code,...extra});}
function metadata(text){const m=[...text.matchAll(/^# PI16_META (.+)$/gm)];assert.equal(m.length,1,'ENGINE_METADATA_MISSING');return JSON.parse(m[0][1]);}
function replaceOnce(text,old,replacement){assert.equal(text.split(old).length,2,'CONTROL_MUTATION_ANCHOR_DRIFT');return text.replace(old,replacement);}
async function mutated(changes,fn){
  const originals=[];
  try{for(const [file,change]of changes){const p=path.join(staged,file),text=fs.readFileSync(p,'utf8');originals.push([p,text]);const next=change(text);assert.notEqual(next,text,'CONTROL_MUST_CHANGE_SOURCE');fs.writeFileSync(p,next);}return await fn();}
  finally{for(const [p,text]of originals)fs.writeFileSync(p,text);}
}
function runtimeHashes(){
  const result={};
  function walk(dir){for(const name of fs.readdirSync(dir).sort()){
    const p=path.join(dir,name),s=fs.lstatSync(p);assert(!s.isSymbolicLink(),'DEPENDENCY_RUNTIME_LINK_NOT_ALLOWED');
    if(s.isDirectory())walk(p);else if(s.isFile()&&/\.(?:js|mjs|cjs|json)$/.test(name)){
      result[path.relative(root,p)]=hash(p);assert(Object.keys(result).length<=4096,'DEPENDENCY_RUNTIME_FILE_BUDGET');
    }
  }}
  for(const [base]of groups){
    const lock=JSON.parse(fs.readFileSync(path.join(root,base,'package-lock.json'),'utf8'));
    for(const relative of Object.keys(lock.packages).sort())if(relative&&relative!=='node_modules/@embedded-postgres/linux-x64')walk(path.join(root,base,relative));
  }
  assert(Object.keys(result).length>0,'DEPENDENCY_RUNTIME_EMPTY');return result;
}
try{
  for(let i=2;i<process.argv.length;i++)if(process.argv[i]==='--report'&&process.argv[i+1]&&!reportPath)reportPath=path.resolve(process.argv[++i]);else abort('USAGE_ERROR');
  if(reportPath&&reportPath!==path.join(root,'docs/verification/pi16-validation.json')){reportPath=undefined;abort('REPORT_PATH_NOT_ALLOWED');}
  assert.equal(process.platform,'linux','LINUX_X64_REQUIRED');assert.equal(process.arch,'x64','LINUX_X64_REQUIRED');assert(Number(process.versions.node.split('.')[0])>=22,'NODE_22_REQUIRED');assert(process.getuid()!==0,'NONROOT_REQUIRED');fs.accessSync(process.execPath,fs.constants.X_OK);
  for(const dir of ['scripts','contracts',...groups.flatMap(([base])=>[base,base+'/node_modules']),'contracts/postgres/sql','contracts/identity/sql','contracts/memory-api/v0.1'])assert(fs.lstatSync(path.join(root,dir)).isDirectory(),'NONREGULAR_INPUT_DIRECTORY');
  report.inputs_sha256=fingerprints();report.environment.development_dependencies={};report.environment.installed_manifests_sha256={};
  for(const [base,pins]of groups){
    const pkg=JSON.parse(fs.readFileSync(path.join(root,base,'package.json'),'utf8')),lock=JSON.parse(fs.readFileSync(path.join(root,base,'package-lock.json'),'utf8'));
    assert.equal(pkg.private,true);assert.equal(pkg.dependencies,undefined,'DEVELOPMENT_ONLY');assert.deepEqual(pkg.devDependencies,pins,'PIN_DRIFT');assert.deepEqual(lock.packages[''].devDependencies,pins,'LOCK_DRIFT');
    for(const [relative,p]of Object.entries(lock.packages))if(relative){
      assert(/^node_modules\/(?:@[^/]+\/)?[^/]+$/.test(relative),'DEPENDENCY_PATH_NOT_ALLOWED');assert.equal(p.dev,true);assert(p.resolved.startsWith('https://registry.npmjs.org/')&&p.integrity.startsWith('sha512-'),'DEPENDENCY_NOT_PINNED');
      assert.equal(Boolean(p.hasInstallScript),relative==='node_modules/@embedded-postgres/linux-x64','UNREVIEWED_INSTALL_SCRIPT');
      const file=path.join(root,base,relative,'package.json');assert(fs.lstatSync(file).isFile());const installed=JSON.parse(fs.readFileSync(file,'utf8'));
      assert.equal(installed.name,relative.slice('node_modules/'.length),'INSTALLED_PACKAGE_NAME_DRIFT');assert.equal(installed.version,p.version,'INSTALLED_DEPENDENCY_DRIFT');
      report.environment.development_dependencies[installed.name]=installed.version;report.environment.installed_manifests_sha256[base+'/'+relative+'/package.json']=hash(file);
      if(installed.name==='jose'){assert.deepEqual(installed.dependencies??{},{});assert.deepEqual(installed.scripts??{},{});assert.equal(p.integrity,'sha512-wOuK9V1yujQFH5S0ZWmLcDZN7+IKh9bUCC2ZPCf2HDlol3WWHy+PPyNjEI75FXRLMp3vDKQcupP59xhVU95hcg==');}
      if(installed.name==='@embedded-postgres/linux-x64')assert.deepEqual(installed.scripts,{start:'tsc -w',build:'tsc',lint:'eslint ./src',download:'node scripts/download.js',postinstall:'node scripts/hydrate-symlinks.js'},'VENDOR_HOOK_DRIFT');
    }
  }
  report.environment.dependency_runtime_sha256=runtimeHashes();
  const native=path.join(root,'contracts/postgres/node_modules/@embedded-postgres/linux-x64/native');report.environment.native_files_sha256={};
  for(const file of ['bin/initdb','bin/postgres','pg-symlinks.json']){assert(fs.lstatSync(path.join(native,file)).isFile());report.environment.native_files_sha256[file]=hash(path.join(native,file));}
  staged=fs.mkdtempSync('/tmp/pi16-verify-');fs.chmodSync(staged,0o700);identity=fs.lstatSync(staged);marker=randomBytes(24).toString('hex');fs.writeFileSync(path.join(staged,'owned-by-this-run'),marker,{mode:0o600,flag:'wx'});fs.mkdirSync(path.join(staged,'home'),{mode:0o700});
  for(const file of inputs){const dest=path.join(staged,file);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.copyFileSync(path.join(root,file),dest);}
  for(const [base]of groups)fs.symlinkSync(path.join(root,base,'node_modules'),path.join(staged,base,'node_modules'),'dir');
  let syntax=0;for(const file of inputs.filter(f=>f.endsWith('.mjs'))){await run(['--check',file]);syntax++;}report.syntax={checked_modules:syntax};
  const names=inventory([...fs.readFileSync(path.join(staged,'contracts/identity/read-api-test.mjs'),'utf8').matchAll(/^test\('([^']+)', /gm)].map(m=>m[1]));
  const args=['--test','--test-concurrency=1','--test-reporter=tap','contracts/identity/read-api-test.mjs'];
  const formal=await run(args);report.read_api_suite=passed(formal.stdout,names);report.database=metadata(formal.stdout);assert.equal(report.database.version,'170011');assert.equal(report.database.tcp,'');
  detected('empty_test_inventory',()=>inventory([]),'EMPTY_TEST_INVENTORY');
  detected('duplicate_method_inventory',()=>inventory([names[0],names[0]]),'DUPLICATE_TEST_INVENTORY');
  detected('wrong_expected_method_count',()=>passed(formal.stdout,[...names,'R49 nonexistent control']),'METHOD_INVENTORY_MISMATCH');
  const failure=path.join(staged,'failure-control.test.mjs');fs.writeFileSync(failure,"import test from 'node:test';import assert from 'node:assert/strict';test('synthetic intentional failure',()=>assert.fail('control'));\n");
  const failed=await run(['--test','--test-reporter=tap',failure],{expected:1});detected('intentional_node_assertion',()=>passed(failed.stdout,[]),'NODE_SUITE_FAILED',{expected_exit:1,observed_exit:failed.status});
  const skipfile=path.join(staged,'skip-control.test.mjs');fs.writeFileSync(skipfile,"import test from 'node:test';test.skip('synthetic skipped control',()=>{});\n");
  const skip=await run(['--test','--test-reporter=tap',skipfile]);detected('node_skip_is_not_a_pass',()=>passed(skip.stdout,[]),'NODE_SUITE_FAILED',{expected_exit:0,observed_exit:skip.status});
  async function negative(name,changes,required){
    const n=await mutated(changes,()=>run(args,{expected:1})),s=summary(n.stdout);
    assert.equal(s.total,expectedMethods);assert.equal(s.cancelled+s.skipped+s.todo,0);assert.deepEqual(metadata(n.stdout),report.database,'NEGATIVE_CONTROL_BOOTSTRAP_DRIFT');
    const ids=[...n.stdout.matchAll(/^not ok \d+ - (R\d{2}) /gm)].map(m=>m[1]);
    for(const id of required){assert(ids.includes(id),'NEGATIVE_CONTROL_DID_NOT_DETECT_BOUNDARY_BREACH');const block=n.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`,'m'))?.[0];assert(block?.includes("code: 'ERR_ASSERTION'"),'CONTROL_MUST_FAIL_CONTENT_ASSERTION_NOT_BOOTSTRAP');}
    detected(name,()=>passed(n.stdout,names),'NODE_SUITE_FAILED',{expected_exit:1,observed_exit:n.status,failed_method_ids:ids,required_assertion_failures:required});
  }
  await negative('signature_verification_bypass_new_entry',[
    ['contracts/identity/read-api.mjs',s=>replaceOnce(s,'const verified=await jwtVerify(token,jwks,verificationOptions);',"const verified={payload:JSON.parse(Buffer.from(token.split('.')[1],'base64url').toString('utf8'))};")]
  ],['R07']);
  await negative('disabled_cursor_identity_and_parameter_binding',[
    ['contracts/identity/read-api.mjs',s=>replaceOnce(s,'||entry.binding!==binding','')]
  ],['R15','R16','R18']);
  await negative('ignored_cursor_data_epoch',[
    ['contracts/identity/read-api.mjs',s=>replaceOnce(s,'||entry.data!==state.data','')]
  ],['R20']);
  await negative('ignored_scheduled_visibility_transition',[
    ['contracts/identity/read-api.mjs',s=>replaceOnce(s,'||entry.transition!==state.transition','')]
  ],['R31']);
  await negative('bypassed_record_exchange_validation',[
    ['contracts/identity/read-api.mjs',s=>replaceOnce(s,"if(!checked.valid)throw new Fault('INTEGRITY_ERROR');",'return; // deliberately broken TEMPORARY control')]
  ],['R47']);
  assert.deepEqual(fingerprints(),report.inputs_sha256,'SOURCE_CHANGED_DURING_VALIDATION');assert.deepEqual(runtimeHashes(),report.environment.dependency_runtime_sha256,'DEPENDENCY_RUNTIME_CHANGED_DURING_VALIDATION');
  for(const [file,digest]of Object.entries(report.environment.native_files_sha256))assert.equal(hash(path.join(native,file)),digest,'NATIVE_INPUT_CHANGED_DURING_VALIDATION');
  for(const [file,digest]of Object.entries(report.environment.installed_manifests_sha256))assert.equal(hash(path.join(root,file)),digest,'INSTALLED_MANIFEST_CHANGED');
  for(const file of inputs)assert.equal(hash(path.join(staged,file)),report.inputs_sha256[file],'STAGED_SOURCE_CHANGED');
  report.input_fingerprints_unchanged=true;report.status='passed';
}catch(e){report.status='failed';report.failure=e instanceof assert.AssertionError?e.message.split('\n')[0]:e.message;process.exitCode=1;}
finally{
  try{if(staged){owned();fs.rmSync(staged,{recursive:true});report.temporary_cluster_and_runner_cleanup='completed';}else report.temporary_cluster_and_runner_cleanup='not_started';}
  catch{report.status='failed';report.failure='TEMPORARY_CLEANUP_FAILED';process.exitCode=1;}
  report.finished_utc=new Date().toISOString();
  if(reportPath){assert(fs.lstatSync(path.dirname(reportPath)).isDirectory(),'REPORT_PARENT_NOT_REGULAR');if(fs.existsSync(reportPath))assert(fs.lstatSync(reportPath).isFile(),'REPORT_NOT_REGULAR');fs.writeFileSync(reportPath,JSON.stringify(report,null,2)+'\n');}
  console.log(JSON.stringify(report,null,2));
}

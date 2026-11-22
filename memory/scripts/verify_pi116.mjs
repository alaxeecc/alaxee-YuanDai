#!/usr/bin/env node
/** PI-1.16: actual fixed-target two-PG non-content coordination, not independent recovery/deployment. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash,randomBytes} from 'node:crypto';
import {spawn} from 'node:child_process';
const root=fileURLToPath(new URL('../',import.meta.url)),pg='contracts/postgres/',api='contracts/memory-api/';
const moduleFile=pg+'coordination/coordinator.mjs',sqlFile=pg+'coordination/local.sql',tests=pg+'coordination/test.mjs';
const inputs=[...['package.json','package-lock.json','prepare.mjs','cluster.mjs','fixtures.mjs','sql/context_fixture.sql','sql/baseline.sql',
  'idempotency/ledger.sql','idempotency/fixtures.mjs','governance/control.sql','governance/fixtures.mjs',
  'coordination/local.sql','coordination/coordinator.mjs','coordination/fixtures.mjs','coordination/test.mjs'].map(f=>pg+f),
  ...['package.json','package-lock.json','validate.mjs','v0.1/schema.json','v0.1/operations.json','raw-json/decode.mjs','raw-json/request.mjs','raw-json/fixtures.mjs','idempotency/fingerprint.mjs'].map(f=>api+f),'scripts/verify_pi116.mjs'];
const groups=[[pg,{'@embedded-postgres/linux-x64':'17.11.0-beta.19',pg:'8.23.1'}],[api,{ajv:'8.20.0','ajv-formats':'3.0.1'}]];
const ids=Array.from({length:34},(_,i)=>'T'+String(i+1).padStart(2,'0'));
const hash=p=>createHash('sha256').update(fs.readFileSync(p)).digest('hex');
const fingerprints=where=>Object.fromEntries(inputs.map(f=>{const p=path.join(where,f);assert(fs.lstatSync(p).isFile(),'NONREGULAR_PUBLIC_INPUT');return[f,hash(p)];}));
const report={scope:'PI-1.16 strict raw fingerprint -> durable control reservation -> bound local synthetic effect -> control confirmation -> paired local/control logical gate; two fresh PG processes on one host only',
  status:'running',started_utc:new Date().toISOString(),environment:{platform:process.platform,arch:process.arch,node:process.version},
  input_policy:'Twenty-five public inputs, two unchanged development package/lock pairs, existing locked manifests/JS/JSON and three native fingerprints. No install, existing DB, real data, TCP or cloud. Not a hermetic/OS sandbox or security/supply-chain audit.',
  controlled_fixture_faults:{driver_boundary_exception_points:13,modified_driver_row_projections:5,note:'T10-T15 execute real SQL/COMMIT and then control the adapter result/exception; not natural wire loss or mocked DB success. Counts are subcases, not additional test methods.'},
  runner_controls:[],exclusions:['real memory/private checkpoint/conversations/user devices/models or companion experience',
    'real Auth/session, sensitive filtering, trusted production context or request-to-scope resolver, business writes/expected-version/full no-op or HTTP/MCP integration',
    'independent failure/recovery/permission domains, external anti-rollback/current-head anchor or whole P-03 acceptance',
    'generation switch, stale target/executor fencing, cancel, pending timeout cleanup, failover, real backup/restore/crash/WAL recovery',
    'secret custody/material/cross-version continuity, cryptographic proof from an untrusted SQL caller, production retention/marker retirement/compaction',
    'atomic network delivery/revocation, acknowledgment, global/multiworker resource protection, performance/provider certification',
    'M01-M10/whole PI-1, cloud/resources/costs/Actions/Ready/merge/deploy/sync']};
let staged,identity,marker,reportPath,activeChild,interrupted=false;
for(const signal of ['SIGINT','SIGTERM'])process.on(signal,()=>{interrupted=true;if(activeChild?.pid)try{process.kill(-activeChild.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')process.exitCode=1;}});
function owned(){const s=fs.lstatSync(staged);assert(s.isDirectory()&&s.dev===identity.dev&&s.ino===identity.ino,'RUNNER_TEMP_CHANGED');assert.equal(fs.readFileSync(path.join(staged,'owned-by-this-run'),'utf8'),marker,'RUNNER_MARKER_CHANGED');}
function inventory(source){const found=[...source.matchAll(/^test\('(T\d{2}) [^']+',async\(\)=>\{/gm)].map(m=>m[1]);assert(found.length,'EMPTY_INVENTORY');assert.equal(new Set(found).size,found.length,'DUPLICATE_INVENTORY');assert.deepEqual(found,ids,'INVENTORY_DRIFT');return found;}
function summary(text,expected=ids,allowFailures=false){
  const count=name=>{const found=[...text.matchAll(new RegExp(`^# ${name} (\\d+)$`,'gm'))];assert.equal(found.length,1,'MISSING_TAP_SUMMARY');return Number(found[0][1]);};
  const s={unit:'node_two_store_actual_pg_coordination_methods',total:count('tests'),passed:count('pass'),failed:count('fail'),cancelled:count('cancelled'),skipped:count('skipped'),todo:count('todo')};
  assert.equal(s.total,expected.length,'TEST_COUNT_MISMATCH');assert.equal(s.cancelled+s.skipped+s.todo,0,'NONPASS_TESTS');assert.deepEqual([...text.matchAll(/^# Subtest: (T\d{2}) /gm)].map(m=>m[1]),expected,'DISCOVERY_MISMATCH');
  assert.equal(s.passed+s.failed,s.total,'INCOMPLETE_TESTS');if(!allowFailures)assert.equal(s.failed,0,'TEST_SUITE_FAILED');return s;
}
function metadata(text){const found=[...text.matchAll(/^# PI116_META (.+)$/gm)];assert.equal(found.length,1,'ENGINE_METADATA_MISSING');return JSON.parse(found[0][1]);}
async function run(args,expected=0){
  owned();assert(!interrupted,'VERIFICATION_INTERRUPTED');
  const env={PATH:path.dirname(process.execPath)+':/usr/bin:/bin',HOME:path.join(staged,'home'),TMPDIR:staged,LANG:'C',LC_ALL:'C',TZ:'UTC',NODE_OPTIONS:'',NODE_DISABLE_COMPILE_CACHE:'1'};
  const child=spawn(process.execPath,args,{cwd:staged,env,detached:true,stdio:['ignore','pipe','pipe']});activeChild=child;let stdout='',stderr='',fault;
  const kill=()=>{if(child.pid)try{process.kill(-child.pid,'SIGKILL');}catch(e){if(e.code!=='ESRCH')fault='PROCESS_GROUP_CLEANUP_FAILED';}};
  const timer=setTimeout(()=>{fault='CHILD_TIMEOUT';kill();},90000);
  const collect=(out,b)=>{if(out)stdout+=b.toString('utf8');else stderr+=b.toString('utf8');if(stdout.length+stderr.length>4*1024*1024){fault='CHILD_OUTPUT_BUDGET';kill();}};
  child.stdout.on('data',b=>collect(true,b));child.stderr.on('data',b=>collect(false,b));
  const result=await new Promise(resolve=>{child.once('error',()=>{fault='CHILD_SPAWN_FAILED';resolve({status:null,signal:null});});child.once('close',(status,signal)=>resolve({status,signal}));});clearTimeout(timer);activeChild=undefined;
  if(child.pid)try{process.kill(-child.pid,0);fault??='CHILD_LEFT_PROCESS_GROUP';kill();}catch(e){if(e.code!=='ESRCH')fault??='PROCESS_GROUP_INSPECTION_FAILED';}
  assert(!interrupted,'VERIFICATION_INTERRUPTED');assert.equal(fault,undefined,fault);if(result.signal||result.status!==expected)process.stderr.write(stdout+stderr);
  assert.equal(result.signal,null,'CHILD_SIGNAL');assert.equal(result.status,expected,'CHILD_EXIT_MISMATCH');assert.equal(stderr,'','UNEXPECTED_CHILD_STDERR');return{...result,stdout};
}
function replaceOnce(text,from,to){assert.equal(text.split(from).length,2,'MUTATION_ANCHOR_DRIFT');return text.replace(from,to);}
async function mutated(file,change,fn){owned();assert([moduleFile,sqlFile].includes(file));const p=path.join(staged,file),original=fs.readFileSync(p,'utf8'),next=change(original);assert.notEqual(original,next);try{fs.writeFileSync(p,next);return await fn();}finally{owned();fs.writeFileSync(p,original);}}
const installedPaths=[];
function runtimeHashes(){const result={};function walk(dir){for(const name of fs.readdirSync(dir).sort()){const p=path.join(dir,name),s=fs.lstatSync(p);assert(!s.isSymbolicLink(),'DEPENDENCY_RUNTIME_LINK');if(s.isDirectory())walk(p);else if(s.isFile()&&/\.(?:js|mjs|cjs|json)$/.test(name)){result[path.relative(root,p)]=hash(p);assert(Object.keys(result).length<=4096,'DEPENDENCY_FILE_BUDGET');}}}for(const f of installedPaths)if(!f.includes('/@embedded-postgres/linux-x64/'))walk(path.dirname(path.join(root,f)));assert(Object.keys(result).length,'DEPENDENCY_RUNTIME_EMPTY');return result;}
try{
  if(process.argv.length===4&&process.argv[2]==='--report'){assert.equal(path.resolve(process.argv[3]),path.join(root,'docs/verification/pi116-validation.json'),'REPORT_PATH_NOT_ALLOWED');reportPath=path.resolve(process.argv[3]);}else assert.equal(process.argv.length,2,'USAGE_ERROR');
  assert.equal(process.platform,'linux');assert.equal(process.arch,'x64');assert(Number(process.versions.node.split('.')[0])>=22);assert(process.getuid()!==0,'NONROOT_REQUIRED');fs.accessSync(process.execPath,fs.constants.X_OK);
  for(const dir of ['scripts','contracts',...groups.flatMap(([base])=>[base,base+'node_modules']),pg+'sql',pg+'idempotency',pg+'governance',pg+'coordination',api+'v0.1',api+'raw-json',api+'idempotency'])assert(fs.lstatSync(path.join(root,dir)).isDirectory(),'NONREGULAR_INPUT_DIRECTORY');
  assert.equal(inputs.length,25);report.inputs_sha256=fingerprints(root);report.environment.existing_development_dependencies={};report.environment.installed_manifests_sha256={};
  for(const[base,pins]of groups){const pkg=JSON.parse(fs.readFileSync(path.join(root,base,'package.json'),'utf8')),lock=JSON.parse(fs.readFileSync(path.join(root,base,'package-lock.json'),'utf8'));assert.equal(pkg.private,true);assert.equal(pkg.dependencies,undefined);assert.deepEqual(pkg.devDependencies,pins);assert.deepEqual(lock.packages[''].devDependencies,pins);
    for(const[relative,spec]of Object.entries(lock.packages))if(relative){assert.match(relative,/^node_modules\/(?:@[^/]+\/)?[^/]+$/);assert.equal(spec.dev,true);assert(spec.resolved.startsWith('https://registry.npmjs.org/')&&spec.integrity.startsWith('sha512-'));assert.equal(Boolean(spec.hasInstallScript),relative==='node_modules/@embedded-postgres/linux-x64','UNREVIEWED_INSTALL_SCRIPT');
      const f=base+relative+'/package.json';assert(fs.lstatSync(path.join(root,f)).isFile());const installed=JSON.parse(fs.readFileSync(path.join(root,f),'utf8'));assert.equal(installed.name,relative.slice('node_modules/'.length));assert.equal(installed.version,spec.version);installedPaths.push(f);report.environment.existing_development_dependencies[installed.name]=installed.version;report.environment.installed_manifests_sha256[f]=hash(path.join(root,f));
      if(installed.name==='@embedded-postgres/linux-x64')assert.deepEqual(installed.scripts,{start:'tsc -w',build:'tsc',lint:'eslint ./src',download:'node scripts/download.js',postinstall:'node scripts/hydrate-symlinks.js'});
    }
  }
  assert.equal(installedPaths.length,21);report.environment.dependency_runtime_sha256=runtimeHashes();const native=path.join(root,pg,'node_modules/@embedded-postgres/linux-x64/native');report.environment.native_files_sha256={};for(const f of ['bin/initdb','bin/postgres','pg-symlinks.json']){assert(fs.lstatSync(path.join(native,f)).isFile());report.environment.native_files_sha256[f]=hash(path.join(native,f));}
  staged=fs.mkdtempSync('/tmp/pi116-verify-');fs.chmodSync(staged,0o700);identity=fs.lstatSync(staged);marker=randomBytes(24).toString('hex');fs.writeFileSync(path.join(staged,'owned-by-this-run'),marker,{mode:0o600,flag:'wx'});fs.mkdirSync(path.join(staged,'home'),{mode:0o700});
  for(const f of inputs){const dest=path.join(staged,f);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.copyFileSync(path.join(root,f),dest);}for(const[base]of groups)fs.symlinkSync(path.join(root,base,'node_modules'),path.join(staged,base,'node_modules'),'dir');
  const syntax=inputs.filter(f=>f.endsWith('.mjs'));for(const f of syntax)await run(['--check',f]);report.syntax={checked_modules:syntax.length};const source=fs.readFileSync(path.join(staged,tests),'utf8');inventory(source);
  const args=['--test','--test-concurrency=1','--test-reporter=tap',tests],formal=await run(args);report.suite=summary(formal.stdout);report.database=metadata(formal.stdout);
  for(const side of ['local','control']){assert.equal(report.database[side].version,'170011');assert.equal(report.database[side].tcp,'');assert.equal(report.database[side].fsync,'on');assert.equal(report.database[side].sync,'on');}
  async function tiny(name,contents,expectedExit,expectedError,expectedIds=ids){const f=name+'.test.mjs';fs.writeFileSync(path.join(staged,f),contents);const child=await run(['--test','--test-reporter=tap',f],expectedExit);assert.throws(()=>summary(child.stdout,expectedIds),e=>e instanceof assert.AssertionError&&e.message.includes(expectedError));report.runner_controls.push({name,kind:'actual_node_process',observed_exit:child.status,detected:expectedError});}
  await tiny('empty_test_discovery','',0,'TEST_COUNT_MISMATCH');assert.throws(()=>inventory(source+"\ntest('T01 duplicate method',async()=>{});\n"),e=>e.message.includes('DUPLICATE_INVENTORY'));report.runner_controls.push({name:'duplicate_literal_inventory',kind:'inventory_check_only',detected:'DUPLICATE_INVENTORY'});
  await tiny('unexpected_test_count',"import test from 'node:test';test('synthetic one',()=>{});\n",0,'TEST_COUNT_MISMATCH');await tiny('failed_assertion_is_not_pass',"import test from 'node:test';import assert from 'node:assert/strict';test('T01 synthetic fail',()=>assert.fail());\n",1,'TEST_SUITE_FAILED',['T01']);await tiny('skip_is_not_pass',"import test from 'node:test';test.skip('T01 synthetic skip',()=>{});\n",0,'NONPASS_TESTS',['T01']);
  async function negative(name,file,change,required){const child=await mutated(file,change,()=>run(args,1)),s=summary(child.stdout,ids,true);assert(s.failed>0,'MUTATION_SURVIVED');assert.deepEqual(metadata(child.stdout),report.database,'MUTATION_ENGINE_DRIFT');const failedIds=[...child.stdout.matchAll(/^not ok \d+ - (T\d{2}) /gm)].map(m=>m[1]);for(const id of required){const block=child.stdout.match(new RegExp(`^not ok \\d+ - ${id} [\\s\\S]*?(?=^# Subtest:|^1\\.\\.)`,'m'))?.[0];assert(block?.includes("code: 'ERR_ASSERTION'"),'EXPECTED_CONTENT_ASSERTION_MISSING');}report.runner_controls.push({name,kind:'temporary_source_mutation_actual_two_pg',observed_exit:child.status,failed_methods:s.failed,failed_method_ids:failedIds,required_assertion_failures:required});}
  const confirmBlock=`        await transaction(connect_control,binding,async c=>{
          const row=one(await c.query(confirmSql,[...tuple,r.control_seq,r.reservation_id,local.commit_digest]),reservationNames);
          if(row.disposition!=='CONFIRMED_LOCAL'||row.generation!==g||row.control_seq!==r.control_seq||row.reservation_id!==r.reservation_id||row.commit_digest!==local.commit_digest)stop('INTEGRITY_ERROR');
        });`;
  const pairedBlock=`        await transaction(connect_local,binding,async c=>{
          const latest=await readLocal(c,true);
          if(latest.effect_id!==local.effect_id||latest.effect_version!==local.effect_version||latest.commit_digest!==local.commit_digest)stop('INTEGRITY_ERROR');
          await transaction(connect_control,binding,async control=>{
            const row=one(await control.query(matchSql,[fp.owner_id,fp.actor_id,fp.operation,scope,g,latest.head_seq,latest.head_digest]),['matches']);
            if(row.matches!==true)stop('UNAVAILABLE');
          });
        });`;
  await negative('omit_control_confirmation',moduleFile,s=>replaceOnce(s,confirmBlock,''),['T02']);
  await negative('omit_final_paired_gate',moduleFile,s=>replaceOnce(s,pairedBlock,''),['T16','T21','T34']);
  await negative('revert_to_control_only_cached_local_gate',moduleFile,s=>replaceOnce(s,pairedBlock,`        await transaction(connect_control,binding,async c=>{
          const row=one(await c.query(matchSql,[fp.owner_id,fp.actor_id,fp.operation,scope,g,local.head_seq,local.head_digest]),['matches']);
          if(row.matches!==true)stop('UNAVAILABLE');
        });`),['T21','T33','T34']);
  await negative('omit_actual_commit',moduleFile,s=>replaceOnce(s,"const value=await fn(c),end=await c.query('COMMIT');","const value=await fn(c),end={command:'COMMIT'};"),['T02','T28']);
  await negative('confirm_before_local_commit',moduleFile,s=>replaceOnce(s,"const local=await transaction(connect_local,binding,c=>readLocal(c,r.disposition==='CONFIRMED_LOCAL'));",`const local=await transaction(connect_local,binding,async c=>{
          const row=await readLocal(c,r.disposition==='CONFIRMED_LOCAL');
          await transaction(connect_control,binding,control=>control.query(confirmSql,[...tuple,r.control_seq,r.reservation_id,row.commit_digest]));
          return row;
        });`),['T11','T28']);
  await negative('allow_new_local_execution_for_confirmed_control_retry',moduleFile,s=>replaceOnce(s,"c=>readLocal(c,r.disposition==='CONFIRMED_LOCAL')",'c=>readLocal(c,false)'),['T23']);
  await negative('allow_new_local_execution_at_final_gate',moduleFile,s=>replaceOnce(s,'const latest=await readLocal(c,true);','const latest=await readLocal(c,false);'),['T34']);
  await negative('omit_independent_result_digest_check',moduleFile,s=>replaceOnce(s,'||row.commit_digest!==digest(fp,scope,r,row)',''),['T14']);
  await negative('disable_new_local_rls',sqlFile,s=>replaceOnce(s,"EXECUTE format('ALTER TABLE pi116_core.%I ENABLE ROW LEVEL SECURITY',n);","EXECUTE format('ALTER TABLE pi116_core.%I DISABLE ROW LEVEL SECURITY',n);"),['T27']);
  await negative('omit_bound_result_digest_mirror',sqlFile,s=>replaceOnce(s,
    'b.commit_digest IS DISTINCT FROM pi116_private.result_digest(b.owner_id,b.actor_id,b.operation,b.fingerprint_contract,b.api_version,b.key_version,\n        b.key_digest,b.request_digest,b.scope_id,b.generation,b.control_seq,b.reservation_id,b.effect_id,b.effect_version)','false'),['T27']);
  await negative('omit_latest_local_head_digest_mirror',sqlFile,s=>replaceOnce(s,'IF latest IS DISTINCT FROM h.commit_digest THEN','IF false THEN'),['T27']);
  await negative('ignore_failed_live_head_match',moduleFile,s=>replaceOnce(s,"if(row.matches!==true)stop('UNAVAILABLE');",''),['T16']);
  assert.equal(report.runner_controls.length,17,'CONTROL_INVENTORY_DRIFT');assert.deepEqual(fingerprints(root),report.inputs_sha256,'SOURCE_CHANGED_DURING_VALIDATION');assert.deepEqual(fingerprints(staged),report.inputs_sha256,'STAGED_INPUT_CHANGED');assert.deepEqual(runtimeHashes(),report.environment.dependency_runtime_sha256,'DEPENDENCY_RUNTIME_CHANGED');for(const[f,d]of Object.entries(report.environment.native_files_sha256))assert.equal(hash(path.join(native,f)),d,'NATIVE_INPUT_CHANGED');for(const[f,d]of Object.entries(report.environment.installed_manifests_sha256))assert.equal(hash(path.join(root,f)),d,'INSTALLED_MANIFEST_CHANGED');report.input_fingerprints_unchanged=true;report.status='passed';
}catch(e){report.status='failed';report.failure=e instanceof assert.AssertionError?e.message.split('\n')[0]:'VALIDATION_RUNNER_ERROR';process.exitCode=1;}
finally{try{if(staged){owned();fs.rmSync(staged,{recursive:true});report.temporary_clusters_and_runner_cleanup='completed';}else report.temporary_clusters_and_runner_cleanup='not_started';}catch{report.status='failed';report.failure='TEMPORARY_CLEANUP_FAILED';process.exitCode=1;}report.finished_utc=new Date().toISOString();if(reportPath){assert(fs.lstatSync(path.dirname(reportPath)).isDirectory(),'REPORT_PARENT_LINK_NOT_ALLOWED');if(fs.existsSync(reportPath))assert(fs.lstatSync(reportPath).isFile(),'REPORT_LINK_NOT_ALLOWED');fs.writeFileSync(reportPath,JSON.stringify(report,null,2)+'\n');}console.log(JSON.stringify(report,null,2));}

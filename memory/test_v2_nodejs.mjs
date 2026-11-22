/**
 * PI-0.1 V2.0 验收标准测试 - Node.js 版本
 *
 * 测试覆盖：
 * - A11: trimString
 * - A7: 错误代码常量
 * - A8/A9/A44: binary64Compare
 * - A33: _resolveRequestParams
 * - A17: _isPlainObject
 */
import { trimString, NUMERIC_CONTRACT, RECORD_SCHEMA, INVALID_PARAMS, binary64Compare, _resolveRequestParams, _isPlainObject, handleRequest, TOOLS, createTools, readJsonl, _reader, FileDecodeError, FileReadError, posix } from './mcp/server.mjs';
import * as serverModule from './mcp/server.mjs';
import { readFileSync, writeFileSync, appendFileSync, existsSync, mkdirSync, symlinkSync, mkdtempSync, rmSync } from 'node:fs';
import assert from 'node:assert/strict';
import { join, dirname, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';

let passed = 0;
let failed = 0;
let skipped = 0;
const tempRoots = new Set();
process.on('exit', () => { for (const dir of tempRoots) rmSync(dir, { recursive: true, force: true }); });
function toolsForMemoryDir(dir) { return createTools({ dataDir: dirname(dir) }); }
const requestRoot = createTempMemoryDir();
mkdirSync(join(requestRoot, 'memory'));
const requestTools = createTools({ dataDir: requestRoot });
const handleTestRequest = req => handleRequest(req, requestTools);

function assertEqual(actual, expected, msg) {
  try { assert.deepStrictEqual(actual, expected); passed++; }
  catch (error) { console.error('FAIL: ' + msg, error.message); failed++; }
}

function assertTrue(value, msg) {
  if (value) { passed++; } else { console.error('FAIL: ' + msg); failed++; }
}

function assertFalse(value, msg) {
  if (!value) { passed++; } else { console.error('FAIL: ' + msg); failed++; }
}

console.log('Test A11: trimString');
assertEqual(trimString('  hello  '), 'hello', 'basic trim');
assertEqual(trimString(''), '', 'empty string');
assertEqual(trimString('hello'), 'hello', 'no whitespace');

console.log('Test A7: Error Codes');
assertEqual(NUMERIC_CONTRACT, 'NUMERIC_CONTRACT', 'NUMERIC_CONTRACT');
assertEqual(RECORD_SCHEMA, 'RECORD_SCHEMA', 'RECORD_SCHEMA');
assertEqual(INVALID_PARAMS, 'INVALID_PARAMS', 'INVALID_PARAMS');

console.log('Test A8/A9/A44: binary64Compare');
assertEqual(binary64Compare(1.0, 1.0).status, 'EQUAL', 'equal');
assertEqual(binary64Compare(1.0, 2.0).status, 'LESS', 'less');
assertEqual(binary64Compare(2.0, 1.0).status, 'GREATER', 'greater');
assertEqual(binary64Compare(NaN, 1.0).status, 'ERROR_NAN', 'NaN handling');
assertEqual(binary64Compare(-0.0, 0.0).status, 'EQUAL', 'negative zero');
assertEqual(binary64Compare(1.8e308, 1.0).status, 'ERROR_OVERFLOW', 'overflow');
assertEqual(binary64Compare(1e100, 1e100).status, 'EQUAL', 'large equal');

console.log('Test A33: _resolveRequestParams');
let [method, args] = _resolveRequestParams({method: 'memory_search', params: {query: 'test'}});
assertEqual(method, 'memory_search', 'flat method');
assertEqual(args, {query: 'test'}, 'flat args');

[method, args] = _resolveRequestParams({method: 'memory_get', params: {tool_call: {arguments: {fact_id: 'test123'}}}});
assertEqual(method, 'memory_get', 'nested method');
assertEqual(args, {fact_id: 'test123'}, 'nested args');

// A33: parameters 不再是候选键，只测试 arguments 候选
[method, args] = _resolveRequestParams({method: 'memory_search', params: {tool_call: {arguments: {fact_id: 'test'}}}});
assertEqual(method, 'memory_search', 'tool_call.arguments method');
assertEqual(args, {fact_id: 'test'}, 'tool_call.arguments args');

[method, args] = _resolveRequestParams({method: 'memory_search'});
assertEqual(method, 'memory_search', 'missing args method');
assertEqual(args, {}, 'missing args');

[method, args] = _resolveRequestParams(null);
assertEqual(method, '', 'none method');
assertEqual(args, {}, 'none args');

console.log('Test A17: _isPlainObject');
assertTrue(_isPlainObject({key: 'value'}), 'plain object true');
assertFalse(_isPlainObject([1, 2, 3]), 'array false');
assertFalse(_isPlainObject(null), 'null false');
assertFalse(_isPlainObject('hello'), 'string false');
assertTrue(_isPlainObject({}), 'empty object true');

// ====== A19: Full recursive duplicate scan ======
console.log('\nTest A19: Full recursive duplicate scan');
// Exercise deduplication itself, not a regex over the implementation source.
const dedupRoot = createTempMemoryDir();
const dedupMemory = join(dedupRoot, 'memory');
mkdirSync(dedupMemory);
writeJsonlTestRecord(join(dedupMemory, 'a_duplicate.jsonl'), { fact_id: 'scan-all' });
writeJsonlTestRecord(join(dedupMemory, 'z_after.jsonl'), { fact_id: 'other' });
const dedupReads = [];
const beforeDedupReader = _reader.readFileSync;
_reader.readFileSync = (path, ...args) => { dedupReads.push(path); return beforeDedupReader(path, ...args); };
try {
  const result = toolsForMemoryDir(dedupMemory).memory_record({ fact_id: 'scan-all', entity_id: 'e', name: 'n', value: 0 });
  assertEqual(result.status, 'duplicate', 'dedup returns duplicate');
  assertEqual(dedupReads, [join(dedupMemory, 'a_duplicate.jsonl'), join(dedupMemory, 'z_after.jsonl')], 'dedup reads every file in order');
  assertFalse(existsSync(join(dedupMemory, 'facts.jsonl')), 'dedup does not write');
} finally { _reader.readFileSync = beforeDedupReader; }

// ====== A33: Strict parameter priority ======
console.log('\nTest A33: Strict parameter priority');

let hrResult = handleTestRequest({method: 'memory_search', params: {arguments: null}});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params.arguments = null');

hrResult = handleTestRequest({method: 'memory_search', params: {arguments: [1, 2, 3]}});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params.arguments = array');

hrResult = handleTestRequest({method: 'memory_get', params: {tool_call: {arguments: null}}});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params.tool_call.arguments = null');

hrResult = handleTestRequest({method: 'memory_get', params: {tool_call: {arguments: []}}});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params.tool_call.arguments = array');

// A33: params.tool_call.parameters 不再是候选键，不应被使用

hrResult = handleTestRequest({method: 'memory_search', params: {query: 'test'}});
assertTrue(hrResult.result !== undefined, 'flat params fallback should work');

hrResult = handleTestRequest({method: 'memory_search', arguments: null});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'req.arguments = null');

hrResult = handleTestRequest({method: 'memory_search', arguments: 'hello'});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'req.arguments = string');
// A33: params 存在性检查 — 扁平格式 fallback 正确验证
console.log('\nTest A33: params existence check (flat fallback)');

// params 字段缺失 + 无其他候选 → 返回 {}
[method, args] = _resolveRequestParams({method: 'memory_search'});
assertEqual(args, {}, 'params missing + no other candidate → {}');

// params 为 null → INVALID_PARAMS（不是 {}）
hrResult = handleTestRequest({method: 'memory_search', params: null});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params=null → INVALID_PARAMS');

// params 为数组 → INVALID_PARAMS（不是 {}）
hrResult = handleTestRequest({method: 'memory_search', params: [1, 2, 3]});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params=array → INVALID_PARAMS');

// params 为普通对象 → 返回 params 本身
[method, args] = _resolveRequestParams({method: 'memory_search', params: {foo: 'bar'}});
assertTrue(args.foo === 'bar', 'params plain object → return params');

// params 为 Date → INVALID_PARAMS
hrResult = handleTestRequest({method: 'memory_search', params: new Date()});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params=Date → INVALID_PARAMS');

// params 为 Map → INVALID_PARAMS
hrResult = handleTestRequest({method: 'memory_search', params: new Map()});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params=Map → INVALID_PARAMS');

// params 为 Set → INVALID_PARAMS
hrResult = handleTestRequest({method: 'memory_search', params: new Set()});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params=Set → INVALID_PARAMS');

// ====== A19: Full recursive duplicate scan (runtime temp-dir tests) ======
console.log('\nTest A19: Full recursive duplicate scan (runtime)');

function a19assertEqual(actual, expected, msg) {
  assertEqual(actual, expected, 'A19 ' + msg);
}

function createTempDir() {
  const dir = mkdtempSync(join(tmpdir(), 'pi-a19-test-'));
  tempRoots.add(dir);
  return dir;
}

function writeJsonlTestRecord(path, record) {
  appendFileSync(path, JSON.stringify(record, null, 2) + '\n', 'utf-8');
}

// Test 1: scanJsonlFiles finds files in deeply nested directories
console.log('  A19.1: Deep nested directory scan');
let testDir = createTempDir();
let deepDir = join(testDir, 'level1', 'level2', 'level3');
mkdirSync(deepDir, { recursive: true });
writeJsonlTestRecord(join(deepDir, 'nested.jsonl'), { fact_id: 'deep-fact', name: 'deep' });
let files = serverModule.scanJsonlFiles(testDir);
let foundDeep = files.some(f => f.includes('nested.jsonl'));
a19assertEqual(foundDeep, true, 'scan finds files in deep nested dirs');

// Test 2: scanJsonlFiles finds files in hidden directories
console.log('  A19.2: Hidden directory scan');
testDir = createTempDir();
let hiddenDir = join(testDir, '.hidden_subdir');
mkdirSync(hiddenDir, { recursive: true });
writeJsonlTestRecord(join(hiddenDir, 'hidden.jsonl'), { fact_id: 'hidden-fact', name: 'hidden' });
files = serverModule.scanJsonlFiles(testDir);
let foundHidden = files.some(f => f.includes('hidden.jsonl'));
a19assertEqual(foundHidden, true, 'scan finds files in hidden dirs');

// Test 3: scanJsonlFiles skips symlinks (file level)
console.log('  A19.3: Symbolic links not followed');
testDir = createTempDir();
let externalDir = join(testDir, 'external');
mkdirSync(externalDir, { recursive: true });
writeJsonlTestRecord(join(externalDir, 'external.jsonl'), { fact_id: 'sym-fact', name: 'external' });
let linkDir = join(testDir, 'memory');
mkdirSync(linkDir, { recursive: true });
let linkCreated = false;
try {
  symlinkSync(join(externalDir, 'external.jsonl'), join(linkDir, 'link.jsonl'));
  linkCreated = true;
} catch (e) {
  if (!['EPERM', 'EACCES', 'ENOSYS', 'ERR_ACCESS_DENIED'].includes(e.code)) throw e;
  console.log('  SKIPPED (not passed): ' + e.message);
  skipped++;
}
if (linkCreated) {
  // Only creation can be skipped; scanner/production failures must fail the run.
  files = serverModule.scanJsonlFiles(testDir);
  let foundLink = files.some(f => f.includes('link.jsonl'));
  a19assertEqual(foundLink, false, 'symlink files not followed');
}

// Test 4: scanJsonlFiles case-sensitive extension filter
console.log('  A19.4: Only .jsonl scanned (case-sensitive)');
testDir = createTempDir();
let subDir = join(testDir, 'sub');
mkdirSync(subDir, { recursive: true });
writeJsonlTestRecord(join(subDir, 'upper.JSONL'), { fact_id: 'skip-upper', name: 'x' });
writeJsonlTestRecord(join(subDir, 'no_ext.json'), { fact_id: 'skip-json', name: 'x' });
writeJsonlTestRecord(join(subDir, 'valid.jsonl'), { fact_id: 'valid-fact', name: 'x' });
files = serverModule.scanJsonlFiles(testDir);
let foundUpper = files.some(f => f.includes('upper.JSONL'));
let foundJson = files.some(f => f.includes('no_ext.json'));
let foundValid = files.some(f => f.includes('valid.jsonl'));
a19assertEqual(foundUpper, false, '.JSONL not scanned');
a19assertEqual(foundJson, false, '.json not scanned');
a19assertEqual(foundValid, true, '.jsonl scanned');
// ====== binary64_compare not in TOOLS ======
console.log('\nTest binary64_compare removal from TOOLS');
assertFalse(Object.hasOwn(TOOLS, 'binary64Compare'), 'binary64Compare not in TOOLS');

let b64Result = binary64Compare(1.0, 2.0);
assertEqual(b64Result.status, 'LESS', 'binary64Compare still callable');

// ====== A19: memory_record 集成测试（使用临时 MEMORY_DIR） ======
console.log('\nTest A19: memory_record integration tests (temp dir)');

function createTempMemoryDir() {
  const dir = mkdtempSync(join(tmpdir(), 'pi-a19-ir-'));
  tempRoots.add(dir);
  return dir;
}

// IR.1: 深层目录中存在 duplicate，不重复写入
console.log('  A19 IR.1: Deep duplicate — no write');
let irDir1 = createTempMemoryDir();
let irMemDir1 = join(irDir1, 'memory');
mkdirSync(irMemDir1, { recursive: true });
let irDeepDir = join(irMemDir1, 'level1', 'level2', 'level3');
mkdirSync(irDeepDir, { recursive: true });
writeJsonlTestRecord(join(irDeepDir, 'nested.jsonl'), { fact_id: 'ir-deep-no-write', name: 'deep' });
let irResult1 = toolsForMemoryDir(irMemDir1).memory_record({ fact_id: 'ir-deep-no-write', entity_id: 'e1', name: 'dup', value: 1 });
assertEqual(irResult1.status, 'duplicate', 'IR.1 duplicate status');
assertEqual(irResult1.fact_id, 'ir-deep-no-write', 'IR.1 duplicate fact_id');
let irFactsFile1 = join(irMemDir1, 'facts.jsonl');
assertFalse(existsSync(irFactsFile1), 'IR.1 no new file written');

// IR.2: FILE_DECODE_ERROR 传播
console.log('  A19 IR.2: FILE_DECODE_ERROR propagation');
let irDir2 = createTempMemoryDir();
let irMemDir2 = join(irDir2, 'memory');
mkdirSync(irMemDir2, { recursive: true });
let irDupDir2 = join(irMemDir2, 'dir1');
mkdirSync(irDupDir2, { recursive: true });
writeJsonlTestRecord(join(irDupDir2, 'dup.jsonl'), { fact_id: 'ir-fde-fact', name: 'dup' });
// 使用 reader 注入触发 FileDecodeError（按路径匹配，不依赖 enc 参数）
let irOkDir2 = join(irMemDir2, 'dir2');
mkdirSync(irOkDir2, { recursive: true });
writeJsonlTestRecord(join(irOkDir2, 'ok.jsonl'), { fact_id: 'ir-ok', name: 'ok' });
let origReaderReadFile = _reader.readFileSync;
_reader.readFileSync = (path, enc) => {
  if (path.includes('dir2')) {
    throw new FileDecodeError('mocked decode error');
  }
  return origReaderReadFile(path, enc);
};
let irThrew2 = false;
try {
  toolsForMemoryDir(irMemDir2).memory_record({ fact_id: 'ir-fde-fact', entity_id: 'e1', name: 'new', value: 1 });
} catch (e) {
  irThrew2 = true;
  assertTrue(e.message.includes('FILE_DECODE_ERROR'), 'IR.2 FILE_DECODE_ERROR in message');
}
assertTrue(irThrew2, 'IR.2 threw error not returned duplicate');
_reader.readFileSync = origReaderReadFile;

// IR.3: FILE_DECODE_ERROR 不被 duplicate 抑制
console.log('  A19 IR.3: FILE_DECODE_ERROR not suppressed by duplicate');
let irDir3 = createTempMemoryDir();
let irMemDir3 = join(irDir3, 'memory');
mkdirSync(irMemDir3, { recursive: true });
let irDupDir3 = join(irMemDir3, 'dir1');
mkdirSync(irDupDir3, { recursive: true });
writeJsonlTestRecord(join(irDupDir3, 'dup.jsonl'), { fact_id: 'ir-fde2-fact', name: 'dup' });
let irOkDir3 = join(irMemDir3, 'dir2');
mkdirSync(irOkDir3, { recursive: true });
writeJsonlTestRecord(join(irOkDir3, 'ok.jsonl'), { fact_id: 'ir-ok2', name: 'ok' });
_reader.readFileSync = (path, enc) => {
  if (path.includes('dir2')) {
    throw new FileDecodeError('mocked decode error');
  }
  return origReaderReadFile(path, enc);
};
let irThrew3 = false;
try {
  toolsForMemoryDir(irMemDir3).memory_record({ fact_id: 'ir-fde2-fact', entity_id: 'e1', name: 'new', value: 1 });
} catch (e) {
  irThrew3 = true;
  assertTrue(e.message.includes('FILE_DECODE_ERROR'), 'IR.3 FILE_DECODE_ERROR in message');
}
assertTrue(irThrew3, 'IR.3 threw error not returned duplicate');
_reader.readFileSync = origReaderReadFile;

// IR.4: NUMERIC_CONTRACT 传播
console.log('  A19 IR.4: NUMERIC_CONTRACT propagation');
let irDir4 = createTempMemoryDir();
let irMemDir4 = join(irDir4, 'memory');
mkdirSync(irMemDir4, { recursive: true });
let irDupDir4 = join(irMemDir4, 'dir1');
mkdirSync(irDupDir4, { recursive: true });
writeJsonlTestRecord(join(irDupDir4, 'dup.jsonl'), { fact_id: 'ir-nc-fact', name: 'dup' });
let irNcDir4 = join(irMemDir4, 'dir2');
mkdirSync(irNcDir4, { recursive: true });
writeFileSync(join(irNcDir4, 'nc.jsonl'), '{"nan": NaN}', 'utf-8');
let irThrew4 = false;
try {
  toolsForMemoryDir(irMemDir4).memory_record({ fact_id: 'ir-nc-fact', entity_id: 'e1', name: 'new', value: 1 });
} catch (e) {
  irThrew4 = true;
  assertTrue(e.message.includes('NUMERIC_CONTRACT'), 'IR.4 NUMERIC_CONTRACT in message');
}
assertTrue(irThrew4, 'IR.4 threw error not returned duplicate');

// IR.5: 无重复时正常写入
console.log('  A19 IR.5: Normal write when no duplicate');
let irDir5 = createTempMemoryDir();
let irMemDir5 = join(irDir5, 'memory');
mkdirSync(irMemDir5, { recursive: true });
let irResult5 = toolsForMemoryDir(irMemDir5).memory_record({ fact_id: 'ir-fresh-write', entity_id: 'e1', name: 'integration', value: 100 });
assertEqual(irResult5.status, 'ok', 'IR.5 write status');
assertEqual(irResult5.fact_id, 'ir-fresh-write', 'IR.5 write fact_id');
let irFactsFile5 = join(irMemDir5, 'facts.jsonl');
assertTrue(existsSync(irFactsFile5), 'IR.5 facts.jsonl exists');
let irContent = readFileSync(irFactsFile5, 'utf-8').trim();
let irRec = JSON.parse(irContent);
assertEqual(irRec.fact_id, 'ir-fresh-write', 'IR.5 record fact_id');
assertEqual(irRec.value, 100, 'IR.5 record value');
assertEqual(typeof irRec.first_recorded, 'string', 'IR.5 has first_recorded');
assertEqual(typeof irRec.last_verified, 'string', 'IR.5 has last_verified');

// Unicode SFS 排序一致性：Node.js posix.join + 码点排序 vs Python as_posix + sorted()
console.log('  A19 IR.SFS: Unicode SFS Sorting Consistency');
// posix.join 产生 forward slash（跨平台一致）
assertEqual(posix.join('a', 'z'), 'a/z', 'posix.join uses / separator');
// ASCII 排序
assertTrue(posix.join('a', 'z') < posix.join('b', 'a'), 'ASCII path ordering: a/z < b/a');
// Build real paths and exercise the production recursive scanner.
const unicodeRoot = createTempDir();
const unicodeNames = ['memory/abc/test.jsonl', 'memory\u{E000}\u{E001}/test.jsonl', 'memory\u{10000}/test.jsonl'];
for (const name of [...unicodeNames].reverse()) {
  const path = join(unicodeRoot, name);
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, '{}');
}
assertEqual(serverModule.scanJsonlFiles(unicodeRoot), unicodeNames, 'actual scanner uses Unicode codepoint path order');
assertTrue(serverModule.scanJsonlFiles(unicodeRoot).every(name => name.endsWith('/test.jsonl')), 'actual nested paths use POSIX separators');

// IR.6: memory_get 原有提前返回行为
console.log('  A19 IR.6: memory_get early return behavior');
let irDir6 = createTempMemoryDir();
let irMemDir6 = join(irDir6, 'memory');
mkdirSync(irMemDir6, { recursive: true });
let irResult6a = toolsForMemoryDir(irMemDir6).memory_get('nonexistent-ir-fact');
assertEqual(irResult6a.status, 'not_found', 'IR.6 not_found status');
assertEqual(irResult6a.fact_id, 'nonexistent-ir-fact', 'IR.6 not_found fact_id');

// IR.7: 真实非法 UTF-8 字节触发 FILE_DECODE_ERROR（无 mock）
console.log('  A19 IR.7: Real raw bytes invalid UTF-8 → FILE_DECODE_ERROR');
let irDir7 = createTempMemoryDir();
let irMemDir7 = join(irDir7, 'memory');
mkdirSync(irMemDir7, { recursive: true });
let irBadDir7 = join(irMemDir7, 'bad_utf8');
mkdirSync(irBadDir7, { recursive: true });
// 写入包含非法 UTF-8 字节 (0xFF 0xFE) 的文件，不使用任何编码帮助
writeFileSync(join(irBadDir7, 'bad.jsonl'), Buffer.from([0x7B, 0x22, 0x74, 0x65, 0x73, 0x74, 0x22, 0x3A, 0x20, 0x22, 0xFF, 0xFE, 0x63, 0x68, 0x61, 0x72, 0x22, 0x7D]), 'binary');
let irThrew7 = false;
try {
  toolsForMemoryDir(irMemDir7).memory_record({ fact_id: 'ir-raw-bytes-fact', entity_id: 'e1', name: 'raw_bytes', value: 1 });
} catch (e) {
  irThrew7 = true;
  assertTrue(e.message.includes('FILE_DECODE_ERROR'), 'IR.7 FILE_DECODE_ERROR in message for raw invalid UTF-8');
}
assertTrue(irThrew7, 'IR.7 threw error for raw invalid UTF-8 bytes');

// IR.8: 合法 U+FFFD 字符正常读取（无 mock）
console.log('  A19 IR.8: Valid UTF-8 with literal U+FFFD → success');
let irDir8 = createTempMemoryDir();
let irMemDir8 = join(irDir8, 'memory');
mkdirSync(irMemDir8, { recursive: true });
let irOkDir8 = join(irMemDir8, 'fffd');
mkdirSync(irOkDir8, { recursive: true });
// U+FFFD (replacement character) 是合法的 Unicode 码点，UTF-8 编码为 0xEF 0xBF 0xBD
writeFileSync(join(irOkDir8, 'fffd.jsonl'), JSON.stringify({ fact_id: 'ir-fffd-fact', name: 'repl_char', value: '\uFFFD' }), 'utf-8');
let irResult8 = toolsForMemoryDir(irMemDir8).memory_record({ fact_id: 'ir-fffd-new', entity_id: 'e1', name: 'fffd_test', value: 1 });
assertEqual(irResult8.status, 'ok', 'IR.8 status is ok for file with valid content');
assertEqual(irResult8.fact_id, 'ir-fffd-new', 'IR.8 wrote new fact');
assertEqual(readJsonl(join(irOkDir8, 'fffd.jsonl'))[0].value, '\uFFFD', 'IR.8 real U+FFFD is preserved');

// IR.9: 首个 fatal error 保留逻辑（无 mock）
// 使用不同路径信息，验证首个错误被保留，后续错误不覆盖
console.log('  A19 IR.9: First fatal error retention (real bytes)');
let irDir9 = createTempMemoryDir();
let irMemDir9 = join(irDir9, 'memory');
mkdirSync(irMemDir9, { recursive: true });
let irBadDir9a = join(irMemDir9, 'bad_alpha');
mkdirSync(irBadDir9a, { recursive: true });
writeFileSync(join(irBadDir9a, 'bad_alpha.jsonl'), Buffer.from([0xFF, 0xFF]), 'binary');
let irBadDir9b = join(irMemDir9, 'bad_beta');
mkdirSync(irBadDir9b, { recursive: true });
writeFileSync(join(irBadDir9b, 'bad_beta.jsonl'), Buffer.from([0xFE, 0xFE]), 'binary');
let irThrew9 = false;
let caughtMsg9 = '';
try {
  toolsForMemoryDir(irMemDir9).memory_record({ fact_id: 'ir-first-error-fact', entity_id: 'e1', name: 'first_err', value: 1 });
} catch (e) {
  irThrew9 = true;
  caughtMsg9 = e.message;
  assertTrue(e.message.includes('FILE_DECODE_ERROR'), 'IR.9 FILE_DECODE_ERROR in message');
}
assertTrue(irThrew9, 'IR.9 threw error');
// 第一个 bad_alpha/bad_alpha.jsonl 的 error 应该包含 "bad_alpha" 路径信息
assertTrue(caughtMsg9.includes('bad_alpha'), 'IR.9 FIRST error preserved (bad_alpha path)');
assertFalse(caughtMsg9.includes('bad_beta'), 'IR.9 second error NOT overwritten (bad_beta not in message)');

// IR.10: duplicate 后继续扫描，错误仍被抛出（无 mock）
console.log('  A19 IR.10: Duplicate found but error after scan still thrown (real bytes)');
let irDir10 = createTempMemoryDir();
let irMemDir10 = join(irDir10, 'memory');
mkdirSync(irMemDir10, { recursive: true });
// dir1: 包含重复记录
let irDupDir10 = join(irMemDir10, 'dir1');
mkdirSync(irDupDir10, { recursive: true });
writeJsonlTestRecord(join(irDupDir10, 'dup.jsonl'), { fact_id: 'ir-continue-scan-fact', name: 'dup' });
// dir2: 包含非法 UTF-8
let irBadDir10 = join(irMemDir10, 'dir2');
mkdirSync(irBadDir10, { recursive: true });
writeFileSync(join(irBadDir10, 'bad.jsonl'), Buffer.from([0xFF, 0xFE]), 'binary');
let irThrew10 = false;
try {
  toolsForMemoryDir(irMemDir10).memory_record({ fact_id: 'ir-continue-scan-fact', entity_id: 'e1', name: 'cont_scan', value: 1 });
} catch (e) {
  irThrew10 = true;
  assertTrue(e.message.includes('FILE_DECODE_ERROR'), 'IR.10 FILE_DECODE_ERROR thrown despite duplicate');
}
assertTrue(irThrew10, 'IR.10 error thrown even after finding duplicate (continue scan)');

// IR.11: FILE_READ_ERROR 正确传播 — 验证 ENOENT 竞争条件下扫描继续
console.log('  A19 IR.11: FILE_READ_ERROR propagation (ENOENT race condition)');
let irDir11 = createTempMemoryDir();
let irMemDir11 = join(irDir11, 'memory');
mkdirSync(irMemDir11, { recursive: true });
// 写入正常记录
writeJsonlTestRecord(join(irMemDir11, 'facts.jsonl'), { fact_id: 'ir-ir11-fact', name: 'test', value: 1 });
// Direct missing-file classification, plus an injected OS error DURING dedup.
const raceBefore = readFileSync(join(irMemDir11, 'facts.jsonl'));
const raceReader = _reader.readFileSync;
_reader.readFileSync = () => { const error = new Error('synthetic read race'); error.code = 'ENOENT'; throw error; };
try {
  assert.throws(() => toolsForMemoryDir(irMemDir11).memory_record({ fact_id: 'new-race', entity_id: 'e', name: 'n', value: 1 }), /FILE_READ_ERROR/);
  passed++;
} finally { _reader.readFileSync = raceReader; }
assertEqual(readFileSync(join(irMemDir11, 'facts.jsonl')), raceBefore, 'IR.11 OS read failure cannot append');
let irReadJsonlErr = null;
try {
  readJsonl(join(irMemDir11, 'nonexistent_dir', 'test.jsonl'));
} catch (e) {
  irReadJsonlErr = e;
}
assertTrue(irReadJsonlErr !== null, 'IR.11 readJsonl throws for missing path');
assertTrue(irReadJsonlErr instanceof FileReadError,
  'IR.11 readJsonl throws FileReadError (not raw OS error) for missing path');

// IR.12: 多个不同类型的 fatal error，首个错误保留
console.log('  A19 IR.12: Multiple different fatal errors — first preserved');
let irDir12 = createTempMemoryDir();
let irMemDir12 = join(irDir12, 'memory');
mkdirSync(irMemDir12, { recursive: true });
// 0_numeric: 包含 NaN (NUMERIC_CONTRACT) — 必须用原始字节写入
mkdirSync(join(irMemDir12, '0_numeric'), { recursive: true });
writeFileSync(join(irMemDir12, '0_numeric', 'numeric.jsonl'), Buffer.from('{ "fact_id": "ir-nan-fact", "value": NaN }', 'utf-8'));
// dir2: 包含非法 UTF-8 (FILE_DECODE_ERROR)
let irBadDir12 = join(irMemDir12, 'bad');
mkdirSync(irBadDir12, { recursive: true });
writeFileSync(join(irBadDir12, 'bad.jsonl'), Buffer.from([0xFF, 0xFE]), 'binary');
let irThrew12 = false;
let caughtMsg12 = '';
try {
  toolsForMemoryDir(irMemDir12).memory_record({ fact_id: 'ir-multi-error-fact', entity_id: 'e1', name: 'multi_err', value: 1 });
} catch (e) {
  irThrew12 = true;
  caughtMsg12 = e.message;
}
assertTrue(irThrew12, 'IR.12 threw error');
// NUMERIC_CONTRACT 先于 FILE_DECODE_ERROR（numeric.jsonl 在 bad/ 之前被扫描到），所以第一个错误应该是 NUMERIC_CONTRACT
assertTrue(caughtMsg12.includes('NUMERIC_CONTRACT'), 'IR.12 first error is NUMERIC_CONTRACT: ' + caughtMsg12);
assertFalse(caughtMsg12.includes('FILE_DECODE_ERROR'), 'IR.12 second error (FILE_DECODE_ERROR) not in message: ' + caughtMsg12);

// IR.9b: memory_update 首个致命错误（NumericContractError，含有效文件后续仍扫描）
console.log('  A19 IR.9b: memory_update first fatal error (NumericContractError, then valid file scanned)');
let irDir9b = createTempMemoryDir();
let irMemDir9b = join(irDir9b, 'memory');
mkdirSync(irMemDir9b, { recursive: true });
// 创建包含 NaN 的文件（应触发 NumericContractError）
writeFileSync(join(irMemDir9b, 'nan.jsonl'), '{"nan": NaN}');
// 创建匹配目标；即使继续读到了它，前面的致命错误也必须阻止写入。
writeJsonlTestRecord(join(irMemDir9b, 'valid.jsonl'), { fact_id: 'ir-9b-target', name: 'valid', value: 42, history: [] });
let irThrew9b = false;
let caughtMsg9b = '';
const validBefore9b = readFileSync(join(irMemDir9b, 'valid.jsonl'));
const reads9b = [];
const reader9b = _reader.readFileSync;
_reader.readFileSync = (path, ...args) => { reads9b.push(path); return reader9b(path, ...args); };
try {
  toolsForMemoryDir(irMemDir9b).memory_update({ fact_id: 'ir-9b-target', new_value: 'updated' });
} catch (e) {
  irThrew9b = true;
  caughtMsg9b = e.message;
} finally { _reader.readFileSync = reader9b; }
assertTrue(irThrew9b, 'IR.9b memory_update threw error');
assertTrue(caughtMsg9b.startsWith('NUMERIC_CONTRACT'), 'IR.9b first error is NUMERIC_CONTRACT: ' + caughtMsg9b);
assertEqual(reads9b, [join(irMemDir9b, 'nan.jsonl'), join(irMemDir9b, 'valid.jsonl')], 'IR.9b actual continuation read order');
assertEqual(readFileSync(join(irMemDir9b, 'valid.jsonl')), validBefore9b, 'IR.9b matching target is unchanged after fatal scan error');

console.log('Result: ' + passed + ' / ' + (passed + failed) + ' assertions passed; ' + skipped + ' skipped (not passed)');
if (failed > 0) process.exit(1);

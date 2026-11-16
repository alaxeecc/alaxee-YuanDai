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
import { trimString, NUMERIC_CONTRACT, RECORD_SCHEMA, INVALID_PARAMS, binary64Compare, _resolveRequestParams, _isPlainObject } from './mcp/server.mjs';

let passed = 0;
let failed = 0;

function assertEqual(actual, expected, msg) {
  if (JSON.stringify(actual) === JSON.stringify(expected)) {
    passed++;
  } else {
    console.error('FAIL: ' + msg);
    failed++;
  }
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

[method, args] = _resolveRequestParams({method: 'model_profile', params: {tool_call: {parameters: {model_key: 'llama-3'}}}});
assertEqual(method, 'model_profile', 'parameters method');
assertEqual(args, {model_key: 'llama-3'}, 'parameters args');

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
import { handleRequest, TOOLS } from './mcp/server.mjs';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
const serverPath = fileURLToPath(new URL('./mcp/server.mjs', import.meta.url));
const serverSrc = readFileSync(serverPath, 'utf8');
// 提取 memory_record 函数体
const memRecordMatch = serverSrc.match(/function memory_record\s*\([^)]*\)\s*\{([\s\S]*?)\n\}/);
const memRecordBody = memRecordMatch ? memRecordMatch[1] : '';
assertTrue(memRecordBody.length > 0, 'memory_record function found in source');
assertTrue(!memRecordBody.includes('memory_get('), 'memory_record should not call memory_get for dedup');

// ====== A33: Strict parameter priority ======
console.log('\nTest A33: Strict parameter priority');

let hrResult = handleRequest({method: 'memory_search', params: {arguments: null}});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params.arguments = null');

hrResult = handleRequest({method: 'memory_search', params: {arguments: [1, 2, 3]}});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params.arguments = array');

hrResult = handleRequest({method: 'memory_get', params: {tool_call: {arguments: null}}});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params.tool_call.arguments = null');

hrResult = handleRequest({method: 'memory_get', params: {tool_call: {arguments: []}}});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params.tool_call.arguments = array');

hrResult = handleRequest({method: 'memory_get', params: {tool_call: {parameters: null}}});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'params.tool_call.parameters = null');

hrResult = handleRequest({method: 'memory_search', params: {query: 'test'}});
assertTrue(hrResult.result !== undefined, 'flat params fallback should work');

hrResult = handleRequest({method: 'memory_search', arguments: null});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'req.arguments = null');

hrResult = handleRequest({method: 'memory_search', arguments: 'hello'});
assertEqual(hrResult.error, 'INVALID_PARAMS', 'req.arguments = string');

// ====== binary64_compare not in TOOLS ======
console.log('\nTest binary64_compare removal from TOOLS');
assertFalse(Object.hasOwn(TOOLS, 'binary64Compare'), 'binary64Compare not in TOOLS');

let b64Result = binary64Compare(1.0, 2.0);
assertEqual(b64Result.status, 'LESS', 'binary64Compare still callable');

console.log('Result: ' + passed + ' / ' + (passed + failed) + ' tests passed');
if (failed > 0) process.exit(1);

/** PI-0.1 定向边界验证 - Node.js 实现 */
import { readJsonl } from '../mcp/server.mjs';
import { writeFileSync, unlinkSync } from 'fs';
import { tmpdir } from 'os';

const tests = [
  ['[1 Infinity]', 'JSON语法错误/恢复，不能是 NUMERIC_CONTRACT'],
  ['{"a":1 NaN}', 'JSON语法错误/恢复，不能是 NUMERIC_CONTRACT'],
  ['broken NaN text', '普通坏数据，不能是 NUMERIC_CONTRACT'],
  ['{"a": NaN}', '必须 NUMERIC_CONTRACT'],
  ['{"message":"NaN"}', '正常解析，字符串值保持'],
  ['{"message":"Infinity"}', '正常解析，字符串值保持'],
];

const tmpFile = tmpdir() + '/pi01-boundary-test.jsonl';
const results = [];

for (const [content, expectation] of tests) {
  writeFileSync(tmpFile, content, 'utf-8');
  let isNumericContract = false;
  let result = null;
  try {
    result = readJsonl(tmpFile);
  } catch (e) {
    isNumericContract = e.name === 'NumericContractError';
  }
  results.push({ content, expectation, isNumericContract, result });
  console.log(`测试: ${content}`);
  console.log(`  预期: ${expectation}`);
  if (isNumericContract) {
    console.log(`  实际: NUMERIC_CONTRACT (NumericContractError)`);
  } else {
    console.log(`  实际结果: ${result === null ? 'null (其他错误)' : JSON.stringify(result, (k, v) => typeof v === 'number' && isNaN(v) ? '[NaN]' : v, 2)}`);
  }
  console.log();
}

console.log('='.repeat(70));
console.log('Node.js 测试结果汇总:');
let allPass = true;
for (const { content, expectation, isNumericContract, result } of results) {
  let passed = false;
  if (expectation.includes('必须 NUMERIC_CONTRACT')) {
    passed = isNumericContract;
  } else if (expectation.includes('不能是 NUMERIC_CONTRACT')) {
    passed = !isNumericContract;
  } else {
    passed = !isNumericContract && Array.isArray(result) && result.length === 1;
  }
  const status = passed ? '✅ PASS' : '❌ FAIL';
  if (!passed) allPass = false;
  console.log(`  [${status}] ${content}`);
  if (isNumericContract) {
    console.log(`         实际: NUMERIC_CONTRACT`);
  } else {
    console.log(`         实际结果: ${result === null ? 'null' : JSON.stringify(result, (k, v) => typeof v === 'number' && isNaN(v) ? '[NaN]' : v, 2)}`);
  }
}

console.log();
if (allPass) {
  console.log('PI-0.1 最后一个边界验证: 全部通过 ✅');
} else {
  console.log('PI-0.1 最后一个边界验证: 发现不一致 ❌');
}

unlinkSync(tmpFile);

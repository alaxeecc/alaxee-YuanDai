import { readFileSync, writeFileSync, rmSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { randomUUID } from 'node:crypto';
import { strict as assert } from 'node:assert';
import { readJsonl } from './server.mjs';

const TEST_DIR = join(tmpdir(), `read-jsonl-test-${randomUUID()}`);
mkdirSync(TEST_DIR, { recursive: true });

let passed = 0;
let failed = 0;

function writeTestFile(name, content) {
  writeFileSync(join(TEST_DIR, name), content, 'utf-8');
}

// --- 测试用例 ---

// 1. 单个 prettified JSON
{
  const name = '单个 prettified JSON';
  try {
    writeTestFile('single.json', '{\n  "fact_id": "f1",\n  "value": "v1"\n}\n');
    const result = readJsonl(join(TEST_DIR, 'single.json'));
    assert.strictEqual(result.length, 1);
    assert.strictEqual(result[0].fact_id, 'f1');
    console.log(`✅ ${name}`);
    passed++;
  } catch (e) {
    console.log(`❌ ${name}: ${e.message}`);
    failed++;
  }
}

// 2. 多行 prettified JSON
{
  const name = '多行 prettified JSON';
  try {
    const content = JSON.stringify({ fact_id: 'f1', value: 'v1' }, null, 2) + '\n' +
                    JSON.stringify({ fact_id: 'f2', value: 'v2' }, null, 2) + '\n';
    writeTestFile('multi.json', content);
    const result = readJsonl(join(TEST_DIR, 'multi.json'));
    assert.strictEqual(result.length, 2);
    assert.strictEqual(result[0].fact_id, 'f1');
    assert.strictEqual(result[1].fact_id, 'f2');
    console.log(`✅ ${name}`);
    passed++;
  } catch (e) {
    console.log(`❌ ${name}: ${e.message}`);
    failed++;
  }
}

// 3. JSON 数组
{
  const name = 'JSON 数组';
  try {
    const content = JSON.stringify([{ fact_id: 'f1' }, { fact_id: 'f2' }]);
    writeTestFile('array.json', content);
    const result = readJsonl(join(TEST_DIR, 'array.json'));
    assert.strictEqual(result.length, 2);
    console.log(`✅ ${name}`);
    passed++;
  } catch (e) {
    console.log(`❌ ${name}: ${e.message}`);
    failed++;
  }
}

// 4. 标准 JSONL
{
  const name = '标准 JSONL';
  try {
    const content = '{"fact_id":"f1","value":"v1"}\n{"fact_id":"f2","value":"v2"}\n';
    writeTestFile('jsonl.jsonl', content);
    const result = readJsonl(join(TEST_DIR, 'jsonl.jsonl'));
    assert.strictEqual(result.length, 2);
    console.log(`✅ ${name}`);
    passed++;
  } catch (e) {
    console.log(`❌ ${name}: ${e.message}`);
    failed++;
  }
}

// 5. 空文件
{
  const name = '空文件';
  try {
    writeTestFile('empty.json', '');
    const result = readJsonl(join(TEST_DIR, 'empty.json'));
    assert.deepStrictEqual(result, []);
    console.log(`✅ ${name}`);
    passed++;
  } catch (e) {
    console.log(`❌ ${name}: ${e.message}`);
    failed++;
  }
}

// 6. 缺失文件
{
  const name = '缺失文件';
  try {
    const result = readJsonl(join(TEST_DIR, 'nonexistent.json'));
    assert.deepStrictEqual(result, []);
    console.log(`✅ ${name}`);
    passed++;
  } catch (e) {
    console.log(`❌ ${name}: ${e.message}`);
    failed++;
  }
}


// 7. 截断 JSON
{
  const name = '截断 JSON';
  try {
    writeTestFile('truncated.json', '{ "key": "value"');
    readJsonl(join(TEST_DIR, 'truncated.json'));
    console.log(`❌ ${name}: 应抛错但未抛错`);
    failed++;
  } catch (e) {
    if (e.message.includes('所有 JSON 解析策略均失败')) {
      console.log(`✅ ${name}: 已正确抛错`);
      passed++;
    } else {
      console.log(`❌ ${name}: 错误类型不符: ${e.message}`);
      failed++;
    }
  }
}

// 8. 非 JSON 文本
{
  const name = '非 JSON 文本';
  try {
    writeTestFile('non_json.json', 'hello world');
    readJsonl(join(TEST_DIR, 'non_json.json'));
    console.log(`❌ ${name}: 应抛错但未抛错`);
    failed++;
  } catch (e) {
    if (e.message.includes('所有 JSON 解析策略均失败')) {
      console.log(`✅ ${name}: 已正确抛错`);
      passed++;
    } else {
      console.log(`❌ ${name}: 错误类型不符: ${e.message}`);
      failed++;
    }
  }
}

// 9. 顶层值：字符串
{
  const name = '顶层值：字符串';
  try {
    writeTestFile('string_top.json', '"just a string"');
    readJsonl(join(TEST_DIR, 'string_top.json'));
    console.log(`❌ ${name}: 应抛错但未抛错`);
    failed++;
  } catch (e) {
    if (e.message.includes('顶层值不是对象或数组')) {
      console.log(`✅ ${name}: 已正确抛错`);
      passed++;
    } else {
      console.log(`❌ ${name}: 错误类型不符: ${e.message}`);
      failed++;
    }
  }
}

// 10. 顶层值：数字
{
  const name = '顶层值：数字';
  try {
    writeTestFile('number_top.json', '42');
    readJsonl(join(TEST_DIR, 'number_top.json'));
    console.log(`❌ ${name}: 应抛错但未抛错`);
    failed++;
  } catch (e) {
    if (e.message.includes('顶层值不是对象或数组')) {
      console.log(`✅ ${name}: 已正确抛错`);
      passed++;
    } else {
      console.log(`❌ ${name}: 错误类型不符: ${e.message}`);
      failed++;
    }
  }
}

// 11. 顶层值：null
{
  const name = '顶层值：null';
  try {
    writeTestFile('null_top.json', 'null');
    readJsonl(join(TEST_DIR, 'null_top.json'));
    console.log(`❌ ${name}: 应抛错但未抛错`);
    failed++;
  } catch (e) {
    if (e.message.includes('顶层值不是对象或数组')) {
      console.log(`✅ ${name}: 已正确抛错`);
      passed++;
    } else {
      console.log(`❌ ${name}: 错误类型不符: ${e.message}`);
      failed++;
    }
  }
}

// 12. 数组包含非对象元素
{
  const name = '数组包含非对象元素';
  try {
    writeTestFile('array_mixed.json', JSON.stringify([{ fact_id: 'f1' }, 'not an object', 42]));
    readJsonl(join(TEST_DIR, 'array_mixed.json'));
    console.log(`❌ ${name}: 应抛错但未抛错`);
    failed++;
  } catch (e) {
    if (e.message.includes('顶层数组包含非对象元素')) {
      console.log(`✅ ${name}: 已正确抛错`);
      passed++;
    } else {
      console.log(`❌ ${name}: 错误类型不符: ${e.message}`);
      failed++;
    }
  }
}

// 13. 空数组
{
  const name = '空数组';
  try {
    writeTestFile('empty_array.json', '[]');
    const result = readJsonl(join(TEST_DIR, 'empty_array.json'));
    assert.deepStrictEqual(result, []);
    console.log(`✅ ${name}`);
    passed++;
  } catch (e) {
    console.log(`❌ ${name}: ${e.message}`);
    failed++;
  }
}

// 14. 字符串内大括号
{
  const name = '字符串内大括号';
  try {
    writeTestFile('braces_in_string.json', JSON.stringify({ key: 'value {with} braces' }));
    const result = readJsonl(join(TEST_DIR, 'braces_in_string.json'));
    assert.strictEqual(result.length, 1);
    assert.strictEqual(result[0].key, 'value {with} braces');
    console.log(`✅ ${name}`);
    passed++;
  } catch (e) {
    console.log(`❌ ${name}: ${e.message}`);
    failed++;
  }
}

// 15. 转义字符
{
  const name = '转义字符';
  try {
    writeTestFile('escaped.json', JSON.stringify({ key: 'value "with" \backslash' }));
    const result = readJsonl(join(TEST_DIR, 'escaped.json'));
    assert.strictEqual(result.length, 1);
    assert.strictEqual(result[0].key, 'value "with" \backslash');
    console.log(`✅ ${name}`);
    passed++;
  } catch (e) {
    console.log(`❌ ${name}: ${e.message}`);
    failed++;
  }
}

// 16. 部分有效后跟随非法内容
{
  const name = '部分有效后跟随非法内容';
  try {
    const content = '{\"fact_id\":\"f1\"}\n{\"fact_id\":\"f2\"}\ninvalid text here';
    writeTestFile('partial_invalid.jsonl', content);
    readJsonl(join(TEST_DIR, 'partial_invalid.jsonl'));
    console.log(`❌ ${name}: 应抛错但未抛错`);
    failed++;
  } catch (e) {
    if (e.message.includes('存在未覆盖的非空白内容') || e.message.includes('逐行 JSONL 解析部分成功')) {
      console.log(`✅ ${name}: 已正确抛错`);
      passed++;
    } else {
      console.log(`❌ ${name}: 错误类型不符: ${e.message}`);
      failed++;
    }
  }
}

// 17. 嵌套对象
{
  const name = '嵌套对象';
  try {
    writeTestFile('nested.json', JSON.stringify({ a: { b: { c: 1 } } }));
    const result = readJsonl(join(TEST_DIR, 'nested.json'));
    assert.strictEqual(result.length, 1);
    assert.strictEqual(result[0].a.b.c, 1);
    console.log(`✅ ${name}`);
    passed++;
  } catch (e) {
    console.log(`❌ ${name}: ${e.message}`);
    failed++;
  }
}

// 18. Unicode 内容
{
  const name = 'Unicode 内容';
  try {
    writeTestFile('unicode.json', JSON.stringify({ key: '中文测试' }));
    const result = readJsonl(join(TEST_DIR, 'unicode.json'));
    assert.strictEqual(result.length, 1);
    assert.strictEqual(result[0].key, '中文测试');
    console.log(`✅ ${name}`);
    passed++;
  } catch (e) {
    console.log(`❌ ${name}: ${e.message}`);
    failed++;
  }
}

// --- 清理 ---
rmSync(TEST_DIR, { recursive: true, force: true });

// --- 汇总 ---
console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed > 0 ? 1 : 0);

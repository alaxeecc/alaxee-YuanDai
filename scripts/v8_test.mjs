/** 验证 V8 JSON.parse 对 NaN 的行为 */
const tests = [
  '{"a": NaN}',
  'NaN',
  '[1 NaN]',
  '{"a": 1.5}',
];

for (const input of tests) {
  console.log(`输入: ${input}`);
  try {
    const result = JSON.parse(input);
    console.log(`  JSON.parse 成功: ${JSON.stringify(result, (k, v) => typeof v === 'number' && isNaN(v) ? '[NaN]' : v, 2)}`);
  } catch (e) {
    console.log(`  JSON.parse 失败: ${e.constructor.name}: ${e.message}`);
  }
  console.log();
}

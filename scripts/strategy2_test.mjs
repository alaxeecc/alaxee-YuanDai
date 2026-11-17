/** 分析: JSON.parse 后 Strategy 2 正则行为 */
const tests = [
  { input: '[1 Infinity]', expect: '策略2正则不匹配(应为A15恢复)' },
  { input: '{"a":1 NaN}', expect: '策略2正则不匹配(应为A15恢复)' },
  { input: 'broken NaN text', expect: '策略2正则不匹配(应为A15恢复)' },
  { input: '{"a": NaN}', expect: '策略2正则匹配(应为NUMERIC_CONTRACT)' },
];

const regex = /["\s,:(,]\s*(NaN|Infinity|-Infinity)\s*[,}\s\])]/;

for (const { input, expect } of tests) {
  console.log(`输入: ${input}`);

  // 检查 Strategy 2 的正则
  const match = input.match(regex);
  console.log(`  策略2正则匹配: ${match ? `"${match[0]}" (组: ${match[1]})` : 'null'}`);
  console.log(`  预期: ${expect}`);

  // 模拟 Strategy 1 + Strategy 2 的完整流程
  try {
    JSON.parse(input);
    console.log(`  Strategy 1: 成功 (不应该发生)`);
  } catch (e) {
    if (e instanceof SyntaxError) {
      if (match) {
        console.log(`  Strategy 2: 应抛出 NUMERIC_CONTRACT (匹配到 ${match[1]})`);
      } else {
        console.log(`  Strategy 2: 应继续到 Strategy 3 / 返回 []`);
      }
    }
  }
  console.log();
}

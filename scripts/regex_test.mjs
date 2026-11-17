/** 测试正则行为 */
const regex = /["\s,:(,]\s*(NaN|Infinity|-Infinity)\s*[,}\s\])]/;

const tests = [
  '{"a": NaN}',
  '[1 Infinity]',
  '{"a":1 NaN}',
  'NaN',
  'NaN {"x":1}',
];

for (const content of tests) {
  const match = content.match(regex);
  console.log(`内容: ${content}`);
  console.log(`  匹配: ${match ? match[0] : 'null'}`);
  console.log(`  捕获组: ${match ? match[1] : 'null'}`);
  console.log();
}

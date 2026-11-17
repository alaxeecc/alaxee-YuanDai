/** 测试当前正则的匹配行为 */
const regex = /["\s,:(,]\s*(NaN|Infinity|-Infinity)\s*[,}\s\])]/;

const tests = [
  ['{"a": NaN}', '应匹配 - 值位置'],
  ['{"a": Infinity}', '应匹配 - 值位置'],
  ['{"a":1 NaN}', '应不匹配 - 1 NaN 中间有空格'],
  ['[1 Infinity]', '应不匹配 - 1 Infinity 中间有空格'],
  ['broken NaN text', '应不匹配 - NaN 不在值位置'],
  ['NaN', '应匹配 - 单独的 NaN 值'],
  ['{"a":1.5}', '应不匹配 - 普通数字'],
];

for (const [input, expect] of tests) {
  const match = input.match(regex);
  const matched = match ? match[0] : 'null';
  const shouldMatch = expect.includes('应匹配');
  const status = (matched !== 'null') === shouldMatch ? 'OK' : 'FAIL';
  console.log(`[${status}] ${input}`);
  console.log(`     正则匹配: ${matched}`);
  console.log(`     预期: ${expect}`);
  console.log();
}

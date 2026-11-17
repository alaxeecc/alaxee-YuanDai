/** Analysis: Python parse_constant vs Node.js regex pre-check behavior */
const currentRegex = /["\s,:(,]\s*(NaN|Infinity|-Infinity)\s*[,}\s\])]/;

console.log("=== Current Regex Behavior Analysis ===");
console.log("Regex:", currentRegex.toString());
console.log();

const tests = [
  { input: '{"a": NaN}', shouldMatch: true, desc: 'value position: NaN' },
  { input: '[1 Infinity]', shouldMatch: false, desc: 'non-value position: 1 Infinity' },
  { input: '{"a":1 NaN}', shouldMatch: false, desc: 'non-value position: 1 NaN' },
  { input: 'broken NaN text', shouldMatch: false, desc: 'non-value position: NaN in text' },
  { input: '{"a": Infinity}', shouldMatch: true, desc: 'value position: Infinity' },
  { input: '{"a": -Infinity}', shouldMatch: true, desc: 'value position: -Infinity' },
  { input: '[NaN]', shouldMatch: true, desc: 'value position: [NaN]' },
  { input: '{"message":"NaN"}', shouldMatch: false, desc: 'string value: "NaN"' },
  { input: 'NaN', shouldMatch: true, desc: 'standalone NaN' },
  { input: '{"a":1.5}', shouldMatch: false, desc: 'normal number' },
];

console.log("Current regex false-positive analysis:");
for (const { input, shouldMatch, desc } of tests) {
  const match = input.match(currentRegex);
  const actuallyMatches = match !== null;
  const status = actuallyMatches === shouldMatch ? 'OK' : 'FAIL';
  console.log(`  [${status}] ${desc}`);
  console.log(`       Input: ${input}`);
  console.log(`       Expected: ${shouldMatch}, Got: ${actuallyMatches}`);
  if (actuallyMatches) {
    console.log(`       Matched: "${match[0]}" (group: ${match[1]})`);
  }
  console.log();
}

console.log("=".repeat(70));
console.log("ROOT CAUSE:");
console.log("  Python's parse_constant is only called when JSON parser reaches");
console.log("  a value position. Node.js regex runs before JSON.parse and the");
console.log("  /[\s,:(,]\s*/ pattern is too broad - \s matches spaces at");
console.log("  non-value positions (like the space in '1 NaN').");
console.log();
console.log("  Python behavior:");
console.log("    [1 Infinity] -> JSONDecodeError (parse_constant NOT called)");
console.log("    {'a':1 NaN}  -> JSONDecodeError (parse_constant NOT called)");
console.log("    broken NaN   -> JSONDecodeError (parse_constant NOT called)");
console.log("    {'a': NaN}   -> parse_constant('NaN') -> NUMERIC_CONTRACT");

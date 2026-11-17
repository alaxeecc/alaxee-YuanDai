/** Test proposed fix for Node.js numeric constant detection */

// Current buggy regex
const currentRegex = /["\s,:(,]\s*(NaN|Infinity|-Infinity)\s*[,}\s\])]/;

// Proposed fix: only match NaN/Infinity at value positions
// Value position: after :, or after [{[, with optional whitespace
// Followed by }, ], ,, or end of string
const fixedRegex = /(?:(?:^|[,\{\[])\s*|:\s*)(NaN|Infinity|-Infinity)\s*(?:[}\]\,]|$)/;

const tests = [
  // Four key test cases that must NOT match
  { input: '[1 Infinity]', shouldMatch: false, desc: 'non-value: 1 Infinity' },
  { input: '{"a":1 NaN}', shouldMatch: false, desc: 'non-value: 1 NaN' },
  { input: 'broken NaN text', shouldMatch: false, desc: 'non-value: NaN in text' },
  // Three cases that SHOULD match
  { input: '{"a": NaN}', shouldMatch: true, desc: 'value position: NaN' },
  { input: '[NaN]', shouldMatch: true, desc: 'value position: [NaN]' },
  { input: 'NaN', shouldMatch: true, desc: 'standalone NaN' },
  // Additional test cases
  { input: '{"a": Infinity}', shouldMatch: true, desc: 'value: Infinity' },
  { input: '{"a": -Infinity}', shouldMatch: true, desc: 'value: -Infinity' },
  { input: '{"message":"NaN"}', shouldMatch: false, desc: 'string: "NaN"' },
  { input: '{"a":1.5}', shouldMatch: false, desc: 'normal number' },
  { input: '[Infinity]', shouldMatch: true, desc: 'array: [Infinity]' },
  { input: '[1, NaN]', shouldMatch: true, desc: 'array: [1, NaN]' },
  { input: '[-Infinity]', shouldMatch: true, desc: 'array: [-Infinity]' },
  { input: '{"a": [NaN]}', shouldMatch: true, desc: 'nested: [NaN]' },
  { input: '{"a": {"b": NaN}}', shouldMatch: true, desc: 'nested: {"b": NaN}' },
];

console.log("=".repeat(70));
console.log("CURRENT REGEX (buggy):");
console.log(" ".repeat(10), currentRegex.toString());
console.log("=".repeat(70));
let currentFail = 0;
for (const { input, shouldMatch, desc } of tests) {
  const match = input.match(currentRegex);
  const actuallyMatches = match !== null;
  const status = actuallyMatches === shouldMatch ? 'OK' : 'FAIL';
  if (status === 'FAIL') currentFail++;
  console.log(`  [${status}] ${desc}`);
  if (actuallyMatches) {
    console.log(`       Matched: "${match[0]}"`);
  }
}
console.log(`\n  Total: ${currentFail} FAIL out of ${tests.length}`);

console.log("\n" + "=".repeat(70));
console.log("FIXED REGEX (proposed):");
console.log(" ".repeat(10), fixedRegex.toString());
console.log("=".repeat(70));
let fixedFail = 0;
for (const { input, shouldMatch, desc } of tests) {
  const match = input.match(fixedRegex);
  const actuallyMatches = match !== null;
  const status = actuallyMatches === shouldMatch ? 'OK' : 'FAIL';
  if (status === 'FAIL') fixedFail++;
  console.log(`  [${status}] ${desc}`);
  if (actuallyMatches) {
    console.log(`       Matched: "${match[0]}"`);
  }
}
console.log(`\n  Total: ${fixedFail} FAIL out of ${tests.length}`);

console.log("\n" + "=".repeat(70));
if (fixedFail === 0) {
  console.log("  FIX VERIFIED: All test cases pass with the new regex!");
} else {
  console.log("  FIX NEEDS ADJUSTMENT: Some test cases still fail.");
}

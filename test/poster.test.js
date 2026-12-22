// The poster's claim, checked with this repo's own decoder. poster/build.py checks the printed PDF
// with two independent decoders.
"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { steps } = require(path.join(__dirname, "..", "poster", "steps.js"));

test("poster: reads with 0 to 13 broken bytes and fails at 14", () => {
  const p = steps();
  assert.deepEqual([p.version, p.blocks, p.dataBytes, p.parityBytes, p.limit], [3, 1, 44, 26, 13]);
  assert.deepEqual(p.steps.map((s) => s.reads), [...Array(14).fill(true), false]);
});

test("poster: each step breaks exactly one more byte and leaves the fixed patterns alone", () => {
  const p = steps();
  p.steps.forEach((s, i) => {
    let flipped = 0;
    s.dark.forEach((row, r) => row.forEach((d, c) => { if (d !== p.clean[r][c]) flipped++; }));
    assert.equal(s.broken, i);
    assert.equal(flipped, 8 * i);
  });
});

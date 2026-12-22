/* The codes on the poster: one symbol, damaged one byte at a time.
   `node poster/steps.js` prints them as JSON for poster/build.py. */
"use strict";
const path = require("node:path");
const QR = require(path.join(__dirname, "..", "qrcode.js"));

const TEXT = "https://moshejs.github.io/qr-code-anatomy/";
const LEVEL = "M";
const CENTER = { r: 17, c: 17 }; // where the damage starts, in cells

function steps() {
  const qr = QR.encode(TEXT, LEVEL);
  const limit = Math.floor(qr.ecPerBlock / 2);

  // Bytes nearest the center break first, so the damage spreads like a stain.
  const bytes = qr.cwMeta.map((_, cw) => {
    const cells = qr.dataModules.filter((m) => m.cw === cw);
    const mean = (k) => cells.reduce((a, m) => a + m[k], 0) / cells.length;
    return { cw, cells, far: Math.hypot(mean("r") - CENTER.r, mean("c") - CENTER.c) };
  }).sort((a, b) => a.far - b.far || a.cw - b.cw);

  const dark = () => qr.grid.map((row) => row.map((cell) => cell.dark));
  const clean = dark();
  const out = [];
  for (let broken = 0; broken <= limit + 1; broken++) {
    // Breaking a byte flips all eight of its cells, as Damage mode does cell by cell.
    if (broken) for (const { r, c } of bytes[broken - 1].cells) qr.grid[r][c].dark = !qr.grid[r][c].dark;
    const res = QR.decode(qr);
    out.push({ broken, dark: dark(), reads: res.ok && res.text === TEXT });
  }
  return {
    text: TEXT, version: qr.version, level: LEVEL, size: qr.size, limit, clean, steps: out,
    blocks: qr.blocks.length, dataBytes: qr.blocks.reduce((a, b) => a + b, 0), parityBytes: qr.blocks.length * qr.ecPerBlock,
  };
}

module.exports = { steps };
if (require.main === module) process.stdout.write(JSON.stringify(steps()));

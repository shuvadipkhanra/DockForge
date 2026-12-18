'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const htmlPath = path.join(__dirname, '..', 'frontend', 'index.html');
const html = fs.readFileSync(htmlPath, 'utf8');

function extractScript(src) {
  const m = src.match(/<script>([\s\S]*?)<\/script>\s*<\/body>/);
  assert.ok(m, 'Main inline <script> block not found');
  return m[1];
}

function loadConsensusContext() {
  const script = extractScript(html);
  const start = script.indexOf('function _rowEngineName(');
  const end = script.indexOf('async function applyEngineOutput(', start);
  assert.ok(start > 0 && end > start, 'Stage 4 consensus helpers not found');
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(script.slice(start, end), ctx);
  return ctx;
}

test('Stage 4 HTML includes Consensus rank option and triageEngine filter', () => {
  assert.match(html, /<option value="Consensus">Consensus rank ↓<\/option>/);
  assert.match(html, /id="triageEngineWrap"\s+hidden/);
  assert.match(html, /id="triageEngine"/);
});

test('Stage 4 mergeEngineRows replaces rows for same engine (single-engine behavior unchanged)', () => {
  const ctx = loadConsensusContext();
  const prev = [{ Name: 'ligA', CNNscore: '0.80', 'Affinity (kcal/mol)': '-7.5' }];
  const next = [{ Name: 'ligB', CNNscore: '0.92', 'Affinity (kcal/mol)': '-8.1' }];
  const out = ctx.mergeEngineRows(prev, next, 'gnina');
  assert.equal(out.length, 1);
  assert.equal(out[0].Name, 'ligB');
  assert.equal(out[0].Consensus_Rank, undefined);
});

test('Stage 4 mergeEngineRows merges GNINA + Vina poses and computes Consensus_Rank', () => {
  const ctx = loadConsensusContext();
  const gninaRows = [
    { Name: 'hitA', CNNscore: '0.95', 'Affinity (kcal/mol)': '-7.8' },
    { Name: 'hitB', CNNscore: '0.70', 'Affinity (kcal/mol)': '-8.5' },
  ];
  const vinaRows = [
    { Name: 'hitA', 'Affinity (kcal/mol)': '-9.1', Engine: 'vina' },
    { Name: 'hitB', 'Affinity (kcal/mol)': '-7.2', Engine: 'vina' },
  ];
  const merged = ctx.mergeEngineRows(gninaRows, vinaRows, 'vina');
  assert.equal(merged.length, 4);

  const hitAGnina = merged.find((r) => r.Name === 'hitA' && r.Engine === 'gnina');
  const hitAVina = merged.find((r) => r.Name === 'hitA' && r.Engine === 'vina');
  const hitBGnina = merged.find((r) => r.Name === 'hitB' && r.Engine === 'gnina');
  const hitBVina = merged.find((r) => r.Name === 'hitB' && r.Engine === 'vina');

  // hitA is #1 in GNINA (CNNscore 0.95) AND #1 in Vina (-9.1) -> Consensus_Rank 1.00
  assert.equal(hitAGnina.Engine_Rank, '1');
  assert.equal(hitAVina.Engine_Rank, '1');
  assert.equal(hitAGnina.Consensus_Rank, '1.00');
  assert.equal(hitAVina.Consensus_Rank, '1.00');

  // hitB is #2 in both engines -> Consensus_Rank 2.00
  assert.equal(hitBGnina.Engine_Rank, '2');
  assert.equal(hitBVina.Engine_Rank, '2');
  assert.equal(hitBGnina.Consensus_Rank, '2.00');
  assert.equal(hitBVina.Consensus_Rank, '2.00');
});

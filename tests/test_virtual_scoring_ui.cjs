const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'frontend', 'index.html'), 'utf8');

test('Run mode selector exists with dock, minimize, and score_only options', () => {
  assert.match(html, /id="runModeSelect"/);
  assert.match(html, /<option value="dock">Dock \(full search\)<\/option>/);
  assert.match(html, /<option value="minimize">Minimize \(local refine\)<\/option>/);
  assert.match(html, /<option value="score_only">Score only \(no move\)<\/option>/);
});

test('buildEnginePayload attaches run_mode and hardwareProfile CPU cap fallback', () => {
  assert.match(html, /function selectedRunMode\(\)/);
  assert.match(html, /if\(runMode!=='dock'\)payload\.run_mode=runMode;/);
  assert.match(html, /hardwareProfile\.recommended\.vina_cpu/);
  assert.match(html, /hardwareProfile\.recommended\.gnina_cpu/);
  assert.match(html, /fetch\('\/api\/v1\/hardware'/);
});

test('syncEngineSelection updates action button verb for Minimize and Score only', () => {
  assert.match(html, /const verb=rmode==='score_only'\?'Score':\(rmode==='minimize'\?'Minimize':'Run'\);/);
});

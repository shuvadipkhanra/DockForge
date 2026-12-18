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

test('Stage 3 HTML contains hidden engineSelectorField with GNINA and Vina options', () => {
  assert.match(html, /id="engineSelectorField"\s+hidden/);
  assert.match(html, /id="engineSelect"/);
  assert.match(html, /<option value="gnina">/);
  assert.match(html, /<option value="vina">/);
  assert.match(html, /id="engineCapabilityHint"/);
});

test('Stage 3 syncEngineSelection updates Run CTA and capability hint', () => {
  const script = extractScript(html);
  const start = script.indexOf('function selectedEngineId()');
  const end = script.indexOf("if(typeof $==='function'&&$('engineSelect'))", start);
  assert.ok(start > 0 && end > start, 'Engine helper functions not found');

  const elements = {
    engineSelect: { value: 'gnina', options: [{ value: 'gnina', disabled: false }, { value: 'vina', disabled: false }] },
    dockBtn: { textContent: 'Run GNINA' },
    engineCapabilityHint: { textContent: '' },
    configFields: { querySelectorAll: () => [] },
  };
  const ctx = {
    $: (id) => elements[id] || null,
    p: { config: {} },
    availableEngines: [
      { id: 'gnina', label: 'GNINA', ready: true, implemented: true, installed: true, note: null },
      { id: 'vina', label: 'AutoDock Vina', ready: true, implemented: true, installed: true, note: null },
    ],
  };
  vm.createContext(ctx);
  vm.runInContext(script.slice(start, end), ctx);

  ctx.syncEngineSelection('vina');
  assert.equal(elements.dockBtn.textContent, 'Run Vina');
  assert.match(elements.engineCapabilityHint.textContent, /Vina/i);
  assert.equal(ctx.selectedEngineId(), 'vina');

  ctx.syncEngineSelection('gnina');
  assert.equal(elements.dockBtn.textContent, 'Run GNINA');
  assert.match(elements.engineCapabilityHint.textContent, /CNN/i);
  assert.equal(ctx.selectedEngineId(), 'gnina');
});

test('Stage 3 buildEnginePayload omits GNINA-only fields for Vina and preserves defaults for GNINA', () => {
  const script = extractScript(html);
  const start = script.indexOf('function buildEnginePayload()');
  const end = script.indexOf('async function applyEngineOutput(', start);
  assert.ok(start > 0 && end > start, 'buildEnginePayload function not found');

  let currentEngine = 'gnina';
  const b64 = Buffer.from('ATOM      1  CA  ALA A   1      10.0  20.0  30.0\n').toString('base64');
  const ctx = {
    sync: () => {},
    selectedEngineId: () => currentEngine,
    pickEngineInput: (role) => ({ name: role + '.pdb', data_base64: b64 }),
    pickMergedLigandInput: () => ({ name: 'lig.mol2', data_base64: b64 }),
    viewerOnlyNames: () => [],
    sanitizeEngineFilename: (name) => name,
    p: {
      id: '11111111-1111-4111-8111-111111111111',
      ligMode: 'files',
      boxMode: 'autobox',
      files: [],
      config: {
        'Search / Exhaustiveness': '8',
        'Search / Number of poses': '9',
        'Search / Autobox padding': '4',
        'Search / Scoring function': 'Vinardo',
        'Search / CNN scoring': 'Rescore',
        'Search / CNN model': 'default1.0',
        'Search / Pose sort order': 'CNNscore',
        'Flex / Flexible sidechains': 'true',
        'Flex / Flexible residues': 'A:123',
      },
    },
  };
  vm.createContext(ctx);
  vm.runInContext(script.slice(start, end), ctx);

  // Default GNINA payload: no engine field, includes CNN & flex
  const gninaPayload = ctx.buildEnginePayload();
  assert.equal(gninaPayload.engine, undefined);
  assert.equal(gninaPayload.cnn_scoring, 'rescore');
  assert.equal(gninaPayload.cnn, 'default1.0');
  assert.equal(gninaPayload.pose_sort_order, 'CNNscore');
  assert.equal(gninaPayload.flexres, 'A:123');
  assert.equal(gninaPayload.scoring, 'vinardo');

  // Vina payload: engine='vina', omits CNN & flex, keeps scoring/exhaustiveness/num_modes
  currentEngine = 'vina';
  const vinaPayload = ctx.buildEnginePayload();
  assert.equal(vinaPayload.engine, 'vina');
  assert.equal(vinaPayload.cnn_scoring, undefined);
  assert.equal(vinaPayload.cnn, undefined);
  assert.equal(vinaPayload.pose_sort_order, undefined);
  assert.equal(vinaPayload.flexres, undefined);
  assert.equal(vinaPayload.scoring, 'vinardo');
  assert.equal(vinaPayload.exhaustiveness, 8);
  assert.equal(vinaPayload.num_modes, 9);
});

test('Stage 3 applyEngineOutput switches rankMetric to Energy for Vina outputs', () => {
  assert.match(html, /const _hasCnn=out\.rows\.some\(/);
  assert.match(html, /owner\.rankMetric=.*\(_rowEngine==='vina'\|\|!_hasCnn\)\?'Energy':'CNNscore'/);
});

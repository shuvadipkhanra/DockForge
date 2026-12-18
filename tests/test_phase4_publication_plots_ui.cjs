const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
const script = html.slice(html.lastIndexOf('<script>'));

function loadPlotCtx() {
  const start = script.indexOf('function _inferPlotRowEngine(');
  const end = script.indexOf('function renderResultsScatter(', start);
  assert.ok(start > 0 && end > start, 'Phase 4 plot helpers not found');
  const snippet = script.slice(start, end);
  const ctx = {
    _isFiniteScoreVal: (v) => v !== '' && v != null && Number.isFinite(Number(v)),
    _escXml: (s) => String(s).replace(/&/g, '&').replace(/</g, '<').replace(/>/g, '>').replace(/"/g, '"'),
  };
  vm.createContext(ctx);
  vm.runInContext(snippet, ctx);
  return ctx;
}

test('Phase 4 Consensus Funnel model & SVG render shaded 2.0 A convergence zone and Tier legend', () => {
  const ctx = loadPlotCtx();
  const consensusData = {
    recommended: { file: 'gnina.sdf', record: 1 },
    rankings: [
      { row_index: 0, file: 'gnina.sdf', record: 1, engine: 'gnina', affinity: -6.2, partner_rmsd: 0.85, tier: 1 },
      { row_index: 1, file: 'gnina.sdf', record: 2, engine: 'gnina', affinity: -5.1, partner_rmsd: 3.10, tier: 2 },
      { row_index: 2, file: 'vina.sdf', record: 1, engine: 'vina', affinity: -5.9, partner_rmsd: 0.85, tier: 1 },
    ],
  };
  const model = ctx.buildConsensusFunnelModel(consensusData, []);
  assert.equal(model.points.length, 3);
  const svg = ctx.buildPublicationPlotSvg(model, { width: 860, height: 380 });
  assert.match(svg, /Consensus ≤ 2\.0 Å/);
  assert.match(svg, /Tier 1 \(High\)/);
  assert.match(svg, /#16a34a/);
});

test('Phase 4 Engine Parity model computes Pearson r, MAE, and y = x parity SVG', () => {
  const ctx = loadPlotCtx();
  const rows = [
    { Name: 'lig1', Engine: 'gnina', Record: '1', 'Affinity (kcal/mol)': '-7.0' },
    { Name: 'lig1', Engine: 'gnina', Record: '2', 'Affinity (kcal/mol)': '-5.5' },
    { Name: 'lig1', Engine: 'vina', Record: '1', 'Affinity (kcal/mol)': '-6.8' },
    { Name: 'lig1', Engine: 'vina', Record: '2', 'Affinity (kcal/mol)': '-5.2' },
  ];
  const model = ctx.buildEngineParityModel(rows);
  assert.equal(model.points.length, 2);
  assert.ok(model.pearsonR > 0.99);
  assert.ok(model.mae < 0.3);
  const svg = ctx.buildPublicationPlotSvg(model, { width: 860, height: 380 });
  assert.match(svg, /y = x parity/);
  assert.match(svg, /MAE = /);
});

test('Phase 4 Score Landscape SVG differentiates GNINA circles and Vina diamonds', () => {
  const ctx = loadPlotCtx();
  const model = {
    mode: 'landscape',
    xKey: 'Affinity (kcal/mol)',
    yKey: 'CNNscore',
    points: [
      { idx: 0, x: -6.2, y: 0.91, engine: 'gnina', isTop: true, row: { Engine: 'gnina' } },
      { idx: 1, x: -5.8, y: 0.0, engine: 'vina', isTop: false, row: { Engine: 'vina' } },
    ],
  };
  const svg = ctx.buildPublicationPlotSvg(model, { width: 860, height: 380 });
  assert.match(svg, /<circle class="rs-pt"/);
  assert.match(svg, /<polygon class="rs-pt"/);
  assert.match(svg, /AutoDock Vina/);
});

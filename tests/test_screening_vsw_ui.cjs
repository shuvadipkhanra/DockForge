const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'frontend', 'index.html'), 'utf8');

test('Screening workspace tab and 3-tier VSW setup controls exist', () => {
  assert.match(html, /data-right="screening">Screening<\/button>/);
  assert.match(html, /id="screeningPane"/);
  assert.match(html, /id="vswModeSelect"/);
  assert.match(html, /value="vsw_funnel"/);
  assert.match(html, /value="batch"/);
  assert.match(html, /id="vswPrefilterEnabled"/);
  assert.match(html, /id="vswT1Engine"/);
  assert.match(html, /id="vswT2Cnn"/);
  assert.match(html, /id="vswT3TopN"/);
});

test('Screening campaign monitor, pause/resume/cancel, and SDF export controls exist', () => {
  assert.match(html, /id="vswLaunchBtn"/);
  assert.match(html, /id="vswPauseBtn"/);
  assert.match(html, /id="vswResumeBtn"/);
  assert.match(html, /id="vswCancelBtn"/);
  assert.match(html, /id="vswExportBtn"/);
  assert.match(html, /id="vswFunnelBars"/);
  assert.match(html, /id="vswHitsTable"/);
  assert.match(html, /fetch\('\/api\/v1\/screening'/);
});

test('switchRight includes screening pane and refreshes campaigns', () => {
  assert.match(html, /\['viewer','calibration','results'(?:,'admet')?,'config','files','screening'(?:,'admet')?\]/);
  assert.match(html, /k==='screening'&&typeof refreshScreeningCampaigns==='function'/);
});

test('frontend/index.html inline script parses with zero JS syntax errors', () => {
  const scripts = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)];
  assert.ok(scripts.length >= 1);
  for (const [, body] of scripts) {
    if (body.trim()) new vm.Script(body);
  }
});

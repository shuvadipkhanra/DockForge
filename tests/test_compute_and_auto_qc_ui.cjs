const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'frontend', 'index.html'), 'utf8');

test('Glide-style Compute Settings gear button and popover controls exist', () => {
  assert.match(html, /id="computeSettingsBtn"/);
  assert.match(html, /id="computeSettingsPopover"/);
  assert.match(html, /id="computeHwBadge"/);
  assert.match(html, /data-compute-preset="auto"/);
  assert.match(html, /data-compute-preset="eco"/);
  assert.match(html, /data-compute-preset="custom"/);
  assert.match(html, /id="computeDeviceSelect"/);
  assert.match(html, /id="computeGninaCpu"/);
  assert.match(html, /id="computeVinaCpu"/);
  assert.match(html, /Sequential lock: <strong>ON<\/strong>/);
});

test('buildEnginePayload integrates getComputeOverrides with typeof guard', () => {
  assert.match(html, /function getComputeOverrides\(engineId\)/);
  assert.match(html, /if\(typeof getComputeOverrides==='function'\)/);
  assert.match(html, /if\(engineId!=='vina'&&payload\.device==null&&cov\.device==='cpu'\)payload\.device='cpu';/);
});

test('Auto-run Pre-Docking QC strip and debounced AbortController trigger exist', () => {
  assert.match(html, /id="autoQcStrip"/);
  assert.match(html, /id="autoQcStatus"/);
  assert.match(html, /id="autoQcToggleBtn"/);
  assert.match(html, /id="autoQcDetails"/);
  assert.match(html, /function scheduleAutoInputQc\(delayMs=350\)/);
  assert.match(html, /qcInputAbortCtrl=\(typeof AbortController==='function'\)\?new AbortController\(\):null;/);
  assert.match(html, /scheduleAutoInputQc\(350\);/);
});

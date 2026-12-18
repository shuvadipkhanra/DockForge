const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
const scriptStart = html.lastIndexOf('<script>');
const script = html.slice(scriptStart);

function loadEngineControlCtx(elements) {
  const start = script.indexOf('let availableEngines=null;');
  const end = script.indexOf("if(typeof $==='function'&&$('engineSelect'))", start);
  assert.ok(start > 0 && end > start, 'Engine control slice not found');
  const snippet = script.slice(start, end);
  const ctx = {
    $: (id) => elements[id] || null,
    p: { config: {} },
  };
  vm.createContext(ctx);
  vm.runInContext(snippet, ctx);
  return ctx;
}

test('Phase 2 HTML includes Docking engine dropdown, Multi-docking toggle, and ! info popover', () => {
  assert.match(html, /id="engineSelectorField"\s+hidden/);
  assert.match(html, /id="engineSelect"/);
  assert.match(html, /id="engineMultiToggle"/);
  assert.match(html, /id="engineInfoBtn"[^>]*>!<\/button>/);
  assert.match(html, /id="engineCapabilityHint"/);
});

test('Phase 2 selectedEngineIds and syncEngineSelection handle dropdown and Multi-docking toggle', () => {
  const classes = new Set();
  const elements = {
    engineSelect: { value: 'gnina', disabled: false },
    engineMultiToggle: { checked: true, disabled: false },
    engineMultiRow: { classList: { toggle(c, v) { if (v) classes.add(c); else classes.delete(c); } } },
    dockBtn: { textContent: 'Run GNINA' },
    engineCapabilityHint: { textContent: '' },
    configFields: null,
  };
  const ctx = loadEngineControlCtx(elements);

  // Multi-docking ON -> queues both engines and disables single-engine dropdown
  assert.deepEqual([...ctx.selectedEngineIds()], ['gnina', 'vina']);
  ctx.syncEngineSelection('gnina');
  assert.equal(elements.dockBtn.textContent, 'Run Multi-Engine (2)');
  assert.equal(elements.engineSelect.disabled, true);
  assert.ok(classes.has('is-on'));
  assert.match(elements.engineCapabilityHint.textContent, /Sequential multi-engine queue/);

  // Multi-docking OFF + Vina selected
  elements.engineMultiToggle.checked = false;
  elements.engineSelect.value = 'vina';
  assert.deepEqual([...ctx.selectedEngineIds()], ['vina']);
  ctx.syncEngineSelection('vina');
  assert.equal(elements.dockBtn.textContent, 'Run Vina');
  assert.equal(elements.engineSelect.disabled, false);
  assert.ok(!classes.has('is-on'));

  // Multi-docking OFF + GNINA selected
  elements.engineSelect.value = 'gnina';
  assert.deepEqual([...ctx.selectedEngineIds()], ['gnina']);
  ctx.syncEngineSelection('gnina');
  assert.equal(elements.dockBtn.textContent, 'Run GNINA');
});

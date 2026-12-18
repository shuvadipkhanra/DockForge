const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '../frontend/index.html'), 'utf8');
const code = html.slice(html.indexOf('async function applyEngineOutput('), html.indexOf('async function runDocking('));
const PID = '11111111-1111-4111-8111-111111111111';
const OTHER = '22222222-2222-4222-8222-222222222222';

function makeContext(response) {
  const p = { id: PID, files: [], original_files: [], rows: [], demo: false };
  const calls = [], notices = [], buttons = [], nodes = [];
  const element = (tag, text) => {
    const node = { tag, text, style: {}, children: [], append(...c) { this.children.push(...c); } };
    nodes.push(node);
    return node;
  };
  const context = {
    p, TextEncoder, visibleCols: new Set(['old']), sort: { col: 'x' },
    dirty() { calls.push('dirty'); },
    renderFilesLists() { calls.push('renderFilesLists'); },
    renderSelections() { calls.push('renderSelections'); },
    renderResults() { calls.push('renderResults'); },
    renderFiles() { calls.push('renderFiles'); },
    switchRight(tab) { calls.push('switchRight:' + tab); },
    engineAPI: async (url) => { calls.push('api:' + url); return response; },
    toast: (m) => notices.push(m),
    el: element,
    button: (label, fn) => { buttons.push({ label, fn }); return element('button', label); },
    modal() {},
    $: () => ({ open: false }),
    stopEnginePoll() {},
    activeEngineJobId: null,
    setInterval() { throw Error('unexpected timer'); },
  };
  vm.createContext(context);
  vm.runInContext(code, context);
  return { context, p, calls, notices, buttons, nodes };
}

test('verified job exposes Load poses button and populates project records', async () => {
  const sdf = 'Pose1\n\n\n$$$$\n';
  const res = {
    job_id: 'job-1',
    project_id: PID,
    association_verified: true,
    output_name: 'docked-job-1.sdf',
    sdf_text: sdf,
    sdf_size: sdf.length,
    sdf_base64: Buffer.from(sdf).toString('base64'),
    sdf_sha256: 'abc123',
    rows: [{ Record: '1', 'Pose #': '1', Name: 'Pose1', 'Affinity (kcal/mol)': '-6.33', CNNscore: '0.9254', CNNaffinity: '4.018', File: 'docked-job-1.sdf' }],
  };
  const { context, p, calls, buttons } = makeContext(res);
  const job = { id: 'job-1', status: 'succeeded', spec: { project_id: PID } };

  context.renderEngineJobModal(job, 'ok');
  assert.ok(buttons.some((b) => b.label === 'Load poses into project'));

  await context.applyEngineOutput('job-1', job);
  assert.equal(p.files.length, 1);
  assert.equal(p.files[0].role, 'output');
  assert.equal(p.files[0].name, 'docked-job-1.sdf');
  assert.equal(p.original_files.length, 1);
  assert.equal(p.original_files[0].file_id, p.files[0].id);
  assert.equal(p.original_files[0].sha256, 'abc123');
  assert.equal(p.rows.length, 1);
  assert.equal(p.rows[0].CNNscore, '0.9254');
  assert.ok(calls.includes('switchRight:results'));
});

test('foreign job spec is rejected before fetching output', async () => {
  const { context, p, calls, buttons } = makeContext({});
  const foreignJob = { id: 'job-2', status: 'succeeded', spec: { project_id: OTHER } };
  context.renderEngineJobModal(foreignJob, 'ok');
  assert.ok(!buttons.some((b) => /load poses/i.test(b.label)));
  await assert.rejects(context.applyEngineOutput('job-2', foreignJob), /unverified/i);
  assert.equal(calls.filter((c) => c.startsWith('api:')).length, 0);
  assert.equal(p.files.length, 0);
});

test('Live Monitoring dock renders 6 state chips, supports minimize/reopen, and updates Mol* UI-only feedback', async () => {
  const makeRichNode = (tag, text = '') => {
    const classes = new Set();
    return {
      tag, text, textContent: text, innerHTML: '', hidden: false, disabled: false,
      dataset: {}, style: {}, attrs: {}, children: [],
      classList: {
        add(c) { classes.add(c); },
        remove(c) { classes.delete(c); },
        toggle(c, f) { if (f === undefined ? !classes.has(c) : f) classes.add(c); else classes.delete(c); },
        contains(c) { return classes.has(c); },
      },
      setAttribute(k, v) { this.attrs[k] = v; },
      append(...c) { this.children.push(...c); },
      replaceChildren(...c) { this.children = [...c]; },
    };
  };
  const dom = {
    engineMonitorDock: makeRichNode('aside'),
    liveMonitorBtn: makeRichNode('button'),
    molRunOverlay: makeRichNode('div'),
    molReadyBanner: makeRichNode('div'),
    recSelect: { value: 'rec-1' },
    poseSelect: { options: [{ value: 'f1|0', textContent: 'docked.sdf · record 1 · Top pose' }], selectedIndex: 0 },
    modal: { open: false },
  };
  dom.engineMonitorDock.hidden = dom.liveMonitorBtn.hidden = dom.molRunOverlay.hidden = dom.molReadyBanner.hidden = true;
  const pObj = { id: PID, files: [{ id: 'rec-1', name: 'apo.pdb', role: 'receptor' }], original_files: [], rows: [], demo: false };
  const buttons = [];
  const ctx = {
    p: pObj, TextEncoder, visibleCols: null, sort: {},
    dirty() {}, renderFilesLists() {}, renderSelections() {}, renderResults() {}, renderFiles() {},
    engineAPI: async () => ({}), toast() {}, modal() {}, stopEnginePoll() {}, activeEngineJobId: 'job-live',
    $: (id) => dom[id] || null,
    el: (tag, text, cls) => { const n = makeRichNode(tag, text || ''); if (cls) n.className = cls; return n; },
    button: (label, fn) => { const b = makeRichNode('button', label); b.onclick = fn; buttons.push({ label, fn, node: b }); return b; },
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);

  // 1) Running state opens dock, exposes 6 state chips, and shows Mol* UI-only overlay
  vm.runInContext('engineMonitorState.open = true; engineMonitorState.minimized = false;', ctx);
  ctx.renderEngineJobModal({ id: 'job-live', status: 'running', spec: { project_id: PID } }, '****', 40);
  assert.equal(dom.engineMonitorDock.hidden, false);
  assert.equal(dom.liveMonitorBtn.hidden, false);
  assert.equal(dom.liveMonitorBtn.dataset.state, 'running');
  assert.equal(dom.molRunOverlay.hidden, false);
  assert.equal(dom.molReadyBanner.hidden, true);
  assert.equal(pObj.files.length, 1); // no fabricated structures during active run

  const allNodes = [];
  const walk = (n) => { if (!n || typeof n !== 'object') return; allNodes.push(n); if (Array.isArray(n.children)) n.children.forEach(walk); };
  walk(dom.engineMonitorDock);
  const chipStates = allNodes.filter((n) => n.className && String(n.className).split(/\s+/).includes('mon-chip')).map((n) => n.dataset.state);
  assert.deepEqual(chipStates, ['queued', 'running', 'succeeded', 'failed', 'paused', 'cancelled']);

  // 2) Minimize hides dock while Live Monitoring button remains active and reopens it
  const minBtn = buttons.find((b) => b.label === 'Minimize');
  assert.ok(minBtn);
  minBtn.fn();
  assert.equal(dom.engineMonitorDock.hidden, true);
  assert.equal(dom.liveMonitorBtn.hidden, false);
  dom.liveMonitorBtn.onclick();
  assert.equal(dom.engineMonitorDock.hidden, false);

  // 3) Verified succeeded state hides running overlay and reveals Mol* Top pose available banner
  ctx.renderEngineJobModal({ id: 'job-live', status: 'succeeded', spec: { project_id: PID } }, '   1 -6.10 0.05 0.9100 3.850', 100);
  assert.equal(dom.molRunOverlay.hidden, true);
  assert.equal(dom.molReadyBanner.hidden, false);
  assert.equal(dom.liveMonitorBtn.dataset.state, 'succeeded');
});

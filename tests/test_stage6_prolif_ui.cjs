const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs'), vm = require('node:vm'), path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '../frontend/index.html'), 'utf8');
const start = html.indexOf('/* === Stage 6: Isolated ProLIF 2D Interaction Diagram Integration === */');
const end = html.indexOf('/* === End Stage 6 === */', start);
const code = html.slice(start, end);

function makeNode(tag, text) {
  return {
    tag, text, textContent: text || '', value: '', hidden: false, disabled: false,
    dataset: {}, style: {}, attrs: {}, children: [],
    setAttribute(k, v) { this.attrs[k] = v; },
    append(...c) { this.children.push(...c); },
    replaceChildren(...c) { this.children = [...c]; },
  };
}

test('Stage 6 v1.2.0: Scientific mode, auto-ProLIF 2D view, Interactions data tab, and workspace switcher', async () => {
  const nodes = {
    prolifAnalyzeBtn: makeNode('button', 'Analyze ProLIF'),
    figureCanvas: makeNode('div'), figureEmpty: makeNode('div'), figureStatus: makeNode('div'),
    interactionsPanel: makeNode('div'), scientificWorkspaceBar: makeNode('div'), wsPathInput: makeNode('input'),
    viz3d: makeNode('button', '3D'), viz2d: makeNode('button', '2D'), vizSplit: makeNode('button', 'Split'),
    vizInteractions: makeNode('button', 'Interactions'),
    recSelect: { value: 'rec-1' }, poseSelect: { value: 'lig-1|0' },
  };
  nodes.prolifAnalyzeBtn.hidden = nodes.interactionsPanel.hidden = nodes.scientificWorkspaceBar.hidden = nodes.vizInteractions.hidden = true;
  const visualPanels = makeNode('div'), modeTag = makeNode('span', 'FastAPI · Review only'), body = { dataset: {} }, notices = [];
  const sampleResult = {
    prolif_version: '2.2.1',
    poses: [{
      pose: 1, name: '4jx9', interaction_count: 2,
      interactions: [{ residue: 'ASN70.A', type: 'HBDonor', distance_angstrom: 3.004 }, { residue: 'ASN12.A', type: 'VdWContact', distance_angstrom: 2.60 }],
      diagram_2d: { width: 800, height: 600, callout_count: 2, svg: '<svg xmlns="http://www.w3.org/2000/svg"></svg>' },
    }],
  };
  let analyzeCalls = 0;
  const ctx = {
    p: { id: 'proj-1', name: 'TestProj', files: [{ id: 'rec-1', name: 'apo.pdb', data: 'ATOM\n' }, { id: 'lig-1', name: 'docked.sdf', data: 'Pose1\n$$$$\n' }] },
    TextEncoder,
    document: { body, title: '', querySelector: (sel) => (sel === '.compact-brand .tag' ? modeTag : sel === '.visual-panels' ? visualPanels : null) },
    bytesToBase64: (b) => Buffer.from(b).toString('base64'),
    $: (id) => nodes[id] || null, el: makeNode, toast: (m) => notices.push(m),
    fetch: async (url) => {
      if (url === '/api/v1/prolif/status') return { ok: true, json: async () => ({ configured: true }) };
      if (url === '/api/v1/health') return { ok: true, json: async () => ({ engine_execution: true }) };
      if (url === '/api/v1/workspace') return { ok: true, json: async () => ({ location: '/home/shuvadip/GNINA-Studio-Projects' }) };
      if (url === '/api/v1/prolif/analyze') { analyzeCalls++; return { ok: true, json: async () => sampleResult }; }
      throw Error('unexpected url: ' + url);
    },
  };
  vm.createContext(ctx); vm.runInContext(code, ctx);
  assert.equal(await ctx.checkProlifStatus(), true);
  assert.equal(await ctx.syncScientificBadge(), true);
  assert.equal(body.dataset.scientific, 'true');
  assert.equal(modeTag.textContent, 'Scientific mode');
  assert.equal(nodes.wsPathInput.value, '/home/shuvadip/GNINA-Studio-Projects');
  assert.equal(nodes.vizInteractions.hidden, false);
  await ctx.runProlifAnalysis();
  await ctx.runProlifAnalysis();
  assert.equal(analyzeCalls, 1);
  assert.equal(nodes.figureCanvas.children[0].children[0].children.map((b) => b.id).join(','), ',,prolifOpenTable');
  ctx.activateInteractionsView();
  assert.equal(visualPanels.dataset.mode, 'interactions');
  assert.equal(nodes.interactionsPanel.hidden, false);
  assert.equal(nodes.vizInteractions.attrs['aria-pressed'], 'true');
});

test('Stage 6 residue focus toggles 2D classes, queues pending 3D focus in 2D mode, and clears on reset', () => {
  const pillClasses = new Set();
  const pill = {
    attrs: { 'data-residue': 'ASN70.A', 'data-idx': '0' },
    style: {},
    classes: pillClasses,
    listeners: {},
    getAttribute(k) { return this.attrs[k] ?? null; },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    classList: {
      toggle(cls, force) {
        if (force === undefined) { if (pillClasses.has(cls)) pillClasses.delete(cls); else pillClasses.add(cls); }
        else if (force) pillClasses.add(cls);
        else pillClasses.delete(cls);
      },
      contains(cls) { return pillClasses.has(cls); },
    },
  };
  const lineClasses = new Set();
  const line = {
    attrs: { 'data-idx': '0' },
    classes: lineClasses,
    getAttribute(k) { return this.attrs[k] ?? null; },
    classList: {
      toggle(cls, force) {
        if (force) lineClasses.add(cls); else lineClasses.delete(cls);
      },
      contains(cls) { return lineClasses.has(cls); },
    },
  };
  const statusNode = { textContent: '' };
  const panels = { dataset: { mode: '2d' } };
  const ctx = {
    document: {
      querySelectorAll(sel) {
        if (sel === '.prolif-contact') return [pill];
        if (sel.startsWith('.prolif-line')) return [line];
        return [];
      },
      querySelector(sel) {
        if (sel === '.visual-panels') return panels;
        return null;
      },
    },
    $: (id) => (id === 'figureStatus' ? statusNode : null),
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  const focused = ctx.setFocusedProlifResidue('ASN70.A');
  assert.equal(focused.label, 'ASN70.A');
  assert.equal(pill.classes.has('is-focused'), true);
  assert.equal(line.classes.has('is-focused'), true);
  assert.match(statusNode.textContent, /ASN70\.A/);

  // Clicking same residue again clears focus
  ctx.setFocusedProlifResidue('ASN70.A');
  assert.equal(pill.classes.has('is-focused'), false);
  assert.equal(line.classes.has('is-focused'), false);
});

test('Stage 6 applyMolstarResidueFocus builds element-loci, focuses camera, and clears on unfocus', () => {
  const focusedLoci = [];
  const cameraLoci = [];
  let focusCleared = 0, cameraResets = 0;
  const mockUnit = {
    elements: [0, 1, 2],
    model: {
      atomicHierarchy: {
        residueAtomSegments: { index: [0, 1, 1] },
        residues: {
          auth_seq_id: { value: (r) => (r === 1 ? 22 : 10) },
          label_seq_id: { value: (r) => (r === 1 ? 22 : 10) },
        },
        chainAtomSegments: { index: [0, 0, 0] },
        chains: {
          auth_asym_id: { value: () => 'A' },
          label_asym_id: { value: () => 'A' },
        },
      },
    },
  };
  const mockStructure = { units: [mockUnit] };
  const ctx = {
    viewer: {
      plugin: {
        managers: {
          structure: {
            hierarchy: { current: { structures: [{ cell: { obj: { data: mockStructure } } }] } },
            focus: {
              setFromLoci: (loci) => focusedLoci.push(loci),
              clear: () => { focusCleared++; },
            },
          },
          camera: {
            focusLoci: (loci) => cameraLoci.push(loci),
          },
        },
        canvas3d: {
          requestCameraReset: () => { cameraResets++; },
        },
      },
    },
    $: () => ({ style: { visibility: 'visible' }, textContent: '' }),
    document: { querySelectorAll: () => [], querySelector: () => null },
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);

  ctx.setFocusedProlifResidue('HIS22.A');
  assert.equal(focusedLoci.length, 1);
  assert.equal(cameraLoci.length, 1);
  assert.equal(focusedLoci[0].kind, 'element-loci');
  assert.deepEqual(Array.from(focusedLoci[0].elements[0].indices), [1, 2]);

  // Toggle same residue off -> clears Mol* focus and resets camera
  ctx.setFocusedProlifResidue('HIS22.A');
  assert.equal(focusCleared, 1);
  assert.equal(cameraResets, 1);
});

test('Stage 6 2D focus sync updates focus chip and highlights matching residue pill', () => {
  const pillClasses = new Set();
  const pill = {
    getAttribute: (k) => (k === 'data-prolif-residue' ? 'TYR17.A' : null),
    classList: {
      toggle: (cls, force) => {
        if (force) pillClasses.add(cls);
        else pillClasses.delete(cls);
      },
    },
  };
  let chipHidden = true;
  let chipText = '';
  const chip = {
    get hidden() { return chipHidden; },
    set hidden(v) { chipHidden = Boolean(v); },
    appendChild: () => {},
  };
  const chipLabel = {
    get textContent() { return chipText; },
    set textContent(v) { chipText = String(v); },
  };
  const ctx = {
    viewer: null,
    lastProlifData: { poses: [{ interactions: [{ residue: 'TYR17.A', type: 'HBond', distance_angstrom: 2.91 }] }] },
    $: () => ({ style: { visibility: 'hidden' }, textContent: '' }),
    document: {
      getElementById: (id) => (id === 'prolifFocusChip' ? chip : id === 'prolifFocusChipLabel' ? chipLabel : null),
      querySelector: () => null,
      querySelectorAll: (sel) => (sel.includes('data-prolif-residue') ? [pill] : []),
      createElement: () => ({ style: {}, classList: { toggle: () => {} }, appendChild: () => {}, setAttribute: () => {}, addEventListener: () => {} }),
    },
  };
  vm.createContext(ctx);
  vm.runInContext(code, ctx);

  ctx.setFocusedProlifResidue('TYR17.A');
  assert.equal(chipHidden, false);
  assert.match(chipText, /TYR17\.A/);
  assert.equal(pillClasses.has('prolif-2d-active'), true);
  assert.equal(pillClasses.has('prolif-2d-dimmed'), false);

  ctx.setFocusedProlifResidue(null);
  assert.equal(chipHidden, true);
  assert.equal(pillClasses.has('prolif-2d-active'), false);
});

test('Stage 6 _enhanceLignetworkHtml injects full-height fit styles and PNG/SVG export bridge', () => {
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(code, ctx);
  const raw = '<html><head><title>Lig</title></head><body><div id="lignetwork"></div></body></html>';
  const out = ctx._enhanceLignetworkHtml(raw);
  assert.match(out, /id="gninaLigNetFit"/);
  assert.match(out, /flex:1 1 auto!important/);
  assert.match(out, /prolif-lignet-export/);
  assert.match(out, /prolif-lignet-focus/);
});

test('Stage 6 getActivePoseExportRecord resolves selected docked pose subrecord', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('function getActivePoseExportRecord(');
  const end = fullHtml.indexOf('async function showPoseDownloads()');
  assert.ok(start !== -1 && end > start, 'getActivePoseExportRecord block should exist in frontend/index.html');
  const helperCode = fullHtml.slice(start, end);
  const ctx = {
    $: (id) => (id === 'poseSelect' ? { value: 'lig1|1' } : { value: '' }),
    structureParts: (f) => String(f.data).split('$$$$').map(x => x.trim()).filter(Boolean).map(x => x + '\n$$$$\n'),
    formatFor: () => 'sdf',
    safeDownloadName: (n) => n,
  };
  vm.createContext(ctx);
  vm.runInContext(helperCode, ctx);
  const owner = {
    files: [{ id: 'lig1', name: 'docked-1f18463f.sdf', role: 'output', data: 'POSE1\n$$$$\nPOSE2\n$$$$\n' }],
  };
  const rec = ctx.getActivePoseExportRecord(owner);
  assert.ok(rec);
  assert.equal(rec.poseNumber, 2);
  assert.equal(rec.ext, 'sdf');
  assert.equal(rec.filename, 'docked-1f18463f_pose2.sdf');
  assert.match(rec.data, /^POSE2/);
});

test('Stage 6 buildComplexPdb merges receptor PDB and SDF V2000 pose with HETATM and CONECT', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('function getActivePoseExportRecord(');
  const end = fullHtml.indexOf('async function showPoseDownloads()');
  const ctx = { safeDownloadName: (n) => n };
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  const recPdb = [
    'ATOM      1  N   ALA A   1       1.000   2.000   3.000  1.00 10.00           N',
    'ATOM      2  CA  ALA A   1       2.000   2.000   3.000  1.00 10.00           C',
    'END',
  ].join('\n');
  const sdfPose = [
    'lig1',
    '  GNINA',
    '',
    '  2  1  0  0  0  0  0  0  0  0999 V2000',
    '   10.1234   20.5678   30.9012 C   0  0  0  0  0  0  0  0  0  0  0  0',
    '   11.1234   20.5678   30.9012 O   0  0  0  0  0  0  0  0  0  0  0  0',
    '  1  2  2  0  0  0  0',
    'M  END',
    '$$$$',
  ].join('\n');

  const out = ctx.buildComplexPdb(recPdb, { file: { name: 'docked.sdf' }, poseNumber: 1, ext: 'sdf', data: sdfPose }, 'apo.pdb');
  assert.match(out, /^REMARK   1 Complex exported by GNINA Studio/);
  assert.match(out, /ATOM      2  CA  ALA A   1/);
  assert.match(out, /HETATM    3  C1  LIG L   1      10\.123  20\.568  30\.901  1\.00  0\.00           C/);
  assert.match(out, /HETATM    4  O1  LIG L   1      11\.123  20\.568  30\.901  1\.00  0\.00           O/);
  assert.match(out, /CONECT    3    4/);
  assert.match(out, /CONECT    4    3/);
  assert.match(out, /\nEND\n$/);
});

test('Stage 6 _buildZipBytes creates valid ZIP header and buildPymolScript highlights interacting residues', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('const _CRC32_TABLE=');
  const end = fullHtml.indexOf('async function showPoseDownloads()');
  const ctx = { TextEncoder, Uint8Array, Uint32Array, DataView };
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  const zip = ctx._buildZipBytes([{ name: 'hello.txt', data: 'world' }]);
  assert.equal(zip[0], 0x50); // 'P'
  assert.equal(zip[1], 0x4b); // 'K'
  assert.equal(zip[2], 0x03);
  assert.equal(zip[3], 0x04);
  assert.ok(Buffer.from(zip).includes(Buffer.from('hello.txt')));
  assert.ok(Buffer.from(zip).includes(Buffer.from('world')));

  const pml = ctx.buildPymolScript('apo_pose1_complex.pdb', {
    interactions: [{ residue: 'HIS25.A' }, { residue: 'TYR71.A' }, { residue: 'HIS25.A' }],
  });
  assert.match(pml, /load apo_pose1_complex\.pdb, complex/);
  assert.match(pml, /chain A and resi 25\+71/);
  assert.match(pml, /distance contacts, ligand, interacting/);
});

test('Stage 6 buildIfpMatrixModel computes residue conservation, scores, and CSV output', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('let interactionsSubMode=');
  const end = fullHtml.indexOf('function renderInteractionsPanel(');
  assert.ok(start !== -1 && end > start, 'IFP matrix helper block should exist');
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  const poses = [
    { pose: 1, name: 'lig', interactions: [{ residue: 'HIS25.A', residue_number: 25, type: 'HBDonor', distance_angstrom: 2.8 }, { residue: 'TYR71.A', residue_number: 71, type: 'PiStacking', distance_angstrom: 4.1 }] },
    { pose: 2, name: 'lig', interactions: [{ residue: 'HIS25.A', residue_number: 25, type: 'HBDonor', distance_angstrom: 2.9 }, { residue: 'ASN15.A', residue_number: 15, type: 'VdWContact', distance_angstrom: 3.4 }] },
  ];
  const model = ctx.buildIfpMatrixModel(poses, {
    sortBy: 'conservation',
    scoreFn: (pNum) => (pNum === 1 ? { CNNscore: '0.88', CNNaffinity: '7.10', Energy: '-8.20' } : { CNNscore: '0.72', CNNaffinity: '6.40', Energy: '-7.50' }),
  });
  assert.equal(model.rows.length, 2);
  assert.deepEqual(Array.from(model.scoreCols), ['CNNscore', 'CNNaffinity', 'Energy']);
  assert.equal(model.residues[0].residue, 'HIS25.A');
  assert.equal(model.residues[0].conservationPct, 100);
  const csv = ctx._ifpMatrixToDelimited(model, ',');
  assert.match(csv, /^Pose,CNNscore,CNNaffinity,Energy,Contacts,HIS25\.A,ASN15\.A,TYR71\.A/);
  assert.match(csv, /Pose 1,0\.88,7\.10,-8\.20,2,HBDonor,,PiStacking/);
});

test('Stage 6 3D quick controls collect unique ProLIF specs and match receptor unit indices', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const pStart = fullHtml.indexOf('function parseResidueSpec(');
  const pEnd = fullHtml.indexOf('function applyMolstarResidueFocus(');
  const qStart = fullHtml.indexOf('let molstarAllContactsActive=');
  const qEnd = fullHtml.indexOf('function flushPendingMolstarFocus(');
  assert.ok(pStart !== -1 && qStart !== -1 && qEnd > qStart, '3D quick control helpers should exist');
  const ctx = { Int32Array };
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(pStart, pEnd) + '\n' + fullHtml.slice(qStart, qEnd), ctx);

  const specs = ctx._collectProlifResidueSpecs({
    poses: [{ interactions: [{ residue: 'TYR68.A', type: 'PiStacking' }, { residue: 'TYR68.A', type: 'Hydrophobic' }, { residue: 'ASN70.A', type: 'HBAcceptor' }] }],
  });
  assert.equal(specs.length, 2);
  assert.equal(specs[0].resNum, 68);
  assert.equal(specs[1].resNum, 70);

  const fakeStructure = {
    units: [{
      elements: [0, 1, 2],
      model: {
        atomicHierarchy: {
          residueAtomSegments: { index: [0, 1, 2] },
          residues: { auth_seq_id: { value: (i) => [68, 69, 70][i] }, label_seq_id: { value: (i) => [68, 69, 70][i] } },
          chainAtomSegments: { index: [0, 0, 0] },
          chains: { auth_asym_id: { value: () => 'A' }, label_asym_id: { value: () => 'A' } },
        },
      },
    }],
  };
  const elems = ctx._matchMolstarResidueElements(fakeStructure, specs);
  assert.equal(elems.length, 1);
  assert.deepEqual(Array.from(elems[0].indices), [0, 2]);
});

test('Stage 6 toggleMolstarResidueLabels adds and clears 3D labels for interacting residues', async () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const pStart = fullHtml.indexOf('function parseResidueSpec(');
  const pEnd = fullHtml.indexOf('function applyMolstarResidueFocus(');
  const qStart = fullHtml.indexOf('let molstarAllContactsActive=');
  const qEnd = fullHtml.indexOf('function flushPendingMolstarFocus(');
  const labelsState = [];
  const deleted = [];
  const cells = new Map();
  const fakeStructure = {
    units: [{
      elements: [0, 1],
      model: {
        atomicHierarchy: {
          residueAtomSegments: { index: [0, 1] },
          residues: { auth_seq_id: { value: (i) => [68, 70][i] }, label_seq_id: { value: (i) => [68, 70][i] } },
          chainAtomSegments: { index: [0, 0] },
          chains: { auth_asym_id: { value: () => 'A' }, label_asym_id: { value: () => 'A' } },
        },
      },
    }],
  };
  const btnAttrs = {};
  const ctx = {
    Int32Array,
    viewerBusy: false,
    toast: () => {},
    $: (id) => (id === 'molhost' ? { style: { visibility: 'visible' } } : { setAttribute: (k, v) => { btnAttrs[id + ':' + k] = v; } }),
    _makeMolstarLoci: (structure, elements) => ({ structure, elements }),
    lastProlifData: { poses: [{ interactions: [{ residue: 'TYR68.A', type: 'PiStacking' }, { residue: 'ASN70.A', type: 'HBAcceptor' }] }] },
    viewer: {
      plugin: {
        state: { data: { cells } },
        build: () => ({ delete: (ref) => { deleted.push(ref); cells.delete(ref); }, commit: async () => {} }),
        managers: {
          structure: {
            hierarchy: { current: { structures: [{ cell: { obj: { data: fakeStructure } } }] } },
            measurement: {
              state: { labels: labelsState },
              addLabel: async () => {
                const ref = 'lbl_' + (labelsState.length + 1);
                cells.set(ref, {});
                labelsState.push({ transform: { ref } });
              },
            },
          },
        },
      },
    },
  };
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(pStart, pEnd) + '\n' + fullHtml.slice(qStart, qEnd), ctx);

  assert.equal(await ctx.toggleMolstarResidueLabels(), true);
  assert.equal(labelsState.length, 2);
  assert.equal(btnAttrs['molLabelsBtn:aria-pressed'], 'true');

  assert.equal(await ctx.toggleMolstarResidueLabels(), true);
  assert.deepEqual(deleted, ['lbl_1', 'lbl_2']);
  assert.equal(btnAttrs['molLabelsBtn:aria-pressed'], 'false');
});

test('Stage 6 syncPoseViewGating disables Pose View and hides molQuickBar before docking', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('function hasDockedResults(');
  const end = fullHtml.indexOf('function _syncMolQuickBarButtons(');
  assert.ok(start !== -1 && end > start, 'syncPoseViewGating helpers should exist');

  const poseBtn = { disabled: false, title: '', classList: { contains: () => false, remove: () => {} } };
  const qb = { hidden: false };
  const poseSel = { value: '' };
  const ctx = {
    document: { querySelector: (sel) => (sel.includes('Pose review') ? poseBtn : null) },
    $: (id) => (id === 'molQuickBar' ? qb : id === 'poseSelect' ? poseSel : null),
    p: { mode: 'Docking project', demo: false, rows: [], files: [{ id: 'r1', role: 'receptor' }, { id: 'l1', role: 'ligands' }] },
  };
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  // Before docking (receptor + input ligand only)
  assert.equal(ctx.syncPoseViewGating(), false);
  assert.equal(poseBtn.disabled, true);
  assert.equal(qb.hidden, true);

  // After docking (output file exists, no pose selected yet)
  ctx.p.files.push({ id: 'o1', role: 'output' });
  assert.equal(ctx.syncPoseViewGating(), true);
  assert.equal(poseBtn.disabled, false);
  assert.equal(qb.hidden, true);

  // After docking with pose selected
  poseSel.value = 'o1|0';
  assert.equal(ctx.syncPoseViewGating(), true);
  assert.equal(qb.hidden, false);
});

test('Stage 6 buildIfpMatrixSvg and buildPoseSummaryReportHtml produce valid self-contained outputs', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('let interactionsSubMode=');
  const end = fullHtml.indexOf('function _renderIfpMatrixBody(');
  assert.ok(start !== -1 && end > start, 'IFP SVG and summary report helpers should exist');
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  const poses = [
    { pose: 1, name: 's1.pdb', interactions: [{ residue: 'TYR68.A', residue_number: 68, type: 'PiStacking', distance_angstrom: 3.8 }, { residue: 'ASN70.A', residue_number: 70, type: 'HBAcceptor', distance_angstrom: 2.9 }] },
    { pose: 2, name: 's1.pdb', interactions: [{ residue: 'TYR68.A', residue_number: 68, type: 'Hydrophobic', distance_angstrom: 4.1 }] },
  ];
  const model = ctx.buildIfpMatrixModel(poses, {
    sortBy: 'conservation',
    scoreFn: (pNum) => (pNum === 1 ? { CNNscore: '0.75', CNNaffinity: '4.25', Energy: '-5.91' } : { CNNscore: '0.63', CNNaffinity: '4.16', Energy: '-5.70' }),
  });

  const { svg, width, height } = ctx.buildIfpMatrixSvg(model, { receptor: 'apo.pdb', ligand: 'docked.sdf' });
  assert.ok(width >= 640 && height > 150);
  assert.match(svg, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg"/);
  assert.match(svg, /TYR68\.A/);
  assert.match(svg, /100%/);
  assert.match(svg, /CNNscore/);

  const html = ctx.buildPoseSummaryReportHtml({
    projectName: 'Storage-Test-02',
    receptorName: 'apo.pdb',
    ligandName: 'docked.sdf',
    poseNumber: 1,
    prolifVersion: '2.2.1',
    scores: { CNNscore: '0.75', CNNaffinity: '4.25', Energy: '-5.91' },
    snapshot3dUri: 'data:image/png;base64,AAAA',
    diagram2dSvg: '<svg><circle r="5"/></svg>',
    interactions: poses[0].interactions,
  });
  assert.match(html, /Storage-Test-02 — Pose Summary Report/);
  assert.match(html, /0\.75/);
  assert.match(html, /TYR68\.A/);
  assert.match(html, /data:image\/png;base64,AAAA/);
  assert.match(html, /<svg><circle r="5"\/><\/svg>/);
});

test('Stage 6 sortInteractionsRows sorts numerically by residue, alphabetically by type, and by distance', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('function _extractResNum(');
  const end = fullHtml.indexOf('function renderInteractionsPanel(');
  assert.ok(start !== -1 && end > start, 'sortInteractionsRows helper should exist');
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  const sample = [
    { residue: 'TYR68.A', type: 'PiStacking', distance_angstrom: 3.80 },
    { residue: 'ASN12.A', type: 'VdWContact', distance_angstrom: 2.07 },
    { residue: 'HIS22.A', type: 'HBDonor', distance_angstrom: 2.78 },
  ];

  assert.deepEqual(ctx.sortInteractionsRows(sample, { key: 'residue', dir: 1 }).map((r) => r.residue), ['ASN12.A', 'HIS22.A', 'TYR68.A']);
  assert.deepEqual(ctx.sortInteractionsRows(sample, { key: 'residue', dir: -1 }).map((r) => r.residue), ['TYR68.A', 'HIS22.A', 'ASN12.A']);
  assert.deepEqual(ctx.sortInteractionsRows(sample, { key: 'type', dir: 1 }).map((r) => r.type), ['HBDonor', 'PiStacking', 'VdWContact']);
  assert.deepEqual(ctx.sortInteractionsRows(sample, { key: 'distance', dir: 1 }).map((r) => r.distance_angstrom), [2.07, 2.78, 3.80]);
});

test('Stage 6 Results scatter plot model/SVG and upgraded PyMOL script work cleanly', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');

  // 1) Scatter plot model & SVG
  const sStart = fullHtml.indexOf('function _escXml(');
  const sEnd = fullHtml.indexOf('function buildIfpMatrixSvg(');
  assert.ok(sStart !== -1 && sEnd > sStart, 'Results scatter helpers should exist');
  const sCtx = {};
  vm.createContext(sCtx);
  vm.runInContext(fullHtml.slice(sStart, sEnd), sCtx);

  const rows = [
    { File: 'lig1.sdf', Record: '1', Energy: '-7.80', CNNscore: '0.88', CNNaffinity: '6.12' },
    { File: 'lig1.sdf', Record: '2', Energy: '-6.90', CNNscore: '0.62', CNNaffinity: '5.40' },
    { File: 'lig2.sdf', Record: '1', Energy: '-8.20', CNNscore: '0.91', CNNaffinity: '6.55' },
  ];
  const model = sCtx.buildResultsScatterModel(rows, { isTopFn: (r) => r.Record === '1' });
  assert.equal(model.xKey, 'Energy');
  assert.equal(model.yKey, 'CNNscore');
  assert.equal(model.points.length, 3);
  assert.equal(model.points.filter((p) => p.isTop).length, 2);

  const svg = sCtx.buildResultsScatterSvg(model);
  assert.match(svg, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg"/);
  assert.match(svg, /Energy/);
  assert.match(svg, /CNNscore/);
  assert.match(svg, /data-pt-idx="2"/);

  // 2) Upgraded PyMOL script
  const pStart = fullHtml.indexOf('function buildPymolScript(');
  const pEnd = fullHtml.indexOf('function _interactionsToDelimited(');
  assert.ok(pStart !== -1 && pEnd > pStart, 'buildPymolScript should exist');
  const pCtx = {};
  vm.createContext(pCtx);
  vm.runInContext(fullHtml.slice(pStart, pEnd), pCtx);

  const pml = pCtx.buildPymolScript('apo_pose1.pdb', {
    interactions: [{ residue: 'TYR68.A', type: 'PiStacking' }, { residue: 'ASN70.A', type: 'HBAcceptor' }],
  });
  assert.match(pml, /load apo_pose1\.pdb, complex/);
  assert.match(pml, /set_color gnina_contact/);
  assert.match(pml, /create receptor_surface/);
  assert.match(pml, /set label_bg_color, white/);
  assert.match(pml, /select interacting, complex and \(\(chain A and resi 68\+70\)\)/);
  assert.match(pml, /# png apo_pose1_3d_600dpi\.png, dpi=600/);
});

test('Stage 6 formatInputQcItems and formatPoseQcBadges map QC payloads to pass/warn/fail badges', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('function formatInputQcItems(');
  const end = fullHtml.indexOf('function syncQcUiVisibility(');
  assert.ok(start !== -1 && end > start, 'QC formatting helpers should exist');
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  const inItems = ctx.formatInputQcItems({
    receptor: { checks: [{ id: 'receptor_waters', label: 'Crystallographic waters', status: 'warn', detail: '3 waters' }] },
    ligand: { checks: [{ id: 'lig_3d', label: '3D coordinates', status: 'pass', detail: 'Valid 3D' }] },
  });
  assert.equal(inItems.length, 2);
  assert.equal(inItems[0].group, 'Receptor');
  assert.equal(inItems[0].status, 'warn');
  assert.equal(inItems[1].group, 'Ligand');
  assert.equal(inItems[1].status, 'pass');

  const badges = ctx.formatPoseQcBadges({
    clashes: { clash_count: 0, min_distance: 2.94, worst_pair: 'C1-TYR68.A:OH', status: 'pass' },
    rmsd: { rmsd_angstrom: 1.42, method: 'symmetry_heavy_atom' },
    ifp_recovery: { native_contacts: 8, recovered_contacts: 6, recovery_pct: 75.0, tanimoto: 0.667 },
  });
  assert.equal(badges.length, 3);
  assert.match(badges[0].text, /Clashes: 0/);
  assert.equal(badges[0].status, 'pass');
  assert.match(badges[1].text, /Ref RMSD: 1\.42 Å/);
  assert.equal(badges[1].status, 'pass');
  assert.match(badges[2].text, /Native IFP: 75%.*Tanimoto 0\.67/);
  assert.equal(badges[2].status, 'pass');
});

test('Stage 6 buildPoseSummaryReportHtml renders Pose QC cards when qc payload is supplied', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('function _ifpTypeMeta(');
  const end = fullHtml.indexOf('async function exportPoseSummaryReport(', start);
  assert.ok(start !== -1 && end > start, 'Report builder slice should exist');
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);
  const html = ctx.buildPoseSummaryReportHtml({
    projectName: 'QC-Test',
    receptorName: 'apo.pdb',
    ligandName: 's1.sdf',
    poseNumber: 1,
    scores: { CNNscore: '0.88' },
    interactions: [],
    qc: {
      clashes: { clash_count: 0, min_distance: 2.91, status: 'pass' },
      rmsd: { rmsd_angstrom: 1.35, method: 'symmetry_heavy_atom' },
      ifp_recovery: { native_contacts: 8, recovered_contacts: 6, recovery_pct: 75.0, tanimoto: 0.67 },
    },
  });
  assert.match(html, /Steric Clashes/);
  assert.match(html, /0 \(min 2\.91 Å\)/);
  assert.match(html, /Ref RMSD/);
  assert.match(html, /1\.35 Å/);
  assert.match(html, /Native IFP Recovery/);
  assert.match(html, /75% \(Tanimoto 0\.67\)/);
});

test('Stage 6 computeDockingBoxGeometry and buildDockingBoxWireframePdb compute autobox and manual boxes', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('function parseBoxVector3(');
  const end = fullHtml.indexOf('async function clearMolstarDockingBox(');
  assert.ok(start !== -1 && end > start, 'Docking box helpers should exist');
  const ctx = {};
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  // Autobox from MOL2 reference ligand with 4 Å padding
  const mol2 = [
    '@<TRIPOS>MOLECULE',
    'ref',
    '2 1',
    '@<TRIPOS>ATOM',
    '1 C1 10.0 20.0 30.0 C.3 1 LIG 0.0',
    '2 C2 14.0 26.0 32.0 C.3 1 LIG 0.0',
    '@<TRIPOS>BOND',
    '1 1 2 1',
  ].join('\n');
  const autoBox = ctx.computeDockingBoxGeometry({
    config: { 'Box / Autobox padding': '4', 'Box / Reference / pocket method': 'Autobox (reference ligand)' },
    files: [{ role: 'reference', name: 'ccl.mol2', data: mol2 }],
  });
  assert.equal(autoBox.ok, true);
  assert.equal(autoBox.mode, 'autobox');
  assert.deepEqual(Array.from(autoBox.center), [12, 23, 31]);
  assert.deepEqual(Array.from(autoBox.size), [12, 14, 10]);

  // Manual box override
  const manualBox = ctx.computeDockingBoxGeometry({
    config: {
      'Box / Reference / pocket method': 'Manual box',
      'Box / Box center': '1.5, -2.5, 3.0',
      'Box / Box size': '20 x 22 x 18',
    },
    files: [],
  });
  assert.equal(manualBox.ok, true);
  assert.equal(manualBox.mode, 'manual');
  assert.deepEqual(Array.from(manualBox.center), [1.5, -2.5, 3]);
  assert.deepEqual(Array.from(manualBox.size), [20, 22, 18]);

  // Wireframe PDB has 8 HETATM corners and 8 CONECT lines
  const pdb = ctx.buildDockingBoxWireframePdb(manualBox);
  assert.equal(pdb.split('\n').filter(l => l.startsWith('HETATM')).length, 8);
  assert.equal(pdb.split('\n').filter(l => l.startsWith('CONECT')).length, 8);
});

test('Stage 6 syncDockingBoxCoordInputs displays autobox coords in grey and manual coords in normal black', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('function parseBoxVector3(');
  const end = fullHtml.indexOf('function _scheduleDockingBoxRefresh(');
  assert.ok(start !== -1 && end > start, 'Box geometry and syncDockingBoxCoordInputs slice should exist');

  function makeInput(field, axis) {
    const classes = new Set();
    return {
      dataset: { boxField: field, boxAxis: String(axis) },
      disabled: false,
      value: '',
      classList: {
        add: c => classes.add(c),
        remove: c => classes.delete(c),
        contains: c => classes.has(c),
      },
    };
  }
  const inputs = [
    makeInput('center', 0), makeInput('center', 1), makeInput('center', 2),
    makeInput('size', 0), makeInput('size', 1), makeInput('size', 2),
  ];
  const mol2 = [
    '@<TRIPOS>MOLECULE', 'ref', '2 1', '@<TRIPOS>ATOM',
    '1 C1 10.0 20.0 30.0 C.3 1 LIG 0.0',
    '2 C2 14.0 26.0 32.0 C.3 1 LIG 0.0',
  ].join('\n');

  const ctx = {
    $: id => (id === 'configFields' ? { querySelectorAll: () => inputs } : null),
    p: {
      config: { 'Box / Reference / pocket method': 'Reference ligand', 'Box / Autobox padding': '4' },
      files: [{ role: 'reference', name: 'ccl.mol2', data: mol2 }],
    },
  };
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  // Reference ligand mode -> computed autobox values in grey (box-auto-coord)
  ctx.syncDockingBoxCoordInputs();
  assert.deepEqual(inputs.map(x => x.value), ['12.00', '23.00', '31.00', '12.00', '14.00', '10.00']);
  assert.ok(inputs.every(x => x.disabled && x.classList.contains('box-auto-coord')));

  // Manual mode -> user-entered values in normal black (no box-auto-coord)
  ctx.p.config['Box / Reference / pocket method'] = 'Manual';
  ctx.p.config['Box / Box center'] = '1,2,3';
  ctx.p.config['Box / Box size'] = '20,22,18';
  ctx.syncDockingBoxCoordInputs();
  assert.deepEqual(inputs.map(x => x.value), ['1', '2', '3', '20', '22', '18']);
  assert.ok(inputs.every(x => !x.disabled && !x.classList.contains('box-auto-coord')));
});

test('Stage 6 computeLigandEfficiency, applyDescriptorsToResults, and report descriptor cards work end-to-end', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('var descriptorsCacheByProject=');
  const end = fullHtml.indexOf('async function runResultsDescriptors(');
  assert.ok(start !== -1 && end > start, 'Descriptor helper slice should exist');

  const ctx = { visibleCols: new Set(['Ligand', 'CNNscore', 'CNNaffinity', 'Energy']) };
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  const eff = ctx.computeLigandEfficiency(-8.4, 7.2, 21, 2.5);
  assert.equal(eff.le, 0.4);
  assert.equal(eff.lle, 4.7);

  const owner = {
    id: 'proj-desc-1',
    files: [{ id: 'f1', name: 'ccl.mol2', role: 'docked' }],
    rows: [{ Ligand: 'ccl.mol2', CNNscore: '0.88', CNNaffinity: '7.2', Energy: '-8.4' }],
  };
  const summary = ctx.applyDescriptorsToResults(owner, {
    f1: { ok: true, mw: 312.4, clogp: 2.5, tpsa: 68.1, hbd: 1, hba: 4, rot_bonds: 4, heavy_atoms: 21, qed: 0.812, ro5_violations: 0, pains_count: 1, pains_alerts: ['rhodanine'] },
  });
  assert.equal(summary.updated, 1);
  assert.equal(summary.painsRows, 1);
  assert.equal(owner.rows[0].MW, '312.4');
  assert.equal(owner.rows[0].LE, '0.4');
  assert.equal(owner.rows[0].LLE, '4.7');
  assert.equal(owner.rows[0].PAINS, 'Alert (1)');
  assert.ok(ctx.visibleCols.has('MW') && ctx.visibleCols.has('PAINS'));

  const cached = ctx.getCachedPoseDescriptors(owner, owner.files[0], { Energy: '-8.4', CNNaffinity: '7.2' });
  assert.equal(cached.le, 0.4);
  assert.equal(cached.lle, 4.7);
});

test('Stage 6 3D Reference Ligand and Compare Pose overlays add and remove contrasting Mol* structures', async () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('var molstarRefOverlayRef=');
  const end = fullHtml.indexOf('async function toggleMolstarResidueLabels(');
  assert.ok(start !== -1 && end > start, 'Overlay helper slice should exist');

  let refSeq = 0;
  const cells = new Set();
  const added = [];
  const deleted = [];
  const toasts = [];
  const plugin = {
    state: { data: { cells } },
    builders: {
      data: {
        rawData: async ({ data, label }) => {
          const ref = 'ref-' + (++refSeq);
          cells.add(ref);
          added.push({ ref, label, len: data.length });
          return { ref };
        },
      },
      structure: {
        parseTrajectory: async (_d, fmt) => ({ fmt }),
        createModel: async t => ({ t }),
        createStructure: async m => ({ m }),
        representation: {
          addRepresentation: async (_s, opts) => { added[added.length - 1].color = opts.colorParams?.value; },
        },
      },
    },
    build: () => ({
      delete(r) { deleted.push(r); cells.delete(r); return this; },
      commit: async () => {},
    }),
  };

  const ctx = {
    $: id => (id === 'molhost' ? { style: { visibility: 'visible' } } : null),
    viewer: { plugin },
    viewerBusy: false,
    toast: msg => toasts.push(msg),
    _syncMolQuickBarButtons: () => {},
    structureParts: f => String(f.data).split('$$$$').map(x => x.trim()).filter(Boolean),
    p: {
      files: [
        { id: 'ref1', role: 'reference', name: 'ccl.mol2', data: '@<TRIPOS>MOLECULE\nccl\n' },
        { id: 'dock1', role: 'output', name: 'docked.sdf', data: 'pose1\n$$$$\npose2\n$$$$\npose3\n$$$$' },
      ],
    },
  };
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  assert.equal(ctx.molstarFormatForExt('mol2'), 'mol2');
  assert.equal(ctx.molstarFormatForExt('pdbqt'), 'pdb');

  // Toggle Reference overlay ON -> cyan (0x06b6d4), then OFF -> deleted
  assert.equal(await ctx.toggleMolstarRefOverlay(), true);
  assert.equal(ctx.molstarRefOverlayRef, 'ref-1');
  assert.equal(added[0].color, 0x06b6d4);
  assert.equal(await ctx.toggleMolstarRefOverlay(), true);
  assert.equal(ctx.molstarRefOverlayRef, null);
  assert.deepEqual(deleted, ['ref-1']);

  // Compare pose #2 -> magenta (0xd946ef), switch to pose #3 -> deletes pose #2 first, clear -> deletes pose #3
  assert.equal(await ctx.setMolstarComparePoseOverlay('dock1|1'), true);
  assert.equal(ctx.molstarComparePoseKey, 'dock1|1');
  assert.equal(added[1].color, 0xd946ef);
  assert.equal(await ctx.setMolstarComparePoseOverlay('dock1|2'), true);
  assert.equal(ctx.molstarComparePoseKey, 'dock1|2');
  assert.ok(deleted.includes('ref-2'));
  assert.equal(await ctx.setMolstarComparePoseOverlay(''), true);
  assert.equal(ctx.molstarComparePoseRef, null);
  assert.ok(deleted.includes('ref-3'));
});

test('Stage 6 Hit Triage filters (scores, PAINS, Ro5, top pose) and Filtered CSV/SDF export work cleanly', () => {
  const fullHtml = require('node:fs').readFileSync(require('node:path').join(__dirname, '..', 'frontend', 'index.html'), 'utf8');
  const start = fullHtml.indexOf('function _triageNum(');
  const end = fullHtml.indexOf('function bindTriageControls(');
  assert.ok(start !== -1 && end > start, 'Hit triage helper slice should exist');

  const ctx = {
    structureParts: f => String(f.data).split('$$$$').map(x => x.trim()).filter(Boolean),
  };
  vm.createContext(ctx);
  vm.runInContext(fullHtml.slice(start, end), ctx);

  const rows = [
    { Name: 'cmpA', Record: '1', File: 'docked.sdf', CNNscore: '0.82', CNNaffinity: '6.8', 'Affinity (kcal/mol)': '-8.1', Ro5: '0', PAINS: 'Clean' },
    { Name: 'cmpA', Record: '2', File: 'docked.sdf', CNNscore: '0.61', CNNaffinity: '5.9', 'Affinity (kcal/mol)': '-7.2', Ro5: '0', PAINS: 'Clean' },
    { Name: 'cmpB', Record: '3', File: 'docked.sdf', CNNscore: '0.91', CNNaffinity: '7.4', 'Affinity (kcal/mol)': '-9.0', Ro5: '1', PAINS: 'Alert (1)' },
  ];
  const owner = {
    rankMetric: 'CNNscore',
    rows,
    files: [{ id: 'f1', name: 'docked.sdf', role: 'output', data: 'POSE1_BLOCK\n$$$$\nPOSE2_BLOCK\n$$$$\nPOSE3_BLOCK\n$$$$' }],
  };

  // Numeric + PAINS clean filter
  const cleanHits = ctx.applyTriageFilters(rows, owner, { minCnnScore: 0.7, minCnnAff: null, maxEnergy: -7.5, maxRo5: 0, pains: 'clean', topOnly: false });
  assert.equal(cleanHits.length, 1);
  assert.equal(cleanHits[0].Record, '1');

  // Top pose per compound only
  const topOnly = ctx.applyTriageFilters(rows, owner, { minCnnScore: null, minCnnAff: null, maxEnergy: null, maxRo5: null, pains: 'all', topOnly: true });
  assert.deepEqual(topOnly.map(r => r.Record), ['1', '3']);

  // Filtered CSV export
  const csv = ctx.buildFilteredCsvText(topOnly, ['Name', 'Record', 'CNNscore']);
  assert.equal(csv.split('\n').length, 3);
  assert.ok(csv.includes('cmpA,1,0.82') && csv.includes('cmpB,3,0.91'));

  // Filtered SDF export extracts only records 1 and 3
  const { sdf, count } = ctx.buildFilteredSdfText(owner, topOnly);
  assert.equal(count, 2);
  assert.ok(sdf.includes('POSE1_BLOCK') && sdf.includes('POSE3_BLOCK') && !sdf.includes('POSE2_BLOCK'));
});

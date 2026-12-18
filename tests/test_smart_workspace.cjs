const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
function fixture(){
 const nodes={},resize=[];const $=id=>nodes[id]??={hidden:false,textContent:'',value:'',dataset:{},style:{setProperty(k,v){this[k]=v}},setAttribute(k,v){this[k]=v},getBoundingClientRect(){return {left:100,width:900}},focus(){}};
 const c={$,p:{id:'a',files:[],name:'unsaved A'},workspaceSubsection:'docking',requestVisualizationResize:()=>resize.push(1)};
 vm.createContext(c);const a=html.indexOf('// GS21A smart workspace begin'),b=html.indexOf('// GS21A smart workspace end');assert.ok(a>=0&&b>a);vm.runInContext(html.slice(a,b),c);return {c,$,resize};
}
test('input panel uses compact labels, original input IDs and fixed footer',()=>{
 assert.match(html,/for="jobName">Project name</);for(const [id,label] of [['ligFilesMode','Files'],['ligSmilesMode','SMILES'],['ligCsvMode','CSV']])assert.match(html,new RegExp('id="'+id+'"[^>]*>'+label+'<'));
 for(const id of ['receptor','ligands','reference'])assert.match(html,new RegExp('id="'+id+'"'));
 assert.match(html,/#projectInputPanel \.scroll\{[^}]*overflow-y:auto/);assert.match(html,/#projectInputPanel \.footer\{[^}]*flex-shrink:0/);assert.match(html,/#projectInputPanel \.file-name\{[^}]*overflow-wrap:anywhere/);
});
test('contextual upload actions stay accessible with stored records',()=>{
 const f=fixture();f.c.p.files=[{role:'receptor',name:'x'.repeat(500)}];f.c.syncSmartUploads();assert.equal(f.$('receptorList').dataset.hasFiles,'true');assert.equal(f.$('smartReceptorPick').dataset.compact,'true');assert.equal(f.$('smartLigandsPick').dataset.compact,'false');assert.match(f.$('smartReceptorText').textContent,/Replace/);f.c.p.files=[];f.c.syncSmartUploads();assert.equal(f.$('smartReceptorPick').dataset.compact,'false');
});
test('panel resizing clamps width and keyboard changes without touching project',()=>{
 const f=fixture(),before=JSON.stringify(f.c.p);f.c.setSmartPanelWidth(9999);assert.equal(f.$('smartPanelDivider')['aria-valuenow'],'420');f.c.setSmartPanelWidth(0);assert.equal(f.$('smartPanelDivider')['aria-valuenow'],'248');assert.equal(f.c.smartPanelKey('ArrowRight'),true);assert.equal(f.$('smartPanelDivider')['aria-valuenow'],'268');assert.equal(f.c.smartPanelKey('Escape'),false);assert.equal(JSON.stringify(f.c.p),before);assert.ok(f.resize.length>=3);
});
test('collapsing and subsection switching preserve unsaved inputs',()=>{
 const f=fixture(),before=JSON.stringify(f.c.p);f.c.setSmartPanelCollapsed(true);assert.equal(f.$('projectWork').dataset.smartCollapsed,'true');assert.equal(f.$('smartPanelToggle')['aria-expanded'],'false');f.c.workspaceSubsection='pose';f.c.syncSmartWorkspace();assert.equal(f.$('smartPanelToggle').hidden,true);f.c.workspaceSubsection='docking';f.c.syncSmartWorkspace();assert.equal(f.$('projectWork').dataset.smartCollapsed,'true');f.c.setSmartPanelCollapsed(false);assert.equal(f.$('smartPanelToggle')['aria-expanded'],'true');assert.equal(JSON.stringify(f.c.p),before);
});
test('explicit simulated states report only fixed UI labels, never progress or results',()=>{
 const f=fixture(),before=JSON.stringify(f.c.p);for(const [state,label] of [['queued','Job in progress'],['running','Job in progress'],['completed','View results'],['failed','View error'],['cancelled','View activity']]){assert.equal(f.c.setSmartActivity(state),true);assert.equal(f.$('smartActivityPrimary').textContent,label);assert.match(f.$('smartActivityPill').textContent,/Simulated/);assert.match(f.$('smartActivityLog').textContent,/No job submitted/);assert.equal(f.$('smartActivityPill').hidden,false)}assert.equal(f.c.setSmartActivity('unknown'),false);f.c.setSmartActivity('idle');assert.equal(f.$('smartActivityPrimary').hidden,true);assert.equal(f.$('smartActivityPill').hidden,true);assert.equal(JSON.stringify(f.c.p),before);
});
test('project switching discards simulated activity, including same-id replacement',()=>{
 const f=fixture();f.c.setSmartActivity('running');f.c.workspaceSubsection='pose';f.c.syncSmartWorkspace();assert.equal(f.$('smartActivityPill').hidden,false);f.c.p={id:'a',files:[],name:'new owner'};f.c.syncSmartWorkspace();assert.equal(f.$('smartActivityPill').hidden,true);assert.equal(f.$('smartActivityState').value,'idle');assert.equal(f.$('smartActivityMenu').open,false);
});
test('activity controls are overlay-only, keyboard named and future Run is disabled',()=>{
 assert.match(html,/#smartActivityPill\{[^}]*position:absolute/);assert.match(html,/#smartActivityDetails\{[^}]*position:absolute/);assert.match(html,/id="smartPanelDivider"[^>]*role="separator"[^>]*tabindex="0"/);assert.match(html,/id="smartActivitySummary"[^>]*aria-label="[^"]+"[^>]*title="[^"]+"/);assert.match(html,/id="smartFutureRun"[^>]*disabled/);assert.match(html,/id="dockBtn" hidden disabled/);assert.match(html,/id="runBtn">Review project</);
});
test('one primary action occupies the same footer slot and real review remains reachable',()=>{
 const f=fixture();f.c.setSmartActivity('running');assert.equal(f.$('runBtn').hidden,true);assert.equal(f.$('smartActivityPrimary').hidden,false);f.c.setSmartActivity('idle');assert.equal(f.$('runBtn').hidden,false);assert.equal(f.$('smartActivityPrimary').hidden,true);assert.match(html,/id="smartActivityReview"/);assert.match(html,/\$\('smartActivityReview'\)\.onclick=.*\$\('runBtn'\)\.click\(\)/);
});
test('pointer capture resizes once per drag and cancellation stops updates',()=>{
 const f=fixture(),events=[];f.c.document={addEventListener(){}};const d=f.$('smartPanelDivider');d.setPointerCapture=id=>events.push(id);f.c.installSmartWorkspace();d.onpointerdown({button:0,pointerId:7,clientX:400,preventDefault(){}});d.onpointermove({pointerId:8,clientX:450});assert.equal(d['aria-valuenow'],'300');d.onpointermove({pointerId:7,clientX:470});assert.equal(d['aria-valuenow'],'370');d.onpointercancel({pointerId:7});d.onpointermove({pointerId:7,clientX:480});assert.equal(d['aria-valuenow'],'370');assert.deepEqual(events,[7]);
});
test('visible state labels are part of accessible names',()=>{
 const f=fixture();f.c.setSmartActivity('completed');assert.match(f.$('smartActivityPrimary')['aria-label'],/^View results/);assert.match(f.$('smartActivityPill')['aria-label'],/^Simulated completed/);assert.match(f.$('smartActivitySummary')['aria-label'],/Simulated completed/);
});

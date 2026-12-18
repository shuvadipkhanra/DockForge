const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const fragment=(a,b)=>html.slice(html.indexOf(a),html.indexOf(b,html.indexOf(a)+a.length));
function fixture(){
 const nodes={},loads=[],clears=[],notices=[];
 const $=id=>nodes[id]??={value:'',textContent:'',hidden:false,disabled:false,style:{},classList:{add(){},remove(){},toggle(){}},dataset:{}};
 const record=(id,data)=>({id,role:'receptor',name:'inert.pdb',data});
 const context={$,p:{id:'a',files:[record('shared','inert A')]},workspaceSubsection:'pose',activeRight:'viewer',mode:'3d',viewerBusy:false,viewerGeneration:0,viewerClear:Promise.resolve(),toast:x=>notices.push(x),structureParts:f=>[f.data],getMol:async()=>({}),effectiveVisualizationMode(){return context.mode},viewer:{plugin:{clear:async()=>clears.push(1)},loadStructureFromData:async data=>loads.push(data)}};
 $('recSelect').value='shared';
 vm.createContext(context);
 vm.runInContext(fragment('function clearViewer(){','let molPromise;'),context);
 vm.runInContext(fragment('function formatFor(name)','function csvParse('),context);
 if(html.includes('// GS15B-FIX03 smart display begin'))vm.runInContext(fragment('// GS15B-FIX03 smart display begin','// GS15B-FIX03 smart display end'),context);
 return {context,$,loads,clears,notices,record};
}
async function settle(){for(let i=0;i<40;i++)await Promise.resolve()}
function deferred(){let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve}}
test('Pose navigation and duplicate controls hidden while Docking tabs remain in shared DOM',()=>{
 assert.match(html,/#projectWork\[data-subsection="pose"\][^{}]*\.workspace\s*>\s*\.tabs[^{]*\{[^}]*display\s*:\s*none/);
 for(const id of ['viz3dTools','structurePanel','viewerRank'])assert.match(html,new RegExp('#projectWork\\[data-subsection="pose"\\][^{}]*#'+id+'[^{}]*\\{[^}]*display\\s*:\\s*none'));
 assert.match(html,/viewportShowReset:true/);assert.match(html,/viewportShowScreenshotControls:true/);assert.match(html,/viewportShowSettings:true/);
 assert.equal((html.match(/id="molhost"/g)||[]).length,1);
});
test('automatic display coalesces requests and does not reload on unchanged selection or subsection switch',async()=>{
 const f=fixture(),c=f.context;const before=JSON.stringify(c.p);c.queuePoseDisplay();c.queuePoseDisplay();await settle();assert.deepEqual(f.loads,['inert A']);assert.equal(f.$('molhost').style.visibility,'visible');
 c.workspaceSubsection='docking';c.queuePoseDisplay();await settle();c.workspaceSubsection='pose';c.queuePoseDisplay();await settle();assert.deepEqual(f.loads,['inert A']);assert.equal(JSON.stringify(c.p),before);
});
test('Docking auto-displays, 2D defers changed selection; Split displays latest selection',async()=>{
 const f=fixture(),c=f.context;c.workspaceSubsection='docking';c.queuePoseDisplay();await settle();assert.deepEqual(f.loads,['inert A']);
 c.workspaceSubsection='pose';c.mode='2d';c.p.files[0].data='inert changed';c.clearViewer();c.queuePoseDisplay();await settle();assert.deepEqual(f.loads,['inert A']);
 c.mode='split';c.queuePoseDisplay();await settle();assert.deepEqual(f.loads,['inert A','inert changed']);
});
test('selection changes during pending load hide stale display and load only latest project record',async()=>{
 const f=fixture(),c=f.context,gate=deferred();c.viewer.loadStructureFromData=async data=>{f.loads.push(data);if(data==='inert A')await gate.promise};
 c.queuePoseDisplay();await settle();assert.deepEqual(f.loads,['inert A']);
 c.p={id:'b',files:[f.record('shared','inert B')]};c.clearViewer();c.queuePoseDisplay();await settle();assert.equal(f.$('molhost').style.visibility,'hidden');gate.resolve();await settle();assert.deepEqual(f.loads,['inert A','inert B']);assert.equal(f.$('molhost').style.visibility,'visible');assert.equal(c.p.files[0].data,'inert B');
});
test('missing, ambiguous and empty selection fail closed; no silent fallback',async()=>{
 for(const kind of ['empty','missing','duplicate']){const f=fixture(),c=f.context;if(kind==='empty'){c.p.files=[];f.$('recSelect').value=''}if(kind==='missing')f.$('recSelect').value='absent';if(kind==='duplicate')c.p.files.push(f.record('shared','other'));
 c.queuePoseDisplay();await settle();assert.deepEqual(f.loads,[]);assert.equal(f.$('molhost').style.visibility,'hidden');assert.match(f.$('viewerMessage').textContent,kind==='empty'?/choose|upload|select/i:/selection|record/i);}
});
test('automatic display failure is explicit and not retried until user requests retry',async()=>{
 const f=fixture(),c=f.context;c.viewer.loadStructureFromData=async data=>{f.loads.push(data);throw Error('synthetic failure')};c.queuePoseDisplay();await settle();assert.match(f.$('viewerTitle').textContent,/could not load/i);assert.equal(f.$('viewerRetry').hidden,false);c.queuePoseDisplay();await settle();assert.equal(f.loads.length,1);
 c.viewer.loadStructureFromData=async data=>f.loads.push(data);c.retryPoseDisplay();await settle();assert.deepEqual(f.loads,['inert A','inert A']);assert.equal(f.$('viewerRetry').hidden,true);
});
test('auto display is wired into selection, clear, navigation and viewer completion',()=>{
 for(const [a,b] of [['function renderSelections(){','function clearViewer(){'],['function clearViewer(){','let molPromise;'],['async function loadViewer(){','function csvParse('],['function applyVisualizationMode(){','function setVisualizationMode('],['function switchRight(k){','function renderAll()']])assert.match(fragment(a,b),/queuePoseDisplay\(/);
});
test('compact file cards and locally embedded accessible controls',()=>{
 assert.match(html,/function renderFilesLists\(\)[\s\S]*?file-name[\s\S]*?file-status[\s\S]*?aria-label/);
 assert.match(html,/id="viewerRetry"[^>]*hidden/);assert.match(html,/id="viewerMessage"[^>]*aria-live="polite"/);
 assert.match(html,/id="vizFullscreen"[^>]*title=/);assert.match(html,/class="ui-icon"[^>]*aria-hidden="true"/);
 assert.match(html,/@media\s*\(max-width:780px\)[\s\S]*?viewer-context-selects/);
});
test('explicit None selection is preserved when selectors rerender',()=>{
 const f=fixture(),c=f.context;const nodes=[];
 Object.assign(c,{el:(tag,text)=>({tag,text,value:''})});
 vm.runInContext(fragment('function options(select,items,prior){','function renderSelections(){'),c);
 const select={dataset:{explicitNone:'true'},value:'',replaceChildren(){nodes.length=0},append(o){nodes.push(o)}};
 c.options(select,[{value:'shared',label:'Existing'}],'');assert.equal(select.value,'');
 delete select.dataset.explicitNone;c.options(select,[{value:'shared',label:'Existing'}],'');assert.equal(select.value,'shared');
 assert.match(fragment('function resetProjectState(){','function newProject(){'),/explicitNone/);
});
test('an invalid earlier manual display cannot be treated as valid on entering Pose View',async()=>{
 const f=fixture(),c=f.context;c.workspaceSubsection='docking';c.p.files.push(f.record('shared','other'));c.notePoseDisplayAttempt();f.$('molhost').style.visibility='visible';
 c.workspaceSubsection='pose';c.queuePoseDisplay();await settle();assert.equal(f.$('molhost').style.visibility,'hidden');assert.match(f.$('viewerMessage').textContent,/ambiguous/);assert.deepEqual(f.loads,[]);
});
test('global nonviewer navigation returns explicitly to the project workspace',()=>{
 const f=fixture(),c=f.context;let clicks=0;
 Object.assign(c,{$$:()=>[],document:{querySelector:()=>({click(){clicks++;c.workspaceSubsection='docking';c.switchRight('viewer')}})}});
 vm.runInContext(fragment('function switchRight(k){','function renderAll(){'),c);
 c.switchRight('files');assert.equal(clicks,1);assert.equal(c.activeRight,'files');assert.equal(c.workspaceSubsection,'docking');
 c.switchRight('viewer');assert.equal(clicks,1);
});

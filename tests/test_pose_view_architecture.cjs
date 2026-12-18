const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
function fixture(saved={}){
 const start=html.indexOf('// GS15A visualization workspace begin'),end=html.indexOf('// GS15A visualization workspace end');
 const nodes={},storage=new Map([['gnina-viz-preferences-v1',JSON.stringify(saved)]]),resizes=[],notices=[];
 const $=id=>nodes[id]??={value:'',textContent:'',innerHTML:'',hidden:false,disabled:false,open:false,style:{setProperty(k,v){this[k]=v}},dataset:{},setAttribute(k,v){this[k]=v},replaceChildren(){},append(){},addEventListener(k,fn){this[k]=fn},getBoundingClientRect(){return {left:100,width:600}},setPointerCapture(id){this.capture=id},hasPointerCapture(id){return this.capture===id},releasePointerCapture(){this.capture=null}};
 const context={$,p:{id:'a',mode:'Docking project',files:[],name:'Unsaved name'},viewer:null,viewerGeneration:0,viewerBusy:false,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},requestAnimationFrame:fn=>fn(),toast:m=>notices.push(m),download(){},el:(tag,text)=>({tag,text}),document:{addEventListener(){}},window:{}};
 vm.createContext(context);vm.runInContext(html.slice(start,end),context);
 context.viewer={plugin:{canvas3d:{requestResize(){resizes.push(1)},requestCameraReset(){resizes.push('camera')},setProps(v){resizes.push(v)}}}};
 return {context,$,storage,resizes,notices};
}

test('normal docking workspace always has input and one standard 3D canvas',()=>{
 const f=fixture({mode:'split',inputOpen:false,settingsOpen:true});f.context.installVisualizationWorkspace();f.context.syncWorkspaceSubsection('Docking project');
 assert.equal(f.$('projectWork').dataset.subsection,'docking');assert.equal(f.$('projectInputPanel').hidden,false);assert.equal(f.$('projectInputToggle').hidden,true);
 assert.equal(f.$('visualPanels').dataset.mode,'3d');assert.equal(f.$('viz2d').hidden,true);assert.equal(f.$('vizSplit').hidden,true);assert.equal(f.$('figureSettings').hidden,true);assert.equal(f.$('vizSettingsToggle').hidden,true);assert.equal(f.$('vizDivider').hidden,true);assert.equal(f.$('viz3dTools').hidden,false);
 f.context.setVisualizationMode('2d');assert.equal(f.$('visualPanels').dataset.mode,'3d');assert.equal(JSON.parse(f.storage.get('gnina-viz-preferences-v1')).mode,'split');
});
test('Pose View uses whole workspace and remembers its mode without changing project edits',()=>{
 const f=fixture({mode:'split'});f.context.installVisualizationWorkspace();const owner=f.context.p,viewer=f.context.viewer;
 f.context.syncWorkspaceSubsection('Docking project');f.$('jobName').value='unsaved edit';f.context.syncWorkspaceSubsection('Pose review');
 assert.equal(f.$('projectWork').dataset.subsection,'pose');assert.equal(f.$('projectInputPanel').hidden,true);assert.equal(f.$('visualPanels').dataset.mode,'split');assert.equal(f.$('viz2d').hidden,false);assert.equal(f.$('vizDivider').hidden,false);
 assert.equal(f.$('figureSettings').hidden,true);f.$('vizSettingsToggle').onclick();assert.equal(f.$('figureSettings').hidden,false);f.$('viz2d').onclick();assert.equal(f.$('viz3dTools').hidden,true);
 f.context.syncWorkspaceSubsection('Docking project');assert.equal(f.$('figureSettings').hidden,true);f.context.syncWorkspaceSubsection('Pose review');assert.equal(f.$('visualPanels').dataset.mode,'2d');assert.equal(f.$('figureSettings').hidden,false);assert.equal(f.context.p,owner);assert.equal(f.$('jobName').value,'unsaved edit');assert.equal(f.context.viewer,viewer);
});
test('subsection switch preserves figure state but project replacement clears it',()=>{
 const f=fixture();f.context.installVisualizationWorkspace();f.context.syncWorkspaceSubsection('Pose review');f.$('vizSplit').onclick();f.$('figureChooseExample').onclick();f.$('figureTitle').value='Local figure';f.$('figureTitle').oninput();f.$('figureZoom').value='200';f.$('figureZoom').oninput();const before=f.context.currentFigureExport();assert.ok(before);
 f.context.syncWorkspaceSubsection('Docking project');f.context.syncWorkspaceSubsection('Pose review');assert.equal(f.context.currentFigureExport(),before);assert.equal(f.$('figureZoom').value,'200');
 f.context.p={id:'b',mode:'Docking project',files:[]};f.context.resetFigureWorkspace();f.context.syncWorkspaceSubsection(f.context.p.mode);assert.equal(f.context.currentFigureExport(),null);assert.equal(f.$('figureTitle').value,'');assert.equal(f.$('visualPanels').dataset.mode,'3d');
});
test('divider remains interactive in Pose View and is not active in normal view',()=>{
 const f=fixture({mode:'split'});f.context.installVisualizationWorkspace();f.context.syncWorkspaceSubsection('Pose review');const d=f.$('vizDivider'),ev=(x)=>({button:0,clientX:x,pointerId:1,preventDefault(){}});d.pointerdown(ev(400));d.pointermove(ev(460));d.pointerup(ev(460));assert.equal(d['aria-valuenow'],'60');
 f.context.syncWorkspaceSubsection('Docking project');d.pointerdown(ev(200));d.pointermove(ev(250));d.pointerup(ev(250));assert.equal(d['aria-valuenow'],'60');d.keydown({key:'Home',preventDefault(){}});assert.equal(d['aria-valuenow'],'60');assert.equal(d.capture,null);
});
test('subsection wiring preserves stored mode identifier and shared DOM',()=>{
 assert.match(html,/<button data-mode="Pose review">Pose View<\/button>/);assert.equal((html.match(/id="molhost"/g)||[]).length,1);
 assert.match(html,/function renderAll\(\)[^\n]+syncWorkspaceSubsection\(p.mode\)/);assert.match(html,/b\.onclick=\(\)=>\{p.mode=b.dataset.mode;[^\n]+syncWorkspaceSubsection\(p.mode\)/);
 assert.match(html,/#projectWork\[data-subsection="pose"\]/);assert.match(html,/#projectWork\[data-subsection="docking"\]/);
});

const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
function fixture(saved={}){
 const start=html.indexOf('// GS15A visualization workspace begin'),end=html.indexOf('// GS15A visualization workspace end');
 const nodes={},storage=new Map([['gnina-viz-preferences-v1',JSON.stringify(saved)]]),resizes=[],notices=[];
 const $=id=>nodes[id]??={value:'',textContent:'',innerHTML:'',hidden:false,disabled:false,open:false,style:{setProperty(k,v){this[k]=v}},dataset:{},setAttribute(k,v){this[k]=v},replaceChildren(){},append(){},addEventListener(k,fn){this[k]=fn},getBoundingClientRect(){return {left:100,width:600}},setPointerCapture(id){this.capture=id},hasPointerCapture(id){return this.capture===id},releasePointerCapture(){this.capture=null}};
 const context={$,p:{id:'a',files:[]},viewer:null,viewerGeneration:0,viewerBusy:false,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},requestAnimationFrame:fn=>fn(),toast:m=>notices.push(m),download(){},el:(tag,text)=>({tag,text}),document:{addEventListener(){}},window:{}};
 vm.createContext(context);vm.runInContext(html.slice(start,end),context);
 context.viewer={plugin:{canvas3d:{requestResize(){resizes.push(1)},requestCameraReset(){resizes.push('camera')},setProps(v){resizes.push(v)}}}};
 return {context,$,storage,resizes,notices};
}
test('new defaults collapse input, structure list and appearance drawer; explicit choices persist',()=>{
 const f=fixture();const defaults=f.context.normalizeVisualizationPrefs({});assert.equal(defaults.inputOpen,false);assert.equal(defaults.structuresOpen,false);assert.equal(defaults.settingsOpen,false);
 f.context.installVisualizationWorkspace();assert.equal(f.$('projectInputPanel').hidden,true);assert.equal(f.$('structurePanel').open,false);
 f.$('projectInputToggle').onclick();assert.equal(f.$('projectInputPanel').hidden,false);f.$('viz2d').onclick();assert.equal(f.$('projectInputPanel').hidden,false);
 const prefs=JSON.parse(f.storage.get('gnina-viz-preferences-v1'));assert.equal(f.context.normalizeVisualizationPrefs(prefs).inputOpen,true);
});
test('closed figure drawer consumes no canvas column; toolbar can reopen it',()=>{
 const f=fixture();f.context.installVisualizationWorkspace();f.$('viz2d').onclick();assert.equal(f.$('figureSettings').hidden,true);assert.equal(f.$('vizSettingsToggle').hidden,false);assert.equal(f.$('vizSettingsToggle')['aria-expanded'],'false');
 f.$('vizSettingsToggle').onclick();assert.equal(f.$('figureSettings').hidden,false);assert.equal(f.$('figureSettings').open,true);assert.equal(f.$('vizSettingsToggle')['aria-expanded'],'true');
 f.$('viz3d').onclick();assert.equal(f.$('figureSettings').hidden,true);assert.equal(f.$('vizSettingsToggle').hidden,true);f.$('vizSplit').onclick();assert.equal(f.$('figureSettings').hidden,false);
 f.$('figureSettings').open=false;f.$('figureSettings').toggle();assert.equal(f.$('figureSettings').hidden,true);assert.equal(JSON.parse(f.storage.get('gnina-viz-preferences-v1')).settingsOpen,false);
});
test('split divider remains sole visible resize control and pointer capture terminates',()=>{
 assert.match(html,/id="vizSplitControl"[^>]*hidden/);assert.match(html,/type="hidden" id="vizSplitRatio"/);
 const f=fixture();f.context.installVisualizationWorkspace();f.$('vizSplit').onclick();assert.equal(f.$('vizSplitControl').hidden,true);const d=f.$('vizDivider');assert.equal(d.hidden,false);
 const event=(x,id=1)=>({button:0,clientX:x,pointerId:id,preventDefault(){}});d.pointerdown(event(400));d.pointermove(event(460));assert.equal(d['aria-valuenow'],'60');d.pointermove(event(550,2));assert.equal(d['aria-valuenow'],'60');d.pointercancel(event(460));d.pointermove(event(550));assert.equal(d['aria-valuenow'],'60');d.keydown({key:'Home',preventDefault(){}});assert.equal(d['aria-valuenow'],'25');assert.equal(d.capture,null);
});
test('context selectors precede canvas; no bottom structure block or duplicate mount',()=>{
 assert.ok(html.indexOf('id="structurePanel"')<html.indexOf('id="visualPanels"'));assert.ok(html.indexOf('id="recSelect"')<html.indexOf('id="structurePanel"'));assert.ok(html.indexOf('id="poseSelect"')<html.indexOf('id="visualPanels"'));
 assert.doesNotMatch(html,/<summary>Structures &amp; poses<\/summary>/);assert.equal((html.match(/id="molhost"/g)||[]).length,1);
});
test('viewer load, clear, camera and screenshot are consolidated in the top toolbar',()=>{
 const toolbar=html.slice(html.indexOf('class="viz-toolbar"'),html.indexOf('class="viz-content"'));
 for(const id of ['loadView','clearView','vizCamera','vizScreenshot','vizFullscreen','vizSettingsToggle'])assert.match(toolbar,new RegExp('id="'+id+'"'));
 const f=fixture();f.context.installVisualizationWorkspace();f.$('molhost').style.visibility='visible';f.$('vizCamera').onclick();assert.ok(f.resizes.includes('camera'));const viewer=f.context.viewer;f.$('vizSplit').onclick();f.$('viz2d').onclick();f.$('viz3d').onclick();assert.equal(f.context.viewer,viewer);
});
test('advanced label controls are collapsed and empty figure offers explicit source selection',()=>{
 assert.match(html,/<details id="figureAdvanced"[^>]*><summary>[^<]+<\/summary>/);assert.match(html,/id="figureEmpty"/);assert.match(html,/id="figureChooseExample"/);
 const f=fixture();f.context.installVisualizationWorkspace();assert.equal(f.$('figureEmpty').hidden,false);assert.equal(f.$('figureSvgExport').disabled,true);assert.equal(f.$('figureZoom').disabled,true);assert.equal(f.$('figureAdvanced').open,false);f.$('figureChooseExample').onclick();assert.equal(f.$('figureEmpty').hidden,true);assert.match(f.$('figureCanvas').innerHTML,/STATIC DEMO/);assert.equal(f.$('figureZoom').disabled,false);
});
test('mode and drawer switches preserve figure state; project switch clears source-specific state',()=>{
 const f=fixture();f.context.installVisualizationWorkspace();f.$('figureSource').value='demo';f.$('figureSource').onchange();f.$('figureTitle').value='Local title';f.$('figureTitle').oninput();f.$('figureZoom').value='200';f.$('figureZoom').oninput();f.$('figureAdvanced').open=true;f.$('figureLabelRight').onclick();const before=f.context.currentFigureExport();f.$('vizSplit').onclick();f.$('vizSettingsToggle').onclick();f.$('viz2d').onclick();assert.equal(f.context.currentFigureExport(),before);assert.equal(f.$('figureZoom').value,'200');
 f.context.p={id:'b',files:[]};f.context.resetFigureWorkspace();assert.equal(f.$('figureAdvanced').open,false);assert.equal(f.$('figureTitle').value,'');assert.equal(f.$('figureZoom').value,'100');assert.equal(f.context.currentFigureExport(),null);assert.equal(f.$('figureEmpty').hidden,false);
});

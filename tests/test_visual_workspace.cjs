const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
function fixture(){
 const start=html.indexOf('// GS15A visualization workspace begin'),end=html.indexOf('// GS15A visualization workspace end');
 assert.ok(start>=0&&end>start,'visualization module present');
 const nodes={},storage=new Map(),resizes=[],writes=[],notices=[];
 const $=id=>nodes[id]??={value:'',textContent:'',innerHTML:'',hidden:false,disabled:false,style:{setProperty(k,v){this[k]=v}},dataset:{},setAttribute(k,v){this[k]=v},replaceChildren(){},append(){}};
 const context={$,p:{id:'a',files:[]},viewer:null,viewerGeneration:0,viewerBusy:false,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},requestAnimationFrame:fn=>fn(),toast:m=>notices.push(m),download:(...args)=>writes.push(args),el:(tag,text)=>({tag,text}),document:{},window:{}};
 vm.createContext(context);vm.runInContext(html.slice(start,end),context);
 context.viewer={plugin:{canvas3d:{requestResize(){resizes.push(1)},setProps(x){resizes.push(x)},requestCameraReset(){resizes.push('reset')}}}};
 return {context,$,storage,resizes,writes,notices};
}
const record=(annotations=[{label:'Recorded A',x:0.2,y:0.4}])=>JSON.stringify({schema:'gs-static-annotations-v1',title:'Recorded figure',provenance:'Supplied note',annotations});
test('three modes and keyboard adjustable split are present',()=>{
 for(const id of ['viz3d','viz2d','vizSplit','vizSplitRatio','figurePanel','visualPanels','figureSettings','vizCamera','vizScreenshot','vizFullscreen'])assert.match(html,new RegExp('id="'+id+'"'));
 const f=fixture();for(const mode of ['3d','2d','split']){f.context.setVisualizationMode(mode);assert.equal(f.$('visualPanels').dataset.mode,mode);assert.equal(f.$('viz3d')['aria-pressed'],String(mode==='3d'))}
});
test('mode switches request viewer resize and persist only interface preferences',()=>{const f=fixture();f.context.setVisualizationMode('2d');f.context.setVisualizationMode('split');assert.ok(f.resizes.length);assert.equal(JSON.parse(f.storage.get('gnina-viz-preferences-v1')).mode,'split');assert.deepEqual(f.context.p,{id:'a',files:[]});f.context.setVisualizationMode('nonsense');assert.equal(f.$('visualPanels').dataset.mode,'split')});
test('empty, malformed, excessive and unavailable annotation data fail closed',()=>{const f=fixture();for(const value of ['',null,'{}','{broken',record([]),record([{label:'x',x:-1,y:0}]),record([{label:'x',x:0,y:2}]),record([{label:'x',x:'0',y:0}]),record(Array(101).fill({label:'x',x:0,y:0})), ' '.repeat(65537)])assert.throws(()=>f.context.parseFigureAnnotations(value));assert.equal(f.context.figureSourceFor('file:missing'),null)});
test('recorded labels are escaped and never imply scientific verification',()=>{const f=fixture();const data=f.context.parseFigureAnnotations(record([{label:'<script>alert(1)</script>',x:0.4,y:0.5}]));const svg=f.context.figureSvg(data,{width:800,height:600,font:18,line:2,background:'white',labels:true,legend:true,provenance:true,title:'<title text>'},[],false);assert.match(svg,/RECORDED ANNOTATIONS.*UNVERIFIED/);assert.match(svg,/&lt;script&gt;/);assert.doesNotMatch(svg,/<script>/);assert.match(svg,/&lt;title text&gt;/);assert.match(svg,/Supplied note/)});
test('demo watermark remains even if optional labels and provenance hidden',()=>{const f=fixture();const svg=f.context.figureSvg(f.context.figureSourceFor('demo'),{width:800,height:600,font:16,line:2,background:'transparent',labels:false,legend:false,provenance:false,title:''},[],false);assert.match(svg,/STATIC DEMO.*NOT CALCULATED/);assert.doesNotMatch(svg,/fill="#FFFFFF"/);assert.doesNotMatch(svg,/Example label A/)});
test('record source is scoped to the current project and reset clears presentation',()=>{const f=fixture();f.context.p.files=[{id:'x',name:'annotation.json',data:record()}];assert.ok(f.context.figureSourceFor('file:x'));f.$('figureSource').value='file:x';f.context.p={id:'b',files:[]};assert.equal(f.context.figureSourceFor('file:x'),null);f.context.resetFigureWorkspace();assert.equal(f.$('figureSource').value,'');assert.equal(f.$('figureCanvas').innerHTML,'');assert.equal(f.$('figureSvgExport').disabled,true)});
test('figure export is bounded and uses text-only data without modifying project',()=>{const f=fixture();const before=JSON.stringify(f.context.p);f.$('figureSource').value='demo';f.context.renderFigure();f.context.exportFigureSvg();assert.equal(f.writes.length,1);assert.match(f.writes[0][1],/STATIC DEMO/);assert.equal(f.writes[0][2],'image/svg+xml');assert.equal(JSON.stringify(f.context.p),before);f.context.resetFigureWorkspace();f.context.exportFigureSvg();assert.equal(f.writes.length,1)});
test('stored preferences reject malformed and out of range values',()=>{const f=fixture();const prefs=f.context.normalizeVisualizationPrefs({mode:'bad',split:999,background3d:'url(evil)',font:-5,width:99999,height:0,background:'bad',labels:'false'});assert.equal(prefs.mode,'3d');assert.equal(prefs.split,50);assert.equal(prefs.width,800);assert.equal(prefs.height,600);assert.equal(prefs.background3d,'light');assert.equal(prefs.labels,true)});
test('3D settings use existing canvas only and unavailable capture is explained',async()=>{const f=fixture();f.context.applyViewerAppearance();assert.ok(f.resizes.some(x=>typeof x==='object'&&x.renderer));await f.context.captureViewerScreenshot();assert.match(f.notices.at(-1),/Load.*first/i)});
test('project reset and viewer resizing are wired into existing lifecycle',()=>{assert.match(html,/function resetProjectState\(\)[\s\S]*?resetFigureWorkspace\(\)/);assert.match(html,/ResizeObserver/);assert.match(html,/requestVisualizationResize/);assert.match(html,/installVisualizationWorkspace\(\)/)});
test('same-source refresh preserves label placement; changed source cannot inherit presentation',()=>{
 const f=fixture();const item={id:'x',name:'annotation.json',data:record()};f.context.p.files=[item];f.$('figureSource').value='file:x';f.context.renderFigure();f.$('figureLabel').value='0';f.context.adjustFigureLabel(12,0);const adjusted=f.$('figureCanvas').innerHTML;f.context.refreshFigureSources();assert.equal(f.$('figureCanvas').innerHTML,adjusted);
 f.$('figureTitle').value='Old presentation';item.data=record([{label:'Different recorded label',x:.7,y:.4}]);assert.equal(f.context.currentFigureExport(),null);f.context.refreshFigureSources();assert.equal(f.$('figureTitle').value,'');assert.match(f.$('figureCanvas').innerHTML,/Different recorded label/);assert.doesNotMatch(f.$('figureCanvas').innerHTML,/Old presentation/);
});
function pngFixture(){
 const f=fixture(),images=[],draws=[],revoked=[];const canvas={getContext:()=>({drawImage:(...args)=>draws.push(args)}),toBlob:cb=>cb({type:'image/png'})};
 f.context.Blob=class {constructor(parts,options){this.parts=parts;this.type=options.type}};
 f.context.URL={createObjectURL:()=> 'blob:figure',revokeObjectURL:id=>revoked.push(id)};
 f.context.Image=class {constructor(){images.push(this)}set src(v){this.url=v}};
 f.context.document.createElement=tag=>{assert.equal(tag,'canvas');return canvas};
 f.$('figureSource').value='demo';f.context.renderFigure();return {...f,images,draws,revoked,canvas};
}
test('PNG export rasterizes the full bounded figure at twice the requested dimensions',async()=>{
 const f=pngFixture();const job=f.context.exportFigurePng();assert.equal(f.$('figurePngExport').disabled,true);f.images[0].onload();await job;assert.equal(f.canvas.width,1600);assert.equal(f.canvas.height,1200);assert.equal(f.draws.length,1);assert.equal(f.writes[0][2],'image/png');assert.equal(f.revoked.length,1);assert.equal(f.$('figurePngExport').disabled,false);
});
test('pending PNG export cannot download after switching projects',async()=>{
 const f=pngFixture(),job=f.context.exportFigurePng();f.context.p={id:'new',files:[]};f.context.resetFigureWorkspace();f.images[0].onload();await job;assert.equal(f.writes.length,0);assert.equal(f.revoked.length,1);
});

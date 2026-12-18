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
test('compact panels and dedicated settings preserve one Mol* mount',()=>{
 for(const id of ['projectInputToggle','projectInputPanel','structurePanel','figureSettings','vizDivider','figureAspectLock','figureTitleVisible'])assert.match(html,new RegExp('id="'+id+'"'));
 assert.equal((html.match(/id="molhost"/g)||[]).length,1);
 assert.match(html,/id="vizDivider"[^>]*role="separator"/);
 assert.match(html,/\.visual-panels\[data-mode="split"\]/);
});
test('split changes resize existing viewer and support pointer and keyboard limits',()=>{
 const f=fixture(),v=f.context.viewer;f.context.setVisualizationMode('split');
 assert.equal(f.context.setVisualizationSplit(61),61);assert.equal(f.$('visualPanels').style['--viz-split'],'61%');
 assert.equal(f.context.setVisualizationSplit(99),75);assert.equal(f.context.setVisualizationSplit(-1),25);
 f.$('visualPanels').getBoundingClientRect=()=>({left:100,width:600});f.context.resizeSplitFromPointer(460);assert.equal(f.$('vizSplitRatio').value,'60');
 f.context.adjustSplitFromKey('ArrowLeft');assert.equal(f.$('vizSplitRatio').value,'55');assert.equal(f.context.viewer,v);assert.ok(f.resizes.length>=5);
});
test('collapsible panel preferences are independently persisted without touching project',()=>{
 const f=fixture();f.context.setVisualizationPanel('input',false);f.context.setVisualizationPanel('structures',false);f.context.setVisualizationPanel('settings',false);
 assert.equal(f.$('projectInputPanel').hidden,true);assert.equal(f.$('structurePanel').open,false);assert.equal(f.$('figureSettings').open,false);
 const prefs=JSON.parse(f.storage.get('gnina-viz-preferences-v1'));assert.equal(prefs.inputOpen,false);assert.equal(prefs.structuresOpen,false);assert.equal(prefs.settingsOpen,false);assert.deepEqual(f.context.p,{id:'a',files:[]});
});
test('aspect ratio lock respects bounds and persists numeric dimensions',()=>{
 const f=fixture();f.context.setFigureAspectLock(true);f.context.resizeFigureDimension('width',1200);assert.equal(f.$('figureHeight').value,'900');
 f.context.resizeFigureDimension('height',1200);assert.equal(f.$('figureWidth').value,'1600');
 f.context.setFigureAspectLock(false);f.context.resizeFigureDimension('width',640);assert.equal(f.$('figureHeight').value,'1200');
 assert.equal(JSON.parse(f.storage.get('gnina-viz-preferences-v1')).aspectLock,false);
});
const illustrated=(overrides={})=>JSON.stringify({schema:'gs-static-annotations-v1',title:'Recorded illustration',provenance:'Inert supplied drawing',annotations:[{label:'Note',x:.2,y:.3,category:'note'},{label:'Guide',x:.7,y:.6,category:'guide'}],illustration:{segments:[{x1:.25,y1:.4,x2:.65,y2:.4}],labels:[{text:'<literal>',x:.7,y:.4}]},...overrides});
test('recorded illustration is explicit geometry, categories and distinct styles',()=>{
 const f=fixture(),m=f.context.parseFigureAnnotations(illustrated());assert.equal(m.illustration.segments.length,1);assert.equal(m.annotations[1].category,'guide');
 const svg=f.context.figureSvg(m,{background:'dark',titleVisible:false,legend:true},[],false);
 assert.match(svg,/RECORDED ANNOTATIONS.*UNVERIFIED/);assert.match(svg,/fill="#263238"/);assert.match(svg,/data-illustration="recorded"/);assert.match(svg,/&lt;literal&gt;/);assert.doesNotMatch(svg,/<literal>/);assert.match(svg,/stroke-dasharray="8 5"/);assert.match(svg,/stroke-dasharray="2 5"/);assert.match(svg,/Presentation categories/);assert.doesNotMatch(svg,/>Recorded illustration<\/text>/);
});
test('bad drawing primitives and categories rejected rather than inferred or silently dropped',()=>{
 const f=fixture();for(const bad of [illustrated({illustration:{segments:[{x1:0,y1:0,x2:2,y2:1}],labels:[]}}),illustrated({illustration:{segments:[],labels:[{text:'bad',x:'0',y:0}]}}),illustrated({illustration:{segments:Array(201).fill({x1:0,y1:0,x2:1,y2:1}),labels:[]}}),illustrated({illustration:'<svg onload="bad()"/>'}),illustrated({annotations:[{label:'x',x:0,y:0,category:'unknown'}]})])assert.throws(()=>f.context.parseFigureAnnotations(bad));
});
test('static example has illustration and mandatory demo label even with optional content off',()=>{
 const f=fixture(),m=f.context.figureSourceFor('demo');assert.ok(m.illustration.segments.length);const svg=f.context.figureSvg(m,{titleVisible:false,labels:false,legend:false,provenance:false,background:'transparent'});assert.match(svg,/STATIC DEMO.*NOT CALCULATED/);assert.match(svg,/data-illustration="demo"/);assert.doesNotMatch(svg,/Example label A|Presentation categories|fill="#FFFFFF"/);
});
test('new illustration source never inherits another project labels or geometry',()=>{
 const f=fixture();f.context.p.files=[{id:'x',name:'illustration.json',data:illustrated()}];f.$('figureSource').value='file:x';f.context.renderFigure();assert.match(f.$('figureCanvas').innerHTML,/data-illustration/);f.context.p={id:'b',files:[]};f.context.resetFigureWorkspace();assert.equal(f.$('figureCanvas').innerHTML,'');assert.equal(f.context.currentFigureExport(),null);
});
test('visualization panel interactions cannot change the saved project mode',()=>{
 const wire=html.match(/\$\$\('\[data-left\]'\)\.forEach[^\n]+/)[0];
 assert.match(wire,/\$\$\('\.modebar button\[data-mode\]'\)\.forEach\(b=>b\.onclick=/);
 assert.doesNotMatch(wire,/\$\$\('\[data-mode\]'\)/);
});

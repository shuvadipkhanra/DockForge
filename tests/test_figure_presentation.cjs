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
// Tests-first GS15C: static educational presentation, not interaction inference.
test('fresh 3D background is white, explicit legacy choices and malformed-value fallback survive',()=>{
 const f=fixture();for(const value of [{},null,undefined])assert.equal(f.context.normalizeVisualizationPrefs(value).background3d,'white');
 for(const background3d of ['light','white','graphite'])assert.equal(f.context.normalizeVisualizationPrefs({background3d}).background3d,background3d);
 assert.equal(f.context.normalizeVisualizationPrefs({background3d:'invalid'}).background3d,'light');
 f.context.applyViewerAppearance();assert.equal(f.resizes.at(-1).renderer.backgroundColor,0xFFFFFF);
});
test('native viewport controls have scoped high contrast styling without hiding native actions',()=>{
 assert.match(html,/#molhost \.msp-viewport-controls-buttons button\s*\{[^}]*color:#263238[^}]*background:#FFFFFF/);
 assert.match(html,/#molhost \.msp-viewport-controls-buttons button:focus-visible/);
 assert.match(html,/viewportShowReset:true,viewportShowScreenshotControls:true,viewportShowSettings:true/);
});
test('static example is an explicitly educational skeletal drawing with authored callouts, never an inferred interaction',()=>{
 const f=fixture(),m=f.context.figureSourceFor('demo');assert.match(m.title,/Benzene.*educational/i);assert.equal(m.illustration.segments.length,9);
 assert.equal(m.annotations.length,3);assert.ok(m.annotations.every(a=>Number.isFinite(a.labelX)&&Number.isFinite(a.labelY)));
 assert.match(m.provenance,/not a project result/i);
 const svg=f.context.figureSvg(m,{background:'white'});assert.match(svg,/STATIC DEMO — NOT CALCULATED/);assert.match(svg,/Ring outline/);assert.match(svg,/Double bond/);assert.match(svg,/Carbon vertex/);assert.match(svg,/Presentation categories · not interaction types/);
});
function segments(svg){return Array.from(svg.match(/<g data-illustration="demo"[^>]*>([\s\S]*?)<\/g>/)[1].matchAll(/<line x1="([\d.]+)" y1="([\d.]+)" x2="([\d.]+)" y2="([\d.]+)"/g),m=>m.slice(1).map(Number))}
function lengths(svg){return segments(svg).map(([x,y,u,v])=>Math.hypot(u-x,v-y))}
test('educational drawing keeps aspect ratio at wide, tall and minimum figure sizes',()=>{
 const f=fixture(),m=f.context.figureSourceFor('demo');for(const [width,height] of [[800,600],[1600,240],[320,1200],[320,240]]){
  const svg=f.context.figureSvg(m,{width,height,font:28,line:5});const l=lengths(svg).slice(0,6);assert.equal(l.length,6);assert.ok(Math.max(...l)/Math.min(...l)<1.01,'ring sides stay equal');
  for(const [x,y,u,v] of segments(svg))assert.ok([x,u].every(n=>n>=0&&n<=width)&&[y,v].every(n=>n>=0&&n<=height));
  assert.match(svg,new RegExp('width="'+width+'" height="'+height+'"'));
 }
});
test('small figure typography is bounded and all annotation cards remain inside the canvas',()=>{
 const f=fixture(),svg=f.context.figureSvg(f.context.figureSourceFor('demo'),{width:320,height:240,font:28,line:5});
 assert.match(svg,/data-figure-font="(?:1[2-9]|20)"/);
 const cards=[...svg.matchAll(/<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"/g)];assert.equal(cards.length,3);
 for(const c of cards){const [x,y,w,h]=c.slice(1).map(Number);assert.ok(x>=0&&y>=0&&x+w<=320&&y+h<=240);}
});
test('authored callout placement is adjustable without altering the drawing or project',()=>{
 const f=fixture(),before=JSON.stringify(f.context.p);f.$('figureSource').value='demo';f.context.renderFigure();const a=f.context.currentFigureExport();f.$('figureLabel').value='0';f.context.adjustFigureLabel(18,0);const b=f.context.currentFigureExport();assert.notEqual(a,b);assert.deepEqual(segments(a),segments(b));assert.equal(JSON.stringify(f.context.p),before);f.context.refreshFigureSources();assert.equal(f.context.currentFigureExport(),b);f.context.p={id:'b',files:[]};f.context.resetFigureWorkspace();assert.equal(f.context.currentFigureExport(),null);assert.equal(f.$('figureCanvas').innerHTML,'');
});
test('optional appearance never removes mandatory demonstration identification or includes project records',()=>{
 const f=fixture();f.context.p.files=[{id:'x',name:'record.json',data:'PRIVATE-RECORD'}];const m=f.context.figureSourceFor('demo');const svg=f.context.figureSvg(m,{labels:false,legend:false,titleVisible:false,provenance:false,background:'transparent'});assert.match(svg,/STATIC DEMO — NOT CALCULATED/);assert.doesNotMatch(svg,/Ring outline|Double bond|Carbon vertex|Presentation categories|PRIVATE-RECORD|fill="#FFFFFF"/);assert.equal(segments(svg).length,9);
});

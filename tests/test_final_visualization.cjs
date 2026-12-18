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
// GS20A: presentation-only changes; inert annotation text and drawing primitives.
test('empty figure keeps source selector, hides irrelevant controls and avoids duplicate status',()=>{
 const f=fixture(); f.context.renderFigure();
 assert.equal(f.$('figureStatus').textContent,'');assert.equal(f.$('figureEmpty').hidden,false);
 for(const id of ['figureZoomLabel','figureZoom','figureResetView','figureAdvanced'])assert.equal(f.$(id).hidden,true,id);
 assert.equal(f.$('figureSource').hidden,false);assert.equal(f.$('figureSvgExport').disabled,true);
 assert.match(html,/<h3 class="viz-title">2D figure<\/h3>/);
});
test('valid illustration reveals controls and reset or malformed input hides them without hiding errors',()=>{
 const f=fixture();f.$('figureSource').value='demo';f.context.renderFigure();
 for(const id of ['figureZoomLabel','figureZoom','figureResetView','figureAdvanced'])assert.equal(f.$(id).hidden,false,id);
 assert.equal(f.$('figureEmpty').hidden,true);assert.match(f.context.currentFigureExport(),/STATIC DEMO — NOT CALCULATED/);
 f.$('figureAdvanced').open=true;f.context.p.files=[{id:'bad',name:'bad.json',data:'{'}];f.$('figureSource').value='file:bad';f.context.renderFigure();
 assert.match(f.$('figureStatus').textContent,/Malformed annotation JSON/);assert.equal(f.$('figureAdvanced').hidden,true);assert.equal(f.$('figureAdvanced').open,false);assert.equal(f.context.currentFigureExport(),null);
 f.context.p={id:'other',files:[]};f.context.resetFigureWorkspace();assert.equal(f.$('figureStatus').textContent,'');assert.equal(f.$('figureZoom').hidden,true);assert.equal(f.context.currentFigureExport(),null);
});
test('recorded text over supplied drawing segments has a legible outline and preserves provenance',()=>{
 const f=fixture(),m=f.context.parseFigureAnnotations(JSON.stringify({schema:'gs-static-annotations-v1',title:'Inert drawing',provenance:'Supplied educational record',annotations:[{label:'Guide',x:.5,y:.5}],illustration:{segments:[{x1:.2,y1:.5,x2:.8,y2:.5}],labels:[{text:'A & B',x:.5,y:.5}]}}));
 for(const background of ['white','dark','transparent']){const svg=f.context.figureSvg(m,{background});assert.match(svg,/paint-order="stroke fill"[^>]*>A &amp; B<\/text>/);assert.match(svg,/RECORDED ANNOTATIONS — UNVERIFIED/);assert.match(svg,/Supplied educational record/);}
});

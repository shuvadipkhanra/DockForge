'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const css=html.slice(html.indexOf('<style>'),html.indexOf('</style>'));
const hiddenRules=css.match(/[^{}]+\{[^{}]*display\s*:\s*none\s*!important[^{}]*\}/g)||[];
const selectors=hiddenRules.flatMap(rule=>rule.slice(0,rule.indexOf('{')).split(',').map(s=>s.trim()));
const ids=['vizSettingsToggle','figureSettings','figureSource','figureWidth','figureHeight','figureAspectLock','figureFont','figureLine','figureBackground','figureTitle','figureLabels','figureLegend','figureTitleVisible','figureProvenance','figureZoom','figurePanLeft','figurePanRight','figurePanUp','figurePanDown','figureSvgExport','figurePngExport','poseDownload','studioSettingsBtn'];
function fixture(saved={}){
 const start=html.indexOf('// GS15A visualization workspace begin'),end=html.indexOf('// GS15A visualization workspace end');
 const nodes={},storage=new Map([['gnina-viz-preferences-v1',JSON.stringify(saved)]]),writes=[],notices=[];
 const $=id=>nodes[id]??={value:'',textContent:'',innerHTML:'',hidden:false,disabled:false,open:false,style:{setProperty(k,v){this[k]=v}},dataset:{},setAttribute(k,v){this[k]=v},replaceChildren(){},append(){},addEventListener(k,fn){this[k]=fn}};
 const c={$: $,p:{id:'project-a',files:[]},viewer:null,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},requestAnimationFrame:fn=>fn(),toast:m=>notices.push(m),download:(...args)=>writes.push(args),el:(tag,text)=>({tag,text}),document:{addEventListener(){}},window:{}};
 vm.createContext(c);vm.runInContext(html.slice(start,end),c);return {c,$,storage,writes,notices};
}
test('integration styling no longer blanket-hides recorded presentation controls',()=>{
 for(const id of ['vizSettingsToggle','figureSettings'])assert.ok(!selectors.includes('body[data-scientific="true"] #'+id),id);
 assert.ok(!selectors.includes('body[data-scientific="true"] #figurePanel .figure-controls'));
 // Existing scientific action must not become newly exposed by restoration of its parent.
 assert.ok(selectors.includes('body[data-scientific="true"] #prolifAnalyzeBtn'));
 assert.match(css,/#visualWorkspace:not\(:has\(#figureCanvas > svg\)\)[^{}]*#vizSettingsToggle/);
 assert.match(css,/#visualWorkspace:not\(:has\(#figureCanvas > svg\)\)[^{}]*#figureSettings/);
 assert.match(css,/#visualWorkspace:has\(#visualPanels\[data-mode="interactions"\]\)[^{}]*#vizSettingsToggle/);
});
test('static figure canvas is not forced into the alternate image-only layout',()=>{
 assert.doesNotMatch(css,/body\[data-scientific="true"\] \.figure-canvas\s*\{display:flex!important/);
 assert.match(css,/body\[data-scientific="true"\] #projectWork\[data-subsection\] \.figure-canvas:has\(> svg\)\s*\{[^}]*display:grid!important/);
});
test('Settings is a conventional outlined cog with retained accessibility and handler',()=>{
 const button=html.match(/<button\b[^>]*id="studioSettingsBtn"[^>]*>[\s\S]*?<\/button>/)?.[0];assert.ok(button);
 assert.match(button,/aria-label="Settings"/);assert.match(button,/title="Settings"/);assert.match(button,/<svg class="ui-icon" aria-hidden="true" viewBox="0 0 24 24" focusable="false">/);
 assert.match(button,/<circle cx="12" cy="12" r="3"\/>/);
 assert.match(button,/<path d="M(?:10 2h4|12\.22 2h-\.44)[^"<>]+[Zz]"\/>/);assert.doesNotMatch(button,/M12 2v4m0 12v4/);
 assert.match(html,/\$\('studioSettingsBtn'\)\.onclick=openStudioSettings;/);
 assert.match(css,/#studioSettingsBtn:active/);assert.match(css,/body:has\(#modal\[open\] #modalBody > \.studio-settings\) #studioSettingsBtn/);
 assert.match(css,/#studioSettingsBtn:focus-visible/);
});
test('all recovered controls are unique and remain outside the global Settings Centre',()=>{
 for(const id of ids)assert.equal((html.match(new RegExp('id="'+id+'"','g'))||[]).length,1,id);
 const general=html.match(/\/\* GS25A general settings start \*\/([\s\S]*?)\/\* GS25A general settings end \*\//)[1];
 assert.doesNotMatch(general,/figureWidth|figureHeight|figureAspectLock|figureFont|figureLine|figureBackground/);
});
test('valid recorded and educational illustrations retain appearance, zoom and provenance',()=>{
 const f=fixture();f.c.installVisualizationWorkspace();f.c.syncWorkspaceSubsection('Pose review');f.$('vizSplit').onclick();f.$('figureChooseExample').onclick();f.$('vizSettingsToggle').onclick();
 assert.equal(f.$('figureSettings').hidden,false);assert.equal(f.$('vizSettingsToggle')['aria-expanded'],'true');
 f.$('figureAspectLock').checked=true;f.$('figureAspectLock').onchange();f.$('figureWidth').value='1200';f.$('figureWidth').onchange();assert.equal(f.$('figureHeight').value,'900');
 f.$('figureFont').value='20';f.$('figureFont').onchange();f.$('figureLine').value='3';f.$('figureLine').onchange();
 f.$('figureBackground').value='transparent';f.$('figureBackground').onchange();f.$('figureTitle').value='Inert education';f.$('figureTitle').oninput();
 f.$('figureZoom').value='200';f.$('figureZoom').oninput();f.$('figurePanRight').onclick();
 let svg=f.c.currentFigureExport(true);assert.match(svg,/width="1200" height="900" viewBox="0 0 1200 900"/);assert.match(svg,/STATIC DEMO — NOT CALCULATED/);assert.match(svg,/Inert education/);assert.doesNotMatch(svg,/<rect width="100%" height="100%"/);
 f.c.syncWorkspaceSubsection('Docking project');assert.equal(f.$('figureSettings').hidden,true);f.c.syncWorkspaceSubsection('Pose review');assert.equal(f.c.currentFigureExport(true),svg);
 f.c.p={id:'project-b',files:[]};f.c.resetFigureWorkspace();assert.equal(f.c.currentFigureExport(true),null);assert.equal(f.$('figureTitle').value,'');assert.equal(f.$('figureZoom').value,'100');
 const data=JSON.stringify({schema:'gs-static-annotations-v1',title:'Recorded inert figure',provenance:'Supplied educational record',annotations:[{label:'Example label',x:.5,y:.5}]});
 f.c.p.files=[{id:'record',name:'record.json',data}];f.$('figureSource').value='file:record';f.$('figureSource').onchange();svg=f.c.currentFigureExport(true);
 assert.match(svg,/RECORDED ANNOTATIONS — UNVERIFIED/);assert.match(svg,/Supplied educational record/);
 f.$('figureLabels').checked=false;f.$('figureLabels').onchange();f.$('figureLegend').checked=false;f.$('figureLegend').onchange();assert.doesNotMatch(f.c.currentFigureExport(true),/Example label|Presentation categories/);
});
test('a displaced inline figure cannot be exported as the currently displayed record',()=>{
 const f=fixture();f.$('figureSource').value='demo';f.c.renderFigure();const canvas=f.$('figureCanvas');
 // Represent ordinary DOM children; the alternate display is an inert placeholder, not a scientific result.
 canvas.firstElementChild={localName:'svg'};assert.ok(f.c.currentFigureExport(true));
 canvas.firstElementChild={localName:'div'};assert.equal(f.c.currentFigureExport(true),null);f.c.exportFigureSvg();assert.equal(f.writes.length,0);
 canvas.firstElementChild=null;assert.equal(f.c.currentFigureExport(true),null);
});

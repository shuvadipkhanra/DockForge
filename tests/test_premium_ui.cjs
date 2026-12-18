const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const fragment=(a,b)=>html.slice(html.indexOf(a),html.indexOf(b,html.indexOf(a)+a.length));
function fixture(){
 const nodes={},loads=[],clears=[];
 const $=id=>nodes[id]??={value:'',textContent:'',hidden:false,disabled:false,style:{},classList:{add(){},remove(){},toggle(){}},dataset:{}};
 const record=(id,data)=>({id,role:'receptor',name:'inert.pdb',data});
 const c={$,p:{id:'a',files:[record('shared','inert A')]},workspaceSubsection:'docking',activeRight:'viewer',viewerBusy:false,viewerGeneration:0,viewerClear:Promise.resolve(),toast(){},structureParts:f=>[f.data],getMol:async()=>({}),effectiveVisualizationMode:()=> '3d',viewer:{plugin:{clear:async()=>clears.push(1)},loadStructureFromData:async data=>loads.push(data)}};
 $('recSelect').value='shared';vm.createContext(c);
 for(const [a,b] of [['function clearViewer(){','let molPromise;'],['function formatFor(name)','function csvParse('],['// GS15B-FIX03 smart display begin','// GS15B-FIX03 smart display end']])vm.runInContext(fragment(a,b),c);
 return {c,$,loads,record};
}
async function settle(){for(let i=0;i<80;i++)await Promise.resolve()}
test('Docking automatically displays only current records and coalesces unchanged selections',async()=>{
 const f=fixture(),c=f.c,before=JSON.stringify(c.p);c.queuePoseDisplay();c.queuePoseDisplay();await settle();assert.deepEqual(f.loads,['inert A']);assert.equal(f.$('molhost').style.visibility,'visible');c.workspaceSubsection='pose';c.queuePoseDisplay();await settle();assert.deepEqual(f.loads,['inert A']);assert.equal(JSON.stringify(c.p),before);
});
test('normal viewer rejects ambiguous selections and never reappears with a stale project load',async()=>{
 const f=fixture(),c=f.c;let release;const gate=new Promise(r=>release=r);c.viewer.loadStructureFromData=async data=>{f.loads.push(data);if(data==='inert A')await gate};c.queuePoseDisplay();await settle();assert.deepEqual(f.loads,['inert A']);c.p={id:'b',files:[f.record('shared','inert B')]};c.clearViewer();await settle();assert.equal(f.$('molhost').style.visibility,'hidden');release();await settle();assert.deepEqual(f.loads,['inert A','inert B']);c.p.files.push(f.record('shared','ambiguous'));c.queuePoseDisplay();await settle();assert.equal(f.$('molhost').style.visibility,'hidden');assert.match(f.$('viewerMessage').textContent,/ambiguous/);
});
test('normal viewer removes duplicate tools and structure list from visible layout, retains single shared mount',()=>{
 for(const selector of ['#viz3dTools','#structurePanel','.viz-3d .viz-title'])assert.ok(html.includes('#projectWork[data-subsection="docking"] '+selector),selector);
 assert.match(html,/id="viewerContextInfo"/);assert.equal((html.match(/id="molhost"/g)||[]).length,1);assert.match(html,/viewportShowReset:true,viewportShowScreenshotControls:true,viewportShowSettings:true/);assert.match(html,/#projectWork\[data-subsection="docking"\] \.viewer-context-selects\{[^}]*grid-template-columns/);
});
test('global actions retain primary text, local SVG, accessible icon names and a single archive disclosure',()=>{
 const top=fragment('<header class="top compact-top">','</header>');
 assert.match(top,/<button[^>]*class="primary ui-action"[^>]*id="newBtn"[^>]*>[\s\S]*?New project<\/button>/);
 for(const [id,label] of [['demoBtn','Demo'],['historyBtn','History'],['fullScreen','Enter full screen']]){const b=top.match(new RegExp('<button[^>]*id="'+id+'"[^>]*>[\\s\\S]*?<\\/button>'))?.[0];assert.ok(b,id);assert.ok(b.includes('aria-label="'+label+'"')&&b.includes('title="'+label+'"'));assert.match(b,/<svg[^>]*aria-hidden="true"/);}
 const menu=fragment('<details id="archiveMenu"','</details>');assert.match(menu,/<summary[^>]*aria-label="Archives, backup and restore"/);for(const id of ['backupProject','restoreProject'])assert.ok(menu.includes('id="'+id+'"'));assert.match(html,/\$\('archiveActions'\)\.prepend\(archiveBtn\)/);
});
test('archive disclosure closes on Escape, outside click and action selection; returns focus without intercepting handlers',()=>{
 const listeners={},calls=[];const summary={focus:()=>calls.push('focus')};const menu={open:true,contains:x=>x==='inside',addEventListener:(k,v)=>listeners[k]=v};const $=id=>({archiveMenu:menu,archiveSummary:summary,modal:{open:false}}[id]);const doc={addEventListener:(k,v)=>listeners[k]=v};const c={$,document:doc};vm.createContext(c);vm.runInContext(fragment('function installArchiveDisclosure(){','function syncFullscreenAction('),c);c.installArchiveDisclosure();listeners.keydown({key:'Escape',preventDefault:()=>calls.push('prevent')});assert.equal(menu.open,false);assert.deepEqual(calls,['prevent','focus']);menu.open=true;listeners.pointerdown({target:'outside'});assert.equal(menu.open,false);menu.open=true;listeners.click({target:{closest:()=>({})}});assert.equal(menu.open,false);assert.deepEqual(calls,['prevent','focus','focus']);
});
test('fullscreen action state reflects actual browser state and switches accessible label/icon',()=>{
 const b={innerHTML:'',setAttribute(k,v){this[k]=v}};const c={$:()=>b,document:{fullscreenElement:null},premiumIcon:k=>k};vm.createContext(c);vm.runInContext(fragment('function syncFullscreenAction(','function installPremiumToolbar('),c);c.syncFullscreenAction();assert.equal(b['aria-label'],'Enter full screen');assert.equal(b.innerHTML,'expand');c.document.fullscreenElement={};c.syncFullscreenAction();assert.equal(b['aria-label'],'Exit full screen');assert.equal(b.title,'Exit full screen');assert.equal(b.innerHTML,'minimize');
});
test('removed structure disclosure does not build redundant record buttons; dropdown still receives every record',()=>{
 const body=fragment('function renderSelections(){','function clearViewer(){');assert.match(body,/options\(l,poses,l.value\)/);assert.doesNotMatch(body,/poses\.slice\(0,250\)|box\.append\(button/);
});
test('figure settings icon is preserved when drawer visibility is synchronized',()=>{
 const toggle={setAttribute(k,v){this[k]=v}},settings={};const c={$:id=>id==='figureSettings'?settings:toggle,vizPrefs:{settingsOpen:false},effectiveVisualizationMode:()=> 'split',premiumIcon:()=>'<svg aria-hidden="true"></svg>'};vm.createContext(c);vm.runInContext(fragment('function syncFigureSettingsDrawer(){','let figureAspect='),c);c.syncFigureSettingsDrawer();assert.match(toggle.innerHTML,/<svg[^>]*aria-hidden="true"/);assert.match(toggle.innerHTML,/Figure Settings/);c.vizPrefs.settingsOpen=true;c.syncFigureSettingsDrawer();assert.equal(toggle['aria-expanded'],'true');assert.match(toggle.innerHTML,/Figure Settings/);
});

const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
function fixture(){
 const nodes={},storage=new Map(),events={},classes=new Set(),requests=[];
 const $=id=>nodes[id]??={textContent:'',disabled:false,title:'',value:'',addEventListener(){}};
 const shell={classList:{contains:k=>classes.has(k),toggle(k,v){const on=v??!classes.has(k);if(on)classes.add(k);else classes.delete(k);return on}}};
 const context={$,p:{id:'project',updated:1},pendingProjectWrites:new Set(),localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},document:{querySelector:()=>shell},window:{addEventListener:(k,v)=>events[k]=v},fetch:async()=>({ok:true,json:async()=>({location:'/tmp/example',storage_class:'temporary-location',state:'accessible'})}),AbortController,setTimeout,clearTimeout,toast(){}};
 const start=html.indexOf('function hasUnsavedWorkspace()'),end=html.indexOf('function installWorkspaceTools()');
 assert.ok(start>=0&&end>start,'workspace helper functions present');
 vm.createContext(context);vm.runInContext(html.slice(start,end),context);return {context,$,storage,classes,events};
}
test('unsaved and pending states require leave warning',()=>{const f=fixture();for(const value of ['Unsaved project','Unsaved changes','Unsaved changes · Save failed','Browser copy · save to workspace','Saving to workspace…']){f.$('saveState').textContent=value;assert.equal(f.context.hasUnsavedWorkspace(),true,value)}f.$('saveState').textContent='Saved to workspace';assert.equal(f.context.hasUnsavedWorkspace(),false);f.context.pendingProjectWrites.add('project');assert.equal(f.context.hasUnsavedWorkspace(),true)});
test('interface preference is independent of project',()=>{const f=fixture();f.context.toggleRailPreference();assert.equal(f.storage.get('gnina-ui-rail-collapsed'),'true');assert.equal(f.classes.has('rail-small'),true);assert.deepEqual(f.context.p,{id:'project',updated:1});f.context.toggleRailPreference();assert.equal(f.storage.get('gnina-ui-rail-collapsed'),'false')});
test('workspace status describes location and temporary class',async()=>{const f=fixture();await f.context.refreshWorkspace();assert.match(f.$('workspaceState').textContent,/temporary/i);assert.match(f.$('workspaceState').textContent,/\/tmp\/example/)});
test('workspace unavailable then recovers without exposing raw error',async()=>{const f=fixture();f.context.fetch=async()=>{throw Error('/private/internal')};await f.context.refreshWorkspace();assert.match(f.$('workspaceState').textContent,/unavailable/i);assert.doesNotMatch(f.$('workspaceState').textContent,/private/);f.context.fetch=async()=>({ok:true,json:async()=>({location:'/home/example',storage_class:'persistent-designated',state:'accessible'})});await f.context.refreshWorkspace();assert.match(f.$('workspaceState').textContent,/persistent/i)});
test('browser wiring and safe save preconditions present',()=>{assert.match(html,/addEventListener\('beforeunload'/);assert.match(html,/X-Project-Expected-Updated/);assert.match(html,/id="workspaceState"/);assert.match(html,/id="backupProject"/);assert.match(html,/id="restoreProject"/)});

function toolsFixture(){
 const nodes={},storage=new Map(),events={},classes=new Set(),notices=[],downloads=[],writes=[];
 const $=id=>nodes[id]??={textContent:'',disabled:false,title:'',value:'',addEventListener(){},click(){this.clicked=true}};
 const shell={classList:{toggle(k,v){const on=v??!classes.has(k);if(on)classes.add(k);else classes.delete(k);return on}}};
 const owner={id:'project',updated:1,notes:'unsaved'};
 const context={$,p:owner,pendingProjectWrites:new Set(),localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v)},document:{querySelector:()=>shell},window:{addEventListener:(k,v)=>events[k]=v},fetch:async()=>({ok:true,json:async()=>({location:'/tmp/example',storage_class:'temporary-location',state:'accessible'})}),AbortController,setTimeout,clearTimeout,toast:x=>notices.push(x),download:(...x)=>downloads.push(x),projectAPI:async(path,options)=>{writes.push({path,options});return {id:'restored',updated:1}}};
 const start=html.indexOf('function hasUnsavedWorkspace()'),end=html.indexOf("$('railToggle').onclick=toggleRailPreference;");
 vm.createContext(context);vm.runInContext(html.slice(start,end),context);context.installWorkspaceTools();return {context,$,storage,classes,events,notices,downloads,writes,owner};
}
test('backup response must match the active project and downloads saved bytes only',async()=>{
 const f=toolsFixture();f.context.fetch=async()=>({ok:true,text:async()=>JSON.stringify({backup:{project:{id:'wrong'}}})});await f.$('backupProject').onclick();assert.equal(f.downloads.length,0);assert.match(f.notices.at(-1),/identity mismatch/);
 f.context.fetch=async()=>({ok:true,text:async()=>JSON.stringify({backup:{project:{id:'project'}}})});await f.$('backupProject').onclick();assert.equal(f.downloads.length,1);assert.match(f.notices.at(-1),/unsaved browser edits are excluded/);assert.equal(f.context.p,f.owner);
});
test('restore rejection retains active unsaved state and unlocks control',async()=>{
 const f=toolsFixture();f.context.projectAPI=async()=>{throw Error('Project already exists')};const event={target:{files:[{size:10,text:async()=>'{"backup":{"project":{"id":"restored"}}}'}],value:'selected'}};await f.$('restoreBackupFile').onchange(event);assert.equal(f.context.p,f.owner);assert.equal(f.owner.notes,'unsaved');assert.match(f.notices.at(-1),/Project already exists/);assert.equal(f.$('restoreProject').disabled,false);
});
test('restore never replaces active edits and validates returned identity',async()=>{
 const f=toolsFixture();const text=JSON.stringify({backup:{project:{id:'restored'}}});const event={target:{files:[{size:text.length,text:async()=>text}],value:'selected'}};await f.$('restoreBackupFile').onchange(event);assert.equal(f.context.p,f.owner);assert.equal(f.writes.length,1);assert.equal(f.writes[0].options.body,text);assert.match(f.notices.at(-1),/current edits were kept/);
 f.context.projectAPI=async()=>({id:'wrong',updated:1});await f.$('restoreBackupFile').onchange(event);assert.match(f.notices.at(-1),/identity mismatch/);assert.equal(f.context.p,f.owner);
});
test('concurrent workspace checks share one confirmed location for startup restoration',async()=>{
 const f=fixture();let complete,calls=0;f.context.fetch=()=>{calls++;return new Promise(r=>{complete=r})};
 const a=f.context.refreshWorkspace(),b=f.context.refreshWorkspace();assert.equal(calls,1);
 complete({ok:true,json:async()=>({location:'/tmp/inert',storage_class:'temporary-location',state:'accessible'})});
 const [first,second]=await Promise.all([a,b]);assert.equal(first.location,'/tmp/inert');assert.equal(second.location,first.location);assert.equal(f.context.refreshWorkspace.location,first.location);
 f.context.fetch=async()=>{throw Error('unavailable')};assert.equal(await f.context.refreshWorkspace(),null);assert.equal(f.context.refreshWorkspace.location,null);
});

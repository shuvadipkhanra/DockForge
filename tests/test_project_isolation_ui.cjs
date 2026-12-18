const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const fragment=(a,b)=>html.slice(html.indexOf(a),html.indexOf(b,html.indexOf(a)));
const startupHint=(id,workspace='/workspace/current')=>JSON.stringify({id,workspace});
function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}}
function el(tag,text=''){return {tag,textContent:text,value:'',style:{},children:[],disabled:false,append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x},get firstElementChild(){return this.children[0]},classList:{add(){},remove(){},toggle(){}},focus(){},setAttribute(){}}}
function fixture(){
 const nodes={}, requests=[], notices=[], downloads=[], loaded=[], confirms=[];
 const $=id=>nodes[id]??=el('div');
 const dialog=$('modal');dialog.open=false;dialog.close=()=>{dialog.open=false};dialog.showModal=()=>{dialog.open=true};dialog.addEventListener=()=>{};dialog.removeEventListener=()=>{};
 const a={id:'a',files:[{id:'shared',name:'a.txt',data:'alpha',size:5}],rows:[],config:{}},b={id:'b',files:[{id:'shared',name:'b.txt',data:'bravo',size:5}],rows:[],config:{}};
 const context={p:a,db:null,sort:{},visibleCols:null,el,$,$$:()=>[],button:(text,fn)=>Object.assign(el('button',text),{onclick:fn}),
 refreshWorkspace:Object.assign(async()=>({location:'/workspace/current'}),{location:'/workspace/current'}),
 pendingProjectWrites:new Set(),importTickets:{},navigationGeneration:0,projectAPI:(url,options)=>{const d=deferred();requests.push({...d,url,options});return d.promise},
 toast:x=>notices.push(x),download:(...x)=>downloads.push(x),encodeURIComponent,decodeURIComponent,
 modal:(title,box)=>{$('modalBody').replaceChildren(box);dialog.open=true},
 confirmInApp:(title,message,action)=>confirms.push(action),loadProject:q=>{loaded.push(q);context.p=q},
 switchRight(){},makeProject:()=>({id:'new',files:[],rows:[]}),newProject(){},sync(){},
 dirty(){},renderLibrary(){},renderAll(){},clearViewer(){},renderResults(){},renderSelections(){},renderConfig(){},fieldRender(){},renderPoseCount(){},
 localStorage:{setItem(){},getItem(){return null},removeItem(){}},document:{querySelector(){return null}},
 csvParse:text=>[{text}],parseLibrary:text=>[{text}],originalFor:(q,id)=>q.original_files?.find(x=>x.file_id===id),
 fileSize:n=>String(n),formatFor:()=> 'text',crypto:{randomUUID:()=> 'new-id'}};
 vm.createContext(context);
 const run=code=>vm.runInContext(code,context);
 const flat=(node=$('modalBody'))=>[node,...node.children.flatMap(flat)];
 return {a,b,context,$,run,flat,requests,notices,downloads,loaded,confirms};
}
function importHandler(f,id){const marker="$('"+id+"').onchange=";const i=html.indexOf(marker);const next={csvImport:"$('configImport').onchange=",configImport:'function smilesRecords()',libraryImport:"$('libraryExport').onclick="}[id];const end=html.indexOf(next,i);f.run(html.slice(i,end));return f.$(id).onchange}
function projectCode(f){f.run(fragment('async function showProjects(','async function showArchiveComparison('))}
const list=[{id:'a',name:'A',updated:0},{id:'b',name:'B',updated:0}];
async function showList(f){projectCode(f);const pending=f.context.showProjects();f.requests[0].resolve(list);await pending;return f.flat().filter(n=>n.tag==='button'&&n.textContent.includes(' · '))}

test('delayed CSV and config imports cannot mutate another project',async()=>{
 for(const [id,text] of [['csvImport','old rows'],['configImport','{"old":"value"}']]){
  const f=fixture(),d=deferred(),handler=importHandler(f,id),pending=handler({target:{files:[{size:1,text:()=>d.promise}],value:'file'}});
  f.context.p=f.b;d.resolve(text);await pending;
  assert.deepEqual(f.b.rows,[]);assert.deepEqual(f.b.config,{});assert.equal(f.notices.length,0);
 }
});
test('newest import wins for same project and stale failures do not toast',async()=>{
 const f=fixture(),handler=importHandler(f,'csvImport'),old=deferred(),fresh=deferred();
 const first=handler({target:{files:[{size:1,text:()=>old.promise}]}}),second=handler({target:{files:[{size:1,text:()=>fresh.promise}]}});
 fresh.resolve('fresh');await second;old.resolve('old');await first;
 assert.equal(f.a.rows[0].text,'fresh');assert.equal(f.notices.length,1);
});
test('saved-project list response cannot replace a newer modal',async()=>{
 const f=fixture();projectCode(f);const pending=f.context.showProjects();const latest=el('div','new modal');f.context.modal('Other',latest);
 f.requests[0].resolve(list);await pending;assert.equal(f.$('modalBody').firstElementChild,latest);
});
test('saved-project opens use latest request and expected identity',async()=>{
 const f=fixture(),buttons=await showList(f),first=buttons[0].onclick(),second=buttons[1].onclick();
 f.requests[2].resolve(f.b);await second;f.requests[1].resolve(f.a);await first;
 assert.equal(f.confirms.length,1);f.confirms[0]();assert.equal(f.context.p,f.b);
 const g=fixture(),other=await showList(g),pending=other[0].onclick();g.requests[1].resolve(g.b);await pending;
 assert.equal(g.confirms.length,0);assert.match(g.notices.at(-1),/identity/i);
});
test('pending project open cannot switch workspace after project changes',async()=>{
 const f=fixture(),buttons=await showList(f),pending=buttons[0].onclick();f.context.p=f.b;f.requests[1].resolve(f.a);await pending;
 assert.equal(f.confirms.length,0);assert.equal(f.context.p,f.b);
});
test('archive list and export reject mismatched response ownership',async()=>{
 const f=fixture();projectCode(f);const pending=f.context.showArchives('a');
 f.requests[0].resolve([{project_id:'b',archive_id:'x',project_name:'B',created_at_ms:0,source:'review',result_row_count:0}]);await pending;
 assert.equal(f.flat().some(n=>n.textContent==='Export archive JSON'),false);
 const g=fixture();projectCode(g);const p=g.context.showArchives('a');const m={project_id:'a',archive_id:'x',project_name:'A',created_at_ms:0,source:'review',result_row_count:0};g.requests[0].resolve([m]);await p;
 const exportPending=g.flat().find(n=>n.textContent==='Export archive JSON').onclick();g.requests[1].resolve({manifest:m,snapshot_json:'{"id":"b"}'});await exportPending;
 assert.equal(g.downloads.length,0);assert.match(g.notices.at(-1),/identity/i);
});
test('stale legacy file download and preview cannot expose old project data',async()=>{
 const f=fixture();f.run(fragment('async function downloadProjectFile(','async function addFiles('));f.run(fragment('function renderFiles()','function switchRight('));
 f.context.renderFiles();const nodes=f.flat(f.$('filesTable'));const dl=nodes.find(n=>n.textContent==='Download stored text'),preview=nodes.find(n=>n.textContent==='Preview');
 f.context.p=f.b;await dl.onclick();preview.onclick();assert.equal(f.downloads.length,0);assert.equal(f.$('modal').open,false);
});
test('project load resets transient filters and selections even when file IDs coincide',()=>{
 const f=fixture();f.run(fragment('function loadProject(','function showNewProject('));
 for(const id of ['resultSearch','configSearch','fileSearch','recSelect','poseSelect'])f.$(id).value='old';
 f.context.loadProject(f.b);for(const id of ['resultSearch','configSearch','fileSearch','recSelect','poseSelect'])assert.equal(f.$(id).value,'',id);
});

test('save completion must not clear unsaved DOM edits or report stale status',async()=>{
 const f=fixture();f.run(fragment('async function save()','function showNewProject('));
 f.context.sync=()=>{f.context.p.notes=f.$('notes').value};f.$('notes').value='before';
 const saving=f.context.save();f.$('notes').value='after';f.requests[0].resolve({id:'a',updated:42});await saving;
 assert.equal(f.$('saveState').textContent,'Unsaved changes');assert.equal(f.a.notes,'after');
 const g=fixture();g.run(fragment('async function save()','function showNewProject('));const pending=g.context.save();g.context.p=g.b;g.$('saveState').textContent='B state';g.requests[0].resolve({id:'a',updated:42});await pending;
 assert.equal(g.$('saveState').textContent,'B state');assert.equal(g.notices.length,0);
});
test('save response must match expected project identity',async()=>{
 const f=fixture();f.run(fragment('async function save()','function showNewProject('));const pending=f.context.save();f.requests[0].resolve({id:'b',updated:42});await pending;
 assert.notEqual(f.a.updated,42);assert.match(f.notices.at(-1),/identity/i);
});
test('named creation cannot replace a newer workspace or accept wrong identity',async()=>{
 for(const stale of [true,false]){
  const f=fixture();f.run(fragment('function showNewProject()','function modal(title,content)'));f.context.showNewProject();const form=f.$('modalBody').firstElementChild;form.children[2].value='new name';
  const pending=form.onsubmit({preventDefault(){}});if(stale)f.context.p=f.b;
  f.requests[0].resolve({id:stale?'new':'wrong',updated:42});await pending;
  assert.equal(f.loaded.length,0);if(!stale)assert.match(form.children[3].textContent,/identity/i);
 }
});
test('comparison export callback expires with its view and workspace',async()=>{
 const f=fixture();f.run(fragment('async function showArchiveComparison(','function fieldRender()'));
 f.context.modal('Archives',el('div'));const r={schema_version:2,project_id:'a',archive_id:'x',snapshot_identical:true,files_changed:false,file_order_changed:false,result_records_changed:false,review_content_changed:false,execution_verified:false,association_verified:false,scientifically_validated:false,archived_result_row_count:0,current_result_row_count:0,archived_snapshot_sha256:'a'.repeat(64),current_snapshot_sha256:'a'.repeat(64),archived_results_sha256:'b'.repeat(64),current_results_sha256:'b'.repeat(64),hash_basis:'text',scope:'review',changed_review_fields:[],file_changes:[]};
 const pending=f.context.showArchiveComparison(f.a,'/a','x');f.requests[0].resolve(r);await pending;
 const action=f.flat().find(n=>n.textContent==='Export comparison JSON');assert.ok(action);f.context.p=f.b;action.onclick();assert.equal(f.downloads.length,0);
});
test('viewer stops loading old selections after an awaited load becomes stale',async()=>{
 const f=fixture(),first=deferred(),loaded=[],clears=[];f.a.files.push({id:'lig',name:'other.txt',data:'second'});
 f.$('recSelect').value='shared';f.$('poseSelect').value='lig|0';
 const viewer={plugin:{clear:async()=>{clears.push(1)}},loadStructureFromData:async(data)=>{loaded.push(data);if(loaded.length===1)await first.promise}};
 Object.assign(f.context,{viewer,viewerBusy:false,viewerGeneration:0,viewerClear:Promise.resolve(),getMol:async()=>({}),structureParts:x=>[x.data]});
 f.run(fragment('async function loadViewer()','function csvParse('));const pending=f.context.loadViewer();
 for(let i=0;i<20&&!loaded.length;i++)await Promise.resolve();assert.deepEqual(loaded,['alpha']);
 f.context.p=f.b;f.context.viewerGeneration++;first.resolve();await pending;
 assert.deepEqual(loaded,['alpha']);assert.ok(clears.length>=2);assert.equal(f.$('loadView').disabled,false);
});

test('stale archive preview cannot enable capture for another owner',async()=>{
 const f=fixture();projectCode(f);const pending=f.context.showArchives();f.requests[0].resolve([]);for(let i=0;i<20&&!f.requests[1];i++)await Promise.resolve();
 f.requests[1].resolve({project_id:'b',project_name:'B',files:[],result_row_count:0,snapshot_sha256:'a'.repeat(64),source:'review'});await pending;
 assert.equal(f.flat().some(n=>n.textContent==='Archive saved snapshot'),false);
});
test('library import rejects older requests and stale errors',async()=>{
 const f=fixture(),handler=importHandler(f,'libraryImport'),old=deferred(),fresh=deferred();
 const first=handler({target:{files:[{size:1,text:()=>old.promise}]}}),second=handler({target:{files:[{size:1,text:()=>fresh.promise}]}});
 fresh.resolve('fresh');await second;old.resolve('old');await first;
 assert.equal(f.a.library[0].text,'fresh');
 const late=deferred(),pending=handler({target:{files:[{size:1,text:()=>late.promise}]}});f.context.p=f.b;late.reject(Error('old project failure'));await pending;
 assert.equal(f.notices.length,1);
});

test('pending same-project writes prevent overlapping save and delete',async()=>{
 const f=fixture();f.run(fragment('async function save()','function showNewProject('));projectCode(f);
 const saving=f.context.save();await f.context.save();assert.equal(f.requests.length,1);
 const listing=f.context.showProjects();f.requests[1].resolve(list);await listing;
 f.flat().find(n=>n.textContent==='Delete').onclick();assert.equal(f.confirms.length,1);
 await f.confirms[0]();assert.equal(f.requests.length,2);assert.match(f.notices.at(-1),/pending/i);
 f.requests[0].resolve({id:'a',updated:42});await saving;
});
test('archive export result is ignored after workspace switch',async()=>{
 const f=fixture();projectCode(f);const pending=f.context.showArchives('a');
 const m={project_id:'a',archive_id:'x',project_name:'A',created_at_ms:0,source:'review',result_row_count:0};f.requests[0].resolve([m]);await pending;
 const exp=f.flat().find(n=>n.textContent==='Export archive JSON').onclick();f.context.p=f.b;
 f.requests[1].resolve({manifest:m,snapshot_json:'{"id":"a"}'});await exp;assert.equal(f.downloads.length,0);assert.equal(f.notices.length,0);
});
function startupRestoreSource(start){
 assert.ok(start>=0,'startup restoration start not found');
 const boundary='\n})();\n/* GS25A general settings start */';
 const end=html.indexOf(boundary,start);
 assert.ok(end>start,'startup restoration end not found');
 return html.slice(start,end+'\n})();'.length);
}
function runStartupRestore(f,code){
 const result=f.run(code);
 assert.equal(typeof result?.then,'function','startup restoration must return a Promise');
 return result;
}
test('startup restore rejects wrong identity and cannot replace a newer modal',async()=>{
 const start=html.lastIndexOf('(async()=>{const owner=p');const code=startupRestoreSource(start);
 for(const wrong of [true,false]){
  const f=fixture();f.context.localStorage.getItem=()=>startupHint('a');const restoring=runStartupRestore(f,code);
  if(!wrong){f.context.navigationGeneration++;f.context.modal('New modal',el('div'));}
  f.requests[0].resolve(wrong?f.b:f.a);await restoring;assert.equal(f.loaded.length,0);
  if(wrong)assert.match(f.notices.at(-1),/identity/i);
 }
});

function beginStartupRestore(f){
 const start=html.lastIndexOf('(async()=>{const owner=p');
 assert.ok(start>=0);
 f.context.localStorage.getItem=()=>startupHint('b');
 return runStartupRestore(f,startupRestoreSource(start));
}
for(const [id,text,field,expected] of [
 ['csvImport','synthetic row','rows',[{text:'synthetic row'}]],
 ['configImport','{"synthetic":"value"}','config',{synthetic:'value'}],
 ['libraryImport','synthetic record','library',[{text:'synthetic record'}]]
])test('startup restore cannot discard pending '+id,async()=>{
 const f=fixture(),restoring=beginStartupRestore(f),d=deferred(),handler=importHandler(f,id);
 const importing=handler({target:{files:[{size:1,text:()=>d.promise}],value:'selected'}});
 f.requests[0].resolve(f.b);await restoring;d.resolve(text);await importing;
 assert.equal(f.context.p,f.a);assert.equal(f.loaded.length,0);
 assert.deepEqual(JSON.parse(JSON.stringify(f.a[field])),expected);
});
for(const role of ['artifact','reference'])test('startup restore cannot discard pending '+role+' file import',async()=>{
 const f=fixture(),restoring=beginStartupRestore(f),d=deferred();
 const record={id:'imported',name:'synthetic.txt',data:'sample',role,size:6},original={file_id:'imported'};
 Object.assign(f.context,{readOriginalFile:()=>d.promise,invalidateResults(){},pruneOriginalFiles(){},renderFilesLists(){},renderFiles(){}});
 f.run(fragment('async function addFiles(','function sdfParts('));
 const importing=f.context.addFiles({files:[{name:'synthetic.txt',size:6}],value:'selected'},role);
 f.requests[0].resolve(f.b);await restoring;d.resolve({record,original});await importing;
 assert.equal(f.context.p,f.a);assert.equal(f.loaded.length,0);
 assert.ok(f.a.files.includes(record));assert.ok(f.a.original_files.includes(original));
});
test('startup restore still succeeds if no file is selected',async()=>{
 const f=fixture(),restoring=beginStartupRestore(f);
 await importHandler(f,'csvImport')({target:{files:[],value:''}});
 f.run(fragment('async function addFiles(','function sdfParts('));
 await f.context.addFiles({files:[],value:''},'artifact');
 f.requests[0].resolve(f.b);await restoring;
 assert.equal(f.context.p,f.b);assert.equal(f.loaded.length,1);
});

test('save displays pending and persistent failure, then a successful retry',async()=>{
 const f=fixture();f.run(fragment('async function save()','function showNewProject('));
 f.$('saveState').textContent='Saved to workspace';
 const first=f.context.save();assert.equal(f.$('saveState').textContent,'Saving to workspace…');
 f.requests[0].reject(Error('Project storage unavailable'));await first;
 assert.equal(f.$('saveState').textContent,'Unsaved changes · Save failed');
 assert.equal(f.$('saveBtn').disabled,false);assert.match(f.notices.at(-1),/storage unavailable/i);
 const retry=f.context.save();f.requests[1].resolve({id:'a',updated:42});await retry;
 assert.equal(f.$('saveState').textContent,'Saved to workspace');
});
test('startup restore cannot replace a workspace while its save is pending',async()=>{
 const f=fixture(),restoring=beginStartupRestore(f);
 f.run(fragment('async function save()','function showNewProject('));
 const saving=f.context.save();f.requests[0].resolve(f.b);await restoring;
 f.requests[1].resolve({id:'a',updated:42});await saving;
 assert.equal(f.loaded.length,0);assert.equal(f.context.p,f.a);
});
test('failed save from an inactive workspace does not change the current status',async()=>{
 const f=fixture();f.run(fragment('async function save()','function showNewProject('));
 const saving=f.context.save();f.context.p=f.b;f.$('saveState').textContent='B state';
 f.requests[0].reject(Error('Project storage unavailable'));await saving;
 assert.equal(f.$('saveState').textContent,'B state');assert.equal(f.notices.length,0);
});

// GS23A-QA-03: an absent startup hint is not a failed user-initiated restore.
function startupWithStoredHint(f){
 const storage=new Map([['gnina-server-last',startupHint('b')]]);
 f.context.localStorage={getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
 const start=html.lastIndexOf('(async()=>{const owner=p');
 const code=startupRestoreSource(start);
 return {storage,start:()=>runStartupRestore(f,code)};
}
test('missing startup project clears only its obsolete hint and leaves current project intact',async()=>{
 const f=fixture(),s=startupWithStoredHint(f),restoring=s.start();
 f.requests[0].reject(Object.assign(Error('Project not found'),{status:404}));await restoring;
 assert.equal(f.context.p,f.a);assert.equal(f.loaded.length,0);
 assert.equal(s.storage.has('gnina-server-last'),false);
 assert.equal(f.notices.length,0);
 await s.start();assert.equal(f.requests.length,1);
});
test('late missing-project reply cannot clear a newer reference or disturb unsaved edits',async()=>{
 const f=fixture(),s=startupWithStoredHint(f),restoring=s.start();
 f.context.navigationGeneration++;f.a.notes='unsaved';f.$('saveState').textContent='Unsaved changes';s.storage.set('gnina-server-last',startupHint('a'));
 f.requests[0].reject(Object.assign(Error('Project not found'),{status:404}));await restoring;
 assert.equal(s.storage.get('gnina-server-last'),startupHint('a'));assert.equal(f.a.notes,'unsaved');assert.equal(f.loaded.length,0);assert.equal(f.notices.length,0);
});
test('temporary storage failure retains startup reference and gives controlled feedback',async()=>{
 const f=fixture(),s=startupWithStoredHint(f),restoring=s.start();
 f.requests[0].reject(Object.assign(Error('/private/workspace'),{status:503}));await restoring;
 assert.equal(s.storage.get('gnina-server-last'),startupHint('b'));assert.equal(f.loaded.length,0);assert.match(f.notices.at(-1),/unavailable/i);assert.doesNotMatch(f.notices.at(-1),/private/);
});
test('project API errors retain actual HTTP status rather than guessing from detail text',async()=>{
 const f=fixture();f.context.fetch=async()=>({ok:false,status:404,json:async()=>({detail:'Absent'})});
 f.run(fragment('async function projectAPI(','async function save()'));
 await assert.rejects(f.context.projectAPI('/missing'),e=>e.status===404&&e.message==='Absent');
});
test('a startup hint from another workspace cannot fetch even a matching project ID',async()=>{
 const f=fixture(),s=startupWithStoredHint(f);
 s.storage.set('gnina-server-last',JSON.stringify({id:'b',workspace:'/workspace/old'}));
 f.context.refreshWorkspace=Object.assign(async()=>({location:'/workspace/current'}),{location:'/workspace/current'});
 const pending=s.start();if(f.requests.length)f.requests[0].resolve(f.b);await pending;
 assert.equal(f.requests.length,0);assert.equal(f.loaded.length,0);assert.equal(s.storage.has('gnina-server-last'),false);
});
test('a legacy unscoped startup hint never opens a project automatically',async()=>{
 const f=fixture(),s=startupWithStoredHint(f);s.storage.set('gnina-server-last','b');
 f.context.refreshWorkspace=Object.assign(async()=>({location:'/workspace/current'}),{location:'/workspace/current'});
 const pending=s.start();if(f.requests.length)f.requests[0].resolve(f.b);await pending;
 assert.equal(f.requests.length,0);assert.equal(f.loaded.length,0);assert.equal(s.storage.has('gnina-server-last'),false);
});
test('remembered startup references are scoped to a confirmed workspace',()=>{
 const f=fixture(),s=startupWithStoredHint(f);
 f.context.refreshWorkspace=Object.assign(async()=>({location:'/workspace/current'}),{location:'/workspace/current'});
 f.run(fragment('async function projectAPI(','async function save()'));
 f.context.rememberStartupProject('b');assert.deepEqual(JSON.parse(s.storage.get('gnina-server-last')),{id:'b',workspace:'/workspace/current'});
 f.context.refreshWorkspace.location=null;f.context.rememberStartupProject('b');assert.equal(s.storage.has('gnina-server-last'),false);
});

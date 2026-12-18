const assert = require('node:assert/strict');
const {test} = require('node:test');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const start = html.indexOf('async function showArchiveComparison(');
const code = html.slice(start,html.indexOf('function fieldRender()',start));
const report = {schema_version:2,archive_id:'archive-1',project_id:'project-1',review_content_changed:true,
 result_records_changed:false,archived_result_row_count:0,current_result_row_count:0,
 changed_review_fields:['notes'],file_order_changed:true,file_changes:[{id:'file-1',status:'changed',
 archived:{id:'file-1',name:'old',role:'artifact',recorded_size:1,stored_utf8_bytes:1,sha256:'a'.repeat(64),metadata_sha256:'b'.repeat(64)},
 current:{id:'file-1',name:'<literal>',role:'artifact',recorded_size:2,stored_utf8_bytes:1,sha256:'a'.repeat(64),metadata_sha256:'c'.repeat(64)},changed_metadata_fields:['size']}],
 execution_verified:false,association_verified:false,scientifically_validated:false,
 snapshot_identical:false,files_changed:true,archived_snapshot_sha256:'a'.repeat(64),current_snapshot_sha256:'b'.repeat(64),
 archived_results_sha256:'c'.repeat(64),current_results_sha256:'c'.repeat(64),hash_basis:'Stored text',scope:'Saved records'};
function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}}
function fixture(){
 const el=(tag,text='')=>({tag,textContent:text,children:[],append(...nodes){this.children.push(...nodes)},replaceChildren(...nodes){this.children=nodes},get firstElementChild(){return this.children[0]}});
 const owner={id:'project-1'}, body=el('div'), modal=el('dialog');body.append(el('div','archives'));modal.open=true;modal.close=()=>{modal.open=false};
 const nodes={modal,modalBody:body,modalTitle:el('h2')}, requests=[], notices=[], downloads=[];
 const context={p:owner,$:id=>nodes[id],el,button:(text,fn)=>Object.assign(el('button',text),{onclick:fn}),
 projectAPI:url=>{const d=deferred();requests.push({...d,url});return d.promise},toast:x=>notices.push(x),
 download:(...args)=>downloads.push(args),showArchives(){},encodeURIComponent};
 vm.createContext(context);vm.runInContext(code,context);
 const run=(id='archive-1')=>context.showArchiveComparison(owner,'/project-1',id);
 const flat=(node=body)=>[node,...node.children.flatMap(x=>flat(x))];
 return {context,body,modal,nodes,requests,notices,downloads,run,flat};
}
test('comparison renders recorded changes and order, uses literal text, exports exact response',async()=>{
 const f=fixture(), pending=f.run();assert.equal(f.requests[0].url,'/project-1/archives/archive-1/comparison');f.requests[0].resolve(report);await pending;
 const nodes=f.flat();assert.equal(f.nodes.modalTitle.textContent,'Saved review comparison');
 assert.ok(nodes.some(n=>n.textContent==='Saved review content changed'));
 assert.ok(nodes.some(n=>n.textContent.includes('<literal>')));
 assert.ok(nodes.some(n=>/File order: Changed/.test(n.textContent)));
 assert.ok(nodes.some(n=>/size/.test(n.textContent)));
 nodes.find(n=>n.textContent==='Export comparison JSON').onclick();
 assert.equal(f.downloads[0][0],'review-comparison-archive-1.json');assert.deepEqual(JSON.parse(f.downloads[0][1]),report);assert.equal(f.downloads[0][2],'application/json');
});
test('request failure retains archives and reports error',async()=>{const f=fixture(), prior=f.body.firstElementChild,p=f.run();f.requests[0].reject(Error('unavailable'));await p;assert.equal(f.body.firstElementChild,prior);assert.match(f.notices[0],/Comparison unavailable: unavailable/)});
test('project switch and modal replacement ignore stale successes and errors',async()=>{
 const f=fixture(), prior=f.body.firstElementChild,p=f.run();f.context.p={id:'other'};f.requests[0].resolve(report);await p;assert.equal(f.body.firstElementChild,prior);
 const g=fixture(), q=g.run();g.modal.open=false;g.requests[0].reject(Error('stale'));await q;assert.deepEqual(g.notices,[]);
 const h=fixture(), r=h.run();h.body.replaceChildren({children:[],textContent:'new dialog'});h.requests[0].resolve(report);await r;assert.equal(h.body.firstElementChild.textContent,'new dialog');
});
test('newest comparison wins even if older response arrives first',async()=>{
 const f=fixture(), prior=f.body.firstElementChild,a=f.run('archive-1'),b=f.run('archive-2');f.requests[0].resolve(report);await a;assert.equal(f.body.firstElementChild,prior);
 f.requests[1].resolve({...report,archive_id:'archive-2',review_content_changed:false,file_order_changed:false});await b;
 assert.ok(f.flat().some(n=>n.textContent==='Saved review content unchanged'));
 f.flat().find(n=>n.textContent==='Export comparison JSON').onclick();assert.equal(f.downloads[0][0],'review-comparison-archive-2.json');
});

test('historical v1 and unknown versions are rejected explicitly without replacing archive view',async()=>{
 for(const version of [1,3,'2',null]){
  const f=fixture(),prior=f.body.firstElementChild,p=f.run();
  f.requests[0].resolve({...report,schema_version:version});await p;
  assert.equal(f.body.firstElementChild,prior);
  assert.match(f.notices[0],/Unsupported comparison schema version/);
  assert.equal(f.downloads.length,0);
 }
});
test('malformed v2 responses are rejected with controlled message and no export',async()=>{
 const cases=[null,{}, {...report,file_changes:null},{...report,review_content_changed:'false'},
  {...report,file_changes:[{...report.file_changes[0],changed_metadata_fields:undefined}]},
  {...report,file_changes:[{...report.file_changes[0],current:null,archived:null}]},
  {...report,project_id:'other'}, {...report,archive_id:'other'}, {...report,execution_verified:true}];
 for(const value of cases){const f=fixture(),prior=f.body.firstElementChild,p=f.run();f.requests[0].resolve(value);await p;
  assert.equal(f.body.firstElementChild,prior);assert.match(f.notices[0],/Malformed comparison response/);assert.equal(f.downloads.length,0);}
});
test('historical v1 shape without new metadata or order fields is rejected explicitly',async()=>{
 const f=fixture(),prior=f.body.firstElementChild,p=f.run();
 const {file_order_changed,...old}=report;
 const files=old.file_changes.map(({changed_metadata_fields,...item})=>item);
 f.requests[0].resolve({...old,schema_version:1,file_changes:files});await p;
 assert.equal(f.body.firstElementChild,prior);assert.match(f.notices[0],/Unsupported comparison schema version/);
 assert.equal(f.downloads.length,0);
});
test('non-JSON comparison response is reported as malformed without parser details',async()=>{
 const f=fixture(),prior=f.body.firstElementChild,p=f.run();f.requests[0].reject(new SyntaxError('Unexpected token secret'));
 await p;assert.equal(f.body.firstElementChild,prior);assert.match(f.notices[0],/Malformed comparison response/);assert.ok(!f.notices[0].includes('secret'));
});

test('v2 optional original-byte extension renders changes and rejects incomplete or inconsistent fields',async()=>{
 const archived={...report.file_changes[0].archived,original_bytes:{size:1,sha256:'d'.repeat(64)}};
 const current={...report.file_changes[0].current,original_bytes:{size:2,sha256:'e'.repeat(64)}};
 const valid={...report.file_changes[0],archived,current,original_bytes_changed:true};
 const f=fixture(),p=f.run();f.requests[0].resolve({...report,file_changes:[valid]});await p;
 assert.ok(f.flat().some(n=>n.textContent==='Original bytes: Changed'));
 for(const item of [
   {...valid,original_bytes_changed:undefined}, {...valid,original_bytes_changed:false},
   {...valid,current:{...current,original_bytes:{size:3,sha256:'e'.repeat(64)}}},
   {...valid,current:{...current,original_bytes:{size:2,sha256:'not-a-hash'}}},
   {...report.file_changes[0],original_bytes_changed:true}
 ]){
  const g=fixture(),prior=g.body.firstElementChild,q=g.run();g.requests[0].resolve({...report,file_changes:[item]});await q;
  assert.equal(g.body.firstElementChild,prior);assert.match(g.notices[0],/Malformed comparison response/);
 }
});

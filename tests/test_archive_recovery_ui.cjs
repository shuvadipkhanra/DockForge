const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const code=html.slice(html.indexOf('async function showProjects('),html.indexOf('function fieldRender()'));
const record={archive_id:'archive-1',project_name:'Historical',source:'user_supplied_review',created_at_ms:0,result_row_count:0};
const archiveFor=id=>({...record,project_id:id});
const exported=id=>({manifest:{...archiveFor(id),schema_version:1},snapshot_json:JSON.stringify({id,synthetic:true})});
function fixture(){
 const body={children:[],get firstElementChild(){return this.children[0]},replaceChildren(...x){this.children=x}};
 const dialog={open:false,close(){this.open=false}};
 const el=(tag,text='')=>({tag,textContent:text,children:[],isConnected:true,append(...x){this.children.push(...x)},get firstElementChild(){return this.children[0]}});
 const requests=[],downloads=[],notices=[];
 const context={p:{id:'active'},db:null,pendingProjectWrites:new Set(),$:id=>id==='modal'?dialog:body,el,
  button:(text,fn)=>Object.assign(el('button',text),{onclick:fn}),
  modal:(title,box)=>{dialog.open=true;body.replaceChildren(box)},
  projectAPI:async(url)=>{requests.push(url);if(url===''||url===undefined)return [{id:'damaged',name:'Damaged',updated:0}];
   if(url.endsWith('/archive-preview'))throw Error('Stored project invalid');
   if(url.endsWith('/archives'))return [archiveFor(url.split('/')[1])];
   if(url.endsWith('/archives/archive-1'))return exported(url.split('/')[1]);
   throw Error('Current project must not be opened');},
  toast:x=>notices.push(x),download:(...x)=>downloads.push(x),encodeURIComponent};
 vm.createContext(context);vm.runInContext(code,context);
 const flat=(node=body)=>[node,...node.children.flatMap(x=>flat(x))];
 return {context,requests,downloads,notices,flat};
}
test('saved projects offers read-only archive recovery without opening damaged project',async()=>{
 const f=fixture();await f.context.showProjects();const button=f.flat().find(n=>n.textContent==='View archives');assert.ok(button);
 await button.onclick();assert.ok(f.requests.includes('/damaged/archives'));assert.ok(!f.requests.includes('/damaged'));
 assert.equal(f.context.p.id,'active');assert.ok(!f.flat().some(n=>n.textContent==='Archive saved snapshot'));
 assert.ok(!f.flat().some(n=>n.textContent==='Compare with saved project'));
 await f.flat().find(n=>n.textContent==='Export archive JSON').onclick();
 assert.equal(f.downloads[0][0],'review-archive-archive-1.json');assert.deepEqual(JSON.parse(f.downloads[0][1]),exported('damaged'));
});
test('workspace archive list and export survive failed preview',async()=>{
 const f=fixture();await f.context.showArchives();assert.ok(f.requests.includes('/active/archives'));
 assert.ok(f.flat().some(n=>/Current saved project unavailable/.test(n.textContent)));
 assert.ok(!f.flat().some(n=>n.textContent==='Archive saved snapshot'));
 const compare=f.flat().find(n=>n.textContent==='Compare with saved project');assert.ok(!compare||compare.disabled);
 await f.flat().find(n=>n.textContent==='Export archive JSON').onclick();assert.deepEqual(JSON.parse(f.downloads[0][1]),exported('active'));
});
test('workspace toolbar binds archive opening without forwarding click event as recovery ID',()=>{
 assert.match(html,/const archiveBtn=button\('Archives',\(\)=>showArchives\(\)\)/);
});

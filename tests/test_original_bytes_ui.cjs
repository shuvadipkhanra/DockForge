const assert = require('node:assert/strict');
const {test} = require('node:test');
const fs = require('node:fs');
const vm = require('node:vm');
const {webcrypto, createHash} = require('node:crypto');
const path = require('node:path');
const html = fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const start = html.indexOf('function fileSize(');
const code = html.slice(start, html.indexOf('function sdfParts(',start));
const raw = Uint8Array.from([0xef,0xbb,0xbf,65,13,10,255,0]);
function fixture(){
 const p={id:'project',files:[],rows:[],demo:false}, downloads=[], notices=[];
 const context={p,navigationGeneration:0,importTickets:{},crypto:webcrypto,TextDecoder,Uint8Array,ArrayBuffer,btoa,atob,
  toast:x=>notices.push(x),download:(...args)=>downloads.push(args),filename:x=>x,
  dirty(){},renderFilesLists(){},renderSelections(){},renderFiles(){},clearViewer(){},renderResults(){}};
 vm.createContext(context);vm.runInContext(code,context);
 // Stub DOM-dependent rendering after evaluating the actual file functions.
 context.renderFilesLists=()=>{};
 return {p,context,notices,downloads};
}
function input(bytes=raw){return {value:'selected',files:[{name:'sample.bin',size:bytes.length,arrayBuffer:async()=>bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength),text:async()=>{throw Error('lossy text read not permitted')}}]}}
test('generic file import preserves raw bytes, digest and text preview',async()=>{
 const f=fixture();await f.context.addFiles(input(),'artifact');
 assert.equal(f.p.files.length,1);
 assert.equal(f.p.files[0].data,'A\r\n\ufffd\0');
 const entry=f.p.original_files[0];assert.equal(entry.file_id,f.p.files[0].id);
 assert.equal(entry.encoding,'base64');assert.equal(entry.sha256,createHash('sha256').update(raw).digest('hex'));
 assert.deepEqual(Buffer.from(entry.data_base64,'base64'),Buffer.from(raw));
});
test('original download verifies digest and uses binary bytes; legacy download stays text',async()=>{
 const f=fixture();await f.context.addFiles(input(),'artifact');
 await f.context.downloadProjectFile(f.p.files[0]);
 assert.deepEqual(Buffer.from(f.downloads[0][1]),Buffer.from(raw));
 assert.equal(f.downloads[0][2],'application/octet-stream');
 f.p.original_files[0].sha256='0'.repeat(64);
 await f.context.downloadProjectFile(f.p.files[0]);assert.equal(f.downloads.length,1);assert.match(f.notices.at(-1),/Original.*unavailable/i);
 const legacy={id:'legacy',name:'legacy.txt',data:'legacy text'};f.p.files.push(legacy);
 await f.context.downloadProjectFile(legacy);
 assert.equal(f.downloads[1][1],'legacy text');
});
test('removed and replaced files prune original bytes; unrelated files survive',async()=>{
 const f=fixture();await f.context.addFiles(input(),'artifact');await f.context.addFiles(input(),'reference');
 const first=f.p.files[0].id, replaced=f.p.files[1].id;
 await f.context.addFiles(input(),'reference');
 assert.equal(f.p.files.length,2);assert.equal(f.p.original_files.length,2);
 assert.ok(f.p.original_files.some(x=>x.file_id===first));assert.ok(!f.p.original_files.some(x=>x.file_id===replaced));
 f.p.files=[];f.context.pruneOriginalFiles(f.p);assert.equal(Object.hasOwn(f.p,'original_files'),false);
});
test('failed and stale import cannot alter workspace or create text-only substitute',async()=>{
 const f=fixture();const bad=input();bad.files[0].arrayBuffer=async()=>{throw Error('read error')};
 await f.context.addFiles(bad,'artifact');assert.equal(f.p.files.length,0);assert.equal(f.p.original_files,undefined);
 let resolve;const delayed=input();delayed.files[0].arrayBuffer=()=>new Promise(r=>resolve=r);
 const pending=f.context.addFiles(delayed,'artifact');const other={files:[],rows:[]};f.context.p=other;resolve(raw.buffer);await pending;
 assert.equal(f.p.files.length,0);assert.equal(other.files.length,0);
});

test('Files view exposes distinct original and legacy download actions',async()=>{
 const f=fixture();await f.context.addFiles(input(),'artifact');
 f.p.files.push({id:'old',name:'legacy.txt',role:'artifact',size:4,data:'text'});
 const el=(tag,text='')=>({tag,textContent:text,children:[],append(...nodes){this.children.push(...nodes)},replaceChildren(...nodes){this.children=nodes}});
 const table=el('table');Object.assign(f.context,{$:id=>id==='filesTable'?table:{value:''},el,formatFor:()=> 'text',button:(text,onclick)=>Object.assign(el('button',text),{onclick})});
 const i=html.indexOf('function renderFiles()');vm.runInContext(html.slice(i,html.indexOf('function switchRight(',i)),f.context);f.context.renderFiles();
 const flat=node=>[node,...node.children.flatMap(flat)];const nodes=flat(table);
 assert.ok(nodes.some(n=>n.textContent==='Legacy text only — original bytes unavailable'));
 assert.ok(nodes.some(n=>n.textContent.startsWith('Original SHA-256: ')));
 await nodes.find(n=>n.textContent==='Download original').onclick();
 await nodes.find(n=>n.textContent==='Download stored text').onclick();
 assert.deepEqual(Buffer.from(f.downloads[0][1]),Buffer.from(raw));assert.equal(f.downloads[1][1],'text');
});

test('newest replacement-file import wins when reads complete out of order',async()=>{
 const f=fixture();let release;
 const older=input(),newer=input(Uint8Array.from([66]));older.files[0].arrayBuffer=()=>new Promise(r=>release=r);
 const pending=f.context.addFiles(older,'reference');await f.context.addFiles(newer,'reference');
 release(raw.buffer);await pending;
 assert.equal(f.p.files.length,1);assert.equal(f.p.files[0].data,'B');assert.equal(f.p.original_files.length,1);
 assert.equal(f.p.original_files[0].sha256,createHash('sha256').update('B').digest('hex'));
});

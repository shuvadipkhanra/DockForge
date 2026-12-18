const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {webcrypto}=require('node:crypto');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const importCode=html.slice(html.indexOf('function fileSize('),html.indexOf('function sdfParts('));
const selectionCode=html.slice(html.indexOf('let activeEngineJobId=null'),html.indexOf('async function applyEngineOutput('));
function fixture(){
 const p={files:[],rows:[],config:{},ligMode:'files'},notices=[];
 const context={p,navigationGeneration:0,importTickets:{},crypto:webcrypto,TextDecoder,TextEncoder,Uint8Array,btoa,atob,
 toast:x=>notices.push(x),dirty(){},renderFilesLists(){},renderSelections(){},renderFiles(){},clearViewer(){},renderResults(){},sync(){},smilesRecords:()=>['placeholder record']};
 vm.createContext(context);vm.runInContext(importCode,context);vm.runInContext(selectionCode,context);context.renderFilesLists=()=>{};
 return {p,context,notices};
}
function file(name,text='inert record'){
 const bytes=Buffer.from(text);return {name,size:bytes.length,arrayBuffer:async()=>bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength)};
}
async function upload(f,role,...files){await f.context.addFiles({files,value:'selected'},role)}
const snapshot=f=>JSON.stringify(f.p);

test('single-slot batch is rejected without replacing saved original',async()=>{
 const f=fixture();await upload(f,'reference',file('first.txt'));const before=snapshot(f);
 await upload(f,'reference',file('second.txt'),file('third.txt'));
 assert.equal(snapshot(f),before);assert.match(f.notices.at(-1),/one file|single file/i);
});
test('partial read failure rejects the whole selection and retains previous records',async()=>{
 const f=fixture();await upload(f,'artifact',file('kept.txt'));const before=snapshot(f);
 const bad=file('bad.txt');bad.arrayBuffer=async()=>{throw Error('/private/path')};
 await upload(f,'artifact',file('good.txt'),bad);assert.equal(snapshot(f),before);
 assert.match(f.notices.at(-1),/bad\.txt/);assert.match(f.notices.at(-1),/no files added/i);assert.doesNotMatch(f.notices.at(-1),/private/);
});
test('oversize batch is rejected without committing a valid sibling',async()=>{
 const f=fixture(),big=file('big.txt');big.size=16*1024*1024;await upload(f,'artifact',file('small.txt'),big);
 assert.equal(f.p.files.length,0);assert.match(f.notices.at(-1),/big\.txt.*15 MiB/);
});
test('multiple input files are refused rather than silently selected or merged',async()=>{
 for(const names of [['a.sdf','b.mol2'],['a.sdf','b.sdf']]){
  const f=fixture();await upload(f,'ligands',...names.map(n=>file(n)));const before=snapshot(f);
  assert.throws(()=>f.context.pickMergedLigandInput(['.sdf','.mol2']),/multiple|one file/i);assert.equal(snapshot(f),before);
 }
});
test('mixed eligible and ineligible selections cannot silently omit a record',async()=>{
 const f=fixture();await upload(f,'ligands',file('a.sdf'),file('excluded.txt'));const before=snapshot(f);
 assert.throws(()=>f.context.pickMergedLigandInput(['.sdf']),/excluded\.txt/);assert.equal(snapshot(f),before);
});
test('single-slot selection rejects multiple existing records, including legacy records',async()=>{
 const f=fixture();await upload(f,'receptor',file('a.pdb'));f.p.files.push({id:'legacy',role:'receptor',name:'b.pdb',data:'text'});
 assert.throws(()=>f.context.pickEngineInput('receptor',['.pdb']),/multiple|one file/i);
});
test('legacy preview is not substituted for missing original bytes',()=>{
 const f=fixture();f.p.files.push({id:'legacy',role:'ligands',name:'legacy.sdf',data:'stored text'});
 assert.throws(()=>f.context.pickMergedLigandInput(['.sdf']),/original bytes/i);
});
test('unsafe filename is not silently rewritten for submission',()=>{
 const f=fixture();assert.throws(()=>f.context.sanitizeEngineFilename('file with spaces.txt','fallback.txt'),/name/i);
});
test('single intact file is returned unchanged and stays in the project',async()=>{
 const f=fixture();await upload(f,'ligands',file('sample.sdf'));const before=snapshot(f);
 const result=f.context.pickMergedLigandInput(['.sdf']);assert.equal(result.name,'sample.sdf');assert.equal(result.data_base64,f.p.original_files[0].data_base64);assert.equal(snapshot(f),before);
});
test('input changes do not delete unrelated uploaded artifacts by filename',async()=>{
 const f=fixture();await upload(f,'artifact',file('gnina.log'),file('manifest.json'),file('reference_poses.sdf'));
 const before=f.p.files.map(x=>x.id);f.p.rows=[{record:'inert'}];await upload(f,'receptor',file('new.txt'));
 assert.ok(before.every(id=>f.p.files.some(x=>x.id===id)&&f.p.original_files.some(x=>x.file_id===id)));
 assert.equal(f.p.rows.length,0);
});
test('alternate input mode does not silently omit already uploaded structure records',async()=>{
 const f=fixture();await upload(f,'receptor',file('a.pdb'));await upload(f,'ligands',file('a.sdf'));f.p.ligMode='smiles';
 assert.throws(()=>f.context.buildEnginePayload(),/uploaded.*file/i);
});
test('malformed API response is an explicit processing error',async()=>{
 const f=fixture();f.context.fetch=async()=>({ok:true,json:async()=>{throw Error('malformed')}});
 await assert.rejects(f.context.engineAPI(),/invalid.*response/i);
});
test('log read error stops polling and is not presented as empty output',async()=>{
 const f=fixture(),requests=[];const code=html.slice(html.indexOf('async function pollEngineJob('),html.indexOf('async function runDocking('));
 Object.assign(f.context,{$:()=>({open:false}),setInterval(){throw Error('unexpected retry')},clearInterval(){},applyEngineOutput(){throw Error('unexpected output import')}});
 vm.runInContext(code,f.context);f.context.engineAPI=async(path)=>{requests.push(path);if(path.includes('/logs/'))throw Error('Log unavailable');return {id:'inert',status:'running'}};
 await f.context.pollEngineJob('inert');assert.ok(requests.some(x=>x.includes('/logs/')));assert.match(f.notices.at(-1),/Log unavailable/i);
});
function previewFixture(){
 const f=fixture();const code=html.slice(html.indexOf('async function applyEngineOutput('),html.indexOf('function renderEngineJobModal('));
 Object.assign(f.context,{visibleCols:null,sort:{},switchRight(){},engineAPI:async()=>({job_id:'inert',output_name:'preview.txt',sdf_text:'opaque text\ufffd',rows:[]})});
 vm.runInContext(code,f.context);return f;
}
test('unverified decoded preview cannot become an original or stored text record',async()=>{
 const f=previewFixture(),before=snapshot(f);
 await assert.rejects(f.context.applyEngineOutput('inert'),/association.*unverified.*no records changed/i);
 assert.equal(snapshot(f),before);assert.equal(f.p.original_files,undefined);
});
test('conflicting repeat preview cannot overwrite a preserved file or checksum',async()=>{
 const f=previewFixture();await upload(f,'artifact',file('old.txt'));
 f.p.files[0].id='engine-out-inert';f.p.original_files[0].file_id='engine-out-inert';const before=snapshot(f);
 await assert.rejects(f.context.applyEngineOutput('inert'),/association.*unverified.*no records changed/i);assert.equal(snapshot(f),before);
});
test('unverified preview cannot start a delayed response that writes into another project',async()=>{
 const f=previewFixture(),before=snapshot(f),other={files:[],rows:[]};let requests=0;
 f.context.engineAPI=async()=>{requests++;f.context.p=other;return {job_id:'inert',output_name:'preview.txt',sdf_text:'opaque text',rows:[]}};
 await assert.rejects(f.context.applyEngineOutput('inert'),/association.*unverified.*no records changed/i);
 assert.equal(requests,0);assert.equal(snapshot(f),before);assert.equal(f.context.p,f.p);assert.equal(other.files.length,0);
});

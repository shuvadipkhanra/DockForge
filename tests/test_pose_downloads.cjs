const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {createHash}=require('node:crypto');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const A='11111111-1111-4111-8111-111111111111',B='22222222-2222-4222-8222-222222222222',ID='33333333-3333-4333-8333-333333333333';
const bytes=Buffer.from([0,255,13,10,65]),hash=b=>createHash('sha256').update(b).digest('hex');
function fixture(){
 const nodes={},writes=[],notices=[],calls=[];
 const $=id=>nodes[id]??={value:'',disabled:false};
 const p={id:A,updated:123,files:[{id:'r',name:'original.bin',size:bytes.length,role:'receptor'},{id:'l',name:'ligand.bin',size:bytes.length,role:'ligands'},{id:'c',name:'record.bin',size:bytes.length,role:'complex'}],original_files:['r','l','c'].map(file_id=>({file_id,encoding:'base64',data_base64:bytes.toString('base64'),sha256:hash(bytes)}))};
 $('recSelect').value='r';$('poseSelect').value='l|0';
 const ctx={$,p,Uint8Array,TextEncoder,atob,bytesToBase64:b=>Buffer.from(b).toString('base64'),bytesSha256:async b=>hash(b),download:(...a)=>writes.push(a),toast:m=>notices.push(m),projectAPI:async q=>{calls.push(q);throw Error('unavailable')}};
 vm.createContext(ctx);const start=html.indexOf('// GS15D contextual downloads begin'),end=html.indexOf('// GS15D contextual downloads end');assert.ok(start>=0&&end>start,'download module missing');vm.runInContext(html.slice(start,end),ctx);return {ctx,p,$,writes,notices,calls};
}
test('single accessible Pose download button, with no permanent download panel',()=>{
 assert.equal((html.match(/id="poseDownload"/g)||[]).length,1);assert.match(html,/<button id="poseDownload"[^>]*aria-label="Download project files and figures"/);assert.match(html,/#projectWork:not\(\[data-subsection="pose"\]\) #poseDownload/);assert.match(html,/\$\('poseDownload'\)\.onclick=showPoseDownloads/);
});
test('original options use selected active records and an explicit complex role',()=>{
 const f=fixture();assert.deepEqual(Array.from(f.ctx.poseOriginalChoices(f.p),x=>x.file?.id),['r','l','c']);f.$('poseSelect').value='';f.p.files[2].role='artifact';const choices=f.ctx.poseOriginalChoices(f.p);assert.equal(choices[1].file,null);assert.equal(choices[2].file,null);assert.match(choices[2].reason,/explicit/i);
});
test('missing originals, duplicate identities and contradictory references disable options',()=>{
 const f=fixture();f.p.original_files.shift();assert.match(f.ctx.poseOriginalChoices(f.p)[0].reason,/original bytes/i);f.p.files[1].project_id=B;assert.ok(f.ctx.poseOriginalChoices(f.p)[1].reason);f.p.files.push({...f.p.files[2]});assert.ok(f.ctx.poseOriginalChoices(f.p)[2].reason);
});
test('download is byte-exact, preserves safe filename and never changes stored metadata',async()=>{
 const f=fixture(),before=JSON.stringify(f.p);assert.equal(await f.ctx.downloadPoseOriginal(f.p,f.p.files[0],()=>true),true);assert.equal(f.writes[0][0],'original.bin');assert.deepEqual(Buffer.from(f.writes[0][1]),bytes);assert.equal(f.writes[0][2],'application/octet-stream');assert.equal(JSON.stringify(f.p),before);
});
test('unsafe download names sanitized without modifying recorded names',async()=>{
 const f=fixture();f.p.files[0].name='../unsafe\\x\u0000.bin';await f.ctx.downloadPoseOriginal(f.p,f.p.files[0],()=>true);assert.doesNotMatch(f.writes[0][0],/[\\/\x00]/);assert.ok(!f.writes[0][0].startsWith('.'));assert.equal(f.p.files[0].name,'../unsafe\\x\u0000.bin');assert.equal(f.ctx.safeDownloadName('original file.bin'),'original file.bin');assert.equal(f.ctx.safeDownloadName('..'),'download.bin');
});
test('corrupt or missing originals and records from another project are never exported',async()=>{
 const f=fixture();const file=f.p.files[0];f.p.original_files[0].sha256='0'.repeat(64);assert.equal(await f.ctx.downloadPoseOriginal(f.p,file,()=>true),false);assert.match(f.notices.at(-1),/integrity|checksum/i);f.p.original_files.shift();assert.equal(await f.ctx.downloadPoseOriginal(f.p,file,()=>true),false);assert.equal(await f.ctx.downloadPoseOriginal(f.p,{...file},()=>true),false);assert.equal(f.writes.length,0);
});
test('in-flight original export cancels on project switch or source mutation',async()=>{
 for(const mutate of [f=>{f.ctx.p={id:B,files:[]}},f=>{f.p.original_files[0].data_base64='AAAA'},f=>{f.p.files[0].name='changed'}]){const f=fixture();let release;f.ctx.bytesSha256=()=>new Promise(r=>release=r);const pending=f.ctx.downloadPoseOriginal(f.p,f.p.files[0],()=>true);mutate(f);release(hash(bytes));assert.equal(await pending,false);assert.equal(f.writes.length,0);}
});
function archived(){const snapshot_json=JSON.stringify({id:A,files:[]});return {manifest:{project_id:A,archive_id:ID,snapshot_sha256:hash(snapshot_json)},snapshot_json}}
test('archive retrieval is project-scoped, checksum checked and read-only',async()=>{
 const f=fixture(),data=archived();f.ctx.projectAPI=async q=>{f.calls.push(q);return data};assert.equal(await f.ctx.downloadPoseArchive(f.p,data.manifest,()=>true),true);assert.deepEqual(f.calls,[`/${A}/archives/${ID}`]);assert.equal(JSON.parse(f.writes[0][1]).snapshot_json,data.snapshot_json);assert.equal(f.writes[0][0],`review-archive-${ID}.json`);
});
test('archive rejects mismatch, corruption, duplicate listing and delayed project switch',async()=>{
 const f=fixture();const data=archived();assert.throws(()=>f.ctx.validatePoseArchives(f.p,[data.manifest,data.manifest]));assert.throws(()=>f.ctx.validatePoseArchives(f.p,[{...data.manifest,project_id:B}]));f.ctx.projectAPI=async()=>({...data,snapshot_json:'{}'});assert.equal(await f.ctx.downloadPoseArchive(f.p,data.manifest,()=>true),false);let release;f.ctx.projectAPI=()=>new Promise(r=>release=r);const task=f.ctx.downloadPoseArchive(f.p,data.manifest,()=>true);f.ctx.p={id:B,files:[]};release(data);assert.equal(await task,false);assert.equal(f.writes.length,0);
});
test('exported SVG retains escaped recorded provenance in metadata even when visual provenance is hidden',()=>{
 const ctx={localStorage:{getItem:()=>null}};vm.createContext(ctx);vm.runInContext(html.slice(html.indexOf('// GS15A visualization workspace begin'),html.indexOf('// GS15A visualization workspace end')),ctx);const model=ctx.parseFigureAnnotations(JSON.stringify({schema:'gs-static-annotations-v1',title:'Inert example',provenance:'Recorded <source>',annotations:[{label:'A',x:.5,y:.5}]}));const svg=ctx.figureSvg(model,{provenance:false});assert.match(svg,/<desc>[^<]*Recorded &lt;source&gt;[^<]*<\/desc>/);assert.match(svg,/RECORDED ANNOTATIONS — UNVERIFIED/);assert.doesNotMatch(svg,/<source>/);
});
function menuFixture(){
 const f=fixture();function node(tag,text=''){return {tag,textContent:text,children:[],disabled:false,append(...items){this.children.push(...items)},replaceChildren(...items){this.children=items}}}
 const dialog={open:false},body={firstElementChild:null};const old=f.ctx.$;f.ctx.$=id=>id==='modal'?dialog:id==='modalBody'?body:old(id);
 Object.assign(f.ctx,{workspaceSubsection:'pose',activeRight:'viewer',navigationGeneration:0,figureGeneration:0,vizPrefs:{width:800,height:600},el:node,button:(text,onclick)=>Object.assign(node('button',text),{onclick}),modal:(_title,box)=>{dialog.open=true;body.firstElementChild=box;f.ctx.navigationGeneration++},currentFigureExport:()=>null,exportFigureSvg(){throw Error('No figure')},exportFigurePng(){throw Error('No figure')}});
 const flat=n=>[n,...(n?.children||[]).flatMap(flat)];return {...f,dialog,body,flat};
}
test('menu shows disabled options with explanations and does not fetch for unsaved projects',async()=>{
 const f=menuFixture();f.p.files=[];f.p.updated=0;await f.ctx.showPoseDownloads();const nodes=f.flat(f.body.firstElementChild);assert.equal(nodes.filter(n=>n.tag==='button'&&n.disabled).length,6);assert.ok(nodes.some(n=>/No existing record has the explicit complex role/.test(n.textContent)));assert.ok(nodes.some(n=>/No saved project archive/.test(n.textContent)));assert.ok(nodes.some(n=>/Choose a valid recorded annotation/.test(n.textContent)));assert.equal(f.calls.length,0);assert.equal(f.writes.length,0);
});
test('menu uses current figure dimensions and invalidates actions when closed or changed',async()=>{
 const f=menuFixture(),exports=[];Object.assign(f.ctx,{currentFigureExport:()=>'<svg/>',exportFigureSvg:force=>exports.push(force),exportFigurePng:(force,active)=>exports.push([force,active()]),projectAPI:async()=>[]});await f.ctx.showPoseDownloads();const nodes=f.flat(f.body.firstElementChild),svg=nodes.find(n=>n.textContent==='2D SVG figure'),png=nodes.find(n=>n.textContent==='2D high-resolution PNG figure');assert.ok(nodes.some(n=>/1600 × 1200 pixels/.test(n.textContent)));await svg.onclick();await png.onclick();assert.deepEqual(exports,[true,[true,true]]);f.ctx.figureGeneration++;await svg.onclick();assert.equal(exports.length,2);f.dialog.open=false;await png.onclick();assert.equal(exports.length,2);
});
test('forced provenance exports visibly retain source and use configured PNG dimensions; pending menu exports fail closed',async()=>{
 const nodes={},writes=[],images=[],notices=[],$=id=>nodes[id]??={value:'',innerHTML:'',style:{setProperty(){}},dataset:{},setAttribute(){},append(){},replaceChildren(){}};
 const canvas={getContext:()=>({drawImage(){}}),toBlob:cb=>cb({type:'image/png'})};const ctx={$,p:{id:A,files:[]},localStorage:{getItem:()=>null},toast:m=>notices.push(m),el:()=>({}),download:(...a)=>writes.push(a),Blob:class{constructor(parts){this.parts=parts}},URL:{createObjectURL:b=>{assert.match(b.parts[0],/Source: Authored textbook schematic/);return 'blob:figure'},revokeObjectURL(){}},Image:class{constructor(){images.push(this)}set src(v){this.url=v}},document:{createElement:()=>canvas}};
 vm.createContext(ctx);vm.runInContext(html.slice(html.indexOf('// GS15A visualization workspace begin'),html.indexOf('// GS15A visualization workspace end')),ctx);vm.runInContext('vizPrefs=normalizeVisualizationPrefs({width:1000,height:750,background:"transparent",provenance:false})',ctx);$('figureSource').value='demo';ctx.renderFigure();ctx.exportFigureSvg(true);assert.match(writes[0][1],/Source: Authored textbook schematic/);assert.match(writes[0][1],/STATIC DEMO/);assert.doesNotMatch(writes[0][1],/fill="#FFFFFF"/);let active=true;let pending=ctx.exportFigurePng(true,()=>active);images[0].onload();await pending;assert.equal(canvas.width,2000);assert.equal(canvas.height,1500);assert.equal(writes[1][2],'image/png');pending=ctx.exportFigurePng(true,()=>active);active=false;images[1].onload();await pending;assert.equal(writes.length,2);
});
test('malformed XML characters cannot enter exported figure labels or provenance',()=>{
 const ctx={localStorage:{getItem:()=>null}};vm.createContext(ctx);vm.runInContext(html.slice(html.indexOf('// GS15A visualization workspace begin'),html.indexOf('// GS15A visualization workspace end')),ctx);
 const record={schema:'gs-static-annotations-v1',title:'Inert',provenance:'Recorded',annotations:[{label:'A',x:.5,y:.5}]};for(const value of ['\ufffe','\uffff','\ud800'])assert.throws(()=>ctx.parseFigureAnnotations(JSON.stringify({...record,provenance:value})));assert.equal(ctx.figureEscape('A\u0000B\ufffeC\ud800D'),'A�B�C�D');assert.equal(ctx.figureEscape('A😀B'),'A😀B');
});

'use strict';
const {test}=require('node:test'), assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm'), path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
function helpers(){const src=html.match(/\/\* GS25A-04-FIX02 review drop start \*\/([\s\S]*?)\/\* GS25A-04-FIX02 review drop end \*\//);assert.ok(src,'review drop helpers absent');const c={};vm.createContext(c);vm.runInContext(src[1].replace(/installReviewDropZones\(\);\s*$/,''),c);return c;}
test('two keyboard-accessible drop zones preserve original pickers',()=>{for(const role of ['receptor','ligands']){assert.match(html,new RegExp('id="reviewDrop-'+role+'"[^>]*type="button"[^>]*hidden'));assert.equal((html.match(new RegExp('id="'+role+'"','g'))||[]).length,1);}assert.match(html,/review-drop-zone\[hidden\]/);});
test('review availability requires explicit healthy review response and disabled execution',()=>{const c=helpers();assert.equal(c.reviewDropPermitted({status:'healthy',mode:'review',engine_execution:false}),true);for(const state of [null,{}, {status:'healthy',mode:'review',engine_execution:true},{status:'healthy',mode:'review'},{status:'unhealthy',mode:'review',engine_execution:false}])assert.equal(c.reviewDropPermitted(state),false);});
test('non-file drag ignored',()=>{const c=helpers();assert.equal(c.reviewDropHasFiles({types:['text/plain']}),false);assert.equal(c.reviewDropHasFiles({types:['Files']}),true);assert.equal(c.reviewDropHasFiles(null),false);});
test('invalid selection is rejected as a whole',()=>{const c=helpers(),f=(name,size=10)=>({name,size});assert.equal(c.reviewDropError([f('sample.txt')],{accept:'.txt',multiple:false}), '');assert.ok(c.reviewDropError([f('a.txt'),f('b.txt')],{accept:'.txt',multiple:false}));assert.ok(c.reviewDropError([f('a.txt'),f('b.bin')],{accept:'.txt',multiple:true}));assert.ok(c.reviewDropError([f('a.txt',16*1024*1024)],{accept:'.txt',multiple:true}));assert.ok(c.reviewDropError([],{accept:'.txt',multiple:true}));});
test('valid multi-file selection supports case insensitive compound suffixes',()=>{const c=helpers();assert.equal(c.reviewDropError([{name:'sample.TXT.GZ',size:10},{name:'second.txt',size:10}],{accept:'.txt,.txt.gz',multiple:true}),'');});
test('drop handoff is gated on review confirmation and unchanged context',async()=>{const c=helpers(),calls=[];const files=[{name:'example.txt',size:5}], input={accept:'.txt',multiple:false};const deps={current:()=>true,confirm:async()=>true,accept:async(f)=>calls.push(f),notify:m=>calls.push(m)};assert.equal(await c.reviewDropHandoff(files,input,deps),true);assert.equal(calls[0],files);calls.length=0;assert.equal(await c.reviewDropHandoff(files,input,{...deps,confirm:async()=>false}),false);assert.equal(calls.length,1);calls.length=0;let active=true;assert.equal(await c.reviewDropHandoff(files,input,{...deps,current:()=>active,confirm:async()=>{active=false;return true}}),false);assert.equal(calls.length,1);});
test('mock drop events use the existing importer only in confirmed review context',async()=>{
 const c=helpers(),nodes={},imports=[],messages=[];
 function node(id){return nodes[id]??={hidden:id.startsWith('reviewDrop-'),disabled:false,open:false,dataset:{},accept:'.txt',multiple:id==='ligands',handlers:{},addEventListener(name,fn){this.handlers[name]=fn;},closest(){return this.hidden?this:null;},click(){this.clicked=true;}};}
 Object.assign(c,{$:node,document:{body:{dataset:{}},querySelector:()=>({inert:false})},workspaceSubsection:'docking',pendingProjectWrites:new Set(),p:{},navigationGeneration:0,fetch:async()=>({ok:true,json:async()=>({status:'healthy',mode:'review',engine_execution:false})}),toast:m=>messages.push(m),addFiles:async(input,role,guard)=>{c.navigationGeneration++;assert.equal(guard(),true);imports.push({files:input.files,role});}});
 c.installReviewDropZones();await new Promise(resolve=>setImmediate(resolve));
 const zone=node('reviewDrop-receptor');assert.equal(zone.hidden,false);zone.handlers.click();assert.equal(node('receptor').clicked,true);
 let prevented=0;const evt={dataTransfer:{types:['Files'],files:[{name:'example.txt',size:5}]},preventDefault(){prevented++;},stopPropagation(){}};
 zone.handlers.dragover(evt);assert.equal(evt.dataTransfer.dropEffect,'copy');await zone.handlers.drop(evt);assert.equal(imports.length,1);assert.equal(imports[0].role,'receptor');assert.equal(prevented,2);assert.equal(zone.disabled,false);
 c.fetch=async()=>({ok:true,json:async()=>({status:'healthy',mode:'review',engine_execution:true})});await zone.handlers.drop(evt);assert.equal(imports.length,1);assert.ok(messages.length);assert.equal(zone.disabled,false);
});

test('all three review slots have one retained picker, one drop target and one accessible eye action',()=>{
 for(const role of ['receptor','ligands','reference']){
  for(const id of [role,'reviewDrop-'+role,'reviewEye-'+role])assert.equal((html.match(new RegExp('id="'+id+'"','g'))||[]).length,1,id);
  assert.match(html,new RegExp('id="reviewEye-'+role+'"[^>]*aria-label="View'));
 }
 assert.match(html,/body:not\(\[data-scientific="true"\]\).*\.field:has\(\.review-drop-zone:not\(\[hidden\]\)\).*\.filepick/);
});
test('reference drop uses the same single-file validation without widening picker acceptance',()=>{
 const c=helpers();assert.match(html,/id="reference"[^>]*accept="[^"]+"/);assert.doesNotMatch(html,/id="reference"[^>]*multiple/);
 assert.match(html,/id="reviewDrop-reference"[^>]*type="button"[^>]*hidden/);
 assert.match(c.installReviewDropZones.toString(),/\['receptor','ligands','reference'\]/);
 assert.ok(c.reviewDropError([{name:'one.txt',size:4},{name:'two.txt',size:4}],{accept:'.txt',multiple:false}));
});
test('eye choices only expose unique existing viewer options belonging to the requested role',()=>{
 const c=helpers(),owner={files:[{id:'a',role:'reference'},{id:'b',role:'ligands'},{id:'dup',role:'reference'},{id:'dup',role:'ligands'}]};
 const opts=[{value:'',textContent:'None'},{value:'a|0',textContent:'Reference A'},{value:'b|0',textContent:'Other B'},{value:'dup|0',textContent:'Ambiguous'},{value:'missing|0',textContent:'Missing'},{value:'a|bad',textContent:'Invalid'}];
 const choices=c.reviewPanelChoices('reference',owner,opts);assert.equal(choices.length,1);assert.equal(choices[0].value,'a|0');
 assert.equal(c.reviewPanelChoices('unknown',owner,opts).length,0);
 assert.equal(c.reviewPanelChoices('reference',owner,[opts[1],opts[1]]).length,0);
});
test('preview mode follows ligand input mode, never changes receptor/reference type',()=>{
 const c=helpers();for(const mode of ['files','smiles','csv']){
  const owner={ligMode:mode};assert.equal(c.reviewPreviewKind('ligands',owner),mode==='files'?'3d':'gallery');
  assert.equal(c.reviewPreviewKind('receptor',owner),'3d');assert.equal(c.reviewPreviewKind('reference',owner),'3d');
 }
});
test('gallery preserves recorded text and does not infer drawings or missing names',()=>{
 const c=helpers(),owner={ligMode:'csv',library:[{Name:'Example',SMILES:'text record'}]};
 const rows=c.reviewGalleryRecords(owner,'csv');assert.equal(rows.length,1);assert.equal(rows[0].name,'Example');assert.equal(rows[0].smiles,'text record');
 assert.equal(rows[0].depiction,null);assert.equal(c.reviewGalleryRecords(owner,'files').length,0);
 const text=c.reviewGalleryRecords(owner,'smiles',' first \n\n second ');assert.equal(text.length,2);assert.equal(text[0].name,'Record 1');assert.equal(text[1].smiles,'second');
});
test('preview open is gated by review health and stale navigation',async()=>{
 const c=helpers(),owner={files:[{id:'a',role:'reference'}]},nodes={modal:{open:false},reviewStructureDialog:{open:false},poseSelect:{options:[{value:'a|0',textContent:'A'}]},'reviewEye-reference':{}},calls=[];
 Object.assign(c,{p:owner,navigationGeneration:4,$:id=>nodes[id],reviewPanelCurrent:()=>true,toast:m=>calls.push(m),mountReviewPreview:()=>calls.push('preview')});
 c.reviewDropConfirmMode=async()=>false;await c.openReviewPanelView('reference');assert.equal(calls.includes('preview'),false);
 c.reviewDropConfirmMode=async()=>{c.navigationGeneration++;return true};await c.openReviewPanelView('reference');assert.equal(calls.includes('preview'),false);
 c.reviewDropConfirmMode=async()=>true;await c.openReviewPanelView('reference');assert.equal(calls.at(-1),'preview');
});
test('reference drop hands off one inert file to the existing importer and rejects a batch',async()=>{
 const c=helpers(),nodes={},imports=[],messages=[];
 function node(id){return nodes[id]??={hidden:id.startsWith('reviewDrop-'),disabled:false,open:false,dataset:{},accept:'.txt',multiple:id==='ligands',handlers:{},addEventListener(name,fn){this.handlers[name]=fn;},closest(){return this.hidden?this:null;},click(){this.clicked=true;}};}
 Object.assign(c,{$:node,document:{body:{dataset:{}},querySelector:()=>({inert:false})},workspaceSubsection:'docking',pendingProjectWrites:new Set(),p:{},navigationGeneration:0,fetch:async()=>({ok:true,json:async()=>({status:'healthy',mode:'review',engine_execution:false})}),toast:m=>messages.push(m),addFiles:async(input,role,guard)=>{c.navigationGeneration++;assert.equal(guard(),true);imports.push({files:input.files,role});}});
 c.installReviewDropZones();await new Promise(resolve=>setImmediate(resolve));
 const zone=node('reviewDrop-reference');assert.equal(zone.hidden,false);zone.handlers.click();assert.equal(node('reference').clicked,true);
 const evt={dataTransfer:{types:['Files'],files:[{name:'inert.txt',size:5}]},preventDefault(){},stopPropagation(){}};
 await zone.handlers.drop(evt);assert.equal(imports.length,1);assert.equal(imports[0].role,'reference');
 evt.dataTransfer.files.push({name:'second.txt',size:5});await zone.handlers.drop(evt);assert.equal(imports.length,1);assert.match(messages.at(-1),/Select one file/);
});
test('multiple existing options are passed to one independent preview, without main viewer selection or project mutation',async()=>{
 const c=helpers(),owner={files:[{id:'a',role:'ligands'},{id:'b',role:'ligands'}]},nodes={modal:{open:false},reviewStructureDialog:{open:false},poseSelect:{options:[{value:'a|0',textContent:'A'},{value:'b|0',textContent:'B'}]},'reviewEye-ligands':{}},calls=[];
 Object.assign(c,{p:owner,navigationGeneration:4,$:id=>nodes[id],reviewPanelCurrent:()=>true,reviewDropConfirmMode:async()=>true,toast:m=>calls.push(m),mountReviewPreview:s=>calls.push(s)});
 const before=JSON.stringify(owner);await c.openReviewPanelView('ligands');assert.equal(calls.length,1);assert.equal(calls[0].choices.length,2);assert.equal(calls[0].owner,owner);assert.equal(JSON.stringify(owner),before);
});
test('modal is separate from global modal and main viewer; full-viewport restore styles are scoped',()=>{
 assert.match(html,/<dialog id="reviewStructureDialog"[^>]*aria-labelledby="reviewStructureTitle"/);
 assert.match(html,/#reviewStructureDialog::backdrop/);assert.match(html,/#reviewStructureDialog\.review-preview-maximized/);
 const c=helpers();assert.doesNotMatch(c.mountReviewPreview.toString(),/clearViewer|switchRight|recSelect|poseSelect|molhost/);
});
test('independent preview disposal is idempotent and does not touch main viewer',()=>{
 const c=helpers(),calls=[];const session={instance:{dispose(){calls.push('disposed')}},observer:{disconnect(){calls.push('disconnected')}},busy:false};
 c.disposeReviewPreview(session);c.disposeReviewPreview(session);assert.deepEqual(calls,['disconnected','disposed']);
});
test('preview record payload is limited to the exact owned option',()=>{
 const c=helpers();Object.assign(c,{structureParts:f=>[f.data],formatFor:()=> 'pdb'});const owner={files:[{id:'a',role:'reference',name:'example.pdb',data:'inert'},{id:'b',role:'ligands',name:'other.pdb',data:'other'}]};
 const record=c.reviewPreviewRecord(owner,'reference','a|0');assert.equal(record.data,'inert');assert.equal(c.reviewPreviewRecord(owner,'reference','b|0'),null);assert.equal(c.reviewPreviewRecord(owner,'reference','a|1'),null);
 owner.files.push({...owner.files[0]});assert.equal(c.reviewPreviewRecord(owner,'reference','a|0'),null);
});

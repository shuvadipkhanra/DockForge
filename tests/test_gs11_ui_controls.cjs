const assert=require('node:assert/strict');
const {test}=require('node:test');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../frontend/index.html'),'utf8');
const start=html.indexOf('let activeEngineJobId=null');
const end=html.indexOf('async function checkHealth()',start);
const code=html.slice(start,end);

function makeFixture(files, engineConfigured=true, extraProject={}){
 const notices=[], fetches=[];
 const p={
  id:'proj-1', ligMode:'files', smiles:'', library:[],
  files,
  original_files:files.map(f=>({file_id:f.id,encoding:'base64',data_base64:Buffer.from(f.data).toString('base64'),sha256:'0'.repeat(64)})),
  config:{},
  ...extraProject
 };
 const nodes={dockBtn:{disabled:!engineConfigured,hidden:!engineConfigured}};
 const context={
  p, TextEncoder, Buffer,
  $:id=>nodes[id]??={},
  sync(){},
  smilesRecords:()=>String(p.smiles||'').split(/\r?\n/).map(x=>x.trim()).filter(Boolean),
  originalFor:(proj,id)=>proj.original_files?.find(x=>x.file_id===id),
  bytesToBase64:bytes=>Buffer.from(bytes).toString('base64'),
  toast:msg=>notices.push(msg),
  fetch:(url,opts)=>{fetches.push({url,opts});return Promise.resolve({ok:false,status:503,json:async()=>({detail:'disabled'})})}
 };
 vm.createContext(context);
 vm.runInContext(code,context);
 context.engineConfigured=engineConfigured;
 return {context,notices,fetches,nodes};
}

test('GS11-FMT-01: upload inputs accept all GNINA-supported formats',()=>{
 assert.match(html,/id="receptor"[^>]*accept="\.pdb,\.pdb\.gz,\.pdbqt,\.cif,\.mmcif"/);
 assert.match(html,/id="ligands"[^>]*accept="\.sdf,\.sdf\.gz,\.mol,\.mol2,\.pdbqt,\.pdb"/);
 assert.match(html,/id="reference"[^>]*accept="\.sdf,\.sdf\.gz,\.mol,\.mol2,\.pdb,\.pdbqt"/);
});

test('GS11-FMT-01: receptor cif/pdbqt, ligand mol2/sdf, manual box, search & flex config serialize accurately',()=>{
 const f=makeFixture(
  [{id:'r1',name:'target.cif',role:'receptor',data:'data_test'},{id:'l1',name:'lig.mol2',role:'ligands',data:'@<TRIPOS>MOLECULE'}],
  true,
  {
   config:{
    'Box / Reference / pocket method':'Manual',
    'Box / Box center':'-12.5,4.2,8.0',
    'Box / Box size':'20,20,20',
    'Search / Number of poses':'12',
    'Search / Exhaustiveness':'16',
    'Search / Scoring function':'Vinardo',
    'Search / CNN scoring':'Rescore',
    'Search / CNN model':'default1.0',
    'Search / Pose sort order':'CNNaffinity',
    'Search / Random seed':'42',
    'Flex / Flexible sidechains':'true',
    'Flex / Flexible residues':'A:123,A:124',
    'Flex / Max flexible residues':'6'
   }
  }
 );
 const payload=f.context.buildEnginePayload();
 assert.equal(payload.receptor.name,'target.cif');
 assert.equal(payload.ligand.name,'lig.mol2');
 assert.deepEqual(JSON.parse(JSON.stringify(payload.box)),{center_x:-12.5,center_y:4.2,center_z:8,size_x:20,size_y:20,size_z:20});
 assert.equal(payload.num_modes,12);
 assert.equal(payload.exhaustiveness,16);
 assert.equal(payload.scoring,'vinardo');
 assert.equal(payload.cnn_scoring,'rescore');
 assert.equal(payload.cnn,'default1.0');
 assert.equal(payload.pose_sort_order,'CNNaffinity');
 assert.equal(payload.seed,42);
 assert.equal(payload.flexres,'A:123,A:124');
 assert.equal(payload.flex_max,6);
});

test('GS11-FMT-01: SMILES text and Named CSV modes produce smiles_records with reference or manual box',()=>{
 const sm=makeFixture(
  [{id:'r1',name:'target.pdb',role:'receptor',data:'ATOM 1'},{id:'ref1',name:'ref.sdf',role:'reference',data:'mol\n$$$$\n'}],
  true,
  {ligMode:'smiles',smiles:'CCO ethanol\nc1ccccc1 benzene'}
 );
 const p1=sm.context.buildEnginePayload();
 assert.deepEqual(JSON.parse(JSON.stringify(p1.smiles_records)),[{smiles:'CCO',name:'ethanol'},{smiles:'c1ccccc1',name:'benzene'}]);
 assert.equal(p1.autobox_ligand.name,'ref.sdf');

 const csv=makeFixture(
  [{id:'r1',name:'target.pdb',role:'receptor',data:'ATOM 1'},{id:'ref1',name:'ref.pdb',role:'reference',data:'ATOM 2'}],
  true,
  {ligMode:'csv',library:[{Name:'Aspirin',SMILES:'CC(=O)Oc1ccccc1C(=O)O'}]}
 );
 const p2=csv.context.buildEnginePayload();
 assert.deepEqual(JSON.parse(JSON.stringify(p2.smiles_records)),[{name:'Aspirin',smiles:'CC(=O)Oc1ccccc1C(=O)O'}]);
});

test('GS11-UI-01: runDocking refuses execution when engine is not configured',async()=>{
 const f=makeFixture([{id:'r1',name:'target.pdb',role:'receptor',data:'ATOM 1'},{id:'l1',name:'lig.sdf',role:'ligands',data:'mol\n$$$$\n'}],false);
 await f.context.runDocking();
 assert.equal(f.fetches.length,0);
 assert.match(f.notices[0],/disabled or not configured/i);
});

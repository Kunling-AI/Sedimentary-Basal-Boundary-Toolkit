const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const root=path.resolve(__dirname,'..');
function parseCSV(text){
 text=text.replace(/^\uFEFF/,'');const rows=[];let row=[],value='',quoted=false;
 for(let i=0;i<text.length;i++){
  const c=text[i];
  if(c==='"'){if(quoted&&text[i+1]==='"'){value+='"';i++}else quoted=!quoted}
  else if(c===','&&!quoted){row.push(value);value=''}
  else if(c==='\n'&&!quoted){row.push(value);rows.push(row);row=[];value=''}
  else if(c==='\r'&&!quoted){}else value+=c;
 }
 if(value!==''||row.length){row.push(value);rows.push(row)}
 return rows;
}
const batch=JSON.parse(fs.readFileSync(path.join(root,'results/current/batch.json'),'utf8'));
const folders=batch.sections.map(s=>path.join(root,'results/current',s.id));folders.push(path.join(root,'results/native_reference'));
let total=0,nativeDynamicNotes=0;
for(const folder of folders){
 const graph=JSON.parse(fs.readFileSync(path.join(folder,'graph.json'),'utf8'));
 const page=fs.readFileSync(path.join(folder,'bottom_review.html'),'utf8');
 const script=page.split('<script>')[1].split('</script>')[0];const elements={};
 for(const m of page.matchAll(/id="([^"]+)"/g))elements[m[1]]={checked:false,value:'1',style:{},addEventListener(){}};
 elements.canvas.getContext=()=>new Proxy({},{get:(o,k)=>o[k]||(()=>{})});
 class Image{set src(x){}}
 const env={document:{getElementById:id=>elements[id]},Image};vm.createContext(env);
 vm.runInContext(script+';globalThis.exportedRows=projectRows();',env);
 const rows=JSON.parse(JSON.stringify(env.exportedRows));
 const csv=parseCSV(fs.readFileSync(path.join(folder,graph.point_table_spec.filename),'utf8'));
 const fields=csv.shift();assert.equal(fields.length,graph.point_table_spec.fields.length);assert.equal(csv.length,rows.length);
 for(let i=0;i<rows.length;i++)for(let j=0;j<fields.length;j++){
  const key=fields[j],value=rows[i][key],expected=csv[i][j];
  if(typeof value==='number')assert(Math.abs(Number(expected)-value)<1e-8,`${folder}, ${i+1}, ${key}`);
  else if(key==='notes'&&folder.endsWith('native_reference')&&value!==expected){
   // Preserve the reference snapshot. Its old CSV omits the pending-reason
   // suffix that the current review UI derives from graph.pending.
   assert.equal(value,expected+' 待核对原因：connection_unconfirmed。',`${folder}, ${i+1}, ${key}`);
   nativeDynamicNotes++;
  }else assert.equal(value??'',expected,`${folder}, ${i+1}, ${key}`);
 }
 total+=rows.length;
}
assert.equal(total,8277+1389);
assert(nativeDynamicNotes>0,'expected the documented legacy-reference note difference');
console.log(`PASS legacy snapshot tables match every declared field; native coordinates and identity match, with ${nativeDynamicNotes} documented dynamic pending-reason additions. ${folders.length} fixtures, ${total} rows.`);

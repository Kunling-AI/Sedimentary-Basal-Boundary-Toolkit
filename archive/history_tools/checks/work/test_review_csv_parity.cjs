const fs=require('fs'),vm=require('vm'),assert=require('assert');
const tables=JSON.parse(fs.readFileSync('work/review_expected_rows.json','utf8'));
for(const t of tables){
 const page=fs.readFileSync(t.folder+'/bottom_review.html','utf8'),source=page.split('<script>')[1].split('</script>')[0];
 const elements={};for(const m of page.matchAll(/id="([^"]+)"/g))elements[m[1]]={checked:false,value:'1',style:{},addEventListener(){}};
 const ctx=new Proxy({},{get:(o,k)=>o[k]||(()=>{})});elements.canvas.getContext=()=>ctx;
 class Image{set src(x){}};
 const env={document:{getElementById:id=>elements[id]},Image,console};vm.createContext(env);
 vm.runInContext(source+';globalThis.exported=projectRows();globalThis.file=graph.point_table_spec.filename;',env);
 const result=JSON.parse(JSON.stringify(env.exported));
 assert.equal(env.file,t.filename);assert.equal(result.length,t.rows.length);
 for(let i=0;i<result.length;i++)assert.deepEqual(result[i],t.rows[i],`${t.filename}, row ${i+1}`);
}
console.log('PASS browser-reviewed and Python standard CSV rows match for all six panels, including blank depths and navigation.');

/* Chart projection and browser contract checks. Real map loading is verified separately. */
const fs=require('fs'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'..'),{world,geographic}=require(root+'/src/web/chart_map.js');
for(const p of [[0,0],[-73.9,40.7],[124,29],[151,-33],[179.8,80]])for(const z of [3,6,12]){
  const xy=world(...p,z),out=geographic(...xy,z);
  assert(Math.abs(out[0]-p[0])<1e-9);assert(Math.abs(out[1]-p[1])<1e-9);
}
assert.deepEqual(world(0,0,0),[128,128]);
const html=fs.readFileSync(root+'/src/web/geolocation.html','utf8'),js=fs.readFileSync(root+'/src/web/geolocation.js','utf8');
const ids=new Set(Array.from(html.matchAll(/id="([^"]+)"/g),m=>m[1]));
for(const m of js.matchAll(/\$\('([^']+)'\)/g))assert(ids.has(m[1]),m[1]);
for(const phrase of ['非官方 ENC','原始测线起点的现代经纬度','至少4个','恢复剖面每个点的经纬度不会因此自动填写'])assert(html.includes(phrase));
assert(js.includes("headers:{'X-App-Token':token}"));
assert(js.includes("request('/api/navigation/estimate'"));
assert(js.includes("request('/api/navigation/save'"));
assert(!js.includes('innerHTML'));assert(!js.includes('localStorage.setItem'));
const providers=JSON.parse(fs.readFileSync(root+'/config/chart_sources.json','utf8')).providers;
const publicMap=providers.find(p=>p.id==='openseamap');
assert.equal(publicMap.official_enc,false);assert.equal(publicMap.kind,'public_nautical_reference');
for(const key of ['base_url','overlay_url'])assert(publicMap[key].startsWith('https://')&&publicMap[key].includes('{z}/{x}/{y}'));
const chart=fs.readFileSync(root+'/src/web/chart_map.js','utf8');assert(!chart.includes('fetch('));assert(chart.includes('referrerPolicy'));
console.log('PASS navigation UI: map projection, all DOM controls, authenticated downloads, evidence labels and viewport-only online sources.');

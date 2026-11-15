'use strict';
const assert=require('assert'),path=require('path'),root=path.resolve(__dirname,'..');
const {world,geographic,graticule}=require(root+'/src/web/chart_map.js');
for(const [center,z,w,h] of [[[124,29],6,1100,430],[[128.375,32],9.7,900,560],[[-122,37],12,600,320],[[179,0],4,700,400],[[0,80],10,600,320],[[0,0],17,400,300],[[0,0],0,1000,400]]){
 const lines=graticule(center,z,w,h),p=world(...center,z),n=256*2**z;
 for(const axis of ['longitude','latitude']){
  const group=lines.filter(l=>l.axis===axis);assert(group.length>=2);assert(group.length<40);
  for(let i=0;i<group.length;i++){
   const line=group[i];assert(Number.isFinite(line.pixel));assert(line.pixel>=-1e-7&&line.pixel<=(axis==='longitude'?w:h)+1e-7);assert(line.label.includes('°'));if(i)assert(line.pixel-group[i-1].pixel>=28);
   if(axis==='longitude')assert(Math.abs((line.pixel+p[0]-w/2)/n*360-180-line.value)<1e-6);
   else assert(Math.abs(geographic(p[0],line.pixel+p[1]-h/2,z)[1]-line.value)<1e-6);
  }
 }
}
assert(graticule([-122,37],8,600,400).some(l=>l.label.endsWith('W')));assert(graticule([150,-30],8,600,400).some(l=>l.label.endsWith('S')));
assert(graticule([179,0],4,700,400).filter(l=>l.axis==='longitude').every(l=>Number(l.label.slice(0,-2))<=180));
console.log('PASS geographic graticule: true lon/lat projection, adaptive ticks, hemispheres, antimeridian, poles and high zoom.');

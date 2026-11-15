/* Visible-viewport map only. No prefetch, scraping or embedded API credentials. */
(function(root){
  'use strict';
  const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
  function world(lon,lat,z){const n=256*2**z,s=Math.sin(clamp(lat,-85,85)*Math.PI/180);return [(lon+180)/360*n,(.5-Math.log((1+s)/(1-s))/(4*Math.PI))*n]}
  function geographic(x,y,z){const n=256*2**z;return [((x/n*360)%360+360)%360-180,Math.atan(Math.sinh(Math.PI*(1-2*y/n)))*180/Math.PI]}
  function gridStep(span,target){const wanted=Math.max(span/target,1e-8),power=10**Math.floor(Math.log10(wanted));return [1,2,2.5,5,10].filter(n=>n*power<=wanted*(1+1e-9)).pop()*power}
  function gridLabel(value,axis,step){
    let decimals=0;while(decimals<7&&Math.abs(step*10**decimals-Math.round(step*10**decimals))>1e-7)decimals++;
    if(axis==='longitude')value=((value+180)%360+360)%360-180;
    if(Math.abs(value)<step*1e-6)value=0;
    return Math.abs(value).toFixed(decimals)+'°'+(value===0?'':axis==='longitude'?(value<0?'W':'E'):(value<0?'S':'N'));
  }
  function graticule(center,zoom,width,height){
    const n=256*2**zoom,p=world(...center,zoom),left=p[0]-width/2,top=p[1]-height/2,result=[];
    const lo=left/n*360-180,hi=(left+width)/n*360-180,south=Math.max(-85,geographic(p[0],top+height,zoom)[1]),north=Math.min(85,geographic(p[0],top,zoom)[1]);
    for(const [axis,min,max,count] of [['longitude',lo,hi,Math.max(2,width/140)],['latitude',south,north,Math.max(2,height/100)]]){
      const step=gridStep(max-min,count);let previous=-Infinity;
      const values=[];for(let value=Math.ceil(min/step-1e-9)*step;value<=max+step*1e-9&&values.length<40;value+=step){
        const pixel=axis==='longitude'?(value+180)/360*n-left:world(center[0],value,zoom)[1]-top;
        values.push({axis,value:Number(value.toPrecision(12)),pixel,label:gridLabel(value,axis,step)});
      }
      for(const line of values.sort((a,b)=>a.pixel-b.pixel))if(line.pixel-previous>=28){result.push(line);previous=line.pixel}
    }
    return result;
  }
  function validPoint(p){return p&&['longitude_deg_e','latitude_deg_n'].every(k=>typeof p[k]==='number'&&Number.isFinite(p[k]))&&Math.abs(p.longitude_deg_e)<=180&&Math.abs(p.latitude_deg_n)<=85}
  function routeView(points,width,height,maxZoom=17){
    const values=(points||[]).filter(validPoint);if(!values.length)return null;
    const xs=values.map(p=>world(p.longitude_deg_e,p.latitude_deg_n,0)[0]/256).sort((a,b)=>a-b);
    let gap=-1,origin=xs[0];for(let i=0;i<xs.length;i++){const next=xs[(i+1)%xs.length]+(i===xs.length-1?1:0);if(next-xs[i]>gap){gap=next-xs[i];origin=next%1}}
    const xy=values.map(p=>{const [x,y]=world(p.longitude_deg_e,p.latitude_deg_n,0);return [x/256<origin-1e-12?x+256:x,y]});
    const low=[0,1].map(a=>Math.min(...xy.map(p=>p[a]))),high=[0,1].map(a=>Math.max(...xy.map(p=>p[a])));
    const paddingX=Math.min(60,width*.2),paddingY=Math.min(36,height*.15),scale=Math.min((width-2*paddingX)/Math.max(high[0]-low[0],1e-9),(height-2*paddingY)/Math.max(high[1]-low[1],1e-9));
    const center=geographic((low[0]+high[0])/2,(low[1]+high[1])/2,0),zoom=values.length===1?Math.min(9,maxZoom):clamp(Math.log2(scale),0,maxZoom);
    return {longitude:center[0],latitude:center[1],zoom};
  }
  class ChartMap{
    constructor(host,{onSelect=()=>{},onStatus=()=>{}}={}){
      this.host=host;this.onSelect=onSelect;this.onStatus=onStatus;this.center=[124,29];this.zoom=6;this.enabled=false;this.controls=[];this.start=null;this.route=[];
      this.tiles=document.createElement('div');this.tiles.className='chart-tiles';
      this.svg=document.createElementNS('http://www.w3.org/2000/svg','svg');this.svg.classList.add('chart-symbols');
      this.caption=document.createElement('div');this.caption.className='chart-attribution';
      host.append(this.tiles,this.svg,this.caption);host.style.touchAction='none';
      host.addEventListener('pointerdown',e=>{if(e.target.closest('a'))return;this.drag={x:e.clientX,y:e.clientY,center:[...this.center]};host.setPointerCapture(e.pointerId)});
      host.addEventListener('pointermove',e=>{if(!this.drag)return;if(Math.hypot(e.clientX-this.drag.x,e.clientY-this.drag.y)>5)this.autoFit=false;const p=world(...this.drag.center,this.zoom);this.center=geographic(p[0]-(e.clientX-this.drag.x),p[1]-(e.clientY-this.drag.y),this.zoom);this.center[1]=clamp(this.center[1],-85,85);this.render()});
      host.addEventListener('pointerup',e=>{if(!this.drag)return;const d=this.drag;this.drag=null;if(Math.hypot(e.clientX-d.x,e.clientY-d.y)<5){
        const b=host.getBoundingClientRect(),p=world(...this.center,this.zoom),x=p[0]+e.clientX-b.left-(host.clientLeft||0)-host.clientWidth/2,y=p[1]+e.clientY-b.top-(host.clientTop||0)-host.clientHeight/2;
        const level=Math.floor(this.zoom),size=256*2**(this.zoom-level),key=['base',level,Math.floor(x/size),Math.floor(y/size)].join(':'),tile=Array.from(this.tiles.children).find(t=>t.dataset.tile===key);
        if(!this.enabled||tile?.dataset.loaded!=='1'){this.status({selection_blocked:true,selection_state:tile?.dataset.loaded||'pending'});return}
        const lonlat=geographic(x,y,this.zoom);this.onSelect({longitude:lonlat[0],latitude:lonlat[1]})}});
      host.addEventListener('pointercancel',()=>{this.drag=null});
      if(typeof ResizeObserver!=='undefined')new ResizeObserver(()=>{const size=[host.clientWidth,host.clientHeight].join(':');if(this.autoFit&&host.clientWidth>0&&host.clientHeight>0&&size!==this.fittedSize)this.fitRoute();else this.render()}).observe(host);
      this.render();
    }
    connect(provider){this.provider=provider;this.enabled=true;this.caption.replaceChildren();for(const a of provider.attribution||[]){const link=document.createElement('a');link.href=a.url;link.target='_blank';link.rel='noopener';link.textContent=a.label;this.caption.append(link,document.createTextNode(' '))}this.tiles.replaceChildren();this.render()}
    setView(lon,lat,z=this.zoom,keepFit=false){this.autoFit=keepFit;this.center=[clamp(lon,-180,180),clamp(lat,-85,85)];this.zoom=clamp(z,0,this.provider?.max_zoom||17);this.render()}
    zoomBy(step){this.autoFit=false;this.zoom=clamp(this.zoom+step,0,this.provider?.max_zoom||17);this.render()}
    setMarkers(controls,start){this.controls=controls;this.start=start;this.render()}
    setRoute(points){this.route=points||[];if(this.autoFit)this.fitRoute();else this.render()}
    fitRoute(){const view=routeView(this.route,this.host.clientWidth||600,this.host.clientHeight||420,this.provider?.max_zoom||17);if(!view){this.autoFit=false;this.render();return false}this.fittedSize=[this.host.clientWidth,this.host.clientHeight].join(':');this.setView(view.longitude,view.latitude,view.zoom,true);return true}
    status(extra={}){
      const tiles=Array.from(this.tiles.children),value={connected:this.enabled,...extra};
      for(const kind of ['base','overlay']){
        const group=tiles.filter(t=>t.dataset.kind===kind);value[kind+'_total']=group.length;
        for(const [key,state] of [['loaded','1'],['pending','pending'],['failed','0']])value[kind+'_'+key]=group.filter(t=>t.dataset.loaded===state).length;
      }
      this.onStatus(value);
    }
    render(){
      const w=this.host.clientWidth||600,h=this.host.clientHeight||420,p=world(...this.center,this.zoom),left=p[0]-w/2,top=p[1]-h/2;
      this.svg.setAttribute('viewBox',`0 0 ${w} ${h}`);this.svg.replaceChildren();
      if(this.enabled&&this.host.clientWidth>0&&this.host.clientHeight>0){
        const wanted=new Set(),level=Math.floor(this.zoom),size=256*2**(this.zoom-level),n=2**level;
        for(let x=Math.floor(left/size);x<=Math.floor((left+w)/size);x++)for(let y=Math.max(0,Math.floor(top/size));y<=Math.min(n-1,Math.floor((top+h)/size));y++){
          const tx=((x%n)+n)%n;
          for(const [kind,template] of [['base',this.provider.base_url],['overlay',this.provider.overlay_url]]){
            if(!template)continue;const key=[kind,level,x,y].join(':');wanted.add(key);
            let img=Array.from(this.tiles.children).find(el=>el.dataset.tile===key);
            if(!img){img=document.createElement('img');img.dataset.tile=key;img.dataset.kind=kind;img.dataset.loaded='pending';img.className='chart-tile '+kind;img.alt='';img.draggable=false;img.referrerPolicy='strict-origin-when-cross-origin';
              img.onload=()=>{img.dataset.loaded='1';this.status()};img.onerror=()=>{img.classList.add('tile-error');img.dataset.loaded='0';this.status()};
              img.src=template.replace('{z}',level).replace('{x}',tx).replace('{y}',y);this.tiles.appendChild(img)}
            img.style.width=img.style.height=size+'px';img.style.left=(x*size-left)+'px';img.style.top=(y*size-top)+'px';
          }
        }
        for(const img of Array.from(this.tiles.children))if(!wanted.has(img.dataset.tile))img.remove();
        this.status();
      }
      const ns='http://www.w3.org/2000/svg';
      const grid=document.createElementNS(ns,'g');grid.setAttribute('data-layer','graticule');
      for(const item of graticule(this.center,this.zoom,w,h)){
        const vertical=item.axis==='longitude',line=document.createElementNS(ns,'line'),text=document.createElementNS(ns,'text');
        for(const [k,v] of Object.entries({x1:vertical?item.pixel:0,y1:vertical?0:item.pixel,x2:vertical?item.pixel:w,y2:vertical?h:item.pixel,stroke:'#356e80','stroke-opacity':.55,'stroke-dasharray':'4 4'}))line.setAttribute(k,v);
        text.setAttribute('x',vertical?Math.max(5,Math.min(w-75,item.pixel+4)):6);text.setAttribute('y',vertical?43:Math.min(h-20,item.pixel-4));text.setAttribute('fill','#164f61');text.setAttribute('paint-order','stroke');text.setAttribute('stroke','#ffffff');text.setAttribute('stroke-width',3);text.textContent=item.label;grid.append(line);if(vertical||item.pixel>=62)grid.append(text);
      }
      this.svg.append(grid);
      const screen=c=>{const v=world(c.longitude_deg_e,c.latitude_deg_n,this.zoom);v[0]+=Math.round((p[0]-v[0])/(256*2**this.zoom))*256*2**this.zoom;return [v[0]-left,v[1]-top]};
      const marker=(c,label,color)=>{const [x,y]=screen({longitude_deg_e:c.longitude,latitude_deg_n:c.latitude});if(x<0||x>w||y<0||y>h)return;
        const circle=document.createElementNS(ns,'circle');circle.setAttribute('cx',x);circle.setAttribute('cy',y);circle.setAttribute('r',7);circle.setAttribute('fill',color);circle.setAttribute('stroke','white');circle.setAttribute('stroke-width',2);
        const t=document.createElementNS(ns,'text');t.setAttribute('x',x+11);t.setAttribute('y',y-10);t.setAttribute('fill',color);t.setAttribute('paint-order','stroke');t.setAttribute('stroke','white');t.setAttribute('stroke-width',3);t.textContent=label;this.svg.append(circle,t)};
      const segments=[];let segment=[];for(const c of this.route){if(!validPoint(c)){if(segment.length)segments.push(segment);segment=[];continue}if(c.break_before&&segment.length){segments.push(segment);segment=[]}segment.push(c)}if(segment.length)segments.push(segment);
      for(const points of segments)if(points.length>1){const line=document.createElementNS(ns,'polyline');line.setAttribute('points',points.map(c=>screen(c).join(',')).join(' '));line.setAttribute('fill','none');line.setAttribute('stroke','#ad37c6');line.setAttribute('stroke-width',3);this.svg.append(line)}
      this.route.forEach((c,i)=>{if(!validPoint(c)||c.point_role==='start'&&this.start)return;marker({longitude:c.longitude_deg_e,latitude:c.latitude_deg_n},c.point_role==='start'?'S 起点':c.point_role==='turn'?'T'+(c.point_order??i)+' 拐点':'E 终点',c.point_role==='start'?'#087b3d':c.point_role==='end'?'#096fa4':'#c17900')});
      this.controls.forEach((c,i)=>marker(c,'对应点 '+(i+1),'#008c70'));
      if(this.start)marker({longitude:this.start.longitude_deg_e,latitude:this.start.latitude_deg_n},'起点估计','#ba167b');
      const center=document.createElementNS(ns,'text');center.setAttribute('x',10);center.setAttribute('y',24);center.setAttribute('fill','#1b505d');center.textContent=`视窗中心 ${this.center[0].toFixed(4)}, ${this.center[1].toFixed(4)} · z${Number(this.zoom.toFixed(2))}${this.enabled?'':' · 尚未连接海图'}`;this.svg.append(center);
    }
  }
  const api={world,geographic,routeView,graticule,ChartMap};if(typeof module!=='undefined'&&module.exports)module.exports=api;else root.GeoChart=api;
})(typeof window!=='undefined'?window:globalThis);


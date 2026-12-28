const $=id=>document.getElementById(id);
let range='5m', generation=0, current=null;
const format=n=>n==null?'—':n.toFixed(1)+'°F';
function draw(data) {
    const c=$('chart'), rect=c.getBoundingClientRect(), w=rect.width,h=rect.height, dpr=window.devicePixelRatio||1;
    c.width=Math.round(w*dpr); c.height=Math.round(h*dpr);
    const x=c.getContext('2d'); x.scale(dpr,dpr);
    const valid=data.points.filter(p=>p.stove!=null);
    x.font='12px system-ui'; x.fillStyle='#a8bac6';
    if(!valid.length){x.fillText('No valid temperature readings in this range.',12,30);return;}
    const left=50,right=w-12,top=14,bottom=h-40;
    const rawSpan=data.maximum-data.minimum;
    const step=Math.max(1,Math.pow(10,Math.floor(Math.log10(Math.max(rawSpan,4)/4))));
    const lo=Math.floor((data.minimum-step)/step)*step,hi=Math.ceil((data.maximum+step)/step)*step;
    const y=v=>bottom-(v-lo)/(hi-lo)*(bottom-top);
    const px=t=>left+(t-data.start)/(data.end-data.start)*(right-left);
    for(let i=0;i<=4;i++){
        const v=lo+(hi-lo)*i/4, yy=y(v);
        x.strokeStyle='#34434d';x.beginPath();x.moveTo(left,yy);x.lineTo(right,yy);x.stroke();
        x.fillText(v.toFixed(rawSpan<10?1:0)+'°',3,yy+4);
    }
    const ticks=w<420?2:4;
    x.textAlign='center';
    for(let i=0;i<=ticks;i++){
        const t=data.start+(data.end-data.start)*i/ticks;
        const label=i===ticks?'Now':new Date(t*1000).toLocaleString(undefined,data.end-data.start>86400?{month:'short',day:'numeric'}:{hour:'numeric',minute:'2-digit'});
        x.fillText(label,Math.max(28,Math.min(w-28,px(t))),bottom+20);
    }
    x.textAlign='left';
    if(data.bucket_seconds){
        x.strokeStyle='#a76a3c';x.lineWidth=1;
        for(const p of valid){x.beginPath();x.moveTo(px(p.ts),y(p.minimum));x.lineTo(px(p.ts),y(p.maximum));x.stroke();}
    }
    x.strokeStyle='#ffb36a';x.fillStyle='#ffb36a';x.lineWidth=2;
    let prev=null;
    for(const p of data.points){
        if(p.stove==null){prev=null;continue;}
        const xx=px(p.ts), yy=y(p.stove);
        const contiguous=prev && (data.bucket_seconds?p.bucket_id===prev.bucket_id+1:p.ts-prev.ts<=75);
        if(contiguous){x.beginPath();x.moveTo(px(prev.ts),y(prev.stove));x.lineTo(xx,yy);x.stroke();}
        x.fillRect(xx-1.5,yy-1.5,3,3);prev=p;
    }
}
async function load(){
    const seq=++generation, key=range;
    try{
        const res=await fetch('/api/history?range='+key,{cache:'no-store'});
        if(!res.ok)throw Error('Unable to load history ('+res.status+')');
        const data=await res.json(); if(seq!==generation)return;
        current=data;draw(data);
        for(const k of ['minimum','maximum','average'])$(k).textContent=format(data[k]);
        $('count').textContent=data.count.toLocaleString();
        $('history-status').textContent=data.count?'Updated '+new Date().toLocaleTimeString():'No recorded temperatures for this range.';
        $('legend').textContent=data.bucket_seconds?'Orange line: interval average · vertical marks: min–max · '+data.bucket_seconds/60+' minute intervals':'Orange line: individual samples in °F';
    }catch(e){
        if(seq!==generation)return;
        current=null; const c=$('chart');c.getContext('2d').clearRect(0,0,c.width,c.height);
        $('history-status').textContent=e.message; $('legend').textContent='';
        for(const k of ['minimum','maximum','average','count'])$(k).textContent='—';
    }
}
document.querySelectorAll('[data-range]').forEach(b=>b.onclick=()=>{
    range=b.dataset.range;
    document.querySelectorAll('[data-range]').forEach(a=>a.setAttribute('aria-pressed',String(a===b)));
    $('history-status').textContent='Loading history…'; load();
});
window.addEventListener('resize',()=>{if(current)draw(current);});
load();setInterval(load,30000);

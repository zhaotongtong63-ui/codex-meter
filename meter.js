'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const icons={
refresh:'<path d="M20 11a8 8 0 0 0-14-5L3 9m0-6v6h6M4 13a8 8 0 0 0 14 5l3-3m0 6v-6h-6"/>',
help:'<circle cx="12" cy="12" r="9.3"/><path d="M9.5 9a2.6 2.6 0 1 1 4.2 2.2c-1 .7-1.7 1.1-1.7 2.3M12 17h.01"/>',
info:'<circle cx="12" cy="12" r="9.3"/><path d="M12 11v6M12 7.2h.01"/>',
calendar:'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M3 10h18M7 3v4M17 3v4M7.5 14H8M12 14h.5M16 14h.5M7.5 17.5H8M12 17.5h.5"/>',
download:'<path d="M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
right:'<path d="m9 5 7 7-7 7"/>',close:'<path d="m6 6 12 12M6 18 18 6"/>',
eye:'<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
off:'<path d="m3 3 18 18M10 5.2A11 11 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3 3.7M6.3 6.4A17 17 0 0 0 2 12s3.5 7 10 7c1.8 0 3.2-.5 4.5-1.2M10 10a3 3 0 0 0 4 4"/>',
search:'<circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/>',
};
function icon(n,size=17){return '<svg width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+icons[n]+'</svg>'}
$$('[data-icon]').forEach(el=>el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon,el.classList.contains('icon')?19:16)));
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const number=new Intl.NumberFormat('en-US'), fmt=v=>v==null?'—':number.format(v);
const pad=n=>String(n).padStart(2,'0'), ymd=d=>d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate());
const dateStr=d=>pad(d.getMonth()+1)+'/'+pad(d.getDate());
const clock=(d,sec=true)=>pad(d.getHours())+':'+pad(d.getMinutes())+(sec?':'+pad(d.getSeconds()):'');
function stamp(t,year=false){if(!t)return '暂无记录';let d=new Date(t);return (year?ymd(d):dateStr(d))+' '+clock(d)}
const day=s=>new Date(s+'T00:00:00'), pct=(a,b)=>b?(a/b*100).toFixed(2)+'%':'—';
const offset=(d,n)=>{let x=new Date(d);x.setDate(x.getDate()+n);return x};
const pretty=s=>s==='unknown'?'未标注':s.startsWith('gpt-')?s.replace('gpt-','GPT-').replace(/-([a-z])/g,(_,x)=>' '+x.toUpperCase()):s;
const empty=s=>'<div class="empty">'+esc(s)+'</div>';
const colors={7:'#009b76',3:'#028b75',4:'#0ba17f',9:'#4389ed',5:'#7768da',6:'#e49840',10:'#8775dc',11:'#2778cb'};
let tab='overview',kind='calls',range=0,from,to,cut=0,until=0,statusData=null,loaded='',rows=[],sessions=[],names=true,withChildren=false,sessionFilter='',modelFilter='',query='',page=0,windowIndex=0,overdue=false,waiting=false,needReload=false,toastTimer,stepMode='',sortField='total',sortDir=-1,exportRows=[],exportHeader=[],shown=[],generation=0;
const SIZE=25;
function notify(t){$('#toast').textContent=t;$('#toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').hidden=true,3000)}
function openDialog(title,body){$('#modalTitle').textContent=title;$('#modalBody').innerHTML=body;$('#modal').showModal()}
$('#close').onclick=()=>$('#modal').close();
$('#modal').onclick=e=>{if(e.target===$('#modal')){let b=e.target.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)e.target.close()}};
async function api(path,post=false){let r=await fetch('/api/'+path,{headers:{'X-Codex-Meter':'1'},method:post?'POST':'GET',cache:'no-store',signal:AbortSignal.timeout(9000)});if(!r.ok)throw Error('connection');return r.json()}
function dates(){
 if(range>=0){let n=new Date();from=ymd(offset(n,range===1?-1:range===0?0:1-range));to=ymd(offset(n,range===1?-1:0))}
 if(range===-2&&cut)to=ymd(new Date(Math.min(Date.now(),until-1)));
 let d=day(from);
 $('#period').textContent=tab==='account'?'官方按日汇总':range===-2?'额度周期 · 本机记录':from===to?d.getFullYear()+' 年 '+(d.getMonth()+1)+' 月 '+d.getDate()+' 日  周'+'日一二三四五六'[d.getDay()]:from.replaceAll('-','.')+' – '+to.replaceAll('-','.');
 $$('[data-d]').forEach(b=>b.classList.toggle('selected',Number(b.dataset.d)===range));$('#custom').classList.toggle('selected',range<0);
 $('#dates').hidden=tab==='account'||tab==='periods'||tab==='global';if(tab==='global')$('#period').textContent='全球公开样本';if(tab==='periods')$('#period').textContent='按每次重置分期';
}
function setRange(r,a,b){range=r;cut=until=0;from=a;to=b;clearFilter();dates();reload()}
$$('[data-d]').forEach(b=>b.onclick=()=>setRange(Number(b.dataset.d)));
$('#custom').onclick=()=>{
 openDialog('选择统计日期','<p>按本机时间，含开始和结束两天。</p><div class="daterange"><input type="date" id="dateA" aria-label="开始日期" value="'+from+'" max="'+ymd(new Date())+'"> 至 <input type="date" aria-label="结束日期" id="dateB" value="'+to+'" max="'+ymd(new Date())+'"></div><p class="invalid"></p><div class="end"><button class="outline primary" id="apply">应用日期</button></div>');
 $('#apply').onclick=()=>{let a=$('#dateA').value,b=$('#dateB').value;if(!a||!b||a>b||b>ymd(new Date())||day(b)-day(a)>3660*86400000){$('.invalid').textContent='请选择正确的日期范围，最长 10 年。';return}$('#modal').close();setRange(-1,a,b)};
};
function switchTab(t){if(tab==='global'&&t!=='global')GlobalRank.leave();tab=t;$$('nav button').forEach(b=>{let active=b.dataset.tab===t;b.classList.toggle('active',active);$('#'+b.dataset.tab).hidden=!active;if(active)$('h1').textContent=b.textContent});if(t==='global')$('h1').textContent='全球 Token 消耗榜';dates();$('#tooltip').hidden=true;draw();window.scrollTo(0,0)}
$$('nav button').forEach(b=>b.onclick=()=>{if(b.dataset.tab==='detail'&&tab!=='detail'){clearFilter();kind='calls'}switchTab(b.dataset.tab)});
function clearFilter(){withChildren=false;sessionFilter=modelFilter=query='';page=0;$('#search').value='';sortField='total';sortDir=-1}
function detail(id='',model=''){clearFilter();sessionFilter=id;modelFilter=model;kind='calls';switchTab('detail')}
$('#more').onclick=()=>detail();
function label(sid,sub=false){let s=sessions[sid];return names&&s?.[1]?s[1]:(sub?'子代理 ':'会话 ')+'#'+(s?.[0]||'').slice(-8).toUpperCase()}
function idOf(r){return sessions[r[1]][0]}
function metric(r,k){return k===9?r[3]-r[4]:k===10?r[5]-r[6]:k===11?1:r[k]}
function aggregate(rs){let a=Array(12).fill(0);for(let r of rs)for(let k=3;k<=7;k++)a[k]+=r[k];a[9]=a[3]-a[4];a[10]=a[5]-a[6];a[11]=rs.length;return a}
function group(rs,key){
 let map=new Map();for(let r of rs){
 let k=r[key],g=map.get(k);if(!g){g={id:k,n:0,v:[0,0,0,0,0,0,0,0],last:r};map.set(k,g)}
 g.n++;for(let j=3;j<=7;j++)g.v[j]+=r[j];
 }return [...map.values()].sort((a,b)=>b.v[7]-a.v[7]);
}
function stats(a){return a.map(([s,v])=>'<div class="stat"><span>'+esc(s)+'</span><b>'+esc(v)+'</b></div>').join('')}
function partial(){let p=statusData?.progress;return !statusData?.scanned||p?.pending>0}
function blank(){return partial()?'正在索引本机用量…':'所选范围内没有调用记录'}
function overview(){
 const a=aggregate(rows),g=group(rows,1),ready=rows.length||!partial();
 $('#sum').textContent=ready?fmt(a[7]):'—';
 $('#counts').innerHTML='<b>'+fmt(rows.length)+'</b> 次调用<i></i><b>'+fmt(g.length)+'</b> 个会话';
 $('#hit').innerHTML=a[3]?'缓存命中率 <b>'+pct(a[4],a[3])+'</b>':'';
 $('#parts').innerHTML=[[9,'未缓存输入'],[4,'缓存输入'],[10,'常规输出'],[6,'推理输出']].map(([k,l])=>'<div class="part"><span><i style="background:'+colors[k]+'"></i>'+l+'</span><b>'+(ready?fmt(a[k]):'—')+'</b></div>').join('');
 $('#parts').title='输入总计 '+fmt(a[3])+' · 输出总计 '+fmt(a[5]);
 $('#rankings').innerHTML=g.slice(0,5).map(({id,v,last},j)=>'<button class="ranking" data-sid="'+id+'" title="'+esc(label(id,last[8]))+' · 占 '+pct(v[7],a[7])+'"><span class="rankNo">'+(j+1)+'</span><span class="clip">'+esc(label(id,last[8]))+'</span><b>'+fmt(v[7])+'</b><span class="track"><i style="width:'+100*v[7]/g[0].v[7]+'%"></i></span></button>').join('')||empty(blank());
 $('#recent').innerHTML=callsTable(rows.slice(0,6),true);
 exportCalls(rows);
 trend();
}
function windowName(m){return m===10080?'周额度':m%1440===0?(m/1440)+' 天额度':m%60===0?(m/60)+' 小时额度':m+' 分钟额度'}
function planLabel(p){return ({prolite:'Pro Lite',pro:'Pro',plus:'Plus',free:'Free',team:'Team',business:'Business',enterprise:'Enterprise'})[p]||p||''}
function waves(){
 let s='';for(let n=0;n<25;n++)s+='<path d="M175 292 C 270 '+(205+n*3)+', 330 '+(282-n*6)+', 550 '+(83-n*5)+'" stroke="rgba(117,242,188,'+(.07+n*.002)+')" stroke-width=".85" fill="none"/>';
 $('#wave').innerHTML='<svg viewBox="0 0 470 260" preserveAspectRatio="none">'+s+'</svg>'
}
function resetLine(change){
 if(!change)return '';
 return (change.early?'提前重置':'周期重置')+' · '+stamp(change.at*1000,true)+' 首次记录新周期，已用 '+fmt(change.before)+'% → '+fmt(change.after)+'%。';
}
function renderQuota(){
 const q=statusData?.quota||{},arr=q.windows||[];if(windowIndex>=arr.length)windowIndex=0;
 const w=arr[windowIndex],t=w?.reset,expired=w&&t&&t<=Date.now()/1000,valid=w&&!expired,left=valid?Number((100-w.used).toFixed(2)):null;
 $('#plan').textContent=planLabel(q.plan);$('#windowLabel').textContent='Codex '+(w?windowName(w.minutes):'额度');
 $('#gauge').title='按 Codex 官方额度百分比显示。模型、速度和任务类型影响用量，无法精确换算成剩余 Token。';
 let ticks='';for(let i=0;i<80;i++){let color=valid&&i<Math.round(.8*left)?(left<15?'#ffca82':'#71edb7'):'#ffffff30';
 ticks+='<path transform="rotate('+i*4.5+' 68 68)" d="M68 3v10" stroke="'+color+'" stroke-width="2.9" stroke-linecap="round"/>'}
 $('#gauge').innerHTML='<svg viewBox="0 0 136 136">'+ticks+'</svg><div><strong>'+(valid?left+'<em>%</em>':'—')+'</strong><span>'+(expired?'等待更新':'剩余额度')+'</span></div>';
 let secs=t?Math.max(t-Date.now()/1000,0):0,days=Math.floor(secs/86400),hrs=Math.floor(secs/3600)%24,mins=Math.floor(secs/60)%60;
 let txt=days?days+' 天 '+hrs+' 小时':hrs?hrs+' 小时 '+mins+' 分钟':mins+' 分钟';
 let d=t?new Date(t*1000):null;
 let observed=w?.observed||q.timestamp, source=w?.source||q.mode;
 $('#quotaInfo').innerHTML=valid?'<div>已用 <b>'+w.used+'%</b></div>'+(d?'<div class="reset">下次重置 '+dateStr(d)+' '+clock(d,false)+'</div><div>还剩 '+txt+'</div>':'<div>未返回重置时间</div>')+(observed?'<div class="quotaSource">'+(source==='official'?'账户查询':'额度快照')+' '+(ymd(new Date(observed*1000))===ymd(new Date())?clock(new Date(observed*1000)):stamp(observed*1000).slice(0,-3))+'</div>':''):(expired?'周期已结束，等待同步':statusData?.busy.includes('quota')?'正在读取官方额度…':'未获取到官方额度');
 let history=$('#resetHistory'),change=valid&&w.transition;
 history.hidden=!change;
 history.title=resetLine(change);
 history.innerHTML=change?'<span><i></i>'+(change.early?'提前重置':'周期重置')+' · '+stamp(change.at*1000).slice(0,-3)+'</span><strong>已用 '+fmt(change.before)+'% → '+fmt(change.after)+'%</strong>':'';
 if(arr.length>1){$('#quotaInfo').insertAdjacentHTML('beforeend','<button id="switch" class="switch">切换至'+windowName(arr[(windowIndex+1)%arr.length].minutes)+'</button>');$('#switch').onclick=()=>{windowIndex=(windowIndex+1)%arr.length;renderQuota()}}
 let c=$('#cycle');c.disabled=!valid||w.total==null;
 c.innerHTML='<span>本周期本机用量</span><span><b>'+fmt(valid?w.total:null)+'</b> Token '+icon('right',14)+'</span>';
 c.title=valid&&w.start?'从 '+stamp(w.start*1000,true)+' 开始的本机调用，不代表等值额度':'暂无完整的窗口信息';
 c.onclick=()=>{if(c.disabled)return;chosenMinutes=w.minutes;chosenReset=0;cycleKey='';cycleResult=null;switchTab('periods')};
}

function compact(v){
 let unit=v>=1e9?1e9:v>=1e6?1e6:v>=1e3?1e3:1;return +(v/unit).toFixed(2)+({1000:'K',1000000:'M',1000000000:'B'}[unit]||'')
}
const graphs=new Map();
function graph(el,points,color,unit,bars=false){
 if(!points.length){el.innerHTML=empty(bars?'暂无按日数据':blank());graphs.delete(el);return}
 const W=el.clientWidth,H=el.clientHeight;if(W<80||H<80)return;
 const mobile=W<470,M={l:mobile?41:53,t:15,r:mobile?16:23,b:30},w=W-M.l-M.r,h=H-M.b-M.t,N=points.length;
 let max=Math.max(1,...points.map(p=>p.v||0)),rough=max/4,unit10=10**Math.floor(Math.log10(rough)),jump=Math.max(1,[1,1.25,1.5,2,2.5,3,4,5,6,8,10].find(x=>x*unit10>=rough)*unit10);
 let limit=4*jump;
 const X=i=>M.l+(bars?(i+.5)/N:(N===1?.5:i/(N-1)))*w,Y=v=>M.t+h-h*v/limit;
 let lines='',labels='',area='',mark='',id='fill'+el.id;
 for(let j=0;j<=4;j++){let y=Y(j*jump);lines+='<path stroke="#dfe8e4" stroke-dasharray="'+(j?'3 4':'0')+'" d="M'+M.l+' '+y+'h'+w+'"/><text x="'+(M.l-10)+'" y="'+(y+4)+'" text-anchor="end">'+compact(jump*j)+'</text>'}
 const count=Math.min(N,Math.max(2,Math.floor(w/(mobile?61:78))+1));
 for(let j=0;j<count;j++){let k=Math.round((N-1)*j/Math.max(1,count-1));labels+='<text x="'+X(k)+'" y="'+(H-5)+'" text-anchor="middle">'+esc(points[k].label)+'</text>'}
 if(bars){
 area=points.map((p,i)=>p.v==null?'':'<rect x="'+(X(i)-w/N*.38)+'" y="'+Y(p.v)+'" width="'+w/N*.76+'" height="'+(Y(0)-Y(p.v))+'" rx="1.5" fill="'+color+'"/>').join('')
 }else{
 // Monotone in each interval, so the curve does not invent peaks or negative counts.
 let d='M'+X(0)+' '+Y(points[0].v);
 for(let j=1;j<N;j++){
 let prev=X(j-1),x=X(j),y=Y(points[j].v),y0=Y(points[j-1].v),dx=(x-prev)*.36;
 d+=' C'+(prev+dx)+' '+y0+' '+(x-dx)+' '+y+' '+x+' '+y
 }
 area='<defs><linearGradient id="'+id+'" x1="0" x2="0" y1="0" y2="1"><stop stop-color="'+color+'" stop-opacity=".19"/><stop offset="1" stop-color="'+color+'" stop-opacity=".012"/></linearGradient></defs><path d="'+d+' L'+X(N-1)+' '+Y(0)+' L'+X(0)+' '+Y(0)+' Z" fill="url(#'+id+')"/><path fill="none" stroke="'+color+'" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" d="'+d+'"/>';
 let x=X(N-1),y=Y(points[N-1].v);mark='<circle cx="'+x+'" cy="'+y+'" r="8" fill="'+color+'" opacity=".13"/><circle cx="'+x+'" cy="'+y+'" r="4" fill="'+color+'" stroke="white" stroke-width="1.7"/>'
 }
 el.innerHTML='<svg viewBox="0 0 '+W+' '+H+'" role="img" aria-label="趋势图，最高 '+fmt(max)+' '+unit+'">'+lines+area+labels+mark+'<g class="cross" visibility="hidden"><path d="M0 '+M.t+' v'+h+'" stroke="#739686" stroke-dasharray="4 3"/><circle r="4.7" fill="'+color+'" stroke="white" stroke-width="2"/></g></svg>';
 graphs.set(el,{points,X,Y,w,h,M,H,N,unit,bars});
}
function focusPoint(el,index){
 let g=graphs.get(el);if(!g)return;let i=Math.min(g.N-1,Math.max(0,index)),p=g.points[i],x=g.X(i),y=g.Y(p.v||0),bounds=el.getBoundingClientRect();
 el.point=i;
 let cross=el.querySelector('.cross');cross.setAttribute('visibility','visible');cross.setAttribute('transform','translate('+x+' 0)');cross.querySelector('circle').setAttribute('cy',y);
 let tt=$('#tooltip');tt.hidden=false;tt.innerHTML='<div>'+esc(p.tip)+'</div><strong>'+(p.v==null?'暂无记录':fmt(p.v)+' '+g.unit)+'</strong>'+(p.n!=null?'<small>'+fmt(p.n)+' 次调用</small>':'');
 tt.style.left=Math.max(6,Math.min(innerWidth-tt.offsetWidth-7,bounds.left+x-tt.offsetWidth/2))+'px';tt.style.top=Math.max(6,bounds.top+y-tt.offsetHeight-15)+'px'
}
$$('.chart').forEach(el=>{
 el.tabIndex=0;el.setAttribute('aria-label','用量趋势，左右键查看每个时间点');
 el.onpointermove=e=>{let g=graphs.get(el);if(!g)return;let x=e.clientX-el.getBoundingClientRect().left-g.M.l;focusPoint(el,Math.round(x/g.w*(g.bars?g.N:g.N-1)-(g.bars?.5:0)))};
 el.onkeydown=e=>{if(['ArrowLeft','ArrowRight'].includes(e.key)&&graphs.has(el)){e.preventDefault();focusPoint(el,(el.point??graphs.get(el).N-1)+(e.key==='ArrowLeft'?-1:1))}};
 el.onblur=el.onpointerleave=()=>{el.querySelector('.cross')?.setAttribute('visibility','hidden');$('#tooltip').hidden=true;el.point=null}
});
function trend(){
 const single=from===to, mode=single?'short':'long';
 if(mode!==stepMode){stepMode=mode;$('#step').innerHTML=single?'<option value="5">每 5 分钟</option><option value="1">每分钟</option><option value="15">每 15 分钟</option><option value="60">每小时</option>':'<option value="1440">每天</option><option value="60">每小时</option>'}
 let k=Number($('#metric').value),step=Number($('#step').value)*60000;
 if(!rows.length){graph($('#chart'),[],colors[k],'Token');return}
 let bins=[],base=day(from).getTime(),end=Math.min(Date.now(),offset(day(to),1).getTime()-1);
 if(single){base=Math.max(base,Math.floor(rows.at(-1)[0]/step)*step-step);if(to!==ymd(new Date()))end=Math.min(end,rows[0][0]+step)}
 if(cut){base=Math.max(base,Math.floor(cut/step)*step);end=Math.min(end,until-1)}
 if(step===86400000)base=day(from).getTime();
 const perDay=step===86400000;
 const slot=t=>perDay?Math.round((day(ymd(new Date(t)))-base)/step):Math.floor((t-base)/step);
 for(let j=0;j<=slot(end);j++){
 let d=perDay?offset(new Date(base),j):new Date(base+j*step),untilDate=new Date(+d+step);
 let label=perDay?dateStr(d):single?clock(d,false):dateStr(d)+' '+pad(d.getHours())+'时';
 let tip=perDay?ymd(d):dateStr(d)+'  '+clock(d,false)+' – '+clock(untilDate,false);
 bins.push({label,tip,v:0,n:0});
 }
 for(let r of rows){let b=bins[slot(r[0])];if(b){b.v+=metric(r,k);b.n++}}
 graph($('#chart'),bins,colors[k],k===11?'次':'Token');
 if($('#chart').point!=null)focusPoint($('#chart'),$('#chart').point);
}
$('#metric').onchange=$('#step').onchange=trend;
function account(){
 let a=statusData?.history||{},list=a.daily||[],latest=list.at(-1),busy=statusData?.busy.includes('history'),err=statusData?.errors.history;
 $('#histSync').textContent=busy?'正在同步官方数据…':err||('数据截至 '+(latest?.day||'—'));
 $('#histStats').innerHTML=stats([['账户累计 Token',fmt(a.lifetime)],['单日最高 Token',fmt(list.length?Math.max(...list.map(d=>d.tokens)):null)],['最新一日 Token',fmt(latest?.tokens)]]);
 let points=[],idx=new Map(list.map(d=>[d.day,d.tokens]));
 if(list.length){for(let t=day(list[0].day);t<=day(latest.day);t=offset(t,1))points.push({label:dateStr(t),v:idx.get(ymd(t)),tip:ymd(t)})}
 graph($('#histChart'),points,'#0ba17f','Token',true);
 $('#dayCount').textContent='共 '+fmt(list.length)+' 天';
 let peak=Math.max(1,...list.map(d=>d.tokens)),rs=list.slice().reverse();
 $('#days').innerHTML=rs.length?'<table><thead><tr><th class="left">日期</th><th>Token 总量</th><th class="histLine left">相对峰值</th></tr></thead><tbody>'+rs.map(d=>'<tr><td class="left">'+d.day+'</td><td class="num">'+fmt(d.tokens)+'</td><td class="histLine"><i style="width:'+d.tokens/peak*100+'%"></i></td></tr>').join('')+'</tbody></table>':empty(busy?'正在加载官方历史…':err||'暂无账户按日记录');
 exportHeader=['官方日期','Token 总量'];exportRows=rs.map(d=>[d.day,d.tokens]);
}
function callsTable(rs,small=false){
 if(!rs.length)return empty(blank());
 let cols=['调用时间','会话名称','模型','未缓存输入','缓存输入','常规输出','推理输出','合计 Token'];
 return '<table><thead><tr>'+cols.map((s,i)=>'<th class="'+(i<3?'left':'')+'">'+s+'</th>').join('')+'</tr></thead><tbody>'+rs.map(r=>{
 let content=small&&from===to?clock(new Date(r[0])):stamp(r[0],!small);
 let name=label(r[1],r[8]);
 return '<tr><td class="left"><time title="'+stamp(r[0],true)+'.'+String(r[0]%1000).padStart(3,'0')+'">'+content+'</time></td><td class="left"><button class="jump" data-sid="'+r[1]+'" title="'+esc(name)+' · '+idOf(r)+'">'+esc(name)+'</button></td><td class="left"><button class="model link" data-model="'+esc(r[2])+'">'+esc(pretty(r[2]))+'</button></td>'+[9,4,10,6,7].map(k=>'<td class="'+(k===7?'num':'')+'">'+fmt(metric(r,k))+'</td>').join('')+'</tr>'
 }).join('')+'</tbody></table>'
}
function groupTable(rs){
 if(!rs.length)return empty(blank());
 let key=kind==='sessions'?'会话名称':'模型';
 return '<table><thead><tr><th class="left">'+key+'</th><th class="left">最近调用</th><th>调用次数</th><th>未缓存输入</th><th>缓存输入</th><th>常规输出</th><th>推理输出</th><th><button id="sort">合计 Token '+(sortDir<0?'↓':'↑')+'</button></th></tr></thead><tbody>'+rs.map(g=>{
 let attr=kind==='sessions'?'data-sid':'data-model',name=kind==='sessions'?label(g.id,g.last[8]):pretty(g.id);
 return '<tr><td class="left"><button class="jump" '+attr+'="'+esc(g.id)+'" title="'+esc(name)+'">'+esc(name)+'</button></td><td class="left">'+stamp(g.last[0])+'</td><td>'+fmt(g.n)+'</td>'+[9,4,10,6,7].map(k=>'<td class="'+(k===7?'num':'')+'">'+fmt(metric(g.v,k))+'</td>').join('')+'</tr>'
 }).join('')+'</tbody></table>'
}
const vals=r=>[r[3],r[4],r[3]-r[4],r[5],r[6],r[5]-r[6],r[7]];
const valHeads=['输入总计','其中缓存输入','未缓存输入','输出总计','其中推理输出','常规输出','合计 Token'];
function exportCalls(rs){
 exportHeader=['本机调用时间','会话编号','会话显示名','模型','子代理',...valHeads];
 exportRows=rs.map(r=>[stamp(r[0],true)+'.'+String(r[0]%1000).padStart(3,'0'),idOf(r),label(r[1],r[8]),r[2],r[8]?'是':'否',...vals(r)])
}
function details(){
 $$('[data-kind]').forEach(b=>b.classList.toggle('selected',b.dataset.kind===kind));
 let models=[...new Set(rows.map(r=>r[2]))].sort(),options='<option value="">全部模型</option>'+models.map(m=>'<option value="'+esc(m)+'">'+esc(pretty(m))+'</option>').join('');
 if($('#model').innerHTML!==options)$('#model').innerHTML=options;$('#model').value=modelFilter;
 let rs=rows.filter(r=>(!modelFilter||modelFilter===r[2])&&(!sessionFilter||idOf(r)===sessionFilter||(withChildren&&sessions[r[1]][2]===sessionFilter))&&(!query||(idOf(r)+' '+label(r[1],r[8])).toLowerCase().includes(query)));
 let sid=sessions.findIndex(s=>s[0]===sessionFilter);
 $('#drill').innerHTML=(sessionFilter?'<button id="clearSession" title="移除会话筛选"><span class="clip">'+esc((sid>=0?label(sid,rows.find(r=>r[1]===sid)?.[8]):(names&&sessions.find(s=>s[2]===sessionFilter)?.[3]||'会话 #'+sessionFilter.slice(-8).toUpperCase()))+(withChildren?' · 含子代理':''))+'</span>'+icon('close',14)+'</button>':'')+(cut?'<button id="clearCut">周期起点 '+stamp(cut)+' '+icon('close',14)+'</button>':'');
 if($('#clearSession'))$('#clearSession').onclick=()=>{sessionFilter='';page=0;details()};
 if($('#clearCut'))$('#clearCut').onclick=()=>setRange(0);
 const a=aggregate(rs);
 $('#subtotals').innerHTML=stats([['Token 合计',fmt(a[7])],['输入总计',fmt(a[3])],['输出总计',fmt(a[5])],['缓存命中率',pct(a[4],a[3])],['调用次数',fmt(a[11])]]);
 if(kind==='calls'){shown=rs;exportCalls(rs)}else{
 shown=group(rs,kind==='sessions'?1:2);if(sortDir>0)shown.reverse();
 exportHeader=[kind==='sessions'?'会话编号':'模型','显示名','最近调用','调用次数',...valHeads];
 exportRows=shown.map(g=>[kind==='sessions'?sessions[g.id][0]:g.id,kind==='sessions'?label(g.id,g.last[8]):pretty(g.id),stamp(g.last[0],true),g.n,...vals(g.v)]);
 }
 const pages=Math.max(1,Math.ceil(shown.length/SIZE));page=Math.min(page,pages-1);
 let slice=shown.slice(page*SIZE,(page+1)*SIZE);
 $('#details').innerHTML=kind==='calls'?callsTable(slice):groupTable(slice);
 if($('#sort'))$('#sort').onclick=()=>{sortDir*=-1;page=0;details()};
 $('#pages').innerHTML='<span>共 '+fmt(shown.length)+' 条 · 第 '+(page+1)+' / '+pages+' 页</span><div class="controls"><button class="outline" id="prev" '+(!page?'disabled':'')+'>上一页</button><button class="outline" id="next" '+(page===pages-1?'disabled':'')+'>下一页</button></div>';
 for(let [sel,inc] of [['#prev',-1],['#next',1]])$(sel).onclick=()=>{page+=inc;details();window.scrollTo(0,0)}
}
$$('[data-kind]').forEach(b=>b.onclick=()=>{kind=b.dataset.kind;page=0;details()});
$('#model').onchange=e=>{modelFilter=e.target.value;page=0;details()};
$('#search').oninput=e=>{query=e.target.value.trim().toLowerCase();page=0;details()};
document.addEventListener('click',e=>{
 let b=e.target.closest('[data-sid],[data-model]');if(!b)return;
 if(b.dataset.sid!=null)detail(sessions[Number(b.dataset.sid)][0],tab==='detail'?modelFilter:'');
 else detail(tab==='detail'?sessionFilter:'',b.dataset.model)
});
function csvCell(v){
 let s=String(v??'');if(typeof v==='string'&&/^[\s]*[=+@-]/.test(s))s="'"+s;
 return '"'+s.replaceAll('"','""')+'"'
}
$('#export').onclick=()=>{
 if(!exportRows.length)return notify('当前没有可以导出的数据');
 let s='\ufeff'+[exportHeader,...exportRows].map(r=>r.map(csvCell).join(',')).join('\r\n');
 let url=URL.createObjectURL(new Blob([s],{type:'text/csv;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download='Codex-'+(tab==='global'?GlobalRank.fileName():tab==='account'?'官方按日':tab==='periods'?'额度周期-'+ymd(new Date(cycleResult.selected.start*1000)):(tab==='overview'?'calls':kind)+'-'+from+'_'+to)+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),4000);
 notify('已生成 '+fmt(exportRows.length)+' 条 CSV 记录')
};

function info(){
 let s=statusData,q=s?.quota,p=s?.progress;
 openDialog('数据来源与统计说明','<h3>当前额度</h3><p>读取 Codex 官方的可用额度窗口。同一周期以更新的有效快照为准。新周期出现后，晚到的旧周期记录不再覆盖它。卡片中的重置记录显示首次观测到新周期的时间及前后已用比例。额度随模型、任务与缓存等因素变化，百分比无法精确换成剩余 Token。周期以官方重置时间和本机额度快照划分。相同窗口的少量时间漂移合并，提前切换时上一期在下一期起点结束。周、月或小时窗口各自独立，不能相加。</p><h3>Token 如何计算</h3><p>未缓存输入 + 缓存输入 = 输入总计。常规输出 + 推理输出 = 输出总计。输入总计 + 输出总计 = Token 总用量。缓存命中率为缓存输入占所有输入的比例。调用按模型响应计，一条消息可能触发多次调用。</p><h3>本机明细</h3><p>每 2 秒检查新增日志。模型完成调用并写入记录后才会更新。包含当地时区的活动、归档和子代理会话。按响应去重，旧格式仅采纳有效增量。默认显示可用的会话名称，点击眼睛可隐藏。子代理可追溯到主会话。会话排行条长度相对第一名。</p><p>已索引 '+fmt(p?Math.max(0,p.total-p.pending-p.errors):null)+' 份，其中压缩归档 '+fmt(p?.archives)+' 份。没有可拆分用量的历史快照 '+fmt(p?.snapshots)+' 条，已排除。异常计量 '+fmt(p?.rejected)+' 条，读取失败 '+fmt(p?.errors)+' 份。</p><h3>账户历史与同步</h3><p>官方账户按日汇总可能滞后，覆盖范围和本机日志不同，不相加。打开时约每 90 秒查询额度，每 30 分钟查询按日历史。本机服务仅监听 127.0.0.1，以已登录的 Codex CLI 查询官方统计。仅在进入全球榜单时按需读取 Tokscale 或 OpenRouter 的公开榜单。个人位置在本机计算，绝不向榜单来源提交用量或会话。</p><p>额度来源为'+(q?.mode==='log'?'本机 Codex 快照':'官方账户查询')+'，更新时间 '+(q?.timestamp?stamp(q.timestamp*1000,true):'暂无')+'。最近本机计量 '+stamp(s?.last,true)+'。</p>'+(Object.values(s?.errors||{}).map(t=>'<p class="invalid">'+esc(t)+'</p>').join(''))+'<h3>关闭面板</h3><p>关闭所有面板页约 5 分钟后本地服务自动退出。需要时双击启动程序即可重新打开。</p><button id="stop" class="outline">停止本地服务</button>');
 $('#stop').onclick=async e=>{let b=e.currentTarget;if(b.dataset.sure!=='1'){b.textContent='确认停止所有面板页的刷新';b.dataset.sure='1';return}try{await api('stop',true);$('#modal').close();notify('本地服务已停止，双击启动程序可恢复')}catch{notify('本地服务已断开')}}
}
for(let el of [$('#live'),$('#info'),$('#help'),$('.hint')])el.onclick=info;
function privacy(){
 $$('.privacy').forEach(b=>{b.innerHTML=icon(names?'off':'eye',15)+(names?'隐藏名称':'显示名称');b.setAttribute('aria-pressed',String(names));b.title=names?'隐藏会话名，改用编号':'仅在当前页显示本机会话名，导出也会包含名称'})
}
$$('.privacy').forEach(b=>b.onclick=()=>{names=!names;privacy();sessions.forEach(s=>{s[1]=null;s[3]=null});cycleResult=null;cycleKey='';draw();reload()});
function draw(){
 if(tab==='overview')overview();
 else if(tab==='detail')details();
 else if(tab==='periods'){renderCycle();return}
 else if(tab==='global'){GlobalRank.enter();return}
 else account();
 $('#export').disabled=!exportRows.length||(tab!=='account'&&(!loaded||partial()));
}
function health(failed=false){
 let s=statusData,p=s?.progress||{},notes=[],offline=failed||s?.problem,stale=s?.scanned&&s.now-s.scanned>15;
 if(failed)notes.push('本地服务未连接。请双击“打开 Codex 用量面板”重新启动，当前页将自动重连。');
 else if(s?.problem)notes.push('本机索引暂时不可用，正在重试。');
 else if(p.pending||!s?.scanned)notes.push(p.total?'正在建立本机索引，已处理 '+fmt(p.total-p.pending)+' / '+fmt(p.total)+' 份。统计会随读取进度更新。':'正在准备本机数据…');
 else if(stale)notes.push('正在恢复本机同步…');
 else if(!p.total)notes.push('未发现本机 Codex 会话日志。可在「账户历史」查看官方汇总。');
 if(p?.errors||p?.rejected)notes.push('部分日志未计入，详情见统计说明。');
 if(s?.errors.quota)notes.push(s.errors.quota+'，额度以最近的有效快照为准。');
 if(tab==='account'&&s?.errors.history)notes.push(s.errors.history+'。');
 $('#notice').textContent=notes.join(' ');$('#notice').hidden=!notes.length;
 $('#live').classList.toggle('warn',!!(offline||stale||s?.errors.quota));$('#live span').textContent=offline?'已断开':stale||partial()?'同步中':s?.errors.quota?'本机同步':'实时同步';
 $('#refresh').classList.toggle('spin',!!s?.busy?.includes('quota')&&!failed);
 let q=s?.quota;$('#foot').textContent=tab==='account'?'官方数据 · 最近查询 '+(s?.history?.timestamp?stamp(s.history.timestamp*1000):'暂无'):'本机扫描 '+(s?.scanned?clock(new Date(s.scanned*1000)):'—')+'　·　额度更新 '+(q?.timestamp?stamp(q.timestamp*1000):'暂无');
}
async function poll(){
 if(waiting){needReload=true;return}
 waiting=true;
 try{
 let prev=statusData;statusData=await api('status');dates();
 let s=statusData;
 health();renderQuota();
 let key=[s.server,s.version,from,to,names,cut,until,partial(),s.problem].join('|');
 if(key!==loaded&&!s.problem&&s.version&&tab!=='global'){
 let current=generation;
 let data=await api('data?from='+from+'&to='+to+'&names='+(names?1:0));
 if(current!==generation){needReload=true;return}
 sessions=data.sessions;rows=cut?data.rows.filter(r=>r[0]>=cut&&r[0]<until):data.rows;loaded=key;
 if(tab!=='account'&&tab!=='periods'&&tab!=='global')draw()
 }else if(tab==='overview'&&prev&&Math.floor(prev.now/60)!==Math.floor(s.now/60))trend();
 if(tab==='periods')loadCycle();
 if(tab==='global')GlobalRank.tick();
 if(tab==='account'&&(s.history?.timestamp!==prev?.history?.timestamp||s.busy.includes('history')!==prev?.busy.includes('history')||s.errors.history!==prev?.errors.history))draw();
 if(overdue&&!s.busy.length){notify(s.errors.quota?'本机已刷新，官方额度暂不可用':'数据已刷新');overdue=false}
 }catch(e){health(true);if(!(e instanceof TypeError)&&e.name!=='TimeoutError')console.error(e)}
 finally{waiting=false;if(needReload){needReload=false;setTimeout(poll,30)}}
}
function reload(){loaded='';generation++;$('#export').disabled=true;poll()}
$('#refresh').onclick=async()=>{if(tab==='global')return GlobalRank.refresh();try{await api('refresh',true);overdue=true;reload()}catch{health(true)}};
let resize;
window.addEventListener('resize',()=>{clearTimeout(resize);resize=setTimeout(()=>{if(tab==='overview')trend();if(tab==='account')account()},100)});
document.addEventListener('visibilitychange',()=>{if(!document.hidden)poll()});
let lastHidden=0;
setInterval(()=>{if(!document.hidden||Date.now()-lastHidden>30000){lastHidden=Date.now();poll()}},2000);


let chosenMinutes=0,chosenReset=0,cycleResult=null,cycleKey='',cycleSeq=0,merged=true,cycleItems=[];
const windowTitle=m=>m===10080?'每周额度':windowName(m);
function chooseCycle(m,r){
 if(cycleResult?.options.some(o=>o.active&&o.minutes===m&&o.reset===r))r=0;
 chosenMinutes=m;chosenReset=r;cycleKey='';cycleResult=null;renderCycle()
}
function nearWindow(x){return x.active?'当前周期':x.end<x.reset?'提前切换':x.end*1000>Date.now()?'最近记录':'历史周期'}
function windowDates(x){return stamp(x.start*1000,true).slice(0,-3)+' 至 '+stamp(x.end*1000,true).slice(0,-3)}
function selectors(c){
 let all=cycleResult.options,types=[...new Set(all.map(o=>o.minutes))].sort((a,b)=>b-a),options=all.filter(o=>o.minutes===c.minutes);
 let idx=options.findIndex(o=>o.reset===c.reset);
 let html=types.map(m=>'<option value="'+m+'">'+windowTitle(m)+'</option>').join('');
 if($('#bucket').innerHTML!==html)$('#bucket').innerHTML=html;
 $('#bucket').value=c.minutes;
 html=options.map(o=>'<option value="'+o.reset+'">'+(o.active?'本期 · ':'')+windowDates(o)+'</option>').join('');
 if($('#cycleSelect').innerHTML!==html)$('#cycleSelect').innerHTML=html;
 $('#cycleSelect').value=c.reset;
 $('#older').disabled=idx+1>=options.length;$('#newer').disabled=idx<=0;
 $('#older').onclick=()=>chooseCycle(c.minutes,options[idx+1].reset);
 $('#newer').onclick=()=>chooseCycle(c.minutes,options[idx-1].reset);
 $('#bucket').onchange=e=>chooseCycle(+e.target.value,0);
 $('#cycleSelect').onchange=e=>chooseCycle(c.minutes,+e.target.value);
 $('#current').onclick=()=>chooseCycle(0,0)
}
function cycleName(s){
 let key=merged?s.meta[1]:s.id;
 return (names&&(merged?s.meta[2]:s.meta[0]))||(s.values[7]&&!merged?'子代理 ':'会话 ')+'#'+key.slice(-8).toUpperCase()
}
function sumCycle(){
 let groups=new Map();
 for(let s of cycleResult.sessions){
 let id=merged?s.meta[1]:s.id;
 if(!groups.has(id))groups.set(id,{id,label:cycleName(s),subs:0,v:[0,0,0,0,0,0]});
 let g=groups.get(id);if(s.id!==s.meta[1])g.subs++;
 for(let j=0;j<6;j++)g.v[j]+=s.values[j]
 }
 return [...groups.values()].sort((a,b)=>b.v[4]-a.v[4])
}
function estimate(v){
 if(v==null)return '—';
 if(v===0)return '0';
 return '约 '+fmt(Number(v.toPrecision(3)))
}
function renderCycle(){
 if(tab!=='periods')return;
 if(!cycleResult){
 $('#cycleStats').innerHTML='';$('#cycleCount').textContent='';$('#cycleTable').innerHTML=empty('正在汇总周期…');$('#cycleExplain').innerHTML='';$('#export').disabled=true;loadCycle();return
 }
 let c=cycleResult.selected;
 if(!c){$('#cycleTable').innerHTML=empty('还没有可用的官方额度快照');$('#export').disabled=true;return}
 selectors(c);
 let items=cycleItems=sumCycle(),sum=items.reduce((a,g)=>a+g.v[4],0),calls=items.reduce((a,g)=>a+g.v[5],0),u=c.used;
 const complete=!partial()&&!statusData.progress.errors;
 let usable=complete&&c.initial<=5&&u>=5&&sum>0&&c.initial<u;
 let cap=usable?sum*100/u:null,remaining=usable?Math.max(0,cap-sum):null;
 let stat=(title,note,v,isEstimate=false)=>'<div class="stat"><span>'+title+(isEstimate?'<em>估算</em>':'')+'</span><b>'+v+'</b><small>'+note+'</small></div>';
 $('#cycleStats').innerHTML=stat('已用 Token','本机 · '+fmt(calls)+' 次调用',fmt(sum))+stat('满额 Token','按本期使用结构折算',estimate(cap),true)+stat(c.active?'剩余 Token':'末次剩余 Token',c.active?'按相同用法推算':'按末次观测折算',estimate(remaining),true)+
 '<div class="stat"><span>官方已用比例</span><b>'+fmt(u)+'%</b><div class="consumed"><i style="width:'+u+'%"></i></div><small>'+nearWindow(c)+' · 剩余 '+fmt(Number((100-u).toFixed(2)))+'%</small></div>';
 let explanation=usable?'满额估算 = 本机已用 '+fmt(sum)+' ÷ 官方已用 '+fmt(u)+'%。模型、缓存、速度和其他设备用量都会影响结果。':'已用不足 5%、起始记录不全或正在索引时，暂不估算。';
 $('#cycleExplain').innerHTML=(c.transition?'<div class="resetNote">'+resetLine(c.transition)+(c.transition.early?' 上一期原定 '+stamp(c.transition.previousReset*1000,true).slice(0,-3)+' 重置。':'')+'</div>':'')+'<b>官方未给出固定 Token 上限。</b> '+explanation+'<br>额度快照 '+stamp(c.last*1000,true)+'。'+(c.end<c.reset?'本期提前切换，按下一期起点截断，避免重复计数。':'同类额度按重置周期统计，不与其他窗口相加。');
 $('#cycleCount').textContent=fmt(items.length)+' 个会话';
 $('#merged').classList.toggle('selected',merged);$('#separate').classList.toggle('selected',!merged);
 const tr=items.map((g,i)=>{
 let [inp,cached,out,r,total,n]=g.v;
 let share=pct(total,sum);
 return '<tr><td class="left"><button class="jump" data-period-row="'+i+'" title="'+esc(g.label)+'">'+esc(g.label)+'</button>'+(merged&&g.subs?'<span class="tag">含 '+g.subs+' 个子代理</span>':'')+'</td><td class="num">'+fmt(total)+'</td><td><div class="partShare"><div><i style="width:'+share+'"></i></div><span>'+share+'</span></div></td>'+[n,inp,cached,out,r].map(v=>'<td>'+fmt(v)+'</td>').join('')+'</tr>'
 }).join('');
 let sums=[0,1,2,3].map(i=>items.reduce((a,g)=>a+g.v[i],0));
 $('#cycleTable').innerHTML=items.length?'<table><thead><tr><th class="left">会话名称</th><th>已用 Token</th><th>占本机用量</th><th>调用次数</th><th>输入总计</th><th>其中缓存</th><th>输出总计</th><th>其中推理</th></tr></thead><tbody>'+tr+'</tbody><tfoot><tr><td class="left">本期合计</td><td>'+fmt(sum)+'</td><td>100%</td>'+[calls,...sums].map(v=>'<td>'+fmt(v)+'</td>').join('')+'</tr></tfoot></table>':empty('本机在这一期没有可拆分的调用记录');
 exportHeader=['周期开始','统计截止边界','窗口分钟','官方末次已用比例','满额 Token 估算（约）','末次剩余 Token 估算（约）','会话名称','会话编号','合并子代理','子代理数','调用数','占本机 Token 比例',...valHeads];
 exportRows=items.map(g=>{let [i,k,o,r,t,n]=g.v;return [stamp(c.start*1000,true),stamp(c.end*1000,true),c.minutes,u+'%',cap==null?'':Number(cap.toPrecision(3)),remaining==null?'':Number(remaining.toPrecision(3)),g.label,g.id,merged?'是':'否',g.subs,n,pct(t,sum),i,k,i-k,o,r,o-r,t]});
 $('#export').disabled=!items.length||!complete
}
async function loadCycle(){
 if(!statusData?.version||tab!=='periods')return;
 let key=[statusData.server,statusData.version,statusData.quota.timestamp,statusData.quota.windows.map(w=>w.reset+':'+w.used),partial(),chosenMinutes,chosenReset,names].join('|');
 if(key===cycleKey)return;
 cycleKey=key;let seq=++cycleSeq;
 try{
 let data=await api('periods?minutes='+chosenMinutes+'&reset='+chosenReset+'&names='+(names?1:0));
 if(seq!==cycleSeq||key!==cycleKey)return;
 cycleResult=data;renderCycle()
 }catch(e){cycleKey='';if(tab==='periods')$('#cycleTable').innerHTML=empty('暂时未能读取周期，正在重试…')}
}
$('#merged').onclick=()=>{merged=true;renderCycle()};
$('#separate').onclick=()=>{merged=false;renderCycle()};
$('#cycleTable').onclick=e=>{
 let b=e.target.closest('[data-period-row]');if(!b)return;
 let item=cycleItems[+b.dataset.periodRow],c=cycleResult.selected;
 clearFilter();withChildren=merged;sessionFilter=item.id;
 cut=c.start*1000;until=c.end*1000;range=-2;from=ymd(new Date(cut));to=ymd(new Date(Math.min(Date.now(),until-1)));
 rows=[];kind='calls';switchTab('detail');reload()
};
waves();privacy();dates();draw();
GlobalRank.setup();
if(location.hash==='#periods')switchTab('periods');
if(location.hash==='#global')switchTab('global');
poll();

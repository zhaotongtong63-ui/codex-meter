'use strict';
// The client reads the local service exclusively. Comparisons never join a public leaderboard.
const GlobalRank=(()=>{
 const clients={any:'全部 AI 工具',claude:'Claude Code',codex:'Codex',cursor:'Cursor',gemini:'Gemini CLI',opencode:'OpenCode',copilot:'GitHub Copilot',openclaw:'OpenClaw',hermes:'Hermes Agent',antigravity:'Antigravity',grok:'Grok',kimi:'Kimi',qwen:'Qwen',amp:'Amp',qoder:'Qoder',workbuddy:'WorkBuddy',kilo:'Kilo',droid:'Droid'};
 const periods={people:{day:'今日',week:'近 7 天',month:'本月',all:'累计'},agents:{week:'近 7 天',month:'近 30 天',all:'累计'},models:{day:'近 24 小时',week:'近 7 天',month:'近 30 天'},apps:{day:'日榜',week:'周榜',month:'月榜'}};
 const titles={people:'公开用户',agents:'AI 工具',models:'模型',apps:'应用'};
 const PAGE=20;
 let view='people',span='week',client='any',generation=0,cur=0,search='',res=null,fetching=false,active=false,next=0,refreshTimer,signature='',pin=false;
 let place=null,canCompare=false,tokens=0,allRows=[],filtered=[];
 const link=(url,label)=>'<a href="'+esc(url)+'" target="_blank" rel="noreferrer noopener">'+esc(label)+' ↗</a>';
 function source(){
  let url='https://tokscale.ai/leaderboard';
  if(view==='agents')return url+'?view=agents&sort=tokens'+(span==='month'?'':'&period='+(span==='week'?'7d':'all'));
  if(view==='people'){
   let date=res?.board?.end||new Date().toISOString().slice(0,10);
   return url+'?sortBy=tokens&period='+(span==='day'?'custom&from='+date+'&to='+date:span)+(client==='any'?'':'&search=client%3A'+client)
  }
  return 'https://openrouter.ai/'+(view==='models'?'rankings':'apps')
 }
 function header(){
  $$('#boardType button').forEach(b=>b.classList.toggle('selected',b.dataset.view===view));
  $('#clientBox').hidden=view!=='people';
  $('#boardDates').innerHTML=Object.entries(periods[view]).map(([id,name])=>'<button data-span="'+id+'" class="'+(id===span?'selected':'')+'">'+name+'</button>').join('');
  $('#boardName').textContent=titles[view]+'排名';
  $('#boardSearch').placeholder='搜索'+titles[view]+(view==='models'?'或厂商':'');
 }
 function setup(){
  $('#boardClient').innerHTML=Object.entries(clients).map(([id,n])=>'<option value="'+id+'">'+esc(n)+'</option>').join('');
  $('#boardClient').onchange=e=>{client=e.target.value;activate()};
  $$('#boardType button').forEach(b=>b.onclick=()=>{view=b.dataset.view;if(!periods[view][span])span='week';activate()});
  $('#boardDates').onclick=e=>{let b=e.target.closest('button[data-span]');if(!b)return;span=b.dataset.span;activate()};
  $('#boardSearch').oninput=e=>{search=e.target.value.trim().toLowerCase();cur=0;pin=false;table()};
  $('#myPlace').onclick=()=>{pin=!pin;cur=0;$('#boardSearch').value=search='';table();if(pin)$('#boardRows .mine')?.scrollIntoView({block:'center'});else $('.boardList').scrollIntoView({block:'start'})};
  $('#boardPages').onclick=e=>{let n=e.target.closest('[data-goto]');if(n&&!n.disabled){cur=+n.dataset.goto;pin=false;table();$('.boardList').scrollIntoView({block:'start'})}};
  $('#boardRows').onclick=e=>{let b=e.target.closest('[data-tool]');if(!b)return;client=b.dataset.tool;$('#boardClient').value=client;view='people';if(span==='month'){span='week';notify('个人榜按自然月统计，已切到近 7 天')};activate();window.scrollTo(0,0)};
  $('#boardNotice').onclick=e=>{if(e.target.closest('button'))refresh()}
 }
 function reset(){
  cur=0;pin=false;search='';$('#boardSearch').value='';$('#boardSearch').disabled=true;$('#boardCount').textContent='';
  $('#myPlace').hidden=true;$('#boardStats').innerHTML='';
  $('#boardScope').innerHTML='';$('#boardPages').innerHTML='';$('#boardNotes').innerHTML='';
  $('#boardRows').innerHTML=empty('正在读取公开榜单…');$('#boardNotice').hidden=true;
  allRows=[];place=null;canCompare=false;exportRows=[];exportHeader=[];$('#export').disabled=true
 }
 function activate(){
  generation++;active=true;fetching=false;res=null;signature='';clearTimeout(refreshTimer);reset();header();request()
 }
 function enter(){if(!active)activate();else if(res?.board)render()}
 function leave(){generation++;active=false;fetching=false;clearTimeout(refreshTimer)}
 function tick(){
  if(active&&Date.now()>=next&&!fetching)request();if(active&&res){$('#live span').textContent=res.loading?'榜单更新中':res.error?'更新受限':'公开快照';$('#refresh').classList.toggle('spin',res.loading);$('#foot').textContent=res.fetched?'榜单读取 '+stamp(res.fetched*1000,true):'正在连接榜单来源'}
 }
 function refresh(){
  if(!active||fetching||res?.loading)return notify('榜单正在更新');
  request(true)
 }
 function notice(text,retry=false){
  const e=$('#boardNotice');e.hidden=!text;e.innerHTML='<span>'+esc(text)+'</span>'+(retry?'<button>重试</button>':'')
 }
 async function request(force=false){
  if(!active||fetching||tab!=='global')return;
  let token=generation;fetching=true;
  const params=new URLSearchParams({view,span,client:view==='people'?client:'any'});
  if(force)params.set('force','1');
  try{
   let r=await api('board?'+params);
   if(token!==generation||!active)return;
   res=r;let b=r.board;
   if(r.error)notice(r.error+(b?' 当前显示上次读取的数据。':''),true);
   else if(r.loading)notice('正在更新'+titles[view]+'榜'+(r.progress?'，已读取 '+r.progress[0]+' / '+r.progress[1]+' 页':'…')+(r.outdated&&b?'　暂时显示上次数据。':''));
   else if(b&&!b.complete)notice('源站名单有变化或后续分页未返回，暂时显示已核对的前 '+fmt(b.rows.length)+' 名。',true);
   else notice('');
   const key=[r.fetched,b?.rows.length,b?.end,r.local,r.loading,partial(),statusData?.problem].join('|');
   if(b&&signature!==key){signature=key;render()}
   if(!b&&!r.loading)$('#boardRows').innerHTML=empty('暂时没有可用榜单');
   if(force&&!r.loading&&!r.error)notify('已显示最近一次公开快照');
   next=Date.now()+(r.loading?950:r.error?90000:view==='people'?8000:60000);
   if(r.loading){clearTimeout(refreshTimer);refreshTimer=setTimeout(()=>{if(token===generation)tick()},1050)}
  }catch(e){
   if(token!==generation)return;
   notice('未能读取全球榜单，请检查本地服务。',true);
   if(!res?.board)$('#boardRows').innerHTML=empty('榜单暂不可用');
   next=Date.now()+15000
  }finally{if(token===generation)fetching=false}
 }
 function unit(n){
  if(n>=1e12)return +(n/1e12).toFixed(2)+' 万亿';
  if(n>=1e8)return +(n/1e8).toFixed(2)+' 亿';
  if(n>=1e4)return +(n/1e4).toFixed(2)+' 万';
  return fmt(n)
 }
 function card(title,value,note){
  return '<div class="boardStat"><span>'+esc(title)+'</span><strong title="'+esc(value)+'">'+esc(value)+'</strong><small title="'+esc(note)+'">'+esc(note)+'</small></div>'
 }
 function render(){
  let b=res.board,r=b.rows,n=b.count,leader=r[0],people=view==='people';
  allRows=r;
  tokens=res.local??0;
  canCompare=people&&res.local!=null&&tokens>0&&!!r.length&&!partial()&&!statusData?.problem&&!statusData?.progress?.errors;
  let ahead=canCompare?r.filter(v=>v.tokens>tokens).length:0;
  place=canCompare&&(ahead<r.length||b.complete)?ahead+1:null;
  let at=b.start?b.start+' 至 '+b.end:b.end?'截至 '+b.end:b.asof?'数据截至 '+b.asof:periods[view][span];
  let summary='';
  if(people&&(client==='any'||client==='codex')){
   let pos=place?'第 '+fmt(place)+' 位':canCompare?'第 '+fmt(r.length)+' 位后':'—';
   summary=card('本机参考位置',pos,place?fmt(ahead)+' 个公开账户用量更高':'等候完整对比数据')+
     card('本机 Codex 用量',fmt(res.local),'仅本机计量 · Token')+
     card('公开账户',fmt(n),clients[client])+
     card('榜首用量',leader?unit(leader.tokens):'—',leader?'@'+leader.name:'暂无数据')
  }else{
   let sum=r.reduce((a,v)=>a+v.tokens,0),approx=r.some(v=>v.approx)?'约 ':'';
   summary=card('榜首用量',leader?(leader.approx?'约 ':'')+unit(leader.tokens):'—',leader?(people?'@':'')+leader.name:'暂无数据')+
    card(people?'公开账户':'上榜'+titles[view],fmt(n),people?clients[client]:periods[view][span])+
    card('榜内 Token 合计',approx+unit(sum),'仅已载入的 '+r.length+' 项')+
    card('第一名占榜内用量',approx+pct(leader?.tokens||0,sum),'按已载入记录计算')
  }
  $('#boardStats').innerHTML=summary;
  const isTok=people||view==='agents',src=isTok?'Tokscale':'OpenRouter';
  let text=people?(client==='any'?'公开账户合并多款 AI 工具。本机仅用 Codex 记录作对比，不上传、不参与排榜。':client==='codex'?'仅对比公开账户中的 Codex 用量。本机未提交数据，参考位置仅供比较。':'公开账户按工具标识「'+client+'」筛选。只比较相应工具的用量。'):view==='agents'?'按公开账户提交的各工具 Token 总量排序。同一账户可使用多款工具。':view==='models'?'统计 OpenRouter 公开路由的模型用量，区分不同模型版本。':'按通过 OpenRouter 且允许公开统计的应用用量排序。';
  if(people&&client!=='any'&&client!=='codex')text+=' 筛选使用名称匹配，可能包含相关版本。';
  $('#boardScope').innerHTML='<span>'+esc(text)+'</span><span>'+link(source(),src)+' · '+esc(at)+(isTok?' UTC':'')+' · '+stamp(res.fetched*1000)+' 读取</span>';

  let more=people?'个人榜覆盖自愿公开用量的账户。按 UTC 日对齐，同量并列。参考位置等于用量严格高于本机的公开账户数加一，未覆盖所有 AI 用户。多设备、采集范围和提交时间不同会影响比较。':'每项只在当前榜单内比较，工具榜、模型榜和应用榜的用量不能相加。';
  $('#boardNotes').innerHTML=esc(more)+' '+(isTok?link('https://tokscale.ai/methodology','Tokscale 统计方法'):'数据来自 '+link(source(),'OpenRouter')+'，按 '+link('https://creativecommons.org/licenses/by/4.0/','CC BY 4.0')+' 许可整理与排序。'+(view==='models'?'「约」表示原榜只提供缩写数值。星号表示部分自带密钥流量有统计上限。':''))+' 公开榜单约每 10 分钟检查更新。';
  $('#boardSearch').disabled=!r.length;
  $('#boardCount').textContent=(view==='agents'&&b.truncated?'公开前 ':'')+fmt(n)+(people?' 个账户':' 项');
  if(!place)pin=false;
  table()
 }
 function row(v){
  let me=v.mine,people=view==='people',item=people?(me?'本机 Codex':'@'+v.name):v.name;
  let badge=me?'<span class="tag">仅本地</span>':'';
  let author=view==='models'?'<td class="left">'+esc(v.author)+'</td>':'';
  let end=view==='models'?v.change||'—':view==='agents'?fmt(v.users):view==='apps'?fmt(v.requests):me?'—':(v.tokens===0||!tokens||!canCompare?'—':(v.tokens/tokens<0.01?'&lt; 0.01':fmt(+(v.tokens/tokens).toFixed(2)))+' 倍');
  let name=view==='agents'&&Object.hasOwn(clients,v.author)?'<button class="boardJump" data-tool="'+esc(v.author)+'" title="查看该工具的个人榜">'+esc(item)+icon('right',13)+'</button>':esc(item);
  return '<tr class="'+(me?'mine':'')+'"><td class="left"><span class="pos p'+(me?'me':v.rank)+'">'+(me?'参考 '+place:fmt(v.rank))+'</span></td><td class="left"><bdi>'+name+'</bdi>'+badge+'</td>'+author+
   '<td class="volume"><div><i style="width:'+Math.min(100,100*v.tokens/Math.max(1,allRows[0].tokens))+'%"></i></div></td><td class="num">'+(v.approx?'约 ':'')+fmt(v.tokens)+'</td>'+
   (people&&!canCompare?'':'<td>'+end+'</td>')+'</tr>'
 }
 function table(){
  if(!res?.board||tab!=='global')return;
  filtered=allRows.filter(v=>!search||(v.name+' '+(v.author||'')).toLowerCase().includes(search.replace(/^@/,'')));
  let people=view==='people',col=people?'相当于本机':view==='agents'?'活跃账户':view==='apps'?'请求次数':'用量变化';
  let pages=Math.max(1,Math.ceil(filtered.length/PAGE));
  if(pin&&place)cur=Math.min(pages-1,Math.floor((place-1)/PAGE));
  cur=Math.min(pages-1,Math.max(0,cur));
  let list=filtered.slice(cur*PAGE,cur*PAGE+PAGE);
  if(!search&&place&&cur===Math.min(pages-1,Math.floor((place-1)/PAGE)))list.splice(place-1-cur*PAGE,0,{mine:true,rank:place,name:'本机',tokens});
  $('#myPlace').hidden=!place;
  $('#myPlace').textContent=pin?'回到榜首':'定位我的用量';
  $('#boardRows').innerHTML=list.length?'<table><thead><tr><th class="left">排名</th><th class="left">'+titles[view]+'</th>'+(view==='models'?'<th class="left">开发者</th>':'')+'<th class="left volume">与榜首相比</th><th>消耗 Token</th>'+(people&&!canCompare?'':'<th>'+col+'</th>')+'</tr></thead><tbody>'+list.map(row).join('')+'</tbody></table>':empty(search?'没有匹配的记录':'该时段没有公开记录');
  $('#boardPages').innerHTML='<span>共 '+fmt(filtered.length)+' 条 · 第 '+(cur+1)+' / '+pages+' 页</span><div class="controls">'+[['首页',0],['上一页',cur-1],['下一页',cur+1],['末页',pages-1]].map(([l,n])=>'<button class="outline" data-goto="'+n+'" '+(n<0||n===cur||n>=pages?'disabled':'')+'>'+l+'</button>').join('')+'</div>';
  const b=res.board;
  exportHeader=['名次',titles[view],'Token','数值精度','工具标识或模型开发者','请求数','活跃账户','变化','时间范围','来源','读取时间','授权说明'];
  exportRows=filtered.map(v=>[v.rank,v.name,v.tokens,v.approx?'约数':'整数',v.author||(people?clients[client]:''),v.requests??'',v.users??'',v.change||'',b.start?b.start+' - '+b.end+' UTC':periods[view][span],source(),stamp(res.fetched*1000,true),people||view==='agents'?'Tokscale 公开样本':'OpenRouter CC BY 4.0 · 整理排序']);
  $('#export').disabled=!filtered.length||res.loading;
 }
 function fileName(){return '全球'+titles[view]+'榜-'+(view==='people'?clients[client]+'-':'')+periods[view][span]}
 return {setup,enter,leave,tick,refresh,fileName}
})();

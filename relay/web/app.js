'use strict';
const $ = s=>document.querySelector(s);
const esc = s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const NAV=[['chat','对话','chat'],['schedule','日程','cal'],['inbox','收件箱','tray'],['ideas','提议','ideas'],['team','团队','team'],['memory','记忆','memory']];
const AG={dsh:['DS','#4F46E5','本机 CLI · DeepSeek','任务拆解与文本处理'],devin:['Dv','#0F766E','本机 CLI · Devin','工程分析与代码草案'],gpt:['G','#10A37F','OpenAI API','推理与写作'],grok:['Gk','#27272A','xAI API','信息分析与归纳'],cc:['CC','#C25E2E','本机 CLI · Anthropic','代码审阅与解释'],local:['L','#71717A','Ollama · 本机推理','不出设备的文本处理'],team:['R','#1E1E1C','Relay','汇总交付']};
const STAGE={approval:'待批准',blocked:'待接入',queued:'排队中',working:'进行中',done:'已完成',failed:'需处理',cancelled:'已取消',collecting:'等待成员'};
AG.action=['M','#1E1E1C','本机通道','一次性审批'];
const OUTCOME={'需要你':'need','告诉了你':'told','你已回答':'told','进简报':'digest','没说':'silent','只记一下':'log','自动处理':'auto','等整理':'wait'};
const EXIT={send:'发送',digest:'并入简报',silent:'静默'};
const byId=(table,id)=>D[table].find(r=>r.id===Number(id));
const need=t=>['approval','blocked','failed'].includes(t.stage);
const working=()=>D.tickets.filter(t=>['working','queued'].includes(t.stage));
const tile=(a,lg=false)=>`<span class="tile ${lg?'lg':''}" style="--c:${AG[a][1]}">${AG[a][0]}</span>`;
const stamp=s=>new Date(s*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
const empty=s=>`<div class="empty">${s}</div>`;
const menu=()=>`<button class="menu-btn menu-inline" data-menu aria-label="打开导航">${ico('menu')}</button>`;
const S={persona:{name:'Mori',theme:'ink'}};
let D, view=NAV.some(n=>n[0]===location.hash.slice(1))?location.hash.slice(1):'chat', draft='', replyTo=null, busy=false, modal=null, returnFocus=null;
let attachment=null;
let group='external',filter='',memTab='rules',kernel=false,kTab='inbox',side=false,online=false,snapshot='',serial=0,minute=-1,search='',etag='';
const pendingIds=new Map(), visibleIds=new Set();
const receiptObserver=new IntersectionObserver(entries=>{
  for(const e of entries) if(e.isIntersecting && !document.hidden && !modal && view==='chat') visibleIds.add(+e.target.dataset.receipt);
  flushReceipts();
});
let receiptTimer;
function flushReceipts(){
  clearTimeout(receiptTimer); receiptTimer=setTimeout(async()=>{
    if(!D||document.hidden||modal||view!=='chat')return;
    const ids=Array.from(visibleIds).slice(0,500);if(!ids.length)return;
    try{await api('displayed',{ids});ids.forEach(i=>visibleIds.delete(i))}catch{/* Retry on the next visible render. */}
  },250);
}
function mascotState(){return D?.tickets.some(need)?'need':busy?'listen':D&&working().length?'busy':'sleep'}
function avatar(size,orbit=false){
  const ws=orbit?working().slice(0,5):[];
  return `<span class="avatar-wrap" style="width:${size}px;height:${size}px">${ws.length?`<span class="orbit">${ws.map((t,i)=>`<i style="--a:${360*i/ws.length}deg;--r:${size/2+4}px;--c:${AG[t.agent][1]}"></i>`).join('')}</span>`:''}${mascot(size)}</span>`;
}
function toast(s){$('#toast').textContent=s;$('#toast').classList.add('show');clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('#toast').classList.remove('show'),3800)}
async function api(path,data){
  const res=await fetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Relay-Session':D.session},body:JSON.stringify(data)});
  if(!res.ok){const error=await res.json();throw new Error(error.error||`HTTP ${res.status}`)}
}
async function act(path,data,after){
  if(busy)return;busy=true;
  const sig=path+JSON.stringify(data), id=pendingIds.get(sig)||crypto.randomUUID();pendingIds.set(sig,id);
  try{
    await api(path,{...data,request_id:id});
    pendingIds.delete(sig);if(after)after();await refresh(true);
  }catch(e){toast(e.message==='Failed to fetch'?'没有收到保存回执。可原样重试，不会重复提交。':e.message)}
  finally{busy=false;if(D&&view==='chat')paintMain()}
}
async function refresh(force=false){
  const seq=++serial;
  try{
    const res=await fetch('/api/state',{headers:!force&&online&&etag?{'If-None-Match':etag}:{}});
    if(res.status===304){const m=Math.floor(Date.now()/60000);if(view==='schedule'&&m!==minute){minute=m;paintMain()}return}
    if(!res.ok)throw Error();
    const raw=await res.text();if(seq<serial)return;
    const changed=snapshot!==raw||!online;
    online=true;$('#offline').hidden=true;
    const m=Math.floor(Date.now()/60000);
    if(changed||force||minute!==m&&view==='schedule'){
      etag=res.headers.get('etag');snapshot=raw;D=JSON.parse(raw);S.persona=D.settings;document.title='Relay · '+D.settings.name;
      render();minute=m;
    }
  }catch{if(seq===serial){online=false;$('#offline').hidden=false;if(D)paintSide()}}
}
function paintSide(){
  const node=$('#side');node.classList.toggle('open',side);
  node.innerHTML=`<div class="brand">Relay <span>Super Agent</span></div>
    <button class="me" data-open="persona">${avatar(34)}<div><b>${esc(D.settings.name)}</b><span>${esc(D.settings.handle)}</span></div><span class="star">定制</span></button>
    <nav class="nav">${NAV.map(([k,l,i])=>{const n=k==='inbox'?D.tickets.filter(need).length:k==='ideas'?D.ideas.filter(i=>i.status==='open').length:0;
      return `<button data-nav="${k}" ${k===view?'aria-current="page"':''}>${ico(i)}${l}${n?`<span class="count ${k==='inbox'?'hot':''}">${n}</span>`:''}</button>`}).join('')}</nav>
    <div class="grow"></div><button class="kswitch" data-kernel role="switch" aria-checked="${kernel}"><div><b>内核视图</b><span>查看事件、决定和送达记录</span></div><span class="switch"></span></button>
    <div class="foot ${online?'':'off'}"><i></i>${online?'本机内核在线':'连接已断开'} · 私人工作区</div>`;
}
function statusLine(){
  const n=D.tickets.filter(need).length,w=working();
  return `<button class="status" data-open="activity"><span class="nm">${esc(D.settings.name)}</span><span class="txt">${busy?'正在接办':n?`${n} 件事在等你拍板`:w.length?`${w.length} 件事正在处理`:'在打盹，有事会醒'}</span>${ico('chev')}</button>`;
}
function chat(){
  const messages=[...D.inbox.filter(e=>e.kind.startsWith('user.')).map(e=>({user:true,body:e.body,time:e.created,order:e.id,sub:0})),
    ...D.outbox.filter(o=>o.exit==='send'&&o.published).map(o=>({...o,time:o.published,order:o.event,sub:o.id}))].sort((a,b)=>a.time-b.time||a.order-b.order||a.sub-b.sub);
  let prev=0;
  const stream=messages.map(m=>{
    const divider=m.time-prev>1200?`<div class="divider">${stamp(m.time)}</div>`:'';prev=m.time;
    if(m.user){const file=D.attachments.find(a=>a.event===m.order);return divider+`<div class="msg user">${file?`<span class="tag">附件 · ${esc(file.name)}</span>`:''}<div class="bubble">${esc(m.body)}</div></div>`}
    const t=m.ticket&&byId('tickets',m.ticket),e=byId('inbox',m.event);
    const approval=e.outcome==='需要你'&&t&&need(t);
    return divider+`<div class="grp"><div class="av">${avatar(28)}</div><div class="msgs"><div class="msg ${m.active?'proactive':''}" ${!m.displayed?`data-receipt="${m.id}"`:''}>
      ${m.purpose==='result'&&t?`<span class="kick">${esc(D.agents[t.agent]?.name||(t.agent==='action'?'本机通道':'团队'))} · 任务回报</span>`:''}
      <div class="bubble">${esc(m.body)}</div>
      ${t?`<button class="hand" data-ticket="${t.id}">${tile(t.agent)}${approval?'查看并决定':STAGE[t.stage]} <span class="tid">T-${t.id}</span>${ico('chev')}</button>`:''}
      ${m.promise?`<button class="hand" data-follow="${m.promise}">${ico('cal')} 查看已登记的跟进</button>`:''}
      <div class="meta"><span>${m.displayed?'客户端已显示':'已发布'}</span><button data-event="${m.event}">为什么收到这条</button></div>
    </div></div></div>`;
  }).join('');
  const hero=`<div class="welcome"><div class="date">${new Date().toLocaleDateString('zh-CN',{month:'long',day:'numeric',weekday:'long'})}</div>
    <h1>有什么事，交给我。</h1><p>记住偏好，到点提醒，或找一位成员一起做。</p><div class="start">
    <button class="btn" data-open="newfollow">${ico('clock')} 添加跟进</button><button class="btn" data-open="memory">${ico('memory')} 记住一件事</button><button class="btn" data-nav="team">${ico('team')} 看看团队</button></div></div>`;
  return `<header class="head">${menu()}<button data-open="persona" aria-label="定制助理">${avatar(54,true)}</button>${statusLine()}</header>
    <div class="scroll" id="scroll"><div class="col chat-col">${stream||hero}</div></div><div class="compose"><div class="col">
    ${replyTo?`<div class="chips"><button class="chip" data-unreply>续办 T-${replyTo} · 取消</button></div>`:
    `<div class="chips"><button class="chip" data-fill="我的日程">我的日程</button><button class="chip" data-open="newfollow">添加跟进</button><button class="chip" data-fill="记住：">记住偏好</button><button class="chip" data-open="action">对外办理</button></div>`}
    ${attachment?`<div class="chips"><button class="chip" data-detach>附件 · ${esc(attachment.name)} ×</button></div>`:''}
    <form id="chatForm" class="box"><input id="attachFile" type="file" hidden><button class="ib" type="button" data-attach aria-label="附加文本文件" title="附加文本文件，最多 32 KB">${ico('plus')}</button><div class="mention"><button class="ib" type="button" data-open="mention" aria-label="指定成员">${ico('at')}</button></div>
    <textarea id="input" rows="1" maxlength="12000" aria-label="消息" placeholder="跟 ${esc(D.settings.name)} 说件事，或者直接交办任务…">${esc(draft)}</textarea>
    <button class="ib send" id="send" aria-label="发送" ${!draft.trim()||busy?'disabled':''}>${ico('up')}</button></form></div></div>`;
}
function page(title,sub,body){return `<div class="page"><div class="col">${menu()}<h1>${title}</h1><p class="sub">${sub}</p>${body}</div></div>`}
function ticketBtn(t){return `<button class="act flat-item" data-ticket="${t.id}">${tile(t.agent)}<div class="t"><b>${esc(t.title)}</b><div class="d">T-${t.id} · ${STAGE[t.stage]}</div></div>${ico('chev')}</button>`}
function inbox(){
  const all=D.inbox.slice().reverse(),ext=all.filter(e=>!e.kind.startsWith('user.')&&!e.kind.startsWith('task.')&&e.kind!=='timer.fire');
  const seen=new Map(),reports=[];
  for(const e of all.filter(e=>e.kind.startsWith('task.'))){
    if(e.kind==='task.progress'&&seen.has(e.ticket)){seen.get(e.ticket).more++;continue}
    const row={...e,more:0};if(e.kind==='task.progress')seen.set(e.ticket,row);reports.push(row);
  }
  const list=group==='external'?ext:reports,choices=[...new Set(list.map(e=>e.outcome))],today=ext.filter(e=>e.created*1000>=+dayStart(new Date()));
  return page('收件箱',`${esc(D.settings.name)} 收到的每件事，以及它是怎么处理的。不同意就点一下。`,
    `<div class="sumline">今天收到 <b>${today.length}</b> 件 · 告诉了你 ${today.filter(e=>e.outcome==='告诉了你').length} 件 · 进简报 ${today.filter(e=>e.outcome==='进简报').length} 件 · <button data-open="prefs">主动打扰 ${D.used} / ${D.settings.limit} ${ico('chev')}</button></div>
     <div class="tabs"><button data-group="external" aria-selected="${group==='external'}">外部来信 · ${ext.length}</button><button data-group="reports" aria-selected="${group==='reports'}">成员回报 · ${reports.length}</button></div>
     <div class="filters">${['',...choices].map(k=>`<button data-filter="${k}" aria-pressed="${filter===k}">${k||'全部'}</button>`).join('')}</div><div class="list">
     ${list.filter(e=>!filter||e.outcome===filter).map(e=>`<div class="ibx"><span class="src">${ico(e.ticket?'team':'tray')}</span><div><button class="ibx-t flat-item" data-event="${e.id}">${esc(e.body.slice(0,180))}</button>
     <div class="ibx-m">${esc(e.source.replace(/^source:/,''))} · ${stamp(e.created)} ${e.more?`· 合并 ${e.more} 条较早进度`:''}</div>
     <div class="ibx-r"><span class="oc ${OUTCOME[e.outcome]||''}">${esc(e.outcome)}</span>${esc(e.reason)}</div></div><div class="ibx-a">
     ${e.ticket?`<button class="btn sm" data-ticket="${e.ticket}">${e.outcome==='需要你'?'查看并决定':'来龙去脉'}</button>`:e.source.startsWith('source:')?e.status==='pending'?`<button class="btn sm" data-process="${e.id}">现在整理</button>`:
     `<button class="btn sm" data-fb="${e.id}" data-choice="${e.outcome==='告诉了你'?'less':'more'}">${e.feedback?'已记录反馈':e.outcome==='告诉了你'?'少打扰我':'该告诉我'}</button>`:''}</div></div>`).join('')||
     empty(group==='external'?'还没有来信。接入邮件、日历或 IM 后，它们会出现在这里。':'还没有成员回报。交办任务后，可以在这里追踪。')}</div>
     <p class="note"><button class="btn sm" data-open="sources">如何接入事件源</button></p>`);
}
function ideas(){
  return page('提议','根据你的实际反馈提出，不会替你擅自开启自动提醒。',D.ideas.length?`<div class="ideas">${D.ideas.slice().reverse().map(i=>`<div class="idea ${i.status!=='open'?'taken':''}"><span class="from">来自收件箱反馈</span><b>${esc(i.title)}</b><p>${esc(i.reason)}</p>
    ${i.status==='open'?`<div class="actions"><button class="btn pri sm" data-idea="${i.id}" data-choice="accept">启用规则</button><button class="btn sm" data-idea="${i.id}" data-choice="dismiss">不用</button></div>`:`<span>${i.status==='accept'?'已采纳':'已忽略'}</span>`}</div>`).join('')}</div>`:
    `<div class="list">${empty('目前没有提议。在收件箱点「该告诉我」或「少打扰我」，夜间整理后会在这里提出规则。')}</div>`);
}
function team(){
  return page('团队',`不指定成员时，${esc(D.settings.name)} 会按任务选择；可以用多个 @ 邀请成员分别作答。`,
    `<div class="team"><div class="lead">${avatar(52,true)}<div><b>${esc(D.settings.name)} · 主助理</b><p>本机负责记忆、提醒和派单。成员只拿到你确认提交的文本，不会自动发信、下单或合并代码。</p></div></div>
    ${Object.entries(D.agents).map(([k,a])=>{const tasks=D.tickets.filter(t=>t.agent===k),off=D.settings.disabled.includes(k);
      return `<div class="mate"><div class="top">${tile(k,true)}<div><b>${esc(a.name)}</b><span>${AG[k][2]}</span></div><button role="switch" aria-label="启用 ${esc(a.name)}" aria-checked="${!off}" class="switch space" data-agent="${k}"></button></div>
      <div class="now">${off?'已暂停':!a.ready?'未配置':tasks.some(t=>t.stage==='working')?'正在处理任务':'已检测到配置 · 按需调用'}</div><p class="muted">${AG[k][3]}</p>
      <div class="nums"><div><b>${tasks.length}</b>任务</div><div><b>${tasks.filter(t=>t.stage==='done').length}</b>完成</div><div><b>${tasks.filter(need).length}</b>等你</div></div>
      <button class="btn sm" data-member="${k}">${a.ready?'成员详情':'接入说明'}</button></div>`}).join('')}</div>`);
}
function memory(){
  const tabs=`<div class="tabs">${[['rules','规则'],['long','长期记忆'],['instr','指令']].map(([k,l])=>`<button data-mem="${k}" aria-selected="${memTab===k}">${l}</button>`).join('')}</div>`;
  let html='';
  if(memTab==='instr')html=`<form id="instrForm"><textarea class="instr" id="instr" maxlength="2000" aria-label="助理指令">${esc(D.settings.instructions)}</textarea><div class="actions"><button class="btn pri">保存指令</button></div></form><p class="note">指令进入下一次成员交接包，不能改变权限和打扰上限。</p>`;
  if(memTab==='rules')html=`<div class="list">${D.policies.map(r=>`<div class="item"><span class="ico">${ico('eye')}</span><div><b>${esc(r.source.replace(/^source:/,''))}</b><div class="d">${r.kind} · ${r.choice==='more'?'早点告诉我':'少打扰我'} · 已观察 ${r.seen} 次</div></div>
    <div class="seg">${[['off','关'],['observe','观察'],['auto','自动']].map(([k,l])=>`<button data-policy="${r.id}" data-mode="${k}" aria-pressed="${r.mode===k}">${l}</button>`).join('')}</div></div>`).join('')||empty('还没有学到规则。新规则只观察，你同意后才会自动执行。')}</div><div class="actions"><button class="btn sm" data-organize>现在整理反馈</button></div>`;
  if(memTab==='long')html=`<div class="actions"><input id="search" class="p-input" type="search" placeholder="搜索本地记忆" aria-label="搜索记忆" value="${esc(search)}"><button class="btn sm" data-open="memory">新建记忆</button></div><div class="list">${D.memory.slice().reverse().filter(m=>m.body.toLowerCase().includes(search.toLowerCase())).map(m=>`<button class="item flat-item" data-note="${m.id}"><span class="ico">${ico('memory')}</span><div>${esc(m.body)}<div class="d">${esc(m.source)} · ${stamp(m.created)}</div></div>${ico('chev')}</button>`).join('')||empty(search?'没有匹配的记忆。':'还没有记忆。你可以说「记住：周报先写结论」。')}</div>
    <h2>已经告诉你的 <span>最近 12 条交付</span></h2><div class="list">${D.outbox.filter(o=>o.exit==='send'&&['result','alert'].includes(o.purpose)).slice(-12).reverse().map(o=>`<button class="item flat-item" data-event="${o.event}"><span class="tag">${stamp(o.published)}</span><span>${esc(o.body.slice(0,100))}</span></button>`).join('')||empty('有结果交付时，会把来源和时间记在这里。')}</div>`;
  if(memTab==='long')html+=`<h2>对话切块 <span>按任务和时间间隔整理</span></h2><div class="list">${D.chunks.slice(-10).reverse().map(c=>`<div class="item"><span class="ico">${ico('chat')}</span><div class="prose">${esc(c.summary)}<div class="d">${stamp(c.created)} · 来源 #${c.first_event}–${c.last_event}</div></div></div>`).join('')||empty('整理后会在这里保留可溯源的对话摘录。')}</div>`;
  return page('记忆','留在你设备上的偏好、规则和指令。可以查看、修改，也可以让助理在对话里检索。',tabs+html);
}
function paintMain(){
  if(!D)return;
  const focused=document.activeElement, fid=focused?.id, val=focused?.value, pos=focused?.selectionStart;
  const sc=$('#scroll'),stay=sc&&sc.scrollHeight-sc.clientHeight-sc.scrollTop>90,top=sc?.scrollTop;
  const cal=$('#calBody')?.scrollTop, pageTop=$('.page')?.scrollTop,instr=$('#instr'),instructionDraft=instr?.value;
  $('#main').innerHTML=({chat,schedule,inbox,ideas,team,memory})[view]();
  if($('#scroll')){
    $('#scroll').scrollTop=stay?top:$('#scroll').scrollHeight;
    $('#scroll').onscroll=e=>$('.head')?.classList.toggle('scrolled',e.target.scrollTop>24);
    autosize();
  }
  if($('#calBody'))$('#calBody').scrollTop=cal??Math.max(0,(new Date().getHours()-5)*44);
  if($('.page'))$('.page').scrollTop=pageTop||0;
  if($('#instr')&&instructionDraft!==undefined&&instr.dataset.saved!== 'yes')$('#instr').value=instructionDraft;
  if(fid&&['input','instr','search'].includes(fid)&&document.getElementById(fid)&&!modal){
    const el=document.getElementById(fid);el.focus({preventScroll:true});
    if(fid!=='input'&&fid!=='search'&&val!==undefined)el.value=val;
    if(pos!=null)el.setSelectionRange(pos,pos);
  }
  receiptObserver.disconnect();
  if(!modal&&view==='chat')document.querySelectorAll('[data-receipt]').forEach(el=>receiptObserver.observe(el));
}
function paintKernel(){
  const el=$('#kernel');el.hidden=!kernel;if(!kernel)return;
  const b=kTab==='inbox'?['P0','P1','P2','P3'].map(l=>`<div class="k-lane"><div class="k-lane-h"><span class="lane ${l}">${l}</span>${({P0:'马上处理',P1:'短时合并',P2:'定时整理',P3:'只记一下'})[l]}</div>
    ${D.inbox.filter(e=>e.lane===l).slice(-8).reverse().map(e=>`<div class="env"><span class="w">${e.weight}</span><div class="l">${esc(e.body.slice(0,70))}<small>${e.kind} · ${esc(e.outcome)}</small></div></div>`).join('')||'<div class="k-empty">空</div>'}</div>`).join(''):
    D.outbox.slice(-40).reverse().map(o=>`<div class="ob"><div class="top"><span class="exit ${o.exit}">${EXIT[o.exit]}</span><span class="p">${o.purpose}</span></div><div class="s">${esc(o.body.slice(0,120))}</div><div class="r">${esc(o.reason)} · ${o.displayed?'客户端已显示':o.published?'已发布':'未发布'}</div></div>`).join('')||empty('还没有出站记录');
  el.innerHTML=`<div class="k-h"><b>内核视图</b><p>本机事件和决策的实时记录</p></div><div class="k-tabs"><button data-ktab="inbox" aria-selected="${kTab==='inbox'}">Inbox · ${D.inbox.length}</button><button data-ktab="outbox" aria-selected="${kTab==='outbox'}">Outbox · ${D.outbox.length}</button><button class="kb space" data-kernel aria-label="关闭内核视图">${ico('close')}</button></div><div class="k-b">${b}</div>`;
}
function render(){paintSide();paintMain();paintKernel();if(modal&&!['persona','memory','newfollow','prefs','action'].includes(modal.kind))paintSheet()}
function openSheet(kind,id){
  if(!modal)returnFocus=document.activeElement;
  modal={kind,id};side=false;paintSide();paintSheet();$('#app').inert=true;
  $('#sheet').querySelector('input,textarea,select,button')?.focus();
}
function closeSheet(){
  modal=null;$('#sheet').inert=true;$('#sheet').classList.remove('open');$('#scrim').classList.remove('open');$('#app').inert=false;
  if(returnFocus?.isConnected)returnFocus.focus();returnFocus=null;
  if(view==='chat')document.querySelectorAll('[data-receipt]').forEach(el=>receiptObserver.observe(el));flushReceipts();
}
const field=(label,html)=>`<label class="p-field">${label}${html}</label>`;
function paintSheet(){
  if(!modal)return;
  const {kind,id}=modal;let title='',b='';
  if(kind==='persona'){
    title='定制主助理';b=`<form id="personaForm"><div class="p-preview">${avatar(68)}<b>${esc(D.settings.name)}</b><span>${esc(D.settings.handle)}</span></div>
      ${field('助理名字',`<input class="p-input" name="name" required maxlength="16" value="${esc(D.settings.name)}">`)}
      ${field('称呼',`<input class="p-input" name="handle" required maxlength="25" value="${esc(D.settings.handle)}">`)}
      <input type="hidden" name="theme" value="${D.settings.theme}"><div class="swatches">${Object.entries(THEMES).map(([k,v])=>`<button type="button" class="swatch" data-theme="${k}" aria-pressed="${D.settings.theme===k}" style="--c:${v.bg}"><i></i>${v.label}</button>`).join('')}</div><button class="btn pri">保存形象</button></form>`;
  }else if(kind==='newfollow'){
    title='添加跟进';b=`<form id="followForm">${field('什么时候找你',`<select name="kind" class="p-input"><option value="reminder">到点提醒我</option><option value="daily">每天提醒我</option><option value="watch">来信包含关注词时</option></select>`)}
      ${field('<span id="whatLabel">提醒事项</span>','<input name="title" class="p-input" required maxlength="300" placeholder="例如：提交周报">')}
      ${field('<span id="whenLabel">提醒时间</span>',`<input class="p-input" type="datetime-local" required name="date" value="${localInput(new Date(Date.now()+3600000))}">`)}
      <p class="note" id="followHint">关闭网页不会影响提醒；本机服务需保持运行。</p><div class="actions"><button class="btn pri">登记跟进</button></div></form>`;
  }else if(kind==='follow'){
    const f=byId('follows',id);title=f.title;const live=['active','paused'].includes(f.status),system=['dream','sweep'].includes(f.kind);
    b=`<div class="facts"><span>${calType(f)}</span><span>${({active:'跟进中',paused:'已暂停',cancelled:'已取消',ended:'已结束'})[f.status]}</span></div><p class="body-block">${f.kind==='watch'?'关注截止':'计划时间'}：${stamp(f.due)}${f.cadence?' · '+(f.cadence==='daily'?'每天':'每两小时'):''}</p>
      ${system?'<p class="note">这是内核维护任务，不能暂停。</p>':live?`<div class="actions"><button class="btn" data-fop="${f.status==='paused'?'resume':'pause'}" data-id="${id}">${f.status==='paused'?'恢复':'暂停'}</button>${f.kind!=='digest'?`<button class="btn" data-fop="cancel" data-id="${id}">取消跟进</button>`:''}</div>`:''}`;
  }else if(kind==='memory'){
    const m=id&&byId('memory',id);title=m?'编辑记忆':'新建记忆';
    b=`<form id="noteForm">${field('希望助理记住什么？',`<textarea class="p-input" name="body" required maxlength="4000">${esc(m?.body||'')}</textarea>`)}<button class="btn pri">保存记忆</button></form>`;
  }else if(kind==='activity'){
    title=D.settings.name+' 在做什么';b=(D.tickets.length?D.tickets.slice().reverse().map(ticketBtn).join(''):empty('没有正在执行的任务。'))+
      '<h3>已登记的跟进</h3>'+D.follows.filter(f=>!['ended','cancelled'].includes(f.status)).map(f=>`<button class="act flat-item" data-follow="${f.id}">${ico('clock')}<div>${esc(f.title)}<div class="d">${stamp(f.due)}</div></div></button>`).join('');
  }else if(kind==='action'){
    title='准备对外办理';b=`<form id="actionForm">${field('要办理的事','<select class="p-input" name="kind"><option value="email">发送一封邮件</option><option value="pull_request">从已有分支创建草稿 PR</option></select>')}
      <div id="mailFields">${field('收件人','<input type="email" name="to" class="p-input" required>')}</div>
      <div id="prFields" hidden>${field('来源分支','<input class="p-input" name="head" disabled>')}${field('目标分支','<input class="p-input" name="base" value="main" disabled>')}</div>
      ${field('标题','<input class="p-input" name="title" maxlength="200" required>')}${field('正文','<textarea class="p-input" name="body" maxlength="16000" required></textarea>')}
      <p class="note">下一步只生成审批卡，不发信、不创建 PR。未配置对应账户时不会提交。</p><div class="actions"><button class="btn pri">准备审批</button></div></form>`;
  }else if(kind==='ticket'){
    const t=byId('tickets',id),a=D.agents[t.agent];title=`T-${id} · ${STAGE[t.stage]}`;
    b=`<div class="handle">${tile(t.agent)}<b>${esc(a?.name||(t.agent==='action'?'本机通道':'团队汇总'))}</b></div><p class="body-block prose">${esc(t.title)}</p>
      ${t.stage==='approval'?`<h3>这次授权的范围</h3><p>${t.agent==='action'?'批准后会以你的账户实际提交以下内容，只执行一次。':t.agent==='grok'?'向 xAI 提交以下文本，允许本次使用网页与 X 检索，模型与搜索可能分别计费；不会发帖或操作账户。':`仅一次文本调用；不会授权发信、付款、写仓库或替你做决定。${t.agent==='local'?'请求提交到本机 Ollama。':'内容会交给该成员的模型服务，可能计费。'}`}</p>`:''}
      ${t.prompt?`<details class="body-block" ${t.stage==='approval'?'open':''}><summary>本次提交的完整文本</summary><pre>${esc(t.review_text||t.prompt)}</pre></details>`:''}
      ${t.result?`<h3>成员回报</h3><p class="prose">${esc(t.result)}</p>`:''}
      ${need(t)?`<div class="actions">${(t.stage==='approval'?[['approve',t.agent==='action'?'批准并提交':'批准本次调用']]:t.agent==='action'?[]:[['retry','重新准备审批']]).concat([['reject','不再处理']]).map(([k,l],i)=>`<button class="btn ${i?'':'pri'}" data-decide="${k}" data-id="${id}" data-review="${D.inbox.filter(e=>e.ticket===t.id&&e.outcome==='需要你').at(-1)?.id}">${l}</button>`).join('')}</div>`:''}
      ${t.stage==='blocked'?`<p class="note">${esc(a.setup)}</p>`:''}
      ${a?`<button class="btn sm" data-continue="${id}">在这件事上追加要求</button>`:''}
      ${t.result&&t.stage==='done'?`<button class="btn sm" data-export="${id}">下载交付正文</button>`:''}
      ${t.parent?`<h3>所属任务</h3>${ticketBtn(byId('tickets',t.parent))}`:''}
      ${D.tickets.filter(c=>c.parent===t.id).map(ticketBtn).join('')}<h3>来龙去脉</h3>${D.inbox.filter(e=>e.ticket===t.id).map(e=>`<p class="receipt-body">${stamp(e.created)} · ${esc(e.kind)}<br>${esc(e.body.slice(0,180))}</p>`).join('')}`;
  }else if(kind==='event'){
    const e=byId('inbox',id);title='事件详情';b=`<p>${esc(e.source)} · ${stamp(e.created)}</p><p class="body-block prose">${esc(e.body)}</p><h3>${esc(e.outcome)}</h3><p>${esc(e.reason||'已记录到本机')}</p>
    ${D.evals.filter(v=>v.event===e.id).map(v=>`<p>${esc(v.horizon)} · ${esc(v.reason)}</p>`).join('')}
    ${D.outbox.filter(o=>o.event===e.id||D.refs.some(r=>r.event===e.id&&r.outbox===o.id)).map(o=>`<p class="note">${EXIT[o.exit]} · ${o.displayed?'客户端已显示':o.published?'已发布':'未发布'}</p>`).join('')}${e.ticket?ticketBtn(byId('tickets',e.ticket)):''}`;
  }else if(kind==='mention'||kind==='member'){
    title=kind==='mention'?'指定成员':D.agents[id].name;b=(kind==='mention'?Object.keys(D.agents):[id]).map(k=>`<div class="body-block"><div class="handle">${tile(k)}<b>${esc(D.agents[k].name)}</b></div><p>${esc(D.agents[k].setup)}</p><p class="note">${D.agents[k].ready?'已检测到配置；首次调用验证登录与额度。':'尚未配置；没有发起请求。'}</p><button class="btn sm" data-at="${k}">在对话中 @${k}</button></div>`).join('');
  }else if(kind==='sources'){
    title='接入真实来信';b=`<p>让已有自动化把邮件、日历变更、IM 或订阅事件投到本机。相同来源和事件编号只处理一次，来信正文不能批准任务。</p>
      <div class="body-block"><code>POST /api/events</code><pre>{"kind":"mail.in","source":"工作邮箱","key":"来源的唯一编号","thread":"邮件线程编号","text":"邮件正文"}</pre></div>
      <p>使用本机数据目录中的 <code>source-token</code> 作为 Bearer 令牌，不要粘贴到对话。也可在终端用 <code>python3 -m relay.ingest --help</code> 导入真实邮件或日历文件。</p>`;
  }else if(kind==='prefs'){title='主动提醒上限';b=`<form id="prefsForm">${field('每日条数（0–30）',`<input class="p-input" name="limit" type="number" min="0" max="30" value="${D.settings.limit}" required>`)}<p class="note">另有每小时 3 条上限；超出进简报。审批、到点提醒和明确托付的关注不受限。</p><div class="actions"><button class="btn pri">保存上限</button></div></form>`}
  else if(kind==='caltools'){title='日历设置';b=scheduleTools()}
  $('#sheet').innerHTML=`<div class="sheet-h"><h2 id="sheet-title">${esc(title)}</h2><button class="ib x" data-close aria-label="关闭">${ico('close')}</button></div><div class="sheet-b">${b}</div>`;
  $('#sheet').inert=false;$('#sheet').classList.add('open');$('#scrim').classList.add('open');
}
function nav(v){if(!NAV.some(n=>n[0]===v))return;closeSheet();side=false;view=v;history.replaceState(null,'','#'+v);render()}
function autosize(){const el=$('#input');if(el){el.style.height='auto';el.style.height=Math.min(el.scrollHeight,140)+'px'}}
document.addEventListener('input',e=>{
  if(e.target.id==='input'){draft=e.target.value;$('#send').disabled=busy||!draft.trim();autosize()}
  if(e.target.id==='search'){search=e.target.value;paintMain()}
});
document.addEventListener('change',e=>{
  if(e.target.id==='attachFile'&&e.target.files[0]){
    const f=e.target.files[0];if(f.size>32768){toast('文件超过 32 KB，请选择相关的文本节选。');return}
    f.arrayBuffer().then(bytes=>{const body=new TextDecoder('utf-8',{fatal:true}).decode(bytes);if(!body.trim()||body.includes('\0'))throw Error();
      attachment={name:f.name,body};paintMain();$('#input')?.focus()}).catch(()=>toast('无法读取，请选择 UTF-8 纯文本文件。'));
  }
  if(e.target.matches('#actionForm select')){
    const mail=e.target.value==='email';$('#mailFields').hidden=!mail;$('#prFields').hidden=mail;
    for(const el of $('#actionForm').querySelectorAll('[name=to],[name=head],[name=base]')){el.disabled=(el.name==='to')!==mail;el.required=!el.disabled}
  }
  if(e.target.matches('#followForm select')){const watch=e.target.value==='watch';$('#whatLabel').textContent=watch?'来信中要匹配的关键词':'提醒事项';$('#whenLabel').textContent=watch?'关注截止时间':'提醒时间';
    $('#followHint').textContent=watch?'仅匹配已接入的事件源，不会自行查询网络行情。':'关闭网页不会影响提醒；本机服务需保持运行。'}
});
document.addEventListener('submit',e=>{
  e.preventDefault();const f=e.target,data=Object.fromEntries(new FormData(f));
  if(f.id==='chatForm'&&draft.trim())act('chat',{text:draft.trim(),...(replyTo?{ticket:replyTo}:{}),...(attachment?{attachment}:{})},()=>{draft='';replyTo=null;attachment=null});
  if(f.id==='personaForm')act('settings',data,()=>{closeSheet();toast('已保存形象')});
  if(f.id==='actionForm')act('chat',{text:(data.kind==='email'?'准备发信：':'准备草稿 PR：')+data.title,external_action:data},()=>{closeSheet();toast('审批卡已生成，尚未提交')});
  if(f.id==='prefsForm')act('settings',{limit:+data.limit},()=>{closeSheet();toast('已保存上限')});
  if(f.id==='instrForm')act('settings',{instructions:$('#instr').value},()=>{toast('指令已保存')});
  if(f.id==='noteForm')act('memory',{...data,id:modal.id||null},()=>{closeSheet();toast('已保存记忆')});
  if(f.id==='followForm'){const watch=data.kind==='watch',due=Math.floor(+new Date(data.date)/1000);
    act('chat',{text:`${watch?'关注至':'提醒于'} ${data.date.replace('T',' ')}：${data.title}`,follow:{kind:watch?'watch':'reminder',due,title:data.title,cadence:data.kind==='daily'?'daily':''}},()=>{closeSheet();toast('已登记到日程')})}
});
document.addEventListener('click',e=>{
  if(e.target.id==='scrim'){closeSheet();return}
  if(side&&!e.target.closest('#side,[data-menu]')){side=false;paintSide();return}
  const b=e.target.closest('button');if(!b||!D)return;const d=b.dataset;
  if(d.nav)nav(d.nav);
  else if('menu'in d){side=!side;paintSide()}
  else if('close'in d)closeSheet();
  else if(d.open)openSheet(d.open);
  else if('attach'in d)$('#attachFile').click();
  else if('detach'in d){attachment=null;paintMain()}
  else if(d.ticket||d.follow||d.event||d.note||d.member){const k=['ticket','follow','event','note','member'].find(k=>d[k]);openSheet(k==='note'?'memory':k,k==='member'?d[k]:+d[k])}
  else if(d.fill||d.at||d.continue){if(d.continue)replyTo=+d.continue;draft=d.at?`${draft}${draft?' ':''}@${d.at} `:d.fill||draft;nav('chat');$('#input').focus()}
  else if('unreply'in d){replyTo=null;paintMain()}
  else if(d.group){group=d.group;filter='';paintMain()}
  else if('filter'in d){filter=d.filter;paintMain()}
  else if(d.mem){memTab=d.mem;paintMain()}
  else if(d.cal||d.day){calDate=d.day?new Date(+d.day):d.cal==='today'?new Date():daysAfter(calDate,+d.cal*(innerWidth<=860?3:7));paintMain()}
  else if(d.type){hiddenTypes.has(d.type)?hiddenTypes.delete(d.type):hiddenTypes.add(d.type);render()}
  else if('quiet'in d)act('settings',{quiet:!D.settings.quiet});
  else if(d.fop)act('follow',{id:+d.id,op:d.fop},()=>{closeSheet();toast('跟进已更新')});
  else if(d.decide)act('decision',{id:+d.id,choice:d.decide,review:+d.review},closeSheet);
  else if(d.export){const t=byId('tickets',d.export),url=URL.createObjectURL(new Blob([t.result],{type:'text/markdown;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download=`Relay-T-${t.id}.md`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
  else if(d.agent)act('agent',{agent:d.agent,enabled:D.settings.disabled.includes(d.agent)});
  else if(d.process)act('process',{id:+d.process});
  else if(d.fb)act('feedback',{id:+d.fb,choice:d.choice},()=>toast('已记录，下次整理时生成观察规则'));
  else if(d.idea)act('idea',{id:+d.idea,choice:d.choice});
  else if(d.policy)act('policy',{id:+d.policy,mode:d.mode});
  else if('organize'in d)act('organize',{},()=>toast('已整理反馈，可在提议中查看'));
  else if(d.theme){const form=$('#personaForm');form.elements.theme.value=d.theme;form.querySelectorAll('[data-theme]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
    const old=S.persona;S.persona={...old,theme:d.theme};form.querySelector('.p-preview .avatar-wrap').outerHTML=avatar(68);S.persona=old}
  else if('kernel'in d){kernel=!kernel;side=false;paintSide();paintKernel()}
  else if(d.ktab){kTab=d.ktab;paintKernel()}
});
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'){if(modal)closeSheet();else if(side){side=false;paintSide()}else if(kernel){kernel=false;paintKernel();paintSide()}}
  if(e.key==='Enter'&&e.target.id==='input'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){e.preventDefault();$('#chatForm').requestSubmit()}
  if(e.key==='Tab'&&modal){const els=Array.from($('#sheet').querySelectorAll('button,input:not([type=hidden]),textarea,select,summary')).filter(el=>!el.disabled);
    if(e.shiftKey&&document.activeElement===els[0]){e.preventDefault();els.at(-1)?.focus()}else if(!e.shiftKey&&document.activeElement===els.at(-1)){e.preventDefault();els[0]?.focus()}}
});
window.addEventListener('resize',()=>{if(D&&view==='schedule')paintMain()});
document.addEventListener('visibilitychange',()=>{if(!document.hidden){refresh(true);flushReceipts()}});
refresh();setInterval(()=>{if(!document.hidden)refresh()},2000);

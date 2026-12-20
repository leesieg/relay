'use strict';
const $ = s=>document.querySelector(s);
const NAV=[['tasks','进展'],['find','搜索'],['mine','我的'],['apps','连接的应用'],['chat','Mori','chat'],['schedule','日程','cal'],['inbox','收件箱','tray'],['ideas','提议','ideas'],['team','团队','team'],['memory','记忆','memory']];
const AG={codex:['openai.svg','#252525','Codex CLI','只读复核与代码分析'],dsh:['dsh.png','#426BFF','DeepSeek Harness','任务拆解与文本处理'],devin:['devin.svg','#55738E','Devin CLI','工程分析与代码草案'],gpt:['openai.svg','#252525','OpenAI API','推理与写作'],grok:['grok.svg','#27272A','xAI API','检索与信息分析'],cc:['claude-code.svg','#BE664C','Anthropic CLI','代码审阅与解释'],local:['ollama.svg','#666560','Ollama','设备内文本推理'],team:[null,'#1E1E1C','Relay','汇总交付']};
AG.freefall=[null,'#297557','Freefall','单窗口只读问答与位置指引'];
const calcPage=crypto.randomUUID();
function calcFetch(url,options={}) {
  return fetch(url,{...options,headers:{...options.headers,'X-Calculator-Page':calcPage}});
}
let calcSelected=null, modelLocal=false;
// Only older, read-only workspaces use the manual window picker.
const unified=()=>!!D?.operations?.planner;
const calculatorMode=()=>!unified()&&D?.calculator&&(calcSelected||D.calculator.only);
const forScreen=data=>!unified()&&D?.calculator&&(calculatorMode()||calcSelected!==false&&asksForCalculator(data.text))&&
  !data.follow&&!data.external_action&&!data.ticket&&!data.reply_to&&!data.attachment&&
  !/@(?:gpt|grok|cc|claude|local|devin|dsh)\b/i.test(data.text);

const STAGE={approval:'待批准',blocked:'待接入',queued:'排队中',working:'进行中',done:'已完成',no_answer:'未获得答复',failed:'需处理',cancelled:'已取消',collecting:'等待成员'};
AG.action=[null,'#1E1E1C','本机通道','一次性审批'];
const OUTCOME={'需要你':'need','告诉了你':'told','你已回答':'told','进简报':'digest','没说':'silent','只记一下':'log','自动处理':'auto','等整理':'wait'};
const EXIT={send:'发送',digest:'并入简报',silent:'静默'};
const byId=(table,id)=>D[table].find(r=>r.id===Number(id));
const need=t=>['approval','blocked','failed'].includes(t.stage);
const working=()=>D.tickets.filter(t=>['working','queued'].includes(t.stage));
const tile=(a,lg=false)=>`<span class="tile${lg?' lg':''}" aria-hidden="true">${AG[a][0]?`<img src="/marks/${AG[a][0]}" alt="" width="24" height="24">`:ico(a==='action'?'tray':'team')}</span>`;
const stamp=s=>new Date(s*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
const empty=s=>`<div class="empty">${s}</div>`;
const menu=()=>`<button class="menu-btn menu-inline" data-menu aria-label="打开导航" aria-controls="side" aria-expanded="${side}">${ico('menu')}</button>`;
const pageTitle=title=>`<div class="page-title">${menu()}<h1>${title}</h1></div>`;
const blank=(icon,title,body,action='')=>`<div class="blank">${ico(icon)}<div><strong>${title}</strong><p>${body}</p>${action}</div></div>`;
const S={persona:{name:'Mori',theme:'ink'}};
let D, view=NAV.some(n=>n[0]===location.hash.slice(1))?location.hash.slice(1):'chat', draft='', replyTo=null, busy=false, modal=null, returnFocus=null;
let attachment=null,quoteTo=null,composing=false,deferredPaint=false;
let group='external',filter='',memTab='long',kernel=false,kTab='inbox',side=false,online=false,snapshot='',serial=0,minute=-1,search='',etag='';
const pendingIds=new Map(), visibleIds=new Set();
const chatVisible=()=>view==='chat'&&!document.hidden&&(!modal||modal.kind==='delivery')&&!side&&!(kernel&&innerWidth<=860);
const receiptObserver=new IntersectionObserver(entries=>{
  for(const e of entries) if(e.isIntersecting && e.target.isConnected && chatVisible() && e.target.closest(modal?'#sheet':'#scroll')) visibleIds.add(+e.target.dataset.receipt);
  flushReceipts();
});
function observeChat(){
  receiptObserver.disconnect();
  if(chatVisible())document.querySelectorAll(modal?'#sheet [data-receipt]':'#scroll [data-receipt]').forEach(el=>receiptObserver.observe(el));
}
let receiptTimer;
function flushReceipts(){
  clearTimeout(receiptTimer); receiptTimer=setTimeout(async()=>{
    if(!D||!chatVisible())return;
    const ids=Array.from(visibleIds).slice(0,500);if(!ids.length)return;
    try{await api('displayed',{ids});ids.forEach(i=>visibleIds.delete(i))}catch{/* Retry on the next visible render. */}
  },250);
}
function mascotState(){return D?.tickets.some(need)||D?.personal?.calendarLinks?.some(x=>x.pending)?'need':busy?'listen':D&&working().length?'busy':'sleep'}
function avatar(size,orbit=false){
  const ws=orbit?working().slice(0,5):[];
  return `<span class="avatar-wrap" style="width:${size}px;height:${size}px">${ws.length?`<span class="orbit">${ws.map((t,i)=>`<i style="--a:${360*i/ws.length}deg;--r:${size/2+4}px;--c:${AG[t.agent][1]}"></i>`).join('')}</span>`:''}${mascot(size)}</span>`;
}
function toast(s){$('#toast').textContent=s;$('#toast').classList.add('show');clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('#toast').classList.remove('show'),3800)}
async function api(path,data){
  const res=await calcFetch('/api/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-Relay-Session':D.session},body:JSON.stringify(data)});
  if(!res.ok){const error=await res.json();throw new Error(error.error||`HTTP ${res.status}`)}
  return res.json();
}
async function act(path,data,after){
  if(busy)return;busy=true;
  if(path==='chat'&&$('#send'))$('#send').disabled=true;
  if(path==='chat'&&!unified()&&(data.screen||forScreen(data)))data={...data,screen:true,grant:D.calculator?.grant||null};
  if(path==='chat'&&D.operations?.model&&Object.keys(data).length===1)data={...data,model_version:D.operations.model.version};
  const sig=path+JSON.stringify(data), id=pendingIds.get(sig)||crypto.randomUUID();pendingIds.set(sig,id);
  try{
    const response=await api(path,{...data,request_id:id});
    if(path==='decision'&&['share_session','share_once'].includes(data.choice))calcSelected=true;
    if(path==='decision'&&(data.choice==='disconnect'||byId('tickets',data.id)?.agent==='freefall')){
      if(['disconnect','reject','session','once'].includes(data.choice)){
        const keepScreen=data.choice==='session'||data.choice==='once'&&!D.calculator?.picker;
        calcSelected=keepScreen?true:null;
      }
    }
    pendingIds.delete(sig);if(after)after(response);await refresh(true);
    if(D&&working().length)schedulePoll(300);
  }catch(e){toast(e.message==='Failed to fetch'?'没有收到保存回执。可原样重试，不会重复提交。':e.message)}
  finally{busy=false;if(D&&view==='chat')paintMain()}
}
async function refresh(force=false){
  const seq=++serial;
  try{
    const res=await calcFetch('/api/state',{headers:{'X-Relay-View':'timeline',...(!force&&online&&etag?{'If-None-Match':etag}:{})}});
    if(res.status===304)return;
    if(!res.ok)throw Error();
    const raw=await res.text();if(seq<serial)return;
    const changed=snapshot!==raw||!online;
    online=true;$('#offline').hidden=true;
    const m=Math.floor(Date.now()/60000);
    if(changed||force||minute!==m&&view==='schedule'){
      const hadGrant=D?.calculator?.grant;
      const initialLoad=!D;
      etag=res.headers.get('etag');snapshot=raw;D=JSON.parse(raw);S.persona=D.settings;
      const start=initialLoad?view:null;
      if(initialLoad){view='chat';history.replaceState(null,'','#chat')}
      if(hadGrant&&!D.calculator?.grant)calcSelected=null;
      if(D.operations||D.calculator?.isolated)AG.local=[null,'#297557','Qwen3-VL-2B','本机问答与文本文件'];
      if(D.operations)AG.freefall=[null,'#297557','Freefall','窗口问答、指引与本机限定操作'];
      document.title='Relay · '+D.settings.name;
      render();minute=m;
      if(start&&start!=='chat')nav(start);
    }
  }catch{if(seq===serial){online=false;$('#offline').hidden=false;if(D)paintSide()}}
}
function paintSide(){
  $('#side').innerHTML=Personal.top();
  $('#main').inert=false;$('#kernel').inert=false;
}
function toggleNav(open){
  side=open;paintSide();observeChat();
  (open?$('#side [aria-current="page"]'):$('#main [data-menu]'))?.focus();
}
function statusLine(){
  const n=D.tickets.filter(need).length,w=working();
  return `<button class="status" data-open="activity"><span class="nm">${esc(D.settings.name)}</span><span class="txt">${busy?'正在接办':n?`${n} 件事在等你拍板`:w.length?`${w.length} 件事正在处理`:'在打盹，有事会醒'}</span>${ico('chev')}</button>`;
}
function chat(){
  const stream=conversationHTML(),binding=replyBinding();
  const grant=D.calculator?.grant, bound=!!(attachment||quoteTo||replyTo);
  const screen=calculatorMode()&&!bound;
  const local=D.agents.local?.ready&&!D.settings.disabled.includes('local');
  const shared=D.calculator?.selected, picker=D.calculator?.picker;
  const appName=shared?.app||'计算器';
  const windowLabel=shared?appName+' · '+(shared.title||'窗口 '+shared.number):appName;
  const mode=bound?'仅处理文字':screen?grant?shared?.session===false?'仅下一次':'只读':'发送后授权':grant?'文字 · 已授权':local?'本机优先':'文字问答';
  const toggle=!unified()&&D.calculator&&!D.calculator.only&&!bound
    ?picker&&!grant?`<button data-windows>${ico('eye')} 选择窗口</button>`
      :`<button data-calc-mode="${screen?'off':'on'}">${screen?'切回文字':grant?'问'+esc(appName):'连接计算器'}</button>`:'';
  const target=grant&&picker?`<button class="shared-target" data-windows aria-label="切换窗口，当前为 ${esc(windowLabel)}" title="切换窗口 · 授权时为 ${esc(windowLabel)}"><bdi>${esc(windowLabel)}</bdi>${ico('chev')}</button>`:'';
  const disconnect=grant?`<button data-decide="disconnect" data-id="0" data-review="${grant}">断开${picker?'':'计算器'} ${ico('close')}</button>`:'';
  const ops=D.operations, access=ops?.grant;
  const modelLink=Desk.scope();
  const end=access?`<button data-decide="end_operations" data-id="0" data-review="${access}">结束操作授权 ${ico('close')}</button>`:'';
  const live=Desk.live();
  const bar=unified()?live||(access||grant?`<div class="calc-access relay-context connected"><span><i></i>${access?'可操作计算器和测试文档':'只读计算器'}</span>${access?end:disconnect}</div>`:''):
    D.calculator?`<div class="calc-access relay-context ${grant||access?'connected':''}"><span><i></i>${access&&!bound&&!screen?'可操作计算器和测试文档':mode}</span>${target}${toggle}${disconnect}${end}</div>`:'';
  const personal=typeof Personal!=='undefined'?Personal:null;
  const landing=!stream;
  const placeholder=bound?'说明你希望如何处理…':'和 Mori 说点什么…';
  const composer=`<div class="compose"><div class="col">
    <div class="chips" id="replyBinding" ${binding?'':'hidden'}><button type="button" class="chip" data-unreply>${esc(binding)} · 取消引用</button></div>
    ${attachment?`<div class="chips"><button class="chip" data-detach>附件 · ${esc(attachment.name)} ×</button></div>`:''}
    ${personal?.chipList()||''}
    ${bar}<form id="chatForm" class="box"><input id="attachFile" type="file" hidden><button class="ib" type="button" data-open="chattools" aria-label="附件与更多操作" title="附件与更多操作">${ico('plus')}</button>
    <textarea id="input" rows="1" maxlength="12000" aria-label="消息" placeholder="${esc(placeholder)}">${esc(draft)}</textarea>
    ${modelLink}<button class="ib send" id="send" aria-label="发送" ${!draft.trim()||busy?'disabled':''}>${ico('up')}</button></form></div></div>`;
  const title=landing?personal?.head()||'':'';
  if(landing)return `<div class="p-landing"><div class="col">${title}${composer}</div></div>`;
  return `<div class="scroll" id="scroll" role="region" aria-label="与 Mori 的消息"><div class="col chat-col">${stream}</div></div><div class="p-latest" hidden><button type="button" data-latest>↓ 回到最新</button></div>${composer}`;
}
function page(title,sub,body){if(modal?.kind==='panel')return (sub?'<p class="muted">'+esc(sub)+'</p>':'')+body;return `<div class="page"><div class="col">${pageTitle(title)}<p class="sub">${sub}</p>${body}</div></div>`}
function ticketBtn(t){return `<button class="act flat-item" data-ticket="${t.id}">${tile(t.agent)}<div class="t"><b>${esc(t.title)}</b><div class="d">T-${t.id} · ${STAGE[t.stage]}</div></div>${ico('chev')}</button>`}
function inbox(){
  const all=D.inbox.slice().reverse(),ext=all.filter(e=>!e.kind.startsWith('user.')&&!e.kind.startsWith('task.')&&e.kind!=='timer.fire');
  const seen=new Map(),reports=[];
  for(const e of all.filter(e=>e.kind.startsWith('task.'))){
    if(e.kind==='task.progress'&&seen.has(e.ticket)){seen.get(e.ticket).more++;continue}
    const row={...e,more:0};if(e.kind==='task.progress')seen.set(e.ticket,row);reports.push(row);
  }
  const list=group==='external'?ext:reports,choices=[...new Set(list.map(e=>e.outcome))],today=ext.filter(e=>e.created*1000>=+dayStart(new Date()));
  if(filter&&!choices.includes(filter))filter='';
  return page('收件箱',`${esc(D.settings.name)} 收到的每件事，以及它是怎么处理的。不同意就点一下。`,
    `<div class="inbox-tools"><div class="tabs"><button data-group="external" aria-pressed="${group==='external'}">外部来信 · ${ext.length}</button><button data-group="reports" aria-pressed="${group==='reports'}">成员回报 · ${reports.length}</button></div>
     <button class="text-link" data-open="prefs">主动打扰 ${D.used} / ${D.settings.limit} ${ico('chev')}</button></div>
     ${today.length&&group==='external'?`<p class="inbox-summary">今天收到 ${today.length} 件，${today.filter(e=>e.outcome==='告诉了你').length} 件已通知，${today.filter(e=>e.outcome==='进简报').length} 件进简报。</p>`:''}
     ${choices.length?`<div class="filters">${['',...choices].map(k=>`<button data-filter="${k}" aria-pressed="${filter===k}">${esc(k||'全部')}</button>`).join('')}</div>`:''}<div class="list">
     ${list.filter(e=>!filter||e.outcome===filter).map(e=>`<div class="ibx"><span class="src">${ico(e.ticket?'team':'tray')}</span><div><button class="ibx-t flat-item" data-event="${e.id}">${esc(e.body.slice(0,180))}</button>
     <div class="ibx-m">${esc(e.source.replace(/^source:/,''))} · ${stamp(e.created)} ${e.more?`· 合并 ${e.more} 条较早进度`:''}</div>
     <div class="ibx-r"><span class="oc ${OUTCOME[e.outcome]||''}">${esc(e.outcome)}</span>${esc(e.reason)}</div></div><div class="ibx-a">
     ${e.ticket?`<button class="btn sm" data-ticket="${e.ticket}">${e.outcome==='需要你'?'查看并决定':'来龙去脉'}</button>`:e.source.startsWith('source:')?e.status==='pending'?`<button class="btn sm" data-process="${e.id}">现在整理</button>`:
     `<button class="btn sm" data-fb="${e.id}" data-choice="${e.outcome==='告诉了你'?'less':'more'}">${e.feedback?'已记录反馈':e.outcome==='告诉了你'?'少打扰我':'该告诉我'}</button>`:''}</div></div>`).join('')||
     (group==='external'?blank('tray','还没有外部来信','接入邮件、日历或 IM 后，可以在这里查看原文，以及 Mori 决定要不要通知你的原因。','<button class="text-link" data-open="sources">接入事件源 '+ico('chev')+'</button>'):
       blank('team','还没有成员回报','交办后，成员的进展和结果会按任务归到这里。','<button class="text-link" data-nav="team">查看团队 '+ico('chev')+'</button>'))}</div>
     ${group==='external'&&ext.length?'<p class="note"><button class="btn sm" data-open="sources">如何接入事件源</button></p>':''}`);
}
function ideas(){
  return page('提议','根据你的实际反馈提出，不会替你擅自开启自动提醒。',Controls.proposalRow()+(D.ideas.length?`<div class="ideas">${D.ideas.slice().reverse().map(i=>`<div class="idea ${i.status!=='open'?'taken':''}"><span class="from">来自收件箱反馈</span><b>${esc(i.title)}</b><p>${esc(i.reason)}</p>
    ${i.status==='open'?`<div class="actions"><button class="btn pri sm" data-idea="${i.id}" data-choice="accept">启用规则</button><button class="btn sm" data-idea="${i.id}" data-choice="dismiss">不用</button></div>`:`<span>${i.status==='accept'?'已采纳':'已忽略'}</span>`}</div>`).join('')}</div>`:
    `<div class="list">${blank('ideas','还没有待讨论的提议','在收件箱告诉 Mori 哪些事值得打扰你。有了反馈，它才会在这里提出规则。','<button class="text-link" data-nav="inbox">去收件箱 '+ico('chev')+'</button>')}</div>`));
}
function team(){
  const agents=Object.entries(D.agents),name=esc(D.settings.name);
  return page('可用的 Agent',`交代给 ${name}，或在对话里 @ 一位成员。`,
    `<section class="lead">${avatar(52,true)}<div><b>${name} <span>主助理</span></b><p>在本机记住约定、安排提醒和派单。交给外部成员的内容，由你批准。</p></div></section>
    <h2 class="roster-heading">执行成员 <span>${agents.filter(([,a])=>a.ready).length} / ${agents.length} 已检测到配置</span></h2>
    <ul class="roster">${agents.map(([k,a])=>{const tasks=D.tickets.filter(t=>t.agent===k),off=D.settings.disabled.includes(k),work=tasks.some(t=>t.stage==='working');
      return `<li>${tile(k,true)}<div class="worker-name"><b>${esc(a.name)}</b><small>${AG[k][2]}</small></div><div class="worker-role">${AG[k][3]}${tasks.length?`<small>${tasks.length} 个任务 · ${tasks.filter(need).length} 个待处理</small>`:''}</div>
      <span class="worker-state ${work?'active':a.ready?'configured':''}">${work?'执行中':a.ready?'已检测到配置':'待接入'}</span>
      <button class="allow" role="switch" aria-label="允许 ${esc(a.name)} 接收派单" aria-checked="${!off}" data-agent="${k}"><span>${off?'已暂停':'允许派单'}</span><i class="switch"></i></button>
      ${k==='dsh'?'<button class="btn sm" data-open="dsh">配置接入</button>':`<button class="btn sm" data-member="${k}">${a.ready?'成员详情':'接入说明'}</button>`}</li>`}).join('')}</ul>`);
}
function memory(){
  const tabs=`<div class="tabs">${[['rules','规则'],['long','长期记忆'],['instr','指令']].map(([k,l])=>`<button data-mem="${k}" aria-pressed="${memTab===k}">${l}</button>`).join('')}</div>`;
  let html='';
  if(memTab==='instr')html=`<form id="instrForm">${field('希望成员如何回答？',`<textarea class="instr" id="instr" maxlength="2000" placeholder="例如：先写结论，再列出需要我决定的事。">${esc(D.settings.instructions)}</textarea>`)}<div class="actions"><button class="btn pri">保存指令</button></div></form><p class="note">指令进入下一次成员交接包，不能改变权限和打扰上限。</p>`;
  if(memTab==='rules')html=`<div class="list">${D.policies.map(r=>`<div class="item"><span class="ico">${ico('eye')}</span><div><b>${esc(r.source.replace(/^source:/,''))}</b><div class="d">${r.kind} · ${r.choice==='more'?'早点告诉我':'少打扰我'} · 已观察 ${r.seen} 次</div></div>
    <div class="seg">${[['off','关'],['observe','观察'],['auto','自动']].map(([k,l])=>`<button data-policy="${r.id}" data-mode="${k}" aria-pressed="${r.mode===k}">${l}</button>`).join('')}</div></div>`).join('')||blank('eye','还没有学到规则','对来信留下反馈后，Mori 会先观察新规则。只有你同意，才会自动执行。')}</div>${D.inbox.some(e=>e.feedback&&!e.learned)?'<div class="actions"><button class="btn sm" data-organize>现在整理反馈</button></div>':''}`;
  if(memTab==='long')html=`<div class="actions"><input id="search" class="p-input" type="search" placeholder="搜索本地记忆" aria-label="搜索记忆" value="${esc(search)}"><button class="btn sm" data-open="memory">新建记忆</button></div><div class="list">${D.memory.slice().reverse().filter(m=>m.body.toLowerCase().includes(search.toLowerCase())).map(m=>`<button class="item flat-item" data-note="${m.id}"><span class="ico">${ico('memory')}</span><div>${esc(m.body)}<div class="d">${esc(m.source)} · ${stamp(m.created)}${m.expires?` · 有效至 ${stamp(m.expires)}`:''}</div></div>${ico('chev')}</button>`).join('')||empty(search?'没有匹配的记忆。':'还没有记忆。你可以说「记住：周报先写结论」。')}</div>
    <h2>已经告诉你的 <span>最近 12 条交付</span></h2><div class="list">${D.outbox.filter(o=>o.exit==='send'&&['result','alert'].includes(o.purpose)).slice(-12).reverse().map(o=>`<button class="item flat-item" data-event="${o.event}"><span class="tag">${stamp(o.published)}</span><span>${esc(o.body.slice(0,100))}</span></button>`).join('')||empty('有结果交付时，会把来源和时间记在这里。')}</div>`;
  if(memTab==='long')html+=`<h2>近期摘要 <span>仅保存在本机</span></h2><div class="list">${D.chunks.slice(-10).reverse().map(c=>`<div class="item"><span class="ico">${ico('chat')}</span><div class="prose">${esc(c.summary)}<div class="d">${stamp(c.created)} · 来源 #${c.first_event}–${c.last_event}</div></div></div>`).join('')||empty('整理后会在这里保留可溯源的对话摘录。')}</div>`;
  return page('记忆与偏好','留在你设备上的偏好、规则和指令。可以查看、修改，也可以让助理在对话里检索。',tabs+html);
}
function paintMain(){
  if(!D)return;
  if(composing&&view==='chat'){deferredPaint=true;return}
  const openReviews=Array.from(document.querySelectorAll('[data-handoff][open]'),el=>el.dataset.handoff);
  const focused=document.activeElement, fid=focused?.id, val=focused?.value, pos=focused?.selectionStart;
  const oldTurn=focused?.closest('.chat-turn')?.id,oldControl=focusAnchor(focused),summary=focused?.closest('summary')?.parentElement.dataset.handoff;
  const sc=$('#scroll'),stay=sc&&sc.scrollHeight-sc.clientHeight-sc.scrollTop>90,top=sc?.scrollTop;
  const cal=$('#calBody')?.scrollTop, pageTop=$('.page')?.scrollTop,instr=$('#instr'),instructionDraft=instr?.value;
  $('#main').innerHTML=({chat,schedule,inbox,ideas,team,memory,tasks:Personal.tasks,find:Personal.find,mine:Personal.mine,apps:Personal.connectors})[view]();
  for(const id of openReviews){const el=$(`[data-handoff="${id}"]`);if(el)el.open=true}
  if($('#scroll')){
    $('#scroll').scrollTop=stay?top:$('#scroll').scrollHeight;
    const scroll=$('#scroll'),jump=$('.p-latest');
    scroll.onscroll=()=>{if(jump)jump.hidden=scroll.scrollHeight-scroll.clientHeight-scroll.scrollTop<100};
    scroll.onscroll();
    autosize();progress();
  }
  if($('#calBody'))$('#calBody').scrollTop=cal??Math.max(0,(new Date().getHours()-5)*44);
  if($('.page'))$('.page').scrollTop=pageTop||0;
  if($('#instr')&&instructionDraft!==undefined&&instr.dataset.saved!== 'yes')$('#instr').value=instructionDraft;
  if(fid&&['input','instr','search','findInput'].includes(fid)&&document.getElementById(fid)&&!modal){
    const el=document.getElementById(fid);el.focus({preventScroll:true});
    if(fid!=='input'&&fid!=='search'&&val!==undefined)el.value=val;
    if(pos!=null)el.setSelectionRange(pos,pos);
  }
  if(oldTurn&&!modal&&document.activeElement===document.body){
    const target=(summary&&$(`[data-handoff="${summary}"] summary`))||(oldControl&&$(oldControl))||document.getElementById(oldTurn);
    target?.focus({preventScroll:true});
  }
  observeChat();
}
function paintKernel(){
  const el=$('#kernel');el.hidden=!kernel;if(!kernel)return;
  const b=kTab==='inbox'?['P0','P1','P2','P3'].map(l=>`<div class="k-lane"><div class="k-lane-h"><span class="lane ${l}">${l}</span>${({P0:'马上处理',P1:'短时合并',P2:'定时整理',P3:'只记一下'})[l]}</div>
    ${D.inbox.filter(e=>e.lane===l).slice(-8).reverse().map(e=>`<div class="env"><span class="w">${e.weight}</span><div class="l">${esc(e.body.slice(0,70))}<small>${e.kind} · ${esc(e.outcome)}</small></div></div>`).join('')||'<div class="k-empty">空</div>'}</div>`).join(''):
    D.outbox.slice(-40).reverse().map(o=>`<div class="ob"><div class="top"><span class="exit ${o.exit}">${EXIT[o.exit]}</span><span class="p">${o.purpose}</span></div><div class="s">${esc(o.body.slice(0,120))}</div><div class="r">${esc(o.reason)} · ${o.displayed?'客户端已显示':o.published?'已发布':'未发布'}</div></div>`).join('')||empty('还没有出站记录');
  el.innerHTML=`<div class="k-h"><b>内核视图</b><p>本机事件和决策的实时记录</p></div><div class="k-tabs"><button data-ktab="inbox" aria-selected="${kTab==='inbox'}">Inbox · ${D.inbox.length}</button><button data-ktab="outbox" aria-selected="${kTab==='outbox'}">Outbox · ${D.outbox.length}</button><button class="kb space" data-kernel aria-label="关闭内核视图">${ico('close')}</button></div><div class="k-b">${b}</div>`;
}
function focusAnchor(el){
  const root=el?.closest('#side,#main,#kernel,#sheet');
  if(!root||!el.matches('button'))return null;
  const attrs=Array.from(el.attributes).filter(a=>a.name.startsWith('data-'));
  if(attrs.length)return '#'+root.id+' button'+attrs.map(a=>`[${a.name}="${CSS.escape(a.value)}"]`).join('');
}
function render(){
  const anchor=focusAnchor(document.activeElement);
  paintSide();paintMain();paintKernel();
  if(modal&&!['follow','track','picker','connection','persona','memory','newfollow','prefs','action','dsh','windows','model','agenda','precheck','scopeSource','proposal','addSkill','phonePair','phoneRoute','coldWatch'].includes(modal.kind)&&!(modal.kind==='phoneEntry'&&($('#phoneStart')?.matches(':focus-within')||$('#phoneStart [name=token]')?.value||$('#phoneStart [name=confirm]')?.checked))){
    repaintPanel();
  }else if(modal&&$('#activeTask'))$('#activeTask').innerHTML=Desk.live();
  if(anchor&&document.activeElement===document.body)$(anchor)?.focus({preventScroll:true});
}
let trail=[];
function openSheet(kind,id,slot){
  if(!modal){
    trail=[];returnFocus=side?'#main [data-menu]':focusAnchor(document.activeElement);
  }else if(['panel','week','delivery','evidence','turn','track','follow','privacy','member','chattools','tools','privateChannels','mySuggestions','scopeSource'].includes(modal.kind)){
    const earlier=trail.findIndex(h=>h.state.kind===kind&&h.state.id===id);
    if(earlier>=0)trail=trail.slice(0,earlier);
    else trail.push({state:modal,scroll:$('.sheet-b')?.scrollTop,focus:focusAnchor(document.activeElement)});
  }
  modal={kind,id,slot};side=false;paintSide();paintSheet();$('#app').inert=true;
  observeChat();
  ($('#findInput')||$('#sheet [data-close]'))?.focus({preventScroll:true});
}
function backSheet(){
  const prev=trail.pop();
  if(!prev)return closeSheet();
  modal=prev.state;paintSheet();
  $('.sheet-b').scrollTop=prev.scroll||0;
  ((prev.focus&&$(prev.focus))||$('#findInput')||$('#sheet [data-close]'))?.focus({preventScroll:true});
}
function repaintPanel(){
  if(!modal)return;
  const el=document.activeElement, focus=focusAnchor(el), id=el?.id;
  const scroll=$('.sheet-b')?.scrollTop,cal=$('#calBody')?.scrollTop;
  const instr=$('#instr')?.value, pos=el?.selectionStart;
  if(composing&&['findInput','search','instr'].includes(id))return;
  paintSheet();
  $('.sheet-b').scrollTop=scroll||0;
  if($('#calBody')&&cal!=null)$('#calBody').scrollTop=cal;
  if($('#instr')&&instr!==undefined)$('#instr').value=instr;
  if(['findInput','search','instr'].includes(id)){
    const target=document.getElementById(id);
    target?.focus({preventScroll:true});
    if(target&&pos!=null)target.setSelectionRange(pos,pos);
  }else if(focus)$(focus)?.focus({preventScroll:true});
}
function closeSheet(){
  if($('#phoneStart [name=token]'))$('#phoneStart [name=token]').value='';
  if($('#cloudKey'))$('#cloudKey').value='';
  if($('#dshKey'))$('#dshKey').value='';
  trail=[];modal=null;$('#sheet').replaceChildren();$('#sheet').inert=true;$('#sheet').classList.remove('open');$('#scrim').classList.remove('open');$('#app').inert=false;
  if(view==='chat'&&location.hash!=='#chat')history.replaceState(null,'','#chat');
  if(returnFocus)$(returnFocus)?.focus({preventScroll:true});returnFocus=null;
  observeChat();flushReceipts();
}
const field=(label,html)=>`<label class="p-field">${label}${html}</label>`;
function dshSheet(ticket){
  if(D.calculator?.isolated)return '<p class="note">此工作区没有接入 DSH Worker。可在对话页查看模型设置。</p>';
  const a=D.agents.dsh,off=D.settings.disabled.includes('dsh');
  if(!a.key_source)return '<p>当前运行的是旧版本服务。请重启 Relay，再刷新本页。</p>';
  const managed=a.custom_endpoint||a.key_source==='environment';
  return `<div class="body-block"><div class="handle">${tile('dsh')}<b>${a.cli?'已找到本机 dsh':'还没找到本机 dsh'}</b></div>
    ${a.cli?'':`<p>在终端安装后刷新本页。如果已经安装，请在能运行 <code>dsh --version</code> 的终端启动 Relay。</p><pre>npm install -g @deepseek-ai/dsh</pre>`}
    <p>${a.key_source==='environment'?'使用启动环境中的密钥':a.key_source==='workspace'?'已保存本机密钥':'尚未配置 API Key'}${off?' · 成员已暂停，请先在团队页启用':''}</p></div>
    ${a.problem?`<p>${esc(a.problem)}</p>`:''}
    ${managed?`<p>${a.custom_endpoint?'自定义网关由 DEEPSEEK_BASE_URL 和 DEEPSEEK_API_KEY 配对管理；不会使用本页保存的官方密钥。':'若要更换密钥，请修改启动环境中的 DEEPSEEK_API_KEY 后重启 Relay。'}</p>`:
    `<form id="dshForm" autocomplete="off">${field(a.has_saved?'更换 DeepSeek API Key':'DeepSeek API Key','<input id="dshKey" class="p-input" type="password" required maxlength="512" autocomplete="off" spellcheck="false">')}
    <p class="note">在 <a href="https://platform.deepseek.com/api_keys" target="_blank" rel="noreferrer">DeepSeek 开放平台</a> 创建密钥。桌面版登录不等于 API 授权。密钥仅保存在当前工作区的本机私有文件，不写入对话；保存不会调用模型。</p>
    <button class="btn pri">保存到本机</button></form>`}
    <div class="actions">${a.key_source!=='missing'&&!a.custom_endpoint?'<button class="btn" data-dsh-op="verify">验证官方密钥</button>':''}
    ${a.has_saved?'<button class="btn" data-dsh-op="forget">移除本机密钥</button>':''}</div>
    <p id="dshStatus" role="status" class="note">${a.key_source!=='missing'&&!a.custom_endpoint?'验证只向官方查询模型列表，不提交对话或生成内容。':''}</p>
    ${ticket?`<button class="btn sm" data-ticket="${ticket}">返回原任务 T-${ticket}</button>`:a.ready&&!off?'<button class="btn sm" data-at="dsh">在对话中 @dsh</button>':''}`;
}
async function dshAction(op){
  const pane=modal;if(pane?.kind!=='dsh'||pane.saving)return;
  if(op==='forget'&&!confirm('从当前 Relay 工作区移除本机密钥？这不会撤销 DeepSeek 平台上的 Key。'))return;
  pane.saving=true;const status=$('#dshStatus'),input=$('#dshKey');
  status.textContent=op==='verify'?'正在向 DeepSeek 查询模型列表…':'正在保存更改…';
  try{
    // Bypass the general command retry map: it keeps serialized payloads.
    await api('credentials/dsh',op==='save'?{op,key:input.value}:{op});
    if(input)input.value='';
    if(op!=='verify'){await refresh(true);if(modal===pane)paintSheet()}
    if(modal===pane)$('#dshStatus').textContent=op==='verify'?'官方接口已接受密钥。任务仍需单独批准，余额与执行结果以实际调用为准。':
      op==='save'?'密钥已保存。不需要重启；保存不会自动派单。':'已移除本机密钥。';
  }catch(e){if(modal===pane)status.textContent=e.message==='Failed to fetch'?'没有收到服务回执，请检查 Relay 是否在运行。':e.message}
  finally{pane.saving=false}
}
async function openReview(event){
  openSheet('review',event);
  const pane=modal;
  try{
    const res=await calcFetch('/api/reviews/'+event,{headers:{'X-Relay-Session':D.session}});
    const review=await res.json();
    if(!res.ok)throw new Error(review.error);
    pane.review=review;
  }catch(e){pane.error=e.message==='Failed to fetch'?'暂时无法读取审批原文。':e.message}
  if(modal===pane)paintSheet();
}
async function chooseWindow(){
  if(busy||!D.calculator?.picker)return;
  if(attachment||quoteTo||replyTo)return toast('请先移除附件或引用，再切换窗口。');
  if(D.tickets.some(t=>t.agent==='freefall'&&t.stage==='approval'))return toast('请先处理对话里的计算器授权。');
  openSheet('windows');
  const current=modal;
  current.previous=D.calculator.grant||0;
  try{
    const res=await calcFetch('/api/windows',{headers:{'X-Relay-Session':D.session},signal:AbortSignal.timeout(8000)});
    const result=await res.json();
    if(!res.ok)throw Error(result.error||'暂时无法列出窗口。');
    current.list=result;
  }catch(e){
    current.error=e.name==='TimeoutError'?'查找窗口超时，请重试。':e.message;
  }
  if(current===modal){
    paintSheet();
    $('#sheet [data-window-option],#sheet [data-windows]')?.focus({preventScroll:true});
  }
}

function windowChoices(m){
  if(!m.list&&!m.error)return '<p role="status" class="note">正在查找可用窗口…</p>';
  const rows=m.list?.items||[];
  const choices=rows.map((w,index)=>`<button type="button" data-window-option="${index}" aria-pressed="false">
    <span><strong>${esc(w.app)}</strong><small>窗口 ${w.number}</small></span>
    <bdi>${esc(w.title||'未命名窗口')}</bdi></button>`).join('');
  const refresh='<button class="text-link" data-windows>刷新列表</button>';
  return `<div class="window-picker">
    <div class="window-summary"><b>${rows.length?'可共享的窗口 · '+rows.length:'没有可选窗口'}</b>${refresh}</div>
    ${choices?`<div class="window-options" role="group" aria-label="选择一个窗口">${choices}</div>`:
      `<p class="note" role="status">${esc(m.error||'打开下方支持的应用，让窗口在当前桌面可见，然后刷新列表。')}</p>`}
    ${m.list?`<details><summary>支持的应用</summary><p class="note">${esc(m.list.apps.join('、'))}</p></details>`:''}
    ${choices?`<p class="note">只在提问时读取所选窗口的一帧画面，由本机模型处理。窗口缩为缩略图时或显示指引时，会将应用带到前台，不会点击或输入。</p>
      <p class="window-warning">授权覆盖此窗口内切换的标签页。无法自动识别密码框，请避开敏感内容。</p>
      <p class="note">${m.previous?'更换窗口后原授权失效。':''}刷新页面、断开或闲置 ${Math.ceil(D.calculator.idle/60)} 分钟后需要重新授权。</p>
      <div class="actions"><button class="btn pri" data-share="share_session" disabled>本页允许只读</button>
      <button class="btn" data-share="share_once" disabled>仅下一次</button></div>`:''}
  </div>`;
}

function personalBackground(info){
  const facts=D.personal?.background||[];
  if(!facts.length)return '';
  return `<details class="background-choice"><summary>可选 · 仅在相关时使用选定的个人背景</summary>
    <p class="note">只将勾选的原话或偏好发给本页所选模型。默认不发送。修改或忘记后需重新选择，最多 12 条。</p>
    <div style="max-height:16rem;overflow:auto">${facts.map((r,i)=>`<label class="model-choice"><input type="checkbox" name="background" value="${i}"><span>${r.kind==='note'?'偏好':'原话'} · ${esc(r.body)}</span></label>`).join('')}</div></details>`;
}
function modelSettings(info){
  const cloud=info.version!=='local', sending=modal?.id==='send';
  modal.background=D.personal?.background||[];
  if(sending&&info.saved&&!cloud&&!modal.full){
    return `<form id="modelForm" class="first-use" autocomplete="off">
      <h3 class="result-title">本页使用 DeepSeek 吗？</h3>
      <p>发送本页的新消息、相关文字上下文、工具定义、计算结果和执行状态。附件和应用资料另行处理。</p>
      <input type="hidden" name="provider" value="saved">
      ${personalBackground(info)}
      <label class="model-choice"><input name="visual" type="checkbox"><span>另外允许上传目标窗口的画面、控件、读数和测试文档内容。操作电脑还要单独确认。</span></label>
      <p class="note">闲置 ${Math.ceil(D.calculator.idle/60)} 分钟后失效。每次授权最多 48 次请求，预估上限 ¥2，以实际账单为准。DSH 单次确认，共用额度。</p>
      <div class="actions"><button class="btn pri" id="firstConsent">允许本页文字并发送</button><button type="button" class="btn" data-model-off>仅用本机并发送</button></div>
      <button type="button" class="text-link" data-more-model>其他模型与设置</button>
    </form><p id="modelStatus" role="status" class="note"></p>`;
  }
  const options=(info.saved?'<option value="saved">DeepSeek Flash · 主模型（已保存密钥）</option>':'')+
    '<option value="deepseek">DeepSeek Flash · 临时密钥</option><option value="openai">OpenAI GPT-4.1 · 临时密钥</option>';
  return `${sending?'<p>本页首次使用 DeepSeek，请确认允许发送的数据。未确认前，草稿留在本机。</p>':''}<p>当前使用 ${esc(info.model)}${cloud?(info.visual?' · 云端文字与桌面':' · 仅云端文字'):' · 仅本机'}。</p>
    ${cloud?`<p class="note">本次授权已请求 ${info.requests} 次，预留及估算 ${info.currency} ${(info.estimate/1e6).toFixed(4)}。</p><button class="btn" data-model-off>关闭云端并停止当前任务</button>`:''}
    <form id="modelForm" autocomplete="off">
      ${field('模型服务',`<select class="p-input" name="provider">${options}</select>`)}
      <div id="cloudKeyBox" ${info.saved?'hidden':''}>${field('仅本页使用的 API Key',`<input id="cloudKey" type="password" class="p-input" autocomplete="off" spellcheck="false" maxlength="512" ${info.saved?'disabled':'required'}>`)}</div>
      <label class="model-choice"><input name="text" type="checkbox" required><span>允许向所选服务商发送此后本页的新消息、相关文字上下文、工具定义、计算结果和执行状态。</span></label>
      ${personalBackground(info)}
      <label class="model-choice"><input name="visual" type="checkbox"><span>另允许发送目标窗口画面、控件、读数和 Relay 测试文档内容，供云端规划。桌面操作仍需单独授权。</span></label>
      ${D.operations?.local?'<label class="model-choice"><input name="fallback" type="checkbox"><span>仅文字授权下，若本次第一条请求因额度不足未发送，允许本机接手问答和计算。已派发任务不切换。</span></label>':''}
      <p class="note">按量计费，每次授权最多 48 次请求。DeepSeek 预估上限 ¥2，OpenAI 预估上限 US$0.50。以实际账单为准。DSH 文字委托需另行批准，共用本页 DeepSeek 预算。保存设置不会调用模型。</p>
      <p class="note">仅本页有效，闲置 ${Math.ceil(D.calculator.idle/60)} 分钟后过期。更新会停止本页未完成的 Mori 任务。已发送的数据和完成的操作无法撤回。</p>
      <div class="actions"><button class="btn pri">${sending?'允许本页并发送':'允许本页使用云端'}</button>${!cloud?'<button type="button" class="btn" data-model-off>'+(sending?'仅用本机并发送':'本页仅用本机')+'</button>':''}</div>
    </form><p id="modelStatus" class="note" role="status"></p>`;
}
async function setModel(form){
  const pane=modal;
  if(pane?.kind!=='model'||pane.saving)return;
  const request={provider:'local',version:pane.version};
  if(form){
    const {provider,text,visual}=form.elements;
    const saved=provider.value==='saved';
    Object.assign(request,{provider:saved?'deepseek':provider.value,source:saved?'saved':'temporary',
      text:form.classList.contains("first-use")||text.checked,visual:visual.checked,key:saved?'':$('#cloudKey').value});
    if(form.elements.fallback?.checked)request.fallback=true;
    request.background=[...form.querySelectorAll('input[name=background]:checked')].map(el=>{
      const {kind,ref,revision}=pane.background[+el.value];
      return {kind,ref,revision};
    });
    if($('#cloudKey'))$('#cloudKey').value='';
  }
  pane.saving=true;
  try{
    if(form||pane.version!=='local')await api('model',request);
    modelLocal=!form;
    const resume=modal===pane&&pane.resume;
    if(modal===pane)closeSheet();
    await refresh(true);
    if(resume&&((form&&D.operations.model.version!=='local')||(!form&&D.operations.model.version==='local')))resume();
    else toast(form?'本页已授权，发送新消息时生效':'本页仅使用本机模型');
  }catch(e){if(modal===pane)$('#modelStatus').textContent=e.message==='Failed to fetch'?'未收到回执，请刷新查看。':e.message}
  finally{pane.saving=false}
}

function paintSheet(){
  if(!modal)return;
  const {kind,id}=modal;let title='',b='';
  const custom=Controls.sheets(kind,id)||Desk.sheets(kind,id)||Personal.sheets(kind,id);
  if(kind==='precheck')modal.version=D.operations?.model?.version;
  if(custom){[title,b]=custom}
  else if(kind==='model'&&D.operations?.model){
    modal.version=D.operations.model.version;
    title='模型与数据';b=modelSettings(D.operations.model);
  }else if(kind==='windows'){
    title= D.calculator.grant?'切换窗口':'选择窗口';b=windowChoices(modal);
  }else if(kind==='persona'){
    title='定制主助理';b=`<form id="personaForm"><div class="p-preview">${avatar(68)}<b>${esc(D.settings.name)}</b><span>${esc(D.settings.handle)}</span></div>
      ${field('助理名字',`<input class="p-input" name="name" required maxlength="16" value="${esc(D.settings.name)}">`)}
      ${field('称呼',`<input class="p-input" name="handle" required maxlength="25" value="${esc(D.settings.handle)}">`)}
      <input type="hidden" name="theme" value="${D.settings.theme}"><div class="swatches">${Object.entries(THEMES).map(([k,v])=>`<button type="button" class="swatch" data-theme="${k}" aria-pressed="${D.settings.theme===k}" style="--c:${v.bg}"><i></i>${v.label}</button>`).join('')}</div><button class="btn pri">保存形象</button></form>`;
  }else if(kind==='turn'){
    title='答复与处理详情';b=turnHistory(id,modal.slot);
  }else if(kind==='chattools'){
    title='更多';b=`<div class=\"member-picker\"><button data-attach>${ico('plus')} 附加文本文件 · 32 KB 以内</button><button data-picker>${ico('tray')} 从应用选择</button><button data-open=\"mention\">${ico('at')} 指定 Agent</button><button data-track>${ico('clock')} 关注变化</button>${unified()?'<button data-isolate>仅本条不关联历史</button>':''}</div>`;
  }else if(kind==='dsh'){
    title='接入 DSH Worker';b=dshSheet(id);
  }else if(kind==='newfollow'){
    title='添加跟进';b=`<form id="followForm">${field('什么时候找你',`<select name="kind" class="p-input"><option value="reminder">到点提醒我</option><option value="daily">每天提醒我</option><option value="weekdays">工作日提醒</option><option value="weekly">每周提醒</option><option value="routine">工作日自动整理来信</option><option value="watch">来信包含关注词时</option></select>`)}
      ${field('<span id="whatLabel">提醒事项</span>','<input name="title" class="p-input" required maxlength="300" placeholder="例如：提交周报">')}
      ${field('<span id="whenLabel">提醒时间</span>',`<input class="p-input" type="datetime-local" required name="date" value="${localInput(new Date(Date.now()+3600000))}">`)}
      ${Personal.watchOptions()}<p class="note" id="followHint">关闭网页不会影响提醒；本机服务需保持运行。</p><div class="actions"><button class="btn pri">登记跟进</button></div></form>`;
  }else if(kind==='memory'){
    const m=id&&byId('memory',id);title=m?'编辑记忆':'新建记忆';
    b=id&&!m?'<p class="note">偏好已到期或被删除。</p>':`<form id="noteForm" data-revision="${esc(m?.revision||'')}">${field('希望助理记住什么？',`<textarea class="p-input" name="body" required maxlength="4000">${esc(m?.body||'')}</textarea>`)}
      ${field('有效至（选填）',`<input type="datetime-local" name="until" class="p-input" value="${m?.expires?localInput(new Date(m.expires*1000)):''}">`)}
      <p class="note">留空会长期保留。设置期限后，Mori 到期自动忘记这条偏好，已登记的提醒仍会送达。</p>
      <button class="btn pri">保存记忆</button>${m?`<button type="button" class="btn" data-forget="${m.id}" data-revision="${esc(m.revision)}">忘记这条</button><p class="note">停止召回并撤下关联建议。原始对话、应用原文和已外发内容仍保留。</p>`:""}</form>`;
  }else if(kind==='activity'){
    title=D.settings.name+' 在做什么';b=(D.tickets.length?D.tickets.slice().reverse().map(ticketBtn).join(''):empty('没有正在执行的任务。'))+
      '<h3>已登记的跟进</h3>'+D.follows.filter(f=>!['ended','cancelled'].includes(f.status)).map(f=>`<button class="act flat-item" data-follow="${f.id}">${ico('clock')}<div>${esc(f.title)}<div class="d">${stamp(f.due)}</div></div></button>`).join('');
  }else if(kind==='action'){
    title='准备对外办理';b=D.calculator?.isolated?'<p class="note">验收工作区未连接发信或代码仓库账户。可以先让本机模型起草内容。</p>':`<form id="actionForm">${field('要办理的事','<select class="p-input" name="kind"><option value="email">发送一封邮件</option><option value="pull_request">从已有分支创建草稿 PR</option></select>')}
      <div id="mailFields">${field('收件人','<input type="email" name="to" class="p-input" required>')}</div>
      <div id="prFields" hidden>${field('来源分支','<input class="p-input" name="head" disabled>')}${field('目标分支','<input class="p-input" name="base" value="main" disabled>')}</div>
      ${field('标题','<input class="p-input" name="title" maxlength="200" required>')}${field('正文','<textarea class="p-input" name="body" maxlength="16000" required></textarea>')}
      <p class="note">下一步只生成审批卡，不发信、不创建 PR。未配置对应账户时不会提交。</p><div class="actions"><button class="btn pri">准备审批</button></div></form>`;
  }else if(kind==='ticket'){
    const t=byId('tickets',id),a=D.agents[t.agent];title=`T-${id} · ${STAGE[t.stage]}`;
    const pending=D.inbox.findLast(e=>e.ticket===id&&e.outcome==='需要你');
    const turn=pending&&D.conversation.find(row=>row.replies?.some(r=>r.event===pending.id));
    const reply=turn?.replies.find(r=>r.event===pending.id);
    b=`<div class="handle">${tile(t.agent)}<b>${esc(a?.name||(t.agent==='action'?'本机通道':'团队汇总'))}</b></div><p class="body-block prose">${esc(t.title)}</p>
      ${t.stage==='approval'&&pending?reviewHTML(t,pending.id,chatIndex().files.get(turn?.event), ''):
        t.prompt?`<details class="body-block"><summary>本次提交的完整文本</summary><pre>${esc(t.review_text||t.prompt)}</pre></details>`:''}
      ${reply&&t.stage==='blocked'?replyHTML(turn,reply):''}
      ${t.result?`<h3>成员回报</h3><p class="prose">${esc(t.result)}</p>`:''}
      ${pending&&(t.stage==='failed'||t.stage==='blocked'&&!reply)?`<div class="actions">${(t.agent==='action'||t.agent==='freefall'?[]:[['retry','重新准备审批']]).concat([['reject','不再处理']]).map(([k,l],i)=>`<button class="btn ${i?'':'pri'}" data-decide="${k}" data-id="${id}" data-review="${pending.id}">${l}</button>`).join('')}</div>`:''}
      ${t.stage==='blocked'?`<p class="note">${esc(a.setup)}</p>`:''}
      ${!D.calculator?.isolated&&t.agent==='dsh'&&t.stage==='failed'?`<button class="btn sm" data-open="dsh" data-origin-ticket="${id}">配置 DSH Worker</button>`:''}
      ${a&&t.agent!=='freefall'?`<button class="btn sm" data-continue="${id}">在这件事上追加要求</button>`:''}
      ${t.result&&t.stage==='done'?`<button class="btn sm" data-export="${id}">下载交付正文</button>`:''}
      ${t.parent?`<h3>所属任务</h3>${ticketBtn(byId('tickets',t.parent))}`:''}
      ${D.tickets.filter(c=>c.parent===t.id).map(ticketBtn).join('')}<h3>来龙去脉</h3>${D.inbox.filter(e=>e.ticket===t.id).map(e=>`<p class="receipt-body">${stamp(e.created)} · ${esc(e.kind)}<br>${esc(e.body.slice(0,180))}</p>`).join('')}`;
  }else if(kind==='review'){
    title='审批原文';
    const r=modal.review;
    b=r?`<p class="note">T-${r.ticket} · ${r.approved_by?'已批准 · 第 '+r.attempt+' 次执行授权':'未批准'}</p>
      ${r.target?`<p class="body-block">提交目标：${esc(r.target)}</p>`:''}<pre class="body-block prose">${esc(r.prompt)}</pre>`:
      `<p class="note">${esc(modal.error||'正在读取审批原文…')}</p>`;
  }else if(kind==='event'){
    const e=byId('inbox',id);title='事件详情';b=`<p>${esc(e.source)} · ${stamp(e.created)}</p><p class="body-block prose">${esc(e.body)}</p><h3>${esc(e.outcome)}</h3><p>${esc(e.reason||'已记录到本机')}</p>
    ${e.review?`<button class="btn sm" data-review-event="${e.review}">查看当时的审批原文</button>`:''}
    ${D.evals.filter(v=>v.event===e.id).map(v=>`<p>${esc(v.horizon)} · ${esc(v.reason)}</p>`).join('')}
    ${D.outbox.filter(o=>o.event===e.id||D.refs.some(r=>r.event===e.id&&r.outbox===o.id)).map(o=>`<p class="note">${EXIT[o.exit]} · ${o.displayed?'客户端已显示':o.published?'已发布':'未发布'}</p>`).join('')}${e.ticket?ticketBtn(byId('tickets',e.ticket)):''}`;
  }else if(kind==='mention'){
    title='指定成员';b=`<p class="muted">选好成员后，再写下要交办的事。</p><div class="member-picker">${Object.entries(D.agents).map(([k,a])=>{
      const off=D.settings.disabled.includes(k),ready=a.ready&&!off;
      return `<button ${ready?`data-at="${k}"`:k==='dsh'?'data-open="dsh"':`data-member="${k}"`}>${tile(k,true)}<span><b>${esc(a.name)}</b><small>${AG[k][3]}</small></span><span class="picker-next">${off?'已暂停':ready?'选择':'接入说明'}</span>${ico('chev')}</button>`;
    }).join('')}</div>`;
  }else if(kind==='member'){
    const a=D.agents[id],off=D.settings.disabled.includes(id);
    title=a.name;b=`<div class="handle">${tile(id,true)}<div><b>${AG[id][3]}</b><p class="muted">${AG[id][2]}</p></div></div>
      <div class="body-block"><b>${off?'派单已暂停':a.ready?'已检测到配置':'还没有接入'}</b><p>${esc(a.setup)}</p></div>
      ${off?'<button class="btn" data-nav="team">到团队页允许派单</button>':a.ready?`${['freefall','local'].includes(id)?'':'<p class="note">首次执行才会验证账号与额度。</p>'}<button class="btn pri" data-at="${id}">在对话中 @${id}</button>`:''}`;
  }else if(kind==='sources'){
    title='接入真实来信';b=`<p>让已有自动化把邮件、日历变更、IM 或订阅事件投到本机。相同来源和事件编号只处理一次，来信正文不能批准任务。</p>
      <div class="body-block"><code>POST /api/events</code><pre>{"kind":"mail.in","source":"工作邮箱","key":"来源的唯一编号","thread":"邮件线程编号","text":"邮件正文"}</pre></div>
      <p>使用本机数据目录中的 <code>source-token</code> 作为 Bearer 令牌，不要粘贴到对话。也可在终端用 <code>python3 -m relay.ingest --help</code> 导入真实邮件或日历文件。</p>`;
  }else if(kind==='prefs'){title='主动提醒上限';b=`<form id="prefsForm">${field('每日条数（0–30）',`<input class="p-input" name="limit" type="number" min="0" max="30" value="${D.settings.limit}" required>`)}<p class="note">另有每小时 3 条上限；超出进简报。审批、到点提醒和明确托付的关注不受限。</p><div class="actions"><button class="btn pri">保存上限</button></div></form>`}
  else if(kind==='caltools'){title='日历设置';b=scheduleTools()}
  $('#sheet').classList.toggle('wide-sheet',kind==='week'||kind==='panel'&&['team','inbox','memory','ideas'].includes(id));
  $('#sheet').innerHTML=`<div class="sheet-h">${trail.length?'<button class="ib" data-sheet-back aria-label="返回">'+ico('back')+'</button>':''}<h2 id="sheet-title">${esc(title)}</h2><button class="ib x" data-close aria-label="关闭">${ico('close')}</button></div><div id="activeTask">${Desk.live()}</div><div class="sheet-b">${b}</div>`;
  if($('#calendarBind'))Desk.bindTime($('#calendarBind'));
  if($('#calBody'))$('#calBody').scrollTop=Math.max(0,(new Date().getHours()-5)*44);
  $('#sheet').inert=false;$('#sheet').classList.add('open');$('#scrim').classList.add('open');observeChat();
}
function nav(v){
  if(!NAV.some(n=>n[0]===v))return;
  if(v==='chat'){closeSheet();view='chat';render();return}
  history.replaceState(null,'','#'+v);
  openSheet('panel',v);
}
function autosize(){const el=$('#input');if(el){el.style.height='auto';el.style.height=Math.min(el.scrollHeight,140)+'px'}}
document.addEventListener('compositionstart',e=>{if(['input','findInput','search','instr'].includes(e.target.id))composing=true});
document.addEventListener('compositionend',e=>{composing=false;if(['findInput','search'].includes(e.target.id))repaintPanel();if(deferredPaint){deferredPaint=false;setTimeout(paintMain,0)}});
document.addEventListener('input',e=>{
  if(e.target.form?.id==='calendarBind')Desk.bindTime(e.target.form);
  if(e.target.id==='input'){
    draft=e.target.value;
    const where=$('#chatForm .where');if(where)where.outerHTML=Desk.scope();
    const binding=replyBinding();$('#replyBinding').hidden=!binding;$('#replyBinding button').textContent=binding+' · 取消引用';
    $('#send').disabled=busy||!draft.trim();autosize();
  }
  if(e.target.id==='findInput'){Personal.setQuery(e.target.value);repaintPanel()}
  if(e.target.id==='search'){search=e.target.value;repaintPanel()}
});
document.addEventListener('change',e=>{
  if(e.target.id==='attachFile'&&e.target.files[0]){
    const f=e.target.files[0],event=+e.target.dataset.for;if(f.size>32768){toast('文件超过 32 KB，请选择相关的文本节选。');return}
    f.arrayBuffer().then(bytes=>{const body=new TextDecoder('utf-8',{fatal:true}).decode(bytes);if(!body.trim()||body.includes('\0'))throw Error();
      if(event)return Personal.supply(event,{attachment:{name:f.name,body}});
      attachment={name:f.name,body};paintMain();$('#input')?.focus()}).catch(()=>toast('无法读取，请选择 UTF-8 纯文本文件。'));
  }
  if(e.target.matches('.first-use [name=visual]'))$('#firstConsent').textContent=e.target.checked?'允许本页文字与窗口并发送':'允许本页文字并发送';
  if(e.target.matches('#modelForm [name=visual]')){
    const f=e.target.form.elements.fallback;
    if(f){f.disabled=e.target.checked;if(f.disabled)f.checked=false}
  }
  if(e.target.matches('#modelForm select')){
    const saved=e.target.value==='saved',input=$('#cloudKey');
    input.value='';input.disabled=saved;input.required=!saved;$('#cloudKeyBox').hidden=saved;
    $('#modelForm').elements.text.checked=$('#modelForm').elements.visual.checked=false;
    for(const box of $('#modelForm').querySelectorAll('[name=background],[name=fallback]'))box.checked=box.disabled=false;
  }
  if(e.target.matches('#actionForm select')){
    const mail=e.target.value==='email';$('#mailFields').hidden=!mail;$('#prFields').hidden=mail;
    for(const el of $('#actionForm').querySelectorAll('[name=to],[name=head],[name=base]')){el.disabled=(el.name==='to')!==mail;el.required=!el.disabled}
  }
  if(e.target.matches('#followForm select[name=kind]')){const watch=e.target.value==='watch';$('#watchOptions').hidden=!watch;$('#whatLabel').textContent=watch?'来信中要匹配的关键词':'提醒事项';$('#whenLabel').textContent=watch?'关注截止时间':'提醒时间';
    $('#followHint').textContent=watch?'仅匹配已接入的事件源，不会自行查询网络行情。':'关闭网页不会影响提醒；本机服务需保持运行。'}
});
document.addEventListener('submit',e=>{
  e.preventDefault();const f=e.target;
  if(f.id==='modelForm'){setModel(f);return}
  if(f.id==='dshForm'){dshAction('save');return}
  if(Controls.submit(f)||Desk.submit(f))return;
  const data=Object.fromEntries(new FormData(f));
  Personal.submit(f.id,data);
  if(f.id==='chatForm'&&draft.trim())Personal.send({text:draft.trim(),...(quoteTo?{reply_to:quoteTo}:replyTo?{ticket:replyTo}:{}),...(attachment?{attachment}:{})});
  if(f.id==='personaForm')act('settings',data,()=>{closeSheet();toast('已保存形象')});
  if(f.id==='actionForm'){act('chat',{mori:true,text:(data.kind==='email'?'准备发信：':'准备草稿 PR：')+data.title,external_action:data},()=>{Personal.click({home:''});toast('审批卡已生成，尚未提交')})}
  if(f.id==='prefsForm')act('settings',{limit:+data.limit},()=>{closeSheet();toast('已保存上限')});
  if(f.id==='instrForm')act('settings',{instructions:$('#instr').value},()=>{toast('指令已保存')});
  if(f.id==='noteForm'){
    const expires=data.until?Math.floor(+new Date(data.until)/1000):null;
    if(data.until&&(!Number.isFinite(expires)||expires*1000<=Date.now()||localInput(new Date(expires*1000))!==data.until))
      return toast('请填写有效的未来时间，或留空长期保留。');
    act('memory',{body:data.body,id:modal.id||null,revision:f.dataset.revision,expires},()=>{backSheet();toast('已保存记忆')});
  }
  if(f.id==='followForm'){const watch=data.kind==='watch',due=Math.floor(+new Date(data.date)/1000);
    act('chat',{mori:true,text:`${watch?'关注至':'提醒于'} ${data.date.replace('T',' ')}：${data.title}`,follow:{kind:watch?'watch':'reminder',due,title:data.title,app:watch?data.app:'',cadence:data.kind==='routine'?'weekdays':['daily','weekly','weekdays'].includes(data.kind)?data.kind:'',job:data.kind==='routine'?data.title:null}},()=>{closeSheet();toast('已登记到日程')})}
});
document.addEventListener('click',e=>{
  if(e.target.id==='scrim'){closeSheet();return}
  if(side&&!e.target.closest('#side,[data-menu]')){toggleNav(false);return}
  const b=e.target.closest('button');if(!b||!D)return;const d=b.dataset;
  if('sheetBack' in d){backSheet();return}
  if(Controls.click(d)||Desk.click(d)||Personal.click(d))return;
  if(d.nav){nav(d.nav);if(d.nav==='find')$('#findInput')?.focus()}
  else if('menu'in d||'closeNav'in d)toggleNav(!side);
  else if('close'in d)closeSheet();
  else if(d.open)openSheet(d.open,+d.originTicket||null);
  else if('moreModel' in d&&modal?.kind==='model'){modal.full=true;paintSheet()}
  else if('modelOff' in d)setModel(null);
  else if(d.dshOp)dshAction(d.dshOp);
  else if('attach'in d){closeSheet();const file=$('#attachFile');file.dataset.for=d.for||'';file.value='';file.click()}
  else if('detach'in d){attachment=null;paintMain()}
  else if(d.ticket||d.follow||d.event||d.note||d.member){const k=['ticket','follow','event','note','member'].find(k=>d[k]);openSheet(k==='note'?'memory':k,k==='member'?d[k]:+d[k])}
  else if(d.reviewEvent)openReview(+d.reviewEvent);
  else if(d.processTurn)openSheet('turn',+d.processTurn,+d.slot);
  else if(d.jump)Personal.locate('turn-'+d.jump);
  else if('windows' in d)chooseWindow();
  else if('windowOption' in d&&modal?.kind==='windows'&&!busy){
    const row=modal.list?.items[+d.windowOption];
    if(!row)return;
    modal.selection=row.token;
    for(const el of document.querySelectorAll('[data-window-option]'))el.setAttribute('aria-pressed',String(el===b));
    for(const el of document.querySelectorAll('[data-share]'))el.disabled=false;
  }
  else if(d.share&&modal?.kind==='windows'&&modal.selection&&!busy){
    const current=modal;
    act('decision',{choice:d.share,id:current.previous,review:current.selection},()=>{
      if(modal===current){nav('chat');$('#input')?.focus()}
    });
  }
  else if(d.at==='freefall'&&!unified()&&D.calculator?.picker)chooseWindow();
  else if(d.at==='freefall'&&!unified()){
    if(attachment||quoteTo||replyTo)return toast('请先移除附件或引用，再切换计算器。');
    calcSelected=true;nav('chat');$('#input').focus();
  }
  else if(d.fill||d.at||d.continue||d.quote){if(d.at)calcSelected=null;replyTo=+d.continue||null;quoteTo=+d.quote||null;draft=d.at?`${draft}${draft?' ':''}@${d.at} `:d.fill||draft;nav('chat');$('#input').focus()}
  else if('unreply'in d){replyTo=quoteTo=null;paintMain();$('#input').focus()}
  else if(d.group){group=d.group;filter='';repaintPanel()}
  else if('filter'in d){filter=d.filter;repaintPanel()}
  else if(d.mem){memTab=d.mem;repaintPanel()}
  else if(d.type){hiddenTypes.has(d.type)?hiddenTypes.delete(d.type):hiddenTypes.add(d.type);render()}
  else if('quiet'in d)act('settings',{quiet:!D.settings.quiet});
  else if(d.fop)act('follow',{id:+d.id,op:d.fop,expected:byId('follows',d.id).due},()=>{closeSheet();toast('跟进已更新')});
  else if(d.calcMode){
    if(attachment||quoteTo||replyTo)return toast('请先移除附件或引用，再切换计算器。');
    calcSelected=d.calcMode==='on';paintMain();$('#input')?.focus();
  }
  else if(d.ask||d.mark){
    const hint=d.mark&&D.calculator?.markers[d.mark]?.hint;
    const text=d.ask||(hint&&'帮我指出'+hint);
    if(text)Personal.send(unified()?{text}:{text,screen:true});
  }
  else if(d.retryQuestion)act('decision',{choice:'ask_again',id:+d.retryQuestion,review:+d.review},closeSheet);
  else if(d.saveAnswer){
    const item=byId('outbox',d.saveAnswer);
    if(item?.published)saveAnswer(item.id,item.body);
  }
  else if(d.decide)act('decision',{id:+d.id,choice:d.decide,review:+d.review},closeSheet);
  else if(d.export){const t=byId('tickets',d.export);if(t?.stage==='done')saveAnswer('T-'+t.id,t.result)}
  else if(d.agent)act('agent',{agent:d.agent,enabled:D.settings.disabled.includes(d.agent)});
  else if(d.process)act('process',{id:+d.process});
  else if(d.fb)act('feedback',{id:+d.fb,choice:d.choice},()=>toast('已记录，下次整理时生成观察规则'));
  else if(d.idea)act('idea',{id:+d.idea,choice:d.choice});
  else if(d.policy)act('policy',{id:+d.policy,mode:d.mode});
  else if('organize'in d)act('organize',{},()=>toast('已整理反馈，可在提议中查看'));
  else if(d.theme){const form=$('#personaForm');form.elements.theme.value=d.theme;form.querySelectorAll('[data-theme]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
    const old=S.persona;S.persona={...old,theme:d.theme};form.querySelector('.p-preview .avatar-wrap').outerHTML=avatar(68);S.persona=old}
  else if('kernel'in d){closeSheet();kernel=!kernel;side=false;paintSide();paintKernel();observeChat()}
  else if(d.ktab){kTab=d.ktab;paintKernel()}
});
document.addEventListener('keydown',e=>{
  if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'&&!modal&&D){e.preventDefault();nav('find')}
  if(e.key==='Escape'){if(modal)backSheet();else if(side)toggleNav(false);else if(kernel){kernel=false;paintKernel();paintSide();observeChat()}}
  if(e.key==='Enter'&&e.target.id==='input'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){e.preventDefault();$('#chatForm').requestSubmit()}
  if(e.key==='Tab'&&(modal||side)){const els=Array.from($(modal?'#sheet':'#side').querySelectorAll('button,a[href],input:not([type=hidden]),textarea,select,summary')).filter(el=>!el.disabled&&el.getClientRects().length);
    if(e.shiftKey&&document.activeElement===els[0]){e.preventDefault();els.at(-1)?.focus()}else if(!e.shiftKey&&document.activeElement===els.at(-1)){e.preventDefault();els[0]?.focus()}}
});
window.addEventListener('resize',()=>{if(side&&innerWidth>860)toggleNav(false);if(D&&(modal?.kind==='week'||modal?.kind==='panel'&&modal.id==='schedule'))repaintPanel()});
document.addEventListener('visibilitychange',()=>{if(!document.hidden){refresh(true);flushReceipts()}});

function saveAnswer(id,text){
  const url=URL.createObjectURL(new Blob([text],{type:'text/markdown;charset=utf-8'})),a=document.createElement('a');
  a.href=url;a.download=`Relay-${id}.md`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function progress(){
  for(const el of document.querySelectorAll('.calc-wait[data-since]')){
    const elapsed=Date.now()/1000-Number(el.dataset.since);
    const label=waitState(elapsed,el.dataset.phase);
    const span=el.querySelector('.phase');
    if(span.textContent!==label) span.textContent=label;
    const stop=el.querySelector('button');
    if(stop)stop.hidden=false;
  }
}
window.addEventListener('pagehide',()=>{
  const grant=D?.calculator?.grant;
  if(grant) calcFetch('/api/decision',{method:'POST',keepalive:true,
    headers:{'Content-Type':'application/json','X-Relay-Session':D.session},
    body:JSON.stringify({request_id:crypto.randomUUID(),choice:'disconnect',id:0,review:grant})}).catch(()=>{});
});
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
let pollTimer;
function schedulePoll(delay){
  clearTimeout(pollTimer);
  pollTimer=setTimeout(poll,delay);
}
async function poll(){
  if(!document.hidden&&!busy)await refresh();
  const active=D&&working().length&&!document.hidden;
  if(active)progress();
  schedulePoll(active?300:1500);
}
poll();

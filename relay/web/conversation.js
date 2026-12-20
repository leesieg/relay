'use strict';

// Render only fixed markup; model output never supplies tags, URLs or attributes.
function answerHTML(text){
  const lines=text.replace(/\r\n?/g,'\n').split('\n'),blocks=[];
  const inline=s=>s.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/g).map(v=>v.startsWith('`')&&v.endsWith('`')&&v.length>2?`<code>${esc(v.slice(1,-1))}</code>`:
    v.startsWith('**')&&v.endsWith('**')&&v.length>4?`<strong>${esc(v.slice(2,-2))}</strong>`:esc(v)).join('');
  const type=l=>/^```/.test(l)?'code':/^[-*] +/.test(l)?'ul':/^\d+[.)] +/.test(l)?'ol':/^> ?/.test(l)?'quote':l.trim()?'p':'';
  for(let i=0;i<lines.length;){
    const k=type(lines[i]),chunk=[];
    if(!k){i++;continue}
    if(k==='code'){
      i++;while(i<lines.length&&!/^```\s*$/.test(lines[i]))chunk.push(lines[i++]);
      i++;blocks.push(`<pre><code>${esc(chunk.join('\n'))}</code></pre>`);continue;
    }
    while(i<lines.length&&type(lines[i])===k)chunk.push(lines[i++]);
    if(k==='ul'||k==='ol')blocks.push(`<${k}${k==='ol'?` start="${parseInt(chunk[0],10)}"`:''}>${chunk.map(l=>`<li>${inline(l.replace(/^(?:[-*]|\d+[.)]) +/,''))}</li>`).join('')}</${k}>`);
    else if(k==='quote')blocks.push(`<blockquote>${chunk.map(l=>inline(l.replace(/^> ?/,''))).join('<br>')}</blockquote>`);
    else blocks.push(`<p>${chunk.map(inline).join('<br>')}</p>`);
  }
  return blocks.join('');
}

let chatData;
function chatIndex(){
  if(chatData?.state===D)return chatData;
  const map=items=>new Map(items.map(x=>[x.id,x]));
  const turns=new Map(),owners=new Map();
  for(const row of D.conversation)if(!row.notice){
    turns.set(row.event,row);
    for(const r of row.replies)if(r.delivery)owners.set(r.delivery,row.event);
  }
  return chatData={state:D,events:map(D.inbox),out:map(D.outbox),tickets:map(D.tickets),turns,owners,
    files:new Map(D.attachments.map(a=>[a.event,a.name]))};
}
const receiptAttr=o=>o?.published&&!o.displayed?` data-receipt="${o.id}"`:'';
const memberName=t=>D.agents[t?.agent]?.name||(t?.agent==='action'?'本机通道':'团队');
const shortTitle=s=>s.length>35?s.slice(0,35)+'…':s;
function canQuote(r){
  const t=chatIndex().tickets.get(r.ticket);
  return r.status==='answer'&&r.delivery&&!['action','freefall'].includes(t?.agent)&&(!t||chatIndex().out.get(r.delivery)?.purpose==='result');
}
function replyBinding(){
  const oid=quoteTo;
  if(oid){
    const idx=chatIndex(),root=idx.events.get(idx.owners.get(oid));
    return `引用：${shortTitle(root?.body||idx.out.get(oid)?.body||'这条答复')}`;
  }
  return replyTo?`续办：${shortTitle(chatIndex().tickets.get(replyTo)?.title||'这项任务')}`:'';
}
function reviewHTML(t,event,attachment,receipt){
  if(D.operations?.decisions?.[t.id])return Controls.approval(t,event,receipt);
  const delegate=D.operations?.delegations?.[t.id];
  if(delegate && t.agent==='dsh'){
    const approval=delegate.mine?`<button class="btn pri" data-decide="approve" data-id="${t.id}" data-review="${event}">同意本次</button>`:'请回到原页面确认';
    return `<div class="turn-scope calc-permission"${receipt}>
      <strong>交给 DSH Worker 独立处理？</strong>
      <p>仅发送下面这条消息，使用本页的 DeepSeek 额度。不会附带历史、文件或画面。</p>
      <pre>${esc(t.prompt)}</pre>
      <div class="actions">${approval}<button class="btn" data-decide="reject" data-id="${t.id}" data-review="${event}">取消</button></div></div>`;
  }
  const operation=D.operations?.tasks[t.id];
  if(operation){
    const read=operation.kind==='screen', planner=read||operation.kind==='planner';
    const allow=operation.mine?`<button class="btn pri" data-decide="${planner?'plan_session':'operate'}" data-id="${t.id}" data-review="${event}">${planner?'本页允许查看和操作':'允许本页操作'}</button>`:'请回到发起请求的页面授权';
    const limited=read&&operation.mine?`<button class="btn" data-decide="session" data-id="${t.id}" data-review="${event}">本页只读计算器</button>`:'';
    return `<div class="turn-scope calc-permission"${receipt}>
      <strong>${read?'这次只需查看计算器':'允许操作计算器和测试文档吗？'}</strong>
      <p>${planner?'授权后，Mori 可按你的要求查看、指引或操作计算器，编辑和保存 Relay 新建的文本编辑文档。不会读取其他文档。':'计算会清空当前算式。文本编辑仅新建会议通知、加粗标题，并按要求追加计算结果。不会发送或修改其他文档。'}</p>
      ${operation.reference?`<p>将使用上次的结果：${esc(operation.reference)}</p>`:''}
      <div class="actions">${allow}${limited}<button class="btn" data-decide="reject" data-id="${t.id}" data-review="${event}">取消</button></div>
      <small>${D.operations?.model?.visual?esc(D.operations.model.model)+' · 已允许上传目标窗口数据':'桌面画面仅本机处理'} · 闲置 ${Math.ceil(D.calculator.idle/60)} 分钟后过期。操作会切换应用，接管或停止后不自动撤销。</small></div>`;
  }
  if(t.agent==='freefall'){
    const decide=(choice,label)=>`<button class="btn ${choice==='session'?'pri':''}" data-decide="${choice}" data-id="${t.id}" data-review="${event}">${label}</button>`;
    return `<div class="turn-scope calc-permission"${receipt}>
      <strong>允许查看当前计算器窗口吗？</strong>
      <p>提问时只读一帧，由本机模型回答。窗口缩小时或显示指引时会唤起计算器，不会点击或输入。</p>
      <div class="actions">${decide('session','本页允许只读')}${decide('once','仅这一次')}${decide('reject','取消')}</div>
      <small>刷新页面或闲置 ${Math.ceil(D.calculator.idle/60)} 分钟后需重新授权，可随时断开。</small></div>`;
  }
  const irreversible=t.agent==='action', local=t.agent==='local';
  const name=D.agents[t.agent]?.name || '成员';
  const title=irreversible?t.title:local?'仅由本机模型处理这次内容？':'允许本次交给'+name+'？';
  const info=irreversible?'将以你的账户提交以下内容，确认后只执行一次。'
    : local?'本次仅在本机读取提交的文本。'
    : ['本次文本',attachment?'附件「'+attachment+'」全文':'','相关上下文与检索片段',
       t.agent==='grok'?'网页与 X 检索可能额外计费':'可能消耗模型额度'].filter(Boolean).join(' · ');
  const destination=t.destination?.split(' · 地址指纹 ')[0];
  const payload=`<pre>${esc(t.review_text||t.prompt)}</pre>`;
  const button=(choice,label)=>`<button class="btn ${choice==='approve'?'pri':''}" data-decide="${choice}" data-id="${t.id}" data-review="${event}">${label}</button>`;
  return `<div class="turn-scope calc-permission"${receipt}>
    <strong>${esc(title)}</strong><p>${esc(info)}</p>
    ${destination?`<small>${esc(destination)}</small>`:''}
    ${irreversible?payload:`<details data-handoff="${event}"><summary>查看完整内容</summary>${payload}</details>`}
    <div class="actions">${button('approve',irreversible?'确认并提交':'同意本次')}${button('reject','取消')}</div></div>`;
}

function waitingHTML(t,since,status,receipt){
  const operation=D.operations?.tasks[t.id];
  if(operation){
    const phase={screen:'正在查看计算器',planner:esc(operation.phase||'正在规划下一步'),calc:'正在用计算器核算',draft:'正在起草并写入测试文档',append:'正在核对并追加结果'}[operation.kind];
    return `<div class="calc-wait" data-operating role="status"${receipt}>${phase}…
      <button class="text-link" data-decide="stop" data-id="${t.id}" data-review="${t.attempt}">停止</button></div>`;
  }
  const stop=!['action','team'].includes(t.agent)&&!t.parent;
  const stopLabel=status==='queued'||D.calculator&&['freefall','local'].includes(t.agent)?'停止':'停止等待';
  const label=status==='queued'?'正在等待处理':t.agent==='freefall'?'正在查看窗口':t.agent==='action'?'正在等待提交回执':'正在处理';
  return `<div class="calc-wait" role="status" data-since="${since}" data-phase="${label}"${receipt}>
    <span class="typing" aria-hidden="true"><i></i><i></i><i></i></span><span class="phase"></span>
    ${stop?`<button class="text-link" data-decide="stop" data-id="${t.id}" data-review="${t.attempt}">${stopLabel}</button>`:''}</div>`;
}

function waitState(seconds,phase){
  if(seconds<1) return '';
  if(seconds<5) return phase+'…';
  if(seconds<15) return phase+'，可以继续提问';
  return '已在后台继续，结果会回到这里';
}


function replyHTML(turn,r){
  const idx=chatIndex(),o=idx.out.get(r.delivery),t=idx.tickets.get(r.ticket),e=idx.events.get(r.event);
  const status=r.status, calc=t?.agent==='freefall', isolated=D.calculator?.isolated;
  if(t&&['queued','working'].includes(status)){
    const accepted=r.history.map(id=>idx.events.get(id)).findLast(item=>item?.kind==='user.answer');
    return waitingHTML(t,accepted?.created||turn.time,status,receiptAttr(o));
  }
  if(status==='approval')return reviewHTML(t,r.event,idx.files.get(turn.event),receiptAttr(o));
  const decision=(op,label)=>`<button class="chip" data-decide="${op}" data-id="${t.id}" data-review="${r.event}">${label}</button>`;
  let body=o?.body,actions='';
  if(status==='blocked'){
    body=memberName(t)+' 暂不可用，未发出请求。';
    if(!t.parent&&!t.attempt&&t.agent!=='local'&&!calc&&D.agents.local?.ready&&!D.settings.disabled.includes('local'))
      actions+=decision('local','改由本机处理');
    if(!isolated)actions+=(t.agent==='dsh'?`<button class="chip" data-open="dsh" data-origin-ticket="${t.id}">配置 DSH Worker</button>`:
      `<button class="chip" data-member="${t.agent}">查看接入说明</button>`)+decision('retry','重新检查');
    actions+=decision('reject','取消');
  }else if(status==='failed'&&e?.outcome==='需要你'&&t?.stage==='failed'){
    const op=D.operations?.tasks[t.id]||D.operations?.calls?.[t.id];
    if(calc&&!op&&(!D.calculator?.picker||D.calculator.active.includes(t.id)))actions+=`<button class="chip" data-retry-question="${t.id}" data-review="${e.id}">重新提问</button>`;
    else if(calc&&!op)actions+='<button class="chip" data-windows>重新选择窗口</button>';
    else if(op)actions+='<button class="chip" data-fill="'+esc(t.title)+'">填回原指令</button>';
    else if(t.agent!=='action')actions+=decision('retry','重新准备本次请求');
    actions+=decision('reject','不再处理');
  }else if(status==='no_answer'){
    actions=`<button class="chip" data-quote="${o.id}">重新提问</button>`;
  }else if(status==='answer'&&calc){
    const marker=D.calculator?.markers[t.id];
    if(marker)actions=`<button class="chip" data-mark="${t.id}">${marker.guide?'再显示一次':'指给我看'}</button>`;
  }else if(status==='unpublished')body='这轮还没有单独发布的答复。';
  else if(status==='superseded')body='已按新的要求更新。';
  if(o?.promise)actions+=`<button class="chip" data-follow="${o.promise}">查看日程</button>`;
  const file=status==='answer'&&o?.published&&Desk.fileLink(o.id);
  const assigned=calc||t?.agent==='dsh'||Personal.index().turns.get(turn.event)?.deliverable;
  if(assigned&&status==='answer'&&o?.published&&o.purpose==='result'&&!file)
    actions+=`<button class="text-link result-link" data-delivery="${o.id}">查看交付 ${ico('chev')}</button>`;
  return `<div class="turn-reply calc-reply">
    <div class="bubble turn-text"${file?'':receiptAttr(o)}>${file|| (body?.includes('（已达回答长度上限）')&&D.personal?.turns.some(x=>x.event===turn.event&&x.source==='im+docs')?
      '<details><summary>首版输出被截断 · 展开查看</summary>'+answerHTML(body)+'</details>':answerHTML(body||'暂时没有答复。'))}</div>
    <button class="calc-history" data-process-turn="${turn.event}" data-slot="${r.ticket||0}" aria-label="更多操作和处理详情" title="更多操作">···</button>
    ${actions?`<div class="actions">${actions}</div>`:''}</div>`;
}
function noticeHTML(row){
  const idx=chatIndex(),o=idx.out.get(row.notice),e=idx.events.get(row.event);
  const change=Desk.linked().find(x=>x.notice===o.id);
  if(change&&!change.error&&(change.pending||change.choice))
    return `<aside class="desk-decision" id="notice-${row.notice}" tabindex="-1"><div class="turn-speaker">${avatar(36)} ${esc(D.settings.name)}　${stamp(row.time)}</div><div${receiptAttr(o)}>${Desk.decision(change)}</div></aside>`;
  const label=e.source==='mori.calendar'?'日程变更记录':row.parts?'每日简报':e.kind==='watch.hit'?'你关注的来信':e.kind==='timer.fire'?'日程提醒':o.ticket?'任务更新':'新来信';
  const content=row.parts?row.parts.map(p=>{
    const item=idx.out.get(p.delivery),original=idx.events.get(p.turn);
    const change=Desk.linked().find(x=>x.notice===item.id);
    if(change&&!change.error)return `<div class="desk-decision"${receiptAttr(item)}>${Desk.decision(change)}</div>`;
    return original?`<button class="text-link" data-jump="${p.turn}">${esc(shortTitle(original.body))} · 查看答复 ${ico('chev')}</button>`:
      `<div class="turn-text"${receiptAttr(item)}>${answerHTML(item.body)}</div>`;
  }).join(''):answerHTML(o.body);
  return `<aside class="chat-notice" id="notice-${row.notice}" tabindex="-1"><div class="notice-label"${row.parts?receiptAttr(o):''}>${ico(row.parts?'tray':e.kind==='timer.fire'?'clock':'chat')} ${label} · ${esc(stamp(row.time))}</div>
    <div class="bubble turn-text"${row.parts?'':receiptAttr(o)}>${content}</div><div class="turn-foot"><button data-event="${e.id}">为什么收到这条</button>${o.ticket?`<button data-ticket="${o.ticket}">任务详情</button>`:''}</div></aside>`;
}
function conversationHTML(){
  const idx=chatIndex(),stream=D.personal?Personal.index():null;let prev=0;
  return (stream?.feed||D.conversation).map(row=>{
    const divider=row.time-prev>1200&&!row.notice?`<div class="divider">${stamp(row.time)}</div>`:'';prev=row.time;
    if(row.notice)return noticeHTML(row);
    const e=idx.events.get(row.event),file=idx.files.get(e.id),q=/^reply:(\d+)$/.exec(e.thread);
    const origin=q&&idx.owners.get(+q[1]),source=D.calculator?.sources?.[e.ticket];
    const reviewOf=D.operations?.reviewsOf?.[row.event];
    const response=row.replies.length?`<div class="turn-response"><div class="turn-speaker">${avatar(32)} ${esc(D.settings.name)}</div>${row.replies.map(r=>replyHTML(row,r)).join('')}</div>`:'';
    if(row.late)return divider+`<article class="chat-turn" id="${esc(row.anchor)}" tabindex="-1"><button class="turn-citation" data-jump="${e.id}">回应 · ${esc(shortTitle(e.body))}</button>${response}</article>`;
    return divider+`<article class="chat-turn" id="turn-${e.id}" tabindex="-1">
      ${reviewOf?`<button class="turn-citation" data-delivery="${reviewOf}">复核原交付 ${ico('chev')}</button>`:''}
      <div class="msg user">${stream?.turns.get(e.id)?.isolated?'<span class="tag">未关联历史</span>':''}${source?`<span class="tag">${esc(source)} · 只读</span>`:''}${origin?`<button class="turn-citation" data-jump="${origin}">回复：${esc(shortTitle(idx.events.get(origin).body))}</button>`:''}${file?`<span class="tag">附件 · ${esc(file)}</span>`:''}<div class="bubble">${esc(e.body)}</div></div>
      ${response}${stream?Personal.extras(e.id):''}</article>`;
  }).join('');
}
function modelUsage(usage){
  if(!usage)return '<p class="note">Mori · 本机模型</p>';
  const seconds=ms=>(ms/1000).toFixed(1)+' 秒';
  const timing=['模型与工具共 '+seconds(usage.elapsedMs)];
  if(usage.fallback)timing.unshift('本次云端未发出，按授权由本机接手');
  if(usage.firstActionMs!=null)timing.push('首个动作 '+seconds(usage.firstActionMs));
  if(usage.desktopMs)timing.push('桌面用时 '+seconds(usage.desktopMs));
  const billing=[(usage.currency?'云端':'主模型')+'请求 '+usage.requests+' 次',(usage.input+usage.output)+' tokens'];
  if(usage.currency)billing.push('上传 '+usage.images+' 帧','预估 '+usage.currency+' '+(usage.estimate/1e6).toFixed(4));
  const vision=usage.visualPlans||usage.visualChecks?
    '<br>云端看图规划 '+esc(usage.visualPlans)+' 次 · 看图复核 '+esc(usage.visualChecks)+' 次':'';
  return '<p class="note">Mori · '+esc(usage.model)+' · 视觉 '+esc(usage.visualModel)+
    '<br>'+esc(timing.join(' · '))+vision+'<br>'+esc(billing.join(' · '))+'</p>';
}
function turnHistory(root,tid){
  const idx=chatIndex(),r=idx.turns.get(root)?.replies.find(x=>(x.ticket||0)===tid);
  if(!r)return '<p>这轮记录已更新，请返回对话。</p>';
  const history=r.history.length?r.history:[r.event];
  const delivered=r.delivery&&idx.out.get(r.delivery);
  const t=idx.tickets.get(tid);
  const quote=canQuote(r)?`<button class="btn" data-quote="${r.delivery}">引用这条答复</button>`:'';
  const save=r.status==='answer'&&delivered?.published?`<button class="btn" data-save-answer="${r.delivery}">保存为 Markdown</button>`:'';
  const result=delivered?.published&&delivered.purpose==='result'?`<button class="btn" data-delivery="${delivered.id}">交付详情</button>`:'';
  const actions=quote||save||result?`<div class="actions">${quote}${save}${result}</div>`:'';
  const calls=D.operations?.calls?.[tid];
  const stages={proposed:'已提议',verified:'已核验',rejected:'未通过',completed:'已回复'};
  const usage=D.operations?.usage?.[tid];
  const detail=modelUsage(usage);
  const evidence=D.operations?.steps?Controls.evidence(tid):'';
  const member=evidence?detail+evidence:calls?.length?`${detail}<ol>${calls.map(c=>`<li><code>${esc(c.tool)}</code> · ${esc(stages[c.status]||c.status)}</li>`).join('')}</ol>`:
    t?`<p class="note">由 ${esc(memberName(t))} 处理</p>`:'';
  return actions+member+(delivered?`<p class="note">${delivered.exit==='digest'?'随简报发布':'已发布'} · ${esc(stamp(delivered.published))} · ${delivered.displayed?'客户端已显示':'尚无客户端显示回执'}</p>`:'')+history.map(id=>{
    const e=idx.events.get(id);
    return `<div class="process-line"><small>${esc(stamp(e.created))}</small><p>${esc(e.body)}</p><button class="text-link" data-event="${id}">事件详情</button></div>`;
  }).join('')+(tid?`<button class="btn" data-ticket="${tid}">查看任务当前详情</button>`:'');
}

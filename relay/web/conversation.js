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
  return r.status==='answer'&&r.delivery&&t?.agent!=='action'&&(!t||chatIndex().out.get(r.delivery)?.purpose==='result');
}
function suggestedQuote(value,now=Date.now()/1000){
  if(!/^(?:请)?(?:再(?:短|长|详细|具体|简短|精简|简洁)(?:一些|一点|点)?|展开(?:说说|讲讲)?|举个例子|为什么|继续解释|改(?:为|成)(?:表格|列表|英文|中文))[吧呢吗？?！!。]*$/.test(value.trim()))return null;
  const idx=chatIndex(),last=Array.from(idx.turns.values()).at(-1);
  if(!last||D.tickets.some(t=>['working','queued','approval','blocked','collecting'].includes(t.stage)))return null;
  const candidates=last.replies.filter(canQuote);
  if(candidates.length!==1||now-idx.out.get(candidates[0].delivery).published>1800)return null;
  // A different question answered after this one was asked is an ambiguous antecedent.
  for(const [oid,root] of idx.owners){
    const o=idx.out.get(oid),publishedEvent=idx.out.get(o.digest)?.event||o.event;
    if(root!==last.event&&o.purpose==='result'&&(o.published>last.time||o.published===last.time&&publishedEvent>=last.event))return null;
  }
  return candidates[0].delivery;
}
function replyBinding(){
  const oid=quoteTo;
  if(oid){
    const idx=chatIndex(),root=idx.events.get(idx.owners.get(oid));
    return `接着问：${shortTitle(root?.body||idx.out.get(oid)?.body||'这条答复')}`;
  }
  return replyTo?`续办：${shortTitle(chatIndex().tickets.get(replyTo)?.title||'这项任务')}`:'';
}
function scopeCopy(t){
  if(t.agent==='action')return '批准后将以你的账户实际提交，只执行一次。';
  if(t.agent==='local')return '只提交给本机 Ollama，不发往云端。';
  if(t.agent==='grok')return '发往 xAI，允许本次网页与 X 检索，模型与搜索均可能计费。';
  return `发给 ${memberName(t)} 的模型服务，仅本次文本调用，可能计费。`;
}
function replyHTML(turn,r){
  const idx=chatIndex(),o=idx.out.get(r.delivery),t=idx.tickets.get(r.ticket),e=idx.events.get(r.event);
  const name=t?esc(memberName(t)):'',status=r.status;
  const decision=(op,label,primary=false)=>`<button class="btn sm${primary?' pri':''}" data-decide="${op}" data-id="${t.id}" data-review="${e.id}">${label}</button>`;
  const process=`<button data-process-turn="${turn.event}" data-slot="${r.ticket||0}">查看过程</button>`;
  let body='',actions='',credit='',showReceipt=false;
  if(status==='approval'){
    body=t.agent==='action'?`要${esc(t.title)}吗？`:`要交给 ${name} 处理吗？`;
    actions=`<div class="turn-scope"><p>${esc(scopeCopy(t))}</p><details data-handoff="${e.id}"><summary>核对本次发送内容</summary><pre>${esc(t.review_text||t.prompt)}</pre>
      <div class="actions">${decision('approve',t.agent==='action'?'批准并提交':'同意本次',true)}${decision('reject','不发送')}</div></details></div>`;showReceipt=true;
  }else if(status==='blocked'){
    body=`${name} 还不能接办，没有发出请求。`;
    actions=`<div class="actions">${t.agent==='dsh'?`<button class="btn sm" data-open="dsh" data-origin-ticket="${t.id}">配置 DSH Worker</button>`:`<button class="btn sm" data-member="${t.agent}">查看接入说明</button>`}${decision('retry','重新准备审批')}${decision('reject','不再处理')}</div>`;showReceipt=true;
  }else if(['answer','failed','no_answer','cancelled'].includes(status)){
    body=o?answerHTML(o.body):'本轮没有已发布的答复。';showReceipt=!!o;
    if(status==='answer'&&t)credit=t.agent==='action'?'本机通道回执':`由 ${name} 处理`;
    if(status==='failed'&&e?.outcome==='需要你'&&t?.stage==='failed')actions=`<div class="actions">${t.agent==='action'?'':decision('retry','重新准备本次请求')}${decision('reject','不再处理')}</div>`;
    if(status==='no_answer')actions=`<button class="text-link" data-quote="${o.id}">重新提问</button>`;
    if(o?.promise)actions+=`<button class="text-link" data-follow="${o.promise}">${ico('cal')} 查看日程</button>`;
  }else{
    body=({queued:`等${name}开始。`,working:`${name} 正在处理。`,unpublished:'这一轮还没有单独发布的答复。',superseded:'本次交接已被后续要求替代。'})[status]||'可在过程中查看原记录。';
    showReceipt=status==='queued'&&!!o;
  }
  return `<div class="turn-reply"><div class="bubble turn-text"${showReceipt?receiptAttr(o):''}>${body}</div>${actions}
    <div class="turn-foot">${credit?`<span>${credit}</span>`:''}${process}${canQuote(r)?`<button data-quote="${o.id}">接着问</button>`:''}</div></div>`;
}
function noticeHTML(row){
  const idx=chatIndex(),o=idx.out.get(row.notice),e=idx.events.get(row.event);
  const label=row.parts?'每日简报':e.kind==='watch.hit'?'你关注的来信':e.kind==='timer.fire'?'日程提醒':o.ticket?'任务更新':'新来信';
  const content=row.parts?row.parts.map(p=>{
    const item=idx.out.get(p.delivery),original=idx.events.get(p.turn);
    return original?`<button class="text-link" data-jump="${p.turn}">${esc(shortTitle(original.body))} · 查看答复 ${ico('chev')}</button>`:
      `<div class="turn-text"${receiptAttr(item)}>${answerHTML(item.body)}</div>`;
  }).join(''):answerHTML(o.body);
  return `<aside class="chat-notice"><div class="notice-label"${row.parts?receiptAttr(o):''}>${ico(row.parts?'tray':e.kind==='timer.fire'?'clock':'chat')} ${label} · ${esc(stamp(row.time))}</div>
    <div class="bubble turn-text"${row.parts?'':receiptAttr(o)}>${content}</div><div class="turn-foot"><button data-event="${e.id}">为什么收到这条</button>${o.ticket?`<button data-ticket="${o.ticket}">任务详情</button>`:''}</div></aside>`;
}
function conversationHTML(){
  const idx=chatIndex();let prev=0;
  return D.conversation.map(row=>{
    const divider=row.time-prev>1200&&!row.notice?`<div class="divider">${stamp(row.time)}</div>`:'';prev=row.time;
    if(row.notice)return noticeHTML(row);
    const e=idx.events.get(row.event),file=idx.files.get(e.id),q=/^reply:(\d+)$/.exec(e.thread);
    const origin=q&&idx.owners.get(+q[1]);
    return divider+`<article class="chat-turn" id="turn-${e.id}" tabindex="-1">
      <div class="msg user">${origin?`<button class="turn-citation" data-jump="${origin}">回复：${esc(shortTitle(idx.events.get(origin).body))}</button>`:''}${file?`<span class="tag">附件 · ${esc(file)}</span>`:''}<div class="bubble">${esc(e.body)}</div></div>
      ${row.replies.length?`<div class="turn-response"><div class="turn-speaker">${avatar(21)} ${esc(D.settings.name)}</div>${row.replies.map(r=>replyHTML(row,r)).join('')}</div>`:''}</article>`;
  }).join('');
}
function turnHistory(root,tid){
  const idx=chatIndex(),r=idx.turns.get(root)?.replies.find(x=>(x.ticket||0)===tid);
  if(!r)return '<p>这轮记录已更新，请返回对话。</p>';
  const history=r.history.length?r.history:[r.event];
  const delivered=r.delivery&&idx.out.get(r.delivery);
  return (delivered?`<p class="note">${delivered.exit==='digest'?'随简报发布':'已发布'} · ${esc(stamp(delivered.published))} · ${delivered.displayed?'客户端已显示':'尚无客户端显示回执'}</p>`:'')+history.map(id=>{
    const e=idx.events.get(id);
    return `<div class="process-line"><small>${esc(stamp(e.created))}</small><p>${esc(e.body)}</p><button class="text-link" data-event="${id}">事件详情</button></div>`;
  }).join('')+(tid?`<button class="btn" data-ticket="${tid}">查看任务当前详情</button>`:'');
}

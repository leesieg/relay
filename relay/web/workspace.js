'use strict';
// Presentation of the current snapshot. All writes go through Relay commands.
const Desk=(()=>{
  const scenery=`<svg class="sea" viewBox="0 0 372 180" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" preserveAspectRatio="xMaxYMax meet">

<circle cx="252" cy="64" r="40" fill="#fffcdf"/>
<path fill="#f7fbf7" d="M108 72q10-6 24-5 6-13 18-7 13-6 24 10l32 2zm135-36 37-3q15-14 24-4 16-8 27 5l38 2z"/>
<path d="M36 126q35-14 47-12l32-13 22 5 20-8 15 1 30-9 40 8 31-19 24 5 31-13 52-8v72Z" fill="#bad6d1"/>
<path d="M120 126q32-20 56-16l21-7 42 8 55-16 23 2 28-15 34-9v61z" fill="#92bdb8"/>
<path d="M0 131h372v49H62l-38-4 34-4-31-2 70-4-67-3 26-3-32-6 41-2-47-6 81-4-75-4 37-2Z" fill="#a6d3cc"/>
<path fill="#f8f7e4" d="M199 132h79l-13 2h-40zm10 7h50l-26 2zm17 6h22l-4 2h-17zm-30 7 58-1-27 3zm18 8 41 1-39 1zm28 8h22l-7 2zm-50 7 42-1-6 2z"/>
<g fill="#628e89"><path d="m275 116 27-15 70-9v49l-99-12Z"/><path d="M112 129h33v-9h11v-4h9v8h8v-10h9v5h16v11z"/></g>
<g fill="#fff5db"><path d="M292 115V99h18v16zm20 2V97h14v20zm16-10V84h15v23zm20 1V95h22v13z"/></g>
<g fill="#b2644a"><path d="m289 100 12-8 12 8zm20-2 10-6 11 6zm16-12 11-8 10 8zm20 10 13-9 15 9z"/></g>
<path d="M235 139h137v14H235z" fill="#1b554f"/>
<path d="M235 141h137" stroke="#f3ebd1" stroke-width="3" stroke-dasharray="16 4"/>
<path d="M237 145h135" stroke="#a6d3cc" stroke-width="3" stroke-dasharray="16 4"/>
<path d="M235 135h137" stroke="#235653" stroke-width="2"/>
<path d="M244 134h132" stroke="#235653" stroke-width="7" stroke-dasharray="2 8"/>
<g transform="translate(209,0)">
<path d="M-69 149l18-5 13-9 33 1 38-2 9 6 19 3 17 8h-149z" fill="#355d59"/>
<path d="M-33 137v-26h9V91h48v20h9v26z" fill="#fff3d7"/>
<path d="M-23 95h47v13h-47zm-10 23h66v17h-66z" fill="#7d4028"/>
<path d="M-22 100h44m-55 26h66" stroke="#f6d69a" stroke-width="7" stroke-dasharray="4 4"/>
<path d="M-40 112q24-6 26-11h28q7 9 27 10l7-2q-3 7-18 9h-61q-13-1-17-9Z" fill="#9f4a30"/>
<path d="M-48 109q11 3 23 1l25-4 28 4q14 2 20-1-4 6-17 6H-32q-12 0-16-6" fill="#533c2f"/>
<path d="M-38 90Q-9 86 0 66 7 83 37 89l5-1q-4 7-16 8h-52q-10-1-16-8Z" fill="#b45536"/>
<path d="M-42 88q9 4 23 1l19-3 20 3q13 2 22-1-6 6-18 6h-49q-10 0-17-6" fill="#683d2a"/>
<path d="M0 60v8M-34 136h68" stroke="#633b26" stroke-width="3"/>
<circle cy="63" r="2.5" fill="#543627"/>
<g fill="#28615a"><circle cx="-39" cy="135" r="10"/><circle cx="-49" cy="132" r="8"/><circle cx="-54" cy="139" r="7"/><circle cx="37" cy="133" r="8"/><circle cx="48" cy="132" r="10"/></g>
</g>
<path d="M97 153h179m-151 4h39m108 0h67M65 164h67m37 2h27m85-1h32m-185 6h27" stroke="#508f89" fill="none" stroke-width="1.2"/>
<path d="M287 180q4-15 23-15 4-15 25-13 5-19 19-18 4-14 18-16v62Z" fill="#336b62"/>
<path d="M307 180q15-13 30-12 2-12 15-9 3-13 20-14v35Z" fill="#1d514b"/>
<path d="M108 48q8-1 13 5 2-7 10-9m10-10q7 0 10 4 3-6 8-6m-15 49q6-1 10 3 2-5 8-6" stroke="#416964" stroke-width="2" fill="none" stroke-linecap="round"/>
</svg>`;
  const data=()=>D.personal;
  const linked=()=>data().calendarLinks||[];
  const events=()=>data().agenda||[];
  const clock=s=>new Date(s*1000).toTimeString().slice(0,5);
  const sameDay=(a,b)=>+dayStart(new Date(a*1000))===+dayStart(new Date(b*1000));
  const clipped=(s,n=60)=>s.length>n?s.slice(0,n)+'…':s;
  const note=s=>`<p class="note">${esc(s)}</p>`;
  const group=(title,body)=>body?`<section class="p-group"><h2>${esc(title)}</h2>${body}</section>`:'';
  const item=(attr,title,sub='',right='')=>`<button class="p-row" ${attr}><span><b>${esc(title)}</b>${sub?`<small>${esc(sub)}</small>`:''}</span><em>${esc(right)} ${ico('chev')}</em></button>`;
  const at=entry=>`data-agenda="${entry.version||'i'+events().indexOf(entry)}"`;
  const selected=id=>events().find(e=>e.version===id)||(/^i\d+$/.test(id)?events()[+id.slice(1)]:null);
  const button=(data,title,primary=false)=>`<button type="button" class="btn${primary?' pri':''}" ${data}>${esc(title)}</button>`;
  const actions=(...entries)=>`<div class="actions">${entries.join('')}</div>`;
  const chips=(symbol,title)=>`${ico(symbol)}<span>${esc(title)}</span>`;
  const pending=()=>linked().filter(x=>x.pending);
  const rowFor=fid=>linked().find(x=>x.follow===fid);
  const currentTask=()=>working().find(t=>D.operations?.tasks[t.id]?.mine);
  const stop=t=>`<button type="button" data-decide="stop" data-id="${t.id}" data-review="${t.attempt}">停止</button>`;
  function live(){
    const t=currentTask();
    if(!t)return '';
    const op=D.operations.tasks[t.id], read=op.kind==='screen';
    return `<div class="live-operation" role="status"><span>${esc(op.phase||'正在处理')} · ${read?'只读计算器':'计算器和测试文档'}</span>${stop(t)}</div>`;
  }
  function scope(){
    const m=D.operations?.model;
    if(!m)return '';
    const local=Personal.localOnly();
    const explicit=draft.trim().match(/^@(\w+)(?:\s|$)/)?.[1]?.toLowerCase();
    const cloud=m.version!=='local';
    const name=m.model==='deepseek-flash'?'DeepSeek':m.model;
    const who=local||explicit==='local'?'仅本机':explicit&&explicit!=='freefall'&&!(explicit==='dsh'&&cloud)?'指定成员':
      (quoteTo||replyTo||attachment)?'按授权处理':cloud?name+(m.visual?' · 含窗口':' · 文字'):
      !modelLocal&&m.primary==='deepseek-flash'?'发送前确认':'仅本机';
    return `<button type="button" class="where" data-open="model" title="${esc(who)}，查看数据与授权" aria-label="${esc(who)}，查看数据与授权">${chips('shield',who)}</button>`;
  }
  function agendaPanel(){
    const day=dayStart(calDate), today=dayStart(new Date()), mini=innerWidth<=700;
    const first=daysAfter(day,mini?-1:-((day.getDay()+6)%7)),n=mini?3:7;
    const local=D.follows.filter(f=>f.status==='active'&&!['dream','digest','sweep'].includes(f.kind));
    const all=local.map(f=>({t:f.due,label:f.title,sub:f.kind==='watch'?'关注截止':'本机提醒',attr:`data-follow="${f.id}"`}));
    for(const e of events())all.push({t:e.start,label:e.title,sub:'飞书日历 · 只读',attr:at(e),remote:true});
    const on=d=>all.filter(x=>sameDay(x.t,+d/1000));
    const week=Array.from({length:n},(_,i)=>{
      const d=daysAfter(first,i);
      return `<button data-day="${+d}" aria-pressed="${+d===+day}" class="${on(d).length?'has':''}" aria-label="${d.getMonth()+1}月${d.getDate()}日"><span>${+d===+today?'今':'日一二三四五六'[d.getDay()]}</span><b>${d.getDate()}</b></button>`;
    }).join('');
    const rows=on(day).sort((a,b)=>a.t-b.t).map(e=>`<button class="day-event ${e.remote?'external':''}" ${e.attr}><time>${clock(e.t)}</time><span>${esc(e.label)}<small>${e.sub}</small></span>${ico('chev')}</button>`).join('');
    const c=data().connections.find(c=>c.app==='calendar');
    return `<div class="day-head"><b>${day.getFullYear()} 年 ${day.getMonth()+1} 月</b><button class="ib" data-step="-${n}" aria-label="上段日期">${ico('back')}</button><button data-step="0">今天</button><button class="ib" data-step="${n}" aria-label="下段日期">${ico('chev')}</button></div>
      <div class="week-strip">${week}</div>
      ${group(day.getMonth()+1+' 月 '+day.getDate()+' 日　周'+'日一二三四五六'[day.getDay()],rows||note('这一天没有可见的单次安排或下次提醒。'))}
      ${actions(button('data-open="newfollow"','添加提醒',true),button('data-open="week"','完整日历'))}
      ${item('data-connect="calendar"','飞书日历',c?.error||(c?.observe?'已同步未来 7 天 · '+stamp(c.synced):'开启只读同步，选择要留意的日程'),c?.observe?'管理':'设置')}
      ${note('日程显示本机提醒的下一次时间。完整日历可查看重复安排、关注和历史记录。')}`;
  }
  function tracking(id){
    const word=id.watch?.title||'';
    const sorted=events().filter(x=>x.start>Date.now()/1000).sort((a,b)=>Number(b.title.includes(word))-Number(a.title.includes(word)));
    if(!sorted.length)return item('data-connect="calendar"','留意飞书日程的时间变化','需要先开启未来 7 天的只读同步');
    return group('留意日历时间变化',sorted.slice(0,4).map(e=>item(at(e),e.title,stamp(e.start),'选择')).join('')+`<button class="text-link" data-nav="schedule">查看完整日程</button>`);
  }
  function eventPanel(id){
    const e=selected(id);
    if(!e)return ['飞书日历',note('日程已更新，请重新选择。')];
    const link=linked().find(b=>b.ref===e.ref);
    const intro=`<h3 class="result-title">${esc(e.title)}</h3>${note(stamp(e.start)+' – '+stamp(e.end)+' · 飞书日历只读')}`;
    if(link)return ['日程详情',intro+decision(link,true)];
    if(!e.version||e.start<=Date.now()/1000+60)return ['日程详情',intro+note(!e.version?'缺少唯一的日程标识，或这是全天事件。可单独设本机提醒。':'开始时间已到或不足一分钟。')+button('data-open="newfollow"','单独设提醒')];
    const options=data().reminderRules.map(r=>{
      const m=byId('memory',r.note);
      return `<option value="${r.version}" data-min="${r.minutes}">${esc(clipped(m.body,60))}</option>`;
    }).join('');
    const free=D.follows.filter(f=>f.kind==='reminder'&&!f.cadence&&f.status==='active'&&!rowFor(f.id)&&f.due>Date.now()/1000&&f.due<e.start&&e.start-f.due<=86400&&(e.start-f.due)%60===0);
    const when=free.map(f=>`<option value="${f.id}" data-min="${(e.start-f.due)/60}">${stamp(f.due)} ${esc(clipped(f.title))}</option>`).join('');
    return ['留意时间变化',intro+`<form id="calendarBind">
      ${field('本机提醒',`<select name="existing" class="p-input"><option value="">新建一次提醒</option>${when}</select>`)}
      ${options?field('采用哪条偏好',`<select name="rule" class="p-input"><option value="">仅这一次，自定时间</option>${options}</select>`):''}
      ${field('提前多少分钟',`<input name="minutes" type="number" class="p-input" min="1" max="1440" required value="${Math.min(30,Math.floor((e.start-Date.now()/1000)/60))}">`)}
      <p id="bindTime" class="day-hint"></p>${note('每 5 分钟核对一次，至提醒生效或授权结束。变动时先问你，不会写入飞书。')}
      <button class="btn pri" type="submit">确认提醒并留意变化</button></form>`];
  }
  function bindTime(f){
    const e=selected(modal.id);
    if(!e)return;
    const a=f.elements,existing=a.existing.selectedOptions[0]?.dataset.min,minutes=a.rule?.selectedOptions[0]?.dataset.min;
    a.minutes.readOnly=!!(existing||minutes);
    if(existing||minutes)a.minutes.value=existing||minutes;
    const due=e.start-Number(a.minutes.value)*60;
    const conflict=existing&&minutes&&existing!==minutes;
    $('#bindTime').textContent=conflict?'原提醒与这条偏好不一致，请改选提醒或取消偏好。':due>Date.now()/1000?'将在 '+stamp(due)+' 提醒你。':'请选未来的提醒时间。';
    f.querySelector('[type="submit"]').disabled=!!conflict||!(due>Date.now()/1000);
  }
  function submitBinding(form){
    const e=selected(modal.id),a=form.elements;
    if(!e)return toast('日程已更新，请重新打开。');
    const minutes=+a.minutes.value, due=e.start-minutes*60;
    const calendar={version:e.version,minutes,due,rule:a.rule?.value||null};
    const origin=modal.origin;
    const done=()=>{if(origin&&draft.trim()===origin)draft='';closeSheet();toast('已关联本机提醒，飞书日历未改动')};
    if(a.existing.value)act('attention',{op:'bind',follow:+a.existing.value,...calendar},done);
    else act('chat',{mori:true,text:origin||'留意「'+e.title+'」的时间变化，提前 '+minutes+' 分钟提醒我。',
      follow:{title:e.title.slice(0,300),kind:'reminder',due,calendar}},done);
  }
  function decision(x,detail=false){
    if(!x)return note('日程已更新，请回到日程查看。');
    const f=byId('follows',x.follow),m=x.note&&byId('memory',x.note);
    const title=x.title||f.title, diff=(x.start-(x.choice?x.oldStart:x.baseline))/60;
    const action=(op,label,primary=false)=>button(`data-calendar-op="${op}" data-fid="${x.follow}" data-rev="${x.revision}" data-proof="${x.signature||''}"`,label,primary);
    const why=button(`data-why="${x.follow}"`,'查看依据');
    let html='';
    if(x.error)html=note(x.error);
    else if(x.pending){
      const label=sameDay(x.start,x.baseline)?clock:stamp;
      const margin=Math.round((x.start-x.due)/60);
      const lead=margin>0?`距开始 ${margin} 分钟`:'已经赶不上新的开始时间';
      const interval=Number.isInteger(diff)?Math.abs(diff)+' 分钟':Math.abs(Math.round(diff*60))+' 秒';
      const minute=x.minutes;
      const landscape=sameDay(x.start,x.baseline)&&/列车|火车|高铁|航班|出发|行程|车次|站|→/.test(title);
      const short=sameDay(x.due,x.target)&&sameDay(x.target,x.start)?clock:stamp;
      html=`<h3 class="result-title">${esc(clipped(title,56))}的日程${diff<0?'提前':'推迟'}了 ${interval}。</h3>
        <div class="time-change">${landscape?scenery:''}<div>${stamp(x.start).split(' ')[0]}　飞书日历</div>
        <div class="time-pair"><s>${label(x.baseline)}</s><span>→</span><b>${label(x.start)}</b></div></div>
        <p>${m?'按你选的偏好':'按上次约定'}提前 ${minute} 分钟提醒。原本机提醒在 ${short(x.due)}，${lead}。</p>`+
        (x.deadline||x.related?.length?Controls.calendarImpact(x):'')+actions(action('adjust','改到 '+short(x.target),true),action('keep','保留 '+short(x.due)),detail?'':why);
    }else if(x.choice){
      html=`<p class="confirmed">${x.choice==='adjust'?'本机提醒已改到':'本机提醒保留在'} ${stamp(x.due)}。飞书日历仍为 ${stamp(x.start)}。</p>`+
        actions(button(`data-show-day="${x.due}"`,'查看日程'),x.undo?action('undo','撤销'):'',detail?'':why);
    }else html=note('本机提醒 '+stamp(x.due)+'，提前 '+x.minutes+' 分钟。');
    if(detail){
      const origin=data().appointments.find(a=>a.follow===x.follow)?.event;
      const prefSource=m&&data().turns.findLast(u=>u.note===m.id);
      const c=data().connections.find(c=>c.app==='calendar');
      html+=group('依据',note('只核对飞书日历的安排，实际出行请以票据为准。')+
        (c?.synced?note('上次同步 '+stamp(c.synced)):'')+
        (x.start?note('飞书日历　'+stamp(x.start)+' '+title):'')+
        (x.choice?note('原安排 '+stamp(x.oldStart)+'，原本机提醒 '+stamp(x.oldDue)):'')+
        (m?item(`data-note="${m.id}"`,m.body,m.source+' · '+stamp(m.created),'编辑偏好'):'')+
        (prefSource?item(`data-jump="${prefSource.event}"`,'回看偏好原话'):'')+
        (origin?item(`data-jump="${origin}"`,'查看提醒原话'):'')+
        item(`data-follow="${x.follow}"`,f.title,'本机提醒 · '+stamp(x.due),'管理'))+
        actions(action('unlink','停止留意，保留提醒'));
    }
    return html;
  }
  function watchRows(){
    const list=D.follows.filter(f=>f.status==='active'&&f.kind==='watch').map(f=>{
      const sub=data().subscriptions.find(x=>x.follow===f.id);
      return item(`data-follow="${f.id}"`,f.title,Controls.summary(f,sub?.error||({im:'飞书群消息',mail:'飞书邮箱'}[sub?.app]||'本机来信')),'管理');
    });
    for(const x of linked().filter(x=>!x.pending)){
      list.push(item(`data-why="${x.follow}"`,x.title||byId('follows',x.follow).title,
        x.error||'飞书日历 · 本机提醒 '+stamp(x.due),x.choice?'已确认':'管理'));
    }
    return group('正在留意',list.join(''));
  }
  const receipt=id=>D.operations?.readbacks?.[id]||[];
  const doc=id=>receipt(id).findLast(r=>r.name);
  const fileLink=id=>{
    const paper=doc(id);
    return paper?`<button class="deliver-file" data-delivery="${id}">${ico('paper')}<span><b>${esc(paper.name)}</b>${paper.content?'<span class="short-readback">'+esc(clipped(paper.content,85))+'</span>':''}<small>${paper.saved?'已保存':'窗口回读，未核实保存'}${paper.truncated?' · 节选':''}</small></span>${ico('chev')}</button>`:'';
  };
  function delivery(id){
    const o=byId('outbox',id);
    if(!o?.published||o.purpose!=='result'||o.body==='[已清除]')return ['交付',note('这份结果已不可用。')];
    const tid=o.ticket,t=byId('tickets',tid),docInfo=doc(id);
    const event=chatIndex().owners.get(id),anchor=Personal.index().locations.get(id);
    const canReview=event&&t&&D.operations?.model&&(!D.operations?.reviewable||D.operations.reviewable.includes(id))&&!['dsh','action'].includes(t.agent)&&!Personal.index().turns.get(event)?.isolated;
    const review=Object.entries(D.operations?.reviewsOf||{}).filter(([,source])=>source===id);
    const trace=receipt(id).map(r=>`<li>${esc(({use_calculator:'计算器',edit_document:'文本编辑',read_document:'读取文档'})[r.tool]||r.tool)}${r.number?'，读数 '+esc(r.number):''} · ${r.turns} 步，${r.frames} 帧</li>`).join('');
    const title=docInfo?.name||clipped(t?.title||'交付内容',70);
    const original=D.operations?.reviewsOf?.[event];
    const details=docInfo?`<p class="note">${docInfo.saved?'已保存 · 已回读':'仅核实窗口文字，未确认保存'}${docInfo.truncated?' · 以下为节选':''}</p><div class="document-body">${esc(docInfo.content)}</div><details><summary>完整交付回执</summary>${answerHTML(o.body)}</details>`:
      `<div class="turn-text">${answerHTML(o.body)}</div>`;
    return ['交付详情',`<h3 class="result-title">${esc(title)}</h3>`+note(stamp(o.published)+' · '+memberName(t))+
      `<div${receiptAttr(o)}>${details}</div>`+(trace?`<details><summary>桌面操作详情</summary><ol>${trace}</ol></details>`:'')+
      actions(canReview?button(`data-precheck="${id}"`,'交给 DSH 复核',true):'',
        t?.agent==='freefall'?button(`data-copy-result="${id}"`,'引用到输入框'):
        event&&t?.agent!=='action'?button(`data-quote="${id}"`,'引用这条答复'):'',
        button(`data-save-answer="${id}"`,'导出正文'))+
      (original?item(`data-delivery="${original}"`,'回看原交付'):'')+
      review.map(([eid])=>item(`data-jump="${eid}"`,'查看复核进展',stamp(byId('inbox',eid).created))).join('')+
      (anchor?item(`data-locate="${esc(anchor)}"`,'回到消息'):'')+
      (event?item(`data-process-turn="${event}" data-slot="${tid||0}"`,'处理详情与原始记录'):'')];
  }
  function precheck(id){
    const o=byId('outbox',id),m=D.operations?.model;
    if(!o?.published||o.purpose!=='result'||o.body==='[已清除]'||D.operations?.reviewable&&!D.operations.reviewable.includes(id))return ['复核',note('交付已不可用。')];
    if(!m||m.version==='local'||m.model!=='deepseek-flash')
      return ['复核授权',note('独立复核需要本页的 DeepSeek 文字授权。确认后再选择具体发送内容。')+button('data-review-model','设置本页文字授权',true)];
    if(D.settings.disabled.includes('dsh'))return ['复核授权',note('DSH 已暂停。')+button('data-nav="team"','查看成员')];
    const body=doc(id)?.content||o.body;
    return ['交给 DSH 复核',`<form id="handoffForm">
      ${note('先核对要发送给 DeepSeek 的文字。Mori 会通过 Pi 请求独立复核，交给 DSH 前还需确认一次。共用本页额度。')}
      ${field('将要发送的原文',`<textarea class="p-input" name="text" rows="10" maxlength="12000" required>${esc('@dsh 请独立核对以下内容，指出问题和依据。\n\n'+body.slice(0,11500))}</textarea>`)}
      ${body.length>11500||doc(id)?.truncated?note('内容为节选，请确认复核范围。'):''}
      ${note('只发送上面的文字，不会附带历史、原文件或窗口画面。保留开头的 @dsh。')}
      <div class="actions"><button class="btn pri">发送给 DeepSeek 准备复核</button>${button('data-sheet-back','取消')}</div></form>`];
  }
  function panel(id){
    const pages={tasks:Personal.tasks,schedule:agendaPanel,find:Personal.find,mine:Personal.mine,
      memory,apps:Personal.connectors,team,inbox,ideas};
    return [({tasks:'进展',schedule:'日程',find:'搜索',mine:'我的',memory:'记忆与偏好',apps:'连接的应用',team:'可用的 Agent',inbox:'活动记录',ideas:'学习建议'})[id],pages[id]()];
  }
  function sheets(kind,id){
    if(kind==='panel')return panel(id);
    if(kind==='week')return ['完整日历',schedule()];
    if(kind==='agenda')return eventPanel(id);
    if(kind==='evidence')return ['提醒的依据',decision(rowFor(id),true)];
    if(kind==='delivery')return delivery(id);
    if(kind==='precheck')return precheck(id);
  }
  function click(d){
    if(d.agenda){
      const origin=modal?.kind==='track'?modal.id.text:null;
      openSheet('agenda',d.agenda);
      modal.origin=origin;
    }else if(d.why)openSheet('evidence',+d.why);
    else if(d.showDay){calDate=new Date(+d.showDay*1000);nav('schedule')}
    else if(d.step||d.day||d.cal){
      calDate=d.day?new Date(+d.day):d.step?+d.step?daysAfter(calDate,+d.step):new Date():d.cal==='today'?new Date():daysAfter(calDate,+d.cal*(innerWidth<=860?3:7));
      paintSheet();
    }else if(d.delivery)openSheet('delivery',+d.delivery);
    else if(d.precheck)openSheet('precheck',+d.precheck);
    else if('reviewModel' in d){
      const id=modal.id;
      openSheet('model');
      modal.resume=()=>openSheet('precheck',id);
    }else if(d.copyResult){
      const id=+d.copyResult,o=byId('outbox',id);
      if(!o?.published||o.body==='[已清除]')return true;
      const fragment='「'+(doc(id)?.content||o.body)+'」';
      if(draft.length+fragment.length+1>12000){toast('草稿太长，先精简再引用。');return true}
      draft+=(draft?'\n':'')+fragment;
      nav('chat');$('#input').focus();
      toast('已插入可编辑的文字，发送前请确认数据范围');
    }else if(d.calendarOp){
      const msg={adjust:'已调整本机提醒',keep:'保留原本机提醒',undo:'已撤销，恢复原提醒',unlink:'停止留意，保留本机提醒'};
      act('attention',{op:d.calendarOp,follow:+d.fid,revision:d.rev,signature:d.proof},()=>{
        if(modal?.kind==='evidence'||modal?.kind==='agenda')closeSheet();
        toast(msg[d.calendarOp]);
      });
    }else return false;
    return true;
  }
  function submit(f){
    if(f.id==='calendarBind'){submitBinding(f);return true}
    if(f.id!=='handoffForm')return false;
    const text=f.elements.text.value.trim();
    if(!/^@dsh .+/s.test(text))return toast('请以 @dsh 和空格开头，并写明复核要求。')||true;
    act('chat',{mori:true,text,review_delivery:modal.id,model_version:modal.version},()=>{closeSheet();Personal.latest()});
    return true;
  }
  return {live,scope,agendaPanel,watchRows,linked,pending,rowFor,decision,tracking,sheets,click,submit,
    bindTime,doc,fileLink};
})();

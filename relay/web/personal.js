'use strict';
// The projection only uses published deliveries, never prompts or raw ticket results.
const Personal=(()=>{
  const apps={calendar:'飞书日历',docs:'飞书文档',im:'飞书消息',mail:'飞书邮箱'};
  const purpose={calendar:'查看今天的日程时间和标题',docs:'搜索标题，选择后仅读取选中的文档',im:'按关键词查找项目消息，选择后读取单条消息',mail:'检索邮件摘要，选择后读取单封邮件'};
  let selected=[],query='',hits=[],identity=null,app='docs',picking=false,isolated=false;
  const info=()=>D.personal;
  const link=f=>info().appointments.find(x=>x.follow===f.id);
  const active=f=>['active','paused'].includes(f.status)&&!['sweep','dream'].includes(f.kind);
  const when=f=>(f.status==='paused'?'已暂停 · ':f.status==='active'?'':'已结束 · ')+stamp(f.due);
  const appInfo=a=>info().connections.find(x=>x.app===a);
  const connected=a=>appInfo(a)?.expires>Date.now()/1000;
  const pending=event=>info().pending.find(p=>p.event===event);
  const line=(s,n=62)=>s.length>n?s.slice(0,n)+'…':s;
  const jump=(key,title,summary='',right='查看',more='')=>`<button class="p-row" ${key}><span><b>${esc(title)}</b>${summary?`<small>${esc(summary)}</small>`:''}${more}</span><em>${esc(right)} ${ico('chev')}</em></button>`;
  // The visible stream always spans the whole workspace. Split delayed results
  // from their question only when another message intervened.
  let projection;
  function index(){
    if(projection?.state===D)return projection;
    const turns=new Map(info().turns.map(v=>[v.event,v]));
    const events=new Map(D.inbox.map(e=>[e.id,e])),out=new Map(D.outbox.map(o=>[o.id,o]));
    const rows=[],locations=new Map(),dates=new Map();
    for(const row of D.conversation){
      if(row.notice){rows.push({...row,anchor:'notice-'+row.notice,order:row.event});continue}
      rows.push({...row,anchor:'turn-'+row.event,order:row.event,replies:[]});
      for(const reply of row.replies){
        const o=out.get(reply.delivery);
        const final=o?.published&&['answer','no_answer','failed','approval','blocked','cancelled'].includes(reply.status);
        rows.push({event:row.event,order:final?(o.event||row.event):row.event,time:final?Math.max(o.published,row.time):row.time,
          reply,anchor:'reply-'+row.event+'-'+(reply.ticket||0)});
      }
    }
    rows.sort((a,b)=>a.time-b.time||a.order-b.order);
    const feed=[];
    for(const row of rows){
      if(!row.reply){feed.push(row);continue}
      const last=feed.at(-1);
      if(last?.event===row.event&&!last.notice)last.replies.push(row.reply);
      else feed.push({...row,late:true,replies:[row.reply]});
      if(row.reply.delivery)locations.set(row.reply.delivery,feed.at(-1).anchor);
    }
    for(const f of D.follows.filter(active)){
      const event=link(f)?.event;
      if(event){if(!dates.has(event))dates.set(event,[]);dates.get(event).push(f)}
    }
    return projection={state:D,feed,events,out,turns,locations,dates};
  }
  const anchorAttr=anchor=>'data-locate="'+esc(anchor)+'"';
  function project(){
    const idx=index();
    if(idx.work)return idx.work;
    const {turns,events,out,locations}=idx, jobs=new Map(),owners=new Map();
    for(const row of D.conversation){
      const e=events.get(row.event);
      if(!e)continue;
      const u=turns.get(e.id),alarm=e.follow&&byId('follows',e.follow);
      const id=u?.work||owners.get(e.ticket)||(alarm&&link(alarm)?.event)||e.id;
      const notice=row.notice&&out.get(row.notice);
      let item=jobs.get(id);
      if(!item){
        item={id,title:line(e.body,78),rows:[],tickets:new Set(),files:[],dates:[],done:'',work:false,
          time:row.time,anchor:'turn-'+e.id,series:u?.series};
        jobs.set(id,item);
      }
      item.rows.push(row);item.time=Math.max(row.time,item.time);
      if(u?.label)for(const label of u.label.split('\n'))if(!item.files.includes(label))item.files.push(label);
      if(u?.deliverable||(!u&&e.ticket)||['freefall','dsh'].includes(byId('tickets',e.ticket)?.agent))item.work=true;
      if(e.ticket){item.tickets.add(e.ticket);owners.set(e.ticket,id)}
      if(notice?.published){
        const latest=alarm&&(info().watchFacts||[]).find(w=>w.follow===alarm.id);
        const relevant=e.kind!=='watch.hit'||(alarm?.status==='active'&&(!latest||latest.event===e.id));
        if(relevant&&!notice.displayed&&(['alert','question'].includes(notice.purpose)||
            (notice.purpose==='result'&&row.parts?.length))){
          item.alert=notice.body;item.alertAt='notice-'+row.notice;
        }
        if(e.source==='mori.calendar'){item.alert=null;item.alertAt=null}
        if(notice.purpose==='result'){item.work=true;item.done=notice.body;item.anchor='notice-'+row.notice}
      }
      for(const reply of row.replies||[]){
        if(reply.ticket){item.tickets.add(reply.ticket);owners.set(reply.ticket,id)}
        const o=out.get(reply.delivery);
        if(!o?.published)continue;
        if(reply.status==='answer'&&(!u?.deliverable||e.ticket||reply.ticket)){
          item.done=o.body;item.anchor=locations.get(o.id);
          item.delivery=o.purpose==='result'?o.id:null;
          item.file=D.operations?.readbacks?.[o.id]?.findLast(r=>r.name)?.name;item.time=Math.max(item.time,o.published);
        }
        if(o.purpose==='question')item.question=o.body;
      }
    }
    for(const f of D.attachments){
      const item=jobs.get(turns.get(f.event)?.work||f.event);
      if(item&&!turns.get(f.event)?.source&&!item.files.includes(f.name))item.files.push(f.name);
    }
    for(const f of D.follows.filter(active)){
      const item=jobs.get(link(f)?.event);
      if(item)item.dates.push(f);
    }
    for(const item of jobs.values()){
      const p=info().pending.find(x=>item.rows.some(r=>r.event===x.event));
      const tasks=[...item.tickets].map(id=>byId('tickets',id)).filter(Boolean);
      const ask=tasks.find(need), run=tasks.find(t=>['working','queued','collecting'].includes(t.stage));
      const decision=p?(p.choices.length>1?'有 '+p.choices.length+' 份资料，采用哪份？':'还缺核对资料，选择一份或先用已有信息。'):
        ask?(item.question||STAGE[ask.stage]||'等你确认'):item.alert;
      if(p)item.anchor='turn-'+p.event;
      else if(ask||run){
        const turn=item.rows.findLast(r=>r.replies?.some(o=>o.ticket===(ask||run).id));
        const delivery=turn?.replies.find(o=>o.ticket===(ask||run).id)?.delivery;
        if(turn)item.anchor=locations.get(delivery)||'turn-'+turn.event;
      }
      if(!p&&!ask&&item.alertAt)item.anchor=item.alertAt;
      item.group=decision?'需要你':run?'进行中':item.work&&item.done&&(!tasks.length||tasks.some(t=>t.stage==='done'))&&!(!tasks.length&&item.dates.length)?'已完成':'';
      item.summary=line(decision||(run?(run.stage==='queued'?'已排队':'正在处理')+' · '+(D.agents[run.agent]?.name||'Mori'):item.done)||'',90);
      item.action=p?'选资料':decision?'查看':run?'看进度':'看结果';
      item.due=Math.min(...item.dates.filter(f=>f.status==='active').map(f=>f.due));
    }
    return idx.work=[...jobs.values()].sort((a,b)=>a.due-b.due||b.time-a.time);
  }
  function home(){
    nav('chat');latest();$('#input')?.focus({preventScroll:true});
  }
  function latest(){
    const sc=$('#scroll');
    if(sc)sc.scrollTop=sc.scrollHeight;
  }
  function locate(anchor){
    if(view!=='chat')nav('chat');else if(modal)closeSheet();
    const el=document.getElementById(anchor);
    if(!el)return toast('这条记录已更新，请重新查找。');
    el.focus({preventScroll:true});el.scrollIntoView({block:'center'});
  }
  function send(data,{plain=false,keep=false}={}){
    if(busy)return;
    const submitted=draft,task={...data,mori:true};
    if(!plain&&selected.length)task.resources=selected.map(r=>r.id);
    if(!plain&&selected.some(r=>r.linked))task.linked=true;
    if(!plain&&isolated)task.isolated=true;
    const model=D.operations?.model;
    if(model)task.model_version=task.isolated?'local':model.version;
    if(model?.primary==='deepseek-flash' && model.version==='local' && !modelLocal && !plain &&
        !task.isolated && !task.resources && !task.attachment && !task.follow && !task.reply_to &&
        !task.ticket && !task.external_action && (!task.text.startsWith('@') || /^@dsh(?:\s|$)/i.test(task.text))){
      openSheet('model','send');
      modal.resume=()=>{if(draft===submitted)send(data,{plain,keep})};
      return;
    }
    act('chat',task,result=>{
      if(result.choices||result.watch||result.chooseWatch){
        openSheet(result.watch?'track':'associate',{...result,text:task.text});
        return;
      }
      if(!keep&&draft===submitted&&draft.trim()===task.text)draft='';
      if(!plain){
        isolated=false;quoteTo=replyTo=null;
        if(task.attachment===attachment)attachment=null;
        selected=[];
      }
      if(view==='chat')latest();
    });
  }
  function trackForm(id){
    const options=['im','mail'].filter(connected).map(a=>`<option value="${a}">${a==='im'?'飞书群消息':apps[a]} · 每 5 分钟检查</option>`).join('');
    return ['要我留意什么变化？',`${Desk.tracking(id)}${D.operations?.catalog?Controls.weatherLink():''}<h3>按关键词留意来信</h3><form id="trackForm">
      ${id.targets?.length>1?field('要留意哪一件事？',`<select class="p-input" name="target" required>
        ${id.targets.length>1?'<option value="" disabled selected>请按内容选择</option>':''}
        ${id.targets.map(t=>`<option value="${t.event}">${esc(line(t.title,42))}</option>`).join('')}
        <option value="!">只按下面的关键词跟进</option></select>`):''}
      ${field('留意哪一句话或关键词',`<input class="p-input" name="title" maxlength="50" placeholder="例如班次号或活动名称" value="${esc(id.watch.title)}" required>`)}
      ${field('只检查这个来源',`<select name="app" class="p-input" required><option value="" disabled selected>选择来源</option><option value="inbox">已接入的本机来信</option>${options}</select>`)}
      ${field('关注至',`<input type="datetime-local" required class="p-input" name="date" value="${localInput(new Date(id.watch.due*1000))}">`)}
      <p class="note">本机来信只含已接入的事件。飞书只查匹配摘要，不读正文。服务在线且授权有效时跟进，授权结束会暂停。</p>
      <div class="actions"><button class="btn pri">开始关注</button><button type="button" class="btn" data-close>暂不关注</button></div>
      ${!options?'<button type="button" class="text-link" data-connect="im">连接飞书群消息</button>':''}
    </form>`];
  }
  function associations(id){
    if(id.chooseWatch)return ['停止哪一项关注？',id.chooseWatch.map(w=>jump(`data-stop-watch="${w.id}"`,w.title,'只停止这项跟进','停止')).join('')];
    return ['你说的是哪一个？',id.choices.map(c=>jump(`data-answer-ref="${c.event}"`,c.title,'','选这个')).join('')+
      '<button class="btn" data-answer-ref="0">都不是，只按这条消息回答</button>'];
  }
  function top(){
    const jobs=project().filter(x=>x.group==='需要你');
    const count=jobs.length+info().suggestions.length+Desk.pending().length;
    const title=Desk.pending()[0]?.title||jobs[0]?.title||info().suggestions[0]?.title;
    return `<button class="p-home" data-home aria-label="${esc(D.settings.name)}，回到最新消息">${avatar(44)}<b>${esc(D.settings.name)}</b></button>
      <nav class="p-tabs" aria-label="常用入口">
      <button data-nav="tasks" aria-label="进展${count?'，'+count+' 件待确认':''}">${ico('progress')}进展${count?'<i></i>':''}${title?`<span class="p-summary">${esc(line(title,16))}</span>`:''}</button>
      <button data-nav="schedule">${ico('cal')}日程</button>
      <button data-nav="find" title="搜索" aria-label="搜索">${ico('search')}</button>
      <button data-nav="mine" title="我的" aria-label="我的">${ico('person')}</button></nav>`;
  }
  function homeNeed(){
    const item=project().find(x=>x.group==='需要你');
    const first=item?.title||Desk.pending()[0]?.title||info().suggestions[0]?.title;
    return first?`<button class="p-need" data-nav="tasks"><b>等你确认</b><span>${esc(line(first,46))}</span>${ico('chev')}</button>`:'';
  }
  function head(){
    const next=D.follows.find(f=>f.kind==='watch'&&f.status==='active'&&f.due>Date.now()/1000);
    return `<div class="p-welcome">${avatar(56,true)}<h1>${esc(D.settings.name)} 在这儿</h1></div>
      ${homeNeed()||(!next?'':`<button class="p-watch-line" data-follow="${next.id}">${ico('clock')} <span>正在留意 · ${esc(line(next.title,36))}</span>${ico('chev')}</button>`)}`;
  }
  function extras(event){
    const {turns,dates}=index(),turn=turns.get(event),p=pending(event),due=dates.get(event)||[];
    const evidence=(info().evidence||[]).filter(r=>r.event===event);
    if(!p&&!due.length&&!turn?.note&&!turn?.label&&!evidence.length)return '';
    const files=turn?.label?.split('\n')||[];
    return `<div class="p-extras">${due.map(f=>`<button class="chip" data-follow="${f.id}">${esc(when(f)+' '+f.title)}</button>`).join('')}
      ${turn?.note&&byId("memory",turn.note)?`<button class="chip" data-forget="${turn.note}" data-revision="${esc(byId("memory",turn.note).revision)}">撤销记忆</button>`:''}
      ${evidence.length?`<details data-handoff="context-${event}"><summary>用到的背景 · ${evidence.length} 项</summary>${evidence.map(r=>r.kind==='note'?jump('data-note="'+r.ref+'"',byId('memory',r.ref)?.body||'偏好已变化',r.destination==='cloud'?'已允许云端使用':'本机使用','查看与修改'):jump('data-jump="'+r.ref+'"',line(byId('inbox',r.ref)?.body||'原始消息',64),r.destination==='cloud'?'本页授权背景':'本机上下文','回看')).join('')}</details>`:''}
      ${files.length?`<details data-handoff="source-${event}"><summary>依据 · ${files.length} 项</summary>${files.map(x=>`<p>${esc(x)}</p>`).join('')}<small>仅显示这条消息使用的资料。</small></details>`:''}
      ${p?`<section class="p-choice"><b>${p.choices.length>1?'采用哪份资料？':'补充核对材料'}</b>
        ${p.choices.map(x=>jump('data-choose="'+x.id+'" data-for="'+event+'"',x.title,[x.owner,x.time?stamp(x.time):''].filter(Boolean).join(' · '),'仅读这一份')).join('')}
        <div class="actions"><button class="btn pri" data-picker data-for="${event}">从应用选择</button><button class="btn" data-attach data-for="${event}">上传文本</button><button class="btn" data-existing="${event}">先用已有信息</button><button class="btn" data-drop="${event}">停止</button></div></section>`:''}</div>`;
  }
  function supply(event,data){
    const p=pending(event);
    if(!p)return toast('资料请求已处理，请查看最新消息。');
    send({text:p.goal,resolve:event,...data},{plain:true,keep:true});
  }
  const chipList=()=>isolated?`<div class="chips"><button class="chip" data-unisolate>仅本条不关联历史 · 本机文字，记录保留 ×</button></div>`:selected.length?`<div class="chips">${selected.map(x=>`<button class="chip" data-remove="${x.id}">${esc(line(x.title,22))} ×</button>`).join('')}<small>${selected[0].linked?'仅本机分析这条群消息和唯一引用的文档':selected.length>1?'交办后选择采用哪一份':'只在本机读取这份资料'}</small></div>`:'';
  const groupRow=item=>jump(item.group==='已完成'&&item.delivery?'data-delivery="'+item.delivery+'"':anchorAttr(item.anchor),item.file||item.title,item.summary,item.action,
    `<small>${item.dates.length?item.dates.map(f=>esc(when(f)+' '+f.title)).join(' · '):stamp(item.time)}</small>`);
  function conflicts(){
    return Controls.proposalRow()+Desk.pending().map(x=>'<section class="desk-decision">'+Desk.decision(x)+'</section>').join('')+info().suggestions.map(s=>`<section class="p-choice"><b>${esc(s.title)}</b>
      <p>${stamp(s.start)} – ${stamp(s.end).split(' ').pop()} 还有空。需要在开始时提醒你吗？</p>
      <details><summary>为什么提醒我</summary><p>${esc(s.reason)} 依据飞书日历及你的偏好。只设本地提醒，不写日历。</p></details>
      <div class="actions">${[['remind','设本地提醒'],['later','稍后提醒'],['dismiss','这次不用']].map(([key,title])=>`<button class="btn" data-attend="${key}" data-signature="${s.signature}">${title}</button>`).join('')}</div></section>`).join('');
  }
  function tasks(){
    const items=project();let html='';
    for(const group of ['需要你','进行中','已完成']){
      const rows=items.filter(x=>x.group===group);
      if(group==='已完成')rows.sort((a,b)=>b.time-a.time);
      let body=group==='需要你'?conflicts():'';
      const series=new Set();
      for(const item of rows.slice(0,group==='已完成'?12:rows.length)){
        const family=item.series;
        if(family&&group==='已完成'){
          if(series.has(family))continue;
          series.add(family);
          const older=rows.filter(x=>x.id!==item.id&&x.series===family);
          body+=groupRow(item)+(older.length?`<details><summary>往期 · ${older.length}</summary>${older.map(groupRow).join('')}</details>`:'');
        }else body+=groupRow(item);
      }
      if(body)html+=`<section class="p-group"><h2>${group==='需要你'?'等你决定':group}</h2>${body}</section>`;
      if(group==='进行中')html+=Desk.watchRows();
    }
    return page('进展','',html?html+'<button class="text-link" data-nav="find">搜索消息与结果</button>':'<div class="p-empty">还没有交办的事。<button class="btn pri" data-home>交给 Mori</button></div>');
  }
  // Each match belongs to one visible message, source label or calendar entry.
  // Never combine words/dates across messages, or index unpublished ticket text.
  function matches(q){
    q=q.trim().toLowerCase();
    const relative=q.match(/^(今天|昨天|前天|上周|本周)/)?.[1];
    const words=q.slice(relative?.length||0).replace(/^的/,'').trim().split(/\s+/);
    const dateOK=t=>{
      if(!relative)return true;
      const today=dayStart(new Date()),day=dayStart(new Date(t*1000));
      if(relative.endsWith('周')){
        const monday=daysAfter(today,-((today.getDay()+6)%7)-(relative==='上周'?7:0));
        return day>=monday&&day<daysAfter(monday,7);
      }
      return +day===+daysAfter(today,-['今天','昨天','前天'].indexOf(relative));
    };
    const {feed,events,out,turns,locations}=index(),results=[];
    function add(kind,text,time,anchor,follow){
      if(!text||!dateOK(time))return;
      const lower=text.toLowerCase();
      if(!words.every(w=>lower.includes(w)))return;
      const at=Math.max(0,lower.indexOf(words[0])-22);
      results.push({kind,time,anchor,follow,text:(at?'…':'')+line(text.slice(at).trim(),110)});
    }
    for(const row of feed){
      const {anchor,event,time}=row;
      if(row.notice){
        const item=out.get(row.notice);
        if(item?.published)add('提醒',item.body,time,anchor);
        continue;
      }
      if(!row.late){
        const e=events.get(event);
        add(e?.source==='timer'?'定时任务':'你',e?.body,time,anchor);
        if(turns.get(event)?.label)add('资料',turns.get(event).label,time,anchor);
      }
      for(const reply of row.replies){
        const o=out.get(reply.delivery);
        if(o?.published)add(reply.status==='answer'?'答复':'进展',o.body,o.published,anchor);
      }
    }
    for(const [id,rows] of Object.entries(D.operations?.readbacks||{})){
      const o=out.get(+id),name=rows.findLast(r=>r.name)?.name;
      if(o?.published&&name&&locations.has(+id))add('文件',name,o.published,locations.get(+id));
    }
    for(const file of D.attachments){
      const e=events.get(file.event);
      if(e&&!turns.get(file.event)?.label)add('附件',file.name,e.created,'turn-'+e.id);
    }
    for(const f of D.follows.filter(f=>!['dream','sweep'].includes(f.kind)))
      add('日程',f.title,f.due,null,f.id);
    for(const [i,e] of (info().agenda||[]).entries()){
      const size=results.length;
      add('飞书日历',e.title,e.start);
      if(results.length>size)results.at(-1).agenda=e.version||'i'+i;
    }
    return results.sort((a,b)=>b.time-a.time);
  }
  function find(){
    const q=query.trim();
    const body=q?matches(q).map(r=>jump(r.agenda?'data-agenda="'+r.agenda+'"':r.follow?'data-follow="'+r.follow+'"':anchorAttr(r.anchor),r.text,stamp(r.time),r.kind)).join(''):
      project().filter(x=>x.group==='已完成').sort((a,b)=>b.time-a.time).slice(0,5).map(x=>jump(x.delivery?'data-delivery="'+x.delivery+'"':anchorAttr(x.anchor),x.file||line(x.done,90),stamp(x.time),'结果')).join('');
    return page('搜索','',`<input id="findInput" class="p-input" type="search" aria-label="搜索本机内容" value="${esc(query)}" placeholder="搜消息、结果、资料名和日程"><div class="p-group">${q||body?`<h2>${q?'搜索结果':'最近交付'}</h2>`:''}${body||empty(q?'没有匹配的本机记录':'输入关键词，也可以加上“昨天”或“上周”')}</div>`);
  }
  function mine(){
    return page('我的','',`<div class="p-profile">${avatar(54,true)}<b>${esc(D.settings.name)}</b><button class="btn sm" data-open="persona">定制</button></div>
    <section class="p-group">${jump('data-nav="apps"','连接的应用','飞书、通用邮件和日历','管理')}
    ${jump('data-nav="memory"','记忆与偏好','已记住的事、指令与学习规则','管理')}
    ${D.operations?.catalog?jump('data-open="tools"','工具与技能','本机文件、预览、网页、MCP 和独立核对','管理'):''}
    ${D.channels?jump('data-open="privateChannels"','本人私聊','指定接收提醒的账号，管理手机交办','配对'):''}
    ${jump('data-nav="team"','可用的 Agent','成员、接入与调用权限','管理')}
    ${D.operations?.model?jump('data-open="model"','模型与数据',D.operations.model.model+' · 费用与云端范围','设置'):''}
    ${jump('data-open="privacy"','通知与隐私','安静时段、主动提醒、活动记录与诊断','设置')}</section>
    <button class="text-link" data-open="action">准备邮件或草稿 PR · 先预览</button>`);
  }
  function connectors(){
    return page('连接的应用','使用本机飞书登录。连接后按需读取，持续检查需要单独开启。',Object.keys(apps).map(a=>{
      const c=appInfo(a);
      return jump('data-connect="'+a+'"',apps[a],c?c.label+' · '+(c.error||(c.synced?'上次读取 '+stamp(c.synced):'按需只读')):purpose[a],c?'管理':'连接');
    }).join('')+jump('data-generic="imap"','通用邮件','IMAP · 仅接收新来信','配置')+jump('data-generic="calendar"','通用日历','iCalendar · 只读订阅','配置')+
    (D.operations?.catalog?jump('data-open="tools"','本机文件和外部工具','查看各工具的读取与写入范围','管理'):'')+
    (D.channels?jump('data-open="privateChannels"','本人私聊','飞书、Telegram 与微信 iLink','管理'):'')+
    '<button class="text-link" data-open="sources">其他事件来源</button>');
  }
  const cadence={daily:'每天',weekdays:'工作日',weekly:'每周','2h':'每两小时'};
  function follow(f){
    const rel=link(f), latest=D.inbox.filter(e=>e.follow===f.id&&['timer.fire','watch.hit'].includes(e.kind)).at(-1);
    const sub=info().subscriptions.find(x=>x.follow===f.id);
    const prev=latest&&D.outbox.find(o=>o.event===latest.id&&o.published);
    const recent=rel?.last_result;
    return `<p class="note">${cadence[f.cadence]||calType(f)} · ${f.kind==='watch'?'截止':'下次'} ${esc(when(f))}</p>
    ${sub?`<p>${apps[sub.app]} · 每 5 分钟 · ${esc(sub.error||(sub.last?'上次成功 '+stamp(sub.last):'等待首次检查'))}</p>`:''}
    ${Controls.coverage(f)}${Controls.route(f)}
    ${rel?.event?`<button class="text-link" ${anchorAttr("turn-"+rel.event)}>查看原话</button>`:''}
    ${latest?`<p>上次 · ${stamp(latest.created)} · ${esc(line(prev?.body||'没有新内容',140))}</p>`:''}
    ${recent?`<button class="text-link" ${anchorAttr("turn-"+recent)}>查看上次结果</button>`:''}
    ${Desk.rowFor(f.id)?`<button class="text-link" data-why="${f.id}">查看关联的飞书日程</button><p class="note">手动改期、暂停或取消将停止留意，飞书日历不受影响。</p>`:''}
    ${active(f)?`<form id="moveForm">${field('仅修改这一次',`<input type="datetime-local" required name="date" class="p-input" value="${localInput(new Date(f.due*1000))}">`)}
      <input type="hidden" name="expected" value="${f.due}"><div class="actions"><button class="btn pri">保存时间</button>
      ${f.cadence&&f.status==='active'?`<button type="button" class="btn" data-fop="skip" data-id="${f.id}">跳过下次</button>`:''}
      <button type="button" class="btn" data-fop="${f.status==='paused'?'resume':'pause'}" data-id="${f.id}">${f.status==='paused'?'恢复':f.cadence?'暂停整条规则':'暂停'}</button>
      ${f.kind!=='digest'?`<button type="button" class="btn" data-fop="cancel" data-id="${f.id}">取消跟进</button>`:''}</div></form>`:''}`;
  }
  function calendarNote(){
    const f=D.follows.filter(x=>active(x)&&x.status==='active').sort((a,b)=>a.due-b.due)[0],c=appInfo('calendar');
    return `<div class="p-next">${f?`<button data-follow="${f.id}">下一条 · ${stamp(f.due)} ${esc(line(f.title,24))}</button>`:'暂无待执行安排'}${c?.observe?`<button data-connect="calendar">${esc(c.error||'飞书参考 · '+stamp(c.synced))}</button>`:''}</div>`;
  }
  const watchOptions=()=>`<label id="watchOptions" class="p-field" hidden>关注来源<select name="app" class="p-input"><option value="">已接入的本机来信</option>${['im','mail'].filter(connected).map(a=>`<option value="${a}">${a==='im'?'飞书群消息':apps[a]} · 每 5 分钟，至授权或关注结束</option>`).join('')}</select></label>`;
  function sheets(kind,id){
    if(kind==='track')return trackForm(id);
    if(kind==='clarify')return associations(id);
    if(kind==='chattools'&&isolated)return ['仅本条不关联历史','<p>只用本机文字，不读取其他消息、偏好或应用。本条记录仍保留。</p><button data-unisolate class="btn">取消</button>'];
    if(kind==='privacy')return ['通知与隐私',`<div class="qrow">安静时段 22:00 – 08:00<button role="switch" class="switch space" data-quiet aria-label="安静时段" aria-checked="${D.settings.quiet}"></button></div>
      ${jump('data-open="prefs"','主动提醒上限','每天最多 '+D.settings.limit+' 条','调整')}
      <div class="qrow">关联近期消息并从来信反馈中学习<button role="switch" class="switch space" data-learning aria-label="允许学习" aria-checked="${info().learning}"></button></div>
      ${Controls.privacy()}
      ${jump('data-nav="inbox"','活动记录','来信与已处理的通知','查看')}${jump('data-nav="ideas"','学习建议','由你确认后才采用','查看')}
      <button data-kernel class="btn">诊断</button>`];
    if(kind==='follow')return [byId('follows',id).title,follow(byId('follows',id))];
    if(kind==='generic')return [id==='imap'?'通用邮件':'通用日历',`<p>在本机终端设置 ${id==='imap'?'RELAY_IMAP_HOST、RELAY_IMAP_USER 和 RELAY_IMAP_PASSWORD':'RELAY_CALENDAR_URL'}。凭据只在连接器进程使用。</p>
      <div class="body-block"><code>python3 -m relay.connect ${id} --port ${location.port} --home ${esc(shellPath(info().connectorHome))}</code></div><p>使用和 Relay 相同的数据目录。按 Ctrl+C 可停止接收。</p><button class="btn" data-nav="inbox">查看接收记录</button>`];
    if(kind==='picker')return ['从应用选择',`<p class="note">先找资料，再选本次允许读取的内容。「群消息及引用文档」只搜索含飞书 docx 链接的群文本消息，交办后一起读取两份资料。</p>
      <form id="sourceForm"><div class="actions"><select class="p-input" name="source" aria-label="应用">${Object.keys(apps).map(a=>`<option value="${a}" ${a===app?'selected':''}>${apps[a]}${connected(a)?'':' · 未连接'}</option>`).join('')}<option value="linked" ${app==='linked'?'selected':''}>群消息及引用文档</option></select>
      <input name="word" class="p-input" maxlength="50" aria-label="关键词" placeholder="关键词，群文档留空可查直链"><button class="btn pri">查找</button></div></form>
      <div id="pickList">${hits.map(x=>jump('data-pick="'+x.id+'"',x.title,[x.owner,x.time?stamp(x.time):''].filter(Boolean).join(' · '),id.items.some(y=>y.id===x.id)?'取消选择':'选择')).join('')}</div>
      <div class="actions"><button class="btn" data-close>取消</button><button class="btn pri" data-picked>使用所选 · ${id.items.length}</button></div>`];
    if(kind==='connection'){
      const c=appInfo(app), affected=info().subscriptions.filter(x=>x.app===app).map(x=>byId('follows',x.follow)?.title);
      return [apps[app],`<p>${purpose[app]}。飞书登录可能还有其他权限，Relay 只使用只读接口。选择的正文仅交给本机模型。</p>
       ${c?`<p class="note">${esc(c.label)} · 至 ${stamp(c.expires)} · ${c.synced?'上次读取 '+stamp(c.synced):'尚未读取'}</p>${c.error?`<p role="alert">${esc(c.error)}</p>`:''}
       <div class="actions">${connected(app)?'<button class="btn" data-picker>选资料</button>':''}${connected(app)&&c.observe?'<button class="btn" data-sync>同步日历</button>':''}</div>`:''}
       ${identity?`<form id="connectForm"><b>${esc(identity.name)}</b>${field('允许按需只读', '<select name="hours" class="p-input"><option value="1">1 小时</option><option value="24">1 天</option><option value="168">7 天</option></select>')}
       ${app==='calendar'?'<label><input type="checkbox" name="observe"> 每 5 分钟只读同步未来 7 天的日程，检查会前冲突。可指定要留意的时间变化</label>':''}
       <div class="actions"><button class="btn pri">确认连接${picking?'并返回选择':''}</button></div></form>`:
       `<button class="btn pri" data-inspect>${c?'重新连接':'检查本机飞书账号'}</button>`}
       <p class="note" id="appStatus" role="status"></p>
       ${c?`<p>断开后立即停止读取。${affected.length?'将暂停 '+esc(affected.join('、')):'不会退出飞书账号。'}</p>
        <label><input id="purge" type="checkbox"> 同时清除已选原文和关联结果，保留原始提问</label><div class="actions"><button class="btn" data-disconnect-app>断开连接</button></div>`:''}
       ${app==='mail'?'<button class="text-link" data-generic="imap">使用通用邮件</button>':''}`];
    }
    return null;
  }
  async function request(data,callback){
    const target=modal;
    const el=$('#appStatus')||$('#pickList');
    if(target?.waiting)return;
    if(target)target.waiting=true;
    if(el)el.textContent='正在连接飞书…';
    try{
      const result=await api('apps',data);
      if(target===modal)callback(result);
      await refresh(true);
    }catch(e){if(target===modal){if(el)el.textContent=e.message;else toast(e.message)}}
    finally{if(target)target.waiting=false}
  }
  function connect(a,fromPicker=false){identity=null;app=a;picking=fromPicker;openSheet('connection')}
  function click(d){
    if('home' in d)home();
    else if(d.locate)locate(d.locate);
    else if('latest' in d)latest();
    else if('isolate' in d){
      if(!unified())return toast('请先启用本机 Mori。')||true;
      if(attachment||replyTo||quoteTo||selected.length)return toast('请先移除附件或引用。')||true;
      closeSheet();isolated=true;paintMain();$('#input')?.focus();
    }
    else if('unisolate' in d){isolated=false;closeSheet();paintMain()}
    else if('answerRef' in d&&modal?.kind==='clarify'){
      const text=modal.id.text;closeSheet();
      send({text,reference:+d.answerRef},{plain:true});
    }
    else if(d.stopWatch&&modal?.kind==='clarify'){
      const text=modal.id.text;
      act('follow',{id:+d.stopWatch,op:'cancel'},()=>{closeSheet();if(draft.trim()===text)draft='';toast('已停止这项关注')});
    }
    else if('track' in d)openSheet('track',{watch:{title:'',due:Math.floor(Date.now()/1000)+172800}});
    else if(d.attend)act('attention',{op:d.attend,signature:d.signature});
    else if('learning' in d)act('settings',{learning:!info().learning});
    else if(d.forget)act('forget',{id:+d.forget,revision:d.revision},()=>{closeSheet();toast('已忘记。原始聊天仍保留。')});
    else if(d.drop)act('drop-material',{event:+d.drop},()=>toast('已停止等待资料'));
    else if(d.existing)supply(+d.existing,{});
    else if(d.choose)supply(+d.for,{resources:[d.choose]});
    else if(d.connect)connect(d.connect);
    else if(d.generic)openSheet('generic',d.generic);
    else if('picker' in d&&isolated&&!d.for)toast('请先取消本条不关联历史，再添加资料。');
    else if('picker' in d){hits=[];openSheet('picker',{event:+d.for||0,items:d.for?[]:[...selected]})}
    else if('inspect' in d)request({op:'inspect',app},r=>{identity=r;paintSheet()});
    else if('sync' in d)request({op:'refresh',app},()=>{closeSheet();toast('日历已同步')});
    else if('disconnectApp' in d)request({op:'disconnect',app,purge:$('#purge').checked},()=>{
      const keep=x=>x.app!==app&&!(x.linked&&app==='docs');selected=selected.filter(keep);hits=[];closeSheet();toast('已断开，停止后续读取')});
    else if(d.pick){
      const item=hits.find(x=>x.id===d.pick);
      if(!item)return true;
      const basket=modal.id.items;
      if(basket.length&&!basket.some(x=>x.id===d.pick)&&(item.linked||basket.some(x=>x.linked)||modal.id.event)){
        toast('请先取消其他选择，本次只使用一份资料。');return true;
      }
      modal.id.items=basket.some(x=>x.id===d.pick)?basket.filter(x=>x.id!==d.pick):[...basket,item];
      paintSheet();
    }
    else if('picked' in d){
      const {items,event}=modal.id;
      if(!items.length){toast('先选择一份资料。');return true;}
      closeSheet();
      if(event){
        supply(event,{resources:[items[0].id],...(items[0].linked?{linked:true}:{})});
      }else{
        selected=items;attachment=null;
        if(view!=='chat')nav('chat');else paintMain();
        $('#input')?.focus();
      }
    }
    else if(d.remove){selected=selected.filter(x=>x.id!==d.remove);paintMain()}
    else return false;
    return true;
  }
  function submit(id,data){
    if(id==='trackForm'&&modal?.kind==='track'){
      const target=modal.id;
      const follow={kind:'watch',title:data.title.trim(),due:Math.floor(+new Date(data.date)/1000),app:data.app==='inbox'?'':data.app};
      if(!follow.title||follow.due<=Date.now()/1000){toast('请填写关注词和未来的截止时间。');return}
      closeSheet();
      send({text:target.text||'留意'+follow.title,follow,...(data.target==='!'?{}:target.targets?.length?{reference:+data.target||target.targets[0].event}:{})},{plain:true,keep:!target.text});
    }
    if(id==='sourceForm'){
      app=data.source;
      const linked=app==='linked';
      const missing=(linked?['im','docs']:[app]).find(a=>!connected(a));
      if(missing)connect(missing,modal.id);
      else request({op:'search',app:linked?'im':app,linked,query:data.word},r=>{hits=r.items;paintSheet();if(!hits.length)$('#pickList').textContent='没有找到匹配内容。'});
    }
    if(id==='connectForm')request({op:'connect',app,identity:identity.identity,hours:+data.hours,observe:!!data.observe},()=>{
      if(picking)openSheet('picker',picking);else closeSheet();toast('已连接'+apps[app]+' · 只读');
    });
    if(id==='moveForm')act('follow',{id:modal.id,expected:+data.expected,op:'move',due:Math.floor(+new Date(data.date)/1000)},()=>{closeSheet();toast('已更新本次时间')});
  }
  return {localOnly:()=>isolated||selected.length>0,top,head,homeNeed,extras,chipList,send,tasks,find,mine,connectors,sheets,submit,click,watchOptions,calendarNote,
    index,matches,latest,locate,supply,
    setQuery:value=>{query=value},project};
})();

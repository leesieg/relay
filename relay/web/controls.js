'use strict';
// Scoped controls for the existing panels. No second timeline, provider or client state.
const Controls=(()=>{
  const info=()=>D.operations||{};
  const choices=()=>info().connections||{};
  const skills=()=>info().skills||[];
  const channels=()=>D.channels||{pairs:[],routes:[],delivery:[]};
  const monitor=()=>D.personal.monitor||{};
  const proposals=()=>D.personal.candidates||[];
  const label=k=>info().catalog?.find(x=>x.name===k)?.label||k;
  const note=s=>`<p class="note">${esc(s)}</p>`;
  const section=(name,body)=>body?`<section class="p-group"><h2>${esc(name)}</h2>${body}</section>`:'';
  const link=(attrs,title,detail='',action='')=>`<button type="button" class="p-row" ${attrs}><span><b>${esc(title)}</b><small>${esc(detail)}</small></span><em>${esc(action)} ${ico('chev')}</em></button>`;
  const button=(attr,name,primary=false)=>`<button class="btn${primary?' pri':''}" type="button" ${attr}>${esc(name)}</button>`;
  const actions=(...a)=>`<div class="actions">${a.join('')}</div>`;
  const submitButton=name=>`<button class="btn pri" type="submit">${esc(name)}</button>`;
  const input=(name,extra='')=>`<input name="${name}" class="p-input" required ${extra}>`;
  const check=(key,text)=>`<label class="scope-check"><input name="${key}" type="checkbox" required><span>${esc(text)}</span></label>`;
  const toggle=(attr,title,active,hint)=>`<div class="scope-toggle"><div><b>${esc(title)}</b>${hint?note(hint):''}</div><button class="switch" role="switch" type="button" aria-label="${esc(title)}" aria-checked="${!!active}" ${attr}></button></div>`;
  const followBy=(k,id)=>monitor()[k]?.find(x=>x.follow===id);
  const routeFor=id=>channels().routes.find(r=>r.follow===id);
  const fmt=x=>x?stamp(x):'暂无记录';
  const nextDates=delta=>localInput(new Date(Date.now()+delta*60*1000));
  const sourceNames={folder:'本机文件夹',web:'公共网页',pdf:'预览 PDF',mcp:'只读 MCP 服务',member:'Codex 文字委托'};
  const hints={
    folder:'在选定目录读写纯文本。写入前核对内容，写入后读回。',
    web:'读取你给出的公开 HTTPS 链接，或检索中文维基百科。每次先确认。',
    pdf:'仅在本机定位一份可搜索的 PDF。切换文件需要重新选择。',
    mcp:'接入已经运行的本机只读服务。可用夜间最低温预报。',
    member:'仅交接你确认过的本条文字。使用本机登录的 Codex CLI。'
  };
  const channelNames={feishu:'飞书',telegram:'Telegram',weixin:'微信 iLink'};
  const sourceHint=(k,c)=>!c?hints[k]:k==='folder'?c.path+' · '+(c.write?'读取并逐次确认写入':'只读'):
    k==='pdf'?c.path:k==='mcp'?[c.server,c.version,c.tool].join(' · '):hints[k];
  const sourceRows=()=>Object.keys(sourceNames).map(k=>{
    const c=choices()[k];
    if(k==='pdf'&&!info().desktop&&!c)return '';
    return link(`data-scope-source="${k}"`,sourceNames[k],sourceHint(k,c),c?'已允许':'设置');
  }).join('');
  const skillsRow=s=>link(`data-scope-skill="${esc(s.name)}"`,s.label,s.when,s.enabled?'已启用':'未启用');
  function library(){
    const active=info().catalog?.filter(x=>!x.enabled).length||0;
    return ['工具与技能',section('允许 Mori 使用的范围',sourceRows())+
      section('技能',skills().map(skillsRow).join('')+button('data-open="addSkill"','导入本机技能'))+
      link('data-open="toolList"','逐项管理工具',active?'已暂停 '+active+' 项':'可单独暂停操作或查询','查看')];
  }
  function detail(k){
    const c=choices()[k];
    if(!Object.hasOwn(sourceNames,k))return ['权限',note('找不到这项设置。')];
    if(c)return [sourceNames[k],note(sourceHint(k,c))+(k==='mcp'&&c.tool==='night_forecast'?weatherLink():'')+
      note('断开后将停止使用这个来源，等待批准的相关操作也会失效。已发生的操作需单独核对。')+
      actions(button(`data-disconnect-scope="${k}" data-revision="${esc(c.revision)}"`,'断开并停止后续使用'))];
    const explanation={
      folder:'只读写这个目录第一层的普通文本文件，不能进入隐藏目录或跟随符号链接。读取的内容留在本机。',
      web:'访问网站会暴露你的网络地址。不会附带账号、历史消息或个人资料，网页内容不能授权其他动作。',
      pdf:'定位页码会在预览中打开此文件。只在本机读取文字，不发送截图。转写到文本编辑仍需本页操作权限。',
      mcp:'连接时将读取服务信息和工具说明。只允许 127.0.0.1 的 HTTP 服务。查询时再确认具体内容。',
      member:'单次委托使用你的 Codex 账号及其额度。没有登录时，先在本机登录 Codex CLI。启用后仍需逐条批准，不能读取你的项目。'
    };
    const fields=k==='folder'?field('专用文件夹的完整路径',input('path','placeholder="~/Documents/Mori"'))+
      '<label class="scope-check"><input type="checkbox" name="write"><span>允许提出写入请求，每次先看预览</span></label>':
      k==='pdf'?field('PDF 完整路径',input('path','placeholder="~/Documents/行程.pdf"')):k==='mcp'?
      field('本机 MCP 地址',input('url','type="url" placeholder="http://127.0.0.1:8766/mcp"'))+
      field('只允许这个只读工具',input('tool','maxlength="100" placeholder="night_forecast"'))+
      '<details><summary>如何接入预报</summary>'+note('在项目目录启动 python3 -m relay.forecast_mcp /预报文件完整路径.csv --port 8766。文件需要 place,date,low_c 三列，日期用 YYYY-MM-DD，温度用摄氏度。由你或你的应用保持预报文件更新。')+
      note('也可以运行 python3 -m relay.forecast_mcp --open-meteo 别名 纬度 经度 --allow-public-forecast --port 8766。只使用公开城市坐标，最多两位小数。此选项会联网，适用于个人非商业使用。')+
      note('本机命令行服务需停止工作区后，通过 python3 -m relay.mcp 登记。这里不接受启动命令。')+'</details>':'';
    const unavailable=k==='member'&&(!D.agents?.codex?.ready||D.settings.disabled.includes('codex'));
    return [sourceNames[k],note(hints[k])+note(explanation[k])+(unavailable?button('data-nav="team"','检查 Codex 接入'):
      `<form id="scopeConnect" data-kind="${k}">${fields}${check('confirm','我已核对以上使用范围')}${actions(submitButton('允许使用'),button('data-sheet-back','取消'))}</form>`)];
  }
  function toolList(){
    const tools=info().catalog||[];
    return ['单项权限',note('工具开启后，Mori 可以提出使用请求。具体能否执行，仍取决于来源、费用和你的授权。')+
      tools.map(t=>toggle(`data-tool-switch="${esc(t.name)}" data-enable="${!t.enabled}"`,t.label,t.enabled,
        t.destination+' · '+t.evidence+'。'+t.cost+'。'+t.revoke+'。')).join('')];
  }
  function skillPanel(id){
    const s=skills().find(r=>r.name===id);
    if(!s)return ['技能',note('技能已变化，请重新选择。')];
    const changed=s.added?.map(label).join('、');
    return [s.label,note(s.when)+note('版本 '+s.version+'。'+s.verify+'。')+
      section('依赖的只读工具',note(s.tools.map(label).join('、')||'不读取其他来源')+
      (changed?note('本次申请使用 '+changed+'。'):'')+note('子任务只做本机核对，不能派发任务、修改文件或发送消息。'))+
      actions(button(`data-enable-skill="${esc(s.name)}" data-revision="${esc(s.revision)}" data-enable="${!s.enabled}"`,
        s.enabled?'暂停这个技能':'确认以上范围并启用',!s.enabled))];
  }
  function install(){
    return ['导入本机技能',note('只接受已核对的 JSON 声明，限预算复核或行程准备两种只读方法。不会执行文件中的代码。')+
      `<form id="scopeSkill"><label class="p-field">选取本机声明文件<input type="file" class="p-input" name="manifest" accept=".json,application/json" required></label>
      ${check('confirm','我已检查文件来源。更新同名技能会先暂停它，权限需重新确认。')}${submitButton('仅安装，稍后确认权限')}</form>`];
  }
  function approval(t,event,receipt){
    const r=info().decisions?.[t.id];
    if(!r)return '';
    const submit={save_file:'确认写入',create_reminder:'登记提醒',read_web:'访问这页',search_web:'提交检索',mcp_read:'允许查询',delegate_member:'交给 Codex'};
    const attrs=`data-id="${t.id}" data-review="${event}"`;
    const title=r.mine?r.label+'前，确认一下':'请回到发起请求的页面确认';
    return `<section class="p-choice scope-approval"${receipt}><h3>${esc(title)}</h3>${r.mine?
      `<div class="scope-target">${esc(r.destination)}</div><pre tabindex="0">${esc(r.body)}</pre>${note(r.scope+'，'+r.cost)}`:''}
      ${actions(r.mine?button(attrs+' data-decide="approve"',submit[r.name]||'同意本次',true):'',button(attrs+' data-decide="reject"','取消'))}</section>`;
  }
  const statuses={waiting:'等待你确认',prepared:'准备中',dispatching:'正在执行',verified:'已核验',denied:'已拦截',
    cancelled:'已停止',failed:'未完成',unknown:'结果待核实，请勿重复执行',interrupted:'已中断',queued:'等待开始',running:'执行中'};
  function evidence(id){
    const steps=info().steps?.filter(r=>r.ticket===id&&r.name!=='answer')||[];
    if(!steps.length)return '';
    const children=info().children||[];
    const lines=steps.map(s=>{
      const details=children.filter(x=>x.step===s.id).map(x=>`<div class="scope-child">${esc(x.role)}　${esc(statuses[x.state]||x.state)}
        ${['queued','running'].includes(x.state)?button(`data-cancel-check="${esc(x.id)}"`,'单独停止'):''}</div>`).join('');
      const proof=s.evidence&&s.state==='verified'?'回执 '+s.evidence.slice(0,10):'';
      const decision=s.approval?button(`data-event="${s.approval}"`,'查看依据'):'';
      return `<li class="scope-step" data-status="${esc(s.state)}"><b>${esc(label(s.name))}　${esc(statuses[s.state]||s.state)}</b>
        <small>${esc(s.target)} · ${fmt(s.updated)}</small>${details}
        ${proof?`<small>${esc(proof)}</small>`:''}${decision}</li>`;
    }).join('');
    return section('操作记录',`<ol class="scope-steps">${lines}</ol>`);
  }
  function coverage(f){
    const x=followBy('coverage',f.id),w=followBy('weather',f.id),clock=followBy('clocks',f.id);
    let content=clock?.timezone?note('按 '+clock.timezone+' 的当地时间执行。'):'';
    if(clock?.problem&&f.status==='active')content+=note('本次已提醒，下一次待核对。'+clock.problem+' '+fmt(clock.recheck)+' 重试。');
    if(w)content+=note(w.place+' 的夜间最低温低于 '+w.threshold+'°C 时提醒，每 5 分钟查看本机预报。');
    if(w?.checked&&!x?.gap){
      const fresh=Date.now()/1000-w.checked<=600&&w.night===nextDates(0).slice(0,10);
      content+=note((fresh?'今晚':'上次核验')+' · '+w.night+' 最低 '+w.low+'°C'+(fresh?'':'，等待更新'));
    }
    const missed=followBy('missed',f.id);
    if(missed)content+=note('漏查 '+fmt(missed.start)+' 至 '+fmt(missed.end)+'。'+missed.reason);
    if(x){
      const gap=x.gap?'从 '+fmt(x.gap)+' 起覆盖不完整。'+(x.problem||''):'';
      content+=`<dl class="scope-range"><dt>上次检查</dt><dd>${fmt(x.checked)}</dd>
        <dt>已核对至</dt><dd>${fmt(x.covered_to)}</dd>
        ${f.status==='active'?`<dt>下次计划</dt><dd>${x.next_check>=f.due?'关注结束':fmt(x.next_check)}</dd>`:''}</dl>`+
        (gap?`<p class="scope-caution">${esc(gap)}</p>`:'');
    }else if(w&&f.status==='active')content+=note('等待首次检查，不会把缺少预报当作安全。');
    return content;
  }
  function summary(f,fallback){
    const w=followBy('weather',f.id),x=followBy('coverage',f.id);
    const place=w?w.place+' · 低于 '+w.threshold+'°C':fallback;
    return [place,x?.problem|| (x?.covered_to?'上次核对 '+stamp(x.covered_to):''),'至 '+stamp(f.due)].filter(Boolean).join(' · ');
  }
  function calendarImpact(x){
    const others=(x.related||[]).map(v=>`<li><time>${fmt(v.at)}</time>　${esc(v.title)}</li>`).join('');
    return (x.deadline?note('请在 '+fmt(x.deadline)+' 前决定。到时保留原提醒。'):'')+
      (others?`<div class="scope-near"><b>前后还有这些安排</b><ul>${others}</ul>${note('时间可能受影响。可以告诉 Mori 哪一项由你自己处理。')}</div>`:'');
  }
  function weatherLink(){
    const available=choices().mcp?.tool==='night_forecast';
    return link('data-open="coldWatch"','留意夜间低温',available?'选择地点、最低温与截止时间':'先连接你信任的本机预报','设置');
  }
  function coldWatch(request){
    const c=choices().mcp,ok=c?.tool==='night_forecast';
    if(!ok)return ['留意夜间低温',note('需要能提供夜间最低温的本机 MCP 工具 night_forecast。')+button('data-scope-source="mcp"','查看预报来源',true)];
    const offer=request?.watch, until=offer?.due?localInput(new Date(offer.due*1000)):nextDates(7*1440);
    const online=c.server?.startsWith('Open-Meteo · ');
    const label=online?c.server.slice('Open-Meteo · '.length).split(' · ').slice(0,-1).join(' · '):'';
    return ['留意夜间低温',note('只在今晚预报低于你设的温度时提醒。每天按本机日期判断，来源缺失会在进展里标出。')+
      (online?note('本机预报服务会向 api.open-meteo.com 查询固定城市坐标，缓存 20 分钟。按当地 18 时至次日 6 时的逐小时气温取最低值。别名和照看的事留在本机。'):'')+
      `<form id="coldWatch" data-revision="${esc(c.revision)}">
        ${field('要照看的事',input('title',`maxlength="50" placeholder="阳台薄荷" value="${esc(offer?.title||'')}"`))}
        ${field(online?'已指定的预报点':'只向本机预报服务发送地点',input('place',`maxlength="80" placeholder="预报文件中的地名" ${online?'readonly':''} value="${esc(label)}"`))}
        ${field('低于多少摄氏度时提醒',input('limit','type="number" min="-60" max="60" step="0.1"'))}
        ${field('关注至',input('until',`type="datetime-local" value="${until}"`))}
        ${check('confirm','允许每 5 分钟向 '+c.server+' 查询一次，直到关注结束。不会使用云模型。')}
        ${actions(submitButton('开始关注'))}</form>`];
  }
  function privacy(){
    return toggle('data-consent="urgent_calendar"','早于晨报的日程变更',D.settings.urgent_calendar,
      '仅限已关联的日程。若 08:00 再看已经太迟，允许在安静时段提醒一次。')+
      toggle('data-consent="suggest_preferences"','从我的话里提出建议',D.settings.suggest_preferences,
      '只观察开启后本人说的习惯与承诺。本机整理，经你确认才长期记住或跟进。')+
      link('data-open="mySuggestions"','偏好与跟进建议',proposalHint(),'查看');
  }
  function proposalHint(){
    const n=proposals().filter(x=>x.status==='pending').length;
    return n?n+' 条等你决定':D.settings.suggest_preferences&&D.personal.learning?'查看已确认的建议':'可以在通知与隐私里开启';
  }
  function proposalRow(){
    const pending=proposals().filter(x=>x.status==='pending');
    return pending.length?link('data-open="mySuggestions"','要我记住或跟进吗？',proposalHint(),'核对'):'';
  }
  function suggestions(){
    const pick=x=>link(`data-proposal="${x.id}"`,x.body,(x.kind==='commitment'?'跟进':'偏好')+' · '+fmt(x.created),
      x.status==='pending'?(x.prior?'有相似偏好':'决定'):'查看');
    return ['偏好与跟进建议',note('建议从你的原话产生。选择“仅这次”会保留原话，不写入长期偏好。')+
      section('等你决定',proposals().filter(x=>x.status==='pending').map(pick).join(''))+
      section('近期确认',proposals().filter(x=>x.status==='accepted').map(pick).join(''))+
      (!proposals().length?note('暂无可处理的建议。')+button('data-open="privacy"','检查使用范围'):'')];
  }
  function proposal(id){
    const x=proposals().find(r=>r.id===id);
    if(!x)return ['确认建议',note('建议已处理或到期。')];
    const preference=x.kind==='preference', base=`data-id="${id}" data-revision="${esc(x.revision)}"`;
    const choose=(op,text)=>button(base+` data-suggest="${op}"`,text);
    const view=`<blockquote>${esc(x.body)}</blockquote>`+button(`data-jump="${x.event}"`,'回到原话');
    if(x.status==='accepted')return ['已确认',view+note(x.note?'已记作长期偏好。':'已安排本机跟进。')+choose('undo',x.note?'撤销这条偏好':'取消这项跟进')];
    return [preference?'以后都这样做吗？':'需要我跟进吗？',view+
      note('这项建议在 '+fmt(x.expires)+' 失效。')+`<form id="suggestForm" ${base}>
      ${preference?(x.prior?check('conflict','另一条偏好为「'+x.prior+'」。我确认同时保留两条。'):''):
        field('提醒内容',input('title',`maxlength="200" value="${esc(x.body.slice(0,200))}"`))+
        field('本机提醒时间',input('at','type="datetime-local"'))}
      ${actions(submitButton(preference?'以后如此':'确认提醒'),choose('once','仅这次'),choose('dismiss','忽略'))}</form>`+
      actions(choose('less','这类建议暂停 30 天'))];
  }
  const transportStatus={queued:'等待投递',sending:'发送中',accepted:'平台已接收',cancelled:'已取消',expired:'已过期',unknown:'未确认，不重发'};
  function privateChannels(){
    const existing=channels().pairs.map(x=>link(`data-phone-pair="${x.id}"`,channelNames[x.kind]+' · '+x.owner,
      '机器人 '+x.account,x.runtime|| (x.seen?'上次连接 '+stamp(x.seen):'已配对'))).join('');
    return ['本人私聊',note('手机可以交办、追问和接收你指定的提醒。只处理本人私聊，不同步整条对话。审批、付费和桌面操作请回到本机。')+
      section('已配对',existing)+section('添加机器人',Object.entries(channelNames).map(([k,v])=>
        link(`data-phone-add="${k}"`,v,k==='feishu'?'使用飞书机器人权限，单独于只读资料授权':k==='telegram'?'需要自己的 Telegram Bot':'试用 · 需要已有的 iLink 机器人','配对')).join(''))];
  }
  function pairForm(k){
    const labels={feishu:['飞书应用 ID','本人在该应用的 Open ID'],telegram:['机器人数字 ID','本人数字 ID'],weixin:['iLink 机器人 ID','本人 iLink 用户 ID']};
    const [bot,owner]=labels[k];
    return ['配对'+channelNames[k],note('只填写稳定的账号标识。昵称、群号、访问令牌不能用来配对。')+
      `<form id="phonePair" data-kind="${k}">${field(bot,input('account','autocomplete="off" maxlength="100"'))}
        ${field(owner,input('owner','autocomplete="off" maxlength="100"'))}
        ${check('confirm','以上是我的机器人和本人账号。启用后允许向此私聊回复本人请求和指定提醒。')}
        ${submitButton('保存配对')}</form>`];
  }
  function pairPanel(id){
    const p=channels().pairs.find(r=>r.id===id);
    if(!p)return ['本人私聊',note('这项配对已解除。')];
    const slots=channels().routes.filter(r=>r.pair===id).map(r=>{
      const f=byId('follows',r.follow);
      return f?link(`data-follow="${f.id}"`,f.title,stamp(f.due),'管理'):'';
    }).join('');
    const last=channels().delivery.filter(d=>d.pair===id).slice(0,6).map(d=>
      note((d.follow?'提醒':'问答')+'　'+fmt(d.updated)+'　'+(transportStatus[d.state]||'待核对'))).join('');
    const secret=p.kind==='feishu'?'':field('本次连接的机器人令牌',input('token','type="password" autocomplete="off" maxlength="4000"'));
    const active=p.running;
    const msg=p.kind==='feishu'?'请先在本机飞书 CLI 配置这个应用，开启机器人、私聊消息事件与发送权限。':
      '令牌只交给本次连接器进程，不写入对话或工作区。停止连接后需重新填写。';
    return [channelNames[p.kind]+'私聊',note('机器人 '+p.account+'　本人 '+p.owner)+
      note((p.runtime||'尚未在这里启动连接器')+(p.seen?'。上次联系 Relay 在 '+stamp(p.seen):''))+
      (active?button(`data-phone-stop="${id}"`,'停止连接器'):
        note(msg)+`<form id="phoneStart" autocomplete="off" data-pair="${id}">${secret}
        ${check('confirm','现在连接此账号并处理本人私聊及待发提醒。关闭页面后继续运行，服务重启后停止。')}
        ${submitButton('启动连接器')}</form>`)+
      section('指定提醒',slots)+section('最近投递',last)+
      note('在日程中打开单条提醒，可以指定这个接收人。解除配对会取消后续投递，已经送达的内容无法撤回。')+
      button(`data-phone-revoke="${id}"`,'解除这个配对')];
  }
  function route(f){
    if(f.kind!=='reminder'||f.status!=='active')return '';
    const r=routeFor(f.id),pair=channels().pairs.find(p=>p.id===r?.pair);
    if(!channels().pairs.length)return '';
    return link(`data-phone-route="${f.id}"`,'发送到本人私聊',pair?channelNames[pair.kind]+' · '+pair.owner:'仅本机提醒',pair?'更改':'选择');
  }
  function target(id){
    const f=byId('follows',id);
    if(!f||f.kind!=='reminder'||f.status!=='active')return ['投递提醒',note('这项提醒已结束。')];
    const p=channels().pairs.find(p=>p.id===routeFor(id)?.pair);
    return ['本人私聊提醒',note(f.title+'　'+stamp(f.due))+(p?
      note('目前发送到 '+channelNames[p.kind]+' 的 '+p.owner+'。')+
      button(`data-phone-detach="${p.id}" data-follow-id="${id}"`,'停止私聊投递，保留本机提醒'):
      `<form id="phoneRoute" data-id="${f.id}" data-due="${f.due}">
       ${field('接收人',`<select required class="p-input" name="pair"><option value="">请选择</option>${channels().pairs.map(r=>`<option value="${r.id}">${channelNames[r.kind]} · ${esc(r.owner)}</option>`).join('')}</select>`)}
       ${check('confirm','允许到点发送这条提醒的标题。重复提醒将按原频率发送，直到取消。')}
       ${submitButton('确认提醒与接收人')}</form>`)];
  }
  function sheets(kind,id){
    const pages={tools:library,scopeSource:detail,toolList,scopeSkill:skillPanel,addSkill:install,
      mySuggestions:suggestions,proposal,coldWatch,privateChannels,phonePair:pairForm,phoneEntry:pairPanel,phoneRoute:target};
    return Object.hasOwn(pages,kind)?pages[kind](id):undefined;
  }
  const done=text=>()=>{backSheet();toast(text)};
  const update=text=>()=>toast(text);
  function click(d){
    if(d.open==='coldWatch'&&modal?.kind==='track')openSheet('coldWatch',modal.id);
    else if(d.scopeSource)openSheet('scopeSource',d.scopeSource);
    else if(d.scopeSkill)openSheet('scopeSkill',d.scopeSkill);
    else if(d.proposal)openSheet('proposal',+d.proposal);
    else if(d.phoneAdd)openSheet('phonePair',d.phoneAdd);
    else if(d.phonePair)openSheet('phoneEntry',+d.phonePair);
    else if(d.phoneRoute)openSheet('phoneRoute',+d.phoneRoute);
    else if(d.phoneRevoke)act('channel',{op:'revoke',id:+d.phoneRevoke},done('已解除配对'));
    else if(d.phoneDetach)act('channel',{op:'detach',id:+d.phoneDetach,follow:+d.followId},done('已停止向私聊投递'));
    else if(d.phoneStop)runtime(+d.phoneStop,'stop');
    else if(d.disconnectScope)act('tools',{op:'disconnect',kind:d.disconnectScope,revision:d.revision},done('已断开'));
    else if(d.toolSwitch)act('tools',{kind:'switch',name:d.toolSwitch,enabled:d.enable==='true'},update('工具权限已更新'));
    else if(d.cancelCheck)act('skill',{op:'cancel',id:d.cancelCheck},update('已停止这项核对'));
    else if(d.enableSkill){
      const s=skills().find(r=>r.name===d.enableSkill);
      if(!s||s.revision!==d.revision){toast('技能有更新，请重新核对。');return true}
      act('skill',{op:d.enable==='true'?'enable':'disable',name:s.name,tools:s.tools,revision:d.revision},done(d.enable==='true'?'技能已启用':'技能已暂停'));
    }else if(d.consent){
      if(d.consent==='suggest_preferences'&&!D.personal.learning&&!D.settings.suggest_preferences){
        toast('请先开启近期消息关联。');return true
      }
      act('settings',{[d.consent]:!D.settings[d.consent]},update('使用范围已更新'));
    }else if(d.suggest)act('suggestion',{op:d.suggest,id:+d.id,revision:d.revision},done('已更新建议'));
    else return false;
    return true;
  }
  async function importSkill(file){
    if(!file||file.size>12000||!file.name.toLowerCase().endsWith('.json'))return toast('请选择 12 KB 以内的 JSON 声明。');
    try{
      const manifest=JSON.parse(await file.text()),old=skills().find(s=>s.name===manifest.name);
      if(!manifest||Object.keys(manifest).sort().join(',')!=='label,method,name,tools,verify,version,when'||!Array.isArray(manifest.tools))
        throw Error();
      act('skill',{op:'install',revision:old?.revision,manifest},done('已安装，请核对技能权限后启用'));
    }catch{toast('声明格式无法识别。请检查 JSON 文件和技能字段。')}
  }
  async function runtime(id,op,token=''){
    if(busy)return;
    const p=channels().pairs.find(x=>x.id===id);
    if(!p)return toast('配对已改变，请重新选择。');
    busy=true;
    try{
      await api('channel-runtime',{id,op,account:p.account,owner:p.owner,kind:p.kind,confirm:true,token});
      await refresh(true);
      if(modal?.kind==='phoneEntry')paintSheet();
      toast(op==='start'?'已请求连接，请查看账号状态':'已停止这个连接器');
    }catch(e){toast(e.message||'未收到确认，请核对状态。')}
    finally{busy=false}
  }
  function submit(f){
    const d=f.dataset;
    if(!['scopeConnect','scopeSkill','coldWatch','suggestForm','phonePair','phoneStart','phoneRoute'].includes(f.id))return false;
    const data=Object.fromEntries(new FormData(f));
    if(f.id==='scopeConnect')act('tools',{...data,kind:d.kind,op:'connect',write:!!data.write,confirm:!!data.confirm},done('已确认范围'));
    if(f.id==='scopeSkill')importSkill(data.manifest);
    if(f.id==='coldWatch'){
      const title=data.title.trim(),due=Math.floor(+new Date(data.until)/1000);
      const follow={kind:'watch',title,due,weather:{place:data.place.trim(),threshold:+data.limit,via:d.revision,every:300,confirm:!!data.confirm}};
      if(!title||!follow.weather.place||!Number.isFinite(due)||due<=Date.now()/1000){toast('请核对地点、关注事项和未来的截止时间。');return true}
      const original=modal?.kind==='coldWatch'&&modal.id?.text;
      if(original){
        closeSheet();
        Personal.send({text:original,follow},{plain:true});
      }else act('chat',{mori:true,text:'留意'+title+'，'+data.place.trim()+'今晚低于 '+data.limit+'°C 时提醒我。',follow},done('已开始留意夜间低温'));
    }
    if(f.id==='suggestForm')act('suggestion',{id:+d.id,revision:d.revision,op:data.at?'watch':'always',
      ackConflict:!!data.conflict,...(data.at?{follow:{kind:'reminder',title:data.title.trim(),due:Math.floor(+new Date(data.at)/1000)}}:{})},done(data.at?'本机提醒已登记':'已记住这条偏好'));
    if(f.id==='phonePair')act('channel',{op:'pair',kind:d.kind,account:data.account.trim(),owner:data.owner.trim(),confirm:!!data.confirm},done('已配对，请单独启动连接器'));
    if(f.id==='phoneStart'){
      if(f.elements.token)f.elements.token.value='';
      if(data.confirm)runtime(+d.pair,'start',data.token||'');
    }
    if(f.id==='phoneRoute'){
      const title=byId('follows',+d.id)?.title;
      act('channel',{op:'route',id:+data.pair,follow:+d.id,title,due:+d.due,confirm:!!data.confirm},done('已确认私聊接收人'));
    }
    return true;
  }
  return {sheets,click,submit,approval,evidence,coverage,summary,calendarImpact,privacy,
    proposalRow,weatherLink,route};
})();

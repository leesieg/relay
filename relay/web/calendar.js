const TYPES = {参考:'#667f89',例行:'#1B7F4E',承诺:'#7C3AED',关注:'#C97D1B',主动:'#0D9488',系统:'#8A8882'};
const daysAfter = (d,n) => new Date(d.getFullYear(),d.getMonth(),d.getDate()+n);
const dayStart = d => daysAfter(d,0);
const localInput = d => new Date(d-d.getTimezoneOffset()*60000).toISOString().slice(0,16);
const calType = f => ({sweep:'系统',dream:'系统',digest:'例行',watch:'关注',reminder:f.cadence?'例行':'承诺'})[f.kind];
let calDate = new Date(), hiddenTypes = new Set(['系统']);

function scheduleTools() {
  return `<div class="cs-h">显示在日历上</div><div class="legend">${Object.entries(TYPES).map(([name,color])=>
    `<button data-type="${name}" aria-pressed="${!hiddenTypes.has(name)}" style="--c:${color}"><span class="sq"></span>${name}</button>`).join('')}</div>
    <div class="cs-h">安静时段</div><div class="qrow">22:00 – 08:00 <button class="switch space" data-quiet role="switch" aria-label="安静时段" aria-checked="${D.settings.quiet}"></button></div>
    <div class="cs-h">例行与关注</div>${D.follows.filter(f=>(f.cadence||f.kind==='watch') && !['sweep','dream'].includes(f.kind) && !['cancelled','ended'].includes(f.status)).map(f=>`<button class="rt flat-item" data-follow="${f.id}">${ico('clock')}<div><b>${esc(f.title)}</b><div class="d">${f.status==='paused'?'已暂停':'下次 '+stamp(f.due)}</div></div>${['sweep','dream'].includes(f.kind)?'<span class="lock">系统</span>':''}</button>`).join('')}`;
}

function schedule() {
  const now=new Date(), narrow=innerWidth<=860, n=narrow?3:7, start=daysAfter(calDate,narrow?-1:-((calDate.getDay()+6)%7));
  const dates=Array.from({length:n},(_,i)=>daysAfter(start,i)), startS=+start/1000, endS=+daysAfter(start,n)/1000;
  const wd=d=>['日','一','二','三','四','五','六'][d.getDay()], hm=d=>d.toTimeString().slice(0,5);
  const cols=`grid-template-columns:48px repeat(${n},minmax(0,1fr))`;
  const items=[], push=(s,e,title,type,ref,state='')=>{if(!hiddenTypes.has(type)&&s<endS&&e>startS)items.push({s,e,title,type,ref,state})};
  for(const [i,meeting] of (D.personal?.agenda||[]).entries())push(meeting.start,meeting.end,meeting.title,'参考',`data-agenda="${meeting.version||'i'+i}"`);
  for(const e of D.inbox){
    if(e.kind==='timer.fire'){const f=byId('follows',e.follow);if(f) push(e.created,e.created+900,f.title,calType(f),`data-follow="${f.id}"`,"past")}
    if(e.kind==='watch.hit')push(e.created,e.created+900,'关注命中：'+e.body,'主动',`data-event="${e.id}"`);
  }
  for(const f of D.follows.filter(f=>f.kind!=='watch' && ['active','paused'].includes(f.status))){
    const at=new Date(f.due*1000);
    for(const day of dates){
      if(dayStart(at)>day)continue;
      let times=[];
      const anchor=new Date((D.personal?.appointments.find(x=>x.follow===f.id)?.anchor||f.due)*1000);
      if(+dayStart(at)===+day)times=[f.due];
      else if(f.cadence==='daily'||f.cadence==='weekdays'&&![0,6].includes(day.getDay())||f.cadence==='weekly'&&day.getDay()===anchor.getDay())
        times=[new Date(day).setHours(anchor.getHours(),anchor.getMinutes(),anchor.getSeconds(),0)/1000];
      if(f.cadence==='2h'){const lo=+day/1000, hi=+daysAfter(day,1)/1000;times=[];for(let s=f.due+Math.max(0,Math.ceil((lo-f.due)/7200))*7200;s<hi;s+=7200)times.push(s)}
      for(const s of times)push(s,s+900,f.title,calType(f),`data-follow="${f.id}"`,f.status==='paused'?'paused':'');
    }
  }
  const watches=D.follows.filter(f=>f.kind==='watch' && !hiddenTypes.has('关注') && f.created<endS && f.due>startS && f.status!=='cancelled');
  const first=dates[0],last=dates[n-1], range=`${first.getFullYear()} 年 ${first.getMonth()+1} 月 ${first.getDate()} 日 – ${last.getFullYear()!==first.getFullYear()?last.getFullYear()+' 年 ':''}${last.getMonth()!==first.getMonth()?last.getMonth()+1+' 月 ':''}${last.getDate()} 日`;
  const mon=new Date(calDate.getFullYear(),calDate.getMonth(),1), count=new Date(calDate.getFullYear(),calDate.getMonth()+1,0).getDate();
  const mini='一二三四五六日'.split('').map(x=>`<span class="wd">${x}</span>`).join('')+'<span></span>'.repeat((mon.getDay()+6)%7)+Array.from({length:count},(_,i)=>{
    const d=daysAfter(mon,i);return `<button data-day="${+d}" class="${+d===+dayStart(now)?'current':d>=first&&d<=last?'sel':''}">${i+1}</button>`}).join('');
  const col=day=>{
    const lo=+day/1000, hi=+daysAfter(day,1)/1000, today=+day===+dayStart(now);
    const minute=s=>{const d=new Date(s*1000);return d.getHours()*60+d.getMinutes()};
    const rows=layout(items.filter(e=>e.s<hi && e.e>lo).map(e=>({...e,orig:e.s,s:e.s<=lo?0:minute(e.s),e:e.e>=hi?1440:minute(e.e)})));
    return `<div class="cal-col ${today?'today':''}" style="height:1056px">
      ${D.settings.quiet?'<div class="quiet" style="top:0;height:352px"></div><div class="quiet" style="top:968px;height:88px"></div>':''}
      ${rows.map(e=>`<button class="ev one ${e.state} ${e.orig<+now/1000?'past':''}" ${e.ref}
        style="--c:${TYPES[e.type]};top:${e.s*44/60}px;height:${Math.max(20,(e.e-e.s)*44/60-2)}px;left:calc(${e.lane/e.lanes*100}% + 2px);width:calc(${100/e.lanes}% - 4px)" title="${esc(e.title)}"><b>${esc(e.title)}</b><span>${hm(new Date(e.orig*1000))}</span></button>`).join('')}
      ${today?`<div class="now-line" style="top:${minute(+now/1000)*44/60}px"><i></i></div>`:''}</div>`;
  };
  return `<div class="cal-page"><header class="cal-heading"><strong>每周安排</strong><button class="btn pri" data-open="newfollow">${ico('plus')}添加提醒</button></header>${D.personal?Personal.calendarNote():''}
    <div class="cal-bar"><span class="range">${range}</span><div class="cal-nav"><button class="ib" data-cal="-1" aria-label="上一段日程">${ico('back')}</button><button class="btn sm" data-cal="today">今天</button><button class="ib" data-cal="1" aria-label="下一段日程">${ico('chev')}</button></div>
    <button class="btn sm mobile-tools" data-open="caltools">例行与关注</button></div>
    <div class="cal-wrap"><aside class="cal-side"><div class="mini-h">${calDate.getFullYear()} 年 ${calDate.getMonth()+1} 月</div><div class="mini-g">${mini}</div>${scheduleTools()}</aside>
    <section class="cal-main" aria-label="${n} 日视图"><div class="cal-head" style="${cols}"><div></div>${dates.map(d=>`<div class="cal-dh ${+d===+dayStart(now)?'today':''}"><span>周${wd(d)}</span><b>${d.getDate()}</b></div>`).join('')}</div>
    <div class="cal-allday" style="${cols}"><div class="lbl">关注</div><div class="cal-bars" style="height:${Math.max(32,watches.length*26+6)}px">${watches.map((f,i)=>{
      const a=dates.findIndex(d=>+daysAfter(d,1)>f.created*1000), b=dates.filter(d=>+d<f.due*1000).length;
      return `<button class="bar watch-pill" data-follow="${f.id}" style="--c:${TYPES.关注};top:${i*26+4}px;left:${a/n*100}%;width:${(b-a)/n*100}%">${esc(f.title)}</button>`}).join('')}</div></div>
    <div class="cal-body" id="calBody"><div class="cal-grid" style="${cols}"><div class="cal-gutter">${Array.from({length:23},(_,i)=>`<span style="top:${(i+1)*44}px">${String(i+1).padStart(2,'0')}:00</span>`).join('')}</div>${dates.map(col).join('')}</div></div></section></div></div>`;
}

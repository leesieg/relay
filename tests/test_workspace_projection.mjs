// Offline contract tests for pure projections. No browser, DOM or personal workspace.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const src=name=>readFileSync(new URL('../relay/web/'+name+'.js',import.meta.url),'utf8');
const web=['visual','calendar','conversation','personal','controls','workspace'].map(src).join('\n');
const now=Math.floor(Date.now()/1000);
const event={title:'周末列车 <img>',ref:'picked',version:'v1',start:now+7200,end:now+8000};
const f={id:2,kind:'reminder',title:'出发',due:now+6000,status:'active',cadence:''};
const change={ref:event.ref,follow:2,baseline:event.start+2400,start:event.start,target:event.start-3600,
  title:event.title,minutes:60,due:f.due,notice:4,pending:true,revision:'rev',signature:'proof'};
const D={inbox:[{id:1,body:'整理预算',ticket:1},{id:3,body:'更新',source:'mori.calendar',follow:2}],
 tickets:[{id:1,title:'预算',agent:'freefall',stage:'done',result:'unpublished',prompt:'unpublished'}],
 outbox:[{id:2,event:1,ticket:1,published:now,body:'实际交付',purpose:'result'},
         {id:4,event:3,published:now,body:'日程有变化',purpose:'alert'}],
 conversation:[{event:1,time:now,replies:[{event:1,delivery:2,status:'answer',ticket:1,history:[]}]},
               {event:3,notice:4,time:now}],attachments:[],memory:[],follows:[f],settings:{name:'Mori',disabled:[]},
 agents:{freefall:{name:'窗口助手'}},personal:{agenda:[event],calendarLinks:[change],suggestions:[],turns:[{event:1,work:1,deliverable:true}],
 appointments:[],subscriptions:[],pending:[],connections:[],reminderRules:[]},
 operations:{model:{model:'deepseek-flash',version:'cloud'},tasks:{},readbacks:{2:[{name:'旅行.rtf',content:'<script>42',tool:'edit_document',frames:3,turns:2,saved:true}]}}};
const ctx={D,stamp:t=>String(t),innerWidth:390,avatar:()=>'',need:()=>false,byId:(table,id)=>D[table].find(x=>x.id===id),
 page:(t,s,body)=>body,field:(label,html)=>html,working:()=>[],attachment:null,draft:'保留输入',replyTo:null,quoteTo:null,modelLocal:false};
const {a,b,c,feed}=runInNewContext(web+'\n;({a:Desk,b:Personal,c:Controls,feed:conversationHTML})',ctx);
assert.match(feed(),/data-delivery="2"/);
assert.match(feed(),/data-calendar-op="adjust"/);
assert(!feed().includes('<img>'));
assert(!b.tasks().includes('unpublished'));
assert(b.tasks().includes('旅行.rtf'));
assert.equal(b.matches('旅行.rtf')[0].anchor,'turn-1');
assert.equal(b.matches('周末列车')[0].agenda,event.version);
assert(b.top().includes('进展'));
assert(a.scope().includes('DeepSeek'));
assert(a.sheets('delivery',2)[1].includes('&lt;script&gt;42'));
assert(a.sheets('precheck',2)[1].includes('@dsh'));
assert(a.sheets('agenda','v1')[1].includes('查看')||a.sheets('agenda','v1')[1].includes('依据'));
assert(a.agendaPanel().includes('本机提醒'));
assert(a.agendaPanel().includes('飞书日历'));
assert(a.sheets('evidence',2)[1].includes('data-proof="proof"'));
assert(!b.project().some(x=>x.alertAt&&x.group==='需要你'));
delete change.pending;
Object.assign(change,{choice:'keep',oldStart:change.baseline,oldDue:f.due,undo:true});
assert(feed().includes('data-calendar-op="undo"'));
assert(!feed().includes('data-calendar-op="adjust"'));
D.personal.calendarLinks=[];
assert(a.sheets('agenda','v1')[1].includes('calendarBind'));
assert(!feed().includes('data-calendar-op'));
assert(!a.sheets('delivery',15)[1].includes('复核'));
// Exercise data-to-HTML functions only, including actions that must disappear after revocation.
const bait='<img src=x onerror=alert(1)>';
Object.assign(D.operations,{
  reviewable:[],desktop:true,
  catalog:[{name:'save_file',label:'保存文件',destination:'本机',effect:'write',enabled:true,evidence:'回读'}],
  connections:{folder:{path:blindPath(),write:true,revision:'f1'},
     mcp:{server:'local',version:'1',tool:'night_forecast',revision:'r1'}},
  skills:[{name:'check',revision:'m1',label:'核对',added:['save_file'],when:'核对费用',tools:['save_file'],enabled:false}],
  decisions:{1:{mine:true,name:'save_file',destination:blindPath(),body:bait,scope:'仅本次',label:'保存文件',cost:'无'}},
  steps:[{id:'s',ticket:1,name:'save_file',state:'verified',evidence:'ef224ed68e66',target:'目录',updated:now,approval:1}],
  children:[{id:'h',step:'s',state:'running',role:'复核'}]});
function blindPath(){return '/tmp/'+bait}
assert(!a.sheets('precheck',2)[1].includes('@dsh'));
assert(!a.sheets('delivery',2)[1].includes('data-review-delivery'));
const approval=c.approval(D.tickets[0],45,'');
assert(approval.includes('data-review="45"')&&approval.includes('确认写入')&&!approval.includes(bait));
D.operations.decisions[1].mine=false;
const other=c.approval(D.tickets[0],45,'');
assert(!other.includes('approve')&&!other.includes('/tmp/')&&other.includes('发起请求'));
assert(c.evidence(1).includes('ef224ed68e')&&c.evidence(1).includes('data-cancel-check="h"'));
D.operations.steps[0].state='unknown';
assert(c.evidence(1).includes('请勿重复执行')&&!c.evidence(1).includes('ef224ed68e'));
assert(!c.sheets('tools')[1].includes(bait));
assert(c.sheets('scopeSkill','check')[1].includes('data-revision="m1"'));
assert(c.sheets('coldWatch')[1].includes('data-revision="r1"'));
D.operations.connections.mcp.server='Open-Meteo · Berlin · 52.52,13.41';
const offer=c.sheets('coldWatch',{watch:{title:'关注'+bait,due:now+6600}})[1];
assert(offer.includes('api.open-meteo.com')&&offer.includes('value="Berlin"')&&offer.includes('readonly'));
assert(!offer.includes(bait)&&offer.includes('关注'));
delete D.operations.connections.mcp;
assert(!c.sheets('coldWatch')[1].includes('id="coldWatch"'));
const w={id:8,status:'active',title:'花园',kind:'watch',due:now+3000};
D.personal.monitor={weather:[{follow:8,place:bait,threshold:5}],coverage:[
  {follow:8,gap:now-500,problem:bait,next_check:now+15}],missed:[{follow:8,start:now-700,end:now-650,reason:bait}]};
assert(!c.coverage(w).includes(bait)&&c.coverage(w).includes('覆盖不完整')&&c.coverage(w).includes('漏查'));
D.personal.monitor.clocks=[{follow:8,problem:bait,recheck:now+600}];
assert(c.coverage(w).includes('下一次待核对')&&!c.coverage(w).includes(bait));
assert(!c.calendarImpact({deadline:now,related:[{title:bait,at:now}]}).includes(bait));
D.personal.candidates=[{id:7,body:bait,prior:bait,created:now,expires:now+10,status:'pending',revision:'u2',kind:'preference'}];
assert(c.proposalRow().includes('等你决定'));
assert(c.sheets('proposal',7)[1].includes('name="conflict"')&&!c.sheets('proposal',7)[1].includes(bait));
D.personal.candidates[0].status='accepted';
assert(!c.proposalRow()&&c.sheets('proposal',7)[1].includes('data-suggest="undo"'));
D.channels={pairs:[{kind:'telegram',id:11,account:'201',owner:'301',running:false}],routes:[],
   delivery:[{pair:11,state:'unknown',updated:now}]};
assert(b.mine().includes('本人私聊'));
assert(c.sheets('phoneEntry',11)[1].includes('未确认，不重发'));
assert(c.sheets('phoneEntry',11)[1].includes('type="password"'));
assert(!c.sheets('phonePair','telegram')[1].includes('name="token"'));
D.channels.pairs[0].running=true;
assert(!c.sheets('phoneEntry',11)[1].includes('name="token"'));
assert(c.sheets('phoneEntry',11)[1].includes('data-phone-stop'));
assert(c.sheets('phoneRoute',2)[1].includes('name="pair"'));
D.channels.routes=[{follow:2,pair:11}];
assert(c.sheets('phoneRoute',2)[1].includes('data-phone-detach="11"'));
assert(!c.route(w));
console.log('Offline projections OK · results, calendar, scoped decisions, tools, follow-ups, pairing');

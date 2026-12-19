// Pure mapping of server records to goal groups. No browser, DOM or account access.
import {runInNewContext} from 'node:vm';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const D={inbox:[],outbox:[],conversation:[],tickets:[],follows:[],attachments:[],
  personal:{turns:[],appointments:[],pending:[],suggestions:[]},agents:{local:{name:'本机'}}};
const env={D,byId:(table,id)=>D[table].find(x=>x.id===id),stamp:t=>String(t),
  need:t=>['blocked','approval','failed'].includes(t.stage),STAGE:{approval:'确认'}};
const api=runInNewContext(readFileSync(new URL('../relay/web/personal.js',import.meta.url),'utf8')+'\nPersonal',env);
function project(){
  // Production assigns a new server snapshot on every update.
  env.D=structuredClone(D);
  return api.project();
}
function turn(work,body,deliverable,answer){
  const id=D.inbox.length+1;
  D.inbox.push({id,body,ticket:id});
  D.personal.turns.push({work,event:id,deliverable});
  D.tickets.push({id,agent:'local',stage:'done',prompt:'private',result:'private'});
  D.outbox.push({id,event:id,published:id,body:answer,purpose:'result'});
  D.conversation.push({event:id,time:id,replies:[{delivery:id,ticket:id,status:'answer'}]});
}
turn(1,'早上好',false,'好');
turn(2,'检查方案',true,'需要资料');
turn(3,'渠道周报',true,'结果甲');
turn(3,'短一点',false,'结果乙');
D.personal.pending.push({event:2,choices:[{},{}]});
D.follows.push({id:1,status:'active',kind:'reminder',title:'看结论',due:800});
D.personal.appointments.push({follow:1,event:2});
let view=project();
assert.equal(view.length,3);
assert.equal(view[0].group,'需要你');
assert.equal(view[0].dates[0].due,800);
assert.equal(view.find(x=>x.id===1).group,'');
assert.equal(view.find(x=>x.id===3).summary,'结果乙');
assert(!JSON.stringify(view).includes('private'));
D.personal.pending=[];
D.tickets[1].stage='working';
D.follows[0].due=600;
view=project();
assert.equal(view[0].group,'进行中');
assert.equal(view[0].dates[0].due,600);
D.outbox[3].published=null;
assert.equal(project().find(x=>x.id===3).summary,'结果甲');


D.personal.turns[1].source='im+docs';
D.personal.turns[1].label='[1] 群消息\n[2] 工作文档';
D.attachments.push({event:2,name:'combined.txt'});
assert.deepEqual([...project().find(x=>x.id===2).files],['[1] 群消息','[2] 工作文档']);
D.personal.appointments[0].event=2;
D.inbox.push({id:5,body:'到时间了',kind:'timer.fire',follow:1});
D.outbox.push({id:5,body:'结论已准备好',published:900,purpose:'alert'});
D.conversation.push({event:5,notice:5,time:900});
assert.equal(project().find(x=>x.id===2).rows.at(-1).notice,5);

// Only the newest live watch should compete for attention. Historical receipts remain readable.
D.follows.push({id:2,status:'active',kind:'watch',title:'关注班次',due:910});
D.personal.appointments.push({follow:2,event:1});
D.personal.watchFacts=[{follow:2,event:7}];
for(const n of [6,7]){
  D.inbox.push({id:n,body:'班次',kind:'watch.hit',follow:2});
  D.outbox.push({id:n,body:n===6?'已确认':'已取消',purpose:'alert',published:n});
  D.conversation.push({event:n,notice:n,time:n});
}
const currentWatch=()=>project().find(x=>x.id===1);
assert.equal(currentWatch().alert,'已取消');
D.outbox.at(-1).displayed=8;
assert(!currentWatch().alert);
D.outbox.at(-1).displayed=null;
D.follows.at(-1).status='cancelled';
assert(!currentWatch().alert);
assert.equal(currentWatch().rows.length,3);

assert.equal(api.index().feed.filter(r=>!r.late).length,7);
assert.equal(api.matches('private').length,0);
assert.equal(api.matches('结果乙').length,0);
assert.equal(api.matches('结果甲')[0].anchor,'turn-3');
assert.equal(api.matches('周报 短一点').length,0,'no matching across messages');
assert.equal(api.matches('已取消')[0].anchor,'notice-7');
assert.equal(api.matches('工作文档')[0].anchor,'turn-2');
assert.equal(api.matches('看结论').find(r=>r.kind==='日程').follow,1);
const published=D.outbox[2];
published.published=1200;
published.event=12;
project();
const late=api.index().feed.at(-1);
assert.equal(late.event,3);
assert(late.late);
assert.equal(late.anchor,api.matches('结果甲')[0].anchor);
assert.equal(api.index().feed.flatMap(r=>r.replies||[]).filter(r=>r.delivery===3).length,1);
assert.equal(api.index().feed.find(r=>r.anchor==='turn-3').replies.length,0);
assert.equal(api.project().find(x=>x.id===3).anchor,late.anchor);
console.log('Timeline, published search hits, delayed replies, task and reminder anchors OK');

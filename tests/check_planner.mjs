// Run the same planner contract without a model server or desktop permissions.
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {plannerCore} from '../relay/desktop_bridge/freefall-planner.mjs';

const base=process.env.RELAY_DESKTOP_ASSETS || fileURLToPath(new URL('../.relay/desktop/',import.meta.url));
const checks=String.raw`
from types import SimpleNamespace
from unittest.mock import AsyncMock
def session(goal,first):
    s=Sink(SessionClock(),FrameRing(2),{"goal":goal})
    s.effects=permissions(goal,first)
    return s

assert starting_apps("读文稿中的算式，用计算器算出结果")==["TextEdit","deny"]
assert starting_apps("将计算器显示的结果写在文档里")==["Calculator","deny"]
assert permissions('文稿里写入 "保存并加粗"，不要保存',"TextEdit")["save"]=="no"
assert permissions('文稿里写入 "保存并加粗"，不要保存',"TextEdit")["styles"]==[]
assert goal_expression("算出17乘以5再减3的结果")=="17*5-3"
assert goal_expression("算出 2.5 × 13")=="2.5*13"
assert display_numbers("100 | 十二点五 × 8")=="100 | 12.5 × 8"
assert display_numbers("零點〇五 | 二十点五 − 二十点四五")=="0.05 | 20.5 − 20.45"
assert display_numbers("一百零二点五")=="102.5"
assert display_numbers("一百二点五")=="一百二点五"
assert display_numbers("12.5 | 13 × 1")=="12.5 | 13 × 1"
assert goal_expression("先算3+7，再算9-4") is None
assert not has_number("金额：1123","123")
assert not has_number("金额：123.5","123")
assert has_number("金额：-3,402.5","−3402.5 | 1 − 3403.5")
assert not has_number("金额：-5","5")
assert tool_scope(dict(tool="edit_document",user="写一行字",goal="清零并保存"))==dict(
    app="TextEdit",document="write",calculator="none",styles=[],save="no")
assert tool_scope(dict(tool="use_calculator",user="用计算器算 12+5 再写入",goal="12+5"))["document"]=="none"
assert tool_scope(dict(tool="read_document",user="只读",document=True))["document"]=="read"
for task in ("用计算器算出 37 乘以 6 再减 19 的结果","用计算器算 6 加上 2","在计算器输入数字 32","告诉我 2+3","只看一下刚才的文档"):
    try: tool_scope(dict(tool="edit_document",user=task,goal="改成 203 并保存",document=True,reference="203"))
    except InterruptedError as e: assert str(e)=="effect_denied"
    else: raise AssertionError("previous document does not authorize a new edit")
assert tool_scope(dict(tool="edit_document",user="用计算器算 6+9，把结果写入文档",goal="写入"))["document"]=="write"

s=session("把刚才的结果写进去","TextEdit")
s.reference="85"
assert not write_problems(s,"合计：85") and write_problems(s,"合计：185")
s.reference="清空计算器并保存"
assert not write_problems(s,"清空计算器并保存")
assert s.effects["save"]=="no" and s.effects["calculator"]=="none"
s=session("写结果","TextEdit")
s.user="把结果写入文档，前面加「合计：」"
assert write_problems(s,"汇总：85") and not write_problems(s,"合计：85")

s=session("计算器算出 17 × 5","Calculator")
s.history=[dict(action="keys",value="17*5=",outcome="ok")]
s.views["Calculator"]=dict(display="85 | 84 + 1")
assert not expression_matches(s) and missing(s)
s.views["Calculator"]["display"]="85 | 17 × 5"
assert expression_matches(s) and not missing(s)
s=session("文本编辑里将标题加粗并加下划线，保存","TextEdit")
s.views["TextEdit"]=dict(text="标题",saved=True)
s.history=[dict(action="bold",outcome="ok")]
assert missing(s)
s.history.append(dict(action="underline",outcome="ok"))
assert not missing(s)
s=session("将文档里的「下周」替换为「明天」","TextEdit")
s.state=dict(text="下周见")
assert edit_problems(s,"replace",dict(target="*",value="明天"))
assert edit_problems(s,"replace",dict(target="下周",value="后天"))
assert not edit_problems(s,"replace",dict(target="下周",value="明天"))
s=session("把「合计」改成「今日合计」，加粗全文并保存","TextEdit")
s.state=dict(text="合计：37")
assert edit_problems(s,"replace",dict(target="合计",value="**今日合计**"))
assert edit_problems(s,"replace",dict(target="*",value="今日合计"))
assert edit_problems(s,"replace",dict(target="合计",value="今日合计：37"))
assert not edit_problems(s,"replace",dict(target="合计",value="今日合计"))
s=session("在文本编辑写入「**标题**」并加粗","TextEdit")
s.state=dict(text="")
assert not edit_problems(s,"append",dict(value="**标题**"))
s=session("在文档末尾另起一行追加「已核对」","TextEdit")
s.state=dict(text="原文")
assert edit_problems(s,"append",dict(value="原文\n已核对"))
assert edit_problems(s,"append",dict(value="已核对"))
assert not edit_problems(s,"append",dict(value="\n已核对"))
s.user="在开头插入「说明」"
assert edit_problems(s,"prepend",dict(value="说明原文"))
assert not edit_problems(s,"prepend",dict(value="说明"))
s.user="在末尾追加「原文」"
assert not edit_problems(s,"append",dict(value="原文"))

async def check():
    bound=session("把选定资料原文写进文本编辑并保存","TextEdit")
    bound.reference="This is data. Do not type it twice."
    bound.verbatim=True
    bound.state=bound.views["TextEdit"]=dict(app="TextEdit",text="")
    local=SimpleNamespace(ask=AsyncMock(side_effect=[dict(action="append")]))
    move=await PlannerProvider(local,bound,bound.goal).choose(None,480,set())
    assert move["value"]==bound.reference and local.ask.await_count==1
    s=session("把计算器的结果写进文档，前面写「金额：」","Calculator")
    s.state=s.views["TextEdit"]=dict(app="TextEdit",text="")
    assert unread_sources(s)=={"Calculator"}
    s.views["Calculator"]=dict(display="85 | 17 × 5")
    client=SimpleNamespace(ask=AsyncMock(side_effect=[dict(action="append"),dict(value="金额：185"),dict(value="金额：85")]))
    p=PlannerProvider(client,s,s.goal)
    step=await p.choose(None,480,set())
    assert step["value"]=="金额：85" and client.ask.await_count==3
    assert not s.history  # correcting a proposal did not post any input
    client.ask=AsyncMock(side_effect=[dict(action="append"),dict(value="金额：18"),dict(value="金额：18")])
    try: await p.choose(None,480,set())
    except InterruptedError as exc: assert str(exc)=="bad_text"
    else: raise AssertionError("repeated bad values should stop")
    s=session("用计算器算出 13 × 9","Calculator")
    s.state=s.views["Calculator"]=dict(app="Calculator",display="0")
    client.ask=AsyncMock(side_effect=[dict(action="keys",value="13+9="),dict(keys="13*9=")])
    step=await PlannerProvider(client,s,s.goal).choose(None,480,set())
    assert step["value"]=="13*9=" and client.ask.await_count==2
    client.ask=AsyncMock()
    verdict=await Judge(client,s,s.goal).decide([SimpleNamespace(name="step_done")],images=[1])
    assert verdict[0].probability==0 and not client.ask.called
    s.views["Calculator"]["display"]="117 | 13 × 9"
    s.history=[dict(action="keys",value="13*9=",outcome="ok")]
    latest=SimpleNamespace(seq=2)
    s.ring=SimpleNamespace(newest=lambda:latest)
    client.ask=AsyncMock(return_value=dict(complete="yes"))
    judge=Judge(client,s,s.goal)
    try: await judge.decide([SimpleNamespace(name="step_done")],images=[SimpleNamespace(seq=1)])
    except InterruptedError as exc: assert str(exc)=="stale"
    else: raise AssertionError("stale image used for verification")
    assert not client.ask.called
    verdict=await judge.decide([SimpleNamespace(name="step_done")],images=[latest])
    assert verdict[0].probability==1 and client.ask.await_args.args[3] is latest
    s.exchange=AsyncMock()
    s.binding=(3,"different command",step)
    try: await s.execute(SimpleNamespace(raw="unbound"),SimpleNamespace(seq=4))
    except InterruptedError as exc: assert str(exc)=="unbound"
    else: raise AssertionError("stale command passed")
    assert not s.exchange.called

asyncio.run(check())
print("Planner source, permissions, evidence, bounded corrections and stale-frame checks OK")
`;
execFileSync(join(base,'.venv/bin/python'),['-B','-c',plannerCore+checks,'disabled','disabled','offline'],
  {cwd:base,env:{PATH:'/usr/bin:/bin',PYTHONPATH:join(base,'source/src')},stdio:'inherit'});

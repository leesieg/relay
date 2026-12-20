"""Local data-only skills. No plugin code, credentials, inherited messages or nested calls."""
import concurrent.futures
import json
import re
import secrets
import time
from decimal import Decimal

from . import expenses, journal, mori

BUILTINS=[
    dict(name="budget_check",version="1.0.0",label="预算复核",when="需要独立复算支出与分摊",
         method="budget",tools=["calculate","compare_budget"],verify="逐行加总与独立分摊交叉核对"),
    dict(name="trip_prep",version="1.0.0",label="行程准备",when="需要核对出发时间和接送约束",
         method="trip",tools=["read_calendar","recall_memory"],verify="检查原文时间、冲突与缺项"),
]


def parse(item):
    if (not isinstance(item,dict) or set(item)!=set(BUILTINS[0]) or
            not all(isinstance(item[k],str) and 0<len(item[k])<=120 for k in item if k!="tools")
            or not re.fullmatch(r"[a-z][a-z0-9_]{1,36}",item["name"])
            or not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}",item["version"])
            or not isinstance(item["tools"],list) or not all(isinstance(k,str) for k in item["tools"])):
        raise ValueError("技能声明无效。")
    base=next((b for b in BUILTINS if b["method"]==item["method"]),None)
    if not base or not set(item["tools"])<=set(base["tools"]) or len(item["tools"])!=len(set(item["tools"])):
        raise ValueError("只接受内置只读核对方法支持的能力。")
    if item["method"]=="budget" and "calculate" not in item["tools"]:
        raise ValueError("预算复核必须声明计算权限。")
    if not re.fullmatch(r"[\u3400-\u9fffA-Za-z0-9 ·_-]{1,28}",item["label"]):
        raise ValueError("技能名称不合规。")
    return dict(item)


def inventory(e):
    result=[dict(x,enabled=False,revision="builtin-"+x["version"],installed=True,added=x["tools"]) for x in BUILTINS]
    known={x["name"]:x for x in result}
    for r in e.rows("SELECT * FROM skills ORDER BY name"):
        info=json.loads(r["manifest"])
        known[r["name"]]=dict(info["data"],enabled=bool(r["enabled"]),revision=r["revision"],
                              installed=True,added=info["added"])
    return list(known.values())


def enabled(e):
    return {x["name"]:x for x in inventory(e) if x["enabled"]}


def configure(e,d):
    prev={x["name"]:x for x in inventory(e)}
    if d.get("op")=="install":
        item=parse(d.get("manifest"))
        name=item["name"]
        if name in {x["name"] for x in BUILTINS}:
            raise ValueError("不能覆盖内置技能。")
        old=prev.get(name)
        if old and (d.get("revision")!=old["revision"] or old["version"]==item["version"]):
            raise ValueError("更新需要新的版本号并核对原版本。")
        added=sorted(set(item["tools"])-set(old["tools"] if old else ()))
        active=False
    else:
        old=prev.get(d.get("name"))
        if not old or d.get("revision")!=old["revision"] or d.get("op") not in ("enable","disable"):
            raise ValueError("技能状态已变化。")
        name=old["name"]
        active=d["op"]=="enable"
        if active and d.get("tools")!=old["tools"]:
            raise ValueError("请逐项核对技能的工具范围。")
        item={k:old[k] for k in BUILTINS[0]}
        added=[] if active else old["tools"]
    if old:
        from .toolbox import invalidate
        invalidate(e,"skill:"+name,old["revision"])
    e.q("INSERT OR REPLACE INTO skills VALUES(?,?,?,?,?)",name,secrets.token_hex(16),
        json.dumps(dict(data=item,added=added),ensure_ascii=False),int(active),e.now)


def validate(e,name,rev):
    from .registry import versions
    s=enabled(e).get(name)
    if not s or s["revision"]!=rev or any(versions(e)[n]<0 for n in s["tools"]):
        raise ValueError("技能已变化或依赖工具被停用。")
    return s


def cancel(e,ident):
    if not e.q("UPDATE child_checks SET state='cancelled',updated=? WHERE id=? AND state IN ('queued','running')",
               e.now,ident).rowcount:
        raise ValueError("子任务已经结束。")


def check_budget(body,role):
    n=int(expenses.headcount(body))
    # Both routes must work from the same set of confirmed items. Never add the
    # old and new amounts together or trust a partial parse as an independent vote.
    if re.search(r"(?:原预算|原清单|旧版|原价|原计划|原方案|更新|变更|新预算|群消息|文档)[：:]|\[1\] 飞书群消息",body):
        _,amounts,_,_=expenses.changes(body)
        values=[expenses.money(v) for v in amounts.values()]
        if role==0:
            report=expenses.compare(body,str(n))
            total=sum(amounts.values())
            return dict(total=expenses.money(total),share=expenses.money(total/n),people=n,detail=report)
    else:
        values=re.findall(r"(?<![\d.\-])(\d{1,7}(?:\.\d\d?)?)\s*元",body)
        if (not values or len(values)!=len(re.findall(r"\d\s*元",body))
                or re.search(r"折扣|优惠|减免|退款|负数|总计|合计|小计|人均|[减负−-]\s*\d|\d,\d{3}",body)):
            raise ValueError("请单列正数支出，不含小计或折扣")
    if not values or len(values)>24:
        raise ValueError("可核对的明细为 1 至 24 项")
    if role==0:
        total=Decimal(mori.calculate("+".join(values)+"+0"))
    else:
        cents=sum(int(Decimal(value)*100) for value in values)
        total=Decimal(cents)/100
    return dict(total=expenses.money(total),share=expenses.money(total/n),people=n,
                detail="合计 "+expenses.money(total)+" 元，"+str(n)+" 人均摊约 "+
                       expenses.money(total/n)+" 元/人，依据 "+" + ".join(values))


def check_trip(body,role):
    times=list(dict.fromkeys(re.findall(r"(?<!\d)(?:[01]?\d|2[0-3])[:：][0-5]\d(?!\d)",body)))
    if not times:
        raise ValueError("原文没有确切时刻")
    if role==0:
        return dict(detail="原文时刻按出现顺序为 "+"、".join(times))
    stamps=sorted(60*int(t.replace("：",":").split(":")[0])+int(t[-2:]) for t in times)
    return dict(detail="同日最近两个时刻间隔 "+str(min(b-a for a,b in zip(stamps,stamps[1:])))+
                " 分钟，仍需确认路程。" if len(stamps)>1 else "只有一个时刻，缺少出行耗时及接送安排。")


def combine(outputs):
    reports=[x for x in outputs if x]
    if not reports:
        raise ValueError("子任务都未取得依据，无法给出结论。")
    conflicts=len({(r["total"],r.get("people"),r.get("share")) for r in reports if "total" in r})>1
    heading=("仅一项返回，尚未交叉核实" if len(reports)<2 else
             "两种口径不一致，请核对差异" if conflicts else
             "两次复算一致" if "total" in reports[0] else "行程检查")
    return heading+"\n"+"\n".join("["+str(i+1)+"] "+(r["detail"] if r else "缺少结果") for i,r in enumerate(outputs))


def execute(e,job,run,name,check):
    from .toolbox import bind
    with e.tx():
        rev=run.configs.get("skill:"+name)
        skill=validate(e,name,rev)
        bind(e,run.event,"skill:"+name,rev)
        task=run.policy.task
        if skill["method"]=="budget":
            expenses.headcount(task)
            if run.material:
                if "compare_budget" not in skill["tools"]:
                    raise ValueError("这项技能没有所选资料的预算核对权限。")
                task+="\n"+run.material["body"]
        if len(task.encode())>16000 or run.deadline<=time.monotonic():
            raise ValueError("父任务时间或材料额度不足。")
        roles=["逐行核算","按分复算"] if skill["method"]=="budget" else ["时刻核对","间隔检查"]
        checker=check_budget if skill["method"]=="budget" else check_trip
        ids=[]
        for role in roles:
            ident=secrets.token_hex(12)
            ids.append(ident)
            e.q("""INSERT INTO child_checks(id,ticket,step,skill,role,state,basis,started,deadline)
                   VALUES(?,?,?,?,?,'queued',?,?,?)""",ident,job["id"],run.operation,name,role,journal.digest(task),
                e.now,e.now+min(30,int(run.deadline-time.monotonic())))
    def child(index):
        ident=ids[index]
        with e.tx():
            check()
            if not e.q("""UPDATE child_checks SET state='running' WHERE id=? AND state='queued'
                       AND deadline>?""",ident,e.now).rowcount:
                return None
        try:
            result=checker(task,index)
        except (ValueError,ArithmeticError,TypeError):
            result=None
        with e.tx():
            check()
            if not e.q("""UPDATE child_checks SET state=?,updated=?,outcome=? WHERE id=?
                       AND state='running' AND deadline>?""","verified" if result else "failed",e.now,
                       journal.digest(result) if result else None,ident,e.now).rowcount:
                return None
            return result
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            outputs=list(pool.map(child,(0,1),timeout=30))
        check()
        return combine(outputs)
    except concurrent.futures.TimeoutError:
        raise ValueError("子任务超过核对时限，不能确认结果。") from None
    finally:
        with e.tx():
            e.q("UPDATE child_checks SET state='cancelled',updated=? WHERE step=? AND state IN ('running','queued')",
                e.now,run.operation)

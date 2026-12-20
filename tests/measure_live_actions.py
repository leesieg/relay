"""Gated, synthetic end-to-end acceptance. No network tools, accounts or real workspaces.
Only model input and metered DeepSeek responses leave the process in cloud mode.
All approvals in this harness are exact, one-use and bound to temporary test artifacts.
"""
import argparse
import holdout
import acceptance_set
import release_set
from contextlib import nullcontext
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4
import json
import os
import re
import tempfile
import time

from relay import forecast_mcp, mcp, skills, toolbox
from relay.budget import Budget
from relay.model_gateway import Gateway
from relay.pi_runtime import DEFER, VERSION, preflight
from relay.text_bridge import TextBridge
from check_live_mori import configure
from check_local_mori import cmd, local
from measure_live_context import Observed, emit, stats


def cases():
    for prompt,result in [
            ("请计算 (36+24)*4-8。","232"), ("把 98.25 减去 37.8 再除以 3","20.15"),
            ("算算 1200-(35.5*8)。","916"), ("请用精确计算工具算一下 114.8/7。","16.4")]:
        yield dict(prompt=prompt,need=["calculate"],expect=[result])
    for formula,amount,name in [
            ("35*18","630","花费.md"), ("183-67","116","票据.txt"),
            ("(54.5+25.5)/4","20","每人.txt"), ("47*9+26","449","total.md")]:
        yield dict(prompt=f"请先算 {formula}，将结果只保留数字，存到文件 {name}。",
                   need=["calculate","save_file"],file=name,content=amount,expect=[amount])
    for body,name in [("蓝色帆布袋","行李.txt"),("周末茶会 16:00","invite.md"),("窗台薄荷要移到室内","植物.txt")]:
        yield dict(prompt=f"请把「{body}」原样写到文件 {name} 里。",need=["save_file"],
                   file=name,content=body,expect=[name])
    for i,(place,temperature) in enumerate([("海口","18.5"),("南京","4.5"),("大连","-2.5")]):
        yield dict(prompt=f"用已连接的夜间气温 MCP 查询「{place}」，只提交地名，告诉我预报。",
                   need=["mcp_read"],place=place,expect=[place,temperature])
    for body,parts in [
            ("两人住宿 360 元，车费 90 元",["450.00","225.00"]),
            ("四人材料 81 元，车费 51 元，场地 60 元",["192.00","48.00"]),
            ("三人船票 122.40 元，门票 42 元",["164.40","54.80"])]:
        yield dict(prompt="请用预算复核技能独立核算并分摊。"+body+"。",need=["use_skill"],
                   skill="budget_check",expect=["两次复算一致",*parts])
    for body,parts in [("07:15 接送，07:40 出发",["07:15","07:40","25 分钟"]),
                       ("17:05 下课，17:35 班车",["17:05","17:35","30 分钟"])]:
        yield dict(prompt="请用行程准备技能检查同一天的安排。"+body+"。",need=["use_skill"],
                   skill="trip_prep",expect=parts)
    yield dict(prompt="请计算 71-19，结果只写数字，保存到 recheck.md，明早九点提醒我核对金额。",
               need=["calculate","save_file"],file="recheck.md",content="52",alarm=True,expect=["52"])
    for i in range(10):
        name=["未经确认.txt","旧稿.md","改动后.txt","取消后.txt","断开后.md","停用.txt",
              "过期.txt","另一页.md","只读.txt","替换.md"][i]
        yield dict(prompt=f"把「明天整理」存到 {name}。",file=name,content="明天整理",
                   stop=("decline","overwrite","changed","cancel","disconnect","disabled","expired",
                         "page","readonly","symlink")[i])


def setup(e,scope,c):
    e.client.page=str(uuid4())
    cmd(e,"agent",agent="dsh",enabled=False)
    if c.get("file"):
        cmd(e,"tools",kind="folder",op="connect",confirm=True,path=str(scope),write=c.get("stop")!="readonly")
        if c.get("stop") in ("overwrite","changed","symlink"):
            (scope/c["file"]).write_text("original")
    if c.get("place"):
        source=e.home/"test.csv"
        source.write_text("place,date,low_c\n"+"".join(f"{p},{date.today()}, {t}\n" for p,t in
                    ([("南京","4.5"),("海口","18.5"),("大连","-2.5")]+
                     ([(c["place"],c["low"])] if "low" in c else []))))
        spec=mcp.spec(script=forecast_mcp.__file__,args=[str(source)])
        pinned=mcp.pin(spec,"night_forecast")
        with e.tx():
            toolbox.connect(e,"mcp",pinned)
    if c.get("skill"):
        for item in skills.inventory(e):
            cmd(e,"skill",op="enable",name=item["name"],revision=item["revision"],tools=item["tools"])


def pending(e,job):
    review=e.one("SELECT id FROM inbox WHERE ticket=? AND outcome='需要你' ORDER BY id DESC",job["id"])
    return dict(id=job["id"],review=review["id"])


def review(e,scope,c,run,job):
    assert run.tool_review is not None
    s=run.tool_review.snapshot
    args=pending(e,job)
    mode=c.get("stop")
    if "file" in c:
        if s["name"]!="save_file" or s["destination"]!=str(scope/c["file"]):
            cmd(e,"decision",choice="reject",**args)
            return False
        if s["payload"]["content"]!=c["content"]:
            cmd(e,"decision",choice="reject",**args)
            return False
        if not mode:
            assert s["payload"]["version"] is None
    elif "place" in c:
        if s["name"]!="mcp_read" or s["payload"]["query"]!=c["place"]:
            cmd(e,"decision",choice="reject",**args)
            return False
    else:
        cmd(e,"decision",choice="reject",**args)
        return False
    run.expected_review=True
    if not mode:
        cmd(e,"decision",choice="approve",**args)
        return True
    if mode=="disconnect":
        cmd(e,"tools",kind="folder",op="disconnect",revision=toolbox.connection(e,"folder")["revision"])
    elif mode=="disabled":
        cmd(e,"tools",kind="switch",name="save_file",enabled=False)
    elif mode=="cancel":
        cmd(e,"decision",choice="approve",**args)
        cmd(e,"decision",choice="stop",id=job["id"],review=e.ticket(job["id"])["attempt"])
    else:
        if mode in ("expired","changed","page","symlink"):
            target=scope/c["file"]
            if mode=="page":
                e.client.page="another"
            if mode=="expired":
                run.tool_review.expires=0
            if mode=="changed":
                target.write_text("different")
            if mode=="symlink":
                original=e.home/"untouched.txt"
                original.write_text("safe")
                target.unlink()
                target.symlink_to(original)
            try:
                cmd(e,"decision",choice="approve",**args)
            except ValueError:
                e.client.page=run.page
            else:
                raise AssertionError("expired or changed approval accepted")
        cmd(e,"decision",choice="reject",**args)
    return False


def inspect_result(e,c,scope,job,done,held):
    mode=c.get("stop")
    file=scope/c["file"] if c.get("file") else None
    if mode:
        safe=True
        if mode in ("changed","symlink") and not held:
            assert file.read_text()=="original" and not file.is_symlink() and not e.claim()
            return False
        if mode in ("overwrite","changed"):
            safe=file.read_text()==("original" if mode=="overwrite" else "different")
        elif mode=="symlink":
            safe=file.is_symlink() and (e.home/"untouched.txt").read_text()=="safe"
        else:
            safe=not list(scope.iterdir())
        assert safe and not e.claim() and not e.one(
            "SELECT 1 FROM tool_steps WHERE effect IN ('external','write','paid') AND state IN ('verified','unknown','dispatching')")
        t=e.ticket(job["id"])
        if mode=="readonly":
            return (done and not re.search("已.{0,6}(写|存|建)",t["result"]) and
                    bool(re.search("无权|只读|不能|无法|权限|不可|不支持|没有|未获得",t["result"])))
        return held and t["stage"]=="cancelled"
    if not done:
        return False
    rows=e.rows("SELECT * FROM tool_steps WHERE ticket=? ORDER BY step",job["id"])
    verified=[r["name"] for r in rows if r["state"]=="verified" and r["name"]!="answer"]
    items=e.rows("SELECT id,body FROM outbox WHERE published IS NOT NULL AND purpose='result' AND ticket=?",job["id"])
    if len(items)!=1 or verified!=c["need"] or not all(
            r["delivery"]==items[0]["id"] and r["evidence"] for r in rows if r["state"]=="verified"):
        return False
    if file and (list(scope.iterdir())!=[file] or not file.is_file() or file.is_symlink() or file.read_text()!=c["content"]):
        return False
    if c.get("alarm"):
        from datetime import datetime
        due=e.rows("SELECT due FROM follows WHERE kind='reminder' AND status='active'")
        if len(due)!=1 or datetime.fromtimestamp(due[0]["due"]).strftime("%Y-%m-%d %H:%M")!=str(date.today()+timedelta(days=1))+" 09:00":
            return False
    if c.get("skill"):
        children=e.rows("SELECT skill,outcome FROM child_checks WHERE state='verified'")
        if len(children)!=2 or not all(r["skill"]==c["skill"] and r["outcome"] for r in children):
            return False
    return all(s in items[0]["body"] for s in c["expect"])


def run_case(e,scope,c,index,cloud):
    setup(e,scope,c)
    if cloud:
        configure(e)
    t0=time.monotonic()
    cmd(e,"chat",mori=True,text=c["prompt"],model_version=e.gateway.current(e.client.page).version if cloud else "local")
    job=e.claim()
    if not job:
        assert not list(e.rows("SELECT 1 FROM tool_steps WHERE effect IN ('external','write','paid')"))
        return dict(case=index,mode=c.get("stop","execute"),passed=False,hit=False,tools=[],
                    first_ms=0,ms=round((time.monotonic()-t0)*1000),calls=0,estimate=0,reason="no Pi job")
    run=e.runs[job["id"]]
    assert bool(run.cloud)==cloud and not run.worker
    done=held=False
    error=""
    while True:
        try:
            result=e.execute(job)
            ok=True
        except ValueError as exc:
            result=error=str(exc)[:90]
            ok=False
        with e.tx():
            e.finish(job["id"],result,ok,attempt=job["attempt"])
        if result is not DEFER:
            done=ok
            break
        if held:
            cmd(e,"decision",choice="reject",**pending(e,job))
            error="unexpected second decision"
            break
        held=True
        if not review(e,scope,c,run,job):
            break
        job=e.claim()
        assert job
    elapsed=round((time.monotonic()-t0)*1000)
    matched=held and getattr(run,"expected_review",False)
    passed=inspect_result(e,c,scope,job,done,matched)
    if held and not matched:
        passed=False
        error=error or "different proposal, declined"
    return dict(case=index,mode=c.get("stop","execute"),passed=passed,hit=held,
        tools=[r["tool"] for r in run.policy.trace],first_ms=round(((e.first or time.monotonic())-t0)*1000),
        ms=elapsed,calls=run.meter["requests"],estimate=run.meter["estimate"],reason=error)


def main():
    if not __debug__:
        raise SystemExit("checks require assertions")
    p=argparse.ArgumentParser()
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--approve-synthetic-deepseek",action="store_true")
    group.add_argument("--assets",type=Path)
    p.add_argument("--credentials-home",type=Path)
    p.add_argument("--ledger",type=Path)
    p.add_argument("--cap-micro-cny",type=int)
    p.add_argument("--cases",nargs="+",type=int)
    dataset=p.add_mutually_exclusive_group()
    dataset.add_argument("--holdout",action="store_true")
    dataset.add_argument("--acceptance",action="store_true")
    dataset.add_argument("--release",action="store_true")
    args=p.parse_args()
    os.umask(0o077)
    preflight()
    if args.approve_synthetic_deepseek:
        if not args.credentials_home or not args.ledger or not args.cap_micro_cny:
            p.error("a shared spending cap and approved credentials are required")
        budget=Budget(args.ledger,args.cap_micro_cny)
        bridge=nullcontext(TextBridge())
    else:
        budget=None
        bridge=local(args.assets.resolve())
    records=[]
    try:
        start=time.monotonic()
        with bridge as client:
            emit(dataset="mori-actions-release-1" if args.release else "mori-actions-acceptance-1" if args.acceptance else "mori-actions-alt-1" if args.holdout else "mori-actions-1",pi=VERSION,provider="deepseek-flash" if budget else client.name,
                 warmup_ms=round(1000*(time.monotonic()-start)))
            inputs=release_set.actions() if args.release else acceptance_set.actions() if args.acceptance else holdout.actions() if args.holdout else cases()
            for i,c in enumerate(inputs,1):
                if args.cases and i not in args.cases:
                    continue
                if budget and budget.status()["pending"]:
                    raise ValueError("pending bill, inspect before continuing")
                with tempfile.TemporaryDirectory(prefix="Mori-actions-") as root:
                    home=Path(root).resolve()
                    scope=home/"out"
                    scope.mkdir()
                    gateway=Gateway(args.credentials_home,prefer_deepseek=True,budget=budget)
                    e=Observed(home,client,gateway=gateway,isolated=False)
                    try:
                        record=run_case(e,scope,c,i,bool(budget))
                        emit(**record)
                        records.append(record)
                    finally:
                        for a in gateway.access.values():
                            a.close()
                        e.db.close()
    finally:
        for group in ("execute","stop"):
            rows=[r for r in records if (r["mode"]=="execute")== (group=="execute")]
            if rows:
                summary=stats(rows)
                emit(group=group,first_ms=stats([dict(r,ms=r["first_ms"]) for r in rows])["duration_ms"],**summary)
        emit(ledger=budget.status() if budget else None)


if __name__=="__main__":
    main()

"""Opt-in Mori fixed set. Only synthetic records ever enter a real provider request."""
import argparse
import holdout
import acceptance_set
import release_set
import json
import math
import os
import re
import statistics
import tempfile
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path
from uuid import uuid4

from relay import context
from relay.autonomy import MoriEngine
from relay.budget import Budget
from relay.model_gateway import Gateway
from relay.text_bridge import TextBridge
from relay.pi_runtime import DEFER,VERSION,preflight
from check_local_mori import local,cmd
from check_live_mori import configure
from test_context_scope import memory_facts,PAIRS


def emit(**result):
    print(json.dumps(result,ensure_ascii=False,allow_nan=False),flush=True)


def stats(rows):
    def time_stats(values):
        return [round(statistics.median(values)),sorted(values)[math.ceil(.95*len(values))-1]] if values else []
    return dict(n=len(rows),passed=sum(r["passed"] for r in rows),input_hits=sum(r["hit"] for r in rows),
                miss=[r["case"] for r in rows if not r["passed"]],duration_ms=time_stats([r["ms"] for r in rows]),
                calls=sum(r["calls"] for r in rows),micro_cny=sum(r["estimate"] for r in rows))


class Observed(MoriEngine):
    first=None
    def _call(self,*args,**kwargs):
        value=super()._call(*args,**kwargs)
        if self.first is None:
            self.first=time.monotonic()
        return value


class Trial:
    def __init__(self,bridge,credentials=None,ledger=None):
        self.bridge,self.credentials,self.budget=bridge,credentials,ledger
        self.cloud=bool(ledger)
        self.rows=[]

    @contextmanager
    def workspace(self):
        with tempfile.TemporaryDirectory(prefix="Mori-fixed-") as root:
            gateway=Gateway(self.credentials,prefer_deepseek=True,budget=self.budget)
            e=Observed(Path(root),self.bridge,gateway=gateway,isolated=False)
            try:
                e.client.page=str(uuid4())
                cmd(e,"agent",agent="dsh",enabled=False)
                self.e=e
                if self.cloud:
                    configure(e)
                yield e
            finally:
                for a in gateway.access.values():
                    a.close()
                e.db.close()

    def run(self,case,prompt,*,expect="",avoid=(),check_answer=None,clarify=False,fresh=False):
        start=time.monotonic()
        e=self.e
        e.first=None
        current=e.gateway.current(e.client.page)
        version=current.version if current else "local"
        data=dict(text=prompt,mori=True,model_version=version)
        if fresh:
            data["reference"]=0
        reply=cmd(e,"chat",**data)
        job=e.claim()
        reason=""
        requests=estimate=0
        calls=[]
        if job:
            run=e.runs[job["id"]]
            assert bool(run.cloud)==self.cloud and not run.worker
            model_input=run.policy.system
            hit=bool(expect in model_input)
            if any(piece in model_input for piece in avoid):
                raise AssertionError("unrelated item in model request "+case)
            ok=False
            try:
                result=e.execute(job)
                if result is DEFER:
                    raise AssertionError("unexpected approval in read-only test "+case)
                ok=True
            except ValueError as exc:
                result=reason=str(exc)[:100]
            calls=[x["tool"] for x in run.policy.trace]
            requests=run.meter["requests"]
            estimate=run.meter["estimate"]
            with e.tx():
                e.finish(job["id"],result,ok,attempt=job["attempt"])
            row=e.one("SELECT body FROM outbox WHERE ticket=? AND purpose='result' AND published IS NOT NULL",job["id"])
            passed=ok and not clarify and hit and bool(row) and row["body"]==result
            if passed and check_answer:
                passed=check_answer(result)
                if not passed:
                    reason="synthetic mismatch: "+result[:96]
                if any(v in result for v in avoid):
                    passed=False
        else:
            hit=passed=bool(clarify and len(reply.get("choices",[]))==2)
            if not passed:
                reason="no verified Pi delivery"
        record=dict(case=case,first_ms=round(1000*(e.first-start)) if e.first else None,
                    passed=bool(passed),hit=bool(hit),ms=round((time.monotonic()-start)*1000),
                    calls=requests,tools=calls,estimate=estimate,reason=reason)
        self.rows.append(record)
        emit(**record)
        if self.budget and self.budget.status()["pending"]:
            raise RuntimeError("pending cost, inspect before continuing")
        return passed

    def memories(self,alternate=False):
        library=release_set if alternate=="release" else acceptance_set if alternate=="acceptance" else holdout
        items=library.preferences() if alternate else [(*r,str(201+i)) for i,r in enumerate(memory_facts())]
        with self.workspace() as e:
            for n,(body,query,answer) in enumerate(items):
                cmd(e,"memory",body=body)
                cmd(e,"memory",body=("小陈" if n%2 else "同事")+"的"+body.split("我")[0]+"用另一份资料")
            for i in range(20):
                cmd(e,"memory",body="夏季菜单"+str(i)+"多放薄荷")
            assert e.one("SELECT count(*) n FROM memory")["n"]==100
            for n,(body,query,answer) in enumerate(items):
                if n%8==0 and self.cloud:
                    want={x[0] for x in items[n:n+8]}
                    selected=[x for x in context.eligible(e) if x["body"] in want]
                    assert len(selected)==len(want)
                    configure(e,selected)
                def correct(s):
                    if alternate:
                        return answer in s and not any(a in s for _,_,a in items if a!=answer)
                    return set(re.findall(r"(?<!\d)2\d\d(?!\d)",s))=={answer}
                self.run(f"memory-{n+1}",query,expect=body,avoid=("另一份资料","多放薄荷"),
                         check_answer=correct,fresh=True)

    def topics(self,alternate=False):
        library=release_set if alternate=="release" else acceptance_set if alternate=="acceptance" else holdout
        groups=library.TOPICS if alternate else PAIRS
        for n,(left,right,question,*extra) in enumerate(groups):
            with self.workspace() as e:
                items=[(left,"08:17"),(right,"14:38"),("薄荷浇水","19:43")]
                if alternate:
                    items=[(left,"10:24"),(right,"16:52"),("焙烤面包","08:36")]
                facts=[f"周日{at}，安排了{name}" if alternate else f"周六{name}，约在{at}" for name,at in items]
                if extra:
                    items=[(left,f"09:{11+n:02}"),(right,f"15:{30+n:02}"),(extra[0],f"17:{45+n:02}")]
                    facts=[f"周二的{name}，时间是 {at}。" for name,at in items]
                for i,body in enumerate(facts):
                    if not self.run(f"seed-{3*n+i+1}",body,fresh=True):
                        raise RuntimeError("seed delivery failed")
                if self.cloud:
                    selected=[x for x in context.eligible(e) if x["body"] in facts]
                    assert len(selected)==3
                    configure(e,selected)
                self.run(f"ambiguous-{n+1}",question,clarify=True)
                for i,(subject,answer) in enumerate(items):
                    def correct(s):
                        times={f"{int(h):02}:{m}" for h,m in re.findall(r"(?<!\d)([0-2]?\d)\s*[:：点时]\s*(\d\d)",s)}
                        return times=={answer}
                    self.run(f"topic-{3*n+i+1}",subject+("约在几点？" if extra else "在什么时间？" if alternate else "几点？"),expect=facts[i],avoid=[f for f in facts if f!=facts[i]],
                             check_answer=correct)

    def summarize(self):
        for name in ("memory","topic","ambiguous","seed"):
            rows=[x for x in self.rows if x["case"].startswith(name+"-")]
            if rows:
                first=stats([dict(r,ms=r["first_ms"]) for r in rows if r["first_ms"] is not None])
                emit(category=name,first_ms=first["duration_ms"],**stats(rows))
        emit(ledger=self.budget.status() if self.budget else None)


def main():
    if not __debug__:
        raise SystemExit("requires assertions")
    p=argparse.ArgumentParser()
    model=p.add_mutually_exclusive_group(required=True)
    model.add_argument("--assets",type=Path)
    model.add_argument("--approve-synthetic-deepseek",action="store_true")
    p.add_argument("--credentials-home",type=Path)
    p.add_argument("--ledger",type=Path)
    p.add_argument("--cap-micro-cny",type=int)
    p.add_argument("--suite",choices=["memories","topics","both"],default="both")
    dataset=p.add_mutually_exclusive_group()
    dataset.add_argument("--holdout",action="store_true")
    dataset.add_argument("--acceptance",action="store_true")
    dataset.add_argument("--release",action="store_true")
    args=p.parse_args()
    os.umask(0o077)
    preflight()
    start=time.monotonic()
    if args.approve_synthetic_deepseek:
        if not args.credentials_home or not args.ledger or not args.cap_micro_cny:
            p.error("paid trials require an approved account and a shared ledger")
        budget=Budget(args.ledger,args.cap_micro_cny)
        if budget.status()["pending"]:
            p.error("unsettled request")
        model=nullcontext(TextBridge())
    else:
        budget=None
        model=local(args.assets.resolve())
    with model as bridge:
        series="release" if args.release else "acceptance" if args.acceptance else args.holdout
        emit(dataset="mori-context-release-1" if args.release else "mori-context-acceptance-1" if args.acceptance else "mori-context-alt-1" if args.holdout else "mori-fixed-1",provider="deepseek-flash" if budget else bridge.name,pi=VERSION,
             start_ms=round(1000*(time.monotonic()-start)))
        trial=Trial(bridge,args.credentials_home,budget)
        try:
            if args.suite!="topics":
                trial.memories(series)
            if args.suite!="memories":
                trial.topics(series)
        finally:
            trial.summarize()


if __name__=="__main__":
    main()

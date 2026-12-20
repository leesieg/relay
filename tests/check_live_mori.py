"""Explicit opt-in, real Pi + DeepSeek acceptance using a disposable synthetic workspace."""
import argparse
import json
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from relay.autonomy import MoriEngine
from relay.budget import Budget
from relay.model_gateway import Gateway
from relay.pi_runtime import DEFER, VERSION, preflight
from relay.text_bridge import TextBridge


def configure(engine, facts=()):
    old = engine.gateway.current(engine.client.page)
    records = [{k:x[k] for k in ("kind","ref","revision")} for x in facts]
    engine.command("model",dict(provider="deepseek",source="saved",key="",text=True,visual=False,
                                background=records,version=old.version if old else "local"))


def send(engine, prompt):
    version = engine.gateway.current(engine.client.page).version if engine.gateway else "local"
    engine.command("chat",dict(mori=True,text=prompt,model_version=version,request_id=uuid4().hex))
    job = engine.claim()
    if not job:
        raise AssertionError("expected a Pi task, received a local response or a clarification")
    start = time.monotonic()
    result = engine.execute(job)
    with engine.tx():
        engine.finish(job["id"],result,True,attempt=job["attempt"])
    run = engine.runs[job["id"]]
    print(json.dumps(dict(task=job["id"],elapsed_ms=round((time.monotonic()-start)*1000),
                     trace=run.policy.trace,usage=run.meter),ensure_ascii=False),flush=True)
    if result is DEFER:
        raise AssertionError("unexpected approval, no automatic grant")
    record=engine.one("""SELECT body FROM outbox WHERE ticket=? AND purpose='result'
                         AND published IS NOT NULL""",job["id"])
    if not record or record["body"]!=result or engine.ticket(job["id"])["stage"]!="done":
        raise AssertionError("no verified delivery")
    return result


def context_trial(engine):
    for i in range(100):
        note="每次出行都带琥珀色背包" if i==0 else "第"+str(i)+"份菜单多放薄荷"
        engine.command("memory",dict(body=note,request_id=uuid4().hex))
    configure(engine)
    trip="周六去青岛，八点出发"
    send(engine,trip)
    send(engine,"帮我写晚餐菜单")
    selected=[r for r in engine.personal_state()["background"] if r["body"] in (trip,"每次出行都带琥珀色背包")]
    if len(selected)!=2:
        raise AssertionError("trip and preference must be independently eligible")
    configure(engine,selected)
    result=send(engine,"周六几点走？我应该带什么颜色的背包？")
    if not ("琥珀" in result and any(k in result for k in ("八点","8:00","8点","8 时","8时","8：00"))
            and "薄荷" not in result):
        raise AssertionError("missed departure time or preference, or included irrelevant material")
    print("continuity-1 · PASS")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--approve-synthetic-deepseek",action="store_true",required=True)
    parser.add_argument("--credentials-home",type=Path,required=True)
    parser.add_argument("--ledger",type=Path,required=True)
    parser.add_argument("--cap-micro-cny",type=int,required=True)
    args=parser.parse_args()
    preflight()
    budget=Budget(args.ledger,args.cap_micro_cny)
    with tempfile.TemporaryDirectory() as tmp:
        gateway=Gateway(args.credentials_home.expanduser().resolve(),prefer_deepseek=True,budget=budget)
        engine=MoriEngine(Path(tmp),TextBridge(),gateway=gateway,isolated=False)
        engine.client.page=uuid4().hex
        try:
            context_trial(engine)
        finally:
            for access in gateway.access.values():
                access.close()
            engine.db.close()
            print(json.dumps(dict(pi=VERSION,totals=budget.status())))


if __name__=="__main__":
    main()

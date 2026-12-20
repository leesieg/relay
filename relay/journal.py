"""Idempotency and recovery at tool boundaries, independent of Pi conversation state."""
import hashlib
import json
import time
from uuid import uuid4


def digest(data):
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,allow_nan=False,
                                    separators=(",",":")).encode()).hexdigest()


def prepare(e, job, run, spec, args):
    no = len(run.policy.trace)
    # Do not use the provider's tool call id or the execution attempt as a logical operation id.
    fingerprint = digest([spec.name,spec.version,args,run.policy.task,run.page,
                          run.cloud.version if run.cloud else None,run.versions.get(spec.name)])
    prior=e.one("SELECT * FROM tool_steps WHERE ticket=? AND step=?",job["id"],no)
    if prior:
        if prior["fingerprint"]!=fingerprint or prior["state"]!="waiting":
            raise ValueError("工具调用已变更或已派发，不能复用授权。")
        return prior["id"]
    if e.one("SELECT 1 FROM tool_steps WHERE ticket=? AND state IN ('unknown','dispatching')",job["id"]):
        raise ValueError("上一动作结果未确认，请先核实。")
    op=uuid4().hex
    e.q("""INSERT INTO tool_steps(id,ticket,step,name,version,effect,target,fingerprint,state,created,updated)
           VALUES(?,?,?,?,?,?,?,?,'prepared',?,?)""",op,job["id"],no,spec.name,spec.version,
        spec.effect,spec.destination,fingerprint,e.now,e.now)
    return op


def mark(e, op, name, evidence=None, approval=None):
    previous={"waiting":("prepared",),"dispatching":("prepared","waiting"),
              "verified":("dispatching",),"denied":("dispatching","prepared","waiting"),
              "unknown":("dispatching",),"failed":("dispatching","prepared","waiting")}
    old=e.one("SELECT state FROM tool_steps WHERE id=?",op)
    if not old or old["state"] not in previous[name]:
        raise ValueError("逻辑步骤已经结束，禁止重复执行。")
    e.q("""UPDATE tool_steps SET state=?,updated=?,evidence=?,approval=coalesce(?,approval)
           WHERE id=?""",name,e.now,digest(evidence) if evidence is not None else None,approval,op)


def sent(e,job,run):
    """Commit the dispatch fence before any irreversible call."""
    with e.tx():
        e._check(job,run)
        decision=e.one("SELECT approved_by FROM reviews WHERE ticket=? AND attempt=?",
                       job["id"],job["attempt"])
        if not decision or not decision["approved_by"]:
            raise ValueError("缺少本步授权依据。")
        mark(e,run.operation,"dispatching",approval=decision["approved_by"])
        run.dispatched=time.monotonic()


def cancel(e,tid):
    e.q("""UPDATE tool_steps SET state=CASE WHEN state='dispatching' AND effect IN
          ('write','external','paid') THEN 'unknown' ELSE 'cancelled' END, updated=?
          WHERE ticket=? AND state IN ('waiting','prepared','dispatching')""",e.now,tid)
    e.q("DELETE FROM pending_delivery WHERE ticket=?",tid)


def stage(e, job, run, result):
    # An authorized result can be published locally after a restart. An in-flight
    # tool alone, even with a verified partial outcome, is never a completed task.
    with e.tx():
        e._check(job,run)
        if not isinstance(result,str) or not result.strip():
            raise ValueError("未收到完整的交付内容。")
        if e.one("SELECT 1 FROM tool_steps WHERE ticket=? AND state IN ('waiting','prepared','dispatching','unknown')",job["id"]):
            raise ValueError("仍有工具结果待核实。")
        e.q("INSERT INTO pending_delivery VALUES(?,?,?,?)",job["id"],job["attempt"],result,e.now)
        used={row["name"]:run.versions[row["name"]] for row in e.rows(
            "SELECT name FROM tool_steps WHERE ticket=? AND state='verified'",job["id"])}
        e.q("INSERT INTO pending_proofs VALUES(?,?,?,?)",job["id"],run.event,
            json.dumps(used),json.dumps(run.readback,ensure_ascii=False))


def publish(e,tid,event):
    e.q("""UPDATE tool_steps SET delivery=(SELECT id FROM outbox WHERE event=? LIMIT 1)
           WHERE ticket=? AND delivery IS NULL""",event,tid)
    e.q("DELETE FROM pending_delivery WHERE ticket=?",tid)


def recover(e):
    from .context import validate
    from . import registry, toolbox
    e.q("""UPDATE tool_steps SET state=CASE WHEN effect IN ('write','external','paid')
           THEN 'unknown' ELSE 'interrupted' END, updated=? WHERE state='dispatching'""",e.now)
    e.q("UPDATE tool_steps SET state='cancelled',updated=? WHERE state IN ('prepared','waiting')",e.now)
    versions=registry.versions(e)
    for row in e.rows("""SELECT p.*,v.event,v.versions,v.readback FROM pending_delivery p
            JOIN pending_proofs v ON v.ticket=p.ticket JOIN tickets t ON t.id=p.ticket
            JOIN inbox i ON i.id=v.event AND i.ticket=t.id AND i.kind='user.message'
            WHERE t.stage='working' AND t.attempt=p.attempt"""):
        tid=row["ticket"]
        try:
            validate(e,row["event"])
            toolbox.validate_sources(e,row["event"])
            used=json.loads(row["versions"])
            if any(v<0 or versions.get(k)!=v for k,v in used.items()):
                continue
            if e.one("""SELECT 1 FROM channel_messages m JOIN channel_pairs p ON p.id=m.pair
                       WHERE m.event=? AND p.revoked IS NOT NULL""",row["event"]):
                continue
        except ValueError:
            continue
        if e.one("SELECT 1 FROM tool_steps WHERE ticket=? AND state NOT IN ('verified','denied')",tid):
            continue
        # Publish a verified, immutable receipt once. No fresh model, device, file or network access.
        e.finish(tid,row["result"],True,attempt=row["attempt"])
        if row["readback"]!="[]":
            e.q("""INSERT OR IGNORE INTO desktop_receipts SELECT o.id,? FROM outbox o JOIN inbox i
                ON i.id=o.event WHERE o.ticket=? AND o.purpose='result' AND i.dedup=?""",row["readback"],
                tid,f"finish:{tid}:{row['attempt']}")
    e.q("DELETE FROM pending_delivery")


def partial(e,tid):
    rows=e.rows("SELECT name,state FROM tool_steps WHERE ticket=? ORDER BY step",tid)
    known=[r["name"] for r in rows if r["state"]=="verified" and r["name"]!="answer"]
    unknown=[r["name"] for r in rows if r["state"]=="unknown"]
    return (("\n已有回执："+ "、".join(known)+"。") if known else "")+(
            ("\n结果未知："+ "、".join(unknown)+"。请核实目标，禁止重复提交。") if unknown else "")


def state(e):
    return e.rows("""SELECT id,ticket,step,name,version,effect,target,state,created,updated,
        approval,delivery,evidence FROM tool_steps ORDER BY ticket DESC,step LIMIT 512""")

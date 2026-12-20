"""Limited opt-in observation of the person's own words. Suggestions never become grants."""
import re
import secrets

from . import context
from .continuity import SECRET

HABIT=re.compile(r"^我(?:平时|习惯|一般|每次|通常|喜欢|偏爱|希望每次|总是|出门时|不喜欢)")
COMMIT=re.compile(r"^我(?:还)?(?:答应|承诺|得要|打算|计划|需要|必须|要记得|要在)")
EXCLUDE=re.compile(r"私密|不要记|这次|仅限|本次|一次例外|隐私|仅此|他说|她说|对方说|觉得我|据说|[“”「」@？?]|https?://|[0-9]{7,}")


def capture(e,eid):
    if not e.get("learning") or not e.get("suggest_preferences"):
        return
    row=e.one("""SELECT i.body FROM inbox i JOIN turns u ON i.id=u.event
        LEFT JOIN tickets t ON t.id=i.ticket WHERE i.id=? AND i.kind='user.message' AND i.source='desktop'
        AND i.thread='chat' AND i.follow IS NULL AND u.source='' AND u.note IS NULL
        AND length(i.body) BETWEEN 5 AND 200 AND (t.agent IS NULL OR t.agent='local')
        AND NOT EXISTS(SELECT 1 FROM separate_topics x WHERE x.topic=u.topic)
        AND NOT EXISTS(SELECT 1 FROM attachments a WHERE a.event=i.id)
        AND NOT EXISTS(SELECT 1 FROM invalid_context x WHERE x.event=i.id)""",eid)
    if not row:
        return
    body=row["body"]
    if EXCLUDE.search(body) or SECRET.search(body) or not (HABIT.match(body) or COMMIT.match(body)):
        return
    e.q("INSERT OR IGNORE INTO suggestion_sources VALUES(?,1,?)",eid,e.now)
    if COMMIT.match(body):
        consider(e,eid,"commitment",body)


def consider(e,eid,kind,body):
    if (e.one("SELECT 1 FROM muted_suggestions WHERE kind=? AND until_at>?",kind,e.now)
            or e.one("SELECT 1 FROM memory WHERE body=?",body)
            or e.one("""SELECT 1 FROM suggestions s JOIN inbox i ON i.id=s.event
                        WHERE i.body=? AND s.status IN ('pending','rejected','forgotten','accepted')""",body)):
        return
    prior=context.notes(e,body,True)
    match=prior[0]["id"] if prior else None
    e.q("""INSERT OR IGNORE INTO suggestions(event,kind,created,expires,revision,conflict)
          VALUES(?,?,?,?,?,?)""",eid,kind,e.now,e.now+(2 if kind=="commitment" else 7)*86400,
          secrets.token_hex(16),match)


def dream(e):
    if not e.get("suggest_preferences") or not e.get("learning"):
        return
    for row in e.rows("""SELECT i.body,i.id FROM suggestion_sources s JOIN inbox i ON i.id=s.event
         LEFT JOIN tickets t ON t.id=i.ticket
         WHERE s.enabled=1 AND s.captured>=? AND (t.id IS NULL OR t.agent='local' AND t.stage='done')
         AND NOT EXISTS(SELECT 1 FROM tool_origins x WHERE x.event=i.id)
         AND NOT EXISTS(SELECT 1 FROM suggestions g WHERE g.event=i.id)
         AND NOT EXISTS(SELECT 1 FROM invalid_context v WHERE v.event=i.id)
         ORDER BY i.id DESC LIMIT 100""",e.now-7*86400):
        if HABIT.match(row["body"]):
            consider(e,row["id"],"preference",row["body"])


def revoke(e):
    e.q("UPDATE suggestion_sources SET enabled=0")
    e.q("UPDATE suggestions SET status='revoked' WHERE status='pending'")


def retire(e,mid):
    e.q("UPDATE suggestions SET status='forgotten',note=NULL WHERE note=?",mid)
    e.q("UPDATE suggestions SET status='obsolete' WHERE conflict=? AND status='pending'",mid)
    e.q("""UPDATE suggestion_sources SET enabled=0 WHERE event IN
           (SELECT i.id FROM inbox i JOIN memory m ON m.body=i.body WHERE m.id=?)""",mid)


def state(e):
    if not e.get("suggest_preferences") or not e.get("learning"):
        return []
    return e.rows("""SELECT s.*,i.body,m.body prior FROM suggestions s JOIN inbox i ON i.id=s.event
           JOIN suggestion_sources a ON a.event=i.id LEFT JOIN memory m ON m.id=s.conflict
           WHERE a.enabled=1 AND s.expires>? AND s.status IN ('pending','accepted')
           AND NOT EXISTS(SELECT 1 FROM invalid_context x WHERE x.event=s.event)
           AND NOT EXISTS(SELECT 1 FROM tool_origins x WHERE x.event=s.event)
           ORDER BY s.id DESC LIMIT 32""",e.now)


def decide(e,d):
    row=next((s for s in state(e) if s["id"]==d.get("id") and s["revision"]==d.get("revision")),None)
    if not row:
        raise ValueError("候选已经过期或来源不可用。")
    choice=d.get("op")
    status="rejected"
    note=fid=None
    if row["status"]=="accepted":
        if choice!="undo":
            raise ValueError("已经处理过这项建议。")
        if row["note"]:
            e.clear_memory(row["note"])
        if row["follow"]:
            e.change_schedule(dict(id=row["follow"],op="cancel"))
        status="forgotten"
    elif choice=="always" and row["kind"]=="preference":
        if row["conflict"] and d.get("ackConflict") is not True:
            raise ValueError("请先核对可能冲突的偏好。")
        note=e.save_note(row["body"],"本人确认的建议")
        status="accepted"
    elif choice=="watch" and row["kind"]=="commitment":
        appointment=d.get("follow")
        if (not isinstance(appointment,dict) or appointment.get("kind") not in ("watch","reminder")
                or appointment.get("job") or appointment.get("cadence")):
            raise ValueError("请明确跟进对象、来源和截止时间。")
        topic=e.one("SELECT topic FROM turns WHERE event=?",row["event"])["topic"]
        fid=e.make_follow(appointment,topic)
        status="accepted"
    elif choice=="less":
        e.q("INSERT OR REPLACE INTO muted_suggestions VALUES(?,?)",row["kind"],e.now+30*86400)
        e.q("UPDATE suggestions SET status='rejected' WHERE kind=? AND status='pending'",row["kind"])
    elif choice not in ("once","dismiss"):
        raise ValueError("请选择适用范围。")
    e.q("UPDATE suggestions SET status=?,revision=?,note=?,follow=? WHERE id=?",status,
        secrets.token_hex(16),note,fid,row["id"])

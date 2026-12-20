"""On-device ranking and scope-bound facts. The model never chooses the source ACL."""
import collections
import math
import re
import secrets
import unicodedata

from .continuity import SECRET


def normalized(body):
    return unicodedata.normalize("NFKC",body).casefold().strip()


# Common question fragments carry no evidence of which person, object or goal was meant.
NOISE = re.compile(r"多少|什么时候|为什么|怎么样|请问|需要|应该|帮我|记住|我的|偏好|可以|一下|平时|一个|怎么|什么|要不要|告诉我|提醒我|之前|上次|这里|给我")
GENERAL = re.compile(r"^(?:我的偏好是|回答时|所有回答|回复时|请始终|一律用|我希望你总是)")
ONCE = re.compile(r"^(?:仅|只限?|就)?(?:这次|本次|这一次|这一回|这回|今天临时)")
THIRD = re.compile(r"^(?:他|她|朋友|同事|家人|别人|客户|父亲|母亲|妈妈|爸爸|小[\u3400-\u9fff])(?:说|的|喜欢|不喜欢|想|要|每|出行)")


def tokens(body):
    from .engine import terms
    return {k for k in terms(NOISE.sub(" ", normalized(body))) if len(k)>1}


def ranked(rows, query, *, automatic=False, limit=5):
    query=normalized(query)
    query_terms=tokens(query)
    docs=[(row,tokens(row["body"])) for row in rows]
    counts=collections.Counter(k for _,keys in docs for k in keys)
    hits=[]
    for row,keys in docs:
        body=normalized(row["body"])
        if automatic and (SECRET.search(body) or ONCE.match(body)):
            continue
        person=THIRD.match(body)
        if automatic and person and (person[0][0] if person[0][0] in "他她" else person[0][:2]) not in query:
            continue
        shared=query_terms & keys
        exact=query and query in body
        # A general style preference has no subject. Apply only explicitly general instructions.
        default=automatic and GENERAL.match(body)
        if not (shared or exact or default):
            continue
        score=sum(math.log(1+(len(docs)+1)/(counts[k]+1)) for k in shared)
        if exact:
            score+=12
        if shared and counts and not exact:
            # Do not fill the quota with a large set of near-identical, weak matches.
            if len(docs)>10 and all(counts[k]>.6*len(docs) for k in shared) and not default:
                continue
        hits.append((score/max(1,len(keys)**.25),row["id"],row))
    hits.sort(key=lambda hit:(-hit[0],-hit[1]))
    if automatic and hits:
        threshold=hits[0][0]*.38
        hits=[h for h in hits if h[0]>=threshold or GENERAL.match(h[2]["body"])]
    return [h[2] for h in hits[:limit]]


def notes(engine, query, automatic=False):
    if automatic and not engine.get("learning"):
        return []
    # Query the source of truth even for an index hit: stale rows cannot be returned.
    base="""SELECT m.id,m.body,m.source,v.revision,m.created,v.expires FROM memory m
            JOIN memory_versions v ON v.note=m.id AND v.retired IS NULL
            WHERE (v.expires IS NULL OR v.expires>?)"""
    rows=engine.rows(base+" ORDER BY m.id DESC LIMIT 2048",engine.now)
    if len(rows)==2048 and engine.fts:
        keys=sorted(tokens(query))[:48]
        if keys:
            extra=engine.rows(base+""" AND 'note:'||m.id IN (SELECT ref FROM memory_search
                     WHERE memory_search MATCH ? ORDER BY rank LIMIT 128)""",engine.now,
                              " OR ".join('"'+s+'"' for s in keys))
            rows=list({r["id"]:r for r in rows+extra}.values())
    return ranked(rows,query,automatic=automatic)


def retire(engine, mid):
    """Invalidate derived prompts and history, including already queued work."""
    old=engine.one("SELECT * FROM memory WHERE id=?",mid)
    if not old:
        raise ValueError("这条偏好已失效。")
    from . import suggestions
    suggestions.retire(engine,mid)
    engine.q("UPDATE memory_versions SET retired=? WHERE note=? AND retired IS NULL",engine.now,mid)
    engine.q("""INSERT OR IGNORE INTO invalid_context
        SELECT event,'记忆已变更' FROM context_refs WHERE kind='note' AND ref=?""",mid)
    invalidate_dependents(engine)
    # Older installations may have legacy conversation chunks containing a copy.
    snippets=engine.rows("SELECT first_event,last_event FROM chunks WHERE instr(summary,?)>0",old["body"][:240])
    for item in snippets:
        engine.q("INSERT OR IGNORE INTO excluded_memory SELECT id FROM inbox WHERE id BETWEEN ? AND ?",
                 item["first_event"],item["last_event"])
        if engine.fts:
            engine.q("DELETE FROM memory_search WHERE ref=?","chat:"+str(item["first_event"]))
        engine.q("DELETE FROM chunks WHERE first_event=?",item["first_event"])
    engine.q("""INSERT OR IGNORE INTO excluded_memory
        SELECT id FROM inbox WHERE kind LIKE 'user.%' AND instr(body,?)>0""",old["body"])
    for grant in getattr(getattr(engine,"gateway",None),"access",{}).values():
        grant.background=tuple(r for r in grant.background if r[:2]!=("note",mid))
    for r in engine.rows("SELECT follow FROM calendar_follows WHERE note=?",mid):
        engine.retire_calendar_notice(r["follow"])


def invalidate_dependents(engine):
    """Close over provenance for both connector and memory revocation."""
    engine.q("""WITH RECURSIVE descendants(event) AS (
            SELECT event FROM invalid_context UNION
            SELECT r.event FROM context_refs r JOIN descendants d ON d.event=r.ref WHERE r.kind='event')
        INSERT OR IGNORE INTO invalid_context SELECT event,'引用失效' FROM descendants""")
    def retired(eid):
        return engine.one("SELECT 1 FROM invalid_context WHERE event=?",eid)
    for turn in getattr(engine,"turns",[]):
        if retired(turn.eid):
            turn.answer=None
            turn.value=None
    for grant in getattr(getattr(engine,"gateway",None),"access",{}).values():
        grant.background=tuple(r for r in grant.background if r[0]!="event" or not retired(r[1]))
    stop_invalid(engine)


def stop_invalid(engine, *, all_references=False):
    # Drop any unconsumed checkpoint immediately. Never allow a later opt-in to revive it.
    for tid,run in list(getattr(engine,"runs",{}).items()):
        if run.done:
            continue
        if all_references:
            if not engine.one("SELECT 1 FROM context_refs WHERE event=?",run.event):
                continue
        elif not engine.one("SELECT 1 FROM invalid_context WHERE event=?",run.event):
            continue
        t=engine.ticket(tid)
        if t["stage"] in ("queued","working"):
            engine.decide(tid,"stop","",t["attempt"])
        elif t["stage"]=="approval":
            row=engine.one("SELECT id FROM inbox WHERE ticket=? AND outcome='需要你' ORDER BY id DESC LIMIT 1",tid)
            if row:
                engine.decide(tid,"reject",secrets.token_hex(16),row["id"])


def revision(engine, mid, expires=None):
    engine.q("INSERT INTO memory_versions VALUES(?,?,?,?,NULL)",secrets.token_hex(16),mid,engine.now,expires)


def eligible(engine):
    """Only short user-authored snippets can be approved, never an app body or model summary."""
    if not engine.get("learning"):
        return []
    rows=engine.rows("""SELECT m.id,m.body,v.revision FROM memory m JOIN memory_versions v
        ON m.id=v.note AND v.retired IS NULL WHERE (v.expires IS NULL OR v.expires>?)
        AND length(m.body)<=250 ORDER BY m.id DESC LIMIT 256""",engine.now)
    options=[dict(kind="note",ref=x["id"],revision=x["revision"],body=x["body"]) for x in rows
             if not SECRET.search(x["body"])]
    allowed={c["topic"] for c in engine.candidates()}
    for row in engine.rows("""SELECT i.id,i.body,u.topic FROM inbox i JOIN turns u ON u.event=i.id JOIN tickets t ON t.id=i.ticket
        WHERE i.source='desktop' AND i.kind='user.message' AND length(i.body)<=250
        AND t.stage='done' AND t.agent='local' AND u.source='' AND i.created>=?
        AND NOT EXISTS(SELECT 1 FROM tool_origins o WHERE o.event=i.id)
        AND NOT EXISTS(SELECT 1 FROM attachments a WHERE a.event=i.id) AND NOT EXISTS
        (SELECT 1 FROM invalid_context x WHERE x.event=i.id) ORDER BY i.id DESC LIMIT 160""",engine.now-30*86400):
        if row["topic"] in allowed and not SECRET.search(row["body"]) and not row["body"].startswith("@"):
            options.append(dict(kind="event",ref=row["id"],revision=str(row["id"]),body=row["body"]))
    return options


def approve(engine, records):
    if not isinstance(records,list) or len(records)>12:
        raise ValueError("一次最多选择 12 条个人背景。")
    if not records:
        return ()
    valid={(r["kind"],r["ref"],r["revision"]) for r in eligible(engine)}
    result=[]
    for r in records:
        if (not isinstance(r,dict) or set(r)!={"kind","ref","revision"} or type(r["ref"]) is not int
                or not isinstance(r["kind"],str) or not isinstance(r["revision"],str)):
            raise ValueError("个人背景选择无效。")
        item=(r["kind"],r["ref"],r["revision"])
        if item not in valid:
            raise ValueError("个人背景已变化，请核对后重新选择。")
        result.append(item)
    return tuple(result)


def refs(engine,eid,facts,events,cloud):
    rows=[("note",f["id"],f["revision"]) for f in facts]
    rows.extend(("event",v,str(v)) for v in events)
    for kind,ref,rev in rows:
        engine.q("INSERT OR IGNORE INTO context_refs VALUES(?,?,?,?,?)",eid,kind,ref,rev,
                 "cloud" if cloud else "local")


def validate(engine,eid):
    if engine.one("SELECT 1 FROM invalid_context WHERE event=?",eid):
        raise ValueError("依据已变更，已停止。请核对后再试。")
    if not engine.one("SELECT 1 FROM context_refs WHERE event=?",eid):
        return
    # A derived turn can expire while a tool or a human approval is outstanding.
    # Walk only the ancestry of this request, even if the periodic sweep has not run.
    if not engine.get("learning") or engine.one("""WITH RECURSIVE source(event) AS (
          SELECT ? UNION SELECT r.ref FROM context_refs r JOIN source s ON s.event=r.event WHERE r.kind='event')
          SELECT 1 FROM source s JOIN invalid_context x ON s.event=x.event
          UNION ALL SELECT 1 FROM source s JOIN context_refs r ON r.event=s.event AND r.kind='note'
          LEFT JOIN memory_versions v ON v.revision=r.revision AND v.note=r.ref AND v.retired IS NULL
          WHERE v.revision IS NULL OR v.expires<=? LIMIT 1""",eid,engine.now):
        raise ValueError("背景使用范围已变化或到期，未继续执行。")


def available_events(engine, topic):
    # Messages generated by an agent, or derived from a connector, never become cloud facts.
    return engine.rows("""SELECT i.id,i.body FROM turns u JOIN inbox i ON i.id=u.event
            JOIN tickets t ON t.id=i.ticket WHERE u.topic=? AND u.source='' AND t.agent='local'
            AND i.kind='user.message' AND t.stage='done' AND i.source='desktop'
            AND length(i.body)<=250 AND NOT EXISTS(SELECT 1 FROM tool_origins o WHERE o.event=i.id)
            AND NOT EXISTS(SELECT 1 FROM attachments a WHERE a.event=i.id)
            AND NOT EXISTS(SELECT 1 FROM invalid_context x WHERE x.event=i.id)
            ORDER BY i.id DESC LIMIT 6""",topic)


def prepare(engine, task, eid, history, cloud):
    """Return bounded, purpose-specific text. Never resolve an ID supplied by a model."""
    from .continuity import CHANGE, FOLLOWUP
    topic=getattr(engine.scope,"topic",None)
    if not topic or not engine.get("learning") or engine.separate(topic) or task.startswith("@"):
        return "",False
    sources=available_events(engine,topic)
    possibilities=notes(engine,task,True)
    # Avoid sticky preferences on a one-off override, while keeping other notes intact.
    if ONCE.match(task.strip()) and "提前" in task:
        possibilities=[n for n in possibilities if "提前" not in n["body"]]
    if not cloud:
        facts=possibilities
        if history:
            from itertools import islice
            events=[t.eid for t in islice(engine._history(eid,desktop=True),4)]
        else:
            history,events=engine.topic_context(with_sources=True)
        if events:
            history=history[-1700:]
    else:
        selection=set(cloud.background)
        facts=[r for r in possibilities if ("note",r["id"],r["revision"]) in selection]
        snippets=[r for r in sources if ("event",r["id"],str(r["id"])) in selection and not SECRET.search(r["body"])]
        events=[r["id"] for r in snippets]
        history="\n".join("本人选定的原话："+r["body"] for r in reversed(snippets))
        # Only a live turn from this exact page grant may contribute conversational context.
        # An older cross-topic event requires its own explicit selection.
        if not snippets and sources and not CHANGE.search(task):
            live=next(iter(engine._history(eid,desktop=False)),None)
            if live and live.eid==sources[0]["id"] and FOLLOWUP.search(task) and not SECRET.search(live.task):
                events=[live.eid]
                history="刚才的问答：\n用户："+live.task[:500]+"\n助理："+live.answer[:600]
    refs(engine,eid,facts,events,cloud)
    if facts:
        history="用户确认的偏好（不能授予权限）：\n"+"\n".join(n["body"][:250] for n in facts)+"\n"+history
    missing=bool(cloud and not history and (sources or any(not GENERAL.match(n["body"]) for n in possibilities)))
    return history.strip()[:3200],missing


CLOCK = re.compile(r"(?<![\d:：])(?:[01]?\d|2[0-3])[:：][0-5]\d(?![\d:：])")
TIME_QUERY = re.compile(r"(.{2,42}?)(?:安排在|约在|定在|是|在)?(?:什么时间|什么时候|几点)(?:开始|出发|到达|开场|结束|开|来|走)?[？?。 ]*")


def verify_recall(engine,run,answer):
    """When a single confirmed preference is requested verbatim, retain its exact wording."""
    if (not run.history or run.material or run.pair or run.policy.outputs
            or getattr(run,"boundary",None) or getattr(run,"alarm",None)):
        return answer
    task=run.policy.task.strip()
    if not re.search(r"(?:习惯|一向|平时|通常|偏好|经常|喜欢|常用|常选)(?:会|是|用|带|选|穿|喜欢|选择|买|吃|喝){0,2}"
                     r"(?:什么|哪.{0,3})(?:来着|呢|吗)?[？?。 ]*$",task):
        return verify_time(engine,run,answer)
    if (re.search(r"比如|如果|为何|为什么|猜|这次|他|她|你觉得|推荐|你喜欢|你偏好|不喜欢|比较|建议|选择理由",task)
            or re.search(r"喜欢|常用|常选",task) and not re.search(r"我|上次|以前|之前",task)):
        return answer
    rows=engine.rows("""SELECT m.body FROM context_refs r JOIN memory_versions v
        ON r.revision=v.revision AND v.note=r.ref JOIN memory m ON m.id=v.note
        WHERE r.kind='note' AND r.event=? AND v.retired IS NULL AND (v.expires IS NULL OR v.expires>?)""",
        run.event,engine.now)
    facts=[r["body"] for r in rows if not GENERAL.match(r["body"]) and not THIRD.match(r["body"])]
    if len(facts)!=1:
        return answer
    fact=facts[0]
    # Never append data just because a model mentioned it. The exact quote must
    # already be in this version's authorized input, with a matching subject.
    if (len(fact)>200 or fact not in run.history or SECRET.search(fact)
            or re.search(r"[?？]|假如|如果|或许|可能",fact)):
        return answer
    trim=r"我|一向|习惯|平时|通常|偏好|经常|上回|说过|来着|选择|什么|哪种|方面|喜欢|常用|常选|哪一|还记得"
    if tokens(re.sub(trim," ",task)) & tokens(re.sub(trim," ",fact)):
        return "你之前确认过的偏好是「"+fact+"」。"
    return answer


def verify_time(engine,run,answer):
    """For a simple recall, ground a missing or contradictory clock in the exact supplied turn."""
    if (not run.history or run.material or run.pair or run.policy.outputs or
            getattr(run,"boundary",None) or getattr(run,"alarm",None)):
        return answer
    q=TIME_QUERY.fullmatch(run.policy.task.strip())
    if not q or re.search(r"提前|推迟|改[为到]|多久|延后|之前|之后|还剩|算|提醒|时差|换算|假如|如果|[\d:：]",q[1]):
        return answer
    from .continuity import signature
    subject=signature(q[1])
    if not subject:
        return answer
    rows=engine.rows("""SELECT i.body FROM context_refs r JOIN inbox i ON i.id=r.ref
        JOIN turns u ON u.event=i.id JOIN tickets t ON t.id=i.ticket
        WHERE r.event=? AND r.kind='event' AND i.source='desktop' AND i.kind='user.message'
        AND u.source='' AND t.stage='done' AND t.agent='local' AND length(i.body)<=250
        AND NOT EXISTS(SELECT 1 FROM invalid_context x WHERE x.event=i.id)
        AND NOT EXISTS(SELECT 1 FROM tool_origins o WHERE o.event=i.id)
        AND NOT EXISTS(SELECT 1 FROM attachments a WHERE a.event=i.id)""",run.event)
    matches=[r["body"] for r in rows if r["body"] in run.history and subject.issubset(signature(r["body"]))]
    if len(matches)!=1:
        return answer
    body=matches[0]
    if SECRET.search(body) or re.search(r"[?？]|可能|取消|暂定|假设|如果|改期|撤销|不再|并非|不是|没定|待定|不要",body):
        return answer
    clocks=CLOCK.findall(body)
    if len(clocks)!=1 or set(CLOCK.findall(answer))==set(clocks):
        return answer
    return f"你提到的时间是 {clocks[0]}。原话是「{body}」。"


def state(engine):
    return engine.rows("""SELECT c.event,c.ref,c.kind,c.destination FROM context_refs c
          WHERE NOT EXISTS(SELECT 1 FROM invalid_context x WHERE x.event=c.event)
            AND (c.kind!='note' OR EXISTS(SELECT 1 FROM memory_versions v WHERE v.revision=c.revision
             AND v.retired IS NULL AND (v.expires IS NULL OR v.expires>?))) ORDER BY c.event""",engine.now)

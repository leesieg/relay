"""One chronological feed for the browser. Matter identifiers stay inside Relay."""
import re
import secrets

from .continuity import FOLLOWUP, CHANGE, SECRET, STATUS, STOP


def for_browser(state):
    """Resolve durable links to message anchors without changing the legacy API."""
    personal = state["personal"]
    private = set(personal.pop("separate"))
    events = {e["id"]:e for e in state["inbox"]}
    latest, work, series, registered = {}, {}, {}, {}
    waiting = {}
    for turn in personal["turns"]:
        topic = turn.pop("topic")
        eid = turn["event"]
        event = events[eid]
        latest[topic] = eid
        if topic in private:
            turn["isolated"] = True
        if event.get("follow"):
            if event["source"] == "timer":
                series[event["follow"]] = eid
                turn["series"] = event["follow"]
            else:
                registered[event["follow"]] = eid
        if turn["deliverable"]:
            if not event.get("ticket") and not event.get("follow"):
                waiting[topic] = eid
            work[topic] = waiting.pop(topic,eid) if event.get("ticket") else eid
        # An ordinary follow-up can update a delivery, never the other way around.
        if topic in work and not event.get("follow") and not turn.get("note"):
            turn["work"] = work[topic]
    for entry in personal["appointments"]:
        topic = entry.pop("topic")
        fid = entry["follow"]
        entry["event"] = registered.get(fid) or work.get(topic) or latest.get(topic)
        entry["last_result"] = series.get(fid)
    for item in personal["pending"]:
        item["event"] = latest[item.pop("topic")]
    return state


def pending_topic(engine, event):
    row = type(event) is int and engine.one("""SELECT p.topic FROM pending_material p
        JOIN turns u ON u.topic=p.topic WHERE u.event=?
        AND u.event=(SELECT MAX(event) FROM turns WHERE topic=p.topic)""",event)
    if not row:
        raise ValueError("这条资料请求已处理或失效，请查看最新消息。")
    return row["topic"]


def overlapping(engine, data):
    """A terse revision can refer to either of two answers that arrived out of order."""
    if (data.get("continuity")!="auto" or data.get("model_version","local")!="local"
            or not re.fullmatch(r"(?:请)?(?:再短一点|再短点|继续|展开说说|举个例子|换一种说法|改成表格)[吧呢？?。 ]*",
                                data.get("text","").strip())):
        return None
    with engine.lock:
        if not engine.get("learning"):
            return None
        last = engine.one("SELECT MAX(event) AS event FROM turns WHERE topic=?",data["topic"])["event"]
        if not last:
            return None
        rows = engine.rows("""SELECT DISTINCT u.topic FROM turns u JOIN inbox i ON i.id=u.event
            JOIN outbox o ON o.ticket=i.ticket
            WHERE i.id<=? AND o.event>=? AND o.purpose='result' AND o.published>=?""",
            last,last,engine.now-1800)
        if len(rows)>1:
            eligible = {r["topic"] for r in rows}
            choices = [c for c in engine.candidates() if c["topic"] in eligible]
            if len(choices)>1:
                return dict(options=choices[:5])
    return None


def prepare(engine, request):
    """Convert one message, never navigation, into a scoped backend request. Caller holds lock."""
    d = dict(request)
    if d.pop("mori") is not True or {"topic","continuity","origin"} & d.keys():
        raise ValueError("请从 Mori 输入框发送消息。")
    ref = d.pop("reference",None)
    isolated = d.pop("isolated",False)
    if type(isolated) is not bool or ref is not None and (type(ref) is not int or ref < 0):
        raise ValueError("无效的消息引用。")
    body = d.get("text")
    if not isinstance(body,str) or not 0 < len(body.strip()) <= 12000:
        raise ValueError("请提供有效消息。")
    body = body.strip()
    plain = not d.keys() - {"text","model_version","request_id"}
    d["topic"] = secrets.token_hex(16)
    if isolated:
        if not plain or ref is not None:
            raise ValueError("仅本条不关联时，请只发送本机文字。")
        d["continuity"] = "solo"
    elif "resolve" in d:
        if ref is not None or d.keys()-{"text","model_version","request_id","topic","resources","linked","attachment","resolve"}:
            raise ValueError("请只补充本条要求的资料。")
        d["topic"] = pending_topic(engine,d["resolve"])
        d["resolve"] = True
    elif ref is not None:
        if not plain and d.keys()-{"text","model_version","request_id","topic","follow"}:
            raise ValueError("请单独回答 Mori 的追问。")
        if ref:
            old = engine.one("SELECT topic FROM turns WHERE event=?",ref)
            if (not old or engine.separate(old["topic"]) or
                    engine.one("SELECT 1 FROM turns WHERE topic=? AND event>?",old["topic"],ref)):
                raise ValueError("引用的记录不可用。")
            d["topic"] = old["topic"]
            d["continuity"] = "selected"
        else:
            d["continuity"] = "fresh"
    elif plain:
        d["continuity"] = "auto"
        # Independent requests start clean. Only an immediate continuation may
        # use the most recent foreground turn as a hint. No page cursor or timer.
        last = engine.one("""SELECT u.topic,u.note,i.id,i.body FROM turns u JOIN inbox i ON i.id=u.event
            WHERE i.kind='user.message' AND i.source='desktop' AND i.created>=?
            ORDER BY i.id DESC LIMIT 1""",engine.now-1800)
        control = STOP.fullmatch(body) or STATUS.fullmatch(body) or re.fullmatch(
            r"(?:这件事|这趟|这次|这件)?我自己(?:会)?(?:处理|来|解决)(?:吧|了)?[。！! ]*",body)
        if (last and not engine.separate(last["topic"]) and not SECRET.search(last["body"])
                and not engine.one("SELECT 1 FROM pending_material WHERE topic=?",last["topic"])):
            if (control and engine.one("""SELECT 1 FROM appointments a JOIN follows f ON f.id=a.follow
                    WHERE a.topic=? AND f.kind='watch' AND f.status IN ('active','paused') AND f.due>?""",
                    last["topic"],engine.now)) or (last["note"] and re.match("忘掉这条|忘记这条|撤销这条|改成",body)):
                d["topic"] = last["topic"]
            elif (not CHANGE.search(body) and not SECRET.search(body) and
                  (FOLLOWUP.search(body) or re.match("再说|说得|简短点|缩短|补充|也写|能详细|换一种|说详细|举个例子|那我|那还",body))):
                local = d.get("model_version","local")=="local"
                if local and engine.get("learning") and any(
                        c["topic"]==last["topic"] for c in engine.candidates()):
                    d["topic"] = last["topic"]
                elif not local or engine.get("learning"):
                    # For desktop/cloud, only an answer bound to the same live
                    # page and grant may be reused. Files require an explicit quote.
                    if not engine.one("""SELECT 1 FROM turns u LEFT JOIN attachments a ON a.event=u.event
                            WHERE u.topic=? AND (u.source<>'' OR a.event IS NOT NULL)""",last["topic"]):
                        with_history = getattr(engine,"_history",None)
                        previous = next(iter(with_history(desktop=True)),None) if with_history else None
                        if previous and previous.eid==last["id"] and (not local or previous.agent=="freefall"):
                            d["topic"] = last["topic"]
    return d


def receipt(engine, key, result=None):
    """A clarification is a one-message reply to a specific question, never a switch."""
    if result and ("choices" in result or "watch" in result or "chooseWatch" in result):
        public = {k:v for k,v in result.items() if k not in ("topic","choices","targets")}
        for field in ("choices","targets"):
            if field not in result:
                continue
            public[field] = []
            for choice in result[field]:
                row = engine.one("SELECT MAX(event) AS event FROM turns WHERE topic=?",choice["topic"])
                if row["event"]:
                    public[field].append(dict(event=row["event"],title=choice["title"]))
        return public
    row = engine.one("""SELECT u.event FROM turns u JOIN inbox i ON i.id=u.event
        WHERE i.source='desktop' AND i.dedup=?""",key)
    if not row:
        raise ValueError("没有找到已保存的消息。")
    return row

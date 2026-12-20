"""Local pairing and a narrow authenticated protocol for private text channels."""
import hashlib
import hmac
import json
import re
import secrets
import time

from .continuity import SECRET, FOLLOWUP
from .personal import instruction, label_time


IDS = {"telegram":(r"[1-9]\d{0,19}", r"[1-9]\d{0,19}"),
       "feishu":(r"cli_[A-Za-z0-9_-]{3,80}", r"ou_[A-Za-z0-9_-]{3,90}"),
       "weixin":(r"[\w@][\w.@-]{2,99}", r"[\w@][\w.@-]{2,99}")}
CONTROL = re.compile(r"^(@|/|批准|确认授权|同意|允许|授权|通过审批|yes\b|approve\b)|(?:操作电脑|使用云端|支付|转账|调用外部)",re.I)


def setup(server,home):
    path=home/"channel-token"
    if not path.exists():
        with path.open("x") as f:
            path.chmod(0o600)
            f.write(secrets.token_urlsafe(32))
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError("请将渠道令牌权限限制为本人可读写。")
    server.channel_token=path.read_text().strip()
    if len(server.channel_token)<32:
        raise ValueError("渠道令牌过短。")


def sign(secret,payload,direction="request"):
    raw=json.dumps(payload,sort_keys=True,ensure_ascii=True,separators=(",",":")).encode()
    return hmac.new(secret.encode(),direction.encode()+b"\n"+raw,hashlib.sha256).hexdigest()


def handle(server,data,signature):
    token=getattr(server,"channel_token",None)
    nonce=data.get("nonce")
    if (not token or not hmac.compare_digest(signature.encode(),sign(token,data).encode())
            or type(data.get("at")) is not int or abs(time.time()-data["at"])>45
            or not isinstance(nonce,str) or not re.fullmatch("[0-9a-f]{32}",nonce)):
        raise PermissionError
    e=server.engine
    with e.tx():
        e.q("DELETE FROM channel_proofs WHERE expires<?",int(time.time()))
        if not e.q("INSERT OR IGNORE INTO channel_proofs VALUES(?,?)",nonce,data["at"]+46).rowcount:
            raise PermissionError
        result=exchange(e,data)
        response=dict(nonce=nonce,reply=result)
        return dict(response,signature=sign(token,response,"response"))


def live(e,pid):
    pair=type(pid) is int and e.one("SELECT * FROM channel_pairs WHERE id=? AND revoked IS NULL",pid)
    if not pair:
        raise ValueError("这项配对已失效。")
    return pair


def configure(e,d):
    op=d.get("op")
    if op=="pair" and d.get("confirm") is True:
        kind,account,owner=d.get("kind"),d.get("account"),d.get("owner")
        if (kind not in IDS or not all(isinstance(x,str) and re.fullmatch(p,x,re.ASCII)
                for x,p in zip((account,owner),IDS[kind])) or owner==account or SECRET.search(owner+account)):
            raise ValueError("请填写机器人与本人稳定 ID，不能使用昵称、群或密钥。")
        if e.one("SELECT 1 FROM channel_pairs WHERE kind=? AND account=? AND revoked IS NULL",kind,account):
            raise ValueError("请先解除这个机器人的旧配对。")
        e.q("INSERT INTO channel_pairs(kind,account,owner,created) VALUES(?,?,?,?)",kind,account,owner,e.now)
        return
    pair=live(e,d.get("id"))
    pid=pair["id"]
    if op=="revoke":
        if hasattr(e,"mobile"):
            e.mobile.stop(pid)
        e.q("UPDATE channel_pairs SET revoked=? WHERE id=?",e.now,pid)
        e.q("DELETE FROM channel_routes WHERE pair=?",pid)
        e.q("""UPDATE channel_delivery SET state=CASE state WHEN 'sending' THEN 'unknown' ELSE 'cancelled' END,
               updated=?,token=NULL WHERE pair=? AND state IN ('queued','sending')""",e.now,pid)
        for t in e.rows("""SELECT t.* FROM channel_messages m JOIN tickets t ON t.id=m.ticket
                           WHERE m.pair=? AND t.stage IN ('queued','working')""",pid):
            e.decide(t["id"],"stop","",t["attempt"])
        return
    fid=d.get("follow")
    if type(fid) is not int:
        raise ValueError("未指定提醒。")
    if op=="detach":
        e.q("DELETE FROM channel_routes WHERE pair=? AND follow=?",pid,fid)
        e.q("""UPDATE channel_delivery SET state=CASE state WHEN 'sending' THEN 'unknown' ELSE 'cancelled' END,
               token=NULL,updated=? WHERE pair=? AND follow=? AND state IN ('queued','sending')""",
            e.now,pid,fid)
        return
    if op=="route" and d.get("confirm") is True:
        f=e.one("""SELECT f.* FROM follows f JOIN appointments a ON a.follow=f.id
                   WHERE f.id=? AND f.kind='reminder' AND f.status='active' AND f.due>?
                   AND NOT EXISTS(SELECT 1 FROM turns t JOIN inbox i ON i.id=t.event WHERE t.topic=a.topic AND (t.source<>''
                      OR i.source='private-im'
                      OR EXISTS(SELECT 1 FROM attachments x WHERE x.event=t.event)
                      OR EXISTS(SELECT 1 FROM tool_origins x WHERE x.event=t.event)))""",fid,e.now)
        if (not f or f["title"]!=d.get("title") or SECRET.search(f["title"]) or f["due"]!=d.get("due")
                or e.one("SELECT 1 FROM channel_routes WHERE follow=?",fid)):
            raise ValueError("提醒已变化、含受限资料或已有接收人。请核对后重试。")
        e.q("INSERT INTO channel_routes VALUES(?,?,?,?)",fid,pid,f["title"],e.now)
        return
    raise ValueError("请在本机核对要配对的账号与投递范围。")


def state(e):
    pairs=e.rows("SELECT * FROM channel_pairs WHERE revoked IS NULL ORDER BY id")
    if hasattr(e,"mobile"):
        for item in pairs:
            item.update(e.mobile.status(item["id"]))
    return dict(pairs=pairs,
                routes=e.rows("""SELECT r.follow,r.pair FROM channel_routes r JOIN follows f ON f.id=r.follow
                    WHERE f.status='active' AND r.title=f.title"""),
                delivery=e.rows("""SELECT d.id,d.outbox,d.state,d.updated,d.pair,d.follow,p.kind FROM channel_delivery d
                    JOIN channel_pairs p ON d.pair=p.id ORDER BY d.id DESC LIMIT 60"""))


def enqueue(e,pid,oid,fid=None):
    if e.one("SELECT 1 FROM channel_pairs WHERE id=? AND revoked IS NULL",pid):
        e.q("""INSERT OR IGNORE INTO channel_delivery(pair,outbox,follow,state,updated,expires)
               VALUES(?,?,?,'queued',?,?)""",pid,oid,fid,e.now,e.now+86400)


def published(e,oid,eid,ticket,purpose):
    if purpose=="alert":
        r=e.one("""SELECT r.* FROM channel_routes r JOIN follows f ON f.id=r.follow
             JOIN inbox i ON i.follow=f.id WHERE i.id=? AND i.source='timer' AND r.title=f.title""",eid)
        if r:
            enqueue(e,r["pair"],oid,r["follow"])
    elif ticket and purpose in ("question","result"):
        r=e.one("""SELECT m.pair FROM channel_messages m JOIN inbox i ON i.ticket=m.ticket
            WHERE i.id=? AND m.ticket=? AND i.dedup=? AND i.kind IN ('task.failed','task.succeeded')""",
            eid,ticket,f"finish:{ticket}:1")
        if r:
            enqueue(e,r["pair"],oid)


def receive(e,p,d):
    from . import mori
    pid=p["id"]
    text=d.get("text")
    if (d.get("chat")!="private" or d.get("sender")!=p["owner"]
            or not isinstance(text,str) or not text.strip() or len(text)>3800 or "\x00" in text
            or not isinstance(d.get("message"),str) or not re.fullmatch(r"[\w.:-]{1,128}",d["message"])
            or type(d.get("created")) is not int or not max(p["created"],e.now-86400)<=d["created"]<=e.now+60
            or SECRET.search(text) or set(d)-{"kind","account","owner","pair","op","at","nonce","sender",
                                               "message","created","text","chat"}):
        return dict(status="ignored")
    key=hashlib.sha256(json.dumps([p["kind"],p["account"],d["message"]]).encode()).hexdigest()
    if e.one("SELECT 1 FROM channel_messages WHERE original=?",key):
        return dict(status="duplicate")
    if e.one("""SELECT count(*) AS n FROM channel_messages m JOIN inbox i ON i.id=m.event
               WHERE m.pair=? AND i.created>?""",pid,e.now-60)["n"]>=20:
        return dict(status="limited")
    text=text.strip()
    prev=e.one("""SELECT u.topic,i.body AS question,o.body AS answer FROM channel_messages m
        JOIN inbox i ON m.event=i.id JOIN turns u ON m.event=u.event JOIN channel_delivery d ON d.pair=m.pair
        JOIN outbox o ON o.id=d.outbox AND (o.ticket=m.ticket OR o.event=i.id)
        WHERE m.pair=? AND d.state='accepted' AND o.purpose IN ('answer','result') AND i.created>=?
        AND NOT EXISTS(SELECT 1 FROM invalid_context x WHERE x.event=m.event)
        ORDER BY i.id DESC LIMIT 1""",pid,e.now-1800) if e.get("learning") and FOLLOWUP.search(text) else None
    topic=prev["topic"] if prev else secrets.token_hex(16)
    eid=e.event("user.message",text,"private-im",key)
    e.q("INSERT INTO channel_messages(event,pair,original) VALUES(?,?,?)",eid,pid,key)
    e.bind_turn(eid,topic)
    def respond(body,follow=None):
        e.evaluate(eid,"H3" if follow else "H0","限已配对私聊，仅在本机处理")
        enqueue(e,pid,e.emit(eid,"answer",body,promise=follow))
    try:
        goal,alarm=instruction(text,e.now)
    except ValueError:
        goal,alarm="",None
    if CONTROL.search(text):
        respond("需要在 Relay 本机确认。本条没有批准权限、操作设备或委托其他成员。")
    elif alarm and not goal and not alarm["cadence"] and e.now<alarm["due"]<=e.now+366*86400 and 0<len(alarm["title"])<=300:
        fid=e.make_follow(alarm,topic)
        e.q("UPDATE inbox SET follow=? WHERE id=?",fid,eid)
        e.q("INSERT INTO channel_routes VALUES(?,?,?,?)",fid,pid,alarm["title"],e.now)
        respond("已登记在本机，届时提醒这个私聊 · "+label_time(alarm["due"])+" · "+alarm["title"],fid)
    elif alarm or "提醒我" in text:
        respond("未登记。请发一条明确的一次性提醒，复杂安排请在 Relay 确认。")
    elif hasattr(e,"mobile_turn") and e.available("local") and "local" not in e.get("disabled"):
        history=("用户："+prev["question"][:600]+"\n助理："+prev["answer"][:800]) if prev else ""
        tid=e.mobile_turn(eid,text,history,pid)
        e.q("UPDATE channel_messages SET ticket=? WHERE event=?",tid,eid)
    else:
        from . import registry
        value=mori.calculate(text) if registry.versions(e)["calculate"]>=0 else None
        respond(value if value is not None else "此工作区尚未连接本机模型。可以发送算式或一次性提醒，未调用云端。")
    return dict(status="received")


def recover(e,restart=False):
    e.q("""UPDATE channel_delivery SET state='unknown',updated=?,token=NULL
           WHERE state='sending' AND updated<=?""",e.now,e.now if restart else e.now-120)
    e.q("UPDATE channel_delivery SET state='expired',updated=? WHERE state='queued' AND expires<=?",e.now,e.now)
    e.q("""UPDATE channel_delivery SET state='cancelled',updated=? WHERE state='queued' AND follow IS NOT NULL
           AND NOT EXISTS(SELECT 1 FROM channel_routes r JOIN follows f ON r.follow=f.id WHERE r.pair=channel_delivery.pair
                AND r.follow=channel_delivery.follow AND r.title=f.title AND f.status<>'cancelled')""",e.now)


def exchange(e,d):
    p=e.one("SELECT * FROM channel_pairs WHERE kind=? AND account=? AND owner=? AND revoked IS NULL",
            d.get("kind"),d.get("account"),d.get("owner"))
    if not p or d.get("op")!="hello" and (type(d.get("pair")) is not int or d.get("pair")!=p["id"]):
        raise PermissionError
    pid=p["id"]
    if not p["seen"] or p["seen"]<=e.now-30:
        e.q("UPDATE channel_pairs SET seen=? WHERE id=?",e.now,pid)
    if d["op"]=="hello":
        return dict(pair=pid,since=p["created"])
    if d["op"]=="check":
        return dict(ok=True)
    if d["op"]=="receive":
        return receive(e,p,d)
    recover(e)
    if d["op"]=="take":
        r=e.one("""SELECT d.id,o.body,o.purpose,r.title FROM channel_delivery d JOIN outbox o ON o.id=d.outbox
                LEFT JOIN channel_routes r ON r.follow=d.follow AND r.pair=d.pair
                WHERE d.pair=? AND d.state='queued' AND o.published IS NOT NULL AND o.exit='send'
                ORDER BY d.id LIMIT 1""",pid)
        if not r:
            return {}
        token=secrets.token_hex(16)
        e.q("UPDATE channel_delivery SET state='sending',updated=?,token=? WHERE id=?",e.now,token,r["id"])
        body=("到时间了："+r["title"] if r["title"] else
              "没有完成这项交办。请回到 Relay 查看进展。" if r["purpose"]=="question" else r["body"])
        if SECRET.search(body):
            body="这条结果包含受限内容，请在 Relay 查看。"
        return dict(id=r["id"],token=token,text=body if len(body)<=3600 else body[:3550]+"\n完整结果在 Relay。")
    if d["op"] in ("confirm","ack"):
        r=e.one("""SELECT d.id FROM channel_delivery d JOIN outbox o ON o.id=d.outbox
                WHERE d.id=? AND d.token=? AND d.pair=? AND d.state='sending' AND d.expires>?
                AND o.published IS NOT NULL AND o.exit='send' AND o.body<>'[已清除]' AND (d.follow IS NULL OR EXISTS
                (SELECT 1 FROM channel_routes r JOIN follows f ON f.id=r.follow
                 WHERE r.follow=d.follow AND r.pair=d.pair AND f.title=r.title AND f.status NOT IN ('paused','cancelled')))""",
                d.get("id"),d.get("token"),pid,e.now)
        if not r:
            raise PermissionError
        if d["op"]=="ack":
            status="accepted" if d.get("accepted") is True else "unknown"
            e.q("UPDATE channel_delivery SET state=?,token=NULL,updated=? WHERE id=?",status,e.now,r["id"])
        return dict(ok=True)
    raise PermissionError

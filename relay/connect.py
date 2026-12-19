"""Opt-in always-on source/channel processes; independent of the desktop UI."""
import argparse
import fcntl
import hashlib
import hmac
import imaplib
import json
import os
import sqlite3
import ssl
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from . import workspace_proof
from .ingest import calendar, mail


def required(name):
    value=os.getenv(name)
    if not value:
        raise SystemExit(f"请先在本机设置 {name}。")
    return value


class Bridge:
    def __init__(self, home, port, identity):
        self.url=f"http://127.0.0.1:{port}/api/"
        self.token=(home / "source-token").read_text().strip()
        self.prefix=hashlib.sha256(identity.encode()).hexdigest()+":"
        self.lock=(home / ("bridge-"+self.prefix[:16]+".lock")).open("a")
        try:
            fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            self.lock.close()
            raise SystemExit("这个来源已有连接器在运行。") from None
        self.db=sqlite3.connect(str(home / "bridges.sqlite3"),timeout=10)
        self.db.execute("CREATE TABLE IF NOT EXISTS cursors (key TEXT PRIMARY KEY,value TEXT NOT NULL)")

    def get(self,key,default=None):
        r=self.db.execute("SELECT value FROM cursors WHERE key=?",(self.prefix+key,)).fetchone()
        return r[0] if r else default

    def set(self,key,value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO cursors VALUES(?,?)",(self.prefix+key,str(value)))

    def source(self,event):
        req=Request(self.url+"events",json.dumps(event).encode(),
                    {"Authorization":"Bearer "+self.token,"Content-Type":"application/json"})
        with urlopen(req,timeout=10) as r:
            r.read()

    def state(self):
        req = Request(self.url+"state", headers={"X-Relay-Bridge":"telegram"})
        with urlopen(req,timeout=15) as r:
            state = json.load(r)
        session = state.get("session")
        proof = state.get("workspace_proof")
        if not (isinstance(session, str) and session and isinstance(proof, str)
                and hmac.compare_digest(proof.encode(), workspace_proof(self.token, session).encode())):
            raise SystemExit("Telegram 连接器与 Relay 工作区不匹配，请检查 --home 和 --port，并确认服务已升级。")
        return state

    def message(self, text, key, state):
        req=Request(self.url+"chat",json.dumps({"text":text,"request_id":self.prefix+key,"origin":"private-im"}).encode(),
                    {"X-Relay-Session":state["session"],"Content-Type":"application/json"})
        with urlopen(req,timeout=10) as r:
            r.read()


def imap_pass(b,host,user,password):
    with imaplib.IMAP4_SSL(host,ssl_context=ssl.create_default_context(),timeout=20) as client:
        client.login(user,password)
        if client.select("INBOX",readonly=True)[0]!="OK":
            raise ValueError("无法只读打开 INBOX")
        validity=(client.response("UIDVALIDITY")[1] or [None])[0]
        if not validity:
            raise ValueError("邮箱缺少 UIDVALIDITY，不能可靠去重")
        key="imap:"+validity.decode("ascii")
        last=b.get(key)
        if last is None:
            next_uid=(client.response("UIDNEXT")[1] or [None])[0]
            if not next_uid:
                raise ValueError("邮箱缺少 UIDNEXT")
            b.set(key,int(next_uid)-1)
            return
        status,ids=client.uid("search",None,"UID",f"{int(last)+1}:*")
        if status!="OK":
            raise ValueError("无法读取索引")
        for uid in [i for i in ids[0].split() if int(i)>int(last)][:40]:
            status,items=client.uid("fetch",uid,"(BODY.PEEK[]<0.1048576>)")
            if status!="OK":
                raise ValueError("无法读取邮件")
            raw=next((v[1] for v in items if isinstance(v,tuple)),None)
            if raw:
                event=mail(raw,"邮箱 · "+user)
                if len(raw)>=1048576:
                    event["text"]=event["text"][:15950]+"\n（超过 1 MB，仅导入节选）"
                b.source(event)
            b.set(key,int(uid))


def calendar_pass(b,url):
    if urlsplit(url).scheme!="https":
        raise SystemExit("日历订阅必须使用 HTTPS。")
    req=Request(url, headers={"User-Agent":"Relay-calendar"})
    with urlopen(req,timeout=20) as r:
        raw=r.read(8_000_001)
    if len(raw)>8_000_000:
        raise ValueError("日历订阅超过 8 MB")
    tag=hashlib.sha256(raw).hexdigest()
    if b.get("calendar")==tag:
        return
    for event in calendar(raw,"日历订阅"):
        b.source(event)
    b.set("calendar",tag)


def telegram_pass(b,token,owner,mirror):
    def call(method,body):
        req=Request("https://api.telegram.org/bot"+token+"/"+method,json.dumps(body).encode(),
                    {"Content-Type":"application/json"})
        with urlopen(req,timeout=20) as resp:
            result=json.load(resp)
        if not result.get("ok"):
            raise ValueError("IM 服务未接受本次请求")
        return result["result"]
    state=b.state()
    if not mirror and b.get("published"):
        # The next opt-in starts at the then-current tail.
        b.set("published","")
    if mirror and not b.get("published"):
        b.set("published",max((o["id"] for o in state["outbox"]),default=0))
    offset=b.get("updates")
    if offset is None:
        # Establish a subscription boundary; never process an old backlog as new user instructions.
        updates=call("getUpdates",{"offset":-1,"limit":1,"timeout":0})
        b.set("updates",int(updates[-1]["update_id"])+1 if updates else 0)
        return
    updates=call("getUpdates",{"offset":int(offset),"limit":30,"timeout":3,"allowed_updates":["message"]})
    for u in updates:
        m=u.get("message",{});chat=m.get("chat",{})
        if chat.get("type")=="private" and str(chat.get("id"))==owner and str(m.get("from",{}).get("id"))==owner and m.get("text"):
            try:
                b.message(m["text"],"telegram:"+str(u["update_id"]),state)
            except HTTPError as exc:
                # Only a definitive local input rejection can advance the cursor.
                if exc.code not in (400, 413):
                    raise
                print(f"Telegram 更新 #{u['update_id']} 被本机拒绝（HTTP {exc.code}），已跳过。请修正后重发。",
                      file=sys.stderr)
        b.set("updates",u["update_id"]+1)
    if not mirror:
        return
    last=int(b.get("published"))
    for o in (o for o in state["outbox"] if o["id"]>last and o["exit"]=="send"):
        msg=o["body"]
        if o["purpose"]=="question":
            msg+="\n\n请在 Relay 审批卡中查看范围并决定；IM 文字不能代替批准。"
        if len(msg)>3950:
            msg=msg[:3900]+"\n（完整正文在 Relay 对话）"
        # Telegram has no idempotency key. An uncertain send must not auto-repeat.
        b.set("published",o["id"])
        try:
            call("sendMessage",{"chat_id":owner,"text":msg,"disable_web_page_preview":True})
        except Exception:
            print(f"Outbox #{o['id']} 的 IM 回执不确定，未重发。正文仍在桌面对话。",file=sys.stderr)
            raise


def main():
    p=argparse.ArgumentParser(description="连接一个真实来源。首次使用请先启动 Relay，Ctrl+C 只停止这个连接器。")
    p.add_argument("kind",choices=["imap","calendar","telegram"])
    p.add_argument("--home",default=os.getenv("RELAY_HOME",str(Path.home()/".relay")))
    p.add_argument("--port",type=int,default=int(os.getenv("RELAY_PORT","8765")))
    p.add_argument("--mirror",action="store_true",help="明确同意把启用后的所有对话交付同步到指定 Telegram 私聊（不回填历史）")
    args=p.parse_args()
    if args.mirror and args.kind!="telegram":
        p.error("--mirror 仅用于 Telegram")
    os.umask(0o077)
    if args.kind=="imap":
        host,user,pw=map(required,("RELAY_IMAP_HOST","RELAY_IMAP_USER","RELAY_IMAP_PASSWORD"))
        ident=host+":"+user
        run=lambda b:imap_pass(b,host,user,pw)
        interval=60
    elif args.kind=="calendar":
        url=required("RELAY_CALENDAR_URL");ident=url;run=lambda b:calendar_pass(b,url);interval=300
    else:
        token=required("RELAY_TELEGRAM_TOKEN");owner=required("RELAY_TELEGRAM_OWNER")
        if not owner.isdigit() or int(owner)<=0:
            p.error("只允许一个正数用户 ID 的 Telegram 私聊，不接受群组。")
        ident=token+":"+owner;run=lambda b:telegram_pass(b,token,owner,args.mirror);interval=1
    home=Path(args.home).expanduser()
    if not (home/"source-token").exists():
        p.error("未找到事件令牌，请先启动同一数据目录的 Relay。")
    b=Bridge(home,args.port,args.kind+":"+ident)
    delay=interval
    print(f"Relay · {args.kind} 已启动；等待真实事件。",flush=True)
    try:
        while True:
            try:
                run(b);delay=interval
            except (OSError,ValueError,imaplib.IMAP4.error,sqlite3.Error) as exc:
                delay=min(300,max(10,delay*2))
                print(f"连接暂不可用（{type(exc).__name__}），{delay} 秒后重试。请检查凭据、网络及本机服务。",file=sys.stderr)
            time.sleep(delay)
    except KeyboardInterrupt:
        pass
    finally:
        b.db.close()
        b.lock.close()


if __name__=="__main__":
    main()

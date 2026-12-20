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
import signal
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from . import workspace_proof, im
from .ingest import calendar, mail


def required(name):
    value=os.getenv(name)
    if not value:
        raise SystemExit(f"请先在本机设置 {name}。")
    return value


class Bridge:
    def __init__(self, home, port, identity, *, source=True):
        self.url=f"http://127.0.0.1:{port}/api/"
        self.token=(home / "source-token").read_text().strip() if source else None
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


def managed_token():
    # No credential in argv, logs, browser request history or the job database.
    try:
        token=json.loads(sys.stdin.buffer.readline(40000))
        if not isinstance(token,str) or len(token)>4000:
            raise ValueError
    except (ValueError,TypeError):
        raise SystemExit("私聊凭据无效。") from None

    def parent():
        if not os.read(0,1):
            if os.getpgrp()==os.getpid():
                os.killpg(os.getpid(),signal.SIGTERM)
            else:
                os.kill(os.getpid(),signal.SIGTERM)

    threading.Thread(target=parent,daemon=True).start()
    return token


def channel(home,args):
    kind=args.kind
    account,owner=args.account,args.owner
    if not account or not owner:
        raise SystemExit("请先在 Relay 配对，再传入 --account 机器人 ID 和 --owner 本人 ID。")
    if not (home/"channel-token").exists():
        raise SystemExit("请先启动支持私聊配对的 Relay。")
    managed=getattr(args,"managed",None)
    token=managed_token() if managed else None
    link=im.Link(home,args.port,kind,account,owner)
    if managed and link.pair!=managed:
        raise SystemExit("配对已变化，请从 Relay 重新连接。")
    if kind=="telegram":
        provider=im.Telegram(account,owner,token if managed else required("RELAY_TELEGRAM_TOKEN"))
    elif kind=="weixin":
        provider=im.Weixin(account,owner,token if managed else required("RELAY_WEIXIN_TOKEN"))
    else:
        provider=im.Feishu(account,owner)
    def step(b):
        link.call("check")
        link.deliver(provider)
        provider.poll(b,link)
        link.deliver(provider)
    step.close=getattr(provider,"close",lambda:None)
    return account,step,.25 if kind=="feishu" else 1


def main():
    p=argparse.ArgumentParser(description="连接一个真实来源。首次使用请先启动 Relay，Ctrl+C 只停止这个连接器。")
    p.add_argument("kind",choices=["imap","calendar","telegram","feishu","weixin"])
    p.add_argument("--home",default=os.getenv("RELAY_HOME",str(Path.home()/".relay")))
    p.add_argument("--port",type=int,default=int(os.getenv("RELAY_PORT","8765")))
    p.add_argument("--account",help="已配对的机器人 ID")
    p.add_argument("--owner",help="已配对的本人 ID")
    p.add_argument("--managed",type=int,help=argparse.SUPPRESS)
    args=p.parse_args()
    os.umask(0o077)
    home=Path(args.home).expanduser()
    source=args.kind in ("imap","calendar")
    if args.kind=="imap":
        host,user,pw=map(required,("RELAY_IMAP_HOST","RELAY_IMAP_USER","RELAY_IMAP_PASSWORD"))
        ident=host+":"+user
        run=lambda b:imap_pass(b,host,user,pw)
        interval=60
    elif args.kind=="calendar":
        url=required("RELAY_CALENDAR_URL");ident=url;run=lambda b:calendar_pass(b,url);interval=300
    else:
        try:
            ident,run,interval=channel(home,args)
        except (OSError,ValueError,KeyError):
            p.error("未能校验本机私聊配对，请检查工作区、端口与账号。")
    if source and not (home/"source-token").exists():
        p.error("未找到事件令牌，请先启动同一数据目录的 Relay。")
    b=Bridge(home,args.port,args.kind+":"+ident,source=source)
    delay=interval
    print("waiting" if args.managed else f"Relay · {args.kind} 已启动，等待真实事件。",flush=True)
    try:
        while True:
            try:
                run(b)
                if args.managed:
                    print("active",flush=True)
                delay=interval
            except (OSError,ValueError,KeyError,TypeError,AttributeError,imaplib.IMAP4.error,sqlite3.Error) as exc:
                delay=min(300,max(10,delay*2))
                if args.managed:
                    print("retry",flush=True)
                print(f"连接暂不可用（{type(exc).__name__}），{delay} 秒后重试。请检查凭据、网络及本机服务。",file=sys.stderr)
            time.sleep(delay)
    except KeyboardInterrupt:
        pass
    finally:
        if hasattr(run,"close"):
            run.close()
        b.db.close()
        b.lock.close()


if __name__=="__main__":
    main()

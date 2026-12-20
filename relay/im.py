"""Outbound-only connectors. No polling of Relay's timeline or browser session."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import select
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler

from . import channels, feishu


class Direct(HTTPRedirectHandler):
    def redirect_request(self,*args):
        raise ValueError("不接受连接器重定向。")


def post(url,body,headers=None,timeout=12):
    req=Request(url,json.dumps(body).encode(),{"Content-Type":"application/json",**(headers or {})})
    with build_opener(ProxyHandler({}),Direct()).open(req,timeout=timeout) as r:
        raw=r.read(2_000_001)
        if len(raw)>2_000_000:
            raise ValueError("连接器响应过大。")
        result=json.loads(raw)
        if not isinstance(result,dict):
            raise ValueError("返回格式有变。")
        return result


class Link:
    def __init__(self,home,port,kind,account,owner):
        self.identity=dict(kind=kind,account=account,owner=owner)
        self.url=f"http://127.0.0.1:{port}/api/channel-link"
        self.secret=(home/"channel-token").read_text().strip()
        self.pair=self.call("hello")["pair"]

    def call(self,op,**fields):
        data=dict(self.identity,op=op,at=int(time.time()),nonce=secrets.token_hex(16),**fields)
        if op!="hello":
            data["pair"]=self.pair
        try:
            response=post(self.url,data,{"X-Relay-Signature":channels.sign(self.secret,data)})
        except HTTPError as exc:
            if exc.code==403:
                raise SystemExit("工作区或私聊配对有变。请核对本机 Relay、账号和端口后重新连接。") from None
            raise
        proof=response.pop("signature","")
        if (response.get("nonce")!=data["nonce"] or not isinstance(proof,str)
                or not hmac.compare_digest(proof.encode(),channels.sign(self.secret,response,"response").encode())):
            raise SystemExit("工作区校验失败，已停止连接器。")
        return response["reply"]

    def receive(self,message,created,text):
        if not isinstance(text,str) or len(text)>3800 or not message:
            return False
        try:
            result=self.call("receive",message=str(message),created=created,text=text,
                             chat="private",sender=self.identity["owner"])
        except HTTPError as exc:
            if exc.code not in (400,413):
                raise
            print("一条私聊格式不符，已跳过。请修正后重发。",file=sys.stderr)
            return False
        if result["status"]=="limited":
            raise ValueError("手机消息过于频繁。")
        return result["status"]=="received"

    def deliver(self,provider):
        for _ in range(10):
            if not provider.ready():
                return
            msg=self.call("take")
            if not msg:
                return
            receipt=dict(id=msg["id"],token=msg["token"])
            self.call("confirm",**receipt)
            ok=False
            try:
                key=hashlib.sha256(f'{self.pair}:{msg["id"]}:{msg["token"]}'.encode()).hexdigest()[:32]
                ok=provider.send(msg["text"],key) is True
            finally:
                self.call("ack",accepted=ok,**receipt)
            if not ok:
                raise ValueError("私聊投递结果不确定，未重发。")


class Telegram:
    def __init__(self,account,owner,token):
        if not re.fullmatch(re.escape(account)+r":[A-Za-z0-9_-]{10,}",token):
            raise SystemExit("Telegram Bot Token 与配对的机器人 ID 不符。")
        self.account,self.owner,self.token=account,owner,token
        self.checked=False

    def call(self,method,data):
        result=post("https://api.telegram.org/bot"+self.token+"/"+method,data,timeout=18)
        if result.get("ok") is not True:
            raise ValueError("Telegram 未接受请求。")
        return result["result"]

    def ready(self):
        if not self.checked:
            me=self.call("getMe",{})
            if str(me["id"])!=self.account or me.get("is_bot") is not True:
                raise SystemExit("Telegram 机器人身份不匹配。")
            self.checked=True
        return True

    def poll(self,b,link):
        self.ready()
        offset=b.get("updates")
        updates=self.call("getUpdates",dict(offset=int(offset or 0),limit=30,timeout=3,allowed_updates=["message"]))
        for u in updates:
            m=u.get("message",{})
            chat=m.get("chat",{})
            sender=m.get("from",{})
            if (chat.get("type")=="private" and str(chat.get("id"))==self.owner and
                    str(sender.get("id"))==self.owner and not sender.get("is_bot") and not m.get("forward_origin")):
                link.receive(u["update_id"],m.get("date"),m.get("text"))
            b.set("updates",u["update_id"]+1)

    def send(self,text,key):
        m=self.call("sendMessage",dict(chat_id=self.owner,text=text,link_preview_options=dict(is_disabled=True)))
        return bool(m.get("message_id")) and str(m.get("chat",{}).get("id"))==self.owner


def bot(*args,data=None):
    env={k:os.environ[k] for k in ("PATH","HOME","LANG","TMPDIR") if k in os.environ}
    try:
        p=subprocess.run(["lark-cli",*args,"--as","bot"],env=dict(env,LARK_CLI_NO_PROXY="1"),
                         capture_output=True,timeout=25,input=json.dumps(data).encode() if data else b"")
    except subprocess.TimeoutExpired:
        raise ValueError("飞书机器人超时。") from None
    if p.returncode:
        raise ValueError("请检查飞书机器人事件和发送权限。")
    return p.stdout


class Feishu:
    def __init__(self,account,owner):
        self.account,self.owner=account,owner
        self.stream=None
        self.partial=b""
        self.skip=False

    def close(self):
        proc=self.stream
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            proc.stdout.close()
            self.stream=None
        self.partial=b""
        self.skip=False

    def events(self):
        # Keep one subscription open between batches, including while replying.
        if self.stream is None:
            self.ready()
            env={k:os.environ[k] for k in ("HOME","PATH","LANG","TMPDIR") if k in os.environ}
            self.stream=subprocess.Popen(
                ["lark-cli","event","consume","im.message.receive_v1","--quiet","--as","bot"],
                env=dict(env,LARK_CLI_NO_PROXY="1"),stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        f=self.stream.stdout
        if not select.select([f],[],[],1.5)[0]:
            return
        chunk=os.read(f.fileno(),65536)
        if not chunk:
            self.close()
            raise ValueError("飞书事件连接中断，等待重连。")
        parts=(self.partial+chunk).split(b"\n")
        self.partial=parts.pop()
        for raw in parts:
            if self.skip:
                self.skip=False
            elif raw.strip() and len(raw)<=50000:
                yield raw
        if self.skip or len(self.partial)>50000:
            self.partial=b""
            self.skip=True

    def ready(self):
        if feishu.run("auth","status").get("appId")!=self.account:
            raise SystemExit("飞书应用已变化，请重新核对配对。")
        return True

    def poll(self,b,link):
        events=list(self.events())
        if events:
            self.ready()
        for raw in events:
            try:
                m=json.loads(raw)
                timestamp=int(m["create_time"])//1000
            except (ValueError,TypeError,KeyError):
                continue
            if (m.get("type")=="im.message.receive_v1" and m.get("message_type")=="text"
                    and m.get("chat_type")=="p2p" and m.get("sender_id")==self.owner):
                link.receive(m.get("message_id"),timestamp,m.get("content"))

    def send(self,text,key):
        self.ready()
        body=dict(receive_id=self.owner,msg_type="text",content=json.dumps(dict(text=text),ensure_ascii=False),uuid=key)
        r=json.loads(bot("api","POST","/open-apis/im/v1/messages","--params",'{"receive_id_type":"open_id"}',
                         "--data","-","--format","json",data=body))
        return r.get("ok") is not False and not r.get("code") and bool(r.get("data",r).get("message_id"))


class Weixin:
    """iLink text compatibility trial. Requires an existing supported bot identity."""
    def __init__(self,account,owner,token):
        self.account,self.owner,self.token=account,owner,token
        self.context=None

    def call(self,method,data):
        headers={"AuthorizationType":"ilink_bot_token","Authorization":"Bearer "+self.token,
                 "iLink-App-Id":"bot","iLink-App-ClientVersion":str(0x010000),
                 "X-WECHAT-UIN":base64.b64encode(str(secrets.randbits(32)).encode()).decode()}
        data["base_info"]=dict(channel_version="1.0.0",bot_agent="Relay")
        r=post("https://ilinkai.weixin.qq.com/ilink/bot/"+method,data,headers,timeout=45)
        if r.get("ret")!=0 or r.get("errcode"):
            raise ValueError("微信渠道不可用。")
        return r

    def ready(self):
        return bool(self.context)

    def poll(self,b,link):
        updates=self.call("getupdates",dict(get_updates_buf=b.get("cursor","")))
        for m in updates.get("msgs",[]):
            items=m.get("item_list",[])
            if (m.get("from_user_id")!=self.owner or m.get("to_user_id")!=self.account
                    or m.get("group_id") or m.get("message_type")!=1 or m.get("delete_time_ms")
                    or m.get("message_state")!=2 or len(items)!=1 or items[0].get("type")!=1
                    or not m.get("context_token")):
                continue
            if link.receive(m.get("message_id"),int(m["create_time_ms"])//1000,items[0]["text_item"]["text"]):
                self.context=m["context_token"]
        if updates.get("get_updates_buf"):
            b.set("cursor",updates["get_updates_buf"])

    def send(self,text,key):
        if not self.ready():
            return False
        msg=dict(from_user_id="",to_user_id=self.owner,client_id=key,message_type=2,message_state=2,
                 context_token=self.context,item_list=[dict(type=1,text_item=dict(text=text))])
        return self.call("sendmessage",dict(msg=msg)).get("ret")==0

"""Opt-in, pinned, read-only MCP client. No ambient credentials, roots, prompts or sampling."""
import argparse
import hashlib
import http.client
import json
import os
import re
import select
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from .journal import digest
from .mori import unique_object

PROTOCOL="2025-11-25"
SUPPORTED={PROTOCOL,"2025-06-18","2025-03-26"}
LIMIT=128*1024
TIMEOUT=20


def decode(raw):
    if not raw or len(raw)>LIMIT:
        raise ValueError("MCP 消息为空或过大。")
    try:
        msg=json.loads(raw.decode("utf-8"),object_pairs_hook=unique_object)
        if not isinstance(msg,dict) or msg["jsonrpc"]!="2.0":
            raise ValueError
        return msg
    except (KeyError,RecursionError,ValueError):
        raise ValueError("MCP 协议消息无效。") from None


def file_hash(path):
    path=Path(path)
    if not path.is_file() or path.stat().st_size>64*1024*1024:
        raise ValueError("仅允许经过本机核对的普通可执行文件或 Python 脚本。")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def spec(http=None,script=None,command=None,args=()):
    if sum(bool(x) for x in (http,script,command))!=1:
        raise ValueError("请选择一个 MCP 服务。")
    if http:
        url=urlsplit(http)
        if (url.scheme!="http" or url.hostname!="127.0.0.1" or not url.port or
            url.netloc!=f"127.0.0.1:{url.port}" or url.query or url.fragment or
            not re.fullmatch(r"/[A-Za-z0-9_/-]{0,128}",url.path)):
            raise ValueError("MCP HTTP 仅支持明确登记的本机地址。")
        return dict(transport="http",endpoint=http)
    source=Path(script or command).expanduser().resolve(strict=True)
    if len(args)>8 or any(not isinstance(a,str) or not 0<len(a)<=1024 for a in args):
        raise ValueError("MCP 启动参数无效，不能提供密钥。")
    if script and source.suffix!=".py":
        raise ValueError("请指定 Python 脚本。")
    argv=[sys.executable,"-I","-B",str(source)] if script else [str(source)]
    return dict(transport="stdio",argv=argv+list(args),path=str(source),sha256=file_hash(source))


class Client:
    def __init__(self,settings,check):
        self.settings=settings
        self.check=check
        self.version=PROTOCOL
        self.session=None
        self.worker=None
        self.sequence=0
        self.deadline=time.monotonic()+TIMEOUT
        self.buffer=b""

    def remaining(self):
        self.check()
        interval=self.deadline-time.monotonic()
        if interval<=0:
            raise ValueError("MCP 服务响应超时，已停止。")
        return interval

    def stdio(self,raw,ident):
        p=self.worker
        p.stdin.write(raw+b"\n")
        p.stdin.flush()
        if ident is None:
            return
        for _ in range(18):
            while b"\n" not in self.buffer:
                if select.select([p.stdout],[],[],min(self.remaining(),.15))[0]:
                    data=os.read(p.stdout.fileno(),16384)
                    if not data or len(self.buffer)+len(data)>LIMIT:
                        raise ValueError("MCP 服务断开或响应过大。")
                    self.buffer+=data
            data,self.buffer=self.buffer.split(b"\n",1)
            msg=decode(data)
            if "id" not in msg and "method" in msg:
                continue
            return msg
        raise ValueError("MCP 返回的通知数量过多。")

    def http(self,raw,ident,method):
        endpoint=urlsplit(self.settings["endpoint"])
        conn=http.client.HTTPConnection("127.0.0.1",endpoint.port,timeout=min(self.remaining(),6))
        try:
            headers={"Content-Type":"application/json","Accept":"application/json, text/event-stream"}
            if method!="initialize":
                headers["MCP-Protocol-Version"]=self.version
            if self.session:
                headers["Mcp-Session-Id"]=self.session
            conn.request("POST",endpoint.path,raw,headers)
            r=conn.getresponse()
            if method=="initialize" and r.getheader("Mcp-Session-Id"):
                self.session=r.getheader("Mcp-Session-Id")
                if not re.fullmatch(r"[!-~]{1,256}",self.session):
                    raise ValueError("MCP 会话标识无效。")
            if ident is None and r.status==202:
                return
            if r.status!=200 or ident is None:
                raise ValueError("MCP 服务未接受此请求。")
            mime=r.getheader("Content-Type","").split(";")[0].strip()
            if mime=="application/json":
                return decode(r.read(LIMIT+1))
            if mime=="text/event-stream":
                size=0
                parts=[]
                while size<LIMIT:
                    self.remaining()
                    line=r.readline(LIMIT-size+1)
                    if not line:
                        break
                    size+=len(line)
                    if line.startswith(b"data:"):
                        parts.append(line[5:].strip())
                    elif not line.strip() and parts:
                        msg=decode(b"\n".join(parts))
                        parts=[]
                        if "id" in msg:
                            return msg
            raise ValueError("MCP 未返回有效的 JSON 或事件流。")
        finally:
            conn.close()

    def call(self,method,params=None,notify=False):
        self.remaining()
        msg=dict(jsonrpc="2.0",method=method)
        if not notify:
            self.sequence+=1
            msg["id"]=self.sequence
        if params is not None:
            msg["params"]=params
        raw=json.dumps(msg,ensure_ascii=False,allow_nan=False).encode()
        if len(raw)>8192:
            raise ValueError("MCP 请求过长。")
        reply=self.stdio(raw,msg.get("id")) if self.worker else self.http(raw,msg.get("id"),method)
        self.remaining()
        if notify:
            return
        if (not reply or type(reply.get("id")) is not int or reply["id"]!=self.sequence or
                "error" in reply or "method" in reply or not isinstance(reply.get("result"),dict)):
            raise ValueError("MCP 未返回与本步一致的结果。")
        return reply["result"]

    def discover(self,name):
        init=self.call("initialize",dict(protocolVersion=PROTOCOL,capabilities={},
                       clientInfo={"name":"relay","version":"1.0"}))
        self.version=init.get("protocolVersion")
        info=init.get("serverInfo",{})
        if (self.version not in SUPPORTED or not all(isinstance(info.get(k),str) and info[k] for k in ("name","version"))
                or "tools" not in init.get("capabilities",{})):
            raise ValueError("MCP 协议或工具能力不兼容。")
        self.call("notifications/initialized",notify=True)
        cursor,seen,found=None,set(),[]
        for _ in range(8):
            payload=self.call("tools/list",{"cursor":cursor} if cursor else {})
            items=payload.get("tools")
            if not isinstance(items,list) or len(items)>128:
                raise ValueError("MCP 工具列表无效。")
            found.extend(x for x in items if isinstance(x,dict) and x.get("name")==name)
            cursor=payload.get("nextCursor")
            if not cursor:
                break
            if not isinstance(cursor,str) or len(cursor)>512 or cursor in seen:
                raise ValueError("MCP 工具游标无效。")
            seen.add(cursor)
        else:
            raise ValueError("MCP 工具清单超过读取上限。")
        if len(found)!=1:
            raise ValueError("获准工具缺失或同名。")
        spec=found[0]
        shape=spec.get("inputSchema",{})
        hints=spec.get("annotations",{})
        props=shape.get("properties",{})
        if (shape.get("type")!="object" or not isinstance(props,dict) or
                not isinstance(props.get("query"),dict) or props["query"].get("type")!="string" or
                set(shape.get("required",[]))-{"query"} or hints.get("readOnlyHint") is not True or
                hints.get("destructiveHint") is True):
            raise ValueError("只允许已审核的只读服务，输入须为 query 字符串。")
        return dict(server=info["name"][:80],version=info["version"][:48],tool=name,
                    protocol=self.version,pin=digest([self.version,info,spec]))


@contextmanager
def open_client(config,check):
    c=Client(config,check)
    try:
        with tempfile.TemporaryDirectory(prefix="relay-mcp-") as home:
            if config["transport"]=="stdio":
                if file_hash(config["path"])!=config["sha256"]:
                    raise ValueError("MCP 文件发生改变，请重新核对。")
                check()
                c.worker=subprocess.Popen(config["argv"],cwd=home,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,start_new_session=True,env={"HOME":home,"TMPDIR":home,"PATH":"/usr/bin:/bin"})
            try:
                yield c
            finally:
                p=c.worker
                if p:
                    p.stdin.close()
                    try:
                        p.wait(timeout=.4)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait(timeout=2)
                    p.stdout.close()
    except (OSError,http.client.HTTPException,subprocess.SubprocessError,KeyError,TypeError,AttributeError):
        raise ValueError("MCP 连接中断或响应不兼容，已停止。") from None


def pin(config,name,check=lambda:None):
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}",name):
        raise ValueError("请指定一个工具名。")
    with open_client(config,check) as client:
        return dict(config,**client.discover(name))


def read(config,query,check):
    if not isinstance(query,str) or not 1<=len(query)<=240:
        raise ValueError("MCP 只接收 1 至 240 字的短语。")
    with open_client(config,check) as client:
        current=client.discover(config["tool"])
        if current["pin"]!=config["pin"]:
            raise ValueError("MCP 工具或版本有变，未提交查询。")
        reply=client.call("tools/call",{"name":config["tool"],"arguments":{"query":query}})
        parts=reply.get("content")
        if (reply.get("isError",False) is not False or not isinstance(parts,list) or not parts or
                any(not isinstance(x,dict) or x.get("type")!="text" or not isinstance(x.get("text"),str) for x in parts)):
            raise ValueError("MCP 没有提供可核验的只读文本。")
        body="\n".join(x["text"] for x in parts)
        if not body.strip() or len(body)>8000:
            raise ValueError("MCP 返回内容为空或超过上限。")
        check()
        return body


if __name__=="__main__":
    parser=argparse.ArgumentParser(description="核对并登记一个本机只读 MCP 服务。只执行你已核对的代码。")
    parser.add_argument("--home",type=Path,required=True)
    parser.add_argument("--tool",required=True)
    parser.add_argument("--trust-read-only-server",action="store_true",required=True)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--http")
    group.add_argument("--script")
    group.add_argument("--executable")
    parser.add_argument("--arg",action="append",default=[],help="固定非敏感参数，不接受密钥")
    opts=parser.parse_args()
    os.umask(0o077)
    try:
        config=pin(spec(opts.http,opts.script,opts.executable,opts.arg),opts.tool)
        from .toolbox import register_local
        register_local(opts.home,"mcp",config)
        print("已登记",config["server"],config["version"],config["tool"])
    except (ValueError,OSError) as exc:
        parser.error(str(exc))

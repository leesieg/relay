"""Mori provider boundary. No model credentials cross into the desktop bridge."""
import base64
import binascii
import hmac
import http.client
import json
import secrets
import select
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from . import dsh, mori
from .budget import NoCapacity


@dataclass(frozen=True)
class Provider:
    model: str
    host: str
    path: str
    currency: str
    limit: int    # millionths of billing currency per authorization


PROVIDERS = {
    "deepseek": Provider("deepseek-flash", "api.deepseek.com", "/chat/completions", "CNY", 2_000_000),
    "openai": Provider("gpt-4.1", "api.openai.com", "/v1/chat/completions", "USD", 500_000),
}
MAX_RESPONSE = 512 * 1024
MAX_STEPS = 48
LOCAL = "Qwen3-VL-2B"


_turn=threading.local()


@contextmanager
def turn_transport():
    """Keep a clean HTTPS socket only between adjacent calls in one Pi invocation."""
    prior=getattr(_turn,"sockets",None)
    current=_turn.sockets={}
    try:
        yield
    finally:
        _turn.sockets=prior
        for conn,_ in current.values():
            conn.close()


def transport(provider):
    pool=getattr(_turn,"sockets",None)
    if pool is not None and provider in pool:
        conn,last=pool.pop(provider)
        # Never probe with a billable POST. Discard stale and remotely closed connections.
        try:
            if (time.monotonic()-last<3 and conn.sock is not None and
                    not conn.sock.pending() and not select.select([conn.sock],[],[],0)[0]):
                return conn
        except (OSError,ValueError):
            pass
        conn.close()
    return http.client.HTTPSConnection(provider.host,timeout=32)


def post(provider, key, payload):
    # Fixed HTTPS origins, system trust, no proxy, redirects or retries.
    conn=transport(provider)
    retained=False
    try:
        conn.request("POST", provider.path, payload, headers={
            "Content-Type":"application/json", "Authorization":"Bearer "+key})
        response = conn.getresponse()
        if response.status != 200:
            why = {400:"请求参数不兼容",401:"密钥未通过认证",402:"余额不足",403:"无权访问",
                   404:"模型不可用",429:"达到频率或额度限制"}.get(response.status,"服务未能完成请求")
            raise ValueError(f"云模型 HTTP {response.status}，{why}。未自动重试。")
        raw = response.read(MAX_RESPONSE+1)
        pool=getattr(_turn,"sockets",None)
        if (pool is not None and len(raw)<=MAX_RESPONSE and not response.will_close
                and response.isclosed() and conn.sock is not None):
            pool[provider]=(conn,time.monotonic())
            retained=True
    except (OSError,http.client.HTTPException):
        raise ValueError("连接云模型失败或超时。请检查网络，未自动切换模型。") from None
    finally:
        if not retained:
            conn.close()
    if len(raw)>MAX_RESPONSE:
        raise ValueError("云模型回复过长。")
    try:
        return json.loads(raw)
    except (ValueError,RecursionError):
        raise ValueError("云模型未返回可用数据。") from None


def turn_messages(messages, visual):
    clean = []
    for msg in messages:
        if msg["role"]=="system" and not visual:
            msg = dict(msg,content=msg["content"]+
                "\n本页仅允许文字上云。电脑工具成功后，真实内容保存在本机，本机负责向用户显示或填入结果。"
                "回执中的本机引用有效，不需要知道数值。禁止为取得已完成的结果再次读取或计算。"
                "跨应用记录时，使用 edit_document，source 为 result，goal 用“结果”代指真实内容并保留原文要求。"
                "只可调用本步工具列表内的函数，若用户要求均已完成，直接结束。")
        if msg["role"]=="tool" and msg["name"] not in ("calculate","delegate_agent"):
            original = json.loads(msg["content"])
            desktop = msg["name"] in ("use_calculator","inspect_calculator","guide","edit_document","read_document")
            result = original.get("result") if visual and desktop else (
                "已核验成功。如本轮仍需写入，可用 source=result 引用本机结果，无需读取或推算。"
                if original["ok"] else "未完成，该操作不可重试。")
            msg = dict(msg,content=json.dumps({"ok":original["ok"],"result":result},ensure_ascii=False))
        clean.append(msg)
    return clean


def structured(messages, shape):
    """Planner uses the same flat string schema for local and remote inference."""
    if not isinstance(shape,dict) or shape.get("type")!="object":
        raise ValueError("规划格式无效。")
    fields = shape.get("properties")
    if (not isinstance(fields,dict) or not fields or len(fields)>6 or
            any(not isinstance(rule,dict) or rule.get("type")!="string" for rule in fields.values())):
        raise ValueError("规划字段无效。")
    prompt = "只返回单个符合以下 JSON Schema 的 JSON 对象。保留原文，不添加解释。\n"+json.dumps(shape,ensure_ascii=False)
    return [dict(role="system",content=prompt)]+messages


def check_object(content, shape):
    import re
    try:
        obj = json.loads(content,object_pairs_hook=mori.unique_object)
        fields = shape["properties"]
        if not isinstance(obj,dict) or set(obj)!=set(fields):
            raise ValueError
        for k, value in obj.items():
            rule = fields[k]
            if (not isinstance(value,str) or len(value)>5000 or "\0" in value or
                    "enum" in rule and value not in rule["enum"] or
                    "pattern" in rule and (rule["pattern"]!=r"^C?[0-9.+*/%-]+=$" or
                                            not re.fullmatch(r"C?[0-9.+*/%-]+=",value))):
                raise ValueError
    except (ValueError,RecursionError,TypeError):
        raise ValueError("云端规划的参数未通过本机校验。") from None


@dataclass
class Access:
    page: str
    provider: Provider
    visual: bool
    key: str = field(repr=False)
    until: float
    version: str = field(default_factory=lambda:secrets.token_hex(12))
    lock: object = field(default_factory=threading.Lock,repr=False)
    charged: int = 0
    requests: int = 0
    ceiling: Optional[int] = None
    budget: object = field(default=None,repr=False)
    charges: object = field(default_factory=threading.local,repr=False)
    background: tuple = field(default_factory=tuple,repr=False)
    backup_target: Optional[str] = field(default=None,repr=False)

    def close(self):
        with self.lock:
            self.key = ""
            self.until = 0

    def live(self):
        return bool(self.key) and self.until>time.monotonic()

    def reserve(self, hold, meter, images=0):
        with self.lock:
            if not self.live():
                raise ValueError("云端授权已结束。")
            ceiling = min(self.provider.limit,self.ceiling) if self.ceiling is not None else self.provider.limit
            if self.requests>=MAX_STEPS or self.charged+hold>ceiling:
                raise NoCapacity("本页云端调用达到预算上限，未继续请求。")
            if self.budget is not None:
                if self.provider != PROVIDERS["deepseek"]:
                    raise ValueError("此计费范围仅允许 DeepSeek。")
                self.charges.ref = self.budget.reserve(hold)
            self.charged += hold
            self.requests += 1
            key = self.key
            meter["requests"] += 1
            meter["images"] += images
        return key

    def settle(self, hold, meter, inp, out):
        if any(type(v) is not int or v<0 for v in (inp,out)) or not inp:
            raise TypeError
        cost = inp*2+out*8
        if self.budget is not None:
            self.budget.settle(self.charges.ref,inp,out)
        with self.lock:
            self.charged += cost-hold
            meter["input"] += inp
            meter["output"] += out
            meter["estimate"] += cost

    def complete(self, messages, limit, meter, check, *, tools=None, shape=None, json_mode=False, images=0):
        p = self.provider
        if shape is not None:
            messages = structured(messages,shape)
        body = dict(model=p.model,messages=messages,temperature=0,stream=False)
        if p==PROVIDERS["deepseek"]:
            body.update(max_tokens=limit,thinking={"type":"disabled"})
        else:
            body.update(max_completion_tokens=limit,store=False)
            if tools:
                body["parallel_tool_calls"] = False
        if tools:
            body.update(tools=tools,tool_choice="auto")
        if shape is not None or json_mode:
            body["response_format"] = {"type":"json_object"}
        raw = json.dumps(body,ensure_ascii=False,separators=(",",":")).encode()
        # Upper estimate uses UTF-8 bytes for text, reserves extra for framing
        # and a capped frame. Prices are the non-cached / peak rates (2026-12).
        text_bytes = len(raw) - sum(len(part["image_url"]["url"]) for msg in messages
            if isinstance(msg["content"],list) for part in msg["content"] if part["type"]=="image_url")
        units = text_bytes + images*8192
        if len(raw)>3_000_000 or text_bytes>96_000:
            raise ValueError("待发送内容超过本次云服务上限。")
        hold = 2*(units+2048) + 8*limit
        check()
        key = self.reserve(hold, meter, images)
        data = post(p,key,raw)
        try:
            usage = data["usage"]
            inp,out = usage["prompt_tokens"],usage["completion_tokens"]
            # A cancelled task cannot use the answer, but verified charges still count.
            self.settle(hold, meter, inp, out)
            check()
            choice = data["choices"][0]
            msg = choice["message"]
            if not isinstance(msg,dict) or msg.get("role")!="assistant":
                raise TypeError
            if tools and msg.get("tool_calls") and choice["finish_reason"] in ("stop","tool_calls"):
                return dict(role="assistant",tool_calls=msg["tool_calls"])
            content = msg["content"]
            if (choice["finish_reason"]!="stop" or not isinstance(content,str) or
                    not content.strip() or msg.get("tool_calls")):
                raise TypeError
            if shape is not None:
                check_object(content,shape)
            return dict(role="assistant",content=content.strip())
        except (KeyError,IndexError,TypeError):
            raise ValueError("云端回复或用量不完整，已停止，未重试。") from None

    def think(self, request, meter, check):
        if request["lane"]=="mori":
            msg = self.complete(turn_messages(request["messages"],self.visual),768,meter,check,
                                tools=request["tools"])
            return dict(ok=True,message=msg)
        msg = self.complete([dict(role="user",content=request["prompt"])],1200,meter,check)
        return dict(ok=True,body=msg["content"])

    def desktop(self, body, meter, check):
        if not self.visual:
            raise ValueError("未允许上传桌面数据。")
        messages, images = [], 0
        source = body.get("messages")
        if not isinstance(source,list) or not 1<=len(source)<=2:
            raise ValueError("桌面请求无效。")
        for item in source:
            role, parts = item["role"], item["content"]
            if role=="system" and isinstance(parts,str) and not messages:
                messages.append(dict(role=role,content=parts))
                continue
            if role!="user" or not isinstance(parts,list) or len(parts)>2:
                raise ValueError("不支持该桌面数据类型。")
            safe = []
            for part in parts:
                if part["type"]=="text" and isinstance(part["text"],str):
                    safe.append(dict(type="text",text=part["text"]))
                elif part["type"]=="image_url" and not images:
                    url = part["image_url"]["url"]
                    prefix = "data:image/jpeg;base64,"
                    if not isinstance(url,str) or not url.startswith(prefix):
                        raise ValueError("仅接受单帧内联 JPEG。")
                    frame = base64.b64decode(url[len(prefix):],validate=True)
                    if not frame.startswith(b"\xff\xd8") or not frame.endswith(b"\xff\xd9"):
                        raise ValueError("帧格式错误。")
                    safe.append(dict(type="image_url",image_url=dict(url=url)))
                    images = 1
                else:
                    raise ValueError("多余的图片或不支持的数据类型。")
            messages.append(dict(role=role,content=safe))
        response = body.get("response_format",{})
        shape = response.get("json_schema",{}).get("schema")
        if response.get("type")=="json_schema" and not shape:
            raise ValueError("无效的规划格式。")
        # Parameter extraction may use text. Action selection and completion
        # must actually inspect a frame, even after a successful prior step.
        fields = shape.get("properties") if isinstance(shape,dict) else None
        plan = isinstance(fields,dict) and "action" in fields
        verify = isinstance(fields,dict) and "complete" in fields
        if (plan or verify) and not images:
            raise ValueError("缺少本步目标窗口画面，已停止视觉规划。")
        limit = body["max_tokens"]
        if type(limit) is not int or not 1<=limit<=600:
            raise ValueError("桌面请求超出生成上限。")
        msg = self.complete(messages,limit,meter,check,shape=shape,images=images,
                            json_mode=response.get("type")=="json_object")
        if plan:
            meter["visualPlans"] += 1
        if verify:
            meter["visualChecks"] += 1
        return dict(choices=[dict(message=msg,finish_reason="stop")])


def meter(access):
    return dict(model=access.provider.model if access else LOCAL,
                visualModel=access.provider.model if access and access.visual else LOCAL,
                currency=access.provider.currency if access else None,
                requests=0,images=0,input=0,output=0,estimate=0,elapsedMs=0,
                visualPlans=0,visualChecks=0,desktopMs=0,firstActionMs=None)


class Gateway:
    def __init__(self, saved_home=None, *, ceiling=None, prefer_deepseek=False, budget=None):
        self.budget = budget
        self.prefer_deepseek = prefer_deepseek
        self.saved_home = saved_home
        self.ceiling = ceiling
        self.access = {}

    def current(self,page):
        access = self.access.get(page)
        if access and not access.live():
            access.close()
            del self.access[page]
            return None
        return access

    def describe(self,page):
        grant = self.current(page)
        saved = bool(self.saved_home and (self.saved_home/"dsh-api.key").is_file())
        return dict(version=grant.version if grant else "local", saved=saved,
                    primary=PROVIDERS["deepseek"].model if self.prefer_deepseek and saved else LOCAL,
                    model=grant.provider.model if grant else LOCAL,
                    background=[dict(kind=k,ref=i,revision=v) for k,i,v in grant.background] if grant else [],
                    fallback=bool(grant and grant.backup_target),
                    visual=bool(grant and grant.visual), requests=grant.requests if grant else 0,
                    estimate=grant.charged if grant else 0,
                    currency=grant.provider.currency if grant else None)

    def configure(self,page,data,idle):
        old = self.current(page)
        if not page or data.get("version")!=(old.version if old else "local"):
            raise ValueError("模型授权状态已变化，请刷新后重试。")
        provider = data.get("provider")
        if provider=="local" and set(data)=={"provider","version"}:
            new = None
        else:
            if (not isinstance(provider,str) or provider not in PROVIDERS or data.get("text") is not True or
                    type(data.get("visual")) is not bool or
                    set(data)!={"version","provider","source","key","text","visual"}):
                raise ValueError("请选择模型并确认本页数据范围。")
            if data["source"]=="saved" and self.saved_home and provider=="deepseek" and data["key"]=="":
                config = dsh.Config(self.saved_home)
                if config.custom_endpoint or not config.saved:
                    raise ValueError("本机 Relay 没有可用于官方接口的有效凭据。")
                key = config.saved
            elif data["source"]=="temporary":
                try:
                    key = dsh.valid_key(data["key"])
                except ValueError:
                    raise ValueError("请填写该服务商的有效 API Key。") from None
            else:
                raise ValueError("凭据来源与模型供应商不匹配。")
            new = Access(page,PROVIDERS[provider],data["visual"],key,time.monotonic()+idle,ceiling=self.ceiling,budget=self.budget)
        if old:
            old.close()
            self.access.pop(page,None)
        if new:
            self.access[page] = new
        return old


@contextmanager
def desktop_proxy(access, meter, check):
    """One temporary, authenticated loopback endpoint per authorized tool.
    Every model request rechecks both grants and the ticket, including retries.
    """
    token = secrets.token_hex(32)
    closed = threading.Event()
    errors = []

    def valid():
        if closed.is_set():
            raise ValueError("桌面调用已结束。")
        check()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def do_POST(self):
            if (self.path!="/v1/chat/completions" or self.headers.get("Origin") or
                    not hmac.compare_digest(self.headers.get("Authorization","").encode(),
                                            ("Bearer "+token).encode())):
                return self.send_error(403)
            try:
                valid()
                self.connection.settimeout(5)
                size = int(self.headers.get("Content-Length","0"))
                if not 0<size<=3_000_000:
                    raise ValueError
                data = json.loads(self.rfile.read(size))
                response = access.desktop(data,meter,valid)
                payload = json.dumps(response,ensure_ascii=False).encode()
            except (ValueError,TypeError,AttributeError,KeyError,OSError,RecursionError,binascii.Error) as exc:
                errors.append(str(exc) if type(exc) is ValueError else "")
                self.send_error(400)
                return
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as http:
        thread = threading.Thread(target=http.serve_forever,args=(0.05,),daemon=True)
        thread.start()
        try:
            yield dict(llm=f"http://127.0.0.1:{http.server_port}",token=token,model=access.provider.model)
        except ValueError:
            if errors:
                raise ValueError(errors[0] or "桌面数据未通过云模型网关校验。") from None
            raise
        finally:
            closed.set()
            http.shutdown()
            thread.join(timeout=1)
    if errors:
        raise ValueError(errors[0] or "桌面数据未通过云模型网关校验。")

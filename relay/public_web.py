"""Bounded HTTPS reads with a pinned public address. No cookies, credentials, proxies or redirects."""
import http.client
from html.parser import HTMLParser
import ipaddress
import json
import re
import socket
import ssl
from urllib.parse import urlencode, urlsplit

from .continuity import SECRET

LIMIT=256*1024


class Extract(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden=0
        self.parts=[]

    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","template","svg","noscript"):
            self.hidden+=1

    def handle_endtag(self,tag):
        if tag in ("script","style","template","svg","noscript"):
            self.hidden=max(0,self.hidden-1)

    def handle_data(self,text):
        if not self.hidden:
            self.parts.append(text.strip())


def address(url):
    if (not isinstance(url,str) or len(url)>1500 or any(ord(ch)<=32 for ch in url)
            or not url.isascii() or "\\" in url or SECRET.search(url)):
        raise ValueError("仅允许不含凭据的公开 HTTPS 地址。")
    parts=urlsplit(url)
    host=parts.hostname or ""
    if (parts.scheme!="https" or parts.netloc.lower()!=host or parts.fragment or
            not re.fullmatch(r"(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}",host) or
            host.endswith((".local",".internal",".localhost",".home",".lan"))):
        raise ValueError("只允许具有公开域名和默认端口的 HTTPS 页面。")
    return host,(parts.path or "/")+("?"+parts.query if parts.query else "")


def proposal(name,args,task):
    term=args.get("query") if name=="search_web" else args.get("url")
    if not term or term not in task or SECRET.search(term) or SECRET.search(task):
        raise ValueError("检索内容必须是本条非敏感原文的一部分。")
    if name=="search_web":
        if len(term)>96 or not re.fullmatch(r"[\w \u3400-\u9fff·-]+",term):
            raise ValueError("仅支持简短的公开检索词。")
        url="https://zh.wikipedia.org/w/api.php?"+urlencode(dict(action="opensearch",search=term,limit=4,format="json"))
    else:
        url=term
    address(url)
    return url


def resolve(host):
    entries=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    if not entries:
        raise ValueError("未找到公开服务地址。")
    for family,_,_,_,entry in entries:
        ip=ipaddress.ip_address(entry[0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_link_local or
                ip.version==6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or
                  ip in ipaddress.ip_network("64:ff9b::/96"))):
            raise ValueError("服务解析到内网或保留地址，已阻止。")
    return entries[0][4][0]


class PublicHTTPS(http.client.HTTPSConnection):
    def __init__(self,host,ip):
        super().__init__(host,timeout=8,context=ssl.create_default_context())
        self.ip=ip

    def connect(self):
        sock=socket.create_connection((self.ip,443),timeout=8)
        try:
            self.sock=self._context.wrap_socket(sock,server_hostname=self.host)
        except Exception:
            sock.close()
            raise


def read(name,url,check):
    host,path=address(url)
    try:
        conn=PublicHTTPS(host,resolve(host))
        try:
            check()
            conn.request("GET",path,headers={"User-Agent":"RelayPersonalAssistant/1.0 (read-only; local desktop)",
                                            "Accept":"text/html,text/plain,application/json","Accept-Encoding":"identity"})
            resp=conn.getresponse()
            if resp.status!=200 or resp.getheader("Content-Encoding","identity")!="identity":
                raise ValueError("站点不可用、要求跳转或需要登录。")
            mime=resp.getheader("Content-Type","").split(";")[0].strip()
            if mime not in ("text/html","text/plain","application/json"):
                raise ValueError("不支持此网页格式。")
            raw=resp.read(LIMIT+1)
            if len(raw)>LIMIT:
                raise ValueError("网页超过 256 KB 上限。")
            check()
        finally:
            conn.close()
        body=raw.decode("utf-8","replace")
        if name=="search_web":
            data=json.loads(body)
            lines=[str(t)[:120]+" · "+str(link) for t,link in zip(data[1],data[3])
                   if address(link)[0]=="zh.wikipedia.org"]
            body="\n".join(lines[:4])
        elif mime=="text/html":
            parser=Extract()
            parser.feed(body)
            body=" ".join(" ".join(parser.parts).split())
    except (OSError,http.client.HTTPException,KeyError,IndexError,TypeError,RecursionError,json.JSONDecodeError):
        raise ValueError("公开来源没有返回可验证的正文，未重试。") from None
    if not body.strip():
        raise ValueError("未取得可用正文。")
    return url+"\n"+body.strip()[:2800]

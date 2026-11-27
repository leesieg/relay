"""Typed external actions. Only the exact, reviewed payload can reach a channel."""
import json
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def field(d, key, limit, multiline=False):
    v = d.get(key)
    if not isinstance(v, str) or not v.strip() or len(v) > limit or (not multiline and any(ord(c)<32 for c in v)):
        raise ValueError("字段为空、过长，或包含不允许的换行。")
    return v.strip()


def prepare(data):
    kind = data.get("kind")
    if kind == "email":
        to = field(data, "to", 254)
        if not re.fullmatch(r"[A-Za-z0-9_.+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}", to):
            raise ValueError("请输入一个完整的收件地址。")
        sender = os.getenv("RELAY_SMTP_FROM")
        if not all(os.getenv(k) for k in ("RELAY_SMTP_HOST","RELAY_SMTP_USER","RELAY_SMTP_PASSWORD","RELAY_SMTP_FROM")):
            raise ValueError("尚未配置发信账户。请按运行手册设置 RELAY_SMTP_*；邮件没有发出。")
        payload = {"kind":kind, "from":sender, "to":to, "subject":field(data,"title",200),
                   "body":field(data,"body",16000,True), "server":os.environ["RELAY_SMTP_HOST"]}
        return "发邮件给 "+to, payload
    if kind == "pull_request":
        repo = os.getenv("RELAY_GITHUB_REPO","")
        if not os.getenv("RELAY_GITHUB_TOKEN") or not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+",repo):
            raise ValueError("尚未配置代码仓库。请设置 RELAY_GITHUB_REPO、RELAY_GITHUB_TOKEN；没有创建 PR。")
        head, base = field(data,"head",180), field(data,"base",180)
        if head==base:
            raise ValueError("来源分支和目标分支不能相同。")
        payload = {"kind":kind, "repo":repo,"head":head,"base":base,"draft":True,
                   "title":field(data,"title",200),"body":field(data,"body",16000,True)}
        return f"在 {repo} 创建草稿 PR",payload
    raise ValueError("不支持这个对外动作。")


def display(p):
    if p["kind"]=="email":
        return f"发件人：{p['from']}\n收件人：{p['to']}\n服务器：{p['server']}\n主题：{p['subject']}\n\n{p['body']}"
    return f"仓库：{p['repo']}\n来源：{p['head']}\n目标：{p['base']}\n只创建草稿 PR，不合并。\n标题：{p['title']}\n\n{p['body']}"


def perform(raw):
    p=json.loads(raw)
    if p["kind"]=="email":
        if (p["from"],p["server"])!=(os.getenv("RELAY_SMTP_FROM"),os.getenv("RELAY_SMTP_HOST")):
            raise ValueError("发件账户已变化，未执行。请重新创建审批。")
        msg=EmailMessage()
        msg["From"],msg["To"],msg["Subject"]=p["from"],p["to"],p["subject"]
        msg.set_content(p["body"])
        try:
            with smtplib.SMTP_SSL(p["server"], int(os.getenv("RELAY_SMTP_PORT","465")), timeout=30,context=ssl.create_default_context()) as smtp:
                smtp.login(os.environ["RELAY_SMTP_USER"],os.environ["RELAY_SMTP_PASSWORD"])
                smtp.send_message(msg,from_addr=p["from"],to_addrs=[p["to"]])
        except (OSError, smtplib.SMTPException, KeyError):
            raise ValueError("未取得可靠的邮件提交回执。先检查发件账户；不会自动重发。") from None
        return f"邮件服务器已接受「{p['subject']}」，收件人 {p['to']}。这不是对方已收到或已读的回执。"
    if p["kind"]!="pull_request" or p["repo"]!=os.getenv("RELAY_GITHUB_REPO"):
        raise ValueError("动作或授权仓库已变化，未执行。")
    req=Request(f"https://api.github.com/repos/{p['repo']}/pulls",
                json.dumps({k:p[k] for k in ("head","base","title","body","draft")}).encode(),
                {"Authorization":"Bearer "+os.getenv("RELAY_GITHUB_TOKEN",""),"Content-Type":"application/json",
                 "Accept":"application/vnd.github+json","User-Agent":"Relay-local"})
    try:
        with urlopen(req,timeout=30) as res:
            reply=json.loads(res.read(1_000_000))
        return "已创建草稿 PR，未合并："+reply["html_url"]
    except HTTPError as exc:
        raise ValueError(f"GitHub 返回 HTTP {exc.code}。请检查权限、分支和已有 PR，不会自动重试。") from None
    except (OSError,ValueError,KeyError):
        raise ValueError("未取得可靠的创建回执。先检查仓库中的 PR；不会自动重试。") from None

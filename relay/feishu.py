"""Fixed, read-only Feishu operations. CLI owns credentials, never expose raw errors."""
import hashlib
import html
import json
import os
import re
import subprocess
from datetime import datetime, timedelta

APPS = {"calendar": "飞书日历", "docs": "飞书文档", "im": "飞书消息", "mail": "飞书邮箱"}
SCOPES = {"calendar": "calendar:calendar.event:read", "docs": "search:docs:read",
          "im": "search:message", "mail": "mail:user_mailbox:readonly"}
NO_MAIL = "此飞书身份没有可用的主邮箱。请开通飞书邮箱，或使用通用邮件。"


def run(*args):
    env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "TMPDIR") if k in os.environ}
    env["LARK_CLI_NO_PROXY"] = "1"
    try:
        p = subprocess.run(["lark-cli", *args], capture_output=True, env=env, timeout=25,
                           stdin=subprocess.DEVNULL)
        result = json.loads(p.stdout or p.stderr)
    except (ValueError, OSError, subprocess.SubprocessError):
        raise ValueError("无法连接飞书 CLI。请检查安装、网络和本机登录。") from None
    if not isinstance(result, dict):
        raise ValueError("飞书返回格式改变，未更新。")
    if p.returncode or result.get("ok") is False or result.get("code"):
        error = result.get("error") or result
        if "15180001" in str(error):
            raise ValueError(NO_MAIL)
        code = error.get("code") if isinstance(error, dict) else None
        raise ValueError("飞书读取失败，请检查账号、只读权限和网络。" + (f" ({code})" if type(code) is int else ""))
    return result


def account(app):
    status = run("auth", "status")
    user = status.get("identities", {}).get("user", {})
    if not user.get("available") or not user.get("openId"):
        raise ValueError("请在本机使用 lark-cli auth login 完成飞书登录。")
    if SCOPES[app] not in user.get("scope", "").split():
        raise ValueError("当前账号缺少只读权限 " + SCOPES[app])
    key = hashlib.sha256((str(status.get("appId")) + user["openId"]).encode()).hexdigest()
    return key, user.get("userName") or "飞书用户"


def check_mail():
    data = run("mail", "user_mailboxes", "profile", "--params", '{"user_mailbox_id":"me"}', "--as", "user")["data"]
    if not data.get("primary_email_address"):
        raise ValueError(NO_MAIL)


def clean(s):
    return html.unescape(re.sub("<[^>]*>", "", str(s or ""))).strip()


def stamp(v):
    if isinstance(v, dict):
        v = v.get("timestamp") or v.get("date")
    if str(v).isdigit():
        n = int(v)
        return n // 1000 if n >= 10**12 else n
    if not v:
        return 0
    try:
        return int(datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp())
    except ValueError:
        return 0


def agenda(now, days=1, *, future_only=False):
    start = datetime.fromtimestamp(now)
    if not future_only:
        start=start.replace(hour=0, minute=0, second=0, microsecond=0)
    data = run("calendar", "+agenda", "--start", start.astimezone().isoformat(),
               "--end", (start + timedelta(days=days)).astimezone().isoformat(),
               "--format", "json", "--as", "user")["data"]
    rows = data if isinstance(data, list) else data.get("events", data.get("items"))
    if not isinstance(rows, list):
        raise ValueError("未能识别日历格式。")
    events = []
    for row in rows:
        if row.get("status") in ("cancelled", "canceled") or row.get("is_cancelled"):
            continue
        a, b = stamp(row.get("start_time") or row.get("start")), stamp(row.get("end_time") or row.get("end"))
        if not a or b <= a:
            raise ValueError("未能核对日历时间，不使用旧结果。")
        uid = row.get("event_id") or row.get("eventId") or row.get("id")
        event = dict(title=clean(row.get("summary") or row.get("title")) or "忙碌", start=a, end=b)
        if isinstance(uid,str) and uid.strip():
            event["uid"] = uid
        when = row.get("start_time") or row.get("start")
        if row.get("is_all_day") or (isinstance(when,dict) and when.get("date") and not when.get("timestamp")):
            event["allDay"] = True
        events.append(event)
    return sorted(events, key=lambda x: x["start"])


class SearchPage(list):
    def __init__(self,rows,*,cursor=None,incomplete=False):
        super().__init__(rows)
        self.cursor=cursor
        self.incomplete=incomplete


def search(app, query, now, size=8, *, groups_only=False,cursor=None):
    if app == "calendar":
        return [dict(title=e["title"], time=e["start"], content="至 " + datetime.fromtimestamp(e["end"]).strftime("%m-%d %H:%M"))
                for e in agenda(now) if query in e["title"]][:size]
    if app == "mail":
        opts = ["--query", query] if query else ["--filter", '{"folder":"INBOX"}']
        data = run("mail", "+triage", "--max", str(size), "--format", "json", "--as", "user", *opts)["data"]
        rows = data if isinstance(data, list) else data.get("messages", data.get("items", []))
        return SearchPage([dict(title=clean(m.get("subject")) or "无主题", token=m["message_id"],
                     time=stamp(m.get("date") or m.get("internal_date"))) for m in rows],incomplete=len(rows)>=size)
    if not query:
        raise ValueError("输入关键词，只查与这件事有关的资料。")
    if app == "docs":
        data = run("api", "POST", "/open-apis/search/v2/doc_wiki/search", "--data",
                   json.dumps(dict(query=query, page_size=size, doc_filter={}, wiki_filter={})), "--as", "user")["data"]
        return [dict(title=clean(d.get("title_highlighted")) or "未命名文档", token=m["token"],
                     time=stamp(m.get("update_time")), owner=clean(m.get("owner_name")))
                for d in data.get("res_units", []) if (m := d.get("result_meta")) and m.get("token")]
    if app != "im":
        raise ValueError("未知的应用。")
    params = dict(query=query)
    if groups_only:
        params["filter"] = {"chat_type":"group"}
    params_page=dict(page_size=size)
    if cursor:
        params_page["page_token"]=cursor
    data = run("api", "POST", "/open-apis/im/v1/messages/search", "--params", json.dumps(params_page),
               "--data", json.dumps(params), "--as", "user")["data"]
    items=data.get("items",[])
    if not isinstance(items,list):
        raise ValueError("无法核验消息分页。")
    selected=[dict(title=clean(item.get("display_info"))[:110] or "消息",
                 time=stamp(meta.get("update_time") or meta.get("create_time")),
                 withdrawn=bool(meta.get("deleted") or item.get("deleted") or meta.get("recalled")),
                 version=meta.get("update_time"),
                 token=meta.get("message_id") or item["id"]) for item in data.get("items", [])
            if (meta := item.get("meta_data")) and (not groups_only or
                meta.get("is_p2p_chat") is False and meta.get("chat_id"))]
    more=data.get("has_more")
    token=data.get("page_token") or data.get("next_page_token")
    return SearchPage(selected,cursor=token if more is not False else None,
                      incomplete=bool(not token and (more or more is None and len(items)>=size)))


def read(app, row):
    if app == "calendar":
        return row["content"]
    token = row["token"]
    if not re.fullmatch(r"[\w.+=-]{1,512}", token):
        raise ValueError("无效的资料编号。")
    if app == "docs":
        data = run("docs", "+fetch", "--doc", token, "--format", "json", "--as", "user")["data"]
        body = data.get("markdown") or data.get("content")
    elif app == "im":
        data = run("api", "GET", "/open-apis/im/v1/messages/" + token, "--as", "user")["data"]
        item = next(iter(data.get("items", [])), {})
        body = item.get("body", {}).get("content")
    elif app == "mail":
        data = run("mail", "+message", "--message-id", token, "--html=false", "--as", "user")["data"]
        body = data.get("plain_text") or data.get("body") or data.get("text")
    else:
        raise ValueError("不支持的资料。")
    if not body:
        raise ValueError("未取得可读正文，请改为粘贴文字。")
    return body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)


# Search hits are hints. Revalidate the selected message and follow exactly
# one docx reference through the fixed API host, never through the quoted URL.
DOC_LINK = re.compile(r"(?<![a-z0-9/:?=&])https://(?:[a-z0-9-]+\.)+(?:feishu\.cn|larksuite\.com)"
                      r"/docx/([a-z0-9]{10,80})(?![a-z0-9_/-])(?:\?[^\s<>，。]*)?", re.I)


def group_documents(query, *, limit=5):
    if type(limit) is not int or not 1<=limit<=5:
        raise ValueError("消息条数无效。")
    params = dict(query=query or "feishu.cn/docx/",
                  filter=dict(chat_type="group", include_attachment_types=["link"], sender_type="user"))
    data = run("api", "POST", "/open-apis/im/v1/messages/search", "--params", json.dumps({"page_size":limit},separators=(",",":")),
               "--data", json.dumps(params), "--as", "user")["data"]
    rows = []
    for item in data.get("items", []):
        meta = item.get("meta_data") or {}
        if (meta.get("is_p2p_chat") is not False or not meta.get("chat_id")
                or str(meta.get("type")).upper() != "TEXT"):
            continue
        title = clean(item.get("display_info"))
        if title.lower().count("/docx/") != 1:
            continue
        rows.append(dict(title=re.sub(r"\S*/docx/\S+", "《所引文档》", title)[:110],
                         time=stamp(meta.get("create_time")), chat=meta["chat_id"],
                         token=meta.get("message_id") or item["id"]))
    return rows[:limit]


def group_reference(row):
    mid = row["token"]
    if not re.fullmatch(r"om_[\w-]+", mid):
        raise ValueError("消息编号无效。")
    data = run("api", "GET", "/open-apis/im/v1/messages/" + mid, "--as", "user")["data"]
    item = next(iter(data.get("items", [])), {})
    if (item.get("message_id") != mid or not row.get("chat") or item.get("chat_id") != row["chat"]
            or item.get("chat_type") == "p2p" or item.get("deleted") or item.get("msg_type") != "text"):
        raise ValueError("无法确认原群消息，未读取文档。")
    try:
        message = json.loads(item["body"]["content"])["text"]
    except (ValueError, KeyError, TypeError):
        raise ValueError("无法识别群消息正文。") from None
    matches = set(DOC_LINK.findall(message))
    if len(matches) != 1:
        raise ValueError("这条群消息没有唯一的飞书 docx 链接，请重新选择。")
    return DOC_LINK.sub("《所引文档》", message), matches.pop()


def referenced_document(token):
    if not re.fullmatch(r"[a-zA-Z0-9]{10,80}", token):
        raise ValueError("无效的文档编号。")
    path = "/open-apis/docx/v1/documents/" + token
    data = run("api", "GET", path + "/raw_content", "--as", "user")["data"]
    body = data.get("content", "")
    if not isinstance(body, str) or not body.strip():
        raise ValueError("所引文档没有可读取的文字。")
    title = next(line.strip() for line in body.splitlines() if line.strip())
    return title[:72], body

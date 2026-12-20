"""Opt-in single-window bridge. The ordinary Relay server never enables capture."""
import hmac
import re
import secrets
import threading
import time
from types import SimpleNamespace

from . import brief
from .engine import Engine, text
from .server import Handler


class DesktopEngine(Engine):
    members = {**Engine.members, "freefall": "窗口助手"}
    setup = {**Engine.setup, "freefall": "仅查看所选白名单窗口，不会代你点击或输入。"}

    def __init__(self, home, bridge, *, idle=900, calculator_only=False, isolated=False, clock=time.time):
        self.bridge = bridge
        self.idle = idle
        self.isolated = isolated
        self.calculator_only = calculator_only
        self.client = threading.local()
        self.camera = threading.Lock()
        self.grant = None
        self.jobs = {}
        self.markers = {}
        self.options = {}
        self.sources = {}
        self.screen_grants = {}
        self.once = {}
        super().__init__(home, clock, in_memory=isolated)

    def available(self, agent):
        if agent == "freefall":
            return getattr(self.bridge,"desktop",True) is not False
        if agent == "local" and self.bridge.local_target:
            return not self.calculator_only
        return not self.isolated and super().available(agent)

    def target(self, agent):
        if agent == "freefall":
            return self.bridge.screen_target
        if agent == "local" and self.bridge.local_target:
            return self.bridge.local_target
        return super().target(agent)

    def list_windows(self):
        page = getattr(self.client, "page", None)
        with self.lock:
            if not self.available("freefall") or not page or self.calculator_only or "freefall" in self.get("disabled"):
                raise ValueError("窗口助手不可用，请在团队中启用。")
            epoch = self.grant.id if self.grant else 0
        listing = self.bridge.windows()
        options = {secrets.token_urlsafe(24): w for w in listing["items"]}
        with self.lock:
            now = time.monotonic()
            self.options = {k: v for k,v in self.options.items() if now < v.until}
            if len(self.options) >= 32:
                self.options.pop(next(iter(self.options)))
            self.options[page] = SimpleNamespace(items=options, until=now+90, epoch=epoch,
                                                 target=self.target("freefall"))
        return dict(apps=listing["apps"], items=[dict(token=k, app=w["name"], title=w["title"],
                    number=w["id"][0]) for k,w in options.items()])

    def permission(self, eid, window, session):
        return SimpleNamespace(id=eid, page=self.client.page, window=window, target=self.target("freefall"),
                               until=time.monotonic()+self.idle, revoked=False, session=session, previous="")

    def share(self, previous, choice, key, token):
        page = getattr(self.client, "page", None)
        listing = self.options.get(page)
        current = self.active()
        if (self.calculator_only or not page or not listing or time.monotonic() >= listing.until
                or type(previous) is not int or previous != (current.id if current else 0)
                or listing.epoch != (self.grant.id if self.grant else 0)
                or listing.target != self.target("freefall") or "freefall" in self.get("disabled")
                or not isinstance(token, str) or token not in listing.items):
            raise ValueError("选择已过期，请刷新窗口列表后重选。")
        if self.one("SELECT id FROM tickets WHERE stage='approval' AND agent='freefall'"):
            raise ValueError("请先处理对话中等待确认的计算器请求。")
        # Revalidate before replacing a live grant. Keep titles out of the audit log.
        window = listing.items[token]
        if self.bridge.verify(window) != window:
            raise ValueError("窗口已变化，请刷新列表后重新选择。")
        session = choice == "share_session"
        scope = "本页" if session else "仅下一次提问"
        eid = self.event("access.opened", f"{scope}允许只读访问{window['name']}窗口", "desktop", key)
        self.q("UPDATE inbox SET status='done',outcome='已处理' WHERE id=?", eid)
        self.revoke()
        self.grant = self.permission(eid, window, session)
        self.options.pop(page, None)

    def bind(self, tid, grant):
        self.jobs[tid] = grant
        if not grant.session:
            self.once[tid] = grant
        self.screen_grants[tid] = grant.id
        self.sources[tid] = grant.window["name"]

    def revoke(self):
        for item in self.once.values():
            item.revoked = True
            self.bridge.cancel(item.id)
        self.once.clear()
        grant = self.grant
        if grant:
            grant.revoked = True
            self.grant = None
            self.bridge.cancel(grant.id)
            eid = self.event("access.closed", "已断开窗口共享", "desktop", f"close:{grant.id}")
            self.q("UPDATE inbox SET status='done',outcome='已处理' WHERE id=?", eid)

    def set(self, key, value):
        super().set(key, value)
        if key == "disabled" and "freefall" in value:
            self.revoke()

    def active(self):
        if self.grant and (time.monotonic() >= self.grant.until or self.grant.target != self.target("freefall")):
            self.revoke()
        if self.grant and self.grant.page == getattr(self.client, "page", None):
            return self.grant

    def chat(self, data, key):
        body = text(data.get("text"), 12000)
        explicit = re.match(r"^@(?:freefall|计算器)(?:\s|$)", body, re.I)
        native = re.match(r"^(?:记住|记一下|查记忆|找记忆|提醒我|关注)[：:,，\s]|^\d+\s*(秒|分钟|小时)后提醒我"
                          r"|^(今天|明天|每天)?\s*\d{1,2}[:：]\d\d\s*提醒我|^(我的日程|今天有什么安排|接下来有什么安排)$", body)
        if explicit or self.calculator_only or (data.get("screen") is True and not native):
            return self.screen_chat(data, body[explicit.end():] if explicit else body, key)
        if data.get("ticket") and self.ticket(data["ticket"])["agent"] == "freefall":
            raise ValueError("请先选择要查看的窗口，再重新提问。")
        if data.get("reply_to") and self.one("""SELECT o.id FROM outbox o JOIN tickets t
                ON o.ticket=t.id WHERE o.id=? AND t.agent='freefall'""", data["reply_to"]):
            raise ValueError("请在共享窗口时追问。")
        if self.isolated and "external_action" in data:
            raise ValueError("验收工作区未接入外部账户，未发出请求。")
        # The composer can still be in Calculator mode for a reminder or
        # memory command. Only native commands reach this point with screen=True.
        super().chat(dict(data, screen=False) if native else data, key)

    def screen_chat(self, data, body, key):
        if not getattr(self.client, "page", None) or data.get("origin") == "private-im":
            raise ValueError("请在本机页面中共享窗口。")
        if "freefall" in self.get("disabled"):
            raise ValueError("窗口助手已暂停，请先到团队启用。")
        task = text(body, 600)
        if any(k in data for k in ("attachment", "external_action", "follow", "reply_to", "ticket")) or re.search(
                r"@(dsh|devin|gpt|grok|claude|cc|local)\b", task, re.I):
            raise ValueError("请将窗口指引和其他任务分开发送。")
        grant = self.active()
        expected = data.get("grant")
        if ((expected is not None and (type(expected) is not int or not grant or expected != grant.id))
                or grant and not self.calculator_only and expected is None):
            raise ValueError("窗口授权已变化，请确认当前窗口后重新发送。")
        if grant and data.get("text", "").startswith("@计算器") and grant.window["bundle"] != "com.apple.calculator":
            raise ValueError("当前共享的不是计算器，请先切换窗口。")
        if not grant and self.one("SELECT id FROM tickets WHERE stage='approval' AND agent='freefall'"):
            raise ValueError("请先选择上一个问题的访问范围。")
        eid = self.event("user.message", task, "desktop", key)
        if not grant:
            self.evaluate(eid, "H2", "首次读取窗口需确认")
            self.delegate(eid, task, "freefall", prepared=task)
            return
        grant.until = time.monotonic() + self.idle
        tid = self.queue_direct(eid, task, "freefall", task, f"沿用本页授权 #{grant.id}")
        self.bind(tid, grant)
        if not grant.session:
            self.grant = None

    def decide(self, tid, choice, key, review):
        if choice in ("share_session", "share_once"):
            return self.share(tid, choice, key, review)
        if type(tid) is not int or type(review) is not int:
            raise ValueError("任务或确认版本无效。")
        if choice == "disconnect":
            grant = self.active()
            if grant and grant.id == review:
                self.revoke()
            return
        t = self.ticket(tid)
        if t["agent"] != "freefall" or choice in ("reject", "stop"):
            return super().decide(tid, choice, key, review)
        if choice == "ask_again" and t["stage"] == "failed":
            if not self.one("SELECT id FROM inbox WHERE id=? AND ticket=? AND outcome='需要你'", review, tid):
                raise ValueError("这次请求已失效。")
            grant = self.active()
            if not grant or self.screen_grants.get(tid) != grant.id:
                raise ValueError("请确认当前共享窗口后重新提问。")
            self.close_questions(tid)
            self.q("UPDATE tickets SET stage='cancelled' WHERE id=?", tid)
            return self.screen_chat({"grant":grant.id}, t["title"], key)
        if choice not in ("session", "once") or not getattr(self.client, "page", None):
            raise ValueError("请选择本页或仅这一次。")
        if t["stage"] != "approval" or not self.review_matches(t, self.review(review)):
            raise ValueError("这次请求已失效。")
        window = self.bridge.identify()
        super().decide(tid, "approve", key, review)
        eid = self.review(review)["approved_by"]
        session = choice == "session"
        label = "允许本页访问计算器" if session else "仅允许本次访问计算器"
        self.q("UPDATE inbox SET body=? WHERE id=?", label, eid)
        grant = self.permission(eid, window, session)
        self.bind(tid, grant)
        if session:
            self.revoke()
            self.grant = grant

    def interrupt(self, tid):
        ticket = self.ticket(tid)
        agent = ticket["agent"]
        if agent == "freefall" or (agent == "local" and self.bridge.local_target):
            self.bridge.stop(f"{tid}:{ticket['attempt']}")
            return True
        return super().interrupt(tid)

    def stop_task(self, t, attempt):
        super().stop_task(t, attempt)
        self.jobs.pop(t["id"], None)
        self.once.pop(t["id"], None)

    def finish(self, tid, result, success, *, attempt=None):
        super().finish(tid, result, success, attempt=attempt)
        self.jobs.pop(tid, None)
        self.once.pop(tid, None)

    def execute(self, job):
        if job["agent"] == "freefall":
            # The MCP client has a single current frame. Never interleave two captures.
            with self.camera:
                return self.run_bridge(job, screen=True)
        if job["agent"] == "local" and self.bridge.local_target:
            return self.run_bridge(job, screen=False)
        if self.isolated:
            raise ValueError("验收工作区没有接入外部服务。")
        return super().execute(job)

    def run_bridge(self, job, *, screen):
        tid = job["id"]
        with self.lock:
            t = self.ticket(tid)
            if t["stage"] != "working" or t["attempt"] != job["attempt"]:
                raise ValueError("已停止本次处理。")
            if job["approved_target"] != self.target(job["agent"]) or job["prompt"] != t["prompt"]:
                raise ValueError("访问范围已变化，请重新提问。")
            params = {"lane": "text", "prompt": job["prompt"]}
            pair = None
            if not screen and job["agent"] == "local":
                material = self.one("""SELECT u.label,a.body FROM turns u JOIN inbox i ON i.id=u.event
                                     JOIN attachments a ON a.event=u.event
                                     WHERE i.ticket=? AND u.source='im+docs' ORDER BY u.event DESC LIMIT 1""",tid)
                if material:
                    pair = brief.sources(material)
                    params.update(brief=True,prompt=brief.prompt(t["title"],*pair))
            if screen:
                grant = self.jobs.pop(tid, None)
                if (not grant or grant.revoked or grant.target != job["approved_target"] or time.monotonic() >= grant.until
                        or grant.session and grant is not self.grant):
                    raise ValueError("访问已结束，请重新提问。")
                params.update(lane="screen", grant=grant.id, window=dict(bundle=grant.window["bundle"], id=grant.window["id"]),
                              previous=grant.previous)
            job_id = f"{tid}:{job['attempt']}"
            receiver = self.bridge.dispatch(job_id, **params)
        reply = self.bridge.receive(job_id, receiver)
        with self.lock:
            t = self.ticket(tid)
            if t["stage"] != "working" or t["attempt"] != job["attempt"] or screen and grant.revoked:
                raise ValueError("已停止本次处理。")
            if screen and reply.get("windowLost") and grant is self.grant:
                self.revoke()
            if not reply["ok"]:
                raise ValueError(reply["body"])
            if screen:
                grant.previous = reply.get("hint", "")
                if grant.previous:
                    self.markers[tid] = dict(hint=grant.previous, guide=reply["guide"])
            return brief.render(reply["body"], *pair) if pair else reply["body"]

    def state(self):
        with self.tx():
            grant = self.active()
            active = [tid for tid,gid in self.screen_grants.items() if grant and gid == grant.id]
            window = grant.window if grant else None
            selected = (dict(app=window["name"], title=window["title"], number=window["id"][0],
                             session=grant.session, calculator=window["bundle"] == "com.apple.calculator")
                        if window else None)
            return dict(super().state(), calculator=dict(grant=grant.id if grant else None,
                        markers={tid:self.markers[tid] for tid in active if tid in self.markers},
                        sources=self.sources.copy(), active=active, selected=selected, picker=not self.calculator_only,
                        isolated=self.isolated, only=self.calculator_only, idle=self.idle))


class DesktopHandler(Handler):
    def set_page(self):
        value = self.headers.get("X-Calculator-Page", "")
        self.server.engine.client.page = value if re.fullmatch("[a-f0-9-]{36}", value) else None

    def do_POST(self):
        self.set_page()
        engine = self.server.engine
        if engine.isolated:
            allowed = {"chat", "decision", "displayed"}
            if getattr(engine,"gateway",None):
                allowed.add("model")
            if not engine.calculator_only:
                allowed.update(("follow", "memory", "settings", "agent", "organize", "idea", "policy", "feedback", "process"))
            if not engine.client.page or self.path.removeprefix("/api/") not in allowed:
                return self.respond(403, dict(error="此入口未在验收工作区开放。"))
        super().do_POST()

    def do_GET(self):
        self.set_page()
        if self.path == "/api/windows":
            session = self.headers.get("X-Relay-Session", "")
            if (not self.trusted() or not self.server.engine.client.page or
                    not hmac.compare_digest(session.encode(), self.server.session.encode())):
                return self.respond(403, dict(error="请回到本机 Relay 页面重新选择。"))
            try:
                return self.respond(200, self.server.engine.list_windows())
            except ValueError as exc:
                return self.respond(400, dict(error=str(exc)))
        if self.path == "/api/state" and self.trusted():
            with self.server.engine.tx():
                self.server.engine.active()
        super().do_GET()

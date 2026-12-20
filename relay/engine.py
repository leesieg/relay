import hashlib
import json
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

from . import actions, adapters, dsh, mori
from .conversation import conversation
from . import timeline, context as personal_context, journal, watch, clocks, suggestions, channels
from .personal import Personal, next_date

BASE = {"task.cancelled":70, "access.closed":0, "access.opened":0, "user.message": 100, "user.answer": 100, "task.question": 85, "task.failed": 70,
        "task.succeeded": 65, "task.progress": 20, "watch.hit": 80, "timer.fire": 80,
        "calendar.change": 55, "mail.in": 40, "im.in": 40, "feed.item": 10}
EXTERNAL = {"calendar.change", "mail.in", "im.in", "feed.item"}
DEFAULTS = {"name": "Mori", "handle": "@mori", "theme": "ink", "quiet": True, "limit": 5,
            "learning": True, "instructions": "", "disabled": [], "urgent_calendar": False, "suggest_preferences": False}
NEEDS = ("approval", "blocked", "failed")


def text(value, limit=4000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"请输入 1–{limit} 个字符。")
    return value.strip()


def next_day(now, hour):
    dt = datetime.fromtimestamp(now)
    target = dt.replace(hour=hour, minute=0, second=0, microsecond=0)
    return int((target if target > dt else target + timedelta(days=1)).timestamp())


def terms(body):
    # Default SQLite tokenizers do not segment unspaced Chinese. Index adjacent
    # character pairs alongside Latin words, both on write and on query.
    for word in re.findall(r"[\u3400-\u9fff]+|[a-z0-9_]+", body.casefold()):
        if "\u3400" <= word[0] <= "\u9fff" and len(word)>1:
            yield from (word[i:i+2] for i in range(len(word)-1))
        else:
            yield word


def past_answer(agent, result):
    return dsh.NO_ANSWER if agent=="dsh" and dsh.tool_transcript(result) else result


def present_legacy_reports(tickets, inbox, outbox):
    """Project old DSH deliveries without rewriting receipts, approvals or the audit log."""
    workers = {t["id"] for t in tickets if t["agent"]=="dsh"}
    bad = set()
    for e in inbox:
        if e["ticket"] in workers and e["kind"]=="task.succeeded" and dsh.tool_transcript(e["body"]):
            e["body"] = dsh.NO_ANSWER
            bad.add(e["id"])
    if not bad:
        return
    for t in tickets:
        if t["id"] in workers and t["stage"]=="done" and dsh.tool_transcript(t["result"]):
            t.update(stage="no_answer", result=dsh.NO_ANSWER)
    digests = set()
    for o in outbox:
        if o["event"] in bad and o["purpose"]=="result":
            o["body"] = dsh.NO_ANSWER
            if o["digest"]:
                digests.add(o["digest"])
    if digests:
        parts = {oid: [] for oid in digests}
        for o in outbox:
            if o["digest"] in parts:
                parts[o["digest"]].append(o["body"])
        for o in outbox:
            if o["id"] in parts:
                o["body"] = "本次简报\n\n" + "\n\n".join(parts[o["id"]])


class Engine(Personal):
    members = adapters.NAMES
    setup = adapters.SETUP

    def available(self, agent):
        return adapters.available(agent, self.dsh)

    def target(self, agent):
        return adapters.target(agent)

    def execute(self, job):
        with self.lock:
            current = self.ticket(job["id"])
            if current["stage"] != "working" or current["attempt"] != job["attempt"]:
                raise ValueError("本次任务已结束。")
        if job["agent"] == "action":
            return actions.perform(job["prompt"])
        return adapters.generate(job["agent"], job["prompt"], self.dsh,
                                 approved_target=job.get("approved_target"))

    def interrupt(self, tid):
        # A remote provider may have already begun its work. The local
        # cancellation fence below never claims to roll back a remote action.
        return False

    def __init__(self, home, clock=time.time, *, in_memory=False):
        self.init_personal()
        self.clock = clock
        self.lock = threading.RLock()
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.dsh = dsh.Config(self.home)
        if not in_memory and (self.home/"RESTORED-READ-ONLY").exists():
            raise ValueError("核对副本不允许运行调度器。")
        self.db = sqlite3.connect(":memory:" if in_memory else str(self.home / "relay.sqlite3"), check_same_thread=False)
        from .admin import ensure_version, SCHEMA
        try:
            ensure_version(self.db)
        except ValueError:
            self.db.close()
            raise
        self.db.row_factory = sqlite3.Row
        self.db.executescript(Path(__file__).with_name("schema.sql").read_text())
        with self.tx():
            self.q(f"PRAGMA user_version={SCHEMA}")
            self.fts = bool(self.q("SELECT sqlite_compileoption_used('ENABLE_FTS5')").fetchone()[0])
            if self.fts and not self.one("SELECT name FROM sqlite_master WHERE name='memory_search'"):
                self.q("CREATE VIRTUAL TABLE memory_search USING fts5(ref UNINDEXED, body UNINDEXED, terms)")
                for m in self.rows("SELECT * FROM memory"):
                    self.index("note:"+str(m["id"]), m["body"])
                for c in self.rows("SELECT * FROM chunks"):
                    self.index("chat:"+str(c["first_event"]), c["summary"])
            for k, v in DEFAULTS.items():
                self.q("INSERT OR IGNORE INTO settings VALUES (?,?)", k, json.dumps(v))
            if not self.one("SELECT id FROM follows WHERE kind='sweep'"):
                for kind, title, due, cadence in (
                    ("sweep", "整理收件箱", self.now + 7200, "2h"),
                    ("dream", "整理记忆与反馈", next_day(self.now, 3), "daily"),
                    ("digest", "每日简报", next_day(self.now, 8), "daily"),
                ):
                    self.follow(kind, title, due, cadence)
            self.q("UPDATE child_checks SET state='interrupted',updated=? WHERE state IN ('queued','running')",self.now)
            channels.recover(self,restart=True)
            journal.recover(self)
            for t in self.rows("""SELECT t.id FROM tickets t JOIN pi_tickets p ON p.ticket=t.id
                                  WHERE t.stage IN ('queued','approval','working')"""):
                self.close_questions(t["id"])
                self.finish(t["id"], "服务已重启，原任务的执行上下文已失效。请核对已执行的操作后重新提问，未自动重试。"+journal.partial(self,t["id"]), False)
            self.refresh_reviews()
            # A process may have died after dispatch but before recording its result.
            # Never replay a possibly billable assignment without fresh consent.
            for t in self.rows("SELECT * FROM tickets WHERE stage='working'"):
                self.finish(t["id"], "服务在执行时中断，结果未知。检查成员记录后可手动重试。", False)

    @property
    def now(self):
        return int(self.clock())

    @contextmanager
    def tx(self):
        with self.lock, self.db:
            yield

    def q(self, sql, *args):
        return self.db.execute(sql, args)

    def one(self, sql, *args):
        row = self.q(sql, *args).fetchone()
        return dict(row) if row else None

    def rows(self, sql, *args):
        return [dict(r) for r in self.q(sql, *args)]

    def get(self, key):
        return json.loads(self.one("SELECT value FROM settings WHERE key=?", key)["value"])

    def set(self, key, value):
        self.q("UPDATE settings SET value=? WHERE key=?", json.dumps(value, ensure_ascii=False), key)

    def index(self, ref, body):
        if self.fts:
            self.q("DELETE FROM memory_search WHERE ref=?",ref)
            self.q("INSERT INTO memory_search VALUES(?,?,?)",ref,body," ".join(terms(body)))

    def recall(self, query):
        facts=personal_context.notes(self,query)
        if facts:
            return [dict(ref="note:"+str(r["id"]),body=r["body"]) for r in facts]
        keywords=list(dict.fromkeys(terms(query)))[:32]
        if self.fts and keywords:
            expression=" OR ".join('"'+k+'"' for k in keywords)
            return self.rows("SELECT ref,body FROM memory_search WHERE memory_search MATCH ? AND ref LIKE 'chat:%' ORDER BY rank LIMIT 5",expression)
        return self.rows("SELECT 'chat:'||first_event ref, summary body FROM chunks WHERE instr(lower(summary),lower(?))>0 ORDER BY last_event DESC LIMIT 5",query)

    def active_notes(self):
        return self.rows("""SELECT m.*,v.revision,v.expires FROM memory m JOIN memory_versions v
            ON v.note=m.id AND v.retired IS NULL
            WHERE v.expires IS NULL OR v.expires>? ORDER BY m.id""",self.now)

    def check_note(self,d):
        if d.get("id") is None:
            return
        current=self.one("""SELECT revision FROM memory_versions WHERE note=? AND retired IS NULL
                            AND (expires IS NULL OR expires>?)""",d.get("id"),self.now)
        if not current or d.get("revision",current["revision"])!=current["revision"]:
            raise ValueError("偏好已到期或被修改，请重新查看后再决定。")

    def save_note(self, body, source, mid=None, *, expires=None):
        if expires is not None and (type(expires) is not int or not self.now<expires<=self.now+366*86400):
            raise ValueError("有效期必须在未来一年内。")
        if mid is not None:
            if type(mid) is not int:
                raise ValueError("记忆编号无效。")
            personal_context.retire(self,mid)
            if not self.q("UPDATE memory SET body=?,created=? WHERE id=?",body,self.now,mid).rowcount:
                raise ValueError("记忆不存在。")
        else:
            mid=self.q("""INSERT INTO memory(id,body,created,source)
                SELECT coalesce(max(note),0)+1,?,?,? FROM memory_versions""",body,self.now,source).lastrowid
        personal_context.revision(self,mid,expires)
        self.index("note:"+str(mid),body)
        return mid

    def follow(self, kind, title, due, cadence=""):
        return self.q("INSERT INTO follows(kind,title,due,cadence,created) VALUES(?,?,?,?,?)",
                      kind, title, due, cadence, self.now).lastrowid

    def event(self, kind, body, source, key, thread="chat", ticket=None, follow=None, due=None):
        weight = BASE[kind] + (15 if ticket and kind != "task.progress" else 0)
        if due and due > self.now:
            weight += 25 if due - self.now < 7200 else 10 if due - self.now < 86400 else 0
        rule = self.one("SELECT * FROM policies WHERE source=? AND kind=? AND mode='auto'", source, kind)
        if rule:
            weight += 30 if rule["choice"] == "more" else -40
        weight = min(100, max(0, weight))
        lane = "P0" if kind.startswith("user.") or weight >= 80 else "P1" if weight >= 50 else "P2" if weight >= 20 else "P3"
        return self.q("""INSERT INTO inbox(kind,body,source,dedup,thread,ticket,follow,due,created,weight,lane,status,outcome)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,'pending','等整理')""", kind, body, source, key, thread, ticket, follow,
                      due, self.now, weight, lane).lastrowid

    def emit(self, eid, purpose, body, intent="send", reason="", active=False, must=False, ticket=None, promise=None):
        if promise and not self.one("SELECT id FROM follows WHERE id=? AND status='active'", promise):
            raise ValueError("承诺没有可用的跟进项。")
        now = self.now
        if active and not must and intent == "send":
            # A new assignment can legitimately return the same answer. Only
            # repeated alerts share a notification, never distinct attempts.
            if purpose == "alert" and not self.one("SELECT 1 FROM inbox WHERE id=? AND (kind='watch.hit' OR source='mori.calendar')",eid) and self.one("""SELECT o.id FROM outbox o JOIN inbox i ON i.id=o.event
                WHERE o.body=? AND o.published IS NOT NULL AND i.thread=(SELECT thread FROM inbox WHERE id=?)""", body, eid):
                intent, reason = "silent", "同一线索已告知相同内容"
            elif self.get("quiet") and datetime.fromtimestamp(now).hour not in range(8, 22):
                intent, reason = "digest", "安静时段，留到简报"
            elif self.used(now - 3600) >= 3 or self.used(self.midnight()) >= self.get("limit"):
                intent, reason = "digest", "已达到主动提醒上限"
        if must:
            intent = "send"
        oid = self.q("""INSERT INTO outbox(event,ticket,promise,purpose,body,exit,reason,active,created,published)
            VALUES(?,?,?,?,?,?,?,?,?,?)""", eid, ticket, promise, purpose, body, intent, reason, int(active),
                     now, now if intent == "send" else None).lastrowid
        outcome = {"send": "需要你" if purpose == "question" else "告诉了你", "silent": "没说", "digest": "进简报"}[intent]
        self.q("UPDATE inbox SET outcome=?,reason=?,status='done' WHERE id=?", outcome, reason, eid)
        if intent=="send" and (purpose=="alert" or ticket and purpose in ("question","result")):
            channels.published(self,oid,eid,ticket,purpose)
        return oid

    def used(self, since):
        return self.one("SELECT count(*) n FROM outbox WHERE active=1 AND exit='send' AND published>=?", since)["n"]

    def midnight(self):
        return int(datetime.fromtimestamp(self.now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())

    def external(self, data):
        kind = data.get("kind")
        if kind not in EXTERNAL:
            raise ValueError("事件类型仅支持邮件、日历、IM 或订阅通知。")
        src, key, body = text(data.get("source"), 120), text(data.get("key"), 160), text(data.get("text"), 16000)
        src = "source:" + src
        if self.one("SELECT id FROM inbox WHERE source=? AND dedup=?", src, key):
            return
        thread = src + "/" + text(data.get("thread", key), 160)
        due = data.get("due")
        if due is not None and (type(due) is not int or not 0 < due < 4102444800):
            raise ValueError("due 应为 Unix 秒。")
        eid = self.event(kind, body, src, key, thread, due=due)
        watches = [f for f in self.rows("SELECT * FROM follows WHERE kind='watch' AND status='active' AND due>? AND NOT EXISTS (SELECT 1 FROM subscription WHERE follow=follows.id) AND NOT EXISTS (SELECT 1 FROM weather_rules WHERE follow=follows.id)", self.now)
                   if f["title"].casefold() in body.casefold()]
        if watches:
            self.q("UPDATE inbox SET status='done',outcome='自动处理',reason='命中已登记的关注项' WHERE id=?", eid)
            for watch in watches:
                self.watch_update(watch, "watch:"+src[7:], str(watch["id"])+":"+str(eid), body, self.now)
            self.drain_thread(thread)
        else:
            e = self.one("SELECT * FROM inbox WHERE id=?", eid)
            if e["lane"] == "P3":
                self.process(e)
            elif e["lane"] == "P0":
                self.drain_thread(thread)

    def process(self, e, batch=()):
        rule = self.one("SELECT * FROM policies WHERE source=? AND kind=? AND mode!='off'", e["source"], e["kind"])
        intent, reason = "digest", "没有必须马上处理的动作"
        if rule:
            self.q("UPDATE policies SET seen=seen+? WHERE id=?", len(batch)+1,rule["id"])
            if rule["mode"] == "observe":
                intent, reason = "silent", "规则在观察中，未主动打扰"
            elif rule["choice"] == "more":
                intent, reason = "send", "按你确认过的规则提醒"
            else:
                intent, reason = "silent", "按你确认过的规则静默"
        elif e["lane"] == "P3" or e["kind"] == "task.progress":
            intent, reason = "silent", "一般通知或进度，仅保留记录"
        elif e["lane"] == "P0":
            intent, reason = "send", "有临近的处理窗口"
        body = "\n\n".join(r["body"] for r in (e,*batch))
        oid=self.emit(e["id"], "alert", body, intent, reason, True, ticket=e["ticket"])
        if e["lane"] == "P3" and not rule:
            self.q("UPDATE inbox SET outcome='只记一下' WHERE id=?", e["id"])
        if batch:
            first=self.one("SELECT outcome,reason FROM inbox WHERE id=?",e["id"])
            for other in batch:
                self.q("INSERT INTO outbox_refs VALUES(?,?)",oid,other["id"])
                self.q("UPDATE inbox SET status='done',outcome=?,reason=? WHERE id=?",first["outcome"],"同线索合并 · "+first["reason"],other["id"])

    def drain_thread(self, thread):
        batches={}
        for e in self.rows("SELECT * FROM inbox WHERE thread=? AND status='pending' ORDER BY id", thread):
            batches.setdefault((e["lane"],e["source"],e["kind"]),[]).append(e)
        for group in batches.values():
            self.process(group[0],group[1:])

    def evaluate(self, eid, horizon, reason):
        self.q("INSERT OR REPLACE INTO evals VALUES(?,?,?)", eid, horizon, reason)

    def register(self, kind, title, due, cadence, eid):
        if type(due) is not int or not self.now < due <= self.now + 366 * 86400:
            raise ValueError("请选择未来一年内的时间。")
        title = text(title, 300)
        if kind not in ("reminder", "watch") or cadence not in ("", "daily") or kind == "watch" and cadence:
            raise ValueError("无效的跟进方式。")
        fid = self.follow(kind, title, due, cadence)
        self.evaluate(eid, "H3", "持续跟进，已绑定真实截止时间")
        at = datetime.fromtimestamp(due).strftime("%m月%d日 %H:%M")
        body = (f"已登记关注「{title}」，到 {at} 截止。已接入的来信包含这个词时会告诉你。"
                if kind == "watch" else f"已登记{'每日' if cadence else ''}提醒：{at}，{title}。")
        self.emit(eid, "ack", body, promise=fid)

    def prompt(self, task, context="", private=False):
        recalled=[] if getattr(self.scope,"topic",None) and not private else self.recall(task)
        if private and (not self.get("learning") or self.separate(getattr(self.scope, "topic", None))):
            recalled=[]
        memo = "\n".join(f"[{r['ref']}] "+r["body"][:700] for r in recalled)
        return ("你是 Relay 的文本成员。交付可供用户使用的正文，不执行外部动作，不承诺未来提醒。"
                "\n用户指令：\n" + self.get("instructions")[:2000] + "\n相关上下文：\n" + context[:6000] + "\n本机检索片段：\n"+memo[:3000] +
                "\n本次任务：\n" + task)

    def review(self, event):
        with self.lock:
            return self.one("SELECT * FROM reviews WHERE event=?", event)

    def save_review(self, event, tid):
        t = self.ticket(tid)
        target = self.target(t["agent"]) if t["agent"] != "action" else ""
        self.q("INSERT INTO reviews(event,ticket,agent,prompt,target) VALUES(?,?,?,?,?)",
               event, tid, t["agent"], t["prompt"], target)

    def review_matches(self, t, review):
        return (review and review["ticket"] == t["id"] and review["agent"] == t["agent"]
                and review["prompt"] == t["prompt"]
                and (t["agent"] == "action" or review["target"] == self.target(t["agent"])))

    def refresh_reviews(self):
        # A pre-upgrade or changed destination needs a new question ID. A page
        # left open before restart must never be able to approve the new scope.
        for t in self.rows("SELECT * FROM tickets WHERE stage='approval' AND agent!='action'"):
            old = self.one("SELECT * FROM inbox WHERE ticket=? AND outcome='需要你' ORDER BY id DESC LIMIT 1",t["id"])
            if not old or self.review_matches(t,self.review(old["id"])):
                continue
            tid = t["id"]
            self.q("UPDATE inbox SET outcome='已失效' WHERE id=?",old["id"])
            msg = f"请重新核对 {self.members[t['agent']]} 的服务地址和本次提交的完整文本。"
            event = self.event("task.question",msg,"team",f"request:{old['id']}:{tid}",f"T-{tid}",tid)
            self.save_review(event,tid)
            self.emit(event,"question",msg,must=True,ticket=tid)

    def queue_direct(self, eid, task, agent, prompt, reason):
        """An explicit local request, or an already authorized window turn."""
        self.evaluate(eid, "H1", reason)
        tid = self.q("""INSERT INTO tickets(title,agent,horizon,stage,prompt,created,attempt)
            VALUES(?,?,'H1','queued',?,?,1)""",task,agent,prompt,self.now).lastrowid
        self.q("UPDATE inbox SET ticket=? WHERE id=?", tid,eid)
        self.save_review(eid,tid)
        # Bind dispatch to the original request; no synthetic approval event.
        self.q("UPDATE reviews SET approved_by=?,attempt=1 WHERE event=?",eid,eid)
        self.emit(eid,"ack","正在本机处理。",ticket=tid)
        return tid

    def delegate(self, eid, task, agent, parent=None, tid=None, context="", *, suffix="", prepared=None):
        ready = self.available(agent) and agent not in self.get("disabled")
        stage = "approval" if ready else "blocked"
        prompt = prepared if prepared is not None else self.prompt(task, context, private=agent == "local") + suffix
        if ready and agent == "local" and not parent and not tid and prepared is None:
            return self.queue_direct(eid,task,agent,prompt,"使用本机模型处理文本和相关上下文，长任务继续在后台运行")
        if tid:
            if parent:
                self.q("UPDATE tickets SET stage='collecting',ended=NULL WHERE id=?",parent)
            self.q("UPDATE tickets SET title=?,stage=?,prompt=?,result='',ended=NULL WHERE id=?", task, stage, prompt, tid)
        else:
            tid = self.q("INSERT INTO tickets(title,agent,horizon,stage,prompt,created,parent) VALUES(?,?,'H2',?,?,?,?)",
                         task, agent, stage, prompt, self.now, parent).lastrowid
        msg = (f"交给 {self.members[agent]} 处理「{task[:140]}」？只提交审批卡所列文本，可能消耗模型额度。"
               if ready else f"{self.members[agent]} 尚不可用，没有发出请求。{self.setup[agent]} 若已暂停，请先在团队中启用。")
        if ready and agent == "freefall":
            msg = "允许本机读取当前计算器窗口吗？"
        e = self.event("task.question", msg, "team", f"request:{eid}:{tid}", f"T-{tid}", tid)
        if ready:
            self.save_review(e, tid)
        self.emit(e, "question", msg, must=True, ticket=tid)
        self.q("UPDATE inbox SET status='done',outcome='已处理',ticket=? WHERE id=?", parent or tid, eid)
        return tid

    def chat(self, data, key):
        body = text(data.get("text"), 12000)
        tid = data.get("ticket")
        reply = data.get("reply_to")
        if data.get("screen") or re.match(r"^@(?:freefall|计算器)(?:\s|$)",body,re.I):
            raise ValueError("尚未连接计算器，没有读取窗口。")
        source = "private-im" if data.get("origin")=="private-im" else "desktop"
        eid = self.event("user.message", body, source, key, f"T-{tid}" if tid else f"reply:{reply}" if reply else "chat",
                         ticket=self.ticket(tid)["id"] if tid else None)
        self.evaluate(eid, "H0", "本机前台直接回答，不调用外部成员")
        attachment=""
        if data.get("attachment") is not None:
            a=data["attachment"]
            if not isinstance(a,dict):
                raise ValueError("附件格式无效。")
            name=text(a.get("name"),160)
            content=a.get("body")
            if not isinstance(content,str) or not content.strip() or len(content.encode())>32768 or "\x00" in content or any(c in name for c in "/\\\r\n"):
                raise ValueError("只接受不超过 32 KB 的 UTF-8 纯文本文件。")
            self.q("INSERT INTO attachments VALUES(?,?,?)",eid,name,content)
            attachment=f"\n\n附件 {name}（原文）：\n"+content
        if reply is not None:
            if type(reply) is not int or tid or "external_action" in data or "follow" in data:
                raise ValueError("请只选择一条已发布的答复继续。")
            snapshot = self.conversation_state()
            origin = next((r["event"] for r in snapshot["conversation"] if not r.get("notice")
                           for s in r["replies"] if s["delivery"]==reply and s["status"] in ("answer","no_answer")), None)
            old = next((o for o in snapshot["outbox"] if o["id"]==reply), None)
            agent = self.ticket(old["ticket"])["agent"] if old and old["ticket"] else None
            if not origin or agent=="action" or agent and old["purpose"]!="result":
                raise ValueError("这条答复不可用于追问；可以取消引用，单独发送。")
            if agent not in self.members:
                agent = next((a for a in ("local","dsh","gpt","cc","devin","grok")
                              if self.available(a) and a not in self.get("disabled")), "dsh")
            self.evaluate(eid, "H2", "引用已发布的具体答复，重新核对交接内容")
            question = self.one("SELECT body FROM inbox WHERE id=?", origin)["body"]
            self.delegate(eid, body, agent, context="原问题：\n"+question[:1800]+"\n引用的答复：\n"+old["body"],
                          suffix=attachment)
            return
        if tid:
            t = self.ticket(tid)
            if t["agent"] == "action":
                raise ValueError("对外动作的审批文本不能追加修改，请创建新的审批。")
            if t["agent"] == "team":
                raise ValueError("请在具体成员的任务中追加要求。")
            self.evaluate(eid, "H2", "追加到同一个任务，不更改已经批准的输入")
            if t["stage"] in ("queued", "working"):
                self.q("INSERT INTO inputs(event,ticket,body) VALUES(?,?,?)", eid, tid, body+attachment)
                self.emit(eid, "ack", f"已把补充记在 T-{tid}。本轮调用的内容不变，返回后会用同一任务准备下一轮。", ticket=tid)
                return
            self.close_questions(tid)
            self.delegate(eid, body, t["agent"], t["parent"], tid,
                          t["prompt"][-2800:] + "\n" + past_answer(t["agent"],t["result"])[-2800:], suffix=attachment)
            return
        if "external_action" in data:
            details = data["external_action"]
            if not isinstance(details, dict):
                raise ValueError("需要完整的动作参数。")
            title,payload = actions.prepare(details)
            tid = self.q("INSERT INTO tickets(title,agent,horizon,stage,prompt,created) VALUES(?,'action','H2','approval',?,?)",
                         title,json.dumps(payload,ensure_ascii=False),self.now).lastrowid
            self.evaluate(eid,"H2","对外动作需要一次性、参数绑定的授权")
            self.q("UPDATE inbox SET ticket=?,outcome='已处理',status='done' WHERE id=?",tid,eid)
            e=self.event("task.question",title,"channel",f"action:{tid}",f"T-{tid}",tid)
            self.save_review(e,tid)
            self.emit(e,"question",title+"。请核对完整内容后批准；批准前不会提交。",must=True,ticket=tid)
            return
        if "follow" in data:
            f = data["follow"]
            if not isinstance(f, dict):
                raise ValueError("需要跟进条件。")
            self.register(f.get("kind"), f.get("title"), f.get("due"), f.get("cadence", ""), eid)
            return
        match = re.fullmatch(r"(\d{1,5})\s*(秒|分钟|小时)后提醒我[：:,，\s]*(.+)", body, re.S)
        clock = re.fullmatch(r"(今天|明天|每天)?\s*(\d{1,2})[:：](\d{2})\s*提醒我[：:,，\s]*(.+)", body, re.S)
        if match:
            n, unit, title = match.groups()
            self.register("reminder", title, self.now + int(n) * {"秒": 1, "分钟": 60, "小时": 3600}[unit], "", eid)
        elif clock:
            day, hr, minute, title = clock.groups()
            dt = datetime.fromtimestamp(self.now).replace(hour=int(hr), minute=int(minute), second=0, microsecond=0)
            if day == "明天" or day != "今天" and dt.timestamp() <= self.now:
                dt += timedelta(days=1)
            self.register("reminder", title, int(dt.timestamp()), "daily" if day == "每天" else "", eid)
        elif re.match(r"^(记住|记一下)[：:\s]", body):
            note = text(re.split(r"[：:\s]", body, maxsplit=1)[1])
            self.save_note(note,"对话")
            self.emit(eid, "answer", "记下了：" + note)
        elif re.match(r"^(查记忆|找记忆)[：:\s]", body):
            self.evaluate(eid, "H1", "在前台预算内查询本机长期记忆")
            term = re.split(r"[：:\s]", body, maxsplit=1)[1].strip()
            rows = self.recall(term)
            self.emit(eid, "answer", "\n".join(r["body"] for r in rows) or "没有找到包含这个词的记忆。")
        elif body in ("我的日程", "今天有什么安排", "接下来有什么安排"):
            self.evaluate(eid, "H1", "只需一次本机日程查询")
            rows = self.rows("SELECT * FROM follows WHERE status='active' AND kind NOT IN ('dream','sweep') ORDER BY due LIMIT 12")
            self.emit(eid, "answer", "\n".join(datetime.fromtimestamp(f["due"]).strftime("%m-%d %H:%M ") + f["title"] for f in rows) or "目前没有安排。")
        elif re.match(r"^(提醒我|盯一下|盯着|关注[：:])", body):
            self.emit(eid, "answer", "还没有登记。点「添加跟进」，选好时间或关注词后才会生效。")
        elif body.strip("！!？?。") in ("你好", "在吗", "你能做什么", "帮助"):
            self.emit(eid, "answer", f"我是{self.get('name')}。你可以说「10分钟后提醒我休息」或「记住：周报先写结论」。想找成员一起做，就告诉我具体任务。")
        elif body.strip("？?。") in ("几点了", "现在几点", "今天几号"):
            self.emit(eid, "answer", datetime.fromtimestamp(self.now).strftime("本机时间 %Y-%m-%d %H:%M"))
        elif not attachment and (answer := mori.calculate(body)) is not None:
            self.evaluate(eid, "H1", "本机直接计算")
            self.emit(eid, "answer", answer)
        else:
            agents = mori.members(body, lambda a: self.available(a) and a not in self.get("disabled"))
            context = self.recent_dialogue(eid)
            self.evaluate(eid, "H2", "指定成员、多步任务或需要外部模型；先核对交接包")
            parent = None
            if len(agents) > 1:
                parent = self.q("INSERT INTO tickets(title,agent,horizon,stage,prompt,created) VALUES(?,'team','H2','collecting','',?)", body, self.now).lastrowid
            for a in agents:
                local_context = self.local_dialogue(eid,context) if a=="local" and not parent else context
                self.delegate(eid, body, a, parent, context=local_context, suffix=attachment)

    def local_dialogue(self, before, context):
        return context

    def ticket(self, tid):
        t = self.one("SELECT * FROM tickets WHERE id=?", tid)
        if not t:
            raise ValueError("找不到这个任务。")
        return t

    def close_questions(self, tid):
        self.q("UPDATE inbox SET outcome='你已回答' WHERE ticket=? AND outcome='需要你'", tid)

    def _approval_available(self, ticket):
        return self.available(ticket["agent"])

    def decide(self, tid, choice, key, review):
        if type(tid) is not int or type(review) is not int:
            raise ValueError("任务或确认版本无效。")
        t = self.ticket(tid)
        if choice == "stop":
            return self.stop_task(t,review)
        if choice in ("retry","local","approve") and self.one("SELECT ticket FROM pi_tickets WHERE ticket=?",tid):
            if t["stage"] != "approval" or choice != "approve" or tid not in getattr(self, "runs", {}):
                raise ValueError("请核对已执行的操作并重新提问，不会重放旧的 Mori 任务。")
        if t["stage"] not in NEEDS or choice not in ("approve", "reject", "retry","local"):
            raise ValueError("这个决定已失效，请刷新。")
        question = self.one("SELECT id FROM inbox WHERE ticket=? AND outcome='需要你' ORDER BY id DESC LIMIT 1", tid)
        if not question or question["id"] != review:
            raise ValueError("交接包已更新，请重新查看这次要提交的内容。")
        if choice == "local":
            if (t["stage"]!="blocked" or t["attempt"] or t["parent"] or
                t["agent"] not in ("codex","dsh","devin","cc","gpt","grok") or
                "local" in self.get("disabled") or not self.available("local")):
                raise ValueError("任务或本机模型已变化，请刷新。")
            self.close_questions(tid)
            eid=self.event("user.answer","改由本机处理","desktop",key,f"T-{tid}",tid)
            self.q("UPDATE tickets SET agent='local',horizon='H1',stage='queued',created=?,attempt=1 WHERE id=?",self.now,tid)
            self.save_review(review,tid)
            self.q("UPDATE reviews SET approved_by=?,attempt=1 WHERE event=?",eid,review)
            self.emit(eid,"ack","已切换到本机模型，未向外发送。",ticket=tid)
            return
        msg = {"approve": "批准提交", "reject": "不再处理", "retry": "重新准备审批"}[choice] + f" T-{tid}"
        eid = self.event("user.answer", msg, "desktop", key, f"T-{tid}", tid)
        self.close_questions(tid)
        if choice == "reject":
            self.q("UPDATE tickets SET stage='cancelled',ended=? WHERE id=?", self.now, tid)
            self.emit(eid, "answer", "已取消，没有再次发起调用。", ticket=tid)
            self.collect(t["parent"],eid)
        elif choice == "retry" and t["stage"] != "approval":
            if t["agent"] == "action":
                raise ValueError("对外动作不能重放。请核查最终状态，如确需再次执行，请创建新的审批。")
            self.delegate(eid, t["title"], t["agent"], t["parent"], tid, prepared=t["prompt"])
        elif choice == "approve" and t["stage"] == "approval":
            if t["agent"] != "action" and (not self._approval_available(t) or t["agent"] in self.get("disabled")):
                raise ValueError("成员不可用，请先检查团队配置。")
            # Older typed actions already carry an immutable payload in the ticket.
            if t["agent"] == "action" and not self.review(review):
                self.save_review(review,tid)
            if not self.review_matches(t,self.review(review)):
                raise ValueError(adapters.TARGET_CHANGED)
            self.q("UPDATE reviews SET approved_by=?,attempt=? WHERE event=?",eid,t["attempt"]+1,review)
            self.q("UPDATE tickets SET stage='queued',attempt=attempt+1 WHERE id=?", tid)
            self.emit(eid, "ack", "已批准本次对外提交；提交结果会回到这个任务。" if t["agent"]=="action" else
                      f"已排给 {self.members[t['agent']]}，开始后最多等待 2 分钟；失败会带回原因。", ticket=tid)
        else:
            raise ValueError("请先查看新的审批卡。")

    def stop_task(self,t,attempt):
        tid=t["id"]
        if (type(attempt) is not int or t["attempt"]!=attempt or t["stage"] not in ("queued","working")
            or t["agent"] in ("action","team") or t["parent"]):
            raise ValueError("这次处理已结束或不支持停止，请刷新。")
        if self.one("SELECT event FROM inputs WHERE ticket=? AND applied=0",tid):
            raise ValueError("仍有等待处理的补充要求，无法一起停止。")
        body = "已停止本次处理。"
        if t["stage"] == "working" and not self.interrupt(tid):
            body = ("已停止等待。本机模型可能仍在计算。" if t["agent"] == "local"
                    else "已停止接收这次回答。服务方可能仍在处理或计费。")
        self.q("UPDATE tickets SET stage='cancelled',ended=? WHERE id=?",self.now,tid)
        e=self.event("task.cancelled",body,"desktop",f"finish:{tid}:{attempt}",f"T-{tid}",tid)
        self.emit(e,"answer",body,ticket=tid)

    def claim(self):
        with self.tx():
            t = self.one("SELECT * FROM tickets WHERE stage='queued' ORDER BY id LIMIT 1")
            if t:
                review = self.one("SELECT * FROM reviews WHERE ticket=? AND attempt=?",t["id"],t["attempt"])
                # Only legacy typed actions have their own frozen payload.
                if not (t["agent"]=="action" and not review):
                    if not self.review_matches(t,review) or not review["approved_by"]:
                        self.finish(t["id"],adapters.TARGET_CHANGED,False)
                        return None
                    t["approved_target"] = review["target"]
                if t["agent"] in self.get("disabled"):
                    self.finish(t["id"], "成员已暂停，本次没有调用。", False)
                    return None
                self.q("UPDATE tickets SET stage='working' WHERE id=?", t["id"])
                e = self.event("task.progress", "成员开始处理", "team", f"start:{t['id']}:{t['attempt']}", f"T-{t['id']}", t["id"])
                self.emit(e, "ack", "成员开始处理", "silent", "进度已更新，不单独打扰", ticket=t["id"])
            return t

    def finish(self, tid, result, success, *, attempt=None):
        t = self.ticket(tid)
        if t["stage"]=="cancelled" or (attempt is not None and
                (t["attempt"]!=attempt or t["stage"]!="working")):
            return
        self.q("UPDATE tickets SET stage=?,result=?,ended=? WHERE id=?", "done" if success else "failed", result, self.now, tid)
        e = self.event("task.succeeded" if success else "task.failed", result, "team",
                       f"finish:{tid}:{t['attempt']}", f"T-{tid}", tid)
        self.emit(e, "result" if success else "question", result, "silent" if t["parent"] and success else "send",
                  "交给主任务汇总" if t["parent"] and success else "用户托付的任务回报", active=success and t["agent"] not in ("local","freefall") and t["horizon"]!="H1", must=not success, ticket=tid)
        journal.publish(self,tid,e)
        if success:
            self.collect(t["parent"],e)
        inputs = self.rows("SELECT * FROM inputs WHERE ticket=? AND applied=0 ORDER BY event", tid)
        if inputs:
            self.close_questions(tid)
            self.q("UPDATE inputs SET applied=1 WHERE ticket=? AND applied=0", tid)
            latest = inputs[-1]["event"]
            self.delegate(latest, "续办："+self.one("SELECT body FROM inbox WHERE id=?",latest)["body"][:300], t["agent"], t["parent"], tid,
                          t["prompt"][-2800:] + "\n上一轮回报：" + result[-2800:],
                          suffix="\n本轮追加：\n"+"\n".join(r["body"] for r in inputs))

    def collect(self, parent, trigger):
        if not parent:
            return
        children = self.rows("SELECT id,agent,stage FROM tickets WHERE parent=? ORDER BY id", parent)
        # A new edit clears tickets.result. Build from completed contributions
        # so an unrelated pending edit cannot erase a peer's previous answer.
        reports = self.rows("""SELECT i.id,i.ticket,i.kind,i.body FROM inbox i
            JOIN tickets t ON t.id=i.ticket JOIN outbox o ON o.event=i.id
            WHERE t.parent=? AND (i.kind='task.succeeded' OR (i.kind='user.answer' AND o.purpose='answer'))
            ORDER BY i.id""",parent)
        first_round = not self.ticket(parent)["result"]
        parts, updates = {}, []
        for r in reports:
            if first_round and r["ticket"] in parts:
                updates.append(r)
            else:
                parts[r["ticket"]] = r
        if len(parts) != len(children):
            return

        def publish(key):
            lines = []
            for c in children:
                r = parts[c["id"]]
                body = past_answer(c["agent"],r["body"]) if r["kind"]=="task.succeeded" else "已取消"
                lines.append(f"{self.members[c['agent']]}：\n{body}")
            result = "\n\n".join(lines)
            e = self.event("task.succeeded",result,"team",f"collect:{parent}:{key}",f"T-{parent}",parent)
            self.emit(e,"result",result,active=True,ticket=parent)
            return result

        result = publish("initial" if first_round else f"from:{trigger}")
        # A fast member may have completed revisions before a slower peer's first report.
        for r in updates:
            parts[r["ticket"]] = r
            result = publish(f"from:{r['id']}")
        done = all(t["stage"] in ("done","cancelled") for t in children)
        self.q("UPDATE tickets SET stage=?,result=?,ended=? WHERE id=?",
               "done" if done else "collecting",result,self.now if done else None,parent)

    def dream(self):
        if not self.get("learning"):
            return 0
        suggestions.dream(self)
        last = self.one("SELECT coalesce(max(last_event),0) n FROM chunks")["n"]
        group = []
        def save_chunk():
            if group:
                summary = "\n".join(r["body"][:240] for r in group[:5])
                self.q("INSERT INTO chunks VALUES(?,?,?,?,?)", group[0]["id"], group[-1]["id"], group[0]["ticket"], summary, group[-1]["created"])
                self.index("chat:"+str(group[0]["id"]),summary)
        for row in self.rows("""SELECT * FROM inbox WHERE kind LIKE 'user.%' AND id>?
                AND NOT EXISTS (SELECT 1 FROM excluded_memory x WHERE x.event=inbox.id)
                AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.id=inbox.ticket AND t.agent='freefall')
                ORDER BY id""", last):
            if group and (row["ticket"] != group[0]["ticket"] or row["created"]-group[-1]["created"]>1800 or len(group)>=5):
                save_chunk()
                group = []
            group.append(row)
        save_chunk()
        rows = self.rows("""SELECT source,kind,feedback,MAX(id) last FROM inbox WHERE learned=0
            AND feedback!='' GROUP BY source,kind ORDER BY last""")
        for r in rows:
            self.q("""INSERT INTO policies(source,kind,choice) VALUES(?,?,?)
                ON CONFLICT(source,kind) DO UPDATE SET choice=excluded.choice,mode='observe',seen=0""",
                   r["source"], r["kind"], r["feedback"])
            policy = self.one("SELECT id FROM policies WHERE source=? AND kind=?", r["source"], r["kind"])["id"]
            action = "早点提醒" if r["feedback"] == "more" else "减少打扰"
            self.q("""INSERT INTO ideas(title,reason,policy) VALUES(?,?,?)
                ON CONFLICT(policy) DO UPDATE SET title=excluded.title,reason=excluded.reason,status='open'""",
                   f"对 {r['source'].removeprefix('source:')} 的同类来信{action}", "根据你在收件箱里留下的反馈，已建立观察规则。", policy)
        self.q("UPDATE inbox SET learned=1 WHERE learned=0 AND feedback!=''")
        return len(rows)

    def expire_notes(self):
        for row in self.rows("SELECT note FROM memory_versions WHERE retired IS NULL AND expires<=?",self.now):
            self.clear_memory(row["note"])

    def tick(self):
        with self.tx():
            self.expire_watches()
            watch.expire(self)
            channels.recover(self)
            self.expire_notes()
            for t in self.rows("SELECT * FROM tickets WHERE horizon='H1' AND stage IN ('working','queued') AND created<=?", self.now-15):
                self.q("UPDATE tickets SET horizon='H2' WHERE id=?", t["id"])
                e = self.event("task.progress", "短程预算已用完，原调用继续在后台运行", "team", f"promote:{t['id']}", f"T-{t['id']}", t["id"])
                self.evaluate(e, "H2", "转交原调用及交接包，没有重复派单")
                self.emit(e, "ack", "已转后台，可继续提问。", "silent", "沿用原调用", ticket=t["id"])
            clocks.retry(self)
            for f in self.rows("""SELECT * FROM follows WHERE status='active' AND due<=?
                              AND NOT EXISTS(SELECT 1 FROM timer_issues i WHERE i.follow=follows.id)
                              ORDER BY due,id""", self.now):
                k, fid = f["kind"], f["id"]
                # Drain real input before creating the maintenance event itself.
                if k in ("sweep", "digest"):
                    for row in self.rows("SELECT DISTINCT thread FROM inbox WHERE status='pending'"):
                        self.drain_thread(row["thread"])
                e = self.event("timer.fire", f["title"], "timer", f"{fid}:{f['due']}", f"F-{fid}", follow=fid)
                link = self.one("SELECT * FROM appointments WHERE follow=?",fid)
                clock=clocks.fired(self,f,e) if k=="reminder" else None
                if k == "digest":
                    self.calendar_guards()
                    parts = self.rows("""SELECT o.* FROM outbox o JOIN inbox i ON i.id=o.event
                        LEFT JOIN subscription s ON s.follow=i.follow
                        LEFT JOIN watch_coverage c ON c.follow=i.follow
                        LEFT JOIN weather_rules w ON w.follow=i.follow
                        LEFT JOIN attention_windows a ON a.notice=o.id
                        WHERE o.exit='digest' AND o.digest IS NULL
                        AND (i.kind<>'watch.hit' OR s.follow IS NULL OR (s.error='' AND s.last>=?))
                        AND (i.source<>'mori.weather' OR (c.gap IS NULL AND c.covered_to BETWEEN ? AND ?
                            AND a.handled IS NULL AND a.deadline>? AND a.version=w.revision))
                        ORDER BY o.id""",self.now-600,self.now-600,self.now,self.now)
                    if parts and (not self.get("quiet") or datetime.fromtimestamp(self.now).hour in range(8, 22)):
                        msg = "本次简报\n\n" + "\n\n".join(p["body"] for p in parts)
                        oid = self.emit(e, "result", msg)
                        self.db.executemany("UPDATE outbox SET digest=?,published=? WHERE id=?",
                                            [(oid,self.now,p["id"]) for p in parts])
                        self.q("UPDATE inbox SET outcome='告诉了你',reason='已随简报发布' WHERE id IN (SELECT event FROM outbox WHERE digest=?)", oid)
                        self.q("UPDATE inbox SET outcome='告诉了你',reason='已随简报发布' WHERE id IN (SELECT r.event FROM outbox_refs r JOIN outbox o ON o.id=r.outbox WHERE o.digest=?)",oid)
                    else:
                        self.emit(e, "ack", f["title"], "silent", "没有待发内容，或仍在安静时段")
                elif k == "reminder":
                    self.unbind_calendar(fid)
                    self.fire_reminder(f, e, link)
                else:
                    why = f"处理了 {self.dream()} 组反馈" if k == "dream" else "关注已到期" if k == "watch" else "已整理积压事件"
                    self.emit(e, "ack", f["title"], "silent", why)
                if f["cadence"]:
                    anchor=link["anchor"] if link else f["due"]
                    if clock:
                        clocks.advance(self,f,clock,anchor,self.now)
                        continue
                    due = self.now+7200 if f["cadence"]=="2h" else next_date(max(self.now,anchor),anchor,f["cadence"])
                    if link:
                        self.q("UPDATE appointments SET anchor=? WHERE follow=?",due,fid)
                    self.q("UPDATE follows SET due=? WHERE id=?", due, fid)
                else:
                    self.q("UPDATE follows SET status='ended' WHERE id=?", fid)
            for e in self.rows("SELECT * FROM inbox WHERE status='pending' AND created<=? ORDER BY id", self.now - 120):
                aged = min(100, BASE[e["kind"]] + ((self.now - e["created"]) // 3600) * 5)
                if aged > e["weight"]:
                    self.q("UPDATE inbox SET weight=?,lane=? WHERE id=?", aged, "P0" if aged >= 80 else "P1" if aged >= 50 else e["lane"], e["id"])
                if e["lane"] in ("P0", "P1") or aged >= 50:
                    self.drain_thread(e["thread"])

    def next_daily(self, stamp):
        dt = datetime.fromtimestamp(stamp)
        target = datetime.fromtimestamp(self.now).replace(hour=dt.hour, minute=dt.minute, second=dt.second, microsecond=0)
        return int((target if target.timestamp() > self.now else target + timedelta(days=1)).timestamp())

    def command(self, action, d):
        key = text(d.get("request_id"), 160)
        fingerprint = hashlib.sha256((action + json.dumps(d, sort_keys=True)).encode()).hexdigest()
        if action=="chat" and "origin" in d:
            raise ValueError("手机交办只接受已配对渠道。")
        if action in ("chat","decision"):
            with self.tx():
                self.expire_notes()
        unified = action=="chat" and "mori" in d
        if unified:
            with self.lock:
                prior = self.one("SELECT action FROM requests WHERE id=?",key)
                if prior:
                    if prior["action"]!=fingerprint:
                        raise ValueError("请求编号已被另一项操作使用。")
                    return timeline.receipt(self,key)
                d = timeline.prepare(self,d)
        plan = timeline.overlapping(self,d) if unified else None
        if plan is None and action=="chat" and d.get("topic"):
            plan = self.plan_topic(d)
        picked = None
        if action == "chat" and d.get("topic") and isinstance(d.get("resources"), list) and len(d["resources"]) == 1:
            with self.lock:
                seen = self.one("SELECT 1 FROM requests WHERE id=?", key)
                if not seen and d.get("resolve") and not self.one("SELECT 1 FROM pending_material WHERE topic=?", d.get("topic")):
                    raise ValueError("这项选择已经处理。")
            if not seen:
                if d.get("linked") is True:
                    if (set(d)-{"request_id","text","resources","resolve","topic","linked","model_version"}
                            or re.search(r"@[a-z]+",text(d.get("text"),12000),re.I)):
                        raise ValueError("群消息与所引文档只能单独交给本机分析。")
                picked = self.read_pick(d["resources"][0], d.get("linked") is True)
        with self.tx():
            seen = self.one("SELECT action FROM requests WHERE id=?", key)
            if seen:
                if seen["action"] != fingerprint:
                    raise ValueError("请求编号已被另一项操作使用。")
                if unified:
                    return timeline.receipt(self,key)
                if action=="chat" and d.get("topic"):
                    return self.one("""SELECT u.topic FROM turns u JOIN inbox i ON u.event=i.id
                        WHERE i.source='desktop' AND i.dedup=?""",key)
                return
            if action == "chat":
                result = self.personal_chat(d, key, picked, plan)
                if not result or not any(k in result for k in ("choices","watch","chooseWatch")):
                    self.q("INSERT INTO requests VALUES(?,?)", key, fingerprint)
                return timeline.receipt(self,key,result) if unified else result
            self.q("INSERT INTO requests VALUES(?,?)", key, fingerprint)
            if action == "channel":
                channels.configure(self,d)
            elif action == "suggestion":
                suggestions.decide(self,d)
            elif action == "tools":
                from . import toolbox
                toolbox.configure(self,d)
            elif action == "skill":
                from . import skills
                if d.get("op")=="cancel":
                    skills.cancel(self,d.get("id"))
                else:
                    skills.configure(self,d)
            elif action == "attention":
                self.attend(d)
            elif action == "forget":
                self.check_note(d)
                self.clear_memory(d.get("id"))
            elif action == "drop-material":
                topic = timeline.pending_topic(self,d["event"]) if "event" in d else d.get("topic")
                if not self.q("DELETE FROM pending_material WHERE topic=?", topic).rowcount:
                    raise ValueError("已经处理过。")
            elif action == "decision":
                self.decide(d.get("id"), d.get("choice"), key, d.get("review"))
            elif action == "settings":
                for k in ("name", "handle", "theme", "quiet", "limit", "instructions", "learning", "urgent_calendar", "suggest_preferences"):
                    if k not in d:
                        continue
                    v = d[k]
                    valid = {"learning":lambda: type(v) is bool, "urgent_calendar":lambda: type(v) is bool,
                             "suggest_preferences":lambda: type(v) is bool, "name": lambda: text(v, 16), "handle": lambda: bool(re.fullmatch(r"@[\w-]{1,24}", v)),
                             "theme": lambda: v in ("ink", "amber", "moss", "cobalt", "clay"),
                             "quiet": lambda: type(v) is bool, "limit": lambda: type(v) is int and 0 <= v <= 30,
                             "instructions": lambda: isinstance(v, str) and len(v) <= 2000}
                    if not valid[k]():
                        raise ValueError("设置值无效。")
                    self.set(k, v)
                    if k in ("suggest_preferences","learning") and not v:
                        suggestions.revoke(self)
            elif action == "agent":
                a = d.get("agent")
                if a not in self.members or type(d.get("enabled")) is not bool:
                    raise ValueError("成员设置无效。")
                disabled = set(self.get("disabled"))
                (disabled.discard if d["enabled"] else disabled.add)(a)
                self.set("disabled", sorted(disabled))
            elif action == "follow":
                self.change_schedule(d)
            elif action in ("feedback", "process"):
                e = self.one("SELECT * FROM inbox WHERE id=?", d.get("id"))
                if not e or e["kind"] not in EXTERNAL:
                    raise ValueError("请选择一封外部来信。")
                if action == "process":
                    self.drain_thread(e["thread"])
                elif d.get("choice") in ("more", "less"):
                    self.q("UPDATE inbox SET feedback=?,learned=0 WHERE id=?", d["choice"], e["id"])
                else:
                    raise ValueError("反馈选项无效。")
            elif action == "organize":
                self.dream()
            elif action == "idea":
                i = self.one("SELECT * FROM ideas WHERE id=? AND status='open'", d.get("id"))
                if not i or d.get("choice") not in ("accept", "dismiss"):
                    raise ValueError("提议已处理。")
                self.q("UPDATE ideas SET status=? WHERE id=?", d["choice"], i["id"])
                self.q("UPDATE policies SET mode=? WHERE id=?", "auto" if d["choice"] == "accept" else "off", i["policy"])
            elif action == "policy":
                if d.get("mode") not in ("off", "observe", "auto"):
                    raise ValueError("规则模式无效。")
                self.q("UPDATE policies SET mode=? WHERE id=?", d["mode"], d.get("id"))
            elif action == "memory":
                self.check_note(d)
                body = text(d.get("body"))
                self.save_note(body,"手动记录",d.get("id"),expires=d.get("expires"))
            else:
                raise ValueError("不支持的操作。")

    def displayed(self, ids):
        if not isinstance(ids, list) or len(ids) > 500 or not all(type(i) is int for i in ids):
            raise ValueError("无效回执。")
        with self.tx():
            self.db.executemany("""UPDATE outbox SET displayed=? WHERE id=? AND displayed IS NULL AND published IS NOT NULL
                AND (exit='send' OR (exit='digest' AND digest IN
                    (SELECT id FROM outbox WHERE exit='send' AND published IS NOT NULL)))""",
                                [(self.now, i) for i in ids])

    def conversation_state(self):
        tickets = self.rows("SELECT * FROM tickets ORDER BY id")
        for t in tickets:
            if t["agent"]=="action":
                t["review_text"]=actions.display(json.loads(t["prompt"]))
        inbox = self.rows("SELECT * FROM inbox ORDER BY id")
        events = {e["id"]:e for e in inbox}
        by_id = {t["id"]:t for t in tickets}
        # Keep history out of polling responses. Fetch each snapshot on demand.
        for r in self.rows("SELECT event,ticket,approved_by,target FROM reviews"):
            e = events[r["event"]]
            e["review"] = r["event"]
            if r["approved_by"]:
                events[r["approved_by"]]["review"] = r["event"]
            elif e["outcome"]=="需要你" and r["target"]:
                t = by_id[r["ticket"]]
                t["destination"] = r["target"]
                t["review_text"] = "提交目标："+r["target"]+"\n\n"+t["prompt"]
        outbox = self.rows("SELECT * FROM outbox ORDER BY id")
        follows = self.rows("SELECT * FROM follows ORDER BY id")
        present_legacy_reports(tickets, inbox, outbox)
        return {"tickets":tickets, "inbox":inbox, "outbox":outbox, "follows":follows,
                "conversation":conversation(tickets, inbox, outbox, follows)}

    def recent_dialogue(self, before):
        if getattr(self.scope, "topic", None):
            return self.topic_context()
        recent = self.rows("""SELECT id,body FROM inbox WHERE kind='user.message' AND source='desktop' AND id<? AND created>=?
                            AND NOT EXISTS (SELECT 1 FROM tickets t WHERE t.id=inbox.ticket AND t.agent='freefall')
                            ORDER BY id DESC LIMIT 3""", before, self.now-1800)
        recent = [r for r in recent if self.in_topic(r["id"])]
        if not recent:
            return ""
        # The same ticket can have several answers. Use the published turn, not its mutable result.
        state = self.conversation_state()
        turns = {r["event"]:r for r in state["conversation"] if "replies" in r}
        deliveries = {o["id"]:o for o in state["outbox"]}
        context = []
        for user in reversed(recent):
            context.append("用户："+user["body"][:700])
            for r in turns[user["id"]]["replies"]:
                if r["status"]=="answer" and r["delivery"]:
                    context.append("助理："+deliveries[r["delivery"]]["body"][:700])
        return "\n".join(context)

    def state(self):
        with self.tx():
            return {**self.conversation_state(), "personal":self.personal_state(), "channels":channels.state(self),
                    "memory":self.active_notes(),
                    **{k:self.rows(f"SELECT * FROM {k} ORDER BY id") for k in ("policies","ideas")},
                    "evals": self.rows("SELECT * FROM evals ORDER BY event"), "chunks": self.rows("SELECT * FROM chunks ORDER BY last_event"),
                    "refs": self.rows("SELECT * FROM outbox_refs"),
                    "attachments": self.rows("SELECT event,name FROM attachments"),
                    "settings": {k: self.get(k) for k in DEFAULTS}, "used": self.used(self.midnight()),
                    "agents": {k: {"name": v, "ready": self.available(k), "setup": self.setup[k],
                                   **(self.dsh.status() if k == "dsh" else {})} for k, v in self.members.items()}}

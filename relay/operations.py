"""Local P0. Only the explicitly launched operations workspace can use this engine."""
import re
import time
from collections import deque
from types import SimpleNamespace

from .desktop import DesktopEngine
from .engine import Engine, text


def plan(message):
    """Parse a whole user instruction, never screen content, model text, or attachments."""
    value = re.sub(r"\s+", "", message).rstrip("。！!")
    value = re.sub(r"^(?:请|麻烦|帮我|替我|给我|用计算器|在计算器里|在文本编辑里|用文本编辑)+", "", value)
    value = value.translate(str.maketrans("×÷−＋－＊／", "*/-+-*/"))
    calc = re.fullmatch(r"(?:计算|算)(?:一下)?[:：]?([0-9]+(?:[+*/-][0-9]+)+)=?", value)
    if calc:
        expr = calc[1]
        if len(expr)>32 or re.search(r"(?:^|[+*/-])0[0-9]|[0-9]{9}", expr):
            raise ValueError("请使用不带前导零的整数，算式最长 32 个字符，每个数最多 8 位。")
        tokens = re.split(r"([+*/-])", expr)
        terms = [int(tokens[0])]
        for op, number in zip(tokens[1::2], tokens[2::2]):
            n = int(number)
            if op == "*":
                terms[-1] *= n
            elif op == "/":
                if not n or terms[-1] % n:
                    raise ValueError("这一版只支持整除，除数不能为零。")
                terms[-1] //= n
            else:
                terms.append(n if op == "+" else -n)
            if abs(terms[-1]) > 999999999 or abs(sum(terms)) > 999999999:
                raise ValueError("中间值或结果超过九位，请缩小算式。")
        return dict(kind="calc", expression=expr, result=str(sum(terms)))
    match = re.fullmatch(r"(?:写|起草|新建)(?:一份|一篇|一个)?((?:项目|部门|团队|周例|工作)?会议通知)"
                         r"(?:[，,并]?把?标题(?:设为)?加粗)?", value)
    if match:
        return dict(kind="draft", title=match[1])
    if re.fullmatch(r"(?:把|将)?(?:刚才|上次|上一个)?的?(?:计算器|计算)?的?结果"
                    r"(?:写到|写入|追加到|填到|加到|放到)(?:刚才的?)?(?:文本编辑的?)?(?:文档|通知)(?:的)?(?:最后一行|末尾|结尾)",value):
        return dict(kind="append")
    return None


class OperationsEngine(DesktopEngine):
    def __init__(self, home, bridge, *, idle=900, planner=False, isolated=True):
        self.actions = {}
        self.planner = planner
        self.access = None
        self.turns = deque(maxlen=96)
        super().__init__(home, bridge, idle=idle, isolated=isolated)

    def _access(self):
        a = self.access
        if a and (time.monotonic() >= a.until or "freefall" in self.get("disabled")
                  or a.target != self.target("freefall")):
            self._close()
            return None
        return a if a and a.page == getattr(self.client, "page", None) else None

    def _close(self):
        if self.access:
            self.bridge.cancel(self.access.id)
            self.access.calc = self.access.doc = None
            eid = self.event("access.closed","已结束本页操作授权","desktop",f"end-operations:{self.access.id}")
            self.q("UPDATE inbox SET status='done',outcome='已处理' WHERE id=?", eid)
            self.access = None

    def active(self):
        # Expire before the HTTP handler compares the state ETag.
        self._access()
        return super().active()

    def set(self, key, value):
        super().set(key, value)
        if key == "disabled" and "freefall" in value:
            self._close()

    def _history(self, before=None, *, desktop=False):
        page = getattr(self.client,"page",None)
        a, grant = self._access(), self.active()
        for turn in reversed(self.turns):
            if not self.in_topic(turn.eid) or not page or turn.page!=page or turn.created<self.now-1800 or before and turn.eid>=before:
                continue
            if turn.agent=="freefall":
                if not desktop:
                    continue
                entry = self.actions.get(turn.tid)
                if not (a and entry and entry.access is a or grant and self.screen_grants.get(turn.tid)==grant.id):
                    continue
            if turn.answer:
                yield turn

    def _context(self, before, desktop):
        lines = []
        for turn in self._history(before,desktop=desktop):
            lines.append("用户："+turn.task[:700]+"\n助理："+turn.answer[:700])
            if len(lines)==4:
                break
        return "\n".join(reversed(lines))

    def recent_dialogue(self,before):
        return self._context(before,False) if self.planner else super().recent_dialogue(before)

    def local_dialogue(self,before,context):
        return self._context(before,True) if self.planner else context

    def chat(self,data,key):
        self._route(data,key)
        if self.planner and getattr(self.client,"page",None):
            # Keep only published answers. Progress reports, files, approvals,
            # failed jobs and model traces never become implicit task inputs.
            row = self.one("""SELECT i.id eid,i.ticket tid,i.body task,i.created,t.agent,o.body answer
                            FROM inbox i LEFT JOIN tickets t ON t.id=i.ticket
                            LEFT JOIN outbox o ON o.event=i.id AND o.purpose='answer' AND o.published IS NOT NULL
                            WHERE i.dedup=? AND i.kind='user.message'""",key)
            if row:
                self.turns.append(SimpleNamespace(**row,page=self.client.page,value=None))

    def _route(self, data, key):
        task = text(data.get("text"), 12000)
        reference = None
        if "planner" in data:
            if (not self.planner or data["planner"] is not True or
                    set(data) - {"text","planner","request_id"} or task.startswith("@")):
                raise ValueError("请在桌面操作中单独发送目标，不要附加文件或其他成员。")
            intent = dict(kind="planner",goal=text(task,900))
        elif self.planner:
            return super().chat(data,key)
        else:
            intent = plan(task) if set(data) <= {"text","request_id"} else None
        if not intent:
            return super().chat(data, key)
        page = getattr(self.client, "page", None)
        if not page or "freefall" in self.get("disabled"):
            raise ValueError("请在本机对话页启用窗口助手。")
        if self.one("SELECT id FROM tickets WHERE agent='freefall' AND stage IN ('approval','queued','working')"):
            raise ValueError("请先完成或停止当前窗口任务。")
        a = self._access()
        if intent["kind"] == "append" and (not a or not a.calc or not a.doc):
            raise ValueError("请在本页先完成计算和会议通知，再把结果写入文档。")
        eid = self.event("user.message", task, "desktop", key)
        if a:
            a.until = time.monotonic() + self.idle
            tid = self.queue_direct(eid, task, "freefall", task, "沿用本页的计算器与测试文档操作授权")
        else:
            self.evaluate(eid, "H2", "首次操作需核对应用和文档范围")
            tid = self.delegate(eid, task, "freefall", prepared=task)
            msg = "允许操作系统计算器及 Relay 新建的文本编辑测试文档吗？"
            self.q("UPDATE inbox SET body=? WHERE ticket=? AND kind='task.question'", msg, tid)
            self.q("UPDATE outbox SET body=? WHERE ticket=? AND purpose='question'", msg, tid)
        self.actions[tid] = SimpleNamespace(page=page,plan=intent,access=a,reference=reference,expires=time.monotonic()+self.idle)
        self.sources[tid] = {"calc":"计算器","draft":"文本编辑","append":"计算器 → 文本编辑","planner":"Freefall Planner","screen":"计算器"}[intent["kind"]]

    def progress(self, event):
        # Only status and counters reach the page. Never publish model traces,
        # keystrokes, selected text, or the frame itself.
        tid, attempt = map(int,event["id"].split(":"))
        with self.tx():
            entry = self.actions.get(tid)
            if not self.planner or not entry or entry.access is not self.access:
                return
            t = self.ticket(tid)
            if t["attempt"]!=attempt or t["stage"]!="working":
                return
            app = {"Calculator":"计算器","TextEdit":"文本编辑"}.get(event.get("app"))
            frame = event.get("frame")
            if app and type(frame) is int and 0<frame<=32:
                entry.phase = f"{app} · 已观察 {frame} 帧"
                self.q("UPDATE inbox SET body=? WHERE ticket=? AND kind='task.progress'",entry.phase,tid)

    def decide(self, tid, choice, key, review):
        if choice == "end_operations":
            a = self._access()
            if not a or type(review) is not int or a.id != review:
                raise ValueError("操作权限已失效。")
            self._close()
            return
        entry = self.actions.get(tid) if type(tid) is int else None
        if not entry:
            return super().decide(tid,choice,key,review)
        if choice in ("stop","reject"):
            return super().decide(tid,choice,key,review)
        if (entry.page != getattr(self.client,"page",None)
                or entry.expires <= time.monotonic() or self.ticket(tid)["stage"] != "approval"):
            raise ValueError("只能在原页面授权本次操作，请取消已过期的请求。")
        if entry.plan["kind"]=="screen" and choice in ("session","once"):
            super().decide(tid,choice,key,review)
            del self.actions[tid]
            return
        if choice != ("plan_session" if self.planner else "operate"):
            raise ValueError("请核对本次授权范围。")
        Engine.decide(self,tid,"approve",key,review)
        self.revoke()
        self._close()
        eid = self.review(review)["approved_by"]
        self.q("UPDATE inbox SET body=? WHERE id=?", "允许本页操作计算器和 Relay 测试文档", eid)
        self.access = entry.access = SimpleNamespace(page=entry.page, id=eid, until=time.monotonic()+self.idle,
                                                      target=self.target("freefall"), calc=None, doc=None, previous="",window=None)

    def execute(self, job):
        tid = job["id"]
        if job["agent"] != "freefall" or tid not in self.actions:
            return super().execute(job)
        with self.camera:
            with self.lock:
                entry = self.actions[tid]
                a = entry.access
                t = self.ticket(tid)
                if (not a or a is not self.access or a.until <= time.monotonic() or t["stage"]!="working"
                        or job["attempt"]!=t["attempt"] or job["prompt"]!=t["prompt"]
                        or job["approved_target"]!=a.target or a.target!=self.target("freefall")
                        or (entry.plan.get("goal")!=t["prompt"] if self.planner else plan(t["prompt"])!=entry.plan)):
                    raise ValueError("任务已停止或操作授权已失效。")
                payload = dict(entry.plan)
                if self.planner:
                    payload["document"] = a.doc
                    if entry.reference:
                        payload["reference"] = entry.reference
                elif payload["kind"]=="calc":
                    a.calc = None
                elif payload["kind"]=="draft":
                    a.doc = None
                else:
                    if not a.calc or not a.doc:
                        raise ValueError("计算或文档状态已变化。")
                    payload.update(a.calc, **a.doc)
                    a.doc = None
                job_id = f"{tid}:{job['attempt']}"
                if payload["kind"]=="screen":
                    receiver = self.bridge.dispatch(job_id,lane="screen",grant=a.id,prompt=t["prompt"],
                                                    window=a.window,previous=a.previous)
                else:
                    receiver = self.bridge.dispatch(job_id, lane="operate", grant=a.id, operation=payload)
            reply = self.bridge.receive(job_id, receiver)
            with self.lock:
                if (self.ticket(tid)["stage"]!="working" or a is not self.access or a.until<=time.monotonic()
                        or a.target!=self.target("freefall")):
                    raise ValueError("已停止操作。请检查当前应用，已执行的步骤不会自动撤销。")
                if payload["kind"]=="screen":
                    if not reply.get("ok"):
                        if reply.get("windowLost"):
                            self._close()
                        raise ValueError(reply["body"])
                    entry.receipt = reply
                    return reply["body"]
                if not reply.get("ok") or reply.get("verified")!=payload["kind"]:
                    raise ValueError(reply.get("body","操作结果未经核验，未重试。") if not reply.get("ok")
                                     else "操作结果未经核验，未重试。")
                if self.planner and not (isinstance(reply.get("receipt"),dict) and
                        0 < reply["receipt"].get("turns",0) <= 12 and 0 < reply["receipt"].get("frames",0) <= 32):
                    raise ValueError("缺少规划与窗口回读记录。")
                entry.receipt = reply["receipt"]
                return reply["body"]

    def finish(self, tid, result, success, *, attempt=None):
        current = self.ticket(tid)
        super().finish(tid,result,success,attempt=attempt)
        if (not success or current["stage"]!="working" or attempt is not None and current["attempt"]!=attempt
                or self.ticket(tid)["stage"]!="done"):
            return
        entry = self.actions.get(tid)
        turn = next((v for v in reversed(self.turns) if v.tid==tid),None)
        if turn and turn.agent in ("freefall","local"):
            turn.answer = result
        if entry and entry.access is self.access and self.access and hasattr(entry,"receipt"):
            if entry.plan["kind"]=="screen":
                self.access.window = entry.receipt["window"]
                self.access.calc = True
                self.access.previous = entry.receipt.get("hint","")
                if self.access.previous:
                    self.markers[tid] = dict(hint=self.access.previous,guide=entry.receipt["guide"])
            elif self.planner:
                self.access.doc = entry.receipt.get("document")
                if entry.receipt.get("number"):
                    self.access.calc = True
                if turn:
                    turn.value = entry.receipt.get("number") or entry.receipt.get("content")
            elif entry.plan["kind"]=="calc":
                self.access.calc = entry.receipt
            else:
                self.access.doc = entry.receipt if entry.plan["kind"]=="draft" else None
            del entry.receipt

    def state(self):
        with self.lock:
            a = self._access()
            state = super().state()
            if self.planner:
                state["calculator"]["picker"] = False
            if self.planner and a:
                state["calculator"]["markers"].update({tid:self.markers[tid] for tid,v in self.actions.items()
                                                        if v.access is a and tid in self.markers})
            state["operations"] = dict(grant=a.id if a else None, planner=self.planner, canAppend=bool(a and a.calc and a.doc),
                tasks={tid:dict(kind=v.plan["kind"],phase=getattr(v,"phase",None),mine=v.page==getattr(self.client,"page",None),
                                reference=v.reference if not v.access and v.page==getattr(self.client,"page",None) else None)
                       for tid,v in self.actions.items()})
            return state

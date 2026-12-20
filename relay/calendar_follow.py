"""A local reminder can follow one explicitly chosen occurrence of a read-only event."""
import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta

from . import watch


def digest(*fields):
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def lead_minutes(body):
    """Candidates only. A person has to select the rule before it can affect a reminder."""
    found = re.findall(r"(?:提前|前)\s*(半小时|一小时|一个小时|两小时|\d+\s*(?:分钟|小时))", body)
    if len(found) != 1 or re.search(r"不要|不用|别再|取消|不必|不需要|[?？]", body):
        return
    value = found[0]
    if value[0].isdigit():
        n = int(re.match(r"\d+", value)[0]) * (60 if value.endswith("小时") else 1)
    else:
        n = {"半小时":30,"一小时":60,"一个小时":60,"两小时":120}[value]
    return n if 0 < n <= 1440 else None


def revision():
    return secrets.token_hex(16)


class CalendarFollow:
    def calendar_ready(self):
        c = self.connection("calendar")
        return c if (c and c["observe"] and not c["error"] and c["expires"] > self.now
                     and self.calendar_loaded and 0 <= self.now-c["synced"] <= 600) else None

    def occurrences(self):
        """Do not expose provider identifiers, or infer identity from a mutable title/time."""
        c = self.calendar_ready()
        if not c:
            return []
        grouped = {}
        for e in self.agenda:
            if e.get("uid"):
                grouped[e["uid"]] = grouped.get(e["uid"],0)+1
        rows = []
        for e in self.agenda:
            row = dict(title=e["title"],start=e["start"],end=e["end"])
            uid = e.get("uid")
            if uid and grouped[uid] == 1 and not e.get("allDay"):
                row["ref"] = digest(c["account"],uid)
                row["version"] = digest(c["generation"],row)
            rows.append(row)
        return rows

    def reminder_rules(self):
        for m in reversed(self.active_notes()):
            minutes = lead_minutes(m["body"])
            if minutes:
                # Preserve the identity of existing permanent reminder links during migration.
                base={k:m[k] for k in ("id","body","created","source")}
                if m["expires"] is not None:
                    base.update(expires=m["expires"],revision=m["revision"])
                yield dict(note=m["id"],minutes=minutes,version=digest(base))

    def bind_calendar(self, fid, data):
        if not isinstance(data, dict) or type(data.get('due')) is not int:
            raise ValueError("请选择要留意的日程。")
        event = next((x for x in self.occurrences() if x.get("version") and x["version"]==data.get("version")),None)
        f = self.one("SELECT * FROM follows WHERE id=?",fid)
        minutes = data.get("minutes")
        if (not event or not f or f["kind"]!="reminder" or f["cadence"] or f["status"]!="active"
                or type(minutes) is not int or not 1 <= minutes <= 1440 or
                not self.now < f["due"] == event["start"]-60*minutes or f["due"]!=data.get("due")):
            raise ValueError("日程或提醒已改变，请重新选择未来的单次提醒。")
        rule = None
        if data.get("rule"):
            rule = next((r for r in self.reminder_rules() if r["version"]==data["rule"] and r["minutes"]==minutes),None)
            if not rule:
                raise ValueError("偏好已改变，请重新确认提前量。")
        if self.one("SELECT 1 FROM calendar_follows WHERE follow=? OR ref=?",fid,event["ref"]):
            raise ValueError("这项日程或提醒已经关联，请先检查原来的提醒。")
        self.q("""INSERT INTO calendar_follows
            (follow,ref,baseline,seen,minutes,note,rule,revision)
            VALUES(?,?,?,?,?,?,?,?)""",fid,event["ref"],event["start"],event["start"],minutes,
            rule and rule["note"], rule and rule["version"],revision())

    def related_arrangements(self,link,event):
        low=min(link["due"],event["start"]-link["minutes"]*60)
        high=max(link["baseline"],event["start"])
        result=[]
        for x in self.occurrences():
            if (not x.get("ref") or x["ref"]==event["ref"] or x["end"]<=low or x["start"]>=high
                    or x["start"]<self.now):
                continue
            identity=digest("nearby",link["follow"],x["ref"])
            if self.one("SELECT 1 FROM attention WHERE signature=? AND muted_until>?",identity,self.now):
                continue
            result.append(dict(key=identity,title=x["title"][:80],at=x["start"],version=x["version"]))
        return result[:3]

    def retire_calendar_notice(self, fid):
        self.q("UPDATE attention_windows SET handled=? WHERE follow=? AND handled IS NULL",self.now,fid)
        self.q("""UPDATE outbox SET exit='silent',reason='安排已变化，撤回未发布建议'
            WHERE exit='digest' AND published IS NULL AND event IN
            (SELECT id FROM inbox WHERE source='mori.calendar' AND follow=?)""",fid)

    def unbind_calendar(self, fid):
        self.retire_calendar_notice(fid)
        self.q("DELETE FROM calendar_follows WHERE follow=?",fid)

    def calendar_guards(self):
        # A queued digest must not replay a suggestion that is no longer usable.
        for x in self.calendar_changes():
            if x.get("error"):
                self.retire_calendar_notice(x["follow"])

    def calendar_rows(self):
        return self.rows("""SELECT c.*,f.due,f.status FROM calendar_follows c
                        JOIN follows f ON f.id=c.follow ORDER BY f.due""")

    def calendar_changes(self):
        events = {e["ref"]:e for e in self.occurrences() if e.get("ref")}
        rules = {x["version"] for x in self.reminder_rules()}
        result = []
        for b in self.calendar_rows():
            fid = b["follow"]
            if b["status"]!="active" or b["due"]<=self.now:
                continue
            e = events.get(b["ref"])
            item = dict(follow=fid,ref=b["ref"],due=b["due"],minutes=b["minutes"],note=b["note"],
                        revision=b["revision"],notice=b["notice"],baseline=b["baseline"])
            result.append(item)
            if not e:
                item["error"] = "日程未同步、已移除或无法唯一识别，请在飞书核实。原提醒保留。"
                continue
            item.update(start=e["start"],title=e["title"],target=e["start"]-b["minutes"]*60,
                        calendarVersion=e["version"])
            item["deadline"]=min(item["target"],b["due"])
            item["related"]=self.related_arrangements(b,e)
            if b["note"]:
                note=self.one("SELECT body FROM memory WHERE id=?",b["note"])
                if note and b["rule"] in rules:
                    item["preference"]=note["body"][:250]
            if b["rule"] and b["rule"] not in rules:
                item["error"] = "原偏好已到期、修改或删除，请重新核对提醒时间。"
                continue
            if e["start"]!=b["seen"] or item["target"]<=self.now:
                item["error"] = "无法按原提前量调整，请核对日程并手动修改。"
                continue
            if b["baseline"]!=e["start"] and b["due"]!=item["target"]:
                item["pending"] = True
            elif b["choice"]:
                item.update(choice=b["choice"],oldDue=b["old_due"],oldStart=b["old_start"])
                item["undo"] = b["old_due"]>self.now
            item["signature"] = digest(e["version"],b,item["related"])
        return result

    def calendar_refresh(self):
        """Publish through the normal attention budget. A changed occurrence invalidates old buttons."""
        events = {e["ref"]:e for e in self.occurrences() if e.get("ref")}
        rules = {r["version"] for r in self.reminder_rules()}
        for b in self.calendar_rows():
            fid = b["follow"]
            if b["status"]!="active" or b["due"]<=self.now:
                self.unbind_calendar(fid)
                continue
            e = events.get(b["ref"])
            start = e["start"] if e else 0
            if start==b["seen"]:
                continue
            self.retire_calendar_notice(fid)
            oid = None
            rev=revision()
            target=start-b["minutes"]*60
            deadline=min(target,b["due"])
            if (start and start!=b["baseline"] and target!=b["due"] and deadline>self.now
                    and (not b["rule"] or b["rule"] in rules)):
                at = datetime.fromtimestamp(start).strftime("%m-%d %H:%M")
                old=datetime.fromtimestamp(b["due"]).strftime("%H:%M")
                new=datetime.fromtimestamp(target).strftime("%H:%M")
                diff=(start-b["baseline"])//60
                direction="提前" if diff<0 else "推迟"
                message=(f"飞书日历「{e['title'][:100]}」{direction}了 {abs(diff)} 分钟，改到 {at}。"
                         f"按提前 {b['minutes']} 分钟的约定，要把本机提醒从 {old} 改到 {new} 吗？")
                nearby=self.related_arrangements(b,e)
                if nearby:
                    other=nearby[0]
                    message+=" 同一时段还有 "+datetime.fromtimestamp(other["at"]).strftime("%H:%M")+" 的「"+other["title"]+"」，请确认是否受影响。"
                eid = self.event("calendar.change",message,"mori.calendar",revision(),
                                 thread=f"calendar-{fid}",follow=fid)
                now=datetime.fromtimestamp(self.now)
                morning=now.replace(hour=8,minute=0,second=0,microsecond=0)
                if morning<=now:
                    morning+=timedelta(days=1)
                urgent=(self.get("urgent_calendar") and self.get("quiet") and now.hour not in range(8,22)
                        and deadline<=morning.timestamp() and self.used(self.now-3600)<3
                        and self.used(self.midnight())<self.get("limit"))
                oid = self.emit(eid,"alert",message,active=True,must=urgent,
                                reason="已允许早于简报的日历变更例外" if urgent else "")
                watch.window(self,oid,fid,rev,deadline,urgent)
            self.q("""UPDATE calendar_follows SET seen=?,revision=?,notice=?,choice=NULL,
                      old_due=NULL,old_start=NULL WHERE follow=?""",start,rev,oid,fid)

    def calendar_decision(self,d):
        fid,op = d.get("follow"),d["op"]
        if type(fid) is not int:
            raise ValueError("需要指定本机提醒。")
        if op=="bind":
            self.bind_calendar(fid,d)
            return
        item = next((x for x in self.calendar_changes() if x["follow"]==fid),None)
        if not item or item["revision"]!=d.get("revision"):
            raise ValueError("这条提醒已更新，请查看最新时间。")
        if op=="unlink":
            self.unbind_calendar(fid)
            return
        if not item.get("signature") or item["signature"]!=d.get("signature"):
            raise ValueError("日程或偏好已更新，请重新核对。")
        if op=="dismiss_related":
            x=next((r for r in item.get("related",[]) if r["key"]==d.get("key")),None)
            if not x:
                raise ValueError("关联已改变。")
            self.q("INSERT OR REPLACE INTO attention VALUES(?,?)",x["key"],max(x["at"],item["start"]))
            return
        if op in ("adjust","keep") and item.get("pending"):
            due = item["target"] if op=="adjust" else item["due"]
            self.q("""UPDATE calendar_follows SET baseline=seen,old_start=baseline,
                     old_due=?,choice=?,revision=? WHERE follow=?""",item["due"],op,revision(),fid)
        elif op=="undo" and item.get("undo"):
            due = item["oldDue"]
            self.q("""UPDATE calendar_follows SET baseline=old_start,choice=NULL,old_due=NULL,
                    old_start=NULL,revision=? WHERE follow=?""",revision(),fid)
        else:
            raise ValueError("决定已失效，请查看最新提醒。")
        self.retire_calendar_notice(fid)
        self.q("UPDATE follows SET due=? WHERE id=?",due,fid)
        self.q("UPDATE appointments SET anchor=? WHERE follow=?",due,fid)

"""Goal-scoped interaction shared by the ordinary server and Mori desktop."""
from datetime import datetime, timedelta
import json
import re
import threading

from .links import Links, label_time
from .continuity import Continuity
from . import context as personal_context, suggestions
from .feishu import APPS

NUMBER = r"(?:\d{1,2}|[零〇一二两三四五六七八九十]{1,3})"
DAY = (r"今天|明天|后天|每天|工作日|每个工作日|(?:每|下|本)?周[一二三四五六日天]|"
       r"明早|明晚|今晚|今早|(?:\d{4}年)?\d{1,2}月\d{1,2}[日号]|\d{4}-\d{1,2}-\d{1,2}")
CLOCK = re.compile(rf"(?<![\d:：])(?:(?P<day>{DAY})\s*)?(?:(早上|上午|中午|下午|晚上|凌晨)\s*)?"
                   rf"({NUMBER})\s*(?:[:：](\d\d)|点(?:\s*(半|{NUMBER})分?)?)\s*提醒我[：:,，\s]*(.+)", re.S)
DELAY = re.compile(r"(?<![\d.])(\d{1,5})\s*(秒|分钟|小时)后\s*提醒我[：:,，\s]*(.+)", re.S)
DAYS = "一二三四五六日"
QUOTES=re.compile(r'「[^」]*」|“[^”]*”|『[^』]*』|"[^"]*"|\x60[^\x60]*\x60|《[^》]*》',re.S)


def next_date(now, anchor, cadence):
    old = datetime.fromtimestamp(anchor)
    pos = datetime.fromtimestamp(now).replace(hour=old.hour, minute=old.minute, second=old.second, microsecond=0)
    while (pos.timestamp() <= now or cadence == "weekdays" and pos.weekday() >= 5
           or cadence == "weekly" and pos.weekday() != old.weekday()):
        pos += timedelta(days=1)
    return int(pos.timestamp())


def clock_number(token):
    digits="零一二三四五六七八九"
    token=token.replace("两","二").replace("〇","零")
    if token.isdecimal():
        return int(token)
    if len(token)==1 and token in digits:
        return digits.index(token)
    if re.fullmatch("零[一二三四五六七八九]",token):
        return digits.index(token[1])
    if re.fullmatch("[一二三四五六七八九]?十[一二三四五六七八九]?",token):
        a,b=token.split("十")
        return (digits.index(a) if a else 1)*10+(digits.index(b) if b else 0)
    raise ValueError("请核对提醒时间，例如明早 09:15。")


def reminder_time(match,now):
    day,period,hour,minute,part,_=match.groups()
    if day in ("明早","明晚","今早","今晚"):
        if period:
            raise ValueError("有两个时段，请核对提醒时间。")
        period="上午" if day.endswith("早") else "晚上"
        day="明天" if day.startswith("明") else "今天"
    hour=clock_number(hour)
    minute=30 if part=="半" else clock_number(minute or part or "0")
    if (hour>23 or minute>59 or (period in ("上午","早上","凌晨") and hour>12) or
            (period in ("下午","晚上","中午") and hour==0) or period=="晚上" and hour==12 or period=="中午" and not (hour in (1,2) or 11<=hour<=14)):
        raise ValueError("请用 24 小时制确认提醒时间，例如明天 18:30。")
    if (period in ("下午","晚上") and hour<12) or (period=="中午" and 1<=hour<=2):
        hour+=12
    if period=="凌晨" and hour==12:
        hour=0
    moment=datetime.fromtimestamp(now).replace(hour=hour,minute=minute,second=0,microsecond=0)
    cadence=""
    if day and "周" in day:
        delta=DAYS.index(day[-1].replace("天","日"))-moment.weekday()
        if day.startswith("下") or (not day.startswith("本") and
                (delta<0 or delta==0 and moment.timestamp()<=now)):
            delta+=7
        moment+=timedelta(days=delta)
        cadence="weekly" if day.startswith("每") else ""
    elif day in ("明天","后天"):
        moment+=timedelta(days=1 if day=="明天" else 2)
    elif day and day[0].isdigit():
        fields=list(map(int,re.findall(r"\d+",day)))
        year,month,date=fields if len(fields)==3 else [moment.year,*fields]
        try:
            moment=moment.replace(year=year,month=month,day=date)
        except ValueError:
            raise ValueError("请核对提醒日期。") from None
    elif day!="今天":
        cadence={"每天":"daily","工作日":"weekdays","每个工作日":"weekdays"}.get(day,"")
        if moment.timestamp()<=now:
            moment+=timedelta(days=1)
        while cadence=="weekdays" and moment.weekday()>=5:
            moment+=timedelta(days=1)
    due=int(moment.timestamp())
    if datetime.fromtimestamp(due)!=moment:
        raise ValueError("当天没有这个本地时刻，请重新确认。")
    return due,cadence


def reminder_example(masked):
    """Negated, hypothetical and quoted requests cannot create a timer."""
    before,_,after=masked.partition("提醒我")
    return bool(re.search(r"不要|不必|不需要|无需|不用|不许|禁止|取消|撤销|别(?:再|在|帮我|给我|到|设|提醒|通知|叫我)|"
                          r"例如|假如|举例|比如|如果|假设|如何|怎么|能否解释|会不会|据说|他说|她说|示例|转述|之前让你|上次让你",
                          before)
                or re.search(r"的意思|(?:过|了)(?:没|吗|没有)|[吗么][？?]?\s*$",after)
                or any(q in masked for q in ("「","“","『",'"',chr(96))))


def instruction(body, now):
    """Extract a user's explicit reminder, without deciding which agent does the work."""
    original=body
    # Mask quoted examples, file contents and titles only for locating the command.
    # Preserve their exact characters in both the task and the reminder title.
    masked=QUOTES.sub(lambda m:"_"*len(m[0]),body)
    if "提醒我" not in masked:
        return original,None
    if reminder_example(masked):
        return original,None
    match = DELAY.search(masked) or CLOCK.search(masked)
    if not match:
        return original,None
    if masked.count("提醒我")>1:
        raise ValueError("发现多项提醒，请逐条确认时间与内容。")
    prefix=original[:match.start()]
    prefix=prefix.rstrip()
    if prefix.endswith(("别","不要","不","取消","关闭","示范")):
        return original,None
    # Avoid interpreting a suffix of an unsupported date, range or relative duration.
    if re.search(r"(?:\d|[零一二两三四五六七八九十]|凌晨|上午|早上|晚上|下午|中午|大|月|号|星期.|周.|明早|明天|后天|今天|点|分钟|小时|[-/])$",prefix):
        raise ValueError("没有识别完整的提醒时间，请单独确认日期和时刻。")
    goal=prefix.rstrip("，,。；; \n")
    if re.fullmatch(r"(?:好|请|麻烦|能否|可以|你|帮我|帮忙|替我|先|给我|请你|为我|在|哦)+",goal.strip()):
        goal=""
    cadence = ""
    if match.re is DELAY:
        count, unit, title = match.groups()
        due = now + int(count)*{"秒":1, "分钟":60, "小时":3600}[unit]
    else:
        title=match[6]
        due,cadence=reminder_time(match,now)
    raw_title=original[-len(title):]
    # A reminder can precede an independent task. Never treat the remaining
    # imperative as the reminder's title, or execute instructions inside a quote.
    split=re.search(r"[。！？；;\n]\s*(?=\S)|[，,]\s*(?=(?:现在|顺便|另外|接着|再请|还请|然后请|同时请))",title)
    if split:
        tail=raw_title[split.end():].strip()
        if tail:
            goal="。".join(filter(None,(goal,tail)))
            raw_title=raw_title[:split.start()]
    title=raw_title.strip("。 ")
    if not title:
        raise ValueError("请给出明确的提醒内容。")
    return goal,dict(kind="reminder",title=title,due=due,cadence=cadence)


class Personal(Continuity, Links):
    def init_personal(self):
        self.scope = threading.local()
        self.init_links()

    def in_topic(self, eid):
        topic = getattr(self.scope, "topic", None)
        if not topic:
            return True
        return bool(self.one("SELECT event FROM turns WHERE event=? AND topic=?", eid, topic))

    def topic_context(self, *, with_sources=False):
        topic = getattr(self.scope, "topic", None)
        if not topic:
            return ("",[]) if with_sources else ""
        pairs = self.rows("""SELECT i.id,i.body question,o.body answer FROM turns u JOIN inbox i ON i.id=u.event
            JOIN tickets t ON t.id=i.ticket JOIN outbox o ON o.ticket=t.id
            WHERE u.topic=? AND t.stage='done' AND t.agent NOT IN ('action','freefall') AND o.published IS NOT NULL
            AND o.purpose='result' AND u.source='' AND NOT EXISTS(SELECT 1 FROM tool_origins g WHERE g.event=i.id) AND NOT EXISTS(SELECT 1 FROM invalid_context x WHERE x.event=i.id) AND NOT EXISTS
            (SELECT 1 FROM attachments a WHERE a.event=u.event)
            ORDER BY o.id DESC LIMIT 3""", topic)
        body="\n".join("用户："+r["question"][:600]+"\n助理："+r["answer"][:900] for r in reversed(pairs))
        return (body,[r["id"] for r in pairs]) if with_sources else body

    def personal_state(self):
        return dict(**self.link_state(), evidence=personal_context.state(self), candidates=suggestions.state(self),
                    background=personal_context.eligible(self) if getattr(self,"gateway",None) else [],
                    turns=self.rows("SELECT * FROM turns ORDER BY event"),
                    appointments=self.rows("SELECT * FROM appointments"),
                    pending=[dict(p, choices=[x for x in json.loads(p["choices"])
                        if x["id"] in self.picks and self.picks[x["id"]]["expires"] > self.now])
                        for p in self.rows("SELECT * FROM pending_material ORDER BY created")],
                    separate=[x["topic"] for x in self.rows("SELECT topic FROM separate_topics")],
                    connectorHome=str(self.home), learning=self.get("learning"))

    def purge_source(self, app):
        for row in self.rows("SELECT DISTINCT topic FROM turns WHERE instr('+'||source||'+','+'||?||'+')>0", app):
            topic = row["topic"]
            ids = [x["ticket"] for x in self.rows("SELECT i.ticket FROM inbox i JOIN turns t ON i.id=t.event WHERE t.topic=? AND i.ticket IS NOT NULL", topic)]
            for tid in ids:
                t = self.ticket(tid)
                if t["stage"] not in ("done", "failed", "cancelled"):
                    raise ValueError("请先停止仍在使用这份资料的任务，再清除副本。")
                self.q("UPDATE reviews SET prompt='[已清除]' WHERE ticket=?", tid)
                self.q("DELETE FROM desktop_receipts WHERE delivery IN (SELECT id FROM outbox WHERE ticket=?)", tid)
                self.q("UPDATE tickets SET prompt='',result='[已清除]' WHERE id=?", tid)
                self.q("UPDATE inbox SET body='[已清除]' WHERE ticket=? AND kind LIKE 'task.%'", tid)
                self.q("UPDATE outbox SET body='[已清除]' WHERE ticket=?", tid)
            self.q("DELETE FROM attachments WHERE event IN (SELECT event FROM turns WHERE topic=?)", topic)
            self.q("UPDATE turns SET label='已清除' WHERE topic=? AND source<>''", topic)
            if hasattr(self, "turns"):
                for turn in self.turns:
                    if turn.tid in ids:
                        turn.answer = None

    def clear_memory(self, mid):
        if not self.one("SELECT id FROM memory WHERE id=?", mid):
            raise ValueError("这条偏好已失效。")
        personal_context.retire(self,mid)
        if self.fts:
            self.q("DELETE FROM memory_search WHERE ref=?", "note:"+str(mid))
        self.q("DELETE FROM memory WHERE id=?", mid)
        self.q("UPDATE turns SET note=NULL WHERE note=?", mid)

    def remember(self, topic, body):
        last = self.one("SELECT note FROM turns WHERE topic=? AND note IS NOT NULL ORDER BY event DESC LIMIT 1", topic)
        old=last and next((m for m in self.active_notes() if m["id"]==last["note"]),None)
        if body.strip("。 ") in ("忘掉这条", "忘记这条", "撤销这条") and old:
            self.clear_memory(old["id"])
            return None, "已经忘记。原对话仍可查找。"
        change = re.fullmatch(r"改成\s*(\d+\s*分钟|半小时|一小时)[。]?", body)
        if change and old:
            note = re.sub(r"\d+\s*分钟|半小时|一小时", change[1], old["body"], count=1)
            if note != old["body"]:
                self.save_note(note,"对话",old["id"],expires=old["expires"])
                return old["id"], "已更新偏好 · " + note
        if re.match(r"^(?:以后(?!.*[？?])|(?:请)?记(?:住|一下)[：:,，\s]*)", body):
            note = re.sub(r"^(?:请)?记(?:住|一下)[：:,，\s]*", "", body).strip()
            if not note or len(note)>2000 or re.search(r"密码|密钥|验证码|token|api.?key|sk-[\w-]{12}", note, re.I):
                return None, "没有保存。请只提供不含敏感信息的简短偏好。"
            if personal_context.ONCE.match(note):
                return None, "这次例外没有记为长期偏好。请在本次安排中指定。"
            return self.save_note(note, "对话"), "已记住 · " + note
        return None, None

    def acknowledge(self, key, body, message):
        eid = self.event("user.message", body, "desktop", key)
        self.evaluate(eid, "H0", "仅在本机处理")
        self.emit(eid, "answer", message)
        return eid

    def bind_turn(self, eid, topic, work=False, note=None, source="", label=""):
        self.q("INSERT INTO turns VALUES(?,?,?,?,?,?)", eid, topic, int(work), note, source, label)
        self.q("INSERT OR IGNORE INTO excluded_memory VALUES(?)", eid)
        suggestions.capture(self,eid)

    def personal_chat(self, data, key, picked, plan=None):
        topic = data.get("topic")
        if topic is None:
            return self.chat(data, key)
        if not isinstance(topic,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", topic):
            raise ValueError("无效事项。")
        data = dict(data)
        proposal = self.apply_topic(data, key, plan)
        if proposal:
            return proposal
        topic = data["topic"]
        self.scope.topic = topic
        try:
            if self.separate(topic):
                if (set(data)-{"request_id","text","topic","model_version"} or
                        data.get("model_version","local")!="local" or not getattr(self,"planner",False)
                        or data.get("text","").strip().startswith("@")):
                    raise ValueError("本条已关闭历史关联，仅支持本机文字。")
                self.chat({k:v for k,v in data.items() if k!="topic"}, key)
                row = self.one("SELECT id FROM inbox WHERE source='desktop' AND dedup=?",key)
                self.bind_turn(row["id"], topic)
            else:
                self.goal_turn(data, key, topic, picked)
            return dict(topic=topic)
        finally:
            self.scope.topic = None
            self.scope.material = None
            self.scope.alarm = None

    def goal_turn(self, data, key, topic, picked):
        from .engine import text
        d = dict(data)
        d.pop("topic")
        body = text(d.get("text"), 12000)
        requested = d.pop("resources", [])
        linked = d.pop("linked", False) is True
        if linked and (not isinstance(requested,list) or len(requested)!=1):
            raise ValueError("只选择一条群消息及其引用的文档。")
        resolution = d.pop("resolve", False)
        pending = self.one("SELECT * FROM pending_material WHERE topic=?", topic)
        if pending and not resolution:
            raise ValueError("先选择资料，或选择使用已有信息。")
        if resolution and not pending:
            raise ValueError("这项选择已经处理。")
        if pending:
            body = pending["goal"]
            self.q("DELETE FROM pending_material WHERE topic=?", topic)
        structured = set(d) - {"text","model_version","request_id","attachment"}
        goal, alarm = (body, None) if structured or pending else instruction(body, self.now)
        if not structured and not requested and not alarm and not pending and not d.get("attachment"):
            mid, receipt = self.remember(topic, body)
            if receipt:
                self.bind_turn(self.acknowledge(key, body, receipt), topic, note=mid)
                return
            weekly = re.fullmatch(r"(每天|(?:每个)?工作日|每周[一二三四五六日])\s*(?:(\d{1,2})[:：](\d\d)\s*)?((?:整理|总结|汇总|生成|准备|简报).+|简报)", body)
            if weekly:
                day, h, minute, title = weekly.groups()
                _, alarm = instruction(day+(h or "08")+":"+(minute or "00")+"提醒我"+title, self.now)
                alarm.update(job=title)
                goal = ""
            watch = re.fullmatch(r"这两天(?:帮我)?(?:盯一下|盯着|关注)\s*(.+)", body)
            if watch:
                alarm = dict(title=watch[1], kind="watch", due=self.now+172800)
                goal = ""
        if alarm and not goal:
            d["follow"] = alarm
        if alarm and goal:
            d["text"] = goal
        choices = []
        source = label = ""
        if requested:
            if structured or d.get("attachment") or goal.startswith("@") or not goal:
                raise ValueError("应用资料只能用于本机分析，请单独提交目标和资料。")
            if not isinstance(requested,list) or len(requested) > 8:
                raise ValueError("一次最多比较八个候选。")
            for rid in requested:
                ref = self.picks.get(rid)
                if not ref or ref["expires"] <= self.now:
                    raise ValueError("资料选择已过期，请重新选择。")
                self.check_pick(rid, linked)
                r = ref["row"]
                choices.append(dict(id=rid, app=ref["app"], title=r["title"], time=r["time"], owner=r.get("owner")))
            if len(choices)==1:
                if not picked or self.picks[requested[0]] is not picked[0]:
                    raise ValueError("请重新选择资料。")
                source = picked[0]["app"]
                label = APPS[source]+" · "+choices[0]["title"]
                if choices[0]["time"]:
                    label += " · "+label_time(choices[0]["time"])
                if linked:
                    source = "im+docs"
                    label = "\n".join(picked[2])
                d["attachment"] = dict(name=re.sub(r"[/\\\r\n]", "-", label[:160]), body=picked[1])
        previous = self.one("SELECT * FROM turns WHERE topic=? AND source<>'' ORDER BY event DESC LIMIT 1", topic)
        need_file = (not previous and not requested and not structured and not pending and not d.get("attachment")
                     and not goal.startswith("@") and re.search(r"(核对|检查|审核|整理).{0,30}(清单|评审材料|评审的材料)", goal))
        if len(choices)>1 or need_file:
            self.q("INSERT INTO pending_material VALUES(?,?,?,?)", topic, goal, json.dumps(choices), self.now)
            eid = self.acknowledge(key, body, "需要选定依据，才会读取正文。" if choices else "还缺核对材料。可以选一份资料，也可以先用已有信息。")
            self.bind_turn(eid, topic, True)
        else:
            if previous and not structured and not source and not d.get("attachment"):
                for app in previous["source"].split("+"):
                    self.connected(app)
                if goal.startswith("@"):
                    raise ValueError("含应用资料的消息仅在本机分析，请移除引用后再发送。")
                old = self.one("""SELECT a.* FROM attachments a JOIN turns t ON t.event=a.event
                                WHERE t.topic=? AND t.source<>'' ORDER BY t.event DESC LIMIT 1""", topic)
                if old:
                    d["attachment"] = dict(name=old["name"], body=old["body"])
                    source, label = previous["source"], previous["label"]
            if source or pending:
                if re.search(r"@[a-z]+", goal, re.I):
                    raise ValueError("请去掉外部成员标记，只使用本机分析。")
                if not self.available("local") or "local" in self.get("disabled"):
                    raise ValueError("请先启用本机模型。未将资料发给其他成员。")
                d["text"] = "@local " + goal + ("（没有读取缺失的材料，请说明依据和缺口。）" if pending and not source and not d.get("attachment") else "")
            if "follow" in d:
                self.register_personal(d["follow"], topic, key, body)
                return
            if re.fullmatch(r"(我的日程|今天有什么安排|接下来有什么安排|(?:找|查)记忆[：:\s].+)", goal) and not structured and not requested:
                d["native"] = True
            if pending and isinstance(d.get("attachment"), dict) and not source:
                label = d["attachment"].get("name") or ""
            self.scope.alarm=alarm
            if (getattr(self,"gateway",None) and d.get("attachment") and not goal.startswith("@")
                    and not structured and goal and not d.get("reply_to")):
                if not self.available("local") or "local" in self.get("disabled"):
                    raise ValueError("该资料仅限本机，请先接入本机模型。没有发送给云端。")
                selected=d.pop("attachment")
                if (not isinstance(selected,dict) or set(selected)!={"name","body"} or
                        not isinstance(selected["body"],str) or not selected["body"].strip() or
                        len(selected["body"].encode())>32768 or "\x00" in selected["body"] or
                        re.search(r"[/\\\r\n]",text(selected["name"],160))):
                    raise ValueError("只接受不超过 32 KB 的 UTF-8 纯文本。")
                self.scope.material=(selected,source)
                d["text"]=goal
                d["model_version"]="local"
            self.chat(d, key)
            e = self.one("SELECT id,ticket FROM inbox WHERE kind='user.message' AND dedup=? ORDER BY id DESC LIMIT 1", key)
            if not e:
                raise ValueError("未登记本次交办。")
            work = bool(alarm or pending or source or d.get("attachment") or structured or goal.startswith("@")
                        or re.search("报告|周报|简报|评审|核对|整理|汇总|复核|生成|撰写|写一|草拟|草稿|清单|方案|分析|制作|计划",goal))
            self.bind_turn(e["id"], topic, work, source=source, label=label)
            if source or pending or alarm:
                self.q("UPDATE inbox SET body=? WHERE id=?", ("使用 "+label if label else "先用已有信息") if pending else body, e["id"])
        if alarm:
            if alarm["title"] in ("看结论", "看结果"):
                subject = re.sub(r"^(?:请|帮我|替我|核对|检查|审核|整理|复核|一下|\s)+", "", goal)
                if subject:
                    alarm["title"] = subject[:48] + " · " + alarm["title"]
            self.make_follow(alarm, topic)

    def make_follow(self, f, topic):
        from .engine import text
        kind, title, due = f.get("kind"), text(f.get("title"), 300), f.get("due")
        cadence, job, app = f.get("cadence",""), f.get("job"), f.get("app")
        if type(due) is not int or not self.now < due <= self.now+366*86400:
            raise ValueError("请选择未来一年内的时间。")
        if kind not in ("watch", "reminder") or cadence not in ("","daily","weekly","weekdays") or kind=="watch" and (job or cadence):
            raise ValueError("不支持的安排。")
        if job:
            job = text(job, 300)
            if not cadence:
                raise ValueError("请选择重复频率。")
        from . import clocks, watch
        if cadence == "weekdays":
            due = clocks.weekday_start(due,f.get("timezone"))
        fid = self.follow(kind, title, due, cadence)
        clocks.register(self,fid,due,f.get("timezone"))
        if f.get("weather") is not None:
            if not isinstance(f["weather"],dict):
                raise ValueError("请确认预报范围。")
            watch.register_weather(self,fid,f)
        self.q("INSERT INTO appointments VALUES(?,?,?,?)", fid, topic, due, job)
        if f.get("calendar") is not None:
            self.bind_calendar(fid,f["calendar"])
        if app:
            if kind != "watch" or app not in ("mail","im") or len(title)>50:
                raise ValueError("请选择消息或邮箱，并提供最多 50 字的关键词。")
            self.connected(app)
            self.q("INSERT INTO subscription VALUES(?,?,0,'','')", fid, app)
        return fid

    def register_personal(self, f, topic, key, body):
        fid = self.make_follow(f, topic)
        item = self.one("SELECT * FROM follows WHERE id=?", fid)
        eid = self.event("user.message", body, "desktop", key, follow=fid)
        self.evaluate(eid, "H3", "按约定时间跟进")
        how = ("每 5 分钟检查"+APPS[f["app"]] if f.get("app") else "只检查接入的来信") if item["kind"]=="watch" else "已安排"
        if f.get("weather"):
            w=f["weather"]
            how=f"每五分钟核验{w['place']}的夜间预报。低于 {w['threshold']}°C 时提醒「{item['title']}」，到 "+label_time(item["due"])+" 截止。"
        elif item["kind"]=="watch":
            how = ("已开始关注「"+item["title"]+"」。"+how.replace("飞书消息","飞书群消息")+
                   "，到 "+label_time(item["due"])+" 截止。")
            if f.get("app"):
                limit = self.connected(f["app"])["expires"]
                if limit < item["due"]:
                    how += "来源授权将在 "+label_time(limit)+" 到期，届时暂停。"
        else:
            how += " · "+label_time(item["due"])+" · "+item["title"]
        if f.get("calendar"):
            how += "。将留意飞书日历里的时间变化，只建议调整这一次本机提醒。"
        self.emit(eid, "ack", how, promise=fid)
        self.bind_turn(eid, topic)

    def change_schedule(self, d):
        f = self.one("SELECT * FROM follows WHERE id=?", d.get("id"))
        if not f or f["kind"] in ("dream","sweep") or f["status"] not in ("active","paused"):
            raise ValueError("不能变更这项日程。")
        if d.get("expected", f["due"]) != f["due"]:
            raise ValueError("安排已经变化，请重新打开。")
        fid, due, status, op = f["id"], f["due"], f["status"], d.get("op")
        anchor = self.one("SELECT anchor FROM appointments WHERE follow=?", fid)
        regular = anchor["anchor"] if anchor else due
        if op == "move":
            due = d.get("due")
            if type(due) is not int or not self.now < due <= self.now + 366*86400:
                raise ValueError("请选择未来一年内的时间。")
            if f["cadence"] and due >= next_date(f["due"], regular, f["cadence"]):
                raise ValueError("本次时间不能跨过下一期。")
            self.q("INSERT OR IGNORE INTO appointments(follow,anchor) VALUES(?,?)", fid, regular)
        elif op == "skip" and f["cadence"] and status=="active":
            due = next_date(max(due, regular, self.now), regular, f["cadence"])
            self.q("UPDATE appointments SET anchor=? WHERE follow=?",due,fid)
        elif op in ("resume","pause","cancel"):
            status = {"resume":"active","pause":"paused","cancel":"cancelled"}[op]
            if op=="resume":
                weather=self.one("SELECT * FROM weather_rules WHERE follow=?",fid)
                if weather:
                    from .toolbox import connection
                    if self.one("SELECT 1 FROM tool_switches WHERE name='mcp_read' AND enabled=0"):
                        raise ValueError("请先启用只读 MCP 工具。")
                    if (connection(self,"mcp") or {}).get("revision")!=weather["via"]:
                        raise ValueError("预报来源已变更，请重新确认范围。")
                sub = self.one("SELECT * FROM subscription WHERE follow=?", fid)
                if sub:
                    self.connected(sub["app"])
                    self.q("UPDATE subscription SET last=0,previous='',error='' WHERE follow=?", fid)
                if due<=self.now:
                    if not f["cadence"]:
                        raise ValueError("已过截止时间，请先改期。")
                    due = next_date(self.now, regular, f["cadence"])
                    self.q("UPDATE appointments SET anchor=? WHERE follow=?",due,fid)
        else:
            raise ValueError("不能变更这项日程。")
        if f["kind"]=="watch" and op in ("pause","cancel","resume"):
            self.reset_watch(fid,"关注已暂停或结束" if op!="resume" else "已重新开始关注")
        if f["kind"]=="reminder" and op in ("move","pause","cancel"):
            self.unbind_calendar(fid)
        self.q("UPDATE follows SET status=?,due=? WHERE id=?", status, due, fid)

    def fire_reminder(self, f, eid, link):
        if link and link["job"]:
            topic = f"series-{f['id']}-{f['due']}"
            task = link["job"]
            event = self.event("user.message", task, "timer", topic, follow=f["id"])
            self.bind_turn(event, topic, True)
            evidence = self.rows("""SELECT body FROM inbox WHERE kind IN ('mail.in','im.in','feed.item')
                AND created>? ORDER BY id DESC LIMIT 12""", self.now-86400)
            if not evidence:
                self.emit(event, "answer", "本期没有可供整理的已接入来信。未检查未连接的来源。")
            else:
                self.delegate(event, task, "local", context="\n".join(x["body"][:400] for x in evidence))
            self.emit(eid, "ack", task, "silent", "已生成本期事项")
            return
        message = "到时间了：" + f["title"]
        if link and link["topic"]:
            t = self.one("""SELECT k.stage FROM tickets k JOIN inbox i ON k.id=i.ticket JOIN turns u ON u.event=i.id
                            WHERE u.topic=? ORDER BY i.id DESC LIMIT 1""", link["topic"])
            if self.one("SELECT 1 FROM pending_material WHERE topic=?", link["topic"]):
                message += " · 还在等你选择资料"
            elif t:
                message += " · " + {"done":"结论已准备好", "blocked":"缺少可用的成员", "approval":"等你确认",
                                    "failed":"处理失败", "cancelled":"已停止"}.get(t["stage"],"仍在处理中")
        self.emit(eid, "alert", message, must=True)

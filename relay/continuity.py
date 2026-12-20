"""On-device topic matching. A match never grants a tool or a new data source."""
import json
import re
import secrets
from datetime import datetime, timedelta

TOPIC = re.compile(r"[a-zA-Z0-9_-]{1,80}")
STOP = re.compile(r"(?:(?:这件事|这趟|这个|这次|这件|这条)?我自己(?:会)?(?:处理|来|解决)[，,。 ]*)?"
                  r"(?:(?:帮我)?(?:取消|停止|结束)(?:这[个次条件趟])?(?:关注|跟进|追踪|订阅|监测)|"
                  r"(?:别|不用|不要|不必)(?:再|继续)?(?:帮我)?(?:盯着?|关注|跟进|追踪|留意)(?:这[件条趟个]事?)?)(?:我)?了?[。！! ]*")
WATCH = re.compile(r"^(?:这两天|这周|本周|这星期|本星期|未来一周|接下来一周|这几天)?[，, ]*(?:请)?(?:帮我|替我)?(?:持续)?(?:留意|关注|盯一下|盯着|跟进|追踪)(?:一下)?[：:，, ]*(.+)"
                   r"|(?:有(?:了)?(?:变化|变动|更新|进展|消息)|一有消息|时间(?:有变|改了|变了|变动))(?:时|了|就|再|请|马上|及时|的话|都|，|,| )*(?:告诉|通知|提醒|跟我说|叫)我?")
CHECK_STATUS = re.compile(r"^(?:你(?:现在)?(?:替我|帮我)?(?:在)?(?:看|盯|留意|关注|跟进)(?:着)?(?:哪些事|什么)(?:呢)?|"
                          r".{0,30}?(?:上次|上回|最近一次|下次)(?:是)?(?:什么时候|几点)(?:检查|查|核对|看)(?:的|过|了)?)[？?。 ]*$")
STATUS = re.compile(r"^(?:.{0,40}?(?:关注|跟进|留意|盯着).{0,20}?(?:什么|变化|进展|更新|新消息|情况|怎么样|如何)(?:了|吗|呢)?|"
                    r"(?:行程|出行|这件事|现在|最近)?有(?:什么)?(?:变化|更新|进展|新消息)(?:了)?(?:吗|没|么|呢)?)[？?。 ]*$")
DAY = re.compile(r"(?:下|本|这)?(?:周|星期)([一二三四五六日天])|今天|明天|后天")
SECRET = re.compile(r"密码|密钥|验证码|身份证|口令|token|api.?key|sk-[\w-]{12}", re.I)
CONTROL = re.compile(r"^(?:@|以后|记住|记一下|请记住|查记忆|找记忆|忘掉|忘记|撤销|改成|我的日程|今天有什么安排|接下来有什么安排|每[周天]|工作日)")
FILLER = re.compile(r"(?:安排在|定在|约在|会在|是|在|到|从)?(?:什么时候|什么时间|几点钟?|哪天|哪里|哪个地方)|请简单|简单|简短|回答|只需|你好|一下子|提到|我的|那个|这个|帮我|请问|我想|麻烦|能不能|一下|那个|这个|还有|之前|原来|关于|怎么样|怎么|什么|几点|时间|告诉|提醒|安排|整理|计划|分析|生成|草稿|了吗|哪一|情况|可以|需要|是否|到底|现在|今天")
FOLLOWUP = re.compile(r"^(?:再|改成|换成|继续|接着|刚才|刚刚|然后|上面|上一|那[个么条份]|这[个件份条]|它|他|她|把它|展开|短一点|详细点|为什么|还有呢|如果|还是|第二|第一|算了|不对)")
REFER = re.compile(r"我[的之曾让家们]|之前|原来|刚才|先前|前面|上[回次个周]|那[个件种份场趟天位只]|这[个件种份场趟]|还记得|刚刚|前几天|继续|提过|提到|上文|前文|旧的|进展|最近怎么样|后来怎么样|还好吗|后来呢")
QUESTION = re.compile(r"[?？]|哪|几|谁|多少|什么|之前|上次|刚才|那[个份件趟]|还记得|是不是|有没|呢$|吗$|再看|接着|继续|查一下|还有|怎么样|如何|改一下")
CHANGE = re.compile(r"^(?:另外|顺便|换个话题|说点别的|另一件事|还有件事|接下来聊|与此无关)")
TRAVEL = re.compile(r"出发|去程|回程|班次|出行|行程|机票|航班|高铁|火车|飞机|车次|乘车|几点走|几点到|去[\u4e00-\u9fff]{2}|[A-Za-z]{1,5}\d{2,5}")


def date_key(match, stamp):
    day = match[0]
    moment = datetime.fromtimestamp(stamp).date()
    if match[1]:
        delta = "一二三四五六日".index(match[1].replace("天", "日")) - moment.weekday()
        if day.startswith("下") or delta < 0:
            delta += 7
    else:
        delta = {"今天":0, "明天":1, "后天":2}[day]
    return moment + timedelta(days=delta)


def signature(body):
    from .engine import terms
    return {t for t in terms(FILLER.sub(" ", DAY.sub(" ", body))) if len(t) >= 2}


def watch_proposal(body, now):
    match = WATCH.search(body)
    if not match or re.search(r"不想|不要|不用|别再|不必|怎么|如何|能否解释", body):
        return None
    hint = match[1] or body[:match.start()]
    hint = re.split(r"[,，。！!；;]", hint)[0].strip()
    destination = re.search(r"(?:去|到|前往)([\u4e00-\u9fff]{2,5})$", hint)
    word = destination[1] if destination else DAY.sub("", hint).strip(" ：:，,。")
    day = DAY.search(body)
    due = (datetime.combine(date_key(day, now), datetime.max.time()).timestamp()
           if day else now + 48 * 3600)
    if not day and re.match(r"^(?:这周|本周|这星期|本星期)",body):
        today=datetime.fromtimestamp(now).date()
        end=today+timedelta(days=6-today.weekday())
        due=datetime.combine(end,datetime.max.time()).timestamp()
    elif not day and re.match(r"^(?:未来|接下来)一周",body):
        due=(datetime.fromtimestamp(now)+timedelta(days=7)).timestamp()
    return dict(title=word[:50], due=int(due))


def preferred(body, choices, now):
    """Shortlist relevant anchors. Relative days refer to each utterance's own clock."""
    dates = {date_key(m, now) for m in DAY.finditer(body)}
    words = signature(body)
    ranked = []
    for c in choices:
        anchors = c["anchors"]
        shared = words & set().union(*(signature(title) for title, _ in anchors))
        days = {date_key(m, when) for title, when in anchors for m in DAY.finditer(title)}
        if dates and days and not dates & days:
            continue
        score = 3 * len(shared)
        trip = TRAVEL.search(body) and any(TRAVEL.search(title) for title, _ in anchors)
        if dates & days and (shared or trip):
            score += 4
        if score:
            ranked.append((score, c))
    ranked.sort(key=lambda x: -x[0])
    return ranked


class Continuity:
    def separate(self, topic):
        return bool(self.one("SELECT 1 FROM separate_topics WHERE topic=?", topic))

    def candidates(self):
        # Only published ordinary local turns and the user's own watch instructions.
        # Exclude a whole topic once it has involved a file, app, device or external agent.
        rows = self.rows("""SELECT u.topic,i.body,i.created,i.id FROM turns u
            JOIN inbox i ON i.id=u.event LEFT JOIN tickets t ON t.id=i.ticket
            LEFT JOIN follows f ON f.id=i.follow
            WHERE i.source='desktop' AND i.kind='user.message' AND u.note IS NULL
            AND i.created>=? AND length(i.body)<=1200
            AND NOT EXISTS(SELECT 1 FROM invalid_context x WHERE x.event=i.id)
            AND NOT EXISTS(SELECT 1 FROM tool_origins x WHERE x.event=i.id)
            AND NOT EXISTS(SELECT 1 FROM separate_topics s WHERE s.topic=u.topic)
            AND NOT EXISTS(SELECT 1 FROM pending_material p WHERE p.topic=u.topic)
            AND NOT EXISTS(SELECT 1 FROM turns v JOIN inbox b ON b.id=v.event
              LEFT JOIN tickets x ON x.id=b.ticket LEFT JOIN attachments a ON a.event=b.id
              WHERE v.topic=u.topic AND (v.source<>'' OR a.event IS NOT NULL OR
                b.source<>'desktop' OR x.agent<>'local' OR b.thread<>'chat'))
            AND ((t.agent='local' AND t.stage='done' AND EXISTS(SELECT 1 FROM outbox o
                WHERE o.ticket=t.id AND o.published IS NOT NULL AND o.purpose='result'))
              OR (f.kind='watch' AND f.status='active' AND f.due>?))
            ORDER BY i.id DESC LIMIT 160""", self.now-30*86400, self.now)
        grouped = {}
        for row in rows:
            if SECRET.search(row["body"]) or row["body"].startswith("@"):
                continue
            item = grouped.setdefault(row["topic"], dict(topic=row["topic"], anchors=[], version=row["id"]))
            item["anchors"].append((row["body"][:180], row["created"]))
        for item in grouped.values():
            item["title"] = item["anchors"][-1][0][:70]
            item["anchors"] = item["anchors"][:2] + item["anchors"][-1:]
        return list(grouped.values())

    def semantic_match(self, body, items):
        """Ask separately about each short user-authored label. Never accept generated IDs."""
        bridge = getattr(self, "bridge", None)
        if getattr(bridge, "association", False) is not True:
            return None
        matches = []
        for item in items:
            prompt = ("做语义匹配。先概括已知记录属于什么领域、提到的具体人事物是什么类别，填入evidence。"
                      "再判断追问与此记录是否有关联。只要是同一个话题、上位词、同义或间接相关即可。"
                      "\n已知记录："+item["anchors"][-1][0]+"\n用户追问："+body[:650])
            job = "context-" + secrets.token_hex(12)
            try:
                receiver = bridge.dispatch(job, lane="text", association="topic", prompt=prompt)
                reply = bridge.receive(job, receiver)
                choice = json.loads(reply["body"])["choice"] if reply.get("ok") else None
            except (KeyError, TypeError, ValueError, OSError):
                return None
            if choice not in ("相关","无关"):
                return None
            if choice=="相关":
                matches.append(item)
        return matches

    def plan_topic(self, data):
        """Run any inference before opening a write transaction. Revalidate at commit."""
        from .personal import instruction
        body = data.get("text")
        topic = data.get("topic")
        mode = data.get("continuity")
        if (not isinstance(topic, str) or not TOPIC.fullmatch(topic)
                or not isinstance(body,str) or not 0 < len(body.strip()) <= 12000
                or set(data) - {"text","topic","model_version","request_id","continuity"}):
            return None
        body = body.strip()
        if mode in ("solo","fresh","here","selected"):
            return None
        with self.lock:
            if self.one("SELECT 1 FROM requests WHERE id=?", data.get("request_id")):
                return None
            if self.separate(topic) or self.one("SELECT 1 FROM pending_material WHERE topic=?",topic):
                return None
            existing = bool(self.one("SELECT 1 FROM turns WHERE topic=?",topic))
            taking_over = re.fullmatch(r"(?:这件事|这趟|这次|这件)?我自己(?:会)?(?:处理|来|解决)(?:吧|了)?[。！! ]*",body)
            target=re.fullmatch(r"(.{2,30}?)(?:这件事|这部分)?[，, ]*我自己(?:会)?(?:处理|来|解决)[吧了。！! ]*",body)
            if target and not taking_over:
                label=target[1].strip()
                rows=self.rows("""SELECT f.id,f.title FROM follows f WHERE f.kind='watch'
                    AND f.status IN ('active','paused') AND f.due>?""",self.now)
                choices=[r for r in rows if label in r["title"]]
                if len(choices)==1:
                    return dict(stop_id=choices[0]["id"],label=label)
                if len(choices)>1:
                    return dict(stop_options=choices)
                nearby=[(item,x) for item in self.calendar_changes() for x in item.get("related",[])
                        if item.get("signature") and label in x["title"]]
                if len(nearby)==1:
                    change,x=nearby[0]
                    return dict(dismiss=dict(op="dismiss_related",follow=change["follow"],key=x["key"],
                                revision=change["revision"],signature=change["signature"]))
            if STOP.fullmatch(body) or (taking_over and self.one("""SELECT 1 FROM follows f
                    JOIN appointments a ON a.follow=f.id WHERE a.topic=? AND f.kind='watch'
                    AND f.status IN ('active','paused') AND f.due>?""",topic,self.now)):
                return dict(stop=True)
            if CHECK_STATUS.fullmatch(body) or STATUS.fullmatch(body) and self.one("SELECT 1 FROM follows WHERE kind='watch'"):
                return dict(status=True)
            if CONTROL.match(body) or SECRET.search(body) or instruction(body,self.now)[1]:
                return None
            offer = watch_proposal(body, self.now)
            if offer:
                # A watch may refer back to a different matter. Show the proposed
                # destination before registration, never silently bind to an unrelated page.
                if mode=="auto" and self.get("learning"):
                    ranked = preferred(body,self.candidates(),self.now)
                    if ranked:
                        targets = [dict(topic=c["topic"], title=c["title"])
                                   for score,c in ranked if score==ranked[0][0]][:5]
                        return dict(watch=offer,targets=targets)
                    if existing and offer["title"] and not FOLLOWUP.search(body):
                        return dict(watch=offer, fresh=True)
                return dict(watch=offer)
            if existing and mode is None:
                return None
            if not self.get("learning"):
                return None
            if not getattr(self,"planner",False) or "local" in self.get("disabled"):
                return None

            material = self.one("""SELECT u.event FROM turns u LEFT JOIN attachments a ON a.event=u.event
                WHERE u.topic=? AND (u.source<>'' OR a.event IS NOT NULL) LIMIT 1""",topic)
            items = self.candidates()
            now = self.now
        if CHANGE.search(body):
            return dict(fresh=True) if existing else None
        if material and mode=="auto" and not FOLLOWUP.search(body):
            if not preferred(body,items,now):
                return dict(confirm_material=True)
        if not items or body.startswith("@"):
            return None
        inquiry = QUESTION.search(body) or FOLLOWUP.search(body) or REFER.search(body)
        ranked = preferred(body, items, now)
        if ranked and inquiry:
            best = [c for score,c in ranked if score == ranked[0][0]]
            if len(best) > 1:
                return dict(options=best[:5])
            if ranked[0][0] >= 4 or mode is None and len(ranked)==1:
                return dict(match=best[0])
        if not ranked and not existing and not REFER.search(body):
            return None
        if existing and FOLLOWUP.search(body):
            return None
        if mode != "auto" or not (inquiry or existing) or re.fullmatch(r"[\d\s*/()+×÷.=+-]+", body):
            return None
        if not ranked and existing and not REFER.search(body):
            # A self-contained new request only needs checking against the open item.
            shortlist = [c for c in items if c["topic"]==topic]
        else:
            shortlist = [c for _,c in ranked] or items
        if not shortlist:
            return None
        shortlist = sorted(shortlist, key=lambda c:c["topic"]!=topic)[:4]
        matches = self.semantic_match(body,shortlist)
        if matches is None:
            return dict(options=shortlist) if ranked or REFER.search(body) else None
        if len(matches)>1:
            return dict(options=matches)
        if matches and (inquiry or matches[0]["topic"]==topic):
            return dict(match=matches[0])
        if existing and not matches:
            return dict(fresh=True)
        return None

    def watch_report(self, body, topic, key):
        from . import watch
        rows=self.rows("""SELECT f.*,a.topic,s.app,s.last,s.error,c.expires,o.body update_body
            FROM follows f JOIN appointments a ON a.follow=f.id
            LEFT JOIN subscription s ON s.follow=f.id LEFT JOIN connections c ON c.app=s.app
            LEFT JOIN watch_facts g ON g.follow=f.id
            LEFT JOIN outbox o ON o.event=g.event AND o.published IS NOT NULL
            WHERE f.kind='watch' AND f.status IN ('active','paused') AND f.due>?
            ORDER BY f.due""",self.now)
        global_request=bool(re.search(r"什么|哪些事",body)) and not re.search(r"上次|上回|最近一次|下次",body)
        local=[w for w in rows if w["topic"]==topic]
        named=[w for w in rows if w["title"] in body]
        rows=named or (rows if global_request else local or rows)
        if len(rows)==1:
            topic=rows[0]["topic"]
        lines=["「"+w["title"]+"」"+watch.describe(self,w) for w in rows[:8]]
        if not rows or global_request:
            conn=self.connection("calendar")
            for c in self.calendar_changes()[:8]:
                state=c.get("error")
                if not state and conn:
                    state="上次检查 "+watch.stamp(conn["synced"])+"，本机提醒 "+watch.stamp(c["due"])
                    if c.get("pending"):
                        state+="，建议调整到 "+watch.stamp(c["target"])
                lines.append("「"+c.get("title","已关联的日程")+"」"+(state or "尚未同步"))
        if len(rows)>8:
            lines.append("还有 "+str(len(rows)-8)+" 项，可在进展中查看。")
        receipt=self.acknowledge(key,body,"\n".join(lines) or "目前没有进行中的关注。")
        self.bind_turn(receipt,topic)
        return dict(topic=topic)

    def stop_watch(self, body, topic, key):
        watches = self.rows("""SELECT f.id,f.title,a.topic FROM follows f JOIN appointments a ON a.follow=f.id
            WHERE f.kind='watch' AND f.status IN ('active','paused') AND f.due>?""",self.now)
        local = [w for w in watches if w["topic"] == topic]
        if local:
            watches = local
        if len(watches)>1 or (watches and not local and self.one("SELECT 1 FROM turns WHERE topic=?",topic)):
            return dict(chooseWatch=[dict(id=w["id"],title=w["title"]) for w in watches])
        message = "目前没有仍在跟进的关注项。"
        if watches:
            watch = watches[0]
            self.change_schedule(dict(id=watch["id"],op="cancel"))
            topic = watch["topic"]
            message = "已停止关注「"+watch["title"]+"」，不再就此提醒。"
        self.bind_turn(self.acknowledge(key, body, message),topic)
        return dict(topic=topic)

    def apply_topic(self, data, key, plan):
        """Called in the same transaction as the actual turn."""
        topic = data["topic"]
        mode = data.pop("continuity", None)
        if mode not in (None, "auto", "fresh", "here", "solo", "selected"):
            raise ValueError("无效的上下文选择。")
        if mode=="selected" and (not self.get("learning")
                or topic not in {c["topic"] for c in self.candidates()}):
            raise ValueError("这个事项现在不可关联，请重新选择。")
        if mode in ("solo","fresh") or plan and plan.get("fresh"):
            topic = secrets.token_hex(16)
            if mode=="solo":
                self.q("INSERT INTO separate_topics VALUES(?)",topic)
        if plan and plan.get("confirm_material"):
            return dict(choices=[dict(topic=topic,title="继续当前资料，仅在本机处理",current=True)])
        if plan and plan.get("stop_options"):
            return dict(chooseWatch=plan["stop_options"])
        if plan and (plan.get("stop_id") or plan.get("dismiss")):
            if "dismiss" in plan:
                self.calendar_decision(plan["dismiss"])
            else:
                f=self.one("SELECT title FROM follows WHERE id=? AND kind='watch'",plan["stop_id"])
                if not f or plan["label"] not in f["title"]:
                    raise ValueError("关注项已变化，请重新核对。")
                self.change_schedule(dict(id=plan["stop_id"],op="cancel"))
            receipt=self.acknowledge(key,data["text"],"这项由你处理，其他提醒和关注不变。")
            self.bind_turn(receipt,topic)
            return dict(topic=topic)
        if plan and plan.get("status"):
            return self.watch_report(data["text"],topic,key)
        if plan and plan.get("stop"):
            return self.stop_watch(data["text"],topic,key)
        if plan and "watch" in plan:
            targets = plan.get("targets",[])
            if targets:
                eligible = {item["topic"]:item["title"] for item in self.candidates()}
                if not self.get("learning") or any(eligible.get(t["topic"])!=t["title"] for t in targets):
                    raise ValueError("可关联的事项已变化，请重新发送。")
            return dict(watch=plan["watch"],topic=topic,targets=targets)
        if plan and ("match" in plan or "options" in plan):
            if not self.get("learning"):
                raise ValueError("上下文设置已改变，请重新发送。")
            valid = {c["topic"]:c for c in self.candidates()}
            for item in plan.get("options") or [plan["match"]]:
                if valid.get(item["topic"]) != item:
                    raise ValueError("关联事项已更新，请重新发送。")
            if "options" in plan:
                return dict(choices=[dict(topic=c["topic"],title=c["title"]) for c in plan["options"]])
            topic = plan["match"]["topic"]
        data["topic"] = topic
        return None

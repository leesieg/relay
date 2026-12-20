import json
import tempfile
import unittest
from datetime import datetime
from unittest.mock import Mock, patch
from uuid import uuid4

from relay import feishu
from relay.autonomy import MoriEngine
from relay.personal import instruction


class PersonalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bridge = Mock(local_target="本地", screen_target="窗口")
        self.e = MoriEngine(temp.name, self.bridge, isolated=False)
        self.addCleanup(self.e.db.close)
        self.e.client.page = "page-one"
        self.now = int(datetime(2026, 12, 18, 11, 20).timestamp())
        self.e.clock = lambda: self.now
        self.account = patch("relay.feishu.account", return_value=("identity", "合成账号")).start()
        self.addCleanup(patch.stopall)

    def command(self, command, **data):
        self.e.command(command, dict(request_id=uuid4().hex, **data))

    def chat(self, text, topic="one", **opts):
        self.command("chat", topic=topic, text=text, **opts)

    def connect(self, app, **opts):
        self.e.app_request(dict(op="connect", app=app, identity="identity", hours=24, **opts))

    def done(self, job, answer):
        with self.e.tx():
            self.e.finish(job["id"], answer, True, attempt=job["attempt"])

    def calendar_link(self, offset=9000):
        self.chat("记住：坐火车提前一小时提醒我")
        self.rows = [dict(uid="instance-a",title="城际列车",start=self.now+offset,end=self.now+offset+1200)]
        with patch("relay.feishu.agenda",return_value=self.rows):
            self.connect("calendar",observe=True)
        info = self.e.personal_state()
        self.assertNotIn("instance-a",json.dumps(info["agenda"]))
        rule = info["reminderRules"][0]
        due = self.rows[0]["start"]-3600
        self.command("chat",mori=True,text="留意城际列车发车时间",
                     follow=dict(kind="reminder",title="城际列车",due=due,
                         calendar=dict(due=due,minutes=60,rule=rule["version"],version=info["agenda"][0]["version"])))
        return self.e.calendar_changes()[0]

    def refresh_calendar(self, delta=0):
        self.rows[0]["start"] += delta
        self.rows[0]["end"] += delta
        with patch("relay.feishu.agenda",return_value=self.rows):
            self.e.app_request(dict(app="calendar",op="refresh"))
        return self.e.calendar_changes()[0]

    def calendar_click(self, item, op):
        self.command("attention",op=op,follow=item["follow"],revision=item["revision"],signature=item.get("signature"))

    def test_one_occurrence_real_reminder_keep_adjust_undo_and_delivery(self):
        before = self.calendar_link()
        self.assertNotIn("pending",before)
        changed = self.refresh_calendar(-2400)
        self.assertTrue(changed["pending"])
        self.assertEqual(changed["target"],before["due"]-2400)
        self.assertEqual(changed["due"],before["due"])
        self.assertEqual(changed,self.refresh_calendar())
        self.assertEqual(len(self.e.rows("SELECT * FROM inbox WHERE source='mori.calendar'")),1)
        self.assertIn(changed["notice"],[r.get("notice") for r in self.e.state()["conversation"]])
        self.calendar_click(changed,"keep")
        kept = self.e.calendar_changes()[0]
        self.assertEqual(kept["due"],before["due"])
        self.assertEqual(self.refresh_calendar(),kept)
        self.calendar_click(kept,"undo")
        with self.assertRaises(ValueError):
            self.calendar_click(changed,"adjust")
        self.calendar_click(self.e.calendar_changes()[0],"adjust")
        updated = self.e.calendar_changes()[0]
        self.assertEqual(updated["due"],changed["target"])
        self.assertEqual(self.e.agenda[0]["start"],changed["start"])
        self.calendar_click(updated,"undo")
        self.assertEqual(self.e.calendar_changes()[0]["due"],before["due"])
        self.calendar_click(self.e.calendar_changes()[0],"adjust")
        self.now = updated["due"]
        self.e.tick()
        self.assertFalse(self.e.calendar_changes())
        self.assertEqual(self.e.one("SELECT status FROM follows WHERE id=?",before["follow"])["status"],"ended")
        self.assertEqual(self.e.one("SELECT count(*) n FROM inbox WHERE follow=? AND kind='timer.fire'",before["follow"])["n"],1)

    def test_event_identity_ambiguity_stale_source_and_preference(self):
        self.calendar_link()
        self.rows.append(dict(self.rows[0],uid="same-title"))
        item = self.refresh_calendar(-1200)
        self.rows[0]["uid"]="other"
        self.assertIn("error",self.refresh_calendar())
        with self.assertRaises(ValueError):
            self.calendar_click(item,"adjust")
        self.rows[0]["uid"]="instance-a"
        self.rows.append(dict(self.rows[0]))
        self.assertIn("error",self.refresh_calendar())
        self.rows.pop()
        item = self.refresh_calendar()
        self.assertTrue(item["pending"])
        self.now += 601
        with self.assertRaises(ValueError):
            self.calendar_click(item,"adjust")
        self.refresh_calendar()
        self.command("forget",id=item["note"])
        self.assertIn("error",self.e.calendar_changes()[0])
        with self.assertRaises(ValueError):
            self.calendar_click(item,"adjust")
        self.e.app_request(dict(app="calendar",op="disconnect"))
        self.assertFalse(self.e.calendar_changes())
        self.assertEqual(self.e.one("SELECT due FROM follows WHERE id=?",item["follow"])["due"],item["due"])

    def test_calendar_undo_cannot_overwrite_newer_change(self):
        self.calendar_link()
        self.calendar_click(self.refresh_calendar(1200),"adjust")
        once = self.e.calendar_changes()[0]
        moved = self.refresh_calendar(900)
        with self.assertRaises(ValueError):
            self.calendar_click(once,"undo")
        self.command("follow",id=moved["follow"],op="move",due=moved["due"]+60,expected=moved["due"])
        self.assertFalse(self.e.calendar_changes())
        with self.assertRaises(ValueError):
            self.calendar_click(moved,"adjust")

    def test_quiet_calendar_replaces_unpublished_and_manual_link(self):
        self.command("settings",limit=0)
        base = self.calendar_link()
        self.calendar_click(base,"unlink")
        self.command("attention",op="bind",due=base["due"],follow=base["follow"],minutes=60,
                     version=self.e.occurrences()[0]["version"])
        one = self.refresh_calendar(-300)
        self.assertEqual(self.e.one("SELECT exit FROM outbox WHERE id=?",one["notice"])["exit"],"digest")
        two = self.refresh_calendar(-600)
        self.assertEqual(self.e.one("SELECT exit FROM outbox WHERE id=?",one["notice"])["exit"],"silent")
        self.calendar_click(two,"keep")
        self.assertEqual(self.e.one("SELECT exit FROM outbox WHERE id=?",two["notice"])["exit"],"silent")

    def test_agenda_keeps_real_id_and_time_watch_asks_first(self):
        raw = dict(data=dict(events=[dict(event_id="event_123",summary="车次",start_time=dict(timestamp="100"),
                                           end_time=dict(timestamp="200"))]))
        with patch("relay.feishu.run",return_value=raw):
            self.assertEqual(feishu.agenda(self.now)[0]["uid"],"event_123")
        result=self.e.command("chat",dict(request_id=uuid4().hex,mori=True,text="周六去青岛，时间变了跟我说一声。"))
        self.assertIn("watch",result)
        self.assertEqual(result["watch"]["title"],"青岛")
        self.assertFalse(self.e.calendar_rows())

    def test_topics_keep_turns_when_results_finish_in_reverse_order(self):
        self.chat("帮我写渠道周报")
        a = self.e.claim()
        self.chat("写一份清晨通知", "two")
        b = self.e.claim()
        self.done(b, "通知已整理")
        self.done(a, "渠道周报的结论")
        self.chat("再短一点")
        run = self.e.runs[self.e.claim()["id"]]
        self.assertIn("渠道周报的结论", run.history)
        self.assertNotIn("通知已整理", run.history)
        self.e.client.page = "refreshed"
        self.chat("继续", "two")
        self.assertIn("通知已整理", self.e.runs[self.e.claim()["id"]].history)

    def test_choice_reads_only_one_and_survives_move(self):
        self.connect("docs")
        rows = [dict(title="清单"+n, time=self.now, token=n) for n in ("甲", "乙")]
        with patch("relay.feishu.search",return_value=rows), patch("relay.feishu.read",return_value="退款未通过") as read:
            found = self.e.app_request(dict(op="search",app="docs",query="清单"))["items"]
            self.chat("帮我核对周五的上线清单，13:30 提醒我看结论。", resources=[r["id"] for r in found])
            st = self.e.state()
            f = st["follows"][-1]
            self.assertEqual(len(st["personal"]["pending"][0]["choices"]),2)
            self.assertFalse(st["tickets"])
            read.assert_not_called()
            self.command("follow", id=f["id"], op="move", due=f["due"]-900, expected=f["due"])
            with self.assertRaises(ValueError):
                self.command("follow", id=f["id"], op="move", due=f["due"]-1200, expected=f["due"])
            self.chat("选乙",resolve=True,resources=[found[1]["id"]])
            read.assert_called_once_with("docs",rows[1])
            job = self.e.claim()
            self.assertEqual(job["agent"], "local")
            self.assertNotIn("清单甲", job["prompt"])
            self.assertIn("退款未通过", job["prompt"])
            self.done(job, "暂缓发布")
            st = self.e.state()
            self.assertFalse(st["personal"]["pending"])
            self.assertEqual(st["follows"][-1]["status"],"active")
            self.now = f["due"]-900
            self.e.tick()
            self.e.tick()
            alerts = [o["body"] for o in self.e.state()["outbox"] if o["purpose"]=="alert"]
            self.assertEqual(len(alerts),1)
            self.assertIn("结论已准备好",alerts[0])
            self.e.app_request(dict(op="disconnect",app="docs",purge=True))
            self.assertNotIn("退款未通过",json.dumps(self.e.state(),ensure_ascii=False))
            self.assertFalse(self.e.state()["attachments"])

    def test_missing_documents_only_local_and_status_at_deadline(self):
        self.chat("核对上线清单，1分钟后提醒我看结论")
        self.now += 60
        self.e.tick()
        self.assertIn("等你选择", self.e.state()["outbox"][-1]["body"])
        self.chat("先用已有信息",resolve=True)
        self.assertEqual(self.e.claim()["agent"],"local")
        with self.assertRaises(ValueError):
            self.chat("不能再次确定",resolve=True)

    def test_reminder_weekdays_one_move_one_skip_and_resume(self):
        self.chat("工作日13:30提醒我检查邮箱")
        f=self.e.state()["follows"][-1]
        self.assertFalse(self.e.state()["tickets"])
        self.command("follow",op="move",id=f["id"],due=f["due"]-900)
        self.now=f["due"]-900
        self.e.tick()
        future=self.e.state()["follows"][-1]
        self.assertEqual(datetime.fromtimestamp(future["due"]),datetime(2026,12,21,13,30))
        self.command("follow",op="skip",id=f["id"])
        self.command("follow",op="pause",id=f["id"])
        self.assertEqual(self.e.state()["follows"][-1]["status"],"paused")
        self.command("follow",op="resume",id=f["id"])
        self.assertEqual(datetime.fromtimestamp(self.e.state()["follows"][-1]["due"]),datetime(2026,12,22,13,30))
        self.assertEqual(instruction("明天10点提醒我带证件",self.now)[1]["title"],"带证件")

    def test_weekly_preserves_past_results(self):
        self.chat("每周五整理本周反馈")
        f=self.e.state()["follows"][-1]
        self.assertEqual(f["cadence"],"weekly")
        self.now=f["due"]
        self.e.tick()
        self.command("follow",op="pause",id=f["id"])
        s=self.e.state()
        self.assertTrue(s["personal"]["turns"][-1]["topic"].startswith("series-"))
        self.assertIn("没有可供整理",s["outbox"][-2]["body"])
        self.assertEqual(s["follows"][-1]["due"],self.now+7*86400)

    def test_preference_update_forget_and_calendar_dedup(self):
        hour=self.now-20*60
        rows=[dict(title="访谈",start=hour+7200,end=hour+10800),
              dict(title="上线评审",start=hour+10800,end=hour+14400)]
        self.chat("以后评审前留半小时准备")
        with patch("relay.feishu.agenda",return_value=rows):
            self.connect("calendar",observe=True)
            self.e.app_request(dict(op="refresh",app="calendar"))
        suggestions=self.e.alerts()
        self.assertEqual(len(suggestions),1)
        self.assertEqual(suggestions[0]["start"],hour+5400)
        self.command("attention",op="dismiss",signature=suggestions[0]["signature"])
        self.assertFalse(self.e.alerts())
        self.chat("改成20分钟")
        self.assertEqual(self.e.alerts()[0]["start"],hour+6000)
        signature=self.e.alerts()[0]["signature"]
        with patch("relay.feishu.agenda",return_value=[]):
            self.e.app_request(dict(op="refresh",app="calendar"))
        with self.assertRaises(ValueError):
            self.command("attention",op="remind",signature=signature)
        self.chat("忘掉这条")
        self.e.dream()
        self.assertFalse(self.e.state()["memory"])
        self.assertFalse(self.e.recall("评审"))
        self.assertFalse(self.e.state()["chunks"])

    def test_disconnect_and_identity_change_block_reads(self):
        self.connect("im")
        with patch("relay.feishu.search",return_value=[dict(title="项目",token="one",time=self.now)]):
            ref=self.e.app_request(dict(op="search",app="im",query="项目"))["items"][0]
        with patch("relay.feishu.read") as read:
            self.account.return_value=("other","另一账号")
            with self.assertRaises(ValueError):
                self.chat("核对消息",resources=[ref["id"]])
            self.e.app_request(dict(op="disconnect",app="im"))
            with self.assertRaises(ValueError):
                self.chat("继续核对",resources=[ref["id"]])
            read.assert_not_called()

    def test_watch_opt_in_baseline_dedup_revoke(self):
        self.connect("im")
        self.chat("盯复测", follow=dict(kind="watch",title="复测",app="im",due=self.now+3600))
        with patch("relay.feishu.search",return_value=[]) as fetch:
            self.e.sync_apps()
            self.now+=301
            fetch.return_value=[dict(title="复测",token="new",time=self.now)]
            self.e.sync_apps()
            self.now+=301
            self.e.sync_apps()
            self.assertEqual(len(self.e.rows("SELECT * FROM inbox WHERE kind='watch.hit'")),1)
            self.e.app_request(dict(op="disconnect",app="im"))
            self.now+=301
            self.e.sync_apps()
            self.assertEqual(fetch.call_count,3)
            self.assertEqual(self.e.state()["follows"][-1]["status"],"paused")

    def test_codex_always_requires_review(self):
        with patch("relay.adapters.available",return_value=True):
            self.chat("@codex 检查这个合成补丁")
            st=self.e.state()
            self.assertEqual(st["tickets"][0]["agent"],"codex")
            self.assertEqual(st["tickets"][0]["stage"],"approval")
            self.assertIsNone(self.e.claim())
            self.command("decision",id=st["tickets"][0]["id"],choice="reject",review=st["conversation"][0]["replies"][0]["event"])
            self.assertIsNone(self.e.claim())

    def test_reminder_first_and_quoted_examples_are_not_swallowed(self):
        for line in ("明早九点提醒我复核。现在核对报价", "明天上午9点提醒我复核，另外算一下车费"):
            goal,alarm=instruction(line,self.now)
            self.assertEqual(goal,("现在核对报价" if "报价" in line else "另外算一下车费"))
            self.assertEqual(alarm["title"],"复核")
            self.assertEqual(datetime.fromtimestamp(alarm["due"]),datetime(2026,12,19,9))
        goal,alarm=instruction("请帮我明早九点提醒我带上「清单。复印件」。",self.now)
        self.assertFalse(goal)
        self.assertEqual(alarm["title"],"带上「清单。复印件」")
        for phrase in ("把「明天8点提醒我早读」存入文本", "他说明天五点提醒我回家", "不用明早八点提醒我了",
                       "比如 10分钟后提醒我休息", "别明天9点提醒我了", "解释这句 `30分钟后提醒我关门`"):
            self.assertEqual(instruction(phrase,self.now),(phrase,None))
        with self.assertRaises(ValueError):
            instruction("明天九点提醒我写作，晚上8点提醒我读书",self.now)

    def test_reminder_clock_preserves_calendar_and_title(self):
        now=int(datetime(2026,12,18,7,30).timestamp())
        for line,expected in (
                ("明早 9:00 提醒我带证件",datetime(2026,12,19,9)),
                ("明天上午九点十五分提醒我带证件",datetime(2026,12,19,9,15)),
                ("明晚7：05提醒我带证件",datetime(2026,12,19,19,5)),
                ("周六 下午 3:15 提醒我带证件",datetime(2026,12,19,15,15)),
                ("12月25日9:00提醒我带证件",datetime(2026,12,25,9)),
                ("2027-01-02 08:45 提醒我带证件",datetime(2027,1,2,8,45)),
                ("2027年1月2号 早上八点零五分提醒我带证件",datetime(2027,1,2,8,5))):
            with self.subTest(line=line):
                goal,alarm=instruction(line,now)
                self.assertEqual(goal,"")
                self.assertEqual(alarm["title"],"带证件")
                self.assertEqual(datetime.fromtimestamp(alarm["due"]),expected)
        self.chat("明早 8:00 提醒我不要忘了钥匙")
        alarm=self.e.state()["follows"][-1]
        self.assertEqual(alarm["title"],"不要忘了钥匙")
        self.assertEqual(datetime.fromtimestamp(alarm["due"]),datetime(2026,12,19,8))
        self.assertIsNone(self.e.claim())

    def test_unconfirmed_timing_never_becomes_an_alarm(self):
        from relay.toolbox import reminder_witnesses
        for s in ("别在明天9点提醒我开会","禁止明早9:00提醒我出门","我上周让你明天9点提醒我出门了吗？",
                  "她说明午 12:30 提醒我拿快递","请翻译「明早 7 点提醒我带钥匙"):
            self.assertEqual(instruction(s,self.now),(s,None))
            self.assertFalse(reminder_witnesses(s))
        for s in ("明早25:10提醒我回去","明天九点六十分提醒我处理",
                  "12月32日8点提醒我处理","大后天9:20提醒我带钥匙","明天早上18:00提醒我回家"):
            with self.subTest(s=s),self.assertRaises(ValueError):
                self.chat(s)
        self.assertFalse([f for f in self.e.state()["follows"] if f["kind"]=="reminder"])

    def test_provider_shapes_and_missing_mailbox(self):
        with patch("relay.feishu.run") as run:
            run.return_value={"data":{"res_units":[dict(title_highlighted="<em>上线</em>",result_meta=dict(token="doc1", update_time=123))]}}
            self.assertEqual(feishu.search("docs","上线",self.now)[0]["title"],"上线")
            run.return_value={"data":{"items":[{"id":"m","display_info":"测试","meta_data":{"create_time":"123"}}]}}
            self.assertEqual(feishu.search("im","测试",self.now)[0]["token"],"m")
            run.return_value={"data":{"primary_email_address":""}}
            with self.assertRaisesRegex(ValueError,"主邮箱"):
                self.connect("mail")
            self.assertIsNone(self.e.connection("mail"))
            run.return_value={"data":{"messages":[{"subject":"测试","message_id":"id1"}]}}
            self.assertEqual(feishu.search("mail","测试",self.now)[0]["title"],"测试")
            run.return_value={"data":[dict(summary="测试",start_time={"timestamp":"120"},end_time={"timestamp":"240"})]}
            self.assertEqual(feishu.agenda(self.now)[0]["end"],240)

    def group_hit(self):
        self.connect("docs")
        self.connect("im")
        rows = [dict(title="工作群", token="om_group", chat="oc_group", time=self.now)]
        with patch("relay.feishu.group_documents", return_value=rows):
            item = self.e.app_request(dict(op="search", app="im", query="", linked=True))["items"][0]
        self.assertTrue(item["linked"])
        self.assertNotIn("om_group", str(item))
        return item["id"]

    def test_group_doc_pair_is_one_local_delivery_and_reminder(self):
        rid = self.group_hit()
        with patch("relay.feishu.group_reference", return_value=("改到周二", "D"*18)) as group, \
             patch("relay.feishu.referenced_document", return_value=("排期", "原定周一")) as doc:
            req = dict(topic="paired", text="核对排期，1分钟后提醒我看变更", resources=[rid],
                       request_id="unique", linked=True)
            self.e.command("chat", req)
            self.e.command("chat", req)
            group.assert_called_once()
            doc.assert_called_once_with("D"*18)
            job = self.e.claim()
            self.assertEqual(job["agent"], "local")
            self.assertIn("改到周二",job["prompt"])
            self.assertIn("原定周一",job["prompt"])
            self.assertNotIn(job["id"],self.e.runs)
            self.done(job,"两处日期不一致")
            self.now += 60
            self.e.tick()
            self.e.tick()
            st = self.e.state()
            self.assertEqual(len(st["tickets"]),1)
            self.assertEqual(st["personal"]["appointments"][0]["topic"],"paired")
            self.assertEqual(len(st["personal"]["turns"][0]["label"].splitlines()),2)
            self.assertEqual([o["body"] for o in st["outbox"] if o["purpose"]=="result" and o["published"]], ["两处日期不一致"])
            self.assertEqual(len([o for o in st["outbox"] if o["purpose"]=="alert" and "结论已准备好" in o["body"]]),1)
            self.e.app_request(dict(op="disconnect",app="docs",purge=True))
            self.assertNotIn("原定周一",json.dumps(self.e.state(),ensure_ascii=False))
            self.assertFalse(self.e.state()["attachments"])

    def test_group_pick_needs_both_grants_and_explicit_paired_read(self):
        rid = self.group_hit()
        with patch("relay.feishu.group_reference") as group:
            with self.assertRaises(ValueError):
                self.chat("查资料", resources=[rid])
            with self.assertRaises(ValueError):
                self.chat("@codex 查资料",resources=[rid],linked=True)
            self.e.app_request(dict(op="disconnect",app="im"))
            with self.assertRaises(ValueError):
                self.chat("查资料", resources=[rid], linked=True)
            group.assert_not_called()
        self.assertIsNone(self.e.claim())

    def test_revoke_during_group_read_stops_document(self):
        rid = self.group_hit()
        def revoke(_):
            self.e.app_request(dict(op="disconnect",app="docs"))
            return "测试消息","D"*18
        with patch("relay.feishu.group_reference",side_effect=revoke), patch("relay.feishu.referenced_document") as read:
            with self.assertRaises(ValueError):
                self.chat("查资料",resources=[rid],linked=True)
            read.assert_not_called()
            self.assertFalse(self.e.state()["tickets"])

    def test_group_search_rejects_private_and_ambiguous_links(self):
        url = "https://work.feishu.cn/docx/abcdefghijklmnop"
        meta = dict(is_p2p_chat=False,type="TEXT",chat_id="oc_group",message_id="om_group")
        hit = dict(display_info=url,meta_data=meta)
        with patch("relay.feishu.run") as run:
            run.return_value={"data":{"items":[hit,dict(hit,meta_data=dict(meta,is_p2p_chat=True))]}}
            rows=feishu.group_documents("")
            args=run.call_args.args
            self.assertEqual(json.loads(args[args.index("--data")+1])["filter"]["chat_type"],"group")
            self.assertEqual(len(rows),1)
            message=dict(message_id="om_group",chat_id="oc_group",msg_type="text",body={})
            run.return_value={"data":{"items":[message]}}
            for text in (url.replace("feishu.cn","invalid.test"), url+" "+url+"xyz"):
                message["body"]["content"]=json.dumps(dict(text=text))
                with self.assertRaises(ValueError):
                    feishu.group_reference(rows[0])
            message["body"]["content"]=json.dumps(dict(text="请核对 "+url))
            self.assertEqual(feishu.group_reference(rows[0]),("请核对 《所引文档》","abcdefghijklmnop"))
            message["chat_id"]="oc_different"
            with self.assertRaises(ValueError):
                feishu.group_reference(rows[0])

    def test_brief_validates_both_sources_before_publication(self):
        rid=self.group_hit()
        with patch("relay.feishu.group_reference", return_value=("会议改到周二", "D"*18)), \
             patch("relay.feishu.referenced_document", return_value=("排期", "计划原定周一开会")):
            self.chat("核对会议排期",resources=[rid],linked=True)
        job=self.e.claim()
        data=dict(group_quote="改到周二",doc_quote="原定周一",finding="两处排期不同",next="核对最终时间")
        self.bridge.receive.return_value=dict(ok=True,body=json.dumps(data))
        result=self.e.execute(job)
        payload=self.bridge.dispatch.call_args.kwargs
        self.assertEqual(payload["lane"],"text")
        self.assertTrue(payload["brief"])
        self.assertLess(payload["prompt"].index("计划原定周一"),payload["prompt"].index("会议改到周二"))
        self.assertIn("“原定周一”",result)
        self.assertIn("“改到周二”",result)
        self.done(job,result)
        self.assertEqual(self.e.state()["outbox"][-1]["body"],result)

    def test_brief_rejects_missing_wrong_or_truncated_evidence(self):
        from relay import brief
        data=dict(group_quote="计划原定周一",doc_quote="原定周一",finding="排期",next="请确认")
        for raw in ('{"finding":', '{}', json.dumps(data),json.dumps(dict(data,group_quote="编造信息"))):
            with self.assertRaises(ValueError):
                brief.render(raw,"消息改到周二","计划原定周一")

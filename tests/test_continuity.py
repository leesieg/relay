"""The foreground and the monitor must agree on which matter changed."""
from datetime import datetime
from unittest.mock import Mock, patch
from uuid import uuid4
import tempfile
import unittest

from relay.autonomy import MoriEngine
from relay import feishu


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.now = int(datetime(2026, 12, 18, 11).timestamp())
        self.home = directory.name
        self.bridge = Mock(local_target="local", screen_target="test", association=False)
        self.open()
        self.addCleanup(lambda: self.e.db.close())
        patch("relay.feishu.account",return_value=("account","fixture")).start()
        patch("relay.feishu.run",side_effect=AssertionError("no network")).start()
        self.addCleanup(patch.stopall)

    def open(self):
        self.e = MoriEngine(self.home,self.bridge,isolated=False)
        self.e.client.page = "fixture"
        self.e.clock = lambda: self.now

    def ask(self,text,topic="home",**kwargs):
        data = {"request_id":uuid4().hex,"topic":topic,"text":text,"continuity":"auto",**kwargs}
        return self.e.command("chat",data)

    def seed(self,topic,question,answer):
        self.ask(question,topic,continuity="here")
        self.finish(answer)

    def finish(self,answer):
        job = self.e.claim()
        self.assertIsNotNone(job)
        with self.e.tx():
            self.e.finish(job["id"],answer,True,attempt=job["attempt"])

    def message(self, text, **d):
        return self.e.command("chat",dict(mori=True,text=text,model_version="local",
                                           request_id=uuid4().hex) | d)

    def test_unified_message_keeps_one_stream_and_recalls_after_restart(self):
        from relay.timeline import for_browser
        a=self.message("周六去青岛，八点出发")
        self.finish("DEMO72")
        b=self.message("帮我写晚餐菜单")
        self.assertNotIn("DEMO72",list(self.e.runs.values())[-1].history)
        self.finish("番茄炒蛋")
        self.e.db.close()
        self.open()
        c=self.message("周六几点走？",request_id="retry-after-reload")
        self.assertEqual(self.message("周六几点走？",request_id="retry-after-reload"),c)
        self.assertEqual(set(c),{"event"})
        self.assertIn("DEMO72",list(self.e.runs.values())[-1].history)
        self.assertNotIn("番茄炒蛋",list(self.e.runs.values())[-1].history)
        self.finish("八点")
        state=for_browser(self.e.state())
        self.assertEqual([r["event"] for r in state["conversation"]],[r["event"] for r in [a,b,c]])
        self.assertTrue(all("topic" not in t for t in state["personal"]["turns"]))
        self.assertNotIn("separate",state["personal"])
        self.assertEqual(len(self.e.rows("SELECT DISTINCT topic FROM turns")),2)

    def test_pi_restart_fences_paused_and_queued_tickets(self):
        self.message("用计算器算一下 5 加 8")
        job = self.e.claim()
        self.bridge.receive.return_value = dict(ok=True,message={"tool_calls":[{
            "type":"function","id":"awaiting","function":{"name":"use_calculator","arguments":'{"goal":"5+8"}'}}]})
        result = self.e.execute(job)
        with self.e.tx():
            self.e.finish(job["id"], result, True, attempt=job["attempt"])
        self.assertEqual(self.e.ticket(job["id"])["stage"], "approval")
        self.message("讲一下海洋")
        self.e.db.close()
        self.open()
        self.assertIsNone(self.e.claim())
        for tid in (1,2):
            ticket = self.e.ticket(tid)
            self.assertEqual(ticket["stage"], "failed")
            self.assertIn("已重启",ticket["result"])
            review = self.e.one("SELECT id FROM inbox WHERE ticket=? AND outcome='需要你' ORDER BY id DESC",tid)
            with self.assertRaises(ValueError):
                self.e.command("decision",dict(id=tid,choice="retry",request_id=uuid4().hex,review=review["id"]))
        self.assertIsNone(self.e.claim())
        self.assertEqual(self.bridge.dispatch.call_count,1)

    def test_pi_memory_and_selected_history_reach_gateway_only_for_normal_turn(self):
        self.message("记住我的偏好是橙色")
        self.seed("daytrip","周六去青岛","班次 DEMO72，八点出发")
        self.seed("meal","列几道家常菜","番茄炒蛋")
        for isolated in (False, True):
            self.message("周六几点走？", **({"isolated":True} if isolated else {}))
            job = self.e.claim()
            self.bridge.receive.return_value = dict(ok=True,message=dict(role="assistant",content="答复"))
            result = self.e.execute(job)
            with self.e.tx():
                self.e.finish(job["id"],result,True,attempt=job["attempt"])
            context = self.bridge.dispatch.call_args.kwargs["messages"][0]["content"]
            self.assertEqual("橙色" in context, not isolated)
            self.assertEqual("DEMO72" in context, not isolated)
            self.assertNotIn("番茄炒蛋",context)
            self.assertEqual(self.e.runs[job["id"]].pi.requests,1)

    def test_reference_replies_to_only_one_question_and_rechecks_access(self):
        a=self.message("周六去青岛")
        self.finish("班次 FIRST")
        self.message("周六去苏州")
        self.finish("班次 SECOND")
        proposal=self.message("周六几点走？")
        self.assertEqual(len(proposal["choices"]),2)
        self.assertNotIn("topic",str(proposal))
        self.assertIsNone(self.e.claim())
        self.message("周六几点走？",reference=a["event"])
        history=list(self.e.runs.values())[-1].history
        self.assertIn("FIRST",history)
        self.assertNotIn("SECOND",history)
        self.finish("八点")
        self.message("短一点")
        self.assertIn("八点",list(self.e.runs.values())[-1].history)
        self.finish("8点")
        self.message("法国首都是哪里？")
        self.assertNotIn("FIRST",list(self.e.runs.values())[-1].history)
        self.e.command("settings",dict(request_id="off",learning=False))
        with self.assertRaises(ValueError):
            self.message("周六几点走？",reference=a["event"])
        with self.assertRaises(ValueError):
            self.message("周六几点走？",topic="forged")

    def test_overlapping_answers_clarify_only_for_ambiguous_revision(self):
        a=self.message("写一份晚餐菜单")
        job_a=self.e.claim()
        b=self.message("写一份出游攻略")
        job_b=self.e.claim()
        for job,answer in [(job_b,"青岛栈桥"),(job_a,"青椒炒蛋")]:
            with self.e.tx():
                self.e.finish(job["id"],answer,True,attempt=job["attempt"])
        result=self.message("再短一点")
        self.assertEqual({c["event"] for c in result["choices"]},{a["event"],b["event"]})
        self.assertIsNone(self.e.claim())
        self.message("再短一点",reference=b["event"])
        self.assertNotIn("青椒炒蛋",list(self.e.runs.values())[-1].history)

    def test_short_revision_ages_out(self):
        self.message("列几道菜")
        self.finish("TEST_MENU")
        self.now+=3600
        self.message("再短一点")
        self.assertNotIn("TEST_MENU",list(self.e.runs.values())[-1].history)

    def test_no_history_is_one_message_not_a_second_conversation(self):
        self.message("记住我的偏好是橙色")
        hidden=self.message("周六去青岛",isolated=True)
        self.assertNotIn("橙色",list(self.e.runs.values())[-1].history)
        self.finish("PRIVATE")
        self.message("再短一点")
        agent=list(self.e.runs.values())[-1]
        self.assertIn("橙色",agent.history)
        self.assertNotIn("PRIVATE",agent.history)
        with self.assertRaises(ValueError):
            self.message("查一下",reference=hidden["event"])

    def test_pending_material_is_bound_to_its_message(self):
        from relay.timeline import for_browser
        first=self.message("帮我核对甲的上线清单")
        second=self.message("帮我核对乙的上线清单")
        self.message("今天有什么安排")
        self.assertEqual([p["event"] for p in for_browser(self.e.state())["personal"]["pending"]],
                         [first["event"],second["event"]])
        with self.assertRaises(ValueError):
            self.message("核对",resolve=99999)
        self.e.command("drop-material",dict(event=first["event"],request_id="drop-1"))
        data=dict(resolve=second["event"],attachment=dict(name="test.txt",body="合成清单"),
                  request_id="resolve-1")
        result=self.message("继续核对",**data)
        self.assertEqual(self.message("继续核对",**data),result)
        self.assertNotIn("甲",self.e.claim()["prompt"])
        self.assertFalse(self.e.personal_state()["pending"])

    def test_watch_and_reminder_return_to_stream_without_page_cursor(self):
        from relay.timeline import for_browser
        a=self.message("周六去青岛，早八点走")
        self.finish("DEMO72")
        text="周六去青岛，出发有变化告诉我"
        proposal=self.message(text)
        self.assertEqual(proposal["targets"][0]["event"],a["event"])
        self.assertNotIn("topic",str(proposal))
        self.assertFalse(self.e.rows("SELECT 1 FROM follows WHERE kind='watch'"))
        marker=self.message(text,reference=a["event"],follow=dict(kind="watch",title="青岛",app="",due=self.now+7200))
        self.message("1分钟后提醒我喝水")
        self.message("我的日程")
        self.now+=90
        self.e.tick()
        state=for_browser(self.e.state())
        self.assertEqual(state["personal"]["appointments"][0]["event"],marker["event"])
        self.assertIn("notice",state["conversation"][-1])
        self.assertFalse(any("topic" in f for f in state["personal"]["appointments"]))
        self.message("出行有变化吗？")
        self.message("这趟我自己处理")
        self.assertEqual(self.e.one("SELECT status FROM follows WHERE kind='watch'")["status"],"cancelled")

    def test_old_watch_keyword_and_two_sources_do_not_leak_information(self):
        prop=self.message("这两天帮我盯一下青岛")
        self.assertIn("watch",prop)
        self.assertFalse(self.e.rows("SELECT 1 FROM follows WHERE kind='watch'"))
        self.message("帮我总结这段文字",attachment=dict(name="x.txt",body="ATTACHMENT_SECRET"))
        self.finish("HIDDEN_FILE")
        self.message("继续讲讲青岛")
        self.assertNotIn("HIDDEN_FILE",list(self.e.runs.values())[-1].history)

    def test_resume_after_restart_with_intervening_topic_and_retry(self):
        self.seed("trip","周六去青岛，帮我整理行程","去程为 DEMO72，八点出发")
        self.seed("other","帮我列一下晚餐菜单","合成菜单")
        self.e.db.close()
        self.now += 7200
        self.open()
        d = dict(request_id="resume")
        result = self.ask("周六几点走？","other",**d)
        self.assertEqual(result["topic"], "trip")
        self.assertEqual(result,self.ask("周六几点走？","other",**d))
        self.assertEqual(len(self.e.runs),1)
        history = next(iter(self.e.runs.values())).history
        self.assertIn("DEMO72",history)
        self.assertNotIn("菜单",history)

    def test_date_with_two_trips_asks_before_dispatch(self):
        self.seed("trip","周六去青岛","T1")
        self.seed("train","周六去苏州","T2")
        response = self.ask("周六几点走？")
        self.assertEqual({x["topic"] for x in response["choices"]},{"trip","train"})
        self.assertIsNone(self.e.claim())
        self.assertEqual(self.ask("周六去苏州几点走？")["topic"],"train")
        self.assertNotIn("T1",self.e.runs[self.e.claim()["id"]].history)

    def test_unrelated_and_explicit_override(self):
        self.seed("trip","周六去青岛","T1")
        new = self.ask("另外，给我推荐几道菜","trip")
        self.assertNotEqual(new["topic"],"trip")
        self.finish("菜谱")
        result=self.ask("周六几点走？","trip",continuity="fresh")
        self.assertNotEqual(result["topic"],"trip")
        self.assertNotIn("T1",self.e.runs[self.e.claim()["id"]].history)

    def test_separate_has_no_memory_no_tools_and_no_cross_recall(self):
        self.ask("记住我的偏好是橙色")
        reply=self.ask("周六去青岛","old",continuity="solo")
        agent = next(iter(self.e.runs.values()))
        self.assertNotIn("橙色",agent.history)
        self.assertFalse(any(t["function"]["name"]=="use_calculator" for t in agent.policy.tools))
        self.finish("PRIVATE72")
        self.assertFalse(self.e.candidates())
        self.assertIn(reply["topic"],self.e.personal_state()["separate"])
        self.ask("周六去青岛，去程是哪一班？","elsewhere")
        self.assertNotIn("PRIVATE72",self.e.runs[self.e.claim()["id"]].history)

    def test_local_semantic_choice_only_uses_titles_and_not_under_lock(self):
        self.seed("plant","薄荷的浇水记录","HIDDEN_DETAIL")
        self.seed("cat","豆包的晚餐","SECRET_MEAL")
        self.bridge.association=True
        def receive(*args):
            self.assertFalse(self.e.db.in_transaction)
            message = self.bridge.dispatch.call_args.kwargs["prompt"]
            return dict(ok=True,body='{"choice":"相关"}' if "薄荷" in message else '{"choice":"无关"}')
        self.bridge.receive.side_effect=receive
        r=self.ask("盆栽最近怎么样？")
        self.assertEqual(r["topic"],"plant")
        self.assertNotIn("HIDDEN_DETAIL",self.bridge.dispatch.call_args.kwargs["prompt"])
        self.assertNotIn("SECRET_MEAL",self.e.runs[self.e.claim()["id"]].history)

    def test_no_auto_recall_if_learning_off_or_sensitive_material(self):
        self.seed("trip","周六去青岛","DEMO72")
        self.bridge.association=True
        self.e.command("settings",dict(request_id="settings",learning=False))
        self.assertEqual(self.ask("周六几点走？")["topic"],"home")
        self.assertNotIn("DEMO72",self.e.runs[self.e.claim()["id"]].history)
        self.bridge.dispatch.assert_not_called()

    def test_suggestion_has_no_subscription_until_confirmation(self):
        text="周六去青岛，出发有变化告诉我"
        proposal=self.ask(text)
        self.assertEqual(proposal["watch"]["title"],"青岛")
        self.assertFalse(self.e.rows("SELECT * FROM follows WHERE kind='watch'"))
        self.assertFalse(self.e.rows("SELECT * FROM turns"))
        self.ask(text,follow={**proposal["watch"],"kind":"watch","app":""})
        self.assertEqual(self.ask("周六几点走？","another")["topic"],"home")
        self.assertIn("周六去青岛",self.e.runs[self.e.claim()["id"]].history)

    def test_watch_from_another_topic_confirms_matter_and_source(self):
        self.seed("travel","周六去青岛","已记录")
        self.seed("plant","我养了一盆薄荷","已记录")
        proposal=self.ask("这两天帮我盯一下青岛","plant")
        self.assertEqual(proposal["watch"]["title"],"青岛")
        self.assertEqual([t["topic"] for t in proposal["targets"]],["travel"])
        unrelated=self.ask("帮我留意球赛门票","plant")
        self.assertNotEqual(unrelated["topic"],"plant")
        self.assertFalse(self.e.rows("SELECT * FROM follows WHERE kind='watch'"))

    def watch(self,app="im",topic="trip",title="出行"):
        if app and not self.e.connection(app):
            self.e.app_request(dict(op="connect", app=app, identity="account", hours=24))
        self.ask("帮我留意"+title,topic,follow=dict(kind="watch",title=title,app=app,due=self.now+7200))
        return self.e.one("SELECT max(id) fid FROM follows")["fid"]

    def poll(self,token,title):
        self.now+=301
        rows=[dict(title=title,token=token,time=self.now)]
        with patch("relay.feishu.search",return_value=rows),patch("relay.feishu.read") as read:
            self.e.sync_apps()
            read.assert_not_called()

    def alerts(self):
        return self.e.rows("""SELECT o.*,i.follow FROM outbox o JOIN inbox i ON o.event=i.id
            WHERE i.kind='watch.hit' ORDER BY o.id""")

    def test_duplicate_then_reversal_even_after_restart(self):
        fid=self.watch()
        self.poll("1","出行确认")
        self.poll("2","出行 确认！")
        self.e.db.close()
        self.open()
        self.poll("2","出行确认")
        self.poll("3","出行取消")
        self.poll("4","出行确认")
        self.assertEqual([x["exit"] for x in self.alerts()],["send"]*3)
        self.assertTrue(all(x["follow"]==fid for x in self.alerts()))
        self.assertIn("取消",self.alerts()[1]["body"])
        self.assertIn("核实",self.alerts()[1]["body"])

    def test_stop_prevents_stale_digest_and_does_not_cancel_reminder(self):
        fid=self.watch()
        self.ask("20分钟后提醒我回电话","trip")
        self.e.command("settings",dict(request_id="settings",limit=0))
        self.poll("1","出行确认")
        self.assertEqual(self.alerts()[0]["exit"],"digest")
        self.poll("2","出行取消")
        self.assertEqual([x["exit"] for x in self.alerts()],["silent","digest"])
        self.assertEqual(self.ask("我自己处理，别再盯了")["topic"],"trip")
        self.assertEqual(self.alerts()[1]["exit"],"silent")
        self.assertEqual(self.e.one("SELECT status FROM follows WHERE id=?",fid)["status"],"cancelled")
        with patch("relay.feishu.search") as search:
            self.now+=301
            self.e.sync_apps()
            search.assert_not_called()
        self.assertEqual(self.e.one("SELECT status FROM follows WHERE kind='reminder'")["status"],"active")

    def test_revocation_during_poll_and_local_source_isolation(self):
        self.watch()
        with self.e.tx():
            self.e.external(dict(kind="mail.in",source="other",key="new",text="出行取消"))
        self.assertFalse(self.alerts())
        def revoke(*args,**kwargs):
            self.e.app_request(dict(op="disconnect",app="im"))
            return [dict(title="出行取消",token="new",time=self.now)]
        with patch("relay.feishu.search",side_effect=revoke):
            self.e.sync_apps()
        self.assertFalse(self.alerts())

    def test_two_watches_stop_only_selected_or_clarify(self):
        fid=self.watch()
        second=self.watch("","festival","音乐节")
        self.assertEqual(len(self.ask("别再盯了")["chooseWatch"]),2)
        self.ask("停止关注","festival")
        self.assertEqual(self.e.one("SELECT status FROM follows WHERE id=?",second)["status"],"cancelled")
        self.assertEqual(self.e.one("SELECT status FROM follows WHERE id=?",fid)["status"],"active")

    def test_take_over_only_in_this_matter(self):
        trip=self.watch()
        other=self.watch(topic="other",title="球票")
        self.ask("这趟我自己处理。","trip")
        self.assertEqual(self.e.one("SELECT status FROM follows WHERE id=?",trip)["status"],"cancelled")
        self.assertEqual(self.e.one("SELECT status FROM follows WHERE id=?",other)["status"],"active")

    def test_digest_waits_for_fresh_sync(self):
        self.watch()
        self.e.command("settings",dict(request_id="settings",limit=0))
        self.poll("1","出行确认")
        self.now+=700
        with self.e.tx():
            self.e.q("UPDATE follows SET due=? WHERE kind='digest'",self.now)
        self.e.tick()
        self.assertIsNone(self.alerts()[0]["published"])
        self.poll("1","出行确认")
        with self.e.tx():
            self.e.q("UPDATE follows SET due=? WHERE kind='digest'",self.now)
        self.e.tick()
        self.assertEqual(self.alerts()[0]["published"],self.now)

    def test_earlier_permission_expiry_pauses_delivery(self):
        self.watch()
        self.e.command("settings",dict(request_id="settings",limit=0))
        self.poll("1","出行确认")
        with self.e.tx():
            self.e.q("UPDATE connections SET expires=? WHERE app='im'",self.now)
        self.e.tick()
        self.assertEqual(self.alerts()[-1]["exit"],"silent")
        self.assertEqual(self.e.one("SELECT status FROM follows WHERE kind='watch'")["status"],"paused")

    def test_app_watch_search_limits_to_groups(self):
        with patch("relay.feishu.run",return_value={"data":{"items":[]}}) as run:
            feishu.search("im","出行",self.now,groups_only=True)
            self.assertIn('"chat_type": "group"',run.call_args.args[6])

    def test_followup_status_uses_receipts_and_stale_sources_never_say_all_clear(self):
        self.watch()
        self.poll("1","出行取消")
        self.assertEqual(self.ask("我让你留意的事怎么样了？")["topic"],"trip")
        self.assertIn("出行取消",self.e.rows("SELECT * FROM outbox")[-1]["body"])
        self.now+=700
        self.ask("出行有变化吗？")
        self.assertIn("暂时无法判断",self.e.rows("SELECT * FROM outbox")[-1]["body"])
        self.assertIsNone(self.e.claim())

    def test_no_unrelated_knowledge_question_sent_to_classifier(self):
        self.seed("plant","我养的绿植，请简短回答","水培")
        self.bridge.association=True
        result=self.ask("法国首都是哪里？请简短回答")
        self.assertEqual(result["topic"],"home")
        self.bridge.dispatch.assert_not_called()

    def test_no_device_approval_on_unrelated_question(self):
        from test_mori import proposal
        self.bridge.association=True
        self.ask("窗台的植物怎么浇水？")
        self.bridge.receive.side_effect=[proposal("inspect_calculator",question="看计算器"),
            dict(ok=True,body='{"choice":"普通问答","evidence":"植物"}'),dict(ok=True,body="先检查土壤")]
        job=self.e.claim()
        self.assertEqual(self.e.execute(job),"先检查土壤")
        self.assertFalse(self.e.actions)
        self.assertTrue(all(c.kwargs["lane"] in ("mori","text") for c in self.bridge.dispatch.call_args_list))

    def test_semantic_selection_rechecks_privacy_during_inference(self):
        self.seed("plant","窗台上的薄荷","绿植")
        self.bridge.association=True
        def revoke(*args):
            self.e.command("settings",dict(request_id="change",learning=False))
            return dict(ok=True,body='{"choice":"相关"}')
        self.bridge.receive.side_effect=revoke
        with self.assertRaisesRegex(ValueError,"上下文设置"):
            self.ask("之前养的那种香草叫什么？")
        self.assertIsNone(self.e.claim())

    def test_other_topic_cannot_stop_a_different_watch_without_choice(self):
        self.seed("other","晚餐食谱","豆腐")
        self.watch()
        result=self.ask("停止跟进","other")
        self.assertIn("chooseWatch",result)
        self.assertEqual(self.e.one("SELECT status FROM follows WHERE kind='watch'")["status"],"active")

    def test_no_automatic_recall_from_files_or_unpublished_material(self):
        self.seed("trip","周六去青岛","FILE_DETAIL")
        eid=self.e.one("SELECT event FROM turns")["event"]
        with self.e.tx():
            self.e.q("INSERT INTO attachments VALUES(?,?,?)",eid,"itinerary.txt","PRIVATE")
        self.assertFalse(self.e.candidates())
        self.assertEqual(self.ask("周六几点走？")["topic"],"home")
        self.assertNotIn("FILE_DETAIL",self.e.runs[self.e.claim()["id"]].history)
        self.assertTrue(self.ask("讲个笑话","trip")["choices"][0]["current"])

    def test_group_search_refuses_private_or_unclassified_hits(self):
        rows=[{"display_info":"A","id":"1","meta_data":{"chat_id":"a","is_p2p_chat":True}},
              {"display_info":"B","id":"2","meta_data":{"chat_id":"b"}},
              {"display_info":"C","id":"3","meta_data":{"chat_id":"c","is_p2p_chat":False}}]
        with patch("relay.feishu.run",return_value={"data":{"items":rows}}):
            result=feishu.search("im","行程",self.now,groups_only=True)
            self.assertEqual([r["title"] for r in result],["C"])

import tempfile
import unittest
import uuid
from unittest.mock import Mock, patch

from relay import adapters
from relay.desktop import DesktopEngine
from relay.engine import Engine


class InteractionTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.now = 1800000000
        self.engine = Engine(home.name, lambda: self.now)
        self.addCleanup(self.engine.db.close)

    def command(self, action, **payload):
        self.engine.command(action, dict(request_id=uuid.uuid4().hex, **payload))

    def send(self, text, **kwargs):
        self.command("chat", text=text, **kwargs)
        return self.engine.state()["tickets"][-1]

    def decision(self, t, choice, review=None):
        if review is None:
            review = self.engine.state()["inbox"][-1]["id"]
        self.command("decision", id=t["id"], choice=choice, review=review)

    def finish(self, job, body="answer", ok=True):
        with self.engine.tx():
            self.engine.finish(job["id"], body, ok, attempt=job["attempt"])

    @patch("relay.adapters.available", return_value=True)
    def test_local_file_followup_and_one_background_attempt(self, _):
        e = self.engine
        t = self.send("@local 提取代号", attachment=dict(name="file.md", body="ALPHA-2"))
        job = e.claim()
        self.assertEqual((job["id"], job["horizon"]), (t["id"], "H1"))
        self.assertIn("ALPHA-2", job["prompt"])
        self.now += 14
        e.tick()
        self.assertEqual(e.ticket(t["id"])["horizon"], "H1")
        self.now += 1
        e.tick()
        self.assertEqual(e.ticket(t["id"])["horizon"], "H2")
        self.assertIsNone(e.claim())
        self.finish(job, "ALPHA-2")
        reply = e.state()["outbox"][-1]
        self.assertTrue(reply["published"])
        self.assertEqual(e.used(0), 0)
        follow = self.send("再说一次", reply_to=reply["id"])
        self.assertEqual(follow["stage"], "queued")
        self.assertIn("引用的答复：\nALPHA-2", follow["prompt"])
        self.finish(e.claim())
        self.assertEqual([r["replies"][0]["status"] for r in e.state()["conversation"]], ["answer", "answer"])
        self.assertFalse(e.rows("SELECT id FROM inbox WHERE kind='task.question'"))

    @patch("relay.adapters.available", return_value=True)
    def test_local_target_and_payload_frozen_at_submission(self, _):
        e = self.engine
        t = self.send("@local 文字")
        with patch.object(e, "target", return_value="changed"):
            self.assertIsNone(e.claim())
        self.assertEqual(e.ticket(t["id"])["stage"], "failed")
        t = self.send("@local 文字")
        with e.tx():
            e.q("UPDATE tickets SET prompt='changed' WHERE id=?", t["id"])
        self.assertIsNone(e.claim())
        self.assertEqual(e.ticket(t["id"])["stage"], "failed")

    @patch("relay.adapters.available", return_value=True)
    def test_all_external_routes_need_fresh_target_bound_decision(self, _):
        e = self.engine
        for agent in ("gpt", "grok", "cc", "dsh", "devin"):
            with self.subTest(agent=agent):
                t = self.send("@"+agent+" 整理", attachment=dict(name="brief.txt", body="exact-data"))
                self.assertEqual(t["stage"], "approval")
                self.assertIn("exact-data", t["review_text"])
                self.assertIsNone(e.claim())
                for choice in ("local", "session", "once"):
                    with self.assertRaises(ValueError):
                        self.decision(t, choice)
                with patch.object(e, "target", return_value="changed"), self.assertRaises(ValueError):
                    self.decision(t, "approve")
                self.decision(t, "approve")
                job = e.claim()
                self.assertEqual(job["approved_target"], t["destination"])
                self.assertEqual(job["prompt"], t["prompt"])
                self.finish(job)
                self.assertIsNone(e.claim())

    @patch("relay.adapters.available", side_effect=lambda agent, config: agent == "local")
    def test_blocked_fallback_keeps_file_and_rejects_stale_choice(self, _):
        t = self.send("@gpt 总结", attachment=dict(name="memo.txt", body="pending-data"))
        self.assertEqual(t["stage"], "blocked")
        review = self.engine.state()["inbox"][-1]["id"]
        with self.assertRaises(ValueError):
            self.decision(t, "local", review-1)
        self.decision(t, "local", review)
        job = self.engine.claim()
        self.assertEqual(job["agent"], "local")
        self.assertIn("pending-data", job["prompt"])
        self.finish(job)
        self.assertEqual(self.engine.state()["conversation"][-1]["replies"][0]["status"], "answer")
        with self.assertRaises(ValueError):
            self.decision(t, "local", review)

    @patch("relay.adapters.available", return_value=True)
    def test_stop_queued_and_late_finish_across_attempts(self, _):
        e = self.engine
        t = self.send("@local 测试")
        self.decision(t, "stop", 1)
        self.assertIsNone(e.claim())
        self.assertEqual(e.state()["conversation"][0]["replies"][0]["status"], "cancelled")
        t = self.send("@gpt 长任务")
        self.decision(t, "approve")
        old = e.claim()
        self.decision(t, "stop", 1)
        self.assertIn("计费", e.state()["outbox"][-1]["body"])
        self.send("新要求", ticket=t["id"])
        self.decision(t, "approve")
        job = e.claim()
        with self.assertRaises(ValueError):
            self.decision(t, "stop", 1)
        self.finish(old, "stale")
        self.assertEqual(e.ticket(t["id"])["stage"], "working")
        self.finish(job, "latest")
        self.assertEqual(e.ticket(t["id"])["result"], "latest")
        self.assertFalse(e.rows("SELECT id FROM outbox WHERE body='stale'"))

    @patch.dict("os.environ", {"RELAY_SMTP_HOST": "smtp.invalid", "RELAY_SMTP_FROM": "from@example.invalid",
                              "RELAY_SMTP_USER": "fixture", "RELAY_SMTP_PASSWORD": "fixture",
                              "RELAY_GITHUB_REPO": "example/repo", "RELAY_GITHUB_TOKEN": "fixture"})
    def test_actions_require_exact_review_and_cannot_stop_or_replay(self):
        for params in (dict(kind="email", to="to@example.invalid"), dict(kind="pull_request", head="draft", base="main")):
            t = self.send("提交", external_action=dict(**params, title="example", body="full body"))
            self.assertIn("full body", t["review_text"])
            self.assertIsNone(self.engine.claim())
            for choice in ("session", "local", "retry"):
                with self.assertRaises(ValueError):
                    self.decision(t, choice)
            self.decision(t, "approve")
            with self.assertRaises(ValueError):
                self.decision(t, "stop", 1)
            self.finish(self.engine.claim(), "unknown", False)
            with self.assertRaises(ValueError):
                self.decision(t, "retry")
            self.assertIsNone(self.engine.claim())

    def test_screen_off_by_default_and_ollama_cloud_tags_not_direct(self):
        for model in ("model:cloud", "model:123-cloud"):
            with patch.dict("os.environ", {"RELAY_OLLAMA_MODEL": model}):
                self.assertFalse(adapters.available("local"))
        with self.assertRaises(ValueError):
            self.send("读屏", screen=True)
        with self.assertRaises(ValueError):
            self.send("@freefall 读屏")

    def desktop(self):
        bridge = Mock(local_target="text", screen_target="screen")
        bridge.identify.return_value = dict(id=[1,42,700], bundle="com.apple.calculator", name="计算器", title="")
        bridge.windows.return_value = dict(apps=["文本编辑"], items=[
            dict(id=[i,43,701], bundle="com.apple.TextEdit", name="文本编辑", title="private-title-"+str(i))
            for i in (2,3)])
        bridge.verify.side_effect = lambda w:w
        bridge.receive.return_value = dict(ok=True, body="screen-value", hint="8", guide=True)
        self.engine = DesktopEngine(self.engine.home / "desktop", bridge, isolated=True)
        self.addCleanup(self.engine.db.close)
        self.engine.client.page = "one"
        return self.engine

    def test_calculator_scope_revocation_and_context_isolation(self):
        e = self.desktop()
        t = self.send("screen-query", screen=True)
        self.assertIsNone(e.claim())
        with self.assertRaises(ValueError):
            self.decision(t, "approve")
        e.bridge.identify.assert_not_called()
        self.decision(t, "session")
        grant = e.state()["calculator"]["grant"]
        job = e.claim()
        self.finish(job, e.execute(job))
        self.assertEqual(e.bridge.dispatch.call_args.kwargs["window"], dict(id=[1,42,700], bundle="com.apple.calculator"))
        self.assertTrue(e.state()["calculator"]["markers"][t["id"]]["guide"])
        e.client.page = "two"
        self.assertIsNone(e.state()["calculator"]["grant"])
        self.command("decision", id=0, choice="disconnect", review=grant)
        e.client.page = "one"
        self.command("organize")
        ordinary = self.send("@local screen-query-test")
        self.assertNotIn("screen-value", ordinary["prompt"])
        self.assertNotIn("用户：screen-query", ordinary["prompt"])
        self.assertFalse(any("screen-query" in c["summary"] for c in e.state()["chunks"]))
        self.finish(e.claim())
        self.assertEqual(self.send("再指一下", screen=True, grant=grant)["stage"], "queued")
        self.command("decision", id=0, choice="disconnect", review=grant)
        e.bridge.cancel.assert_called_once_with(grant)
        with self.assertRaises(ValueError):
            e.execute(e.claim())
        e.bridge.dispatch.assert_called_once()

    def test_calculator_no_grant_for_mixed_input_and_one_off_recovery(self):
        e = self.desktop()
        for data in (dict(text="@gpt 读取"), dict(text="读", attachment=dict(name="x.txt", body="secret")),
                     dict(text="读", origin="private-im")):
            with self.assertRaises(ValueError):
                self.send(**data, screen=True)
        self.command("chat", text="记住：测试数据", screen=True)
        self.command("chat", text="20秒后提醒我测试", screen=True)
        self.assertFalse(e.state()["tickets"])
        t = self.send("读数字", screen=True)
        self.decision(t, "once")
        self.assertIsNone(e.state()["calculator"]["grant"])
        self.finish(e.claim(), "窗口已关闭", False)
        with self.assertRaises(ValueError):
            self.decision(t, "ask_again")
        self.assertEqual(self.send("读数字", screen=True)["stage"], "approval")
        self.assertIsNone(e.claim())

    def test_model_change_and_pausing_revoke_grants(self):
        e = self.desktop()
        for change in ("model", "pause"):
            t = self.send("等号在哪里", screen=True)
            self.decision(t, "session")
            grant = e.state()["calculator"]["grant"]
            job = e.claim()
            if change == "model":
                e.bridge.screen_target = "new-model"
            else:
                self.command("agent", agent="freefall", enabled=False)
                self.command("agent", agent="freefall", enabled=True)
            self.assertIsNone(e.state()["calculator"]["grant"])
            e.bridge.cancel.assert_called_with(grant)
            with self.assertRaises(ValueError):
                e.execute(job)
            self.finish(job, "授权已结束", False)
        e.bridge.dispatch.assert_not_called()

    def test_stop_during_screen_processing_does_not_change_previous_hint(self):
        e = self.desktop()
        t = self.send("指出数字 8", screen=True)
        self.decision(t, "session")
        job = e.claim()

        def stop_then_reply(job_id, receiver):
            self.decision(t, "stop", 1)
            e.bridge.stop.assert_called_once_with(job_id)
            return dict(ok=True, body="late", guide=True, hint="8")

        e.bridge.receive.side_effect = stop_then_reply
        with self.assertRaises(ValueError):
            e.execute(job)
        self.finish(job, "late")
        self.assertEqual(e.grant.previous, "")
        self.assertFalse(e.markers)
        self.assertEqual(e.ticket(t["id"])["stage"], "cancelled")

    def share(self, option, previous=0, choice="share_session"):
        self.command("decision", id=previous, choice=choice, review=option["token"])
        return self.engine.state()["calculator"]["grant"]

    def test_window_selection_needs_a_recent_per_page_offer_and_exact_identity(self):
        e = self.desktop()
        first = e.list_windows()["items"][0]
        self.assertNotIn("id", first)
        self.assertNotIn("bundle", first)
        e.client.page = "other"
        with self.assertRaises(ValueError):
            self.share(first)
        e.client.page = "one"
        with self.assertRaises(ValueError):
            self.share(dict(token="arbitrary"))
        newer = e.list_windows()["items"][0]
        with self.assertRaises(ValueError):
            self.share(first)
        e.options["one"].until = 0
        with self.assertRaises(ValueError):
            self.share(newer)
        offer = e.list_windows()["items"][0]
        e.bridge.verify.side_effect = lambda w: dict(w, id=[w["id"][0],43,999])
        with self.assertRaises(ValueError):
            self.share(offer)
        e.bridge.dispatch.assert_not_called()
        self.assertIsNone(e.grant)

    def test_session_is_bound_to_one_document_without_automatic_capture(self):
        e = self.desktop()
        option = e.list_windows()["items"][1]
        grant = self.share(option)
        self.assertEqual(e.state()["calculator"]["selected"]["number"], 3)
        e.bridge.dispatch.assert_not_called()
        self.assertNotIn("private-title", str(e.state()["inbox"]))
        for _ in range(2):
            self.send("窗口里写了什么", screen=True, grant=grant)
            job = e.claim()
            self.finish(job, e.execute(job))
            self.assertEqual(e.bridge.dispatch.call_args.kwargs["window"],
                             dict(bundle="com.apple.TextEdit", id=[3,43,701]))
            self.assertNotIn("private-title", str(e.bridge.dispatch.call_args))
        self.assertFalse(e.rows("SELECT id FROM inbox WHERE kind='task.question'"))
        self.assertEqual(e.bridge.dispatch.call_count, 2)
        with self.assertRaises(ValueError):
            self.send("过时的页面", screen=True)
        with self.assertRaises(ValueError):
            self.send("@计算器 读屏", screen=True, grant=grant)
        e.client.page = "other"
        self.assertIsNone(e.state()["calculator"]["selected"])
        with self.assertRaises(ValueError):
            self.send("看一下", screen=True, grant=grant)

    def test_switch_fences_stale_requests_queued_work_and_guide_context(self):
        e = self.desktop()
        old = self.share(e.list_windows()["items"][0])
        self.send("指出保存按钮", screen=True, grant=old)
        first = e.claim()
        self.finish(first, e.execute(first))
        self.assertTrue(e.state()["calculator"]["markers"])
        self.send("待处理", screen=True, grant=old)
        option = e.list_windows()["items"][1]
        with self.assertRaises(ValueError):
            self.share(option, previous=0)
        self.assertEqual(e.grant.id, old)
        new = self.share(option, previous=old)
        self.assertNotEqual(new, old)
        e.bridge.cancel.assert_called_once_with(old)
        self.assertFalse(e.state()["calculator"]["markers"])
        self.assertEqual(e.grant.previous, "")
        with self.assertRaises(ValueError):
            self.send("旧请求", screen=True, grant=old)
        with self.assertRaises(ValueError):
            self.share(option, previous=new)
        with self.assertRaises(ValueError):
            e.execute(e.claim())
        e.bridge.dispatch.assert_called_once()

    def test_single_use_not_consumed_by_text_and_cannot_be_replayed(self):
        e = self.desktop()
        grant = self.share(e.list_windows()["items"][0], choice="share_once")
        self.command("chat", text="记住：本地提醒", screen=True, grant=grant)
        self.assertEqual(e.grant.id, grant)
        self.send("读窗口", screen=True, grant=grant)
        self.assertIsNone(e.state()["calculator"]["grant"])
        with self.assertRaises(ValueError):
            self.send("再读一次", screen=True, grant=grant)
        job = e.claim()
        self.finish(job, e.execute(job))
        e.bridge.dispatch.assert_called_once()

    def test_change_during_inference_disposes_old_answer(self):
        e = self.desktop()
        first = self.share(e.list_windows()["items"][0])
        self.send("读窗口", screen=True, grant=first)
        job = e.claim()

        def switch(job_id, receiver):
            self.share(e.list_windows()["items"][1], previous=first)
            return dict(ok=True, body="old document", guide=True, hint="原文")

        e.bridge.receive.side_effect = switch
        with self.assertRaises(ValueError):
            e.execute(job)
        self.assertFalse(e.markers)
        self.assertFalse(e.grant.previous)
        self.assertEqual(e.grant.window["id"][0], 3)
